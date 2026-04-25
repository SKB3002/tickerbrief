"""Vector store factory — the single dispatch point for provider selection.

Callers import only `get_vector_store`. They never import concrete provider
classes. This is the only file that contains `if provider == "..."` dispatch
logic for the vector store capability.

Singletons are keyed on provider name so repeated calls for the same provider
reuse the same cached instance (and the same underlying DB connection pool).

Note on config.py:
  `vector_store_provider: str = "pgvector"` must be present in Settings. It
  controls which provider get_vector_store() returns when called with
  provider=None.
"""

import structlog

from app.core.config import settings
from app.services.vector_store.base import VectorStore

log = structlog.stdlib.get_logger()

# Module-level registry: provider name -> VectorStore singleton
_registry: dict[str, VectorStore] = {}


def get_vector_store(provider: str | None = None) -> VectorStore:
    """Return a singleton VectorStore for the requested provider.

    Args:
        provider: "pgvector". Defaults to settings.vector_store_provider when None.

    Returns:
        A cached VectorStore instance for the given provider.

    Raises:
        ValueError: When provider is not a recognised string.

    Example::

        from app.services.vector_store import get_vector_store, VectorSearchRequest

        store = get_vector_store()
        results = await store.similarity_search(
            VectorSearchRequest(query_embedding=vector, ticker_filter="AAPL", top_k=10)
        )
    """
    resolved_provider = provider or settings.vector_store_provider

    if resolved_provider not in ("pgvector",):
        raise ValueError(
            f"Unknown vector store provider: {resolved_provider!r}. "
            "Valid options are: 'pgvector'."
        )

    if resolved_provider not in _registry:
        _registry[resolved_provider] = _create_store(resolved_provider)
        log.info("vector_store_created", provider=resolved_provider)

    return _registry[resolved_provider]


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------


def _create_store(provider: str) -> VectorStore:
    """Instantiate the concrete strategy for the given provider."""
    if provider == "pgvector":
        from app.services.vector_store.pgvector_store import PgVectorStore

        return PgVectorStore()
    else:
        # Should never reach here — get_vector_store validates first.
        raise ValueError(f"Unknown vector store provider: {provider!r}")
