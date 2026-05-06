"""Trafilatura-based text extractor — fast, no JS, no anti-bot bypass.

Uses urllib3 under the hood. Fast (<1s) on simple, static HTML. Fails on
heavy-JS sites (Yahoo, Bloomberg) and on any host that returns 4xx/5xx to
non-browser user-agents.

Use as a fallback path when crawl4ai is unavailable or too slow.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import structlog
import trafilatura

from app.services.extraction.base import Extractor, ExtractorProvider

log = structlog.stdlib.get_logger()

# Single shared executor — trafilatura.fetch_url is sync and we don't want
# to spawn a fresh thread per call.
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="trafilatura")


def _sync_extract(url: str) -> str | None:
    try:
        html = trafilatura.fetch_url(url)
        if not html:
            return None
        return trafilatura.extract(html) or None
    except Exception:
        return None


class TrafilaturaExtractor(Extractor):
    """Synchronous-under-the-hood extractor; runs the blocking call in a thread."""

    provider = ExtractorProvider.TRAFILATURA

    async def extract(self, url: str, *, timeout_s: float = 15.0) -> str | None:
        try:
            loop = asyncio.get_event_loop()
            future = loop.run_in_executor(_executor, _sync_extract, url)
            return await asyncio.wait_for(future, timeout=timeout_s)
        except TimeoutError:
            log.debug("trafilatura.timeout", url=url, timeout_s=timeout_s)
            return None
        except Exception as exc:
            log.debug("trafilatura.error", url=url, error=str(exc))
            return None
