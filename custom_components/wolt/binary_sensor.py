"""Binary sensor platform for the Wolt integration."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WoltConfigEntry, WoltDataUpdateCoordinator
from .entity import WoltEntity

DESCRIPTION = BinarySensorEntityDescription(
    key="has_active_order",
    translation_key="has_active_order",
    device_class=BinarySensorDeviceClass.OCCUPANCY,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WoltConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Wolt binary sensors."""
    async_add_entities([WoltActiveOrderBinarySensor(entry.runtime_data)])


class WoltActiveOrderBinarySensor(WoltEntity, BinarySensorEntity):
    """On while at least one order is in progress."""

    entity_description = DESCRIPTION

    def __init__(self, coordinator: WoltDataUpdateCoordinator) -> None:
        super().__init__(coordinator, DESCRIPTION.key)

    @property
    def is_on(self) -> bool:
        """Return True when an order is in progress."""
        return bool(self.coordinator.data.active_orders)
