"""Abstract base class for URL → cleaned-text extraction.

Contract:
  extract() NEVER raises. On any failure (timeout, 4xx/5xx, JS render error,
  empty page) it returns None. Callers MUST handle None as "no usable text".

This mirrors the DataSource contract in ../data_sources/base.py — errors are
values, not exceptions, so callers can compose extractors in fallback chains
without try/except.
"""

from abc import ABC, abstractmethod
from enum import StrEnum


class ExtractorProvider(StrEnum):
    """Identifies which concrete extractor produced a given text."""

    CRAWL4AI = "crawl4ai"
    TRAFILATURA = "trafilatura"


class Extractor(ABC):
    """Strategy interface for URL → article-text extraction."""

    provider: ExtractorProvider  # class-level, declared by each concrete class

    @abstractmethod
    async def extract(self, url: str, *, timeout_s: float = 15.0) -> str | None:
        """Fetch the URL and return cleaned article text.

        Never raises. Returns None on any failure or when the page yields
        no extractable content.

        Args:
            url: The page to fetch.
            timeout_s: Hard cap on total fetch + extraction wall-clock time.

        Returns:
            Cleaned plain-text article body, or None.
        """
