# Python Price Tracker Bot (PriceHawk)

A resilient, standalone Python price-monitoring bot featuring a **Web Dashboard with SVG price-history charts**, a **headless background scheduler**, **CLI**, universal multi-strategy price extraction, smart alert deduplication, and plug-and-play notification channels.

## Features

- **Works Standalone Out of the Box**: No third-party bot account required — monitor products via the Web Dashboard (`http://127.0.0.1:8006`), background scheduler, and native desktop notifications.
- **Universal 4-Stage Price Extractor**:
  1. Custom CSS selector override (if provided)
  2. Schema.org `application/ld+json` `Product` / `Offer` structured data
  3. Open Graph / product `<meta>` tags
  4. Common e-commerce store selectors (Amazon, eBay, Shopify, WooCommerce, generic)
- **Multi-Currency Parser**: Handles `$`, `€`, `£`, `₦` (NGN), `¥`, `₹`, plus US (`1,299.99`) and European (`1.299,99`) formatting.
- **Smart Alert Deduplication**: Alerts on target price hit, percentage drop, or back-in-stock — remembers `last_alerted_price` so you never get spammed on consecutive checks.
- **Plug-and-Play Notifiers** (configure any combination in `.env`):
  - Native **Desktop Notifications**
  - **ntfy.sh** instant phone push notifications (no account required)
  - **Discord / Slack / Generic JSON Webhooks**
  - **Email (SMTP)**
  - **Telegram** (optional)

## Quick Start

```bash
git clone https://github.com/kolawolebrain9-pixel/python-price-tracker-bot.git
cd python-price-tracker-bot
pip install -r requirements.txt

# Optional: configure email, ntfy.sh, Discord webhook, or Telegram
cp .env.example .env

# Run Web Dashboard + Background Bot
python3 app.py web
```

### Headless Bot & CLI

```bash
python3 app.py add "https://example.com/product" --target 49.99 --interval 15
python3 app.py check --all
python3 app.py daemon
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
