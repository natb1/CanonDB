"""regular: a file read only where it is a regular file, never blocking.

A store a hook or a view reads may be anything at its path: a pipe there
would block an `open` for good, and a hook's time runs out. ``read_text``
opens the path without waiting, checks that it is a regular file of a
bounded size, and only then reads it.
"""

from __future__ import annotations

import os
import stat
from typing import Optional

#: the most one file may hold to be read here
MAX_READ = 8 * 1024 * 1024


def read_text(path: str) -> Optional[str]:
    """The text of the regular file at ``path``, None where nothing stands
    there; OSError where it is no regular file, is too large or cannot be
    read, and ValueError where it is not UTF-8. It never blocks on a pipe:
    the file is opened without waiting and checked before it is read."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except FileNotFoundError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError("%s is not a regular file" % path)
        if st.st_size > MAX_READ:
            raise OSError("%s is larger than %d bytes" % (path, MAX_READ))
        chunks, left = [], MAX_READ + 1
        while left > 0:
            got = os.read(fd, min(left, 1 << 16))
            if not got:
                break
            chunks.append(got)
            left -= len(got)
    finally:
        os.close(fd)
    raw = b"".join(chunks)
    if len(raw) > MAX_READ:
        raise OSError("%s is larger than %d bytes" % (path, MAX_READ))
    return raw.decode("utf-8")
