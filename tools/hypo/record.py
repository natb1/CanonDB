"""record: where the record is, the notebook and the local files (`files`) or the store (`store`), and whether the
notebook is frozen. One flag, kept in two places that must agree: `state.json` and the store's `meta`.

Every state tool, gate and store command asks here. Anything that cannot be told, or that the two places say
differently, is a `RecordFault`: the caller stops, and never falls back to either side. Only `set_flag` (and, for tests
alone, `set_made_up`) writes the flag from here; meta first, `state.json` after, so a stop between the two reads
`differs` until the same call is made again.

The store's modules are imported inside functions only, core.py importing this one. Messages carry no id, address,
path or host name.

    python3 tools/hypo/record.py made-up HOME store|files      a made-up home of a test, by hand
"""
from __future__ import annotations

import json
import os
import re
import secrets
import signal
import socket
import sqlite3
import sys
import tempfile
from typing import NamedTuple, Optional
from urllib.parse import quote

FILES, STORE = "files", "store"
FLAG = ("record", "docs_frozen", "freeze_id")
SWITCH_META = FLAG + ("second_machine", "discarded")            # meta keys that outlive the store file
CLASSES = ("board", "inhand", "launches", "progress", "reach", "smoke")
BOOKKEEPING = frozenset({"meta", "health_probe", "txn", "change", "journal", "session_role", "epoch", "view", "ledger",
                         "subject", "log", "projection"})
WAIT_MS = 200
CODE = re.compile(r"[0-9a-f]{8,64}")
NO_ID = frozenset({"true", "false", "null", "none"})             # words that are no document's id
RECORD_FILES = ("record-files: the record is still the notebook and the local files; nothing written (rows of node, "
                "line); withdraw this attempt, its words go to the notebook")
# the home the environment named when this module was loaded: never a made-up one (`set_made_up`)
_NAMED_AT_IMPORT = os.path.realpath(os.environ.get("PRINCIPAL_HOME")
                                    or os.path.join(os.path.expanduser("~"), ".claude", "principal"))


class RecordFault(Exception):
    """The flag cannot be told: every tool stops. `why` is one word."""

    def __init__(self, why, detail):
        super().__init__("RECORD-FAULT %s: %s" % (why, detail))
        self.why = why


class Flag(NamedTuple):
    record: str
    frozen: Optional[str]                                       # the frozen document's id
    freeze_id: Optional[str]
    store: bool                                                 # a store of this host stands here
    carried: dict                                               # {class: [project keys]}, "*" for every one


class _Side(NamedTuple):
    """The three keys as one place holds them, in one form: None where missing or "not"."""
    record: Optional[str]
    frozen: Optional[str]
    freeze_id: Optional[str]


UNSET = _Side(None, None, None)


# ---------------------------------------------------------------- one form of a value

def document_id(value) -> Optional[str]:
    """The trailing id of an address or an id, as the first import reads it, the same one for each address of a document
    (`views.trailing_id`); None where there is none in it."""
    if not isinstance(value, str) or not value.strip():
        return None
    from hypo import views
    got = views.trailing_id(value)
    return got if got and not re.search(r"\s", got) and got.lower() not in NO_ID else None


def _side(d: dict, where: str) -> _Side:
    def bad(key):
        return RecordFault("bad-value", "%s holds a value of %s that is none of its words" % (where, key))

    rec = d.get("record")
    if "record" in d and rec not in (FILES, STORE):
        raise bad("record")
    fz, fid = d.get("docs_frozen"), d.get("freeze_id")
    if fz is None or fz is False or fz == "":
        fz = None
    else:
        fz = document_id(fz)
        if fz is None:
            raise bad("docs_frozen")
    if fid is None or fid is False or fid == "":
        fid = None
    elif not isinstance(fid, str) or re.search(r"\s", fid):
        raise bad("freeze_id")
    if (fz is None) != (fid is None):
        raise RecordFault("bad-value", "%s holds one of docs_frozen and freeze_id without the other" % where)
    return _Side(rec, fz, fid)


def _carried(meta: dict) -> dict:
    raw = meta.get("carried")
    if raw is None or raw == "":
        return {}
    try:
        d = json.loads(raw)
    except (TypeError, ValueError):
        d = None
    if not isinstance(d, dict) or not all(isinstance(v, list) and all(isinstance(p, str) for p in v)
                                          for v in d.values()):
        raise RecordFault("bad-value", "the store holds a value of carried that is no list of projects by class")
    return d


# ---------------------------------------------------------------- the two places

def _state(home) -> tuple:
    """(`absent` | `unreadable` | `ok`, state.json's object)."""
    from hypo import regular
    from store import paths
    try:
        text = regular.read_text(paths.state_json(home))        # never waiting on a pipe
        if text is None:
            return "absent", {}
        d = json.loads(text)
    except (OSError, ValueError):
        return "unreadable", {}
    return ("ok", d) if isinstance(d, dict) else ("unreadable", {})


def _stands(home) -> bool:
    """Whether a store file is there; one that cannot be looked at counts as there (then it is not opened either)."""
    from store import paths
    try:
        os.stat(paths.db(home))
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        pass
    return True


def _unreadable():
    return RecordFault("store-unreadable", "the store file stands and cannot be read as this home's store")


def _open(home) -> sqlite3.Connection:
    from store import paths
    try:
        return sqlite3.connect("file:%s?mode=ro" % quote(paths.db(home)), uri=True, isolation_level=None,
                               timeout=WAIT_MS / 1000)
    except sqlite3.Error:
        raise _unreadable() from None


def _rows(c) -> dict:
    return dict(c.execute("SELECT k, v FROM meta").fetchall())


def _meta(home) -> dict:
    c = _open(home)
    try:
        return _rows(c)
    except sqlite3.Error:
        raise _unreadable() from None
    finally:
        c.close()


def _places(home, meta=None) -> tuple:
    """(state.json's side, meta's side or None where no store of this host is here, meta). Every row of the contract's
    table but the last two, which compare the sides. `meta`: the rows as a transaction holding the store sees them."""
    how, st = _state(home)
    s = _side(st, "state.json")
    stands = meta is not None or _stands(home)
    if not st.get("store_id"):
        if stands:
            m = _side(_meta(home) if meta is None else meta, "the store")
            if m != UNSET:
                raise RecordFault("state-lost", "a store with a flag stands and state.json names no store")
            if how == "unreadable":
                raise RecordFault("state-unreadable", "a store file stands and state.json cannot be read")
        return s, None, {}
    if st.get("host") != socket.gethostname():
        if s.record == STORE:
            raise RecordFault("elsewhere", "the record is a store on another machine")
        return s, None, {}
    if not stands:
        raise RecordFault("store-gone", "state.json names a store of this machine and its file is not there")
    meta = _meta(home) if meta is None else meta
    if meta.get("store_id") != st["store_id"]:
        raise _unreadable()
    return s, _side(meta, "the store"), meta


def _judge(home, meta=None) -> Flag:
    s, m, meta = _places(home, meta)
    if m is None:
        return Flag(FILES, s.frozen, s.freeze_id, False, {})
    if s != m:
        raise RecordFault("differs", "state.json and the store say different things of the record")
    return Flag(m.record or FILES, m.frozen, m.freeze_id, True, _carried(meta))


# ---------------------------------------------------------------- reading

def read(home=None) -> Flag:
    return _judge(home)


def at_store(home=None) -> bool:
    return read(home).record == STORE


def second_recorded(home=None) -> bool:
    """Whether the way of the second machine is recorded for this very freeze."""
    f = read(home)
    if not f.store or not f.freeze_id:
        return False
    try:
        d = json.loads(_meta(home).get("second_machine") or "null")
    except ValueError:
        return False
    return isinstance(d, dict) and bool(d.get("way")) and d.get("freeze_id") == f.freeze_id


def key_path(cwd) -> Optional[str]:
    """The real path of the nearest `.principal/notebook.json` of `cwd` and what is above it, or None. The one place where
    a command's key file is found: `health`, `switch keys`, the freeze and its undoing, and `which` all ask here. Never
    CLAUDE_PROJECT_DIR, the project a session was started in: a command may be run in another checkout."""
    from store import hook
    K = hook.kinds_mod()
    for root in K.places(cwd, {}):
        p = os.path.join(root, K.NOTEBOOK)
        if os.path.lexists(p):
            return os.path.realpath(p)
    return None


def key_says(path) -> dict:
    """The object in a key file; a RecordFault where it cannot be read."""
    try:
        with open(path, "rb") as fh:
            d = json.loads(fh.read())
    except (OSError, ValueError, RecursionError):
        d = None
    if not isinstance(d, dict):
        raise RecordFault("bad-value", "the project's notebook file cannot be read")
    return d


def key_file(cwd) -> Optional[tuple]:
    """(real path, object) of the key file of `cwd` (`key_path`); None where there is none. One that stands and cannot be
    read is a fault: what it says cannot be told."""
    path = key_path(cwd)
    return None if path is None else (path, key_says(path))


def _key_frozen(cwd) -> bool:
    if cwd is None:
        try:
            cwd = os.getcwd()
        except OSError:
            raise RecordFault("no-directory", "the directory this was run in is gone") from None
    got = key_file(cwd)
    v = got[1].get("frozen") if got else None
    if v is not None and not isinstance(v, bool):
        raise RecordFault("bad-value", "the project's notebook file holds a value of frozen that is not true or false")
    return v is True


def which(home=None, cls=None, project=None, cwd=None) -> str:
    """`files` or `store`, for a state tool's file of class `cls` and project key `project`. With no class, the record
    alone. At `store`, what the flip left in its place (not in `carried`) is still served from its file."""
    if cls is not None and cls not in CLASSES:
        raise ValueError(cls)
    f = read(home)
    if not f.store:
        if f.frozen or _key_frozen(cwd):
            raise RecordFault("elsewhere", "the notebook is frozen and the store is on another machine")
        return FILES
    if f.record == FILES or cls is None:
        return f.record
    keys = f.carried.get(cls, [])
    if "*" in keys:
        return STORE
    if not project:
        raise RecordFault("no-project", "the project of this file is not named")
    return STORE if project in keys else FILES


def project_of(directory, home=None) -> str:
    """The key of the one project whose state directory this is, in state.json `projects`; never a default."""
    how, st = _state(home)
    if how == "unreadable":
        raise RecordFault("state-unreadable", "state.json cannot be read, so no project can be told")
    projects = st.get("projects")
    here = os.path.realpath(directory)
    keys = [k for k, v in (projects.items() if isinstance(projects, dict) else ())
            if isinstance(v, str) and os.path.isabs(v) and os.path.realpath(v) == here]
    if len(keys) != 1:
        raise RecordFault("no-project", "%d recorded projects have this state directory" % len(keys))
    return keys[0]


def say(e) -> int:
    print(str(e), file=sys.stderr)
    return 2


# ---------------------------------------------------------------- setting

def _before(home, m: _Side) -> _Side:
    """The side meta held before the last write that touched the flag, by `change`."""
    from store import core
    keys = {core._jdump({"k": k}): k for k in FLAG}
    c = _open(home)
    try:
        meta = _rows(c)
        rows = c.execute("SELECT seq, key, old FROM change WHERE tbl='meta' AND key IN (?,?,?) ORDER BY seq DESC, n",
                         tuple(keys)).fetchall()
    except sqlite3.Error:
        raise _unreadable() from None
    finally:
        c.close()
    if not rows:
        return m
    d = {k: meta[k] for k in FLAG if k in meta}
    for seq, key, old in rows:
        if seq == rows[0][0]:
            d.pop(keys[key], None)
            if old is not None:
                d[keys[key]] = json.loads(old)["v"]
    return _side(d, "the store")


def _asked(new: _Side, old: _Side, record, frozen) -> bool:
    """Whether the call (record, frozen) is the one that leads from `old` to `new`: it names what differs, as `new`
    has it, and nothing else than `new` has."""
    if record is not None and record != (new.record or FILES):
        return False
    if frozen is not None and (frozen or None) != new.frozen:
        return False
    return not ((record is None and (new.record or FILES) != (old.record or FILES))
                or (frozen is None and (new.frozen, new.freeze_id) != (old.frozen, old.freeze_id)))


def _write_state(side: _Side, home):
    from store import core
    core.merge_state({"record": side.record, "docs_frozen": side.frozen or False, "freeze_id": side.freeze_id}, home)


def _reply(side: _Side, **kw) -> dict:
    return {"ok": True, "record": side.record or FILES, "frozen": side.frozen, "freeze_id": side.freeze_id, **kw}


def set_flag(actor, record=None, frozen=None, home=None, code=None, check=None) -> dict:
    """Set the record, the freeze, or both. `frozen`: a document's id or address, "" to unfreeze, None as it is.
    `check(t)` runs first inside the store's transaction and may refuse (by `Refused`). `code`: the other machine's freeze_id,
    for the freeze of a home with no store. The caller must not hold `core.state_lock`."""
    from store import core, paths
    from store.roles import Refused
    if record is None and frozen is None:
        raise ValueError("neither record nor frozen is given")
    if record not in (None, FILES, STORE):
        raise Refused("the record is files or store")
    if frozen is not None and frozen != "":
        frozen = document_id(frozen)
        if frozen is None:
            raise Refused("the document to freeze is not named by an id")
    os.makedirs(paths.home(home), mode=0o700, exist_ok=True)
    with core.state_lock(home):
        s, m, _ = _places(home)
        if m is None:
            return _set_alone(actor, s, record, frozen, code, home)
        if code is not None:
            raise Refused("a code is for a home with no store; this one has its own")
        fresh = None
        if s != m:
            if _asked(m, s, record, frozen) and s == _before(home, m):
                _write_state(m, home)                             # killed between the two: finished, with M's freeze_id
                return _reply(m, already=False, finished=True)
            # a home frozen before it had a store: meta never held the flag, state.json is what was asked
            if m == UNSET and _before(home, m) == UNSET and s.record != STORE and _asked(s, m, record, frozen):
                fresh = s.freeze_id
            else:
                raise RecordFault("differs", "state.json and the store say different things of the record, and this "
                                             "is not the call that was stopped between them")
        new = _Side(record or m.record or FILES, m.frozen, m.freeze_id)
        if frozen is not None and (frozen or None) != m.frozen:
            new = new._replace(frozen=frozen or None, freeze_id=(fresh or secrets.token_hex(8)) if frozen else None)
        if s == m and new == m._replace(record=m.record or FILES):
            return _reply(m, already=True)

        def run(t):
            if _side(_rows(t.c), "the store") != m:
                raise Refused("the flag moved while it was being set; nothing written")
            if check is not None:
                check(t)
            for k, v in zip(FLAG, new):
                t.put("meta", {"k": k}, {"v": v or ""})
            if frozen == "":
                t.drop("meta", {"k": "second_machine"})
            if new.record != (m.record or FILES):
                _window(t, new.record)

        what = {"set_flag": {"record": record, "frozen": frozen}}
        ack = core.attempt("write", actor, json.dumps(what, sort_keys=True).encode(), run, home=home)
        if paths.fault() == "flag-between":
            os.kill(os.getpid(), signal.SIGKILL)
        _write_state(new, home)
    return _reply(new, already=False, seq=ack["seq"])


def _window(t, record):
    """`flip_windows`: the flip opens one at this seq, the way back closes the last."""
    from store.roles import Refused
    row = t.row("meta", {"k": "flip_windows"})
    try:
        wins = json.loads(row["v"]) if row else []
    except ValueError:
        wins = None
    if not isinstance(wins, list) or not all(isinstance(w, dict) for w in wins):
        raise Refused("the store's flip_windows cannot be read; nothing written")
    if record == STORE:
        wins.append({"flip": t.seq})
    elif wins and "back" not in wins[-1]:
        wins[-1]["back"] = t.seq
    else:                                                        # a made-up `store` was never flipped
        return
    t.put("meta", {"k": "flip_windows"}, {"v": json.dumps(wins)})


def _set_alone(actor, s: _Side, record, frozen, code, home) -> dict:
    """A home with no store: state.json alone, the user's terminal alone, a freeze by the other machine's code."""
    from store.roles import Refused
    if not (actor and actor.terminal and actor.kind == "principal"):
        raise Refused("on a home with no store the flag is set from the user's terminal alone")
    if record == STORE:
        raise Refused("no store here: the record cannot be the store")
    new = _Side(FILES, s.frozen, s.freeze_id)
    if frozen:
        if not isinstance(code, str) or not CODE.fullmatch(code):
            raise Refused("on a home with no store a freeze needs the code the other machine printed")
        new = _Side(FILES, frozen, code)
    elif code is not None:
        raise Refused("a code goes with a freeze")
    elif frozen == "":
        new = _Side(FILES, None, None)
    if new == s._replace(record=s.record or FILES):
        return _reply(s, already=True)
    _write_state(new, home)
    return _reply(new, already=False)


# ---------------------------------------------------------------- made up, for tests alone

def _within(path, top) -> bool:
    return path == top or path.startswith(top.rstrip(os.sep) + os.sep)


def _made_up_home(home) -> str:
    """The home, where it can only be a test's; else Refused."""
    import pwd
    from store import core, paths
    from store.roles import Refused
    if not isinstance(home, str) or not home:                    # never the environment's
        raise Refused("made-up: the home is not named")
    h = os.path.abspath(home)
    if not os.path.isdir(h):
        raise Refused("made-up: no such home")
    try:
        account = os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)
    except KeyError:
        raise Refused("made-up: this account's own home cannot be told") from None
    top = os.path.realpath(tempfile.gettempdir())
    for p in (h, paths.state_json(h), paths.store_dir(h), paths.db(h)):   # a link inside it leads out as well
        real = os.path.realpath(p)
        if not _within(real, top):
            raise Refused("made-up: the home is not under the temporary directory")
        if _within(real, account):
            raise Refused("made-up: the home is under this account's own")
    if os.path.realpath(h) in (core.default_home(), _NAMED_AT_IMPORT):
        raise Refused("made-up: the home is the one this account or its environment uses")
    if os.path.lexists(os.path.join(paths.store_dir(h), "kept")):
        raise Refused("made-up: the home holds kept stores")
    return h


def set_made_up(home, record=STORE, carried=None) -> None:
    """Tests alone: say `record` of a made-up home in both places, with no transaction, `carried` every class unless
    given. The freeze is left as it is: a test freezes by `set_flag`."""
    from store import core, paths
    from store.roles import Refused
    if record not in (FILES, STORE):
        raise ValueError(record)
    carried = {c: ["*"] for c in CLASSES} if carried is None else carried
    h = _made_up_home(home)
    with core.state_lock(h):
        how, st = _state(h)
        if how == "unreadable":
            raise Refused("made-up: state.json cannot be read")
        here = bool(st.get("store_id")) and _stands(h)
        if record == STORE:
            if not here:
                raise Refused("made-up: no store here")
            if "first_import" in st:
                raise Refused("made-up: a first import is recorded here")
        if here:
            c = core._connect(paths.db(h), "rw", WAIT_MS)
            try:
                c.execute("BEGIN IMMEDIATE")
                if record == STORE and c.execute("SELECT 1 FROM txn WHERE kind='import' AND actor='import' LIMIT 1"
                                                 ).fetchone():
                    raise Refused("made-up: the store holds an import")
                c.executemany("INSERT OR REPLACE INTO meta(k, v) VALUES(?, ?)",
                              [("record", record), ("carried", json.dumps(carried))])
                c.execute("COMMIT")
            finally:
                c.close()                                        # an open transaction is rolled back
        core.merge_state({"record": record}, h)


# ---------------------------------------------------------------- guard 2

def _home_of(t) -> Optional[str]:
    """The home whose store this transaction is on: the environment's where the file is its store, else by the file."""
    from store import paths
    path = next((r[2] for r in t.c.execute("PRAGMA database_list") if r[1] == "main"), "")
    if os.path.realpath(paths.db()) == os.path.realpath(path):
        return paths.home()
    return os.path.dirname(os.path.dirname(path))


def guard_content(t, kind, actor) -> None:
    """Guard 2, called inside `core.attempt`'s transaction: at `files` no content goes into the store, but the first
    import's (never a terminal's import, which has the same kind) and the carry's."""
    from store.roles import Refused, StoreFail
    if all(r[0] in BOOKKEEPING for r in t.rows):
        return
    if actor.kind == "carry" or (kind == "import" and actor.kind == "import" and not actor.terminal):
        return
    try:
        record = _judge(_home_of(t), _rows(t.c)).record
    except RecordFault as e:
        raise StoreFail(str(e)) from None
    if record != STORE:
        raise Refused(RECORD_FILES)


# ---------------------------------------------------------------- by hand

def main(argv) -> int:
    from store.roles import Refused
    if len(argv) != 3 or argv[0] != "made-up" or argv[2] not in (FILES, STORE):
        print("usage: record.py made-up HOME store|files", file=sys.stderr)
        return 2
    try:
        set_made_up(argv[1], argv[2])
    except Refused as e:
        print("REFUSED %s" % e, file=sys.stderr)
        return 4
    print(json.dumps({"ok": True, "record": argv[2]}))
    return 0


if __name__ == "__main__":
    sys.path[0] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # `tools`, not `tools/hypo`
    from hypo import record as _record
    sys.exit(_record.main(sys.argv[1:]))
