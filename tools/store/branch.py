"""Which record a checkout is on, one word that `health` prints and the text branches on (`where`).

    untold      it cannot be told: every tool stops
    other       the home is frozen on another notebook than this directory's key names
    store       the record is the store, and it is here
    elsewhere   the store is on another machine, or the notebook is frozen and no store is here
    moving      the notebook is frozen and the record is still the files
    key-left    the home is not frozen and this directory's key still says so
    files       the notebook and the local files

The first that holds is the word. The directory is the command's own, never CLAUDE_PROJECT_DIR: that names the project a
session was started in, and a command may be run in another checkout. No message carries an id, an address or a path."""
from __future__ import annotations

import json
import os

from hypo import record

from . import core, paths


# ---------------------------------------------------------------- the key of a directory

def key_path(cwd):
    """The nearest `.principal/notebook.json` of `cwd` and what is above it, or None."""
    from . import hook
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
        raise record.RecordFault("bad-value", "the project's notebook file cannot be read")
    return d


def says_frozen(named) -> bool:
    v = named.get("frozen")
    if v is not None and not isinstance(v, bool):
        raise record.RecordFault("bad-value",
                                 "the project's notebook file holds a value of frozen that is not true or false")
    return v is True


def _key(cwd) -> tuple:
    """(the document this directory's key names or None, whether it says frozen)."""
    if cwd is None:
        try:
            cwd = os.getcwd()
        except OSError:
            raise record.RecordFault("no-directory", "the directory this was run in is gone") from None
    path = key_path(cwd)
    if path is None:
        return None, False
    named = key_says(path)
    return record.document_id(named.get("artifact")), says_frozen(named)


# ---------------------------------------------------------------- the word

def _health(home) -> tuple:
    """(whether the store is here and well, what is wrong with it)."""
    try:
        h = core.health(home)
    except Exception as e:                          # `where` never raises
        return False, str(e) or type(e).__name__
    return bool(h["ok"]), None if h["ok"] else "health: %s" % json.dumps(h, sort_keys=True, default=str)


def _word(flag, frozen, away, doc, key_frozen) -> str:
    """The rows of the table, in its order; `untold` comes before all of them. `flag` is None where `away`."""
    here = flag is not None and flag.store
    if frozen and doc and doc != frozen:
        return "other"
    if here and flag.record == record.STORE:
        return "store"
    if away or (not here and (frozen or key_frozen)):
        return "elsewhere"
    if frozen:
        return "moving"
    return "key-left" if key_frozen else "files"


def _told(home, cwd, got):
    """Fill `got`; a fault leaves what was told before it."""
    away, flag = None, None
    try:
        flag = record.read(home)
        frozen, got["store"] = flag.frozen, flag.store
    except record.RecordFault as e:
        if e.why != "elsewhere":
            got["store"] = record._stands(home)
            try:
                got["key_frozen"] = _key(cwd)[1]
            except Exception:
                pass                                # the record's own fault is what is said
            raise
        away, got["fault"] = e, str(e)
        frozen = record._side(record._state(home)[1], "state.json").frozen
    doc, got["key_frozen"] = _key(cwd)
    if doc is None:
        got["key"] = "none"
    elif frozen:
        got["key"] = "same" if doc == frozen else "other"
    got["branch"] = _word(flag, frozen, away is not None, doc, got["key_frozen"])


def where(home=None, cwd=None) -> dict:
    """{branch, ok, store, key, key_frozen, fault, exit, said}. It never raises.

    `ok` is the store's health and not the branch's: a sick store or none is exit 2 whatever the branch. `store`: one
    stands here. `key`: this directory's key names no document (`none`), the frozen one (`same`) or another (`other`);
    None where the home is not frozen, which leaves nothing to compare, or where it cannot be told. `key_frozen` is None
    where it cannot be told. `fault`: the record's fault. `said`: the line for stderr, None at exit 0."""
    home = paths.home() if home is None else home
    got = {"branch": "untold", "ok": False, "store": False, "key": None, "key_frozen": None, "fault": None}
    try:
        _told(home, cwd, got)
    except record.RecordFault as e:
        got.update(branch="untold", fault=str(e))
    except Exception as e:
        got.update(branch="untold", fault="RECORD-FAULT untold: %s" % type(e).__name__)
    got["ok"], sick = _health(home)
    said = got["fault"] if got["branch"] == "untold" else sick
    if got["branch"] == "elsewhere":
        said = "no store here: the notebook is frozen or the record is a store, and the store is on another machine"
    elif got["branch"] != "untold" and not got["store"]:
        said = "no store here"
    return {**got, "exit": 2 if said else 0, "said": "STORE-FAIL " + said if said else None}
