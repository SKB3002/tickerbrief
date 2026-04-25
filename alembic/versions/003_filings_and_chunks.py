"""Create filings and filing_chunks tables (RAG corpus).

Depends on:
  - 001_initial_schema  : tickers table must exist (FK target)
  - 002_enable_pgvector : `vector` type must be registered before the
                          `embedding vector(1024)` column and HNSW index
                          can be created. Run this migration only after
                          002 has been applied.

Schema decisions:
  - content_hash (SHA-256) enables idempotent upserts — re-ingesting the
    same raw text is a no-op because of the UNIQUE(ticker_id, source,
    content_hash) constraint on filings.
  - embedding dimension is 1024 (BGE-large-en-v1.5 output).
  - HNSW parameters m=16, ef_construction=64 are conservative defaults
    that balance build time against recall. Tune ef_construction upward
    (128-256) for higher recall at the cost of longer index build time.
  - text_search_vector is a GENERATED ALWAYS STORED column — PostgreSQL
    maintains it automatically; no application code required.
  - GIN index on text_search_vector supports BM25-style lexical retrieval
    using ts_rank / ts_headline.

Revision: 003_filings_and_chunks
Down revision: 002_enable_pgvector
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text as sa_text

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "003_filings_and_chunks"
down_revision: str = "002_enable_pgvector"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # filings — one row per unique document ingested per ticker/source
    # ------------------------------------------------------------------
    op.create_table(
        "filings",
        sa.Column("filing_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "ticker_id",
            sa.BigInteger(),
            sa.ForeignKey("tickers.ticker_id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("filing_type", sa.Text(), nullable=True),
        sa.Column("accession_number", sa.Text(), nullable=True),
        sa.Column("filing_date", sa.Date(), nullable=True),
        sa.Column("content_hash", sa.Text(), nullable=True),
        sa.Column("raw_text_path", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "ticker_id", "source", "content_hash",
            name="uq_filings_ticker_source_hash",
        ),
    )
    op.create_index("idx_filings_ticker_id", "filings", ["ticker_id"])
    op.create_index("idx_filings_filing_date", "filings", ["filing_date"])

    # ------------------------------------------------------------------
    # filing_chunks — the RAG corpus; each row is one embeddable passage
    # ------------------------------------------------------------------
    op.create_table(
        "filing_chunks",
        sa.Column("chunk_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "filing_id",
            sa.BigInteger(),
            sa.ForeignKey("filings.filing_id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("section_name", sa.Text(), nullable=True),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )
    op.create_index("idx_filing_chunks_filing_id", "filing_chunks", ["filing_id"])

    # Add embedding column using raw SQL — pgvector type is not in SQLAlchemy core
    op.execute(sa_text("ALTER TABLE filing_chunks ADD COLUMN embedding vector(1024)"))

    # Generated full-text search column (STORED — persisted to disk)
    op.execute(sa_text(
        "ALTER TABLE filing_chunks "
        "ADD COLUMN text_search_vector tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', chunk_text)) STORED"
    ))

    # GIN index for lexical (BM25) retrieval
    op.execute(sa_text(
        "CREATE INDEX idx_filing_chunks_fts "
        "ON filing_chunks USING GIN(text_search_vector)"
    ))

    # HNSW approximate nearest-neighbour index for vector similarity search
    op.execute(sa_text(
        "CREATE INDEX idx_filing_chunks_embedding "
        "ON filing_chunks USING hnsw (embedding vector_cosine_ops) "
        "WITH (m = 16, ef_construction = 64)"
    ))


def downgrade() -> None:
    # Drop in reverse creation order — filing_chunks depends on filings
    op.execute(sa_text("DROP INDEX IF EXISTS idx_filing_chunks_embedding"))
    op.execute(sa_text("DROP INDEX IF EXISTS idx_filing_chunks_fts"))
    op.drop_index("idx_filing_chunks_filing_id", table_name="filing_chunks")
    op.drop_table("filing_chunks")
    op.drop_index("idx_filings_filing_date", table_name="filings")
    op.drop_index("idx_filings_ticker_id", table_name="filings")
    op.drop_table("filings")
