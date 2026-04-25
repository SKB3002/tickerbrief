"""Data source factory — the single dispatch point for source selection.

Callers import only `get_sources_for_market` and `get_source`. They never
import concrete strategy classes directly. This is the only file that contains
`if source_type == ...` dispatch logic.

Singletons are keyed on SourceType so repeated calls for the same source reuse
the same cached instance.

Phase 0 note:
  All concrete strategies are stubs that raise NotImplementedError. The factory
  itself raises NotImplementedError when a strategy has not yet been implemented.
  Each source type will be wired in Phase 1 as its concrete class is built.

Note on config.py:
  No additional config fields are needed for source selection — market routing
  is determined by the Market enum, not a config value.
"""

import structlog

from app.services.data_sources.base import DataSource, Market, SourceType

log = structlog.stdlib.get_logger()

# Module-level registry: SourceType -> DataSource singleton
_registry: dict[SourceType, DataSource] = {}

# Market -> ordered list of source types (selenium excluded; explicit-request only)
_MARKET_SOURCES: dict[Market, list[SourceType]] = {
    Market.US: [
        SourceType.SEC_EDGAR,
        SourceType.YFINANCE,
        SourceType.RSS_NEWS,
        SourceType.WEB_SEARCH,
    ],
    Market.IN: [
        SourceType.BSE_NSE,
        SourceType.YFINANCE,
        SourceType.RSS_NEWS,
        SourceType.WEB_SEARCH,
    ],
    Market.UK: [
        SourceType.COMPANIES_HOUSE,
        SourceType.YFINANCE,
        SourceType.RSS_NEWS,
        SourceType.WEB_SEARCH,
    ],
}


def get_sources_for_market(market: Market) -> list[DataSource]:
    """Return an ordered list of data sources appropriate for the given market.

    Market routing:
      US  -> [sec_edgar, yfinance, rss_news, web_search]
      IN  -> [bse_nse,   yfinance, rss_news, web_search]
      UK  -> [companies_house, yfinance, rss_news, web_search]

    The selenium source is excluded from these lists and is only available
    via explicit `get_source(SourceType.SELENIUM)` calls.

    Args:
        market: The target market (US, IN, or UK).

    Returns:
        Ordered list of DataSource instances for that market.

    Example::

        from app.services.data_sources import get_sources_for_market, Market

        sources = get_sources_for_market(Market.US)
        results = await asyncio.gather(*[s.fetch(query) for s in sources])
    """
    source_types = _MARKET_SOURCES[market]
    return [get_source(st) for st in source_types]


def get_source(source_type: SourceType) -> DataSource:
    """Return a singleton DataSource for the given SourceType.

    Args:
        source_type: The specific source to retrieve.

    Returns:
        A cached DataSource instance for the given type.

    Raises:
        NotImplementedError: When the concrete strategy for source_type has not
            yet been implemented (Phase 1).

    Example::

        from app.services.data_sources import get_source, SourceType

        source = get_source(SourceType.YFINANCE)
        result = await source.fetch(query)
    """
    if source_type not in _registry:
        _registry[source_type] = _create_source(source_type)
        log.info("data_source_created", source_type=source_type.value)

    return _registry[source_type]


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------


def _create_source(source_type: SourceType) -> DataSource:
    """Instantiate the concrete strategy for the given SourceType.

    Phase 0: all branches raise NotImplementedError.
    Phase 1: each branch is replaced with the real import + instantiation.
    """
    if source_type == SourceType.SEC_EDGAR:
        from app.services.data_sources.sec_edgar_source import SecEdgarSource

        return SecEdgarSource()
    elif source_type == SourceType.BSE_NSE:
        from app.services.data_sources.bse_nse_source import BseNseSource

        return BseNseSource()
    elif source_type == SourceType.COMPANIES_HOUSE:
        from app.services.data_sources.companies_house_source import CompaniesHouseSource

        return CompaniesHouseSource()
    elif source_type == SourceType.YFINANCE:
        from app.services.data_sources.yfinance_source import YFinanceSource

        return YFinanceSource()
    elif source_type == SourceType.RSS_NEWS:
        from app.services.data_sources.rss_news_source import RssNewsSource

        return RssNewsSource()
    elif source_type == SourceType.WEB_SEARCH:
        from app.services.data_sources.web_search_source import WebSearchSource

        return WebSearchSource()
    elif source_type == SourceType.SELENIUM:
        from app.services.data_sources.selenium_source import SeleniumSource

        return SeleniumSource()
    else:
        raise NotImplementedError(
            f"{source_type!r} is not a recognised SourceType."
        )
