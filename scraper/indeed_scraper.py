#!/usr/bin/env python3
"""
indeed_scraper.py
Scrapes Indeed job listings using httpx + BeautifulSoup.

Note: Indeed has aggressive bot detection. Results may vary. If consistently
blocked, the LinkedIn scraper (Playwright-based) is a more reliable fallback.
"""

import logging
from urllib.parse import urlencode, urljoin

import httpx
from bs4 import BeautifulSoup

from .scraper_utils import (
    JobListing, clean_text, get_headers, is_seen, is_duplicate,
    mark_seen, random_delay, score_listing,
)
from .legitimacy import assess_legitimacy

log = logging.getLogger(__name__)

BASE_URL = "https://www.indeed.com"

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
LOCATION = "Minneapolis, MN"


def _build_search_url(query: str, location: str, start: int = 0) -> str:
    params = {"q": query, "l": location, "fromage": "1", "start": start}
    return f"{BASE_URL}/jobs?{urlencode(params)}"


def _parse_cards(soup: BeautifulSoup) -> list[dict]:
    """Extract raw job data from a search results page."""
    cards = []

    # Indeed periodically changes class names — try multiple selectors
    job_cards = (
        soup.find_all("div", attrs={"data-testid": "slider_item"}) or
        soup.find_all("div", class_=lambda c: c and "job_seen_beacon" in c) or
        soup.find_all("td", class_=lambda c: c and "resultContent" in c)
    )

    for card in job_cards:
        try:
            title_el = card.find("h2", class_=lambda c: c and "jobTitle" in c)
            title = title_el.get_text(strip=True) if title_el else ""

            company_el = (
                card.find("span", {"data-testid": "company-name"}) or
                card.find("span", class_=lambda c: c and "companyName" in c)
            )
            company = company_el.get_text(strip=True) if company_el else ""

            location_el = (
                card.find("div", {"data-testid": "text-location"}) or
                card.find("div", class_=lambda c: c and "companyLocation" in c)
            )
            location = location_el.get_text(strip=True) if location_el else ""

            salary_el = card.find("div", {"data-testid": "attribute_snippet_testid"})
            salary = salary_el.get_text(strip=True) if salary_el else ""

            link_el = title_el.find("a") if title_el else None
            href = link_el.get("href", "") if link_el else ""
            url = urljoin(BASE_URL, href) if href else ""

            if title and company and url:
                cards.append({
                    "title": title, "company": company,
                    "location": location, "salary": salary, "url": url,
                })
        except Exception as e:
            log.debug(f"Card parse error: {e}")

    return cards


def _fetch_description(client: httpx.Client, url: str) -> str:
    try:
        random_delay(1.5, 3.5)
        r = client.get(url, headers=get_headers(), follow_redirects=True, timeout=15)
        if r.status_code != 200:
            return ""
        soup = BeautifulSoup(r.text, "lxml")
        desc_el = (
            soup.find("div", id="jobDescriptionText") or
            soup.find("div", {"data-testid": "jobsearch-jobDescriptionText"})
        )
        return clean_text(desc_el.get_text(separator=" "))[:3000] if desc_el else ""
    except Exception as e:
        log.debug(f"Description fetch error: {e}")
        return ""


def scrape_indeed(profile: dict, pages: int = 3) -> list[JobListing]:
    """
    Scrape Indeed for each search query. Returns new (unseen) listings sorted
    by match score descending.
    """
    listings: list[JobListing] = []
    seen_urls: set[str] = set()

    with httpx.Client(timeout=20, follow_redirects=True) as client:
        for query in SEARCH_QUERIES:
            for page in range(pages):
                start = page * 10
                url = _build_search_url(query, LOCATION, start)
                log.info(f"Indeed | '{query}' page {page + 1}")

                try:
                    random_delay(2, 5)
                    r = client.get(url, headers=get_headers(), timeout=15)

                    if r.status_code == 403:
                        log.warning("Indeed: access denied (bot detection). Try again later.")
                        break
                    if r.status_code != 200:
                        log.warning(f"Indeed: HTTP {r.status_code} for '{query}' p{page + 1}")
                        break

                    soup = BeautifulSoup(r.text, "lxml")
                    cards = _parse_cards(soup)

                    if not cards:
                        log.info(f"Indeed | '{query}' page {page + 1}: no results, stopping")
                        break

                    for card in cards:
                        if card["url"] in seen_urls:
                            continue
                        seen_urls.add(card["url"])

                        listing = JobListing(
                            title=card["title"],
                            company=card["company"],
                            location=card["location"],
                            url=card["url"],
                            source="indeed",
                            salary=card["salary"],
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
                    log.error(f"Indeed error ('{query}' p{page}): {e}")

    return sorted(listings, key=lambda j: j.match_score, reverse=True)
