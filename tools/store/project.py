"""Projection of the store to the page's data, the exploring page's data, and the page's inbox (DESIGN §7, B5).

Every function writes files only under the DIR its caller names; nothing is published and nothing is sent (item 30:
neither graph published unless explicitly permitted). The inbox holds acts only, never the user's words (item 25).
One store write per call: `projection` rows (kind `project`) or one `inbox` row (kind `inbox`)."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re

from . import core, journal
from .roles import Actor, Refused, require_command, require_read

__all__ = ["project_ordo", "project_explore", "inbox_add", "ack", "ORDO_DOCS"]

ORDO_DOCS = ("current", "rule", "agenda")          # plus every `ticks-<day>`
SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,127}$")
TICKS = re.compile(r"^ticks-[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
OPEN_LINE = "state IS NULL OR state <> 'closed'"
HOOK = Actor(kind=None, session="hook", call=None, agent_id=None, terminal=False)
INBOX_BODY = {"tick": ("day", "key", "v"), "ack": ("name", "at"), "verdict": ("question_sha", "word")}
VERDICT_WORDS = ("approved", "refused")
MAX_STR = 64


def _iso() -> str:
    """A full ISO date, to the microsecond, UTC."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")


def _dump(v) -> bytes:
    return (json.dumps(v, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")


# ---------------------------------------------------------------- the target directory

def _inside_git(path) -> str | None:
    p = path
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return p
        up = os.path.dirname(p)
        if up == p:
            return None
        p = up


def check_dir(dirpath) -> str:
    """The DIR a projection may write to: it exists, is a directory, lies under no `web/` directory and in no git
    work tree (RELEVANCE §3: no file is written in a checkout). Refused naming why."""
    if not dirpath:
        raise Refused("no directory named")
    d = os.path.realpath(dirpath)
    if not os.path.isdir(d):
        raise Refused(f"{dirpath} is not an existing directory")
    if "web" in d.split(os.sep):
        raise Refused(f"{dirpath} lies under a web/ directory; a projection is never written where it is served")
    g = _inside_git(d)
    if g:
        raise Refused(f"{dirpath} lies in the git work tree {g}; no file is written in a checkout")
    return d


def _write_tmp(path, data: bytes) -> str:
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}-{os.urandom(4).hex()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        _rm(tmp)
        raise
    return tmp


def _rm(p):
    try:
        os.unlink(p)
    except OSError:
        pass


def _top_seq(conn) -> int:
    """The store's highest txn seq on this connection: a withdrawal or a close moves it (JUDGE S0-3 R7)."""
    return conn.execute("SELECT coalesce(max(seq), 0) FROM txn").fetchone()[0]


def _land(files: dict, d: str, record, payload: dict, home, prune=None) -> dict:
    """Temp files first, then the one store write of `projection` rows, then the renames. Any failure before the
    renames leaves no file of this call behind. With `prune` (a name prefix), the `projection` rows and the files
    under it not in this projection are removed (JUDGE S0-3 R7: a closed line leaves nothing standing)."""
    tmps: list = []
    try:
        for rel, data in files.items():
            tmps.append((_write_tmp(os.path.join(d, rel), data), os.path.join(d, rel)))

        def apply(t):
            for name, (seq, at) in record.items():
                t.put("projection", {"name": name}, {"seq": seq, "at": at})
            if prune:
                for (name,) in t.c.execute("SELECT name FROM projection WHERE name LIKE ? ORDER BY name",
                                           (prune + "%",)).fetchall():
                    if name not in record:
                        t.drop("projection", {"name": name})
        ack = core.attempt("project", payload.pop("_actor"), json.dumps(payload, sort_keys=True).encode(), apply,
                           home=home)
        for tmp, final in tmps:
            os.replace(tmp, final)
            os.chmod(final, 0o600)
        tmps = []
        if prune:
            sub = os.path.join(d, prune)
            keep = {os.path.abspath(os.path.join(d, rel)) for rel in files}
            for fn in (sorted(os.listdir(sub)) if os.path.isdir(sub) else []):
                p = os.path.abspath(os.path.join(sub, fn))
                if fn.endswith(".json") and p not in keep:
                    _rm(p)
        return ack
    finally:
        for tmp, _ in tmps:
            _rm(tmp)


# ---------------------------------------------------------------- the projection's stamp

def _sitting_open(home) -> str | None:
    """state.json's open sitting: key `sitting`, a string id or an object with `id` (reading P2); absent: None."""
    st = core.read_state(home) or {}
    s = st.get("sitting")
    if isinstance(s, dict):
        s = s.get("id")
    return s if isinstance(s, str) and s else None


def _fault(home) -> int | None:
    try:
        n = sum(1 for r in journal.lines(open_only=True, home=home) if r.get("state") == "failed")
    except Exception:                                   # an unreadable journal is not a projection's fault to raise
        return None
    return n if n > 0 else None


def _stamp(source_seq, projected_at, due_by, home) -> dict:
    return {"source_seq": source_seq, "projected_at": projected_at, "sitting_open": _sitting_open(home),
            "due_by": due_by, "fault": _fault(home)}


def _body(what, text):
    try:
        v = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        v = None
    if not isinstance(v, dict):
        raise Refused(f"{what}: its body is not a JSON object; nothing written")
    if "_projection" in v:
        raise Refused(f"{what}: its body carries a `_projection` key of its own; nothing written")
    return v


# ---------------------------------------------------------------- project ordo

def project_ordo(actor: Actor, dirpath, home=None) -> dict:
    """`principal project ordo DIR`: ordo/current, rule, agenda, ticks-<day> and lines/<id>, each the stored body
    plus `_projection`. Returns {ok, seq, files, projected_at}."""
    require_command(actor, "project")
    d = check_dir(dirpath)
    c = core.open_store(home, "ro")
    try:
        pages = c.execute("SELECT name, body, seq FROM page_doc WHERE owner=? ORDER BY name",
                          (core.DEFAULT_OWNER,)).fetchall()
        lines = c.execute(f"SELECT id, body, seq FROM line WHERE owner=? AND ({OPEN_LINE}) ORDER BY id",
                          (core.DEFAULT_OWNER,)).fetchall()
        top = _top_seq(c)
    finally:
        c.close()
    docs, seqs = {}, []
    for name, body, seq in pages:
        if name in ORDO_DOCS or name.startswith("ticks-"):
            if name not in ORDO_DOCS and not TICKS.match(name):
                raise Refused(f"page_doc {name!r}: not a name a file may take; nothing written")
            docs[f"ordo/{name}.json"] = (f"ordo/{name}", _body(f"page_doc {name}", body))
            seqs.append(seq)
    for lid, body, seq in lines:
        if not SAFE.match(lid):
            raise Refused(f"line {lid!r}: not a name a file may take; nothing written")
        docs[f"lines/{lid}.json"] = (f"lines/{lid}", _body(f"line {lid}", body))
        seqs.append(seq)
    if not docs:
        raise Refused("no page_doc or open line to project; nothing written")
    cur = docs.get("ordo/current.json")
    due = cur[1].get("due_by") if cur else None
    at = _iso()
    stamp = _stamp(top, at, due if due else None, home)          # the store's seq read (JUDGE S0-3 R7)
    files = {rel: _dump({**b, "_projection": stamp}) for rel, (_, b) in docs.items()}
    record = {name: (stamp["source_seq"], at) for name, _ in docs.values()}
    ack = _land(files, d, record, {"_actor": actor, "project": "ordo", "names": sorted(record), "at": at}, home,
                prune="lines/")
    return {"ok": True, "seq": ack["seq"], "files": sorted(files), "projected_at": at}


# ---------------------------------------------------------------- project explore

def explore_data(conn) -> tuple[list, int]:
    """Nodes of sides user and tradition only (never withdrawn): id, side, project, question, raisers (user or
    tradition nodes with a term edge to it), theses (title, text, voice; every thesis on the node, JUDGE S0-3 R5), tradition
    edges (to and from user or tradition nodes). Reads node, thesis and edge only. Returns (nodes, max node seq)."""
    rows = conn.execute("SELECT rid, id, side, project, question, seq FROM node WHERE side IN ('user', 'tradition') "
                        "AND (state IS NULL OR state <> 'withdrawn') ORDER BY id").fetchall()
    by = {r[0]: r for r in rows}
    out, top = [], 0
    for rid, nid, side, project, question, seq in rows:
        top = max(top, seq or 0)
        theses = [{"title": a, "text": b, "voice": v} for a, b, v in conn.execute(
            "SELECT title, text, voice FROM thesis WHERE node=? ORDER BY ord",      # every thesis, voice shown (R5)
            (rid,))]
        raisers = sorted({by[s][1] for (s,) in conn.execute(
            "SELECT src FROM edge WHERE dst=? AND kind='term'", (rid,)) if s in by})
        trad = sorted({by[o][1] for (o,) in conn.execute(
            "SELECT dst FROM edge WHERE src=? AND kind='tradition' UNION SELECT src FROM edge WHERE dst=? "
            "AND kind='tradition'", (rid, rid)) if o in by and o != rid})
        out.append({"id": nid, "side": side, "project": project, "question": question, "raisers": raisers,
                    "theses": theses, "tradition": trad})
    return out, top


def project_explore(actor: Actor, dirpath, home=None) -> dict:
    """`principal project explore DIR`: DIR/explore.json for web/explore.html. Returns {ok, seq, path, sha256,
    nodes}."""
    require_command(actor, "project")
    require_read(actor, ("user", "tradition"))
    d = check_dir(dirpath)
    c = core.open_store(home, "ro")
    try:
        nodes, _ = explore_data(c)
        top = _top_seq(c)                                         # the store's seq read (JUDGE S0-3 R7)
    finally:
        c.close()
    at = _iso()
    data = _dump({"nodes": nodes, "_projection": _stamp(top, at, None, home)})
    ack = _land({"explore.json": data}, d, {"explore": (top, at)},
                {"_actor": actor, "project": "explore", "at": at}, home)
    return {"ok": True, "seq": ack["seq"], "path": os.path.join(d, "explore.json"),
            "sha256": hashlib.sha256(data).hexdigest(), "nodes": len(nodes)}


# ---------------------------------------------------------------- the inbox: acts only (item 25)

def _check_str(where, v, spaces):
    if len(v) > MAX_STR:
        raise Refused(f"{where} is longer than {MAX_STR} characters; the inbox takes acts, never words (item 25)")
    if not spaces and re.search(r"\s", v):
        raise Refused(f"{where} holds a space; the inbox takes acts, never words (item 25)")


def check_inbox(rec) -> tuple[str, str, dict]:
    if not isinstance(rec, dict) or set(rec) != {"artifact_id", "kind", "body"}:
        raise Refused("an inbox file is one object of exactly artifact_id, kind and body")
    aid, kind, body = rec["artifact_id"], rec["kind"], rec["body"]
    if not isinstance(aid, str) or not SAFE.match(aid) or len(aid) > MAX_STR:
        raise Refused(f"artifact_id must be 1 to {MAX_STR} characters of letters, digits and _.:-")
    if kind not in INBOX_BODY:
        raise Refused(f"inbox kind {kind!r} is not tick, ack or verdict; the user's words come by dictation only "
                      "(item 25)")
    if not isinstance(body, dict) or set(body) != set(INBOX_BODY[kind]):
        raise Refused(f"a {kind} body holds exactly {', '.join(INBOX_BODY[kind])}")
    for k, v in body.items():
        if isinstance(v, str):
            _check_str(f"{kind} {k}", v, spaces=(kind == "ack"))
        elif v is not None and not isinstance(v, (bool, int, float)):
            raise Refused(f"{kind} {k} must be a short string, a number, true, false or null")
    if kind == "verdict":
        if not (isinstance(body["question_sha"], str) and re.fullmatch(r"[0-9a-f]{64}", body["question_sha"])):
            raise Refused("verdict question_sha must be 64 lower-case hex digits")
        if body["word"] not in VERDICT_WORDS:
            raise Refused("verdict word must be approved or refused")
    if kind == "ack" and not all(isinstance(body[k], str) and body[k] for k in ("name", "at")):
        raise Refused("ack name and at must be non-empty strings")
    if kind == "tick" and not all(isinstance(body[k], str) and body[k] for k in ("day", "key")):
        raise Refused("tick day and key must be non-empty strings")
    return aid, kind, body


def inbox_add(actor: Actor, path, home=None) -> dict:
    """`principal inbox add FILE`: one act from the page, unique on its artifact id. Returns {ok, artifact_id,
    kind, seq}."""
    require_command(actor, "inbox")
    try:
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError) as e:
        raise Refused(f"inbox file unreadable: {type(e).__name__}")
    aid, kind, body = check_inbox(rec)

    def apply(t):
        if t.row("inbox", {"artifact_id": aid}) is not None:
            raise Refused(f"artifact {aid} is already in the inbox")
        t.put("inbox", {"artifact_id": aid}, {"kind": kind, "body": json.dumps(body, sort_keys=True),
                                              "seq": t.seq})
    ack = core.attempt("inbox", actor, json.dumps(rec, sort_keys=True).encode(), apply, home=home)
    return {"ok": True, "artifact_id": aid, "kind": kind, "seq": ack["seq"]}


# ---------------------------------------------------------------- the page's ack (switch wave's hook)

def ack(name, at, home=None) -> dict:
    """Sets projection.acked_at of `name` (the ArtifactData result hook, switch wave). An unknown name refused."""
    if not isinstance(name, str) or not name or not isinstance(at, str) or not at or len(at) > MAX_STR:
        raise Refused("ack names a projection and a time")

    def apply(t):
        if t.row("projection", {"name": name}) is None:
            raise Refused(f"no projection {name!r}")
        t.put("projection", {"name": name}, {"acked_at": at})
    core.attempt("project", HOOK, json.dumps({"ack": name, "at": at}, sort_keys=True).encode(), apply, home=home)
    return {"ok": True}
