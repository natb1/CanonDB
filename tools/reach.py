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
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, readings, record, spec  # noqa: E402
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


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("add")
    p.add_argument("--graph", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--verdict", required=True, choices=spec.VERDICTS)
    p.add_argument("--by", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--at")
    p.add_argument("--file")
    p = sub.add_parser("take")
    p.add_argument("source")
    p.add_argument("--graph", required=True)
    p.add_argument("--by", required=True)
    p.add_argument("--at")
    p.add_argument("--file")
    p = sub.add_parser("unread")
    p.add_argument("graph")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--file")
    p = sub.add_parser("list")
    p.add_argument("--graph")
    p.add_argument("--file")
    p = sub.add_parser("prune")
    p.add_argument("--graph", required=True)
    p.add_argument("--file")
    args = ap.parse_args(argv)
    try:
        path = _file(args)
        if args.mode == "add":
            found = readings.by_key(_graph(args.graph), args.key)
            row = readings.entry(found, args.verdict, args.by, args.reason,
                                 args.at or readings.now())
            for line in readings.add(path, [row]):
                print(line)
            return 0
        if args.mode == "take":
            wanted = readings.read_file(args.source)
            found, problems = readings.resolve(_graph(args.graph), wanted)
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
                print(line)
            return 0
        rows = readings.load(path)
        if args.mode == "unread":
            found = readings.unread_uses(_graph(args.graph), rows)
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(readings.handed(found), fh, indent=1, ensure_ascii=False)
                fh.write("\n")
            print("%d use(s) not yet read -> %s" % (len(found), args.out))
            return 0
        if args.mode == "list":
            graph = _graph(args.graph) if args.graph else None
            state = readings.standing(graph, rows) if graph is not None else {}
            for r in rows:
                print("%-8s %s %r in %s, by %s at %s%s: %s" % (
                    r.get("verdict"), r.get("question"), r.get("word"), r.get("part"),
                    r.get("by"), r.get("at"),
                    " [%s]" % state[r.get("key")] if r.get("key") in state else "",
                    r.get("reason")))
            if graph is not None:
                for f in readings.unread_uses(graph, rows):
                    print("unread   %s" % _use(f))
            return 0
        gone = readings.prune(path, _graph(args.graph))
        for r in gone:
            print("pruned: %s %r in %s, read %s by %s at %s" % (
                r.get("question"), r.get("word"), r.get("part"), r.get("verdict"),
                r.get("by"), r.get("at")))
        print("%d reading(s) pruned from %s" % (len(gone), path))
        return 0
    except record.RecordFault as exc:
        return record.say(exc)
    except roles.Stale as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return exc.code
    except (readings.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
