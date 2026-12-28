#!/usr/bin/env python3
"""reach.py add|unread|take|list|prune — the readings of words out of reach, kept in $STATE.

    reach.py add --graph GRAPH --key KEY --verdict ordinary|term --by WHO --reason R
                 [--at T] [--file F]
        Record the reading of one use: KEY is the key `check.py --json`
        printed on a `reach` finding of GRAPH, and must be one of its
        findings. A reading of the same use made before is replaced, and
        said.
    reach.py unread GRAPH -o FILE [--file F]
        Write the file a reader is handed: a JSON list of the uses of GRAPH
        no reading covers, each with its key, question, word, `where` (the
        part), the block's hash and text, and each tab fixing the word's
        sense with its definition's text. Nothing is written by hand.
    reach.py take READINGS --graph GRAPH --by WHO [--at T] [--file F]
        Record every reading of a file a reader wrote, the handed list with
        `verdict` and `reason` added to each item: each is resolved to one
        finding of GRAPH by its `key`, else by its `hash` with `question` and
        `word`, else by `question`, `word` and `where` where those name one.
        All or nothing: where any item names no finding or more than one,
        or carries no verdict (exactly `ordinary` or `term`) or reason,
        nothing is recorded and every such item is said.
    reach.py list [--graph GRAPH] [--file F]
        Each reading, one line: its verdict, who read it and when, the use,
        and with GRAPH whether the use stands, is gone or is on a tab the
        graph does not hold; then each use of GRAPH no reading covers.
    reach.py prune --graph GRAPH [--file F]
        Take off every reading whose use no longer stands on a tab GRAPH
        holds, and print each; a reading of a tab GRAPH does not hold is
        kept. Nothing is pruned but on this request.

The file is `$STATE/reach-readings.json`, found as `tools/state.py where`
finds `$STATE`, else the one `--file` names; it is written only here, whole,
under its lock. `check.py` reads it by default. `--at` defaults to the
clock, as an ISO 8601 UTC time. Whether a use is the defined sense or the
plain word is the reader's reading, and nothing here reads it. Exit 1 on a
refusal, one `REFUSED:` line each.
Where the record is the store and it holds this project's readings, the same
is read and written as a row of the store and no file is; run it there as
`principal reach …`. A write another write came before is made again on what
is read anew, three times in all, then exits 3; a record that cannot be told
is one `RECORD-FAULT` line and exit 2.

Where the record is the store and the readings are still a file, since the
import found none of this project to take, the forms below that name no graph
run all the same, on the store's graph, and the readings stay in that file,
which `principal check` reads too. So it is only where the project's notebook
is the one the store took over; a graph that is named is read as at the files.

There the graph is the store's own, the one `principal check` reads (every
side, withdrawn nodes left out, so the uses are those the check prints), and
no graph is named: where the store holds the readings, `--graph`, or a graph
as a word, is `USAGE` and exit 64.
A reading of a use the check has stands, always. One it has not stands too
where only a withdrawal took its use away: it holds again if the node does.

    principal reach unread -o FILE
    principal reach take READINGS --by WHO
    principal reach add --key KEY --verdict ordinary|term --by WHO --reason R
    principal reach list
    principal reach prune

The principal's own terminal is shown every use. Any other kind is shown those
`principal check` shows it: the rest is a number, a key of one of them is a key
of no finding, and `prune` leaves its reading as it is. The private export the
graph is read from is gone before anything is printed or written.
"""

from __future__ import annotations

import argparse
import contextlib
import itertools
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, model, readings, record, spec  # noqa: E402
from store import roles  # noqa: E402

cli.quiet_pipe()


def _file(args) -> str:
    if args.file:
        return args.file
    return readings.where_default(brief.project_root(os.getcwd(), os.environ), os.environ)


def _graph(path: str):
    graph = cli.load_graph(path)
    if graph is None:
        raise readings.Refused("the graph %s cannot be read" % path)
    return graph


def _use(f: spec.Finding) -> str:
    return "%s %r in %s (%s)" % (f.question, f.detail["word"], f.detail["part"],
                                f.detail["key"])


def _refused(what) -> int:
    print("REFUSED: %s" % what, file=sys.stderr)
    return 1


# ---------------------------------------------------------------- at the store

class _StoreParser(argparse.ArgumentParser):
    """Words it does not take are one USAGE line and exit 64, as `principal`'s own are."""

    def error(self, message):
        self.exit(64, "USAGE: %s: %s\n" % (self.prog, message))


class Own:
    """The uses out of reach in the store's own graph, the one `principal check` reads, and which of them the one who
    asks is shown: all at the principal's own terminal, else those `checkcmd.Shown` shows, as in the check. `whole` is
    that graph with the withdrawn nodes kept: a reading of a use that is in it alone is not gone (`standing`)."""

    MANY = 10  # withdrawn nodes that fix one word, past which a reading of it is kept with no key made

    def __init__(self):
        from store import checkcmd, transfer
        actor = roles.resolve_actor()
        if actor.kind is None:
            raise readings.Refused("the record is in the store, which takes no write from a call with no kind: "
                                   "run it as `principal reach …`")
        roles.require_command(actor, "reach")
        self.shown = None
        try:
            made = checkcmd._Made(None, True)
            with checkcmd._export(None, made.write) as path:
                whole = path + ".whole"
                transfer.write_private(whole, made.whole)
                self.whole = self._load(whole)  # first: a node the check leaves out as unreadable is a refusal here
                self.graph = self._load(path)
            if not (actor.terminal and actor.kind == "principal"):
                self.shown = checkcmd.Shown(made.G, made.sides, made.whole)
        except checkcmd.Stopped as exc:
            sys.exit(128 + exc.signum)
        except OSError as exc:  # its own words name the export
            raise roles.StoreFail("the store's graph cannot be read (%s)" % (exc.strerror or "a fault of the files"))
        except sqlite3.Error as exc:
            raise roles.StoreFail("the store cannot be read: %s" % exc)
        self.found, self.hidden = self._parted(self.graph)
        self._found = {f.detail["key"]: self._use(f.question, f.detail["word"], f.detail["part"]) for f in self.found}
        shown, hidden = self._parted(self.whole)
        self._once = shown + hidden  # the uses with the withdrawn nodes kept
        # a use the check no longer has may have been a hidden one: its reading stays hidden
        hidden = self.hidden + [f for f in hidden if f.detail["key"] not in self._found]
        self._keys = {f.detail["key"] for f in hidden}
        self._uses = {self._use(f.question, f.detail["word"], f.detail["part"]) for f in hidden}

    def _parted(self, graph):
        """(the uses of the graph that are shown, those that are not)."""
        found, hidden = [], []
        for f in readings.uses(graph):
            (found if self.shown is None or self.shown.finding(f.as_dict()) else hidden).append(f)
        return found, hidden

    @staticmethod
    def _load(path):
        try:
            return model.load(path)
        except model.ShapeError as exc:  # its problems can name any side's nodes
            raise readings.Refused("the store's graph has %d problem(s) of shape; `principal check` says them"
                                   % len(exc.problems)) from None

    @staticmethod
    def _use(question, word, part):
        return str(question), str(word).lower(), str(part)

    def sees(self, row: dict) -> bool:
        """Whether a reading is shown: its question is on a side that is, it names nothing of another, and it is of a
        finding that is shown, or no finding that is hidden is of its use, though the key be an earlier one."""
        if self.shown is None:
            return True
        if not isinstance(row.get("question"), str) or not self.shown.finding(row):
            return False
        use = self._use(row["question"], row.get("word"), row.get("part"))
        return self._found.get(row.get("key")) == use or (row.get("key") not in self._keys and use not in self._uses)

    def standing(self, rows) -> dict:
        """`readings.standing`, by the check's own keys first: a reading the check goes by is never gone. One it does
        not go by is gone only where its use would not be back were withdrawn nodes held again."""
        state = readings.standing(self.whole, rows)
        now = {f.detail["key"] for f in self.found + self.hidden}
        for r in rows:
            if state[r["key"]] == "gone" and (r["key"] in now or self._withdrawn(r)):
                state[r["key"]] = "stands"
        return state

    def _withdrawn(self, row) -> bool:
        """Whether the reading is of a use as it was before a withdrawal: its key is that of the live nodes fixing the
        word with some of the withdrawn ones, since not all of them need have been withdrawn at once, or with none,
        where the node that uses it was withdrawn after."""
        live = {q.id for q in self.graph.questions}
        for f in self._once:
            d = f.detail
            of = (f.question, d["word"], d["part"], d["hash"])
            if of != tuple(row.get(k) for k in ("question", "word", "part", "hash")):
                continue
            away = [s["tab"] for s in d["senses"] if s["tab"] not in live]
            if len(away) > self.MANY:
                return True
            for n in range(len(away) + 1):
                for some in itertools.combinations(away, n):
                    if row["key"] == spec.reading_key(*of, [s for s in d["senses"]
                                                            if s["tab"] in live or s["tab"] in some]):
                        return True
        return False

    def by_key(self, key: str) -> spec.Finding:
        """`readings.by_key` over the uses shown: a hidden one's key is no finding's."""
        for f in self.found:
            if f.detail["key"] == key:
                return f
        raise readings.Refused("no reach finding of the graph has the key %s" % key)

    def resolve(self, wanted):
        """`readings.resolve` over the uses shown: a hidden one is not among those an item names."""
        out, problems = [], []
        for i, row in enumerate(wanted):
            if not isinstance(row, dict):
                problems.append("item %d is not an object" % (i + 1))
                continue
            q, word, where, key, digest = (str(row.get(k) or "") for k in
                                           ("question", "word", "where", "key", "hash"))
            of = [f for f in self.found if f.question == q and f.detail["word"].lower() == word.lower()]
            if key:
                match = [f for f in self.found if f.detail["key"] == key]
                how = "the key %s" % key
            elif digest:
                match = [f for f in of if f.detail["hash"] == digest]
                how = "the hash %s with %s, %r" % (digest, q, word)
            else:
                match = [f for f in of if not where or f.detail["part"] == where]
                how = "%s, %r, %r" % (q, word, where)
            if len(match) != 1:
                problems.append("item %d (%s) names %d reach findings, and must name one" % (i + 1, how, len(match)))
                continue
            out.append((match[0], row))
        return out, problems

    def unread(self, rows):
        """(the uses shown that no reading covers, how many more are not shown)."""
        keys = {r.get("key") for r in rows}
        return ([f for f in self.found if f.detail["key"] not in keys],
                sum(1 for f in self.hidden if f.detail["key"] not in keys))

    def said(self, line: str) -> str:
        """A line of `readings.add`. That a reading was replaced says who had read it, in whatever words they put."""
        if self.shown is None or self.shown.finding({"message": line}):
            return line
        return "replaced: an earlier reading of the same use"

    def prune(self, path: str):
        """(the readings that are `gone`, taken off, but none that is not shown; how many of those are left)."""
        gone, left = [], []

        def make(held):
            # the graph as it is after the rows were read: a use that came since the first look may have been read already
            now = type(self)() if held else self
            state = now.standing(held)
            left[:] = [r for r in held if not now.sees(r)]
            gone[:] = [r for r in held if state.get(r.get("key")) == "gone" and now.sees(r)]
            return [r for r in held if not any(r is g for g in gone)] if gone else None
        readings._change(path, make)
        return gone, len(left)


def _at_store(argv) -> bool:
    """Whether the store keeps the readings asked for. The option that names their file is read first, by itself:
    which words the tool takes turns on it. RecordFault or Refused where it cannot be told."""
    if record.which() == record.FILES:
        return False
    ap = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    ap.add_argument("--file")
    try:
        args = ap.parse_known_args(argv)[0]
    except argparse.ArgumentError:
        args = argparse.Namespace(file=None)
    return readings.kept(_file(args))


def _names_graph(argv) -> bool:
    """Whether the words are a whole call in the forms of the files, with its graph."""
    with open(os.devnull, "w", encoding="utf-8") as null, contextlib.redirect_stdout(null), \
            contextlib.redirect_stderr(null):
        try:
            return _parser().parse_args(argv).graph is not None
        except SystemExit:
            return False


def _own_graph(argv) -> bool:
    """Whether a call at the store, whose readings are this project's file, is over the store's own graph: it names no
    graph and no file, and the project's notebook is the one the store took over. Where that is not so, or is not
    said, a graph is to be named, as at the files."""
    flag = record.read()
    if flag.record != record.STORE or not flag.frozen or any(a.startswith("--f") for a in argv) or _names_graph(argv):
        return False
    root = brief.project_root(os.getcwd(), os.environ)
    path = os.path.join(root, ".principal", "notebook.json") if root else ""
    return os.path.lexists(path) and record.document_id(record.key_says(path).get("artifact")) == flag.frozen


def _parser(store: bool = False) -> argparse.ArgumentParser:
    ap = (_StoreParser(prog="principal reach", description=__doc__.splitlines()[0]) if store
          else argparse.ArgumentParser(description=__doc__.splitlines()[0]))
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("add")
    if not store:
        p.add_argument("--graph", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--verdict", required=True, choices=spec.VERDICTS)
    p.add_argument("--by", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--at")
    p.add_argument("--file")
    p = sub.add_parser("take")
    p.add_argument("source")
    if not store:
        p.add_argument("--graph", required=True)
    p.add_argument("--by", required=True)
    p.add_argument("--at")
    p.add_argument("--file")
    p = sub.add_parser("unread")
    if not store:
        p.add_argument("graph")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--file")
    p = sub.add_parser("list")
    if not store:
        p.add_argument("--graph")
    p.add_argument("--file")
    p = sub.add_parser("prune")
    if not store:
        p.add_argument("--graph", required=True)
    p.add_argument("--file")
    return ap


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        store = _at_store(argv) or _own_graph(argv)
    except (record.RecordFault, readings.Refused, OSError) as exc:  # OSError: the directory it runs in is gone
        if {"-h", "--help"} & set(argv):
            _parser(True).parse_args(argv)
        return record.say(exc) if isinstance(exc, record.RecordFault) else _refused(exc)
    args = _parser(store).parse_args(argv)
    try:
        path = _file(args)
        own = Own() if store else None
        if args.mode == "add":
            found = own.by_key(args.key) if own else readings.by_key(_graph(args.graph), args.key)
            row = readings.entry(found, args.verdict, args.by, args.reason,
                                 args.at or readings.now())
            for line in readings.add(path, [row]):
                print(own.said(line) if own else line)
            return 0
        if args.mode == "take":
            wanted = readings.read_file(args.source)
            found, problems = (own.resolve(wanted) if own
                               else readings.resolve(_graph(args.graph), wanted))
            rows = []
            at = args.at or readings.now()
            for f, item in found:
                try:
                    rows.append(readings.entry(f, str(item.get("verdict") or ""), args.by,
                                               str(item.get("reason") or ""), at))
                except readings.Refused as exc:
                    problems.append("%s: %s" % (_use(f), exc))
            if problems:
                for problem in problems:
                    print("REFUSED: %s" % problem, file=sys.stderr)
                print("REFUSED: nothing recorded", file=sys.stderr)
                return 1
            for line in readings.add(path, rows):
                print(own.said(line) if own else line)
            return 0
        rows = readings.load(path)
        if args.mode == "unread":
            found, hidden = (own.unread(rows) if own
                             else (readings.unread_uses(_graph(args.graph), rows), 0))
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(readings.handed(found), fh, indent=1, ensure_ascii=False)
                fh.write("\n")
            print("%d use(s) not yet read -> %s" % (len(found), args.out))
            if hidden:
                print("%d more not shown" % hidden)
            return 0
        if args.mode == "list":
            graph = own.whole if own else _graph(args.graph) if args.graph else None
            state = own.standing(rows) if own else readings.standing(graph, rows) if graph is not None else {}
            told = [r for r in rows if own.sees(r)] if own else rows
            for r in told:
                print("%-8s %s %r in %s, by %s at %s%s: %s" % (
                    r.get("verdict"), r.get("question"), r.get("word"), r.get("part"),
                    r.get("by"), r.get("at"),
                    " [%s]" % state[r.get("key")] if r.get("key") in state else "",
                    r.get("reason")))
            if graph is not None:
                found, hidden = own.unread(rows) if own else (readings.unread_uses(graph, rows), 0)
                for f in found:
                    print("unread   %s" % _use(f))
                hidden += len(rows) - len(told)
                if hidden:
                    print("%d more not shown" % hidden)
            return 0
        gone, hidden = own.prune(path) if own else (readings.prune(path, _graph(args.graph)), 0)
        for r in gone:
            print("pruned: %s %r in %s, read %s by %s at %s" % (
                r.get("question"), r.get("word"), r.get("part"), r.get("verdict"),
                r.get("by"), r.get("at")))
        print("%d reading(s) pruned from %s" % (len(gone), path))
        if hidden:
            print("%d reading(s) not shown, left as they are" % hidden)
        return 0
    except record.RecordFault as exc:
        return record.say(exc)
    except roles.Stale as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return exc.code
    except (readings.Refused, roles.Refused, OSError) as exc:
        return _refused(exc)
    except roles.StoreFail as exc:
        print("%s: %s" % (exc.word, exc), file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
