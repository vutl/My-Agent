"""Exact offline country/demonym and city lookup. Ambiguity never becomes permission."""
from __future__ import annotations

from functools import lru_cache
import re
import unicodedata


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).casefold()
    return " ".join(re.sub(r"[^\w]+", " ", "".join(c for c in value if not unicodedata.combining(c))).split())


@lru_cache(maxsize=1)
def datasets():
    from countryinfo import CountryInfo
    import geonamescache

    cache = geonamescache.GeonamesCache()
    aliases: dict[str, set[str]] = {}
    for code, item in cache.get_countries().items():
        for name in [code, item.get("iso3", ""), item["name"]]:
            if name:
                aliases.setdefault(normalize(name), set()).add(code)
    for item in CountryInfo().all().values():
        code = item.get("ISO", {}).get("alpha2", "")
        if code not in cache.get_countries():
            continue
        names = [item.get("name", ""), item.get("nativeName", ""), item.get("demonym", "")]
        names += item.get("altSpellings", []) + list(item.get("translations", {}).values())
        for name in names:
            if name:
                aliases.setdefault(normalize(name), set()).add(code)
    return aliases, cache


def country(value: str) -> str | None:
    try:
        aliases, _ = datasets()
    except ImportError:
        return None
    matches = aliases.get(normalize(value), set())
    return next(iter(matches)) if len(matches) == 1 else None


@lru_cache(maxsize=512)
def city_countries(value: str) -> frozenset[str]:
    try:
        _, cache = datasets()
    except ImportError:
        return frozenset()
    # GeoNames defaults to substring search: explicitly turn it off, including alternate names.
    matches = cache.search_cities(value, case_sensitive=False, contains_search=False)
    codes = {item["countrycode"] for item in matches}
    if not codes:
        key = normalize(value)
        codes = {item["countrycode"] for item in cache.get_cities().values()
                 if any(normalize(name) == key for name in [item["name"], *item.get("alternatenames", [])])}
    return frozenset(codes)


def resolve_country(job: dict) -> str | None:
    explicit = str(job.get("country") or "").strip()
    city = str(job.get("city") or "").strip()
    location = str(job.get("location") or "").strip()
    parts = [p.strip() for p in re.split(r"[,;|]", location) if p.strip()]
    countries = {country(p) for p in [explicit, *parts] if country(p)}
    if explicit and not country(explicit):
        return None
    if len(countries) > 1:
        return None
    code = next(iter(countries), None)
    city_parts = list(dict.fromkeys(([city] if city else []) + [p for p in parts if not country(p)]))
    for part in city_parts:
        matches = city_countries(part)
        if not matches or (code and code not in matches):
            return None
        if code is None:
            if len(matches) != 1:
                return None
            code = next(iter(matches))
    return code


def countries_in_text(text: str) -> set[str]:
    """Exact whole aliases in prose; short ISO codes must be uppercase (not pronouns)."""
    try:
        aliases, _ = datasets()
    except ImportError:
        return set()
    normalized = " " + normalize(text) + " "
    matches = set()
    for alias, codes in aliases.items():
        if len(codes) != 1:
            continue
        if len(alias) <= 3:
            if not re.search(r"\b" + re.escape(alias.upper()) + r"\b", text):
                continue
        if " " + alias + " " in normalized:
            matches.update(codes)
    return matches


def question_country(job: dict, question: str) -> str | None:
    resolved = resolve_country(job)
    mentioned = countries_in_text(question)
    return resolved if resolved and (not mentioned or mentioned == {resolved}) else None
