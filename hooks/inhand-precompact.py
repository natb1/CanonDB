#!/usr/bin/env python3
"""The work in hand, put into what a compaction reads.

A PreCompact hook (triggers `manual` and `auto`), installed by the plugin.
The harness takes this hook's output into the instructions of the
compaction's summary, so what it prints lands in the compaction's input: the
work in hand of the project, kept in its state directory (`tools/inhand.py`)
or, where none is recorded, this session's own list, the path of that file, and the combined view
`brief-session.py inhand` prints (`hypo/combined.py`): the list as it stands, the board's jobs not
done with a standing lease and restore mark, and the helpers the hooks recorded as started and not
yet ended, each with its age, and, where a sitting is open, which steps of its opening are done
(`tools/progress.py status`), said as a record of what is pending and holding no instruction. It
reads and writes nothing else. After the compaction `brief-session.py inhand` prints the
list back from the file, so nothing in hand rests on the summary alone.

Only the speaking session's own compaction is given it: where the input
carries an agent id (a helper's), names a kind the allow-list gives less
than all, or cannot be read, nothing is printed. Fail open, in one line: where the project names no notebook nothing is
printed; where no list is kept, that is said. It never blocks a compaction.
"""

from __future__ import annotations

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def speaking(b, call) -> bool:
    """Whether the hook fires in the speaking session's own turn: an input
    that parsed, with no agent id, whose agent type (where the session was
    started as one) is given all."""
    return bool(call) and not call.get("agent_id") \
        and b.side_for(call.get("agent_type"), call.get("cwd"), os.environ) == "all"


def main() -> int:
    try:
        raw = sys.stdin.buffer.read()
    except (OSError, ValueError):
        raw = b""
    try:
        b = _load("principal_hookwords", "hookwords.py")
        call = b.call(raw)
        # a helper's compaction, or one that cannot be told apart from it,
        # is given nothing of the session's work in hand
        if not speaking(b, call):
            return 0
        root, directory = b.where(call.get("cwd") or os.getcwd(), os.environ)
        if not root or not directory:
            return 0
        sys.stdout.write(b.inhand_words(directory, call.get("session_id"), root))
    except Exception as exc:  # pragma: no cover - fail open, in one line
        fault = type(exc).__name__ == "RecordFault"      # its own words name no id and no path
        print("The work in hand could not be read: %s" % (exc if fault else type(exc).__name__))
    return 0


if __name__ == "__main__":
    sys.exit(main())
