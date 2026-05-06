"""Crawl4AI-based extractor — full Chromium, handles JS and most anti-bot.

Slower (~3–8s/page) but succeeds on Yahoo/Bloomberg/TradingView and other
JS-heavy or bot-filtered finance sites where trafilatura returns 503/empty.

First run downloads ~150MB of Chromium binaries (managed by Playwright,
which Crawl4AI wraps). Subsequent runs reuse the cached browser.

Returns clean markdown — Crawl4AI's content filter is tuned for LLM input,
which suits our downstream chunking + embedding pipeline.
"""

import contextlib

import structlog

from app.services.extraction.base import Extractor, ExtractorProvider

log = structlog.stdlib.get_logger()


class Crawl4AIExtractor(Extractor):
    """Full-browser extractor backed by Playwright via Crawl4AI."""

    provider = ExtractorProvider.CRAWL4AI

    def __init__(self) -> None:
        self._crawler = None  # lazy-initialised on first extract()

    async def _get_crawler(self):
        """Lazy-init the AsyncWebCrawler. Imports are deferred so that
        users on the trafilatura-only path don't pay the import cost."""
        if self._crawler is None:
            from crawl4ai import AsyncWebCrawler  # type: ignore[import]

            self._crawler = AsyncWebCrawler(verbose=False)
            await self._crawler.__aenter__()
        return self._crawler

    async def extract(self, url: str, *, timeout_s: float = 15.0) -> str | None:
        try:
            crawler = await self._get_crawler()
            # Crawl4AI handles its own internal timeouts; pass page_timeout in ms.
            result = await crawler.arun(url=url, page_timeout=int(timeout_s * 1000))

            if not result or not result.success:
                log.debug("crawl4ai.failed", url=url)
                return None

            # Prefer markdown for LLM consumption; fall back to cleaned_html text.
            text = result.markdown or result.cleaned_html or ""
            text = text.strip()
            return text or None

        except Exception as exc:
            log.debug("crawl4ai.error", url=url, error=str(exc))
            return None

    async def aclose(self) -> None:
        """Cleanly shut down the underlying browser. Optional — process exit
        also handles it, but explicit is nicer in long-running services."""
        if self._crawler is not None:
            with contextlib.suppress(Exception):
                await self._crawler.__aexit__(None, None, None)
            self._crawler = None
