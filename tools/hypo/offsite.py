"""offsite: the store's offsite copy at a sitting's close, asked of the machine's own job, and what that job's status
file proves of it.

The job is the machine's, not this repository's: one systemd unit that makes a dated copy of the store and sends the
folder of copies offsite, and writes, after every attempt, `last.json` in its status directory, and `last-ok.json`, the
same, after a success alone:

    {"started": …, "finished": …, "result": "ok"|"failed"|"skipped", "exit": …, "copy": {"name": …, "mtime": …} | null}

Its times are strings of whole nanoseconds since the epoch, compared as integers and never as floats: a rounded one
could pass a copy made just before a write as made after it.

What a close asked is kept in `$STATE/offsite.json`: `t0`, taken after the sitting's last write returned; that write
(`seq`, `client`) and the store's id; `again`, the time of the one more start, where it was made; `refused`, the
sentence said, where the start was not taken; `saved`, once proved.

The freshness rule. A status is **new** where `finished` is not before `t0` (after the one more start, not before
that). The close is **saved** where a status is new, its result `ok`, its copy's `mtime` not before `t0`, and the copy
named still has that very `mtime` and holds the last write. `ok` alone is never saved: the copy can fail and the older
ones still go. A file remade under the same name is not the one that went, and proves nothing. At the next open, where
that copy cannot be looked into any more, the times alone may say it went, and then only of a run that `started` at or
after `t0`: one under way at the close may have read the store before its last write.

A copy is opened immutable, so that nothing is ever made beside it: the job refuses a folder holding any other name.
Nothing here writes the store, its copies or the status."""
from __future__ import annotations

import datetime
import json
import os
import re
import sqlite3
import stat
import subprocess
import time
from typing import NamedTuple, Optional
from urllib.parse import quote

from . import atomic, regular

UNIT = "restic-backups-principal-close.service"
STATUS_DIR = "/var/lib/principal-close"
LAST, LAST_OK = "last.json", "last-ok.json"
KEPT = "offsite.json"

SAVED, NOT_SAVED, NOT_YET, NOTHING = 0, 1, 3, 4          # the exits; 2 is a RecordFault's, and a usage error's
CALL_S = 30                                              # a systemctl that does not answer
UNIT_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:@-]*\.service")
COPY_NAME = re.compile(r"principal-[0-9]{4}-[0-9]{2}-[0-9]{2}\.db")
NANOS = re.compile(r"[0-9]{1,20}")
#: the job's exits it never tries again after
FINAL = {"3": "the copy was sent, but a file in the folder of copies could not be read",
         "20": "the job refused the folder of copies: something in it is not a dated copy",
         "21": "the job refused the folder of copies: it is over the job's size limit"}


#: a unit that systemd does not know
ABSENT = "absent"
NOT_INSTALLED = "the offsite job is not installed on this machine"


class Refused(Exception):
    pass


class Status(NamedTuple):
    started: int
    finished: int
    result: str
    exit: str
    name: Optional[str]
    mtime: Optional[int]


class Verdict(NamedTuple):
    code: int
    text: str
    wait: bool = False                                   # a later look may say more
    again: bool = False                                  # the one more start is due


# ---------------------------------------------------------------- the job

def unit_name(name: str) -> str:
    if not UNIT_NAME.fullmatch(name):
        raise Refused("--unit takes the name of a service unit")
    return name


def _systemctl(*args) -> Optional[subprocess.CompletedProcess]:
    try:
        return subprocess.run(("systemctl", *args), capture_output=True, text=True, timeout=CALL_S,
                              stdin=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def start(unit: str) -> Optional[str]:
    """Ask for one run, waiting for nothing. None where it was taken, else why it was not."""
    done = _systemctl("--no-ask-password", "start", "--no-block", unit)
    if done is None:
        return "systemctl is not here or did not answer"
    return "systemctl exit %d" % done.returncode if done.returncode else None


def _start_words(unit: str, why: str, once_more: str = "") -> str:
    """What is said of a start that was not taken."""
    if unit_state(unit) == ABSENT:
        return "not offsite: %s" % NOT_INSTALLED
    return "not offsite: the job could not be started%s (%s)" % (once_more, why)


def unit_state(unit: str) -> str:
    """`busy`, `idle`, `absent` (no such unit is installed), or `unknown`. A start that waits for the store's copy leaves the unit `inactive` with a job
    queued, so the job is asked for beside the state."""
    done = _systemctl("show", "-p", "LoadState", "-p", "ActiveState", "-p", "Job", unit)
    if done is None or done.returncode:
        return "unknown"
    got = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
    if got.get("LoadState", "").strip() == "not-found":  # `systemctl show` exits 0 on it, and says `inactive`
        return ABSENT
    if got.get("Job", "").strip() not in ("", "0"):
        return "busy"
    active = got.get("ActiveState", "").strip()
    if not active:
        return "unknown"
    return "idle" if active in ("inactive", "failed") else "busy"


# ---------------------------------------------------------------- the status

def _nanos(value) -> int:
    if not isinstance(value, str) or not NANOS.fullmatch(value):
        raise ValueError("a time is not a string of whole nanoseconds")
    return int(value)


def parse(text: str) -> Status:
    """ValueError where it is not a status as the job writes one."""
    d = json.loads(text)
    if not isinstance(d, dict) or d.get("result") not in ("ok", "failed", "skipped"):
        raise ValueError("not a status")
    copy, name, mtime = d.get("copy"), None, None
    if copy is not None:
        if not isinstance(copy, dict) or not isinstance(copy.get("name"), str) \
                or not COPY_NAME.fullmatch(copy["name"]):
            raise ValueError("the copy is not named as a dated copy")
        name, mtime = copy["name"], _nanos(copy.get("mtime"))
    code = d.get("exit")
    return Status(_nanos(d.get("started")), _nanos(d.get("finished")), d["result"],
                  code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9]{1,12}", code) else "", name, mtime)


def read_status(directory: str, name: str = LAST) -> tuple:
    """(the status or None, whether a file stands there that cannot be read as one)."""
    try:
        text = regular.read_text(os.path.join(directory, name))
        return (None, False) if text is None else (parse(text), False)
    except (OSError, ValueError):
        return None, True


# ---------------------------------------------------------------- the last write

def last_write(home=None) -> dict:
    """The store's id and its last write: what a copy must hold. Read before `t0` is taken."""
    from store import core
    try:
        c = core.open_store(home, "ro")
        try:
            sid = c.execute("SELECT v FROM meta WHERE k='store_id'").fetchone()[0]
            row = c.execute("SELECT seq, client_id FROM txn ORDER BY seq DESC LIMIT 1").fetchone()
        finally:
            c.close()
    except (core.StoreFail, sqlite3.Error):
        raise Refused("the store's last write cannot be read") from None
    return {"store": sid, "seq": row[0] if row else None, "client": row[1] if row else None}


def _mark(path: str):
    st = os.stat(path, follow_symlinks=False)
    return (st.st_ino, st.st_mtime_ns) if stat.S_ISREG(st.st_mode) else None


def proof(copies: str, status: Status, kept: dict) -> str:
    """`holds`, `lacks`, `replaced` (the file is not, or no longer, the one that went) or `unreadable`."""
    path = os.path.join(copies, status.name)
    try:
        before = _mark(path)
        if before is None or before[1] != status.mtime:
            return "replaced"
        c = sqlite3.connect("file:%s?mode=ro&immutable=1" % quote(os.path.abspath(path)), uri=True)
        try:
            sid = c.execute("SELECT v FROM meta WHERE k='store_id'").fetchone()
            there = kept["seq"] is None or c.execute("SELECT 1 FROM txn WHERE seq=? AND client_id=?",
                                                     (kept["seq"], kept["client"])).fetchone()
        finally:
            c.close()
        if _mark(path) != before:
            return "replaced"
    except FileNotFoundError:
        return "replaced"
    except (OSError, sqlite3.Error):
        return "unreadable"
    return "holds" if sid and sid[0] == kept["store"] and there else "lacks"


# ---------------------------------------------------------------- what the close asked

def read_kept(directory: str) -> Optional[dict]:
    try:
        text = regular.read_text(os.path.join(directory, KEPT))
        if text is None:
            return None
        d = json.loads(text)
        _nanos(d["t0"])
        if d.get("again") is not None:
            _nanos(d["again"])
        if d.get("saved") is not None:
            _nanos(d["saved"])
        if not isinstance(d.get("refused", ""), str):
            raise ValueError("no sentence")
        if not isinstance(d["store"], str) or "seq" not in d or "client" not in d:
            raise ValueError("no last write")
        return d
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise Refused("what the last close asked (%s in the state directory) cannot be read" % KEPT) from None


def keep(directory: str, kept: dict) -> None:
    atomic.write_json(os.path.join(directory, KEPT), kept)


def when(nanos) -> str:
    """The time to the second, for words alone; never compared."""
    got = datetime.datetime.fromtimestamp(int(nanos) // 10 ** 9, datetime.timezone.utc)
    return got.strftime("%Y-%m-%dT%H:%M:%SZ")


def _saved(nanos) -> Verdict:
    return Verdict(SAVED, "saved offsite at %s" % when(nanos))


def ask(directory: str, unit: str, home=None) -> Verdict:
    """The close's start. What is asked is kept before the job is, so that a refusal too is told at the next open."""
    kept = last_write(home)
    kept["t0"] = str(time.time_ns())
    keep(directory, kept)
    why = start(unit)
    if why:
        kept["refused"] = _start_words(unit, why)        # a look after it says the same, and waits for nothing
        keep(directory, kept)
        return Verdict(NOT_SAVED, kept["refused"])
    return Verdict(SAVED, "asked: the offsite copy is started, not yet offsite")


def judge(kept: dict, status: Optional[Status], bad: bool, state: str, copies: str) -> Verdict:
    """One look. `state` must have been read before `status`: the job writes its status before its unit goes idle,
    so an idle unit and no new status is a run that never was."""
    t0 = int(kept["t0"])
    again = kept.get("again")
    fresh = why = None
    if status and status.finished >= t0 and status.result == "ok":
        fresh = status.mtime is not None and status.mtime >= t0
        why = proof(copies, status, kept) if fresh else None
        if why == "holds":
            return _saved(status.finished)
    if status is None or status.finished < int(again or t0):
        if state == "busy":
            return Verdict(NOT_YET, "still running, not yet offsite", wait=True)
        if state == ABSENT:
            return Verdict(NOT_SAVED, "not offsite: %s" % NOT_INSTALLED)
        tail = "; its status file cannot be read" if bad else ""
        if state == "unknown":
            return Verdict(NOT_SAVED, "not known to be offsite: the job's state cannot be read" + tail, wait=True)
        if bad:
            return Verdict(NOT_SAVED, "not known to be offsite" + tail)
        return Verdict(NOT_SAVED, "not offsite: the job did not run (it may not be started from here, or its limit "
                                  "of starts is reached)")
    if not again and state != ABSENT and (status.started < t0 or status.result == "ok"):
        return Verdict(NOT_YET, "not yet offsite: started once more", again=True)
    if status.result == "skipped":
        return Verdict(NOTHING, "nothing sent: there is no folder of copies")
    if status.result == "ok":
        if not fresh:
            return Verdict(NOT_SAVED, "not offsite: the store's copy failed; older copies are offsite")
        return Verdict(NOT_SAVED, "not proved offsite: a copy went, and %s" % {
            "lacks": "it does not hold the last write",
            "replaced": "the file here is no longer the one that went",
            "unreadable": "it cannot be read here"}[why])
    if status.exit in FINAL:
        return Verdict(NOT_SAVED, "not offsite: %s; not tried again, an alert is sent" % FINAL[status.exit])
    if state == "busy":
        return Verdict(NOT_YET, "not offsite yet: an attempt failed and the job tries again by itself; it alerts if it "
                                "gives up")
    if state == "unknown":
        return Verdict(NOT_SAVED, "not offsite: an attempt failed, and whether it is tried again cannot be read")
    return Verdict(NOT_SAVED, "not offsite: the job failed and gave up; an alert is sent")


def check(directory: str, unit: str, status_dir: str, copies: str, wait: float = 0, every: float = 5) -> Verdict:
    """Look until something is settled or `wait` seconds are over, making the one more start where it is due. Where the
    close's own start was not taken there is nothing to wait for: one look, and the start's sentence again, unless the
    copy went all the same."""
    kept = read_kept(directory)
    if kept is None:
        return Verdict(NOTHING, "no close here has asked for an offsite copy")
    if kept.get("saved"):
        return _saved(kept["saved"])
    end = time.monotonic() + wait
    while True:
        state = unit_state(unit)                         # before the status: `judge`
        status, bad = read_status(status_dir)
        got = judge(kept, status, bad, state, copies)
        if got.code == SAVED:
            kept["saved"] = str(status.finished)
            keep(directory, kept)
            return got
        if kept.get("refused"):
            return Verdict(NOT_SAVED, kept["refused"])
        if got.again:
            kept["again"] = str(time.time_ns())          # kept first: once, whatever comes of it
            keep(directory, kept)
            why = start(unit)
            if why:
                return Verdict(NOT_SAVED, _start_words(unit, why, " once more"))
            continue
        left = end - time.monotonic()
        if not got.wait or left <= 0:
            return got
        time.sleep(min(max(every, 0.05), left))


def last(directory: str, status_dir: str, copies: str) -> Verdict:
    """At the next open: whether what the last close asked went. Starts nothing and writes nothing."""
    kept = read_kept(directory)
    if kept is None:
        return Verdict(NOTHING, "no close here has asked for an offsite copy")
    asked = "the last close (%s)" % when(kept["t0"])
    if kept.get("saved"):
        return Verdict(SAVED, "%s went offsite at %s" % (asked, when(kept["saved"])))
    status, bad = read_status(status_dir, LAST_OK)
    if bad:
        return Verdict(NOT_SAVED, "%s is not known to be offsite: the job's status file cannot be read" % asked)
    t0 = int(kept["t0"])
    if status and status.result == "ok" and status.finished >= t0 and status.mtime is not None and status.mtime >= t0:
        why = proof(copies, status, kept)
        if why == "holds":
            return Verdict(SAVED, "%s went offsite at %s" % (asked, when(status.finished)))
        if why != "lacks" and status.started < t0:
            return Verdict(NOT_SAVED, "%s is not known to be offsite: the copy that went cannot be looked into here, and "
                                      "its run began before the close" % asked)
        if why != "lacks":
            return Verdict(SAVED, "%s went offsite at %s, by the times alone: the copy that went cannot be looked into "
                                  "here any more" % (asked, when(status.finished)))
    return Verdict(NOT_SAVED, "%s never went offsite by this job" % asked)
