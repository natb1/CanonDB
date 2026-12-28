"""Fixed-slot files: the write journal and the call record (CONTRACT "Journal and call record", DESIGN §2, §5).

Each file is NSLOT slots of SLOT bytes, zero-filled at init and written in place (os.pwrite + fsync) under flock,
so a line still lands on a full disk. A slot is UTF-8 JSON padded with NUL; an all-NUL slot is empty."""
from __future__ import annotations

import fcntl
import json
import os
import time
import uuid

from . import paths

SLOT, NSLOT = paths.SLOT, paths.NSLOT
JOURNAL_STATES = ("open", "failed", "stale", "refused", "unconfirmed", "struck", "withdrawn")
REUSABLE = ("struck", "withdrawn")
# the refusal of a retry of a line that was withdrawn; core.py says it too, where the withdrawal landed meanwhile
GIVEN_UP = ("resend-withdrawn: line %s is withdrawn and is not sent again; nothing written; what is still to be written is a "
            "new write")
# what is said of the attempt a line held, and so not of the retry that takes the line over: why it did not land, who
# settled it, and that the hook has spoken of it (`told` carried over, a retry that died would never be said)
OF_ITS_ATTEMPT = ("cause", "by", "told")
COMMAND_MAX = 160
# what a line is found and judged by: never cut to make it fit (a `made_by` or `psha` cut short would refuse a resend)
WHOLE = ("id", "state", "kind", "made_by", "psha")


def now() -> str:
    t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % (int(t * 1000) % 1000)


def pstart(pid) -> str | None:
    """The process's start time in clock ticks (field 22 of /proc/PID/stat); None if it is gone."""
    try:
        with open(f"/proc/{int(pid)}/stat") as fh:
            return fh.read().rsplit(")", 1)[1].split()[19]
    except (OSError, ValueError, IndexError):
        return None


def alive(rec: dict) -> bool:
    """Whether the process that wrote this line still lives (pid and start time both match)."""
    return bool(rec and rec.get("pid") and rec.get("pstart") and pstart(rec["pid"]) == rec.get("pstart"))


def own_left(rec: dict) -> bool:
    """Whether this is a line of the hook's own bookkeeping (`own` names the write: an epoch, a page's ack, a view's
    ledger) that did not land or whose writer is gone. It is no session's write: it bars nothing, is owed by nobody and
    is no failed write in any list. It stands only for the hook to try again (hook.py `own_writes`)."""
    return bool(rec and rec.get("own") and rec.get("state") not in REUSABLE
                and (rec.get("state") != "open" or not alive(rec)))


#: the kinds whose lines' cause may name a node of the AI's side: it is not said (whoever hears it may be of the user's)
CAUSE_UNSAID = ("ai-recorder", "comparer", "reviewer", "ai-work")


def made(rec: dict):
    """The kind that made the write: after another's resend `kind` is the resender's."""
    return rec.get("made_by") or rec.get("kind")


def cause_unsaid(rec: dict) -> bool:
    """Whether a line's cause is kept from a session: the one rule of the hook's words and of `principal failed`. Of a
    write judged and turned down alone (`stale`, `refused`), whose words are of its rows; what else fails is a fault of
    the store, and its cause is said whoever's write it was."""
    return made(rec) in CAUSE_UNSAID and rec.get("state") in ("stale", "refused")


def encode(rec: dict) -> bytes:
    """The slot's bytes: JSON, ASCII-escaped, its longest string fields cut until it fits, those of WHOLE never."""
    rec = dict(rec)
    b = json.dumps(rec, separators=(",", ":")).encode()
    while len(b) > SLOT:
        strs = [(len(json.dumps(v)), k) for k, v in rec.items() if isinstance(v, str) and v and k not in WHOLE]
        if not strs:
            rec = {k: rec[k] for k in (*WHOLE, "call") if k in rec}
            rec["cut"] = 1
            b = json.dumps(rec, separators=(",", ":")).encode()
            break
        _, k = max(strs)
        over = len(b) - SLOT
        v = rec[k]
        rec[k] = v[: max(0, len(v) - over - 8)]
        rec["cut"] = 1
        b = json.dumps(rec, separators=(",", ":")).encode()
    return b.ljust(SLOT, b"\0")


def decode(raw: bytes):
    b = raw.rstrip(b"\0")
    if not b:
        return None
    try:
        return json.loads(b)
    except ValueError:
        return {"id": None, "state": "unreadable"}


class Slots:
    """One fixed-slot file. `key` names the field a line is found by (journal: id; calls: call)."""

    def __init__(self, path: str, key: str = "id", reuse: tuple | None = REUSABLE):
        self.path, self.key, self.reuse = path, key, reuse

    def make(self):
        """Zero-fill the whole file (zeros written, not only reserved)."""
        old = os.umask(0o077)
        try:
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
        finally:
            os.umask(old)
        try:
            os.write(fd, b"\0" * (SLOT * NSLOT))
            os.fsync(fd)
        finally:
            os.close(fd)

    def ok(self) -> bool:
        try:
            return os.path.getsize(self.path) == SLOT * NSLOT
        except OSError:
            return False

    def _open(self, lock):
        fd = os.open(self.path, os.O_RDWR)
        fcntl.flock(fd, lock)
        return fd

    def _read(self, fd):
        raw = os.pread(fd, SLOT * NSLOT, 0)
        if len(raw) != SLOT * NSLOT:
            raise OSError(f"{self.path}: {len(raw)} bytes, not {SLOT * NSLOT}")
        return [decode(raw[i * SLOT:(i + 1) * SLOT]) for i in range(NSLOT)]

    def _put(self, fd, i, rec):
        os.pwrite(fd, encode(rec), i * SLOT)
        os.fsync(fd)

    def read(self) -> list:
        fd = self._open(fcntl.LOCK_SH)
        try:
            return self._read(fd)
        finally:
            os.close(fd)

    def claim(self, rec: dict, reuse_id=None):
        """Write `rec` into a slot; return its index. With reuse_id, the line of that id is taken over, what
        `rec` does not name (`made_by`, `psha`) as it was, but for OF_ITS_ATTEMPT (None if there is none). A line that
        was withdrawn is given up for good, whoever asks: Refused, the line as it was. It is judged here, under the lock
        the line is taken with, so that a withdrawal made while a retry was starting holds too.
        When full: the oldest reusable slot (journal: struck|withdrawn, then the hook's own left lines; calls: any);
        None if there is none."""
        fd = self._open(fcntl.LOCK_EX)
        try:
            S = self._read(fd)
            if reuse_id is not None:
                i = next((k for k, r in enumerate(S) if r and r.get(self.key) == reuse_id), None)
                if i is None:
                    return None
                old = S[i]
                if old.get("state") == "withdrawn":
                    from .roles import Refused           # here: roles imports this module
                    raise Refused(GIVEN_UP % reuse_id)
                fresh = rec
                rec = {k: v for k, v in old.items() if k not in OF_ITS_ATTEMPT}
                rec.update(fresh)
                rec[self.key] = reuse_id
                rec["tries"] = int(old.get("tries", 1)) + 1
            else:
                i = next((k for k, r in enumerate(S) if r is None), None)
                if i is None:
                    cand = [k for k, r in enumerate(S) if self.reuse is None or r.get("state") in self.reuse]
                    cand = cand or [k for k, r in enumerate(S) if own_left(r)]
                    if not cand:
                        return None
                    i = min(cand, key=lambda k: str(S[k].get("at", "")))
            self._put(fd, i, rec)
            return i
        finally:
            os.close(fd)

    def set(self, i: int, only=None, of=None, **kw):
        """`only`: the line's key as it was read; another line in that slot by now is left as it is. `of`: the whole
        line as it was read, where `kw` is said of that attempt alone; a later attempt of the same line (its `tries`) is
        left as it is too."""
        fd = self._open(fcntl.LOCK_EX)
        try:
            raw = os.pread(fd, SLOT, i * SLOT)
            r = decode(raw) or {}
            if only is not None and r.get(self.key) != only:
                return
            if of is not None and (r.get(self.key), r.get("tries", 1)) != (of.get(self.key), of.get("tries", 1)):
                return
            r.update(kw)
            self._put(fd, i, r)
        finally:
            os.close(fd)

    def each(self, field, change):
        """`field` of each line that holds a text there, put through `change`; every other field, and a line it leaves as
        it was, untouched. Under the one lock, so no line another process sets meanwhile is lost."""
        fd = self._open(fcntl.LOCK_EX)
        try:
            n = 0
            for i, r in enumerate(self._read(fd)):
                if r and r.get(self.key) and isinstance(r.get(field), str):
                    new = change(r[field])
                    if new != r[field]:
                        os.pwrite(fd, encode({**r, field: new}), i * SLOT)
                        n += 1
            if n:
                os.fsync(fd)
            return n
        finally:
            os.close(fd)

    def find(self, value):
        """(index, line) of the line whose key is `value`, or (None, None)."""
        for i, r in enumerate(self.read()):
            if r and r.get(self.key) == value:
                return i, r
        return None, None


def journal(home=None) -> Slots:
    return Slots(paths.journal_bin(home), key="id", reuse=REUSABLE)


def calls(home=None) -> Slots:
    return Slots(paths.calls_bin(home), key="call", reuse=None)


def record_call(rec: dict, home=None) -> str:
    """Keep the Pre hook's record of a call beside the journal; mint its id (`c` + 12 hex) if absent."""
    rec = dict(rec)
    rec.setdefault("call", "c" + uuid.uuid4().hex[:12])
    rec.setdefault("at", now())
    if isinstance(rec.get("command"), str):
        rec["command"] = rec["command"][:COMMAND_MAX]
    for k in ("tool_use_id", "session", "agent_id", "agent_type", "kind", "writes", "command"):
        rec.setdefault(k, None)
    if calls(home).claim(rec) is None:
        raise OSError("call record full")
    return rec["call"]


def find_call(call_id, home=None):
    if not call_id:
        return None
    return calls(home).find(call_id)[1]


def lines(session=None, open_only=True, home=None) -> list:
    """The journal's lines; `open_only`: those that stand, the hook's own left ones (`own_left`) not among them."""
    out = []
    for r in journal(home).read():
        if not r:
            continue
        if session is not None and r.get("session") != session:
            continue
        if open_only and (r.get("state") in REUSABLE or own_left(r)):
            continue
        out.append(r)
    return out
