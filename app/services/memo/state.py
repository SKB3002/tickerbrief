"""MemoState — TypedDict for the LangGraph StateGraph.

Using TypedDict rather than a dataclass because LangGraph 0.2 StateGraph
requires a TypedDict (or annotated dataclass) to correctly resolve per-field
merge semantics.  The initial state is populated in run_memo_graph().
"""

from __future__ import annotations

from typing import Any, TypedDict


class MemoState(TypedDict):
    """Full state carried through the memo generation graph.

    Fields:
        run_id:             Unique identifier for this memo generation run.
        request:            The inbound MemoRequest (ticker_or_name, question, event_trigger).
        canonical_ticker:   Resolved canonical ticker symbol, e.g. "AAPL".
        market:             Resolved market code — "US", "IN", or "UK".
        retrieved_chunks:   Accumulated list of RetrievedChunk objects from the retriever.
        sufficiency_result: Latest SufficiencyResult produced by the sufficiency reviewer.
        loop_iterations:    Number of completed retrieval+sufficiency cycles.
        memo:               Completed MemoDetail once synthesis is done.
        errors:             Accumulated non-fatal error strings from any node.
        trace_id:           Langfuse root trace ID for per-node span correlation.
    """

    run_id: str
    request: Any                # MemoRequest — imported at graph layer to avoid circular deps
    canonical_ticker: str | None
    market: str | None
    retrieved_chunks: list      # list[RetrievedChunk]
    sufficiency_result: Any     # SufficiencyResult | None
    loop_iterations: int
    memo: Any                   # MemoDetail | None
    errors: list[str]
    trace_id: str | None
