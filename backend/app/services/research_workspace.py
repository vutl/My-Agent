"""Owned research paths and cross-process writer leases."""
from contextlib import contextmanager, suppress
import fcntl
import os
from pathlib import Path
import re
import secrets
import shutil

# Everything this feature writes lives in one directory inside the run folder:
# downloads, page text, page images, parser caches and temporary indexes. The
# run folder itself also holds user-facing material (reports, exports), which
# cleanup must never touch.
CACHE_DIR = "fulltext"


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
    """The per-run directory. It also holds material this feature does not own."""
    if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", task_id):
        raise ValueError("invalid research task ID")
    return owned_path(root, task_id)


def cache_path(root, task_id):
    """The only directory full-text reading writes into, and all cleanup removes."""
    return owned_path(task_path(root, task_id), CACHE_DIR)


def atomic_write_text(path, text):
    """Write through an exclusively created, no-follow file in the owned directory."""
    path = owned_path(path.parent, path.name)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    temporary = path.name + "." + secrets.token_hex(16) + ".tmp"
    created = False
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=directory)
        created = True
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            output.write(text)
        os.replace(temporary, path.name, src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        if created:
            with suppress(FileNotFoundError):
                os.unlink(temporary, dir_fd=directory)
        os.close(directory)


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
    """Delete the caches this feature owns, and nothing else in the run folder.

    Reports, evidence exports and kept figures of cited assets are written into
    the same run directory by other parts of Aya, so only the cache subtree is
    removed. The run directory itself goes only when it has nothing left in it.
    """
    cache = cache_path(root, task_id)
    if cache.exists():
        # shutil.rmtree uses fd-based symlink protection; never follow links.
        shutil.rmtree(cache)
    with suppress(OSError):
        task_path(root, task_id).rmdir()
