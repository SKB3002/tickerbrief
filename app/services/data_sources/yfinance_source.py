"""yfinance data source — Phase 1 implementation.

Fetches a fundamentals snapshot for any ticker supported by Yahoo Finance.
All yfinance calls are synchronous and are offloaded to a thread pool via
run_in_executor so they never block the event loop.

fetch() NEVER raises — all errors are surfaced in DataSourceResult.error.
"""

import asyncio
from datetime import date
from typing import Any

import structlog
import yfinance as yf

from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceDocument,
    SourceType,
)

log = structlog.stdlib.get_logger()

_NA = "N/A"


def _fmt_large(value: float | None) -> str:
    """Format large numbers with T/B/M suffix."""
    if value is None:
        return _NA
    if value >= 1e12:
        return f"${value / 1e12:.2f}T"
    if value >= 1e9:
        return f"${value / 1e9:.2f}B"
    if value >= 1e6:
        return f"${value / 1e6:.2f}M"
    return f"${value:,.2f}"


def _fmt_float(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return _NA
    return f"{value:.{decimals}f}"


def _get_info(ticker: str) -> dict[str, Any]:
    """Synchronous yfinance info fetch — run inside executor."""
    return yf.Ticker(ticker).info


def _build_snapshot(ticker: str, market: str, info: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Build the formatted text snapshot and raw metrics dict from yfinance info."""
    price = info.get("currentPrice") or info.get("regularMarketPrice")
    high_52 = info.get("fiftyTwoWeekHigh")
    low_52 = info.get("fiftyTwoWeekLow")
    market_cap = info.get("marketCap")
    pe = info.get("trailingPE")
    ps = info.get("priceToSalesTrailing12Months")
    revenue = info.get("totalRevenue")
    net_income = info.get("netIncomeToCommon")
    eps = info.get("trailingEps")
    sector = info.get("sector") or _NA
    industry = info.get("industry") or _NA
    today = date.today().isoformat()

    text = (
        f"Ticker: {ticker} | Market: {market} | As of: {today}\n"
        f"Price: {_fmt_large(price)} | "
        f"52wk High: {_fmt_large(high_52)} | "
        f"52wk Low: {_fmt_large(low_52)}\n"
        f"Market Cap: {_fmt_large(market_cap)} | "
        f"P/E (TTM): {_fmt_float(pe, 1)} | "
        f"P/S (TTM): {_fmt_float(ps, 1)}\n"
        f"Revenue (TTM): {_fmt_large(revenue)} | "
        f"Net Income (TTM): {_fmt_large(net_income)} | "
        f"EPS (TTM): {_fmt_float(eps)}\n"
        f"Sector: {sector} | Industry: {industry}"
    )

    metrics: dict[str, Any] = {
        "price": price,
        "52wk_high": high_52,
        "52wk_low": low_52,
        "market_cap": market_cap,
        "pe_ttm": pe,
        "ps_ttm": ps,
        "revenue_ttm": revenue,
        "net_income_ttm": net_income,
        "eps_ttm": eps,
        "sector": sector,
        "industry": industry,
    }
    return text, metrics


class YFinanceSource(DataSource):
    """Data source backed by the yfinance Python library (Yahoo Finance).

    Returns one SourceDocument with a structured fundamentals snapshot.
    Works for US (NVDA), India (RELIANCE.NS), and UK (ULVR.L) tickers via the
    same code path — Yahoo Finance normalises market suffixes automatically.
    """

    source_type = SourceType.YFINANCE

    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        ticker = query.canonical_ticker
        market = query.market.value

        try:
            loop = asyncio.get_event_loop()
            info: dict[str, Any] = await loop.run_in_executor(None, _get_info, ticker)

            if not info:
                return DataSourceResult(
                    source_type=self.source_type,
                    canonical_ticker=ticker,
                    documents=[],
                    error=f"yfinance returned empty info for {ticker}",
                )

            text, metrics = _build_snapshot(ticker, market, info)

            doc = SourceDocument(
                source_type=SourceType.YFINANCE,
                source_url=f"https://finance.yahoo.com/quote/{ticker}",
                title=f"{ticker} Fundamentals Snapshot",
                text=text,
                filing_date=date.today().isoformat(),
                section_name="fundamentals",
                metadata=metrics,
            )

            log.info("yfinance.fetch.ok", ticker=ticker, market=market)
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[doc],
            )

        except Exception as exc:
            log.warning("yfinance.fetch.error", ticker=ticker, error=str(exc))
            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
                error=str(exc),
            )
