"""Persistence layer for memo and memo_citations tables.

Responsibilities:
  1. save_memo   — insert a memo row; idempotent on run_id (ON CONFLICT DO NOTHING).
  2. save_citations — bulk-insert citations linked to a memo_id.
  3. get_memo_by_run_id / get_memo_by_id — reconstruct a full MemoDetail from DB rows.
  4. list_memos  — paginated MemoSummary list ordered by created_at DESC.

All SQL uses named parameters (:param). Never raises; callers handle None returns.
"""

import json
from typing import Any

import structlog

from app.core.database import Database
from app.schemas.memo_schema import CitationRef, MemoDetail, MemoSummary

log = structlog.stdlib.get_logger()

_INSERT_MEMO_SQL = """
INSERT INTO memos (
    run_id, canonical_ticker, market, question, event_trigger,
    thesis, financial_summary, risk_factors, catalysts,
    valuation_sanity_check, bear_case, data_as_of,
    confidence_self_report, loop_iterations, escalation_required,
    cost_usd, created_at
)
VALUES (
    :run_id, :canonical_ticker, :market, :question, :event_trigger,
    :thesis, :financial_summary, :risk_factors::jsonb, :catalysts::jsonb,
    :valuation_sanity_check, :bear_case, :data_as_of,
    :confidence_self_report, :loop_iterations, :escalation_required,
    :cost_usd, NOW()
)
ON CONFLICT (run_id) DO NOTHING
RETURNING memo_id
"""

_INSERT_CITATION_SQL = """
INSERT INTO memo_citations (memo_id, chunk_id, citation_text, source_url, claim_text, created_at)
VALUES (:memo_id, :chunk_id, :citation_text, :source_url, :claim_text, NOW())
"""

_SELECT_MEMO_BY_RUN_SQL = """
SELECT
    m.memo_id, m.run_id, m.canonical_ticker, m.market,
    m.thesis, m.financial_summary, m.risk_factors, m.catalysts,
    m.valuation_sanity_check, m.bear_case, m.data_as_of,
    m.confidence_self_report, m.loop_iterations, m.escalation_required,
    m.cost_usd, m.created_at
FROM memos m
WHERE m.run_id = :run_id
"""

_SELECT_MEMO_BY_ID_SQL = """
SELECT
    m.memo_id, m.run_id, m.canonical_ticker, m.market,
    m.thesis, m.financial_summary, m.risk_factors, m.catalysts,
    m.valuation_sanity_check, m.bear_case, m.data_as_of,
    m.confidence_self_report, m.loop_iterations, m.escalation_required,
    m.cost_usd, m.created_at
FROM memos m
WHERE m.memo_id = :memo_id
"""

_SELECT_CITATIONS_SQL = """
SELECT chunk_id, source_url, citation_text
FROM memo_citations
WHERE memo_id = :memo_id
ORDER BY citation_id ASC
"""

_LIST_MEMOS_SQL = """
SELECT
    memo_id, run_id, canonical_ticker, market,
    thesis, confidence_self_report, loop_iterations, created_at
FROM memos
ORDER BY created_at DESC
LIMIT :limit OFFSET :offset
"""


def _build_memo_detail(row: dict[str, Any], citations: list[dict[str, Any]]) -> MemoDetail:
    citation_refs = [
        CitationRef(
            chunk_id=c.get("chunk_id"),
            source_url=c.get("source_url"),
            excerpt=c.get("citation_text") or "",
        )
        for c in citations
    ]

    risk_factors = row["risk_factors"]
    if isinstance(risk_factors, str):
        risk_factors = json.loads(risk_factors)
    risk_factors = risk_factors or []

    catalysts = row["catalysts"]
    if isinstance(catalysts, str):
        catalysts = json.loads(catalysts)
    catalysts = catalysts or []

    data_as_of = row["data_as_of"]
    if data_as_of is not None and not isinstance(data_as_of, str):
        data_as_of = str(data_as_of)
    data_as_of = data_as_of or ""

    return MemoDetail(
        run_id=row["run_id"],
        canonical_ticker=row["canonical_ticker"],
        market=row["market"],
        thesis=row["thesis"] or "",
        financial_summary=row["financial_summary"] or "",
        risk_factors=risk_factors,
        catalysts=catalysts,
        valuation_sanity_check=row["valuation_sanity_check"] or "",
        bear_case=row["bear_case"] or "",
        citations=citation_refs,
        data_as_of=data_as_of,
        confidence_self_report=float(row["confidence_self_report"] or 0.0),
        loop_iterations=int(row["loop_iterations"] or 0),
        cost_usd=float(row["cost_usd"]) if row["cost_usd"] is not None else None,
        escalation_required=bool(row["escalation_required"]),
    )


class MemoPersistence:
    """SQL operations for the memos and memo_citations tables."""

    async def save_memo(self, memo: MemoDetail) -> int:
        """Insert a memo row and return its memo_id.

        Idempotent on run_id (ON CONFLICT DO NOTHING). Returns 0 if the row
        already exists (conflict path) — callers should treat 0 as already saved.
        """
        db = Database.get_instance()
        try:
            memo_id = await db.write_returning_id(
                _INSERT_MEMO_SQL,
                {
                    "run_id": memo.run_id,
                    "canonical_ticker": memo.canonical_ticker,
                    "market": memo.market,
                    "question": None,
                    "event_trigger": None,
                    "thesis": memo.thesis,
                    "financial_summary": memo.financial_summary,
                    "risk_factors": json.dumps(memo.risk_factors),
                    "catalysts": json.dumps(memo.catalysts),
                    "valuation_sanity_check": memo.valuation_sanity_check,
                    "bear_case": memo.bear_case,
                    "data_as_of": memo.data_as_of or None,
                    "confidence_self_report": memo.confidence_self_report,
                    "loop_iterations": memo.loop_iterations,
                    "escalation_required": memo.escalation_required,
                    "cost_usd": memo.cost_usd,
                },
            )
            log.info("memo_saved", run_id=memo.run_id, memo_id=memo_id)
            return memo_id
        except RuntimeError:
            # RETURNING returned no row — conflict path (run_id already exists)
            log.info("memo_already_exists", run_id=memo.run_id)
            existing = await self.get_memo_by_run_id(memo.run_id)
            if existing is None:
                return 0
            # Retrieve memo_id from DB for the existing row
            db2 = Database.get_instance()
            row = await db2.query_one(
                "SELECT memo_id FROM memos WHERE run_id = :run_id",
                {"run_id": memo.run_id},
            )
            return int(row["memo_id"]) if row else 0

    async def save_citations(self, memo_id: int, citations: list[CitationRef]) -> None:
        """Bulk-insert citations linked to a memo_id."""
        if not citations:
            return

        db = Database.get_instance()
        params = [
            {
                "memo_id": memo_id,
                "chunk_id": c.chunk_id,
                "citation_text": c.excerpt or None,
                "source_url": c.source_url,
                "claim_text": None,
            }
            for c in citations
        ]
        try:
            await db.write_many(_INSERT_CITATION_SQL, params)
            log.info("citations_saved", memo_id=memo_id, count=len(citations))
        except Exception:
            log.exception("citations_save_failed", memo_id=memo_id)

    async def get_memo_by_run_id(self, run_id: str) -> MemoDetail | None:
        """Fetch a full MemoDetail by run_id. Returns None if not found."""
        db = Database.get_instance()
        try:
            row = await db.query_one(_SELECT_MEMO_BY_RUN_SQL, {"run_id": run_id})
            if row is None:
                return None
            citations = await db.query(_SELECT_CITATIONS_SQL, {"memo_id": row["memo_id"]})
            return _build_memo_detail(row, citations)
        except Exception:
            log.exception("get_memo_by_run_id_failed", run_id=run_id)
            return None

    async def get_memo_by_id(self, memo_id: int) -> MemoDetail | None:
        """Fetch a full MemoDetail by memo_id. Returns None if not found."""
        db = Database.get_instance()
        try:
            row = await db.query_one(_SELECT_MEMO_BY_ID_SQL, {"memo_id": memo_id})
            if row is None:
                return None
            citations = await db.query(_SELECT_CITATIONS_SQL, {"memo_id": memo_id})
            return _build_memo_detail(row, citations)
        except Exception:
            log.exception("get_memo_by_id_failed", memo_id=memo_id)
            return None

    async def list_memos(self, limit: int = 20, offset: int = 0) -> list[MemoSummary]:
        """Return a paginated list of MemoSummary ordered by created_at DESC."""
        db = Database.get_instance()
        try:
            rows = await db.query(_LIST_MEMOS_SQL, {"limit": limit, "offset": offset})
            summaries = []
            for row in rows:
                created_at = row["created_at"]
                if created_at is not None and not isinstance(created_at, str):
                    created_at = str(created_at)
                summaries.append(
                    MemoSummary(
                        memo_id=int(row["memo_id"]),
                        run_id=row["run_id"],
                        canonical_ticker=row["canonical_ticker"],
                        market=row["market"],
                        thesis=(row["thesis"] or "")[:300],
                        confidence_self_report=float(row["confidence_self_report"] or 0.0),
                        loop_iterations=int(row["loop_iterations"] or 0),
                        created_at=created_at or "",
                    )
                )
            return summaries
        except Exception:
            log.exception("list_memos_failed")
            return []
