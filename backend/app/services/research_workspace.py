"""Owned research paths and cross-process writer leases."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import shutil


def owned_path(root, *parts):
    root = Path(root).absolute()
    if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", str(p)) or str(p) in {".", ".."} for p in parts):
        raise ValueError("invalid research path component")
    target = root.joinpath(*parts)
    for path in (target, *target.parents):
        if path.is_symlink():
            raise ValueError("symlink in research path")
    return target


def task_path(root, task_id):
    if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", task_id):
        raise ValueError("invalid research task ID")
    return owned_path(root, task_id)


@contextmanager
def workspace_lease(root, task_id):
    """Nonblocking OS lock. Children inherit the descriptor until actually dead."""
    task_path(root, task_id)
    folder = owned_path(root, "_owners")
    folder.mkdir(parents=True, exist_ok=True)
    path = owned_path(folder, task_id + ".lock")
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
        else:
            yield descriptor
    finally:
        os.close(descriptor)


def remove_scratch(root, task_id):
    path = task_path(root, task_id)
    if path.exists():
        # shutil.rmtree uses fd-based symlink protection; never follow links.
        shutil.rmtree(path)
