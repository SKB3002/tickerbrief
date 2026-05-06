"""Google Custom Search Engine data source.

Free tier: 100 search queries per day per project. After that the API
returns HTTP 429 with `dailyLimitExceeded`. Higher quotas are paid.

Requires:
  - GOOGLE_CSE_API_KEY  (https://console.cloud.google.com → Custom Search API)
  - GOOGLE_CSE_ID       (https://cse.google.com → cx parameter)

Returns DataSourceResult with empty docs and error="quota_exceeded" when the
daily cap is hit, so the factory can transparently fall back to DDG.

fetch() NEVER raises.
"""

from typing import Any

import httpx
import structlog

from app.core.config import settings
from app.services.data_sources._serp_helpers import (
    build_query_string,
    hits_to_documents,
)
from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceType,
)

log = structlog.stdlib.get_logger()

_CSE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"

# Sentinel error string the factory checks for to trigger DDG fallback.
QUOTA_EXCEEDED = "quota_exceeded"


class GoogleCseSearchSource(DataSource):
    """Search via Google Custom Search Engine, then extract via the
    configured extractor chain (crawl4ai → trafilatura)."""

    source_type = SourceType.GOOGLE_CSE

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        ticker = query.canonical_ticker

        if not settings.google_cse_api_key or not settings.google_cse_id:
            log.debug("google_cse.skipped", ticker=ticker, reason="no_credentials")
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
            )

        try:
            query_string = await build_query_string(query)
            hits = await self._call_cse(query_string, query.max_items)
        except _CseQuotaExceededError:
            log.warning("google_cse.quota_exceeded", ticker=ticker)
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
                error=QUOTA_EXCEEDED,
            )
        except Exception as exc:
            log.warning("google_cse.fetch.error", ticker=ticker, error=str(exc))
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
                error=str(exc),
            )

        documents = await hits_to_documents(
            hits,
            source_type=self.source_type,
            query_string=query_string,
            max_items=query.max_items,
        )

        log.info(
            "google_cse.fetch.ok",
            ticker=ticker,
            query=query_string,
            hits=len(hits),
            extracted=len(documents),
        )
        return DataSourceResult(
            source_type=self.source_type,
            canonical_ticker=ticker,
            documents=documents,
        )

    async def _call_cse(self, query: str, max_items: int) -> list[dict[str, Any]]:
        """Issue one CSE request. Raises _CseQuotaExceededError on 429.

        Re-raises raw httpx errors as RuntimeError with the API key stripped,
        so the URL never lands in logs or audit trails.
        """
        params = {
            "key": settings.google_cse_api_key,
            "cx": settings.google_cse_id,
            "q": query,
            "num": min(max_items, 10),  # CSE caps at 10 per request
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(_CSE_ENDPOINT, params=params)

        if response.status_code == 429:
            raise _CseQuotaExceededError()

        if response.status_code >= 400:
            # Strip API key from any context before raising.
            try:
                body = response.json()
                err = body.get("error", {})
                reason = ""
                if isinstance(err, dict):
                    errors = err.get("errors") or []
                    if errors:
                        reason = errors[0].get("reason", "")
                if reason in {"dailyLimitExceeded", "rateLimitExceeded", "quotaExceeded"}:
                    raise _CseQuotaExceededError()
                msg = err.get("message", response.reason_phrase) if isinstance(err, dict) else ""
            except ValueError:
                msg = response.reason_phrase
            raise RuntimeError(f"google_cse_http_{response.status_code}: {msg or 'no_message'}")

        payload = response.json()

        # Google sometimes returns 200 OK with an `error` body for quota issues.
        if "error" in payload:
            err = payload["error"]
            reason = ""
            if isinstance(err, dict):
                errors = err.get("errors") or []
                if errors:
                    reason = errors[0].get("reason", "")
            if reason in {"dailyLimitExceeded", "rateLimitExceeded", "quotaExceeded"}:
                raise _CseQuotaExceededError()
            msg = err.get("message", "") if isinstance(err, dict) else str(err)
            raise RuntimeError(f"google_cse_api_error: {msg or 'unknown'}")

        items = payload.get("items", [])
        return [{"url": it.get("link", ""), "title": it.get("title", "")} for it in items]


class _CseQuotaExceededError(Exception):
    """Internal sentinel — translated into DataSourceResult.error by fetch()."""
