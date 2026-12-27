#!/usr/bin/env python3
"""state.py where|set|scratch|open|confirm|close|serve|unserve|leave|move: the project's durable state directory, `$STATE`, and the open sitting's `$SCRATCH`.

    state.py where          print the state directory recorded for this
                            project; refuse where none is, and where the
                            one recorded is gone (it is lost: restore it
                            with tools/persist.py restore)
    state.py set DIR|--default
                            record DIR, an absolute path outside every
                            checkout and outside the project, as this
                            project's state directory, and make it; one
                            that stands is taken only where private;
                            --default names <config home>/principal/state/
                            <the project's name>, or <served root>/state/
                            <the project's name> where a served root is set
    state.py open ID [SCRATCH] [--adopt OLD]
                            record the sitting ID open with its scratch, a
                            directory below ~/.claude/jobs/<id>/tmp/, made
                            new, or filled from OLD, the scratch of a
                            sitting under way carried into it; where a
                            served root is set, a new sitting's scratch is
                            <served root>/sittings/ID, SCRATCH left out or
                            naming that; the open sitting opened again is
                            a resume and needs its recorded scratch
                            standing; refuse while another sitting is
                            recorded open
    state.py scratch [--now T]
                            print the open sitting's id, its scratch, and
                            how old the sitting is, one line each; refuse
                            where none is open, where its scratch is
                            gone (it is lost: restore it), and where it
                            carries no marker of the sitting (made again
                            after a loss: move it aside and restore it)
    state.py close [--now T]
                            take the open sitting off the record, and
                            write the copy's record (persist.py) anew
                            with no sitting open, so that no restore
                            records it open again
    state.py confirm [--now T]
                            confirm a sitting a restore recorded open, on
                            resuming it, printing its age; until then
                            `scratch` and `open` refuse it
    state.py serve DIR [--require-mount PATH]
                            record DIR, a location that is itself backed
                            up, as the served root: `set --default` then
                            puts $STATE at DIR/state/<the project's name>
                            and `open` a sitting's scratch at
                            DIR/sittings/<its id>, and nothing of either is
                            copied by the backup; DIR is private to the
                            account (its owner, its mode, an access list
                            it can read), made so where it is new, outside
                            every checkout, the project, ~/.claude and the
                            config home, and not on a network filesystem,
                            on which the board's lock is not safe; PATH,
                            where given, is a mount point at or above DIR,
                            mounted now
    state.py unserve        take the served root off the config; refused
                            while the open sitting's scratch is under it,
                            or a $STATE is recorded under a root that is
                            down (serve to another root likewise)
    state.py leave --confirm ROOT
                            leave a served root whose required mount will
                            not return, at the principal's word, ROOT
                            naming it as the config records it: take it
                            off the config with every $STATE recorded
                            under it and every sitting recorded open with
                            its scratch under it, printing each; nothing
                            on disk is removed; refused while the root is
                            up (unserve is the way then)
    state.py move           move this project's recorded $STATE, and the
                            open sitting's $SCRATCH, into the served root,
                            all or nothing: copied to a temporary sibling,
                            read against the original, renamed into place,
                            the record changed, then the old removed,
                            under one lock; a move cut off is finished by
                            running it again; refused where the place
                            there stands and is not a whole copy; an old
                            directory left by a cut is removed only where
                            the place recorded holds all of it, under the
                            same marker; refused in a checkout, while a
                            coordinator's lease stands on the board, while
                            a job is claimed where $STATE moves, and while
                            a job is queued, claimed or waiting where the
                            open sitting's $SCRATCH moves

The record is kept in `<config home>/principal/state.json`, outside every
repository, keyed by the project's notebook (`hypo.state.project_key`), so
that every checkout of one project finds it. A recorded directory that is
gone is never made again here. Where a served root is set and is down,
its required mount not mounted or the root not standing, every mode but
`serve`, `unserve` and `leave` refuses, reading and writing nothing;
`serve` and `unserve` run, and each refuses to leave a root that is down while a
`$STATE` is recorded under it, and any root while an open sitting's
scratch is under it. Where the state config stands and cannot be read,
every mode refuses before making anything. Exit 1 on a refusal, one `REFUSED:` line;
2 where `move` cannot tell where the board is, in `$STATE` or the store (`hypo.record`).
"""

from __future__ import annotations

import argparse
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, record, state  # noqa: E402

cli.quiet_pipe()


def _age(sid: str, now) -> str:
    """How old the sitting is, by its id: `opened <time>, <n> hours ago`."""
    opened = state.opened_at(sid)
    at = datetime.datetime.fromisoformat(now.replace("Z", "+00:00")) if now \
        else datetime.datetime.now(datetime.timezone.utc)
    if at.tzinfo is None:
        raise state.Refused("--now %s has no offset" % now)
    hours = (at - opened).total_seconds() / 3600
    if hours < 0:
        return "opened %s, ahead of the clock" % opened.strftime("%Y-%m-%dT%H:%MZ")
    return "opened %s, %.1f hours ago" % (opened.strftime("%Y-%m-%dT%H:%MZ"), hours)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    sub.add_parser("where")
    p = sub.add_parser("set")
    p.add_argument("dir", nargs="?")
    p.add_argument("--default", action="store_true")
    p = sub.add_parser("open")
    p.add_argument("id")
    p.add_argument("scratch", nargs="?")
    p.add_argument("--adopt")
    p = sub.add_parser("scratch")
    p.add_argument("--now")
    p = sub.add_parser("close")
    p.add_argument("--now")
    p = sub.add_parser("confirm")
    p.add_argument("--now")
    p = sub.add_parser("serve")
    p.add_argument("dir")
    p.add_argument("--require-mount")
    sub.add_parser("unserve")
    p = sub.add_parser("leave")
    p.add_argument("--confirm", required=True)
    sub.add_parser("move")
    args = ap.parse_args(argv)
    if args.mode == "leave":
        try:
            for line in state.leave(args.confirm, os.environ):
                print(line)
        except (state.Refused, OSError) as exc:
            print("REFUSED: %s" % exc, file=sys.stderr)
            return 1
        print("nothing on disk was removed; what stood under the root is lost to this "
              "account until restored")
        return 0
    if args.mode == "unserve":
        try:
            print("unserved: %s; the state directories recorded under it stay where they are"
                  % state.unserve(os.environ))
        except (state.Refused, OSError) as exc:
            print("REFUSED: %s" % exc, file=sys.stderr)
            return 1
        return 0
    root = brief.project_root(os.getcwd(), os.environ)
    if not root:
        print("REFUSED: no project here names a notebook", file=sys.stderr)
        return 1
    try:
        if args.mode == "serve":
            got = state.serve(args.dir, args.require_mount, os.environ, root)
            print("served: %s%s" % (got["root"], ", requiring the mount %s"
                                    % got["require_mount"] if got["require_mount"] else ""))
            return 0
        state.guard(os.environ)
        if args.mode == "move":
            for line in state.move_in(root, os.environ):
                print(line)
            return 0
        if args.mode == "set":
            if bool(args.dir) == bool(args.default):
                raise state.Refused("name the directory, or --default, and not both")
            print(state.record(root, state.default_dir(root, os.environ) if args.default
                               else args.dir, os.environ))
            return 0
        if args.mode == "open":
            got = state.open_sitting(root, args.id, args.scratch, os.environ, args.adopt)
            print("%s\n%s" % (got["id"], got["scratch"]))
            return 0
        if args.mode == "close":
            sid = state.close_sitting(root, os.environ)["id"]
            print("closed: %s" % sid)
            from hypo import inhand, persist
            path = persist.config_path(os.environ)
            if not os.path.exists(path):
                print("record: no backup is configured, so no copy's record to write")
                return 0
            try:
                where = persist.close_record(persist.load(path), state.project_name(root),
                                             state.project_key(root),
                                             state.recorded(root, os.environ), sid,
                                             args.now or inhand.now())
            except (persist.Refused, OSError) as exc:
                print("REFUSED: the sitting is closed, and the copy's record still names it "
                      "open: %s; run tools/persist.py backup" % exc, file=sys.stderr)
                return 1
            print("record: %s names no sitting open" % where)
            return 0
        if args.mode == "confirm":
            got = state.confirm_sitting(root, os.environ)
            print("confirmed: %s, %s" % (got["id"], _age(got["id"], args.now)))
            return 0
        if args.mode == "scratch":
            got = state.sitting(root, os.environ)
            if not got:
                print("REFUSED: no sitting is recorded open for %s" % root, file=sys.stderr)
                return 1
            if "restored" in got:
                print("REFUSED: the sitting %s was recorded open by a restore of the record of "
                      "%s and is not confirmed (%s): a sitting closed since may be among them; "
                      "confirm it on resuming (tools/state.py confirm), or close it"
                      % (got["id"], got["restored"], _age(got["id"], args.now)),
                      file=sys.stderr)
                return 1
            if not os.path.isdir(got["scratch"]):
                print("REFUSED: the scratch %s of the sitting %s is gone: it is lost, and is "
                      "not made again empty; restore it (tools/persist.py restore)"
                      % (got["scratch"], got["id"]), file=sys.stderr)
                return 1
            if not state.marked(got["scratch"], state.SITTING_KIND):
                print("REFUSED: the scratch %s carries no marker of the sitting: it was made "
                      "again after a loss; move it aside and restore it (tools/persist.py "
                      "restore scratch)" % got["scratch"], file=sys.stderr)
                return 1
            print("%s\n%s\n%s" % (got["id"], got["scratch"], _age(got["id"], args.now)))
            return 0
        print(state.where(root, os.environ))
    except record.RecordFault as exc:
        return record.say(exc)
    except (state.Refused, OSError, ValueError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
