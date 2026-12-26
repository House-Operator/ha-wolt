"""Print the pip requirements of Home Assistant's Bluetooth integration.

The Home Assistant test harness loads the `bluetooth` component, whose libraries
(bleak, habluetooth, ...) are pinned exactly in its manifest and are not installed
with `pytest-homeassistant-custom-component`. Reading them from the installed
Home Assistant keeps them in step with whatever harness version is pinned, so
Dependabot only has to bump the harness itself.

Usage:  python .github/scripts/ha_bluetooth_requirements.py | pip install -r /dev/stdin
"""

from __future__ import annotations

import json
from importlib.util import find_spec
from pathlib import Path


def main() -> None:
    """Print one requirement per line."""
    spec = find_spec("homeassistant")  # locate without importing it
    if spec is None or spec.origin is None:
        raise SystemExit("homeassistant is not installed")
    manifest = Path(spec.origin).parent / "components" / "bluetooth" / "manifest.json"
    for requirement in json.loads(manifest.read_text())["requirements"]:
        print(requirement)


if __name__ == "__main__":
    main()
