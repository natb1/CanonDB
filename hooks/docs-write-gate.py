"""The docs-write gate: once the notebook is frozen, refuse every write of it by a Docs connector or by the page tool,
and of it alone.

A PreToolUse hook on a connector's writing tools (update, batch, create, delete), whatever the server is called, and on
the page tool, `Artifact`, of which it refuses a `delete` and a `publish` whose `url` is the frozen document's. The
documents refused, compared by id as the notebook's own gate compares them (`doc_id`, `aimed`, `addresses` of
hooks/notebook-gate.py):

- the one the flag names (tools/hypo/record.py), in every project;
- the project's own, where its `.principal/notebook.json` says `"frozen": true`, whatever the flag says: both the one of
  the directory the session was started in and the nearest one of the directory it works in, either one's mark enough;
- where the flag cannot be told (a RecordFault, or record.py not loading), every one that can be read: state.json's, the
  store's, the key files'. Where there is none and one of them could not be read, every write of a Docs server.

Another document's write gets no opinion, and none is given while nothing is frozen. A call to a Docs server that names
no document the gate can read is refused while something is, and so is a page `delete` whose address it cannot read. A
read is never denied.

A page has two addresses: `claude.ai/code/artifact/<uuid>`, and `claude.ai/artifact/<id>` where the id is the same
number in base 58 (`long_id`). Either names the document, whichever of the two the flag or the key file holds. The short
one in another case, or cut to its first twelve letters or more, names it too (`near`): base 58 tells case apart, so no
address of it is written so, and refusing one costs nothing.

A `publish` with no `url` passes, though the page tool may put it at the address a file was published to before: such a
page is never the notebook.

The single opening: `principal switch line open` writes `<home>/switch/line-open.json` {session, doc, at}. The gate takes
it (renamed `.used`) and lets one `update` of that document by that session pass, within ten minutes, unless the line of
this freeze is done. It takes it only for a call that the notebook's own gate lets by (`line_let_by`), so that a refused
one leaves the opening as it stands. Refusals name no id, address or path."""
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
import uuid
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
RECORD = os.path.join(TOOLS, "hypo", "record.py")
NOTEBOOK_GATE = os.path.join(HERE, "notebook-gate.py")
WRITING = re.compile(r"^mcp__(.+)__(update|batch|create|delete)$")
DOCS = re.compile(r"docs", re.I)
PAGE = "Artifact"
PASSING = frozenset({"read", "list", "open", "pin", "unpin", "quickstart"})      # the page tool's, which write no page
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
MINUTES = 10
NEAR = 12                                           # letters of a short id that are enough to refuse by

FROZEN = ("The notebook is frozen and is not written any more; it is kept as it stands. Where the record is now: "
          "`principal switch check`. At `store`, write it with `principal write`; while the record is moving, hold the "
          "words until it has moved.")
FAULT = ("Where the record is cannot be told (`principal switch check` says why), so the notebook is not written until "
         "that is mended.")
UNCLEAR = ("The notebook is frozen, and this call names no document the gate can read. Name another document by its "
           "container to write it.")
PAGE_UNCLEAR = ("The notebook is frozen, and this page call does not say plainly which page it changes. Give the page's "
                "whole address in `url`.")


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


def key_files(cwd, env) -> list:
    """The notebook files' objects, at most two: `CLAUDE_PROJECT_DIR`'s, and the nearest of the cwd and what is above it.
    False for one that cannot be read. Both, since a session started in one checkout may work in another."""
    where = []
    here = os.path.abspath(cwd) if isinstance(cwd, str) and cwd else None
    while here:
        where.append(here)
        here = None if os.path.dirname(here) == here else os.path.dirname(here)
    out = []
    for dirs in ([env.get("CLAUDE_PROJECT_DIR")], where):
        p = next((p for p in (os.path.join(d, ".principal", "notebook.json") for d in dirs if d) if os.path.lexists(p)),
                 None)
        if p is None:
            continue
        try:
            with open(p, encoding="utf-8-sig") as fh:
                got = json.load(fh)
        except (OSError, ValueError, RecursionError):
            got = False
        out.append(got if isinstance(got, dict) else False)
    return out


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
    keys = key_files(cwd, env)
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
        untold = untold or False in keys
    for key in keys:
        if key and (fault or key.get("frozen") not in (None, False)):
            ids.add(_id(key.get("artifact")))
    ids -= {None}
    return ids | {i for v in ids for i in long_ids(v)}, flag, fault, untold


# ---------------------------------------------------------------- the short form of an address

def long_id(word):
    """The UUID that one word spells in base 58, as the short page address does; None where it spells none."""
    if not 16 <= len(word) <= 22 or not all(ch in B58 for ch in word):
        return None
    n = 0
    for ch in word:
        n = n * 58 + B58.index(ch)
    return str(uuid.UUID(int=n)) if n < 1 << 128 else None


def long_ids(text) -> set:
    """Every UUID a text holds in the short form; case counts there, so the text comes as it was given."""
    return {i for i in map(long_id, re.split(r"[^0-9A-Za-z]+", text)) if i} if isinstance(text, str) else set()


def near(text, doc) -> bool:
    """Whether a text holds the short form of a document's UUID, whole or cut to a beginning of `NEAR` letters or more,
    in any case. For refusing alone: it says which document a call may be meant for, never which it names."""
    found = UUID.search(doc)
    if not found or not isinstance(text, str):
        return False
    n, short = int(found.group(0).replace("-", ""), 16), ""
    while n:
        n, r = divmod(n, 58)
        short = B58[r] + short
    return any(len(w) >= NEAR and short.lower().startswith(w.lower()) for w in re.split(r"[^0-9A-Za-z]+", text))


def _named(G, field) -> str:
    """The one id a field names: a short form's UUID, else as the notebook's gate reads it."""
    tail = re.split(r"[?#]", G.plain(field).strip())[0].rstrip("/").rsplit("/", 1)[-1].rsplit("-", 1)[-1]
    return long_id(tail) or G.doc_id(field)


def _hits(G, field, docs) -> bool:
    return any(G.aimed(field, d) or near(G.plain(field), d) for d in docs) or bool(long_ids(G.plain(field)) & docs)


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
    return any(t.lower().replace("-", "") in flat for t in tails if t) or bool(long_ids(text) & set(ids)) \
        or any(near(text, i) for i in ids)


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
            return ("frozen" if any({G.doc_id(f), _named(G, f)} & docs or any(near(G._segment(f), d) for d in docs)
                                    for f in fields) else "other"), set()
        hit = any(_hits(G, f, docs) for f in fields)
        return ("frozen" if hit else "other"), {_named(G, f) for f in fields}
    except Exception:                                # Unclear, or the notebook's gate itself not loading
        if not docs_like:
            return "other", set()
        try:
            return ("frozen" if crude(json.dumps(given), ids) else "unclear"), set()
        except (TypeError, ValueError, RecursionError):
            return "unclear", set()


# ---------------------------------------------------------------- the page tool

def page_act(given):
    """(`delete` | `write` | None where the call writes no page that stands, its url). An absent action is `publish`; one
    that is not known is a write; one that is no word, and an input that is no object, may be a delete."""
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except (ValueError, RecursionError):
            pass
    if not isinstance(given, dict):
        return "delete", None
    act, url = given.get("action"), given.get("url")
    act = "publish" if act is None else act.strip().lower() if isinstance(act, str) else "delete"
    if act in PASSING or act != "delete" and (url is None or url == ""):
        return None, url
    return ("delete" if act == "delete" else "write"), url


def page(act, url, ids) -> str:
    """`frozen` | `other` | `unclear`: the page a delete or a publish onto an address is for."""
    if not isinstance(url, str) or not url.strip():
        return "unclear"
    try:
        G = _load("principal_notebook_gate", NOTEBOOK_GATE)
        if _hits(G, url, {G.doc_id(i) for i in ids}):
            return "frozen"
        known = UUID.fullmatch(_named(G, url))
    except Exception:                                # the notebook's gate not loading, or an address it cannot read
        if crude(url, ids):
            return "frozen"
        known = UUID.search(url) or long_ids(url)
    return "other" if known or act != "delete" else "unclear"


def decide_page(call, env) -> dict:
    act, url = page_act(call.get("tool_input"))
    if not act:
        return {}
    ids, _, fault, untold = frozen_ids(call.get("cwd"), env)
    if not ids:
        return deny(FAULT) if fault and untold else {}
    what = page(act, url, ids)
    if what == "other":
        return {}
    return deny(FAULT if fault else FROZEN if what == "frozen" else PAGE_UNCLEAR)


# ---------------------------------------------------------------- the single opening

def line_let_by(call, env) -> bool:
    """Whether hooks/notebook-gate.py, run beside this gate, has nothing against the call: asked before the opening is
    taken. Under a server's name that gate is not started for, or where it does not load, no."""
    try:
        G = _load("principal_notebook_gate", NOTEBOOK_GATE)
        return call.get("tool_name") in G.UPDATES and G.decide(call, env) == {}
    except Exception:
        return False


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
    if tool == PAGE:
        return decide_page(call, env)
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
            and line_let_by(call, env) and opened(call, flag, env):
        return {}
    return deny(FAULT if fault else FROZEN)


def doc_id(value) -> str:
    return _named(_load("principal_notebook_gate", NOTEBOOK_GATE), value)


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
            tool = str(call.get("tool_name"))
            out = deny(FAULT) if (page_act(call.get("tool_input"))[0] if tool == PAGE
                                  else DOCS.search(tool) and WRITING.match(tool)) else {}
    else:                                            # not to be read: refused where it holds a frozen document's id
        ids, _, fault, untold = frozen_ids(os.getcwd(), os.environ)
        text = raw.decode("utf-8", "replace")
        if '"%s"' % PAGE in text and "delete" in text and (ids or fault and untold):
            out = deny(FAULT if fault else PAGE_UNCLEAR)
        else:
            out = deny(UNCLEAR) if crude(text, ids) else {}
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
