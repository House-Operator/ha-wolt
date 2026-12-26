"""Shared test fixtures."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.wolt.const import DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"

REFRESH_URL = "https://authentication.wolt.com/v1/wauth2/access_token"
PROFILE_URL = "https://restaurant-api.wolt.com/v1/user/me"
ORDERS_URL = "https://consumer-api.wolt.com/order-xp/web/v1/pages/orders"
DETAILS_URL = "https://restaurant-api.wolt.com/v2/order_details/by_ids"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Tag each test with its layer (the directory it lives in) so layers can be selected."""
    for item in items:
        layer = Path(item.fspath).relative_to(Path(__file__).parent).parts[0]
        if layer in {"unit", "integration", "e2e"}:
            item.add_marker(layer)


def load_fixture(name: str) -> dict[str, Any]:
    """Load a JSON fixture by file name."""
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration under test."""


def make_entry(expires_in: float = 1800) -> MockConfigEntry:
    """A config entry whose access token expires in `expires_in` seconds."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Wolt Test",
        unique_id="5f0000000000000000000001",
        data={
            "access_token": "access-old",
            "refresh_token": "refresh-old",
            "expires_at": time.time() + expires_in,
        },
        options={"scan_interval": 60},
    )


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """A config entry holding tokens that are valid for another 30 minutes."""
    return make_entry()
