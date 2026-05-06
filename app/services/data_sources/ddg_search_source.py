"""DuckDuckGo search data source — unlimited, no API key, no quota.

Used as the automatic fallback after Google CSE hits its daily limit. DDG
occasionally returns rate-limit responses (HTTP 202 / empty results) under
heavy use; the source surfaces these as `error` rather than raising.

Pairs with the same extractor chain as Google CSE.
"""

import asyncio

import structlog

from app.services.data_sources._serp_helpers import (
    build_query_string,
    hits_to_documents,
)
from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceType,
)

log = structlog.stdlib.get_logger()


class DdgSearchSource(DataSource):
    """DuckDuckGo HTML scraper via the duckduckgo-search Python package."""

    source_type = SourceType.DDG

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        ticker = query.canonical_ticker

        try:
            query_string = await build_query_string(query)
            hits = await self._ddg_results(query_string, query.max_items)
        except Exception as exc:
            log.warning("ddg.fetch.error", ticker=ticker, error=str(exc))
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
                error=str(exc),
            )

        documents = await hits_to_documents(
            hits,
            source_type=self.source_type,
            query_string=query_string,
            max_items=query.max_items,
        )

        log.info(
            "ddg.fetch.ok",
            ticker=ticker,
            query=query_string,
            hits=len(hits),
            extracted=len(documents),
        )
        return DataSourceResult(
            source_type=self.source_type,
            canonical_ticker=ticker,
            documents=documents,
        )

    async def _ddg_results(self, query: str, max_items: int) -> list[dict]:
        """Run the blocking DDGS().text() call in a thread.

        Tries `ddgs` (new package name) first, falls back to the legacy
        `duckduckgo_search` import for older envs.
        """
        try:
            from ddgs import DDGS  # type: ignore[import]
        except ImportError:
            try:
                from duckduckgo_search import DDGS  # type: ignore[import]
            except ImportError as exc:
                raise RuntimeError("ddgs (or duckduckgo-search) package not installed") from exc

        loop = asyncio.get_event_loop()

        def _sync() -> list[dict]:
            with DDGS() as ddgs:
                raw = list(ddgs.text(query, max_results=max_items))
            return [{"url": r.get("href", ""), "title": r.get("title", "")} for r in raw]

        return await loop.run_in_executor(None, _sync)
