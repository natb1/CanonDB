"""`principal grade CASE [--by-draw]` (GOALS §1 item 20, §7; PRIMING §1 row `grader`; switch CONTRACT §3): one opened seal
of a case graded against the user's answer by a clean process (clean/grader.md), stored as one `prediction` row.

Three grades, kept apart: `agrees` (verdict_ok 1, reason_ok 1); `verdict only` (1, 0), no miss but a possible gap;
`diverges` (0, 0). Any other reply, or a run that is not one clean turn, is a CleanFail and no row.

The grader is given the question, the seal's words and the user's answer, and nothing else: not the case, the line,
the seal's id, nor the model or packet that drew it. Nothing here prints or returns any of those words.

A case's draws are the seal the case names, and every seal whose turn was drawn on a question of the case. Without
`--by-draw` the draw of record is graded: the case's own seal, or with none named the first opened. With it, the next
opened draw not graded yet. One call is one run and one grader batch; a graded draw is not graded again."""
from __future__ import annotations

import json
import re
import uuid

from . import bound, clean, core, packets
from .roles import CleanFail, Refused, Stale, require_command

GRADER = "grader"
#: the grader's one word -> (the grade as stored and printed, verdict_ok, reason_ok); the words of s1local.GRADE_OK
GRADES = {"agrees": ("agrees", 1, 1), "verdict-only": ("verdict only", 1, 0), "diverges": ("diverges", 0, 0)}
OPENING = "This is one clean turn. Below are one question, a sealed prediction, and the answer a person gave."
Q_MARK, P_MARK, A_MARK = "<<< the question >>>", "<<< the sealed prediction >>>", "<<< the person's answer >>>"
#: a line the speaking session's own seals end with: no part of the prediction, and it says who drew it
_STAMP = re.compile(r"^predictions-read: [0-9a-f]{64} \S+$", re.M)


def _case(conn, case) -> dict:
    if not isinstance(case, str) or not case:
        raise Refused("name the case by its whole id")
    r = conn.execute('SELECT situation, verdict, reason, voice, seal, state FROM "case" WHERE owner=? AND id=?',
                     (core.DEFAULT_OWNER, case)).fetchone()
    if r is None:
        raise Refused(f"no case {case!r} (the whole id)")
    c = dict(zip(("situation", "verdict", "reason", "voice", "seal", "state"), r))
    if c["state"] != "open":
        raise Refused(f"case {case} is {c['state']}: it is not graded")
    return c


def _draws(conn, case, own) -> list:
    """Every seal of the case, the case's own first, then as drawn: {seal, turn, question_sha, seq, meta}. The turns
    counted are those on a question of the case: one drafted on the aim case:<id>, or the one its own seal answers."""
    turns = {}
    for tid, qsha, seq, meta in conn.execute(
            "SELECT id, question_sha, seq, meta FROM turn WHERE kind='seal' ORDER BY seq, id"):
        m = json.loads(meta)
        if m.get("seal"):
            turns.setdefault(m["seal"], {"seal": m["seal"], "turn": tid, "question_sha": qsha, "seq": seq, "meta": m})
    asked = {r[0] for r in conn.execute("SELECT question_sha FROM turn WHERE kind='draft-question'"
                                        " AND json_extract(meta, '$.aim')=?", (f"case:{case}",))}
    out = []
    if own:
        first = turns.get(own) or {"seal": own, "turn": None, "question_sha": None, "seq": None, "meta": {}}
        asked.add(first["question_sha"])
        out.append(first)
    asked.discard(None)
    return out + [d for sid, d in turns.items() if sid != own and d["question_sha"] in asked]


def _graded(conn, seal) -> bool:
    """A row with a grade; an imported row whose grade could not be read is none."""
    return conn.execute("SELECT 1 FROM prediction WHERE seal=? AND (verdict_ok IS NOT NULL OR"
                        " json_extract(CASE WHEN json_valid(context) THEN context END, '$.grade') IS NOT NULL) LIMIT 1",
                        (seal,)).fetchone() is not None


def _seal(conn, sid) -> dict:
    r = conn.execute("SELECT body, sha256, answer, opened_at FROM seal WHERE id=?", (sid,)).fetchone()
    return dict(zip(("body", "sha256", "answer", "opened_at"), r)) if r else {}


def _pick(conn, case, c, by_draw) -> dict:
    """The one draw this call grades; Refused where the case has no opened seal, or none left to grade."""
    draws = _draws(conn, case, c["seal"])
    if c["seal"] and not by_draw:
        draws = draws[:1]
    opened = [d for d in draws if _seal(conn, d["seal"]).get("opened_at")]
    if not opened:
        raise Refused(f"case {case} has no opened seal: a grade compares an opened seal with the user's answer")
    left = [d for d in (opened if by_draw else opened[:1]) if not _graded(conn, d["seal"])]
    if not left:
        raise Refused(f"case {case}: every opened draw is graded" if by_draw else
                      f"case {case}: its draw of record is graded; --by-draw grades the next one")
    return left[0]


def _parts(conn, c, d) -> tuple:
    """(question, prediction, the user's answer), each clean of a packet's marks."""
    s = _seal(conn, d["seal"])
    question = (bound.get_text(conn, d["question_sha"]) if d["question_sha"] else None) or c["situation"]
    if not (question or "").strip():
        raise Refused("the seal's question is not in the store, and the case states no situation")
    answer = s["answer"]
    if not (answer or "").strip():                       # the case's own words, where they are the user's
        said = [f"{name}: {c[k].strip()}" for name, k in (("Verdict", "verdict"), ("Reason", "reason"))
                if (c[k] or "").strip()]
        if c["voice"] not in ("user", "assent") or not (c["verdict"] or "").strip():
            raise Refused("neither the seal nor the case holds the user's answer")
        answer = "\n".join(said)
    body = _STAMP.sub("", s["body"])
    if not body.strip():
        raise Refused("the seal holds no words")
    return (packets._clean(question, "the question"), packets._clean(body, "the seal"),
            packets._clean(answer, "the user's answer"))


def _prompt(parts) -> str:
    q, p, a = parts
    return "\n".join([OPENING, "", Q_MARK, q, "", P_MARK, p, "", A_MARK, a]) + "\n"


def grade(actor, case, by_draw=False, runner=None, home=None) -> dict:
    """-> {ok, case, grade, seq}. The run comes before the attempt; the apply re-reads what was graded."""
    require_command(actor, "grade")
    conn = core.open_store(home, "ro")
    try:
        c = _case(conn, case)
        d = _pick(conn, case, c, by_draw)
        parts = _parts(conn, c, d)
    finally:
        conn.close()
    prompt = _prompt(parts)
    got = clean.run_clean(GRADER, prompt, runner)
    word = got["answer"].strip()
    if word not in GRADES:                               # the reply itself is never repeated: it may hold the answer
        raise CleanFail("the grader's reply is not one of its three words (%s)" % ", ".join(GRADES))
    name, verdict_ok, reason_ok = GRADES[word]
    target = "prior" if d["meta"].get("kind") == "prior" else "user"
    batch = "g" + uuid.uuid4().hex[:12]

    def apply(t):
        c2 = _case(t.c, case)
        if _pick(t.c, case, c2, by_draw)["seal"] != d["seal"] or _parts(t.c, c2, d) != parts:
            raise Stale(f"case {case} or its seal changed while it was graded; grade again")
        pid = t.c.execute("SELECT coalesce(max(id), 0) + 1 FROM prediction").fetchone()[0]
        draw = t.c.execute('SELECT coalesce(max(draw), -1) + 1 FROM prediction WHERE owner=? AND "case"=?',
                           (core.DEFAULT_OWNER, case)).fetchone()[0]
        t.put("prediction", {"id": pid}, {
            "owner": core.DEFAULT_OWNER, "case": case, "target": target, "turn": d["turn"], "seal": d["seal"],
            "context": json.dumps({"grade": name, "kind": d["meta"].get("kind"), "packet": d["meta"].get("packet"),
                                   "source": "grade", "grader_spec": got["spec_sha"]}, sort_keys=True),
            "size": d["meta"].get("size"), "model": d["meta"].get("model"), "grader": got["model"],
            "grader_batch": batch, "graph_seq": d["seq"], "draw": draw, "verdict_ok": verdict_ok,
            "reason_ok": reason_ok, "class": None if name == "agrees" else name})

    payload = json.dumps({"grade": case, "seal": d["seal"], "batch": batch, "word": name,
                          "packet_sha": bound.sha_text(prompt)}, sort_keys=True).encode()
    # the txn kind the schema has for it (its CHECK names no `grade`)
    ack = core.attempt("prediction", actor, payload, apply, home=home)
    return {"ok": True, "case": case, "grade": name, "seq": ack["seq"]}
