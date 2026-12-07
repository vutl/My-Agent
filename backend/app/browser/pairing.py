"""Pairing token between the local backend and the browser extension.

The local API has no user auth (it trusts CORS). Profile values and CVs are personal data, so the
browser endpoints need more: a random token created here, entered once in the extension and sent as
``Authorization: Bearer <token>``. The Host header must also name this machine, which stops DNS
rebinding (a web page whose domain resolves to 127.0.0.1 sends its own domain as Host).

Print the token (create it on first use)::

    cd backend && .venv/bin/python -m app.browser.pairing [--rotate]
"""

from __future__ import annotations

from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import secrets
import sys

from fastapi import HTTPException, Request

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


def token_path(data_dir: Path) -> Path:
    return Path(data_dir) / "browser" / "pairing.json"


def load_token(data_dir: Path) -> str | None:
    path = token_path(data_dir)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8")).get("token") or None


def create_token(data_dir: Path) -> str:
    path = token_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(dict(token=token, created_at=datetime.now(timezone.utc).isoformat()), handle)
    os.chmod(path, 0o600)
    return token


def ensure_token(data_dir: Path, *, rotate: bool = False) -> str:
    token = None if rotate else load_token(data_dir)
    return token or create_token(data_dir)


def host_is_local(host_header: str) -> bool:
    host = (host_header or "").strip().lower()
    if host.startswith("["):
        host = host.split("]")[0] + "]"
    elif host.count(":") == 1:
        host = host.split(":")[0]
    return host in LOCAL_HOSTS


def check(request: Request, data_dir: Path) -> None:
    """Raise 401/403 unless the request is local and carries the pairing token."""
    if not host_is_local(request.headers.get("host", "")):
        raise HTTPException(status_code=403, detail="browser bridge answers only local requests")
    expected = load_token(data_dir)
    sent = request.headers.get("authorization", "")
    sent = sent[7:].strip() if sent.lower().startswith("bearer ") else ""
    if not expected or not sent or not hmac.compare_digest(sent.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="pair the extension first (python -m app.browser.pairing)")


def main(argv: list[str]) -> int:
    from app.core.config import get_settings

    token = ensure_token(get_settings().data_dir, rotate="--rotate" in argv)
    print(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
