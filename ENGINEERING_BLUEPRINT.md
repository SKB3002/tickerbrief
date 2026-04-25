# APGuru Analytics Engineering Blueprint

Last updated: 2026-04-06
Owner: Backend and Analytics Engineering

This document is the canonical guide for how this repository is organized, how new features are added, and how incidents are debugged under pressure.

## 1) Mission and Operating Principles

1. Async-first backend design.
2. Clear layer boundaries (API -> Controller -> Service -> Persistence/DB).
3. Schema-first contracts for request and response bodies.
4. Structured logs with request correlation.
5. Test-first confidence for critical business paths.
6. Reproducible AI/analytics pipeline and model outputs.

If a change improves velocity but violates boundaries or observability, do not merge until it is corrected.

## 2) Current Repository Baseline (What Exists Today)

The current codebase is a FastAPI analytics service with SAT error-analysis logic and LLM-assisted fallback classification.

### Top-level folders (current)

- `app/`: Runtime FastAPI application code.
- `alembic/`: Database migration framework and versions.
- `docs/`: Service and database reference documentation.
- `scripts/`: Utility and offline analysis scripts.
- `tests/`: Unit and integration tests.
- `nginx/`: Reverse-proxy config.

### FastAPI runtime layers (current)

- `app/main.py`: App factory, lifespan startup/shutdown, CORS, middleware, API router binding.
- `app/api/`: Versioned route definitions (`/api/v1`).
- `app/controllers/`: HTTP orchestration and response shaping.
- `app/services/`: Business logic and persistence orchestration.
- `app/schemas/`: Pydantic contracts.
- `app/core/`: Cross-cutting platform concerns (config, DB, logging).
- `app/middleware/`: Request logging middleware.
- `app/prompts/`: Prompt templates used by LLM workflows.

### Request flow (current)

1. Route receives request in `app/api/v1/*_router.py`.
2. Controller validates business-level inputs and maps exceptions.
3. Service/persistence executes domain logic and DB access.
4. Response returned as schema-defined payload.
5. Request logging middleware emits structured logs with `request_id`.

This pattern must stay stable as the project grows.

## 3) Canonical Target Structure (Professional AI + FastAPI)

The repo should evolve toward this structure while preserving current runtime behavior:

```text
.
|-- app/                       # FastAPI runtime (production service)
|   |-- api/
|   |   `-- v1/
|   |-- controllers/
|   |-- services/
|   |   `-- llm/
|   |-- schemas/
|   |-- middleware/
|   |-- core/
|   `-- prompts/
|-- src/                       # AI/analytics production pipeline library
|   |-- data/                  # data loaders/downloaders
|   |-- features/              # feature engineering
|   |-- models/                # training/inference entry points
|   `-- visualization/         # reusable charts/analysis visuals
|-- data/
|   |-- raw/                   # immutable source snapshots
|   |-- interim/               # partially transformed datasets
|   `-- processed/             # model-ready datasets/features
|-- models/                    # serialized model artifacts + model cards
|-- notebooks/                 # EDA/experiments only (never production logic)
|-- configs/                   # YAML/JSON configs (env/model/training/runtime)
|-- scripts/                   # operational utilities, backfills, one-offs
|-- tests/                     # mirrors app/ and src/ behavior
|-- alembic/
`-- docs/
```

Notes:

- Keep FastAPI runtime in `app/` (already established).
- Add `src/`, `data/`, `models/`, `notebooks/`, and `configs/` for cleaner AI lifecycle separation.
- Never place production business logic in notebooks.

## 4) File Placement Guide (Exactly Where New Code Goes)

When adding a new feature, use this placement map:

- New HTTP endpoints:
  - `app/api/v1/<domain>_router.py`
- Request orchestration and HTTP exceptions:
  - `app/controllers/<domain>_controller.py`
- Business logic:
  - `app/services/<domain>_service.py`
- DB read/write orchestration:
  - `app/services/<domain>_persistence.py`
- Pydantic request/response contracts:
  - `app/schemas/<domain>_schema.py`
- Shared app configuration/logging/DB utilities:
  - `app/core/`
- Cross-cutting middleware:
  - `app/middleware/`
- Prompt templates:
  - `app/prompts/`
- Offline jobs/backfills/one-shot operations:
  - `scripts/`
- Reusable ML/data pipeline code:
  - `src/`
- Raw/interim/processed data outputs:
  - `data/raw`, `data/interim`, `data/processed`
- Trained model files and model cards:
  - `models/`
- Exploratory work:
  - `notebooks/` with naming pattern like `1.0-initial-exploration.ipynb`

## 5) Async-First Engineering Standard

This repository is async-first.

Required:

1. Always make all functions `async def` for route, controller, and service methods that touch DB/network/file I/O or any in eneral functions on any path.
2. Never run blocking calls directly inside `async def`.
3. If CPU-heavy work is required, isolate it and run it in a worker/thread queue pattern.
4. Prefer async DB access through `app/core/database.py`.
5. Parallelize independent I/O using `asyncio.gather()` where safe.

Allowed exception:

- Pure computation helpers that do not perform I/O may remain synchronous functions.

## 6) FastAPI Design Standards

### API and versioning

- Keep API routes versioned under `/api/v1/...`.
- Any breaking API change requires a new version path (`/api/v2/...`).

### Dependency management

- Use dependencies for reusable concerns (auth context, tenant context, DB session policy, request metadata).
- Keep dependency functions in `app/api/dependencies.py` (add this module when introducing shared dependencies).

### Schema contracts

- Define separate request and response models in `app/schemas/`.
- Always set `response_model=` on routes.
- Use field constraints (`Field`, `EmailStr`, etc.) for strict boundary validation.

### Error handling

- Controllers map domain/service errors to explicit HTTP status codes.
- Never leak raw DB/provider exceptions to clients.

### Lifespan and startup

- Resource init/cleanup belongs in FastAPI lifespan blocks (already used in `app/main.py`).

## 7) Data and ML Standards

### Data tiers

- `data/raw`: immutable ingested data, append-only.
- `data/interim`: cleaned or joined but not feature-final.
- `data/processed`: training/inference-ready features.

### Model artifacts

- Store deployable artifacts in `models/`.
- Each artifact must include:
  - training timestamp
  - data snapshot/version
  - feature set version
  - evaluation metrics

### Config-first runs

- Training/inference behavior should be controlled by files in `configs/` (not hardcoded constants).

## 8) Factory + Strategy Pattern (Standard for Swappable Behaviors)

Any capability that has — or will soon have — multiple interchangeable implementations follows the Factory + Strategy pattern. `app/services/llm/` is the reference implementation in this repo. New work that fits must match its conventions; do not invent a parallel style.

### Required reading before writing code that fits this pattern

Read `app/services/llm/` end to end before implementing:

- `app/services/llm/factory.py` — the factory
- `app/services/llm/base.py` — the strategy contract
- `app/services/llm/gemini_service.py` and any other provider implementations — concrete strategies
- `app/services/llm/exceptions.py` — shared error hierarchy
- `app/services/llm/__init__.py` — what's exported

### When to use this pattern

Use Factory + Strategy together when **all four** are true:

1. Multiple interchangeable implementations of the same capability exist (e.g. "embed text", "rerank candidates", "send notification", "charge a card").
2. The choice of implementation is a runtime decision — driven by config, feature flag, `course_id`, student plan, etc.
3. Callers should depend on the capability, not the implementation.
4. You expect at least one more implementation to be added later (second provider, A/B test, fallback).

If fewer than four are true, you are overengineering. Write a plain function.

Concrete fits in this system:

- LLM providers (already done — Gemini now, Claude/OpenAI later)
- Embedding providers (OpenAI now, potentially Cohere/Voyage later)
- Rerankers (none → Cohere Rerank → possibly cross-encoder local)
- Vector stores (Pinecone now, possibly pgvector later)
- Payment / notification / storage backends

Does NOT fit:

- One-off utility functions
- Code that has one implementation and no foreseeable second one (YAGNI)
- Pure data transformations
- Anything where the "strategies" would share >80% of their code

### Roles and responsibilities

**Strategy (the interface):**

- Abstract base class or `Protocol` defining the capability's contract
- Lives in `base.py` (or `protocols.py`) inside the feature folder
- Defines method signatures + docstrings + exception types it may raise
- No implementation, no conditional logic, no provider names mentioned
- Uses Pydantic request/response models (never raw dicts) so contracts are enforceable

**Concrete strategies (the implementations):**

- One file per provider: `gemini_service.py`, `openai_embedder.py`, `cohere_reranker.py`
- Each implements the full strategy interface and nothing outside it
- Owns its own SDK client, retries, and provider-specific error translation
- Translates provider-specific exceptions into the shared exception hierarchy
- No cross-imports between concrete strategies (they must not know about each other)

**Factory:**

- Single file: `factory.py`
- Exposes one function: `get_<capability>_service()` (e.g. `get_llm_service`, `get_embedder`, `get_reranker`)
- Reads configuration from `app/core/config.py` — never env vars directly
- Returns a singleton instance per configuration key (not per call); instantiation is lazy
- Contains the only `if provider == "x"` block in the entire feature; that block is small and isolated

**Client code (the caller):**

- Imports only the factory function and the Pydantic request/response schemas
- Never imports concrete strategy classes
- Never imports the base class except for type hints in function signatures
- A caller importing `GeminiService` directly is a bug — fix it

### Rules

1. **Callers depend on the factory and the schemas. Nothing else.** Any import of a concrete strategy outside `factory.py` and the strategy's own test file is a violation.
2. **The factory is the only place `if provider == "..."` lives.** If a second switch appears elsewhere, the pattern has rotted — consolidate it back.
3. **All strategies of the same kind must be swappable without caller changes.** If adding a provider requires changing caller code, the interface is leaking implementation details. Fix the interface.
4. **Configuration goes through `app/core/config.py`.** The factory reads `settings.llm_provider`, not `os.environ["LLM_PROVIDER"]`. Keeps testing sane.
5. **Shared exception hierarchy lives next to the interface.** All strategies raise from the same base class (see `app/services/llm/exceptions.py`). Callers catch the base; provider-specific exceptions are internal.
6. **Singleton by config, not global.** The factory caches one instance per configuration tuple (e.g. `(provider, model_name)`). Different configs → different singletons. Use `functools.lru_cache` or a module-level dict keyed on the config tuple.
7. **Strategies are stateless with respect to requests.** Instance state is fine for SDK clients, connection pools, and config. Per-request state lives in the request object, not on the strategy.
8. **Test strategies independently + test the factory's dispatch.** Each concrete strategy gets its own test file. The factory has one test asserting each config value returns the right class. Callers are tested with a mock/fake strategy injected via the factory.

### Folder layout

```text
app/services/<capability>/
    __init__.py             # re-export factory function + schemas, nothing else
    base.py                 # abstract strategy interface + docstrings
    exceptions.py           # shared exception hierarchy
    factory.py              # get_<capability>() with the single dispatch block
    <provider_1>.py         # concrete strategy (e.g. gemini_service.py)
    <provider_2>.py         # concrete strategy (e.g. openai_service.py)
app/schemas/
    <capability>_schema.py  # Pydantic request/response models
```

### How to add a new provider

1. Create `app/services/<capability>/<new_provider>.py` implementing the base interface.
2. Translate provider exceptions to the shared hierarchy.
3. Add the config value to `app/core/config.py` with a safe default (and to `.env.example`).
4. Add ONE new branch to the `factory.py` dispatch block.
5. Add a test file for the new provider mirroring the existing ones.
6. Update the factory test to assert the new config value dispatches correctly.
7. Caller code changes: **zero**. If you had to touch caller code, something is wrong.

### Anti-patterns — do not do these

- **Leaking provider names into caller code.** `if settings.provider == "gemini": ...` outside `factory.py` — never.
- **Per-call instantiation inside the factory.** Instantiating a new SDK client every call is slow and breaks connection pooling. Cache.
- **Strategies that know about each other.** `openai.py` importing from `gemini.py` — absolutely not. Shared logic goes in a helper module both import from.
- **Over-factoring.** One provider now, no second one in sight, no config switch needed — skip the pattern. Write the function. Refactor when the second provider actually shows up.
- **Fat interfaces.** If the base class has 15 methods and each provider implements 4, the interface is wrong. Split or compose.
- **Hidden I/O in constructors.** A strategy's `__init__` configures the SDK client but does not make network calls. First real call is lazy so tests and imports stay fast.
- **Schema drift between providers.** All strategies return the same Pydantic response type. Provider extras go into a provider-agnostic `metadata: dict` field — never a provider-specific subclass.

### Reference checkpoint (PR gate)

Before submitting a PR that adds or modifies anything matching this pattern, reread `app/services/llm/factory.py` and confirm the new code:

- [ ] Exposes exactly one public factory function
- [ ] Has zero `if provider == "..."` branches outside `factory.py`
- [ ] Uses Pydantic schemas for all requests/responses
- [ ] Has a shared exception hierarchy
- [ ] Caches strategy instances keyed on configuration
- [ ] Reads config via `app/core/config.py`, never env vars directly
- [ ] Includes a test file per concrete strategy + one factory dispatch test
- [ ] Ships with a caller example in a docstring or smoke-test script

If any box is unchecked, the pattern is not right yet.

## 9) Testing Strategy (Non-Negotiable)

For every new endpoint/feature:

1. Unit tests for pure logic in `tests/unit/`.
2. Integration tests for API behavior in `tests/integration/`.
3. Negative-path tests (validation errors, missing records, external dependency failures).
4. Retry/error behavior tests for LLM/provider paths when changed.

Test folder should mirror runtime structure as the system scales.

## 10) Security and Production Readiness

Mandatory production rules:

1. Restrict CORS origins to trusted domains (do not keep wildcard in production).
2. Keep secrets only in environment variables/settings.
3. Use HTTPS end-to-end through gateway/proxy.
4. Consider disabling or restricting public docs endpoints in production.
5. Keep structured JSON logs in non-debug environments.

## 11) Incident Runbook (When Everything Goes Wrong)

### Triage order

1. Confirm deploy/version and environment variables.
2. Check startup logs (`database_connected` / `database_unreachable`).
3. Validate DB reachability and migration state.
4. Validate API health endpoint.
5. Validate error-analysis run lifecycle (`pending`, `heuristics_done`, `completed`, `failed`, `completed_with_errors`).
6. Inspect LLM retry and timeout behavior.

### Symptom -> likely source -> first fix

- App boots but endpoints fail with 500:
  - Source: service/persistence exception path.
  - First fix: inspect controller + persistence logs for the request_id and failing query.

- Health endpoint works but error-analysis endpoint stalls:
  - Source: heavy DB query or saturation in analysis pipeline.
  - First fix: inspect query duration logs and DB execution plans.

- Runs stuck in `heuristics_done`:
  - Source: background LLM failures or unreachable LLM provider.
  - First fix: inspect LLM retry logs and provider credential/config status.

- Frequent `completed_with_errors`:
  - Source: LLM timeout/rate-limit or parser failures.
  - First fix: tune retry/timeout config and validate response schema compatibility.

- Staleness says always stale:
  - Source: timestamp mismatch or new answers continuously arriving.
  - First fix: verify `created_at` clocks, timezone consistency, and query filters.

## 12) Feature Delivery Checklist

Before merge:

1. Router added/updated with versioned path.
2. Controller/service/persistence responsibilities respected.
3. Request and response schemas added and validated.
4. Async correctness verified (no blocking I/O in async context).
5. Structured logs added for success/failure milestones.
6. Unit + integration tests added/updated and passing.
7. Migrations added if schema changes are required.
8. If the change introduces or modifies a swappable-behavior capability, the Factory + Strategy reference checkpoint in §8 passes.
9. Docs updated (this file and domain docs if behavior changed).

## 13) Immediate Repository Improvements (Recommended Next)

1. Create `configs/`, `src/`, `data/`, `models/`, `notebooks/` directories with README markers.
2. Move reusable analytics logic from `scripts/` into `src/` modules; keep scripts as thin entry points.
3. Standardize an API dependency module for shared DI patterns.
4. Add request/response/error examples per endpoint under `docs/`.
5. Add CI checks for tests, linting, and schema/migration safety.

---

If a future change conflicts with this blueprint, update this blueprint first, then implement. Architecture must be intentional, not accidental.
