"""Abstract base class and shared Pydantic models for the data source service layer.

Responsibilities:
  1. Define Market and SourceType enumerations shared across all strategies.
  2. Define DataSourceQuery, SourceDocument, and DataSourceResult as the only
     types crossing layer boundaries.
  3. Define the DataSource strategy interface all concrete providers implement.

Key contract:
  fetch() NEVER raises. Any error — network, parse, rate-limit — is caught
  internally and surfaced as DataSourceResult.error. Callers do not need
  try/except around fetch().
"""

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

# ------------------------------------------------------------------
# Enumerations
# ------------------------------------------------------------------


class Market(StrEnum):
    """Geographic/regulatory market for a given ticker."""

    US = "US"
    IN = "IN"
    UK = "UK"


class SourceType(StrEnum):
    """Identifies which concrete data source produced a set of documents."""

    SEC_EDGAR = "sec_edgar"
    BSE_NSE = "bse_nse"
    COMPANIES_HOUSE = "companies_house"
    YFINANCE = "yfinance"
    RSS_NEWS = "rss_news"
    WEB_SEARCH = "web_search"  # legacy: Tavily-backed; kept for backwards compat
    GOOGLE_CSE = "google_cse"
    DDG = "ddg"
    SELENIUM = "selenium"
    SELENIUM_GOOGLE = "selenium_google"


# ------------------------------------------------------------------
# Shared Pydantic schemas
# ------------------------------------------------------------------


class DataSourceQuery(BaseModel):
    """Input to any data source fetch call."""

    canonical_ticker: str
    market: Market
    question: str | None = None
    max_items: int = 10


class SourceDocument(BaseModel):
    """A single document returned by a data source."""

    source_type: SourceType
    source_url: str | None = None
    title: str | None = None
    text: str
    filing_date: str | None = None  # ISO date string or None
    section_name: str | None = None
    metadata: dict[str, Any] = {}


class DataSourceResult(BaseModel):
    """Normalized output from any data source fetch call.

    A non-None `error` field indicates a partial or degraded result.
    Callers should inspect `error` and decide whether to fall back or continue
    with whatever documents were returned.
    """

    source_type: SourceType
    canonical_ticker: str
    documents: list[SourceDocument]
    error: str | None = None  # non-None means partial/degraded result


# ------------------------------------------------------------------
# Strategy interface
# ------------------------------------------------------------------


class DataSource(ABC):
    """Strategy interface for a single data source.

    All implementations must pass the §8 Factory+Strategy PR gate defined in
    ENGINEERING_BLUEPRINT.md.

    Concrete classes:
      - Declare a class-level `source_type: SourceType` attribute.
      - Implement `fetch()` such that it NEVER raises — all errors are captured
        in DataSourceResult.error.
      - Own their own SDK client, HTTP session, and provider-specific error
        translation.
      - No cross-imports between concrete strategies.
    """

    source_type: SourceType  # class-level attribute, declared by each concrete class

    @abstractmethod
    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        """Fetch documents for the given ticker/question.

        Never raises. On any failure the returned DataSourceResult has a
        non-None `error` string and an empty or partial `documents` list.

        Args:
            query: Specifies the ticker, market, optional question, and item limit.

        Returns:
            A DataSourceResult containing fetched documents and an optional error.
        """
