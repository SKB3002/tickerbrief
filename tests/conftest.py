"""Shared fixtures and test configuration for the Equity Research Agent test suite.

Responsibilities:
  1. Set dummy env vars before any app import so Settings validation passes in CI.
  2. Provide an async HTTP test client via the `client` fixture.
  3. Provide mock fixtures for AuditPersistence, LLMService, and Database singleton.
"""

import os

# ------------------------------------------------------------------
# Stub required env vars BEFORE any app module is imported.
# This prevents pydantic_settings from raising ValidationError in CI
# where no .env file exists.
# ------------------------------------------------------------------
os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "5432")
os.environ.setdefault("DB_USER", "test")
os.environ.setdefault("DB_PASSWORD", "test")
os.environ.setdefault("DB_NAME", "test")
os.environ.setdefault("GROQ_API_KEY", "test-groq-key")
os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")
os.environ.setdefault("LANGFUSE_PUBLIC_KEY", "test-lf-pk")
os.environ.setdefault("LANGFUSE_SECRET_KEY", "test-lf-sk")

from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client with DB fully mocked via dependency overrides.

    Patches Database.get_instance so the lifespan verify_connection()
    call does not attempt a real Postgres connection during tests.
    """
    with patch("app.core.database.Database.get_instance") as mock_get:
        db_mock = MagicMock()
        db_mock.verify_connection = AsyncMock(return_value=None)
        db_mock.query = AsyncMock(return_value=[])
        db_mock.query_one = AsyncMock(return_value=None)
        db_mock.write = AsyncMock(return_value=1)
        db_mock.write_returning_id = AsyncMock(return_value=1)
        db_mock.write_many = AsyncMock(return_value=0)
        mock_get.return_value = db_mock

        app = create_app()
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac


@pytest.fixture
def mock_audit() -> MagicMock:
    """Mock AuditPersistence so tests don't need a real DB."""
    with patch("app.services.audit.audit_persistence.AuditPersistence") as mock:
        mock.return_value.log_event = AsyncMock(return_value=1)
        mock.return_value.get_events_for_run = AsyncMock(return_value=[])
        yield mock.return_value


@pytest.fixture
def mock_llm_service() -> MagicMock:
    """Mock LLMService that returns a canned LLMResponse without calling any provider."""
    from app.services.llm.base import LLMResponse

    mock = MagicMock()
    mock.generate = AsyncMock(
        return_value=LLMResponse(
            content="Mock LLM response",
            model="mock-model",
            input_tokens=10,
            output_tokens=20,
        )
    )
    mock.generate_structured = AsyncMock(return_value=None)  # callers override as needed
    return mock


@pytest.fixture
def mock_db() -> MagicMock:
    """Mock Database singleton so integration tests don't need a real Postgres."""
    with patch("app.core.database.Database.get_instance") as mock_get:
        db_mock = MagicMock()
        db_mock.query = AsyncMock(return_value=[])
        db_mock.query_one = AsyncMock(return_value=None)
        db_mock.write = AsyncMock(return_value=1)
        db_mock.write_returning_id = AsyncMock(return_value=1)
        db_mock.write_many = AsyncMock(return_value=0)
        mock_get.return_value = db_mock
        yield db_mock
