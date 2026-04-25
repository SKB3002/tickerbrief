"""LangGraph StateGraph for equity research memo generation (Phase 2).

Graph topology:
    resolve_ticker
        -> ingest_and_retrieve
            -> sufficiency_check
                -- is_sufficient or loop_iterations >= MAX_ITERATIONS --> synthesize
                -- otherwise --> ingest_and_retrieve (loop)
                    -> confidence_score
                        -> END

Public entry point:
    await run_memo_graph(request, run_id) -> MemoDetail
"""

from __future__ import annotations

import asyncio
import contextlib

import structlog
from langgraph.graph import END, StateGraph

from app.schemas.memo_schema import MemoDetail, MemoRequest
from app.services.audit.audit_persistence import AuditPersistence
from app.services.data_sources.base import DataSourceQuery, Market
from app.services.data_sources.factory import get_sources_for_market
from app.services.ingestion.ingest_service import IngestService
from app.services.memo.state import MemoState
from app.services.retrieval.hybrid_retriever import HybridRetriever
from app.services.ticker.resolver_service import resolve_ticker

log = structlog.stdlib.get_logger()

MAX_ITERATIONS = 3


def _lf():
    from app.services.llm.base import _get_langfuse  # noqa: PLC0415

    return _get_langfuse()


# ---------------------------------------------------------------------------
# Lazy imports for services defined by other Phase-2 agents.
# They are imported inside each node to keep startup-time imports clean and
# to avoid circular-import issues while all Phase-2 modules are being built.
# ---------------------------------------------------------------------------


def _get_sufficiency_reviewer():
    from app.services.memo.sufficiency_reviewer import SufficiencyReviewer  # noqa: PLC0415

    return SufficiencyReviewer()


def _get_synthesizer():
    from app.services.memo.synthesizer_service import SynthesizerService  # noqa: PLC0415

    return SynthesizerService()


def _get_confidence_service():
    from app.services.memo.confidence_service import ConfidenceService  # noqa: PLC0415

    return ConfidenceService()


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


async def resolve_ticker_node(state: MemoState) -> dict:
    """Stage 1 — Resolve the user-supplied ticker/company name.

    On success: updates canonical_ticker and market.
    On failure: appends to errors and leaves canonical_ticker/market as-is
                so subsequent nodes can fall back to the raw input string.
    """
    input_str: str = state["request"].ticker_or_name

    span = None
    lf = _lf()
    if lf is not None:
        with contextlib.suppress(Exception):
            span = lf.span(
                name="resolve_ticker",
                trace_id=state.get("trace_id"),
                input={"ticker_or_name": input_str},
            )

    try:
        resolved = await resolve_ticker(input_str)
        canonical_ticker = resolved.canonical_ticker
        market = resolved.market.value

        if span is not None:
            with contextlib.suppress(Exception):
                span.end(output={"canonical_ticker": canonical_ticker, "market": market})

        try:
            await AuditPersistence().log_event(
                state["run_id"],
                "graph",
                "resolve_ticker",
                {"input": input_str},
                {"canonical_ticker": canonical_ticker, "market": market},
            )
        except Exception:
            log.exception("audit_log_failed", node="resolve_ticker", run_id=state["run_id"])

        log.info(
            "resolve_ticker_ok",
            run_id=state["run_id"],
            canonical_ticker=canonical_ticker,
            market=market,
        )
        return {"canonical_ticker": canonical_ticker, "market": market}

    except Exception as exc:
        error_msg = f"ticker_resolve_failed: {exc}"
        log.warning("resolve_ticker_failed", run_id=state["run_id"], error=str(exc))

        if span is not None:
            with contextlib.suppress(Exception):
                span.end(output={"error": error_msg})

        try:
            await AuditPersistence().log_event(
                state["run_id"],
                "graph",
                "resolve_ticker",
                {"input": input_str},
                {"error": error_msg},
            )
        except Exception:
            log.exception("audit_log_failed", node="resolve_ticker", run_id=state["run_id"])

        return {"errors": state["errors"] + [error_msg]}


async def ingest_and_retrieve_node(state: MemoState) -> dict:
    """Stage 2 — Fetch documents from all market sources, ingest, then retrieve.

    On the first iteration, uses the original question (or a default query).
    On subsequent iterations, uses the first follow-up query from the last
    sufficiency check result (if available).
    """
    canonical_ticker: str = state["canonical_ticker"] or state["request"].ticker_or_name
    market_str: str = state["market"] or "US"

    # Determine query string
    if state["loop_iterations"] > 0 and state["sufficiency_result"] is not None:
        follow_ups: list[str] = state["sufficiency_result"].follow_up_queries or []
        query = follow_ups[0] if follow_ups else (
            state["request"].question or f"{canonical_ticker} financial analysis"
        )
    else:
        query = state["request"].question or f"{canonical_ticker} financial analysis"

    span = None
    lf = _lf()
    if lf is not None:
        with contextlib.suppress(Exception):
            span = lf.span(
                name="ingest_and_retrieve",
                trace_id=state.get("trace_id"),
                input={
                    "query": query,
                    "canonical_ticker": canonical_ticker,
                    "loop_iterations": state["loop_iterations"],
                },
            )

    # Fetch all sources concurrently
    try:
        market = Market(market_str)
        sources = get_sources_for_market(market)
        fetch_query = DataSourceQuery(
            canonical_ticker=canonical_ticker,
            market=market,
            question=query,
        )
        source_results = await asyncio.gather(
            *[s.fetch(fetch_query) for s in sources],
            return_exceptions=True,
        )

        all_documents = []
        for result in source_results:
            if isinstance(result, Exception):
                log.warning(
                    "data_source_fetch_failed",
                    run_id=state["run_id"],
                    error=str(result),
                )
            else:
                all_documents.extend(result.documents)

    except Exception:
        log.exception("ingest_retrieve_source_fetch_failed", run_id=state["run_id"])
        all_documents = []

    # Ingest (fire-and-forget the result — just log)
    try:
        ingest_result = await IngestService().ingest(canonical_ticker, market_str, all_documents)
        log.info(
            "ingest_complete",
            run_id=state["run_id"],
            chunks_inserted=ingest_result.chunks_inserted,
            filings_created=ingest_result.filings_created,
        )
    except Exception as exc:
        log.warning("ingest_failed", run_id=state["run_id"], error=str(exc))

    # Retrieve from the vector store
    try:
        retrieval_result = await HybridRetriever().retrieve(
            query=query,
            ticker_filter=canonical_ticker,
        )
        chunks = retrieval_result.chunks
    except Exception:
        log.exception("hybrid_retrieval_failed", run_id=state["run_id"])
        chunks = []

    if span is not None:
        with contextlib.suppress(Exception):
            span.end(output={"chunk_count": len(chunks)})

    try:
        await AuditPersistence().log_event(
            state["run_id"],
            "graph",
            "ingest_and_retrieve",
            {"query": query, "loop_iterations": state["loop_iterations"]},
            {"chunk_count": len(chunks)},
        )
    except Exception:
        log.exception("audit_log_failed", node="ingest_and_retrieve", run_id=state["run_id"])

    log.info(
        "ingest_and_retrieve_ok",
        run_id=state["run_id"],
        query=query,
        chunk_count=len(chunks),
    )
    return {"retrieved_chunks": chunks}


async def sufficiency_check_node(state: MemoState) -> dict:
    """Stage 3 — Evaluate whether the retrieved chunks are sufficient to synthesize.

    Increments loop_iterations here: each retrieval+sufficiency cycle counts as
    one iteration.
    """
    canonical_ticker: str = state["canonical_ticker"] or state["request"].ticker_or_name
    question: str = state["request"].question or f"{canonical_ticker} financial analysis"

    span = None
    lf = _lf()
    if lf is not None:
        with contextlib.suppress(Exception):
            span = lf.span(
                name="sufficiency_check",
                trace_id=state.get("trace_id"),
                input={
                    "canonical_ticker": canonical_ticker,
                    "chunk_count": len(state["retrieved_chunks"]),
                },
            )

    try:
        result = await _get_sufficiency_reviewer().review(
            canonical_ticker=canonical_ticker,
            question=question,
            chunks=state["retrieved_chunks"],
        )
    except Exception:
        log.exception("sufficiency_check_failed", run_id=state["run_id"])
        # Return a minimal "sufficient" result so the graph doesn't loop forever.
        from app.services.memo.sufficiency_reviewer import SufficiencyResult  # noqa: PLC0415

        result = SufficiencyResult(
            overall_score=0.0,
            coverage={},
            follow_up_queries=[],
            is_sufficient=True,  # force synthesis rather than infinite loop
        )

    new_iterations = state["loop_iterations"] + 1

    if span is not None:
        with contextlib.suppress(Exception):
            span.end(
                output={
                    "overall_score": result.overall_score,
                    "is_sufficient": result.is_sufficient,
                    "loop_iterations": new_iterations,
                }
            )

    try:
        await AuditPersistence().log_event(
            state["run_id"],
            "graph",
            "sufficiency_check",
            {"loop_iterations": new_iterations},
            {
                "overall_score": result.overall_score,
                "is_sufficient": result.is_sufficient,
                "loop_iterations": new_iterations,
            },
        )
    except Exception:
        log.exception("audit_log_failed", node="sufficiency_check", run_id=state["run_id"])

    log.info(
        "sufficiency_check_ok",
        run_id=state["run_id"],
        overall_score=result.overall_score,
        is_sufficient=result.is_sufficient,
        loop_iterations=new_iterations,
    )
    return {"sufficiency_result": result, "loop_iterations": new_iterations}


async def synthesize_node(state: MemoState) -> dict:
    """Stage 4 — Synthesize a MemoDetail from the retrieved chunks."""
    canonical_ticker: str = state["canonical_ticker"] or state["request"].ticker_or_name
    market_str: str = state["market"] or "US"

    span = None
    lf = _lf()
    if lf is not None:
        with contextlib.suppress(Exception):
            span = lf.span(
                name="synthesize",
                trace_id=state.get("trace_id"),
                input={
                    "canonical_ticker": canonical_ticker,
                    "chunk_count": len(state["retrieved_chunks"]),
                    "loop_iterations": state["loop_iterations"],
                },
            )

    try:
        memo: MemoDetail = await _get_synthesizer().synthesize(
            run_id=state["run_id"],
            canonical_ticker=canonical_ticker,
            market=market_str,
            request=state["request"],
            chunks=state["retrieved_chunks"],
            loop_iterations=state["loop_iterations"],
        )

        if span is not None:
            with contextlib.suppress(Exception):
                span.end(
                    output={
                        "thesis_preview": memo.thesis[:100],
                        "citation_count": len(memo.citations),
                    }
                )

        try:
            await AuditPersistence().log_event(
                state["run_id"],
                "graph",
                "synthesize",
                {
                    "canonical_ticker": canonical_ticker,
                    "chunk_count": len(state["retrieved_chunks"]),
                },
                {"thesis_preview": memo.thesis[:100], "citation_count": len(memo.citations)},
            )
        except Exception:
            log.exception("audit_log_failed", node="synthesize", run_id=state["run_id"])

        log.info(
            "synthesize_ok",
            run_id=state["run_id"],
            citation_count=len(memo.citations),
        )
        return {"memo": memo}

    except Exception as exc:
        if span is not None:
            with contextlib.suppress(Exception):
                span.end(output={"error": str(exc)})
        log.exception("synthesize_failed", run_id=state["run_id"])
        return {"errors": state["errors"] + [f"synthesize_failed: {exc}"]}


async def confidence_score_node(state: MemoState) -> dict:
    """Stage 5 — Score memo confidence and flag for escalation if needed."""
    memo: MemoDetail | None = state.get("memo")
    if memo is None:
        log.warning("confidence_score_skipped_no_memo", run_id=state["run_id"])
        return {}

    span = None
    lf = _lf()
    if lf is not None:
        with contextlib.suppress(Exception):
            span = lf.span(
                name="confidence_score",
                trace_id=state.get("trace_id"),
                input={"run_id": state["run_id"]},
            )

    try:
        result = await _get_confidence_service().score(
            memo=memo,
            chunks=state["retrieved_chunks"],
        )
        memo.confidence_self_report = result.confidence_self_report
        memo.escalation_required = result.escalation_required

        if span is not None:
            with contextlib.suppress(Exception):
                span.end(
                    output={
                        "confidence_self_report": result.confidence_self_report,
                        "escalation_required": result.escalation_required,
                    }
                )

        try:
            await AuditPersistence().log_event(
                state["run_id"],
                "graph",
                "confidence_score",
                {"canonical_ticker": memo.canonical_ticker},
                {
                    "confidence_self_report": result.confidence_self_report,
                    "escalation_required": result.escalation_required,
                },
            )
        except Exception:
            log.exception("audit_log_failed", node="confidence_score", run_id=state["run_id"])

        log.info(
            "confidence_score_ok",
            run_id=state["run_id"],
            confidence_self_report=result.confidence_self_report,
            escalation_required=result.escalation_required,
        )
        return {"memo": memo}

    except Exception as exc:
        if span is not None:
            with contextlib.suppress(Exception):
                span.end(output={"error": str(exc)})
        log.exception("confidence_score_failed", run_id=state["run_id"])
        return {"errors": state["errors"] + [f"confidence_score_failed: {exc}"]}


# ---------------------------------------------------------------------------
# Routing function
# ---------------------------------------------------------------------------


def routing_function(state: MemoState) -> str:
    """Decide whether to loop back for more retrieval or proceed to synthesis."""
    if state["loop_iterations"] >= MAX_ITERATIONS:
        return "synthesize"
    if state["sufficiency_result"] is not None and state["sufficiency_result"].is_sufficient:
        return "synthesize"
    return "ingest_and_retrieve"


# ---------------------------------------------------------------------------
# Graph assembly
# ---------------------------------------------------------------------------

_graph = StateGraph(MemoState)

_graph.add_node("resolve_ticker", resolve_ticker_node)
_graph.add_node("ingest_and_retrieve", ingest_and_retrieve_node)
_graph.add_node("sufficiency_check", sufficiency_check_node)
_graph.add_node("synthesize", synthesize_node)
_graph.add_node("confidence_score", confidence_score_node)

_graph.set_entry_point("resolve_ticker")
_graph.add_edge("resolve_ticker", "ingest_and_retrieve")
_graph.add_edge("ingest_and_retrieve", "sufficiency_check")
_graph.add_conditional_edges(
    "sufficiency_check",
    routing_function,
    {"synthesize": "synthesize", "ingest_and_retrieve": "ingest_and_retrieve"},
)
_graph.add_edge("synthesize", "confidence_score")
_graph.add_edge("confidence_score", END)

compiled = _graph.compile()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


async def run_memo_graph(request: MemoRequest, run_id: str) -> MemoDetail:
    """Entry point called by the memo controller.

    Args:
        request: Inbound MemoRequest with ticker_or_name, optional question and event_trigger.
        run_id:  Unique identifier for this generation run (supplied by the controller).

    Returns:
        Completed MemoDetail.

    Raises:
        RuntimeError: If the graph completes without producing a memo.
    """
    lf = _lf()
    trace = None
    if lf is not None:
        try:
            trace = lf.trace(
                name="memo_generation",
                id=run_id,
                input={"ticker_or_name": request.ticker_or_name, "question": request.question},
                metadata={"run_id": run_id},
            )
        except Exception:
            log.warning("langfuse_trace_create_failed", run_id=run_id)

    trace_id: str | None = run_id if trace is not None else None

    initial_state: MemoState = {
        "run_id": run_id,
        "request": request,
        "canonical_ticker": None,
        "market": None,
        "retrieved_chunks": [],
        "sufficiency_result": None,
        "loop_iterations": 0,
        "memo": None,
        "errors": [],
        "trace_id": trace_id,
    }

    log.info("memo_graph_started", run_id=run_id, ticker_or_name=request.ticker_or_name)

    final_state: dict = await compiled.ainvoke(initial_state)

    if trace is not None:
        try:
            final_memo = final_state.get("memo")
            trace.update(
                output={
                    "canonical_ticker": final_memo.canonical_ticker if final_memo else None,
                    "loop_iterations": final_state.get("loop_iterations", 0),
                    "escalation_required": final_memo.escalation_required if final_memo else None,
                },
                metadata={"loop_iterations": final_state.get("loop_iterations", 0)},
            )
        except Exception:
            log.warning("langfuse_trace_end_failed", run_id=run_id)

    if final_state.get("memo") is None:
        raise RuntimeError(
            f"Memo graph completed without a memo. "
            f"run_id={run_id} errors={final_state.get('errors', [])}"
        )

    log.info(
        "memo_graph_complete",
        run_id=run_id,
        loop_iterations=final_state.get("loop_iterations", 0),
        escalation_required=final_state["memo"].escalation_required,
    )
    return final_state["memo"]
