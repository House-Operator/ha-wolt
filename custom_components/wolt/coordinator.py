"""DataUpdateCoordinator for the Wolt integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    OrderDetails,
    OrderStatus,
    OrderSummary,
    WoltAuthError,
    WoltClient,
    WoltError,
)
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_ACTIVE_POLL_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type WoltConfigEntry = ConfigEntry[WoltDataUpdateCoordinator]


@dataclass(frozen=True, slots=True)
class WoltData:
    """Snapshot of the account's orders."""

    orders: tuple[OrderSummary, ...]
    active_orders: tuple[OrderSummary, ...]
    active_details: OrderDetails | None

    @property
    def latest_order(self) -> OrderSummary | None:
        """The most recent order, or None when there are no orders."""
        return self.orders[0] if self.orders else None

    @property
    def venue_name(self) -> str | None:
        """Venue of the order in progress, falling back to the latest order."""
        if self.active_details is not None:
            return self.active_details.venue_name
        return self.latest_order.venue_name if self.latest_order else None


class WoltDataUpdateCoordinator(DataUpdateCoordinator[WoltData]):
    """Poll the order list, and the live order details while one is in progress."""

    config_entry: WoltConfigEntry

    def __init__(self, hass: HomeAssistant, entry: WoltConfigEntry, client: WoltClient) -> None:
        self._client = client
        self._idle_interval = timedelta(
            seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {entry.title}",
            config_entry=entry,
            update_interval=self._idle_interval,
        )

    async def _async_update_data(self) -> WoltData:
        try:
            orders = await self._client.async_get_orders()
            active = tuple(o for o in orders if o.status is OrderStatus.IN_PROGRESS)
            details = (
                await self._client.async_get_order_details(active[0].purchase_id)
                if active
                else None
            )
        except WoltAuthError as err:
            raise ConfigEntryAuthFailed("Wolt rejected the stored credentials") from err
        except WoltError as err:
            raise UpdateFailed(f"Error talking to Wolt: {err}") from err

        self.update_interval = self._next_interval(details)
        return WoltData(orders=tuple(orders), active_orders=active, active_details=details)

    def _next_interval(self, details: OrderDetails | None) -> timedelta:
        """Poll quickly while an order is live, at the configured pace otherwise."""
        if details is None:
            return self._idle_interval
        seconds = details.poll_after_seconds or MIN_ACTIVE_POLL_INTERVAL
        return timedelta(seconds=max(seconds, MIN_ACTIVE_POLL_INTERVAL))
