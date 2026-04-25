"""Ticker resolution package for the Equity Research Agent.

Re-exports the public API so callers can write:
    from app.services.ticker import resolve_ticker, ResolvedTicker
"""

from app.services.ticker.resolver_service import ResolvedTicker, resolve_ticker

__all__ = ["resolve_ticker", "ResolvedTicker"]
