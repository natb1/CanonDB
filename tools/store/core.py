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
# doc kinds written only through their own modules (doc_rows, board_rows, inhand_rows: WAVE W8; graph: transfer's import)
DOC_OWN_PATH = frozenset({"board", "inhand", "progress", "reach", "smoke", "conventions", "graph"})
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


_AFFINITY: dict = {}


def _as_kept(c, tbl, key: dict) -> dict:
    """`key` as the row holds it: a number given for a text column is the text SQLite keeps, a text for a whole-number
    column the number. `change.key` is what the writer rule (rows.py) and an undo tell a row by, so a row has one key there
    however an op spells it."""
    if tbl not in _AFFINITY:
        _AFFINITY[tbl] = {r[1]: r[2].upper() for r in c.execute(f'PRAGMA table_info("{tbl}")')}
    out = {}
    for k, v in key.items():
        kind, v = _AFFINITY[tbl].get(k), _val(v)
        v = int(v) if isinstance(v, bool) else v
        if v is not None and kind == "TEXT" and not isinstance(v, str):
            v = c.execute("SELECT CAST(? AS TEXT)", (v,)).fetchone()[0]
        elif kind == "INTEGER" and (isinstance(v, float) and v.is_integer() or isinstance(v, str) and re.fullmatch(r"-?[0-9]+", v)):
            v = int(v)
        out[k] = v
    return out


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
        self._check(tbl, {**key, **vals})
        key = _as_kept(self.c, tbl, key)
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
        self._check(tbl, key)
        key = _as_kept(self.c, tbl, key)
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


class _Withdrawn(Refused):
    """A retry whose line's withdrawal landed first."""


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
            # a withdrawal that landed since the line was taken: under this lock it is either seen here or finds this landed
            if retry and c.execute("SELECT 1 FROM txn JOIN change USING(seq) WHERE kind='withdraw' AND tbl='journal'"
                                   " AND key=? LIMIT 1", (_jdump({"id": aid}),)).fetchone():
                raise _Withdrawn(journal.GIVEN_UP % aid)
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
        except _Withdrawn:                               # the line as the withdrawal leaves it, whichever ends first
            _rollback(c)
            j.set(slot, state="withdrawn", by="a retry found it withdrawn")
            _rm(pf)
            raise
        except Refused as e:
            _rollback(c)
            fail(Refused(f"{e} (attempt {aid})"), "refused")
        except StoreFail as e:                           # a fault of the flag: the line is closed, never left `open`
            _rollback(c)
            fail(StoreFail(f"{e} (attempt {aid})"), "failed")
        except OverflowError:
            _rollback(c)
            fail(Refused(f"number-range: a number the store cannot hold (attempt {aid})"), "refused")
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
    halves = [str(k) for k in f if _half(f[k])]
    if halves:                                           # it would land as an escape, and no check or export be made after
        _shape("shape", "half a surrogate pair is no word, and no file could hold it", halves)
    return f


def _half(v) -> bool:
    """Whether a value holds half a surrogate pair, as itself or as the escape that `transfer.dec` reads back."""
    from . import transfer                               # it imports this module
    try:
        _udump(v).encode("utf-8")
        _udump(transfer.dec(v) if isinstance(v, str) else v).encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def _udump(v) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def _need(op, *names):
    for n in names:
        if op.get(n) in (None, ""):
            raise Refused(f"op {op.get('op')} needs {n}")


def _next_ord(t, tbl, where: dict, col="ord"):
    w, a = t._where(where)
    return t.c.execute(f'SELECT coalesce(max("{col}"), -1) + 1 FROM "{tbl}" WHERE {w}', a).fetchone()[0]


# What the check's reader asks of every node: with one of them null it cannot read the node (hypo/model.py)
NODE_ASKED = ("question", "kind", "state", "body", "pressure")
NODE_WORDS = ("question", "kind", "state", "project", "party", "answerer")     # its columns kept as the words they are


def _shape(word, why, names):
    """A write that would leave a row the check cannot read, refused by its class word; fields and keys, never a value."""
    raise Refused(f"{word}: {why} ({', '.join(names)})")


def _empty(v):
    return v is None or (isinstance(v, str) and not v.strip())


def _nulled(fields, old, names):
    """Of `names`, those the op gives as null where the row does not hold null already."""
    return [k for k in names if k in fields and fields[k] is None and (old is None or old.get(k) is not None)]


def _words(word, fields, old, names, plain=()):
    """`fields` with the words of `names` as the import keeps them (transfer.enc): one that would read back as a number,
    a null or a list is kept encoded, so that an answer of `42` is words. What is no string is refused; null is judged
    by `_nulled`, and what stands already is given back as it is. `plain`: columns an export reads as they are."""
    from . import transfer                               # it imports this module
    out, bad = dict(fields), []
    for k in (*names, *plain):
        v = fields.get(k)
        if v is None or (old is not None and old.get(k) == v):
            continue
        if not isinstance(v, str):
            bad.append(k)
        elif k in names and not isinstance(transfer.dec(v), str):
            out[k] = transfer.enc(v)
    if bad:
        _shape(word, "not given as words", bad)
    return out


def _wholes(fields, old):
    """`pressure` and `rev`, which the reader asks as whole numbers; a null is judged by `_nulled`."""
    from . import transfer
    bad = []
    for k in ("pressure", "rev"):
        v = fields.get(k)
        if v is None or (old is not None and old.get(k) == v):
            continue
        v = transfer.dec(v) if isinstance(v, str) else v
        if isinstance(v, bool) or not isinstance(v, int):
            bad.append(k)
    if bad:
        _shape("node-shape", "not a whole number", bad)


def _edge_vals(kind, relation, fields, old):
    """The columns of an edge as the import keeps them, or `edge-shape` where the reader could not read it."""
    from . import transfer
    fields = _words("edge-shape", fields, old, ("title", "cue", "counter", "note", "suspended"))
    a = _val(fields.get("anchor"))
    if a is not None and (old is None or old["anchor"] != a):
        got = transfer.dec(a) if isinstance(a, str) else a
        if not isinstance(got, list) or not all(isinstance(x, str) for x in got):
            _shape("edge-shape", "not a list of runs of words", ["anchor"])
    if old is None and kind == "tradition" and _empty(relation):
        _shape("edge-shape", "a tradition edge needs its", ["relation"])
    return fields


def _faults(key, value) -> int:
    """How many faults hypo's reader finds in a node whose `extra` holds `key` alone, `value` None being its lack."""
    from hypo import model
    from . import transfer
    q = {"id": "x", "tab": "x", "body": "x", "question": "x", "state": "held", "kind": "x", "pressure": 0}
    if value is None:
        pass
    elif key != transfer.THESES_KEY:
        q[key] = value
    else:                                                # an export opens this one by its shape, before any reader does
        kinds = dict(transfer.EDGE_KINDS + (("application", "applications"),))
        if not isinstance(value, dict):
            return 1 << 30
        q["theses"] = []
        for s in value.values():
            s = s if isinstance(s, dict) else {"absent": 0}
            absent, more, fields = s.get("absent", []), s.get("extra", {}), s.get("fields", {})
            if not (isinstance(absent, list) and all(k in transfer.THESIS_LISTS for k in absent)
                    and isinstance(more, dict) and isinstance(fields, dict)
                    and all(isinstance(f, dict) and at.partition(":")[0] in kinds for at, f in fields.items())):
                return 1 << 30
            t = {"title": "x", "text": "x", "state": "held"}
            for at, f in fields.items():
                t.setdefault(kinds[at.partition(":")[0]], []).append(
                    {"to": "x", "title": "x", "relation": "x", "name": "x", "what": "x", "standing": "x", **f})
            q["theses"].append({**t, **more})
    r = model._Reader()
    model.Question.read(r, q, "x")
    return len(r.problems)


def _extra(given, stands):
    """The new `extra`: an object or its JSON text. Every key that stands is given back or dropped on purpose, as null;
    a key that stands as null (an import keeps such) stays."""
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except (ValueError, RecursionError):
            given = None
    if not isinstance(given, dict):
        _shape("node-shape", "not an object, nor the JSON text of one", ["extra"])
    lost = sorted(k for k in stands if k not in given)
    if lost:
        _shape("extra-dropped", "keys that stand are not given back; one is dropped on purpose by giving it as null", lost)
    if given.get("tab") is None and stands.get("tab") is not None:
        _shape("node-shape", "a node keeps its", ["extra.tab"])
    new = {k: v for k, v in given.items() if v is not None or (k in stands and stands[k] is None)}
    moved = [k for k in sorted(new) if k not in stands or _jdump(stands[k]) != _jdump(new[k])]   # 1 is not true
    from . import transfer
    own = transfer.NODE_SKIP | set(transfer.RAW_COLS + transfer.ENC_COLS)     # in `extra` it would hide what stands there
    shadow = [k for k in moved if k in own]
    if shadow:
        _shape("node-shape", "kept in a place of its own, not in extra", ["extra." + k for k in shadow])
    bad = [k for k in moved if _faults(k, new[k]) > _faults(k, stands.get(k))]     # an old fault does not bar an edit
    if bad:
        _shape("node-shape", "not of a shape the check can read", ["extra." + k for k in bad])
    return new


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
        if raiser["state"] == "withdrawn":
            raise Refused(f"withdrawn-raiser: {raiser['id']} is withdrawn, and raises nothing")
        side = raiser["side"]
        if op.get("side") not in (None, side):
            raise Refused(f"a new node takes its raiser's side ({side})")
    else:
        raise Refused(f"new node {nid} has no raiser and no root act")
    require_write(actor, side)
    if fields.get("state") == "withdrawn":
        raise Refused("a new node is not withdrawn")
    if _empty(fields.get("question")):
        _shape("node-shape", "a new node needs its", ["question"])
    nulled = _nulled(fields, None, NODE_ASKED)
    if nulled:
        _shape("node-shape", "given as null", nulled)
    if not isinstance(nid, str):
        _shape("node-shape", "not given as words", ["id"])
    of_edge = [k for k in ("title", "anchor") if k in op]
    if raiser is None and of_edge:
        _shape("node-shape", "a root has no edge to take", of_edge)
    _pressure_by(fields, None)
    _wholes(fields, None)
    fields = _words("node-shape", fields, None, ("body",), NODE_WORDS)
    from . import transfer
    made = {"kind": "root" if raiser is None else "definitional", "state": "held", "pressure": transfer.enc(0),
            "body": transfer.enc(nid), **fields, "extra": {"tab": nid, **_extra(fields.get("extra", {}), {})}}
    t.put("node", {"owner": owner, "id": nid}, {**made, "side": side, "seq": t.seq, "root": 1 if op.get("root") else 0})
    t.touched.add((owner, nid))
    if raiser is not None:
        dst = t.node(owner, nid)["rid"]
        th, kind, rel = int(op.get("thesis", 0)), op.get("edge_kind", "term"), op.get("relation", "")
        title = transfer.enc(fields["question"]) if _empty(op.get("title")) else op["title"]
        t.put("edge", {"src": raiser["rid"], "thesis": th, "kind": kind, "dst": dst, "relation": rel},
              {"ord": _next_ord(t, "edge", {"src": raiser["rid"], "thesis": th}),
               **_edge_vals(kind, rel, {"anchor": op.get("anchor"), "title": title}, None)})
        t.touch(owner, raiser["id"])


def _pressure_by(fields, n):
    """A change of `pressure` (set or lifted) carries `pressure_by`, the row stating the user's priority, or is
    refused (STRUCTURE §4 table; PRIMING §5 test Pressure). A new node's 0 is no priority and needs none. Which rows it
    may cite is checked by a later package."""
    if "pressure" not in fields:
        return
    if n is None and (fields["pressure"] == "0" or (type(fields["pressure"]) is int and fields["pressure"] == 0)):
        return
    if n is not None and n.get("pressure") == _val(fields["pressure"]):
        return
    if fields.get("pressure_by") in (None, ""):
        raise Refused("a change of pressure names no pressure_by (the row stating the priority)")


def _state_moved(actor, n, to):
    """A node is withdrawn by the op that keeps the reason, and no `set` puts back what `unplace` set aside. Whether one
    put back has a raiser, `_left_sound` judges."""
    from .draws import REASONS, UNPLACERS
    if to == "withdrawn":
        raise Refused("set-withdrawn: a node is withdrawn by the op withdraw_node, which names the reason")
    if n["state"] == "withdrawn" and n["side"] == "ai" and actor.kind not in UNPLACERS:
        aside = json.loads(n["extra"] or "{}").get("withdrawn")
        if isinstance(aside, dict) and aside.get("reason") in REASONS:
            raise Refused(f"undo-unplace: only {', '.join(UNPLACERS)} undo the setting aside of a node of the AI's")


def _op_set(t, op, actor):
    _need(op, "node")
    n = t.guard(_owner(op), op["node"], op.get("if_seq"))
    require_write(actor, n["side"])
    fields = _fields(op, NODE_FIXED)
    if not fields:
        raise Refused("set names no field")
    nulled = _nulled(fields, n, NODE_ASKED)
    if nulled:
        _shape("node-shape", "given as null", nulled)
    if "extra" in fields:
        fields = {**fields, "extra": _extra(fields["extra"], json.loads(n["extra"] or "{}"))}
    extra = fields["extra"] if "extra" in fields else json.loads(n["extra"] or "{}")
    hides = [k for k in fields if k in extra and extra[k] is None and fields[k] is not None]
    if hides:                                            # a null an import kept there would hide the column given now
        fields = {**fields, "extra": {k: v for k, v in extra.items() if k not in hides}}
    if all(n.get(k) == _val(v) for k, v in fields.items()):
        return                                           # changes nothing; an attempt changing no row is refused
    if fields.get("state", n["state"]) != n["state"]:
        _state_moved(actor, n, fields["state"])
    _pressure_by(fields, n)
    _wholes(fields, n)
    fields = _words("node-shape", fields, n, ("body",), NODE_WORDS)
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
        _nothing_at(t, n, key["ord"])
        if not t.drop("thesis", key):
            raise Refused(f"no thesis {op['ord']} on {n['id']}")
        extra = json.loads(n["extra"] or "{}")           # how the import found it (transfer.py), as `_drop_fields`
        if isinstance(extra.get("~theses"), dict) and extra["~theses"].pop(str(key["ord"]), None) is not None:
            t.put("node", {"owner": n["owner"], "id": n["id"]}, {"extra": extra})
    else:
        if old is None:                                  # without a title or a text the check cannot read it either
            lacks = [k for k in ("state", "assent") if _empty(fields.get(k))]
            lacks += [k for k in ("title", "text") if fields.get(k) is None]
            if lacks:
                _shape("thesis-shape", "a new thesis needs its", lacks)
        nulled = _nulled(fields, old, ("state", "assent", "title", "text"))
        if nulled:
            _shape("thesis-shape", "given as null", nulled)
        if old is not None and _nulled(fields, old, ("side",)):     # without it an AI's answer reads as the user's words
            _shape("thesis-shape", "given as null", ["side"])
        t.put("thesis", key, _words("thesis-shape", fields, old, ("title", "text", "state", "assent")))
    t.touch(n["owner"], n["id"])


def _nothing_at(t, n, ord_):
    """Refused while an edge or an application stands at that thesis: the next one written at its number would take it
    over. Nothing of them is said but how many."""
    e, a = (t.c.execute(f"SELECT count(*) FROM {tbl} WHERE {col}=? AND thesis=?", (n["rid"], ord_)).fetchone()[0]
            for tbl, col in (("edge", "src"), ("application", "node")))
    if e or a:
        raise Refused(f"thesis-stands-under: {e} edge(s) and {a} application(s) stand at thesis {ord_} of {n['id']}; "
                      "each is taken off or moved first, by an op of its own")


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
    fields, old = _fields(op, set(key)), t.row("edge", key)
    if key["kind"] in ("term", "mention") and _empty(fields.get("title")) and (
            old is None or ("title" in fields and old["title"] is not None)):
        _shape("edge-shape", f"a {key['kind']} needs its", ["title"])
    if "ord" not in fields and old is None:
        fields["ord"] = _next_ord(t, "edge", {"src": key["src"], "thesis": key["thesis"]})
    t.put("edge", key, _edge_vals(key["kind"], key["relation"], fields, old))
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


APPLICATION_ASKED = ("name", "what", "standing")         # what the check's reader asks of every application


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
        old = t.row("application", key)
        lacks = [k for k in APPLICATION_ASKED if fields.get(k) is None] if old is None else []
        if lacks:
            _shape("application-shape", "a new application needs its", lacks)
        nulled = _nulled(fields, old, APPLICATION_ASKED)
        if nulled:
            _shape("application-shape", "given as null", nulled)
        t.put("application", key, _words("application-shape", fields, old, (*APPLICATION_ASKED, "link", "note")))
    t.touch(n["owner"], n["id"])


ITEMS = ("note", "work", "definition")


def _item_body(kind, body) -> str:
    """`item.body`, the JSON of whatever the op gives, or `item-shape` naming the fields hypo's reader cannot read."""
    from hypo import model
    r = model._Reader()
    {"note": model.Note, "work": model.Work, "definition": model.Definition}[kind].read(r, body, "body")
    if r.problems:
        bad = set()
        for where, said in (p.split(": ", 1) for p in r.problems):
            name = re.search(r"'(\w+)'", said)            # the reader quotes a field's name and never a value
            bad.add(f"{where}.{name[1]}" if name else where)
        _shape("item-shape", f"not a {kind} the check can read", sorted(bad) if isinstance(body, dict) else ["body"])
    return _jdump(body)


def _is_reading(t, op, actor, n, key) -> bool:
    """The one thing written on the side `tradition` without the right to write that side: a new note, by a recorder, on
    a node that stands. Nothing there is edited or dropped by it."""
    return (actor.kind == "recorder" and n["side"] == "tradition" and n["state"] != "withdrawn"
            and key["kind"] == "note" and not op.get("drop") and t.row("item", key) is None)


def _op_item(t, op, actor):
    _need(op, "node", "kind")
    n = t.guard(_owner(op), op["node"], op.get("if_seq"))
    if not isinstance(op["kind"], str) or op["kind"] not in ITEMS:
        require_write(actor, n["side"])
        _shape("item-shape", "none of " + ", ".join(ITEMS), ["kind"])
    key = {"node": n["rid"], "kind": op["kind"],
           "ord": int(op["ord"]) if op.get("ord") is not None else _next_ord(t, "item", {"node": n["rid"], "kind": op["kind"]})}
    if not _is_reading(t, op, actor, n, key):
        require_write(actor, n["side"])
    fields = _fields(op, set(key))
    if op.get("drop"):
        if not t.drop("item", key):
            raise Refused("no such item")
    else:
        old = t.row("item", key)
        if old is None and "body" not in fields:
            _shape("item-shape", "a new item needs its", ["body"])
        fields = _words("item-shape", fields, old, (), ("lead",))
        if "body" in fields:
            as_it_is = bool(old and old["body"]) and _jdump(json.loads(old["body"])) == _jdump(fields["body"])
            fields["body"] = old["body"] if as_it_is else _item_body(key["kind"], fields["body"])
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


# who closes any report: whom it is made to, the terminal and the import. Any other kind that may write one, its own alone
CLOSERS = frozenset({"sitting", "principal", "import"})


def _its_own_report(t, oid, op, actor):
    """Refused unless this kind opened the report in this session, and `closed_to` is a seq or nothing: no words."""
    by = t.c.execute("SELECT t.actor, t.session FROM change c JOIN txn t ON t.seq=c.seq WHERE c.tbl='owed' AND c.op='ins'"
                     " AND c.key=? ORDER BY c.seq DESC LIMIT 1", (_jdump({"id": oid}),)).fetchone()
    if by is None or actor.session in (None, "", "unknown") or tuple(by) != (actor.kind, actor.session):
        raise Refused(f"report-not-yours: a {actor.kind} closes a report of its own and no other; the speaker closes the rest")
    to = op.get("closed_to")
    if to is not None and (isinstance(to, bool) or not isinstance(to, int) or not 0 <= to < 2 ** 63):
        raise Refused("report-shape: closed_to is the seq that settled it, a whole number, or nothing")


def _op_close_owed(t, op, actor):
    _need(op, "id")
    r = t.row("owed", {"id": op["id"]})
    if r is None:
        raise Refused(f"no owed {op['id']}")
    require_write(actor, "report" if r["kind"] == "report" else "owed")
    if r["kind"] == "report" and actor.kind not in CLOSERS:
        _its_own_report(t, r["id"], op, actor)
    if r["closed"]:
        raise Refused(f"owed {op['id']} is closed")
    t.put("owed", {"id": op["id"]}, {"closed": now(), "closed_to": op.get("closed_to")})


PROPOSAL_ID = re.compile(r"p[0-9a-f]{12}")              # neutral: a sitting reads it, and its maker reads both sides
PROPOSAL_SET = ("open", "made", "refused", "undone")     # what a sitting makes of one; `withdrawn` is its maker's


def _proposal_state(t, op):
    """A sitting's one write on a proposal: the state of one it is shown (rows.py `_proposals`). That there is one with an
    end it may not read is told in no way: such a row is refused in the words of a row that is not there, and before any
    word on its seq."""
    key = op.get("key")
    if not isinstance(key, dict) or set(key) != {"id"} or not isinstance(key["id"], str):
        raise Refused("row proposal: the key is the whole primary key (id)")
    old = t.row("proposal", key) if PROPOSAL_ID.fullmatch(key["id"]) else None
    ends = [_cited_node(t, DEFAULT_OWNER, old[e]) for e in ("a", "b")] if old else [None]
    if not all(n is not None and n["side"] in ("user", "tradition") for n in ends):
        raise Refused(f"no-proposal: no proposal {key['id']} that a sitting may write on")
    if old["state"] == "withdrawn":
        raise Refused("proposal-withdrawn: its maker took that proposal back")
    fields = _fields(op)
    if set(fields) != {"state"} or not isinstance(fields["state"], str) or fields["state"] not in PROPOSAL_SET:
        raise Refused(f"proposal-state: a sitting writes the state of a proposal and no other field, one of "
                      f"{', '.join(PROPOSAL_SET)}")
    _unseen(op, "proposal", key, old)
    t.put("proposal", key, {"state": fields["state"], "seq": t.seq})


def _unseen(op, tbl, key, old):
    """Rule 4: no unseen overwrite."""
    if op.get("if_seq") is None:
        raise Refused(f"an edit of {tbl} {key} names no if_seq")
    if int(op["if_seq"]) != old["seq"]:
        raise Stale(f"{tbl} {key} at seq {old['seq']}, read at {op['if_seq']}")


def _round_fields(t, actor, fields, old):
    """The columns of a round a `row` op may give. A round's `turn` is printed to whoever reads the round, and the writer rule
    judges the body alone (rows.py `writers`): so it names a turn of the store or is refused, and the kinds that read both
    sides give `state` and `body` and nothing else. The value is never said back."""
    if actor.kind in SHAPED and set(fields) - {"state", "body"}:
        raise Refused(f"round-fields: a {actor.kind} writes the state and the body of a round, and no other field")
    turn = fields.get("turn")
    if turn is None or (old is not None and old["turn"] == turn):
        return
    if not isinstance(turn, str) or t.row("turn", {"id": turn}) is None:
        raise Refused("round-turn: the turn of a round is the id of a turn of the store, and no words")


def _op_row(t, op, actor):
    tbl = op.get("table")
    if tbl in FORBIDDEN:
        raise Refused(f"{tbl} is not written through write; it has its own path")
    if tbl not in ROW_TABLES:
        raise Refused(f"row: no table {tbl!r} (page_doc, doc, line, line_round, intent, case, case_node, alias, proposal)")
    if tbl == "proposal" and actor.kind == "sitting" and not actor.agent_id:
        return _proposal_state(t, op)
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
    key = _as_kept(t.c, tbl, key)
    t.not_an_interviews(tbl, key)
    fields = _fields(op, set(key) | {"seq"})
    old = t.row(tbl, key)
    if tbl == "line_round":
        _round_fields(t, actor, fields, old)
    if tbl == "proposal" and old is None and not (isinstance(key["id"], str) and PROPOSAL_ID.fullmatch(key["id"])):
        raise Refused("proposal-id: a proposal's id is `p` and 12 of 0-9a-f, and no words")
    if old is not None:
        _unseen(op, tbl, key, old)
    if tbl == "alias" and old is None:
        if t.node(key["owner"], key["old"]) is not None:
            raise Refused(f"alias {key['old']} names a node in use")
    t.put(tbl, key, {**fields, "seq": t.seq})


def _of_draws(name, t, op, actor) -> dict:
    """The op `name` of draws.py, for a kind that writes the AI's side; returns its part of the ack."""
    require_write(actor, "ai")
    try:
        draws = importlib.import_module(__package__ + ".draws")
    except ModuleNotFoundError as e:
        if e.name != __package__ + ".draws":
            raise StoreFail(f"{name}: {e}") from None
        draws = None
    if not hasattr(draws, name):
        raise Refused(f"not-built: {name}")
    return getattr(draws, name)(t, op, actor)


def _op_place(t, op, actor) -> dict:
    """A drawn answer made a node of the AI's side, its words copied by the store."""
    return _of_draws("place", t, op, actor)


def _op_unplace(t, op, actor) -> dict:
    """A placed node set aside, with its raiser's term, in one write; draws.py narrows who may."""
    return _of_draws("unplace", t, op, actor)


OPS = {"node": _op_node, "set": _op_set, "thesis": _op_thesis, "edge": _op_edge, "unedge": _op_unedge,
       "application": _op_application, "item": _op_item, "withdraw_node": _op_withdraw_node, "owed": _op_owed,
       "close_owed": _op_close_owed, "row": _op_row, "place": _op_place, "unplace": _op_unplace}


def _held_to_its_ops(k, op, actor):
    """An ai-recorder's rows are composed by a session that reads the user's side: no free word of them goes on the AI's.
    It keeps the side in its write set, which `undo` asks for."""
    if actor.kind == "ai-recorder" and not (k in ("place", "unplace") or (k == "owed" and op.get("kind") == "report")):
        raise Refused(f"ai-recorder-op: an ai-recorder writes place, unplace and an owed of kind report, not this {k}")


def _to_withdrawn(c) -> dict:
    """{one edge, or one pointer of a definition, from a node that stands to a withdrawn one: (that node's id, its side)}:
    what the check counts as `withdrawn-raised` (checkcmd.py `_raising_withdrawn`)."""
    out = {}
    for sql in ("SELECT 'edge', e.thesis, e.kind, e.relation, d.rid, s.rid, s.id, s.side FROM node d JOIN edge e ON"
                " e.dst=d.rid JOIN node s ON s.rid=e.src",
                "SELECT 'definition', i.ord, '', '', d.rid, s.rid, s.id, s.side FROM node d JOIN item i ON"
                " i.kind='definition' AND d.id IN (json_extract(i.body, '$.question'),"
                " json_extract(i.body, '$.tradition.to'))"
                " JOIN node s ON s.rid=i.node"):
        for *at, nid, side in c.execute(sql + " WHERE d.state='withdrawn' AND s.state IS NOT 'withdrawn'"):
            out[tuple(at)] = (nid, side)
    return out


@contextlib.contextmanager
def _none_left_raised(t, actor):
    """No write and no undo leaves a node that stands leading to a withdrawn one, in whatever order its ops stand; one
    that led to it before is no bar. The ids named are of the sides the actor reads."""
    was = _to_withdrawn(t.c)
    yield
    new = {v for k, v in _to_withdrawn(t.c).items() if k not in was}
    if new:
        ids = sorted(nid for nid, side in new if side in KINDS[actor.kind]["read"])
        raise Refused("withdrawn-raised: a node that stands would lead to a withdrawn one by an edge or a definition, which "
                      "goes in the same write" + (f" ({', '.join(ids)})" if ids else ""))


@contextlib.contextmanager
def _left_sound(t, actor):
    """No write and no undo lands that adds a structural ERROR to what `principal check` says of the graph (sound.py),
    whatever its ops and their order: refused by the first such rule's word. One that stood before is no bar."""
    from . import sound
    was = sound.faults(t.c)[0]
    with _none_left_raised(t, actor):
        yield
    now_, side = sound.faults(t.c)
    new = [k for k in now_ if k not in was]
    if new:
        rule = min((k[0] for k in new), key=list(sound.SAID).index)
        ids = sorted({i for k in new if k[0] == rule for i in now_[k] if side.get(i) in KINDS[actor.kind]["read"]})
        raise Refused(f"{rule}: {sound.SAID[rule]}; nothing is written" + (f" ({', '.join(ids)})" if ids else ""))


def apply_ops(t: Txn, ops, actor: Actor) -> list:
    """Every op in its order; returns what the ops have to say in the ack (`place` and `unplace` alone have)."""
    if not isinstance(ops, list) or not ops:
        raise Refused("no ops")
    with _left_sound(t, actor):
        return _apply_each(t, ops, actor)


def _apply_each(t, ops, actor) -> list:
    said = []
    for op in ops:
        if not isinstance(op, dict):
            raise Refused("an op is an object")
        k = op.get("op")
        if k in FORBIDDEN:
            raise Refused(f"op {k} is not written through write")
        if k not in OPS:
            raise Refused(f"unknown op {k!r}")
        _held_to_its_ops(k, op, actor)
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
    `log_failed: n` when the log's rows did not land, and `placed` holds what each `place` and `unplace` answered. A
    retry is judged as `attempt` says; a sitting that sent an ai-recorder's write again is told `ok`, the seq and the id alone."""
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


def _readings_of(t, seq, rows) -> set:
    """The numbers `n` of the rows of `seq` that are a recorder's readings (`_is_reading`): notes put on nodes of side
    `tradition`, or taken off again where `seq` is itself an undo, and those nodes' own rows changed in `seq` and `rev`
    alone. Whatever stands beside them in the write is not of them, and is judged by its own side."""
    by, undoes = t.c.execute("SELECT actor, undoes FROM txn WHERE seq=?", (seq,)).fetchone() or (None, None)
    if by != "recorder":
        return set()
    ways = ("ins",) if undoes is None else ("ins", "del")
    notes, own = {}, {}
    for n, tbl, _key, op, old, new in rows:
        old, new = old and json.loads(old), new and json.loads(new)
        it = new or old
        if tbl == "item" and op in ways and it["kind"] == "note" and _side_token(t, tbl, it) == "tradition":
            notes[n] = it["node"]
        elif tbl == "node" and op == "upd" and old["side"] == new["side"] == "tradition" and all(
                old[k] == new[k] for k in old if k not in ("seq", "rev")):
            own[n] = old["rid"]
    return set(notes) | {n for n, rid in own.items() if rid in notes.values()}


def _undoes_anothers_act(t, seq, rows):
    """What the user wrote from the terminal is the user's own act, and no session takes it back; nor one session what
    another holds in hand (`intent`), which `done` asks too."""
    if t.actor.kind == "principal":
        return
    by = t.c.execute("SELECT actor FROM txn WHERE seq=?", (seq,)).fetchone()
    if by and by[0] == "principal":
        raise Refused(f"undo-the-user-s: seq {seq} was written from the user's own terminal, and is undone there alone")
    for _, tbl, _key, _op, old, new in rows:
        if tbl == "intent" and json.loads(new or old)["session"] != t.actor.session:
            raise Refused(f"undo-another-s: seq {seq} is of another session's intent")


def _not_anothers_unplace(t, seq, rows):
    """What `unplace` set aside, or an undo of that put back, by a kind that may, is so left by every other kind. It is told
    by its reason, a word of `unplace`'s list: a withdrawal for a reason in free words is undone as any other."""
    from .draws import REASONS, UNPLACERS
    by = t.c.execute("SELECT actor FROM txn WHERE seq=?", (seq,)).fetchone()
    if t.actor.kind in UNPLACERS or by is None or by[0] not in UNPLACERS:
        return
    for _, tbl, _key, _op, old, new in rows:
        if tbl == "node" and old and new:
            old, new = json.loads(old), json.loads(new)
            if new["side"] != "ai" or (old["state"] == "withdrawn") == (new["state"] == "withdrawn"):
                continue
            aside = json.loads((new if new["state"] == "withdrawn" else old)["extra"] or "{}").get("withdrawn")
            if isinstance(aside, dict) and aside.get("reason") in REASONS:
                raise Refused(f"undo-unplace: only {', '.join(UNPLACERS)} undo the setting aside of a node of the AI's")


def _later_rev(now_, old):
    """The higher of two `node.rev`, which are kept as text and compared as the numbers they are; one that is none is lowest."""
    from . import transfer

    def number(v):
        v = transfer.dec(v)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else float("-inf")
    return old if now_ is None or number(old) > number(now_) else now_


def undo(seq, actor: Actor, home=None) -> dict:
    """DESIGN §12: write the old images of seq as a new write; refused when a later seq touched the same row.
    `rev` only rises; a node row is never deleted (an inserted node is withdrawn instead, by withdraw_node).
    The main thread of a sitting undoes a recorder's seq by the recorder's right, and as `recorder` (CODE-C §3): it
    carries no new words, and an undo so made can be undone the same way. Any other seq by its own right. A recorder's
    reading on a node of side `tradition` is taken back, and put back, by that right too, whatever else of its own the seq
    holds. A seq of the terminal's is undone at the terminal alone."""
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
        for n, tbl, *_ in rows:
            if tbl in FORBIDDEN or tbl == "journal":
                raise Refused(f"seq {seq} touched {tbl}, which undo does not restore")
        readings = _readings_of(t, seq, rows) if t.actor.kind == "recorder" else ()     # all judged before the first write
        for n, tbl, key, op, old, new in rows:
            tok = _side_token(t, tbl, json.loads(old or new))
            if tok is not None and n not in readings:
                require_write(t.actor, tok)
        _not_anothers_unplace(t, seq, rows)
        _undoes_anothers_act(t, seq, rows)
        with _left_sound(t, t.actor):
            put_back(t, rows)
        t.c.execute("UPDATE txn SET undoes=? WHERE seq=?", (seq, t.seq))

    def put_back(t, rows):
        for n, tbl, key, op, old, new in rows:
            key, old = json.loads(key), old and json.loads(old)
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
                        vals["rev"] = _later_rev(cur["rev"], old.get("rev"))
                    if op == "del":
                        raise Refused("a node row is never deleted, so never restored")
                t.put(tbl, key, vals)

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
