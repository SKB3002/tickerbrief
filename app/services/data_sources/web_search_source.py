"""Web search data source — Phase 1 stub.

Performs broad web searches for a given ticker and question using the Tavily
Search API (settings.tavily_api_key), returning the top-k results as
SourceDocument objects.

Implement in Phase 1.
"""

import structlog

from app.services.data_sources.base import DataSource, DataSourceQuery, DataSourceResult, SourceType

log = structlog.stdlib.get_logger()


class WebSearchSource(DataSource):
    """Data source backed by the Tavily web search API.

    Runs a natural-language search query combining the ticker symbol and the
    optional question field, returning up to query.max_items results.
    Requires settings.tavily_api_key. All errors are returned in
    DataSourceResult.error — fetch() never raises.

    Phase 1 implementation notes:
      - Use the official tavily-python SDK (async client preferred).
      - If tavily_api_key is None, return a DataSourceResult with an appropriate
        error message and empty documents list rather than raising.
      - search_depth="advanced" returns full page content (not just snippets).
      - Cap results at query.max_items; each result is one SourceDocument.
    """

    source_type = SourceType.WEB_SEARCH

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        """Perform a web search for the given ticker and question.

        Returns:
            DataSourceResult with documents list and optional error string.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__}.fetch() not yet implemented (Phase 1)"
        )
