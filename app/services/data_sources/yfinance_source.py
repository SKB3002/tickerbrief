"""yfinance data source — Phase 1 stub.

Fetches price history, fundamental ratios, earnings, dividends, and basic
company info for any ticker supported by Yahoo Finance via the yfinance library.

Implement in Phase 1.
"""

import structlog

from app.services.data_sources.base import DataSource, DataSourceQuery, DataSourceResult, SourceType

log = structlog.stdlib.get_logger()


class YFinanceSource(DataSource):
    """Data source backed by the yfinance Python library (Yahoo Finance).

    Covers price history, financials (income statement, balance sheet, cash flow),
    earnings calendar, dividends, and basic info for all markets (US, IN, UK).
    All errors are returned in DataSourceResult.error — fetch() never raises.

    Phase 1 implementation notes:
      - Use yfinance.Ticker(canonical_ticker) for data access.
      - yfinance calls are synchronous — run in asyncio.get_event_loop().run_in_executor().
      - No API key required; Yahoo Finance enforces implicit rate limits.
      - Serialize numeric DataFrames to text summaries for embedding.
    """

    source_type = SourceType.YFINANCE

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        """Fetch Yahoo Finance data for the given ticker.

        Returns:
            DataSourceResult with documents list and optional error string.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__}.fetch() not yet implemented (Phase 1)"
        )
