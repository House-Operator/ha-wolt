"""Token handling: refresh against Wolt's auth service and keep tokens current."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import aiohttp

from .exceptions import WoltApiError, WoltAuthError, WoltParseError
from .transport import async_request_json

AUTH_URL = "https://authentication.wolt.com/v1/wauth2/access_token"

# Refresh this many seconds before the access token actually expires.
REFRESH_MARGIN = 60.0

# The auth service answers these when the refresh token is unknown or revoked.
_REJECTED_STATUSES = frozenset({400, 401, 403, 404})


@dataclass(frozen=True, slots=True)
class Tokens:
    """An access/refresh token pair. `expires_at` is a Unix timestamp."""

    access_token: str
    refresh_token: str
    expires_at: float

    def expires_within(self, seconds: float, now: float) -> bool:
        """Return True if the access token expires within `seconds` of `now`."""
        return self.expires_at - now <= seconds

    def as_dict(self) -> dict[str, Any]:
        """Serialize for storage."""
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Tokens:
        """Deserialize from `as_dict` output."""
        return cls(
            access_token=str(data["access_token"]),
            refresh_token=str(data["refresh_token"]),
            expires_at=float(data["expires_at"]),
        )


class TokenStore(Protocol):
    """Persists rotated tokens so they survive restarts."""

    async def async_save(self, tokens: Tokens) -> None:
        """Save the latest tokens."""


class WoltAuth:
    """Exchanges a refresh token for fresh tokens."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._session = session
        self._clock = clock

    async def async_refresh(self, refresh_token: str) -> Tokens:
        """Return new tokens for `refresh_token`.

        The server may rotate the refresh token. When it does not send a new one,
        the old one stays valid and is kept.

        Raises:
            WoltAuthError: if the refresh token is rejected.
        """
        try:
            data = await async_request_json(
                self._session,
                "POST",
                AUTH_URL,
                data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            )
        except WoltApiError as err:
            if err.status in _REJECTED_STATUSES:
                raise WoltAuthError("Refresh token rejected") from err
            raise

        try:
            return Tokens(
                access_token=data["access_token"],
                refresh_token=data.get("refresh_token") or refresh_token,
                expires_at=self._clock() + float(data["expires_in"]),
            )
        except (KeyError, TypeError, ValueError) as err:
            raise WoltParseError("Unexpected token response") from err


class TokenManager:
    """Hands out a valid access token, refreshing and persisting when needed.

    A lock serializes refreshes so concurrent requests never use the same
    refresh token twice, which matters because the server may rotate it.
    """

    def __init__(
        self,
        auth: WoltAuth,
        tokens: Tokens,
        store: TokenStore | None = None,
        *,
        refresh_margin: float = REFRESH_MARGIN,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._auth = auth
        self._tokens = tokens
        self._store = store
        self._margin = refresh_margin
        self._clock = clock
        self._lock = asyncio.Lock()

    @property
    def tokens(self) -> Tokens:
        """The current tokens."""
        return self._tokens

    async def async_get_access_token(self) -> str:
        """Return an access token that is valid for at least the refresh margin."""
        async with self._lock:
            if self._tokens.expires_within(self._margin, self._clock()):
                await self._async_refresh_locked()
            return self._tokens.access_token

    async def async_refresh(self, *, stale_access_token: str) -> None:
        """Refresh after the server rejected `stale_access_token`.

        Does nothing when another caller already replaced that token.
        """
        async with self._lock:
            if self._tokens.access_token != stale_access_token:
                return
            await self._async_refresh_locked()

    async def _async_refresh_locked(self) -> None:
        self._tokens = await self._auth.async_refresh(self._tokens.refresh_token)
        if self._store is not None:
            await self._store.async_save(self._tokens)
