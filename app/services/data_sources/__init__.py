"""Data source service layer public API.

Callers import from here. Nothing outside this package needs to import
from the concrete source modules or the base class directly.

Exported:
  get_sources_for_market  — returns ordered list of sources for a market
  get_source              — returns a singleton DataSource for a SourceType
  Market                  — geographic/regulatory market enum
  SourceType              — data source identifier enum
  DataSourceQuery         — input schema for all fetch calls
  DataSourceResult        — output schema from all fetch calls
  SourceDocument          — a single document returned by a source
  DataSourceError         — base exception; catch to handle any source failure
"""

from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    Market,
    SourceDocument,
    SourceType,
)
from app.services.data_sources.exceptions import DataSourceError
from app.services.data_sources.factory import get_source, get_sources_for_market

__all__ = [
    "get_sources_for_market",
    "get_source",
    "Market",
    "SourceType",
    "DataSourceQuery",
    "DataSourceResult",
    "SourceDocument",
    "DataSourceError",
    "DataSource",
]
