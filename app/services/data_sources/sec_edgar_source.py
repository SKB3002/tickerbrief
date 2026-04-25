"""SEC EDGAR data source — Phase 1 implementation.

Fetches 10-K, 10-Q, and 8-K filings for US-listed companies using the
edgartools library. Each filing is broken into named sections and returned
as individual SourceDocument objects.

Rate limit: 10 req/sec per SEC fair-access policy — enforced via asyncio.sleep
between filing fetches.
"""

import asyncio
from datetime import date

import structlog

from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceDocument,
    SourceType,
)

log = structlog.stdlib.get_logger()

# SEC fair-access: max 10 requests per second → 0.1 s between calls.
_SEC_RATE_LIMIT_SLEEP = 0.1

# Sections to extract from 10-K / 10-Q filings, in priority order.
_TENK_SECTIONS: list[tuple[str, str]] = [
    ("business", "Item 1: Business"),
    ("risk_factors", "Item 1A: Risk Factors"),
    ("mda", "Item 7: MD&A"),
    ("quantitative_and_qualitative_disclosures_about_market_risk", "Item 7A: Quantitative"),
    ("financial_statements", "Item 8: Financial Statements"),
]

_TENQ_SECTIONS: list[tuple[str, str]] = [
    ("financial_statements", "Part I Item 1: Financial Statements"),
    ("mda", "Part I Item 2: MD&A"),
    ("quantitative_and_qualitative_disclosures_about_market_risk", "Part I Item 3: Quantitative"),
    ("risk_factors", "Part II Item 1A: Risk Factors"),
]


def _safe_text(obj: object) -> str | None:
    """Return stripped text from a section object, or None if empty."""
    try:
        text = str(obj) if obj is not None else ""
        stripped = text.strip()
        return stripped if stripped else None
    except Exception:
        return None


def _filing_date_str(filing: object) -> str | None:
    """Return filing date as ISO string, or None if unavailable."""
    try:
        d = getattr(filing, "filing_date", None) or getattr(filing, "date", None)
        if d is None:
            return None
        if isinstance(d, date):
            return d.isoformat()
        return str(d)
    except Exception:
        return None


def _filing_url(filing: object) -> str | None:
    """Return the canonical EDGAR URL for a filing object."""
    try:
        return str(filing.filing_url) if hasattr(filing, "filing_url") else None
    except Exception:
        return None


def _extract_tenk_documents(filing: object, ticker: str) -> list[SourceDocument]:
    """Extract named sections from a TenK filing object."""
    try:
        doc = filing.obj()
    except Exception as exc:
        log.warning("sec_edgar.tenk_obj_failed", ticker=ticker, error=str(exc))
        return []

    filing_date = _filing_date_str(filing)
    url = _filing_url(filing)
    documents: list[SourceDocument] = []

    for attr, label in _TENK_SECTIONS:
        try:
            section = getattr(doc, attr, None)
            text = _safe_text(section)
            if text is None:
                continue
            documents.append(
                SourceDocument(
                    source_type=SourceType.SEC_EDGAR,
                    source_url=url,
                    title=f"10-K {label}",
                    text=text,
                    filing_date=filing_date,
                    section_name=label,
                    metadata={"form": "10-K", "ticker": ticker},
                )
            )
        except Exception as exc:
            log.warning(
                "sec_edgar.section_failed", ticker=ticker, form="10-K", section=attr, error=str(exc)
            )

    return documents


def _extract_tenq_documents(filing: object, ticker: str) -> list[SourceDocument]:
    """Extract named sections from a TenQ filing object."""
    try:
        doc = filing.obj()
    except Exception as exc:
        log.warning("sec_edgar.tenq_obj_failed", ticker=ticker, error=str(exc))
        return []

    filing_date = _filing_date_str(filing)
    url = _filing_url(filing)
    documents: list[SourceDocument] = []

    for attr, label in _TENQ_SECTIONS:
        try:
            section = getattr(doc, attr, None)
            text = _safe_text(section)
            if text is None:
                continue
            documents.append(
                SourceDocument(
                    source_type=SourceType.SEC_EDGAR,
                    source_url=url,
                    title=f"10-Q {label}",
                    text=text,
                    filing_date=filing_date,
                    section_name=label,
                    metadata={"form": "10-Q", "ticker": ticker},
                )
            )
        except Exception as exc:
            log.warning(
                "sec_edgar.section_failed", ticker=ticker, form="10-Q", section=attr, error=str(exc)
            )

    return documents


def _extract_eightk_documents(filing: object, ticker: str) -> list[SourceDocument]:
    """Extract text from an EightK filing object."""
    try:
        doc = filing.obj()
    except Exception as exc:
        log.warning("sec_edgar.eightk_obj_failed", ticker=ticker, error=str(exc))
        return []

    filing_date = _filing_date_str(filing)
    url = _filing_url(filing)

    # EightK items are stored in doc.items (list of Item objects with .text)
    documents: list[SourceDocument] = []
    try:
        items = getattr(doc, "items", None) or []
        for item in items:
            text = _safe_text(item)
            if text is None:
                continue
            item_name = getattr(item, "item_name", None) or getattr(item, "name", "Item")
            documents.append(
                SourceDocument(
                    source_type=SourceType.SEC_EDGAR,
                    source_url=url,
                    title=f"8-K {item_name}",
                    text=text,
                    filing_date=filing_date,
                    section_name=str(item_name),
                    metadata={"form": "8-K", "ticker": ticker},
                )
            )
    except Exception as exc:
        log.warning("sec_edgar.eightk_items_failed", ticker=ticker, error=str(exc))

    # Fallback: if no items parsed, use doc-level text
    if not documents:
        try:
            text = _safe_text(doc)
            if text:
                documents.append(
                    SourceDocument(
                        source_type=SourceType.SEC_EDGAR,
                        source_url=url,
                        title="8-K",
                        text=text,
                        filing_date=filing_date,
                        section_name="8-K",
                        metadata={"form": "8-K", "ticker": ticker},
                    )
                )
        except Exception as exc:
            log.warning("sec_edgar.eightk_text_failed", ticker=ticker, error=str(exc))

    return documents


def _fetch_all_filings_sync(ticker: str, max_items: int) -> list[SourceDocument]:
    """Synchronous implementation executed inside run_in_executor.

    Fetches up to max_items filings across 10-K, 10-Q, 8-K forms and
    extracts named sections. Sleeps between requests to respect SEC rate limit.
    """
    import edgar  # imported here to keep the top-level namespace clean

    try:
        company = edgar.Company(ticker)
    except Exception as exc:
        raise LookupError(f"ticker not found on EDGAR: {ticker}") from exc

    # Verify the company resolved — edgartools returns None cik when not found.
    if getattr(company, "cik", None) is None:
        raise LookupError(f"ticker not found on EDGAR: {ticker}")

    documents: list[SourceDocument] = []
    fetched_filings = 0

    # Distribute budget proportionally across forms: ~40% 10-K, 40% 10-Q, 20% 8-K
    k_budget = max(1, round(max_items * 0.4))
    q_budget = max(1, round(max_items * 0.4))
    k_budget = max(1, min(k_budget, max_items - fetched_filings))

    for form, budget, extractor in [
        ("10-K", k_budget, _extract_tenk_documents),
        ("10-Q", q_budget, _extract_tenq_documents),
        ("8-K", max(1, max_items - k_budget - q_budget), _extract_eightk_documents),
    ]:
        if fetched_filings >= max_items:
            break
        remaining = min(budget, max_items - fetched_filings)
        if remaining <= 0:
            continue

        try:
            filings_list = company.get_filings(form=form).latest(n=remaining)
        except Exception as exc:
            log.warning("sec_edgar.get_filings_failed", ticker=ticker, form=form, error=str(exc))
            continue

        # edgartools may return a single filing object or an iterable
        if filings_list is None:
            continue
        if not hasattr(filings_list, "__iter__"):
            filings_list = [filings_list]

        for filing in filings_list:
            if fetched_filings >= max_items:
                break
            import time

            time.sleep(_SEC_RATE_LIMIT_SLEEP)
            try:
                docs = extractor(filing, ticker)
                documents.extend(docs)
                fetched_filings += 1
                log.info(
                    "sec_edgar.filing_fetched",
                    ticker=ticker,
                    form=form,
                    docs=len(docs),
                    filing_date=_filing_date_str(filing),
                )
            except Exception as exc:
                log.warning(
                    "sec_edgar.filing_extract_failed", ticker=ticker, form=form, error=str(exc)
                )

    return documents


class SecEdgarSource(DataSource):
    """Data source backed by the SEC EDGAR filing API via edgartools.

    Fetches 10-K, 10-Q, and 8-K filings for US-listed tickers. Each filing
    is split into named sections (Business, Risk Factors, MD&A, etc.) and
    returned as individual SourceDocument objects.

    All I/O is sync (edgartools is sync) and is executed in a thread-pool
    executor to avoid blocking the event loop. fetch() never raises — all
    errors are surfaced via DataSourceResult.error.
    """

    source_type = SourceType.SEC_EDGAR

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        """Fetch SEC EDGAR filings for the given ticker.

        Returns:
            DataSourceResult with documents list and optional error string.
        """
        ticker = query.canonical_ticker.upper()
        loop = asyncio.get_event_loop()

        try:
            documents = await loop.run_in_executor(
                None,
                _fetch_all_filings_sync,
                ticker,
                query.max_items,
            )
        except LookupError as exc:
            error_msg = str(exc)
            log.warning("sec_edgar.ticker_not_found", ticker=ticker, error=error_msg)
            return DataSourceResult(
                source_type=SourceType.SEC_EDGAR,
                canonical_ticker=ticker,
                documents=[],
                error=error_msg,
            )
        except Exception as exc:
            error_msg = f"sec_edgar fetch failed for {ticker}: {exc}"
            log.error("sec_edgar.fetch_error", ticker=ticker, error=str(exc))
            return DataSourceResult(
                source_type=SourceType.SEC_EDGAR,
                canonical_ticker=ticker,
                documents=[],
                error=error_msg,
            )

        log.info("sec_edgar.fetch_complete", ticker=ticker, document_count=len(documents))
        return DataSourceResult(
            source_type=SourceType.SEC_EDGAR,
            canonical_ticker=ticker,
            documents=documents,
        )
