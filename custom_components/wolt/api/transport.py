"""HTTP plumbing shared by the auth and API clients."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import aiohttp

from .exceptions import (
    WoltApiError,
    WoltAuthError,
    WoltConnectionError,
    WoltParseError,
    WoltRateLimitedError,
)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)

# Headers the Wolt web endpoints expect on every request.
CLIENT_HEADERS: Mapping[str, str] = {
    "Accept": "application/json",
    "platform": "Web",
    "client-version": "1.16.170",
    "app-language": "en",
}


def _retry_after(response: aiohttp.ClientResponse) -> float | None:
    try:
        return float(response.headers["Retry-After"])
    except (KeyError, ValueError):
        return None


async def async_request_json(
    session: aiohttp.ClientSession,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    params: Mapping[str, str] | None = None,
    data: Mapping[str, str] | None = None,
) -> Any:
    """Send a request and return the decoded JSON body (None for empty bodies).

    Raises:
        WoltAuthError: on HTTP 401.
        WoltRateLimitedError: on HTTP 429.
        WoltApiError: on any other non-2xx status.
        WoltConnectionError: on network errors and timeouts.
        WoltParseError: when the body is not valid JSON.
    """
    try:
        async with session.request(
            method,
            url,
            headers={**CLIENT_HEADERS, **(headers or {})},
            params=params,
            data=data,
            timeout=REQUEST_TIMEOUT,
        ) as response:
            if response.status == 401:
                raise WoltAuthError("Unauthorized")
            if response.status == 429:
                raise WoltRateLimitedError(_retry_after(response))
            if response.status >= 400:
                raise WoltApiError(response.status)
            if response.status == 204:
                return None
            return await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise WoltConnectionError(str(err) or type(err).__name__) from err
    except ValueError as err:  # json.JSONDecodeError
        raise WoltParseError("Response is not valid JSON") from err
