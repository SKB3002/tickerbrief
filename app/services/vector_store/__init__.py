"""Vector store service layer public API.

Callers import from here. Nothing outside this package needs to import
from the concrete provider modules or the base class directly.

Exported:
  get_vector_store      — factory function; returns a singleton VectorStore
  VectorSearchRequest   — input schema for similarity search calls
  VectorSearchResult    — output schema from similarity search calls
"""

from app.services.vector_store.base import VectorSearchRequest, VectorSearchResult
from app.services.vector_store.factory import get_vector_store

__all__ = [
    "get_vector_store",
    "VectorSearchRequest",
    "VectorSearchResult",
]
