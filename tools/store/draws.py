"""The draws read, one of them placed, and a placed one set aside (CODE-C-DESIGN §2; MENDS-C-DESIGN §3 M3).

- `drawn`: the questions drafted on a line, or one of them, each with the answers kept. It writes nothing. For the kinds
  that hold both records; the speaking session is refused it.
- `place`: the write op that makes a node of the AI's side of one answer of record. The rows file gives the turn's id and
  nothing else; the store copies the words. No word of the question or the answer is in the ack, the payload or a refusal:
  a refusal opens with its one word.
- `unplace`: the write op that sets such a node aside, for the ai-recorder and the terminal. The rows file gives the
  node's `rid` and a word of `REASONS`. The node is withdrawn and never deleted; `place` of the same turn puts the answer
  back, on a new node, but never one set aside as `drawn-again`: then `place` takes the newest later draw, and refuses
  every one, `draw-anew`, while there is none (`_takeable`). No id, no word of a node and no reason that was given is in a refusal."""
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
UNPLACERS = ("ai-recorder", "principal")          # by kind: others hold the side `ai` too
#: why a placed node is set aside. None says the user's word: the user withdraws a node in the terminal
AGAIN = "drawn-again"
REASONS = ("check-error", "leaked", AGAIN)
#: the note `place` puts on its edge, and by which `_placed` finds, in `change`, the write that made a node: never reworded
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

def _set_aside(conn, qsha) -> list:
    """[(the hash of the answer, the write that made the node, the reason)] of the nodes `unplace` set aside whose question
    hashes to `qsha`, but for a leaked one, whose question is never placed again. The answer is the one placed, whatever
    became of the node's words since; the write is None where the record does not tell it."""
    out = []
    for rid, question, text, extra in conn.execute(
            "SELECT n.rid, n.question, h.text, n.extra FROM node n LEFT JOIN thesis h ON h.node=n.rid AND h.ord=0"
            " WHERE n.side='ai' AND n.state='withdrawn'").fetchall():
        gone = _meta(extra).get("withdrawn")
        reason = gone.get("reason") if isinstance(gone, dict) else None
        if reason not in ("check-error", AGAIN) or not question or bound.sha_text(question.strip()) != qsha:
            continue
        made, first = conn.execute(
            "SELECT n.seq, json_extract(h.new, '$.text') FROM change n JOIN change h ON h.seq=n.seq WHERE n.tbl='node'"
            " AND n.op='ins' AND json_extract(n.new, '$.rid')=? AND h.tbl='thesis' AND h.op='ins'"
            " AND json_extract(h.new, '$.node')=? AND json_extract(h.new, '$.ord')=0 LIMIT 1",
            (rid, rid)).fetchone() or (None, None)
        if first or text:
            out.append((bound.sha_text(first or text), made, reason))
    return out


def _takeable(conn, node, qsha) -> list:
    """The ids of the answers to `qsha` drawn under `node` that `place` takes, the one of record first. It is the first
    kept, and where one of them is blind the first that is: no later question is shown the answer of one that is not. Where
    the answer placed was set aside for the check and the question drawn after that answer, any later draw is taken too.
    Once one was set aside as `drawn-again`, only the newest kept draw is, and only where it is later than every answer set
    aside; else none, until the question is drawn again."""
    rows = conn.execute(
        "SELECT id, coalesce(seq, 0), blind, output_sha, kept FROM turn WHERE kind='answer' AND question_sha=? AND node=?"
        " AND coalesce(json_extract(meta, '$.origin'), '') <> 'case' ORDER BY seq, coalesce(draw_index, 0), id",
        (qsha, node)).fetchall()
    kept = [r for r in rows if r[4]]
    gone, again = [], False                              # the turns whose answers were set aside; whether one to draw again
    for sha, made, why in _set_aside(conn, qsha):
        # of two draws of the same words, the later that was there when the node was made
        was = next((r for r in reversed(rows) if r[3] == sha and (made is None or r[1] < made)), None)
        if was and (was[4] or why == AGAIN):
            gone.append(was)
            again = again or why == AGAIN
    later = [r for r in kept if gone and r[1] > max(g[1] for g in gone)]
    later = [r for r in later if r[2]] or later
    if again:
        return [r[0] for r in later[-1:]]
    first = next((r for r in kept if r[2]), kept[0] if kept else None)
    return [first[0]] + [r[0] for r in later if r != first] if first else []


def _of_record(conn, node, qsha, parents):
    """The answer that stands on the node that holds the question, once there is one, and where its words are no draw's the
    one the packet tells; before, the one `place` takes."""
    held = _standing(conn, node, qsha) if node is not None else None
    if held is None:
        return next(iter(_takeable(conn, node, qsha)), None) if node is not None else None
    on = [held, parents.get(held)]
    text = conn.execute("SELECT text FROM thesis WHERE node=? AND ord=0", (held,)).fetchone()
    stands = conn.execute(
        "SELECT id FROM turn WHERE kind='answer' AND kept=1 AND question_sha=? AND node IN (?, ?) AND output_sha=?"
        " AND coalesce(json_extract(meta, '$.origin'), '') <> 'case' ORDER BY seq, coalesce(draw_index, 0), id LIMIT 1",
        (qsha, *on, bound.sha_text(text[0]))).fetchone() if text and text[0] else None
    return stands[0] if stands else packets.of_record(conn, qsha, on)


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
            "question_sha": qsha, "verdict": v and v["state"], "answers": answers, "unkept": unkept}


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
    """`principal drawn TURN | --line LINE [--from N]` -> {ok, questions: [{turn, line, aim, question, question_sha,
    verdict, answers: [{turn, draw_index, blind, of_record, text}], unkept}], next?, imported?, of?}. `imported`: the answers of the line that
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
    takes = _takeable(t.c, parent["rid"], qsha)
    if not takes:
        raise Refused("draw-anew: no answer kept to that question is left to be placed; draw the question again")
    if tu["id"] not in takes:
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


# ---------------------------------------------------------------- unplace

LIVE = "(n.state IS NULL OR n.state <> 'withdrawn')"


def _placed(conn, node) -> bool:
    """Whether the record tells `node` as a placed one: a kept answer turn that `place` takes (drawn here on a draft, no
    imported one) holds the node's question and its thesis 0, letter for letter, and the write that made the node made
    `place`'s edge to it, so that one made by hand of the same words is none. No field of the node is asked: `fenced` and
    `tab` can be written by hand."""
    first = conn.execute("SELECT text FROM thesis WHERE node=? AND ord=0", (node["rid"],)).fetchone()
    if first is None or not first[0] or not node["question"]:
        return False
    if conn.execute("SELECT 1 FROM change n JOIN change e ON e.seq=n.seq WHERE n.tbl='node' AND n.op='ins'"
                    " AND json_extract(n.new, '$.rid')=? AND e.tbl='edge' AND e.op='ins'"
                    " AND json_extract(e.new, '$.dst')=? AND json_extract(e.new, '$.note')=? LIMIT 1",
                    (node["rid"], node["rid"], EDGE_NOTE)).fetchone() is None:
        return False
    return any(m.get("draft") and m.get("origin") != "imported" for m in (_meta(text) for text, in conn.execute(
        "SELECT meta FROM turn WHERE kind='answer' AND kept=1 AND question_sha=? AND output_sha=?",
        (bound.sha_text(node["question"].strip()), bound.sha_text(first[0])))))


def _justified_by(value) -> list:
    """Every word under a key `justified_by`, however deep in a node's `extra`."""
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if k == "justified_by":
                out += [w for w in (v if isinstance(v, list) else [v]) if isinstance(w, str)]
            out += _justified_by(v)
        return out
    return [w for v in value for w in _justified_by(v)] if isinstance(value, list) else []


def _pointers(conn, rid):
    """The ids that the other live nodes name beside their edges: what a hinge is justified by, what a definition points
    at."""
    for extra, in conn.execute(f"SELECT n.extra FROM node n WHERE n.rid<>? AND {LIVE}", (rid,)):
        extra = _meta(extra)
        yield from _justified_by(extra)
        hinge = extra.get("hinge")
        text = hinge.get("question") if isinstance(hinge, dict) else None
        if isinstance(text, str):
            q = model.Question(id="x", tab="", body="", question="", state=IN_THREAD, kind=KIND, pressure=0,
                               fenced=bool(extra.get("fenced")), hinge=model.Hinge(question=text, thesis=""))
            yield from (h.justified_by for h in hinges.read(q) if h.justified_by)
    for body, in conn.execute("SELECT i.body FROM item i JOIN node n ON n.rid=i.node WHERE i.kind='definition'"
                              f" AND n.rid<>? AND {LIVE}", (rid,)):
        d = _meta(body)
        lent = d.get("tradition")
        yield from (w for w in (d.get("question"), lent.get("to") if isinstance(lent, dict) else None)
                    if isinstance(w, str))


def _cited(t, node, raisers) -> bool:
    """Whether anything but its raiser's one term stands on `node`. `raisers`: the live edges in. A withdrawn node's rows
    cite nothing; a case, a proposal in any state and a kept answer do whatever became of them."""
    rid, owner, c = node["rid"], node["owner"], t.c
    if len(raisers) > 1 or any((e["kind"], e["side"]) != ("term", "ai") for e in raisers):
        return True
    if c.execute(f"SELECT 1 FROM application a JOIN node n ON n.rid=a.node WHERE a.target=? AND n.rid<>? AND {LIVE}",
                 (rid, rid)).fetchone() or c.execute("SELECT 1 FROM case_node WHERE node=?", (rid,)).fetchone():
        return True
    own = bound.sha_text(node["question"].strip())
    for qsha, in c.execute("SELECT DISTINCT question_sha FROM turn WHERE kind='answer' AND kept=1 AND node=?",
                           (rid,)).fetchall():
        if qsha != own and _standing(c, rid, qsha) is None:
            return True                                  # set aside, the node would bar that answer from being placed
    named = set(_pointers(c, rid))
    named |= {w for ends in c.execute("SELECT a, b FROM proposal") for w in ends if isinstance(w, str)}
    for w in named:                                      # an id left behind by a rename still names its node
        n = core._cited_node(t, owner, w)
        if n is not None and n["rid"] == rid:
            return True
    return False


def unplace(t: core.Txn, op, actor) -> dict:
    """The op `{"op": "unplace", "rid": N, "reason": WORD}`, inside the caller's write -> {rid, unplaced: true}."""
    rid = op.get("rid")
    if set(op) != {"op", "rid", "reason"} or not isinstance(rid, int) or isinstance(rid, bool) or not 0 <= rid < 2 ** 63:
        raise Refused("unplace takes the number of one node, `rid`, and a `reason`, and no other field")
    if actor is None or actor.kind not in UNPLACERS:
        raise Refused(f"kind {actor.kind if actor else None!r} may not unplace (only {', '.join(UNPLACERS)})")
    if op["reason"] not in REASONS:
        raise Refused(f"reason: one of {', '.join(REASONS)}, and no other word")
    n = t.row("node", {"rid": rid})
    if n is None or n["side"] != "ai":
        raise Refused("no-node: no node of the AI's side has that number")
    if not _placed(t.c, n):
        raise Refused("not-placed: that node was not made by `place`, or its words were changed since")
    if n["state"] == "withdrawn":
        raise Refused("withdrawn: that node is withdrawn already")
    v = bound.verdict_of(t.c, bound.sha_text(n["question"].strip()))
    if op["reason"] == "leaked" and (v is None or v["state"] != "leak"):
        raise Refused("not-leaked: the question of that node is not marked leak")
    if t.c.execute(f"SELECT 1 FROM edge e JOIN node n ON n.rid=e.dst WHERE e.src=? AND {LIVE}", (rid,)).fetchone():
        raise Refused("raises: that node has an edge to a node that stands; that one goes first")
    raisers = [dict(zip(("src", "thesis", "kind", "relation", "ord", "side"), r)) for r in t.c.execute(
        f"SELECT e.src, e.thesis, e.kind, e.relation, e.ord, n.side FROM edge e JOIN node n ON n.rid=e.src"
        f" WHERE e.dst=? AND {LIVE}", (rid,))]
    if _cited(t, n, raisers):
        raise Refused("cited: something besides its raiser's term stands on that node")
    for e in raisers:
        _drop_term(t, rid, e)
    # A withdrawn raiser's term goes too, or its withdrawal undone would leave it leading to a withdrawn node. Its row is
    # left alone: touched, that undo would be refused.
    for src, th, rel in t.c.execute("SELECT e.src, e.thesis, e.relation FROM edge e JOIN node n ON n.rid=e.src WHERE"
                                    " e.dst=? AND e.kind='term' AND n.side='ai' AND n.state='withdrawn'", (rid,)).fetchall():
        t.drop("edge", {"src": src, "thesis": th, "kind": "term", "dst": rid, "relation": rel})
    extra = _meta(n["extra"])                            # as core.py `_op_withdraw_node`
    extra["withdrawn"] = {"reason": op["reason"], "from": n["state"]}
    t.put("node", {"owner": n["owner"], "id": n["id"]}, {"state": "withdrawn", "extra": extra, "seq": t.seq})
    t.touched.add((n["owner"], n["id"]))
    return {"rid": rid, "unplaced": True}


def _drop_term(t, rid, e):
    """The raiser's term out, with what stood beside its columns, as core.py `_op_unedge`."""
    src = t.row("node", {"rid": e["src"]})
    at = (e["src"], e["thesis"], "term", e["ord"])
    first = t.c.execute("SELECT dst, relation FROM edge WHERE src=? AND thesis=? AND kind=? AND ord=? ORDER BY rowid",
                        at).fetchone()                   # of two at one ord the fields are the first's
    t.drop("edge", {"src": e["src"], "thesis": e["thesis"], "kind": "term", "dst": rid, "relation": e["relation"]})
    if first == (rid, e["relation"]):
        core._drop_fields(t, src, *at[1:])
    t.touch(src["owner"], src["id"])
