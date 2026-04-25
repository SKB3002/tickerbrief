# Memo Schema Reference

This document describes the Pydantic models in `app/schemas/memo_schema.py` and how they relate to the DB schema in `alembic/versions/004_memos_and_citations.py`.

---

## Models

### MemoRequest

Input to the memo generation flow. Accepted by the API and passed through the LangGraph agent graph.

| Field | Type | Notes |
|---|---|---|
| `ticker_or_name` | `str` | Resolved to `canonical_ticker` by `TickerResolverService` |
| `question` | `str \| None` | Optional analyst question driving retrieval |
| `event_trigger` | `str \| None` | Optional event label (e.g. "earnings beat Q3") |

---

### MemoLLMOutput

Schema the LLM is asked to return from `SynthesizerService`. Never stored directly — gets merged into `MemoDetail`.

| Field | Type | Constraints |
|---|---|---|
| `thesis` | `str` | Investment thesis |
| `financial_summary` | `str` | Revenue, margins, growth |
| `risk_factors` | `list[str]` | 3–7 items |
| `catalysts` | `list[str]` | 2–5 items |
| `valuation_sanity_check` | `str` | P/E, EV/EBITDA sanity check |
| `bear_case` | `str` | What could go wrong |
| `cited_chunk_ids` | `list[int]` | `chunk_id` values from context |
| `data_as_of` | `str` | ISO date "YYYY-MM-DD" |

---

### CitationRef

One citation linking a memo claim to a source chunk or URL. Stored as rows in `memo_citations`.

| Field | Type | DB column |
|---|---|---|
| `chunk_id` | `int \| None` | `memo_citations.chunk_id` (nullable FK to `filing_chunks`) |
| `source_url` | `str \| None` | `memo_citations.source_url` |
| `source_type` | `str \| None` | Denormalised from `RetrievedChunk.source_type` |
| `section_name` | `str \| None` | Filing section label |
| `excerpt` | `str` | First 200 chars of `chunk_text`; stored in `citation_text` |

---

### MemoDetail

The fully populated domain object. Returned by `SynthesizerService.synthesize()` and serialised to the `memos` table by the persistence layer.

| Field | Type | DB column | Notes |
|---|---|---|---|
| `run_id` | `str` | `memos.run_id` (UNIQUE) | One memo per agent run |
| `canonical_ticker` | `str` | `memos.canonical_ticker` | Denormalised for fast lookup |
| `market` | `str` | `memos.market` | "US", "IN", "UK" |
| `thesis` | `str` | `memos.thesis` | |
| `financial_summary` | `str` | `memos.financial_summary` | |
| `risk_factors` | `list[str]` | `memos.risk_factors` (JSONB) | |
| `catalysts` | `list[str]` | `memos.catalysts` (JSONB) | |
| `valuation_sanity_check` | `str` | `memos.valuation_sanity_check` | |
| `bear_case` | `str` | `memos.bear_case` | |
| `citations` | `list[CitationRef]` | `memo_citations` rows | Written by persistence layer |
| `data_as_of` | `str` | `memos.data_as_of` | ISO date "YYYY-MM-DD" |
| `confidence_self_report` | `float` | `memos.confidence_self_report` | Set to 0.0 by synthesizer; filled by `confidence_service` |
| `loop_iterations` | `int` | `memos.loop_iterations` | Count of sufficiency loop passes |
| `cost_usd` | `float \| None` | `memos.cost_usd` | Accumulated LLM cost |
| `escalation_required` | `bool` | `memos.escalation_required` | Set by graph when confidence is low |

---

### MemoSummary

Lightweight view returned by `GET /api/v1/memos`. Avoids loading full JSONB fields.

| Field | Source |
|---|---|
| `memo_id` | `memos.memo_id` |
| `run_id` | `memos.run_id` |
| `canonical_ticker` | `memos.canonical_ticker` |
| `market` | `memos.market` |
| `thesis` | First 300 chars of `memos.thesis` |
| `confidence_self_report` | `memos.confidence_self_report` |
| `loop_iterations` | `memos.loop_iterations` |
| `created_at` | `memos.created_at` as ISO string |

---

## Data flow

```
MemoRequest
  └─► TickerResolverService  →  (canonical_ticker, market)
        └─► HybridRetriever  →  list[RetrievedChunk]
              └─► SufficiencyReviewer (loop)
                    └─► SynthesizerService  →  MemoLLMOutput
                          └─► MemoDetail  →  MemoPersistenceService  →  DB
```

`MemoLLMOutput` is an intermediate type that only exists inside `SynthesizerService`. All downstream consumers use `MemoDetail`.
