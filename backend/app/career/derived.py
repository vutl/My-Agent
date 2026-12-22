"""Facts computed from the profile in code (durations, current role, education level, time zone, languages).

The answer model never computes dates. Each fact carries a ``numbers`` whitelist: the only numbers a
sentence may state by citing it. Months, start years and today's date are never in it.
"""
from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
import math
from pathlib import Path
import re
import unicodedata

from app.career import geography
from app.career.languages import certificate, derived_languages
from app.career.profile import Profile

MONTHS = {name: index for index, name in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
PRESENT = re.compile(r"^\s*(?:present|now|current|currently|ongoing|today|hiện tại|hiện nay|현재|재직 ?중)\s*$", re.I)
LEVELS = ["high_school", "associate", "bachelor", "master", "phd"]
LEVEL_NAMES = {"high_school": "High school", "associate": "Associate degree", "bachelor": "Bachelor's degree",
               "master": "Master's degree", "phd": "PhD"}
# Generic degree words (EN/VI/KO), checked from the highest level down. 전문학사 is checked before 학사.
DEGREE_WORDS = [
    ("phd", re.compile(r"\b(?:ph\.? ?d\.?|doctorate|doctor of|d\.phil)\b|tiến sĩ|tien si|박사", re.I)),
    ("master", re.compile(r"\b(?:master'?s?|m\.? ?sc?\.?|m\.? ?eng\.?|m\.? ?a\.?|mba|m\.? ?phil)\b|thạc sĩ|thac si|석사", re.I)),
    ("associate", re.compile(r"\bassociate\b|cao đẳng|cao dang|전문학사", re.I)),
    ("bachelor", re.compile(r"\b(?:bachelor'?s?|b\.? ?sc?\.?|b\.? ?eng\.?|b\.? ?a\.?|undergraduate)\b|cử nhân|cu nhan|kỹ sư|ky su|학사", re.I)),
    ("high_school", re.compile(r"\bhigh school\b|\bsecondary school\b|thpt|trung học phổ thông|고등학교", re.I)),
]
LINKEDIN = {"A1": "Elementary", "A2": "Elementary", "B1": "Limited working", "B2": "Professional working",
            "C1": "Full professional", "C2": "Full professional", "native": "Native or bilingual"}
SIMPLE = {"A1": "Basic", "A2": "Basic", "B1": "Conversational", "B2": "Professional", "C1": "Fluent",
          "C2": "Fluent", "native": "Native"}


def degree_level(text: str) -> str:
    for level, pattern in DEGREE_WORDS:
        if pattern.search(text or ""):
            return level
    return ""


def _today(today) -> tuple[int, int]:
    if isinstance(today, tuple):
        return today
    today = today or date.today()
    return today.year, today.month


def _parse(text: str, *, today, role: str) -> tuple[tuple[int, int] | None, bool]:
    """(year, month) and whether the value is only a bound (a lone year)."""
    text = unicodedata.normalize("NFC", (text or "").strip())
    if not text:
        return None, False
    if PRESENT.match(text):
        return _today(today), False
    lowered = text.casefold()
    patterns = [
        (r"^([a-z]{3,9})\.?\s+(\d{4})$", lambda m: (int(m[2]), MONTHS.get(m[1][:3]))),
        (r"^(\d{4})[-/.](\d{1,2})$", lambda m: (int(m[1]), int(m[2]))),
        (r"^(\d{1,2})[-/.](\d{4})$", lambda m: (int(m[2]), int(m[1]))),
        (r"^tháng\s*(\d{1,2})\s*(?:/|năm)\s*(\d{4})$", lambda m: (int(m[2]), int(m[1]))),
        (r"^(\d{4})\s*년\s*(\d{1,2})\s*월$", lambda m: (int(m[1]), int(m[2]))),
    ]
    for pattern, build in patterns:
        if match := re.match(pattern, lowered):
            year, month = build(match)
            if month and 1 <= month <= 12 and 1900 <= year <= 2100:
                return (year, month), False
            return None, False
    if re.fullmatch(r"\d{4}", lowered) and 1900 <= int(lowered) <= 2100:
        # A lone year is a bound: the shortest span it allows (Dec as a start, Jan as an end).
        return (int(lowered), 12 if role == "start" else 1), True
    return None, False


def parse_month(text: str, *, today, role: str) -> tuple[int, int] | None:
    return _parse(text, today=today, role=role)[0]


def _index(ym: tuple[int, int]) -> int:
    return ym[0] * 12 + ym[1] - 1


def merged_months(spans) -> int:
    """Inclusive months in the union of ((y, m), (y, m)) spans: overlapping entries count once."""
    intervals = sorted((_index(a), _index(b)) for a, b in spans if a and b)
    total, current = 0, None
    for start, end in intervals:
        if end < start:
            continue
        if current and start <= current[1] + 1:
            current[1] = max(current[1], end)
        else:
            if current:
                total += current[1] - current[0] + 1
            current = [start, end]
    if current:
        total += current[1] - current[0] + 1
    return total


def _span(start: str, end: str, *, today):
    """((start, end), unsure) or (None, True) when a date cannot be read."""
    a, bound_a = _parse(start, today=today, role="start")
    # A missing end usually means "ongoing", but it is not stated: count to today and mark unsure.
    b, bound_b = _parse(end or "Present", today=today, role="end")
    if not a or not b:
        return None, True
    unsure = bound_a or bound_b or not (end or "").strip()
    if _index(b) < _index(a):
        # Same-year lone years ("2022–2022") and typos: clamp to one month and mark unsure.
        return (a, a), True
    return (a, b), unsure


def _years(months: int) -> tuple[int, float]:
    value = months / 12
    return math.floor(value), math.floor(value * 10 + 1e-9) / 10


def _year_numbers(months: int) -> set[str]:
    whole, decimal = _years(months)
    return {str(whole), f"{decimal:.1f}"}


def _ongoing(end: str) -> bool:
    return not (end or "").strip() or bool(PRESENT.match(end))


def _slug(text: str) -> str:
    text = text.casefold().replace("+", "plus").replace("#", "sharp").replace(".", "dot")
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()).strip("-")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").casefold()
    return "".join(c for c in text if not unicodedata.combining(c)).replace("đ", "d")


def _mentions(text: str, skill: str) -> bool:
    return bool(re.search(r"(?<![\w])" + re.escape(_fold(skill)) + r"(?![\w])", _fold(text)))


def _entry_text(job) -> str:
    parts = [job.role, job.summary]
    parts += [f.text + " " + " ".join(f.skills) for f in job.bullets if f.usable]
    for project in job.projects:
        if project.status != "suggested":
            parts += [project.name, project.summary]
            parts += [f.text + " " + " ".join(f.skills) for f in project.bullets if f.usable]
    return " ".join(p for p in parts if p)


def _duration_fact(label: str, entries, *, today, note: str = "") -> dict | None:
    spans, unsure, basis = [], False, []
    for entry in entries:
        span, uncertain = _span(entry.start, entry.end, today=today)
        unsure = unsure or uncertain
        if span:
            spans.append(span)
            basis.append(entry.id)
    if not spans:
        return None
    months = merged_months(spans)
    whole, decimal = _years(months)
    text = f"{label}: {whole} full years ({decimal:.1f} years) from entries {', '.join(basis)}."
    if note:
        text += " " + note
    return dict(text=text, kind="years", value=dict(months=months, years=decimal, floor=whole),
                numbers=_year_numbers(months), basis_ids=basis, unsure=unsure, lower_bound=unsure)


@lru_cache(maxsize=1)
def _single_zone_countries() -> dict[str, str]:
    """Countries with exactly one IANA zone (tzdata zone.tab)."""
    try:
        import tzdata
        path = Path(tzdata.__file__).parent / "zoneinfo" / "zone.tab"
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return {}
    zones: dict[str, set[str]] = {}
    for line in lines:
        if line and not line.startswith("#"):
            fields = line.split("\t")
            if len(fields) >= 3:
                zones.setdefault(fields[0], set()).add(fields[2])
    return {code: next(iter(found)) for code, found in zones.items() if len(found) == 1}


def time_zone(city: str, country_name: str) -> str:
    code = geography.country(country_name) if country_name else None
    if city:
        try:
            _, cache = geography.datasets()
            matches = cache.search_cities(city, case_sensitive=False, contains_search=False)
        except Exception:
            matches = []
        zones = {item.get("timezone") for item in matches
                 if item.get("timezone") and (not code or item.get("countrycode") == code)}
        if len(zones) == 1:
            return next(iter(zones))
    return _single_zone_countries().get(code or "", "")


def utc_offset(zone: str, *, today) -> str:
    from zoneinfo import ZoneInfo

    year, month = _today(today)
    offset = ZoneInfo(zone).utcoffset(datetime(year, month, 15, 12))
    minutes = int(offset.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours}" + (f":{rest:02d}" if rest else "")


def derived_facts(profile: Profile, *, today=None) -> dict[str, dict]:
    today = today or date.today()
    facts: dict[str, dict] = {}
    jobs = [j for j in profile.experience if j.status != "suggested"]
    work = [j for j in jobs if j.kind == "work"]
    research = [j for j in jobs if j.kind == "research"]

    for key, label, entries, note in [
        ("experience", "Work and research experience (merged)", jobs, ""),
        ("work", "Work experience", work, "Employment type (full-time, internship) is not recorded."),
        ("research", "Research experience", research, ""),
    ]:
        if fact := _duration_fact(label, entries, today=today, note=note):
            facts[f"calc:years:{key}"] = fact

    projects = [p for p in profile.projects if p.status != "suggested"]
    for group in profile.skills:
        for skill in group.items:
            slug = _slug(skill)
            if not slug or f"calc:years:skill:{slug}" in facts:
                continue
            mentioned = [j for j in jobs if _mentions(_entry_text(j), skill)]
            from_projects = [p for p in projects if p.start and _mentions(
                " ".join([p.name, p.summary, *[f.text for f in p.bullets if f.usable]]), skill)]
            fact = _duration_fact(f"Dated entries mentioning {skill} (a lower bound)", mentioned + from_projects, today=today)
            if fact:
                fact.update(lower_bound=True, unsure=fact["unsure"] or not mentioned)
                facts[f"calc:years:skill:{slug}"] = fact

    ongoing = [j for j in jobs if _ongoing(j.end) and parse_month(j.start, today=today, role="start")]
    if ongoing:
        items = [f"{j.role or 'member'} at {j.org} ({j.kind}, since {j.start})" for j in ongoing]
        text = "Current: " + "; ".join(items) + "."
        if all(j.kind == "research" for j in ongoing):
            text += " The only ongoing entry is research."
        facts["calc:current"] = dict(text=text, kind="current", value=[dict(org=j.org, role=j.role, kind=j.kind, since=j.start)
                                                                        for j in ongoing],
                                     numbers=set(), basis_ids=[j.id for j in ongoing], unsure=False, lower_bound=False)

    ended = [(parse_month(j.end, today=today, role="end"), j) for j in work if not _ongoing(j.end)]
    ended = [(ym, j) for ym, j in ended if ym]
    if ended:
        _, job = max(ended, key=lambda pair: _index(pair[0]))
        facts["calc:recent_work"] = dict(text=f"Most recent ended work: {job.role} at {job.org} ({job.start} - {job.end}).",
                                         kind="recent_work", value=dict(org=job.org, role=job.role),
                                         numbers=set(), basis_ids=[job.id], unsure=False, lower_bound=False)

    completed, in_progress = [], []
    now = _index(_today(today))
    for school in profile.education:
        if school.status == "suggested":
            continue
        level = degree_level(school.degree)
        end = parse_month(school.end, today=today, role="end") if school.end and not _ongoing(school.end) else None
        if end and _index(end) <= now:
            completed.append((level, school))
        else:
            in_progress.append((level, school))
    ranked = [(LEVELS.index(level), level, school) for level, school in completed if level]
    if ranked:
        _, level, school = max(ranked, key=lambda item: item[0])
        facts["calc:education:highest_completed"] = dict(
            text=f"Highest completed education: {LEVEL_NAMES[level]} ({school.degree}, {school.school}).",
            kind="education", value=dict(level=level, school=school.school, degree=school.degree),
            numbers=set(), basis_ids=[school.id], unsure=False, lower_bound=False)
    elif completed:
        facts["calc:education:highest_completed"] = dict(
            text="Highest completed education: level not recognised.", kind="education", value={}, numbers=set(),
            basis_ids=[s.id for _, s in completed], unsure=True, lower_bound=False)
    if in_progress:
        level, school = in_progress[0]
        expected = school.expected_end or ("" if _ongoing(school.end) else school.end)
        text = f"Education in progress: {LEVEL_NAMES.get(level, 'degree')} ({school.degree}, {school.school})"
        text += f", expected to finish {expected}." if expected else "."
        facts["calc:education:in_progress"] = dict(
            text=text, kind="education", value=dict(level=level, school=school.school, expected_end=expected),
            numbers=set(), basis_ids=[school.id], unsure=not level, lower_bound=False)

    city, country_name = profile.contact.city.strip(), profile.contact.country.strip()
    if city or country_name:
        zone = time_zone(city, country_name)
        offset = utc_offset(zone, today=today) if zone else ""
        parts = [f"city: {city}" if city else "", f"country: {country_name}" if country_name else "",
                 f"time zone: {zone} ({offset})" if zone else "time zone: unknown"]
        facts["calc:location"] = dict(
            text="; ".join(p for p in parts if p), kind="location",
            value=dict(city=city, country=country_name, tz=zone, utc_offset=offset),
            numbers={n for n in re.findall(r"\d+", offset)}, basis_ids=[], unsure=not zone, lower_bound=False)

    for index, item in enumerate(derived_languages(profile)):
        level = item["level"]
        from_tests = bool(item.get("evidence")) and certificate(item["evidence"]) is not None
        unsure = not level or from_tests
        text = f"{item['language']}: level {level or 'unknown'}"
        if not unsure:
            text += f"; LinkedIn scale: {LINKEDIN[level]}; simple scale: {SIMPLE[level]}"
        elif from_tests:
            text += " (from a test score only; no scale mapping)"
        facts[f"calc:language:{index}"] = dict(
            text=text + ".", kind="language", value=dict(language=item["language"], level=level),
            numbers=set(re.findall(r"\d+", level)), basis_ids=[], unsure=unsure, lower_bound=False)

    count = sum(1 for p in profile.publications if p.status != "suggested")
    if count:
        facts["calc:publications"] = dict(text=f"Publications: {count}.", kind="count", value=count,
                                          numbers={str(count)}, basis_ids=[p.id for p in profile.publications
                                                                           if p.status != "suggested"],
                                          unsure=False, lower_bound=False)

    links = [(f"{link.label} profile link", link.url) for link in profile.contact.links if link.url]
    links += [(f"Project {p.name} link", p.url) for p in profile.projects if p.url and p.status != "suggested"]
    for job in jobs:
        links += [(f"Project {p.name} link", p.url) for p in job.projects if p.url and p.status != "suggested"]
    for index, (label, url) in enumerate(links):
        # The URL stays in ``value`` for substitution after validation; it is never sent to the model.
        facts[f"calc:link:{index}"] = dict(text=label, kind="link", value=dict(url=url), numbers=set(),
                                           basis_ids=[], unsure=False, lower_bound=False)
    return facts


def for_model(facts: dict[str, dict]) -> list[dict]:
    return [dict(id=key, text=fact["text"], unsure=fact["unsure"], lower_bound=fact["lower_bound"])
            for key, fact in facts.items()]
