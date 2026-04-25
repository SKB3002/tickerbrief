# Coding Practices - APGuru Analytics Dashboard

> A single-page reference for writing consistent, high-quality code in this project.
> Optimized for both human and AI-assisted development.

---

## Table of Contents

1. [Project Philosophy](#1-project-philosophy)
2. [Code Organization](#2-code-organization)
3. [Python & FastAPI Conventions](#3-python--fastapi-conventions)
4. [Database & ORM](#4-database--orm)
5. [API Design](#5-api-design)
6. [LLM Integration](#6-llm-integration)
7. [Testing](#7-testing)
8. [Logging & Observability](#8-logging--observability)
9. [Configuration](#9-configuration)
10. [Docker & Deployment](#10-docker--deployment)
11. [Code Quality](#11-code-quality)
12. [Security](#12-security)
13. [Quick Reference](#13-quick-reference)

---

## 1. Project Philosophy

This project follows an **AI-first development** approach inspired by the [AI Engineering Framework](inspiration.md). The core idea: structure code so that both humans and AI tools can understand, modify, and verify it with minimal assumptions and minimal context.

### Reduce Assumptions

- **Type everything.** Every function has parameter types and a return type. Every Pydantic field has a description where it faces external consumers.
- **Use enums, not magic strings.** Error types, statuses, and modes are defined as enums or constant dicts (e.g., `ErrorType`, `ERROR_TYPE_META`).
- **Prefer the standard way.** Pick well-known frameworks (FastAPI, SQLAlchemy, Pydantic) and follow their documented patterns. Avoid custom abstractions when the framework provides one.
- **Fail fast.** Required config fields use `Field(...)` so the app crashes on startup if a value is missing, not at runtime when a request hits the code path.
- **Name things verbosely.** `student_prev_accuracy` not `prev_acc`. `error_analysis_persistence` not `ea_persist`. Clarity over brevity.

### Reduce Context

- **This document is the single source of truth** for coding conventions. Domain-specific docs live in `docs/`.
- **Co-locate related information.** If a feature requires an obvious change to file A, then documentation for that type of change belongs near file A (module docstrings, inline comments), not in a separate wiki.
- **Keep modules self-contained.** Each service file should be understandable by reading only itself and its immediate imports. Avoid deep dependency chains.
- **Flat structure.** No directory nesting deeper than 2 levels inside `app/`.

### AI-Augmented Development

- **Layered architecture** (Router -> Controller -> Service -> Database) means an AI tool can modify one layer without understanding the others.
- **Prompt templates** live in `app/prompts/` as named Python constants, not inline strings. This makes them easy to find and modify.
- **Verification-friendly code.** Tests, type hints, and structured logging make it trivial to verify whether an AI-generated change is correct.

---

## 2. Code Organization

```
app/
  api/
    router.py              # Central router - registers all sub-routers
    v1/                    # Versioned routers (one file per feature)
  controllers/             # Orchestration: calls services, raises HTTPException
  services/                # Business logic (pure functions where possible)
    llm/                   # LLM provider abstraction (ABC + factory + implementations)
  schemas/                 # Pydantic models for API request/response
  prompts/                 # LLM prompt templates as Python string constants
  core/                    # Singletons: config, database, logging
  middleware/              # ASGI middleware (request logging)
  main.py                  # App factory (create_app) + lifespan
alembic/                   # Database migrations
  versions/                # Migration scripts (sequential: 001_, 002_, ...)
scripts/                   # One-off analysis and data processing scripts
tests/
  unit/                    # Pure function tests (minimal/no mocking)
  integration/             # HTTP endpoint tests (mock persistence layer)
  conftest.py              # Shared fixtures and helpers
nginx/                     # Reverse proxy configuration
docs/                      # Supplementary documentation
```

### Where New Files Go

| What you're adding | Where it goes | Register it in |
|---|---|---|
| New REST endpoint | `app/api/v1/{feature}_router.py` | `app/api/router.py` |
| Controller logic | `app/controllers/{feature}_controller.py` | Imported by the router |
| Business logic | `app/services/{feature}_service.py` | Called by controller |
| DB read/write orchestration | `app/services/{feature}_persistence.py` | Called by controller |
| Pydantic schemas | `app/schemas/{feature}_schema.py` | Imported by router + controller |
| New LLM provider | `app/services/llm/{provider}_service.py` | `app/services/llm/factory.py` |
| LLM prompt template | `app/prompts/{feature}_prompt.py` | Imported by the service that uses it |
| Alembic migration | `alembic/versions/{NNN}_{description}.py` | Auto-discovered by Alembic |
| Unit test | `tests/unit/test_{function_name}.py` | Auto-discovered by pytest |
| Integration test | `tests/integration/test_{feature}_endpoints.py` | Auto-discovered by pytest |
| Configuration setting | `app/core/config.py` | Also add to `.env.example` |

---

## 3. Python & FastAPI Conventions

### Naming

| Thing | Convention | Example |
|---|---|---|
| Functions & variables | `snake_case` | `classify_single_response` |
| Classes | `PascalCase` | `AsyncGeminiService`, `RequestLoggingMiddleware` |
| Constants | `UPPER_SNAKE` | `SAT_COURSE_ID = 1`, `LLM_CONFIDENCE_THRESHOLD` |
| Router variables | `router` (primary), descriptive for auxiliary | `modes_router` |
| Files & modules | `snake_case` | `error_analysis_router.py` |

### Type Hints

Use Python 3.11+ union syntax everywhere:

```python
# Good
def get_run(student_id: int, run_id: int | None = None) -> dict[str, Any] | None:

# Bad
def get_run(student_id: int, run_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
```

Type every function parameter, return type, and class attribute. No exceptions.

### Async by Default

All route handlers, database operations, and LLM calls use `async def`. Use sync `def` only for pure computation with zero I/O:

```python
# Async - has I/O (database, network, file)
async def trigger_analysis(student_id: int, body: ErrorAnalysisRequest) -> ErrorAnalysisRunResponse:

# Sync - pure computation, no I/O
def classify_single_response(row: dict) -> str:
```

### Imports

Use absolute imports from the `app.` package:

```python
from app.core.config import settings
from app.core.database import Database
from app.services.llm.base import LLMService
from app.schemas.error_analysis_schema import ErrorAnalysisRunResponse
```

### Module Docstrings

Every `.py` file starts with a triple-quote docstring explaining its purpose:

```python
"""Router for error analysis endpoints."""

"""Reusable async retry decorator for LLM service calls."""

"""Custom exceptions for the LLM service layer."""
```

For complex modules, include a responsibilities list:

```python
"""Persistence layer for error analysis runs and flags.

Responsibilities:
  1. Create analysis runs in the database
  2. Persist heuristic classification results
  3. Queue LLM-based deep analysis as background tasks
  4. Provide read methods for controllers
  5. Update run status on completion or failure
"""
```

### Internal Models vs API Models

- **`dataclass`** for internal state passed between functions within a service.
- **Pydantic `BaseModel`** for API request/response schemas and LLM structured output.

---

## 4. Database & ORM

### The Database Singleton

All database access goes through the `Database` singleton in `app/core/database.py`. Do not create engines or sessions manually.

```python
from app.core.database import Database

db = Database.get_instance()            # default database
db = Database.get_instance("other_db")  # different database
```

### Read Operations

```python
# Multiple rows
rows = await db.query(
    "SELECT * FROM users WHERE active = :active AND role = :role",
    {"active": 1, "role": "student"}
)
# rows: list[dict[str, Any]]

# Single row
row = await db.query_one(
    "SELECT * FROM runs WHERE id = :id",
    {"id": run_id}
)
# row: dict[str, Any] | None
```

### Write Operations

```python
# Single write (returns affected row count)
count = await db.write(
    "UPDATE runs SET status = :status WHERE id = :id",
    {"status": "completed", "id": run_id}
)

# Insert returning auto-increment ID
new_id = await db.write_returning_id(
    "INSERT INTO runs (student_id, status) VALUES (:sid, :status)",
    {"sid": 1, "status": "pending"}
)

# Batch insert
count = await db.write_many(
    "INSERT INTO flags (run_id, error_type) VALUES (:rid, :etype)",
    [{"rid": 1, "etype": "CARELESS"}, {"rid": 1, "etype": "GUESSING"}]
)
```

### Transactions

Use the transaction context manager for multi-statement atomicity:

```python
async with db.transaction() as session:
    await session.execute(text("UPDATE users SET active = 0 WHERE id = :id"), {"id": 5})
    await session.execute(text("DELETE FROM tokens WHERE user_id = :id"), {"id": 5})
    # Commits on success, rolls back on exception
```

### SQL Rules

- **Always use named parameters** (`:param_name`). Never use string formatting, f-strings, or `%s` in SQL.
- **Wrap raw SQL** with `text()` when using sessions directly. The `Database` methods handle this automatically.
- **Keep queries in the persistence layer.** Controllers and routers never write SQL.

### Alembic Migrations

- Files use sequential numbering: `001_add_error_analysis_tables.py`, `002_add_indexes.py`
- Always include both `upgrade()` and `downgrade()` functions
- Index naming convention: `idx_{table}_{columns}` (e.g., `idx_runs_student_status`)
- Column type conventions:
  - `BigInteger` for IDs and foreign keys
  - `Numeric(5,4)` for confidence/probability scores
  - `JSON` for flexible evidence blobs
  - `Enum` for status fields
  - `String(30)` for short classifiers
  - `Text` for error messages and descriptions

### Connection Pool

The pool is configured in `Database.__init__` with sensible defaults:

| Setting | Value | Notes |
|---|---|---|
| `pool_size` | 10 | Base number of connections |
| `max_overflow` | 5 | Extra connections under load |
| `pool_recycle` | 3600 | Recycle connections every hour |
| `pool_pre_ping` | True | Test connections before use |
| `pool_timeout` | 30 | Wait time for available connection |

Do not override these without load testing.

---

## 5. API Design

### URL Patterns

```
/{resource_plural}/{id}/{sub_resource}

/students/{student_id}/error-analysis              # GET latest, POST trigger
/students/{student_id}/error-analysis/{run_id}     # GET specific run
/students/{student_id}/error-analysis/staleness     # GET freshness check
/students/{student_id}/error-analysis/distribution  # GET error distribution
/students/error-analysis/modes                      # GET static metadata
```

### Versioned Prefix

All routes are mounted under `settings.api_prefix` (default: `/api/v1`). The central router at `app/api/router.py` aggregates all sub-routers.

### Router Organization

One file per feature in `app/api/v1/`. Register static/metadata routes on a separate router before parameterized routes to avoid path conflicts:

```python
# Static metadata router (no {student_id})
modes_router = APIRouter(
    prefix="/students/error-analysis",
    tags=["Error Analysis"],
)

# Student-scoped router
router = APIRouter(
    prefix="/students/{student_id}/error-analysis",
    tags=["Error Analysis"],
)
```

Register `modes_router` before `router` in the central router.

### Controller Layer

Controllers live in `app/controllers/`. They:
- Orchestrate service calls
- Construct Pydantic response objects
- Raise `HTTPException` for error cases

**Services never raise `HTTPException`.** That is the controller's job.

```python
# Controller pattern
async def get_run(student_id: int, run_id: int) -> ErrorAnalysisDetailResponse:
    result = await _persistence.get_run_detail(student_id, run_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    return ErrorAnalysisDetailResponse(**result)
```

### Pydantic Response Models

Every endpoint declares `response_model=SomeSchema`:

```python
@router.post("", response_model=ErrorAnalysisRunResponse, status_code=201)
async def trigger_analysis(student_id: int, body: ErrorAnalysisRequest):
```

### Query Parameters

Use `Query(default=...)` for optional filters:

```python
@router.get("/distribution", response_model=ErrorDistributionResponse)
async def get_error_distribution(
    student_id: int,
    mode: str = Query(default="recent_tests"),
    course_id: int | None = Query(default=None),
    section_id: int | None = Query(default=None),
):
```

### Status Codes

| Action | Code |
|---|---|
| POST creates a resource | `201` |
| Successful GET | `200` |
| Resource not found | `404` |
| Invalid parameters | `400` |

---

## 6. LLM Integration

### Architecture

```
LLMService (ABC)           # app/services/llm/base.py
  |
  +-- AsyncGeminiService   # app/services/llm/gemini_service.py
  +-- (future providers)
  |
LLMFactory                 # app/services/llm/factory.py
  get_llm_service()        # Returns concrete provider based on settings
```

### Abstract Base

```python
class LLMService(ABC):
    @abstractmethod
    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Free-form text generation."""

    @abstractmethod
    async def generate_structured(self, request: LLMRequest, response_model: Type[T]) -> T:
        """JSON generation parsed into a Pydantic model."""
```

### Adding a New Provider

1. Create `app/services/llm/{provider}_service.py` implementing `LLMService`
2. Add an `_map_{provider}_error()` function that converts SDK exceptions to `LLMError` subclasses
3. Add an `if` branch in `app/services/llm/factory.py`
4. Add the API key field to `app/core/config.py` and `.env.example`

### Retry Decorator

Use `@llm_retry` for all LLM calls. It provides exponential backoff with jitter:

```python
@llm_retry(error_mapper=_map_gemini_error)
async def generate(self, request: LLMRequest) -> LLMResponse:
    ...
```

Retry behavior:
- **Retries on:** `LLMRateLimitError`, `LLMTimeoutError`, `asyncio.TimeoutError`
- **Does NOT retry on:** `LLMResponseParseError` (immediate raise), generic `LLMError` (immediate raise)
- **Respects `retry_after`** from rate-limit headers when available
- **Caps delay at 60s**, adds 0-25% jitter

### Exception Hierarchy

```
LLMError (base)
  +-- LLMRateLimitError    # HTTP 429, has retry_after
  +-- LLMTimeoutError      # Call exceeded timeout
  +-- LLMResponseParseError # JSON/schema validation failed
```

### Prompt Management

Prompts live in `app/prompts/` as module-level string constants:

```python
# app/prompts/error_classification_fallback.py
ERROR_CLASSIFICATION_PROMPT = """
Classify the following student response error...
Output format: JSON matching the schema below.
{schema}
"""
```

Rules:
- One file per feature/use case
- Use clear variable names: `TUTOR_FEEDBACK_SYSTEM_PROMPT`, `ERROR_CLASSIFICATION_PROMPT`
- Include explicit output format instructions in the prompt
- Keep enum values in sync with Pydantic schema definitions

### Background LLM Processing

For long-running LLM work, use `asyncio.create_task()` and update the database status on completion/failure:

```python
task = asyncio.create_task(_run_llm_phase(run_id, questions))
# The background task updates DB status to "completed" or "failed"
```

---

## 7. Testing

### Framework

- **pytest** + **pytest-asyncio** with `asyncio_mode = "auto"` in `pyproject.toml`
- No need for `@pytest.mark.asyncio` decorators - all async tests run automatically

### Directory Structure

```
tests/
  unit/           # Pure function tests - no mocking needed
  integration/    # HTTP endpoint tests - mock persistence layer
  conftest.py     # Shared fixtures and helpers
```

### Test Naming

```python
# Unit tests: test_{feature}_{condition}
def test_careless_triggered()
def test_careless_blocked_by_hard_question()

# Integration tests: test_{action}_returns_{status_code}
async def test_trigger_returns_201(client, mock_persistence)
async def test_get_latest_returns_404(client, mock_persistence)
```

### Key Fixtures (from `tests/conftest.py`)

**`make_row(**overrides)`** - Builds test input data with sensible defaults:

```python
row = make_row(difficulty=0.3, student_prev_accuracy=0.8)
result = classify_single_response(row)
```

**`client`** - Async HTTP client with DB fully mocked:

```python
async def test_trigger_returns_201(client, mock_persistence):
    mock_persistence.trigger_analysis.return_value = MOCK_RUN_RESULT
    resp = await client.post("/api/v1/students/1/error-analysis", json={...})
    assert resp.status_code == 201
```

**`mock_persistence`** - Patches the persistence layer in the controller:

```python
async def test_get_latest_returns_404(client, mock_persistence):
    mock_persistence.get_latest_analysis.return_value = None
    resp = await client.get("/api/v1/students/1/error-analysis")
    assert resp.status_code == 404
```

### conftest.py Pattern

Set dummy env vars **before** any app import to prevent `Settings` validation errors:

```python
import os
os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_USER", "test")
os.environ.setdefault("DB_PASSWORD", "test")
```

### Running Tests

```bash
pytest                    # All tests
pytest tests/unit/        # Unit only
pytest tests/integration/ # Integration only
pytest -x                 # Stop on first failure
pytest -v                 # Verbose output
```

---

## 8. Logging & Observability

### Setup

Logging is configured in `app/core/logging.py` via `setup_logging()`, called once in `create_app()`.

- **Debug mode** (`DEBUG=true`): `ConsoleRenderer()` - colored, human-readable
- **Production** (`DEBUG=false`): `JSONRenderer()` - one JSON line per event, CloudWatch-compatible

### Using structlog

Get a logger at module level:

```python
import structlog

log = structlog.stdlib.get_logger()
```

### Event Naming

Use `snake_case`, descriptive event names. Never generic names like `"info"` or `"log"`:

```python
# Good
log.info("database_connected", db_name=settings.db_name)
log.warning("llm_retrying", attempt=2, delay=4.5, error_type="LLMRateLimitError")
log.info("request_handled", method="GET", path="/api/v1/health", status_code=200, duration_ms=12.5)

# Bad
log.info("connected")
log.info(f"Retrying LLM call, attempt {attempt}")
```

### Structured Data

Pass all context as keyword arguments. Never use f-strings or `.format()` in log messages:

```python
# Good
log.info("analysis_complete", run_id=42, student_id=1, total_flags=15)

# Bad
log.info(f"Analysis complete for run {run_id}")
```

### Request Tracing

The `RequestLoggingMiddleware` generates an 8-char hex `request_id`, binds it to structlog contextvars, and returns it in the `X-Request-ID` response header. All logs within a request automatically include `request_id`.

### Log Levels

| Level | Use for |
|---|---|
| `DEBUG` | Query timing, per-question LLM details, internal state dumps |
| `INFO` | Lifecycle events, request handling, successful operations |
| `WARNING` | Degraded state (DB unreachable, cache miss, retry in progress) |
| `ERROR` | Unhandled failures, use `log.exception()` to include traceback |

### Exceptions

Use `log.exception()` which automatically includes the traceback:

```python
except Exception:
    log.exception("request_failed", method=request.method, path=request.url.path)
    raise
```

---

## 9. Configuration

### Pydantic Settings

All configuration is managed through `app/core/config.py` using Pydantic `BaseSettings`:

```python
class Settings(BaseSettings):
    db_host: str = Field(...)                  # Required - app crashes if missing
    db_port: int = Field(default=3306)         # Optional with default
    gemini_api_key: str | None = Field(default=None)  # Optional, nullable

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )
```

### Singleton Access

```python
from app.core.config import settings

# Use anywhere
settings.db_host
settings.llm_provider
settings.get_async_database_url()
```

### Adding a New Setting

1. Add the field to `Settings` class with type hint and `Field()`
2. Add a placeholder to `.env.example`
3. Add the value to your local `.env`

### Environment Variables

| Category | Variables |
|---|---|
| App | `ENV`, `APP_NAME`, `DEBUG`, `API_PREFIX`, `LOG_LEVEL` |
| Database | `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` |
| LLM | `LLM_PROVIDER`, `LLM_MODEL`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` |
| LLM Tuning | `LLM_TEMPERATURE`, `LLM_MAX_TOKENS`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `LLM_RETRY_BASE_DELAY` |
| Deployment | `GUNICORN_WORKERS` |

### Secrets

- `.env` is in `.gitignore`. Never commit it.
- `.env.example` is committed and must stay in sync with `config.py`.
- Access secrets only via `settings.{field_name}`. Never read `os.environ` directly in application code.

---

## 10. Docker & Deployment

### Dockerfile

- Base image: `python:3.11-slim`
- Only copies `app/` and `gunicorn.conf.py` (tests and docs excluded)
- Runs via Gunicorn with `UvicornWorker`

### Docker Compose Services

| Service | Image | Port | Purpose |
|---|---|---|---|
| `app` | Built from Dockerfile | 8080 (internal) | FastAPI application |
| `nginx` | `nginx:alpine` | 80 (public) | Reverse proxy, security headers |

### Health Check

The `app` service runs a health check every 30 seconds:

```
GET /api/v1/health -> {"status": "ok", "message": "Service is healthy"}
```

Nginx depends on the app being healthy before accepting traffic.

### Gunicorn Configuration

Defined in `gunicorn.conf.py`:
- Bind: `0.0.0.0:8080`
- Worker class: `uvicorn.workers.UvicornWorker`
- Workers: 2 (configurable via `GUNICORN_WORKERS`)
- Timeout: 120s

### Nginx

- Proxies to `app:8080`
- Security headers: `X-Frame-Options SAMEORIGIN`, `X-Content-Type-Options nosniff`, `X-XSS-Protection`
- Read timeout: 120s, connect timeout: 10s
- Max body size: 10M

### Deployment

```bash
# deploy.sh handles EC2 setup:
# 1. Installs Docker + Docker Compose
# 2. Checks for .env
# 3. Runs: docker compose up -d --build
```

Logs go to AWS CloudWatch (`/apguru/app` log group, `ap-south-1` region).

---

## 11. Code Quality

### Linting & Formatting

Use **ruff** for both linting and formatting:

```bash
ruff check .     # Lint
ruff format .    # Format
```

Run both before committing. Configuration is in `pyproject.toml`.

### PR Checklist

Before merging any change, verify:

- [ ] Every function has type hints and a return type
- [ ] Every new module has a docstring
- [ ] New endpoints have integration tests
- [ ] New business logic has unit tests
- [ ] Schema changes include an Alembic migration
- [ ] `.env.example` updated if new env vars added
- [ ] No `print()` statements - use `log.info()` / `log.debug()`
- [ ] `ruff check .` and `ruff format .` pass cleanly
- [ ] Named SQL parameters only (no string formatting in queries)

### Code Style

- No unused imports or variables - ruff catches these
- Prefer explicit over implicit (no `import *`, no `**kwargs` pass-through without types)
- Group imports: stdlib, third-party, local (`app.`)
- Use section comments (`# ------ Section ------`) to separate logical blocks in longer files

---

## 12. Security

### SQL Injection Prevention

All queries use named parameters via the `Database` singleton. The `text()` wrapper handles escaping:

```python
# Safe - named parameters
await db.query("SELECT * FROM users WHERE id = :id", {"id": user_id})

# NEVER do this
await db.query(f"SELECT * FROM users WHERE id = {user_id}")
```

### Secrets Management

- All secrets via `.env` file, accessed through `settings`
- `.env` is in `.gitignore` - never committed
- API keys: `settings.gemini_api_key`, `settings.anthropic_api_key`
- Database credentials: `settings.db_user`, `settings.db_password`

### CORS

Currently `allow_origins=["*"]` in `app/main.py`. For production deployments with a specific frontend, restrict to the actual frontend domain(s).

### Input Validation

Pydantic schemas enforce constraints automatically:
- Type coercion for path parameters (`student_id: int`)
- `Query(default=...)` with type validation for query parameters
- `Field(ge=1, le=200)` for range constraints on request bodies

### Nginx Security Headers

Configured in `nginx/nginx.conf`:
- `X-Frame-Options: SAMEORIGIN` - prevents clickjacking
- `X-Content-Type-Options: nosniff` - prevents MIME-type sniffing
- `X-XSS-Protection: 1; mode=block` - XSS filter

### Known Gaps

- **No authentication layer.** `student_id` path parameters are trusted without verification. Future: add JWT or API key middleware.
- **Docker runs as root.** Future: add a non-root user to the Dockerfile.

---

## 13. Quick Reference

### Add a New Endpoint

```python
# 1. Schema: app/schemas/my_feature_schema.py
class MyFeatureResponse(BaseModel):
    value: str
    count: int

# 2. Persistence: app/services/my_feature_persistence.py
class MyFeaturePersistence:
    async def get_data(self, entity_id: int) -> dict[str, Any] | None:
        db = Database.get_instance()
        return await db.query_one(
            "SELECT * FROM my_table WHERE id = :id",
            {"id": entity_id}
        )

# 3. Controller: app/controllers/my_feature_controller.py
async def get_data(entity_id: int) -> MyFeatureResponse:
    result = await _persistence.get_data(entity_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Not found")
    return MyFeatureResponse(**result)

# 4. Router: app/api/v1/my_feature_router.py
router = APIRouter(prefix="/my-feature", tags=["My Feature"])

@router.get("/{entity_id}", response_model=MyFeatureResponse)
async def get_data(entity_id: int):
    return await my_feature_controller.get_data(entity_id)

# 5. Register: app/api/router.py
from app.api.v1.my_feature_router import router as my_feature_router
api_router.include_router(my_feature_router)
```

### Write a Unit Test

```python
# tests/unit/test_my_classifier.py
from app.services.my_service import classify
from tests.conftest import make_row

def test_high_difficulty_returns_expected():
    row = make_row(difficulty=0.9, student_prev_accuracy=0.3)
    assert classify(row) == "KNOWLEDGE_GAP"
```

### Write an Integration Test

```python
# tests/integration/test_my_feature_endpoints.py
import pytest

async def test_get_returns_200(client, mock_persistence):
    mock_persistence.get_data.return_value = {"value": "test", "count": 5}
    resp = await client.get("/api/v1/my-feature/1")
    assert resp.status_code == 200
    assert resp.json()["count"] == 5

async def test_get_returns_404(client, mock_persistence):
    mock_persistence.get_data.return_value = None
    resp = await client.get("/api/v1/my-feature/999")
    assert resp.status_code == 404
```

### Add a New LLM Provider

```python
# app/services/llm/my_provider_service.py
from app.services.llm.base import LLMService
from app.services.llm.retry import llm_retry
from app.services.llm.exceptions import LLMError, LLMRateLimitError

def _map_my_provider_error(exc: Exception) -> LLMError | None:
    # Map SDK-specific exceptions to LLMError subclasses
    ...

class MyProviderService(LLMService):
    @llm_retry(error_mapper=_map_my_provider_error)
    async def generate(self, request: LLMRequest) -> LLMResponse:
        ...

    @llm_retry(error_mapper=_map_my_provider_error)
    async def generate_structured(self, request: LLMRequest, response_model: Type[T]) -> T:
        ...
```

### Add a Database Migration

```bash
# Generate migration
alembic revision -m "add_my_table"

# Edit alembic/versions/NNN_add_my_table.py with upgrade() and downgrade()

# Run migration
alembic upgrade head
```

### Log Something

```python
import structlog
log = structlog.stdlib.get_logger()

log.info("event_name", key="value", count=42)
log.warning("degraded_state", reason="cache_miss")
log.exception("operation_failed", entity_id=123)
```

### Add a Configuration Setting

```python
# 1. app/core/config.py
class Settings(BaseSettings):
    my_new_setting: int = Field(default=100)

# 2. .env.example
MY_NEW_SETTING=100

# 3. Use it
from app.core.config import settings
value = settings.my_new_setting
```
