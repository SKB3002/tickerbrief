"""Abstract base class and shared Pydantic models for the LLM service layer.

Responsibilities:
  1. Define the strategy contract (LLMService) that all concrete providers implement.
  2. Define LLMRequest and LLMResponse as the only types crossing layer boundaries.
  3. Wire Langfuse observability once in the template methods so concrete
     implementations never need to think about tracing.

Concrete providers implement _generate_impl / _generate_structured_impl.
Public callers use generate / generate_structured, which call the impl methods
and wrap every call in a Langfuse generation span.
"""

import asyncio
from abc import ABC, abstractmethod
from typing import Any, TypeVar

import structlog
from pydantic import BaseModel

log = structlog.stdlib.get_logger()

T = TypeVar("T", bound=BaseModel)


# ------------------------------------------------------------------
# Shared data contracts
# ------------------------------------------------------------------


class LLMRequest(BaseModel):
    """Input to any LLM provider."""

    system_prompt: str | None = None
    user_prompt: str
    temperature: float = 0.1
    max_tokens: int = 4096
    timeout_seconds: float = 60.0


class LLMResponse(BaseModel):
    """Normalized output from any LLM provider."""

    content: str
    model: str
    input_tokens: int
    output_tokens: int
    metadata: dict[str, Any] = {}


# ------------------------------------------------------------------
# Langfuse lazy singleton
# ------------------------------------------------------------------

_langfuse_client: Any = None  # lazily initialized; None = unavailable
_langfuse_init_attempted: bool = False


def _get_langfuse() -> Any:
    """Return a Langfuse client singleton, or None if unavailable."""
    global _langfuse_client, _langfuse_init_attempted  # noqa: PLW0603

    if _langfuse_init_attempted:
        return _langfuse_client

    _langfuse_init_attempted = True
    try:
        from langfuse import Langfuse  # type: ignore[import]
        from app.core.config import settings

        _langfuse_client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse_trace_failed", reason="init_error", error=str(exc))
        _langfuse_client = None

    return _langfuse_client


# ------------------------------------------------------------------
# Abstract base (strategy interface)
# ------------------------------------------------------------------


class LLMService(ABC):
    """Abstract base for all LLM providers.

    All implementations must pass the §8 Factory+Strategy PR gate defined in
    ENGINEERING_BLUEPRINT.md. Callers use `generate` and `generate_structured`;
    concrete classes implement `_generate_impl` and `_generate_structured_impl`.

    Langfuse tracing is handled here — concrete classes never import Langfuse.
    """

    # ------------------------------------------------------------------
    # Public template methods (called by callers)
    # ------------------------------------------------------------------

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Free-form text generation with automatic Langfuse tracing."""
        generation = _start_generation(
            name="generate",
            model=self._model_name(),
            request=request,
        )
        try:
            response = await self._generate_impl(request)
            _end_generation(generation, response)
            return response
        except Exception:
            _end_generation_error(generation)
            raise

    async def generate_structured(self, request: LLMRequest, response_model: type[T]) -> T:
        """JSON generation parsed into a Pydantic model, with automatic Langfuse tracing."""
        generation = _start_generation(
            name="generate_structured",
            model=self._model_name(),
            request=request,
            metadata={"response_model": response_model.__name__},
        )
        try:
            result = await self._generate_structured_impl(request, response_model)
            _end_generation_structured(generation, result)
            return result
        except Exception:
            _end_generation_error(generation)
            raise

    # ------------------------------------------------------------------
    # Abstract impl methods (implemented by concrete providers)
    # ------------------------------------------------------------------

    @abstractmethod
    async def _generate_impl(self, request: LLMRequest) -> LLMResponse:
        """Provider-specific free-form generation. Called by generate()."""

    @abstractmethod
    async def _generate_structured_impl(self, request: LLMRequest, response_model: type[T]) -> T:
        """Provider-specific structured (JSON) generation. Called by generate_structured()."""

    @abstractmethod
    def _model_name(self) -> str:
        """Return the model identifier string used by this service instance."""


# ------------------------------------------------------------------
# Langfuse tracing helpers (private)
# ------------------------------------------------------------------


def _start_generation(
    name: str,
    model: str,
    request: LLMRequest,
    metadata: dict[str, Any] | None = None,
) -> Any:
    """Start a Langfuse generation span. Returns the generation object or None."""
    lf = _get_langfuse()
    if lf is None:
        return None
    try:
        extra_meta: dict[str, Any] = {
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "timeout_seconds": request.timeout_seconds,
        }
        if metadata:
            extra_meta.update(metadata)

        input_payload: dict[str, Any] = {"user_prompt": request.user_prompt}
        if request.system_prompt:
            input_payload["system_prompt"] = request.system_prompt

        return lf.generation(
            name=name,
            model=model,
            input=input_payload,
            metadata=extra_meta,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse_trace_failed", phase="start", error=str(exc))
        return None


def _end_generation(generation: Any, response: LLMResponse) -> None:
    """End a Langfuse generation span with token usage and output."""
    if generation is None:
        return
    try:
        generation.end(
            output=response.content,
            usage={
                "input": response.input_tokens,
                "output": response.output_tokens,
            },
            metadata=response.metadata,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse_trace_failed", phase="end", error=str(exc))


def _end_generation_structured(generation: Any, result: BaseModel) -> None:
    """End a Langfuse generation span for structured output."""
    if generation is None:
        return
    try:
        generation.end(output=result.model_dump())
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse_trace_failed", phase="end_structured", error=str(exc))


def _end_generation_error(generation: Any) -> None:
    """Mark a Langfuse generation span as failed."""
    if generation is None:
        return
    try:
        generation.end(level="ERROR")
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse_trace_failed", phase="end_error", error=str(exc))
