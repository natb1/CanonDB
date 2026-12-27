"""The draws read, and one of them placed (CODE-C-DESIGN §2).

- `drawn`: the questions drafted on a line, or one of them, each with the answers kept. It writes nothing. For the kinds
  that hold both records; the speaking session is refused it.
- `place`: the write op that makes a node of the AI's side of one answer of record. The rows file gives the turn's id and
  nothing else; the store copies the words. No word of the question or the answer is in the ack, the payload or a refusal:
  a refusal opens with its one word."""
from __future__ import annotations

import json
import re
import uuid

from hypo import hinges, model, record, spec

from . import bound, checkcmd, core, packets, roles, transfer
from .clean import clean_turn
from .roles import Refused

PAGE_BYTES = 25000                                # of what is printed; one answer longer than this stands alone
ROUND = re.compile(r"r?([1-9][0-9]*)")
SENTENCE = re.compile(r"(?<=[.!?])\s+")
KIND = "definitional"
IN_THREAD = hinges.IN_THREAD
EDGE_NOTE = "The anchor and the title were set by the store when the answer was placed; no reader chose the sentence."


def _meta(text) -> dict:
    try:
        m = json.loads(text or "{}")
    except ValueError:
        return {}
    return m if isinstance(m, dict) else {}


def _standing(conn, node, qsha):
    """The rid of the AI node, not withdrawn, whose question hashes to `qsha`: `node` itself or a child of it. Or None."""
    for rid, q in conn.execute(
            "SELECT n.rid, n.question FROM node n WHERE n.side='ai' AND (n.state IS NULL OR n.state <> 'withdrawn')"
            " AND (n.rid=? OR EXISTS (SELECT 1 FROM edge e WHERE e.src=? AND e.dst=n.rid AND e.kind='term'))"
            " ORDER BY n.rid<>?, n.rid", (node, node, node)):
        if q and bound.sha_text(q.strip()) == qsha:
            return rid
    return None


# ---------------------------------------------------------------- drawn

def _of_record(conn, node, qsha, parents):
    """As the packet tells it: on the node that holds the question and its parent, once there is one; before, on `node`."""
    held = _standing(conn, node, qsha) if node is not None else None
    return packets.of_record(conn, qsha, [node] if held is None else [held, parents.get(held)])


def _question(conn, draft, parents) -> dict:
    tid, qsha, meta = draft
    m = _meta(meta)
    v = bound.verdict_of(conn, qsha)
    answers, unkept, record = [], 0, {}
    for aid, node, kept, index, out, blind in conn.execute(
            "SELECT id, node, kept, draw_index, output_sha, blind FROM turn WHERE kind='answer'"
            " AND json_extract(meta, '$.draft')=? ORDER BY seq, coalesce(draw_index, 0), id", (tid,)):
        if not kept:
            unkept += 1
            continue
        if node not in record:
            record[node] = _of_record(conn, node, qsha, parents)
        answers.append({"turn": aid, "draw_index": index, "blind": blind, "of_record": aid == record[node],
                        "text": bound.get_text(conn, out)})
    return {"turn": tid, "line": m.get("line"), "aim": m.get("aim"), "question": bound.get_text(conn, qsha),
            "verdict": v and v["state"], "answers": answers, "unkept": unkept}


def _size(out) -> int:
    """The bytes cli.py prints for `out`."""
    return len((json.dumps(out, sort_keys=True, default=str) + "\n").encode("utf-8"))


def _page(out, start) -> dict:
    """`out` from its answer `start`, cut at a whole answer once it passes PAGE_BYTES. A question with no answer kept counts
    as one, so that it too is given once. A question cut in two is named again on the next page."""
    units = [(q, a) for q in out["questions"] for a in (q["answers"] or [None])]
    if start > max(len(units), 1):
        raise Refused(f"--from {start}: there are {len(units)}")
    page = {**out, "questions": []}
    last = None
    for n, (q, a) in enumerate(units[start - 1:], start):
        if q is not last:
            page["questions"].append({**q, "answers": []})
        if a is not None:
            page["questions"][-1]["answers"].append(a)
        # `next` is counted too: it is printed if the one after this does not fit
        if n > start and _size({**page, "next": n + 1}) > PAGE_BYTES:
            if q is not last:
                page["questions"].pop()
            else:
                page["questions"][-1]["answers"].pop()
            page["next"] = n
            break
        last = q
    return page


def drawn(actor, turn=None, line=None, start=1, home=None) -> dict:
    """`principal drawn TURN | --line LINE [--from N]` -> {ok, questions: [{turn, line, aim, question, verdict, answers:
    [{turn, draw_index, blind, of_record, text}], unkept}], next?, imported?, of?}. `imported`: the answers of the line that
    the first import brought, which have no draft here and are not shown. `of`: the store is behind; it is counted in a page."""
    roles.require_command(actor, "drawn")
    if (turn is None) == (line is None):
        raise roles.Usage("drawn TURN | --line LINE [--from N]")
    if not isinstance(start, int) or isinstance(start, bool) or start < 1:
        raise roles.Usage("--from is a whole number from 1")
    conn = core.open_store(home, "ro")
    try:
        conn.execute("BEGIN")                     # one state of the store for the whole answer
        what = "SELECT id, output_sha, meta FROM turn WHERE kind='draft-question' AND "
        out = {"ok": True, "questions": []}
        if not record.at_store(home):
            out["of"] = checkcmd.BEHIND
        if turn is not None:
            drafts = conn.execute(what + "id=?", (turn,)).fetchall()
            if not drafts:
                raise Refused("no draft-question turn of that id (the whole id)")
        else:
            if not conn.execute("SELECT 1 FROM line WHERE owner=? AND id=?", (core.DEFAULT_OWNER, line)).fetchone():
                raise Refused("no line of that id (the whole id)")
            drafts = conn.execute(what + "json_extract(meta, '$.line')=? ORDER BY seq, id", (line,)).fetchall()
            n = conn.execute("SELECT count(*) FROM turn WHERE kind='answer' AND json_extract(meta, '$.draft') IS NULL"
                             " AND json_extract(meta, '$.line')=?", (line,)).fetchone()[0]
            if n:
                out["imported"] = n
        parents = {rid: parent for rid, parent, _q in packets._ai_nodes(conn)}
        out["questions"] = [_question(conn, d, parents) for d in drafts]
        return _page(out, start)
    finally:
        conn.close()


# ---------------------------------------------------------------- place

def _number(t, line, draft) -> int:
    """The round's number on its line (`r3`: 3)."""
    for (rid,) in t.c.execute("SELECT id FROM line_round WHERE owner=? AND line=? AND turn=? ORDER BY seq, id",
                              (core.DEFAULT_OWNER, line, draft)):
        m = ROUND.fullmatch(rid)
        if m:
            return int(m[1])
    raise Refused("no-round: the draft of that answer stands on no numbered round of its line")


def _carried(question, answer):
    """Refused where a packet would refuse the words: placed, they would stop every draw after."""
    for text in (question, answer):
        try:
            clean_turn.expands(text, "the text")
            bad = packets.forged(text)
        except clean_turn.Refusal:
            bad = True
        if bad:
            raise Refused("not-carried: the question or the answer holds a mark no packet carries; "
                          "word the question anew and draw again")


def _hinge(question, answer, line, n, parent, by) -> dict:
    """The hinge as the import keeps one on a node held word for word. What `hinges` cannot take, or would read back
    otherwise, is refused without its own message, which quotes the answer."""
    try:
        made = hinges.place(question, answer, line, n, parent, by)
        held = {**made["hinge"], "question": made["hinge"]["question"] or hinges.NOTHING_HELD}
        q = model.Question(id="x", tab="", body="", question=question, state=IN_THREAD, kind=KIND, pressure=0,
                           fenced=True, hinge=model.Hinge(**held))
        same = [h.came_in_by for h in hinges.read(q)] == [made["came_in_by"]] * len(made["hinges"])
    except hinges.Refused:
        same = False
    if not same:
        raise Refused("no-hinge: the answer does not give what it presupposes in the form it is asked for; "
                      "word the question anew and draw again")
    return held


def _anchor(t, parent, question, title, dst):
    """The sentence of the parent's answer that the edge stands on, as the column holds it, or None where the parent has no
    answer: the first at which check.py finds nothing wrong, else the first. No reader chose it, and the edge's note says so."""
    dec = transfer.dec
    theses = {o: model.Thesis(title=str(o), text=text if isinstance(text := dec(raw), str) else raw or "")
              for o, raw in t.c.execute("SELECT ord, text FROM thesis WHERE node=? ORDER BY ord", (parent["rid"],))}
    if 0 not in theses or not theses[0].text.strip():
        return None
    for o, kind, name, to, anchor, note, counter in t.c.execute(
            "SELECT e.thesis, e.kind, e.title, d.id, e.anchor, e.note, e.counter FROM edge e JOIN node d ON d.rid=e.dst"
            " WHERE e.src=? AND e.dst<>?", (parent["rid"], dst["rid"])):
        if o not in theses:
            continue
        if kind == "tradition":
            theses[o].traditions.append(model.TraditionEdge(to=to, relation="", note=note or "", counter=counter or ""))
        else:
            kept = dec(anchor)
            of = theses[o].terms if kind == "term" else theses[o].mentions
            of.append((model.Term if kind == "term" else model.Mention)(
                title=name or to, to=to, anchors=[a for a in kept if isinstance(a, str)] if isinstance(kept, list) else []))
    edge = model.Term(title=title, to=dst["id"], anchors=[])

    def node(nid, words, answers):
        return model.Question(id=nid, tab=nid, body=nid, question=words, state=IN_THREAD, kind=KIND, pressure=0,
                              theses=answers)
    graph = model.Graph(artifact="", questions=[node(parent["id"], "", list(theses.values())),
                                                node(dst["id"], question, [])])

    def faults():
        return sum(1 for f in (spec.anchor_substring, spec.anchor_unique, spec.anchor_grain, spec.no_restatement)
                   for _ in f(graph))
    before = faults()
    theses[0].terms.append(edge)
    rows = [r.strip() for r in theses[0].text.splitlines() if r.strip()]
    tries = [s for r in rows for s in SENTENCE.split(r)] + rows
    for s in tries:
        edge.anchors[:] = [s]
        if faults() == before:
            return [s]
    return [tries[0]]


def _new_id(t, owner) -> str:
    while True:
        nid = "ai-" + uuid.uuid4().hex[:12]
        if t.node(owner, nid) is None and t.row("alias", {"owner": owner, "old": nid}) is None:
            return nid


def place(t: core.Txn, op, actor) -> dict:
    """The op `{"op": "place", "turn": ID}`, inside the caller's write -> {rid, question_sha, thesis_sha, turn}."""
    roles.require_write(actor, "ai")
    if set(op) != {"op", "turn"} or not isinstance(op["turn"], str) or not op["turn"]:
        raise Refused("place takes the id of one answer turn, `turn`, and no other field")
    tu = t.row("turn", {"id": op["turn"]})
    if tu is None or tu["kind"] != "answer":
        raise Refused("no-turn: that is the id of no answer turn (the whole id)")
    m, qsha = _meta(tu["meta"]), tu["question_sha"]
    if m.get("origin") == "imported" or not m.get("draft"):
        raise Refused("imported: that answer was drawn before this store, on no draft of its own; draw the question again")
    v = bound.verdict_of(t.c, qsha)
    if v is None or v["state"] not in bound.PUTTABLE:
        if v is not None and v["state"] == "leak":
            raise Refused("leaked: the question of that answer is marked leak")
        raise Refused("not-put: the question of that answer is neither clear nor approved")
    parent = t.row("node", {"rid": tu["node"]}) if tu["node"] is not None else None
    if parent is None:
        raise Refused("no-parent: the question was drawn under no node of the AI's; draw it under one")
    if parent["side"] != "ai":
        raise Refused("parent-side: the question was drawn under a node that is not of the AI's side")
    if parent["state"] == "withdrawn":
        raise Refused("no-parent: the node the question was drawn under is withdrawn; draw it under one that stands")
    if _standing(t.c, parent["rid"], qsha) is not None:
        raise Refused("placed: a node of the AI's holds that question already, there or directly below")
    if packets.of_record(t.c, qsha, [parent["rid"]]) != tu["id"]:
        raise Refused("not-of-record: another draw of that question is the answer of record")
    question, answer = bound.get_text(t.c, qsha), bound.get_text(t.c, tu["output_sha"])
    if question is None or answer is None:
        raise Refused("words-gone: the words of that question or answer are not kept")
    _carried(question, answer)
    line = m.get("line")
    n = _number(t, line, m["draft"])
    hinge = _hinge(question, answer, line, n, parent["id"], m.get("model"))
    return {"turn": tu["id"], "question_sha": qsha, **_make(t, parent, question, answer, hinges.headline(line, n), hinge)}


def _make(t, parent, question, answer, title, hinge) -> dict:
    """The node, its thesis 0 and the edge from its raiser. The columns are the import's of a tab of the AI's held word for
    word; `tab` and `body`, which the graph file must have and no two nodes may share, are the node's own id."""
    owner, nid = parent["owner"], _new_id(t, parent["owner"])
    key = {"owner": owner, "id": nid}
    t.put("node", key, {
        "side": "ai", "question": question, "kind": KIND, "state": IN_THREAD, "answerer": model.ANSWERERS[0],
        "pressure": transfer.enc(0), "project": parent["project"], "party": parent["party"], "body": nid,
        "ord": core._next_ord(t, "node", {"owner": owner}), "extra": {"fenced": True, "hinge": hinge, "tab": nid},
        "root": 0, "seq": t.seq})
    t.touched.add((owner, nid))
    node = t.node(owner, nid)
    where = {"node": node["rid"], "ord": 0}
    t.put("thesis", where, {"title": title, "text": answer, "state": IN_THREAD, "assent": "none", "side": "ai"})
    anchor = _anchor(t, parent, question, title, node)
    t.put("edge", {"src": parent["rid"], "thesis": 0, "kind": "term", "dst": node["rid"], "relation": ""},
          {"ord": core._next_ord(t, "edge", {"src": parent["rid"], "thesis": 0}), "title": title,
           "anchor": None if anchor is None else transfer.enc(anchor), "note": EDGE_NOTE})
    t.touch(owner, parent["id"])
    return {"rid": node["rid"], "thesis_sha": bound.sha_text(t.row("thesis", where)["text"])}
