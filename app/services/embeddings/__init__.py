"""Embedding service layer public API.

Callers import from here. Nothing outside this package needs to import
from the concrete provider modules or the base class directly.

Exported:
  get_embedding_service  — factory function; returns a singleton EmbeddingService
  EmbeddingRequest       — input schema for all embed calls
  EmbeddingResponse      — output schema from all embed calls
"""

from app.services.embeddings.base import EmbeddingRequest, EmbeddingResponse
from app.services.embeddings.factory import get_embedding_service

__all__ = [
    "get_embedding_service",
    "EmbeddingRequest",
    "EmbeddingResponse",
]
