"""board — the jobs of a sitting, and the gate every change to them passes.

One session speaks with the principal; everything else is done by helpers,
and every piece of that work is a **job** on the board. The board is one
file, ``board.json`` in the project's `$STATE` (`hypo.state.where`), kept on
the one machine that holds `$STATE` and nowhere else. Where the record is the
store (`hypo.record`) and holds this project's board, the same board is rows
of the store under the project's key, known still by its file's path, and no
file is read or written (`kept`). The file:

    {"schema": 2, "rev": <n>,
     "meta": {"cap_full": 2, "max_attempts": 3, "notebook": "<address>",
              "jobs": <how many jobs it holds>, "stamp": "<the last write's time>",
              "lease": {"by": "coordinator", "at": "<time>", "jobs": ["<id>", …]}},
     "jobs": {"<id>": {…}, …}}

``rev`` is raised by one on every write, and ``stamp`` is the time of the
last. ``jobs`` in the meta is the count of the jobs the file holds, derived
and checked, so that a file edited by hand that lost a job does not verify;
``lease`` stands only while a coordinator holds it. This module reads the
file and decides; `store_board` alone writes, and none reads a clock. Each change
is a function of the board as read and the time, handed in, and returns the
board as it is to be written; `tools/board.py` takes the lock, reads, calls
it, and writes the file whole (`store_board`). A change is refused where the time
handed in is earlier than the board's ``stamp``: the clock was stepped back.

The board holds addresses and kinds of act and never prose. Every value in a
job's ``inputs`` and ``result`` is an address (a string of the characters
an address uses, with no space, or an integer) or a fingerprint, so a
sentence with spaces is refused where it would have been stored. A sentence
run together with underscores is an address all the same: the rule is a
convention the kinds keep, and this enforces its letter.

Where the record is the store, a job of a kind a command does now is neither
added nor claimed (`refuse_retired`); one carried there is done, failed,
shown and counted as ever, and is failed ``superseded`` to clear it.

A job moves ``queued`` to ``claimed`` to ``done`` or ``failed``; a failed
job may be queued again, and a claimed one whose helper went quiet is
released, each time with one more attempt, up to the board's
``max_attempts``. A job queued, waiting, or failed with attempts left
whose purpose is outlived is failed ``superseded``: it is never retried,
and no view of the jobs not done shows it. ``waiting`` is a job held for the principal. A job is
runnable when it is queued and every job it waits on is done, and no more
than ``cap_full`` jobs of the full tier are claimed at once.

One coordinator runs at a time, and that rests on the lease: the speaking
session takes it for the coordinator (`take_lease`), just before it starts
one, under a token it hands that launch, which carries it on every claim,
mark and drop; a take is refused while a lease stands renewed no more than
``LEASE_BOUND`` seconds before, and the coordinator takes none itself; a
mark of the coordinator's that carries another token than the standing
lease's is refused; and every claim, mark of done and fail by the lease's
holder renews it. So one launch cannot mint itself a fresh lease, and its
count and its pairs hold for the launch. A claim by the
coordinator needs the lease, and the lease bounds one launch: at most
``LAUNCH_JOBS`` claims under one lease, and no ``review`` claimed under the
lease that claimed its row's ``record``, nor a ``grade`` under the one that
claimed its row's ``seal``, so that the reviewer and the grader are started
by a coordinator that never held the other's reply. ``release`` clears a
lease gone quiet.

A board restored from a copy (`tools/persist.py restore state`) carries a
mark beside it, ``BOARD-RESTORED`` in `$STATE`, whether the copy held a
board or not; while it stands ``add``, ``claim``, ``init`` and ``import``
refuse, and ``reconcile`` fails every job not done or failed as
``superseded``, records who reconciled and when, and clears it (where no
board stood in the copy, it clears the mark alone). A restore cannot know
what was done after the copy was made: such a job reads as not done, and
is superseded, never run again; the jobs of a board made after the copy
are not known at all, and are never added again.

A board whose last stamp is ahead of the clock refuses every change until
``restamp``, run at the principal's word, sets the stamp to the clock's and
records who did it, when and the stamp it had; the jobs' own times are left
as they stand.

Times are ISO 8601 UTC strings such as ``2030-01-02T03:04:05Z``.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import uuid
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from . import atomic, regular

#: the board's file in `$STATE`, and the mark a restore leaves beside it
FILE = "board.json"
RESTORED = "BOARD-RESTORED"

SCHEMA = 2
TOP_FIELDS = ("schema", "rev", "meta", "jobs")
META_FIELDS = ("cap_full", "max_attempts", "notebook", "jobs", "stamp", "lease",
               "reconciled", "restamped")
META_REQUIRED = ("cap_full", "max_attempts", "notebook", "jobs", "stamp")
#: a lease: its holder, renewed at, the jobs claimed under it, its token,
#: and the address that took it for the holder
LEASE_FIELDS = ("by", "at", "jobs", "token", "taken_by")
CAP_FULL = 2
MAX_ATTEMPTS = 3
#: how long a lease stands without a renewal before another may take it
LEASE_BOUND = 3600
#: the most jobs one launch of the coordinator claims, under one lease
LAUNCH_JOBS = 5
#: the claimant every helper's job is done by, and who holds the lease
COORDINATOR = "coordinator"
#: a job of the first kind is not claimed under the lease that claimed its
#: row's job of the second
PAIRS = {"review": "record", "grade": "seal"}

#: the longest job id the board takes
ID_LIMIT = 200

KINDS = ("seal", "state", "grade", "remedy", "record", "check", "review", "fetch",
         "turn", "compare", "line", "observe", "place", "probe", "lead", "copy")
#: the import fetch (build7): a job of the store's first import, whose helper,
#: the import fetcher, reads the notebook for `principal first-import` alone
COPY = "copy"
#: what a `copy` job's result holds, and nothing else (V2): no views, no list
COPY_RESULT = ("helper", "status", "tabs")
#: the kinds whose work a command of the store does where the record is the
#: store, each with that command: no such job is added or claimed there
RETIRED = {"seal": "principal seal-turn", "lead": "principal draft-question",
           "grade": "principal grade", "copy": "principal view", "fetch": "principal view"}
#: what a `fetch` is still for there, said in its ``inputs`` as ``purpose``
FETCH_PURPOSES = ("revs", "late")
TIERS = ("full", "mid", "small")
FULL = "full"
STATES = ("queued", "claimed", "done", "failed", "waiting")
QUEUED, CLAIMED, DONE, FAILED, WAITING = STATES
#: the states of a job not yet finished
OPEN = (QUEUED, CLAIMED, WAITING)
REASONS = ("refused", "error", "timeout", "superseded", "helper")
TIMEOUT = "timeout"
#: the reason a job of a sitting that closed is closed, which may close a job
#: that no one claimed and which is no measure of how a helper fits its work
SUPERSEDED = "superseded"

#: every field a job may carry; the last two only in some states
FIELDS = ("id", "sitting", "batch", "row", "kind", "tier", "state", "waits_on", "inputs",
          "result", "claimed_by", "attempts", "reason", "created", "updated", "lease")
#: what a jobs file gives for each job; the gate sets the rest
GIVEN = ("id", "sitting", "batch", "row", "kind", "tier", "waits_on", "inputs")
REQUIRED_GIVEN = ("id", "sitting", "batch", "row", "kind", "tier")

PART = re.compile(r"[a-z0-9]+")
JOB_ID = re.compile(r"([a-z0-9]+)-([a-z0-9]+)-([a-z0-9]+)-([a-z]+)")
ADDRESS = re.compile(r"[A-Za-z0-9_.:/#@+~-]{1,200}")
FINGERPRINT = re.compile(r"[0-9a-f]{16,}")
KEY = re.compile(r"[a-z_]{1,40}")
#: a lease's token: what `lease take` prints, and every later mark of the
#: holder carries
TOKEN = re.compile(r"[0-9a-f]{16,64}")


#: said where no board's file stands and one the switch set aside does
ASIDE = ("no board stands in its place, and a board set aside stands beside it: do not init; see "
         "the runbook")


class Refused(Exception):
    """A change the gate will not make, with every reason it will not."""

    def __init__(self, reasons: Iterable[str]):
        self.reasons = list(reasons)
        super().__init__("; ".join(self.reasons))


class Board(NamedTuple):
    """The board as read: the meta or None where no board stands, the jobs
    by id, the rev (0 where no board stands), and every problem of shape."""
    meta: Optional[dict]
    jobs: Dict[str, dict]
    rev: int
    problems: List[str]


# --- what a value may be -------------------------------------------------

def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_address(value) -> bool:
    """A string of 1 to 200 address characters with no space, or an integer."""
    return is_int(value) or (isinstance(value, str) and bool(ADDRESS.fullmatch(value)))


def is_fingerprint(value) -> bool:
    return isinstance(value, str) and bool(FINGERPRINT.fullmatch(value))


def parse_time(text) -> datetime.datetime:
    """An ISO 8601 UTC time, ``2030-01-02T03:04:05Z``; ValueError otherwise."""
    if not isinstance(text, str) or not text.endswith("Z") or "T" not in text \
            or not ADDRESS.fullmatch(text):
        raise ValueError("%r is not an ISO 8601 UTC time ending in Z" % (text,))
    when = datetime.datetime.fromisoformat(text[:-1])
    if when.tzinfo is not None:
        raise ValueError("%r is not an ISO 8601 UTC time ending in Z" % (text,))
    return when.replace(tzinfo=datetime.timezone.utc)


def is_time(value) -> bool:
    try:
        parse_time(value)
    except ValueError:
        return False
    return True


def stamp_of(when: datetime.datetime) -> str:
    """A time as the board stores it."""
    return when.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _values(where: str, value, allow_fingerprint: bool) -> List[str]:
    """What is wrong with an ``inputs`` or ``result`` object."""
    if not isinstance(value, dict):
        return ["%s is not an object" % where]
    out: List[str] = []
    for key in sorted(value, key=str):
        if not isinstance(key, str) or not KEY.fullmatch(key):
            out.append("%s key %r is not [a-z_]{1,40}" % (where, key))
            continue
        v = value[key]
        if is_address(v) or (allow_fingerprint and is_fingerprint(v)):
            continue
        kinds = "an address, an integer or a fingerprint" if allow_fingerprint \
            else "an address"
        out.append("%s.%s is not %s" % (where, key, kinds))
    return out


def inputs_problems(value) -> List[str]:
    return _values("inputs", value, allow_fingerprint=False)


def result_problems(value) -> List[str]:
    return _values("result", value, allow_fingerprint=True)


def copy_result_problems(jid: str, result) -> List[str]:
    """V2 (build7): a `copy` job's result holds `helper`, `status` and `tabs`
    and nothing else; no view of the notebook, and no list of it, reaches the
    board."""
    if not isinstance(result, dict):
        return []
    extra = sorted(set(result) - set(COPY_RESULT), key=str)
    out = ["job %s is a copy: its result holds %s and nothing else, not %s"
           % (jid, ", ".join(COPY_RESULT), ", ".join(map(repr, extra)))] if extra else []
    missing = [k for k in COPY_RESULT if k not in result]
    if missing:
        out.append("job %s is a copy: its result lacks %s" % (jid, ", ".join(missing)))
    return out


def job_id(sitting: str, batch: str, row: str, kind: str) -> str:
    return "%s-%s-%s-%s" % (sitting, batch, row, kind)


# --- the shape of the file -----------------------------------------------

def lease_problems(lease) -> List[str]:
    if not isinstance(lease, dict):
        return ["meta lease is not an object"]
    out: List[str] = []
    for key in sorted(set(lease) - set(LEASE_FIELDS), key=str):
        out.append("meta lease carries an unknown field %r" % key)
    if not is_address(lease.get("by")):
        out.append("meta lease by is not an address")
    if not is_time(lease.get("at")):
        out.append("meta lease at is not an ISO 8601 UTC time")
    jobs = lease.get("jobs")
    if not isinstance(jobs, list) or not all(isinstance(j, str) and JOB_ID.fullmatch(j)
                                             for j in jobs):
        out.append("meta lease jobs is not a list of job ids")
    if not (isinstance(lease.get("token"), str) and TOKEN.fullmatch(lease["token"])):
        out.append("meta lease token is not a token")
    if not is_address(lease.get("taken_by")):
        out.append("meta lease taken_by is not an address")
    return out


def _mark_problems(doc, key: str, fields: Tuple[str, ...]) -> List[str]:
    """What is wrong with a record of who did something when: ``by`` an
    address, ``at`` a time, and the other fields as each reads."""
    if not isinstance(doc, dict):
        return ["meta %s is not an object" % key]
    out = ["meta %s carries an unknown field %r" % (key, k)
           for k in sorted(set(doc) - set(fields), key=str)]
    if not is_address(doc.get("by")):
        out.append("meta %s by is not an address" % key)
    if not is_time(doc.get("at")):
        out.append("meta %s at is not an ISO 8601 UTC time" % key)
    if "jobs" in fields and not (isinstance(doc.get("jobs"), list) and all(
            isinstance(j, str) and JOB_ID.fullmatch(j) for j in doc["jobs"])):
        out.append("meta %s jobs is not a list of job ids" % key)
    if "from" in fields and not is_time(doc.get("from")):
        out.append("meta %s from is not an ISO 8601 UTC time" % key)
    return out


def meta_problems(doc) -> List[str]:
    """What is wrong with the board's meta."""
    if not isinstance(doc, dict):
        return ["meta is not an object"]
    out: List[str] = []
    for key in sorted(set(doc) - set(META_FIELDS), key=str):
        out.append("meta carries an unknown field %r" % key)
    for key in META_REQUIRED:
        if key not in doc:
            out.append("meta has no %s" % key)
    if "notebook" in doc and not is_address(doc["notebook"]):
        out.append("meta notebook is not an address")
    for key, least in (("cap_full", 1), ("max_attempts", 0), ("jobs", 0)):
        if key in doc and not (is_int(doc[key]) and doc[key] >= least):
            out.append("meta %s is not a whole number of at least %d" % (key, least))
    if "stamp" in doc and not is_time(doc["stamp"]):
        out.append("meta stamp is not an ISO 8601 UTC time")
    if "lease" in doc:
        out.extend(lease_problems(doc["lease"]))
    if "reconciled" in doc:
        out.extend(_mark_problems(doc["reconciled"], "reconciled", ("by", "at")))
    if "restamped" in doc:
        out.extend(_mark_problems(doc["restamped"], "restamped", ("by", "at", "from")))
    return out


def given_problems(job, where: str) -> List[str]:
    """What is wrong with the fields a jobs file gives: the id and its parts,
    the kind, the tier, what it waits on and its inputs."""
    if not isinstance(job, dict):
        return ["%s is not an object" % where]
    out: List[str] = []
    for key in REQUIRED_GIVEN:
        if key not in job:
            out.append("%s has no %s" % (where, key))
    for key in ("sitting", "batch", "row"):
        if key in job and not (isinstance(job[key], str) and PART.fullmatch(job[key])):
            out.append("%s %s is not [a-z0-9]+" % (where, key))
    if "kind" in job and job["kind"] not in KINDS:
        out.append("%s kind %r is not one of %s" % (where, job["kind"], ", ".join(KINDS)))
    if "tier" in job and job["tier"] not in TIERS:
        out.append("%s tier %r is not one of %s" % (where, job["tier"], ", ".join(TIERS)))
    jid = job.get("id")
    if "id" in job:
        if not isinstance(jid, str) or not JOB_ID.fullmatch(jid):
            out.append("%s id is not <sitting>-<batch>-<row>-<kind>" % where)
        else:
            if len(jid) > ID_LIMIT:
                out.append("%s id is longer than %d characters" % (where, ID_LIMIT))
            if all(isinstance(job.get(k), str) for k in ("sitting", "batch", "row", "kind")) \
                    and jid != job_id(job["sitting"], job["batch"], job["row"], job["kind"]):
                out.append("%s id does not match its sitting, batch, row and kind" % where)
    waits = job.get("waits_on", [])
    if not isinstance(waits, list):
        out.append("%s waits_on is not a list" % where)
    else:
        for w in waits:
            if not isinstance(w, str) or not JOB_ID.fullmatch(w):
                out.append("%s waits on %r, which is not a job id" % (where, w))
        named = [w for w in waits if isinstance(w, str)]
        for w in sorted({w for w in named if named.count(w) > 1}):
            out.append("%s waits on %s twice" % (where, w))
    if "inputs" in job:
        out.extend("%s %s" % (where, p) for p in inputs_problems(job["inputs"]))
    return out


def job_problems(job, where: str) -> List[str]:
    """What is wrong with a job as the board holds it."""
    out = given_problems(job, where)
    if not isinstance(job, dict):
        return out
    for key in sorted(set(job) - set(FIELDS), key=str):
        out.append("%s carries an unknown field %r" % (where, key))
    for key in ("state", "waits_on", "inputs", "result", "attempts", "created", "updated"):
        if key not in job:
            out.append("%s has no %s" % (where, key))
    state = job.get("state")
    if "state" in job and state not in STATES:
        out.append("%s state %r is not one of %s" % (where, state, ", ".join(STATES)))
    if "result" in job:
        out.extend("%s %s" % (where, p) for p in result_problems(job["result"]))
    if "attempts" in job and not (is_int(job["attempts"]) and job["attempts"] >= 0):
        out.append("%s attempts is not a whole number of at least 0" % where)
    for key in ("created", "updated"):
        if key in job and not is_time(job[key]):
            out.append("%s %s is not an ISO 8601 UTC time" % (where, key))
    if job.get("claimed_by") is not None and not is_address(job["claimed_by"]):
        out.append("%s claimed_by is not an address" % where)
    if job.get("lease") is not None and not is_fingerprint(job["lease"]):
        out.append("%s lease is not a fingerprint" % where)
    if state == CLAIMED and job.get("claimed_by") is None:
        out.append("%s is claimed by no one" % where)
    reason = job.get("reason")
    if reason is not None and reason not in REASONS:
        out.append("%s reason %r is not one of %s" % (where, reason, ", ".join(REASONS)))
    if state == FAILED and reason is None:
        out.append("%s failed with no reason" % where)
    if state in STATES and state != FAILED and reason is not None:
        out.append("%s is %s and carries a reason" % (where, state))
    return out


def _waits(job) -> List[str]:
    waits = job.get("waits_on", []) if isinstance(job, dict) else []
    return [w for w in waits if isinstance(w, str)] if isinstance(waits, list) else []


def cycle(jobs: Dict[str, dict]) -> Optional[List[str]]:
    """One cycle among the jobs' waits, as the ids around it, or None.
    A wait on an id not among them is not followed."""
    WHITE, GREY, BLACK = 0, 1, 2
    colour = {jid: WHITE for jid in jobs}
    for start in sorted(jobs):
        if colour[start] != WHITE:
            continue
        path = [start]
        stack = [iter(sorted(_waits(jobs[start])))]
        colour[start] = GREY
        while stack:
            nxt = next(stack[-1], None)
            if nxt is None:
                colour[path.pop()] = BLACK
                stack.pop()
                continue
            if nxt not in colour:
                continue
            if colour[nxt] == GREY:
                return path[path.index(nxt):] + [nxt]
            if colour[nxt] == WHITE:
                colour[nxt] = GREY
                path.append(nxt)
                stack.append(iter(sorted(_waits(jobs[nxt]))))
    return None


def _job_set_problems(jobs: Dict[str, dict]) -> List[str]:
    out: List[str] = []
    for jid in sorted(jobs):
        for w in _waits(jobs[jid]):
            if w not in jobs:
                out.append("jobs/%s waits on %s, which is not on the board" % (jid, w))
    loop = cycle(jobs)
    if loop:
        out.append("the waits run in a cycle: %s" % " -> ".join(loop))
    return out


def problems_of(data) -> Tuple[Optional[dict], Dict[str, dict], int, List[str]]:
    """The meta, the jobs, the rev and every problem of the file's content."""
    if not isinstance(data, dict):
        return None, {}, 0, ["the board is not an object"]
    problems: List[str] = []
    for key in sorted(set(data) - set(TOP_FIELDS), key=str):
        problems.append("the board carries an unknown field %r" % key)
    if data.get("schema") != SCHEMA:
        problems.append("the board's schema is %r, not %d" % (data.get("schema"), SCHEMA))
    rev = data.get("rev")
    if not (is_int(rev) and rev >= 1):
        problems.append("the board's rev is not a whole number of at least 1")
        rev = 0
    meta = data.get("meta")
    problems.extend(meta_problems(meta))
    if not isinstance(meta, dict):
        meta = None
    raw = data.get("jobs")
    jobs: Dict[str, dict] = {}
    if not isinstance(raw, dict):
        problems.append("the board's jobs is not an object")
    else:
        for key in sorted(raw, key=str):
            doc = raw[key]
            where = "jobs/%s" % key
            problems.extend(job_problems(doc, where))
            if isinstance(doc, dict):
                if doc.get("id") != key:
                    problems.append("%s holds the job %r" % (where, doc.get("id")))
                jobs[key] = doc
    problems.extend(_job_set_problems(jobs))
    if meta is not None and is_int(meta.get("jobs")) and meta["jobs"] != len(jobs):
        problems.append("the board counts %d job(s) and holds %d" % (meta["jobs"], len(jobs)))
    return meta, jobs, rev, problems


def kept(path: str) -> Optional[str]:
    """The key of the project whose board, known by its file's ``path``, the
    store keeps; None where the file is the board: the record is the files,
    or the flip left this project's board in its place. RecordFault where
    that cannot be told."""
    from . import record
    if record.which() == record.FILES:
        return None
    project = record.project_of(os.path.dirname(path))
    return project if record.which(cls="board", project=project) == record.STORE else None


def _stored(project: str) -> dict:
    """The stored board as its file would hold it, {} where none stands, in
    one read of the store; OSError where it cannot be read."""
    import sqlite3

    from store import board_rows, core, roles
    try:
        conn = core.open_store(mode="ro")
        try:
            conn.execute("BEGIN")
            return board_rows.export(conn, project)
        finally:
            conn.close()
    except (roles.StoreFail, sqlite3.Error) as exc:
        raise OSError("the store cannot be read: %s" % exc)


def raw(path: str) -> Optional[dict]:
    """What the board's file holds, or would hold where the store keeps the
    board, its shape not looked at; None where no board stands. OSError or
    ValueError where it cannot be read, or stands set aside (`ASIDE`)."""
    project = kept(path)
    if project is not None:
        return _stored(project) or None
    text = regular.read_text(path)
    if text is None and atomic.set_aside(path):
        raise ValueError(ASIDE)
    return None if text is None else json.loads(text)


def load(path: str) -> Board:
    """The board at ``path``, from its file or from the store (`kept`), with
    every problem of shape; where none stands, a board with no meta, no job,
    rev 0 and no problem, or the one problem that it was set aside (`ASIDE`),
    over which nothing is begun or changed."""
    project = kept(path)
    if project is not None:
        try:
            data = _stored(project)
        except OSError as exc:
            return Board(None, {}, 0, ["the board cannot be read: %s" % exc])
        if not data:
            return Board(None, {}, 0, [])
        meta, jobs, rev, problems = problems_of(data)
        return Board(meta, jobs, rev, problems)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return Board(None, {}, 0, [ASIDE] if atomic.set_aside(path) else [])
    except (OSError, ValueError) as exc:
        return Board(None, {}, 0, ["the board %s cannot be read: %s" % (path, exc)])
    meta, jobs, rev, problems = problems_of(data)
    return Board(meta, jobs, rev, problems)


def only_count_wrong(board: Board) -> bool:
    """Whether the board's one problem is its count of jobs, which `repair`
    mends."""
    return len(board.problems) == 1 and board.problems[0].startswith("the board counts ")


def commit(old: Board, new: Board, now: str) -> dict:
    """The file's content for ``new``, written over ``old``: its rev one
    higher than the one read, its stamp ``now``, its count of jobs the
    number it holds."""
    meta = dict(new.meta)
    meta["jobs"] = len(new.jobs)
    meta["stamp"] = now
    return {"schema": SCHEMA, "rev": old.rev + 1, "meta": meta,
            "jobs": {jid: new.jobs[jid] for jid in sorted(new.jobs)}}


def store_board(path: str, old: Board, new: Board, now: str, again: Optional[str] = None) -> int:
    """Write ``new`` over ``old`` where the board is kept; its rev. A file is
    written whole, under the lock its caller holds. In the store the write is
    refused to a call with no record, and is `store.roles.Stale` where another
    write came since ``old`` was read: the exception's ``attempt``, given
    back as ``again`` with the board read anew, is that attempt's line, which
    the new one takes over."""
    project = kept(path)
    if project is None:
        content = commit(old, new, now)
        atomic.write_json(path, content)
        return content["rev"]
    from store import board_rows, roles
    actor = roles.resolve_actor()
    if actor.kind is None:
        raise Refused(["the board is in the store, which takes no write from a call with no "
                       "kind: run it as `principal board …`"])
    attempt = again or "a" + uuid.uuid4().hex[:12]
    try:
        return board_rows.commit(actor, old, new, now, sitting=project, client_id=attempt,
                                 retry=again)["rev"]
    except roles.Stale as exc:
        exc.attempt = attempt
        raise
    except board_rows.OtherBoard:
        # the store's own words name the other project's key
        raise Refused(["a job of one of these ids stands on another project's board; nothing "
                       "was written (attempt %s)" % attempt])
    except roles.StoreFail as exc:
        raise Refused([str(exc)])


# --- the restore's mark and what stands beside the file ------------------

def _in_store(directory: str) -> bool:
    """Whether the store keeps the board of the project ``directory`` is the
    `$STATE` of. A directory that is no project's (a copy being restored) is
    of files alone."""
    from . import record
    try:
        return kept(os.path.join(directory, FILE)) is not None
    except record.RecordFault as exc:
        if exc.why == "no-project":
            return False
        raise


def mark_restored(directory: str, copy_at: Optional[str], restored_at: str) -> None:
    """Leave the restore's mark beside a board just restored; none beside one
    the store keeps, whose own restore says itself."""
    if _in_store(directory):
        return
    path = os.path.join(directory, RESTORED)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"copy_at": copy_at, "restored_at": restored_at}, fh)
        fh.write("\n")
    os.chmod(path, 0o600)


def restored(directory: str) -> Optional[dict]:
    """The restore's mark in ``directory``, {copy_at, restored_at}; None
    where none stands, and where the store keeps the board."""
    if _in_store(directory):
        return None
    path = os.path.join(directory, RESTORED)
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"copy_at": None, "restored_at": None}
    return got if isinstance(got, dict) else {"copy_at": None, "restored_at": None}


def restored_words(mark: dict) -> str:
    return ("the board was restored from a copy of %s and is not reconciled: run board.py "
            "reconcile --by <the sitting's id>" % (mark.get("copy_at") or "an unknown time"))


def unfinished(path: str, state_moves: bool = True, scratch_moves: bool = True) -> Optional[str]:
    """Why the board at ``path`` bars a move, or None. A move of the open
    sitting's `$SCRATCH` is barred while a job is queued, claimed or
    waiting, since a job names paths under the `$SCRATCH` it leaves; a move
    of `$STATE` while a job is claimed, since its helper's mark may be
    written to the board while the board is copied and be lost; either
    while a coordinator's lease stands, for the same reason; and either
    over a board that cannot be read."""
    found = load(path)
    if found.problems:
        return "the board %s does not verify" % path
    if found.meta is None:
        return None
    if found.meta.get("lease"):
        return ("a coordinator's lease stands on the board: a coordinator may write the board "
                "while it is moved, and its write would be lost")
    if scratch_moves:
        open_ = [jid for jid in sorted(found.jobs) if found.jobs[jid].get("state") in OPEN]
        if open_:
            return ("the board holds job(s) queued, claimed or waiting: %s; a job names paths "
                    "under the $SCRATCH a move leaves" % ", ".join(open_))
    if state_moves:
        claimed = [jid for jid in sorted(found.jobs) if found.jobs[jid].get("state") == CLAIMED]
        if claimed:
            return ("the board holds job(s) claimed: %s; a helper's mark may be written to the "
                    "board while $STATE is copied, and be lost" % ", ".join(claimed))
    return None


# --- the changes ---------------------------------------------------------

def _sound(board: Board) -> None:
    """Refuse to decide anything over a board that does not verify, or
    one not yet begun."""
    if board.problems:
        raise Refused(["the board does not verify: %s" % p for p in board.problems])
    if board.meta is None:
        raise Refused(["no board stands yet; run board.py init first"])


def _time(board: Board, now: str) -> datetime.datetime:
    """The time handed in, refused where it is not one or reads earlier than
    the board's last stamp."""
    try:
        at = parse_time(now)
    except ValueError as exc:
        raise Refused(["the clock: %s" % exc])
    last = board.meta.get("stamp") if board.meta else None
    if last and at < parse_time(last):
        raise Refused(["the clock reads %s, earlier than the board's last write at %s: the "
                       "clock was stepped back, and nothing is written" % (now, last)])
    return at


def _job(board: Board, jid: str) -> dict:
    job = board.jobs.get(jid)
    if job is None:
        raise Refused(["no job %s on the board" % jid])
    return job


def _set(job: dict, **changes) -> dict:
    """The job after ``changes``; a change to None takes the field off."""
    data = dict(job)
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return data


def _with(board: Board, jobs: Optional[Dict[str, dict]] = None,
          meta: Optional[dict] = None) -> Board:
    every = dict(board.jobs)
    every.update(jobs or {})
    return Board(dict(board.meta if meta is None else meta), every, board.rev, [])


def lease_print(token: str) -> str:
    """The fingerprint of a lease's token, recorded on each job claimed
    under it: it tells the lease a claim was made under, and is not the
    token."""
    return hashlib.sha256(("lease:" + token).encode("utf-8")).hexdigest()[:32]


def _under(job: dict, by, token: Optional[str], reasons: List[str]) -> None:
    """Refuse the coordinator a mark of a job claimed under another lease
    than the one whose token it carries: a lapsed launch's claim goes back
    by `release`, never by another launch's mark."""
    if by != COORDINATOR or job.get("state") != CLAIMED:
        return
    if not token or job.get("lease") != lease_print(token):
        reasons.append("job %s was claimed under another lease: it goes back by release, "
                       "never by this launch's mark" % job["id"])


def _holder(board: Board, by, token: Optional[str], reasons: List[str]) -> None:
    """Refuse the coordinator a change without the standing lease's token:
    the lease taken by another launch, or none standing, is not its."""
    if by != COORDINATOR:
        return
    lease = board.meta.get("lease")
    if not lease or lease.get("by") != COORDINATOR:
        reasons.append("the coordinator holds no lease: the speaking session takes one for it "
                       "and hands it the token")
    elif token != lease.get("token"):
        reasons.append("--lease is not the standing lease's token: this launch does not hold "
                       "the lease, and stops")


def _renew(meta: dict, by, now: str, claimed: Optional[str] = None,
           token: Optional[str] = None) -> dict:
    """The meta with its lease renewed at ``now`` where ``by`` holds it by
    ``token``, and ``claimed`` counted under it."""
    lease = meta.get("lease")
    if not lease or lease.get("by") != by or lease.get("token") != token:
        return meta
    lease = dict(lease, at=now)
    if claimed:
        lease["jobs"] = list(lease.get("jobs", [])) + [claimed]
    return dict(meta, lease=lease)


def init(board: Board, notebook, now: str, cap: int = CAP_FULL,
         max_attempts: int = MAX_ATTEMPTS) -> Board:
    """The board begun: no job, the settings given."""
    reasons = ["the board does not verify: %s" % p for p in board.problems]
    if board.meta is not None or board.rev:
        reasons.append("the board already exists")
    if not is_time(now):
        reasons.append("the clock: %r is not an ISO 8601 UTC time" % (now,))
    meta = {"cap_full": cap, "max_attempts": max_attempts, "notebook": notebook, "jobs": 0,
            "stamp": now}
    reasons.extend(meta_problems(meta))
    if reasons:
        raise Refused(reasons)
    return Board(meta, {}, 0, [])


def add(board: Board, given, now: str) -> Tuple[Board, List[str]]:
    """The jobs of a jobs file put on the board, queued. A job already there
    with the same fields is skipped; one with other fields, a wait on a job
    neither there nor in the file, a cycle and an id that does not match its
    own parts are refused. Returns the board and the ids added."""
    _sound(board)
    _time(board, now)
    if not isinstance(given, list):
        raise Refused(["the jobs file is not a list"])
    reasons: List[str] = []
    new: Dict[str, dict] = {}
    for i, job in enumerate(given):
        where = "job %d" % i
        if isinstance(job, dict) and isinstance(job.get("id"), str):
            where = "job %s" % job["id"]
        if isinstance(job, dict):
            for key in sorted(set(job) - set(GIVEN), key=str):
                reasons.append("%s gives %r, which the gate sets or the file may not give"
                               % (where, key))
        found = given_problems(job, where)
        reasons.extend(found)
        if found or not isinstance(job, dict) or set(job) - set(GIVEN):
            continue
        job = {"id": job["id"], "sitting": job["sitting"], "batch": job["batch"],
               "row": job["row"], "kind": job["kind"], "tier": job["tier"],
               "waits_on": list(job.get("waits_on", [])), "inputs": dict(job.get("inputs", {}))}
        jid = job["id"]
        if jid in new:
            if _same(new[jid], job):
                continue
            reasons.append("%s is given twice with different fields" % where)
            continue
        if jid in board.jobs:
            held = {k: board.jobs[jid].get(k) for k in GIVEN}
            if not _same(held, job):
                differ = [k for k in GIVEN if not _same({k: held[k]}, {k: job[k]})]
                reasons.append("%s is on the board with other %s" % (where, ", ".join(differ)))
            continue
        new[jid] = job
    if reasons:
        raise Refused(reasons)
    every = dict(board.jobs)
    every.update(new)
    for jid in sorted(new):
        for w in new[jid]["waits_on"]:
            if w not in every:
                reasons.append("job %s waits on %s, which is neither on the board nor in "
                               "the file" % (jid, w))
    loop = cycle(every)
    if loop:
        reasons.append("the waits would run in a cycle: %s" % " -> ".join(loop))
    if reasons:
        raise Refused(reasons)
    added = {}
    for jid, job in new.items():
        added[jid] = dict(job, state=QUEUED, result={}, attempts=0, created=now, updated=now)
    return _with(board, added), sorted(added)


def refuse_retired(jobs, at: str, held: bool = False) -> None:
    """Refused where one of ``jobs``, given or held, is of a kind retired at
    the record ``at``, `files` or `store`, which the caller has asked. At
    `files` none is. One line per job, ``retired-kind: KIND, use COMMAND``
    first; of jobs the board holds (``held``), the way each is cleared too."""
    from . import record
    if at != record.STORE:
        return
    reasons: List[str] = []
    for job in jobs:
        kind = job.get("kind") if isinstance(job, dict) else None
        if not isinstance(kind, str) or kind not in RETIRED:
            continue
        said = "retired-kind: %s, use %s" % (kind, RETIRED[kind])
        if kind == "fetch":
            inputs = job.get("inputs")
            if isinstance(inputs, dict) and inputs.get("purpose") in FETCH_PURPOSES:
                continue
            said += " (a fetch whose inputs.purpose is %s stands)" % " or ".join(FETCH_PURPOSES)
        if isinstance(job.get("id"), str) and JOB_ID.fullmatch(job["id"]):
            said += "; job %s" % job["id"]
        state = job.get("state") if held else None
        if state in (QUEUED, WAITING) or state == FAILED and job.get("reason") != SUPERSEDED:
            said += " is %s: fail it with the reason %s" % (state, SUPERSEDED)
        elif state in STATES:
            said += " is %s" % state
        reasons.append(said)
    if reasons:
        raise Refused(reasons)


def _same(a: dict, b: dict) -> bool:
    """Two jobs' given fields alike, what each waits on compared as a set."""
    def norm(job):
        out = dict(job)
        if isinstance(out.get("waits_on"), list):
            out["waits_on"] = sorted(map(str, out["waits_on"]))
        return out
    return norm(a) == norm(b)


def is_runnable(board: Board, job: dict) -> bool:
    return job.get("state") == QUEUED and all(
        board.jobs.get(w, {}).get("state") == DONE for w in _waits(job))


def claimed_full(board: Board) -> int:
    return sum(1 for j in board.jobs.values()
               if j.get("state") == CLAIMED and j.get("tier") == FULL)


def superseded(job: dict) -> bool:
    """A job failed ``superseded``: closed, never retried, and not among the
    jobs not done."""
    return job.get("state") == FAILED and job.get("reason") == SUPERSEDED


def _behind(board: Board, failed) -> List[str]:
    """The queued jobs that wait, directly or through jobs not yet done, on
    a job ``failed`` says yes of."""
    memo: Dict[str, bool] = {}

    def stuck(jid: str) -> bool:
        if jid in memo:
            return memo[jid]
        memo[jid] = False
        job = board.jobs[jid]
        found = False
        for w in _waits(job):
            dep = board.jobs.get(w)
            if dep is None or dep["state"] == DONE:
                continue
            if (dep["state"] == FAILED and failed(dep)) or stuck(w):
                found = True
                break
        memo[jid] = found
        return found

    return [jid for jid in sorted(board.jobs)
            if board.jobs[jid]["state"] == QUEUED and stuck(jid)]


def blocked(board: Board) -> List[str]:
    """The queued jobs that cannot run until a failed job is queued again:
    each waits, directly or through jobs not yet done, on one that failed
    and was not superseded, which a retry may still run."""
    return _behind(board, lambda dep: not superseded(dep))


def behind_superseded(board: Board) -> List[str]:
    """The queued jobs that wait, directly or through jobs not yet done, on
    a job failed ``superseded``: none of them can run, and each is itself
    superseded or added anew."""
    return _behind(board, superseded)


def retryable(board: Board) -> List[str]:
    """The failed jobs a retry may still queue: attempts left, and not
    superseded."""
    return [jid for jid in sorted(board.jobs)
            if board.jobs[jid]["state"] == FAILED and not superseded(board.jobs[jid])
            and board.jobs[jid]["attempts"] < board.meta["max_attempts"]]


def _oldest(job: dict):
    return (parse_time(job["created"]), job["id"])


def waited_on(board: Board, jid: str) -> List[str]:
    """``jid`` and every job it waits on, directly or through others."""
    seen, stack = [], [jid]
    while stack:
        top = stack.pop()
        if top in seen or top not in board.jobs:
            continue
        seen.append(top)
        stack.extend(_waits(board.jobs[top]))
    return seen


def runnable(board: Board, only: Optional[str] = None) -> Tuple[List[str], List[str]]:
    """The runnable jobs, oldest first then by id, and those of them the cap
    on the full tier withholds; with ``only``, among that job and the jobs
    it waits on, directly or through others, alone."""
    _sound(board)
    among = board.jobs.values()
    if only is not None:
        _job(board, only)
        among = [board.jobs[j] for j in waited_on(board, only)]
    ready = sorted((j for j in among if is_runnable(board, j)), key=_oldest)
    full = claimed_full(board) >= board.meta["cap_full"]
    shown = [j["id"] for j in ready if not (full and j["tier"] == FULL)]
    held = [j["id"] for j in ready if full and j["tier"] == FULL]
    return shown, held


def _row_job(job: dict, kind: str) -> str:
    return job_id(job["sitting"], job["batch"], job["row"], kind)


def claim(board: Board, jid: str, by, now: str, token: Optional[str] = None) -> Board:
    """A runnable job claimed. A claim by the coordinator needs the lease,
    renews it and is counted under it: refused past ``LAUNCH_JOBS`` claims
    under one lease, and for a ``review`` or a ``grade`` whose row's
    ``record`` or ``seal`` was claimed under the same lease."""
    _sound(board)
    _time(board, now)
    job = _job(board, jid)
    reasons: List[str] = []
    if not is_address(by):
        reasons.append("the claimant %r is not an address" % by)
    if not is_runnable(board, job):
        if job["state"] != QUEUED:
            reasons.append("job %s is %s, not queued" % (jid, job["state"]))
        else:
            open_ = [w for w in _waits(job) if board.jobs[w]["state"] != DONE]
            reasons.append("job %s waits on %s, not done" % (jid, ", ".join(open_)))
    if job["tier"] == FULL and claimed_full(board) >= board.meta["cap_full"]:
        reasons.append("the cap is reached: %d of the full tier claimed, cap %d"
                       % (claimed_full(board), board.meta["cap_full"]))
    if by == COORDINATOR:
        lease = board.meta.get("lease")
        _holder(board, by, token, reasons)
        if lease:
            under = list(lease.get("jobs", []))
            if len(under) >= LAUNCH_JOBS:
                reasons.append("%d jobs were claimed under this lease, the most one launch "
                               "runs: drop the lease and stop" % LAUNCH_JOBS)
            first = PAIRS.get(job["kind"])
            if first and _row_job(job, first) in under:
                reasons.append("the %s of job %s's row was claimed under this lease: its %s "
                               "is started by another launch, which never held the %s's reply"
                               % (first, jid, job["kind"], first))
    if reasons:
        raise Refused(reasons)
    meta = _renew(board.meta, by, now, claimed=jid, token=token)
    mark = lease_print(token) if by == COORDINATOR else None
    return _with(board, {jid: _set(job, state=CLAIMED, claimed_by=by, updated=now, lease=mark)},
                 meta)


def _held_by(job: dict, by, reasons: List[str]) -> None:
    if job["state"] != CLAIMED:
        reasons.append("job %s is %s, not claimed" % (job["id"], job["state"]))
    elif job.get("claimed_by") != by:
        reasons.append("job %s is claimed by %s, not %s" % (job["id"], job["claimed_by"], by))


def done(board: Board, jid: str, by, result, now: str, token: Optional[str] = None) -> Board:
    """A claimed job done by its claimant, with its result."""
    _sound(board)
    _time(board, now)
    job = _job(board, jid)
    reasons: List[str] = []
    _held_by(job, by, reasons)
    _holder(board, by, token, reasons)
    _under(job, by, token, reasons)
    reasons.extend(result_problems(result))
    if job.get("kind") == COPY:
        reasons.extend(copy_result_problems(jid, result))
    if reasons:
        raise Refused(reasons)
    return _with(board, {jid: _set(job, state=DONE, result=dict(result), updated=now)},
                 _renew(board.meta, by, now, token=token))


def fail(board: Board, jid: str, by, reason: str, now: str,
         token: Optional[str] = None) -> Board:
    """A claimed job failed by its claimant, with the code of the reason.
    A job ``queued`` or ``waiting`` is failed ``superseded`` with no claim,
    its attempts unchanged, since a job that waits on one not done can never
    be claimed and a sitting that ended left its jobs to no one; every other
    reason needs the claim. A job already ``failed`` with attempts left
    whose purpose is outlived is failed ``superseded`` the same way, so
    that no retry is offered of it; one failed ``superseded`` already is
    refused, since the change would change nothing."""
    _sound(board)
    _time(board, now)
    job = _job(board, jid)
    reasons: List[str] = []
    if not is_address(by):
        reasons.append("the claimant %r is not an address" % by)
    if reason == SUPERSEDED and job["state"] == FAILED and job.get("reason") == SUPERSEDED:
        reasons.append("job %s is failed superseded already" % jid)
    elif not (reason == SUPERSEDED and job["state"] in (QUEUED, WAITING, FAILED)):
        _held_by(job, by, reasons)
    _holder(board, by, token, reasons)
    _under(job, by, token, reasons)
    if reason not in REASONS:
        reasons.append("the reason %r is not one of %s" % (reason, ", ".join(REASONS)))
    if reasons:
        raise Refused(reasons)
    return _with(board, {jid: _set(job, state=FAILED, reason=reason, updated=now)},
                 _renew(board.meta, by, now, token=token))


def retry(board: Board, jid: str, now: str) -> Board:
    """A failed job queued again, with one more attempt; refused once its
    attempts are at the board's limit."""
    _sound(board)
    _time(board, now)
    job = _job(board, jid)
    reasons: List[str] = []
    if job["state"] != FAILED:
        reasons.append("job %s is %s, not failed" % (jid, job["state"]))
    elif job.get("reason") == SUPERSEDED:
        reasons.append("job %s was failed superseded: its purpose is outlived, and it is "
                       "not run again; a job still wanted is added anew" % jid)
    if job["attempts"] >= board.meta["max_attempts"]:
        reasons.append("job %s is at the limit of %d attempts"
                       % (jid, board.meta["max_attempts"]))
    if reasons:
        raise Refused(reasons)
    return _with(board, {jid: _set(job, state=QUEUED, attempts=job["attempts"] + 1,
                                   reason=None, claimed_by=None, lease=None, updated=now)})


def _quiet(when: str, at: datetime.datetime, older_than: int) -> bool:
    return (at - parse_time(when)).total_seconds() > older_than


def stale(board: Board, older_than: int, now: str) -> List[dict]:
    """The claimed jobs not updated for more than ``older_than`` seconds
    before ``now``, longest quiet first."""
    at = parse_time(now)
    found = [j for j in board.jobs.values() if j["state"] == CLAIMED
             and _quiet(j["updated"], at, older_than)]
    return sorted(found, key=lambda j: (parse_time(j["updated"]), j["id"]))


def release(board: Board, older_than: int, now: str,
            jid: Optional[str] = None) -> Tuple[Board, List[str]]:
    """Every claimed job not updated for more than ``older_than`` seconds,
    or with ``jid`` that one alone, queued again with one more attempt, or
    failed with ``timeout`` once its attempts are at the limit; and a lease
    not renewed for more than ``older_than`` seconds taken off. Returns the
    board and a line for each thing done."""
    _sound(board)
    at = _time(board, now)
    if not (is_int(older_than) and older_than >= 0):
        raise Refused(["--older-than is not a whole number of seconds"])
    quiet = stale(board, older_than, now)
    if jid is not None:
        job = _job(board, jid)
        if job["state"] != CLAIMED:
            raise Refused(["job %s is %s, not claimed" % (jid, job["state"])])
        if job not in quiet:
            raise Refused(["job %s was updated %s, not more than %d seconds before %s"
                           % (jid, job["updated"], older_than, now)])
        quiet = [job]
    changed: Dict[str, dict] = {}
    said: List[str] = []
    for job in quiet:
        if job["attempts"] >= board.meta["max_attempts"]:
            changed[job["id"]] = _set(job, state=FAILED, reason=TIMEOUT, updated=now)
            said.append("failed %s: timeout, at the limit of attempts" % job["id"])
        else:
            changed[job["id"]] = _set(job, state=QUEUED, attempts=job["attempts"] + 1,
                                      claimed_by=None, lease=None, updated=now)
            said.append("released %s: queued again" % job["id"])
    meta = dict(board.meta)
    lease = meta.get("lease")
    if lease and _quiet(lease["at"], at, older_than):
        meta.pop("lease")
        said.append("cleared the lease of %s, quiet since %s" % (lease["by"], lease["at"]))
    return _with(board, changed, meta), said


def wait(board: Board, jid: str, now: str) -> Board:
    """A queued job held for the principal."""
    _sound(board)
    _time(board, now)
    job = _job(board, jid)
    if job["state"] != QUEUED:
        raise Refused(["job %s is %s, not queued" % (jid, job["state"])])
    return _with(board, {jid: _set(job, state=WAITING, updated=now)})


def resume(board: Board, jid: str, now: str) -> Board:
    """A job the principal held, queued again."""
    _sound(board)
    _time(board, now)
    job = _job(board, jid)
    if job["state"] != WAITING:
        raise Refused(["job %s is %s, not waiting" % (jid, job["state"])])
    return _with(board, {jid: _set(job, state=QUEUED, updated=now)})


def take_lease(board: Board, by, now: str, token: str, holder=COORDINATOR) -> Board:
    """The lease taken by ``by``, the speaking session, for ``holder``, under
    ``token``, which the session hands the launch it starts and the launch
    carries on every later mark: refused where ``by`` is the holder itself,
    so that a launch never mints itself a lease, and while one stands that
    was renewed no more than ``LEASE_BOUND`` seconds before ``now``."""
    _sound(board)
    at = _time(board, now)
    reasons: List[str] = []
    if not is_address(by):
        reasons.append("the taker %r is not an address" % by)
    if holder != COORDINATOR:
        reasons.append("a lease is taken for the coordinator alone, not %r" % (holder,))
    if by == holder:
        reasons.append("%s takes no lease for itself: the speaking session takes it and hands "
                       "it the token" % holder)
    if not (isinstance(token, str) and TOKEN.fullmatch(token)):
        reasons.append("the token is not a token")
    lease = board.meta.get("lease")
    if lease and not _quiet(lease["at"], at, LEASE_BOUND):
        reasons.append("a lease of %s, taken by %s, stands, renewed at %s: one coordinator at "
                       "a time" % (lease["by"], lease.get("taken_by"), lease["at"]))
    if reasons:
        raise Refused(reasons)
    return _with(board, meta=dict(board.meta, lease={"by": holder, "taken_by": by, "at": now,
                                                     "jobs": [], "token": token}))


def drop_lease(board: Board, by, now: str, token: Optional[str] = None) -> Board:
    """The lease dropped: by its holder, the coordinator, with its token; or,
    with no token, by the session that took it (``taken_by``), for a
    coordinator read as gone that never dropped it."""
    _sound(board)
    _time(board, now)
    lease = board.meta.get("lease")
    if not lease:
        raise Refused(["no lease stands"])
    if by == lease.get("by"):
        if by == COORDINATOR and token != lease.get("token"):
            raise Refused(["--lease is not the standing lease's token: this launch does not "
                           "hold the lease"])
    elif by != lease.get("taken_by"):
        raise Refused(["the lease is held by %s and was taken by %s, not %s"
                       % (lease.get("by"), lease.get("taken_by"), by)])
    meta = dict(board.meta)
    meta.pop("lease")
    return _with(board, meta=meta)


def reconcile(board: Board, by, now: str) -> Tuple[Board, List[str]]:
    """A board restored from a copy, reconciled: every job not done or failed
    failed ``superseded``, whatever its state, the lease taken off, and who
    reconciled it and when recorded. A job done in the copy stays done.
    Returns the board and the ids failed."""
    _sound(board)
    _time(board, now)
    if not is_address(by):
        raise Refused(["the sitting %r is not an address" % by])
    changed = {jid: _set(j, state=FAILED, reason=SUPERSEDED, updated=now)
               for jid, j in board.jobs.items() if j["state"] in OPEN}
    meta = dict(board.meta)
    meta.pop("lease", None)
    meta["reconciled"] = {"by": by, "at": now}
    return _with(board, changed, meta), sorted(changed)


def restamp(board: Board, by, now: str) -> Tuple[Board, str]:
    """A board whose last stamp is ahead of the clock, its stamp set to the
    clock's, at the principal's word, with who did it, when, and the stamp
    it had. Refused where the stamp is not ahead. Returns the board and the
    stamp it had. The jobs' own times are left as they stand."""
    _sound(board)
    try:
        at = parse_time(now)
    except ValueError as exc:
        raise Refused(["the clock: %s" % exc])
    if not is_address(by):
        raise Refused(["the sitting %r is not an address" % by])
    old = board.meta["stamp"]
    if parse_time(old) <= at:
        raise Refused(["the board's stamp %s is not ahead of the clock, %s: nothing to "
                       "restamp" % (old, now)])
    meta = dict(board.meta, stamp=now, restamped={"by": by, "at": now, "from": old})
    lease = meta.get("lease")
    if lease and parse_time(lease["at"]) > at:
        # renewed by the clock that ran ahead: it would hold every take and
        # every release until the clock passed it
        meta.pop("lease")
    return _with(board, meta=meta), old


def show(board: Board, jid: str) -> dict:
    _sound(board)
    return _job(board, jid)


def status(board: Board) -> dict:
    """Counts by state and by kind, the ids waiting on the principal, the
    queued ids a failure blocks, and per kind how many jobs failed and how
    many took more than one attempt: the measure of how well a helper fits
    its work; with the rev, the last write's time, the lease, and the line
    doc the last `probe` done names (``last_probe``), which a resume reads. A job
    failed ``superseded`` is counted by state and kind and not in the fit,
    failed or retried: it was closed with its sitting, and says nothing of
    the helper. Nor is it among the jobs not done: not among the failed
    jobs a retry may queue (``retryable``), and a queued job behind it is
    not blocked, which a retry could mend, but ``behind_superseded``."""
    _sound(board)
    jobs = [board.jobs[j] for j in sorted(board.jobs)]
    states = {s: sum(1 for j in jobs if j["state"] == s) for s in STATES}
    kinds = {k: sum(1 for j in jobs if j["kind"] == k) for k in KINDS
             if any(j["kind"] == k for j in jobs)}
    measured = [j for j in jobs if j.get("reason") != SUPERSEDED]
    fit = {k: {"failed": sum(1 for j in measured if j["kind"] == k and j["state"] == FAILED),
               "retried": sum(1 for j in measured if j["kind"] == k and j["attempts"] > 0)}
           for k in kinds}
    lease = board.meta.get("lease")
    if lease:
        lease = {k: v for k, v in lease.items() if k != "token"}
    probes = [j for j in jobs if j["kind"] == "probe" and j["state"] == DONE
              and isinstance(j.get("result"), dict) and j["result"].get("line_doc")]
    probes.sort(key=lambda j: (str(j.get("updated") or ""), j["id"]))
    probe = ({"id": probes[-1]["id"], "line_doc": probes[-1]["result"]["line_doc"],
              "updated": probes[-1].get("updated")} if probes else None)
    return {"rev": board.rev, "stamp": board.meta["stamp"], "lease": lease,
            "states": states, "kinds": kinds, "last_probe": probe,
            "waiting": [j["id"] for j in jobs if j["state"] == WAITING],
            "retryable": retryable(board),
            "blocked": blocked(board), "behind_superseded": behind_superseded(board),
            "fit": fit}


def status_lines(found: dict) -> List[str]:
    """The status as the command prints it."""
    lease = found.get("lease")
    out = ["rev %d, last written %s" % (found["rev"], found["stamp"])]
    out.append("lease: " + ("%s, renewed %s, %d job(s) claimed under it"
                            % (lease["by"], lease["at"], len(lease.get("jobs", [])))
                            if lease else "none"))
    out.append("states: " + ", ".join("%s %d" % (s, n) for s, n in found["states"].items()))
    out.append("kinds: " + (", ".join("%s %d" % (k, n) for k, n in found["kinds"].items())
                            or "none"))
    out.append("waiting on the principal: " + (", ".join(found["waiting"]) or "none"))
    out.append("failed with attempts left: " + (", ".join(found["retryable"]) or "none"))
    out.append("blocked by a failed job: " + (", ".join(found["blocked"]) or "none"))
    if found["behind_superseded"]:
        out.append("behind a superseded job: " + ", ".join(found["behind_superseded"]))
    for kind, f in found["fit"].items():
        out.append("fit %s: failed %d, retried %d" % (kind, f["failed"], f["retried"]))
    probe = found.get("last_probe")
    out.append("line doc of the last probe: " + ("%s (%s, done %s)" % (
        probe["line_doc"], probe["id"], probe["updated"]) if probe else "none"))
    return out


# --- the old shape, taken once -------------------------------------------

#: the collections the artifact's store was exported in, and its one meta
#: document
EXPORT_META, EXPORT_BOARD, EXPORT_JOBS = "meta", "board", "jobs"
EXPORT_META_FIELDS = ("schema", "cap_full", "max_attempts", "notebook", "claims", "jobs")


def load_export(directory: str, versions_path: str) -> Tuple[Optional[dict], Dict[str, dict],
                                                              List[str]]:
    """An export of the board as the artifact's store held it, one JSON file
    per document at ``<dir>/<collection>/<doc_id>.json``, with the versions
    file naming the version of each: its meta document, its jobs and every
    problem of its shape, a partial export among them."""
    problems: List[str] = []
    meta: Optional[dict] = None
    jobs: Dict[str, dict] = {}
    try:
        with open(versions_path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError) as exc:
        problems.append("the versions file cannot be read: %s" % exc)
        raw = {}
    if not isinstance(raw, dict):
        problems.append("the versions file is not an object")
        raw = {}
    versions = {k: v for k, v in raw.items() if is_int(v) and v >= 1}
    for key in sorted(set(raw) - set(versions)):
        problems.append("the version of %s is not a whole number of at least 1" % key)
    if not os.path.isdir(directory):
        return None, {}, problems + ["no export directory at %s" % directory]
    exported: List[str] = []
    for collection in sorted(os.listdir(directory)):
        where = os.path.join(directory, collection)
        if not os.path.isdir(where):
            continue
        if collection not in (EXPORT_META, EXPORT_JOBS):
            problems.append("the export holds an unknown collection %s" % collection)
            continue
        for name in sorted(os.listdir(where)):
            if not name.endswith(".json"):
                continue
            doc_id = name[:-5]
            key = "%s/%s" % (collection, doc_id)
            exported.append(key)
            try:
                with open(os.path.join(where, name), encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (OSError, ValueError) as exc:
                problems.append("%s cannot be read: %s" % (key, exc))
                continue
            if collection == EXPORT_META:
                if doc_id != EXPORT_BOARD:
                    problems.append("the export holds an unknown document %s" % key)
                    continue
                if not isinstance(doc, dict):
                    problems.append("meta/board is not an object")
                    continue
                meta = doc
                for field in sorted(set(doc) - set(EXPORT_META_FIELDS)):
                    problems.append("meta/board carries an unknown field %r" % field)
                if doc.get("schema") != 1:
                    problems.append("meta/board schema is %r, not 1" % doc.get("schema"))
                continue
            problems.extend(job_problems(doc, key))
            if isinstance(doc, dict):
                if doc.get("id") != doc_id:
                    problems.append("%s holds the job %r" % (key, doc.get("id")))
                jobs[doc_id] = doc
    problems.extend(_job_set_problems(jobs))
    for key in exported:
        if key not in versions:
            problems.append("the versions file does not name %s" % key)
    for key in sorted(set(versions) - set(exported)):
        problems.append("the versions file names %s, which the export does not hold" % key)
    if meta is None:
        problems.append("the export holds no meta/board")
    elif is_int(meta.get("jobs")) and meta["jobs"] != len(jobs):
        problems.append("the board held %d job(s) and the export %d: the export is partial"
                        % (meta["jobs"], len(jobs)))
    return meta, jobs, problems


def import_export(board: Board, directory: str, versions_path: str, now: str) -> Board:
    """The board the artifact's export holds, taken into the file where no
    board stands yet: its settings and its jobs as they were, no lease."""
    if board.meta is not None or board.rev or board.problems:
        raise Refused(["a board stands already; an export is taken only where none does"])
    if not is_time(now):
        raise Refused(["the clock: %r is not an ISO 8601 UTC time" % (now,)])
    meta, jobs, problems = load_export(directory, versions_path)
    if problems:
        raise Refused(["the export does not verify: %s" % p for p in problems])
    new = {"cap_full": meta.get("cap_full"), "max_attempts": meta.get("max_attempts"),
           "notebook": meta.get("notebook"), "jobs": len(jobs), "stamp": now}
    reasons = meta_problems(new)
    if reasons:
        raise Refused(["the export's meta/board: %s" % p for p in reasons])
    return Board(new, dict(jobs), 0, [])
