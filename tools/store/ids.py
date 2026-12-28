"""ids: what the kept stores hold and the present store lacks, and how each such id is accounted for.

A swap (discard.py) sets the store aside under `store/kept/NAME/` with `ids.json`, every id it held. `lacks` reads the
`ids.json` of every kept directory whose swap was finished (`done.json`), never only the last, against the present
store. An id lacking is accounted for by the source (its tab, page document or local file changed, by the present
import's own report) or by the user's word (`account`, the terminal alone); the rest is `unaccounted` and bars the flip.
What cannot be told is never accounted for by the source.

An id is a JSON list: the row's primary key, but a node's rid as the node's id, a turn by (kind, question_sha,
output_sha) and a prediction by (case, target, seal, draw), those keys being minted anew by every import. `ids_of`,
`ids.json`, `written.json` and an account file all hold ids in this one form. A list may hold an id more than once (two
draws of one answer): each copy counts, so the loss of one of two is seen.

Names of tables and counts only leave this module; ids go to `--out FILE` (0600) alone.
"""
from __future__ import annotations

import collections
import contextlib
import json
import os
import shutil
import sqlite3
import tempfile

from hypo import record

from . import core, inhand_rows, paths, transfer
from .roles import Actor, Refused, StoreFail

#: tables whose primary key is minted anew by an import, and what stands for it
IDENTITY = {"node": ("id",), "turn": ("kind", "question_sha", "output_sha"),
            "prediction": ("case", "target", "seal", "draw")}
#: a node and its child rows: the first word of the id is the node's
OF_NODE = frozenset({"node", "thesis", "edge", "application", "item"})
LINE_REV = "line-rev"                                   # the page-borne kind of `doc` (s1page.LINE_REV)
#: the classes of local file (the report's `local.files`) a row is made from. A row of no class here (a seal, a case, a
#: prediction, a turn, an owed note, an answer apart) has no file digest in a report: never accounted by the source.
#: An intent is a rows file that no done job of a board names, so it is of both.
FILES_OF = {"job": ("board",), "inhand": ("inhand",), "session": ("launches",), "intent": ("rows", "board")}
DOC_FILES = frozenset({"board", "inhand", "reach", "smoke", "progress", "rows", "line-local"})
#: the ids of the doc rows that named no project
OLD_ID = {"inhand": "main", "reach": "readings", "smoke": "main"}
PARTS = ("lacks", "by_source", "by_word", "written", "unaccounted")
ENTRY = frozenset({"table", "key", "why"})


def _tok(key) -> str:
    return json.dumps(key, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- the ids of a store

def _q(name) -> str:
    return '"%s"' % name.replace('"', '""')


def content_tables(conn) -> list:
    return sorted(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
                  if r[0] not in record.BOOKKEEPING and not r[0].startswith("sqlite_"))


def _columns(conn, tbl) -> tuple:
    """(the columns of the id, those of them that hold a node's rid)."""
    info = conn.execute("PRAGMA table_info(%s)" % _q(tbl)).fetchall()
    cols = IDENTITY.get(tbl) or tuple(r[1] for r in sorted((r for r in info if r[5]), key=lambda r: r[5]))
    if not cols:                                        # no primary key: the UNIQUE the schema gives, else the row
        for r in conn.execute("PRAGMA index_list(%s)" % _q(tbl)).fetchall():
            if r[2] and r[3] == "u":
                cols = tuple(x[2] for x in conn.execute("PRAGMA index_info(%s)" % _q(r[1])))
                break
        else:
            cols = tuple(r[1] for r in info)
    rids = {r[3] for r in conn.execute("PRAGMA foreign_key_list(%s)" % _q(tbl)) if r[2] == "node"}
    return cols, frozenset(c for c in cols if c in rids)


def key_of(conn, tbl, row: dict) -> list:
    """The id of one row given whole (a `change` row's `new` or `old`, say), in the form `ids_of` gives."""
    cols, rids = _columns(conn, tbl)
    out = []
    for c in cols:
        v = row[c]
        if c in rids and v is not None:
            r = conn.execute("SELECT id FROM node WHERE rid=?", (v,)).fetchone()
            v = r[0] if r else None
        out.append(v)
    return out


def ids_of(conn) -> dict:
    """{content table: [id, …]}, every row of it, in one order; an empty table is an empty list."""
    name = dict(conn.execute("SELECT rid, id FROM node"))
    out = {}
    for tbl in content_tables(conn):
        cols, rids = _columns(conn, tbl)
        rows = conn.execute("SELECT %s FROM %s" % (", ".join(map(_q, cols)), _q(tbl)))
        out[tbl] = sorted(([name.get(v) if c in rids else v for c, v in zip(cols, r)] for r in rows), key=_tok)
    return out


# ---------------------------------------------------------------- the kept stores

def _json(path, what, optional=False):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        if optional:
            return None
        raise Refused("kept-unreadable: a kept store's %s is missing" % what)
    except (OSError, ValueError) as e:
        raise Refused("kept-unreadable: a kept store's %s (%s)" % (what, type(e).__name__))


def _ids_file(path, what, optional=False) -> dict:
    """{table: Counter of ids} of a file in the form of `ids_of`. Another form is refused, never read as no ids: rids
    in the place of node ids would match nothing and hide what is lost or was written."""
    got = _json(path, what, optional)
    if got is None:
        return {}
    ok = isinstance(got, dict) and all(isinstance(v, list) and all(isinstance(k, list) and k for k in v)
                                       for v in got.values())
    if not ok or any(len(k) != len(IDENTITY[t]) for t in IDENTITY for k in got.get(t, ())) \
            or any(not isinstance(k[0], str) for t in OF_NODE for k in got.get(t, ())):
        raise Refused("kept-unreadable: a kept store's %s is not in the form of ids" % what)
    return {t: collections.Counter(map(_tok, v)) for t, v in got.items()}


class Kept:
    """One finished kept directory. Nothing in it is changed; its store is opened as a closed file."""

    def __init__(self, path):
        self.path = path
        self._carried = self._meta_carried()
        self.ids = self._named(_ids_file(os.path.join(path, "ids.json"), "ids.json"))
        self.written = self._named(_ids_file(os.path.join(path, "written.json"), "written.json", optional=True))
        self._nodes = self._files = None

    def _meta_carried(self) -> dict:
        try:
            with contextlib.closing(core._ro_immutable(os.path.join(self.path, "store.db"))) as c:
                row = c.execute("SELECT v FROM meta WHERE k='carried'").fetchone()
            got = json.loads(row[0]) if row and row[0] else {}
        except (sqlite3.Error, OSError, StoreFail, ValueError):
            return {}
        return got if isinstance(got, dict) else {}

    def _named(self, held) -> dict:
        out = {}
        for t, n in held.items():
            out[t] = collections.Counter()
            for tok, k in n.items():
                out[t][_project_named(t, tok, self._carried)] += k
        return out

    def node(self, nid):
        """(tab, rev) of a node of the kept store, or None where they cannot be read."""
        if self._nodes is None:
            self._nodes = {}
            p = os.path.join(self.path, "store.db")
            if os.path.isfile(p):
                try:
                    c = core._ro_immutable(p)
                    try:
                        self._nodes = {i: _tab_rev(x, r) for i, x, r in c.execute("SELECT id, extra, rev FROM node")}
                    finally:
                        c.close()
                except (sqlite3.Error, ValueError):
                    self._nodes = {}
        return self._nodes.get(nid)

    def files(self):
        if self._files is None:
            self._files = _by_class(_json(os.path.join(self.path, "report.json"), "report.json", optional=True))
        return self._files

    def accounted(self):
        """The ids of every account file of this directory."""
        out = collections.defaultdict(set)
        for f in sorted(os.listdir(self.path)):
            if _account_n(f):
                for e in _entries(_json(os.path.join(self.path, f), "account")):
                    out[e["table"]].add(_project_named(e["table"], _tok(e["key"]), self._carried))
        return out


def kept_dirs(home=None) -> list:
    """The finished kept directories, oldest first (their names begin with the time)."""
    root = os.path.join(paths.store_dir(home), "kept")
    try:
        names = sorted(os.listdir(root))
    except FileNotFoundError:
        return []
    return [os.path.join(root, n) for n in names if os.path.isfile(os.path.join(root, n, "done.json"))]


# ---------------------------------------------------------------- by the source

def _tab_rev(extra, rev) -> tuple:
    x = json.loads(extra or "{}")
    return (x.get("tab") if isinstance(x, dict) else None), _rev(transfer.dec(rev))


def _rev(v):
    """A revision in one form, or None: a number and its digits are the same."""
    return None if v is None else v if isinstance(v, str) else _tok(v)


def _by_class(rep):
    """{class: its files' sha256s} of a report's `local.files` (`class:index`), or None where it holds none."""
    loc = rep.get("local") if isinstance(rep, dict) else None
    files = loc.get("files") if isinstance(loc, dict) else None
    if not isinstance(files, dict):
        return None
    out = collections.defaultdict(list)
    for k, sha in files.items():
        out[k.rsplit(":", 1)[0]].append(str(sha))
    return {c: sorted(v) for c, v in out.items()}


class Sources:
    """What the present import read, by its own report; each part None where it cannot be used."""

    def __init__(self, home, conn):
        from . import first_import
        self.home, self._given = home, None
        self.tabs = self.page = self.files = None
        rep = first_import.read_report(home)
        key = (core.read_state(home) or {}).get(first_import.STATE_KEY)
        seq = key.get("seq") if isinstance(key, dict) else None
        if not rep or not isinstance(seq, int) or rep.get("seq") != seq:       # not the report of what stands here
            return
        self.files = _by_class(rep)
        src = rep.get("sources") if isinstance(rep.get("sources"), dict) else {}
        # every row this import made must be found in its own sources, at its own revision: else the two are written in
        # different forms, every id would read "its tab is gone", and the sources are not used at all
        tabs, page = src.get("tabs"), src.get("page")
        if isinstance(tabs, dict):
            tabs = {t: _rev(r) for t, r in tabs.items()}
            mine = [_tab_rev(x, r) for x, r in conn.execute("SELECT extra, rev FROM node WHERE seq=?", (seq,))]
            if all(tab is None or (tab in tabs and rev in (None, tabs[tab])) for tab, rev in mine):
                self.tabs = tabs
        if isinstance(page, dict):
            self.page = page
            mine = [("ordo", n) for (n,) in conn.execute("SELECT name FROM page_doc WHERE seq=?", (seq,))]
            mine += [("lines", n) for (n,) in conn.execute("SELECT id FROM line WHERE seq=?", (seq,))]
            if not all(self.on_page(*m) for m in mine):
                self.page = None

    def on_page(self, coll, name) -> bool:
        """A page document by its name, alone or under its collection."""
        return name in self.page or "%s/%s" % (coll, name) in self.page

    def given(self) -> set:
        """(table, id) of every local row today's files give. A fault of the sweep is raised: it bars an import too."""
        if self._given is None:
            from . import s1local
            tmp = tempfile.mkdtemp(prefix="ids-sweep-", dir=paths.store_dir(self.home))
            try:
                sw = s1local.sweep(self.home, None, tmp_root=tmp)
            finally:
                shutil.rmtree(tmp, True)                # this call's own checked copies, nothing else
            self._given = {(t, _tok([k[c] for c in s1local.KEYS[t]])) for t, k, _ in sw.rows if t not in IDENTITY}
        return self._given

    def accounts(self, kept: Kept, tbl, key) -> bool:
        """Whether the source changed under this id since `kept` held it."""
        if tbl in OF_NODE:
            was = kept.node(key[0])
            if self.tabs is None or was is None or not isinstance(was[0], str):
                return False
            tab, rev = was
            if tab not in self.tabs:
                return True
            now = self.tabs[tab]
            return rev is not None and now is not None and rev != now      # at the same one: the import's fault
        kind = key[1] if tbl == "doc" else None
        if tbl in ("page_doc", "line") or kind == LINE_REV:
            return self.page is not None and not self.on_page("ordo" if tbl == "page_doc" else "lines", key[-1])
        classes = FILES_OF.get(tbl) or ((kind,) if kind in DOC_FILES else ())
        was = kept.files() if classes else None
        if was is None or self.files is None or all(was.get(c) == self.files.get(c) for c in classes):
            return False
        return (tbl, _tok(key)) not in self.given()


# ---------------------------------------------------------------- what is lacking

def lacks(home=None) -> dict:
    """{"kept": {table: n}, and "lacks", "by_source", "by_word", "written", "unaccounted": {table: [id, …]}}. The
    lacking ids are those by source, by word and unaccounted together; `written` names those among them that were
    written in a kept store, which no source accounts for."""
    dirs = [Kept(d) for d in kept_dirs(home)]
    conn = core.open_store(home, "ro")
    try:
        conn.execute("BEGIN")                           # one view of the store
        here = {t: collections.Counter(map(_tok, v)) for t, v in ids_of(conn).items()}
        src = Sources(home, conn)
    finally:
        conn.close()
    out = {p: {} for p in PARTS}
    kept = {}
    words = [d.accounted() for d in dirs]
    for tbl in sorted({t for d in dirs for t in d.ids}):
        have, held = here.get(tbl, {}), [d.ids.get(tbl, {}) for d in dirs]
        toks = sorted(set().union(*held))
        most = {k: max(h.get(k, 0) for h in held) for k in toks}
        kept[tbl] = sum(most.values())
        for k in toks:
            n = most[k] - have.get(k, 0)
            if n <= 0:
                continue
            key = json.loads(k)
            holders = [i for i, h in enumerate(held) if h.get(k, 0) > have.get(k, 0)]
            written = any(k in d.written.get(tbl, ()) for d in dirs)
            if not written and all(src.accounts(dirs[i], tbl, key) for i in holders):
                part = "by_source"
            # a word covers the loss it was given for: not one of a store that held the id again afterwards
            elif any(k in w[tbl] for i, w in enumerate(words) if i >= holders[-1]):
                part = "by_word"
            else:
                part = "unaccounted"
            for p in ("lacks", part) + (("written",) if written else ()):
                out[p].setdefault(tbl, []).extend([key] * n)
    return {"kept": {t: n for t, n in kept.items() if n}, **out}


def _counts(part) -> dict:
    return {t: len(v) for t, v in part.items()}


def _new_file(path, data: bytes):
    """A new file, 0600, whole or not at all; FileExistsError where one stands."""
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".ids-", suffix=".tmp", dir=d)          # mkstemp makes it 0600
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.link(tmp, path)
    finally:
        os.unlink(tmp)
    core._fsync_dir(d)


def lacks_cmd(actor: Actor, out=None, home=None) -> dict:
    """`switch discard --lacks [--out FILE]`: counts by table; the ids themselves to FILE alone, a new one."""
    got = lacks(home)
    if out is not None:
        body = {p: got[p] for p in PARTS}
        try:
            _new_file(out, (json.dumps(body, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"))
        except FileExistsError:
            raise Refused("out-exists: the file named by --out stands already; name a new one")
        except OSError as e:
            raise Refused("out-unwritten: the file named by --out (%s)" % type(e).__name__)
    return {"ok": True, "ids": _counts(got["lacks"]), "kept": got["kept"],
            **{p: _counts(got[p]) for p in PARTS if p != "lacks"}}


# ---------------------------------------------------------------- the user's word

def _account_n(name) -> int:
    """1 for `accounted.json`, n for `accounted-n.json`, 0 for any other name."""
    if name == "accounted.json":
        return 1
    n = name[len("accounted-"):-len(".json")] if name.startswith("accounted-") and name.endswith(".json") else ""
    return int(n) if n.isascii() and n.isdigit() else 0


def _project_named(tbl, tok, carried) -> str:
    """An id of the work in hand, the readings or the smoke record as an older store held it, naming no project, in
    today's form: that store held one project's of each, which its `carried` names. As it is where that cannot be told."""
    key = json.loads(tok)
    cls = "inhand" if tbl == "inhand" else key[1] if tbl == "doc" and len(key) == 3 else None
    whose = carried.get(cls)
    if not isinstance(whose, list) or len(whose) != 1 or whose[0] == "*":
        return tok
    if tbl == "inhand":
        return tok if inhand_rows.of_row(key[0]) else _tok([inhand_rows.row_id(whose[0], key[0])])
    return _tok([key[0], cls, whose[0]]) if key[2] == OLD_ID.get(cls) else tok


def _entries(got) -> list:
    if not isinstance(got, list) or not got:
        raise Refused("account-malformed: a list of {table, key, why}, not empty")
    for i, e in enumerate(got):
        if not isinstance(e, dict) or set(e) != ENTRY or not isinstance(e["table"], str) \
                or not isinstance(e["key"], list):
            raise Refused("account-malformed: entry %d is not {table, key, why}" % (i + 1))
        if not isinstance(e["why"], str) or not e["why"].strip():
            raise Refused("account-no-why: entry %d does not say what changed in the source" % (i + 1))
    return got


def account(actor: Actor, file=None, home=None) -> dict:
    """`switch discard --account FILE`: the user's own word for ids that are lacking, kept beside the last store set
    aside. The whole file or none of it."""
    if not (actor and actor.terminal and actor.kind == "principal"):
        raise Refused("account-is-the-users: only the user, at the terminal, accounts for what is lacking")
    try:
        with open(file, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError) as e:
        raise Refused("account-unreadable: %s" % type(e).__name__)
    entries = _entries(got)
    lacking = {t: set(map(_tok, v)) for t, v in lacks(home)["lacks"].items()}
    bad = [i + 1 for i, e in enumerate(entries) if _tok(e["key"]) not in lacking.get(e["table"], ())]
    if bad:
        raise Refused("account-not-lacking: %d of %d entries name no lacking id (the first is entry %d)"
                      % (len(bad), len(entries), bad[0]))
    d = kept_dirs(home)[-1]                             # one stands: an id is lacking
    data = (json.dumps(entries, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    n = max((_account_n(f) for f in os.listdir(d)), default=0) + 1
    while True:
        name = "accounted.json" if n == 1 else "accounted-%d.json" % n
        try:
            _new_file(os.path.join(d, name), data)
            break
        except FileExistsError:                         # another call took the name
            n += 1
    by = collections.Counter(e["table"] for e in entries)
    return {"ok": True, "accounted": dict(by), "kept": os.path.basename(d), "file": name,
            "unaccounted": _counts(lacks(home)["unaccounted"])}
