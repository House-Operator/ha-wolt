"""Exceptions raised by the Wolt API client."""

from __future__ import annotations


class WoltError(Exception):
    """Base class for all errors raised by this library."""


class WoltConnectionError(WoltError):
    """The server could not be reached or the request timed out."""


class WoltAuthError(WoltError):
    """The credentials were rejected and the user has to sign in again."""


class WoltApiError(WoltError):
    """The server answered with an unexpected HTTP status."""

    def __init__(self, status: int, message: str = "") -> None:
        super().__init__(f"HTTP {status}{f': {message}' if message else ''}")
        self.status = status


class WoltRateLimitedError(WoltApiError):
    """The server asked the client to slow down (HTTP 429)."""

    def __init__(self, retry_after: float | None = None) -> None:
        super().__init__(429, "rate limited")
        self.retry_after = retry_after


class WoltParseError(WoltError):
    """A response did not have the expected shape."""
