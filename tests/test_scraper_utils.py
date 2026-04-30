"""Tests for scraper_utils: JobListing, scoring, deduplication."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from scraper.scraper_utils import JobListing, score_listing, clean_text

PROFILE = {
    "target_companies": ["Cargill", "U.S. Bank", "Mortenson"],
    "target_roles": ["Data Analyst", "Finance Analyst"],
}


# ── JobListing ────────────────────────────────────────────────────────────────

def test_url_hash_is_set():
    job = JobListing(title="Analyst", company="Acme", location="MN", url="https://example.com/job/1", source="test")
    assert len(job.url_hash) == 64  # SHA-256 hex


def test_same_url_same_hash():
    url = "https://example.com/job/42"
    j1 = JobListing(title="A", company="B", location="C", url=url, source="test")
    j2 = JobListing(title="X", company="Y", location="Z", url=url, source="test")
    assert j1.url_hash == j2.url_hash


def test_different_urls_different_hashes():
    j1 = JobListing(title="A", company="B", location="C", url="https://example.com/1", source="test")
    j2 = JobListing(title="A", company="B", location="C", url="https://example.com/2", source="test")
    assert j1.url_hash != j2.url_hash


def test_date_auto_set():
    job = JobListing(title="A", company="B", location="C", url="https://example.com/x", source="test")
    assert job.date_found != ""


# ── Scoring ───────────────────────────────────────────────────────────────────

def test_score_exact_title_match():
    job = JobListing(title="Data Analyst", company="Random Corp", location="Remote", url="https://x.com/1", source="test")
    score = score_listing(job, PROFILE)
    assert score >= 50


def test_score_target_company_bonus():
    job_with    = JobListing(title="Data Analyst", company="Cargill",      location="Minneapolis, MN", url="https://x.com/2", source="test")
    job_without = JobListing(title="Data Analyst", company="Unknown Corp", location="Minneapolis, MN", url="https://x.com/3", source="test")
    assert score_listing(job_with, PROFILE) > score_listing(job_without, PROFILE)


def test_score_location_bonus():
    job_mpls   = JobListing(title="Data Analyst", company="X", location="Minneapolis, MN", url="https://x.com/4", source="test")
    job_remote = JobListing(title="Data Analyst", company="X", location="Remote",           url="https://x.com/5", source="test")
    job_other  = JobListing(title="Data Analyst", company="X", location="Dallas, TX",       url="https://x.com/6", source="test")
    assert score_listing(job_mpls, PROFILE)   > score_listing(job_other, PROFILE)
    assert score_listing(job_remote, PROFILE) > score_listing(job_other, PROFILE)


def test_score_seniority_penalty():
    job_senior = JobListing(title="Director of Data Analytics", company="X", location="MN", url="https://x.com/7", source="test")
    job_junior = JobListing(title="Data Analyst",               company="X", location="MN", url="https://x.com/8", source="test")
    assert score_listing(job_senior, PROFILE) < score_listing(job_junior, PROFILE)


def test_score_capped_0_to_100():
    job = JobListing(title="Data Analyst", company="Cargill", location="Minneapolis, MN", url="https://x.com/9", source="test")
    score = score_listing(job, PROFILE)
    assert 0 <= score <= 100


def test_score_empty_profile():
    job = JobListing(title="Data Analyst", company="X", location="MN", url="https://x.com/10", source="test")
    score = score_listing(job, {})
    assert 0 <= score <= 100


# ── clean_text ────────────────────────────────────────────────────────────────

def test_clean_text_collapses_whitespace():
    assert clean_text("hello   world\n\nfoo") == "hello world foo"


def test_clean_text_strips():
    assert clean_text("  hello  ") == "hello"


def test_clean_text_empty():
    assert clean_text("") == ""
