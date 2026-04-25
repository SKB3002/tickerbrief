"""Data source Pydantic schemas — API-level re-exports.

Re-exports the canonical Pydantic models from the data source service layer
for use in FastAPI request/response contracts. Routers and controllers import
from here; they never import from app.services.data_sources directly.

Exported:
  DataSourceQuery   — input schema for fetch calls
  DataSourceResult  — output schema from fetch calls
  SourceDocument    — a single document returned by a source
  Market            — geographic/regulatory market enum
  SourceType        — data source identifier enum
"""

from app.services.data_sources.base import (
    DataSourceQuery,
    DataSourceResult,
    Market,
    SourceDocument,
    SourceType,
)

__all__ = [
    "DataSourceQuery",
    "DataSourceResult",
    "SourceDocument",
    "Market",
    "SourceType",
]
