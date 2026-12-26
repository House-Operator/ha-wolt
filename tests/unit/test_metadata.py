"""Static checks on the files Home Assistant and HACS read."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from homeassistant.config_entries import HANDLERS

from custom_components.wolt.binary_sensor import DESCRIPTION
from custom_components.wolt.config_flow import WoltConfigFlow
from custom_components.wolt.const import DOMAIN, PLATFORMS
from custom_components.wolt.sensor import SENSORS

ROOT = Path(__file__).resolve().parents[2]
COMPONENT = ROOT / "custom_components" / DOMAIN


def _json(path: Path) -> dict:
    return json.loads(path.read_text())


def test_manifest_is_consistent() -> None:
    manifest = _json(COMPONENT / "manifest.json")
    assert manifest["domain"] == DOMAIN == COMPONENT.name
    assert manifest["config_flow"] is True
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert manifest["documentation"].startswith("https://github.com/")
    assert manifest["issue_tracker"].startswith(manifest["documentation"])
    assert manifest["codeowners"]
    assert manifest["requirements"] == []


def test_hacs_manifest_names_the_integration() -> None:
    hacs = _json(ROOT / "hacs.json")
    assert hacs["name"] == _json(COMPONENT / "manifest.json")["name"]


def test_strings_and_english_translation_are_identical() -> None:
    assert _json(COMPONENT / "strings.json") == _json(COMPONENT / "translations" / "en.json")


def test_every_entity_has_a_translation() -> None:
    entity = _json(COMPONENT / "strings.json")["entity"]
    assert {d.translation_key for d in SENSORS} <= set(entity["sensor"])
    assert DESCRIPTION.translation_key in entity["binary_sensor"]
    for platform, keys in entity.items():
        for key, value in keys.items():
            assert value["name"], f"{platform}.{key}"


def test_enum_sensor_states_are_all_translated() -> None:
    sensor = _json(COMPONENT / "strings.json")["entity"]["sensor"]["order_status"]
    status = next(d for d in SENSORS if d.key == "order_status")
    assert set(status.options or []) == set(sensor["state"])


def test_sensor_keys_are_unique() -> None:
    keys = [d.key for d in SENSORS]
    assert len(keys) == len(set(keys))


def test_every_flow_error_and_abort_reason_is_translated() -> None:
    strings = _json(COMPONENT / "strings.json")
    config_src = (COMPONENT / "config_flow.py").read_text()
    for code in ("invalid_auth", "cannot_connect", "wrong_account"):
        assert f'"{code}"' in config_src
        assert code in strings["config"]["error"]
        assert code in strings["options"]["error"]
    assert "already_configured" in strings["config"]["abort"]
    assert "reauth_successful" in strings["config"]["abort"]
    assert "wrong_account" in strings["config"]["abort"]


@pytest.mark.parametrize("step", ["user", "reauth_confirm"])
def test_config_steps_have_titles_and_labels(step: str) -> None:
    node = _json(COMPONENT / "strings.json")["config"]["step"][step]
    assert node["title"]
    assert "{docs_url}" in node["description"]
    assert "refresh_token" in node["data"]


def test_platforms_have_modules() -> None:
    for platform in PLATFORMS:
        assert (COMPONENT / f"{platform.value}.py").exists()


def test_flow_handler_is_registered_for_the_domain() -> None:
    assert HANDLERS[DOMAIN] is WoltConfigFlow
    assert WoltConfigFlow.VERSION == 1


def test_brand_icon_ships() -> None:
    assert (COMPONENT / "brand" / "icon.png").stat().st_size > 0
