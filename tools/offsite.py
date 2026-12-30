#!/usr/bin/env python3
"""offsite.py start|check|last: start the offsite copy of the store at a sitting's close, and say whether it went.

    offsite.py start [--unit U] [--state DIR]
    offsite.py check [--wait S] [--every S] [--unit U] [--status-dir DIR] [--copies DIR] [--state DIR]
    offsite.py last  [--status-dir DIR] [--copies DIR] [--state DIR]

`start` is run after the sitting's last write has returned. It keeps the
time and that write in `$STATE/offsite.json` and starts the job without
waiting for it. `check` looks at the job's status once, or until it is
settled or `--wait` seconds are over (the job's contract looks for up to
600), and says saved only where the copy that went is proved to hold that
write (`hypo/offsite.py`, the freshness rule); where a run ended that could
not have carried it, it starts the job once more, never twice. Where `start`
was refused, `check` looks once, waits for nothing and says the start's own
sentence. A job that is not installed is said as that. `last`, at
the next sitting's open, says whether what the last close asked went; it
starts and writes nothing.

`$STATE` is the project's state directory (`tools/state.py where`) unless
`--state` names it; the unit, its status directory and the folder of copies
are the contract's unless named. Each prints one line. No outcome is a
reason to hold a close: the machine's nightly backup carries the same copies.

Exit 0: `start`, the job is started; `check` and `last`, it went offsite.
Exit 1: it did not, or is not known to have; or `REFUSED:`, on stderr. Every
mode refuses where it is run, or is given a path, under an absent mount.
Exit 2: it cannot be told where the record is (`RECORD-FAULT`), nothing done.
Exit 3: `check`, not yet: it runs, or is tried again; look again later.
Exit 4: there is nothing to send or to ask after: the record is not the
store, there is no folder of copies, or no close has asked.
"""

from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import brief, cli, offsite, record, state  # noqa: E402
from store import paths  # noqa: E402

cli.quiet_pipe()


def seconds(text: str) -> float:
    got = float(text)
    if not math.isfinite(got) or got < 0:
        raise ValueError(text)
    return got


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode in ("start", "check", "last"):
        p = sub.add_parser(mode)
        p.add_argument("--state")
        if mode != "last":
            p.add_argument("--unit", default=offsite.UNIT)
        if mode != "start":
            p.add_argument("--status-dir", default=offsite.STATUS_DIR)
            p.add_argument("--copies")
        if mode == "check":
            p.add_argument("--wait", type=seconds, default=0)
            p.add_argument("--every", type=seconds, default=5)
    args = ap.parse_args(argv)
    try:
        if args.mode != "last":
            offsite.unit_name(args.unit)
        at_store = record.which() == record.STORE       # a fault stops every mode before it does anything
        if args.mode == "start" and not at_store:
            print("nothing sent: the record is not the store")
            return offsite.NOTHING
        home = args.state or state.where(brief.project_root(os.getcwd(), os.environ), os.environ)
        if args.mode == "start":
            got = offsite.ask(home, args.unit)
        elif args.mode == "check":
            got = offsite.check(home, args.unit, args.status_dir, args.copies or paths.backup_dir(), args.wait,
                                args.every)
        else:
            got = offsite.last(home, args.status_dir, args.copies or paths.backup_dir())
    except record.RecordFault as exc:
        return record.say(exc)
    except (offsite.Refused, state.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    print(got.text)
    return got.code


if __name__ == "__main__":
    sys.exit(main())
