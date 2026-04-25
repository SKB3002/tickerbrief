"""Memo synthesizer service.

Converts a ranked list of RetrievedChunks into a fully populated MemoDetail
by calling the LLM with a structured output request.

Error handling: all LLM exceptions propagate to the caller (LangGraph node or
controller), which owns the fallback chain and retry logic.
"""

import structlog

from app.prompts.memo_synthesis_prompt import build_memo_synthesis_prompt
from app.schemas.memo_schema import CitationRef, MemoDetail, MemoLLMOutput, MemoRequest
from app.schemas.retrieval_schema import RetrievedChunk
from app.services.llm.base import LLMRequest
from app.services.llm.factory import get_llm_service

log = structlog.stdlib.get_logger()


def _format_context(chunks: list[RetrievedChunk]) -> str:
    """Format chunks into labeled context text for the LLM prompt."""
    parts: list[str] = []
    for chunk in chunks:
        source_type = chunk.source_type.value if chunk.source_type else "unknown"
        section = chunk.section_name or "unknown"
        header = f"[chunk_id={chunk.chunk_id} | {section} | {source_type}]"
        parts.append(f"{header}\n{chunk.chunk_text}")
    return "\n\n".join(parts)


def _build_citations(
    cited_ids: list[int],
    chunks: list[RetrievedChunk],
) -> list[CitationRef]:
    """Map cited chunk IDs back to CitationRef objects using the provided chunks list."""
    chunk_index = {c.chunk_id: c for c in chunks}
    citations: list[CitationRef] = []
    for chunk_id in cited_ids:
        chunk = chunk_index.get(chunk_id)
        if chunk is None:
            log.warning("cited_chunk_not_found", chunk_id=chunk_id)
            citations.append(CitationRef(chunk_id=chunk_id))
            continue
        source_type = chunk.source_type.value if chunk.source_type else None
        citations.append(
            CitationRef(
                chunk_id=chunk.chunk_id,
                source_url=chunk.source_url,
                source_type=source_type,
                section_name=chunk.section_name,
                excerpt=chunk.chunk_text[:200],
            )
        )
    return citations


class SynthesizerService:
    """Converts retrieved chunks into a structured research memo via LLM."""

    async def synthesize(
        self,
        run_id: str,
        canonical_ticker: str,
        market: str,
        request: MemoRequest,
        chunks: list[RetrievedChunk],
        loop_iterations: int,
    ) -> MemoDetail:
        """Run memo synthesis and return a populated MemoDetail.

        Args:
            run_id:            Unique identifier for this agent run.
            canonical_ticker:  Resolved ticker symbol.
            market:            Market the ticker trades on (e.g. "US", "IN", "UK").
            request:           Original MemoRequest with question / event_trigger.
            chunks:            Ranked retrieved chunks to use as LLM context.
            loop_iterations:   Number of sufficiency loop iterations completed.

        Returns:
            MemoDetail with confidence_self_report=0.0 (filled later by
            confidence_service) and escalation_required=False (set by graph).

        Raises:
            LLMError subclasses: propagate as-is; caller handles fallback/retry.
        """
        log.info(
            "synthesizer_start",
            run_id=run_id,
            ticker=canonical_ticker,
            market=market,
            chunk_count=len(chunks),
            loop_iterations=loop_iterations,
        )

        context_text = _format_context(chunks)
        system_prompt, user_prompt = build_memo_synthesis_prompt(
            canonical_ticker=canonical_ticker,
            market=market,
            question=request.question,
            event_trigger=request.event_trigger,
            context_text=context_text,
        )

        llm_service = get_llm_service()
        llm_output: MemoLLMOutput = await llm_service.generate_structured(
            LLMRequest(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=4096,
                temperature=0.1,
            ),
            response_model=MemoLLMOutput,
        )

        citations = _build_citations(llm_output.cited_chunk_ids, chunks)

        memo = MemoDetail(
            run_id=run_id,
            canonical_ticker=canonical_ticker,
            market=market,
            thesis=llm_output.thesis,
            financial_summary=llm_output.financial_summary,
            risk_factors=llm_output.risk_factors,
            catalysts=llm_output.catalysts,
            valuation_sanity_check=llm_output.valuation_sanity_check,
            bear_case=llm_output.bear_case,
            citations=citations,
            data_as_of=llm_output.data_as_of,
            confidence_self_report=0.0,
            loop_iterations=loop_iterations,
        )

        log.info(
            "synthesizer_complete",
            run_id=run_id,
            ticker=canonical_ticker,
            citation_count=len(citations),
        )

        return memo
