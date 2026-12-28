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
The hand-over may carry its next step (`next`), an object of fields whose
dry run passed when it was written (`next_step`): printed in words rebuilt
from the fields, never a stored command line, and never run by any reader
of the list; one that comes back from the store and does not validate is
kept only as `dropped`. Done is taken off, by any session. The list is the project's and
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
Where the record is the store (`hypo.record`), the list of each project the
store holds (`kept`) and every session's launches are rows of the store
(`store.inhand_rows`), and neither file is read or written; the list is still
known by its directory, whose project's rows alone are read and written, and
the launches by the session. The list of a project the store does not hold
stays its own file. The locks beside the files are taken all the same, so
that one change is made at a time.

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
import shlex
import uuid
from contextlib import contextmanager
from typing import Dict, List, Optional, Tuple

from . import atomic, regular, rule

NAME = "inhand.json"
KINDS = {"in_hand": "w", "schedule": "s"}
COLLECTION, DOC = "ordo", "session"
#: what a hook prints of the list at most
SHOWN = 8000
#: how many times a change is made on the store before another's writes win
STORE_TRIES = 3
#: the seconds a hook's record of a launch waits for its session's lock
LOCK_WAIT = 10.0
#: said where no list's file stands and one the switch set aside does
ASIDE = ("no list stands in its place, and a list set aside stands beside it: do not begin a new "
         "one; see the runbook")


class Refused(ValueError):
    pass


def empty() -> Dict[str, object]:
    return {"in_hand": [], "schedule": [], "next": 1, "rev": 0, "jobs": {}}


def path_of(directory: str) -> str:
    return os.path.join(directory, NAME)


def kept(directory: str) -> bool:
    """Whether the store keeps the list of the project ``directory`` is the
    `$STATE` of; False where its file is the list: the record is the files,
    or the store does not hold this project's. RecordFault where that cannot
    be told."""
    return _kept_as(directory) is not None


def _kept_as(directory: str) -> Optional[str]:
    """The project under which the store keeps the list of ``directory``, or
    None where its file is the list (`kept`)."""
    from . import record
    if record.which() == record.FILES:
        return None
    project = record.project_of(directory)
    return project if record.which(cls="inhand", project=project) == record.STORE else None


def _stored(read):
    """``read`` of the store's connection, in one transaction; Refused where
    the store cannot be read."""
    import sqlite3

    from store import core, roles
    try:
        conn = core.open_store(mode="ro")
        try:
            conn.execute("BEGIN")
            return read(conn)
        finally:
            conn.close()
    except (roles.StoreFail, sqlite3.Error) as exc:
        raise Refused("the store cannot be read: %s" % exc)


def raw(directory: str) -> Optional[dict]:
    """What the list's file holds, or would hold where the store keeps the
    list, not looked at; None where no list stands. OSError or ValueError
    where it cannot be read, or stands set aside (`ASIDE`)."""
    project = _kept_as(directory)
    if project is not None:
        from store import inhand_rows
        return _stored(lambda conn: inhand_rows.export(conn, project)) or None
    text = regular.read_text(path_of(directory))
    if text is None and atomic.set_aside(path_of(directory)):
        raise Refused(ASIDE)
    return None if text is None else json.loads(text)


def load(directory: str) -> Dict[str, object]:
    """The list of ``directory``, from its file or from the store (`kept`),
    empty where none stands; Refused where it was set aside (`ASIDE`), so
    that no write begins a new one beside it."""
    project = _kept_as(directory)
    if project is not None:
        from store import inhand_rows
        return _stored(lambda conn: inhand_rows.load(conn, project))
    return _load_file(directory)


def _load_file(directory: str) -> Dict[str, object]:
    path = path_of(directory)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        if atomic.set_aside(path):
            raise Refused(ASIDE)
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
    for kind in KINDS:
        for e in data[kind]:
            if not isinstance(e, dict) or NEXT not in e:
                continue
            if is_handover(e):
                e[NEXT] = _next_of(e)
            else:
                e.pop(NEXT)
    return data


def changed(data, at: str) -> int:
    """Raise the count of changes, and stamp the time of this one."""
    data["rev"] = int(data.get("rev") or 0) + 1
    data["changed"] = at
    return data["rev"]


def save(directory: str, data: Dict[str, object], again: Optional[str] = None) -> str:
    """Write the list whole, 0600, by a temporary file of its own; the
    caller holds `locked(directory)` around its load, change and save. In the
    store it is written over the list at the count before this change
    (`changed`), refused to a call with no record, and is `store.roles.Stale`
    where another write came since: the exception's ``attempt``, given back as
    ``again`` with the list read anew, is that attempt's line, which the new
    one takes over."""
    project = _kept_as(directory)
    if project is not None:
        _save_rows(project, data, again)
        return path_of(directory)
    _private(directory)
    path = path_of(directory)
    atomic.write_json(path, data)
    return path


def _attempt(again: Optional[str]) -> dict:
    """What names an attempt's line to the store: a new one, or ``again``."""
    return {"retry": again} if again else {"client_id": "a" + uuid.uuid4().hex[:12]}


def _save_rows(project: str, data: Dict[str, object], again: Optional[str]) -> None:
    from store import inhand_rows, roles
    actor = roles.resolve_actor()
    if actor.kind is None:
        raise Refused("the list is in the store, which takes no write from a call with no "
                      "kind: run it as `principal inhand …`")
    line = _attempt(again)
    try:
        inhand_rows.save(actor, project, {"rev": int(data.get("rev") or 0) - 1}, data, **line)
    except roles.Stale as exc:
        exc.attempt = again or line["client_id"]
        raise
    except roles.StoreFail as exc:
        raise Refused(str(exc))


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
#: the hand-over's next step, as handed over: an object of fields, never a
#: command line, rebuilt into words by ``next_words`` and never run by any
#: reader of the list
NEXT = "next"
#: what of an entry is kept, the hand-over's mark and next step among it
FIELDS = ("id", "text", "at", "session", HANDOVER, NEXT)
#: the steps a hand-over may name, each with the fields it holds besides
#: ``tool`` and ``checked_at``
NEXT_TOOLS = {"lead.job": ("question", "id", "notebook")}
#: what stands for a next step that came back and did not validate
DROPPED = "dropped"
#: the longest field of a next step
NEXT_FIELD = 1024


def is_handover(entry) -> bool:
    return isinstance(entry, dict) and entry.get(HANDOVER) is True


def next_step(value):
    """``value`` as a hand-over's next step: an object ``{tool, checked_at,
    <the tool's fields>}``, its tool one of NEXT_TOOLS and every field a
    string of one line, returned as a fresh copy; DROPPED where it is
    DROPPED; None where it is neither, so that what comes back from a store
    becomes nothing else."""
    if value == DROPPED:
        return DROPPED
    if not isinstance(value, dict):
        return None
    tool = value.get("tool")
    if not isinstance(tool, str) or tool not in NEXT_TOOLS:
        return None
    keys = ("tool", "checked_at") + NEXT_TOOLS[tool]
    if set(value) != set(keys):
        return None
    for k in keys:
        v = value[k]
        if not (isinstance(v, str) and v.strip() and len(v) <= NEXT_FIELD
                and v.isprintable()):
            return None
    if when(value["checked_at"]) is None:
        return None
    return {k: value[k] for k in keys}


def _next_of(item) -> Optional[object]:
    """The next step a stored or loaded hand-over carries, validated: None
    where it carries none, DROPPED where what it carries does not validate."""
    if not isinstance(item, dict) or NEXT not in item:
        return None
    return next_step(item[NEXT]) or DROPPED


def next_words(step) -> str:
    """A hand-over's next step in words, rebuilt from its fields: what was
    handed over, never run by the list or by a resume."""
    step = next_step(step)
    if step is None or step == DROPPED:
        return ("next step dropped: what came back did not validate as a step the plugin's "
                "tools build; read the hand-over's words")
    if step["tool"] == "lead.job":
        cmd = "lead.py job --question %s --id %s --notebook %s" % tuple(
            shlex.quote(step[k]) for k in ("question", "id", "notebook"))
    return "next step, as handed over, not run: %s (its dry run passed at %s)" % (
        cmd, step["checked_at"])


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


def handover(data, words: str, at: str, session=None, step=None) -> tuple:
    """Write the project's hand-over: a new entry in hand, marked so and put
    first, its time in UTC, replacing every hand-over standing; with
    ``step``, a next step (``next_step``) whose dry run the caller ran and
    saw pass, stored with it. Returns its id and the ids it replaced."""
    text = _one_line(words)
    at = utc(at)
    if step is not None:
        step = next_step(step)
        if not isinstance(step, dict):
            raise Refused("the next step is not one the plugin's tools build")
    gone = [e.get("id") for e in data["in_hand"] if is_handover(e)]
    data["in_hand"] = [e for e in data["in_hand"] if not is_handover(e)]
    eid = add(data, text, at, False, session)
    entry = data["in_hand"].pop()
    entry[HANDOVER] = True
    if step is not None:
        entry[NEXT] = step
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
            e.pop(NEXT, None)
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


def job(data, name: str, made_at: Optional[str], session=None,
        next_run: Optional[str] = None, bell: Optional[str] = None) -> None:
    """Record a timed job's making, by this session, which then holds the
    sitting's timed jobs; or with ``made_at`` None its end. With
    ``next_run``, the job's next run as the scheduler reported it, and
    ``bell``, the `HH:MM` of the bell it serves, refused where the run falls
    on the wrong side of that bell (``check_next_run``); both are recorded."""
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
    made = {"made_at": made_at, "session": session}
    if next_run is not None or bell is not None:
        made["bell"], made["next_run"] = bell, check_next_run(name, next_run, bell)
    data["jobs"][name] = made
    data["holder"], data["scheduler"] = session, True


#: how long after each bell its check runs, in minutes
CHECK_AFTER = 7
#: the most the harness's scheduler delays a recurring job, in minutes,
#: assumed (half its period, at most thirty)
MAX_DELAY = 30
_NAIVE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]+)?)?")


def _run_time(value) -> Optional[datetime.datetime]:
    """A next run as a scheduler reports it, as a naive local time: an ISO
    time with its offset taken to this machine's local time, or one without
    an offset read as local already."""
    got = when(value)
    if got is not None:
        return rule.local(got)
    if isinstance(value, str) and _NAIVE.fullmatch(value.strip()):
        return datetime.datetime.fromisoformat(value.strip())
    return None


def check_next_run(name: str, next_run, bell) -> str:
    """The next run of a timed job against the bell it serves, the
    occurrence of ``bell`` (`HH:MM`, local) nearest the run: an evening seal
    must run before it, a bell check at or after it. Returns the run as
    given; Refused where it falls on the wrong side, or where either is not
    read."""
    if name not in JOBS:
        raise Refused("no timed job is named %r" % name)
    run = _run_time(next_run)
    if run is None:
        raise Refused("the next run %r is not a time (ISO 8601, as the scheduler reports it)"
                      % (next_run,))
    m = rule.to_min(bell)
    if m is None:
        raise Refused("the bell %r is not HH:MM (--bell)" % (bell,))
    base = datetime.datetime.combine(run.date(), datetime.time())
    rang = min((base + datetime.timedelta(days=k, minutes=m) for k in (-1, 0, 1)),
               key=lambda t: abs(t - run))
    if name == "evening-seal" and run >= rang:
        raise Refused("the evening seal's next run, %s, is not before the %s bell it seals "
                      "for (%s): end it and make it again earlier, or as a one-shot job"
                      % (run.isoformat(sep=" "), bell, rang.isoformat(sep=" ")))
    if name == "bell-check" and run < rang:
        raise Refused("the bell check's next run, %s, is before the %s bell it checks (%s): "
                      "end it and make it again" % (run.isoformat(sep=" "), bell,
                                                    rang.isoformat(sep=" ")))
    return next_run


def _cron_days(wds) -> str:
    """Weekdays (Sunday 0) as a cron day-of-week field: `*` for all seven,
    runs of three or more as ranges."""
    wds = sorted(set(wds))
    if len(wds) == 7:
        return "*"
    parts, i = [], 0
    while i < len(wds):
        j = i
        while j + 1 < len(wds) and wds[j + 1] == wds[j] + 1:
            j += 1
        parts.append("%d-%d" % (wds[i], wds[j]) if j - i >= 2 else
                     ",".join(str(w) for w in wds[i:j + 1]))
        i = j + 1
    return ",".join(parts)


def plan(rule_doc, max_delay: int = MAX_DELAY) -> List[Dict[str, object]]:
    """The scheduler lines of the two timed jobs from the Rule: the bell
    check CHECK_AFTER minutes after each bell, the evening seal
    ``max_delay`` + CHECK_AFTER minutes before each Rule day's last bell,
    each on the calendar weekday it falls on (a time past midnight on the
    next, one before midnight of a bell after it on the one before). Lines
    of a job that share a minute and weekdays share one cron line. Each
    {job, cron, bells}: ``bells`` the `HH:MM` of the bells it serves."""
    if not isinstance(max_delay, int) or isinstance(max_delay, bool) or max_delay < 0:
        raise Refused("the maximum delay is a whole number of minutes, not below 0")
    # (minute of the calendar day, calendar weekday) -> the bells checked then
    served: Dict[Tuple[int, int], set] = {}
    # (minute of the calendar day, the bell sealed for) -> calendar weekdays
    seals: Dict[Tuple[int, str], set] = {}
    sunday = datetime.date(2000, 1, 2)
    for wd in range(7):
        day = rule.day_of(rule_doc, sunday + datetime.timedelta(days=wd))
        rung = rule.bells(rule_doc, day)
        for b in rung:
            at = b.m + CHECK_AFTER
            served.setdefault((at % rule.DAY, (wd + at // rule.DAY) % 7), set()).add(b.at)
        if rung:
            last = rung[-1]
            at = last.m - max_delay - CHECK_AFTER
            seals.setdefault((at % rule.DAY, last.at), set()).add((wd + at // rule.DAY) % 7)
    # bell checks: minute of the day -> weekdays, then lines of one minute
    # field and one weekday set
    by_minute: Dict[int, set] = {}
    for (minute, wd) in served:
        by_minute.setdefault(minute, set()).add(wd)
    groups: Dict[Tuple[int, Tuple[int, ...]], List[int]] = {}
    for minute, wds in by_minute.items():
        groups.setdefault((minute % 60, tuple(sorted(wds))), []).append(minute // 60)
    out = []
    for (mi, wds), hours in sorted(groups.items(), key=lambda g: (min(g[1]), g[0])):
        bells_ = sorted({t for (minute, wd), ts in served.items()
                         if minute % 60 == mi and minute // 60 in hours and wd in wds
                         for t in ts})
        out.append({"job": "bell-check", "cron": "%d %s * * %s" % (
            mi, ",".join(str(h) for h in sorted(hours)), _cron_days(wds)), "bells": bells_})
    for (minute, bell_at), wds in sorted(seals.items(), key=lambda s: (min(s[1]), s[0])):
        out.append({"job": "evening-seal", "cron": "%d %d * * %s" % (
            minute % 60, minute // 60, _cron_days(wds)), "bells": [bell_at]})
    return out


def plan_lines(rule_doc, max_delay: int = MAX_DELAY) -> List[str]:
    """``plan`` as `timed --plan` prints it: a line of what is assumed, then
    one line a scheduler job, `<job>\\t<cron>\\t<words>`; the seal's words
    are its prompt's bell and condition."""
    out = ["# assumed: the scheduler delays a recurring job by at most %d minutes; cron in "
           "this machine's local time, taken to be the Rule's; one record a job name for all "
           "its lines, and a name is absent where any of its lines is" % max_delay]
    for line in plan(rule_doc, max_delay):
        if line["job"] == "bell-check":
            words = "after the bell(s) %s" % ", ".join(line["bells"])
        else:
            words = ("before the %s bell: seal only where the clock reads before %s"
                     % (line["bells"][0], line["bells"][0]))
        out.append("%s\t%s\t%s" % (line["job"], line["cron"], words))
    return out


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
        if NEXT in entry:
            out.append("  %s" % next_words(entry[NEXT]))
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
    with atomic.locked(path, timeout=LOCK_WAIT):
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


def _launches_kept(cwd=None) -> bool:
    """Whether the store keeps the launches: every session's, whatever its
    project."""
    from . import record
    return record.which(cls="launches", cwd=cwd) == record.STORE


def launches(brief_dir: str, session) -> list:
    """The launches the hooks recorded of ``session``, from its file or from
    the store; none where the file is absent or cannot be read, Refused where
    the store cannot be."""
    path = _launches_path(brief_dir, session)
    if path and _launches_kept():
        from store import inhand_rows
        got = _stored(lambda conn: inhand_rows.session_get(conn, session))
        return got[0]["launches"] if got else []
    return _launches_file(path)


def _launches_file(path: Optional[str]) -> list:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except (OSError, TypeError, ValueError):
        return []


def _kind(name) -> str:
    return (name or "general-purpose").strip().lower() if isinstance(name, str) \
        else "general-purpose"


def _edit(brief_dir: str, session, change, actor=None, cwd=None) -> bool:
    """``change`` made on the session's launches; False where the session's id
    is no plain one. ``actor`` writes where the store keeps them (the call's
    own by default), ``cwd`` is where the call stands. Raises where the change
    did not land: the hook says so and keeps it."""
    path = _launches_path(brief_dir, session)
    if not path:
        return False
    with _locked(path):
        if _launches_kept(cwd):
            _edit_rows(session, change, actor)
            return True
        rows = _launches_file(path)
        change(rows)
        rows = trim(rows)
        atomic.write_json(path, rows)
    return True


def _edit_rows(session, change, actor) -> None:
    """The same change on the session's row, on the row read anew where
    another write came between, STORE_TRIES times in all; then Stale."""
    from store import inhand_rows, roles
    actor = roles.resolve_actor() if actor is None else actor
    again = None
    for n in range(STORE_TRIES):
        body, seq = _stored(lambda conn: inhand_rows.session_get(conn, session)) or ({}, 0)
        rows = json.loads(json.dumps(body.get("launches") or []))
        change(rows)
        rows = trim(rows)
        if rows == (body.get("launches") or []):
            return
        line = _attempt(again)
        try:
            inhand_rows.session_put(actor, session, dict(body, launches=rows), seq, **line)
            return
        except roles.Stale:
            if n == STORE_TRIES - 1:
                raise
            again = again or line["client_id"]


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
             hook: Optional[str] = None, actor=None, cwd=None) -> bool:
    """A launch of the Agent tool, recorded before it runs."""
    def change(rows):
        n = 1 + max((int(r["id"][1:]) for r in rows
                     if isinstance(r.get("id"), str) and r["id"][1:].isdigit()), default=0)
        row = {"id": "h%d" % n, "kind": _kind(kind),
               "description": " ".join(str(description or "").split())[:200], "at": at}
        _stamp(row, session, hook, new=True)
        rows.append(row)
    return _edit(brief_dir, session, change, actor, cwd)


def started(brief_dir: str, session, kind, agent_id, at: str,
            hook: Optional[str] = None, actor=None, cwd=None) -> bool:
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
    return _edit(brief_dir, session, change, actor, cwd)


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
             hook: Optional[str] = None, actor=None, cwd=None) -> bool:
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
    return _edit(brief_dir, session, change, actor, cwd)


def stopped(brief_dir: str, session, agent_id, at: str, hook: Optional[str] = None,
            actor=None, cwd=None) -> bool:
    """A helper ended: its launch is marked ended, and no longer in hand."""
    def change(rows):
        for r in rows:
            if agent_id and r.get("agent_id") == agent_id and not r.get("ended"):
                r["ended"] = at
                _stamp(r, session, hook)
    return _edit(brief_dir, session, change, actor, cwd)


def _entry(e: dict) -> dict:
    return {k: e[k] for k in FIELDS if e.get(k)}


#: what of the list beside its entries the session record carries
CARRIED = ("holder", "scheduler", "comments_read")


def content(doc) -> dict:
    """What a list and its session record must agree on: the entries, by
    id, words, session, the hand-over's mark and its next step; the timed jobs; who holds
    them; and when the comments were last read."""
    doc = doc if isinstance(doc, dict) else {}
    out = {kind: sorted((e.get("id"), e.get("text"), e.get("session"), is_handover(e),
                         json.dumps(e.get(NEXT), sort_keys=True) if NEXT in e else "")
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
    """Leave the restore's mark beside a list just restored: a file's
    restore, so the file alone is read, wherever the record is."""
    try:
        data = _load_file(directory)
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
                if _next_of(item) is not None:
                    entry[NEXT] = _next_of(item)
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
                if _next_of(item) is not None:
                    entry[NEXT] = _next_of(item)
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
