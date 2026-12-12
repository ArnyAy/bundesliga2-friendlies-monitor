"""State persistence, team canonicalization, deduplication, and change tracking."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from src.config import Club
from src.llm_extractor import ExtractedMatch


@dataclass
class MatchRecord:
    """Persisted friendly match record with change tracking."""

    match_id: str
    match_date: str
    home_team: str
    away_team: str
    kickoff_berlin: str
    kickoff_yerevan: str
    venue: str
    status: str
    source_url: str
    source_name: str
    notes: str
    change_flag: str  # NEW | UPDATED | CANCELLED | CONFIRMED
    last_seen: str


def _normalize_token(name: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", name.lower()).strip()


def build_alias_map(clubs: list[Club]) -> dict[str, Club]:
    """Map normalized club names and aliases to canonical Club objects."""
    mapping: dict[str, Club] = {}
    for club in clubs:
        mapping[_normalize_token(club.name)] = club
        for alias in club.aliases:
            mapping[_normalize_token(alias)] = club
    return mapping


def canonicalize_team(name: str, alias_map: dict[str, Club]) -> str:
    """Resolve known 2. Bundesliga aliases to canonical club names."""
    norm = _normalize_token(name)
    if norm in alias_map:
        return alias_map[norm].name
    for alias_norm, club in alias_map.items():
        if len(alias_norm) >= 4 and alias_norm in norm:
            return club.name
    return name.strip()


def source_priority(url: str, clubs: list[Club]) -> int:
    """Rank source authority: official club domain (3) > major German portals (2) > other (1)."""
    host = urlparse(url).netloc.lower()
    for club in clubs:
        if club.domain and club.domain in host:
            return 3
    for trusted in ("bundesliga.com", "bundesliga.de", "kicker.de", "fussball.de", "transfermarkt.de"):
        if trusted in host:
            return 2
    return 1


def make_match_id(match_date: str, team_a: str, team_b: str) -> str:
    """Create a deterministic ID independent of home/away ordering."""
    pair = sorted([_normalize_token(team_a), _normalize_token(team_b)])
    return f"{match_date}::{pair[0]}::{pair[1]}"


def load_state(path: Path) -> dict[str, MatchRecord]:
    """Load persisted match records from JSON."""
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {item["match_id"]: MatchRecord(**item) for item in raw.get("matches", [])}


def save_state(path: Path, records: list[MatchRecord], updated_at: str) -> None:
    """Persist sorted match records to JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": updated_at,
        "matches": [asdict(r) for r in records],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def merge_matches(
    existing: dict[str, MatchRecord],
    extracted: list[ExtractedMatch],
    clubs: list[Club],
    now: datetime,
) -> list[MatchRecord]:
    """Merge newly extracted matches into persisted state, pruning past games."""
    today_str = now.strftime("%Y-%m-%d")
    now_iso = now.isoformat(timespec="seconds")
    alias_map = build_alias_map(clubs)

    # Keep only upcoming matches from existing state
    merged: dict[str, MatchRecord] = {
        mid: rec for mid, rec in existing.items() if rec.match_date >= today_str
    }
    # Mark surviving existing records as CONFIRMED unless updated below
    for rec in merged.values():
        rec.change_flag = "CANCELLED" if rec.status == "cancelled" else "CONFIRMED"

    # Deduplicate today's extracted candidates by match_id, keeping highest-priority source
    candidates: dict[str, tuple[ExtractedMatch, str, str, int]] = {}
    for item in extracted:
        if item.match_date < today_str:
            continue
        home = canonicalize_team(item.home_team, alias_map)
        away = canonicalize_team(item.away_team, alias_map)
        mid = make_match_id(item.match_date, home, away)
        prio = source_priority(item.source_url, clubs)

        if mid not in candidates or prio > candidates[mid][3]:
            candidates[mid] = (item, home, away, prio)

    for mid, (item, home, away, _) in candidates.items():
        if mid not in merged:
            flag = "CANCELLED" if item.status == "cancelled" else "NEW"
            merged[mid] = MatchRecord(
                match_id=mid,
                match_date=item.match_date,
                home_team=home,
                away_team=away,
                kickoff_berlin=item.kickoff_berlin,
                kickoff_yerevan=item.kickoff_yerevan,
                venue=item.venue,
                status=item.status,
                source_url=item.source_url,
                source_name=item.source_name,
                notes=item.notes,
                change_flag=flag,
                last_seen=now_iso,
            )
            continue

        prev = merged[mid]
        changed = any(
            [
                item.kickoff_berlin != "TBD" and item.kickoff_berlin != prev.kickoff_berlin,
                item.venue != "TBD" and item.venue != prev.venue,
                item.status != prev.status,
            ]
        )
        if item.status == "cancelled":
            flag = "CANCELLED"
        elif changed:
            flag = "UPDATED"
        else:
            flag = "CONFIRMED"

        merged[mid] = MatchRecord(
            match_id=mid,
            match_date=item.match_date,
            home_team=home,
            away_team=away,
            kickoff_berlin=item.kickoff_berlin if item.kickoff_berlin != "TBD" else prev.kickoff_berlin,
            kickoff_yerevan=item.kickoff_yerevan if item.kickoff_yerevan != "TBD" else prev.kickoff_yerevan,
            venue=item.venue if item.venue != "TBD" else prev.venue,
            status=item.status,
            source_url=item.source_url or prev.source_url,
            source_name=item.source_name or prev.source_name,
            notes=item.notes or prev.notes,
            change_flag=flag,
            last_seen=now_iso,
        )

    return sorted(
        merged.values(),
        key=lambda r: (r.match_date, r.kickoff_yerevan if r.kickoff_yerevan != "TBD" else "99:99", r.home_team),
    )
