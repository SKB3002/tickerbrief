"""Unit tests for app.services.llm.exceptions.

Covers:
  - LLMRateLimitError stores retry_after and is an Exception subclass.
  - LLMResponseParseError is a subclass of LLMError.
"""


def test_rate_limit_error_has_retry_after() -> None:
    from app.services.llm.exceptions import LLMRateLimitError

    err = LLMRateLimitError("too many requests", retry_after=5.0)
    assert err.retry_after == 5.0
    assert isinstance(err, Exception)


def test_rate_limit_error_retry_after_none_by_default() -> None:
    from app.services.llm.exceptions import LLMRateLimitError

    err = LLMRateLimitError("too many requests")
    assert err.retry_after is None


def test_parse_error_is_llm_error() -> None:
    from app.services.llm.exceptions import LLMError, LLMResponseParseError

    assert issubclass(LLMResponseParseError, LLMError)
