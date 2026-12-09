"""Audit trail of what the extension did in a page (fill, select, check, upload), one JSON per line.

Events record the field (label, key), the outcome and, for uploads, the CV's sha256. They never record
the value written: values come from the profile, and the log should not become a second copy of it.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
from typing import Any

ALLOWED = ("action", "url", "ref", "key", "label", "outcome", "reason", "document", "sha256", "count")
ACTIONS = {"snapshot", "answer", "fill", "select", "check", "upload", "scan", "fill_form", "add_entry", "fill_entry", "update_entry", "remove_entry"}


def audit_path(data_dir: Path) -> Path:
    return Path(data_dir) / "browser" / "audit.jsonl"


def record(data_dir: Path, events: list[dict[str, Any]]) -> int:
    path = audit_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    lines = []
    for event in events:
        if event.get("action") not in ACTIONS:
            continue
        if event.get("action") == "snapshot":
            clean = dict(action="snapshot", outcome="saved" if event.get("outcome") == "saved" else "failed")
            lines.append(json.dumps(dict(at=now, **clean)))
            continue
        if event.get("action") == "answer":
            # No question text, URL queries, choices or model prose in answer audit.
            ref = str(event.get("ref", ""))
            clean = {"action": "answer", "ref": ref if re.fullmatch(r"q[0-9]{1,9}", ref) else ""}
            clean["outcome"] = event.get("outcome") if event.get("outcome") in {"filled", "skipped", "failed"} else "failed"
            clean["reason"] = event.get("reason") if event.get("reason") in {"verified", "user_value", "stale", "cancelled", "readback_mismatch", "no_matching_option", "popup_open", "none"} else "none"
            lines.append(json.dumps(dict(at=now, **clean)))
            continue
        clean = {key: str(event[key])[:500] for key in ALLOWED if event.get(key) not in (None, "")}
        lines.append(json.dumps(dict(at=now, **clean), ensure_ascii=False))
    if lines:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    return len(lines)


def recent(data_dir: Path, limit: int = 100) -> list[dict[str, Any]]:
    path = audit_path(data_dir)
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
    return [json.loads(line) for line in lines if line.strip()]
