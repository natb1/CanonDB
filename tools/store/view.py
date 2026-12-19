"""Views and the role act (PRIMING §1, §3; RELEVANCE §3; DESIGN §4).

build_view is wave 1: unranked and minimal; B4 replaces the ranking and keeps the signature.
- user: sides user and tradition; per node its id, question, and each thesis title with its voice label.
- ai: side ai nodes by rid and parent rid only (the safe subset of PRIMING §3; the origin rule is B4/B6's).
- both: the two.
Each part stays under 10,000 characters (RELEVANCE §3)."""
from __future__ import annotations

import hashlib
import json
import os

from . import core, roles
from .roles import Actor, Refused

PART_MAX = 10000
# The S kinds a role act may take (PRIMING §1: an S kind by `principal role KIND`; a helper's from its agent file),
# and the view each stores: None stores the role only (delivered "on asking", or no graph).
ROLE_VIEW = {"sitting": "user", "anticipate": "user", "dictate": "user", "ai-work": "ai",
             "consult": None, "bootstrap": None, "interview": None}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _scope(scope):
    return None if scope in (None, "", "all") else scope


def _user_lines(conn, scope):
    p = _scope(scope)
    q = ("SELECT rid, id, question FROM node WHERE side IN ('user', 'tradition')"
         " AND (state IS NULL OR state <> 'withdrawn')")
    args = []
    if p is not None:
        q += " AND project IS ?"
        args.append(p)
    out = []
    for rid, nid, question in conn.execute(q + " ORDER BY side DESC, ord, id", args).fetchall():
        out.append(f"node {nid}: {(question or '').strip()}")
        for title, voice in conn.execute("SELECT title, voice FROM thesis WHERE node=? ORDER BY ord", (rid,)):
            out.append(f"  [{voice or 'unmarked'}] {(title or '').strip()}")
    return out


def _ai_lines(conn, scope):
    p = _scope(scope)
    q = ("SELECT n.rid, (SELECT min(e.src) FROM edge e JOIN node s ON s.rid=e.src"
         " WHERE e.dst=n.rid AND e.kind='term' AND s.side='ai') FROM node n WHERE n.side='ai'"
         " AND (n.state IS NULL OR n.state <> 'withdrawn')")
    args = []
    if p is not None:
        q += " AND n.project IS ?"
        args.append(p)
    return [f"rid {rid} parent {parent if parent is not None else '-'}"
            for rid, parent in conn.execute(q + " ORDER BY n.rid", args).fetchall()]


def _parts(prefix, lines):
    parts, cur = [], []
    size = 0
    for ln in lines:
        ln = ln[:PART_MAX - 1]
        if cur and size + len(ln) + 1 > PART_MAX - 1:
            parts.append("\n".join(cur))
            cur, size = [], 0
        cur.append(ln)
        size += len(ln) + 1
    if cur:
        parts.append("\n".join(cur))
    return [{"part": f"{prefix}-{i + 1:03d}", "text": t} for i, t in enumerate(parts)]


def build_view(conn, kind, scope) -> list:
    """[{part, text}], each text under 10,000 characters. Wave 1: unranked."""
    if kind not in ("user", "ai", "both"):
        raise Refused(f"no view {kind!r}")
    parts = []
    if kind in ("user", "both"):
        parts += _parts("user", _user_lines(conn, scope))
    if kind in ("ai", "both"):
        parts += _parts("ai", _ai_lines(conn, scope))
    return parts


def _require_view(actor, kind):
    roles.require_read(actor, {"user": "user", "ai": "ai", "both": "both"}[kind])


def role_act(actor: Actor, kind, home=None) -> dict:
    """`principal role KIND`: one role per epoch; refused for a helper, an unknown kind, a second act in the epoch."""
    if actor is None or not actor.session or actor.session == "unknown":
        raise Refused("a role act needs a session from the gate's record of the call")
    if actor.agent_id:
        raise Refused("a helper's role comes from its agent file, never by role act")
    if kind not in ROLE_VIEW:
        raise Refused(f"no role kind {kind!r}")
    c = core.open_store(home, "ro")
    try:
        epoch = core.current_epoch(c, actor.session)
    finally:
        c.close()
    if not epoch:
        raise Refused(f"no epoch open for session {actor.session}")
    vkind = ROLE_VIEW[kind]
    me = Actor(kind=kind, session=actor.session, call=actor.call, agent_id=actor.agent_id, terminal=actor.terminal)
    got = {}

    def apply(t):
        key = {"session": actor.session, "epoch": epoch}
        if t.row("session_role", key) is not None:
            raise Refused(f"session {actor.session} already took a role in epoch {epoch}; a new role needs /clear")
        t.put("session_role", key, {"kind": kind, "reader": "principal", "opened_seq": t.seq})
        parts = build_view(t.c, vkind, "all") if vkind else []
        for p in parts:
            t.put("view", {"session": actor.session, "epoch": epoch, "kind": vkind, "part": p["part"]},
                  {"seq": t.seq, "text": p["text"], "sha256": _sha(p["text"])})
        got["parts"] = [{"part": p["part"], "sha256": _sha(p["text"]), "chars": len(p["text"])} for p in parts]

    payload = json.dumps({"role": kind, "session": actor.session, "epoch": epoch}).encode()
    ack = core.attempt("role", me, payload, apply, home=home)
    return {"session": actor.session, "epoch": epoch, "kind": kind, "view_seq": ack["seq"],
            "parts": got.get("parts", [])}


def view_cmd(actor: Actor, kind, scope, out, home=None) -> dict:
    """`principal view user|ai|both SCOPE --out FILE`: the packet to a file; prints its path and sha256 only."""
    _require_view(actor, kind)
    c = core.open_store(home, "ro")
    try:
        parts = build_view(c, kind, scope)
    finally:
        c.close()
    text = "\n".join(p["text"] for p in parts)
    data = (text + "\n" if text else "").encode("utf-8")
    path = os.path.abspath(out)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    return {"path": path, "sha256": hashlib.sha256(data).hexdigest()}


def stored_view(conn, session, epoch, kind=None) -> list:
    """The view rows a role act stored, for B3b's hook to deliver."""
    q = "SELECT session, epoch, seq, kind, part, text, sha256 FROM view WHERE session=? AND epoch=?"
    args = [session, epoch]
    if kind:
        q += " AND kind=?"
        args.append(kind)
    cur = conn.execute(q + " ORDER BY kind, part", args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]
