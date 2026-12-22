"""Diagnostics for the Wolt integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import WoltConfigEntry

TO_REDACT = {"access_token", "refresh_token", "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: WoltConfigEntry
) -> dict[str, Any]:
    """Return diagnostics with credentials and account identifiers removed."""
    data = entry.runtime_data.data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "orders": [
            {"status": order.status.value, "item_count": order.item_count} for order in data.orders
        ],
        "active_details": (
            {
                "stage": data.active_details.status,
                "delivery_method": data.active_details.delivery_method,
                "has_eta": data.active_details.delivery_eta is not None,
            }
            if data.active_details
            else None
        ),
    }
