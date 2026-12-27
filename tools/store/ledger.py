"""The ledger of what the main conversation holds (RELEVANCE §3; DESIGN §3 Relevance).

A ledger row (session, epoch, part, key, seq) says the part `part`, whose stamp `[view <part> seq N sha 8]` went into
the main conversation, carried `key` (an A item id, `conventions:*`, `n:<rid>` a name, `l:<rid>` a lead) as the copy
of store seq `seq`. Read-only here: the rows are written by hook_view's single `delivery` write.

held(conn, session, epoch, key) -> bool; held_seq(...) -> int|None (the newest copy's seq).
check_transcript(path, rows) -> {ok, missing:[part], why}: each row names a part with its stamp seq and sha; the
stamp must be found in a hook output of SessionStart, UserPromptSubmit or PostToolUse (the role act's delivery) on
the transcript's live branch since its last compaction boundary, within the first 10,000 characters of that output
(R1: only the beginning is kept). A stamp seen with another sha, or an unreadable transcript, is doubt: not ok.
A part sent in pieces has one key `piece:<k>` a piece sent, its other keys only once the last piece went; a part that
names nothing has the one key `part:<part>`. So the ledger alone says which stored parts were sent, and how far.
keys_of(conn, part, text) -> [key]: the keys a stored part carries, read back from its text (the stored view keeps
text and sha only)."""
from __future__ import annotations

import json
import re

HOOK_EVENTS = ("SessionStart", "UserPromptSubmit", "PostToolUse")
KEPT_CHARS = 10000
STAMP = re.compile(r"\[view (?P<part>[A-Za-z0-9-]+) seq (?P<seq>\d+) sha (?P<sha>[0-9a-f]{8})"
                   r"(?: piece (?P<k>\d+)/(?P<n>\d+))?\]")
_ID = re.compile(r"^\s*\[([^\]\s]+)\] ")


def rows(conn, session, epoch) -> list:
    cur = conn.execute("SELECT part, key, seq FROM ledger WHERE session=? AND epoch=? ORDER BY part, key",
                       (session, epoch))
    return [{"part": p, "key": k, "seq": s} for p, k, s in cur.fetchall()]


def held_seq(conn, session, epoch, key):
    r = conn.execute("SELECT max(seq) FROM ledger WHERE session=? AND epoch=? AND key=?",
                     (session, epoch, key)).fetchone()
    return None if r is None or r[0] is None else int(r[0])


def held(conn, session, epoch, key) -> bool:
    return conn.execute("SELECT 1 FROM ledger WHERE session=? AND epoch=? AND key=? LIMIT 1",
                        (session, epoch, key)).fetchone() is not None


def own_key(key) -> bool:
    """Whether `key` only says that a part, or a piece of it, was sent, and names nothing of the graph."""
    return str(key).startswith(("piece:", "part:"))


def pieces_of(keys) -> list:
    """The numbers of the pieces sent, from one part's keys; [] for a part sent in one text."""
    return sorted(int(k[6:]) for k in keys if k.startswith("piece:"))


# ---------------------------------------------------------------- keys of a stored part

def _rid(conn, nid):
    r = conn.execute("SELECT rid FROM node WHERE owner='principal' AND id=?", (nid,)).fetchone()
    return r[0] if r else None


def keys_of(conn, part, text) -> list:
    """The ledger keys a part's text carries (view.py's formats: A lines `[id] ...` and `conventions: ...`; B names
    `[id] headline (...)` and `traditions: ids`; C leads `[id] question voice V` at no indent; ai `rid N parent M`)."""
    out = []
    lines = (text or "").splitlines()
    kind = part.split("-", 1)[0]
    for ln in lines:
        if ln.startswith("[view "):
            continue
        if kind == "A":
            if ln.startswith("conventions: "):
                out.append("conventions:none" if ln == "conventions: none" else "conventions:sitting")
                continue
            m = _ID.match(ln)
            if m and not ln.startswith(" "):
                out.append(m.group(1))
        elif kind == "B":
            if ln.startswith("traditions: "):
                for nid in ln[len("traditions: "):].split():
                    rid = None if nid == "none" else _rid(conn, nid)
                    if rid is not None:
                        out.append(f"n:{rid}")
                continue
            m = _ID.match(ln)
            if m and not ln.rstrip().endswith("] see above"):
                rid = _rid(conn, m.group(1))
                if rid is not None:
                    out.append(f"n:{rid}")
        elif kind == "C":
            m = _ID.match(ln)
            if m and not ln.startswith(" "):
                rid = _rid(conn, m.group(1))
                if rid is not None:
                    out.append(f"l:{rid}")
        elif kind == "ai":
            m = re.match(r"^rid (\d+) parent ", ln)
            if m:
                out.append(f"n:{m.group(1)}")
    seen, uniq = set(), []
    for k in out:
        if k not in seen:
            seen.add(k)
            uniq.append(k)
    return uniq


# ---------------------------------------------------------------- the transcript

def _context(att) -> str:
    c = att.get("content")
    if c is None:
        c = att.get("stdout")
    if isinstance(c, list):
        c = "\n".join(x if isinstance(x, str) else json.dumps(x) for x in c)
    if not isinstance(c, str):
        c = "" if c is None else json.dumps(c)
    try:
        j = json.loads(c)
    except ValueError:
        return c
    if isinstance(j, dict):
        hso = j.get("hookSpecificOutput") or {}
        if isinstance(hso, dict) and isinstance(hso.get("additionalContext"), str):
            return hso["additionalContext"]
    return c


def _event(att) -> str:
    ev = str(att.get("hookEvent") or att.get("hookName") or "")
    return ev.split(":", 1)[0]


def live_outputs(path) -> list:
    """The hook outputs (text) of HOOK_EVENTS on the live branch since the last compaction boundary, oldest first.
    The live branch: from the last entry that is not a sidechain, back by parentUuid (logicalParentUuid)."""
    entries, last = {}, None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or not e.get("uuid"):
                continue
            entries[e["uuid"]] = e
            if not e.get("isSidechain"):
                last = e["uuid"]
    chain, seen, u = [], set(), last
    while u and u not in seen and u in entries:
        seen.add(u)
        e = entries[u]
        if e.get("type") == "system" and e.get("subtype") == "compact_boundary":
            break
        chain.append(e)
        u = e.get("parentUuid") or e.get("logicalParentUuid")
    out = []
    for e in reversed(chain):
        att = e.get("attachment")
        if isinstance(att, dict) and _event(att) in HOOK_EVENTS:
            out.append(_context(att))
    return out


def stamps(path) -> list:
    """[(part, seq, sha8, kept, piece)] of every view stamp on the live branch; kept False past KEPT_CHARS; piece None
    for a part in one text."""
    found = []
    for text in live_outputs(path):
        for m in STAMP.finditer(text):
            found.append((m.group("part"), int(m.group("seq")), m.group("sha"), m.end() <= KEPT_CHARS,
                          int(m.group("k")) if m.group("k") else None))
    return found


def check_transcript(path, rows) -> dict:
    """rows: [{part, seq, sha256[, pieces]}] (seq and sha256 those of the part's stamp; pieces the numbers sent). ok
    only when every part's stamp, and every piece's, is found, kept, with its sha. `unread`: the transcript could not be
    read at all, so nothing in it speaks for or against a part."""
    if not path:
        return {"ok": False, "missing": sorted({r["part"] for r in rows}), "why": "no transcript path",
                "unread": True}
    try:
        got = stamps(path)
    except (OSError, UnicodeError) as e:
        return {"ok": False, "missing": sorted({r["part"] for r in rows}), "why": f"transcript unreadable: {e}",
                "unread": True}
    missing, whys = [], []
    for r in rows:
        part, seq, sha = r["part"], r.get("seq"), (r.get("sha256") or r.get("sha") or "")[:8]
        mine = [g for g in got if g[0] == part and (seq is None or g[1] == int(seq))]
        good = [g for g in mine if g[2] == sha and g[3]]
        lost = [k for k in r.get("pieces") or [] if not any(g[4] == k for g in good)]
        if good and not lost:
            continue
        if part not in missing:
            missing.append(part)
        if good:
            whys.append(f"{part} piece {lost[0]} not on the live branch")
        elif any(g[2] != sha for g in mine):
            whys.append(f"{part} seen with another sha")
        elif mine:
            whys.append(f"{part} past {KEPT_CHARS} characters")
        else:
            whys.append(f"{part} not on the live branch")
    return {"ok": not missing, "missing": missing, "why": "; ".join(whys), "unread": False}
