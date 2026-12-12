"""Offline unit and HTTP integration tests for python-price-tracker-bot."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

from tracker_app.extractor import extract_product_from_html, parse_price_text
from tracker_app.notifiers import NotificationDispatcher
from tracker_app.server import create_server


class _MockStoreState:
    price = 199.99
    received_webhooks: list[dict] = []


class _MockStoreAndWebhook(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/product/headphones":
            html = f"""<!DOCTYPE html>
            <html><head>
              <title>Studio Headphones</title>
              <script type="application/ld+json">
              {{
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Pro Studio Headphones",
                "offers": {{
                  "@type": "Offer",
                  "price": "{_MockStoreState.price:.2f}",
                  "priceCurrency": "USD",
                  "availability": "https://schema.org/InStock"
                }}
              }}
              </script>
            </head><body><h1>Pro Studio Headphones</h1></body></html>"""
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/webhook":
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            _MockStoreState.received_webhooks.append(payload)
            self.send_response(200)
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()


class TestPriceTracker(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mock = ThreadingHTTPServer(("127.0.0.1", 0), _MockStoreAndWebhook)
        cls.mock_base = f"http://127.0.0.1:{cls.mock.server_address[1]}"
        cls.mock_thread = threading.Thread(target=cls.mock.serve_forever, daemon=True)
        cls.mock_thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.mock.shutdown()
        cls.mock.server_close()
        cls.mock_thread.join(timeout=2)

    def test_multi_currency_price_parser(self) -> None:
        self.assertEqual(parse_price_text("$1,299.99"), (1299.99, "USD"))
        self.assertEqual(parse_price_text("€49,95"), (49.95, "EUR"))
        self.assertEqual(parse_price_text("₦85,000"), (85000.0, "NGN"))
        self.assertEqual(parse_price_text("GBP 120.50"), (120.5, "GBP"))

    def test_html_extraction_strategies(self) -> None:
        meta_html = """<html><head>
            <meta property="og:title" content="Coffee Grinder" />
            <meta property="product:price:amount" content="64.50" />
            <meta property="product:price:currency" content="EUR" />
        </head><body></body></html>"""
        prod = extract_product_from_html(meta_html, "https://shop.test/grinder")
        self.assertEqual(prod.title, "Coffee Grinder")
        self.assertEqual(prod.price, 64.5)
        self.assertEqual(prod.currency, "EUR")
        self.assertEqual(prod.strategy, "meta-tags")

        css_html = '<html><head><title>Laptop</title></head><body><span class="deal-val">₦450,000</span></body></html>'
        prod2 = extract_product_from_html(css_html, "https://shop.test/laptop", custom_selector=".deal-val")
        self.assertEqual(prod2.price, 450000.0)
        self.assertEqual(prod2.currency, "NGN")

    def test_dynamic_price_drop_alert_and_deduplication(self) -> None:
        _MockStoreState.price = 199.99
        _MockStoreState.received_webhooks.clear()
        old_wh = os.environ.get("WEBHOOK_URL")
        old_desk = os.environ.get("DISABLE_DESKTOP_NOTIFY")
        os.environ["WEBHOOK_URL"] = f"{self.mock_base}/webhook"
        os.environ["DISABLE_DESKTOP_NOTIFY"] = "1"

        try:
            with tempfile.TemporaryDirectory() as tmp:
                server = create_server(
                    "127.0.0.1",
                    0,
                    db_path=Path(tmp) / "tracker.db",
                    start_scheduler=False,
                )
                base = f"http://127.0.0.1:{server.server_address[1]}"
                t = threading.Thread(target=server.serve_forever, daemon=True)
                t.start()
                try:
                    # Track product at $199.99 with target $160
                    req = Request(
                        f"{base}/api/products",
                        data=json.dumps(
                            {
                                "url": f"{self.mock_base}/product/headphones",
                                "target_price": 160.0,
                            }
                        ).encode("utf-8"),
                        method="POST",
                        headers={"Content-Type": "application/json"},
                    )
                    with urlopen(req) as resp:
                        self.assertEqual(resp.status, 201)
                        prod = json.loads(resp.read().decode("utf-8"))
                        pid = prod["id"]
                        self.assertEqual(prod["current_price"], 199.99)
                        self.assertEqual(prod["strategy"], "json-ld")

                    # Drop price to $149.99 -> should trigger webhook alert!
                    _MockStoreState.price = 149.99
                    req = Request(f"{base}/api/products/{pid}/check", data=b"{}", method="POST")
                    with urlopen(req) as resp:
                        res1 = json.loads(resp.read().decode("utf-8"))
                        self.assertTrue(res1["alert_sent"])
                        self.assertIn("webhook", res1["channels"])
                    self.assertEqual(len(_MockStoreState.received_webhooks), 1)

                    # Re-check at SAME price ($149.99) -> deduplicated, NO duplicate spam!
                    req = Request(f"{base}/api/products/{pid}/check", data=b"{}", method="POST")
                    with urlopen(req) as resp:
                        res2 = json.loads(resp.read().decode("utf-8"))
                        self.assertFalse(res2["alert_sent"])
                    self.assertEqual(len(_MockStoreState.received_webhooks), 1)

                    # History has 3 points
                    with urlopen(f"{base}/api/products/{pid}/history") as resp:
                        hist = json.loads(resp.read().decode("utf-8"))
                        self.assertEqual(len(hist["history"]), 3)
                finally:
                    server.shutdown()
                    server.server_close()
                    t.join(timeout=2)
        finally:
            if old_wh is None:
                os.environ.pop("WEBHOOK_URL", None)
            else:
                os.environ["WEBHOOK_URL"] = old_wh
            if old_desk is None:
                os.environ.pop("DISABLE_DESKTOP_NOTIFY", None)
            else:
                os.environ["DISABLE_DESKTOP_NOTIFY"] = old_desk


if __name__ == "__main__":
    unittest.main()
