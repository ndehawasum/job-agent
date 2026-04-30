#!/usr/bin/env python3
"""
description_enricher.py
Fetches missing job descriptions by scraping the human-readable job page
when the API/scraper returned nothing useful.

Priority order:
  1. Greenhouse board page  (boards.greenhouse.io/{token}/jobs/{id})
  2. Lever job page         (jobs.lever.co/{company}/{id})
  3. Generic career page    (follow the listing URL directly)

Called automatically during scraping when description is blank or too short.
"""

import html as html_module
import logging
import re
import time
import random

import httpx
from bs4 import BeautifulSoup

from .scraper_utils import JobListing, clean_text, get_headers, update_description

log = logging.getLogger(__name__)

MIN_DESCRIPTION_LENGTH = 150   # anything shorter is considered missing


def needs_enrichment(listing: JobListing) -> bool:
    return len(listing.description.strip()) < MIN_DESCRIPTION_LENGTH


def _strip_html(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    # Remove script/style noise
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return clean_text(soup.get_text(separator=" "))


def _fetch_page(url: str, client: httpx.Client) -> str:
    """Fetch a page and return cleaned text. Returns '' on failure."""
    try:
        time.sleep(random.uniform(1.0, 2.5))
        r = client.get(url, headers=get_headers(), follow_redirects=True, timeout=15)
        if r.status_code != 200:
            log.debug(f"Enricher: HTTP {r.status_code} for {url}")
            return ""
        return r.text
    except Exception as e:
        log.debug(f"Enricher fetch error ({url}): {e}")
        return ""


def _fetch_greenhouse_api(url: str, client: httpx.Client) -> str:
    """
    Use the Greenhouse JSON API to fetch a single job's description.
    Converts the board URL to the API endpoint automatically.

    Board URL:  boards.greenhouse.io/{token}/jobs/{id}
    API URL:    boards-api.greenhouse.io/v1/boards/{token}/jobs/{id}
    """
    try:
        # Extract token and job_id from URL
        # e.g. https://boards.greenhouse.io/rvohealth/jobs/4673725005
        parts = url.rstrip("/").split("/")
        job_id = parts[-1]
        token  = parts[-3]
        api_url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{job_id}"
        time.sleep(random.uniform(0.5, 1.5))
        r = client.get(api_url, headers=get_headers(), timeout=15)
        if r.status_code != 200:
            return ""
        data    = r.json()
        raw     = data.get("content", "") or ""
        raw     = html_module.unescape(raw)   # decode &lt; &gt; &amp; etc.
        text    = re.sub(r"<[^>]+>", " ", raw)
        return clean_text(text)
    except Exception as e:
        log.debug(f"Greenhouse API enrichment error: {e}")
        return ""


def _extract_greenhouse(html: str) -> str:
    """Extract description from a Greenhouse job board page (JS-rendered fallback)."""
    soup = BeautifulSoup(html, "lxml")
    for selector in ["div#content", "div.job-post", "div.job__description",
                     "section.content", "div[class*='description']"]:
        el = soup.select_one(selector)
        if el:
            return clean_text(el.get_text(separator=" "))
    return ""


def _extract_lever(html: str) -> str:
    """Extract description from a Lever job page."""
    soup = BeautifulSoup(html, "lxml")
    for selector in ["div.section-wrapper", "div[class*='content']",
                     "div.posting-description"]:
        el = soup.select_one(selector)
        if el:
            return clean_text(el.get_text(separator=" "))
    return ""


def _extract_generic(html: str) -> str:
    """Best-effort extraction from any career page."""
    soup = BeautifulSoup(html, "lxml")

    # Try common job description containers
    candidates = soup.find_all(
        ["div", "section", "article"],
        attrs={"class": re.compile(r"(job|description|content|posting|detail)", re.I)}
    )
    if candidates:
        # Pick the longest one — most likely the real description
        best = max(candidates, key=lambda el: len(el.get_text()))
        text = clean_text(best.get_text(separator=" "))
        if len(text) > MIN_DESCRIPTION_LENGTH:
            return text

    # Last resort — just grab all paragraph text
    paras = " ".join(p.get_text() for p in soup.find_all("p"))
    return clean_text(paras)


def enrich_listing(listing: JobListing, client: httpx.Client | None = None) -> bool:
    """
    Attempt to fetch a missing description for a single listing.
    Updates listing.description in place.
    Returns True if enrichment succeeded.
    """
    if not needs_enrichment(listing):
        return True  # already has a description

    close_client = False
    if client is None:
        client = httpx.Client(timeout=20)
        close_client = True

    try:
        url   = listing.url
        lower = url.lower()
        html  = _fetch_page(url, client)

        if not html:
            return False

        if "greenhouse.io" in lower:
            # Try the JSON API first — much more reliable than scraping JS-rendered page
            text = _fetch_greenhouse_api(url, client)
            if not text:
                text = _extract_greenhouse(html)
        elif "lever.co" in lower:
            text = _extract_lever(html)
        else:
            text = _extract_generic(html)

        if len(text) >= MIN_DESCRIPTION_LENGTH:
            listing.description = text[:3000]
            update_description(listing.url_hash, listing.description)
            log.info(f"Enriched '{listing.title}' at {listing.company} ({len(text)} chars)")
            return True
        else:
            log.debug(f"Enrichment found too little text for '{listing.title}' ({len(text)} chars)")
            return False

    finally:
        if close_client:
            client.close()


def enrich_batch(listings: list[JobListing]) -> tuple[int, int]:
    """
    Enrich all listings that are missing descriptions.
    Returns (enriched_count, failed_count).
    """
    to_enrich = [j for j in listings if needs_enrichment(j)]
    if not to_enrich:
        return 0, 0

    log.info(f"Enriching {len(to_enrich)} listings missing descriptions...")
    enriched = 0
    failed   = 0

    with httpx.Client(timeout=20) as client:
        for listing in to_enrich:
            ok = enrich_listing(listing, client)
            if ok:
                enriched += 1
            else:
                failed += 1

    return enriched, failed
