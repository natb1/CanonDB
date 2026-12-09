#!/usr/bin/env python3
"""card.py check UPDATE [--stamp] | clear CURRENT --at T | holds CURRENT --rule RULE: refuse a write of the page's ordo/current that the page would not draw as meant, print the write that clears a resolved action, or read whether the action holds the card through the next bell.

    check UPDATE [--stamp]         read the object about to be written to
                                   ordo/current (a JSON file, `-` for stdin),
                                   whole or a partial update holding any of
                                   next, context, queue and updated; print
                                   `ok`, or refuse; with --stamp, first write
                                   the clock into the file's `updated` and
                                   into every time field that holds the word
                                   `now` (a time the write puts new), and
                                   save the file only where the check passes
    clear CURRENT --at T           read ordo/current as stored (a JSON file,
                                   as `get` saves it) and print the update
                                   that writes its resolved action clear:
                                   the deletion marker for each field of
                                   `next` but `put_at`, `resolved_at` and
                                   `asks`, and `updated` T;
                                   refuse where `next` has no `resolved_at`
                                   at or after its `put_at`, or is clear
    holds CURRENT --rule RULE [--ticks TICKS] [--at T]
                                   read ordo/current, ordo/rule and the Rule
                                   day's marks, ordo/ticks-<day> (each as
                                   `get` saves it) and print, writing and
                                   refusing nothing: the Rule day, the latest
                                   bell and its items left, the action and
                                   the bells it carries, what the card puts
                                   now, the next bell and when it rings, and
                                   `holds through the next bell: yes` or `no`
                                   with why; at T, the clock by default

`check` reads the clock and refuses any time the write puts, `updated`,
`next.put_at`, `next.resolved_at`, `context.at`, a log record's `at` or
`office_deferred.since`, more than 60 seconds after it: a time is read
from the clock as it is written, and `--stamp` writes it.

Refuses (exit 1, one `REFUSED:` line per finding on standard error):
an entry of `context.for` or `context.against` that is not an object with a
non-empty string `who` and `text`; a `context.prediction` that is not an
object, or holds a key other than `predicted`, `diverged` and `addressed`, or
a value that is not a string or a list of strings; a `context.paragraphs` or
`context.notes` that is not a list of strings (a plain string there draws
nothing); a `context.heading` that is not a string; a `paragraphs` of a
`context.log` record that is not a string or a list of strings; a
`context.log` record without `at`; a `context.at`, a log record's `at`,
`next.put_at`, `next.resolved_at` or `updated` that is not an ISO time with
its offset; a write without `updated`; a `next` holding a field the card
draws (`kind`, `prompt`, `case`, `line`, `recommendation`, `how`, `put_at`)
without `kind` and `prompt`; a `kind` of `next` or of a queue entry outside
question, office, work and review; a recommendation that is not a string or a
list of strings; a `question` carrying a recommendation, and a `question` or
`review` carrying a `how`; a `queue` that is not a list of objects each with
a `title` or a `prompt`; a `next.deferred` that is not an object with a
`prompt`; an `office_deferred` whose `since` is not an ISO time with its
offset or whose `bell` is not HHMM; a `background` that is not a list of
strings; a `next.reload`, the commit of a merged build whose reload of the
plugin the action asks for (`tools/reload.py check --current` reads it),
that is not a commit's whole id, forty lowercase hex digits, or is given on any kind but
`work`; and a `next.reading`, the absolute path of the `lead.json` of a
question for the AI's own record that a review shows, that is given on any
kind but a review, cannot be read with the question's `question.md` beside
it, was not written by `lead.py record`, is of another text than that file,
does not say `does not lead`, or whose question is not the prompt word for
word (white space aside); and a `next` carrying a non-empty `prompt`
beside a `resolved_at` not before its `put_at`, a resolved card that still
shows its action. A
`next` holding only `resolved_at`, `asks`, `deferred` or deletion markers
needs no kind or prompt. The deletion marker `{"__delete__": true}` is taken
wherever a field may be removed. Nothing here reaches the network or writes the page.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import card, cli  # noqa: E402

cli.quiet_pipe()


def _clock(text):
    """The clock, aware; a time given (tests alone) in its place."""
    if text is None:
        return datetime.datetime.now().astimezone()
    got = card._when(text) if card._time(text) else None
    if got is None:
        raise ValueError("%s is not an ISO time with its offset" % text)
    return got


def _read(path, what):
    try:
        return json.loads(cli.source(path)), None
    except (OSError, ValueError) as exc:
        return None, "REFUSED: %s %s cannot be read as JSON: %s" % (what, path, exc)


def _holds(args) -> int:
    got = {}
    for key, path in (("current", args.current), ("rule", args.rule), ("ticks", args.ticks)):
        if path is None:
            got[key] = None
            continue
        got[key], err = _read(path, key)
        if err:
            print(err, file=sys.stderr)
            return 2
    try:
        at = _clock(args.at)
    except ValueError as exc:
        print("REFUSED: --at: %s" % exc, file=sys.stderr)
        return 2
    rule_doc = card._stored(got["rule"]) if got["rule"] is not None else None
    if not isinstance(rule_doc, dict) or not isinstance(rule_doc.get("bells"), list):
        print("REFUSED: %s holds no Rule with bells" % args.rule, file=sys.stderr)
        return 2
    ticks = got["ticks"]
    if isinstance(ticks, dict) and isinstance(ticks.get("data"), dict):
        ticks = ticks["data"]
    day = card.rules.rule_day(rule_doc, at)
    named = re.search(r"ticks-(\d{4}-\d{2}-\d{2})", os.path.basename(args.ticks or ""))
    if named and named.group(1) != day.name:
        print("REFUSED: %s are the marks of %s, and the Rule day at that time is %s"
              % (args.ticks, named.group(1), day.name), file=sys.stderr)
        return 2
    for line in card.holding(got["current"] or {}, rule_doc, ticks, at):
        print(line)
    if args.ticks is None:
        print("no marks given (--ticks): every item read as open")
    return 0


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("check")
    p.add_argument("update", help="the object about to be written; - for stdin")
    p.add_argument("--stamp", action="store_true",
                   help="write the clock into the file before the check")
    # the clock in place of the machine's, for the tests alone
    p.add_argument("--now", help=argparse.SUPPRESS)
    p = sub.add_parser("clear")
    p.add_argument("current", help="ordo/current as stored; - for stdin")
    p.add_argument("--at", required=True, help="the time of the write, from the clock")
    p = sub.add_parser("holds")
    p.add_argument("current", help="ordo/current as stored")
    p.add_argument("--rule", required=True, help="ordo/rule as stored")
    p.add_argument("--ticks", help="ordo/ticks-<the Rule day> as stored")
    p.add_argument("--at", help="the time asked of; the clock by default")
    args = ap.parse_args(argv)
    if args.mode == "holds":
        return _holds(args)
    source = args.update if args.mode == "check" else args.current
    try:
        update = json.loads(cli.source(source))
    except (OSError, ValueError) as exc:
        print("REFUSED: %s cannot be read as JSON: %s" % (source, exc), file=sys.stderr)
        return 1
    if args.mode == "clear":
        write, findings = card.clear(update, args.at)
        for finding in findings:
            print("REFUSED: %s" % finding, file=sys.stderr)
        if findings:
            return 1
        print(json.dumps(write, sort_keys=True))
        return 0
    try:
        now = _clock(args.now)
    except ValueError as exc:
        print("REFUSED: --now: %s" % exc, file=sys.stderr)
        return 1
    stamped = []
    if args.stamp:
        if source == "-":
            print("REFUSED: --stamp writes the file it checks; name a file, not -",
                  file=sys.stderr)
            return 1
        stamped = card.stamp(update, card.clock_text(now))
    findings = card.check(update, now)
    for finding in findings:
        print("REFUSED: %s" % finding, file=sys.stderr)
    if findings:
        if args.stamp:
            print("the file is left as it was", file=sys.stderr)
        return 1
    if args.stamp:
        with open(source, "w", encoding="utf-8") as fh:
            json.dump(update, fh, indent=1, sort_keys=True)
            fh.write("\n")
        print("stamped %s: %s" % (card.clock_text(now), ", ".join(stamped)), file=sys.stderr)
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
