"""SEC EDGAR data source — Phase 1 stub.

Fetches 10-K, 10-Q, 8-K, and other filings from the SEC EDGAR full-text
search API for US-listed companies. Parses SGML/HTML filing documents and
returns them as SourceDocument objects.

Implement in Phase 1.
"""

import structlog

from app.services.data_sources.base import DataSource, DataSourceQuery, DataSourceResult, SourceType

log = structlog.stdlib.get_logger()


class SecEdgarSource(DataSource):
    """Data source backed by the SEC EDGAR full-text search and filing APIs.

    Handles 10-K, 10-Q, 8-K filings. Parses SGML/HTML documents into
    plain text SourceDocument objects. All errors are returned in
    DataSourceResult.error — fetch() never raises.

    Phase 1 implementation notes:
      - Use httpx.AsyncClient for async HTTP requests.
      - Base URL: https://efts.sec.gov/LATEST/search-index
      - Rate limit: 10 requests/second per SEC fair-access policy.
      - Translate HTTP 429 -> DataSourceRateLimitError internally.
    """

    source_type = SourceType.SEC_EDGAR

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        """Fetch SEC EDGAR filings for the given ticker.

        Returns:
            DataSourceResult with documents list and optional error string.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__}.fetch() not yet implemented (Phase 1)"
        )
