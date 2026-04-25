"""pgvector vector store implementation using the app Database singleton.

Stores embeddings in the `filing_chunks.embedding` column (pgvector type).
Uses the `<=>` cosine distance operator for similarity search with optional
ticker and source_type filters.

All SQL uses named parameters exclusively (never string formatting) to prevent
SQL injection. Uses app.core.database.Database.get_instance() for the shared
async connection pool.
"""

import time
from typing import Any

import structlog
from sqlalchemy import text

from app.core.database import Database
from app.services.vector_store.base import VectorSearchRequest, VectorSearchResult, VectorStore

log = structlog.stdlib.get_logger()

# ------------------------------------------------------------------
# SQL statements
# ------------------------------------------------------------------

_UPSERT_SQL = """
UPDATE filing_chunks
SET embedding = CAST(:embedding AS vector)
WHERE chunk_id = :chunk_id
"""

_SEARCH_SQL = """
SELECT
    fc.chunk_id,
    fc.filing_id,
    fc.chunk_text,
    fc.section_name,
    1 - (fc.embedding <=> CAST(:query_embedding AS vector)) AS cosine_score
FROM filing_chunks fc
JOIN filings f ON fc.filing_id = f.filing_id
JOIN tickers t ON f.ticker_id = t.ticker_id
WHERE (:ticker_filter IS NULL OR t.canonical_ticker = :ticker_filter)
ORDER BY fc.embedding <=> CAST(:query_embedding AS vector)
LIMIT :top_k
"""

_DELETE_BY_FILING_SQL = """
DELETE FROM filing_chunks
WHERE filing_id = :filing_id
"""


class PgVectorStore(VectorStore):
    """Vector store backed by PostgreSQL + pgvector extension.

    Uses the shared Database singleton (app.core.database.Database.get_instance())
    so no separate connection pool is created. Embeddings are stored in the
    filing_chunks.embedding column as pgvector types.

    Cosine similarity is computed using pgvector's `<=>` operator.
    Cosine score = 1 - cosine_distance (ranges from -1 to 1; higher is better).
    """

    def __init__(self) -> None:
        self._db = Database.get_instance()

    async def upsert(
        self,
        chunk_id: int,
        embedding: list[float],
        metadata: dict[str, Any],
    ) -> None:
        """Update the embedding column for an existing filing_chunks row.

        pgvector expects the embedding as a bracketed string: "[0.1, 0.2, ...]".

        Args:
            chunk_id:  Primary key of the filing_chunks row to update.
            embedding: Dense vector to store.
            metadata:  Not persisted by this implementation (stored at ingest time).
        """
        embedding_str = "[" + ", ".join(str(v) for v in embedding) + "]"
        await self._db.write(
            _UPSERT_SQL,
            {"chunk_id": chunk_id, "embedding": embedding_str},
        )

    async def similarity_search(
        self,
        request: VectorSearchRequest,
    ) -> list[VectorSearchResult]:
        """Return the top-k most similar chunks using pgvector cosine distance.

        Filters by ticker if request.ticker_filter is set.
        source_type_filter is accepted in the request schema for future use
        but is not applied at the SQL level in this implementation — add a
        JOIN on source_type in Phase 1 when the schema includes that column.

        Args:
            request: Query embedding, optional ticker filter, and top_k.

        Returns:
            List of VectorSearchResult sorted by cosine_score descending.
        """
        start = time.monotonic()

        query_embedding_str = (
            "[" + ", ".join(str(v) for v in request.query_embedding) + "]"
        )

        rows = await self._db.query(
            _SEARCH_SQL,
            {
                "query_embedding": query_embedding_str,
                "ticker_filter": request.ticker_filter,
                "top_k": request.top_k,
            },
        )

        results = [
            VectorSearchResult(
                chunk_id=row["chunk_id"],
                filing_id=row["filing_id"],
                chunk_text=row["chunk_text"],
                section_name=row.get("section_name"),
                cosine_score=float(row["cosine_score"]),
            )
            for row in rows
        ]

        duration_ms = int((time.monotonic() - start) * 1000)
        log.debug(
            "vector_search_complete",
            top_k=request.top_k,
            duration_ms=duration_ms,
            result_count=len(results),
            ticker_filter=request.ticker_filter,
        )

        return results

    async def delete_by_filing(self, filing_id: int) -> int:
        """Delete all embedding rows for the given filing.

        Args:
            filing_id: Primary key of the filing whose chunks to delete.

        Returns:
            Number of rows deleted.
        """
        count = await self._db.write(
            _DELETE_BY_FILING_SQL,
            {"filing_id": filing_id},
        )
        log.debug("vector_chunks_deleted", filing_id=filing_id, count=count)
        return count
