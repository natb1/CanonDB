"""The packets of a question's turn (PRIMING §3 Packet, §4, §4a; CONTRACT wave 2 "packets.py").

- (b) answerer_packet: the AI side only, by store counter `rid`: per node its parent's rid, its question where a kept
  answer turn on it carries that question and the verdict is not `leak`, and the answer of record where that first
  kept turn is blind. Nothing of the user's graph, no slug id, no title.
- of_record: which answer turn is of record for a question on a node; draws.py asks it too.
- (c) row_list and questioner_packet: one list of row ids, user leads and the (b) packet, each line marked.
- triager_text: the user-side rows of that same list, rendered byte for byte as in (c); an AI row is refused.

Reads only: every function takes a connection (a Txn's `t.c` will do) and writes nothing.
`attenuations` is a stub (B10)."""
from __future__ import annotations

import hashlib
from collections import namedtuple

from . import bound, core
from .rank import rank_b
from .roles import Refused

MAX_B = 40000
BOUNDARY = ("<<<", ">>>")                         # packet.py's marks; a stored text holding one is refused
WORDS = ("divergent", "unsettled")
USER_SIDES = ("user", "tradition")

Aim = namedtuple("Aim", "origin key rids word parent topic case unreadable")
Packet = namedtuple("Packet", "text ids sha")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def forged(text) -> str:
    """The boundary a text holds, or '' (as packet.forged)."""
    for mark in BOUNDARY:
        if text and mark in text:
            return mark
    return ""


def _clean(text, where) -> str:
    text = (text or "").strip()
    mark = forged(text)
    if mark:
        raise Refused(f"the stored text of {where} holds {mark!r}, which marks a packet's parts: not carried")
    return text


def _rid(word, what) -> int:
    if not isinstance(word, str) or not word.isascii() or not word.isdigit():
        raise Refused(f"{what} {word!r} is not a rid (a whole number)")
    return int(word)


def _node(conn, rid):
    return conn.execute("SELECT rid, id, side, state, question FROM node WHERE rid=?", (rid,)).fetchone()


def _withdrawn(state) -> bool:
    return state == "withdrawn"


# ---------------------------------------------------------------- aim

def parse_aim(conn, aim) -> Aim:
    """'node:R1[,R2]:divergent|unsettled' | 'new:PARENT_RID:TOPIC' | 'case:CASE_ID'. Unknown rid or case: Refused.
    A withdrawn aim node is listed in `unreadable` (the caller decides). `key` is the normalized aim string."""
    if not isinstance(aim, str) or ":" not in aim:
        raise Refused(f"an aim is node:RID[,RID]:divergent|unsettled, new:PARENT_RID:TOPIC or case:CASE_ID, "
                      f"not {aim!r}")
    form, _, rest = aim.strip().partition(":")
    if form == "node":
        ids, sep, word = rest.rpartition(":")
        if not sep or not ids:
            raise Refused(f"aim {aim!r} names no rid and word: node:RID[,RID]:divergent|unsettled")
        if word not in WORDS:
            raise Refused(f"aim {aim!r}: the word is divergent or unsettled, not {word!r}")
        rids = sorted({_rid(w, "aim rid") for w in ids.split(",")})
        if not 1 <= len(rids) <= 2:
            raise Refused(f"aim {aim!r} names one or two rids")
        unreadable = []
        for r in rids:
            n = _node(conn, r)
            if n is None:
                raise Refused(f"aim {aim!r}: no node of rid {r}")
            if _withdrawn(n[3]):
                unreadable.append(r)
        key = f"node:{','.join(map(str, rids))}:{word}"
        return Aim("questioner", key, tuple(rids), word, None, None, None, tuple(unreadable))
    if form == "new":
        p, sep, topic = rest.partition(":")
        topic = " ".join(topic.split())
        if not sep or not topic:
            raise Refused(f"aim {aim!r} names no topic: new:PARENT_RID:TOPIC")
        parent = _rid(p, "parent rid")
        n = _node(conn, parent)
        if n is None:
            raise Refused(f"aim {aim!r}: no node of rid {parent}")
        unreadable = (parent,) if _withdrawn(n[3]) else ()
        return Aim("questioner", f"new:{parent}:{topic}", (), None, parent, topic, None, unreadable)
    if form == "case":
        cid = rest.strip()
        if not cid:
            raise Refused(f"aim {aim!r} names no case")
        r = conn.execute('SELECT id FROM "case" WHERE owner=? AND id=?', (core.DEFAULT_OWNER, cid)).fetchone()
        if r is None:
            raise Refused(f"aim {aim!r}: no case {cid!r} (the whole id)")
        return Aim("case", f"case:{cid}", (), None, None, None, cid, ())
    raise Refused(f"an aim is node:..., new:... or case:..., not {aim!r}")


def _aim_rids(aim: Aim) -> list:
    return list(aim.rids) + ([aim.parent] if aim.parent is not None else [])


# ---------------------------------------------------------------- stubs

def attenuations(conn, rids) -> list:
    """The attenuations in state trial or force whose region is in scope: none until B10."""
    return []


# ---------------------------------------------------------------- (b) the answerer's packet

def _ai_nodes(conn) -> list:
    """[(rid, parent_rid|None, question)] of every AI node not withdrawn, by rid (parent as view.py:48-58)."""
    return conn.execute(
        "SELECT n.rid, (SELECT min(e.src) FROM edge e JOIN node s ON s.rid=e.src"
        " WHERE e.dst=n.rid AND e.kind='term' AND s.side='ai'), n.question FROM node n WHERE n.side='ai'"
        " AND (n.state IS NULL OR n.state <> 'withdrawn') ORDER BY n.rid").fetchall()


def _thesis_of(conn, rid, sha):
    for (text,) in conn.execute("SELECT text FROM thesis WHERE node=? ORDER BY ord", (rid,)):
        if text and (bound.sha_text(text) == sha or bound.sha_text(text.strip()) == sha):
            return text
    return None


def of_record(conn, qsha, on):
    """The id of the answer turn of record of question `qsha` on the nodes `on` (one rid, or several): the first kept one
    by (seq, draw_index, id), a case's draw never. None where there is none. A turn on no node is never of record."""
    on = [on] if isinstance(on, int) else [r for r in on or () if r is not None]
    marks = ",".join("?" * len(on))
    first = conn.execute(
        f"SELECT id FROM turn WHERE kind='answer' AND kept=1 AND question_sha=? AND node IN ({marks})"
        " AND coalesce(json_extract(meta, '$.origin'), '') <> 'case'"
        " ORDER BY seq, coalesce(draw_index, 0), id LIMIT 1", (qsha, *on)).fetchone()
    return first[0] if first else None


def _held(conn, rid, qsha, on):
    """The answer turn whose words node `rid` holds, its first thesis first: once a question drawn again is placed it is not
    the first kept. Where no kept draw gave the node's words, the one `of_record` tells."""
    on = [r for r in on if r is not None]
    marks = ",".join("?" * len(on))
    for (text,) in conn.execute("SELECT text FROM thesis WHERE node=? ORDER BY ord", (rid,)).fetchall():
        got = conn.execute(
            f"SELECT id FROM turn WHERE kind='answer' AND kept=1 AND question_sha=? AND node IN ({marks})"
            " AND output_sha IN (?, ?) AND coalesce(json_extract(meta, '$.origin'), '') <> 'case'"
            " ORDER BY seq, coalesce(draw_index, 0), id LIMIT 1",
            (qsha, *on, bound.sha_text(text), bound.sha_text(text.strip()))).fetchone() if text else None
        if got:
            return got[0]
    return of_record(conn, qsha, on)


def _entry(conn, rid, parent, question) -> dict:
    """One AI node's block: its question when shown, the answer it holds when shown, the turn id shown."""
    e = {"rid": rid, "parent": parent, "question": None, "answer": None, "turn": None}
    q = (question or "").strip()
    if not q:
        return e
    qsha = bound.sha_text(q)
    v = bound.verdict_of(conn, qsha)
    if v is None or v["state"] == "leak":
        return e
    tid = _held(conn, rid, qsha, [rid, parent])
    if tid is None:
        return e
    e["question"] = _clean(q, f"node {rid}'s question")
    blind, out = conn.execute("SELECT blind, output_sha FROM turn WHERE id=?", (tid,)).fetchone()
    if blind and out:
        text = _thesis_of(conn, rid, out)
        if text is not None:
            e["answer"] = _clean(text, f"node {rid}'s answer")
            e["turn"] = tid
    return e


def _ancestry(entries: dict, aim: Aim) -> set:
    keep = set()
    for r in _aim_rids(aim):
        while r is not None and r in entries and r not in keep:
            keep.add(r)
            r = entries[r]["parent"]
    return keep


def _block(e, whole=True) -> list:
    lines = [f"<<< node {e['rid']} parent {e['parent'] if e['parent'] is not None else '-'} >>>"]
    if e["question"] is not None:
        lines += ["<<< question >>>", e["question"]]
    if whole and e["answer"] is not None:
        lines += ["<<< answer >>>", e["answer"]]
    return lines


def _render_b(blocks) -> str:
    return "\n\n".join("\n".join(b) for b in blocks)


def answerer_packet(conn, aim: Aim, question) -> Packet:
    """The (b) packet (PRIMING §3). Over MAX_B characters: the aim's ancestry whole, every other node rid and question
    only, the entries in `rank_b`'s order by the question's words. At or under it: every node whole, by rid. Empty AI
    side: empty text and ids."""
    entries = {}
    for rid, parent, q in _ai_nodes(conn):
        entries[rid] = _entry(conn, rid, parent, q)
    order = list(entries.values())
    text = _render_b([_block(e) for e in order])
    shown = [e for e in order if e["turn"]]
    if len(text) > MAX_B:
        keep = _ancestry(entries, aim)
        order = rank_b(order, question)
        text = _render_b([_block(e, e["rid"] in keep) for e in order])
        shown = [e for e in order if e["turn"] and e["rid"] in keep]
    if attenuations(conn, _aim_rids(aim)):              # none until B10; their id and principle go here then
        raise Refused("attenuations are not carried before B10")
    return Packet(text, [e["turn"] for e in shown], _sha(text))


# ---------------------------------------------------------------- (c) one row list

def _add(out, seen, row, side):
    if row not in seen:
        seen.add(row)
        out.append({"row": row, "side": side})


def row_list(conn, aim: Aim) -> list:
    """[{'row','side'}]: for each aim rid on the user side its node and every thesis, its direct user-side edge
    neighbours, the cases joined to an aim rid (and the aim's case) with the user nodes each joins; then `answer:TURN`
    for each answer shown in the (b) packet."""
    out, seen = [], set()
    rids = _aim_rids(aim)
    for r in rids:
        n = _node(conn, r)
        if n is None or n[2] not in USER_SIDES or _withdrawn(n[3]):
            continue
        _add(out, seen, f"node:{r}", "user")
        for (o,) in conn.execute("SELECT ord FROM thesis WHERE node=? AND (side IS NULL OR side <> 'ai') ORDER BY ord",
                                 (r,)):
            _add(out, seen, f"thesis:{r}:{o}", "user")
    for r in rids:
        n = _node(conn, r)
        if n is None or n[2] not in USER_SIDES or _withdrawn(n[3]):
            continue
        for (m,) in conn.execute(
                "SELECT DISTINCT x FROM (SELECT dst AS x FROM edge WHERE src=? UNION SELECT src FROM edge WHERE dst=?)"
                " JOIN node ON node.rid=x WHERE node.side IN ('user', 'tradition')"
                " AND (node.state IS NULL OR node.state <> 'withdrawn') ORDER BY x", (r, r)):
            _add(out, seen, f"node:{m}", "user")
    cases = []
    if aim.case:
        cases.append(aim.case)
    if rids:
        marks = ",".join("?" * len(rids))
        cases += [c for (c,) in conn.execute(
            f'SELECT DISTINCT "case" FROM case_node WHERE owner=? AND node IN ({marks}) ORDER BY "case"',
            (core.DEFAULT_OWNER, *rids))]
    for c in dict.fromkeys(cases):
        _add(out, seen, f"case:{c}", "user")
        for (m,) in conn.execute(
                'SELECT cn.node FROM case_node cn JOIN node n ON n.rid=cn.node WHERE cn.owner=? AND cn."case"=?'
                " AND n.side IN ('user', 'tradition') AND (n.state IS NULL OR n.state <> 'withdrawn')"
                " ORDER BY cn.node", (core.DEFAULT_OWNER, c)):
            _add(out, seen, f"node:{m}", "user")
    for tid in answerer_packet(conn, aim, None).ids:
        _add(out, seen, f"answer:{tid}", "ai")
    return out


def _row_str(r) -> tuple:
    """(row, claimed side) of a list entry: a dict {'row','side'} or a bare row string."""
    if isinstance(r, dict):
        return r.get("row"), r.get("side")
    return r, None


def _render_user(conn, row, ai="not a user row") -> list:
    """The lines of one user-side row, whole; Refused for an AI row or an unknown one."""
    if not isinstance(row, str) or ":" not in row:
        raise Refused(f"no row {row!r}")
    form, _, rest = row.partition(":")
    if form == "answer":
        raise Refused(f"{row}: an AI node's answer, {ai}")
    if form == "node":
        rid = _rid(rest, "row rid")
        n = _node(conn, rid)
        if n is None:
            raise Refused(f"no node of rid {rid}")
        if n[2] not in USER_SIDES:
            raise Refused(f"{row}: an AI node, {ai}")
        return [f"node {rid} {_clean(n[1], row)}: {_clean(n[4], row)}"]
    if form == "thesis":
        parts = rest.split(":")
        if len(parts) != 2:
            raise Refused(f"{row!r} is not thesis:RID:ORD")
        rid, o = _rid(parts[0], "row rid"), _rid(parts[1], "thesis ord")
        n = _node(conn, rid)
        if n is None:
            raise Refused(f"no node of rid {rid}")
        th = conn.execute("SELECT title, text, voice, side FROM thesis WHERE node=? AND ord=?", (rid, o)).fetchone()
        if th is None:
            raise Refused(f"no thesis {o} on node {rid}")
        if n[2] not in USER_SIDES or th[3] == "ai":
            raise Refused(f"{row}: of an AI node, {ai}")
        return [f"thesis {rid}:{o} [{th[2] or 'unmarked'}] {_clean(th[0], row)}: {_clean(th[1], row)}"]
    if form == "case":
        c = conn.execute('SELECT id, situation, verdict, reason FROM "case" WHERE owner=? AND id=?',
                         (core.DEFAULT_OWNER, rest)).fetchone()
        if c is None:
            raise Refused(f"no case {rest!r} (the whole id)")
        stand = conn.execute('SELECT target, verdict_ok, count(*) FROM prediction WHERE owner=? AND "case"=?'
                             " GROUP BY target, verdict_ok ORDER BY target, verdict_ok",
                             (core.DEFAULT_OWNER, rest)).fetchall()
        standing = ", ".join(f"{t} {'-' if ok is None else ok}: {k}" for t, ok, k in stand) or "none"
        return [f"case {c[0]}", f"situation: {_clean(c[1], row)}", f"verdict: {_clean(c[2], row)}",
                f"reason: {_clean(c[3], row)}", f"standing (target verdict_ok: count): {standing}"]
    raise Refused(f"no row form {form!r} in {row!r}")


def _user_lines(conn, rows, triager=False) -> tuple:
    """([user] lines of the user rows, [answer turn ids]) of a list; an AI row is Refused for the triager."""
    lines, answers = [], []
    for r in rows:
        row, side = _row_str(r)
        if not isinstance(row, str):
            raise Refused(f"no row {row!r}")
        if row.startswith("answer:") or side == "ai":
            if triager:
                raise Refused(f"an AI node in the triager's packet: {row}")
            if not row.startswith("answer:") or side not in (None, "ai"):
                raise Refused(f"{row} is not an AI row of the list")
            answers.append(row.partition(":")[2])
            continue
        if side not in (None, "user"):
            raise Refused(f"{row}: no side {side!r}")
        for ln in _render_user(conn, row, "in the triager's packet" if triager else "not a user row"):
            for part in ln.split("\n"):
                lines.append("[user] " + part)
    return lines, answers


def questioner_packet(conn, aim: Aim, rows) -> Packet:
    """(c): each user row whole, each line marked [user], then the (b) packet, each line marked [ai]. The answer rows
    of the list must be the answers the (b) packet shows now, else Refused (the AI side moved)."""
    lines, answers = _user_lines(conn, rows)
    b = answerer_packet(conn, aim, None)
    if answers != list(b.ids):
        raise Refused("the list's answer rows are not the answers the AI side shows now: make the list again")
    for part in b.text.split("\n") if b.text else []:
        lines.append("[ai] " + part)
    text = "\n".join(lines)
    return Packet(text, [_row_str(r)[0] for r in rows], _sha(text))


def triager_text(conn, rows) -> str:
    """The user-side rows of the list, rendered exactly as in (c) (attenuation lines: none yet). An AI row: Refused."""
    lines, _ = _user_lines(conn, rows, triager=True)
    return "\n".join(lines)
