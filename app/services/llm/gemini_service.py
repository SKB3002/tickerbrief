"""Gemini 2.0 Flash LLM provider implementation via `google-generativeai` SDK.

Uses gemini-2.0-flash-exp by default. Structured output is produced by
requesting a JSON response MIME type and parsing into the caller-supplied
Pydantic model. All provider-specific exceptions are translated to the shared
LLM exception hierarchy before surfacing to callers.

Responsibilities:
  1. Implement _generate_impl and _generate_structured_impl for the Gemini API.
  2. Map google-generativeai SDK exceptions to LLMError subclasses.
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

_DEFAULT_MODEL = "gemini-2.0-flash-exp"


# ------------------------------------------------------------------
# Error mapper
# ------------------------------------------------------------------


def _map_gemini_error(exc: Exception) -> LLMError | None:
    """Translate google-generativeai SDK exceptions to the shared LLM hierarchy.

    Returns None if the exception is not a known Gemini SDK type.
    """
    exc_module = type(exc).__module__ or ""

    # google.api_core exceptions are the standard transport-level errors.
    try:
        from google.api_core import exceptions as gapi_exc  # type: ignore[import]

        if isinstance(exc, gapi_exc.ResourceExhausted):
            retry_after: float | None = None
            try:
                detail = exc.errors[0] if exc.errors else {}
                retry_after = float(detail.get("retryDelay", {}).get("seconds", 0)) or None
            except Exception:  # noqa: BLE001
                pass
            return LLMRateLimitError(str(exc), retry_after=retry_after)

        if isinstance(exc, gapi_exc.DeadlineExceeded):
            return LLMTimeoutError(str(exc))

        if isinstance(exc, gapi_exc.ServiceUnavailable):
            return LLMTimeoutError(str(exc))

        if isinstance(exc, gapi_exc.GoogleAPICallError):
            return LLMError(str(exc))
    except ImportError:
        pass

    # Fallback: check module path string for google generativeai errors.
    if "google" in exc_module and "429" in str(exc):
        return LLMRateLimitError(str(exc))

    if "google" in exc_module and ("timeout" in str(exc).lower() or "deadline" in str(exc).lower()):
        return LLMTimeoutError(str(exc))

    return None


# ------------------------------------------------------------------
# Service
# ------------------------------------------------------------------


class GeminiService(LLMService):
    """LLM service backed by the Google Gemini API.

    The generativeai client is configured once at instantiation time and
    reused across all requests (no network calls in __init__).
    """

    def __init__(self, model: str = _DEFAULT_MODEL) -> None:
        import google.generativeai as genai  # type: ignore[import]

        self._model_id = model
        genai.configure(api_key=settings.gemini_api_key)
        self._client = genai.GenerativeModel(model_name=model)

    def _model_name(self) -> str:
        return self._model_id

    # ------------------------------------------------------------------
    # Impl methods (wrapped by base class template methods)
    # ------------------------------------------------------------------

    @llm_retry(error_mapper=_map_gemini_error)
    async def _generate_impl(self, request: LLMRequest) -> LLMResponse:
        """Call the Gemini API for free-form text generation."""
        import asyncio
        import google.generativeai as genai  # type: ignore[import]

        generation_config = genai.types.GenerationConfig(
            temperature=request.temperature,
            max_output_tokens=request.max_tokens,
        )

        contents = _build_contents(request)

        response = await asyncio.wait_for(
            self._client.generate_content_async(
                contents,
                generation_config=generation_config,
            ),
            timeout=request.timeout_seconds,
        )

        text = response.text or ""
        input_tokens = 0
        output_tokens = 0
        try:
            usage = response.usage_metadata
            input_tokens = usage.prompt_token_count or 0
            output_tokens = usage.candidates_token_count or 0
        except Exception:  # noqa: BLE001
            pass

        return LLMResponse(
            content=text,
            model=self._model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

    @llm_retry(error_mapper=_map_gemini_error)
    async def _generate_structured_impl(
        self, request: LLMRequest, response_model: type[T]
    ) -> T:
        """Call the Gemini API requesting JSON output and parse into response_model."""
        import asyncio
        import google.generativeai as genai  # type: ignore[import]

        generation_config = genai.types.GenerationConfig(
            temperature=request.temperature,
            max_output_tokens=request.max_tokens,
            response_mime_type="application/json",
        )

        contents = _build_contents(request)

        response = await asyncio.wait_for(
            self._client.generate_content_async(
                contents,
                generation_config=generation_config,
            ),
            timeout=request.timeout_seconds,
        )

        raw_content = response.text or ""

        try:
            data = json.loads(raw_content)
            return response_model.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as parse_exc:
            log.warning(
                "llm_parse_failed",
                provider="gemini",
                model=self._model_id,
                error=str(parse_exc),
            )
            raise LLMResponseParseError(
                f"Failed to parse Gemini response into {response_model.__name__}: {parse_exc}"
            ) from parse_exc


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------


def _build_contents(request: LLMRequest) -> list[str] | str:
    """Construct the contents payload for the Gemini API.

    Gemini accepts a list of parts. System prompt is prepended as a separate
    turn if present; the SDK handles multi-turn via GenerativeModel.
    """
    if request.system_prompt:
        return [request.system_prompt, request.user_prompt]
    return request.user_prompt
