"""Shared helpers for SERP-style data sources (Google CSE, DDG, Tavily).

A SERP source produces (url, title, snippet) triples. This module turns those
into SourceDocuments by running each URL through the configured extractor
chain, dropping URLs that yield no extractable text.

Kept private (underscore prefix) — callers should not import from here.
"""

import asyncio
from typing import Any

import structlog

from app.services.data_sources.base import (
    DataSourceQuery,
    SourceDocument,
    SourceType,
)
from app.services.extraction.factory import get_extractor_chain

log = structlog.stdlib.get_logger()


async def build_query_string(query: DataSourceQuery) -> str:
    """Construct the search-engine query string for a ticker.

    Uses query.question if provided; otherwise enriches the ticker with the
    yfinance long/short company name to disambiguate (e.g. "AAPL Apple Inc
    financial analysis").
    """
    if query.question:
        return query.question

    company_name = await _yfinance_long_name(query.canonical_ticker)
    label = company_name or query.canonical_ticker
    return f"{query.canonical_ticker} {label} financial analysis"


async def _yfinance_long_name(ticker: str) -> str | None:
    try:
        import yfinance as yf

        loop = asyncio.get_event_loop()
        info: dict[str, Any] = await loop.run_in_executor(None, lambda: yf.Ticker(ticker).info)
        return info.get("longName") or info.get("shortName")
    except Exception:
        return None


async def hits_to_documents(
    hits: list[dict[str, Any]],
    *,
    source_type: SourceType,
    query_string: str,
    max_items: int,
    per_page_timeout_s: float = 15.0,
) -> list[SourceDocument]:
    """Resolve search hits into extracted SourceDocuments.

    Each hit must contain at least ``url`` and optionally ``title``. The
    extractor chain is tried in order until one succeeds; if all return
    None, the hit is dropped.
    """
    extractors = get_extractor_chain()
    documents: list[SourceDocument] = []

    for item in hits[:max_items]:
        url: str = item.get("url", "")
        title: str = item.get("title", "")
        if not url:
            continue

        text: str | None = None
        for extractor in extractors:
            text = await extractor.extract(url, timeout_s=per_page_timeout_s)
            if text:
                break

        if not text:
            log.debug("serp.article.no_text", url=url, source=source_type.value)
            continue

        documents.append(
            SourceDocument(
                source_type=source_type,
                source_url=url,
                title=title,
                text=text,
                section_name="web_article",
                metadata={"query": query_string, "source": source_type.value},
            )
        )

    return documents
