"""SQLite time-series price storage, alert deduplication, and background monitoring bot."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterator

from .extractor import ExtractedProduct, fetch_product_price, validate_url
from .notifiers import NotificationDispatcher


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


class PriceTrackerStore:
    def __init__(self, db_path: str | Path = "data/tracker.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    current_price REAL,
                    initial_price REAL,
                    lowest_price REAL,
                    highest_price REAL,
                    target_price REAL,
                    drop_percent REAL NOT NULL DEFAULT 5.0,
                    custom_selector TEXT NOT NULL DEFAULT '',
                    check_interval_minutes INTEGER NOT NULL DEFAULT 30,
                    in_stock INTEGER NOT NULL DEFAULT 1,
                    image_url TEXT NOT NULL DEFAULT '',
                    strategy TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    last_checked_at TEXT,
                    last_alerted_price REAL,
                    last_error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL,
                    price REAL NOT NULL,
                    in_stock INTEGER NOT NULL DEFAULT 1,
                    checked_at TEXT NOT NULL,
                    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS alerts_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    old_price REAL,
                    new_price REAL NOT NULL,
                    channels TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_history_prod ON price_history(product_id);
                """
            )

    def _serialize_product(self, row: sqlite3.Row) -> dict[str, Any]:
        cur = row["current_price"]
        init = row["initial_price"]
        delta_pct = None
        if cur is not None and init and init > 0:
            delta_pct = round(((cur - init) / init) * 100, 2)
        target = row["target_price"]
        target_met = bool(cur is not None and target is not None and cur <= target)

        return {
            "id": row["id"],
            "url": row["url"],
            "title": row["title"],
            "currency": row["currency"],
            "current_price": cur,
            "initial_price": init,
            "lowest_price": row["lowest_price"],
            "highest_price": row["highest_price"],
            "target_price": target,
            "drop_percent": row["drop_percent"],
            "custom_selector": row["custom_selector"],
            "check_interval_minutes": row["check_interval_minutes"],
            "in_stock": bool(row["in_stock"]),
            "image_url": row["image_url"],
            "strategy": row["strategy"],
            "active": bool(row["active"]),
            "target_met": target_met,
            "delta_percent": delta_pct,
            "last_checked_at": row["last_checked_at"],
            "last_alerted_price": row["last_alerted_price"],
            "last_error": row["last_error"],
            "created_at": row["created_at"],
        }

    # ── Products CRUD ───────────────────────────────────────────────────────

    def add_product(
        self,
        *,
        url: str,
        target_price: float | None = None,
        drop_percent: float = 5.0,
        custom_selector: str = "",
        check_interval_minutes: int = 30,
        title_override: str = "",
        fetch_now: bool = True,
    ) -> dict[str, Any]:
        clean_url = validate_url(url)
        extracted: ExtractedProduct | None = None
        if fetch_now:
            extracted = fetch_product_price(clean_url, custom_selector=custom_selector)

        now = _now_iso()
        title = title_override.strip() or (extracted.title if extracted else clean_url)
        price = extracted.price if extracted else None
        currency = extracted.currency if extracted else "USD"
        in_stock = int(extracted.in_stock) if extracted else 1
        img = extracted.image_url if extracted else ""
        strategy = extracted.strategy if extracted else ""

        with self._connect() as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO products (
                        url, title, currency, current_price, initial_price,
                        lowest_price, highest_price, target_price, drop_percent,
                        custom_selector, check_interval_minutes, in_stock,
                        image_url, strategy, active, last_checked_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        clean_url,
                        title,
                        currency,
                        price,
                        price,
                        price,
                        price,
                        float(target_price) if target_price not in (None, "") else None,
                        max(0.5, float(drop_percent)),
                        custom_selector.strip(),
                        max(1, int(check_interval_minutes)),
                        in_stock,
                        img,
                        strategy,
                        now if extracted else None,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("This product URL is already being tracked.") from exc
            prod_id = cur.lastrowid
            if price is not None:
                conn.execute(
                    "INSERT INTO price_history (product_id, price, in_stock, checked_at) VALUES (?, ?, ?, ?)",
                    (prod_id, price, in_stock, now),
                )

        prod = self.get_product(prod_id)
        assert prod is not None
        return prod

    def list_products(self, *, include_sparkline: bool = False) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
            products = [self._serialize_product(r) for r in rows]
            if include_sparkline and products:
                hist_rows = conn.execute(
                    "SELECT product_id, price FROM price_history ORDER BY id ASC"
                ).fetchall()
                by_prod: dict[int, list[float]] = {}
                for hr in hist_rows:
                    by_prod.setdefault(hr["product_id"], []).append(hr["price"])
                for p in products:
                    p["sparkline"] = by_prod.get(p["id"], [])[-12:]
            return products

    def get_overview_stats(self) -> dict[str, Any]:
        products = self.list_products()
        total = len(products)
        active = sum(1 for p in products if p["active"])
        target_met = sum(1 for p in products if p["target_met"])
        deltas = [p["delta_percent"] for p in products if p["delta_percent"] is not None]
        avg_delta = round(sum(deltas) / len(deltas), 2) if deltas else 0.0
        with self._connect() as conn:
            total_alerts = conn.execute("SELECT COUNT(*) FROM alerts_log").fetchone()[0]
        return {
            "total_products": total,
            "active_products": active,
            "target_met_count": target_met,
            "total_alerts": total_alerts,
            "avg_delta_percent": avg_delta,
        }

    def get_product(self, product_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            return self._serialize_product(row) if row else None

    def update_product(self, product_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_product(product_id)
        if not existing:
            return None
        target = (
            (float(data["target_price"]) if data["target_price"] not in (None, "") else None)
            if "target_price" in data
            else existing["target_price"]
        )
        drop_pct = (
            max(0.5, float(data["drop_percent"]))
            if "drop_percent" in data
            else existing["drop_percent"]
        )
        interval = (
            max(1, int(data["check_interval_minutes"]))
            if "check_interval_minutes" in data
            else existing["check_interval_minutes"]
        )
        active = int(bool(data["active"])) if "active" in data else int(existing["active"])
        selector = (
            str(data["custom_selector"]).strip()
            if "custom_selector" in data
            else existing["custom_selector"]
        )
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE products
                SET target_price = ?, drop_percent = ?, check_interval_minutes = ?,
                    active = ?, custom_selector = ?
                WHERE id = ?
                """,
                (target, drop_pct, interval, active, selector, product_id),
            )
        return self.get_product(product_id)

    def delete_product(self, product_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            return cur.rowcount > 0

    def get_price_history(self, product_id: int, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, price, in_stock, checked_at
                FROM price_history
                WHERE product_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (product_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_alerts(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT a.id, a.product_id, p.title, p.currency, p.url,
                       a.reason, a.old_price, a.new_price, a.channels, a.created_at
                FROM alerts_log a
                JOIN products p ON p.id = a.product_id
                ORDER BY a.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Check & Alert Evaluation ────────────────────────────────────────────

    def check_product(
        self,
        product_id: int,
        dispatcher: NotificationDispatcher | None = None,
    ) -> dict[str, Any]:
        prod = self.get_product(product_id)
        if not prod:
            raise ValueError("Product not found.")

        now = _now_iso()
        try:
            extracted = fetch_product_price(
                prod["url"], custom_selector=prod["custom_selector"]
            )
        except Exception as exc:  # noqa: BLE001
            with self._connect() as conn:
                conn.execute(
                    "UPDATE products SET last_checked_at = ?, last_error = ? WHERE id = ?",
                    (now, str(exc)[:300], product_id),
                )
            return {"product": self.get_product(product_id), "alert_sent": False, "error": str(exc)}

        old_price = prod["current_price"]
        new_price = extracted.price
        init_price = prod["initial_price"] if prod["initial_price"] is not None else new_price
        low = min(prod["lowest_price"], new_price) if prod["lowest_price"] is not None else new_price
        high = max(prod["highest_price"], new_price) if prod["highest_price"] is not None else new_price

        # Determine if an alert should fire (with deduplication against last_alerted_price)
        reasons: list[str] = []
        last_alerted = prod["last_alerted_price"]
        if prod["target_price"] is not None and new_price <= prod["target_price"]:
            if last_alerted is None or new_price < last_alerted:
                reasons.append(f"Target price reached ({extracted.currency} {new_price:,.2f} <= {prod['target_price']:,.2f})")

        if old_price and new_price < old_price:
            pct_drop = ((old_price - new_price) / old_price) * 100
            if pct_drop >= prod["drop_percent"] and (last_alerted is None or new_price < last_alerted):
                reasons.append(f"Dropped {pct_drop:.1f}% ({old_price:,.2f} → {new_price:,.2f})")

        if not prod["in_stock"] and extracted.in_stock:
            reasons.append("Back in stock!")

        alert_sent = False
        channels: list[str] = []
        new_last_alerted = last_alerted

        if reasons:
            reason_text = "; ".join(reasons)
            if dispatcher:
                channels = dispatcher.send(
                    title=f"Price Alert: {prod['title'][:60]}",
                    message=f"{reason_text}\nCurrent price: {extracted.currency} {new_price:,.2f}",
                    product_url=prod["url"],
                    extra={
                        "product_id": product_id,
                        "old_price": old_price,
                        "new_price": new_price,
                        "currency": extracted.currency,
                    },
                )
            alert_sent = True
            new_last_alerted = new_price

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE products
                SET title = ?, currency = ?, current_price = ?, initial_price = ?,
                    lowest_price = ?, highest_price = ?, in_stock = ?,
                    image_url = CASE WHEN ? != '' THEN ? ELSE image_url END,
                    strategy = ?, last_checked_at = ?, last_alerted_price = ?, last_error = ''
                WHERE id = ?
                """,
                (
                    prod["title"] if prod["title"] != prod["url"] else extracted.title,
                    extracted.currency,
                    new_price,
                    init_price,
                    low,
                    high,
                    int(extracted.in_stock),
                    extracted.image_url,
                    extracted.image_url,
                    extracted.strategy,
                    now,
                    new_last_alerted,
                    product_id,
                ),
            )
            conn.execute(
                "INSERT INTO price_history (product_id, price, in_stock, checked_at) VALUES (?, ?, ?, ?)",
                (product_id, new_price, int(extracted.in_stock), now),
            )
            if alert_sent:
                conn.execute(
                    """
                    INSERT INTO alerts_log (product_id, reason, old_price, new_price, channels, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (product_id, "; ".join(reasons), old_price, new_price, ",".join(channels), now),
                )

        return {
            "product": self.get_product(product_id),
            "alert_sent": alert_sent,
            "channels": channels,
            "error": None,
        }

    def check_due_products(
        self,
        dispatcher: NotificationDispatcher | None = None,
        *,
        force_all: bool = False,
    ) -> list[dict[str, Any]]:
        now = datetime.now()
        results: list[dict[str, Any]] = []
        for prod in self.list_products():
            if not prod["active"]:
                continue
            due = force_all or not prod["last_checked_at"]
            if not due and prod["last_checked_at"]:
                try:
                    last_dt = datetime.fromisoformat(prod["last_checked_at"])
                    due = now >= last_dt + timedelta(minutes=prod["check_interval_minutes"])
                except ValueError:
                    due = True
            if due:
                results.append(self.check_product(prod["id"], dispatcher=dispatcher))
        return results


class TrackerScheduler(threading.Thread):
    """Background daemon that periodically checks products due for polling."""

    def __init__(
        self,
        store: PriceTrackerStore,
        dispatcher: NotificationDispatcher,
        tick_seconds: float = 30.0,
    ) -> None:
        super().__init__(daemon=True)
        self.store = store
        self.dispatcher = dispatcher
        self.tick_seconds = max(5.0, float(tick_seconds))
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.store.check_due_products(self.dispatcher, force_all=False)
            except Exception:  # noqa: BLE001
                pass
            self._stop_event.wait(self.tick_seconds)
