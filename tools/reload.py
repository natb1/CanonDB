#!/usr/bin/env python3
"""reload.py check COMMIT | check --current FILE: whether the plugin copy running is at or after a commit.

    reload.py check COMMIT [--put-at T] [--repo DIR] [--root DIR] [--no-fetch] [--session ID]
    reload.py check --current FILE [--repo DIR] [--root DIR] [--no-fetch] [--session ID]
              [--write DIR [--rule RULE] [--ticks TICKS]]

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

`--write DIR`, with `--current`, makes ready on a `yes` the writes of
`ordo/current` the reload owes, each passing `card.py check`, and prints
what it wrote and what it did not, and why: `DIR/resolve.json`, the
update writing `next.resolved_at` and `updated` from the clock, sent
first; and `DIR/clear.json`, what `card.py clear` prints for the card once
resolved, with the same `updated`, sent second, made only where `--rule`
(`ordo/rule` as `get` saves it) and `--ticks` (the Rule day's
`ordo/ticks-<day>`, every item read as open without it) show no office the
action carried unresolved. A `--ticks` file named `ticks-<date>` whose
date is not the Rule day at the clock is refused, as `card.py holds`
refuses it, and `--ticks` needs `--rule`. Nothing is written where `resolved_at` already
stands, nor where the clock is before the action's `put_at`. Any
`resolve.json` or `clear.json` standing in DIR is removed first, so that
none from an earlier run is sent. On `no` or a refusal nothing is written.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from hypo import atomic, brief, card as cards, cli, reload  # noqa: E402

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
    p.add_argument("--write", metavar="DIR")
    p.add_argument("--rule", metavar="RULE")
    p.add_argument("--ticks", metavar="TICKS")
    # the clock in place of the machine's, for the tests alone
    p.add_argument("--now", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    card = None
    try:
        if bool(args.commit) == bool(args.current):
            raise reload.Refused("name a commit, or the card with --current, and not both")
        if args.write and not args.current:
            raise reload.Refused("--write needs the card, --current: a bare commit has none")
        if (args.rule or args.ticks) and not args.write:
            raise reload.Refused("--rule and --ticks go with --write")
        if args.ticks and not args.rule:
            raise reload.Refused("--ticks needs --rule: the Rule day of its marks is read "
                                 "from the Rule")
        if args.now is None:
            now = datetime.datetime.now().astimezone()
        else:
            now = cards._when(args.now) if cards._time(args.now) else None
            if now is None:
                raise reload.Refused("--now: %s is not an ISO time with its offset" % args.now)
        extra = {}
        for key, path in (("rule", args.rule), ("ticks", args.ticks)):
            if path:
                try:
                    with open(path, encoding="utf-8") as fh:
                        extra[key] = json.load(fh)
                except (OSError, ValueError) as exc:
                    raise reload.Refused("%s cannot be read as JSON: %s" % (path, exc))
                if isinstance(extra[key], dict) and isinstance(extra[key].get("data"), dict):
                    extra[key] = extra[key]["data"]
        named = re.search(r"ticks-(\d{4}-\d{2}-\d{2})", os.path.basename(args.ticks or ""))
        if named:
            if not isinstance(extra.get("rule"), dict):
                raise reload.Refused("%s holds no Rule: the Rule day of %s cannot be read"
                                     % (args.rule, args.ticks))
            day = cards.rules.rule_day(extra["rule"], now)
            if named.group(1) != day.name:
                raise reload.Refused("%s are the marks of %s, and the Rule day at the clock "
                                     "is %s" % (args.ticks, named.group(1), day.name))
        if args.write:
            if not os.path.isdir(args.write):
                raise reload.Refused("--write %s is no directory" % args.write)
            for name in (reload.RESOLVE, reload.CLEAR):
                stale = os.path.join(args.write, name)
                if os.path.exists(stale):
                    os.remove(stale)
                    print("removed: %s, left by an earlier run" % stale, file=sys.stderr)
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
    if yes and args.write:
        files, words = reload.resolution(card, now, extra.get("rule"), extra.get("ticks"))
        for name in (reload.RESOLVE, reload.CLEAR):
            if name in files:
                atomic.write_json(os.path.join(args.write, name), files[name])
        for line in words:
            print(line)
    return 0 if yes else 1


if __name__ == "__main__":
    sys.exit(main())
