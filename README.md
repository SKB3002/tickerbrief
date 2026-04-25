# Equity Research Agent

An autonomous, multi-market equity research memo generator. Input: a ticker symbol or company name. Output: a structured, citation-backed analyst memo synthesized from SEC filings, BSE/NSE reports, Companies House filings, fundamentals, and news.

**Markets:** US (SEC EDGAR) · India (BSE / NSE) · UK (Companies House)

## What it does

- Resolves ticker symbols OR company names across US / India / UK markets
- Fetches from primary sources (filings, prices, news) per-market
- Stores chunked filings in pgvector for hybrid BM25 + dense retrieval
- Self-reflective sufficiency loop ensures coverage before synthesis (capped at 3 iterations)
- Produces a structured memo: thesis / financials / risks / catalysts / valuation / bear case / citations
- Measures quality via RAGAS (faithfulness, answer-relevance, context-precision/recall)
- Traces every LLM call in Langfuse Cloud for cost + latency observability

## Quick start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Copy and fill in .env
cp .env.example .env
# Required: DB_HOST, DB_USER, DB_PASSWORD, DB_NAME, GROQ_API_KEY, GEMINI_API_KEY,
#           LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY

# 3. Run migrations
alembic upgrade head

# 4. Start the API
uvicorn app.main:app --reload
# → GET http://localhost:8000/api/v1/health  →  {"status": "ok"}
```

## Architecture

FastAPI-layered service (Router → Controller → Service → Persistence) with Factory+Strategy for all swappable behaviors (LLM provider, data source, embeddings, vector store). LLM stack: Groq (primary, free) → Gemini 2.0 Flash (fallback, free).

See `CLAUDE.md` for centralization invariants and developer commands. See `docs/PLAN-equity-research-agent.md` for the full 6-phase roadmap.

## Project status

| Phase | Description | Status |
|---|---|---|
| 0 | FastAPI scaffold + factories + safety layer | ✅ Complete |
| 1 | Per-market data sources + RAG ingestion + hybrid ratio sweep | ⬜ Next |
| 2 | Sufficiency loop + memo synthesizer + LangGraph | ⬜ |
| 3 | RAGAS eval harness + Langfuse observability | ⬜ |
| 4 | Conditional fine-tuning (LoRA + embeddings) | ⬜ Gated on Phase 3 |
| 5 | Streamlit client UI | ⬜ |

## Disclaimer

Output is research synthesis with citations, not financial advice. For personal research and portfolio use only. Data sources subject to their respective terms of service.
