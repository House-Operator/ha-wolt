"""Config and options flow for the Wolt integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    Profile,
    TokenManager,
    Tokens,
    WoltAuth,
    WoltAuthError,
    WoltClient,
    WoltError,
)
from .const import (
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import WoltConfigEntry

_REFRESH_TOKEN_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)
_SCAN_INTERVAL_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=MIN_SCAN_INTERVAL,
        max=MAX_SCAN_INTERVAL,
        step=1,
        mode=selector.NumberSelectorMode.BOX,
        unit_of_measurement="s",
    )
)


async def _async_validate(hass: HomeAssistant, pasted: str) -> tuple[Tokens, Profile]:
    """Exchange a pasted refresh token and fetch the account it belongs to."""
    session = async_get_clientsession(hass)
    auth = WoltAuth(session)
    tokens = await auth.async_refresh(pasted.strip())
    profile = await WoltClient(session, TokenManager(auth, tokens)).async_get_profile()
    return tokens, profile


def _error_code(err: WoltError) -> str:
    """Map a library error to a form error key."""
    return "invalid_auth" if isinstance(err, WoltAuthError) else "cannot_connect"


def _default_title(profile: Profile) -> str:
    """Name the entry after the account email's local part, e.g. `Wolt (jane.doe)`."""
    if profile.email:
        return f"Wolt ({profile.email.partition('@')[0]})"
    return "Wolt"


class WoltConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Wolt config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: WoltConfigEntry) -> WoltOptionsFlow:
        """Return the options flow handler."""
        return WoltOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the refresh token and create one entry per Wolt account."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                tokens, profile = await _async_validate(self.hass, user_input[CONF_REFRESH_TOKEN])
            except WoltError as err:
                errors["base"] = _error_code(err)
            else:
                await self.async_set_unique_id(profile.user_id)
                self._abort_if_unique_id_configured()
                name = (user_input.get(CONF_NAME) or "").strip()
                return self.async_create_entry(
                    title=name or _default_title(profile),
                    data=tokens.as_dict(),
                    options={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_NAME): str,
                    vol.Required(CONF_REFRESH_TOKEN): _REFRESH_TOKEN_SELECTOR,
                    vol.Required(
                        CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                    ): _SCAN_INTERVAL_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start re-authentication after the stored tokens were rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new refresh token for the same account."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                tokens, profile = await _async_validate(self.hass, user_input[CONF_REFRESH_TOKEN])
            except WoltError as err:
                errors["base"] = _error_code(err)
            else:
                await self.async_set_unique_id(profile.user_id)
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data_updates=tokens.as_dict()
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_REFRESH_TOKEN): _REFRESH_TOKEN_SELECTOR}),
            errors=errors,
        )


class WoltOptionsFlow(OptionsFlow):
    """Handle Wolt options."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the polling interval used while no order is in progress."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            )

        current = self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {vol.Required(CONF_SCAN_INTERVAL, default=current): _SCAN_INTERVAL_SELECTOR}
            ),
        )
