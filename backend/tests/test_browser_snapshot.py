"""Capture tests use temporary storage only; no services or real private pages."""
import asyncio
from datetime import datetime, timezone
import errno
import json
import os
import re

from fastapi.testclient import TestClient
import pytest
from starlette.requests import Request

from app.browser import audit, snapshots
from tests.test_browser_bridge import setup


def payload(**extra):
    return dict(url="https://Jobs.Example/jobs/123?private=value", title="Private title", html="<html>한글</html>", **extra)


def test_capture_requires_pairing_and_local_host(tmp_path):
    _, client, auth = setup(tmp_path)
    assert client.post("/browser/snapshot", json=payload()).status_code == 401
    assert TestClient(client.app, base_url="http://evil.example").post("/browser/snapshot", headers=auth, json=payload()).status_code == 403


def test_capture_utc_name_collision_permissions_and_private_audit(tmp_path, monkeypatch):
    class Clock:
        @staticmethod
        def now(zone):
            assert zone is timezone.utc
            return datetime(2026, 12, 9, 1, 2, 3, tzinfo=zone)
    monkeypatch.setattr(snapshots, "datetime", Clock)
    settings, client, auth = setup(tmp_path)
    response = client.post("/browser/snapshot", headers=auth, json=payload())
    assert response.status_code == 200
    relative = response.json()["path"]
    assert relative == "career/form-corpus/jobs.example/20261209-010203.html"
    target = settings.data_dir / relative
    assert target.read_text() == "<html>한글</html>"
    assert target.stat().st_mode & 0o777 == 0o600
    assert client.post("/browser/snapshot", headers=auth, json=payload()).status_code == 409
    assert len(list(target.parent.iterdir())) == 1
    event = audit.recent(settings.data_dir)[-1]
    assert set(event) == {"at", "action", "outcome"}
    assert event["action"] == "snapshot" and event["outcome"] == "saved"
    audit.record(settings.data_dir, [dict(action="snapshot", outcome="saved", html="secret", title="secret", url="https://x/?secret", value="secret")])
    assert "secret" not in audit.audit_path(settings.data_dir).read_text()


@pytest.mark.parametrize("url", ["file:///tmp/x", "javascript:alert(1)", "https://", "https://.../x", "https://user:pass@host/", "https://host:bad/x", "https://host/\nsecret"])
def test_capture_rejects_invalid_urls(tmp_path, url):
    _, client, auth = setup(tmp_path)
    data = payload(); data["url"] = url
    assert client.post("/browser/snapshot", headers=auth, json=data).status_code == 422


def test_capture_hostname_sanitization():
    assert snapshots.hostname("https://A_B.Example/path") == "ab.example"
    assert re.fullmatch(r"[a-z0-9.-]+", snapshots.hostname("https://[::1]/"))


@pytest.mark.parametrize("length", [None, "0", "1", "5000001"])
def test_capture_stream_limits_do_not_trust_content_length(tmp_path, length):
    _, client, auth = setup(tmp_path)
    headers = dict(auth)
    if length is not None:
        headers["Content-Length"] = length
    response = client.post("/browser/snapshot", headers=headers,
                           content=iter([b"x" * 2_500_000, b"x" * 2_500_001]))
    assert response.status_code == 413


def test_stream_stops_before_reading_remainder():
    calls = []
    async def receive():
        calls.append(True)
        if len(calls) > 2:
            raise AssertionError("must stop consuming an oversized body")
        return dict(type="http.request", body=b"x" * 2_500_001, more_body=True)
    req = Request(dict(type="http", headers=[], method="POST", path="/browser/snapshot"), receive)
    with pytest.raises(Exception) as failure:
        asyncio.run(snapshots.read_snapshot(req))
    assert failure.value.status_code == 413 and len(calls) == 2


def test_capture_utf8_and_field_limits(tmp_path):
    _, client, auth = setup(tmp_path)
    data = payload(); data["html"] = "한" * (snapshots.HTML_LIMIT // 3)
    assert client.post("/browser/snapshot", headers=auth, json=data).status_code == 200
    data["html"] += "한"
    assert client.post("/browser/snapshot", headers=auth, json=data).status_code == 422
    for field, value in [("title", "x" * 501), ("url", "https://host/" + "x" * 4000), ("html", "")]:
        data = payload(); data[field] = value
        assert client.post("/browser/snapshot", headers=auth, json=data).status_code == 422
    assert client.post("/browser/snapshot", headers=auth, content=b"{").status_code == 422


def test_capture_directory_symlinks_and_races_are_rejected_without_creating_links(tmp_path, monkeypatch):
    # Never create symlinks in this workspace, even in tests. Simulate the kernel's O_NOFOLLOW
    # failure at an existing component and assert every directory open demands that protection.
    settings, client, auth = setup(tmp_path)
    original = os.open
    def reject_link(path, flags, *args, **kwargs):
        assert flags & os.O_NOFOLLOW
        if path == "form-corpus":
            raise OSError(errno.ELOOP, "symlink")
        return original(path, flags, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(snapshots.os, "open", reject_link)
        assert client.post("/browser/snapshot", headers=auth, json=payload()).status_code == 422
    assert not list(settings.data_dir.rglob("*.html"))
