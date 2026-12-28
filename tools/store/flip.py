"""The flip: the record becomes the store (`switch flip`), and its way back (`switch flip-back`).

At the flip the store holds what the state files hold (`carry.compare`: nothing differing), so each file the store took
is renamed in its place, `<name>.aside-<stamp>`, and kept. Nothing is deleted and nothing overwritten by either act: a
file that stands where one is to go back is set aside in its turn.

    flip         the refusals; the files locked; compared; the list of files written; the flag; the renames; `done`
    flip-back    the refusals; the files locked; the files back; the flag

The flag goes first at the flip and last on the way back, so whenever a file is not in its place the record is `store`
and no tool reads it. Killed at any point, the same command again goes on: the flip from its list
(`<home>/switch/flip-<stamp>.json`, 0600, the paths and each file's sha256), the way back from what is on disk.

On the way back a file whose rows changed since the flip is written from the rows, by the state tool's own dump, and
the older one stays aside. Rows that no file can hold stop it before anything moves.

Messages and results carry class words, table names and counts; never an id, an address or a path."""
from __future__ import annotations

import collections
import contextlib
import datetime
import hashlib
import json
import os
import signal
import sqlite3

from hypo import atomic, record

from . import carry, core, discard, first_import as FI, ids, inhand_rows, journal, paths, s1local
from .roles import Actor, Refused, StoreFail, require_command

LOCK_WAIT = 10.0                                    # seconds a state tool's lock is waited for
STAMP = "%Y%m%dT%H%M%S%fZ"
PAGE = ("ordo/", "lines/")                          # the projections that go to the page
ONE = {"inhand": "inhand", "reach": "reach", "smoke": "smoke"}     # doc kinds of which the store holds one project's


# ---------------------------------------------------------------- small things

def _stop(point, n=None):
    """Tests: a kill at `point`; of a repeated one, after the first (`flip-move`) or the n-th (`flip-move-3`)."""
    if paths.fault() in ((point,) if n is None else ("%s-%d" % (point, n),) + ((point,) if n == 1 else ())):
        os.kill(os.getpid(), signal.SIGKILL)


@contextlib.contextmanager
def _disk():
    """A fault of the disk by its class word: its own text names a path."""
    try:
        yield
    except OSError as e:
        raise StoreFail("disk (%s): stopped; every file is in its place or aside; run the same command again"
                        % type(e).__name__) from None


def _sha(path):
    """The sha256 of the file's bytes; None where nothing stands."""
    if not os.path.lexists(path):
        return None
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _rename(src, dst):
    if os.path.lexists(dst):                         # looked at under the file's lock
        raise StoreFail("a file stands where one was to go; nothing overwritten")
    os.rename(src, dst)
    core._fsync_dir(os.path.dirname(dst))


def _aside(path, stamp) -> str:
    n, at = 1, "%s.aside-%s" % (path, stamp)
    while os.path.lexists(at):
        n += 1
        at = "%s.aside-%s-%d" % (path, stamp, n)
    return at


#: what follows a refusal for the page: the one way through, and what taking it asserts
PAGE_WORD = ("; where the owner has looked at the page and it is as it was before the flip, --page-restored passes "
             "page-projected: it is the owner's word for that, which no row here can show, and it is wanted at every "
             "flip-back once anything was projected or a store restored")


def _words(words, what):
    if words:
        raise Refused("%s: %s; nothing changed" % (", ".join(sorted(words)), what))


@contextlib.contextmanager
def _held(home, files):
    """The import's lock (no import and no swap meanwhile), then every file's own, in path order."""
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(FI._lock(home))
        except Refused:
            raise Refused("in-use: a first import, a swap or a flip is running; nothing changed") from None
        for path in sorted(set(files)):
            try:
                stack.enter_context(atomic.locked(path, timeout=LOCK_WAIT))
            except atomic.Busy:
                raise Refused("file-locked: a state file is held by another writer; nothing changed") from None
        yield


# ---------------------------------------------------------------- the list

def _dir(home):
    return os.path.join(paths.home(home), "switch")


def _lists(home) -> list:
    try:
        return sorted(n for n in os.listdir(_dir(home)) if n.startswith("flip-") and n.endswith(".json"))
    except FileNotFoundError:
        return []


def _stamp(home) -> str:
    """Now; or just after the newest list where the clock stands behind it: the newest is told by its name."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    names = _lists(home)
    if names:
        with contextlib.suppress(ValueError):
            now = max(now, datetime.datetime.strptime(names[-1][len("flip-"):-len(".json")], STAMP)
                      + datetime.timedelta(microseconds=1))
    return now.strftime(STAMP)


def _newest(home):
    """(path, the newest list), or None where there is none."""
    names = _lists(home)
    if not names:
        return None
    path = os.path.join(_dir(home), names[-1])
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        for f in got["files"]:
            f["path"], f["aside"], f["class"], f["key"], f["sha256"]
        got["done"], got["after"], got["by_word"]
    except (OSError, ValueError, KeyError, TypeError):
        raise StoreFail("list-unreadable: the list of the files set aside cannot be read; nothing changed") from None
    return path, got


# ---------------------------------------------------------------- what the store says

@contextlib.contextmanager
def _reading(home):
    """One view of the store."""
    c = core.open_store(home, "ro")
    try:
        c.execute("BEGIN")
        yield c
    finally:
        c.close()


def _meta(c, k):
    row = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return row[0] if row and row[0] else None


def _content_since(c, seq) -> list:
    """[(table, key, old, new)] of the content rows changed after `seq`."""
    load = (lambda v: None if v is None else json.loads(v))
    return [(tbl, load(key), load(old), load(new)) for tbl, key, old, new in c.execute(
        "SELECT tbl, key, old, new FROM change WHERE seq>? ORDER BY seq, n", (seq,)) if tbl not in record.BOOKKEEPING]


def _last(c) -> int:
    return int(c.execute("SELECT coalesce(max(seq), 0) FROM txn").fetchone()[0])


def _open_flip(c):
    """The seq of the flip that stands, or None."""
    try:
        w = json.loads(_meta(c, "flip_windows") or "[]")[-1]
        return w["flip"] if isinstance(w["flip"], int) and "back" not in w else None
    except (ValueError, TypeError, KeyError, IndexError):
        return None


# ---------------------------------------------------------------- the flip

def _not_ready(home, flag) -> dict:
    """{word: n} of what bars the flip and is cheap to ask."""
    words = {}
    if flag.record != record.FILES:
        words["not-files"] = 1
    if not flag.frozen:
        words["not-frozen"] = 1
    if not record.second_recorded(home):
        words["second-machine"] = 1
    if FI.state(home)["state"] != "checked-ok":
        words["import-not-checked"] = 1
    if flag.store:
        with _reading(home) as c:
            if not flag.freeze_id or _meta(c, "import_freeze") != flag.freeze_id:
                words["import-not-of-this-freeze"] = 1
    n = len(journal.lines(open_only=True, home=home))
    if n:
        words["line-open"] = n
    return words


def flip(actor: Actor, home=None, with_left=False) -> dict:
    """Refused, `left-on-files`, while a state file stands that the store does not hold: from the flip on its tool writes
    the file and the page and the rows do not have it. `with_left`: the user's word, at the terminal, that those files
    may stay so; it goes over nothing else.
    {record, moved {class: n}, left_on_files {class: n}, by_word {table: n}, seq}. `late`: files of the store's that
    appeared while it ran, or stand again where one was moved; `gone`: files no longer there; either gives ok false."""
    require_command(actor, "switch")
    if with_left and not (actor.terminal and actor.kind == "principal"):
        raise Refused("switch flip --with-left: the principal's own shell only; nothing changed")
    carry.no_swap(home)
    try:
        flag = record.read(home)
    except record.RecordFault as e:
        if e.why != "differs":
            raise
        flag = None                                  # stopped inside the flag: `set_flag` finishes that, or refuses
    if flag is None or flag.record == record.STORE:
        got = _newest(home)
        if got is not None and not got[1]["done"]:
            return _resume(actor, home, *got)
        if flag is None:
            record.read(home)                        # says the fault
        raise Refused("not-files: the record is the store already; nothing changed")
    _words(_not_ready(home, flag), "the store cannot become the record yet")
    lacks = ids.lacks(home)                          # before the locks: it takes them itself
    n = sum(map(len, lacks["unaccounted"].values()))
    if n:
        raise Refused("unaccounted: %d ids of a store set aside are lacking here and no source accounts for them; "
                      "nothing changed" % n)
    by_word = {t: len(v) for t, v in lacks["by_word"].items() if v}
    with _disk():
        files = carry.state_files(home)
        with _held(home, [f[0] for f in files]):
            if carry.state_files(home) != files:
                raise Refused("files-moved: a state file came or went meanwhile; nothing changed; run it again")
            carry.no_swap(home)
            with _reading(home) as c:
                seen = _last(c)
            diff = carry.compare(home)
            _words({w: 1 for w, k in (("differing", "differing"), ("not-carried", "not_carried")) if any(diff[k].values())},
                   "the state files are not what the store holds (%d differing, %d not carried)"
                   % (sum(diff["differing"].values()), sum(diff["not_carried"].values())))
            left = carry.left(files)
            if left and not with_left:
                _words({"left-on-files": 1}, "%d state files are not in the store (%s) and would be left as files that no "
                       "page and no row shows; where the user says that they may stay so, `switch flip --with-left` from "
                       "the terminal" % (sum(left.values()), ", ".join("%s %d" % kv for kv in left.items())))
            stamp = _stamp(home)
            todo = {"done": False, "after": seen, "by_word": by_word, "files": [
                {"path": p, "aside": _aside(p, stamp), "class": cls, "key": key, "sha256": _sha(p)}
                for p, cls, key, carried in sorted(files) if carried]}
            os.makedirs(_dir(home), mode=0o700, exist_ok=True)
            path = os.path.join(_dir(home), "flip-%s.json" % stamp)
            atomic.write_json(path, todo)
            _stop("flip-list")

            def check(t):
                """What was looked at still holds, in the very transaction that sets the flag."""
                if _meta(t.c, "import_freeze") != flag.freeze_id or _meta(t.c, "freeze_id") != flag.freeze_id:
                    raise Refused("import-not-of-this-freeze: the store or the freeze changed meanwhile")
                if _content_since(t.c, seen):
                    raise Refused("written-meanwhile: the store was written while the files were compared; run it again")

            record.set_flag(actor, record=record.STORE, home=home, check=check)
            _stop("flip-flag")
            return _move(home, path, todo)


def _resume(actor, home, path, todo) -> dict:
    """A flip stopped after its list: the flag where it was stopped inside it, then the renames alone. A file changed
    since it was compared stops it: what it now says is not in the store."""
    with _disk(), _held(home, [f["path"] for f in todo["files"] if os.path.isdir(os.path.dirname(f["path"]))]):
        n = sum(1 for f in todo["files"] if not os.path.lexists(f["aside"]) and _sha(f["path"]) not in (None, f["sha256"]))
        if n:
            raise Refused("file-changed: %d state files changed after the store became the record; nothing moved; "
                          "`switch flip-back` keeps them" % n)
        record.set_flag(actor, record=record.STORE, home=home)       # `already`, or finished
        return _move(home, path, todo)


def _move(home, path, todo) -> dict:
    moved, gone, n = collections.Counter(), 0, 0
    for f in todo["files"]:
        if os.path.lexists(f["aside"]):              # moved before; what stands in its place now is not ours to move
            continue
        if not os.path.lexists(f["path"]):
            gone += 1
            continue
        _rename(f["path"], f["aside"])
        moved[f["class"]] += 1
        n += 1
        _stop("flip-move", n)
    _stop("flip-moved")
    todo["done"] = True
    atomic.write_json(path, todo)
    left, late = collections.Counter(), 0
    for _path, cls, _key, carried in carry.state_files(home):
        if carried:
            late += 1
        else:
            left[cls] += 1
    with _reading(home) as c:
        seq = _open_flip(c)
    out = {"ok": not (late or gone), "record": record.STORE, "moved": dict(moved), "left_on_files": dict(left),
           "by_word": todo["by_word"], "seq": seq}
    if todo["by_word"]:
        out["by_word_note"] = "%d ids are lacking by the user's own word" % sum(todo["by_word"].values())
    if late:
        out["late"] = late
    if gone:
        out["gone"] = gone
    return out


# ---------------------------------------------------------------- the way back

def _touched(c, rows, carried) -> tuple:
    """({(class, key)} of the state files whose rows are among `rows`, {table: n} of rows no state file holds)."""
    out, other = set(), collections.Counter()
    one = {cls: next(iter(carried.get(cls, [])), None) for cls in ONE}
    for tbl, key, old, new in rows:
        kind = key.get("kind") if tbl == "doc" else None
        if tbl == "job":
            out |= {("board", r.get("sitting")) for r in (old, new) if r}
        elif tbl == "session":
            out.add(("launches", key["id"]))
        elif tbl == "inhand" or kind in ONE:
            cls = ONE.get(kind, "inhand")
            out.add((cls, one[cls]))
        elif tbl == "doc" and kind in discard.DOC_KINDS:
            out.add((kind, key["id"]))
        else:
            other[tbl] += 1
    return out, other


def _projected(c, seq, upto=None) -> set:
    """The page's documents projected, acknowledged or taken out since `seq` (`upto`: and not after it). A projection
    counts with no ack: the page may hold it all the same, for the hook may fail to keep the ack."""
    names = {json.loads(key)["name"] for key, in c.execute(
        "SELECT key FROM change WHERE tbl='projection' AND seq>? AND seq<=?", (seq, _last(c) if upto is None else upto))}
    return {n for n in names if n.startswith(PAGE)}


def _unfolded(db) -> bool:
    """Whether a -wal or a -journal that is not empty stands beside a kept store, or cannot be told not to."""
    for suffix in ("-wal", "-journal"):
        try:
            if os.path.getsize(db + suffix) > 0:
                return True
        except FileNotFoundError:
            pass
        except OSError:
            return True
    return False


def _page(home, c, since) -> dict:
    """{what: n} of all that may stand in the page and not in the files. A file projected before this flip may have
    been set in the page after it and its ack lost: no row says so, so each projection there ever was counts, in this
    store and in every one set aside. A store that cannot be asked, one restored from a backup (it lacks the rows after
    it), or one set aside with a -wal or -journal beside it (the read below would not see its rows) counts too."""
    before, silent = _projected(c, 0, since), 0
    silent += c.execute("SELECT count(*) FROM txn WHERE kind='restore'").fetchone()[0]
    try:
        kept = ids.kept_dirs(home)
    except OSError:                                  # whatever stands there cannot be asked
        kept = []
        silent += 1
    silent += len(set(discard._discarded(discard._meta(c))) - {os.path.basename(d) for d in kept})
    for d in kept:
        db = os.path.join(d, "store.db")
        if _unfolded(db):
            silent += 1
            continue
        try:
            with contextlib.closing(core._ro_immutable(db)) as k:
                before |= _projected(k, 0)
                silent += k.execute("SELECT count(*) FROM txn WHERE kind='restore'").fetchone()[0]
        except (sqlite3.Error, ValueError, KeyError, TypeError):
            silent += 1
    out = {"page documents": len(_projected(c, since)), "page documents of before this flip": len(before),
           "stores restored or not readable": silent}
    return {k: n for k, n in out.items() if n}


def _place(home, cls, key):
    """Where the file of a session or a sitting that came after the flip goes, as its tool would have it; else None."""
    if cls == "launches":
        brief = os.path.join(paths.home(home), "brief")
        dirs = [os.path.join(brief, p, "sessions", key) for p in sorted(os.listdir(brief))] if os.path.isdir(brief) else []
        dirs = [d for d in dirs if os.path.isdir(d)]
        # the tool locks the file's own name, at the store too: that says which directory is the session's
        dirs = [d for d in dirs if os.path.exists(os.path.join(d, "launches.json.lock"))] or dirs
        return os.path.join(dirs[0], "launches.json") if dirs else None
    if cls == "progress":
        st = core.read_state(home) or {}
        scr = carry._read(s1local._sittings, s1local.Sweep(), st, st.get("sittings") or {}).get(key)
        return os.path.join(scr, "speaker", "progress.json") if scr else None
    if cls in carry.SINGLE:                          # the notebook's own project, whose list began after the flip
        d = carry._state(home)[1].get(key)
        return os.path.join(d, carry.SINGLE[cls]) if isinstance(d, str) and os.path.isdir(d) else None
    return None


def _exports(home, c, todo, touched) -> list:
    """[(file of the list or a new one, the bytes its rows give or None where they did not change)]. Refused where
    rows changed that no file can be written from: nothing has moved yet."""
    known = {(f["class"], f["key"]) for f in todo["files"]}
    files, lost = list(todo["files"]), 0
    for cls, key in sorted(touched - known, key=str):
        if cls == "launches":
            got = inhand_rows.session_get(c, key)
            if got and not got[0]["launches"]:
                continue                             # none launched: as no file at all
        path = _place(home, cls, key)
        if path is None:
            lost += 1
        else:
            files.append({"path": path, "aside": None, "class": cls, "key": key, "sha256": None})
    out = []
    for f in files:
        want = None
        if (f["class"], f["key"]) in touched:
            try:
                want = carry.export_state(c, f["class"], f["key"])
            except Refused:
                lost += 1
        out.append((f, want))
    if lost:
        raise Refused("no-place: the rows of %d state files changed and no file of theirs can be told (a session's has "
                      "its directory under brief/); nothing changed" % lost)
    return out


def _back(c, f, want, stamp) -> tuple:
    """One file back in its place: (`returned` | `rewritten` | None where it stood right already, whether a stranger
    was set aside). Its rows unchanged, it is the file itself; changed, their export, and the older stays aside."""
    path, sha = f["path"], f["sha256"]
    have, kept = _sha(path), _sha(f["aside"]) if f["aside"] else None
    if want is None and sha not in (have, kept):     # neither is the file that was set aside: the rows still have it
        want = carry.export_state(c, f["class"], f["key"])
    new = sha if want is None else hashlib.sha256(want).hexdigest()
    if have == new:
        return None, False
    if have is not None:
        _rename(path, _aside(path, stamp))
        _stop("flipback-aside")
    if want is None:
        _rename(f["aside"], path)
    else:
        atomic.write_json(path, json.loads(want))    # the dump the bytes came from
    return "returned" if want is None else "rewritten", have not in (None, sha)


def flip_back(actor: Actor, page_restored=False, home=None) -> dict:
    """{record, returned {class: n}, rewritten {class: n}} of this run, and `set_aside`: files found standing where one
    was to go back, and kept. `page_restored`: the owner's word that the page was looked at and is as it was before the
    flip; wanted wherever the store cannot show that nothing it projected, in this flip or before, was set in the page
    (`_page`)."""
    require_command(actor, "switch")
    carry.no_swap(home)
    try:
        flag = record.read(home)
    except record.RecordFault as e:
        if e.why != "differs":
            raise
        try:                                         # a flip-back stopped inside the flag, every file back: finished
            record.set_flag(actor, record=record.FILES, home=home)
            return {"ok": True, "record": record.FILES, "returned": {}, "rewritten": {}}
        except record.RecordFault as again:
            if again.why != "differs":
                raise
        # or a flip stopped there: its flag is finished, or refused, and then the ordinary way back
        record.set_flag(actor, record=record.STORE, home=home)
        flag = record.read(home)
    if flag.record != record.STORE:
        raise Refused("not-store: the record is the files; nothing changed")
    got = _newest(home)
    if got is None:
        raise Refused("no-flip: no list of files set aside stands here; nothing changed")
    path, todo = got

    def look(c, since, what):
        """The rows since `since` that the files can take, or the refusal."""
        touched, other = _touched(c, _content_since(c, since), flag.carried)
        words = {}
        if other:
            words["record-written"] = sum(other.values())
        pages = {} if page_restored else _page(home, c, since)
        if pages:
            words["page-projected"] = sum(pages.values())
        _words(words, "%s (%s)%s" % (what, ", ".join("%s %d" % kv for kv in sorted(
            {**other, **pages}.items())), PAGE_WORD if pages else ""))
        return touched

    said = "the store holds, or the page may show, what the files and the notebook do not"
    with _disk(), _reading(home) as c:
        since = _open_flip(c)
        if since is None or since <= todo["after"]:
            raise Refused("no-flip: the store and the list of files do not name the same flip; nothing changed")
        files = [f["path"] for f, _ in _exports(home, c, todo, look(c, since, said))]
    with _disk():
        for p in files:
            os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        with _held(home, files), _reading(home) as c:
            last = _last(c)
            exports = _exports(home, c, todo, look(c, since, said))
            if not {f["path"] for f, _ in exports} <= set(files):
                raise Refused("files-moved: a session or a sitting came meanwhile; nothing changed; run it again")
            if not (todo["done"] and todo.get("back") is True):     # from here on a flip that was stopped is not to be
                todo.update(done=True, back=True)                   # gone on with, and this is (`discard.flip_begun`)
                atomic.write_json(path, todo)
            _stop("flipback-list")
            stamp, counts, strangers, n = _stamp(home), {"returned": collections.Counter(),
                                                         "rewritten": collections.Counter()}, 0, 0
            for f, want in exports:
                how, stranger = _back(c, f, want, stamp)
                strangers += stranger
                if how:
                    counts[how][f["class"]] += 1
                    n += 1
                    _stop("flipback-move", n)
            _stop("flipback-moved")

            def check(t):
                if _content_since(t.c, last) or (not page_restored and _projected(t.c, last)):
                    raise Refused("written-meanwhile: a row came after the files were written; the record is still the "
                                  "store; run it again")

            record.set_flag(actor, record=record.FILES, home=home, check=check)
    out = {"ok": True, "record": record.FILES, **{k: dict(v) for k, v in counts.items()}}
    if strangers:
        out["set_aside"] = strangers
    return out
