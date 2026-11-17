"""Parser output IO: never follow an untrusted symlink in an artifact destination.

Each path component is opened without following symlinks. A symlink is only
followed when it is trusted:

- owned by root (system links such as macOS ``/tmp`` and ``/var``), which an
  unprivileged process or downloaded content cannot create; or
- part of the configured data directory's own path (e.g. a ``data`` link that
  points the app at another disk or a worktree at the main checkout).

Any other symlink, in particular one inside an artifact directory, is refused.
"""
from contextlib import contextmanager
import errno
import os
from pathlib import Path


def _trusted_link_paths():
    """The data directory and its ancestors: links there are configuration."""
    try:
        from app.core.config import get_settings

        data_dir = Path(get_settings().data_dir).absolute()
    except Exception:  # Settings unavailable: trust only root-owned links.
        return set()
    return {data_dir, *data_dir.parents}


def _trusted_link(path, trusted_paths):
    try:
        return os.lstat(path).st_uid == 0 or Path(path) in trusted_paths
    except OSError:
        return False


@contextmanager
def _directory(path):
    path = Path(path).absolute()
    trusted = _trusted_link_paths()
    descriptor = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    current = Path(path.anchor)
    try:
        for part in path.parts[1:]:
            if part == "..":
                raise ValueError("parent traversal in artifact path")
            current = current / part
            try:
                os.mkdir(part, dir_fd=descriptor)
            except FileExistsError:
                pass
            try:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            except OSError as exc:
                # A symlinked component fails with ELOOP (or ENOTDIR on some systems).
                if exc.errno not in (errno.ELOOP, errno.ENOTDIR) or not os.path.islink(current) \
                        or not _trusted_link(current, trusted):
                    raise
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    finally:
        os.close(descriptor)


def mkdir_artifact_dir(path):
    with _directory(path):
        pass


def write_artifact_bytes(path, content):
    path = Path(path)
    with _directory(path.parent) as directory:
        descriptor = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
                             0o600, dir_fd=directory)
        with os.fdopen(descriptor, "wb") as output:
            return output.write(content)


def write_artifact_text(path, content, *, encoding="utf-8"):
    return write_artifact_bytes(path, content.encode(encoding))
