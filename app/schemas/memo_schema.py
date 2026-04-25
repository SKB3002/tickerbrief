"""Pydantic schemas for equity research memo generation.

These are the canonical types crossing layer boundaries between the agent graph,
synthesizer service, controller, and API response serialization.

MemoLLMOutput is what we ask the LLM to return.
MemoDetail is the fully populated domain object the rest of the system uses.
"""

from pydantic import BaseModel


class CitationRef(BaseModel):
    chunk_id: int | None = None
    source_url: str | None = None
    source_type: str | None = None
    section_name: str | None = None
    excerpt: str = ""


class MemoRequest(BaseModel):
    ticker_or_name: str
    question: str | None = None
    event_trigger: str | None = None


class MemoDetail(BaseModel):
    run_id: str
    canonical_ticker: str
    market: str
    thesis: str
    financial_summary: str
    risk_factors: list[str]
    catalysts: list[str]
    valuation_sanity_check: str
    bear_case: str
    citations: list[CitationRef]
    data_as_of: str  # ISO date string "YYYY-MM-DD"
    confidence_self_report: float = 0.0
    loop_iterations: int = 0
    cost_usd: float | None = None
    escalation_required: bool = False


class MemoSummary(BaseModel):
    """Lightweight view for GET /memos list endpoint."""

    memo_id: int
    run_id: str
    canonical_ticker: str
    market: str
    thesis: str  # first 300 chars
    confidence_self_report: float
    loop_iterations: int
    created_at: str


class MemoLLMOutput(BaseModel):
    """Schema enforced on raw LLM JSON output during synthesis."""

    thesis: str
    financial_summary: str
    risk_factors: list[str]  # 3-7 items
    catalysts: list[str]  # 2-5 items
    valuation_sanity_check: str
    bear_case: str
    cited_chunk_ids: list[int]  # IDs from the context provided
    data_as_of: str
