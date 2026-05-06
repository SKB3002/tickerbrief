"""Extraction service — given a URL, return cleaned article text.

Public API: `get_extractor()` from `factory.py`.
Concrete classes are private to the package; callers use only the factory.
"""

from app.services.extraction.base import Extractor, ExtractorProvider
from app.services.extraction.factory import get_extractor

__all__ = ["Extractor", "ExtractorProvider", "get_extractor"]
