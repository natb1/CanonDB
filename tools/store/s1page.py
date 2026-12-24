"""The page's state and the open lines in the one first import (item 44; build8 S1REST-DESIGN §1-§4 as build9
PAGE-DELTA §2-§4 changes them).

The speaker lists the page's `ordo` and `lines` collections inside a capture window; the hook
`hooks/page-capture.py` writes what each call returned into `store/s1/page/<session>/<nonce>/` (records `c-`, `w-`,
`d-` named by the call, bodies `b-<sha256>.json` copied from the files the tool saved). This module opens the window,
reads those records only (P5: no other path is ever opened for a body), runs the guards in their order (P4, shape,
P7, P0, P1, P6, P3, P2; the first refusal wins), builds the rows, digests them for the report (R1), puts them inside
the import's transaction, and removes what the capture left.

Every refusal is a `first_import.Fault` whose class word is one of `WORDS` (with a count, or `(<why>)` for
`page-not-captured`); paths and details go to the report only. Nothing here prints, and no body leaves this module
but as a row of the store."""
from __future__ import annotations

import collections
import errno
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import sqlite3
import stat
import sys
import time

from . import core, paths

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: seconds a window takes reads (P4, the hook) and writes (the hook, `recheck`); the hook holds the same two values
AGE = 900
WRITE_AGE = 7200
#: a window dated more than this ahead of now is old (R6)
AHEAD = 60
#: the class words of this layer's refusals
WORDS = ("page-capture-other", "page-capture-shape", "page-not-captured", "page-unnamed", "page-other",
         "page-before-fetch", "page-not-whole", "page-moved", "page-written-after-capture", "page-stale")
#: R7: the one table of `page-not-captured (<why>)` words
WHY = ("hook-silent", "not-interviewer", "helper", "no-list")
DECLINED = ("not-interviewer", "helper")
COLLS = ("ordo", "lines")
OUT_TAIL = ("speaker", "first-import-page")
MAX_BODY = 8 * 1024 * 1024
NONCE = re.compile(r"^[0-9a-f]{32}$")
RECORD = re.compile(r"^([cwd])-([0-9a-f]{24})\.json$")
BODY = re.compile(r"^b-([0-9a-f]{64})\.json$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
KIND_OF = {"c": "capture", "w": "write", "d": "declined"}
KEYS = {
    "capture": frozenset({"v", "kind", "at", "began", "tool_use_id", "url", "action", "collection", "cursor_in",
                          "input_extra", "doc_id_in", "out_dir", "saved_dir", "next_cursor", "skipped", "found",
                          "docs", "problems"}),
    "write": frozenset({"v", "kind", "at", "tool_use_id", "action", "collections", "failed"}),
    "declined": frozenset({"v", "kind", "at", "tool_use_id", "word"}),
}
#: a capture's names of the harness's own input keys not known to the hook; a record without the field has none
NOTED = "harness_extra"
HARNESS_PREFIX = "__artifact"
WINDOW_KEYS = frozenset({"v", "session", "nonce", "opened", "out_dir"})
#: the tables the page part fills, with the columns a row is digested by (`seq` never is)
COLS = {"page_doc": ("owner", "name", "body", "rev"),
        "line": ("owner", "id", "state", "body"),
        "doc": ("owner", "kind", "id", "rev", "body")}
ROW_KEYS = {"page_doc": ("owner", "name"), "line": ("owner", "id"), "doc": ("owner", "kind", "id")}
LINE_REV = "line-rev"
OWNER = core.DEFAULT_OWNER


def _fault(word, n=None, detail=""):
    from .first_import import Fault
    return Fault(word, n, detail)


def _jd(v) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _sha(b) -> str:
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode("utf-8")).hexdigest()


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _safe_id(x) -> bool:
    from .project import SAFE
    return isinstance(x, str) and x not in (".", "..") and SAFE.fullmatch(x) is not None


def _strict(raw: bytes):
    """JSON with no NaN/Infinity and no key twice (N7); ValueError otherwise."""
    def const(_):
        raise ValueError("a constant")

    def pairs(kv):
        d = {}
        for k, v in kv:
            if k in d:
                raise ValueError("a key twice")
            d[k] = v
        return d
    return json.loads(raw.decode("utf-8"), parse_constant=const, object_pairs_hook=pairs)


def _read(path, limit=MAX_BODY) -> bytes | None:
    """A regular file's bytes, opened without following a link; None where it is none or longer than `limit`."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        chunks, n = [], 0
        while n <= limit:
            b = os.read(fd, min(1 << 20, limit + 1 - n))
            if not b:
                break
            chunks.append(b)
            n += len(b)
        return None if n > limit else b"".join(chunks)
    except OSError:
        return None
    finally:
        os.close(fd)


def _hviews():
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    from hypo import views
    return views


def _now(now):
    return time.time() if now is None else now


# ---------------------------------------------------------------- where

def root(home=None) -> str:
    """`<PRINCIPAL_HOME>/store/s1/page`: the windows, one directory a session."""
    return os.path.join(paths.store_dir(home), "s1", "page")


def _no_link_above(p) -> bool:
    cur = os.path.abspath(p)
    while cur != os.path.dirname(cur):
        if os.path.islink(cur):
            return False
        cur = os.path.dirname(cur)
    return True


def _placed(out_dir, env) -> bool:
    """`out_dir` absolute, no component above it a link, below a scratch root ending in `speaker/first-import-page`."""
    if not isinstance(out_dir, str) or not os.path.isabs(out_dir) or not _no_link_above(os.path.dirname(out_dir)):
        return False
    from . import hook
    real = os.path.join(os.path.realpath(os.path.dirname(out_dir)), os.path.basename(out_dir))
    parts = hook.kinds_mod().below_scratch(real, env)
    return bool(parts) and tuple(parts[-2:]) == OUT_TAIL


def check_scratch(scratch, env) -> str:
    """PAGE-DELTA §1: `<SCRATCH>/speaker/first-import-page` under a scratch root the gates recognise, no component of
    the path a link (B2 (2)); its real path, or Fault `plan-path`."""
    if not isinstance(scratch, str) or not scratch:
        raise _fault("plan-path")
    out = os.path.join(os.path.abspath(scratch), *OUT_TAIL)
    if not _no_link_above(out):
        raise _fault("plan-path", detail="a component of the page's save path is a link")
    if not _placed(out, env):
        raise _fault("plan-path", detail="not <scratch root>/.../speaker/first-import-page")
    return os.path.realpath(out)


# ---------------------------------------------------------------- the window

def _window(wdir) -> dict | None:
    """The window file of a session's directory, or None where it is absent or does not parse as one."""
    raw = _read(os.path.join(wdir, "window.json"), 1 << 16)
    if raw is None:
        return None
    try:
        w = _strict(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    if (not isinstance(w, dict) or set(w) != WINDOW_KEYS or w["v"] != 1 or not isinstance(w["session"], str)
            or not isinstance(w["nonce"], str) or not NONCE.fullmatch(w["nonce"]) or not _num(w["opened"])
            or not isinstance(w["out_dir"], str) or not os.path.isabs(w["out_dir"])):
        return None
    return w


def _young(w, name, now) -> bool:
    """A window that refuses others: parsed, its own session's, `opened` no more than AGE ago and no more than
    AHEAD seconds in the future (R6: further ahead, unparsable or not a number is old)."""
    return w is not None and w["session"] == name and -AHEAD <= now - w["opened"] <= AGE


def _entries(r):
    try:
        return sorted(os.listdir(r)) if os.path.isdir(r) and not os.path.islink(r) else []
    except OSError:
        return []


def foreign_young(home, session, now=None) -> int:
    """P4: the windows of other sessions young enough to refuse (`page-capture-other: N`)."""
    now, r = _now(now), root(home)
    return sum(1 for e in _entries(r) if e != session and _young(_window(os.path.join(r, e)), e, now))


def _p4(home, session, now):
    n = foreign_young(home, session, now)
    if n:
        raise _fault("page-capture-other", n, detail="another session's capture window stands; wait 15 minutes")


def _rm(p) -> bool:
    """Remove a path without following a link at it or below it; True where nothing stands after."""
    try:
        if os.path.islink(p) or (os.path.lexists(p) and not os.path.isdir(p)):
            os.unlink(p)
        elif os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
    except OSError:
        pass
    return not os.path.lexists(p)


def _write_new(d, name, data: bytes) -> None:
    tmp = os.path.join(d, ".t-%d-%d" % (os.getpid(), time.time_ns()))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    try:
        os.link(tmp, os.path.join(d, name))
    finally:
        os.unlink(tmp)


def _mkdir(p):
    os.mkdir(p, 0o700)
    os.chmod(p, 0o700)


def open_window(home, session, out_dir, now=None) -> str:
    """PAGE-DELTA §1 Window: refuse where this session's earlier window stands, remove any standing `out_dir`, make
    `out_dir` anew
    (0700), make `page/<session>/<nonce>/` (0700), write `window.json` last; the nonce. The caller has passed I1,
    the lock, P4, the removal and the state check, and `out_dir` is `check_scratch`'s."""
    if not _safe_id(session):
        raise _fault("plan-path", detail="the session id cannot name a directory")
    out_dir = os.path.realpath(out_dir)
    r = root(home)
    wdir = os.path.join(r, session)
    if os.path.lexists(wdir):                      # the removal (§4) ran first: what stands is a pointer kept
        raise _fault("plan-path", detail="an earlier window of this session stands (its out_dir was not removed)")
    if not _rm(out_dir):
        raise _fault("plan-path", detail="the page's save directory could not be removed")
    os.makedirs(os.path.dirname(out_dir), 0o700, exist_ok=True)
    _mkdir(out_dir)
    os.makedirs(r, 0o700, exist_ok=True)
    os.chmod(r, 0o700)
    nonce = secrets.token_hex(16)
    _mkdir(wdir)
    _mkdir(os.path.join(wdir, nonce))
    body = {"v": 1, "session": session, "nonce": nonce, "opened": float(_now(now)), "out_dir": out_dir}
    _write_new(wdir, "window.json", _jd(body).encode("utf-8"))
    return nonce


# ---------------------------------------------------------------- the records

class _Cap:
    """One session's window as the hook left it, read once: records and bodies, and the shape count."""

    def __init__(self):
        self.window = None
        self.nonce_dir = None
        self.caps, self.writes, self.declined = [], [], []
        self.bodies = {}            # sha256 -> parsed body
        self.bad = collections.Counter()


def _valid_doc_list(docs, action):
    if not isinstance(docs, list):
        return False
    for d in docs:
        if not isinstance(d, dict) or set(d) != {"id", "version", "sha256", "bytes"} or not _safe_id(d["id"]):
            return False
        if action == "list":
            if not _int(d["version"]) or not isinstance(d["sha256"], str) or not HEX64.fullmatch(d["sha256"]) \
                    or not _int(d["bytes"]) or not 0 <= d["bytes"] <= MAX_BODY:
                return False
        elif d["sha256"] is not None or d["bytes"] is not None or not (_int(d["version"]) or d["version"] is None):
            return False
    return True


def _record(kind, rec, window) -> str | None:
    """Why a parsed record is not of its kind's shape (a word for the report), or None."""
    if not isinstance(rec, dict) or set(rec) - ({NOTED} if kind == "capture" else set()) != KEYS[kind] \
            or rec["v"] != 1 or rec["kind"] != kind:
        return "keys"
    if not isinstance(rec["tool_use_id"], str) or not _num(rec["at"]):
        return "call"
    if kind == "write":
        cs = rec["collections"]
        ok = isinstance(cs, list) and cs and all(isinstance(c, str) for c in cs) and isinstance(rec["failed"], bool)
        return None if ok and isinstance(rec["action"], str) else "write"
    if kind == "declined":
        return None if rec["word"] in DECLINED else "word"
    if rec["problems"] or rec["input_extra"] or not isinstance(rec["problems"], list) \
            or not isinstance(rec["input_extra"], list):
        return "problems"
    noted = rec.get(NOTED, [])
    if not isinstance(noted, list) or not all(isinstance(k, str) and k.startswith(HARNESS_PREFIX) for k in noted):
        return NOTED
    if not _num(rec["began"]) or rec["collection"] not in COLLS or not isinstance(rec["url"], str) \
            or rec["began"] > rec["at"]:                                 # build9 judge B1 (a)
        return "capture"
    for k in ("cursor_in", "next_cursor"):
        if rec[k] is not None and not isinstance(rec[k], str):
            return "cursor"
    if rec["action"] == "list":
        if rec["doc_id_in"] is not False:
            return "doc_id_in"
        held = os.path.join(window["out_dir"], rec["collection"])        # where the tool saves; one of COLLS (above)
        if rec["out_dir"] != window["out_dir"] or rec["saved_dir"] != held:
            return "out_dir"
        if rec["found"] is not None or not _int(rec["skipped"]) or rec["skipped"] < 0:
            return "list"
    elif rec["action"] == "get":
        if rec["doc_id_in"] is not True or rec["out_dir"] is not None or rec["saved_dir"] is not None \
                or rec["next_cursor"] is not None or not isinstance(rec["found"], bool) or not isinstance(rec["docs"], list) \
                or len(rec["docs"]) != 1:
            return "get"
    else:
        return "action"
    if not _valid_doc_list(rec["docs"], rec["action"]):
        return "docs"
    ids = [d["id"] for d in rec["docs"]]
    return "id twice" if len(ids) != len(set(ids)) else None


def _load(home, session, out_dir) -> _Cap | None:
    """Read `page/<session>/` whole and count what is not of the seam's shape; None where no directory stands."""
    wdir = os.path.join(root(home), session)
    if not os.path.lexists(wdir):
        return None
    cap = _Cap()
    if os.path.islink(wdir) or not os.path.isdir(wdir):
        cap.bad["window"] += 1
        return cap
    w = _window(wdir)
    if w is None or w["session"] != session:
        cap.bad["window"] += 1
        return cap
    cap.window = w
    if out_dir is not None and os.path.realpath(out_dir) != w["out_dir"]:
        cap.bad["out_dir"] += 1
    for e in _entries(wdir):
        if e not in ("window.json", w["nonce"]):
            cap.bad["beside the window"] += 1
    nd = os.path.join(wdir, w["nonce"])
    if os.path.islink(nd) or not os.path.isdir(nd):
        cap.bad["nonce"] += 1
        return cap
    cap.nonce_dir = nd
    bodies = {}
    for e in _entries(nd):
        p = os.path.join(nd, e)
        m, b = RECORD.fullmatch(e), BODY.fullmatch(e)
        if not (m or b) or os.path.islink(p) or not os.path.isfile(p):
            cap.bad["stray"] += 1
            continue
        if b:
            bodies[b.group(1)] = p
            continue
        raw = _read(p, 1 << 20)
        try:
            rec = _strict(raw) if raw is not None else None
        except (ValueError, UnicodeDecodeError):
            rec = None
        kind = KIND_OF[m.group(1)]
        why = "unreadable" if rec is None else _record(kind, rec, w)
        if why is None and _sha(rec["tool_use_id"])[:24] != m.group(2):
            why = "name"
        if why is not None:
            cap.bad[why] += 1
            continue
        {"capture": cap.caps, "write": cap.writes, "declined": cap.declined}[kind].append(rec)
    named = {}
    for c in cap.caps:
        if c["action"] == "list":
            for d in c["docs"]:
                named.setdefault(d["sha256"], d["bytes"])
    for h in sorted(set(bodies) - set(named)):
        cap.bad["body unnamed"] += 1
    for h, size in sorted(named.items()):
        raw = _read(bodies[h]) if h in bodies else None
        if raw is None or len(raw) != size or _sha(raw) != h:           # R5: a `b-` file is its name's and its record's
            cap.bad["body"] += 1
            continue
        try:
            body = _strict(raw)
            json.dumps(body, allow_nan=False, ensure_ascii=False).encode("utf-8")   # build9 judge B1 (b), (c)
        except (ValueError, UnicodeDecodeError):
            body = None
        if not isinstance(body, dict):
            cap.bad["body json"] += 1
            continue
        cap.bodies[h] = body
    if cap.caps and cap.declined:
        cap.bad["declined beside captures"] += len(cap.declined)
    return cap


def _shape_and_presence(cap):
    """Shape, then `page-not-captured (<why>)`."""
    if cap is not None and sum(cap.bad.values()):
        raise _fault("page-capture-shape", sum(cap.bad.values()), detail=_jd(dict(sorted(cap.bad.items()))))
    why = None
    if cap is None or not (cap.caps or cap.writes or cap.declined):
        why = "hook-silent"
    elif not cap.caps and cap.declined:
        words = {d["word"] for d in cap.declined}
        why = next(w for w in WHY if w in words)
    elif not any(c["action"] == "list" and c["collection"] == "ordo" for c in cap.caps):
        why = "no-list"
    if why is not None:
        raise _fault("page-not-captured (%s)" % why)


def _p7(cap, address):
    if not address:
        raise _fault("page-unnamed")
    tid = _hviews().trailing_id
    n = sum(1 for c in cap.caps if tid(c["url"]) != address)
    if n:
        raise _fault("page-other", n)


def _chains(cap):
    """P1: per collection its one chain of `list` captures read by links; {collection: [captures in order]} and the
    count of collections not whole."""
    out, broken = {}, 0
    for coll in COLLS:
        lists = [c for c in cap.caps if c["action"] == "list" and c["collection"] == coll]
        by = {}
        for c in lists:
            by.setdefault(c["cursor_in"], c)
        ok = None in by and all(c["skipped"] == 0 for c in lists)        # a collection absent has no head
        chain = []
        if ok:
            cur, seen = by[None], set()
            while True:
                chain.append(cur)
                seen.add(id(cur))
                nxt = cur["next_cursor"]
                if nxt is None:
                    break
                step = by.get(nxt)
                if step is None or id(step) in seen:          # the last page with a cursor; a loop
                    ok = False
                    break
                cur = step
            # every list capture of the collection on the one chain: a second head, a second capture of one
            # cursor and a page no link reaches are each left off it
            ok = ok and len(chain) == len(lists)
        if ok:
            out[coll] = chain
        else:
            broken += 1
    return out, broken


def _p6(cap, chains) -> int:
    moved = 0
    listed = {}
    for coll, chain in chains.items():
        ids = collections.Counter(d["id"] for c in chain for d in c["docs"])
        moved += sum(n - 1 for n in ids.values() if n > 1)           # R2: an id twice, whatever its version
        listed[coll] = {d["id"]: d["version"] for c in chain for d in c["docs"]}
    for g in cap.caps:
        if g["action"] != "get":
            continue
        d, have = g["docs"][0], listed.get(g["collection"], {})
        if g["found"]:
            moved += d["id"] not in have or have[d["id"]] != d["version"]
        else:
            moved += d["id"] in have
    return moved


def _p3(writes, began) -> int:
    """Writes naming a captured collection (or "*") at or after that collection's first capture began."""
    return sum(1 for w in writes
               if any((c in w["collections"] or "*" in w["collections"]) and w["at"] >= t for c, t in began.items()))


def _began(cap) -> dict:
    out = {}
    for c in cap.caps:
        out[c["collection"]] = min(out.get(c["collection"], c["began"]), c["began"])
    return out


def _front(home, session, address, out_dir, now):
    """P4, shape, `page-not-captured`, P7: the guards every reader runs first."""
    _p4(home, session, _now(now))
    cap = _load(home, session, out_dir)
    _shape_and_presence(cap)
    _p7(cap, address)
    return cap


def probe(home, session, address, out_dir, now=None) -> dict:
    """PAGE-DELTA §4 `--plan`: P4, shape, P7, `out_dir` as given; two linked `ordo` captures (the head and the call
    with its `next_cursor`) and one accepted `lines` capture (R9), else `page-not-whole`. Read-only."""
    cap = _front(home, session, address, out_dir, now)
    lists = {coll: [c for c in cap.caps if c["action"] == "list" and c["collection"] == coll] for coll in COLLS}
    heads = [c for c in lists["ordo"] if c["cursor_in"] is None]
    linked = any(h["next_cursor"] is not None and any(c["cursor_in"] == h["next_cursor"] for c in lists["ordo"])
                 for h in heads)
    missing = (not linked) + (not lists["lines"])
    if missing:
        raise _fault("page-not-whole", missing)
    return {"ordo": sum(len(c["docs"]) for c in lists["ordo"]),
            "lines": sum(len(c["docs"]) for c in lists["lines"]), NOTED: _noted(cap)}


def _noted(cap) -> int:
    """How many distinct input keys the captures noted as the harness's own and not known: a count, never a name."""
    return len({k for c in cap.caps for k in c.get(NOTED, [])})


def _middle(cap):
    """P1, P6, P3 (the read of `gather`)."""
    chains, broken = _chains(cap)
    if broken:
        raise _fault("page-not-whole", broken)
    moved = _p6(cap, chains)
    if moved:
        raise _fault("page-moved", moved)
    began = _began(cap)
    n = _p3(cap.writes, began)
    if n:
        raise _fault("page-written-after-capture", n)
    return chains, began


def check(home, session, address, out_dir, now=None) -> dict:
    """`--capture-check` (R9): every guard of §2 but P0 and P2, read-only; the page's counts and `harness_extra`'s."""
    cap = _front(home, session, address, out_dir, now)
    chains, _ = _middle(cap)
    expected(_rows(cap, chains))            # build9 judge B1: what `gather` would stop on, found read-only; dropped
    return dict({coll: sum(len(c["docs"]) for c in chains[coll]) for coll in COLLS}, **{NOTED: _noted(cap)})


# ---------------------------------------------------------------- the rows

class PageSet:
    """What `gather` read: rows [(table, key, full)], the stdout counts (`harness_extra`: how many distinct input
    keys the captures noted as the harness's own and not known), the hash of the page's address, and what
    `recheck` needs (the window's session, nonce and opening, and each collection's first capture)."""

    def __init__(self):
        self.rows = []
        self.summary = {"ordo": 0, "lines": 0}
        self.harness_extra = 0
        self.address_sha256 = None
        self.session = None
        self.nonce = None
        self.opened = None
        self.began = {}

    def add(self, tbl, vals):
        full = {c: vals.get(c) for c in COLS[tbl]}
        self.rows.append((tbl, {k: full[k] for k in ROW_KEYS[tbl]}, full))


def gather(home, session, address, out_dir, copy_done, lock_at) -> PageSet:
    """Every guard in its order (P4, shape, P7, P0, P1, P6, P3, P2), then the rows from the chains' `b-` copies
    (P5): `page_doc` per `ordo` document, `line` and `doc line-rev` per `lines` document (§3)."""
    lock_at = _now(lock_at)
    cap = _front(home, session, address, out_dir, lock_at)
    if not _num(copy_done) or any(c["began"] < copy_done + 1 for c in cap.caps):     # P0 (N12)
        raise _fault("page-before-fetch")
    chains, began = _middle(cap)
    if lock_at - min(c["began"] for c in cap.caps) > AGE:                           # P2
        raise _fault("page-stale")
    ps = _rows(cap, chains)
    ps.session, ps.nonce, ps.opened, ps.began = session, cap.window["nonce"], cap.window["opened"], began
    ps.address_sha256 = _sha(address)
    ps.harness_extra = _noted(cap)
    return ps


def _rows(cap, chains) -> PageSet:
    """The rows from the chains' `b-` copies (P5), as `gather` puts them and `check` builds them (judge B1)."""
    ps = PageSet()
    for coll in COLLS:
        for c in chains[coll]:
            for d in c["docs"]:
                body = cap.bodies[d["sha256"]]
                if coll == "ordo":
                    ps.add("page_doc", {"owner": OWNER, "name": d["id"], "body": _jd(body), "rev": d["version"]})
                else:
                    st = body.get("state")
                    ps.add("line", {"owner": OWNER, "id": d["id"], "state": st if isinstance(st, str) else None,
                                    "body": _jd(body)})
                    ps.add("doc", {"owner": OWNER, "kind": LINE_REV, "id": d["id"], "rev": d["version"],
                                   "body": None})
                ps.summary[coll] += 1
    return ps


def recheck(home, session, ps, now=None) -> None:
    """P3 read again inside the transaction, after the last put and before the commit (review B1 (4)); also
    `page-stale` where the window is older than WRITE_AGE. Raises the Fault, so the transaction rolls back."""
    if ps is None or ps.nonce is None:
        return
    now = _now(now)
    wdir = os.path.join(root(home), session)
    w = _window(wdir)
    if w is None or w["nonce"] != ps.nonce or w["session"] != session:
        raise _fault("page-capture-shape", 1, detail="the window changed under the import")
    if not 0 <= now - w["opened"] <= WRITE_AGE:
        raise _fault("page-stale")
    nd = os.path.join(wdir, ps.nonce)
    writes = []
    for e in _entries(nd):
        m = RECORD.fullmatch(e)
        if not m or m.group(1) != "w":
            continue
        raw = _read(os.path.join(nd, e), 1 << 20)
        try:
            rec = _strict(raw) if raw is not None else None
        except (ValueError, UnicodeDecodeError):
            rec = None
        if rec is None or _record("write", rec, w) is not None:
            rec = {"collections": ["*"], "at": math.inf}                # unreadable: a write to all, now (fail closed)
        writes.append(rec)
    if not os.path.isdir(nd):
        raise _fault("page-capture-shape", 1, detail="the window's records are gone")
    n = _p3(writes, ps.began)
    if n:
        raise _fault("page-written-after-capture", n)


def apply_into(t: core.Txn, ps: PageSet) -> None:
    """Put every row under the transaction's seq (inserts: the in-use check is `why_not_first`'s); fault point
    `import_after_page`."""
    for tbl, key, full in ps.rows:
        vals = {k: v for k, v in full.items() if k not in key}
        vals["seq"] = t.seq
        t.put(tbl, key, vals)
    if core._fault("import_after_page"):
        raise sqlite3.OperationalError("injected fault after the page rows")


# ---------------------------------------------------------------- equal after (R1)

def _digest(tbl, full) -> str:
    return _sha(_jd({c: full.get(c) for c in COLS[tbl]}))


def _pack(digests) -> dict:
    return {"n": len(digests), "sha256": _sha(_jd(sorted(digests)))}


def expected(ps: PageSet) -> dict:
    """Per table, the count and the digest of its sorted row digests; no id, no body."""
    per = {t: [] for t in COLS}
    for tbl, _, full in ps.rows:
        per[tbl].append(_digest(tbl, full))
    return {t: _pack(v) for t, v in per.items()}


def actual(conn, seq) -> dict:
    """The same of the store's rows under `seq` (the `doc` rows of kind `line-rev` only)."""
    out = {}
    for tbl in COLS:
        cur = conn.execute('SELECT * FROM "%s" WHERE seq=?%s' % (tbl, " AND kind='%s'" % LINE_REV if tbl == "doc"
                                                                  else ""), (seq,))
        cols = [d[0] for d in cur.description]
        out[tbl] = _pack([_digest(tbl, dict(zip(cols, r))) for r in cur.fetchall()])
    return out


def compare(exp: dict, got: dict) -> dict:
    """Which tables differ: names only."""
    empty = _pack([])
    differ = [k for k in sorted(set(exp or {}) | set(got or {}))
              if (exp or {}).get(k, empty) != (got or {}).get(k, empty)]
    return {"ok": not differ, "differing": differ}


# ---------------------------------------------------------------- removal (§4)

def _remove_window(wdir, env) -> bool:
    """Its `out_dir` first, never following a link; the window's directory only once that `out_dir` is absent. A
    window whose `out_dir` cannot be removed or placed stays (review B2)."""
    if os.path.islink(wdir) or not os.path.isdir(wdir):
        return _rm(wdir)
    w = _window(wdir)
    if w is not None:
        od = w["out_dir"]
        if os.path.lexists(od) and not (_placed(od, env) and _rm(od)):
            return False
        if os.path.lexists(od):
            return False
    return _rm(wdir)


def remove_all(home, env, also=()) -> dict:
    """Every window (each `out_dir` first), then each path of `also` (a checked `<SCRATCH>/speaker/
    first-import-page`), then `page/` where it is empty."""
    r = root(home)
    ok = True
    if os.path.islink(r):
        ok = _rm(r) and ok
    for e in _entries(r):
        ok = _remove_window(os.path.join(r, e), env) and ok
    for a in also:
        if os.path.lexists(a):
            ok = _placed(a, env) and _rm(a) and ok
    try:
        os.rmdir(r)
    except OSError as e:
        if e.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST):
            ok = False
    n = left(home, env)
    return {"removed": ok and n == 0, "page_left": n}


def left(home, env=None) -> int:
    """The windows still standing under `page/` (`fetch_left` adds it)."""
    return len(_entries(root(home)))
