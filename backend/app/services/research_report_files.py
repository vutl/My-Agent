"""Atomic, idempotent exports of reports and retained evidence, not source caches.

This module does not judge report quality or mutate the library/database. The
writer supplies already-rendered Markdown; a manifest records exactly what was
exported. All files are committed together outside research scratch storage.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile


@dataclass(frozen=True)
class ReportFiles:
    report: Path
    evidence: Path
    manifest: Path


@dataclass
class PreparedReport:
    files: ReportFiles
    publish_callback: Callable[[], ReportFiles]
    staging: Path | None = None

    def publish(self):
        return self.publish_callback()

    def discard(self):
        if self.staging is not None and self.staging.exists():
            shutil.rmtree(self.staging)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sync_directory(path: Path):
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _owned_directory(path: Path, root: Path) -> Path:
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError("Report export path escapes the configured workspace")
    if path.exists() and not path.is_dir():
        raise ValueError("Report export path is not a directory")
    return path


def prepare_report(
    *, workspace: Path, task_id: str, report: str, evidence: str,
    status: str, created_at: datetime | None = None, assets: dict[str, bytes] | None = None,
    provenance: dict | None = None,
    revision: str | None = None,
) -> PreparedReport:
    """Prepare a report pair atomically; never overwrite a different report.

    task_id is an internal durable identity, never a question-derived path.
    Status is explicit: an interim/partial export must not masquerade as a
    verified synthesis. Repeating the exact export returns its existing files.
    """
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", task_id):
        raise ValueError("Invalid research task identity")
    if revision is not None and not re.fullmatch(r"[a-f0-9]{64}", revision):
        raise ValueError("Invalid report export revision")
    if status not in {"interim", "partial", "verified"}:
        raise ValueError("Invalid report status")
    if not isinstance(report, str) or not report.strip() or not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("Report and evidence Markdown must be nonempty")
    assets = assets or {}
    if any(not re.fullmatch(r"[a-f0-9]+\.(png|jpg|jpeg|webp)", name) or not isinstance(data, bytes) or not data
           for name, data in assets.items()):
        raise ValueError("Invalid retained report asset")
    root = Path(workspace).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    reports = _owned_directory(root / "reports", root)
    reports.mkdir(exist_ok=True)
    _sync_directory(root)
    task_folder = _owned_directory(reports / task_id, root)
    if revision is not None:
        task_folder.mkdir(exist_ok=True)
        _sync_directory(reports)
    parent = task_folder if revision is not None else reports
    target = _owned_directory(task_folder / revision, root) if revision is not None else task_folder
    expected = {"schema_version": "research-report-files-v1", "task_id": task_id,
                "status": status, "report_sha256": _digest(report),
                "evidence_sha256": _digest(evidence)}
    if revision is not None:
        expected["revision"] = revision
    if assets:
        expected["assets"] = {name: hashlib.sha256(data).hexdigest() for name, data in assets.items()}
    if provenance is not None:
        # Snapshot through JSON so a mutable caller object cannot change the
        # expected manifest while a concurrent export is being checked.
        expected["provenance"] = json.loads(json.dumps(provenance, ensure_ascii=False, allow_nan=False))

    def existing() -> ReportFiles:
        _owned_directory(target, root)
        paths = ReportFiles(target / "report.md", target / "evidence.md", target / "manifest.json")
        for path in (paths.report, paths.evidence, paths.manifest):
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise ValueError("Unsafe report export file")
        saved = json.loads(paths.manifest.read_text(encoding="utf-8"))
        if (any(saved.get(key) != value for key, value in expected.items())
                or _digest(paths.report.read_text(encoding="utf-8")) != expected["report_sha256"]
                or _digest(paths.evidence.read_text(encoding="utf-8")) != expected["evidence_sha256"]):
            raise FileExistsError("A different or damaged export already exists for this task")
        if saved.get("assets", {}) != expected.get("assets", {}):
            raise FileExistsError("Different retained assets already exist for this task")
        if saved.get("provenance") != expected.get("provenance"):
            raise FileExistsError("Different report provenance already exists for this task")
        if assets:
            _owned_directory(target / "assets", root)
        for name, data in assets.items():
            path = target / "assets" / name
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(data).digest():
                raise FileExistsError("Retained report asset is unsafe or damaged")
        return paths

    paths = ReportFiles(target / "report.md", target / "evidence.md", target / "manifest.json")
    if target.exists():
        existing()  # Hash orphaned/existing revisions before entering the DB lock.
        checked = [paths.report, paths.evidence, paths.manifest] + [target / "assets" / name for name in assets]
        def signature(path):
            stat = path.lstat()
            return (stat.st_dev, stat.st_ino, stat.st_mode, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        signatures = {path: signature(path) for path in checked}
        def unchanged():
            _owned_directory(target, root)
            if any(path.is_symlink() or signature(path) != saved for path, saved in signatures.items()):
                raise FileExistsError("Validated report revision changed before publication")
            return paths
        return PreparedReport(paths, unchanged)
    staging = Path(tempfile.mkdtemp(prefix=".research-report-", dir=parent))
    try:
        metadata = {**expected, "created_at": (created_at or datetime.now(UTC)).isoformat()}
        if assets:
            (staging / "assets").mkdir()
            for name, data in assets.items():
                with (staging / "assets" / name).open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
            _sync_directory(staging / "assets")
        for name, text in (("report.md", report), ("evidence.md", evidence),
                           ("manifest.json", json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")):
            with (staging / name).open("x", encoding="utf-8") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
        _sync_directory(staging)
        def publish():
            # Explicit no-overwrite check, including empty directories/symlinks.
            _owned_directory(parent, root)
            _owned_directory(staging, root)
            if target.exists() or target.is_symlink():
                raise FileExistsError("Report revision appeared after preparation; revalidate before publication")
            staging.rename(target)
            _sync_directory(parent)
            return paths
        return PreparedReport(paths, publish, staging)
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


def export_report(**kwargs):
    """Compatibility entry point for standalone exports without task publication."""
    prepared = prepare_report(**kwargs)
    try:
        try:
            return prepared.publish()
        except FileExistsError:
            # A concurrent standalone export may have won the rename. Hash it
            # outside any task transaction before adopting an exact match.
            retry = prepare_report(**kwargs)
            try:
                return retry.publish()
            finally:
                retry.discard()
    finally:
        prepared.discard()
