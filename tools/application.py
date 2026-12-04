#!/usr/bin/env python3
"""application.py replace|insert|delete|mend — write one application in place.

    application.py replace READ --block ID [--what T] [--link T] [--note T] [--standing S] [--clause T]
    application.py insert READ --after ID --name N --what T --thesis T --link T --standing S [--note T]
    application.py delete READ --heading ID --line ID
    application.py mend READ --heading ID

READ is a saved ``search`` or ``view`` result of the tab (the tool's JSON, or
its xml alone; `-` for stdin). Prints the ``ops`` of one prose ``update`` as
JSON; the old and new line go to stderr. Refuses (exit 1) a read whose block
does not hash to the ``h`` the document printed, a line that does not
round-trip through the renderer, or a standing outside the vocabulary.

An inserted line carries the discharge clause the renderer derives, and
nobody gives it: it is read off the question line and the state of the
answer ``--thesis`` names, so READ is the tab's view, which holds both. On a
tab with no Applications section the insert opens it, and refuses an
``--after`` that is not the last block before Works, Cited by or Hinge.

``mend`` makes one line again of an application whose line was broken
across blocks — a first paragraph holding the description alone, lists
under it, and a last paragraph holding the rest, from the answer's mark on,
any notes after it staying where they are —
which ``replace`` and ``delete`` refuse as no application line. READ is the
tab's view; the first paragraph is replaced by the whole line the renderer
builds from the parts found, the lists stay under it, and the ending is
deleted, each guarded. Refused where the parts do not make exactly one line.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import appline, cli  # noqa: E402

cli.quiet_pipe()

FIELDS = ("what", "link", "note", "standing", "clause", "thesis")


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    rep = sub.add_parser("replace")
    rep.add_argument("read")
    rep.add_argument("--block", required=True)
    ins = sub.add_parser("insert")
    ins.add_argument("read")
    ins.add_argument("--after", required=True)
    ins.add_argument("--name", required=True)
    for p in (rep, ins):
        for f in FIELDS:
            if p is ins and f == "clause":
                continue  # derived, from the read
            p.add_argument("--" + f)
    dele = sub.add_parser("delete")
    dele.add_argument("read")
    dele.add_argument("--heading", required=True)
    dele.add_argument("--line", required=True)
    mend = sub.add_parser("mend")
    mend.add_argument("read")
    mend.add_argument("--heading", required=True)
    args = ap.parse_args(argv)

    try:
        if args.mode == "replace":
            fields = appline.read_line(cli.source(args.read), args.block)
            old = appline.line(fields)
            for f in FIELDS:
                if getattr(args, f) is not None:
                    fields[f] = getattr(args, f)
            ops = [appline.replace_op(fields)]
            print("old: %s\nnew: %s" % (old, appline.line(fields)), file=sys.stderr)
        elif args.mode == "insert":
            missing = [f for f in ("what", "thesis", "link", "standing")
                       if getattr(args, f) is None]
            if missing:
                raise appline.Refused("insert needs --" + ", --".join(missing))
            fields = {f: getattr(args, f, None) or "" for f in FIELDS}
            source = cli.source(args.read)
            fields["clause"] = appline.clause_of(source, args.thesis, args.standing)
            ops = [appline.insert_op(args.after, args.name, fields,
                                     appline.opens_section(source, args.after))]
            print("new: %s" % appline.line(fields), file=sys.stderr)
        elif args.mode == "mend":
            ops, whole = appline.mend_ops(cli.source(args.read), args.heading)
            print("new: %s" % whole, file=sys.stderr)
        else:
            ops = appline.delete_ops(cli.source(args.read), args.heading, args.line)
    except appline.Refused as exc:
        print("REFUSED %s" % exc, file=sys.stderr)
        return 1
    except OSError as exc:
        print("ERROR read: %s" % exc, file=sys.stderr)
        return 1
    print(json.dumps({"ops": ops}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
