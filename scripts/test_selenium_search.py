"""Isolated test of the Selenium-driven Google Search source.

Spawns a headless Chrome browser, scrapes 3 organic results for NVDA, then
runs each URL through the configured extractor chain (crawl4ai → trafilatura).

Usage:
    python scripts/test_selenium_search.py

Notes:
  - First run downloads ChromeDriver (handled by webdriver-manager).
  - If Google shows a CAPTCHA, the script will print error="captcha_detected".
  - Cleans up the crawl4ai browser before exit to avoid asyncio shutdown noise.
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.logging import setup_logging  # noqa: E402
from app.services.data_sources.base import (  # noqa: E402
    DataSourceQuery,
    Market,
    SourceType,
)
from app.services.data_sources.factory import get_source  # noqa: E402
from app.services.extraction.factory import get_extractor_chain  # noqa: E402

setup_logging(debug=True)


async def main() -> None:
    source = get_source(SourceType.SELENIUM_GOOGLE)
    query = DataSourceQuery(canonical_ticker="NVDA", market=Market.US, max_items=3)

    print("\n--- Selenium → Google Search test")
    print(f"    Source: {source.source_type.value}")
    print(f"    Ticker: {query.canonical_ticker}, max_items={query.max_items}\n")

    try:
        result = await source.fetch(query)

        if result.error:
            print(f"ERROR: {result.error}")
            return

        if not result.documents:
            print("0 documents returned.")
            return

        print(f"{len(result.documents)} document(s) extracted\n")
        for i, doc in enumerate(result.documents, 1):
            print(f"[{i}] {doc.title}")
            print(f"    URL: {doc.source_url}")
            print(f"    Text length: {len(doc.text)} chars")
            print(f"    Preview: {doc.text[:300].strip()}...\n")

    finally:
        # Clean up browser-backed extractors before the loop closes.
        for extractor in get_extractor_chain():
            aclose = getattr(extractor, "aclose", None)
            if aclose:
                await aclose()


if __name__ == "__main__":
    asyncio.run(main())
