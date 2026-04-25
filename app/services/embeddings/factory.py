"""Embedding service factory — the single dispatch point for provider selection.

Callers import only `get_embedding_service`. They never import concrete
provider classes. This is the only file that contains `if provider == "..."`
dispatch logic for the embeddings capability.

Singletons are keyed on provider name so repeated calls for the same provider
reuse the same cached model instance.

Note on config.py:
  `embedding_provider: str = "bge"` must be present in Settings. It controls
  which provider get_embedding_service() returns when called with provider=None.
"""

import structlog

from app.core.config import settings
from app.services.embeddings.base import EmbeddingService

log = structlog.stdlib.get_logger()

# Module-level registry: provider name -> EmbeddingService singleton
_registry: dict[str, EmbeddingService] = {}


def get_embedding_service(provider: str | None = None) -> EmbeddingService:
    """Return a singleton EmbeddingService for the requested provider.

    Args:
        provider: "bge" or "finetuned". Defaults to settings.embedding_provider
                  when None.

    Returns:
        A cached EmbeddingService instance for the given provider.

    Raises:
        ValueError: When provider is not a recognised string.

    Example::

        from app.services.embeddings import get_embedding_service, EmbeddingRequest

        service = get_embedding_service()
        response = await service.embed(EmbeddingRequest(texts=["AAPL revenue growth"]))
        vector = response.embeddings[0]  # list[float] of length 1024
    """
    resolved_provider = provider or settings.embedding_provider

    if resolved_provider not in ("bge", "finetuned"):
        raise ValueError(
            f"Unknown embedding provider: {resolved_provider!r}. "
            "Valid options are: 'bge', 'finetuned'."
        )

    if resolved_provider not in _registry:
        _registry[resolved_provider] = _create_service(resolved_provider)
        log.info("embedding_service_created", provider=resolved_provider)

    return _registry[resolved_provider]


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------


def _create_service(provider: str) -> EmbeddingService:
    """Instantiate the concrete strategy for the given provider."""
    if provider == "bge":
        from app.services.embeddings.bge_service import BgeEmbeddingService

        return BgeEmbeddingService()
    elif provider == "finetuned":
        from app.services.embeddings.finetuned_service import FinetunedEmbeddingService

        return FinetunedEmbeddingService()
    else:
        # Should never reach here — get_embedding_service validates first.
        raise ValueError(f"Unknown embedding provider: {provider!r}")
