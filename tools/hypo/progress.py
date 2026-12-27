"""progress: which steps of a sitting's opening are done, kept as data.

A session that resumes a sitting resumes from durable state alone, and the
opening's procedure (`skills/office-hours/parts/board.md`, procedure 1, and
`skills/office-hours/parts/opening.md`) is long: what of it a session before this one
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
a detail of at most ``DETAILS`` words (the names of tabs not fetched, say).
A later mark of a step replaces the earlier. The status names the steps
done on one line, spells each step not done or blocked, and names the
first step not done, a blocked one among them, as the next; where nothing
was ever marked it says no record stands. A record of another sitting
than the one open is set aside: the status says so, and the next mark
begins the record anew. ``adopt`` marks, for a sitting opened before the
record was kept, each step of the sitting whose evidence stands on disk or
on the board, and no other; ``aside`` renames a record that cannot be read,
never deleting it, so that a new one can start.

The record is changed under an exclusive lock and written whole
(`hypo.atomic`), so that two writers lose nothing of each other's. Where the
record is the store (`hypo.record`), the same object is one row of it, named
by the sitting (`store.doc_rows`); no file or lock is read or written, and a
change another write came before is made again on the row read anew.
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
    ("line-doc-read", SESSION, "the line doc the last probe names read"),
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
    ("check", SITTING, "tools/check.py run over the graph to $SCRATCH/speaker/check.json, its "
                       "errors listed on the page"),
    ("reach-read", SITTING, "the reach uses not yet read handed by tools/reach.py unread, read, "
                            "and recorded by tools/reach.py take"),
    ("lines", SITTING, "the open lines exported and checked, moved and orphans run, and "
                       "ordered over the graph"),
    ("brief", SITTING, "the brief installed over the graph for the line in hand"),
    ("predictions", SESSION, "the record of predictions stamped by tools/predictions.py "
                             "stamp; reading what it printed is the speaker's act"),
    ("report", SITTING, "procedure 2's brief written on the page and the first action put"),
)
NAMES = tuple(s[0] for s in STEPS)
KIND = {s[0]: s[1] for s in STEPS}
STATES = ("done", "blocked")
#: where the record stands in the sitting's scratch
FILE = os.path.join("speaker", "progress.json")
#: the longest reason or word of detail kept, and the most words of detail
WORDS, DETAILS = 300, 8
#: the longest word of detail
DETAIL = 200
#: the most the status gives a hook to print, after the work in hand
SHOWN = 1500
#: how a mark made from evidence opens its detail
EVIDENCE = "evidence: "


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


def kept(sitting: Optional[str]) -> bool:
    """Whether the store keeps the progress of ``sitting``; False where its
    file is the record. RecordFault where that cannot be told."""
    from . import record
    return record.which(cls="progress", project=sitting) == record.STORE


def load(scratch: str, sitting: str) -> Tuple[Dict[str, object], Optional[str]]:
    """The record for ``sitting``, from its file or from the store (`kept`),
    and, where the file holds the record of another sitting, that sitting's id
    (the record is then taken as empty). Refused where what stands is not a
    record."""
    if not kept(sitting):
        return load_file(scratch, sitting)
    from store import doc_rows, roles
    try:
        got = doc_rows.read("progress", sitting)
    except roles.StoreFail as exc:
        raise Refused(str(exc))
    return _checked(got[0], path_of(scratch), sitting) if got else (empty(sitting), None)


def load_file(scratch: str, sitting: str) -> Tuple[Dict[str, object], Optional[str]]:
    """``load`` of the file alone, wherever the record is."""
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
    return _checked(data, path, sitting)


def _checked(data, path: str, sitting: str) -> Tuple[Dict[str, object], Optional[str]]:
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
    if len(words) > DETAILS:
        raise Refused("%d words of detail are given; at most %d are kept" % (len(words), DETAILS))
    for w in words:
        if len(w) > DETAIL:
            raise Refused("a word of detail holds %d characters; at most %d are kept"
                          % (len(w), DETAIL))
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
    """The record as lines: a head; where nothing was ever marked, a line
    saying no record stands; the steps done, by name on one line; each step
    not done or blocked spelled on its own; and the next."""
    from . import inhand
    out = ["The opening of sitting %s%s (a record of what is done, not an instruction):"
           % (data.get("sitting"), ", kept at " + where if where else "")]
    if other:
        out.append("A record of sitting %s stands there and is set aside; it is not this "
                   "sitting's." % other)
    if not data.get("rev"):
        out.append("No record of this sitting's opening stands: nothing is marked yet. Where "
                   "the sitting was opened before the record was kept, the steps of the sitting "
                   "are marked from evidence that stands (tools/progress.py adopt), never from "
                   "what a session is remembered to have done.")
    done = [n for n in NAMES if done_now(data, n, session)]
    out.append("Done: %s." % (", ".join(done) if done else "none"))
    for name in NAMES:
        if name in done:
            continue
        row = data["steps"].get(name)
        kind = "each session" if KIND[name] == SESSION else "once"
        if not row:
            said = "not done"
        else:
            by = "session %s" % row.get("session") if row.get("session") else "no session"
            said = "%s %s (%s ago) by %s" % (row["state"], row.get("at"),
                                             inhand.age(row.get("at"), clock), by)
            if row["state"] == "done":
                said += "; not yet done by this session"
            if row.get("reason"):
                said += ": %s" % row["reason"]
            if row.get("detail"):
                said += "; detail: %s" % ", ".join(row["detail"])
        out.append("- %s (%s): %s" % (name, kind, said))
    step = next_step(data, session)
    out.append("Next: %s." % step if step else "Next: none; every step is done.")
    return out


def bounded(lines: List[str], limit: int = SHOWN) -> str:
    """The status as text within ``limit`` characters, for a hook: the head,
    the next and the done line kept, the steps spelled cut from the end with
    a line saying where the whole is printed."""
    text = "".join(x + "\n" for x in lines)
    if len(text) <= limit:
        return text
    tail = lines[-1] + "\n(the rest: tools/progress.py status)\n"
    kept = ""
    for x in lines[:-1]:
        x = x[:300]
        if len(kept) + len(x) + 1 + len(tail) > limit:
            break
        kept += x + "\n"
    return kept + tail


#: the batch the board names the opening's own jobs by, as its probe's
#: `<sitting>-open-linedoc-probe` is
OPENING = "open"


def _nonempty(path: str) -> bool:
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def _graph_reads(path: str) -> bool:
    """Whether ``path`` reads as the graph the tools read (`model.load`, as
    `tools/brief.py` and `tools/predictions.py` load it), holding at least
    one question."""
    from . import model
    try:
        graph = model.load(path)
    except Exception:  # noqa: BLE001 - a graph that does not read is no evidence
        return False
    return bool(getattr(graph, "questions", None))


def _names(path) -> Optional[List[str]]:
    """The tab names of a fetch's `tabs` file, one a line; None where it
    cannot be read."""
    try:
        text = regular.read_text(path) if isinstance(path, str) else None
    except (OSError, ValueError):
        return None
    if text is None:
        return None
    names = [x.strip() for x in text.splitlines() if x.strip()]
    return names or None


def _shown(names: List[str]) -> List[str]:
    """Names as words of detail: a count first, then as many names as the
    caps take."""
    out = ["%d missing" % len(names)]
    for n in names[:DETAILS - 1]:
        out.append(n[:DETAIL])
    return out


def _read_session(scratch: str, sitting: str) -> Optional[str]:
    """The evidence that the opening's report was made, from what the
    speaker exported to `$SCRATCH/speaker/ordo`: a card holding an action
    put (`next.put_at`), or a session record written (`at`), after this
    sitting opened, by the time its id records (`state.opened_at`); None
    where neither stands, since both are exported before procedure 2 and
    stand from earlier sittings."""
    from . import inhand
    opened = state.opened_at(sitting)
    if opened is None:
        return None
    for name, check in (("current.json", "next"), ("session.json", "at")):
        path = os.path.join(scratch, "speaker", "ordo", name)
        try:
            text = regular.read_text(path)
            got = json.loads(text) if text else None
        except (OSError, ValueError):
            continue
        if isinstance(got, dict) and isinstance(got.get("data"), dict) and check not in got:
            got = got["data"]
        if not isinstance(got, dict):
            continue
        if check == "next" and isinstance(got.get("next"), dict) \
                and str(got["next"].get("prompt") or "").strip():
            put = inhand.when(got["next"].get("put_at"))
            if put is not None and put > opened:
                return "the card exported to %s holds an action put %s, after the sitting " \
                       "opened" % (path, got["next"]["put_at"])
        if check == "at":
            at = inhand.when(got.get("at"))
            if at is not None and at > opened:
                return "the session record exported to %s was written %s, after the " \
                       "sitting opened" % (path, got["at"])
    return None


def evidence(scratch: str, sitting: str, home: Optional[str], brief_dir: Optional[str]
             ) -> Dict[str, Tuple[str, List[str]]]:
    """The steps of the sitting whose evidence stands, each as (done or
    blocked, words of detail), read and never written:

    - `graph`: `$SCRATCH/graph.json` reads as the tools read a graph;
    - `paged`: a non-empty paged tab in `$SCRATCH/tabs`;
    - `tab-list`, `tabs`: a done `fetch` of the opening's own batch of this
      sitting (`<sitting>-open-…`), its list file standing and not empty;
      `tabs` done where every name of its `tabs` file has a view standing,
      not empty, and blocked with the names missing where some have none;
    - `line-doc`: this sitting's probe done with its line doc;
    - `brief`: the brief installed from this sitting's graph;
    - `report`: the card exported to `$SCRATCH/speaker/ordo` holding an
      action put after this sitting opened, or the session record exported
      there written after it."""
    out: Dict[str, Tuple[str, List[str]]] = {}

    def done(step, words):
        out[step] = ("done", [(EVIDENCE + words)[:DETAIL]])

    graph = os.path.join(scratch, "graph.json")
    if _nonempty(graph) and _graph_reads(graph):
        done("graph", "the graph file %s, which reads" % graph)
    tabs = os.path.join(scratch, "tabs")
    if os.path.isdir(tabs) and any(n.endswith(".md") and _nonempty(os.path.join(tabs, n))
                                   for n in os.listdir(tabs)):
        done("paged", "the paged tabs in %s" % tabs)
    jobs = {}
    if home:
        try:
            text = regular.read_text(os.path.join(home, "board.json"))
            got = json.loads(text) if text else {}
            jobs = got.get("jobs") if isinstance(got, dict) and isinstance(got.get("jobs"),
                                                                           dict) else {}
        except (OSError, ValueError):
            jobs = {}
    for jid in sorted(jobs):
        job = jobs[jid]
        if not isinstance(job, dict) or job.get("state") != "done" \
                or job.get("sitting") != sitting or job.get("batch") != OPENING:
            continue
        result = job.get("result") if isinstance(job.get("result"), dict) else {}
        inputs = job.get("inputs") if isinstance(job.get("inputs"), dict) else {}
        if job.get("kind") == "fetch":
            listed, views = result.get("list"), result.get("views")
            if "tab-list" not in out and isinstance(listed, str) and _nonempty(listed):
                done("tab-list", "the fetch %s done, its list %s" % (jid, listed))
            names = _names(inputs.get("tabs"))
            if "tabs" not in out and names and isinstance(views, str) and os.path.isdir(views):
                missing = [n for n in names
                           if not _nonempty(os.path.join(views, n + ".json"))]
                if missing:
                    out["tabs"] = ("blocked", _shown(missing))
                else:
                    done("tabs", "the fetch %s done, a view of each of its %d tabs in %s"
                         % (jid, len(names), views))
        if job.get("kind") == "probe" and result.get("line_doc"):
            out.setdefault("line-doc", ("done", [(EVIDENCE + "the probe %s done" % jid)
                                                 [:DETAIL]]))
    if brief_dir and "graph" in out:
        try:
            with open(os.path.join(brief_dir, brief.FILES["source"]), encoding="utf-8") as fh:
                made = json.load(fh)
            if isinstance(made, dict) and made.get("graph") == os.path.realpath(graph):
                done("brief", "the brief in %s, made from %s" % (brief_dir, graph))
        except (OSError, ValueError):
            pass
    report = _read_session(scratch, sitting)
    if report:
        done("report", report)
    return out


def _change(scratch: str, sitting: str, make) -> None:
    """``make(record, other)`` changes the record for ``sitting`` and says
    whether to write it: whole under the file's lock, or as the store's row,
    where another write that came between makes it run again on the row read
    anew (``store.roles.Stale`` at last). Which it is, is asked again with the
    lock held, so that no file is written that a flip has just set aside."""
    path = path_of(scratch)
    if not kept(sitting):
        state.private(os.path.dirname(path))
        with atomic.locked(path):
            if not kept(sitting):
                data, other = load_file(scratch, sitting)
                if make(data, other):
                    atomic.write_json(path, data)
                return
    from store import doc_rows, roles

    def body(got):
        data, other = (empty(sitting), None) if got is None else _checked(got, path, sitting)
        return data if make(data, other) else None
    try:
        doc_rows.change("progress", sitting, body, "progress")
    except roles.Stale:
        raise
    except roles.StoreFail as exc:
        raise Refused(str(exc))


def adopt(scratch: str, sitting: str, at: str, session: Optional[str], home: Optional[str],
          brief_dir: Optional[str], adopted: Optional[str] = None) -> List[str]:
    """Mark, in one change of the record, each step of the sitting not yet
    marked whose evidence stands: done, its detail naming the evidence, or
    `tabs` blocked with the names missing. Refused where the scratch was
    carried from another sitting (``adopted``), or a record of another
    sitting stands in it, since what stands there may be that sitting's.
    Returns the steps marked, each with its state."""
    if adopted:
        raise Refused("the scratch was carried from %s when the sitting was opened, so what "
                      "stands in it may be another sitting's; nothing is adopted" % adopted)
    marked: List[str] = []

    def make(data, other):
        del marked[:]
        if other:
            raise Refused("a record of sitting %s stands in this scratch, so what stands in it "
                          "may be that sitting's; nothing is adopted" % other)
        found = evidence(scratch, sitting, home, brief_dir)
        for name in NAMES:
            if name in found and name not in data["steps"]:
                how, words = found[name]
                mark(data, name, how, at, session,
                     "a tab of the opening's fetch has no view" if how == "blocked" else None,
                     words)
                marked.append(name if how == "done" else "%s (blocked)" % name)
        return bool(marked)
    _change(scratch, sitting, make)
    return marked


def aside(scratch: str, at: str, sitting: Optional[str] = None) -> str:
    """Set an unreadable record aside, renamed `progress.json.unreadable-<time>`
    beside it and never deleted, so that a new record can start; Refused
    where the record reads, and where the store keeps it: a row is never set
    aside, and a file left there is no record."""
    path = path_of(scratch)
    if kept(sitting):
        raise Refused("the record of this sitting is in the store, which sets no row aside; "
                      "nothing is set aside")
    if not os.path.lexists(path):
        raise Refused("no record stands at %s" % path)
    try:
        text = regular.read_text(path)
        data = json.loads(text or "")
        if isinstance(data, dict) and isinstance(data.get("steps"), dict) \
                and isinstance(data.get("sitting"), str):
            raise Refused("the record at %s reads; nothing is set aside" % path)
    except (OSError, ValueError) as exc:
        if isinstance(exc, Refused):
            raise
    stamp = at.replace(":", "").replace("-", "")
    target = "%s.unreadable-%s" % (path, stamp)
    n = 1
    while os.path.lexists(target):
        n += 1
        target = "%s.unreadable-%s-%d" % (path, stamp, n)
    with atomic.locked(path):
        os.rename(path, target)
    return target


def change(scratch: str, sitting: str, step: str, how: str, at: str, session: Optional[str],
           reason: Optional[str] = None, detail=()) -> dict:
    """Load, mark and write the record whole, in one change of it."""
    row: Dict[str, object] = {}

    def make(data, _other):
        row.clear()
        row.update(mark(data, step, how, at, session, reason, detail))
        return True
    _change(scratch, sitting, make)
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
