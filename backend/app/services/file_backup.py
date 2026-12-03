"""Hourly off-site copy of Aya's files (scripts/backup-files.sh) on the harness timer.

The DB is replicated continuously by Litestream; this copies the files it points at (the PDF
library, cut figures, research figures, Aya's reports) to the same R2 bucket, encrypted. It runs
only while the server runs and only when ``FILE_BACKUP_ENABLED`` is set in backend/.env, so tests
and eval clones never upload anything.
"""

from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path

from agent_harness.core import Event, EventStore

from app.core.config import PROJECT_ROOT

logger = logging.getLogger(__name__)

EVENT_KIND = "backup.files"
TIMER = "backup-files"
EVERY = 3600
SCRIPT = PROJECT_ROOT / "scripts" / "backup-files.sh"


def schedule(store: EventStore, *, first_in: float = 120) -> None:
    """(Re)arm the hourly timer; the first copy runs shortly after the server starts."""
    store.schedule(TIMER, EVENT_KIND, every=EVERY, start=time.time() + first_in, session=TIMER)


def run_backup(events: list[Event], *, script: Path = SCRIPT, timeout: float = 1800) -> str:
    """Run the backup script; a failure raises, so the worker retries and finally leaves a notice."""
    done = subprocess.run(["/bin/bash", str(script)], capture_output=True, text=True, timeout=timeout,
                          check=False)
    tail = (done.stdout + done.stderr).strip().splitlines()[-1:] or [""]
    if done.returncode != 0:
        raise RuntimeError(f"backup-files exited {done.returncode}: {tail[0][:300]}")
    logger.info("file_backup_done %s", tail[0][:200])
    return tail[0][:300]
