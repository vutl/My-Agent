"""Confirmed screening choices only, stored privately with process-safe scoped replacement."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile

from types import SimpleNamespace

from app.career.answer_context import (
    HELPER_MAX, PLACEHOLDER_MAX, TEXT_MAX, THIRD_PARTY, applicable, category, excluded_text, fingerprint, job_specific,
    long_form, question_eligible, volatile,
)
from app.career.geography import normalize

_STOPWORDS = set(normalize(
    "a an the do does did is are am be been you your yours i my me we our it this that "
    "have has had of to for in on at with by and or what which please "
    "bạn của tôi mình chúng một những các là và với xin vui lòng nào gì "
    "당신 귀하 본인 제 저 은 는 이 가 을 를 의 에 와 과 및 무엇 어느"
).split())
_ASIDE = re.compile(r"\([^()]*\)")


def key(question: str, options: list[str]) -> str:
    return fingerprint([" ".join(question.casefold().split()), sorted(options)])


def path(data_dir: Path) -> Path:
    return Path(data_dir) / "career" / "answers.json"


@contextmanager
def _locked(data_dir):
    target = path(data_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target.with_suffix(".lock"), os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield target
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _read(target):
    if not target.exists():
        return {"version": 2, "records": {}}
    data = json.loads(target.read_text(encoding="utf-8"))
    version = data.get("version", 1)
    raw = data.get("records", data)
    records = {}
    for signature, value in raw.items():
        if isinstance(value, dict):
            value = [value]
        elif isinstance(value, str) or (isinstance(value, list) and value and isinstance(value[0], str)):
            value = [{"answer": value if isinstance(value, list) else [value]}]
        if not isinstance(value, list):
            continue
        items = [dict(item) for item in value if isinstance(item, dict)]
        if version != 2:
            for item in items:
                item.update(scope_type="", scope_value="", context_fingerprint="")
        records[signature] = items
    return {"version": version, "records": records}


def lookup(data_dir, question: str, options: list[str], multi: bool, context: dict, *, text_max: int = TEXT_MAX):
    with _locked(data_dir) as target:
        records = _read(target)["records"].get(key(question, options), [])
    if isinstance(records, dict):
        records = [records]
    for record in reversed(records):
        answer = record.get("answer")
        if applicable(record, context, multi) and valid_choice(answer, options, multi, text_max=text_max):
            return answer, "saved"
    # A long-form draft saved for one job says nothing about another job: it never blocks the question.
    # Question-scope records never match an application context either (questions that became ineligible,
    # e.g. volatile ones saved before S3f); they must not block a page the user cannot save on.
    records = [r for r in records if not r.get("long_form")
               and not (r.get("scope_type") == "question" and context.get("scope_type") != "question")]
    if (records and not context["scope_value"]) or any(not r.get("scope_type") or not r.get("scope_value") for r in records):
        return None, "confirmation_required"
    return None, "miss"


def valid_choice(answer, options, multi, *, text_max: int = TEXT_MAX):
    if not options:
        return (isinstance(answer, list) and len(answer) == 1 and not multi
                and isinstance(answer[0], str) and bool(answer[0].strip()) and len(answer[0]) <= text_max)
    return (isinstance(answer, list) and bool(answer) and all(isinstance(x, str) and x in options for x in answer)
            and len(set(answer)) == len(answer) and (multi or len(answer) == 1))


def _as_question(record: dict):
    options = record.get("options") or []
    return SimpleNamespace(question=record.get("question", ""), options=options, section=record.get("section", ""),
                           placeholder=record.get("placeholder", ""), helper=record.get("helper", ""),
                           kind="choice" if options else "text", input=record.get("input") or (None if options else "text"))


def _tokens(question: str) -> set[str]:
    while _ASIDE.search(question):
        question = _ASIDE.sub(" ", question)
    return set(normalize(question).replace("đ", "d").split()) - _STOPWORDS


def _reusable_records(data_dir):
    with _locked(data_dir) as target:
        data = _read(target)
    if data["version"] != 2:
        return
    for rows in data["records"].values():
        for record in rows:
            question, options = record.get("question"), record.get("options")
            if not (isinstance(question, str) and question.strip() and isinstance(options, list)
                    and all(isinstance(option, str) for option in options)
                    and record.get("cardinality") in {"single", "multi"}
                    and valid_choice(record.get("answer"), options, record["cardinality"] == "multi")):
                continue
            shape = _as_question(record)
            if (re.search(THIRD_PARTY, normalize(f"{record.get('section', '')} {record.get('helper', '')}"))
                    # A referral confirmation describes the original application or employer.
                    or category(question) == "referral"
                    or record.get("excluded") or excluded_text(question, options, shape.placeholder, shape.helper, shape.section)
                    # Drafts, job-specific and time-dependent answers belong to one application only.
                    or record.get("long_form") or record.get("scope_type") == "application"
                    or long_form(shape) or job_specific(shape) or volatile(shape)):
                continue
            yield record


def similar(data_dir, q, job=None) -> list[dict]:
    tokens = _tokens(q.question)
    options = list(q.options or [])
    if not tokens or excluded_text(q.question, options, getattr(q, "placeholder", ""), getattr(q, "helper", ""),
                                   getattr(q, "section", "")) or not question_eligible(q, job):
        return []
    matches = []
    for record in _reusable_records(data_dir):
        if bool(record["options"]) != (q.kind == "choice") or record["cardinality"] != ("multi" if q.multi else "single"):
            continue
        other = _tokens(record["question"])
        score = len(tokens & other) / len(tokens | other)
        if score >= 0.6:
            matches.append((score, record))
    matches.sort(key=lambda match: (match[0], match[1].get("confirmed_at", "")), reverse=True)
    return [record for _, record in matches[:3]]


def evidence_pairs(data_dir) -> list[dict]:
    records = sorted(_reusable_records(data_dir), key=lambda record: record.get("confirmed_at", ""), reverse=True)
    return [dict(question=record["question"], answer=record["answer"]) for record in records[:30]]


def save(data_dir, question: str, options: list[str], multi: bool, context: dict, answer: list[str], *, section: str = "",
         placeholder: str = "", helper: str = "", text_max: int = TEXT_MAX, long_form: bool = False, input: str | None = None):
    if not valid_choice(answer, options, multi, text_max=text_max):
        raise ValueError("answer must contain exact available choices with the correct cardinality")
    placeholder, helper = placeholder[:PLACEHOLDER_MAX], helper[:HELPER_MAX]
    record = dict(question=question[:500], options=options, section=section, placeholder=placeholder, helper=helper,
                  excluded=excluded_text(question, options, placeholder, helper, section), answer=answer,
                  cardinality="multi" if multi else "single", **context,
                  confirmed_at=datetime.now(timezone.utc).isoformat())
    if long_form:
        record["long_form"] = True
    if input:
        record["input"] = input
    with _locked(data_dir) as target:
        data = _read(target)
        records = data["records"].get(key(question, options), [])
        if isinstance(records, dict):
            records = [records]
        records = [r for r in records if (r.get("scope_type"), r.get("scope_value")) !=
                   (context["scope_type"], context["scope_value"])]
        records.append(record)
        data["records"][key(question, options)] = records
        data["version"] = 2
        fd, temporary = tempfile.mkstemp(dir=target.parent, prefix=".answers-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, target)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return record
