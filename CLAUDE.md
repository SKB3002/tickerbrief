# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository layout

The project root is `Autonomous_Finance_Ops_Agent/` (one level below the workspace root). All commands below assume that directory as `cwd`. The two authoritative spec documents are:

- [ENGINEERING_BLUEPRINT.md](ENGINEERING_BLUEPRINT.md) — layer boundaries, file-placement map, target structure.
- [CODING_PRACTICES.md](CODING_PRACTICES.md) — conventions (typing, naming, logging, prompts).

Read them before adding new layers, prompts, or services.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the FastAPI server (dev)
uvicorn app.main:app --reload          # → http://localhost:8000/api/v1/docs

# Database migrations
alembic upgrade head
alembic upgrade head --sql              # offline SQL preview
alembic revision --autogenerate -m "msg"

# Tests
pytest                                  # all
pytest tests/unit/                      # unit only
pytest tests/integration/               # integration only
pytest tests/unit/test_ticker_resolver.py::test_resolves_us_ticker  # single test
pytest -x -v                            # stop on first failure, verbose

# Lint + format (ruff config in pyproject.toml: line-length 100, py311)
ruff check .
ruff format .
ruff format --check .                   # CI mode

# Eval harness (Phase 3+)
python src/eval/run_eval.py
```

`tests/conftest.py` stubs all required env vars (DB_*, GROQ/GEMINI/LANGFUSE keys) before importing `app.main`, so `pytest` runs with no real `.env` or Postgres. For local server runs you do need a real `.env` (copy `.env.example`).

## Architecture

**FastAPI-layered equity research service.** Input: ticker or company name. Output: citation-backed memo synthesized across US (SEC EDGAR), India (BSE/NSE), and UK (Companies House).

### Layer order (blueprint §2 — do not skip layers)

```
Request → app/api/v1/<domain>_router.py
        → app/controllers/<domain>_controller.py   (orchestrates, raises HTTPException)
        → app/services/<domain>/<domain>_service.py (business logic, pure where possible)
        → app/services/<domain>/<domain>_persistence.py (DB read/write via Database singleton)
        → Response (Pydantic schema from app/schemas/)
```

Current v1 routers: `health_router`, `memo_router`, `retrieval_router` (all mounted under `settings.api_prefix`, default `/api/v1`).

### Factory + Strategy (blueprint §8)

Swappable capabilities each have a `factory.py` + `base.py` (ABC) + concrete strategy modules. **Callers import only the factory function + schemas, never concrete classes.**

| Capability | Factory | Strategies |
|---|---|---|
| LLM provider | `app/services/llm/factory.py` → `get_llm_service()` | `groq_service` (primary), `gemini_service` (fallback) |
| Data source | `app/services/data_sources/factory.py` → `get_source()` / `get_sources_for_market()` / `get_search_source_chain()` | SEC, BSE/NSE, Companies House, yfinance, RSS, Google CSE, DDG, Selenium (opt-in) |
| Extractor | `app/services/extraction/factory.py` → `get_extractor()` / `get_extractor_chain()` | `crawl4ai` (primary), `trafilatura` (fallback) |
| Embeddings | `app/services/embeddings/factory.py` → `get_embedding_service()` | `bge_service` (1024-dim) |
| Vector store | `app/services/vector_store/factory.py` → `get_vector_store()` | `pgvector_store` |

`app/services/llm/base.py` wires Langfuse once in a template method — every concrete provider inherits tracing automatically.

### Centralization invariants (single-file changes)

| Change | Touch |
|---|---|
| Swap LLM provider | new `app/services/llm/<provider>_service.py` + 1 factory branch + 1 config field |
| Add data source | new `app/services/data_sources/<source>_source.py` + 1 factory branch |
| Tune hybrid retrieval ratio | `configs/hybrid_search.yaml` only |
| Change memo schema | `app/schemas/memo_schema.py` only |
| Edit a prompt | `app/prompts/<name>_prompt.py` only (never inline strings) |
| DB schema change | new Alembic migration in `alembic/versions/` only |
| Swap vector store | new `app/services/vector_store/<store>_store.py` + 1 factory branch |

If a change requires touching more than the row above, the abstraction has leaked — fix the seam, not multiple call sites.

### Service domains

`app/services/`: `audit`, `data_sources`, `embeddings`, `extraction`, `ingestion`, `llm`, `memo`, `memory`, `retrieval`, `ticker`, `vector_store`. Each is a self-contained package with its own `factory.py` (when swappable), `base.py`, `*_service.py`, and `*_persistence.py`.

The `extraction` service wraps content fetching behind an `Extractor` ABC. The default chain is `[crawl4ai, trafilatura]`. Call `get_extractor_chain()` from `app/services/extraction/factory.py`. Crawl4AI uses a Playwright browser — call `await extractor.aclose()` in script cleanup to avoid asyncio shutdown warnings.

### Cross-cutting modules

- `app/core/config.py` — Pydantic Settings; **all env vars land here**, no `os.environ` reads anywhere else.
- `app/core/database.py` — async SQLAlchemy singleton; expose `.query()`, `.write()`, `.transaction()`. All SQL uses named params (`:param`); no f-string SQL.
- `app/core/logging.py` — structlog; `log = structlog.stdlib.get_logger()` at module level; **kwargs-only** log calls (no f-strings).
- `app/services/ticker/resolver_service.py` — resolves ticker OR company name → `(canonical_ticker, market)` via DB → YAML alias → yfinance fallback.
- `app/services/audit/audit_persistence.py` — immutable append-only audit log; **never re-raises on write failure** (auditing must not break request flow).

### Database (PostgreSQL + pgvector)

Tables: `audit_logs`, `persistent_memory`, `tickers`, `filings`, `filing_chunks` (with `embedding vector(1024)` + HNSW index + tsvector FTS column), `memos`, `memo_citations`, `eval_runs`. Connection URL is built by `settings.get_async_database_url()` → `postgresql+asyncpg://...`.

### Configs

- `configs/hybrid_search.yaml` — BM25:dense ratio (set empirically in Phase 1).
- `configs/ticker_aliases.yaml` — company name → canonical ticker fallback map.
- `configs/eval.yaml` — RAGAS eval parameters.

### Project phases

See [docs/PLAN-equity-research-agent.md](docs/PLAN-equity-research-agent.md). Live status tracked in [documentation.md](documentation.md).

- **Phase 0** ✅: FastAPI scaffold + factories + safety layer.
- **Phase 1** ✅: Per-market data sources (SEC, BSE/NSE, Companies House, yfinance, RSS, Google CSE, DDG) + RAG ingestion + hybrid retriever.
- **Phase 2** ✅: Sufficiency loop + memo synthesizer + LangGraph (capped at 3 iterations) + confidence scoring.
- **Phase 3** 🟡: RAGAS eval harness built (`src/eval/`); golden set fixed; Langfuse wired in LLM base; end-to-end run requires live DB. **Gate** for Phase 4.
- **Phase 4**: Conditional fine-tuning (LoRA + embedding) — only if RAGAS faithfulness < 0.90.
- **Phase 5**: Streamlit client UI in `frontend/`.

`src/eval/` and `src/training/` host the offline pipeline code (eval harness, fine-tuning); production runtime stays in `app/`.
