#!/usr/bin/env python3
"""inhand.py add|handover|done|list|export|seed|job|timed|hold|holds|comments|import DIR …: the work in hand, kept on disk.

    inhand.py add DIR WORDS [--at T] [--schedule]  add an entry; prints its id
    inhand.py handover DIR WORDS [--at T]          write the project's one hand-over,
              [--next-lead --question FILE         replacing any standing; prints its
               --id ID --notebook ADDR]            id and the ids it replaced; with
                                                   its next step, a lead job, checked
    inhand.py done DIR ID                          take an entry off
    inhand.py list DIR                             print the combined view
    inhand.py export DIR [--at T] [--if-version N] [--out OUT]
                                                   the write of ordo/session
    inhand.py seed DIR FILE [--at T]               take a stored ordo/session back
    inhand.py job DIR NAME [--made T | --gone]     record a timed job made or ended;
              [--next-run T --bell HH:MM]          with its next run, checked
    inhand.py timed DIR --no-scheduler [--at T]    record that this session holds no
                                                   scheduler tool
    inhand.py timed --plan RULE.json [--max-delay MINUTES]
                                                   print the timed jobs' scheduler
                                                   lines; writes nothing
    inhand.py hold DIR                             this session takes the timed jobs
    inhand.py holds DIR                            print yes (exit 0) where this
                                                   session holds them, else no (exit 1)
    inhand.py comments DIR --read T                record when the page's comments
                                                   were last read
    inhand.py import DIR OLD                       take a list kept before into DIR
    inhand.py reconcile DIR FILE [--at T]          reconcile a list restored from a
                                                   copy with the stored ordo/session

Every mode takes `--session ID`, the session's id, which defaults to
`$CLAUDE_CODE_SESSION_ID`, the id the harness gives the session's shell and
its hooks alike; `--at` defaults to the clock, in UTC.

DIR is the project's durable state directory, `$STATE` (`tools/state.py
where`), and the list is `DIR/inhand.json`: the project's, not one
session's, each entry carrying the id of the session that added it, so that
a new session sees the entries of the one before and may take any of them
off. An entry is in hand (`w<n>`: an act begun that is no job on the board;
a job awaited is the board's, which `list` shows) or, with `--schedule`, on the sitting's schedule
(`s<n>`: a bell tick, a time to come back). `handover` writes the one
entry in hand that is the hand-over, marked `"handover": true`, in the same
locked write that takes off every hand-over standing; `list`, the export
and the hooks show it first and as such, `seed` and `reconcile` keep its
mark from the record, and an entry without the mark is an ordinary entry.
Every writing mode loads,
changes and writes the list under an exclusive lock, whole, raising its
count of changes, `rev`, and stamping its time of change, `changed`; and
refuses where DIR is the project's recorded state directory and is gone,
which is lost and restored (`tools/persist.py restore state`), never made
again empty. Each writing mode also records the list's path in the brief's
directory (`brief.py where`) under the session's id; where there is no
project to brief, or no session's id, it says so and the list is kept all
the same. `list` prints the combined view (`hypo/combined.py`) with no limit of
length, at most 200 rows of a kind with a line for the rest, writing
nothing: the entries with their ages and sessions, the timed jobs
and who holds them; the board's jobs not done in DIR's `board.json`, read
without its lock, its standing lease (never the token) and its restore
mark, and the list's; and the helpers the hooks recorded as started and not
yet ended, this session's and those another session did not see end. A
store that cannot be read is said in one line and the rest printed; `list`
then still exits 0, but 2, with the reason on stderr too, where the list
is the principal store's and cannot be had from it. `export` prints the one write that keeps the
list in the page's store, `{"op": "set", "collection": "ordo", "doc_id":
"session", "data": {at, rev, changed, in_hand, schedule, jobs, holder,
scheduler, comments_read}}`; with `--out OUT` it writes instead the
document to `OUT/session.json` and the batch naming it by `file_path` to
`OUT/batch.json`, for `ArtifactData` to send as written, and prints the
batch's path. `seed` reads such a document back (as `get` saves it) where
it is the newer, the list becoming the record's, and refuses where the list
changed after the record was written.
`handover --next-lead --question FILE --id ID --notebook ADDR` names
the hand-over's next step, a `lead` job of that question: before anything
is written it runs `lead.py job --dry-run` with those fields, from this
tool's own directory by a fixed argument list and no shell, and where that
exits non-zero it prints what it printed and refuses, writing nothing, so
that the hand-over standing before stands (write it again without the step,
its words naming the refusal as the next thing owed). Where the dry run
passes the step is stored with the hand-over as an object, `next: {tool:
"lead.job", checked_at, question, id, notebook}`, exported, seeded and
reconciled with it, validated on every load (one that does not validate is
kept only as `dropped`), and printed by `list` and the hooks as words
rebuilt from its fields. Nothing runs it: a dry run passing says the job
could be added then, not later.
`job` records one of the sitting's timed jobs, `bell-check` or
`evening-seal`, made at `--made` (the clock by default, never ahead of it)
by this session, which then holds them (refused while another holds
them), or with `--gone` no longer standing; with `--next-run T`, the job's
next run as the scheduler reported it on making it, and `--bell HH:MM`, the
bell it serves, it refuses, recording nothing, an `evening-seal` whose next
run is not before the nearest occurrence of that bell and a `bell-check`
whose next run is before it, and records both where it does not; `hold` makes this session the holder and drops the record of the
jobs another made, so that each of those, reading `holds`, does nothing.
`timed --plan RULE.json` reads a saved `ordo/rule` (as `get` saves it) and
prints, writing nothing and taking no DIR, a line of what it assumes (the
scheduler delays a recurring job by at most `--max-delay` minutes, 30 by
default; cron runs in this machine's local time, taken to be the Rule's),
then one line a scheduler job, `<job name>\t<cron line>\t<words>`: the bell
check 7 minutes after each bell, the evening seal 7 + the delay minutes
before each Rule day's last bell, on the calendar weekday each falls on;
lines of one job that share a minute and weekdays share a cron line. The
seal's words, `before the HH:MM bell: seal only where the clock reads
before HH:MM`, go into its prompt. A job name is one record for all its
lines, and absent where any line of its plan is.
Where the record is the store and it holds this project's list, every mode is
of the store's rows and the list's file is neither read nor written; run it
there as `principal inhand <mode> DIR …`. A write that finds another came
between is made again on the list read anew, three times in all, then exits 3.
A record that cannot be told is one `RECORD-FAULT` line on stderr and exit 2.
After `persist.py restore state` the list carries the mark of a restore not
yet reconciled (`DIR/UNRECONCILED`): every writing mode still works and
keeps the mark, `export` and `seed` refuse, and only `reconcile` clears it,
entry by entry against the stored `ordo/session` where that was written
after the copy: what the record holds is in hand, what the copy held and
the record does not was finished and stays finished, and what was written
after the restore is kept. `import` takes OLD, a list kept before at `<a sitting's
scratch>/speaker/inhand.json` (or that directory), into DIR, each entry with
its words, its time and the session given. Exit 1 on a refusal.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import atomic, brief, cli, combined, inhand, record, state  # noqa: E402
from store import roles  # noqa: E402

cli.quiet_pipe()


def _brief_dir():
    root = brief.project_root(os.getcwd(), os.environ)
    if not root:
        return None, "no project to brief here"
    try:
        return brief.brief_dir(root, os.environ), ""
    except brief.Refused as exc:
        return None, exc.args[0][0]


def _register(directory: str, session) -> None:
    where, why = _brief_dir()
    path = inhand.pointer(where, session) if where else None
    if not path:
        print("the list is kept, and no hook will find it: %s"
              % (why or "the session's id is not known (--session)"), file=sys.stderr)
        return
    inhand._private(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(os.path.realpath(inhand.path_of(directory)) + "\n")


def _write_out(out: str, write: dict) -> str:
    """The document to OUT/session.json and the batch naming it to
    OUT/batch.json, the batch last."""
    if not os.path.isabs(out):
        raise inhand.Refused("the out directory is named by an absolute path")
    inhand._private(out)
    doc = os.path.join(out, "session.json")
    entry = {k: v for k, v in write.items() if k != "data"}
    entry["file_path"] = doc
    for path, body in ((doc, write["data"]), (os.path.join(out, "batch.json"), [entry])):
        atomic.write_json(path, body)
    return os.path.join(out, "batch.json")


def _lost(directory: str) -> Optional[str]:
    """Where ``directory`` is the project's recorded `$STATE` and is gone,
    why it is not made again here."""
    root = brief.project_root(os.getcwd(), os.environ)
    home = state.recorded(root, os.environ) if root else None
    if home and os.path.realpath(directory) == os.path.realpath(home) \
            and not os.path.isdir(home):
        return ("the state directory %s is recorded and is gone: it is lost, and is not made "
                "again empty; restore it (tools/persist.py restore)" % home)
    return None


WRITING = ("add", "handover", "done", "job", "timed", "hold", "comments", "import", "seed",
           "reconcile")


#: what a refused hand-over prints last
OLD_STANDS = ("the hand-over is not written, and the one standing before stands: write the "
              "hand-over again without --next-lead, its words naming this refusal as the next "
              "thing owed")
#: the most of a dry run's output a refusal prints
SHOWN_RUN = 4000


def _next_lead(args):
    """The next step a hand-over names with --next-lead, checked by the dry
    run of `lead.py job`, run from this tool's own directory by a fixed
    argument list, no shell, before the list's lock is taken (lead.py takes
    none of the list's files). Returns (step or None, exit code)."""
    given = [args.question, args.jid, args.notebook]
    if not args.next_lead:
        if any(given):
            print("REFUSED: --question, --id and --notebook go with --next-lead; %s"
                  % OLD_STANDS, file=sys.stderr)
            return None, 1
        return None, 0
    if not all(given):
        print("REFUSED: --next-lead takes --question, --id and --notebook; %s" % OLD_STANDS,
              file=sys.stderr)
        return None, 1
    question = os.path.abspath(args.question)
    argv = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead.py"),
            "job", "--dry-run", "--question", question, "--id", args.jid,
            "--notebook", args.notebook]
    try:
        done = subprocess.run(argv, cwd=os.getcwd(), capture_output=True, text=True,
                              timeout=120)
        code, said = done.returncode, (done.stdout + done.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        code, said = 1, "the dry run could not be run: %s" % exc
    if code != 0:
        print("REFUSED: the next step's dry run (lead.py job --dry-run) exited %d:\n%s\n%s"
              % (code, said[:SHOWN_RUN], OLD_STANDS), file=sys.stderr)
        return None, 1
    step = {"tool": "lead.job", "checked_at": inhand.now(), "question": question,
            "id": args.jid, "notebook": args.notebook}
    if not isinstance(inhand.next_step(step), dict):
        print("REFUSED: the next step's fields are not each a line of text; %s" % OLD_STANDS,
              file=sys.stderr)
        return None, 1
    return step, 0


def _write(args, step) -> int:
    """The change of a writing mode, under the list's lock: what it prints is
    printed once the list is written. In the store it is made again, on the
    list read anew, where another write came between."""
    with inhand.locked(args.dir):
        again = None
        for _ in range(inhand.STORE_TRIES):
            try:
                said = _write_once(args, step, again)
                break
            except roles.Stale as exc:
                again = exc.attempt
        else:
            print("REFUSED: another write came between the read and the write %d times; nothing "
                  "was written: read the list again and try once more (attempt %s)"
                  % (inhand.STORE_TRIES, again), file=sys.stderr)
            return roles.Stale.code
        in_store = inhand.kept(args.dir)
    print(said)
    if not in_store:                        # a list in the store is found by its project
        _register(args.dir, args.session)
    return 0


def _write_once(args, step, again=None) -> str:
    """Read the list, make the change, write it; the words that say it."""
    data = inhand.load(args.dir)
    stamp = getattr(args, "at", None) or inhand.now()
    if args.mode == "add":
        said = inhand.add(data, args.words, args.at, args.schedule, args.session)
    elif args.mode == "handover":
        eid, gone = inhand.handover(data, args.words, args.at, args.session, step)
        said = "%s%s" % (eid, ", replacing " + " ".join(gone) if gone else "")
    elif args.mode == "done":
        said = "done: %s" % inhand.done(data, args.id)["id"]
    elif args.mode == "job":
        made = None if args.gone else (args.made or inhand.now())
        inhand.job(data, args.name, made, args.session, args.next_run, args.bell)
        said = "%s: %s%s" % (args.name, "gone" if args.gone else "made " + made,
                             "; next run %s, the %s bell" % (args.next_run, args.bell)
                             if args.next_run or args.bell else "")
    elif args.mode == "timed":
        inhand.no_scheduler(data, args.session, args.at)
        said = "no scheduler: the timed jobs are not kept by session %s" % args.session
    elif args.mode == "hold":
        inhand.hold(data, args.session)
        said = "held by session %s" % args.session
    elif args.mode == "comments":
        inhand._not_ahead(args.read, "the time the comments were read")
        data["comments_read"] = args.read
        said = "comments read at %s" % args.read
    elif args.mode == "import":
        old = args.old
        if os.path.isdir(old):
            old = inhand.path_of(old)
        if os.path.realpath(old) == os.path.realpath(inhand.path_of(args.dir)):
            raise inhand.Refused("the old list is the list itself")
        with open(old, encoding="utf-8") as fh:
            kept = json.load(fh)
        added = inhand.merge_old(data, kept, args.session)
        said = "%d entry(ies) taken in%s" % (len(added),
                                             ": " + " ".join(added) if added else "")
    else:
        with open(args.file, encoding="utf-8") as fh:
            stored = json.load(fh)
        if not isinstance(stored, dict):
            raise inhand.Refused("%s is not a stored ordo/session" % args.file)
        mark = inhand.unreconciled(args.dir)
        if args.mode == "reconcile":
            if mark is None:
                raise inhand.Refused("the list carries no mark of a restore; nothing "
                                     "to reconcile")
            added = inhand.reconcile(data, stored, mark, args.at, args.session)
            inhand.changed(data, getattr(args, "at", None) or inhand.now())
            inhand.save(args.dir, data, again)
            os.remove(os.path.join(args.dir, inhand.UNRECONCILED))
            return "reconciled: %d entry(ies) taken back%s" % (
                len(added), ": " + " ".join(added) if added else "")
        if mark is not None:
            raise inhand.Refused("the list was restored and is not yet reconciled: "
                                 "reconcile it (inhand.py reconcile), not seed")
        added = inhand.seed(data, stored, args.at, args.session)
        said = "%d entry(ies) taken back%s" % (len(added),
                                               ": " + " ".join(added) if added else "")
    inhand.changed(data, stamp)
    inhand.save(args.dir, data, again)
    return said


def _plan(path: str, max_delay: int) -> int:
    """`timed --plan`: the scheduler lines of the timed jobs from a saved
    `ordo/rule`, writing nothing."""
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        got = inhand.stored(got)
        if not got:
            raise inhand.Refused("%s holds no Rule" % path)
        lines = inhand.plan_lines(got, max_delay)
    except (OSError, ValueError, inhand.Refused) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    print("\n".join(lines))
    if len(lines) == 1:
        print("# the Rule rings no bell: no timed job to make")
    return 0


def _fault(directory):
    """Why the list or the board of ``directory`` cannot be had from the
    record: a fault of the flag or a store that cannot be read; None where
    they can. The view says it among its lines and never raises; `list` exits
    2 by it. A file that does not read is the view's to say, as before."""
    try:
        inhand.raw(directory)
    except (record.RecordFault, inhand.Refused) as exc:
        return exc
    except (OSError, ValueError):
        pass
    return None


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("add")
    p.add_argument("dir")
    p.add_argument("words")
    p.add_argument("--at")
    p.add_argument("--schedule", action="store_true")
    p = sub.add_parser("handover")
    p.add_argument("dir")
    p.add_argument("words")
    p.add_argument("--at")
    p.add_argument("--next-lead", action="store_true")
    p.add_argument("--question")
    p.add_argument("--id", dest="jid", metavar="ID")
    p.add_argument("--notebook", metavar="ADDR")
    p = sub.add_parser("done")
    p.add_argument("dir")
    p.add_argument("id")
    p = sub.add_parser("list")
    p.add_argument("dir")
    p = sub.add_parser("export")
    p.add_argument("dir")
    p.add_argument("--at")
    p.add_argument("--if-version", type=int)
    p.add_argument("--out")
    p = sub.add_parser("job")
    p.add_argument("dir")
    p.add_argument("name")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--made")
    g.add_argument("--gone", action="store_true")
    p.add_argument("--next-run", metavar="T")
    p.add_argument("--bell", metavar="HH:MM")
    p = sub.add_parser("timed")
    p.add_argument("dir", nargs="?")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--no-scheduler", action="store_true")
    g.add_argument("--plan", metavar="RULE.json")
    p.add_argument("--max-delay", type=int, default=inhand.MAX_DELAY, metavar="MINUTES")
    p.add_argument("--at")
    p = sub.add_parser("hold")
    p.add_argument("dir")
    p = sub.add_parser("holds")
    p.add_argument("dir")
    p = sub.add_parser("comments")
    p.add_argument("dir")
    p.add_argument("--read", required=True)
    p = sub.add_parser("import")
    p.add_argument("dir")
    p.add_argument("old")
    p = sub.add_parser("seed")
    p.add_argument("dir")
    p.add_argument("file")
    p.add_argument("--at")
    p = sub.add_parser("reconcile")
    p.add_argument("dir")
    p.add_argument("file")
    p.add_argument("--at")
    for sp in sub.choices.values():
        sp.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    args = ap.parse_args(argv)
    if hasattr(args, "at") and not args.at:
        args.at = inhand.now()
    if args.mode == "timed" and args.plan:
        return _plan(args.plan, args.max_delay)
    if not args.dir or not os.path.isabs(args.dir):
        print("REFUSED: the directory is named by an absolute path", file=sys.stderr)
        return 1
    if args.mode == "job" and args.gone and (args.next_run or args.bell):
        print("REFUSED: --next-run and --bell go with a job made, not --gone", file=sys.stderr)
        return 1
    step = None
    if args.mode == "handover":
        step, code = _next_lead(args)
        if code:
            return code
    try:
        lost = _lost(args.dir)
        if lost:
            raise inhand.Refused(lost)
        if args.mode == "list":
            where, _ = _brief_dir()
            root = brief.project_root(os.getcwd(), os.environ)
            home = state.recorded(root, os.environ) if root else None
            ours = bool(home) and os.path.realpath(home) == os.path.realpath(args.dir)
            fault = _fault(args.dir)
            sys.stdout.write(combined.view(
                inhand.path_of(args.dir), args.session or "", where, args.dir,
                inhand.path_of(args.dir), project=ours, others=True,
                home=args.dir if ours else None, limit=None))
            return record.say(fault) if fault else 0
        if args.mode not in WRITING:
            data = inhand.load(args.dir)
            if args.mode == "holds":
                if inhand.holds(data, args.session):
                    print("yes")
                    return 0
                print("no: the timed jobs are held by session %s" % (data.get("holder") or "-"))
                return 1
            mark = inhand.unreconciled(args.dir)
            if mark is not None:
                raise inhand.Refused(
                    "the list was restored from a copy of %s and is not yet reconciled with the "
                    "session record; an export now would drop what the record holds: reconcile "
                    "it first (inhand.py reconcile)" % (mark.get("copy_at") or "an unknown time"))
            write = inhand.export(data, args.at, args.if_version)
            if not args.out:
                print(json.dumps(write, sort_keys=True))
                return 0
            print(_write_out(args.out, write))
            return 0
        return _write(args, step)
    except record.RecordFault as exc:
        return record.say(exc)
    except (inhand.Refused, ValueError, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
