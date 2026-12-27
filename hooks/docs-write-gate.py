"""The docs-write gate: once the notebook is frozen, refuse every write of it by a Docs connector, and of it alone.

A PreToolUse hook on a connector's writing tools (update, batch, create, delete), whatever the server is called. The
documents refused, compared by id as the notebook's own gate compares them (`doc_id`, `aimed`, `addresses` of
hooks/notebook-gate.py):

- the one the flag names (tools/hypo/record.py), in every project;
- the project's own, where its nearest `.principal/notebook.json` says `"frozen": true`, whatever the flag says;
- where the flag cannot be told (a RecordFault, or record.py not loading), every one that can be read: state.json's, the
  store's, the key file's. Where there is none and one of them could not be read, every write of a Docs server.

Another document's write gets no opinion, and none is given while nothing is frozen. A call to a Docs server that names
no document the gate can read is refused while something is. A read is never denied.

The single opening: `principal switch line open` writes `<home>/switch/line-open.json` {session, doc, at}. The gate takes
it (renamed `.used`) and lets one `update` of that document by that session pass, within ten minutes, unless the line of
this freeze is done. Refusals name no id, address or path."""
from __future__ import annotations

import datetime
import hashlib
import importlib.util
import json
import os
import re
import secrets
import sqlite3
import sys
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
RECORD = os.path.join(TOOLS, "hypo", "record.py")
NOTEBOOK_GATE = os.path.join(HERE, "notebook-gate.py")
WRITING = re.compile(r"^mcp__(.+)__(update|batch|create|delete)$")
DOCS = re.compile(r"docs", re.I)
MINUTES = 10

FROZEN = ("The notebook is frozen and is not written any more; it is kept as it stands. Where the record is now: "
          "`principal switch check`. At `store`, write it with `principal write`; while the record is moving, hold the "
          "words until it has moved.")
FAULT = ("Where the record is cannot be told (`principal switch check` says why), so the notebook is not written until "
         "that is mended.")
UNCLEAR = ("The notebook is frozen, and this call names no document the gate can read. Name another document by its "
           "container to write it.")


def _load(name, path):
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- what is frozen

def home_of(env) -> str:
    h = env.get("PRINCIPAL_HOME") or os.path.join("~", ".claude", "principal")
    return os.path.abspath(os.path.expanduser(h))


def key_file(cwd, env):
    """The nearest notebook file's object, `CLAUDE_PROJECT_DIR` first, then the cwd and what is above it; None where
    there is none, False where it cannot be read."""
    where = [env.get("CLAUDE_PROJECT_DIR")]
    here = os.path.abspath(cwd) if isinstance(cwd, str) and cwd else None
    while here:
        where.append(here)
        here = None if os.path.dirname(here) == here else os.path.dirname(here)
    for d in where:
        p = os.path.join(d, ".principal", "notebook.json") if d else ""
        if not p or not os.path.lexists(p):
            continue
        try:
            with open(p, encoding="utf-8-sig") as fh:
                got = json.load(fh)
        except (OSError, ValueError, RecursionError):
            return False
        return got if isinstance(got, dict) else False
    return None


def _id(value):
    """An address or an id where the value can be one, else None."""
    return value if isinstance(value, str) and value.strip() \
        and value.strip().lower() not in ("true", "false", "null", "none") else None


def _places(home) -> list:
    """What state.json and the store each hold as `docs_frozen`; True for one that stands and cannot be read."""
    out = []
    try:
        with open(os.path.join(home, "state.json"), encoding="utf-8") as fh:
            out.append(json.load(fh).get("docs_frozen"))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError, RecursionError):
        out.append(True)
    db = os.path.join(home, "store", "principal.db")
    if os.path.lexists(db):
        try:
            c = sqlite3.connect("file:%s?mode=ro" % quote(db), uri=True, timeout=0.2)
            try:
                row = c.execute("SELECT v FROM meta WHERE k='docs_frozen'").fetchone()
            finally:
                c.close()
            out.append(row[0] if row else None)
        except sqlite3.Error:
            out.append(True)
    return out


def frozen_ids(cwd, env):
    """(ids, flag or None, fault, untold): the documents refused; whether the flag could not be told, and whether then
    a place that may name one could not be read."""
    home, ids, flag, fault, untold = home_of(env), set(), None, False, False
    key = key_file(cwd, env)
    try:
        flag = _load("principal_record", RECORD).read(home)
    except Exception:                                # a RecordFault, or record.py itself: either way not to be told
        fault = True
    if flag is not None:
        ids.add(flag.frozen)
    else:
        for v in _places(home):
            ids.add(_id(v))
            untold = untold or bool(v and not _id(v))
        untold = untold or key is False
    if key and (fault or key.get("frozen") not in (None, False)):
        ids.add(_id(key.get("artifact")))
    return ids - {None}, flag, fault, untold


# ---------------------------------------------------------------- what the call names

def _docs_like(server, given) -> bool:
    """Whether a call is a Docs connector's: by the server's name, or by the shape of what it is given."""
    if DOCS.search(server):
        return True

    def part(v):
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except (ValueError, RecursionError):
                return {}
        return v if isinstance(v, dict) else {}
    given = part(given)
    return part(given.get("container")).get("kind") == "project" or "object" in part(given.get("ref")) \
        or "batch" in given


def crude(text, ids) -> bool:
    """Whether a text holds one of the ids, hyphens and case aside: for a call the notebook's gate cannot read."""
    flat = text.lower().replace("-", "")
    tails = (re.split(r"[?#]", i)[0].rstrip("/").rsplit("/", 1)[-1] for i in ids)
    return any(t.lower().replace("-", "") in flat for t in tails if t)


def _aimed(server, tool, given, ids):
    """(`frozen` | `other` | `unclear`, the ids of the documents the call names)."""
    docs_like = _docs_like(server, given)
    try:
        G = _load("principal_notebook_gate", NOTEBOOK_GATE)
        docs = {G.doc_id(i) for i in ids}
        try:
            fields = G.addresses(tool, given)
        except G.Unclear:
            if docs_like:
                raise
            # no call this gate knows: refused only where a value of it is the document's address and nothing else
            fields = [v for v in (given.values() if isinstance(given, dict) else ())
                      if isinstance(v, str) and v.strip() and not re.search(r"\s", v.strip())]
            return ("frozen" if any(G.doc_id(f) in docs for f in fields) else "other"), set()
        hit = any(G.aimed(f, d) for f in fields for d in docs)
        return ("frozen" if hit else "other"), {G.doc_id(f) for f in fields}
    except Exception:                                # Unclear, or the notebook's gate itself not loading
        if not docs_like:
            return "other", set()
        try:
            return ("frozen" if crude(json.dumps(given), ids) else "unclear"), set()
        except (TypeError, ValueError, RecursionError):
            return "unclear", set()


# ---------------------------------------------------------------- the single opening

def opened(call, flag, env) -> bool:
    """Take the opening, where one stands for this session and the flag's document: it lets one call pass."""
    d = os.path.join(home_of(env), "switch")
    path = os.path.join(d, "line-open.json")
    done = "line-done-%s.json" % hashlib.sha256(flag.freeze_id.encode()).hexdigest()[:12]   # as store/frozen.py names it
    try:
        with open(path, encoding="utf-8") as fh:
            o = json.load(fh)
        age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(o["at"].replace("Z", "+00:00"))
        if not (o["session"] and o["session"] == call.get("session_id") and o["doc"] == flag.frozen
                and datetime.timedelta(0) <= age <= datetime.timedelta(minutes=MINUTES)) \
                or os.path.lexists(os.path.join(d, done)):
            return False
        mine = "%s.taken-%s" % (path, secrets.token_hex(4))
        os.rename(path, mine)                        # of two calls at once, one has it
        if os.path.lexists(path + ".used"):          # an earlier opening of this freeze or another: kept
            os.rename(path + ".used", "%s.used-%s" % (path, secrets.token_hex(4)))
        os.rename(mine, path + ".used")
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False


# ---------------------------------------------------------------- the decision

def deny(reason) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def decide(call, env=None) -> dict:
    env = os.environ if env is None else env
    tool = (call or {}).get("tool_name")
    m = WRITING.match(tool) if isinstance(tool, str) else None
    if not m:
        return {}
    server, verb = m.groups()
    ids, flag, fault, untold = frozen_ids(call.get("cwd"), env)
    given = call.get("tool_input")
    if not ids:
        return deny(FAULT) if fault and untold and _docs_like(server, given) else {}
    what, named = _aimed(server, tool, given, ids)
    if what == "other":
        return {}
    if what == "unclear":
        return deny(FAULT if fault else UNCLEAR)
    if verb == "update" and named and flag is not None and flag.frozen and named == {doc_id(flag.frozen)} \
            and opened(call, flag, env):
        return {}
    return deny(FAULT if fault else FROZEN)


def doc_id(value) -> str:
    return _load("principal_notebook_gate", NOTEBOOK_GATE).doc_id(value)


def main() -> int:
    raw = sys.stdin.buffer.read()
    try:
        call = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        call = None
    if isinstance(call, dict):
        try:
            out = decide(call)
        except Exception:                            # a hook that falls over would let the call pass
            out = deny(FAULT) if DOCS.search(str(call.get("tool_name"))) and WRITING.match(str(call.get("tool_name"))) \
                else {}
    else:                                            # not to be read: refused where it holds a frozen document's id
        ids = frozen_ids(os.getcwd(), os.environ)[0]
        out = deny(UNCLEAR) if crude(raw.decode("utf-8", "replace"), ids) else {}
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
