"""Retrieval controller — orchestrates ticker resolution + hybrid retrieval.

Layer contract:
  - Raises HTTPException; services raise domain exceptions (ValueError).
  - Does NOT contain business logic — delegates entirely to services.
  - Does NOT touch the database directly.
"""

import structlog
from fastapi import HTTPException

from app.schemas.retrieval_schema import HybridRetrievalResult
from app.services.retrieval.hybrid_retriever import HybridRetriever
from app.services.ticker.resolver_service import resolve_ticker

log = structlog.stdlib.get_logger()


class RetrievalController:
    """Thin orchestrator for the retrieval preview flow."""

    async def preview(
        self,
        ticker_or_name: str,
        question: str,
    ) -> HybridRetrievalResult:
        """Resolve ticker then run hybrid retrieval.

        Args:
            ticker_or_name: User-supplied ticker symbol or company name.
            question:       Analyst question to retrieve context for.

        Returns:
            HybridRetrievalResult with ranked chunks.

        Raises:
            HTTPException(404): When the ticker cannot be resolved.
        """
        try:
            resolved = await resolve_ticker(ticker_or_name)
        except ValueError as exc:
            log.warning("ticker_not_found", input=ticker_or_name)
            raise HTTPException(status_code=404, detail="ticker not found") from exc

        retriever = HybridRetriever()
        return await retriever.retrieve(
            query=question,
            ticker_filter=resolved.canonical_ticker,
        )
