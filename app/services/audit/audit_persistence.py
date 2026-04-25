"""Async audit persistence layer for the Equity Research Agent.

Responsibilities:
  1. Append immutable audit log entries for every agent action (no UPDATE, no DELETE).
  2. Async SQLAlchemy via the Database singleton (named params, no string formatting).
  3. Provide a read helper to retrieve all events for a given run_id.
  4. Never re-raise on write failure — audit errors must not break the main flow.

Design note:
  The audit_logs table is append-only. run_id links all events produced during
  a single memo generation run.
"""

import json
from typing import Any

import structlog

from app.core.database import Database

log = structlog.stdlib.get_logger()

_INSERT_SQL = """
INSERT INTO audit_logs (run_id, agent_name, action, input_data, output_data, created_at)
VALUES (:run_id, :agent_name, :action, :input_data::jsonb, :output_data::jsonb, NOW())
RETURNING id
"""

_SELECT_SQL = """
SELECT id, run_id, agent_name, action, input_data, output_data, created_at
FROM audit_logs
WHERE run_id = :run_id
ORDER BY created_at ASC
"""


class AuditPersistence:
    """Immutable audit log writer. Every agent action is persisted here.

    Design: append-only. No updates, no deletes. run_id links all
    events from a single memo generation.
    """

    async def log_event(
        self,
        run_id: str,
        agent_name: str,
        action: str,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
    ) -> int:
        """Append an audit event to audit_logs.

        Args:
            run_id:      Unique identifier for the current memo generation run.
            agent_name:  Name of the agent performing the action.
            action:      Short descriptor for the action (e.g. "fetch_filings").
            input_data:  Optional dict of inputs to the action.
            output_data: Optional dict of outputs produced by the action.

        Returns:
            The new log_id (integer primary key of the inserted row).
            Returns -1 on DB failure so the caller is not interrupted.
        """
        try:
            db = Database.get_instance()
            log_id = await db.write_returning_id(
                _INSERT_SQL,
                {
                    "run_id": run_id,
                    "agent_name": agent_name,
                    "action": action,
                    "input_data": json.dumps(input_data or {}),
                    "output_data": json.dumps(output_data or {}),
                },
            )
            log.debug(
                "audit_event_written",
                run_id=run_id,
                agent_name=agent_name,
                action=action,
                log_id=log_id,
            )
            return log_id
        except Exception:
            log.exception(
                "audit_write_failed",
                run_id=run_id,
                agent_name=agent_name,
                action=action,
            )
            return -1

    async def get_events_for_run(self, run_id: str) -> list[dict[str, Any]]:
        """Retrieve all audit events for a run, ordered by created_at ASC.

        Args:
            run_id: The run identifier to query.

        Returns:
            List of row dicts. Empty list if no events exist or on DB failure.
        """
        try:
            db = Database.get_instance()
            rows = await db.query(_SELECT_SQL, {"run_id": run_id})
            return rows
        except Exception:
            log.exception("audit_read_failed", run_id=run_id)
            return []
