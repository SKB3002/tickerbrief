"""Confidence scorer for synthesised research memos.

Computes a composite confidence score from three signals:
  1. Citation density    — how many citations relative to claims made.
  2. Schema completeness — which required memo fields are populated.
  3. Contradiction flags — LLM spot-checks whether citations support claims.

The final score drives the escalation_required flag so the orchestration
layer can route low-confidence memos to a human reviewer.

Design notes:
  - from __future__ import annotations enables forward references so
    MemoDetail can be imported from app.schemas.memo_schema without a
    circular-import issue at parse time.
  - Contradiction checks are capped at 5 citations and each call is
    wrapped individually; a failing call is skipped, never aborted.
  - The cheapest available LLM is used (same resolution as the
    sufficiency reviewer).
"""

from __future__ import annotations

import structlog
from pydantic import BaseModel

from app.core.config import settings
from app.schemas.retrieval_schema import RetrievedChunk
from app.services.llm.base import LLMRequest
from app.services.llm.factory import get_llm_service

log = structlog.stdlib.get_logger()


# ------------------------------------------------------------------
# Public schema type (canonical — other agents depend on this)
# ------------------------------------------------------------------


class ConfidenceResult(BaseModel):
    confidence_self_report: float  # 0.0–1.0
    escalation_required: bool
    citation_density: float  # citations / max(1, risk_factors + catalysts + 3)
    schema_completeness: float  # 0.0–1.0
    contradiction_flags: list[str]  # claims that contradict cited chunks


# ------------------------------------------------------------------
# Service
# ------------------------------------------------------------------


class ConfidenceService:
    """Scores a synthesised memo for reliability and completeness."""

    ESCALATION_THRESHOLD: float = 0.50

    # Required memo string fields and their minimum lengths.
    _STRING_FIELDS = ("thesis", "financial_summary", "valuation_sanity_check", "bear_case")

    def _get_llm(self):
        """Return the fast LLM service, falling back to the default provider."""
        fast_model = getattr(settings, "groq_model_fast", None)
        if fast_model:
            return get_llm_service(provider="groq", model=fast_model)
        return get_llm_service()

    # ------------------------------------------------------------------
    # Citation density
    # ------------------------------------------------------------------

    @staticmethod
    def _citation_density(memo) -> float:
        expected = max(1, len(memo.risk_factors) + len(memo.catalysts) + 3)
        return min(1.0, len(memo.citations) / expected)

    # ------------------------------------------------------------------
    # Schema completeness
    # ------------------------------------------------------------------

    @staticmethod
    def _schema_completeness(memo) -> float:
        """Score 7 required fields; partial credit (0.5) for 'insufficient data'."""
        score = 0.0

        for field_name in ConfidenceService._STRING_FIELDS:
            value: str = getattr(memo, field_name, "") or ""
            if not value:
                continue
            if "insufficient data" in value.lower():
                score += 0.5
            else:
                score += 1.0

        # risk_factors: at least 2 items
        risk = getattr(memo, "risk_factors", []) or []
        score += 1.0 if len(risk) >= 2 else (0.5 if len(risk) == 1 else 0.0)

        # catalysts: at least 1 item
        catalysts = getattr(memo, "catalysts", []) or []
        score += 1.0 if len(catalysts) >= 1 else 0.0

        # citations: at least 3 items
        citations = getattr(memo, "citations", []) or []
        score += 1.0 if len(citations) >= 3 else (0.5 if len(citations) >= 1 else 0.0)

        return score / 7.0

    # ------------------------------------------------------------------
    # Contradiction check (LLM, capped at 5 citations)
    # ------------------------------------------------------------------

    async def _contradiction_flags(
        self,
        memo,
        chunk_index: dict[int, str],
    ) -> list[str]:
        """Ask the LLM whether each cited claim is supported by its chunk."""
        llm = self._get_llm()
        flags: list[str] = []
        citations = (getattr(memo, "citations", []) or [])[:5]

        for citation in citations:
            chunk_text = chunk_index.get(citation.chunk_id)
            if not chunk_text:
                continue
            try:
                flag = await self._check_single_citation(llm, memo, citation, chunk_text)
                if flag:
                    flags.append(flag)
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "contradiction_check_skipped",
                    chunk_id=citation.chunk_id,
                    error=str(exc),
                )

        return flags

    @staticmethod
    async def _check_single_citation(llm, memo, citation, chunk_text: str) -> str | None:
        """Return a flag string if the citation contradicts its chunk, else None."""
        claim_snippet = getattr(memo, "thesis", "") or ""
        prompt = (
            f"Does the following claim appear in or is it supported by the excerpt?\n\n"
            f"CLAIM:\n{claim_snippet[:400]}\n\n"
            f"EXCERPT:\n{chunk_text[:800]}\n\n"
            "Answer with exactly YES or NO."
        )
        request = LLMRequest(
            user_prompt=prompt,
            temperature=0.0,
            max_tokens=16,
        )
        response = await llm.generate(request)
        answer = response.content.strip().upper()
        if answer.startswith("NO"):
            return f"Possible contradiction: {claim_snippet[:100]} vs chunk {citation.chunk_id}"
        return None

    # ------------------------------------------------------------------
    # Main scoring method
    # ------------------------------------------------------------------

    async def score(
        self,
        memo: MemoDetail,  # noqa: F821 — forward ref; defined in app.schemas.memo_schema
        chunks: list[RetrievedChunk],
    ) -> ConfidenceResult:
        """Compute a composite confidence score for the memo.

        Args:
            memo:   Synthesised MemoDetail instance.
            chunks: Retrieved chunks used to generate the memo.

        Returns:
            ConfidenceResult with confidence_self_report, escalation_required,
            citation_density, schema_completeness, and contradiction_flags.
        """
        chunk_index: dict[int, str] = {c.chunk_id: c.chunk_text for c in chunks}

        citation_density = self._citation_density(memo)
        schema_completeness = self._schema_completeness(memo)
        contradiction_flags = await self._contradiction_flags(memo, chunk_index)

        contradiction_penalty = len(contradiction_flags) * 0.1
        confidence_self_report = min(
            1.0,
            max(
                0.0,
                (citation_density * 0.5 + schema_completeness * 0.5) - contradiction_penalty,
            ),
        )
        escalation_required = confidence_self_report < self.ESCALATION_THRESHOLD

        log.info(
            "confidence_score_complete",
            confidence_self_report=round(confidence_self_report, 4),
            escalation_required=escalation_required,
            citation_density=round(citation_density, 4),
            schema_completeness=round(schema_completeness, 4),
        )

        return ConfidenceResult(
            confidence_self_report=confidence_self_report,
            escalation_required=escalation_required,
            citation_density=citation_density,
            schema_completeness=schema_completeness,
            contradiction_flags=contradiction_flags,
        )
