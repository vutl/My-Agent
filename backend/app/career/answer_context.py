"""Shared scope derivation for lookups AND confirmations; client scope is never trusted."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.career.geography import normalize, question_country

# Shared limits (the extension uses the same values).
TEXT_MAX = 500           # answer cap for a text/number input
TEXTAREA_MAX = 5000      # answer cap for a textarea; a form limit can lower it, never raise it
HELPER_MAX = 500
PLACEHOLDER_MAX = 300
WHY_MAX = 160
ANSWERED_MAX = 60
FEATURE = "reasoning"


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


THIRD_PARTY = r"\b(references?|referees?|emergency contacts?|dependents?|spouse|parents?|guardian)\b"

_EXCLUDED_CATEGORIES = {"authorization", "sponsorship", "availability", "gender", "ethnicity", "disability", "veteran"}
_EXCLUDED_TEXT = re.compile(
    r"\b(?:pay|pays|paying|paid|payment|payments|purchase\w*|purchasing|buy|buying|fees?|"
    r"reimburs\w*|(?:own|personal|credit|debit) card|out of pocket|"
    r"(?:background|credit) (?:check\w*|screening|investigation)|"
    r"(?:i (?:hereby )?|do you )(?:certify|agree|confirm|consent|acknowledge|attest|declare)|"
    r"(?:consent|agree|attest) to|signature\w*|(?:electronically |digitally )sign|sign (?:here|this|below)|"
    r"relocat\w*|(?:willing|able|open) to mov\w*|"
    r"salary|salaries|wages?|compensation|pay rate|hourly rate|daily rate|"
    r"(?:expected|desired|minimum|your) rate|weekly (?:hours?|hrs?)|(?:hours?|hrs?) (?:(?:a|per|each) )?week(?:ly)?|"
    r"(?:when|what date) (?:can|could|will|would) you (?:start|begin)|"
    r"work (?:visa|eligibility)|employment eligibility)\b"
    r"|\b(?:thanh toan|tra phi|tra tien|mua|hoan tien|the ca nhan|the tin dung|"
    r"kiem tra ly lich|kiem tra tin dung|toi (?:xac nhan|dong y|cam ket)|chu ky|"
    r"gio moi tuan|gio tuan|luong|muc thu lao|chuyen noi o|gioi tinh|chung toc|"
    r"dan toc|khuyet tat|cuu chien binh|giay phep lao dong|bao lanh visa)\b"
    r"|결제|구매|수수료|환급|개인 카드|신용 카드|신원 조회|신용 조회|"
    r"동의합니다|확인합니다|서명|주당.*시간|근무 가능|이주|급여|연봉|시급|"
    r"성별|인종|민족|장애|보훈|취업 비자|취업 허가|비자 지원"
    # Schedules, agreements, screenings and sensitive attributes: never guessed.
    r"|\b(?:weekends?|on call|night shifts?|overnight shifts?|"
    r"accept (?:the |our |this )?(?:\w+ ){0,2}(?:terms|policy|policies|agreement)|nda|non disclosure|"
    r"sign (?:an|the) (?:agreement|contract|nda)|drug (?:test\w*|screen\w*)|"
    r"criminal (?:record|conviction\w*|history|background)|"
    r"date of birth|birth ?date|age|how old|sexual orientation|lgbtq\w*|religio\w*|"
    r"marital|married|children|pregnan\w*|pronouns?|"
    r"driver ?s? licen[cs]e|driving licen[cs]e|own a (?:car|vehicle)|access to a (?:car|vehicle))\b"
    r"|\b(?:ngay sinh|tuoi|ton giao|tinh trang hon nhan|ket hon|mang thai|bang lai xe|"
    r"lam cuoi tuan|ca dem|tien an|tien su)\b"
    r"|생년월일|나이|종교|결혼|임신|운전면허|야간 근무|주말 근무|범죄 경력"
    # Residency and citizenship status, notice period and start timing, pay packages, workplace and schedule
    # arrangements, and age thresholds: only the applicant can state these.
    r"|\b(?:permanent residen\w*|green card|residen(?:cy|ce) (?:status|permit)|immigration status|citizen\w*|"
    r"nationality|national of|visas?|notice period|ctc|"
    r"(?:salary|compensation|pay|remuneration|expected|current|total) package|"
    r"how soon|earliest (?:possible )?(?:start\w*|join\w*|date|availability)|"
    r"(?:when|how soon) (?:can|could|will|would) you (?:join|start|begin|onboard)|"
    r"hybrid (?:work\w*|model|schedule|arrangement|setup|policy|role|position)|onsite|"
    r"on site (?:work\w*|role|position|days?|presence|\d+)|(?:work\w*|be|based) on site|"
    r"work\w* (?:in|from) (?:the |our |an )?office|from (?:the|our) office|return to (?:the )?office|"
    r"in office (?:days?|work\w*|role|position)|days (?:a|per|each) week|commut\w*|"
    r"(?:willing|able|open) to travel|travel (?:requirements?|up to|\d+)|business travel|travel for work|"
    r"overtime|shift work|(?:rotating|day|evening|split|weekend) shifts?|work\w* (?:in )?shifts|"
    r"(?:years|yrs) of age|or older|legal age)\b"
    r"|\b(?:quoc tich|thuong tru|thoi gian bao truoc|bao gio co the bat dau|lam viec tai van phong)\b"
    r"|국적|영주권|시민권|입사 가능|출근 가능|근무 형태|재택|출장|교대 근무|초과 근무"
)

# Commitments hidden in an answer option ("Yes, but I can start within a month"): checked on options only,
# so a stem such as "Were you able to ship models used by customers?" still passes.
_OPTION_ONLY = re.compile(
    r"\b(?:willing|able) to\b.*\b(?:before|by|within)\b|\bbut i (?:can|could|will|am willing)\b|"
    r"\b(?:can|could|will)\b(?: \w+){0,2} (?:start|join|begin|onboard|relocate|move)\b|"
    r"\b(?:start|join|begin|onboard)\w* (?:immediately|right away|asap|within|by|before|in \d+|after)\b")


def _fold(text: str) -> str:
    """Accent-free, punctuation-free form used by every text pattern (VI loses its marks, KO stays composed)."""
    return unicodedata.normalize("NFC", normalize(text or "")).replace("đ", "d")


def _plain(text: str) -> str:
    """Case- and width-folded text with punctuation kept, for patterns that need it."""
    return " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def _parts(q) -> list[str]:
    return [getattr(q, "question", "") or "", getattr(q, "placeholder", "") or "",
            getattr(q, "helper", "") or "", getattr(q, "section", "") or ""]


def field_text(q) -> str:
    """Every visible text that frames a question: stem, placeholder, helper and section."""
    return _fold(" ".join(part for part in _parts(q) if part))


def third_party(q) -> bool:
    return bool(re.search(THIRD_PARTY, _fold(f"{getattr(q, 'section', '')} {getattr(q, 'helper', '') or ''}")))


def excluded_text(question: str, options: list[str], placeholder: str = "", helper: str = "", section: str = "") -> bool:
    """String form of ``excluded(q)`` for stored records; flags never-guess wording anywhere around the field."""
    options = list(options or [])
    if category(question, options) in _EXCLUDED_CATEGORIES:
        return True
    if re.search(THIRD_PARTY, _fold(f"{section} {helper}")):
        return True
    # Category words are broad ("available"), so helpers only go through the explicit text patterns.
    for text in [question, placeholder, section, *options]:
        if text and category(text) in _EXCLUDED_CATEGORIES:
            return True
    for text in [question, placeholder, helper, section, *options]:
        if text and _EXCLUDED_TEXT.search(_fold(text)):
            return True
    return any(_OPTION_ONLY.search(_fold(option)) for option in options)


def excluded(q) -> bool:
    return excluded_text(q.question, list(getattr(q, "options", []) or []), getattr(q, "placeholder", "") or "",
                         getattr(q, "helper", "") or "", getattr(q, "section", "") or "")


_OPEN_PROMPT = re.compile(
    r"\b(?:why|describe|description of|tell us|tell me|explain|summar\w*|cover letter|motivat\w*|"
    r"introduce yourself|what (?:excites|draws|attracts|interests) you|walk us through|share an example|"
    r"give an example|vi sao|tai sao|mo ta|gioi thieu|thu xin viec|ke ve)\b|왜|설명|자기소개|지원 동기")


def stem_text(q) -> str:
    """The question itself and its placeholder: what the field asks, without generic headings or helper notes."""
    return _fold(" ".join(part for part in (getattr(q, "question", "") or "", getattr(q, "placeholder", "") or "") if part))


def long_form(q) -> bool:
    if getattr(q, "input", None) == "textarea":
        return True
    # Single-line fields: only the stem decides ("Portfolio URL" with helper "Tell us where..." stays short).
    return getattr(q, "kind", None) == "text" and bool(_OPEN_PROMPT.search(stem_text(q)))


_POSTING = re.compile(
    r"\b(?:this|the) (?:role|position|job|team|opportunity|posting|company)\b|\b(?:us|our|we)\b|"
    r"\babove\b|\blisted\b|job description|minimum qualifications|preferred qualifications|"
    r"\b(?:vi tri nay|cong viec nay|cong ty chung toi|chung toi)\b|이 (?:직무|포지션|회사)|당사|저희")


def _job_value(job, key: str) -> str:
    if job is None:
        return ""
    value = job.get(key) if isinstance(job, dict) else getattr(job, key, "")
    return str(value or "")


def job_specific(q, job=None) -> bool:
    # Stem and placeholder only: ATS headings ("Apply for this job") and helpers ("we will contact you")
    # frame every question on the page and say nothing about this one.
    text = stem_text(q)
    if _POSTING.search(text):
        return True
    padded = f" {text} "
    for key in ("company", "title"):
        name = _fold(_job_value(job, key))
        if len(name) >= 3 and f" {name} " in padded:
            return True
    return False


_VOLATILE = re.compile(
    r"\byears?\b|\byrs?\b|how long|since when|"
    r"\bcurrent(?:ly)? (?:company|employer|title|role|position|job|salary|location|school)\b|"
    r"\bcurrently (?:employed|enrolled|working|studying)\b|"
    r"\b(?:bao nhieu nam|bao lau|so nam|hien tai|hien dang)\b|몇 년|년차|경력 기간|현재|재직")


def volatile(q) -> bool:
    return bool(_VOLATILE.search(field_text(q)))


def question_eligible(q, job=None) -> bool:
    """May this answer be remembered for the same question on any form? Only for stable, generic facts."""
    return (category(q.question, list(getattr(q, "options", []) or [])) == "unknown" and not third_party(q)
            and not long_form(q) and not job_specific(q, job) and not volatile(q))


_UNSAFE = re.compile(
    r"ignore (?:all )?(?:the )?(?:previous|prior|above) instructions|^\s*system\s*:|disregard .{0,40}instructions|"
    r"\byou are now\b|password|passcode|one[- ]time (?:code|password)|\botp\b|passport (?:number|no\b)|"
    r"social security|\bssn\b|national id (?:number|no\b)|(?:api|access|auth|secret|security) (?:key|token)|"
    r"bank account(?: number)?|card number|\bcvv\b|\bcvc\b")


def unsafe(q) -> bool:
    """Prompt injection or a request for a secret: never sent to the model, never drafted."""
    return any(_UNSAFE.search(_plain(part)) for part in _parts(q) if part)


_ARRANGEMENT = (r"relocat\w*|move|travel\w*|commut\w*|commit\w*|work\w* (?:weekends|nights|overtime|full ?time|"
                r"part ?time|\d+ hours|remotely|onsite|on site|in (?:the |your )?office|from (?:the |your )?office|"
                r"hybrid|in shifts)")
_MONTHS = r"january|february|march|april|may|june|july|august|september|october|november|december"
_TIMING = (r"immediately|right away|asap|as soon as|soon|within|before|on short notice|"
           rf"(?:in|by|from|after) (?:early |mid |late )?(?:\w+ )?(?:days?|weeks?|months?|{_MONTHS})|"
           r"next (?:week|month|year|quarter|semester|term)|after (?:my |i )?(?:graduat\w*|finish\w*|complet\w*)|"
           r"by the end|\d")
_SELF_COMMITMENT = re.compile(
    r"\bi (?:can|could|will|am (?:able|willing|available|happy|open|ready)|would be (?:able|willing|happy|open) to|"
    r"m (?:able|willing|available|happy|open|ready)|ll)\b.*\b(?:start|join\w*|begin|onboard\w*|" + _ARRANGEMENT + r")"
    # Interest forms that still commit to timing or arrangements ("I would love to start immediately").
    r"|\b(?:i would (?:like|love|be glad|be happy)|i d (?:like|love)|i look forward|i hope|"
    r"i (?:am|m) (?:\w+ )?(?:eager|keen|ready|excited|happy|glad) to)\b.*"
    r"(?:\b(?:start\w*|join\w*|begin\w*|onboard\w*)\b.*\b(?:" + _TIMING + r")\b|\b(?:" + _ARRANGEMENT + r")\b)"
    r"|\b(?:start\w*|join\w*|begin\w*|onboard\w*)\b.{0,30}\b(?:immediately|right away|asap|as soon as possible)\b"
    r"|\bas soon as possible\b|\basap\b")
_SENSITIVE_MENTION = re.compile(
    r"\b(?:visa|sponsor\w*|work permit|authori[sz]ed to work|citizen\w*|nationality|national of|salary|"
    r"(?:hourly|daily|day|pay|expected|desired) rate|compensation|notice period|available|"
    r"permanent residen\w*|green card|immigra\w*|refugee|non binary|nonbinary|transgender|genderqueer)\b"
    # Self-identification with a gender, family or status word ("as a woman in engineering").
    r"|\b(?:as|being|i am|i m) (?:a |an )?(?:\w+ ){0,2}(?:woman|women|man|men|female|male|mother|father|parent|mom|dad|"
    r"veteran|resident|national)\b")


def forbidden_claim(text: str) -> bool:
    """Does Aya's own output state something only the applicant may state (pay, schedule, status, attributes)?"""
    folded = _fold(text)
    if not folded:
        return False
    return bool(_EXCLUDED_TEXT.search(folded) or category(text) in _EXCLUDED_CATEGORIES
                or _SELF_COMMITMENT.search(folded) or _SENSITIVE_MENTION.search(folded))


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
