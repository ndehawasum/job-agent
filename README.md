# Job Application Agent

A personal, AI-powered job search command-line tool built on top of the [Claude API](https://www.anthropic.com). It scrapes job listings from LinkedIn, Indeed, and Greenhouse, scores them for fit, generates tailored cover letters and resumes, auto-fills application forms, and tracks everything in a local database — all from one CLI.

> **Human-in-the-loop always.** The agent drafts, scores, and fills — you review and decide. Nothing is submitted without your approval.

---

## What It Does

| Feature | Description |
|---|---|
| **Job Scraping** | Pulls listings from LinkedIn (Playwright + session), Indeed (HTTP), and Greenhouse (public JSON API) |
| **Legitimacy Filter** | Flags ghost jobs, aggregator spam (RemoteHunter, FetchJobs, "Jobs via Dice", etc.), and listings with no description |
| **Heuristic Scoring** | Scores every listing 0–100 based on title keywords, location, target companies, and seniority |
| **AI Scoring** | Claude Haiku reads the full job description and returns a structured mini-report: score, matched skills, proof points from your background, gaps with bridge strategies, and red flags |
| **Cover Letter Generation** | Claude Opus writes a tailored, 4-paragraph cover letter using your full profile — role-specific, under 400 words, no templates |
| **Resume Generation** | Generates 4 tailored PDF resumes (data analyst, finance analyst, operations analyst, supply chain analyst) from your profile using ReportLab |
| **Form Auto-Filler** | Playwright browser automation fills Greenhouse, Lever, Workday, and generic application forms — highlights unknown fields in yellow for manual review |
| **Application Tracker** | SQLite pipeline tracks every application with status (applied → interviewing → offer/rejected) |
| **Daily Email Digest** | Sends a morning HTML email summarizing new job matches, with a background daemon scheduler |
| **Interactive Review Queue** | Step through scraped listings one-by-one, generate cover letters, log applications, or skip — all from a single interactive loop |

---

## How It Works

```
┌─────────────────────────────────────────────────────────────┐
│                      job_agent.py  (CLI)                    │
└───────┬─────────────┬──────────────┬────────────────────────┘
        │             │              │
   scraper/      generator/      tracker/
  LinkedIn       Cover Letter    SQLite DB
  Indeed         Resume PDF      Pipeline
  Greenhouse
        │
   legitimacy.py        ai_scorer.py
  (heuristic flags)   (Claude Haiku)
        │                   │
        └─────── seen_jobs table (SQLite) ──────┘
                       │
                 review queue
                  (interactive)
                       │
              filler/form_filler.py
               (Playwright browser)
                       │
                digest/digest.py
               (email + scheduler)
```

**Typical daily workflow:**
1. `python3 job_agent.py scrape` — find new listings across all sources
2. `python3 job_agent.py review` — go through the queue, generate cover letters, log applications
3. `python3 job_agent.py pipeline` — check application statuses

---

## Project Structure

```
job_agent/
│
├── job_agent.py                  # Main CLI entry point — all commands start here
│
├── profile/
│   └── profile.json              # Your resume data (education, experience, skills, etc.)
│
├── generator/
│   ├── cover_letter_generator.py # Claude Opus cover letter engine
│   └── resume_generator.py       # ReportLab PDF resume builder (4 role types)
│
├── scraper/
│   ├── scraper_utils.py          # JobListing dataclass, SQLite helpers, heuristic scorer
│   ├── legitimacy.py             # Ghost job / aggregator detection (4 tiers)
│   ├── ai_scorer.py              # Claude Haiku structured job evaluation
│   ├── linkedin_scraper.py       # Playwright scraper with persistent session
│   ├── indeed_scraper.py         # httpx + BeautifulSoup scraper
│   ├── greenhouse_scraper.py     # Public Greenhouse JSON API scraper
│   └── description_enricher.py   # Fetches missing job descriptions on demand
│
├── tracker/
│   ├── tracker.py                # Application pipeline (add, list, update status)
│   └── applications.db           # Auto-created SQLite database
│
├── filler/
│   ├── form_filler.py            # Playwright multi-step form filler
│   ├── field_mapper.py           # Maps form labels → profile data
│   └── workday_filler.py         # Workday-specific automation (data-automation-id)
│
├── digest/
│   ├── digest.py                 # Builds and sends daily HTML email digest
│   └── email_sender.py           # Gmail SMTP sender
│
├── tests/
│   ├── test_tracker.py
│   ├── test_scraper_utils.py
│   ├── test_field_mapper.py
│   ├── test_legitimacy.py
│   └── test_linkedin_apply_detection.py
│
├── output/
│   ├── cover_letters/            # Saved cover letters (auto-created)
│   └── resumes/                  # Generated PDF resumes (auto-created)
│
├── logs/
│   └── agent.log                 # All scraper and agent activity
│
├── pyproject.toml                # Dependencies + project metadata
└── requirements.txt
```

---

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/ndehawasum/job-agent.git
cd job-agent
```

### 2. Install dependencies

```bash
pip install -e .
```

Or with pip directly:

```bash
pip install -r requirements.txt
```

Then install Playwright's browser:

```bash
playwright install chromium
```

### 3. Set environment variables

Create a `.env` file in the project root:

```bash
# Required — get your key at console.anthropic.com
ANTHROPIC_API_KEY=sk-ant-...

# Required only for email digest
GMAIL_ADDRESS=you@gmail.com
GMAIL_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
```

> For `GMAIL_APP_PASSWORD`: enable 2FA on your Google account → go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) → generate a password for "Mail".

### 4. Fill in your profile

Edit `profile/profile.json` with your real information:

```jsonc
{
  "personal": {
    "name": "Your Name",
    "email": "you@example.com",
    "phone": "555-555-5555",
    "location": "City, State",
    "linkedin": "linkedin.com/in/yourhandle",
    "github": "github.com/yourhandle"
  },
  "education": [...],
  "experience": [...],
  "skills": {...},
  "target_roles": [...],
  "target_companies": [...]
}
```

See the existing `profile/profile.json` for the full structure with all fields explained.

---

## Usage

All commands run from the project root.

### Scrape new job listings

```bash
# All sources (LinkedIn + Indeed + Greenhouse)
python3 job_agent.py scrape

# One source only
python3 job_agent.py scrape --source linkedin
python3 job_agent.py scrape --source indeed
python3 job_agent.py scrape --source greenhouse

# Add Claude AI scoring (structured mini-report per listing)
python3 job_agent.py scrape --ai-score

# Preview without saving
python3 job_agent.py scrape --dry-run
```

> **First LinkedIn run:** A browser window will open for you to log in manually. The session is saved and reused silently on all future runs.

### Review your job queue

```bash
python3 job_agent.py review
```

Shows each listing one at a time with:
- 🟢/🔵/🟡/⚪ match score
- Legitimacy badge (⚠ suspicious / ⚠ low quality) for aggregator or ghost listings
- AI evaluation: matched skills, proof points from your background, gaps + bridge strategies, red flags

At each listing:
- **G** — Generate cover letter + open application form in browser
- **L** — Log to pipeline (applied status)
- **S** — Skip (removes from queue)
- **Q** — Pause (stays in queue for next time)
- **X** — Exit

### Generate a cover letter

```bash
# From a job description file
python3 job_agent.py generate --job description.txt --save

# Paste directly
python3 job_agent.py generate --paste
```

### Generate resumes

```bash
# All 4 role types
python3 job_agent.py resume

# One specific type
python3 job_agent.py resume --role data_analyst
python3 job_agent.py resume --role finance_analyst
python3 job_agent.py resume --role operations_analyst
python3 job_agent.py resume --role supply_chain_analyst
```

PDFs saved to `output/resumes/`.

### Auto-fill an application form

```bash
# With an existing cover letter file
python3 job_agent.py fill --url https://boards.greenhouse.io/company/jobs/123 --cover-letter output/cover_letters/cover_letter_20260101_120000.txt

# Generate cover letter first, then fill
python3 job_agent.py fill --url https://... --generate --job-description description.txt

# Dry run — open browser without filling anything
python3 job_agent.py fill --url https://... --dry-run
```

### Manage your pipeline

```bash
# View all applications
python3 job_agent.py pipeline

# Filter by status
python3 job_agent.py pipeline --status interviewing

# Update a status
python3 job_agent.py update --id 3 --status interviewing

# Log manually
python3 job_agent.py log --company "Cargill" --role "Data Analyst" --url "https://..."
```

Valid statuses: `applied` · `interviewing` · `offer` · `rejected` · `skipped`

### Email digest

```bash
# Preview in terminal (no email sent)
python3 job_agent.py digest --preview

# Send email
python3 job_agent.py digest
```

### Background scheduler (daemon)

```bash
# Start — runs scrape + digest every morning at 8:00 AM
python3 job_agent.py daemon --time 08:00

# Stop
python3 job_agent.py daemon --stop
```

---

## Legitimacy Tiers

Every scraped listing is automatically assessed:

| Tier | Meaning | Example triggers |
|---|---|---|
| 🟢 **high** | Direct company posting, all signals good | Real company, specific location, full description |
| 🔵 **medium** | One minor concern | Good company but vague location |
| 🟡 **low** | Two concerns, proceed carefully | No description + vague location |
| 🔴 **suspicious** | Likely ghost job or aggregator spam | RemoteHunter, FetchJobs, "Jobs via Dice" |

Suspicious listings stay in your queue — they're flagged, not silently dropped.

---

## AI Scoring (Claude Haiku)

Run with `--ai-score` during scraping to get a structured evaluation per listing:

- **Score** — 0–100 fit score based on actual responsibilities, not title keywords
- **Matched skills** — up to 3 direct alignments between the JD and your background
- **Proof points** — specific bullets or projects from your experience that map to the role
- **Gaps** — JD requirements you don't fully meet, with bridge strategies using your real background
- **Red flags** — disqualifying concerns (e.g. "requires 5+ years", "requires specific certification")

---

## Running Tests

```bash
pytest
```

The LinkedIn browser tests (`test_linkedin_apply_detection.py`) are skipped automatically if you haven't logged in yet.

---

## Requirements

- Python 3.11+
- An [Anthropic API key](https://console.anthropic.com)
- Chromium (installed via `playwright install chromium`)
- Gmail app password (optional, only for email digest)

---

## Tech Stack

- **AI** — [Anthropic Claude API](https://www.anthropic.com) (Opus 4.6 for cover letters, Haiku 4.5 for scoring)
- **Browser automation** — [Playwright](https://playwright.dev/python/)
- **HTTP** — [httpx](https://www.python-httpx.org/)
- **HTML parsing** — [BeautifulSoup4](https://www.crummy.com/software/BeautifulSoup/)
- **PDF generation** — [ReportLab](https://www.reportlab.com/)
- **Database** — SQLite (via Python stdlib)
- **Terminal UI** — [Rich](https://github.com/Textualize/rich)

---

## License

MIT
