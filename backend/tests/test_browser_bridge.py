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
    for route in ("/browser/answers", "/browser/answers/save"):
        assert client.post(route, json={}).status_code == 401
        rebound = TestClient(client.app, base_url="http://evil.example:7777")
        assert rebound.post(route, json={}, headers=auth).status_code == 403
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


def test_profile_entries_normalise_dates_degrees_and_split_internships(tmp_path):
    from app.browser.entries import entries, month

    assert [month(x) for x in ("Aug 2024", "Sept 2025", "08/2024", "2024-8", "2024", "Present", "soon", "")] == \
        ["2024-08", "2025-09", "2024-08", "2024-08", "2024", "present", "", ""]
    profile = make_profile(
        education=[dict(id="edu-1", school="Alpha University – Beta University (joint program)",
                        degree="Bachelor's Degree, Computer Science (awarded by Beta University)", start="Oct 2022", end="Mar 2026"),
                   dict(id="edu-2", school="Gamma University", degree="Master's Degree", start="Sep 2026", end="Present",
                        expected_end="Aug 2028")],
        experience=[dict(id="job-a", org="Acme Lab", role="Research Engineer", start="Jan 2024", end="Present", bullets=[
                         dict(id="a-1", text="Built a model.", source="cv"),
                         dict(id="a-2", text="Hidden claim.", source="aya", status="suggested")]),
                    dict(id="job-i", org="Gamma", role="AI Engineer Internship · Chatbot", start="Jan 2023", end="May 2023")])
    settings, client, auth = setup(tmp_path)
    save_profile(settings.data_dir, profile)
    data = client.get("/browser/profile-entries", headers=auth).json()
    edu = data["education"][0]
    assert (edu["school_query"], edu["degree_level"], edu["field"], edu["start"], edu["end"]) == \
        ("Alpha University", "Bachelor's degree", "Computer Science", "2022-10", "2026-03")
    assert (data["education"][1]["end"], data["education"][1]["expected_end"]) == ("present", "2028-08")
    assert [job["company"] for job in data["work"]] == ["Acme Lab"] and data["work"][0]["description"] == "- Built a model."
    assert data["internship"][0]["title"] == "AI Engineer Internship" and data["internship"][0]["end"] == "2023-05"
    assert [(item["language"], item["level"]) for item in entries(profile)["language"]] == [("English", "B2"), ("French", "B1")]
    assert entries(profile)["language"][0]["proficiency_candidates"][0] == "Professional working"


def test_answer_routes_accept_the_reasoning_contract_and_reject_unknown_keys(tmp_path):
    _, client, auth = setup(tmp_path)
    question = dict(ref="q1", question="Anything else? (optional)", kind="text", input="textarea", options=[],
                    helper="0/2000", placeholder="Optional", required=False, max_length=2000)
    batch = dict(url="https://jobs.example/apply", job=dict(description="About us"), questions=[question],
                 features=["reasoning"], answered=[dict(question="Earlier question", answer=["[draft]"])])
    for route, body in [("/browser/answers", dict(batch, features=[])), ("/browser/answers/save", dict(
            url=batch["url"], question=question, answer=["Text"], remember="application"))]:
        assert client.post(route, json=body).status_code == 401
        assert client.post(route, json=dict(body, unexpected=True), headers=auth).status_code == 422
    assert client.post("/browser/answers", json=dict(batch, features=[]), headers=auth).json()["answers"][0]["kind"] == "none"
    saved = client.post("/browser/answers/save", headers=auth, json=dict(url=batch["url"], question=question, answer=["Text"],
                                                                         remember="application")).json()
    assert saved == dict(saved=False, applicable=False, reason="no_job_identity")
