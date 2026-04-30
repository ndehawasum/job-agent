#!/usr/bin/env python3
"""
greenhouse_scraper.py
Scrapes Greenhouse job boards via their public JSON API.

To find a company's board token visit:
  https://boards.greenhouse.io/{token}/jobs
"""

import logging
import re

import httpx

from .scraper_utils import (
    JobListing, is_seen, mark_seen, random_delay, score_listing,
)
from .legitimacy import assess_legitimacy
from .description_enricher import enrich_listing, needs_enrichment

log = logging.getLogger(__name__)

# Company name → Greenhouse board token.
# Add more by visiting boards.greenhouse.io and noting the slug in the URL.
GREENHOUSE_BOARDS: dict[str, str] = {
    "Boston Scientific":    "bostonscientific",
    "C.H. Robinson":        "chrobinson",
    "Cargill":              "cargill",
    "Empyrean":             "empyrean",
    "Medtronic":            "medtronic",
    "Mortenson":            "mortenson",
    "nVent":                "nvent",
    "Ovative Group":        "ovativegroup",
    "Polaris":              "polarisind",
    "Prime Therapeutics":   "primetherapeutics",
    "RVO Health":           "rvohealth",
    "Starkey":              "starkey",
    "Xcel Energy":          "xcelenergy",
}

API_URL  = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
JOB_URL  = "https://boards.greenhouse.io/{token}/jobs/{job_id}"


def scrape_greenhouse(profile: dict) -> list[JobListing]:
    """
    Fetch all open roles from each Greenhouse board and return new (unseen)
    listings sorted by match score descending.
    """
    listings: list[JobListing] = []

    with httpx.Client(timeout=20) as client:
        for company, token in GREENHOUSE_BOARDS.items():
            try:
                random_delay(0.5, 1.5)
                r = client.get(API_URL.format(token=token), timeout=15)

                if r.status_code == 404:
                    log.warning(f"Greenhouse: board '{token}' not found — token may be wrong")
                    continue
                if r.status_code != 200:
                    log.warning(f"Greenhouse {company}: HTTP {r.status_code}")
                    continue

                jobs = r.json().get("jobs", [])
                log.info(f"Greenhouse | {company}: {len(jobs)} open roles")

                for job in jobs:
                    job_url = JOB_URL.format(token=token, job_id=job["id"])
                    location = job.get("location", {}).get("name", "")

                    # Strip HTML tags from description if present
                    raw_desc = job.get("content", "") or ""
                    description = re.sub(r"<[^>]+>", " ", raw_desc)
                    description = re.sub(r"\s+", " ", description).strip()[:3000]

                    listing = JobListing(
                        title=job.get("title", ""),
                        company=company,
                        location=location,
                        url=job_url,
                        source="greenhouse",
                        description=description,
                    )

                    if is_seen(listing.url_hash):
                        continue

                    # Enrich missing descriptions by scraping the board page
                    if needs_enrichment(listing):
                        enrich_listing(listing, client)

                    listing.match_score = score_listing(listing, profile)
                    listing.legitimacy, listing.legitimacy_flags = assess_legitimacy(listing)
                    mark_seen(listing)
                    listings.append(listing)
                    desc_flag = "" if listing.description else " [dim][no description][/dim]"
                    log.info(f"  + [{listing.match_score:>3}] {listing.title} — {company} ({location}){desc_flag}")

            except Exception as e:
                log.error(f"Greenhouse error ({company}): {e}")

    return sorted(listings, key=lambda j: j.match_score, reverse=True)
