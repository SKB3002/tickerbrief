<div align="center">

# TickerBrief

### Autonomous Equity Research Agent

**Type a ticker. Get a cite-backed analyst memo.**
*Grounded in real filings. Measured hallucination rate. Three markets. Zero fluff.*

---

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-orchestration-FF6B35?style=for-the-badge)
![Groq](https://img.shields.io/badge/Groq-LLM-F55036?style=for-the-badge)
![RAGAS](https://img.shields.io/badge/RAGAS-evals-8A2BE2?style=for-the-badge)

---

```
NVDA  →  [ SEC EDGAR · yfinance · RSS · News ]  →  [ Embed · Retrieve · Synthesize ]  →  Memo
```

*42/42 tests passing · Lint clean · US · India · UK*

</div>

---

## The problem with LLM research

Ask ChatGPT to analyze a stock. It will sound confident, cite filings that don't exist, and give you numbers it made up.

**TickerBrief doesn't do that.**

Every claim in the output traces back to a real chunk, from a real filing, at a real URL. The hallucination rate is a number you can measure — not a feeling.

---

## How it works

```
Input: "NVDA"  or  "Reliance Industries"  or  "ULVR.L"
           │
           ▼
   ┌─────────────────┐
   │  Ticker Resolver │  DB → YAML alias → yfinance
   └────────┬────────┘
            │
            ▼
   ┌──────────────────────────────────────────────────┐
   │              Data Source Fan-out                  │
   │  SEC EDGAR · BSE/NSE · Companies House · yfinance │
   │           RSS News · Google CSE · DDG             │
   └────────┬─────────────────────────────────────────┘
            │
            ▼
   ┌─────────────────┐
   │  Ingest + Embed  │  chunk → BGE-large → pgvector
   └────────┬────────┘
            │
            ▼
   ┌──────────────────────┐
   │   Hybrid Retriever    │  BM25 + dense → RRF fusion
   └────────┬─────────────┘
            │
            ▼
   ┌──────────────────────────────┐
   │     Sufficiency Loop          │  LangGraph · max 3 iterations
   │  "Is context good enough?"    │  if not → retry with smarter queries
   └────────┬─────────────────────┘
            │
            ▼
   ┌─────────────────┐
   │   Synthesizer    │  Groq (Gemini fallback) · structured JSON
   └────────┬────────┘
            │
            ▼
   ┌──────────────────────────────────────────┐
   │              MemoDetail                   │
   │  thesis · financials · risks · catalysts  │
   │  citations · confidence score · run_id    │
   └──────────────────────────────────────────┘
```

---

## What makes this different

| Feature | Most RAG apps | TickerBrief |
|---|---|---|
| Citation granularity | Document-level | Chunk-level (filing + section + URL) |
| Hallucination measurement | Vibes | RAGAS faithfulness score |
| Market coverage | US only | US + India + UK |
| Sufficiency check | None | Self-reflective loop (LangGraph) |
| Confidence signal | None | Scored (citation density + contradiction check) |
| Reproducibility | One-shot | `run_id` + Langfuse trace on every memo |
| Fine-tuning | Always | Conditional — only if faithfulness < 0.90 |

---

## Tech stack

<div align="center">

| Layer | Technology |
|---|---|
| API | FastAPI (async) |
| Database | PostgreSQL + pgvector |
| LLM Primary | Groq — llama-3.3-70b-versatile |
| LLM Fallback | Gemini 2.0 Flash |
| Embeddings | BAAI/bge-large-en-v1.5 (local, 1024-dim) |
| Orchestration | LangGraph (StateGraph) |
| Retrieval | BM25 + dense → Reciprocal Rank Fusion |
| Content extraction | crawl4ai (Playwright) → trafilatura |
| Web search | Google CSE → DuckDuckGo fallback |
| Filings — US | edgartools (SEC EDGAR) |
| Filings — India | nsepython + BSE API |
| Filings — UK | Companies House REST API |
| Observability | Langfuse Cloud |
| Eval | RAGAS + MRR@k · Recall@k · nDCG@k |
| Infra cost | $0 (100% free-tier) |

</div>

---

## Project status

<div align="center">

| Phase | Status | Shipped |
|---|---|---|
| 0 — Scaffold | ✅ Complete | FastAPI layers, Factory+Strategy, safety primitives |
| 1 — Data + RAG | ✅ Complete | 6 sources, 3 markets, hybrid retriever, `/retrieval/preview` |
| 2 — LangGraph + Synthesis | ✅ Complete | Sufficiency loop, synthesizer, confidence scorer, `/memos` |
| 3 — Eval harness | 🟡 In progress | RAGAS runner, golden set, retrieval metrics, Langfuse |
| 4 — Fine-tuning | ⬜ Conditional | LoRA + embedding — only if faithfulness < 0.90 |
| 5 — UI | ⬜ Planned | Streamlit client |

</div>

---

## Quickstart

```bash
git clone <repo> && cd Autonomous_Finance_Ops_Agent
pip install -r requirements.txt
cp .env.example .env          # add DB_*, GROQ_API_KEY, LANGFUSE_*
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --port 8080
```

**Generate a memo:**
```bash
curl -X POST http://localhost:8080/api/v1/memos \
  -H "Content-Type: application/json" \
  -d '{"ticker_or_name": "NVDA", "question": "What are the main revenue segments?"}'
```

**Preview retrieval only:**
```bash
curl -X POST http://localhost:8080/api/v1/retrieval/preview \
  -H "Content-Type: application/json" \
  -d '{"ticker_or_name": "NVDA", "question": "What are the key risk factors?"}'
```

Interactive docs → `http://localhost:8080/api/v1/docs`

---

## Adding a data source in 3 steps

```python
# 1. New strategy file
class MySource(DataSource):
    source_type = SourceType.MY_SOURCE
    async def fetch(self, query: DataSourceQuery) -> DataSourceResult: ...

# 2. One factory branch
if source_type == SourceType.MY_SOURCE:
    return MySource()

# 3. Add to market list (optional)
_MARKET_SOURCES[Market.US].append(SourceType.MY_SOURCE)
```

Zero other files change. That's the whole Factory+Strategy invariant.

---

## Environment variables

```bash
# Required
DB_HOST=          DB_PORT=5432      DB_USER=      DB_PASSWORD=      DB_NAME=
GROQ_API_KEY=     # free at console.groq.com

# Optional but recommended
GEMINI_API_KEY=           # free at aistudio.google.com
LANGFUSE_PUBLIC_KEY=      # free at cloud.langfuse.com
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=https://cloud.langfuse.com

# Optional — web search (100/day free)
GOOGLE_CSE_API_KEY=
GOOGLE_CSE_ID=
```

---

## Run the eval harness

```bash
python src/eval/run_eval.py --limit 1        # single entry smoke test
python src/eval/run_eval.py                  # full golden set
python src/eval/run_eval.py --baseline src/eval/reports/baseline.md  # regression gate
```

---

<div align="center">

**Built entirely on free-tier infra. No vendor lock-in. No hallucination theater.**

*Groq · Gemini · Supabase · Langfuse — all free tiers, all replaceable in one file each.*

</div>
