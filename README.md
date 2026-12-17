# PriceHawk Commerce Watch (`python-price-tracker-bot`)

A FastAPI + `curl_cffi` retail price tracker featuring a Modern Commerce Ivory & Market Green/Crimson dashboard, inline sparklines, interactive SVG price history charts, a built-in demo storefront simulator, background alert scheduler, and multi-channel notifications.

## Features

- **Resilient Product Extraction (`curl_cffi` + `lxml`)**: Fetches retail URLs with Chrome TLS fingerprint impersonation (`curl_cffi`) and parses prices via:
  1. Custom CSS selectors
  2. Schema.org `application/ld+json` `Product` / `Offer`
  3. Open Graph / product `<meta>` tags
  4. Common retail selectors across `$`, `€`, `£`, `₦`, `¥`, `₹` (US & EU number formatting)
- **Built-In Demo Storefront**: Click **Track Demo Store Item** and **Simulate Drop** directly in the UI to test live extraction, sparklines, target-price matching, and deduplicated alerts offline.
- **Smart Alert Deduplication**: Evaluates target prices, percentage drops, and restocks without repeating alerts at identical price points.
- **FastAPI OpenAPI Docs**: Pydantic v2 REST endpoints documented at `/docs`.

## Setup & Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py web
```

Opens at `http://127.0.0.1:8006` (`http://127.0.0.1:8006/docs`).

## Tests

```bash
.venv/bin/pytest -v tests/test_tracker.py
```
