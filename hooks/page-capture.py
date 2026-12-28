#!/usr/bin/env python3
"""The page capture of the store's first import (build9 PAGE-DELTA §1): a
PostToolUse and PostToolUseFailure hook on ArtifactData that records, for
the speaking session's open capture window only, what the page's database
returned to the interviewer's reads of `ordo` and `lines`, and every write
made while the window stands.

It decides nothing and prints nothing: its first act points fds 1 and 2 at
/dev/null, every path ends with status 0, a `kinds.py` that does not load
included. It makes no directory. The window is
`<store home>/store/s1/page/<session>/window.json`, written by
`first-import --capture-open` (tools/store/s1page.py), which also makes the
window's `<nonce>/` directory; where that directory does not stand nothing is
written, and no file but `window.json` is read before the window holds.

- A call whose `action` is not exactly get, list or query is a write: a
  `w-` record names the collections it touches (`collection` and each
  `writes[i].collection`; none readable, or none named: "*"), with no value
  of the call, while the window is at most WRITE_AGE old, whatever the
  thread or the state. On PostToolUseFailure the same with "*" and
  `failed: true`; a failed read writes nothing.
- A read (within AGE of the window) of a collection other than `ordo` or
  `lines`, or while the first import is not `offered`, writes nothing. A
  helper's read (`agent_id` truthy) writes a `d-` record `helper`; a main
  thread that is not the plugin's interviewer (an absent `agent_type`
  included) a `d-` record `not-interviewer`; neither is captured.
- A tool that stands in `ArtifactData`'s place (`page_stand_in` of kinds.py) is refused before it runs unless it is a
  plain read. One that ran all the same as no plain read is a write of "*"; its reads are not captured.
- An accepted read writes a `c-` record (PACKAGES.md "The seam"). A list with
  `out_dir` reads each file the tool saved, bound to the payload's id,
  version and size and to the window's `out_dir`, and copies its bytes to
  `b-<sha256>.json`; no body in the payload is ever copied. The directory the
  tool reports (`saved.dir`) is the one the files lie in,
  `<out_dir>/<collection>`; any other, `out_dir` itself included, is the
  problem `out-dir`.
- An input key the caller could have sent and the read does not take is named
  in `input_extra`, and the import refuses it. A top-level key beginning
  `__artifact` is never refused: it is taken as the harness's own because the
  tool's schema admits no unknown property; that is the harness's to hold, not
  checked here. One that is not of the known HARNESS_KEYS is noted in
  `harness_extra`, its name only.

Records are named by sha256(tool_use_id)[:24], so a call delivered twice is
recorded once. Every file is written to `<nonce>/.t-<pid>-<time_ns>`, linked
to its name and the temporary unlinked; bodies first, the `c-` record last.
"""

from __future__ import annotations

import os

try:  # first act (N10): nothing this hook does reaches either stream
    _null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(_null, 1)
    os.dup2(_null, 2)
except BaseException:  # noqa: BLE001 - a hook that cannot silence itself still writes nothing
    pass

import errno  # noqa: E402
import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import re  # noqa: E402
import stat  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
AGENTS = os.path.join(ROOT, "agents")
TOOLS = os.path.join(ROOT, "tools")

#: the seam's constants; tools/store/s1page.py holds the same (a test checks)
AGE = 900
WRITE_AGE = 7200
MAX_BODY = 8 << 20
MAX_STDIN = 256 << 20
MAX_WINDOW = 64 << 10

TOOL = "ArtifactData"
FAILURE = "PostToolUseFailure"
INTERVIEWER = "interviewer"
READS = ("get", "list", "query")
COLLECTIONS = ("ordo", "lines")
INPUT_KEYS = frozenset({"action", "url", "collection", "query", "out_dir", "doc_id"})
#: a top-level input key that begins so is taken as the harness's own (the docstring says on what ground), whatever
#: its value: never `input_extra`
HARNESS_PREFIX = "__artifact"
#: the baseline of them (build8/HOOK-SHAPE.md); any other is noted by name in `harness_extra`
HARNESS_KEYS = frozenset({"__artifactConsentAskCanReachUser", "__artifactConsentPin",
                          "__artifactDbReadTargetPin", "__artifactPlanConsentAsk"})
QUERY_KEYS = frozenset({"limit", "cursor"})
RESPONSE_KEYS = frozenset({"db_read"})
DB_READ_KEYS = frozenset({"op", "collection", "docs", "next_cursor", "saved", "doc_id", "found"})
DOC_KEYS = frozenset({"id", "version", "updatedAt", "data"})
SAVED_KEYS = frozenset({"dir", "files", "skipped"})
FILE_KEYS = frozenset({"id", "version", "updatedAt", "bytes", "path"})
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}\Z")
NONCE = re.compile(r"[0-9a-f]{32}\Z")


class Problem(Exception):
    """A problem of the whole capture: its word."""


def _sibling(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _name(tool_use_id, raw: bytes) -> str:
    """The record's 24 hex: of the call's id; where it has none, of the payload's bytes."""
    if isinstance(tool_use_id, str):
        return hashlib.sha256(tool_use_id.encode("utf-8", "surrogatepass")).hexdigest()[:24]
    return hashlib.sha256(b"payload\0" + raw).hexdigest()[:24]


# -- the window

def window(home: str, session: str):
    """(window, nonce directory) where this session's window stands whole, else None."""
    where = os.path.join(home, "store", "s1", "page", session)
    try:
        fd = os.open(os.path.join(where, "window.json"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        data = os.read(fd, MAX_WINDOW + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_WINDOW:
        return None
    w = json.loads(data.decode("utf-8"))
    if not isinstance(w, dict) or w.get("v") != 1 or w.get("session") != session:
        return None
    nonce, out_dir = w.get("nonce"), w.get("out_dir")
    if not isinstance(nonce, str) or not NONCE.match(nonce) or not _num(w.get("opened")):
        return None
    if not isinstance(out_dir, str) or not os.path.isabs(out_dir):
        return None
    d = os.path.join(where, nonce)
    try:
        if not stat.S_ISDIR(os.lstat(d).st_mode):
            return None
    except OSError:
        return None                                   # review B2: the hook makes no directory
    return w, d


def put(d: str, name: str, data: bytes) -> bool:
    """Write one file of the window: tmp, link, unlink. False where the name stood (EEXIST)."""
    tmp = os.path.join(d, ".t-%d-%d" % (os.getpid(), time.time_ns()))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(tmp, os.path.join(d, name))
        except OSError as e:
            if e.errno == errno.EEXIST:
                return False
            raise
        return True
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def put_record(d: str, name: str, rec: dict) -> bool:
    return put(d, name, json.dumps(rec, sort_keys=True, allow_nan=False).encode("utf-8"))


def recorded(d: str, h: str) -> bool:
    return any(os.path.lexists(os.path.join(d, "%s-%s.json" % (k, h))) for k in "cwd")


# -- writes

def collections_of(tool_input) -> list:
    """The collections a write names; ["*"] where any is unreadable or none is named (N2)."""
    if not isinstance(tool_input, dict):
        return ["*"]
    found = []
    if "collection" in tool_input:
        c = tool_input["collection"]
        if not isinstance(c, str) or not c:
            return ["*"]
        found.append(c)
    if "writes" in tool_input:
        ws = tool_input["writes"]
        if not isinstance(ws, list):
            return ["*"]
        for w in ws:
            c = w.get("collection") if isinstance(w, dict) else None
            if not isinstance(c, str) or not c:
                return ["*"]
            found.append(c)
    return sorted(set(found)) or ["*"]


# -- reads

def check_shape(tool_input: dict, resp, action: str, out_dir_in: bool) -> dict:
    """R4: the response's strict shape; its `db_read`, else Problem("response")."""
    if not isinstance(resp, dict) or set(resp) != RESPONSE_KEYS:
        raise Problem("response")
    db = resp["db_read"]
    if not isinstance(db, dict) or not set(db) <= DB_READ_KEYS:
        raise Problem("response")
    if not isinstance(db.get("collection"), str) or db["collection"] != tool_input.get("collection"):
        raise Problem("response")
    docs = db.get("docs")
    if not isinstance(docs, list):
        raise Problem("response")
    seen = set()
    for doc in docs:
        if not isinstance(doc, dict) or not set(doc) <= DOC_KEYS:
            raise Problem("response")
        if not isinstance(doc.get("id"), str) or not _int(doc.get("version")) or doc["id"] in seen:
            raise Problem("response")
        if "data" in doc and not isinstance(doc["data"], dict):
            raise Problem("response")
        seen.add(doc["id"])
    if "next_cursor" in db and db["next_cursor"] is not None and not isinstance(db["next_cursor"], str):
        raise Problem("response")
    if "found" in db and not isinstance(db["found"], bool):
        raise Problem("response")
    if "saved" in db:
        saved = db["saved"]
        if not isinstance(saved, dict) or set(saved) != SAVED_KEYS:
            raise Problem("response")
        if not isinstance(saved["dir"], str) or not isinstance(saved["files"], list) \
                or not isinstance(saved["skipped"], list):
            raise Problem("response")
        pairs = set()
        for f in saved["files"]:
            if not isinstance(f, dict) or not set(f) <= FILE_KEYS:
                raise Problem("response")
            if not isinstance(f.get("id"), str) or not _int(f.get("version")) or not _int(f.get("bytes")) \
                    or not isinstance(f.get("path"), str):
                raise Problem("response")
            key = (f["id"], f["version"])
            if key in pairs:
                raise Problem("response")
            pairs.add(key)
        if pairs != {(d["id"], d["version"]) for d in docs} or len(saved["files"]) != len(docs):
            raise Problem("response")
    elif action == "list" and out_dir_in:
        raise Problem("response")
    return db


def read_body(f: dict, doc: dict, collection: str, out_dir: str, opened: float, safe) -> bytes:
    """R3: the bytes of one saved file, bound to the payload and the window; else Problem(word)."""
    ident = doc["id"]
    if not safe.fullmatch(ident) or ident in (".", ".."):
        raise Problem("id")                                     # before any path is built
    path = f["path"]
    if not os.path.isabs(path) or os.path.basename(path) != ident + ".json" \
            or os.path.realpath(os.path.dirname(path)) != os.path.join(out_dir, collection):
        raise Problem("file")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise Problem("file")
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_mtime < opened - 2:
            raise Problem("file")
        size = f["bytes"]
        if size < 0 or size > MAX_BODY:
            raise Problem("bytes")
        chunks, left = [], size + 1
        while left > 0:
            got = os.read(fd, left)
            if not got:
                break
            chunks.append(got)
            left -= len(got)
        data = b"".join(chunks)
    finally:
        os.close(fd)
    if len(data) != size:
        raise Problem("bytes")
    try:
        body = json.loads(data.decode("utf-8"), parse_constant=_no_constant, object_pairs_hook=_no_twice)
        json.dumps(body, allow_nan=False, ensure_ascii=False).encode("utf-8")   # build9 judge B1: 1e999, a lone surrogate
    except (ValueError, RecursionError):
        raise Problem("json")
    if not isinstance(body, dict):
        raise Problem("json")
    if doc.get("data"):
        raise Problem("data")
    return data


def _no_constant(name):
    raise ValueError("constant %s" % name)


def _no_twice(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("key twice")
        out[k] = v
    return out


def capture(call: dict, raw: bytes, w: dict, d: str, h: str, at: float) -> None:
    """An accepted read: its bodies, then its `c-` record."""
    tool_input = call["tool_input"]
    action = tool_input["action"]
    query = tool_input.get("query")
    extra = sorted(k for k in tool_input if k not in INPUT_KEYS and not k.startswith(HARNESS_PREFIX))
    noted = sorted(k for k in tool_input if k.startswith(HARNESS_PREFIX) and k not in HARNESS_KEYS)
    if isinstance(query, dict):
        extra += sorted("query." + k for k in query if k not in QUERY_KEYS)
    out_in = tool_input.get("out_dir")
    saved = None
    rec = {"v": 1, "kind": "capture", "at": at, "began": None, "tool_use_id": None,
           "url": tool_input.get("url") if isinstance(tool_input.get("url"), str) else None,
           "action": action, "collection": tool_input["collection"], "cursor_in": None,
           "input_extra": extra, "harness_extra": noted, "doc_id_in": "doc_id" in tool_input,
           "out_dir": os.path.realpath(out_in) if isinstance(out_in, str) and os.path.isabs(out_in) else None,
           "saved_dir": None, "next_cursor": None, "skipped": 0, "found": None, "docs": [], "problems": []}
    bodies = []
    try:
        if not isinstance(call.get("tool_use_id"), str) or not _num(call.get("duration_ms")) \
                or call["duration_ms"] < 0:                                 # build9 judge B1 (a): began after at
            raise Problem("response")
        rec["tool_use_id"] = call["tool_use_id"]
        rec["began"] = at - call["duration_ms"] / 1000.0
        if query is not None and not isinstance(query, dict):
            raise Problem("response")
        cursor = query.get("cursor") if isinstance(query, dict) else None
        if cursor is not None and not isinstance(cursor, str):
            raise Problem("response")
        rec["cursor_in"] = cursor
        if action == "query":
            raise Problem("query")
        db = check_shape(tool_input, call.get("tool_response"), action, out_in is not None)
        rec["next_cursor"] = db.get("next_cursor")
        rec["found"] = db.get("found") if action == "get" else None
        saved = db.get("saved")
        if saved is not None:
            rec["saved_dir"] = os.path.realpath(saved["dir"]) if os.path.isabs(saved["dir"]) else None
            rec["skipped"] = len(saved["skipped"])
        if action == "get":
            rec["docs"] = [{"id": x["id"], "version": x["version"], "sha256": None, "bytes": None}
                           for x in db["docs"]]
            if not rec["docs"] and rec["found"] is False and isinstance(tool_input.get("doc_id"), str):
                rec["docs"] = [{"id": tool_input["doc_id"], "version": None, "sha256": None, "bytes": None}]  # judge R3
        elif out_in is None:
            raise Problem("no-out-dir")
        else:
            bodies = list_bodies(tool_input, db, w, rec)
    except Problem as p:
        rec["problems"].append(str(p))
        rec["docs"] = []
        bodies = []
    for data in bodies:
        put(d, "b-%s.json" % hashlib.sha256(data).hexdigest(), data)
    put_record(d, "c-%s.json" % h, rec)


def list_bodies(tool_input: dict, db: dict, w: dict, rec: dict) -> list:
    """R3 over a list with `out_dir`: fills `rec["docs"]`; the bytes to copy."""
    out_in = tool_input["out_dir"]
    if not isinstance(out_in, str) or not os.path.isabs(out_in):
        raise Problem("out-dir")
    saved = db["saved"]
    real = os.path.realpath(out_in)
    held = os.path.join(real, tool_input["collection"])         # where the tool saves; one of COLLECTIONS (run)
    if not os.path.isabs(saved["dir"]) or os.path.realpath(saved["dir"]) != held or real != w["out_dir"]:
        raise Problem("out-dir")
    try:
        st = os.lstat(out_in)
    except OSError:
        raise Problem("out-dir")
    if not stat.S_ISDIR(st.st_mode) or stat.S_IMODE(st.st_mode) != 0o700:
        raise Problem("out-dir")
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    from store import project
    files = {(f["id"], f["version"]): f for f in saved["files"]}
    bodies = []
    for doc in db["docs"]:
        entry = {"id": doc["id"], "version": doc["version"], "sha256": None, "bytes": None}
        try:
            data = read_body(files[(doc["id"], doc["version"])], doc, tool_input["collection"], real,
                             w["opened"], project.SAFE)
        except Problem as p:
            rec["problems"].append(str(p))
        else:
            entry["sha256"], entry["bytes"] = hashlib.sha256(data).hexdigest(), len(data)
            bodies.append(data)
        rec["docs"].append(entry)
    seen = []
    rec["problems"] = [p for p in rec["problems"] if not (p in seen or seen.append(p))]
    return bodies


def offered(env, cwd) -> bool:
    """Whether the store's first import reads `offered`; False where it cannot be read."""
    try:
        if TOOLS not in sys.path:
            sys.path.insert(0, TOOLS)
        from store import first_import
        return first_import.state(env=env, cwd=cwd).get("state") == "offered"
    except Exception:  # noqa: BLE001 - a state not read is no offer
        return False


def run(raw: bytes, env=None) -> None:
    env = os.environ if env is None else env
    kinds = _sibling("principal_kinds", "kinds.py")
    call = json.loads(raw.decode("utf-8"))
    if not isinstance(call, dict):
        return
    unjudged = kinds.page_stand_in(call.get("tool_name"), call.get("tool_input")) == "write"
    if call.get("tool_name") != TOOL and not unjudged:
        return
    session = call.get("session_id")
    if not isinstance(session, str) or not SESSION.match(session):
        return
    held = window(kinds.store_home(env), session)
    if held is None:
        return
    w, d = held
    at = time.time()
    age = at - w["opened"]
    tool_input = call.get("tool_input")
    action = tool_input.get("action") if isinstance(tool_input, dict) else None
    h = _name(call.get("tool_use_id"), raw)
    tid = call.get("tool_use_id") if isinstance(call.get("tool_use_id"), str) else None
    failed = call.get("hook_event_name") == FAILURE
    if unjudged or not (isinstance(action, str) and action in READS):          # a write, whoever made it
        if not 0 <= age <= WRITE_AGE or recorded(d, h):
            return
        put_record(d, "w-%s.json" % h, {"v": 1, "kind": "write", "at": at, "tool_use_id": tid,
                                        "action": action if isinstance(action, str) else None,
                                        "collections": ["*"] if failed or unjudged else collections_of(tool_input),
                                        "failed": failed})
        return
    if failed or not 0 <= age <= AGE:
        return
    if tool_input.get("collection") not in COLLECTIONS:
        return
    cwd = call.get("cwd")
    if not offered(env, cwd if isinstance(cwd, str) and cwd else None):
        return
    if recorded(d, h):
        return
    word = None
    if call.get("agent_id"):
        word = "helper"
    elif kinds.kind_of(call.get("agent_type"), (INTERVIEWER,), kinds.plugin_name(), cwd, env,
                       AGENTS) != INTERVIEWER:
        word = "not-interviewer"
    if word:
        put_record(d, "d-%s.json" % h, {"v": 1, "kind": "declined", "at": at, "tool_use_id": tid,
                                        "word": word})
        return
    capture(call, raw, w, d, h, at)


def main() -> None:
    try:
        raw = sys.stdin.buffer.read(MAX_STDIN)
        run(raw)
    except BaseException:  # noqa: BLE001 - the hook decides nothing and fails silent
        pass


if __name__ == "__main__":
    try:
        main()
    finally:
        os._exit(0)
