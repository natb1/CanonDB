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
Pre hook refuses every tool call that runs `principal hook` (hook.py).

B4 (wave 3), the first step of RELEVANCE §3:
on_prompt(payload, env) -> str|None, called by `principal hook prompt` (UserPromptSubmit): the subject (RELEVANCE §1),
then only what the main conversation does not hold: C ranked by the subject on the epoch's first prompt, a changed
line of A, a changed name or lead held as `[id] replaces the copy of seq N`. The ledger is checked against the
transcript first; any doubt sends the whole stored view again and rewrites the epoch's ledger. One store write
(`delivery`): subject, ledger, the delta part's view row (part `P<seq>`), log rows `shown`. Its failure is said
(`ledger not written: why`), never stops the delivery. `compact` also clears the epoch's ledger (same single write).
A stored part's stamp is `[view <part> seq N sha 8] items n`. No relative time anywhere."""
from __future__ import annotations

import sqlite3

import hashlib
import json

from . import core, ledger, paths, view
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


PROMPT_MAX = 9000


def stamp(row) -> str:
    return "[view %s seq %s sha %s]" % (row["part"], row["seq"], (row.get("sha256") or "")[:8])


def _items(row) -> str:
    n = row.get("items")
    return "" if n is None else " items %d" % n


def part_texts(rows) -> list:
    """Each stored part as delivered text: the part, then its stamp line; every text under PART_MAX."""
    out = []
    for r in rows:
        st = stamp(r)
        text = r.get("text") or ""
        room = PART_MAX - 1 - len(st) - len(" piece 999/999") - 1
        its = _items(r)
        room -= len(its)
        if len(text) + 1 + len(st) + len(its) < PART_MAX:
            out.append(text + "\n" + st + its)
            continue
        pieces = [text[i:i + room] for i in range(0, len(text), room)]
        for k, p in enumerate(pieces, 1):
            out.append(p + "\n" + st[:-1] + " piece %d/%d]" % (k, len(pieces)) + its)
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
    rows = base_rows(conn, session, epoch, vkind)
    if not rows:
        return "%s: role %s, epoch %s, has no stored view" % (VIEW_NOT_LOADED, kind, epoch)
    return "\n\n".join(part_texts(rows))


def is_delta(part) -> bool:
    return str(part).startswith("P")


def base_rows(conn, session, epoch, vkind) -> list:
    """The role act's stored parts (no prompt delta `P<seq>`), each with its item count."""
    rows = [r for r in view.stored_view(conn, session, epoch, vkind) if not is_delta(r["part"])]
    for r in rows:
        r["keys"] = ledger.keys_of(conn, r["part"], r.get("text"))
        r["items"] = len(r["keys"])
    return rows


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
            c = _open(home)
            try:
                text = deliver(c, session, epoch)
            finally:
                c.close()
            if text is None or text.startswith(VIEW_NOT_LOADED):
                return text
            why = _clear_ledger(session, epoch, home)
            return text if why is None else text + "\nledger not written: " + why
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


# ---------------------------------------------------------------- B4: the prompt (RELEVANCE §3, first step)

def _fold(text) -> str:
    return " ".join(str(text or "").split())


def _sha(text) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _me(session, kind=None) -> Actor:
    return Actor(kind=kind, session=session, call=None, agent_id=None, terminal=False)


def _clear_ledger(session, epoch, home):
    """compact: the epoch's ledger rows and prompt parts dropped, one write; None, or why it was not written."""
    def apply(t):
        for part, key in t.c.execute("SELECT part, key FROM ledger WHERE session=? AND epoch=?",
                                     (session, epoch)).fetchall():
            t.drop("ledger", {"session": session, "epoch": epoch, "part": part, "key": key})
        for kind, part in t.c.execute("SELECT kind, part FROM view WHERE session=? AND epoch=? AND part LIKE 'P%'",
                                      (session, epoch)).fetchall():
            t.drop("view", {"session": session, "epoch": epoch, "kind": kind, "part": part})
    try:
        c = _open(home)
        try:
            n = c.execute("SELECT (SELECT count(*) FROM ledger WHERE session=? AND epoch=?) + (SELECT count(*) FROM"
                          " view WHERE session=? AND epoch=? AND part LIKE 'P%')",
                          (session, epoch, session, epoch)).fetchone()[0]
        finally:
            c.close()
        if not n:
            return None                                   # nothing held: no write
        core.attempt("delivery", _me(session), json.dumps({"delivery": "compact", "session": session,
                                                           "epoch": epoch}).encode(), apply, home=home)
        return None
    except (StoreFail, core.Refused, core.Stale, sqlite3.Error, OSError) as e:
        return str(e)


def subject_text(conn, session, prompt):
    """RELEVANCE §1: the question this session last put (its last draft-question turn), until an answer turn of
    the same question closes it, with the prompt; else the prompt; None with neither."""
    prompt = (prompt or "").strip()
    r = conn.execute("SELECT t.question_sha, x.body FROM turn t LEFT JOIN turn_text x ON x.sha=t.output_sha"
                     " WHERE t.kind='draft-question' AND t.session=? ORDER BY coalesce(t.seq, 0) DESC, t.rowid DESC"
                     " LIMIT 1", (session,)).fetchone()
    q = None
    if r and r[1]:
        answered = conn.execute("SELECT 1 FROM turn WHERE kind='answer' AND question_sha=? LIMIT 1",
                                (r[0],)).fetchone()
        q = None if answered else r[1].strip()
    if q and prompt:
        return q + "\n" + prompt
    return q or prompt or None


def _open_subject(conn, session):
    return conn.execute("SELECT rid, text FROM subject WHERE session=? AND closed IS NULL AND text<>'unknown'"
                        " ORDER BY rid DESC LIMIT 1", (session,)).fetchone()


def _node(conn, rid):
    return conn.execute("SELECT id, side, seq, state FROM node WHERE rid=?", (rid,)).fetchone()


def _held_map(rows):
    """key -> (part, seq) of its newest copy."""
    out = {}
    for r in rows:
        k, s = r["key"], r["seq"] or 0
        if k not in out or s >= out[k][1]:
            out[k] = (r["part"], s)
    return out


def _plan(conn, session, epoch, vkind, base, lrows, subject, whole, seq, a=True):
    """What to send: {texts, part, ptext, pkeys, base_keys, shown, named}. Built from one read at store seq `seq`."""
    texts = {r["part"]: r.get("text") or "" for r in base}
    seed = whole or not lrows
    if seed:
        held = {}
        for r in base:
            for k in r["keys"]:
                held[k] = (r["part"], r["seq"])
    else:
        held = _held_map(lrows)
        for part in {p for p, _ in held.values()} - set(texts):
            row = conn.execute("SELECT text FROM view WHERE session=? AND epoch=? AND kind=? AND part=?",
                               (session, epoch, vkind, part)).fetchone()
            texts[part] = row[0] if row and row[0] else ""
    lines_of = {p: set(t.splitlines()) for p, t in texts.items()}
    a_lines, rest = [], []                                  # rest: (keys, text, name for "named only")
    if vkind == "user" and a:                              # part A to the sitting only (JUDGE S0-3 R9)
        items = view.a_items(conn)
        for it in items:
            h = held.get(it["key"])                         # R2: a text of several lines, line by line
            if h is None or not all(ln in lines_of.get(h[0], ()) for ln in it["text"].splitlines()):
                a_lines.append((it["key"], it["text"]))
        now = {it["key"] for it in items}                   # R3: a held A row no longer open is said closed,
        for k in sorted(held):                              # once per copy held (a re-sent view says it again)
            if k.startswith(("n:", "l:", "x:", "w:", "conventions:")) or k in now or ("x:" + k) in held:
                continue
            a_lines.append(("x:" + k, f"[{k}] closed"))
    if vkind == "user":                                     # R3: a live user node whose name was never sent
        for r in view._user_rids(conn, "all"):
            if f"n:{r}" not in held:
                n = _node(conn, r)
                rest.append(([f"n:{r}"], view.render_name(conn, r, 0), n[0] if n else str(r)))
    if vkind == "user":
        if subject and not any(k.startswith("l:") for k in held):
            cp = [p for p in view.build_view(conn, "user", "all", subject=subject, seq=seq) if p["part"] == "C-001"]
            if cp and cp[0]["keys"]:
                ids = [(_node(conn, int(k[2:])) or [k])[0] for k in cp[0]["keys"]]
                rest.append((list(cp[0]["keys"]), cp[0]["text"], " ".join(ids)))
    for k, (_part, hseq) in sorted(held.items()):
        if not (k.startswith("n:") or k.startswith("l:")):
            continue
        n = _node(conn, int(k[2:]))
        if n is None or (n[1] == "tradition" and k.startswith("n:")) or vkind != "user" or (n[2] or 0) <= hseq:
            continue
        head = f"[{n[0]}] replaces the copy of seq {hseq}"
        if n[3] == "withdrawn":
            body = head + ": withdrawn"
        else:
            body = head + "\n" + (view.render_name(conn, int(k[2:]), 0) if k.startswith("n:")
                                  else view.render_lead(conn, int(k[2:])))
        rest.append(([k], body, n[0]))
    send_base = list(base) if whole else []
    base_a = [r for r in send_base if r["part"].startswith("A")]
    base_rest = [r for r in send_base if not r["part"].startswith("A")]
    size = sum(len(r.get("text") or "") + 80 for r in send_base) + sum(len(t) + 1 for _, t in a_lines) \
        + sum(len(t) + 1 for _, t, _ in rest) + 80
    named = []
    if size > PROMPT_MAX:                                   # A first; the rest named only
        named = [r["part"] for r in base_rest] + [nm for _, _, nm in rest]
        base_rest, rest = [], []
    plines = [t for _, t in a_lines] + [t for _, t, _ in rest]
    if named:
        plines.append("over %d characters, named only (principal show ID): %s" % (PROMPT_MAX, " ".join(named)))
    pkeys = [k for k, _ in a_lines] + [k for ks, _, _ in rest for k in ks]
    sent_base = base_a + base_rest
    base_keys = [(r["part"], k, r["seq"]) for r in (sent_base if whole else base) for k in r["keys"]] if seed else []
    shown = sorted({int(k[2:]) for k in pkeys + [k for _, k, _ in base_keys if whole]
                    if k.startswith(("n:", "l:"))})
    return {"base": sent_base, "ptext": "\n".join(plines), "pkeys": pkeys, "base_keys": base_keys,
            "shown": shown, "seed": seed, "whole": whole}


def _deliver_write(session, epoch, vkind, role_kind, subject, plan, part, seq, home):
    """The one `delivery` write. Returns None, or why it was not written."""
    now = core.now()

    def apply(t):
        if plan["seed"]:
            for p, k in t.c.execute("SELECT part, key FROM ledger WHERE session=? AND epoch=?",
                                    (session, epoch)).fetchall():
                t.drop("ledger", {"session": session, "epoch": epoch, "part": p, "key": k})
            for vk, p in t.c.execute("SELECT kind, part FROM view WHERE session=? AND epoch=? AND part LIKE 'P%'",
                                     (session, epoch)).fetchall():
                t.drop("view", {"session": session, "epoch": epoch, "kind": vk, "part": p})
            for p, k, s in plan["base_keys"]:
                t.put("ledger", {"session": session, "epoch": epoch, "part": p, "key": k}, {"seq": s})
        if subject is not None:
            o = _open_subject(t.c, session)
            if o is None or _fold(o[1]) != _fold(subject):
                if o is not None:
                    t.put("subject", {"rid": o[0]}, {"closed": now})
                rid = t.c.execute("SELECT coalesce(max(rid), 0) + 1 FROM subject").fetchone()[0]
                t.put("subject", {"rid": rid}, {"session": session, "text": subject, "opened": now})
        if part is not None:
            if t.row("view", {"session": session, "epoch": epoch, "kind": vkind, "part": part}) is not None:
                raise core.Refused(f"part {part} is already stored")
            t.put("view", {"session": session, "epoch": epoch, "kind": vkind, "part": part},
                  {"seq": seq, "text": plan["ptext"], "sha256": _sha(plan["ptext"])})
            for k in plan["pkeys"]:
                t.put("ledger", {"session": session, "epoch": epoch, "part": part, "key": k}, {"seq": seq})
        if plan["shown"]:
            subj = core._log_subject(t, session)
            for rid in plan["shown"]:
                side = t.c.execute("SELECT side FROM node WHERE rid=?", (rid,)).fetchone()
                t.c.execute("INSERT OR IGNORE INTO log(subject, node, act, actor, side, seal, seq)"
                            " VALUES(?,?,'shown',?,?,'',?)", (subj, rid, role_kind, side and side[0], t.seq))

    try:
        core.attempt("delivery", _me(session, role_kind),
                     json.dumps({"delivery": part or "subject", "session": session, "epoch": epoch, "seq": seq,
                                 "whole": plan["whole"]}).encode(), apply, home=home)
        return None
    except (StoreFail, core.Refused, core.Stale, sqlite3.Error, OSError) as e:
        return str(e)


def _needs_write(conn, session, plan, subject):
    if plan["ptext"] or plan["base_keys"]:
        return True
    if subject is None:
        return False
    o = _open_subject(conn, session)
    return o is None or _fold(o[1]) != _fold(subject)


def on_prompt(payload, env) -> str | None:
    payload = payload or {}
    if payload.get("agent_id"):
        return None                                        # a helper's prompt moves nothing
    home = _home(env)
    if not store_here(home):
        return None
    session = _session(payload)
    if not session:
        return None
    try:
        c = _open(home)
    except (StoreFail, sqlite3.Error, OSError) as e:
        return "%s: %s" % (STORE_UNREACHABLE, e)
    try:
        epoch = core.current_epoch(c, session)
        role_kind = _role(c, session, epoch) if epoch else None
        vkind = view.ROLE_VIEW.get(role_kind) if role_kind else None
        if vkind is None:
            return None
        base = base_rows(c, session, epoch, vkind)
        if not base:
            return "%s: role %s, epoch %s, has no stored view" % (VIEW_NOT_LOADED, role_kind, epoch)
        subject = subject_text(c, session, payload.get("prompt"))
        lrows = ledger.rows(c, session, epoch)
        if lrows:
            parts = sorted({r["part"] for r in lrows})
            vrows = {r["part"]: r for r in view.stored_view(c, session, epoch, vkind)}
            check = [{"part": p, "seq": vrows[p]["seq"], "sha256": vrows[p]["sha256"]} if p in vrows
                     else {"part": p, "seq": -1, "sha256": ""} for p in parts]
        else:
            check = [{"part": r["part"], "seq": r["seq"], "sha256": r["sha256"]} for r in base]
        got = ledger.check_transcript(payload.get("transcript_path"), check)
        whole = not got["ok"]
        seq = c.execute("SELECT coalesce(max(seq), 0) FROM txn").fetchone()[0]
        plan = _plan(c, session, epoch, vkind, base, lrows, subject, whole, seq, a=(role_kind == "sitting"))
        write = _needs_write(c, session, plan, subject)
    except sqlite3.Error as e:
        return "%s: %s" % (STORE_UNREACHABLE, e)
    finally:
        c.close()
    part = "P%d" % seq if plan["ptext"] else None
    out = []
    if whole:
        out.append("view sent whole: %s" % (got.get("why") or "doubt"))
        out += part_texts(plan["base"])
    if part:
        pst = {"part": part, "seq": seq, "sha256": _sha(plan["ptext"]), "items": len(plan["pkeys"])}
        out.append(plan["ptext"] + "\n" + stamp(pst) + _items(pst))
    why = _deliver_write(session, epoch, vkind, role_kind, subject, plan, part, seq, home) if write else None
    if why is not None:
        out.append("ledger not written: " + why)
    return "\n\n".join(out) if out else None
