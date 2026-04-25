"""Initial schema — audit_logs, persistent_memory, tickers.

Creates the three domain-agnostic foundation tables:

  - audit_logs     : Immutable audit trail for every agent run. Never modified
                     after insert. Indexed on run_id and created_at for fast
                     replay and time-range queries.

  - persistent_memory : Consent-gated long-term key/value memory store used by
                        agents to persist cross-run state.

  - tickers        : Master list of known equity tickers across US, IN, and UK
                     markets. All filing and memo tables foreign-key to this
                     table rather than embedding raw ticker strings.

Invoice-domain tables (vendors, invoices) are intentionally excluded — they
belong to a different service and have never been part of this Alembic history.

Revision: 001_initial_schema
Down revision: None (first migration)
"""

from alembic import op
import sqlalchemy as sa

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "001_initial_schema"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # audit_logs
    # ------------------------------------------------------------------
    op.create_table(
        "audit_logs",
        sa.Column("log_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("agent_name", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("input_data", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("output_data", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )
    op.create_index("idx_audit_logs_run_id", "audit_logs", ["run_id"])
    op.create_index("idx_audit_logs_created_at", "audit_logs", ["created_at"])

    # ------------------------------------------------------------------
    # persistent_memory
    # ------------------------------------------------------------------
    op.create_table(
        "persistent_memory",
        sa.Column("memory_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("key", sa.Text(), nullable=False, unique=True),
        sa.Column("value", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )

    # ------------------------------------------------------------------
    # tickers
    # ------------------------------------------------------------------
    op.create_table(
        "tickers",
        sa.Column("ticker_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("canonical_ticker", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("company_name", sa.Text(), nullable=True),
        sa.Column("sector", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint("market IN ('US', 'IN', 'UK')", name="ck_tickers_market"),
        sa.UniqueConstraint("canonical_ticker", "market", name="uq_tickers_canonical_market"),
    )
    op.create_index("idx_tickers_market", "tickers", ["market"])


def downgrade() -> None:
    # Drop in reverse creation order
    op.drop_index("idx_tickers_market", table_name="tickers")
    op.drop_table("tickers")
    op.drop_table("persistent_memory")
    op.drop_index("idx_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("idx_audit_logs_run_id", table_name="audit_logs")
    op.drop_table("audit_logs")
