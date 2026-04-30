#!/usr/bin/env python3
"""
resume_generator.py
Generates a clean, tailored PDF resume from profile.json.

One resume per role type — the tailoring_guide in profile.json controls
which experience bullets, projects, and skills are emphasized for each.

Usage:
  python3 job_agent.py resume --role data_analyst
  python3 job_agent.py resume --role operations_analyst
  python3 job_agent.py resume  # generates all 4 role types
"""

import json
import os
from pathlib import Path
from datetime import datetime

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, HRFlowable,
    ListFlowable, ListItem, Table, TableStyle,
)
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT

PROFILE_PATH = Path(__file__).parent.parent / "profile" / "profile.json"
OUTPUT_DIR   = Path(__file__).parent.parent / "output" / "resumes"

ROLE_TYPES = ["data_analyst", "finance_analyst", "operations_analyst", "supply_chain_analyst"]

# Colors
DARK      = colors.HexColor("#1a1a2e")
ACCENT    = colors.HexColor("#1d4ed8")
MID_GRAY  = colors.HexColor("#6b7280")
LIGHT     = colors.HexColor("#f3f4f6")
RULE      = colors.HexColor("#d1d5db")


def _styles():
    base = getSampleStyleSheet()
    return {
        "name": ParagraphStyle("name",
            fontName="Helvetica-Bold", fontSize=22,
            textColor=DARK, spaceAfter=2, alignment=TA_LEFT),
        "contact": ParagraphStyle("contact",
            fontName="Helvetica", fontSize=9,
            textColor=MID_GRAY, spaceAfter=0, alignment=TA_LEFT),
        "section": ParagraphStyle("section",
            fontName="Helvetica-Bold", fontSize=10,
            textColor=ACCENT, spaceBefore=10, spaceAfter=2,
            textTransform="uppercase", letterSpacing=1),
        "job_title": ParagraphStyle("job_title",
            fontName="Helvetica-Bold", fontSize=10,
            textColor=DARK, spaceAfter=0),
        "job_meta": ParagraphStyle("job_meta",
            fontName="Helvetica-Oblique", fontSize=9,
            textColor=MID_GRAY, spaceAfter=2),
        "bullet": ParagraphStyle("bullet",
            fontName="Helvetica", fontSize=9,
            textColor=DARK, spaceAfter=1,
            leftIndent=12, firstLineIndent=-8),
        "body": ParagraphStyle("body",
            fontName="Helvetica", fontSize=9,
            textColor=DARK, spaceAfter=3),
        "summary": ParagraphStyle("summary",
            fontName="Helvetica", fontSize=9.5,
            textColor=DARK, spaceAfter=4, leading=14),
        "skill_category": ParagraphStyle("skill_category",
            fontName="Helvetica-Bold", fontSize=9,
            textColor=DARK, spaceAfter=1),
        "skill_items": ParagraphStyle("skill_items",
            fontName="Helvetica", fontSize=9,
            textColor=DARK, spaceAfter=3),
    }


def _rule(story):
    story.append(HRFlowable(width="100%", thickness=0.5, color=RULE, spaceAfter=4))


def _section_header(story, title, styles):
    story.append(Spacer(1, 4))
    story.append(Paragraph(title, styles["section"]))
    _rule(story)


def _select_experience(profile: dict, role_type: str) -> list[dict]:
    """Return experience entries relevant to the given role type."""
    guide    = profile.get("tailoring_guide", {}).get(role_type, {})
    de_emph  = [s.lower() for s in guide.get("de_emphasize", [])]
    result   = []

    for exp in profile.get("experience", []):
        # Skip explicitly omitted roles
        if "omit unless padding" in exp.get("include_when", "").lower():
            continue
        company_lower = exp["company"].lower()
        if any(d in company_lower for d in de_emph):
            continue
        result.append(exp)

    return result


def _select_projects(profile: dict, role_type: str) -> list[dict]:
    """Return the most relevant projects for the role type."""
    guide        = profile.get("tailoring_guide", {}).get(role_type, {})
    top_exp_keys = [s.lower() for s in guide.get("top_experience", [])]
    all_projects = profile.get("projects", [])

    if not top_exp_keys:
        return all_projects[:3]

    ranked = []
    others = []
    for p in all_projects:
        name = p["name"].lower()
        if any(k in name for k in top_exp_keys):
            ranked.append(p)
        else:
            others.append(p)

    return (ranked + others)[:4]


def _select_skills(profile: dict, role_type: str) -> dict:
    """Return skill sections tailored to the role."""
    guide      = profile.get("tailoring_guide", {}).get(role_type, {})
    top_skills = [s.lower() for s in guide.get("top_skills", [])]
    skills     = profile["skills"]

    technical  = skills.get("technical", [])
    analytical = skills.get("analytical", [])
    ops        = skills.get("operations_supply_chain", [])
    languages  = skills.get("languages", [])

    if role_type in ("operations_analyst", "supply_chain_analyst"):
        return {
            "Technical":    technical,
            "Analytical":   analytical[:8],
            "Operations":   ops,
            "Languages":    languages,
        }
    elif role_type == "finance_analyst":
        return {
            "Technical":    technical,
            "Analytical":   analytical,
            "Languages":    languages,
        }
    else:  # data_analyst default
        return {
            "Technical":    technical,
            "Analytical":   analytical,
            "Languages":    languages,
        }


def _summary_for_role(role_type: str, profile: dict) -> str:
    p   = profile["personal"]
    edu = profile["education"][0]
    summaries = {
        "data_analyst": (
            f"Data Analyst with dual B.S. degrees in Data Science and Operations & Supply Chain "
            f"Management from {edu['school']} (GPA {edu['gpa']}). {p['work_authorization']}. "
            f"Skilled at translating complex datasets into actionable insights using Python, SQL, R, "
            f"Tableau, and Power BI. Bilingual in English and French."
        ),
        "finance_analyst": (
            f"Finance-focused analyst with dual B.S. degrees in Data Science and Operations & Supply Chain "
            f"Management from {edu['school']} (GPA {edu['gpa']}). {p['work_authorization']}. "
            f"Experienced in cost modeling, KPI tracking, and data-driven process improvement. "
            f"Proficient in Excel, SQL, and Power BI. Bilingual in English and French."
        ),
        "operations_analyst": (
            f"Operations Analyst with a rare dual degree in Data Science and Operations & Supply Chain "
            f"Management from {edu['school']} (GPA {edu['gpa']}). {p['work_authorization']}. "
            f"Hands-on experience driving 15% efficiency gains through lean process improvement and "
            f"data analysis. Bilingual in English and French."
        ),
        "supply_chain_analyst": (
            f"Supply Chain Analyst with dual B.S. degrees in Data Science and Operations & Supply Chain "
            f"Management from {edu['school']} (GPA {edu['gpa']}). {p['work_authorization']}. "
            f"Experienced in lean management, ERP systems, demand forecasting, and process optimization. "
            f"Bilingual in English and French."
        ),
    }
    return summaries.get(role_type, summaries["data_analyst"])


def generate_resume(role_type: str, profile: dict) -> Path:
    """
    Generate a tailored PDF resume for the given role type.
    Returns the path to the saved PDF.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    label    = role_type.replace("_", "-")
    out_path = OUTPUT_DIR / f"resume_{label}.pdf"

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
    )

    styles = _styles()
    story  = []
    p      = profile["personal"]
    edu    = profile["education"][0]

    # ── Header ────────────────────────────────────────────────────────────────
    story.append(Paragraph(p["name"], styles["name"]))
    contact = (
        f"{p['location']}  ·  {p['phone']}  ·  {p['email']}  ·  "
        f"{p.get('linkedin', '')}  ·  English & French"
    )
    story.append(Paragraph(contact, styles["contact"]))
    story.append(Spacer(1, 6))
    _rule(story)

    # ── Summary ───────────────────────────────────────────────────────────────
    _section_header(story, "Summary", styles)
    story.append(Paragraph(_summary_for_role(role_type, profile), styles["summary"]))

    # ── Education ─────────────────────────────────────────────────────────────
    _section_header(story, "Education", styles)
    story.append(Paragraph(edu["school"], styles["job_title"]))
    deg_text = f"{edu['degrees'][0]}  &  {edu['degrees'][1]}"
    story.append(Paragraph(
        f"{deg_text}  ·  GPA {edu['gpa']}  ·  {edu['graduation']}",
        styles["job_meta"]
    ))

    # ── Experience ────────────────────────────────────────────────────────────
    _section_header(story, "Experience", styles)
    for exp in _select_experience(profile, role_type):
        story.append(Paragraph(
            f"{exp['title']}  —  {exp['company']},  {exp.get('location', '')}",
            styles["job_title"]
        ))
        story.append(Paragraph(exp["dates"], styles["job_meta"]))
        for bullet in exp["bullets"]:
            story.append(Paragraph(f"•  {bullet}", styles["bullet"]))
        story.append(Spacer(1, 4))

    # ── Projects ──────────────────────────────────────────────────────────────
    _section_header(story, "Data Projects & Coursework", styles)
    for proj in _select_projects(profile, role_type):
        story.append(Paragraph(proj["name"], styles["job_title"]))
        for bullet in proj.get("bullets", []):
            story.append(Paragraph(f"•  {bullet}", styles["bullet"]))
        story.append(Spacer(1, 3))

    # ── Leadership ────────────────────────────────────────────────────────────
    leadership = profile.get("leadership", [])
    if leadership:
        _section_header(story, "Leadership", styles)
        for lead in leadership:
            story.append(Paragraph(
                f"{lead['role']}  —  {lead['organization']},  {lead['institution']}",
                styles["job_title"]
            ))
            story.append(Paragraph(lead["dates"], styles["job_meta"]))
            for bullet in lead.get("bullets", [])[:2]:
                story.append(Paragraph(f"•  {bullet}", styles["bullet"]))
            story.append(Spacer(1, 3))

    # ── Skills ────────────────────────────────────────────────────────────────
    _section_header(story, "Skills", styles)
    for category, items in _select_skills(profile, role_type).items():
        if items:
            story.append(Paragraph(f"<b>{category}:</b>  {', '.join(items)}", styles["skill_items"]))

    doc.build(story)
    return out_path


def generate_all_resumes(profile: dict) -> list[Path]:
    """Generate one PDF per role type. Returns list of paths."""
    paths = []
    for role_type in ROLE_TYPES:
        path = generate_resume(role_type, profile)
        paths.append(path)
    return paths
