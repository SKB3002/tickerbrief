"""Unit tests for app.services.audit.audit_persistence.AuditPersistence.

Covers:
  - log_event delegates to db.write_returning_id with named params.
  - log_event returns -1 and does not raise when the DB call fails.
"""

from unittest.mock import MagicMock


async def test_log_event_uses_write_returning_id(mock_db: MagicMock) -> None:
    from app.services.audit.audit_persistence import AuditPersistence

    audit = AuditPersistence()
    log_id = await audit.log_event("run-1", "test_agent", "test_action", {"x": 1}, {"y": 2})
    assert log_id == 1
    mock_db.write_returning_id.assert_called_once()


async def test_log_event_does_not_raise_on_db_error(mock_db: MagicMock) -> None:
    from app.services.audit.audit_persistence import AuditPersistence

    mock_db.write_returning_id.side_effect = Exception("db exploded")
    audit = AuditPersistence()
    result = await audit.log_event("run-1", "agent", "action")
    assert result == -1  # graceful failure, no raise
