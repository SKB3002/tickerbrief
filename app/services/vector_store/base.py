"""Abstract base class and shared Pydantic models for the vector store service layer.

Responsibilities:
  1. Define VectorSearchRequest and VectorSearchResult as the only types
     crossing layer boundaries.
  2. Define the VectorStore strategy interface all concrete providers implement.

All implementations must pass the §8 Factory+Strategy PR gate defined in
ENGINEERING_BLUEPRINT.md.
"""

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel

from app.services.data_sources.base import SourceType


# ------------------------------------------------------------------
# Shared Pydantic schemas
# ------------------------------------------------------------------


class VectorSearchRequest(BaseModel):
    """Input to any vector store similarity search."""

    query_embedding: list[float]
    ticker_filter: str | None = None       # filter results to a specific ticker
    source_type_filter: SourceType | None = None
    top_k: int = 20


class VectorSearchResult(BaseModel):
    """A single result from a vector similarity search."""

    chunk_id: int
    filing_id: int
    chunk_text: str
    section_name: str | None
    cosine_score: float
    metadata: dict[str, Any] = {}


# ------------------------------------------------------------------
# Strategy interface
# ------------------------------------------------------------------


class VectorStore(ABC):
    """Abstract base for all vector store providers.

    All implementations must pass the §8 Factory+Strategy PR gate defined in
    ENGINEERING_BLUEPRINT.md.

    Concrete classes:
      - Implement upsert(), similarity_search(), and delete_by_filing().
      - Own their own connection client or DB session reference.
      - No cross-imports between concrete strategies.
    """

    @abstractmethod
    async def upsert(
        self,
        chunk_id: int,
        embedding: list[float],
        metadata: dict[str, Any],
    ) -> None:
        """Store or update the embedding for a filing chunk.

        Args:
            chunk_id:  Primary key of the filing_chunks row.
            embedding: Dense vector to store.
            metadata:  Arbitrary key-value pairs associated with this chunk.
        """

    @abstractmethod
    async def similarity_search(
        self,
        request: VectorSearchRequest,
    ) -> list[VectorSearchResult]:
        """Return the top-k most similar chunks to the query embedding.

        Args:
            request: Contains query embedding, optional filters, and top_k.

        Returns:
            List of VectorSearchResult sorted by cosine similarity descending.
        """

    @abstractmethod
    async def delete_by_filing(self, filing_id: int) -> int:
        """Delete all embedding rows associated with the given filing.

        Args:
            filing_id: Primary key of the filing to delete embeddings for.

        Returns:
            Number of rows deleted.
        """
