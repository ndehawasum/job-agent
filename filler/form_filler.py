#!/usr/bin/env python3
"""
form_filler.py
Opens a job application URL in a headed Playwright browser, auto-fills
every field it can match, highlights unknowns in yellow, then hands off
to the user for final review and submission.

Supported platforms (best to worst):
  1. Greenhouse  — clean labeled inputs, works great
  2. Lever       — similar structure, works well
  3. Workday     — shadow DOM / custom components, partial support
  4. LinkedIn Easy Apply — requires logged-in session from linkedin_scraper

NEVER clicks Submit — always stops at the final review screen.
"""

import logging
import random
import time
from pathlib import Path
from typing import Optional

from playwright.sync_api import sync_playwright, Page, Locator, TimeoutError as PWTimeout

from .field_mapper import build_field_map, match_field, is_cover_letter_field, LABEL_SOURCES

log = logging.getLogger(__name__)

LINKEDIN_SESSION = Path(__file__).parent.parent / "profile" / "linkedin_session.json"

# Realistic typing speed: ~180 WPM → ~30 chars/sec → ~33ms per char
TYPING_DELAY_MS = 35


def _slow_type(locator: Locator, text: str):
    """Click, clear, then type with realistic delays."""
    try:
        locator.click()
        locator.fill("")           # clear existing value
        locator.type(text, delay=TYPING_DELAY_MS)
    except Exception as e:
        log.debug(f"slow_type error: {e}")


def _get_field_label(page: Page, element: Locator) -> str:
    """
    Try every label source to get a human-readable label for a field.
    Returns empty string if nothing found.
    """
    try:
        # aria-label
        aria = element.get_attribute("aria-label") or ""
        if aria:
            return aria

        # Associated <label> via for= / id
        field_id = element.get_attribute("id") or ""
        if field_id:
            label_el = page.query_selector(f"label[for='{field_id}']")
            if label_el:
                text = label_el.inner_text().strip()
                if text:
                    return text

        # Nearest parent label
        label_text = element.evaluate("""el => {
            let node = el;
            for (let i = 0; i < 5; i++) {
                node = node.parentElement;
                if (!node) break;
                const label = node.querySelector('label');
                if (label) return label.innerText.trim();
            }
            return '';
        }""")
        if label_text:
            return label_text

        # placeholder / name / id as fallback
        for attr in ("placeholder", "name", "id"):
            val = element.get_attribute(attr) or ""
            if val:
                return val
    except Exception:
        pass
    return ""


def _highlight(page: Page, element: Locator, color: str = "#fef08a"):
    """Add a colored border to an element so the user knows it needs attention."""
    try:
        element.evaluate(
            f"el => el.style.border = '3px solid {color}'"
        )
    except Exception:
        pass


def _scroll_to(page: Page, element: Locator):
    try:
        element.scroll_into_view_if_needed(timeout=2000)
        time.sleep(random.uniform(0.2, 0.5))
    except Exception:
        pass


# ── Platform detection ────────────────────────────────────────────────────────

def _detect_platform(url: str) -> str:
    url = url.lower()
    if "greenhouse.io" in url:
        return "greenhouse"
    if "lever.co" in url:
        return "lever"
    if "myworkdayjobs.com" in url or "workday.com" in url:
        return "workday"
    if "linkedin.com/jobs" in url:
        return "linkedin"
    return "generic"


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


def _resolve_linkedin_apply(page: Page, context) -> tuple[str, str]:
    """
    On a LinkedIn job listing page, find and click the Apply button.

    Returns (apply_url, apply_type) where apply_type is:
      'easy_apply' — LinkedIn Easy Apply modal (stays on LinkedIn)
      'external'   — new tab opened to company application site
      'none'       — no apply button found
    """
    apply_btn = None
    for sel in APPLY_BUTTON_SELECTORS:
        try:
            btn = page.query_selector(sel)
            if btn and btn.is_visible():
                apply_btn = btn
                break
        except Exception:
            continue

    if not apply_btn:
        log.warning("LinkedIn: no apply button found on page")
        return page.url, "none"

    href  = apply_btn.get_attribute("href") or ""
    label = (apply_btn.inner_text() or apply_btn.get_attribute("aria-label") or "").strip().lower()

    if "/job-apply/" in href:
        log.info("LinkedIn: Easy Apply detected (link)")
        return page.url, "easy_apply"

    if "linkedin.com/safety/go" in href and "apply" in label:
        # Decode the actual destination URL from the safety redirect
        from urllib.parse import urlparse, parse_qs, unquote
        parsed = urlparse(href)
        dest = parse_qs(parsed.query).get("url", [""])[0]
        resolved = unquote(dest) if dest else href
        log.info(f"LinkedIn: external apply detected → {resolved}")
        return resolved, "external"

    is_easy_apply = "easy apply" in label or "linkedin easy apply" in label
    if is_easy_apply:
        log.info("LinkedIn: Easy Apply detected (button)")
        return page.url, "easy_apply"

    # External apply — click and catch the new tab
    log.info("LinkedIn: external apply detected — clicking and catching new tab")
    try:
        with context.expect_page(timeout=10000) as new_page_info:
            apply_btn.click()
        new_page = new_page_info.value
        new_page.wait_for_load_state("domcontentloaded", timeout=15000)
        return new_page.url, "external"
    except Exception as e:
        # Some external links open in the same tab
        log.debug(f"New tab not caught ({e}), checking for same-tab navigation")
        try:
            apply_btn.click()
            page.wait_for_url(lambda url: "linkedin.com" not in url, timeout=8000)
            return page.url, "external"
        except Exception:
            log.warning("LinkedIn: could not resolve external apply URL")
            return page.url, "none"


# ── Filler logic ──────────────────────────────────────────────────────────────

def _fill_inputs(page: Page, field_map: dict, cover_letter: str) -> tuple[int, int]:
    """
    Find all input/textarea/select elements, match labels, fill what we can.
    Returns (filled_count, unknown_count).
    """
    filled   = 0
    unknown  = 0

    selectors = [
        "input[type='text']",
        "input[type='email']",
        "input[type='tel']",
        "input[type='url']",
        "input[type='number']",
        "textarea",
    ]

    for selector in selectors:
        elements = page.query_selector_all(selector)
        for el in elements:
            try:
                # Skip hidden or disabled fields
                if not el.is_visible() or el.is_disabled():
                    continue

                # Get label: _get_field_label needs a real element locator, not body
                field_id = el.get_attribute("id") or ""
                if field_id:
                    label = _get_field_label(page, page.locator(f"[id='{field_id}']"))
                else:
                    label = ""

                # Fallback label from element attributes
                if not label:
                    for attr in ("aria-label", "placeholder", "name", "id"):
                        label = el.get_attribute(attr) or ""
                        if label:
                            break

                # Cover letter field
                if selector == "textarea" and is_cover_letter_field(label):
                    if cover_letter:
                        log.info(f"  Filling cover letter textarea (label: '{label}')")
                        el.click()
                        el.fill(cover_letter)
                        el.evaluate("el => el.style.border = '3px solid #bbf7d0'")
                        filled += 1
                    continue

                # Normal field matching
                value = match_field(label, field_map)
                if value:
                    log.info(f"  Filling '{label}' → '{value[:40]}'")
                    el.click()
                    el.fill("")
                    el.type(value, delay=TYPING_DELAY_MS)
                    time.sleep(random.uniform(0.1, 0.3))
                    filled += 1
                else:
                    if label and label not in ("submit", "search", "upload"):
                        el.evaluate("el => el.style.border = '3px solid #fef08a'")
                        log.debug(f"  Unknown field: '{label}'")
                        unknown += 1

            except Exception as e:
                log.debug(f"Field fill error: {e}")

    return filled, unknown


def _fill_greenhouse(page: Page, field_map: dict, cover_letter: str) -> tuple[int, int]:
    """
    Greenhouse-specific filler. Greenhouse has clean label/input pairs.
    """
    filled  = 0
    unknown = 0

    try:
        page.wait_for_selector("#application_form, form#application", timeout=10000)
    except PWTimeout:
        log.warning("Greenhouse form not found — falling back to generic filler")
        return _fill_inputs(page, field_map, cover_letter)

    # Text inputs and textareas
    fields = page.query_selector_all("input[type='text'], input[type='email'], input[type='tel'], input[type='url'], textarea")

    for field in fields:
        try:
            if not field.is_visible():
                continue

            # Get label via for= association
            field_id   = field.get_attribute("id") or ""
            label_text = ""

            if field_id:
                label_el = page.query_selector(f"label[for='{field_id}']")
                if label_el:
                    label_text = label_el.inner_text().strip()

            if not label_text:
                for attr in ("aria-label", "placeholder", "name"):
                    label_text = field.get_attribute(attr) or ""
                    if label_text:
                        break

            tag = field.evaluate("el => el.tagName.toLowerCase()")

            if tag == "textarea" and is_cover_letter_field(label_text):
                if cover_letter:
                    field.click()
                    field.fill(cover_letter)
                    log.info(f"  Greenhouse: filled cover letter ({label_text})")
                    filled += 1
                continue

            value = match_field(label_text, field_map)
            if value:
                field.click()
                field.fill("")
                field.type(value, delay=TYPING_DELAY_MS)
                time.sleep(random.uniform(0.15, 0.4))
                log.info(f"  Greenhouse: '{label_text}' → '{value[:40]}'")
                filled += 1
            else:
                if label_text:
                    field.evaluate("el => el.style.border = '3px solid #fef08a'")
                    unknown += 1

        except Exception as e:
            log.debug(f"Greenhouse field error: {e}")

    return filled, unknown


# ── Main entry point ──────────────────────────────────────────────────────────

def _attach_files(page, resume_path: str, cover_letter_path: str = ""):
    """
    Find file upload inputs and attach resume / cover letter PDFs.
    Returns number of files attached.
    """
    attached = 0
    file_inputs = page.query_selector_all("input[type='file']")

    for inp in file_inputs:
        try:
            if not inp.is_visible():
                continue

            # Get a label hint for this upload
            field_id  = inp.get_attribute("id") or ""
            name_attr = inp.get_attribute("name") or ""
            label_el  = page.query_selector(f"label[for='{field_id}']") if field_id else None
            label_text = (label_el.inner_text() if label_el else name_attr or field_id).lower()

            # Decide what to attach
            is_cover = any(k in label_text for k in ["cover", "letter", "cl"])
            is_resume = any(k in label_text for k in ["resume", "cv", "curriculum"])

            if not is_cover and not is_resume:
                # Ambiguous — default to resume
                is_resume = True

            if is_resume and resume_path and Path(resume_path).exists():
                inp.set_input_files(resume_path)
                log.info(f"  Attached resume: {resume_path}")
                attached += 1
            elif is_cover and cover_letter_path and Path(cover_letter_path).exists():
                inp.set_input_files(cover_letter_path)
                log.info(f"  Attached cover letter: {cover_letter_path}")
                attached += 1

        except Exception as e:
            log.debug(f"File attach error: {e}")

    return attached


NEXT_BUTTON_SELECTORS = [
    # Workday
    "[data-automation-id='bottom-navigation-next-button']",
    "[data-automation-id='continueButton']",
    "[data-automation-id='saveAndContinueButton']",
    # Greenhouse
    "button[data-provides='next-step']",
    "button.btn-next",
    # Lever
    "button.template-btn-submit",
    # Generic — match text content
]

FINAL_PAGE_SIGNALS = [
    "submit application", "submit your application",
    "review your application", "review and submit",
    "complete your application", "finish application",
]

SUBMIT_BUTTON_SELECTORS = [
    "[data-automation-id='submitButton']",
    "button[type='submit']",
    "input[type='submit']",
]


def _detect_progress(page: Page) -> str:
    """Return a progress string like '2 of 4' if the page shows a step indicator."""
    try:
        for sel in [
            "[data-automation-id='stepIndicator']",
            ".progress-step--current",
            "[class*='step-indicator']",
            "[class*='progress']",
            "[aria-label*='step']",
        ]:
            el = page.query_selector(sel)
            if el:
                text = el.inner_text().strip()
                if text:
                    return text
        # Look for "Step X of Y" in page text
        import re
        body = page.inner_text("body")[:500]
        m = re.search(r"step\s*(\d+)\s*(?:of|/)\s*(\d+)", body, re.I)
        if m:
            return f"{m.group(1)} of {m.group(2)}"
    except Exception:
        pass
    return ""


def _find_next_button(page: Page):
    """Find the Next/Continue button. Returns the element or None."""
    # Try known selectors first
    for sel in NEXT_BUTTON_SELECTORS:
        try:
            el = page.query_selector(sel)
            if el and el.is_visible():
                return el
        except Exception:
            continue

    # Fall back to text-based search across all buttons
    try:
        buttons = page.query_selector_all("button, input[type='submit'], input[type='button']")
        for btn in buttons:
            try:
                text = (btn.inner_text() or btn.get_attribute("value") or "").strip().lower()
                if any(kw in text for kw in ("next", "continue", "save and continue", "proceed", "advance")):
                    if btn.is_visible() and not btn.is_disabled():
                        return btn
            except Exception:
                continue
    except Exception:
        pass
    return None


def _is_final_page(page: Page) -> bool:
    """Return True if the page looks like a final review/submit page."""
    try:
        body = page.inner_text("body").lower()
        if any(sig in body for sig in FINAL_PAGE_SIGNALS):
            return True
        for sel in SUBMIT_BUTTON_SELECTORS:
            el = page.query_selector(sel)
            if el and el.is_visible():
                text = (el.inner_text() or el.get_attribute("value") or "").strip().lower()
                if "submit" in text:
                    return True
    except Exception:
        pass
    return False


def _fill_page(page: Page, platform: str, field_map: dict, cover_letter: str) -> tuple[int, int]:
    """Fill the current page based on platform."""
    if platform == "greenhouse":
        return _fill_greenhouse(page, field_map, cover_letter)
    elif platform == "workday":
        from .workday_filler import fill_workday
        return fill_workday(page, field_map, cover_letter)
    else:
        return _fill_inputs(page, field_map, cover_letter)


def run_workflow(
    page: Page,
    platform: str,
    field_map: dict,
    cover_letter: str,
    resume_path: str,
    cover_letter_path: str,
) -> dict:
    """
    Multi-step application workflow. Fills each page, attaches files,
    pauses when manual input is needed, and stops at the final review screen.

    Returns a summary dict: { steps, total_filled, total_unknown }
    """
    from rich.console import Console
    from rich.panel import Panel
    console = Console()

    MAX_STEPS = 12
    step = 1
    total_filled  = 0
    total_unknown = 0

    while step <= MAX_STEPS:
        progress = _detect_progress(page)
        step_label = f"Step {step}" + (f" ({progress})" if progress else "")
        console.print(f"\n[cyan]── {step_label} ──[/cyan]")

        # Fill current page
        filled, unknown = _fill_page(page, platform, field_map, cover_letter)

        # Attach files on every page (handles multi-page upload prompts)
        attached = _attach_files(page, resume_path, cover_letter_path)

        total_filled  += filled
        total_unknown += unknown

        status_parts = [f"[green]✓ {filled} filled[/green]"]
        if attached:
            status_parts.append(f"[green]✓ {attached} attached[/green]")
        if unknown:
            status_parts.append(f"[yellow]! {unknown} need your input[/yellow]")
        console.print("  " + "   ".join(status_parts))

        # Pause for manual fields before advancing
        if unknown > 0:
            console.print(f"\n  [yellow]{unknown} field(s) highlighted in yellow — fill them in.[/yellow]")
            input("  Press Enter when ready to continue... ")

        # Check for final page
        if _is_final_page(page):
            console.print(Panel(
                "[bold]Final review page reached.[/bold]\n\n"
                "• Double-check all filled fields\n"
                "• Fill any remaining [yellow bold]yellow[/yellow bold] fields\n"
                "• Click [bold]Submit[/bold] when ready\n\n"
                "[dim]Press Enter here after you've submitted (or to close the browser).[/dim]",
                title=f"[green]Workflow Complete — {step} step(s)[/green]",
                border_style="green",
                padding=(1, 2),
            ))
            input()
            break

        # Find and click Next
        next_btn = _find_next_button(page)
        if not next_btn:
            console.print(Panel(
                "[bold]No Next button found.[/bold]\n\n"
                "Navigate to the next step manually, then press Enter to continue filling.",
                title="[yellow]Manual Navigation Needed[/yellow]",
                border_style="yellow",
                padding=(1, 2),
            ))
            input("  Press Enter when you're on the next page... ")
        else:
            try:
                next_btn.click()
                page.wait_for_load_state("domcontentloaded", timeout=15000)
                time.sleep(2)
            except Exception as e:
                log.warning(f"Next button click failed: {e}")
                input("  Click failed — navigate manually, then press Enter... ")

        step += 1

    else:
        console.print("[yellow]! Reached max steps — handing off to you.[/yellow]")
        input("  Press Enter to close the browser... ")

    return {"steps": step, "total_filled": total_filled, "total_unknown": total_unknown}


def fill_application(
    url: str,
    profile: dict,
    cover_letter: str = "",
    resume_path: str = "",
    cover_letter_path: str = "",
    dry_run: bool = False,
) -> dict:
    """
    Open the application URL, auto-fill all recognized fields, highlight
    unknowns, then pause for the user to review and submit manually.

    Returns a summary dict: { filled, unknown, platform, url }
    """
    platform = _detect_platform(url)
    log.info(f"Form filler: {platform} — {url}")

    from rich.console import Console
    from rich.panel import Panel
    console = Console()

    console.print(f"\n[cyan]Platform detected:[/cyan] [bold]{platform}[/bold]")

    if dry_run:
        console.print("[yellow]── dry-run: browser will open but nothing will be filled ──[/yellow]")

    field_map = build_field_map(profile)

    with sync_playwright() as pw:
        # Use LinkedIn session if available and it's a LinkedIn URL
        context_kwargs = dict(
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        if platform == "linkedin" and LINKEDIN_SESSION.exists():
            context_kwargs["storage_state"] = str(LINKEDIN_SESSION)

        browser = pw.chromium.launch(headless=False, slow_mo=50)
        context = browser.new_context(**context_kwargs)
        page    = context.new_page()

        console.print(f"[dim]Opening:[/dim] {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        time.sleep(2)  # let JS settle

        # LinkedIn: resolve to actual application page before filling
        if platform == "linkedin" and not dry_run:
            console.print("[cyan]Resolving LinkedIn apply URL...[/cyan]")
            apply_url, apply_type = _resolve_linkedin_apply(page, context)

            if apply_type == "none":
                console.print("[yellow]![/yellow] No apply button found — the listing may be closed.")
                input("  Press Enter to close the browser... ")
                browser.close()
                return {"steps": 0, "total_filled": 0, "total_unknown": 0, "platform": platform, "url": url}
            elif apply_type == "easy_apply":
                console.print("[cyan]Easy Apply detected — filling LinkedIn modal.[/cyan]")
            elif apply_type == "external":
                console.print(f"[cyan]External application:[/cyan] [dim]{apply_url}[/dim]")
                platform = _detect_platform(apply_url)
                console.print(f"[cyan]Platform:[/cyan] [bold]{platform}[/bold]")
                page.goto(apply_url, wait_until="domcontentloaded", timeout=30000)
                time.sleep(2)

        if dry_run:
            console.print("[yellow]── dry-run: browser open, nothing filled ──[/yellow]")
            input("  Press Enter to close... ")
            browser.close()
            return {"steps": 0, "total_filled": 0, "total_unknown": 0, "platform": platform, "url": url}

        result = run_workflow(page, platform, field_map, cover_letter, resume_path, cover_letter_path)
        browser.close()

    return {**result, "platform": platform, "url": url}
