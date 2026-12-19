"""Configuration and club metadata loading."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "clubs.json"
DATA_DIR = BASE_DIR / "data"
STATE_PATH = DATA_DIR / "matches.json"
MARKDOWN_OUTPUT_PATH = BASE_DIR / "matches.md"


@dataclass(frozen=True)
class Club:
    """Represents a 2. Bundesliga club with its known aliases and domain."""

    name: str
    aliases: tuple[str, ...]
    domain: str


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    firecrawl_api_key: str
    gemini_api_key: str
    gemini_model: str
    telegram_bot_token: str | None
    telegram_chat_id: str | None
    timezone: ZoneInfo
    search_mode: str


def load_settings() -> Settings:
    """Load runtime settings from .env and environment variables."""
    load_dotenv(BASE_DIR / ".env")

    firecrawl_key = os.getenv("FIRECRAWL_API_KEY", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not firecrawl_key:
        raise ValueError("FIRECRAWL_API_KEY is required.")
    if not gemini_key:
        raise ValueError("GEMINI_API_KEY is required.")

    tz_name = os.getenv("TIMEZONE", "Asia/Yerevan").strip() or "Asia/Yerevan"
    return Settings(
        firecrawl_api_key=firecrawl_key,
        gemini_api_key=gemini_key,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-flash-latest").strip() or "gemini-flash-latest",
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or None,
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip() or None,
        timezone=ZoneInfo(tz_name),
        search_mode=os.getenv("SEARCH_MODE", "grouped").strip().lower() or "grouped",
    )


def load_clubs(path: Path = CONFIG_PATH) -> tuple[str, list[Club]]:
    """Load season label and 2. Bundesliga clubs from JSON config."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    clubs = [
        Club(
            name=item["name"],
            aliases=tuple(item.get("aliases", [])),
            domain=item.get("domain", ""),
        )
        for item in raw["clubs"]
    ]
    return raw.get("season", ""), clubs
