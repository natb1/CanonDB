#!/usr/bin/env python3
"""progress.py steps|status|done|blocked: which steps of the open sitting's opening are done, kept as data.

    progress.py steps                      print the steps, in order, each with
                                           its kind and what it is
    progress.py status                     print each step's state and the
                                           next step not done
    progress.py done STEP [--detail W]...  mark a step done
    progress.py blocked STEP --reason R [--detail W]...
                                           mark a step blocked, with why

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
step replaces the earlier. `status` names the first step not done, a
blocked one among them, as the next. `tools/brief.py install` and
`tools/predictions.py stamp` mark their own steps, `brief` and
`predictions`, where the graph they are given is the open sitting's
`$SCRATCH/graph.json`. Every change is made under the record's lock and
written whole. Exit 1 on a refusal.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, progress  # noqa: E402

cli.quiet_pipe()


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    sub.add_parser("steps")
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
        got = progress.open_sitting(brief.project_root(os.getcwd(), os.environ), os.environ)
        if args.mode == "status":
            data, other = progress.load(got["scratch"], got["id"])
            print("\n".join(progress.status(data, args.session,
                                            progress.path_of(got["scratch"]), other)))
            return 0
        row = progress.change(got["scratch"], got["id"], args.step, args.mode,
                              args.at or progress.now(), args.session,
                              getattr(args, "reason", None), args.detail)
        print("%s: %s at %s" % (args.step, row["state"], row["at"]))
    except (progress.Refused, OSError, ValueError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
