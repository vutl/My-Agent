"""Awaited subprocess ownership. No thread is allowed to outlive scratch cleanup."""
import asyncio
import fcntl
import json
import os
from pathlib import Path
import signal
import sys
import uuid

from app.services.research_workspace import owned_path


class ResearchProcessError(RuntimeError):
    def __init__(self, error_type, *, quota_exhausted=False):
        super().__init__("research parser: " + error_type)
        self.quota_exhausted = quota_exhausted



BACKEND_ROOT = Path(__file__).resolve().parents[2]

async def run_pdf_operation(request, *, owner_fd, check):
    folder = Path(request["folder"])
    output_name = "result-" + uuid.uuid4().hex + ".json"
    output = owned_path(folder, output_name)
    # Host-wide parser serialization, also across API/worker processes.
    lock_path = owned_path(Path(os.environ.get("TMPDIR", "/private/tmp")).resolve(), "aya-research-heavy.lock")
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    parent_read, parent_write = os.pipe()
    process = None
    interrupted_during_join = False
    try:
        while True:
            check()
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(0.1)
        environment = dict(os.environ)
        cache = owned_path(folder, "cache")
        for name in ("TMPDIR", "TMP", "TEMP", "XDG_CACHE_HOME", "HF_HOME", "TORCH_HOME", "MPLCONFIGDIR"):
            environment[name] = str(cache)
        environment.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", OMP_NUM_THREADS="1")
        # `-m app...` must import the backend package whatever directory the server was started from
        # (scripts/aya-up.sh runs uvicorn from the repository root with --app-dir backend).
        environment["PYTHONPATH"] = os.pathsep.join(
            part for part in (str(BACKEND_ROOT), environment.get("PYTHONPATH", "")) if part)
        cache.mkdir(exist_ok=True)
        request = dict(request, parent_fd=parent_read, output=output_name)
        # Creation itself is awaited even if cancellation lands during spawn.
        spawn = asyncio.create_task(asyncio.create_subprocess_exec(sys.executable, "-m",
            "app.services.research_pdf_worker", stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            env=environment, start_new_session=True, pass_fds=(parent_read, owner_fd, lock_fd)))
        cancelled_during_spawn = False
        while not spawn.done():
            try:
                await asyncio.shield(spawn)
            except asyncio.CancelledError:
                cancelled_during_spawn = True
        process = spawn.result()
        if cancelled_during_spawn:
            raise asyncio.CancelledError
        process.stdin.write(json.dumps(request).encode())
        await process.stdin.drain()
        process.stdin.close()
        await process.stdin.wait_closed()
        waiter = asyncio.create_task(process.wait())
        while process.returncode is None:
            check()
            try:
                await asyncio.wait_for(asyncio.shield(waiter), 0.1)
            except TimeoutError:
                pass
        check()
        if process.returncode != 0 or not output.is_file():
            raise RuntimeError("research parser process failed")
        result = json.loads(output.read_text(encoding="utf-8"))
        if "error_type" in result:
            raise ResearchProcessError(result["error_type"], quota_exhausted=result.get("quota_exhausted", False))
        return result
    finally:
        if process is not None:
            # Kill the group even after a normal exit: provider deadline threads
            # and any parser subprocesses must not survive the tracked writer.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            join = asyncio.create_task(process.wait())
            while not join.done():
                try:
                    await asyncio.shield(join)
                except asyncio.CancelledError:
                    interrupted_during_join = True
            join.result()
        os.close(parent_write)
        os.close(parent_read)
        os.close(lock_fd)
        output.unlink(missing_ok=True)
        if interrupted_during_join:
            raise asyncio.CancelledError
