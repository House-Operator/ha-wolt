<img src="custom_components/wolt/brand/icon.png" alt="Wolt" width="96" align="right">

# Wolt for Home Assistant

An unofficial, community-made integration by [ogizhelev](https://github.com/ogizhelev) that tracks your [Wolt](https://wolt.com) orders in Home Assistant.
It is read-only: it never places, changes or cancels an order.

[![Open your Home Assistant instance and start setting up the Wolt integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wolt)
[![Open your Home Assistant instance and open this repository in the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=House-Operator&repository=ha-wolt&category=integration)

## Entities

| Entity | Description |
| --- | --- |
| Active order (binary sensor) | On while an order is in progress |
| Latest order status | `in_progress`, `delivered`, `rejected` or `scheduled` |
| Active orders | Number of orders in progress |
| Venue | Venue of the active order, otherwise of the latest order |
| Estimated arrival | Expected delivery time of the active order |
| Latest arrival | Latest time the active order is expected to arrive |
| Delivery distance | Distance in metres (diagnostic) |
| Delivery stage | Raw stage reported by Wolt, for example `ready` (diagnostic) |

Orders are polled every 60 seconds by default (configurable in the options). While an
order is in progress the integration follows the refresh interval Wolt reports for it,
at most every 10 seconds.

Courier position and live tracking stages are not supported yet.

## Installation

1. Add the repository to [HACS](https://hacs.xyz) as a custom repository of type
   *Integration* (or use the second button above), install **Wolt**, and restart
   Home Assistant. Without HACS, copy `custom_components/wolt` into your Home
   Assistant `custom_components` folder.
2. Use the first button above, or go to *Settings → Devices & services → Add
   integration → Wolt*. The button only works once the integration is installed.

Add the integration once per Wolt account.

## Authentication

Wolt has no public API, so the integration uses the same session as the website. You
paste the **refresh token** of a signed-in session once. The integration exchanges it
for short-lived access tokens and stores the rotated refresh token itself.

1. Sign in at <https://wolt.com> in your browser.
2. Open the developer console (F12, then *Console*) on any wolt.com page and run:

   ```js
   (() => {
     const WOLT_ORIGIN = "https://wolt.com";
     const COOKIE_NAME = "__wrtoken";

     const readCookie = (name) => {
       const prefix = `${name}=`;
       const pair = document.cookie
         .split(";")
         .map((part) => part.trim())
         .find((part) => part.startsWith(prefix));
       return pair ? decodeURIComponent(pair.slice(prefix.length)) : null;
     };

     // Wolt stores the token as a JSON string, so the cookie value is quoted.
     const parseToken = (raw) => {
       const token = JSON.parse(raw);
       return typeof token === "string" && token && !/\s/.test(token) ? token : null;
     };

     if (location.origin !== WOLT_ORIGIN) {
       console.log(`Open ${WOLT_ORIGIN} and sign in first.`);
       return;
     }

     try {
       const raw = readCookie(COOKIE_NAME);
       const token = raw === null ? null : parseToken(raw);
       console.log(token ?? "Refresh token not found. Sign in to Wolt and try again.");
     } catch {
       console.log("Unable to read the refresh token. Sign in to Wolt and try again.");
     }
   })();
   ```

3. Copy the printed token and paste it into the integration.

Alternatively copy the `__wrtoken` cookie value by hand from the developer tools
(*Application → Cookies → wolt.com*). Surrounding quotes are ignored.

Treat the token like a password: anyone who has it can read your orders. Do not use
the `converse-token:…` entries found in local storage. They belong to the support
chat widget and cannot call the Wolt API.

### Replacing the token

If Wolt revokes the session (for example after you sign out of wolt.com), Home
Assistant asks you to re-authenticate. You can also replace the token at any time:
open the integration, choose *Configure*, and paste a new refresh token. It must
belong to the same Wolt account.

## Releases

Releases are automatic. Every change merges as a squash commit whose subject is
the pull request title, and the title decides the version:

| PR title | Release |
|---|---|
| `feat: ...` | minor (`0.1.0` to `0.2.0`) |
| `fix:`, `perf:`, `revert:`, `security:`, `deps(security):` | patch |
| `feat!: ...` or `fix(scope)!: ...` (breaking) | major (minor while below 1.0) |
| `ci:`, `chore:`, `docs:`, `test:`, `build:`, `refactor:`, `style:`, `deps:` | none |

After a merge, the *Auto release* workflow tags the new version, writes
release notes from the merged PR titles and attaches `wolt.zip`, which is what
HACS installs. The version of record is the git tag; `manifest.json` in the
repository is not edited, the zip carries the released version. To see what
would be released without publishing, run the workflow manually with
*dry run*. A *PR title* check reports titles that are not in this form.

## Development

```
python3.14 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
python .github/scripts/ha_bluetooth_requirements.py | pip install -r /dev/stdin
pytest                    # whole ladder, fails below 90% line + branch coverage
pytest -m unit            # also: -m integration, -m e2e
ruff check . && ruff format --check . && pyright
```

The test ladder:

| Layer | Directory | What it covers |
|---|---|---|
| unit | `tests/unit` | API client, token handling, models, manifest and translation consistency |
| integration | `tests/integration` | config, re-auth and options flows, coordinator, entities and diagnostics inside a real Home Assistant |
| e2e | `tests/e2e` | whole user journeys (onboarding, a live delivery, token rotation, outage, revoked session, reload, removal) against a stateful fake of Wolt |

CI runs each layer as its own job, combines their coverage and enforces 90%. A
non-blocking `compat` job runs the suite against the newest Home Assistant test
harness and its pre-releases, and a weekly `Canary` run opens an issue when the
newest dependencies break something.

The API client lives in `custom_components/wolt/api/` and has no Home Assistant
dependency apart from its use of `aiohttp`.

## Disclaimer

Not affiliated with or endorsed by Wolt. The Wolt name and logo belong to Wolt Enterprises Oy and are used here only to identify the service this integration works with. The endpoints used are undocumented and may
change without notice.
