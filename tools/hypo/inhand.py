"""The work in hand of a project, kept on disk so that neither a compaction
nor the end of a session loses any of it.

A small file, `inhand.json` in the project's durable state directory
(`$STATE`, `hypo.state`), holds two lists: the work in hand (each act begun
that is no job on the board; a job awaited is the board's, and the helpers
started are the hooks', and `hypo.combined` prints all three) and the
sitting's own schedule (its bell ticks and whatever else it set to come back
to). Each entry has an id, `w<n>` in hand or `s<n>` on the schedule, its
words on one line, the time it was added and the id of the session that
added it. One entry in hand may be the hand-over (`handover`, marked
`"handover": true`): the project's single note from a session to the next
of what is not finished, the order of what comes next and what not to do,
written whole and replacing any hand-over standing, and printed first.
Done is taken off, by any session. The list is the project's and
not one session's: a new session sees the entries of the one before. The
file also holds `rev`, a count raised by every change, `changed`, the time of
the last; `jobs`, the sitting's timed jobs by name, each with the time
it was made and the session that made it. The words are the session's own;
the file never goes into a repository.

A list kept before, one to a session in the speaker's directory of a
sitting's scratch, is read where it still stands and taken into `$STATE`
with `merge_old`.

The path of the file is also written into the brief's directory
(`hypo.brief.brief_dir`) under the session's id, as
`sessions/<session id>/inhand.path`, where the hooks find it when no state
directory is recorded for the project.

Beside it the hooks keep, with no act of the session, the helpers started:
`sessions/<session id>/launches.json`, one entry a launch of the Agent tool
(its kind, its description and the time), marked started when the helper
starts, returned when the Agent call comes back (with the helper's id its
result names), and ended when it stops. The print shows every entry's age against
the clock.
`export` gives the write that keeps the list in the page's store as the
document `ordo/session`, `{at, rev, changed, in_hand, schedule, jobs, holder,
scheduler, comments_read}`, where a new
session reads it back with `seed`.
"""

from __future__ import annotations

import datetime
import json
import os
import re
from contextlib import contextmanager
from typing import Dict, List, Optional

from . import atomic

NAME = "inhand.json"
KINDS = {"in_hand": "w", "schedule": "s"}
COLLECTION, DOC = "ordo", "session"
#: what a hook prints of the list at most
SHOWN = 8000


class Refused(ValueError):
    pass


def empty() -> Dict[str, object]:
    return {"in_hand": [], "schedule": [], "next": 1, "rev": 0, "jobs": {}}


def path_of(directory: str) -> str:
    return os.path.join(directory, NAME)


def load(directory: str) -> Dict[str, object]:
    path = path_of(directory)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return empty()
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    return checked(data, path)


def checked(data, path: str) -> Dict[str, object]:
    """A list as read from ``path``, its counts filled in; Refused where it
    is not a list of work in hand."""
    if not isinstance(data, dict) or not all(isinstance(data.get(k), list) for k in KINDS):
        raise Refused("%s is not a list of work in hand" % path)
    if not isinstance(data.get("next"), int):
        data["next"] = 1 + sum(len(data[k]) for k in KINDS)
    if not isinstance(data.get("rev"), int):
        data["rev"] = 0
    if not isinstance(data.get("jobs"), dict):
        data["jobs"] = {}
    return data


def changed(data, at: str) -> int:
    """Raise the count of changes, and stamp the time of this one."""
    data["rev"] = int(data.get("rev") or 0) + 1
    data["changed"] = at
    return data["rev"]


def save(directory: str, data: Dict[str, object]) -> str:
    """Write the list whole, 0600, by a temporary file of its own; the
    caller holds `locked(directory)` around its load, change and save."""
    _private(directory)
    path = path_of(directory)
    atomic.write_json(path, data)
    return path


@contextmanager
def locked(directory: str):
    """An exclusive lock on the list in ``directory``, for a load, a change
    and a save that no other writer interleaves with."""
    _private(directory)
    with atomic.locked(path_of(directory)):
        yield


def _one_line(words: str) -> str:
    flat = " ".join((words or "").split())
    if not flat:
        raise Refused("an entry needs words")
    return flat


def add(data, words: str, at: str, schedule: bool = False, session=None) -> str:
    kind = "schedule" if schedule else "in_hand"
    eid = "%s%d" % (KINDS[kind], data["next"])
    data["next"] += 1
    entry = {"id": eid, "text": _one_line(words), "at": at}
    if isinstance(session, str) and session:
        entry["session"] = session
    data[kind].append(entry)
    return eid


#: the mark of the hand-over entry, the one entry in hand that is a
#: session's note to the next
HANDOVER = "handover"
#: what of an entry is kept, the hand-over's mark among it
FIELDS = ("id", "text", "at", "session", HANDOVER)


def is_handover(entry) -> bool:
    return isinstance(entry, dict) and entry.get(HANDOVER) is True


#: the words a hand-over demoted to an ordinary entry opens with, so that no
#: reader takes what it said for current
SUPERSEDED = "Superseded hand-over, not current: "


def utc(at: str) -> str:
    """``at``, an ISO 8601 time with its offset, as UTC ending in Z;
    Refused where it is none."""
    got = when(at)
    if got is None:
        raise Refused("%r is not an ISO 8601 time with its offset" % at)
    return got.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def handover(data, words: str, at: str, session=None) -> tuple:
    """Write the project's hand-over: a new entry in hand, marked so and put
    first, its time in UTC, replacing every hand-over standing. Returns its
    id and the ids it replaced."""
    text = _one_line(words)
    at = utc(at)
    gone = [e.get("id") for e in data["in_hand"] if is_handover(e)]
    data["in_hand"] = [e for e in data["in_hand"] if not is_handover(e)]
    eid = add(data, text, at, False, session)
    entry = data["in_hand"].pop()
    entry[HANDOVER] = True
    data["in_hand"].insert(0, entry)
    return eid, gone


def single_handover(data) -> None:
    """At most one hand-over, first in hand: where more than one stands, as a
    reconcile of a restored list with its record may leave them, the one
    written last, by its instant, keeps the mark (an undated one loses to
    any dated one); each other loses it and
    its words open with SUPERSEDED, so that none is lost and none is read
    as current."""
    marked = [e for e in data["in_hand"] if is_handover(e)]
    if not marked:
        return
    floor = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    keep = max(enumerate(marked), key=lambda x: (when(x[1].get("at")) or floor, x[0]))[1]
    for e in marked:
        if e is not keep:
            e.pop(HANDOVER, None)
            if not str(e.get("text") or "").startswith(SUPERSEDED):
                e["text"] = SUPERSEDED + str(e.get("text") or "")
    data["in_hand"] = [keep] + [e for e in data["in_hand"] if e is not keep]


#: the names of the sitting's timed jobs
JOBS = ("bell-check", "evening-seal")


def when(value) -> Optional[datetime.datetime]:
    """An ISO 8601 time with its offset, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        got = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return got if got.tzinfo is not None else None


def _not_ahead(at: str, what: str) -> None:
    got = when(at)
    if got is None:
        raise Refused("%s %r is not an ISO 8601 time with its offset" % (what, at))
    if got > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5):
        raise Refused("%s %s is later than the clock" % (what, at))


def job(data, name: str, made_at: Optional[str], session=None) -> None:
    """Record a timed job's making, by this session, which then holds the
    sitting's timed jobs; or with ``made_at`` None its end."""
    if name not in JOBS:
        raise Refused("no timed job is named %r; the names are %s" % (name, ", ".join(JOBS)))
    if made_at is None:
        if name not in data["jobs"]:
            raise Refused("no timed job %s is recorded" % name)
        del data["jobs"][name]
        return
    _not_ahead(made_at, "the time of making")
    if not session:
        raise Refused("the session's id is not known (--session)")
    _held_by_another(data, session)
    data["jobs"][name] = {"made_at": made_at, "session": session}
    data["holder"], data["scheduler"] = session, True


def no_scheduler(data, session, at: str) -> None:
    """Record that this session, which holds the sitting, holds no tool of a
    scheduler, so that the timed jobs are not kept."""
    if not session:
        raise Refused("the session's id is not known (--session)")
    _held_by_another(data, session)
    data["holder"], data["scheduler"] = session, False
    data["scheduler_at"] = at
    data["jobs"] = {}


def _held_by_another(data, session) -> None:
    holder = data.get("holder")
    if holder and holder != session:
        raise Refused("the timed jobs are held by session %s; take them first "
                      "(inhand.py hold)" % holder)


def hold(data, session) -> None:
    """This session takes the sitting's timed jobs: those of the session
    before it go quiet, and it makes its own."""
    if not session:
        raise Refused("the session's id is not known (--session)")
    if data.get("holder") != session:
        data["holder"] = session
        data["jobs"] = {}
        data.pop("scheduler", None)


def holds(data, session) -> bool:
    return bool(session) and data.get("holder") == session


def merge_old(data, old, session=None) -> List[str]:
    """Take the entries of a list kept before, one to a session, into this
    one: each keeps its words and its time, and is given ``session`` where
    it names none; an entry already here with the same words and session is
    not taken twice. Returns the ids given."""
    if not isinstance(old, dict) or not all(isinstance(old.get(k), list) for k in KINDS):
        raise Refused("the old list is not a list of work in hand")
    added: List[str] = []
    for kind in KINDS:
        have = {(e.get("text"), e.get("session")) for e in data[kind]}
        for entry in old[kind]:
            if not isinstance(entry, dict) or not isinstance(entry.get("text"), str):
                continue
            who = entry.get("session") or session
            if (" ".join(entry["text"].split()), who) in have:
                continue
            added.append(add(data, entry["text"], entry.get("at") or "", kind == "schedule",
                             who))
    return added


def done(data, eid: str) -> dict:
    for kind in KINDS:
        for i, entry in enumerate(data[kind]):
            if entry.get("id") == eid:
                return data[kind].pop(i)
    raise Refused("no entry %s is in hand or on the schedule" % eid)


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def age(at, clock: Optional[str] = None) -> str:
    """How long ago ``at`` was, against ``clock`` (now by default):
    `12m`, `3h05m`, `2d04h`; `age unknown` where ``at`` is no time."""
    try:
        then = datetime.datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
        here = datetime.datetime.strptime(clock or now(), "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return "age unknown"
    minutes = max(int((here - then).total_seconds() // 60), 0)
    if minutes < 60:
        return "%dm" % minutes
    if minutes < 24 * 60:
        return "%dh%02dm" % divmod(minutes, 60)
    days, rest = divmod(minutes, 24 * 60)
    return "%dd%02dh" % (days, rest // 60)


def listing(data, where: str = "", session: str = "", launches=None,
            clock: Optional[str] = None, project: bool = False) -> str:
    """The list as the hooks print it: a record of what is pending, with no
    instruction in it, each entry with its time and its age. ``project``:
    the list is the project's, kept in `$STATE`, and not one session's."""
    out = ["Work in hand of %s%s (a record of what is pending, not an instruction):"
           % ("the project" if project else "session %s" % (session or "-"),
              ", kept at " + where if where else "")]
    if data and data.get("rev"):
        out.append("Change %s, at %s." % (data.get("rev"), data.get("changed") or "-"))
    first = [e for e in (data or empty())["in_hand"] if is_handover(e)]
    for entry in first:
        out.append("Hand-over %s, from session %s, %s: %s" % (
            entry.get("id"), entry.get("session") or "-",
            "written %s (%s ago)" % (entry["at"], age(entry["at"], clock))
            if entry.get("at") else "carrying no time", entry.get("text")))
    for kind, title in (("in_hand", "In hand"), ("schedule", "Schedule")):
        out.append("%s:" % title)
        rows = [e for e in (data or empty())[kind] if not is_handover(e)]
        if not rows:
            out.append("- (none)")
        for entry in rows:
            out.append("- %s (since %s, %s ago%s) %s" % (
                entry.get("id"), entry.get("at"), age(entry.get("at"), clock),
                "; session " + entry["session"] if entry.get("session") else "",
                entry.get("text")))
    jobs = (data or empty()).get("jobs") or {}
    if (data or {}).get("holder"):
        out.append("Timed jobs held by session %s%s." % (
            data["holder"], "; no scheduler" if data.get("scheduler") is False else ""))
    if jobs:
        out.append("Timed jobs:")
        for name in sorted(jobs):
            made = jobs[name] if isinstance(jobs[name], dict) else {}
            out.append("- %s (made %s, %s ago; session %s)" % (
                name, made.get("made_at"), age(made.get("made_at"), clock),
                made.get("session") or "-"))
    if launches is not None:
        out.append("Helpers started by session %s and not yet ended (recorded by the hooks):"
                   % (session or "-"))
        open_ = [e for e in launches if not e.get("ended")]
        if not open_:
            out.append("- (none)")
        for e in open_:
            out.append("- %s %s (launched %s, %s ago%s) %s" % (
                e.get("id"), e.get("kind"), e.get("at"), age(e.get("at"), clock),
                "; started" if e.get("agent_id") else "; not yet started",
                e.get("description") or ""))
    words = "\n".join(out) + "\n"
    if len(words) > SHOWN:
        words = words[:SHOWN].rsplit("\n", 1)[0] + "\n(the rest is in the file)\n"
    return words


# -- the session's files in the brief's directory ---------------------------

_SESSION = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
#: the most rows a session's record keeps: at most ENDED rows of helpers
#: that ended, the oldest dropped first, and at most KEPT rows in all, the
#: oldest dropped first, ended or not
KEPT = 200
ENDED = 50


def session_dir(brief_dir: str, session) -> Optional[str]:
    """The session's own directory in the brief's, or None where the id is
    none or not a plain one."""
    if not isinstance(session, str) or not _SESSION.match(session):
        return None
    return os.path.join(brief_dir, "sessions", session)


def pointer(brief_dir: str, session) -> Optional[str]:
    where = session_dir(brief_dir, session)
    return os.path.join(where, "inhand.path") if where else None


def _private(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    os.chmod(path, 0o700)


@contextmanager
def _locked(path: str):
    _private(os.path.dirname(path))
    with atomic.locked(path):
        yield


def _launches_path(brief_dir: str, session) -> Optional[str]:
    where = session_dir(brief_dir, session)
    return os.path.join(where, "launches.json") if where else None


def other_sessions(brief_dir: str, session) -> List[str]:
    """The ids of the sessions, other than ``session``, the brief's
    directory keeps a record of."""
    base = os.path.join(brief_dir, "sessions") if brief_dir else None
    try:
        names = sorted(os.listdir(base)) if base else []
    except OSError:
        return []
    return [n for n in names if n != session and _SESSION.match(n)
            and os.path.isdir(os.path.join(base, n))]


def launches(brief_dir: str, session) -> list:
    path = _launches_path(brief_dir, session)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except (OSError, TypeError, ValueError):
        return []


def _kind(name) -> str:
    return (name or "general-purpose").strip().lower() if isinstance(name, str) \
        else "general-purpose"


def _edit(brief_dir: str, session, change) -> bool:
    path = _launches_path(brief_dir, session)
    if not path:
        return False
    with _locked(path):
        rows = launches(brief_dir, session)
        change(rows)
        rows = trim(rows)
        atomic.write_json(path, rows)
    return True


def trim(rows: list) -> list:
    """The record within its bounds: the ENDED latest rows of helpers that
    ended, then the KEPT latest rows in all."""
    ended = [i for i, r in enumerate(rows) if r.get("ended")]
    drop = set(ended[:max(len(ended) - ENDED, 0)])
    rows = [r for i, r in enumerate(rows) if i not in drop]
    return rows[-KEPT:]


def _stamp(row: dict, session, hook: Optional[str], new: bool = False) -> None:
    """Stamp a row the hook writes with the session of the hook's input and
    the SHA-256 of the hook's own file. A new row takes both; a row touched
    later keeps its stamp where the hash is the same, and reads `mixed`
    where another hook's code wrote it, or `unstamped`, on every later
    touch, where it was first written with no stamp. Additive: nothing that reads a row before reads
    these."""
    if new:
        if isinstance(session, str) and session:
            row["session"] = session
        if hook:
            row["hook"] = hook
        return
    if hook and row.get("hook") not in (hook, "unstamped"):
        row["hook"] = "mixed" if row.get("hook") else "unstamped"


def launched(brief_dir: str, session, kind, description, at: str,
             hook: Optional[str] = None) -> bool:
    """A launch of the Agent tool, recorded before it runs."""
    def change(rows):
        n = 1 + max((int(r["id"][1:]) for r in rows
                     if isinstance(r.get("id"), str) and r["id"][1:].isdigit()), default=0)
        row = {"id": "h%d" % n, "kind": _kind(kind),
               "description": " ".join(str(description or "").split())[:200], "at": at}
        _stamp(row, session, hook, new=True)
        rows.append(row)
    return _edit(brief_dir, session, change)


def started(brief_dir: str, session, kind, agent_id, at: str,
            hook: Optional[str] = None) -> bool:
    """A helper started. A start for an id already recorded, a resume or a
    teammate's next message, updates that row and takes no other; else the
    oldest launch of its kind not yet started is given the id, and a start
    with no launch recorded is added."""
    def change(rows):
        for r in rows:
            if agent_id and r.get("agent_id") == agent_id:
                if r.get("ended"):
                    r["resumed"] = at
                    r.pop("ended", None)
                return
        for r in rows:
            if r.get("kind") == _kind(kind) and not r.get("agent_id") and not r.get("ended"):
                r["agent_id"], r["started"] = agent_id, at
                _stamp(r, session, hook)
                return
        n = 1 + max((int(r["id"][1:]) for r in rows
                     if isinstance(r.get("id"), str) and r["id"][1:].isdigit()), default=0)
        row = {"id": "h%d" % n, "kind": _kind(kind), "description": "", "at": at,
               "agent_id": agent_id, "started": at}
        _stamp(row, session, hook, new=True)
        rows.append(row)
    return _edit(brief_dir, session, change)


#: the helper's id as the Agent tool's result gives it, where it is text: the
#: word after `agentId` or `agent_id`, ended where an id ends, never part of
#: a longer word, an address (`x@y`) or a dotted or slashed name
_AGENT_ID = re.compile(r"\bagent_?[Ii]d\b\W{0,3}\s*([A-Za-z0-9_-]{4,128})(?![A-Za-z0-9_@-]|[.:/][A-Za-z0-9])")
#: what an id may be: the characters of one, and a length
_PLAUSIBLE = re.compile(r"[A-Za-z0-9_-]{4,128}")
#: what reads as a date or a time and so as no id
_TIME_LIKE = re.compile(r"\d{4}-\d{2}(-\d{2})?([T_ -]|$)|\d{8}T\d")
#: words a result may give where an id would stand, and which are none
NOT_AN_ID = ("none", "null", "nil", "undefined", "unknown", "missing", "empty", "false",
             "true", "n-a", "na")


def plausible(agent_id) -> bool:
    """Whether ``agent_id`` reads as a helper's id: four to 128 of the
    characters an id uses, at least one a digit, not a date or a time, and
    not a word such as `none` that a result may give where no id stands."""
    return isinstance(agent_id, str) and bool(_PLAUSIBLE.fullmatch(agent_id)) \
        and any(c.isdigit() for c in agent_id) and agent_id.lower() not in NOT_AN_ID \
        and not _TIME_LIKE.match(agent_id)


def agent_of(response, _depth: int = 0) -> Optional[str]:
    """The helper's id the Agent tool's result names: a field ``agentId``
    (or ``agent_id``) of the result, or else the last line of its text
    giving one; a result that is a JSON string is read as what it holds.
    None where it names none, or names what is no id (``plausible``)."""
    if isinstance(response, str) and _depth < 2:
        try:
            parsed = json.loads(response)
        except ValueError:
            parsed = None
        if isinstance(parsed, (dict, list)):
            return agent_of(parsed, _depth + 1)
    if isinstance(response, dict):
        for key in ("agentId", "agent_id"):
            if isinstance(response.get(key), str) and response[key].strip():
                got = response[key].strip()
                return got if plausible(got) else None
        texts = [response.get(k) for k in ("content", "result", "text")]
    elif isinstance(response, list):
        texts = response
    else:
        texts = [response]
    flat = []
    for t in texts:
        if isinstance(t, str):
            flat.append(t)
        elif isinstance(t, list):
            flat.extend(x.get("text", "") if isinstance(x, dict) else str(x) for x in t)
        elif isinstance(t, dict) and isinstance(t.get("text"), str):
            flat.append(t["text"])
    found = None
    for match in _AGENT_ID.finditer("\n".join(x for x in flat if isinstance(x, str))):
        if plausible(match.group(1)):
            found = match.group(1)
    return found


def returned(brief_dir: str, session, kind, description, agent_id, at: str,
             hook: Optional[str] = None) -> bool:
    """The Agent tool's call came back: the newest launch of its kind and
    description not yet returned is marked so, with the helper's id the
    result names, which ties the launch to the helper it ran by the call
    itself and not by the order of starts."""
    def change(rows):
        words = " ".join(str(description or "").split())[:200]
        for r in reversed(rows):
            if r.get("kind") == _kind(kind) and r.get("description") == words \
                    and not r.get("returned"):
                r["returned"] = at
                if agent_id:
                    r["returned_agent"] = agent_id
                _stamp(r, session, hook)
                return
    return _edit(brief_dir, session, change)


def stopped(brief_dir: str, session, agent_id, at: str, hook: Optional[str] = None) -> bool:
    """A helper ended: its launch is marked ended, and no longer in hand."""
    def change(rows):
        for r in rows:
            if agent_id and r.get("agent_id") == agent_id and not r.get("ended"):
                r["ended"] = at
                _stamp(r, session, hook)
    return _edit(brief_dir, session, change)


def _entry(e: dict) -> dict:
    return {k: e[k] for k in FIELDS if e.get(k)}


#: what of the list beside its entries the session record carries
CARRIED = ("holder", "scheduler", "comments_read")


def content(doc) -> dict:
    """What a list and its session record must agree on: the entries, by
    id, words, session and the hand-over's mark; the timed jobs; who holds
    them; and when the comments were last read."""
    doc = doc if isinstance(doc, dict) else {}
    out = {kind: sorted((e.get("id"), e.get("text"), e.get("session"), is_handover(e))
                        for e in doc.get(kind) or [] if isinstance(e, dict))
           for kind in KINDS}
    out["jobs"] = doc.get("jobs") if isinstance(doc.get("jobs"), dict) else {}
    for key in CARRIED:
        out[key] = doc.get(key)
    return out


def export(data, at: str, version: Optional[int] = None) -> dict:
    body = {"at": at, "rev": int(data.get("rev") or 0),
            "in_hand": [_entry(e) for e in data["in_hand"]],
            "schedule": [_entry(e) for e in data["schedule"]],
            "jobs": dict(data.get("jobs") or {})}
    for key in ("changed",) + CARRIED:
        if data.get(key) is not None:
            body[key] = data[key]
    write = {"op": "set", "collection": COLLECTION, "doc_id": DOC, "data": body}
    if version is not None:
        write["if_version"] = version
    return write


def stored(doc) -> dict:
    """A stored `ordo/session` as `get` saves it: the document, or the
    document under `data`."""
    if isinstance(doc, dict) and isinstance(doc.get("data"), dict):
        return doc["data"]
    return doc if isinstance(doc, dict) else {}


#: the mark a restore of `$STATE` leaves beside the list: the list is the
#: copy's and not yet reconciled with the page's session record
UNRECONCILED = "UNRECONCILED"


def unreconciled(directory: str) -> Optional[dict]:
    """The restore's mark in ``directory``: {copy_at, restored_at, ids},
    the ids being the entries the list held as restored; None where none."""
    path = os.path.join(directory, UNRECONCILED)
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"copy_at": None, "restored_at": None, "ids": []}
    return got if isinstance(got, dict) else {"copy_at": None, "restored_at": None, "ids": []}


def mark_unreconciled(directory: str, copy_at: Optional[str], restored_at: str) -> None:
    """Leave the restore's mark beside a list just restored."""
    try:
        data = load(directory)
    except Refused:
        data = empty()
    ids = sorted(e.get("id") for kind in KINDS for e in data[kind] if e.get("id"))
    atomic.write_json(os.path.join(directory, UNRECONCILED),
                      {"copy_at": copy_at, "restored_at": restored_at, "ids": ids})


def reconcile(data, stored_doc: dict, mark: dict, at: str, session=None) -> List[str]:
    """Reconcile a list restored from a copy with the page's session record,
    entry by entry. Where the record was written after the copy was made,
    it is the newer of the two on what the copy held: an entry the copy
    held and the record does not was finished since, and stays finished;
    an entry the record holds is in hand, under its own id; and an entry
    written to the list after the restore is kept, under a new id where
    the record's holds its own. Where the record is not the newer, the list
    stands as it is. The record's timed jobs, their holder and the comments
    read are taken where the list records none. Returns the ids the list
    did not hold before."""
    doc = stored(stored_doc)
    theirs, copy = when(doc.get("at")), when((mark or {}).get("copy_at"))
    if theirs is None:
        raise Refused("the record holds no time it was written at")
    before = {e.get("id") for kind in KINDS for e in data[kind]}
    restored = set((mark or {}).get("ids") or [])
    if copy is not None and theirs <= copy:
        return []
    out = {kind: [] for kind in KINDS}
    used = set()
    texts = {kind: set() for kind in KINDS}
    for kind in KINDS:
        for item in doc.get(kind) or []:
            words = item.get("text") if isinstance(item, dict) else item
            if not (isinstance(words, str) and words.strip()):
                continue
            entry = {"text": _one_line(words),
                     "at": item.get("at") if isinstance(item, dict) and item.get("at") else at}
            who = item.get("session") if isinstance(item, dict) else None
            if who or session:
                entry["session"] = who or session
            if kind == "in_hand" and is_handover(item):
                entry[HANDOVER] = True
                if not (isinstance(item, dict) and item.get("at")):
                    # undated: it loses to any dated hand-over, never wins by
                    # the time of the seed
                    entry["at"] = ""
            eid = item.get("id") if isinstance(item, dict) else None
            if isinstance(eid, str) and re.match(r"^[ws]\d+$", eid) and eid[0] == KINDS[kind] \
                    and eid not in used:
                entry["id"] = eid
                used.add(eid)
                data["next"] = max(data["next"], int(eid[1:]) + 1)
            out[kind].append(entry)
            texts[kind].add(entry["text"])
    for kind in KINDS:
        for e in data[kind]:
            if e.get("id") in restored or e.get("text") in texts[kind]:
                continue
            kept = dict(e)
            if kept.get("id") in used:
                kept.pop("id")
            out[kind].append(kept)
    for kind in KINDS:
        for e in out[kind]:
            if not e.get("id"):
                while "%s%d" % (KINDS[kind], data["next"]) in used:
                    data["next"] += 1
                e["id"] = "%s%d" % (KINDS[kind], data["next"])
                data["next"] += 1
                used.add(e["id"])
        data[kind] = [{k: e[k] for k in FIELDS if k in e} for e in out[kind]]
    single_handover(data)
    if not data["jobs"] and not data.get("holder"):
        jobs = doc.get("jobs") if isinstance(doc.get("jobs"), dict) else {}
        data["jobs"] = {n: m for n, m in jobs.items() if n in JOBS and isinstance(m, dict)}
        for key in ("holder", "scheduler"):
            if doc.get(key) is not None:
                data[key] = doc[key]
    if data.get("comments_read") is None and doc.get("comments_read") is not None:
        data["comments_read"] = doc["comments_read"]
    return [e["id"] for kind in KINDS for e in data[kind] if e["id"] not in before]


def seed(data, stored_doc: dict, at: str, session=None) -> List[str]:
    """Take a stored `ordo/session` back where it is the newer: its `at`
    not before the list's `changed` (or the list never changed). The list
    then becomes the record's: its entries, each under its own id where it
    has one and with the session that added it, the record's words for the
    rest, and what the record carries of the timed jobs, their holder and
    the comments read. Refused where the list changed after the record was
    written: then the list is the newer, and it is the record that is
    written again. Returns the ids the list did not hold before."""
    doc = stored(stored_doc)
    mine, theirs = when(data.get("changed")), when(doc.get("at"))
    if theirs is None:
        raise Refused("the record holds no time it was written at")
    if mine is not None and mine > theirs:
        raise Refused("the list changed at %s, after the record was written at %s: the list "
                      "is the newer; export it again" % (data.get("changed"), doc.get("at")))
    before = {e.get("id") for kind in KINDS for e in data[kind]}
    fresh = {kind: [] for kind in KINDS}
    used = set()
    loose = []
    for kind in KINDS:
        for item in doc.get(kind) or []:
            words = item.get("text") if isinstance(item, dict) else item
            if not (isinstance(words, str) and words.strip()):
                continue
            eid = item.get("id") if isinstance(item, dict) else None
            who = item.get("session") if isinstance(item, dict) else None
            entry = {"text": _one_line(words),
                     "at": item.get("at") if isinstance(item, dict) and item.get("at") else at}
            if who or session:
                entry["session"] = who or session
            if kind == "in_hand" and is_handover(item):
                entry[HANDOVER] = True
                if not (isinstance(item, dict) and item.get("at")):
                    # undated: it loses to any dated hand-over, never wins by
                    # the time of the seed
                    entry["at"] = ""
            if isinstance(eid, str) and re.match(r"^[ws]\d+$", eid) and eid not in used \
                    and eid[0] == KINDS[kind]:
                entry["id"] = eid
                used.add(eid)
                data["next"] = max(data["next"], int(eid[1:]) + 1)
                fresh[kind].append(entry)
            else:
                loose.append((kind, entry))
    for kind, entry in loose:
        same = [e for e in data[kind] if e.get("text") == entry["text"]
                and e.get("id") not in used]
        if same:
            entry["id"] = same[0]["id"]
            entry["at"] = same[0].get("at", entry["at"])
            used.add(entry["id"])
            fresh[kind].append(entry)
            continue
        while "%s%d" % (KINDS[kind], data["next"]) in used:
            data["next"] += 1
        entry["id"] = "%s%d" % (KINDS[kind], data["next"])
        data["next"] += 1
        used.add(entry["id"])
        fresh[kind].append(entry)
    for kind in KINDS:
        data[kind] = [{k: e[k] for k in FIELDS if k in e} for e in fresh[kind]]
    single_handover(data)
    jobs = doc.get("jobs") if isinstance(doc.get("jobs"), dict) else {}
    data["jobs"] = {n: m for n, m in jobs.items() if n in JOBS and isinstance(m, dict)}
    for key in CARRIED:
        if doc.get(key) is not None:
            data[key] = doc[key]
        else:
            data.pop(key, None)
    return [e["id"] for kind in KINDS for e in data[kind] if e["id"] not in before]
