#!/usr/bin/env python3
"""
linkedin_scraper.py
Scrapes LinkedIn Jobs using Playwright with a stored cookie session.

First run:
  Opens a real browser window — log in to LinkedIn manually.
  Session is saved to profile/linkedin_session.json and reused silently
  on every subsequent run.
"""

import json
import logging
import random
import re
import time
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

from .scraper_utils import (
    JobListing, clean_text, is_seen, is_duplicate, mark_seen,
    random_delay, score_listing,
)
from .legitimacy import assess_legitimacy, strip_linkedin_artifacts

log = logging.getLogger(__name__)

SESSION_PATH = Path(__file__).parent.parent / "profile" / "linkedin_session.json"

SEARCH_QUERIES = [
    # Direct title matches
    "data analyst",
    "finance analyst",
    "operations analyst",
    "business analyst",
    # Broader — catch non-standard titles with matching responsibilities
    "reporting analyst",
    "supply chain analyst",
    "business intelligence analyst",
    "process improvement specialist",
    "operations coordinator",
    "data specialist",
    "workforce analyst",
    "insights analyst",
]
LOCATION   = "Minneapolis, Minnesota, United States"
JOBS_BASE  = "https://www.linkedin.com/jobs/search/"
LOGIN_URL  = "https://www.linkedin.com/login"
MAX_PAGES  = 3   # LinkedIn shows ~25 jobs per page


# ── Session management ────────────────────────────────────────────────────────

def _save_session(context):
    SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
    context.storage_state(path=str(SESSION_PATH))
    log.info(f"LinkedIn session saved to {SESSION_PATH}")


def _session_exists() -> bool:
    return SESSION_PATH.exists()


def _login_and_save(playwright):
    """Open a headed browser, let the user log in, then save the session."""
    print("\n" + "=" * 60)
    print("  LinkedIn — First-time setup")
    print("=" * 60)
    print("  A browser window will open. Log in to LinkedIn, then")
    print("  return here and press Enter to save your session.\n")
    input("  Press Enter to open the browser...")

    browser = playwright.chromium.launch(headless=False)
    context = browser.new_context(
        viewport={"width": 1280, "height": 800},
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
    )
    page = context.new_page()
    page.goto(LOGIN_URL, wait_until="domcontentloaded")

    print("\n  Browser is open. Log in to LinkedIn now.")
    print("  Once you are on your LinkedIn feed (fully logged in),")
    input("  press Enter here to save your session and start scraping... ")

    _save_session(context)
    browser.close()
    print("  Session saved. Future runs will be silent.\n")


# ── Scraping helpers ──────────────────────────────────────────────────────────

def _build_search_url(query: str, start: int = 0) -> str:
    params = {
        "keywords":   query,
        "location":   LOCATION,
        "f_TPR":      "r604800",  # posted in last 7 days
        "start":      start,
        "sortBy":     "DD",       # date descending
    }
    return f"{JOBS_BASE}?{urlencode(params)}"


def _slow_scroll(page, steps: int = 4):
    """Scroll down gradually to trigger lazy-loaded content."""
    for _ in range(steps):
        page.mouse.wheel(0, random.randint(400, 700))
        time.sleep(random.uniform(0.4, 0.9))


def _extract_job_cards(page) -> list[dict]:
    """Pull job cards from the current search results page."""
    cards = []

    # Try multiple container selectors — LinkedIn changes class names frequently
    CONTAINER_SELECTORS = [
        "li.jobs-search-results__list-item",
        "li[data-occludable-job-id]",
        "div[data-job-id]",
        ".job-search-card",
        ".jobs-search-results-list li",
    ]

    found_selector = None
    for sel in CONTAINER_SELECTORS:
        try:
            page.wait_for_selector(sel, timeout=5000)
            found_selector = sel
            log.info(f"LinkedIn | matched card selector: {sel}")
            break
        except PlaywrightTimeout:
            continue

    if not found_selector:
        log.warning("LinkedIn | no job card selector matched — page structure may have changed")
        log.debug(f"LinkedIn | page URL: {page.url}")
        log.debug(f"LinkedIn | page title: {page.title()}")
        return cards

    _slow_scroll(page)

    items = page.query_selector_all(found_selector)
    log.info(f"LinkedIn | found {len(items)} card elements")

    for item in items:
        try:
            # Title + href — try multiple selectors
            title_el = item.query_selector(
                "a.job-card-list__title--link, "
                "a.job-card-list__title, "
                "a.job-card-container__link, "
                "a[data-control-name='jobcard_title'], "
                "a.base-card__full-link, "
                "[class*='job-card'] a[href*='/jobs/view/']"
            )
            # Company
            comp_el = item.query_selector(
                ".job-card-container__company-name, "
                ".artdeco-entity-lockup__subtitle, "
                ".job-card-container__primary-description, "
                ".base-search-card__subtitle, "
                "[class*='company-name']"
            )
            # Location
            loc_el = item.query_selector(
                ".job-card-container__metadata-item, "
                ".artdeco-entity-lockup__caption, "
                ".job-card-container__metadata-wrapper li, "
                ".base-search-card__metadata, "
                "[class*='location']"
            )

            href    = title_el.get_attribute("href") if title_el else ""
            title   = title_el.inner_text().strip()  if title_el else ""
            company = comp_el.inner_text().strip()   if comp_el  else ""
            location = loc_el.inner_text().strip()   if loc_el   else ""

            # Skip Easy Apply listings — they apply on LinkedIn, not the company site
            card_text = item.inner_text().lower()
            if "easy apply" in card_text:
                log.debug(f"Skipping Easy Apply: {title} — {company}")
                continue

            # Fallback: extract job ID from data attribute and build URL
            if not href:
                job_id = item.get_attribute("data-occludable-job-id") or item.get_attribute("data-job-id")
                if job_id:
                    href = f"https://www.linkedin.com/jobs/view/{job_id}/"

            if title and href:
                url = href.split("?")[0]
                if not url.startswith("http"):
                    url = "https://www.linkedin.com" + url
                cards.append({"title": title, "company": company,
                               "location": location, "url": url})
        except Exception as e:
            log.debug(f"Card parse error: {e}")

    return cards


def _fetch_description(page, url: str) -> str:
    """Navigate to a job detail page and extract the description text."""
    try:
        random_delay(1.5, 3.0)
        page.goto(url, wait_until="domcontentloaded", timeout=15000)
        _slow_scroll(page, steps=2)

        # Try to expand "Show more" if present
        try:
            page.click("button.jobs-description__footer-button", timeout=2000)
        except Exception:
            pass

        desc_el = page.query_selector(
            "div.jobs-description-content__text, "
            "div.jobs-description__content, "
            "div#job-details"
        )
        if desc_el:
            return clean_text(desc_el.inner_text())[:3000]
    except Exception as e:
        log.debug(f"Description fetch error ({url}): {e}")
    return ""


# ── Main scraper ──────────────────────────────────────────────────────────────

def scrape_linkedin(profile: dict) -> list[JobListing]:
    """
    Scrape LinkedIn Jobs for each search query.
    First run opens a browser for manual login. Subsequent runs are silent.
    Returns new (unseen) listings sorted by match score descending.
    """
    listings: list[JobListing] = []
    seen_urls: set[str] = set()

    with sync_playwright() as pw:
        # ── Session setup ──
        if not _session_exists():
            _login_and_save(pw)

        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            storage_state=str(SESSION_PATH),
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        search_page = context.new_page()
        detail_page = context.new_page()

        try:
            for query in SEARCH_QUERIES:
                for page_num in range(MAX_PAGES):
                    start = page_num * 25
                    url = _build_search_url(query, start)
                    log.info(f"LinkedIn | '{query}' page {page_num + 1}")

                    try:
                        random_delay(2.0, 4.0)
                        search_page.goto(url, wait_until="domcontentloaded", timeout=20000)

                        # Detect login wall
                        if "authwall" in search_page.url or "login" in search_page.url:
                            log.warning("LinkedIn session expired — delete profile/linkedin_session.json and re-run.")
                            print("\n[!] LinkedIn session expired. Delete profile/linkedin_session.json and run again to re-login.")
                            browser.close()
                            return listings

                        cards = _extract_job_cards(search_page)
                        if not cards:
                            log.info(f"LinkedIn | '{query}' page {page_num + 1}: no results")
                            break

                        for card in cards:
                            if card["url"] in seen_urls:
                                continue
                            seen_urls.add(card["url"])

                            # Strip LinkedIn "with verification" badge artifact before hashing
                            clean_title = strip_linkedin_artifacts(card["title"])

                            listing = JobListing(
                                title=clean_title,
                                company=card["company"],
                                location=card["location"],
                                url=card["url"],
                                source="linkedin",
                            )

                            if is_seen(listing.url_hash):
                                continue
                            if is_duplicate(listing.title, listing.company):
                                continue

                            listing.match_score = score_listing(listing, profile)
                            listing.legitimacy, listing.legitimacy_flags = assess_legitimacy(listing)
                            mark_seen(listing)
                            listings.append(listing)
                            log.info(f"  + [{listing.match_score:>3}] {listing.title} — {listing.company}")

                    except Exception as e:
                        log.error(f"LinkedIn error ('{query}' p{page_num}): {e}")

        finally:
            # Refresh session cookie expiry on every run
            _save_session(context)
            browser.close()

    return sorted(listings, key=lambda j: j.match_score, reverse=True)
