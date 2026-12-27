import asyncio
import json

import pytest

from app.agents.research_synthesis import SynthesisBudgetExceeded
from app.core.config import Settings
from app.db.sqlite import init_db
from app.services.research import ResearchStore, start_research
from app.services.research_reporting import build_report


@pytest.fixture
def env(tmp_path):
    settings = Settings(data_dir=tmp_path / "runtime", assistant_workspace=tmp_path / "workspace")
    init_db(settings.sqlite_db_path)
    tid = start_research(question="How should we choose a pump?", settings=settings)
    store = ResearchStore(settings.sqlite_db_path, settings.data_dir)
    store.update(tid, language="en", stop_reason="budget")
    store.replace_subquestions(tid, [dict(text="Power use in cold weather")])
    source = store.source(tid, dict(url="https://example.org/pump", title="Pump manual"))
    source = store.mark_source(source["id"], text="Pump A used 42 watts in cold weather. " * 10)
    store.add_card(tid, store.subquestions(tid)[0]["id"], source["id"], 1, dict(
        claim="Power measurement", quote="Pump A used 42 watts in cold weather.", numbers=[],
        locator="Table 3", stance="supports", confidence="high"))
    store.checkpoint(store.subquestions(tid)[0]["id"], status="covered")
    return settings, tid, store


def invoke(env, callback, **changes):
    settings, tid, store = env
    return asyncio.run(build_report(task_id=tid, store=store, workspace=settings.assistant_workspace,
        model_policy=changes.get("policy", dict(model="approved-lead", temperature=0)), max_sections=changes.get("sections", 2),
        call=callback, check=changes.get("check", lambda: None)))


class Model:
    def __init__(self):
        self.calls = []

    async def __call__(self, role, data, schema):
        self.calls.append(role)
        if role == "report_outline":
            return dict(sections=[dict(title="Power requirements", card_ids=[data["evidence"][0]["id"]])])
        if role in {"report_section", "report_overview"}:
            return dict(blocks=[dict(text="Pump A used 42 watts in cold weather." if role == "report_section" else
                "A cold-weather requirement should be considered when choosing a pump.",
                kind="finding" if role == "report_section" else "inference", card_ids=[data["evidence"][0]["id"]])], tables=[])
        if role == "report_verify":
            return dict(verdicts=[dict(id=x["id"], supported=True, reason="Quote supports it") for x in data["items"]])
        raise AssertionError(role)


def test_real_store_pipeline_exports_pair_and_resumes_without_paid_calls(env):
    model = Model()
    report = invoke(env, model)
    assert report.status == "verified" and "42 watts" in report.text
    assert report.files.report.exists() and report.files.evidence.exists()
    assert report.sources[0]["id"] == "W1" and report.used_card_ids
    calls = list(model.calls)
    assert invoke(env, model).text == report.text and model.calls == calls
    manifest = json.loads(report.files.manifest.read_text())
    assert manifest["status"] == "verified" and manifest["provenance"]["model"] == "approved-lead"
    assert manifest["provenance"]["used_card_ids"] == sorted(report.used_card_ids)
    assert "cold weather" in report.evidence


def test_exhausted_outline_budget_exports_only_explicit_partial(env):
    async def no_budget(*args):
        raise SynthesisBudgetExceeded
    report = invoke(env, no_budget)
    assert report.status == "interim" and report.sources
    assert "Interim report" in report.text and "synthesis and support review are incomplete" in report.text
    assert "42 watts" in report.evidence  # retained evidence is available for audit


def test_zero_section_allowance_never_dispatches_a_model_call(env):
    model = Model()
    report = invoke(env, model, sections=0)
    assert report.status == "interim" and not model.calls


def test_cancel_never_exports_or_makes_model_calls(env):
    model = Model()
    def cancelled():
        raise asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        invoke(env, model, check=cancelled)
    assert not model.calls and not env[0].assistant_workspace.exists()


def test_budget_after_completed_section_retains_only_reviewed_work(env):
    model = Model()
    async def limited(role, data, schema):
        if role == "report_overview":
            raise SynthesisBudgetExceeded
        return await model(role, data, schema)
    report = invoke(env, limited)
    assert report.status == "partial" and "42 watts" in report.text
    assert report.rejected == [dict(id="report", reason="reserved_synthesis_budget_exhausted")]


def test_partial_export_does_not_block_successful_resume(env):
    model = Model()
    async def limited(role, data, schema):
        if role == "report_overview":
            raise SynthesisBudgetExceeded
        return await model(role, data, schema)
    partial = invoke(env, limited)
    old_text = partial.files.report.read_text()
    completed_calls = list(model.calls)
    finished = invoke(env, model)
    assert partial.status == "partial" and finished.status == "verified"
    assert partial.files.report != finished.files.report
    assert partial.files.report.read_text() == old_text
    assert model.calls == completed_calls + ["report_overview", "report_verify"]
    assert invoke(env, model).files == finished.files


@pytest.mark.parametrize("null_role", ["report_outline", "report_section", "report_verify", "report_overview"])
def test_null_completed_response_is_cached_not_repeated(env, null_role):
    model, calls = Model(), []
    async def nullable(role, data, schema):
        calls.append(role)
        return None if role == null_role else await model(role, data, schema)
    first = invoke(env, nullable)
    previous = list(calls)
    second = invoke(env, nullable)
    # A null outline falls back to one section per research question; other null steps leave gaps.
    expected = {"report_overview": "partial", "report_outline": "verified"}.get(null_role, "interim")
    assert first.status == second.status == expected and calls == previous


def test_malformed_model_output_is_visible_partial_not_a_fallback(env):
    calls = []
    async def bad(role, data, schema):
        calls.append(role)
        return dict(sections=[dict(title="Invented evidence", card_ids=["invented"])])
    report = invoke(env, bad)
    # The outline is repaired (the section citing an invented card is dropped), the writers return
    # nothing usable, so the report is visibly incomplete; nothing invented reaches it.
    assert report.status in {"partial", "interim"} and calls[0] == "report_outline" and len(calls) > 1
    assert "Invented evidence" not in report.text


def test_supported_prose_cannot_hide_an_unanswered_research_question(env):
    env[2].checkpoint(env[2].subquestions(env[1])[0]["id"], status="exhausted")
    report = invoke(env, Model())
    assert report.status == "partial"
    # Answered by reviewed prose, but collection did not finish it: flagged as provisional, not hidden.
    flagged = report.text.split("two independent sources answered these directly")[1]
    assert "Power use in cold weather" in flagged.split("\n\n## ")[0]
    assert "Research questions without reviewed evidence" not in report.text


@pytest.mark.parametrize("bad_role,bad_value", [
    ("report_section", dict(blocks=[dict(text="Must not be published.", kind=[], card_ids=["placeholder"])], tables=[])),
    ("report_verify", dict(verdicts=[dict(id=[], supported=True, reason="malformed")])),
])
def test_malformed_json_replays_as_controlled_partial(env, bad_role, bad_value):
    model, calls = Model(), []
    async def malformed(role, data, schema):
        calls.append(role)
        if role == bad_role:
            if role == "report_section":
                bad_value["blocks"][0]["card_ids"] = [data["evidence"][0]["id"]]
            return bad_value
        return await model(role, data, schema)
    report = invoke(env, malformed)
    assert report.status == "interim" and "Must not be published" not in report.text
    completed = list(calls)
    assert invoke(env, malformed).status == "interim" and calls == completed


@pytest.mark.parametrize("identity", [["question"], {"id": "question"}, "no-such-question"])
def test_invalid_outline_question_is_repaired_not_fatal(env, identity):
    # Validation run 84bad74a: one unknown card id among 120 in the outline turned a 66-source
    # report into an interim list of quotes.
    calls, model = [], Model()
    async def malformed(role, data, schema):
        calls.append(role)
        if role == "report_outline":
            return dict(sections=[dict(title="Power requirements", subq_id=identity,
                                       card_ids=[data["evidence"][0]["id"], "mistyped-card-id"])])
        return await model(role, data, schema)
    first = invoke(env, malformed)
    assert first.status == "verified" and first.coverage["outline_repairs"] >= 1
    assert "Interim report" not in first.text and "Pump A used 42 watts in cold weather." in first.text
    previous = list(calls)
    second = invoke(env, malformed)
    assert second.text == first.text and second.files == first.files and calls == previous


def test_interim_uses_canonical_cards_and_merged_question_associations(env):
    from app.agents.research_synthesis import inventory
    _, tid, store = env
    original = store.cards(tid)[0]
    store.add_subquestion(tid, dict(text="Operating conditions and power use"), "expansion", 1)
    extra = store.subquestions(tid)[1]
    store.add_card(tid, extra["id"], original["source_id"], 1,
                   {**original, "quote": original["quote"].replace(" ", "  ")})
    assert len(store.cards(tid)) == 2
    canonical = inventory(store.cards(tid))
    assert len(canonical) == 1
    report = invoke(env, Model(), sections=0)
    assert report.status == "interim" and "Interim report" in report.text
    assert "synthesis and support review are incomplete" in report.text
    assert "Operating conditions and power use" in report.text and report.text.count("42 watts") == 2
    assert report.used_card_ids == set(canonical)
    assert "[W1]" in report.text and "https://example.org/pump" in report.evidence
    assert invoke(env, Model(), sections=0).files == report.files


def test_service_publication_rejection_removes_staging(env):
    settings, tid, store = env
    def reject(prepared, report):
        assert prepared.staging.is_dir() and not prepared.files.report.exists()
        raise asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(build_report(task_id=tid, store=store, workspace=settings.assistant_workspace,
            model_policy=dict(model="approved-lead"), max_sections=2, call=Model(), check=lambda: None, publish=reject))
    assert not list(settings.assistant_workspace.rglob("manifest.json"))
    assert not list(settings.assistant_workspace.rglob(".research-report-*"))


def test_retained_asset_metadata_identifies_promoted_used_assets(env):
    from pathlib import Path
    from app.db.sqlite import connect
    settings, tid, store = env
    card = store.cards(tid)[0]
    source = store.get_source(card["source_id"])
    folder = store.source_folder(source)
    folder.mkdir(parents=True, exist_ok=True)
    image = folder / "diagram.png"
    image.write_bytes(b"offline diagram bytes")
    asset = store.add_asset(source, "revision", dict(page_number=1, bbox=[1, 2, 3, 4],
        caption="Architecture", image_path=str(image), metadata=dict(quality_status="accepted")))
    with connect(store.db_path) as connection:
        connection.execute("UPDATE research_cards SET provenance_json=? WHERE id=?",
            (json.dumps([dict(origin="native_caption", page=1, asset_id=asset["id"])]), card["id"]))
    report = invoke(env, Model())
    assert report.retained_asset_ids == {asset["id"]}
    assert f"/research/{tid}/assets/{asset['id']}" in report.text
    portable = report.files.report.read_text()
    assert "](assets/" in portable and "](/research/" not in portable
    assert json.loads(report.files.manifest.read_text())["provenance"]["retained_asset_ids"] == [asset["id"]]
    assert Path(store.assets(tid)[0]["retained_path"]).is_file()


def test_build_report_formula_preservation_payload_and_resume(env, monkeypatch):
    from app.db.sqlite import connect
    from app.services import research_report_files
    from app.agents.research_report_math import typst_string
    settings, tid, store = env
    formula = r"$a < b$ and $$x_1 = \frac{a}{b}$$"
    with connect(store.db_path) as connection:
        connection.execute("UPDATE research_cards SET quote=? WHERE task_id=?", (formula, tid))
    calls = []
    async def model(role, data, schema):
        calls.append(role)
        if role in {"report_section", "report_overview"}:
            return dict(blocks=[dict(text=formula, kind="finding", card_ids=[data["evidence"][0]["id"]])], tables=[])
        return await Model()(role, data, schema)
    report = invoke(env, model)
    assert report.status == "verified" and formula in report.text and formula in report.files.report.read_text()
    assert '#mitex(' + typst_string(r'x_1 = \frac{a}{b}') + ')' in report.files.typst.read_text()
    payload = report.answer_payload("budget")
    assert payload["pdf_status"] == "available" and payload["pdf_reason"] is None
    assert payload["exports"]["typst"] == str(report.files.typst) and payload["exports"]["pdf"] == str(report.files.pdf)
    previous = list(calls)
    def forbidden(**kwargs):
        raise AssertionError("Compiler repeated on immutable resume")
    monkeypatch.setattr(research_report_files, "compile_report", forbidden)
    assert invoke(env, model).files == report.files and calls == previous


def test_pdf_unavailability_does_not_change_verification(env, monkeypatch):
    from app.services import research_report_files
    from app.services.research_report_pdf import PDFOutcome
    def unavailable(*, staging, typst, **kwargs):
        (staging / "report.typ").write_text(typst)
        return PDFOutcome("unavailable", "missing_binary")
    monkeypatch.setattr(research_report_files, "compile_report", unavailable)
    report = invoke(env, Model())
    payload = report.answer_payload("budget")
    assert report.status == "verified" and payload["pdf_status"] == "unavailable"
    assert payload["pdf_reason"] == "missing_binary" and payload["exports"]["pdf"] is None
    assert report.files.report.exists() and report.files.typst.exists()


@pytest.mark.parametrize("formula", [r"$|x|$ and $a<b \land c>d$", "$$|x_1| < y\n+ z$$"])
def test_build_report_table_markdown_fallback_renders_in_app(env, monkeypatch, formula):
    from app.db.sqlite import connect
    from app.services import research_report_files
    from app.services.research_report_pdf import PDFOutcome
    from app.agents.research_report_math import scan
    from test_research_report_typst import AppReport, render_in_app
    _, tid, store = env
    with connect(store.db_path) as connection:
        connection.execute("UPDATE research_cards SET quote=? WHERE task_id=?", (formula, tid))
    def unavailable(*, staging, typst, **kwargs):
        (staging / "report.typ").write_text(typst)
        return PDFOutcome("unavailable", "missing_binary")
    monkeypatch.setattr(research_report_files, "compile_report", unavailable)
    async def model(role, data, schema):
        if role in {"report_section", "report_overview"}:
            refs = [data["evidence"][0]["id"]]
            return dict(blocks=[dict(text=formula, kind="finding", card_ids=refs)], tables=[dict(
                columns=["Relation", "Context"], rows=[dict(cells=[formula, "Source relation"], card_ids=refs)])]
                if role == "report_section" else [])
        return await Model()(role, data, schema)
    report = invoke(env, model)
    assert report.status == "verified" and report.files.pdf_status == "unavailable"
    assert formula in report.text and formula in report.files.report.read_text()
    app = AppReport(render_in_app(report.text))
    assert app.tags.count("table") == 1 and app.tags.count("td") == 3
    assert all(span.body in app.formulas for span in scan(formula))


def test_cancel_during_preparation_drains_worker_and_removes_staging(env, monkeypatch):
    import threading
    from app.services import research_report_files
    started, stopped = threading.Event(), threading.Event()
    def waiting(*, staging, typst, cancel, **kwargs):
        (staging / "report.typ").write_text(typst)
        started.set()
        try:
            assert cancel.wait(timeout=60), "Cancellation must signal the worker"
            raise asyncio.CancelledError
        finally:
            stopped.set()
    monkeypatch.setattr(research_report_files, "compile_report", waiting)
    async def exercise():
        settings, tid, store = env
        task = asyncio.create_task(build_report(task_id=tid, store=store, workspace=settings.assistant_workspace,
            model_policy=dict(model="approved-lead"), max_sections=2, call=Model(), check=lambda: None))
        assert await asyncio.to_thread(started.wait, 30)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 30)
        assert stopped.is_set()
    asyncio.run(exercise())
    assert not list(env[0].assistant_workspace.rglob("manifest.json"))
    assert not list(env[0].assistant_workspace.rglob(".research-report-*"))


def test_owner_loss_after_compilation_cannot_publish(env, monkeypatch):
    from app.services import research_report_files
    original = research_report_files.compile_report
    lost = False
    def compile_then_lose(**kwargs):
        nonlocal lost
        outcome = original(**kwargs)
        lost = True
        return outcome
    def check():
        if lost:
            raise RuntimeError("ownership lost")
    monkeypatch.setattr(research_report_files, "compile_report", compile_then_lose)
    with pytest.raises(RuntimeError, match="ownership lost"):
        invoke(env, Model(), check=check)
    assert not list(env[0].assistant_workspace.rglob("manifest.json"))
    assert not list(env[0].assistant_workspace.rglob(".research-report-*"))


def test_report_api_serves_the_final_report_and_only_workspace_files(env, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.research import router
    from app.core.config import get_settings
    from app.services.tasks import TaskStore

    settings, tid, _store = env
    report = invoke(env, Model())
    tasks = TaskStore(settings.sqlite_db_path)
    payload = report.answer_payload("budget")
    tasks.append_event(tid, "answer", {"ask_seq": 1, "text": "Bắt đầu"})   # an answer to the plan question
    tasks.append_event(tid, "answer", payload)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_settings] = lambda: settings
    api = TestClient(app)

    listed = api.get("/research").json()
    assert [(x["task_id"], x["has_report"], x["report_status"]) for x in listed] == [(tid, True, "verified")]
    body = api.get(f"/research/{tid}/report").json()
    assert body["text"] == report.text and body["sources"][0]["id"] == "W1"
    assert body["files"]["markdown"] and body["files"]["evidence"]
    markdown = api.get(f"/research/{tid}/report/markdown?download=true")
    assert markdown.status_code == 200 and "attachment" in markdown.headers["content-disposition"]
    assert markdown.text == report.files.report.read_text(encoding="utf-8")
    assert api.get(f"/research/{tid}/report/evidence").status_code == 200
    assert api.get(f"/research/{tid}/report/secrets").status_code == 422
    assert api.get("/research/missing/report").status_code == 404

    # A payload pointing outside the workspace's reports folder is never served.
    outside = tmp_path / "outside.md"
    outside.write_text("private", encoding="utf-8")
    tasks.append_event(tid, "answer", {**payload, "exports": {**payload["exports"], "report": str(outside)}})
    assert api.get(f"/research/{tid}/report/markdown").status_code == 404
    assert api.get(f"/research/{tid}/report").json()["files"]["markdown"] is False


def test_report_api_reports_not_ready_without_a_final_answer(env):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.research import router
    from app.core.config import get_settings

    settings, tid, _store = env
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_settings] = lambda: settings
    api = TestClient(app)
    assert api.get(f"/research/{tid}/report").status_code == 404
    assert api.get("/research").json()[0]["has_report"] is False


def test_vision_check_leaves_out_a_cut_off_figure_and_is_cached(monkeypatch, tmp_path):
    import asyncio

    from app.services import research_reporting

    class Checkpoint:
        def __init__(self):
            self.rows = {}

        def lookup(self, key):
            return (key in self.rows, self.rows.get(key))

        def put(self, key, value):
            self.rows[key] = value

    asked = []

    async def look(path, caption):
        asked.append(caption)
        return {"complete": "pipeline" not in caption, "reason": "stage 3 and 4 cut at the right edge"}

    checkpoint = Checkpoint()
    cut = dict(id="a", image_hash="h1", image_path=str(tmp_path / "a.png"), caption="Fig. 2. The four-stage pipeline")
    whole = dict(id="b", image_hash="h2", image_path=str(tmp_path / "b.png"), caption="Fig. 1. System model")
    assert asyncio.run(research_reporting.checked_figure(checkpoint, look, cut))["complete"] is False
    assert asyncio.run(research_reporting.checked_figure(checkpoint, look, whole))["complete"] is True
    asyncio.run(research_reporting.checked_figure(checkpoint, look, cut))
    assert len(asked) == 2                                   # the second look at the same figure is cached

    async def down(path, caption):
        raise TimeoutError

    verdict = asyncio.run(research_reporting.checked_figure(Checkpoint(), down, cut))
    assert verdict["complete"] is None                       # vision unavailable: shown unchecked, as before


def test_figure_check_parses_the_vision_verdict(tmp_path):
    from app.rag.vision import VisionSummaryError, check_figure_complete

    class Viewer:
        def __init__(self, text):
            self.text, self.prompts = text, []

        def ask_image(self, prompt, image_path, *, max_tokens=300):
            self.prompts.append(prompt)
            return self.text

    viewer = Viewer('```json\n{"complete": false, "reason": "right panel truncated"}\n```')
    assert check_figure_complete(viewer, tmp_path / "x.png", "Fig. 2. Pipeline") == {
        "complete": False, "reason": "right panel truncated"}
    assert "Fig. 2. Pipeline" in viewer.prompts[0]
    import pytest
    with pytest.raises(VisionSummaryError):
        check_figure_complete(Viewer("looks fine to me"), tmp_path / "x.png", "Fig. 1")


def _cited_figure(env):
    from app.db.sqlite import connect
    settings, tid, store = env
    card = store.cards(tid)[0]
    source = store.get_source(card["source_id"])
    folder = store.source_folder(source)
    folder.mkdir(parents=True, exist_ok=True)
    image = folder / "half.png"
    image.write_bytes(b"left half of the pipeline")
    asset = store.add_asset(source, "revision", dict(page_number=5, bbox=[1, 2, 3, 4],
        caption="Fig. 2. The four-stage pipeline", image_path=str(image), metadata=dict(quality_status="accepted")))
    with connect(store.db_path) as connection:
        connection.execute("UPDATE research_cards SET provenance_json=? WHERE id=?",
            (json.dumps([dict(origin="native_caption", page=5, asset_id=asset["id"])]), card["id"]))
    return asset


@pytest.mark.parametrize("recrop_works", [True, False])
def test_cut_off_figure_is_recropped_from_its_page_or_left_out(env, recrop_works):
    from pathlib import Path
    settings, tid, store = env
    asset = _cited_figure(env)
    whole = b"all four stages of the pipeline"
    looked = []

    async def look(path, caption):
        looked.append(Path(path).read_bytes())
        return {"complete": Path(path).read_bytes() == whole, "reason": "right side cut" if Path(path).read_bytes() != whole else ""}

    async def recrop(found):
        if not recrop_works:
            return None
        out = store.recrop_path(tid, found["id"])
        out.write_bytes(whole)
        import hashlib
        return dict(image_path=str(out), image_hash=hashlib.sha256(whole).hexdigest(), width=900, height=300)

    report = asyncio.run(build_report(task_id=tid, store=store, workspace=settings.assistant_workspace,
        model_policy=dict(model="approved-lead", temperature=0), max_sections=2, call=Model(), check=lambda: None,
        figure_check=look, figure_recrop=recrop))
    checks = report.coverage["figure_checks"][asset["id"]]
    if recrop_works:
        assert looked == [b"left half of the pipeline", whole] and checks["recropped"] is True
        assert report.retained_asset_ids == {asset["id"]}
        assert Path(store.assets(tid)[0]["retained_path"]).read_bytes() == whole
        assert store.assets(tid)[0]["metadata"]["width"] == 900
    else:
        assert checks["complete"] is False and not report.retained_asset_ids
        assert not any(r.get("reason") == "cited_image_unavailable" for r in report.rejected)


def test_figure_region_finds_a_two_column_figure_from_its_page(tmp_path):
    """A full-width figure with a short centred caption on a two-column page: both halves, no body text."""
    import pymupdf

    from app.services.research_figure_crop import figure_region, recrop_result

    document = pymupdf.open()
    page = document.new_page(width=612, height=792)
    body = "This paragraph is body text of the paper and runs over several lines in the left column. " * 3
    page.insert_textbox(pymupdf.Rect(50, 60, 300, 160), body, fontsize=9)
    page.insert_textbox(pymupdf.Rect(312, 60, 562, 160), body, fontsize=9)
    page.draw_rect(pymupdf.Rect(60, 180, 290, 330), color=(0, 0, 1))       # transmitter half
    page.draw_rect(pymupdf.Rect(320, 180, 550, 330), color=(1, 0.6, 0))    # receiver half
    page.draw_line(pymupdf.Point(290, 255), pymupdf.Point(320, 255))       # the link across the gap
    page.insert_text(pymupdf.Point(150, 260), "Encoder", fontsize=9)
    page.insert_text(pymupdf.Point(230, 352), "Fig. 1. The proposed system.", fontsize=9)
    page.insert_textbox(pymupdf.Rect(50, 380, 300, 480), body, fontsize=9)
    pdf = tmp_path / "paper.pdf"
    document.save(pdf)
    with pymupdf.open(pdf) as reopened:
        x0, y0, x1, y1 = figure_region(reopened[0], "Fig. 1. The proposed system.")
    assert x0 < 62 and x1 > 548                 # both halves
    assert y0 > 160 and y1 < 345                # not the body text above, not the caption below
    found = recrop_result(pdf, 1, "Fig. 1. The proposed system.", tmp_path / "fig.png")
    assert found and found["width"] > found["height"] and len(found["image_hash"]) == 64
    assert recrop_result(pdf, 1, "Fig. 9. Not on this page.", tmp_path / "none.png") is None
