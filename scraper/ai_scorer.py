#!/usr/bin/env python3
"""
ai_scorer.py
Claude-powered job fit scorer.

Instead of matching keywords in the job title, Claude reads the full job
description and compares the actual responsibilities against Ndeh's real
skills and experience — catching non-standard titles that heuristic scoring
would miss entirely.

Returns a structured mini-report per listing:
  score        — 0-100 overall fit
  reason       — one-sentence summary
  matching     — up to 3 skills/experiences that directly align
  proof_points — up to 2 specific bullets/projects from Ndeh's background
                 mapped to JD requirements
  gaps         — up to 2 JD requirements he lacks + how to bridge them
  red_flags    — up to 2 disqualifying concerns

Cost strategy:
  - Uses claude-haiku (fast + cheap) not opus
  - Only scores listings that have a description (>= 150 chars)
  - Heuristic pre-filter removes obvious junk (score < 10) before spending tokens
"""

import json
import logging
import os
import time

import anthropic

from .scraper_utils import update_ai_fields

log = logging.getLogger(__name__)

MODEL = "claude-haiku-4-5-20251001"
MIN_DESCRIPTION_LENGTH = 150
HEURISTIC_THRESHOLD    = 10


def _safe_list(d: dict, key: str, max_items: int = 3) -> list:
    """Extract a list from dict, capping length. Safe against non-list values."""
    val = d.get(key, [])
    if not isinstance(val, list):
        return []
    return val[:max_items]


def _build_scorer_prompt(profile: dict, description: str) -> str:
    p   = profile["personal"]
    edu = profile["education"][0]

    skills = profile["skills"]
    all_skills = (
        skills.get("technical", []) +
        skills.get("analytical", []) +
        skills.get("operations_supply_chain", [])
    )

    exp_summary = "\n".join(
        f"- {e['title']} at {e['company']} ({e['dates']}): "
        + "; ".join(e['bullets'][:2])
        for e in profile.get("experience", [])
        if e.get("include_when", "relevant") != "omit unless padding is needed — not relevant to target roles"
    )

    project_summary = "\n".join(
        f"- {proj['name']}: {', '.join(proj.get('skills_used', []))}"
        for proj in profile.get("projects", [])
    )

    return f"""You are evaluating job fit for a candidate. Read the job description and score how well this candidate's ACTUAL skills and experience match the RESPONSIBILITIES — not just the job title.

CANDIDATE:
Education: {edu['degrees'][0]} & {edu['degrees'][1]}, {edu['school']} (GPA {edu['gpa']}, {edu['graduation']})
Languages: English + French (both full professional fluency)

SKILLS: {', '.join(all_skills[:30])}

WORK EXPERIENCE:
{exp_summary}

DATA PROJECTS:
{project_summary}

JOB DESCRIPTION:
{description[:2000]}

SCORING GUIDE:
- 80-100: Strong fit — 3+ direct skill or experience alignments with the responsibilities
- 60-79:  Good fit  — 2 clear alignments
- 40-59:  Partial   — 1-2 transferable skills apply
- 20-39:  Weak      — minimal overlap, stretch role
- 0-19:   Poor fit  — unrelated field or requires 5+ years experience

IMPORTANT: Score based on responsibilities match, NOT job title. A "Coordinator" role with data analysis duties should score high. A "Senior Director" role should score low regardless of topic.

For proof_points: cite actual job titles, project names, or specific bullet content from the candidate's background. Be concrete.
For gaps: name the specific JD requirement and suggest a realistic bridge using the candidate's real background.

Respond in valid JSON only — no preamble, no markdown:
{{"score": 75, "reason": "one sentence overall fit summary", "matching": ["up to 3 skills or experiences that directly align with JD requirements"], "proof_points": ["up to 2 specific bullets or projects from candidate background that map to key JD requirements"], "gaps": ["up to 2: JD requirement candidate lacks — suggest how to bridge using real background"], "red_flags": ["up to 2 disqualifying concerns, e.g. requires 5+ years or specific cert"]}}"""


def ai_score(listing, profile: dict) -> dict:
    """
    Score a single JobListing using Claude.
    Returns dict with score, reason, matching, proof_points, gaps, red_flags.
    Falls back to heuristic score on any error.
    """
    if not listing.description or len(listing.description) < MIN_DESCRIPTION_LENGTH:
        log.debug(f"ai_score: skipping '{listing.title}' — description too short")
        return {
            "score": listing.match_score, "reason": "No description available",
            "matching": [], "proof_points": [], "gaps": [], "red_flags": [],
        }

    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

    try:
        msg = client.messages.create(
            model=MODEL,
            max_tokens=512,
            messages=[{
                "role": "user",
                "content": _build_scorer_prompt(profile, listing.description)
            }]
        )
        raw = msg.content[0].text.strip()

        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        result = json.loads(raw)
        score  = max(0, min(100, int(result.get("score", listing.match_score))))
        return {
            "score":        score,
            "reason":       result.get("reason", ""),
            "matching":     _safe_list(result, "matching",     max_items=3),
            "proof_points": _safe_list(result, "proof_points", max_items=2),
            "gaps":         _safe_list(result, "gaps",         max_items=2),
            "red_flags":    _safe_list(result, "red_flags",    max_items=2),
        }

    except json.JSONDecodeError as e:
        log.warning(f"ai_score: JSON parse error for '{listing.title}': {e}")
        return {
            "score": listing.match_score, "reason": "Parse error",
            "matching": [], "proof_points": [], "gaps": [], "red_flags": [],
        }
    except Exception as e:
        log.error(f"ai_score: API error for '{listing.title}': {e}")
        return {
            "score": listing.match_score, "reason": "API error",
            "matching": [], "proof_points": [], "gaps": [], "red_flags": [],
        }


def ai_score_batch(listings: list, profile: dict, progress_callback=None) -> list:
    """
    AI-score a list of JobListings in place.
    - Pre-filters listings below HEURISTIC_THRESHOLD or without descriptions
    - Updates listing fields in memory AND persists to DB via update_ai_fields()
    - Returns the same list re-sorted by AI score

    progress_callback(i, total, listing) — called after each scored listing
    """
    scoreable = [j for j in listings if j.match_score >= HEURISTIC_THRESHOLD and
                 len(j.description) >= MIN_DESCRIPTION_LENGTH]
    skipped   = len(listings) - len(scoreable)
    log.info(f"AI scoring {len(scoreable)} listings ({skipped} skipped — no description or below threshold)")

    for i, listing in enumerate(scoreable):
        result = ai_score(listing, profile)

        listing.match_score    = result["score"]
        listing.ai_reason      = result["reason"]
        listing.ai_matching    = result["matching"]
        listing.ai_proof_points = result["proof_points"]
        listing.ai_gaps        = result["gaps"]
        listing.ai_red_flags   = result["red_flags"]

        # Persist to DB so review queue picks up the richer data
        update_ai_fields(
            url_hash=listing.url_hash,
            score=result["score"],
            reason=result["reason"],
            matching=result["matching"],
            proof_points=result["proof_points"],
            gaps=result["gaps"],
            red_flags=result["red_flags"],
        )

        if progress_callback:
            progress_callback(i + 1, len(scoreable), listing)

        time.sleep(0.3)

    return sorted(listings, key=lambda j: j.match_score, reverse=True)
