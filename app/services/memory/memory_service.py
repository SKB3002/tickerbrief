"""Memory service for the Equity Research Agent.

Responsibilities:
  1. ShortTermMemory: pure in-memory session store keyed by run_id. No I/O.
     Ported from memory/short_term.py with full type hints.
  2. MemoryService: async long-term memory backed by the persistent_memory table.
     Ported from memory/long_term.py to async SQLAlchemy via the Database singleton.
     All writes are consent-gated — callers must only invoke write() after receiving
     explicit user approval.
"""

from typing import Any

import structlog

from app.core.database import Database

log = structlog.stdlib.get_logger()

_READ_SQL = "SELECT value FROM persistent_memory WHERE key = :key"

_WRITE_SQL = """
INSERT INTO persistent_memory (key, value, source)
VALUES (:key, :value, :source)
ON CONFLICT (key) DO UPDATE
    SET value  = EXCLUDED.value,
        source = EXCLUDED.source
"""

_LIST_SQL = "SELECT key FROM persistent_memory ORDER BY created_at DESC"

_DELETE_SQL = "DELETE FROM persistent_memory WHERE key = :key"


# ------------------------------------------------------------------
# Short-term memory (in-memory, no I/O)
# ------------------------------------------------------------------


class ShortTermMemory:
    """In-memory session store keyed by run_id. No persistence."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._store: dict[str, Any] = {}

    def add(self, key: str, value: Any) -> None:
        """Store a key-value pair for this session."""
        self._store[key] = value

    def get(self, key: str) -> Any | None:
        """Return the value for key, or None if not present."""
        return self._store.get(key)

    def dump(self) -> dict[str, Any]:
        """Return a shallow copy of the entire session store."""
        return dict(self._store)


# ------------------------------------------------------------------
# Long-term memory (DB-backed, consent-gated)
# ------------------------------------------------------------------


class MemoryService:
    """Long-term memory backed by the persistent_memory table.

    All writes require explicit user consent (persist=True flag).
    Consent is never assumed — see memory_consent_gate.

    Design note:
      The persistent_memory table uses a unique constraint on `key` so
      the UPSERT in write() is safe under concurrent access.
    """

    async def read(self, key: str) -> str | None:
        """Read a value from persistent_memory.

        Args:
            key: The memory key to look up.

        Returns:
            The stored value string, or None if the key does not exist.
        """
        try:
            db = Database.get_instance()
            row = await db.query_one(_READ_SQL, {"key": key})
            value: str | None = row["value"] if row is not None else None
            log.debug("memory_read", key=key, found=row is not None)
            return value
        except Exception:
            log.exception("memory_read_failed", key=key)
            return None

    async def write(self, key: str, value: str, source: str = "user_approved") -> None:
        """Upsert a key-value pair into persistent_memory.

        Only call after explicit user consent. This method does not enforce
        consent itself — the caller (controller or consent gate) is responsible
        for ensuring the user has approved the write.

        Args:
            key:    The memory key.
            value:  The string value to persist.
            source: Origin label, defaults to "user_approved".
        """
        try:
            db = Database.get_instance()
            await db.write(_WRITE_SQL, {"key": key, "value": value, "source": source})
            log.debug("memory_written", key=key, source=source)
        except Exception:
            log.exception("memory_write_failed", key=key, source=source)

    async def list_keys(self) -> list[str]:
        """Return all keys in persistent_memory, ordered by created_at DESC.

        Returns:
            List of key strings. Empty list on DB failure.
        """
        try:
            db = Database.get_instance()
            rows = await db.query(_LIST_SQL)
            keys = [row["key"] for row in rows]
            log.debug("memory_keys_listed", count=len(keys))
            return keys
        except Exception:
            log.exception("memory_list_keys_failed")
            return []

    async def delete(self, key: str) -> bool:
        """Delete a key from persistent_memory.

        Args:
            key: The memory key to remove.

        Returns:
            True if a row was deleted, False if the key did not exist or on failure.
        """
        try:
            db = Database.get_instance()
            affected = await db.write(_DELETE_SQL, {"key": key})
            deleted = affected > 0
            log.debug("memory_deleted", key=key, deleted=deleted)
            return deleted
        except Exception:
            log.exception("memory_delete_failed", key=key)
            return False
