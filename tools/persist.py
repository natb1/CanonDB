#!/usr/bin/env python3
"""persist.py backup — mirror `$STATE` and the configured sources into the configured destination.

    persist.py backup [--config FILE] [--state DIR] [--now T]

The config, `<config home>/principal/persist.json` unless `--config` names
another, is `{"destination": …, "sources": […], "require_mount": …}`
(`hypo/persist.py`). `$STATE` is the project's state directory
(`tools/state.py where`) unless `--state` names it, and the open sitting's
`$SCRATCH` (`tools/state.py scratch`), where one is recorded, is a source
too, unless `--scratch` names another. Each source is
mirrored, rsync's way: everything copied, what the source no longer holds
removed, directories 0700 and files 0600. Refused, with nothing written,
where `require_mount` is given and is not mounted or the destination's
parent is not under it, where a source is missing, where a source and
the destination overlap, or where the destination is not private to the
account: not its own, or open to the group or others by its mode or an
access list. On success it writes the time, `--now` or the
clock, to `LAST-BACKUP` in the destination and in `$STATE`, and prints a
line a source. Exit 1 on a refusal, one `REFUSED:` line.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, inhand, persist, state  # noqa: E402

cli.quiet_pipe()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("backup")
    p.add_argument("--config")
    p.add_argument("--state")
    p.add_argument("--scratch")
    p.add_argument("--now")
    args = ap.parse_args(argv)
    try:
        root = brief.project_root(os.getcwd(), os.environ)
        home = args.state
        if not home:
            home = state.find(root, os.environ)
        scratch = args.scratch
        if not scratch:
            open_ = state.sitting(root, os.environ)
            scratch = open_["scratch"] if open_ else None
        if not home:
            raise persist.Refused("no state directory is recorded for this project "
                                  "(tools/state.py set)")
        if not os.path.isabs(home):
            raise persist.Refused("the state directory is named by an absolute path")
        config = persist.load(args.config or persist.config_path(os.environ))
        for said in persist.backup(config, home, args.now or inhand.now(), scratch):
            print(said)
    except (persist.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
