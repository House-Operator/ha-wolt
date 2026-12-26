"""Tests for the shared HTTP plumbing."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wolt.api import (
    WoltApiError,
    WoltAuthError,
    WoltConnectionError,
    WoltError,
    WoltParseError,
    WoltRateLimitedError,
)
from custom_components.wolt.api.transport import CLIENT_HEADERS, async_request_json

URL = "https://example.invalid/resource"


@pytest.fixture
def session(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> aiohttp.ClientSession:
    """A session routed through the mocker (the mocker must exist first)."""
    return async_get_clientsession(hass)


async def test_returns_decoded_json(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(URL, json={"ok": True})

    assert await async_request_json(session, "GET", URL) == {"ok": True}


async def test_json_with_wrong_content_type_is_still_decoded(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(URL, text='{"ok": true}', headers={"Content-Type": "text/plain"})

    assert await async_request_json(session, "GET", URL) == {"ok": True}


async def test_no_content_returns_none(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(URL, status=204)

    assert await async_request_json(session, "GET", URL) is None


async def test_client_headers_are_sent_and_can_be_overridden(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(URL, json={})

    await async_request_json(session, "GET", URL, headers={"Accept": "text/html", "X-Extra": "1"})

    sent = aioclient_mock.mock_calls[0][3]
    assert sent["platform"] == CLIENT_HEADERS["platform"]
    assert sent["Accept"] == "text/html"
    assert sent["X-Extra"] == "1"


async def test_form_data_and_params_are_forwarded(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(URL, json={})

    await async_request_json(session, "POST", URL, params={"a": "1"}, data={"grant": "x"})

    _, url, data, _ = aioclient_mock.mock_calls[0]
    assert url.query == {"a": "1"}
    assert data == {"grant": "x"}


async def test_unauthorized(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(URL, status=401)

    with pytest.raises(WoltAuthError):
        await async_request_json(session, "GET", URL)


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"Retry-After": "12"}, 12.0),
        ({"Retry-After": "1.5"}, 1.5),
        ({"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, None),  # HTTP-date: not parsed
        ({}, None),
    ],
)
async def test_rate_limited_carries_retry_after(
    session: aiohttp.ClientSession,
    aioclient_mock: AiohttpClientMocker,
    headers: dict[str, str],
    expected: float | None,
) -> None:
    aioclient_mock.get(URL, status=429, headers=headers)

    with pytest.raises(WoltRateLimitedError) as err:
        await async_request_json(session, "GET", URL)

    assert err.value.retry_after == expected
    assert err.value.status == 429
    assert isinstance(err.value, WoltApiError)


@pytest.mark.parametrize("status", [400, 403, 404, 500, 503])
async def test_other_error_statuses(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker, status: int
) -> None:
    aioclient_mock.get(URL, status=status)

    with pytest.raises(WoltApiError) as err:
        await async_request_json(session, "GET", URL)

    assert err.value.status == status
    assert str(status) in str(err.value)


@pytest.mark.parametrize("exc", [aiohttp.ClientConnectionError, aiohttp.ClientPayloadError])
async def test_network_errors_become_connection_errors(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker, exc: type[Exception]
) -> None:
    aioclient_mock.get(URL, exc=exc("boom"))

    with pytest.raises(WoltConnectionError, match="boom"):
        await async_request_json(session, "GET", URL)


async def test_timeout_without_message_is_named(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(URL, exc=TimeoutError)

    with pytest.raises(WoltConnectionError, match="TimeoutError"):
        await async_request_json(session, "GET", URL)


async def test_invalid_json_is_a_parse_error(
    session: aiohttp.ClientSession, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(URL, text="<html>maintenance</html>")

    with pytest.raises(WoltParseError):
        await async_request_json(session, "GET", URL)


def test_error_hierarchy() -> None:
    for err in (WoltApiError(500), WoltAuthError(), WoltConnectionError(), WoltParseError()):
        assert isinstance(err, WoltError)
    assert str(WoltApiError(418, "teapot")) == "HTTP 418: teapot"
