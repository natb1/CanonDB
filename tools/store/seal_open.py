"""`principal open-seal SEAL --answer FILE`: one seal opened, once, when the user's answer is in (DESIGN §9 Seals).

As the round does it over files: the sealed prediction is not read until the answer is in; then it is read, stated,
and graded against the answer's file. Here one write sets `seal.opened_at` and `seal.answer` (FILE's words as they
are, the columns the first import fills for old seals), and `principal grade` then takes the seal. The answer is
written with the opening or not at all: a seal is never opened without one, nor given one twice. An opened seal
stays as it is: neither this command nor `undo` changes it again. So a seal is opened only once the answer stands:
an answer revised after the opening reaches no grade. A seal given up (seal_own.py) is never opened.

The prediction's words are returned by the call that opened it, and again by `principal opened-seal SEAL`, a read, for
a call whose output was lost; never those of a seal still closed, and never a prior's: the prior is the AI's own, drawn
without the user's record, and the kinds that open a seal do not read the AI's side."""
from __future__ import annotations

import hashlib
import json

from . import bound, core, packets
from .roles import Refused, require_command

PRIOR = "prior"


def _answer(path) -> str:
    """The words of FILE; neither the path nor the words are ever printed."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Refused("the answer's file cannot be read: %s; a seal is opened once the answer is in" % type(e).__name__)
    if not text.strip():
        raise Refused("the answer's file is empty: a seal is opened once the answer is in")
    packets._clean(text, "the answer")                   # `grade` would refuse it for ever: an opening is not redone
    return text


def turn_of(conn, sid) -> tuple:
    """(id, meta) of the turn that drew the seal; (None, {}) where none names it (an old one)."""
    r = conn.execute("SELECT id, meta FROM turn WHERE kind='seal' AND json_extract(meta, '$.seal')=? ORDER BY seq, id"
                     " LIMIT 1", (sid,)).fetchone()
    return (r[0], json.loads(r[1])) if r else (None, {})


def _given_up(conn, sid) -> None:
    """Refused where the seal was given up (`principal seal-own --give-up`): it is never opened."""
    at = turn_of(conn, sid)[1].get("given_up")
    if at:
        raise Refused(f"given-up: seal {sid} was given up at {at}: it is never opened")


def _closed(conn, sid) -> str:
    """The body of a seal that stands unopened, as it was sealed; else Refused."""
    r = conn.execute("SELECT body, sha256, answer, opened_at FROM seal WHERE id=?", (sid,)).fetchone()
    if r is None:
        raise Refused(f"no seal {sid!r} (the whole id)")
    body, sha, answer, opened_at = r
    if opened_at or answer is not None:
        raise Refused(f"seal {sid} is open already: it is opened once, and its answer stands as it was given")
    _given_up(conn, sid)
    if hashlib.sha256(body.encode("utf-8")).hexdigest() != sha:
        raise Refused(f"seal {sid} is not as it was sealed: its words and their sha256 differ")
    return body


def _is_prior(conn, sid) -> bool:
    return conn.execute("SELECT 1 FROM turn WHERE kind='seal' AND json_extract(meta, '$.seal')=?"
                        " AND json_extract(meta, '$.kind')=? LIMIT 1", (sid, PRIOR)).fetchone() is not None


def open_seal(actor, seal, answer_file, home=None) -> dict:
    """-> {ok, seal, opened_at, body, seq}; `body` None for a prior. Checked before the attempt, so that a plain
    refusal leaves no line, and again inside it, where no other opening can come between."""
    require_command(actor, "open-seal")
    text = _answer(answer_file)
    conn = core.open_store(home, "ro")
    try:
        _closed(conn, seal)
    finally:
        conn.close()
    res = {}

    def apply(t):
        body = _closed(t.c, seal)
        res.update(opened_at=core.now(), body=None if _is_prior(t.c, seal) else body)
        t.put("seal", {"id": seal}, {"answer": text, "opened_at": res["opened_at"]})

    payload = json.dumps({"open-seal": seal, "answer_sha": bound.sha_text(text)}, sort_keys=True).encode()
    ack = core.attempt("seal", actor, payload, apply, home=home)
    return {"ok": True, "seal": seal, **res, "seq": ack["seq"]}


def opened_seal(actor, seal, home=None) -> dict:
    """-> {ok, seal, opened_at, body}, writing nothing; Refused while the seal is closed. `body` None for a prior."""
    require_command(actor, "opened-seal")
    conn = core.open_store(home, "ro")
    try:
        r = conn.execute("SELECT body, answer, opened_at FROM seal WHERE id=?", (seal,)).fetchone()
        if r is None:
            raise Refused(f"no seal {seal!r} (the whole id)")
        body, answer, opened_at = r
        if not opened_at and answer is None:
            _given_up(conn, seal)
            raise Refused(f"seal {seal} is not open: its words are read once the answer is in (principal open-seal)")
        return {"ok": True, "seal": seal, "opened_at": opened_at, "body": None if _is_prior(conn, seal) else body}
    finally:
        conn.close()
