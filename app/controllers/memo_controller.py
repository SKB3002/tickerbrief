"""Memo controller — orchestrates memo generation, persistence, and audit logging.

Layer contract:
  - Raises HTTPException; services and persistence raise domain exceptions.
  - Does NOT contain business logic — delegates to run_memo_graph and MemoPersistence.
  - Does NOT touch the database directly.
"""

import uuid

import structlog
from fastapi import HTTPException

from app.schemas.memo_schema import MemoDetail, MemoRequest, MemoSummary
from app.services.audit.audit_persistence import AuditPersistence
from app.services.memo.graph import run_memo_graph
from app.services.memo.memo_persistence import MemoPersistence

log = structlog.stdlib.get_logger()


class MemoController:
    """Thin orchestrator for memo creation and retrieval flows."""

    async def create_memo(self, request: MemoRequest) -> MemoDetail:
        """Generate a new research memo, persist it, and return the full MemoDetail.

        Steps:
          1. Generate a unique run_id.
          2. Run the LangGraph memo pipeline.
          3. Persist memo row and citations.
          4. Append an audit event.
          5. Return the MemoDetail.

        Args:
            request: MemoRequest with ticker_or_name, optional question/event_trigger.

        Returns:
            Fully populated MemoDetail.

        Raises:
            HTTPException(500): If memo generation fails unexpectedly.
        """
        run_id = str(uuid.uuid4())

        try:
            memo = await run_memo_graph(request, run_id)
        except Exception as exc:
            log.exception("memo_graph_failed", run_id=run_id, ticker=request.ticker_or_name)
            raise HTTPException(
                status_code=500,
                detail="Memo generation failed. Check logs for details.",
            ) from exc

        persistence = MemoPersistence()
        memo_id = await persistence.save_memo(memo)
        await persistence.save_citations(memo_id, memo.citations)

        log.info(
            "memo_created",
            run_id=run_id,
            canonical_ticker=memo.canonical_ticker,
            loop_iterations=memo.loop_iterations,
        )

        await AuditPersistence().log_event(
            run_id=run_id,
            agent_name="memo_controller",
            action="create_memo_complete",
            input_data={"ticker": request.ticker_or_name},
            output_data={"memo_id": memo_id, "loop_iterations": memo.loop_iterations},
        )

        return memo

    async def get_memo(self, memo_id: int) -> MemoDetail:
        """Retrieve a memo by its integer memo_id.

        Args:
            memo_id: Primary key of the memo row.

        Returns:
            Full MemoDetail.

        Raises:
            HTTPException(404): If no memo exists with that memo_id.
        """
        memo = await MemoPersistence().get_memo_by_id(memo_id)
        if memo is None:
            raise HTTPException(status_code=404, detail=f"Memo {memo_id} not found.")
        return memo

    async def list_memos(self, limit: int = 20, offset: int = 0) -> list[MemoSummary]:
        """Return a paginated list of memo summaries ordered by creation time DESC.

        Args:
            limit:  Maximum number of results (capped at router layer).
            offset: Number of rows to skip.

        Returns:
            List of MemoSummary objects.
        """
        return await MemoPersistence().list_memos(limit=limit, offset=offset)
