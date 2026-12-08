"""Shared scope derivation for lookups AND confirmations; client scope is never trusted."""
from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.career.geography import normalize, question_country


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def category(question: str) -> str:
    text = normalize(question)
    for kind, pattern in [
        ("authorization", r"right to work|authori[sz].*work|work authori[sz]|legally.*work|eligible to work (?:in|within)\b|work permit"),
        ("sponsorship", r"sponsor|visa support"),
        ("gender", r"\bgender\b|\bsex\b"), ("ethnicity", r"ethnic|\brace\b|racial"),
        ("disability", r"disab"), ("veteran", r"veteran|military status"),
        ("referral", r"referr|hear about|heard about|previously.*appl|worked.*before"),
        ("availability", r"availab|start date|full time|part time|working hours"),
        ("survey", r"prefer|interest|motivat|satisf|rate your|how likely"),
    ]:
        if re.search(pattern, text):
            return kind
    return "unknown"


def classify_scope(question: str, section: str = "") -> str:
    if re.search(r"\b(reference|referee|emergency contact|dependent|spouse|parent|guardian)\b", normalize(section)):
        return "application"
    kind = category(question)
    if kind in {"authorization", "sponsorship"}:
        return "country"
    text = normalize(question)
    intrinsic = re.fullmatch(
        r"(?:(?:what is|what s|please select|please indicate|please specify|select|indicate) )?"
        r"(?:(?:your|the) )?(?:gender(?: identity| status)?|sex|ethnicity|race|racial background|disability(?: status)?|veteran(?: status)?)", text)
    intrinsic = intrinsic or re.fullmatch(r"(?:do you have a disability|are you (?:a |a protected )?veteran|do you identify as .{1,60})", text)
    if kind in {"gender", "ethnicity", "disability", "veteran"} and intrinsic:
        return "profile"
    return "application"


def canonical_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
        return ""
    tracking = {"fbclid", "gclid", "msclkid", "ref", "referrer", "source"}
    query = sorted((k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                   if not k.lower().startswith("utm_") and k.lower() not in tracking)
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", urlencode(query), ""))


def resolve_context(url: str, job: dict, question: str, section: str, profile) -> dict:
    scope = classify_scope(question, section)
    canonical = canonical_url(url)
    parsed = urlsplit(canonical)
    origin = f"{parsed.scheme}://{parsed.netloc}" if canonical else ""
    identity = {key: normalize(str(job.get(key) or "")) for key in ("title", "company", "location", "country", "city")}
    posting = str(job.get("posting_id") or job.get("id") or "").strip()
    identifying = bool(identity["title"] and identity["company"])
    application = fingerprint([origin, posting]) if origin and posting else (
        fingerprint([canonical, identity]) if canonical and identifying else "")
    code = question_country(job, question) if scope == "country" else None
    value = (code or "") if scope == "country" else "profile" if scope == "profile" else application
    facts = ""
    if scope == "country":
        facts = fingerprint([profile.identity.nationality,
                             [f.model_dump() for f in profile.work_authorization if f.usable]])
    elif scope == "profile":
        facts = fingerprint(getattr(profile.self_id, category(question), ""))
    elif category(question) == "availability":
        facts = fingerprint(profile.study_mode)
    return dict(scope_type=scope, scope_value=value, facts=facts,
                context_fingerprint=fingerprint([scope, value, facts, identity if scope == "application" else {}]) if value else "")


def applicable(record: dict, context: dict, multi: bool) -> bool:
    return bool(context["scope_value"] and record.get("scope_type") == context["scope_type"]
                and record.get("scope_value") == context["scope_value"]
                and record.get("cardinality") == ("multi" if multi else "single")
                and record.get("context_fingerprint") == context["context_fingerprint"]
                and record.get("facts", "") == context["facts"])
