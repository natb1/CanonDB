#!/usr/bin/env python3
"""inhand.py add|done|list|export|seed|job|import DIR … — the work in hand, kept on disk.

    inhand.py add DIR WORDS [--at T] [--schedule]  add an entry; prints its id
    inhand.py done DIR ID                          take an entry off
    inhand.py list DIR                             print the list
    inhand.py export DIR [--at T] [--if-version N] [--out OUT]
                                                   the write of ordo/session
    inhand.py seed DIR FILE [--at T]               take a stored ordo/session back
    inhand.py job DIR NAME (--made T | --gone)     record a timed job made or ended
    inhand.py import DIR OLD                       take a list kept before into DIR

Every mode takes `--session ID`, the session's id, which defaults to
`$CLAUDE_CODE_SESSION_ID`, the id the harness gives the session's shell and
its hooks alike; `--at` defaults to the clock, in UTC.

DIR is the project's durable state directory, `$STATE` (`tools/state.py
where`), and the list is `DIR/inhand.json`: the project's, not one
session's, each entry carrying the id of the session that added it, so that
a new session sees the entries of the one before and may take any of them
off. An entry is in hand (`w<n>`: a helper started and not yet reported, a
job awaited, an act begun) or, with `--schedule`, on the sitting's schedule
(`s<n>`: a bell tick, a time to come back). Every writing mode raises the
list's count of changes, `rev`. Each writing mode also records the list's
path in the brief's directory (`brief.py where`) under the session's id;
where there is no project to brief, or no session's id, it says so and the
list is kept all the same. `list` prints the entries with their ages and
sessions, the timed jobs, and the helpers the hooks recorded as started and
not yet ended. `export` prints the one write that keeps the list in the
page's store, `{"op": "set", "collection": "ordo", "doc_id": "session",
"data": {at, rev, in_hand, schedule, jobs}}`; with `--out OUT` it writes
instead the document to `OUT/session.json` and the batch naming it by
`file_path` to `OUT/batch.json`, for `ArtifactData` to send as written, and
prints the batch's path. `seed` reads such a document back (as `get` saves
it). `job` records one of the sitting's timed jobs, `bell-check` or
`evening-seal`, made at `--made` by this session, or with `--gone` no longer
standing. `import` takes OLD, a list kept before at `<a sitting's
scratch>/speaker/inhand.json` (or that directory), into DIR, each entry with
its words, its time and the session given. Exit 1 on a refusal.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, inhand  # noqa: E402

cli.quiet_pipe()


def _brief_dir():
    root = brief.project_root(os.getcwd(), os.environ)
    if not root:
        return None, "no project to brief here"
    try:
        return brief.brief_dir(root, os.environ), ""
    except brief.Refused as exc:
        return None, exc.args[0][0]


def _register(directory: str, session) -> None:
    where, why = _brief_dir()
    path = inhand.pointer(where, session) if where else None
    if not path:
        print("the list is kept, and no hook will find it: %s"
              % (why or "the session's id is not known (--session)"), file=sys.stderr)
        return
    inhand._private(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(os.path.realpath(inhand.path_of(directory)) + "\n")


def _write_out(out: str, write: dict) -> str:
    """The document to OUT/session.json and the batch naming it to
    OUT/batch.json, the batch last."""
    if not os.path.isabs(out):
        raise inhand.Refused("the out directory is named by an absolute path")
    inhand._private(out)
    doc = os.path.join(out, "session.json")
    entry = {k: v for k, v in write.items() if k != "data"}
    entry["file_path"] = doc
    for path, body in ((doc, write["data"]), (os.path.join(out, "batch.json"), [entry])):
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(body, fh, indent=1, sort_keys=True)
            fh.write("\n")
        os.chmod(path + ".tmp", 0o600)
        os.replace(path + ".tmp", path)
    return os.path.join(out, "batch.json")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("add")
    p.add_argument("dir")
    p.add_argument("words")
    p.add_argument("--at")
    p.add_argument("--schedule", action="store_true")
    p = sub.add_parser("done")
    p.add_argument("dir")
    p.add_argument("id")
    p = sub.add_parser("list")
    p.add_argument("dir")
    p = sub.add_parser("export")
    p.add_argument("dir")
    p.add_argument("--at")
    p.add_argument("--if-version", type=int)
    p.add_argument("--out")
    p = sub.add_parser("job")
    p.add_argument("dir")
    p.add_argument("name")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--made")
    g.add_argument("--gone", action="store_true")
    p = sub.add_parser("import")
    p.add_argument("dir")
    p.add_argument("old")
    p = sub.add_parser("seed")
    p.add_argument("dir")
    p.add_argument("file")
    p.add_argument("--at")
    for sp in sub.choices.values():
        sp.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    args = ap.parse_args(argv)
    if hasattr(args, "at") and not args.at:
        args.at = inhand.now()
    if not os.path.isabs(args.dir):
        print("REFUSED: the directory is named by an absolute path", file=sys.stderr)
        return 1
    try:
        data = inhand.load(args.dir)
        if args.mode == "list":
            where, _ = _brief_dir()
            sys.stdout.write(inhand.listing(data, inhand.path_of(args.dir), args.session or "",
                                            inhand.launches(where, args.session) if where
                                            else None))
            return 0
        if args.mode == "export":
            write = inhand.export(data, args.at, args.if_version)
            if not args.out:
                print(json.dumps(write, sort_keys=True))
                return 0
            print(_write_out(args.out, write))
            return 0
        stamp = getattr(args, "at", None) or inhand.now()
        if args.mode == "add":
            print(inhand.add(data, args.words, args.at, args.schedule, args.session))
        elif args.mode == "done":
            print("done: %s" % inhand.done(data, args.id)["id"])
        elif args.mode == "job":
            inhand.job(data, args.name, None if args.gone else args.made, args.session)
            print("%s: %s" % (args.name, "gone" if args.gone else "made " + args.made))
        elif args.mode == "import":
            old = args.old
            if os.path.isdir(old):
                old = inhand.path_of(old)
            if os.path.realpath(old) == os.path.realpath(inhand.path_of(args.dir)):
                raise inhand.Refused("the old list is the list itself")
            with open(old, encoding="utf-8") as fh:
                kept = json.load(fh)
            added = inhand.merge_old(data, kept, args.session)
            print("%d entry(ies) taken in%s" % (len(added),
                                               ": " + " ".join(added) if added else ""))
        else:
            with open(args.file, encoding="utf-8") as fh:
                stored = json.load(fh)
            if not isinstance(stored, dict):
                raise inhand.Refused("%s is not a stored ordo/session" % args.file)
            added = inhand.seed(data, stored, args.at, args.session)
            print("%d entry(ies) taken back%s" % (len(added),
                                                 ": " + " ".join(added) if added else ""))
        inhand.changed(data, stamp)
        inhand.save(args.dir, data)
        _register(args.dir, args.session)
    except (inhand.Refused, ValueError, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
