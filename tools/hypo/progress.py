"""progress: which steps of a sitting's opening are done, kept as data.

A session that resumes a sitting resumes from durable state alone, and the
opening's procedure (`skills/sit/parts/board.md`, procedure 1, and
`skills/sit/parts/opening.md`) is long: what of it a session before this one
finished was said before only in free text. This module keeps it as a small
record in the open sitting's scratch, `$SCRATCH/speaker/progress.json`,
written and read only through `tools/progress.py` and the tools that mark a
step they finish themselves:

    {"sitting": "<the sitting's id>", "rev": <changes>, "changed": "<time>",
     "steps": {"<step>": {"state": "done" | "blocked", "at": "<time>",
                          "session": "<the session's id>",
                          "reason": "<why blocked>", "detail": ["<word>", …]}}}

The steps are fixed, in the order the opening runs them (``STEPS``); a
name outside them is refused. Each is of one of two kinds. A step of the
sitting (``SITTING``) is done once for the sitting: the notebook fetched
and read, the graph and its counts, the open lines ordered, the brief
installed, the opening's report. A step of the session (``SESSION``) is
done again by every session that resumes the sitting, as the skill says of
the card, the open lines, the session record, the smoke check, the timed
jobs and the page's comments ("at the opening and at every resume"): it
counts as done only where the session that asks marked it, and one an
earlier session marked is shown as done then and not yet now.

A step is marked `done`, or `blocked` with a short reason, and either with
a detail of words (the names of tabs not fetched, say). A later mark of a
step replaces the earlier. The status lists every step in order with its
state, and names the first step not done, a blocked one among them, as the
next. A record of another sitting than the one open is set aside: the
status says so, and the next mark begins the record anew.

The record is changed under an exclusive lock and written whole
(`hypo.atomic`), so that two writers lose nothing of each other's.
"""

from __future__ import annotations

import datetime
import json
import os
from typing import Dict, List, Optional, Tuple

from . import atomic, brief, regular, state

SITTING, SESSION = "sitting", "session"

#: the opening's steps, in the order it runs them: (name, kind, what it is)
STEPS: Tuple[Tuple[str, str, str], ...] = (
    ("agents", SESSION, "the project's .claude/agents compared with the installed copy"),
    ("card", SESSION, "ordo/current read, and a reload it asks for checked"),
    ("open-lines", SESSION, "the open documents of lines read"),
    ("board", SESSION, "the board read: status and verify, a restore reconciled, an earlier "
                       "sitting's jobs closed, claimed jobs named"),
    ("line-doc", SITTING, "the line doc made and its id put on the board by the probe job"),
    ("session", SESSION, "ordo/session read and the work in hand set against it, each entry "
                         "an earlier session left taken up or off"),
    ("smoke", SESSION, "tools/smoke.py status read"),
    ("timed", SESSION, "the timed jobs held, made and recorded, or no scheduler recorded"),
    ("comments", SESSION, "the page's comments read"),
    ("tab-list", SITTING, "the notebook's tab list read, the fetch's list saved"),
    ("tabs", SITTING, "every tab of the project, its ancestors and the parties it cites "
                      "fetched; the detail names any not fetched"),
    ("paged", SITTING, "tools/page.py run over the lifted views"),
    ("graph", SITTING, "tools/read.py run over the whole notebook to $SCRATCH/graph.json"),
    ("shares", SITTING, "tools/shares.py run over the graph"),
    ("residue", SITTING, "tools/residue.py list --by-share run over the graph"),
    ("divergence", SITTING, "tools/divergence.py list run over the graph"),
    ("lines", SITTING, "the open lines exported and checked, moved and orphans run, and "
                       "ordered over the graph"),
    ("brief", SITTING, "the brief installed over the graph for the line in hand"),
    ("predictions", SESSION, "the record of predictions stamped and read"),
    ("report", SITTING, "procedure 2's brief written on the page and the first action put"),
)
NAMES = tuple(s[0] for s in STEPS)
KIND = {s[0]: s[1] for s in STEPS}
STATES = ("done", "blocked")
#: where the record stands in the sitting's scratch
FILE = os.path.join("speaker", "progress.json")
#: the longest reason or word of detail kept
WORDS = 300


class Refused(ValueError):
    pass


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _one_line(words, what: str) -> str:
    flat = " ".join(str(words or "").split())
    if not flat:
        raise Refused("%s needs words" % what)
    if len(flat) > WORDS:
        raise Refused("%s holds %d characters; at most %d are kept" % (what, len(flat), WORDS))
    return flat


def open_sitting(root: Optional[str], env) -> dict:
    """The open sitting, {id, scratch}, as `tools/state.py scratch` finds
    it: Refused where no project is here, where a served root's required
    mount is absent, where no sitting is open, where a restore recorded it
    open and it is not confirmed, where its scratch is gone, and where the
    scratch carries no marker of the sitting."""
    if not root:
        raise Refused("no project here names a notebook")
    try:
        state.guard(env)
    except state.Refused as exc:
        raise Refused(str(exc))
    got = state.sitting(root, env)
    if not got:
        raise Refused("no sitting is recorded open for %s" % root)
    if "restored" in got:
        raise Refused("the sitting %s was recorded open by a restore and is not confirmed "
                      "(tools/state.py confirm)" % got["id"])
    if not os.path.isdir(got["scratch"]):
        raise Refused("the scratch %s of the sitting %s is gone: restore it "
                      "(tools/persist.py restore scratch)" % (got["scratch"], got["id"]))
    if not state.marked(got["scratch"], state.SITTING_KIND):
        raise Refused("the scratch %s carries no marker of the sitting: move it aside and "
                      "restore it (tools/persist.py restore scratch)" % got["scratch"])
    return got


def path_of(scratch: str) -> str:
    return os.path.join(scratch, FILE)


def empty(sitting: str) -> Dict[str, object]:
    return {"sitting": sitting, "rev": 0, "steps": {}}


def load(scratch: str, sitting: str) -> Tuple[Dict[str, object], Optional[str]]:
    """The record for ``sitting``, and, where the file holds the record of
    another sitting, that sitting's id (the record is then taken as empty).
    Refused where the file stands and is not a record."""
    path = path_of(scratch)
    try:
        text = regular.read_text(path)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    if text is None:
        return empty(sitting), None
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("steps"), dict) \
            or not isinstance(data.get("sitting"), str):
        raise Refused("%s is not a record of the opening's progress" % path)
    if data["sitting"] != sitting:
        return empty(sitting), data["sitting"]
    data["steps"] = {k: v for k, v in data["steps"].items()
                     if k in KIND and isinstance(v, dict) and v.get("state") in STATES}
    if not isinstance(data.get("rev"), int):
        data["rev"] = 0
    return data, None


def mark(data, step: str, how: str, at: str, session: Optional[str],
         reason: Optional[str] = None, detail=()) -> dict:
    """Mark ``step`` done or blocked, replacing an earlier mark of it."""
    if step not in KIND:
        raise Refused("no step of the opening is named %r; the steps are %s"
                      % (step, ", ".join(NAMES)))
    if how not in STATES:
        raise Refused("a step is marked %s, not %r" % (" or ".join(STATES), how))
    if KIND[step] == SESSION and not session:
        raise Refused("the step %s is done again by every session that resumes the sitting, "
                      "so it is marked with the session's id (--session)" % step)
    if how == "blocked":
        reason = _one_line(reason, "a blocked step's reason")
    elif reason:
        raise Refused("a reason is given only where a step is blocked")
    row = {"state": how, "at": at}
    if session:
        row["session"] = session
    if reason:
        row["reason"] = reason
    words = [_one_line(d, "a word of detail") for d in detail or ()]
    if words:
        row["detail"] = words
    data["steps"][step] = row
    data["rev"] = int(data.get("rev") or 0) + 1
    data["changed"] = at
    return row


def done_now(data, step: str, session: Optional[str]) -> bool:
    """Whether ``step`` counts as done for ``session``: marked done, and, for
    a step of the session, by that session."""
    row = data["steps"].get(step)
    if not row or row.get("state") != "done":
        return False
    return KIND[step] == SITTING or (bool(session) and row.get("session") == session)


def next_step(data, session: Optional[str]) -> Optional[str]:
    for name in NAMES:
        if not done_now(data, name, session):
            return name
    return None


def status(data, session: Optional[str], where: str = "", other: Optional[str] = None,
           clock: Optional[str] = None) -> List[str]:
    """The record as lines: a head, one line a step in order, and the next."""
    from . import inhand
    out = ["The opening of sitting %s%s (a record of what is done, not an instruction):"
           % (data.get("sitting"), ", kept at " + where if where else "")]
    if other:
        out.append("A record of sitting %s stands there and is set aside; it is not this "
                   "sitting's." % other)
    for name in NAMES:
        row = data["steps"].get(name)
        kind = "each session" if KIND[name] == SESSION else "once"
        if not row:
            said = "not done"
        else:
            by = "session %s" % row.get("session") if row.get("session") else "no session"
            said = "%s %s (%s ago) by %s" % (row["state"], row.get("at"),
                                             inhand.age(row.get("at"), clock), by)
            if row["state"] == "done" and not done_now(data, name, session):
                said += "; not yet done by this session"
            if row.get("reason"):
                said += ": %s" % row["reason"]
            if row.get("detail"):
                said += "; detail: %s" % ", ".join(row["detail"])
        out.append("- %s (%s): %s" % (name, kind, said))
    step = next_step(data, session)
    out.append("Next: %s." % step if step else "Next: none; every step is done.")
    return out


def change(scratch: str, sitting: str, step: str, how: str, at: str, session: Optional[str],
           reason: Optional[str] = None, detail=()) -> dict:
    """Load, mark and write the record whole, under its lock."""
    where = os.path.dirname(path_of(scratch))
    state.private(where)
    with atomic.locked(path_of(scratch)):
        data, _ = load(scratch, sitting)
        row = mark(data, step, how, at, session, reason, detail)
        atomic.write_json(path_of(scratch), data)
    return row


def mark_if_opening(step: str, graph: str, cwd: str, env) -> Optional[str]:
    """For a tool that finishes ``step`` itself over ``graph``: mark it done
    where a sitting is open and ``graph`` is that sitting's
    `$SCRATCH/graph.json`, the opening's whole-notebook graph. Returns what
    was done, in words, or None where no sitting is open or the graph is
    another; never raises."""
    try:
        got = open_sitting(brief.project_root(cwd, env), env)
    except Exception:  # noqa: BLE001 - no sitting open here: nothing to mark
        return None
    try:
        if os.path.realpath(graph) != os.path.realpath(os.path.join(got["scratch"],
                                                                    "graph.json")):
            return None
        session = env.get("CLAUDE_CODE_SESSION_ID") or None
        if KIND[step] == SESSION and not session:
            return "the opening's step %s is not marked: no session's id is known" % step
        change(got["scratch"], got["id"], step, "done", now(), session)
        return "the opening's step %s is marked done" % step
    except Exception as exc:  # noqa: BLE001 - a mark not made never fails the tool
        return "the opening's step %s is not marked: %s" % (step, exc)
