"""RSS news data source — Phase 1 implementation.

Aggregates recent news from three RSS feeds per ticker:
  1. Yahoo Finance RSS
  2. Google News RSS
  3. Seeking Alpha public XML feed

Articles are filtered to the last 14 days, deduplicated by URL, and their full
text is extracted via trafilatura.  All sync I/O (feedparser, trafilatura) runs
inside run_in_executor so the event loop is never blocked.

fetch() NEVER raises — all errors are surfaced in DataSourceResult.error.
"""

import asyncio
import time
from datetime import UTC, datetime

import feedparser
import structlog
import trafilatura

from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceDocument,
    SourceType,
)

log = structlog.stdlib.get_logger()

_14_DAYS_SECONDS = 14 * 24 * 3600


def _ticker_to_yahoo(ticker: str) -> str:
    """Convert canonical ticker to Yahoo Finance RSS format (dots → dashes)."""
    return ticker.replace(".", "-")


def _normalise_url(url: str) -> str:
    return url.lower().rstrip("/")


def _is_recent(entry: feedparser.FeedParserDict) -> bool:
    published = getattr(entry, "published_parsed", None)
    if published is None:
        return True  # include if date is unknown
    entry_epoch = time.mktime(published)
    now_epoch = datetime.now(UTC).timestamp()
    return (now_epoch - entry_epoch) <= _14_DAYS_SECONDS


def _parse_feed(url: str) -> list[tuple[str, str, str]]:
    """Synchronous feedparser call. Returns list of (url, title, published_iso)."""
    try:
        feed = feedparser.parse(url)
    except Exception:
        return []

    results = []
    for entry in feed.entries:
        if not _is_recent(entry):
            continue
        link = getattr(entry, "link", None)
        if not link:
            continue
        title = getattr(entry, "title", "") or ""
        published_parsed = getattr(entry, "published_parsed", None)
        if published_parsed:
            published_iso = datetime(*published_parsed[:6], tzinfo=UTC).date().isoformat()
        else:
            published_iso = datetime.now(UTC).date().isoformat()
        results.append((link, title, published_iso))

    return results


def _fetch_article_text(url: str) -> str | None:
    """Synchronous trafilatura fetch + extract. Returns None if no text found."""
    try:
        html = trafilatura.fetch_url(url)
        if not html:
            return None
        return trafilatura.extract(html) or None
    except Exception:
        return None


def _build_feeds(ticker: str) -> list[tuple[str, str]]:
    """Return list of (feed_url, feed_label) for a given ticker."""
    yahoo_ticker = _ticker_to_yahoo(ticker)
    # Use company name portion for Google News (ticker without suffix works well)
    company_part = ticker.split(".")[0]

    return [
        (
            f"https://finance.yahoo.com/rss/headline?s={yahoo_ticker}",
            "yahoo",
        ),
        (
            f"https://news.google.com/rss/search?q={company_part}+stock&hl=en&gl=US&ceid=US:en",
            "google",
        ),
        (
            f"https://seekingalpha.com/api/sa/combined/{yahoo_ticker}.xml",
            "seeking_alpha",
        ),
    ]


class RssNewsSource(DataSource):
    """Data source backed by RSS/Atom news feeds.

    Aggregates Yahoo Finance, Google News, and Seeking Alpha feeds for the given
    ticker.  Each unique article URL is fetched with trafilatura for full text.
    Articles with no extractable text are silently skipped.
    """

    source_type = SourceType.RSS_NEWS

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        ticker = query.canonical_ticker
        loop = asyncio.get_event_loop()

        try:
            feeds = _build_feeds(ticker)

            # Fetch all RSS feeds concurrently (each feedparser call in its own executor slot)
            feed_tasks = [
                loop.run_in_executor(None, _parse_feed, feed_url)
                for feed_url, _ in feeds
            ]
            feed_results = await asyncio.gather(*feed_tasks, return_exceptions=True)

            # Collect unique (url, title, published_iso, label) entries
            seen_urls: set[str] = set()
            candidates: list[tuple[str, str, str, str]] = []

            for (_feed_url, label), result in zip(feeds, feed_results, strict=False):
                if isinstance(result, Exception):
                    log.warning(
                        "rss_news.feed.error",
                        ticker=ticker,
                        feed=label,
                        error=str(result),
                    )
                    continue

                for article_url, title, published_iso in result:
                    norm = _normalise_url(article_url)
                    if norm in seen_urls:
                        continue
                    seen_urls.add(norm)
                    candidates.append((article_url, title, published_iso, label))

                    if len(candidates) >= query.max_items * 3:
                        # Over-fetch slightly to account for articles with no text
                        break

            # Extract full text for each candidate (up to max_items successes)
            documents: list[SourceDocument] = []

            for article_url, title, published_iso, label in candidates:
                if len(documents) >= query.max_items:
                    break

                text = await loop.run_in_executor(None, _fetch_article_text, article_url)
                if not text:
                    log.debug(
                        "rss_news.article.no_text",
                        ticker=ticker,
                        url=article_url,
                    )
                    continue

                documents.append(
                    SourceDocument(
                        source_type=SourceType.RSS_NEWS,
                        source_url=article_url,
                        title=title,
                        text=text,
                        filing_date=published_iso,
                        section_name="news",
                        metadata={"feed": label, "ticker": ticker},
                    )
                )

            log.info(
                "rss_news.fetch.ok",
                ticker=ticker,
                articles_found=len(documents),
            )
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=documents,
            )

        except Exception as exc:
            log.warning("rss_news.fetch.error", ticker=ticker, error=str(exc))
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
                error=str(exc),
            )
