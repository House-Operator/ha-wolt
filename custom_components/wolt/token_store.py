"""Persist rotated Wolt tokens in the config entry."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .api import Tokens


class ConfigEntryTokenStore:
    """A `TokenStore` backed by `ConfigEntry.data`."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry

    async def async_save(self, tokens: Tokens) -> None:
        """Write the tokens into the entry so they survive restarts."""
        self._hass.config_entries.async_update_entry(
            self._entry, data={**self._entry.data, **tokens.as_dict()}
        )
