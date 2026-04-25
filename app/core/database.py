"""Async SQLAlchemy database singleton for the Equity Research Agent.

Responsibilities:
  1. Maintain one SQLAlchemy async engine per named database (singleton per db_name).
  2. Expose typed helper methods for common SQL operations (query, write, transaction).
  3. Use named SQL parameters exclusively (:param_name) — never string formatting.
  4. Log connectivity events so startup health can be verified from logs alone.
"""

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

log = structlog.stdlib.get_logger()

# Module-level registry of Database instances keyed by db_name.
_instances: dict[str, "Database"] = {}


class Database:
    """Async database client wrapping a single SQLAlchemy engine + session factory."""

    def __init__(self, database_url: str) -> None:
        self._engine = create_async_engine(
            database_url,
            pool_size=10,
            max_overflow=5,
            pool_recycle=3600,
            pool_pre_ping=True,
            pool_timeout=30,
        )
        self._session_factory = async_sessionmaker(
            self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    # ------------------------------------------------------------------
    # Singleton factory
    # ------------------------------------------------------------------

    @classmethod
    def get_instance(cls, db_name: str = "default") -> "Database":
        """Return the singleton Database for the given db_name, creating it if needed."""
        if db_name not in _instances:
            _instances[db_name] = cls(settings.get_async_database_url())
        return _instances[db_name]

    # ------------------------------------------------------------------
    # Read helpers
    # ------------------------------------------------------------------

    async def query(
        self,
        sql: str,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a SELECT and return all matching rows as dicts."""
        async with self._session_factory() as session:
            result = await session.execute(text(sql), params or {})
            return [dict(row._mapping) for row in result.fetchall()]

    async def query_one(
        self,
        sql: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Execute a SELECT and return the first matching row, or None."""
        async with self._session_factory() as session:
            result = await session.execute(text(sql), params or {})
            row = result.fetchone()
            return dict(row._mapping) if row is not None else None

    # ------------------------------------------------------------------
    # Write helpers
    # ------------------------------------------------------------------

    async def write(
        self,
        sql: str,
        params: dict[str, Any] | None = None,
    ) -> int:
        """Execute an INSERT / UPDATE / DELETE and return the affected row count."""
        async with self._session_factory() as session:
            async with session.begin():
                result = await session.execute(text(sql), params or {})
                return result.rowcount

    async def write_returning_id(
        self,
        sql: str,
        params: dict[str, Any] | None = None,
    ) -> int:
        """Execute an INSERT … RETURNING id and return the new auto-increment ID."""
        async with self._session_factory() as session:
            async with session.begin():
                result = await session.execute(text(sql), params or {})
                row = result.fetchone()
                if row is None:
                    raise RuntimeError("INSERT … RETURNING returned no row")
                return int(row[0])

    async def write_many(
        self,
        sql: str,
        params: list[dict[str, Any]],
    ) -> int:
        """Execute a batch INSERT and return the total affected row count."""
        async with self._session_factory() as session:
            async with session.begin():
                result = await session.execute(text(sql), params)
                return result.rowcount

    # ------------------------------------------------------------------
    # Transaction context manager
    # ------------------------------------------------------------------

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """Yield an AsyncSession inside an explicit transaction.

        Commits on clean exit, rolls back on any exception.

        Usage::

            async with db.transaction() as session:
                await session.execute(text("UPDATE ..."), {...})
                await session.execute(text("DELETE ..."), {...})
        """
        async with self._session_factory() as session:
            async with session.begin():
                yield session

    # ------------------------------------------------------------------
    # Connectivity verification (called from lifespan)
    # ------------------------------------------------------------------

    async def verify_connection(self, db_name: str = "default") -> None:
        """Attempt a lightweight query and log the result."""
        try:
            await self.query_one("SELECT 1")
            log.info("database_connected", db_name=db_name)
        except Exception:
            log.warning("database_unreachable", db_name=db_name)
            raise
