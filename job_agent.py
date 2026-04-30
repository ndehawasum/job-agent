#!/usr/bin/env python3
"""
job_agent.py  —  Main CLI entry point

Commands:
  generate   Generate a cover letter from a job description
  log        Log an application to the tracker
  pipeline   View your full application pipeline
  update     Update the status of an application
  scrape     Discover new job listings (Indeed, Greenhouse, LinkedIn)
  digest     Preview or send today's job digest
  daemon     Start/stop the background scheduler
"""

import argparse
import json
import logging
import sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

sys.path.insert(0, str(Path(__file__).parent))

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

from generator.cover_letter_generator import generate_cover_letter
from tracker.tracker import init_db, add_application, list_applications, update_status
from scraper.scraper_utils import init_seen_jobs, update_seen_status

console = Console()

PROFILE_PATH = Path(__file__).parent / "profile" / "profile.json"

logging.basicConfig(
    filename=str(Path(__file__).parent / "logs" / "agent.log"),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

SCORE_STYLE = {
    range(80, 101): ("green",  "🟢"),
    range(60, 80):  ("blue",   "🔵"),
    range(40, 60):  ("yellow", "🟡"),
    range(0,  40):  ("dim",    "⚪"),
}

LEGITIMACY_STYLE = {
    "high":       ("green",  ""),          # no badge — absence of warning is the signal
    "medium":     ("blue",   "⚠ medium"),
    "low":        ("yellow", "⚠ low quality"),
    "suspicious": ("red",    "✗ suspicious"),
    "unknown":    ("dim",    ""),
}


def _score_style(score: int):
    for r, (style, icon) in SCORE_STYLE.items():
        if score in r:
            return style, icon
    return "dim", "⚪"


def load_profile() -> dict:
    with open(PROFILE_PATH) as f:
        return json.load(f)


def print_banner():
    console.print(Panel(
        "[bold cyan]Job Application Agent[/bold cyan]\n[dim]Powered by Claude API[/dim]",
        border_style="cyan",
        padding=(0, 4),
    ))
    console.print()


# ── Commands ──────────────────────────────────────────────────────────────────

def cmd_generate(args):
    if args.paste:
        console.print("Paste the job description. Press Enter then [bold]Ctrl+D[/bold] when done:\n")
        job_description = sys.stdin.read().strip()
    elif args.job:
        job_path = Path(args.job)
        if not job_path.exists():
            console.print(f"[red]Error:[/red] File not found: {args.job}")
            sys.exit(1)
        job_description = job_path.read_text().strip()
    else:
        console.print("[red]Error:[/red] Provide --job <file> or --paste")
        sys.exit(1)

    letter = generate_cover_letter(job_description, save=args.save)
    console.print()
    console.print(Panel(letter, title="Cover Letter", border_style="cyan", padding=(1, 2)))

    log_it = input("\nLog this application to your tracker? (y/n): ").strip().lower()
    if log_it == "y":
        company = input("Company name: ").strip()
        role    = input("Role title: ").strip()
        url     = input("Job URL (optional): ").strip() or None
        notes   = input("Notes (optional): ").strip() or None
        add_application(company, role, url, notes)


def cmd_log(args):
    add_application(args.company, args.role, args.url, args.notes)


def cmd_pipeline(args):
    list_applications(args.status)


def cmd_update(args):
    update_status(args.id, args.status)


def cmd_scrape(args):
    profile = load_profile()
    init_seen_jobs()

    listings = []
    source   = args.source or "all"
    dry_run  = args.dry_run

    if dry_run:
        console.print("[yellow]── dry-run mode: results will not be saved ──[/yellow]\n")

    if source in ("all", "indeed"):
        with console.status("[cyan]Scraping Indeed...[/cyan]"):
            from scraper.indeed_scraper import scrape_indeed
            results = scrape_indeed(profile) if not dry_run else []
        console.print(f"  [green]Indeed[/green]     {len(results)} new listings")
        listings.extend(results)

    if source in ("all", "greenhouse"):
        with console.status("[cyan]Scraping Greenhouse...[/cyan]"):
            from scraper.greenhouse_scraper import scrape_greenhouse
            results = scrape_greenhouse(profile) if not dry_run else []
        console.print(f"  [green]Greenhouse[/green] {len(results)} new listings")
        listings.extend(results)

    if source in ("all", "linkedin"):
        with console.status("[cyan]Scraping LinkedIn...[/cyan]"):
            from scraper.linkedin_scraper import scrape_linkedin
            results = scrape_linkedin(profile) if not dry_run else []
        console.print(f"  [green]LinkedIn[/green]   {len(results)} new listings")
        listings.extend(results)

    listings.sort(key=lambda j: j.match_score, reverse=True)

    if not listings:
        console.print("\n[dim]No new listings found.[/dim]")
        return

    # AI scoring pass
    if args.ai_score and not dry_run:
        from scraper.ai_scorer import ai_score_batch
        scoreable = [j for j in listings if j.description]
        console.print(f"\n[cyan]AI scoring {len(scoreable)} listings with descriptions...[/cyan]")

        def _progress(i, total, listing):
            style, icon = _score_style(listing.match_score)
            console.print(
                f"  [{i:>3}/{total}] [{style}]{icon} {listing.match_score:>3}[/{style}]"
                f"  {listing.title[:45]}  [dim]{listing.company}[/dim]"
            )

        listings = ai_score_batch(listings, profile, progress_callback=_progress)
        console.print(f"[green]✓[/green] AI scoring complete.\n")

    console.print()

    if not args.review:
        table = Table(box=box.SIMPLE_HEAVY, show_header=True, header_style="bold")
        table.add_column("#",       width=3,  justify="right", style="dim")
        table.add_column("Score",   width=6,  justify="center")
        table.add_column("Title",   min_width=28)
        table.add_column("Company", min_width=18)
        table.add_column("Location")
        table.add_column("Source",  width=10, style="dim")

        for i, job in enumerate(listings[:25], 1):
            style, icon = _score_style(job.match_score)
            table.add_row(
                str(i),
                f"[{style}]{icon} {job.match_score}[/{style}]",
                job.title,
                job.company,
                job.location,
                job.source,
            )

        console.print(table)
        console.print(f"\n[dim]Showing top {min(25, len(listings))} of {len(listings)}. "
                      f"Run with [bold]--review[/bold] to go through each one.[/dim]\n")
        return

    # Interactive review
    _run_review(listings)


def _run_review(listings: list):
    """
    Shared interactive review loop used by both `scrape --review` and `review`.
    Jobs only leave the queue when the user explicitly acts on them (G/L/S).
    Pressing Q pauses — jobs remain 'new' and will show up next time.
    """
    if not listings:
        console.print("\n[dim]No unreviewed listings. Run[/dim] [bold]scrape[/bold] [dim]to find new jobs.[/dim]")
        return

    console.print(f"\n[bold]{len(listings)} listing{'s' if len(listings) != 1 else ''} in your queue[/bold]\n")

    for i, job in enumerate(listings, 1):
        style, icon = _score_style(job.match_score)
        leg_style, leg_badge = LEGITIMACY_STYLE.get(job.legitimacy, ("dim", ""))

        body = (
            f"[bold]{job.title}[/bold]\n"
            f"[cyan]{job.company}[/cyan]  ·  {job.location}"
            + (f"\n[green]{job.salary}[/green]" if job.salary else "")
            + f"\n[dim]{job.url}[/dim]"
            + (f"\n[dim]Found: {job.date_found}[/dim]" if job.date_found else "")
        )

        # Legitimacy warning (only show for non-high tiers)
        if leg_badge:
            body += f"\n[{leg_style}]{leg_badge}[/{leg_style}]"
            if job.legitimacy_flags:
                body += f"  [dim]({', '.join(job.legitimacy_flags)})[/dim]"

        # AI reason
        if job.ai_reason:
            body += f"\n\n[italic]{job.ai_reason}[/italic]"

        # Matched skills
        if job.ai_matching:
            body += f"\n[dim]Matched: {', '.join(job.ai_matching[:3])}[/dim]"

        # Proof points — specific evidence from Ndeh's background
        if job.ai_proof_points:
            body += "\n\n[green]Evidence:[/green]"
            for pt in job.ai_proof_points:
                body += f"\n  [dim]· {pt}[/dim]"

        # Gaps — JD requirements + bridge strategies
        if job.ai_gaps:
            body += "\n[yellow]Gaps:[/yellow]"
            for g in job.ai_gaps:
                body += f"\n  [dim]· {g}[/dim]"

        # Red flags — disqualifying concerns
        if job.ai_red_flags:
            body += "\n[red]Red flags:[/red]"
            for rf in job.ai_red_flags:
                body += f"\n  · {rf}"

        # Fallback: show description snippet if no AI data
        if not job.ai_reason and not job.ai_matching and job.description:
            body += f"\n\n{job.description[:280]}..."

        console.print()
        console.print(Panel(
            body,
            title=f"[{style}]{icon} {job.match_score}/100[/{style}]  [{i}/{len(listings)}]  {job.source}",
            border_style=style,
            padding=(1, 2),
        ))
        console.print("  [G] Generate cover letter + fill form   [L] Log only   [S] Skip   [Q] Pause   [X] Exit agent")

        try:
            choice = input("  Choice: ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            choice = "q"

        if choice == "x":
            console.print("\n[dim]Exiting agent. Your queue is saved — run[/dim] [bold]review[/bold] [dim]to continue anytime.[/dim]")
            raise SystemExit(0)
        elif choice == "q":
            remaining = len(listings) - i
            console.print(f"\n[dim]Queue paused. {remaining} listing{'s' if remaining != 1 else ''} remaining — run[/dim] [bold]review[/bold] [dim]to continue.[/dim]")
            break
        elif choice == "s":
            update_seen_status(job.url_hash, "skipped")
            console.print("  [dim]Skipped — removed from queue.[/dim]")
        elif choice == "l":
            add_application(job.company, job.title, job.url)
            update_seen_status(job.url_hash, "applied")
            console.print("  [green]✓[/green] Logged to pipeline.")
        elif choice == "g":
            if not job.description:
                console.print("  [yellow]![/yellow] No description available — paste it? (y/n): ", end="")
                if input().strip().lower() == "y":
                    console.print("  Paste description, then Ctrl+D:")
                    job.description = sys.stdin.read().strip()
            if job.description:
                letter = generate_cover_letter(job.description, save=True)
                console.print()
                console.print(Panel(letter, title="Cover Letter", border_style="cyan", padding=(1, 2)))

                # Offer to immediately open the form filler
                fill_now = input("\n  Open application form now? (y/n): ").strip().lower()
                if fill_now == "y":
                    from filler.form_filler import fill_application
                    profile = load_profile()
                    cl_files = sorted(
                        (Path(__file__).parent / "output" / "cover_letters").glob("*.txt"),
                        key=lambda p: p.stat().st_mtime, reverse=True
                    )
                    cl_text = cl_files[0].read_text() if cl_files else letter
                    resume  = _latest_resume(job.title)
                    if not resume:
                        console.print("  [yellow]![/yellow] No resume PDF found — run [bold]resume[/bold] command first to generate one")
                    fill_application(
                        url=job.url,
                        profile=profile,
                        cover_letter=cl_text,
                        resume_path=resume,
                    )

            add_application(job.company, job.title, job.url)
            update_seen_status(job.url_hash, "applied")
            console.print("  [green]✓[/green] Logged to pipeline.")
        else:
            console.print("  [dim]Skipped (unrecognized input) — stays in queue.[/dim]")


def cmd_review(args):
    """Review the backlog of unreviewed listings from all past scrapes."""
    from scraper.scraper_utils import fetch_unreviewed
    from scraper.description_enricher import enrich_batch, needs_enrichment
    init_seen_jobs()
    listings = fetch_unreviewed()

    # Enrich any missing descriptions before showing the queue
    missing = [j for j in listings if needs_enrichment(j)]
    if missing:
        with console.status(f"[cyan]Fetching descriptions for {len(missing)} listings...[/cyan]"):
            enriched, failed = enrich_batch(missing)
        if enriched:
            console.print(f"[green]✓[/green] Fetched {enriched} description{'s' if enriched != 1 else ''}")
        if failed:
            console.print(f"[yellow]![/yellow] {failed} still have no description — you can paste manually")

    _run_review(listings)


def cmd_resume(args):
    """Generate tailored PDF resumes from profile.json."""
    from generator.resume_generator import generate_resume, generate_all_resumes, ROLE_TYPES

    profile = load_profile()

    if args.role:
        role = args.role
        if role not in ROLE_TYPES:
            console.print(f"[red]Error:[/red] Unknown role type. Choose from: {', '.join(ROLE_TYPES)}")
            return
        with console.status(f"[cyan]Generating {role} resume...[/cyan]"):
            path = generate_resume(role, profile)
        console.print(f"[green]✓[/green] Saved: [dim]{path}[/dim]")
    else:
        console.print("[cyan]Generating all 4 resume types...[/cyan]")
        with console.status("[cyan]Building PDFs...[/cyan]"):
            paths = generate_all_resumes(profile)
        for path in paths:
            console.print(f"  [green]✓[/green] {path.name}")
        console.print(f"\n[bold]All resumes saved to:[/bold] [dim]output/resumes/[/dim]")


def _latest_resume(role_hint: str = "") -> str:
    """Return path to the most appropriate resume PDF."""
    resume_dir = Path(__file__).parent / "output" / "resumes"
    if not resume_dir.exists():
        return ""

    # Try to match role hint
    if role_hint:
        hint = role_hint.lower().replace(" ", "_")
        for role in ["data_analyst", "finance_analyst", "operations_analyst", "supply_chain_analyst"]:
            if hint in role:
                candidate = resume_dir / f"resume_{role.replace('_', '-')}.pdf"
                if candidate.exists():
                    return str(candidate)

    # Fall back to most recently modified
    pdfs = sorted(resume_dir.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    return str(pdfs[0]) if pdfs else ""


def cmd_fill(args):
    from filler.form_filler import fill_application

    profile = load_profile()

    cover_letter = ""
    if args.cover_letter:
        cl_path = Path(args.cover_letter)
        if not cl_path.exists():
            console.print(f"[red]Error:[/red] Cover letter file not found: {args.cover_letter}")
            return
        cover_letter = cl_path.read_text().strip()
    elif args.generate:
        if not args.job_description:
            console.print("[red]Error:[/red] --generate requires --job-description <file or text>")
            return
        jd_path = Path(args.job_description)
        jd = jd_path.read_text().strip() if jd_path.exists() else args.job_description
        console.print("[cyan]Generating cover letter first...[/cyan]")
        cover_letter = generate_cover_letter(jd, save=True)
        console.print(Panel(cover_letter, title="Generated Cover Letter", border_style="cyan", padding=(1, 2)))
        proceed = input("\nUse this cover letter? (y/n): ").strip().lower()
        if proceed != "y":
            console.print("[dim]Aborted.[/dim]")
            return

    resume = args.resume or _latest_resume()
    if not resume:
        console.print("[yellow]![/yellow] No resume PDF found — run [bold]python3 job_agent.py resume[/bold] first")

    result = fill_application(
        url=args.url,
        profile=profile,
        cover_letter=cover_letter,
        resume_path=resume,
        cover_letter_path="",
        dry_run=args.dry_run,
    )

    if not args.dry_run:
        log_it = input("\nLog this as applied in your tracker? (y/n): ").strip().lower()
        if log_it == "y":
            role  = input("Role title: ").strip()
            company = input("Company name: ").strip()
            add_application(company, role, args.url)


def cmd_digest(args):
    from digest.digest import run_digest
    if args.dry_run or args.preview:
        text = run_digest(send_email=False, preview=True)
        console.print(text)
    else:
        run_digest(send_email=True)


def cmd_daemon(args):
    from digest.digest import start_daemon, stop_daemon
    if args.stop:
        stop_daemon()
    else:
        start_daemon(run_time=args.time)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print_banner()
    init_db()

    parser = argparse.ArgumentParser(
        prog="job_agent",
        description="Your personal job application assistant."
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    # generate
    gen = subparsers.add_parser("generate", help="Generate a tailored cover letter")
    gen.add_argument("--job",   help="Path to job description .txt file")
    gen.add_argument("--paste", action="store_true", help="Paste job description directly")
    gen.add_argument("--save",  action="store_true", help="Auto-save the cover letter")

    # log
    lg = subparsers.add_parser("log", help="Log a job application manually")
    lg.add_argument("--company", required=True)
    lg.add_argument("--role",    required=True)
    lg.add_argument("--url")
    lg.add_argument("--notes")

    # pipeline
    pip = subparsers.add_parser("pipeline", help="View your application pipeline")
    pip.add_argument("--status", help="Filter by status")

    # update
    upd = subparsers.add_parser("update", help="Update an application status")
    upd.add_argument("--id",     type=int, required=True)
    upd.add_argument("--status", required=True,
                     choices=["applied", "interviewing", "offer", "rejected", "skipped"])

    # scrape
    scr = subparsers.add_parser("scrape", help="Discover new job listings")
    scr.add_argument("--source",   choices=["indeed", "greenhouse", "linkedin"], help="Single source (default: all)")
    scr.add_argument("--review",   action="store_true", help="Interactively review each match")
    scr.add_argument("--ai-score", action="store_true", help="Use Claude to score jobs by skills match, not just title keywords")
    scr.add_argument("--dry-run",  action="store_true", help="Show what would be scraped without saving")

    # resume
    res = subparsers.add_parser("resume", help="Generate tailored PDF resumes")
    res.add_argument("--role", choices=["data_analyst", "finance_analyst", "operations_analyst", "supply_chain_analyst"],
                     help="Generate one specific resume type (default: all 4)")

    # review
    subparsers.add_parser("review", help="Review your backlog of unreviewed listings")

    # fill
    fil = subparsers.add_parser("fill", help="Auto-fill a job application form")
    fil.add_argument("--url",             required=True, help="Application URL")
    fil.add_argument("--cover-letter",    help="Path to a saved cover letter .txt file")
    fil.add_argument("--generate",        action="store_true", help="Generate a cover letter before filling")
    fil.add_argument("--job-description", help="Job description text or file path (used with --generate)")
    fil.add_argument("--resume",          help="Path to resume PDF (default: latest generated)")
    fil.add_argument("--dry-run",         action="store_true", help="Open browser without filling anything")

    # digest
    dig = subparsers.add_parser("digest", help="Preview or send today's job digest")
    dig.add_argument("--preview", action="store_true", help="Print to terminal, don't send email")
    dig.add_argument("--dry-run", action="store_true", help="Same as --preview")

    # daemon
    dmn = subparsers.add_parser("daemon", help="Manage the background scheduler")
    dmn.add_argument("--stop",  action="store_true", help="Stop a running daemon")
    dmn.add_argument("--time",  default="08:00", help="Daily run time (default: 08:00)")

    args = parser.parse_args()

    if args.command == "generate":
        cmd_generate(args)
    elif args.command == "log":
        cmd_log(args)
    elif args.command == "pipeline":
        cmd_pipeline(args)
    elif args.command == "update":
        cmd_update(args)
    elif args.command == "scrape":
        cmd_scrape(args)
    elif args.command == "resume":
        cmd_resume(args)
    elif args.command == "review":
        cmd_review(args)
    elif args.command == "fill":
        cmd_fill(args)
    elif args.command == "digest":
        cmd_digest(args)
    elif args.command == "daemon":
        cmd_daemon(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n\n[dim]Interrupted. Your queue and pipeline are saved.[/dim]")
        raise SystemExit(0)
