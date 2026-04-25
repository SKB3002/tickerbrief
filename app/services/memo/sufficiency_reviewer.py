"""Sufficiency reviewer for the equity research agent loop.

Evaluates whether the retrieved chunks cover the required research
dimensions (financials, recent news, management commentary, risk
factors, peer context). Returns follow-up queries when coverage is
insufficient so the loop can fetch more evidence before synthesising.

Design notes:
  - Uses a cheaper/faster LLM — respects settings.groq_model_fast when
    set, otherwise falls back to whatever get_llm_service() resolves.
  - build_sufficiency_prompt is imported lazily so a missing prompt
    module does not crash the server on import.
  - On any failure the reviewer returns a safe default that forces the
    loop to retry (fail open toward more retrieval, not less).
"""

import structlog
from pydantic import BaseModel

from app.core.config import settings
from app.schemas.retrieval_schema import RetrievedChunk
from app.services.llm.base import LLMRequest
from app.services.llm.factory import get_llm_service

log = structlog.stdlib.get_logger()


# ------------------------------------------------------------------
# Public schema types (canonical — other agents depend on these)
# ------------------------------------------------------------------


class CoverageScore(BaseModel):
    financials: float = 0.0
    recent_news: float = 0.0
    management_commentary: float = 0.0
    risk_factors: float = 0.0
    peer_context: float = 0.0

    @property
    def overall(self) -> float:
        return (
            self.financials
            + self.recent_news
            + self.management_commentary
            + self.risk_factors
            + self.peer_context
        ) / 5.0


class SufficiencyResult(BaseModel):
    overall_score: float
    coverage: CoverageScore
    follow_up_queries: list[str]
    is_sufficient: bool


# ------------------------------------------------------------------
# Internal LLM output model
# ------------------------------------------------------------------


class _SufficiencyLLMOutput(BaseModel):
    financials: float
    recent_news: float
    management_commentary: float
    risk_factors: float
    peer_context: float
    follow_up_queries: list[str]


# ------------------------------------------------------------------
# Safe defaults returned when LLM call fails
# ------------------------------------------------------------------

_DEFAULT_RESULT = SufficiencyResult(
    overall_score=0.0,
    coverage=CoverageScore(),
    follow_up_queries=[],
    is_sufficient=False,
)


# ------------------------------------------------------------------
# Reviewer
# ------------------------------------------------------------------


class SufficiencyReviewer:
    """Scores retrieved context against research coverage dimensions."""

    SUFFICIENCY_THRESHOLD: float = 0.65

    def _get_llm(self):
        """Return the fast LLM service, falling back to the default provider."""
        fast_model = getattr(settings, "groq_model_fast", None)
        if fast_model:
            return get_llm_service(provider="groq", model=fast_model)
        return get_llm_service()

    @staticmethod
    def _format_context(chunks: list[RetrievedChunk]) -> str:
        """Format chunks into the canonical context block used by prompts."""
        lines: list[str] = []
        for chunk in chunks:
            section = chunk.section_name or "unknown"
            lines.append(f"[chunk_id={chunk.chunk_id} | {section}]\n{chunk.chunk_text}")
        return "\n\n".join(lines)

    async def review(
        self,
        canonical_ticker: str,
        question: str | None,
        chunks: list[RetrievedChunk],
    ) -> SufficiencyResult:
        """Score coverage and return follow-up queries if insufficient.

        Args:
            canonical_ticker: The ticker being researched (e.g. "AAPL").
            question:         Optional analyst question framing the research.
            chunks:           Retrieved chunks to evaluate.

        Returns:
            SufficiencyResult with per-dimension scores, overall score,
            is_sufficient flag, and up to 3 follow-up queries.
        """
        try:
            return await self._review_impl(canonical_ticker, question, chunks)
        except Exception as exc:
            log.warning(
                "sufficiency_review_failed",
                ticker=canonical_ticker,
                error=str(exc),
            )
            return _DEFAULT_RESULT

    async def _review_impl(
        self,
        canonical_ticker: str,
        question: str | None,
        chunks: list[RetrievedChunk],
    ) -> SufficiencyResult:
        # Import prompt builder lazily — module is created by another agent.
        from app.prompts.sufficiency_rubric_prompt import build_sufficiency_prompt  # noqa: PLC0415

        context_text = self._format_context(chunks)
        prompt_text = build_sufficiency_prompt(canonical_ticker, question, context_text)

        request = LLMRequest(
            user_prompt=prompt_text,
            temperature=0.1,
            max_tokens=1024,
        )

        llm = self._get_llm()
        output: _SufficiencyLLMOutput = await llm.generate_structured(
            request,
            response_model=_SufficiencyLLMOutput,
        )

        coverage = CoverageScore(
            financials=output.financials,
            recent_news=output.recent_news,
            management_commentary=output.management_commentary,
            risk_factors=output.risk_factors,
            peer_context=output.peer_context,
        )

        follow_up = output.follow_up_queries[:3] if output.follow_up_queries else []
        overall = coverage.overall
        is_sufficient = overall >= self.SUFFICIENCY_THRESHOLD

        log.debug(
            "sufficiency_review_complete",
            ticker=canonical_ticker,
            overall_score=round(overall, 4),
            is_sufficient=is_sufficient,
        )

        return SufficiencyResult(
            overall_score=overall,
            coverage=coverage,
            follow_up_queries=follow_up,
            is_sufficient=is_sufficient,
        )
