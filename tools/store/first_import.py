"""`principal first-import` (item 43): the first import of the notebook into the store the chat's yes made.

The user's words: "the yes covers the first import too". One import, the first, into a store made from the chat and
still empty, run by the speaking session with no terminal; and the export and comparison S1 needs for it, in the same
command. Nothing else loosens: `import`, `import-turns`, `export`, `compare`, `backup`, `restore` and `settle
--record` stay the principal's own shell's (cli.terminal_only).

Guards (IMPORT-DESIGN §4): I1 the speaker only (`speaker_only`), I2 host (cli.confirmed_host), I3 first only and I4
empty and chat-made (`why_not_first`, run read-only before and again as the first statement of the attempt), I7 not
whole, I8 path, I9 side (`check_graph`). What is printed holds counts and class words, never an id or a value of the
graph (F2, F3); the full words go to `store/s1/report.json` (0600) only.
"""
from __future__ import annotations

import collections
import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import uuid

from . import core, journal, paths, transfer
from .roles import Actor, Refused, StoreFail

#: tables that may hold rows at the first import (F1); every other table of the store must be empty
ALLOWED = frozenset({"meta", "principal", "health_probe", "txn", "change", "session", "session_role", "epoch", "view",
                     "ledger", "subject", "log", "settling", "sample_watch", "projection", "intent", "job", "inhand",
                     "inbox"})
GRAPH_TAIL = os.path.join("first-import", "graph.json")
WORK_DIR = "first-import"
STANDINGS = ("derived", "postulate", "-")           # hypo/model.py STANDINGS, and "-" for none (transfer.counts)
FIELD_WORDS = frozenset(transfer.RAW_COLS + transfer.ENC_COLS + transfer.THESIS_COLS + transfer.EDGE_KEYS
                        + transfer.APP_COLS + transfer.LISTS)
FIXED_FIELDS = frozenset({"questions (ids)", "questions (order)"})
STATE_KEY = "first_import"


class Differing(Refused):
    """The import committed and the comparison found differences (exit 4, the summary printed)."""

    def __init__(self, msg, reply):
        super().__init__(msg)
        self.reply = reply


# ---------------------------------------------------------------- files under store/s1

def s1_dir(home=None):
    return os.path.join(paths.store_dir(home), "s1")


def report_path(home=None):
    return os.path.join(s1_dir(home), "report.json")


def imported_path(home=None):
    return os.path.join(s1_dir(home), "imported.json")


def export_path(home=None):
    return os.path.join(s1_dir(home), "export.json")


def read_report(home=None):
    try:
        with open(report_path(home), encoding="utf-8") as fh:
            r = json.load(fh)
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) else None


def _write0600(path, data: bytes):
    tmp = "%s.%d.tmp" % (path, os.getpid())                       # R1: never another run's temp file
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def write_report(rep: dict, home=None):
    d = s1_dir(home)
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    _write0600(report_path(home), (json.dumps(rep, sort_keys=True, default=str) + "\n").encode("utf-8"))


# ---------------------------------------------------------------- I1: the speaker only

def speaker_only(env=None, home=None) -> dict:
    """I1 (F5): the call record of this call, minted for a `first-import` command, of a main thread (no agent_id)
    that is this plugin's interviewer or has taken the role `sitting`; else Refused. Returns the record."""
    env = os.environ if env is None else env
    call = env.get("PRINCIPAL_CALL")
    if not call:
        raise Refused("first-import is the speaking session's, through the store hook; no call record (no hook)")
    try:
        rec = journal.find_call(call, home)
    except (OSError, ValueError) as e:
        raise Refused("first-import: the call record cannot be read (%s)" % type(e).__name__)
    if not rec:
        raise Refused("first-import: the call record is not found")
    if rec.get("agent_id"):
        raise Refused("first-import is the speaking session's alone, never a helper's")
    if "first-import" not in str(rec.get("command") or ""):
        raise Refused("first-import: the call record was not minted for a first-import command")
    if rec.get("kind") == "sitting":
        return rec
    if rec.get("kind"):
        raise Refused("first-import is the speaking session's alone, not kind %s's" % rec.get("kind"))
    if _interviewer(rec.get("agent_type"), env):
        return rec
    raise Refused("first-import is the speaking session's alone: a main session with no role and no speaker's "
                  "agent type is refused")


def _interviewer(agent_type, env) -> bool:
    if not isinstance(agent_type, str) or not agent_type:
        return False
    from . import hook
    K = hook.kinds_mod()
    try:
        plugin = K.plugin_name()
    except Exception:  # noqa: BLE001 - no manifest: only a prefixed name is read
        plugin = ""
    try:
        return K.kind_of(agent_type, ("interviewer",), plugin, os.getcwd(), env) == "interviewer"
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- I7, I8, I9: the graph file

def check_path(graph, work=None):
    """I8 (B2.2, R4): the graph file stands under `first-import/`, never the opening's own G; `--work` is the real
    directory of the graph file or lies inside it; neither is a symlink, and both are read through `realpath`, so
    the removal never follows a link out. Returns the real (graph, work)."""
    for p in (graph, work):
        if p is not None and os.path.islink(os.path.normpath(os.path.abspath(p))):
            raise Refused("first-import: --graph and --work may not be symlinks")
    g = os.path.realpath(graph)
    if not g.endswith(os.sep + GRAPH_TAIL):
        raise Refused("first-import: --graph must be the import's own file, .../first-import/graph.json")
    if work is None:
        return g, None
    w = os.path.realpath(work)
    top = os.path.dirname(g)
    if w != top and not w.startswith(top + os.sep):
        raise Refused("first-import: --work must be the graph file's own directory or lie inside it")
    return g, w


def notebook_ai(env=None, cwd=None) -> tuple:
    """B1 (a), R6: the AI's own record as the nearest `.principal/notebook.json` names it under `ai_root`, read
    as the gates read it (hooks/kinds.py `_ai_entries`). Returns (the real path of that file or None, the number
    of entries); raises ValueError where the file or the key cannot be read."""
    from . import hook
    env = os.environ if env is None else env
    cwd = os.getcwd() if cwd is None else cwd
    K = hook.kinds_mod()
    path = None
    for root in K.places(cwd, env):
        p = os.path.join(root, K.NOTEBOOK)
        if os.path.lexists(p):
            path = os.path.realpath(p)
            break
    return path, len(K._ai_entries(cwd, env))


def ai_side(env=None, cwd=None):
    """`init-check`'s `ai_side`: the count of the AI's own tabs the notebook file lists; None where it cannot be
    read. Read-only."""
    try:
        return notebook_ai(env, cwd)[1]
    except (OSError, ValueError):
        return None


def check_ai(ai_root=None, env=None, cwd=None) -> None:
    """I9 (B3, B1 (a), R6): refused where the notebook file lists any tab of the AI's own record, or cannot be
    read; `--ai-root`, where given, must be that same file (its real path)."""
    try:
        path, n = notebook_ai(env, cwd)
    except (OSError, ValueError) as e:
        raise Refused("first-import: ai-side: the notebook file cannot be read (%s)" % type(e).__name__)
    if ai_root is not None and (path is None or os.path.realpath(ai_root) != path):
        raise Refused("first-import: ai-side: --ai-root is not the project's own .principal/notebook.json")
    if n:
        raise Refused("first-import: ai-side: the AI's own record has %d tab(s); a fetch of them from the chat is "
                      "not built, and a terminal import cannot add them to a store that is not empty; nothing "
                      "written" % n)


def check_graph(G) -> dict:
    """I7 (B1): refused where G is not whole. (I9 is `check_ai`, before the graph is read.)"""
    if not isinstance(G, dict) or not isinstance(G.get("questions"), list):
        raise Refused("first-import: not-whole: the graph file holds no questions list")
    unread = G.get("unread") or []
    if "scope" in G:
        raise Refused("first-import: not-whole: the graph was read with a scope")
    if unread:
        raise Refused("first-import: not-whole: the graph was not read whole: %d tab(s) the document lists were "
                      "not read" % (len(unread) if isinstance(unread, list) else 1))
    read = {q.get("tab") for q in G["questions"] if isinstance(q, dict) and isinstance(q.get("tab"), str)}
    return {"tabs_read": len(read)}


# ---------------------------------------------------------------- I3, I4: first, empty, chat-made

def why_not_first(c, own_seq=None, st=None) -> str | None:
    """None where the store may take its first import; else the reason (I3, I4, F1, F9). Reads only."""
    meta = dict(c.execute("SELECT k, v FROM meta").fetchall())
    if meta.get("init_mode") != "chat":
        return "the store was not made from the chat (init_mode %s)" % meta.get("init_mode")
    if meta.get("host") != socket.gethostname():
        return "the store was made on another host"
    if st and st.get(STATE_KEY):
        return "a first import is recorded in state.json (seq %s)" % (st[STATE_KEY] or {}).get("seq")
    r = c.execute("SELECT seq FROM txn WHERE kind='import' AND seq<>? LIMIT 1", (-1 if own_seq is None else own_seq,)
                  ).fetchone()
    if r:
        return "an import stands at seq %s" % r[0]
    for (tbl,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        if tbl in ALLOWED:
            continue
        if c.execute('SELECT 1 FROM "%s" LIMIT 1' % tbl).fetchone():
            return "the store is not empty: rows in %s" % tbl
    return None


def state(home=None, env=None, cwd=None) -> dict:
    """`init-check`'s `first_import` (B4.1, F6): offered | not-covered | committed-unchecked | checked-ok |
    checked-differing. `offered` only where the notebook file lists no tab of the AI's own record (B1 (a)): else
    `not-covered`, why `ai-side: ...`, so nothing is fetched. Read-only."""
    st = core.read_state(home) or {}
    try:
        c = core.open_store(home, "ro")
    except StoreFail as e:
        return {"state": "not-covered", "seq": None, "why": str(e)}
    try:
        rep = read_report(home) or {}
        cid = rep.get("client_id")
        mine = c.execute("SELECT seq FROM txn WHERE kind='import' AND client_id=?", (cid,)).fetchone() if cid else None
        if mine:
            cmp_ = rep.get("compare")
            if not isinstance(cmp_, dict):
                if not os.path.exists(imported_path(home)):      # N8: the imported bytes are gone
                    return {"state": "committed-unchecked", "seq": mine[0], "why": "the import committed; its check "
                            "did not finish and the imported bytes are gone: the check is the terminal's "
                            "(`export`, `compare`)"}
                return {"state": "committed-unchecked", "seq": mine[0], "why": "the import committed; its check did "
                        "not finish; `first-import` run again finishes it"}
            if cmp_.get("ok"):
                return {"state": "checked-ok", "seq": mine[0], "why": "imported and compared: 0 differing"}
            return {"state": "checked-differing", "seq": mine[0],
                    "why": "imported; the comparison found %s differing field(s)" % cmp_.get("differing")}
        why = why_not_first(c, None, st)
    except sqlite3.Error as e:
        return {"state": "not-covered", "seq": None, "why": "store unreadable: %s" % e}
    finally:
        c.close()
    if why:
        return {"state": "not-covered", "seq": None, "why": why}
    n = ai_side(env, cwd)
    if n is None:
        return {"state": "not-covered", "seq": None, "ai_side": None,
                "why": "ai-side: the notebook file cannot be read; nothing is fetched"}
    if n:
        return {"state": "not-covered", "seq": None, "ai_side": n,
                "why": "ai-side: %d tab(s) of the AI's own record, which have no fetch from the chat yet; nothing "
                       "is fetched and the store stays empty" % n}
    return {"state": "offered", "seq": None, "ai_side": 0, "why": "a chat-made, empty store on this host"}


# ---------------------------------------------------------------- what is printed

def _field_ok(path: str) -> bool:
    if path in FIXED_FIELDS:
        return True
    p = path[:-len(" (length)")] if path.endswith(" (length)") else path
    return bool(p) and all(part in FIELD_WORDS for part in p.split("."))


def safe_compare(res: dict) -> dict:
    """F3: compare's result with field paths only of transfer.py's vocabulary; every other under `other`."""
    fields, other = {}, 0
    for k, v in (res.get("fields") or {}).items():
        if _field_ok(k):
            fields[k] = v
        else:
            other += v
    if other:
        fields["other"] = other
    return {"ok": res.get("ok"), "compared": res.get("compared"), "differing": res.get("differing"),
            "missing": res.get("missing"), "counts_equal": res.get("counts_equal"), "fields": fields}


def store_counts(home=None) -> dict:
    """Counts from the store itself (B3.4, F3): per table, per side, per edge kind, applications by a fixed set."""
    c = core.open_store(home, "ro")
    try:
        sides = {s: 0 for s in ("user", "ai", "tradition")}
        for s, n in c.execute("SELECT side, count(*) FROM node GROUP BY side"):
            sides[s if s in sides else "other"] = sides.get(s if s in sides else "other", 0) + n
        edges = {k: 0 for k, _ in transfer.EDGE_KINDS}
        for k, n in c.execute("SELECT kind, count(*) FROM edge GROUP BY kind"):
            edges[k if k in edges else "other"] = edges.get(k if k in edges else "other", 0) + n
        apps = {s: 0 for s in STANDINGS}
        for s, n in c.execute("SELECT standing, count(*) FROM application GROUP BY standing"):
            w = transfer.dec(s) if s is not None else "-"
            w = w if w in apps else "other"
            apps[w] = apps.get(w, 0) + n
        tables = {t: c.execute('SELECT count(*) FROM "%s"' % t).fetchone()[0]
                  for t in ("node", "thesis", "edge", "application", "item", "project", "doc")}
        loose = c.execute("SELECT count(*) FROM node WHERE loose=1").fetchone()[0]
    finally:
        c.close()
    return {"tables": tables, "sides": sides, "edges": edges, "applications_by_standing": apps, "loose": loose}


# ---------------------------------------------------------------- faults

def classify(msg: str) -> str:
    m = msg or ""
    if "not-whole" in m:
        return "not-whole"
    if "ai-side" in m:
        return "ai-side"
    if "twice in the file" in m:
        return "duplicate-ids"
    if "FOREIGN KEY" in m or "no such node" in m:
        return "edge-to-unknown-node"
    if "in use in this store" in m or "ids in use" in m:
        return "id-in-use"
    if "not the first" in m:
        return "not-first"
    if "injected" in m or "OperationalError" in m:
        return "store-fault"
    return "refused"


def fault_counts(G) -> dict:
    """Counts for a refusal's class (F2), from the graph file: never an id."""
    Q = [q for q in (G.get("questions") or []) if isinstance(q, dict)]
    ids = [q.get("id") for q in Q]
    dup = sum(1 for _, n in collections.Counter(ids).items() if n > 1)
    known = set(ids)
    unknown = 0
    for q in Q:
        for t in q.get("theses") or []:
            if not isinstance(t, dict):
                continue
            for _, key in transfer.EDGE_KINDS:
                for e in t.get(key) or []:
                    if isinstance(e, dict) and e.get("to") not in known:
                        unknown += 1
    return {"duplicate-ids": dup, "edge-to-unknown-node": unknown}


def _set_cause(aid, word, home=None):
    j = journal.journal(home)
    i, line = j.find(aid)
    if line is not None:
        j.set(i, cause=word)
    return line


def _withdraw_earlier(actor, home=None) -> int:
    """F7: earlier import lines refused, failed or left open by a run killed before its commit, writer dead, no
    txn: withdrawn as the importer, which removes their payload files (a whole copy of the graph each). Called only
    where no import txn stands (why_not_first), so no line withdrawn here has landed."""
    n = 0
    for r in journal.lines(open_only=True, home=home):
        if r.get("kind") != "import" or r.get("state") not in ("refused", "failed", "open") or journal.alive(r):
            continue
        try:
            core.withdraw(r.get("id"), "first-import run again", actor, home=home)
            n += 1
        except (Refused, StoreFail):
            pass
    return n


def _remove(graph, work) -> dict:
    """B2.4: the graph file and the work directory go on every exit after the attempt was made."""
    why = []
    for p in (graph, work):
        if not p:
            continue
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            elif os.path.lexists(p):
                os.unlink(p)
        except OSError as e:
            why.append("%s: %s" % (os.path.basename(p), e.strerror or type(e).__name__))
    return {"removed": not why, **({"why": "; ".join(why)} if why else {})}


# ---------------------------------------------------------------- the check (export, compare)

def _check(rep: dict, home=None) -> dict:
    try:
        exp = transfer.export_graph(export_path(home), home=home)
        res = transfer.compare(imported_path(home), export_path(home))
    except (OSError, ValueError, sqlite3.Error, StoreFail) as e:
        rep["check_fault"] = "%s: %s" % (type(e).__name__, e)
        write_report(rep, home)
        if not os.path.exists(imported_path(home)):              # N8
            raise StoreFail("first-import: committed at seq %s; the imported bytes are gone, so the check is the "
                            "terminal's (`principal export`, `principal compare`)" % rep.get("seq"))
        raise StoreFail("first-import: committed at seq %s; the check did not finish (%s); `principal init-check` "
                        "reads committed-unchecked, and first-import run again finishes it" % (rep.get("seq"),
                                                                                              type(e).__name__))
    rep["compare"] = res
    rep["export_sha256"] = exp.get("sha256")
    if res.get("ok"):
        for p in (export_path(home), imported_path(home)):
            core._rm(p)
        rep["kept"] = False
    else:
        rep["kept"] = True
    rep.pop("check_fault", None)
    write_report(rep, home)
    return safe_compare(res)


def _reply(rep, cmp_, removal, home=None, **kw) -> dict:
    out = {"ok": bool(cmp_.get("ok")), "seq": rep.get("seq"), "graph_sha256": rep.get("graph_sha256"),
           "tabs_read": rep.get("tabs_read"), **store_counts(home), "compare": cmp_, **removal, **kw}
    if not cmp_.get("ok"):
        out["kept"] = "the export and the imported bytes stay under the store for your terminal"
    return out


# ---------------------------------------------------------------- the command

@contextlib.contextmanager
def _lock(home=None):
    """R1: one first-import at a time: an exclusive, non-blocking flock on `store/s1/lock` held for the whole
    command; a second run is refused (exit 4) before it reads or writes any file under `store/s1`."""
    d = s1_dir(home)
    os.makedirs(d, mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(d, "lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("first-import: another first-import is running; nothing done")
        yield
    finally:
        os.close(fd)


def first_import(graph, ai_root=None, work=None, env=None, home=None, cwd=None) -> dict:
    env = os.environ if env is None else env
    rec = speaker_only(env, home)                                 # I1
    graph, work = check_path(graph, work)                         # I8, R4: real paths
    with _lock(home):                                             # R1: a refused second run removes nothing
        try:
            return _first_import(rec, graph, ai_root, work, env, home, cwd)
        finally:
            _remove(graph, work)                                  # R3: every exit after I1 and I8 removes the copy


def _malformed(e):
    return Refused("first-import malformed (%s); nothing imported; `principal init-check` says what stands"
                   % type(e).__name__)


def _first_import(rec, graph, ai_root, work, env, home, cwd) -> dict:
    actor = Actor(kind="import", session=rec.get("session") or "unknown", call=env.get("PRINCIPAL_CALL"),
                  agent_id=None, terminal=False)
    st = core.read_state(home) or {}
    rep = read_report(home) or {}
    c = core.open_store(home, "ro")
    try:
        cid = rep.get("client_id")
        mine = c.execute("SELECT seq FROM txn WHERE kind='import' AND client_id=?", (cid,)).fetchone() if cid else None
        why = None if mine else why_not_first(c, None, st)
    finally:
        c.close()
    if mine:                                                      # B4.2: resumable for its check only
        if isinstance(rep.get("compare"), dict):
            raise Refused("first-import: not the first: the first import is made and checked (seq %s)" % mine[0])
        rep["seq"] = mine[0]
        _strike(cid, mine[0], home)
        _ensure_state(rep, mine[0], home)                         # F9 also where the run died before recording it
        try:
            cmp_ = _check(rep, home)
        finally:
            removal = _remove(graph, work)
        return _finish(rep, cmp_, removal, home, resumed=True)
    if why:
        raise Refused("first-import: not the first: %s" % why)
    check_ai(ai_root, env, cwd)                                   # I9, B1 (a), R6: before the graph is read
    try:
        with open(graph, "rb") as fh:                             # F8: read once
            payload = fh.read()
        G = json.loads(payload)
    except RecursionError as e:                                   # R5
        raise _malformed(e)
    except (OSError, ValueError) as e:
        raise Refused("first-import: not-whole: the graph file cannot be read as JSON (%s)" % type(e).__name__)
    try:
        shape = check_graph(G)                                    # I7
    except StoreFail:
        raise
    except Exception as e:  # noqa: BLE001 - R5: a shape the checks did not foresee
        raise _malformed(e)
    _withdraw_earlier(actor, home)                                # F7
    aid = "a" + uuid.uuid4().hex[:12]
    sha = hashlib.sha256(payload).hexdigest()
    rep = {"client_id": aid, "graph_sha256": sha, "at": journal.now(), "tabs_read": shape["tabs_read"],
           "call": actor.call, "session": actor.session}
    write_report(rep, home)
    _write0600(imported_path(home), payload)

    def guard(t):
        w = why_not_first(t.c, t.seq, core.read_state(home) or {})
        if w:
            raise Refused("not the first: %s" % w)

    confirmed_late = False
    try:
        try:
            ack = transfer.import_graph(graph, ai_root=None, actor=actor, home=home, guard=guard, client_id=aid,
                                        payload=payload)
            seq = ack["seq"]
        except Refused as e:                                      # Refused is a StoreFail: caught first
            raise _fault(rep, aid, e, G, home, Refused)
        except StoreFail as e:
            seq = _late(aid, home)                                # B4.3
            if seq is None:
                raise _fault(rep, aid, e, G, home, StoreFail)
            confirmed_late = True
        except Exception as e:  # noqa: BLE001 - R5: malformed: the class word and the type name only
            raise _fault(rep, aid, e, G, home, Refused, word="malformed")
        rep["seq"] = seq
        write_report(rep, home)
        _ensure_state(rep, seq, home)                             # F9
        cmp_ = _check(rep, home)
    finally:
        removal = _remove(graph, work)
        rep["removal"] = removal
        try:
            write_report(rep, home)
        except OSError:
            pass
    return _finish(rep, cmp_, removal, home, confirmed_late=confirmed_late)


def _ensure_state(rep, seq, home=None):
    """F9: state.json records the first import, so a restore to a pre-import backup does not re-arm it. Run at the
    commit and again on a resume: a run killed between its commit and this write must not leave the key unset."""
    st = core.read_state(home) or {}
    if not st.get(STATE_KEY):
        core.merge_state({STATE_KEY: {"seq": seq, "at": journal.now(), "graph_sha256": rep.get("graph_sha256")}}, home)


def _finish(rep, cmp_, removal, home, **kw):
    out = _reply(rep, cmp_, removal, home, **kw)
    if not cmp_.get("ok"):
        raise Differing("first-import: committed at seq %s; the comparison found %s differing field(s)"
                        % (rep.get("seq"), cmp_.get("differing")), out)
    return out


def _strike(aid, seq, home=None):
    """A line left open or unconfirmed by a run killed after its commit: struck with its seq on the resume."""
    j = journal.journal(home)
    i, line = j.find(aid)
    if line is not None and line.get("state") not in journal.REUSABLE:
        j.set(i, state="struck", seq=seq, by="first-import found it landed", cause=None)
        core._rm(paths.payload_file(aid, home))


def _late(aid, home=None):
    """B4.3: a StoreFail whose line reads `unconfirmed`: the txn read by its client id; where it stands, the line is
    struck and its seq returned."""
    j = journal.journal(home)
    i, line = j.find(aid)
    if line is None or line.get("state") != "unconfirmed":
        return None
    c = core.open_store(home, "ro")
    try:
        r = c.execute("SELECT seq FROM txn WHERE client_id=? AND kind='import'", (aid,)).fetchone()
    finally:
        c.close()
    if not r:
        return None
    j.set(i, state="struck", seq=r[0], by="first-import confirmed it late", cause=None)
    core._rm(paths.payload_file(aid, home))
    return r[0]


def _fault(rep, aid, e, G, home, cls, word=None):
    """F2: the class word and counts only; the full words to the report; the journal line's cause the class."""
    word = word or classify(str(e))
    try:
        counts = fault_counts(G)
    except Exception:  # noqa: BLE001 - R5: a malformed graph gives no counts
        counts = {}
    rep["fault"] = {"class": word, "words": str(e)}
    write_report(rep, home)
    _set_cause(aid, word, home)
    tail = ""
    if word == "malformed":
        tail = " (%s)" % type(e).__name__
    elif word in counts:
        tail = ": %d" % counts[word]
    if word == "store-fault":
        cls = StoreFail
    return cls("first-import %s%s; nothing imported; `principal init-check` says what stands" % (word, tail))
