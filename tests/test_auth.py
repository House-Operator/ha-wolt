"""Tests for token refresh and the token manager."""

from __future__ import annotations

import asyncio

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wolt.api import (
    TokenManager,
    Tokens,
    WoltApiError,
    WoltAuth,
    WoltAuthError,
    WoltConnectionError,
    WoltParseError,
)

from .conftest import REFRESH_URL, load_fixture

NOW = 1_000_000.0


async def test_refresh_returns_rotated_tokens(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, json=load_fixture("token_response.json"))
    auth = WoltAuth(async_get_clientsession(hass), clock=lambda: NOW)

    tokens = await auth.async_refresh("refresh-old")

    assert tokens == Tokens("access-new", "refresh-new", NOW + 1800)
    method, _, body, _ = aioclient_mock.mock_calls[0]
    assert method == "POST"
    assert body == {"grant_type": "refresh_token", "refresh_token": "refresh-old"}


async def test_refresh_keeps_old_token_when_not_rotated(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, json={"access_token": "a", "expires_in": 60})
    auth = WoltAuth(async_get_clientsession(hass), clock=lambda: NOW)

    assert (await auth.async_refresh("refresh-old")).refresh_token == "refresh-old"


@pytest.mark.parametrize("status", [400, 401, 403, 404])
async def test_refresh_rejected(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int
) -> None:
    aioclient_mock.post(REFRESH_URL, status=status)
    with pytest.raises(WoltAuthError):
        await WoltAuth(async_get_clientsession(hass)).async_refresh("x")


async def test_refresh_server_error_is_not_an_auth_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, status=503)
    with pytest.raises(WoltApiError) as err:
        await WoltAuth(async_get_clientsession(hass)).async_refresh("x")
    assert not isinstance(err.value, WoltAuthError)
    assert err.value.status == 503


async def test_refresh_unexpected_body(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, json={"unexpected": True})
    with pytest.raises(WoltParseError):
        await WoltAuth(async_get_clientsession(hass)).async_refresh("x")


async def test_refresh_network_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, exc=TimeoutError)
    with pytest.raises(WoltConnectionError):
        await WoltAuth(async_get_clientsession(hass)).async_refresh("x")


class _FakeAuth:
    """Stands in for WoltAuth and records the refresh tokens it was given."""

    def __init__(self) -> None:
        self.used: list[str] = []

    async def async_refresh(self, refresh_token: str) -> Tokens:
        self.used.append(refresh_token)
        await asyncio.sleep(0)
        return Tokens(f"access-{len(self.used)}", f"refresh-{len(self.used)}", NOW + 1800)


class _MemoryStore:
    def __init__(self) -> None:
        self.saved: list[Tokens] = []

    async def async_save(self, tokens: Tokens) -> None:
        self.saved.append(tokens)


def _manager(
    expires_at: float, store: _MemoryStore | None = None
) -> tuple[TokenManager, _FakeAuth]:
    auth = _FakeAuth()
    manager = TokenManager(
        auth,  # type: ignore[arg-type]
        Tokens("access-old", "refresh-old", expires_at),
        store,
        refresh_margin=60,
        clock=lambda: NOW,
    )
    return manager, auth


async def test_manager_reuses_valid_token() -> None:
    manager, auth = _manager(expires_at=NOW + 600)
    assert await manager.async_get_access_token() == "access-old"
    assert auth.used == []


async def test_manager_refreshes_expiring_token_and_persists() -> None:
    store = _MemoryStore()
    manager, auth = _manager(expires_at=NOW + 30, store=store)

    assert await manager.async_get_access_token() == "access-1"
    assert auth.used == ["refresh-old"]
    assert store.saved == [Tokens("access-1", "refresh-1", NOW + 1800)]


async def test_manager_refreshes_once_for_concurrent_callers() -> None:
    manager, auth = _manager(expires_at=NOW - 1)
    results = await asyncio.gather(*(manager.async_get_access_token() for _ in range(5)))
    assert results == ["access-1"] * 5
    assert auth.used == ["refresh-old"]


async def test_manager_skips_refresh_when_token_already_replaced() -> None:
    manager, auth = _manager(expires_at=NOW + 600)
    await manager.async_refresh(stale_access_token="some-older-token")
    assert auth.used == []


async def test_manager_refreshes_when_rejected_token_is_current() -> None:
    manager, auth = _manager(expires_at=NOW + 600)
    await manager.async_refresh(stale_access_token="access-old")
    assert auth.used == ["refresh-old"]
    assert manager.tokens.access_token == "access-1"
