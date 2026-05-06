"""Data source factory — single dispatch point for source selection.

Callers import only `get_sources_for_market`, `get_source`, and
`get_search_source_chain`. They never import concrete strategy classes.

Phase 1+ web search:
  Default chain is [GOOGLE_CSE → DDG]. The Tavily-backed WEB_SEARCH source
  remains available but is no longer in the default market lists.
"""

import structlog

from app.services.data_sources.base import DataSource, Market, SourceType

log = structlog.stdlib.get_logger()

# Module-level registry: SourceType -> DataSource singleton
_registry: dict[SourceType, DataSource] = {}

# Market -> ordered list of source types.
#
# WEB_SEARCH (Tavily) and SELENIUM are excluded from these lists. Web search
# is provided by the GOOGLE_CSE → DDG chain via get_search_source_chain().
_MARKET_SOURCES: dict[Market, list[SourceType]] = {
    Market.US: [
        SourceType.SEC_EDGAR,
        SourceType.YFINANCE,
        SourceType.RSS_NEWS,
        SourceType.GOOGLE_CSE,
        SourceType.DDG,
    ],
    Market.IN: [
        SourceType.BSE_NSE,
        SourceType.YFINANCE,
        SourceType.RSS_NEWS,
        SourceType.GOOGLE_CSE,
        SourceType.DDG,
    ],
    Market.UK: [
        SourceType.COMPANIES_HOUSE,
        SourceType.YFINANCE,
        SourceType.RSS_NEWS,
        SourceType.GOOGLE_CSE,
        SourceType.DDG,
    ],
}

# The web-search fallback chain. Callers use this when they want exactly one
# successful web-search result rather than running both sources.
_SEARCH_CHAIN: list[SourceType] = [SourceType.GOOGLE_CSE, SourceType.DDG]


def get_sources_for_market(market: Market) -> list[DataSource]:
    """Return an ordered list of data sources appropriate for the given market.

    The list includes both GOOGLE_CSE and DDG; if you want fallback semantics
    (use DDG only when CSE fails or is quota-exhausted), use
    `get_search_source_chain()` instead.
    """
    return [get_source(st) for st in _MARKET_SOURCES[market]]


def get_search_source_chain() -> list[DataSource]:
    """Return the web-search fallback chain in order: [Google CSE, DDG].

    Intended for callers that want "first one that returns documents wins".
    See `app/services/data_sources/google_cse_search_source.py:QUOTA_EXCEEDED`
    for the sentinel error string the caller can switch on.
    """
    return [get_source(st) for st in _SEARCH_CHAIN]


def get_source(source_type: SourceType) -> DataSource:
    """Return a singleton DataSource for the given SourceType."""
    if source_type not in _registry:
        _registry[source_type] = _create_source(source_type)
        log.info("data_source_created", source_type=source_type.value)
    return _registry[source_type]


def _create_source(source_type: SourceType) -> DataSource:
    if source_type == SourceType.SEC_EDGAR:
        from app.services.data_sources.sec_edgar_source import SecEdgarSource

        return SecEdgarSource()
    if source_type == SourceType.BSE_NSE:
        from app.services.data_sources.bse_nse_source import BseNseSource

        return BseNseSource()
    if source_type == SourceType.COMPANIES_HOUSE:
        from app.services.data_sources.companies_house_source import CompaniesHouseSource

        return CompaniesHouseSource()
    if source_type == SourceType.YFINANCE:
        from app.services.data_sources.yfinance_source import YFinanceSource

        return YFinanceSource()
    if source_type == SourceType.RSS_NEWS:
        from app.services.data_sources.rss_news_source import RssNewsSource

        return RssNewsSource()
    if source_type == SourceType.GOOGLE_CSE:
        from app.services.data_sources.google_cse_search_source import (
            GoogleCseSearchSource,
        )

        return GoogleCseSearchSource()
    if source_type == SourceType.DDG:
        from app.services.data_sources.ddg_search_source import DdgSearchSource

        return DdgSearchSource()
    if source_type == SourceType.WEB_SEARCH:
        from app.services.data_sources.web_search_source import WebSearchSource

        return WebSearchSource()
    if source_type == SourceType.SELENIUM:
        from app.services.data_sources.selenium_source import SeleniumSource

        return SeleniumSource()
    if source_type == SourceType.SELENIUM_GOOGLE:
        from app.services.data_sources.selenium_google_search_source import (
            SeleniumGoogleSearchSource,
        )

        return SeleniumGoogleSearchSource()
    raise NotImplementedError(f"{source_type!r} is not a recognised SourceType.")
