"""Tests for the config, re-auth and options flows."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wolt.const import DOMAIN

from .conftest import PROFILE_URL, REFRESH_URL, load_fixture

USER_INPUT = {"refresh_token": " pasted-token ", "scan_interval": 45}


@pytest.fixture(autouse=True)
def _no_setup():
    """Skip real entry setup; these tests only exercise the flows."""
    with patch("custom_components.wolt.async_setup_entry", return_value=True):
        yield


def _mock_login(aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(REFRESH_URL, json=load_fixture("token_response.json"))
    aioclient_mock.get(PROFILE_URL, json=load_fixture("profile.json"))


async def _start(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return result["flow_id"]


async def test_user_flow_creates_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_login(aioclient_mock)

    result = await hass.config_entries.flow.async_configure(await _start(hass), USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Wolt (jane.doe)"
    assert result["data"]["refresh_token"] == "refresh-new"
    assert result["data"]["access_token"] == "access-new"
    assert result["options"] == {"scan_interval": 45}
    assert result["result"].unique_id == "5f0000000000000000000001"
    # The pasted value is stripped before it is sent.
    assert aioclient_mock.mock_calls[0][2]["refresh_token"] == "pasted-token"


async def test_user_flow_custom_name(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _mock_login(aioclient_mock)

    result = await hass.config_entries.flow.async_configure(
        await _start(hass), {**USER_INPUT, "name": "  Home  "}
    )

    assert result["title"] == "Home"


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, "invalid_auth"), (400, "invalid_auth"), (503, "cannot_connect")],
)
async def test_user_flow_token_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int, error: str
) -> None:
    aioclient_mock.post(REFRESH_URL, status=status)
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_user_flow_recovers_after_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, status=401)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    _mock_login(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(flow_id, USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_connection_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, exc=TimeoutError)

    result = await hass.config_entries.flow.async_configure(await _start(hass), USER_INPUT)

    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_duplicate_account(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    mock_entry.add_to_hass(hass)
    _mock_login(aioclient_mock)

    result = await hass.config_entries.flow.async_configure(await _start(hass), USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_tokens(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    mock_entry.add_to_hass(hass)
    _mock_login(aioclient_mock)

    result = await mock_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"refresh_token": "pasted-token"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_entry.data["refresh_token"] == "refresh-new"
    assert mock_entry.data["access_token"] == "access-new"


async def test_reauth_rejects_other_account(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    mock_entry.add_to_hass(hass)
    aioclient_mock.post(REFRESH_URL, json=load_fixture("token_response.json"))
    other = {"user": {"_id": {"$oid": "5f00000000000000000000ff"}}}
    aioclient_mock.get(PROFILE_URL, json=other)

    result = await mock_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"refresh_token": "pasted-token"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert mock_entry.data["refresh_token"] == "refresh-old"


async def test_reauth_invalid_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    mock_entry.add_to_hass(hass)
    aioclient_mock.post(REFRESH_URL, status=401)

    result = await mock_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"refresh_token": "pasted-token"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_options_flow(hass: HomeAssistant, mock_entry: MockConfigEntry) -> None:
    mock_entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 120}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_entry.options == {"scan_interval": 120}
