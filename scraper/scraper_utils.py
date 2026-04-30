#!/usr/bin/env python3
"""
scraper_utils.py
Shared utilities: JobListing dataclass, deduplication, rate limiting, scoring.
"""

import hashlib
import json
import logging
import random
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "tracker" / "applications.db"

USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
]

TITLE_KEYWORDS = [
    "data analyst", "finance analyst", "financial analyst", "operations analyst",
    "business analyst", "data science", "reporting analyst", "analytics analyst",
    "business intelligence", "bi analyst", "insights analyst", "revenue analyst",
    "pricing analyst", "supply chain analyst", "risk analyst", "credit analyst",
]

SENIORITY_EXCLUDE = [
    "director", "vice president", " vp ", "senior director", "principal",
    "head of", "chief ", "cto", "cfo", "coo", "ceo", "president",
]

LOCATION_KEYWORDS = ["minneapolis", " mn", "minnesota", "remote", "hybrid", "st. paul", "saint paul",
                     "bloomington", "eden prairie", "plymouth", "maple grove", "eagan", "burnsville"]


@dataclass
class JobListing:
    title: str
    company: str
    location: str
    url: str
    source: str
    description: str = ""
    salary: str = ""
    date_found: str = ""
    match_score: int = 0
    ai_reason: str = ""
    ai_matching: list = field(default_factory=list)
    ai_proof_points: list = field(default_factory=list)
    ai_gaps: list = field(default_factory=list)
    ai_red_flags: list = field(default_factory=list)
    legitimacy: str = "unknown"
    legitimacy_flags: list = field(default_factory=list)
    url_hash: str = field(default="", init=False)

    def __post_init__(self):
        self.url_hash = hashlib.sha256(self.url.encode()).hexdigest()
        if not self.date_found:
            self.date_found = date.today().isoformat()


# ── Database ──────────────────────────────────────────────────────────────────

def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_seen_jobs():
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS seen_jobs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            url_hash    TEXT UNIQUE,
            url         TEXT,
            title       TEXT,
            company     TEXT,
            location    TEXT,
            source      TEXT,
            description TEXT,
            salary      TEXT,
            match_score INTEGER,
            date_found  TEXT,
            status      TEXT DEFAULT 'new'
        )
    """)
    # Migrate existing DBs — add any columns that may not exist yet
    for col, coldef in [
        ("location",         "TEXT"),
        ("description",      "TEXT"),
        ("salary",           "TEXT"),
        ("ai_reason",        "TEXT DEFAULT ''"),
        ("ai_matching",      "TEXT DEFAULT '[]'"),
        ("ai_proof_points",  "TEXT DEFAULT '[]'"),
        ("ai_gaps",          "TEXT DEFAULT '[]'"),
        ("ai_red_flags",     "TEXT DEFAULT '[]'"),
        ("legitimacy",       "TEXT DEFAULT 'unknown'"),
        ("legitimacy_flags", "TEXT DEFAULT '[]'"),
    ]:
        try:
            conn.execute(f"ALTER TABLE seen_jobs ADD COLUMN {col} {coldef}")
        except Exception:
            pass  # column already exists
    conn.commit()
    conn.close()


def is_seen(url_hash: str) -> bool:
    conn = get_connection()
    row = conn.execute("SELECT 1 FROM seen_jobs WHERE url_hash=?", (url_hash,)).fetchone()
    conn.close()
    return row is not None


def is_duplicate(title: str, company: str) -> bool:
    """Return True if a listing with the same title+company already exists."""
    conn = get_connection()
    row = conn.execute(
        "SELECT 1 FROM seen_jobs WHERE LOWER(title)=LOWER(?) AND LOWER(company)=LOWER(?)",
        (title.strip(), company.strip())
    ).fetchone()
    conn.close()
    return row is not None


def mark_seen(listing: JobListing):
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO seen_jobs
               (url_hash, url, title, company, location, source, description, salary,
                match_score, date_found,
                ai_reason, ai_matching, ai_proof_points, ai_gaps, ai_red_flags,
                legitimacy, legitimacy_flags)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (listing.url_hash, listing.url, listing.title, listing.company,
             listing.location, listing.source,
             listing.description[:3000] if listing.description else "",
             listing.salary, listing.match_score, listing.date_found,
             listing.ai_reason,
             json.dumps(listing.ai_matching),
             json.dumps(listing.ai_proof_points),
             json.dumps(listing.ai_gaps),
             json.dumps(listing.ai_red_flags),
             listing.legitimacy,
             json.dumps(listing.legitimacy_flags))
        )
        conn.commit()
    except sqlite3.IntegrityError:
        # Already exists — update score + legitimacy (AI fields updated separately via update_ai_fields)
        conn.execute(
            """UPDATE seen_jobs SET
               match_score=?, legitimacy=?, legitimacy_flags=?
               WHERE url_hash=?""",
            (listing.match_score, listing.legitimacy,
             json.dumps(listing.legitimacy_flags), listing.url_hash)
        )
        conn.commit()
    finally:
        conn.close()


def update_ai_fields(url_hash: str, score: int, reason: str, matching: list,
                     proof_points: list, gaps: list, red_flags: list):
    """Persist AI scoring results to an already-stored seen_jobs row."""
    conn = get_connection()
    conn.execute(
        """UPDATE seen_jobs SET
           match_score=?, ai_reason=?, ai_matching=?,
           ai_proof_points=?, ai_gaps=?, ai_red_flags=?
           WHERE url_hash=?""",
        (score, reason,
         json.dumps(matching),
         json.dumps(proof_points),
         json.dumps(gaps),
         json.dumps(red_flags),
         url_hash)
    )
    conn.commit()
    conn.close()


def update_description(url_hash: str, description: str):
    """Persist an enriched description back to seen_jobs."""
    conn = get_connection()
    conn.execute(
        "UPDATE seen_jobs SET description=? WHERE url_hash=?",
        (description[:3000], url_hash)
    )
    conn.commit()
    conn.close()


def update_seen_status(url_hash: str, status: str):
    conn = get_connection()
    conn.execute("UPDATE seen_jobs SET status=? WHERE url_hash=?", (status, url_hash))
    conn.commit()
    conn.close()


def fetch_unreviewed() -> list[JobListing]:
    """
    Return all listings still sitting at status='new' — i.e. found but never
    acted on. Sorted by match_score descending.
    These persist across scrape runs until the user explicitly skips or applies.
    """
    conn = get_connection()
    rows = conn.execute(
        """SELECT title, company, location, url, source, description,
                  salary, date_found, match_score,
                  ai_reason, ai_matching, ai_proof_points, ai_gaps, ai_red_flags,
                  legitimacy, legitimacy_flags
           FROM seen_jobs
           WHERE status = 'new'
           ORDER BY match_score DESC"""
    ).fetchall()
    conn.close()

    listings = []
    for r in rows:
        j = JobListing(
            title=r["title"] or "",
            company=r["company"] or "",
            location=r["location"] or "",
            url=r["url"] or "",
            source=r["source"] or "",
            description=r["description"] or "",
            salary=r["salary"] or "",
            date_found=r["date_found"] or "",
            match_score=r["match_score"] or 0,
            ai_reason=r["ai_reason"] or "",
            ai_matching=json.loads(r["ai_matching"] or "[]"),
            ai_proof_points=json.loads(r["ai_proof_points"] or "[]"),
            ai_gaps=json.loads(r["ai_gaps"] or "[]"),
            ai_red_flags=json.loads(r["ai_red_flags"] or "[]"),
            legitimacy=r["legitimacy"] or "unknown",
            legitimacy_flags=json.loads(r["legitimacy_flags"] or "[]"),
        )
        listings.append(j)
    return listings


# ── HTTP helpers ──────────────────────────────────────────────────────────────

def random_delay(min_s: float = 2.0, max_s: float = 5.0):
    time.sleep(random.uniform(min_s, max_s))


def get_headers() -> dict:
    return {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }


# ── Text helpers ──────────────────────────────────────────────────────────────

def clean_text(text: str) -> str:
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


# ── Match scoring ─────────────────────────────────────────────────────────────

def score_listing(listing: JobListing, profile: dict) -> int:
    score = 0
    title_lower = listing.title.lower()
    location_lower = listing.location.lower()
    company_lower = listing.company.lower()

    # Title: exact keyword match (+50)
    for kw in TITLE_KEYWORDS:
        if kw in title_lower:
            score += 50
            break
    else:
        # Partial match (+15)
        for kw in ["analyst", "data", "finance", "operations", "business", "reporting", "intelligence"]:
            if kw in title_lower:
                score += 15
                break

    # Location (+20)
    for loc in LOCATION_KEYWORDS:
        if loc in location_lower:
            score += 20
            break

    # Target company bonus (+10)
    target_lower = [c.lower() for c in profile.get("target_companies", [])]
    for tc in target_lower:
        if tc in company_lower or company_lower in tc:
            score += 10
            break

    # Seniority penalty (-30)
    for excl in SENIORITY_EXCLUDE:
        if excl in title_lower:
            score -= 30
            break

    return max(0, min(100, score))
