"""Firecrawl search and scrape client for German and international football sources."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

import requests

from src.config import Club

logger = logging.getLogger(__name__)

FIRECRAWL_SEARCH_URL = "https://api.firecrawl.dev/v2/search"
FIRECRAWL_SCRAPE_URL = "https://api.firecrawl.dev/v2/scrape"

FRIENDLY_TERMS_DE = "(Testspiel OR Freundschaftsspiel OR Vorbereitungsspiel OR Winterfahrplan OR Sommerfahrplan)"


@dataclass(frozen=True)
class SearchDocument:
    """Normalized document returned from Firecrawl search."""

    url: str
    title: str
    markdown: str
    query: str


def _post_with_retry(
    url: str,
    headers: dict[str, str],
    payload: dict,
    timeout: int = 45,
    max_retries: int = 3,
) -> dict:
    """Execute a POST request with exponential backoff on rate limits and transient errors."""
    for attempt in range(max_retries):
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        if resp.status_code == 429 or resp.status_code >= 500:
            wait = 2 ** (attempt + 1)
            logger.warning("Firecrawl HTTP %s, retrying in %ss...", resp.status_code, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    resp.raise_for_status()
    return {}


def build_queries(clubs: list[Club], now: datetime, search_mode: str = "grouped") -> list[str]:
    """Build German & multilingual search queries covering all clubs and key aggregators."""
    year_filter = f"({now.year} OR {now.year + 1})" if now.month >= 11 else str(now.year)
    fussball_clubs = " OR ".join(f'"{c.name}"' for c in clubs[:6])
    queries = [
        f'"2. Bundesliga" {FRIENDLY_TERMS_DE} {year_filter}',
        f'site:kicker.de "2. Bundesliga" (Testspiel OR Freundschaftsspiel OR Winterfahrplan OR Sommerfahrplan)',
        f"site:fussball.de (Testspiel OR Freundschaftsspiel) ({fussball_clubs})",
        f'"2. Bundesliga" (Testspiel OR Freundschaftsspiel) (abgesagt OR verlegt OR "unter Ausschluss") {year_filter}',
    ]

    if search_mode == "per_club":
        for club in clubs:
            queries.append(f'"{club.name}" {FRIENDLY_TERMS_DE} {year_filter}')
    else:
        # Group clubs in batches of 3 to cover all 18 clubs in 6 queries.
        for i in range(0, len(clubs), 3):
            batch = clubs[i : i + 3]
            names_or = " OR ".join(f'"{c.name}"' for c in batch)
            queries.append(f"({names_or}) {FRIENDLY_TERMS_DE} {year_filter}")

    return queries


def search_sources(
    api_key: str,
    clubs: list[Club],
    now: datetime,
    search_mode: str = "grouped",
    limit_per_query: int = 6,
) -> list[SearchDocument]:
    """Run Firecrawl searches and deduplicate returned documents by URL."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    queries = build_queries(clubs, now, search_mode=search_mode)
    seen_urls: set[str] = set()
    documents: list[SearchDocument] = []

    for idx, query in enumerate(queries, start=1):
        logger.info("[%s/%s] Searching: %s", idx, len(queries), query)
        payload = {
            "query": query,
            "limit": limit_per_query,
            "country": "DE",
            "tbs": "qdr:m",  # Search past month so winter/summer schedule announcements aren't missed
            "scrapeOptions": {
                "formats": ["markdown"],
                "onlyMainContent": True,
            },
        }
        try:
            resp_json = _post_with_retry(FIRECRAWL_SEARCH_URL, headers, payload)
        except Exception as exc:
            logger.error("Search failed for query %r: %s", query, exc)
            continue

        raw_data = resp_json.get("data", {})
        items = raw_data.get("web", []) if isinstance(raw_data, dict) else raw_data

        for item in items:
            url = (item.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            markdown = (item.get("markdown") or item.get("description") or "").strip()
            if not markdown:
                continue
            seen_urls.add(url)
            documents.append(
                SearchDocument(
                    url=url,
                    title=(item.get("title") or "").strip(),
                    markdown=markdown[:12000],
                    query=query,
                )
            )
        time.sleep(0.5)

    logger.info("Collected %s unique documents.", len(documents))
    return documents


def scrape_urls(api_key: str, urls: Iterable[str]) -> list[SearchDocument]:
    """Optional targeted scrape for specific club schedule URLs."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    docs: list[SearchDocument] = []
    for url in urls:
        try:
            data = _post_with_retry(
                FIRECRAWL_SCRAPE_URL,
                headers,
                {"url": url, "formats": ["markdown"], "onlyMainContent": True},
            )
            item = data.get("data", {})
            markdown = (item.get("markdown") or "").strip()
            if markdown:
                docs.append(
                    SearchDocument(
                        url=url,
                        title=(item.get("metadata", {}).get("title") or "").strip(),
                        markdown=markdown[:12000],
                        query="direct_scrape",
                    )
                )
        except Exception as exc:
            logger.warning("Failed to scrape %s: %s", url, exc)
    return docs
