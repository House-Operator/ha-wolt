"""Tests for the response models."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from custom_components.wolt.api import (
    OrderDetails,
    OrderStatus,
    OrderSummary,
    Profile,
    WoltParseError,
)

from .conftest import load_fixture


def test_profile_from_api() -> None:
    profile = Profile.from_api(load_fixture("profile.json"))
    assert profile == Profile(user_id="5f0000000000000000000001", email="jane.doe@example.com")


def test_profile_without_email() -> None:
    raw = {"user": {"_id": {"$oid": "abc"}}}
    assert Profile.from_api(raw).email is None


def test_profile_missing_id() -> None:
    with pytest.raises(WoltParseError):
        Profile.from_api({"user": {}})


def test_order_summary_from_api() -> None:
    raw = load_fixture("orders_in_progress.json")["orders"][0]
    assert OrderSummary.from_api(raw) == OrderSummary(
        purchase_id="6a0000000000000000000001",
        status=OrderStatus.IN_PROGRESS,
        venue_name="Test Venue",
        item_count=3,
    )


@pytest.mark.parametrize(
    ("raw_status", "expected"),
    [
        ("IN_PROGRESS", OrderStatus.IN_PROGRESS),
        ("DELIVERED", OrderStatus.DELIVERED),
        ("REJECTED", OrderStatus.REJECTED),
        ("SCHEDULED", OrderStatus.SCHEDULED),
        ("SOMETHING_NEW", OrderStatus.UNKNOWN),
    ],
)
def test_order_status_values(raw_status: str, expected: OrderStatus) -> None:
    raw = load_fixture("orders_idle.json")["orders"][0]
    raw["telemetry"]["order_status_type"] = raw_status
    assert OrderSummary.from_api(raw).status is expected


def test_order_summary_missing_field() -> None:
    with pytest.raises(WoltParseError):
        OrderSummary.from_api({"purchase_id": "x"})


def test_order_details_from_api() -> None:
    raw = load_fixture("order_details.json")["order_details"][0]
    details = OrderDetails.from_api(raw, poll_after_seconds=10)
    assert details.status == "ready"
    assert details.delivery_eta == datetime.fromtimestamp(1797960000, tz=UTC)
    assert details.latest_arrival_time == datetime.fromtimestamp(1797960600, tz=UTC)
    assert details.delivery_distance_m == 761
    assert details.poll_after_seconds == 10


def test_order_details_optional_fields_may_be_absent() -> None:
    raw = {"order_id": "o", "status": "ready", "venue_name": "V"}
    details = OrderDetails.from_api(raw, poll_after_seconds=None)
    assert details.delivery_eta is None
    assert details.delivery_distance_m is None
