#!/usr/bin/env python3
"""
digest.py
Builds and sends the daily job digest.
Also contains the background scheduler (daemon mode).
"""

import logging
import os
import signal
import sqlite3
import sys
import time
from datetime import date, datetime
from pathlib import Path

import schedule

from .email_sender import send_digest

log = logging.getLogger(__name__)

DB_PATH  = Path(__file__).parent.parent / "tracker" / "applications.db"
PID_FILE = Path(__file__).parent.parent / "logs" / "daemon.pid"

SCORE_ICONS = {
    range(80, 101): "🟢",
    range(60, 80):  "🔵",
    range(40, 60):  "🟡",
    range(0,  40):  "⚪",
}


def _icon(score: int) -> str:
    for r, icon in SCORE_ICONS.items():
        if score in r:
            return icon
    return "⚪"


# ── Data fetch ────────────────────────────────────────────────────────────────

def fetch_todays_jobs() -> list[dict]:
    """Pull today's new listings from seen_jobs, sorted by score."""
    if not DB_PATH.exists():
        return []
    today = date.today().isoformat()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """SELECT title, company, source, match_score, url
           FROM seen_jobs
           WHERE date_found = ? AND status = 'new'
           ORDER BY match_score DESC""",
        (today,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Formatting ────────────────────────────────────────────────────────────────

def build_text_digest(jobs: list[dict]) -> str:
    today_str = datetime.now().strftime("%B %-d, %Y")
    lines = [
        f"── Morning Job Digest ── {today_str} ──\n",
        f"{len(jobs)} new match{'es' if len(jobs) != 1 else ''} found today.\n",
    ]

    if not jobs:
        lines.append("No new listings today. Check back tomorrow.\n")
    else:
        for job in jobs:
            icon = _icon(job["match_score"])
            lines.append(
                f"{icon} {job['match_score']:>3}  {job['title']} — {job['company']}"
                f"  [{job['source']}]"
            )
            lines.append(f"       {job['url']}\n")

    lines.append("\nRun:  python job_agent.py scrape --review")
    return "\n".join(lines)


def build_html_digest(jobs: list[dict]) -> str:
    today_str = datetime.now().strftime("%B %-d, %Y")
    score_color = lambda s: ("#22c55e" if s >= 80 else "#3b82f6" if s >= 60 else "#eab308" if s >= 40 else "#9ca3af")

    rows = ""
    for job in jobs:
        color = score_color(job["match_score"])
        rows += f"""
        <tr>
          <td style="padding:8px 12px;font-size:22px;">{_icon(job["match_score"])}</td>
          <td style="padding:8px 4px;font-weight:bold;color:{color};font-size:15px;">{job["match_score"]}</td>
          <td style="padding:8px 12px;">
            <a href="{job['url']}" style="color:#1d4ed8;text-decoration:none;font-weight:600;">{job['title']}</a><br>
            <span style="color:#6b7280;font-size:13px;">{job['company']} &nbsp;·&nbsp; {job['source']}</span>
          </td>
        </tr>"""

    empty = "<p style='color:#6b7280;'>No new listings today. Check back tomorrow.</p>" if not jobs else ""

    return f"""
    <html><body style="font-family:system-ui,sans-serif;max-width:600px;margin:0 auto;padding:24px;color:#111;">
      <h2 style="margin-bottom:4px;">Morning Job Digest</h2>
      <p style="color:#6b7280;margin-top:0;">{today_str} &nbsp;·&nbsp; {len(jobs)} new match{'es' if len(jobs) != 1 else ''}</p>
      {empty}
      {"<table style='width:100%;border-collapse:collapse;'>" + rows + "</table>" if jobs else ""}
      <hr style="margin:24px 0;border:none;border-top:1px solid #e5e7eb;">
      <p style="color:#9ca3af;font-size:12px;">
        Run <code>python job_agent.py scrape --review</code> to go through today's matches.
      </p>
    </body></html>"""


# ── Run ───────────────────────────────────────────────────────────────────────

def run_digest(send_email: bool = True, preview: bool = False) -> str:
    """
    Build the digest. Optionally send it. Returns the plain-text version.
    """
    jobs = fetch_todays_jobs()
    text = build_text_digest(jobs)
    html = build_html_digest(jobs)

    if preview:
        return text

    if send_email:
        today_str = datetime.now().strftime("%b %-d")
        subject = f"Job Digest — {today_str} — {len(jobs)} new match{'es' if len(jobs) != 1 else ''}"
        ok = send_digest(subject, text, html)
        if ok:
            print(f"Digest sent ({len(jobs)} listings).")
        else:
            print("[!] Email failed — check logs/agent.log. Printing digest instead:\n")
            print(text)
    else:
        print(text)

    return text


def run_morning_job():
    """Called by the scheduler every morning."""
    log.info("Scheduler: running morning scrape + digest")
    print(f"\n[{datetime.now().strftime('%H:%M')}] Running morning scrape...")

    # Run all scrapers
    sys.path.insert(0, str(Path(__file__).parent.parent))
    import json
    profile_path = Path(__file__).parent.parent / "profile" / "profile.json"
    with open(profile_path) as f:
        profile = json.load(f)

    from scraper.scraper_utils import init_seen_jobs
    from scraper.greenhouse_scraper import scrape_greenhouse
    from scraper.indeed_scraper import scrape_indeed

    init_seen_jobs()
    scrape_greenhouse(profile)
    scrape_indeed(profile)

    run_digest(send_email=True)


# ── Daemon ────────────────────────────────────────────────────────────────────

def start_daemon(run_time: str = "08:00"):
    """Start the background scheduler. Writes PID to logs/daemon.pid."""
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)

    if PID_FILE.exists():
        pid = PID_FILE.read_text().strip()
        print(f"[!] Daemon appears to already be running (PID {pid}).")
        print(f"    If it's not, delete {PID_FILE} and try again.")
        return

    # Fork to background
    pid = os.fork()
    if pid > 0:
        # Parent — write PID and exit
        PID_FILE.write_text(str(pid))
        print(f"Daemon started (PID {pid}). Digest will run daily at {run_time}.")
        print(f"Stop with: python job_agent.py daemon --stop")
        return

    # Child — run the scheduler
    schedule.every().day.at(run_time).do(run_morning_job)
    log.info(f"Daemon running — digest scheduled at {run_time} daily")

    while True:
        schedule.run_pending()
        time.sleep(30)


def stop_daemon():
    if not PID_FILE.exists():
        print("No daemon is running.")
        return
    pid = int(PID_FILE.read_text().strip())
    try:
        os.kill(pid, signal.SIGTERM)
        PID_FILE.unlink()
        print(f"Daemon (PID {pid}) stopped.")
    except ProcessLookupError:
        PID_FILE.unlink()
        print("Daemon was not running (stale PID file removed).")
    except Exception as e:
        print(f"[ERROR] Could not stop daemon: {e}")
