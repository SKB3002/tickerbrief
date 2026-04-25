"""Selenium data source — Phase 1 stub.

Headless browser scraping for data sources that require JavaScript rendering
(e.g. BSE/NSE investor portals, some exchange announcement pages). Only
instantiated on explicit request via get_source(SourceType.SELENIUM).

Implement in Phase 1.
"""

import structlog

from app.services.data_sources.base import DataSource, DataSourceQuery, DataSourceResult, SourceType

log = structlog.stdlib.get_logger()


class SeleniumSource(DataSource):
    """Data source backed by a headless Selenium WebDriver.

    Handles JavaScript-rendered pages that cannot be accessed via plain HTTP.
    This source is NOT included in the default market source lists — it must be
    requested explicitly via get_source(SourceType.SELENIUM).
    All errors are returned in DataSourceResult.error — fetch() never raises.

    Phase 1 implementation notes:
      - Use selenium-wire or undetected-chromedriver for stealth rendering.
      - Driver is created lazily on first fetch() call, not in __init__.
      - Each fetch() spawns a temporary browser context; do not share state.
      - Run the synchronous driver in asyncio.get_event_loop().run_in_executor()
        to avoid blocking the event loop.
      - Shutdown the driver cleanly in a try/finally block after each fetch.
    """

    source_type = SourceType.SELENIUM

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        """Scrape a JavaScript-rendered page for the given ticker.

        Returns:
            DataSourceResult with documents list and optional error string.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__}.fetch() not yet implemented (Phase 1)"
        )
