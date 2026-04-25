"""RSS news data source — Phase 1 stub.

Fetches recent news headlines and article summaries for a given ticker from
RSS/Atom feeds provided by financial news aggregators (e.g. Yahoo Finance RSS,
Google News RSS, or configured NewsAPI endpoints).

Implement in Phase 1.
"""

import structlog

from app.services.data_sources.base import DataSource, DataSourceQuery, DataSourceResult, SourceType

log = structlog.stdlib.get_logger()


class RssNewsSource(DataSource):
    """Data source backed by RSS/Atom news feeds.

    Fetches recent headlines and summaries from Yahoo Finance RSS, Google News,
    or NewsAPI (settings.newsapi_key). Returns each article as a SourceDocument.
    All errors are returned in DataSourceResult.error — fetch() never raises.

    Phase 1 implementation notes:
      - Parse RSS with feedparser (sync) inside run_in_executor for async safety.
      - Yahoo Finance RSS: https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}
      - Google News RSS: https://news.google.com/rss/search?q={ticker}+stock
      - newsapi_key enables full article body access via NewsAPI v2.
      - Deduplicate by URL before returning.
    """

    source_type = SourceType.RSS_NEWS

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        """Fetch RSS news items for the given ticker.

        Returns:
            DataSourceResult with documents list and optional error string.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__}.fetch() not yet implemented (Phase 1)"
        )
