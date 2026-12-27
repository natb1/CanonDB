#!/usr/bin/env python3
"""board.py <mode> [ID] … — the gate on the board of jobs, `$STATE/board.json`.

Where the record is the store and it holds this project's board, every mode
is of the store's rows and no file, lock or restore's mark is read or written;
run it there as `principal board <mode> …`. A write that finds another write
came between is made again on the board read anew, STORE_TRIES times in all,
then exits 3. A record that cannot be told is one `RECORD-FAULT` line on
stderr and exit 2.

The board is one file in the project's `$STATE`, found as `tools/state.py
where` finds it, from the project the cwd stands in; no mode takes its
path. Where no `$STATE` is recorded, where the one recorded is gone, or
where a served root is set and its required mount is absent, every mode
prints one `REFUSED:` line and reads and writes nothing.

    init --notebook ADDR [--cap N] [--max-attempts N]   begin the board
    add --jobs FILE                      queue the jobs of a jobs file
    next [--for ID] [--json]             the runnable jobs, oldest first; with
                                         --for, ID and the jobs it waits on
                                         (through others too) alone
    claim ID --by ADDR                   queued to claimed
    done ID --by ADDR --result FILE      claimed to done, by its claimant;
         [--helper ID]                   a seal, lead or compare by the
                                         coordinator names its helper, whose
                                         transcript's tool results are
                                         scanned for a sealed prediction's
                                         mark: on a hit, or no transcript,
                                         the job is failed (helper; a
                                         compare superseded, never retried,
                                         its notes having landed), exit 1
    fail ID --by ADDR --reason CODE      claimed to failed, by its claimant;
                                         queued, waiting or failed to failed
                                         superseded, with --reason
                                         superseded only, and never retried
    retry ID                             failed to queued, one more attempt;
                                         never a job failed superseded
    release [ID] --older-than SECONDS    claimed and quiet, back to queued;
                                         a lease as quiet taken off
    wait ID / resume ID                  queued to waiting and back
    lease take --by SITTING --for coordinator
                                         the speaking session takes the
                                         coordinator's lease and prints its
                                         token, which it hands the launch
    lease drop --by coordinator --lease TOKEN
                                         the launch drops it last; its claim,
                                         done and fail carry --lease TOKEN
    lease drop --by SITTING              the session that took it drops it,
                                         for a coordinator read as gone
    reconcile --by SITTING               after a restore: every job not done
                                         or failed, failed superseded; the
                                         restore's mark cleared
    restamp --by SITTING                 a stamp ahead of the clock set to the
                                         clock, at the principal's word only
    import DIR --versions FILE           take an export of the board's old
                                         artifact store, where no board stands
    status [--json]                      rev, lease, counts, waits, the failed
                                         jobs a retry may queue, blocks, fit
    show ID                              one job, as JSON
    verify                               every problem of the board
    repair                               remove a temporary file a write cut
                                         off left, and set the count of jobs
                                         right; nothing else

Every writing mode takes the board's lock (`board.json.lock`, waited for at
most LOCK_TIMEOUT seconds, else refused), reads the board, checks the
change against it, and writes the whole file by a temporary file in
`$STATE` renamed over it, synced; `rev` is raised by one. `--if-rev N`
refuses where the board's rev is not N; without it, the check of the
job's state under the lock is the compare-and-swap. The time of every
change is the clock's, read here; a change is refused where the clock reads
earlier than the board's last write; a stamp ahead of the clock is set
back only by `restamp`. While a restore's mark stands
(`$STATE/BOARD-RESTORED`), `add`, `claim`, `init` and `import` refuse. A refusal is one
`REFUSED:` line per reason, writes nothing, and exits 1.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import secrets
import sys

# the tool's own directory, its links resolved, so that a link to it placed
# elsewhere never imports a `hypo` that stands beside the link
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from hypo import atomic, board, brief, cli, record, state, views  # noqa: E402
from store import roles  # noqa: E402

cli.quiet_pipe()

#: how long a writing mode waits for the board's lock
LOCK_TIMEOUT = 5.0
#: how many times a change is made on the store before another's writes win
STORE_TRIES = 3
#: the modes that write the board
WRITING = ("init", "add", "claim", "done", "fail", "retry", "release", "wait", "resume",
           "lease", "reconcile", "import", "repair", "restamp")
#: the modes a coordinator's mark carries its lease's token on
TOKENED = ("claim", "done", "fail", "lease")


def clock() -> str:
    """The time now, as the board stores it."""
    return board.stamp_of(datetime.datetime.now(datetime.timezone.utc))


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)

    def mode(name, *, job=False):
        p = sub.add_parser(name)
        if job:
            p.add_argument("id", help="the job's id, <sitting>-<batch>-<row>-<kind>")
        if name in WRITING:
            p.add_argument("--if-rev", type=int, metavar="N",
                           help="refuse where the board's rev is not N")
        if name in TOKENED:
            p.add_argument("--lease", metavar="TOKEN",
                           help="the token lease take printed; the coordinator's marks carry it")
        return p

    p = mode("init")
    p.add_argument("--notebook", required=True, metavar="ADDR")
    p.add_argument("--cap", type=int, default=board.CAP_FULL, metavar="N")
    p.add_argument("--max-attempts", type=int, default=board.MAX_ATTEMPTS, metavar="N")
    p = mode("add")
    p.add_argument("--jobs", required=True, metavar="FILE")
    p = mode("next")
    p.add_argument("--for", dest="only", metavar="ID")
    p.add_argument("--json", action="store_true")
    p = mode("claim", job=True)
    p.add_argument("--by", required=True, metavar="ADDR")
    p = mode("done", job=True)
    p.add_argument("--by", required=True, metavar="ADDR", help="the claimant")
    p.add_argument("--result", required=True, metavar="FILE")
    p.add_argument("--helper", metavar="ID",
                   help="for a seal, lead or compare the coordinator ran: the helper's id, "
                        "whose transcript is scanned for a sealed prediction")
    p = mode("fail", job=True)
    p.add_argument("--by", required=True, metavar="ADDR", help="the claimant")
    p.add_argument("--reason", required=True, metavar="CODE", help=", ".join(board.REASONS))
    mode("retry", job=True)
    p = mode("release")
    p.add_argument("id", nargs="?", help="the one claimed job to put back")
    p.add_argument("--older-than", required=True, type=int, metavar="SECONDS")
    mode("wait", job=True)
    mode("resume", job=True)
    p = mode("lease")
    p.add_argument("act", choices=("take", "drop"))
    p.add_argument("--by", required=True, metavar="ADDR")
    p.add_argument("--for", dest="holder", choices=(board.COORDINATOR,),
                   help="take: the launch the lease is taken for, coordinator")
    p = mode("reconcile")
    p.add_argument("--by", required=True, metavar="SITTING")
    p = mode("restamp")
    p.add_argument("--by", required=True, metavar="SITTING")
    p = mode("import")
    p.add_argument("export", help="the directory the old store was exported to")
    p.add_argument("--versions", required=True, metavar="FILE")
    p = mode("status")
    p.add_argument("--json", action="store_true")
    mode("show", job=True)
    mode("verify")
    mode("repair")
    return ap


def _file(path: str, what: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise board.Refused(["the %s file cannot be read: %s" % (what, exc)])


def where(env=None) -> str:
    """The board's file, `$STATE/board.json`, as `tools/state.py where`
    finds `$STATE`; Refused as it refuses."""
    env = os.environ if env is None else env
    try:
        home = state.where(brief.project_root(os.getcwd(), env), env)
    except (state.Refused, OSError) as exc:
        raise board.Refused([str(exc)])
    return os.path.join(home, board.FILE)


def _copy_offered(what: str) -> None:
    """L1 (build7): a `copy` job, the import fetch of the store's first import,
    is added or claimed only while `principal init-check` reads the first import
    `offered`; never after it is made, nor where it cannot be run."""
    try:
        from store import first_import
        st = first_import.state()
    except Exception as exc:  # noqa: BLE001 - a state not read is no offer
        raise board.Refused(["a copy job is %s only while the store's first import is "
                             "offered; the state cannot be read (%s)" % (what, type(exc).__name__)])
    if st.get("state") != "offered":
        raise board.Refused(["a copy job is %s only while the store's first import is "
                             "offered; it reads %s" % (what, st.get("state"))])


def _change(found: board.Board, args, now: str):
    """The board to write and the lines to print, for a writing mode."""
    m = args.mode
    if m == "init":
        return board.init(found, args.notebook, now, args.cap, args.max_attempts), [
            "begun: cap %d of the full tier, %d attempts" % (args.cap, args.max_attempts)]
    if m == "import":
        new = board.import_export(found, args.export, args.versions, now)
        return new, ["imported %d job(s)" % len(new.jobs)]
    if m == "add":
        given = _file(args.jobs, "jobs")
        if isinstance(given, list):
            board.refuse_retired(given, record.which())
        if isinstance(given, list) and any(isinstance(j, dict) and j.get("kind") == board.COPY
                                           for j in given):
            _copy_offered("added")
        new, added = board.add(found, given, now)
        return new, ["added %s" % jid for jid in added]
    if m == "claim":
        if args.id in found.jobs:
            board.refuse_retired([found.jobs[args.id]], record.which(), held=True)
        if (found.jobs.get(args.id) or {}).get("kind") == board.COPY:
            _copy_offered("claimed")
        return board.claim(found, args.id, args.by, now, args.lease), ["claimed %s" % args.id]
    if m == "done":
        if args.helper:
            try:
                fetcher = views.import_fetch(views.helper_transcript(args.helper, os.environ))
            except (OSError, ValueError):
                fetcher = False
            if fetcher:
                # build7 V1: an import fetcher's transcript is never scanned or lifted here
                raise board.Refused(["--helper names an import fetcher, whose reads only "
                                     "`principal first-import` lifts; a copy job is done "
                                     "with no --helper"])
        new = board.done(found, args.id, args.by, _file(args.result, "result"), now,
                         args.lease)
        kind = found.jobs[args.id].get("kind")
        if kind not in views.GUARDED or args.by != board.COORDINATOR:
            return new, ["done %s" % args.id]
        if not args.helper:
            raise board.Refused(["a %s job is marked done with --helper <its helper's id>, "
                                 "whose transcript is scanned for a sealed prediction" % kind])
        try:
            hits = views.scan(views.helper_transcript(args.helper, os.environ))
        except (OSError, ValueError) as exc:
            why = "its transcript cannot be scanned: %s" % exc
        else:
            if not hits:
                return new, ["done %s" % args.id]
            why = "a sealed prediction's mark reached it, in %s" % ", ".join(hits)
        # detection on top of the guard: the job is failed, never done; a
        # compare's notes have landed already, so it is failed superseded,
        # which no retry queues again, lest they be written twice
        args.scanned_out = True
        reason = board.SUPERSEDED if kind == "compare" else "helper"
        return board.fail(found, args.id, args.by, reason, now, args.lease), [
            "failed %s: %s; %s" % (args.id, reason, why)]
    if m == "fail":
        return board.fail(found, args.id, args.by, args.reason, now, args.lease), [
            "failed %s: %s" % (args.id, args.reason)]
    if m == "restamp":
        new, old = board.restamp(found, args.by, now)
        said = ["restamped: %s, ahead of the clock, to %s" % (old, now)]
        if found.meta.get("lease") and not new.meta.get("lease"):
            said.append("took off the lease of %s, renewed at %s, ahead of the clock"
                        % (found.meta["lease"]["by"], found.meta["lease"]["at"]))
        return new, said
    if m == "retry":
        return board.retry(found, args.id, now), ["queued %s again" % args.id]
    if m == "release":
        return board.release(found, args.older_than, now, args.id)
    if m == "wait":
        return board.wait(found, args.id, now), ["waiting %s" % args.id]
    if m == "resume":
        return board.resume(found, args.id, now), ["queued %s again" % args.id]
    if m == "lease":
        if args.act == "take":
            if not args.holder:
                raise board.Refused(["lease take names the launch it is taken for: --for "
                                     "coordinator"])
            token = secrets.token_hex(8)
            new = board.take_lease(found, args.by, now, token, args.holder)
            return new, ["lease taken by %s for %s" % (args.by, args.holder),
                         "token %s" % token]
        return board.drop_lease(found, args.by, now, args.lease), [
            "lease dropped by %s" % args.by]
    new, failed = board.reconcile(found, args.by, now)
    return new, ["superseded %s" % jid for jid in failed]


def _write(path: str, args) -> int:
    if board.kept(path) is None:
        with atomic.locked(path, timeout=LOCK_TIMEOUT):
            return _write_once(path, args)
    again = None
    for _ in range(STORE_TRIES):
        args.scanned_out = False
        try:
            return _write_once(path, args, again)
        except roles.Stale as exc:
            again = exc.attempt
        except board.Refused:
            if again:
                print("attempt %s, made before the board was read again, stands open: "
                      "withdraw it" % again, file=sys.stderr)
            raise
    print("REFUSED: another write came between the read and the write %d times; nothing was "
          "written: read the board again and try once more (attempt %s)" % (STORE_TRIES, again))
    return roles.Stale.code


def _write_once(path: str, args, again=None) -> int:
    """Read the board, make the change, write it, say it. ``again``: the
    attempt of the same change that found the store's board written since."""
    home = os.path.dirname(path)
    found = board.load(path)
    if args.if_rev is not None and found.rev != args.if_rev:
        raise board.Refused(["the board is at rev %d, not %d" % (found.rev, args.if_rev)])
    mark = board.restored(home)
    if args.mode == "repair":
        return _repair(path, found, again)
    if mark is not None and args.mode in ("add", "claim", "init", "import"):
        raise board.Refused([restored_refusal(mark)])
    if args.mode == "reconcile" and mark is None:
        raise board.Refused(["the board carries no mark of a restore; nothing to reconcile"])
    if args.mode == "reconcile" and found.meta is None and not found.problems:
        # the copy held no board: nothing of a board lost since is known
        os.remove(os.path.join(home, board.RESTORED))
        print("no board stood in the restored copy: nothing of a board lost since is "
              "known, and none of its jobs is added again")
        print("the restore's mark cleared")
        print("nothing to write", file=sys.stderr)
        return 0
    now = clock()
    new, said = _change(found, args, now)
    if found.meta is None or new.meta != found.meta or new.jobs != found.jobs:
        rev = board.store_board(path, found, new, now, again)
    else:
        rev = None
    if args.mode == "reconcile":
        os.remove(os.path.join(home, board.RESTORED))
        said.append("the restore's mark cleared")
    for line in said:
        print(line)
    print("rev %d" % rev if rev is not None else "nothing to write", file=sys.stderr)
    return 1 if getattr(args, "scanned_out", False) else 0


def restored_refusal(mark: dict) -> str:
    return "%s; until then add, claim, init and import refuse" % board.restored_words(mark)


def _repair(path: str, found: board.Board, again=None) -> int:
    """Remove the temporaries a write cut off left, and set the count of
    jobs right where it is the board's one problem; refuse everything else.
    Called under the lock, where the board is a file."""
    for tmp in _temporaries(path):
        os.remove(tmp)
        print("removed %s, left by a write cut off" % tmp)
    if board.only_count_wrong(found):
        fixed = board.Board(found.meta, found.jobs, found.rev, [])
        board.store_board(path, found, fixed, found.meta["stamp"], again)
        print("set the count of jobs to %d" % len(found.jobs))
        return 0
    if found.problems:
        raise board.Refused(["repair mends a temporary file and the count of jobs alone: %s"
                             % p for p in found.problems])
    print("nothing else to repair", file=sys.stderr)
    return 0


def _temporaries(path: str) -> list:
    """What a write of the board's file cut off left; none beside a board the
    store keeps, whose files are not this tool's any more."""
    return [] if board.kept(path) is not None else atomic.temporaries(path)


def _read(path: str, args) -> int:
    found = board.load(path)
    home = os.path.dirname(path)
    if args.mode == "verify":
        problems = list(found.problems)
        if found.meta is None and not found.problems:
            problems.append("no board stands at %s; run board.py init" % path)
        for tmp in _temporaries(path):
            problems.append("%s stands, left by a write cut off: run board.py repair" % tmp)
        mark = board.restored(home)
        if mark is not None:
            problems.append(board.restored_words(mark))
        network = state.on_network(home) if board.kept(path) is None else None
        if network:
            print("WARNING: $STATE stands on a network filesystem (%s), on which the board's "
                  "lock is not safe" % network, file=sys.stderr)
        for p in problems:
            print(p)
        if problems:
            return 1
        print("the board verifies: rev %d, %d job(s)" % (found.rev, len(found.jobs)),
              file=sys.stderr)
        return 0
    if args.mode == "next":
        shown, held = board.runnable(found, args.only)
        if args.json:
            print(json.dumps({"runnable": shown, "withheld": held}))
        else:
            for jid in shown:
                print(jid)
        for jid in held:
            print("withheld by the cap: %s" % jid, file=sys.stderr)
        among = set(board.waited_on(found, args.only)) if args.only else None
        for jid in board.blocked(found):
            if among is None or jid in among:
                print("blocked by a failed job: %s" % jid, file=sys.stderr)
        for jid in board.behind_superseded(found):
            if among is None or jid in among:
                print("behind a superseded job: %s" % jid, file=sys.stderr)
        if args.only and found.jobs[args.only]["state"] != board.QUEUED:
            print("job %s is %s" % (args.only, found.jobs[args.only]["state"]), file=sys.stderr)
        return 0
    if args.mode == "show":
        print(json.dumps(board.show(found, args.id), indent=1, sort_keys=True))
        return 0
    counted = board.status(found)
    mark = board.restored(home)
    if args.json:
        counted["restored"] = mark
        print(json.dumps(counted, indent=2))
    else:
        for line in board.status_lines(counted):
            print(line)
        if mark is not None:
            print(restored_refusal(mark))
    return 0


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    args = _parser().parse_args(argv)
    try:
        path = where()
        if args.mode in WRITING:
            return _write(path, args)
        return _read(path, args)
    except record.RecordFault as exc:
        return record.say(exc)
    except atomic.Busy:
        print("REFUSED: the board's lock was not had within %g seconds: another write holds "
              "it; read the board again and try once more" % LOCK_TIMEOUT)
        return 1
    except board.Refused as exc:
        for reason in exc.reasons:
            print("REFUSED: %s" % reason)
        return 1
    except roles.StoreFail as exc:
        print("REFUSED: %s" % exc)
        return exc.code
    except OSError as exc:
        print("REFUSED: %s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
