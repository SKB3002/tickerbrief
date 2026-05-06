# Project Documentation — Equity Research Agent

> **Living document.** Updated at the end of each phase. The PLAN (`docs/PLAN-equity-research-agent.md`) is the spec; this file is the running ledger of what exists, what each file does, and where we are.

**Last updated:** 2026-05-04
**Current phase:** Phase 3 in progress — eval harness built; golden set fixed; 42/42 tests green
**Engineering standards:** `CODING_PRACTICES.md` + `ENGINEERING_BLUEPRINT.md`

---

## 1. What this project is

A multi-market (US / India / UK) equity research memo generator. Input: a ticker symbol or company name. Output: a structured, citation-backed analyst memo synthesized from primary sources (filings, fundamentals, news).

**Differentiation vs. asking Gemini directly:** grounded retrieval, structured schema, coverage guarantees via a self-reflective sufficiency loop, reproducibility (every memo has a `run_id` + retrieval trace), measured hallucination rate (RAGAS), multi-market parity, immutable audit trail.

See `docs/PLAN-equity-research-agent.md` §1 for full goals.

---

## 2. Status by phase

| Phase | Status | Exit criteria met? |
|---|---|---|
| 0 — FastAPI scaffold + factories + safety layer | ✅ Complete | See §9 decisions log |
| 1 — Multi-market data sources + RAG + ratio sweep | ✅ Complete | 6 sources, hybrid retriever, ingestion pipeline, /retrieval/preview |
| 2 — Sufficiency loop + memo synthesizer + LangGraph | ✅ Complete | Full graph, /memos endpoints, confidence scoring |
| 3 — Eval harness + Langfuse maturation | 🟡 In progress | Harness built; golden set validated; Langfuse wired in LLM base |
| 4 — Conditional fine-tuning (gated) | ⬜ Not started | — |
| 5 — UI (Streamlit client against FastAPI) | ⬜ Not started | — |

Legend: ⬜ not started · 🟡 in progress · ✅ complete · ⚠️ blocked

---

## 3. Current file map

> The repo is currently in pre-pivot state — the legacy invoice/vendor codebase still exists and will be ripped out in Phase 0.13 (after a `v0-pre-pivot` git tag preserves history).

### Phase 0 — built (new `app/` structure)

All legacy directories have been deleted (`agents/`, `tools/`, `memory/`, `graph/`, `api/`, `db/`, `eval/`). New structure is live. Key files:

- `app/main.py` — FastAPI `create_app()` + lifespan
- `app/core/config.py` — Pydantic Settings (all env vars here, nowhere else)
- `app/core/database.py` — async SQLAlchemy singleton (query/write/transaction)
- `app/core/logging.py` — structlog JSON/Console renderer
- `app/middleware/request_logging_middleware.py` — request_id binding + `request_handled` log
- `app/api/v1/health_router.py` — `GET /api/v1/health`
- `app/services/llm/` — Groq + Gemini 2.0 Flash via Factory+Strategy; Langfuse wired in base class
- `app/services/data_sources/` — 7 source stubs ready for Phase 1 implementation
- `app/services/embeddings/` — BGE-large-en-v1.5 via factory
- `app/services/vector_store/` — pgvector store via factory
- `app/services/ticker/resolver_service.py` — name/ticker → market + canonical via DB → YAML → yfinance
- `app/services/audit/audit_persistence.py` — immutable audit log (ported from legacy)
- `app/services/memory/memory_service.py` — async consent-gated persistent memory + in-memory session store
- `app/schemas/` — llm_schema, ticker_schema, retrieval_schema, data_source_schema
- `alembic/versions/001-005` — full schema history (audit_logs, persistent_memory, tickers, pgvector, filings, chunks, memos, citations, eval_runs, seed tickers)
- `configs/hybrid_search.yaml` — BM25:dense defaults (to be tuned in Phase 1)
- `configs/ticker_aliases.yaml` — 50+ company name → ticker fallbacks
- `configs/eval.yaml` — RAGAS thresholds + Phase 4 gate
- `app/services/extraction/` — extractor chain (crawl4ai → trafilatura); Factory+Strategy; `aclose()` for clean Playwright shutdown
- `app/services/data_sources/google_cse_search_source.py` — Google CSE (100/day free); quota sentinel `error="quota_exceeded"`; key never logged
- `app/services/data_sources/ddg_search_source.py` — DuckDuckGo fallback; unlimited; no key required; sync in ThreadPoolExecutor
- `app/services/data_sources/selenium_google_search_source.py` — Selenium headless Chrome opt-in; CAPTCHA detection; not in any market default list
- `app/services/data_sources/_serp_helpers.py` — shared `build_query_string` + `hits_to_documents` used by all search sources
- `scripts/test_search_chain.py` — CSE→DDG chain smoke test
- `scripts/test_selenium_search.py` — Selenium source smoke test
- `tests/conftest.py` — mock_db, mock_llm_service, mock_audit fixtures; 42/42 tests green
- `src/eval/golden_set_queries.json` — 5 US golden entries with required id/market/required_citation_keywords fields
- `tests/unit/test_retrieval_metrics.py` — 21 tests for MRR@k, Recall@k, nDCG@k (pure functions)
- `tests/unit/test_golden_set_loader.py` — 7 tests for golden set JSON validation + regression guard

### Legacy files (deleted in Phase 0.13 — history preserved in git tag `v0-pre-pivot`)

| File | Current purpose | Phase 0 fate |
|---|---|---|
| `agents/orchestrator.py` | 10-agent sequential pipeline orchestrator (invoice domain) | DELETE (logic migrates to `app/services/memo/graph.py`) |
| `agents/audit_agent.py` | Append-only writes to `audit_logs` | MODIFY → `app/services/audit/audit_persistence.py` |
| `agents/memory_agent.py` | Short-term + long-term memory with consent gate | MODIFY → `app/services/memory/` (keep consent-gate logic) |
| `agents/ingestion_agent.py` | Query parsing for invoice intent signals | DELETE (replaced by ticker resolver + data-source factory) |
| `agents/web_agent.py` | DuckDuckGo search wrapper | DELETE (uncitable, replaced by tiered data sources) |
| `agents/db_query_agent.py` | Invoice/vendor SQL queries | DELETE |
| `agents/validation_agent.py` | Invoice cross-checks | DELETE (sufficiency reviewer is conceptual successor) |
| `agents/risk_agent.py` | Risk scoring + escalation flag | MODIFY → `app/services/memo/confidence_service.py` |
| `agents/db_control_agent.py` | Propose-only DB write pattern | MODIFY → `app/controllers/watchlist_controller.py` (Phase 5) |
| `agents/visualization_agent.py` | Matplotlib bar/line chart agent | DELETE (charts deferred to Phase 5 if needed) |
| `graph/state.py` | TypedDict for shared agent state | DELETE (replaced by internal `MemoState` dataclass) |
| `graph/nodes.py` | Node definitions for LangGraph | DELETE (collapse into service methods) |
| `graph/graph.py` | **MISSING** — referenced but never created | NEW in `app/services/memo/graph.py` |
| `tools/sql_tools.py` | psycopg2 raw queries | DELETE (replaced by `app/core/database.py` async singleton) |
| `tools/web_tools.py` | DuckDuckGo HTTP wrapper | DELETE |
| `tools/file_tools.py` | PDF (PyPDF2) + CSV (pandas) parser | MODIFY → `app/services/ingestion/file_parser.py` |
| `tools/chart_tools.py` | Matplotlib helpers | DELETE (return in Phase 5 if needed) |
| `memory/short_term.py`, `long_term.py`, `document_memory.py` | In-memory + Postgres-backed memory stores | DELETE; reimplement async in `app/services/memory/` |
| `db/schema.sql` | Hand-rolled Postgres DDL (vendors, invoices, persistent_memory, audit_logs) | DELETE; port to Alembic `001_initial_schema.py` + subsequent migrations |
| `db/seed.sql` | Sample vendor + invoice rows | DELETE; replace with seed of US/India/UK tickers |
| `api/app.py` | Streamlit monolith UI | DELETE (Streamlit becomes a thin client in `frontend/` in Phase 5) |
| `eval/run_eval.py` | Legacy invoice test runner | DELETE; replaced by `src/eval/run_eval.py` |
| `eval/test_cases.json` | Invoice test scenarios | DELETE; replaced by `data/raw/golden_set/v1.json` |

### Files preserved as-is

| File | Purpose |
|---|---|
| `CODING_PRACTICES.md` | Engineering standards (async-first, naming, types, layered design) |
| `ENGINEERING_BLUEPRINT.md` | Architecture standards (Factory+Strategy, file placement, async rules, etc.) |
| `docs/PLAN-equity-research-agent.md` | Authoritative project plan |
| `documentation.md` | This file |
| `.hub/usage.json` | Hub command ledger |

### Target structure (created across phases)

See `docs/PLAN-equity-research-agent.md` §4 for the full target tree. Summary:

- **`app/`** — FastAPI runtime: api / controllers / services (llm, data_sources, embeddings, vector_store, retrieval, memo, ingestion, ticker, audit) / schemas / prompts / core / middleware
- **`src/`** — Non-runtime AI/pipeline library: eval (RAGAS, retrieval metrics, cost tracker, hybrid-ratio sweep) / training (Phase 4 only)
- **`configs/`** — YAML config (hybrid_search, eval, ticker_aliases, training)
- **`data/`** — raw / interim / processed (golden set lives in `data/raw/golden_set/`)
- **`models/`** — Phase 4 LoRA adapters + model cards
- **`alembic/`** — versioned schema migrations
- **`scripts/`** — `smoke_test.py`, `ingest_watchlist.py`
- **`tests/`** — `unit/`, `integration/`, `conftest.py`
- **`frontend/`** — Phase 5 Streamlit client

---

## 4. Centralization invariants (where to make a change)

| If you want to… | Touch |
|---|---|
| Swap the LLM provider | `app/services/llm/<new>_service.py` + 1 branch in `factory.py` + 1 config field |
| Add a data source (e.g. Moneycontrol India) | `app/services/data_sources/<new>_source.py` + 1 factory branch + 1 config field |
| Tune BM25:dense ratio | `configs/hybrid_search.yaml` only |
| Change memo output schema | `app/schemas/memo_schema.py` only |
| Edit any prompt | `app/prompts/<name>_prompt.py` |
| Change DB schema | new Alembic migration in `alembic/versions/` |
| Swap vector store | `app/services/vector_store/<new>_store.py` + 1 factory branch |
| Change retry / fallback policy | `app/services/llm/retry.py` only |
| Change chunking | `app/services/ingestion/chunking_service.py` only |
| Add a market | `Market` enum + `app/services/data_sources/<market>_source.py` + ticker resolver entry |

Anything that requires touching more files than this is a sign the abstraction has rotted. Fix the abstraction before the feature.

---

## 5. Tech stack (current decisions)

| Layer | Choice |
|---|---|
| Web framework | FastAPI (async) |
| DB | PostgreSQL + pgvector |
| DB driver | async SQLAlchemy + asyncpg |
| Migrations | Alembic |
| Config | Pydantic Settings (`.env`) |
| Logging | structlog (JSON in prod, Console in debug) + `request_id` middleware |
| LLM primary | Groq (free tier) |
| LLM fallback | Gemini 2.0 Flash (free tier) |
| Embeddings | `BAAI/bge-large-en-v1.5` (local) |
| Lexical | Postgres `tsvector` + `rank_bm25` |
| Retrieval fusion | Reciprocal Rank Fusion, ratio empirically tuned (Phase 1) |
| Filings — US | `edgartools` |
| Filings — India | `nsepython` / BSE API |
| Filings — UK | Companies House REST API |
| Prices/fundamentals | `yfinance` (multi-market) + Alpha Vantage fallback |
| Web search | Google CSE (100/day free, primary) → DuckDuckGo (unlimited fallback) |
| Content extraction | crawl4ai (Playwright, primary) → trafilatura (urllib3, fallback) |
| News | RSS + content extractor chain → search source chain → Selenium (last-resort, opt-in) |
| Orchestration | LangGraph (sufficiency loop, capped at 3 iterations) |
| Eval | RAGAS only (no LLM-as-judge) |
| Observability | Langfuse Cloud free tier (no Docker) |
| UI (Phase 5) | Streamlit client → FastAPI |
| Testing | pytest + pytest-asyncio (auto mode) |
| Lint | ruff |

---

## 6. Decisions log

Material decisions captured here so future-me (or a reviewer) can understand the why.

| Date | Decision | Reason |
|---|---|---|
| 2026-04-24 | Pivot from invoice/vendor ops to multi-market equity research memos | Existing invoice domain has weak portfolio appeal; safety scaffolding (audit, consent, propose-only) carries over cleanly |
| 2026-04-24 | Audience: quant/analyst power user (not retail) | Justifies rigor over UX polish; raises the bar on data breadth and citation quality |
| 2026-04-24 | Output: on-demand research memos + event-triggered deep-dives (no live signals) | Reflection loops are valuable for memos, ruinous for signals. Free-data path. |
| 2026-04-24 | Fine-tuning is last-resort, conditional on RAGAS faithfulness < 0.90 | Avoid the "fine-tuning theater" anti-pattern; honest negative result IS the portfolio artifact |
| 2026-04-24 | RAGAS only for evals; no LLM-as-judge | Simpler eval harness; covers faithfulness + answer-relevance + context-precision/recall |
| 2026-04-24 | Langfuse Cloud free tier (no Docker) | Self-hosting requires Postgres+Clickhouse+Redis stack — not worth it for solo project |
| 2026-04-24 | Tiered scraping: SEC/yfinance → RSS+trafilatura → search API → Selenium last-resort | Selenium is fragile, slow, ToS-risky; covers 80% of need without it |
| 2026-04-25 | Multi-market in scope (US/India/UK), still equities-only | Architecture supports market expansion via new data-source strategies. Increases differentiation vs. US-centric Gemini grounding. |
| 2026-04-25 | LLM stack: Groq primary + Gemini 2.0 Flash fallback | Both free tier; Gemini's 1M context handles long filings if Groq context limits hit |
| 2026-04-25 | Hybrid retrieval ratio tuned empirically in Phase 1, written to `configs/hybrid_search.yaml` | Avoid arbitrary defaults; let MRR@10 on a seed golden set decide |
| 2026-04-25 | RAGAS routed through our `LLMService` first; fallback to RAGAS's own LLM if adapter incompatible | Trace consistency preferred; pragmatic fallback if it doesn't work |
| 2026-04-25 | Adopt FastAPI-layered architecture per `ENGINEERING_BLUEPRINT.md` (router → controller → service → persistence) | User has higher engineering standards than the existing repo reflects; layered design + Factory+Strategy match centralization goal |
| 2026-04-25 | Streamlit demoted from app to thin client; UI deferred until core is solid | Functional core first; cool UI/UX is a polish pass after Phase 4 |
| 2026-05-04 | Replaced Tavily with Google CSE → DDG fallback chain (completely free) | Tavily has a cost per query; CSE is 100/day free, DDG is unlimited and key-free |
| 2026-05-04 | Content extraction: crawl4ai (primary) → trafilatura (fallback) | crawl4ai handles JS-heavy sites via Playwright; trafilatura is fast for static HTML; both free |
| 2026-05-04 | Selenium-driven Google Search added as opt-in experimental source (not in any market list) | Google ToS gray area; CAPTCHA hits immediately in headless mode — useful as emergency fallback only |
| 2026-05-04 | Selenium-ChatGPT scraping rejected (ToS violation) | Explicitly blocks automated access; risk not justified |
| 2026-05-04 | Golden set path corrected: `src/eval/golden_set_queries.json` (was `data/raw/golden_set/v1.json`) | Only the src/ path file existed; configs/eval.yaml now points at the correct path |

---

## 7. Open questions (parked)

See `docs/PLAN-equity-research-agent.md` §12. Summary:

1. Watchlist auto-refresh (nightly re-run of saved memos)? — deferred to post-Phase 5
2. Additional markets (Germany DAX, Japan TSE)? — architecture supports; deferred
3. Public API with auth? — current scope is personal/portfolio; deferred until external demo

---

## 8. How to update this file

End of each phase, update:
- §2 status table
- §3 file map (new files added, fates resolved)
- §6 decisions log (any material decision since last update)
- "Last updated" header date

If a decision is reversed, leave the original entry in the log and add a new entry with the reversal + reason. Do not edit history.
