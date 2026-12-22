<img src="custom_components/wolt/brand/icon.png" alt="Wolt" width="96" align="right">

# Wolt for Home Assistant

An unofficial, community-made integration by [ogizhelev](https://github.com/ogizhelev) that tracks your [Wolt](https://wolt.com) orders in Home Assistant.
It is read-only: it never places, changes or cancels an order.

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

Via [HACS](https://hacs.xyz): add this repository as a custom repository of type
*Integration*, install **Wolt**, and restart Home Assistant. Or copy
`custom_components/wolt` into your Home Assistant `custom_components` folder.

## Authentication

Wolt has no public API, so the integration uses the same session as the website. You
paste the **refresh token** of a signed-in session once; the integration exchanges it
for short-lived access tokens and stores the rotated refresh token itself.

1. Sign in at <https://wolt.com> in a browser.
2. Open the developer tools, then *Application* (Chrome) or *Storage* (Firefox), then
   *Cookies* for `wolt.com`.
3. Copy the value of the `__wrtoken` cookie.
4. Add the **Wolt** integration in Home Assistant and paste it.

Do not use the `converse-token:…` entries found in local storage. They belong to the
support chat widget and cannot call the Wolt API.

Signing out of wolt.com, or Wolt revoking the session, invalidates the token. Home
Assistant then asks you to re-authenticate.

Add the integration once per Wolt account.

## Development

```
python -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

The API client lives in `custom_components/wolt/api/` and has no Home Assistant
dependency apart from its use of `aiohttp`.

## Disclaimer

Not affiliated with or endorsed by Wolt. The Wolt name and logo belong to Wolt Enterprises Oy and are used here only to identify the service this integration works with. The endpoints used are undocumented and may
change without notice.
