#!/usr/bin/env python3
"""check.py <graph.json> [--json] [--scope Q ...] [--since FILE] — run every check over a graph file.

Prints one line per finding and a summary; exits 1 if any finding is an ERROR.
Findings and aggregates only: no file contents are printed, save in `--json`,
where a `reach` finding carries the block its use stands in, so that a reader
can find the use and read it.

A graph of the whole notebook is checked whole. A graph of the tabs a
dictation touches and their ancestors — `read.py --scope` writes one, and
records its scope — is checked over those: every rule runs, and a rule that
could only be answered by a tab outside it says nothing there. `--scope`
names the questions for a graph file that does not record them. Reach up the
lineage is never excused: `scope-closed` is an ERROR where an ancestor's tab
is missing, so a partial check refuses rather than read over a gap.

A graph read without a tab the document lists is partial too, though no
scope narrowed it, and the graph file says which (`read.py` records them):
one line says so and names them, and a finding whose cause is one of them
is a WAIT that names the tab it waits on, never an ERROR. A use standing
only in a pending note waits likewise, on the run that applies the note.
What a root with no answer of record yet does not state, and what stands
beneath it unraised, is OWED. A NOTE is a standing state and no fault.
None of the three counts among the errors.

A `reach` finding is read: the readings recorded with `tools/reach.py`
(`$STATE/reach-readings.json`, found as `tools/state.py where` finds
`$STATE`, else the file `--readings` names; `--no-readings` reads none)
take a use read as the plain word off the findings, counted in the summary,
and keep one read as the defined sense an ERROR that says who read it.

`--since FILE` compares with an earlier `--json` output, saved before a
write: it prints the findings new since, each ERROR that stood before on a
line of its own, and what of the earlier is gone, and exits 1 only on a new
ERROR. A `reach` finding is compared by its key, which holds the block it
stands in; every other by its check, question and message, counted, so a
second finding alike to one that stood is new. A new `reach` finding and a
gone one of the same question, word and part are the same use re-keyed by
an edit of its block: printed `stood (re-keyed)`, counted among those that
stood, and no cause to fail; where the new outnumber the gone, the rest are
new.

Exit: 1 where an ERROR stands (with `--since`, a new one); else 3 where the
graph, read without a scope, lacks tabs the document lists, so that the
notebook was not read whole; else 0. A scoped read exits 0 as before. Where
the record cannot be told (`hypo.record`), 2.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import cli, model, readings, record, spec  # noqa: E402

cli.quiet_pipe()

#: the file the readings of `reach` uses are kept in, under `$STATE`
READINGS = readings.FILE


class View:
    """What of a check its caller is shown. By default everything, and the
    output is then as the tool alone prints it. ``finding`` tells whether a
    finding, as its dict, is shown, ``name`` whether the name of a tab is;
    what is not shown is counted in the output and never printed. The totals
    and the exit are always of every finding. The errors and warnings
    standing are left here for the caller: None where no check ran."""

    def __init__(self, finding=None, name=None):
        self._finding, self._name = finding, name
        self.errors = self.warnings = None
        self.hidden = {"findings": 0, "errors": 0, "warnings": 0}

    def of(self, findings) -> list:
        """The findings shown, the totals taken of them all."""
        self.errors = len(spec.errors(findings))
        self.warnings = len([f for f in findings if f.severity == spec.WARN])
        shown = [f for f in findings if self.sees(f.as_dict())]
        ids = {id(f) for f in shown}
        out = [f for f in findings if id(f) not in ids and f.severity != spec.READ]
        self.hidden = {"findings": len(out), "errors": len(spec.errors(out)),
                       "warnings": len([f for f in out if f.severity == spec.WARN])}
        return shown

    def sees(self, finding: dict) -> bool:
        return self._finding is None or bool(self._finding(finding))

    def names(self, names) -> list:
        return [n for n in names if self._name is None or self._name(n)]

    def listed(self, names) -> str:
        """The names shown, one after another, and how many are not."""
        shown = self.names(names)
        more = len(names) - len(shown)
        return ", ".join(shown + (["%d not named" % more] if more else []))

    def as_json(self) -> dict:
        return {} if self._finding is None else {"not_shown": self.hidden}

    def say(self) -> None:
        if self._finding is not None:
            print("not shown, of side ai or naming it: %(findings)d findings (%(errors)d errors, "
                  "%(warnings)d warnings)" % self.hidden)


def main(argv=None) -> int:
    try:
        return run_on(argv, View())
    except record.RecordFault as exc:
        return record.say(exc)


def run_on(argv, view: View) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("graph", nargs="?", help="the graph file")
    ap.add_argument("--json", action="store_true", dest="as_json",
                    help="print the findings as JSON")
    ap.add_argument("--only", action="append", metavar="CHECK",
                    help="run only this check (repeatable)")
    ap.add_argument("--list", action="store_true",
                    help="list the checks and exit")
    ap.add_argument("--scope", nargs="+", metavar="QUESTION",
                    help="the questions the graph was read for, with their "
                         "ancestors; overrides the scope the file records")
    ap.add_argument("--readings", metavar="FILE",
                    help="the readings of reach uses to apply, in place of $STATE's")
    ap.add_argument("--no-readings", action="store_true",
                    help="apply no reading of a reach use")
    ap.add_argument("--since", metavar="FILE",
                    help="an earlier --json output: print only what is new since it")
    args = ap.parse_args(argv)

    if args.list:
        for cid, severity, description in spec.catalogue():
            print("%-5s %-21s %s" % (severity, cid, description))
        return 0
    if not args.graph:
        ap.error("give a graph file, or --list")
    if args.readings and args.no_readings:
        ap.error("name a readings file, or --no-readings, and not both")
    unknown = sorted(set(args.only or ()) - {c.id for c in spec.CHECKS})
    if unknown:  # running no check would print 0 errors and read as a pass
        ap.error("no check is named %s" % ", ".join(unknown))

    earlier = None
    if args.since:
        try:
            with open(args.since, encoding="utf-8") as fh:
                earlier = json.load(fh)
            if not isinstance(earlier.get("findings"), list):
                raise ValueError("it holds no list of findings")
        except (OSError, ValueError, AttributeError) as exc:
            print("ERROR since: %s is no output of check.py --json (%s)" % (args.since, exc),
                  file=sys.stderr)
            return 1

    try:
        graph = model.load(args.graph)
    except model.ShapeError as exc:
        findings = [spec.Finding("shape", spec.ERROR, None, p) for p in exc.problems]
        _report(findings, args.as_json, args.graph, 0, view=view)
        return 1

    found, whence = {}, ""
    if not args.no_readings:
        try:
            found, whence = load_readings(args.readings)
        except ValueError as exc:
            print("ERROR readings: %s" % exc, file=sys.stderr)
            return 1

    if args.scope:
        graph.scope = list(args.scope)
    findings = spec.run(graph, only=args.only, readings=found)
    if earlier is not None:
        return _since(findings, earlier, args.as_json, args.graph, graph, view)
    _report(findings, args.as_json, args.graph, len(graph.questions), graph.scope,
            graph, whence, view=view)
    return 1 if spec.errors(findings) else _short(graph)


#: the exit where no ERROR stands and the notebook was not read whole
SHORT = 3


def _short(graph) -> int:
    """3 where a graph read without a scope lacks tabs the document lists."""
    return SHORT if graph.unread and not graph.scope else 0


def readings_path() -> str:
    """`$STATE/reach-readings.json`, where a `$STATE` is found; else ''."""
    from hypo import brief, state
    root = brief.project_root(os.getcwd(), os.environ)
    if not root:
        return ""
    try:
        return os.path.join(state.where(root, os.environ), READINGS)
    except (state.Refused, OSError, ValueError):
        return ""


def load_readings(path=None):
    """The readings by key, and the file they came from ('' where none was
    read). A file named and not readable is refused; `$STATE`'s, where none
    stands, is no reading at all. `$STATE`'s are read where the record keeps
    them (`readings.load`): its file, or the store; any other file named is
    read as the file it is."""
    own = readings_path()
    if not path or (own and os.path.realpath(path) == os.path.realpath(own)
                    and readings.kept(own)):
        rows = readings.load(own) if own else []
        if not rows and not (own and os.path.exists(own)):
            return {}, ""
        return {row["key"]: row for row in rows}, own
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        rows = data["readings"]
        return {row["key"]: row for row in rows}, path
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("%s cannot be read as readings (%s)" % (path, exc))


def _same(f: dict) -> tuple:
    """What a finding is compared by: a `reach` finding by its key, which
    holds the block it stands in; every other by check, question and
    message."""
    if f.get("check") == "reach" and f.get("key"):
        return ("reach", f.get("key"))
    return (f.get("check"), f.get("question"), f.get("message"))


def _match(ours: list, theirs: list):
    """``ours`` parted into those matched in ``theirs`` and those not,
    counted: two alike are matched only by two alike."""
    left: dict = {}
    for f in theirs:
        left[f] = left.get(f, 0) + 1
    hit, miss = [], []
    for i, f in enumerate(ours):
        if left.get(f, 0):
            left[f] -= 1
            hit.append(i)
        else:
            miss.append(i)
    return hit, miss


def _since(findings, earlier: dict, as_json: bool, path: str, graph, view: View) -> int:
    seen = {id(f) for f in view.of(findings)}
    shown = [f for f in findings if f.severity != spec.READ]
    before = [_same(f) for f in earlier.get("findings", [])]
    now = [_same(f.as_dict()) for f in shown]
    hit, miss = _match(now, before)
    stood = [shown[i] for i in hit]
    new = [shown[i] for i in miss]
    _, lost = _match(before, now)
    gone = [earlier["findings"][i] for i in lost]
    # a use whose block was edited is re-keyed: a new reach finding and a
    # gone one of the same question, word as matched and part are one use,
    # paired one to one; where the new outnumber the gone, the rest are new
    rekeyed = []
    for f in list(new):
        if f.check != "reach" or not f.detail:
            continue
        mine = (f.question, f.detail.get("word"), f.detail.get("part"))
        twin = next((g for g in gone if g.get("check") == "reach"
                     and (g.get("question"), g.get("word"), g.get("part")) == mine), None)
        if twin is not None:
            gone.remove(twin)
            new.remove(f)
            rekeyed.append(f)
    stood += rekeyed
    stood_errors = [f for f in stood if f.severity == spec.ERROR]
    new_errors = [f for f in new if f.severity == spec.ERROR]
    names = [u.name for u in graph.unread]
    if as_json:
        print(json.dumps({
            "graph": os.path.basename(path),
            "unread": view.names(names),
            "new": [f.as_dict() for f in new if id(f) in seen],
            "new_errors": len(new_errors),
            "stood": len(stood),
            "stood_errors": [f.as_dict() for f in stood_errors if id(f) in seen],
            "rekeyed": [f.as_dict() for f in rekeyed if id(f) in seen],
            "gone": [f for f in gone if view.sees(f)],
            **view.as_json(),
        }, indent=2, ensure_ascii=False))
    else:
        if graph.unread:
            print(_partial(graph, view))
        for finding in new:
            if id(finding) in seen:
                print(finding.line())
        for finding in stood_errors:
            if id(finding) in seen:
                print(("stood (re-keyed) " if any(finding is r for r in rekeyed) else "stood ") + finding.line())
        for f in [f for f in gone if view.sees(f)]:
            print("gone  %-21s %-14s %s" % (f.get("check"), f.get("question") or "-",
                                            f.get("message")))
        print("%s since the earlier check: %d new (%d errors), %d stood before (%d errors), "
              "%d gone" % (os.path.basename(path), len(new), len(new_errors), len(stood),
                           len(stood_errors), len(gone)))
        view.say()
    return 1 if new_errors else _short(graph)


def _partial(graph, view: View) -> str:
    names = [u.name for u in graph.unread]
    said = view.listed(names)
    if graph.scope:
        return "partial: scoped, and %d tab(s) the document lists were not read: %s" % (
            len(names), said)
    return ("partial: the notebook was not read whole; %d tab(s) the document lists were "
            "not read: %s" % (len(names), said))


def _report(findings, as_json: bool, path: str, questions: int,
            scope=(), graph=None, whence: str = "", *, view: View) -> None:
    shown = view.of(findings)
    errors = [f for f in findings if f.severity == spec.ERROR]
    warns = [f for f in findings if f.severity == spec.WARN]
    below = {sev: [f for f in findings if f.severity == sev] for sev in spec.BELOW}
    ordinary = [f for f in findings if f.severity == spec.READ]
    unread = [u.name for u in graph.unread] if graph is not None else []
    if as_json:
        print(json.dumps({
            "graph": os.path.basename(path),
            "questions": questions,
            "read": view.names([q.id for q in graph.questions]) if graph is not None else [],
            "scope": view.names(scope),
            "unread": view.names(unread),
            "errors": len(errors),
            "warnings": len(warns),
            "waiting": len(below[spec.WAIT]),
            "owed": len(below[spec.OWED]),
            "notes": len(below[spec.NOTE]),
            "read_as_ordinary": len(ordinary),
            "readings": whence,
            "findings": [f.as_dict() for f in shown if f.severity != spec.READ],
            **view.as_json(),
        }, indent=2, ensure_ascii=False))
        return
    if unread:
        print(_partial(graph, view))
    for finding in shown:
        if finding.severity != spec.READ:
            print(finding.line())
    scoped = (" (scoped to %s and their ancestors)" % view.listed(scope)
              if scope else "")
    more = "".join(", %d %s" % (len(below[sev]), name)
                   for sev, name in ((spec.WAIT, "waiting"), (spec.OWED, "owed"),
                                     (spec.NOTE, "notes")) if below[sev])
    if ordinary:
        more += ", %d reach uses read as ordinary (%s)" % (len(ordinary), whence)
    print("%s: %d questions%s, %d errors, %d warnings%s" % (
        os.path.basename(path), questions, scoped, len(errors), len(warns), more))
    view.say()


if __name__ == "__main__":
    sys.exit(main())
