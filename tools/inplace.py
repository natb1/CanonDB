#!/usr/bin/env python3
"""inplace.py <part> <mode> — write one line-shaped part of a tab in place.

    inplace.py glossary insert --after ID --word W --body T [--open-section]
    inplace.py glossary replace READ --heading ID --block ID --body T
    inplace.py glossary delete READ --heading ID --block ID [--block ID ...]
    inplace.py term insert --after ID --title T --to Q --to-tab TAB --anchor A [--anchor A ...]
                           [--thesis-read READ --thesis ID] [--open-section]
    inplace.py term delete READ --heading ID --block ID [--block ID ...]
    inplace.py case insert --after ID --name N --situation S --verdict V --reason R
                           [--clause C] [--open-section]
    inplace.py case delete READ --heading ID --block ID [--block ID ...]
    inplace.py incoming insert READ --list ID --anchor A --from Q --from-tab TAB [--after-item ID]
    inplace.py incoming delete READ --list ID --item ID
    inplace.py thesis replace READ --block ID --text T [--anchor A ...] [--markdown]
    inplace.py thesis headline READ --heading ID --title T
    inplace.py hinge amend READ --block ID --date YYYY-MM-DD --by WHO --from WHAT
    inplace.py words replace READ --block ID --text T [--markdown]
    inplace.py link repoint READ --block ID --from HREF --to HREF
    inplace.py note insert READ --after ID --text T
    inplace.py note delete READ --block ID
    inplace.py work join READ --heading ID

READ is a saved ``search`` or ``view`` result of the tab (the tool's JSON, or
its xml alone; `-` for stdin). Prints the ``ops`` of one prose ``update`` as
JSON, for the tab READ is of; the old and new text go to stderr, with what the
write leaves owed. Refuses (exit 1) a read whose block does not hash to the
``h`` the document printed, a part that would not read back as written, a
re-wording that cuts a chip or a marked run, and a term whose anchor is not a
verbatim run of the answer read with it. An application is ``application.py``'s.

``thesis replace --markdown`` is for the re-wording that does reach a link, a
chip or a marked run: ``--text`` is then the whole paragraph as the renderer
spells it — a link as ``[words](#block)`` or ``[words](url)``, bold, italic
and code as markdown, a chip as ``<?claude block KEY?>`` — and every chip the
paragraph held must stand in it, where it stood. What is printed is what the
document takes, and not that markdown: the document takes no in-page link in
a replace's markdown, and a text replace spreads a mark inside the changed
stretch over the new words. So the ops are one ``format`` per mark the change
takes off, the paragraph's letters as one ``text`` replace, and one ``format``
per mark it puts on, each found by its words counted over the tab; READ must
be the tab's whole view. ``thesis headline`` re-words an answer's ``◆``
heading and the same words on every application line of the tab, so there
too READ must be the tab's whole view.

``words replace`` re-words any block of words — a hinge's question half,
its end or its method, a
note, a paragraph no mode above names — and is decided by its read-back and
not by which part the block is: READ must be the tab's whole view, the tab
is read before and after, and the write is refused unless one field alone
differs; ``--markdown`` is as for ``thesis replace``. ``link repoint`` points every link to one target in one block at
another, and changes nothing else: the change a ``words replace`` refuses,
since the letters are the block as it stands. What is printed is, per
link, a ``format`` that takes the link off its words and one that puts it
on them again with the new target, each found by its words counted over
the tab, as ``relink.py`` finds a link; READ must be the tab's whole view.
It is refused where the block holds no link with that target. A link
within the tab is ``#<block id>``; one to another tab of the notebook is
``<the notebook's URL>#<tab id>.<block id>``. ``note insert`` puts a
note after the last block of its section, which is where the renderer
writes one; a clause a dictation cannot apply goes there, opening with the
word *pending*, and ``check.py`` reports it until a run takes it in; what a
line leaves open goes there too, opening with the word *open*, its words
from ``residue.py note``. ``note delete`` takes one note off, guarded as
every delete here is, once what it held stands on the tab; it refuses a
block that is not a note. It alone prints the read's rev on the call as
well (``{"ifRev": …, "ops": …}``), the one ``ifRev`` the document holds.

``work join`` joins a work's note, written as two paragraphs or more, into
the one paragraph ``check.py``'s ``work-fields`` asks for, parted by a single
space and changing no word: the first paragraph takes the words as a text
write and the rest are deleted, each guarded; READ is the tab's view.

``incoming insert`` lands one item per call: the document takes no insert
anchored on a block it has not placed yet, so a second item for the same
raiser is a second call, ``--after-item`` the id the first call's ack gave.

Where the record is the store, the same arguments print ``{"ops": [...]}`` for
``principal write``. READ is then the saved output of ``principal show --whole
NODE``, and an id names a part of the node, as ``hypo/appline.py`` lists them
(``thesis:0``, ``term:0:<question>``, ``definition:2``, ``note:0``, ``case:1``,
``hinge:thesis``); a form with no READ takes ``--after NODE`` or
``NODE/<part>``. The seq READ shows is each op's ``if_seq``. An act no row can
hold (the lineage, a header list, a link within the notebook) is refused.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import cli, inplace, record  # noqa: E402
from hypo.appline import Refused  # noqa: E402

cli.quiet_pipe()


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parts = ap.add_subparsers(dest="part", required=True)

    glossary = parts.add_parser("glossary").add_subparsers(dest="mode", required=True)
    p = glossary.add_parser("insert")
    p.add_argument("--after", required=True)
    p.add_argument("--word", required=True)
    p.add_argument("--body", required=True)
    p.add_argument("--open-section", action="store_true",
                   help="open the tab's Glossary section with it")
    p = glossary.add_parser("replace")
    p.add_argument("read")
    p.add_argument("--heading", required=True)
    p.add_argument("--block", required=True)
    p.add_argument("--body", required=True)
    p = glossary.add_parser("delete")
    p.add_argument("read")
    p.add_argument("--heading", required=True)
    p.add_argument("--block", action="append", default=[])

    term = parts.add_parser("term").add_subparsers(dest="mode", required=True)
    p = term.add_parser("insert")
    p.add_argument("--after", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--to", required=True)
    p.add_argument("--to-tab", required=True, dest="to_tab")
    p.add_argument("--anchor", action="append", default=[])
    p.add_argument("--thesis-read", dest="thesis_read")
    p.add_argument("--thesis", help="the answer's paragraph the anchors stand in")
    p.add_argument("--open-section", action="store_true",
                   help="open the tab's Terms section with it")
    p = term.add_parser("delete")
    p.add_argument("read")
    p.add_argument("--heading", required=True)
    p.add_argument("--block", action="append", default=[])

    case = parts.add_parser("case").add_subparsers(dest="mode", required=True)
    p = case.add_parser("insert")
    p.add_argument("--after", required=True,
                   help="the last block of the Cases section, or of the section before it")
    p.add_argument("--name", required=True)
    p.add_argument("--situation", required=True)
    p.add_argument("--verdict", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--clause", default="", help="the title of the term the verdict applies")
    p.add_argument("--open-section", action="store_true",
                   help="open the tab's Cases section with it")
    p = case.add_parser("delete")
    p.add_argument("read")
    p.add_argument("--heading", required=True)
    p.add_argument("--block", action="append", default=[])

    lineage = parts.add_parser("lineage").add_subparsers(dest="mode", required=True)
    p = lineage.add_parser("replace")
    p.add_argument("read")
    p.add_argument("--block", required=True, help="the breadcrumb, the tab's first block")
    p.add_argument("--graph", required=True, help="the graph the lineage is read off")
    p.add_argument("--question", required=True)
    incoming = parts.add_parser("incoming").add_subparsers(dest="mode", required=True)
    p = incoming.add_parser("first")
    p.add_argument("read")
    p.add_argument("--title", required=True, help="the tab's title block")
    p.add_argument("--anchor", required=True)
    p.add_argument("--raiser", required=True)
    p.add_argument("--raiser-tab", required=True)
    p = incoming.add_parser("insert")
    p.add_argument("read")
    p.add_argument("--list", required=True, dest="header")
    p.add_argument("--anchor", required=True)
    p.add_argument("--from", required=True, dest="raiser")
    p.add_argument("--from-tab", required=True, dest="raiser_tab")
    p.add_argument("--after-item", dest="after_item")
    p = incoming.add_parser("delete")
    p.add_argument("read")
    p.add_argument("--list", required=True, dest="header")
    p.add_argument("--item", required=True)

    thesis = parts.add_parser("thesis").add_subparsers(dest="mode", required=True)
    p = thesis.add_parser("replace")
    p.add_argument("read")
    p.add_argument("--block", required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--anchor", action="append", default=[],
                   help="an anchor of a term on this answer, which must still stand")
    p.add_argument("--markdown", action="store_true",
                   help="--text is the whole paragraph as markdown, links and "
                        "chips spelled out")
    p = thesis.add_parser("headline")
    p.add_argument("read")
    p.add_argument("--heading", required=True)
    p.add_argument("--title", required=True)

    hinge = parts.add_parser("hinge").add_subparsers(dest="mode", required=True)
    p = hinge.add_parser("amend")
    p.add_argument("read")
    p.add_argument("--block", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--by", required=True)
    p.add_argument("--from", required=True, dest="origin")

    words = parts.add_parser("words").add_subparsers(dest="mode", required=True)
    p = words.add_parser("replace")
    p.add_argument("read")
    p.add_argument("--block", required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--markdown", action="store_true",
                   help="--text is the whole block as markdown, links and chips "
                        "spelled out")

    link = parts.add_parser("link").add_subparsers(dest="mode", required=True)
    p = link.add_parser("repoint")
    p.add_argument("read")
    p.add_argument("--block", required=True, help="the block the link stands in")
    p.add_argument("--from", required=True, dest="old", help="the link's target now")
    p.add_argument("--to", required=True, dest="new", help="the target it is to take")

    note = parts.add_parser("note").add_subparsers(dest="mode", required=True)
    p = note.add_parser("insert")
    p.add_argument("read")
    p.add_argument("--after", required=True,
                   help="the last block of the section the note goes on")
    p.add_argument("--text", required=True)
    p = note.add_parser("delete")
    p.add_argument("read")
    p.add_argument("--block", required=True, help="the note's blockquote")
    work = parts.add_parser("work").add_subparsers(dest="mode", required=True)
    p = work.add_parser("join")
    p.add_argument("read")
    p.add_argument("--heading", required=True, help="the work's heading")
    return ap


def _ops(args) -> list:
    """The operations, with what they replace and what they leave owed said
    on stderr."""
    say = lambda text: print(text, file=sys.stderr)  # noqa: E731
    part, mode = args.part, args.mode
    if part == "glossary" and mode == "insert":
        ops, content = inplace.glossary_insert(args.after, args.word, args.body,
                                               args.open_section)
        say("new: %s" % content)
        say("owed: the links from the answer's uses of the word to the entry")
        return ops
    if part == "glossary" and mode == "replace":
        ops, old, new = inplace.glossary_replace(cli.source(args.read), args.heading,
                                                 args.block, args.body)
        say("old: %s\nnew: %s" % (old, new))
        return ops
    if part == "glossary" and mode == "delete":
        return inplace.glossary_delete(cli.source(args.read), args.heading, args.block)
    if part == "term" and mode == "insert":
        thesis = None
        if args.thesis:
            if not args.thesis_read:
                raise Refused("--thesis names a block of --thesis-read")
            thesis = inplace.thesis_text(cli.source(args.thesis_read), args.thesis)
        ops, content = inplace.term_insert(args.after, args.title, args.to, args.to_tab,
                                           args.anchor, thesis, args.open_section)
        say("new: %s" % content)
        if thesis is None:
            say("unchecked: no answer was read with it, so the anchors were not "
                "held against its words")
        say("owed: the chip after each anchor in the answer, its item on %s's "
            "header list (incoming insert), and the links to the term" % args.to)
        return ops
    if part == "term" and mode == "delete":
        return inplace.term_delete(cli.source(args.read), args.heading, args.block)
    if part == "case" and mode == "insert":
        ops, content = inplace.case_insert(args.after, args.name, args.situation,
                                           args.verdict, args.reason, args.clause,
                                           args.open_section)
        say("new: %s" % content)
        if args.clause:
            say("unchecked: the clause is held against the tab's terms by check.py, "
                "not here")
        return ops
    if part == "case" and mode == "delete":
        return inplace.case_delete(cli.source(args.read), args.heading, args.block)
    if part == "lineage" and mode == "replace":
        graph = cli.load_graph(args.graph)
        if graph is None:
            raise inplace.Refused("no graph at %s" % args.graph)
        from hypo import project
        by_id = graph.by_id()
        steps = project.lineage(graph, args.question)[:-1]
        ops, line = inplace.lineage_replace(cli.source(args.read), args.block,
                                            [(a, by_id[a].tab) for a in steps])
        print(line, file=sys.stderr)
        return ops
    if part == "incoming" and mode == "first":
        ops, line = inplace.incoming_first(cli.source(args.read), args.title, args.anchor,
                                           args.raiser, args.raiser_tab)
        print(line, file=sys.stderr)
        return ops
    if part == "incoming" and mode == "insert":
        ops, line = inplace.incoming_insert(cli.source(args.read), args.header, args.anchor,
                                            args.raiser, args.raiser_tab, args.after_item)
        say("new: %s" % line)
        say("owed: the link on the anchor back to the term on %s" % args.raiser)
        say("next: a further item of the list goes in a call of its own, --after-item "
            "the id this insert's ack gives the item; the document places one item "
            "per call and takes no anchor on a block it has not placed yet")
        return ops
    if part == "incoming" and mode == "delete":
        return inplace.incoming_delete(cli.source(args.read), args.header, args.item)
    if part == "thesis" and mode == "replace" and args.markdown:
        ops, old, new, off, on = inplace.thesis_markdown(
            cli.source(args.read), args.block, args.text, args.anchor)
        say("old: %s\nnew: %s" % (old, new))
        for kind, words, target in off:
            say("off: the %s on %r%s" % (kind, words, " to %s" % target if target else ""))
        for kind, words, target in on:
            say("on: the %s on %r%s" % (kind, words, " to %s" % target if target else ""))
        say("sent: %d op(s), the letters %s" % (
            len(ops), "as one text replace among them" if any(
                op["op"] == "replace" for op in ops) else "unchanged"))
        return ops
    if part == "thesis" and mode == "headline":
        ops, old, new = inplace.thesis_headline(cli.source(args.read), args.heading,
                                                args.title)
        say("old: %s\nnew: %s" % (old, new))
        say("applications: %d line(s) rewritten with it" % (len(ops) - 1))
        return ops
    if part == "thesis" and mode == "replace":
        ops, old, new = inplace.thesis_replace(cli.source(args.read), args.block,
                                               args.text, args.anchor)
        say("old: %s\nnew: %s" % (old, new))
        return ops
    if part == "hinge" and mode == "amend":
        ops, old, new = inplace.hinge_amend(cli.source(args.read), args.block, args.date,
                                            args.by, args.origin)
        say("old: %s\nnew: %s" % (old, new))
        return ops
    if part == "words" and mode == "replace" and args.markdown:
        ops, old, new, field, off, on = inplace.words_markdown(
            cli.source(args.read), args.block, args.text)
        say("old: %s\nnew: %s\nfield: %s" % (old, new, field))
        for kind, words_, target in off:
            say("off: the %s on %r%s" % (kind, words_, " to %s" % target if target else ""))
        for kind, words_, target in on:
            say("on: the %s on %r%s" % (kind, words_, " to %s" % target if target else ""))
        say("sent: %d op(s), the letters %s" % (
            len(ops), "as one text replace among them" if any(
                op["op"] == "replace" for op in ops) else "unchanged"))
        return ops
    if part == "words" and mode == "replace":
        ops, old, new, field = inplace.words_replace(cli.source(args.read), args.block,
                                                     args.text)
        say("old: %s\nnew: %s\nfield: %s" % (old, new, field))
        return ops
    if part == "link" and mode == "repoint":
        ops, words = inplace.link_repoint(cli.source(args.read), args.block, args.old,
                                          args.new)
        for each in words:
            say("repointed: the link on %r, %s to %s" % (each, args.old, args.new))
        return ops
    if part == "note" and mode == "insert":
        ops, section, content = inplace.note_insert(cli.source(args.read), args.after,
                                                    args.text)
        say("new: %s\non: %s" % (content, section))
        return ops
    if part == "note" and mode == "delete":
        ops, words = inplace.note_delete(cli.source(args.read), args.block)
        say("old: %s" % words)
        return ops
    if part == "work" and mode == "join":
        ops, words = inplace.work_join(cli.source(args.read), args.heading)
        say("new: %s" % words)
        return ops
    raise Refused("no %s %s" % (part, mode))  # pragma: no cover - argparse decides


def _store_ops(args) -> list:
    """The ops of one ``principal write``, where the record is the store."""
    path = getattr(args, "read", None) or getattr(args, "thesis_read", None)
    if isinstance(inplace.STORE_ACTS.get((args.part, args.mode)), str):
        path = None  # refused by name, whatever READ holds
    return inplace.store_ops(args, cli.source(path) if path else None,
                             lambda words: print(words, file=sys.stderr))


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    args = _parser().parse_args(argv)
    try:
        stored = record.at_store()
    except record.RecordFault as exc:
        return record.say(exc)
    try:
        ops = _store_ops(args) if stored else _ops(args)
    except Refused as exc:
        print("REFUSED %s" % exc, file=sys.stderr)
        return 1
    except OSError as exc:
        print("ERROR read: %s" % exc, file=sys.stderr)
        return 1
    payload = {"ops": ops}
    if not stored and (args.part, args.mode) == ("note", "delete"):
        # the document holds a call to the ifRev it names and not an op to
        # its own, as ``hypo/apply.py`` says: the read's rev goes on the call
        payload = {"ifRev": ops[0]["ifRev"], "ops": ops}
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
