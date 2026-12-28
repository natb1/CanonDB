"""The late local changes carried over: what the state files hold that the import, or an earlier carry, did not bring.

Between the import's sweep and the flip the sessions still write the local files: a launch, a mark on the board. `carry`
brings those onto rows by the row modules' own writes, with the readers of the import (s1local), so that the flip finds
nothing differing. What no row write here can bring (a new seal, a note, a rows file) is counted `not_carried`: then
nothing is written at all, and the way is a new import.

The flip and its way back ask here as well: `state_files` (every state file of the home, and whether the store took it),
`compare` (counts), `export_state` (the bytes the state tool itself would have written). Nothing here removes or moves
a state file. The state files are read without their locks (each is renamed into place whole), so a caller may hold them.

Meta `carried` names, by class, the projects whose file the store holds. The store holds each project's four files on rows
of that project's own, so every one is carried, and one that came after the import is carried and added to `carried`. What
can be left is a session's second launches file (it has one row, by its session): it stays, `carry` says of which project
it is (`left_on_files`), and the flip is refused until the user lets it stay. A row of the work in hand, the readings or
the smoke record of no project (an older import's) is `not_carried`: only a new import mends it."""
from __future__ import annotations

import collections
import json
import os
import tempfile

from hypo import atomic, board as hboard, record

from . import board_rows, core, doc_rows, first_import, inhand_rows, paths, s1local, transfer
from .roles import Actor, Refused

#: the classes of a project's own files, and the file
OF_PROJECT = {"board": "board.json", "inhand": "inhand.json", "reach": "reach-readings.json", "smoke": "smoke.json"}
#: the doc kinds the carry writes, or writes with their rows; every other local doc row is compared only
DOCS = ("reach", "smoke", "progress")
CARRIED_DOCS = frozenset(DOCS) | {board_rows.DOC_KIND, inhand_rows.DOC_KIND}
OTHER_TABLES = ("owed", "intent", "seal", "case", "prediction", "doc")
OWNER = core.DEFAULT_OWNER
LEFT = ("these state files are not in the store: they stay where they are, the page will not show them, and the flip is "
        "refused while they stand so")


# ---------------------------------------------------------------- what may run

def no_swap(home=None):
    """A discard or a put-back begun and not finished refuses."""
    if os.path.lexists(os.path.join(paths.store_dir(home), "kept", "PENDING.json")):
        raise Refused("swap-pending: a discard or a put-back of the store is not finished")


def _may(home) -> record.Flag:
    flag = record.read(home)
    if flag.record != record.FILES:
        raise Refused("not-files: the record is the store; nothing is carried from the files any more")
    if not flag.frozen:
        raise Refused("not-frozen: the notebook is not frozen; nothing carried")
    no_swap(home)
    return flag


def _has(carried, cls, key) -> bool:
    keys = carried.get(cls, [])
    return "*" in keys or key in keys


# ---------------------------------------------------------------- the state files

def _state(home) -> tuple:
    """(state.json's object, {project: its state directory}, {sitting: held})."""
    st = core.read_state(home) or {}
    projects, sittings = st.get("projects") or {}, st.get("sittings") or {}
    if not isinstance(projects, dict) or not isinstance(sittings, dict):
        raise Refused("local-malformed (state): projects or sittings of state.json is not an object")
    return st, projects, sittings


def _holders(projects, name) -> list:
    """[(project, path)] of the state file `name`."""
    return [(p, os.path.join(d, name)) for p, d in sorted(projects.items())
            if isinstance(d, str) and os.path.isfile(os.path.join(d, name))]


def on_files(home, cls) -> set:
    """The projects whose own file of this class stands and is not in the store."""
    carried = record.read(home).carried
    return {p for p, _ in _holders(_state(home)[1], OF_PROJECT[cls]) if not _has(carried, cls, p)}


def state_files(home=None, carried=None) -> list:
    """[(path, class, key, carried)] of every state file standing: the key a project's (board, inhand, reach, smoke),
    a session's (launches) or a sitting's (progress). `carried`: the store holds this very file's rows, by its own
    `carried` or the one given."""
    flag = record.read(home)
    carried = flag.carried if carried is None else carried
    st, projects, sittings = _state(home)
    out = [(path, cls, p, _has(carried, cls, p)) for cls, name in OF_PROJECT.items()
           for p, path in _holders(projects, name)]
    seen = set()
    brief = os.path.join(paths.home(home), "brief")
    for proj in sorted(os.listdir(brief)) if os.path.isdir(brief) else []:
        sd = os.path.join(brief, proj, "sessions")
        for sid in sorted(os.listdir(sd)) if os.path.isdir(sd) else []:
            path = os.path.join(sd, sid, "launches.json")
            if os.path.isfile(path):                            # a session's second file is not the one imported
                out.append((path, "launches", sid, sid not in seen and _has(carried, "launches", sid)))
                seen.add(sid)
            elif flag.record == record.STORE and atomic.set_aside(path):       # the one imported, moved by the flip
                seen.add(sid)
    for sid, scr in sorted(_read(s1local._sittings, s1local.Sweep(), st, sittings).items()):
        path = os.path.join(scr, "speaker", "progress.json")
        if os.path.isfile(path) and not os.path.islink(path):
            out.append((path, "progress", sid, _has(carried, "progress", sid)))
    return out


def export_state(conn, cls, key) -> bytes:
    """The bytes the state tool would have written for the stored record of `key`, by the tools' own dump. Refused where
    the store does not hold that project's file, or no such row stands."""
    row = conn.execute("SELECT v FROM meta WHERE k='carried'").fetchone()
    if cls not in record.CLASSES or not _has(json.loads(row[0]) if row and row[0] else {}, cls, key):
        raise Refused("not-carried (%s): the store does not hold this file" % cls)
    if cls == "board":
        data = board_rows.export(conn, key)
    elif cls == "inhand":
        data = inhand_rows.load(conn, key) if inhand_rows.export(conn, key) else None
    elif cls == "launches":
        got = inhand_rows.session_get(conn, key)
        data = {"launches": got[0]["launches"]} if got else None
    else:
        got = doc_rows.get(conn, cls, key)
        data = got[0] if got else None
    if not data:
        raise Refused("no-row (%s): the store holds no such record" % cls)
    with tempfile.TemporaryDirectory(prefix="carry-") as tmp:
        path = os.path.join(tmp, "out.json")
        atomic.write_json(path, data["launches"] if cls == "launches" else data)
        with open(path, "rb") as fh:
            return fh.read()


# ---------------------------------------------------------------- the files read again

def _read(fn, *args):
    """One of the import's readers; its refusal by class word and count alone."""
    try:
        return fn(*args)
    except first_import.Fault as e:
        raise Refused("%s; nothing carried" % str(e).split(";")[0].split(" ", 1)[-1]) from None


def _shadow(tmp, projects) -> dict:
    """The state directories as the import's reader is to see them: each project's own files, and every other name as an
    empty file, for its classing. Copies: the reader takes the lock beside a file, which the flip already holds beside
    the true one."""
    out = {}
    for i, p in enumerate(sorted(projects)):
        d = projects[p]
        if not isinstance(d, str) or not os.path.isdir(d):
            out[p] = d                                          # refused by the reader itself
            continue
        out[p] = os.path.join(tmp, str(i))
        os.mkdir(out[p], 0o700)
        for name in s1local._listdir(d, "state"):
            raw = b""
            if name in s1local.STATE_FILES:
                path = os.path.join(d, name)
                if not os.path.isfile(path):
                    continue
                raw = s1local._read(path, "state")
            with open(os.path.join(out[p], name), "wb") as fh:
                fh.write(raw)
    return out


def _graph_bytes(conn, home) -> bytes:
    """The imported notebook: as read, or from the store where a clean import removed that file."""
    try:
        with open(first_import.imported_path(home), "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        return json.dumps(transfer._graph(conn)[0], ensure_ascii=False).encode("utf-8")


def _sweep(conn, home) -> s1local.Sweep:
    """`s1local.sweep` part by part, over the shadow of the state directories."""
    st, projects, sittings = _state(home)
    sw = s1local.Sweep()
    with tempfile.TemporaryDirectory(prefix="carry-") as tmp:
        s1local._states(sw, _shadow(tmp, projects))
    s1local._brief(sw, os.path.join(paths.home(home), "brief"))
    scr = s1local._sittings(sw, st, sittings)
    graph = _graph_bytes(conn, home)
    for sid in sorted(scr):
        s1local._sitting(sw, sid, scr[sid], graph)
    jobs = [j for c in sw.boards.values() for j in c["jobs"].values() if isinstance(j, dict)]
    s1local._history(sw, scr, jobs, graph)
    if sw.left.get("unclassed"):
        raise s1local._fault("local-unclassed", sw.left["unclassed"])
    return sw


# ---------------------------------------------------------------- the files against the rows

class _Diff:
    def __init__(self):
        self.differing, self.not_carried = collections.Counter(), collections.Counter()
        self.boards, self.inhand, self.sessions, self.docs = [], [], [], []
        self.new = []                                           # [(class, project)] not yet in `carried`
        self.sw = None

    def counts(self) -> dict:
        return {"differing": {k: v for k, v in sorted(self.differing.items()) if v},
                "not_carried": {k: v for k, v in sorted(self.not_carried.items()) if v}}


def _count(want: dict, have: dict) -> int:
    return sum(1 for k in set(want) | set(have) if want.get(k) != have.get(k))


def _boardless(body: str) -> dict:
    """A board's doc body but its rev, a count of its writes; the carry brings the file's own."""
    d = json.loads(body)
    d.pop("rev", None)
    return d


def _rows_of(conn, tbl, where="1", args=()) -> list:
    cols = s1local.COLS[tbl]
    return [dict(zip(cols, r)) for r in conn.execute(
        'SELECT %s FROM "%s" WHERE %s' % (", ".join('"%s"' % c for c in cols), tbl, where), args)]


def _differ(conn, home) -> _Diff:
    st = core.read_state(home) or {}
    seq = (st.get(first_import.STATE_KEY) or {}).get("seq")
    if not isinstance(seq, int):
        raise Refused("no-import: nothing was imported here; nothing to carry onto")
    carried = record.read(home).carried
    d = _Diff()
    sw = d.sw = _read(_sweep, conn, home)
    swept = {"board": sw.boards, "inhand": sw.inhand, **sw.taken}
    d.new = [(cls, p) for cls in OF_PROJECT for p in sorted(swept[cls]) if not _has(carried, cls, p)]
    d.differing["meta"] += len(d.new)
    want = collections.defaultdict(dict)                        # table -> key -> row, `doc` by its kind
    for tbl, key, full in sw.rows:
        name = "doc:" + key["kind"] if tbl == "doc" else tbl
        want[name][key["id"]] = full

    # boards: every one swept
    for p in sorted(sw.boards):
        n = _count({i: r for i, r in want["job"].items() if r["sitting"] == p},
                   {r["id"]: r for r in _rows_of(conn, "job", "sitting=?", (p,))})
        got = board_rows.doc_get(conn, board_rows.DOC_KIND, p)
        meta = got is None or _boardless(core._jdump(got[0])) != _boardless(want["doc:board"][p]["body"])
        d.differing["job"] += n
        d.differing["doc"] += meta
        if n or meta:
            d.boards.append(p)
    # the lists of work in hand, each project's apart
    per = collections.defaultdict(lambda: ({}, {}))
    for i, r in want["inhand"].items():
        per[inhand_rows.of_row(i)[0]][0][i] = r
    for r in _rows_of(conn, "inhand", "done_seq IS NULL"):
        at = inhand_rows.of_row(r["id"])
        if at is None:
            d.not_carried["inhand"] += 1                        # of no project
        else:
            per[at[0]][1][r["id"]] = r
    for p in sorted(sw.inhand):
        n = _count(*per[p])
        rest = _count({0: json.loads(want["doc:inhand"][p]["body"])},
                      {0: (board_rows.doc_get(conn, inhand_rows.DOC_KIND, p) or (None,))[0]})
        d.differing["inhand"] += n
        d.differing["doc"] += rest
        if n or rest:
            d.inhand.append(p)
    # one whose file is gone: never taken for an emptied list
    d.not_carried["inhand"] += len(set(inhand_rows.projects(conn)) - set(sw.inhand))
    # launches; a session's `record`, which no file holds, is let stand
    have = {i: json.loads(b)["launches"] for i, b in conn.execute("SELECT id, body FROM session")}
    for sid, full in sorted(want["session"].items()):
        if have.pop(sid, None) != json.loads(full["body"])["launches"]:
            d.differing["session"] += 1
            d.sessions.append(sid)
    d.not_carried["launches"] += len(have)
    # readings, smoke, progress; the boards' own doc rows whose file is gone
    for kind in DOCS + (board_rows.DOC_KIND,):
        have = {r["id"]: json.loads(r["body"])
                for r in _rows_of(conn, "doc", "owner=? AND kind=?", (OWNER, kind))}
        for id_, full in sorted(want["doc:" + kind].items()):
            if have.pop(id_, None) != json.loads(full["body"]) and kind in DOCS:
                d.differing["doc"] += 1
                d.docs.append((kind, id_, json.loads(full["body"])))
        d.not_carried[kind] += len(have)
    # everything else the import took, either way
    for tbl in OTHER_TABLES:
        per = collections.defaultdict(lambda: ({}, {}))
        for t, key, full in sw.rows:
            if t == tbl:
                per[full.get("kind") if tbl == "doc" else tbl][0][core._jdump(key)] = s1local._digest_row(tbl, full)
        for r in s1local._store_rows(conn, tbl, seq):
            key = core._jdump({k: r[k] for k in s1local.KEYS[tbl]})
            per[r["kind"] if tbl == "doc" else tbl][1][key] = s1local._digest_row(tbl, r)
        for cls, (w, h) in per.items():
            if tbl != "doc" or cls not in CARRIED_DOCS:
                d.not_carried[cls] += _count(w, h)
    # the AI's drawn turns: whether, never how many (their number is said nowhere)
    if s1local.expected(sw)["turn"] != s1local.actual(conn, seq, [])["turn"]:
        d.not_carried["turn"] = 1
    return d


def _diff(home) -> _Diff:
    conn = core.open_store(home, "ro")
    try:
        conn.execute("BEGIN")
        return _differ(conn, home)
    finally:
        conn.close()


def compare(home=None) -> dict:
    """{"differing": {table: n}, "not_carried": {class: n}}: rows the carry would bring, and rows only a new import can.
    A session's second launches file is in neither (`left`). `meta`: a file whose project is not yet in `carried`."""
    return _diff(home).counts()


def names(projects) -> dict:
    """{project key: the name it is given in what is printed}: the project its key names in a notebook, or the last part
    of its root. The key itself, which holds an address or a path, only where two names would be the same."""
    short = {}
    for p in projects:
        at, _, name = p.rpartition("#") if p.startswith("notebook:") else ("", "", os.path.basename(p.rstrip(os.sep)))
        short[p] = name or ("the project with no name" if at else p)
    many = collections.Counter(short.values())
    return {p: s if many[s] == 1 else p for p, s in short.items()}


def left(files, home=None) -> dict:
    """{project's name: {class: n}} of the `state_files` given that the store does not hold. A session's launches are of
    the project whose directory under brief/ they stand in."""
    from hypo import brief
    name = names(_state(home)[1])
    of = {brief.slug(p): p for p in name}
    out = collections.defaultdict(collections.Counter)
    for path, cls, key, carried in files:
        if carried:
            continue
        if cls == "launches":                                   # brief/PROJECT/sessions/SESSION/launches.json
            key = of.get(path.split(os.sep)[-4])
        out[name.get(key, "a project that is not recorded" if cls != "progress" else "a sitting")][cls] += 1
    return {p: dict(sorted(n.items())) for p, n in sorted(out.items())}


def would_leave(home=None) -> dict:
    """What `left` will give of the files as they stand now, once an import and a carry have taken all they can: asked
    before the freeze, while what is to be done of them can still be decided at leisure."""
    return left(state_files(home, {c: ["*"] for c in record.CLASSES}), home)


def said(left_) -> str:
    """What `left` gives, in words: `NAME: inhand 1, smoke 1; NAME: …`."""
    return "; ".join("%s: %s" % (p, ", ".join("%s %d" % kv for kv in n.items())) for p, n in left_.items())


# ---------------------------------------------------------------- the carry

def _add_carried(actor, project, home, cls):
    def apply(t):
        row = t.row("meta", {"k": "carried"})
        now = json.loads(row["v"]) if row and row["v"] else {}
        now[cls] = sorted(set(now.get(cls, [])) | {project})
        t.put("meta", {"k": "carried"}, {"v": json.dumps(now, sort_keys=True)})
    core.attempt("write", actor, board_rows.payload("carry." + cls, project=project), apply, home=home)


def _write(actor, d: _Diff, home):
    """Each file in an attempt of its own: stopped between two, the same call brings the rest."""
    conn = core.open_store(home, "ro")
    try:
        for cls, p in d.new:                                    # named first: stopped here, its rows still differ
            if cls != "board":
                _add_carried(actor, p, home, cls)
        for p in d.boards:
            c = d.sw.boards[p]
            board_rows.commit(actor, board_rows.load(conn, p), hboard.Board(c["meta"], c["jobs"], c["rev"], []),
                              c["meta"]["stamp"], home=home, sitting=p, rev=c["rev"])
        for cls, p in d.new:
            if cls == "board":
                _add_carried(actor, p, home, cls)
        for p in d.inhand:
            inhand_rows.save(actor, p, inhand_rows.export(conn, p), d.sw.inhand[p], home=home, rev=d.sw.inhand[p]["rev"])
        launches = {k["id"]: json.loads(f["body"])["launches"] for t, k, f in d.sw.rows if t == "session"}
        for sid in d.sessions:
            got = inhand_rows.session_get(conn, sid)
            inhand_rows.session_put(actor, sid, {"launches": launches[sid], "record": got[0]["record"] if got else {}},
                                    got[1] if got else None, home=home)
        for kind, id_, body in d.docs:
            got = doc_rows.get(conn, kind, id_)
            doc_rows.put(actor, kind, id_, body, got[1] if got else None, home=home)
    finally:
        conn.close()


def carry(actor: Actor, home=None, check=False) -> dict:
    """Bring what differs: {ok, carried, differing, not_carried, left_on_files}, `differing` as it stands after. With
    `check`, nothing is written; nor where anything is `not_carried`. `left_on_files`: {project: {class: n}} of the files
    that the store does not hold when this ends, which bar the flip; where it is not empty, `left_note` says so. Frozen,
    and at `files`, only."""
    _may(home)
    d = _diff(home)
    before = d.counts()
    if check or before["not_carried"] or not before["differing"]:
        return {"ok": check or not before["not_carried"], "carried": {}, **before, **_left(home)}
    me = Actor(kind="carry", session=actor.session, call=actor.call, agent_id=actor.agent_id, terminal=False)
    _write(me, d, home)
    after = compare(home)
    return {"ok": not any(after.values()), "carried": before["differing"], **after, **_left(home)}


def _left(home) -> dict:
    n = left(state_files(home), home)
    return {"left_on_files": n, **({"left_note": LEFT} if n else {})}
