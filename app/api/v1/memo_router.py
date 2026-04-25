"""Memo router — exposes research memo endpoints.

POST   /api/v1/memos          → generate a new memo
GET    /api/v1/memos/{memo_id} → retrieve a memo by ID
GET    /api/v1/memos           → paginated list of memo summaries
"""

from fastapi import APIRouter, Query

from app.controllers.memo_controller import MemoController
from app.schemas.memo_schema import MemoDetail, MemoRequest, MemoSummary

memo_router = APIRouter(prefix="/memos", tags=["memos"])

_controller = MemoController()


@memo_router.post("", response_model=MemoDetail, status_code=201)
async def create_memo(request: MemoRequest) -> MemoDetail:
    """Generate a new equity research memo for the given ticker or company name.

    Runs the full sufficiency loop, synthesises a structured memo, and persists
    the result. Returns the full MemoDetail on success.

    Args:
        request: JSON body with ``ticker_or_name``, optional ``question`` and
                 ``event_trigger`` fields.

    Returns:
        Fully populated MemoDetail (HTTP 201).
    """
    return await _controller.create_memo(request)


@memo_router.get("/{memo_id}", response_model=MemoDetail)
async def get_memo(memo_id: int) -> MemoDetail:
    """Retrieve a previously generated memo by its integer ID.

    Args:
        memo_id: Integer primary key of the memo.

    Returns:
        Full MemoDetail (HTTP 200).

    Raises:
        404: If no memo exists with that ID.
    """
    return await _controller.get_memo(memo_id)


@memo_router.get("", response_model=list[MemoSummary])
async def list_memos(
    limit: int = Query(20, le=100, ge=1),
    offset: int = Query(0, ge=0),
) -> list[MemoSummary]:
    """Return a paginated list of memo summaries ordered by creation time (newest first).

    Args:
        limit:  Number of results to return (1–100, default 20).
        offset: Number of rows to skip (default 0).

    Returns:
        List of MemoSummary objects.
    """
    return await _controller.list_memos(limit=limit, offset=offset)
