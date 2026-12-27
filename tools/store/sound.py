"""What `principal check` would call a structural ERROR of the graph the tables hold, told inside a write (core.py
`_left_sound`): the state before the ops and the state after them, so that a write or an undo that adds a fault is refused
whole, and one that stood before bars nothing.

The rules are hypo's own (`RULES`), run over a bare graph: the live nodes, which thesis of which node leads to which node,
and no words. A fault is named here by the smallest thing that is wrong, not by the finding's text, so that a mend which
leaves a part of an old fault standing adds none. What is not judged: whatever rests on words (an anchor, a headline)."""
from __future__ import annotations

import json
import re

RULES = ("one-root", "acyclic", "term-target", "tradition-target", "tradition-isolated", "project-order", "unique-ids")
USED_BY = re.compile(r"(.*) is used by \d+ questions: (.*)", re.S)
SAID = {
    "one-root": "a node would stand with nothing that raises it, or beside its project's root, or a root would be raised "
                "(a new node is of its raiser's project and party only where its fields name them)",
    "acyclic": "the terms would lead round in a circle",
    "term-target": "a definition would point at no node, or at its own",
    "tradition-target": "a tradition edge, or a definition's tradition, would lead to no node of a tradition",
    "tradition-isolated": "a term would cross into or out of a party's own nodes",
    "project-order": "a term or a mention would cross the projects against their order",
    "unique-ids": "two nodes would have one id, tab or body",
    "no-thesis": "an edge or an application would stand at a number at which its node has no thesis, and be in no view",
}


def _obj(text) -> dict:
    try:
        got = json.loads(text or "{}")
    except (TypeError, ValueError, RecursionError):
        return {}
    return got if isinstance(got, dict) else {}


def _bare(conn):
    """(the graph, {id: side}, the rows that stand at a thesis their node lacks)."""
    from hypo import model
    from . import transfer
    where, side, theses, loose = {}, {}, {}, {}
    graph, stay, left = model.Graph(artifact=""), set(), set()
    for rid, nid, s, kind, state, project, party, body, tab in conn.execute(
            "SELECT rid, id, side, kind, state, project, party, body, json_extract(extra, '$.tab') FROM node"
            " WHERE owner=? ORDER BY ord, rid", (transfer.OWNER,)):
        side[nid] = s
        (left if state == "withdrawn" else stay).add(project)
        if state == "withdrawn":
            continue
        # a node that lacks a tab or a body is no other's double; the check says of it that it cannot be read
        q = model.Question(id=nid, tab=str(tab or f"\0{rid}"), body=str(transfer.dec(body) or f"\0{rid}"), question="",
                           state=state or "", kind=kind or "", pressure=0, party=party or model.AUTHOR,
                           project=project or "")
        where[rid] = q
        graph.questions.append(q)
    for rid, n in conn.execute("SELECT node, ord FROM thesis ORDER BY node, ord"):
        if rid in where:
            theses[rid, n] = model.Thesis(title=str(n), text="")
            where[rid].theses.append(theses[rid, n])
    ids = dict(conn.execute("SELECT rid, id FROM node").fetchall())

    def at(rid, n, *what):
        """The thesis a row stands at. At 0 of a node with no answer yet it waits for one: a root's child so is owed."""
        if (rid, n) not in theses and (where[rid].theses or n != 0):
            loose["no-thesis", rid, n, *what] = {where[rid].id}
        return theses.get((rid, n))
    for src, n, kind, dst, relation in conn.execute(
            "SELECT src, thesis, kind, dst, relation FROM edge ORDER BY src, thesis, ord, rowid"):
        t = at(src, n, kind, dst, relation) if src in where else None
        if t is None or dst not in where:                # one that leads to a withdrawn node is `withdrawn-raised`
            continue
        to = ids[dst]
        if kind == "term":
            t.terms.append(model.Term(title=to, to=to))
        elif kind == "mention":
            t.mentions.append(model.Mention(title=to, to=to))
        else:
            t.traditions.append(model.TraditionEdge(to=to, relation=relation))
    for rid, n, o in conn.execute("SELECT node, thesis, ord FROM application"):
        if rid in where:
            at(rid, n, "application", o)
    gone = {i for i in side if i not in graph.by_id()}
    for rid, body in conn.execute("SELECT node, body FROM item WHERE kind='definition' ORDER BY node, ord"):
        if rid not in where:
            continue
        d, lent = _obj(body), _obj(body).get("tradition")
        to, lent = d.get("question"), lent.get("to") if isinstance(lent, dict) else None
        to = to if isinstance(to, str) and to not in gone else ""
        lent = lent if isinstance(lent, str) and lent and lent not in gone else None
        where[rid].definitions.append(model.Definition(
            word="", body="", question=to, tradition=None if lent is None else model.Borrowing(to=lent)))
    graph.projects = [p for p, in conn.execute("SELECT id FROM project WHERE owner=? ORDER BY ord, id", (transfer.OWNER,))
                      if p in stay or p not in left]
    top = conn.execute("SELECT body FROM doc WHERE owner=? AND kind=? AND id=?", (transfer.OWNER, *transfer.TOP_DOC)).fetchone()
    unread = _obj(top and top[0]).get("unread")          # the tabs an import did not read: a rule waits on one
    for u in unread if isinstance(unread, list) else ():
        r = model._Reader()
        got = model.Unread.read(r, u, "unread")
        if not r.problems:
            graph.unread.append(got)
    return graph, side, loose


def _named(rule, f, graph) -> dict:
    """{a fault: the ids it is of} of one finding."""
    from hypo import project
    q, said = f[0], f[1]
    if rule == "one-root" and q is None:                 # so many roots where one is expected, or none
        found = project.candidates(graph)
        if said.startswith("no question"):
            return {(rule, "none", p): set() for p, roots in found.items() if not roots}
        named = said.rsplit("expected one: ", 1)[1]
        out = {(rule, "entry", r): {r} for rs in found.values() if ", ".join(rs) == named for r in rs}
        # the root beside which another stands is not the one to be named, but where that one is of kind root too
        stray = {r for _, _, r in out if graph.get(r).kind != "root"}
        return {k: ids & stray if stray else ids for k, ids in out.items()}
    if rule == "one-root":
        return {(rule, q, graph.get(q).kind == "root"): {q}}
    if rule == "unique-ids":
        m = USED_BY.fullmatch(said)
        if m:
            return {(rule, m[1], i): {i} for i in m[2].split(", ")}
    return {(rule, q, said): {q}}


def _circles(graph) -> dict:
    """{each term that stands on a circle: its two ends}."""
    from hypo import project
    out, reach = {}, {}
    for src, term in graph.term_edges():
        if term.to not in reach:
            reach[term.to] = project.reachable_from(graph, term.to)
        if src.id in reach[term.to]:
            out["acyclic", src.id, term.to] = {src.id, term.to}
    return out


def faults(conn) -> tuple[dict, dict]:
    """({a fault, its first word the rule's: the ids of its nodes}, {id: side}) of the store as this connection sees it."""
    from hypo import spec
    graph, side, out = _bare(conn)
    for check in spec.CHECKS:
        if check.id not in RULES:
            continue
        for f in check.fn(graph):
            if ((f[2] if len(f) > 2 else None) or check.severity) != spec.ERROR:
                continue                                 # work owed, or a rule that waits, is no fault
            if check.id == "acyclic":
                out.update(_circles(graph))
                break
            out.update(_named(check.id, f, graph))
    return out, side
