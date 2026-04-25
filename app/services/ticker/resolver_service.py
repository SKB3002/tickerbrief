"""Ticker resolver service for the Equity Research Agent.

Responsibilities:
  1. Map a user-supplied string (symbol or company name) to a canonical ticker.
  2. Apply a three-stage resolution strategy: DB → alias YAML → yfinance.
  3. Return a typed ResolvedTicker with market classification and confidence score.
  4. Cache the alias YAML in a module-level dict so it is only loaded once.
"""

import asyncio
from pathlib import Path
from typing import Any

import structlog
import yaml
from pydantic import BaseModel

from app.core.database import Database
from app.services.data_sources.base import Market

log = structlog.stdlib.get_logger()

# Module-level alias cache — populated on first call to resolve_ticker.
_alias_cache: dict[str, str] | None = None

_ALIAS_YAML_PATH = Path(__file__).parent.parent.parent.parent / "configs" / "ticker_aliases.yaml"


# ------------------------------------------------------------------
# Output model
# ------------------------------------------------------------------


class ResolvedTicker(BaseModel):
    """Result of a ticker resolution attempt."""

    input_str: str
    canonical_ticker: str
    market: Market
    company_name: str | None = None
    confidence: float = 1.0


# ------------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------------


def _detect_market(canonical_ticker: str) -> Market:
    """Infer the equity market from the ticker suffix.

    Rules:
      - Suffix .NS or .BO → Indian market (NSE / BSE)
      - Suffix .L → UK market (London Stock Exchange)
      - No suffix → US market (NYSE / NASDAQ)
    """
    upper = canonical_ticker.upper()
    if upper.endswith(".NS") or upper.endswith(".BO"):
        return Market.IN
    if upper.endswith(".L"):
        return Market.UK
    return Market.US


def _load_aliases() -> dict[str, str]:
    """Load and return the alias map from configs/ticker_aliases.yaml.

    Returns an empty dict if the file is missing or unparseable so that
    resolution can fall through to the yfinance stage without crashing.
    """
    global _alias_cache
    if _alias_cache is not None:
        return _alias_cache

    try:
        with open(_ALIAS_YAML_PATH, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        _alias_cache = data.get("aliases", {}) if isinstance(data, dict) else {}
    except FileNotFoundError:
        log.warning("ticker_aliases_yaml_missing", path=str(_ALIAS_YAML_PATH))
        _alias_cache = {}
    except Exception:
        log.exception("ticker_aliases_yaml_load_failed", path=str(_ALIAS_YAML_PATH))
        _alias_cache = {}

    return _alias_cache


def _fetch_yfinance_info(ticker_str: str) -> dict[str, Any]:
    """Synchronous yfinance call — intended to run inside an executor."""
    import yfinance as yf  # noqa: PLC0415 — import inside executor fn for clarity

    info: dict[str, Any] = yf.Ticker(ticker_str).info
    return info


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------


async def resolve_ticker(input_str: str) -> ResolvedTicker:
    """Resolve a user-supplied ticker symbol or company name to a ResolvedTicker.

    Resolution strategy (applied in order):
      1. DB lookup: canonical_ticker or company_name ILIKE :input
      2. Alias map lookup: configs/ticker_aliases.yaml (loaded once, cached)
      3. yfinance.Ticker(input_str).info — checked for a valid longName
         (runs in an executor to avoid blocking the event loop)
      4. Raises ValueError if all strategies fail.

    Args:
        input_str: Raw user input, e.g. "NVDA", "nvidia", "Tata Motors".

    Returns:
        ResolvedTicker with canonical_ticker, market, company_name, and confidence.

    Raises:
        ValueError: When no strategy can resolve the input.
    """
    # ------------------------------------------------------------------
    # Stage 1 — Database lookup
    # ------------------------------------------------------------------
    try:
        db = Database.get_instance()
        row = await db.query_one(
            """
            SELECT canonical_ticker, market, company_name
            FROM tickers
            WHERE canonical_ticker ILIKE :input
               OR company_name     ILIKE :input
            LIMIT 1
            """,
            {"input": input_str},
        )
        if row is not None:
            resolved = ResolvedTicker(
                input_str=input_str,
                canonical_ticker=row["canonical_ticker"],
                market=Market(row["market"]),
                company_name=row.get("company_name"),
                confidence=1.0,
            )
            log.info(
                "ticker_resolved",
                input_str=input_str,
                canonical_ticker=resolved.canonical_ticker,
                market=resolved.market,
                confidence=resolved.confidence,
                source="db",
            )
            return resolved
    except Exception:
        log.exception("ticker_db_lookup_failed", input_str=input_str)
        # Fall through to alias map — do not let a DB error prevent resolution.

    # ------------------------------------------------------------------
    # Stage 2 — Alias YAML lookup
    # ------------------------------------------------------------------
    aliases = _load_aliases()
    alias_key = input_str.lower().strip()
    if alias_key in aliases:
        canonical = aliases[alias_key]
        market = _detect_market(canonical)
        resolved = ResolvedTicker(
            input_str=input_str,
            canonical_ticker=canonical,
            market=market,
            confidence=1.0,
        )
        log.info(
            "ticker_resolved",
            input_str=input_str,
            canonical_ticker=resolved.canonical_ticker,
            market=resolved.market,
            confidence=resolved.confidence,
            source="alias",
        )
        return resolved

    # ------------------------------------------------------------------
    # Stage 3 — yfinance (sync library, run in thread executor)
    # ------------------------------------------------------------------
    try:
        loop = asyncio.get_event_loop()
        info = await loop.run_in_executor(None, _fetch_yfinance_info, input_str)
        long_name: str | None = info.get("longName") or info.get("shortName")
        if long_name:
            canonical = input_str.upper()
            market = _detect_market(canonical)
            resolved = ResolvedTicker(
                input_str=input_str,
                canonical_ticker=canonical,
                market=market,
                company_name=long_name,
                confidence=0.8,
            )
            log.info(
                "ticker_resolved",
                input_str=input_str,
                canonical_ticker=resolved.canonical_ticker,
                market=resolved.market,
                confidence=resolved.confidence,
                source="yfinance",
            )
            return resolved
    except Exception:
        log.exception("ticker_yfinance_lookup_failed", input_str=input_str)

    # ------------------------------------------------------------------
    # All strategies exhausted
    # ------------------------------------------------------------------
    log.warning("ticker_resolution_failed", input_str=input_str)
    raise ValueError(f"Could not resolve ticker: {input_str!r}")
