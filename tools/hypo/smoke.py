"""smoke — an on-demand check of what the hooks record of a helper's run.

`tools/lead.py record` ties a launch to the helper it ran by the helper's id
the Agent call's own return names, which the hook on PostToolUse records as
``returned_agent`` (`hooks/inhand-log.py`, ``hypo.inhand.agent_of``). That
the harness's ``tool_response`` names the helper's id at all is an
assumption no test here can show. This check reads the hooks' record of one
session's launches as it stands after a live chain of jobs and passes only
where, for every launch it reads (those launched within a window, or those
described by the job ids given), ``returned_agent`` is present, is a
plausible id (``hypo.inhand.plausible``: not a word such as ``none``), and
equals the ``agent_id`` SubagentStart gave the same row; whatever the jobs'
outcome. A window with no launch in it fails: nothing was shown.

Its result is kept in `$STATE/smoke.json` under a key: the harness's version
(`claude --version`, or ``unknown``) and the SHA-256 of the two files whose
code makes the record, `hooks/inhand-log.py` and `tools/hypo/inhand.py`. A
change of either, or of the harness, is a new key, for which no passing
record stands until the check is run again. The latest result for a key
stands for it: a failure after a pass takes the pass's place.

What a pass shows: that in this harness, with this code, each return the
check read named the very helper its row's start named. Not that every
return will; not what the helper read or handed back; and nothing of a row
outside what it read.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from typing import Dict, List, Optional, Tuple

from . import atomic, board, inhand

FILE = "smoke.json"
#: the files whose code makes the hooks' record, by the names the key gives
FILES = ("hooks/inhand-log.py", "tools/hypo/inhand.py")
UNKNOWN = "unknown"


class Refused(ValueError):
    pass


def sha256_of(path: str) -> str:
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return "missing"


def harness_version(run=subprocess.run) -> str:
    """The harness's version, as `claude --version` prints its first line;
    ``unknown`` where it cannot be run or prints nothing."""
    try:
        done = run(["claude", "--version"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError, ValueError):
        return UNKNOWN
    words = (done.stdout or "").strip().splitlines()
    if done.returncode != 0 or not words or not words[0].strip():
        return UNKNOWN
    return " ".join(words[0].split())[:200]


def key(version: str, root: str) -> Tuple[str, Dict[str, str]]:
    """The key a result is kept under, and what it is made of: the harness's
    version and each file's SHA-256, the files read under ``root``, the
    plugin's root."""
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


def chosen(rows: List[dict], since: Optional[str] = None, until: Optional[str] = None,
           jobs: Tuple[str, ...] = ()) -> Tuple[List[dict], List[str]]:
    """The rows the check reads: with ``jobs``, those described by each job
    id; else those launched no earlier than ``since`` and no later than
    ``until``. Returns the rows and a line for each thing that fails before
    any row is read (a job id with no launch, a row whose time cannot be
    read inside a window)."""
    rows = [r for r in rows if isinstance(r, dict)]
    failed: List[str] = []
    if jobs:
        out = []
        for jid in jobs:
            mine = [r for r in rows if r.get("description") == jid]
            if not mine:
                failed.append("%s: no launch described by this job is recorded" % jid)
            out.extend(r for r in mine if r not in out)
        return out, failed
    start, end = _when(since), _when(until) if until else None
    if start is None:
        raise Refused("--since %r is not an ISO 8601 UTC time ending in Z" % (since,))
    if until and end is None:
        raise Refused("--until %r is not an ISO 8601 UTC time ending in Z" % (until,))
    out = []
    for r in rows:
        at = _when(r.get("at"))
        if at is None:
            failed.append("%s: its launch time %r cannot be read" % (r.get("id"), r.get("at")))
            continue
        if at >= start and (end is None or at <= end):
            out.append(r)
    return out, failed


def verdict(row: dict) -> Tuple[bool, str]:
    """Whether one row passes, and a line saying what was found."""
    head = "%s %s %s, launched %s" % (row.get("id"), row.get("kind"),
                                       row.get("description") or "-", row.get("at"))
    start, back = row.get("agent_id"), row.get("returned_agent")
    found = "start gave %s, return named %s" % (start or "none", back or "none")
    if not row.get("returned") and not back:
        return False, "%s: %s: failed, the Agent call has not come back" % (head, found)
    if not back:
        return False, "%s: %s: failed, the return named no id" % (head, found)
    if not inhand.plausible(back):
        return False, "%s: %s: failed, %r is no id" % (head, found, back)
    if not start:
        return False, "%s: %s: failed, no start was recorded on this row" % (head, found)
    if back != start:
        return False, "%s: %s: failed, the two differ" % (head, found)
    return True, "%s: %s: found" % (head, found)


def check(rows: List[dict], failed: List[str]) -> Tuple[bool, List[str], bool]:
    """Whether the rows pass, a line for each, and whether they hold two
    helpers of one kind."""
    lines = list(failed)
    ok = not failed and bool(rows)
    if not rows:
        lines.append("no launch was read: nothing is shown")
    kinds: Dict[str, int] = {}
    for r in rows:
        good, said = verdict(r)
        ok = ok and good
        lines.append(said)
        kinds[r.get("kind")] = kinds.get(r.get("kind"), 0) + 1
    return ok, lines, any(n >= 2 for n in kinds.values())


def load(state_dir: str) -> dict:
    path = os.path.join(state_dir, FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        return {"records": {}}
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    if not isinstance(got, dict) or not isinstance(got.get("records"), dict):
        raise Refused("%s is not a record of smoke checks" % path)
    return got


def keep(state_dir: str, digest: str, made: Dict[str, str], ok: bool, pair: bool,
         count: int, session: str, at: str) -> str:
    """Keep the result for ``digest``, under the file's lock, whole."""
    path = os.path.join(state_dir, FILE)
    with atomic.locked(path):
        got = load(state_dir)
        got["records"][digest] = {"result": "ok" if ok else "failed", "at": at,
                                  "session": session, "launches": count,
                                  "two_of_one_kind": pair, "key": made}
        atomic.write_json(path, got)
    return path


def standing(state_dir: str, digest: str) -> Optional[dict]:
    """The result kept for ``digest``, or None."""
    got = load(state_dir)["records"].get(digest)
    return got if isinstance(got, dict) else None
