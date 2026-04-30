"""
Tests for LinkedIn apply button detection and application acceptance checks.

Checks whether a LinkedIn job page has:
  - An Easy Apply button (modal, stays on LinkedIn)
  - An external Apply button (redirects to company site)
  - No apply button at all (expired/closed listing)
  - "No longer accepting applications" or equivalent closed state

Uses Playwright with the saved LinkedIn session. Skips automatically if
the session file does not exist.
"""

import sys
import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

SESSION_PATH = Path(__file__).parent.parent / "profile" / "linkedin_session.json"

pytestmark = pytest.mark.skipif(
    not SESSION_PATH.exists(),
    reason="LinkedIn session not found — run `scrape --source linkedin` to log in first",
)


CLOSED_PHRASES = [
    "no longer accepting applications",
    "no longer available",
    "job is no longer available",
    "this job is closed",
    "application closed",
    "not accepting applications",
    "position has been filled",
    "posting has expired",
]

CLOSED_SELECTORS = [
    ".jobs-details-top-card__apply-error",
    "[class*='closed-job']",
    "[class*='job-closed']",
    "[data-test='job-closed']",
]


def is_accepting_applications(page) -> bool:
    """
    Returns False if the job page shows any sign that applications are closed.
    Checks both page text and known closed-state CSS selectors.
    Returns True only if an apply button is present AND no closed indicators found.
    """
    # Check for closed-state elements
    for sel in CLOSED_SELECTORS:
        try:
            el = page.query_selector(sel)
            if el and el.is_visible():
                return False
        except Exception:
            pass

    # Check page text for closed phrases
    try:
        body_text = page.inner_text("body").lower()
        if any(phrase in body_text for phrase in CLOSED_PHRASES):
            return False
    except Exception:
        pass

    # Must have an apply button to be considered open
    apply_type = _detect_apply_type(page)
    return apply_type != "none"


APPLY_BUTTON_SELECTORS = [
    # Link-based apply (current LinkedIn layout)
    "a[href*='linkedin.com/safety/go']",   # external apply via safety redirect
    "a[href*='/job-apply/']",              # LinkedIn Easy Apply link
    # Button-based apply (older layout)
    "button.jobs-apply-button",
    "button[data-control-name='jobdetails_topcard_inapply']",
    "button[aria-label*='Easy Apply']",
    "a.jobs-apply-button",
    ".jobs-s-apply button",
    "[class*='apply-button']",
]

EASY_APPLY_INDICATORS = [
    "easy apply",
    "linkedin easy apply",
]


def _detect_apply_type(page) -> str:
    """
    Returns one of:
      'easy_apply'  — LinkedIn Easy Apply modal
      'external'    — redirects to company website
      'none'        — no apply button found
    """
    for sel in APPLY_BUTTON_SELECTORS:
        try:
            el = page.query_selector(sel)
            if el and el.is_visible():
                href  = el.get_attribute("href") or ""
                label = (el.inner_text() or el.get_attribute("aria-label") or "").strip().lower()

                # safety/go redirect — only treat as apply if the link text is "Apply"
                if "linkedin.com/safety/go" in href:
                    if "apply" in label:
                        return "external"
                    continue

                if "/job-apply/" in href:
                    return "easy_apply"

                # Button-based: check text/aria-label
                if any(ind in label for ind in EASY_APPLY_INDICATORS):
                    return "easy_apply"
                if "apply" in label:
                    return "external"
        except Exception:
            continue
    return "none"


def _open_job_page(browser, url: str):
    from playwright.sync_api import TimeoutError as PWTimeout
    context = browser.new_context(
        storage_state=str(SESSION_PATH),
        viewport={"width": 1280, "height": 800},
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
    )
    page = context.new_page()
    page.goto(url, wait_until="domcontentloaded", timeout=20000)

    # Wait for apply button area to render
    try:
        page.wait_for_selector(".jobs-s-apply, .jobs-apply-button, [class*='apply']", timeout=8000)
    except PWTimeout:
        pass

    return context, page


# ── Tests ─────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        yield b
        b.close()


def test_session_file_exists():
    """Sanity check — session file must be present before any browser test."""
    assert SESSION_PATH.exists(), "LinkedIn session file missing"


def test_detect_apply_returns_valid_value(browser):
    """
    Open a known public LinkedIn job URL and confirm detection returns
    one of the three expected values.
    """
    # Use LinkedIn's own job search page as a neutral URL — not a specific listing,
    # so no apply button is expected, but the function should still return 'none' gracefully.
    context, page = _open_job_page(browser, "https://www.linkedin.com/jobs/")
    try:
        result = _detect_apply_type(page)
        assert result in ("easy_apply", "external", "none"), f"Unexpected value: {result}"
    finally:
        context.close()


def test_no_apply_button_on_non_job_page(browser):
    """A non-job LinkedIn page should return 'none'."""
    context, page = _open_job_page(browser, "https://www.linkedin.com/feed/")
    try:
        result = _detect_apply_type(page)
        assert result == "none"
    finally:
        context.close()


def test_auth_wall_not_hit(browser):
    """Confirm the session is valid — we should NOT land on a login page."""
    context, page = _open_job_page(browser, "https://www.linkedin.com/feed/")
    try:
        assert "login" not in page.url, "Session expired — landed on login page"
        assert "authwall" not in page.url, "Session expired — hit auth wall"
    finally:
        context.close()


def test_detect_apply_type_function_handles_closed_listing(browser):
    """
    A non-existent job ID should not crash — should return 'none'.
    LinkedIn will show a 'job no longer available' page.
    """
    context, page = _open_job_page(browser, "https://www.linkedin.com/jobs/view/0000000000/")
    try:
        result = _detect_apply_type(page)
        assert result == "none"
    finally:
        context.close()


@pytest.mark.xfail(reason="Hardcoded job listing will eventually close — replace with a fresh URL if this fails")
def test_active_job_is_accepting_applications(browser):
    """Bio-Techne listing should be accepting applications (has Apply button, no closed text)."""
    url = "https://www.linkedin.com/jobs/view/4398321269/"
    context, page = _open_job_page(browser, url)
    try:
        result = is_accepting_applications(page)
        assert result is True, "Expected active job to be accepting applications"
    finally:
        context.close()


def test_invalid_job_not_accepting_applications(browser):
    """A non-existent job ID should not be accepting applications."""
    url = "https://www.linkedin.com/jobs/view/0000000000/"
    context, page = _open_job_page(browser, url)
    try:
        result = is_accepting_applications(page)
        assert result is False, "Expected invalid/closed job to not be accepting applications"
    finally:
        context.close()


def test_non_job_page_not_accepting_applications(browser):
    """A non-job LinkedIn page should not be considered as accepting applications."""
    context, page = _open_job_page(browser, "https://www.linkedin.com/feed/")
    try:
        result = is_accepting_applications(page)
        assert result is False
    finally:
        context.close()


@pytest.mark.xfail(reason="Hardcoded job listing will eventually close — replace with a fresh URL if this fails")
def test_real_job_apply_detection(browser):
    """
    Open the first real job in the review queue and confirm we can detect
    the apply type. Bio-Techne Finance & Accounting BA — ERP Transformation.
    """
    url = "https://www.linkedin.com/jobs/view/4398321269/"
    context, page = _open_job_page(browser, url)
    try:
        result = _detect_apply_type(page)
        print(f"\n  Apply type detected: {result}")
        assert result in ("easy_apply", "external", "none"), f"Unexpected value: {result}"
        # This listing should have an apply button (it's a real active job)
        assert result != "none", "Expected an apply button but found none — listing may be closed"
    finally:
        context.close()
