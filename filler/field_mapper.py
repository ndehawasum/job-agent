#!/usr/bin/env python3
"""
field_mapper.py
Maps common application form field labels to profile data.
Goal: fill as many fields as possible automatically, leave yellow only what
genuinely requires human judgment.
"""

import re
from datetime import date


def _normalize(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _infer_years_of_experience(profile: dict) -> str:
    """
    Calculate total years of relevant professional experience from profile.
    Uses date ranges in experience entries.
    """
    total_months = 0
    current_year = date.today().year

    for exp in profile.get("experience", []):
        dates = exp.get("dates", "")
        # Skip roles flagged as not relevant
        if "omit" in exp.get("include_when", "").lower():
            continue
        try:
            parts = [p.strip() for p in dates.split("–")]
            if len(parts) != 2:
                continue
            start_str = parts[0]
            end_str   = parts[1]

            def parse_year_month(s):
                s = s.strip()
                if s.lower() in ("present", "current", "now"):
                    return current_year, date.today().month
                # e.g. "May 2022" or "August 2022"
                months_map = {
                    "january": 1, "february": 2, "march": 3, "april": 4,
                    "may": 5, "june": 6, "july": 7, "august": 8,
                    "september": 9, "october": 10, "november": 11, "december": 12,
                    "jan": 1, "feb": 2, "mar": 3, "apr": 4,
                    "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
                }
                tokens = s.lower().split()
                year  = int([t for t in tokens if t.isdigit() and len(t) == 4][0])
                month = next((months_map[t] for t in tokens if t in months_map), 1)
                return year, month

            sy, sm = parse_year_month(start_str)
            ey, em = parse_year_month(end_str)
            total_months += (ey - sy) * 12 + (em - sm)
        except Exception:
            continue

    years = max(0, round(total_months / 12, 1))
    # Round to nearest common answer: 0, 1, 2, 3...
    return str(int(years)) if years >= 1 else "Less than 1"


def build_field_map(profile: dict) -> dict[str, str]:
    """
    Returns a normalized-label → value mapping built from the profile.
    Keys are already normalized so matching is a simple containment check.
    """
    p    = profile["personal"]
    edu  = profile["education"][0]
    s    = profile.get("self_identification", {})

    name_parts = p["name"].split()
    first = name_parts[0]
    last  = name_parts[-1]

    # Phone: strip non-digits for country-code variants
    phone_raw    = p.get("phone", "")
    phone_digits = re.sub(r"\D", "", phone_raw)
    phone_cc     = "+1"          # US country code
    phone_local  = phone_digits[-10:] if len(phone_digits) >= 10 else phone_digits

    years_exp = _infer_years_of_experience(profile)

    return {
        # ── Name ──────────────────────────────────────────────────────────────
        "first name":            first,
        "first":                 first,
        "given name":            first,
        "last name":             last,
        "last":                  last,
        "surname":               last,
        "family name":           last,
        "full name":             p["name"],
        "legal name":            p["name"],
        "name":                  p["name"],

        # ── Contact ───────────────────────────────────────────────────────────
        "email":                 p["email"],
        "email address":         p["email"],
        "phone":                 phone_raw,
        "phone number":          phone_raw,
        "mobile":                phone_raw,
        "cell":                  phone_raw,
        "telephone":             phone_raw,
        "country code":          phone_cc,
        "phone country code":    phone_cc,
        "country calling code":  phone_cc,
        "area code":             phone_local[:3],

        # ── Location ──────────────────────────────────────────────────────────
        "city":                  "Minneapolis",
        "state":                 "Minnesota",
        "state province":        "Minnesota",
        "province":              "Minnesota",
        "location":              p["location"],
        "address":               p["location"],
        "country":               "United States",
        "country of residence":  "United States",
        "zip":                   "55441",
        "zip code":              "55441",
        "postal":                "55441",
        "postal code":           "55441",

        # ── Links ─────────────────────────────────────────────────────────────
        "linkedin":              p.get("linkedin", ""),
        "linkedin url":          p.get("linkedin", ""),
        "linkedin profile":      p.get("linkedin", ""),
        "github":                p.get("github", ""),
        "github url":            p.get("github", ""),
        "portfolio":             p.get("github", ""),
        "website":               p.get("linkedin", ""),
        "personal website":      p.get("linkedin", ""),
        "personal url":          p.get("linkedin", ""),

        # ── Education ─────────────────────────────────────────────────────────
        "university":            edu["school"],
        "school":                edu["school"],
        "college":               edu["school"],
        "institution":           edu["school"],
        "degree":                edu["degrees"][0],
        "degree type":           "Bachelor's",
        "degree level":          "Bachelor's",
        "highest degree":        "Bachelor's",
        "highest education":     "Bachelor's",
        "highest level of education": "Bachelor's",
        "major":                 "Data Science",
        "field of study":        "Data Science",
        "concentration":         "Data Science",
        "minor":                 "Operations & Supply Chain Management",
        "gpa":                   edu["gpa"],
        "grade point average":   edu["gpa"],
        "graduation":            edu["graduation"],
        "graduation date":       edu["graduation"],
        "graduation year":       edu["graduation"].split()[-1],
        "expected graduation":   edu["graduation"],

        # ── Experience ────────────────────────────────────────────────────────
        "years of experience":        years_exp,
        "years experience":           years_exp,
        "how many years":             years_exp,
        "total experience":           years_exp,
        "relevant experience":        years_exp,
        "professional experience":    years_exp,
        "work experience":            years_exp,
        "current employer":           "Seeking new opportunity",
        "current company":            "Seeking new opportunity",
        "current title":              "Recent Graduate — Data Science & Operations",
        "current job title":          "Recent Graduate — Data Science & Operations",
        "desired title":              "Data Analyst",
        "desired role":               "Data Analyst",
        "notice period":              "Immediately available",
        "notice":                     "Immediately available",

        # ── Work auth & sponsorship ───────────────────────────────────────────
        "authorized":                 "Yes",
        "work authorization":         "Yes",
        "legally authorized":         "Yes",
        "authorized to work":         "Yes",
        "us work authorization":      "Yes",
        "sponsorship":                s.get("sponsorship", "No"),
        "require sponsorship":        s.get("require_sponsorship", "No"),
        "need sponsorship":           s.get("require_sponsorship", "No"),
        "visa sponsorship":           s.get("require_sponsorship", "No"),
        "visa":                       "No",
        "work permit":                "Yes",
        "right to work":              "Yes",

        # ── Age ───────────────────────────────────────────────────────────────
        "18 years":                   s.get("over_18", "Yes"),
        "over 18":                    s.get("over_18", "Yes"),
        "at least 18":                s.get("age_confirmation", "Yes"),
        "age confirmation":           s.get("age_confirmation", "Yes"),
        "minimum age":                s.get("age_confirmation", "Yes"),

        # ── Voluntary self-identification ─────────────────────────────────────
        "race":                       s.get("race", "Decline to self-identify"),
        "ethnicity":                  s.get("ethnicity", "Decline to self-identify"),
        "racial":                     s.get("race", "Decline to self-identify"),
        "gender":                     s.get("gender", "Decline to self-identify"),
        "sex":                        s.get("gender", "Decline to self-identify"),
        "pronouns":                   s.get("pronouns", "Decline to provide"),
        "gender pronouns":            s.get("pronouns", "Decline to provide"),
        "preferred pronouns":         s.get("pronouns", "Decline to provide"),
        "disability":                 s.get("disability", "I don't have a disability"),
        "disabled":                   s.get("disability", "I don't have a disability"),
        "veteran":                    s.get("veteran", "I am not a protected veteran"),
        "veteran status":             s.get("veteran", "I am not a protected veteran"),
        "military":                   s.get("veteran", "I am not a protected veteran"),
        "protected veteran":          s.get("veteran", "I am not a protected veteran"),
        "military status":            s.get("veteran", "I am not a protected veteran"),

        # ── Languages ─────────────────────────────────────────────────────────
        "languages":                  "English, French",
        "language":                   "English",
        "primary language":           "English",
        "english proficiency":        "Fluent",
        "second language":            "French",

        # ── Salary ────────────────────────────────────────────────────────────
        "salary":                     "",
        "expected salary":            "",
        "desired salary":             "",
        "compensation":               "",
        "salary expectation":         "",
        "pay expectation":            "",

        # ── Misc ──────────────────────────────────────────────────────────────
        "start date":                 "Immediately",
        "available":                  "Immediately",
        "availability":               "Immediately",
        "when can you start":         "Immediately",
        "earliest start":             "Immediately",
        "hear about":                 "Job board",
        "how did you hear":           "Job board",
        "how did you find":           "Job board",
        "source":                     "Job board",
        "referral":                   "",
        "referred by":                "",
        "cover letter optional":      "",
        "additional comments":        "",
        "anything else":              "",
    }


# Label sources to try, in priority order
LABEL_SOURCES = [
    "aria-label",
    "label_text",
    "placeholder",
    "name",
    "id",
]

# Keywords that signal a cover letter textarea
COVER_LETTER_SIGNALS = [
    "cover letter", "cover_letter", "coverletter",
    "why do you want", "why are you interested",
    "why this role", "why us", "why join",
    "tell us about yourself", "motivation",
    "additional information", "message",
    "anything else", "comments",
]


def match_field(label_raw: str, field_map: dict) -> str | None:
    """
    Given a raw label string, return the mapped value or None.
    Uses containment matching on normalized strings.
    Empty string values are returned as-is (field exists but intentionally blank).
    """
    if not label_raw:
        return None
    label = _normalize(label_raw)
    # Exact match first
    if label in field_map:
        val = field_map[label]
        return val if val != "" else None
    # Containment: prefer longer (more specific) keys to avoid short keys
    # like "name" matching inside "company name" or "employer name".
    matches = [(key, value) for key, value in field_map.items() if key in label]
    if matches:
        key, value = max(matches, key=lambda kv: len(kv[0]))
        return value if value != "" else None
    return None


def is_cover_letter_field(label_raw: str) -> bool:
    """Returns True if this field looks like a cover letter textarea."""
    label = _normalize(label_raw)
    return any(sig in label for sig in COVER_LETTER_SIGNALS)
