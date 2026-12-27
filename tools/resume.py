#!/usr/bin/env python3
"""resume.py: run the mechanical steps of resuming a sitting, in order, and print what is owed.

    resume.py

Run by its path under `${CLAUDE_PLUGIN_ROOT}/tools/`, from the project,
once the speaker has saved with ArtifactData `get`, `out_dir` set to
`$SCRATCH/speaker`, the documents `ordo/current`, `ordo/session`,
`ordo/rule` and, where it stands, `ordo/ticks-<the Rule day>`, and the
`lines` export to `$SCRATCH/speaker/lines`. It finds the sitting itself as
`tools/state.py scratch` does.

It runs, each by a fixed argv beside it and never from a stored string:
`state.py scratch` and `where`, `progress.py status`, the project's agents
compared with the plugin's, `card.py holds`, `reload.py check --write`
where the card asks for a reload not resolved, `board.py status` with the
line doc of the last probe and `board.py verify`, the work in hand set
against the session record (`inhand.py export` where the list is the
newer), `inhand.py list` and the hand-over's next step as handed over
(never run), `smoke.py status`, `inhand.py hold` and `timed --plan`, and `predictions.py stamp`
over `$SCRATCH/graph.json` into `$SCRATCH/speaker/stamp.txt`.

It prints, in order: what each sub-tool the skill says the speaker reads
printed, whole; the next step handed over, not run; the store writes to
send, by path, in order; the scheduler lines to make; what needs judgment,
every sub-tool failure word for word among it; the steps it marked done
(`agents`, `board` where status and verify run clean and no restore's
mark stands, `smoke`, and `predictions` where the stamp says it marked
it); and what the
speaker owes, each step to mark once done. Every sub-tool's whole output
is kept in `$SCRATCH/speaker/resume/<step>.txt`. Exit 0, or 1 where a
sub-tool failed or a step stopped the run, or 2, with one `RECORD-FAULT` line,
nothing marked and no report, where it cannot be told where the record is. What it writes is in
`hypo/resume.py`; nothing reaches the page's store, the scheduler or the
notebook.
"""

from __future__ import annotations

import argparse
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from hypo import card, cli, record, resume  # noqa: E402

cli.quiet_pipe()


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    # the clock in place of the machine's, for the tests alone
    ap.add_argument("--now", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.now:
        if not card._time(args.now):
            print("REFUSED: --now is not an ISO time with its offset", file=sys.stderr)
            return 2
        now = card._when(args.now)
    else:
        now = datetime.datetime.now().astimezone()
    tools = os.path.dirname(os.path.realpath(__file__))
    try:
        rep = resume.resume(tools, os.getcwd(), dict(os.environ), now,
                            test_clock=bool(args.now))
    except record.RecordFault as exc:
        return record.say(exc)
    for line in rep.lines():
        print(line)
    return 1 if rep.failed or any(h.startswith("resume stopped") for h in rep.head) else 0


if __name__ == "__main__":
    sys.exit(main())
