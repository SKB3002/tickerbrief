"""Companies House data source — Phase 1 implementation.

Fetches annual accounts, confirmation statements, and filing history from
the UK Companies House REST API for UK-registered companies.
"""

import httpx
import structlog

from app.core.config import settings
from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceDocument,
    SourceType,
)

log = structlog.stdlib.get_logger()

_CH_BASE = "https://api.company-information.service.gov.uk"
_CH_FILING_PAGE = (
    "https://find-and-update.company-information.service.gov.uk/company/{cn}/filing-history"
)

_CATEGORY_TO_SECTION: dict[str, str] = {
    "accounts": "annual_accounts",
    "confirmation-statement": "confirmation_statement",
    "officers": "officers",
    "charges": "charges",
    "insolvency": "insolvency",
}


def _strip_suffix(ticker: str) -> str:
    if ticker.upper().endswith(".L"):
        return ticker[:-2].upper()
    return ticker.upper()


def _safe_date(value: str | None) -> str | None:
    if not value:
        return None
    return value[:10]


def _section_from_category(category: str | None) -> str:
    if not category:
        return "filing"
    return _CATEGORY_TO_SECTION.get(category.lower(), category.lower())


async def _resolve_company_number(
    client: httpx.AsyncClient, symbol: str
) -> tuple[str | None, str | None]:
    try:
        resp = await client.get(
            f"{_CH_BASE}/search/companies",
            params={"q": symbol, "items_per_page": 1},
            timeout=15,
        )
        if resp.status_code == 404:
            return None, "company not found"
        if resp.status_code == 429:
            return None, "rate limited by Companies House API"
        resp.raise_for_status()
        data = resp.json()
        items = data.get("items", [])
        if not items:
            return None, f"no company found for symbol {symbol}"
        company_number: str = items[0]["company_number"]
        return company_number, None
    except httpx.HTTPStatusError as exc:
        return None, f"CH search HTTP error {exc.response.status_code}"
    except Exception as exc:
        return None, f"CH search failed: {exc}"


async def _fetch_filing_history(
    client: httpx.AsyncClient,
    company_number: str,
    category: str,
    max_items: int,
) -> tuple[list[dict], str | None]:
    try:
        resp = await client.get(
            f"{_CH_BASE}/company/{company_number}/filing-history",
            params={"category": category, "items_per_page": max_items},
            timeout=15,
        )
        if resp.status_code == 404:
            return [], "company not found"
        if resp.status_code == 429:
            return [], "rate limited by Companies House API"
        resp.raise_for_status()
        data = resp.json()
        return data.get("items", []), None
    except httpx.HTTPStatusError as exc:
        return [], f"CH filing-history HTTP error {exc.response.status_code}"
    except Exception as exc:
        return [], f"CH filing-history failed: {exc}"


def _filing_to_document(
    item: dict, company_number: str, symbol: str
) -> SourceDocument:
    description = item.get("description") or item.get("type") or "Filing"
    category = item.get("category") or ""
    transaction_id = item.get("transaction_id") or ""
    filing_date = _safe_date(item.get("date"))
    source_url = _CH_FILING_PAGE.format(cn=company_number)

    links = item.get("links") or {}
    doc_url = links.get("document_metadata") or links.get("self")
    if doc_url and not doc_url.startswith("http"):
        doc_url = f"{_CH_BASE}{doc_url}"

    return SourceDocument(
        source_type=SourceType.COMPANIES_HOUSE,
        source_url=doc_url or source_url,
        title=description,
        text=description,
        filing_date=filing_date,
        section_name=_section_from_category(category),
        metadata={
            "symbol": symbol,
            "company_number": company_number,
            "transaction_id": transaction_id,
            "category": category,
        },
    )


class CompaniesHouseSource(DataSource):
    """Data source backed by the UK Companies House REST API.

    Handles annual accounts, confirmation statements, and filing history.
    Requires settings.companies_house_api_key (Basic Auth, empty password).
    All errors are returned in DataSourceResult.error — fetch() never raises.
    """

    source_type = SourceType.COMPANIES_HOUSE

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        api_key = settings.companies_house_api_key
        if not api_key:
            return DataSourceResult(
                source_type=SourceType.COMPANIES_HOUSE,
                canonical_ticker=query.canonical_ticker,
                documents=[],
                error="companies_house_api_key not configured",
            )

        symbol = _strip_suffix(query.canonical_ticker)
        documents: list[SourceDocument] = []

        try:
            auth = httpx.BasicAuth(username=api_key, password="")
            async with httpx.AsyncClient(auth=auth, follow_redirects=True) as client:
                company_number, resolve_error = await _resolve_company_number(
                    client, symbol
                )
                if resolve_error:
                    return DataSourceResult(
                        source_type=SourceType.COMPANIES_HOUSE,
                        canonical_ticker=query.canonical_ticker,
                        documents=[],
                        error=resolve_error,
                    )

                log.info(
                    "ch_company_resolved",
                    symbol=symbol,
                    company_number=company_number,
                )

                filings, fetch_error = await _fetch_filing_history(
                    client,
                    company_number,  # type: ignore[arg-type]
                    category="accounts",
                    max_items=query.max_items,
                )

                if fetch_error:
                    return DataSourceResult(
                        source_type=SourceType.COMPANIES_HOUSE,
                        canonical_ticker=query.canonical_ticker,
                        documents=[],
                        error=fetch_error,
                    )

                for item in filings:
                    documents.append(
                        _filing_to_document(item, company_number, symbol)  # type: ignore[arg-type]
                    )

                log.info(
                    "ch_filings_fetched",
                    symbol=symbol,
                    company_number=company_number,
                    count=len(documents),
                )

        except Exception as exc:
            error_msg = (
                f"CompaniesHouseSource fetch failed for {query.canonical_ticker}: {exc}"
            )
            log.error(
                "ch_fetch_error", ticker=query.canonical_ticker, error=str(exc)
            )
            return DataSourceResult(
                source_type=SourceType.COMPANIES_HOUSE,
                canonical_ticker=query.canonical_ticker,
                documents=[],
                error=error_msg,
            )

        return DataSourceResult(
            source_type=SourceType.COMPANIES_HOUSE,
            canonical_ticker=query.canonical_ticker,
            documents=documents,
            error=None,
        )
