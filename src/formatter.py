"""Formatting utilities for Markdown table (repo) and Telegram HTML messages."""

from __future__ import annotations

import html
from datetime import datetime

from src.state_manager import MatchRecord

FLAG_BADGES = {
    "NEW": "🆕",
    "UPDATED": "🔄",
    "CANCELLED": "❌",
    "CONFIRMED": "✅",
}


def render_markdown_table(records: list[MatchRecord], now: datetime) -> str:
    """Render the full upcoming friendly matches table in Markdown."""
    header = (
        f"# Товарищеские матчи 2. Бундеслиги\n\n"
        f"_Обновлено: {now.strftime('%Y-%m-%d %H:%M')} (Ереван, UTC+4)_\n\n"
    )
    if not records:
        return header + "На данный момент подтверждённых предстоящих товарищеских матчей не найдено.\n"

    lines = [
        "| Статус | Дата | Время (Ереван / CET) | Матч | Место | Источник |",
        "| :---: | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in records:
        badge = FLAG_BADGES.get(r.change_flag, "•")
        time_str = f"{r.kickoff_yerevan} / {r.kickoff_berlin}" if r.kickoff_yerevan != "TBD" else "TBD"
        venue_str = r.venue if not r.notes else f"{r.venue} ({r.notes})"
        source_label = r.source_name or "Источник"
        lines.append(
            f"| {badge} {r.change_flag} | {r.match_date} | {time_str} | "
            f"**{r.home_team}** — **{r.away_team}** | {venue_str} | [{source_label}]({r.source_url}) |"
        )
    return header + "\n".join(lines) + "\n"


def render_telegram_chunks(records: list[MatchRecord], now: datetime, max_chars: int = 3900) -> list[str]:
    """Render the full table as Telegram HTML message chunks under the 4096-char limit."""
    title = (
        f"⚽ <b>Товарищеские матчи 2. Бундеслиги</b>\n"
        f"<i>Обновлено: {now.strftime('%d.%m.%Y %H:%M')} (Ереван)</i>\n"
        f"Всего матчей в списке: <b>{len(records)}</b>\n"
    )
    if not records:
        return [title + "\nПредстоящих товарищеских матчей пока не найдено."]

    blocks: list[str] = []
    for idx, r in enumerate(records, start=1):
        badge = FLAG_BADGES.get(r.change_flag, "•")
        time_str = (
            f"{html.escape(r.kickoff_yerevan)} (Ереван) / {html.escape(r.kickoff_berlin)} (DE)"
            if r.kickoff_yerevan != "TBD"
            else "время уточняется"
        )
        teams = f"{html.escape(r.home_team)} — {html.escape(r.away_team)}"
        venue = html.escape(r.venue)
        notes = f" <i>({html.escape(r.notes)})</i>" if r.notes else ""
        src_name = html.escape(r.source_name or "Источник")
        src_url = html.escape(r.source_url, quote=True)

        blocks.append(
            f"{idx}. {badge} <b>{teams}</b>\n"
            f"   📅 {html.escape(r.match_date)} | 🕒 {time_str}\n"
            f"   📍 {venue}{notes}\n"
            f"   🔗 <a href=\"{src_url}\">{src_name}</a>"
        )

    chunks: list[str] = []
    current = title
    for block in blocks:
        candidate = f"{current}\n\n{block}"
        if len(candidate) > max_chars:
            chunks.append(current)
            current = block
        else:
            current = candidate
    if current:
        chunks.append(current)

    return chunks
