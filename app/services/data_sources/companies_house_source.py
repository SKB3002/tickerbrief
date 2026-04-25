"""Companies House data source — Phase 1 stub.

Fetches annual accounts, confirmation statements, and other filings from
the UK Companies House REST API for UK-registered companies.

Implement in Phase 1.
"""

import structlog

from app.services.data_sources.base import DataSource, DataSourceQuery, DataSourceResult, SourceType

log = structlog.stdlib.get_logger()


class CompaniesHouseSource(DataSource):
    """Data source backed by the UK Companies House REST API.

    Handles annual accounts, confirmation statements, and filing history.
    Requires a Companies House API key (settings.companies_house_api_key).
    All errors are returned in DataSourceResult.error — fetch() never raises.

    Phase 1 implementation notes:
      - Base URL: https://api.company-information.service.gov.uk
      - Auth: HTTP Basic with API key as username, empty password.
      - Rate limit: 600 requests/5-min window per key.
      - Document downloads: separate streaming endpoint per filing.
    """

    source_type = SourceType.COMPANIES_HOUSE

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        """Fetch Companies House filings for the given ticker/company number.

        Returns:
            DataSourceResult with documents list and optional error string.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__}.fetch() not yet implemented (Phase 1)"
        )
