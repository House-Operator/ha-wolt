"""Tests for the polling coordinator: intervals, failures and recovery."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wolt.api import OrderStatus
from custom_components.wolt.coordinator import WoltData
from custom_components.wolt.sensor import SENSORS

from ..conftest import DETAILS_URL, ORDERS_URL, REFRESH_URL, load_fixture


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _details_with(expires: object) -> dict[str, object]:
    body = load_fixture("order_details.json")
    body["expires_in_seconds"] = expires
    return body


@pytest.mark.parametrize(
    ("expires", "expected"),
    [
        (30, 30),  # the API's pace wins when it is slower than the floor
        (3, 10),  # never faster than the floor
        (None, 10),  # no hint: the floor
        (0, 10),
    ],
)
async def test_live_order_polling_pace(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    expires: int | None,
    expected: int,
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_in_progress.json"))
    aioclient_mock.get(DETAILS_URL, json=_details_with(expires))

    await _setup(hass, mock_entry)

    assert mock_entry.runtime_data.update_interval == timedelta(seconds=expected)


async def test_interval_returns_to_configured_pace_when_the_order_ends(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_in_progress.json"))
    aioclient_mock.get(DETAILS_URL, json=load_fixture("order_details.json"))
    await _setup(hass, mock_entry)
    coordinator = mock_entry.runtime_data
    assert coordinator.update_interval == timedelta(seconds=10)

    aioclient_mock.clear_requests()
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await coordinator.async_refresh()

    assert coordinator.update_interval == timedelta(seconds=60)
    assert coordinator.data.active_details is None
    assert coordinator.data.active_orders == ()


async def test_scheduled_poll_runs_at_the_current_interval(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)
    calls = len(aioclient_mock.mock_calls)

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    assert len(aioclient_mock.mock_calls) == calls + 1


async def test_details_are_fetched_for_the_first_active_order_only(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    body = load_fixture("orders_in_progress.json")
    second = json.loads(json.dumps(body["orders"][0]))
    second["purchase_id"] = "6a0000000000000000000003"
    body["orders"].insert(1, second)
    aioclient_mock.get(ORDERS_URL, json=body)
    aioclient_mock.get(DETAILS_URL, json=load_fixture("order_details.json"))

    await _setup(hass, mock_entry)

    data: WoltData = mock_entry.runtime_data.data
    assert len(data.active_orders) == 2
    detail_calls = [c for c in aioclient_mock.mock_calls if c[1].path.endswith("by_ids")]
    assert [c[1].query["purchases"] for c in detail_calls] == ["6a0000000000000000000001"]
    assert hass.states.get("sensor.wolt_test_active_orders").state == "2"


async def test_failed_details_request_fails_the_update(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_in_progress.json"))
    aioclient_mock.get(DETAILS_URL, status=500)

    await _setup(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_server_trouble_on_first_refresh_retries_setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    status: int,
) -> None:
    aioclient_mock.get(ORDERS_URL, status=status)

    await _setup(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_unparseable_response_retries_setup(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json={"unexpected": True})

    await _setup(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_outage_marks_entities_unavailable_and_recovers(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)
    coordinator = mock_entry.runtime_data
    assert hass.states.get("binary_sensor.wolt_test_active_order").state == "off"

    aioclient_mock.clear_requests()
    aioclient_mock.get(ORDERS_URL, exc=TimeoutError)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert not coordinator.last_update_success
    assert mock_entry.state is ConfigEntryState.LOADED
    assert hass.states.get("binary_sensor.wolt_test_active_order").state == "unavailable"
    assert hass.states.get("sensor.wolt_test_venue").state == "unavailable"

    aioclient_mock.clear_requests()
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success
    assert hass.states.get("binary_sensor.wolt_test_active_order").state == "off"


async def test_credentials_revoked_while_running_starts_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    aioclient_mock.clear_requests()
    aioclient_mock.get(ORDERS_URL, status=401)
    aioclient_mock.post(REFRESH_URL, status=401)
    await mock_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress_by_handler("wolt")
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


def test_data_helpers_without_orders() -> None:
    data = WoltData(orders=(), active_orders=(), active_details=None)
    assert data.latest_order is None
    assert data.venue_name is None


def test_status_enum_is_exhaustive_for_the_sensor() -> None:
    options = next(s.options for s in SENSORS if s.key == "order_status")
    assert options == [s.value for s in OrderStatus if s is not OrderStatus.UNKNOWN]
