"""LLM service layer public API.

Callers import from here. Nothing outside this package needs to import
from the concrete provider modules or the base class directly.

Exported:
  get_llm_service   — factory function; returns a singleton LLMService
  LLMRequest        — input schema for all LLM calls
  LLMResponse       — output schema from all LLM calls
  LLMError          — base exception; catch this to handle any LLM failure
  LLMRateLimitError — HTTP 429; has optional retry_after attribute
  LLMTimeoutError   — call exceeded timeout_seconds
  LLMResponseParseError — JSON/schema validation failed; not retried
"""

from app.services.llm.base import LLMRequest, LLMResponse
from app.services.llm.exceptions import (
    LLMError,
    LLMRateLimitError,
    LLMResponseParseError,
    LLMTimeoutError,
)
from app.services.llm.factory import get_llm_service

__all__ = [
    "get_llm_service",
    "LLMRequest",
    "LLMResponse",
    "LLMError",
    "LLMRateLimitError",
    "LLMTimeoutError",
    "LLMResponseParseError",
]
