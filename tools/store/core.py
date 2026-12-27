"""The store core: open, init, the write path, ops, guards, withdraw, undo, epochs, health, backup, restore.

DESIGN §2 (one store, free space), §3 (schema), §5 (write path, binding rules 1-8), §10 (backup, restore), §12 (undo).
Reads, views, the CLI and hooks live elsewhere (B1b, B3a)."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import time
import uuid
from typing import Callable

from hypo import record                      # tools/ is on the path wherever store is; it imports store in functions only

from . import journal, paths
from .roles import (Actor, KINDS, Refused, ROW_TABLES, SIDES, Stale, StoreFail, may_write, require_any_write,
                    require_write)

__all__ = ["StoreFail", "Stale", "Refused", "Actor", "Txn", "open_store", "init", "attempt", "write", "withdraw",
           "undo", "current_epoch", "open_epoch", "health", "backup", "restore", "DEFAULT_OWNER"]

DEFAULT_OWNER = "principal"
SCHEMA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
# never written through `write` (CONTRACT): turn, seal, txn, change, meta, view, session_role, epoch
FORBIDDEN = frozenset({"turn", "seal", "txn", "change", "meta", "view", "session_role", "epoch", "health_probe",
                       "turn_text", "verdict", "settling", "sample_watch",
                       # wave 3: each has its own path (subject and log by hooks and the log step, ledger and
                       # projection by delivery and projection, job/inhand/session by board_rows and inhand_rows)
                       "subject", "log", "ledger", "projection", "job", "inhand", "session", "inbox"})
# doc kinds written only through their own modules (doc_rows, board_rows, inhand_rows: WAVE W8)
DOC_OWN_PATH = frozenset({"board", "inhand", "progress", "reach", "smoke", "conventions"})
OLDEST_RW = 3                                   # wave 3: no migration (no store holds data before S1)
NODE_FIXED = frozenset({"rid", "owner", "id", "side", "seq", "root", "loose"})
now = journal.now


def _umask():
    os.umask(0o077)


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _jdump(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), default=str)


# ---------------------------------------------------------------- state.json, open, init

def read_state(home=None) -> dict | None:
    try:
        with open(paths.state_json(home)) as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) else None


@contextlib.contextmanager
def state_lock(home=None):
    """The registry's own lock on state.json (`state.json.lock`, flock, as tools/hypo/atomic.py): the file is shared
    with the plugin's registry, so every change of it is a read, a merge and a write under this lock."""
    fd = os.open(paths.state_json(home) + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _state_for_merge(home=None) -> dict:
    """state.json's object to merge into: {} when absent; refused when it stands and cannot be read as an object
    (it may be the registry's, and a write over it would erase it)."""
    p = paths.state_json(home)
    if not os.path.exists(p):
        return {}
    st = read_state(home)
    if st is None:
        raise Refused(f"{p} stands and cannot be read as a JSON object; nothing written over it")
    return st


def merge_state(updates: dict, home=None, defaults: dict | None = None) -> dict:
    """Merge into state.json under its lock: other keys (the registry's) are kept. Call inside state_lock."""
    st = _state_for_merge(home)
    st.update(updates)
    for k, v in (defaults or {}).items():
        st.setdefault(k, v)
    write_state(st, home)
    return st


def write_state(state: dict, home=None):
    _umask()
    p = paths.state_json(home)
    tmp = p + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(state, fh)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, p)


def _connect(path, mode, busy_ms):
    c = sqlite3.connect(f"file:{path}?mode={mode}", uri=True, isolation_level=None, timeout=busy_ms / 1000)
    c.execute(f"PRAGMA busy_timeout={int(busy_ms)}")
    if mode == "rw":
        c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=FULL")
    c.execute("PRAGMA foreign_keys=ON")
    return c


def open_store(home=None, mode="rw", busy_ms=None) -> sqlite3.Connection:
    """Open the one store. Refuses (StoreFail) with no state.json, a missing file, another host, another store id,
    or (for rw) a newer schema or one made before wave 3 (schema 1 or 2). Never creates a file: mode=rw|ro URIs."""
    if mode not in ("rw", "ro"):
        raise ValueError(mode)
    busy_ms = paths.busy_ms() if busy_ms is None else busy_ms
    st = read_state(home)
    dbp = paths.db(home)
    if not st or not st.get("store_id") or not os.path.exists(dbp):
        raise StoreFail("no store here")
    if st.get("host") != socket.gethostname():
        raise StoreFail(f"no store here: the store is {st.get('host')!r}'s, this is {socket.gethostname()!r}")
    try:
        c = _connect(dbp, mode, busy_ms)
        meta = dict(c.execute("SELECT k, v FROM meta").fetchall())
    except sqlite3.Error as e:
        raise StoreFail(f"store unreadable: {e}")
    if meta.get("store_id") != st["store_id"]:
        c.close()
        raise StoreFail("no store here: state.json names another store")
    if mode == "rw" and int(meta.get("schema_version", 0)) > paths.SCHEMA_VERSION:
        c.close()
        raise StoreFail(f"schema {meta.get('schema_version')} is newer than this CLI's {paths.SCHEMA_VERSION}")
    if mode == "rw" and int(meta.get("schema_version", 0)) < OLDEST_RW:
        c.close()
        raise StoreFail("made before wave 3; no store holds data before S1: init a new home")
    return c


INIT_META = frozenset({"schema_version", "store_id", "init_mode", "init_at", "host"})
INIT_MODES = ("terminal", "chat")
PLACE_FILE = "store-place.json"                  # in the registry's served root: where the store is (item 42, B1.5)


def default_home() -> str:
    return os.path.realpath(os.path.join(os.path.expanduser("~"), ".claude", "principal"))


def init(home=None, mode="terminal") -> dict:
    """Make the one store, once (DESIGN §2, item 42): from a terminal, or from the sitting's opening at the user's
    yes in the chat (`mode="chat"`). Refuses when state.json names a store id or a file stands that init did not
    make; a file init made and did not record (`half`) is finished."""
    if mode not in INIT_MODES:
        raise ValueError(mode)
    _umask()
    os.makedirs(paths.home(home), mode=0o700, exist_ok=True)
    with state_lock(home):
        res = _init(home, mode)
    _verify_made(home)
    return res


def _fsync_dir(d):
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _rm_init_temps(home):
    d = paths.store_dir(home)
    try:
        names = os.listdir(d)
    except OSError:
        return
    for f in names:
        if f.startswith("principal.db.init-"):
            _rm(os.path.join(d, f))


def _ro_immutable(path):
    """A read of a closed file that makes nothing beside it (no -shm, no -wal)."""
    return sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True, isolation_level=None)


def made_by_init(path) -> tuple[str | None, str]:
    """(store id, "") where the file holds exactly what init writes and no more (item 42); else
    (None, why). A file with any other row (a `settling` row above all) is never adopted; nor one with a
    non-empty -wal or -journal beside it, whose rows the immutable read below would not see."""
    for suffix in ("-wal", "-journal"):
        try:
            if os.path.getsize(path + suffix) > 0:
                return None, f"a {suffix} file stands beside it"
        except OSError:
            pass
    try:
        c = _ro_immutable(path)
    except sqlite3.Error as e:
        return None, f"unreadable: {e}"
    try:
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            return None, "fails its integrity check"
        meta = dict(c.execute("SELECT k, v FROM meta").fetchall())
        if set(meta) - INIT_META or not meta.get("store_id"):
            return None, "its meta is not init's"
        if str(meta.get("schema_version")) != str(paths.SCHEMA_VERSION):
            return None, f"schema {meta.get('schema_version')} is not this CLI's {paths.SCHEMA_VERSION}"
        if meta.get("host") and meta["host"] != socket.gethostname():
            return None, f"it was made on {meta['host']!r}"
        owners = [r[0] for r in c.execute("SELECT id FROM principal")]
        if owners != [DEFAULT_OWNER]:
            return None, "its principal rows are not init's"
        for (tbl,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            if tbl in ("meta", "principal"):
                continue
            if c.execute(f'SELECT 1 FROM "{tbl}" LIMIT 1').fetchone():
                return None, f"it holds rows of {tbl}"
        return meta["store_id"], ""
    except sqlite3.Error as e:
        return None, f"not a store: {e}"
    finally:
        c.close()


def _build(tmp, store_id, mode):
    """The new store, built whole in `tmp` and closed (a WAL file linked before close is empty)."""
    fd = os.open(tmp, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    c = sqlite3.connect(tmp, isolation_level=None)
    try:
        with open(SCHEMA_FILE) as fh:
            c.executescript(fh.read())
        c.execute("BEGIN")
        c.execute("INSERT INTO meta(k, v) VALUES('schema_version', ?), ('store_id', ?), ('init_mode', ?), "
                  "('init_at', ?), ('host', ?)",
                  (str(paths.SCHEMA_VERSION), store_id, mode, now(), socket.gethostname()))
        c.execute("INSERT INTO principal(id) VALUES(?)", (DEFAULT_OWNER,))
        c.execute("COMMIT")
    finally:
        c.close()
    got, why = made_by_init(tmp)
    if got != store_id or os.path.exists(tmp + "-wal"):
        raise StoreFail(f"the new store did not read back whole ({why or 'a -wal stands beside it'})")
    with open(tmp, "rb") as fh:
        os.fsync(fh.fileno())


def _init(home, mode="terminal"):
    st = _state_for_merge(home)
    dbp = paths.db(home)
    if st.get("store_id"):
        raise Refused("a store is already known here; init makes the store once")
    h = paths.home(home)
    for d in (h, paths.store_dir(home), paths.backup_dir(home), paths.payload_dir(home)):
        os.makedirs(d, mode=0o700, exist_ok=True)
        os.chmod(d, 0o700)
    _rm_init_temps(home)
    if os.path.exists(dbp):
        store_id, why = made_by_init(dbp)          # `half`: linked, not recorded
        if not store_id:
            raise Refused(f"a store file stands here that init did not make ({why}); `principal restore` from "
                          "your terminal, or remove it yourself")
        finished = True
    else:
        store_id = uuid.uuid4().hex
        tmp = f"{dbp}.init-{os.getpid()}"
        _build(tmp, store_id, mode)
        try:
            os.link(tmp, dbp)
        except FileExistsError:
            _rm(tmp)
            raise Refused("a store is already known here; init makes the store once")
        _fsync_dir(paths.store_dir(home))
        _rm_init_temps(home)
        finished = False
    if _fault("kill_after_link"):
        os.kill(os.getpid(), signal.SIGKILL)
    for slots in (journal.journal(home), journal.calls(home)):
        if not slots.ok():
            try:
                slots.make()
            except OSError as e:                     # said, not a traceback; the state stays `half`
                raise StoreFail(f"{slots.path} cannot be made ({e.strerror or e}); the store stays half made")
    host = socket.gethostname()
    merge_state({"store_id": store_id, "host": host}, home, defaults={"docs_frozen": False})
    meta = _meta_of(dbp)
    return {"ok": True, "store_id": store_id, "host": host, "db": dbp, "finished": finished,
            "init_mode": meta.get("init_mode"), "init_at": meta.get("init_at")}


def _meta_of(dbp) -> dict:
    c = _ro_immutable(dbp)
    try:
        return dict(c.execute("SELECT k, v FROM meta").fetchall())
    finally:
        c.close()


def _verify_made(home):
    """Before init says ok: the store opens as every command opens it, and both slot files are whole."""
    c = open_store(home, mode="ro")
    c.close()
    for slots in (journal.journal(home), journal.calls(home)):
        if not slots.ok():
            raise StoreFail(f"{slots.path} is not whole after init")


# ---------------------------------------------------------------- init-check and the store's place (item 42)

def _served(st: dict):
    root = st.get("served_root") if isinstance(st, dict) else None
    if not isinstance(root, str) or not root:
        return None
    return {"root": root, "require_mount": st.get("require_mount")}


def _hstate():
    from hypo import state as hstate          # tools/ is on the path wherever store is
    return hstate


def read_place(st: dict):
    """The store's place as the served root records it, or None (no served root, down, or no file)."""
    got = _served(st)
    if not got:
        return None
    try:
        if _hstate().served_down(got):
            return None
        with open(os.path.join(got["root"], PLACE_FILE)) as fh:
            place = json.load(fh)
    except (OSError, ValueError):
        return None
    return place if isinstance(place, dict) else None


def write_place(home=None) -> dict:
    """Write where the store is into the served root (B1.5), where state.json names one that is up and local."""
    st = read_state(home) or {}
    got = _served(st)
    if not got:
        return {"written": False, "why": "no served root is named"}
    hs = _hstate()
    why = hs.served_down(got)
    if why:
        return {"written": False, "why": why}
    if hs.on_network(got["root"]):
        return {"written": False, "why": "the served root stands on a network filesystem"}
    p = os.path.join(got["root"], PLACE_FILE)
    tmp = p + ".tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump({"host": st.get("host"), "store_id": st.get("store_id"), "at": now()}, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, p)
    except OSError as e:
        return {"written": False, "why": str(e)}
    return {"written": True, "path": p}


def _count(d, prefix, suffix=""):
    try:
        return sum(1 for f in os.listdir(d) if f.startswith(prefix) and f.endswith(suffix))
    except OSError:
        return 0


def init_check(home=None, env=None) -> dict:
    """What `principal init-check` prints (item 42): the state of the store here and whether init may be offered.
    Reads only; makes no directory and no file where no store stands."""
    env = os.environ if env is None else env
    host = socket.gethostname()
    h = os.path.realpath(paths.home(home))
    dbp = paths.db(home)
    out = {"host": host, "home": h, "default_home": h == default_home(),
           "backups": _count(paths.backup_dir(home), "principal-", ".db"),
           "aside": _count(paths.store_dir(home), "principal.db.aside-"),
           "store_host": None, "init_required": False, "finish_required": False}

    def done(state, words):
        out["state"], out["words"] = state, words
        return out

    sp = paths.state_json(home)
    st = read_state(home)
    if os.path.exists(sp) and st is None:
        return done("unreadable", f"{sp} stands and cannot be read as a JSON object; nothing is offered")
    st = st or {}
    got = _served(st)
    down = None
    if got:
        try:
            down = _hstate().served_down(got)
        except Exception as e:                    # any failure to tell is read as down
            down = f"the served root {got['root']} cannot be tested: {e}"
    place = read_place(st)
    tests = []                                    # the client tests that could run here
    if st.get("host"):
        tests.append("state")
    if env.get("PRINCIPAL_STORE_HOST"):
        tests.append("setting")
    if place:
        tests.append("place")
    if got and not down:
        tests.append("served_root")
    out["client_tests"] = tests
    other = None
    if st.get("host") and st["host"] != host:
        other = st["host"]
    elif env.get("PRINCIPAL_STORE_HOST") and env["PRINCIPAL_STORE_HOST"] != host:
        other = env["PRINCIPAL_STORE_HOST"]
    elif place and place.get("host") and place["host"] != host:
        other = place["host"]
    elif _served(st):
        try:
            if _hstate().on_network(_served(st)["root"]):
                other = "the machine that serves " + _served(st)["root"]
        except OSError:
            pass
    if other:
        out["store_host"] = other
        return done("elsewhere", f"the store is on {other}; this machine cannot write it")
    out["store_host"] = (place or {}).get("host") or st.get("host")
    exists = os.path.exists(dbp)
    known = st.get("store_id") or (place or {}).get("store_id")
    if st.get("store_id") and exists:
        return done("made", f"the store is made on {host}")
    if known and not exists:
        return done("missing", "the store id is known here and the file is gone; `principal restore <backup>` from "
                    "your terminal, or, to start again, remove the keys store_id and host from state.json by hand "
                    "(no command does it); nothing is offered")
    if exists:
        sid, why = made_by_init(dbp)
        if sid:
            out["finish_required"] = out["default_home"]
            return done("half", f"a store file made by init stands on {host} ({h}), not yet recorded")
        return done("unregistered", f"a store file stands here that init did not make ({why}); `principal restore` "
                    "from your terminal, or remove it yourself")
    if out["backups"] or out["aside"]:
        return done("restorable", "no store is recorded, but a backup or a file set aside stands; `principal "
                    "restore <backup>` from your terminal; nothing is offered")
    if got and down:
        return done("cannot-tell", f"the served root {got['root']} is named here and cannot be read now ({down}); "
                    "where the store is cannot be read, so nothing is offered")
    out["init_required"] = out["default_home"]
    return done("none", f"no store is recorded on this machine, {host} ({h})")


# ---------------------------------------------------------------- the transaction

_COLS: dict = {}


def _cols(c, tbl):
    if tbl not in _COLS:
        names = [r[1] for r in c.execute(f'PRAGMA table_info("{tbl}")')]
        if not names:
            raise Refused(f"no table {tbl}")
        _COLS[tbl] = frozenset(names)
    return _COLS[tbl]


def _pk(c, tbl) -> frozenset:
    return frozenset(r[1] for r in c.execute(f'PRAGMA table_info("{tbl}")') if r[5] > 0)


def _val(v):
    return _jdump(v) if isinstance(v, (dict, list)) else v


INTERVIEW = "interview"


def interview_lines(conn) -> set:
    """{(owner, id)} of every line whose first change is by kind `interview`, of any session (admit.py `_own`)."""
    first: dict = {}
    for key, kind in conn.execute("SELECT c.key, t.actor FROM change c LEFT JOIN txn t ON t.seq=c.seq WHERE c.tbl='line'"
                                  " ORDER BY c.seq, c.n"):
        k = json.loads(key)
        first.setdefault((k.get("owner"), k.get("id")), kind)
    return {i for i, kind in first.items() if kind == INTERVIEW}


class Txn:
    """One attempt's transaction: every row put or dropped is recorded in `change` under `seq`."""

    def __init__(self, conn, seq, actor: Actor | None = None):
        self.c, self.seq, self.actor, self.n, self.rows = conn, seq, actor, 0, []
        self.touched: set = set()
        self._interviews = None

    def not_an_interviews(self, tbl, key):
        """Refused where the row is a line an interview opened, or a round of one: `admit` alone writes those."""
        if tbl not in ("line", "line_round"):
            return
        if self._interviews is None:
            self._interviews = interview_lines(self.c)
        if (key.get("owner", DEFAULT_OWNER), key.get("line" if tbl == "line_round" else "id")) in self._interviews:
            raise Refused("interview-line: that line is an interview's, and only `principal admit` of its own session "
                          "writes on it")

    def _held(self, tbl, key):
        """`not_an_interviews` for every way to a row (an undo and a drafted question too), but for the interview itself
        and for the terminal, whose undo is the one way to take an admission back."""
        if self.actor is None or self.actor.kind not in (INTERVIEW, "principal"):
            self.not_an_interviews(tbl, key)

    def _check(self, tbl, d):
        cols = _cols(self.c, tbl)
        bad = [k for k in d if k not in cols]
        if bad:
            raise Refused(f"{tbl} has no column {', '.join(bad)}")

    def _where(self, key):
        return " AND ".join(f'"{k}" IS ?' for k in key), tuple(key.values())

    def rec(self, tbl, key, op, old, new):
        if tbl == "seal":                                 # a seal's body is logged as its hash only
            old = old and {**old, "body": old.get("sha256")}
            new = new and {**new, "body": new.get("sha256")}
        self.n += 1
        r = (tbl, _jdump(key), op, None if old is None else _jdump(old), None if new is None else _jdump(new))
        self.c.execute("INSERT INTO change(seq, n, tbl, key, op, old, new) VALUES(?,?,?,?,?,?,?)", (self.seq, self.n, *r))
        self.rows.append(r)

    def row(self, tbl, key) -> dict | None:
        self._check(tbl, key)
        w, a = self._where(key)
        cur = self.c.execute(f'SELECT * FROM "{tbl}" WHERE {w}', a)
        r = cur.fetchone()
        return dict(zip([d[0] for d in cur.description], r)) if r else None

    def put(self, tbl, key: dict, vals: dict) -> bool:
        """Insert or update the one row of `key`; False (nothing recorded) when it changes nothing."""
        vals = {k: _val(v) for k, v in vals.items() if k not in key}
        key = {k: _val(v) for k, v in key.items()}
        self._check(tbl, {**key, **vals})
        if tbl == "prediction" and vals.get("target", key.get("target")) == "ai":
            raise Refused("prediction target 'ai' is refused until its trial")
        self._held(tbl, key)
        old = self.row(tbl, key)
        if old is not None:
            vals = {k: v for k, v in vals.items() if old.get(k) != v}
            if not vals:
                return False
            w, a = self._where(key)
            cur = self.c.execute(f'UPDATE "{tbl}" SET ' + ", ".join(f'"{k}"=?' for k in vals) + f" WHERE {w}",
                                 (*vals.values(), *a))
            if cur.rowcount != 1:
                raise Refused(f"{tbl} {key} names {cur.rowcount} rows; a put changes one")
        else:
            new = {**key, **vals}
            self.c.execute(f'INSERT INTO "{tbl}"(' + ", ".join(f'"{k}"' for k in new) + ") VALUES("
                           + ", ".join("?" * len(new)) + ")", tuple(new.values()))
        self.rec(tbl, key, "upd" if old is not None else "ins", old, self.row(tbl, key))
        return True

    def drop(self, tbl, key) -> bool:
        key = {k: _val(v) for k, v in key.items()}
        self._held(tbl, key)
        old = self.row(tbl, key)
        if old is None:
            return False
        w, a = self._where(key)
        cur = self.c.execute(f'DELETE FROM "{tbl}" WHERE {w}', a)
        if cur.rowcount != 1:
            raise Refused(f"{tbl} {key} names {cur.rowcount} rows; a drop removes one")
        self.rec(tbl, key, "del", old, None)
        return True

    def node(self, owner, nid) -> dict | None:
        return self.row("node", {"owner": owner, "id": nid})

    def guard(self, owner, id, if_seq) -> dict:
        """The write guard (DESIGN §5 step 5): the node must exist and stand at the seq the writer read."""
        n = self.node(owner, id)
        if n is None:
            raise Refused(f"no node {id}")
        if if_seq is None:
            raise Refused(f"an edit of {id} names no if_seq")
        if int(if_seq) != n["seq"]:
            raise Stale(f"{id} at seq {n['seq']}, read at {if_seq}")
        return n

    def touch(self, owner, id):
        """The node's seq becomes this write's: the last write that touched it."""
        if (owner, id) in self.touched:
            return
        self.touched.add((owner, id))
        self.put("node", {"owner": owner, "id": id}, {"seq": self.seq})


# ---------------------------------------------------------------- the write path

def _payload_save(aid, payload: bytes, home):
    pf = paths.payload_file(aid, home)
    try:
        os.makedirs(paths.payload_dir(home), mode=0o700, exist_ok=True)
        fd = os.open(pf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)
        return pf
    except OSError as e:
        try:
            os.unlink(pf)
        except OSError:
            pass
        return "unsaved: " + (e.strerror or str(e))


def _rm(p):
    try:
        os.unlink(p)
    except OSError:
        pass


def _free(home) -> int:
    st = os.statvfs(paths.store_dir(home))
    return st.f_bavail * st.f_frsize


def _fault(name):
    return paths.fault() == name


def _not_own(line):
    """Refused where the line is of the hook's own bookkeeping: no session retries it or gives it up."""
    if line and line.get("own"):
        raise Refused(f"line {line.get('id')}: that line is the hook's own, not a session's to retry or withdraw; "
                      "nothing written")


# whose write a sitting may send again as it stands (CODE-C §3): the kinds that write for it and cannot come back
STOOD_FOR = ("recorder", "ai-recorder")
# whose write, once judged and turned down, is of no more use to anyone: the helper is gone and nobody stands in for it. It
# holds words of both records, so its payload file goes when its line turns `stale` or `refused` (`_unkept`)
NOT_RESENT = ("comparer", "reviewer")


def _unkept(aid, home) -> tuple[str, str]:
    """The payload file of such a line removed: what its line says of it, and what the one who wrote is told."""
    pf = paths.payload_file(aid, home)
    if not os.path.lexists(pf):
        return "none kept", ""
    try:
        os.unlink(pf)
    except OSError as e:
        return pf, f"; its payload file could not be removed: {e.strerror}"
    return "removed: not to be sent again as it was", "; its payload file is removed"


def _saved(aid, home) -> bytes | None:
    """The payload kept for a line; None where none is."""
    try:
        with open(paths.payload_file(aid, home), "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except OSError as e:
        raise StoreFail(f"the payload kept for {aid} cannot be read: {e.strerror}; nothing written") from None


def _resend(line, actor, payload, home) -> Actor:
    """The actor a retry is judged as (CODE-C §3); refused before the line is claimed, so a refusal leaves it byte for
    byte. A write is sent again by the kind that made it or by `principal`; a recorder's also, with no new words, by the
    main thread of the sitting whose session the line is of, which then stands in for that kind. Whoever else holds the
    line's id withdraws it, which asks no kind. With no payload the bytes kept are those the line was made with, unless
    the write landed: then the line is only struck. The terminal's resend of the write of a kind that reads the AI's side
    is judged as that kind and lands as its own: who is shown a row goes by who made its words (rows.py)."""
    aid, bare = line["id"], not payload.strip()
    made = journal.made(line)                            # a line of before `made_by`: the kind it names
    as_, stand_in = actor, False
    if actor.kind not in (made, "principal"):
        stood = made in STOOD_FOR
        known = actor.session not in (None, "", "unknown")
        if not (stood and actor.kind == "sitting" and not actor.agent_id and known
                and line.get("session") == actor.session):
            raise Refused(f"resend-not-yours: line {aid} is of kind {made}; only that kind"
                          + (", or the main thread of the sitting whose session it is of," if stood else "")
                          + f" sends it again; nothing written; `withdraw {aid} REASON` clears it and says whether it landed")
        if not bare:
            raise Refused(f"resend-only: line {aid} is of kind {made}, and a sitting sends it again only as it stands: "
                          f"`write --retry {aid}` with no payload, or withdraw it and give the job again; nothing written")
        # `resend`: as when the helper wrote it: `log_writes` logs a recorder's write and not an ai-recorder's
        as_, stand_in = Actor(kind=made, session=actor.session, call=actor.call, agent_id="resend"), True
    if actor.kind == "principal" and "ai" in KINDS.get(made, {}).get("read", ()):
        as_ = Actor(kind=made, session=actor.session, call=actor.call, agent_id="resend")
    if not bare:
        return as_
    kept = _saved(aid, home)                             # before the look-up: a write landing between is found by it
    try:
        c = open_store(home, "ro")
        try:
            landed = c.execute("SELECT 1 FROM txn WHERE client_id=?", (aid,)).fetchone()
        finally:
            c.close()
    except sqlite3.Error as e:
        raise StoreFail(f"{e} (attempt {aid}); nothing written, the line as it was") from None
    if landed:
        return as_
    if stand_in and line.get("state") == "withdrawn":
        raise Refused(f"line {aid} is withdrawn; nothing written")
    if stand_in and (kept is None or not line.get("psha")):
        raise Refused(f"resend-unheld: line {aid} holds nothing its write could be sent again by; withdraw it and give "
                      "the job again; nothing written")
    if kept is not None and line.get("psha") and _sha(kept)[:PSHA] != line["psha"]:
        raise Refused(_changed(aid, stand_in))
    return as_


PSHA = 32


def _changed(aid, stand_in):
    return (f"resend-changed: the payload kept for {aid} is not the one its line was made with; nothing written; withdraw "
            + (f"{aid} and give the job again" if stand_in else f"{aid}, or write --retry {aid} with its payload"))


def _bare_words(word, aid, seq):
    """All that a sitting is told of an ai-recorder's write it sent again and that did not go: its class, its id and its
    seq; the error's own text may hold a word of the AI's side."""
    if word == "unconfirmed":
        return (f"an ai-recorder's write sent again: landed at seq {seq}, not confirmed (attempt {aid}); "
                f"write --retry {aid} settles it")
    if word == "failed":
        return f"an ai-recorder's write sent again: failed, nothing written (attempt {aid}); write --retry {aid} once more"
    return (f"an ai-recorder's write sent again: {word}, nothing written (attempt {aid}); withdraw {aid} and give the "
            "job again")


def attempt(kind, actor: Actor, payload: bytes, apply: Callable[[Txn], None], retry=None, sealed=False,
            home=None, client_id=None, own=None, stand=None) -> dict:
    """DESIGN §5 steps 1-9. Returns the ack {ok, seq, client_id[, earlier, same_payload]}; raises StoreFail,
    Stale or Refused with the journal line left open (failed, stale, refused, unconfirmed). `client_id`: a first
    attempt's id given by the caller (`first-import` names it in its report before the attempt, item 43 B4.2).
    `own`: a write the hook makes for itself, in words; its line carries them and no payload file. Failed or
    unconfirmed, it stands for the hook to try again and bars nothing (journal.own_left); refused or stale, it could
    never land and is struck. Such a line is retried with `own` only: a session's retry of it is refused, the line as
    it was. The line of a write neither the hook's own nor sealed says who made it (`made_by`) and which bytes (`psha`);
    by them a retry is judged (`_resend`), and the kind it is judged as is `txn.actor` and the `actor` of the Txn that
    `apply` gets, while the line names the process that runs. A comparer's or reviewer's line turned `stale` or `refused`
    keeps no payload file; the error and the line's `payload` say so. `stand(conn)`: the actor this write is judged as, where
    only the store can tell it (undo)."""
    _umask()
    if isinstance(payload, str):
        payload = payload.encode()
    payload = payload or b""
    j = journal.journal(home)
    if not j.ok():
        raise StoreFail("journal unreadable: " + paths.journal_bin(home))
    pid = os.getpid()
    me = {"session": actor.session, "pid": pid, "pstart": journal.pstart(pid), "at": now(), "call": actor.call,
          "actor": actor.agent_id or "main", "kind": actor.kind, "state": "open", "payload": None, "seq": None}
    as_ = actor                                          # who the write is judged as and written by
    maker = actor.kind                                   # whose words they are
    if own:
        me["own"] = own
    # 1. the line first (rule 6: a retry looks up its id first, then the payload)
    if retry:
        aid = retry
        if not own:
            line = j.find(aid)[1]
            _not_own(line)
            if line:
                as_ = _resend(line, actor, payload, home)
                maker = me["made_by"] = journal.made(line)    # said by a line of before `made_by` too, from here on
        slot = j.claim({**me, "id": aid}, reuse_id=aid)
        if slot is None:
            raise StoreFail(f"no journal line {aid} to retry")
    else:
        aid = client_id or "a" + uuid.uuid4().hex[:12]
        if not own and not sealed:
            me.update(made_by=actor.kind, psha=_sha(payload)[:PSHA])
        slot = j.claim({"id": aid, **me})
        if slot is None:
            raise StoreFail("journal full: no struck or withdrawn line to reuse")

    def fail(exc, state, **kw):
        if own:                                          # no attempt id in the words: it is none of the session's
            exc = type(exc)(str(exc).replace(f" (attempt {aid})", ""))
            state = "struck" if state in ("refused", "stale") else state
        elif as_ is not actor and as_.kind == "ai-recorder" and actor.kind != "principal":
            exc = type(exc)(_bare_words(state, aid, kw.get("seq")))
        elif maker in NOT_RESENT and state in ("stale", "refused") and not sealed:
            kw["payload"], said = _unkept(aid, home)
            exc = type(exc)(str(exc) + said)
        j.set(slot, state=state, cause=str(exc)[:200], **kw)
        raise exc

    pf = paths.payload_file(aid, home)
    bare = bool(retry) and not own and not payload.strip()

    def take_payload():
        if sealed:
            j.set(slot, payload="withheld: sealed")      # a seal's body never goes into a file
            return payload
        if own:
            return payload
        if payload.strip():
            saved = _payload_save(aid, payload, home)
            j.set(slot, payload=saved, **({"psha": _sha(payload)[:PSHA]} if retry else {}))    # it follows the bytes kept
            return payload
        try:
            saved = _saved(aid, home) if retry else None
        except StoreFail as e:
            fail(StoreFail(f"{e} (attempt {aid})"), "failed")
        if saved is not None:
            held = (j.find(aid)[1] or {}).get("psha")    # read again: another retry may have saved others meanwhile
            if held and _sha(saved)[:PSHA] != held:
                fail(Refused(_changed(aid, as_ is not actor and actor.kind != "principal")), "refused")
            j.set(slot, payload=pf)
            return saved
        fail(Refused(f"no payload (attempt {aid})"), "refused")

    if not retry:                                        # a first attempt's payload is saved before anything fails
        payload = take_payload()
    # 2. store id, host, free space
    try:
        c = open_store(home, "rw")
    except StoreFail as e:
        fail(StoreFail(f"{e} (attempt {aid})"), "failed")
    try:
        if retry:                                        # rule 6: the id is looked up before a payload is saved or asked
            try:
                r = c.execute("SELECT seq, payload_sha FROM txn WHERE client_id=?", (aid,)).fetchone()
            except sqlite3.Error as e:
                fail(StoreFail(f"{e} (attempt {aid})"), "failed")
            if r:
                return _landed(j, slot, aid, r, payload, pf, fail)
            payload = take_payload()
        psha = _sha(payload)
        free = _free(home)
        if free < paths.min_free():
            fail(StoreFail(f"free space {free} under {paths.min_free()} bytes (attempt {aid})"), "failed")
        # 3. BEGIN IMMEDIATE, waiting busy_ms
        try:
            c.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as e:
            fail(StoreFail(f"lock wait: {e} (attempt {aid})"), "failed")
        if _fault("sleep_in_begin"):
            time.sleep(float(os.environ.get("PRINCIPAL_FAULT_SLEEP", "30")))
        try:
            r = c.execute("SELECT seq, payload_sha FROM txn WHERE client_id=?", (aid,)).fetchone()
            if r:                                        # only an explicit retry racing another reaches here
                c.execute("ROLLBACK")
                if bare:                                 # as `_landed`: struck, whatever the saved bytes are
                    return _landed(j, slot, aid, r, b"", pf, fail)
                if r[1] != psha:
                    raise Refused(f"attempt {aid} landed earlier at seq {r[0]} with another payload; nothing written")
                j.set(slot, state="struck", seq=r[0], by="retry found it landed")
                _rm(pf)
                return {"ok": True, "seq": r[0], "client_id": aid, "earlier": True, "same_payload": True}
            if stand:
                as_ = stand(c) or actor
            # 4. the txn row, client_id the attempt id
            seq = c.execute("INSERT INTO txn(at, actor, session, kind, client_id, payload_sha) VALUES(?,?,?,?,?,?)",
                            (now(), as_.kind, as_.session, kind, aid, psha)).lastrowid
            t = Txn(c, seq, as_)
            t.payload = payload
            # 5, 6. guards and rows
            apply(t)
            record.guard_content(t, kind, as_)         # guard 2: at `files` no content goes into the store
            if t.n == 0:
                raise Refused("the attempt changes no row")
            want = _sha(_jdump(t.rows).encode())
            if _fault("kill_before_commit"):
                os.kill(os.getpid(), signal.SIGKILL)
            c.execute("COMMIT")                          # 7. synchronous=FULL
        except Stale as e:
            _rollback(c)
            again = (f"withdraw {aid} and give the job again"    # a stand-in has no words to mend it by
                     if as_ is not actor and actor.kind != "principal" else f"read again, then write --retry {aid}"
                     + (" with its ops made anew" if maker in NOT_RESENT else ""))
            fail(Stale(f"{e}; {again}"), "stale")
        except Refused as e:
            _rollback(c)
            fail(Refused(f"{e} (attempt {aid})"), "refused")
        except StoreFail as e:                           # a fault of the flag: the line is closed, never left `open`
            _rollback(c)
            fail(StoreFail(f"{e} (attempt {aid})"), "failed")
        except (sqlite3.IntegrityError, LookupError, ValueError, TypeError) as e:
            _rollback(c)
            fail(Refused(f"{type(e).__name__}: {e} (attempt {aid})"), "refused")
        except sqlite3.Error as e:
            _rollback(c)
            fail(StoreFail(f"{e} (attempt {aid})"), "failed")
    finally:
        c.close()
    if _fault("kill_after_commit"):
        os.kill(os.getpid(), signal.SIGKILL)
    # 8. a fresh connection reads the change rows of that seq back against the hash intended
    try:
        if _fault("readback"):
            raise OSError("injected read-back failure")
        d = open_store(home, "ro")
        try:
            got = [tuple(r) for r in d.execute("SELECT tbl, key, op, old, new FROM change WHERE seq=? ORDER BY n", (seq,))]
        finally:
            d.close()
        if _sha(_jdump([list(r) for r in got]).encode()) != _sha(_jdump([list(r) for r in t.rows]).encode()):
            raise OSError("read-back differs")
    except (OSError, sqlite3.Error, StoreFail) as e:
        fail(StoreFail(f"landed, not confirmed: {e}; write --retry {aid} settles it"), "unconfirmed", seq=seq)
    # 9. struck, payload deleted, the ack
    j.set(slot, state="struck", seq=seq)
    _rm(pf)
    return {"ok": True, "seq": seq, "client_id": aid}


def _landed(j, slot, aid, r, payload, pf, fail) -> dict:
    """A retry whose id landed: struck with its seq. A different payload given is refused and the saved one is kept, so
    a retry with it still settles the line. With none given the line is struck whatever the saved one says; one that is
    not what landed is no copy of it, so its file is kept and the ack says so (`same_payload` false, `kept` true)."""
    seq, sha = r
    given = payload if payload.strip() else None
    if given is None:
        same = None
        try:
            with open(pf, "rb") as fh:
                same = _sha(fh.read()) == sha
        except FileNotFoundError:
            pass
        except OSError:
            same = False
        j.set(slot, state="struck", seq=seq, by="retry found it landed")
        ack = {"ok": True, "seq": seq, "client_id": aid, "earlier": True, "same_payload": same}
        if same is False:
            return {**ack, "kept": True}
        _rm(pf)
        return ack
    if _sha(given) != sha:
        fail(Refused(f"attempt {aid} landed earlier at seq {seq} with another payload; nothing written; "
                     f"retry with no payload, or withdraw {aid}, settles the line"), "refused", seq=seq)
    j.set(slot, state="struck", seq=seq, by="retry found it landed")
    _rm(pf)
    return {"ok": True, "seq": seq, "client_id": aid, "earlier": True, "same_payload": True}


def _rollback(c):
    try:
        c.execute("ROLLBACK")
    except sqlite3.Error:
        pass


# ---------------------------------------------------------------- write ops

def _owner(op):
    return op.get("owner") or DEFAULT_OWNER


def _fields(op, forbid=frozenset()):
    f = op.get("fields") or {}
    if not isinstance(f, dict):
        raise Refused("fields must be an object")
    bad = [k for k in f if k in forbid]
    if bad:
        raise Refused(f"fields may not set {', '.join(bad)}")
    return f


def _need(op, *names):
    for n in names:
        if op.get(n) in (None, ""):
            raise Refused(f"op {op.get('op')} needs {n}")


def _next_ord(t, tbl, where: dict, col="ord"):
    w, a = t._where(where)
    return t.c.execute(f'SELECT coalesce(max("{col}"), -1) + 1 FROM "{tbl}" WHERE {w}', a).fetchone()[0]


def _op_node(t, op, actor):
    _need(op, "id")
    owner, nid = _owner(op), op["id"]
    if t.node(owner, nid) is not None:
        raise Refused(f"node id {nid} is in use")
    if t.c.execute("SELECT 1 FROM alias WHERE owner=? AND old=?", (owner, nid)).fetchone():
        raise Refused(f"node id {nid} is an alias")
    fields = _fields(op, NODE_FIXED)
    raiser = None
    if op.get("root"):
        side = op.get("side")
        if side not in SIDES:
            raise Refused("a root names its side: user, ai or tradition")
    elif op.get("raiser"):
        raiser = t.node(owner, op["raiser"])
        if raiser is None:
            raise Refused(f"no raiser {op['raiser']}")
        side = raiser["side"]
        if op.get("side") not in (None, side):
            raise Refused(f"a new node takes its raiser's side ({side})")
    else:
        raise Refused(f"new node {nid} has no raiser and no root act")
    require_write(actor, side)
    if fields.get("state") == "withdrawn":
        raise Refused("a new node is not withdrawn")
    _pressure_by(fields, None)
    t.put("node", {"owner": owner, "id": nid}, {**fields, "side": side, "seq": t.seq, "root": 1 if op.get("root") else 0})
    t.touched.add((owner, nid))
    if raiser is not None:
        dst = t.node(owner, nid)["rid"]
        th = int(op.get("thesis", 0))
        t.put("edge", {"src": raiser["rid"], "thesis": th, "kind": op.get("edge_kind", "term"), "dst": dst,
                       "relation": op.get("relation", "")},
              {"ord": _next_ord(t, "edge", {"src": raiser["rid"], "thesis": th})})
        t.touch(owner, raiser["id"])


def _pressure_by(fields, n):
    """A change of `pressure` (set or lifted) carries `pressure_by`, the row stating the user's priority, or is
    refused (STRUCTURE §4 table; PRIMING §5 test Pressure). Which rows it may cite is checked by a later package."""
    if "pressure" not in fields:
        return
    if n is None and fields["pressure"] is None:
        return
    if n is not None and n.get("pressure") == _val(fields["pressure"]):
        return
    if fields.get("pressure_by") in (None, ""):
        raise Refused("a change of pressure names no pressure_by (the row stating the priority)")


def _op_set(t, op, actor):
    _need(op, "node")
    n = t.guard(_owner(op), op["node"], op.get("if_seq"))
    require_write(actor, n["side"])
    fields = _fields(op, NODE_FIXED)
    if not fields:
        raise Refused("set names no field")
    if all(n.get(k) == _val(v) for k, v in fields.items()):
        return                                           # changes nothing; an attempt changing no row is refused
    _pressure_by(fields, n)
    t.put("node", {"owner": n["owner"], "id": n["id"]}, {**fields, "seq": t.seq})
    t.touched.add((n["owner"], n["id"]))


def _op_thesis(t, op, actor):
    _need(op, "node", "ord")
    n = t.guard(_owner(op), op["node"], op.get("if_seq"))
    fields = _fields(op, {"node", "ord"})
    key = {"node": n["rid"], "ord": int(op["ord"])}
    old = t.row("thesis", key)
    sides = {fields.get("side") or (old and old.get("side")) or n["side"]}
    if old:                                              # the old row's side: a NULL side is its node's (user's words)
        sides.add(old.get("side") or n["side"])
    for s in sides:                                      # an AI answer on a user's node carries side on its thesis
        require_write(actor, s)
    if op.get("drop"):
        if not t.drop("thesis", key):
            raise Refused(f"no thesis {op['ord']} on {n['id']}")
    else:
        t.put("thesis", key, fields)
    t.touch(n["owner"], n["id"])


def _drop_fields(t, n, thesis, kind, ord_):
    """What a removed edge or application had beside its columns (`node.extra`, by kind:ord; transfer.py) goes with it, or
    the next one to take its ord would be exported with it. `n`: the node's row, read in this op."""
    extra = json.loads(n["extra"] or "{}")
    shape = (extra.get("~theses") or {}).get(str(thesis)) or {}
    if (shape.get("fields") or {}).pop(f"{kind}:{ord_}", None) is not None:
        t.put("node", {"owner": n["owner"], "id": n["id"]}, {"extra": extra})


def _edge_key(t, op, src):
    _need(op, "dst", "kind")
    dst = t.node(_owner(op), op["dst"])
    if dst is None:
        raise Refused(f"no node {op['dst']}")
    return {"src": src["rid"], "thesis": int(op.get("thesis", 0)), "kind": op["kind"], "dst": dst["rid"],
            "relation": op.get("relation") or ""}


def _op_edge(t, op, actor):
    _need(op, "src")
    src = t.guard(_owner(op), op["src"], op.get("if_seq"))
    require_write(actor, src["side"])
    key = _edge_key(t, op, src)
    fields = _fields(op, set(key))
    if "ord" not in fields and t.row("edge", key) is None:
        fields["ord"] = _next_ord(t, "edge", {"src": key["src"], "thesis": key["thesis"]})
    t.put("edge", key, fields)
    t.touch(src["owner"], src["id"])


def _op_unedge(t, op, actor):
    _need(op, "src")
    src = t.guard(_owner(op), op["src"], op.get("if_seq"))
    require_write(actor, src["side"])
    key = _edge_key(t, op, src)
    old = t.row("edge", key)
    if old is None:
        raise Refused("no such edge")
    at = (key["src"], key["thesis"], key["kind"], old["ord"])
    first = t.c.execute("SELECT dst, relation FROM edge WHERE src=? AND thesis=? AND kind=? AND ord=? ORDER BY rowid",
                        at).fetchone()                   # of two at one ord the fields are the first's, as an export reads
    t.drop("edge", key)
    if first == (key["dst"], key["relation"]):
        _drop_fields(t, src, *at[1:])
    t.touch(src["owner"], src["id"])


def _op_application(t, op, actor):
    _need(op, "node")
    n = t.guard(_owner(op), op["node"], op.get("if_seq"))
    require_any_write(actor, (n["side"], "application"))
    th = int(op.get("thesis", 0))
    key = {"node": n["rid"], "thesis": th,
           "ord": int(op["ord"]) if op.get("ord") is not None else _next_ord(t, "application", {"node": n["rid"], "thesis": th})}
    fields = _fields(op, set(key))
    if fields.get("target") is not None:
        tg = t.node(n["owner"], fields["target"])
        if tg is None:
            raise Refused(f"no node {fields['target']}")
        fields["target"] = tg["rid"]
    if op.get("drop"):
        if not t.drop("application", key):
            raise Refused("no such application")
        _drop_fields(t, n, th, "application", key["ord"])
    else:
        t.put("application", key, fields)
    t.touch(n["owner"], n["id"])


def _op_item(t, op, actor):
    _need(op, "node", "kind")
    n = t.guard(_owner(op), op["node"], op.get("if_seq"))
    require_write(actor, n["side"])
    key = {"node": n["rid"], "kind": op["kind"],
           "ord": int(op["ord"]) if op.get("ord") is not None else _next_ord(t, "item", {"node": n["rid"], "kind": op["kind"]})}
    fields = _fields(op, set(key))
    if "body" in fields:                                 # item.body is JSON of whatever the op gives
        fields["body"] = _jdump(fields["body"])
    if op.get("drop"):
        if not t.drop("item", key):
            raise Refused("no such item")
    else:
        t.put("item", key, fields)
    t.touch(n["owner"], n["id"])


def _op_withdraw_node(t, op, actor):
    _need(op, "node", "reason")
    n = t.guard(_owner(op), op["node"], op.get("if_seq"))
    require_write(actor, n["side"])
    if n["state"] == "withdrawn":
        raise Refused(f"{n['id']} is already withdrawn")
    extra = json.loads(n["extra"] or "{}")
    extra["withdrawn"] = {"reason": op["reason"], "from": n["state"]}
    t.put("node", {"owner": n["owner"], "id": n["id"]}, {"state": "withdrawn", "extra": extra, "seq": t.seq})
    t.touched.add((n["owner"], n["id"]))


# The kinds that read the AI's side and report to a session that does not: their report is a kind and numbers (CODE-C §1)
SHAPED = frozenset({"comparer", "reviewer", "ai-recorder"})
REPORT_MAX, REPORT_NUMBERS = 400, 20
REPORT_ID = re.compile(r"o[0-9a-f]{12}|report-([a-z-]+)-[0-9a-f]{1,64}")


def _once(pairs):
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("a key twice")
    return dict(pairs)


def _report_shape(t, op):
    """Refused `report-shape` unless the report is `{kind, rid?, rids?, n?}` and nothing else; its words are never
    said back. A `case` report asks for a case of the user's side: each row it names is a node of that side."""
    from . import view
    kinds = set(view.REPORT_KINDS) | {"case", "late"}

    def whole(v):
        return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 2 ** 63

    def no(why):
        raise Refused(f"report-shape: {why}; a report of this kind is JSON {{kind, rid?, rids?, n?}}, at most "
                      f"{REPORT_NUMBERS} whole numbers and {REPORT_MAX} characters")
    text = _val(op["text"])
    if not isinstance(text, str) or len(text) > REPORT_MAX:
        no("no text, or too long")
    try:
        b = json.loads(text, object_pairs_hook=_once)
    except (ValueError, RecursionError):
        b = None
    if not isinstance(b, dict) or set(b) - {"kind", "rid", "rids", "n"}:
        no("not that object")
    if not isinstance(b.get("kind"), str) or b["kind"] not in kinds:
        no("no kind of report")
    if "rids" in b and not isinstance(b["rids"], list):
        no("rids is no list")
    rids = b.get("rids", []) + ([b["rid"]] if "rid" in b else [])
    numbers = rids + ([b["n"]] if "n" in b else [])
    if len(numbers) > REPORT_NUMBERS or not all(whole(v) for v in numbers):
        no("not so many whole numbers")
    if op.get("id"):
        m = REPORT_ID.fullmatch(op["id"]) if isinstance(op["id"], str) else None
        if not m or (m[1] and m[1] not in kinds):
            no("an id that is not a report's")
    if b["kind"] == "case":
        for rid in rids:
            n = t.row("node", {"rid": rid})
            if n is None or n["side"] == "ai":
                no("a case is asked for by rows of the user's side only")


def _op_owed(t, op, actor):
    _need(op, "kind", "text")
    require_write(actor, "report" if op["kind"] == "report" else "owed")
    if op["kind"] == "report" and actor.kind in SHAPED:
        _report_shape(t, op)
    oid = op.get("id") or "o" + uuid.uuid4().hex[:12]
    if t.row("owed", {"id": oid}) is not None:
        raise Refused(f"owed {oid} exists")
    t.put("owed", {"id": oid}, {"kind": op["kind"], "text": op["text"], "opened": now()})


def _op_close_owed(t, op, actor):
    _need(op, "id")
    r = t.row("owed", {"id": op["id"]})
    if r is None:
        raise Refused(f"no owed {op['id']}")
    require_write(actor, "report" if r["kind"] == "report" else "owed")
    if r["closed"]:
        raise Refused(f"owed {op['id']} is closed")
    t.put("owed", {"id": op["id"]}, {"closed": now(), "closed_to": op.get("closed_to")})


PROPOSAL_ID = re.compile(r"p[0-9a-f]{12}")              # neutral: a sitting reads it, and its maker reads both sides


def _op_row(t, op, actor):
    tbl = op.get("table")
    if tbl in FORBIDDEN:
        raise Refused(f"{tbl} is not written through write; it has its own path")
    if tbl not in ROW_TABLES:
        raise Refused(f"row: no table {tbl!r} (page_doc, doc, line, line_round, intent, case, case_node, alias, proposal)")
    require_write(actor, tbl)
    key = op.get("key")
    if not isinstance(key, dict) or not key:
        raise Refused("row needs a key")
    key = dict(key)
    if tbl == "doc" and key.get("kind") in DOC_OWN_PATH:
        raise Refused(f"doc kind {key['kind']} has its own path")
    if "owner" in _cols(t.c, tbl) and "owner" not in key:
        key["owner"] = DEFAULT_OWNER
    if tbl == "case_node" and "node" in key and not isinstance(key["node"], int):
        nd = t.node(key["owner"], key["node"])
        if nd is None:
            raise Refused(f"no node {key['node']}")
        key["node"] = nd["rid"]
    pk = _pk(t.c, tbl)
    if set(key) != pk:                                   # a part of a key would reach every row it matches
        raise Refused(f"row {tbl}: the key is the whole primary key ({', '.join(sorted(pk))}), "
                      f"not {', '.join(sorted(key))}")
    t.not_an_interviews(tbl, key)
    fields = _fields(op, set(key) | {"seq"})
    old = t.row(tbl, key)
    if tbl == "proposal" and old is None and not (isinstance(key["id"], str) and PROPOSAL_ID.fullmatch(key["id"])):
        raise Refused("proposal-id: a proposal's id is `p` and 12 of 0-9a-f, and no words")
    if old is not None:                                  # rule 4: no unseen overwrite
        if op.get("if_seq") is None:
            raise Refused(f"an edit of {tbl} {key} names no if_seq")
        if int(op["if_seq"]) != old["seq"]:
            raise Stale(f"{tbl} {key} at seq {old['seq']}, read at {op['if_seq']}")
    if tbl == "alias" and old is None:
        if t.node(key["owner"], key["old"]) is not None:
            raise Refused(f"alias {key['old']} names a node in use")
    t.put(tbl, key, {**fields, "seq": t.seq})


def _op_place(t, op, actor) -> dict:
    """A drawn answer made a node of the AI's side, its words copied by the store (draws.py); returns its part of the
    ack."""
    require_write(actor, "ai")
    try:
        draws = importlib.import_module(__package__ + ".draws")
    except ModuleNotFoundError as e:
        if e.name != __package__ + ".draws":
            raise StoreFail(f"place: {e}") from None
        draws = None
    if not hasattr(draws, "place"):
        raise Refused("not-built: place")
    return draws.place(t, op, actor)


OPS = {"node": _op_node, "set": _op_set, "thesis": _op_thesis, "edge": _op_edge, "unedge": _op_unedge,
       "application": _op_application, "item": _op_item, "withdraw_node": _op_withdraw_node, "owed": _op_owed,
       "close_owed": _op_close_owed, "row": _op_row, "place": _op_place}


def apply_ops(t: Txn, ops, actor: Actor) -> list:
    """Every op in its order; returns what the ops have to say in the ack (`place` alone has)."""
    said = []
    if not isinstance(ops, list) or not ops:
        raise Refused("no ops")
    for op in ops:
        if not isinstance(op, dict):
            raise Refused("an op is an object")
        k = op.get("op")
        if k in FORBIDDEN:
            raise Refused(f"op {k} is not written through write")
        if k not in OPS:
            raise Refused(f"unknown op {k!r}")
        part = OPS[k](t, op, actor)
        if part is not None:
            said.append(part)
    return said


CITE = re.compile(r"\[([A-Za-z0-9][\w.:\-]*)\]")
# the written text of each op, by op name (CONTRACT "Schema": thesis title and text, item lead and body, node
# question and body)
TEXT_FIELDS = {"node": ("question", "body"), "set": ("question", "body"), "thesis": ("title", "text"),
               "item": ("lead", "body")}


def _cited_ids(ops) -> list[tuple[str, str]]:
    """(owner, id) for each `[id]` in the text an op writes, in order, once each."""
    out: list = []
    for op in ops:
        f = op.get("fields") if isinstance(op, dict) else None
        if not isinstance(f, dict):
            continue
        for k in TEXT_FIELDS.get(op.get("op"), ()):
            v = f.get(k)
            if v is None:
                continue
            text = v if isinstance(v, str) else _jdump(v)
            for m in CITE.finditer(text):
                key = (_owner(op), m.group(1))
                if key not in out:
                    out.append(key)
    return out


def _cited_node(t, owner, nid):
    """The node an id names, the alias followed (a chain at most 16 long); None when it names none."""
    seen = set()
    while nid not in seen and len(seen) < 16:
        n = t.node(owner, nid)
        if n is not None:
            return n
        seen.add(nid)
        r = t.c.execute("SELECT new FROM alias WHERE owner=? AND old=?", (owner, nid)).fetchone()
        if r is None:
            return None
        nid = r[0]
    return None


def _log_subject(t, session) -> int:
    """The session's open subject (latest rid), else its `unknown` subject, made on demand."""
    r = t.c.execute("SELECT rid FROM subject WHERE session=? AND closed IS NULL AND text<>'unknown' "
                    "ORDER BY rid DESC LIMIT 1", (session,)).fetchone()
    if r:
        return r[0]
    r = t.c.execute("SELECT rid FROM subject WHERE session=? AND text='unknown' ORDER BY rid LIMIT 1",
                    (session,)).fetchone()
    if r:
        return r[0]
    return t.c.execute("INSERT INTO subject(session, text, opened) VALUES(?, 'unknown', ?)",
                       (session, now())).lastrowid


def log_writes(t, ops, actor: Actor) -> int:
    """The log of writes (RELEVANCE §4), in the write's own transaction: `written` for each node the ops touched,
    `cited` for each existing `[id]` in written text. Of a main session's write, and of a `recorder`'s, a helper's or one
    a sitting sent again in its stead: it is the sitting's, and goes under its session's subject. The log's rows and an
    `unknown` subject are not `change` rows (undo leaves them; they are acts, not graph state). Returns the rows that failed
    to land (0 when all did): a log failure never fails the write."""
    if actor is None or not actor.session or actor.session == "unknown":
        return 0
    if actor.agent_id and actor.kind != "recorder":
        return 0
    rows: list = []
    try:
        t.c.execute("SAVEPOINT log_writes")
    except sqlite3.Error:
        return 1
    try:
        for owner, nid in sorted(t.touched):
            n = t.node(owner, nid)
            if n is not None:
                rows.append((n["rid"], "written", n["side"]))
        for owner, nid in _cited_ids(ops):
            n = _cited_node(t, owner, nid)
            if n is not None:
                rows.append((n["rid"], "cited", n["side"]))
        if rows:
            subj = _log_subject(t, actor.session)
            # INSERT OR IGNORE here only: the log's key is its uniqueness (RELEVANCE §4)
            t.c.executemany("INSERT OR IGNORE INTO log(subject, node, act, actor, side, seal, seq) "
                            "VALUES(?,?,?,?,?,'',?)",
                            [(subj, rid, act, actor.kind, side, t.seq) for rid, act, side in rows])
        t.c.execute("RELEASE log_writes")
        return 0
    except sqlite3.Error:
        t.c.execute("ROLLBACK TO log_writes")
        t.c.execute("RELEASE log_writes")
        return len(rows) or 1


def write(ops, actor: Actor, retry=None, home=None) -> dict:
    """`principal write`: many ops in one attempt, whole or not at all. With retry and ops None, the saved payload.
    A main session's write, and a recorder's, logs its acts in the same transaction (log_writes); the ack says
    `log_failed: n` when the log's rows did not land, and `placed` holds what each `place` answered. A retry is judged as
    `attempt` says; a sitting that sent an ai-recorder's write again is told `ok`, the seq and the id alone."""
    payload = b"" if ops is None else json.dumps({"ops": ops}, separators=(",", ":")).encode()
    failed = {"n": 0, "placed": []}

    def run(t):
        by = t.actor
        if by is None or by.kind is None:
            raise Refused("an actor with no kind writes nothing")
        try:
            d = json.loads(t.payload)
        except ValueError as e:
            raise Refused(f"payload is not JSON: {e}")
        if not isinstance(d, dict) or "ops" not in d:
            raise Refused("payload has no ops")
        placed = apply_ops(t, d["ops"], by)
        failed["n"] = log_writes(t, d["ops"], by)
        failed["placed"] = placed if by is actor or by.kind != "ai-recorder" or actor.kind == "principal" else []

    ack = attempt("write", actor, payload, run, retry=retry, home=home)
    if failed["n"]:
        ack["log_failed"] = failed["n"]
    if failed["placed"]:
        ack["placed"] = failed["placed"]
    return ack


# ---------------------------------------------------------------- withdraw, undo

def withdraw(attempt_id, reason, actor: Actor, home=None) -> dict:
    """Give a line up on purpose (DESIGN §5; rule 7: refused while the writing process lives). Logged as a txn."""
    if actor is None or actor.kind is None:
        raise Refused("an actor with no kind withdraws nothing")
    if not reason:
        raise Refused("withdraw names a reason")
    j = journal.journal(home)
    i, line = j.find(attempt_id)
    if line is None:
        raise Refused(f"no journal line {attempt_id}")
    _not_own(line)
    if line.get("state") in journal.REUSABLE:
        raise Refused(f"line {attempt_id} is {line['state']}")
    if journal.alive(line):
        raise Refused(f"line {attempt_id}: its writer (pid {line.get('pid')}) still lives")
    c = open_store(home, "ro")                           # rule 6: the id is looked up before the attempt
    try:
        r = c.execute("SELECT seq FROM txn WHERE client_id=?", (attempt_id,)).fetchone()
    finally:
        c.close()
    if r:
        j.set(i, state="struck", seq=r[0], by="withdraw found it landed", at=now())
        _rm(paths.payload_file(attempt_id, home))
        return {"ok": True, "seq": r[0], "client_id": attempt_id, "landed": True, "struck": attempt_id}
    payload = _jdump({"withdraw": attempt_id, "reason": reason}).encode()

    def run(t):
        if t.c.execute("SELECT 1 FROM txn WHERE client_id=?", (attempt_id,)).fetchone():
            raise Refused(f"attempt {attempt_id} landed; nothing to withdraw")
        t.rec("journal", {"id": attempt_id}, "upd", {"state": line.get("state")},
              {"state": "withdrawn", "reason": reason})

    ack = attempt("withdraw", actor, payload, run, home=home)
    j.set(i, state="withdrawn", cause=str(reason)[:200], by=f"withdraw seq {ack['seq']}", at=now())
    _rm(paths.payload_file(attempt_id, home))
    return {**ack, "withdrawn": attempt_id}


_NODE_TABLES = {"thesis": "node", "item": "node", "application": "node", "edge": "src"}


def _side_token(t, tbl, img):
    """What a writer must be allowed to write to restore this row: a node's side, or the row's token."""
    if tbl == "node":
        return img.get("side")
    if tbl in _NODE_TABLES:
        r = t.c.execute("SELECT side FROM node WHERE rid=?", (img.get(_NODE_TABLES[tbl]),)).fetchone()
        s = img.get("side") if tbl == "thesis" and img.get("side") else (r[0] if r else None)
        return s
    if tbl == "owed":
        return "report" if img.get("kind") == "report" else "owed"
    return tbl


def undo(seq, actor: Actor, home=None) -> dict:
    """DESIGN §12: write the old images of seq as a new write; refused when a later seq touched the same row.
    `rev` only rises; a node row is never deleted (an inserted node is withdrawn instead, by withdraw_node).
    The main thread of a sitting undoes a recorder's seq by the recorder's right, and as `recorder` (CODE-C §3): it
    carries no new words, and an undo so made can be undone the same way. Any other seq by its own right."""
    if actor is None or actor.kind is None:
        raise Refused("an actor with no kind undoes nothing")
    seq = int(seq)
    payload = _jdump({"undo": seq}).encode()

    def stand(c):
        r = c.execute("SELECT actor FROM txn WHERE seq=?", (seq,)).fetchone()
        if r and r[0] == "recorder" and actor.kind == "sitting" and not actor.agent_id:
            return Actor(kind="recorder", session=actor.session, call=actor.call, agent_id="resend")
        return None

    def run(t):
        rows = t.c.execute("SELECT n, tbl, key, op, old, new FROM change WHERE seq=? ORDER BY n DESC", (seq,)).fetchall()
        if not rows:
            raise Refused(f"no change at seq {seq}")
        later = t.c.execute("SELECT count(*) FROM change a JOIN change b ON a.tbl=b.tbl AND a.key=b.key AND b.seq>a.seq "
                            "AND b.seq<>? WHERE a.seq=?", (t.seq, seq)).fetchone()[0]
        if later:
            raise Refused(f"a later write touched a row of seq {seq}")
        for n, tbl, key, op, old, new in rows:
            if tbl in FORBIDDEN or tbl == "journal":
                raise Refused(f"seq {seq} touched {tbl}, which undo does not restore")
            key, old, new = json.loads(key), old and json.loads(old), new and json.loads(new)
            img = old if old is not None else new
            tok = _side_token(t, tbl, img)
            if tok is not None:
                require_write(t.actor, tok)
            if op == "ins":
                if tbl == "node":
                    raise Refused("undo would delete a node; withdraw it instead")
                t.drop(tbl, key)
            else:
                vals = {k: v for k, v in old.items() if k not in key and k != "rid"}
                if tbl == "node":
                    cur = t.row("node", key)
                    vals["seq"] = t.seq
                    if cur is not None:
                        vals["rev"] = cur["rev"] if (cur["rev"] or "") >= (old.get("rev") or "") else old.get("rev")
                    if op == "del":
                        raise Refused("a node row is never deleted, so never restored")
                t.put(tbl, key, vals)
        t.c.execute("UPDATE txn SET undoes=? WHERE seq=?", (seq, t.seq))

    return attempt("undo", actor, payload, run, home=home, stand=stand)


# ---------------------------------------------------------------- epochs

def current_epoch(conn, session) -> int:
    r = conn.execute("SELECT max(n) FROM epoch WHERE session=?", (session,)).fetchone()
    return int(r[0] or 0)


def next_epoch(t, session, reason) -> int:
    """The session's epoch closed, the next one open."""
    n = current_epoch(t.c, session)
    if n:
        r = t.row("epoch", {"session": session, "n": n})
        if r and not r["closed"]:
            t.put("epoch", {"session": session, "n": n}, {"closed": now()})
    t.put("epoch", {"session": session, "n": n + 1}, {"opened": now(), "reason": reason})
    return n + 1


def epoch_owed(conn, session, home=None):
    """The hook's own epoch line of this session (`epoch REASON AT`) that no epoch opened since AT has settled: the
    epoch that stands, if any, is over, its role with it, also while a hook is still writing. None when there is none."""
    r = conn.execute("SELECT opened FROM epoch WHERE session=? ORDER BY n DESC LIMIT 1", (session,)).fetchone()
    try:
        left = journal.journal(home).read()
    except OSError:                                      # no attempt is taken either: the hook says that fault
        return None
    for line in left:
        w = str((line or {}).get("own") or "").split(" ")
        if w[0] == "epoch" and len(w) == 3 and line.get("session") == session \
                and line.get("state") not in journal.REUSABLE and not (r and str(r[0]) >= w[2]):
            return line
    return None


def open_epoch(actor: Actor, reason, home=None, owed=None) -> int:
    """An epoch opens at a session's start and at each /clear, closing the one before (DESIGN §3 Epoch). The hook's own
    write: one that fails leaves its line for the hook's next call. `owed`: that line, tried again."""
    if reason not in ("startup", "clear"):
        raise Refused("an epoch opens at startup or clear")
    box = {}

    def run(t):
        if owed and epoch_owed(t.c, actor.session, home) is None:
            raise Refused("an epoch was opened since")   # a role act came first: its epoch stands
        box["n"] = next_epoch(t, actor.session, reason)

    attempt("epoch", actor, _jdump({"epoch": reason, "session": actor.session}).encode(), run, home=home,
            retry=owed["id"] if owed else None, own=owed["own"] if owed else f"epoch {reason} {now()}")
    return box.get("n", 0)                               # 0: another call of the hook's landed it first


# ---------------------------------------------------------------- health, backup, restore

def _backups(home=None, dest_dir=None):
    d = dest_dir or paths.backup_dir(home)
    try:
        names = sorted(f for f in os.listdir(d) if f.startswith("principal-") and f.endswith(".db"))
    except OSError:
        return []
    return [os.path.join(d, f) for f in names]


def _left_on_files(home):
    """{class: n} of the state files that the flip left in their place; None while nothing here can list them."""
    if importlib.util.find_spec(__package__ + ".carry") is None:
        return None
    from . import carry
    out: dict = {}
    for _path, cls, _key, carried in carry.state_files(home):
        if not carried:
            out[cls] = out.get(cls, 0) + 1
    return out


def health(home=None) -> dict:
    """DESIGN §4: space, quick_check, a write and read-back on its own unlogged row, backup age; and the flag: where
    the record is, whether the notebook is frozen (never which), the state files left at `store`. A fault: not ok."""
    out = {"ok": False, "free": None, "warn": None, "quick_check": None, "readback": False, "backup_age_h": None,
           "record": None, "docs_frozen": None, "left_on_files": {}, "flag_fault": None}
    try:
        flag = record.read(home)
        out["record"], out["docs_frozen"] = flag.record, flag.frozen is not None
        if flag.record == record.STORE:
            out["left_on_files"] = _left_on_files(home)
    except record.RecordFault as e:
        out["flag_fault"] = str(e)
    try:
        out["free"] = _free(home)
        out["warn"] = out["free"] < paths.warn_free()
    except OSError as e:
        out["quick_check"] = f"statvfs: {e}"
        return out
    b = _backups(home)
    if b:
        out["backup_age_h"] = round((time.time() - os.path.getmtime(b[-1])) / 3600, 2)
    c = open_store(home, "rw", busy_ms=paths.busy_ms())
    try:
        out["quick_check"] = c.execute("PRAGMA quick_check").fetchone()[0]
        mark = now() + " " + uuid.uuid4().hex[:6]
        if out["free"] >= paths.min_free():
            c.execute("INSERT INTO health_probe(id, at) VALUES(1, ?) ON CONFLICT(id) DO UPDATE SET at=excluded.at", (mark,))
            d = open_store(home, "ro")
            try:
                out["readback"] = d.execute("SELECT at FROM health_probe WHERE id=1").fetchone()[0] == mark
            finally:
                d.close()
    except sqlite3.Error as e:
        out["quick_check"] = out["quick_check"] or f"error: {e}"
    finally:
        c.close()
    out["ok"] = (out["quick_check"] == "ok" and out["readback"] and out["free"] >= paths.min_free()
                 and out["flag_fault"] is None)
    return out


def backup(home=None, dest_dir=None) -> str:
    """SQLite's online backup API into store/backup/principal-YYYY-MM-DD.db, the newest 7 kept. One at a time (flock on
    the directory): a session may run it too, and two at once would write one temporary file."""
    _umask()
    d = dest_dir or paths.backup_dir(home)
    open_store(home, "ro").close()                       # no store here: said before a directory is made
    os.makedirs(d, mode=0o700, exist_ok=True)
    fd = os.open(d, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return _backup(home, d)
    finally:
        os.close(fd)                                     # and the lock with it


def _backup(home, d) -> str:
    src = open_store(home, "ro")
    dest = os.path.join(d, time.strftime("principal-%Y-%m-%d.db"))
    tmp = dest + ".tmp"
    _rm(tmp)
    try:
        out = sqlite3.connect(tmp)
        try:
            src.backup(out)
            if out.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise StoreFail("backup failed its integrity check")
        finally:
            out.close()
    finally:
        src.close()
    os.chmod(tmp, 0o600)
    with open(tmp, "rb") as fh:
        os.fsync(fh.fileno())
    os.replace(tmp, dest)
    for old in _backups(home, d)[:-paths.BACKUPS_KEPT]:
        _rm(old)
    return dest


def _store_in_use(home) -> bool:
    """Whether a live writer holds a journal line, or another connection holds the store's write lock."""
    try:
        if any(journal.alive(r) and r.get("pid") != os.getpid() for r in journal.lines(open_only=True, home=home)):
            return True
    except OSError:
        pass
    dbp = paths.db(home)
    if not os.path.exists(dbp):
        return False
    try:
        c = sqlite3.connect(f"file:{dbp}?mode=rw", uri=True, isolation_level=None, timeout=0.2)
        try:
            c.execute("BEGIN EXCLUSIVE")
            c.execute("ROLLBACK")
        finally:
            c.close()
    except sqlite3.Error:
        return True
    return False


def _discards(meta) -> list:
    """`discarded` as a list; what is no JSON list is compared as it stands."""
    raw = meta.get("discarded") or "[]"
    try:
        got = json.loads(raw)
    except ValueError:
        got = None
    return got if isinstance(got, list) else [raw]


def _other_generation(st, old, meta) -> bool:
    """Whether the backup is of another generation than what stands here: another list of discarded stores, or an
    import of another freeze. `old`: meta of the store replaced, None where it is gone (then state.json alone says)."""
    freeze = meta.get("import_freeze") or None
    if old is not None and (_discards(old) != _discards(meta) or (old.get("import_freeze") or None) != freeze):
        return True
    if not st.get("store_id"):                           # no store was recorded here: nothing to compare with
        return False
    first = st.get("first_import")
    return ((first.get("freeze_id") if isinstance(first, dict) else None) or None) != freeze


def _kept_flag(st, old, meta) -> tuple:
    """(the flag's three keys, the switch's other rows, the keys taken from the backup): what the restored store must
    say. state.json says the flag; where it says nothing, the store it replaces; where that is gone, the backup. A
    home that names no store knows of a freeze and never of a flip, so its `record` is not asked. A RecordFault of a
    value that cannot be read stops the restore."""
    s = record._side(st, "state.json")
    taken = []
    side = s if st.get("store_id") and s != record.UNSET else None
    if side is None and old is not None:
        side = record._side(old, "the store it replaces")
    if side is None:
        side = record._side(meta, "the backup")
        taken += record.FLAG
        if s.frozen:
            side = side._replace(frozen=s.frozen, freeze_id=s.freeze_id)
            taken = ["record"]
    others = [k for k in record.SWITCH_META if k not in record.FLAG]
    if old is None:
        taken += [k for k in others if k in meta]
    return side, {k: (meta if old is None else old).get(k) for k in others}, taken


def restore(file, home=None, generation=False) -> dict:
    """DESIGN §10: refused while the store is in use; moves principal.db, -wal, -shm aside; copies; integrity check;
    says which seqs were lost; writes state.json with this host (works with none, on an empty home); remakes
    journal.bin and calls.bin when missing or unreadable; records the move as a write. The switch's flag is written
    into the copy before it goes live (`_kept_flag`), so no store stands without it. A backup of another generation
    (from before a discard, or of another freeze's import) is refused unless `generation`; any, while a swap is
    begun and not finished."""
    _umask()
    file = os.path.abspath(file)
    if os.path.realpath(file) == os.path.realpath(paths.db(home) + ".restore"):
        raise Refused("that file is a stopped restore's own copy, which is made anew; name the backup")
    try:
        s = sqlite3.connect(f"file:{file}?mode=ro", uri=True)
        try:
            if s.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise StoreFail(f"{file} fails its integrity check")
            meta = dict(s.execute("SELECT k, v FROM meta").fetchall())
            kept = int(s.execute("SELECT coalesce(max(seq), 0) FROM txn").fetchone()[0])
        finally:
            s.close()
    except sqlite3.Error as e:
        raise StoreFail(f"{file} is not a store: {e}")
    store_id = meta.get("store_id")
    if not store_id:
        raise StoreFail(f"{file} names no store id")
    os.makedirs(paths.home(home), mode=0o700, exist_ok=True)
    with state_lock(home):
        return _restore(file, store_id, kept, home, meta, generation)


def _restore(file, store_id, kept, home, meta, generation):
    st = _state_for_merge(home)
    if st.get("store_id") and st["store_id"] != store_id:
        raise Refused(f"state.json names store {st['store_id']}, the backup {store_id}")
    if _store_in_use(home):
        raise Refused("the store is in use; restore refuses while it is open")
    from . import discard                                # it imports this module
    if discard.pending(home) is not None:                # the swap, gone on with, would take the restored store for its own
        raise Refused("swap-pending: finish it first (switch discard or switch put-back); nothing restored")
    h = paths.home(home)
    for d in (h, paths.store_dir(home), paths.backup_dir(home), paths.payload_dir(home)):
        os.makedirs(d, mode=0o700, exist_ok=True)
    dbp = paths.db(home)
    lost = set()
    old = None                                           # meta of the store replaced, where it is this one and is read
    stamp = time.strftime("%Y%m%dT%H%M%S")
    aside = []
    if os.path.exists(dbp):
        try:
            o = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)
            try:
                rows = dict(o.execute("SELECT k, v FROM meta").fetchall())
                old = rows if rows.get("store_id") == store_id else None
                lost |= {r[0] for r in o.execute("SELECT seq FROM txn WHERE seq>?", (kept,))}
            finally:
                o.close()
        except sqlite3.Error:
            pass
    other = _other_generation(st, old, meta)
    if other and not generation:
        raise Refused("other-generation: the backup is from before a discard, or of another freeze's import; nothing "
                      "restored; `--generation` goes on with it")
    side, others, taken = _kept_flag(st, old, meta)
    tmp = dbp + ".restore"
    _stamped_copy(file, tmp, side, others)
    if _fault("restore-stamped"):
        os.kill(os.getpid(), signal.SIGKILL)
    n = 1                                                # two in one second: the first one's files are never replaced
    while any(os.path.lexists(f"{dbp}.aside-{stamp}{suf}") for suf in ("", "-wal", "-shm")):
        n += 1
        stamp = f"{stamp.split('-')[0]}-{n}"
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(dbp + suf):
            dst = f"{dbp}.aside-{stamp}{suf}"
            os.replace(dbp + suf, dst)
            aside.append(dst)
    j, k = journal.journal(home), journal.calls(home)
    if j.ok():
        try:
            lost |= {int(r["seq"]) for r in j.read() if r and r.get("seq") and int(r["seq"]) > kept}
        except (OSError, ValueError, TypeError):
            j.make()
    else:
        j.make()
    if not k.ok():
        k.make()
    if _fault("restore-aside"):
        os.kill(os.getpid(), signal.SIGKILL)
    os.replace(tmp, dbp)
    _fsync_dir(paths.store_dir(home))
    if _fault("restore-live"):
        os.kill(os.getpid(), signal.SIGKILL)
    c = _connect(dbp, "rw", 10000)
    try:
        ok = c.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        c.close()
    if ok != "ok":
        raise StoreFail(f"restored store fails its integrity check: {ok}")
    flag = {} if side == record.UNSET else {"record": side.record or record.FILES, "docs_frozen": side.frozen or False,
                                            "freeze_id": side.freeze_id}
    merge_state({"store_id": store_id, "host": socket.gethostname(), **flag}, home, defaults={"docs_frozen": False})
    lost_seqs = sorted(lost)
    actor = Actor(kind="principal", session="restore", terminal=True)

    def run(t):
        t.put("meta", {"k": "restored"}, {"v": _jdump({"at": now(), "from": os.path.basename(file),
                                                         "kept_seq": kept, "lost_seqs": lost_seqs})})

    ack = attempt("restore", actor, _jdump({"restore": os.path.basename(file)}).encode(), run, home=home)
    return {"ok": True, "store_id": store_id, "lost_seqs": lost_seqs, "kept_seq": kept, "integrity": ok,
            "aside": aside, "seq": ack["seq"], "record": side.record or record.FILES,
            "docs_frozen": side.frozen is not None, "flag": "from-backup" if taken else "kept", "from_backup": taken,
            "generation": "other-generation" if other else "same"}


def _stamped_copy(file, tmp, side, others):
    """The backup copied to `tmp`, the switch's rows written into it, closed and on the disk: it is not live yet."""
    for suf in ("", "-wal", "-shm", "-journal"):
        _rm(tmp + suf)
    src = sqlite3.connect(f"file:{file}?mode=ro", uri=True)
    try:
        out = sqlite3.connect(tmp, isolation_level=None)
        try:
            src.backup(out)
            out.execute("PRAGMA journal_mode=DELETE")    # one file, nothing beside it; opened live it is WAL again
            out.execute("BEGIN IMMEDIATE")
            rows = dict(others)
            rows.update({k: None for k in record.FLAG} if side == record.UNSET else
                        {"record": side.record or record.FILES, "docs_frozen": side.frozen or "",
                         "freeze_id": side.freeze_id or ""})
            for k, v in rows.items():
                if v is None:
                    out.execute("DELETE FROM meta WHERE k=?", (k,))
                else:
                    out.execute("INSERT OR REPLACE INTO meta(k, v) VALUES(?, ?)", (k, v))
            out.execute("COMMIT")
        finally:
            out.close()
    finally:
        src.close()
    os.chmod(tmp, 0o600)
    with open(tmp, "rb") as fh:
        os.fsync(fh.fileno())
