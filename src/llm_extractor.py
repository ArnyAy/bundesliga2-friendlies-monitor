"""LLM-based extraction of upcoming 2. Bundesliga friendly matches from German/multilingual text."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import requests

from src.config import Club
from src.search_client import SearchDocument

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


@dataclass(frozen=True)
class ExtractedMatch:
    """Structured friendly match extracted by the LLM."""

    home_team: str
    away_team: str
    match_date: str  # YYYY-MM-DD
    kickoff_berlin: str  # HH:MM or "TBD"
    kickoff_yerevan: str  # HH:MM or "TBD"
    venue: str
    status: str  # scheduled | closed_doors | updated | cancelled
    source_url: str
    source_name: str
    notes: str = ""


def _build_extraction_prompt(
    clubs: list[Club],
    docs: list[SearchDocument],
    today_str: str,
) -> str:
    club_list = ", ".join(c.name for c in clubs)
    docs_text = []
    for i, doc in enumerate(docs, start=1):
        docs_text.append(
            f"--- SOURCE {i} ---\n"
            f"URL: {doc.url}\n"
            f"TITLE: {doc.title}\n"
            f"CONTENT:\n{doc.markdown[:5000]}\n"
        )

    return f"""You are a football data analyst extracting ONLY upcoming friendly matches (Testspiele / Freundschaftsspiele / Vorbereitungsspiele) for 2. Bundesliga first teams (Profis / 1. Mannschaft).

Today's date is {today_str} (Asia/Yerevan, UTC+4).
Official 2. Bundesliga clubs (2026/27): {club_list}

STRICT RULES:
1. Extract ONLY friendly / test matches involving at least one of the 18 official 2. Bundesliga FIRST TEAMS.
2. STRICTLY EXCLUDE:
   - Official league (2. Bundesliga), DFB-Pokal, or international cup matches.
   - Youth or reserve teams: U23, U21, U19, U17, "II", Amateure.
   - Women's teams: Frauen, Women.
   - Past matches where match_date < {today_str}.
3. Handle German terminology accurately:
   - "abgesagt" -> status = "cancelled"
   - "verlegt" / "neue Anstoßzeit" / "neuer Spielort" -> status = "updated"
   - "unter Ausschluss der Öffentlichkeit" / "ohne Zuschauer" / "geheim" -> status = "closed_doors" and mention in venue/notes.
   - If kickoff time is not announced ("Uhrzeit offen", "steht noch nicht fest"), set kickoff_berlin and kickoff_yerevan to "TBD".
   - Convert known German kickoff times (CET = UTC+1 in winter, CEST = UTC+2 in summer) to Asia/Yerevan (UTC+4). Example: 14:00 CET -> 17:00 Yerevan; 14:00 CEST -> 16:00 Yerevan.
4. Use exact URLs from the provided sources in source_url. Do NOT invent URLs or dates.
5. Output ONLY a JSON object with a single key "matches" containing an array of objects with fields:
   - home_team (string)
   - away_team (string)
   - match_date (string, "YYYY-MM-DD")
   - kickoff_berlin (string, "HH:MM" or "TBD")
   - kickoff_yerevan (string, "HH:MM" or "TBD")
   - venue (string, e.g. "Marbella (Испания)" or "Trainingsgelände" or "TBD")
   - status (string: "scheduled" | "closed_doors" | "updated" | "cancelled")
   - source_url (string)
   - source_name (string, short publisher name e.g. "kicker.de", "herthabsc.com")
   - notes (string, brief note in Russian if relevant, e.g. "Закрытый матч" or "Время перенесено", else "")

DOCUMENTS:
{chr(10).join(docs_text)}
"""


def _discover_flash_model(api_key: str) -> str | None:
    """Query Gemini API for an active Flash model supporting generateContent."""
    resp = requests.get(f"{GEMINI_API_BASE}?key={api_key}", timeout=30)
    resp.raise_for_status()
    models = resp.json().get("models", [])
    candidates: list[str] = []
    for m in models:
        name = m.get("name", "").removeprefix("models/")
        methods = m.get("supportedGenerationMethods", [])
        if "generateContent" in methods and "gemini" in name.lower():
            candidates.append(name)

    for preferred in ("gemini-flash-latest",):
        if preferred in candidates:
            return preferred

    flash_models = [c for c in candidates if "flash" in c.lower() and "lite" not in c.lower()]
    if flash_models:
        return sorted(flash_models)[-1]
    return candidates[0] if candidates else None


def _call_gemini(api_key: str, model: str, prompt: str) -> tuple[dict[str, Any], str]:
    """Call Gemini generateContent with automatic 404 model discovery and 429 retry."""
    active_model = model
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    for attempt in range(4):
        url = f"{GEMINI_API_BASE}/{active_model}:generateContent?key={api_key}"
        resp = requests.post(url, json=payload, timeout=90)
        if resp.status_code == 404:
            discovered = _discover_flash_model(api_key)
            if discovered and discovered != active_model:
                logger.warning("Model %s returned 404; switching to %s", active_model, discovered)
                active_model = discovered
                continue
        if resp.status_code == 429 or resp.status_code >= 500:
            wait = 2 ** (attempt + 2)
            logger.warning("Gemini HTTP %s, retrying in %ss...", resp.status_code, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text), active_model

    resp.raise_for_status()
    return {}, active_model


def extract_matches(
    api_key: str,
    model: str,
    clubs: list[Club],
    docs: list[SearchDocument],
    now: datetime,
    batch_size: int = 8,
) -> list[ExtractedMatch]:
    """Extract structured matches from search documents in batches."""
    if not docs:
        return []

    today_str = now.strftime("%Y-%m-%d")
    extracted: list[ExtractedMatch] = []
    active_model = model

    for i in range(0, len(docs), batch_size):
        batch = docs[i : i + batch_size]
        prompt = _build_extraction_prompt(clubs, batch, today_str)
        try:
            result, active_model = _call_gemini(api_key, active_model, prompt)
        except Exception as exc:
            logger.error("Gemini extraction failed on batch %s: %s", i // batch_size + 1, exc)
            continue

        for item in result.get("matches", []):
            try:
                match = ExtractedMatch(
                    home_team=str(item["home_team"]).strip(),
                    away_team=str(item["away_team"]).strip(),
                    match_date=str(item["match_date"]).strip(),
                    kickoff_berlin=str(item.get("kickoff_berlin", "TBD")).strip() or "TBD",
                    kickoff_yerevan=str(item.get("kickoff_yerevan", "TBD")).strip() or "TBD",
                    venue=str(item.get("venue", "TBD")).strip() or "TBD",
                    status=str(item.get("status", "scheduled")).strip().lower(),
                    source_url=str(item["source_url"]).strip(),
                    source_name=str(item.get("source_name", "")).strip(),
                    notes=str(item.get("notes", "")).strip(),
                )
                if match.match_date >= today_str:
                    extracted.append(match)
            except (KeyError, TypeError) as exc:
                logger.warning("Skipping malformed match entry %r: %s", item, exc)

    logger.info("Extracted %s candidate upcoming matches.", len(extracted))
    return extracted
