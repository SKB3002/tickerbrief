"""Diagnose Google Custom Search Engine credentials without leaking them.

Reads GOOGLE_CSE_API_KEY and GOOGLE_CSE_ID from settings, makes one test
request, and prints the raw error body if the call fails. Never prints
the API key or full URL.

Usage:
    python scripts/diagnose_cse.py
"""

import os
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402

ENDPOINT = "https://www.googleapis.com/customsearch/v1"


def main() -> None:
    key = settings.google_cse_api_key
    cx = settings.google_cse_id

    if not key:
        print("✗ GOOGLE_CSE_API_KEY missing from .env")
        return
    if not cx:
        print("✗ GOOGLE_CSE_ID missing from .env")
        return

    print(f"Key fingerprint: ...{key[-6:]} (length={len(key)})")
    print(f"CSE ID: {cx}")
    print(f"Endpoint: {ENDPOINT}\n")

    response = httpx.get(
        ENDPOINT,
        params={"key": key, "cx": cx, "q": "test", "num": 1},
        timeout=15.0,
    )

    print(f"HTTP status: {response.status_code}\n")

    try:
        body = response.json()
    except ValueError:
        print("Body (non-JSON):")
        print(response.text[:500])
        return

    if "error" in body:
        err = body["error"]
        print("Error response:")
        print(f"  code:    {err.get('code')}")
        print(f"  message: {err.get('message')}")
        for sub in err.get("errors", []):
            print(f"  reason:  {sub.get('reason')}")
            print(f"  domain:  {sub.get('domain')}")
            if sub.get("extendedHelp"):
                print(f"  help:    {sub.get('extendedHelp')}")
        return

    n = len(body.get("items", []))
    print(f"✓ Success — {n} item(s) returned")
    if n:
        first = body["items"][0]
        print(f"  First result: {first.get('title')} → {first.get('link')}")


if __name__ == "__main__":
    main()
