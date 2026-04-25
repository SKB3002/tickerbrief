"""Custom exceptions for the data source service layer.

All data source provider errors are translated into this hierarchy so callers
only need to catch a single base class or one of the typed subclasses.
Concrete strategies raise from here; callers never see provider-specific
SDK exceptions.
"""


class DataSourceError(Exception):
    """Base data source error. Raised for generic, non-retryable fetch failures."""


class DataSourceRateLimitError(DataSourceError):
    """HTTP 429 — the provider is rate-limiting this client.

    Attributes:
        retry_after: Suggested wait time in seconds, or None if not available.
    """

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class DataSourceNotAvailableError(DataSourceError):
    """The data source is temporarily or permanently unavailable.

    Examples: network timeout, provider outage, missing API key.
    """


class DataSourceParseError(DataSourceError):
    """Parsing or deserializing the provider response failed.

    This is NOT retried — a malformed response on a second attempt will
    produce the same result. Callers should treat it as a fatal fetch failure.
    """
