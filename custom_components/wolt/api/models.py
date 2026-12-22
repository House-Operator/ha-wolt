"""Typed models for the parts of the Wolt consumer API the integration uses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from .exceptions import WoltParseError


class OrderStatus(StrEnum):
    """Status of an order as shown in the order list."""

    IN_PROGRESS = "in_progress"
    DELIVERED = "delivered"
    REJECTED = "rejected"
    SCHEDULED = "scheduled"
    UNKNOWN = "unknown"

    @classmethod
    def _missing_(cls, value: object) -> OrderStatus:
        """Accept the API's upper-case spelling; map anything unknown to UNKNOWN."""
        if isinstance(value, str):
            for member in cls:
                if member.value == value.lower():
                    return member
        return cls.UNKNOWN


def _get(raw: dict[str, Any], *path: str) -> Any:
    """Return the value at `path`, raising WoltParseError if any key is missing."""
    node: Any = raw
    for key in path:
        if not isinstance(node, dict) or key not in node:
            raise WoltParseError(f"Missing '{'.'.join(path)}' in response")
        node = node[key]
    return node


def _datetime(value: Any) -> datetime | None:
    """Parse Wolt's `{"$date": <epoch milliseconds>}` into an aware datetime."""
    if not isinstance(value, dict) or not isinstance(value.get("$date"), int | float):
        return None
    return datetime.fromtimestamp(value["$date"] / 1000, tz=UTC)


@dataclass(frozen=True, slots=True)
class Profile:
    """The signed-in account."""

    user_id: str
    email: str | None

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Profile:
        """Build from the `GET /v1/user/me` response."""
        user = _get(raw, "user")
        return cls(
            user_id=str(_get(user, "_id", "$oid")),
            email=user.get("email") or None,
        )


@dataclass(frozen=True, slots=True)
class OrderSummary:
    """One entry of the order list."""

    purchase_id: str
    status: OrderStatus
    venue_name: str
    item_count: int

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> OrderSummary:
        """Build from one element of `orders` in the orders page response."""
        items = raw.get("items") or []
        return cls(
            purchase_id=str(_get(raw, "purchase_id")),
            status=OrderStatus(_get(raw, "telemetry", "order_status_type")),
            venue_name=str(_get(raw, "venue", "name")),
            item_count=sum(int(item.get("count", 0)) for item in items),
        )


@dataclass(frozen=True, slots=True)
class OrderDetails:
    """Live details of one order."""

    order_id: str
    status: str
    venue_name: str
    delivery_method: str | None
    delivery_eta: datetime | None
    latest_arrival_time: datetime | None
    delivery_distance_m: int | None
    poll_after_seconds: int | None

    @classmethod
    def from_api(cls, raw: dict[str, Any], *, poll_after_seconds: int | None) -> OrderDetails:
        """Build from one element of `order_details` in the by_ids response."""
        distance = raw.get("delivery_distance")
        return cls(
            order_id=str(_get(raw, "order_id")),
            status=str(_get(raw, "status")),
            venue_name=str(_get(raw, "venue_name")),
            delivery_method=raw.get("delivery_method"),
            delivery_eta=_datetime(raw.get("delivery_eta")),
            latest_arrival_time=_datetime(raw.get("latest_arrival_time")),
            delivery_distance_m=int(distance) if isinstance(distance, int | float) else None,
            poll_after_seconds=poll_after_seconds,
        )
