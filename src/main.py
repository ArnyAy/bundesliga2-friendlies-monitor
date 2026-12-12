"""Main entrypoint for the daily 2. Bundesliga friendly matches monitor."""

from __future__ import annotations

import logging
from datetime import datetime

from src.config import MARKDOWN_OUTPUT_PATH, STATE_PATH, load_clubs, load_settings
from src.formatter import render_markdown_table, render_telegram_chunks
from src.llm_extractor import extract_matches
from src.search_client import search_sources
from src.state_manager import load_state, merge_matches, save_state
from src.telegram_notifier import send_telegram_messages

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def run() -> None:
    """Execute search, extraction, state update, Markdown output, and optional Telegram delivery."""
    settings = load_settings()
    season, clubs = load_clubs()
    now = datetime.now(settings.timezone)
    logger.info("Starting monitor for %s (2. Bundesliga %s) at %s", now.strftime("%Y-%m-%d"), season, now.isoformat())

    docs = search_sources(
        api_key=settings.firecrawl_api_key,
        clubs=clubs,
        now=now,
        search_mode=settings.search_mode,
    )
    extracted = extract_matches(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        clubs=clubs,
        docs=docs,
        now=now,
    )

    existing = load_state(STATE_PATH)
    records = merge_matches(existing=existing, extracted=extracted, clubs=clubs, now=now)

    save_state(STATE_PATH, records, updated_at=now.isoformat(timespec="seconds"))
    markdown = render_markdown_table(records, now)
    MARKDOWN_OUTPUT_PATH.write_text(markdown, encoding="utf-8")
    logger.info("Saved %s matches to %s and %s", len(records), STATE_PATH, MARKDOWN_OUTPUT_PATH)

    if settings.telegram_bot_token and settings.telegram_chat_id:
        chunks = render_telegram_chunks(records, now)
        send_telegram_messages(settings.telegram_bot_token, settings.telegram_chat_id, chunks)
    else:
        logger.info("Telegram credentials not configured; skipping Telegram notification.")


if __name__ == "__main__":
    run()
