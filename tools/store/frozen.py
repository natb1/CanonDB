"""The frozen notebook: the single opening of its gate for the one line that says where the record went, and its tabs'
revisions saved at the freeze and compared after.

`<home>/switch/line-open.json` {session, doc, at} is the opening: the gate (hooks/docs-write-gate.py) renames it `.used`
and lets one update of that document by that session pass, within ten minutes. `line done` ends it for this freeze: no
opening after. `revs` reads a saved read of the notebook's tab list, or the manifest `views.py` writes; a difference is
shown, never imported. Counts alone are printed; names go to a 0600 file. Nothing here is removed: what is replaced or
closed is renamed beside itself."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import secrets

from hypo import record, views

from . import core, paths
from .carry import no_swap
from .roles import Actor, Refused

MINUTES = 10
OPEN = "line-open.json"
REVS = "revs.json"


def switch_dir(home=None) -> str:
    d = os.path.join(paths.home(home), "switch")
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    return d


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _said(at: datetime.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp() -> str:
    return "%s-%s" % (_now().strftime("%Y%m%dT%H%M%SZ"), secrets.token_hex(3))


def _new(path, data):
    """A new 0600 file, whole or not there; FileExistsError where one stands."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    try:
        os.link(tmp, path)
    finally:
        os.unlink(tmp)
    core._fsync_dir(os.path.dirname(path))


def _aside(path, word) -> bool:
    """`path` renamed `<path>.<word>-<stamp>`; False where it is gone (the gate took it)."""
    try:
        os.rename(path, "%s.%s-%s" % (path, word, _stamp()))
    except FileNotFoundError:
        return False
    return True


# ---------------------------------------------------------------- the single line

def _done_path(d, flag) -> str:
    """The end of the line of this freeze: a later freeze has its own."""
    return os.path.join(d, "line-done-%s.json" % hashlib.sha256(flag.freeze_id.encode()).hexdigest()[:12])


def _expired(path) -> bool:
    try:
        with open(path, encoding="utf-8") as fh:
            at = datetime.datetime.fromisoformat(json.load(fh)["at"].replace("Z", "+00:00"))
        return _now() - at > datetime.timedelta(minutes=MINUTES)
    except FileNotFoundError:
        return False
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False                                            # not to be told: it stands


def line(actor: Actor, act, home=None) -> dict:
    """`open`: the gate lets one update by this session pass, {open, until}. `done`: no opening after, {done}."""
    no_swap(home)
    flag = record.read(home)
    if not flag.frozen:
        raise Refused("not-frozen: the notebook is not frozen; its gate is not shut")
    d = switch_dir(home)
    path, done = os.path.join(d, OPEN), _done_path(d, flag)
    if act == "open":
        if actor.terminal or not actor.session or actor.session == "unknown":
            raise Refused("no-session: the opening is for the session that writes the line; none is known here")
        if os.path.lexists(done):
            raise Refused("line-done: the line of this freeze is written; no opening after it")
        if _expired(path):                                      # unused, and the gate lets nothing pass by it any more
            _aside(path, "expired")
        at = _now()
        try:
            _new(path, {"session": actor.session, "doc": flag.frozen, "at": _said(at)})
        except FileExistsError:
            raise Refused("line-open: an opening stands already") from None
        return {"ok": True, "open": True, "until": _said(at + datetime.timedelta(minutes=MINUTES))}
    if act != "done":
        raise ValueError(act)
    if os.path.lexists(done):
        return {"ok": True, "done": True, "already": True}
    if not any(os.path.lexists(p) for p in (path, path + ".used")):
        raise Refused("line-never-opened: no line was opened; nothing to end")
    try:
        _new(done, {"session": actor.session, "at": _said(_now())})
    except FileExistsError:
        pass
    _aside(path, "closed")                                      # after: a stop between leaves no way to open again
    return {"ok": True, "done": True, "already": False}


# ---------------------------------------------------------------- the tabs' revisions

def _load(file):
    try:
        with open(file, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as e:
        raise Refused("revs-unread: the file cannot be read as JSON (%s)" % type(e).__name__) from None


def _rev(*places):
    """The revision the first of `places` that names one holds, as words."""
    for p in places:
        for k in ("rev", "version") if isinstance(p, dict) else ():
            if isinstance(p.get(k), (int, str)) and not isinstance(p[k], bool) and str(p[k]).strip():
                return str(p[k])
    return None


def tab_revs(found) -> dict:
    """{"form", "tabs": {id: [rev, name]}} of a whole saved read of the tab list, by tab, or of a views manifest, by
    node. Refused where it is neither, is not whole, or a tab says no revision: never taken for unchanged."""
    if isinstance(found, dict) and isinstance(found.get("files"), list) and found["files"] \
            and all(isinstance(f, dict) and "node" in f for f in found["files"]):
        found = found["files"]
    if isinstance(found, list):
        form, rows = "manifest", [(e.get("node"), _rev(e), e.get("tab")) for e in found if isinstance(e, dict)]
        n = len(found)
    elif isinstance(found, dict):
        if not views.complete(found) or found.get("complete") is False:
            raise Refused("revs-not-whole: the read of the tab list is not complete")
        lst = views.tab_list(found)
        files = lst.get("files")
        value = lst.get("value", lst)
        meta = value.get("tabs") if isinstance(value, dict) else None
        meta = meta if isinstance(meta, dict) else {}
        files = files if isinstance(files, list) else []
        form, n, rows = "list", len(files), []
        for f in files:
            if isinstance(f, dict):
                m = meta.get(f.get("id")) if isinstance(f.get("id"), str) else None
                m = m if isinstance(m, dict) else {}
                rows.append((f.get("id"), _rev(f.get("content"), f), m.get("name")))
    else:
        form, n, rows = "", 0, []
    tabs = {i: [rev, str(name or i)] for i, rev, name in rows if isinstance(i, str) and i}
    if not tabs or len(tabs) != n:
        raise Refused("revs-malformed: the file is no read of a tab list and no manifest of views")
    bare = sum(1 for rev, _ in tabs.values() if rev is None)
    if bare:
        raise Refused("revs-missing: %d of %d tabs say no revision" % (bare, len(tabs)))
    return {"form": form, "tabs": tabs}


def revs(actor: Actor, act, file, home=None) -> dict:
    """`save`: the revisions of FILE kept, an earlier save set aside. `compare`: FILE against the save, {changed, gone,
    new} as counts, the names in a 0600 file under `<home>/switch/`."""
    no_swap(home)
    flag = record.read(home)
    if not flag.frozen:
        raise Refused("not-frozen: the revisions are saved and compared of a frozen notebook")
    now = tab_revs(_load(file))
    d = switch_dir(home)
    path = os.path.join(d, REVS)
    if act == "save":
        if os.path.lexists(path):
            _aside(path, "aside")
        _new(path, {**now, "freeze_id": flag.freeze_id, "at": _said(_now())})
        return {"ok": True, "saved": len(now["tabs"])}
    if act != "compare":
        raise ValueError(act)
    if not os.path.lexists(path):
        raise Refused("revs-not-saved: no revisions were saved to compare with")
    was = _load(path)
    if was.get("freeze_id") != flag.freeze_id:
        raise Refused("revs-other-freeze: the revisions saved are of another freeze")
    if was.get("form") != now["form"]:
        raise Refused("revs-other-form: one is a tab list and the other a manifest of views")
    a, b = was["tabs"], now["tabs"]
    names = {"changed": sorted(b[i][1] for i in set(a) & set(b) if a[i][0] != b[i][0]),
             "gone": sorted(a[i][1] for i in set(a) - set(b)), "new": sorted(b[i][1] for i in set(b) - set(a))}
    name = "revs-compare-%s.json" % _stamp()
    _new(os.path.join(d, name), {**names, "at": _said(_now())})
    return {"ok": True, **{k: len(v) for k, v in names.items()}, "names": name}
