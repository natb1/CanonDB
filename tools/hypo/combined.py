"""The combined view: the work in hand, the board and the hooks' launches,
read together and written by none of this.

Three stores stay three, each with its own writer: the work in hand,
`$STATE/inhand.json`, written by `tools/inhand.py` (`hypo.inhand`); the
board, `$STATE/board.json`, written by `tools/board.py` (`hypo.board`); and
the hooks' record of the helpers each session launched, one file to a
session in the brief's directory, `sessions/<session id>/launches.json`,
written by the hooks alone (`hooks/inhand-log.py`). This module reads them,
and only reads: it takes no lock, writes no file, raises no count of
changes and stamps no time. Where the record is the store (`hypo.record`),
the same three are its rows, read by `inhand.raw`, `board.raw` and
`inhand.launches`, and said in the same words, but that the list and the
board are said to be in the store and not at their files' paths; a record that cannot be told is said as a store that cannot be read,
never as one that is empty. `tools/inhand.py list`, the pre-compaction hook
and the session-start print (`hooks/brief-session.py inhand`) print what
``view`` gives, in this order:

1. the list's own entries: the hand-over first, where one stands, then
   the rest in hand, then the schedule and the timed jobs;
2. the board's jobs not done: queued, claimed, waiting, and failed with
   attempts left (a job failed `superseded` is closed and is not shown),
   each by its id, kind, state, age and claimant, addresses and counts
   only, as the board holds them;
3. a standing lease, who holds it, who took it for it and its age, never
   its token;
4. a standing restore mark, the board's and the list's;
5. the helpers the hooks recorded as launched by this session and not yet
   ended, and those another session launched and did not see end.

The board is read without its lock, so a view may catch a write half way
through no reader can see (each write is a rename) and may be one write
behind. A store that cannot be read, a file that is not a regular file
among them (a pipe would block an `open`), is said in one line, and the
view carries on with the next; nothing here raises.

Every word the view takes from a file, an id, a kind, an address, a
claimant, a time, an error, is passed through ``clean``: whitespace and
control characters collapsed to one space, and cut to ``FIELD`` characters;
a time is printed only where it is one, else the word `unreadable`; a board
that does not verify is said by its count of problems alone. Every line but
an entry of the list is cut to ``LINE`` characters. The speaker's own
entries keep their words whole, with control characters and line breaks
collapsed. So nothing a file holds reaches a hook's output as more than one
bounded line.

At most ``PER_TIER`` rows of each kind of row are read into the view, the
newest, with a line saying how many more; where the view is still longer
than its limit, rows are left out, the oldest first, in this order: another
session's launches, the board's failed jobs, its queued and waiting jobs,
this session's launches, its claimed jobs. The list's own entries, and
every line saying a store could not be read, are never left out: where they
alone run past the limit, the view runs past it.
"""

from __future__ import annotations

import json
import os
import re
import stat
import unicodedata
from typing import List, Optional, Tuple

from . import board, inhand, record, regular

#: the most one store's file may hold for the view to read it, and the read
#: that never blocks on a pipe (`hypo.regular`)
MAX_READ = regular.MAX_READ
read_text = regular.read_text


def read_json(path: str):
    """The JSON at ``path``, or None where nothing stands there."""
    text = read_text(path)
    return None if text is None else json.loads(text)


def read_list(path: str):
    """The list known by its file's ``path``, from the file or from the store,
    or None where none stands."""
    directory, name = os.path.split(path)
    return inhand.raw(directory) if name == inhand.NAME else read_json(path)


def _list_stands(path: str) -> bool:
    """Whether a list stands at ``path``: its file, or the store's rows of the
    project whose list it is."""
    if os.path.isfile(path):
        return True
    directory, name = os.path.split(path)
    try:
        return name == inhand.NAME and inhand.kept(directory) and inhand.raw(directory) is not None
    except record.RecordFault as exc:
        if exc.why == "no-project":     # a session's own directory, the store never held it
            return False
        raise


#: the longest word the view takes from a file, and the longest line but an
#: entry of the list
FIELD, LINE = 300, 1000
#: the most rows of one kind the view reads in
PER_TIER = 200
_COLLAPSE = re.compile(r"[\s\x00-\x1f\x7f-\x9f\u2028\u2029]+")
#: a whole ANSI escape sequence: CSI, OSC (ended by BEL or ST) and the
#: two-character escapes
#: two-character escapes; an OSC is taken out whole only with its
#: terminator, and an unterminated one loses its introducer alone
_ANSI = re.compile(r"(\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|(\x1b\]|\x9d)[^\x07\x1b\x9c\x9d]*"
                   r"(\x07|\x1b\\|\x9c)|\x1b[@-Z\\-_]")
#: the most lines the view gives, each, to other sessions' lists kept apart
#: and to other sessions' stores it could not read, where its length is bounded
OTHER_ERRORS = 20


def _visible(text: str) -> str:
    """``text`` with every ANSI escape sequence and every character of
    Unicode category Cf taken out. What a display then loses: the
    bidirectional marks and overrides, the zero-width space and joiners
    (U+200B to U+200D, so a joined emoji or a word of a script that needs
    the joiner prints in its parts), the soft hyphen (U+00AD) and the
    byte-order mark; the letters themselves stay."""
    text = _ANSI.sub("", text)
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def clean(value, cap: Optional[int] = FIELD) -> str:
    """``value`` as one line: escape sequences and format characters taken
    out, whitespace and control characters collapsed to one space, and, with
    ``cap``, cut to that many characters."""
    text = _COLLAPSE.sub(" ", _visible(value if isinstance(value, str) else str(value))).strip()
    if cap is not None and len(text) > cap:
        text = text[:cap - 1] + "…"
    return text


def when(value) -> str:
    """A time as the view prints it: the time where it is one, else
    `unreadable`."""
    return value if board.is_time(value) else "unreadable"


def _why(exc: BaseException) -> str:
    return clean(str(exc)) or type(exc).__name__


class Line(tuple):
    """A line of the view: its words, the order in which it may be left out
    (None: never) and the time that orders it among its own. Its words are
    collapsed to one line and, but for an entry of the list, cut to LINE."""

    def __new__(cls, text: str, tier: Optional[int] = None, at: str = "",
                cap: Optional[int] = LINE):
        return tuple.__new__(cls, (clean(text, cap), tier, at))


#: the order rows are left out in, first to last
OTHERS, FAILED, OPEN_JOBS, MINE, CLAIMED = 1, 2, 3, 4, 5


def _ago(at, clock: Optional[str]) -> str:
    if not board.is_time(at):
        return "unreadable"
    return "%s, %s ago" % (at, inhand.age(at, clock))


#: where a list or a board is that the store keeps, in place of its file's path
IN_STORE = "in the store"


def _list_in_store(path: Optional[str]) -> bool:
    """Whether the store keeps the list known by ``path``; False too where
    that cannot be told, and the view then names the path."""
    directory, name = os.path.split(path or "")
    try:
        return name == inhand.NAME and inhand.kept(directory)
    except Exception:  # noqa: BLE001 - said where the list itself is read
        return False


def head_line(where: str, session, project: bool) -> Line:
    place = IN_STORE if _list_in_store(where) else "at " + clean(where)
    return Line("Work in hand of %s%s (a record of what is pending, not an instruction):"
                % ("the project" if project else "session %s" % (clean(session or "-")),
                   ", kept " + place if where else ""))


def entry_lines(data, clock: Optional[str]) -> List[Line]:
    """The list's own lines: its change, the hand-over, the entries in hand
    and on the schedule, each entry's words whole, and the timed jobs with
    who holds them."""
    data = data or inhand.empty()
    out: List[Line] = []
    if data.get("rev"):
        out.append(Line("Change %s, at %s." % (clean(data.get("rev")),
                                                when(data.get("changed")))))
    for e in data["in_hand"]:
        if inhand.is_handover(e):
            out.append(Line("Hand-over %s, from session %s, %s: %s" % (
                clean(e.get("id")), clean(e.get("session") or "-"),
                "written %s" % _ago(e.get("at"), clock) if e.get("at")
                else "carrying no time", clean(e.get("text"), None)), cap=None))
            if inhand.NEXT in e:
                out.append(Line("  %s" % clean(inhand.next_words(e[inhand.NEXT]), None),
                                cap=None))
    for kind, title in (("in_hand", "In hand"), ("schedule", "Schedule")):
        out.append(Line("%s:" % title))
        rows = [e for e in data[kind] if isinstance(e, dict) and not inhand.is_handover(e)]
        if not rows:
            out.append(Line("- (none)"))
        for e in rows:
            out.append(Line("- %s (since %s%s) %s" % (
                clean(e.get("id")), _ago(e.get("at"), clock),
                "; session " + clean(e["session"]) if e.get("session") else "",
                clean(e.get("text"), None)), cap=None))
    jobs = data.get("jobs") if isinstance(data.get("jobs"), dict) else {}
    if data.get("holder"):
        out.append(Line("Timed jobs held by session %s%s." % (
            clean(data["holder"]), "; no scheduler" if data.get("scheduler") is False else "")))
    if jobs:
        out.append(Line("Timed jobs:"))
        for name in sorted(jobs, key=str):
            made = jobs[name] if isinstance(jobs[name], dict) else {}
            out.append(Line("- %s (made %s; session %s)" % (
                clean(name), _ago(made.get("made_at"), clock), clean(made.get("session") or "-"))))
    return out


def work_lines(path: Optional[str], clock: Optional[str]) -> Tuple[List[Line], bool]:
    """The list's own entries, from the file at ``path``; and whether a list
    stood there."""
    if not path:
        return entry_lines(None, clock), False
    try:
        raw = read_list(path)
        data = None if raw is None else inhand.checked(raw, path)
    except Exception as exc:  # noqa: BLE001 - a store not read is said, never raised
        return [Line("The work in hand kept %s could not be read: %s." % (
            IN_STORE if _list_in_store(path) else "at %s" % path, _why(exc)))
                ], True
    return entry_lines(data, clock), data is not None


def _bounded(rows: List[Line], what: str) -> List[Line]:
    """At most PER_TIER of ``rows``, the newest, and a line for the rest."""
    if len(rows) <= PER_TIER:
        return rows
    rows = sorted(rows, key=lambda x: x[2])
    return [Line("- and %d more %s, the oldest, not read into this view"
                 % (len(rows) - PER_TIER, what))] + rows[-PER_TIER:]


def board_lines(state_dir: str, clock: Optional[str]) -> List[Line]:
    """The board's jobs not done, its lease and its restore mark, read from
    `state_dir/board.json` without the lock, or from the store. The board's
    mark is a file's alone: none is read beside a board the store keeps, nor
    where it cannot be told who keeps it."""
    path = os.path.join(state_dir, board.FILE)
    out: List[Line] = []
    a_file, at, source = False, "at %s" % path, "%s without its lock" % path
    try:
        a_file = board.kept(path) is None
        if not a_file:
            at, source = IN_STORE, "the store"
        raw = board.raw(path)
        if raw is None:
            out.append(Line("The board: none stands %s." % at))
            meta, jobs, problems = None, {}, []
        else:
            meta, jobs, _rev, problems = board.problems_of(raw)
        if problems:
            out.append(Line("The board %s could not be read: it does not verify, %d "
                            "problem(s); tools/board.py verify prints them." % (at,
                                                                                len(problems))))
        elif meta is not None:
            limit = meta.get("max_attempts")
            tiers = {FAILED: [], OPEN_JOBS: [], CLAIMED: []}
            for jid in sorted(jobs):
                j = jobs[jid]
                state = j.get("state")
                if state == board.FAILED and (j.get("reason") == board.SUPERSEDED
                                              or j.get("attempts", 0) >= limit):
                    continue
                if state not in board.OPEN + (board.FAILED,):
                    continue
                more = ["retried %d of at most %s time(s)" % (j.get("attempts", 0), limit)]
                if state == board.CLAIMED:
                    more.insert(0, "claimed by %s" % clean(j.get("claimed_by")))
                if state == board.FAILED:
                    more.insert(0, "reason %s" % clean(j.get("reason")))
                tier = {board.FAILED: FAILED, board.CLAIMED: CLAIMED}.get(state, OPEN_JOBS)
                updated = j.get("updated") if board.is_time(j.get("updated")) else ""
                tiers[tier].append(Line("- %s %s %s (since %s; %s)" % (
                    clean(jid), clean(j.get("kind")), state, _ago(j.get("updated"), clock),
                    "; ".join(more)), tier, "%s %s" % (updated, jid)))
            out.append(Line("Jobs on the board not done (queued, claimed, waiting, and failed "
                            "with attempts left), read from %s, rev %s:"
                            % (source, clean(_rev))))
            shown = []
            for tier, what in ((FAILED, "failed job(s)"), (OPEN_JOBS, "queued or waiting "
                                                           "job(s)"), (CLAIMED, "claimed job(s)")):
                shown += _bounded(tiers[tier], what)
            shown.sort(key=lambda x: (x[1] is not None, x[2]))
            if not shown:
                out.append(Line("- (none)"))
            out.extend(shown)
            lease = meta.get("lease")
            if isinstance(lease, dict):
                out.append(Line("The board's lease stands: held for %s, taken by %s, renewed "
                                "%s; %d job(s) claimed under it." % (
                                    clean(lease.get("by")), clean(lease.get("taken_by") or "-"),
                                    _ago(lease.get("at"), clock),
                                    len(lease.get("jobs") or []))))
            else:
                out.append(Line("The board's lease: none stands."))
    except Exception as exc:  # noqa: BLE001
        out.append(Line("The board %s could not be read: %s." % (at, _why(exc))))
    if a_file:
        out.extend(_mark(os.path.join(state_dir, board.RESTORED), "board", "tools/board.py "
                         "reconcile --by <the sitting's id>", clock))
    out.extend(_mark(os.path.join(state_dir, inhand.UNRECONCILED), "work in hand",
                     "tools/inhand.py reconcile", clock))
    return out


def _mark(path: str, what: str, remedy: str, clock: Optional[str]) -> List[Line]:
    try:
        got = read_json(path)
    except Exception as exc:  # noqa: BLE001
        return [Line("The %s's restore mark at %s stands and could not be read: %s."
                     % (what, path, _why(exc)))]
    if got is None:
        return []
    if not isinstance(got, dict):
        return [Line("The %s's restore mark at %s stands and could not be read: it is not an "
                     "object." % (what, path))]
    copy = got.get("copy_at")
    return [Line("The %s's restore mark stands: restored %s, from a copy of %s; not yet "
                 "reconciled (%s)." % (what, _ago(got.get("restored_at"), clock),
                                       when(copy) if copy else "an unknown time", remedy))]


def read_launches(brief_dir: str, session) -> list:
    """The hooks' record of ``session``'s launches, from its file or from the
    store; [] where none stands, OSError or ValueError where it cannot be
    read, RecordFault where it cannot be told which holds it."""
    where = inhand.session_dir(brief_dir, session)
    if not where:
        return []
    if record.which(cls="launches") == record.STORE:
        return [r for r in inhand.launches(brief_dir, session) if isinstance(r, dict)]
    got = read_json(os.path.join(where, "launches.json"))
    if got is None:
        return []
    if not isinstance(got, list):
        raise ValueError("it is not a list")
    return [r for r in got if isinstance(r, dict)]


def launch_title(session) -> Line:
    return Line("Helpers started by session %s and not yet ended (recorded by the hooks):"
                % clean(session or "-"))


def launch_row(e: dict, clock: Optional[str]) -> Line:
    at = e.get("at") if board.is_time(e.get("at")) else ""
    return Line("- %s %s (launched %s%s) %s" % (
        clean(e.get("id")), clean(e.get("kind")), _ago(e.get("at"), clock),
        "; started" if e.get("agent_id") else "; not yet started",
        clean(e.get("description") or "")), MINE, at)


def launch_view(brief_dir: str, session, clock: Optional[str]) -> List[Line]:
    """This session's launches not yet ended."""
    title = launch_title(session)
    try:
        rows = read_launches(brief_dir, session)
    except Exception as exc:  # noqa: BLE001
        return [title, Line("The hooks' record of session %s's helpers could not be read: %s."
                            % (clean(session), _why(exc)))]
    open_ = [launch_row(r, clock) for r in rows if not r.get("ended")]
    if not open_:
        return [title, Line("- (none)")]
    return [title] + sorted(_bounded(open_, "launch(es) of this session"),
                            key=lambda x: (x[1] is not None, x[2]))


def others_view(brief_dir: str, session, home: Optional[str],
                cap: Optional[int] = OTHER_ERRORS) -> List[Line]:
    """What other sessions left: each list one kept apart from the
    project's, first, then each other session's store that could not be
    read, each kind of line at most ``cap`` (None: all) with a line for the
    rest; and the helpers each recorded as started and not ended."""
    apart: List[Line] = []
    rows: List[Line] = []
    errors: List[Line] = []
    for other in [session] + inhand.other_sessions(brief_dir, session):
        try:
            path = inhand.pointer(brief_dir, other)
            kept = (read_text(path) or "").strip() if path else ""
            if kept and not (home and os.path.realpath(kept)
                             == os.path.realpath(inhand.path_of(home))) \
                    and _list_stands(kept):
                apart.append(Line("A list session %s kept apart from the project's stands "
                                  "at %s." % (clean(other), clean(kept))))
        except Exception as exc:  # noqa: BLE001
            errors.append(Line("Where session %s kept its list could not be read: %s."
                               % (clean(other), _why(exc))))
        if other == session:
            continue
        try:
            left = [e for e in read_launches(brief_dir, other) if not e.get("ended")]
        except Exception as exc:  # noqa: BLE001
            errors.append(Line("The hooks' record of session %s's helpers could not be read: "
                               "%s." % (clean(other), _why(exc))))
            continue
        if left:
            times = [e.get("at") for e in left if board.is_time(e.get("at"))]
            rows.append(Line("Helpers session %s recorded as started and not ended: %s%s."
                             % (clean(other), ", ".join("%s %s" % (clean(e.get("id")),
                                                                   clean(e.get("kind")))
                                                        for e in left[:20]),
                                " and %d more" % (len(left) - 20) if len(left) > 20 else ""),
                             OTHERS, max(times) if times else ""))

    def capped(lines, what):
        if cap is None or len(lines) <= cap:
            return lines
        return lines[:cap] + [Line("And %d more %s; tools/inhand.py list $STATE prints them "
                                   "all." % (len(lines) - cap, what))]
    return capped(apart, "list(s) other sessions kept apart") \
        + capped(errors, "store(s) of other sessions that could not be read") \
        + _bounded(rows, "session(s)' launches")


def cut(lines: List[Line], limit: Optional[int], whole: str) -> str:
    """The lines as text within ``limit`` characters, rows left out by their
    order and the oldest first, and a line saying how many and where the
    whole is printed; the lines no order names are never left out. The
    length is kept as it goes, so the cut takes time in proportion to the
    lines' number and its logarithm."""
    size = sum(len(x[0]) + 1 for x in lines)
    if limit is None or size <= limit:
        return "".join(x[0] + "\n" for x in lines)
    order = sorted((i for i, x in enumerate(lines) if x[1] is not None),
                   key=lambda i: (lines[i][1], lines[i][2], i))
    note = lambda n: "(%d row(s) of the board and the launches left out for length, the " \
                     "oldest first; %s prints them, up to %d of a kind)" % (n, whole, PER_TIER)
    gone = set()
    for i in order:
        if size + len(note(len(gone))) + 1 <= limit:
            break
        gone.add(i)
        size -= len(lines[i][0]) + 1
    rest = "".join(x[0] + "\n" for j, x in enumerate(lines) if j not in gone)
    return rest + (note(len(gone)) + "\n" if gone else "")


def view(list_path: Optional[str], session, brief_dir: Optional[str] = None,
         state_dir: Optional[str] = None, where: str = "", project: bool = False,
         others: bool = False, home: Optional[str] = None, clock: Optional[str] = None,
         limit: Optional[int] = inhand.SHOWN, absent: str = "",
         extra: Tuple[str, ...] = ()) -> str:
    """The combined view, as text: the list at ``list_path`` (None: no list
    kept), the board in ``state_dir`` (None: not read), this session's
    launches in ``brief_dir`` (None: not read) and, with ``others``, what
    other sessions left. ``absent`` is said where no list stands at
    ``list_path`` (of a list the store keeps, that it holds none), and ``extra`` lines follow the list's entries. It reads
    and never writes, and never raises."""
    lines = [head_line(where, session, project)]
    try:
        got, stood = work_lines(list_path, clock)
        lines += got
        if absent and not stood:
            lines.append(Line("No work in hand is kept in the store yet." if _list_in_store(list_path)
                              else absent))
    except Exception as exc:  # noqa: BLE001
        lines.append(Line("The work in hand could not be read: %s." % _why(exc)))
    lines += [Line(x) for x in extra]
    if state_dir:
        lines += board_lines(state_dir, clock)
    if brief_dir:
        try:
            lines += launch_view(brief_dir, session, clock)
            if others:
                lines += others_view(brief_dir, session, home,
                                     OTHER_ERRORS if limit is not None else None)
        except Exception as exc:  # noqa: BLE001
            lines.append(Line("The hooks' record of the helpers could not be read: %s."
                              % _why(exc)))
    return cut(lines, limit, "tools/inhand.py list $STATE")
