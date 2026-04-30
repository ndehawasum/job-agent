# Job Application Agent

A personal CLI tool that generates tailored cover letters using the Claude API and tracks your full application pipeline.

---

## Setup

### 1. Clone / download this folder

Place the `job_agent/` folder anywhere on your machine.

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set your Anthropic API key

Get a free API key at https://console.anthropic.com

```bash
# Mac/Linux — add to your ~/.zshrc or ~/.bashrc
export ANTHROPIC_API_KEY="sk-ant-..."

# Windows (PowerShell)
$env:ANTHROPIC_API_KEY="sk-ant-..."
```

### 4. Edit your profile

Open `profile/profile.json` and fill in your real details:
- Personal info (email, phone, LinkedIn)
- Education (GPA, graduation date)
- Work experience (roles, bullets)
- Skills
- Cover letter style preferences

---

## Usage

All commands run from the `job_agent/` folder.

### Generate a cover letter

**From a saved job description file:**
```bash
python job_agent.py generate --job jobs/honeywell.txt --save
```

**By pasting a job description directly:**
```bash
python job_agent.py generate --paste
```

After generating, you'll be prompted to log the application to your tracker.

### View your pipeline

```bash
python job_agent.py pipeline
```

Filter by status:
```bash
python job_agent.py pipeline --status interviewing
```

### Log an application manually

```bash
python job_agent.py log --company "Cargill" --role "Data Analyst" --url "https://..."
```

### Update an application status

```bash
python job_agent.py update --id 3 --status interviewing
```

Valid statuses: `applied` `interviewing` `offer` `rejected` `skipped`

---

## Project Structure

```
job_agent/
├── job_agent.py                  ← Main CLI entry point
├── requirements.txt
├── profile/
│   └── profile.json              ← Your resume/profile data
├── generator/
│   └── cover_letter_generator.py ← Claude API cover letter engine
├── tracker/
│   ├── tracker.py                ← SQLite application tracker
│   └── applications.db           ← Auto-created on first run
└── output/
    └── cover_letters/            ← Saved cover letters (auto-created)
```

---

## What's next (Phase 2)

- **Job scraper** — auto-pull listings from LinkedIn, Indeed, Greenhouse
- **Form pre-filler** — Playwright browser automation for common fields
- **Daily digest** — morning email/Slack summary of new matched roles
