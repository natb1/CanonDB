"""The turn commands (PRIMING §3 bound question, §4 the questioner, §4a triage, the prior; DESIGN §4, §9; CONTRACT
wave 2 "ask.py"): draft-question (and --dictated), answer, draw, seal-turn.

Every model run comes before `core.attempt`; each `apply` re-checks the binding (the verdict, inheritance, the
redraft) inside the transaction. Nothing here prints or returns a question's, an answer's or a seal's words: callers
get ids and shas. A refusal is roles.Refused (exit 4) and names why; a clean run's fault is CleanFail (exit 5)."""
from __future__ import annotations

import hashlib
import json
import uuid

from . import bound, clean, core, packets, triage
from .clean import clean_turn
from .roles import CleanFail, Refused, Stale, require_command

QUESTIONER = "questioner"
ANSWERER = "answerer"
PRIOR = "prior"
READER = "reader"
#: the key of `node.extra` that marks a thesis dictated as a question for a line
DICTATED = "dictated"
NO_QUESTION = "NO QUESTION"
NO_QUESTION_PARTICULARS = "NO QUESTION PARTICULARS"
MAX_DRAWS = 9
PUTTABLE = ("clear", "approved")
#: the fixed first line of the questioner's prompt, so that no prompt opens with a row's words
Q_OPENING = ("This is one clean turn. Below is your packet: the user's rows, each line marked [user], then the "
             "answerer's own record, each line marked [ai]; then the aim of the one question you write.")
Q_AIM = "<<< the aim >>>"
SIGNAL = "Draw from the answer that opens: %s"


# ---------------------------------------------------------------- small reads

def _ro(home):
    return core.open_store(home, "ro")


def _line_exists(conn, line):
    if not isinstance(line, str) or not line:
        raise Refused("name the line by its whole id")
    r = conn.execute("SELECT 1 FROM line WHERE owner=? AND id=?", (core.DEFAULT_OWNER, line)).fetchone()
    if r is None:
        raise Refused(f"no line {line!r} (the whole id)")


def _meta(turn) -> dict:
    try:
        m = json.loads(turn.get("meta") or "{}")
    except ValueError:
        return {}
    return m if isinstance(m, dict) else {}


def _user_key(conn, a) -> str:
    """The aim's user rows as the redraft rule counts them (JUDGE S0-2 R1): its user-side rids, sorted, whatever the
    line, word, pairing or topic; a case aim, its case. '' when the aim has no user rid (then line and aim key)."""
    if a.case:
        return f"case:{a.case}"
    rids = sorted({r for r in packets._aim_rids(a)
                   if (n := packets._node(conn, r)) is not None and n[2] in packets.USER_SIDES})
    return "rids:" + ",".join(map(str, rids)) if rids else ""


def _redraft(conn, line, a):
    """The redraft rule (§4a, R10): on one aim's user rows (any line), after a non-clear verdict one more draft; a
    third while none is clear or approved is refused. An aim with no user rid counts on its line and aim key.
    Returns the class of the last non-clear draft (for the prompt) or None."""
    key = _user_key(conn, a)
    drafts = bound.drafts_by_user(conn, key) if key else bound.drafts_on(conn, line, a.key)
    where = f"the user rows {key}" if key else f"line {line} and aim {a.key}"
    states = []
    for d in drafts:
        v = bound.verdict_of(conn, d["output_sha"]) or {}
        states.append((v.get("state"), v.get("class")))
    if not states or any(s in PUTTABLE for s, _c in states):
        return None
    if len(drafts) >= 2:
        raise Refused(f"the redraft is spent: {len(drafts)} drafts on {where}, none clear or approved; the last "
                      f"stays with the user")
    return states[-1][1] or "unknown"


def _next_round(t, line) -> str:
    ids = {r[0] for r in t.c.execute("SELECT id FROM line_round WHERE owner=? AND line=?",
                                     (core.DEFAULT_OWNER, line))}
    n = len(ids) + 1
    while f"r{n}" in ids:
        n += 1
    return f"r{n}"


def _put_round(t, line, state, turn, aim_key) -> str:
    rid = _next_round(t, line)
    t.put("line_round", {"owner": core.DEFAULT_OWNER, "line": line, "id": rid},
          {"state": state, "turn": turn, "body": {"aim": aim_key}, "seq": t.seq})
    return rid


def _payload(**kw) -> bytes:
    """An attempt's payload names ids and shas only: never a question, an answer or a seal's words."""
    return json.dumps(kw, sort_keys=True).encode()


def _clean_text(text, what) -> str:
    try:
        clean_turn.expands(text, what)
    except clean_turn.Refusal as e:
        raise CleanFail(str(e))
    return text


# ---------------------------------------------------------------- draft-question

def _dictated_mark(conn, r, line) -> bool:
    """Whether the thesis `r` carries the mark the recorder writes on a row dictated as a question for `line`
    (PRIMING §4 Origins): its node's `extra` holds {"dictated": {"<ord>": "<line id>"}}, the thesis's ord to the one
    line it was asked for. A write to a user node alone sets it, so no kind that writes the AI's side or the rounds
    only can. Any other user-voice row would reach the answerer untriaged (JUDGE S0-2 B1): it is refused."""
    x = conn.execute("SELECT extra FROM node WHERE rid=?", (r["rid"],)).fetchone()
    extra = json.loads(x[0]) if x else {}
    marks = extra.get(DICTATED) if isinstance(extra, dict) else None
    return isinstance(marks, dict) and isinstance(line, str) and marks.get(str(r["ord"])) == line


def _dictated_words(conn, row, line) -> str:
    r = bound.resolve_row(conn, row)
    if r["form"] != "thesis":
        raise Refused(f"--dictated names the user's own thesis (thesis:RID:ORD), not {row!r}")
    if not _dictated_mark(conn, r, line):
        raise Refused(f"{row} is not marked as a question dictated for line {line}: its node's extra holds no "
                      f"{DICTATED} entry of that ord and line, and --dictated takes no other row")
    t = conn.execute("SELECT text FROM thesis WHERE node=? AND ord=?", (r["rid"], r["ord"])).fetchone()
    text = packets._clean(t[0] if t else "", row)
    if not text:
        raise Refused(f"{row} holds no words")
    return text


def draft_question(actor, line, aim, dictated=None, runner=None, home=None) -> dict:
    """`principal draft-question LINE AIM [--dictated ROW]` -> {ok, turn, question_sha, verdict, class, origin,
    round}; on the questioner's NO QUESTION -> {ok, question: None, report}."""
    require_command(actor, "dictated" if dictated is not None else "draft-question")
    conn = _ro(home)
    judged = None
    try:
        _line_exists(conn, line)
        a = packets.parse_aim(conn, aim)
        _stands(conn, _under(conn, a))
        if dictated is not None:
            question = _dictated_words(conn, dictated, line)
            origin, rows, judged, got, packet_sha, earlier = "dictated", [], None, None, None, None
        else:
            earlier = _redraft(conn, line, a)
            rows = packets.row_list(conn, a)
            qp = packets.questioner_packet(conn, a, rows)
            prompt = "%s\n\n%s\n%s\n%s\n" % (Q_OPENING, qp.text.rstrip("\n"), Q_AIM, a.key)
            if earlier:
                prompt += ("An earlier draft of this aim was held, class %s. Word the question anew, with nothing "
                           "of that class in it.\n" % earlier)
            conn.close()
            conn = None
            got = clean.run_clean(QUESTIONER, prompt, runner)
            out = got["answer"].strip()
            last = out.splitlines()[-1].strip() if out.splitlines() else ""
            if last in (NO_QUESTION, NO_QUESTION_PARTICULARS):
                return _no_question(actor, line, a, home,
                                    why="particulars" if last == NO_QUESTION_PARTICULARS else "answer")
            question = _clean_text(out, "the question")
            origin, packet_sha = a.origin, qp.sha
            conn = _ro(home)
        sha = bound.sha_text(question)
        v = bound.verdict_of(conn, sha)
        if dictated is None and v is None:
            judged = triage.judge(conn, question, origin, [r for r in rows if r["side"] == "user"], runner,
                                  unreadable=bool(a.unreadable), topic=a.topic)
    finally:
        if conn is not None:
            conn.close()

    res: dict = {}

    def apply(t):
        _line_exists(t.c, line)
        _stands(t.c, _under(t.c, a))
        if dictated is None:
            _redraft(t.c, line, a)
        else:
            _dictated_words(t.c, dictated, line)      # the row still names the user's words
        bound.put_text(t, question)
        meta = {"origin": origin, "line": line, "aim": a.key, "user_key": _user_key(t.c, a),
                "rows": [r["row"] for r in rows],
                "spec": got and got["spec_sha"], "model": got and got["model"], "packet_sha": packet_sha}
        if dictated is not None:
            meta["dictated"] = dictated
        did = bound.insert_turn(t, kind="draft-question", node=None, question_sha=sha, packet=[], output_sha=sha,
                                meta=meta, session=actor.session)
        old = bound.verdict_of(t.c, sha)
        triaged = None
        if old is not None:
            state, cls = old["state"], old["class"]           # held moves by the verdict-word only (§4a)
        elif dictated is not None:
            bound.new_verdict(t, sha, "approved", origin="dictated", by_row=dictated)
            state, cls = "approved", None
        else:
            triaged = triage.record(t, did, sha, judged, origin, actor.session, question)
            state, cls = triaged["verdict"], triaged["class"]
        rnd = _put_round(t, line, state, did, a.key)
        res.update(turn=did, question_sha=sha, verdict=state, **{"class": cls}, origin=origin, round=rnd,
                   inherited=old is not None, reports=(triaged or {}).get("reports", []))

    ack = core.attempt("draft-question", actor, _payload(**{"draft-question": line, "aim": a.key,
                                                            "question_sha": sha, "dictated": dictated}),
                       apply, home=home)
    return {"ok": True, **res, "seq": ack["seq"]}


def _no_question(actor, line, a, home, why="answer") -> dict:
    """The questioner could not word a question without the user's answer (`why` answer: rule 5's action, an
    attenuation candidate), or generally without its particulars (`why` particulars, item 40: reported and left out,
    never an attenuation candidate by default; build4 F4): a report row, no turn (R12)."""
    res = {}

    def apply(t):
        n = 1 + max([int(r[0].rsplit("-", 1)[1]) for r in t.c.execute(
            "SELECT id FROM owed WHERE id LIKE 'report-noquestion-%'") if r[0].rsplit("-", 1)[1].isdigit()] or [0])
        oid = f"report-noquestion-{n}"
        t.put("owed", {"id": oid}, {"kind": "report", "opened": core.now(), "text": json.dumps(
            {"kind": "noquestion", "line": line, "aim": a.key, "origin": a.origin, "session": actor.session,
             "why": why},
            sort_keys=True)})
        res["report"] = oid

    ack = core.attempt("draft-question", actor, _payload(**{"draft-question": line, "aim": a.key,
                                                            "no_question": True}), apply, home=home)
    return {"ok": True, "question": None, "report": res["report"], "seq": ack["seq"]}


# ---------------------------------------------------------------- answer and draw

def _under(conn, a):
    """The rid of the node an answer to a question of aim `a` hangs on: the parent of a new one, else the aim's first
    node of the AI's side. None where there is none."""
    if a.parent is not None:
        return a.parent
    for r in a.rids:
        s = conn.execute("SELECT side FROM node WHERE rid=?", (r,)).fetchone()
        if s and s[0] == "ai":
            return r
    return None


def _stands(conn, node) -> None:
    """Refused where `node` is withdrawn: `place` would refuse the answer by the same word."""
    if node is None:
        return
    r = conn.execute("SELECT state FROM node WHERE rid=?", (node,)).fetchone()
    if r and r[0] == "withdrawn":
        raise Refused("no-parent: the node the question is drawn under is withdrawn; draw it under one that stands")


def _bound(conn, draft_id) -> tuple:
    """require_put, an origin the answer may take (not `case`: B10), and a node that stands. Returns (put, aim, meta,
    node)."""
    p = bound.require_put(conn, draft_id)
    m = _meta(p["turn"])
    if m.get("origin") == "case" or p["verdict"].get("origin") == "case":
        raise Refused("the case draw is built after its trial (B10); a case's question goes to seal-turn prior")
    if not m.get("aim"):
        raise Refused(f"turn {draft_id} names no aim")
    a = packets.parse_aim(conn, m["aim"])
    if a.origin == "case":                            # a dictated question on a case aim is the case draw too
        raise Refused("the case draw is built after its trial (B10); a case's question goes to seal-turn prior")
    node = _under(conn, a)
    _stands(conn, node)
    return p, a, m, node


def _packet_seq(conn) -> int:
    return conn.execute("SELECT coalesce(max(seq), 0) FROM txn").fetchone()[0]


def _max_index(c, sha, node) -> int:
    return c.execute("SELECT coalesce(max(draw_index), 0) FROM turn WHERE kind='answer' AND question_sha=? "
                     "AND node IS ?", (sha, node)).fetchone()[0]


def _answer_turns(t, draft_id, sha, node, b, pseq, m, kept, session, start=None) -> list:
    """Inside apply: the binding again, the node still standing, no leak since the packet was read, then one answer turn
    per kept draw."""
    bound.require_put(t.c, draft_id)
    _stands(t.c, node)
    if t.c.execute("SELECT 1 FROM verdict WHERE state='leak' AND seq>? LIMIT 1", (pseq,)).fetchone():
        raise Stale("a question was marked leak while the answer was drawn; draw again")
    base = _max_index(t.c, sha, node) if start is None else start
    out = []
    for i, got in kept:
        osha = bound.put_text(t, got["answer"])
        meta = {"origin": m.get("origin"), "draft": draft_id, "line": m.get("line"), "aim": m.get("aim"),
                "spec": got["spec_sha"], "model": got["model"], "packet_sha": b.sha}
        if got.get("signal"):
            meta["signal"] = got["signal"]
        tid = bound.insert_turn(t, kind="answer", node=node, question_sha=sha, packet=list(b.ids),
                                output_sha=osha, draw_index=base + i, meta=meta, packet_seq=pseq, session=session)
        blind = t.c.execute("SELECT blind FROM turn WHERE id=?", (tid,)).fetchone()[0]
        out.append({"id": tid, "draw_index": base + i, "output_sha": osha, "blind": blind})
    return out


def _run_answerer(prompt, runner) -> dict:
    got = clean.run_clean(ANSWERER, prompt, runner)
    text = got["answer"].strip()
    if not text:
        raise CleanFail("the answerer's reply is empty")
    return {**got, "answer": text}


def answer(actor, draft_id, draws=3, runner=None, home=None) -> dict:
    """`principal answer TURN [--draws N]` -> {ok, turns:[{id, draw_index, output_sha, blind}], refused_draws}."""
    require_command(actor, "answer")
    if not isinstance(draws, int) or isinstance(draws, bool) or not 1 <= draws <= MAX_DRAWS:
        raise Refused(f"--draws is a whole number from 1 to {MAX_DRAWS}")
    conn = _ro(home)
    try:
        p, a, m, node = _bound(conn, draft_id)
        sha, question = p["turn"]["output_sha"], p["text"]
        b = packets.answerer_packet(conn, a, question)
        pseq = _packet_seq(conn)
    finally:
        conn.close()
    prompt = clean_turn.answer_prompt(b.text, question)
    kept, refused = [], []
    for i in range(1, draws + 1):
        try:
            kept.append((i, _run_answerer(prompt, runner)))
        except CleanFail as e:
            refused.append({"index": i, "why": str(e)[:200]})
    if not kept:
        raise CleanFail("no draw kept of %d: %s" % (draws, refused[0]["why"]))
    res = {}

    def apply(t):
        res["turns"] = _answer_turns(t, draft_id, sha, node, b, pseq, m, kept, actor.session)

    ack = core.attempt("answer", actor, _payload(answer=draft_id, question_sha=sha, packet_sha=b.sha,
                                                 outputs=[bound.sha_text(g["answer"]) for _i, g in kept]),
                       apply, home=home)
    return {"ok": True, "turns": res["turns"], "refused_draws": len(refused), "seq": ack["seq"]}


def draw(actor, draft_id, from_words=None, runner=None, home=None) -> dict:
    """`principal draw TURN [--from WORDS]`: one more answer turn, draw_index max + 1, the verdict still approved or
    clear at the draw (P5 F7). --from: the opening of exactly one answer shown in the packet, four words or more."""
    require_command(actor, "draw")
    conn = _ro(home)
    try:
        p, a, m, node = _bound(conn, draft_id)
        sha, question = p["turn"]["output_sha"], p["text"]
        b = packets.answerer_packet(conn, a, question)
        pseq = _packet_seq(conn)
        signal = None
        if from_words is not None:
            shown = [bound.get_text(conn, r[0]) or "" for r in (
                conn.execute("SELECT output_sha FROM turn WHERE id=?", (tid,)).fetchone() for tid in b.ids) if r]
            try:
                clean_turn.expands(from_words, "the redraw signal")
                signal = clean_turn.opening_of(shown, from_words)
            except clean_turn.Refusal as e:
                raise Refused(str(e))
    finally:
        conn.close()
    if signal:
        prompt = "%s\n\n%s\n%s\n%s\n%s\n" % (clean_turn.OPENING, b.text.rstrip("\n"), SIGNAL % signal,
                                             clean_turn.NOW, question)
    else:
        prompt = clean_turn.answer_prompt(b.text, question)
    got = _run_answerer(prompt, runner)
    if signal:
        got["signal"] = signal
    res = {}

    def apply(t):
        res["turns"] = _answer_turns(t, draft_id, sha, node, b, pseq, m, [(1, got)], actor.session)

    ack = core.attempt("answer", actor, _payload(draw=draft_id, question_sha=sha, packet_sha=b.sha,
                                                 output=bound.sha_text(got["answer"])), apply, home=home)
    t0 = res["turns"][0]
    return {"ok": True, "turn": t0["id"], "draw_index": t0["draw_index"], "output_sha": t0["output_sha"],
            "blind": t0["blind"], "seq": ack["seq"]}


# ---------------------------------------------------------------- seal-turn prior

def _prior_question(conn, question_turn) -> dict:
    if not isinstance(question_turn, str) or not question_turn:
        raise Refused("--question names a draft-question turn by its whole id")
    p = bound.require_put(conn, question_turn)
    m = _meta(p["turn"])
    if m.get("origin") != "case":
        raise Refused(f"turn {question_turn} is of origin {m.get('origin')!r}; a prior is drawn on a case's "
                      f"triaged question only")
    return p


def seal_turn(actor, spec, question_turn, packet=None, runner=None, home=None, anchor=None) -> dict:
    """`principal seal-turn prior --question TURN` -> {ok, seal, sha256, turn}. The prior answers the question alone
    and its words go straight into `seal`, unread. `principal seal-turn reader --question FILE --packet view|walk|
    whole [--anchor ID]`: `question_turn` is then the question's words (the CLI reads the file); see _seal_reader."""
    if spec == READER:
        return _seal_reader(actor, question_turn, packet, anchor, runner, home)
    require_command(actor, "seal-turn")
    if anchor is not None:
        raise Refused("a prior has no anchor: it answers the question alone")
    if spec != PRIOR:
        raise Refused(f"seal-turn takes spec prior, not {spec!r}")
    if packet is not None:
        raise Refused("a prior has no packet: it answers the question alone")
    conn = _ro(home)
    try:
        p = _prior_question(conn, question_turn)
    finally:
        conn.close()
    qsha = p["turn"]["output_sha"]
    got = clean.run_clean(PRIOR, p["text"], runner)
    body = got["answer"].strip()
    if not body:
        raise CleanFail("the prior's reply is empty")
    ssha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    res = {}

    def apply(t):
        _prior_question(t.c, question_turn)
        sid = "s" + uuid.uuid4().hex[:12]
        t.put("seal", {"id": sid}, {"body": body, "sha256": ssha, "sealed_at": core.now()})
        tid = bound.insert_turn(t, kind="seal", node=None, question_sha=qsha, packet=[], output_sha=ssha,
                                meta={"origin": "case", "spec": got["spec_sha"], "model": got["model"],
                                      "draft": question_turn, "seal": sid, "kind": PRIOR}, session=actor.session)
        res.update(seal=sid, turn=tid)

    ack = core.attempt("seal", actor, _payload(**{"seal-turn": PRIOR, "question": question_turn,
                                                  "question_sha": qsha, "sha256": ssha}),
                       apply, sealed=True, home=home)
    return {"ok": True, "seal": res["seal"], "sha256": ssha, "turn": res["turn"], "seq": ack["seq"]}


# ---------------------------------------------------------------- seal-turn reader (wave 3, U)

READER_QUESTION_MAX = 2000
#: the reader's prompt: a fixed opening (no prompt opens with a row's words), the packet, the question last
R_OPENING = ("This is one clean turn. Below are a person's recorded principles, each line under its voice label; "
             "then the one question whose verdict you predict.")
R_PACKET = "<<< the person's recorded principles >>>"
R_NOW = "<<< the question >>>"


def _reader_question(words) -> str:
    if not isinstance(words, str) or not words.strip():
        raise Refused("--question names a file holding the question's words; it is empty")
    q = words.strip()
    if len(q) > READER_QUESTION_MAX:
        raise Refused(f"the question is {len(q)} characters; a reader's question is at most "
                      f"{READER_QUESTION_MAX}")
    if "\n\n" in q.replace("\r\n", "\n") or any(not ln.strip() for ln in q.splitlines()):
        raise Refused("the question is one paragraph: it holds a blank line")
    mark = packets.forged(q)
    if mark:
        raise Refused(f"the question holds {mark!r}, which marks a prompt's parts")
    _clean_text(q, "the question")
    return q


def _question_filtered(conn, q) -> None:
    """The question goes through the packet's own last look (`upacket._packet`), whatever the packet's kind: a sealed
    prediction's mark or an id of the other side's in it refuses the call, and no word of it is named."""
    from . import upacket
    try:
        upacket._packet(conn, q, [])
    except Refused as e:
        if not str(e).startswith("packet-leak"):
            raise
        raise Refused("packet-leak: the question holds a sealed prediction's mark or an id of the other side's: not "
                      "carried; word it anew without it") from None


def _reader_anchor(conn, anchor):
    """--anchor ID: a node's id (or its rid, a whole number) -> rid; the walk refuses a node not of the user's side."""
    if anchor is None:
        return None
    if not isinstance(anchor, str) or not anchor:
        raise Refused("--anchor names a node of the user's side by its id")
    r = conn.execute("SELECT rid FROM node WHERE owner=? AND id=?", (core.DEFAULT_OWNER, anchor)).fetchone()
    if r is None and anchor.isascii() and anchor.isdigit():
        r = conn.execute("SELECT rid FROM node WHERE rid=?", (int(anchor),)).fetchone()
    if r is None:
        raise Refused(f"no node {anchor!r} to anchor the walk")
    return r[0]


def _seal_reader(actor, words, packet, anchor, runner, home) -> dict:
    """The clean reader (GOALS §1 test U; PRIMING §1 `clean-reader`): the question's words and a U packet built here,
    read-only, from the user's and the tradition's sides (`view`, `walk` or `whole`, never a file: no file can
    carry an AI row); one clean run of clean/reader.md; then one attempt of kind `seal`: the seal row and a `seal` turn, the
    question's words kept in turn_text by sha. Returns ids and shas only."""
    from . import upacket
    require_command(actor, "seal-turn-reader")
    if packet not in upacket.KINDS:
        raise Refused(f"--packet is view, walk or whole (the U packets), not {packet!r}: the packet is built "
                      f"inside the call, never read from a file")
    q = _reader_question(words)
    conn = _ro(home)
    try:
        _question_filtered(conn, q)
        rid = _reader_anchor(conn, anchor) if packet == "walk" else None
        if packet != "walk" and anchor is not None:
            raise Refused(f"the {packet} packet takes no anchor")
        pk = upacket.build(conn, packet, q, rid)
    finally:
        conn.close()
    prompt = "%s\n\n%s\n%s\n%s\n%s\n" % (R_OPENING, R_PACKET, pk.text.rstrip("\n"), R_NOW, q)
    got = clean.run_clean(READER, prompt, runner)
    body = got["answer"].strip()
    if not body:
        raise CleanFail("the reader's reply is empty")
    ssha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    qsha = bound.sha_text(q)
    res = {}

    def apply(t):
        bound.put_text(t, q)
        sid = "s" + uuid.uuid4().hex[:12]
        t.put("seal", {"id": sid}, {"body": body, "sha256": ssha, "sealed_at": core.now()})
        tid = bound.insert_turn(t, kind="seal", node=rid, question_sha=qsha, packet=[], output_sha=ssha,
                                meta={"origin": "sitting", "kind": READER, "packet": packet, "packet_sha": pk.sha,
                                      "size": len(pk.text), "spec": got["spec_sha"], "model": got["model"],
                                      "seal": sid}, session=actor.session)
        res.update(seal=sid, turn=tid)

    ack = core.attempt("seal", actor, _payload(**{"seal-turn": READER, "packet": packet, "packet_sha": pk.sha,
                                                  "question_sha": qsha, "sha256": ssha}),
                       apply, sealed=True, home=home)
    return {"ok": True, "seal": res["seal"], "sha256": ssha, "turn": res["turn"], "seq": ack["seq"],
            "size": len(pk.text)}
