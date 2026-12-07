"""Profile values for form fields, by key.

The extension maps a form field to one of ``KEYS`` (``apps/browser-extension/src/keys.json`` holds
the same list) and asks only for the keys of the form in front of it. A key with no value in the
profile is simply absent: the field stays unresolved for the user, nothing is guessed.
"""

from __future__ import annotations

import re

from app.career.profile import Profile

KEYS = (
    "full_name", "full_name_vi", "first_name", "middle_name", "last_name", "given_name", "email", "phone", "city", "country", "location", "address",
    "linkedin", "github", "website", "current_company", "current_title", "school", "degree", "nationality",
)
PRESENT = re.compile(r"present|now|current|hiện tại|현재", re.I)


def _link(profile: Profile, *needles: str) -> str:
    for link in profile.contact.links:
        haystack = f"{link.label} {link.url}".lower()
        if any(needle in haystack for needle in needles):
            return link.url
    return ""


def all_values(profile: Profile) -> dict[str, str]:
    contact, identity = profile.contact, profile.identity
    current = next((job for job in profile.experience if PRESENT.search(job.end or "")), None)
    education = profile.education[0] if profile.education else None
    location = ", ".join(part for part in (contact.city, contact.country) if part)
    values = dict(
        # Western order (first middle last) when the parts are known; the CV's spelling otherwise.
        full_name=" ".join(p for p in (identity.first_name, identity.middle_name, identity.last_name) if p)
        if identity.first_name and identity.last_name else identity.name,
        full_name_vi=identity.native_name, first_name=identity.first_name, middle_name=identity.middle_name,
        last_name=identity.last_name, given_name=" ".join(p for p in (identity.middle_name, identity.first_name) if p),
        email=contact.email, phone=contact.phone, city=contact.city, country=contact.country,
        location=location, address=contact.location.split(" · ")[0].strip(),
        linkedin=_link(profile, "linkedin.com"), github=_link(profile, "github.com"),
        website=_link(profile, "portfolio", "website", "homepage"),
        current_company=current.org if current else "", current_title=current.role if current else "",
        school=education.school if education else "", degree=education.degree if education else "",
        nationality=identity.nationality,
    )
    return {key: value for key, value in values.items() if value}


def values_for(profile: Profile, keys: list[str]) -> dict[str, str]:
    known = all_values(profile)
    return {key: known[key] for key in keys if key in KEYS and key in known}
