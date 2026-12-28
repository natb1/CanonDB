"""`principal seal-own`: the speaker's own prediction, sealed before the question is put (CODE-C §7).

    seal-own --question FILE --prediction FILE --read DIGEST
    seal-own --give-up SEAL

The prediction's words go into the `seal` row and nowhere else: no turn_text, no payload file, no journal field, no
error; and no hash of them leaves the row and its `change`, since a short prediction is guessed from one. So the
attempt is `sealed`, and one that did not land cannot be sent again from its line: the prediction is sealed anew.

DIGEST is what `principal reading predictions` printed: the lessons of the failed predictions are read before each
prediction, and a note or a grade since makes it STALE. A session holds one unopened prediction of its own at a time.
Then as for any seal: `open-seal`, a `case` naming it, `grade`.

`--give-up` marks a speaker's or a reader's seal whose question will never be answered: it is never opened, never
counted right or wrong, and always counted (predicted.py). A later sitting may give up an earlier one's."""
from __future__ import annotations

import hashlib
import json
import uuid

from . import ask, bound, core, grade, packets, predicted, seal_open
from .roles import CleanFail, Refused, Stale, StoreFail, require_command, scratch_text

SPEAKER = "speaker"
#: whose seals are given up; a prior's is the AI's own
GIVEN_UP_BY = (SPEAKER, ask.READER)


def _prediction(path) -> str:
    """The prediction's words; an error says none of them."""
    words = scratch_text(path).strip()
    try:
        ask._clean_text(words, "the prediction")         # its own error quotes the token
    except CleanFail:
        raise Refused("the prediction holds a token opening with @, which the grader's run would expand: reword it"
                      ) from None
    packets._clean(words, "the prediction")
    if not grade._STAMP.sub("", words).strip():
        raise Refused("the prediction holds nothing but a stamp")
    return words


def _held(conn, session):
    """The unopened, not given up, speaker's seal of this session, or None."""
    r = conn.execute(
        "SELECT s.id FROM turn t JOIN seal s ON s.id = json_extract(t.meta, '$.seal') WHERE t.kind='seal'"
        " AND t.session=? AND json_extract(t.meta, '$.kind')=? AND json_extract(t.meta, '$.given_up') IS NULL"
        " AND s.opened_at IS NULL AND s.answer IS NULL ORDER BY t.seq LIMIT 1", (session, SPEAKER)).fetchone()
    return r[0] if r else None


def _may_seal(conn, session, read) -> None:
    held = _held(conn, session)
    if held:
        raise Refused(f"sealed: {held}: this session holds it unopened; open it once the answer is in, or give it up "
                      f"(principal seal-own --give-up {held})")
    if predicted.digest(conn) != read:
        raise Stale("predictions-unread: --read is not the digest of the predictions as they stand; run `principal "
                    "reading predictions`, read it, and seal with its digest")


def seal_own(actor, question, prediction, read, home=None) -> dict:
    """-> {ok, seal, turn, question_sha, seq}; `question` and `prediction` are files under the scratch. Judged before
    the attempt, so that a plain refusal leaves no line, and again inside the write."""
    require_command(actor, "seal-own")
    q = ask._reader_question(scratch_text(question))
    body = _prediction(prediction)
    if body == q:
        raise Refused("the question and the prediction are the same words: the question's are kept in the open")
    conn = core.open_store(home, "ro")
    try:
        _may_seal(conn, actor.session, read)
    finally:
        conn.close()
    sid, qsha, res, stale = "s" + uuid.uuid4().hex[:12], bound.sha_text(q), {}, []

    def apply(t):
        try:
            _may_seal(t.c, actor.session, read)
        except Stale as e:                               # a stale line is told to be sent again; this one cannot be
            stale.append(e)
            raise Refused(str(e)) from None
        bound.put_text(t, q)
        t.put("seal", {"id": sid}, {"body": body, "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                                    "sealed_at": core.now()})
        res["turn"] = bound.insert_turn(t, kind="seal", node=None, question_sha=qsha, packet=[], output_sha=None,
                                        meta={"origin": "sitting", "kind": SPEAKER, "seal": sid},
                                        session=actor.session)

    # the payload is hashed into the txn: it names the seal and the question, and nothing drawn from the prediction
    payload = json.dumps({"seal-own": sid, "question_sha": qsha}, sort_keys=True).encode()
    try:
        ack = core.attempt("seal", actor, payload, apply, sealed=True, home=home)
    except StoreFail as e:
        if str(e).startswith("landed, not confirmed"):   # that one stands: its line is settled as it says
            raise
        raise (Stale if stale else type(e))(
            f"{e}; nothing is sealed, and a line keeps no prediction: seal it anew, and withdraw the line, if one is left"
        ) from None
    return {"ok": True, "seal": sid, "turn": res["turn"], "question_sha": qsha, "seq": ack["seq"]}


def _to_give_up(conn, seal) -> tuple:
    """(turn, meta) of a seal that may be given up; else Refused `not-sealed`."""
    r = conn.execute("SELECT opened_at IS NOT NULL OR answer IS NOT NULL FROM seal WHERE id=?", (seal,)).fetchone()
    if r is None:
        raise Refused("not-sealed: --give-up names no seal (the whole id)")
    turn, meta = seal_open.turn_of(conn, seal)
    if turn is None or meta.get("kind") not in GIVEN_UP_BY:
        raise Refused(f"not-sealed: seal {seal} is no speaker's and no reader's")
    if r[0]:
        raise Refused(f"not-sealed: seal {seal} is open already; it is graded")
    if meta.get("given_up"):
        raise Refused(f"not-sealed: seal {seal} was given up already")
    return turn, meta


def give_up(actor, seal, home=None) -> dict:
    """-> {ok, seal, given_up, seq}: the time is written in the seal's turn; the seal's row stays as it is."""
    require_command(actor, "seal-own")
    conn = core.open_store(home, "ro")
    try:
        _to_give_up(conn, seal)
    finally:
        conn.close()
    at = core.now()

    def apply(t):
        turn, meta = _to_give_up(t.c, seal)
        t.put("turn", {"id": turn}, {"meta": {**meta, "given_up": at}})

    ack = core.attempt("seal", actor, json.dumps({"give-up": seal}).encode(), apply, home=home)
    return {"ok": True, "seal": seal, "given_up": at, "seq": ack["seq"]}
