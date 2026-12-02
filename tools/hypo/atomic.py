"""atomic: a shared file written whole under an exclusive lock.

A file several sessions write, the project's work in hand and the state
config, is read, changed and written while an exclusive lock is held on a
lock file beside it (`<file>.lock`), and written by a temporary file of a
name of its own in the same directory, renamed over the file: so that no
writer's change is lost to another's, and no reader sees half a file.
"""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager


@contextmanager
def locked(path: str):
    """Hold an exclusive lock for ``path`` while the block runs. The
    directory must stand: it is never made here."""
    fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def write_json(path: str, data) -> None:
    """Write ``data`` to ``path`` whole, 0600, by a temporary file of its
    own renamed over it."""
    where = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp",
                               dir=where)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
