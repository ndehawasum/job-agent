#!/usr/bin/env python3
"""
workday_filler.py
Workday-specific form filler.

Workday uses `data-automation-id` attributes to identify fields, plus
shadow DOM and React-rendered components. Standard label/input selectors
don't work — this module targets Workday's own automation hooks.

Common Workday ATS automation IDs (mapped to profile fields):
  legalNameSection_firstName  → first name
  legalNameSection_lastName   → last name
  email                       → email
  phone-number                → phone
  addressSection_city         → city
  addressSection_countryRegion → state/region
  addressSection_postalCode   → zip (leave blank)
  linkedin                    → linkedin
  howDidYouHearAboutUs        → "Job board"
  ...and many custom ones per employer
"""

import logging
import random
import time

from playwright.sync_api import Page, TimeoutError as PWTimeout

log = logging.getLogger(__name__)

TYPING_DELAY_MS = 35

# data-automation-id → field_map key
WORKDAY_AUTOMATION_MAP = {
    # Personal
    "legalNameSection_firstName":           "first name",
    "legalNameSection_lastName":            "last name",
    "legalNameSection_middleName":          "",           # skip
    "preferredName":                        "first name",
    "email":                                "email",
    "phone-number":                         "phone",
    "phoneNumber":                          "phone",
    "phone-device-type":                    "",          # dropdown — skip
    # Address
    "addressSection_city":                  "city",
    "addressSection_countryRegion":         "state",
    "addressSection_postalCode":            "zip code",
    "addressSection_addressLine1":          "",          # skip street
    # Education
    "schoolName":                           "university",
    "gpa":                                  "gpa",
    "fieldOfStudy":                         "major",
    "degreeType":                           "",          # dropdown
    "graduationDate":                       "graduation date",
    # Work auth & sponsorship
    "workAuthorizationSection":             "authorized",
    "requiresVisa":                         "require sponsorship",
    "sponsorship":                          "sponsorship",
    "legallyAuthorized":                    "legally authorized",
    "requireSponsorship":                   "require sponsorship",

    # Voluntary self-identification
    "race":                                 "race",
    "ethnicity":                            "ethnicity",
    "gender":                               "gender",
    "disability":                           "disability",
    "veteranStatus":                        "veteran status",
    "protectedVeteran":                     "protected veteran",
    "pronouns":                             "pronouns",
    "genderPronouns":                       "gender pronouns",
    "ageConfirmation":                      "age confirmation",
    "over18":                               "over 18",
    # Social
    "linkedIn":                             "linkedin",
    "linkedin":                             "linkedin",
    "gitHub":                               "github",
    "portfolioUrl":                         "portfolio",
    "websiteUrl":                           "website",
    # Misc
    "howDidYouHearAboutUs":                 "hear about",
    "referral":                             "referral",
    "salaryExpectations":                   "salary",
    "desiredSalary":                        "expected salary",
    "availableStartDate":                   "start date",
}

# Dropdown option text for yes/no questions
YES_OPTIONS  = {"yes", "y", "true", "1", "authorized", "immediately"}
NO_OPTIONS   = {"no", "n", "false", "0", "not required", "no sponsorship needed"}


def _wd_selector(automation_id: str) -> str:
    return f"[data-automation-id='{automation_id}']"


def _type_into(page: Page, selector: str, value: str):
    try:
        el = page.locator(selector).first
        if not el.is_visible():
            return False
        el.click()
        el.fill("")
        el.type(value, delay=TYPING_DELAY_MS)
        time.sleep(random.uniform(0.15, 0.35))
        return True
    except Exception as e:
        log.debug(f"Workday type error ({selector}): {e}")
        return False


def _select_option(page: Page, selector: str, value: str) -> bool:
    """Try to select the best matching option in a Workday custom dropdown."""
    try:
        el = page.locator(selector).first
        if not el.is_visible():
            return False
        el.click()
        time.sleep(0.4)

        # Workday renders options in a listbox
        options = page.query_selector_all("[role='option'], [data-automation-id='promptOption']")
        val_lower = value.lower()

        for opt in options:
            text = opt.inner_text().strip().lower()
            if val_lower in text or text in val_lower:
                opt.click()
                return True

        # Yes/No heuristics
        if val_lower in YES_OPTIONS:
            for opt in options:
                if opt.inner_text().strip().lower() in YES_OPTIONS:
                    opt.click()
                    return True
        if val_lower in NO_OPTIONS:
            for opt in options:
                if opt.inner_text().strip().lower() in NO_OPTIONS:
                    opt.click()
                    return True

        # Press Escape to close without selecting
        page.keyboard.press("Escape")
        return False
    except Exception as e:
        log.debug(f"Workday select error ({selector}): {e}")
        return False


def _highlight(page: Page, selector: str, color: str = "#fef08a"):
    try:
        page.locator(selector).first.evaluate(
            f"el => el.style.border = '3px solid {color}'"
        )
    except Exception:
        pass


def fill_workday(page: Page, field_map: dict, cover_letter: str) -> tuple[int, int]:
    """
    Fill a Workday application form.
    Returns (filled_count, unknown_count).
    """
    filled  = 0
    unknown = 0

    try:
        page.wait_for_selector("[data-automation-id]", timeout=12000)
    except PWTimeout:
        log.warning("Workday: no [data-automation-id] elements found — page may not have loaded")
        return 0, 0

    for automation_id, field_key in WORKDAY_AUTOMATION_MAP.items():
        selector = _wd_selector(automation_id)
        try:
            els = page.query_selector_all(selector)
            if not els:
                continue
            el = page.locator(selector).first
            if not el.is_visible():
                continue

            if not field_key:
                continue  # explicitly skipped field

            value = field_map.get(field_key, "")
            if not value:
                continue

            tag      = el.evaluate("el => el.tagName.toLowerCase()")
            el_type  = el.get_attribute("type") or ""
            role     = el.get_attribute("role") or ""

            if tag == "input" and el_type not in ("submit", "button", "file", "checkbox", "radio"):
                ok = _type_into(page, selector, value)
                if ok:
                    log.info(f"  Workday: [{automation_id}] → '{value[:40]}'")
                    filled += 1
            elif tag == "textarea":
                el.click()
                el.fill(value)
                filled += 1
                log.info(f"  Workday: [{automation_id}] textarea → '{value[:40]}'")
            elif role == "combobox" or tag == "select":
                ok = _select_option(page, selector, value)
                if ok:
                    log.info(f"  Workday: [{automation_id}] dropdown → '{value}'")
                    filled += 1

        except Exception as e:
            log.debug(f"Workday field error ({automation_id}): {e}")

    # Cover letter — Workday often uses a generic textarea or rich-text editor
    if cover_letter:
        cl_selectors = [
            "textarea[data-automation-id='coverLetter']",
            "textarea[data-automation-id='coverLetterText']",
            "[data-automation-id='coverLetterSection'] textarea",
            "[data-automation-id='richTextEditor'] [contenteditable='true']",
        ]
        for sel in cl_selectors:
            try:
                el = page.locator(sel).first
                if el.is_visible():
                    el.click()
                    el.fill(cover_letter)
                    log.info("  Workday: cover letter filled")
                    filled += 1
                    break
            except Exception:
                continue

    # Scan for any remaining visible unfilled inputs and highlight them
    remaining = page.query_selector_all(
        "input[type='text']:not([value]):not([data-automation-id]), "
        "textarea:not([data-automation-id])"
    )
    for el in remaining:
        try:
            if el.is_visible() and not el.input_value():
                el.evaluate("el => el.style.border = '3px solid #fef08a'")
                unknown += 1
        except Exception:
            pass

    return filled, unknown
