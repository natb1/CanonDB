#!/usr/bin/env python3
"""reload.py check COMMIT | check --current FILE: whether the plugin copy running is at or after a commit.

    reload.py check COMMIT [--repo DIR] [--root DIR]
    reload.py check --current FILE [--repo DIR] [--root DIR]

`check` says whether the copy of the plugin this tool runs from is at or
after COMMIT, seven to forty hex digits, or after the commit the card's
`next.reload` names, read from FILE, `ordo/current` as `get` saves it. It
prints `yes` or `no` on its first line and then what it found: the commit
running, read from the checkout's `HEAD` where the plugin's root is a git
checkout, else from the name of the plugin cache's directory, the first
twelve characters of the commit it was installed from; and, where the two
differ, the repository asked whether the one is an ancestor of the other,
`--repo` where given, else the running root where it is a checkout, the
marketplace's clone beside the cache, and the checkout the shell stands
in. Exit 0 on yes, 1 on no. Where it cannot tell, the commit running not
readable or no repository at hand holding both commits, or the card
asking no reload, it prints `REFUSED:` and why, and exits 2. It fetches
nothing, writes nothing and reaches no network: a commit merged since the
repository was last fetched is not known there. `--root` asks of another
copy than this tool's own, as a test does. What a pass shows is in
`hypo/reload.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from hypo import cli, reload  # noqa: E402

cli.quiet_pipe()


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("check")
    p.add_argument("commit", nargs="?")
    p.add_argument("--current", metavar="FILE")
    p.add_argument("--repo", metavar="DIR")
    p.add_argument("--root", metavar="DIR")
    args = ap.parse_args(argv)
    try:
        if bool(args.commit) == bool(args.current):
            raise reload.Refused("name a commit, or the card with --current, and not both")
        commit = args.commit
        if args.current:
            try:
                with open(args.current, encoding="utf-8") as fh:
                    commit = reload.of_card(json.load(fh))
            except (OSError, ValueError) as exc:
                raise reload.Refused("%s cannot be read as JSON: %s" % (args.current, exc))
        yes, said = reload.check(commit, args.root, args.repo, os.getcwd())
    except reload.Refused as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 2
    print("yes" if yes else "no")
    for line in said:
        print(line)
    return 0 if yes else 1


if __name__ == "__main__":
    sys.exit(main())
