"""The interview's own admissions (CODE-C-DESIGN §9b): `principal admit --n N --from FILE [--line ID | --new]`.

An admission is one round `r<N>` of a line of the interview's own, its body the JSON the file holds, {section, text}.
The interview writes its admissions and, after a compaction, reads them alone (`principal rows round`); the comparing
run, a session of kind `dictate`, reads them by `rows round --line ID`.

Whether a round stands, is next or is another's is decided inside the write, under its lock, so that a command run
twice, at once or later, gives one round. The admission's words are in the store and nowhere else: no refusal, no
journal line and no payload file holds them.

The line and its rounds are made in state `closed`: nothing on them waits for the user or for a verdict, so neither
`principal lines` nor the page's projection, which take the lines not closed, counts them as questions."""
from __future__ import annotations

import hashlib
import json
import uuid

from . import core, journal, paths, roles
from .roles import Actor, Refused, StoreFail

KIND = "interview"
FIELDS = {"section", "text"}
STATE = "closed"
SHAPE = 'admission-shape: the file holds {"section": ..., "text": ...}, both in words, and nothing else'


class _Stands(Refused):
    """The round stands already with an equal body: raised in `apply` so that nothing is written."""


def _pairs(pairs) -> dict:
    """A key given twice is refused: json would keep the last and drop the other in silence."""
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError
    return dict(pairs)


def _read(src) -> tuple[str, dict]:
    """The file's JSON as given and as read. Refused without a word of it."""
    given = roles.scratch_text(src)
    try:
        body = json.loads(given, object_pairs_hook=_pairs)
        if not (isinstance(body, dict) and set(body) == FIELDS
                and all(isinstance(v, str) and v.strip() for v in body.values())):
            raise ValueError
        for v in body.values():
            v.encode("utf-8")                            # half a surrogate pair is no word, and no output could print it
    except (ValueError, RecursionError):
        raise Refused(SHAPE) from None
    return given, body


def _own(conn, session) -> list:
    """The ids, oldest first, of the standing lines whose first change is by kind `interview` in `session`. The kind
    counts and not the session alone: a session cleared from a sitting may keep its id."""
    first: dict = {}
    for key, kind, ses in conn.execute(
            "SELECT c.key, t.actor, t.session FROM change c JOIN txn t ON t.seq=c.seq WHERE c.tbl='line'"
            " ORDER BY c.seq, c.n"):
        k = json.loads(key)
        first.setdefault((k.get("owner"), k.get("id")), (kind, ses))
    standing = {r[0] for r in conn.execute("SELECT id FROM line WHERE owner=?", (core.DEFAULT_OWNER,))}
    return [i for (owner, i), by in first.items()
            if owner == core.DEFAULT_OWNER and i in standing and by == (KIND, session)]


def _round(t, line, n) -> dict | None:
    """The body of round N of the line, None where none stands."""
    r = t.row("line_round", {"owner": core.DEFAULT_OWNER, "line": line, "id": f"r{n}"})
    return None if r is None else {"body": json.loads(r["body"])}


def _place(t, session, n, body, line, new) -> str | None:
    """The line round N goes on, None for a line to be opened. Raises _Stands (its argument the line's id) or Refused."""
    own, named = _own(t.c, session), line is not None
    if named:
        if line not in own:
            raise Refused("not-yours: --line names no line this interview opened")
    elif new:
        for i in own:                                    # `--new` run again opens no second line
            if (r := _round(t, i, 1)) and r["body"] == body:
                raise _Stands(i)
        return None
    elif len(own) > 1:
        raise Refused(f"line-which: this interview has more than one line; name one by --line: {', '.join(own)}")
    elif own:
        line = own[0]
    elif n == 1:
        return None
    else:
        raise Refused(f"n-gap: this interview has no line yet; its first admission is --n 1, not {n}")
    r = _round(t, line, n)
    if r is not None:
        if r["body"] == body:
            raise _Stands(line)
        if n == 1 and not named:
            raise Refused(f"line-stands: {line}: this interview has a line whose first admission is another; --new opens "
                          "a second one")
        raise Refused(f"n-taken: round {n} of line {line} holds another admission")
    if n > 1 and _round(t, line, n - 1) is None:
        raise Refused(f"n-gap: round {n - 1} of line {line} is not there; round {n} cannot stand before it")
    return line


def _strike(aid, home):
    """The attempt that found its round standing owes nothing: its journal line is struck, as a retry's is."""
    j = journal.journal(home)
    try:
        slot, _ = j.find(aid)
        if slot is None:
            raise OSError
        j.set(slot, state="struck", cause=None, by="admit found the round standing")
    except OSError as e:
        raise StoreFail(f"the round stands already, but its journal line could not be struck ({type(e).__name__}); "
                        f"withdraw {aid}") from None
    core._rm(paths.payload_file(aid, home))              # shas only; core drops a struck line's the same way


def admit(actor: Actor, n, src, line=None, new=False, home=None) -> dict:
    """Round N of the interview's own line: {ok, line, n}, with `already` where it stood with an equal body."""
    roles.require_command(actor, "admit")
    if not actor.session or actor.session == "unknown":
        raise Refused("an admission is of a known session")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise Refused("--n is a whole number from 1")
    if line is not None and new:
        raise Refused("--line and --new exclude each other")
    if new and n != 1:
        raise Refused("--new opens a line by its first admission: --n 1")
    given, body = _read(src)
    aid = "a" + uuid.uuid4().hex[:12]
    at: dict = {}

    def apply(t):
        try:
            lid = _place(t, actor.session, n, body, line, new)
        except _Stands as e:
            at["stands"] = str(e)
            raise
        if lid is None:
            lid = "l" + uuid.uuid4().hex[:12]
            t.put("line", {"owner": core.DEFAULT_OWNER, "id": lid}, {"state": STATE, "body": {}, "seq": t.seq})
        t.put("line_round", {"owner": core.DEFAULT_OWNER, "line": lid, "id": f"r{n}"},
              {"state": STATE, "turn": None, "body": given, "seq": t.seq})
        at["line"] = lid

    payload = json.dumps({"admit": n, "new": bool(new), "body_sha": hashlib.sha256(given.encode()).hexdigest()},
                         sort_keys=True).encode()
    try:
        core.attempt("write", actor, payload, apply, home=home, client_id=aid)
    except Refused:
        if "stands" not in at:
            raise
        _strike(aid, home)
        return {"ok": True, "line": at["stands"], "n": n, "already": True}
    return {"ok": True, "line": at["line"], "n": n}
