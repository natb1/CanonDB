#!/usr/bin/env python3
"""offsite.py check|last: say how the machine's nightly backup, which carries the store's copies offsite, last ended.

    offsite.py check
    offsite.py last

The machine's own nightly backup takes the folder of the store's dated copies
offsite with everything else it carries. Nothing here starts it, waits for it
or writes anything: each mode looks once at its unit, by `systemctl show`
(`hypo/offsite.py`), and prints one line. `check` is a sitting's close: how the
last run ended and when, and that this close's copy goes with the next run; it
never says that this close's copy went. `last` is the next sitting's open: the
copies made before the last good run began went with it.

The unit is the one named in `hypo/offsite.py`, or the one the environment's
`PRINCIPAL_NIGHTLY_UNIT` names. No outcome is a reason to hold a close.

Exit 0: the last run ended well, no more than 36 hours ago.
Exit 1: it failed, or none ended or has gone on for 36 hours, or none is
known, or the unit is not installed or cannot be read; or `REFUSED:`, on stderr.
Every mode refuses where it is run under an absent mount.
Exit 2: it cannot be told where the record is (`RECORD-FAULT`).
Exit 3: a run is under way.
Exit 4: there is nothing to look for: the record is not the store.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import cli, offsite, record  # noqa: E402

cli.quiet_pipe()


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode in ("check", "last"):
        sub.add_parser(mode)
    args = ap.parse_args(argv)
    try:
        if record.which() != record.STORE:
            print("nothing to look for: the record is not the store")
            return offsite.NOTHING
        got = (offsite.check if args.mode == "check" else offsite.last)(offsite.look(offsite.unit()))
    except record.RecordFault as exc:
        return record.say(exc)
    except (offsite.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    print(got.text)
    return got.code


if __name__ == "__main__":
    sys.exit(main())
