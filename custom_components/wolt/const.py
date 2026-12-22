"""Constants for the Wolt integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "wolt"

# Shown on the device page. This is a community integration, not a Wolt product.
MANUFACTURER = "ogizhelev"
MODEL = "Unofficial integration, not affiliated with Wolt"

CONF_REFRESH_TOKEN = "refresh_token"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 15
MAX_SCAN_INTERVAL = 3600

# While an order is in progress, poll as often as the API asks to (seconds),
# but never faster than this.
MIN_ACTIVE_POLL_INTERVAL = 10

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

# Where users are told how to find their refresh token.
DOCS_URL = "https://github.com/House-Operator/ha-wolt#authentication"
