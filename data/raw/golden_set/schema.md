# Golden Set Schema — v1

`data/raw/golden_set/v1.json` is the curated offline evaluation dataset consumed by the RAGAS + retrieval metrics harness (`src/eval/run_eval.py`). The path is controlled by `configs/eval.yaml → golden_set_path`.

---

## Entry Shape

```json
{
  "id": "gs_001",
  "ticker": "NVDA",
  "market": "US",
  "question": "What are NVIDIA's main data center revenue drivers?",
  "event_trigger": null,
  "category": "general_thesis",
  "required_facts": [
    "H100 GPU adoption",
    "hyperscaler demand",
    "data center segment revenue"
  ],
  "required_citation_keywords": [
    "data center",
    "H100",
    "compute",
    "hyperscaler"
  ],
  "adversarial": false,
  "notes": "Tests whether retrieval surfaces data center section of 10-K"
}
```

---

## Field Reference

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `id` | `string` | Yes | Unique identifier in the format `gs_NNN` (zero-padded three digits). Never reuse an ID across versions. |
| `ticker` | `string` | Yes | Canonical ticker symbol as stored in the `tickers` DB table. US tickers are bare (e.g. `NVDA`). Indian tickers carry `.NS` suffix (e.g. `TCS.NS`). UK tickers carry `.L` suffix (e.g. `HSBA.L`). |
| `market` | `string` | Yes | One of `"US"`, `"IN"`, `"UK"`. Must match the `market` column in the `tickers` table. |
| `question` | `string` | Yes | The analyst question passed verbatim to `MemoRequest.question`. Should be a single, unambiguous research question. |
| `event_trigger` | `string \| null` | Yes | Optional filing event or news event that scopes the question (e.g. `"10-K filing"`, `"Q3 2024 earnings"`). Maps to `MemoRequest.event_trigger`. Null for general thesis questions. |
| `category` | `string` | Yes | One of `"general_thesis"`, `"post_filing"`, `"post_news"`, `"adversarial"`. Used to slice eval metrics by category. |
| `required_facts` | `string[]` | Yes | 2–4 short phrases (not verbatim quotes) that a correct memo **should** mention. Used as the RAGAS `reference` context for `answer_relevance` scoring. Empty array `[]` for adversarial entries where no answer is expected. |
| `required_citation_keywords` | `string[]` | Yes | 3–6 lowercase keywords that **should appear in retrieved chunks** if the retrieval system is working correctly. Used to compute chunk-level Recall@K and MRR@K. Keywords must be terms genuinely present in the corresponding SEC 10-K, BSE annual report, or Companies House filing — do not invent terms. |
| `adversarial` | `boolean` | Yes | `true` if this entry is designed to surface a hallucination or insufficient-data edge case. Adversarial entries have `required_facts: []` and the eval harness checks that `MemoDetail.confidence_self_report` is below the escalation threshold rather than checking answer content. |
| `notes` | `string` | Yes | One-sentence description of what capability this entry exercises. Used in eval reports for human-readable diagnostics. |

---

## Category Semantics

| Category | Intent | Eval check |
|----------|--------|------------|
| `general_thesis` | Broad financial overview question answerable from any recent filing | RAGAS answer_relevance + retrieval recall |
| `post_filing` | Question scoped to a specific filing release; tests freshness of ingested chunks | RAGAS faithfulness + retrieval MRR |
| `post_news` | Question triggered by a real-world news event; tests cross-referencing of news and filings | RAGAS context_precision + retrieval precision |
| `adversarial` | Edge case designed to expose hallucination or resolution failure | Confidence threshold check + escalation flag |

---

## Distribution (v1)

| Market | Count | Categories |
|--------|-------|------------|
| US (`NVDA`, `AAPL`, `MSFT`, `AMZN`, `TSLA`, `GOOGL`, `META`) | 15 | 7 × general_thesis, 4 × post_filing, 4 × post_news |
| IN (`RELIANCE.NS`, `TCS.NS`, `INFY.NS`, `HDFCBANK.NS`, `WIPRO.NS`) | 13 | 5 × general_thesis, 4 × post_filing, 4 × post_news |
| UK (`ULVR.L`, `HSBA.L`, `BP.L`, `GSK.L`) | 7 | 4 × general_thesis, 2 × post_filing, 1 × post_news |
| Adversarial (mixed markets) | 5 | 2 × very-recent-events, 2 × obscure-metrics, 1 × ambiguous-name |
| **Total** | **40** | |

---

## Versioning

- The filename encodes the version: `v1.json`, `v2.json`, etc.
- `configs/eval.yaml → golden_set_path` controls which version the harness loads. Update that value when promoting a new version.
- Never edit a released version in place. Create a new version file and update the config.
- IDs are stable within a version. If an entry is removed in a later version, retire its ID permanently (do not reuse).

---

## Relationship to MemoDetail Schema

The eval harness maps golden set fields to `app/schemas/memo_schema.py` as follows:

| Golden set field | MemoDetail field evaluated |
|-----------------|---------------------------|
| `required_facts` | `thesis`, `financial_summary`, `catalysts`, `risk_factors` |
| `required_citation_keywords` | `citations[*].section_name`, `citations[*].excerpt` |
| `adversarial: true` | `confidence_self_report`, `escalation_required` |
| `event_trigger` | Passed as `MemoRequest.event_trigger` during eval run |
