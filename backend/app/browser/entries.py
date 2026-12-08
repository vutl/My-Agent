"""Profile entries for repeatable form sections (education, work, internships, projects).

The extension reconciles these with the entries a form shows: add what is missing, fill new entries,
and propose (never silently apply) changes to entries the page already had. Only usable facts are
included. Dates become ``YYYY-MM`` (or ``YYYY`` when the month is unknown) and ``present``.
"""

from __future__ import annotations

import re
from typing import Any

from app.career.profile import Fact, Profile
from app.career.languages import derived_languages

MONTHS = {name: index for index, name in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
PRESENT = re.compile(r"^\s*(present|now|current|today|hiện tại|현재)\s*$", re.I)
INTERN = re.compile(r"\bintern(ship)?\b|thực tập", re.I)
DEGREE_LEVELS = [
    ("PhD", re.compile(r"\b(ph\.?d|doctor)", re.I)),
    ("MBA", re.compile(r"\bmba\b", re.I)),
    ("Master's degree", re.compile(r"\bmaster|m\.?sc?\b|thạc sĩ", re.I)),
    ("Bachelor's degree", re.compile(r"\bbachelor|b\.?sc?\b|b\.?eng|cử nhân|kỹ sư", re.I)),
    ("Associate degree", re.compile(r"\bassociate", re.I)),
]


def month(text: str) -> str:
    """'Aug 2024' -> '2024-08'; '08/2024' and '2024-08' too; '2024' -> '2024'; 'Present' -> 'present'."""
    text = (text or "").strip()
    if not text:
        return ""
    if PRESENT.match(text):
        return "present"
    if match := re.match(r"^([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$", text):
        number = MONTHS.get(match.group(1).lower())
        return f"{match.group(2)}-{number:02d}" if number else ""
    if match := re.match(r"^(\d{1,2})[/.-](\d{4})$", text):
        return f"{match.group(2)}-{int(match.group(1)):02d}"
    if match := re.match(r"^(\d{4})[/.-](\d{1,2})$", text):
        return f"{match.group(1)}-{int(match.group(2)):02d}"
    if re.match(r"^\d{4}$", text):
        return text
    return ""


def _usable(facts: list[Fact]) -> list[str]:
    return [fact.text for fact in facts if fact.usable]


def _degree(text: str) -> tuple[str, str]:
    """"Master's Degree, Computer Science" -> ("Master's degree", "Computer Science")."""
    level = next((name for name, pattern in DEGREE_LEVELS if pattern.search(text)), "")
    field = ""
    if "," in text:
        field = re.sub(r"\s*\(.*?\)\s*", " ", text.split(",", 1)[1]).strip()
    return level, field


def _school_query(school: str) -> str:
    """The name a school picker can search: the first institution of a joint program, no notes."""
    return re.split(r"\s+[–-]\s+|\s*\(", school)[0].strip()


def entries(profile: Profile) -> dict[str, list[dict[str, Any]]]:
    education = []
    for item in profile.education:
        if item.status == "suggested":
            continue
        level, field = _degree(item.degree)
        education.append(dict(id=item.id, school=item.school, school_query=_school_query(item.school),
                              degree=item.degree, degree_level=level, field=field,
                              start=month(item.start), end=month(item.end),
                              expected_end=month(item.expected_end)))
    work, internships = [], []
    for job in profile.experience:
        if job.status == "suggested":
            continue
        lines = [f"- {text}" for text in _usable(job.bullets)]
        for project in job.projects:
            bullets = _usable(project.bullets)
            if project.status != "suggested" and bullets:
                lines.append(project.name)
                lines.extend(f"- {text}" for text in bullets)
        title = re.split(r"\s+·\s+", job.role)[0].strip()
        entry = dict(id=job.id, company=job.org, title=title, start=month(job.start), end=month(job.end),
                     description="\n".join(lines))
        (internships if INTERN.search(job.role) else work).append(entry)
    projects = []
    for project in profile.projects:
        bullets = _usable(project.bullets)
        if project.status != "suggested":
            projects.append(dict(id=project.id, name=re.split(r"\s+[—–-]\s+", project.name)[0].strip(),
                                 description="\n".join(f"- {text}" for text in bullets), title=project.role,
                                 start=month(project.start), end=month(project.end), url=project.url))
    languages = derived_languages(profile)
    return dict(education=education, work=work, internship=internships, project=projects, language=languages)
