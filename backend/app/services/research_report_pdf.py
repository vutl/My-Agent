"""Bounded, cancellable offline Typst compilation of renderer-owned documents."""
import asyncio
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from app.agents.research_report_math import admit, typst_string


MATH_CALL = re.compile(r'#(mi|mitex)\(("(?:\\.|[^"\\])*")\)')


@dataclass(frozen=True)
class PDFOutcome:
    status: str
    reason: str | None = None


def _string(value):
    return re.sub(r'\\(?:u\{([a-f0-9]+)\}|(["\\]))',
                  lambda m: chr(int(m[1], 16)) if m[1] else m[2], value[1:-1])


def _stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
    process.wait()


def _compile(binary, staging, source, output, deadline, cancel, environment, cache):
    if cancel is not None and cancel.is_set():
        raise asyncio.CancelledError
    if time.monotonic() >= deadline:
        return "timeout"
    try:
        process = subprocess.Popen([binary, "compile", "--root", str(staging),
            "--ignore-system-fonts", "--package-path", str(cache), "--package-cache-path", str(cache),
            source, output], cwd=staging, env=environment,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError as exc:
        if exc.filename is not None and os.fspath(exc.filename) != os.fspath(binary):
            raise  # A missing working directory is a filesystem failure.
        return "missing_binary"
    try:
        while True:
            if cancel is not None and cancel.is_set():
                raise asyncio.CancelledError
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "timeout"
            try:
                code = process.wait(timeout=min(0.05, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
        if code:
            return "compile_failed"
        path = staging / output
        if not path.is_file() or path.is_symlink() or path.read_bytes()[:4] != b"%PDF":
            return "invalid_output"
        return None
    finally:
        _stop(process)


def compile_report(*, staging, typst, binary="typst", timeout_seconds=20, deadline=None,
                   cancel=None, package_cache=None):
    """Write final report.typ and PDF, with literal fallback per failed formula.

    A single total deadline covers deduplicated probes and the final compile.
    Filesystem errors and cancellation propagate; compiler outcomes are bounded.
    Cache existence is checked before invocation so Typst never downloads here.
    """
    staging = Path(staging).resolve()
    started = time.monotonic()
    deadline = min(deadline if deadline is not None else float("inf"), started + timeout_seconds)
    source_path, pdf_path = staging / "report.typ", staging / "report.pdf"
    environment = {key: value for key, value in os.environ.items() if not key.startswith("TYPST_")}
    if package_cache is None:
        package_cache = os.getenv("TYPST_PACKAGE_CACHE_PATH") or (
            Path.home() / "Library/Caches/typst/packages" if sys.platform == "darwin" else
            Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache"))) / "typst/packages")
    cache = Path(package_cache).resolve()
    executable = shutil.which(str(binary))
    calls = {m.group(): (m[1], _string(m[2])) for m in MATH_CALL.finditer(typst)}
    accepted = set()
    reason = "missing_binary" if executable is None else None
    if reason is None and not (cache / "preview/mitex/0.2.6/typst.toml").is_file():
        reason = "compile_failed"
    # Reserve at least 40% of the actual remaining allowance for the final file.
    probe_deadline = started + max(0, deadline - started) * 0.6
    probe_source, probe_pdf = staging / ".math-probe.typ", staging / ".math-probe.pdf"
    try:
        for call, (kind, body) in calls.items():
            if cancel is not None and cancel.is_set():
                raise asyncio.CancelledError
            if reason or time.monotonic() >= probe_deadline or not admit(body):
                continue
            probe_source.write_text('#import "@preview/mitex:0.2.6": mi, mitex\n' + call, encoding="utf-8")
            failed = _compile(executable, staging, probe_source.name, probe_pdf.name, probe_deadline,
                              cancel, environment, cache)
            probe_pdf.unlink(missing_ok=True)
            if failed is None:
                accepted.add(call)
        def fallback(match):
            if match.group() in accepted:
                return match.group()
            delimiter = "$$" if match[1] == "mitex" else "$"
            return "#text(" + typst_string(delimiter + _string(match[2]) + delimiter) + ")"
        final = MATH_CALL.sub(fallback, typst)
        source_path.write_text(final, encoding="utf-8")
        if cancel is not None and cancel.is_set():
            raise asyncio.CancelledError
        if reason is None:
            reason = _compile(executable, staging, source_path.name, pdf_path.name, deadline,
                              cancel, environment, cache)
        if reason:
            pdf_path.unlink(missing_ok=True)
            return PDFOutcome("unavailable", reason)
        return PDFOutcome("available")
    except BaseException:
        pdf_path.unlink(missing_ok=True)
        raise
    finally:
        probe_source.unlink(missing_ok=True)
        probe_pdf.unlink(missing_ok=True)
