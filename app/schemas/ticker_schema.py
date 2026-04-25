"""Pydantic schemas for ticker resolution API request and response types."""

from pydantic import BaseModel

from app.services.data_sources.base import Market


class TickerResolveRequest(BaseModel):
    """Request body for the ticker resolution endpoint."""

    input_str: str


class ResolvedTicker(BaseModel):
    """Fully resolved ticker with market classification and confidence score."""

    input_str: str
    canonical_ticker: str
    market: Market
    company_name: str | None = None
    confidence: float = 1.0


class TickerInfo(BaseModel):
    """Stored ticker metadata from the tickers table."""

    canonical_ticker: str
    market: Market
    company_name: str | None = None
    sector: str | None = None
