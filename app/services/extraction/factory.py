"""Extractor factory — single dispatch point for URL → text strategies.

Callers import only `get_extractor()`. Concrete strategy classes are never
imported by callers.

Selection rules:
  1. If `provider` argument is given, return that exact extractor.
  2. Otherwise read `settings.extractor_provider` (default: crawl4ai).

For composition (try crawl4ai, fall back to trafilatura), use
`get_extractor_chain()` which returns the provider list in order.
"""

import structlog

from app.core.config import settings
from app.services.extraction.base import Extractor, ExtractorProvider

log = structlog.stdlib.get_logger()

_registry: dict[ExtractorProvider, Extractor] = {}


def get_extractor(provider: ExtractorProvider | None = None) -> Extractor:
    """Return a singleton Extractor for the given provider.

    Args:
        provider: Override the env-configured provider. If None, uses
            `settings.extractor_provider`.

    Returns:
        Cached Extractor instance.
    """
    chosen = provider or ExtractorProvider(settings.extractor_provider)

    if chosen not in _registry:
        _registry[chosen] = _create(chosen)
        log.info("extractor_created", provider=chosen.value)

    return _registry[chosen]


def get_extractor_chain() -> list[Extractor]:
    """Return the configured extraction fallback chain.

    Default order: [crawl4ai, trafilatura].
    Callers iterate the chain, breaking on the first non-None result.
    """
    primary = ExtractorProvider(settings.extractor_provider)
    fallback = (
        ExtractorProvider.TRAFILATURA
        if primary == ExtractorProvider.CRAWL4AI
        else ExtractorProvider.CRAWL4AI
    )
    return [get_extractor(primary), get_extractor(fallback)]


def _create(provider: ExtractorProvider) -> Extractor:
    if provider == ExtractorProvider.CRAWL4AI:
        from app.services.extraction.crawl4ai_extractor import Crawl4AIExtractor

        return Crawl4AIExtractor()
    if provider == ExtractorProvider.TRAFILATURA:
        from app.services.extraction.trafilatura_extractor import TrafilaturaExtractor

        return TrafilaturaExtractor()
    raise ValueError(f"Unknown extractor provider: {provider!r}")
