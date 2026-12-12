"""Telegram Bot API sender."""

from __future__ import annotations

import logging

import requests

logger = logging.getLogger(__name__)


def send_telegram_messages(bot_token: str, chat_id: str, chunks: list[str]) -> None:
    """Send pre-chunked HTML messages to a Telegram channel or chat."""
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    for idx, text in enumerate(chunks, start=1):
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        resp = requests.post(url, json=payload, timeout=30)
        resp.raise_for_status()
        logger.info("Sent Telegram message chunk %s/%s.", idx, len(chunks))
