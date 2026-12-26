"""Tests for the API client."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.wolt.api import (
    OrderStatus,
    TokenManager,
    Tokens,
    WoltApiError,
    WoltAuth,
    WoltAuthError,
    WoltClient,
    WoltConnectionError,
    WoltParseError,
    WoltRateLimitedError,
)

from ..conftest import (
    DETAILS_URL,
    ORDERS_URL,
    PROFILE_URL,
    REFRESH_URL,
    load_fixture,
)


@pytest.fixture
async def client(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> WoltClient:
    # Depends on aioclient_mock so the mock is installed before the session is created.
    session = async_get_clientsession(hass)
    # Far-future expiry so the manager does not refresh unless a test asks it to.
    tokens = Tokens("access-old", "refresh-old", expires_at=4_000_000_000)
    return WoltClient(session, TokenManager(WoltAuth(session), tokens))


async def test_get_profile(client: WoltClient, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(PROFILE_URL, json=load_fixture("profile.json"))

    profile = await client.async_get_profile()

    assert profile.user_id == "5f0000000000000000000001"
    headers = aioclient_mock.mock_calls[0][3]
    assert headers["Authorization"] == "Bearer access-old"
    assert headers["platform"] == "Web"
    assert headers["w-wolt-session-id"]


async def test_get_orders(client: WoltClient, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_in_progress.json"))

    orders = await client.async_get_orders()

    assert [o.status for o in orders] == [OrderStatus.IN_PROGRESS, OrderStatus.DELIVERED]


async def test_get_orders_rejects_unexpected_body(
    client: WoltClient, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(ORDERS_URL, json={"not_orders": []})
    with pytest.raises(WoltParseError):
        await client.async_get_orders()


async def test_get_order_details(client: WoltClient, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(DETAILS_URL, json=load_fixture("order_details.json"))

    details = await client.async_get_order_details("6a0000000000000000000001")

    assert details.status == "ready"
    assert details.poll_after_seconds == 10
    assert aioclient_mock.mock_calls[0][1].query == {"purchases": "6a0000000000000000000001"}


async def test_get_order_details_empty(
    client: WoltClient, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(DETAILS_URL, json={"order_details": []})
    with pytest.raises(WoltParseError):
        await client.async_get_order_details("x")


async def test_unauthorized_refreshes_token_and_retries(
    client: WoltClient, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, json=load_fixture("token_response.json"))
    responses = iter(
        [
            AiohttpClientMockResponse("GET", URL(PROFILE_URL), status=401),
            AiohttpClientMockResponse("GET", URL(PROFILE_URL), json=load_fixture("profile.json")),
        ]
    )

    async def next_response(method: str, url: URL, data: object) -> AiohttpClientMockResponse:
        return next(responses)

    aioclient_mock.get(PROFILE_URL, side_effect=next_response)

    profile = await client.async_get_profile()

    assert profile.user_id
    sent = [call[3].get("Authorization") for call in aioclient_mock.mock_calls if call[0] == "GET"]
    assert sent == ["Bearer access-old", "Bearer access-new"]


async def test_second_unauthorized_raises(
    client: WoltClient, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, json=load_fixture("token_response.json"))
    aioclient_mock.get(PROFILE_URL, status=401)

    with pytest.raises(WoltAuthError):
        await client.async_get_profile()


async def test_rate_limit(client: WoltClient, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(ORDERS_URL, status=429, headers={"Retry-After": "30"})
    with pytest.raises(WoltRateLimitedError) as err:
        await client.async_get_orders()
    assert err.value.retry_after == 30


async def test_server_error(client: WoltClient, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(ORDERS_URL, status=500)
    with pytest.raises(WoltApiError) as err:
        await client.async_get_orders()
    assert err.value.status == 500


async def test_connection_error(client: WoltClient, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(ORDERS_URL, exc=TimeoutError)
    with pytest.raises(WoltConnectionError):
        await client.async_get_orders()


async def test_invalid_json(client: WoltClient, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(ORDERS_URL, text="<html>not json</html>")
    with pytest.raises(WoltParseError):
        await client.async_get_orders()


@pytest.mark.parametrize("body", [[], "text", 5])
async def test_non_object_bodies_are_parse_errors(
    client: WoltClient, aioclient_mock: AiohttpClientMocker, body: object
) -> None:
    aioclient_mock.get(PROFILE_URL, json=body)
    with pytest.raises(WoltParseError, match="JSON object"):
        await client.async_get_profile()


async def test_orders_must_be_a_list(
    client: WoltClient, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(ORDERS_URL, json={"orders": {"0": {}}})
    with pytest.raises(WoltParseError):
        await client.async_get_orders()


async def test_empty_order_list(client: WoltClient, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(ORDERS_URL, json={"orders": []})
    assert await client.async_get_orders() == []


@pytest.mark.parametrize(
    ("expires", "expected"),
    [(7, 7), (7.9, 7), ("soon", None), (None, None)],
)
async def test_order_details_poll_hint(
    client: WoltClient,
    aioclient_mock: AiohttpClientMocker,
    expires: object,
    expected: int | None,
) -> None:
    body = load_fixture("order_details.json")
    body["expires_in_seconds"] = expires
    aioclient_mock.get(DETAILS_URL, json=body)

    details = await client.async_get_order_details("6a0000000000000000000001")

    assert details.poll_after_seconds == expected


async def test_order_details_missing_list(
    client: WoltClient, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(DETAILS_URL, json={"expires_in_seconds": 5})
    with pytest.raises(WoltParseError):
        await client.async_get_order_details("x")


async def test_session_identifiers_are_stable_per_client_and_unique_across_clients(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    session = async_get_clientsession(hass)
    tokens = Tokens("a", "r", expires_at=4_000_000_000)
    first = WoltClient(session, TokenManager(WoltAuth(session), tokens))
    second = WoltClient(session, TokenManager(WoltAuth(session), tokens))
    aioclient_mock.get(ORDERS_URL, json={"orders": []})

    await first.async_get_orders()
    await first.async_get_orders()
    await second.async_get_orders()

    ids = [call[3]["w-wolt-session-id"] for call in aioclient_mock.mock_calls]
    assert ids[0] == ids[1] != ids[2]


async def test_refresh_failure_after_unauthorized_is_reported(
    client: WoltClient, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, status=401)
    aioclient_mock.post(REFRESH_URL, status=401)

    with pytest.raises(WoltAuthError):
        await client.async_get_profile()
    assert len([c for c in aioclient_mock.mock_calls if c[0] == "GET"]) == 1


async def test_empty_response_is_a_parse_error(
    client: WoltClient, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, status=204)
    with pytest.raises(WoltParseError, match="JSON object"):
        await client.async_get_profile()
