#!/usr/bin/env python3
"""relink.py <graph.json> --tabs DIR --outlines DIR <question> [...] [--dangling] — repoint the links into rewritten tabs.

A link into a tab carries the id of a block on it, and a body write mints
new ids for every block on the tab it writes. So every link into a rewritten
tab from a tab outside the run points, from that write on, at a block that
no longer exists — and nothing else here can see it: the graph file never
held a link, and the page verifier resolves an href to the tab it is on and
no further. This reads each other tab's export for such links, resolves the
target afresh against the rewritten tab's outline (read after its write),
and prints one `format` operation per stale link, grouped by the tab that
carries it, as JSON: {question id: [ops]}. A format operation on a linked run
of text replaces its href, so the operations are sent as they stand. Ids and
counts on stderr; the operations are the only text printed.

With `--dangling`, each tab whose outline stands in `--outlines` (a whole
view, as `page.py --outlines` writes it) is read for a link within it,
`#<block id>`, to a block it no longer holds: what a glossary entry moved
to another tab leaves behind, since the link from the word to its entry
names the block the entry stood in. Where exactly one tab the linking tab
reaches (its ancestors and itself, as `check.py`'s `reach` counts them)
defines the link's words, in any regular form, the link is pointed at that
entry's heading, `#<block id>` on its own tab and `<the notebook's
URL>#<tab id>.<block id>` on another, whose outline must stand in the same
directory; the operations are `inplace.py link repoint`'s, a `format` off
and one on, each found by its words counted over the tab. A link no tab
defines its words for, or several do, is said on stderr and left. Then
the questions are optional, and `--tabs` is needed only with them.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import xml.etree.ElementTree as ET  # noqa: E402

from hypo import apply, appline, cli, inplace, model, page, render, spec, text  # noqa: E402

cli.quiet_pipe()


def stale_links(graph: model.Graph, targets, pages: dict, by_tab: dict) -> dict:
    """{question id: [format ops]} for every link on another tab that points
    into one of ``targets`` at a block its current outline does not hold.

    ``pages`` maps a question id to its export; ``by_tab`` maps a target's
    tab id to its parsed outline.
    """
    by_id = graph.by_id()
    target_tabs = {by_id[qid].tab for qid in targets if qid in by_id}
    out = {}
    lost = []
    for q in graph.questions:
        if q.id in targets or q.id not in pages:
            continue
        page = pages[q.id]
        if not any(("#%s." % tab) in page for tab in target_tabs):
            continue  # nothing links into a rewritten tab, so nothing is stale
        ops = []
        for entry in render.links(graph, q.id)["links"]:
            tab = entry["target"].lstrip("#").partition(".")[0]
            if tab not in target_tabs:
                continue
            href = apply.resolve(graph, entry["target"], by_tab, graph.artifact, q.tab)
            if href is None:
                lost.append("%s: %s" % (q.id, entry["target"]))
                continue
            # stale: the page links into that tab, and not by the href the
            # tab's outline now resolves to. A page that linked one block twice,
            # once fresh and once stale, would hide the stale one; a run that
            # repoints every link into a rewritten tab at once never leaves one.
            # The href is looked for whole, in its brackets: one block's id
            # opens another's, and .15 is inside .150
            if ("#%s." % tab) in page and ("(%s)" % href) not in page:
                find = entry["find"]
                ops.append({"op": "format",
                            "target": {"kind": "find", "text": find["text"], "nth": find["nth"]},
                            "add": [{"type": "link", "href": href}]})
        if ops:
            out[q.id] = ops
    if lost:
        raise apply.Unresolved(lost)
    return out


def _defines(graph: model.Graph, qid: str, words: str) -> list:
    """(question, word) for each glossary entry of a tab ``qid`` reaches
    whose word, in some regular form, is ``words``."""
    folded = text.fold(words.strip())
    by_id = graph.by_id()
    return [(other, d.word) for other in sorted(spec.glossary_reach(graph, qid))
            if other in by_id for d in by_id[other].definitions
            if folded in {text.fold(f) for f in text.forms(d.word)}]


def dangling_links(graph: model.Graph, sources: dict, by_tab: dict):
    """({question id: [format ops]}, [what was left, said]) for every link
    within a tab, ``#<block id>``, whose block the tab's outline no longer
    holds and whose words exactly one glossary entry the tab reaches
    defines. ``sources`` maps a question id to its outline as text, a whole
    view; ``by_tab`` maps a tab id to its parsed outline, for resolving the
    entry's heading."""
    by_id = graph.by_id()
    out: dict = {}
    left: list = []
    for qid in sorted(sources):
        q = by_id.get(qid)
        if q is None:
            left.append("%s: an outline of no question of the graph" % qid)
            continue
        source = sources[qid]
        root = ET.fromstring(page.view_xml(source))
        held = {bid for bid in page.full_ids(root).values() if bid}
        done = set()
        for pid, para in appline.blocks(source).items():
            if para.tag != "paragraph":
                continue
            runs = inplace.pieces(para)
            words = inplace.letters(runs)
            for mark in inplace.marks_of(runs):
                if mark.kind != page.LINK or not mark.arg.startswith("#"):
                    continue
                if mark.arg[1:] in held or (pid, mark.arg) in done:
                    continue
                said = words[mark.start:mark.end].strip()
                found = _defines(graph, qid, said)
                if len(found) != 1:
                    left.append("%s: the link on %r to %s, a block the tab no longer "
                                "holds: %s" % (qid, said, mark.arg,
                                               "no tab it reaches defines the word"
                                               if not found else
                                               "%d tabs it reaches define it (%s)"
                                               % (len(found), ", ".join(
                                                   x for x, _ in found))))
                    continue
                there, word = found[0]
                href = apply.resolve(graph, "#%s.%s" % (by_id[there].tab,
                                                        render.glossary_heading(word)),
                                     by_tab, graph.artifact, q.tab)
                if href is None:
                    left.append("%s: the link on %r to %s: the entry for %r on %s is not "
                                "found in an outline given" % (qid, said, mark.arg, word,
                                                               there))
                    continue
                ops, _ = inplace.link_repoint(source, pid, mark.arg, href)
                out.setdefault(qid, []).extend(ops)
                done.add((pid, mark.arg))
    return out, left


def main(argv=None) -> int:
    if cli.mount_absent(argv):
        return 1
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("graph", help="the graph file")
    ap.add_argument("questions", nargs="*", help="the questions whose tabs were rewritten")
    ap.add_argument("--tabs", help="a directory of <question id>.md exports")
    ap.add_argument("--outlines", required=True,
                    help="a directory holding <question id>.xml for each rewritten tab, "
                         "read after its write")
    ap.add_argument("--dangling", action="store_true",
                    help="also repoint each link within a tab of --outlines to a block "
                         "it no longer holds, at the one glossary entry it reaches")
    args = ap.parse_args(argv)
    if not args.questions and not args.dangling:
        ap.error("name the rewritten questions, or give --dangling")
    if args.questions and not args.tabs:
        ap.error("--tabs is needed with the rewritten questions")

    graph = cli.load_graph(args.graph)
    if graph is None:
        return 1
    by_id = graph.by_id()
    for qid in args.questions:
        if qid not in by_id:
            print("ERROR no such question: %s" % qid, file=sys.stderr)
            return 1
    try:
        by_tab = cli.outlines(graph, args.outlines, args.questions) if args.questions else {}
    except OSError as exc:
        print("ERROR outline: %s" % exc, file=sys.stderr)
        return 1
    try:
        pages = cli.exports(args.tabs) if args.questions else {}
    except OSError as exc:
        print("ERROR tabs: %s" % exc, file=sys.stderr)
        return 1

    try:
        out = stale_links(graph, args.questions, pages, by_tab) if args.questions else {}
        if args.dangling:
            sources = {}
            for entry in sorted(os.listdir(args.outlines)):
                if entry.endswith(".xml"):
                    sources[entry[:-4]] = cli.source(os.path.join(args.outlines, entry))
            every = cli.outlines(graph, args.outlines)
            more, left = dangling_links(graph, sources, every)
            for qid, ops in more.items():
                out.setdefault(qid, []).extend(ops)
            for line in left:
                print("left: %s" % line, file=sys.stderr)
    except OSError as exc:
        print("ERROR outline: %s" % exc, file=sys.stderr)
        return 1
    except appline.Refused as exc:
        print("ERROR outline: %s" % exc, file=sys.stderr)
        return 1
    except apply.Unresolved as refusal:
        # an outline that pairs with no render resolves nothing, and nothing
        # repointed is not the same as nothing stale
        print("ERROR %d link target(s) unresolved, so nothing can be said of "
              "what is stale:" % len(refusal.args[0]), file=sys.stderr)
        for target in refusal.args[0]:
            print("  " + target, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=1, ensure_ascii=False))
    for qid, ops in sorted(out.items()):
        print("%s: %d link(s) to repoint" % (qid, len(ops)), file=sys.stderr)
    print("%d tab(s), %d link(s)" % (len(out), sum(len(v) for v in out.values())),
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
