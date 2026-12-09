"""Confirmed screening choices only, stored privately with process-safe scoped replacement."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import tempfile

from app.career.answer_context import applicable, fingerprint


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


def lookup(data_dir, question: str, options: list[str], multi: bool, context: dict):
    with _locked(data_dir) as target:
        records = _read(target)["records"].get(key(question, options), [])
    if isinstance(records, dict):
        records = [records]
    for record in reversed(records):
        answer = record.get("answer")
        if applicable(record, context, multi) and valid_choice(answer, options, multi):
            return answer, "saved"
    if (records and not context["scope_value"]) or any(not r.get("scope_type") or not r.get("scope_value") for r in records):
        return None, "confirmation_required"
    return None, "miss"


def valid_choice(answer, options, multi):
    if not options:
        return (isinstance(answer, list) and len(answer) == 1 and not multi
                and isinstance(answer[0], str) and bool(answer[0].strip()) and len(answer[0]) <= 500)
    return (isinstance(answer, list) and bool(answer) and all(isinstance(x, str) and x in options for x in answer)
            and len(set(answer)) == len(answer) and (multi or len(answer) == 1))


def save(data_dir, question: str, options: list[str], multi: bool, context: dict, answer: list[str]):
    if not valid_choice(answer, options, multi):
        raise ValueError("answer must contain exact available choices with the correct cardinality")
    record = dict(answer=answer, cardinality="multi" if multi else "single", **context,
                  confirmed_at=datetime.now(timezone.utc).isoformat())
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
