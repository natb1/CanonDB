"""Work in hand and the session records on tables (wave S0-3, package J), read and written by hypo.inhand where the
record is the store. The table holds one list: hypo.inhand asks for it for the one project whose list was carried.

Each entry of `in_hand` and `schedule` is one `inhand` row (id = the entry's id, kind = the list's name, session =
the entry's session, body = the entry); an entry gone from the list (hypo.inhand.done pops it) keeps its row with
`done_seq` set. The rest of the list (next, rev, jobs, changed, and the order of each list) is one `doc` row, kind
`inhand`, id `main`. `load` runs hypo.inhand.checked on the reassembled dict. Session records and launches (today
`sessions/<id>/launches.json`) are one `session` row per session id, body {launches: [...], record: {...}}.
One store write per call; no file is written."""
from __future__ import annotations

import copy
import json

from . import core
from .board_rows import _doc_key, doc_get, payload  # sets tools/ on sys.path for hypo

from hypo import inhand as hinhand  # noqa: E402
from .roles import Actor, Refused, Stale

DOC_KIND, DOC_ID = "inhand", "main"
LISTS = tuple(hinhand.KINDS)                       # in_hand, schedule
ORDER = "order"                                    # the doc body's key for each list's order of ids; never exported
# Writers (J brief): roles.KINDS names no `inhand` or `session` write right, so the sets stand here (reported for
# K's follow-up). The store's own hook actor is kind None with no agent_id and no call, of a known session.
INHAND_WRITERS = frozenset({"sitting", "coordinator", "checker", "principal", "carry"})
SESSION_WRITERS = frozenset({"sitting", "coordinator", "principal", "carry"})


def _who(actor):
    return f"kind {actor.kind!r}" if actor and actor.kind else "an actor with no kind"


def _require(actor: Actor, kinds, what):
    if not (actor and actor.kind in kinds):
        raise Refused(f"{_who(actor)} may not write {what} (only {', '.join(sorted(kinds))})")


def is_hook_actor(actor: Actor) -> bool:
    """The store's own hook (hook_view's actor): kind None, no agent_id, no call record, a session it was given.
    A kindless bin/principal (no record: session `unknown`; a record with no kind: a call) is not it."""
    return bool(actor) and actor.kind is None and actor.agent_id is None and actor.call is None \
        and not actor.terminal and bool(actor.session) and actor.session != "unknown"


# ---------------------------------------------------------------- work in hand: reads

def export(conn) -> dict:
    """The list's dict as hypo.inhand.save would have written it; {} where none stands."""
    d = doc_get(conn, DOC_KIND, DOC_ID)
    rows = conn.execute("SELECT id, kind, body FROM inhand WHERE done_seq IS NULL ORDER BY id").fetchall()
    if d is None and not rows:
        return {}
    rest = dict(d[0]) if d else {}
    order = rest.pop(ORDER, {}) or {}
    out = dict(rest)
    for kind in LISTS:
        mine = {i: json.loads(b) for i, k, b in rows if k == kind}
        ids = [i for i in order.get(kind, []) if i in mine]
        ids += sorted(set(mine) - set(ids))
        out[kind] = [mine[i] for i in ids]
    return out


def load(conn) -> dict:
    """hypo.inhand's data shape, through hypo.inhand.checked; hypo.inhand.empty() where none stands."""
    data = export(conn)
    if not data:
        return hinhand.empty()
    try:
        return hinhand.checked(data, "store:inhand")
    except hinhand.Refused as e:
        raise Refused(str(e))


# ---------------------------------------------------------------- work in hand: writes

def _checked_copy(new, what) -> dict:
    if not isinstance(new, dict):
        raise Refused(f"{what} is not a list of work in hand")
    try:
        data = hinhand.checked(copy.deepcopy(json.loads(core._jdump(new))), what)
    except hinhand.Refused as e:
        raise Refused(str(e))
    seen = set()
    for kind in LISTS:
        for e in data[kind]:
            eid = e.get("id") if isinstance(e, dict) else None
            if not isinstance(eid, str) or not eid:
                raise Refused(f"{what}: an entry of {kind} has no id")
            if eid in seen:
                raise Refused(f"{what}: the id {eid} stands twice")
            seen.add(eid)
    return data


def _write(t, data):
    """The stored list becomes `data`: entries put; an entry gone keeps its row, done_seq set."""
    live = {r[0] for r in t.c.execute("SELECT id FROM inhand WHERE done_seq IS NULL")}
    now_ids = set()
    for kind in LISTS:
        for e in data[kind]:
            now_ids.add(e["id"])
            old = t.row("inhand", {"id": e["id"]})
            body = core._jdump(e)
            sess = e.get("session") if isinstance(e.get("session"), str) else None
            if old and old["body"] == body and old["kind"] == kind and old["done_seq"] is None:
                continue
            t.put("inhand", {"id": e["id"]}, {"session": sess, "kind": kind, "body": body, "done_seq": None,
                                              "seq": t.seq})
    for eid in sorted(live - now_ids):
        t.put("inhand", {"id": eid}, {"done_seq": t.seq, "seq": t.seq})
    rest = {k: v for k, v in data.items() if k not in LISTS}
    rest[ORDER] = {kind: [e["id"] for e in data[kind]] for kind in LISTS}
    t.put("doc", _doc_key(DOC_KIND, DOC_ID), {"rev": int(data.get("rev") or 0), "body": core._jdump(rest),
                                              "seq": t.seq})


def save(actor: Actor, old: dict, new: dict, home=None, *, client_id=None, retry=None, rev=None) -> dict:
    """`new` written over `old` (the list as read, unchanged) in one attempt of kind `inhand`; its rev is old's + 1
    (as hypo.inhand.changed). Stale (exit 3) where the stored rev is not old's. `client_id`, `retry`: as core.attempt
    has them; a change made again after a Stale retries its own line, so that none is left open. `rev`: the
    carry's alone, the rev of the file it brings, kept as it is."""
    _require(actor, INHAND_WRITERS, "work in hand")
    if not isinstance(old, dict) or not isinstance(old.get("rev", 0), int):
        raise Refused("save needs the list as read")
    read_rev = int(old.get("rev") or 0)
    data = _checked_copy(new, "the new list")
    if rev is not None and actor.kind != "carry":
        raise Refused(f"{_who(actor)} may not set the list's rev (only carry)")
    data["rev"] = read_rev + 1 if rev is None else int(rev)

    def apply(t):
        d = t.row("doc", _doc_key(DOC_KIND, DOC_ID))
        stored = d["rev"] if d else 0
        if stored != read_rev:
            raise Stale(f"work in hand at rev {stored}, read at rev {read_rev}")
        _write(t, data)

    ack = core.attempt("inhand", actor, payload("inhand.save", rev=data["rev"],
                                                ids={k: [e["id"] for e in data[k]] for k in LISTS}), apply, home=home,
                       client_id=client_id, retry=retry)
    return {"ok": True, "seq": ack["seq"], "rev": data["rev"]}


def import_file(actor: Actor, path, home=None) -> dict:
    """Today's inhand.json at `path` onto rows as it stands (its rev kept), in one attempt; Refused where it is not
    a list of work in hand or where the list already stands on rows."""
    _require(actor, INHAND_WRITERS, "work in hand")
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError) as e:
        raise Refused(f"{path} cannot be read: {e}")
    data = _checked_copy(raw, path)

    def apply(t):
        if t.row("doc", _doc_key(DOC_KIND, DOC_ID)) is not None or \
                t.c.execute("SELECT 1 FROM inhand LIMIT 1").fetchone():
            raise Refused("work in hand already stands on rows")
        _write(t, data)

    ack = core.attempt("inhand", actor, payload("inhand.import", rev=data.get("rev")), apply, home=home)
    return {"ok": True, "seq": ack["seq"], "entries": sum(len(data[k]) for k in LISTS)}


# ---------------------------------------------------------------- session records and launches

def session_get(conn, sid):
    """(body {launches, record}, seq) of session `sid`, or None."""
    r = conn.execute("SELECT body, seq FROM session WHERE id=?", (sid,)).fetchone()
    return None if r is None else (json.loads(r[0]), r[1])


def _session_body(body) -> dict:
    if not isinstance(body, dict):
        raise Refused("a session body is an object {launches, record}")
    extra = sorted(set(body) - {"launches", "record"})
    if extra:
        raise Refused(f"a session body holds launches and record only, not {', '.join(extra)}")
    launches, record = body.get("launches", []), body.get("record", {})
    if not isinstance(launches, list) or not all(isinstance(x, dict) for x in launches):
        raise Refused("a session's launches is a list of objects")
    if not isinstance(record, dict):
        raise Refused("a session's record is an object")
    return {"launches": launches, "record": record}


def session_put(actor: Actor, sid, body, if_seq, home=None, *, client_id=None, retry=None) -> dict:
    """Session `sid`'s row becomes `body`, in one attempt of kind `session`. A row standing needs if_seq equal to
    its seq (else Stale); a new row takes if_seq None or 0. `client_id`, `retry`: as `save`."""
    if not (is_hook_actor(actor) or (actor and actor.kind in SESSION_WRITERS)):
        raise Refused(f"{_who(actor)} may not write a session record (only "
                      f"{', '.join(sorted(SESSION_WRITERS))} and the store's hook)")
    if not isinstance(sid, str) or not sid.strip():
        raise Refused("a session record names its session")
    b = _session_body(body)

    def apply(t):
        old = t.row("session", {"id": sid})
        if old is not None:
            if if_seq is None:
                raise Refused(f"an edit of session {sid} names no if_seq")
            if int(if_seq) != old["seq"]:
                raise Stale(f"session {sid} at seq {old['seq']}, read at {if_seq}")
        elif if_seq not in (None, 0):
            raise Stale(f"session {sid} has no row, read at {if_seq}")
        t.put("session", {"id": sid}, {"body": core._jdump(b), "seq": t.seq})

    ack = core.attempt("session", actor, payload("session.put", session=sid, launches=len(b["launches"])), apply,
                       home=home, client_id=client_id, retry=retry)
    return {"ok": True, "seq": ack["seq"]}
