"""The combined view: the work in hand, the board and the hooks' launches,
read together and written by none of this.

Three stores stay three, each with its own writer: the work in hand,
`$STATE/inhand.json`, written by `tools/inhand.py` (`hypo.inhand`); the
board, `$STATE/board.json`, written by `tools/board.py` (`hypo.board`); and
the hooks' record of the helpers each session launched, one file to a
session in the brief's directory, `sessions/<session id>/launches.json`,
written by the hooks alone (`hooks/inhand-log.py`). This module reads them,
and only reads: it takes no lock, writes no file, raises no count of
changes and stamps no time. `tools/inhand.py list`, the pre-compaction hook
and the session-start print (`hooks/brief-session.py inhand`) print what
``view`` gives, in this order:

1. the list's own entries, in hand, then the schedule and the timed jobs;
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

Where the view is longer than its limit, rows are left out, the oldest
first, in this order: another session's launches, the board's failed jobs,
its queued and waiting jobs, this session's launches, its claimed jobs. The
list's own entries, and every line saying a store could not be read, are
never left out: where they alone run past the limit, the view runs past it.
"""

from __future__ import annotations

import json
import os
import stat
from typing import List, Optional, Tuple

from . import board, inhand

#: the most one store's file may hold for the view to read it
MAX_READ = 8 * 1024 * 1024


def read_text(path: str) -> Optional[str]:
    """The text of the regular file at ``path``, None where nothing stands
    there; OSError where it is no regular file, is too large or cannot be
    read, and ValueError where it is not UTF-8. It never blocks on a pipe:
    the file is opened without waiting and checked before it is read."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except FileNotFoundError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError("%s is not a regular file" % path)
        if st.st_size > MAX_READ:
            raise OSError("%s is larger than %d bytes" % (path, MAX_READ))
        chunks, left = [], MAX_READ + 1
        while left > 0:
            got = os.read(fd, min(left, 1 << 16))
            if not got:
                break
            chunks.append(got)
            left -= len(got)
    finally:
        os.close(fd)
    raw = b"".join(chunks)
    if len(raw) > MAX_READ:
        raise OSError("%s is larger than %d bytes" % (path, MAX_READ))
    return raw.decode("utf-8")


def read_json(path: str):
    """The JSON at ``path``, or None where nothing stands there."""
    text = read_text(path)
    return None if text is None else json.loads(text)


def _why(exc: BaseException) -> str:
    return " ".join(str(exc).split()) or type(exc).__name__


class Line(tuple):
    """A line of the view: its words, the order in which it may be left out
    (None: never) and the time that orders it among its own."""

    def __new__(cls, text: str, tier: Optional[int] = None, at: str = ""):
        return tuple.__new__(cls, (text, tier, at))


#: the order rows are left out in, first to last
OTHERS, FAILED, OPEN_JOBS, MINE, CLAIMED = 1, 2, 3, 4, 5


def work_lines(path: Optional[str], clock: Optional[str]) -> Tuple[List[Line], bool]:
    """The list's own entries, from the file at ``path``; and whether a list
    stood there."""
    if not path:
        return [Line(x) for x in inhand.entry_lines(None, clock)], False
    try:
        raw = read_json(path)
        data = None if raw is None else inhand.checked(raw, path)
    except Exception as exc:  # noqa: BLE001 - a store not read is said, never raised
        return [Line("The work in hand kept at %s could not be read: %s." % (path, _why(exc)))
                ], True
    return [Line(x) for x in inhand.entry_lines(data, clock)], data is not None


def _ago(at, clock: Optional[str]) -> str:
    old = inhand.age(at, clock)
    return "%s, %s" % (at or "-", old if old == "age unknown" else old + " ago")


def board_lines(state_dir: str, clock: Optional[str]) -> List[Line]:
    """The board's jobs not done, its lease and its restore mark, read from
    `state_dir/board.json` without the lock."""
    path = os.path.join(state_dir, board.FILE)
    out: List[Line] = []
    try:
        raw = read_json(path)
        if raw is None:
            out.append(Line("The board: none stands at %s." % path))
            meta, jobs, problems = None, {}, []
        else:
            meta, jobs, _rev, problems = board.problems_of(raw)
        if problems:
            out.append(Line("The board at %s could not be read: %s%s; tools/board.py verify "
                            "prints every problem." % (path, problems[0], " (and %d more)"
                                                       % (len(problems) - 1)
                                                       if len(problems) > 1 else "")))
        elif meta is not None:
            limit = meta.get("max_attempts")
            shown = []
            for jid in sorted(jobs):
                j = jobs[jid]
                state = j.get("state")
                if state == board.FAILED and (j.get("reason") == board.SUPERSEDED
                                              or j.get("attempts", 0) >= limit):
                    continue
                if state not in board.OPEN + (board.FAILED,):
                    continue
                shown.append(j)
            shown.sort(key=lambda j: (str(j.get("updated")), j.get("id")))
            out.append(Line("Jobs on the board not done (queued, claimed, waiting, and failed "
                            "with attempts left), read from %s without its lock, rev %s:"
                            % (path, _rev)))
            if not shown:
                out.append(Line("- (none)"))
            for j in shown:
                state = j.get("state")
                more = ["retried %d of at most %s time(s)" % (j.get("attempts", 0), limit)]
                if state == board.CLAIMED:
                    more.insert(0, "claimed by %s" % j.get("claimed_by"))
                if state == board.FAILED:
                    more.insert(0, "reason %s" % j.get("reason"))
                tier = {board.FAILED: FAILED, board.CLAIMED: CLAIMED}.get(state, OPEN_JOBS)
                out.append(Line("- %s %s %s (since %s; %s)" % (
                    j.get("id"), j.get("kind"), state, _ago(j.get("updated"), clock),
                    "; ".join(more)), tier, str(j.get("updated"))))
            lease = meta.get("lease")
            if isinstance(lease, dict):
                out.append(Line("The board's lease stands: held for %s, taken by %s, renewed "
                                "%s; %d job(s) claimed under it." % (
                                    lease.get("by"), lease.get("taken_by") or "-",
                                    _ago(lease.get("at"), clock),
                                    len(lease.get("jobs") or []))))
            else:
                out.append(Line("The board's lease: none stands."))
    except Exception as exc:  # noqa: BLE001
        out.append(Line("The board at %s could not be read: %s." % (path, _why(exc))))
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
    return [Line("The %s's restore mark stands: restored %s, from a copy of %s; not yet "
                 "reconciled (%s)." % (what, _ago(got.get("restored_at"), clock),
                                       got.get("copy_at") or "an unknown time", remedy))]


def read_launches(brief_dir: str, session) -> list:
    """The hooks' record of ``session``'s launches; [] where none stands,
    OSError or ValueError where it cannot be read."""
    where = inhand.session_dir(brief_dir, session)
    if not where:
        return []
    got = read_json(os.path.join(where, "launches.json"))
    if got is None:
        return []
    if not isinstance(got, list):
        raise ValueError("it is not a list")
    return [r for r in got if isinstance(r, dict)]


def launch_view(brief_dir: str, session, clock: Optional[str]) -> List[Line]:
    """This session's launches not yet ended."""
    title = Line(inhand.launch_title(session or ""))
    try:
        rows = read_launches(brief_dir, session)
    except Exception as exc:  # noqa: BLE001
        return [title, Line("The hooks' record of session %s's helpers could not be read: %s."
                            % (session, _why(exc)))]
    open_ = [r for r in rows if not r.get("ended")]
    if not open_:
        return [title, Line("- (none)")]
    return [title] + [Line(inhand.launch_row(r, clock), MINE, str(r.get("at")))
                      for r in open_]


def others_view(brief_dir: str, session, home: Optional[str]) -> List[Line]:
    """What other sessions left: each list one kept apart from the
    project's, and the helpers each recorded as started and not ended."""
    out: List[Line] = []
    for other in [session] + inhand.other_sessions(brief_dir, session):
        try:
            path = inhand.pointer(brief_dir, other)
            kept = (read_text(path) or "").strip() if path else ""
            if kept and os.path.isfile(kept) and not (
                    home and os.path.realpath(kept)
                    == os.path.realpath(inhand.path_of(home))):
                out.append(Line("A list session %s kept apart from the project's stands at %s."
                                % (other, kept)))
        except Exception as exc:  # noqa: BLE001
            out.append(Line("Where session %s kept its list could not be read: %s."
                            % (other, _why(exc))))
        if other == session:
            continue
        try:
            left = [e for e in read_launches(brief_dir, other) if not e.get("ended")]
        except Exception as exc:  # noqa: BLE001
            out.append(Line("The hooks' record of session %s's helpers could not be read: %s."
                            % (other, _why(exc))))
            continue
        if left:
            out.append(Line("Helpers session %s recorded as started and not ended: %s."
                            % (other, ", ".join("%s %s" % (e.get("id"), e.get("kind"))
                                                for e in left)),
                            OTHERS, max(str(e.get("at")) for e in left)))
    return out


def cut(lines: List[Line], limit: Optional[int], whole: str) -> str:
    """The lines as text within ``limit`` characters, rows left out by their
    order and the oldest first, and a line saying how many and where the
    whole is printed; the lines no order names are never left out."""
    text = lambda kept: "".join(x[0] + "\n" for x in kept)
    kept = list(lines)
    if limit is None or len(text(kept)) <= limit:
        return text(kept)
    order = sorted((i for i, x in enumerate(kept) if x[1] is not None),
                   key=lambda i: (kept[i][1], kept[i][2], i))
    gone = set()
    note = lambda n: "(%d row(s) of the board and the launches left out for length, the " \
                     "oldest first; %s prints them all)" % (n, whole)
    for i in order:
        rest = [x for j, x in enumerate(kept) if j not in gone]
        if len(text(rest)) + len(note(len(gone))) + 1 <= limit:
            break
        gone.add(i)
    rest = [x for j, x in enumerate(kept) if j not in gone]
    return text(rest) + (note(len(gone)) + "\n" if gone else "")


def view(list_path: Optional[str], session, brief_dir: Optional[str] = None,
         state_dir: Optional[str] = None, where: str = "", project: bool = False,
         others: bool = False, home: Optional[str] = None, clock: Optional[str] = None,
         limit: Optional[int] = inhand.SHOWN, absent: str = "",
         extra: Tuple[str, ...] = ()) -> str:
    """The combined view, as text: the list at ``list_path`` (None: no list
    kept), the board in ``state_dir`` (None: not read), this session's
    launches in ``brief_dir`` (None: not read) and, with ``others``, what
    other sessions left. ``absent`` is said where no list stands at
    ``list_path``, and ``extra`` lines follow the list's entries. It reads
    and never writes, and never raises."""
    lines = [Line(x) for x in inhand.head_lines(where, session or "", project)]
    try:
        got, stood = work_lines(list_path, clock)
        lines += got
        if absent and not stood:
            lines.append(Line(absent))
    except Exception as exc:  # noqa: BLE001
        lines.append(Line("The work in hand could not be read: %s." % _why(exc)))
    lines += [Line(x) for x in extra]
    if state_dir:
        lines += board_lines(state_dir, clock)
    if brief_dir:
        try:
            lines += launch_view(brief_dir, session, clock)
            if others:
                lines += others_view(brief_dir, session, home)
        except Exception as exc:  # noqa: BLE001
            lines.append(Line("The hooks' record of the helpers could not be read: %s."
                              % _why(exc)))
    return cut(lines, limit, "tools/inhand.py list $STATE")
