"""Unit tests for state management, deduplication, and formatting."""

from datetime import datetime
from zoneinfo import ZoneInfo

from src.config import load_clubs
from src.formatter import render_markdown_table, render_telegram_chunks
from src.llm_extractor import ExtractedMatch
from src.state_manager import MatchRecord, build_alias_map, canonicalize_team, merge_matches

TZ = ZoneInfo("Asia/Yerevan")


def test_canonicalize_aliases() -> None:
    _, clubs = load_clubs()
    alias_map = build_alias_map(clubs)
    assert canonicalize_team("KSC", alias_map) == "Karlsruher SC"
    assert canonicalize_team("Hertha Berlin", alias_map) == "Hertha BSC"
    assert canonicalize_team("Darmstadt", alias_map) == "SV Darmstadt 98"
    assert canonicalize_team("Rapid Wien", alias_map) == "Rapid Wien"


def test_merge_dedup_priority_and_pruning() -> None:
    _, clubs = load_clubs()
    now = datetime(2026, 12, 12, 11, 0, tzinfo=TZ)

    existing = {
        "2026-12-10::hertha bsc::ksc": MatchRecord(
            match_id="2026-12-10::hertha bsc::ksc",
            match_date="2026-12-10",
            home_team="Hertha BSC",
            away_team="Karlsruher SC",
            kickoff_berlin="14:00",
            kickoff_yerevan="17:00",
            venue="Berlin",
            status="scheduled",
            source_url="https://herthabsc.com/old",
            source_name="herthabsc.com",
            notes="",
            change_flag="CONFIRMED",
            last_seen="2026-12-10T11:00:00+04:00",
        )
    }

    extracted = [
        ExtractedMatch(
            home_team="Hertha Berlin",
            away_team="FC Zürich",
            match_date="2027-01-08",
            kickoff_berlin="15:00",
            kickoff_yerevan="18:00",
            venue="Marbella",
            status="scheduled",
            source_url="https://www.kicker.de/hertha-test",
            source_name="kicker.de",
        ),
        ExtractedMatch(
            home_team="Hertha BSC",
            away_team="FC Zürich",
            match_date="2027-01-08",
            kickoff_berlin="15:00",
            kickoff_yerevan="18:00",
            venue="Marbella Football Center",
            status="closed_doors",
            source_url="https://www.herthabsc.com/de/nachrichten/testspiel",
            source_name="herthabsc.com",
            notes="Закрытый матч",
        ),
    ]

    merged = merge_matches(existing=existing, extracted=extracted, clubs=clubs, now=now)
    assert len(merged) == 1
    rec = merged[0]
    assert rec.home_team == "Hertha BSC"
    assert rec.source_name == "herthabsc.com"
    assert rec.change_flag == "NEW"
    assert rec.venue == "Marbella Football Center"


def test_merge_detects_updates_and_cancellations() -> None:
    _, clubs = load_clubs()
    now = datetime(2026, 12, 12, 11, 0, tzinfo=TZ)

    existing = {
        "2027-01-10::1 fc nürnberg::vfl bochum": MatchRecord(
            match_id="2027-01-10::1 fc nürnberg::vfl bochum",
            match_date="2027-01-10",
            home_team="1. FC Nürnberg",
            away_team="VfL Bochum",
            kickoff_berlin="14:00",
            kickoff_yerevan="17:00",
            venue="Belek",
            status="scheduled",
            source_url="https://fcn.de/test",
            source_name="fcn.de",
            notes="",
            change_flag="NEW",
            last_seen="2026-12-11T11:00:00+04:00",
        )
    }

    extracted = [
        ExtractedMatch(
            home_team="1. FC Nürnberg",
            away_team="Bochum",
            match_date="2027-01-10",
            kickoff_berlin="16:00",
            kickoff_yerevan="19:00",
            venue="Belek",
            status="updated",
            source_url="https://fcn.de/test-update",
            source_name="fcn.de",
            notes="Время перенесено",
        )
    ]

    merged = merge_matches(existing=existing, extracted=extracted, clubs=clubs, now=now)
    assert len(merged) == 1
    assert merged[0].change_flag == "UPDATED"
    assert merged[0].kickoff_yerevan == "19:00"


def test_formatting_and_telegram_chunking() -> None:
    now = datetime(2026, 12, 12, 11, 0, tzinfo=TZ)
    records = [
        MatchRecord(
            match_id=f"2027-01-{10 + i:02d}::a::b",
            match_date=f"2027-01-{10 + i:02d}",
            home_team="Hertha BSC",
            away_team=f"Test Opponent {i} <FC>",
            kickoff_berlin="14:00",
            kickoff_yerevan="17:00",
            venue="Olympiapark",
            status="scheduled",
            source_url="https://herthabsc.com/news",
            source_name="herthabsc.com",
            notes="",
            change_flag="NEW",
            last_seen=now.isoformat(),
        )
        for i in range(25)
    ]

    md = render_markdown_table(records, now)
    assert "| Статус | Дата |" in md
    assert "Hertha BSC" in md

    chunks = render_telegram_chunks(records, now, max_chars=1200)
    assert len(chunks) > 1
    assert all(len(c) <= 1200 for c in chunks)
    assert "&lt;FC&gt;" in chunks[0]
