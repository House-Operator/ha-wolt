"""A stateful fake of the Wolt backend for end-to-end tests.

Unlike the canned responses used in the unit and integration tests, this fake
enforces the real protocol: bearer tokens expire, refresh tokens rotate and are
single-use, and requests with a stale token get HTTP 401.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from ..conftest import DETAILS_URL, ORDERS_URL, PROFILE_URL, REFRESH_URL, load_fixture


class FakeWolt:
    """The account state behind the mocked Wolt endpoints."""

    def __init__(self, mocker: AiohttpClientMocker) -> None:
        self.mocker = mocker
        self.orders: dict[str, Any] = load_fixture("orders_idle.json")
        self.details: dict[str, Any] = load_fixture("order_details.json")
        self.profile: dict[str, Any] = load_fixture("profile.json")
        self.valid_refresh_token = "refresh-0"
        self.valid_access_token = "access-0"
        self.access_lifetime = 1800
        self.rotations = 0
        self.outage = False
        self.revoked = False
        self.refresh_requests: list[str] = []
        mocker.post(REFRESH_URL, side_effect=self._refresh)
        mocker.get(PROFILE_URL, side_effect=self._profile)
        mocker.get(ORDERS_URL, side_effect=self._orders)
        mocker.get(DETAILS_URL, side_effect=self._details)

    # -- scenario controls -------------------------------------------------

    def start_order(self) -> None:
        """A delivery is now on its way."""
        self.orders = load_fixture("orders_in_progress.json")

    def finish_order(self) -> None:
        """Every order is delivered."""
        self.orders = load_fixture("orders_idle.json")

    def expire_access_token(self) -> None:
        """Make the access token the integration holds stale."""
        self.valid_access_token = "access-server-side-expired"

    def set_details(self, **changes: Any) -> None:
        """Change fields of the live order details."""
        self.details = copy.deepcopy(self.details)
        self.details["order_details"][0].update(changes)

    # -- endpoints ---------------------------------------------------------

    def _authorized(self) -> bool:
        header = self.mocker.mock_calls[-1][3].get("Authorization", "")
        return header == f"Bearer {self.valid_access_token}"

    def _json(self, method: str, url: URL, body: Any, status: int = 200):
        return AiohttpClientMockResponse(method, url, status=status, json=body)

    async def _refresh(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        if self.outage:
            return AiohttpClientMockResponse(method, url, exc=TimeoutError())
        token = data["refresh_token"]
        self.refresh_requests.append(token)
        if self.revoked or token != self.valid_refresh_token:
            return AiohttpClientMockResponse(method, url, status=401)
        self.rotations += 1
        self.valid_refresh_token = f"refresh-{self.rotations}"
        self.valid_access_token = f"access-{self.rotations}"
        return self._json(
            method,
            url,
            {
                "access_token": self.valid_access_token,
                "refresh_token": self.valid_refresh_token,
                "expires_in": self.access_lifetime,
                "token_type": "Bearer",
            },
        )

    async def _guarded(self, method: str, url: URL, body: Any) -> AiohttpClientMockResponse:
        if self.outage:
            return AiohttpClientMockResponse(method, url, exc=TimeoutError())
        if not self._authorized():
            return AiohttpClientMockResponse(method, url, status=401)
        return self._json(method, url, body)

    async def _profile(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        return await self._guarded(method, url, self.profile)

    async def _orders(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        return await self._guarded(method, url, self.orders)

    async def _details(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        return await self._guarded(method, url, self.details)


@pytest.fixture
def wolt(aioclient_mock: AiohttpClientMocker) -> FakeWolt:
    """The fake Wolt backend, wired into Home Assistant's HTTP session."""
    return FakeWolt(aioclient_mock)
