"""HTTP server and REST API for PriceHawk Dashboard + background scheduler."""

from __future__ import annotations

import json
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from .notifiers import NotificationDispatcher
from .storage import PriceTrackerStore, TrackerScheduler

STATIC_DIR = Path(__file__).parent / "static"


class TrackerHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        store: PriceTrackerStore,
        dispatcher: NotificationDispatcher,
        start_scheduler: bool = True,
    ) -> None:
        self.store = store
        self.dispatcher = dispatcher
        self.scheduler: TrackerScheduler | None = None
        super().__init__(server_address, TrackerRequestHandler)
        if start_scheduler:
            self.scheduler = TrackerScheduler(store, dispatcher, tick_seconds=30.0)
            self.scheduler.start()

    def server_close(self) -> None:
        if self.scheduler:
            self.scheduler.stop()
        super().server_close()


class TrackerRequestHandler(BaseHTTPRequestHandler):
    server: TrackerHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _send_bytes(
        self, body: bytes, content_type: str, status: int = HTTPStatus.OK
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        self._send_bytes(
            json.dumps(payload).encode("utf-8"),
            "application/json; charset=utf-8",
            status=status,
        )

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object.")
        return data

    def _serve_static(self, rel_path: str) -> None:
        clean = "index.html" if rel_path in ("", "/") else rel_path.lstrip("/")
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return
        ctype, _ = mimetypes.guess_type(str(target))
        self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        store = self.server.store

        if path == "/api/products":
            self._send_json({"products": store.list_products()})
            return

        m = re.fullmatch(r"/api/products/(\d+)/history", path)
        if m:
            pid = int(m.group(1))
            prod = store.get_product(pid)
            if not prod:
                self._send_json({"error": "Product not found"}, status=HTTPStatus.NOT_FOUND)
                return
            self._send_json(
                {"product": prod, "history": store.get_price_history(pid)}
            )
            return

        if path == "/api/alerts":
            self._send_json({"alerts": store.list_alerts()})
            return

        if path == "/api/notifiers":
            self._send_json({"channels": self.server.dispatcher.channel_status()})
            return

        self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        store = self.server.store
        dispatcher = self.server.dispatcher

        try:
            body = self._read_json()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        try:
            if path == "/api/products":
                prod = store.add_product(
                    url=str(body.get("url", "")),
                    target_price=body.get("target_price"),
                    drop_percent=float(body.get("drop_percent", 5.0)),
                    custom_selector=str(body.get("custom_selector", "")),
                    check_interval_minutes=int(body.get("check_interval_minutes", 30)),
                    title_override=str(body.get("title", "")),
                    fetch_now=bool(body.get("fetch_now", True)),
                )
                self._send_json(prod, status=HTTPStatus.CREATED)
                return

            m = re.fullmatch(r"/api/products/(\d+)/check", path)
            if m:
                res = store.check_product(int(m.group(1)), dispatcher=dispatcher)
                self._send_json(res)
                return

            if path == "/api/products/check-all":
                results = store.check_due_products(dispatcher=dispatcher, force_all=True)
                self._send_json({"checked": len(results), "results": results})
                return

            if path == "/api/notifiers/test":
                channels = dispatcher.send(
                    title="PriceHawk Test Alert",
                    message="Your PriceHawk price tracker alert channels are working!",
                )
                self._send_json({"sent_channels": channels})
                return

        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        except requests.RequestException as exc:
            self._send_json({"error": f"Failed to fetch URL: {exc}"}, status=HTTPStatus.BAD_GATEWAY)
            return

        self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)

    def do_PATCH(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/products/(\d+)", path)
        if not m:
            self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)
            return
        try:
            body = self._read_json()
            updated = self.server.store.update_product(int(m.group(1)), body)
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not updated:
            self._send_json({"error": "Product not found"}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_json(updated)

    def do_DELETE(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/products/(\d+)", path)
        if not m:
            self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)
            return
        if not self.server.store.delete_product(int(m.group(1))):
            self._send_json({"error": "Product not found"}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_json({"deleted": True})


def create_server(
    host: str = "127.0.0.1",
    port: int = 8006,
    db_path: str | Path = "data/tracker.db",
    start_scheduler: bool = True,
) -> TrackerHTTPServer:
    store = PriceTrackerStore(db_path=db_path)
    dispatcher = NotificationDispatcher()
    return TrackerHTTPServer(
        (host, port),
        store=store,
        dispatcher=dispatcher,
        start_scheduler=start_scheduler,
    )
