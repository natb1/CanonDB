#!/usr/bin/env python3
"""reload.py check COMMIT | check --current FILE: whether the plugin copy running is at or after a commit.

    reload.py check COMMIT [--put-at T] [--repo DIR] [--root DIR] [--no-fetch] [--session ID]
    reload.py check --current FILE [--repo DIR] [--root DIR] [--no-fetch] [--session ID]

`check` says whether the copy of the plugin this tool runs from is at or
after COMMIT, a commit's whole id of forty hex digits, or after the commit
the card's `next.reload` names, read with the action's `put_at` from FILE,
`ordo/current` as `get` saves it. It prints `yes` or `no` on its first line
and then what it found. The commit running is read from the name of the
plugin cache's directory where the root sits in the cache's layout,
`cache/<marketplace>/<plugin>/<twelve hex>`, which is the copy the session
loaded; else, where the root is a git checkout, from the `HEAD` the
session-start hook recorded when this session, by `--session` (default
`$CLAUDE_CODE_SESSION_ID`), started or resumed from that root, never the
live `HEAD`, and only where that start was after the action was put
(`--put-at`, or the card's). Where the two commits differ, it asks, in order: a repository at
hand with whole history (`--repo`, the root, the marketplace's clone, the
checkout the shell stands in), a shallow one passed over; then, unless
`--no-fetch`, a temporary bare clone of the marketplace clone's remote
without blobs or trees, under a limit of 60 seconds, removed after, its
git killed whole where the tool is ended. Exit 0 on yes, 1 on no. Where it
cannot tell, it prints `REFUSED:`, what was tried and why, and exits 2: a
clone that fails is a refusal, never a no. It writes nothing but the
temporary clone, and changes neither the marketplace's clone nor the cache.
`--root` asks of another copy than this tool's own, as a test does. What a
pass shows is in `hypo/reload.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from hypo import brief, cli, reload  # noqa: E402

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
    p.add_argument("--put-at", metavar="T")
    p.add_argument("--no-fetch", action="store_true")
    p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    args = ap.parse_args(argv)
    try:
        if bool(args.commit) == bool(args.current):
            raise reload.Refused("name a commit, or the card with --current, and not both")
        commit, put_at = args.commit, args.put_at
        if args.current:
            try:
                with open(args.current, encoding="utf-8") as fh:
                    card = json.load(fh)
            except (OSError, ValueError) as exc:
                raise reload.Refused("%s cannot be read as JSON: %s" % (args.current, exc))
            commit, put_at = reload.of_card(card)
        root = brief.project_root(os.getcwd(), os.environ)
        try:
            where = brief.brief_dir(root, os.environ) if root else None
        except brief.Refused:
            where = None
        yes, said = reload.check(commit, args.root, args.repo, os.getcwd(), put_at,
                                 reload.started(where, args.session), not args.no_fetch)
    except reload.Refused as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 2
    print("yes" if yes else "no")
    for line in said:
        print(line)
    return 0 if yes else 1


if __name__ == "__main__":
    sys.exit(main())
