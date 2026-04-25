"""Abstract base class and shared Pydantic models for the embedding service layer.

Responsibilities:
  1. Define EmbeddingRequest and EmbeddingResponse as the only types crossing
     layer boundaries.
  2. Define the EmbeddingService strategy interface all concrete providers
     implement.

All implementations must pass the §8 Factory+Strategy PR gate defined in
ENGINEERING_BLUEPRINT.md.
"""

from abc import ABC, abstractmethod

from pydantic import BaseModel


# ------------------------------------------------------------------
# Shared Pydantic schemas
# ------------------------------------------------------------------


class EmbeddingRequest(BaseModel):
    """Input to any embedding provider."""

    texts: list[str]
    normalize: bool = True


class EmbeddingResponse(BaseModel):
    """Normalized output from any embedding provider.

    Attributes:
        embeddings:    2-D list of shape [len(texts), embedding_dim].
        model:         Model identifier used to produce the embeddings.
        embedding_dim: Dimensionality of each embedding vector.
    """

    embeddings: list[list[float]]  # shape: [len(texts), embedding_dim]
    model: str
    embedding_dim: int


# ------------------------------------------------------------------
# Strategy interface
# ------------------------------------------------------------------


class EmbeddingService(ABC):
    """Abstract base for all embedding providers.

    Concrete classes:
      - Implement `embed()` as an async method (CPU-bound work runs via
        run_in_executor to avoid blocking the event loop).
      - Implement `get_dimension()` returning the fixed output dimension.
      - Load the model lazily on first `embed()` call, not in `__init__`.
      - No cross-imports between concrete strategies.
    """

    @abstractmethod
    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        """Embed a batch of texts.

        Args:
            request: Contains the list of texts to embed and a normalize flag.

        Returns:
            EmbeddingResponse with the embedding matrix, model name, and dimension.
        """

    @abstractmethod
    def get_dimension(self) -> int:
        """Return the fixed output embedding dimension for this model.

        Returns:
            Integer dimension size (e.g. 1024 for bge-large-en-v1.5).
        """
