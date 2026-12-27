#!/usr/bin/env python3
"""lines.py <mode> <records dir> … — the open lines: checked, swept, ordered, and the writes they need.

A session exports the page's collection ``lines`` to a directory, one JSON
file per document (at ``<dir>/lines/<id>.json``, or ``<dir>/<id>.json``),
with a versions file of ``{"lines/<id>": <version>}``, and runs a mode over
the two:

    check <dir> [--shares FILE | --graph FILE]  every record against the schema and each other,
                                                and the anchored lines of no project
    queue <dir>                                 the queue as the stored ranks give it
    moved <dir> (--blocks FILE | --outlines DIR) [--whole] --at T
                                                flag each line whose anchored block moved, and
                                                count the anchors that could not be judged
    orphans <dir> --at T                        flag each line whose parent is merged, dropped
                                                or no line
    unflag <dir> ID --kind KIND --at T [--blocks FILE | --outlines DIR]
                                                clear one flag once read; for ground-moved,
                                                taking the fingerprints now
    sweep <dir> --answered ID                   the lines an answer may bear on, children first
    close <dir> ID --sentence TEXT --by-answer ID --at T   close by the user's sentence, quoted
    close <dir> ID --evidence TEXT --at T       close an open line of work by evidence, the
                                                fact stated in words
    reopen <dir> ID --at T                      reverse a close
    touch-flag <dir> ID --answer ID --at T      flag a line an answer only touches
    order <dir> [--shares FILE | --graph FILE] [--queue-out FILE] --at T
                                                every live line weighed, the ranks, and the
                                                queue, written to FILE where given
    override <dir> --taken ID [--over ID] --ground TEXT [--shares FILE | --graph FILE]
             [--log FILE] --at T                append the user's override to the log
    report <dir> [--log FILE]                   the overrides read against the order
    link <dir> --parent ID --child ID --at T    make a line another's child, both sides
    chunk <dir> [--shares FILE | --graph FILE] --at T [--n 5] [--drop-after 3] [--min-days 6]
                                                the week's lines from the queue's far end
    decide <dir> ID keep|merge|drop [--into ID] [--by-user-word TEXT] --at T

Every writing mode takes ``--versions FILE`` and prints one JSON value on
standard output: ``close``, ``reopen``, ``touch-flag``, ``unflag``,
``link`` and ``decide`` the list of writes, each ``{op, collection, doc_id,
data, if_version}``; ``moved``, ``orphans``, ``order`` and ``chunk`` an
object holding that list under ``writes`` beside what they found.
``order`` prints every live line in order under ``order`` (the asks) and
``session_work`` (the work the session owes, never in the queue), each with
its ``weight``, its three terms ``share``, ``unblocks`` and ``cost``, and
``provisional``; and ``queue``, the projection ``ordo/current.queue`` is set
to, which ``--queue-out`` also writes to a file. ``override`` writes nothing
to the store: it appends one entry to the override log, by default
``lines-overrides.jsonl`` beside the records' directory, and prints it, or
says it is the log's last entry already and appends nothing;
``report`` prints what the log says against the order. The
session sends the writes with its own tool in batches of at most fifty, in
order; where a batch is refused, it exports again and runs the mode again,
which writes what is still owed. ``check`` prints each fault as ``ERROR``
and exits 1; a rank held twice and a parent that is no line are faults
``order`` and ``orphans`` mend and run over; an anchor that names no block
is a ``WARN`` and refuses nothing. A refusal is one ``REFUSED:`` line per reason on standard error and
exits 1. No line is merged or dropped without the user's words, and no
line is closed without them, except an open line of work, which ``close
--evidence`` closes on the fact that settles it, stated in words. A line
already in state closed that carries nothing that closed it is a fault of
the records, and ``close`` mends it: the one line it takes that is not
open, and the one fault it runs over, printing the write that adds the
sentence or the evidence; any other fault still refuses it. ``--shares`` takes ``tools/shares.py``'s listing, or a JSON
object of ``tab`` or ``tab/block`` to a share; ``--graph`` computes the
shares from a graph of every tab, and each project's root's share with
them; with neither, no share is known, every line weighs a share of one and
is provisional, and the chunk proposes no drop. ``T`` is an ISO 8601 UTC time such as
``2030-01-02T03:04:05Z``. Nothing here reaches the network or reads a clock.

Where the record is the store, the tool is run as ``principal ops lines
<mode> …`` and reads the store's own lines: no mode takes the directory or
``--versions``, and what each prints under ``writes``, or as a bare list, is
``{"ops": [...]}`` for ``principal write --from FILE``, each edit pinned by
``if_seq`` to the seq read: where the write is ``STALE`` (exit 3), run the
mode again. It writes nothing itself. ``order``, ``chunk``, ``override`` and
``check`` with neither ``--shares`` nor ``--graph`` take the shares and the
roots from the store's own graph, the user's side and the traditions', and say
on standard error how many questions and edges it leaves out. ``moved`` and
``unflag`` read the store's own theses and take no blocks: an anchor names one
as ``{tab: <node>, block: "thesis:N", h: <sha256 of its text>}``, and any
other anchor, one of a page's block or to a node of the AI's, is left as it is
and counted under ``unjudged_anchors``. ``override`` prints the op of a row
that keeps the override, and ``report`` reads those rows, or an earlier log
with ``--log``. Three modes stand there alone:

    open --line FILE --at T                     open the line FILE holds, a new row; under a
                                                parent by ``link``, once it is written
    round --line ID --state STATE [--id ID] [--body FILE]
                                                open a round of a line, or move one
    late --compare FILE --at T                  open a line for each tab that FILE, as
                                                ``switch revs compare`` wrote it, finds
                                                changed, gone or new and with no line

Exit 2 where the record cannot be told or the store cannot be read, and 4
where the caller may not read or write the lines.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import cli, lines, model, project, record, share  # noqa: E402

cli.quiet_pipe()

#: the modes that print writes, and so take --versions and --at
WRITING = ("moved", "orphans", "unflag", "close", "reopen", "touch-flag", "order", "link",
           "chunk", "decide")
#: the modes that weigh lines, and those that read their ground
WEIGHED = ("check", "order", "chunk", "override")
GROUND = ("moved", "unflag")
#: the sides the store's own graph is of
SIDES = ("user", "tradition")


def _parser(store: bool = False) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)

    def mode(name, *, line=False):
        p = sub.add_parser(name)
        if not store:
            p.add_argument("records", help="the directory the collection was exported to")
        if line:
            p.add_argument("id", help="the line's id")
        if name in WRITING:
            if not store:
                p.add_argument("--versions", required=True, metavar="FILE",
                               help='{"lines/<id>": version} for every exported document')
            p.add_argument("--at", required=True, metavar="T",
                           help="the time, ISO 8601 UTC, as handed in")
        return p

    def weighed(p):
        g = p.add_mutually_exclusive_group()
        g.add_argument("--shares", metavar="FILE",
                       help="shares.py's listing, or {tab or tab/block: share}")
        g.add_argument("--graph", metavar="FILE", help="a graph of every tab")

    p = mode("check")
    weighed(p)
    mode("queue")
    p = mode("override")
    weighed(p)
    p.add_argument("--taken", required=True, metavar="ID", help="the line the user took")
    p.add_argument("--over", metavar="ID",
                   help="the line it was taken ahead of; the order's first by default")
    p.add_argument("--ground", metavar="TEXT", help="the user's ground, in a few words")
    p.add_argument("--at", required=True, metavar="T", help="the time, ISO 8601 UTC")
    if not store:
        p.add_argument("--log", metavar="FILE", help="the override log, appended to")
    p = mode("report")
    p.add_argument("--log", metavar="FILE", help="the override log")
    def ground(p, required):
        g = p.add_mutually_exclusive_group(required=required)
        g.add_argument("--blocks", metavar="FILE",
                       help="the notebook's blocks now, [{tab, block, h}]")
        g.add_argument("--outlines", metavar="DIR",
                       help="the outlines page.py --outlines wrote, one <tab>.xml a tab")

    p = mode("moved")
    if not store:
        ground(p, True)
        p.add_argument("--whole", action="store_true",
                       help="the read holds every tab: an anchor's tab absent from it is gone")
    mode("orphans")
    p = mode("unflag", line=True)
    if not store:
        ground(p, False)
    p.add_argument("--kind", required=True, choices=lines.FLAGS)
    p = mode("sweep")
    p.add_argument("--answered", required=True, metavar="ID")
    p = mode("close", line=True)
    by = p.add_mutually_exclusive_group()
    by.add_argument("--sentence", metavar="TEXT", help="the user's sentence, quoted")
    by.add_argument("--evidence", metavar="TEXT",
                    help="the fact that settles the line, in words: a reload confirmed, "
                         "a build merged, a fault mended")
    p.add_argument("--by-answer", metavar="ID", help="the answer the sentence was said in")
    mode("reopen", line=True)
    p = mode("touch-flag", line=True)
    p.add_argument("--answer", required=True, metavar="ID")
    p = mode("order")
    weighed(p)
    p.add_argument("--queue-out", metavar="FILE",
                   help="write the queue, [{kind, title}] in order, to FILE")
    p = mode("link")
    p.add_argument("--parent", required=True, metavar="ID")
    p.add_argument("--child", required=True, metavar="ID")
    p = mode("chunk")
    weighed(p)
    p.add_argument("--n", type=int, default=lines.CHUNK, metavar="N")
    p.add_argument("--drop-after", type=int, default=lines.DROP_AFTER, metavar="N")
    p.add_argument("--min-days", type=int, default=lines.MIN_DAYS, metavar="N",
                   help="days before a line shown is shown again")
    p = mode("decide", line=True)
    p.add_argument("choice", choices=lines.CHOICES)
    p.add_argument("--into", metavar="ID")
    p.add_argument("--by-user-word", metavar="TEXT", help="the user's word, quoted")
    if store:
        p = mode("open")
        p.add_argument("--line", required=True, metavar="FILE", help="the line's document")
        p.add_argument("--at", required=True, metavar="T", help="the time, ISO 8601 UTC")
        p = mode("late")
        p.add_argument("--compare", required=True, metavar="FILE",
                       help="what `switch revs compare --helper` wrote")
        p.add_argument("--at", required=True, metavar="T", help="the time, ISO 8601 UTC")
        p = mode("round")
        p.add_argument("--line", required=True, metavar="ID")
        p.add_argument("--state", required=True, choices=lines.ROUND_STATES)
        p.add_argument("--id", metavar="ID", help="the round's id; the next one by default")
        p.add_argument("--body", metavar="FILE", help="an object, laid over the round's own")
    return ap


class Rows:
    """The store's lines, read once, in one view of it."""

    def __init__(self, args):
        from store import core, reads, roles, transfer
        actor = roles.resolve_actor()
        if actor.kind is None:
            raise roles.Refused("the lines are in the store: run it as `principal ops lines …`")
        roles.require_command(actor, "ops")
        if args.mode in ("open", "late"):
            roles.require_write(actor, "line")
        elif args.mode == "round":
            roles.require_write(actor, "line_round")
        elif actor.kind not in reads.BODY_KINDS:  # every other mode prints what a line says
            raise roles.Refused("kind %r may not read what a line says (only %s)"
                                % (actor.kind, ", ".join(sorted(reads.BODY_KINDS))))
        own = core.DEFAULT_OWNER
        conn = core.open_store(mode="ro")
        try:
            conn.execute("BEGIN")
            self.found = lines.from_rows(
                dict(zip(("id", "state", "body", "seq"), r)) for r in conn.execute(
                    "SELECT id, state, body, seq FROM line WHERE owner=? ORDER BY id", (own,)))
            self.rounds = {r[0]: dict(zip(("state", "body", "seq"), r[1:])) for r in conn.execute(
                "SELECT id, state, body, seq FROM line_round WHERE owner=? AND line=?",
                (own, args.line))} if args.mode == "round" else {}
            self.overrides = dict(conn.execute(
                "SELECT id, body FROM doc WHERE owner=? AND kind=? ORDER BY seq, id",
                (own, lines.OVERRIDE_KIND)).fetchall()) if args.mode in ("override", "report") else {}
            if args.mode in WEIGHED and not args.shares and not args.graph:
                for side in SIDES:
                    roles.require_read(actor, side)
                args.own_graph = transfer.graph_of(conn, SIDES)
            if args.mode in GROUND:
                args.own_ground = lines.ground_of_rows(
                    conn.execute("SELECT rid, id, side, state FROM node WHERE owner=?", (own,)),
                    conn.execute("SELECT node, ord, side, text FROM thesis"),
                    conn.execute("SELECT old, new FROM alias WHERE owner=?", (own,)))
        except sqlite3.Error as exc:
            raise roles.StoreFail("the lines cannot be read: %s" % exc)
        finally:
            conn.close()


def _run_rows(rows: Rows, args):
    """What a mode prints at the store: as over an export, its writes ops."""
    if args.mode == "open":
        return {"ops": [lines.open_op(rows.found, _json(args.line, "line"), args.at)]}
    if args.mode == "round":
        return {"ops": [lines.round_op(rows.found, rows.rounds, args.line, args.state, args.id,
                                       _json(args.body, "body") if args.body else None)]}
    if args.mode == "late":
        return {"ops": _late(rows.found, args)}
    if args.mode == "override":
        entry = _override(rows.found, args)
        if lines.override_id(entry) in rows.overrides:
            return {"override": None, "ops": [],
                    "already": "the store keeps this override: not written again"}
        return {"override": entry, "ops": [lines.override_op(entry)]}
    if args.mode == "report" and not args.log:
        return lines.report(lines.overrides_of(rows.overrides.values()))
    out = _run(rows.found, args)
    if isinstance(out, list):
        return {"ops": lines.ops(rows.found, out)}
    if "writes" in out:
        out["ops"] = lines.ops(rows.found, out.pop("writes"))
    return out


def _late(found: lines.Lines, args) -> list:
    from store import roles
    try:
        with open(args.compare, encoding="utf-8") as fh:
            got = json.load(fh)
        made, n = lines.late_ops(found, got, args.at)
    except (OSError, ValueError):
        raise roles.Usage("--compare names a file `switch revs compare --helper` wrote, whole and "
                          "as it wrote it") from None
    print("late: %d op(s), %d changed, %d gone, %d new; %d with a line already, no op"
          % (len(made), n["changed"], n["gone"], n["new"], n["open"]), file=sys.stderr)
    return made


def _json(path: str, what: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise lines.Refused(["the %s file cannot be read: %s" % (what, exc)])


def _ground(args):
    """The blocks as handed in, or the store's own; ``unflag`` takes the
    store's in clearing the one flag they bear on."""
    own = getattr(args, "own_ground", None)
    if own is not None:
        return own[0] if getattr(args, "kind", lines.MOVED) == lines.MOVED else None
    if args.outlines:
        return lines.blocks_of_outlines(args.outlines)
    return _json(args.blocks, "blocks") if args.blocks else None


def _aside(args):
    """What is no ground at the store; None where the ground was handed in."""
    own = getattr(args, "own_ground", None)
    return None if own is None else own[1]


def _own_graph(own):
    """The store's graph as ``--graph``'s file is read, or None, its faults
    said the same way; what it leaves out is said once, here."""
    data, left = own
    more = ", %d thesis(es)" % left["theses"] if left.get("theses") else ""
    print("shares from the store's own graph; left out of it: %d question(s), %d edge(s)%s"
          % (left["questions"], left["edges"], more), file=sys.stderr)
    r = model._Reader()
    graph = model.Graph.read(r, data)
    for problem in r.problems:
        print("ERROR shape: %s" % problem, file=sys.stderr)
    return None if r.problems else graph


def _shares(args):
    """The shares, and each project's root's share by the project's name."""
    own = getattr(args, "own_graph", None)
    if not args.graph and not args.shares and own is None:
        return {}, {}
    if args.graph or own is not None:
        graph = cli.load_graph(args.graph) if args.graph else _own_graph(own)
        if graph is None:
            raise lines.Refused(["the graph cannot be read"])
        carried = share.shares(graph)
        found = {name: ids for name, ids in project.candidates(graph).items() if ids}
        for name, ids in found.items() if not args.graph else ():
            if len(ids) > 1:  # as where what raised one is withdrawn: the graph leaves it out
                print("WARN %s has %d entries (%s): the first is taken as its root, and the shares "
                      "stand on it; point the others to what raises them"
                      % ("the project %s" % name if name else "the notebook", len(ids),
                         ", ".join(ids)), file=sys.stderr)
        roots = lines.Roots({name: carried.get(ids[0], 0.0)
                             for name, ids in found.items() if name},
                            of={q.id: q.project or None for q in graph.questions},
                            ids={ids[0]: name or None for name, ids in found.items()})
        return carried, roots
    try:
        with open(args.shares, encoding="utf-8") as fh:
            return lines.read_shares(fh.read()), {}
    except OSError as exc:
        raise lines.Refused(["the shares file cannot be read: %s" % exc])


def _write_queue(path: str, queue) -> None:
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(queue, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
    except OSError as exc:
        raise lines.Refused(["the queue file cannot be written: %s" % exc])


def _override(found: lines.Lines, args) -> dict:
    shares, roots = _shares(args)
    return lines.override(found, shares, args.taken, args.ground, args.at, args.over, roots)


def _run(found: lines.Lines, args):
    m = args.mode
    if m == "queue":
        return {"queue": lines.queue(found)}
    if m == "sweep":
        return {"answered": args.answered, "lines": lines.sweep(found, args.answered)}
    if m == "moved":
        hit, writes, blind = lines.moved(found, _ground(args), args.at,
                                        getattr(args, "whole", True), _aside(args))
        return {"moved": hit, "unjudged_anchors": blind, "writes": writes}
    if m == "orphans":
        lines.sound(found, mends=True)
        hit, writes = lines.orphans(found, args.at)
        return {"orphans": hit, "writes": writes}
    if m == "unflag":
        return lines.unflag(found, args.id, args.kind, args.at, _ground(args), _aside(args))
    if m == "close":
        return lines.close(found, args.id, args.sentence, args.by_answer, args.at,
                           args.evidence)
    if m == "reopen":
        return lines.reopen(found, args.id, args.at)
    if m == "touch-flag":
        return lines.touch(found, args.id, args.answer, args.at)
    if m == "order":
        shares, roots = _shares(args)
        done = lines.order(found, shares, args.at, roots)
        if args.queue_out:
            _write_queue(args.queue_out, done.queue)
        return {"order": done.asks, "session_work": done.session, "queue": done.queue,
                "writes": done.writes}
    if m == "override":
        entry = _override(found, args)
        log = args.log or lines.log_path(args.records)
        if lines.append_override(log, entry):
            return {"log": log, "appended": entry}
        return {"log": log, "appended": None,
                "already": "the log's last entry is this override: not appended again"}
    if m == "report":
        return lines.report(lines.read_overrides(args.log or lines.log_path(args.records)))
    if m == "link":
        return lines.link(found, args.parent, args.child, args.at)
    if m == "chunk":
        shares, roots = _shares(args)
        shown, writes = lines.chunk(found, shares, args.n, args.at, args.drop_after,
                                    args.min_days, roots)
        return {"shown": shown, "writes": writes}
    return lines.decide(found, args.id, args.choice, args.by_user_word, args.at, args.into)


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    try:
        store = record.which() == record.STORE
    except record.RecordFault as exc:
        return record.say(exc)
    args = _parser(store).parse_args(argv)
    if not store:
        return _main(args)
    from store import roles
    try:
        return _main(args, Rows(args))
    except roles.StoreFail as exc:  # Refused and Stale are its kinds
        word = ("REFUSED" if isinstance(exc, roles.Refused)
                else "USAGE" if isinstance(exc, roles.Usage) else "STORE-FAIL")
        print("%s: %s" % (word, exc), file=sys.stderr)
        return exc.code


def _main(args, rows=None) -> int:
    try:
        if rows is not None:
            found = rows.found
        else:
            versions = _json(args.versions, "versions") if args.mode in WRITING else {}
            if not isinstance(versions, dict):
                raise lines.Refused(["the versions file is not an object"])
            found = lines.read(args.records, versions)
        if args.mode == "check":
            roots = _shares(args)[1]  # an unreadable graph is refused before any line
            for problem in found.problems:
                print("ERROR %s" % problem)
            if not found.problems:
                n = sum(1 for r in found.records.values() if lines.live(r))
                print("ok: %d line(s), %d open or put" % (len(found.records), n))
            for warning in found.found.warnings:
                print("WARN %s" % warning)
            stray = lines.unplaced(found, roots)
            if stray:
                print("WARN %d live anchored line(s) are of no project: %s; give each its "
                      "project, or check with --graph to take it from its anchors' tabs"
                      % (len(stray), ", ".join(stray))
                      if not args.graph and not hasattr(args, "own_graph") else
                      "WARN %d live anchored line(s) are of no project: %s; no anchor's tab "
                      "is in a project of the graph, give each its project"
                      % (len(stray), ", ".join(stray)))
            odd = lines.unknown_projects(found, roots)
            if odd:
                print("WARN %d live line(s) name a project the graph does not know: %s; "
                      "give each a project's name or its root's id"
                      % (len(odd), ", ".join(odd)))
            loose = lines.unprojected(found, roots)
            if loose:
                print("WARN %d live line(s) have no anchor and no project: %s; each is "
                      "weighed against the anchored lines of every project, give each its "
                      "project" % (len(loose), ", ".join(loose)))
            return 1 if found.problems else 0
        out = _run(found, args) if rows is None else _run_rows(rows, args)
    except lines.Refused as exc:
        stale = getattr(args, "queue_out", None)
        if stale and os.path.exists(stale):
            os.remove(stale)  # no queue is left standing from an earlier order
        for reason in exc.reasons:
            print("REFUSED: %s" % reason, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
