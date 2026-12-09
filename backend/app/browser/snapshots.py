"""Private, inert form captures. URLs identify a directory; they are never fetched."""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

BODY_LIMIT = 5_000_000
HTML_LIMIT = 4_800_000


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=4000)
    title: str = Field(default="", max_length=500)
    html: str = Field(min_length=1)

    @model_validator(mode="after")
    def bounded(self):
        hostname(self.url)
        if len(self.html.encode("utf-8")) > HTML_LIMIT:
            raise ValueError("HTML exceeds capture budget")
        return self


def hostname(url: str) -> str:
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        _ = parsed.port  # Also validate the port syntax.
        if (parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password
                or re.search(r"[\s\x00-\x1f\x7f]", url)):
            raise ValueError("expected an HTTP(S) page URL")
        safe = re.sub(r"[^a-z0-9.-]", "", host.lower())[:253]
        if not safe.strip("."):
            raise ValueError("empty capture hostname")
        return safe
    except ValueError as exc:
        raise ValueError("invalid capture URL") from exc


async def read_snapshot(request: Request) -> Snapshot:
    # Do not trust Content-Length (including 0): enforce the limit while streaming, before JSON.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > BODY_LIMIT:
            raise HTTPException(413, "capture request exceeds budget")
        body.extend(chunk)
    try:
        return Snapshot.model_validate_json(bytes(body))
    except (ValidationError, ValueError):
        raise HTTPException(422, "invalid or oversized page capture") from None


def save(data_dir: Path, capture: Snapshot) -> str:
    relative = Path("career") / "form-corpus" / hostname(capture.url)
    filename = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ".html"
    # Directory descriptors plus O_NOFOLLOW keep each path component contained even during races.
    root = Path(data_dir).resolve(strict=True)
    current = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in relative.parts:
            try:
                os.mkdir(part, mode=0o700, dir_fd=current)
            except FileExistsError:
                pass
            following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=current)
            os.close(current)
            current = following
        try:
            fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=current)
        except FileExistsError:
            raise HTTPException(409, "a capture already exists for this host and second") from None
        with os.fdopen(fd, "wb") as stream:
            stream.write(capture.html.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        raise HTTPException(422, "unsafe or unavailable capture directory") from None
    finally:
        os.close(current)
    return (relative / filename).as_posix()
