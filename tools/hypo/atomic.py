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
import time
from contextlib import contextmanager
from typing import Optional


class Busy(TimeoutError):
    """The lock was not had within the time allowed."""


@contextmanager
def locked(path: str, timeout: Optional[float] = None):
    """Hold an exclusive lock for ``path`` while the block runs. The
    directory must stand: it is never made here. With ``timeout``, the lock
    is asked for until that many seconds have passed, and Busy raised where
    it was not had; without, it is waited for."""
    fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if timeout is None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:
            until = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except (BlockingIOError, PermissionError):
                    if time.monotonic() >= until:
                        raise Busy("%s is locked by another writer" % path)
                    time.sleep(0.05)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def temporaries(path: str) -> list:
    """The temporary files `write_json` makes for ``path``, as one cut off
    between the write and the rename leaves them."""
    where = os.path.dirname(os.path.abspath(path))
    head = "." + os.path.basename(path) + "."
    try:
        names = os.listdir(where)
    except OSError:
        return []
    return sorted(os.path.join(where, n) for n in names
                  if n.startswith(head) and n.endswith(".tmp"))


def set_aside(path: str) -> bool:
    """Whether nothing stands at ``path`` and a file the switch set aside
    from there does (`<path>.aside-<stamp>`): what stood there is not to be
    begun anew."""
    head = os.path.basename(path) + ".aside-"
    try:
        return not os.path.lexists(path) and any(
            n.startswith(head) for n in os.listdir(os.path.dirname(os.path.abspath(path))))
    except OSError:
        return False


def write_json(path: str, data) -> None:
    """Write ``data`` to ``path`` whole, 0600, by a temporary file of its
    own renamed over it, the file and then its directory synced."""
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
    try:
        fd = os.open(where, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
