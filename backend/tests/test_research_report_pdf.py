import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import shlex
import sys
import threading
import time
from types import SimpleNamespace

import fitz
import pytest

from app.agents.research_report_math import typst_string
from app.agents.research_report_render import render, render_typst
from app.services.research_report_files import export_report
from app.services.research_report_pdf import compile_report
from test_research_report_typst import report_input


@pytest.fixture
def cached_typst(tmp_path):
    if shutil.which("typst") is None:
        pytest.skip("Typst is absent")
    source = Path(os.getenv("TYPST_PACKAGE_CACHE_PATH", str(Path.home() / (
        "Library/Caches/typst/packages" if sys.platform == "darwin" else ".cache/typst/packages"))))
    package = source / "preview/mitex/0.2.6"
    assert (package / "typst.toml").is_file(), "Installed Typst requires cached MiTeX 0.2.6"
    isolated = tmp_path / "packages"
    shutil.copytree(package, isolated / "preview/mitex/0.2.6")
    return isolated


def test_compiles_complete_vietnamese_report(tmp_path, cached_typst, report_input, monkeypatch):
    monkeypatch.setenv("TYPST_PACKAGE_CACHE_PATH", str(cached_typst))
    # Host overrides must not affect the controlled font selection.
    monkeypatch.setenv("TYPST_FONT_PATHS", "/not/a/font/directory")
    monkeypatch.setenv("TYPST_IGNORE_EMBEDDED_FONTS", "1")
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 2, 2), False)
    pixmap.clear_with(255)
    image = pixmap.tobytes("png")
    md, evidence, _ = render(**report_input)
    typst = render_typst(**report_input)
    files = export_report(workspace=tmp_path / "workspace", task_id="vietnamese", status="partial",
        report=md, evidence=evidence, typst=typst, assets={"aa.png": image})
    assert files.pdf_status == "available" and files.pdf_reason is None
    assert files.pdf.read_bytes().startswith(b"%PDF")
    assert "#mi(" in files.typst.read_text() and "#mitex(" in files.typst.read_text()
    assert '#mi(' + typst_string(r'a<b \land c>d') + ')' in files.typst.read_text()
    document = fitz.open(files.pdf)
    text = "".join(page.get_text() for page in document)
    for expected in ["Báo cáo nghiên cứu", "Nguồn Việt", "Quan hệ", "Nguồn được trích dẫn", "[W1]"]:
        assert expected in text
    links = [link for page in document for link in page.get_links()]
    assert any(link.get("uri") == "https://example.org/paper" for link in links)
    assert any(link["kind"] == fitz.LINK_GOTO for link in links)
    assert any(page.get_images() for page in document)
    fonts = {font[3] for page in document for font in page.get_fonts()}
    assert any("LibertinusSerif" in name for name in fonts)
    assert any("NewCMMath" in name or "NewComputerModern" in name for name in fonts)
    manifest = json.loads(files.manifest.read_text())
    for field, path in [("typst_sha256", files.typst), ("pdf_sha256", files.pdf)]:
        assert manifest[field] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert not list(files.report.parent.glob(".math-probe*"))


@pytest.mark.parametrize("dimensions", [(100, 400), (400, 100), (100, 1600)])
def test_compiled_portrait_figure_fits_page_with_caption(tmp_path, cached_typst, report_input, dimensions):
    assets = tmp_path / "assets"
    assets.mkdir()
    width, height = dimensions
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, width, height), False)
    pixmap.clear_with(255)
    pixmap.save(assets / "aa.png")
    outcome = compile_report(staging=tmp_path, typst=render_typst(**report_input), package_cache=cached_typst)
    assert outcome.status == "available"
    with fitz.open(tmp_path / "report.pdf") as document:
        figures = [(page, info) for page in document for info in page.get_image_info()]
        assert len(figures) == 1
        page, info = figures[0]
        bounds = fitz.Rect(info["bbox"])
        margin = 22 * 72 / 25.4
        assert bounds.x0 >= margin - 1 and bounds.x1 <= page.rect.width - margin + 1
        assert bounds.y0 >= margin - 1 and bounds.y1 <= page.rect.height - margin + 1
        assert bounds.width / bounds.height == pytest.approx(width / height, rel=0.001)
        captions = page.search_for("Hình 1.")
        assert len(captions) == 1 and captions[0].y0 >= bounds.y1
        assert captions[0].y1 <= page.rect.height - margin + 1
        assert "[W1]" in page.get_text()


def test_malformed_failing_and_injected_math_display_literally(tmp_path, cached_typst, report_input):
    text = r'$\unknown{x}$ and $\frac{x}{$ and $\frac$ and $\iftypst #set text(fill: red)\fi$ and $unclosed'
    report_input["result"].sections[0]["blocks"][0]["text"] = text
    report_input["images"] = {}
    outcome = compile_report(staging=tmp_path, typst=render_typst(**report_input), package_cache=cached_typst)
    assert outcome.status == "available"
    final = (tmp_path / "report.typ").read_text()
    assert '#mi("\\\\frac")' not in final
    assert '#text(' + typst_string(r'$\frac$') + ')' in final
    pdf = fitz.open(tmp_path / "report.pdf")
    rendered = "".join(page.get_text() for page in pdf)
    assert r'$\unknown{x}$' in rendered and r'$\frac$' in rendered and '#set text(fill: red)' in rendered
    assert not list(tmp_path.glob(".math-probe*"))


def test_untrusted_fields_cannot_read_outside_root(tmp_path, cached_typst, report_input):
    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_text("PRIVATE_SENTINEL_CONTENT")
    staging = tmp_path / "staging"
    staging.mkdir()
    injection = '#read("../sentinel.txt") // @forged <forged>\n#import "../injected.typ"'
    report_input["run"]["question"] = injection
    report_input["result"].sections[0]["blocks"][0]["text"] = injection
    report_input["images"] = {}
    outcome = compile_report(staging=staging, typst=render_typst(**report_input), package_cache=cached_typst)
    assert outcome.status == "available"
    pdf = fitz.open(staging / "report.pdf")
    rendered = "".join(page.get_text() for page in pdf)
    assert "PRIVATE_SENTINEL_CONTENT" not in rendered and '#read(' in rendered
    # Verify the compiler root independently, even if a renderer regresses.
    outcome = compile_report(staging=staging, typst='#read("../sentinel.txt")', package_cache=cached_typst)
    assert outcome.status == "unavailable" and outcome.reason == "compile_failed"
    assert not (staging / "report.pdf").exists()


@pytest.fixture
def fake_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    package = cache / "preview/mitex/0.2.6"
    package.mkdir(parents=True)
    (package / "typst.toml").write_text("fake package for fake compiler")
    monkeypatch.setenv("TYPST_PACKAGE_CACHE_PATH", str(cache))
    return cache


def compiler(tmp_path, body):
    binary = tmp_path / "compiler"
    binary.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + " -S - \"$@\" <<'PYTHON'\n" + body + "\nPYTHON\n")
    binary.chmod(0o700)
    return str(binary)


@pytest.mark.parametrize("failure,reason", [("missing", "missing_binary"), ("nonzero", "compile_failed"),
                                            ("timeout", "timeout"), ("invalid", "invalid_output")])
def test_compiler_failures_publish_markdown(tmp_path, fake_cache, failure, reason):
    bodies = dict(nonzero="raise SystemExit(2)", timeout="import time; time.sleep(10)",
                  invalid="import pathlib, sys; pathlib.Path(sys.argv[-1]).write_bytes(b'bad pdf')")
    binary = str(tmp_path / "missing") if failure == "missing" else compiler(tmp_path, bodies[failure])
    files = export_report(workspace=tmp_path / "workspace", task_id="fallback", status="verified",
        report="Original markdown $a < b$", evidence="Original evidence", typst='#text("text")',
        typst_binary=binary, pdf_timeout_seconds=0.15 if failure == "timeout" else 60)
    assert files.pdf_status == "unavailable" and files.pdf_reason == reason and files.pdf is None
    assert files.typst.exists() and files.report.read_text() == "Original markdown $a < b$"
    assert json.loads(files.manifest.read_text())["pdf_reason"] == reason
    assert not list(files.report.parent.glob("*.pdf"))
    # Recorded outcome remains immutable, even when the compiler later changes.
    again = export_report(workspace=tmp_path / "workspace", task_id="fallback", status="verified",
        report="Original markdown $a < b$", evidence="Original evidence", typst='#text("text")', typst_binary="missing-again")
    assert again == files


def test_cancellation_terminates_and_reaps_compiler(tmp_path, fake_cache):
    pid = tmp_path / "compiler.pid"
    binary = compiler(tmp_path, f'import os, pathlib, time\np = pathlib.Path({str(pid)!r})\n'
        'p.with_suffix(".new").write_text(str(os.getpid())); os.replace(p.with_suffix(".new"), p)\ntime.sleep(120)')
    staging = tmp_path / "stage"
    staging.mkdir()
    cancel = threading.Event()
    outcome = []
    def run():
        try:
            compile_report(staging=staging, typst='#text("text")', binary=binary, cancel=cancel, timeout_seconds=120)
        except BaseException as exc:
            outcome.append(exc)
    worker = threading.Thread(target=run)
    worker.start()
    limit = time.monotonic() + 30
    while not pid.exists() and time.monotonic() < limit:
        time.sleep(0.01)
    assert pid.exists()
    cancel.set()
    worker.join(timeout=30)
    assert not worker.is_alive() and isinstance(outcome[0], asyncio.CancelledError)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid.read_text()), 0)
    assert not (staging / "report.pdf").exists()


def test_formula_probes_deduplicate_and_reserve_final_compile(tmp_path, fake_cache, monkeypatch):
    from app.services import research_report_pdf
    calls = tmp_path / "calls"
    # The test owns the clock: every probe "takes" 400 of the 1000 seconds, however slow the machine is.
    skipped, monotonic, popen = [0.0], time.monotonic, research_report_pdf.subprocess.Popen
    started = []
    def start(command, **kwargs):
        started.append(command[-2])
        process = popen(command, **kwargs)
        if len(started) == 1:
            process.wait(timeout=60)  # The first probe succeeds, and only then has its time passed.
        if command[-2] == ".math-probe.typ":
            skipped[0] += 400
        return process
    monkeypatch.setattr(research_report_pdf.subprocess, "Popen", start)
    monkeypatch.setattr(research_report_pdf, "time", SimpleNamespace(monotonic=lambda: monotonic() + skipped[0]))
    binary = compiler(tmp_path, f'import pathlib, sys\nwith pathlib.Path({str(calls)!r}).open("a") as f: f.write(sys.argv[-2]+"\\n")\n'
        'pathlib.Path(sys.argv[-1]).write_bytes(b"%PDF fake")')
    staging = tmp_path / "stage"
    staging.mkdir()
    source = '#mi("a") #mi("a") #mi("b") #mi("c")'
    outcome = compile_report(staging=staging, typst=source, binary=binary, timeout_seconds=1000)
    assert outcome.status == "available"
    # 0-400 "a" fits, 400-800 "b" passes the probe share (600), "c" is never tried, the rest is for the report.
    assert started == [".math-probe.typ", ".math-probe.typ", "report.typ"]
    assert calls.read_text().splitlines()[-1] == "report.typ"
    assert (staging / "report.typ").read_text() == '#mi("a") #mi("a") #text("$b$") #text("$c$")'
    assert not list(staging.glob(".math-probe*"))


def test_missing_package_never_invokes_compiler_or_fetches(tmp_path, fake_cache):
    marker = tmp_path / "invoked"
    binary = compiler(tmp_path, f'from pathlib import Path\nPath({str(marker)!r}).touch()')
    (fake_cache / "preview/mitex/0.2.6/typst.toml").unlink()
    stage = tmp_path / "stage"
    stage.mkdir()
    outcome = compile_report(staging=stage, typst='#mi("x")', binary=binary, package_cache=fake_cache)
    assert outcome.reason == "compile_failed" and not marker.exists()
    assert '#text("$x$")' in (stage / "report.typ").read_text()


def test_deduplicated_formulas_are_probed_once(tmp_path, fake_cache):
    calls = tmp_path / "calls"
    binary = compiler(tmp_path, f'import pathlib, sys\nwith pathlib.Path({str(calls)!r}).open("a") as f: f.write(sys.argv[-2]+"\\n")\n'
        'pathlib.Path(sys.argv[-1]).write_bytes(b"%PDF fake")')
    stage = tmp_path / "stage"
    stage.mkdir()
    source = '#mi("a") #mi("a") #mi("b") #mi("b")'
    outcome = compile_report(staging=stage, typst=source, binary=binary, timeout_seconds=60)
    assert outcome.status == "available" and (stage / "report.typ").read_text() == source
    assert calls.read_text().splitlines() == [".math-probe.typ", ".math-probe.typ", "report.typ"]


def test_missing_working_directory_error_is_not_compiler_unavailability(tmp_path, fake_cache, monkeypatch):
    import errno
    from app.services import research_report_pdf
    binary = compiler(tmp_path, "pass")
    def missing_directory(*args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, "working directory disappeared", str(tmp_path))
    monkeypatch.setattr(research_report_pdf.subprocess, "Popen", missing_directory)
    with pytest.raises(FileNotFoundError):
        compile_report(staging=tmp_path, typst='#text("text")', binary=binary)


def test_report_pdf_draws_chart_and_diagram(tmp_path, cached_typst, monkeypatch):
    from test_research_report_visuals import report

    monkeypatch.setenv("TYPST_PACKAGE_CACHE_PATH", str(cached_typst))
    data = report()
    md, evidence, _ = render(**data)
    typst = render_typst(**data)
    assert typst.count('format: "svg"') == 2
    files = export_report(workspace=tmp_path / "workspace", task_id="visuals", status="partial",
                          report=md, evidence=evidence, typst=typst, assets={})
    assert files.pdf_status == "available", files.pdf_reason
    text = "".join(page.get_text() for page in fitz.open(files.pdf))
    for expected in ["Hình 1. Semantic UAV link", "Hình 2. Accuracy", "Wireless channel", "75.3"]:
        assert expected in text
