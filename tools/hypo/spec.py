"""The checks: what the renderer cannot enforce by construction.

Each check is a function registered with a stable id, a one-line description and
a severity. ERROR blocks a render of the questions it names; WARN is reported and
does not block. A check yields ``(question id or None, message)`` pairs; the
runner turns them into Findings.

A graph may be **partial**: the tabs a dictation touches and their ancestors,
read for a check over those alone (``Graph.scope``). Every rule runs over it.
What a rule does not report there is only what could be owed to a tab outside
it — a term leading to a question below, whose tab was not read. Nothing
that reads up the lineage is spared, because the ancestors are in the graph or the graph is refused:
``scope-closed`` says where one is missing. What a partial check cannot do is
see a fault that stands wholly outside it, or between a tab in it and one out
of it — a word defined twice, an id used twice — and a change that could
make one is the whole notebook's to check.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

from . import project, text
from .model import (ANSWERERS, CANON, CITATION_HEADINGS, CLAIM, GLYPHS, TRADITION, Graph, KINDS,
                    MODES, RELATIONS, SECTIONS, STANDINGS, STATES, Work)

ERROR = "ERROR"
WARN = "WARN"
#: a finding whose cause is a tab the read did not take: the rule waits on
#: it, or on a pending note's being applied, and the message names which
WAIT = "WAIT"
#: work not yet done and no fault: what a root with no answer of record
#: yet does not state, and what stands beneath it unraised
OWED = "OWED"
#: a standing state that is no fault, said in one quiet line
NOTE = "NOTE"
#: a ``reach`` finding a reader has read as the plain word: not reported,
#: only counted
READ = "READ"

#: the two verdicts a reading of a ``reach`` use gives: the plain word, or
#: the defined sense
ORDINARY = "ordinary"
TERM = "term"
VERDICTS = (ORDINARY, TERM)

#: the severities below ERROR that ``check.py`` prints and counts apart
BELOW = (WAIT, OWED, NOTE)

#: The three sources a hinge's thesis part must name, as they are written.
PROVENANCE = ("model:", "harness:", "canon:")

#: A headline that is a machine's handle rather than a reader's: `term-001`.
HANDLE = re.compile(r"[A-Za-z]\w*[-_]\d+")

#: Words that stand in for an absent optional field instead of leaving it out.
SENTINELS = ("none", "n/a", "na", "-", "\u2014", "nil", "null")

#: ``(question, message)``, or with a third item, the severity this one
#: finding takes in place of the check's (``None`` keeps it), and a fourth,
#: the finding's ``detail``
Yield = Iterator[tuple]


@dataclass
class Check:
    id: str
    description: str
    severity: str
    fn: Callable[[Graph], Yield]
    #: the severity over a partial graph, where it is not ``severity``: a
    #: rule whose finding may be owed only to a tab the read did not take
    #: is reported there and does not block
    scoped: Optional[str] = None

    def severity_over(self, graph: Graph) -> str:
        return self.scoped if graph.partial and self.scoped else self.severity


@dataclass
class Finding:
    check: str
    severity: str
    question: Optional[str]
    message: str
    #: what a reader needs beyond the message, where a check gives it: the
    #: tabs a WAIT waits on, and for ``reach`` the use and its key
    detail: Optional[dict] = None

    def line(self) -> str:
        return "%-5s %-21s %-14s %s" % (
            self.severity, self.check, self.question or "-", self.message)

    def as_dict(self) -> dict:
        out = {"check": self.check, "severity": self.severity,
               "question": self.question, "message": self.message}
        if self.detail:
            out.update(self.detail)
        return out


CHECKS: List[Check] = []


def check(cid: str, description: str, severity: str = ERROR,
          scoped: Optional[str] = None):
    def register(fn: Callable[[Graph], Yield]) -> Callable[[Graph], Yield]:
        CHECKS.append(Check(cid, description, severity, fn, scoped))
        return fn
    return register


# -- text helpers -----------------------------------------------------------

def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def _words(text: str) -> List[str]:
    return re.findall(r"[0-9a-z']+", (text or "").lower())


def _shared_run(anchor: str, target: str, n: int = 8) -> Optional[str]:
    """The first run of ``n`` or more consecutive anchor words found in target."""
    a, t = _words(anchor), _words(target)
    if len(a) < n or len(t) < n:
        return None
    windows = {" ".join(t[i:i + n]) for i in range(len(t) - n + 1)}
    for i in range(len(a) - n + 1):
        run = " ".join(a[i:i + n])
        if run in windows:
            return run
    return None


def _clip(text: str, width: int = 60) -> str:
    one = re.sub(r"\s+", " ", (text or "").strip())
    return one if len(one) <= width else one[:width - 1] + "…"


# -- structural checks ------------------------------------------------------

@check("anchor-substring",
       "every anchor of every term is an exact substring of its thesis text")
def anchor_substring(graph: Graph) -> Yield:
    for q in graph.questions:
        for thesis in q.theses:
            for term in list(thesis.terms) + list(thesis.mentions):
                for anchor in term.anchors:
                    if anchor not in thesis.text:
                        yield q.id, ("term %r: anchor is not a verbatim substring "
                                     "of the thesis text: %r"
                                     % (term.title, _clip(anchor)))
                    elif re.search(r"\n[ \t]*\n", anchor):
                        # the renderer places a chip within one block; an anchor
                        # crossing a blank line has no one place to put it
                        yield q.id, ("term %r: anchor runs across a blank line, so "
                                     "it spans two blocks: %r"
                                     % (term.title, _clip(anchor)))


def _overlapping(haystack: str, needle: str) -> int:
    """Occurrences counted the way the renderer places chips: every start,
    overlapping ones included. ``that that`` stands twice in ``that that
    that`` and gets two chips, so it has to count as two here."""
    found, at = 0, haystack.find(needle)
    while at != -1:
        found += 1
        at = haystack.find(needle, at + 1)
    return found


@check("anchor-unique",
       "an anchor occurs once across the answers on the tab it is taken from")
def anchor_unique(graph: Graph) -> Yield:
    """Two occurrences give the renderer two places to put one chip, and give
    the links sidecar two spans to mean by one string. Where a clause really
    is said twice, the term takes the longer passage that says it once.

    The scope is the tab's Thesis section and not the one answer, because
    that is the scope a link is resolved in: the sidecar hands out runs of an
    anchor in page order across the whole section, and the reader files a
    term under the first answer whose text holds its anchors. An anchor that
    stands once in its own answer and once in the answer above it would be
    linked, and read back, on the wrong answer — with nothing said, since
    each answer on its own is fine. A citation's note under an answer stands
    in the same section, so it is counted too.

    Counted plain, as the sidecar resolves an anchor: the page holds the
    characters and keeps the emphasis beside them, so a clause said once in
    bold and once plain is said twice where the link is placed, and the
    link would take the first.
    """
    for q in graph.questions:
        section = "\n\n".join(
            [text.plain(thesis.text) for thesis in q.theses]
            + [text.plain(part) for thesis in q.theses for trad in thesis.traditions
               for part in (trad.note, trad.counter) if part])
        for thesis in q.theses:
            own_text = text.plain(thesis.text)
            for term in list(thesis.terms) + list(thesis.mentions):
                for anchor in term.anchors:
                    plain = text.plain(anchor)
                    own = _overlapping(own_text, plain) if plain else 0
                    found = _overlapping(section, plain) if plain else 0
                    if own > 1:
                        yield q.id, ("term %r: its anchor occurs %d times in the "
                                     "thesis text, so which occurrence carries "
                                     "the chip is undecided" % (term.title, own))
                    elif own and found > 1:
                        yield q.id, ("term %r: its anchor occurs %d times across "
                                     "the answers on this tab, so the link and the "
                                     "reader would take it on another answer"
                                     % (term.title, found))


@check("term-target",
       "every term, mention and shadowing definition names an existing question")
def term_target(graph: Graph) -> Yield:
    """A shadow points a definition at the question its word has earned, so it
    is an edge like the others. It may not point at its own tab: there the
    thesis already fixes the sense, and a definition saying it again is the
    same datum in a second home."""
    known = {q.id for q in graph.questions}
    # a partial graph holds what stands above its questions and not what
    # stands below: a target it does not hold is a tab that was not read
    elsewhere = graph.partial
    unread = graph.unread_names()
    for q in graph.questions:
        for term in q.terms():
            if term.to not in known and not elsewhere:
                yield _missing(q.id, "term %r leads to %r" % (term.title, term.to),
                               term.to, unread)
        for mention in q.mentions():
            if mention.to not in known and not elsewhere:
                yield _missing(q.id, "mention %r points at %r" % (mention.title, mention.to),
                               mention.to, unread)
        for definition in q.definitions:
            if not definition.question:
                continue
            if definition.question not in known:
                if elsewhere:
                    continue
                yield _missing(q.id, "definition %r shadows %r" % (
                    definition.word, definition.question), definition.question, unread)
            elif definition.question == q.id:
                yield q.id, ("definition %r shadows its own question, whose "
                             "thesis already fixes the sense" % definition.word)


def waiting(qid: Optional[str], message: str, on: Iterable[str],
            what: str = "whose tab was not read") -> tuple:
    """A finding that waits on ``on``, named in its message and its detail."""
    names = sorted(set(on))
    return (qid, "%s; waits on %s, %s" % (message, ", ".join(repr(n) for n in names), what),
            WAIT, {"waits_on": names})


def _on_pending(qid: Optional[str], said: str, when: str) -> tuple:
    """A finding that stands only in a pending note: not yet the tab's word."""
    return (qid, "%s; it stands only in a pending note, which waits on the run "
                 "that applies it: %s" % (said, when), WAIT, {"waits_on": ["pending note"]})


def _missing(qid: str, said: str, target: str, unread: Set[str]) -> tuple:
    """An edge to a question the graph does not hold: a tab the document
    lists and the read did not take waits on it; anything else is no
    question."""
    if target in unread:
        return waiting(qid, said, [target])
    return qid, "%s, which is no question" % said


#: a link's target that is a place in the document: a bare fragment, or a
#: notebook's URL with one
_IN_DOCUMENT = re.compile(r"^(?P<base>https?://[^#\s]*/artifact/[^#\s]*)?#(?P<at>\S+)$")


def notebook_tabs(graph: Graph) -> Set[str]:
    """The ids of the tabs the document lists, read or not, as far as the
    graph records them."""
    return {q.tab for q in graph.questions} | {u.tab for u in graph.unread if u.tab}


def _link_place(graph: Graph, own_tab: str, href: str,
                tabs: Optional[Set[str]] = None) -> Optional[Tuple[str, str]]:
    """(tab id, block id) a link leads to, or None for one that leaves the
    notebook: a bare fragment is a block of the tab it stands on, and an
    artifact's URL with ``#<tab>.<block>`` a block of that tab where the URL
    is the notebook's address or the tab is one the document lists. The
    notebook has more than one address (``/artifact/<id>`` and
    ``/code/artifact/<document id>``), and a tab's id is the notebook's
    whichever is spelled; a URL that is neither leads to another document,
    whose links are content."""
    found = _IN_DOCUMENT.match(href or "")
    if not found:
        return None
    base, at = found.group("base"), found.group("at")
    if not base:
        return own_tab, at
    tab, _, block = at.partition(".")
    if not block:
        return None
    ours = bool(graph.artifact) and base.rstrip("/") == graph.artifact.rstrip("/")
    if not ours and tab not in (notebook_tabs(graph) if tabs is None else tabs):
        return None  # another document's, which is content
    return tab, block


@check("link-target", "every link to a place in the notebook leads to a block that stands")
def link_target(graph: Graph) -> Yield:
    """A link carries a block's id, and a block deleted or moved to another
    tab leaves every link to it pointing nowhere — a glossary entry moved
    upward leaves the links from its word on the tab it left. The graph
    holds no link of its own, so this reads the links and the blocks a read
    of each tab kept (``page.py``'s, carried by ``read.py``): a link within
    a tab to a block that tab does not hold, and one to another tab that
    was read and does not hold it, are errors; one to a tab not read waits
    on it. A tab read without its blocks is not judged, nor is a link to
    one."""
    by_tab = {q.tab: q for q in graph.questions}
    tabs = notebook_tabs(graph)
    for q in graph.questions:
        if q.blocks is None:
            continue
        for link in q.links:
            place = _link_place(graph, q.tab, link.href, tabs)
            if place is None:
                continue
            tab, block = place
            said = "the link on %r leads to %s" % (_clip(link.words, 40), link.href)
            if tab == q.tab:
                if block not in q.blocks:
                    yield q.id, "%s, a block this tab does not hold" % said
                continue
            target = by_tab.get(tab)
            if target is None:
                named = [u.name for u in graph.unread if u.tab == tab]
                if named:
                    yield waiting(q.id, said, named)
                elif graph.incomplete and any(not u.tab for u in graph.unread):
                    # a graph that recorded no tab ids for what it did not read
                    yield waiting(q.id, said, [tab], "a tab that was not read")
                else:
                    yield q.id, "%s, on a tab the document does not list" % said
            elif target.blocks is None:
                yield waiting(q.id, said, [target.id], "whose blocks were not read")
            elif block not in target.blocks:
                yield q.id, "%s, a block %s does not hold" % (said, target.id)


@check("tradition-target", "every tradition edge names a question that is a tradition")
def tradition_target(graph: Graph) -> Yield:
    """Nothing validated these at all, so a citation could name a tradition
    that was never written and the renderer would drop the chip in silence —
    which is how the live notebook came to cite a Foucault it does not hold.

    A definition's borrowing is the same edge under another name and is checked
    here rather than under a rule of its own.
    """
    known = {q.id for q in graph.questions}
    traditions = set(graph.tradition_ids())
    for q in graph.questions:
        edges = [("tradition edge", t.to)
                 for thesis in q.theses for t in thesis.traditions]
        edges += [("definition %r borrows from" % d.word, d.tradition.to)
                  for d in q.definitions if d.tradition]
        for what, to in edges:
            if to not in known:
                if not graph.partial:  # a party's tab this read did not take
                    yield _missing(q.id, "%s %r" % (what, to), to, graph.unread_names())
            elif to not in traditions:
                yield q.id, ("%s %r, which is a question "
                             "of this graph and not a tradition" % (what, to))


@check("term-total", "every term and mention has at least one anchor and a target")
def term_total(graph: Graph) -> Yield:
    # a mention too: no edge, but placed by its anchor as a term is, and one
    # with none has no place on the page and no answer to be read back under
    for q in graph.questions:
        for what, term in ([("term", t) for t in q.terms()]
                           + [("mention", m) for m in q.mentions()]):
            if not [a for a in term.anchors if a.strip()]:
                yield q.id, "%s %r carries no anchor" % (what, term.title)
            if not term.to.strip():
                yield q.id, "%s %r names no target" % (what, term.title)


@check("one-root",
       "each project has exactly one question that nothing in the project raises, and "
       "it is not a tradition")
def one_root(graph: Graph) -> Yield:
    """The kind says what a question with no raiser may be, and
    ``scope-closed`` leans on it over a partial graph, so a root's kind and
    its place have to agree: a question of kind root has no raiser, and on a
    whole graph a question with no raiser is of kind root.

    A partial graph may stand wholly below the root — a party's tab alone,
    which has no ancestors — so there the root's absence says nothing;
    ``scope-closed`` vouches for the kind of every question read.
    """
    ins = project.in_edges(graph)
    on_unread = graph.raised_on_unread()
    unanswered = unanswered_roots(graph)
    by_id = graph.by_id()
    for q in graph.questions:
        own = sorted(s for s in ins.get(q.id, [])
                     if s in by_id and by_id[s].project == q.project)
        if q.kind == "root" and own and not q.tradition:
            # a tradition's head with a raiser is ``tradition-isolated``'s;
            # a raiser in an earlier project is what makes a project's end a
            # question of another's, and ``project-order`` holds its direction
            yield q.id, ("its kind is root, and a term edge leads to it from %s"
                         % ", ".join(own))
        elif q.kind != "root" and not ins.get(q.id) and not graph.partial:
            said = "nothing raises it, and its kind is %r rather than root" % q.kind
            if on_unread.get(q.id):
                # its header list names a raiser whose tab was not read
                yield waiting(q.id, said, on_unread[q.id])
            elif unanswered.get(q.project) and not q.tradition:
                yield q.id, said + _owed(unanswered[q.project]), OWED
            else:
                yield q.id, said
    found = project.candidates(graph)
    several = len(found) > 1
    for name in project.projects(graph):
        roots = found.get(name, [])
        where = " in project %s" % name if several else ""
        if len(roots) == 1:
            continue
        if not roots:
            if graph.partial:
                continue
            said = ("no question is a root%s: every non-tradition question "
                    "has an incoming term edge" % where)
            mine = sorted(u.name for u in graph.unread if u.project == name)
            if mine:
                yield waiting(None, said, mine)
            else:
                yield None, said
        else:
            said = "%d roots%s, expected one: %s" % (len(roots), where, ", ".join(roots))
            # owed only beneath a project's one root while it is unanswered:
            # the unraised are the same fact as the owed lines on each; where
            # two questions of kind root stand, it is a fault, answered or not
            explained = [r for r in roots if on_unread.get(r) and not graph.partial]
            if explained and len(roots) - len(explained) <= 1:
                yield waiting(None, said, [u for r in explained for u in on_unread[r]])
            elif unanswered.get(name) and not graph.partial:
                yield None, said + _owed(unanswered[name]), OWED
            else:
                yield None, said


def unanswered_roots(graph: Graph) -> Dict[str, List[str]]:
    """project -> its one root, where the project holds exactly one question
    of kind root and that root holds no answer of record yet: in thread, or
    with no answer at all. What it does not yet state, and what stands
    beneath it unraised, is work owed. A project with two roots owes
    nothing: that is a fault, answered or not."""
    roots: Dict[str, List] = {}
    for q in graph.questions:
        if q.kind == "root" and not q.tradition:
            roots.setdefault(q.project, []).append(q)
    return {p: [qs[0].id] for p, qs in roots.items()
            if len(qs) == 1 and (qs[0].state == STATES[1] or not qs[0].theses)}


def _owed(roots: Iterable[str]) -> str:
    return ("; the root %s holds no answer of record yet, so this is work owed "
            "and not a fault" % " and ".join(sorted(roots)))


@check("scope-closed",
       "a partial graph holds every question it was read for, and their ancestors")
def scope_closed(graph: Graph) -> Yield:
    """A partial graph is checked as if what stands above its questions were
    all there, so it has to be. A question with no term edge leading to it is
    a root, or a tradition's head, or a question whose raiser's tab was not
    read — and the kind says which of those it can be: only a root is asked
    as one. Nothing below a question is needed; everything above it is.

    The reader holds the same rule from the other side, where it can: a tab
    whose header list names a raiser whose tab was not read is refused before
    the graph is written. This is the half a graph file can decide alone. A
    question with two raisers, one read and one not, has an edge leading to
    it here and looks whole; only the header list shows the other, which is
    why a partial graph is built by ``read.py --scope`` and not by hand.
    """
    if not graph.partial:
        return
    known = {q.id for q in graph.questions}
    for qid in graph.scope:
        if qid not in known:
            yield qid, "the graph was read for %s, and holds no such question" % qid
    ins = project.in_edges(graph)
    for q in graph.questions:
        # a tradition's head is another party's root: nothing of the author's
        # raises it, and its tab was read for the citations that reach it
        if not ins.get(q.id) and q.kind != "root" and not q.tradition:
            yield q.id, ("nothing in the graph raises it, and it is not a root: "
                         "the tab of whatever raises it was not read, so every "
                         "rule over its lineage would read over a gap")


@check("tradition-isolated",
       "a tradition is reached only from its own party, and never from the main tree")
def tradition_isolated(graph: Graph) -> Yield:
    """A tradition is another party's notebook, joined to this one by tradition
    edges and by nothing else.

    Within that party's own lineage a term edge is ordinary: the reconstruction
    may raise its own questions and answer them, which is what makes it a
    notebook rather than a stub. What it may not have is a term edge from
    somewhere in the principal's lineage, which would put another party's
    answer under his own question.
    """
    by_id = graph.by_id()
    main: Set[str] = set()
    for root in project.project_roots(graph):
        main |= project.reachable_from(graph, root)
    for src, term in graph.term_edges():
        target = by_id.get(term.to)
        if target is not None and target.party != src.party:
            yield src.id, ("term %r raises a question whose party is %r; a term edge "
                           "runs inside one party's lineage, and a tradition edge is "
                           "the only thing that crosses" % (term.title, target.party))
    for q in graph.questions:
        if q.tradition and q.id in main:
            yield q.id, "tradition question is reachable from the root, so it is in the main tree"


@check("project-order",
       "a term edge leaves its project only for a later one, and a mention only for an "
       "earlier one or the tradition project")
def project_order(graph: Graph) -> Yield:
    """A notebook of several projects is one graph, and a project is a part
    of it whose entry is raised from an earlier project. So a term edge may
    leave its project, and only for a later one: the earlier project's
    clause is what the later one answers to, as a constraint read in the
    notebook, and a turn carries across that edge only what is already
    Claude's own. The other thing that may cross is a mention, which points
    without raising. A mention runs only one way: to a project earlier in the
    order the projects depend on one another, the order their roots stand
    in, so that a project depended on never points at what depends on it;
    and to the tradition project from any, since every project reads its
    parties. A notebook of one project has nothing to cross.
    """
    if len(graph.projects) < 2:
        return
    rank = {name: i for i, name in enumerate(graph.projects)}
    by_id = graph.by_id()
    for q in graph.questions:
        if q.tradition:
            continue
        for term in q.terms():
            target = by_id.get(term.to)
            if target is None or target.tradition or target.project == q.project:
                continue
            if rank.get(q.project, len(rank)) < rank.get(target.project, len(rank)):
                continue
            yield q.id, ("term %r raises %s, a question of project %s, which stands "
                         "before project %s; a term edge crosses only from an earlier "
                         "project to a later one"
                         % (term.title, target.id, target.project, q.project))
        for mention in q.mentions():
            target = by_id.get(mention.to)
            if target is None or target.tradition or target.project == q.project:
                continue
            if target.project == TRADITION:
                continue
            if rank.get(target.project, len(rank)) >= rank.get(q.project, len(rank)):
                yield q.id, ("mention %r points at %s, in project %s, which stands "
                             "after project %s; a project points only at one it "
                             "depends on, earlier in the order"
                             % (mention.title, target.id, target.project, q.project))


@check("acyclic", "the term graph is acyclic")
def acyclic(graph: Graph) -> Yield:
    """Depth first, with the path held here rather than on the call stack: a
    chain of a thousand questions, each raising the next, is a graph and not
    a recursion limit. Each cycle is reported once, from the first question
    on it the walk reached."""
    out = project.out_edges(graph)
    colour: Dict[str, int] = {}  # 1 on the path, 2 done
    reported: Set[Tuple[str, ...]] = set()
    for q in sorted(graph.questions, key=lambda x: x.id):
        if q.id in colour:
            continue
        colour[q.id] = 1
        path = [q.id]
        pending = [iter(out.get(q.id, []))]
        while pending:
            nxt = next(pending[-1], None)
            if nxt is None:
                colour[path.pop()] = 2
                pending.pop()
            elif nxt not in colour:
                colour[nxt] = 1
                path.append(nxt)
                pending.append(iter(out.get(nxt, [])))
            elif colour[nxt] == 1:
                cycle = path[path.index(nxt):] + [nxt]
                key = tuple(sorted(set(cycle)))
                if key not in reported:
                    reported.add(key)
                    yield cycle[0], "term edges form a cycle: %s" % " -> ".join(cycle)


@check("unique-ids",
       "question ids, tab ids and body ids are each unique, and a headline on its tab")
def unique_ids(graph: Graph) -> Yield:
    # the chip key drops every character an id may carry and a key may not, so
    # two ids can collide on one key — and a chip is how a rendered tab names
    # another, so the reader could not tell which of them was meant. Asked of
    # the renderer rather than spelled again here: a second copy of the rule is
    # a second rule, and this one was already a case behind.
    from .render import chip_key  # here, because render imports this module
    chips = [(chip_key(q.id), q.id) for q in graph.questions]
    for label, values in (("question id", [(q.id, q.id) for q in graph.questions]),
                          ("chip key", chips),
                          ("tab id", [(q.tab, q.id) for q in graph.questions]),
                          ("body id", [(q.body, q.id) for q in graph.questions])):
        seen: Dict[str, List[str]] = {}
        for value, owner in values:
            seen.setdefault(value, []).append(owner)
        for value, owners in sorted(seen.items()):
            if len(owners) > 1:
                yield owners[0], "%s %r is used by %d questions: %s" % (
                    label, value, len(owners), ", ".join(owners))
    # the page files an application under an answer by its headline alone,
    # and reads two answers at one headline as one
    for q in graph.questions:
        titles: Dict[str, int] = {}
        for thesis in q.theses:
            titles[thesis.title.strip()] = titles.get(thesis.title.strip(), 0) + 1
        for title, times in titles.items():
            if times > 1:
                yield q.id, ("headline %r stands on %d answers of this question, and "
                             "the page tells its answers apart by headline alone"
                             % (_clip(title), times))


@check("no-restatement",
       "the question text restates no anchor of a term edge that leads to it")
def no_restatement(graph: Graph) -> Yield:
    # on the words and not on how they are drawn: an anchor keeps its
    # emphasis and may close its sentence, and a question does neither
    for q in graph.questions:
        target = _norm(text.plain(q.question))
        for src, term in graph.incoming(q.id):
            for anchor in term.anchors:
                plain = text.plain(anchor)
                normalised = _norm(plain).rstrip(".!?;:,")
                if normalised and normalised in target:
                    yield q.id, ("the question restates the anchor of term %r on %s"
                                 % (term.title, src.id))
                    continue
                run = _shared_run(plain, q.question)
                if run:
                    yield q.id, ("the question repeats 8+ words of the anchor of term "
                                 "%r on %s: %r" % (term.title, src.id, run))


@check("vocabulary",
       "mode, state, kind, party, application standing and tradition.relation are "
       "in their vocabularies")
def vocabulary(graph: Graph) -> Yield:
    if graph.mode not in MODES:
        yield None, "mode %r is not one of %s" % (graph.mode, ", ".join(MODES))
    for q in graph.questions:
        if q.state not in STATES:
            yield q.id, "state %r is not one of %s" % (q.state, ", ".join(STATES))
        if q.kind not in KINDS:
            yield q.id, "kind %r is not one of %s" % (q.kind, ", ".join(KINDS))
        if not q.party.strip():
            yield q.id, "party is empty; every question belongs to one"
        for note in q.notes:
            if note.section.strip().lower() not in SECTIONS:
                yield q.id, ("a note names the section %r, which is none of %s; "
                             "it would be written to a heading that never "
                             "renders" % (note.section, ", ".join(SECTIONS)))
        for _, app in q.applications():
            if app.standing not in STANDINGS:
                yield q.id, "application %r: standing %r is not one of %s" % (
                    app.name, app.standing, ", ".join(STANDINGS))
        for thesis in q.theses:
            if thesis.state not in STATES:
                yield q.id, "thesis %r: state %r is not one of %s" % (
                    _clip(thesis.title, 30), thesis.state, ", ".join(STATES))
            # assent is required, so "none" is a real value there; a deadlock is
            # optional, so a word standing in for its absence is pure noise
            for term in thesis.terms:
                if term.deadlock and term.deadlock.counter.strip().lower() in SENTINELS:
                    yield q.id, ("term %r: deadlock reads %r; leave it out instead"
                                 % (term.title, term.deadlock.counter.strip()))
            for trad in thesis.traditions:
                if trad.relation not in RELATIONS:
                    yield q.id, "tradition %r: relation %r is not one of %s" % (
                        trad.to, trad.relation, ", ".join(RELATIONS))


@check("headline-not-identifier",
       "a headline names its content rather than standing in as a handle", WARN)
def headline_not_identifier(graph: Graph) -> Yield:
    """What survives of the retired no-ids-in-prose, narrowed to the thing it
    was really after. A headline summarises; it need not be a sentence, and it
    may well be what a link points at. What it may not be is opaque —
    `term-001` tells a reader nothing — or a bare question id, which names a
    tab and not this thing.

    The notebook called it a title until the root's own answer turned out to
    use that word in its ordinary sense ("the commit … is titled"). The field
    in the graph file keeps its old name: it never reaches the page.
    """
    ids = {q.id for q in graph.questions}
    for q in graph.questions:
        titled = [("thesis", t.title) for t in q.theses]
        titled += [("term", t.title) for t in q.terms()]
        titled += [("mention", m.title) for m in q.mentions()]
        titled += [("application", a.name) for _, a in q.applications()]
        for what, title in titled:
            bare = (title or "").strip()
            if bare in ids:
                yield q.id, ("%s headline %r is a question id, which names a tab "
                             "and not this" % (what, bare))
            elif HANDLE.fullmatch(bare):
                yield q.id, "%s headline %r is a handle and not a name" % (what, bare)


@check("verbatim-collision",
       "no landed answer uses a word the notebook defines elsewhere", WARN)
def verbatim_collision(graph: Graph) -> Yield:
    """An answer recorded in canon cannot change; the notebook's defined
    words can. So where a landed answer uses, in any regular form, a word the
    notebook defines on another question, the finding goes where the word is
    defined, since that is the one that can give way. An answer held or in
    thread is in the notebook only, and is reworded like any other part:
    ``reach`` judges it where it stands. `priority` and `title` went that way once the
    root's answer turned out to say "priorities" and "titled".

    Only the word is decided here. Whether the answer uses it in the defined
    sense is a reading, and a word its own question defines is exempt: that
    definition fixed its sense against that very answer.
    """
    # the plain texts and the forms once each, not once per pair: there are
    # as many pairs as definitions times landed answers
    verbatim = [(q, thesis, text.plain(thesis.text)) for q in graph.questions
                for thesis in q.theses if thesis.state == STATES[-1]]
    for owner in graph.questions:
        for definition in owner.definitions:
            if definition.imported:
                continue  # it defines nothing here, and cannot give way
            forms = text.forms(definition.word)
            for q, thesis, body in verbatim:
                if q.id == owner.id or q.project != owner.project:
                    continue
                used = [form for form in forms if text.occurrences(body, form, True)]
                if used:
                    yield owner.id, ("%r is defined here, and the answer on %s, "
                                     "landed in canon, uses it as %s; those words "
                                     "cannot change, so this one should"
                                     % (definition.word, q.id,
                                        ", ".join(repr(u) for u in used)))


@check("assent-present", "every thesis has a non-empty assent")
def assent_present(graph: Graph) -> Yield:
    for q in graph.questions:
        for thesis in q.theses:
            if not thesis.assent.strip():
                yield q.id, "thesis %r records no assent" % _clip(thesis.title)


@check("definition-anchorable",
       "a definition's word occurs in an answer or in the question's hinge")
def definition_anchorable(graph: Graph) -> Yield:
    """As a word, and in whichever regular form the sentence wants.

    A glossary entry is a headword, so a thesis that only ever says `grants`
    has anchored `grant` as properly as one that says the base — and the
    renderer puts the link on the form that stands there. What it cannot do is
    anchor letters hidden inside a longer word, which is what asking for a
    substring allowed: `grant` was found in `grants`, the check passed, and
    the renderer had nowhere to put the link.

    A question brings a word in two ways: through an answer, or through the
    asker's parts of its hinge — the question half, which is what its asking
    stood on; the end, which is what the asking is for; and the method, how
    that end is read. The root has no ancestors, so a word its hinge
    presupposed, or its end needs, could be defined nowhere it could reach
    until the hinge counted. The answer's half does not count: it records
    how the answer was drawn, in the encoding's own words, and brings none
    in.
    """
    pools = {q.id: _anchoring(q) for q in graph.questions}
    above: Optional[Dict[str, Set[str]]] = None
    known = {q.id for q in graph.questions}
    for q in graph.questions:
        for definition in q.definitions:
            forms = text.forms(definition.word)
            if _uses(pools[q.id], forms):
                continue
            said = ("definition %r does not occur as a word, in any regular form, "
                    "in an answer or in the question's hinge" % definition.word)
            # used below, by a question that reaches the entry as ``reach``
            # computes it: the entry is doing its work where it is read
            if above is None:
                above = {x.id: _above(graph, x.id) for x in graph.questions}
            users = sorted(x for x, seen in above.items()
                           if x != q.id and q.id in seen and _uses(pools[x], forms))
            if users:
                yield (q.id, "definition %r is used below, in an answer or the hinge of "
                       "%s, which reach it" % (definition.word, ", ".join(users)), NOTE)
                continue
            if definition.imported and any(
                    _pending(note) and _uses([text.plain(note.body)], forms)
                    for note in q.notes):
                yield _on_pending(q.id, said, "it is anchored when the note is applied")
                continue
            # what reaches it and was not read may use it
            below = sorted(t for t in project.reachable_from(graph, q.id) | _targets(graph, q.id)
                           if t not in known and (t in graph.unread_names() or graph.partial))
            if below:
                yield waiting(q.id, said, below)
                continue
            yield q.id, said + ", nor below it, so the renderer cannot anchor it"


def _anchoring(q) -> List[str]:
    """Where a question brings a word in, as plain text: its answers, the
    notes on their tradition edges, and the asker's parts of its hinge."""
    pool = [text.plain(thesis.text) for thesis in q.theses]
    # a note on a tradition edge is part of the answer it hangs on, and an
    # imported word usually stands nowhere else on the tab
    pool += [text.plain("%s %s" % (edge.note, edge.counter))
             for thesis in q.theses for edge in thesis.traditions]
    if q.hinge is not None:
        pool.extend(text.plain(part) for _, part in q.hinge.asking())
    return pool


def _uses(pool: Iterable[str], forms: List[str]) -> bool:
    return any(text.occurrences(body, form, True) for body in pool for form in forms)


def _targets(graph: Graph, qid: str) -> Set[str]:
    """The term targets of every question reachable from ``qid``: the tabs
    below it, read or not."""
    by_id = graph.by_id()
    return {term.to for x in project.reachable_from(graph, qid) if x in by_id
            for term in by_id[x].terms()}


#: a note's opening word, as the notebook writes a pending one: ``pending:``,
#: or the word standing alone; never a longer word that begins with it
PENDING = re.compile(r"pending\b", re.I)


def _pending(note) -> bool:
    """A note opening with the word *pending*: a clause written to a later
    run, discharged when that run applies it (``dictation-pending``)."""
    return bool(PENDING.match(note.body.strip()))




@check("pressure-shape", "every question's pressure is a non-negative integer")
def pressure_shape(graph: Graph) -> Yield:
    """Pressure is the one scheduling number the principal sets by hand.

    The backlog, once stored as a priority and taken on trust because nothing
    recorded what was blocked behind what, is now computed — pressure summed
    along the term edges, since a question cannot be put until the answers
    above it have landed — so the only thing left to check is the shape of
    the number the sum runs over.
    """
    for q in graph.questions:
        if isinstance(q.pressure, bool) or not isinstance(q.pressure, int) or q.pressure < 0:
            yield q.id, "pressure %r is not a non-negative integer" % (q.pressure,)


@check("hinge-present",
       "every question carries a hinge with its question and thesis parts filled")
def hinge_present(graph: Graph) -> Yield:
    """A tradition was once exempt, on the reading that it is read rather than
    asked and so presupposes nothing here. But a reading has presuppositions of
    its own — that the text answers this question at all, and that what it says
    can be told from what the reader wants it to say — and the reconstruction
    was produced by some run, which is what the thesis part records. A
    tradition differs from the rest of the graph in its lineage and in nothing
    else.
    """
    for q in graph.questions:
        if q.hinge is None:
            yield q.id, ("no hinge: neither what the asking presupposes nor what "
                         "the answer was drawn from is recorded")
            continue
        missing = [name for name, part in (("question", q.hinge.question),
                                           ("thesis", q.hinge.thesis))
                   if not part.strip()]
        if missing:
            yield q.id, "the hinge records no %s part" % " and no ".join(missing)


@check("end-stated",
       "a project's root states an end and its method; a question below states the two "
       "together or neither; a party's question, and the tradition project's root, "
       "state neither")
def end_stated(graph: Graph) -> Yield:
    """The end is what the asking is for and the method is how the end is
    read and pursued: the human's judgement, stated at his root in his own
    words and inherited down the lineage, stated below only where a
    lineage's is narrower. Neither is a goal alone — an end nothing reads is
    a wish, and a reading with no end counts nothing — so a question that
    states one states the other. A party's question states none: reading a
    party has no end of ours, and its tabs are joined here by citation alone.

    Whether the end is right, and whether the method's counts would show it
    met, is no script's. The root's end stands on the human's own notebook
    of what he keeps things for, which this graph does not hold; a partial
    graph may stand wholly below the root, and there its absence says
    nothing.
    """
    for q in graph.questions:
        if q.hinge is None:
            continue  # `hinge-present` reports the absence itself
        parts = (("end", q.hinge.end), ("method", q.hinge.method))
        stated = [name for name, part in parts if part.strip()]
        missing = [name for name, part in parts if not part.strip()]
        if q.tradition or (q.project == TRADITION and q.kind == "root"):
            # the tradition project's root is read for the projects that cite
            # its parties, and states no end of its own, as a party does not
            if stated:
                yield q.id, ("a party's question states %s, and reading a party has "
                             "no end of ours" % " and ".join(stated))
        elif q.kind == "root":
            if missing:
                said = ("the root states no %s: what the asking is for, and how "
                        "that is read and pursued, are stated where everything "
                        "below inherits them" % " and no ".join(missing))
                if q.id in unanswered_roots(graph).get(q.project, []):
                    # the project's one root, put and not yet answered: the
                    # end is stated with the answer
                    yield q.id, said + _owed([q.id]), OWED
                else:
                    yield q.id, said
        elif len(stated) == 1:
            yield q.id, ("the hinge states %s and no %s, and the two are stated "
                         "together" % (stated[0], missing[0]))


#: what the notebook calls the one it is kept for where the user is meant:
#: the definite noun, and its possessive with it. "A human" is left to the
#: reader: it names a kind as often as it names the user.
_NOT_THE_USER = re.compile(r"\bthe human\b", re.I)


def not_the_user(prose: str) -> str:
    """The words of ``prose`` that name the user otherwise than the user, by
    the rule `user-named` holds the notebook's own words to; '' where none.
    A question drafted for the AI is held to it too (`public.py
    question`)."""
    found = _NOT_THE_USER.search(text.plain(prose or ""))
    return found.group(0) if found else ""


@check("user-named",
       "the notebook's own words name the one it is kept for the user, never the human")
def user_named(graph: Graph) -> Yield:
    """One name for one party. The one the notebook is kept for is the user
    wherever the notebook speaks of that party, and "the human" is the one
    other name a script can tell is meant for it, so it is the one this
    finds: in every part ``_prose`` judges, applications among them, and in
    the answer's hinge, which is the notebook's words too.

    A pronoun standing for the user — he, him, his, himself — is the same
    fault, and no script can tell whom a pronoun stands for: a party's tab
    says "he" of its author, and an answer says it of Euthyphro. So that half
    is held by reading. A party's own words are the party's, so a party's
    question is not read here; where its tab speaks of the user, the reading
    finds it. Canon's words are verbatim: a landed question's own words, like
    a landed answer, are not the notebook's to change, and are not read.
    """
    for q in graph.questions:
        if q.tradition:
            continue
        parts = [(what, prose) for what, prose in _prose(q)
                 if not (what == "the question" and q.state == STATES[-1])]
        if q.hinge is not None:
            parts.append(("the answer's hinge", q.hinge.thesis))
        for what, prose in parts:
            found = not_the_user(prose)
            if found:
                yield q.id, ("%s says %r where it means the user, and the one the "
                             "notebook is kept for is named the user"
                             % (what, found))


@check("provenance-complete",
       "a hinge's thesis part names a model, a harness and a canon reference",
       WARN)
def provenance_complete(graph: Graph) -> Yield:
    for q in graph.questions:
        if q.hinge is None or not q.hinge.thesis.strip():
            continue  # `hinge-present` reports the absence itself
        lowered = q.hinge.thesis.lower()
        missing = [mark[:-1] for mark in PROVENANCE if mark not in lowered]
        if missing:
            yield q.id, "the hinge thesis names no %s" % ", no ".join(missing)


@check("definition-once", "a word is defined once in the whole graph")
def definition_once(graph: Graph) -> Yield:
    """One sense per word, everywhere — the glossary's own presupposition.

    The rule was once scoped to the tab tree, on the reading that a word
    defined on two questions neither of which is under the other is two words
    and the reader is told which by the tab he is on. That reading licenses
    exactly the drift it was meant to catch: `prior` stood defined twice, on
    `alignment` and on `hypomnemata`, with nothing firing — and a reader who
    met the word on a third tab had no way to tell which entry he was reading.
    The defect was the second entry, not the sense: a word may well have one
    sense and two bearers, as `prior` does. A word that must carry two senses
    needs two words; a word with one needs one entry.

    What the entry must be reachable from is the users of the word, and the
    reader reaches it over the graph's ancestors rather than over the
    breadcrumb: a question may be raised by several clauses, so the tab tree
    is one path through a DAG and not the whole of what stands above. A word
    no user can reach that way is either a definition on the wrong question or
    a line missing an edge, which ``reach`` decides.

    An import is not counted: it has no body, and what it says is that this
    question brings in a party's word in the party's own sense. The sense is
    still stated once, on the party's tab. Two questions may import the same
    word, because each is declaring its own dependency on it.
    """
    where: Dict[Tuple[str, str], List[str]] = {}
    spelling: Dict[Tuple[str, str], str] = {}
    for q in graph.questions:
        for definition in q.definitions:
            if definition.imported:
                continue  # a pointer at a party's entry, not a second sense
            word = definition.word.strip().lower()
            if not word:
                continue
            # one sense per word in each project: a notebook of several keeps
            # each project's vocabulary its own, as its own notebook did
            key = (q.project, word)
            spelling.setdefault(key, definition.word)
            where.setdefault(key, []).append(q.id)  # every entry: two on one tab are two
    for key, owners in where.items():
        if len(owners) > 1:
            yield owners[0], "%r is defined here and again on %s" % (
                spelling[key], ", ".join("this same question" if o == owners[0] else o
                                         for o in owners[1:]))


@check("import-defined", "an imported word is defined by the party it names")
def import_defined(graph: Graph) -> Yield:
    """An import has no body: it says that this question brings in a party's
    word, in the sense the party's own glossary gives it. Where that glossary
    gives none, the word has no sense anywhere and the entry points at
    nothing — which is worse than leaving the word undefined, because the
    reader is sent somewhere for a sense that is not there."""
    for q in graph.questions:
        for definition in q.definitions:
            if not definition.imported:
                continue
            party = graph.get(definition.tradition.to)
            if party is None:
                continue  # tradition-target says so, and says it better
            if not any(text.fold(other.word) == text.fold(definition.word)
                       and not other.imported for other in party.definitions):
                yield q.id, ("imports %r from %s, which does not define it"
                             % (definition.word, definition.tradition.to))


def _senses(graph: Graph) -> Dict[str, Set[str]]:
    """The folded word -> the questions whose glossary fixes its sense.

    One question, where the graph is well formed. A word defined twice is
    ``definition-once``'s to report, and until it is answered a reader
    reaching either entry has reached the word, so both count here.
    """
    out: Dict[str, Set[str]] = {}
    for q in graph.questions:
        for d in q.definitions:
            if d.imported:
                continue
            owners = out.setdefault(text.fold(d.word), set())
            owners.add(q.id)
            if d.question:
                # a shadow: the sense is fixed by the question the word has
                # earned, and the entry stands for the users that cannot reach
                # it; that question, and what stands under it, reach the sense
                owners.add(d.question)
    return out


def _imported(graph: Graph) -> Dict[str, Set[str]]:
    """question -> the folded words it imports from a party."""
    out: Dict[str, Set[str]] = {}
    for q in graph.questions:
        words = {text.fold(d.word) for d in q.definitions if d.imported}
        if words:
            out[q.id] = words
    return out


def _above(graph: Graph, qid: str) -> Set[str]:
    """The questions whose glossary ``qid`` reaches: its ancestors and itself.

    A party's question reaches, besides its own party's lineage, what stands
    above every question that cites it. The reconstruction was made for those
    questions, and the tradition edge is the one thing that crosses between
    two parties; without it a party's root, which has no parent here, would
    reach nothing at all — not even the word `party`.
    """
    seen = project.ancestors(graph, qid) | {qid}
    q = graph.get(qid)
    if q is not None and q.tradition:
        for other in graph.questions:
            cites = {edge.to for thesis in other.theses
                     for edge in thesis.traditions}
            cites |= {d.tradition.to for d in other.definitions if d.tradition}
            if qid in cites:
                seen |= project.ancestors(graph, other.id) | {other.id}
    return seen


def glossary_reach(graph: Graph, qid: str) -> Set[str]:
    """The questions whose glossary ``qid`` reaches, as ``reach`` counts
    them: its ancestors and itself, and for a party's question what stands
    above every question that cites it."""
    return _above(graph, qid)


def _vocabulary(senses: Dict[str, Set[str]]) -> List[Tuple[str, List[str]]]:
    """The defined words longest first, each with its regular forms: computed
    once for a run, since every part of every question is read against it."""
    return [(word, text.forms(word)) for word in sorted(senses, key=lambda w: -len(w))]


def _words_used(vocabulary: List[Tuple[str, List[str]]], prose: str) -> List[Tuple[str, str]]:
    """Every defined word standing in ``prose`` as a word, longest first.

    Longest first and once per run, so that a word inside a longer defined one
    is counted as the longer: `term` inside `term edge` is the edge.
    """
    plain = text.plain(prose or "")
    if not plain.strip():
        return []  # a part left blank uses no word, and is not read for one
    taken: List[Tuple[int, int]] = []
    found: List[Tuple[int, str, str]] = []
    for word, forms in vocabulary:
        for form in forms:
            for run in text.occurrences(plain, form, True):
                span = (run.at, run.at + len(form))
                if any(a < span[1] and span[0] < b for a, b in taken):
                    continue
                taken.append(span)
                found.append((span[0], word, form))
    return [(word, form) for _, word, form in sorted(found)]


def _prose(q) -> Iterator[Tuple[str, str]]:
    """What the notebook writes on a question, each part judged on its tab.

    Not the rendered lines, which are the encoding's words and not his; not
    the answer's hinge, which records how the answer was drawn in those same
    words; and not an answer landed in canon, which cannot be reworded at
    all. An answer held or in thread is in the notebook only, whoever gave
    it, so it is judged like the rest; so are the asker's parts of the
    hinge, what the asking stood on, what it is for and how that is read,
    which are his words and bring words in.
    """
    yield "the question", q.question
    if q.hinge is not None:
        for name, part in q.hinge.asking():
            # the question half has always been "the question's hinge" here
            yield "the question's %s" % ("hinge" if name == "question" else name), part
        if q.hinge.cue:
            # the situation the end's clauses govern: the asker's words too
            yield "the end's cue", q.hinge.cue
    for definition in q.definitions:
        yield "%s %s" % (GLYPHS["glossary"], definition.word), definition.body
        if definition.tradition is not None and definition.tradition.note:
            yield ("the note on %s %s" % (GLYPHS["glossary"], definition.word),
                   definition.tradition.note)
    for note in q.notes:
        yield "a note", note.body
    for thesis in q.theses:
        yield "a headline", thesis.title
        if thesis.state != STATES[-1]:  # canon's words are verbatim-collision's
            yield "an answer", thesis.text
        for term in thesis.terms:
            yield "the term %r" % _clip(term.title), term.title
            if term.deadlock:
                yield ("the deadlock on %r" % _clip(term.title),
                       "%s %s" % (term.deadlock.counter, term.deadlock.attenuation))
            if term.suspended:
                yield "the suspension on %r" % _clip(term.title), term.suspended
            if term.cue:
                yield "the cue on %r" % _clip(term.title), term.cue
        for mention in thesis.mentions:
            yield "the mention %r" % _clip(mention.title), mention.title
        for edge in thesis.traditions:
            yield "the note on %s" % edge.to, "%s %s" % (edge.note, edge.counter)
        for app in thesis.applications:
            yield ("%s %s" % (GLYPHS["application"], app.name),
                   "%s %s %s" % (app.name, app.what, app.note))
    for case in q.cases:
        # a case is the user's words through: the situation decided, the
        # verdict and its reason
        yield "the case %r" % _clip(case.name), "%s %s %s %s" % (
            case.name, case.situation, case.verdict, case.reason)


@check("reach", "a defined word is used where its sense can be reached")
def reach(graph: Graph) -> Yield:
    """The context rule, held over the notebook's own vocabulary.

    A turn carries canon above its question and nothing else. So a word the
    principal writes leans on a sense that will be in the turn only if the
    question fixing it stands above the one he is writing on. Where it does
    not, the line is missing an edge or the definition sits on the wrong
    question — and where the word is a party's, neither remedy applies,
    because a party's notebook never stands above a question of his: the word
    is imported, or it is not used.

    Which parts are his is the whole of what this turns on, and ``_prose``
    says. The rest is the encoding's own words: the rendered lines, the
    answer's hinge, and an answer landed in canon, which he cannot reword and
    which ``verbatim-collision`` reports where the word is defined.
    """
    senses = _senses(graph)
    vocabulary = _vocabulary(senses)
    imports = _imported(graph)
    above = {q.id: _above(graph, q.id) for q in graph.questions}
    parties = set(graph.tradition_ids())
    by_id = graph.by_id()
    on_unread = graph.raised_on_unread()
    defining: Dict[str, List[dict]] = {}
    # the projects that read each party: those of the questions citing it,
    # over the party's own lineage, with a borrowed sense counted as a citation
    cited_in = {q.id: {by_id[x].project for x in above[q.id]
                       if x in by_id and not by_id[x].tradition}
                for q in graph.questions if q.tradition}
    for q in graph.questions:
        if graph.partial and q.id in parties:
            continue  # a party reaches over what cites it, from anywhere
        seen = above[q.id]
        # the projects whose vocabulary this part is read in: its own, and for
        # a party's question, the projects of whatever cites the party
        scope = {by_id[x].project for x in seen if x in by_id and not by_id[x].tradition}
        # the unread tabs that raise a question of this lineage: its reach
        # was not read whole, and a word out of it may be in it after all
        gaps = sorted({u for x in seen for u in on_unread.get(x, [])})
        uses: List[Use] = []
        for what, prose, pending in _parts(q):
            for block in _blocks(prose):
                counted: Dict[Tuple[str, str], int] = {}
                for word, form in _words_used(vocabulary, block):
                    if senses[word] & seen:
                        continue
                    owners = [by_id[o] for o in senses[word] if o in by_id]
                    # a word is this part's to reach only in the projects that
                    # read it: an author's word in its own project, and a
                    # party's in the projects whose questions cite the party
                    if owners and not any((cited_in[o.id] if o.tradition else {o.project})
                                          & scope for o in owners):
                        continue  # another project's word, which this one does not read
                    if any(word in imports.get(other, set()) for other in seen):
                        continue
                    counted[(word, form)] = counted.get((word, form), 0) + 1
                for (word, form), times in counted.items():
                    uses.append(Use(what, block, pending, word, form, times))
        for use in _once(uses):
            fixed = sorted(senses[use.word])
            # a party's notebook never stands above a question here, so no
            # edge and no move of the definition can bring its word into
            # reach: an import that names the party is the one remedy, and
            # is named
            remedy = ("; a party's word is brought in by an import that names the party"
                      if all(owner in parties for owner in fixed) else "")
            said = ("%s uses %r%s, and its sense is fixed on %s, which %s cannot reach%s"
                    % (use.what, use.form, _times(use.times), " and ".join(fixed),
                       q.id, remedy))
            digest = block_hash(use.block)
            fixing = defining.setdefault(use.word, _defining(graph, use.word, fixed))
            detail = {"word": use.form, "part": use.what, "hash": digest,
                      "block": use.block, "senses": fixing,
                      "key": reading_key(q.id, use.form, use.what, digest, fixing)}
            if use.pending:
                found = _on_pending(q.id, said, "it is read when the note is applied")
                yield found[0], found[1], WAIT, dict(detail, waits_on=["pending note"])
            elif gaps:
                found = waiting(q.id, said, gaps)
                yield found[0], found[1], WAIT, dict(detail, **found[3])
            else:
                yield q.id, said, None, detail


@dataclass
class Use:
    """One use of a word out of reach: the part it is in, the block of that
    part, whether the part is a pending note, the word, the form it stands
    in, and how often it stands in the block."""
    what: str
    block: str
    pending: bool
    word: str
    form: str
    times: int


#: the parts a reader names when a part is reached by more than one name:
#: these are the general ones, and the named part is reported in their place
_GENERAL = ("a note", "an answer", "a headline")


def _once(uses: List[Use]) -> List[Use]:
    """One use, one finding: a use reached by two names, a headline and the
    answer under it, a note and the note on a citation, is one, reported
    under the most specific part. Two uses of a form are one where the block
    of either holds the other's whole."""
    def rank(u: Use) -> Tuple[int, int]:
        return (1 if u.what in _GENERAL else 0, -len(u.block))
    kept: List[Use] = []
    for use in sorted(uses, key=rank):
        mine = _norm(text.plain(use.block))
        # the same use only where the dropped block holds no more uses of the
        # word than the kept one accounts for: one with more holds another
        if any(k.form == use.form and use.times <= k.times
               and (mine in _norm(text.plain(k.block)) or _norm(text.plain(k.block)) in mine)
               for k in kept):
            continue
        kept.append(use)
    order = {id(u): i for i, u in enumerate(uses)}
    return sorted(kept, key=lambda u: order[id(u)])


def _parts(q) -> Iterator[Tuple[str, str, bool]]:
    """``_prose``, with whether each part is a pending note."""
    notes = iter(q.notes)
    for what, prose in _prose(q):
        # ``_prose`` yields the notes in their order, each as "a note"
        yield what, prose, _pending(next(notes)) if what == "a note" else False


def _blocks(prose: str) -> List[str]:
    """The blocks of a part: its paragraphs, as the page parts them."""
    return [b.strip() for b in re.split(r"\n[ \t]*\n", prose or "") if b.strip()]


def block_hash(block: str) -> str:
    """What a reading of a use is bound to: the SHA-256 of the block's text,
    its first twelve hex digits. A changed block is read again."""
    return hashlib.sha256(block.strip().encode("utf-8")).hexdigest()[:12]


def _defining(graph: Graph, word: str, owners: Iterable[str]) -> List[dict]:
    """The defining side of a word, as a reading of a use is bound to it:
    each tab that fixes its sense, with the text of the entries there that
    define it and the hash of that text. A second definition, or one
    rewritten, changes it, and the use is read again."""
    by_id = graph.by_id()
    out = []
    for owner in sorted(owners):
        q = by_id.get(owner)
        texts = [d.body for d in (q.definitions if q is not None else [])
                 if text.fold(d.word) == word and not d.imported]
        joined = "\n\n".join(texts)
        out.append({"tab": owner, "text": joined, "hash": block_hash(joined)})
    return out


def reading_key(question: str, word: str, part: str, digest: str,
                fixing: Sequence[dict] = ()) -> str:
    """The key a reading of one ``reach`` use is recorded under: the using
    question, the word as matched, the part it stands in, the block's hash,
    and each tab fixing the word's sense with the hash of its definition,
    as one short digest."""
    made = json.dumps([question, word, part, digest,
                       [[f["tab"], f["hash"]] for f in fixing]], ensure_ascii=False)
    return hashlib.sha256(made.encode("utf-8")).hexdigest()[:16]


def _times(n: int) -> str:
    if n < 2:
        return ""
    return " (%s)" % ("twice" if n == 2 else "%d times" % n)


@check("shadow-declared",
       "a definition whose word is another question's id points at that question",
       WARN)
def shadow_declared(graph: Graph) -> Yield:
    """A word that has earned a question of its own has its sense fixed by
    that question's thesis, so a definition of it standing on any other
    question is a shadow: the sense in a sentence, for the users of the word
    that cannot reach the question over their ancestors, and a pointer to
    where the argument is. Whether reach needs the shadow is judged by
    reading. That the entry says what it is can be decided in the one case
    where the word is a question's own id, and is decided here; a word that
    earned a question under another name — `backlog` shadowing `priority` —
    is still the reader's to see.

    An entry on the question's own tab is that question's own definition and
    not a shadow, and `term-target` keeps it from pointing at itself. An
    import is a party's word in the party's sense, and shadows nothing.
    """
    ids = {(q.project, text.fold(q.id)): q.id for q in graph.questions}
    for q in graph.questions:
        for definition in q.definitions:
            if definition.imported or definition.question:
                continue
            target = ids.get((q.project, text.fold(definition.word.strip())))
            if target is None or target == q.id:
                continue
            yield q.id, ("definition %r is the word of the question %s and does "
                         "not point at it; a definition standing for a "
                         "question's word is a shadow, and says so"
                         % (definition.word, target))


@check("standing-honest",
       "an application is derived only from an answer that has landed")
def standing_honest(graph: Graph) -> Yield:
    """An artifact built ahead of the answer that would justify it is the
    ordinary way work gets done and the ordinary way a graph rots. Calling it
    a postulate is what keeps the debt visible.

    A postulate is anything the notebook supports and canon does not, whether
    it is an answer or an artifact built from one, and the two are graded in
    two steps. An answer is canon once it has itself landed, which is read off
    its state and so cannot be wrong. An artifact is derived only from an
    answer that is canon, which is necessary and not sufficient: a canon
    answer may have an artifact nobody has diffed against it. That judgement
    is the writer's and is named in the attenuation list; what is checked here
    is the part that is not a judgement at all.
    """
    for q in graph.questions:
        for thesis, app in q.applications():
            if app.standing == "derived" and thesis.state != STATES[-1]:
                yield q.id, ("application %r stands as derived, but the answer it "
                             "comes from is %r and not landed"
                             % (app.name, thesis.state))


@check("state-order", "no answer has got further than its question")
def state_order(graph: Graph) -> Yield:
    """An answer is given to a question that has been put, and merged with it
    or after it. So an answer in thread stands under a question at least in
    thread, and a landed answer under a landed question. The question may be
    ahead — the root landed as a seed before it was answered — but never
    behind."""
    rank = {state: i for i, state in enumerate(STATES)}
    for q in graph.questions:
        if q.state not in rank:
            continue  # vocabulary's to report
        for thesis in q.theses:
            if rank.get(thesis.state, -1) > rank[q.state]:
                yield q.id, ("thesis %r is %r, further than its question, which "
                             "is %r" % (_clip(thesis.title, 30), thesis.state, q.state))


@check("deadlock-complete",
       "a deadlock carries a counter-clause, and once its answer has landed the "
       "attenuation it earns")
def deadlock_complete(graph: Graph) -> Yield:
    """Dissent without a grading is half a record. The counter-clause says what
    the principal holds instead; the attenuation says what the clause may still
    license, which is the whole use of recording the dissent rather than simply
    withholding the merge.

    The grading is owed at the merge and not before. On an open thread the
    clause licenses nothing yet, and a dissent is worth recording while the
    thread runs, before what it will cost is settled.
    """
    for q in graph.questions:
        for thesis in q.theses:
            for term in thesis.terms:
                if term.deadlock is None:
                    continue
                if not term.deadlock.counter.strip():
                    yield q.id, "term %r: deadlock has no counter-clause" % term.title
                if (thesis.state == STATES[-1]
                        and not term.deadlock.attenuation.strip()):
                    yield q.id, ("term %r: deadlock has no attenuation, so what the "
                                 "landed clause may still license is unrecorded"
                                 % term.title)


@check("suspension-open",
       "a clause's acceptance is suspended only while its answer is in thread, "
       "and never beside a deadlock")
def suspension_open(graph: Graph) -> Yield:
    """A suspension is acceptance withheld while the thread runs. The merge
    that ends the thread settles every clause, assented or deadlocked, so a
    landed answer carries none; and an answer that was never put has no
    thread to suspend in. A clause cannot be both suspended and deadlocked:
    one withholds acceptance, the other has refused it."""
    for q in graph.questions:
        for thesis in q.theses:
            for term in thesis.terms:
                if not term.suspended.strip():
                    continue
                if thesis.state != STATES[1]:
                    yield q.id, ("term %r is suspended, but its answer is %r and "
                                 "not in thread" % (term.title, thesis.state))
                if term.deadlock is not None:
                    yield q.id, ("term %r is both suspended and deadlocked"
                                 % term.title)


@check("divergence-counter",
       "a divergence from a tradition says what is held instead")
def divergence_counter(graph: Graph) -> Yield:
    """A tradition edge is the canon between two parties: support is assent and
    divergence is deadlock. A deadlock carries a counter-clause, so a divergence
    does too — it carries no attenuation, because a tradition licenses no action
    here and there is no authority to grade.
    """
    for q in graph.questions:
        for thesis in q.theses:
            for trad in thesis.traditions:
                if trad.relation == "divergence" and not trad.counter.strip():
                    yield q.id, ("divergence from %r says nothing of what is held "
                                 "instead" % trad.to)
                if trad.relation == "support" and trad.counter.strip():
                    yield q.id, ("support for %r carries a counter-clause; a "
                                 "counter-clause is what makes it a divergence" % trad.to)


@check("answer-cardinality", "in canon mode a question has exactly one thesis")
def answer_cardinality(graph: Graph) -> Yield:
    """A notebook holds as many theses as the principal is entertaining, so the
    check does not run there; a canon answers each question once.

    There is no deadlocked twin. A deadlock falls on the clause it is dissent
    from, not on the answer that clause sits in, which is what lets the answer
    be merged whole while the dissent is still recorded.
    """
    if graph.mode != CANON:
        return
    for q in graph.questions:
        if len(q.theses) != 1:
            yield q.id, "%d theses, expected exactly one" % len(q.theses)


@check("answerer-set",
       "an author question names who answers it; a tradition names no one")
def answerer_set(graph: Graph) -> Yield:
    """Who answers a question is stored and not read off what it waits on: a
    question with nothing left to wait on is not thereby the principal's, and
    one he means to put later changes its answerer and nothing else. A
    tradition is answered by its own party, through a reconstruction, so it
    names none."""
    for q in graph.questions:
        if q.tradition:
            if q.answerer:
                yield q.id, ("a tradition is answered by its own party and names "
                             "no answerer, but this one names %r" % q.answerer)
        elif not q.answerer:
            yield q.id, ("names no answerer; say whether the AI or the principal "
                         "answers it")
        elif q.answerer not in ANSWERERS:
            yield q.id, "answerer %r is not one of %s" % (
                q.answerer, ", ".join(ANSWERERS))


@check("only-ai-put",
       "a question the AI does not answer is never put, so it and its answers stay held")
def only_ai_put(graph: Graph) -> Yield:
    """Only a question the AI answers is ever put, and only the merge of what
    it said lands. A question the principal answers is his own and never goes
    to a turn; another party's is read, not asked. Neither goes into a thread
    or lands, and an answer to either that said it had would read as canon —
    which is what its standing, read off its state, would then claim. So the
    fact the discharge clause and the frontier rest on is held here rather
    than assumed."""
    for q in graph.questions:
        if q.answerer == ANSWERERS[0]:
            continue
        who = "the principal" if q.answerer == ANSWERERS[1] else "another party"
        if q.state != STATES[0]:
            yield q.id, ("the question is %r, but a question %s answers is never "
                         "put" % (q.state, who))
        for thesis in q.theses:
            if thesis.state != STATES[0]:
                yield q.id, ("answer %r is %r, but nothing %s answers lands"
                             % (_clip(thesis.title), thesis.state, who))


@check("put-in-order", "nothing is put below a question that has not been")
def put_in_order(graph: Graph) -> Yield:
    """A turn carries canon above its question, so a question cannot be put
    while one the AI answers above it is still held: that answer is neither
    on main nor on the branch, and the turn would go without it.

    What this cannot see is which thread a question is on. An answer earlier
    in the same thread is in the turn's context without having landed — which
    is how a thread runs on past one question — so what is held here is the
    half that stands either way: the question above has at least been put.
    """
    held = [other for other in graph.questions if not project.put(other)]
    behind = {other.id: project.blocked_behind(graph, other.id) for other in held}
    for q in graph.questions:
        if not project.put(q):
            continue
        for other in held:
            if q.id in behind[other.id]:
                yield q.id, ("is put, but %s, which the AI answers above it, is "
                             "still held" % other.id)


@check("mention-justified",
       "a mention stands where a term in its place would close a cycle", WARN)
def mention_justified(graph: Graph) -> Yield:
    """A mention is an edge the graph has not justified: it points without
    raising, so nothing descends from it. Where the question it points at
    already stands above the clause, a term would close a cycle and the mention
    is the only honest encoding; the renderer says so under it. Anywhere else a
    term would do, and a better line is probably available."""
    known = {x.id for x in graph.questions}
    for q in graph.questions:
        for mention in q.mentions():
            if mention.to not in known:
                continue  # term-target reports it
            if graph.get(mention.to).project != q.project:
                continue  # across projects a term is forbidden, so a mention is the encoding
            if q.id not in project.reachable_from(graph, mention.to):
                yield q.id, ("mention %r points at %s, which does not stand above "
                             "this question, so a term would close no cycle"
                             % (mention.title, mention.to))


@check("anchor-grain",
       "no term's anchor contains or overlaps the anchor of another on the same thesis")
def anchor_grain(graph: Graph) -> Yield:
    """One follow-up is one term. A clause that contains another clause's
    anchor raises the synthesis rather than the parts, and the two links over
    one another are the ones the document skips in silence.

    Two anchors that overlap without one containing the other are as bad on
    the way back: the page spells a chip as its bare label where the anchor
    ends, so the label of one stands inside the other, and the reader can
    take neither off the words."""
    for q in graph.questions:
        for thesis in q.theses:
            anchors = [(term.title, text.plain(a)) for term in thesis.terms
                       for a in term.anchors if a.strip()]
            for outer, big in anchors:
                for inner, small in anchors:
                    if outer != inner and small != big and small in big:
                        yield q.id, ("term %r has an anchor containing the anchor "
                                     "of term %r" % (outer, inner))
            plain_text = text.plain(thesis.text)
            placed = [(title, a, plain_text.find(a))
                      for title, a in anchors + [(m.title, text.plain(a)) for m in thesis.mentions
                                                 for a in m.anchors if a.strip()]]
            spans = [(title, a, at, at + len(a)) for title, a, at in placed if at >= 0]
            for i, (one, a, s1, e1) in enumerate(spans):
                for other, b, s2, e2 in spans[i + 1:]:
                    if s1 < e2 and s2 < e1 and a not in b and b not in a:
                        yield q.id, ("%r has an anchor overlapping the anchor of %r, "
                                     "and the page could take neither chip off the words"
                                     % (one, other))


#: a line break inside a paragraph. A single newline is the markdown's own only
#: where the block is built out of lines — a list, a table, a quotation — so
#: what opens the next line is what decides which it is.
_WRAPPED = re.compile(r"(?<!\n)\n(?!\n)(?! *(?:[>|#]|%s[ \t]))" % text.LIST_MARKER)


@check("text-unwrapped",
       "an answer's text has no line break inside a paragraph, and a citation's note none")
def text_unwrapped(graph: Graph) -> Yield:
    """The document joins a wrapped line back into its paragraph, so a text
    written with hard breaks can never be read back as it was stored: the page
    and the renderer disagree for as long as it stands.

    It arrives from outside — a draft wrapped at whatever column the tool that
    wrote it used — and nothing downstream could see it, because the local
    round trip renders and reads the same breaks straight back.

    A tab held word for word (``Question.fenced``) keeps its answers in code
    blocks, which the document gives back line for line, so its answers are
    not read here.
    """
    for q in graph.questions:
        for thesis in ([] if q.fenced else q.theses):
            broken = _WRAPPED.search(thesis.text)
            if broken and broken.end() == len(thesis.text):
                yield q.id, ("the answer's text ends in a line break, which the "
                             "page does not keep")
            elif broken:
                at = broken.start()
                yield q.id, ("the answer's text breaks a line inside a "
                             "paragraph, which the document will join: %r"
                             % thesis.text[max(0, at - 30):at + 30])
        # a citation's note and counter, and a borrowing's note, are each one
        # list item: a line break in one is read back as a second item, or as
        # the item's first words lost
        for what, held in _one_line(q):
            if "\n" in held:
                yield q.id, "%s breaks a line, and is written as one: %r" % (what, _clip(held))


def _one_line(q) -> Iterator[Tuple[str, str]]:
    """The parts the renderer writes as one line each."""
    for thesis in q.theses:
        for edge in thesis.traditions:
            yield "the note on %s" % edge.to, edge.note
            yield "the counter on %s" % edge.to, edge.counter
    for definition in q.definitions:
        if definition.tradition is not None:
            yield ("the note on %s %s" % (GLYPHS["glossary"], definition.word),
                   definition.tradition.note)


#: a block that opens with a quotation mark, at the start of the text or after
#: the blank line that ends the block before it. A ``>`` inside a paragraph is
#: a character; one opening a block is a blockquote.
_QUOTED = re.compile(r"(?:\A|\n[ \t]*\n)[ \t]*>")

#: a block that opens on a heading mark — the marks and a space, as the page
#: reads one, so ``#2 counts`` is a paragraph: the reader takes it for a
#: heading of the layout's, and what follows it as under that heading
_HEADED = re.compile(r"(?:\A|\n[ \t]*\n)[ \t]*#(?=#{0,5}(?:[ \t]|\n|\Z))")


def _parted(q) -> Iterator[Tuple[str, str]]:
    """The texts the reader parts into blocks, each with what it is."""
    for thesis in q.theses:
        yield "the answer's text", thesis.text
    for definition in q.definitions:
        yield "the body of %s %s" % (GLYPHS["glossary"], definition.word), definition.body
    if q.hinge is not None:
        for name, part in q.hinge.parts():
            yield "the hinge's %s" % name, part
    for work in q.works:
        yield "the note on %s %s" % (GLYPHS["work"], work.key), work.note


@check("text-unquoted",
       "no text opens a block the reader takes for the layout's own: a blockquote, "
       "a heading, a citation heading")
def text_unquoted(graph: Graph) -> Yield:
    """A blockquote on the page is a note: somebody's own words on a section,
    kept apart from the prose the renderer wrote so that a re-render carries
    them over instead of writing them back as content. The reader holds that
    everywhere, so a blockquote inside an answer's text is read back as a
    note on the Thesis section and the next render moves it out of the
    answer — the one edit to an answer's text that nothing else can see,
    since the local round trip agrees with itself.

    An answer landed in canon is verbatim, so one that quotes cannot be
    reworded to pass. Until the reader can tell a quotation in an answer from a note
    beside it, such an answer is refused here rather than altered in silence.

    The same holds of a block opening on ``#``, which the reader takes for a
    heading and ends the text at, and of a block that is one of the two
    citation headings, which opens the citations; and it holds of every text
    the reader parts into blocks — a definition's body, the hinge's four
    parts and a work's note as much as an answer's text. A tab held word for
    word (``Question.fenced``) keeps each of those texts in a code block,
    which the reader takes whole, so it is not read here.
    """
    for q in graph.questions:
        if q.fenced:
            continue  # each text in a code block, which the reader takes whole
        for what, held in _parted(q):
            quoted = _QUOTED.search(held)
            if quoted:
                at = quoted.end() - 1
                yield q.id, ("%s holds a blockquote, which the page reads back "
                             "as a note: %r" % (what, held[at:at + 60]))
            headed = _HEADED.search(held)
            if headed:
                at = headed.end() - 1
                yield q.id, ("%s opens a block on #, which the page reads back as "
                             "a heading and ends the text at: %r" % (what, held[at:at + 60]))
            for block in held.split("\n\n"):
                if block.strip() in CITATION_HEADINGS:
                    yield q.id, ("%s holds a block reading %s, which the page takes "
                                 "for the heading that opens the citations"
                                 % (what, block.strip()))


@check("note-unstopped",
       "no citation's note or counter, and no borrowing's note, ends in a stop: the "
       "renderer closes each with one, and the reader takes that one off")
def note_unstopped(graph: Graph) -> Yield:
    """A citation's note, a divergence's counter and a borrowing's note are
    each closed on the page with one stop, which parts the words from the
    crumb that follows them; the reader takes that one stop back off. A note
    stored with a stop of its own renders as one without and reads back
    without it, so ``etc.`` came back ``etc`` at every rebuild and ``...``
    came back as nothing. The stop is the page's, and the stored note ends
    before it.
    """
    for q in graph.questions:
        for thesis in q.theses:
            for trad in thesis.traditions:
                for field, value in (("note", trad.note), ("counter", trad.counter)):
                    if value.rstrip().endswith("."):
                        yield q.id, ("the %s on the citation of %s ends in a stop, which "
                                     "the renderer adds and the reader takes off: %r"
                                     % (field, trad.to, _clip(value)))
        for definition in q.definitions:
            if definition.tradition and definition.tradition.note.rstrip().endswith("."):
                yield q.id, ("the note on the borrowing of %s %s ends in a stop, which the "
                             "renderer adds and the reader takes off: %r"
                             % (GLYPHS["glossary"], definition.word,
                                _clip(definition.tradition.note)))


@check("fields-parted",
       "no headline, and no application's what or link, carries the · that parts "
       "an application line's fields")
def fields_parted(graph: Graph) -> Yield:
    """An application is written as one line, ``what · ◆ headline · link ·
    standing · note``, and read back by its separators; a field carrying one
    is read as two, and the application is filed under no answer and dropped
    at the next body write. The note is the last field and may say what it
    likes. A headline is judged whether or not an application says it yet, as
    the in-place writer judges it.
    """
    for q in graph.questions:
        for thesis in q.theses:
            if "·" in thesis.title:
                yield q.id, ("the headline %r carries ·, which parts the fields of "
                             "an application line" % _clip(thesis.title))
            for app in thesis.applications:
                for field, value in (("what", app.what), ("link", app.link)):
                    if "·" in value:
                        yield q.id, ("%s %s: its %s carries ·, which parts the fields "
                                     "of its line" % (GLYPHS["application"], app.name, field))


# -- a party's works ---------------------------------------------------------

#: what a work's key must be: capitals, digits, stops and hyphens, opening on a
#: capital and closing on a capital or a digit — the shape a citation is
#: found by, so a key of any other shape is one no citation can name
WORK_KEY = re.compile(r"^[A-Z][A-Z0-9.-]*[A-Z0-9]$")

#: a key cited in prose, in its brackets, read off the plain text: a key the
#: page spelled behind backslashes, ``\[RB-5\]``, is the same citation
CITED = re.compile(r"\[([A-Z][A-Z0-9.-]*[A-Z0-9])\]")

#: the status that sets a work aside
REJECTED = "rejected"


@check("cases-on-author", "only the author's tab carries cases")
def cases_on_author(graph: Graph) -> Yield:
    """A case is a situation the user decided, with the verdict and its
    reason: the user's, so it stands on a question of the user's. A party's
    tab is a reading of a work, and a work's examples are the work's, read
    off it as the party's answer and never decided here."""
    for q in graph.questions:
        if q.cases and q.tradition:
            yield q.id, ("carries %d case(s), and only the author's tab records a "
                         "verdict: %s" % (len(q.cases), ", ".join(c.name for c in q.cases)))


@check("case-complete",
       "a case has a situation, a verdict and a reason, and its clause is a term of its tab")
def case_complete(graph: Graph) -> Yield:
    """A case reproduces the user's answer to a like situation only whole:
    the situation is what is matched, the verdict is the answer, and the
    reason is what makes it the user's answer and not a ruling. The clause,
    where the case names one, is the term on the same tab whose rule the
    verdict applies, named by its title, so that a case is filed under what
    it is a case of and a term withdrawn leaves no case pointing at nothing."""
    for q in graph.questions:
        titles = {t.title for t in q.terms()}
        for case in q.cases:
            missing = [part for part, words in (("situation", case.situation),
                                                ("verdict", case.verdict),
                                                ("reason", case.reason))
                       if not words.strip()]
            if missing:
                yield q.id, "the case %r lacks its %s" % (case.name, " and ".join(missing))
            if case.clause and case.clause not in titles:
                yield q.id, ("the case %r applies the clause %r, which is no term of "
                             "this tab" % (case.name, _clip(case.clause)))


@check("works-on-party", "only a party's tab lists works")
def works_on_party(graph: Graph) -> Yield:
    """A work is what a party is read from. The author's own questions are
    answered here and read from nothing, and a key the author's prose cites
    is defined by the party whose reading it is, which is the one home the
    registry has."""
    for q in graph.questions:
        if q.works and not q.tradition:
            yield q.id, ("lists %d work(s), and only a party's tab is read from works: "
                         "%s" % (len(q.works), ", ".join(w.key for w in q.works)))


@check("work-key-shape",
       "every work's key is capitals, digits, stops and hyphens, as a citation names one")
def work_key_shape(graph: Graph) -> Yield:
    for q in graph.questions:
        for work in q.works:
            if not WORK_KEY.match(work.key):
                yield q.id, ("the work keyed %r: a key opens on a capital and holds "
                             "capitals, digits, stops and hyphens, closing on a capital "
                             "or a digit, or no citation can name it" % work.key)


@check("work-key-unique", "a work's key is defined once in the whole graph")
def work_key_unique(graph: Graph) -> Yield:
    """One key, one work: a citation names a key and nothing else, so a key
    two works carry cites whichever the reader meets first. Across parties as
    much as within one, since the export is one registry."""
    where: Dict[str, List[str]] = {}
    for q in graph.questions:
        for work in q.works:
            where.setdefault(work.key, []).append(q.id)
    for key, owners in where.items():
        if len(owners) > 1:
            yield owners[0], "the key %s is defined here and again on %s" % (
                key, ", ".join("this same tab" if o == owners[0] else o
                               for o in owners[1:]))


@check("work-fields",
       "no field of a work carries · or a line break, and its url is one word")
def work_fields(graph: Graph) -> Yield:
    """A work's fields are written as one line, each labelled, parted by
    ``·``, and read back by the separators; a field carrying one is read as
    two, and a line break ends the line. The note is a paragraph of its own
    and may carry the separator, but no line break, and where no field is
    filled it may not open with a label, or it is read back as the line. The
    url is a link's target, which holds no space and no parenthesis but in a
    pair."""
    labels = tuple("%s: " % name for name in Work.FIELDS)
    for q in graph.questions:
        for work in q.works:
            for name, value in work.fields():
                if "·" in value:
                    yield q.id, ("the work keyed %s: its %s carries ·, which parts the "
                                 "fields of its line" % (work.key, name))
                if "\n" in value:
                    yield q.id, ("the work keyed %s: its %s breaks a line, and is written "
                                 "on one" % (work.key, name))
            if work.url and not re.fullmatch(Work.URL, work.url):
                yield q.id, ("the work keyed %s: its url holds a space or an unpaired "
                             "parenthesis, and would not read back off its link: %r"
                             % (work.key, _clip(work.url)))
            if "\n" in work.note:
                yield q.id, ("the work keyed %s: its note breaks a line, and is written "
                             "as one paragraph" % work.key)
            elif (work.note.startswith(labels)
                  and not any(value for _, value in work.fields())):
                yield q.id, ("the work keyed %s: its note opens with a field's label and "
                             "no field is filled, so it would be read back as the line: %r"
                             % (work.key, _clip(work.note)))


def _cited_prose(q) -> Iterator[Tuple[str, str]]:
    """Every free text a question carries, each with what it is: whatever
    may cite a work. Canon's words among them, since a landed answer cites as
    surely as a held one, and the answer's hinge, which says what it was
    drawn from."""
    yield "the question", q.question
    if q.hinge is not None:
        for name, part in q.hinge.parts():
            yield "the hinge's %s" % name, part
        yield "the end's cue", q.hinge.cue
    for definition in q.definitions:
        yield "%s %s" % (GLYPHS["glossary"], definition.word), definition.body
        if definition.tradition is not None:
            yield ("the note on %s %s" % (GLYPHS["glossary"], definition.word),
                   definition.tradition.note)
    for note in q.notes:
        yield "a note on %s" % note.section, note.body
    for thesis in q.theses:
        yield "the answer %r" % _clip(thesis.title, 40), thesis.text
        for term in thesis.terms:
            if term.deadlock:
                yield ("the deadlock on %r" % _clip(term.title, 40),
                       "%s %s" % (term.deadlock.counter, term.deadlock.attenuation))
            yield "the suspension on %r" % _clip(term.title, 40), term.suspended
            yield "the cue on %r" % _clip(term.title, 40), term.cue
        for edge in thesis.traditions:
            yield "the citation of %s" % edge.to, "%s %s" % (edge.note, edge.counter)
        for app in thesis.applications:
            yield "%s %s" % (GLYPHS["application"], app.name), "%s %s" % (app.what, app.note)
    for work in q.works:
        yield "the note on %s %s" % (GLYPHS["work"], work.key), work.note


def _citations(graph: Graph) -> Iterator[Tuple[str, str, str]]:
    """(question, what, key) per key cited, in graph order, each once per
    part. Read off the plain text, so a key the page spelled behind
    backslashes is found as surely as one typed bare."""
    for q in graph.questions:
        for what, prose in _cited_prose(q):
            if not prose or "[" not in prose:
                continue
            seen: Set[str] = set()
            for key in CITED.findall(text.plain(prose)):
                if key not in seen:
                    seen.add(key)
                    yield q.id, what, key


def _registry(graph: Graph) -> Dict[str, Tuple[str, Work]]:
    """key -> (the party defining it, the work), the first where two do."""
    out: Dict[str, Tuple[str, Work]] = {}
    for q in graph.questions:
        for work in q.works:
            out.setdefault(work.key, (q.id, work))
    return out


@check("cite-registered",
       "every key cited in brackets is a work some party's tab lists; a warning over a "
       "partial graph", ERROR, WARN)
def cite_registered(graph: Graph) -> Yield:
    """A citation names a work by its key, and the key is defined on the tab
    of the party read from the work, which is where a reader following the
    citation goes. A key no party defines points at nothing.

    Over a partial graph it is a warning: the read takes the tabs a dictation
    touches and their ancestors, and the party defining a key is joined by a
    tradition edge and not a term, so it may stand outside the read."""
    known = _registry(graph)
    for qid, what, key in _citations(graph):
        if key not in known:
            yield qid, "%s cites [%s], which no party's tab lists among its works" % (
                what, key)


@check("cite-rejected", "no key cited in brackets names a work its party has rejected")
def cite_rejected(graph: Graph) -> Yield:
    """A work its party has rejected is one it is no longer read from, kept
    on the tab so the key is not taken again for something else. A citation
    of it rests on what was set aside."""
    known = _registry(graph)
    for qid, what, key in _citations(graph):
        found = known.get(key)
        if found and found[1].status.strip().lower() == REJECTED:
            yield qid, "%s cites [%s], a work %s has rejected" % (what, key, found[0])


@check("dictation-pending",
       "no note opens with pending: a clause of a dictation no run has applied stands on "
       "its tab as one until a run takes it in", WARN)
def dictation_pending(graph: Graph) -> Yield:
    """A dictation run that cannot apply a clause writes it as a note on the
    tab it bears on, opening with the word *pending*, so that what a run
    owes stands on the page and not in the session that owed it. The note is
    reported for as long as it stands: the next dictation or bootstrap round
    takes it in and takes it off. A warning and not an error, because the
    page is right to hold it; what is wrong is only that nothing has yet done
    what it says.
    """
    for q in graph.questions:
        for note in q.notes:
            words = note.body.strip()
            if _pending(note):
                yield q.id, ("a pending note on %s, a clause no run has yet applied: %s"
                             % (note.section, _clip(words)))


@check("divergence-complete",
       "a divergence note names its data, the action that would resolve it, whose the "
       "action is and its price")
def divergence_complete(graph: Graph) -> Yield:
    """Data that contradicts a principle is tracked on the principle's tab as
    a note opening with the word *divergence*. The principle stands; what
    the record owes is the action that would resolve the divergence, whose
    it is, the user's or the AI's, and its price, which is the action
    required. A note that names less has recorded a complaint and tracked
    nothing: no one can allocate budget to an action nobody named."""
    from . import divergence
    for q in graph.questions:
        for note in q.notes:
            parts = divergence.parse(note.body)
            if parts is None:
                continue
            gaps = divergence.missing(parts)
            if gaps:
                yield q.id, ("a divergence note on %s names no %s: %s"
                             % (note.section, ", ".join(gaps), _clip(note.body)))


@check("open-complete",
       "an open note names what is open, its kind, whose move it is, what raised it and "
       "what brings it back")
def open_complete(graph: Graph) -> Yield:
    """What a line leaves open is written on the tab it bears on as a note
    opening with the word *open*, and stands there until it is taken up.
    What the record owes is what is open, its kind, whose move it is, what
    raised it and what brings it back. A note that names less cannot be
    weighed or returned to: no one knows whose move it is or when it comes
    back. Open notes are listed and counted, never driven to none, so the
    check holds each note's parts and not their number. A part it does not
    know, or one given twice, is held as an error too: it would be dropped
    from the record in silence. Every tab is held, tradition tabs too, which
    the listing skips, as the divergence pair does."""
    from . import residue
    for q in graph.questions:
        for note in q.notes:
            parts = residue.parse(note.body)
            if parts is None:
                continue
            gaps = residue.missing(parts)
            if gaps:
                yield q.id, ("an open note on %s names no %s: %s"
                             % (note.section, ", ".join(gaps), _clip(note.body)))
            strays = residue.strays(parts)
            if strays:
                yield q.id, ("an open note on %s holds %s: %s"
                             % (note.section, "; ".join(strays), _clip(note.body)))


@check("claim-open",
       "no question stands claimed: a claim lasts from the put to the record", WARN)
def claim_open(graph: Graph) -> Yield:
    """A run that puts a question claims it first, with a note naming the
    session, so that no other run puts it while the canon turn is out; the
    run that records the answer takes the note off. A claim that stands is a
    turn still out or a run that died, and either is worth seeing: a dead
    one is released by reading it, and by nothing else."""
    for q in graph.questions:
        for note in q.notes:
            if note.body.strip().lower().startswith(CLAIM):
                yield q.id, "a claim stands on %s: %s" % (note.section, _clip(note.body))


# -- the runner -------------------------------------------------------------

def run(graph: Graph, only: Optional[Iterable[str]] = None,
        readings: Optional[Dict[str, dict]] = None) -> List[Finding]:
    """Every finding, in check order; ``only`` naming no check is refused,
    since running nothing and finding nothing would read as a pass."""
    wanted = set(only) if only else None
    if wanted:
        unknown = sorted(wanted - {spec.id for spec in CHECKS})
        if unknown:
            raise ValueError("no check is named %s" % ", ".join(unknown))
    findings: List[Finding] = []
    for spec in CHECKS:
        if wanted and spec.id not in wanted:
            continue
        severity = spec.severity_over(graph)
        for found in spec.fn(graph):
            qid, message = found[0], found[1]
            own = found[2] if len(found) > 2 and found[2] else severity
            detail = found[3] if len(found) > 3 else None
            findings.append(Finding(spec.id, own, qid, message, detail))
    return apply_readings(findings, readings)


def apply_readings(findings: List[Finding],
                   readings: Optional[Dict[str, dict]]) -> List[Finding]:
    """The ``reach`` findings with the readings recorded of their uses.

    A use read as ``ordinary`` is the plain word, and is no finding: it is
    kept as READ, which is counted and never printed. One read as ``term``
    is the defined sense, and stays an ERROR that says who read it, when and
    why, until it is mended. One with no reading stays as it was found, and
    an ERROR says it has not been read. A use that waits (a pending note, a
    tab not read) and is read as ordinary is READ like any other, since a
    plain word is plain in a pending note too; one read as the term still
    waits, and says it was read so and falls due when what it waits on is
    applied or read."""
    readings = readings or {}
    out: List[Finding] = []
    for f in findings:
        key = (f.detail or {}).get("key") if f.check == "reach" else None
        if key is None:
            out.append(f)
            continue
        got = readings.get(key)
        if got and got.get("verdict") == ORDINARY:
            f.severity = READ
            f.detail = dict(f.detail, reading=got)
        elif got and got.get("verdict") == TERM:
            f.detail = dict(f.detail, reading=got)
            said = ("read as the defined sense by %s at %s: %s"
                    % (got.get("by", "?"), got.get("at", "?"), got.get("reason", "")))
            if f.severity == ERROR:
                f.message += "; " + said
            elif f.severity == WAIT:
                due = ("when the note is applied" if f.detail.get("waits_on") == ["pending note"]
                       else "when what it waits on is read")
                f.message += "; %s; it falls due %s" % (said, due)
        elif f.severity == ERROR:
            f.message += "; this use has not been read"
        out.append(f)
    return out


def errors(findings: Iterable[Finding]) -> List[Finding]:
    return [f for f in findings if f.severity == ERROR]


def affecting(findings: Iterable[Finding], qid: str) -> List[Finding]:
    """The findings that bear on one question: its own, and the graph-wide ones."""
    return [f for f in findings if f.question in (qid, None)]


def catalogue() -> List[Tuple[str, str, str]]:
    return [(c.id, c.severity, c.description) for c in CHECKS]
