"""Web search data source — Phase 1 implementation.

Uses the Tavily Search API to run a financial analysis query for the given ticker.
Full-text extraction for each result URL is performed via trafilatura (sync, run in
executor).

If settings.tavily_api_key is None, returns an empty DataSourceResult with no error
— web search is optional.

fetch() NEVER raises — all errors are surfaced in DataSourceResult.error.
"""

import asyncio
from typing import Any

import httpx
import structlog
import trafilatura

from app.core.config import settings
from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceDocument,
    SourceType,
)

log = structlog.stdlib.get_logger()

_TAVILY_ENDPOINT = "https://api.tavily.com/search"


def _extract_text(url: str) -> str | None:
    """Synchronous trafilatura fetch + extract — run in executor."""
    try:
        html = trafilatura.fetch_url(url)
        if not html:
            return None
        return trafilatura.extract(html) or None
    except Exception:
        return None


def _build_query(query: DataSourceQuery, info: dict[str, Any] | None) -> str:
    if query.question:
        return query.question

    company_name: str | None = None
    if info:
        company_name = info.get("longName") or info.get("shortName")

    label = company_name if company_name else query.canonical_ticker
    return f"{query.canonical_ticker} {label} financial analysis"


async def _get_yfinance_info(ticker: str) -> dict[str, Any] | None:
    """Best-effort fetch of yfinance info for company name resolution."""
    try:
        import yfinance as yf

        loop = asyncio.get_event_loop()
        info: dict[str, Any] = await loop.run_in_executor(None, lambda: yf.Ticker(ticker).info)
        return info
    except Exception:
        return None


class WebSearchSource(DataSource):
    """Data source backed by the Tavily web search API.

    Builds a financial analysis query for the ticker (or uses query.question
    directly if provided), calls Tavily, then extracts full text for each result
    URL via trafilatura.  Results with no extractable text are skipped.

    Returns empty documents with error=None when tavily_api_key is absent.
    """

    source_type = SourceType.WEB_SEARCH

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        ticker = query.canonical_ticker

        if not settings.tavily_api_key:
            log.debug("web_search.skipped", ticker=ticker, reason="no tavily_api_key")
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
            )

        try:
            # Resolve company name for richer query construction
            yf_info = await _get_yfinance_info(ticker)
            search_query = _build_query(query, yf_info)

            payload = {
                "api_key": settings.tavily_api_key,
                "query": search_query,
                "max_results": query.max_items,
            }

            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(_TAVILY_ENDPOINT, json=payload)
                response.raise_for_status()
                data: dict[str, Any] = response.json()

            raw_results: list[dict[str, Any]] = data.get("results", [])

            loop = asyncio.get_event_loop()
            documents: list[SourceDocument] = []

            for item in raw_results[: query.max_items]:
                url: str = item.get("url", "")
                title: str = item.get("title", "")

                if not url:
                    continue

                text = await loop.run_in_executor(None, _extract_text, url)
                if not text:
                    log.debug("web_search.article.no_text", ticker=ticker, url=url)
                    continue

                documents.append(
                    SourceDocument(
                        source_type=SourceType.WEB_SEARCH,
                        source_url=url,
                        title=title,
                        text=text,
                        section_name="web_article",
                        metadata={"query": search_query, "source": "tavily"},
                    )
                )

            log.info(
                "web_search.fetch.ok",
                ticker=ticker,
                query=search_query,
                results_found=len(documents),
            )
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=documents,
            )

        except Exception as exc:
            log.warning("web_search.fetch.error", ticker=ticker, error=str(exc))
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
                error=str(exc),
            )
