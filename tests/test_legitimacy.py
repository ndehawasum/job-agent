"""Tests for the legitimacy heuristic filter."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from scraper.legitimacy import assess_legitimacy, strip_linkedin_artifacts
from scraper.scraper_utils import JobListing


# ── Helpers ───────────────────────────────────────────────────────────────────

def _job(title="Data Analyst", company="U.S. Bank", location="Minneapolis, MN",
         description="x" * 200, url_suffix="1"):
    return JobListing(
        title=title, company=company, location=location,
        url=f"https://example.com/{url_suffix}", source="test",
        description=description,
    )


# ── strip_linkedin_artifacts ──────────────────────────────────────────────────

def test_strip_verification_suffix():
    assert strip_linkedin_artifacts("Data Analyst with verification") == "Data Analyst"

def test_strip_verification_case_insensitive():
    assert strip_linkedin_artifacts("Finance Analyst With Verification") == "Finance Analyst"

def test_strip_no_artifact():
    assert strip_linkedin_artifacts("Operations Analyst") == "Operations Analyst"

def test_strip_empty_string():
    assert strip_linkedin_artifacts("") == ""


# ── assess_legitimacy — high tier ────────────────────────────────────────────

def test_real_company_high_tier():
    tier, flags = assess_legitimacy(_job(company="U.S. Bank"))
    assert tier == "high"
    assert flags == []

def test_target_company_high_tier():
    tier, flags = assess_legitimacy(_job(company="Cargill", location="Wayzata, MN"))
    assert tier == "high"

def test_staffing_agency_not_flagged():
    # Kelly, Kforce, Randstad are real staffing firms — should NOT be flagged
    for company in ["Kelly", "Kforce Inc", "Randstad USA"]:
        tier, flags = assess_legitimacy(_job(company=company))
        assert "aggregator" not in " ".join(flags), f"{company} should not be flagged as aggregator"


# ── assess_legitimacy — aggregator flags ─────────────────────────────────────

def test_remotehunter_flagged():
    tier, flags = assess_legitimacy(_job(company="RemoteHunter", location="United States", description=""))
    assert tier == "suspicious"
    assert any("aggregator" in f for f in flags)

def test_fetchjobs_flagged():
    tier, flags = assess_legitimacy(_job(company="FetchJobs.co", location="United States", description=""))
    assert tier == "suspicious"

def test_jobs_via_dice_company_flagged():
    tier, flags = assess_legitimacy(_job(company="Jobs via Dice", location="Minneapolis, MN"))
    assert any("aggregator" in f for f in flags)

def test_jobs_via_pattern_in_company_name():
    tier, flags = assess_legitimacy(_job(company="Jobs via Eightfold", location="Minneapolis, MN"))
    assert any("aggregator" in f for f in flags)

def test_netrolynx_flagged():
    tier, flags = assess_legitimacy(_job(company="Netrolynx AI", location="United States", description=""))
    assert tier == "suspicious"


# ── assess_legitimacy — no description flag ──────────────────────────────────

def test_no_description_flagged():
    _, flags = assess_legitimacy(_job(description=""))
    assert "no description" in flags

def test_short_description_flagged():
    _, flags = assess_legitimacy(_job(description="x" * 50))
    assert "no description" in flags

def test_long_description_not_flagged():
    _, flags = assess_legitimacy(_job(description="x" * 200))
    assert "no description" not in flags


# ── assess_legitimacy — vague location flag ──────────────────────────────────

def test_united_states_vague():
    _, flags = assess_legitimacy(_job(location="United States"))
    assert "vague location" in flags

def test_us_vague():
    _, flags = assess_legitimacy(_job(location="US"))
    assert "vague location" in flags

def test_minneapolis_not_vague():
    _, flags = assess_legitimacy(_job(location="Minneapolis, MN"))
    assert "vague location" not in flags

def test_remote_with_hybrid_suffix_not_vague():
    # "United States (Remote)" should still be vague — stripping suffix exposes "United States"
    _, flags = assess_legitimacy(_job(location="United States (Remote)"))
    assert "vague location" in flags

def test_minneapolis_hybrid_not_vague():
    _, flags = assess_legitimacy(_job(location="Minneapolis, MN (Hybrid)"))
    assert "vague location" not in flags


# ── Tier mapping ──────────────────────────────────────────────────────────────

def test_zero_flags_is_high():
    tier, _ = assess_legitimacy(_job())
    assert tier == "high"

def test_one_flag_is_medium():
    tier, flags = assess_legitimacy(_job(description=""))  # only no description
    assert tier == "medium"
    assert len(flags) == 1

def test_two_flags_is_low():
    tier, flags = assess_legitimacy(_job(description="", location="United States"))
    assert tier == "low"
    assert len(flags) == 2

def test_three_flags_is_suspicious():
    tier, flags = assess_legitimacy(_job(
        company="RemoteHunter", description="", location="United States"
    ))
    assert tier == "suspicious"
    assert len(flags) >= 3
