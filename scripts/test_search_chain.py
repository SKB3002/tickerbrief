"""Isolated test of the Google-CSE → DDG fallback chain with the configured
extractor (default: crawl4ai → trafilatura).

Iterates the chain and breaks at the first source that returns >=1 document.
If CSE is missing credentials or quota-exhausted, it falls through to DDG.

Usage:
    python scripts/test_search_chain.py
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.logging import setup_logging  # noqa: E402
from app.services.data_sources.base import DataSourceQuery, Market  # noqa: E402
from app.services.data_sources.factory import get_search_source_chain  # noqa: E402
from app.services.data_sources.google_cse_search_source import (  # noqa: E402
    QUOTA_EXCEEDED,
)
from app.services.extraction.factory import get_extractor_chain  # noqa: E402

setup_logging(debug=True)


async def main() -> None:
    chain = get_search_source_chain()
    query = DataSourceQuery(canonical_ticker="NVDA", market=Market.US, max_items=3)

    print("\n--- Search chain: " + " → ".join(s.source_type.value for s in chain))
    print("    Ticker: NVDA, max 3 results, breaks on first non-empty source.\n")

    try:
        for source in chain:
            name = source.source_type.value
            print(f"[try] {name} ...")
            result = await source.fetch(query)

            if result.error == QUOTA_EXCEEDED:
                print(f"  {name}: QUOTA_EXCEEDED → falling through")
                continue
            if result.error:
                print(f"  {name}: ERROR={result.error} → falling through")
                continue
            if not result.documents:
                print(f"  {name}: 0 documents → falling through")
                continue

            print(f"\n  {name}: {len(result.documents)} document(s) extracted\n")
            for i, doc in enumerate(result.documents, 1):
                print(f"  [{i}] {doc.title}")
                print(f"      URL: {doc.source_url}")
                print(f"      Text length: {len(doc.text)} chars")
                print(f"      Preview: {doc.text[:300].strip()}...\n")
            return

        print("\nAll sources exhausted with no usable documents.")

    finally:
        # Cleanly shut down any browser-backed extractors before the event
        # loop tears down — avoids the noisy "Event loop is closed" trace.
        for extractor in get_extractor_chain():
            aclose = getattr(extractor, "aclose", None)
            if aclose:
                await aclose()


if __name__ == "__main__":
    asyncio.run(main())
