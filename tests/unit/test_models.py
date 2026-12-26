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

from ..conftest import load_fixture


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


@pytest.mark.parametrize("value", [5, None, 1.5, ["IN_PROGRESS"]])
def test_order_status_non_string_is_unknown(value: object) -> None:
    assert OrderStatus(value) is OrderStatus.UNKNOWN


@pytest.mark.parametrize("value", ["in_progress", "In_Progress", "IN_PROGRESS"])
def test_order_status_spelling_is_case_insensitive(value: str) -> None:
    assert OrderStatus(value) is OrderStatus.IN_PROGRESS


@pytest.mark.parametrize("items", [None, []])
def test_order_without_items_has_zero_count(items: object) -> None:
    raw = load_fixture("orders_idle.json")["orders"][0]
    raw["items"] = items
    assert OrderSummary.from_api(raw).item_count == 0


def test_order_item_without_count_counts_as_zero() -> None:
    raw = load_fixture("orders_idle.json")["orders"][0]
    raw["items"] = [{"count": 2}, {}]
    assert OrderSummary.from_api(raw).item_count == 2


@pytest.mark.parametrize("missing", ["purchase_id", "telemetry", "venue"])
def test_order_summary_requires_each_field(missing: str) -> None:
    raw = load_fixture("orders_idle.json")["orders"][0]
    del raw[missing]
    with pytest.raises(WoltParseError, match="Missing"):
        OrderSummary.from_api(raw)


@pytest.mark.parametrize("missing", ["order_id", "status", "venue_name"])
def test_order_details_requires_each_field(missing: str) -> None:
    raw = load_fixture("order_details.json")["order_details"][0]
    del raw[missing]
    with pytest.raises(WoltParseError, match=missing):
        OrderDetails.from_api(raw, poll_after_seconds=None)


@pytest.mark.parametrize("bad", ["tomorrow", 12, {"$date": "later"}, {}, None])
def test_malformed_timestamps_are_ignored(bad: object) -> None:
    raw = load_fixture("order_details.json")["order_details"][0]
    raw["delivery_eta"] = bad
    assert OrderDetails.from_api(raw, poll_after_seconds=None).delivery_eta is None


@pytest.mark.parametrize(("raw", "expected"), [(12.7, 12), ("far", None), (None, None)])
def test_delivery_distance_must_be_numeric(raw: object, expected: int | None) -> None:
    data = load_fixture("order_details.json")["order_details"][0]
    data["delivery_distance"] = raw
    assert OrderDetails.from_api(data, poll_after_seconds=None).delivery_distance_m == expected


@pytest.mark.parametrize("email", ["", None])
def test_profile_blank_email_is_none(email: str | None) -> None:
    raw = load_fixture("profile.json")
    raw["user"]["email"] = email
    assert Profile.from_api(raw).email is None


def test_models_are_immutable() -> None:
    profile = Profile.from_api(load_fixture("profile.json"))
    with pytest.raises(AttributeError):
        profile.user_id = "other"  # type: ignore[misc]
