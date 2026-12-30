"""Projection of the store to the page's data, the exploring page's data, and the page's inbox (DESIGN §7, B5).

Every function writes files only under the DIR its caller names (`page_word` alone writes the store's own
`page-word.json`); nothing is published and nothing is sent (item 30:
neither graph published unless explicitly permitted). The inbox holds acts only, never the user's words (item 25).
One store write per call: `projection` rows (kind `project`) or one `inbox` row (kind `inbox`)."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import time

from hypo import record, regular                      # tools/ is on the path wherever store is

from . import core, journal, paths
from .roles import Actor, Refused, require_command, require_read

__all__ = ["project_ordo", "project_explore", "page_word", "inbox_add", "ack", "ORDO_DOCS"]

ORDO_DOCS = ("current", "rule", "agenda", "session")          # plus every `ticks-<day>`
PAGE_NOW_S = 900                                   # the page's documents "read just now": 15 minutes, as the import's
SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,127}$")
TICKS = re.compile(r"^ticks-[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
OPEN_LINE = "state IS NULL OR state <> 'closed'"
HOOK = Actor(kind=None, session="hook", call=None, agent_id=None, terminal=False)
INBOX_BODY = {"tick": ("day", "key", "v"), "ack": ("name", "at"), "verdict": ("question_sha", "word")}
VERDICT_WORDS = ("approved", "refused")
MAX_STR = 64
MAX_KEY = 80                                       # a tick's key alone: a mark's key reaches 70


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


def _land(files: dict, d: str, rows, payload: dict, home, prune=None, awaited=True) -> dict:
    """Temp files first, then the one store write of `projection` rows, then the renames. Any failure before the
    renames leaves no file of this call behind. With `prune` (a name prefix), the `projection` rows and the files
    under it not in this projection are removed (JUDGE S0-3 R7: a closed line leaves nothing standing). A row that stands waits for the page's ack; not
    `awaited`: no hook can see these files published, so no row is left standing, and the write's own change rows alone
    say what was given out and when."""
    tmps: list = []
    try:
        for rel, data in files.items():
            tmps.append((_write_tmp(os.path.join(d, rel), data), os.path.join(d, rel)))

        def apply(t):
            for name, (seq, at) in rows.items():
                t.put("projection", {"name": name}, {"seq": seq, "at": at})
                if not awaited:
                    t.drop("projection", {"name": name})
            if prune:
                for (name,) in t.c.execute("SELECT name FROM projection WHERE name LIKE ? ORDER BY name",
                                           (prune + "%",)).fetchall():
                    if name not in rows:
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

def _here() -> str | None:
    """The key of the project this is run in, found as `principal inhand` finds it; None in no project's directory."""
    from hypo import brief, state
    root = brief.project_root(os.getcwd(), os.environ)
    return state.project_key(root) if root else None


def _sitting_open(home) -> str | None:
    """The id of the sitting open for the project this is run in, as `state.py open` records it in state.json, under
    `sittings` by project; never another project's. None where none is open or the project cannot be told."""
    held = (core.read_state(home) or {}).get("sittings")
    got = held.get(_here()) if isinstance(held, dict) else None
    sid = got.get("id") if isinstance(got, dict) else None
    return sid if isinstance(sid, str) and sid else None


def _fault(home) -> int | None:
    try:
        n = sum(1 for r in journal.lines(open_only=True, home=home) if r.get("state") == "failed")
    except Exception:                                   # an unreadable journal is not a projection's fault to raise
        return None
    return n if n > 0 else None


def _backup_at(home) -> str | None:
    """When the newest backup was made, a time and not an age: the page counts the age by its own clock."""
    try:
        t = os.path.getmtime(core._backups(home)[-1])
    except (IndexError, OSError):
        return None
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat(timespec="seconds")


def _stamp(source_seq, projected_at, due_by, home) -> dict:
    return {"source_seq": source_seq, "projected_at": projected_at, "sitting_open": _sitting_open(home),
            "due_by": due_by, "fault": _fault(home), "backup_at": _backup_at(home)}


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


# ---------------------------------------------------------------- the page compared before the first projection

def _imported_page(conn, home) -> dict:
    """{(collection, name): body text}: the page's documents as the first import wrote them, read from `change`, so
    a row written since does not count. No first import recorded in state.json: what any import wrote, the last."""
    first = (core.read_state(home) or {}).get("first_import")
    seq = first.get("seq") if isinstance(first, dict) else None
    where, args = ("c.seq = ?", (seq,)) if isinstance(seq, int) else ("t.kind = 'import' AND t.actor = 'import'", ())
    out = {}
    for tbl, key, new in conn.execute(
            f"SELECT c.tbl, c.key, c.new FROM change c JOIN txn t ON t.seq = c.seq WHERE {where} "
            "AND c.tbl IN ('page_doc', 'line') AND c.new IS NOT NULL ORDER BY c.seq, c.n", args):
        k = json.loads(key)
        out[("ordo", k["name"]) if tbl == "page_doc" else ("lines", k["id"])] = json.loads(new).get("body")
    return out


def _page_now(dir2) -> dict:
    """{(collection, name): body text, or None where it is no JSON object} from DIR2/ordo/*.json and
    DIR2/lines/*.json, as the page's database tool saves them. A file older than PAGE_NOW_S is refused."""
    from . import s1page
    base = os.path.realpath(dir2)
    if not os.path.isdir(base):
        raise Refused("--page-now names no directory; nothing written")
    out, old = {}, 0
    for coll in ("ordo", "lines"):
        sub = os.path.join(base, coll)
        for fn in sorted(os.listdir(sub)) if os.path.isdir(sub) else []:
            p = os.path.join(sub, fn)
            raw = s1page._read(p)
            try:
                body = s1page._strict(raw) if raw is not None and fn.endswith(".json") else None
            except (ValueError, RecursionError):
                body = None
            out[(coll, fn[:-5] if fn.endswith(".json") else fn)] = s1page._jd(body) if isinstance(body, dict) else None
            old += time.time() - os.lstat(p).st_mtime > PAGE_NOW_S
    if old:
        raise Refused(f"page-now-old: {old} of the page's documents were read over 15 minutes ago; read them again; "
                      "nothing written")
    return out


def _require_page_unmoved(conn, page_now, home) -> None:
    """CONTRACT §6: until a projection of the page is recorded, the page as it stands now must be the page imported."""
    if conn.execute("SELECT 1 FROM projection WHERE name LIKE 'ordo/%' LIMIT 1").fetchone():
        return
    if not page_now:
        raise Refused("page-now-needed: the first projection needs --page-now DIR2, the page's documents read just "
                      "now; nothing written")
    from . import s1page
    was, now = _imported_page(conn, home), _page_now(page_now)
    moved = 0
    for k in set(was) | set(now):
        try:
            same = k in was and now.get(k) is not None and s1page._jd(json.loads(was[k])) == now[k]
        except (TypeError, ValueError):
            same = False
        moved += not same
    if moved:
        raise Refused(f"page-moved: {moved}; the page is not as it was imported; nothing written")


# ---------------------------------------------------------------- project ordo

def _queue(conn) -> list:
    """The page's queue, from the lines' ranks (hypo.lines.queue), never the stored copy. Counts only in a refusal."""
    from hypo import lines as hlines
    rows = [dict(zip(("id", "state", "body", "seq"), r)) for r in conn.execute(
        "SELECT id, state, body, seq FROM line WHERE owner=? ORDER BY id", (core.DEFAULT_OWNER,))]
    try:
        return hlines.queue(hlines.from_rows(rows))
    except hlines.Refused as e:
        raise Refused(f"lines-unsound: {len(e.reasons)}; the queue cannot be read from the lines' ranks (`principal "
                      "ops lines` names them); nothing written")


def _project_here(home) -> str | None:
    """`_here`; None where state.json records no such project."""
    key = _here()
    got = (core.read_state(home) or {}).get("projects")
    return key if isinstance(got, dict) and key in got else None


def _session_doc(conn, at, home) -> dict | None:
    """`ordo/session` from the work in hand of the project this is run in, never of another; None (the stored copy goes)
    where the store holds no list at all. Refused where that project's list stands in its file in place of the rows,
    since the stored copy would be old, and where there are lists and the project cannot be told."""
    from hypo import inhand as hinhand
    from . import carry, inhand_rows
    held = inhand_rows.projects(conn)
    files = carry.on_files(home, "inhand")
    if not held and not files:
        return None
    project = _project_here(home)
    if project is None:
        raise Refused("session-no-project: this directory is of no recorded project, so whose work in hand the page is to "
                      "show cannot be told; nothing written. Run it in the project's own directory")
    if project in files:
        raise Refused("session-on-files: the work in hand of this project stands in its file and not in the store, so the "
                      "page would show an old one; nothing written. `switch flip-back`, `switch carry` and the flip again "
                      "bring it")
    return hinhand.export(inhand_rows.load(conn, project), at)["data"]      # an empty one where it has none


def project_ordo(actor: Actor, dirpath, home=None, page_now=None) -> dict:
    """`principal project ordo DIR [--page-now DIR2]`: ordo/current (its queue from the lines' ranks), rule, agenda,
    session (from the work in hand), ticks-<day> and lines/<id>, each with `_projection`. Refused while the record is
    the files. Returns {ok, seq, files, projected_at}."""
    require_command(actor, "project")
    if not record.at_store(home):
        raise Refused("record-files: the page is not projected while the record is the notebook and the local files; "
                      "nothing written")
    d = check_dir(dirpath)
    at = _iso()
    c = core.open_store(home, "ro")
    try:
        c.execute("BEGIN")                               # one reading: rows, ranks and top seq of the same moment
        _require_page_unmoved(c, page_now, home)
        pages = c.execute("SELECT name, body, seq FROM page_doc WHERE owner=? ORDER BY name",
                          (core.DEFAULT_OWNER,)).fetchall()
        lines = c.execute(f"SELECT id, body, seq FROM line WHERE owner=? AND ({OPEN_LINE}) ORDER BY id",
                          (core.DEFAULT_OWNER,)).fetchall()
        queue, session = _queue(c), _session_doc(c, at, home)
        top = _top_seq(c)
    finally:
        c.close()
    docs = {}
    for name, body, _ in pages:
        if name in ORDO_DOCS or name.startswith("ticks-"):
            if name not in ORDO_DOCS and not TICKS.match(name):
                raise Refused(f"page_doc {name!r}: not a name a file may take; nothing written")
            docs[f"ordo/{name}.json"] = (f"ordo/{name}", _body(f"page_doc {name}", body))
    for lid, body, _ in lines:
        if not SAFE.match(lid):
            raise Refused(f"line {lid!r}: not a name a file may take; nothing written")
        docs[f"lines/{lid}.json"] = (f"lines/{lid}", _body(f"line {lid}", body))
    if session is not None:
        docs["ordo/session.json"] = ("ordo/session", session)
    if not docs:
        raise Refused("no page_doc or open line to project; nothing written")
    cur = docs.get("ordo/current.json")
    if cur:
        cur[1]["queue"] = queue
    due = cur[1].get("due_by") if cur else None
    stamp = _stamp(top, at, due if due else None, home)          # the store's seq read (JUDGE S0-3 R7)
    files = {rel: _dump({**b, "_projection": stamp}) for rel, (_, b) in docs.items()}
    rows = {name: (stamp["source_seq"], at) for name, _ in docs.values()}
    ack = _land(files, d, rows, {"_actor": actor, "project": "ordo", "names": sorted(rows), "at": at}, home,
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


def _address(text) -> str | None:
    """The one page address `text` holds, the space around it left out; None where it holds anything else."""
    got = text.strip() if isinstance(text, str) else ""
    return got if len(got) <= 2048 and re.fullmatch(r"https://[!-~]+", got) else None


def _word_file(home=None) -> str:
    """Under H/store/, where the hook lets no session's tool call reach (rule 5)."""
    return os.path.join(paths.store_dir(home), "page-word.json")


def _words(home=None) -> list:
    """The standing words, [{address, date}]; refused where the file is there and is not that."""
    try:
        got = regular.read_text(_word_file(home))
        rows = [] if got is None else json.loads(got)
    except (OSError, ValueError):
        rows = None
    if not isinstance(rows, list) or not all(
            isinstance(r, dict) and set(r) == {"address", "date"} and isinstance(r["address"], str)
            and isinstance(r["date"], str) and re.fullmatch(r"\d{4}-\d\d-\d\d", r["date"]) for r in rows):
        raise Refused("access-word-unreadable: the record of the user's word on pages cannot be read; nothing done")
    return rows


def page_word(actor: Actor, act, address, home=None) -> dict:
    """`principal page-word give|withdraw ADDRESS`, the user's own terminal alone (item 51): the user's word that the
    share list of the page at ADDRESS is unchanged, so that the user alone can open it, and the taking back of it. It
    stands until withdrawn; given again, it keeps its first date. No session may give it: a session cannot see a share
    list, and its own claim is not the user's word. The address is never printed. Returns {ok, date, standing} and
    `already` (give) or `withdrawn`."""
    if not (actor.terminal and actor.kind == "principal"):
        raise Refused("the principal's own shell only")
    if act not in ("give", "withdraw"):
        raise ValueError(act)
    want = _address(address)
    if want is None:
        raise Refused("page-word takes one page address, beginning https://")
    with core.state_lock(home):
        rows = _words(home)
        old = next((r for r in rows if r["address"] == want), None)
        if act == "give":
            if old is not None:
                return {"ok": True, "date": old["date"], "already": True, "standing": len(rows)}
            old = {"address": want, "date": datetime.date.today().isoformat()}
            rows = rows + [old]
            said = {"already": False}
        else:
            if old is None:
                raise Refused(f"no-word: no word stands for that page address; nothing withdrawn ({len(rows)} for "
                              "other addresses)")
            rows = [r for r in rows if r is not old]
            said = {"withdrawn": True}
        final = _word_file(home)
        tmp = _write_tmp(final, _dump(rows))
        os.replace(tmp, final)
        core._fsync_dir(os.path.dirname(final))
    return {"ok": True, "date": old["date"], "standing": len(rows), **said}


def require_owner_alone(access, home=None) -> str:
    """The exploring page's data is given out only on the user's word, standing for exactly the address FILE holds,
    that the user alone can open the page (items 50, 51). No tool gives a reading of who can open a page, so none is
    claimed: what FILE says beside the address is refused, never believed. Returns the date of the word."""
    if not access:
        raise Refused("access-unread: the exploring page's data needs --access FILE, the page's address; no data "
                      "given out")
    try:
        want = _address(regular.read_text(access))
    except (OSError, ValueError):
        want = None
    if want is None:
        raise Refused("access-unreadable: --access FILE holds the page's address alone; no data given out")
    for r in _words(home):
        if r["address"] == want:
            return r["date"]
    raise Refused("access-no-word: the user's word that they alone can open this page does not stand; only the user "
                  "gives it, at their own terminal (principal page-word give ADDRESS); no data given out")


def project_explore(actor: Actor, dirpath, home=None, access=None) -> dict:
    """`principal project explore DIR --access FILE`: DIR/explore.json for web/explore.html, behind
    `require_owner_alone`. Returns {ok, seq, path, sha256, nodes, access, published}, `access` saying what the access
    rests on. The page tool publishes the file, which no hook reads: no ack is waited for, and none is claimed."""
    require_command(actor, "project")
    require_read(actor, ("user", "tradition"))
    d = check_dir(dirpath)
    word = require_owner_alone(access, home)
    c = core.open_store(home, "ro")
    try:
        nodes, _ = explore_data(c)
        top = _top_seq(c)                                         # the store's seq read (JUDGE S0-3 R7)
    finally:
        c.close()
    at = _iso()
    data = _dump({"nodes": nodes, "_projection": _stamp(top, at, None, home)})
    ack = _land({"explore.json": data}, d, {"explore": (top, at)},
                {"_actor": actor, "project": "explore", "at": at}, home, awaited=False)
    return {"ok": True, "seq": ack["seq"], "path": os.path.join(d, "explore.json"),
            "sha256": hashlib.sha256(data).hexdigest(), "nodes": len(nodes),
            "access": f"on the user's word of {word} that they alone can open the page; not on a reading",
            "published": "not known here: the page tool sends this file, no hook sees it, and no ack is waited for"}


# ---------------------------------------------------------------- the inbox: acts only (item 25)

def _check_str(where, v, spaces, most=MAX_STR):
    if len(v) > most:
        raise Refused(f"{where} is longer than {most} characters; the inbox takes acts, never words (item 25)")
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
            _check_str(f"{kind} {k}", v, spaces=(kind == "ack"),
                       most=MAX_KEY if (kind, k) == ("tick", "key") else MAX_STR)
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

def ack(name, at, home=None, owed=None) -> dict:
    """Sets projection.acked_at of `name` (the ArtifactData result hook, switch wave). An unknown name refused. The
    hook's own write: one that fails leaves its line for the hook's next call. `owed`: that line's id, tried again."""
    if not isinstance(name, str) or not name or not isinstance(at, str) or not at or len(at) > MAX_STR:
        raise Refused("ack names a projection and a time")

    def apply(t):
        if t.row("projection", {"name": name}) is None:
            raise Refused(f"no projection {name!r}")
        t.put("projection", {"name": name}, {"acked_at": at})
    core.attempt("project", HOOK, json.dumps({"ack": name, "at": at}, sort_keys=True).encode(), apply, home=home,
                 retry=owed, own=f"ack {at} {name}")
    return {"ok": True}
