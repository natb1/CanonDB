"""The frozen notebook: the single opening of its gate for the one line that says where the record went, and its tabs'
revisions saved at the freeze and compared after, and one tab written late read.

`<home>/switch/line-open.json` {session, doc, at} is the opening: the gate (hooks/docs-write-gate.py) renames it `.used`
and lets one update of that document by that session pass, within ten minutes. `line done` ends it for this freeze: no
opening after. `revs` reads a saved read of the notebook's tab list, or the manifest `views.py` writes (counts alone
are printed, the names go to a 0600 file), or the transcripts of the helpers that read the tab list and an outline of
each tab: of those only the revision, the node and the tab's name are lifted, for the reads are of both sides, and no
name is said of a tab that is not the user's or the tradition's. A difference is shown, never imported. `late` lifts the
whole text of one tab whose difference has its line row. Nothing here is removed: what is replaced or closed is renamed
beside itself."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import secrets

from hypo import read as hread, record, views

from . import core, paths, roles
from .carry import no_swap
from .roles import Actor, Refused
from .transfer import dec

MINUTES = 10
OPEN = "line-open.json"
REVS = "revs.json"
READS = "reads"                                                 # the form of a baseline from helpers' transcripts
NAMED = ("user", "tradition")                                   # the sides whose tabs are named
UNKNOWN = "unknown"                                             # of a tab the store has no node of: held as `ai`
UNREAD = 40                                                     # so many bodies not read are named by their ids
PAGE_BYTES = 25_000                                             # one page of `late` as it is printed (look L8)


def switch_dir(home=None) -> str:
    d = os.path.join(paths.home(home), "switch")
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    return d


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _said(at: datetime.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp() -> str:
    return "%s-%s" % (_now().strftime("%Y%m%dT%H%M%SZ"), secrets.token_hex(3))


def _new(path, data):
    """A new 0600 file, whole or not there; FileExistsError where one stands."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    try:
        os.link(tmp, path)
    finally:
        os.unlink(tmp)
    core._fsync_dir(os.path.dirname(path))


def _aside(path, word) -> bool:
    """`path` renamed `<path>.<word>-<stamp>`; False where it is gone (the gate took it)."""
    try:
        os.rename(path, "%s.%s-%s" % (path, word, _stamp()))
    except FileNotFoundError:
        return False
    return True


# ---------------------------------------------------------------- the single line

def _done_path(d, flag) -> str:
    """The end of the line of this freeze: a later freeze has its own."""
    return os.path.join(d, "line-done-%s.json" % hashlib.sha256(flag.freeze_id.encode()).hexdigest()[:12])


def _expired(path) -> bool:
    try:
        with open(path, encoding="utf-8") as fh:
            at = datetime.datetime.fromisoformat(json.load(fh)["at"].replace("Z", "+00:00"))
        return _now() - at > datetime.timedelta(minutes=MINUTES)
    except FileNotFoundError:
        return False
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False                                            # not to be told: it stands


def line(actor: Actor, act, home=None) -> dict:
    """`open`: the gate lets one update by this session pass, {open, until}. `done`: no opening after, {done}."""
    no_swap(home)
    flag = record.read(home)
    if not flag.frozen:
        raise Refused("not-frozen: the notebook is not frozen; its gate is not shut")
    d = switch_dir(home)
    path, done = os.path.join(d, OPEN), _done_path(d, flag)
    if act == "open":
        if actor.terminal or not actor.session or actor.session == "unknown":
            raise Refused("no-session: the opening is for the session that writes the line; none is known here")
        if os.path.lexists(done):
            raise Refused("line-done: the line of this freeze is written; no opening after it")
        if _expired(path):                                      # unused, and the gate lets nothing pass by it any more
            _aside(path, "expired")
        at = _now()
        try:
            _new(path, {"session": actor.session, "doc": flag.frozen, "at": _said(at)})
        except FileExistsError:
            raise Refused("line-open: an opening stands already") from None
        return {"ok": True, "open": True, "until": _said(at + datetime.timedelta(minutes=MINUTES))}
    if act != "done":
        raise ValueError(act)
    if os.path.lexists(done):
        return {"ok": True, "done": True, "already": True}
    if not any(os.path.lexists(p) for p in (path, path + ".used")):
        raise Refused("line-never-opened: no line was opened; nothing to end")
    try:
        _new(done, {"session": actor.session, "at": _said(_now())})
    except FileExistsError:
        pass
    _aside(path, "closed")                                      # after: a stop between leaves no way to open again
    return {"ok": True, "done": True, "already": False}


# ---------------------------------------------------------------- the tabs' revisions

def _load(file):
    try:
        with open(file, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as e:
        raise Refused("revs-unread: the file cannot be read as JSON (%s)" % type(e).__name__) from None


def _rev(*places):
    """The revision the first of `places` that names one holds, as words."""
    for p in places:
        for k in ("rev", "version") if isinstance(p, dict) else ():
            if isinstance(p.get(k), (int, str)) and not isinstance(p[k], bool) and str(p[k]).strip():
                return str(p[k])
    return None


def tab_revs(found) -> dict:
    """{"form", "tabs": {id: [rev, name]}} of a whole saved read of the tab list, by tab, or of a views manifest, by
    node. Refused where it is neither, is not whole, or a tab says no revision: never taken for unchanged."""
    if isinstance(found, dict) and isinstance(found.get("files"), list) and found["files"] \
            and all(isinstance(f, dict) and "node" in f for f in found["files"]):
        found = found["files"]
    if isinstance(found, list):
        form, rows = "manifest", [(e.get("node"), _rev(e), e.get("tab")) for e in found if isinstance(e, dict)]
        n = len(found)
    elif isinstance(found, dict):
        if not views.complete(found) or found.get("complete") is False:
            raise Refused("revs-not-whole: the read of the tab list is not complete")
        lst = views.tab_list(found)
        files = lst.get("files")
        value = lst.get("value", lst)
        meta = value.get("tabs") if isinstance(value, dict) else None
        meta = meta if isinstance(meta, dict) else {}
        files = files if isinstance(files, list) else []
        form, n, rows = "list", len(files), []
        for f in files:
            if isinstance(f, dict):
                m = meta.get(f.get("id")) if isinstance(f.get("id"), str) else None
                m = m if isinstance(m, dict) else {}
                rows.append((f.get("id"), _rev(f.get("content"), f), m.get("name")))
    else:
        form, n, rows = "", 0, []
    tabs = {i: [rev, str(name or i)] for i, rev, name in rows if isinstance(i, str) and i}
    if not tabs or len(tabs) != n:
        raise Refused("revs-malformed: the file is no read of a tab list and no manifest of views")
    bare = sum(1 for rev, _ in tabs.values() if rev is None)
    if bare:
        raise Refused("revs-missing: %d of %d tabs say no revision" % (bare, len(tabs)))
    return {"form": form, "tabs": tabs}


def _frozen(home) -> record.Flag:
    no_swap(home)
    flag = record.read(home)
    if not flag.frozen:
        raise Refused("not-frozen: the revisions are saved and compared of a frozen notebook")
    return flag


def revs(actor: Actor, act, file=None, helpers=(), home=None) -> dict:
    """`save`: the revisions kept. `compare`: the revisions now against those kept.
    Of FILE: an earlier save of a FILE set aside, by a save of `helpers` too, so `revs-saved` is said of reads alone; {changed, gone, new} as counts, the names in a 0600 file under
    `<home>/switch/`. Of `helpers`: the baseline is written once for a freeze and never moved, and its save says what
    differs from the import's copy, {since_copy: {file, changed, gone, new, left_out, no_rev}}, ids alone, the rows in
    that 0600 file, which `ops lines late` takes as a compare; a compare gives, and
    writes 0600, {ok, at, freeze_id, compares, days, file, changed, gone, new}, a row for each tab. Both say the tabs whose
    latest read gave no revision, {reread_failed, reread_tabs}: a compare with one is not `ok`, nor one of `compares`, and a
    save with one is refused, so of a save they are always none."""
    if act not in ("save", "compare"):
        raise ValueError(act)
    if (file is None) != bool(helpers):
        raise roles.Usage("switch revs save|compare FILE | --helper ID [--helper ID ...]")
    flag = _frozen(home)
    return _by_reads(act, helpers, flag, home) if helpers else _by_file(act, file, flag, home)


def _by_file(act, file, flag, home) -> dict:
    now = tab_revs(_load(file))
    d = switch_dir(home)
    path = os.path.join(d, REVS)
    if act == "save":
        if os.path.lexists(path):
            was = _load(path)
            if isinstance(was, dict) and was.get("form") == READS and was.get("freeze_id") == flag.freeze_id:
                raise Refused("revs-saved: the revisions of this freeze are saved from reads; they are not moved")
            _aside(path, "aside")
        _new(path, {**now, "freeze_id": flag.freeze_id, "at": _said(_now())})
        return {"ok": True, "saved": len(now["tabs"])}
    was = _baseline(path, flag, now["form"])
    a, b = was["tabs"], now["tabs"]
    names = {"changed": sorted(b[i][1] for i in set(a) & set(b) if a[i][0] != b[i][0]),
             "gone": sorted(a[i][1] for i in set(a) - set(b)), "new": sorted(b[i][1] for i in set(b) - set(a))}
    name = "revs-compare-%s.json" % _stamp()
    _new(os.path.join(d, name), {**names, "at": _said(_now())})
    return {"ok": True, **{k: len(v) for k, v in names.items()}, "names": name}


def _baseline(path, flag, form) -> dict:
    if not os.path.lexists(path):
        raise Refused("revs-not-saved: no revisions were saved to compare with")
    was = _load(path)
    if not isinstance(was, dict) or not isinstance(was.get("tabs"), dict):
        raise Refused("revs-unread: the revisions saved are not in their form")
    if was.get("freeze_id") != flag.freeze_id:
        raise Refused("revs-other-freeze: the revisions saved are of another freeze")
    if was.get("form") != form:
        raise Refused("revs-other-form: the revisions saved and these are of two forms (a tab list, a manifest of "
                      "views, reads of a helper)")
    return was


# ---------------------------------------------------------------- what a helper read, by its transcript

def _when(said):
    """A time with its zone, or None."""
    try:
        at = datetime.datetime.fromisoformat(said.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return at if at.tzinfo else None


class _Transcript:
    """The calls and answers of a helper's transcript, one part a line, as `views.reads` and `views.lift` take them. The
    harness's other lines (`api-request-blob` says the calls again, with no time) and a call under another document's
    container are left out. `at` is, while `views.reads` gives a read, the time of its call; None where the call's line
    or its answer's names none; `call` is that call's id, and `asks` each call's time and what it asked, by its id."""

    def __init__(self, helper, doc):
        try:
            path = views.helper_transcript(helper, os.environ)
            if views.import_fetch(path):
                raise ValueError("it is of an import fetcher, whose reads are the first import's alone")
            with open(path, encoding="utf-8", newline="\n") as fh:
                rows = fh.readlines()
        except (OSError, ValueError) as e:
            why = str(e) if type(e) is ValueError else type(e).__name__
            raise Refused("revs-no-transcript: %s" % why) from None
        self.root, self.at, self.rows, self.doc = views.tool_results_of(path), None, [], doc
        self.call, self.asks = None, {}
        for raw in rows:
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            msg = row.get("message") if isinstance(row, dict) and row.get("type") in ("assistant", "user") else None
            if isinstance(msg, dict) and isinstance(msg.get("content"), list):
                self.rows += [(_when(row.get("timestamp")), msg.get("role"), p) for p in msg["content"]
                              if isinstance(p, dict)]

    def _other(self, part) -> bool:
        box = views.arguments(views.arguments(part.get("input")).get("container")).get("id")
        return box is not None and record.document_id(box) != self.doc

    def lines(self):
        calls = {}
        for at, role, part in self.rows:
            if part.get("type") == "tool_use":
                if self._other(part):
                    continue
                calls[part.get("id")] = at
                self.asks[part.get("id")] = (at, views.asked(part))
            elif part.get("type") == "tool_result":
                asked = calls.get(part.get("tool_use_id"))
                self.at = asked if at is not None else None
                self.call = part.get("tool_use_id")
            yield json.dumps({"message": {"role": role, "content": [part]}})

    def reads(self):
        """(time, read, found, error) of each read answered; a denied or failed one, which holds neither, is no read."""
        for read, found, error, _ in views.reads(self.lines(), self.root):
            if read.kind != "search" and (found is not None or error):
                yield self.at, read, found, error

    def looks(self):
        """(time, read, found, error) of each read asked, in the order asked; one that was denied, failed or never
        answered has neither `found` nor `error`."""
        got = {}
        for _, found, error, _ in views.reads(self.lines(), self.root):
            if found is not None or error:
                got[self.call] = (self.at, found, error)
        for call, (at, read) in self.asks.items():
            if read is not None and read.kind != "search":
                at, found, error = got.get(call, (at, None, None))
                yield at, read, found, error


def _fresh(at, floor):
    """A read no older than an hour, nor than `floor`; one with no time is never taken for fresh."""
    from .first_import import STALE
    if at is None:
        raise Refused("revs-old: a read's line in the transcript names no time; read again")
    if abs((_now() - at).total_seconds()) > STALE:
        raise Refused("revs-old: a read is older than an hour; read again")
    if floor is not None and at < floor + datetime.timedelta(seconds=1):    # the mark's time is cut to its second
        raise Refused("revs-old: a read is older than the end of the notebook's line, or than the revisions saved; "
                      "read again")


def _lifted(helpers, flag, floor) -> tuple:
    """({node: (rev, the tab's name or None)} of every tab of the tab list, the tabs whose latest read gave no revision,
    the body of the one top-level reserved tab, the lease's, or None where there is none or more than one), from the
    reads of `helpers`: the latest whole tab list, the latest read of each tab that gave a revision, its first page or
    its outline enough. Such a revision is true, and a write since is not seen by it: hence the second. Refused where
    one tab was not read, by the ids of the bodies not read."""
    lists, tabs, others = [], [], False
    for helper in dict.fromkeys(helpers):
        for at, read, found, error in _Transcript(helper, flag.frozen).looks():
            if read.object == "project":
                if record.document_id(read.id) != flag.frozen:
                    others = True
                elif found is None or found.get("verdict") == "deny":
                    lists.append((at, None))
                elif isinstance(views.tab_list(found).get("files"), list):
                    lists.append((at, None if views.list_incomplete(found) else views.tab_list(found)))
            elif read.object == "node":
                tag = {} if found is None else views.tag_of(found)
                tabs.append((at, read.id, tag.get("node"), _rev(tag, views.data_of(found), found) if tag else None))
    if not lists:
        raise Refused("revs-other-document: the tab list read is not the frozen notebook's" if others else
                      "revs-missing: the transcripts hold no read of the tab list")
    if any(e[0] is None for e in lists + tabs):
        _fresh(None, floor)
    at, lst = sorted(lists, key=lambda e: e[0])[-1]             # of two at one time the one that stands later
    if lst is None:
        raise Refused("revs-not-whole: the last read of the tab list is not whole")
    _fresh(at, floor)
    bodies, names = views.doc_bodies(lst), views.tab_list(lst).get("value")
    names = names.get("tabs") if isinstance(names, dict) else None
    n, got, last = len(lst["files"]), {}, {}
    for at, asked, node, rev in sorted(tabs, key=lambda e: e[0]):
        asked = bodies.get(asked, asked)
        last[asked] = rev is not None and node in (None, asked) # another node's view is no read of this tab
        if last[asked]:
            got[asked] = (at, rev)
    out = {}
    for tab, body in bodies.items():
        at, rev = got.get(body, (None, None))
        if rev is not None:
            _fresh(at, floor)
            meta = names.get(tab) if isinstance(names, dict) else None
            name = meta.get("name") if isinstance(meta, dict) else None
            out[body] = (rev, name if isinstance(name, str) and name else None)
    if not n or len(out) != n:
        lost = sorted(set(bodies.values()) - set(out))
        raise Refused("revs-missing: %d of %d tabs were not read, or their read says no revision%s" % (
            n - len(out), n, _named(lost)))
    metas = {t: m for t, m in names.items() if isinstance(m, dict)} if isinstance(names, dict) else {}
    heads = [t for t in hread.reserved(metas) if not metas[t].get("subtabOf")]
    return out, sorted(b for b in out if not last[b]), bodies.get(heads[0]) if len(heads) == 1 else None


def _named(bodies) -> str:
    """The ids of the bodies as a refusal names them, `UNREAD` at the most."""
    more = " and %d more" % (len(bodies) - UNREAD) if len(bodies) > UNREAD else ""
    return ": " + ", ".join(bodies[:UNREAD]) + more if bodies else ""


def _reread(tabs) -> dict:
    return {"reread_failed": len(tabs), "reread_tabs": tabs}


def _copied(c) -> dict:
    """{the id of a tab's body: [(side, the node's id, the revision copied or None)]} of the nodes the import made from a
    tab: `extra.tab` names it, where a node made of a draw has its own id there and in `body` (draws.py) and any other has
    none, its `body` being words. A `body` that is no single word was set since, and is no id."""
    out = {}
    for side, name, body, rev in c.execute(
            "SELECT side, id, body, rev FROM node WHERE owner = ? AND body IS NOT NULL "
            "AND json_extract(extra, '$.tab') <> id ORDER BY rid", (core.DEFAULT_OWNER,)):
        body = dec(body)
        if isinstance(body, str) and re.fullmatch(r"\S+", body):
            out.setdefault(body, []).append((side, name, _rev({"rev": dec(rev)})))
    return out


def _side(c, node) -> str:
    """The side of the store's node of a tab: the one whose body it is, an imported node's `id` being the tab's name;
    else the one of that id, its aliases followed. `unknown` where it has none, or two of two sides."""
    sides = {side for side, _, _ in _copied(c).get(node, ())}
    if sides:
        return sides.pop() if len(sides) == 1 else UNKNOWN
    for _ in range(16):
        r = c.execute("SELECT side FROM node WHERE owner = ? AND id = ?", (core.DEFAULT_OWNER, node)).fetchone()
        if r:
            return r[0]
        r = c.execute("SELECT new FROM alias WHERE owner = ? AND old = ?", (core.DEFAULT_OWNER, node)).fetchone()
        if not r:
            break
        node = r[0]
    return UNKNOWN


def _late(node, rev) -> str:
    """The id of the line of a tab's difference: by the revision it stands at, or by the word `gone`."""
    return "late-" + hashlib.sha256(("%s:%s" % (node, "gone" if rev is None else rev)).encode()).hexdigest()[:12]


def _stands(c, line) -> bool:
    """The line row stands, in any state."""
    return c.execute("SELECT 1 FROM line WHERE owner = ? AND id = ?", (core.DEFAULT_OWNER, line)).fetchone() is not None


def _row(c, node, was, now) -> dict:
    """A tab's difference; `was` and `now` are (revision, name), or None where it was not or is not there."""
    side, rev = _side(c, node), now[0] if now else None
    return {"node": node, "side": side, "name": (now or was)[1] if side in NAMED else None,
            "rev_was": was[0] if was else None, "rev": rev, "line": _late(node, rev), "open": _stands(c, _late(node, rev))}


def _since_copy(c, now, lease) -> tuple:
    """What the notebook holds otherwise than the import copied it: (as it is printed, by the ids of the tabs' bodies
    alone; the rows of a compare). Of the tabs no node has the body of, `left_out` is the one top-level reserved tab
    (`lease`, None where it is not one alone), which the import never takes and which has no row; every other is `new`,
    with its row, a second reserved tab and one under a reserved tab too: a write there is seen by nothing else.
    `no_rev`: copied, at no revision known."""
    copied = _copied(c)
    was = {n: [r for _, _, r in at if r is not None] for n, at in copied.items()}
    moved = {n: next((r for r in was[n] if r != now[n][0]), None) for n in sorted(set(was) & set(now))}
    moved = {n: r for n, r in moved.items() if r is not None}
    gone, new = sorted(set(was) - set(now)), sorted(set(now) - set(was) - {lease})
    said = {"changed": [{"node": n, "rev_was": r, "rev": now[n][0]} for n, r in moved.items()], "gone": gone,
            "new": new, "left_out": sorted((set(now) - set(was)) & {lease}),
            "no_rev": sorted(n for n in set(was) & set(now) if not was[n])}
    return said, {"changed": [_row(c, n, (r, None), now[n]) for n, r in moved.items()],
                  "gone": [_row(c, n, ((was[n] or [UNKNOWN])[0], copied[n][0][1]), None) for n in gone],
                  "new": [_row(c, n, None, now[n]) for n in new]}


def _compares(d, flag) -> list:
    """The compares written in this freeze: its baseline is one."""
    out = []
    for name in sorted(os.listdir(d)):
        if re.match(r"revs-compare-.*\.json\Z", name):
            try:
                got = _load(os.path.join(d, name))
            except Refused:
                continue
            if isinstance(got, dict) and got.get("freeze_id") == flag.freeze_id:
                out.append(got)
    return out


def _by_reads(act, helpers, flag, home) -> dict:
    d = switch_dir(home)
    path = os.path.join(d, REVS)
    if act == "save":
        old = None
        if os.path.lexists(path):
            old = _load(path)
            if not isinstance(old, dict):
                raise Refused("revs-unread: the revisions saved are not in their form")
            if old.get("form") == READS and old.get("freeze_id") == flag.freeze_id:      # a FILE's is set aside, below
                raise Refused("revs-saved: the revisions of this freeze are saved; they are not moved")
        try:
            floor = _when(_load(_done_path(d, flag))["at"])
        except (Refused, KeyError, TypeError):
            floor = None
        if floor is None:
            raise Refused("line-not-done: the revisions are saved after the line on the notebook: `switch line done`, "
                          "then read, then save")
        now, unread, lease = _lifted(helpers, flag, floor)
        if unread:                                              # a baseline is written once: never from such a read
            raise Refused("revs-reread: the latest read of %d tab(s) gave no revision%s; nothing saved; read them again and "
                          "save with that helper's id added" % (len(unread), _named(unread)))
        c = core.open_store(home, "ro")
        try:
            tabs = {n: [rev, name if _side(c, n) in NAMED else None] for n, (rev, name) in now.items()}
            said, rows = _since_copy(c, now, lease)
        finally:
            c.close()
        since = os.path.join(d, "revs-since-copy-%s.json" % _stamp())     # before the baseline, which hides them after
        _new(since, {"ok": True, "at": _said(_now()), "freeze_id": flag.freeze_id, **_reread(unread), **rows})
        if old is not None:
            _aside(path, "aside")
        try:
            _new(path, {"form": READS, "tabs": tabs, "freeze_id": flag.freeze_id, "at": _said(_now())})
        except FileExistsError:
            raise Refused("revs-saved: another save of this freeze was made just now; it is not moved") from None
        return {"ok": True, "saved": len(tabs), **_reread(unread), "since_copy": {"file": since, **said}}
    was = _baseline(path, flag, READS)
    since = _when(was.get("at"))
    if since is None:
        raise Refused("revs-unread: the revisions saved name no time")
    a, (b, unread, _) = was["tabs"], _lifted(helpers, flag, since)
    c = core.open_store(home, "ro")
    try:
        def row(n):
            return _row(c, n, a.get(n), b.get(n))
        rows = {"changed": [row(n) for n in sorted(set(a) & set(b)) if a[n][0] != b[n][0]],
                "gone": [row(n) for n in sorted(set(a) - set(b))], "new": [row(n) for n in sorted(set(b) - set(a))]}
    finally:
        c.close()
    now = _now()
    out = os.path.join(d, "revs-compare-%s.json" % _stamp())
    whole = sum(1 for g in _compares(d, flag) if not g.get("reread_failed")) + (not unread)
    got = {"ok": not unread, "at": _said(now), "freeze_id": flag.freeze_id, "compares": whole,
           "days": (now - since).days, "file": out, **_reread(unread), **rows}
    _new(out, got)
    return got


# ---------------------------------------------------------------- one tab written late

def _pages(text) -> list:
    """`text` in pages of at most PAGE_BYTES as they are printed (JSON, every letter past ASCII escaped), cut at a
    line's end; a line longer than a page between two tags, else where it must. Joined they are `text`."""
    cost, out, i = [len(json.dumps(ch)) - 2 for ch in text], [], 0
    while i < len(text):
        j, n = i, 0
        while j < len(text) and n + cost[j] <= PAGE_BYTES:
            n, j = n + cost[j], j + 1
        if j < len(text):
            j = text.rfind("\n", i, j) + 1 or text.rfind("><", i, j) + 1 or j
        out.append(text[i:j])
        i = j
    return out or [""]


def _whole(helper, node, flag) -> tuple:
    """(rev, text) of the whole view of `node` the helper read last."""
    t = _Transcript(helper, flag.frozen)
    for at, read, found, error in t.reads():
        if read.object == "node" and read.id == node and (error or views.tag_of(found)):
            _fresh(at, None)
    view = views.lift(t.lines(), t.root).saved.get(("node", node))
    tag = views.tag_of(view) if view else {}
    head = views.OPENING.match(views.data_of(view)["xml"]).group(0) if tag else ""
    part = re.search(r"""\boutline\s*=|\bsinceRev\s*=\s*['"](?!0?['"])""", head)
    whole = head and not part and views.data_of(view).get("complete") is True
    if not whole or tag.get("node") != node or not tag.get("rev"):
        raise Refused("late-not-whole: the transcript holds no whole view of this tab as its last read; fetch it again")
    return tag["rev"], views.data_of(view)["xml"]


def late(actor: Actor, helper, node, out=None, start=1, home=None) -> dict:
    """The whole text of one tab a `late` fetch read, whose difference has its line row. With `out`, a new 0600 file
    under the sitting's scratch, {ok, node, out, rev, bytes}; else page `start` of it, {ok, node, rev, text, next?}. A
    tab of side `ai` or `unknown` is the reviewer's to read, or the principal's own, and goes to no file."""
    if out is not None and (actor.kind == "reviewer" or start != 1):
        raise roles.Usage("switch revs late --helper ID --node N [--out FILE | --from K]; a reviewer names no FILE")
    flag = _frozen(home)
    d = switch_dir(home)
    c = core.open_store(home, "ro")
    try:
        lines = {r["line"] for got in _compares(d, flag) for k in ("changed", "gone", "new")
                 for r in got.get(k) or [] if isinstance(r, dict) and r.get("node") == node and r.get("line")}
        named = c.execute("SELECT 1 FROM line WHERE owner = ? AND id GLOB 'late-*' AND instr(body, ?)",
                          (core.DEFAULT_OWNER, json.dumps(node))).fetchone()
        if not named and not any(_stands(c, x) for x in lines):
            raise Refused("late-no-line: no line stands for a difference of this tab; open it first (`ops lines late`)")
        if _side(c, node) not in NAMED and (out is not None or actor.kind not in ("reviewer", "principal")):
            raise Refused("late-ai: the tab is of the AI's side, or of none the store knows; a reviewer reads it")
        where = None if out is None else roles.scratch_file(out, new=True)
        rev, text = _whole(helper, node, flag)
        if not _stands(c, _late(node, rev)):
            raise Refused("late-no-line: the tab stands at another revision than its line's; compare again")
    finally:
        c.close()
    if where is None:
        pages = _pages(text)
        if not 1 <= start <= len(pages):
            raise Refused("late-no-page: the text has %d pages" % len(pages))
        return {"ok": True, "node": node, "rev": rev, "text": pages[start - 1],
                **({"next": start + 1} if start < len(pages) else {})}
    try:
        data = text.encode("utf-8")
        fd = os.open(where, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except UnicodeError:
        raise Refused("late-not-whole: the text cannot be written as UTF-8") from None
    except OSError as e:
        raise Refused("no new file can be made there (%s)" % type(e).__name__) from None
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    except OSError:
        os.unlink(where)                                        # this call's own, not whole
        raise
    return {"ok": True, "node": node, "out": where, "rev": rev, "bytes": len(data)}
