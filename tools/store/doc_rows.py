"""Doc rows for the sitting's local records, and the intents of a batch (B6; DESIGN §3 "Local state, M1's list", §4).

Four kinds of `doc` row stand where a file of the sitting stands today:
  progress     id = the sitting      the opening's progress record (tools/hypo/progress.py's record)
  reach        id = the project      {"readings": [...]} (tools/hypo/readings.py's file)
  smoke        id = the project      {"records": {...}} (tools/hypo/smoke.py's file)
  conventions  id `sitting`          {"text": str}, read by the view's part A
Each write is one `core.attempt` of kind `doc`, guarded by the seq the writer read. A body is checked by the old
module's own loader (it reads only a file, so the body is handed to it in a temporary directory, removed at once);
conventions has no old checker and is checked by type only.
At `store` (hypo.record) the old modules read their row by `read` and write it by `change`.

`intend` and `done` keep the batch's intents in table `intent` (`principal intend WHAT | done ID [--left]`)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import uuid

from . import core, journal, roles
from .roles import Actor, Refused, Stale

_TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

KINDS = ("progress", "reach", "smoke", "conventions")
OF_PROJECT = frozenset({"reach", "smoke"})             # id = the project's key in state.json, as a board's
FIXED_ID = {"conventions": "sitting"}
# Writers by kind (WAVE reading W8); the kind's own table, not roles.KINDS. `carry` is made by store/carry.py alone.
WRITERS = {
    "progress": frozenset({"sitting", "principal", "carry"}),
    "smoke": frozenset({"sitting", "principal", "carry"}),
    "reach": frozenset({"sitting", "recorder", "principal", "carry"}),
    "conventions": frozenset({"principal"}),
}
WHAT_MAX = 200
LEFT_AFTER_S = 12 * 3600        # a session silent this long has left its intents (`done ID --left`)
TRIES = 3                                            # of a change another write came before
SITTING_ID = re.compile(r"^[A-Za-z0-9][\w.\-]{0,63}$")
INTENT_ID = re.compile(r"^i[0-9a-f]{12}$")


def _jdump(v) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _sha(b) -> str:
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def _kind_id(kind, id):
    if kind not in KINDS:
        raise Refused(f"no doc kind {kind!r} here ({', '.join(KINDS)})")
    want = FIXED_ID.get(kind)
    if want is not None and id != want:
        raise Refused(f"doc kind {kind} has the one id {want!r}, not {id!r}")
    if kind in OF_PROJECT:
        if not (isinstance(id, str) and id.strip()):
            raise Refused(f"doc kind {kind} is of a project, and none is named")
    elif want is None and not (isinstance(id, str) and SITTING_ID.match(id)):
        raise Refused(f"doc kind {kind}: {id!r} is not a sitting's id")


def _writer(actor: Actor, kind):
    allowed = WRITERS[kind]
    if not (actor and actor.kind and actor.kind in allowed):
        who = f"kind {actor.kind!r}" if actor and actor.kind else "an actor with no kind"
        raise Refused(f"{who} may not write doc kind {kind} (only {', '.join(sorted(allowed))})")
    if kind == "conventions" and not actor.terminal:
        raise Refused("doc kind conventions is written from the principal's own terminal only")


# ---------------------------------------------------------------- the old checkers

def _hypo():
    if _TOOLS not in sys.path:
        sys.path.insert(0, _TOOLS)
    from hypo import progress, readings, smoke
    return progress, readings, smoke


def check(kind, id, body, tmp_root=None) -> None:
    """Refused, with the old checker's reason, unless `body` is a record of `kind` the old module would load from a file
    (`load_file`, which never asks where the record is: the copy checked is no project's).
    `tmp_root`: where the checked copy is written (build8 judge R7: the first import passes a directory under the
    store's s1/fetch, which `fetch_left` counts and `--clean` removes); the system's temporary directory where None."""
    if not isinstance(body, dict):
        raise Refused(f"a {kind} body is a JSON object, not {type(body).__name__}")
    if kind == "conventions":                            # no old checker: type only
        if set(body) != {"text"} or not isinstance(body["text"], str):
            raise Refused('a conventions body is {"text": str} and nothing else')
        return
    progress, readings, smoke = _hypo()
    tmp = tempfile.mkdtemp(prefix="doc-check-", dir=tmp_root)
    try:
        if kind == "progress":
            path = progress.path_of(tmp)
        elif kind == "reach":
            path = os.path.join(tmp, readings.FILE)
        else:
            path = os.path.join(tmp, smoke.FILE)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_jdump(body))
        try:
            if kind == "progress":
                _, other = progress.load_file(tmp, id)
                if other is not None:
                    raise Refused(f"the progress body is the record of sitting {other!r}, not of {id!r}")
            elif kind == "reach":
                readings.load_file(path)
            else:
                smoke.load_file(tmp)
        except (progress.Refused, readings.Refused, smoke.Refused) as e:
            raise Refused(str(e).replace(path, f"the {kind} body"))
    finally:
        shutil.rmtree(tmp, True)


# ---------------------------------------------------------------- read and write

def get(conn, kind, id):
    """(body, seq) of the row, or None."""
    _kind_id(kind, id)
    r = conn.execute("SELECT body, seq FROM doc WHERE owner=? AND kind=? AND id=?",
                     (core.DEFAULT_OWNER, kind, id)).fetchone()
    if r is None:
        return None
    return json.loads(r[0]), r[1]


def _write(actor, kind, id, body, if_seq, new_only, home, client_id=None, retry=None):
    _kind_id(kind, id)
    _writer(actor, kind)
    check(kind, id, body)
    text = _jdump(body)
    key = {"owner": core.DEFAULT_OWNER, "kind": kind, "id": id}

    def apply(t):
        old = t.row("doc", key)
        if old is None:
            if if_seq is not None:
                raise Refused(f"doc {kind} {id} stands nowhere; a new row names no if_seq (given {if_seq})")
            t.put("doc", key, {"rev": 1, "body": text, "seq": t.seq})
            return
        if new_only:
            raise Refused(f"doc {kind} {id} already stands (seq {old['seq']}); an import makes a new row only")
        if if_seq is None or int(if_seq) != old["seq"]:
            read = "as new" if if_seq is None else f"at {if_seq}"
            raise Stale(f"doc {kind} {id} at seq {old['seq']}, read {read}")
        t.put("doc", key, {"rev": (old["rev"] or 0) + 1, "body": text, "seq": t.seq})

    payload = _jdump({"doc": kind, "id": id, "if_seq": if_seq, "body_sha": _sha(text),
                      "import": bool(new_only)}).encode()
    return core.attempt("doc", actor, payload, apply, home=home, client_id=client_id, retry=retry)


def put(actor: Actor, kind, id, body, if_seq, home=None, client_id=None, retry=None) -> dict:
    """One write of the row: a new row with if_seq None; an existing one at the seq read, else Stale. `client_id`
    names the attempt; `retry`, an earlier attempt's id, takes over its journal line, so that none is left open."""
    return _write(actor, kind, id, body, if_seq, False, home, client_id, retry)


def read(kind, id, home=None):
    """(body, seq) of the row, or None, on a connection of its own; StoreFail where the store cannot be read."""
    try:
        conn = core.open_store(home, "ro")
        try:
            return get(conn, kind, id)
        finally:
            conn.close()
    except (sqlite3.Error, ValueError) as e:
        raise core.StoreFail(f"the store cannot be read: {e}")


def change(kind, id, make, command, home=None):
    """An old tool's load, change and save, by the actor of the call: `make(body or None)` gives the new body, or None
    where there is nothing to write. The ack, or None. Another write between the two: read and made again, TRIES
    times in all on the one journal line, then Stale. `command`: how the tool is run with a call record."""
    actor = roles.resolve_actor()
    if actor.kind is None:
        raise Refused(f"the record is in the store, which takes no write from a call with no kind: run it as "
                      f"`principal {command} …`")
    aid, again = "a" + uuid.uuid4().hex[:12], None
    for n in range(TRIES):
        got = read(kind, id, home)
        try:
            body = make(got[0] if got else None)
        except Exception:
            _left_open(again)
            raise
        if body is None:
            _left_open(again)
            return None
        try:
            return put(actor, kind, id, body, got[1] if got else None, home=home,
                       client_id=None if again else aid, retry=again)
        except Stale:
            again = aid
    raise Stale(f"another write came between the read and the write {TRIES} times; nothing was written: read again "
                f"and try once more (attempt {aid})")


def _left_open(aid):
    if aid:
        print(f"attempt {aid}, made before the record was read again, stands open: withdraw it", file=sys.stderr)


def import_file(actor: Actor, kind, id, path, home=None) -> dict:
    """Today's file into a new row (refused when the row stands). conventions reads the file as text."""
    try:
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, ValueError) as e:
        raise Refused(f"{path} cannot be read: {e}")
    if kind == "conventions":
        body = {"text": raw}
    else:
        try:
            body = json.loads(raw)
        except ValueError as e:
            raise Refused(f"{path} is not JSON: {e}")
    return _write(actor, kind, id, body, None, True, home)


def export(conn, kind, id) -> dict:
    """The row in today's file shape (conventions: {"text": str}). Refused when the row stands nowhere."""
    got = get(conn, kind, id)
    if got is None:
        raise Refused(f"no doc {kind} {id}")
    return got[0]


# ---------------------------------------------------------------- intents of a batch

def intend(actor: Actor, what, home=None) -> dict:
    """One `intent` row of the actor's session: {ok, id, seq}."""
    roles.require_command(actor, "intend")
    if not isinstance(what, str) or not what.strip():
        raise Refused("an intent says what, in words")
    if "\n" in what or "\r" in what:
        raise Refused("an intent is one line")
    if len(what) > WHAT_MAX:
        raise Refused(f"an intent is at most {WHAT_MAX} characters, not {len(what)}")
    if not actor.session or actor.session == "unknown":
        raise Refused("an intent is of a known session")
    iid = "i" + uuid.uuid4().hex[:12]

    def apply(t):
        if t.row("intent", {"id": iid}) is not None:
            raise Refused(f"intent {iid} already stands")
        t.put("intent", {"id": iid}, {"session": actor.session, "what": what, "seq": t.seq})

    ack = core.attempt("intend", actor, _jdump({"intend": iid, "what_sha": _sha(what)}).encode(), apply, home=home)
    return {"ok": True, "id": iid, "seq": ack["seq"]}


def _session_live(conn, session, home) -> bool:
    """Whether `session` wrote to the store, or had a call of `principal` recorded by the hook, within LEFT_AFTER_S."""
    since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - LEFT_AFTER_S))
    if conn.execute("SELECT 1 FROM txn WHERE session=? AND at>=? LIMIT 1", (session, since)).fetchone():
        return True
    try:
        calls = journal.calls(home).read()
    except OSError as e:
        raise Refused("the call record cannot be read (%s): whether that session still runs cannot be told"
                      % type(e).__name__)
    return any(r and r.get("session") == session and str(r.get("at") or "") >= since for r in calls)


def done(actor: Actor, id, home=None, left=False) -> dict:
    """The intent `id` of the actor's session marked done: {ok, id, seq}. `left` (`done ID --left`): an intent that
    another session left open, closed for it once that session has been silent LEFT_AFTER_S; its words are in no
    answer and no refusal, for the asker may be one who may not see them."""
    roles.require_command(actor, "done")
    if left:
        roles.require_command(actor, "done-left")
    if not (isinstance(id, str) and INTENT_ID.match(id)):
        raise Refused(f"{id!r} is not an intent's id")

    def apply(t):
        r = t.row("intent", {"id": id})
        if r is None:
            raise Refused(f"no intent {id}")
        if left and r["session"] == actor.session:
            raise Refused(f"not-left: intent {id} is of this session: principal done {id}")
        if not left and r["session"] != actor.session:
            raise Refused(f"intent {id} is of session {r['session']}, not {actor.session}")
        if r["done_seq"] is not None:
            raise Refused(f"intent {id} was done at seq {r['done_seq']}")
        if left and _session_live(t.c, r["session"], home):
            raise Refused(f"intent-live: the session of intent {id} wrote or called within "
                          f"{LEFT_AFTER_S // 3600} hours; it is not left")
        t.put("intent", {"id": id}, {"done_seq": t.seq, "seq": t.seq})

    payload = {"done": id, "left": True} if left else {"done": id}
    ack = core.attempt("done", actor, _jdump(payload).encode(), apply, home=home)
    return {"ok": True, "id": id, "seq": ack["seq"]}


def open_intents(conn, session) -> list[dict]:
    """The session's intents not yet done, oldest first."""
    return [{"id": r[0], "what": r[1], "seq": r[2]} for r in conn.execute(
        "SELECT id, what, seq FROM intent WHERE session=? AND done_seq IS NULL ORDER BY seq, id", (session,))]
