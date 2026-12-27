#!/usr/bin/env python3
"""progress.py steps|status|done|blocked|adopt|aside: which steps of the open sitting's opening are done, kept as data.

    progress.py steps                      print the steps, in order, each with
                                           its kind and what it is
    progress.py status                     print each step's state and the
                                           next step not done
    progress.py done STEP [--detail W]...  mark a step done
    progress.py blocked STEP --reason R [--detail W]...
                                           mark a step blocked, with why
    progress.py adopt                      mark done each step of the sitting
                                           not yet marked whose evidence stands
    progress.py aside                      set an unreadable record aside

Every mode but `steps` takes `--session ID`, the session's id, which
defaults to `$CLAUDE_CODE_SESSION_ID`; `done` and `blocked` take `--at T`,
the clock by default, in UTC.

The record is `$SCRATCH/speaker/progress.json` of the sitting open for the
project the shell stands in, found as `tools/state.py scratch` finds it; it
takes no path. It refuses, printing `REFUSED:` and writing nothing, where
no sitting is open, where a restore recorded it open and it is not
confirmed, where its scratch is gone or carries no marker of the sitting,
and where a served root's required mount is absent. The steps are fixed
(`hypo/progress.py`); a name outside them is refused. A step of the
sitting is done once for the sitting; a step of the session is done again
by every session that resumes it, and counts as done only where this
session marked it, so it is marked with the session's id. A later mark of a
step replaces the earlier; at most 8 words of detail are kept, each of at
most 200 characters. `status` names the steps done on one line, spells
each one not done or blocked, and names the first step not done, a blocked
one among them, as the next; where nothing was ever marked it says no
record stands. `adopt`, for a sitting opened before the record was kept,
marks each step of the sitting not yet marked whose evidence it finds
itself, its detail naming the evidence: the graph file
`$SCRATCH/graph.json` reading as a graph (`graph`), a non-empty paged tab in
`$SCRATCH/tabs` (`paged`), a done fetch of the opening's own batch, `open`,
of this sitting whose list file stands (`tab-list`) and which has a view of
every tab its `tabs` file names (`tabs`; blocked, with a count and the
names missing, where some have none), this sitting's probe done
(`line-doc`), the brief installed from this sitting's graph (`brief`), and
the card exported to `$SCRATCH/speaker/ordo` holding an action, or the
session record exported there (`report`); it marks nothing else. It
refuses where the scratch was carried from another sitting (`state.py open
--adopt`) or a record of another sitting stands in it.
`aside` renames a record that cannot be read to
`progress.json.unreadable-<time>` beside it, never deleting it, so that a
new record can start; it refuses a record that reads. `tools/brief.py install` and
`tools/predictions.py stamp` mark their own steps, `brief` and
`predictions`, where the graph they are given is the open sitting's
`$SCRATCH/graph.json`. Every change is made under the record's lock and
written whole. Exit 1 on a refusal.
Where the record is the store, the same is read and written as a
row of the store and no file is; run it there as `principal progress …`. A write
another write came before is made again on what is read anew, three times in
all, then exits 3; a record that cannot be told is one `RECORD-FAULT` line and
exit 2. `aside` refuses there.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, progress, record, state  # noqa: E402
from store import roles  # noqa: E402

cli.quiet_pipe()


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    sub.add_parser("steps")
    for mode in ("adopt", "aside"):
        p = sub.add_parser(mode)
        p.add_argument("--at")
        p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    p = sub.add_parser("status")
    p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    for mode in ("done", "blocked"):
        p = sub.add_parser(mode)
        p.add_argument("step")
        p.add_argument("--detail", action="append", default=[], metavar="W")
        p.add_argument("--at")
        p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
        if mode == "blocked":
            p.add_argument("--reason", required=True)
    args = ap.parse_args(argv)
    if args.mode == "steps":
        for name, kind, words in progress.STEPS:
            print("%s (%s): %s" % (name, "each session" if kind == progress.SESSION
                                   else "once", words))
        return 0
    try:
        root = brief.project_root(os.getcwd(), os.environ)
        got = progress.open_sitting(root, os.environ)
        if args.mode == "aside":
            print("set aside: %s" % progress.aside(got["scratch"], args.at or progress.now(),
                                                    got["id"]))
            return 0
        if args.mode == "adopt":
            try:
                home = state.where(root, os.environ)
            except state.Refused:
                home = None
            try:
                where = brief.read_dir(root, os.environ)
            except brief.Refused:
                where = None
            marked = progress.adopt(got["scratch"], got["id"], args.at or progress.now(),
                                    args.session, home, where, got.get("adopted"))
            print("marked from evidence: %s" % (" ".join(marked) if marked else "none"))
            return 0
        if args.mode == "status":
            data, other = progress.load(got["scratch"], got["id"])
            print("\n".join(progress.status(data, args.session,
                                            progress.path_of(got["scratch"]), other)))
            return 0
        row = progress.change(got["scratch"], got["id"], args.step, args.mode,
                              args.at or progress.now(), args.session,
                              getattr(args, "reason", None), args.detail)
        print("%s: %s at %s" % (args.step, row["state"], row["at"]))
    except record.RecordFault as exc:
        return record.say(exc)
    except roles.Stale as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return exc.code
    except (progress.Refused, OSError, ValueError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
