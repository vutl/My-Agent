import json
from pathlib import Path

import pytest

from app.services.research_report_files import export_report


def publish(tmp_path, **changes):
    values = dict(workspace=tmp_path, task_id="task-1", report="# Findings\nNative result. [W1]\n",
                  evidence="# Evidence\nW1: retained quote\n", status="interim")
    return export_report(**{**values, **changes})


def test_report_pair_and_manifest_are_complete_and_idempotent(tmp_path):
    first = publish(tmp_path)
    assert first == publish(tmp_path)
    assert first.report.parent == tmp_path / "reports/task-1"
    manifest = json.loads(first.manifest.read_text())
    assert manifest["status"] == "interim"
    assert manifest["schema_version"] == "research-report-files-v1"
    assert first.evidence.read_text().startswith("# Evidence")
    assert not list((tmp_path / "reports").glob(".research-report-*"))


def test_different_export_never_overwrites_existing_report(tmp_path):
    first = publish(tmp_path)
    with pytest.raises(FileExistsError):
        publish(tmp_path, report="# A different answer")
    with pytest.raises(FileExistsError):
        publish(tmp_path, status="verified")
    assert first.report.read_text() == "# Findings\nNative result. [W1]\n"


@pytest.mark.parametrize("task_id", ["../escape", "/tmp/escape", "a/b", "", "x" * 129])
def test_question_or_source_paths_cannot_be_task_identity(tmp_path, task_id):
    with pytest.raises(ValueError):
        publish(tmp_path, task_id=task_id)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("where", ["reports", "reports/task-1"])
def test_symlink_export_directory_is_rejected(tmp_path, where):
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside"
    outside.mkdir()
    target = workspace / where
    target.parent.mkdir(parents=True)
    target.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        publish(workspace)
    assert not list(outside.iterdir())


def test_damaged_or_symlinked_export_cannot_be_treated_as_success(tmp_path):
    files = publish(tmp_path)
    files.evidence.unlink()
    outside = tmp_path / "private.txt"
    outside.write_text("private")
    files.evidence.symlink_to(outside)
    with pytest.raises(ValueError):
        publish(tmp_path)
    assert outside.read_text() == "private"


def test_write_failure_cleans_staging_and_publishes_nothing(tmp_path, monkeypatch):
    original = Path.open

    def failing(path, *args, **kwargs):
        if path.name == "evidence.md":
            raise OSError("simulated disk failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing)
    with pytest.raises(OSError):
        publish(tmp_path)
    assert not list((tmp_path / "reports").iterdir())


def test_report_files_are_outside_run_scratch_and_preserve_markdown(tmp_path):
    report = "# Báo cáo\n\nUnicode, quotes, [W1], and equations $x^2$.\n"
    files = publish(tmp_path, report=report, status="partial")
    assert files.report.read_text() == report
    assert "research/" not in str(files.report.relative_to(tmp_path))


def test_versioned_exports_preserve_prior_snapshots(tmp_path):
    partial = publish(tmp_path, revision="a" * 64, status="partial")
    final = publish(tmp_path, revision="b" * 64, report="# Completed", status="verified")
    assert partial.report != final.report and partial.report.read_text().startswith("# Findings")
    assert partial.report.parent.parent == final.report.parent.parent
    with pytest.raises(FileExistsError):
        publish(tmp_path, revision="a" * 64, report="# Not the same snapshot", status="verified")


def test_v2_hashes_outcome_and_immutable_reuse(tmp_path, monkeypatch):
    import hashlib
    from app.services import research_report_files
    files = publish(tmp_path, typst='#text("Report")')
    manifest = json.loads(files.manifest.read_text())
    assert manifest["schema_version"] == "research-report-files-v2"
    assert manifest["renderer_policy"] and manifest["typst_input_sha256"]
    assert manifest["typst_sha256"] == hashlib.sha256(files.typst.read_bytes()).hexdigest()
    assert manifest["pdf_sha256"] == hashlib.sha256(files.pdf.read_bytes()).hexdigest()
    assert manifest["pdf_status"] == "available" and manifest["pdf_reason"] is None
    def forbidden(**kwargs):
        raise AssertionError("Immutable reuse must not run the compiler")
    monkeypatch.setattr(research_report_files, "compile_report", forbidden)
    assert publish(tmp_path, typst='#text("Report")') == files


@pytest.mark.parametrize("artifact", ["typst", "pdf"])
def test_v2_rejects_corruption_and_symlink_flags(tmp_path, monkeypatch, artifact):
    files = publish(tmp_path, typst='#text("Report")')
    path = getattr(files, artifact)
    original = Path.is_symlink
    with monkeypatch.context() as patch:
        patch.setattr(Path, "is_symlink", lambda self: self == path or original(self))
        with pytest.raises(ValueError, match="Unsafe report export file"):
            publish(tmp_path, typst='#text("Report")')
    path.write_bytes(b"corrupt")
    with pytest.raises(FileExistsError):
        publish(tmp_path, typst='#text("Report")')


@pytest.mark.parametrize("artifact", ["report.typ", "report.pdf", "manifest.json"])
@pytest.mark.parametrize("reuse", [False, True])
def test_all_artifacts_are_fenced_before_publication(tmp_path, artifact, reuse):
    from app.services.research_report_files import prepare_report
    kwargs = dict(workspace=tmp_path, task_id="fenced", report="Report", evidence="Evidence", status="verified", typst="Report")
    if reuse:
        export_report(**kwargs)
    prepared = prepare_report(**kwargs)
    folder = prepared.files.report.parent if reuse else prepared.staging
    try:
        (folder / artifact).write_bytes(b"changed after validation")
        with pytest.raises(FileExistsError, match="changed before publication"):
            prepared.publish()
    finally:
        prepared.discard()
    assert not list(tmp_path.rglob(".research-report-*"))


def test_compiler_filesystem_failure_is_not_pdf_unavailability(tmp_path, monkeypatch):
    from app.services import research_report_files
    def failed(**kwargs):
        raise OSError("disk is full")
    monkeypatch.setattr(research_report_files, "compile_report", failed)
    with pytest.raises(OSError, match="disk is full"):
        publish(tmp_path, typst="Report")
    assert not list(tmp_path.rglob("manifest.json")) and not list(tmp_path.rglob(".research-report-*"))
