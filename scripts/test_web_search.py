"""Isolated web-search smoke test — burns ONE Tavily call.

Runs WebSearchSource.fetch() for NVDA with max_items=3, prints document count
and the first 300 chars of each extracted article. No DB writes, no LLM calls.

Usage:
    python scripts/test_web_search.py
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.logging import setup_logging  # noqa: E402
from app.services.data_sources.base import DataSourceQuery, Market  # noqa: E402
from app.services.data_sources.web_search_source import WebSearchSource  # noqa: E402

setup_logging(debug=True)


async def main() -> None:
    source = WebSearchSource()
    query = DataSourceQuery(canonical_ticker="NVDA", market=Market.US, max_items=3)

    print("\n--- Calling Tavily for NVDA (max 3 results) ---\n")
    result = await source.fetch(query)

    if result.error:
        print(f"ERROR: {result.error}")
        return

    print(f"Documents returned: {len(result.documents)}\n")
    for i, doc in enumerate(result.documents, 1):
        print(f"[{i}] {doc.title}")
        print(f"    URL: {doc.source_url}")
        print(f"    Text length: {len(doc.text)} chars")
        print(f"    Preview: {doc.text[:300].strip()}...\n")


if __name__ == "__main__":
    asyncio.run(main())
