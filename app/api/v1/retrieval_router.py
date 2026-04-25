"""Retrieval router — exposes the hybrid retrieval preview endpoint.

POST /api/v1/retrieval/preview
  Body:   RetrievalPreviewRequest  {"ticker": str, "question": str}
  Return: HybridRetrievalResult
"""

from fastapi import APIRouter

from app.controllers.retrieval_controller import RetrievalController
from app.schemas.retrieval_schema import HybridRetrievalResult, RetrievalPreviewRequest

retrieval_router = APIRouter(prefix="/retrieval", tags=["retrieval"])

_controller = RetrievalController()


@retrieval_router.post("/preview", response_model=HybridRetrievalResult)
async def retrieval_preview(body: RetrievalPreviewRequest) -> HybridRetrievalResult:
    """Return the top hybrid-retrieved chunks for a ticker + question pair.

    Resolves the ticker (symbol or company name), runs BM25 + dense search,
    and fuses results via Reciprocal Rank Fusion.

    Args:
        body: JSON body with ``ticker`` and ``question`` fields.

    Returns:
        HybridRetrievalResult containing ranked chunks and timing metadata.
    """
    return await _controller.preview(
        ticker_or_name=body.ticker,
        question=body.question,
    )
