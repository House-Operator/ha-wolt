"""Tests for setup, the coordinator, entities and diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wolt.const import DOMAIN, MANUFACTURER
from custom_components.wolt.diagnostics import async_get_config_entry_diagnostics

from ..conftest import DETAILS_URL, ORDERS_URL, REFRESH_URL, load_fixture, make_entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state.state


async def test_idle_account(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))

    await _setup(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "binary_sensor.wolt_test_active_order") == "off"
    assert _state(hass, "sensor.wolt_test_latest_order_status") == "delivered"
    assert _state(hass, "sensor.wolt_test_active_orders") == "0"
    assert _state(hass, "sensor.wolt_test_venue") == "Old Venue"
    assert _state(hass, "sensor.wolt_test_estimated_arrival") == "unknown"
    assert not any(call[1].path.endswith("by_ids") for call in aioclient_mock.mock_calls)
    assert mock_entry.runtime_data.update_interval == timedelta(seconds=60)


async def test_device_is_marked_unofficial(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))

    await _setup(hass, mock_entry)

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, mock_entry.entry_id), mock_entry.entry_id
    )
    assert device is not None
    assert device.manufacturer == MANUFACTURER
    assert "not affiliated with Wolt" in device.model


async def test_order_in_progress(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_in_progress.json"))
    aioclient_mock.get(DETAILS_URL, json=load_fixture("order_details.json"))

    await _setup(hass, mock_entry)

    eta = datetime.fromtimestamp(1797960000, tz=UTC).isoformat()
    assert _state(hass, "binary_sensor.wolt_test_active_order") == "on"
    assert _state(hass, "sensor.wolt_test_latest_order_status") == "in_progress"
    assert _state(hass, "sensor.wolt_test_active_orders") == "1"
    assert _state(hass, "sensor.wolt_test_venue") == "Test Venue"
    assert _state(hass, "sensor.wolt_test_estimated_arrival") == eta
    assert _state(hass, "sensor.wolt_test_delivery_distance") == "761"
    assert _state(hass, "sensor.wolt_test_delivery_stage") == "ready"
    # The API asked to be polled every 10 seconds while the order is live.
    assert mock_entry.runtime_data.update_interval == timedelta(seconds=10)
    assert aioclient_mock.mock_calls[-1][1].query == {"purchases": "6a0000000000000000000001"}


async def test_rejected_credentials_start_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, status=401)
    aioclient_mock.post(REFRESH_URL, status=401)

    await _setup(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler("wolt")
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_unreachable_server_retries_setup(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, exc=TimeoutError)

    await _setup(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_rotated_tokens_are_saved_without_reloading(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    entry = make_entry(expires_in=5)  # inside the refresh margin
    aioclient_mock.post(REFRESH_URL, json=load_fixture("token_response.json"))
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))

    with patch.object(hass.config_entries, "async_reload") as reload:
        await _setup(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["refresh_token"] == "refresh-new"
    assert entry.data["access_token"] == "access-new"
    reload.assert_not_called()


async def test_options_change_reloads_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    with patch.object(hass.config_entries, "async_reload") as reload:
        hass.config_entries.async_update_entry(mock_entry, options={"scan_interval": 120})
        await hass.async_block_till_done()

    reload.assert_called_once_with(mock_entry.entry_id)


async def test_unload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    assert await hass.config_entries.async_unload(mock_entry.entry_id)

    assert mock_entry.state is ConfigEntryState.NOT_LOADED


async def test_diagnostics_hide_credentials(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_in_progress.json"))
    aioclient_mock.get(DETAILS_URL, json=load_fixture("order_details.json"))
    await _setup(hass, mock_entry)

    diagnostics = await async_get_config_entry_diagnostics(hass, mock_entry)

    text = str(diagnostics)
    for secret in ("access-old", "refresh-old", "5f0000000000000000000001", "Wolt Test"):
        assert secret not in text
    assert diagnostics["orders"][0] == {"status": "in_progress", "item_count": 3}
    assert diagnostics["active_details"]["stage"] == "ready"


async def test_token_rotation_after_setup_does_not_reload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    with patch.object(hass.config_entries, "async_reload") as reload:
        hass.config_entries.async_update_entry(
            mock_entry, data={**mock_entry.data, "access_token": "rotated"}
        )
        await hass.async_block_till_done()

    reload.assert_not_called()


async def test_setup_after_options_change_uses_new_interval(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    hass.config_entries.async_update_entry(mock_entry, options={"scan_interval": 120})
    await hass.async_block_till_done()

    assert mock_entry.state is ConfigEntryState.LOADED
    assert mock_entry.runtime_data.update_interval == timedelta(seconds=120)


async def test_missing_scan_interval_option_uses_default(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_entry, options={})
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))

    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_entry.runtime_data.update_interval == timedelta(seconds=60)


async def test_unload_removes_the_update_listener_and_marks_entities_unavailable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    await hass.config_entries.async_unload(mock_entry.entry_id)
    await hass.async_block_till_done()

    assert _state(hass, "sensor.wolt_test_venue") == "unavailable"
    with patch.object(hass.config_entries, "async_reload") as reload:
        hass.config_entries.async_update_entry(mock_entry, options={"scan_interval": 300})
        await hass.async_block_till_done()
    reload.assert_not_called()


async def test_remove_entry_cleans_registries(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    await hass.config_entries.async_remove(mock_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.wolt_test_venue") is None
    registry = dr.async_get(hass)
    assert dr.async_entries_for_config_entry(registry, mock_entry.entry_id) == []


async def test_diagnostics_for_an_idle_account(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    diagnostics = await async_get_config_entry_diagnostics(hass, mock_entry)

    assert diagnostics["active_details"] is None
    assert diagnostics["orders"] == [{"status": "delivered", "item_count": 1}]
    assert diagnostics["entry"]["data"]["access_token"] == "**REDACTED**"
    assert diagnostics["entry"]["data"]["refresh_token"] == "**REDACTED**"
    assert diagnostics["entry"]["options"] == {"scan_interval": 60}


async def test_diagnostics_never_leak_venue_names(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_in_progress.json"))
    aioclient_mock.get(DETAILS_URL, json=load_fixture("order_details.json"))
    await _setup(hass, mock_entry)

    text = str(await async_get_config_entry_diagnostics(hass, mock_entry))

    for private in ("Test Venue", "Old Venue", "6a0000000000000000000001"):
        assert private not in text
