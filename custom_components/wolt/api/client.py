"""Client for the Wolt consumer API."""

from __future__ import annotations

import uuid
from typing import Any

import aiohttp

from .auth import TokenManager
from .exceptions import WoltAuthError, WoltParseError
from .models import OrderDetails, OrderSummary, Profile
from .transport import async_request_json

CONSUMER_API = "https://consumer-api.wolt.com"
RESTAURANT_API = "https://restaurant-api.wolt.com"


class WoltClient:
    """Read-only access to the signed-in account's profile and orders."""

    def __init__(self, session: aiohttp.ClientSession, tokens: TokenManager) -> None:
        self._session = session
        self._tokens = tokens
        # Identifiers the web app sends with every request; random per client.
        self._session_headers = {
            "w-wolt-session-id": str(uuid.uuid4()),
            "x-wolt-web-clientid": str(uuid.uuid4()),
        }

    async def async_get_profile(self) -> Profile:
        """Return the signed-in account."""
        raw = await self._get(f"{RESTAURANT_API}/v1/user/me")
        return Profile.from_api(_as_dict(raw))

    async def async_get_orders(self) -> list[OrderSummary]:
        """Return the most recent orders, newest first."""
        raw = _as_dict(await self._get(f"{CONSUMER_API}/order-xp/web/v1/pages/orders"))
        orders = raw.get("orders")
        if not isinstance(orders, list):
            raise WoltParseError("Missing 'orders' in response")
        return [OrderSummary.from_api(order) for order in orders]

    async def async_get_order_details(self, purchase_id: str) -> OrderDetails:
        """Return live details for one order."""
        raw = _as_dict(
            await self._get(
                f"{RESTAURANT_API}/v2/order_details/by_ids",
                params={"purchases": purchase_id},
            )
        )
        details = raw.get("order_details")
        if not isinstance(details, list) or not details:
            raise WoltParseError("No order details in response")
        poll_after = raw.get("expires_in_seconds")
        return OrderDetails.from_api(
            details[0],
            poll_after_seconds=int(poll_after) if isinstance(poll_after, int | float) else None,
        )

    async def _get(self, url: str, *, params: dict[str, str] | None = None) -> Any:
        """GET with a bearer token, refreshing and retrying once on HTTP 401."""
        token = await self._tokens.async_get_access_token()
        try:
            return await self._send(url, token, params)
        except WoltAuthError:
            await self._tokens.async_refresh(stale_access_token=token)
        # A second 401 means the refresh token itself no longer works.
        return await self._send(url, await self._tokens.async_get_access_token(), params)

    async def _send(self, url: str, token: str, params: dict[str, str] | None) -> Any:
        return await async_request_json(
            self._session,
            "GET",
            url,
            headers={**self._session_headers, "Authorization": f"Bearer {token}"},
            params=params,
        )


def _as_dict(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise WoltParseError("Expected a JSON object")
    return raw
