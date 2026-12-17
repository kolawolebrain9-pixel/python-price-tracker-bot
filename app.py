#!/usr/bin/env python3
"""Unified Web Dashboard + Background Daemon + CLI for PriceHawk."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import threading
import time
import webbrowser


def _ensure_venv() -> None:
    try:
        import fastapi  # noqa: F401
        import httpx  # noqa: F401
        import uvicorn  # noqa: F401
        return
    except ImportError:
        venv_python = Path(__file__).resolve().parent / ".venv" / "bin" / "python"
        if venv_python.exists() and Path(sys.executable).resolve() != venv_python.resolve():
            os.execv(str(venv_python), [str(venv_python), *sys.argv])
        raise


def cmd_web(args: argparse.Namespace) -> int:
    _ensure_venv()
    import uvicorn
    from tracker_app.api import create_app

    url = f"http://{args.host}:{args.port}"
    print(f"PriceHawk Commerce Watch running at {url} (Docs: {url}/docs, db: {args.db})")
    if not args.no_browser:
        threading.Timer(0.9, lambda: webbrowser.open(url)).start()

    app = create_app(db_path=args.db, start_scheduler=not args.no_scheduler)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_daemon(args: argparse.Namespace) -> int:
    _ensure_venv()
    from tracker_app.notifiers import NotificationDispatcher
    from tracker_app.storage import PriceTrackerStore, TrackerScheduler

    store = PriceTrackerStore(args.db)
    dispatcher = NotificationDispatcher()
    scheduler = TrackerScheduler(store, dispatcher, tick_seconds=args.tick)
    print(f"PriceHawk headless bot running (checking every {args.tick}s). Ctrl+C to stop.")
    scheduler.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping bot...")
        scheduler.stop()
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    _ensure_venv()
    from tracker_app.storage import PriceTrackerStore

    store = PriceTrackerStore(args.db)
    prod = store.add_product(
        url=args.url,
        target_price=args.target,
        drop_percent=args.drop,
        custom_selector=args.selector or "",
        check_interval_minutes=args.interval,
        title_override=args.title or "",
    )
    print(
        f"Tracking #{prod['id']}: {prod['title']} — "
        f"{prod['currency']} {prod['current_price']:,.2f} (strategy: {prod['strategy']})"
    )
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    _ensure_venv()
    from tracker_app.notifiers import NotificationDispatcher
    from tracker_app.storage import PriceTrackerStore

    store = PriceTrackerStore(args.db)
    dispatcher = NotificationDispatcher()
    results = store.check_due_products(dispatcher=dispatcher, force_all=args.all)
    print(f"Checked {len(results)} product(s).")
    for r in results:
        p = r["product"]
        if r["error"]:
            print(f"  [ERR] #{p['id']} {p['title']}: {r['error']}")
        else:
            flag = " [ALERT SENT]" if r["alert_sent"] else ""
            print(f"  [OK]  #{p['id']} {p['title']}: {p['currency']} {p['current_price']:,.2f}{flag}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    _ensure_venv()
    from tracker_app.storage import PriceTrackerStore

    store = PriceTrackerStore(args.db)
    products = store.list_products()
    if not products:
        print("No tracked products.")
        return 0
    for p in products:
        target = f" | target: {p['target_price']:,.2f}" if p["target_price"] else ""
        print(f"#{p['id']} {p['title']} — {p['currency']} {p['current_price']}{target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="PriceHawk — Automated Python Price Tracker Bot (Dashboard + Daemon + CLI)."
    )
    parser.add_argument("--db", default="data/tracker.db")
    sub = parser.add_subparsers(dest="command")

    p_web = sub.add_parser("web", help="Launch the Web Dashboard + background bot scheduler.")
    p_web.add_argument("--host", default="127.0.0.1")
    p_web.add_argument("--port", type=int, default=8006)
    p_web.add_argument("--no-browser", action="store_true")
    p_web.add_argument("--no-scheduler", action="store_true")
    p_web.set_defaults(func=cmd_web)

    p_daemon = sub.add_parser("daemon", help="Run headless background price monitoring bot.")
    p_daemon.add_argument("--tick", type=float, default=30.0)
    p_daemon.set_defaults(func=cmd_daemon)

    p_add = sub.add_parser("add", help="Add a product URL to track.")
    p_add.add_argument("url")
    p_add.add_argument("--target", type=float, default=None, help="Alert when price <= target.")
    p_add.add_argument("--drop", type=float, default=5.0, help="Alert on >= N%% price drop.")
    p_add.add_argument("--interval", type=int, default=30, help="Check interval in minutes.")
    p_add.add_argument("--selector", help="Optional custom CSS selector for price.")
    p_add.add_argument("--title", help="Optional custom display label.")
    p_add.set_defaults(func=cmd_add)

    p_chk = sub.add_parser("check", help="Run a one-shot check (great for cron).")
    p_chk.add_argument("--all", action="store_true", help="Force-check all active products.")
    p_chk.set_defaults(func=cmd_check)

    p_ls = sub.add_parser("list", help="List tracked products.")
    p_ls.set_defaults(func=cmd_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        args = parser.parse_args(["web"])
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
