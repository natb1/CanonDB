#!/usr/bin/env python3
"""smoke.py check|status|seen — whether the hooks' record of an Agent call's return names the helper it ran, checked on demand in a live sitting.

    smoke.py check --since T [--until T] [--session ID]
    smoke.py check --job ID [--job ID …] [--session ID]
        Read the hooks' record of this session's launches (`launches.json`
        in the brief's directory, found as `tools/inhand.py` finds it), the
        rows launched within the window, or those described by the job ids
        given. Each passes where it came back and its `returned_agent` is a
        plausible id (not a word such as `none`, a date or an address) that
        is the `agent_id` SubagentStart gave it (`found`) or gave another row
        of its kind read here (`crossed`), each start matched once; or where
        it named no id and ran no helper of its own, every start of its kind
        named by some return. A row tied by its return passes only where
        the transcript of the helper it named is found as `views.py
        --helper` finds it (`hypo/views.py`), the road a fetch's lift takes.
        The check passes where every row does, whatever the jobs' outcome,
        and at least one row is not the coordinator's own.
        A window with no launch, a job id with none, a row that cannot be
        read and a launch not yet back fail. Prints a line a launch, which it
        found, then one last line, `smoke: ok` or `smoke: failed`, and keeps
        the result in `$STATE/smoke.json` under the current key, with the
        window, the job ids and the session. Exit 0 on ok, 1 on failed.
        `--session` is the calling session's, `$CLAUDE_CODE_SESSION_ID`;
        another is refused, and so is a call where that is not set.
    smoke.py status
        Whether a passing record stands for the current key, the window it
        read, and whether it read two helpers of one kind; or that the last
        check for it failed, and whether the principal has seen it. Exit 0
        where a pass stands, 1 where none does.
    smoke.py seen --by SITTING
        At the principal's word only: the failed check for the current key
        marked seen, by whom and when; `status` then says so, and the bar on
        drafting `lead` jobs (the skill's opening) lifts.

The key is the harness's version (`claude --version`) and the SHA-256 of
`hooks/inhand-log.py`, `hooks/hookwords.py`, `hooks/hooks.json`,
`tools/hypo/inhand.py`, `tools/hypo/atomic.py`, `tools/hypo/views.py`,
`tools/hypo/record.py` and `tools/store/inhand_rows.py`, read under the
plugin root the hooks run from: `$CLAUDE_PLUGIN_ROOT` where it is set and
holds them, else the root beside this tool; the tool says which. A change of any
of them, or of the harness, wants the check again. A pass does not stand
where the harness's version could not be read (no `claude`, a failure or a
time out): the check still runs and prints its verdict, and `status` says
the version could not be read. A pass that left out a launch of the
session in its window, by `--until` or by naming jobs, is kept as partial
and does not stand. Only rows the hook stamped with the SHA-256 of the
`hooks/inhand-log.py` the key names, and with the caller's session, are
taken; a launch of the session before the window, of a kind read, standing
unstarted and not back, fails the check. Where a failed check stands for
the key, not marked seen, a later pass stands only where its window begins
at or before the failed one's. `$CLAUDE_CODE_SESSION_ID` and
`$CLAUDE_PLUGIN_ROOT` are the caller's environment, and nothing checks
them. `$STATE` is found as `tools/board.py` finds it; where
it cannot be, the tool prints `REFUSED:` and exits 1, keeping nothing.
Where the record is the store (`hypo/record.py`), the launches are read
from it, and so is the result kept, where the store holds this project's;
nothing is then written to `$STATE`. Where it cannot be told which, the
tool prints `RECORD-FAULT` and exits 2; where other writes come between the
read and the write three times, it exits 3, the result not kept.
Times are ISO 8601 UTC, ending in Z. What a pass shows, and what it does
not, is in `hypo/smoke.py`.
"""

from __future__ import annotations

import argparse
import os
import sys

# the tool's own directory, its links resolved
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from hypo import brief, cli, combined, inhand, record, smoke, state, views  # noqa: E402
from store import roles  # noqa: E402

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


def _said(kept: dict) -> str:
    window = ("jobs %s" % ", ".join(kept.get("jobs") or []) if kept.get("jobs")
              else "since %s%s" % (kept.get("since"), " until %s" % kept["until"]
                                   if kept.get("until") else ""))
    return "session %s, %s, checked %s, %d launch(es)" % (
        kept.get("session"), window, kept.get("at"), kept.get("launches") or 0)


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
    p.add_argument("--session")
    sub.add_parser("status")
    p = sub.add_parser("seen")
    p.add_argument("--by", required=True, metavar="SITTING")
    args = ap.parse_args(argv)
    try:
        home = _home()
        root, how = smoke.plugin_root(os.environ, ROOT)
        version = smoke.harness_version()
        digest, made = smoke.key(version, root)
        said_key = "harness %s; files of %s (%s): %s" % (made["harness"], root, how, "; ".join(
            "%s %s" % (name, made[name][:12]) for name in smoke.FILES))
        known = version != smoke.UNKNOWN
        if args.mode == "seen":
            smoke.mark_seen(home, digest, args.by, inhand.now())
            print("smoke: the failed check for the current key marked seen by %s" % args.by)
            return 0
        if args.mode == "status":
            got = smoke.standing(home, digest)
            others = sorted(smoke.unseen_from(r) for k, r in smoke.load(home)["records"].items()
                            if k != digest and smoke.unseen_from(r))
            if others:
                print("smoke: %d failure(s) of other code (another harness or hook) stand "
                      "unseen, the earliest from %s: a note for the page, barring nothing"
                      % (len(others), others[0]))
            if not known:
                print("smoke: the harness's version could not be read (claude --version): no "
                      "record stands for an unknown harness (%s)" % said_key)
                return 1
            if got and got.get("standing"):
                print("smoke: a passing record stands for the current key (%s): %s; %s" % (
                    said_key, _said(got), "two helpers of one kind among them"
                    if got.get("two_of_one_kind") else "no two helpers of one kind among "
                    "them: a check over two of one kind is still owed"))
                return 0
            if got and got.get("result") == "ok":
                why = ("it is partial, it left out %d launch(es) of its window; run check "
                       "--since over the whole window" % (got.get("left_out") or 0)
                       if got.get("partial") else "a failure from %s stands unseen, and the "
                       "pass began after it" % got["unseen_from"] if got.get("unseen_from")
                       else "it was made with the harness's version unread")
                print("smoke: no passing record stands for the current key (%s): the pass "
                      "kept (%s) does not stand: %s" % (said_key, _said(got), why))
                return 1
            if got:
                seen = got.get("seen") if isinstance(got.get("seen"), dict) else None
                print("smoke: no passing record stands for the current key (%s): the last "
                      "check for it failed (%s); %s" % (
                          said_key, _said(got), "failed and seen by %s at %s" % (
                              seen.get("by"), seen.get("at")) if seen else
                          "not yet seen: no lead job is drafted until the principal has "
                          "looked at it (smoke.py seen --by <sitting>)"))
                return 1
            print("smoke: no passing record stands for the current key (%s)" % said_key)
            return 1
        mine = os.environ.get("CLAUDE_CODE_SESSION_ID")
        if not mine:
            raise smoke.Refused("the calling session's id is not known "
                                "($CLAUDE_CODE_SESSION_ID)")
        if args.session and args.session != mine:
            raise smoke.Refused("--session %s is not the calling session's, %s: a check reads "
                                "its own session's launches" % (args.session, mine))
        if bool(args.job) == bool(args.since):
            raise smoke.Refused("check takes --since (and --until) or --job, one of the two")
        if args.until and not args.since:
            raise smoke.Refused("--until goes with --since")
        every = _rows(mine)
        rows, failed, left_out = smoke.chosen(every, args.since, args.until, tuple(args.job))
        failed += smoke.stale(rows, every, args.since)
        rows, other = smoke.stamped(rows, made["hooks/inhand-log.py"], mine)
        ok, lines, pair = smoke.check(
            rows, failed + other, lambda helper: views.helper_transcript(helper, os.environ))
        begin = args.since or min((r["at"] for r in rows), default=None)
        print("key: %s" % said_key)
        for line in lines:
            print(line)
        standing = bool(ok and known and not left_out)
        if not known:
            print("the harness's version could not be read: the result is kept as not standing")
        if ok and left_out:
            print("partial: %d launch(es) of the session in the window were left out; the "
                  "pass is kept as not standing" % left_out)
        carried = smoke.unseen_from(smoke.standing(home, digest))
        now = inhand.now()
        if ok and carried and (not begin or begin > carried):
            standing = False
            print("a failed check from %s stands for this key, not yet seen: a pass stands "
                  "only over a window that begins at or before it, or once the failure is "
                  "marked seen (smoke.py seen); kept as not standing" % carried)
        if not ok:
            # a failure keeps the earliest failure not yet seen
            unseen = min(t for t in (carried, begin or now) if t)
        else:
            # only a pass that stands clears an unseen failure
            unseen = None if standing else carried
        smoke.keep(home, digest, {
            "result": "ok" if ok else "failed", "standing": standing,
            "harness_known": known, "partial": bool(left_out), "left_out": left_out,
            "since": args.since, "until": args.until, "jobs": list(args.job), "session": mine,
            "from": begin, "unseen_from": unseen, "at": now, "launches": len(rows),
            "two_of_one_kind": pair, "key": made, "root": root})
        print("smoke: %s" % ("ok" if ok else "failed"))
        return 0 if ok else 1
    except record.RecordFault as exc:
        return record.say(exc)
    except roles.Stale as exc:
        print("REFUSED: the result was not kept: %s" % exc, file=sys.stderr)
        return roles.Stale.code
    except (smoke.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
