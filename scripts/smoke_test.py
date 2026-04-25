"""End-to-end smoke test: generate memos for NVDA (US), RELIANCE.NS (India), ULVR.L (UK).

Verifies: schema-valid MemoDetail, no exceptions, loop terminates.

Run: python scripts/smoke_test.py
"""

import asyncio
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TICKERS = [
    ("NVDA", "US"),
    ("RELIANCE.NS", "India"),
    ("ULVR.L", "UK"),
]


async def run_single(ticker: str, market: str) -> dict:
    print(f"\n--- Generating memo for {ticker} ({market}) ---")
    try:
        from app.schemas.memo_schema import MemoRequest
        from app.services.memo.graph import run_memo_graph

        request = MemoRequest(ticker_or_name=ticker)
        run_id = str(uuid.uuid4())
        memo = await run_memo_graph(request, run_id)

        assert memo.thesis, "thesis is empty"
        assert len(memo.citations) >= 1, "no citations"
        assert memo.loop_iterations >= 1, "loop did not run"

        result = {
            "ticker": ticker,
            "status": "PASS",
            "loop_iterations": memo.loop_iterations,
            "citations": len(memo.citations),
        }
        print(f"  PASS: {memo.loop_iterations} loops, {len(memo.citations)} citations")
        print(f"  Thesis: {memo.thesis[:200]}")
        return result
    except Exception as exc:
        result = {"ticker": ticker, "status": "FAIL", "error": str(exc)}
        print(f"  FAIL: {exc}")
        return result


async def main() -> None:
    results = []
    for ticker, market in TICKERS:
        result = await run_single(ticker, market)
        results.append(result)

    print("\n=== Smoke Test Results ===")
    for r in results:
        print(json.dumps(r, indent=2))

    failed = [r for r in results if r["status"] == "FAIL"]
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main())
