"""Plug-and-play notification channels: Desktop, ntfy.sh, Discord/Slack/Generic Webhook, SMTP Email, Telegram."""

from __future__ import annotations

from email.message import EmailMessage
import os
from pathlib import Path
import shutil
import smtplib
import subprocess
from typing import Any

import httpx


def load_dotenv_file(env_path: str | Path = ".env") -> None:
    path = Path(env_path)
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


class NotificationDispatcher:
    """Dispatches price-drop alerts across all configured channels without failing on any single one."""

    def __init__(self, env_path: str | Path = ".env") -> None:
        load_dotenv_file(env_path)

    def channel_status(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "desktop",
                "name": "Desktop Notifications",
                "enabled": bool(shutil.which("notify-send")),
                "detail": "Uses system notify-send (no credentials needed)",
            },
            {
                "id": "ntfy",
                "name": "ntfy.sh Mobile Push",
                "enabled": bool(os.environ.get("NTFY_TOPIC", "").strip()),
                "detail": os.environ.get("NTFY_TOPIC", "").strip() or "Set NTFY_TOPIC in .env",
            },
            {
                "id": "webhook",
                "name": "Discord / Slack / Webhook",
                "enabled": bool(os.environ.get("WEBHOOK_URL", "").strip()),
                "detail": "Configured via WEBHOOK_URL" if os.environ.get("WEBHOOK_URL", "").strip() else "Set WEBHOOK_URL in .env",
            },
            {
                "id": "email",
                "name": "Email (SMTP)",
                "enabled": bool(
                    os.environ.get("SMTP_HOST", "").strip()
                    and os.environ.get("ALERT_EMAIL_TO", "").strip()
                ),
                "detail": os.environ.get("ALERT_EMAIL_TO", "").strip() or "Set SMTP_HOST & ALERT_EMAIL_TO in .env",
            },
            {
                "id": "telegram",
                "name": "Telegram Bot (Optional)",
                "enabled": bool(
                    os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
                    and os.environ.get("TELEGRAM_CHAT_ID", "").strip()
                ),
                "detail": "Configured via .env" if os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() else "Optional: TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID",
            },
        ]

    def send(
        self,
        *,
        title: str,
        message: str,
        product_url: str = "",
        extra: dict[str, Any] | None = None,
    ) -> list[str]:
        """Deliver alert to all active channels and return a list of channel IDs that succeeded."""
        sent: list[str] = []

        # 1. Desktop (Linux notify-send)
        notify_bin = shutil.which("notify-send")
        if notify_bin and os.environ.get("DISABLE_DESKTOP_NOTIFY") != "1":
            try:
                subprocess.Popen(
                    [notify_bin, title, message],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                sent.append("desktop")
            except OSError:
                pass

        # 2. ntfy.sh instant mobile push (zero account needed)
        ntfy_topic = os.environ.get("NTFY_TOPIC", "").strip()
        if ntfy_topic:
            server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
            try:
                hdrs = {"Title": title}
                if product_url:
                    hdrs["Click"] = product_url
                with httpx.Client(timeout=10.0) as client:
                    r = client.post(
                        f"{server}/{ntfy_topic}",
                        content=message.encode("utf-8"),
                        headers=hdrs,
                    )
                    if r.is_success:
                        sent.append("ntfy")
            except httpx.HTTPError:
                pass

        # 3. Discord / Slack / Generic JSON Webhook
        webhook_url = os.environ.get("WEBHOOK_URL", "").strip()
        if webhook_url:
            try:
                if "discord.com/api/webhooks" in webhook_url or "discordapp.com/api/webhooks" in webhook_url:
                    payload: dict[str, Any] = {
                        "content": f"**{title}**\n{message}\n{product_url}".strip()
                    }
                elif "hooks.slack.com" in webhook_url:
                    payload = {"text": f"*{title}*\n{message}\n{product_url}".strip()}
                else:
                    payload = {
                        "title": title,
                        "message": message,
                        "url": product_url,
                        **(extra or {}),
                    }
                with httpx.Client(timeout=10.0) as client:
                    r = client.post(webhook_url, json=payload)
                    if r.is_success:
                        sent.append("webhook")
            except httpx.HTTPError:
                pass

        # 4. SMTP Email
        smtp_host = os.environ.get("SMTP_HOST", "").strip()
        email_to = os.environ.get("ALERT_EMAIL_TO", "").strip()
        if smtp_host and email_to:
            try:
                smtp_port = int(os.environ.get("SMTP_PORT", "587"))
                smtp_user = os.environ.get("SMTP_USER", "").strip()
                smtp_pass = os.environ.get("SMTP_PASS", "").strip()
                email_from = os.environ.get("ALERT_EMAIL_FROM", smtp_user or "pricehawk@localhost")

                msg = EmailMessage()
                msg["Subject"] = title
                msg["From"] = email_from
                msg["To"] = email_to
                msg.set_content(f"{message}\n\nProduct link: {product_url}".strip())

                with smtplib.SMTP(smtp_host, smtp_port, timeout=12) as server:
                    server.starttls()
                    if smtp_user and smtp_pass:
                        server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
                sent.append("email")
            except Exception:  # noqa: BLE001
                pass

        # 5. Optional Telegram Bot
        tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if tg_token and tg_chat:
            try:
                with httpx.Client(timeout=10.0) as client:
                    r = client.post(
                        f"https://api.telegram.org/bot{tg_token}/sendMessage",
                        json={
                            "chat_id": tg_chat,
                            "text": f"{title}\n{message}\n{product_url}".strip(),
                        },
                    )
                    if r.is_success:
                        sent.append("telegram")
            except httpx.HTTPError:
                pass

        return sent
