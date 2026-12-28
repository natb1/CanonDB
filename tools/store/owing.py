"""What the record itself says is still owing: seals, cases, intents, anchors (CODE-C-DESIGN §1 "Owing").

Plain SQL on the connection handed in: no lock, no export, no write. `rows.py` lists by these, view's part A counts by
them. No function returns a seal's words. What the first import wrote is not owed, told by the row's own `seq` joined
to `txn.actor` (a seal has none and goes by its turn's); an anchor is counted whoever wrote it, for an imported one is
silent until it is pointed at a row again."""
from __future__ import annotations

import json
import re

IMPORT = "import"
DRAWERS = ("speaker", "reader")            # `meta.kind` of a seal's turn; a prior's seal is owed by nobody
LIVE_LINE = ("open", "put")                # hypo.lines.LIVE
ANCHOR_BLOCK = re.compile(r"thesis:[0-9]+")

# as grade.py `_graded`: a row whose grade could not be read is none
_GRADED = ("EXISTS (SELECT 1 FROM prediction p WHERE p.seal=%s AND (p.verdict_ok IS NOT NULL OR"
           " json_extract(CASE WHEN json_valid(p.context) THEN p.context END, '$.grade') IS NOT NULL))")
_OPENED = "(s.opened_at IS NOT NULL AND s.opened_at<>'' OR s.answer IS NOT NULL)"


def _marked(value) -> bool:
    return value is not None and value != 0                # JSON false is 0; a time, true or a word marks it


def _seal_turns(conn) -> dict:
    """{seal: (turn, drawer, given up, imported)}, by the first turn that names each."""
    out: dict = {}
    for seal, turn, kind, given, actor in conn.execute(
            "SELECT json_extract(q.meta, '$.seal'), q.id, json_extract(q.meta, '$.kind'),"
            " json_extract(q.meta, '$.given_up'), t.actor FROM turn q LEFT JOIN txn t ON t.seq=q.seq"
            " WHERE q.kind='seal' ORDER BY q.seq, q.rowid"):
        if seal is None:
            continue
        was = out.get(seal)
        if was is None:
            out[seal] = (turn, kind, _marked(given), actor == IMPORT)
        elif _marked(given):
            out[seal] = (was[0], was[1], True, was[3])
    return out


def seals(conn) -> list[dict]:
    """[{id, drawer, turn, sealed_at, state, case}], oldest first: a speaker's or reader's seal, not given up, that is
    not opened, or is opened and not graded. `case` is the open case that names this seal, else None: a question that
    looks alike joins nothing. One graded is settled, by whichever case it was graded on; so is an opened one whose
    case is a leak, which no grade is taken on."""
    turns = _seal_turns(conn)
    named: dict = {}
    leaks = set()
    for cid, seal, state in conn.execute(
            """SELECT id, seal, state FROM "case" WHERE seal IS NOT NULL ORDER BY seq, id"""):
        if state == "open":
            named.setdefault(seal, cid)
        elif state == "leak":
            leaks.add(seal)
    out = []
    for sid, sealed_at, opened, graded in conn.execute(
            f"SELECT s.id, s.sealed_at, {_OPENED}, {_GRADED % 's.id'} FROM seal s ORDER BY s.sealed_at, s.rowid"):
        turn, drawer, given, imported = turns.get(sid, (None, None, False, False))
        if drawer not in DRAWERS or given or imported:
            continue
        case = named.get(sid)
        if opened and (graded or (case is None and sid in leaks)):
            continue
        out.append({"id": sid, "drawer": drawer, "turn": turn, "sealed_at": sealed_at,
                    "state": "opened" if opened else "sealed", "case": case})
    return out


def cases(conn) -> list[dict]:
    """[{id, seal, state, seq}], oldest first: the open cases whose own seal is not opened, or is opened and ungraded.
    A case with no seal has nothing to grade; one superseded or leaked is not graded; one whose seal was given up
    never will be."""
    given = {s for s, t in _seal_turns(conn).items() if t[2]}
    return [{"id": r[0], "seal": r[1], "state": r[2], "seq": r[3]} for r in conn.execute(
        f"""SELECT c.id, c.seal, c.state, c.seq FROM "case" c LEFT JOIN seal s ON s.id=c.seal"""
        f" LEFT JOIN txn t ON t.seq=c.seq WHERE c.state='open' AND coalesce(c.seal, '')<>''"
        f" AND t.actor IS NOT ? AND NOT (coalesce({_OPENED}, 0) AND {_GRADED % 'c.seal'}) ORDER BY c.seq, c.id",
        (IMPORT,)) if r[1] not in given]


def intents(conn, session=None) -> list[dict]:
    """[{id, session, kind, what, seq}], oldest first: the intents not done, of `session`, or of every session. `kind`
    is that of the actor who wrote the row as it stands, None where it had none. The words are here whoever asks:
    whom they may be shown to is the caller's to judge."""
    return [dict(zip(("id", "session", "kind", "what", "seq"), r)) for r in conn.execute(
        "SELECT i.id, i.session, t.actor, i.what, i.seq FROM intent i LEFT JOIN txn t ON t.seq=i.seq"
        " WHERE i.done_seq IS NULL AND t.actor IS NOT ? AND (? IS NULL OR i.session=?) ORDER BY i.seq, i.id",
        (IMPORT, session, session))]


def anchors(conn) -> list[dict]:
    """[{line, anchor}]: each anchor of a live line that names no thesis row (`block` is not `thesis:N`), so that no
    changed row flags it. `anchor` is the entry as it stands."""
    out = []
    for lid, body in conn.execute(
            "SELECT id, body FROM line WHERE coalesce(state, json_extract(body, '$.state')) IN (?, ?) ORDER BY id",
            LIVE_LINE):
        rec = json.loads(body)
        held = rec.get("anchors") if isinstance(rec, dict) else None
        for a in held if isinstance(held, list) else []:
            block = a.get("block") if isinstance(a, dict) else None
            if not (isinstance(block, str) and ANCHOR_BLOCK.fullmatch(block)):
                out.append({"line": lid, "anchor": a})
    return out
