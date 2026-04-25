"""Groq LLM provider implementation via the official `groq` Python SDK.

Uses the llama-3.3-70b-versatile model by default with JSON mode for
structured output. All provider-specific exceptions are translated to the
shared LLM exception hierarchy before surfacing to callers.

Responsibilities:
  1. Implement _generate_impl and _generate_structured_impl for the Groq API.
  2. Map Groq SDK exceptions to LLMError subclasses via _map_groq_error.
  3. Apply @llm_retry on both impl methods for resilient retries.
  4. Raise LLMResponseParseError on JSON/schema validation failure (not retried).
"""

import json
from typing import TypeVar

import structlog
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.services.llm.base import LLMRequest, LLMResponse, LLMService
from app.services.llm.exceptions import (
    LLMError,
    LLMRateLimitError,
    LLMResponseParseError,
    LLMTimeoutError,
)
from app.services.llm.retry import llm_retry

log = structlog.stdlib.get_logger()

T = TypeVar("T", bound=BaseModel)

_DEFAULT_MODEL = "llama-3.3-70b-versatile"


# ------------------------------------------------------------------
# Error mapper
# ------------------------------------------------------------------


def _map_groq_error(exc: Exception) -> LLMError | None:
    """Translate Groq SDK exceptions to the shared LLM exception hierarchy.

    Returns None if the exception is not a known Groq SDK type, in which case
    the retry decorator lets it propagate unchanged.
    """
    try:
        import groq as groq_sdk  # type: ignore[import]
    except ImportError:
        return None

    if isinstance(exc, groq_sdk.RateLimitError):
        retry_after: float | None = None
        # Groq embeds retry-after in the response headers on the exception object.
        try:
            header_val = exc.response.headers.get("retry-after")
            if header_val is not None:
                retry_after = float(header_val)
        except Exception:  # noqa: BLE001
            pass
        return LLMRateLimitError(str(exc), retry_after=retry_after)

    if isinstance(exc, groq_sdk.APITimeoutError):
        return LLMTimeoutError(str(exc))

    if isinstance(exc, groq_sdk.APIConnectionError):
        return LLMTimeoutError(str(exc))

    if isinstance(exc, groq_sdk.APIStatusError):
        if exc.status_code == 429:
            return LLMRateLimitError(str(exc))
        return LLMError(str(exc))

    if isinstance(exc, groq_sdk.GroqError):
        return LLMError(str(exc))

    return None


# ------------------------------------------------------------------
# Service
# ------------------------------------------------------------------


class GroqService(LLMService):
    """LLM service backed by the Groq inference API.

    The AsyncGroq client is created once at instantiation time and reused
    across all requests (no network calls in __init__).
    """

    def __init__(self, model: str = _DEFAULT_MODEL) -> None:
        import groq as groq_sdk  # type: ignore[import]

        self._model = model
        self._client = groq_sdk.AsyncGroq(api_key=settings.groq_api_key)

    def _model_name(self) -> str:
        return self._model

    # ------------------------------------------------------------------
    # Impl methods (wrapped by base class template methods)
    # ------------------------------------------------------------------

    @llm_retry(error_mapper=_map_groq_error)
    async def _generate_impl(self, request: LLMRequest) -> LLMResponse:
        """Call the Groq chat completions API for free-form generation."""
        import asyncio

        messages = _build_messages(request)

        completion = await asyncio.wait_for(
            self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
            ),
            timeout=request.timeout_seconds,
        )

        choice = completion.choices[0]
        usage = completion.usage

        return LLMResponse(
            content=choice.message.content or "",
            model=completion.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )

    @llm_retry(error_mapper=_map_groq_error)
    async def _generate_structured_impl(
        self, request: LLMRequest, response_model: type[T]
    ) -> T:
        """Call the Groq API with JSON mode and parse the result into response_model."""
        import asyncio

        messages = _build_messages(request)

        completion = await asyncio.wait_for(
            self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                response_format={"type": "json_object"},
            ),
            timeout=request.timeout_seconds,
        )

        raw_content = completion.choices[0].message.content or ""

        try:
            data = json.loads(raw_content)
            return response_model.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as parse_exc:
            log.warning(
                "llm_parse_failed",
                provider="groq",
                model=self._model,
                error=str(parse_exc),
            )
            raise LLMResponseParseError(
                f"Failed to parse Groq response into {response_model.__name__}: {parse_exc}"
            ) from parse_exc


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------


def _build_messages(request: LLMRequest) -> list[dict]:
    """Construct the messages list for the Groq chat completions API."""
    messages: list[dict] = []
    if request.system_prompt:
        messages.append({"role": "system", "content": request.system_prompt})
    messages.append({"role": "user", "content": request.user_prompt})
    return messages
