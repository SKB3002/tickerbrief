"""Hybrid retrieval service combining dense (pgvector) and sparse (BM25/tsvector) search.

Fuses both result lists via Reciprocal Rank Fusion (RRF) using weights from
configs/hybrid_search.yaml. The yaml is loaded once at module import time so
it does not add per-request overhead.

SQL uses named parameters only. All DB access goes through the shared
Database singleton.
"""

import time
from pathlib import Path

import structlog
import yaml

from app.core.database import Database
from app.schemas.retrieval_schema import HybridRetrievalResult, RetrievedChunk
from app.services.embeddings.base import EmbeddingRequest
from app.services.embeddings.factory import get_embedding_service
from app.services.vector_store.base import VectorSearchRequest
from app.services.vector_store.factory import get_vector_store

log = structlog.stdlib.get_logger()

# ------------------------------------------------------------------
# Config — loaded once at module import
# ------------------------------------------------------------------

_CONFIG_PATH = Path(__file__).parent.parent.parent.parent / "configs" / "hybrid_search.yaml"

with open(_CONFIG_PATH, encoding="utf-8") as _fh:
    _cfg = yaml.safe_load(_fh)

_BM25_WEIGHT: float = float(_cfg["bm25_weight"])
_DENSE_WEIGHT: float = float(_cfg["dense_weight"])
_TOP_K_BM25: int = int(_cfg["top_k_bm25"])
_TOP_K_DENSE: int = int(_cfg["top_k_dense"])
_TOP_K_FINAL: int = int(_cfg["top_k_final"])
_RRF_K: int = int(_cfg["rrf_k"])

# ------------------------------------------------------------------
# BM25 SQL (tsvector full-text search)
# ------------------------------------------------------------------

_BM25_SQL = """
SELECT
    fc.chunk_id,
    fc.filing_id,
    fc.chunk_text,
    fc.section_name,
    t.canonical_ticker,
    f.source_type,
    ts_rank_cd(fc.ts_vector, plainto_tsquery('english', :query)) AS bm25_score
FROM filing_chunks fc
JOIN filings f ON fc.filing_id = f.filing_id
JOIN tickers t ON f.ticker_id = t.ticker_id
WHERE fc.ts_vector @@ plainto_tsquery('english', :query)
  AND (:ticker_filter IS NULL OR t.canonical_ticker = :ticker_filter)
ORDER BY bm25_score DESC
LIMIT :top_k
"""


# ------------------------------------------------------------------
# RRF fusion
# ------------------------------------------------------------------

def _rrf_score(rank: int, weight: float, k: int) -> float:
    """Compute a single RRF contribution.

    score = weight * 1 / (k + rank)

    Args:
        rank:   1-based position in a retriever's result list.
        weight: Relative importance of this retriever.
        k:      RRF smoothing constant.
    """
    return weight * (1.0 / (k + rank))


# ------------------------------------------------------------------
# HybridRetriever
# ------------------------------------------------------------------


class HybridRetriever:
    """Fuses pgvector dense search and Postgres tsvector BM25 via RRF.

    Config is read from configs/hybrid_search.yaml at module import time.
    Retriever instances are cheap to create (no connection setup in __init__).
    """

    async def retrieve(
        self,
        query: str,
        ticker_filter: str | None = None,
        top_k_override: int | None = None,
    ) -> HybridRetrievalResult:
        """Run hybrid retrieval and return RRF-fused chunks.

        Args:
            query:           The analyst question to search for.
            ticker_filter:   Optional canonical ticker to restrict results to.
            top_k_override:  Override the top_k_final from config.

        Returns:
            HybridRetrievalResult with ranked RetrievedChunk list.
        """
        top_k_final = top_k_override if top_k_override is not None else _TOP_K_FINAL
        wall_start = time.monotonic()

        dense_results, bm25_rows = await self._fetch_both(query, ticker_filter)

        # Map chunk_id -> score/metadata for each retriever
        dense_by_id: dict[int, dict] = {
            r.chunk_id: {
                "filing_id": r.filing_id,
                "chunk_text": r.chunk_text,
                "section_name": r.section_name,
                "cosine_score": r.cosine_score,
                "bm25_score": None,
                "canonical_ticker": ticker_filter or "",
                "source_type": None,
            }
            for r in dense_results
        }

        bm25_by_id: dict[int, dict] = {
            row["chunk_id"]: {
                "filing_id": row["filing_id"],
                "chunk_text": row["chunk_text"],
                "section_name": row.get("section_name"),
                "cosine_score": None,
                "bm25_score": float(row["bm25_score"]),
                "canonical_ticker": row["canonical_ticker"],
                "source_type": row.get("source_type"),
            }
            for row in bm25_rows
        }

        # Accumulate RRF scores across all seen chunk_ids
        rrf_scores: dict[int, float] = {}

        for rank, result in enumerate(dense_results, start=1):
            rrf_scores[result.chunk_id] = rrf_scores.get(result.chunk_id, 0.0) + _rrf_score(
                rank, _DENSE_WEIGHT, _RRF_K
            )

        for rank, row in enumerate(bm25_rows, start=1):
            cid = row["chunk_id"]
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + _rrf_score(
                rank, _BM25_WEIGHT, _RRF_K
            )

        # Merge metadata for chunks that appeared in both retrievers
        merged: dict[int, dict] = {}
        for cid in rrf_scores:
            base = dense_by_id.get(cid) or bm25_by_id.get(cid, {})
            entry = dict(base)
            if cid in dense_by_id and cid in bm25_by_id:
                entry["bm25_score"] = bm25_by_id[cid]["bm25_score"]
                entry["canonical_ticker"] = bm25_by_id[cid]["canonical_ticker"]
                entry["source_type"] = bm25_by_id[cid]["source_type"]
            merged[cid] = entry

        # Sort by descending RRF score and take top_k_final
        sorted_ids = sorted(rrf_scores, key=lambda cid: rrf_scores[cid], reverse=True)[:top_k_final]

        chunks = [
            RetrievedChunk(
                chunk_id=cid,
                filing_id=merged[cid]["filing_id"],
                chunk_text=merged[cid]["chunk_text"],
                section_name=merged[cid].get("section_name"),
                rrf_score=rrf_scores[cid],
                cosine_score=merged[cid].get("cosine_score"),
                bm25_score=merged[cid].get("bm25_score"),
                canonical_ticker=merged[cid].get("canonical_ticker") or ticker_filter or "",
                source_type=merged[cid].get("source_type"),
            )
            for cid in sorted_ids
        ]

        duration_ms = int((time.monotonic() - wall_start) * 1000)
        log.debug(
            "hybrid_retrieval_complete",
            query=query,
            ticker_filter=ticker_filter,
            result_count=len(chunks),
            duration_ms=duration_ms,
        )

        return HybridRetrievalResult(
            query=query,
            canonical_ticker=ticker_filter,
            chunks=chunks,
            duration_ms=duration_ms,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _fetch_both(
        self,
        query: str,
        ticker_filter: str | None,
    ) -> tuple[list, list[dict]]:
        """Run dense and BM25 retrieval concurrently.

        Returns:
            (dense_results, bm25_rows) — raw result objects from each retriever.
        """
        import asyncio

        dense_task = asyncio.create_task(self._dense_search(query, ticker_filter))
        bm25_task = asyncio.create_task(self._bm25_search(query, ticker_filter))
        dense_results, bm25_rows = await asyncio.gather(dense_task, bm25_task)
        return dense_results, bm25_rows

    async def _dense_search(self, query: str, ticker_filter: str | None) -> list:
        """Embed the query and run vector similarity search."""
        embedding_service = get_embedding_service()
        embed_response = await embedding_service.embed(EmbeddingRequest(texts=[query]))
        query_vector = embed_response.embeddings[0]

        vector_store = get_vector_store()
        return await vector_store.similarity_search(
            VectorSearchRequest(
                query_embedding=query_vector,
                ticker_filter=ticker_filter,
                top_k=_TOP_K_DENSE,
            )
        )

    async def _bm25_search(
        self, query: str, ticker_filter: str | None
    ) -> list[dict]:
        """Run Postgres tsvector full-text search and return raw row dicts."""
        db = Database.get_instance()
        return await db.query(
            _BM25_SQL,
            {
                "query": query,
                "ticker_filter": ticker_filter,
                "top_k": _TOP_K_BM25,
            },
        )
