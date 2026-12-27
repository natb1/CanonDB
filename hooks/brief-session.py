#!/usr/bin/env python3
"""The session's brief, put in context by the harness at its start, at a
resume and after a compaction.

A SessionStart hook (sources `startup`, `resume`, `clear` and `compact`), installed
by the plugin. It prints, as plain text the harness adds to the session's
context, what `tools/brief.py install` last wrote into the brief's directory
(`briefing.py` says where): one line of staleness, then the standing brief
and the neighbourhood of the line in hand. The harness keeps at most 10,000
characters of one hook's output in context (over that, it keeps a path and
a preview), so the text is cut at line
boundaries into parts of at most `PART` characters and `hooks.json` runs
this hook once for each, `brief-session.py 1` to `brief-session.py 4`, each
printing its own part under a line saying which it is; a part past the last
prints nothing. Run as `brief-session.py inhand`, it prints the combined
view of the work in hand (`hypo/combined.py`), as `tools/inhand.py list`
does: the list kept in the project's state directory, `$STATE`
(`tools/state.py`, `tools/inhand.py`), every entry with the session that
added it, so that a new session sees what the one before left in hand, then
the schedule and the timed jobs; the board's jobs not done, read from
`$STATE/board.json` without its lock, a standing lease (never its token)
and a standing restore mark; and the helpers the hooks recorded as started
by this session, by the session's id the harness gives it, and not yet
ended, each with its age, and those another session started and did not
see end; and, where a sitting is open, which steps of its opening are done
and the next (`tools/progress.py status`), after all of that and within a
bound of its own, so that it pushes nothing of the view out. It
reads these stores and writes none of them; one it cannot read
is said in one line and the rest printed, and where the whole runs past
what it prints, rows of the board and of the launches are left out, the
oldest first, never an entry of the list. Where no state directory is
recorded for the project, it prints the list this session kept before in
its own scratch, where one is recorded, and no board, and says that none is
set; where a list any session kept stands apart from the project's, it
records where.
At a start or a resume, never a clear or a compaction, it also records when
the session started, from which plugin root and, for a checkout, its HEAD
then (`record_start`), the one file it writes, for `tools/reload.py check`.
Where the state is served from a root whose required mount is absent, it
reads nothing and says so.
It prints a record and never an instruction.

Staleness. The stamp of each part written is held against the graph copied
beside it, and that copy against the graph it was made from: a graph that
has moved since is said in one line, with the command that makes the brief
again, and where that file is gone the line says freshness cannot be told.
The time it was made is shown with its age. A hook cannot read the notebook, so a
move made by another session is seen at the next fetch and not before.

Fail open, in one line: where the project names no notebook nothing is
printed; where the brief's directory holds no brief, that is said, and
nothing else. The hook decides nothing and never blocks.

Once the record is the store (`tools/hypo/record.py`) the hook prints
nothing at all, the store's own hooks giving the view; the start is still
recorded. Where it cannot be told which the record is, the first part and
the work in hand each print that fault in one line, and nothing else.
"""

from __future__ import annotations

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

#: what one part holds at most, under the harness's 10,000-character cap
PART = 9500
#: how many parts `hooks.json` runs
PARTS = 4


def _briefing():
    spec = importlib.util.spec_from_file_location("principal_briefing",
                                                  os.path.join(HERE, "briefing.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def split(words: str, size: int = PART) -> list:
    """``words`` in parts of at most ``size`` characters, cut at line ends."""
    parts, current = [], ""
    for line in words.splitlines(keepends=True):
        while len(line) > size:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:size])
            line = line[size:]
        if len(current) + len(line) > size:
            parts.append(current)
            current = ""
        current += line
    if current:
        parts.append(current)
    return parts


def status(b, directory: str) -> str:
    brief = b.brief
    made = b.source(directory)
    copy = os.path.join(directory, brief.FILES["graph"])
    if not os.path.isfile(copy):
        return "No brief is installed for this project: run tools/brief.py install over the opening's graph."
    digest = brief.fingerprint(copy)
    stale = []
    for name in ("standing", "neighbourhood"):
        found = brief.stale(b.read(os.path.join(directory, brief.FILES[name])), digest)
        stale += ["%s: %s" % (name, f) for f in found]
    origin = made.get("graph")
    made_at = made.get("at") or "an unstated time"
    from hypo import inhand
    old = inhand.age(made.get("at")) if made.get("at") else "age unknown"
    if stale:
        return ("The brief is stale (%s); run tools/brief.py install again over the graph as "
                "it now stands." % "; ".join(stale))
    if not (isinstance(origin, str) and os.path.isfile(origin)):
        return ("Whether the brief is fresh cannot be told: the graph it was made from is no "
                "longer on disk. It was made at %s (%s ago) for the line %s; install it again "
                "over the opening's graph." % (made_at, old, " ".join(made.get("line") or [])
                                               or "-"))
    if brief.fingerprint(origin) != digest:
        return ("The brief is stale (the graph at %s has changed since it was made); run "
                "tools/brief.py install again over the graph as it now stands." % origin)
    return ("The brief matches the graph it was made from (%s), made at %s (%s ago) for the "
            "line %s; a move of the notebook since the last fetch is not seen here."
            % (origin, made_at, old, " ".join(made.get("line") or []) or "-"))


def whole(b, directory: str) -> str:
    brief = b.brief
    words = [status(b, directory), ""]
    for name in ("standing", "neighbourhood"):
        text = b.read(os.path.join(directory, brief.FILES[name]))
        if text:
            words.append(text)
    return "\n".join(words)


def inhand_words(b, directory: str, session, root=None) -> str:
    """A record, never an instruction: the combined view
    (`hypo.combined`), the project's work in hand kept in its state
    directory, the board's jobs not done, a standing lease and restore mark,
    the helpers the hooks recorded as started and not yet ended, this
    session's and the others', and any list a session kept apart from the
    project's. Where no state directory is recorded, this session's own list
    kept before in its scratch, and no board. Each store that cannot be read
    is said in one line, and the rest is printed all the same."""
    from hypo import combined, inhand, state
    down = state.served_down(state.served_or_none(os.environ))
    if down:
        return "The work in hand is not read: %s.\n" % down
    recorded = state.recorded(root, os.environ) if root else None
    home = state.find(root, os.environ) if root else None
    opening = opening_words(root, session)
    if recorded and not home:
        return ("The state directory recorded for this project, %s, is gone.\n" % recorded
                + combined.cut(combined.others_view(directory, session, None), inhand.SHOWN,
                               "tools/inhand.py list $STATE") + opening)
    if home:
        where = inhand.path_of(home)
        return combined.view(where, session, directory, home, where, project=True,
                             others=True, home=home,
                             absent="No work in hand is kept in %s yet." % home) + opening
    path = inhand.pointer(directory, session)
    if not path:
        return ("No session's id was given and no state directory is recorded for this "
                "project, so no work in hand can be shown.\n")
    try:
        kept = (combined.read_text(path) or "").strip()
    except Exception as exc:  # noqa: BLE001 - a store not read is said, never raised
        kept = ""
        said = "Where this session kept its list could not be read: %s." % exc
    else:
        said = ""
    standing = bool(kept) and os.path.isfile(kept)
    extra = [said] if said else []
    if kept and not standing:
        extra.append("Its list was last kept at %s, which is gone." % kept)
    elif not kept and not said:
        extra.append("The session has kept no list of its own.")
    extra.append("No state directory is recorded for this project.")
    return combined.view(kept if standing else None, session, directory,
                         where=kept if standing else "", extra=tuple(extra)) + opening


def opening_words(root, session) -> str:
    """Where a sitting is open, its opening's progress as `tools/progress.py
    status` prints it (`hypo.progress`), a record and never an instruction,
    after the combined view and within `progress.SHOWN` characters of its
    own, so that it pushes no row of the board or the launches out; nothing
    where none is open, and one line where it cannot be read."""
    from hypo import combined, progress
    if not root:
        return ""
    try:
        got = progress.open_sitting(root, os.environ)
    except progress.Refused:
        return ""
    try:
        data, other = progress.load(got["scratch"], got["id"])
        return progress.bounded(progress.status(data, session,
                                                progress.path_of(got["scratch"]), other))
    except Exception as exc:  # noqa: BLE001 - a store not read is said, never raised
        return ("The opening's progress of sitting %s could not be read: %s; tools/progress.py "
                "aside sets it aside, so that a new record can start.\n"
                % (combined.clean(got.get("id")), combined.clean(exc)))


#: the sources at which a session loads its plugin afresh: a new process,
#: started or resumed; a clear and a compaction are the same process, and
#: are not counted
LOADS = ("startup", "resume")


def record_start(b, directory: str, call) -> bool:
    """At a start or a resume (never a clear or a compaction), record when
    this session started, from which plugin root, and, where that root is a
    checkout, the commit of its HEAD then, `sessions/<id>/started.json` in
    the brief's directory, which `tools/reload.py check` reads as the commit
    the session loaded. Never raises."""
    try:
        from hypo import atomic, inhand, reload
        if call.get("source") not in LOADS:
            return False
        where = inhand.session_dir(directory, call.get("session_id"))
        if not where:
            return False
        inhand._private(where)
        root = os.path.realpath(b.ROOT)
        made = {"at": inhand.now(), "source": call["source"], "root": root}
        # one call of git, a few seconds at most: a start is never held for it,
        # and a failure writes the record without a head
        head = reload.head_of(root, reload.HOOK_TIMEOUT)
        if head:
            made["head"] = head
        atomic.write_json(os.path.join(where, reload.STARTED), made)
        return True
    except Exception:  # noqa: BLE001 - a record not made is no reason to fail a start
        return False


def speaking(b, call) -> bool:
    """Whether the hook fires in the speaking session's own turn: an input
    that parsed, with no agent id, whose agent type (where the session was
    started as one) is given all."""
    if not isinstance(call, dict) or not call:
        return False
    if call.get("agent_id"):
        return False
    return b.side_for(call.get("agent_type"), call.get("cwd"), os.environ) == "all"


def main(argv) -> int:
    which = argv[1] if len(argv) > 1 else "1"
    try:
        raw = sys.stdin.buffer.read()
    except (OSError, ValueError):
        raw = b""
    try:
        b = _briefing()
        call = b.call(raw)
        if not isinstance(call, dict):
            return 0
        # PRINCIPAL_CONFIG_DIR: said once, in the first part, to the speaking
        # session; set and not honoured, nothing is read or written
        note, refused = b.config_note(os.environ)
        if note and which == "1" and speaking(b, call):
            sys.stdout.write(note + "\n")
        if refused:
            return 0
        root, directory = b.where(call.get("cwd") or os.getcwd(), os.environ)
        if not root:
            return 0
        # only the speaking session's own turn is given the brief or the
        # work in hand: never a helper (an agent id), never a kind the
        # allow-list gives less than all, never a call that cannot tell
        if not speaking(b, call):
            return 0
        from hypo import record
        try:
            return given(b, record, which, call, root, directory)
        except record.RecordFault as exc:
            # from the flag, or from a state tool that asked it: said plainly
            if which in ("1", "inhand"):
                print(" ".join(str(exc).split()))
            return 0
    except Exception as exc:  # pragma: no cover - fail open, in one line
        print("The brief could not be loaded: %s" % type(exc).__name__)
    return 0


def given(b, record, which: str, call, root, directory) -> int:
    """What the speaking session is given; a RecordFault goes to `main`."""
    if which == "inhand" and directory:
        record_start(b, directory, call)
    if record.at_store():
        return 0
    if not directory:
        if which == "1":
            print("No brief can be kept for this project: its directory would stand in a checkout.")
        return 0
    if which == "inhand":
        sys.stdout.write(inhand_words(b, directory, call.get("session_id"), root))
        return 0
    _, directory = b.reading(call.get("cwd") or os.getcwd(), os.environ)
    if not directory:
        return 0
    n = int(which)
    parts = split(whole(b, directory), PART - 120)
    if n > len(parts):
        return 0
    head = "(The brief, part %d of %d, from %s.)\n" % (n, len(parts), directory)
    if n == PARTS and len(parts) > PARTS:
        rest = "\n(The brief runs past what is loaded here; the rest is in %s.)\n" % directory
        sys.stdout.write(head + parts[n - 1][:PART - len(head) - len(rest)] + rest)
        return 0
    sys.stdout.write(head + parts[n - 1])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
