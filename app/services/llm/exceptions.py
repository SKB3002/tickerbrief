"""Custom exceptions for the LLM service layer.

All LLM provider errors are translated into this hierarchy so callers
only need to catch a single base class or one of the typed subclasses.
Concrete strategies raise from here; callers never see provider-specific
SDK exceptions.
"""


class LLMError(Exception):
    """Base LLM error. Raised for generic, non-retryable provider failures."""


class LLMRateLimitError(LLMError):
    """HTTP 429 — the provider is rate-limiting this client.

    Attributes:
        retry_after: Suggested wait time in seconds provided by the provider
                     response headers, or None if not available.
    """

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class LLMTimeoutError(LLMError):
    """The LLM call exceeded the configured timeout_seconds."""


class LLMResponseParseError(LLMError):
    """JSON decoding or Pydantic schema validation failed on the provider response.

    This error is NOT retried — a malformed response on a second attempt will
    produce the same result. Callers should treat it as a fatal call failure.
    """
