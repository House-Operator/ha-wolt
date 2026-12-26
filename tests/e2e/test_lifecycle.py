"""End-to-end: a user's whole journey through the integration.

Everything runs through Home Assistant's real config-entry, entity and registry
machinery, with only the Wolt HTTP endpoints replaced by a protocol-faithful
fake (see conftest.py).
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.wolt.const import DOMAIN
from custom_components.wolt.diagnostics import async_get_config_entry_diagnostics

from .conftest import FakeWolt

ACTIVE = "binary_sensor.wolt_jane_doe_active_order"
STATUS = "sensor.wolt_jane_doe_latest_order_status"
VENUE = "sensor.wolt_jane_doe_venue"
STAGE = "sensor.wolt_jane_doe_delivery_stage"
DISTANCE = "sensor.wolt_jane_doe_delivery_distance"
ACTIVE_COUNT = "sensor.wolt_jane_doe_active_orders"


def _state(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state.state


async def _tick(hass: HomeAssistant, seconds: float) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


async def _onboard(hass: HomeAssistant, scan_interval: int = 60):
    """Add the integration the way a user does: through the UI flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"refresh_token": "refresh-0", "scan_interval": scan_interval}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result["result"]


async def test_full_journey(hass: HomeAssistant, wolt: FakeWolt) -> None:
    """Onboard, watch a delivery live, rotate credentials, change options, remove."""
    # 1. Onboarding through the config flow creates and sets up the entry.
    entry = await _onboard(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.unique_id == "5f0000000000000000000001"
    assert entry.title == "Wolt (jane.doe)"
    registry = er.async_get(hass)
    assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 8

    # 2. Idle account.
    assert _state(hass, ACTIVE) == "off"
    assert _state(hass, ACTIVE_COUNT) == "0"
    assert _state(hass, STATUS) == "delivered"
    assert entry.runtime_data.update_interval == timedelta(seconds=60)

    # 3. A delivery starts; the next scheduled poll picks it up and speeds up.
    wolt.start_order()
    await _tick(hass, 61)
    assert _state(hass, ACTIVE) == "on"
    assert _state(hass, STATUS) == "in_progress"
    assert _state(hass, VENUE) == "Test Venue"
    assert _state(hass, STAGE) == "ready"
    assert _state(hass, DISTANCE) == "761"
    assert entry.runtime_data.update_interval == timedelta(seconds=10)

    # 4. The courier gets closer; the next fast poll reflects it.
    wolt.set_details(delivery_distance=120, status="on_the_way")
    await _tick(hass, 11)
    assert _state(hass, STAGE) == "on_the_way"
    assert _state(hass, DISTANCE) == "120"

    # 5. Delivered: back to the relaxed pace, live-only sensors go unknown.
    wolt.finish_order()
    await _tick(hass, 11)
    assert _state(hass, ACTIVE) == "off"
    assert _state(hass, STAGE) == "unknown"
    assert entry.runtime_data.update_interval == timedelta(seconds=60)

    # 6. Server-side token expiry is healed without bothering the user.
    rotations = wolt.rotations  # onboarding itself exchanged the pasted token once
    wolt.expire_access_token()
    await _tick(hass, 61)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.last_update_success
    assert wolt.rotations == rotations + 1
    assert entry.data["refresh_token"] == f"refresh-{wolt.rotations}"  # persisted
    assert entry.data["access_token"] == f"access-{wolt.rotations}"
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    # 7. Changing the interval in the options reloads the entry with the new pace.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 300}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.update_interval == timedelta(seconds=300)
    # Refresh tokens are single-use: none was ever replayed, including across the reload.
    assert len(set(wolt.refresh_requests)) == len(wolt.refresh_requests)

    # 8. Removing the entry cleans up entities and the device.
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ACTIVE) is None
    assert er.async_entries_for_config_entry(registry, entry.entry_id) == []
    assert dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id) == []


async def test_outage_and_recovery(hass: HomeAssistant, wolt: FakeWolt) -> None:
    entry = await _onboard(hass)

    wolt.outage = True
    await _tick(hass, 61)
    assert _state(hass, ACTIVE) == "unavailable"
    assert entry.state is ConfigEntryState.LOADED
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    wolt.outage = False
    await _tick(hass, 61 * 3)  # the coordinator backs off after failures
    assert _state(hass, ACTIVE) == "off"


async def test_revoked_session_leads_to_reauth_and_recovery(
    hass: HomeAssistant, wolt: FakeWolt
) -> None:
    entry = await _onboard(hass)

    # Wolt signs the user out everywhere.
    wolt.revoked = True
    wolt.expire_access_token()
    await _tick(hass, 61)

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    assert _state(hass, ACTIVE) == "unavailable"

    # The user signs in again and pastes the fresh refresh token.
    wolt.revoked = False
    wolt.valid_refresh_token = "refresh-fresh"
    wolt.valid_access_token = "access-fresh"
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"refresh_token": "refresh-fresh"}
    )
    # Validation rotates the token once more; the flow reloads the entry.
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert _state(hass, ACTIVE) == "off"
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


async def test_second_onboarding_of_the_same_account_is_refused(
    hass: HomeAssistant, wolt: FakeWolt
) -> None:
    await _onboard(hass)
    wolt.valid_refresh_token = "refresh-0"  # a second paste of a valid token

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"refresh_token": "refresh-0", "scan_interval": 60}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_restart_resumes_with_stored_tokens(hass: HomeAssistant, wolt: FakeWolt) -> None:
    """Unload + setup (what a restart does) must reuse the stored, rotated tokens."""
    entry = await _onboard(hass)
    wolt.expire_access_token()
    await _tick(hass, 61)
    assert entry.data["refresh_token"] == f"refresh-{wolt.rotations}"
    requests_before = len(wolt.refresh_requests)

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert _state(hass, ACTIVE) == "unavailable"

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert _state(hass, ACTIVE) == "off"
    # Still-valid stored access token: nothing had to be refreshed again.
    assert len(wolt.refresh_requests) == requests_before


async def test_diagnostics_download_is_safe_end_to_end(hass: HomeAssistant, wolt: FakeWolt) -> None:
    wolt.start_order()
    entry = await _onboard(hass)

    text = str(await async_get_config_entry_diagnostics(hass, entry))

    for secret in ("access-0", "refresh-0", "refresh-1", "jane.doe", "Test Venue"):
        assert secret not in text
