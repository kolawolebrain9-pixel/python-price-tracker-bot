"""FastAPI backend, background scheduler, and built-in demo storefront for PriceHawk."""

from __future__ import annotations

from contextlib import asynccontextmanager
import html
import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response

from .notifiers import NotificationDispatcher
from .schemas import ProductCreate, ProductUpdate, TestAlertRequest
from .storage import PriceTrackerStore, TrackerScheduler

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _initial_demo_catalog() -> dict[str, dict[str, Any]]:
    return {
        "sony-xm5": {
            "slug": "sony-xm5",
            "title": "Sony WH-1000XM5 Wireless Noise-Canceling Headphones",
            "price": 349.99,
            "currency": "USD",
            "in_stock": True,
        },
        "espresso-pro": {
            "slug": "espresso-pro",
            "title": "Barista Pro Dual-Boiler Espresso Machine",
            "price": 599.00,
            "currency": "USD",
            "in_stock": True,
        },
    }


def _demo_html(item: dict[str, Any], page_url: str) -> str:
    safe_title = html.escape(item["title"])
    price_str = f"{item['price']:.2f}"
    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": item["title"],
            "offers": {
                "@type": "Offer",
                "price": price_str,
                "priceCurrency": item["currency"],
                "availability": (
                    "https://schema.org/InStock"
                    if item["in_stock"]
                    else "https://schema.org/OutOfStock"
                ),
            },
        }
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{safe_title} · Demo Store</title>
  <meta property="og:title" content="{safe_title}" />
  <meta property="product:price:amount" content="{price_str}" />
  <meta property="product:price:currency" content="{item['currency']}" />
  <script type="application/ld+json">{ld_json}</script>
</head>
<body style="font-family:system-ui,sans-serif;max-width:680px;margin:3rem auto;padding:1.5rem;">
  <h1>{safe_title}</h1>
  <p class="price" style="font-size:1.8rem;font-weight:700;color:#047857;">${price_str}</p>
  <p>URL: <code>{html.escape(page_url)}</code></p>
  <p>Availability: {"In Stock" if item["in_stock"] else "Out of Stock"}</p>
</body>
</html>"""


def create_app(
    db_path: str | Path | None = None,
    *,
    start_scheduler: bool = True,
) -> FastAPI:
    resolved_db = Path(
        db_path or os.environ.get("PRICEHAWK_DB", "data/tracker.db")
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = PriceTrackerStore(db_path=resolved_db)
        dispatcher = NotificationDispatcher()
        scheduler: TrackerScheduler | None = None
        if start_scheduler:
            scheduler = TrackerScheduler(store, dispatcher, tick_seconds=30.0)
            scheduler.start()
        app.state.store = store
        app.state.dispatcher = dispatcher
        app.state.scheduler = scheduler
        app.state.demo_catalog = _initial_demo_catalog()
        try:
            yield
        finally:
            if scheduler:
                scheduler.stop()
                scheduler.join(timeout=2)

    app = FastAPI(
        title="PriceHawk Commerce Watch API",
        version="2.0.0",
        description="Automated price monitoring with curl_cffi TLS impersonation, SVG history, and alert deduplication.",
        lifespan=lifespan,
    )

    def get_store(request: Request) -> PriceTrackerStore:
        return request.app.state.store

    def get_dispatcher(request: Request) -> NotificationDispatcher:
        return request.app.state.dispatcher

    # ── Static Frontend ─────────────────────────────────────────────────────

    @app.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/styles.css", include_in_schema=False)
    def serve_css() -> FileResponse:
        return FileResponse(STATIC_DIR / "styles.css", media_type="text/css")

    @app.get("/app.js", include_in_schema=False)
    def serve_js() -> FileResponse:
        return FileResponse(STATIC_DIR / "app.js", media_type="application/javascript")

    @app.get("/favicon.ico", include_in_schema=False)
    def serve_favicon() -> Response:
        return Response(status_code=204)

    # ── Health & Overview ───────────────────────────────────────────────────

    @app.get("/api/health")
    def health(request: Request) -> dict[str, Any]:
        stats = get_store(request).get_overview_stats()
        return {"status": "ok", **stats}

    @app.get("/api/stats")
    def get_stats(request: Request) -> dict[str, Any]:
        return get_store(request).get_overview_stats()

    # ── Demo Storefront (for offline/sandbox verification & trials) ──────────

    @app.get("/demo/product/{slug}", response_class=HTMLResponse, include_in_schema=False)
    def demo_product_page(slug: str, request: Request) -> HTMLResponse:
        item = request.app.state.demo_catalog.get(slug)
        if not item:
            raise HTTPException(status_code=404, detail="Demo product not found.")
        return HTMLResponse(_demo_html(item, str(request.url)))

    @app.post("/api/demo/drop/{slug}")
    def demo_drop_price(slug: str, request: Request) -> dict[str, Any]:
        item = request.app.state.demo_catalog.get(slug)
        if not item:
            raise HTTPException(status_code=404, detail="Demo product not found.")
        old_price = item["price"]
        item["price"] = round(max(1.0, old_price * 0.85), 2)
        return {"slug": slug, "old_price": old_price, "new_price": item["price"]}

    # ── Products & Checks ───────────────────────────────────────────────────

    @app.get("/api/products")
    def list_products(request: Request) -> dict[str, Any]:
        store = get_store(request)
        return {
            "products": store.list_products(include_sparkline=True),
            "stats": store.get_overview_stats(),
        }

    @app.post("/api/products", status_code=201)
    def create_product(payload: ProductCreate, request: Request) -> dict[str, Any]:
        store = get_store(request)
        try:
            prod = store.add_product(
                url=payload.url,
                target_price=payload.target_price,
                drop_percent=payload.drop_percent,
                custom_selector=payload.custom_selector,
                check_interval_minutes=payload.check_interval_minutes,
                title_override=payload.title_override,
                fetch_now=True,
            )
            prod["sparkline"] = [prod["current_price"]] if prod["current_price"] else []
            return prod
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/products/{product_id}")
    def get_product(product_id: int, request: Request) -> dict[str, Any]:
        prod = get_store(request).get_product(product_id)
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found.")
        return prod

    @app.patch("/api/products/{product_id}")
    def update_product(
        product_id: int,
        payload: ProductUpdate,
        request: Request,
    ) -> dict[str, Any]:
        updated = get_store(request).update_product(
            product_id, payload.model_dump(exclude_unset=True)
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Product not found.")
        return updated

    @app.delete("/api/products/{product_id}")
    def delete_product(product_id: int, request: Request) -> dict[str, Any]:
        if not get_store(request).delete_product(product_id):
            raise HTTPException(status_code=404, detail="Product not found.")
        return {"deleted": True, "id": product_id}

    @app.post("/api/products/{product_id}/check")
    def check_single_product(product_id: int, request: Request) -> dict[str, Any]:
        store = get_store(request)
        try:
            return store.check_product(product_id, dispatcher=get_dispatcher(request))
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/check-all")
    def check_all_products(request: Request) -> dict[str, Any]:
        results = get_store(request).check_due_products(
            dispatcher=get_dispatcher(request), force_all=True
        )
        return {"checked": len(results), "results": results}

    @app.get("/api/products/{product_id}/history")
    def product_history(product_id: int, request: Request) -> dict[str, Any]:
        store = get_store(request)
        prod = store.get_product(product_id)
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found.")
        return {
            "product": prod,
            "history": store.get_price_history(product_id),
        }

    # ── Alerts & Notification Channels ──────────────────────────────────────

    @app.get("/api/alerts")
    def list_alerts(request: Request) -> dict[str, Any]:
        return {"alerts": get_store(request).list_alerts()}

    @app.get("/api/channels")
    def list_channels(request: Request) -> dict[str, Any]:
        return {"channels": get_dispatcher(request).channel_status()}

    @app.post("/api/channels/test")
    def test_channels(payload: TestAlertRequest, request: Request) -> dict[str, Any]:
        sent = get_dispatcher(request).send(
            title="PriceHawk Test Notification",
            message=payload.message,
        )
        return {"sent": sent}

    return app
