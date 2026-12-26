"""Tests for the entities as Home Assistant sees them."""

from __future__ import annotations

import pytest
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wolt.const import DOMAIN

from ..conftest import DETAILS_URL, ORDERS_URL, load_fixture


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state.state


EXPECTED = {
    "binary_sensor.wolt_test_active_order": ("has_active_order", None),
    "sensor.wolt_test_latest_order_status": ("order_status", None),
    "sensor.wolt_test_active_orders": ("active_orders", None),
    "sensor.wolt_test_venue": ("venue", None),
    "sensor.wolt_test_estimated_arrival": ("eta", None),
    "sensor.wolt_test_latest_arrival": ("latest_arrival", None),
    "sensor.wolt_test_delivery_distance": ("delivery_distance", EntityCategory.DIAGNOSTIC),
    "sensor.wolt_test_delivery_stage": ("delivery_stage", EntityCategory.DIAGNOSTIC),
}


async def test_every_entity_is_registered_once_with_a_stable_unique_id(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, mock_entry.entry_id)

    assert {e.entity_id for e in entries} == set(EXPECTED)
    for entity_id, (key, category) in EXPECTED.items():
        entity = registry.async_get(entity_id)
        assert entity is not None
        assert entity.unique_id == f"{mock_entry.entry_id}_{key}"
        assert entity.entity_category is category
        assert entity.platform == DOMAIN


async def test_all_entities_share_one_service_device(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)

    registry = er.async_get(hass)
    device_ids = {
        e.device_id for e in er.async_entries_for_config_entry(registry, mock_entry.entry_id)
    }
    assert len(device_ids) == 1
    device = dr.async_get(hass).async_get(device_ids.pop())
    assert device is not None
    assert device.entry_type is dr.DeviceEntryType.SERVICE
    assert device.name == "Wolt Test"


async def test_device_classes_and_units(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_in_progress.json"))
    aioclient_mock.get(DETAILS_URL, json=load_fixture("order_details.json"))
    await _setup(hass, mock_entry)

    assert (
        hass.states.get("binary_sensor.wolt_test_active_order").attributes["device_class"]
        == BinarySensorDeviceClass.OCCUPANCY
    )
    distance = hass.states.get("sensor.wolt_test_delivery_distance")
    assert distance.attributes["device_class"] == SensorDeviceClass.DISTANCE
    assert distance.attributes["unit_of_measurement"] == "m"
    status = hass.states.get("sensor.wolt_test_latest_order_status")
    assert status.attributes["device_class"] == SensorDeviceClass.ENUM
    assert "in_progress" in status.attributes["options"]
    assert "unknown" not in status.attributes["options"]
    arrival = hass.states.get("sensor.wolt_test_latest_arrival")
    assert arrival.attributes["device_class"] == SensorDeviceClass.TIMESTAMP
    assert arrival.state == "2026-12-22T17:30:00+00:00"


async def test_no_orders_yields_unknown_values(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    aioclient_mock.get(ORDERS_URL, json={"orders": []})
    await _setup(hass, mock_entry)

    assert _state(hass, "binary_sensor.wolt_test_active_order") == "off"
    assert _state(hass, "sensor.wolt_test_active_orders") == "0"
    for entity_id in (
        "sensor.wolt_test_latest_order_status",
        "sensor.wolt_test_venue",
        "sensor.wolt_test_estimated_arrival",
        "sensor.wolt_test_latest_arrival",
        "sensor.wolt_test_delivery_distance",
        "sensor.wolt_test_delivery_stage",
    ):
        assert _state(hass, entity_id) == "unknown", entity_id


async def test_unrecognised_order_status_is_not_published(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    body = load_fixture("orders_idle.json")
    body["orders"][0]["telemetry"]["order_status_type"] = "TELEPORTED"
    aioclient_mock.get(ORDERS_URL, json=body)
    await _setup(hass, mock_entry)

    # An ENUM sensor must not report a value outside its options.
    assert _state(hass, "sensor.wolt_test_latest_order_status") == "unknown"
    assert _state(hass, "sensor.wolt_test_venue") == "Old Venue"


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("IN_PROGRESS", "in_progress"),
        ("DELIVERED", "delivered"),
        ("REJECTED", "rejected"),
        ("SCHEDULED", "scheduled"),
    ],
)
async def test_each_known_status_is_published(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    status: str,
    expected: str,
) -> None:
    body = load_fixture("orders_idle.json")
    body["orders"][0]["telemetry"]["order_status_type"] = status
    aioclient_mock.get(ORDERS_URL, json=body)
    aioclient_mock.get(DETAILS_URL, json=load_fixture("order_details.json"))
    await _setup(hass, mock_entry)

    assert _state(hass, "sensor.wolt_test_latest_order_status") == expected


async def test_two_accounts_get_separate_devices_and_entities(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    other = MockConfigEntry(
        domain=DOMAIN,
        title="Wolt Other",
        unique_id="5f0000000000000000000002",
        data=dict(mock_entry.data),
        options=dict(mock_entry.options),
    )
    aioclient_mock.get(ORDERS_URL, json=load_fixture("orders_idle.json"))
    await _setup(hass, mock_entry)
    await _setup(hass, other)

    assert _state(hass, "sensor.wolt_test_venue") == "Old Venue"
    assert _state(hass, "sensor.wolt_other_venue") == "Old Venue"
    registry = dr.async_get(hass)
    first = dr.async_entries_for_config_entry(registry, mock_entry.entry_id)
    second = dr.async_entries_for_config_entry(registry, other.entry_id)
    assert len(first) == len(second) == 1
    assert first[0].id != second[0].id
