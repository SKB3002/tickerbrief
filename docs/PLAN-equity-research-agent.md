# PLAN — Equity Research Agent

**Status:** Planning (no code yet)
**Owner:** Suyash
**Architecture:** FastAPI layered service (`app/`) + AI pipeline library (`src/`) + optional Streamlit client (`frontend/`)
**Engineering Standards:** `CODING_PRACTICES.md` + `ENGINEERING_BLUEPRINT.md` (async-first, Factory+Strategy for swappable behaviors, layered architecture)
**Pivot From:** Autonomous Finance Ops Agent (invoice/vendor pipeline)
**Pivot To:** On-demand, multi-market equity research memo generator for quant/analyst power users

---

## 0. Assumptions & Defaults

| Question | Choice | Source / Override |
|---|---|---|
| LLM stack | **Groq** (primary, free) + **Gemini 2.0 Flash** (fallback, free) | User-confirmed. Override by adding new provider to `app/services/llm/factory.py`. |
| Vector DB | **pgvector** (Postgres already in stack) | One fewer service; transactional consistency with `audit_logs`. |
| Embeddings baseline | `BAAI/bge-large-en-v1.5` via `sentence-transformers` | Local-runnable, strong on financial text. Swap via `app/services/embeddings/factory.py`. |
| Lexical retrieval | Postgres `tsvector` + BM25 (via `rank_bm25`) | Hybrid (BM25 + dense) — **ratio tuned empirically in Phase 1**, stored in `configs/hybrid_search.yaml`. |
| Markets supported | **US (SEC EDGAR) + India (BSE/NSE) + UK (Companies House)** | User-confirmed; architecture allows adding markets via new data-source strategies. |
| Ticker input | Ticker symbol OR company name → resolver maps to (market, ticker) tuple | Phase 0 scaffolding task. |
| News / web data | **Tiered:** RSS+trafilatura (primary) → Tavily/Brave Search API (free tier) + trafilatura → Selenium (last-resort, one site only) | Selenium avoided for legal/operational reasons (scraping ToS, Cloudflare, brittleness). |
| Price / fundamentals | `yfinance` (works multi-market: `RELIANCE.NS`, `ULVR.L`, `AAPL`) + Alpha Vantage free fallback | |
| Observability | **Langfuse Cloud free tier** (no Docker) | User-confirmed. |
| Eval framework | **RAGAS only** (no LLM-as-judge) — faithfulness, answer-relevance, context-precision, context-recall, + retrieval MRR@k / Recall@k | User-confirmed. |
| RAGAS LLM | **Route through our `LLMService` abstraction first**; if RAGAS's internal LLM adapter can't accept it, fall back to letting RAGAS call the provider directly | User-confirmed tradeoff. |
| Export format | Markdown first, PDF via WeasyPrint second | |
| UI | **Deferred** — cool UI/UX happens only after core works. Minimal Streamlit or API-only during Phases 0–4. | User-confirmed. |

---

## 1. Goals

### 1.1 User-Value Goals
1. **Ticker (or name) in → structured analyst memo out.** 2–5 pages. Works for `NVDA`, `RELIANCE.NS`, `ULVR.L`, `"Tata Motors"`.
2. **Event-triggered deep-dives.** First-class handling of freshly filed 10-K / 10-Q / 8-K / Indian annual reports / UK strategic reports / earnings-call transcripts.
3. **Every claim cited.** Every non-trivial sentence links to a specific retrieved chunk with source + URL + date.
4. **Structured memo schema.** Thesis / financials / risks / catalysts / valuation sanity / bear case / citations / data-as-of.
5. **Sufficiency-aware.** Thin coverage is stated explicitly, never hallucinated.

### 1.2 Engineering / Portfolio Goals
1. **Layered FastAPI service** matching the blueprint (Router → Controller → Service → Persistence), async-first.
2. **Factory + Strategy** applied consistently: LLM, data sources, embeddings, vector store. Swapping any one = one new file + one factory branch + **zero caller changes**.
3. **Agentic retrieval with self-reflective sufficiency loop** (capped, measured, traced).
4. **RAG done properly** — hybrid retrieval with empirically-tuned BM25:dense ratio; domain-specific chunking for 100k+ token filings; pgvector.
5. **Eval-first engineering** — RAGAS faithfulness/answer-relevance/context-precision/recall + retrieval MRR/Recall + per-memo cost, in `src/eval/`, CI-friendly.
6. **Observability by default** — Langfuse on every LLM call and agent step, wired in exactly one place (the LLM service base class).
7. **Safety-preserving pivot** — immutable `audit_logs`, consent-gated long-term memory, propose-only state mutations carried over from Finance Ops repo.
8. **Phase-gated fine-tuning** — LoRA + domain-adapted embeddings **only if** RAGAS faithfulness < 0.90 on baseline. Discipline: don't fine-tune for the sake of it.

---

## 2. Non-Goals

- ❌ Real-time / streaming / signals / alerts (seconds-to-minutes latency per memo is fine)
- ❌ Advice or "BUY/SELL" recommendations (schema has no `recommendation` field — enforced structurally)
- ❌ Multi-asset beyond equities (no FX, crypto, commodities, fixed income — but **multi-market equities IS in scope**)
- ❌ Backtesting / P&L sim / position sizing / factor modeling
- ❌ Brokerage / order entry / portfolio optimization
- ❌ Fancy UI until core works (Streamlit minimal, then iterate)
- ❌ High-frequency / intraday anything

---

## 3. Tech Stack

| Layer | Choice | Justification |
|---|---|---|
| Web framework | **FastAPI** (async) | Matches blueprint; layered architecture; auto-docs; swap-in for CLI consumers later. |
| DB driver | **async SQLAlchemy** via `app/core/database.py` singleton | Named params only; transactional context manager; pool-managed. |
| Migrations | **Alembic** from day one | Schema changes reviewable and reversible. |
| Config | **Pydantic Settings** (`app/core/config.py`) + `.env` | Fail-fast on missing required fields. |
| Logging | **structlog** (JSON in prod, Console in debug) + `request_id` middleware | snake_case event names, kwargs only. |
| LLM — primary | **Groq** (llama-3.3-70b-versatile or similar) via factory | Free, fast. |
| LLM — fallback | **Gemini 2.0 Flash** via factory | Free, large context (1M), resilient fallback. |
| Retry/fallback shim | `@llm_retry` decorator + provider chain in factory | Single point of change for provider policy. |
| Embeddings | `BAAI/bge-large-en-v1.5` via factory | Swap-out path for Phase 4B fine-tuned adapter. |
| Vector DB | **pgvector** | Single Postgres; `hnsw` index. |
| Lexical | Postgres `tsvector` + `rank_bm25` | Hybrid fusion (RRF) with dense retrieval. |
| SEC filings | `edgartools` | Parses 10-K sections and XBRL correctly. |
| India filings | BSE India API + NSE scraper-lite wrapper (`nsepython` or similar) | Free public endpoints. |
| UK filings | Companies House REST API (free API key) | Official, rate-limited. |
| Prices / fundamentals | `yfinance` (multi-market via suffixes: `.NS`, `.L`) + Alpha Vantage fallback | Same strategy file covers all markets. |
| News / web | RSS feeds (Yahoo Finance per-ticker, Reuters, Google News) + `trafilatura` → Tavily/Brave free API → `trafilatura` → Selenium last-resort | Tiered; Selenium only for one site if nothing else works. |
| Ticker resolver | `yfinance.Ticker` name search + fallback lookup table in `configs/ticker_aliases.yaml` | Handles "Tata Motors" → `TATAMOTORS.NS`. |
| Chunking | Section-aware splitter (custom) + `langchain_text_splitters` for non-filings | Generic chunkers destroy financial tables. |
| Orchestration | **LangGraph** for the sufficiency-loop state machine | Conditional edges + iteration cap. |
| Eval | **RAGAS only** (no LLM-judge) + retrieval MRR/Recall + cost tracker | Lives in `src/eval/`. |
| Observability | **Langfuse Cloud** (free tier) | SDK wired once in `LLMService` base. |
| UI (Phase 5) | Streamlit in `frontend/` consuming FastAPI `/api/v1/memos` | Client-only; API is the contract. |
| Testing | `pytest` + `pytest-asyncio` (auto mode) | Unit vs. integration with mocked persistence fixture. |
| Lint | `ruff check` + `ruff format` | Matches blueprint. |

---

## 4. File Structure (target)

```
Autonomous_Finance_Ops_Agent/
├── CLAUDE.md                                # MODIFY — rewrite for equity domain
├── documentation.md                         # NEW — living file-by-file status doc
├── README.md                                # MODIFY
├── .env.example                             # NEW
├── requirements.txt                         # MODIFY — FastAPI/Alembic/async deps
├── pyproject.toml                           # NEW — ruff + pytest config
├── alembic.ini                              # NEW
├── CODING_PRACTICES.md                      # REUSE (engineering standard)
├── ENGINEERING_BLUEPRINT.md                 # REUSE (engineering standard)
├── docs/
│   ├── PLAN-equity-research-agent.md        # this file
│   └── memo-schema.md                       # NEW (memo structured-output contract)
│
├── app/                                     # FastAPI runtime
│   ├── main.py                              # create_app() + lifespan
│   ├── api/
│   │   ├── router.py                        # central router aggregator
│   │   └── v1/
│   │       ├── memo_router.py               # POST /memos, GET /memos/{id}, GET /memos
│   │       └── watchlist_router.py          # Phase 5 — propose-only save
│   ├── controllers/
│   │   ├── memo_controller.py               # orchestrates memo-gen end-to-end
│   │   └── watchlist_controller.py          # Phase 5
│   ├── services/
│   │   ├── llm/                             # Factory+Strategy — capability: LLM call
│   │   │   ├── __init__.py
│   │   │   ├── base.py                      # LLMService ABC
│   │   │   ├── factory.py                   # get_llm_service() + provider chain
│   │   │   ├── groq_service.py
│   │   │   ├── gemini_service.py
│   │   │   ├── exceptions.py                # LLMError hierarchy
│   │   │   └── retry.py                     # @llm_retry decorator
│   │   ├── data_sources/                    # Factory+Strategy — capability: domain data
│   │   │   ├── __init__.py
│   │   │   ├── base.py                      # DataSource Protocol
│   │   │   ├── factory.py                   # get_source() / get_sources_for_market()
│   │   │   ├── sec_edgar_source.py          # US 10-K/10-Q/8-K
│   │   │   ├── bse_nse_source.py            # India annual reports + announcements
│   │   │   ├── companies_house_source.py    # UK filings
│   │   │   ├── yfinance_source.py           # prices/fundamentals (all markets)
│   │   │   ├── rss_news_source.py           # RSS + trafilatura
│   │   │   ├── web_search_source.py         # Tavily/Brave + trafilatura
│   │   │   ├── selenium_source.py           # LAST RESORT ONLY
│   │   │   └── exceptions.py                # DataSourceError hierarchy
│   │   ├── embeddings/                      # Factory+Strategy — capability: vectorize
│   │   │   ├── __init__.py
│   │   │   ├── base.py
│   │   │   ├── factory.py
│   │   │   ├── bge_service.py               # default
│   │   │   └── finetuned_service.py         # Phase 4B only — drop-in
│   │   ├── vector_store/                    # Factory+Strategy — capability: ANN search
│   │   │   ├── __init__.py
│   │   │   ├── base.py
│   │   │   ├── factory.py
│   │   │   └── pgvector_store.py
│   │   ├── retrieval/
│   │   │   ├── hybrid_retriever.py          # BM25 + dense + RRF, ratio from configs
│   │   │   └── sufficiency_reviewer.py      # self-reflection loop (uses LLMService)
│   │   ├── memo/
│   │   │   ├── synthesizer_service.py       # memo generation w/ structured output
│   │   │   └── memo_persistence.py          # CRUD on memos + memo_citations
│   │   ├── ingestion/
│   │   │   ├── chunking_service.py          # section-aware splitter
│   │   │   └── ingest_service.py            # fetch → chunk → embed → upsert (idempotent)
│   │   ├── ticker/
│   │   │   └── resolver_service.py          # name/ticker → (market, canonical_ticker)
│   │   └── audit/
│   │       └── audit_persistence.py         # immutable append to audit_logs
│   ├── schemas/
│   │   ├── memo_schema.py                   # MemoRequest / MemoResponse / MemoDetail
│   │   ├── retrieval_schema.py              # RetrievedChunk, RetrievedContext
│   │   ├── data_source_schema.py            # DataSourceQuery / DataSourceResult
│   │   ├── llm_schema.py                    # LLMRequest / LLMResponse
│   │   └── ticker_schema.py                 # Market enum, ResolvedTicker
│   ├── prompts/
│   │   ├── memo_synthesis_prompt.py
│   │   ├── sufficiency_rubric_prompt.py
│   │   └── query_expansion_prompt.py
│   ├── core/
│   │   ├── config.py                        # Pydantic Settings
│   │   ├── database.py                      # async singleton
│   │   └── logging.py                       # structlog setup
│   └── middleware/
│       └── request_logging_middleware.py
│
├── src/                                     # AI/pipeline library (non-runtime)
│   ├── eval/
│   │   ├── ragas_runner.py                  # RAGAS via LLMService; fallback to own LLM
│   │   ├── retrieval_metrics.py             # MRR@k, Recall@k, nDCG@k
│   │   ├── cost_tracker.py                  # Langfuse trace → cost/memo
│   │   ├── hybrid_ratio_sweep.py            # Phase 1 BM25:dense ratio search
│   │   ├── golden_set_loader.py
│   │   └── run_eval.py                      # single entry — full harness
│   └── training/                            # Phase 4 only
│       ├── distill_dataset.py               # 4A
│       ├── lora_train.py                    # 4A
│       └── embed_finetune.py                # 4B
│
├── configs/
│   ├── hybrid_search.yaml                   # BM25:dense ratio, k, RRF constant
│   ├── eval.yaml                            # golden set path, thresholds
│   ├── ticker_aliases.yaml                  # name → canonical fallback map
│   └── training.yaml                        # Phase 4
│
├── data/
│   ├── raw/
│   │   ├── golden_set/                      # versioned golden set JSONs
│   │   └── filing_snapshots/
│   ├── interim/
│   └── processed/
│
├── models/                                  # Phase 4 artifacts + model cards
│
├── alembic/
│   ├── env.py
│   └── versions/
│       ├── 001_initial_schema.py            # audit_logs, persistent_memory, tickers
│       ├── 002_enable_pgvector.py           # CREATE EXTENSION vector
│       ├── 003_filings_and_chunks.py        # filings, filing_chunks (vector col)
│       ├── 004_memos_and_citations.py       # memos, memo_citations, eval_runs
│       └── ...
│
├── scripts/
│   ├── smoke_test.py                        # end-to-end memo on one ticker
│   └── ingest_watchlist.py                  # bulk filing ingestion
│
├── tests/
│   ├── conftest.py                          # mocked persistence + LLM fixtures
│   ├── unit/                                # pure logic, no mocks
│   └── integration/                         # HTTP endpoints w/ mocked persistence
│
└── frontend/                                # Phase 5 only — Streamlit client
    └── app.py                               # calls /api/v1/memos
```

---

## 5. Reuse vs. Rebuild Matrix

| Existing File / Module | Action | Reason |
|---|---|---|
| `CLAUDE.md` | MODIFY | Rewrite for equity + FastAPI-layered architecture. |
| `README.md` | MODIFY | Pivot + architecture messaging. |
| `requirements.txt` | MODIFY | Add fastapi, uvicorn, sqlalchemy[asyncio], alembic, asyncpg, pgvector, langgraph, langfuse, ragas, edgartools, yfinance, sentence-transformers, rank_bm25, trafilatura, feedparser, httpx, pydantic-settings, structlog, ruff, pytest, pytest-asyncio. Drop PyPDF2-only, psycopg2 (replace with asyncpg). |
| `db/schema.sql` + `db/seed.sql` | DELETE after porting | Convert to Alembic migrations `001_…` and `002_…`. |
| `agents/orchestrator.py` | DELETE | Logic migrates to `memo_controller.py` + LangGraph state machine in `app/services/memo/`. |
| `agents/memory_agent.py` | MODIFY → `app/services/memory/` (keep consent gate logic) | Consent gate is domain-agnostic and worth keeping. |
| `agents/audit_agent.py` | MODIFY → `app/services/audit/audit_persistence.py` | Immutable logging stays; rewrite as async persistence layer. |
| `agents/ingestion_agent.py` | DELETE | Replaced by ticker resolver + data-source factory. |
| `agents/web_agent.py` | DELETE | DuckDuckGo scrape unreliable; replaced by tiered data sources. |
| `agents/db_query_agent.py` | DELETE | Invoice-specific; retrieval layer replaces it. |
| `agents/validation_agent.py` | DELETE | Invoice cross-check doesn't map; sufficiency reviewer is conceptual successor. |
| `agents/risk_agent.py` | MODIFY → `app/services/memo/confidence_service.py` | Repurpose as citation-density + contradiction scorer on memo output. |
| `agents/db_control_agent.py` | MODIFY → `app/controllers/watchlist_controller.py` (Phase 5) | Propose-only pattern preserved. |
| `agents/visualization_agent.py` | DELETE | Charts can be generated server-side in `memo` service if needed; no separate agent. |
| `graph/state.py` | DELETE | New `MemoState` lives in `app/services/memo/state.py` (internal dataclass for LangGraph). |
| `graph/nodes.py` | DELETE | Nodes collapse into service methods. |
| `graph/graph.py` | was-missing → NEW in `app/services/memo/graph.py` | The known gap; built properly this time. |
| `tools/sql_tools.py` | DELETE | Replaced by `app/core/database.py` singleton. |
| `tools/chart_tools.py` | DELETE | Matplotlib not needed pre-UI; add back in Phase 5 if needed. |
| `tools/file_tools.py` | MODIFY → `app/services/ingestion/file_parser.py` | PDF/CSV parse still useful for user-uploaded filings. |
| `tools/web_tools.py` | DELETE | DuckDuckGo scrape; replaced by tiered sources. |
| `memory/short_term.py`, `long_term.py`, `document_memory.py` | DELETE and re-implement | Port logic into `app/services/memory/` with async patterns. Consent gate is the keeper. |
| `api/app.py` | DELETE | Streamlit monolith → thin client in `frontend/` (Phase 5). |
| `eval/run_eval.py` | DELETE | New harness in `src/eval/run_eval.py`. |
| `eval/test_cases.json` | DELETE | Replaced by versioned `data/raw/golden_set/*.json`. |

Everything else listed in §4 is **NEW**.

---

## 6. Centralization Matrix (single-file-to-change invariants)

Matches the user's explicit ask: one change = one file (or factory branch) wherever possible.

| Change | Files touched |
|---|---|
| Swap LLM provider | 1 new `app/services/llm/<provider>_service.py` + 1 branch in `factory.py` + 1 config field. **Zero caller changes.** |
| Add new data source (e.g. Moneycontrol India) | 1 new `<source>_source.py` + 1 branch in `data_sources/factory.py` + 1 config field. |
| Change hybrid BM25:dense ratio | `configs/hybrid_search.yaml` only (one line). |
| Change memo output schema | `app/schemas/memo_schema.py` only (consumers validate against it). |
| Change any prompt | Single file in `app/prompts/`. |
| Change DB schema | New Alembic migration only. |
| Swap vector store | 1 new file + 1 factory branch. |
| Change retry policy | `app/services/llm/retry.py` only. |
| Change chunking strategy | `app/services/ingestion/chunking_service.py` only. |
| Add a market (e.g. Germany / DAX) | 1 new data-source strategy + 1 `Market` enum value + ticker resolver entry. |
| Phase 4 fine-tuned model swap-in | 1 new `finetuned_service.py` (LLM or embedder) + 1 factory branch. **Zero caller changes.** |

This is enforced by the Factory + Strategy pattern per `ENGINEERING_BLUEPRINT.md §8`. Any `if provider == "..."` outside a factory file is a code-review reject.

---

## 7. Phased Task Breakdown

### Phase 0 — Scaffolding + architecture pivot

**Goal:** Kill the Streamlit monolith and agent sprawl. Stand up the FastAPI layered skeleton per blueprint. Strip invoice domain. Safety layer (audit + consent) preserved.

**Effort:** 16–24 H

**Entry:** Plan approved.

**Tasks:**
- [ ] 0.1 Initialize FastAPI skeleton: `app/main.py` (create_app + lifespan), `app/api/router.py`, versioned `/api/v1` mount. → **Verify:** `uvicorn app.main:app --reload` starts; `GET /api/v1/health` returns 200.
- [ ] 0.2 `app/core/config.py` — Pydantic Settings with required fields: `db_host`, `db_user`, `db_password`, `db_name`, `groq_api_key`, `gemini_api_key`, `langfuse_public_key`, `langfuse_secret_key`, `tavily_api_key`, `companies_house_api_key`, `newsapi_key` (optional). `.env.example` checked in. → **Verify:** missing required field crashes on startup.
- [ ] 0.3 `app/core/database.py` — async SQLAlchemy singleton (pool_size=10, max_overflow=5, pool_pre_ping, pool_recycle=3600) with `query`, `query_one`, `write`, `write_returning_id`, `write_many`, `transaction()`. → **Verify:** basic round-trip to `SELECT 1`.
- [ ] 0.4 `app/core/logging.py` + `app/middleware/request_logging_middleware.py` — structlog + `request_id` contextvar binding. JSON in prod, Console in debug. → **Verify:** one request produces one `request_handled` log line with `request_id`.
- [ ] 0.5 Alembic init + migrations 001/002/003/004 (see §4 tree). Include `CREATE EXTENSION IF NOT EXISTS vector;` in 002. `filing_chunks.embedding vector(1024)` with an `hnsw` index. → **Verify:** `alembic upgrade head` succeeds on fresh DB.
- [ ] 0.6 Port `audit_logs` + `persistent_memory` (keep existing shape) + add `tickers`, `filings`, `filing_chunks`, `memos`, `memo_citations`, `eval_runs`. Seed 15–20 tickers across US + India + UK (NVDA, AAPL, MSFT, RELIANCE.NS, TCS.NS, INFY.NS, HDFCBANK.NS, ULVR.L, HSBA.L, BP.L, ...). → **Verify:** `SELECT market, count(*) FROM tickers GROUP BY market;` shows all three.
- [ ] 0.7 LLM factory scaffolding: `app/services/llm/{base.py, factory.py, groq_service.py, gemini_service.py, exceptions.py, retry.py}` with **Langfuse SDK wired in the base `generate()` method** (single wiring point). Provider chain: Groq → on LLMRateLimitError/LLMTimeoutError fall through to Gemini. → **Verify:** a trivial `generate("hello")` call succeeds via Groq; with Groq key invalid, falls back to Gemini; Langfuse trace appears in cloud dashboard.
- [ ] 0.8 Data-source factory scaffolding: `base.py` (DataSource Protocol), `factory.py` (`get_sources_for_market(market)`), `exceptions.py`. Concrete strategies come in Phase 1. → **Verify:** `get_sources_for_market(Market.US)` returns an empty-but-typed list without error (strategies are Phase 1).
- [ ] 0.9 Embeddings factory + `bge_service.py`. Vector-store factory + `pgvector_store.py` with `upsert`, `similarity_search(k, ticker_filter)`. → **Verify:** round-trip — embed 10 strings, upsert, retrieve top-3 for a query, non-empty result.
- [ ] 0.10 Ticker resolver service — `resolve(input: str) -> ResolvedTicker(market, canonical_ticker)` via `yfinance.Ticker` search + `configs/ticker_aliases.yaml` fallback. → **Verify:** `"Tata Motors"` → `TATAMOTORS.NS`; `"unilever"` → `ULVR.L`; `"NVDA"` → `NVDA`.
- [ ] 0.11 Pytest + conftest: async client fixture, mocked persistence fixture, mocked LLM fixture. First integration test: `test_health_returns_200`. → **Verify:** `pytest` runs clean.
- [ ] 0.12 Ruff config in `pyproject.toml`; `ruff check .` + `ruff format --check .` clean. → **Verify:** CI-friendly; exit 0.
- [ ] 0.13 **Delete** legacy folders: `agents/`, `tools/`, `memory/`, `graph/`, `api/`, `db/`, old `eval/*`. Save anything valuable to git history first via a tagged commit `v0-pre-pivot`. → **Verify:** `grep -rn "from agents\." .` returns nothing; `grep -rn "invoice\|vendor" app/ src/ tests/` nothing.
- [ ] 0.14 Rewrite `CLAUDE.md` for the new layered architecture (commands, structure, centralization invariants). Seed `documentation.md`. → **Verify:** no "invoice"/"vendor" in either.

**Exit:** FastAPI boots. Health endpoint green. Langfuse receives a trace from a trivial LLM call. pgvector round-trip works. Ticker resolver handles all 3 markets. Tests pass. Ruff clean.

---

### Phase 1 — Multi-market data sources + RAG ingestion + hybrid retrieval

**Goal:** Given a resolved ticker, fetch from the right per-market sources + yfinance + news; chunk, embed, upsert; retrieve hybridly with an empirically-tuned BM25:dense ratio.

**Effort:** 28–36 H

**Entry:** Phase 0 exit.

**Tasks:**
- [ ] 1.1 `sec_edgar_source.py` — via `edgartools`; 10-K / 10-Q / 8-K fetch by ticker; returns typed `DataSourceResult` with section-tagged text blocks. → **Verify:** NVDA 10-K fetch returns ≥5 named sections (Item 1, 1A, 7, 7A, 8).
- [ ] 1.2 `bse_nse_source.py` — annual reports + corporate announcements for `.NS` / `.BO` tickers (via `nsepython` or similar). → **Verify:** `RELIANCE.NS` returns recent announcements.
- [ ] 1.3 `companies_house_source.py` — UK filings via Companies House REST API (key in config). → **Verify:** `ULVR.L` (mapped to its CH company number) returns recent accounts filing.
- [ ] 1.4 `yfinance_source.py` — last close / 52wk / market cap / P/E / P/S / revenue TTM / EPS TTM; works for all three markets. → **Verify:** round-trip for one ticker from each market.
- [ ] 1.5 `rss_news_source.py` — aggregate Yahoo Finance per-ticker RSS + Reuters RSS + Google News RSS; deduplicate by URL; full-text extract via `trafilatura`; last-14-day window. → **Verify:** liquid ticker returns ≥5 articles with non-empty text; illiquid returns empty (not crash).
- [ ] 1.6 `web_search_source.py` — Tavily (free tier) primary, Brave Search fallback; returns URLs → `trafilatura` extracts text. → **Verify:** query `"NVDA Q3 data center revenue"` returns ≥3 relevant articles.
- [ ] 1.7 `selenium_source.py` — **stub only for now**; documented "last-resort, one site" policy. Headless Chrome via `playwright-stealth` ready to wire if a specific source demands it. → **Verify:** file exists with `NotImplementedError` and a docstring explaining policy.
- [ ] 1.8 `chunking_service.py` — section-aware splitter: respect `Item 1`, `Item 1A`, `Item 7` boundaries; preserve table rows (heuristic on `|` or consistent whitespace); target 800–1200 tokens with 100-token overlap. Fallback to recursive text splitter for non-filing sources. → **Verify:** no chunk crosses section boundary on a sample 10-K; mean chunk length within ±20% of target.
- [ ] 1.9 `ingest_service.py` — per-source pipeline: fetch → chunk → embed (batched) → upsert into `filings` + `filing_chunks`. Idempotent on `(ticker, source, content_hash)`. → **Verify:** running twice doesn't duplicate.
- [ ] 1.10 `hybrid_retriever.py` — dense (pgvector cosine, top-k_dense) + BM25 (over a `tsvector`-backed or in-memory index, top-k_lex) fused via **Reciprocal Rank Fusion** with ratio weights from `configs/hybrid_search.yaml`. → **Verify:** typed `RetrievedContext` returned on a sample query; both source lists non-empty.
- [ ] 1.11 **`src/eval/hybrid_ratio_sweep.py`** — sweep BM25:dense weight from 0:1 → 1:0 in 0.1 steps on a seed golden set of 15–20 queries; measure MRR@10, Recall@10; pick winner; write to `configs/hybrid_search.yaml`. → **Verify:** sweep output markdown in `eval/reports/ratio_sweep_<timestamp>.md`; chosen ratio committed.
- [ ] 1.12 `scripts/ingest_watchlist.py` — bulk ingest latest filings for all seeded tickers (all 3 markets). → **Verify:** `SELECT market, count(*) FROM filing_chunks JOIN tickers USING (ticker) GROUP BY market;` ≥ 500 chunks per market.
- [ ] 1.13 `POST /api/v1/retrieval/preview` (dev endpoint) — given `{ticker|name, question}`, returns resolved ticker + retrieved chunks. **Useful for manual quality inspection before memo synthesis exists.** → **Verify:** integration test passes; manual spot-check on 5 tickers across markets returns sensible chunks.

**Exit:** For any ticker in US / India / UK, the retrieval endpoint returns ≥15 relevant, correctly-cited chunks from ≥3 source types within 10 seconds. Hybrid ratio locked in config.

---

### Phase 2 — Sufficiency reviewer + memo synthesizer + LangGraph wiring

**Goal:** Turn retrieved context into a schema-valid memo with a capped self-reflective loop.

**Effort:** 18–26 H

**Entry:** Phase 1 exit.

**Tasks:**
- [ ] 2.1 `app/schemas/memo_schema.py` — Pydantic `MemoRequest { ticker_or_name, question?, event_trigger? }` + `MemoDetail { thesis, financial_summary, risk_factors[], catalysts[], valuation_sanity_check, bear_case, citations[], data_as_of, confidence_self_report, loop_iterations, cost_usd }`. `docs/memo-schema.md` documents it. → **Verify:** round-trips JSON.
- [ ] 2.2 `synthesizer_service.py` — `LLMService.generate_structured(request, response_model=MemoDetail)` with enforced schema (Pydantic response_model). Prompt lives in `app/prompts/memo_synthesis_prompt.py`. Cites by chunk ID. → **Verify:** 10 runs on sample context → all schema-valid, ≥5 citations each.
- [ ] 2.3 `sufficiency_reviewer.py` — cheaper LLM (Groq llama-3.1-8b-instant or Gemini Flash) scores coverage on {financials, recent_news, management_commentary, risk_factors, peer_context} each 0–1 + generates `follow_up_queries[]`. Prompt in `app/prompts/sufficiency_rubric_prompt.py`. → **Verify:** context deliberately stripped of news flags `recent_news` missing.
- [ ] 2.4 `app/services/memo/graph.py` — LangGraph `StateGraph`: entry (resolve ticker) → retrieval → sufficiency_reviewer → CONDITIONAL (if `sufficiency_score ≥ threshold` OR `loop_iteration ≥ 3`: synthesizer; else: retrieval with `follow_up_queries`). Synthesizer → confidence_service → end. → **Verify:** deliberately broken retrieval hits cap at exactly 3 iterations; state records `loop_iterations: 3`, `escalation_required: true`.
- [ ] 2.5 `confidence_service.py` — post-synthesis: (a) citation density (citations per claim), (b) contradiction score (each claim checked against its cited chunk via LLM), (c) schema completeness. Sets `confidence_self_report` + `escalation_required` on threshold. → **Verify:** a memo with fabricated numbers gets flagged.
- [ ] 2.6 `memo_controller.py` + `memo_router.py` — `POST /api/v1/memos` triggers the LangGraph run; `GET /api/v1/memos/{id}` returns `MemoDetail`. Every agent step calls `audit_persistence.append(run_id, agent_name, action, input, output)`. → **Verify:** one memo generation produces ≥ 8 `audit_logs` rows with one `run_id`.
- [ ] 2.7 `scripts/smoke_test.py` — end-to-end on NVDA (US), RELIANCE.NS (India), ULVR.L (UK). → **Verify:** 3 schema-valid memos, zero exceptions, loop terminates in each case.

**Exit:** End-to-end memo generation for ≥3 tickers across 3 markets. All runs Langfuse-traced; all steps audit-logged; schema-valid JSON out.

---

### Phase 3 — Eval harness + observability maturation

**Goal:** Measure honestly. Decide whether Phase 4 runs.

**Effort:** 24–32 H (no under-scoping)

**Entry:** Phase 2 exit.

**Tasks:**
- [ ] 3.1 Langfuse SDK already wired in Phase 0; now add per-node tracing in LangGraph nodes (one span per node) + token/cost metadata. → **Verify:** a single memo trace shows every node with latency + token count.
- [ ] 3.2 `data/raw/golden_set/v1.json` — 30–50 curated `{ticker, question, event_trigger, required_facts[], required_citations[]}` entries. Mix: 15 general thesis (5 per market), 10 post-filing, 10 post-news, 10 adversarial (stale-data traps, contradictory signals). **No reference answer** (RAGAS-only eval = no gold prose). → **Verify:** JSON schema validation passes; market distribution balanced.
- [ ] 3.3 `src/eval/retrieval_metrics.py` — MRR@10, Recall@10, nDCG@10 vs. `required_citations`. → **Verify:** perfect retrieval = 1.0; no NaN.
- [ ] 3.4 `src/eval/ragas_runner.py` — RAGAS metrics: `faithfulness`, `answer_relevance`, `context_precision`, `context_recall`. **LLM passed through our `LLMService` adapter.** If RAGAS's LLM interface rejects our adapter, documented fallback: let RAGAS call Groq/Gemini directly (flagged in logs). → **Verify:** runs against golden set; per-example + aggregate scores produced.
- [ ] 3.5 `src/eval/cost_tracker.py` — parse Langfuse traces via API → per-memo tokens + $; write to `eval_runs` table. → **Verify:** realistic avg cost/memo recorded.
- [ ] 3.6 `src/eval/run_eval.py` — single entry: full golden set → retrieval metrics + RAGAS + cost → `eval/reports/run_<timestamp>.md`. Non-zero exit if regression > threshold vs last committed baseline. → **Verify:** markdown report generated with results table; regression gate works.
- [ ] 3.7 **Establish baseline** — commit `eval/reports/baseline.md` with Phase 2 system numbers. → **Verify:** all scoreboard cells filled.

**Exit:** Baseline recorded. Every memo traced end-to-end. `src/eval/run_eval.py` CI-friendly.

**Baseline Scoreboard (fill at Phase 3 exit):**

| Metric | Target | Baseline | Gap |
|---|---|---|---|
| MRR@10 | ≥ 0.60 | TBD | TBD |
| Recall@10 | ≥ 0.75 | TBD | TBD |
| RAGAS faithfulness | ≥ 0.90 | TBD | TBD |
| RAGAS answer-relevance | ≥ 0.80 | TBD | TBD |
| RAGAS context-precision | ≥ 0.75 | TBD | TBD |
| Cost / memo | ≤ $0.05 (Groq free) / ≤ $0.02 (Gemini Flash free) | TBD | TBD |
| P50 latency | ≤ 60s | TBD | TBD |

---

### Phase 4 — Conditional fine-tuning (LAST RESORT ONLY)

> 🛑 **GATE:** Phase 4 runs **only if RAGAS faithfulness < 0.90 on baseline** OR retrieval Recall@10 < 0.70.
> Per user decision: fine-tuning is a last-resort / advanced step. If RAG-only gets us there, **skip and write up the negative case** as a portfolio artifact.

**Decision rule (numeric, explicit):**
- **SKIP Phase 4** if: faithfulness ≥ 0.90 AND Recall@10 ≥ 0.70 AND cost/memo ≤ $0.05.
- **DO Phase 4B (embedding fine-tune)** if: Recall@10 < 0.70 (retrieval-bound).
- **DO Phase 4A (LoRA)** if: faithfulness < 0.90 AND retrieval is fine (generation-bound).
- **DO both** if both weak.

**Effort (if triggered):** 4A: 32–48 H. 4B: 20–28 H.

**Path A — LoRA on Llama-3.2-3B or Qwen2.5-3B (synthesis):**
- [ ] 4A.1 `src/training/distill_dataset.py` — 2–5k `(filing_excerpt → analyst_analysis)` pairs by prompting Gemini 2.0 Flash (free) on diverse tickers × sections. Dedupe, length filter, 90/10 train/val. → **Verify:** ≥ 2k rows; val held out.
- [ ] 4A.2 `src/training/lora_train.py` — PEFT + LoRA (rank 16, alpha 32, 3 epochs) via `unsloth` for speed on consumer GPU. → **Verify:** train loss ↓; val loss stable; adapter < 100MB.
- [ ] 4A.3 Serve adapter via a new `app/services/llm/finetuned_service.py`; add factory branch; feature-flag `LLM_PROVIDER=finetuned`. **Zero caller changes.** → **Verify:** memo generation works against local adapter.
- [ ] 4A.4 Re-run full eval head-to-head. → **Verify:** comparison report exists.
- [ ] 4A.5 **Honest call:** if fine-tuned doesn't beat baseline by ≥ 5% on faithfulness, ship baseline and commit `eval/reports/phase4a-negative-result.md`.

**Path B — Embedding fine-tune (retrieval):**
- [ ] 4B.1 Mine `{query, positive_chunk, hard_negative}` triples from golden set + filings (hard negatives = same ticker, different section). 5–10k triples.
- [ ] 4B.2 `src/training/embed_finetune.py` — `sentence-transformers` fine-tune of BGE w/ `MultipleNegativesRankingLoss`, 1–3 epochs. → **Verify:** val MRR@10 improves vs base.
- [ ] 4B.3 Add `app/services/embeddings/finetuned_service.py` + factory branch. Re-ingest corpus. **Zero caller changes.** → **Verify:** `SELECT count(*) FROM filing_chunks` unchanged; embedding checksum differs.
- [ ] 4B.4 Re-run retrieval-metrics eval. → **Verify:** head-to-head retrieval report.
- [ ] 4B.5 **Honest call** — same rule as 4A.5.

**Exit (if ran):** Head-to-head report + ship decision documented.
**Exit (if skipped):** `eval/reports/phase4-decision.md` with numeric rationale.

---

### Phase 5 — UI (Streamlit client against FastAPI)

**Goal:** Usable analyst interface. Functional first; "cool UI/UX" is a later polish pass.

**Effort:** 10–14 H (baseline); + 8–12 H if polish pass added.

**Entry:** Phase 3 exit (Phase 4 optional).

**Tasks:**
- [ ] 5.1 `frontend/app.py` — three views: **Run Memo** (ticker-or-name + optional question + event trigger → calls `POST /api/v1/memos`), **Memo Library** (`GET /api/v1/memos`), **Memo Detail** (`GET /api/v1/memos/{id}` with citations panel). → **Verify:** all three navigate cleanly.
- [ ] 5.2 Citation sidebar — click-to-jump to chunk; external link to source (EDGAR / BSE / Companies House / article URL). → **Verify:** works on a sample memo.
- [ ] 5.3 Export — Markdown download (instant); PDF via WeasyPrint (server-side endpoint `GET /api/v1/memos/{id}/pdf`).
- [ ] 5.4 "Save to watchlist" via propose-only flow (`POST /api/v1/watchlist/propose` → user confirms → `POST /api/v1/watchlist/confirm`). Audit-logged both sides. → **Verify:** cancel does NOT write; confirm writes one row + one `audit_logs` entry.
- [ ] 5.5 Langfuse trace link on Memo Detail. → **Verify:** link opens correct trace.

**Exit:** Non-technical user completes full flow (input → memo → export → save) without the CLI.

---

## 8. Dependencies Graph

```
Phase 0 (FastAPI scaffold + factories + safety layer + ticker resolver)
    │
    ▼
Phase 1 (data sources + RAG + hybrid ratio sweep)
    │
    ▼
Phase 2 (sufficiency loop + synthesizer + LangGraph)
    │
    ▼
Phase 3 (eval harness + Langfuse maturation)  ◄── HARD GATE ────┐
    │                                                            │
    ├── gate decision based on baseline ────────┐                │
    │                                            │                │
    ▼                                            ▼                │
Phase 5 (UI)                              Phase 4 (FT, cond.)    │
                                               │                  │
                                               └── re-run eval ───┘
```

**Hard blockers:**
- Phase 0.2/0.3 (config + DB singleton) blocks everything.
- Phase 0.7 (LLM factory) blocks Phase 2 synthesizer and reviewer.
- Phase 0.9 (vector store) blocks Phase 1.9 ingest.
- Phase 0.10 (ticker resolver) blocks Phase 1 data-source fetches.
- Phase 1.11 (ratio sweep) blocks Phase 2 retrieval quality.
- Phase 2.1 (memo schema) blocks Phase 2.2 synthesizer, Phase 5.1 UI.
- Phase 3.7 (baseline) blocks Phase 4 gate.

**Parallelizable:**
- Phase 1 data-source strategies (1.1–1.6) can be built in parallel — different files, typed contracts.
- Phase 3 metrics modules (3.3, 3.4, 3.5) independent.
- Phase 4 A and B if both trigger.

---

## 9. Agent Assignments

| Phase | Primary | Supporting |
|---|---|---|
| 0 | `backend-specialist` | `database-architect` (Alembic + pgvector), `security-auditor` (secrets) |
| 1 | `backend-specialist` | `database-architect` (hnsw index tuning) |
| 2 | `backend-specialist` | — |
| 3 | `test-engineer` | `backend-specialist` (Langfuse wiring), `performance-optimizer` (cost tracker review) |
| 4 | general-purpose | — (no ML-engineer specialist in hub; ML phase runs as general-purpose) |
| 5 | `frontend-specialist` | — |

---

## 10. Risk Register

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| A | **Reflection-loop divergence** — reviewer keeps asking for more, burning tokens. | High | High | Hard cap 3. `loop_iteration` tracked. On cap: synthesize anyway, `escalation_required=true`, memo explicitly states "coverage incomplete on: [X]". Langfuse alert if cap-hit rate > 10%. |
| B | **Chunking destroys retrieval** — generic splitters break tables and cross sections. | High | High | Section-aware splitter (1.8). MRR@10 tracked; roll back any chunker change that drops it below 0.5. |
| C | **News licensing / rate limits** — NewsAPI free 100/day; Tavily/Brave tier limits; RSS availability varies per market. | Medium | Medium | Tiered approach; cite URLs only, no full-text redistribution; `LICENSE-NOTES.md` for non-commercial usage. RSS from multiple outlets to dedupe gaps. India/UK have weaker free coverage than US — document this honestly. |
| D | **Fine-tuning loses to base model** (expected outcome). | High | Medium | Phase 4 numerically gated. Honest-call step (4A.5 / 4B.5) ships baseline + negative-result write-up. Don't motivate-reason. |
| E | **Scope creep into signals / advice / multi-asset.** | Medium | High | §2 non-goals enforced at code-review. `MemoDetail` schema has no `recommendation` field — structural enforcement. |
| F | **Token/$ blowup on long filings.** | High | Medium | RAG is the point — synthesizer sees retrieved chunks only (~20k tokens max), never raw filing. Cost tracker alerts if cost/memo > $0.10. |
| G | **Langfuse Cloud free tier limits** (event volume cap). | Low | Low | Monitor usage; SDK batches; escape hatch to self-host Docker if limits hit. OTel-compatible. |
| H | **pgvector slow at scale** (10k+ chunks × 3 markets). | Medium | Medium | `hnsw` index from day 1 (migration 002). Benchmark at 10k and 100k. |
| I | **RAGAS LLM adapter incompatibility** — can't route through our `LLMService`. | Medium | Low | Fallback: let RAGAS call Groq/Gemini directly (user-confirmed). Log the fallback; revisit if it causes trace-gaps. |
| J | **Multi-market data quality asymmetry** — Indian/UK filings coverage thinner than US. | High | Medium | Honest UX: memo clearly states "limited coverage for market X". Don't silently paper over gaps. Market-specific source weights possible if needed. |
| K | **Selenium creep** — pressure to scrape "one more site" that becomes ten. | Medium | Medium | §3 policy: Selenium = one specific site only, justified in commit message. CI check fails if multiple `*_selenium.py` files appear. |

---

## 11. Verification Checklist (Definition of Done)

### Phase 0
- [ ] `uvicorn app.main:app` boots; `GET /api/v1/health` returns 200
- [ ] `alembic upgrade head` succeeds; `\d filing_chunks` shows `embedding vector(1024)` + hnsw index
- [ ] `pytest` green; `ruff check .` + `ruff format --check .` clean
- [ ] Single LLM test call traces into Langfuse Cloud dashboard
- [ ] Ticker resolver handles NVDA / RELIANCE.NS / ULVR.L / "Tata Motors"
- [ ] `grep -rn "invoice\|vendor" app/ src/ tests/` returns nothing
- [ ] `grep -rn "password=.postgres." app/ src/` returns nothing (all config via Pydantic Settings)

### Phase 1
- [ ] `scripts/ingest_watchlist.py` completes; per-market chunk counts ≥ 500
- [ ] `configs/hybrid_search.yaml` has empirically-chosen ratio committed
- [ ] `POST /api/v1/retrieval/preview` returns ≥ 15 chunks for a ticker in each market
- [ ] All 6 active data sources return typed `DataSourceResult`s

### Phase 2
- [ ] `scripts/smoke_test.py` produces 3 schema-valid memos (NVDA / RELIANCE.NS / ULVR.L)
- [ ] Deliberately-broken retrieval → loop hits cap at exactly 3, `escalation_required=true`
- [ ] `audit_logs` rows ≥ 8 per memo run_id

### Phase 3
- [ ] `python src/eval/run_eval.py` produces `eval/reports/baseline.md`
- [ ] Langfuse dashboard shows full per-node trace for a memo
- [ ] Baseline scoreboard cells filled
- [ ] RAGAS either routes through `LLMService` OR fallback documented in logs with reason

### Phase 4 (if triggered)
- [ ] `eval/reports/phase4-decision.md` cites Phase 3 numbers, states SKIP or path(s) run
- [ ] If shipped: wins target metric by ≥ 5% relative; cost/latency regression < 20%
- [ ] If not shipped: negative-result write-up committed

### Phase 5
- [ ] Full flow works in browser without CLI
- [ ] PDF renders on 2 sample memos without broken citations
- [ ] "Save to watchlist" requires explicit confirm; cancel doesn't write

### Global
- [ ] `ruff check .` + `ruff format --check .` clean
- [ ] `pytest` — all tests pass
- [ ] No hardcoded API keys or DB creds (grep checks)
- [ ] `documentation.md` updated at the end of each phase

---

## 12. Open Questions (parked, non-blocking)

1. Watchlist auto-refresh (nightly re-run of saved memos)? — deferred until post-Phase 5.
2. Additional markets (Germany DAX, Japan TSE)? — architecture supports; defer until US/India/UK are solid.
3. Public API with auth? — current scope is personal / portfolio use; defer auth layer until demoing externally.

---

## 13. File Output

**`docs/PLAN-equity-research-agent.md`** (this file, revised for FastAPI-layered + Factory+Strategy + multi-market + Groq/Gemini + Langfuse Cloud + RAGAS-only).

Companion: `documentation.md` (root) — living status + file-by-file map, updated at end of each phase.
