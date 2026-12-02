#!/usr/bin/env python3
"""persist.py backup|restore: mirror `$STATE`, the open sitting's `$SCRATCH` and the configured sources into the configured destination, and copy a lost one back.

    persist.py backup [--config FILE] [--state DIR] [--now T]
    persist.py restore state|scratch [--config FILE]

The config, `<config home>/principal/persist.json` unless `--config` names
another, is `{"destination": …, "sources": […], "require_mount": …}`
(`hypo/persist.py`). `$STATE` is the project's state directory as
`tools/state.py where` would name it (recorded, standing or not) unless
`--state` names it, and the open sitting's `$SCRATCH`, where one is
recorded, is a source too. Every copy stands under
`<destination>/<project>/`: `state`, `sittings/<the sitting's id>`, and
each other source by its name.

`backup` mirrors each source, rsync's way: everything copied, a file
copied again where its size or time differs, what the source no longer
holds removed, directories 0700 and files 0600, symbolic links neither
followed nor copied. A source that is missing, empty, or without the marker
its tool writes is skipped and named, the others are mirrored, and the run
exits 1 with no time written. Refused, with nothing written, where
`require_mount` is given and is not mounted or the destination's parent is
not under it, where a source and the destination overlap, or where the
destination is not private to the account: not its own, or open to the
group or others by its mode or an access list. On success it writes the
time, `--now` or the clock, to `LAST-BACKUP` in the project's copy and in
`$STATE`, and prints a line a source.

`restore state` copies `<destination>/<project>/state` back to the
recorded `$STATE`, and `restore scratch` copies
`<destination>/<project>/sittings/<id>` back to the open sitting's
recorded `$SCRATCH`; each only where that directory is missing, never over
one that stands. Exit 1 on a refusal, one `REFUSED:` line.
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
    p.add_argument("--now")
    p = sub.add_parser("restore")
    p.add_argument("what", choices=("state", "scratch"))
    p.add_argument("--config")
    args = ap.parse_args(argv)
    try:
        root = brief.project_root(os.getcwd(), os.environ)
        if not root:
            raise persist.Refused("no project here names a notebook")
        project = state.project_name(root)
        open_ = state.sitting(root, os.environ)
        config = persist.load(args.config or persist.config_path(os.environ))
        if args.mode == "restore":
            if args.what == "state":
                target = state.recorded(root, os.environ)
                if not target:
                    raise persist.Refused("no state directory is recorded for this project")
                name = persist.STATE_NAME
            else:
                if not open_:
                    raise persist.Refused("no sitting is recorded open for this project")
                target, name = open_["scratch"], os.path.join(persist.SITTINGS, open_["id"])
            c = persist.restore(config, project, name, target)
            print("restored %s: %d file(s), %d link(s) or special file(s) not copied"
                  % (target, c["copied"], c["links"]))
            return 0
        home = args.state or state.recorded(root, os.environ)
        if not home:
            raise persist.Refused("no state directory is recorded for this project "
                                  "(tools/state.py set)")
        if not os.path.isabs(home):
            raise persist.Refused("the state directory is named by an absolute path")
        at = args.now or inhand.now()
        said, skipped = persist.backup(config, home, at, project, open_)
        for line in said:
            print(line)
        for line in skipped:
            print(line)
        if skipped:
            print("FAILED: %d source(s) skipped; no time written" % len(skipped),
                  file=sys.stderr)
            return 1
    except (persist.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
