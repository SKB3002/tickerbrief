"""Retrieval Pydantic schemas for the equity research agent.

Defines the canonical output types for the hybrid retrieval pipeline (dense
vector search + BM25 + Reciprocal Rank Fusion). Used by the retrieval service,
the sufficiency reviewer, and downstream answer synthesis nodes.
"""

from typing import Any

from pydantic import BaseModel

from app.services.data_sources.base import SourceType


class RetrievedChunk(BaseModel):
    """A single ranked chunk returned by the retrieval pipeline.

    Attributes:
        chunk_id:          Primary key of the filing_chunks row.
        filing_id:         Primary key of the parent filing.
        chunk_text:        Raw text content of the chunk.
        section_name:      Filing section (e.g. "Risk Factors", "MD&A"), if known.
        cosine_score:      Dense vector similarity score (None if not from vector search).
        bm25_score:        Sparse BM25 score (None if not from keyword search).
        rrf_score:         Final Reciprocal Rank Fusion score; used for ranking.
        source_type:       Which data source produced this chunk.
        source_url:        URL of the original document, if available.
        filing_date:       ISO date string of the filing, if available.
        canonical_ticker:  Ticker symbol the chunk belongs to.
        metadata:          Arbitrary key-value pairs from the source document.
    """

    chunk_id: int
    filing_id: int
    chunk_text: str
    section_name: str | None
    cosine_score: float | None
    bm25_score: float | None
    rrf_score: float  # final Reciprocal Rank Fusion score
    source_type: SourceType | None = None
    source_url: str | None = None
    filing_date: str | None = None
    canonical_ticker: str
    metadata: dict[str, Any] = {}


class HybridRetrievalResult(BaseModel):
    """Complete result returned by HybridRetriever.retrieve().

    Attributes:
        query:             The original question passed to the retriever.
        canonical_ticker:  Ticker filter applied, or None if no filter.
        chunks:            RRF-ranked list of retrieved chunks.
        duration_ms:       Wall-clock time for the full hybrid retrieval.
    """

    query: str
    canonical_ticker: str | None
    chunks: list[RetrievedChunk]
    duration_ms: int


class RetrievedContext(BaseModel):
    """Aggregated retrieval result passed between agent loop iterations.

    Attributes:
        canonical_ticker:    Ticker being researched.
        question:            The analyst question driving retrieval (if any).
        chunks:              Ranked list of retrieved chunks.
        loop_iteration:      Which agent loop iteration produced this context.
        sources_used:        Source types that contributed chunks.
        missing_dimensions:  Dimensions flagged as insufficient by the sufficiency
                             reviewer; drives the next retrieval iteration.
    """

    canonical_ticker: str
    question: str | None
    chunks: list[RetrievedChunk]
    loop_iteration: int = 0
    sources_used: list[SourceType] = []
    missing_dimensions: list[str] = []  # from sufficiency reviewer


class RetrievalPreviewRequest(BaseModel):
    """Request body for POST /api/v1/retrieval/preview.

    Attributes:
        ticker:   Ticker symbol or company name (resolved by TickerResolverService).
        question: Analyst question to retrieve context for.
    """

    ticker: str
    question: str
