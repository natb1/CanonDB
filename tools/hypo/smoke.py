"""smoke — an on-demand check of what the hooks record of a helper's run.

`tools/lead.py record` ties a launch to the helper it ran by the helper's id
the Agent call's own return names, which the hook on PostToolUse records as
``returned_agent`` (`hooks/inhand-log.py`, ``hypo.inhand.agent_of``). That
the harness's ``tool_response`` names the helper's id at all is an
assumption no test here can show. This check reads the hooks' record of the
calling session's launches as it stands after a live chain of jobs (those
launched within a window, or those described by the job ids given) and
passes only where every launch it reads came back, and:

- its ``returned_agent`` is a plausible id (``hypo.inhand.plausible``: not
  a word such as ``none``, a date or an address) and equals the
  ``agent_id`` SubagentStart gave the same row (`found`), or the
  ``agent_id`` another row of its kind read here was given (`crossed`: a
  start is given to the oldest launch of a kind not yet started, so a
  refused launch, or two of a kind started out of order, cross the starts;
  ``lead.launch`` reads them the same way), each start matched once;
- or it ran no helper of its own: it holds a start another row's return
  named, or it was never started, never came back, and a later launch of
  its kind was started. That is what the hooks record of a refused launch:
  PreToolUse records it, no PostToolUse comes, and the next start of its
  kind is given to it as the oldest launch not yet started, so the launch
  that ran returns the id of the start its row lacks.

A row that came back naming no id, and holds no start another's return
named, fails. At least one helper's launch other than the coordinator's
must be tied, `found` or `crossed`. A window with no launch fails. A launch
not yet back fails, said as not yet back; one whose helper ended and whose
return was never recorded fails, said so. A row that cannot be read fails.
A launch of the session made before the window, of a kind read, standing
unstarted and not back, fails the check: a start may have gone to it. Only
rows stamped by the hook's code the key names, for the caller's session,
are taken; any other fails.

Where it is handed a way to find a helper's transcript (`tools/smoke.py`
hands it ``hypo.views.helper_transcript``, the road `tools/views.py
--helper` takes for a fetch), each row tied by its return, `found` or
`crossed`, passes only where the transcript of the helper its return named
is found that way; a row whose transcript is not found fails, said so. A
harness that keeps a helper's transcript where the coordinator does not look
then fails here, before the first fetch does.

Its result is kept in `$STATE/smoke.json` under a key: the harness's version
(`claude --version`) and the SHA-256 of the files whose code makes or loads
the record (``FILES``), read under the plugin root the hooks run from
(`CLAUDE_PLUGIN_ROOT` where it is set and holds them, else the root beside
the tool). A change of any of them, or of the harness, is a new key. A pass
stands for its key only where the harness's version was read, and the check
read every launch of the session in its window: one that left a launch of
the window out, by `--until` or by naming jobs, is kept as partial and does
not stand. The latest result for a key stands for it: a failure after a pass
takes the pass's place. A failure is marked seen, at the principal's word,
with who and when (``mark_seen``).

Where the record is the store (`hypo.record`) and holds this project's record
of checks (`kept`), it is the project's own document of kind ``smoke`` in the
store and no file is read or written. A record the store does not hold stays its file.

What a pass shows: that in this harness, with this code, each return the
check read named a helper whose start the hooks recorded, once each, and
whose transcript stood where the coordinator's lift looks for it. Not
that every return will; not what the helper read or handed back; and
nothing of a row outside what it read.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from typing import Callable, Dict, List, Optional, Tuple

from . import atomic, board, inhand, regular
from .combined import clean

FILE = "smoke.json"
#: the files whose code makes or loads the hooks' record, under the plugin root
FILES = ("hooks/inhand-log.py", "hooks/hookwords.py", "hooks/hooks.json",
         "tools/hypo/inhand.py", "tools/hypo/atomic.py", "tools/hypo/views.py",
         "tools/hypo/record.py", "tools/store/inhand_rows.py")      # which record the launches go to, and its rows
UNKNOWN = "unknown"
#: what a refusal calls the record in the store
STORED = "the store's record of smoke checks"


class Refused(ValueError):
    pass


def sha256_of(path: str) -> str:
    try:
        text = regular.read_text(path)
    except (OSError, ValueError):
        return "unreadable"
    if text is None:
        return "missing"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def harness_version(run=subprocess.run) -> str:
    """The harness's version, as `claude --version` prints its first line;
    ``unknown`` where it cannot be run, fails, times out or prints
    nothing."""
    try:
        done = run(["claude", "--version"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError, ValueError):
        return UNKNOWN
    words = (done.stdout or "").strip().splitlines()
    if done.returncode != 0 or not words or not words[0].strip():
        return UNKNOWN
    return " ".join(words[0].split())[:200]


def plugin_root(env, beside: str) -> Tuple[str, str]:
    """The plugin root the hooks run from, and how it was found:
    `CLAUDE_PLUGIN_ROOT` where it is set and holds the hooks' record code,
    else ``beside``, the root the tool stands in."""
    given = env.get("CLAUDE_PLUGIN_ROOT")
    if given and os.path.isfile(os.path.join(given, FILES[0])):
        return given, "CLAUDE_PLUGIN_ROOT"
    return beside, "the root beside smoke.py"


def key(version: str, root: str) -> Tuple[str, Dict[str, str]]:
    """The key a result is kept under, and what it is made of: the harness's
    version and each file's SHA-256, the files read under ``root``."""
    made = {"harness": version}
    for name in FILES:
        made[name] = sha256_of(os.path.join(root, name))
    digest = hashlib.sha256(json.dumps(made, sort_keys=True).encode("utf-8")).hexdigest()
    return digest, made


def _when(value):
    try:
        return board.parse_time(value)
    except ValueError:
        return None


def readable(row) -> Optional[str]:
    """Why a launch row cannot be read, or None."""
    if not isinstance(row, dict):
        return "it is not an object"
    for field in ("kind", "id"):
        if not (isinstance(row.get(field), str) and row.get(field)):
            return "its %s is not text" % field
    if _when(row.get("at")) is None:
        return "its launch time cannot be read"
    for field in ("agent_id", "returned_agent", "description"):
        if row.get(field) is not None and not isinstance(row.get(field), str):
            return "its %s is not text" % field
    return None


def _name(row) -> str:
    rid = row.get("id") if isinstance(row, dict) else None
    return clean(rid) if isinstance(rid, str) else "a row"


def chosen(rows: List[dict], since: Optional[str] = None, until: Optional[str] = None,
           jobs: Tuple[str, ...] = ()) -> Tuple[List[dict], List[str], int]:
    """The rows the check reads: with ``jobs``, those described by each job
    id; else those launched no earlier than ``since`` and no later than
    ``until``. Returns the rows; a line for each thing that fails before any
    row is read (a job id with no launch, a row that cannot be read among
    those it would read, or inside the window); and how many readable rows
    of the session launched in the window, from ``since`` or from the
    earliest row read to now, it left out."""
    failed: List[str] = []
    start = end = None
    if not jobs:
        start = _when(since)
        if start is None:
            raise Refused("--since %r is not an ISO 8601 UTC time ending in Z" % (since,))
        end = _when(until) if until else None
        if until and end is None:
            raise Refused("--until %r is not an ISO 8601 UTC time ending in Z" % (until,))
    out = []
    for r in rows:
        why = readable(r)
        if jobs:
            if isinstance(r, dict) and r.get("description") in jobs:
                if why:
                    failed.append("%s: unreadable: %s" % (_name(r), why))
                else:
                    out.append(r)
            continue
        at = _when(r.get("at")) if isinstance(r, dict) else None
        if at is not None and (at < start or (end is not None and at > end)):
            continue
        if why:
            failed.append("%s: unreadable: %s" % (_name(r), why))
        else:
            out.append(r)
    for jid in jobs:
        if not any(r.get("description") == jid for r in out):
            failed.append("%s: no readable launch described by this job is recorded"
                          % clean(jid))
    begin = start if not jobs else min((_when(r["at"]) for r in out), default=None)
    left_out = 0
    if begin is not None:
        for r in rows:
            if readable(r) is None and _when(r["at"]) >= begin \
                    and not any(r is o for o in out):
                left_out += 1
    return out, failed, left_out


def _coordinator(row) -> bool:
    return row["kind"].split(":")[-1] == "coordinator"


def stale(rows: List[dict], all_rows: List[dict], since: Optional[str] = None) -> List[str]:
    """A line for each launch of the session made before the window (from
    ``since``, else the earliest row read), of a kind read, not back, that
    stands unstarted and unended, or was given its start inside the window:
    a start of that kind may have gone to it, or did, so the rows read
    cannot be matched to their starts with certainty."""
    if not rows:
        return []
    begin = _when(since) if since else min(_when(r["at"]) for r in rows)
    kinds = {r["kind"] for r in rows}
    out = []
    for r in all_rows:
        if readable(r) is not None or r["kind"] not in kinds or _when(r["at"]) >= begin \
                or r.get("returned"):
            continue
        given = _when(r.get("started")) if r.get("agent_id") else None
        if not r.get("agent_id") and not r.get("ended"):
            why = "stands unstarted and not back: a start of its kind may have gone to it"
        elif given is not None and given >= begin:
            why = ("was given its start at %s, inside the window, and is not back: the start "
                   "of a launch read went to it" % r["started"])
        else:
            continue
        out.append("%s %s, launched %s before the window, %s; failed, run the check with a "
                   "window that holds it" % (clean(r["id"]), clean(r["kind"]), r["at"], why))
    return out


def stamped(rows: List[dict], hook: Optional[str], session: Optional[str]
            ) -> Tuple[List[dict], List[str]]:
    """The rows written by the hook's code the key names, for the caller's
    session, and a failing line for each other."""
    out, failed = [], []
    for r in rows:
        if hook is not None and r.get("hook") != hook:
            failed.append("%s: failed, written by other hook code than the key's (stamp %s)"
                          % (clean(r["id"]), clean(r.get("hook") or "none")[:12]))
        elif session is not None and r.get("session") != session:
            failed.append("%s: failed, recorded for session %s, not the caller's"
                          % (clean(r["id"]), clean(r.get("session") or "none")))
        else:
            out.append(r)
    return out, failed


def check(rows: List[dict], failed: List[str],
          resolve: Optional[Callable[[str], str]] = None) -> Tuple[bool, List[str], bool]:
    """Whether the rows pass, a line for each, and whether they hold two
    helpers of one kind (the coordinator's aside). A row passes where its
    return named its own start (`found`) or another row's of its kind
    (`crossed`), each start named once; or where it ran no helper of its
    own: its start was named by another row's return, or it was never
    started and a later launch of its kind was (a refused launch: the hooks
    record no return for it, and the start it would have had goes to the
    oldest launch of its kind not yet started). At least one row not the
    coordinator's must be `found` or `crossed`. With ``resolve``, a row tied
    by its return fails where ``resolve`` of the helper's id it named raises
    ValueError: its transcript is not where the lift looks."""
    lines = list(failed)
    if not rows:
        lines.append("no launch was read: nothing is shown")
        return False, lines, False
    starts: Dict[Tuple[str, str], dict] = {}
    for r in rows:
        if r.get("agent_id"):
            starts.setdefault((r["kind"], r["agent_id"]), r)
    used: Dict[Tuple[str, str], str] = {}
    road: Dict[int, str] = {}
    for n, r in enumerate(rows):
        back = r.get("returned_agent")
        if back and inhand.plausible(back) and back == r.get("agent_id"):
            used[(r["kind"], back)] = r["id"]
            road[n] = "found"
    for n, r in enumerate(rows):
        back = r.get("returned_agent")
        if n in road or not back or not inhand.plausible(back):
            continue
        other = starts.get((r["kind"], back))
        if other is not None and (r["kind"], back) not in used:
            used[(r["kind"], back)] = r["id"]
            road[n] = "crossed, the start given to %s" % clean(other["id"])
    running = False
    for n, r in enumerate(rows):
        start, back = r.get("agent_id"), r.get("returned_agent")
        head = "%s %s %s, launched %s" % (clean(r["id"]), clean(r["kind"]),
                                           clean(r.get("description") or "-"), r["at"])
        found = "start gave %s, return named %s" % (clean(start or "none"),
                                                    clean(back or "none"))
        named = start and used.get((r["kind"], start)) not in (None, r["id"])
        later = any(o.get("agent_id") and o["kind"] == r["kind"]
                    and _when(o["at"]) > _when(r["at"]) for o in rows)
        if n in road:
            lost = None
            if resolve is not None:
                try:
                    resolve(back)
                except ValueError as exc:
                    lost = clean(str(exc))
            if lost is None:
                lines.append("%s: %s: %s" % (head, found, road[n]))
            else:
                lines.append("%s: %s: %s, failed, its transcript is not found where the lift "
                             "looks: %s" % (head, found, road.pop(n), lost))
        elif named and not back:
            road[n] = "none"
            lines.append("%s: %s: no helper of its own ran (its start was named by %s's "
                         "return)" % (head, found, clean(used[(r["kind"], start)])))
        elif not r.get("returned") and not start and not back and later:
            road[n] = "none"
            lines.append("%s: %s: no helper of its own ran (never started, and a later launch "
                         "of its kind was: a refused launch)" % (head, found))
        elif not r.get("returned") and not back and r.get("ended"):
            lines.append("%s: %s: failed, its helper ran and ended and no return of it was "
                         "recorded" % (head, found))
        elif not r.get("returned") and not back:
            running = True
            lines.append("%s: %s: failed, not yet back" % (head, found))
        elif not back:
            lines.append("%s: %s: failed, the return named no id" % (head, found))
        elif not inhand.plausible(back):
            lines.append("%s: %s: failed, %r is no id" % (head, found, clean(back)))
        elif (r["kind"], back) not in starts:
            lines.append("%s: %s: failed, the two differ and no start of its kind read here "
                         "was given that id" % (head, found))
        else:
            lines.append("%s: %s: failed, the two differ and the start it names was named "
                         "by another return" % (head, found))
    ok = not failed and len(road) == len(rows)
    if running:
        lines.append("a launch is not yet back: run the check again once it is")
    helpers = [r for r in rows if not _coordinator(r)]
    tied = [n for n, r in enumerate(rows) if not _coordinator(r)
            and road.get(n, "none") != "none"]
    if not tied:
        ok = False
        lines.append("no helper but the coordinator was tied to its start by its return: at "
                     "least one is needed")
    kinds: Dict[str, int] = {}
    for n in tied:
        kinds[rows[n]["kind"]] = kinds.get(rows[n]["kind"], 0) + 1
    return ok, lines, any(v >= 2 for v in kinds.values())


def kept(state_dir: str) -> bool:
    """Whether the store keeps the record of the project ``state_dir`` is the
    `$STATE` of; False where its file is the record: the record is the files,
    or the store does not hold this project's. RecordFault where that cannot
    be told."""
    return _kept_as(state_dir) is not None


def _kept_as(state_dir: str) -> Optional[str]:
    """The project under which the store keeps the record of ``state_dir``, or
    None where its file is the record (`kept`)."""
    from . import record
    if record.which() == record.FILES:
        return None
    project = record.project_of(state_dir)
    return project if record.which(cls="smoke", project=project) == record.STORE else None


def _stored(project: str) -> dict:
    """The project's record in the store, empty where none stands; Refused
    where the store cannot be read."""
    from store import doc_rows, roles
    try:
        got = doc_rows.read("smoke", project)
    except roles.StoreFail as exc:
        raise Refused(str(exc))
    return _checked(got[0] if got else {"records": {}}, STORED)


def load(state_dir: str) -> dict:
    """The record of ``state_dir``'s project, from its file or from the store
    (`kept`), empty where none stands."""
    project = _kept_as(state_dir)
    return load_file(state_dir) if project is None else _stored(project)


def load_file(state_dir: str) -> dict:
    """The record the file in ``state_dir`` holds, wherever the record is."""
    path = os.path.join(state_dir, FILE)
    try:
        text = regular.read_text(path)
        got = {"records": {}} if text is None else json.loads(text)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    return _checked(got, path)


def _checked(got, path: str) -> dict:
    if not isinstance(got, dict) or not isinstance(got.get("records"), dict):
        raise Refused("%s is not a record of smoke checks" % path)
    return got


def _edit(state_dir: str, change: Callable[[dict], None]) -> None:
    """``change`` made on the record where it is kept, and written whole: the
    file under its lock, the store's over the seq it was read at, read again
    where another write came between, and `store.roles.Stale` where that
    goes on (`store.doc_rows.change`). Whether the store keeps it is asked with the lock
    held, so that no file is written that a flip has just set aside."""
    project = _kept_as(state_dir)
    if project is None:
        path = os.path.join(state_dir, FILE)
        with atomic.locked(path):
            project = _kept_as(state_dir)
            if project is None:
                got = load_file(state_dir)
                change(got)
                atomic.write_json(path, got)
                return
    from store import doc_rows, roles

    def make(body):
        got = _checked(body or {"records": {}}, STORED)
        change(got)
        return got

    try:
        doc_rows.change("smoke", project, make, "smoke")
    except roles.Stale:
        raise
    except roles.StoreFail as exc:
        raise Refused(str(exc))


def keep(state_dir: str, digest: str, record: dict) -> str:
    """Keep the result for ``digest`` (`_edit`)."""
    _edit(state_dir, lambda got: got["records"].update({digest: record}))
    return os.path.join(state_dir, FILE)


def unseen_from(record: Optional[dict]) -> Optional[str]:
    """The window's beginning of the earliest failure for a key not yet
    marked seen, which the record carries; None where none stands."""
    if not isinstance(record, dict) or record.get("seen"):
        return None
    if record.get("unseen_from"):
        return record["unseen_from"]
    if record.get("result") == "failed":
        return record.get("from") or record.get("at")
    return None


def mark_seen(state_dir: str, digest: str, by: str, at: str) -> dict:
    """Mark the failure standing unseen for ``digest`` as seen by the
    principal, through the sitting ``by``, at ``at``."""
    if not board.is_address(by):
        raise Refused("--by %r is not a sitting's id" % (by,))
    marked = {}

    def change(got):
        record = got["records"].get(digest)
        if unseen_from(record) is None:
            raise Refused("no failed check stands unseen for the current key: nothing to mark "
                          "seen")
        record["seen"] = {"by": by, "at": at}
        record.pop("unseen_from", None)
        marked["record"] = record

    _edit(state_dir, change)
    return marked["record"]


def standing(state_dir: str, digest: str) -> Optional[dict]:
    """The result kept for ``digest``, or None."""
    got = load(state_dir)["records"].get(digest)
    return got if isinstance(got, dict) else None
