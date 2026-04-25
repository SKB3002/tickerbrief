# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the FastAPI server (dev)
uvicorn app.main:app --reload

# Run database migrations
alembic upgrade head

# Run a single migration (offline SQL preview)
alembic upgrade head --sql

# Run tests
pytest                        # all tests
pytest tests/unit/            # unit only
pytest tests/integration/     # integration only
pytest -x                     # stop on first failure
pytest -v                     # verbose

# Lint + format
ruff check .
ruff format .
ruff format --check .         # CI mode (no writes)

# Run the eval harness (Phase 3+)
python src/eval/run_eval.py
```

## Architecture

This is a **FastAPI-layered equity research service** following the patterns in `CODING_PRACTICES.md` and `ENGINEERING_BLUEPRINT.md`. Those two files are authoritative — read them when adding new layers or capabilities.

### Layer order (per blueprint §2)

```
Request → app/api/v1/*_router.py
        → app/controllers/*_controller.py   (orchestrates, raises HTTPException)
        → app/services/*_service.py         (business logic, pure where possible)
        → app/services/*_persistence.py     (DB read/write via Database singleton)
        → Response (Pydantic schema from app/schemas/)
```

### Factory + Strategy (per blueprint §8)

Four swappable capabilities — each has a `factory.py` with a single dispatch block, a `base.py` ABC, and concrete strategy files. **Callers import only the factory function + schemas, never concrete classes.**

| Capability | Factory | Current strategies |
|---|---|---|
| LLM provider | `app/services/llm/factory.py` → `get_llm_service()` | `groq_service`, `gemini_service` |
| Data source | `app/services/data_sources/factory.py` → `get_source()` / `get_sources_for_market()` | stubs (Phase 1) |
| Embeddings | `app/services/embeddings/factory.py` → `get_embedding_service()` | `bge_service` |
| Vector store | `app/services/vector_store/factory.py` → `get_vector_store()` | `pgvector_store` |

### Centralization invariants (single-file changes)

| Change | Touch |
|---|---|
| Swap LLM provider | 1 new `app/services/llm/<provider>_service.py` + 1 factory branch + 1 config field |
| Add data source | 1 new `app/services/data_sources/<source>_source.py` + 1 factory branch |
| Change hybrid ratio | `configs/hybrid_search.yaml` only |
| Change memo schema | `app/schemas/memo_schema.py` only |
| Edit a prompt | `app/prompts/<name>_prompt.py` only |
| DB schema change | New Alembic migration in `alembic/versions/` only |
| Swap vector store | 1 new `app/services/vector_store/<store>_store.py` + 1 factory branch |

### Key modules

- `app/core/config.py` — Pydantic Settings; all env vars land here. No `os.environ` anywhere else.
- `app/core/database.py` — async SQLAlchemy singleton; `.query()`, `.write()`, `.transaction()`. All SQL uses named params (`:param`).
- `app/core/logging.py` — structlog; `log = structlog.stdlib.get_logger()` at module level; kwargs-only log calls.
- `app/services/llm/base.py` — Langfuse wired here once in the template method; all providers inherit it automatically.
- `app/services/ticker/resolver_service.py` — resolves ticker OR company name to `(canonical_ticker, market)` via DB → YAML alias → yfinance.
- `app/services/audit/audit_persistence.py` — immutable append-only audit log; never re-raises on write failure.
- `alembic/versions/` — schema history. Run `alembic upgrade head` on fresh DB.
- `configs/hybrid_search.yaml` — BM25:dense ratio (set empirically in Phase 1).
- `configs/ticker_aliases.yaml` — company name → canonical ticker fallback map.

### Project phases

See `docs/PLAN-equity-research-agent.md` for the full plan. `documentation.md` tracks phase completion status.

- **Phase 0** (current): FastAPI scaffold + factories + safety layer. ✅ Complete.
- **Phase 1**: Per-market data source agents + RAG ingestion + hybrid ratio sweep.
- **Phase 2**: Sufficiency loop + memo synthesizer + LangGraph.
- **Phase 3**: RAGAS eval harness + Langfuse observability (gate for Phase 4).
- **Phase 4**: Conditional fine-tuning (LoRA + embedding) — only if RAGAS faithfulness < 0.90.
- **Phase 5**: Streamlit client UI in `frontend/`.

### Database (PostgreSQL + pgvector)

Tables: `audit_logs`, `persistent_memory`, `tickers`, `filings`, `filing_chunks` (with `embedding vector(1024)` + hnsw index + tsvector FTS), `memos`, `memo_citations`, `eval_runs`.

Connection: via `settings.get_async_database_url()` → `postgresql+asyncpg://...`. All credentials in `.env` (never committed).
