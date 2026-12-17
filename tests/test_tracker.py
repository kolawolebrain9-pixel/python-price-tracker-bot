"""Pytest suite for PriceHawk FastAPI + curl_cffi Price Tracker."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from tracker_app.api import create_app
from tracker_app.extractor import extract_product_from_html, parse_price_text


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DISABLE_DESKTOP_NOTIFY", "1")
    app = create_app(db_path=tmp_path / "test_tracker.db", start_scheduler=False)
    with TestClient(app) as tc:
        yield tc


def test_currency_parsing_and_cascading_extractors() -> None:
    assert parse_price_text("$1,299.99") == (1299.99, "USD")
    assert parse_price_text("€49,95") == (49.95, "EUR")
    assert parse_price_text("₦85,000") == (85000.0, "NGN")
    assert parse_price_text("£1.249,50") == (1249.5, "GBP")

    ld_html = """
    <html><head>
      <title>Headphones</title>
      <script type="application/ld+json">
      {"@type": "Product", "name": "Studio Cans", "offers": {"price": "199.95", "priceCurrency": "USD", "availability": "InStock"}}
      </script>
    </head><body></body></html>
    """
    ld = extract_product_from_html(ld_html, "https://shop.example.com/item")
    assert ld.price == 199.95
    assert ld.strategy == "json-ld"

    meta_html = """
    <html><head>
      <title>Espresso Kettle</title>
      <meta property="og:price:amount" content="89.50" />
      <meta property="og:price:currency" content="EUR" />
    </head><body></body></html>
    """
    meta = extract_product_from_html(meta_html, "https://shop.example.com/kettle")
    assert meta.price == 89.5
    assert meta.currency == "EUR"
    assert meta.strategy == "meta-tags"

    css_html = '<html><body><span class="custom-tag">$42.00</span></body></html>'
    css = extract_product_from_html(css_html, "https://shop.example.com/mug", custom_selector=".custom-tag")
    assert css.price == 42.0
    assert css.strategy == "css:.custom-tag"


def test_fastapi_watchlist_demo_drop_alert_and_dedup(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.get("/").status_code == 200
    assert "/api/products" in client.get("/openapi.json").json()["paths"]

    # Route extractor fetches inside TestClient directly to the built-in FastAPI demo storefront
    def fake_fetch(url: str, *, custom_selector: str = "", timeout: float = 15.0):
        resp = client.get(url.replace("http://testserver", ""))
        resp.raise_for_status()
        return extract_product_from_html(resp.text, url, custom_selector=custom_selector)

    monkeypatch.setattr("tracker_app.storage.fetch_product_price", fake_fetch)

    created = client.post(
        "/api/products",
        json={
            "url": "http://testserver/demo/product/sony-xm5",
            "target_price": 310.0,
            "drop_percent": 5.0,
            "check_interval_minutes": 15,
        },
    )
    assert created.status_code == 201
    prod = created.json()
    prod_id = prod["id"]
    assert prod["current_price"] == 349.99
    assert prod["target_met"] is False

    # Simulate 15% drop on demo store -> $297.49 (<= target $310)
    drop = client.post("/api/demo/drop/sony-xm5")
    assert drop.status_code == 200
    assert drop.json()["new_price"] == 297.49

    chk1 = client.post(f"/api/products/{prod_id}/check").json()
    assert chk1["alert_sent"] is True
    assert chk1["product"]["target_met"] is True
    assert chk1["product"]["current_price"] == 297.49

    # Deduplication: re-checking identical price must NOT re-alert
    chk2 = client.post(f"/api/products/{prod_id}/check").json()
    assert chk2["alert_sent"] is False

    hist = client.get(f"/api/products/{prod_id}/history").json()
    assert len(hist["history"]) == 3

    alerts = client.get("/api/alerts").json()["alerts"]
    assert len(alerts) == 1


def test_channels_and_stats_endpoints(client: TestClient) -> None:
    stats = client.get("/api/stats").json()
    assert stats["total_products"] == 0

    chans = client.get("/api/channels").json()["channels"]
    assert len(chans) == 5

    test_res = client.post("/api/channels/test", json={"message": "Ping"})
    assert test_res.status_code == 200
    assert "sent" in test_res.json()
