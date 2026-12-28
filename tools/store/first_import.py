"""`principal first-import` (item 43): the first import of the notebook into the store the chat's yes made.

The user's words: "the yes covers the first import too". One import, the first, into a store made from the chat and
still empty, run by the speaking session with no terminal; and the export and comparison S1 needs for it, in the same
command. Nothing else loosens: `import`, `import-turns`, `export`, `compare`, `backup`, `restore` and `settle
--record` stay the principal's own shell's (cli.terminal_only).

Guards (IMPORT-DESIGN §4): I1 the speaker only (`speaker_only`), I2 host (cli.confirmed_host), I3 first only and I4
empty and chat-made (`why_not_first`, run read-only before and again as the first statement of the attempt), I7 not
whole, I8 the jobs, I9 side. What is printed holds counts and class words, never an id or a value of the graph (F2,
F3); the full words go to `store/s1/report.json` (0600) only.

build7 (AIFETCH-DESIGN): the notebook, both sides, is read for this command alone by `copy` jobs of the board, each
run by an import fetcher (agents/import-fetcher.md) whose reads stay in its transcript. `--plan` cuts the opening's
tab list into those jobs; `--jobs` lifts each fetcher's reads in-process into `store/s1/fetch/<attempt>/`, builds the
graph there with page.py and read.py, imports it with the AI's tabs mapped from `.principal/notebook.json` (read
once), and on every exit removes that directory, the plan's files, the run's own payload and imported bytes where
nothing committed, and every import fetcher's transcript; `--clean` does that removal alone. I1 holds where the
store's hook mints no call record by a one-use permit the loaded bash gate writes for the interviewer's main thread
(`take_permit`); `state()` reads `offered` only where one of the two can be had (`record_source`).

Guard 1 (the switch): the import runs only while the notebook is frozen and still the record (`frozen_here`), on a plan
and a capture window made in that same freeze (`other-freeze`), and says in the store and the report which freeze it
was of, which state files it took (`carried`) and at which revisions it read its sources.
"""
from __future__ import annotations

import collections
import contextlib
import fcntl
import hashlib
import importlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import tempfile
import sys
import time
import unicodedata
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
TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TOOLS)
FETCH = "fetch"                  # store/s1/fetch/<attempt>: the import's own directory (build7 §2)
#: build8 judge B1: the page's state (`ordo/*`) and the open lines (`lines/*`) go in the same first import as the
#: notebook (item 44); build9 built their copy (the capture window, `s1page`), so the first import no longer waits.
#: No flag and no environment variable sets it; the two raises below stay, so a revert of this line alone stops
#: every import again.
PAGE_PART_BUILT = True
PERMITS = "permits"              # store/s1/permits: the bash gate's one-use permits (B1 (b2))
PERMIT_AGE = 30                  # seconds a permit stands
STALE = 3600                     # F4: the oldest copy job done no longer ago than this
JOB_TABS = 10                    # §4: tabs a copy job reads at most
COPY = "copy"                    # the board's kind of the import fetch
FETCHER = "import-fetcher"
PLAN_DIR = ("coordinator", "import-plan")
WRITERS = ("record", "place", "compare")                          # judge R1: the comparer holds `update`
ATTEMPT = re.compile(r"f[0-9a-f]{12}\Z")
#: a reply's first line: `tab list` (or `tab list:`) before the word, or the bare word alone, as many real
#: fetchers wrote it (build14)
REPLY_FIRST = re.compile(r"^(?:tab list:?[ \t]+)?(?:complete|saved|incomplete\b.*)$")
REPLY_LINE = re.compile(r"^\S+[ \t]+(?:\d+|-|none)[ \t]+(?:complete|saved|incomplete\b.*)$")
HANDBACK = "SubagentHandback"    # the harness's tool a helper delivers its report by


#: guard 1 (the switch): the import's refusals by the record's flag, each a class word
FREEZE_WORDS = ("not-frozen", "record-fault", "other-freeze", "swap-pending")
WINDOW_FREEZE = "page-freeze.json"      # store/s1/page-freeze.json: which freeze the capture window was opened in
ONE_TAKEN = ("inhand", "reach", "smoke")                          # state files of which one project's alone is taken
KEYED_BY_RUN = ("launches", "progress")                           # those keyed by session or sitting: every one taken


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
        permit = take_permit(env, home)                           # B1 (b2): the loaded bash gate's permit
        if permit:
            return permit
        raise Refused("first-import is the speaking session's: no call record (no hook) and no permit of the "
                      "bash gate for this session within %d s" % PERMIT_AGE)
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


def permits_dir(home=None):
    return os.path.join(s1_dir(home), PERMITS)


def take_permit(env=None, home=None, now=None) -> dict | None:
    """B1 (b2): the newest unused permit of this session (`CLAUDE_CODE_SESSION_ID`) not older than PERMIT_AGE
    seconds, which the bash gate wrote for the interviewer's main-thread `principal first-import` call; marked used
    (renamed `.used`) before it is returned, so it is taken once. None where there is none."""
    env = os.environ if env is None else env
    session = env.get("CLAUDE_CODE_SESSION_ID")
    if not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}", session):
        return None
    d = permits_dir(home)
    now = time.time() if now is None else now
    try:
        names = os.listdir(d)
    except OSError:
        return None
    best = None
    for name in names:
        if not (name.startswith(session + ".") and name.endswith(".json")):
            continue
        p = os.path.join(d, name)
        if os.path.islink(p):
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                rec = json.load(fh)
        except (OSError, ValueError):
            continue
        at = rec.get("at") if isinstance(rec, dict) else None
        if rec.get("session") != session or not isinstance(at, (int, float)) or not 0 <= now - at <= PERMIT_AGE:
            continue
        if best is None or at > best[1].get("at"):
            best = (p, rec)
    if best is None:
        return None
    try:
        os.replace(best[0], best[0][:-len(".json")] + ".used")    # once: a second taker finds it gone
    except OSError:
        return None
    rec = best[1]
    return {"session": session, "agent_id": None, "agent_type": rec.get("agent_type"), "kind": None,
            "command": rec.get("command"), "permit": True}


def record_source(root=ROOT) -> str | None:
    """B1 (a): how I1 can pass in this installation: `store-hook` where the plugin's hooks/hooks.json names the
    store's `principal hook pre`, `permit` where it names kind-bash-gate.py under Bash and that gate writes permits
    (PERMIT_VERSION); None where neither, and then nothing is offered."""
    try:
        with open(os.path.join(root, "hooks", "hooks.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        pre = cfg["hooks"]["PreToolUse"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    cmds = []
    for entry in pre if isinstance(pre, list) else []:
        if not isinstance(entry, dict):
            continue
        for h in entry.get("hooks") or []:
            if isinstance(h, dict) and isinstance(h.get("command"), str):
                cmds.append((str(entry.get("matcher") or ""), h["command"]))
    if any("principal" in c and " hook pre" in c for _, c in cmds):
        return "store-hook"
    gate = os.path.join(root, "hooks", "kind-bash-gate.py")
    if any("Bash" in m.split("|") and "kind-bash-gate.py" in c for m, c in cmds):
        try:
            with open(gate, encoding="utf-8") as fh:
                if "PERMIT_VERSION = " in fh.read():
                    return "permit"
        except OSError:
            return None
    return None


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


def check_graph(G) -> dict:
    """I7 (B1): refused where G is not whole (unread tabs, a scope)."""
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


def state(home=None, env=None, cwd=None, root=None) -> dict:
    """`init-check`'s `first_import` (B4.1, F6): offered | not-covered | committed-unchecked | checked-ok |
    checked-differing. `offered` only where the notebook file can be read (any count of the AI's tabs: build7) and
    I1 can pass here (`record_source`, B1 (a)): else `not-covered`, why `ai-side: ...` or `no-speaker-record: ...`,
    so nothing is fetched. Guard 1: only while the record is the files and frozen on this notebook, and no swap of
    the store is pending: else `not-covered`, why `not-frozen: ...`, `record-fault: ...` or `swap-pending: ...`; an
    import that committed is told as it stands, whatever the flag. Read-only. build10 B2: where PRINCIPAL_CONFIG_DIR
    is set and not honoured, `not-covered`, why `config: ...`, so the launch gate denies."""
    cenv = os.environ if env is None else env
    try:
        cfg = paths.confdir().config_dir(cenv)
    except ValueError as e:
        return {"state": "not-covered", "seq": None, "why": "config: %s" % e}
    # build10 J2: honoured, it must also be the home this store is read at (`paths.home`)
    if paths.confdir().moved(cenv) and os.path.realpath(cfg) != os.path.realpath(paths.home(home, env=cenv)):
        return {"state": "not-covered", "seq": None,
                "why": "config: PRINCIPAL_CONFIG_DIR %s is not this store's home %s"
                       % (cfg, paths.home(home, env=cenv))}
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
    try:                                                          # guard 1
        _no_swap(home)
        frozen_here(home, _document(env, cwd))
    except Fault as e:
        return {"state": "not-covered", "seq": None, "ai_side": n, "why": "%s: %s" % (e.cls_word, e.detail)}
    if not (record_source() if root is None else record_source(root)):       # B1 (a)
        return {"state": "not-covered", "seq": None, "ai_side": n,
                "why": "no-speaker-record: this installation loads neither the store's hook nor the bash gate's "
                       "permit, so first-import cannot pass its speaker check; nothing is fetched"}
    return {"state": "offered", "seq": None, "ai_side": n, "why": "a chat-made, empty store on this host"}


#: store/s1/fetch-sessions/<session id>: one empty file per session whose import fetcher the launch gate admitted
FETCH_SESSIONS = "fetch-sessions"
#: a session's id, as the bash gate's SESSION reads it (hooks/kind-bash-gate.py)
SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}\Z")


def fetch_sessions_dir(home=None):
    return os.path.join(s1_dir(home), FETCH_SESSIONS)


def recorded_sessions(home=None) -> set:
    """build10 R4: the sessions whose import fetcher launch the gate recorded (`hooks/launch-gate.py`)."""
    try:
        names = os.listdir(fetch_sessions_dir(home))
    except OSError:
        return set()
    return {n for n in names if SESSION_ID.match(n)}


def swept_sessions(home=None, env=None) -> set:
    """The sessions whose import fetchers' transcripts this store removes and counts: those recorded and the
    command's own `CLAUDE_CODE_SESSION_ID`. The shared `projects` directory holds other runs' sessions: never them."""
    env = os.environ if env is None else env
    out = recorded_sessions(home)
    own = env.get("CLAUDE_CODE_SESSION_ID")
    if isinstance(own, str) and SESSION_ID.match(own):
        out.add(own)
    return out


def fetch_foreign(home=None, env=None) -> int | None:
    """`init-check`'s `fetch_foreign`: import fetchers' transcripts of sessions this store did not record, reported
    and never removed (build10 R4; the user's question 2 is open: `views.foreign_fetchers` is where removal would go).
    None where it cannot be counted."""
    env = os.environ if env is None else env
    try:
        return len(_hviews().foreign_fetchers(env, swept_sessions(home, env)))
    except Exception:  # noqa: BLE001 - a count, never a fault
        return None


def _drop_emptied_sessions(home, env):
    """`--clean`: the record of each session no import fetcher's transcript is left of."""
    try:
        left = {os.path.basename(os.path.dirname(os.path.dirname(t)))
                for t in _hviews().import_fetchers(env, recorded_sessions(home))}
    except Exception:  # noqa: BLE001 - kept where it cannot be told
        return
    for s in recorded_sessions(home) - left:
        core._rm(os.path.join(fetch_sessions_dir(home), s))


def config_where(home=None, env=None) -> dict:
    """`init-check`'s `config_dir` and `config_is_home` (build10 R5 (ii)): where the plugin's state config is read
    (`hypo.confdir`) and whether its state.json is this store's. A sitting run on this store reads `true`."""
    env = os.environ if env is None else env
    try:
        cfg = paths.confdir().config_dir(env)
    except ValueError as e:
        return {"config_dir": None, "config_is_home": False, "config_why": str(e)}
    return {"config_dir": cfg, "config_is_home": os.path.realpath(os.path.join(cfg, "state.json"))
            == os.path.realpath(paths.state_json(home))}


def fetch_left(home=None, env=None) -> int:
    """`init-check`'s `fetch_left`: directories under store/s1/fetch, import fetchers' transcripts and, where no
    import stands, the whole copies a killed run left (`_copies_left`), all still on disk, which
    `first-import --clean` removes."""
    n = 0
    try:
        n += len(os.listdir(os.path.join(s1_dir(home), FETCH)))
    except OSError:
        pass
    try:
        env = os.environ if env is None else env
        n += len(_hviews().import_fetchers(env, swept_sessions(home, env)))
    except Exception:  # noqa: BLE001 - a count, never a fault
        pass
    try:
        n += _copies_left(home)
    except Exception:  # noqa: BLE001
        pass
    try:
        n += _s1page().left(home, env)                            # build9 §4: capture windows still standing
    except Exception:  # noqa: BLE001
        pass
    return n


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


def store_counts(home=None, ai_ok=True) -> dict:
    """Counts from the store itself (B3.4, F3), of the sides `user` and `tradition` only (build7 N3, PRIMING §2 P4
    F3: no count read from the AI's rows reaches the sitting): per table, per side, per edge kind, applications by a
    fixed set; the side `ai` as `ok` where its count equals the questions on the AI's tabs (checked in the attempt)."""
    c = core.open_store(home, "ro")
    mine = "(SELECT rid FROM node WHERE side IS NOT 'ai')"
    try:
        sides = {s: 0 for s in ("user", "tradition")}
        for s, n in c.execute("SELECT side, count(*) FROM node WHERE side IS NOT 'ai' GROUP BY side"):
            sides[s if s in sides else "other"] = sides.get(s if s in sides else "other", 0) + n
        sides["ai"] = "ok" if ai_ok else "differs"
        edges = {k: 0 for k, _ in transfer.EDGE_KINDS}
        for k, n in c.execute("SELECT kind, count(*) FROM edge WHERE src IN %s GROUP BY kind" % mine):
            edges[k if k in edges else "other"] = edges.get(k if k in edges else "other", 0) + n
        apps = {s: 0 for s in STANDINGS}
        for s, n in c.execute("SELECT standing, count(*) FROM application WHERE node IN %s GROUP BY standing" % mine):
            w = transfer.dec(s) if s is not None else "-"
            w = w if w in apps else "other"
            apps[w] = apps.get(w, 0) + n
        tables = {"node": c.execute("SELECT count(*) FROM node WHERE side IS NOT 'ai'").fetchone()[0]}
        for t, col in (("thesis", "node"), ("edge", "src"), ("application", "node"), ("item", "node")):
            tables[t] = c.execute('SELECT count(*) FROM "%s" WHERE %s IN %s' % (t, col, mine)).fetchone()[0]
        loose = c.execute("SELECT count(*) FROM node WHERE loose=1 AND side IS NOT 'ai'").fetchone()[0]
    finally:
        c.close()
    return {"tables": tables, "sides": sides, "edges": edges, "applications_by_standing": apps, "loose": loose}


# ---------------------------------------------------------------- faults

CLASSES = ("not-whole", "ai-side", "duplicate-ids", "edge-to-unknown-node", "id-in-use", "not-first", "store-fault"
           ) + FREEZE_WORDS


def classify(msg: str) -> str:
    m = msg or ""
    head = m.split(" (attempt ", 1)[0].strip()                    # core.attempt adds the attempt's id
    if head in CLASSES:                                           # F3: a Classed refusal's message is its word
        return head
    w = re.match(r"(?:first-import )?([a-z-]+)(?:: (\d+)| \(([a-z-]+)\))?(?:;|$)", head)
    if w and (w.group(1) in FREEZE_WORDS or w.group(1) in _s1local().WORDS
              or w.group(1) in _s1page().WORDS):                  # build8/9: word and count only
        return w.group(1) + (": " + w.group(2) if w.group(2) else " (%s)" % w.group(3) if w.group(3) else "")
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
    loc = _local_check(rep, home)
    pg = _page_check(rep, home)                                   # build9 R1, R2: never skipped
    if pg["differing"]:
        loc = {"ok": False, "differing": list((loc or {}).get("differing") or []) + pg["differing"]}
    if loc is not None and not loc["ok"]:
        res = dict(res, ok=False, differing=(res.get("differing") or 0) + len(loc["differing"]))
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
    out = safe_compare(res)
    if loc is not None:
        out["local_differing"] = loc["differing"]
    return out


def _local_check(rep, home=None):
    """build8 R1: the store's rows of this layer read back field for field against the digests the report holds
    from before the attempt (so a resume needs no source); the board and in-hand list reassembled by the old
    loaders. Table names only leave."""
    exp = (rep.get("local") or {}).get("expected")
    if not isinstance(exp, dict):
        return None
    loc = _s1local()
    c = core.open_store(home, "ro")
    try:
        got = loc.actual(c, rep.get("seq"), (rep.get("local") or {}).get("projects") or [])
    finally:
        c.close()
    res = loc.compare(exp, got)
    rep["local_compare"] = res
    return res


def _page_check(rep, home=None) -> dict:
    """build9 PAGE-DELTA §3 R1: the page part's rows under the import's seq against the digests the report holds
    from before the attempt. The page part is part of every first import, so a report without `page.expected` is
    differing `page`, never skipped (R2). Table names only leave, each as `page.<table>` (the local layer has a
    `doc` of its own)."""
    exp = (rep.get("page") or {}).get("expected")
    if not isinstance(exp, dict):
        res = {"ok": False, "differing": ["page"]}
    else:
        pg = _s1page()
        c = core.open_store(home, "ro")
        try:
            got = pg.actual(c, rep.get("seq"))
        finally:
            c.close()
        cmp_ = pg.compare(exp, got)
        res = {"ok": cmp_["ok"], "differing": ["page.%s" % t for t in cmp_["differing"]]}
    rep["page_compare"] = res
    return res


def _reply(rep, cmp_, removal, home=None, **kw) -> dict:
    out = {"ok": bool(cmp_.get("ok")), "seq": rep.get("seq"), "graph_sha256": rep.get("graph_sha256"),
           "tabs_read": rep.get("tabs_read"), **store_counts(home), "compare": cmp_, **removal, **kw}
    if isinstance((rep.get("local") or {}).get("summary"), dict):
        out["local"] = rep["local"]["summary"]                    # build8: counts and class words only
    if isinstance((rep.get("page") or {}).get("summary"), dict):
        out["page"] = rep["page"]["summary"]  # build9 §3: `page: {ordo: N, lines: M, harness_extra: K}`
    if not cmp_.get("ok"):
        out["kept"] = "the export and the imported bytes stay under the store for your terminal"
    return out


def _turns():
    from . import turns
    return turns


def _s1local():
    from . import s1local
    return s1local


def _s1page():
    from . import s1page
    return s1page


# build9 PAGE-DELTA §4: the page part's two seams, module-level so the runners replace them as they replace `gather`
def page_probe(home, session, address, out_dir, now=None) -> dict:
    """`--plan`: two linked `ordo` captures and one `lines` capture (s1page.probe)."""
    return _s1page().probe(home, session, address, out_dir, now)


def page_gather(home, session, address, out_dir, copy_done, lock_at):
    """`--jobs`: every guard of the capture, then its rows (s1page.gather)."""
    return _s1page().gather(home, session, address, out_dir, copy_done, lock_at)


def _page_session(rec, env) -> str | None:
    """The speaking session the capture window is named by: its call record's (or permit's) session."""
    s = rec.get("session") if isinstance(rec, dict) else None
    s = s if isinstance(s, str) and s else env.get("CLAUDE_CODE_SESSION_ID")
    return s if isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", s) else None


def _page_p4(home, session):
    """P4 (`page-capture-other`): another session's young window refuses every command; nothing removed."""
    n = _s1page().foreign_young(home, session or "")
    if n:
        raise Fault("page-capture-other", n, detail="another session's capture window stands; wait 15 minutes")


def _need_session(session):
    if session is None:
        raise Fault("page-not-captured (hook-silent)", detail="no session id names a capture window")
    return session


def _page_remove(home, env, also=()) -> dict:
    """§4: every window (its `out_dir` first), `also`, then `page/` where empty; never raises."""
    try:
        out = _s1page().remove_all(home, env, also)
        if not out.get("page_left"):
            core._rm(os.path.join(s1_dir(home), WINDOW_FREEZE))    # guard 1: of no window that stands
        return out
    except Exception:  # noqa: BLE001 - a removal is counted, never a fault over the command's own outcome
        try:
            n = _s1page().left(home, env)
        except Exception:  # noqa: BLE001
            n = 1
        return {"removed": False, "page_left": n}


def _page_into(out, pr) -> dict:
    """The removal's result in a reply: `page_left: N` where not 0, `removed: false` where it did not finish."""
    if isinstance(out, dict) and isinstance(pr, dict):
        if pr.get("page_left"):
            out["page_left"] = pr["page_left"]
        if not pr.get("removed"):
            out["removed"] = False
    return out


def _hviews():
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    from hypo import views
    return views


def _hmods():
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    from hypo import board, brief, read, state as hstate, views
    return board, brief, read, hstate, views


class Fault(Refused):
    """A refusal of the import fetch by its class word and a count (F3): the message never holds an id or a
    name; `detail`, which may, goes to the report only."""

    def __init__(self, word, n=None, detail=""):
        super().__init__("first-import %s%s; nothing imported; `principal init-check` says what stands"
                         % (word, "" if n is None else ": %d" % n))
        self.cls_word = word
        self.detail = detail or word


# ---------------------------------------------------------------- guard 1: frozen, on this notebook, in this freeze

def frozen_here(home, document) -> str:
    """The flag's `freeze_id` where the record is the files and frozen on `document` (the id of the notebook this run
    reads); else Fault `not-frozen`, or `record-fault` where the flag cannot be told. The details name no id."""
    from hypo import record
    try:
        f = record.read(home)
    except record.RecordFault as e:
        raise Fault("record-fault", detail=str(e))
    if f.record != record.FILES:
        raise Fault("not-frozen", detail="the record is the store already")
    if not f.frozen or not f.freeze_id:
        raise Fault("not-frozen", detail="the notebook is not frozen")
    if not document or f.frozen != document:
        raise Fault("not-frozen", detail="the freeze is of another document than this project's notebook")
    return f.freeze_id


def _document(env, cwd) -> str:
    """The id of this project's notebook, for the state alone: a run reads the key once, by `read_notebook` (F1)."""
    return next((_hviews().trailing_id(art) for art in places_notebook(env, cwd)), "")


def _no_swap(home=None):
    """A discard or a put-back begun and not finished refuses every form of the command, before anything is removed:
    the swap still moves the report and the exports this command writes and removes."""
    name = "%s.discard" % __package__
    try:
        discard = importlib.import_module(name)
    except ModuleNotFoundError as e:                              # no such module: no swap was ever begun
        if e.name != name:
            raise
        return
    try:
        begun = discard.pending(paths.home(home)) is not None
    except StoreFail:                                             # its record cannot be read: begun all the same
        begun = True
    if begun:
        raise Fault("swap-pending", detail="a discard or a put-back of the store is not finished")


def _window_nonce(home, session) -> str | None:
    """The nonce of the capture window standing for this session; "" where one stands that cannot be read."""
    pg = _s1page()
    d = os.path.join(pg.root(home), session or "")
    if not session or not os.path.lexists(d):
        return None
    try:
        with open(os.path.join(d, "window.json"), encoding="utf-8") as fh:
            nonce = json.load(fh).get("nonce")
    except (OSError, ValueError, AttributeError):
        return ""
    return nonce if isinstance(nonce, str) else ""


def _window_of(home, session, freeze_id):
    """Fault `other-freeze` where this session's capture window was not opened in this freeze. No window, or one that
    cannot be read, is for the page part's own guards."""
    nonce = _window_nonce(home, session)
    if not nonce:
        return
    try:
        with open(os.path.join(s1_dir(home), WINDOW_FREEZE), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        got = None
    if got != {"session": session, "nonce": nonce, "freeze_id": freeze_id}:
        raise Fault("other-freeze", detail="the capture window was not opened in this freeze")


def carried_by(sw) -> dict:
    """meta `carried`: which projects' state files this import took, by class, so that the flip moves those alone. Where no
    list of work in hand stood, the notebook's own project all the same: a list begun later is then the store's, and the
    page shows it."""
    out = {"board": sorted(sw.boards)}
    out.update({c: [sw.taken[c]] if c in sw.taken else [] for c in ONE_TAKEN})
    if not out["inhand"] and len(sw.own) == 1:
        out["inhand"] = sorted(sw.own)
    out.update({c: ["*"] for c in KEYED_BY_RUN})
    return out


def page_sources(ps) -> dict:
    """{document name: revision} of the page's documents read."""
    out = {}
    for tbl, key, full in ps.rows:
        if tbl == "page_doc":
            out[key["name"]] = full.get("rev")
        elif tbl == "doc":                                        # an open line's revision stands in its own row
            out.setdefault(key["id"], full.get("rev"))
    return out


# ---------------------------------------------------------------- the notebook's key, read once (F1)

def read_notebook(env=None, cwd=None) -> dict:
    """`.principal/notebook.json`, found as the gates find it and read once: its bytes' sha256, the trailing id of
    its `artifact`, and the `ai_root` entries (each `{tab, node}` or a bare node id)."""
    path, _ = notebook_ai(env, cwd)
    if path is None:
        raise Fault("ai-side", detail="no .principal/notebook.json")
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        d = json.loads(raw)
    except (OSError, ValueError) as e:
        raise Fault("ai-side", detail="notebook.json: %s" % type(e).__name__)
    if not isinstance(d, dict):
        raise Fault("ai-side", detail="notebook.json is not an object")
    entries = d.get("ai_root") or []
    if not isinstance(entries, list):
        raise Fault("ai-side", detail="ai_root is not a list")
    art = d.get("artifact")
    doc = _hviews().trailing_id(art) if isinstance(art, str) and art else ""
    pg = d.get("page")                                            # build9 P7: the page's address, read only here
    page = _hviews().trailing_id(pg) if isinstance(pg, str) and pg.strip() else None
    return {"sha256": hashlib.sha256(raw).hexdigest(), "document": doc, "entries": entries, "page": page or None}


def tab_meta(lst: dict) -> dict:
    """{tab id: (subtabOf, the body's node id)} of a lifted tab list (I7 compares these across jobs, F1)."""
    value = lst.get("value", lst) if isinstance(lst, dict) else {}
    tabs = value.get("tabs", {}) if isinstance(value, dict) else {}
    out = {}
    for f in (lst.get("files") or []) if isinstance(lst, dict) else []:
        if not isinstance(f, dict) or not isinstance(f.get("id"), str):
            continue
        body = f.get("content", {}).get("id") if isinstance(f.get("content"), dict) else None
        meta = tabs.get(f["id"]) if isinstance(tabs.get(f["id"]), dict) else {}
        out[f["id"]] = (meta.get("subtabOf"), body)
    return out


def _chain(tab, meta) -> list:
    seen, out, cur = set(), [], meta.get(tab, (None, None))[0]
    while cur and cur not in seen:
        seen.add(cur)
        out.append(cur)
        cur = meta.get(cur, (None, None))[0]
    return out


def map_ai(entries, lst) -> list:
    """F1, B3: the key's entries as tab ids of this tab list, in the key's order. A `{tab, node}` entry's tab must be
    listed and its node, where given, that tab's body; a bare entry is a node id (hooks/kinds.py `_ai_entries` reads
    it so) and maps to the tab whose body it is, never to a tab of that id. Every mapped tab
    but the first stands under the first; every tab under a mapped tab is mapped (B3.5). Else Fault `ai-side`."""
    meta = tab_meta(lst)
    by_body = {body: t for t, (_, body) in meta.items() if body}
    mapped = []
    for e in entries:
        tab = None
        if isinstance(e, dict):
            tab, node = e.get("tab"), e.get("node")
            if tab is not None:
                if tab not in meta or (node and meta[tab][1] != node):
                    raise Fault("ai-side", detail="an ai_root entry's tab is not listed or its node is not its body")
            else:
                tab = by_body.get(node)
        elif isinstance(e, str):
            tab = by_body.get(e)                                  # a bare entry is a node id, as the gates read it
        if not tab:
            raise Fault("ai-side", detail="an ai_root entry names no tab of the list")
        if tab not in mapped:
            mapped.append(tab)
    if mapped:
        first, mset = mapped[0], set(mapped)
        if any(first not in _chain(t, meta) for t in mapped[1:]):
            raise Fault("ai-side", detail="a tab of the key does not stand under the AI's root")
        if any(t not in mset and mset.intersection(_chain(t, meta)) for t in meta):
            raise Fault("ai-side", n=sum(1 for t in meta if t not in mset and mset.intersection(_chain(t, meta))),
                        detail="tabs under the AI's record that the key does not list")
    return mapped


# ---------------------------------------------------------------- the plan (§4, F6)

def _plan_dir(out, env) -> str:
    """F6: the plan's directory, `<scratch root>/.../coordinator/import-plan`, under a root the gates recognise, no
    component a link; its real path, or Fault `plan-path`."""
    if not isinstance(out, str) or not out:
        raise Fault("plan-path")
    a = os.path.abspath(out)
    cur = a
    while cur != os.path.dirname(cur):
        if os.path.islink(cur):
            raise Fault("plan-path", detail="a component of the plan's path is a link")
        cur = os.path.dirname(cur)
    from . import hook
    parts = hook.kinds_mod().below_scratch(os.path.realpath(a), env)
    if not parts or tuple(parts[-2:]) != PLAN_DIR:
        raise Fault("plan-path", detail="not <scratch root>/.../coordinator/import-plan")
    return os.path.realpath(a)


def _sha(path) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def plan(doclist, out, sitting, env=None, home=None, cwd=None, batch="imp") -> dict:
    """`first-import --plan DOCLIST --out DIR --sitting S`: the opening's lifted tab list cut into `copy` jobs (list
    order, at most JOB_TABS tabs a job, side-pure), written as `<n>.nodes` (body node ids), the board's `jobs.json`
    and `plan.json` (its files and their sha256) in DIR. No store write. Prints counts and the jobs file.

    build9 PAGE-DELTA §4: I1, the lock, P4, then the plan with the page's probe after the local sweep, and on every
    exit the capture windows removed (`page_left` in the reply where not 0)."""
    env = os.environ if env is None else env
    rec = speaker_only(env, home)                                 # I1: before anything under s1/ (R8)
    session = _page_session(rec, env)
    also = []
    with _stoppable(), _lock(home):
        _no_swap(home)
        _page_p4(home, session)                                   # P4: refused, nothing removed
        res = None
        try:
            st = state(home, env, cwd)
            if st.get("state") != "offered":
                raise Refused("first-import --plan: the first import is not offered (%s, %s); nothing planned"
                              % (st.get("state"), str(st.get("why") or "").split(":", 1)[0][:40]))
            if not PAGE_PART_BUILT:
                raise Fault("page-not-captured")                  # build8 judge B1
            nb = read_notebook(env, cwd)
            freeze_id = frozen_here(home, nb["document"])         # guard 1: the plan is of this freeze
            m = re.fullmatch(r"doc-(.+)\.json", os.path.basename(doclist or ""))
            if not m or m.group(1) != nb["document"]:
                raise Fault("other-document")
            try:
                with open(doclist, encoding="utf-8") as fh:
                    lst = json.load(fh)
            except (OSError, ValueError) as e:
                raise Fault("not-whole", detail="the tab list: %s" % type(e).__name__)
            if not re.fullmatch(r"[a-z0-9]+", sitting or "") or not re.fullmatch(r"[a-z0-9]+", batch):
                raise Refused("first-import --plan: --sitting is [a-z0-9]+")
            mapped = set(map_ai(nb["entries"], lst))
            _, _, hread, _, _ = _hmods()
            value = lst.get("value", lst)
            reserved = hread.reserved(value.get("tabs", {}) if isinstance(value, dict) else {})
            meta = tab_meta(lst)
            _list_faults(lst, value, reserved, meta)              # judge R4: before any helper reads a tab
            chk = None
            try:
                base = os.path.join(s1_dir(home), FETCH)          # build8 judge R7: the checkers' copies here
                os.makedirs(base, mode=0o700, exist_ok=True)
                chk = tempfile.mkdtemp(prefix="plan-", dir=base)
                _s1local().sweep(home, tmp_root=chk)              # build8 R4: L1-L4, H1, the loaders, read-only
            except Refused:
                raise
            except Exception as e:  # noqa: BLE001 - build8 judge R4: a class word and a type name, never a traceback
                raise Fault("malformed (%s)" % type(e).__name__)
            finally:
                if chk is not None:
                    shutil.rmtree(chk, True)
            order = [t for t in meta if t not in reserved and meta[t][1]]
            groups = []
            for t in order:
                side = t in mapped
                if not groups or groups[-1][0] != side or len(groups[-1][1]) >= JOB_TABS:
                    groups.append((side, []))
                groups[-1][1].append(t)
            d = _plan_dir(out, env)
            # build9 §4 (R9): the page's probe, before the plan's files: two linked `ordo` captures and one `lines`
            # capture saved to `<scratch of --out>/speaker/first-import-page` (else page-capture-shape)
            pout = os.path.join(os.path.dirname(os.path.dirname(d)), *_s1page().OUT_TAIL)
            also.append(pout)
            probed = page_probe(home, _need_session(session), nb["page"], pout)
            os.makedirs(d, mode=0o700, exist_ok=True)
            art = None
            for p in places_notebook(env, cwd):
                art = p
            files, jobs = {}, []
            for n, (_, tabs) in enumerate(groups, 1):
                name = "%d.nodes" % n
                path = os.path.join(d, name)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("".join(meta[t][1] + "\n" for t in tabs))
                files[name] = _sha(path)
                jid = "%s-%s-%d-%s" % (sitting, batch, n, COPY)
                jobs.append({"id": jid, "sitting": sitting, "batch": batch, "row": str(n), "kind": COPY,
                             "tier": "small", "inputs": {"notebook": art or "", "nodes": path}})
            jpath = os.path.join(d, "jobs.json")
            with open(jpath, "w", encoding="utf-8") as fh:
                json.dump(jobs, fh, indent=1)
            files["jobs.json"] = _sha(jpath)
            pl = {"at": journal.now(), "document": nb["document"], "sitting": sitting,
                  "jobs": [j["id"] for j in jobs], "files": files, "tabs": len(order), "freeze_id": freeze_id}
            with open(os.path.join(d, "plan.json"), "w", encoding="utf-8") as fh:
                json.dump(pl, fh, indent=1)
            res = {"ok": True, "jobs": len(jobs), "tabs": len(order), "jobs_file": jpath,
                   "page": {"ordo": probed.get("ordo"), "lines": probed.get("lines"),
                            "harness_extra": probed.get("harness_extra")}}
        finally:
            pr = _page_remove(home, env, also)                    # §4: on every exit after P4
        return _page_into(res, pr)

def _list_faults(lst, value, reserved, meta):
    """Judge R4: what the tab list alone shows `gather` will refuse, refused at the plan by the same class word,
    so no fetch of both sides runs for nothing: a tab of `value.tabs` with no entry in `files` or no body
    (`not-whole`), a name `bad_name` refuses (`tab-name`), names equal after folding (`duplicate-names`)."""
    tabs = value.get("tabs", {}) if isinstance(value, dict) else {}
    nobody = [t for t in (tabs if isinstance(tabs, dict) else {}) if t not in reserved and not meta.get(t, (0, 0))[1]]
    nobody += [t for t in meta if t not in reserved and not meta[t][1] and t not in nobody]
    if nobody:
        raise Fault("not-whole", len(nobody), detail="a listed tab has no body in the list")
    names = _hviews().doc_names(lst)
    every = [names.get(meta[t][1], t) for t in meta if t not in reserved]
    bad = [n for n in every if _hviews().bad_name(n)]
    if bad:
        raise Fault("tab-name", len(bad))
    folded = collections.Counter(_same(n) for n in every)
    dup = sum(1 for _, c in folded.items() if c > 1)
    if dup:
        raise Fault("duplicate-names", dup)


def places_notebook(env, cwd):
    """The notebook's address, `artifact` of `.principal/notebook.json`, for the jobs' inputs (one item, or none)."""
    path, _ = notebook_ai(env, cwd)
    try:
        with open(path, encoding="utf-8") as fh:
            art = json.load(fh).get("artifact")
    except (OSError, ValueError, TypeError, AttributeError):
        return []
    return [art] if isinstance(art, str) and art else []


def _read_plan(d) -> dict:
    """plan.json of a checked plan directory, each of its files present with its sha256; else Fault."""
    try:
        with open(os.path.join(d, "plan.json"), encoding="utf-8") as fh:
            pl = json.load(fh)
        for name, sha in (pl.get("files") or {}).items():
            if "/" in name or name in ("", ".", "..") or _sha(os.path.join(d, name)) != sha:
                raise Fault("plan-changed")
    except (OSError, ValueError, AttributeError) as e:
        raise Fault("plan-changed", detail=type(e).__name__)
    return pl


def _remove_plan(d, pl) -> bool:
    """F6: the plan's files by name, plan.json, then rmdir; never a tree."""
    ok = True
    for name in list((pl or {}).get("files") or {}) + ["plan.json"]:
        if "/" in name or name in ("", ".", ".."):
            continue
        try:
            if os.path.lexists(os.path.join(d, name)):
                os.unlink(os.path.join(d, name))
        except OSError:
            ok = False
    try:
        os.rmdir(d)
    except OSError:
        ok = False
    return ok


# ---------------------------------------------------------------- the lift (§2, §4)

def _parse_time(v):
    import datetime
    try:
        return datetime.datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def _handed_back(lines) -> str:
    """What the helper handed back: the `message` of its last `SubagentHandback` call where it made one ("" where
    that is not a str), whatever text stands before it; "" where the helper wrote words after that call (a run can go
    on past it, and which of the two reached the caller is not known); else (a harness without that tool) its last
    non-empty text."""
    text, handed, late = "", None, False
    for line in lines:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        msg = m.get("message") if isinstance(m, dict) else None
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        parts = msg.get("content")
        if isinstance(parts, str):
            text = parts
            late = late or (handed is not None and bool(parts.strip()))
        elif isinstance(parts, list):
            t = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text")
            if t.strip():
                text = t
            for p in parts:
                if not isinstance(p, dict):
                    continue
                if p.get("type") == "tool_use" and p.get("name") == HANDBACK:
                    given = p.get("input")
                    said = given.get("message") if isinstance(given, dict) else None
                    handed, late = said if isinstance(said, str) else "", False
                elif p.get("type") == "text" and handed is not None and str(p.get("text", "")).strip():
                    late = True
    return text if handed is None else "" if late else handed


def reply_fault(lines):
    """N10: the first rule of the reply's shape that what the helper handed back breaks, as (rule, count or None),
    and never a word of the reply; None where the shape holds: REPLY_FIRST, `<node> <rev> <word>` lines (spaces or
    tabs between the three), `status: ok`, and nothing else."""
    rows = [r.strip() for r in _handed_back(lines).strip().splitlines() if r.strip()]
    if not rows:
        return "no-reply", None
    if not REPLY_FIRST.match(rows[0]):
        return "first-line", None
    if rows[-1] != "status: ok":
        return "last-line", None
    bad = sum(1 for r in rows[1:-1] if not REPLY_LINE.match(r))
    return ("rows", bad) if bad else None


def reply_shape(lines) -> bool:
    return reply_fault(lines) is None


def _same(name) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def gather(jobs, nb, env, home, adir, rep, cwd=None, now=None) -> tuple:
    """I7, I8, F4, F8: the `copy` jobs' reads, lifted in-process from each import fetcher's transcript into `adir`,
    and the graph page.py and read.py build there. Returns (payload bytes, G, the AI's tab ids, the count of
    questions on them). Every refusal a Fault by its class word; every tool's words captured into `rep`."""
    hboard, hbrief, hread, hstate, hviews = _hmods()
    now = time.time() if now is None else now
    try:
        where = hstate.where(hbrief.project_root(cwd or os.getcwd(), env), env)
    except (hstate.Refused, OSError) as e:
        raise Fault("jobs", detail="the board cannot be found: %s" % type(e).__name__)
    found = hboard.load(os.path.join(where, hboard.FILE))
    if found.problems:
        raise Fault("jobs", detail="the board has problems")
    if not jobs or len(set(jobs)) != len(jobs):
        raise Fault("jobs", detail="--jobs names no job, or one twice")
    J = []
    for jid in jobs:
        j = found.jobs.get(jid)
        if not isinstance(j, dict) or j.get("kind") != COPY or j.get("state") != "done":
            raise Fault("jobs", detail="%s is not a done copy job" % jid)
        J.append(j)
    dirs = {os.path.dirname(str((j.get("inputs") or {}).get("nodes") or "")) for j in J}
    if len(dirs) != 1:
        raise Fault("plan-path", detail="the jobs name more than one plan")
    pdir = _plan_dir(dirs.pop(), env)                             # F6: before anything is read or removed
    pl = _read_plan(pdir)
    rep["plan_dir"] = pdir
    if not pl.get("freeze_id") or pl.get("freeze_id") != rep.get("freeze_id"):       # guard 1
        raise Fault("other-freeze", detail="the plan was not made in this freeze")
    if sorted(pl.get("jobs") or []) != sorted(jobs):
        raise Fault("jobs", detail="the jobs are not the plan's")
    helpers = [(j.get("result") or {}).get("helper") for j in J]
    if len(set(map(str, helpers))) != len(helpers):
        raise Fault("helper-twice")
    if any((j.get("result") or {}).get("status") != "ok" for j in J):
        raise Fault("not-whole", detail="a copy job's status is not ok")
    times = [_parse_time(j.get("updated")) for j in J]
    if any(t is None for t in times) or now - min(times) > STALE:
        raise Fault("fetch-stale")
    rep["copy_done"] = max(times)                                 # build9 P0: the page is captured after the copy
    start = min(_parse_time(j.get("created")) or 0 for j in J)
    late = [w for w in found.jobs.values() if w.get("kind") in WRITERS and w.get("state") in ("claimed", "done")
            and (_parse_time(w.get("updated")) or 0) >= start]
    if late:
        raise Fault("written-during-fetch", len(late))
    lists, metas, views_, per_job = [], [], {}, []
    for j, helper in zip(J, helpers):
        try:
            t = hviews.helper_transcript(str(helper), env)
        except ValueError:
            raise Fault("not-import-fetch", detail="no transcript")
        if not hviews.import_fetch(t):
            raise Fault("not-import-fetch")
        # build10 R4: the transcript's session (the directory it stands in) must be one the launch gate recorded
        if os.path.basename(os.path.dirname(os.path.dirname(t))) not in recorded_sessions(home):
            raise Fault("not-import-fetch", detail="the transcript's session is not recorded")
        with open(t, encoding="utf-8") as fh:
            lines = fh.read().split("\n")                         # not splitlines: a line may hold a raw U+2028
        lifted = hviews.lift(lines, hviews.tool_results_of(t))
        if lifted.errors:
            rep.setdefault("lift_errors", []).extend(lifted.errors)
            raise Fault("fetch-not-whole", len(lifted.errors))
        broken = reply_fault(lines)
        if broken:
            raise Fault("reply-shape (%s)" % broken[0], broken[1])
        docs = [(k[1], v) for k, v in lifted.saved.items() if k[0] == "project"]
        if len(docs) != 1:
            raise Fault("not-whole", detail="a job read %d tab lists" % len(docs))
        if docs[0][0] != nb["document"] or docs[0][0] != pl.get("document"):
            raise Fault("other-document")
        lists.append(docs[0][1])
        metas.append(tab_meta(docs[0][1]))
        with open(str((j.get("inputs") or {}).get("nodes")), encoding="utf-8") as fh:
            want = [x.strip() for x in fh if x.strip()]
        if len(want) > JOB_TABS:
            raise Fault("not-whole", detail="a job of more than %d tabs" % JOB_TABS)
        got = [k[1] for k in lifted.saved if k[0] == "node"]
        if sorted(got) != sorted(want):
            raise Fault("not-whole", detail="a job read other tabs than its own")
        for k in got:
            if k in views_:
                raise Fault("not-whole", detail="a tab read twice")
            views_[k] = lifted.saved[("node", k)]
        per_job.append(got)
    if any(m != metas[0] for m in metas[1:]):                     # F1: the list did not change between jobs
        raise Fault("not-whole", detail="the tab list changed between jobs")
    lst, meta = lists[0], metas[0]
    mapped = map_ai(nb["entries"], lst)
    body_tab = {body: t for t, (_, body) in meta.items() if body}
    for got in per_job:                                           # F4 mixed-job
        sides = {body_tab.get(n) in set(mapped) for n in got}
        if len(sides) > 1:
            raise Fault("mixed-job")
    value = lst.get("value", lst)
    tabs = value.get("tabs", {}) if isinstance(value, dict) else {}
    reserved = hread.reserved(tabs)
    listed = [t for t in meta if t not in reserved and meta[t][1]]
    if sorted(views_) != sorted(meta[t][1] for t in listed):
        raise Fault("not-whole", abs(len(listed) - len(views_)), detail="the tabs read are not the list's")
    names = hviews.doc_names(lst)
    every = [names.get(meta[t][1], t) for t in meta if t not in reserved]
    bad = [n for n in every if hviews.bad_name(n)]
    if bad:
        raise Fault("tab-name", len(bad))
    folded = collections.Counter(_same(n) for n in every)
    dup = sum(1 for _, c in folded.items() if c > 1)
    if dup:
        raise Fault("duplicate-names", dup)
    vdir = os.path.join(adir, "views")
    os.makedirs(vdir, mode=0o700)
    for node, v in views_.items():
        with open(os.path.join(vdir, names.get(node, node) + ".json"), "w", encoding="utf-8") as fh:
            json.dump(v, fh, ensure_ascii=False)
    with open(os.path.join(adir, "doc.json"), "w", encoding="utf-8") as fh:
        json.dump(lst, fh, ensure_ascii=False)
    steps = rep.setdefault("steps", [])
    page = [sys.executable, os.path.join(TOOLS, "page.py")] + sorted(
        os.path.join(vdir, f) for f in os.listdir(vdir)) + ["-o", os.path.join(adir, "tabs")]
    readc = [sys.executable, os.path.join(TOOLS, "read.py"), os.path.join(adir, "doc.json"),
             os.path.join(adir, "tabs"), "-o", os.path.join(adir, "graph.json")]
    for argv in (page, readc):                                    # F3: every word captured, none printed
        r = subprocess.run(argv, capture_output=True, cwd=adir, timeout=600, stdin=subprocess.DEVNULL)
        steps.append({"tool": os.path.basename(argv[1]), "rc": r.returncode,
                      "out": r.stdout.decode("utf-8", "replace")[-4000:],
                      "err": r.stderr.decode("utf-8", "replace")[-4000:]})
        if r.returncode != 0:
            raise Fault("tab-unparsed", detail="%s exited %d" % (os.path.basename(argv[1]), r.returncode))
    with open(os.path.join(adir, "graph.json"), "rb") as fh:
        payload = fh.read()
    G = json.loads(payload)
    Q = [q for q in G.get("questions") or [] if isinstance(q, dict)]
    if len(Q) < len(listed):                                      # F8
        raise Fault("tab-unparsed", len(listed) - len(Q))
    mset = set(mapped)
    expect = sum(1 for q in Q if q.get("tab") in mset)
    # each tab read and its revision, in the form the store's node.rev has it
    tabs_read = rep.setdefault("sources", {}).setdefault("tabs", {})
    tabs_read.update({t: None for t in listed})
    tabs_read.update({q["tab"]: q.get("rev") for q in Q if q.get("tab") in tabs_read})
    return payload, G, mset, expect


# ---------------------------------------------------------------- removal (§2, F2, F5, F6)

def _committed(aid, home=None) -> bool:
    if not aid:
        return False
    try:
        c = core.open_store(home, "ro")
    except StoreFail:
        return False
    try:
        return bool(c.execute("SELECT 1 FROM txn WHERE kind='import' AND client_id=?", (aid,)).fetchone())
    finally:
        c.close()


def remove_fetchers(env, home=None) -> int:
    """F2 (2): every import fetcher's transcript (found by its sidecar) of a session this store recorded or of the
    command's own (`swept_sessions`, build10 R4), its sidecar and the saved-read files it names; never another run's.
    Returns how many could not be removed."""
    hviews = _hviews()
    left = 0
    for t in hviews.import_fetchers(env, swept_sessions(home, env)):
        for p in hviews.saved_reads(t) + [t, hviews.sidecar(t)]:
            try:
                if os.path.lexists(p) and not os.path.isdir(p):
                    os.unlink(p)
            except OSError:
                left += 1
    return left


def remove_fetch(home=None, only=None) -> bool:
    """store/s1/fetch/<attempt> (all of them where `only` is None): the import's own directory."""
    base = os.path.join(s1_dir(home), FETCH)
    ok = True
    try:
        names = os.listdir(base)
    except OSError:
        return True
    for n in names:
        p = os.path.join(base, n)
        if only is not None and p != only:
            continue
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.unlink(p)
        except OSError:
            ok = False
    return ok


def _cleanup(rep, env, home, adir, aid, actor) -> dict:
    """§2, F2, F6: on every exit after the lock: the attempt's directory, the plan's files by name, the run's own
    journal line and imported bytes where no import of its id stands, every import fetcher's transcript."""
    why = []
    if adir and not remove_fetch(home, adir):
        why.append("fetch")
    pdir = rep.get("plan_dir")
    if pdir:
        try:
            pl = _read_plan(pdir)
        except Fault:
            pl = None
        if not _remove_plan(pdir, pl):
            why.append("plan")
    if aid and not _committed(aid, home):
        j = journal.journal(home)
        _, line = j.find(aid)
        if line is not None and line.get("state") not in journal.REUSABLE:
            try:
                core.withdraw(aid, "first-import removed its own copy", actor, home=home)
            except (Refused, StoreFail):
                pass
        core._rm(paths.payload_file(aid, home))
        core._rm(imported_path(home))
    if remove_fetchers(env, home):
        why.append("transcripts")
    return {"removed": not why, **({"why": ", ".join(why)} if why else {})}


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


@contextlib.contextmanager
def _stoppable():
    """A stop by the harness (SIGTERM) or a hang-up unwinds as an interrupt does, so every `finally` below runs;
    a second signal during the removal is ignored."""
    def stop(signum, frame):
        for s in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(s, signal.SIG_IGN)
        raise KeyboardInterrupt("signal %d" % signum)
    old = {}
    for s in (signal.SIGTERM, signal.SIGHUP):
        try:
            old[s] = signal.signal(s, stop)
        except (ValueError, OSError):                            # not the main thread
            pass
    try:
        yield
    finally:
        for s, h in old.items():
            signal.signal(s, h)


def _no_import(home=None) -> bool:
    try:
        c = core.open_store(home, "ro")
    except StoreFail:
        return False
    try:
        return c.execute("SELECT 1 FROM txn WHERE kind='import' LIMIT 1").fetchone() is None
    finally:
        c.close()


def _copies_left(home=None) -> int:
    """Whole copies of the graph a killed run left where no import stands: payload files of import lines whose
    writer is dead, and imported.json."""
    if not _no_import(home):
        return 0
    n = int(os.path.exists(imported_path(home)))
    for r in journal.lines(open_only=True, home=home):
        if r.get("kind") == "import" and r.get("state") in ("refused", "failed", "open") and not journal.alive(r) \
                and os.path.exists(paths.payload_file(r.get("id"), home)):
            n += 1
    return n


def clean(env=None, home=None, scratch=None) -> dict:
    """`first-import --clean [--scratch SCRATCH]`: under the lock, in any state, every store/s1/fetch/* and every
    import fetcher's transcript and the used permits; and, only where no import txn stands (the resume needs them),
    the whole copies a killed run left (the payload files of import lines refused, failed or open with a dead
    writer, `imported.json`) and `report.json` (judge B2, R3, N10). build9 §4: after P4, every capture window
    (unconditionally, not only where no import stands) and, with `--scratch` (checked as `--capture-open` checks
    it), `<SCRATCH>/speaker/first-import-page`."""
    env = os.environ if env is None else env
    rec = speaker_only(env, home)                                 # I1
    with _stoppable(), _lock(home):
        _no_swap(home)
        try:
            _page_p4(home, _page_session(rec, env))                   # P4: refused, nothing removed
            also = []
            res = None
            bad = None
            try:
                if scratch is not None:
                    try:
                        also.append(_s1page().check_scratch(scratch, env))
                    except Fault as e:                            # build9 judge R1: kept aside, raised after
                        bad = e                                   # the whole removal; `also` stays empty
                ok = remove_fetch(home)
                left = remove_fetchers(env, home)
                _drop_emptied_sessions(home, env)                 # build10 R4: records with nothing left
                if _no_import(home):
                    _withdraw_earlier(Actor(kind="import", session=rec.get("session") or "unknown", call=None,
                                            agent_id=None, terminal=False), home)
                    core._rm(imported_path(home))
                    core._rm(report_path(home))
                _sweep_permits(home)
                res = {"ok": ok and not left}
            finally:
                pr = _page_remove(home, env, also)
            if bad is not None:
                raise bad
            if not pr.get("removed"):
                res["ok"] = False
            _page_into(res, pr)
        except Refused:
            raise
        except Exception as e:  # noqa: BLE001 - build9 judge R2: a class word and a type name, never a traceback
            raise Fault("malformed (%s)" % type(e).__name__)
    res["fetch_left"] = fetch_left(home, env)
    return res


def capture_open(scratch, env=None, home=None, cwd=None) -> dict:
    """`first-import --capture-open --scratch SCRATCH` (PAGE-DELTA §1): I1, the lock, P4, the removal of every
    window (§4), `SCRATCH` checked (`plan-path`), the state (`offered`), then the window: `<SCRATCH>/speaker/
    first-import-page` made anew (0700) and `store/s1/page/<session>/` with its nonce. No removal on exit: the
    window is what the next calls fill."""
    env = os.environ if env is None else env
    rec = speaker_only(env, home)                                 # I1
    session = _page_session(rec, env)
    pg = _s1page()
    with _stoppable(), _lock(home):
        _no_swap(home)
        try:
            _page_p4(home, session)                                   # P4: refused, nothing removed
            _page_remove(home, env)                               # §4: earlier windows; one of this session's
            out_dir = pg.check_scratch(scratch, env)              # that stands refuses at open_window (plan-path)
            st = state(home, env, cwd)
            if st.get("state") != "offered":
                raise Refused("first-import --capture-open: the first import is not offered (%s, %s); no window"
                              % (st.get("state"), str(st.get("why") or "").split(":", 1)[0][:40]))
            if session is None:
                raise Fault("plan-path", detail="no session id names the window")
            freeze_id = frozen_here(home, _document(env, cwd))    # guard 1
            nonce = pg.open_window(home, session, out_dir)
            _write0600(os.path.join(s1_dir(home), WINDOW_FREEZE), (json.dumps(
                {"session": session, "nonce": nonce, "freeze_id": freeze_id}) + "\n").encode("utf-8"))
        except Refused:
            raise
        except Exception as e:  # noqa: BLE001 - build9 judge R2: a class word and a type name, never a traceback
            raise Fault("malformed (%s)" % type(e).__name__)
    return {"ok": True, "window": "open", "out_dir": out_dir, "read_seconds": pg.AGE}


def capture_check(scratch=None, env=None, home=None, cwd=None) -> dict:
    """`first-import --capture-check [--scratch SCRATCH]` (PAGE-DELTA §4, R9): I1, the lock, P4, then every guard of
    §2 but P0 and P2, read-only: nothing is removed, on exit 0 or a refusal (the fetch and the captures stand,
    counted by `fetch_left`). Prints the page's counts."""
    env = os.environ if env is None else env
    rec = speaker_only(env, home)                                 # I1
    session = _page_session(rec, env)
    pg = _s1page()
    with _stoppable(), _lock(home):
        _no_swap(home)
        try:
            _page_p4(home, session)                               # P4
            st = state(home, env, cwd)                            # guard 1, as the other forms ask it
            if st.get("state") != "offered":
                raise Refused("first-import --capture-check: the first import is not offered (%s, %s); nothing read"
                              % (st.get("state"), str(st.get("why") or "").split(":", 1)[0][:40]))
            out_dir = pg.check_scratch(scratch, env) if scratch is not None else None
            nb = read_notebook(env, cwd)
            _window_of(home, session, frozen_here(home, nb["document"]))
            counts = pg.check(home, _need_session(session), nb.get("page"), out_dir)
        except Refused:
            raise
        except Exception as e:  # noqa: BLE001 - build9 judge R2: a class word and a type name, never a traceback
            raise Fault("malformed (%s)" % type(e).__name__)
    return {"ok": True, "page": {"ordo": counts.get("ordo"), "lines": counts.get("lines"),
                                 "harness_extra": counts.get("harness_extra")}}


def _sweep_permits(home=None):
    """N10: the used permits (`.used`); an unused one may be the next command's."""
    d = permits_dir(home)
    try:
        names = os.listdir(d)
    except OSError:
        return
    for n in names:
        if n.endswith(".used"):
            core._rm(os.path.join(d, n))


def first_import(jobs=None, env=None, home=None, cwd=None) -> dict:
    env = os.environ if env is None else env
    rec = speaker_only(env, home)                                 # I1
    session = _page_session(rec, env)
    with _stoppable(), _lock(home):                               # R1: a refused second run removes nothing
        lock_at = time.time()                                     # build9 P2: the capture's age at the lock
        _no_swap(home)
        _page_p4(home, session)                                   # P4: refused, nothing removed
        res = differing = None
        try:
            remove_fetch(home)                                    # F5: stale attempts, only under the lock
            try:
                res = _first_import(rec, jobs, env, home, cwd, session, lock_at)
            except Differing as e:
                differing = e
                raise
            return res
        finally:
            remove_fetchers(env, home)                            # F2 (2): on every exit after the lock
            pr = _page_remove(home, env)                          # build9 §4: every exit after P4, the resume too
            _page_into(res if res is not None else getattr(differing, "reply", None), pr)


def _malformed(e):
    return Refused("first-import malformed (%s); nothing imported; `principal init-check` says what stands"
                   % type(e).__name__)


def _first_import(rec, jobs, env, home, cwd, session=None, lock_at=None) -> dict:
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
    if mine:                                                      # B4.2, F5: resumable for its check; no --jobs
        if isinstance(rep.get("compare"), dict):
            raise Refused("first-import: not the first: the first import is made and checked (seq %s)" % mine[0])
        rep["seq"] = mine[0]
        _strike(cid, mine[0], home)
        _ensure_state(rep, mine[0], home)                         # F9 also where the run died before recording it
        try:
            cmp_ = _check(rep, home)
        finally:
            removal = {"removed": not remove_fetchers(env, home)}
        return _finish(rep, cmp_, removal, home, resumed=True)
    if why:
        raise Refused("first-import: not the first: %s" % why)
    if not jobs:
        raise Refused("first-import: --jobs names the done copy jobs of the plan; nothing imported")
    st_ = state(home, env, cwd)
    if st_.get("state") != "offered":
        raise Refused("first-import: the first import is not offered (%s, %s); nothing imported"
                      % (st_.get("state"), str(st_.get("why") or "").split(":", 1)[0][:40]))
    if not PAGE_PART_BUILT:
        raise Fault("page-not-captured")                          # build8 judge B1: before the attempt directory
    adir = os.path.join(s1_dir(home), FETCH, "f" + uuid.uuid4().hex[:12])
    os.makedirs(adir, mode=0o700)
    os.chmod(os.path.dirname(adir), 0o700)
    rep = {"at": journal.now(), "call": actor.call, "session": actor.session, "attempt_dir": os.path.basename(adir)}
    aid = None
    cmp_ = None
    try:
        try:
            nb = read_notebook(env, cwd)                          # F1: read once
            rep["notebook_sha256"] = nb["sha256"]
            rep["freeze_id"] = frozen_here(home, nb["document"])  # guard 1: the plan and the window are held to it
            _window_of(home, session, rep["freeze_id"])
            rep["sources"] = {"tabs": {}, "page": {}}
            payload, G, ai_tabs, expect = gather(jobs, nb, env, home, adir, rep, cwd)
            shape = check_graph(G)                                # I7
            loc = _s1local()
            sw = loc.sweep(home, payload, tmp_root=adir)          # build8: every local source read before the attempt
            rep["local"] = {"expected": loc.expected(sw), "files": sw.files, "summary": loc.summary(sw),
                            "projects": sorted(sw.boards), "turns_left_out": sw.turns_left}
            # build9 §4: the page's captures, every guard of §2 (P0 by the copy jobs' done time), before the attempt
            ps = page_gather(home, _need_session(session), nb.get("page"), None, rep.get("copy_done"),
                             lock_at)
            pg = _s1page()
            page_expected = pg.expected(ps)                       # build9 judge B1 (c): guarded, never a traceback
            rep["sources"]["page"] = page_sources(ps)
        except Fault as e:
            rep["fault"] = {"class": e.cls_word, "words": e.detail}
            write_report(rep, home)
            raise
        except Refused as e:
            rep["fault"] = {"class": classify(str(e)), "words": str(e)}
            write_report(rep, home)
            raise Fault(classify(str(e)), detail=str(e))
        except Exception as e:  # noqa: BLE001 - F3: no word of a tab leaves on a shape not foreseen
            rep["fault"] = {"class": "malformed", "words": "%s: %s" % (type(e).__name__, e)}
            write_report(rep, home)
            raise Fault("malformed (%s)" % type(e).__name__)
        _withdraw_earlier(actor, home)                            # F7
        aid = "a" + uuid.uuid4().hex[:12]
        sha = hashlib.sha256(payload).hexdigest()
        rep.update({"client_id": aid, "graph_sha256": sha, "tabs_read": shape["tabs_read"]})
        rep["page"] = {"expected": page_expected, "address_sha256": ps.address_sha256,   # build9 R1
                       "summary": dict(ps.summary, harness_extra=ps.harness_extra)}   # a count, never a name
        write_report(rep, home)
        _write0600(imported_path(home), payload)

        def guard(t):
            w = why_not_first(t.c, t.seq, core.read_state(home) or {})
            if w:
                raise Refused("not the first: %s" % w)
            if frozen_here(home, nb["document"]) != rep["freeze_id"]:      # guard 1 again, inside the transaction
                raise Fault("other-freeze", detail="the freeze changed under the import")

        confirmed_late = False
        details = []

        def classed(msg):                                         # F3: the words to the report, the word onward
            details.append(msg)
            return classify(msg)

        def then(t):                                              # one transaction: local, page, then P3 again
            loc.apply_into(t, sw, _turns().FirstImportOnly)
            pg.apply_into(t, ps)
            t.put("meta", {"k": "import_freeze"}, {"v": rep["freeze_id"]})
            t.put("meta", {"k": "carried"}, {"v": json.dumps(carried_by(sw), sort_keys=True)})
            pg.recheck(home, session, ps)                         # build9 P3 after the last put, before the commit

        try:
            ack = transfer.import_graph(None, ai_root=None, actor=actor, home=home, guard=guard, client_id=aid,
                                        payload=payload, ai_tabs=ai_tabs, expect_ai=expect, classify=classed,
                                        then=then)
            seq = ack["seq"]
        except Refused as e:                                      # Refused is a StoreFail: caught first
            if details:
                e.detail = details[-1]
            raise _fault(rep, aid, e, G, home, Refused)
        except StoreFail as e:
            seq = _late(aid, home)                                # B4.3
            if seq is None:
                raise _fault(rep, aid, e, G, home, StoreFail)
            confirmed_late = True
        except Exception as e:  # noqa: BLE001 - R5: malformed: the class word and the type name only
            raise _fault(rep, aid, e, G, home, Refused, word="malformed")
        rep["seq"] = seq
        rep["local"]["redraw"] = sw.redraw                        # build8 judge R8: found by blind=0 and meta.origin
        rep["local"]["summary"].setdefault("history", {})["redraw"] = "some" if sw.redraw else "none"
        write_report(rep, home)
        _ensure_state(rep, seq, home)                             # F9
        cmp_ = _check(rep, home)
    finally:
        removal = _cleanup(rep, env, home, adir, aid, actor)
        rep["removal"] = removal
        if "fault" not in rep:                                    # judge R3: the tools' words only for a fault
            rep["steps"] = [{"tool": x.get("tool"), "rc": x.get("rc")} for x in rep.get("steps") or []]
            rep.pop("lift_errors", None)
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
        core.merge_state({STATE_KEY: {"seq": seq, "at": journal.now(), "graph_sha256": rep.get("graph_sha256"),
                                       "freeze_id": rep.get("freeze_id")}}, home)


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
    word = word or getattr(e, "cls_word", None) or classify(str(e))
    try:
        counts = fault_counts(G)
    except Exception:  # noqa: BLE001 - R5: a malformed graph gives no counts
        counts = {}
    rep["fault"] = {"class": word, "words": getattr(e, "detail", None) or str(e)}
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
