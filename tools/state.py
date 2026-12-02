#!/usr/bin/env python3
"""state.py where|set — the project's durable state directory, `$STATE`.

    state.py where          print the state directory recorded for this
                            project; refuse where none is
    state.py set DIR        record DIR, an absolute path outside every
                            checkout and outside the project, as this
                            project's state directory, and make it

The record is kept in `<config home>/principal/state.json`, outside every
repository, keyed by the project's root (the nearest of
`CLAUDE_PROJECT_DIR`, the cwd and its ancestors that holds
`.principal/notebook.json`). Exit 1 on a refusal, one `REFUSED:` line.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, state  # noqa: E402

cli.quiet_pipe()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    sub.add_parser("where")
    p = sub.add_parser("set")
    p.add_argument("dir")
    args = ap.parse_args(argv)
    root = brief.project_root(os.getcwd(), os.environ)
    if not root:
        print("REFUSED: no project here names a notebook", file=sys.stderr)
        return 1
    try:
        if args.mode == "set":
            print(state.record(root, args.dir, os.environ))
            return 0
        found = state.find(root, os.environ)
        if not found:
            print("REFUSED: no state directory is recorded for %s in %s; set one with "
                  "tools/state.py set" % (root, state.config_path(os.environ)), file=sys.stderr)
            return 1
        print(found)
    except (state.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
