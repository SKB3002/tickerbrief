"""Reusable async retry decorator for LLM service calls.

Provides exponential backoff with jitter for transient provider errors.
Only retries on errors that are worth retrying:
  - LLMRateLimitError  (HTTP 429 — wait and try again)
  - LLMTimeoutError    (network timeout — may succeed on next attempt)
  - asyncio.TimeoutError (same semantics as above)

Does NOT retry on:
  - LLMResponseParseError  (bad response structure won't improve on retry)
  - LLMError               (generic base — callers expect immediate failure)

Usage::

    @llm_retry(error_mapper=_map_groq_error)
    async def _generate_impl(self, request: LLMRequest) -> LLMResponse:
        ...
"""

import asyncio
import functools
import random
from collections.abc import Callable
from typing import Any, TypeVar

import structlog

from app.services.llm.exceptions import (
    LLMError,
    LLMRateLimitError,
    LLMResponseParseError,
    LLMTimeoutError,
)

log = structlog.stdlib.get_logger()

_RETRYABLE = (LLMRateLimitError, LLMTimeoutError, asyncio.TimeoutError)
_NOT_RETRYABLE = (LLMResponseParseError,)

_MAX_DELAY_SECONDS: float = 60.0
_JITTER_FACTOR: float = 0.25  # add 0–25% random jitter to computed delay

F = TypeVar("F")


def llm_retry(
    error_mapper: Callable[[Exception], LLMError | None] | None = None,
    max_retries: int = 3,
    base_delay: float = 1.0,
) -> Callable[[Any], Any]:
    """Return a decorator that retries the wrapped async function on transient LLM errors.

    Args:
        error_mapper: Optional function that converts provider SDK exceptions into
                      LLMError subclasses. Called before the retry decision.
                      Return None to leave the exception unmapped (it re-raises).
        max_retries:  Maximum number of retry attempts after the first failure.
                      Total calls = max_retries + 1.
        base_delay:   Initial backoff delay in seconds. Doubles each attempt.
    """

    def decorator(func: Any) -> Any:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exc: Exception | None = None

            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    mapped = _map_exception(exc, error_mapper)

                    # Non-retryable: raise immediately.
                    if isinstance(mapped, _NOT_RETRYABLE):
                        raise mapped from exc
                    if isinstance(mapped, LLMError) and not isinstance(mapped, _RETRYABLE):
                        raise mapped from exc

                    # Not a known LLM error and no mapper produced one — let it propagate.
                    if not isinstance(mapped, _RETRYABLE):
                        raise

                    last_exc = mapped
                    if attempt == max_retries:
                        break

                    delay = _compute_delay(mapped, attempt, base_delay)
                    log.warning(
                        "llm_retrying",
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        delay=round(delay, 2),
                        error_type=type(mapped).__name__,
                    )
                    await asyncio.sleep(delay)

            assert last_exc is not None  # always set when we exit the loop
            raise last_exc

        return wrapper

    return decorator


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------


def _map_exception(
    exc: Exception,
    error_mapper: Callable[[Exception], LLMError | None] | None,
) -> Exception:
    """Apply error_mapper if provided; return the original exc if mapper returns None."""
    if error_mapper is not None:
        mapped = error_mapper(exc)
        if mapped is not None:
            return mapped
    return exc


def _compute_delay(exc: Exception, attempt: int, base_delay: float) -> float:
    """Return the next backoff delay in seconds, capped at _MAX_DELAY_SECONDS."""
    if isinstance(exc, LLMRateLimitError) and exc.retry_after is not None:
        delay = exc.retry_after
    else:
        delay = base_delay * (2**attempt)

    jitter = delay * _JITTER_FACTOR * random.random()  # noqa: S311
    return min(delay + jitter, _MAX_DELAY_SECONDS)
