import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.browser import router
from app.browser import audit, pairing
from app.browser.values import KEYS, all_values, values_for
from app.career.profile import save_profile
from app.core.config import get_settings
from tests.test_career import make_profile

KEYS_JSON = Path(__file__).resolve().parents[2] / "apps" / "browser-extension" / "src" / "keys.json"


def setup(tmp_path, **identity):
    settings = SimpleNamespace(data_dir=tmp_path / "data", assistant_workspace=tmp_path / "workspace")
    profile = make_profile()
    profile.identity = profile.identity.model_copy(update=identity)
    profile.contact.city, profile.contact.country = "Seoul", "South Korea"
    save_profile(settings.data_dir, profile)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_settings] = lambda: settings
    token = pairing.ensure_token(settings.data_dir)
    client = TestClient(app, base_url="http://127.0.0.1:7777")
    return settings, client, {"Authorization": f"Bearer {token}"}


def test_every_route_needs_the_token_and_a_local_host(tmp_path):
    settings, client, auth = setup(tmp_path)
    assert client.get("/browser/ping").status_code == 401
    assert client.get("/browser/ping", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/browser/profile-values?keys=email").status_code == 401
    assert client.post("/browser/audit", json={"events": []}).status_code == 401
    assert client.get("/browser/ping", headers=auth).json()["ok"] is True
    # DNS rebinding: a page on evil.example resolving to 127.0.0.1 sends its own Host.
    rebound = TestClient(client.app, base_url="http://evil.example:7777")
    assert rebound.get("/browser/ping", headers=auth).status_code == 403
    path = pairing.token_path(settings.data_dir)
    assert path.stat().st_mode & 0o077 == 0
    old = pairing.load_token(settings.data_dir)
    assert pairing.ensure_token(settings.data_dir) == old and pairing.ensure_token(settings.data_dir, rotate=True) != old


def test_profile_values_return_only_the_keys_asked_for_and_never_guess_name_order(tmp_path):
    _, client, auth = setup(tmp_path)
    values = client.get("/browser/profile-values?keys=email,city,location,first_name,bogus", headers=auth).json()["values"]
    assert values == {"email": "alex@example.com", "city": "Seoul", "location": "Seoul, South Korea"}
    assert all_values(make_profile(identity=dict(name="Example Sam Alex", first_name="Alex", middle_name="Sam", last_name="Example")))["given_name"] == "Sam Alex"
    parts = all_values(make_profile(identity=dict(name="Example Sam Alex", first_name="Alex", middle_name="Sam", last_name="Example",
                                                  native_name="Êxample Sam Alêx")))
    assert parts["full_name"] == "Alex Sam Example" and parts["full_name_vi"] == "Êxample Sam Alêx"
    # The fixture's GitHub link points at example.com, so there is no github value to give.
    assert values_for(make_profile(), ["current_company", "current_title", "school", "github"]) == {
        "current_company": "Acme Lab", "current_title": "Research Engineer", "school": "Example University"}


def test_extension_and_backend_share_one_key_list():
    assert json.loads(KEYS_JSON.read_text()) == list(KEYS)


def test_documents_serve_master_and_tailored_cvs_by_id_only(tmp_path):
    settings, client, auth = setup(tmp_path)
    master = Path(settings.assistant_workspace) / "career" / "master" / "resume.pdf"
    master.parent.mkdir(parents=True)
    master.write_bytes(b"%PDF master")
    job = Path(settings.assistant_workspace) / "career" / "applications" / "gamma--engineer" / "20261207-100000"
    job.mkdir(parents=True)
    (job / "resume.pdf").write_bytes(b"%PDF tailored")
    (job / "meta.json").write_text(json.dumps(dict(job=dict(analysis=dict(title="Engineer", company="Gamma")),
                                                   pdf_sha256=hashlib.sha256(b"%PDF tailored").hexdigest())))
    documents = client.get("/browser/documents", headers=auth).json()["documents"]
    assert [d["id"] for d in documents] == ["master", "gamma--engineer/20261207-100000"]
    response = client.get("/browser/document", params={"id": "gamma--engineer/20261207-100000"}, headers=auth)
    assert response.content == b"%PDF tailored"
    assert response.headers["x-aya-sha256"] == hashlib.sha256(b"%PDF tailored").hexdigest()
    assert response.headers["x-aya-filename"] == "Alex_Example_CV.pdf"
    assert client.get("/browser/document", params={"id": "master"}, headers=auth).content == b"%PDF master"
    for bad in ("../../data/career/profile.json", "gamma--engineer", "x/../../y", "a/b/c"):
        assert client.get("/browser/document", params={"id": bad}, headers=auth).status_code == 404


def test_audit_keeps_known_fields_only_and_never_values(tmp_path):
    settings, client, auth = setup(tmp_path)
    events = [dict(action="fill", url="https://jobs.example/apply", ref="f1", key="email", label="Email",
                   outcome="filled", value="alex@example.com"),
              dict(action="upload", key="resume", outcome="filled", sha256="ab" * 32, document="master"),
              dict(action="rm -rf", key="x")]
    assert client.post("/browser/audit", json={"events": events}, headers=auth).json() == {"recorded": 2}
    stored = client.get("/browser/audit", headers=auth).json()["events"]
    assert [e["action"] for e in stored] == ["fill", "upload"] and "value" not in stored[0]
    assert "alex@example.com" not in audit.audit_path(settings.data_dir).read_text()
    assert audit.audit_path(settings.data_dir).stat().st_mode & 0o077 == 0
