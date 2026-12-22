"""Sensor platform for the Wolt integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import OrderStatus
from .coordinator import WoltConfigEntry, WoltData, WoltDataUpdateCoordinator
from .entity import WoltEntity


@dataclass(frozen=True, kw_only=True)
class WoltSensorEntityDescription(SensorEntityDescription):
    """Describes a Wolt sensor."""

    value_fn: Callable[[WoltData], Any]


def _latest_status(data: WoltData) -> str | None:
    order = data.latest_order
    if order is None or order.status is OrderStatus.UNKNOWN:
        return None
    return order.status.value


def _eta(data: WoltData) -> datetime | None:
    return data.active_details.delivery_eta if data.active_details else None


def _latest_arrival(data: WoltData) -> datetime | None:
    return data.active_details.latest_arrival_time if data.active_details else None


def _distance(data: WoltData) -> int | None:
    return data.active_details.delivery_distance_m if data.active_details else None


def _stage(data: WoltData) -> str | None:
    return data.active_details.status if data.active_details else None


SENSORS: tuple[WoltSensorEntityDescription, ...] = (
    WoltSensorEntityDescription(
        key="order_status",
        translation_key="order_status",
        device_class=SensorDeviceClass.ENUM,
        options=[s.value for s in OrderStatus if s is not OrderStatus.UNKNOWN],
        value_fn=_latest_status,
    ),
    WoltSensorEntityDescription(
        key="active_orders",
        translation_key="active_orders",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.active_orders),
    ),
    WoltSensorEntityDescription(
        key="venue",
        translation_key="venue",
        value_fn=lambda data: data.venue_name,
    ),
    WoltSensorEntityDescription(
        key="eta",
        translation_key="eta",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_eta,
    ),
    WoltSensorEntityDescription(
        key="latest_arrival",
        translation_key="latest_arrival",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_latest_arrival,
    ),
    WoltSensorEntityDescription(
        key="delivery_distance",
        translation_key="delivery_distance",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_distance,
    ),
    WoltSensorEntityDescription(
        key="delivery_stage",
        translation_key="delivery_stage",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_stage,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WoltConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Wolt sensors."""
    coordinator = entry.runtime_data
    async_add_entities(WoltSensor(coordinator, description) for description in SENSORS)


class WoltSensor(WoltEntity, SensorEntity):
    """A single Wolt order field as a sensor."""

    entity_description: WoltSensorEntityDescription

    def __init__(
        self,
        coordinator: WoltDataUpdateCoordinator,
        description: WoltSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Return the current value."""
        return self.entity_description.value_fn(self.coordinator.data)
