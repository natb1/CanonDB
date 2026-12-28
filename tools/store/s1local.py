"""The session's local records and the history of past rounds in the one first import (items 44, 45; build8
S1REST-DESIGN §1, §4, §5).

`sweep` reads every source once, in-process, before the attempt (R2): each project's `$STATE` (board, in-hand,
reach readings, smoke), every session's launches under `<home>/brief/<project>/sessions/`, and every sitting (each
directory of `<served root>/sittings/` and each open sitting's scratch): its progress record, its unwritten notes,
its rows files, its lines' lead and place files, its seals, answers, grades and prediction notes, and its blind
draws. Every file is imported or of a class named here as left (L4); a file of no class refuses. Nothing is parsed
out of a seal: its bytes are carried to `seal.body` and its sha256 is all that leaves memory.

`apply_into(t, sw)` only puts rows, inserts only, after checking that no row of a key it would write stands (R3).
`expected(sw)` gives each table's digest, written to the report before the attempt (R1); `check(conn, seq, exp)`
reads the store back field for field against it, and the old loaders reassemble the board and the in-hand list.

Every fault is a `first_import.Fault` with a class word and a count from this module's table; paths and the
loaders' words go to the report only (R2). Nothing here prints."""
from __future__ import annotations

import collections
import datetime
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys

from . import core, paths
from .roles import Refused

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from hypo import atomic, board as hboard, continuity, inhand as hinhand, predictions as hpred  # noqa: E402
from hypo import record, views as hviews  # noqa: E402

from . import board_rows, doc_rows, inhand_rows, turns  # noqa: E402

#: the class words of this layer's refusals (classify reads them)
WORDS = ("sitting-gone", "local-locked", "local-malformed", "local-unclassed", "local-in-use", "history-unpaired",
         "history-path", "seal-moved")
#: the class a malformed file is named by (R2): never its path
FILE_CLASSES = ("board", "inhand", "launches", "progress", "reach", "smoke", "unwritten", "rows", "line-local",
                "speaker", "sitting",
                "sealed", "answers", "draws", "predictions", "state")
#: classes of files left, each counted (L4); the first group are derived copies, the rest are said to the user
DERIVED = ("speaker", "tabs", "outlines", "coordinator", "check", "graph", "brief-derived", "admin")
LEFT_SAID = ("questions", "tradition", "lines-other", "held", "drawn", "rows-other", "brief-session", "inhand-other",
             "reach-other", "smoke-other", "session-twice", "jobs-of-gone-sitting", "notes-of-unopened")
SITTING_TOP = {"speaker": None, "predictions": None, "questions": "questions", "answers": None, "sealed": None,
               "rows": None, "coordinator": "coordinator", "tabs": "tabs", "outlines": "outlines", "check": "check",
               "graph.json": "graph", "lines": None, "tradition": "tradition"}
STATE_FILES = ("board.json", "inhand.json", "reach-readings.json", "smoke.json")
#: in the name of a file the switch set aside (`<name>.aside-<stamp>`): kept where it was, never a source
ASIDE = ".aside-"
LOCK_WAIT = 5.0                                             # N10: a hook's own lock is let go within seconds
#: R5: a grade word to (verdict_ok, reason_ok); the word itself is kept in the prediction's context
GRADE_OK = {"agrees": (1, 1), "silent": (None, None), "verdict only": (1, 0), "short of the edge": (1, 0),
            "diverges in part": (0, None), "diverges": (0, 0)}
FAILED = frozenset(hpred.FAILED)
#: tables this layer fills, with their columns in the order a row is digested; `seq` is never digested
COLS = {
    "job": ("id", "sitting", "batch", "kind", "state", "body"),
    "inhand": ("id", "session", "kind", "body", "done_seq"),
    "session": ("id", "body"),
    "doc": ("owner", "kind", "id", "rev", "body"),
    "owed": ("id", "kind", "text", "opened", "closed", "closed_to"),
    "intent": ("id", "session", "what", "done_seq"),
    "seal": ("id", "body", "sha256", "sealed_at", "answer", "opened_at"),
    "case": ("owner", "id", "source", "situation", "verdict", "reason", "voice", "said_at", "seal", "state"),
    "prediction": ("id", "owner", "case", "target", "turn", "seal", "context", "size", "model", "grader",
                   "grader_batch", "graph_seq", "draw", "verdict_ok", "reason_ok", "direction", "class",
                   "remedy_seq"),
}
KEYS = {"job": ("id",), "inhand": ("id",), "session": ("id",), "doc": ("owner", "kind", "id"), "owed": ("id",),
        "intent": ("id",), "seal": ("id",), "case": ("owner", "id"), "prediction": ("id",)}
SEQ = frozenset({"job", "inhand", "session", "doc", "intent", "case"})
DOC_KINDS = ("board", "inhand", "reach", "smoke", "progress", "rows", "line-local", "answer")
OWNER = core.DEFAULT_OWNER


def _fault(word, n=None, detail=""):
    from .first_import import Fault
    return Fault(word, n, detail)


def _jd(v) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _sha(b) -> str:
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode("utf-8")).hexdigest()


def _iso(ts) -> str:
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat(timespec="seconds")


def _read(path, cls):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError as e:
        raise _fault("local-malformed (%s)" % cls, detail="%s: %s" % (path, type(e).__name__))


def _text(path, cls) -> str:
    raw = _read(path, cls)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _fault("local-malformed (%s)" % cls, detail="%s: not utf-8" % path)


def _json(path, cls):
    raw = _read(path, cls)
    try:
        return json.loads(raw), raw
    except ValueError as e:
        raise _fault("local-malformed (%s)" % cls, detail="%s: %s" % (path, type(e).__name__))


def _listdir(d, cls):
    """`os.listdir`, but a directory that cannot be listed refuses `local-malformed (<cls>)` (build8 judge R3, J3):
    never a traceback, never skipped."""
    try:
        return os.listdir(d)
    except OSError as e:
        raise _fault("local-malformed (%s)" % cls, detail="%s: %s" % (d, type(e).__name__))


def _under(root, p) -> str | None:
    """`p` as a real path under `root`, every component below `root` no link; None where it is not."""
    if not isinstance(p, str) or not p:
        return None
    rroot = os.path.realpath(root)
    full = os.path.normpath(p if os.path.isabs(p) else os.path.join(root, p))
    for base in (os.path.abspath(root), rroot):
        if full == base or full.startswith(base + os.sep):
            rel = os.path.relpath(full, base)
            cur = rroot
            for part in rel.split(os.sep):
                cur = os.path.join(cur, part)
                if os.path.islink(cur):
                    return None
            return cur
    return None


class Sweep:
    def __init__(self):
        self.rows = []                      # (table, key, vals) in insertion order
        self.cands = []                     # blind draws (turns.read_candidates)
        self.left = collections.Counter()
        self.hist = collections.Counter()
        self.tables = collections.Counter()
        self.boards = {}                    # project -> content (old loader's shape)
        self.inhand = None                  # the checked list imported
        self.taken = {}                     # inhand, reach, smoke -> the project whose file was taken
        self.own = frozenset()              # the projects of the frozen notebook, where any is known
        self.files = {}                     # source sha256 by class and index (no path, R1)
        self.turns_left = {}
        self.redraw = 0
        self.tmp_root = None

    def add(self, tbl, key, vals):
        full = {c: None for c in COLS[tbl]}
        full.update(key)
        full.update(vals)
        self.rows.append((tbl, {k: full[k] for k in KEYS[tbl]}, full))
        self.tables[tbl] += 1

    def keys(self, tbl):
        return {_jd(k) for t, k, _ in self.rows if t == tbl}


# ---------------------------------------------------------------- the sweep

def own_of(projects, home=None) -> frozenset:
    """The projects whose key names the frozen notebook, as hypo.state.project_key makes it; none where nothing is frozen
    or that cannot be told (the import and the carry refuse then by themselves)."""
    try:
        doc = record.document_id(record.read(home).frozen)
    except record.RecordFault:
        doc = None
    return frozenset(p for p in projects if doc and p.startswith("notebook:")
                     and record.document_id(p[len("notebook:"):].rsplit("#", 1)[0]) == doc)


def takes_first(own, name, has_board) -> tuple:
    """The order in which the projects are looked at for the one file of a class that the store takes."""
    return bool(own) and name not in own, not has_board, name


def may_take(own, cls, name) -> bool:
    """Whether the store may take this project's file of a class of which it holds one. The list of work in hand is what
    the page shows as the session's, so where the notebook's own project is known no other's is taken for it."""
    return cls != "inhand" or not own or name in own


def sweep(home=None, graph_bytes: bytes | None = None, tmp_root=None) -> Sweep:
    """Every source read and checked (R2, R4); `graph_bytes` None at `--plan` (no owed note decided). `tmp_root`: where
    the old checkers' copies are written (build8 judge R7: under the store's s1/fetch)."""
    sw = Sweep()
    sw.tmp_root = tmp_root
    h = paths.home(home)
    confdir = paths.confdir()
    if os.environ.get("CLAUDE_CONFIG_DIR") or confdir.moved():
        try:                                                    # build10: the one reader of the state config
            cfg = confdir.config_dir()
        except ValueError as e:
            raise _fault("local-malformed (state)", detail="PRINCIPAL_CONFIG_DIR: %s" % e)
        if os.path.realpath(os.path.join(cfg, "state.json")) != os.path.realpath(paths.state_json(home)):
            raise _fault("local-malformed (state)", detail="the sitting's state.json is not the store's")
    st = core.read_state(home) or {}
    projects = st.get("projects") or {}
    sittings = st.get("sittings") or {}
    if not isinstance(projects, dict) or not isinstance(sittings, dict):
        raise _fault("local-malformed (state)", detail="state.json projects or sittings not an object")
    _states(sw, projects, own_of(projects, home))
    _brief(sw, os.path.join(h, "brief"))
    scr = _sittings(sw, st, sittings)
    jobs = [j for c in sw.boards.values() for j in c["jobs"].values() if isinstance(j, dict)]
    for sid in sorted(scr):
        _sitting(sw, sid, scr[sid], graph_bytes)
    _history(sw, scr, jobs, graph_bytes)
    unclassed = sw.left.pop("unclassed", 0)
    if unclassed:
        raise _fault("local-unclassed", unclassed)
    return sw


def _states(sw, projects, own=frozenset()):
    order, sw.own = [], own
    for name in sorted(projects):
        d = projects[name]
        if not isinstance(d, str) or not os.path.isdir(d):
            raise _fault("local-malformed (state)", detail="a project's state directory does not stand")
        order.append((takes_first(own, name, os.path.isfile(os.path.join(d, "board.json"))), name, d))
    order.sort()
    for _, name, d in order:
        for f in sorted(_listdir(d, "state")):
            if f in STATE_FILES:
                continue
            sw.left["admin" if f in (".principal-dir", "LAST-BACKUP") or f.endswith(".lock")
                    or f.endswith(".tmp") or ASIDE in f else "unclassed"] += 1
        b = os.path.join(d, "board.json")
        if os.path.isfile(b):
            _board(sw, name, b)
        i = os.path.join(d, "inhand.json")
        if os.path.isfile(i):
            other = "inhand" in sw.taken or not may_take(own, "inhand", name)
            _inhand(sw, i, other)
            if not other:
                sw.taken["inhand"] = name
        for f, kind, id_ in (("reach-readings.json", "reach", "readings"), ("smoke.json", "smoke", "main")):
            p = os.path.join(d, f)
            if not os.path.isfile(p):
                continue
            body, raw = _json(p, kind)
            try:
                doc_rows.check(kind, id_, body, tmp_root=sw.tmp_root)
            except Refused as e:
                raise _fault("local-malformed (%s)" % kind, detail="%s: %s" % (p, e))
            if kind in sw.taken:
                sw.left[kind + "-other"] += 1
                continue
            sw.taken[kind] = name
            sw.files["%s:%d" % (kind, len(sw.files))] = _sha(raw)
            sw.add("doc", {"owner": OWNER, "kind": kind, "id": id_}, {"rev": 0, "body": _jd(body)})


def _locked_read(path, cls):
    try:
        with atomic.locked(path, timeout=LOCK_WAIT):
            return _json(path, cls)
    except atomic.Busy:
        raise _fault("local-locked", detail=path)


def _board(sw, project, path):
    data, raw = _locked_read(path, "board")
    meta, jobs, rev, problems = hboard.problems_of(data) if isinstance(data, dict) else (None, {}, 0, ["not an object"])
    if problems:
        raise _fault("local-malformed (board)", detail="%s: %s" % (path, "; ".join(problems[:3])))
    content = {"schema": data["schema"], "rev": rev, "meta": meta, "jobs": jobs}
    sw.boards[project] = content
    sw.files["board:%d" % len(sw.files)] = _sha(raw)
    for jid in sorted(jobs):
        j = jobs[jid]
        sw.add("job", {"id": jid}, {"sitting": project, "batch": j.get("batch"), "kind": j.get("kind"),
                                    "state": j.get("state"), "body": core._jdump(j)})
    sw.add("doc", {"owner": OWNER, "kind": board_rows.DOC_KIND, "id": project},
           {"rev": content["rev"], "body": core._jdump({k: content[k] for k in ("schema", "rev", "meta")})})


def _inhand(sw, path, other):
    raw_obj, raw = _locked_read(path, "inhand")
    try:
        data = inhand_rows._checked_copy(raw_obj, "inhand")
    except Refused as e:
        raise _fault("local-malformed (inhand)", detail="%s: %s" % (path, e))
    if other:
        sw.left["inhand-other"] += 1
        return
    sw.inhand = data
    sw.files["inhand:%d" % len(sw.files)] = _sha(raw)
    for kind in inhand_rows.LISTS:
        for e in data[kind]:
            sess = e.get("session") if isinstance(e.get("session"), str) else None
            sw.add("inhand", {"id": e["id"]}, {"session": sess, "kind": kind, "body": core._jdump(e),
                                               "done_seq": None})
    rest = {k: v for k, v in data.items() if k not in inhand_rows.LISTS}
    rest[inhand_rows.ORDER] = {kind: [e["id"] for e in data[kind]] for kind in inhand_rows.LISTS}
    sw.add("doc", {"owner": OWNER, "kind": inhand_rows.DOC_KIND, "id": inhand_rows.DOC_ID},
           {"rev": int(data.get("rev") or 0), "body": core._jdump(rest)})


def _brief(sw, root):
    if not os.path.isdir(root):
        return
    seen = set()
    for proj in sorted(_listdir(root, "launches")):
        pd = os.path.join(root, proj)
        if not os.path.isdir(pd):
            sw.left["admin" if ASIDE in proj else "brief-derived"] += 1
            continue
        for f in sorted(_listdir(pd, "launches")):
            if f == "sessions" and os.path.isdir(os.path.join(pd, f)):
                continue
            sw.left["admin" if ASIDE in f else "brief-derived"] += 1
        sd = os.path.join(pd, "sessions")
        for sid in sorted(_listdir(sd, "launches")) if os.path.isdir(sd) else []:
            d = os.path.join(sd, sid)
            if not os.path.isdir(d):
                sw.left["admin"] += 1
                continue
            for f in sorted(_listdir(d, "launches")):
                p = os.path.join(d, f)
                if f == "launches.json":
                    lst, raw = _json(p, "launches")
                    try:
                        body = inhand_rows._session_body({"launches": lst, "record": {}})
                    except Refused as e:
                        raise _fault("local-malformed (launches)", detail="%s: %s" % (p, e))
                    if sid in seen:
                        sw.left["session-twice"] += 1
                        continue
                    seen.add(sid)
                    sw.files["launches:%d" % len(sw.files)] = _sha(raw)
                    sw.add("session", {"id": sid}, {"body": core._jdump(body)})
                elif f in ("started.json", "inhand.path"):
                    sw.left["brief-session"] += 1
                elif f.endswith(".lock") or f.endswith(".tmp") or ASIDE in f:
                    sw.left["admin"] += 1
                else:
                    sw.left["unclassed"] += 1


def _sittings(sw, st, sittings) -> dict:
    """{sitting id: scratch}: the served root's sittings/ (closed ones included) and each open one (L1)."""
    out = {}
    gone = 0
    for held in sittings.values():
        if not isinstance(held, dict) or not isinstance(held.get("id"), str) or not isinstance(held.get("scratch"), str):
            raise _fault("local-malformed (state)", detail="an open sitting has no id or scratch")
        if not os.path.isdir(held["scratch"]):
            gone += 1
            continue
        out[held["id"]] = held["scratch"]
    if gone:
        raise _fault("sitting-gone", gone)
    sr = st.get("served_root")
    sd = os.path.join(sr, "sittings") if isinstance(sr, str) else None
    if sd and os.path.isdir(sd):
        known = {os.path.realpath(p) for p in out.values()}
        for n in sorted(_listdir(sd, "sitting")):
            p = os.path.join(sd, n)
            if os.path.isdir(p) and not os.path.islink(p):
                if os.path.realpath(p) not in known:
                    if n in out:
                        sw.left["unclassed"] += 1           # build8 judge R3 (iii): an open sitting's id elsewhere
                    else:
                        out[n] = p
            elif n == ".principal-dir" or n.endswith(".lock") or n.endswith(".tmp") or (
                    ASIDE in n and not os.path.islink(p)):
                sw.left["admin"] += 1
            else:
                sw.left["unclassed"] += 1                   # build8 verify: a link or a file among the sittings
    return out


def _walk(d, sw=None, cls="sitting"):
    """Every file under `d`. With `sw` (a directory whose files are imported): a link, of a file or a directory, or
    `d` itself a link, is counted `unclassed` and not read (build8 verify: nothing read from outside the scratch);
    so is a file that is not a regular one (a fifo, a socket: build8 judge R3 (iv)). A file set aside is counted
    `admin` and not read. A directory that cannot be
    listed refuses `local-malformed (<cls>)` (judge R3 (i)): never skipped."""
    if sw is not None and os.path.islink(d):
        sw.left["unclassed"] += 1
        return

    def unlisted(e):
        raise _fault("local-malformed (%s)" % cls, detail="a directory cannot be listed: %s" % type(e).__name__)

    for root, dirs, files in os.walk(d, onerror=unlisted):
        dirs.sort()
        if sw is not None:
            for x in [x for x in dirs if os.path.islink(os.path.join(root, x))]:
                sw.left["unclassed"] += 1
                dirs.remove(x)
        for f in sorted(files):
            if sw is not None and os.path.islink(os.path.join(root, f)):
                sw.left["unclassed"] += 1
                continue
            if sw is not None and not stat.S_ISREG(os.lstat(os.path.join(root, f)).st_mode):
                sw.left["unclassed"] += 1
                continue
            if sw is not None and ASIDE in f:
                sw.left["admin"] += 1
                continue
            yield os.path.join(root, f)


def _sitting(sw, sid, scr, graph_bytes):
    for e in sorted(_listdir(scr, "sitting")):
        p = os.path.join(scr, e)
        if e == ".principal-dir" or (ASIDE in e and os.path.isfile(p) and not os.path.islink(p)):
            sw.left["admin"] += 1
        elif e not in SITTING_TOP:
            sw.left["unclassed"] += 1
        elif SITTING_TOP[e] is None and not os.path.isdir(p):
            sw.left["unclassed"] += 1                       # build8 judge R3 (ii): a file where a directory stands
        elif SITTING_TOP[e] is not None:
            sw.left[SITTING_TOP[e]] += sum(1 for _ in _walk(p)) if os.path.isdir(p) else 1
    _speaker(sw, sid, os.path.join(scr, "speaker"))
    _rows(sw, sid, os.path.join(scr, "rows"))
    _lines(sw, sid, os.path.join(scr, "lines"))


def _speaker(sw, sid, d):
    if not os.path.isdir(d):
        return
    unw = os.path.join(d, "unwritten")
    for p in _walk(d, sw, "speaker"):
        rel = os.path.relpath(p, d)
        if rel == "progress.json":
            body, raw = _json(p, "progress")
            try:
                doc_rows.check("progress", sid, body, tmp_root=sw.tmp_root)
            except Refused as e:
                raise _fault("local-malformed (progress)", detail="%s: %s" % (p, e))
            sw.files["progress:%d" % len(sw.files)] = _sha(raw)
            sw.add("doc", {"owner": OWNER, "kind": "progress", "id": sid}, {"rev": 0, "body": _jd(body)})
        elif os.path.dirname(p) == unw:
            name = os.path.basename(p)
            text = _cut_sealed(sw, _text(p, "unwritten"), "unwritten")      # build8 judge B2
            kind = "requirement" if name.startswith("requirement") else "failed"
            if kind == "failed":
                sw.hist["unwritten-unclassed"] += 1
            sw.add("owed", {"id": "%s/unwritten/%s" % (sid, name)},
                   {"kind": kind, "text": text, "opened": _iso(os.stat(p).st_mtime)})
        else:
            sw.left["speaker"] += 1


def _rows(sw, sid, d):
    if not os.path.isdir(d):
        return
    for p in _walk(d, sw, "rows"):
        name = os.path.relpath(p, d)
        if not name.endswith(".json") or os.sep in name:
            sw.left["rows-other"] += 1
            continue
        body, raw = _json(p, "rows")
        sw.files["rows:%d" % len(sw.files)] = _sha(raw)
        sw.add("doc", {"owner": OWNER, "kind": "rows", "id": "%s/%s" % (sid, name)}, {"rev": 0, "body": _jd(body)})
        sw._rowfiles = getattr(sw, "_rowfiles", []) + [(sid, name, os.path.realpath(p))]


def _lines(sw, sid, d):
    if not os.path.isdir(d):
        return
    if os.path.islink(d):
        sw.left["unclassed"] += 1                                       # build8 verify: never read through a link
        return
    dirs = []
    for line in sorted(_listdir(d, "line-local")):
        ld = os.path.join(d, line)
        if os.path.islink(ld):
            sw.left["unclassed"] += 1
            continue
        if not os.path.isdir(ld):
            sw.left["admin" if ASIDE in line else "lines-other"] += 1
            continue
        for n in sorted(_listdir(ld, "line-local")):
            nd = os.path.join(ld, n)
            if os.path.islink(nd):
                sw.left["unclassed"] += 1
            elif not os.path.isdir(nd):
                sw.left["admin" if ASIDE in n else "lines-other"] += 1
            elif n == "held":
                sw.left["held"] += sum(1 for _ in _walk(nd))
            elif n.startswith("drawn-"):
                sw.left["drawn"] += sum(1 for _ in _walk(nd))
            else:
                for f in sorted(_listdir(nd, "line-local")):
                    p = os.path.join(nd, f)
                    if os.path.islink(p) and f in ("lead.json", "place.json", "draws"):
                        sw.left["unclassed"] += 1                       # build8 verify: never read through a link
                    elif f in ("lead.json", "place.json"):
                        body, raw = _json(p, "line-local")
                        sw.files["line-local:%d" % len(sw.files)] = _sha(raw)
                        sw.add("doc", {"owner": OWNER, "kind": "line-local",
                                       "id": "%s/%s/%s/%s" % (sid, line, n, f[:-5])}, {"rev": 0, "body": _jd(body)})
                    elif f == "draws" and os.path.isdir(p):
                        dirs.append(p)
                        sw.left["draws-files"] += 0
                    elif os.path.isdir(p):
                        sw.left["lines-other"] += sum(1 for _ in _walk(p))
                    else:
                        sw.left["admin" if ASIDE in f else "lines-other"] += 1
    try:
        cands, left_out = turns.read_candidates(dirs)
    except Refused as e:
        raise _fault("local-malformed (draws)", detail=str(e))
    sw.cands.extend(cands)
    for k, v in left_out.items():
        sw.turns_left[k] = sw.turns_left.get(k, 0) + v
    sw.left.pop("draws-files", None)


# ---------------------------------------------------------------- past rounds (§5)

def _kind_word(stem):
    w = stem.split("-", 1)[0]
    return w if re.fullmatch(r"[a-z]+", w) else "other"


def _class(kind):
    return "aporia" if kind == "aporia" else ("prediction" if kind in ("review", "office", "other", "question")
                                              else "act")


def _history(sw, scr, jobs, graph_bytes):
    seals = {}                  # real path -> seal record
    by_id = {}
    bad_path = unpaired = moved = 0
    gone_replies = {}           # real path -> job id
    for sid, d in scr.items():
        sd = os.path.join(d, "sealed")
        for p in _walk(sd, sw, "sealed") if os.path.isdir(sd) else []:
            stem = os.path.splitext(os.path.basename(p))[0]
            raw = _text(p, "sealed")
            rec = {"id": "%s-%s" % (sid, stem), "body": raw, "sitting": sid, "by": "speaker", "kind": _kind_word(stem),
                   "sealed_at": _iso(os.stat(p).st_mtime), "stem": stem}
            seals[os.path.realpath(p)] = rec
            by_id[rec["id"]] = rec
    seal_jobs, grades = [], []
    for j in jobs:
        if j.get("state") != "done" or j.get("kind") not in ("seal", "grade"):
            continue
        sid = j.get("sitting")
        if sid not in scr:
            sw.left["jobs-of-gone-sitting"] += 1
            continue
        (seal_jobs if j["kind"] == "seal" else grades).append(j)
    for j in sorted(seal_jobs, key=lambda j: str(j.get("id"))):
        root = scr[j["sitting"]]
        res = j.get("result") or {}
        p = _under(root, res.get("reply"))
        if p is None:
            bad_path += 1
            continue
        q = (j.get("inputs") or {}).get("question")
        qstem = os.path.splitext(os.path.basename(q))[0] if isinstance(q, str) else None
        if not os.path.isfile(p):
            gone_replies[p] = j["id"]
            continue
        raw = _text(p, "sealed")
        if not isinstance(res.get("fingerprint"), str):
            sw.hist["seal-unfingerprinted"] += 1            # build8 judge N2: passed unchecked, counted
        elif res["fingerprint"] != _sha(_read(p, "sealed")):
            moved += 1
            continue
        rec = {"id": j["id"], "body": raw, "sitting": j["sitting"], "by": "clean-reader", "kind": "question",
               "sealed_at": j.get("updated") or j.get("created") or "", "stem": qstem}
        seals[p] = rec
        by_id[rec["id"]] = rec
    if bad_path:
        raise _fault("history-path", bad_path)
    if moved:
        raise _fault("seal-moved", moved)
    # answers
    answers = {}                # real path -> {sitting, stem, text, at}
    for sid, d in scr.items():
        ad = os.path.join(d, "answers")
        for p in _walk(ad, sw, "answers") if os.path.isdir(ad) else []:
            answers[os.path.realpath(p)] = {"sitting": sid, "stem": os.path.splitext(os.path.basename(p))[0],
                                            "text": _text(p, "answers"), "at": _iso(os.stat(p).st_mtime),
                                            "path": os.path.realpath(p)}
    # grades
    gl = []
    for j in sorted(grades, key=lambda j: (str(j.get("created") or ""), str(j.get("id")))):
        root = scr[j["sitting"]]
        inp = j.get("inputs") or {}
        sp, ap = _under(root, inp.get("sealed")), _under(root, inp.get("answer"))
        reply = (j.get("result") or {}).get("reply")
        if sp is None or ap is None:
            bad_path += 1
            continue
        if ap not in answers:
            unpaired += 1                                   # a grade whose answer file is gone
            continue
        seal = seals.get(sp)
        if seal is None and os.path.exists(sp):
            unpaired += 1                                   # names a file that is no seal
            continue
        words = ""                                          # build8 judge R2: as continuity._grades reads it
        if isinstance(reply, str) and os.path.isabs(reply):
            rp = _under(root, reply)
            if rp is not None and os.path.isfile(rp):
                words = _text(rp, "answers")
        elif isinstance(reply, str):
            words = reply                                   # the reply's own words where it names no file
        gl.append({"job": j, "seal": seal, "answer": ap, "grade": continuity.grade_of(words),
                   "pruned": seal is None, "sealed_path": sp})
    if bad_path:
        raise _fault("history-path", bad_path)
    graded_paths = {g["sealed_path"] for g in gl}
    for p in gone_replies:
        if p not in graded_paths:
            unpaired += 1                                   # a done seal job whose reply is gone, no grade names it
    # an answer's seal by name
    owner = {}
    for ap, a in answers.items():
        for rec in by_id.values():
            if rec["sitting"] == a["sitting"] and rec["stem"] == a["stem"]:
                owner[ap] = rec
                break
    graded_answers = {g["answer"] for g in gl}
    for ap in answers:
        if ap not in owner and ap not in graded_answers:
            unpaired += 1
    if unpaired:
        raise _fault("history-unpaired", unpaired)
    _put_history(sw, by_id, answers, owner, gl, scr, graph_bytes)


def _note(scr, sid, seal_id):
    p = os.path.join(scr[sid], "predictions", seal_id + ".txt")
    return p if os.path.isfile(p) else None


def _put_history(sw, by_id, answers, owner, gl, scr, graph_bytes):
    opened = {}                 # seal id -> (answer path, at)
    for ap, rec in owner.items():
        opened[rec["id"]] = (ap, answers[ap]["at"])
    for g in gl:
        if g["seal"] is not None:
            at = g["job"].get("updated") or ""
            ap0, at0 = opened.get(g["seal"]["id"], (g["answer"], answers[g["answer"]]["at"]))
            if continuity.when(at) and continuity.when(at0) and continuity.when(at) < continuity.when(at0):
                at0 = at
            opened[g["seal"]["id"]] = (ap0, at0)
    for sid_ in sorted(by_id):
        rec = by_id[sid_]
        op = opened.get(sid_)
        sw.hist["seals-" + _class(rec["kind"])] += 1
        sw.hist["opened" if op else "unanswered"] += 1
        sw.add("seal", {"id": sid_}, {"body": rec["body"],
                                       "sha256": _sha(rec["body"]), "sealed_at": rec["sealed_at"] or "",
                                       "answer": answers[op[0]]["text"] if op else None,
                                       "opened_at": op[1] if op else None})
    cases = {}
    for ap in sorted(answers):
        a = answers[ap]
        cid = "%s-%s" % (a["sitting"], a["stem"])
        first = owner.get(ap)
        mine = [g for g in gl if g["answer"] == ap]
        if not first and mine and mine[0]["seal"] is not None:
            first = mine[0]["seal"]
        cases[ap] = cid
        sw.add("case", {"owner": OWNER, "id": cid}, {"source": "import", "voice": "unmarked", "said_at": a["at"],
                                                    "seal": first["id"] if first else None, "state": "open"})
        if not mine:
            sw.hist["answered-ungraded"] += 1
        if first is None:                                   # build8 judge R1: no seal row holds this answer
            sw.hist["answers-apart"] += 1
            sw.add("doc", {"owner": OWNER, "kind": "answer", "id": "%s/%s" % (a["sitting"], a["stem"])},
                   {"rev": 0, "body": _jd(a["text"])})
    pid = 0
    noted = set()
    draws = collections.Counter()
    for g in gl:
        pid += 1
        seal = g["seal"]
        cid = cases[g["answer"]]
        sid = seal["id"] if seal else None
        direction = None
        if seal is not None:
            np_ = _note(scr, seal["sitting"], seal["id"])
            if np_:
                noted.add(np_)
                direction = _direction(_text(np_, "predictions"))
        if g["grade"] is None:
            sw.hist["grade-unread"] += 1                    # build8 judge R2: never counted graded
        if g["pruned"]:
            sw.hist["pruned"] += 1
        elif g["grade"] is not None:
            sw.hist["graded"] += 1
        sw.add("prediction", {"id": pid}, _pred(cid, sid, g["job"]["id"], draws[cid], g["grade"], direction,
                                               seal["by"] if seal else "unknown", seal["kind"] if seal else "unknown"))
        draws[cid] += 1
    graded_seals = {g["seal"]["id"] for g in gl if g["seal"] is not None}
    for sid, d in sorted(scr.items()):
        pd = os.path.join(d, "predictions")
        for p in _walk(pd, sw, "predictions") if os.path.isdir(pd) else []:
            stem = os.path.splitext(os.path.basename(p))[0]
            text = _text(p, "predictions")
            if p not in noted and stem in by_id and stem not in graded_seals:
                m = _form(text)
                seal = by_id[stem]
                op = opened.get(stem)
                if m and op:
                    pid += 1
                    cid = cases[op[0]]
                    sw.hist["graded-no-job"] += 1
                    sw.add("prediction", {"id": pid}, _pred(cid, stem, None, draws[cid], m["grade"],
                                                           m["direction"], seal["by"], seal["kind"]))
                    draws[cid] += 1
            if stem in by_id and opened.get(stem) is None:
                sw.left["notes-of-unopened"] += 1               # build8 judge R6: a standing seal's note, not copied
                continue
            if stem not in by_id:
                sw.hist["notes-pruned"] += 1                    # build8 judge R6: its seal is gone; copied, cut
            if graph_bytes is not None and stem.encode("utf-8") not in graph_bytes:
                seal = by_id.get(stem)
                cut = _cut_sealed(sw, text, "predictions", seal["body"] if seal else None)   # build8 judge B2
                sw.add("owed", {"id": "%s/predictions/%s" % (sid, stem)},
                       {"kind": "failed", "text": cut, "opened": _iso(os.stat(p).st_mtime)})
    # intents: rows files no done record/place job names (R7)
    landed = set()
    for c in sw.boards.values():
        for j in c["jobs"].values():
            if isinstance(j, dict) and j.get("kind") in ("record", "place") and j.get("state") == "done":
                r = (j.get("inputs") or {}).get("rows")
                if isinstance(r, str) and j.get("sitting") in scr:
                    u = _under(scr[j["sitting"]], r)
                    if u:
                        landed.add(u)
    for sid, name, real in getattr(sw, "_rowfiles", []):
        if real in landed:
            sw.hist["landed"] += 1
            continue
        iid = "i" + _sha("%s/%s" % (sid, name))[:12]
        what = " ".join(("land rows %s/%s" % (sid, name)).split())[:doc_rows.WHAT_MAX]
        sw.add("intent", {"id": iid}, {"session": "import:%s" % sid, "what": what, "done_seq": None})


def _cut_sealed(sw, text, cls, seal_body=None):
    """build8 judge B2: a note's text before its sealed part, found as the standing gate finds the mark (folded:
    case, spacing, format characters; hypo/views.py); a cut that still holds the mark, or the fold of its seal's
    body, refuses `local-malformed (<cls>)`. Never the exact bytes alone."""
    cut = text
    if hviews.marked(text):
        cut = text[:hviews._cut_at(text)].rstrip()
        sw.hist["sealed-cut"] += 1
    if hviews.marked(cut):
        raise _fault("local-malformed (%s)" % cls, detail="the sealed mark survives the cut")
    if isinstance(seal_body, str):
        fb = hviews.fold(seal_body)
        if fb and fb in hviews.fold(cut):
            raise _fault("local-malformed (%s)" % cls, detail="a note holds its seal's body")
    return cut


def _form(text):
    m = hpred.FORM.fullmatch(hpred.fold(_cut_plain(text)).rstrip(" .;"))
    if not m or m["grade"] not in GRADE_OK:
        return None
    return {"grade": m["grade"], "direction": m["direction"] if m["direction"] in hpred.DIRECTIONS else None}


def _cut_plain(text):
    return text[:hviews._cut_at(text)] if hviews.marked(text) else text


def _direction(text):
    m = _form(text)
    return m["direction"] if m else None


def _pred(cid, seal, grader, draw, grade, direction, by, kind):
    vok, rok = GRADE_OK.get(grade, (None, None))
    return {"owner": OWNER, "case": cid, "target": "user", "seal": seal, "grader": grader, "draw": draw,
            "verdict_ok": vok, "reason_ok": rok, "direction": direction,
            "class": grade if grade in FAILED else None,
            "context": _jd({"by": by, "kind": kind, "source": "import", "grade": grade})}


# ---------------------------------------------------------------- inside the attempt

def apply_into(t: core.Txn, sw: Sweep, guard) -> None:
    """R3: no row of a key this layer writes may stand; then every row inserted, seals before what names them; then
    the blind draws (turns.apply_into). Raises Refused `local-in-use: N` before any put."""
    used = sum(1 for tbl, key, _ in sw.rows if t.row(tbl, key) is not None)
    # build8 judge R5: the old loaders reassemble a swept project's board from every `job` row of it, and the
    # in-hand list from every `inhand` row: a row of either under another id would read `checked-differing` for good
    mine_jobs = {k["id"] for tbl, k, _ in sw.rows if tbl == "job"}
    for p in sorted(sw.boards):
        used += sum(1 for (jid,) in t.c.execute("SELECT id FROM job WHERE sitting=?", (p,)) if jid not in mine_jobs)
    if sw.inhand is not None:
        mine_ih = {k["id"] for tbl, k, _ in sw.rows if tbl == "inhand"}
        used += sum(1 for (iid,) in t.c.execute("SELECT id FROM inhand") if iid not in mine_ih)
    if used:
        raise Refused("local-in-use: %d" % used)
    order = {"seal": 0, "case": 1, "prediction": 2}
    for tbl, key, full in sorted(sw.rows, key=lambda r: order.get(r[0], -1)):
        vals = {k: v for k, v in full.items() if k not in key}
        if tbl in SEQ:
            vals["seq"] = t.seq
        t.put(tbl, key, vals)
    sw.redraw = len(turns.apply_into(t, sw.cands, t.actor.session, guard))
    if core._fault("import_after_local"):
        raise sqlite3.OperationalError("injected fault after the local rows")


# ---------------------------------------------------------------- equal after

def _digest_row(tbl, full) -> str:
    d = {c: full.get(c) for c in COLS[tbl]}
    if tbl == "seal":
        d["body"] = _sha(d["body"]) if isinstance(d["body"], str) else None
        d["answer"] = _sha(d["answer"]) if isinstance(d["answer"], str) else None
    return _sha(_jd(d))


def _turn_row(c) -> dict:
    return {"question_sha": c["question_sha"], "output_sha": c["output_sha"], "draw_index": c["index"],
            "meta": _jd(turns.meta_of(c)), "text": _sha(c["answer"])}


def expected(sw: Sweep) -> dict:
    """R1: per table, the digest of its rows and their count; the old loaders' shapes by hash. No id, no body."""
    per = collections.defaultdict(list)
    for tbl, _, full in sw.rows:
        per[tbl].append(_digest_row(tbl, full))
    out = {t: {"n": len(v), "sha256": _sha(_jd(sorted(v)))} for t, v in per.items()}
    tv = sorted(_sha(_jd(_turn_row(c))) for c in sw.cands)
    out["turn"] = {"n": len(tv), "sha256": _sha(_jd(tv))}
    out["boards"] = {p: _sha(_jd(c)) for p, c in sw.boards.items()}
    out["inhand"] = _sha(_jd(sw.inhand)) if sw.inhand is not None else None
    return out


def _store_rows(conn, tbl, seq):
    cur = conn.execute('SELECT * FROM "%s"' % tbl)
    cols = [d[0] for d in cur.description]
    for r in cur.fetchall():
        d = dict(zip(cols, r))
        if tbl in SEQ and d.get("seq") != seq:
            continue
        if tbl == "doc" and d.get("kind") not in DOC_KINDS:
            continue
        yield d


def actual(conn, seq, projects) -> dict:
    out = {}
    for tbl in COLS:
        v = sorted(_digest_row(tbl, d) for d in _store_rows(conn, tbl, seq))
        if v:
            out[tbl] = {"n": len(v), "sha256": _sha(_jd(v))}
    tv = []
    for qs, os_, di, meta in conn.execute("SELECT question_sha, output_sha, draw_index, meta FROM turn "
                                         "WHERE seq=? AND kind='answer'", (seq,)):
        m = json.loads(meta or "{}")
        if m.get("origin") != "imported":
            continue
        txt = conn.execute("SELECT body FROM turn_text WHERE sha=?", (os_,)).fetchone()
        tv.append(_sha(_jd({"question_sha": qs, "output_sha": os_, "draw_index": di, "meta": _jd(m),
                            "text": _sha(txt[0]) if txt else None})))
    out["turn"] = {"n": len(tv), "sha256": _sha(_jd(sorted(tv)))}
    out["boards"] = {p: _sha(_jd(board_rows.export(conn, p))) for p in projects}
    ih = inhand_rows.export(conn)
    if ih:
        try:
            ih = hinhand.checked(ih, "store:inhand")
        except hinhand.Refused:
            ih = {"unreadable": True}
    out["inhand"] = _sha(_jd(ih)) if ih else None
    return out


def compare(exp: dict, got: dict) -> dict:
    """Which tables differ: names and counts only."""
    differ = []
    for k in sorted(set(exp) | set(got)):
        e, g = exp.get(k), got.get(k)
        if k == "boards":
            if (e or {}) != (g or {}):
                differ.append(k)
        elif e != g and not (e in (None, {"n": 0, "sha256": _sha(_jd([]))}) and g in (None, {"n": 0, "sha256": _sha(_jd([]))})):
            differ.append(k)
    return {"ok": not differ, "differing": differ}


def summary(sw: Sweep) -> dict:
    """What stdout holds: counts per table (no count of the AI's turns, PRIMING §2 P4 F3), the left classes, the
    history's counts, `turns: ok`."""
    tables = dict(sorted(sw.tables.items()))
    left = {k: v for k, v in sorted(sw.left.items()) if v}
    return {"tables": tables, "left": left, "history": dict(sorted((k, v) for k, v in sw.hist.items() if v)),
            "turns": "ok"}
