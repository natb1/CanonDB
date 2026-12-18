"""The role act's start view and the epochs, for the store's hooks (DESIGN §3 Epoch; PRIMING §1, §2; RELEVANCE §3).

on_start(payload, env) -> str|None, called by `principal hook start` (SessionStart):
- `startup`: opens epoch 1 when the session has none. A role already recorded for the session's current epoch (a
  confined launch, which took its role before the harness's start) is delivered then: confined start only on `startup`.
- `clear`: closes the epoch and opens the next; the new epoch has no role, so nothing is delivered.
- `compact`: opens no epoch; re-delivers the stored view of the current epoch's role, byte for byte.
- `resume`: as a prompt; wave 1 delivers nothing new.
on_role(payload, call_rec, env) -> str|None, called by `principal hook post` after a main session's `principal role`:
the stored view of (session, current epoch), each part under 10,000 characters and ending with its stamp line
`[view <part> seq <N> sha <8>]`; an over-long part is cut into pieces, each with the stamp (and `piece i/n`).
No view stored for a role that has one: `VIEW NOT LOADED`. The store cannot be opened: `STORE UNREACHABLE`.
Read-only but for the epoch acts: no ledger, log or subject rows (B4). No store here at all (state.json names no
store_id and no call record; the plugin's registry may share state.json): None. Nothing here asks who runs it: the
Pre hook refuses every tool call that runs `principal hook` (hook.py)."""
from __future__ import annotations

import sqlite3

from . import core, paths, view
from .hook import store_here
from .roles import Actor, StoreFail

PART_MAX = 10000
HOOK_BUSY_MS = 200
VIEW_NOT_LOADED = "VIEW NOT LOADED"
STORE_UNREACHABLE = "STORE UNREACHABLE"


def _home(env):
    return paths.home(env=env)


def _open(home):
    return core.open_store(home, "ro", busy_ms=HOOK_BUSY_MS)


def stamp(row) -> str:
    return "[view %s seq %s sha %s]" % (row["part"], row["seq"], (row.get("sha256") or "")[:8])


def part_texts(rows) -> list:
    """Each stored part as delivered text: the part, then its stamp line; every text under PART_MAX."""
    out = []
    for r in rows:
        st = stamp(r)
        text = r.get("text") or ""
        room = PART_MAX - 1 - len(st) - len(" piece 999/999") - 1
        if len(text) + 1 + len(st) < PART_MAX:
            out.append(text + "\n" + st)
            continue
        pieces = [text[i:i + room] for i in range(0, len(text), room)]
        for k, p in enumerate(pieces, 1):
            out.append(p + "\n" + st[:-1] + " piece %d/%d]" % (k, len(pieces)))
    return out


def _role(conn, session, epoch):
    r = conn.execute("SELECT kind FROM session_role WHERE session=? AND epoch=?", (session, epoch)).fetchone()
    return r[0] if r else None


def deliver(conn, session, epoch) -> str | None:
    """The stored view of the epoch's role as text; None when no role (or a role with no view by design)."""
    kind = _role(conn, session, epoch)
    if kind is None:
        return None
    vkind = view.ROLE_VIEW.get(kind)
    if vkind is None:
        return None                                       # consult, bootstrap, interview: no view at the act
    rows = view.stored_view(conn, session, epoch, vkind)
    if not rows:
        return "%s: role %s, epoch %s, has no stored view" % (VIEW_NOT_LOADED, kind, epoch)
    return "\n\n".join(part_texts(rows))


def _session(payload, call_rec=None):
    return (call_rec or {}).get("session") or (payload or {}).get("session_id")


def on_start(payload, env) -> str | None:
    home = _home(env)
    if not store_here(home):
        return None
    session = _session(payload)
    source = (payload or {}).get("source") or "startup"
    if not session:
        return None
    try:
        c = _open(home)
    except (StoreFail, sqlite3.Error, OSError) as e:
        return "%s: %s" % (STORE_UNREACHABLE, e)
    try:
        epoch = core.current_epoch(c, session)
    finally:
        c.close()
    me = Actor(kind=None, session=session, call=None, agent_id=None, terminal=False)
    try:
        if source == "startup":
            if not epoch:
                core.open_epoch(me, "startup", home=home)
                return None                                # a fresh session holds no role yet
            # a confined launch: the role was taken before the harness's start; delivered now, and only now
        elif source == "clear":
            core.open_epoch(me, "clear", home=home)
            return None
        elif source == "compact":
            if not epoch:
                return None
        else:                                              # resume, and any other source: as a prompt
            return None
        c = _open(home)
        try:
            return deliver(c, session, core.current_epoch(c, session))
        finally:
            c.close()
    except (StoreFail, sqlite3.Error, OSError) as e:
        return "%s: %s" % (STORE_UNREACHABLE, e)


def on_role(payload, call_rec, env) -> str | None:
    if (call_rec or {}).get("agent_id"):
        return None                                        # a helper's role act is refused upstream
    home = _home(env)
    session = _session(payload, call_rec)
    if not session:
        return None
    try:
        c = _open(home)
    except (StoreFail, sqlite3.Error, OSError) as e:
        return "%s: %s" % (STORE_UNREACHABLE, e)
    try:
        epoch = core.current_epoch(c, session)
        if _role(c, session, epoch) is None:
            return "%s: no role recorded for epoch %s" % (VIEW_NOT_LOADED, epoch)
        return deliver(c, session, epoch)
    except sqlite3.Error as e:
        return "%s: %s" % (STORE_UNREACHABLE, e)
    finally:
        c.close()
