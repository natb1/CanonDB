"""The binding of questions, answers and verdicts (PRIMING §3 Origin, §4a; DESIGN §3; CONTRACT wave 2 "bound.py").

Every write goes through a `core.Txn` the caller holds (`t.put`): no function here opens a transaction or writes SQL.
Reads take a connection (a Txn's `t.c` will do)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid

from . import core
from .roles import Refused

KINDS = ("answer", "seal", "draft-question", "triage")
FIRST = ("clear", "held", "approved")             # the states a verdict is born in
MOVES = {("held", "approved"), ("held", "refused"), ("clear", "leak"), ("approved", "leak")}
PUTTABLE = ("approved", "clear")                  # a question may be put to the answerer under these only
ATT = "att:"


def sha_text(text: str) -> str:
    """sha256 of the utf-8 text; the caller strips it once, if at all, before."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def put_text(t: core.Txn, text: str) -> str:
    if not isinstance(text, str) or not text:
        raise Refused("no text to keep")
    sha = sha_text(text)
    old = t.row("turn_text", {"sha": sha})
    if old is None:
        t.put("turn_text", {"sha": sha}, {"body": text})
    return sha


def get_text(conn, sha) -> str | None:
    r = conn.execute("SELECT body FROM turn_text WHERE sha=?", (sha,)).fetchone()
    return r[0] if r else None


def _dict(cur, r):
    return dict(zip([d[0] for d in cur.description], r)) if r else None


def verdict_of(conn, sha) -> dict | None:
    cur = conn.execute("SELECT * FROM verdict WHERE question_sha=?", (sha,))
    return _dict(cur, cur.fetchone())


def new_verdict(t: core.Txn, sha, state, *, origin, cls=None, triage_turn=None, by_row=None, spec_sha=None,
                model=None, sampled=0) -> dict:
    if state not in FIRST:
        raise Refused(f"a verdict is born clear, held or approved, not {state!r}")
    if not origin:
        raise Refused("a verdict names its origin")
    old = verdict_of(t.c, sha)
    if old is not None:
        raise Refused(f"question {sha[:12]} has a verdict ({old['state']}); a later draft inherits it")
    t.put("verdict", {"question_sha": sha}, {"state": state, "class": cls, "origin": origin, "triage_turn": triage_turn,
                                            "by_row": by_row, "spec_sha": spec_sha, "model": model,
                                            "sampled": int(bool(sampled)), "missed": 0, "seq": t.seq})
    return verdict_of(t.c, sha)


def _draft_turns(conn, sha) -> list:
    return [r[0] for r in conn.execute("SELECT id FROM turn WHERE kind='draft-question' AND output_sha=? ORDER BY seq, id",
                                       (sha,))]


def move_verdict(t: core.Txn, sha, to, *, by_row=None, missed=0) -> dict:
    """held->approved|refused, clear|approved->leak, else Refused. Mirrors line_round.state on every round whose turn
    is a draft-question turn of this sha; on leak clears `blind` (clear_blind) and returns the count."""
    old = verdict_of(t.c, sha)
    if old is None:
        raise Refused(f"question {str(sha)[:12]} has no verdict")
    frm = old["state"]
    if (frm, to) not in MOVES:
        raise Refused(f"a verdict moves held to approved or refused, or clear or approved to leak; not {frm} to {to}")
    vals = {"state": to, "seq": t.seq}
    if by_row is not None:
        vals["by_row"] = by_row
    if missed:
        vals["missed"] = 1
    t.put("verdict", {"question_sha": sha}, vals)
    turns = _draft_turns(t.c, sha)
    if turns:
        marks = ",".join("?" * len(turns))
        rounds = t.c.execute(f"SELECT owner, line, id FROM line_round WHERE turn IN ({marks}) ORDER BY owner, line, id",
                             turns).fetchall()
        for owner, line, rid in rounds:
            t.put("line_round", {"owner": owner, "line": line, "id": rid}, {"state": to, "seq": t.seq})
    cleared = clear_blind(t, sha) if to == "leak" else 0
    return {"from": frm, "to": to, "cleared": cleared}


def clear_blind(t: core.Txn, sha) -> int:
    """`blind` to 0 on every answer turn of `sha`, then, to a fixpoint, on every answer whose packet holds a turn
    cleared. Returns how many turns went from 1 to 0."""
    gone = {r[0] for r in t.c.execute("SELECT id FROM turn WHERE kind='answer' AND question_sha=?", (sha,))}
    # The (b) packet shows a question's words once an answer turn of it exists, with or without its answer (and so
    # without its id in the packet): every answer read at or after the first answer turn of `sha` may have seen the
    # words now leaked. Turns with no packet_seq were not drawn over a (b) packet and are left as they are.
    first = t.c.execute("SELECT min(seq) FROM turn WHERE kind='answer' AND question_sha=?", (sha,)).fetchone()[0]
    if first is not None:
        gone |= {r[0] for r in t.c.execute("SELECT id FROM turn WHERE kind='answer' AND packet_seq IS NOT NULL "
                                           "AND packet_seq >= ?", (first,))}
    count = 0
    for tid in sorted(gone):
        if t.put("turn", {"id": tid}, {"blind": 0}):
            count += 1
    while True:
        more = []
        for tid, packet in t.c.execute("SELECT id, packet FROM turn WHERE kind='answer' AND blind=1 ORDER BY id"):
            if any(p in gone for p in _ids(packet)):
                more.append(tid)
        if not more:
            return count
        for tid in more:
            t.put("turn", {"id": tid}, {"blind": 0})
            gone.add(tid)
            count += 1


def _ids(packet) -> list:
    try:
        v = json.loads(packet or "[]")
    except ValueError:
        return []
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def insert_turn(t: core.Txn, *, kind, node, question_sha, packet, output_sha, draw_index=None, meta=None,
                packet_seq=None, session) -> str:
    """A new turn, id 't'+12 hex. blind=1 only for kind answer whose packet turns are all blind (attenuation ids
    'att:*' skipped); every other kind 0. under = the packet's attenuation ids and every packet turn's under."""
    if kind not in KINDS:
        raise Refused(f"no turn kind {kind!r}")
    packet = list(packet or [])
    if any(not isinstance(p, str) or not p for p in packet):
        raise Refused("a packet lists turn ids and attenuation ids, each a string")
    if meta is not None and not isinstance(meta, dict):
        raise Refused("a turn's meta is an object")
    blind, under = 1, set()
    for p in packet:
        if p.startswith(ATT):
            under.add(p)
            continue
        r = t.c.execute("SELECT blind, under FROM turn WHERE id=?", (p,)).fetchone()
        if r is None:
            raise Refused(f"the packet names no turn {p}")
        if not r[0]:
            blind = 0
        under.update(x for x in _ids(r[1]))
    if kind != "answer":
        blind = 0
    tid = "t" + uuid.uuid4().hex[:12]
    try:
        t.put("turn", {"id": tid}, {"kind": kind, "node": node, "question_sha": question_sha, "packet_seq": packet_seq,
                                    "packet": packet, "draw_index": draw_index, "kept": 1, "output_sha": output_sha,
                                    "blind": blind, "under": sorted(under), "session": session, "seq": t.seq,
                                    "meta": meta or {}})
    except sqlite3.IntegrityError as e:                  # the unique index turn_one_triage, a foreign key
        if kind == "triage" and "question_sha" in str(e):
            raise Refused(f"question {str(question_sha)[:12]} has its triage turn already: one per question")
        raise Refused(f"turn refused by the store: {e}")
    return tid


def _turn(conn, tid) -> dict | None:
    cur = conn.execute("SELECT * FROM turn WHERE id=?", (tid,))
    return _dict(cur, cur.fetchone())


def require_put(conn, draft_id) -> dict:
    """The draft-question turn of exactly `draft_id`, its verdict approved or clear, and its words."""
    if not isinstance(draft_id, str) or not draft_id:
        raise Refused("name the draft-question turn by its whole id")
    tu = _turn(conn, draft_id)
    if tu is None:
        raise Refused(f"no turn {draft_id!r} (the whole id; a part of one names nothing)")
    if tu["kind"] != "draft-question":
        raise Refused(f"turn {draft_id} is a {tu['kind']} turn, not a draft-question")
    v = verdict_of(conn, tu["output_sha"])
    if v is None:
        raise Refused(f"the question of {draft_id} has no verdict")
    if v["state"] not in PUTTABLE:
        raise Refused(f"the question of {draft_id} is {v['state']}; only an approved or clear question is put")
    text = get_text(conn, tu["output_sha"])
    if text is None:
        raise Refused(f"the words of {draft_id} are not kept")
    return {"turn": tu, "verdict": v, "text": text}


def _is_answer(conn, text) -> bool:
    shas = {sha_text(text)}
    if text.strip():
        shas.add(sha_text(text.strip()))
    marks = ",".join("?" * len(shas))
    return conn.execute(f"SELECT 1 FROM turn WHERE kind='answer' AND output_sha IN ({marks}) LIMIT 1",
                        tuple(shas)).fetchone() is not None


def resolve_row(conn, row) -> dict:
    """The row that carries the user's word: 'thesis:RID:ORD' (a thesis in the user's voice, on a node not of the AI
    side, itself not of the AI side, not an answer's text) or 'inbox:ARTIFACT_ID'. Anything else is Refused."""
    if not isinstance(row, str) or ":" not in row:
        raise Refused(f"a row is thesis:RID:ORD or inbox:ARTIFACT_ID, not {row!r}")
    form, _, rest = row.partition(":")
    if form == "inbox":
        if not rest:
            raise Refused("inbox: names no artifact id")
        r = conn.execute("SELECT artifact_id, kind FROM inbox WHERE artifact_id=?", (rest,)).fetchone()
        if r is None:
            raise Refused(f"no inbox row {rest!r} (the whole id)")
        return {"row": row, "form": "inbox", "artifact_id": r[0], "kind": r[1]}
    if form != "thesis":
        raise Refused(f"a row is thesis:RID:ORD or inbox:ARTIFACT_ID, not {row!r}")
    parts = rest.split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise Refused(f"{row!r} is not a whole thesis row: thesis:RID:ORD, both numbers")
    rid, ord_ = int(parts[0]), int(parts[1])
    n = conn.execute("SELECT id, side FROM node WHERE rid=?", (rid,)).fetchone()
    if n is None:
        raise Refused(f"no node of rid {rid}")
    if n[1] == "ai":
        raise Refused(f"{row} is on the AI's side; the user's word is a user row")
    cur = conn.execute("SELECT * FROM thesis WHERE node=? AND ord=?", (rid, ord_))
    th = _dict(cur, cur.fetchone())
    if th is None:
        raise Refused(f"no thesis {ord_} on node {n[0]}")
    if th["side"] == "ai":
        raise Refused(f"{row} is the AI's thesis; the user's word is a user row")
    if th["voice"] != "user":
        raise Refused(f"{row} is in voice {th['voice']!r}, not the user's own")
    if th["text"] and _is_answer(conn, th["text"]):
        raise Refused(f"{row} holds an answer's text, not the user's word")
    return {"row": row, "form": "thesis", "rid": rid, "ord": ord_, "node": n[0]}


def drafts_by_user(conn, user_key) -> list:
    """The draft-question turns whose aim names these user rows (meta.user_key), on any line, oldest first."""
    cur = conn.execute("SELECT * FROM turn WHERE kind='draft-question' AND json_extract(meta, '$.user_key')=? "
                       "ORDER BY seq, id", (user_key,))
    return [_dict(cur, r) for r in cur.fetchall()]


def drafts_on(conn, line, aim_key) -> list:
    """The draft-question turns of one line and aim key (meta.line, meta.aim), oldest first."""
    cur = conn.execute("SELECT * FROM turn WHERE kind='draft-question' AND json_extract(meta, '$.line')=? "
                       "AND json_extract(meta, '$.aim')=? ORDER BY seq, id", (line, aim_key))
    return [_dict(cur, r) for r in cur.fetchall()]
