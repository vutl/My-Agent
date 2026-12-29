"""Offline adversarial acquisition, provenance, process and retention regressions."""
import asyncio
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import sys

import httpx
import pytest

from app.agents import research_runner as runner
from app.agents.research_writer import write_report
from app.db.sqlite import connect, init_db
from app.services.research import ResearchStore
from app.services.research_evidence import card_provenance, quote_matches
from app.services.research_fulltext_store import FIGURE_DEFAULTS
from app.services.research_pdf_worker import parse_pdf
from app.services.research_process import run_pdf_operation
from app.services.research_workspace import owned_path, workspace_lease
from app.services.task_worker import TaskWorker
from app.tools.scholarly import scholarly_identity, scholarly_pdf_links
from app.tools.web import FetchedDocument, UnsafeUrlError
from test_research_runner import env, start


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("No provider or network calls in fulltext tests")
    monkeypatch.setattr(httpx.Client, "send", blocked)
    monkeypatch.setattr(httpx.AsyncClient, "send", blocked)


@contextmanager
def owned_runner(env, task_id):
    instance = runner._Runner(task_id, env.deps, asyncio.Queue())
    with workspace_lease(instance.store.root, task_id) as descriptor:
        assert descriptor is not None
        instance.owner_fd = descriptor
        yield instance


@pytest.mark.parametrize("url,pdf,identity", [
    ("https://arxiv.org/abs/2401.12345v2", "https://arxiv.org/pdf/2401.12345v2", "arxiv:2401.12345v2"),
    ("https://arxiv.org/abs/cs/9901001v3", "https://arxiv.org/pdf/cs/9901001v3", "arxiv:cs/9901001v3"),
    ("https://openreview.net/forum?id=AbCd", "https://openreview.net/pdf?id=AbCd", "openreview:AbCd"),
    ("https://aclanthology.org/2025.example-main.8/", "https://aclanthology.org/2025.example-main.8.pdf", "acl:/2025.example-main.8"),
])
def test_pure_scholarly_links_and_identities(url, pdf, identity):
    assert pdf in scholarly_pdf_links(url)
    assert scholarly_identity(url) == scholarly_identity(pdf) == identity


def test_highwire_and_pmc_html_selection_is_pure():
    assert scholarly_pdf_links("https://publisher.example/article", '<meta content="/files/paper.pdf" name="citation_pdf_url">') == (
        "https://publisher.example/files/paper.pdf",)
    url = "https://pmc.ncbi.nlm.nih.gov/articles/PMC123456/"
    assert scholarly_pdf_links(url, '<a href="pdf/journal-paper.pdf">PDF</a>') == (url + "pdf/journal-paper.pdf",)
    assert scholarly_pdf_links("https://unknown.example/paywall", "References " * 1000) == ()
    assert scholarly_identity("https://not-arxiv.org/abs/2401.12345") is None


def test_dedupe_preserves_explicit_versions_and_original_urls(env):
    tid = start(env)
    store = env.store
    urls = ("https://arxiv.org/abs/2401.12345v1", "https://arxiv.org/pdf/2401.12345v1.pdf")
    first, second = [store.source(tid, dict(url=u)) for u in urls]
    assert first["id"] == second["id"]
    versioned = store.source(tid, dict(url="https://arxiv.org/abs/2401.12345v2"))
    latest = store.source(tid, dict(url="https://arxiv.org/abs/2401.12345"))
    assert len({first["id"], versioned["id"], latest["id"]}) == 3
    with pytest.raises(ValueError, match="versions"):
        store.reconcile_source(first["id"], versioned["url"])
    store.reconcile_source(latest["id"], "https://arxiv.org/pdf/2401.12345v2")
    assert len(store.sources(tid)) == 2
    with connect(store.db_path) as connection:
        aliases = {r[0] for r in connection.execute("SELECT url FROM research_source_urls WHERE task_id=?", (tid,))}
    assert set(urls) <= aliases


def test_failed_private_pdf_candidate_and_long_landing_remain_abstract(env, monkeypatch):
    tid = start(env)
    calls = []
    async def scripted(url, **kwargs):
        calls.append(url)
        if url.startswith("http://127."):
            raise UnsafeUrlError("private")
        return FetchedDocument(url, url, "Landing", "Abstract and References. " * 200,
            "web", pdf_links=("http://127.0.0.1/private.pdf",))
    monkeypatch.setattr(runner, "fetch_document", scripted)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url="https://journal.example/article", kind="paper")))
    assert calls == ["https://journal.example/article", "http://127.0.0.1/private.pdf"]
    assert source["content_status"] == "abstract_only" and source["status"] == "read" and source["chars"] > 3000


def parsed_fixture(folder, partial=False):
    image = folder / "figure.png"
    image.write_bytes(b"retained-image")
    return dict(pages=[dict(page_number=1, text="The architecture routes input through a shared encoder. " * 5),
                       dict(page_number=56, text="Late native evaluation measured 73 percent under condition B. " * 4)],
        tables=[dict(page_number=56, caption="Table 9: Late evaluation", markdown="Condition B | 73 percent")],
        figures=[dict(page_number=1, caption="Figure 2: Shared encoder architecture", image_path=str(image),
            bbox=None, extraction_method="pymupdf_caption_crop", metadata={"quality_status": "accepted"})],
        coverage=dict(complete=not partial, pages_parsed=56, pages_total=56,
                      reason="native_only_sparse_pages" if partial else "native_all_pages"))


def install_pdf(env, monkeypatch, partial=False, fail_parse=False, *, landing_title="Landing"):
    calls = []
    async def fetch(url, **kwargs):
        calls.append(("fetch", url))
        if url.endswith(".pdf"):
            kwargs["research_pdf_path"].write_bytes(b"%PDF-offline-content")
            return FetchedDocument(url, url, "Study", "", "pdf", saved_pdf=kwargs["research_pdf_path"])
        return FetchedDocument(url, url, landing_title, "Only abstract evidence. " * 30, "web",
            pdf_links=("https://publisher.example/paper.pdf",))
    async def operation(request, **kwargs):
        calls.append((request["operation"], request))
        kwargs["check"]()
        if request["operation"] == "parse":
            if fail_parse:
                raise RuntimeError("parse failed")
            return parsed_fixture(Path(request["folder"]), partial)
        return dict(description="The diagram shows a shared encoder with branching outputs.",
                    metadata=dict(quality_status="accepted", vision_model=env.settings.vision_model))
    monkeypatch.setattr(runner, "fetch_document", fetch)
    monkeypatch.setattr(runner, "run_pdf_operation", operation)
    return calls


@pytest.mark.parametrize("partial", [False, True])
def test_late_native_pages_and_tables_survive_exhausted_vision(env, monkeypatch, partial):
    tid = start(env)
    env.store.update(tid, budget={**env.store.get(tid)["budget"], "figure_calls": 0})
    calls = install_pdf(env, monkeypatch, partial)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url="https://publisher.example/landing", kind="paper")))
    spans = env.store.spans(source)
    assert any(s["page"] == 56 and "73 percent" in s["text"] for s in spans)
    assert any(s["origin"] == "native_table" and s["page"] == 56 for s in spans)
    assert not any(c[0] == "describe" for c in calls)
    assert source["content_status"] == ("partial" if partial else "full_text")
    assert source["coverage"]["pages_total"] == 56
    assert all(s["origin"].startswith("native_") for s in spans)
    assert len(env.store.sources(tid)) == 1
    assert env.store.source(tid, dict(url="https://publisher.example/paper.pdf"))["id"] == source["id"]


def test_failed_pdf_keeps_abstract_evidence(env, monkeypatch):
    tid = start(env)
    install_pdf(env, monkeypatch, fail_parse=True)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url="https://publisher.example/landing", kind="paper")))
    assert source["status"] == "read" and source["content_status"] == "abstract_only"
    assert not source["coverage"]["complete"] and "Only abstract" in env.store.text(source)


def span(text, origin="native_page", page=1, asset_id=None):
    return dict(text=text, origin=origin, page=page, asset_id=asset_id, source_id="source", locator=f"Page {page}")


@pytest.mark.parametrize("origin", ["native_page", "native_table", "native_caption"])
def test_native_numeric_cards_keep_precise_provenance(origin):
    text = "Condition B measured 73 percent."
    provenance, reason = card_provenance(dict(claim=text, quote=text, numbers=[dict(value="73")]),
                                       [span(text, origin=origin, page=56)])
    assert reason is None and provenance[0]["origin"] == origin and provenance[0]["page"] == 56


@pytest.mark.parametrize("background", ["References: volume 92, pages 7-12", "Page 92", "Condition A measured 92 percent"])
def test_vision_cannot_borrow_numbers_from_other_context(background):
    quote = "Condition B scored 92 percent accuracy."
    provenance, reason = card_provenance(dict(quote=quote, claim=quote, numbers=[dict(value="92")]),
        [span(background), span(quote, origin="vision", asset_id="plot")])
    assert provenance is None and reason == "vision_numeric_requires_native_support"


def test_qualitative_vision_card_survives():
    text = "The diagram routes each branch into a shared encoder."
    provenance, reason = card_provenance(dict(claim=text, quote=text, numbers=[]), [span(text, "vision", asset_id="architecture")])
    assert reason is None and provenance[0]["origin"] == "vision"


def test_ordered_ellipsis_uses_every_fragment_and_one_origin():
    a, b = "A long opening observation", "a detailed closing observation"
    quote = a + " … " + b
    assert quote_matches(quote, a + " omitted material " + b)
    assert not quote_matches(quote, b + " reversed " + a)
    assert not quote_matches(a + " ... missing ... " + b, a + " " + b)
    assert card_provenance(dict(claim="Qualitative", quote=quote),
        [span(a), span(b, "vision", asset_id="figure")])[1] == "mixed_or_missing_origin"


@pytest.mark.parametrize("unit,accepted", [("mW", False), ("MW", True)])
def test_verbatim_quote_preserves_unit_case_and_typography(unit, accepted):
    page = "The output is “5\u00a0MW”—stable."
    quote = f'The output is "5 {unit}"-stable.'
    card = dict(claim=quote, quote=quote)
    assert bool(quote_matches(quote, page)) is accepted
    checked, reason = runner.check_card(card, page)
    assert (checked is not None) is accepted
    assert reason == (None if accepted else "quote_not_on_page")
    provenance, reason = card_provenance(card, [span(page)])
    assert (provenance is not None) is accepted
    assert reason == (None if accepted else "mixed_or_missing_origin")


@pytest.mark.parametrize("duplicates", ["pages", "assets", "within_page"])
def test_duplicate_quote_is_ambiguous(duplicates):
    text = "The observed pipeline includes a shared encoder."
    spans = ([span(text), span(text, page=2)] if duplicates == "pages" else
             [span(text, "vision", asset_id="a"), span(text, "vision", asset_id="b")] if duplicates == "assets" else
             [span(text + " " + text)])
    assert card_provenance(dict(claim=text, quote=text), spans)[1] == "ambiguous_quote"


def test_caption_and_native_page_share_precise_asset():
    text = "Native caption measured 73 percent."
    provenance, reason = card_provenance(dict(claim=text, quote=text),
        [span(text), span(text, "native_caption", asset_id="caption")])
    assert reason is None and provenance[0]["asset_id"] == "caption" and provenance[0]["origin"] == "native_caption"


def make_asset(env, tid, source=None, number=0, *, caption=None, filename=None):
    source = source or env.store.source(tid, dict(url="https://evidence.example/paper"))
    folder = env.store.source_folder(source)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (filename or f"figure-{number}.png")
    path.write_bytes(f"pixels {number}".encode())
    figure = dict(page_number=number + 1, caption=caption or f"Figure {number + 1}: Architecture", image_path=str(path),
                  metadata=dict(quality_status="accepted"))
    return env.store.add_asset(source, "revision-content-hash", figure)


@pytest.mark.parametrize("limit", ["figure_papers", "figure_calls_per_paper", "figure_calls"])
def test_atomic_dispatch_limits_and_unknown_results_across_resumes(env, limit):
    tid = start(env)
    env.store.update(tid, budget={**env.store.get(tid)["budget"], limit: 1})
    first = make_asset(env, tid)
    assert env.store.reserve_asset(tid, first["id"], env.settings.vision_model)
    for _ in range(3):
        init_db(env.settings.sqlite_db_path)
        resumed = ResearchStore(env.settings.sqlite_db_path, env.settings.data_dir)
        assert not resumed.reserve_asset(tid, first["id"], env.settings.vision_model)
    source = (env.store.source(tid, dict(url="https://other.example/paper")) if limit == "figure_papers"
              else env.store.get_source(first["source_id"]))
    second = make_asset(env, tid, source, 1)
    assert not resumed.reserve_asset(tid, second["id"], env.settings.vision_model)


def test_completed_descriptions_reused_after_interruption(env, monkeypatch):
    tid = start(env)
    calls = install_pdf(env, monkeypatch)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url="https://publisher.example/landing", kind="paper")))
    assert env.store.assets(tid)[0]["state"] == "complete"
    env.store.content_metadata(source["id"], content_status=source["content_status"], acquisition="parsed_pdf",
        coverage=source["coverage"], processing="native_complete")
    before = list(calls)
    init_db(env.settings.sqlite_db_path)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(source))
    assert calls == before and env.store.assets(tid)[0]["description"]
    assert len([s for s in env.store.spans(source) if s["origin"] == "vision"]) == 1


def test_old_budget_defaults_and_additive_migration(env):
    tid = start(env)
    with connect(env.store.db_path) as connection:
        connection.execute("UPDATE research_runs SET budget_json=? WHERE task_id=?", (json.dumps({"pages": 5}), tid))
        connection.execute("ALTER TABLE research_cards DROP COLUMN provenance_json")
        connection.execute("ALTER TABLE research_sources DROP COLUMN coverage_json")
        connection.execute("ALTER TABLE research_runs DROP COLUMN cleanup_completed")
    init_db(env.store.db_path)
    init_db(env.store.db_path)
    assert all(env.store.get(tid)["budget"][key] == value for key, value in FIGURE_DEFAULTS.items())
    assert env.store.get(tid)["cleanup_completed"] == 0


@pytest.mark.parametrize("status", ["done", "failed", "cancelled"])
def test_terminal_cleanup_preserves_reports_and_exports_inside_run_folder(env, status):
    tid = start(env)
    run_folder = env.settings.data_dir / "research" / tid
    assert env.store.run_folder(tid) == run_folder
    source = env.store.mark_source(env.store.source(tid, dict(url="https://evidence.example/paper"))["id"],
                                   text="Original page text. " * 30)
    env.store.save_spans(source, [span("Original page text.")])
    asset = make_asset(env, tid, source)
    caches = [Path(source["text_path"]), Path(asset["image_path"]),
              Path(env.store.get_source(source["id"])["spans_path"])]
    for name in ("download.pdf", "page-text/page.txt", "page-images/page.png", "parser/cache.json", "indexes/temp.idx"):
        cache = env.store.scratch(tid) / name
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"owned cache")
        caches.append(cache)
    kept = {"report.md": "Exported report", "evidence.md": "Saved evidence",
            "exports/report.html": "Exported HTML", "figures/cited.png": "Cited figure"}
    for name, content in kept.items():
        path = run_folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    assert all(path.is_relative_to(env.store.scratch(tid)) and path.is_file() for path in caches)
    env.tasks.transition(tid, status)
    env.store.sweep_terminal()
    assert not env.store.scratch(tid).exists()
    assert all(not path.exists() for path in caches)
    assert all((run_folder / name).read_text() == content for name, content in kept.items())
    assert env.store.get_source(source["id"])["text_path"] is None
    assert env.store.get_source(source["id"])["spans_path"] is None


@pytest.mark.parametrize("status", ["done", "failed", "cancelled"])
def test_second_worker_tick_skips_durably_cleaned_run(env, monkeypatch, status):
    tid = start(env)
    make_asset(env, tid)
    env.tasks.transition(tid, status)
    calls = []
    original = ResearchStore.finalise
    def finalise(store, task_id):
        calls.append(task_id)
        return original(store, task_id)
    monkeypatch.setattr(ResearchStore, "finalise", finalise)
    def worker():
        return TaskWorker(env.tasks, lambda cid: env.deps, data_dir=env.settings.data_dir)
    asyncio.run(worker().tick())
    assert calls == [tid] and not env.store.scratch(tid).exists()
    assert env.store.get(tid)["cleanup_completed"] == 1
    # A fresh worker/store and repeated migration must preserve the receipt.
    init_db(env.store.db_path)
    asyncio.run(worker().tick())
    assert calls == [tid]


@pytest.mark.parametrize("crash_point", ["before_copy", "after_replace"])
def test_next_worker_tick_completes_interrupted_promotion(env, monkeypatch, caplog, crash_point):
    tid = start(env)
    asset = make_asset(env, tid)
    # Interrupt the writer after it journals the destination, before copying.
    import app.services.research_fulltext_store as fulltext
    original_copy, original_replace = fulltext.shutil.copyfile, os.replace
    def crash_before_copy(*args):
        raise RuntimeError("interrupted image promotion")
    def crash_after_replace(*args):
        original_replace(*args)
        raise RuntimeError("interrupted image promotion")
    monkeypatch.setattr(fulltext.shutil, "copyfile", crash_before_copy)
    with pytest.raises(RuntimeError, match="interrupted image promotion"):
        env.store.promote_asset(tid, asset["id"])
    env.tasks.save_report(tid, dict(text=f"![Figure](/research/{tid}/assets/{asset['id']})", sources=[]), "done")
    env.tasks.append_event(tid, "note", {"completion_delivered": True})
    def worker():
        return TaskWorker(env.tasks, lambda cid: env.deps, data_dir=env.settings.data_dir)
    if crash_point == "after_replace":
        monkeypatch.setattr(fulltext.shutil, "copyfile", original_copy)
        monkeypatch.setattr(os, "replace", crash_after_replace)
    asyncio.run(worker().tick())
    assert "research_cleanup_failed" in caplog.text and tid in caplog.text
    assert "interrupted image promotion" in caplog.text
    pending = env.store.assets(tid)[0]
    assert pending["promotion_state"] == "pending"
    assert env.store.get(tid)["cleanup_completed"] == 0
    assert Path(asset["image_path"]).is_file()
    monkeypatch.setattr(fulltext.shutil, "copyfile", original_copy)
    monkeypatch.setattr(os, "replace", original_replace)
    asyncio.run(worker().tick())
    assert env.store.assets(tid)[0]["promotion_state"] == "complete"
    assert Path(pending["retained_path"]).read_bytes() == b"pixels 0"
    assert not env.store.scratch(tid).exists()
    assert env.store.get(tid)["cleanup_completed"] == 1


def test_report_images_warnings_cleanup_and_api_shape(env):
    tid = start(env)
    env.store.replace_subquestions(tid, [dict(text="A useful evidence question")])
    source = env.store.mark_source(env.store.source(tid, dict(url="https://evidence.example/paper"))["id"],
                                   text="The shared encoder has branching outputs. " * 10)
    env.store.content_metadata(source["id"], content_status="partial", acquisition="parsed_pdf",
        coverage=dict(complete=False, pages_total=80, pages_parsed=80))
    cited, unused = make_asset(env, tid, source), make_asset(env, tid, source, 1)
    quote = "The shared encoder has branching outputs."
    env.store.add_card(tid, env.store.subquestions(tid)[0]["id"], source["id"], 1,
        dict(claim=quote, quote=quote, stance="supports", confidence="high",
             provenance=[dict(origin="vision", source_id=source["id"], page=1, asset_id=cited["id"])]))
    report = asyncio.run(write_report(tid, env.store, env.deps))
    image_url = f"/research/{tid}/assets/{cited['id']}"
    assert image_url in report and unused["id"] not in report
    assert "Phạm vi đọc chưa đầy đủ" in report and "80/80" in report
    assert env.api.get(image_url).content == b"pixels 0"
    payload = env.api.get(f"/research/{tid}/sources").json()[0]
    assert payload["content_status"] == "partial" and payload["coverage"]["pages_total"] == 80
    assert not any("path" in key for key in payload)
    exports = env.settings.data_dir / "exports"
    exports.mkdir()
    (exports / "report.md").write_text(report)
    env.tasks.save_report(tid, dict(text=report, sources=[]), "done")
    with workspace_lease(env.store.root, tid) as fd:
        assert fd is not None and env.store.finalise(tid)
        assert env.store.finalise(tid)
    assert not env.store.scratch(tid).exists()
    assert (exports / "report.md").read_text() == report
    assert env.api.get(image_url).content == b"pixels 0"
    assert all(not a["image_path"] for a in env.store.assets(tid))
    assert env.store.cards(tid)[0]["quote"] == quote


def test_abstract_only_warning_visible(env):
    tid = start(env)
    env.store.update(tid, language="en")
    env.store.replace_subquestions(tid, [dict(text="Question about abstract evidence")])
    source = env.store.mark_source(env.store.source(tid, dict(url="https://paywall.example/paper", kind="paper"))["id"],
                                   text="The abstract reports a qualitative observation. " * 10)
    env.store.add_card(tid, env.store.subquestions(tid)[0]["id"], source["id"], 1,
        dict(claim="Qualitative observation", quote="The abstract reports a qualitative observation.", stance="neutral", confidence="low"))
    report = asyncio.run(write_report(tid, env.store, env.deps))
    assert "Abstract/landing page only" in report and "Interim report" in report


def test_promotion_crash_replays_journal_and_terminal_sweep(env, monkeypatch):
    tid = start(env)
    asset = make_asset(env, tid)
    original = os.replace
    def crash_after_replace(*args):
        original(*args)
        raise RuntimeError("crash after filesystem promotion")
    monkeypatch.setattr(os, "replace", crash_after_replace)
    with pytest.raises(RuntimeError):
        env.store.promote_asset(tid, asset["id"])
    pending = env.store.assets(tid)[0]
    assert pending["promotion_state"] == "pending" and Path(pending["retained_path"]).is_file()
    monkeypatch.setattr(os, "replace", original)
    env.tasks.save_report(tid, dict(text=f"![Figure](/research/{tid}/assets/{asset['id']})", sources=[]), "done")
    env.store.sweep_terminal()
    assert env.store.assets(tid)[0]["promotion_state"] == "complete"
    assert Path(pending["retained_path"]).is_file() and not env.store.scratch(tid).exists()


@pytest.mark.parametrize("status", ["paused", "waiting_user", "cancelled", "failed", "done"])
def test_terminal_sweep_respects_writer_lease_and_waiting_checkpoints(env, status):
    tid = start(env)
    asset = make_asset(env, tid)
    env.tasks.transition(tid, status)
    with workspace_lease(env.store.root, tid):
        env.store.sweep_terminal()
        assert Path(asset["image_path"]).is_file()
    env.store.sweep_terminal()
    assert env.store.scratch(tid).exists() == (status in {"paused", "waiting_user"})


@pytest.mark.parametrize("invalid", ["..", "../library", "/absolute", "", "a/b", "a\\b"])
def test_owned_paths_reject_invalid_task_ids(tmp_path, invalid):
    with pytest.raises(ValueError):
        owned_path(tmp_path, invalid)


def test_symlink_path_rejected_without_creating_symlinks(tmp_path, monkeypatch):
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path.name == "escaped" or original(path))
    with pytest.raises(ValueError, match="symlink"):
        owned_path(tmp_path, "escaped", "figure.png")


def test_real_parser_preserves_all_native_pages_and_late_tables(tmp_path, monkeypatch):
    import fitz
    from app.rag import parsers
    monkeypatch.setattr(parsers, "_parse_pdf_with_docling", lambda **kwargs: None)
    path = tmp_path / "long.pdf"
    with fitz.open() as document:
        for page_number in range(1, 57):
            page = document.new_page()
            text = f"Native methodology on physical page {page_number} provides detailed independent evidence."
            if page_number == 56:
                text += "\nTable 9: Late results\nCondition B 73\nCondition C 81"
            page.insert_text((50, 50), text)
        document.save(path)
    result = parse_pdf(path, tmp_path)
    assert result["coverage"]["pages_parsed"] == result["coverage"]["pages_total"] == 56
    assert "Condition B 73" in result["pages"][55]["text"]
    assert any(t["page_number"] == 56 and "73" in (t["markdown"] or "") for t in result["tables"])


@pytest.mark.parametrize("stop", ["cancel", "lease"])
def test_blocked_process_joined_before_scratch_removal(tmp_path, monkeypatch, stop):
    import app.services.research_process as process_module
    real_spawn = asyncio.create_subprocess_exec
    children = []
    started = asyncio.Event()
    script = '''import json,sys,time,os
from pathlib import Path
request=json.load(sys.stdin)
folder=Path(request["folder"])
(folder/"started").write_text(str(os.getpid()))
for _ in range(6000):
    if (folder.parent/"go").exists():
        break
    time.sleep(0.01)
folder.mkdir(parents=True,exist_ok=True)
(folder/"late-writer").write_text("unsafe")
'''
    async def spawn(*args, **kwargs):
        child = await real_spawn(sys.executable, "-c", script, **kwargs)
        children.append(child)
        started.set()
        return child
    monkeypatch.setattr(process_module.asyncio, "create_subprocess_exec", spawn)
    async def exercise():
        valid = True
        def check():
            if not valid:
                raise runner._Halted
        folder = tmp_path / "scratch"
        folder.mkdir()
        with workspace_lease(tmp_path / "owners", "task") as fd:
            job = asyncio.create_task(run_pdf_operation(dict(operation="parse", folder=str(folder), pdf="unused"), owner_fd=fd, check=check))
            await asyncio.wait_for(started.wait(), 30)
            while not (folder / "started").exists():
                await asyncio.sleep(0.01)
            if stop == "cancel":
                job.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await job
            else:
                valid = False
                with pytest.raises(runner._Halted):
                    await job
            assert children[0].returncode is not None
            import shutil
            shutil.rmtree(folder)
            (tmp_path / "go").touch()  # A writer that is still alive would now write.
            await asyncio.sleep(0.3)
            assert not folder.exists()
    asyncio.run(exercise())


def test_native_ranking_reaches_late_pages_without_spending_budget_on_earlier_pages():
    spans = [span(f"Generic background section on page {page}.", page=page) for page in range(1, 81)]
    spans[72] = span("Target measurement condition accuracy improves on the late experiment.", page=73)
    spans.append(span("Target measurement condition accuracy: 73 percent.", "native_table", page=79))
    windows = runner.evidence_windows(spans, "Target measurement condition accuracy")
    assert len(windows) <= 6
    assert any(index == 72 for index, _ in windows)
    assert any(index == 80 for index, _ in windows)


def test_ellipsis_with_two_possible_endings_is_ambiguous():
    quote = "The opening observation ... the closing observation"
    text = "The opening observation omitted the closing observation and the closing observation"
    assert len(quote_matches(quote, text)) == 2
    assert runner.check_card(dict(claim="Observation", quote=quote), text)[1] == "ambiguous_quote"


def test_wrong_explicit_revision_from_html_is_not_adopted(env, monkeypatch):
    tid = start(env)
    async def fetch(url, **kwargs):
        if "/pdf/" in url:
            kwargs["research_pdf_path"].write_bytes(b"%PDF-wrong-revision")
            return FetchedDocument(url, "https://arxiv.org/pdf/2401.12345v2", "Other revision", "", "pdf",
                                   saved_pdf=kwargs["research_pdf_path"])
        return FetchedDocument(url, url, "Requested revision", "Abstract from requested revision. " * 30, "web",
                               pdf_links=("https://arxiv.org/pdf/2401.12345v2",))
    monkeypatch.setattr(runner, "fetch_document", fetch)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url="https://arxiv.org/abs/2401.12345v1", kind="paper")))
    assert source["content_status"] == "abstract_only" and source["url"].endswith("v1")
    assert not env.store.assets(tid)


def dispatch_exhausted_vision(env, monkeypatch):
    tid = start(env)
    source = env.store.source(tid, dict(url="https://evidence.example/paper"))
    assets = [make_asset(env, tid, source, number) for number in range(3)]
    figures = {a["id"]: dict(page_number=a["page"], caption=a["caption"], image_path=a["image_path"],
        metadata=a["metadata"], extraction_method="pymupdf_caption_crop") for a in assets}
    calls = []
    async def exhausted(request, **kwargs):
        calls.append(request)
        raise runner.ResearchProcessError("VisionSummaryError", quota_exhausted=True)
    monkeypatch.setattr(runner, "run_pdf_operation", exhausted)
    with owned_runner(env, tid) as instance:
        asyncio.run(instance.describe_assets(source, figures, [], env.store.source_folder(source) / "download.pdf"))
        asyncio.run(instance.describe_assets(source, figures, [], env.store.source_folder(source) / "download.pdf"))
    return tid, calls


def test_quota_keeps_reservation_and_does_not_switch_or_dispatch_more_figures(env, monkeypatch):
    tid, calls = dispatch_exhausted_vision(env, monkeypatch)
    assert len(calls) == 1 and calls[0]["vision"]["vision_model"] == env.settings.vision_model
    assert env.store.get(tid)["brief"]["vision_quota_exhausted"]
    assert sum(a["state"] == "reserved" for a in env.store.assets(tid)) == 1


WARNING_MARKERS = ("secret_exception", "secret_landing", "secret_candidate", "secret_title",
                   "secret_caption", "secret_filename")
SIGNED_LANDING = "https://journal.example/article?token=secret_landing"
SIGNED_CANDIDATE = "https://journal.example/article.pdf?signature=secret_candidate"


@pytest.fixture
def warning_log(caplog):
    caplog.set_level(logging.DEBUG)
    return caplog


def assert_research_warning(caplog, event, tid, source, error_type, asset=None):
    warnings = [record for record in caplog.records
                if record.name == runner.logger.name and record.levelno == logging.WARNING]
    assert len(warnings) == 1
    record = warnings[0]
    expected = f"{event} task_id={tid} source_id={source['id']}"
    if asset is not None:
        expected += f" asset_id={asset['id']}"
    assert record.getMessage() == f"{expected} error_type={error_type.__name__}"
    assert record.exc_info is None and record.exc_text is None and record.stack_info is None
    for marker in WARNING_MARKERS:
        assert marker not in caplog.text
        assert all(marker not in repr(vars(item)) for item in caplog.records)


def assert_no_research_warnings(caplog):
    assert not any(record.levelno == logging.WARNING and record.getMessage().startswith(
        ("research_figure_recrop_failed", "research_pdf_candidate_fetch_failed",
         "research_pdf_parse_failed", "research_figure_description_failed")) for record in caplog.records)


def warning_asset(env, tid, source, number=0):
    return make_asset(env, tid, source, number, caption=f"Figure {number + 1}: secret_caption architecture",
                      filename=f"secret_filename-{number}.png")


def fail_recrop(env, monkeypatch, error):
    tid = start(env)
    source = env.store.source(tid, dict(url=SIGNED_LANDING, title="secret_title"))
    asset = warning_asset(env, tid, source)
    (env.store.source_folder(source) / "download.pdf").write_bytes(b"%PDF-placeholder")

    def crop(*args):
        raise error

    monkeypatch.setattr("app.services.research_figure_crop.recrop_result", crop)
    with owned_runner(env, tid):
        recrop = runner.pdf_figure_recrop(env.store, tid)
        assert asyncio.run(recrop(asset)) is None
    assert env.store.assets(tid) == [asset]
    return tid, source, asset


def fail_candidate(env, monkeypatch, error):
    tid = start(env)
    calls = []
    text = "Readable landing evidence. " * 20

    async def fetch(url, **kwargs):
        calls.append(url)
        if url == SIGNED_CANDIDATE:
            raise error
        return FetchedDocument(url, url, "secret_title", text, "web", pdf_links=(SIGNED_CANDIDATE,))

    monkeypatch.setattr(runner, "fetch_document", fetch)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url=SIGNED_LANDING, kind="paper")))
    assert calls == [SIGNED_LANDING, SIGNED_CANDIDATE]
    assert source["pdf_attempts"] == [SIGNED_CANDIDATE]
    assert source["status"] == "read" and source["content_status"] == "abstract_only"
    assert env.store.text(source) == text
    return tid, source


def fail_parse(env, monkeypatch, error):
    tid = start(env)
    install_pdf(env, monkeypatch, landing_title="secret_title")

    async def parse(request, **kwargs):
        assert request["operation"] == "parse"
        raise error

    monkeypatch.setattr(runner, "run_pdf_operation", parse)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url=SIGNED_LANDING, kind="paper")))
    assert source["status"] == "read" and source["error"] == "PdfParseFailed"
    assert source["content_status"] == "abstract_only" and source["acquisition"] == "pdf_failed"
    assert source["coverage"] == {"complete": False, "reason": "pdf_parse_failed"}
    assert env.store.text(source) == "Only abstract evidence. " * 30
    return tid, source


def fail_description(env, monkeypatch, error):
    tid = start(env)
    source = env.store.source(tid, dict(url=SIGNED_LANDING, title="secret_title"))
    assets = [warning_asset(env, tid, source, number) for number in range(2)]
    figures = {a["id"]: dict(page_number=a["page"], caption=a["caption"], image_path=a["image_path"],
        metadata=a["metadata"], extraction_method="pymupdf_caption_crop") for a in assets}
    calls = []

    async def describe(request, **kwargs):
        calls.append(request["asset"])
        if len(calls) == 1:
            raise error
        return dict(description="Architecture diagram", metadata={"quality_status": "accepted"})

    monkeypatch.setattr(runner, "run_pdf_operation", describe)
    pdf = env.store.source_folder(source) / "download.pdf"
    with owned_runner(env, tid) as instance:
        asyncio.run(instance.describe_assets(source, figures, [], pdf))
        assert len(calls) == 2
        by_path = {a["image_path"]: a for a in env.store.assets(tid)}
        first, second = [by_path[call["image_path"]] for call in calls]
        assert first["state"] == "reserved" and second["state"] == "complete"

        asyncio.run(instance.describe_assets(source, figures, [], pdf))
        assert len(calls) == 2
    return tid, source, first


def test_research_warning_recrop(env, monkeypatch, warning_log):
    tid, source, asset = fail_recrop(env, monkeypatch, TimeoutError("secret_exception"))
    assert_research_warning(warning_log, "research_figure_recrop_failed", tid, source, TimeoutError, asset)


def test_research_warning_pdf_candidate(env, monkeypatch, warning_log):
    tid, source = fail_candidate(env, monkeypatch, UnsafeUrlError("secret_exception"))
    assert_research_warning(warning_log, "research_pdf_candidate_fetch_failed", tid, source, UnsafeUrlError)


def test_research_warning_pdf_parse(env, monkeypatch, warning_log):
    tid, source = fail_parse(env, monkeypatch, RuntimeError("secret_exception"))
    assert_research_warning(warning_log, "research_pdf_parse_failed", tid, source, RuntimeError)


@pytest.mark.parametrize("error_type", [runner.ResearchProcessError, RuntimeError])
def test_research_warning_description(env, monkeypatch, warning_log, error_type):
    tid, source, asset = fail_description(env, monkeypatch, error_type("secret_exception"))
    assert_research_warning(warning_log, "research_figure_description_failed", tid, source, error_type, asset)


@pytest.mark.parametrize("operation", [fail_recrop, fail_candidate, fail_parse, fail_description])
@pytest.mark.parametrize("error_type", [runner.ResearchDeadline, runner._Halted, asyncio.CancelledError])
def test_research_warning_control_exits(env, monkeypatch, caplog, operation, error_type):
    with pytest.raises(error_type):
        operation(env, monkeypatch, error_type())
    assert_no_research_warnings(caplog)


def test_research_warning_quota_is_silent(env, monkeypatch, caplog):
    tid, calls = dispatch_exhausted_vision(env, monkeypatch)
    assert len(calls) == 1
    assert env.store.get(tid)["brief"]["vision_quota_exhausted"]
    assert sum(a["state"] == "reserved" for a in env.store.assets(tid)) == 1
    events = [event["payload"] for event in env.tasks.events(tid)
              if event["kind"] == "research" and event["payload"].get("type") == "vision_unavailable"]
    assert events == [dict(type="vision_unavailable", reason="quota_exhausted")]
    assert_no_research_warnings(caplog)


def test_reservation_is_atomic_for_concurrent_dispatchers(env):
    from concurrent.futures import ThreadPoolExecutor
    tid = start(env)
    asset = make_asset(env, tid)
    with ThreadPoolExecutor(6) as executor:
        results = list(executor.map(lambda _: env.store.reserve_asset(tid, asset["id"], env.settings.vision_model), range(12)))
    assert sum(results) == 1


def test_research_cleanup_leaves_library_rows_indexes_and_exports_unchanged(env, monkeypatch):
    tid = start(env)
    roots = [env.settings.data_dir / name for name in ("library-artifacts", "library-index", "exports")]
    for root in roots:
        root.mkdir()
        (root / "preserve.txt").write_text("user-owned material")
    def library_rows():
        with connect(env.store.db_path) as connection:
            tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
                      if r[0].startswith("document") or r[0] in {"chunks", "collections"}]
            return {name: [tuple(r) for r in connection.execute(f'SELECT * FROM "{name}"')] for name in tables}
    before = library_rows()
    install_pdf(env, monkeypatch)
    with owned_runner(env, tid) as instance:
        asyncio.run(instance.read(dict(url="https://publisher.example/landing", kind="paper")))
    env.tasks.transition(tid, "cancelled")
    env.store.sweep_terminal()
    assert library_rows() == before
    assert all((root / "preserve.txt").read_text() == "user-owned material" for root in roots)
    assert not env.store.scratch(tid).exists()


def test_actual_canonical_parser_subprocess_keeps_native_coverage_beyond_page_caps(tmp_path):
    import fitz
    folder = tmp_path / "scratch"
    folder.mkdir()
    pdf = folder / "download.pdf"
    # The canonical parser's documented resource policy uses native fallback on
    # long reports. No Docling model download or provider is involved.
    with fitz.open() as document:
        for number in range(121):
            document.new_page().insert_text((40, 50),
                f"Native physical page {number + 1} contains detailed methodology and independent observations.")
        document.save(pdf)
    async def exercise():
        with workspace_lease(tmp_path / "owners", "task") as fd:
            return await run_pdf_operation(dict(operation="parse", folder=str(folder), pdf=str(pdf)), owner_fd=fd, check=lambda: None)
    result = asyncio.run(exercise())
    assert result["coverage"]["pages_parsed"] == result["coverage"]["pages_total"] == 121
    assert "page 121" in result["pages"][-1]["text"]
    assert result["coverage"]["complete"]


def test_parser_subprocess_imports_the_backend_from_any_working_directory(tmp_path, monkeypatch):
    # The server runs from the repository root (uvicorn --app-dir backend). `python -m app...` failed
    # there, so every downloaded PDF fell back to its abstract while tests, run from backend/, passed.
    import fitz
    folder = tmp_path / "scratch"
    folder.mkdir()
    pdf = folder / "download.pdf"
    with fitz.open() as document:
        document.new_page().insert_text((40, 50), "A short paper body with methodology and results.")
        document.save(pdf)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.delenv("PYTHONPATH", raising=False)

    async def exercise():
        with workspace_lease(tmp_path / "owners", "task") as fd:
            return await run_pdf_operation(dict(operation="parse", folder=str(folder), pdf=str(pdf)), owner_fd=fd,
                                           check=lambda: None)
    result = asyncio.run(exercise())
    assert "methodology and results" in result["pages"][0]["text"]


def test_docling_subset_cannot_drop_native_late_pages():
    from types import SimpleNamespace
    from app.rag.parsers import ParsedPage, _docling_pages
    native = [ParsedPage(number, f"Native detailed page {number} with independent methodology.") for number in range(1, 81)]
    document = SimpleNamespace(pages={1: SimpleNamespace(export_to_text=lambda: "Docling page")})
    pages = _docling_pages(document, native)
    assert len(pages) == 80 and pages[-1].page_number == 80
    assert pages[-1].text == native[-1].text


@pytest.mark.parametrize("qualitative", [False, True])
def test_extraction_persists_vision_origin_and_rejects_generated_scores(env, qualitative):
    tid = start(env)
    env.store.replace_subquestions(tid, [dict(text="Evidence on the depicted measurement")])
    source = env.store.mark_source(env.store.source(tid, dict(url="https://figure.example/paper"))["id"],
        text="Native references volume 92. " * 20)
    quote = ("The diagram routes input through a shared encoder." if qualitative else
             "Condition B achieved 92 percent accuracy.")
    env.store.save_spans(source, [span("References volume 92, page 92.", page=9), span(quote, "vision", asset_id="visual")])
    source = env.store.get_source(source["id"])
    env.client.overrides["extract"] = dict(cards=[dict(claim=quote, quote=quote, numbers=[])])
    async def extract():
        instance = runner._Runner(tid, env.deps, asyncio.Queue())
        await instance.extract(env.store.subquestions(tid)[0], source, {}, 1)
    asyncio.run(extract())
    cards = env.store.cards(tid)
    assert len(cards) == int(qualitative)
    if cards:
        assert cards[0]["provenance"][0]["origin"] == "vision"
    else:
        assert env.store.get(tid)["usage"]["cards_rejected"] >= 1


def test_parser_synthetic_caption_is_not_native_evidence(env, monkeypatch):
    tid = start(env)
    install_pdf(env, monkeypatch)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url="https://publisher.example/landing", kind="paper")))
    # The scripted caption is absent from the native page. It is useful asset
    # metadata, but cannot be cited as original PDF text.
    assert not any(s["origin"] == "native_caption" for s in env.store.spans(source))


def test_parent_death_watchdog_stops_owned_writer_group(tmp_path):
    read_fd, write_fd = os.pipe()
    marker = tmp_path / "started"
    script = '''import os,sys,threading,time
from pathlib import Path
from app.services.research_pdf_worker import _watch_parent
threading.Thread(target=_watch_parent,args=(int(sys.argv[1]),),daemon=True).start()
Path(sys.argv[2]).write_text("ready")
time.sleep(120)
'''
    async def exercise():
        child = await asyncio.create_subprocess_exec(sys.executable, "-c", script, str(read_fd), str(marker),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            pass_fds=(read_fd,), start_new_session=True)
        try:
            async with asyncio.timeout(30):
                while not marker.exists():
                    await asyncio.sleep(0.01)
            os.close(write_fd)
            await asyncio.wait_for(child.wait(), 30)
            assert child.returncode == -9
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
    try:
        asyncio.run(exercise())
    finally:
        os.close(read_fd)
        try:
            os.close(write_fd)
        except OSError:
            pass


def test_converging_landing_and_pdf_do_not_replace_active_parser_input(env, monkeypatch):
    tid = start(env)
    started, release, second_download = asyncio.Event(), asyncio.Event(), asyncio.Event()
    pdf_fetches, parses = [], []
    async def fetch(url, **kwargs):
        if url.endswith(".pdf"):
            body = b"%PDF-first" if not pdf_fetches else b"%PDF-second"
            pdf_fetches.append(url)
            kwargs["research_pdf_path"].write_bytes(body)
            if len(pdf_fetches) == 2:
                second_download.set()
            return FetchedDocument(url, url, "Paper", "", "pdf", saved_pdf=kwargs["research_pdf_path"])
        return FetchedDocument(url, url, "Landing", "Only abstract. " * 30, "web",
            pdf_links=("https://publisher.example/paper.pdf",))
    async def operation(request, **kwargs):
        if request["operation"] == "parse":
            parses.append(request)
            started.set()
            await release.wait()
            return parsed_fixture(Path(request["folder"]))
        return dict(description="", metadata=dict(quality_status="accepted"))
    monkeypatch.setattr(runner, "fetch_document", fetch)
    monkeypatch.setattr(runner, "run_pdf_operation", operation)
    async def exercise(instance):
        first = asyncio.create_task(instance.read(dict(url="https://publisher.example/paper.pdf", kind="pdf")))
        await asyncio.wait_for(started.wait(), 30)
        second = asyncio.create_task(instance.read(dict(url="https://journal.example/landing", kind="paper")))
        await asyncio.wait_for(second_download.wait(), 30)
        await asyncio.sleep(0)
        assert Path(parses[0]["pdf"]).read_bytes() == b"%PDF-first"
        release.set()
        a, b = await asyncio.gather(first, second)
        assert a["id"] == b["id"] and len(parses) == 1
    with owned_runner(env, tid) as instance:
        asyncio.run(exercise(instance))
    assert len(env.store.sources(tid)) == 1


def test_cancel_api_does_not_clean_until_real_parser_is_joined(env, monkeypatch):
    from app.api.tasks import cancel_task
    import app.services.research_process as process_module
    real_spawn = asyncio.create_subprocess_exec
    children = []
    parsed = asyncio.Event()
    async def fetch(url, **kwargs):
        kwargs["research_pdf_path"].write_bytes(b"%PDF-test")
        return FetchedDocument(url, url, "Study", "", "pdf", saved_pdf=kwargs["research_pdf_path"])
    async def search(*args, **kwargs):
        return [dict(url="https://evidence.example/paper.pdf", kind="pdf")], ["scripted"], ""
    script = '''import json,sys,time
from pathlib import Path
request=json.load(sys.stdin)
time.sleep(0.6)
folder=Path(request["folder"])
folder.mkdir(parents=True,exist_ok=True)
(folder/"late-writer").write_text("unsafe")
'''
    async def spawn(*args, **kwargs):
        child = await real_spawn(sys.executable, "-c", script, **kwargs)
        children.append(child)
        parsed.set()
        return child
    monkeypatch.setattr(runner, "fetch_document", fetch)
    monkeypatch.setattr(runner, "search_hits", search)
    monkeypatch.setattr(process_module.asyncio, "create_subprocess_exec", spawn)
    tid = start(env, auto_approve=True)
    async def exercise():
        async def consume():
            return [event async for event in runner.execute_research(tid, env.deps)]
        job = asyncio.create_task(consume())
        await asyncio.wait_for(parsed.wait(), 30)
        cancel_task(tid, env.tasks)
        assert env.store.scratch(tid).exists()
        await asyncio.wait_for(job, 30)
        assert children[0].returncode is not None
        assert not env.store.scratch(tid).exists()
        await asyncio.sleep(0.7)
        assert not env.store.scratch(tid).exists()
    asyncio.run(exercise())


def test_reserved_ownership_directory_is_not_a_task_id(tmp_path):
    with pytest.raises(ValueError, match="task ID"):
        with workspace_lease(tmp_path, "_owners"):
            pytest.fail("reserved ownership directory must not be a task scratch root")
    assert not (tmp_path / "_owners").exists()


def test_explicit_store_delete_cannot_race_active_writer(env):
    tid = start(env)
    asset = make_asset(env, tid)
    with workspace_lease(env.store.root, tid):
        with pytest.raises(RuntimeError, match="writers are active"):
            env.store.delete(tid)
        assert env.store.get(tid) and Path(asset["image_path"]).is_file()
    env.store.delete(tid)
    assert env.store.get(tid) is None and not Path(asset["image_path"]).exists()


def test_spans_checkpoint_ignores_preexisting_temporary_symlink(env, tmp_path):
    tid = start(env)
    source = env.store.source(tid, dict(url="https://evidence.example/paper"))
    folder = env.store.source_folder(source)
    folder.mkdir(parents=True)
    outside = tmp_path / "library.txt"
    outside.write_text("private library data")
    (folder / "spans.tmp").symlink_to(outside)
    evidence = [span("Native methodology is described here.")]
    env.store.save_spans(source, evidence)
    assert outside.read_text() == "private library data"
    assert (folder / "spans.tmp").is_symlink()
    assert env.store.spans(env.store.get_source(source["id"])) == evidence


def test_parsed_checkpoint_ignores_preexisting_temporary_symlink(env, tmp_path, monkeypatch):
    tid = start(env)
    hit = dict(url="https://publisher.example/landing", kind="paper")
    source = env.store.source(tid, hit)
    folder = env.store.source_folder(source)
    folder.mkdir(parents=True)
    outside = tmp_path / "library.txt"
    outside.write_text("private library data")
    (folder / "parsed.tmp").symlink_to(outside)
    install_pdf(env, monkeypatch)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(hit))
    assert source["content_status"] == "full_text"
    assert outside.read_text() == "private library data"
    assert (folder / "parsed.tmp").is_symlink()
    assert json.loads((folder / "parsed.json").read_text())["coverage"]["complete"]


def test_atomic_checkpoint_exclusive_open_does_not_follow_collision(tmp_path, monkeypatch):
    from app.services import research_workspace as workspace
    outside = tmp_path / "library.txt"
    outside.write_text("private library data")
    checkpoint = tmp_path / "spans.json"
    checkpoint.write_text("previous checkpoint")
    temporary = tmp_path / "spans.json.collision.tmp"
    temporary.symlink_to(outside)
    monkeypatch.setattr(workspace.secrets, "token_hex", lambda size: "collision")
    opened = []
    original = os.open
    def open_file(path, flags, *args, **kwargs):
        opened.append((path, flags))
        return original(path, flags, *args, **kwargs)
    monkeypatch.setattr(workspace.os, "open", open_file)
    with pytest.raises(FileExistsError):
        workspace.atomic_write_text(checkpoint, "replacement")
    assert outside.read_text() == "private library data"
    assert checkpoint.read_text() == "previous checkpoint"
    assert temporary.is_symlink()
    assert opened[-1][1] & os.O_EXCL and opened[-1][1] & os.O_NOFOLLOW


@pytest.mark.parametrize("failure", ["403", "404", "timeout"])
@pytest.mark.parametrize("supplied", [True, False])
def test_refused_landing_still_reads_repository_pdf(env, monkeypatch, failure, supplied):
    tid = start(env)
    install_pdf(env, monkeypatch)
    landing_url = "https://publisher.example/article" if supplied else "https://arxiv.org/abs/2401.12345v2"
    pdf_url = "https://repository.example/open.pdf" if supplied else "https://arxiv.org/pdf/2401.12345v2"
    calls = []
    async def fetch(url, **kwargs):
        calls.append(url)
        if url == landing_url:
            if failure == "timeout":
                raise httpx.ReadTimeout("landing timed out")
            response = httpx.Response(int(failure), request=httpx.Request("GET", url))
            response.raise_for_status()
        assert url == pdf_url
        kwargs["research_pdf_path"].write_bytes(b"%PDF-open-access")
        return FetchedDocument(url, url, "Repository study", "", "pdf", saved_pdf=kwargs["research_pdf_path"])
    monkeypatch.setattr(runner, "fetch_document", fetch)
    hit = dict(url=landing_url, kind="paper", title="Study")
    if supplied:
        hit["pdf_url"] = pdf_url
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(hit))
    assert calls == [landing_url, pdf_url]
    assert source["status"] == "read" and source["content_status"] == "full_text"
    assert "Late native evaluation" in env.store.text(source)
    assert len(env.store.sources(tid)) == 1


@pytest.mark.parametrize("exception", [runner.ResearchDeadline, runner._Halted, asyncio.CancelledError])
def test_landing_control_exceptions_never_trigger_pdf_fallback(env, monkeypatch, exception):
    tid = start(env)
    calls = []
    async def fetch(url, **kwargs):
        calls.append(url)
        raise exception()
    monkeypatch.setattr(runner, "fetch_document", fetch)
    with owned_runner(env, tid) as instance:
        with pytest.raises(exception):
            asyncio.run(instance.read(dict(url="https://publisher.example/article", kind="paper",
                                          pdf_url="https://repository.example/open.pdf")))
    assert calls == ["https://publisher.example/article"]


def legacy_source(env, tid):
    """The exact file layout and database pointer written by base 8fb7ed33."""
    source = env.store.source(tid, dict(url="https://evidence.example/legacy"))
    path = env.store.root / tid / (source["id"] + ".txt")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "The archived full text contains a native observation. " * 10
    path.write_text(text)
    with connect(env.store.db_path) as connection:
        connection.execute("UPDATE research_sources SET status='read',label='W1',text_path=?,chars=?,fetched_at=? WHERE id=?",
                           (str(path), len(text), "2026-11-14", source["id"]))
    return env.store.get_source(source["id"]), path, text


def test_legacy_reader_migrates_only_after_obtaining_ownership(env):
    tid = start(env)
    source, legacy, text = legacy_source(env, tid)
    with workspace_lease(env.store.root, tid):
        assert env.store.text(source) == ""
        assert legacy.read_text() == text
        assert not env.store.scratch(tid).exists()
    assert env.store.text(source) == text
    assert not legacy.exists()
    current = env.store.get_source(source["id"])
    assert Path(current["text_path"]) == env.store.scratch(tid) / (source["id"] + ".txt")
    assert env.store.text(current) == text


def test_runner_migrates_legacy_before_resuming_work(env, monkeypatch):
    tid = start(env)
    source, legacy, text = legacy_source(env, tid)
    observed = []
    async def execute(instance):
        with workspace_lease(env.store.root, tid) as descriptor:
            assert descriptor is None
        current = instance.store.get_source(source["id"])
        observed.append(instance.store.text(current))
        assert current["status"] == "read" and current["label"] == "W1"
        assert not legacy.exists()
    monkeypatch.setattr(runner._Runner, "execute", execute)
    async def resume():
        return [event async for event in runner.execute_research(tid, env.deps)]
    asyncio.run(resume())
    assert observed == [text] and not env.calls["fetch"]


def test_legacy_migration_crash_after_rename_preserves_evidence_and_repairs_pointer(env, monkeypatch):
    tid = start(env)
    source, legacy, text = legacy_source(env, tid)
    original = Path.replace
    def crash_after_rename(path, target):
        original(path, target)
        raise RuntimeError("crash before pointer checkpoint")
    monkeypatch.setattr(Path, "replace", crash_after_rename)
    with workspace_lease(env.store.root, tid):
        with pytest.raises(RuntimeError, match="pointer checkpoint"):
            env.store.migrate_legacy_text(tid)
    assert env.store.get_source(source["id"])["text_path"] == str(legacy)
    assert not legacy.exists() and env.store.text(source) == text
    monkeypatch.setattr(Path, "replace", original)
    with workspace_lease(env.store.root, tid):
        env.store.migrate_legacy_text(tid)
        env.store.migrate_legacy_text(tid)
    current = env.store.get_source(source["id"])
    assert Path(current["text_path"]).parent == env.store.scratch(tid)
    assert env.store.text(current) == text


def test_legacy_migration_does_not_run_after_task_lease_loss(env):
    tid = start(env)
    _, legacy, text = legacy_source(env, tid)
    env.deps.lease_valid = lambda: False
    async def resume():
        return [event async for event in runner.execute_research(tid, env.deps)]
    assert asyncio.run(resume()) == []
    assert legacy.read_text() == text
    assert not env.store.scratch(tid).exists() and not env.calls["fetch"]


@pytest.mark.parametrize("status", ["done", "failed", "cancelled"])
def test_terminal_cleanup_removes_base_revision_text_and_preserves_exports(env, status):
    tid = start(env)
    source, legacy, _ = legacy_source(env, tid)
    report = legacy.parent / "report.md"
    report.write_text("Saved report")
    export = legacy.parent / "export.txt"
    export.write_text("Saved export")
    env.tasks.transition(tid, status)
    env.store.sweep_terminal()
    assert not legacy.exists()
    assert report.read_text() == "Saved report" and export.read_text() == "Saved export"
    assert env.store.get(tid)["cleanup_completed"] == 1
    assert env.store.get_source(source["id"])["text_path"] is None


@pytest.mark.parametrize("invalid", ["symlink", "outside", "other_run_file"])
def test_legacy_migration_never_reads_or_deletes_unowned_text(env, tmp_path, invalid):
    tid = start(env)
    source, legacy, _ = legacy_source(env, tid)
    outside = tmp_path / "library.txt"
    outside.write_text("private library data")
    if invalid == "symlink":
        legacy.unlink()
        legacy.symlink_to(outside)
    else:
        pointer = outside if invalid == "outside" else legacy.parent / "report.txt"
        if invalid == "other_run_file":
            pointer.write_text("Saved report")
        with connect(env.store.db_path) as connection:
            connection.execute("UPDATE research_sources SET text_path=? WHERE id=?", (str(pointer), source["id"]))
    source = env.store.get_source(source["id"])
    with workspace_lease(env.store.root, tid):
        if invalid == "symlink":
            with pytest.raises(ValueError, match="symlink"):
                env.store.migrate_legacy_text(tid)
        else:
            env.store.migrate_legacy_text(tid)
            env.store.remove_legacy_text(tid)
            assert pointer.read_text() == ("private library data" if invalid == "outside" else "Saved report")
    assert outside.read_text() == "private library data"
    assert not env.store.scratch(tid).exists()


@pytest.mark.parametrize("symlink", ["file", "directory"])
def test_parser_artifact_symlinks_never_overwrite_outside_cache(tmp_path, monkeypatch, symlink):
    import fitz
    from app.rag import parsers
    monkeypatch.setattr(parsers, "_parse_pdf_with_docling", lambda **kwargs: None)
    monkeypatch.setattr(parsers, "_page_drawing_count", lambda page: 40)
    cache = tmp_path / "cache"
    cache.mkdir()
    pdf = cache / "download.pdf"
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((50, 50), "Native methodology provides independent evidence. " * 3)
        document.save(pdf)
    outside = tmp_path / "library"
    outside.mkdir()
    target = outside / "page_001.png"
    target.write_bytes(b"private library image")
    pages = cache / "artifacts" / "pages"
    pages.parent.mkdir()
    if symlink == "directory":
        pages.symlink_to(outside, target_is_directory=True)
    else:
        pages.mkdir()
        (pages / target.name).symlink_to(target)
    with pytest.raises(OSError):
        parse_pdf(pdf, cache)
    assert target.read_bytes() == b"private library image"
    assert list(outside.iterdir()) == [target]


@pytest.mark.parametrize("reverse", [False, True])
def test_unversioned_alias_cannot_bridge_known_explicit_revisions(env, reverse):
    tid = start(env)
    v1 = env.store.source(tid, dict(url="https://arxiv.org/abs/2401.12345v1"))
    latest_url = "https://arxiv.org/abs/2401.12345"
    latest = env.store.source(tid, dict(url=latest_url))
    v2 = env.store.reconcile_source(latest["id"], "https://arxiv.org/pdf/2401.12345v2")
    # Also replace its current URL with the unversioned alias: the durable URL
    # history, rather than only s.url, must protect the known explicit revision.
    env.store.reconcile_source(v2["id"], latest_url)
    with pytest.raises(ValueError, match="versions"):
        if reverse:
            env.store.reconcile_source(v2["id"], v1["url"])
        else:
            env.store.reconcile_source(v1["id"], latest_url)
    assert len(env.store.sources(tid)) == 2
    assert env.store.get_source(v1["id"])["id"] != env.store.get_source(v2["id"])["id"]


@pytest.mark.parametrize("duplicate_card", [False, True])
def test_merge_read_sources_keeps_fulltext_checkpoints_and_promotable_figures(env, monkeypatch, duplicate_card):
    tid = start(env)
    env.store.replace_subquestions(tid, [dict(text="Question about the shared encoder")])
    abstract = env.store.mark_source(env.store.source(tid, dict(url="https://resolver.example/abstract", kind="paper"))["id"],
                                     text="Original abstract observation. " * 12)
    env.store.save_spans(abstract, [dict(span("Original abstract observation."), source_id=abstract["id"])])
    calls = install_pdf(env, monkeypatch)
    with owned_runner(env, tid) as instance:
        pdf = asyncio.run(instance.read(dict(url="https://publisher.example/landing", kind="paper")))
        asset = env.store.assets(tid, pdf["id"])[0]
        assert pdf["label"] == "W2" and pdf["content_status"] == "full_text"
        if duplicate_card:
            env.store.add_card(tid, env.store.subquestions(tid)[0]["id"], abstract["id"], 1,
                dict(claim="The diagram has a shared encoder.", quote=asset["description"], stance="supports", confidence="high",
                     provenance=[dict(origin="native_page", source_id=abstract["id"], page=1, asset_id=None)]))
        env.store.add_card(tid, env.store.subquestions(tid)[0]["id"], pdf["id"], 1,
            dict(claim="The diagram has a shared encoder.", quote=asset["description"], stance="supports", confidence="high",
                 provenance=[dict(origin="vision", source_id=pdf["id"], page=1, asset_id=asset["id"])]))
        merged = env.store.reconcile_source(pdf["id"], abstract["url"], owner_fd=instance.owner_fd)
        assert merged["id"] == abstract["id"] and merged["label"] == "W1"
        assert merged["content_status"] == "full_text" and merged["acquisition"] == "parsed_pdf"
        assert merged["coverage"] == pdf["coverage"] and merged["revision"] == pdf["revision"]
        assert "Original abstract observation" in env.store.text(merged)
        assert "Late native evaluation" in env.store.text(merged)
        spans = env.store.spans(merged)
        assert {s["source_id"] for s in spans} == {merged["id"]}
        assert any(s["origin"] == "native_table" and s["page"] == 56 for s in spans)
        transferred = env.store.assets(tid)[0]
        assert Path(transferred["image_path"]).is_relative_to(env.store.source_folder(merged))
        assert Path(transferred["image_path"]).read_bytes() == b"retained-image"
        assert len(env.store.cards(tid)) == 1
        assert {p["source_id"] for p in env.store.cards(tid)[0]["provenance"]} == {merged["id"]}
        assert any(p.get("asset_id") == asset["id"] for p in env.store.cards(tid)[0]["provenance"])
        # Simulate a resume between native checkpoint and optional vision. Asset
        # IDs and descriptions must be reused after moving the manifest.
        env.store.content_metadata(merged["id"], content_status="full_text", acquisition="parsed_pdf",
                                   coverage=merged["coverage"], processing="native_complete")
        before = len(calls)
        resumed = asyncio.run(instance.read(merged))
        assert len(calls) == before and len(env.store.assets(tid)) == 1
        report = asyncio.run(write_report(tid, env.store, env.deps))
        assert f"/assets/{asset['id']}" in report
        assert "[W1]" in report and "[W2]" not in report
        env.tasks.save_report(tid, dict(text=report, sources=[]), "done")
        assert env.store.finalise(tid)
    assert not env.store.scratch(tid).exists()
    assert env.store.get(tid)["cleanup_completed"] == 1
    kept = env.store.assets(tid)[0]
    assert Path(kept["retained_path"]).read_bytes() == b"retained-image"
    assert env.store.get_source(pdf["id"])["spans_path"] is None
    assert resumed["id"] == abstract["id"]


@pytest.mark.parametrize("initial_status", ["abstract_only", "excerpt"])
def test_later_pdf_candidate_upgrades_once_preserving_identity_and_budget(env, monkeypatch, initial_status):
    tid = start(env)
    install_pdf(env, monkeypatch)
    landing_url = "https://journal.example/article"
    paywall = "https://publisher.example/paywall.pdf"
    open_pdf = "https://repository.example/open.pdf"
    calls = []
    async def fetch(url, **kwargs):
        calls.append(url)
        if url == open_pdf:
            kwargs["research_pdf_path"].write_bytes(b"%PDF-open-access")
            return FetchedDocument(url, url, "Full study", "", "pdf", saved_pdf=kwargs["research_pdf_path"])
        return FetchedDocument(url, url, "Landing", "Only abstract evidence. " * 30, "web",
                               pdf_links=(paywall,) if url == landing_url else ())
    monkeypatch.setattr(runner, "fetch_document", fetch)
    with owned_runner(env, tid) as instance:
        source = asyncio.run(instance.read(dict(url=landing_url, kind="paper")))
        env.store.content_metadata(source["id"], content_status=initial_status, acquisition="unverified_html")
        assert env.store.get(tid)["usage"]["pages"] == 1
        # Rediscovering a paywall must not spend another page or fetch it again.
        asyncio.run(instance.read(dict(url=landing_url, kind="paper", pdf_url=paywall)))
        assert calls == [landing_url, paywall]
        # Candidate persistence happens in source(), as with a later paper search.
        env.store.source(tid, dict(url=landing_url, kind="paper", pdf_url=open_pdf))
    # New runner/store proves attempt checkpoints and the new candidate survive resume.
    with owned_runner(env, tid) as instance:
        upgraded = asyncio.run(instance.read(dict(url=landing_url, kind="paper")))
        assert upgraded["id"] == source["id"] and upgraded["label"] == source["label"]
        assert upgraded["content_status"] == "full_text"
        assert env.store.get(tid)["usage"]["pages"] == 2
        assert upgraded["pdf_attempts"] == [paywall, open_pdf]
        assert calls == [landing_url, paywall, landing_url, open_pdf]
        asyncio.run(instance.read(upgraded))
        assert calls == [landing_url, paywall, landing_url, open_pdf]
        assert env.store.get(tid)["usage"]["pages"] == 2
        assert len(env.store.sources(tid)) == 1


@pytest.mark.parametrize("stop", ["deadline", "finish", "cancel", "ownership"])
def test_vision_scheduler_wait_observes_deadline_finish_and_cancellation(env, monkeypatch, stop):
    from app.llm.scheduler import LLMScheduler
    tid = start(env)
    asset = make_asset(env, tid)
    source = env.store.get_source(asset["source_id"])
    figure = dict(image_path=asset["image_path"], caption=asset["caption"], metadata=asset["metadata"],
                  extraction_method="pymupdf_caption_crop", page_number=1)
    scheduler = LLMScheduler(max_concurrency=1)
    monkeypatch.setattr(runner, "LLM_SCHEDULER", scheduler)
    dispatched = []
    async def forbidden(*args, **kwargs):
        dispatched.append(args)
        raise AssertionError("Vision must not dispatch while waiting for a permit")
    monkeypatch.setattr(runner, "run_pdf_operation", forbidden)
    async def exercise(instance):
        async with scheduler.background():
            job = asyncio.create_task(instance.describe_assets(source, {asset["id"]: figure}, [],
                                      env.store.source_folder(source) / "download.pdf"))
            # Let it enter the occupied scheduler before triggering the stop.
            await asyncio.sleep(0.02)
            assert not job.done()
            if stop == "deadline":
                instance.deadline = runner.time.monotonic() + 0.02
                expected = runner.ResearchDeadline
            elif stop == "finish":
                env.store.update(tid, user_finish=1)
                expected = runner.ResearchFinished
            elif stop == "ownership":
                env.deps.lease_valid = lambda: False
                expected = runner._Halted
            else:
                job.cancel()
                expected = asyncio.CancelledError
            with pytest.raises(expected):
                await asyncio.wait_for(job, 30)
        # No abandoned acquisition task can steal a permit after stopping.
        async with asyncio.timeout(30):
            async with scheduler.background():
                pass
    with owned_runner(env, tid) as instance:
        asyncio.run(exercise(instance))
    assert dispatched == []
    assert env.store.assets(tid)[0]["state"] == "pending"
    with connect(env.store.db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM research_dispatches WHERE task_id=?", (tid,)).fetchone()[0] == 0


def test_artifact_writes_follow_trusted_ancestor_links_only(tmp_path, monkeypatch):
    """Library ingest keeps working under a symlinked data directory and under
    root-owned system links (macOS /tmp, /var); other links are still refused."""
    import os
    from types import SimpleNamespace
    from app.rag import artifact_io

    real = tmp_path / "real-data"
    real.mkdir()
    data_link = tmp_path / "data"
    data_link.symlink_to(real, target_is_directory=True)
    monkeypatch.setattr("app.core.config.get_settings", lambda: SimpleNamespace(data_dir=data_link))
    artifact_io.write_artifact_bytes(data_link / "visual" / "doc" / "page_001.png", b"png")
    assert (real / "visual" / "doc" / "page_001.png").read_bytes() == b"png"

    # A user-owned link below the data directory is not configuration: refused.
    outside = tmp_path / "library"
    outside.mkdir()
    (real / "visual" / "evil").symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        artifact_io.write_artifact_bytes(data_link / "visual" / "evil" / "x.png", b"x")
    assert list(outside.iterdir()) == []

    if os.path.islink("/tmp") and os.lstat("/tmp").st_uid == 0:
        target = Path("/tmp") / f"aya-artifact-io-{os.getpid()}" / "a.txt"
        try:
            artifact_io.write_artifact_text(target, "ok")
            assert target.read_text() == "ok"
        finally:
            target.unlink(missing_ok=True)
            target.parent.rmdir()


def _figure_page(two_columns):
    import fitz
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    body = "Body text of the paper that runs on for a whole line in this column. " * 2
    if two_columns:
        for y in range(60, 760, 40):
            page.insert_textbox(fitz.Rect(40, y, 290, y + 36), body, fontsize=8)        # left column text
        page.draw_rect(fitz.Rect(320, 80, 540, 200), color=(0, 0, 1), fill=(0.8, 0.8, 1))
        page.insert_text((548, 140), "Label", fontsize=7)                              # label outside the box
        page.insert_text((320, 225), "Fig. 1: A right-column figure.", fontsize=8)
        for y in range(240, 760, 40):
            page.insert_textbox(fitz.Rect(305, y, 555, y + 36), body, fontsize=8)
        caption = "Fig. 1: A right-column figure."
    else:
        page.draw_rect(fitz.Rect(150, 80, 450, 200), color=(0, 0, 1), fill=(0.8, 0.8, 1))
        page.insert_text((72, 225), "Fig. 1. Model.", fontsize=8)                     # short, left-aligned
        for y in range(240, 760, 40):
            page.insert_textbox(fitz.Rect(72, y, 523, y + 36), body, fontsize=8)
        caption = "Fig. 1. Model."
    return document, page, caption


def test_figure_crop_stays_in_its_column_and_keeps_labels():
    from app.rag.parsers import _caption_figure_crop_rect, _find_caption_rect
    document, page, caption = _figure_page(two_columns=True)
    with document:
        crop = _caption_figure_crop_rect(page, _find_caption_rect(page, caption))
        assert crop.x0 >= 290                      # none of the left column's text
        assert crop.x0 <= 320 and crop.x1 >= 548   # the whole drawing and its label
        assert crop.y0 <= 80 and crop.y1 <= 216


def test_single_column_figure_with_left_aligned_caption_is_not_cut_in_half():
    from app.rag.parsers import _caption_figure_crop_rect, _find_caption_rect
    document, page, caption = _figure_page(two_columns=False)
    with document:
        crop = _caption_figure_crop_rect(page, _find_caption_rect(page, caption))
        assert crop.x0 <= 150 and crop.x1 >= 450


def test_placeholder_titles_take_the_pdf_title(tmp_path):
    import pymupdf

    for title in ["Client Challenge", "Just a moment...", "Attention Required! | Cloudflare", "", "https://x.org/a.pdf"]:
        assert runner.placeholder_title(title)
    assert not runner.placeholder_title("[PDF] Quantifying the Sim-To-Real Gap in UAV Disturbance Rejection")
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 90), "A Concise Introduction to POMDPs", fontsize=22)
    page.insert_text((72, 130), "Frans Oliehoek and Christopher Amato", fontsize=11)
    page.insert_text((72, 160), "Abstract. Body text follows here.", fontsize=10)
    path = tmp_path / "book.pdf"
    document.save(path)
    assert runner.pdf_title(path) == "A Concise Introduction to POMDPs"
    document = pymupdf.open(path)
    document.set_metadata({"title": "Metadata Title Of The Book"})
    document.save(tmp_path / "meta.pdf")
    assert runner.pdf_title(tmp_path / "meta.pdf") == "Metadata Title Of The Book"
    assert runner.pdf_title(tmp_path / "missing.pdf") is None


def test_two_captions_of_one_figure_share_its_crop(tmp_path):
    import pymupdf

    from app.rag.parsers import ParsedFigure, ParsedPage, _extract_pdf_caption_crops

    document = pymupdf.open()
    page = document.new_page()
    page.draw_rect(pymupdf.Rect(150, 80, 450, 300), color=(0, 0, 1), fill=(0.8, 0.9, 1))
    page.insert_text((150, 320), "Figure 1. A multi-UAV semantic network.", fontsize=10)
    path = tmp_path / "paper.pdf"
    document.save(path)
    captions = [ParsedFigure(figure_index=0, page_number=1, caption="Figure 1. A multi-UAV semantic network.",
                             image_path=None, visual_summary=None, extraction_method="caption_regex"),
                ParsedFigure(figure_index=1, page_number=1, caption="Figure 1. A multi-UAV",
                             image_path=None, visual_summary=None, extraction_method="caption_regex")]
    figures = _extract_pdf_caption_crops(path=path, artifact_dir=tmp_path / "art", vision_summarizer=None,
                                         pages=[ParsedPage(page_number=1, text="Figure 1. A multi-UAV semantic network.")],
                                         caption_figures=captions)
    assert [f.caption for f in figures] == [c.caption for c in captions]
    assert figures[0].image_path and figures[1].image_path == figures[0].image_path
    assert figures[1].metadata["caption_alias_of"] == figures[0].caption
