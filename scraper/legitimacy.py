#!/usr/bin/env python3
"""
legitimacy.py
Heuristic posting-legitimacy filter.

Returns one of four tiers for every JobListing:
  high       — direct company posting, all good signals
  medium     — one minor concern
  low        — two concerns, apply with eyes open
  suspicious — 3+ concerns, likely ghost / aggregator spam

Listings are NEVER dropped — the tier is advisory only.
"""

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .scraper_utils import JobListing

# ── Known job aggregators ─────────────────────────────────────────────────────
# These companies scrape and repost other sites' listings.
# Keep lowercase. Staffing agencies (Kelly, Kforce, Randstad) are NOT here —
# those place real candidates and are in Ndeh's target list.
AGGREGATOR_COMPANIES = {
    "remotehunter",
    "fetchjobs",
    "fetchjobs.co",
    "netrolynx ai",
    "netrolynx",
    "talentally",
    "talent ally",
    "jobs via dice",
    "jobs via eightfold",
    "jobs via indeed",
    "jobs via linkedin",
    "jobs via ziprecruiter",
    "jobs via glassdoor",
}

# Catch-all pattern: any company whose name starts with "jobs via ..."
_JOBS_VIA_RE = re.compile(r"^jobs?\s+via\s+", re.IGNORECASE)

# Locations that give no real signal about where the job is
VAGUE_LOCATIONS = {"united states", "us", "usa", "america", ""}

# LinkedIn appends this to card text when the poster has a verified badge —
# it bleeds into the extracted title. Strip it, don't count as a flag.
_VERIFICATION_RE = re.compile(r"\s*with verification\s*$", re.IGNORECASE)


# ── Public helpers ────────────────────────────────────────────────────────────

def strip_linkedin_artifacts(title: str) -> str:
    """Remove LinkedIn 'with verification' badge text from a job title."""
    return _VERIFICATION_RE.sub("", title).strip()


def assess_legitimacy(listing: "JobListing") -> tuple[str, list[str]]:
    """
    Score a listing's legitimacy heuristically.

    Returns (tier, flags) where tier is one of:
      'high' | 'medium' | 'low' | 'suspicious'
    and flags is a list of human-readable strings describing what triggered.
    """
    flags: list[str] = []
    company_lower = listing.company.lower().strip()
    title_lower   = listing.title.lower()

    # ── Aggregator: company name ──────────────────────────────────────────────
    if company_lower in AGGREGATOR_COMPANIES or _JOBS_VIA_RE.match(company_lower):
        flags.append(f"aggregator ({listing.company})")

    # ── Aggregator: title pattern ("Data Analyst — Jobs via Dice") ───────────
    if _JOBS_VIA_RE.search(title_lower) and "aggregator" not in " ".join(flags):
        flags.append(f"aggregator title pattern")

    # ── No description ────────────────────────────────────────────────────────
    if len(listing.description.strip()) < 150:
        flags.append("no description")

    # ── Vague location ────────────────────────────────────────────────────────
    # Strip common suffixes like "(remote)" / "(hybrid)" before comparing
    loc = listing.location.strip().lower()
    for suffix in ("(remote)", "(hybrid)", "(on-site)", "(on site)", "(contract)"):
        loc = loc.replace(suffix, "").strip()
    if loc in VAGUE_LOCATIONS:
        flags.append("vague location")

    # ── Tier mapping ─────────────────────────────────────────────────────────
    n = len(flags)
    if n == 0:
        tier = "high"
    elif n == 1:
        tier = "medium"
    elif n == 2:
        tier = "low"
    else:
        tier = "suspicious"

    return tier, flags
