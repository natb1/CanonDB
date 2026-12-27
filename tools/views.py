#!/usr/bin/env python3
"""views.py (<transcript.jsonl> | --helper ID) <out dir> [--names FILE | --doc FILE | --list-only] — the whole-tab reads in a helper's transcript, one file each.

``views.py ids <list file> <tab>...`` prints, one a line in the order
given, the node id of the body of each tab named, by its name (under NFC
and case folding), its tab id or its body's node id, from a tab list this
saved: the lines a ``fetch`` job's ``tabs`` file holds, so that the
fetcher reads each tab by its node and needs no tab list it can see. An
entry the list does not hold, or that matches two tabs, is an error by
that entry, nothing is printed, and the run exits 1.

``views.py filter <scratch>/coordinator/filtered/<job id>`` writes the
notebook as a guarded job's reader may hold it: the job a claimed ``seal``,
``lead`` or ``compare`` of the board, the tool finding the board as
``board.py`` does. It takes every view the done ``fetch`` jobs of the job's
sitting lifted, from the ``views`` directory each put on the board (under
``<scratch>/coordinator/views/``), the later fetch's view of a tab winning;
keeps only its ``verdict``, ``rev`` and ``data`` (``rev``, ``xml``,
``complete``), strips each of every sealed prediction's text (``hypo/views.py`` says how,
on parsed and folded text); and writes each tab as ``<node id>.json`` and a
``manifest.json``, a list of ``{tab, node, rev, file}``, into the out dir. A
tab that a done ``record`` or ``place`` job of the sitting wrote (each node
its rows name, an entry whose node is null aside) must have a view from a
fetch done after that job. Where any
view does not parse, the mark survives a cut, a fetch's views cannot be
read, or a tab written has no view since, every error is printed, the out
dir's earlier files are removed, nothing is written, and the run exits 1.
Prints one line: how many tabs, and which blocks were cut, by
``<node>/<block id>``, never their words.

The transcript is a path, or, with ``--helper``, the helper's id the
harness names in the Agent call's result: the file
``agent-<id>.jsonl`` under this session's ``subagents`` directory of the
project, found as ``hypo/views.py`` says. Where the id is not letters and
digits, the session's id is not given, or no such file or more than one is
found, the run is refused before anything is written, and exits 1. A
transcript, by either form, whose sidecar (``agent-<id>.meta.json``) names an
``import-fetcher`` is refused the same way, nothing written and no name
printed: its reads are lifted by ``principal first-import`` alone.

A read the harness saved to a file, being too large for the conversation,
is read from that file only by the harness's line at its fixed place in
one of the two shapes ``hypo/views.py`` gives, and only where the file
stands in the session's ``tool-results`` directory under the shape's name;
it is held to naming the node read and saying
``complete: true`` outright. A tab or tab list that was read and is not
saved whole, a tab list that says it is not complete among them, is refused
by name, and the run exits 1: any read of the transcript refused or not
whole fails the run, a read of something no one asked for included.

Each ``view`` of a node the transcript holds is written as ``<node id>.json``
under the out dir, and each read of a project's tab list as
``doc-<project id>.json``, the project id being the trailing id of what the
read was handed: the last read of each, a read continued from a cursor
joined to the one it continues (``hypo/views.py`` says how). A tab list is
saved in the shape ``read.py`` takes as its document read, with what the
tool's result held under ``data`` lifted to the top, so the file is handed
to ``read.py`` as it stands; a view is saved as the tool's whole result,
which is what ``page.py`` takes.

With ``--list-only``, only the tab lists are written. With ``--names``, a
tab-separated file whose second column is a name and fifth a node id, a
node's file is ``<name>.json`` instead, which is what ``page.py`` takes.
With ``--doc``, a tab list this saved (the shape ``read.py`` takes), the
name is that of the tab the node is the body of, read as ``read.py`` reads
it, and no tab list is written: the out dir then holds the tabs and nothing
else, so ``page.py <out dir>/*.json`` takes every file in it. A read of a
node by a tab's id the list holds is a read of that tab's body, named and
judged as one (a refused read of it before the body was read whole is
passed over, as any refused read before a whole one is), and a view it
returns whose ``<doc>`` tag names another node is refused; an id that is
also a body in the list is read as that body, and an id the list does
not hold is judged by itself. The three are
not given together. Prints one line: how many were saved, and their names.

A node whose last piece is not complete, or whose pieces do not join, is
refused by name, any file of its name in the out dir is removed, and the
run exits 1; what was whole is still written. A name that is not a plain
file name (``hypo/views.py`` says which) is refused by name before
anything is written, and then nothing is: one such name stops the whole
run. Two names equal under NFC and case folding are one name, and are
refused as given twice; the files of the spellings given in this run are
removed, but a file of another spelling an earlier run left in the out dir
is not.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from hypo import board, brief, cli, record, state, views  # noqa: E402

cli.quiet_pipe()


def ids(argv) -> int:
    ap = argparse.ArgumentParser(prog="views.py ids",
                                 description="the body node id of each tab named")
    ap.add_argument("doc", help="a tab list this saved (the shape read.py takes)")
    ap.add_argument("tabs", nargs="+", help="a tab's name or its tab id")
    args = ap.parse_args(argv)
    try:
        with open(args.doc, encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError) as exc:
        print("ERROR doc: %s" % exc, file=sys.stderr)
        return 1
    found, errors = views.body_ids(saved if isinstance(saved, dict) else {}, args.tabs)
    for error in errors:
        print("ERROR %s" % error, file=sys.stderr)
    if errors:
        return 1
    print("\n".join(found))
    return 0


def _under(path: str, root: str) -> bool:
    path, root = os.path.realpath(path), os.path.realpath(root)
    return os.path.commonpath([path, root]) == root and path != root


def filtered(argv, env=None) -> int:
    """``views.py filter <scratch>/coordinator/filtered/<job id>``: the
    notebook as the job's reader may hold it (see ``FILTER``)."""
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(prog="views.py filter",
                                 description="the filtered views of a guarded job")
    ap.add_argument("out", help="<scratch>/coordinator/filtered/<job id>")
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    jid = os.path.basename(out)
    if os.path.basename(os.path.dirname(out)) != "filtered" or \
            os.path.basename(os.path.dirname(os.path.dirname(out))) != "coordinator" or \
            not board.JOB_ID.fullmatch(jid):
        print("ERROR out: not <scratch>/coordinator/filtered/<job id>; nothing was written",
              file=sys.stderr)
        return 1
    coordinator = os.path.dirname(os.path.dirname(out))
    try:
        home = state.where(brief.project_root(os.getcwd(), env), env)
    except (state.Refused, OSError) as exc:
        print("ERROR board: %s; nothing was written" % exc, file=sys.stderr)
        return 1
    try:
        found = board.load(os.path.join(home, board.FILE))
    except record.RecordFault as exc:
        code = record.say(exc)
        print("nothing was written", file=sys.stderr)
        return code
    errors = list(found.problems)
    job = found.jobs.get(jid)
    if not errors and (not isinstance(job, dict) or job.get("kind") not in views.GUARDED
                       or job.get("state") != "claimed"):
        errors.append("job %s is not a claimed %s job" % (jid, ", ".join(views.GUARDED)))
    if errors:
        for error in errors:
            print("ERROR board: %s" % error, file=sys.stderr)
        print("nothing was written", file=sys.stderr)
        return 1
    mine = sorted((j for j in found.jobs.values() if j.get("sitting") == job.get("sitting")
                   and j.get("state") == "done"), key=lambda j: (j.get("updated", ""), j["id"]))
    fetches, writes = [], []
    for j in mine:
        if j.get("kind") == "fetch":
            where_ = (j.get("result") or {}).get("views")
            if not isinstance(where_, str) or \
                    not _under(where_, os.path.join(coordinator, "views")):
                errors.append("fetch %s lifted no views under %s/views"
                              % (j["id"], coordinator))
                continue
            fetches.append((j, where_))
        elif j.get("kind") in views.WRITERS:
            writes.append(j)
    if not fetches:
        errors.append("no fetch of sitting %s is done: the notebook has no views to filter"
                      % job.get("sitting"))
    order = {f["id"]: i for i, (f, _) in enumerate(fetches)}
    lifted, more = views.gather((f["id"], where_) for f, where_ in fetches)
    errors.extend(more)
    for j in writes:
        # a tab written in this sitting is filtered from a fetch made after it
        rows = (j.get("inputs") or {}).get("rows")
        try:
            with open(rows, encoding="utf-8") as fh:
                entries = json.load(fh)
            # the entry that makes the AI's root names no node yet: no tab to refetch
            nodes = sorted({e["node"] for e in entries if e["node"] is not None})
        except (OSError, TypeError, ValueError, KeyError) as exc:
            errors.append("%s: its rows cannot be read for the tabs it wrote: %s"
                          % (j["id"], exc))
            continue
        for node in nodes:
            got = lifted.get(node)
            fetch = fetches[order[got[2]]][0] if got else None
            if fetch is None or (fetch.get("updated", ""), fetch["id"]) < \
                    (j.get("updated", ""), j["id"]):
                errors.append("tab %s, written by %s, has no view fetched since: a fetch "
                              "of it goes before this job" % (node, j["id"]))
    result = views.filter_views(lifted)
    errors.extend(result.errors)
    if os.path.isdir(out):
        # an earlier run's files are not this run's
        for each in os.listdir(out):
            if each.endswith(".json"):
                os.unlink(os.path.join(out, each))
    if errors:
        for error in errors:
            print("ERROR %s" % error, file=sys.stderr)
        print("nothing was written", file=sys.stderr)
        return 1
    os.makedirs(out, exist_ok=True)
    for node, (_, view) in result.views.items():
        with open(os.path.join(out, node + ".json"), "w", encoding="utf-8") as fh:
            json.dump(view, fh, ensure_ascii=False)
    with open(os.path.join(out, views.MANIFEST), "w", encoding="utf-8") as fh:
        json.dump(views.manifest(result.views), fh, ensure_ascii=False, indent=1)
    print("%d tabs filtered, %d blocks cut%s" % (
        len(result.views), len(result.cut), ": " + " ".join(result.cut) if result.cut else ""))
    return 0


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    given = list(sys.argv[1:] if argv is None else argv)
    if given[:1] == ["ids"]:
        return ids(given[1:])
    if given[:1] == ["filter"]:
        return filtered(given[1:])
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("transcript", nargs="?",
                    help="a helper's transcript, one JSON message a line")
    ap.add_argument("--helper", metavar="ID",
                    help="in place of the transcript: the helper's id, whose transcript "
                         "the harness keeps under the session's subagents directory")
    ap.add_argument("out", help="where the files go")
    given = ap.add_mutually_exclusive_group()
    given.add_argument("--names", metavar="FILE",
                       help="tab-separated: a name in the second column, a node id in the fifth")
    given.add_argument("--doc", metavar="FILE",
                       help="a tab list this saved, which names each body; no tab list "
                            "is written")
    given.add_argument("--list-only", action="store_true", dest="list_only",
                       help="write the tab lists and nothing else")
    args = ap.parse_args(argv)
    if (args.transcript is None) == (args.helper is None):
        print("ERROR transcript: give a transcript's path or --helper, one of the two",
              file=sys.stderr)
        return 1
    if args.helper is not None:
        try:
            args.transcript = views.helper_transcript(args.helper, os.environ)
        except ValueError as exc:
            print("ERROR helper: %s; nothing was written" % exc, file=sys.stderr)
            return 1
    if views.import_fetch(args.transcript):
        # build7 V1: an import fetcher's reads are lifted by `principal first-import`
        # alone, into the store's own directory; never here, by either form
        print("ERROR transcript: an import fetcher's reads are never lifted here; nothing "
              "was written", file=sys.stderr)
        return 1
    called, same = {}, {}
    try:
        if args.names:
            called = views.names(args.names)
        elif args.doc:
            with open(args.doc, encoding="utf-8") as fh:
                saved = json.load(fh)
            called = views.doc_names(saved if isinstance(saved, dict) else {})
            same = views.doc_bodies(saved if isinstance(saved, dict) else {})
            if not called:
                print("ERROR doc: %s names no tab's body" % args.doc, file=sys.stderr)
                return 1
    except (OSError, ValueError) as exc:
        print("ERROR %s: %s" % ("names" if args.names else "doc", exc), file=sys.stderr)
        return 1
    try:
        with open(args.transcript, encoding="utf-8") as fh:
            lifted = views.lift(fh, views.tool_results_of(args.transcript), same)
    except (OSError, ValueError) as exc:
        print("ERROR transcript: %s" % exc, file=sys.stderr)
        return 1

    def name(key):
        # a name given is a node's; a tab list keeps its own
        return called.get(key[1], key[1]) if key[0] == "node" else views.name_of(key)

    def kept(key):
        # a run handed the tab list writes the tabs alone; --list-only the reverse
        if args.list_only:
            return key[0] == "project"
        return not (args.doc and key[0] == "project")

    every = sorted(k for k in set(lifted.saved) | set(lifted.refused) if kept(k))
    bad = sorted({name(k) for k in every if views.bad_name(name(k))})
    if bad:
        for wrong in bad:
            print("ERROR %r: not a file name; nothing was written" % wrong, file=sys.stderr)
        return 1
    by_name, spelled = {}, {}
    for key in every:
        # one name under NFC and case folding is one file, however spelled
        same = views.same_name(name(key))
        by_name.setdefault(same, []).append(key)
        spelled.setdefault(same, set()).add(name(key))
    errors = [e for k, e in zip(lifted.refused, lifted.errors) if kept(k)]
    named, refused = {}, {name(k) for k in lifted.refused if kept(k)}
    for same, keys in by_name.items():
        if len(keys) > 1:
            # one file cannot hold two tabs, and neither is the one meant
            errors.extend("%s: the name %s is given to %s as well"
                          % (views.name_of(k), name(k),
                             ", ".join(views.name_of(o) for o in keys if o != k))
                          for k in keys)
            refused.update(spelled[same])
        elif keys[0] in lifted.saved:
            named[name(keys[0])] = keys[0]
    for error in errors:
        print("ERROR %s" % error, file=sys.stderr)
    os.makedirs(args.out, exist_ok=True)
    for each in sorted(refused):
        # a file of a refused name is an earlier run's, and not this tab now
        path = os.path.join(args.out, each + ".json")
        if os.path.lexists(path):
            os.unlink(path)
    for each, key in named.items():
        with open(os.path.join(args.out, each + ".json"), "w", encoding="utf-8") as fh:
            json.dump(lifted.saved[key], fh, ensure_ascii=False)
    print("%d saved%s" % (len(named), ": " + " ".join(sorted(named)) if named else ""))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
