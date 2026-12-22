"""The Wolt integration."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import TokenManager, Tokens, WoltAuth, WoltClient
from .const import PLATFORMS
from .coordinator import WoltConfigEntry, WoltDataUpdateCoordinator
from .token_store import ConfigEntryTokenStore


async def async_setup_entry(hass: HomeAssistant, entry: WoltConfigEntry) -> bool:
    """Set up Wolt from a config entry."""
    session = async_get_clientsession(hass)
    token_manager = TokenManager(
        WoltAuth(session),
        Tokens.from_mapping(entry.data),
        ConfigEntryTokenStore(hass, entry),
    )
    coordinator = WoltDataUpdateCoordinator(hass, entry, WoltClient(session, token_manager))
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Rotated tokens are written to entry.data, which also notifies update
    # listeners. Only reload when the options (e.g. scan interval) changed.
    options = dict(entry.options)

    async def _async_options_updated(hass: HomeAssistant, updated: WoltConfigEntry) -> None:
        if dict(updated.options) != options:
            await hass.config_entries.async_reload(updated.entry_id)

    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WoltConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
