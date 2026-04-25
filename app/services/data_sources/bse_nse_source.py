"""BSE/NSE data source — Phase 1 implementation.

Fetches corporate announcements and quarterly results for Indian-listed
companies from NSE (via nsepython + direct API) and BSE public portals.
"""

from datetime import UTC, datetime, timedelta

import httpx
import structlog

from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceDocument,
    SourceType,
)

log = structlog.stdlib.get_logger()

_NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

_BSE_ANNOUNCEMENTS_URL = (
    "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
)
_NSE_ANNOUNCEMENTS_URL = (
    "https://www.nseindia.com/api/corp-announcements?index=equities&symbol={symbol}"
)
_NSE_COMPANY_URL = "https://www.nseindia.com/api/quote-equity?symbol={symbol}"


def _strip_suffix(ticker: str) -> str:
    for suffix in (".NS", ".BO"):
        if ticker.upper().endswith(suffix):
            return ticker[: -len(suffix)].upper()
    return ticker.upper()


def _exchange_from_ticker(ticker: str) -> str:
    if ticker.upper().endswith(".BO"):
        return "BSE"
    return "NSE"


def _safe_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        for fmt in ("%d-%b-%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(value, fmt).date().isoformat()
            except ValueError:
                continue
    except Exception:
        pass
    return value[:10] if value else None


def _thirty_days_ago() -> str:
    cutoff = datetime.now(tz=UTC) - timedelta(days=30)
    return cutoff.strftime("%Y%m%d")


async def _fetch_nse_company_info(
    client: httpx.AsyncClient, symbol: str
) -> dict | None:
    try:
        # Prime the NSE session cookie
        await client.get("https://www.nseindia.com", headers=_NSE_HEADERS, timeout=10)
        url = _NSE_COMPANY_URL.format(symbol=symbol)
        resp = await client.get(url, headers=_NSE_HEADERS, timeout=15)
        if resp.status_code == 200:
            return resp.json()
    except Exception as exc:
        log.warning("nse_company_info_failed", symbol=symbol, error=str(exc))
    return None


async def _fetch_nse_announcements(
    client: httpx.AsyncClient, symbol: str
) -> list[dict]:
    try:
        url = _NSE_ANNOUNCEMENTS_URL.format(symbol=symbol)
        resp = await client.get(url, headers=_NSE_HEADERS, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list):
                return data
    except Exception as exc:
        log.warning("nse_announcements_failed", symbol=symbol, error=str(exc))
    return []


async def _fetch_bse_announcements(
    client: httpx.AsyncClient, symbol: str
) -> list[dict]:
    try:
        params = {
            "pageno": "1",
            "strCat": "-1",
            "strPrevDate": _thirty_days_ago(),
            "strScrip": symbol,
            "strSearch": "P",
            "strToDate": datetime.now(tz=UTC).strftime("%Y%m%d"),
            "strType": "C",
        }
        resp = await client.get(
            _BSE_ANNOUNCEMENTS_URL,
            params=params,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json",
                "Referer": "https://www.bseindia.com/",
            },
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            return data.get("Table", []) if isinstance(data, dict) else []
    except Exception as exc:
        log.warning("bse_announcements_failed", symbol=symbol, error=str(exc))
    return []


def _nse_announcement_to_document(item: dict, symbol: str) -> SourceDocument:
    subject = item.get("subject") or item.get("desc") or "NSE Announcement"
    body = item.get("body") or item.get("attchmnt") or subject
    raw_date = item.get("bcastdttm") or item.get("date") or ""
    section = (
        "quarterly_results"
        if any(k in subject.lower() for k in ("quarter", "result", "financial"))
        else "announcement"
    )
    return SourceDocument(
        source_type=SourceType.BSE_NSE,
        source_url=item.get("attchmnt") or None,
        title=subject,
        text=body,
        filing_date=_safe_date(raw_date),
        section_name=section,
        metadata={"symbol": symbol, "exchange": "NSE"},
    )


def _bse_announcement_to_document(item: dict, symbol: str) -> SourceDocument:
    subject = item.get("HEADLINE") or item.get("NEWSSUB") or "BSE Announcement"
    body = item.get("ATTACHMENTNAME") or subject
    raw_date = item.get("NEWS_DT") or item.get("DT_TM") or ""
    section = (
        "quarterly_results"
        if any(k in subject.lower() for k in ("quarter", "result", "financial"))
        else "announcement"
    )
    return SourceDocument(
        source_type=SourceType.BSE_NSE,
        source_url=item.get("ATTACHMENTNAME") or None,
        title=subject,
        text=body,
        filing_date=_safe_date(raw_date),
        section_name=section,
        metadata={"symbol": symbol, "exchange": "BSE"},
    )


class BseNseSource(DataSource):
    """Data source backed by BSE and NSE corporate filing portals.

    Handles corporate announcements and quarterly results for Indian tickers.
    All errors are returned in DataSourceResult.error — fetch() never raises.
    """

    source_type = SourceType.BSE_NSE

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        symbol = _strip_suffix(query.canonical_ticker)
        exchange = _exchange_from_ticker(query.canonical_ticker)
        documents: list[SourceDocument] = []
        errors: list[str] = []

        try:
            async with httpx.AsyncClient(follow_redirects=True) as client:
                if exchange == "NSE":
                    nse_items = await _fetch_nse_announcements(client, symbol)
                    for item in nse_items[: query.max_items]:
                        documents.append(_nse_announcement_to_document(item, symbol))
                    log.info(
                        "nse_announcements_fetched",
                        symbol=symbol,
                        count=len(nse_items),
                    )
                else:
                    bse_items = await _fetch_bse_announcements(client, symbol)
                    for item in bse_items[: query.max_items]:
                        documents.append(_bse_announcement_to_document(item, symbol))
                    log.info(
                        "bse_announcements_fetched",
                        symbol=symbol,
                        count=len(bse_items),
                    )

                    # Also attempt NSE as fallback for .BO tickers listed on both
                    if not documents:
                        nse_items = await _fetch_nse_announcements(client, symbol)
                        for item in nse_items[: query.max_items]:
                            documents.append(
                                _nse_announcement_to_document(item, symbol)
                            )

        except Exception as exc:
            error_msg = f"BseNseSource fetch failed for {query.canonical_ticker}: {exc}"
            log.error("bse_nse_fetch_error", ticker=query.canonical_ticker, error=str(exc))
            errors.append(error_msg)

        return DataSourceResult(
            source_type=SourceType.BSE_NSE,
            canonical_ticker=query.canonical_ticker,
            documents=documents,
            error=errors[0] if errors else None,
        )
