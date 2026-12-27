"""Reads of the store, each gated by the caller's kind (PRIMING §1; DESIGN §4 lines 119-121).

show, find, near, names, lines, owed. Every read takes an Actor from roles.resolve_actor; a kindless actor, or a kind
that may not read the side asked, is refused (roles.Refused, exit 4). A seal body is never printed (DESIGN §9).
`show` (B4): whole unless the ledger shows the main conversation holds the node's name or lead at its current seq
and the caller is that main session; then `held`. Each show is one store write (`opened`)."""
from __future__ import annotations

import json
import sqlite3

from . import core, ledger, roles, transfer
from .roles import Refused

OWNER = "principal"
#: R9 (build8 S1REST §4): the kinds that read a line's body
BODY_KINDS = ("sitting", "principal")
#: a longer number is no `rid` (SQLite's integers end at 19 digits)
RID_DIGITS = 18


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


def _of(sides, name="t") -> str:
    """The SQL that holds of a thesis `name` of a side in `sides` or of none of its own; it takes `sides` as arguments."""
    return "(%s.side IS NULL OR %s.side IN (%s))" % (name, name, ",".join("?" * len(sides)))


def _told(rows, sides) -> list:
    """The rows but those that stand on a thesis of a side not in `sides`; `whose`, that thesis's side, is taken out."""
    return [r for r in rows if r.pop("whose") in (None, *sides)]


def _node(conn, nid, sides, owner=OWNER):
    """The node a word names: an id, then an alias, then, where the word is digits alone, a `rid`. A node of the AI's
    side is refused to a kind that does not read it in the words of a node that is not there, with the word as given."""
    try:
        nid.encode("utf-8")
    except UnicodeEncodeError:                     # half a surrogate pair: no id, and SQLite takes no such word
        raise Refused(f"no node {nid!r}") from None
    r = _rows(conn, "SELECT * FROM node WHERE owner=? AND id=?", (owner, nid))
    if not r:                                      # an alias is followed (DESIGN §3 Structure)
        a = conn.execute("SELECT new FROM alias WHERE owner=? AND old=?", (owner, nid)).fetchone()
        if a:
            r = _rows(conn, "SELECT * FROM node WHERE owner=? AND id=?", (owner, a[0]))
        elif nid.isascii() and nid.isdigit() and len(nid) <= RID_DIGITS:
            r = _rows(conn, "SELECT * FROM node WHERE owner=? AND rid=?", (owner, int(nid)))
    if not r or (r[0]["side"] == "ai" and "ai" not in sides):
        raise Refused(f"no node {nid}")
    return r[0]


def _held(conn, actor, n) -> bool:
    """The main session (no agent_id) holds the node whole at its current seq in its current epoch: a key
    `w:<rid>`, written when a hook has confirmed a show's output (JUDGE S0-3 R4: a name or a lead held is not the
    node whole; none is written before the switch, so `show` answers whole until then)."""
    if actor.agent_id or not actor.session or actor.session in ("unknown", "terminal"):
        return False
    epoch = core.current_epoch(conn, actor.session)
    if not epoch:
        return False
    keys = [f"w:{n['rid']}"]
    return any((ledger.held_seq(conn, actor.session, epoch, k) or -1) >= (n["seq"] or 0) for k in keys)


def _log_opened(actor, rid, side, home) -> str | None:
    """One write of kind `opened`: log act `opened` under the session's subject (a helper's, or no open subject:
    the session's `unknown` subject, which moves no count). None, or why it failed."""
    if not actor.session or actor.session == "unknown":
        return "no session to log under"

    def apply(t):
        subj = core._log_subject(t, actor.session) if not actor.agent_id else _unknown_subject(t, actor.session)
        t.put("log", {"subject": subj, "node": rid, "act": "opened", "actor": actor.kind or "unknown", "seal": ""},
              {"side": side, "seq": t.seq})
    try:
        core.attempt("opened", actor, json.dumps({"opened": rid, "session": actor.session}).encode(), apply,
                     home=home)
        return None
    except (roles.StoreFail, sqlite3.Error, OSError) as e:
        return str(e)


def _unknown_subject(t, session) -> int:
    r = t.c.execute("SELECT rid FROM subject WHERE session=? AND text='unknown' ORDER BY rid LIMIT 1",
                    (session,)).fetchone()
    if r:
        return r[0]
    return t.c.execute("INSERT INTO subject(session, text, opened) VALUES(?, 'unknown', ?)",
                       (session, core.now())).lastrowid


def show(conn, actor, nid, whole=False, home=None) -> dict:
    """The node whole: fields, theses with voice, edges out, applications, items; or `held` (see the module). A thesis of
    a side the kind does not read, and what stands on it, is counted (`theses_hidden`) and not shown; an application whose
    target is a node of such a side says `target_hidden` and no id."""
    out = _show(conn, actor, nid, whole)
    why = _log_opened(actor, out.pop("_rid"), out.pop("_side"), home)
    if why is not None:
        out["log_failed"] = why
    return out


def _show(conn, actor, nid, whole) -> dict:
    sides = readable(actor)
    n = _node(conn, nid, sides)
    roles.require_read(actor, n["side"])
    rid = n["rid"]
    if not whole and _held(conn, actor, n):
        th = conn.execute("SELECT t.title FROM thesis t WHERE t.node=? AND " + _of(sides) + " ORDER BY t.ord LIMIT 1",
                          (rid, *sides)).fetchone()
        headline = " ".join(str((th[0] if th and th[0] else None) or n["question"] or "").split())
        return {"ok": True, "held": True, "id": n["id"], "seq": n["seq"], "headline": headline,
                "ask": f"principal show --whole {n['id']}", "_rid": rid, "_side": n["side"]}
    every = _rows(conn, "SELECT ord, title, text, state, assent, side, voice FROM thesis WHERE node=? ORDER BY ord",
                  (rid,))
    theses = [t for t in every if t["side"] in (None, *sides)]
    if len(theses) != len(every):                  # what a hidden one has beside its columns goes with it
        extra = json.loads(n["extra"] or "{}")
        for t in every:
            if t not in theses:
                (extra.get(transfer.THESES_KEY) or {}).pop(str(t["ord"]), None)
        n["extra"] = core._jdump(extra)
    edges = _rows(conn, "SELECT e.thesis, e.kind, d.id AS dst, d.side AS dst_side, e.relation, e.anchor, e.cue,"
                        " e.counter, e.note, e.title, e.suspended, e.ord, t.side AS whose FROM edge e"
                        " JOIN node d ON d.rid=e.dst LEFT JOIN thesis t ON t.node=e.src AND t.ord=e.thesis"
                        " WHERE e.src=? ORDER BY e.thesis, e.ord", (rid,))
    shown = [e for e in _told(edges, sides) if e["dst_side"] in sides]
    placed = _rows(conn, "SELECT a.thesis, a.ord, a.name, a.what, a.link, a.standing, a.note, d.id AS target,"
                         " d.side AS target_side, t.side AS whose FROM application a LEFT JOIN node d ON d.rid=a.target"
                         " LEFT JOIN thesis t ON t.node=a.node AND t.ord=a.thesis WHERE a.node=?"
                         " ORDER BY a.thesis, a.ord", (rid,))
    apps = _told(placed, sides)
    for a in apps:
        if a.pop("target_side") not in (None, *sides):
            a.update(target=None, target_hidden=True)
    items = _rows(conn, "SELECT kind, ord, lead, body FROM item WHERE node=? ORDER BY kind, ord", (rid,))
    out = {"ok": True, "node": n, "theses": theses, "edges": shown, "applications": apps, "items": items,
           "_rid": rid, "_side": n["side"]}
    for name, was, now in (("theses", every, theses), ("edges", edges, shown), ("applications", placed, apps)):
        if len(now) != len(was):
            out[name + "_hidden"] = len(was) - len(now)
    return out


def _strings(v):
    """Every string of a decoded value but its keys and a note's `section`, which names a place and says nothing."""
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for k, x in v.items():
            if k != "section":
                yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


def _item_words(kind, lead, body) -> str:
    """The words of an item, decoded. Of a definition its word, its body and its borrowing's note alone: what it points
    to can be an id of the AI's side, and no asker may learn one by trying."""
    v = json.loads(body) if body is not None else None
    if kind == "definition" and isinstance(v, dict):
        lent = v.get("tradition")
        v = [v.get("word"), v.get("body"), lent.get("note") if isinstance(lent, dict) else None]
    said = "\n".join([*_strings(lead), *_strings(v)])
    return said.encode("utf-8", "replace").decode("utf-8")      # half a surrogate pair would stop the whole search


def find(conn, actor, words) -> dict:
    """LIKE over question, thesis text and the decoded words of the items, within the sides the kind reads, a thesis's own
    side too; every word must match, each where it will. No word of an item is in the answer."""
    sides = readable(actor)
    conn.create_function("item_words", 3, _item_words, deterministic=True)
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
              " (t.title LIKE ? ESCAPE '\\' OR t.text LIKE ? ESCAPE '\\') AND " + _of(sides) + ") OR EXISTS (SELECT 1"
              " FROM item i WHERE i.node=n.rid AND item_words(i.kind, i.lead, i.body) LIKE ? ESCAPE '\\'))")
        args += [pat, pat, pat, *sides, pat]
    q += " ORDER BY n.id"
    return {"ok": True, "nodes": _rows(conn, q, args)}


def near(conn, actor, nid) -> dict:
    """Neighbours both ways; edges in by scan (DESIGN §6 dropped the (dst,kind) index)."""
    sides = readable(actor)
    n = _node(conn, nid, sides)
    roles.require_read(actor, n["side"])
    whose = " LEFT JOIN thesis t ON t.node=e.src AND t.ord=e.thesis"
    out_ = _rows(conn, "SELECT e.kind, e.relation, e.thesis, d.id, d.side, d.question, t.side AS whose FROM edge e"
                       " JOIN node d ON d.rid=e.dst" + whose + " WHERE e.src=? ORDER BY e.thesis, e.ord", (n["rid"],))
    in_ = _rows(conn, "SELECT e.kind, e.relation, e.thesis, s.id, s.side, s.question, t.side AS whose FROM edge e"
                      " JOIN node s ON s.rid=e.src" + whose + " WHERE e.dst=? ORDER BY s.id, e.thesis", (n["rid"],))
    res = {"ok": True, "id": n["id"], "out": [e for e in _told(out_, sides) if e["side"] in sides],
           "in": [e for e in _told(in_, sides) if e["side"] in sides]}
    hidden = len(out_) + len(in_) - len(res["out"]) - len(res["in"])
    if hidden:
        res["hidden"] = hidden
    return res


def names(conn, actor, project=None) -> dict:
    """The nodes of a project; with none named, the projects: those with a node not withdrawn of a side the kind reads,
    in the order of the table `project`, then those only a node names, by id."""
    sides = readable(actor)
    if project is None:
        q = ("SELECT n.project FROM node n LEFT JOIN project p ON p.owner=n.owner AND p.id=n.project"
             " WHERE n.project IS NOT NULL AND n.side IN (%s) AND (n.state IS NULL OR n.state <> 'withdrawn')"
             " GROUP BY n.project ORDER BY max(p.id IS NOT NULL) DESC, min(p.ord) IS NULL, min(p.ord), n.project"
             % ",".join("?" * len(sides)))
        return {"ok": True, "projects": [r[0] for r in conn.execute(q, sides)]}
    q = ("SELECT id, question FROM node WHERE project IS ? AND side IN (%s) ORDER BY ord, id"
         % ",".join("?" * len(sides)))
    return {"ok": True, "project": project, "nodes": _rows(conn, q, [project, *sides])}


def lines(conn, actor) -> dict:
    """Open dictation lines (state not closed) and their open rounds: the user's side (PRIMING §3 Reading). A line's
    `body` (the page's copy, build8 S1REST §4 R9) goes only to the kinds that hold the sitting's record, `sitting`
    and `principal`; every other kind reads its id, state and rounds."""
    roles.require_read(actor, "user")
    ls = _rows(conn, "SELECT owner, id, state, body, seq FROM line WHERE state IS NULL OR state <> 'closed'"
                     " ORDER BY owner, id")
    if getattr(actor, "kind", None) not in BODY_KINDS:
        for l in ls:
            l.pop("body", None)
    for l in ls:
        l["rounds"] = _rows(conn, "SELECT id, state, turn, seq FROM line_round WHERE owner=? AND line=?"
                                  " AND (state IS NULL OR state <> 'closed') ORDER BY id", (l["owner"], l["id"]))
    return {"ok": True, "lines": ls}


def owed(conn, actor) -> dict:
    """Open owed rows, whose text is the user's side (PRIMING §3 Reading)."""
    roles.require_read(actor, "user")
    return {"ok": True, "owed": _rows(conn, "SELECT id, kind, text, opened FROM owed WHERE closed IS NULL"
                                            " ORDER BY opened, id")}
