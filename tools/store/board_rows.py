"""The job board on tables (wave S0-3, package J), read and written by hypo.board's `load`, `raw` and `store_board`
where the record is the store. The sitting that keys a board is its project's key.

One `job` row per job (id, sitting, batch, kind, state; body the job dict whole) and one `doc` row, kind `board`,
id = the board's sitting, body {schema, rev, meta}. Every check of shape is hypo.board's own: `load` reassembles
the file's dict and runs hypo.board.problems_of on it; `commit` writes what hypo.board.commit gives. One store
write (one core.attempt of kind `job`) per call; no file is written. Writers: the `job` write right of roles.KINDS
(coordinator, checker, principal, import)."""
from __future__ import annotations

import json
import os
import sys

_TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

from hypo import board as hboard  # noqa: E402

from . import core  # noqa: E402
from .roles import Actor, Refused, Stale, require_write  # noqa: E402

DOC_KIND = "board"


class OtherBoard(Refused):
    """A job of that id stands on another board: a row's key is the job's id alone."""


def _doc_key(kind, id):
    return {"owner": core.DEFAULT_OWNER, "kind": kind, "id": id}


def doc_get(conn, kind, id):
    """The doc row's (body dict, rev, seq), or None."""
    r = conn.execute("SELECT body, rev, seq FROM doc WHERE owner=? AND kind=? AND id=?",
                     (core.DEFAULT_OWNER, kind, id)).fetchone()
    return None if r is None else (json.loads(r[0]) if r[0] else {}, r[1], r[2])


def payload(what, **kw) -> bytes:
    return core._jdump({"what": what, **kw}).encode()


def _sitting(sitting):
    if not isinstance(sitting, str) or not sitting.strip():
        raise Refused("a board names its sitting")
    return sitting


def _first(problems, what):
    raise Refused(f"{what}: " + "; ".join(problems[:3]))


# ---------------------------------------------------------------- reads

def export(conn, sitting) -> dict:
    """The dict hypo.board.commit would have written for the stored board (jobs sorted); {} where none stands."""
    d = doc_get(conn, DOC_KIND, sitting)
    rows = conn.execute("SELECT id, body FROM job WHERE sitting=? ORDER BY id", (sitting,)).fetchall()
    if d is None and not rows:
        return {}
    body = d[0] if d else {}
    out = {k: body[k] for k in ("schema", "rev", "meta") if k in body}
    out["jobs"] = {jid: json.loads(b) for jid, b in rows}
    return out


def load(conn, sitting) -> hboard.Board:
    """hypo.board.Board of the stored board, with every problem of shape hypo.board.problems_of finds; where no
    board stands, a board with no meta, no job, rev 0 and no problem (as hypo.board.load of a missing file)."""
    data = export(conn, sitting)
    if not data:
        return hboard.Board(None, {}, 0, [])
    meta, jobs, rev, problems = hboard.problems_of(data)
    return hboard.Board(meta, jobs, rev, problems)


# ---------------------------------------------------------------- writes

def _put_job(t, sitting, jid, job):
    other = t.row("job", {"id": jid})
    if other is not None and other["sitting"] != sitting:
        raise OtherBoard(f"job {jid} stands on the board of sitting {other['sitting']}, not {sitting}")
    body = core._jdump(job)
    if other is not None and other["body"] == body:
        return
    t.put("job", {"id": jid}, {"sitting": sitting, "batch": job.get("batch"), "kind": job.get("kind"),
                               "state": job.get("state"), "body": body, "seq": t.seq})


def _put_doc(t, sitting, content):
    t.put("doc", _doc_key(DOC_KIND, sitting),
          {"rev": content["rev"], "body": core._jdump({k: content[k] for k in ("schema", "rev", "meta")}),
           "seq": t.seq})


def _write_content(t, sitting, content):
    """The stored board becomes `content`: jobs added or changed are put, jobs gone are dropped (their history
    stays in `change`), the doc row takes the meta and rev."""
    have = {r[0] for r in t.c.execute("SELECT id FROM job WHERE sitting=?", (sitting,))}
    for jid in sorted(content["jobs"]):
        _put_job(t, sitting, jid, content["jobs"][jid])
    for jid in sorted(have - set(content["jobs"])):
        t.drop("job", {"id": jid})
    _put_doc(t, sitting, content)


def commit(actor: Actor, old: hboard.Board, new: hboard.Board, now: str, home=None, *, sitting=None,
           client_id=None, retry=None, rev=None) -> dict:
    """`new` written over `old` as hypo.board.commit gives it, in one attempt of kind `job`. Stale (exit 3) where the
    stored rev is not old.rev; Refused where the new board has problems of shape (the first three named).
    `sitting` defaults to the sitting of the new board's jobs when they all name one. `client_id`, `retry`: as
    core.attempt has them; a change made again after a Stale retries its own line, so that none is left open.
    `rev`: the carry's alone, the rev of the file it brings, kept as it is."""
    require_write(actor, "job")
    if rev is not None and actor.kind != "carry":
        raise Refused("only the carry sets a board's rev")
    if not isinstance(new, hboard.Board) or not isinstance(new.meta, dict):
        raise Refused("the new board has no meta")
    if sitting is None:
        named = {j.get("sitting") for j in new.jobs.values() if isinstance(j, dict)} | \
                {j.get("sitting") for j in old.jobs.values() if isinstance(j, dict)}
        if len(named) != 1:
            raise Refused("commit names no sitting and the jobs do not name one")
        sitting = named.pop()
    sitting = _sitting(sitting)
    content = hboard.commit(old, new, now)
    if rev is not None:
        content["rev"] = rev
    problems = hboard.problems_of(json.loads(core._jdump(content)))[3]
    if problems:
        _first(problems, "the new board does not verify")

    def apply(t):
        d = t.row("doc", _doc_key(DOC_KIND, sitting))
        stored = d["rev"] if d else 0
        if stored != old.rev:
            raise Stale(f"board {sitting} at rev {stored}, read at rev {old.rev}")
        try:
            _write_content(t, sitting, content)
        except OtherBoard as e:
            others.append(e)
            raise

    others: list = []
    try:
        ack = core.attempt("job", actor, payload("board.commit", sitting=sitting, rev=content["rev"],
                                                 jobs=sorted(content["jobs"])), apply, home=home,
                           client_id=client_id, retry=retry)
    except Refused as e:                                 # core.attempt raises its own Refused, the class lost
        if others:
            raise OtherBoard(str(e))
        raise
    return {"ok": True, "seq": ack["seq"], "rev": content["rev"], "jobs": len(content["jobs"])}


def import_file(actor: Actor, path, sitting, home=None) -> dict:
    """Today's board.json at `path` onto rows, as it stands (its rev kept), in one attempt. Refused where the file
    does not verify, or where rows for that sitting already exist."""
    require_write(actor, "job")
    sitting = _sitting(sitting)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise Refused(f"the board {path} cannot be read: {e}")
    meta, jobs, rev, problems = hboard.problems_of(data)
    if problems:
        _first(problems, f"the board {path} does not verify")
    content = {"schema": data["schema"], "rev": rev, "meta": meta, "jobs": jobs}

    def apply(t):
        if t.row("doc", _doc_key(DOC_KIND, sitting)) is not None or \
                t.c.execute("SELECT 1 FROM job WHERE sitting=? LIMIT 1", (sitting,)).fetchone():
            raise Refused(f"the board of sitting {sitting} already stands on rows")
        _write_content(t, sitting, content)

    ack = core.attempt("job", actor, payload("board.import", sitting=sitting, rev=rev, jobs=sorted(jobs)),
                       apply, home=home)
    return {"ok": True, "seq": ack["seq"], "jobs": len(jobs)}
