"""Enable the pgvector extension.

Creates the PostgreSQL `vector` extension which is required by migration
003_filings_and_chunks.py before it can define the `embedding vector(1024)`
column and the HNSW index on `filing_chunks`.

This migration MUST run before 003_filings_and_chunks to avoid:
    ERROR: type "vector" does not exist

Superuser privileges are required to CREATE EXTENSION. On managed platforms
(Neon, Supabase, RDS) enable the extension through the console or run this
migration with a superuser account.

Revision: 002_enable_pgvector
Down revision: 001_initial_schema
"""

from alembic import op
from sqlalchemy import text as sa_text

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "002_enable_pgvector"
down_revision: str = "001_initial_schema"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(sa_text("CREATE EXTENSION IF NOT EXISTS vector"))


def downgrade() -> None:
    # WARNING: dropping the extension while filing_chunks.embedding exists will
    # fail with a dependency error. Run migration 003 downgrade first.
    op.execute(sa_text("DROP EXTENSION IF EXISTS vector"))
