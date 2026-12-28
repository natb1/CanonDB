"""The swap: `switch discard` sets the live store aside whole and leaves an empty one in its place, `switch put-back`
brings a kept one back. Nothing is deleted: what is replaced stands in `store/kept/NAME/`, read back equal first.

Both commands are the same ten steps over another source of the new file. Each may be killed: before step 4 the live
store has not moved and the next run starts anew; from step 4 on `kept/PENDING.json` stands, the same command goes
forward from what is on disk, and nothing else of `switch` runs.

    1 a checked copy in NAME.part/, the manifest last     6 no late write, no foreign -wal; else all moved back
    2 .part renamed NAME                                  7 the new store goes live and is read
    3 the new store built beside, read back               8 the import's report and files go to NAME/s1/
    4 PENDING                                             9 the import's key in state.json
    5 the live file and its -wal, -shm go to NAME        10 PENDING becomes NAME/done.json

SQLite and moved files. Closing the last connection of a store unlinks `-wal` and `-shm` by the path it was opened at.
A newer SQLite declines where it sees that the file was moved (its -wal then stays beside it in NAME, not folded in);
this module does not lean on that: the connection that holds the write lock across step 5 is closed while a read-only
one still stands (it is then not the last, and a read-only one unlinks nothing), and step 6 goes on only where no other
process holds the moved file open. No live file is opened but by SQLite while one of ours is open: closing a plain
descriptor would drop the locks.

Messages carry counts, table names and class words; never an id, an address or a path."""
from __future__ import annotations

import collections
import contextlib
import fcntl
import hashlib
import json
import os
import re
import signal
import sqlite3
import time

from hypo import record

from . import core, journal, paths, transfer
from .roles import Actor, Refused, StoreFail

SUFFIXES = ("", "-wal", "-shm")                     # the file first: with it gone no tool opens the rest
PENDING = "PENDING.json"
ROW_KINDS = ("job", "inhand", "session")            # what the flip back writes to the files, with DOC_KINDS
DOC_KINDS = ("board", "inhand", "progress", "reach", "smoke")
OP_WORD = {"discard": "discard", "put-back": "putback"}
NAME = re.compile(r"[0-9]{8}T[0-9]{9}Z-seq[0-9]+-(?:discard|putback)\Z")
SPACE = 3                                           # times the store
HELD_WAIT = 2.0                                     # seconds another process's connection on the moved file is waited for
SHARED = (510, 0x40000002)                          # SQLite's shared range: held by every open WAL connection


# ---------------------------------------------------------------- files

def kept_dir(home=None):
    return os.path.join(paths.store_dir(home), "kept")


def _new_path(home=None):
    return paths.db(home) + ".new"


def _fault(op, n):
    """Tests: a kill after step `n` (`discard-1` ... `putback-10`), or inside one (`discard-5a`)."""
    if paths.fault() == "%s-%s" % (OP_WORD[op], n):
        os.kill(os.getpid(), signal.SIGKILL)


def _sha_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None


def _write_new(path, data: bytes):
    """A file that did not stand, durable."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def _json(v) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8", "surrogateescape")


def _replace(path, v):
    """One of this module's own JSON files, whole at every moment."""
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(_json(v))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    core._fsync_dir(os.path.dirname(path))


def _copy(src, dst) -> dict:
    with open(src, "rb") as fh:
        data = fh.read()
    _write_new(dst, data)
    sha = hashlib.sha256(data).hexdigest()
    if _sha_file(dst) != sha:
        raise StoreFail("a kept file did not read back equal; the live store is as it was")
    return {"sha256": sha, "size": len(data)}


def _free_name(dst):
    n, at = 1, dst
    while os.path.lexists(at):
        n += 1
        at = "%s.%d" % (dst, n)
    return at


def _move(src, dst) -> bool:
    """`src` to `dst`, never over anything (`.2`, `.3` where something stands). False where there is no `src`."""
    if not os.path.lexists(src):
        return False
    os.rename(src, _free_name(dst))
    for d in {os.path.dirname(src), os.path.dirname(dst)}:
        core._fsync_dir(d)
    return True


# ---------------------------------------------------------------- what a store holds, as a digest

def _tables(c) -> list:
    return [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                                    "ORDER BY name")]


def _plain(v):
    return v.hex() if isinstance(v, bytes) else v


def digest(c) -> dict:
    """{"schema": sha256, "tables": {table: {"rows", "sha256"}}}: per table its rows in key order, each value with its
    type; and the sql of every object."""
    was, c.text_factory = c.text_factory, lambda b: b.decode("utf-8", "surrogateescape")
    try:
        out = {}
        for tbl in _tables(c):
            info = c.execute('PRAGMA table_info("%s")' % tbl).fetchall()
            pk = [r[1] for r in sorted((r for r in info if r[5]), key=lambda r: r[5])]
            what = ", ".join('typeof("%s"), "%s"' % (r[1], r[1]) for r in info)
            order = ", ".join('"%s"' % k for k in pk) or "rowid"
            h, n = hashlib.sha256(), 0
            for r in c.execute('SELECT %s FROM "%s" ORDER BY %s' % (what, tbl, order)):
                h.update(json.dumps([[r[i], _plain(r[i + 1])] for i in range(0, len(r), 2)]).encode() + b"\n")
                n += 1
            out[tbl] = {"rows": n, "sha256": h.hexdigest()}
        sql = [list(r) for r in c.execute("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name")]
        return {"schema": hashlib.sha256(json.dumps(sql).encode()).hexdigest(), "tables": out}
    finally:
        c.text_factory = was


def _whole(c) -> bool:
    return c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def _meta(c) -> dict:
    return dict(c.execute("SELECT k, v FROM meta").fetchall())


def _last_seq(c) -> int:
    return int(c.execute("SELECT coalesce(max(seq), 0) FROM txn").fetchone()[0])


def _backup_into(src, path):
    """`src` by the backup API into a new file of its own, closed, with no -wal beside it."""
    os.close(os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600))
    out = sqlite3.connect(path, isolation_level=None)
    try:
        src.backup(out)
        out.execute("PRAGMA journal_mode=DELETE")
    finally:
        out.close()
    with open(path, "rb") as fh:
        os.fsync(fh.fileno())


# ---------------------------------------------------------------- refusals

def pending(home=None) -> dict | None:
    """The swap begun and not finished: {op, name, session}, or None. Opens no store."""
    path = os.path.join(kept_dir(home), PENDING)
    try:
        p = _load(path)
    except (OSError, ValueError):
        p = False
    if p is None:
        return None
    if not isinstance(p, dict) or p.get("op") not in OP_WORD or not NAME.match(str(p.get("name"))):
        raise StoreFail("swap-pending: a swap is begun and its record cannot be read; nothing done")
    return p


def flip_begun(home, flag) -> str | None:
    """What was begun and not finished, by the newest list: `flip`, killed after the flag and before all files were moved;
    `flip-back`, whose first file may be back while the record is still the store; `unknown`, the list not to be read."""
    if flag.record != record.STORE:                    # the flag goes first and comes back last: no file is aside
        return None
    d = os.path.join(paths.home(home), "switch")
    try:
        names = sorted(n for n in os.listdir(d) if n.startswith("flip-") and n.endswith(".json"))
    except OSError:
        return None
    if not names:
        return None
    try:
        got = _load(os.path.join(d, names[-1]))
    except (OSError, ValueError):
        return "unknown"
    if not isinstance(got, dict):
        return "unknown"
    return "flip-back" if got.get("back") is True else None if got.get("done") is True else "flip"


def _import_seq(c, home) -> int | None:
    """The seq of the first import, where state.json's key and the report name the same and it is one."""
    from . import first_import as FI
    key = (core.read_state(home) or {}).get(FI.STATE_KEY)
    rep = FI.read_report(home)
    seq = key.get("seq") if isinstance(key, dict) else None
    if not isinstance(seq, int) or not rep or rep.get("seq") != seq:
        return None
    r = c.execute("SELECT kind FROM txn WHERE seq=?", (seq,)).fetchone()
    return seq if r and r[0] == "import" else None


def _windows(meta) -> list:
    """The closed windows of the flips, (flip, back). One that cannot be read exempts nothing."""
    try:
        wins = json.loads(meta.get("flip_windows") or "[]")
        return [(w["flip"], w["back"]) for w in wins
                if isinstance(w.get("flip"), int) and isinstance(w.get("back"), int)]
    except (ValueError, TypeError, AttributeError, KeyError):
        return []


def _written(c, home) -> dict:
    """{table: {change key}}: content rows changed, at any seq, by anything but the import, the carry, or the state
    tools inside a closed flip window (the flip back wrote those to the files)."""
    imp, wins, out = _import_seq(c, home), _windows(_meta(c)), {}
    for seq, tbl, key, actor in c.execute("SELECT c.seq, c.tbl, c.key, t.actor FROM change c "
                                          "LEFT JOIN txn t ON t.seq = c.seq"):
        if tbl in record.BOOKKEEPING or seq == imp or actor == "carry":
            continue
        if any(a < seq < b for a, b in wins) and (
                tbl in ROW_KINDS or (tbl == "doc" and json.loads(key).get("kind") in DOC_KINDS)):
            continue
        out.setdefault(tbl, set()).add(key)
    return out


def _lines(home) -> list | None:
    try:
        return journal.lines(open_only=True, home=home)
    except OSError:
        return None


def _size(home) -> int:
    n = 0
    for s in SUFFIXES[:2]:
        with contextlib.suppress(OSError):
            n += os.path.getsize(paths.db(home) + s)
    return n


def _refusals(home, op, held=None) -> tuple:
    """({word: n}, {table: {key}} written). `held`: our connection that holds the write lock."""
    if pending(home) is not None:                      # before anything is opened
        return {"swap-pending": 1}, {}
    try:
        flag = record.read(home)
    except record.RecordFault:
        return {"record-fault": 1}, {}
    if not flag.store:
        return {"no-import": 1}, {}
    from . import first_import as FI
    words = {}
    if flip_begun(home, flag):
        words["flip-pending"] = 1
    if flag.record != record.FILES:
        words["not-files"] = 1
    lines = _lines(home)
    if op == "discard":
        if not flag.frozen:
            words["not-frozen"] = 1
        if core._free(home) < SPACE * _size(home):
            words["no-space"] = 1
    if held is None:
        used = core._store_in_use(home)
    else:
        used = any(journal.alive(r) and r.get("pid") != os.getpid() for r in lines or [])
    if used:
        words["in-use"] = 1
    if lines is None or lines:
        words["line-open"] = len(lines or [1])
    c = held
    if c is None:
        try:
            c = core.open_store(home, "ro")
        except StoreFail:
            return {**words, "in-use": 1}, {}
    try:
        if op == "discard" and (not (core.read_state(home) or {}).get(FI.STATE_KEY) or c.execute(
                "SELECT 1 FROM txn WHERE kind='import' LIMIT 1").fetchone() is None):
            words["no-import"] = 1
        written = _written(c, home)
    finally:
        if held is None:
            c.close()
    if written:
        words["written"] = sum(map(len, written.values()))
    return words, written


def would_refuse(home=None) -> dict:
    """{word: n}: every word `discard` would refuse with now; {} where it would go on."""
    return _refusals(home, "discard")[0]


def _check(home, op, with_written, held=None) -> dict:
    words, written = _refusals(home, op, held)
    if with_written:
        words.pop("written", None)
    if words:
        tail = ""
        if "written" in words:
            tail = " (rows written: %s)" % ", ".join("%s %d" % (t, len(k)) for t, k in sorted(written.items()))
        raise Refused("%s: switch %s refused, nothing changed%s" % (", ".join(words), op, tail))
    return written


def _terminal(actor) -> bool:
    return bool(actor and actor.terminal and actor.kind == "principal")


# ---------------------------------------------------------------- the kept store a put-back brings back

def _source(home, name, meta) -> tuple:
    """(NAME, its manifest), its copy equal to its manifest."""
    if name is None:
        got = _discarded(meta)
        if not got:
            raise Refused("no-kept: no store was set aside here; nothing changed")
        name = got[-1]
        if name.endswith("-" + OP_WORD["put-back"]):   # what the last put-back replaced: never brought back unasked
            raise Refused("no-name: the last swap was a put-back; name the store to put back; nothing changed")
    d = os.path.join(kept_dir(home), str(name))
    if not NAME.match(str(name)) or not os.path.isdir(d):
        raise Refused("no-kept: no kept store of that name; nothing changed")
    differs = Refused("kept-differs: the kept store is not equal to its manifest; nothing changed")
    try:
        man = _load(os.path.join(d, "manifest.json"))
        if not isinstance(man, dict) or "store.db" not in man["files"] or "state-key.json" not in man["files"]:
            raise differs
        for f, was in man["files"].items():
            if _sha_file(os.path.join(d, f)) != was["sha256"]:
                raise differs
        c = core._ro_immutable(os.path.join(d, "store.db"))
        try:
            same = _whole(c) and digest(c) == man["digest"]
            same = same and _meta(c).get("store_id") == (core.read_state(home) or {}).get("store_id")
        finally:
            c.close()
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        raise differs from None
    if not same:
        raise differs
    return name, man


def _discarded(meta) -> list:
    try:
        got = json.loads(meta.get("discarded") or "[]")
    except ValueError:
        got = None
    if not isinstance(got, list) or not all(isinstance(n, str) for n in got):
        raise Refused("record-fault: the store's list of kept stores cannot be read; nothing changed")
    return got


# ---------------------------------------------------------------- steps 1 to 4: the live store has not moved

def _ids_of(c) -> dict:
    try:
        from . import ids
    except ImportError:
        raise Refused("not-built: switch discard (ids)") from None
    return ids.ids_of(c)


def _written_ids(src, written) -> tuple:
    """({table: [id]}, {table: [change key]}) of the rows written: their ids as `ids_of` names them, and the change
    keys of those that no longer stand. An id is told by what `ids_of` no longer gives with that table's rows gone,
    in a copy in memory: that module alone says what an id is."""
    mem = sqlite3.connect(":memory:", isolation_level=None)
    try:
        src.backup(mem)
        mem.execute("PRAGMA foreign_keys=OFF")
        for name, in mem.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            mem.execute('DROP TRIGGER "%s"' % name)
        every, out, gone = _ids_of(mem), {}, {}
        for tbl, keys in sorted(written.items()):
            mem.execute("BEGIN")
            for key in sorted(keys):
                k = json.loads(key)
                n = mem.execute('DELETE FROM "%s" WHERE %s' % (tbl, " AND ".join('"%s" IS ?' % x for x in k)),
                                tuple(k.values())).rowcount
                if not n:
                    gone.setdefault(tbl, []).append(k)
            left = collections.Counter(json.dumps(i, sort_keys=True) for i in _ids_of(mem).get(tbl, []))
            mem.execute("ROLLBACK")
            for i in every.get(tbl, []):
                s = json.dumps(i, sort_keys=True)
                if left[s]:
                    left[s] -= 1
                else:
                    out.setdefault(tbl, []).append(i)
        return out, gone
    finally:
        mem.close()


def _part(home, op, seq) -> tuple:
    kept = kept_dir(home)
    if not os.path.isdir(kept):
        os.mkdir(kept, 0o700)
        core._fsync_dir(paths.store_dir(home))
    while True:
        t = time.time()
        name = "%s%03dZ-seq%d-%s" % (time.strftime("%Y%m%dT%H%M%S", time.gmtime(t)), int(t * 1000) % 1000, seq,
                                     OP_WORD[op])
        part = os.path.join(kept, name + ".part")
        if not os.path.lexists(os.path.join(kept, name)):
            try:
                os.mkdir(part, 0o700)
                return name, part
            except FileExistsError:
                pass
        time.sleep(0.002)


def _set_aside(home, op, actor, src, written, with_written) -> tuple:
    """Steps 1 and 2: (NAME, its manifest). `src`: the read-only connection, the write lock held by another of ours."""
    from . import first_import as FI
    seq = _last_seq(src)
    name, part = _part(home, op, seq)
    files = {}

    def at(f):
        return os.path.join(part, f)

    def put(f, data):
        _write_new(at(f), data)
        files[f] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}

    live = digest(src)
    _backup_into(src, at("store.db"))
    c = core._ro_immutable(at("store.db"))
    try:
        if not _whole(c) or digest(c) != live:
            raise StoreFail("the kept copy did not read back equal; the live store is as it was")
        ids = _ids_of(c)
        graph = None if os.path.exists(FI.imported_path(home)) else transfer._graph(c)[0]
    finally:
        c.close()
    files["store.db"] = {"sha256": _sha_file(at("store.db")), "size": os.path.getsize(at("store.db"))}
    if os.path.exists(FI.report_path(home)):
        files["report.json"] = _copy(FI.report_path(home), at("report.json"))
    if graph is None:
        files["graph.json"] = _copy(FI.imported_path(home), at("graph.json"))
    else:
        put("graph-export.json", (json.dumps(graph, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    day = [b for b in core._backups(home) if os.path.basename(b) == time.strftime("principal-%Y-%m-%d.db")]
    for b in day:                                      # a later backup of today replaces the one in backup/
        files[os.path.basename(b)] = _copy(b, at(os.path.basename(b)))
    put("state-key.json", _json((core.read_state(home) or {}).get(FI.STATE_KEY)))
    put("ids.json", _json(ids))
    man = {"op": op, "name": name, "at": core.now(), "last_seq": seq, "digest": live, "files": files,
           "written": {t: len(k) for t, k in sorted(written.items())}}
    if with_written and written:
        rows, man["written_gone"] = _written_ids(src, written)
        put("written.json", _json(rows))
    for s in ("",) + ("-journal",) + SUFFIXES[1:]:      # a new store a killed run left: kept, then built anew
        stale = _new_path(home) + s
        if os.path.lexists(stale):
            _move(stale, at("stale-new.db" + s))
            files["stale-new.db" + s] = {"sha256": _sha_file(at("stale-new.db" + s)),
                                         "size": os.path.getsize(at("stale-new.db" + s))}
    _write_new(at("manifest.json"), _json(man))
    core._fsync_dir(part)
    core._fsync_dir(kept_dir(home))
    _fault(op, 1)
    os.rename(part, os.path.join(kept_dir(home), name))
    core._fsync_dir(kept_dir(home))
    _fault(op, 2)
    return name, man


def _new_wrong(path, op, src_man, name, strict_meta=None) -> str | None:
    """Why the new store at `path` is not what the swap built, or None. `strict_meta`: its meta, exactly, and every
    table compared (step 3); else the content alone, for bookkeeping may have been written since it went live."""
    try:
        c = core._ro_immutable(path)
        try:
            if not _whole(c):
                return "its integrity check fails"
            meta, got = _meta(c), digest(c)["tables"]
            if strict_meta is not None and meta != strict_meta:
                return "its meta differs"
            if _discarded(meta)[-1:] != [name]:
                return "its list of kept stores does not end in this one"
            if c.execute("SELECT id FROM principal").fetchall() != [(core.DEFAULT_OWNER,)] and op == "discard":
                return "its principal rows are not init's"
            for tbl, d in got.items():
                if tbl == "meta" or (strict_meta is None and tbl in record.BOOKKEEPING):
                    continue
                if op == "discard":
                    if tbl != "principal" and d["rows"]:
                        return "it holds rows of %s" % tbl
                elif d != src_man["digest"]["tables"].get(tbl):
                    return "its rows of %s differ from the kept store's" % tbl
            if op == "put-back" and set(got) != set(src_man["digest"]["tables"]):
                return "its tables differ from the kept store's"
        finally:
            c.close()
    except (OSError, sqlite3.Error, Refused) as e:
        return type(e).__name__
    return None


def _build_new(home, op, name, present, source, src_man):
    """Step 3: the new store beside the live one: empty, or the kept copy; the flag's rows as they stand now."""
    path = _new_path(home)
    if op == "discard":
        core._build(path, present["store_id"], "chat")         # read back by `made_by_init`: the rows below come after
        lst = _discarded(present) + [name]
    else:
        c = core._ro_immutable(os.path.join(kept_dir(home), source, "store.db"))
        try:
            lst = _discarded(_meta(c)) + [name]
            _backup_into(c, path)
        finally:
            c.close()
    keep = {k: present[k] for k in record.SWITCH_META if k in present}
    keep["discarded"] = json.dumps(lst)
    c = sqlite3.connect(path, isolation_level=None)
    try:
        c.execute("BEGIN IMMEDIATE")
        c.executemany("DELETE FROM meta WHERE k=?", [(k,) for k in record.SWITCH_META])
        want = {**_meta(c), **keep}
        c.executemany("INSERT INTO meta(k, v) VALUES(?, ?)", sorted(keep.items()))
        c.execute("COMMIT")
    finally:
        c.close()
    with open(path, "rb") as fh:
        os.fsync(fh.fileno())
    core._fsync_dir(paths.store_dir(home))
    why = _new_wrong(path, op, src_man, name, strict_meta=want)
    if why:
        raise StoreFail("the new store did not read back (%s); the live store is as it was" % why)


# ---------------------------------------------------------------- steps 5 to 10: forward from what stands

class _Held:
    """The live store's write lock, and a read-only connection opened while it is held; closed in that order, so that
    no close unlinks a -wal or a -shm by its path (module docstring)."""

    def __init__(self, home):
        self.w = self.r = None
        try:
            self.w = core.open_store(home, "rw")
            self.w.execute("BEGIN IMMEDIATE")
            self.r = core.open_store(home, "ro")
            self.r.execute("BEGIN")
            self.r.execute("SELECT count(*) FROM meta").fetchone()
        except sqlite3.Error:
            self.close()
            raise Refused("in-use: another writer holds the store; nothing changed") from None
        except BaseException:
            self.close()
            raise

    def close(self):
        w, r, self.w, self.r = self.w, self.r, None, None
        for c in (w, r):
            if c is not None:
                c.close()                              # an open transaction is rolled back


def _dir(home, p):
    return os.path.join(kept_dir(home), p["name"])


def _mark(home, p, key, value=True):
    p[key] = value
    _replace(os.path.join(kept_dir(home), PENDING), p)


def _end(home, p, word):
    """PENDING into NAME, under the word that says how it ended."""
    _move(os.path.join(kept_dir(home), PENDING), os.path.join(_dir(home, p), word + ".json"))


def _held_open(path) -> bool:
    """Whether another process still has the moved store open, after a short wait."""
    until = time.monotonic() + HELD_WAIT
    while True:
        fd = os.open(path, os.O_RDWR)
        try:
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, *SHARED)
            return False
        except OSError:
            if time.monotonic() >= until:
                return True
        finally:
            os.close(fd)
        time.sleep(0.05)


def _late(home, p, man) -> bool:
    """Step 6: whether anything was written after the copy, may yet be, or stands at the live path."""
    org = os.path.join(_dir(home, p), "original.db")
    if _held_open(org) or any(os.path.lexists(paths.db(home) + s) for s in SUFFIXES[1:]):
        return True
    try:
        c = core._connect(org, "ro", paths.busy_ms())
        try:
            return _last_seq(c) != man["last_seq"]
        finally:
            c.close()
    except sqlite3.Error:
        return True


def _back(home, p):
    """All moved back, nothing overwritten: what stands at the live path goes into NAME. Killed at any point, run
    again. Always raises."""
    db, org = paths.db(home), os.path.join(_dir(home, p), "original.db")
    if not p.get("back"):
        _mark(home, p, "back", "late-write")
    if not p.get("cleared"):                           # nothing is back yet: whatever is at the live path is not the
        for s in SUFFIXES:                             # original's; the file goes first, so no tool opens the rest
            _move(db + s, os.path.join(_dir(home, p), "stray.db" + s))
        _mark(home, p, "cleared")
    _fault(p["op"], "back-a")
    for s, n in zip(SUFFIXES[1:] + SUFFIXES[:1], "bcd"):              # the file last: no tool opens it without its -wal
        if os.path.lexists(org + s):
            _move(db + s, os.path.join(_dir(home, p), "stray.db" + s))
            _move(org + s, db + s)
        _fault(p["op"], "back-" + n)
    _end(home, p, "refused")
    raise Refused("late-write: the store was written, or still open, while it was set aside; it is back as it was and "
                  "the copy is kept; nothing is lost")


def _finish(home, p, held=None):
    from . import first_import as FI
    op, d, db = p["op"], _dir(home, p), paths.db(home)
    org, new = os.path.join(d, "original.db"), _new_path(home)
    man = _load(os.path.join(d, "manifest.json"))
    src_man = _load(os.path.join(kept_dir(home), p["source"], "manifest.json")) if op == "put-back" else None
    if p.get("back"):
        _back(home, p)
    if not p.get("live"):
        # 5. the live file goes into NAME, the write lock held
        if p.get("moved"):
            pass
        elif not os.path.lexists(org):
            held = held or _Held(home)
            try:
                for s, n in zip(SUFFIXES, "abc"):
                    _move(db + s, org + s)
                    _fault(op, "5" + n)
            finally:
                held.close()
        else:
            for s in SUFFIXES[1:]:                     # killed between the renames: both stood when it began
                if not os.path.lexists(org + s):
                    _move(db + s, org + s)
        if not p.get("moved"):                         # from here on a -wal at the live path is not the original's
            _mark(home, p, "moved")
        _fault(op, 5)
        # 6. nothing written since the copy, no -wal of another at the live path
        if _late(home, p, man):
            _back(home, p)
        _fault(op, 6)
        # 7. the new store goes live
        if not os.path.lexists(db):
            if not _move(new, db):
                _back(home, p)
        _fault(op, "7a")
        if any(os.path.lexists(db + s) for s in SUFFIXES[1:]) or _new_wrong(db, op, src_man, p["name"]):
            _back(home, p)
        core.open_store(home, "rw").close()
        _mark(home, p, "live")
    _fault(op, 7)
    # 8. the import's files, by name: the lock, the permits and the fetch of store/s1 stay
    if not p.get("aside"):
        s1 = os.path.join(d, "s1")
        if not os.path.isdir(s1):
            os.mkdir(s1, 0o700)
            core._fsync_dir(d)
        for path in (FI.report_path(home), FI.imported_path(home), FI.export_path(home)):
            _move(path, os.path.join(s1, os.path.basename(path)))
            _fault(op, "8a")
        _mark(home, p, "aside")
    if op == "put-back" and "report.json" in src_man["files"] and not os.path.lexists(FI.report_path(home)):
        with open(os.path.join(kept_dir(home), p["source"], "report.json"), "rb") as fh:
            FI._write0600(FI.report_path(home), fh.read())
        core._fsync_dir(FI.s1_dir(home))
        if _sha_file(FI.report_path(home)) != src_man["files"]["report.json"]["sha256"]:
            raise StoreFail("the kept report did not read back equal; run the same command again")
    _fault(op, 8)
    # 9. the import's key
    key = _load(os.path.join(kept_dir(home), p["source"], "state-key.json")) if op == "put-back" else None
    st = core._state_for_merge(home)
    if st.get(FI.STATE_KEY) != key:
        st.pop(FI.STATE_KEY, None)
        if key is not None:
            st[FI.STATE_KEY] = key
        core.write_state(st, home)
        core._fsync_dir(paths.home(home))
    _fault(op, 9)
    # 10. done
    _end(home, p, "done")
    _fault(op, 10)
    return man


# ---------------------------------------------------------------- the commands

def _swap(home, op, actor: Actor, name=None, with_written=False) -> tuple:
    """(what was begun, the manifest of the store set aside)."""
    try:
        return _swap_locked(home, op, actor, name, with_written)
    except (OSError, sqlite3.Error, LookupError, ValueError, TypeError) as e:
        begun = pending(home) is not None              # a class word: the words of these may name a path or an id
        raise StoreFail("switch %s stopped (%s): %s" % (op, type(e).__name__, "a swap is begun; run the same command "
                        "again" if begun else "the live store is as it was")) from e


def _swap_locked(home, op, actor, name, with_written) -> tuple:
    core._umask()
    p = pending(home)
    if p is None and not os.path.isdir(paths.store_dir(home)):
        raise Refused("no-import: no store here; nothing changed")
    from . import first_import as FI
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(FI._lock(home))
        except Refused:
            raise Refused("in-use: a first import, or another swap, is running; nothing changed") from None
        stack.enter_context(core.state_lock(home))
        p = pending(home)                              # again, now that no other swap runs
        if p is not None:
            mine = bool(actor) and not actor.agent_id and actor.session != "unknown" and \
                actor.session == p.get("session")
            if not (_terminal(actor) or mine) or p["op"] != op or name not in (None, p.get("source")):
                raise Refused("swap-pending: a swap (%s) is begun; the session that began it, or the terminal, finishes "
                              "it by the same command" % p["op"])
            return p, _finish(home, p)
        _check(home, op, with_written)
        held = _Held(home)
        try:
            written = _check(home, op, with_written, held.w)    # again, now that nothing more is written
            present = _meta(held.r)
            source, src_man = _source(home, name, present) if op == "put-back" else (None, None)
            aside, _ = _set_aside(home, op, actor, held.r, written, with_written)
            _build_new(home, op, aside, present, source, src_man)
            _fault(op, 3)
            p = {"op": op, "name": aside, "session": actor.session if actor else None}
            if source:
                p["source"] = source
            _replace(os.path.join(kept_dir(home), PENDING), p)
            _fault(op, 4)
            return p, _finish(home, p, held)
        finally:
            held.close()


def discard(actor, home=None, with_written=False) -> dict:
    """The live store set aside whole, an empty one of the same id in its place, the import offered again."""
    if with_written and not _terminal(actor):
        raise Refused("switch discard --with-written: the principal's own shell only; nothing changed")
    p, man = _swap(home, "discard", actor, with_written=with_written)
    return {"ok": True, "kept": p["name"], "seq": man["last_seq"],
            "tables": {t: d["rows"] for t, d in man["digest"]["tables"].items() if d["rows"]},
            "written": man["written"]}


def put_back(actor, name=None, home=None) -> dict:
    """The kept store NAME (else the last set aside) live again, the present one kept in its turn."""
    p, _ = _swap(home, "put-back", actor, name=name)
    return {"ok": True, "kept": p["name"], "put_back": p["source"]}
