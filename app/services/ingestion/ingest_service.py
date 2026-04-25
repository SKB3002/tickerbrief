"""Ingest service — full pipeline from SourceDocument to stored embeddings.

Pipeline:
  1. Resolve (or create) ticker_id in the tickers table.
  2. Create a filings row per unique (ticker_id, source, content_hash) —
     idempotent via ON CONFLICT DO NOTHING.
  3. Chunk documents via ChunkingService.
  4. Insert filing_chunks rows.
  5. Embed in batches of 32 via EmbeddingService.
  6. Upsert embeddings via VectorStore.

The content_hash on the filings row is a SHA-256 of the combined chunk texts
for that filing group, providing document-level deduplication.  Filing rows
that already exist (ON CONFLICT DO NOTHING) are skipped along with all their
chunks — avoiding re-embedding identical content.

Error handling:
  - Embedding/upsert failures for a batch are logged and appended to
    IngestResult.errors; processing continues with the remaining batches.
  - A ticker insert collision (two concurrent ingest calls for the same ticker)
    is handled by re-querying after the DO NOTHING.
"""

import hashlib
from dataclasses import dataclass, field

import structlog

from app.core.database import Database
from app.services.data_sources.base import SourceDocument
from app.services.embeddings.base import EmbeddingRequest
from app.services.embeddings.factory import get_embedding_service
from app.services.ingestion.chunking_service import ChunkingService, ChunkResult
from app.services.vector_store.factory import get_vector_store

log = structlog.stdlib.get_logger()

_EMBED_BATCH_SIZE = 32

# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

_SELECT_TICKER_SQL = """
SELECT ticker_id FROM tickers
WHERE canonical_ticker = :canonical_ticker AND market = :market
LIMIT 1
"""

_INSERT_TICKER_SQL = """
INSERT INTO tickers (canonical_ticker, market, company_name, created_at)
VALUES (:canonical_ticker, :market, :company_name, NOW())
ON CONFLICT (canonical_ticker, market) DO NOTHING
RETURNING ticker_id
"""

_INSERT_FILING_SQL = """
INSERT INTO filings (ticker_id, source, filing_date, content_hash, created_at)
VALUES (:ticker_id, :source, :filing_date, :content_hash, NOW())
ON CONFLICT (ticker_id, source, content_hash) DO NOTHING
RETURNING filing_id
"""

_SELECT_FILING_SQL = """
SELECT filing_id FROM filings
WHERE ticker_id = :ticker_id AND source = :source AND content_hash = :content_hash
LIMIT 1
"""

_INSERT_CHUNK_SQL = """
INSERT INTO filing_chunks (filing_id, chunk_text, chunk_index, section_name, created_at)
VALUES (:filing_id, :chunk_text, :chunk_index, :section_name, NOW())
RETURNING chunk_id
"""


# ---------------------------------------------------------------------------
# Result model
# ---------------------------------------------------------------------------


@dataclass
class IngestResult:
    """Summary of one ingest call."""

    chunks_inserted: int = 0
    chunks_skipped: int = 0
    filings_created: int = 0
    errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class IngestService:
    """Orchestrates the full RAG ingestion pipeline for a ticker."""

    def __init__(self) -> None:
        self._db = Database.get_instance()
        self._chunker = ChunkingService()

    async def ingest(
        self,
        canonical_ticker: str,
        market: str,
        documents: list[SourceDocument],
    ) -> IngestResult:
        """Run the full ingest pipeline.

        Args:
            canonical_ticker: Canonical ticker symbol, e.g. "AAPL".
            market:           Market code — "US", "IN", or "UK".
            documents:        Raw documents from one or more data sources.

        Returns:
            IngestResult summarising inserted/skipped counts and any errors.
        """
        result = IngestResult()

        if not documents:
            return result

        ticker_id = await self._resolve_ticker_id(canonical_ticker, market, documents)

        # Group documents by (source_type, filing_date) to create one filing row
        # per logical document group, then chunk and embed each group.
        groups = self._group_documents(documents)

        for (source_type, filing_date), group_docs in groups.items():
            chunks = self._chunker.chunk_documents(group_docs)
            if not chunks:
                continue

            filing_id, created = await self._resolve_filing_id(
                ticker_id=ticker_id,
                source=source_type,
                filing_date=filing_date,
                chunks=chunks,
            )

            if not created:
                # Filing already exists — all its chunks are already stored.
                result.chunks_skipped += len(chunks)
                continue

            result.filings_created += 1
            inserted, errors = await self._insert_and_embed_chunks(filing_id, chunks)
            result.chunks_inserted += inserted
            result.errors.extend(errors)

        log.info(
            "ingest_complete",
            canonical_ticker=canonical_ticker,
            chunks_inserted=result.chunks_inserted,
            chunks_skipped=result.chunks_skipped,
            filings_created=result.filings_created,
            error_count=len(result.errors),
        )
        return result

    # ------------------------------------------------------------------
    # Step 1 — ticker resolution
    # ------------------------------------------------------------------

    async def _resolve_ticker_id(
        self,
        canonical_ticker: str,
        market: str,
        documents: list[SourceDocument],
    ) -> int:
        """Return the ticker_id, creating the row if absent."""
        row = await self._db.query_one(
            _SELECT_TICKER_SQL,
            {"canonical_ticker": canonical_ticker, "market": market},
        )
        if row:
            return int(row["ticker_id"])

        company_name: str | None = None
        for doc in documents:
            if doc.title:
                company_name = doc.title
                break

        try:
            return await self._db.write_returning_id(
                _INSERT_TICKER_SQL,
                {
                    "canonical_ticker": canonical_ticker,
                    "market": market,
                    "company_name": company_name,
                },
            )
        except RuntimeError:
            # ON CONFLICT DO NOTHING fired — concurrent insert won the race.
            row = await self._db.query_one(
                _SELECT_TICKER_SQL,
                {"canonical_ticker": canonical_ticker, "market": market},
            )
            if row is None:
                raise RuntimeError(
                    f"ticker not found after insert race for {canonical_ticker}/{market}"
                ) from None
            return int(row["ticker_id"])

    # ------------------------------------------------------------------
    # Step 2 — filing resolution
    # ------------------------------------------------------------------

    @staticmethod
    def _group_documents(
        documents: list[SourceDocument],
    ) -> dict[tuple[str, str | None], list[SourceDocument]]:
        """Group documents by (source_type.value, filing_date)."""
        groups: dict[tuple[str, str | None], list[SourceDocument]] = {}
        for doc in documents:
            key = (doc.source_type.value, doc.filing_date)
            groups.setdefault(key, []).append(doc)
        return groups

    @staticmethod
    def _compute_filing_hash(chunks: list[ChunkResult]) -> str:
        """SHA-256 of all chunk texts joined — stable content fingerprint."""
        combined = "\n".join(c.text for c in chunks)
        return hashlib.sha256(combined.encode()).hexdigest()

    async def _resolve_filing_id(
        self,
        ticker_id: int,
        source: str,
        filing_date: str | None,
        chunks: list[ChunkResult],
    ) -> tuple[int, bool]:
        """Return (filing_id, created).

        created=True means the row was newly inserted; False means it already
        existed and the ingest should skip this group entirely.
        """
        content_hash = self._compute_filing_hash(chunks)

        try:
            filing_id = await self._db.write_returning_id(
                _INSERT_FILING_SQL,
                {
                    "ticker_id": ticker_id,
                    "source": source,
                    "filing_date": filing_date,
                    "content_hash": content_hash,
                },
            )
            return filing_id, True
        except RuntimeError:
            # ON CONFLICT DO NOTHING fired — filing already exists.
            row = await self._db.query_one(
                _SELECT_FILING_SQL,
                {"ticker_id": ticker_id, "source": source, "content_hash": content_hash},
            )
            if row is None:
                raise RuntimeError(
                    f"filing not found after insert for ticker_id={ticker_id} "
                    f"source={source}"
                ) from None
            return int(row["filing_id"]), False

    # ------------------------------------------------------------------
    # Steps 4-6 — insert chunks, embed, upsert vectors
    # ------------------------------------------------------------------

    async def _insert_and_embed_chunks(
        self,
        filing_id: int,
        chunks: list[ChunkResult],
    ) -> tuple[int, list[str]]:
        """Insert chunk rows, then embed and upsert vectors in batches.

        Returns:
            (inserted_count, error_list)
        """
        inserted = 0
        errors: list[str] = []

        # Insert all chunk rows first to obtain chunk_ids.
        chunk_ids: list[int] = []
        for chunk in chunks:
            chunk_id = await self._db.write_returning_id(
                _INSERT_CHUNK_SQL,
                {
                    "filing_id": filing_id,
                    "chunk_text": chunk.text,
                    "chunk_index": chunk.chunk_index,
                    "section_name": chunk.section_name,
                },
            )
            chunk_ids.append(chunk_id)
            inserted += 1

        # Embed and upsert in batches of _EMBED_BATCH_SIZE.
        emb_service = get_embedding_service()
        vector_store = get_vector_store()

        for batch_start in range(0, len(chunks), _EMBED_BATCH_SIZE):
            batch_chunks = chunks[batch_start : batch_start + _EMBED_BATCH_SIZE]
            batch_ids = chunk_ids[batch_start : batch_start + _EMBED_BATCH_SIZE]
            texts = [c.text for c in batch_chunks]

            try:
                response = await emb_service.embed(EmbeddingRequest(texts=texts))
                embeddings = response.embeddings
            except Exception as exc:
                msg = (
                    f"embedding failed for filing_id={filing_id} "
                    f"batch_start={batch_start}: {exc}"
                )
                log.error(
                    "embedding_batch_failed",
                    filing_id=filing_id,
                    batch_start=batch_start,
                    error=str(exc),
                )
                errors.append(msg)
                continue

            for chunk_id, embedding, chunk in zip(batch_ids, embeddings, batch_chunks, strict=True):
                metadata = {
                    **chunk.metadata,
                    "section_name": chunk.section_name,
                    "filing_date": chunk.filing_date,
                    "source_url": chunk.source_url,
                    "title": chunk.title,
                }
                try:
                    await vector_store.upsert(chunk_id, embedding, metadata)
                except Exception as exc:
                    msg = f"upsert failed for chunk_id={chunk_id}: {exc}"
                    log.error("vector_upsert_failed", chunk_id=chunk_id, error=str(exc))
                    errors.append(msg)

        return inserted, errors
