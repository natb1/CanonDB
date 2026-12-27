#!/usr/bin/env python3
"""lead.py job | record | led | aside | carry — the reading of whether a question drafted on the user's side leads, and its record.

    job --question FILE --id ID --notebook ADDR [--dry-run]
        The jobs file of one `lead` job, for `board.py add`: the job ID,
        tier full, its inputs the notebook's address, the question's path
        and the SHA-256 of the question as it stands. Refused for a text
        already read: by a record beside it, by a record set aside that says
        it leads, by a reading sent for it whose job the board no longer
        holds and a restore made after it was sent lost (`lead-pending.json`
        beside the question, each entry with its time, which this mode
        writes; one whose job never reached the board is dropped; the time
        of the restore is read from `$STATE/RESTORED`, which every
        `persist.py restore state`, and `persist.py restored state` after a
        restore by any other road, writes and nothing removes), or by a
        `lead` job of it on the board (one done with a
        reply that says `does not lead` does not bar, nor one that failed
        before the coordinator wrote its reply, nor one whose reply read
        nothing: at most two lines, the last `status: failed`, naming no
        verdict and neither `leads` nor `does not lead`; one that failed
        with any other reply bars by what `coordinator/replies/<job id>`
        says); for a text
        set aside as not leading, whose reading is carried over by `carry`;
        for a question whose record says it leads (final for that number:
        set it aside first); and once three other texts of the question's
        number were read as leading or are not known clear, on the board or
        set aside: it is then put to the principal that the question could
        not be drafted without leading. Refused, writing nothing, while
        the board's restore mark stands: a reading is sent only once the
        board is reconciled. Refused, writing nothing, where the
        question's `lead-pending.json` cannot be read, or where
        `$STATE/RESTORED` stands and does not read `<the copy's time> <the
        restore's time>` (an empty file among them), since the time of the
        last restore is then not known; either is put to the principal.
        With `--dry-run`, every refusal as above and nothing written: no
        jobs file is printed (one line says the job could be added) and no
        mark is left in `lead-pending.json`; what `inhand.py handover
        --next-lead` runs. A dry run passing says the job could be added
        then, not later.

    record --question FILE --job ID -o FILE [--session ID]
        The record of one `lead` job's reading of the question's file, which
        `clean_turn.py answer --lead` demands of a question put on the
        principal's approval and `card.py check` of a review that shows it,
        run after the job was marked done. Written only where the job is on
        the board, of the kind `lead`, done by the coordinator, its inputs
        this file and the SHA-256 of the file as it stands; its result
        names a reply whose
        SHA-256 is the result's fingerprint; the reply is three lines,
        `verdict: leads` or `verdict: does not lead`, `reason: <one line>`
        and `status: ok`; the plugin's hooks recorded, under the session's
        id, a launch of `principal:question-reader` described by the job's
        id inside the job's time on the board, and the start and end of the
        helper it ran (the one the launch's return named, or, where none
        was named, the start its row was given, with no other launch of the
        kind made between) before the job was marked done; the clock reads
        no earlier than the job's mark of done (both times are this
        machine's clock); and `job`'s refusals do not
        apply, an unreadable `$STATE/RESTORED` among them. The record holds the question's SHA-256, the verdict, the
        time from the clock as `read`, the job's id, the reply's SHA-256 and
        the helper's run, never the reason; the run names, as `tied_by`,
        which road tied the launch to its helper, `agent-return` where the
        Agent call's return named it and `row-start` where the start the
        row was given did. Exit 0 where the verdict is
        `does not lead`, 2 where it is `leads` (the record is written all
        the same), 1 on a refusal. A refusal leaves whatever stood at FILE
        as it stood; a record is written beside it and renamed into place.
        Where the hooks attest no run, the job is not run again: a new
        `lead` job, under a new id, is added for the question.

    led --question FILE -o FILE
        A record with the verdict `leads` and no reading behind it, for a
        question found later to have led all the same.

    carry --question FILE -o FILE
        Copy to FILE the record, set aside on the line, of a reading of
        exactly this text that said it does not lead, with `carried_from`
        naming it: a question set aside only because it stood after a led
        one is put again in its own words without a second reading. Refused
        where any record of the text set aside on the line says it leads.

    aside --line DIR --from N
        Set aside question N, recorded as leading, with every later question
        of the line, whose packets carried its answer, and every drawer turn
        whose packet carried any of them: all moved together under
        `DIR/held/<k>/`, nothing renumbered and nothing removed, so that the
        line reads on from N without a gap and a newly drafted question is
        put at N. Prints what was set aside and which of it had an answer
        placed in the AI's record.

The board is `$STATE/board.json`, found as `tools/board.py` finds it, from
the project the cwd stands in, and read, never written; where `$STATE`
cannot be found the tool refuses. A text whose reading is recorded beside it
or set aside on the line is barred by that record, whatever the board holds,
so that a board restored from an older copy cannot let it be read again.
`--session` defaults to `$CLAUDE_CODE_SESSION_ID`, the id the harness gives
the session's shell and its hooks alike; the hooks' record is found as
`inhand.py` finds the session's list, in the brief's directory of the
project the cwd stands in. Whether the question leads is the reader's
reading, and nothing here reads it. The records are plain files: each binds
a check to an exact text and catches drift, and one written by hand with the
right hashes passes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import board, brief, cli, inhand, lead, persist, record, state  # noqa: E402

cli.quiet_pipe()

PLUGIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      ".claude-plugin", "plugin.json")


def _plugin() -> str:
    try:
        with open(PLUGIN, encoding="utf-8-sig") as fh:
            name = json.load(fh).get("name")
    except (OSError, ValueError, AttributeError):
        name = None
    return name if isinstance(name, str) and name else "principal"


def _launches(session) -> list:
    root = brief.project_root(os.getcwd(), os.environ)
    if not root:
        raise lead.Refused("no project here whose hooks keep a record of the helpers")
    try:
        where = brief.brief_dir(root, os.environ)
    except brief.Refused as exc:
        raise lead.Refused(exc.args[0][0])
    if not inhand.session_dir(where, session):
        raise lead.Refused("the session's id is not known (--session)")
    return inhand.launches(where, session)


def _board(with_mark: bool = False):
    """The board, read from `$STATE/board.json`, and the time of the last
    restore of `$STATE`, read from its `RESTORED` file, or None where none
    stands. Refused where `RESTORED` stands and does not read `<copy's time>
    <restore's time>` (an empty file among them): the time of the last
    restore is then not known, and the file is put to the principal. With
    ``with_mark``, refused also while the board's restore mark stands."""
    try:
        home = state.where(brief.project_root(os.getcwd(), os.environ), os.environ)
    except state.Refused as exc:
        raise lead.Refused(str(exc))
    found = board.load(os.path.join(home, board.FILE))
    if with_mark:
        mark = board.restored(home)
        if mark is not None:
            raise lead.Refused("%s; a reading is sent only once it is reconciled"
                               % board.restored_words(mark))
    try:
        got = persist.read_restored(home)
    except persist.Refused as exc:
        raise lead.Refused("%s; nothing is read until it is" % exc)
    return found, (got[1] if got else None)


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("job")
    p.add_argument("--question", required=True)
    p.add_argument("--id", required=True, dest="jid", metavar="ID")
    p.add_argument("--notebook", required=True, metavar="ADDR")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("record")
    p.add_argument("--question", required=True)
    p.add_argument("--job", required=True, metavar="ID")
    p.add_argument("-o", "--out", required=True, metavar="FILE")
    p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    p = sub.add_parser("led")
    p.add_argument("--question", required=True)
    p.add_argument("-o", "--out", required=True, metavar="FILE")
    p = sub.add_parser("carry")
    p.add_argument("--question", required=True)
    p.add_argument("-o", "--out", required=True, metavar="FILE")
    p = sub.add_parser("aside")
    p.add_argument("--line", required=True, metavar="DIR")
    p.add_argument("--from", required=True, dest="start", metavar="N")
    args = ap.parse_args(argv)
    try:
        if args.mode == "job":
            found, restored_at = _board(with_mark=True)
            made_job = lead.job(args.question, args.jid, args.notebook, found, restored_at)
            if args.dry_run:
                print("dry run: the lead job %s could be added for %s; nothing written"
                      % (args.jid, args.question))
                return 0
            lead.mark_pending(args.question, made_job[0]["inputs"]["question_fingerprint"],
                              args.jid, lead.now(), found, restored_at)
            print(json.dumps(made_job, indent=1))
            return 0
        if args.mode == "aside":
            moved = lead.aside(args.line, args.start)
            print("set aside under %s: question(s) %s%s" % (
                moved["held"], ", ".join(map(str, moved["questions"])),
                "; drawer turn(s) %s" % ", ".join(moved["drawn"]) if moved["drawn"] else ""))
            if moved["placed"]:
                print("placed in the AI's record, each carried as an open note of kind "
                      "change: question(s) %s" % ", ".join(map(str, moved["placed"])))
            print("%d of %d drafts of question %s set aside as leading%s" % (
                moved["led_drafts"], lead.DRAFTS, args.start,
                ": put it to the principal that it could not be drafted without leading"
                if moved["led_drafts"] >= lead.DRAFTS else ""))
            return 0
        if args.mode == "led":
            made = lead.led(args.question, lead.now())
        elif args.mode == "carry":
            made = lead.carry(args.question)
        else:
            found, restored_at = _board()
            made = lead.record(args.question, found, args.job, _launches(args.session),
                               _plugin(), lead.now(), restored_at)
        lead.write(args.out, made)
    except record.RecordFault as exc:
        return record.say(exc)
    except (lead.Refused, inhand.Refused, OSError) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    print("%s: %s -> %s" % (made["verdict"], args.question, args.out))
    return 2 if made["verdict"] == lead.LEADS and args.mode == "record" else 0


if __name__ == "__main__":
    sys.exit(main())
