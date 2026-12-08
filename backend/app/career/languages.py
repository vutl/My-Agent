"""Read-only language derivation. Scores describe evidence, never amend the profile.

TOEIC totals use the task's rule (120/225/550/785/945); ETS publishes *section*
thresholds, not a guaranteed CEFR level for a combined total. See extension README.
"""
from __future__ import annotations

import re
import unicodedata

from app.career.profile import Language, Profile

LEVELS = ["", "A1", "A2", "B1", "B2", "C1", "C2", "native"]
CANDIDATES = {
    "A1": ["Elementary", "Beginner", "Basic", "A1"],
    "A2": ["Elementary", "Basic", "A2"],
    "B1": ["Limited working", "Intermediate", "Conversational", "B1"],
    "B2": ["Professional working", "Upper intermediate", "Good", "B2"],
    "C1": ["Full professional", "Advanced", "Fluent", "C1"],
    "C2": ["Full professional", "Proficient", "Fluent", "Near native", "C2"],
    "native": ["Native or bilingual", "Native", "Bilingual", "Mother tongue"],
}


def _band(score: float, thresholds: list[tuple[float, str]]) -> str:
    return next((level for minimum, level in reversed(thresholds) if score >= minimum), "")


def _score(text: str) -> float | None:
    # Drop dates before looking for totals; reject section-labelled scores rather than summing them.
    text = re.sub(r"\b(?:19|20)\d{2}(?:[-/]\d{1,2}){0,2}\b|\b\d{1,2}[-/]\d{1,2}[-/]\d{4}\b", "", text)
    if re.search(r"\b(reading|listening|speaking|writing|section)\b", text, re.I) and not re.search(r"\b(total|overall)\b", text, re.I):
        return None
    if re.search(r"\b(total|overall)\b", text, re.I):
        text = re.split(r"\b(?:total|overall)\b", text, flags=re.I)[-1]
    match = re.search(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.])", text)
    return float(match[1]) if match else None


def certificate(text: str) -> Language | None:
    upper = text.upper()
    name, level = "", ""
    if "TOEIC" in upper:
        name = "English"
        score = _score(re.split("TOEIC", text, flags=re.I)[-1])
        if score is not None and 10 <= score <= 990 and score % 5 == 0:
            level = _band(score, [(120, "A1"), (225, "A2"), (550, "B1"), (785, "B2"), (945, "C1")])
    elif "IELTS" in upper:
        name = "English"
        score = _score(re.split("IELTS", text, flags=re.I)[-1])
        if score is not None and 0 <= score <= 9 and score * 2 % 1 == 0:
            level = _band(score, [(4, "B1"), (5.5, "B2"), (7, "C1"), (8.5, "C2")])
    elif "TOEFL" in upper:
        name = "English"
        tail = re.split("TOEFL", text, flags=re.I)[-1]
        current = bool(re.search(r"1\s*[-–]\s*6|/\s*6\b|new scale", tail, re.I))
        score = _score(re.sub(r"(?<!\d)1\s*[-–]\s*6(?:\s*scale)?", "", tail, flags=re.I))
        if score is not None:
            if current and 1 <= score <= 6 and score * 2 % 1 == 0:
                level = _band(score, [(1, "A1"), (2, "A2"), (3, "B1"), (4, "B2"), (5, "C1"), (6, "C2")])
            elif not current and 31 <= score <= 120 and score.is_integer() and not re.search(r"PBT|ITP|paper", tail, re.I):
                level = _band(score, [(31, "A2"), (42, "B1"), (72, "B2"), (95, "C1"), (114, "C2")])
    elif re.search(r"\b(DELF|DALF)\b", upper):
        name = "French"
        match = re.search(r"\b[ABC][12]\b", upper)
        level = match[0] if match else ""
    elif "TOPIK" in upper:
        name = "Korean"
        match = re.search(r"TOPIK\s*(?:I{1,2}\s*)?(?:LEVEL\s*)?([1-6])\b", upper)
        level = LEVELS[int(match[1])] if match else ""
    elif "JLPT" in upper:
        name = "Japanese"
        match = re.search(r"\bN([1-5])\b", upper)
        if match and not re.search(r"fail|studying|prepar|target", text, re.I):
            n = int(match[1])
            tail = text[match.end():]
            score = _score(tail)
            minimum = {1: 100, 2: 90, 3: 95, 4: 90, 5: 80}[n]
            low = {1: "B2", 2: "B1", 3: "A2", 4: "A2", 5: "A1"}[n]
            if score is None:
                level = low  # usable certificate is a claimed pass, not a target
            elif minimum <= score <= 180 and score.is_integer():
                level = ({1: "C1", 2: "B2", 3: "B1"}[n]
                         if n <= 3 and score >= {1: 142, 2: 112, 3: 104}[n] else low)
    elif "HSK" in upper:
        name = "Chinese"
        match = re.search(r"HSK\s*(?:2\.0\s*)?(?:LEVEL\s*)?([1-6])\b", upper)
        if match and re.search(r"2\.0|six[- ]level|6[- ]level|2009|2010", text, re.I):
            level = LEVELS[int(match[1])]
    return Language(name=name, level=level, evidence=text) if name else None


def derived_languages(profile: Profile) -> list[dict]:
    if profile.languages:
        items = [item for item in profile.languages if item.status != "suggested"]
    else:
        items = [Language(name=name) for group in profile.skills if group.group.lower().startswith("lang") for name in group.items]
        for fact in profile.certifications:
            item = certificate(fact.text) if fact.usable else None
            if item:
                items.append(item.model_copy(update=dict(source=fact.source, status=fact.status)))
    found: dict[str, Language] = {}
    for item in items:
        key = item.name.strip().casefold()
        if key and (key not in found or LEVELS.index(item.level) > LEVELS.index(found[key].level)):
            found[key] = item
    return [dict(id="lang-" + re.sub(r"[^\w-]+", "-", unicodedata.normalize("NFKC", key)),
                 language=item.name, level=item.level, evidence=item.evidence, source=item.source,
                 proficiency_candidates=CANDIDATES.get(item.level, [])) for key, item in found.items()]
