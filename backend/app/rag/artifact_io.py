"""Parser output IO: never follow a symlink in an artifact destination."""
from contextlib import contextmanager
import os
from pathlib import Path


@contextmanager
def _directory(path):
    path = Path(path).absolute()
    descriptor = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in path.parts[1:]:
            if part == "..":
                raise ValueError("parent traversal in artifact path")
            try:
                os.mkdir(part, dir_fd=descriptor)
            except FileExistsError:
                pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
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
