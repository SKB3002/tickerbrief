"""API-level Pydantic schemas for LLM request, response, and provider metadata.

Re-exports LLMRequest and LLMResponse from the services layer so API routers
and controllers import from a single, stable schema location rather than
reaching into the services package directly.

Also defines LLMProviderInfo for provider introspection endpoints.
"""

from pydantic import BaseModel

from app.services.llm.base import LLMRequest, LLMResponse

__all__ = [
    "LLMRequest",
    "LLMResponse",
    "LLMProviderInfo",
]


class LLMProviderInfo(BaseModel):
    """Metadata about an LLM provider as returned by introspection endpoints."""

    provider: str
    model: str
    is_available: bool
