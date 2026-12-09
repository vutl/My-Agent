"""Shared scope derivation for lookups AND confirmations; client scope is never trusted."""
from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.career.geography import normalize, question_country


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def category(question: str, options: list[str] | None = None) -> str:
    text = normalize(question)
    for kind, pattern in [
        ("authorization", r"right to work|authori[sz].*work|work authori[sz]|legally.*work|eligible to work (?:in|within)\b|work permit"),
        ("sponsorship", r"sponsor|visa support"),
        ("gender", r"\bgender\b|\bsex\b"), ("ethnicity", r"ethnic|\brace\b|racial"),
        ("disability", r"disab"), ("veteran", r"veteran|military status"),
        ("referral", r"referr|hear about|heard about|previously.*appl|worked.*before"),
        ("availability", r"availab|start date|full time|part time|working hours|hours? (?:per|a|each) week|hours? week|hours? weekly"),
        ("survey", r"prefer|interest|motivat|satisf|rate your|how likely"),
    ]:
        if re.search(pattern, text):
            return kind
    scale = {normalize(option) for option in options or []}
    agreement = {"strongly disagree", "disagree", "somewhat disagree", "neither agree nor disagree",
                 "neutral", "somewhat agree", "agree", "strongly agree"}
    # An agreement scale alone says nothing about whether the statement is subjective.
    # Limit this path to perceptions of the posting/recruitment experience, never applicant facts.
    experience = r"(?:job (?:post|posting|description|advertisement)|recruitment (?:process|experience))"
    perception = rf"^(?:(?:the |this )?{experience} (?:gave|gives|provided|provides|is|was|seems|felt)|i (?:found|find|feel|think) (?:that )?(?:the |this )?{experience})\b"
    if (scale and scale <= agreement and scale & {"strongly disagree", "disagree", "somewhat disagree"}
            and scale & {"strongly agree", "agree", "somewhat agree"}
            and re.search(perception, text)
            and re.search(r"\b(clear|clarity|enough information|informative|helpful|understand|good fit|satisfied)\b", text)):
        return "survey"
    return "unknown"


THIRD_PARTY = r"\b(reference|referee|emergency contact|dependent|spouse|parent|guardian)\b"


def question_eligible(question: str, options: list[str], section: str = "") -> bool:
    return category(question, options) == "unknown" and not re.search(THIRD_PARTY, normalize(section))


def classify_scope(question: str, section: str = "") -> str:
    if re.search(THIRD_PARTY, normalize(section)):
        return "application"
    kind = category(question)
    if kind in {"authorization", "sponsorship"}:
        return "country"
    text = normalize(question)
    intrinsic = re.fullmatch(
        r"(?:(?:what is|what s|please select|please indicate|please specify|select|indicate) )?"
        r"(?:(?:your|the) )?(?:gender(?: identity| status)?|sex|ethnicity|race|racial background|disability(?: status)?|veteran(?: status)?)", text)
    intrinsic = intrinsic or re.fullmatch(r"(?:do you have a disability|are you (?:a |a protected )?veteran|do you identify as .{1,60})", text)
    intrinsic = intrinsic or re.fullmatch(
        r"(?:(?:what|which) (?:(?:term|option|answer|description)(?: of the following)?|of the following)(?: best)? describes|how do you describe) your "
        r"(?:gender(?: identity)?|ethnicity|race|racial background|disability(?: status)?|veteran(?: status)?)", text)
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


def identifying_url(url: str) -> bool:
    parsed = urlsplit(url)
    keys = {"job", "jobid", "job_id", "posting", "posting_id", "position", "position_id", "requisition_id", "gh_jid"}
    if any(k.casefold() in keys and v.strip() for k, v in parse_qsl(parsed.query)):
        return True
    parts = [p.casefold() for p in parsed.path.split("/") if p]
    resources = {"jobs", "job", "positions", "position", "postings", "vacancies", "resume", "applications"}
    generic = resources | {"apply", "application", "new", "search", "detail", "details", "index"}
    return any(part in resources and any(p not in generic for p in parts[i + 1:])
               for i, part in enumerate(parts))


def resolve_context(url: str, job: dict, question: str, section: str, profile) -> dict:
    scope = classify_scope(question, section)
    canonical = canonical_url(url)
    parsed = urlsplit(canonical)
    origin = f"{parsed.scheme}://{parsed.netloc}" if canonical else ""
    identity = {key: normalize(str(job.get(key) or "")) for key in ("title", "company", "location", "country", "city")}
    posting = str(job.get("posting_id") or job.get("id") or "").strip()
    identifying = bool(identity["title"] and identity["company"])
    if not posting and not identifying and identity["title"] and normalize(str(job.get("text") or "")) and identifying_url(canonical):
        # Fallback pages supply title + visible text, with no company or structured posting ID.
        # Keep that context in the fingerprint so a reused URL cannot silently change jobs.
        identity["text"] = normalize(str(job["text"]))
        identifying = True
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


def question_context(signature: str) -> dict:
    """Exact unclassified question confirmation; existing application records keep their scope."""
    return dict(scope_type="question", scope_value=signature, facts="",
                context_fingerprint=fingerprint(["question", signature]))


def applicable(record: dict, context: dict, multi: bool) -> bool:
    return bool(context["scope_value"] and record.get("scope_type") == context["scope_type"]
                and record.get("scope_value") == context["scope_value"]
                and record.get("cardinality") == ("multi" if multi else "single")
                and record.get("context_fingerprint") == context["context_fingerprint"]
                and record.get("facts", "") == context["facts"])
