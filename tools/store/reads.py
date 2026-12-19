"""Reads of the store, each gated by the caller's kind (PRIMING §1; DESIGN §4 lines 119-121).

show, find, near, names, lines, owed. Every read takes an Actor from roles.resolve_actor; a kindless actor, or a kind
that may not read the side asked, is refused (roles.Refused, exit 4). A seal body is never printed (DESIGN §9).
Ledger "held" checks are B4's: `show` is always whole this wave."""
from __future__ import annotations

import sqlite3

from . import roles
from .roles import Refused

OWNER = "principal"


def _rows(conn, sql, args=()):
    cur = conn.execute(sql, args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def readable(actor) -> list:
    """The node sides the actor's kind reads; refused when none."""
    k = roles.KINDS.get(actor.kind) if actor and actor.kind else None
    sides = sorted(roles.SIDES & k["read"]) if k else []
    if not sides:
        roles.require_read(actor, "user")          # raises with the gate's own words
    return sides


def _node(conn, nid, owner=OWNER):
    r = _rows(conn, "SELECT * FROM node WHERE owner=? AND id=?", (owner, nid))
    if not r:                                      # an alias is followed (DESIGN §3 Structure)
        a = conn.execute("SELECT new FROM alias WHERE owner=? AND old=?", (owner, nid)).fetchone()
        if a:
            r = _rows(conn, "SELECT * FROM node WHERE owner=? AND id=?", (owner, a[0]))
    if not r:
        raise Refused(f"no node {nid}")
    return r[0]


def show(conn, actor, nid) -> dict:
    """The node whole: fields, theses with voice, edges out, applications, items."""
    sides = readable(actor)
    n = _node(conn, nid)
    roles.require_read(actor, n["side"])
    rid = n["rid"]
    theses = _rows(conn, "SELECT ord, title, text, state, assent, side, voice FROM thesis WHERE node=? ORDER BY ord",
                   (rid,))
    edges = _rows(conn, "SELECT e.thesis, e.kind, d.id AS dst, d.side AS dst_side, e.relation, e.anchor, e.cue,"
                        " e.counter, e.note, e.title, e.suspended, e.ord FROM edge e JOIN node d ON d.rid=e.dst"
                        " WHERE e.src=? ORDER BY e.thesis, e.ord", (rid,))
    shown = [e for e in edges if e["dst_side"] in sides]
    apps = _rows(conn, "SELECT a.thesis, a.ord, a.name, a.what, a.link, a.standing, a.note, t.id AS target"
                       " FROM application a LEFT JOIN node t ON t.rid=a.target WHERE a.node=?"
                       " ORDER BY a.thesis, a.ord", (rid,))
    items = _rows(conn, "SELECT kind, ord, lead, body FROM item WHERE node=? ORDER BY kind, ord", (rid,))
    out = {"ok": True, "node": n, "theses": theses, "edges": shown, "applications": apps, "items": items}
    if len(shown) != len(edges):
        out["edges_hidden"] = len(edges) - len(shown)
    return out


def find(conn, actor, words) -> dict:
    """LIKE over question and thesis text, within the sides the kind reads; every word must match."""
    sides = readable(actor)
    if isinstance(words, str):
        words = words.split()
    words = [w for w in words if w]
    if not words:
        raise Refused("find names no words")
    q = ("SELECT n.id, n.side, n.project, n.question, n.seq FROM node n WHERE n.side IN (%s)"
         % ",".join("?" * len(sides)))
    args = list(sides)
    for w in words:
        pat = "%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q += (" AND (n.question LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM thesis t WHERE t.node=n.rid AND"
              " (t.title LIKE ? ESCAPE '\\' OR t.text LIKE ? ESCAPE '\\')))")
        args += [pat, pat, pat]
    q += " ORDER BY n.id"
    return {"ok": True, "nodes": _rows(conn, q, args)}


def near(conn, actor, nid) -> dict:
    """Neighbours both ways; edges in by scan (DESIGN §6 dropped the (dst,kind) index)."""
    sides = readable(actor)
    n = _node(conn, nid)
    roles.require_read(actor, n["side"])
    out_ = _rows(conn, "SELECT e.kind, e.relation, e.thesis, d.id, d.side, d.question FROM edge e"
                       " JOIN node d ON d.rid=e.dst WHERE e.src=? ORDER BY e.thesis, e.ord", (n["rid"],))
    in_ = _rows(conn, "SELECT e.kind, e.relation, e.thesis, s.id, s.side, s.question FROM edge e"
                      " JOIN node s ON s.rid=e.src WHERE e.dst=? ORDER BY s.id, e.thesis", (n["rid"],))
    res = {"ok": True, "id": n["id"], "out": [e for e in out_ if e["side"] in sides],
           "in": [e for e in in_ if e["side"] in sides]}
    hidden = len(out_) + len(in_) - len(res["out"]) - len(res["in"])
    if hidden:
        res["hidden"] = hidden
    return res


def names(conn, actor, project) -> dict:
    sides = readable(actor)
    q = ("SELECT id, question FROM node WHERE project IS ? AND side IN (%s) ORDER BY ord, id"
         % ",".join("?" * len(sides)))
    return {"ok": True, "project": project, "nodes": _rows(conn, q, [project, *sides])}


def lines(conn, actor) -> dict:
    """Open dictation lines (state not closed) and their open rounds: the user's side (PRIMING §3 Reading)."""
    roles.require_read(actor, "user")
    ls = _rows(conn, "SELECT owner, id, state, body, seq FROM line WHERE state IS NULL OR state <> 'closed'"
                     " ORDER BY owner, id")
    for l in ls:
        l["rounds"] = _rows(conn, "SELECT id, state, turn, seq FROM line_round WHERE owner=? AND line=?"
                                  " AND (state IS NULL OR state <> 'closed') ORDER BY id", (l["owner"], l["id"]))
    return {"ok": True, "lines": ls}


def owed(conn, actor) -> dict:
    """Open owed rows, whose text is the user's side (PRIMING §3 Reading)."""
    roles.require_read(actor, "user")
    return {"ok": True, "owed": _rows(conn, "SELECT id, kind, text, opened FROM owed WHERE closed IS NULL"
                                            " ORDER BY opened, id")}
