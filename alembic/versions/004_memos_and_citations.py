"""Create memos, memo_citations, and eval_runs tables.

Schema decisions:
  - memos.run_id is UNIQUE — one memo per agent run, enforced at DB level.
  - memos.ticker_id is a soft FK to tickers; nullable so a memo can be
    created before the ticker row is seeded (rare but possible in tests).
  - memos.canonical_ticker + market are denormalised onto the memo row for
    fast lookups without a JOIN to tickers (read-heavy path).
  - memos.risk_factors and catalysts are JSONB arrays of strings — flexible
    enough for LLM output without requiring a child table.
  - memos.confidence_self_report uses Numeric(4,3) — stores values in [0, 1]
    with three decimal places (e.g. 0.823).
  - memo_citations.chunk_id is nullable — a citation may reference an external
    URL rather than a chunk stored in filing_chunks.
  - eval_runs stores evaluation metrics per golden-set run; metrics use
    Numeric(5,4) to represent values in [0, 1] with four decimal places.

Revision: 004_memos_and_citations
Down revision: 003_filings_and_chunks
"""

from alembic import op
import sqlalchemy as sa

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "004_memos_and_citations"
down_revision: str = "003_filings_and_chunks"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # memos — one research memo per agent run
    # ------------------------------------------------------------------
    op.create_table(
        "memos",
        sa.Column("memo_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.Text(), nullable=False, unique=True),
        sa.Column(
            "ticker_id",
            sa.BigInteger(),
            sa.ForeignKey("tickers.ticker_id"),
            nullable=True,
        ),
        sa.Column("canonical_ticker", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("question", sa.Text(), nullable=True),
        sa.Column("event_trigger", sa.Text(), nullable=True),
        sa.Column("thesis", sa.Text(), nullable=True),
        sa.Column("financial_summary", sa.Text(), nullable=True),
        sa.Column("risk_factors", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("catalysts", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("valuation_sanity_check", sa.Text(), nullable=True),
        sa.Column("bear_case", sa.Text(), nullable=True),
        sa.Column("data_as_of", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("confidence_self_report", sa.Numeric(4, 3), nullable=True),
        sa.Column("loop_iterations", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "escalation_required",
            sa.Boolean(),
            server_default=sa.text("FALSE"),
            nullable=False,
        ),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )
    op.create_index("idx_memos_canonical_ticker", "memos", ["canonical_ticker"])
    op.create_index("idx_memos_created_at", "memos", ["created_at"])
    op.create_index("idx_memos_run_id", "memos", ["run_id"])

    # ------------------------------------------------------------------
    # memo_citations — links a memo claim to a source chunk or URL
    # ------------------------------------------------------------------
    op.create_table(
        "memo_citations",
        sa.Column("citation_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "memo_id",
            sa.BigInteger(),
            sa.ForeignKey("memos.memo_id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "chunk_id",
            sa.BigInteger(),
            sa.ForeignKey("filing_chunks.chunk_id"),
            nullable=True,
        ),
        sa.Column("citation_text", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("claim_text", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )
    op.create_index("idx_memo_citations_memo_id", "memo_citations", ["memo_id"])

    # ------------------------------------------------------------------
    # eval_runs — records RAG/memo quality metrics per evaluation run
    # ------------------------------------------------------------------
    op.create_table(
        "eval_runs",
        sa.Column("eval_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "run_timestamp",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column("golden_set_version", sa.Text(), nullable=True),
        sa.Column("mrr_at_10", sa.Numeric(5, 4), nullable=True),
        sa.Column("recall_at_10", sa.Numeric(5, 4), nullable=True),
        sa.Column("ragas_faithfulness", sa.Numeric(5, 4), nullable=True),
        sa.Column("ragas_answer_relevance", sa.Numeric(5, 4), nullable=True),
        sa.Column("ragas_context_precision", sa.Numeric(5, 4), nullable=True),
        sa.Column("avg_cost_usd", sa.Numeric(10, 6), nullable=True),
        sa.Column("p50_latency_s", sa.Numeric(8, 3), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    # Drop in reverse creation order
    op.drop_table("eval_runs")
    op.drop_index("idx_memo_citations_memo_id", table_name="memo_citations")
    op.drop_table("memo_citations")
    op.drop_index("idx_memos_run_id", table_name="memos")
    op.drop_index("idx_memos_created_at", table_name="memos")
    op.drop_index("idx_memos_canonical_ticker", table_name="memos")
    op.drop_table("memos")
