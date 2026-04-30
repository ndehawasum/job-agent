"""Tests for field_mapper: label matching, cover letter detection, Workday map."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from filler.field_mapper import build_field_map, match_field, is_cover_letter_field, _normalize
from filler.workday_filler import WORKDAY_AUTOMATION_MAP

PROFILE = {
    "personal": {
        "name": "Ndeh Awasum",
        "email": "awasumndeh@gmail.com",
        "phone": "763-501-7463",
        "location": "Minneapolis, MN",
        "linkedin": "linkedin.com/in/ndeh-awasum",
        "github":   "github.com/ndeh",
        "work_authorization": "U.S. work authorized",
    },
    "education": [{
        "school":     "University of St. Thomas",
        "degrees":    ["Bachelor of Science in Data Science", "Bachelor of Science in Operations"],
        "graduation": "May 2025",
        "gpa":        "3.5",
    }],
}


# ── _normalize ────────────────────────────────────────────────────────────────

def test_normalize_lowercases():
    assert _normalize("First Name") == "first name"

def test_normalize_strips_punctuation():
    assert _normalize("E-mail:") == "e mail"

def test_normalize_collapses_spaces():
    assert _normalize("phone   number") == "phone number"


# ── build_field_map ───────────────────────────────────────────────────────────

def test_field_map_first_name():
    fm = build_field_map(PROFILE)
    assert fm["first name"] == "Ndeh"

def test_field_map_last_name():
    fm = build_field_map(PROFILE)
    assert fm["last name"] == "Awasum"

def test_field_map_full_name():
    fm = build_field_map(PROFILE)
    assert fm["full name"] == "Ndeh Awasum"

def test_field_map_email():
    fm = build_field_map(PROFILE)
    assert fm["email"] == "awasumndeh@gmail.com"

def test_field_map_phone():
    fm = build_field_map(PROFILE)
    assert fm["phone"] == "763-501-7463"

def test_field_map_gpa():
    fm = build_field_map(PROFILE)
    assert fm["gpa"] == "3.5"

def test_field_map_school():
    fm = build_field_map(PROFILE)
    assert fm["university"] == "University of St. Thomas"

def test_field_map_graduation_year():
    fm = build_field_map(PROFILE)
    assert fm["graduation year"] == "2025"


# ── match_field ───────────────────────────────────────────────────────────────

def test_match_exact():
    fm = build_field_map(PROFILE)
    assert match_field("email", fm) == "awasumndeh@gmail.com"

def test_match_case_insensitive():
    fm = build_field_map(PROFILE)
    assert match_field("Email Address", fm) == "awasumndeh@gmail.com"

def test_match_containment():
    fm = build_field_map(PROFILE)
    assert match_field("Your LinkedIn Profile URL", fm) == "linkedin.com/in/ndeh-awasum"

def test_match_phone_variants():
    fm = build_field_map(PROFILE)
    for label in ["Phone", "Phone Number", "Mobile", "Cell", "Telephone"]:
        assert match_field(label, fm) == "763-501-7463", f"Failed for '{label}'"

def test_match_unknown_returns_none():
    fm = build_field_map(PROFILE)
    assert match_field("Favorite Color", fm) is None

def test_match_empty_returns_none():
    fm = build_field_map(PROFILE)
    assert match_field("", fm) is None


# ── is_cover_letter_field ─────────────────────────────────────────────────────

def test_cover_letter_direct():
    assert is_cover_letter_field("Cover Letter") is True

def test_cover_letter_why_question():
    assert is_cover_letter_field("Why do you want to join our team?") is True

def test_cover_letter_motivation():
    assert is_cover_letter_field("Motivation") is True

def test_cover_letter_additional_info():
    assert is_cover_letter_field("Additional Information") is True

def test_not_cover_letter_field():
    assert is_cover_letter_field("First Name") is False
    assert is_cover_letter_field("Phone Number") is False


# ── Workday automation map ────────────────────────────────────────────────────

def test_workday_map_has_key_fields():
    required = [
        "legalNameSection_firstName",
        "legalNameSection_lastName",
        "email",
        "phone-number",
        "addressSection_city",
        "linkedin",
        "gpa",
    ]
    for key in required:
        assert key in WORKDAY_AUTOMATION_MAP, f"Missing Workday key: {key}"

def test_workday_map_values_in_field_map():
    """Every non-empty Workday value should exist as a key in the field map."""
    fm = build_field_map(PROFILE)
    for automation_id, field_key in WORKDAY_AUTOMATION_MAP.items():
        if field_key:
            assert field_key in fm, f"Workday key '{automation_id}' → '{field_key}' not in field_map"
