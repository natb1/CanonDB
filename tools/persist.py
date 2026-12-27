#!/usr/bin/env python3
"""persist.py backup|restore|restored|remade: mirror `$STATE`, the open sitting's `$SCRATCH` and the configured sources into the configured destination, and copy a lost one back, mark one brought back by another road, or begin the copy of a `$STATE` made again.

    persist.py backup [--config FILE] [--state DIR] [--now T]
    persist.py restore config --destination DIR
    persist.py restore state|scratch [--config FILE] [--now T]
    persist.py restored state|scratch [--copy-at T] [--again]
    persist.py remade state [--config FILE] [--now T]

The config, `<config home>/principal/persist.json` unless `--config` names
another, is `{"destination": …, "sources": […], "require_mount": …}`
(`hypo/persist.py`). `$STATE` is the project's state directory as
`tools/state.py where` would name it (recorded, standing or not) unless
`--state` names it, and the open sitting's `$SCRATCH`, where one is
recorded, is a source too. Every copy stands under
`<destination>/<project>/`: `state`, `sittings/<the sitting's id>`, and
each other source by its name, each with its time beside it,
`<the copy>.at`; and `record.json`, the project's entry of the state config
and the backup's config, so that a new home can take them back.

`backup` mirrors each source, rsync's way: everything copied, a file
copied again where its size or time differs, what the source no longer
holds removed, directories 0700 and files 0600, symbolic links neither
followed nor copied. A source is skipped and named, the others mirrored,
and the run exits 1 with no time written, where it is missing, empty or
without the marker its tool writes; where its marker is not the copy's (a
directory made again after a loss); where a restore into it is under way
or was cut off; and where mirroring it would remove from its copy more than
three files and more than half of the copy's. It never removes another
sitting's or another project's copy. Refused, with nothing written, where
`require_mount` is given and is not mounted or the destination's parent is
not under it, where a source and the destination overlap, or where the
destination is not private to the account: not its own, or open to the
group or others by its mode or an access list. On success it writes the
time, `--now` or the clock, to `LAST-BACKUP` in the project's copy and in
`$STATE`, and prints a line a source.

`restore config --destination DIR` takes the project's record from the
copy at DIR back into a home that has lost it: the state directory and the
open sitting into the state config, each only where none is recorded, and
the backup's config where none stands; then `restore state` and `restore
scratch` bring each back by the name the record gives. `restore state`
copies `<destination>/<project>/state` back to the recorded `$STATE`, and
`restore scratch` copies `<destination>/<project>/sittings/<id>` back to the
open sitting's recorded `$SCRATCH`; each only where that directory is
missing, never over one that stands, into a temporary sibling renamed into
place only once whole, so that a restore cut off leaves nothing there and
the next removes what it left. Each prints the time of the copy it restored
from, and records it in `RESTORED` in what it restored, with the time of
the restore. A restored `$STATE` carries the board's mark of a restore
too, `BOARD-RESTORED`, whether the copy holds a board or not, which only
`tools/board.py reconcile` clears and while which `add`, `claim`, `init`
and `import` refuse.

`--now`, where given, is an ISO 8601 UTC time ending in Z, as the board
reads one (`hypo.board.is_time`); any other is refused.

`restored state [--copy-at T]` is run after `$STATE` was brought back by
any road other than `restore state`, a served location's own backup among
them, and only at the principal's word that it was: it copies nothing, and
writes into the recorded `$STATE` the marks a restore leaves, with the
clock's time as the restore's, in this order, so that one cut off leaves
the board's bar standing: the board's (`BOARD-RESTORED`); the list's mark
not yet reconciled (`UNRECONCILED`); `RESTORED`, `<T or -> <now>`; and,
with `--copy-at`, `LAST-BACKUP` the copy's time, as a restore stamps it.
`tools/inhand.py reconcile`, `tools/board.py reconcile` and `tools/lead.py`
then read it as after `restore state`. `--copy-at` is the time of the
copy, where the principal knows it, an ISO 8601 UTC time ending in Z no
later than the clock. Only a run cut off is completed by a run again (the
board's mark alone, or with the list's, and `RESTORED` absent or older),
with the standing mark's times, which it prints; a `--copy-at` that
disagrees with them is refused. Refused where the list's mark stands
without the board's (reconcile the list), where the board's mark stands
with `RESTORED` at its time (the run finished), and where `RESTORED` stands
with no mark, an earlier restore reconciled, unless `--again` says, at the
principal's word, that this is a second restore.
`restored scratch [--copy-at T]` writes into the open sitting's `$SCRATCH`
the one mark `restore scratch` leaves, `RESTORED`, copying nothing, so
that `tools/continuity.py check` notes the restore.

Where the state config names a served root (`tools/state.py serve`),
`$STATE` and the open sitting's `$SCRATCH` are served from that root, which
is itself backed up, and `backup` decides for each by where it stands:
one under the root is not copied and is said to be served, one outside it
is copied as where no root is set (with no config, the run refuses as it
does then); the other sources are mirrored where a config names a
destination, and `$STATE/LAST-BACKUP` is written only where `$STATE` was
copied. Where both stand under the root and no config stands, it copies
nothing, prints that the state is served, and exits 0. Every mode refuses,
reading and writing nothing, while the served root's required mount is
not mounted. Exit 1 on a refusal, one `REFUSED:` line.

Where the record is the store (`hypo/record.py`), `backup` mirrors the files
as they stand, those the switch set aside (`<name>.aside-<stamp>`) among
them. `restore state` is refused where the store keeps the project's files,
the rows standing there and the directory made again, empty, mode 0700, and
`remade state` being the way back; where the copy holds a file of the
project that was left on files, it is restored as ever, and what the copy
holds of the others comes back set aside, never in its place; so does the
progress of a sitting under `restore scratch`. `restored state` marks only
what is a file, and is refused where neither the board nor the list is.

`remade state` is run once such a `$STATE`, gone while the store keeps its
files, was made again by hand, empty, mode 0700 (`mkdir -m 700`): it marks
the directory where it carries no marker, renames the old copy,
`<destination>/<project>/state`, to `state.aside-<stamp>` beside it, its time
with it, mirrors the directory and writes the time, `--now` or the clock,
beside the copy and to `$STATE/LAST-BACKUP`. The old copy stands byte for
byte, is never removed, and is put back by renaming it again; `backup` never
sets one aside. A run cut off is completed by a run again; where no copy
stands and the newest aside is of a run that finished, that is what is said.
Refused, with nothing written, where another run of it is under way; where
the record is not the store or the store keeps none of the project's files;
where the copy holds a file of the project that was left on files (`restore
state` is the way back); where the directory is missing, not private, or
holds anything but its marker, a second run among these; where no copy
stands; where `$STATE` is served; and where the destination is refused as
`backup` refuses it.
Where it cannot be told where the record is, every mode prints
`RECORD-FAULT`, does nothing and exits 2.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import atomic, board, brief, cli, inhand, persist, record, state  # noqa: E402

cli.quiet_pipe()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("backup")
    p.add_argument("--config")
    p.add_argument("--state")
    p.add_argument("--now")
    p = sub.add_parser("restore")
    p.add_argument("what", choices=("config", "state", "scratch"))
    p.add_argument("--config")
    p.add_argument("--destination")
    p.add_argument("--now")
    p = sub.add_parser("restored")
    p.add_argument("what", choices=("state", "scratch"))
    p.add_argument("--copy-at")
    p.add_argument("--again", action="store_true")
    p = sub.add_parser("remade")
    p.add_argument("what", choices=("state",))
    p.add_argument("--config")
    p.add_argument("--now")
    args = ap.parse_args(argv)
    try:
        if getattr(args, "now", None) is not None and not board.is_time(args.now):
            raise persist.Refused("--now %r is not an ISO 8601 UTC time ending in Z" % args.now)
        root = brief.project_root(os.getcwd(), os.environ)
        if not root:
            raise persist.Refused("no project here names a notebook")
        project = state.project_name(root)
        at = getattr(args, "now", None) or inhand.now()
        served = state.guard(os.environ)
        record.which()                          # a fault stops every mode before it does anything
        if args.mode == "remade":
            home = state.where(root, os.environ)
            path = args.config or persist.config_path(os.environ)
            inside = served and state.under_served(os.path.abspath(home), served,
                                                   state.SERVED_STATE)
            if persist.held(home) and (inside or not os.path.exists(path)):
                raise persist.Refused("%s, so no copy of $STATE is set aside: tools/state.py set "
                                      "%s marks the directory made again" % (
                                          "$STATE is served from %s and is not copied"
                                          % served["root"] if inside else
                                          "no backup is configured: %s is missing" % path, home))
            aside, held, copy, older = persist.remade(persist.load(path), project, home, at)
            print("set aside, whole and never removed: %s, %d file(s)" % (aside, held) if aside
                  else "no copy stands; an older aside does, and is left as it is: %s, %d file(s)"
                  % (older, held) if older
                  else "the old copy was set aside by a run cut off; completed")
            print("the copy begun anew at %s: %s, of %s" % (at, copy, home))
            return 0
        if args.mode == "restored" and args.what == "scratch":
            open_ = state.sitting(root, os.environ)
            if not open_:
                raise persist.Refused("no sitting is recorded open for this project")
            path = persist.mark_scratch_restored(open_["scratch"], args.copy_at, at)
            print("written: %s" % path)
            print("marked restored at %s, %s, nothing copied" % (
                at, "from a copy of %s" % args.copy_at if args.copy_at
                else "no copy time recorded"))
            return 0
        if args.mode == "restored":
            home = state.where(root, os.environ)
            paths, at_written, copy_written = persist.mark_restored_elsewhere(
                home, args.copy_at, at, args.again)
            for path in paths:
                print("written: %s" % path)
            print("marked restored at %s, %s, nothing copied" % (
                at_written, "from a copy of %s" % copy_written if copy_written
                else "no copy time recorded"))
            kept = persist.kept_files(persist.STATE_NAME, home)
            if "inhand" not in kept:
                print("not yet reconciled: tools/inhand.py reconcile %s <the stored "
                      "ordo/session>, before the list is exported" % home)
            if "board" in kept:
                return 0
            print("board not yet reconciled: tools/board.py reconcile --by <the sitting's id> "
                  "supersedes every job not done or failed, and add, claim, init and import "
                  "refuse until then")
            return 0
        if args.mode == "restore" and args.what == "config":
            if not args.destination or not os.path.isabs(args.destination):
                raise persist.Refused("restore config takes --destination, an absolute path")
            rec = persist.read_record(args.destination, project)
            got = state.adopt_record(root, rec, os.environ)
            print("recorded: state %s" % got["state"])
            if got.get("sitting"):
                print("recorded: sitting %s, scratch %s, restored and to be confirmed "
                      "(tools/state.py confirm)" % (got["sitting"]["id"],
                                                    got["sitting"]["scratch"]))
            path = args.config or persist.config_path(os.environ)
            if not os.path.exists(path) and isinstance(rec.get("persist"), dict):
                state.private(os.path.dirname(path))
                atomic.write_json(path, rec["persist"])
                print("recorded: the backup's config at %s" % path)
            return 0
        open_ = state.sitting(root, os.environ)
        path = args.config or persist.config_path(os.environ)
        home = getattr(args, "state", None) or state.recorded(root, os.environ)
        state_served = bool(served and home and state.under_served(
            os.path.abspath(home), served, state.SERVED_STATE))
        scratch_served = bool(served and open_ and state.under_served(
            open_["scratch"], served, state.SERVED_SITTINGS))
        if args.mode == "backup" and served and state_served \
                and (scratch_served or not open_) and not os.path.exists(path):
            print("nothing copied: $STATE%s served from %s, which is itself backed up, and no "
                  "other source is configured" % (" and the open sitting's $SCRATCH are"
                                                    if open_ else " is", served["root"]))
            return 0
        config = persist.load(path)
        if args.mode == "restore":
            if args.what == "state":
                target = state.recorded(root, os.environ)
                if not target:
                    raise persist.Refused("no state directory is recorded for this project "
                                          "(tools/persist.py restore config)")
                name = persist.STATE_NAME
            else:
                if not open_:
                    raise persist.Refused("no sitting is recorded open for this project "
                                          "(tools/persist.py restore config)")
                target, name = open_["scratch"], os.path.join(persist.SITTINGS, open_["id"])
            c, when = persist.restore(config, project, name, target, at)
            print("restored %s from the copy of %s: %d file(s), %d link(s) or special "
                  "file(s) not copied" % (target, when or "an unknown time", c["copied"],
                                          c["links"]))
            for there in c.get("aside", ()):
                print("set aside, the store holding it: %s" % there)
            kept = persist.kept_files(name, target)
            if args.what == "state" and "inhand" not in kept:
                print("not yet reconciled: what the page's session record gained after that "
                      "copy is taken back with tools/inhand.py reconcile %s <the stored "
                      "ordo/session>, before the list is exported" % target)
            if args.what == "state" and "board" not in kept:
                print("board not yet reconciled: a job done after that copy reads as not "
                      "done; tools/board.py reconcile --by <the sitting's id> supersedes "
                      "every job not done or failed, and add, claim, init and import refuse "
                      "until then")
            return 0
        if served and state_served:
            said, skipped = persist.backup(config, home, at, project, open_,
                                           {"key": state.project_key(root)},
                                           served=served["root"], state_served=True,
                                           scratch_served=scratch_served)
            for line in said + skipped:
                print(line)
            if skipped:
                print("FAILED: %d source(s) skipped; no time written" % len(skipped),
                      file=sys.stderr)
                return 1
            return 0
        if not home:
            raise persist.Refused("no state directory is recorded for this project "
                                  "(tools/state.py set)")
        if not os.path.isabs(home):
            raise persist.Refused("the state directory is named by an absolute path")
        said, skipped = persist.backup(config, home, at, project, open_,
                                       {"key": state.project_key(root)},
                                       served=served["root"] if served else None,
                                       scratch_served=scratch_served)
        for line in said:
            print(line)
        for line in skipped:
            print(line)
        if skipped:
            print("FAILED: %d source(s) skipped; no time written" % len(skipped),
                  file=sys.stderr)
            return 1
    except record.RecordFault as exc:
        return record.say(exc)
    except (persist.Refused, state.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
