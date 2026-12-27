"""The U packets (GOALS §1 test U; DESIGN §9 last paragraph; PRIMING §1 row `clean-reader`; CONTRACT wave 3
"upacket"). "The part of the user's graph a session would hold for the question" is measured two ways side by side,
and neither defines U until one wins on sealed cases:

- view_packet: RELEVANCE's view as the session would hold it for the question: part B (the names) and part C (leads
  ranked by the question's words). No part A: A is owed items and reports, not the user's graph (WAVE W11).
- walk_packet: the walk from the question's anchor: the anchor whole, its raisers up to a root, its siblings, what it
  raises, and the traditions joined to any of these (no size cap at S0, WAVE W12).

A third is no candidate for U but the measure of what a view misses (RELEVANCE §6 number 1):

- whole_packet: every live node of the two sides, whole, by rid; no size cap, its size given as a number.

All read the user's and the tradition's sides only, each sentence under its voice label (item 21); no seal body,
turn text, verdict, case situation, owed or report text is read. A stored text holding a packet boundary is refused.
`mask` drops, for a replay, every sentence that would give the answer or its reason away.

Reads only: every function takes a connection and writes nothing."""
from __future__ import annotations

import re

from . import packets, rank, view
from .roles import Refused

KINDS = ("view", "walk", "whole")
#: the sides a U packet reads; no query here names any other
READ_SIDES = ("user", "tradition")
#: mask: a sentence sharing this many distinct tokens with the answer is dropped
ANSWER_TOKENS = 4
#: mask: a sentence holding this share (or more) of the reason's distinct tokens is dropped (WAVE W13)
REASON_SHARE = 0.5
_SENT = re.compile(r"[^.!?]+(?:[.!?]+[\"')\]]*|$)")


def _packet(text, ids) -> packets.Packet:
    mark = packets.forged(text)
    if mark:
        raise Refused(f"a stored text in the packet holds {mark!r}, which marks a packet's parts: not carried")
    return packets.Packet(text, ids, packets._sha(text))


def _rids_of(keys) -> list:
    out = []
    for k in keys:
        if isinstance(k, str) and ":" in k:
            r = int(k.split(":", 1)[1])
            if r not in out:
                out.append(r)
    return out


# ---------------------------------------------------------------- the view

def view_packet(conn, question) -> packets.Packet:
    """Part B (every live user node by name, the traditions' line) and part C (the user's leads ranked by
    `rank_leads(conn, ('user',), question)` up to view.C_MAX), as view.py renders them; each line's voice kept."""
    if not isinstance(question, str) or not question.strip():
        raise Refused("a view packet needs the question's words")
    b = view._b_lines(conn, "all", fold=False)
    if sum(len(ln) + 1 for _, ln in b) > view.B_FOLD:
        b = view._b_lines(conn, "all", fold=True)
    keys = []
    for k, _ln in b:
        keys += k if isinstance(k, list) else ([k] if k else [])
    c = view._c_part(conn, "all", question, view._seq(conn))
    text = "\n".join(["[names]"] + [ln for _, ln in b] + [c["text"]])
    return _packet(text, _rids_of(keys + c["keys"]))


# ---------------------------------------------------------------- the walk

def _node(conn, rid):
    return conn.execute("SELECT rid, id, side, state, question FROM node WHERE rid=?", (rid,)).fetchone()


def _theses(conn, rid, first_only=False):
    q = "SELECT th.title, th.text, th.voice FROM thesis th WHERE th.node=? ORDER BY th.ord"   # every thesis (R5)
    rows = conn.execute(q + (" LIMIT 1" if first_only else ""), (rid,)).fetchall()
    return rows


def _first_raiser(conn, rid):
    ups = view._raisers(conn, rid)
    return ups[0] if ups else None


def _children(conn, rid) -> list:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT e.dst FROM edge e JOIN node d ON d.rid=e.dst WHERE e.src=? AND e.kind='term'"
        " AND d.side='user' AND " + view._live("d") + " ORDER BY e.dst", (rid,))]


def _render(conn, rid, label, whole=False) -> str:
    n = _node(conn, rid)
    lines = [f"{label} [{n[1]}] {view._fold(n[4])}"]
    for title, text, voice in _theses(conn, rid, first_only=not whole):
        body = " ".join(x for x in (view._fold(title), view._fold(text)) if x)
        if body:
            lines.append(f"  voice {voice or 'unmarked'}: {body}")
    return "\n".join(lines)


def _anchor(conn, anchor_rid):
    if isinstance(anchor_rid, bool) or not isinstance(anchor_rid, int):
        raise Refused(f"the walk's anchor is a node's rid, not {anchor_rid!r}")
    n = _node(conn, anchor_rid)
    if n is None:
        raise Refused(f"no node of rid {anchor_rid}")
    if n[2] != "user":
        raise Refused(f"the walk's anchor [{n[1]}] is not a node of the user's side: a U packet reads the user's "
                      f"graph only")
    if n[3] == "withdrawn":
        raise Refused(f"the walk's anchor [{n[1]}] is withdrawn")
    return n


def walk_packet(conn, anchor_rid) -> packets.Packet:
    """The anchor whole (question, every thesis of the user's or the tradition's side with its voice); its raisers by
    first raiser (the lowest rid, as view's tree places a node) up to a root; its siblings (the same first raiser);
    what it raises; each of those by question and first thesis. Then the traditions joined to any shown node."""
    _anchor(conn, anchor_rid)
    shown = [anchor_rid]
    out = [_render(conn, anchor_rid, "anchor", whole=True)]
    up, seen, ups = _first_raiser(conn, anchor_rid), {anchor_rid}, []
    while up is not None and up not in seen:
        seen.add(up)
        ups.append(up)
        up = _first_raiser(conn, up)
    for depth, r in enumerate(ups, 1):
        out.append(_render(conn, r, f"raiser {depth}"))
        shown.append(r)
    if ups:
        for s in _children(conn, ups[0]):
            if s not in shown and _first_raiser(conn, s) == ups[0]:
                out.append(_render(conn, s, "sibling"))
                shown.append(s)
    for ch in _children(conn, anchor_rid):
        if ch not in shown:
            out.append(_render(conn, ch, "raises"))
            shown.append(ch)
    marks = ",".join("?" * len(shown))
    trads = conn.execute(
        "SELECT DISTINCT d.rid, d.id FROM edge e JOIN node d ON d.rid=e.dst WHERE e.src IN (" + marks + ")"
        " AND e.kind='tradition' AND d.side='tradition' AND " + view._live("d") + " ORDER BY d.id", shown).fetchall()
    for rid, nid in trads:
        th = _theses(conn, rid, first_only=True)
        title = view._fold(th[0][0]) if th and th[0][0] else view._fold(_node(conn, rid)[4])
        out.append(f"tradition [{nid}] {title}")
        shown.append(rid)
    return _packet("\n".join(out), shown)


# ---------------------------------------------------------------- the whole side

def whole_text(conn) -> tuple:
    """(text, rids): every node of READ_SIDES not withdrawn, by rid: its id, what raises it, its question and body, the
    theses of those sides with their voice, its items. A thesis of another side on a user's node is left out, and so
    is the id of a raiser of another side. No check of its words: `whole_packet` makes it."""
    sides = ",".join("?" * len(READ_SIDES))
    ups: dict = {}
    for dst, nid in conn.execute(
            "SELECT DISTINCT e.dst, s.id FROM edge e JOIN node s ON s.rid=e.src WHERE e.kind IN ('term', 'tradition')"
            f" AND s.side IN ({sides}) AND " + view._live("s") + " ORDER BY e.dst, s.rid", READ_SIDES):
        ups.setdefault(dst, []).append(nid)
    out, rids = [], []
    for rid, nid, side, question, body in conn.execute(
            f"SELECT rid, id, side, question, body FROM node n WHERE n.side IN ({sides}) AND " + view._live()
            + " ORDER BY rid", READ_SIDES).fetchall():
        under = " under " + " ".join(f"[{u}]" for u in ups[rid]) if rid in ups else ""
        out.append(f"{'tradition' if side == 'tradition' else 'node'} [{nid}]{under} {view._fold(question)}".rstrip())
        if view._fold(body):
            out.append("  body: " + view._fold(body))
        for title, text, voice in conn.execute(
                f"SELECT title, text, voice FROM thesis WHERE node=? AND (side IS NULL OR side IN ({sides}))"
                " ORDER BY ord", (rid, *READ_SIDES)):
            words = " ".join(x for x in (view._fold(title), view._fold(text)) if x)
            if words:
                out.append(f"  voice {voice or 'unmarked'}: {words}")
        for kind, lead, words in conn.execute("SELECT kind, lead, body FROM item WHERE node=? ORDER BY kind, ord",
                                              (rid,)):
            words = " ".join(x for x in (view._fold(lead), view._fold(words)) if x)
            if words:
                out.append(f"  {kind}: {words}")
        rids.append(rid)
    return "\n".join(out), rids


def whole_packet(conn) -> packets.Packet:
    text, rids = whole_text(conn)
    if not rids:
        raise Refused("the user's side holds no node: there is no whole side to give")
    return _packet(text, rids)


def build(conn, kind, question, anchor_rid=None) -> packets.Packet:
    """`view` or `whole` (no anchor) or `walk` (an anchor); anything else Refused."""
    if kind == "whole":
        if anchor_rid is not None:
            raise Refused("the whole packet takes no anchor: it is the whole of the two sides")
        return whole_packet(conn)
    if kind == "view":
        if anchor_rid is not None:
            raise Refused("the view packet takes no anchor: it is ranked by the question's words")
        return view_packet(conn, question)
    if kind == "walk":
        if anchor_rid is None:
            raise Refused("the walk packet needs --anchor, a node of the user's side")
        return walk_packet(conn, anchor_rid)
    raise Refused(f"--packet is view, walk or whole, not {kind!r}: the packet is built inside the call, never read "
                  f"from a file")


# ---------------------------------------------------------------- mask

def _sentences(line) -> list:
    return [m.group(0) for m in _SENT.finditer(line) if m.group(0).strip()]


def mask(text, answer, reason) -> tuple:
    """(text, dropped): every sentence sharing ANSWER_TOKENS or more distinct tokens with the answer, or holding
    REASON_SHARE or more of the reason's distinct tokens, dropped; a line left empty goes too. For replays."""
    a = set(rank.tokens(answer or ""))
    r = set(rank.tokens(reason or ""))
    kept_lines, dropped = [], 0
    for line in (text or "").split("\n"):
        sents = _sentences(line)
        if not sents:
            kept_lines.append(line)
            continue
        keep = []
        for s in sents:
            toks = set(rank.tokens(s))
            if len(toks & a) >= ANSWER_TOKENS or (r and len(toks & r) >= REASON_SHARE * len(r)):
                dropped += 1
            else:
                keep.append(s)
        if keep:
            kept_lines.append("".join(keep).rstrip())
    return "\n".join(kept_lines), dropped
