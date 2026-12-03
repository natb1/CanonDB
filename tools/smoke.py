#!/usr/bin/env python3
"""smoke.py check|status — whether the hooks' record of an Agent call's return names the helper it ran, checked on demand in a live sitting.

    smoke.py check --since T [--until T] [--session ID]
    smoke.py check --job ID [--job ID …] [--session ID]
        Read the hooks' record of this session's launches (`launches.json`
        in the brief's directory, found as `tools/inhand.py` finds it), the
        rows launched within the window, or those described by the job ids
        given, and pass only where, for every one, `returned_agent` is
        present, is a plausible id (not a word such as `none`) and equals the
        `agent_id` SubagentStart gave the same row, whatever the jobs'
        outcome. A window with no launch in it, and a job id with none, fail.
        Prints a line a launch, which it found, then one last line, `smoke:
        ok` or `smoke: failed`, and keeps the result in `$STATE/smoke.json`
        under the current key. Exit 0 on ok, 1 on failed.
    smoke.py status
        Whether a passing record stands for the current key, and whether it
        read two helpers of one kind. Exit 0 where one stands, 1 where none
        does.

The key is the harness's version (`claude --version`, `unknown` where it
cannot be run) and the SHA-256 of `hooks/inhand-log.py` and
`tools/hypo/inhand.py`, the code that makes the record; a change of either,
or of the harness, wants the check again. `$STATE` is found as
`tools/board.py` finds it; where it cannot be, the tool prints `REFUSED:`
and exits 1, keeping nothing. `--session` defaults to
`$CLAUDE_CODE_SESSION_ID`. Times are ISO 8601 UTC, ending in Z. What a pass
shows, and what it does not, is in `hypo/smoke.py`.
"""

from __future__ import annotations

import argparse
import os
import sys

# the tool's own directory, its links resolved
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from hypo import brief, cli, combined, inhand, smoke, state  # noqa: E402

cli.quiet_pipe()

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def _home() -> str:
    try:
        return state.where(brief.project_root(os.getcwd(), os.environ), os.environ)
    except state.Refused as exc:
        raise smoke.Refused(str(exc))


def _rows(session) -> list:
    root = brief.project_root(os.getcwd(), os.environ)
    if not root:
        raise smoke.Refused("no project here whose hooks keep a record of the helpers")
    try:
        where = brief.brief_dir(root, os.environ)
    except brief.Refused as exc:
        raise smoke.Refused(exc.args[0][0])
    if not inhand.session_dir(where, session):
        raise smoke.Refused("the session's id is not known (--session)")
    try:
        return combined.read_launches(where, session)
    except (OSError, ValueError) as exc:
        raise smoke.Refused("the hooks' record of session %s cannot be read: %s"
                            % (session, exc))


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("check")
    p.add_argument("--since", metavar="T")
    p.add_argument("--until", metavar="T")
    p.add_argument("--job", action="append", default=[], metavar="ID")
    p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    sub.add_parser("status")
    args = ap.parse_args(argv)
    try:
        home = _home()
        digest, made = smoke.key(smoke.harness_version(), ROOT)
        said_key = "harness %s; %s" % (made["harness"], "; ".join(
            "%s %s" % (name, made[name][:12]) for name in smoke.FILES))
        if args.mode == "status":
            got = smoke.standing(home, digest)
            if got and got.get("result") == "ok":
                print("smoke: a passing record stands for the current key (%s): %s, %d "
                      "launch(es), %s" % (said_key, got.get("at"), got.get("launches", 0),
                                          "two helpers of one kind among them"
                                          if got.get("two_of_one_kind") else
                                          "no two helpers of one kind among them: a check "
                                          "over two of one kind is still owed"))
                return 0
            print("smoke: no passing record stands for the current key (%s)%s" % (
                said_key, "; the last check for it failed at %s" % got.get("at")
                if got else ""))
            return 1
        if bool(args.job) == bool(args.since):
            raise smoke.Refused("check takes --since (and --until) or --job, one of the two")
        if args.until and not args.since:
            raise smoke.Refused("--until goes with --since")
        rows, failed = smoke.chosen(_rows(args.session), args.since, args.until,
                                    tuple(args.job))
        ok, lines, pair = smoke.check(rows, failed)
        for line in lines:
            print(line)
        smoke.keep(home, digest, made, ok, pair, len(rows), args.session or "-",
                   inhand.now())
        print("smoke: %s" % ("ok" if ok else "failed"))
        return 0 if ok else 1
    except (smoke.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
