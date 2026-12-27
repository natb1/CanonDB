"""The role act's start view and the epochs, for the store's hooks (DESIGN §3 Epoch; PRIMING §1, §2; RELEVANCE §3).

    on_start(payload, env, taken=0), on_role(payload, call_rec, env, taken=0),
    on_prompt(payload, env, taken=0) -> str|None

`taken`: the characters hook.py puts in the same output, separators included. len(result) + taken <= OUT_MAX always.
The stored view's parts go out in order, each whole with its stamp line `[view <part> seq <N> sha <8>] items n`, while
they fit; the ledger gets the keys of those only (one store write, `delivery`), and each later prompt sends the next.
A part too long for an empty output is cut into pieces, each with the stamp (and `piece i/n`). No room for one part:
the line `VIEW WAITS`. Every write made here is the hook's own (core.attempt `own`): one that fails is no write of the
session's and bars nothing; an epoch that could not be opened is tried again at the hook's next call (hook.py).

At `files` (hypo/record.py) no view goes out and no view, subject or ledger row is written; the epochs open. On a
RecordFault: no view, the fault's words.

on_start, called by `principal hook start` (SessionStart):
- `startup`: opens epoch 1 when the session has none. A role already recorded for the session's current epoch (a
  confined launch, which took its role before the harness's start) is delivered then: confined start only on `startup`.
- `clear`: closes the epoch and opens the next; the new epoch has no role, so nothing is delivered. The store cannot
  be opened: the fault, and that the role and view of before the clear still stand.
- `compact`: opens no epoch; builds the view of the current epoch's role anew at the compaction's seq, clears the
  epoch's ledger and prompt parts, and delivers from the first part, all in one write. That write fails: the stored
  view, and why.
- `resume`: as a prompt; nothing new here.
- each of them at `store`, in a project with a notebook file, for a session with no role in its current epoch: `NO_ROLE`.
on_role, called by `principal hook post` after a main session's `principal role`: the parts of (session, current
epoch) not sent yet. No view stored for a role that has one: `VIEW NOT LOADED`. The store cannot be opened:
`STORE UNREACHABLE`. No store here at all (state.json names no store_id; the plugin's registry may share state.json):
None. Nothing here asks who runs it: the Pre hook refuses every tool call that runs `principal hook` (hook.py).

on_prompt, called by `principal hook prompt` (UserPromptSubmit): the subject (RELEVANCE §1), the next base parts, then
only what the main conversation does not hold: a changed line of A, a changed name or lead held as `[id] replaces the
copy of seq N`, C ranked by the subject where no lead is held. What does not fit is not entered in the ledger and so
goes at a later prompt; a lead is named meanwhile. The ledger is checked against the transcript first; any doubt sends
the whole stored view again from its first part and rewrites the epoch's ledger. One store write: subject, ledger, the
delta part's view row (part `P<seq>`), log rows `shown`. Its failure is said (`ledger not written: why`), never stops
the delivery.
The prompt's words rank C in memory and are stored nowhere: `subject.text` holds ids and matched keywords only.
No relative time anywhere."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import Counter

from hypo import record

from . import core, journal, ledger, paths, rank, view
from .hook import CLEAR_LOST, not_noted, store_here
from .roles import Actor, StoreFail

OUT_MAX = 9900                 # an output's characters, the caller's own among them; past 10,000 the harness cuts
ITEM_MAX = view.PART_MAX - 1 - 200                        # one line's room in a part, as view._pack cuts it
NOTICE_MAX = 300
# to a session with no role, where the store is the record: what stands in the project's files is not read as it
NO_ROLE = "The record is the store: the entry point's block says what to read"
WORDS_MAX = 12                 # the keywords a subject keeps
# words that name no matter, kept out of a subject's keywords whatever the graph holds
STOP = frozenset("""about after all and any are been before but can did does for from had has have her him his how into
its just may more most not now off one only our out over she should some than that the their them then there these they
this those too under very was were what when where which who why will with would yes you your""".split())
HOOK_BUSY_MS = 200
VIEW_NOT_LOADED = "VIEW NOT LOADED"
STORE_UNREACHABLE = "STORE UNREACHABLE"
VIEW_WAITS = "VIEW WAITS"
ERRORS = (StoreFail, core.Refused, core.Stale, record.RecordFault, sqlite3.Error, OSError)


def _home(env):
    return paths.home(env=env)


def _open(home):
    return core.open_store(home, "ro", busy_ms=HOOK_BUSY_MS)


def _flag(home):
    """(whether the record is the store, the fault's words or None)."""
    try:
        return record.at_store(home), None
    except record.RecordFault as e:
        return False, str(e)


class _Out:
    """One output: texts parted by an empty line, never past OUT_MAX with what the caller has taken."""

    def __init__(self, taken=0):
        self.texts, self.room = [], OUT_MAX - int(taken or 0)

    def left(self) -> int:
        return self.room - (2 if self.texts else 0)

    def add(self, text) -> bool:
        if len(text) > self.left():
            return False
        self.room = self.left() - len(text)
        self.texts.append(text)
        return True

    def line(self, text):
        """A line of ours, cut to the room there is; a stamp of a few characters says nothing and is left out."""
        if self.left() >= 10:
            self.add(text if len(text) <= self.left() else text[:self.left()])

    def text(self) -> str | None:
        return "\n\n".join(self.texts) or None


def _say(text, taken) -> str | None:
    out = _Out(taken)
    out.line(text)
    return out.text()


# ---------------------------------------------------------------- the stored parts

def stamp(row) -> str:
    return "[view %s seq %s sha %s]" % (row["part"], row["seq"], (row.get("sha256") or "")[:8])


def _items(row) -> str:
    n = row.get("items")
    return "" if n is None else " items %d" % n


def part_texts(rows) -> list:
    """Each stored part as delivered text: the part, then its stamp line; every text at most OUT_MAX."""
    out = []
    for r in rows:
        st, its = stamp(r), _items(r)
        text = r.get("text") or ""
        if len(text) + 1 + len(st) + len(its) <= OUT_MAX:
            out.append(text + "\n" + st + its)
            continue
        room = OUT_MAX - 200 - len(st) - len(" piece 999/999") - len(its)      # 200: our own lines beside a piece
        pieces = [text[i:i + room] for i in range(0, len(text), room)]
        for k, p in enumerate(pieces, 1):
            out.append(p + "\n" + st[:-1] + " piece %d/%d]" % (k, len(pieces)) + its)
    return out


def _units(base) -> list:
    """What is sent whole, in order: [{part, seq, text, keys, piece, last}], a part or a piece of one. `keys`: the
    ledger's for it (ledger.py: a part's own keys with its last piece)."""
    out = []
    for r in base:
        texts = part_texts([r])
        for k, text in enumerate(texts, 1):
            last = k == len(texts)
            keys = (list(r["keys"]) or ["part:" + r["part"]]) if last else []
            piece = k if len(texts) > 1 else None
            if piece:
                keys.append("piece:%d" % k)
            out.append({"part": r["part"], "seq": r["seq"], "text": text, "keys": keys, "piece": piece, "last": last})
    return out


def _unsent(units, lrows) -> list:
    """The units the ledger does not hold at the stored part's seq."""
    got = {(r["part"], r["seq"], r["key"]) for r in lrows}
    parts = {(p, s) for p, s, _ in got}
    return [u for u in units if ((u["part"], u["seq"], "piece:%d" % u["piece"]) not in got if u["piece"]
                                 else (u["part"], u["seq"]) not in parts)]


def _send_base(out, pend) -> list:
    """The units of `pend` that fit, in order, put in `out`; what waits is said. Returns those sent."""
    sent = []
    for u in pend:
        if not out.add(u["text"]):
            break
        sent.append(u)
    n = len(pend) - len(sent)
    if n and not sent:
        if not out.add("%s: no room in this output; %d parts, from the next prompt on" % (VIEW_WAITS, n)):
            out.add(VIEW_WAITS)
    elif n:
        out.add("the view goes on at the next prompt: %d parts" % n)
    return sent


def _rows_of(units) -> list:
    """The ledger rows (part, key, seq) of sent units."""
    return [(u["part"], k, u["seq"]) for u in units for k in u["keys"]]


def _role(conn, session, epoch):
    r = conn.execute("SELECT kind FROM session_role WHERE session=? AND epoch=?", (session, epoch)).fetchone()
    return r[0] if r else None


def is_delta(part) -> bool:
    return str(part).startswith("P")


def base_rows(conn, session, epoch, vkind) -> list:
    """The role act's stored parts (no prompt delta `P<seq>`), each with its keys and their count."""
    rows = [r for r in view.stored_view(conn, session, epoch, vkind) if not is_delta(r["part"])]
    for r in rows:
        r["keys"] = ledger.keys_of(conn, r["part"], r.get("text"))
        r["items"] = len(r["keys"])
    return rows


def _not_loaded(kind, epoch) -> str:
    return "%s: role %s, epoch %s, has no stored view; take it again: principal role %s" % (
        VIEW_NOT_LOADED, kind, epoch, kind)


def _session(payload, call_rec=None):
    return (call_rec or {}).get("session") or (payload or {}).get("session_id")


def _me(session, kind=None) -> Actor:
    return Actor(kind=kind, session=session, call=None, agent_id=None, terminal=False)


def _attempt(session, kind, home, apply, **words):
    core.attempt("delivery", _me(session, kind), json.dumps({"session": session, **words}).encode(), apply, home=home,
                 own="view")


def _unwritten(why) -> str:
    return "ledger not written: %s; the hook's own note, no write of this session's: what went out may come again" % why


def _seed(t, session, epoch, rows):
    for part, key, seq in rows:
        t.put("ledger", {"session": session, "epoch": epoch, "part": part, "key": key}, {"seq": seq})


def _reset(t, session, epoch):
    """The epoch's ledger rows and prompt parts dropped: nothing counts as held."""
    for part, key in t.c.execute("SELECT part, key FROM ledger WHERE session=? AND epoch=?",
                                 (session, epoch)).fetchall():
        t.drop("ledger", {"session": session, "epoch": epoch, "part": part, "key": key})
    for kind, part in t.c.execute("SELECT kind, part FROM view WHERE session=? AND epoch=? AND part LIKE 'P%'",
                                  (session, epoch)).fetchall():
        t.drop("view", {"session": session, "epoch": epoch, "kind": kind, "part": part})


def deliver(session, home, taken=0) -> str | None:
    """The parts of the current epoch's view not sent yet, those that fit, entered in the ledger; None when no role (or
    a role with no view by design)."""
    c = _open(home)
    try:
        epoch = core.current_epoch(c, session)
        kind = _role(c, session, epoch)
        vkind = view.ROLE_VIEW.get(kind) if kind else None
        if vkind is None:
            return None                                   # consult, bootstrap, interview: no view at the act
        base = base_rows(c, session, epoch, vkind)
        lrows = ledger.rows(c, session, epoch)
    finally:
        c.close()
    if not base:
        return _say(_not_loaded(kind, epoch), taken)
    out = _Out(taken)
    rows = _rows_of(_send_base(out, _unsent(_units(base), lrows)))
    if rows:
        try:
            _attempt(session, kind, home, lambda t: _seed(t, session, epoch, rows), delivery="base", epoch=epoch)
        except ERRORS as e:
            out.line(_unwritten(e))
    return out.text()


def _compact(session, epoch, home, taken) -> str | None:
    """The compaction: the role's view built at the write's own seq, the ledger begun anew with what goes out now."""
    c = _open(home)
    try:
        kind = _role(c, session, epoch)
    finally:
        c.close()
    vkind = view.ROLE_VIEW.get(kind) if kind else None
    if vkind is None:
        return None
    got = {}

    def apply(t):
        _reset(t, session, epoch)
        parts = view.build_view(t.c, vkind, "all", seq=t.seq, a=(kind == "sitting"))
        names = {p["part"] for p in parts}
        for r in view.stored_view(t.c, session, epoch, vkind):
            if r["part"] not in names:
                t.drop("view", {"session": session, "epoch": epoch, "kind": vkind, "part": r["part"]})
        for p in parts:
            t.put("view", {"session": session, "epoch": epoch, "kind": vkind, "part": p["part"]},
                  {"seq": t.seq, "text": p["text"], "sha256": _sha(p["text"])})
        got["out"] = _Out(taken)
        _seed(t, session, epoch, _rows_of(_send_base(got["out"], _units(base_rows(t.c, session, epoch, vkind)))))
    try:
        _attempt(session, kind, home, apply, delivery="compact", epoch=epoch)
        return got["out"].text()
    except ERRORS as e:                                   # the view as it was stored; the next prompt finds the doubt
        why = str(e)
    c = _open(home)
    try:
        base = base_rows(c, session, epoch, vkind)
    finally:
        c.close()
    if not base:
        return _say(_not_loaded(kind, epoch), taken)
    out = _Out(taken)
    _send_base(out, _units(base))
    out.line(_unwritten(why))
    return out.text()


def _holds_role(session, epoch, home) -> bool:
    c = _open(home)
    try:
        return _role(c, session, epoch) is not None
    finally:
        c.close()


def _note_left(session, home) -> bool:
    """Whether the journal holds a line of this session's epoch for the hook to try again."""
    J = journal.journal(home)
    try:
        return J.ok() and any(r and r.get("session") == session and str(r.get("own") or "").startswith("epoch ")
                              and r.get("state") not in journal.REUSABLE for r in J.read())
    except OSError:
        return False


def _no_role(payload, taken) -> str | None:
    """`NO_ROLE` in a project with a notebook file; nothing elsewhere, nor where that file cannot be read."""
    try:
        key = record.key_file((payload or {}).get("cwd"))
    except record.RecordFault:
        return None
    return _say(NO_ROLE, taken) if key else None


def on_start(payload, env, taken=0) -> str | None:
    home = _home(env)
    at_store, fault = _flag(home)
    source = (payload or {}).get("source") or "startup"

    def unopened(words):
        """`words`, and after a clear what it leaves standing: with no store to open, no line of it is kept."""
        if source == "clear":
            words = "%s. This clear could not be noted. %s" % (words.rstrip("."), CLEAR_LOST)
        return _say(words, taken)
    if not store_here(home):
        return fault and unopened(fault)
    session = _session(payload)
    if not session:
        return fault and _say(fault, taken)
    try:
        c = _open(home)
        try:
            epoch = core.current_epoch(c, session)
            owed = core.epoch_owed(c, session, home)
        finally:
            c.close()
        if owed:                                           # tried again just now and said by hook.py: no view of an
            return fault and _say(fault, taken)            # epoch that is over, and one note of the start is enough
        # the epochs open whatever the record is
        reason = "startup" if source == "startup" and not epoch else "clear" if source == "clear" else None
        if reason:
            try:
                core.open_epoch(_me(session), reason, home=home)
            except ERRORS as e:
                said = not_noted(e, None if _note_left(session, home) else reason)
                return _say("\n".join(t for t in (fault, said) if t), taken)
        if fault:
            return _say(fault, taken)
        if not at_store:
            return None
        if reason or not _holds_role(session, epoch, home):
            return _no_role(payload, taken)                # a fresh session, or a fresh epoch, holds no role yet
        if source == "startup":                            # a confined launch: the role was taken before the harness's
            return deliver(session, home, taken)           # start; delivered now, and only now
        if source == "compact":
            return _compact(session, epoch, home, taken)
        return None                                        # clear; resume, and any other source: as a prompt
    except ERRORS as e:
        return unopened(fault or "%s: %s" % (STORE_UNREACHABLE, e))     # of a clear: the store was not opened


def on_role(payload, call_rec, env, taken=0) -> str | None:
    if (call_rec or {}).get("agent_id"):
        return None                                        # a helper's role act is refused upstream
    home = _home(env)
    session = _session(payload, call_rec)
    if not session:
        return None
    at_store, fault = _flag(home)
    if fault or not at_store:
        return fault and _say(fault, taken)                # at `files` the role is taken and no view goes out
    try:
        c = _open(home)
        try:
            epoch = core.current_epoch(c, session)
            role = _role(c, session, epoch)
        finally:
            c.close()
        if role is None:
            return _say("%s: no role recorded for epoch %s" % (VIEW_NOT_LOADED, epoch), taken)
        return deliver(session, home, taken)
    except ERRORS as e:
        return _say("%s: %s" % (STORE_UNREACHABLE, e), taken)


# ---------------------------------------------------------------- B4: the prompt (RELEVANCE §3, first step)

def _sha(text) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _question(conn, session):
    """(sha, text) of the question this session last put (its last draft-question turn), until an answer turn of the
    same question closes it; else None."""
    r = conn.execute("SELECT t.question_sha, x.body FROM turn t LEFT JOIN turn_text x ON x.sha=t.output_sha"
                     " WHERE t.kind='draft-question' AND t.session=? ORDER BY coalesce(t.seq, 0) DESC, t.rowid DESC"
                     " LIMIT 1", (session,)).fetchone()
    if not r or not r[1] or conn.execute("SELECT 1 FROM turn WHERE kind='answer' AND question_sha=? LIMIT 1",
                                         (r[0],)).fetchone():
        return None
    return r[0], r[1].strip()


def subject_words(question, prompt):
    """RELEVANCE §1: the open question with the prompt; else the one there is; None with neither. In memory only: it
    ranks C and is never stored."""
    return "\n".join(t for t in (question and question[1], (prompt or "").strip()) if t) or None


def subject_key(conn, question, words) -> str:
    """What `subject.text` keeps of the subject: ids (the open question's, and of each node named) and the matched
    keywords: words the user's own nodes already hold, in at most half of them, the WORDS_MAX rarest, in order of the
    alphabet, STOP's left out. A word the graph does not hold is never kept. '' when nothing matches."""
    ids = ["q:" + question[0][:12]] if question else []
    for word in sorted({w.strip(".-") for w in re.findall(r"[\w.-]+", words)}):
        if conn.execute("SELECT 1 FROM node WHERE id=? AND side IN ('user', 'tradition') LIMIT 1", (word,)).fetchone():
            ids.append(word)
    df = Counter()
    rids = view._user_rids(conn, "all")
    for rid in rids:
        df.update(set(rank.tokens(rank.node_text(conn, rid))))
    hit = [w for w in set(rank.tokens(words)) if len(w) > 2 and w not in STOP
           and 0 < df[w] <= max(1, len(rids) // 2)]
    return " ".join(["[%s]" % i for i in ids] + sorted(sorted(hit, key=lambda w: (df[w], w))[:WORDS_MAX]))


def _open_subject(conn, session):
    return conn.execute("SELECT rid, text FROM subject WHERE session=? AND closed IS NULL AND text<>'unknown'"
                        " ORDER BY rid DESC LIMIT 1", (session,)).fetchone()


def _subject_moves(conn, session, key) -> bool:
    """Whether the open subject is another than `key` (None: no subject at all, nothing moves)."""
    o = _open_subject(conn, session)
    return key is not None and (o[1] if o else "") != key


def _node(conn, rid):
    return conn.execute("SELECT id, side, seq, state FROM node WHERE rid=?", (rid,)).fetchone()


def _held_map(rows):
    """key -> (part, seq) of its newest copy, from (part, key, seq); the keys that name nothing left out."""
    out = {}
    for part, k, s in rows:
        if not ledger.own_key(k) and (k not in out or (s or 0) >= out[k][1]):
            out[k] = (part, s or 0)
    return out


def _deltas(conn, session, epoch, vkind, base, held, waiting, words, seq, a) -> list:
    """What the conversation does not hold and no waiting base part carries: [(keys, text, name)], in the order sent:
    A's lines, the names and leads that changed, C. `name`: a lead's, said when it does not fit; else None."""
    if vkind != "user":
        return []
    texts = {r["part"]: r.get("text") or "" for r in base}
    for part in {p for p, _ in held.values()} - set(texts):
        row = conn.execute("SELECT text FROM view WHERE session=? AND epoch=? AND kind=? AND part=?",
                           (session, epoch, vkind, part)).fetchone()
        texts[part] = row[0] if row and row[0] else ""
    lines_of = {p: set(t.splitlines()) for p, t in texts.items()}
    out = []
    if a:                                                  # part A to the sitting only (JUDGE S0-3 R9)
        # a key said closed since its newest copy: that copy counts for nothing, so the line is sent again if it comes back.
        # At one seq the close is the later: a prompt's own write moves the seq on, and a line of the journal's or the
        # clock's goes with no write at all
        shut = {k for k, (_p, s) in held.items() if ("x:" + k) in held and held["x:" + k][1] >= s}
        items = [(it["key"], it["text"][:ITEM_MAX]) for it in view.a_items(conn)]
        for k, text in items:
            h = held.get(k)                                # R2: a text of several lines, line by line
            if h is None and k in waiting:
                continue
            if h is None or k in shut or not all(ln in lines_of.get(h[0], ()) for ln in text.splitlines()):
                out.append(([k], text, None))
        now = {k for k, _ in items}                        # R3: a held A row no longer open is said closed,
        for k in sorted(held):                             # once per copy held (a re-sent view says it again)
            if k.startswith(("n:", "l:", "x:", "w:", "conventions:")) or k in now or k in shut:
                continue
            out.append((["x:" + k], f"[{k}] closed", None))
    built = max((r["seq"] or 0 for r in base), default=0)
    for r in view._user_rids(conn, "all"):                 # R3: a user node written after the view was built, its name
        k = f"n:{r}"                                       # never sent; an older one not held is folded in B
        n = _node(conn, r)
        if k not in held and k not in waiting and (n[2] or 0) > built:
            out.append(([k], view.render_name(conn, r, 0), None))
    for k, (_part, hseq) in sorted(held.items()):
        if not k.startswith(("n:", "l:")):
            continue
        n = _node(conn, int(k[2:]))
        if n is None or (n[1] == "tradition" and k.startswith("n:")) or (n[2] or 0) <= hseq:
            continue
        body = f"[{n[0]}] replaces the copy of seq {hseq}"
        if n[3] == "withdrawn":
            body += ": withdrawn"
        else:
            body += "\n" + (view.render_name if k.startswith("n:") else lambda c, r, _: view.render_lead(c, r))(
                conn, int(k[2:]), 0)
        out.append(([k], body, n[0]))
    if words and not any(k.startswith("l:") for k in held):
        for p in view.build_view(conn, "user", "all", subject=words, seq=seq, a=False):
            if p["part"] == "C-001" and p["keys"]:
                out.append((list(p["keys"]), p["text"],
                            " ".join((_node(conn, int(k[2:])) or [k])[0] for k in p["keys"])))
    return out


def _fit(deltas, room):
    """(those that fit in `room`, in order; the notice of the rest, or None). A lead left out is named, the rest
    counted; none of it is held, so it comes again at the next prompt."""
    if sum(len(t) + 1 for _, t, _ in deltas) <= room:
        return deltas, None
    room -= NOTICE_MAX + 2
    took, left = [], []
    for d in deltas:
        if len(d[1]) + 1 <= room:
            room -= len(d[1]) + 1
            took.append(d)
        else:
            left.append(d)
    names = list(dict.fromkeys(" ".join(nm for _, _, nm in left if nm).split()))
    lines = sum(1 for _, _, nm in left if not nm)
    said = []
    if lines:
        said.append("no room now, at the next prompt: %d lines" % lines)
    if names:
        head, n = "no room now, named only (principal show ID):", 0
        size = len("; ".join(said + [head]))
        while n < len(names) and size + 1 + len(names[n]) <= NOTICE_MAX - 20:
            size += 1 + len(names[n])
            n += 1
        said.append(" ".join([head] + names[:n] + (["and %d more" % (len(names) - n)] if n < len(names) else [])))
    return took, "; ".join(said)


def _prompt_write(session, epoch, vkind, role_kind, subject, reset, base, part, ptext, pkeys, shown, seq, home):
    """The prompt's one `delivery` write. Returns None, or why it was not written."""
    def apply(t):
        if reset:
            _reset(t, session, epoch)
        _seed(t, session, epoch, base)
        if _subject_moves(t.c, session, subject):
            o, at = _open_subject(t.c, session), core.now()
            if o is not None:
                t.put("subject", {"rid": o[0]}, {"closed": at})
            if subject:                                    # nothing matched: acts fall to the session's `unknown`
                rid = t.c.execute("SELECT coalesce(max(rid), 0) + 1 FROM subject").fetchone()[0]
                t.put("subject", {"rid": rid}, {"session": session, "text": subject, "opened": at})
        if part is not None:
            key = {"session": session, "epoch": epoch, "kind": vkind, "part": part}
            if t.row("view", key) is not None:
                raise core.Refused(f"part {part} is already stored")
            t.put("view", key, {"seq": seq, "text": ptext, "sha256": _sha(ptext)})
            _seed(t, session, epoch, [(part, k, seq) for k in pkeys])
        if shown:
            subj = core._log_subject(t, session)
            for rid in shown:
                side = t.c.execute("SELECT side FROM node WHERE rid=?", (rid,)).fetchone()
                t.c.execute("INSERT OR IGNORE INTO log(subject, node, act, actor, side, seal, seq)"
                            " VALUES(?,?,'shown',?,?,'',?)", (subj, rid, role_kind, side and side[0], t.seq))

    try:
        _attempt(session, role_kind, home, apply, delivery=part or ("base" if base else "subject"), epoch=epoch,
                 seq=seq, whole=reset)
        return None
    except ERRORS as e:
        return str(e)


def _check_rows(conn, session, epoch, vkind, lrows) -> list:
    """What the ledger says was sent, as the transcript must show it: each part's stamp, and its pieces."""
    stored = {r["part"]: r for r in view.stored_view(conn, session, epoch, vkind)}
    keys: dict = {}
    for r in lrows:
        keys.setdefault(r["part"], []).append(r["key"])
    return [{"part": p, "seq": stored[p]["seq"] if p in stored else -1,
             "sha256": stored[p]["sha256"] if p in stored else "", "pieces": ledger.pieces_of(ks)}
            for p, ks in sorted(keys.items())]


def on_prompt(payload, env, taken=0) -> str | None:
    payload = payload or {}
    if payload.get("agent_id"):
        return None                                        # a helper's prompt moves nothing
    home = _home(env)
    at_store, fault = _flag(home)
    if fault or not at_store or not store_here(home):
        return fault and _say(fault, taken)
    session = _session(payload)
    if not session:
        return None
    out = _Out(taken)
    try:
        c = _open(home)
    except ERRORS as e:
        return _say("%s: %s" % (STORE_UNREACHABLE, e), taken)
    try:
        epoch = core.current_epoch(c, session)
        if core.epoch_owed(c, session, home):
            return None                                    # said by hook.py; the epoch that stands is over
        role_kind = _role(c, session, epoch) if epoch else None
        vkind = view.ROLE_VIEW.get(role_kind) if role_kind else None
        if vkind is None:
            return None
        base = base_rows(c, session, epoch, vkind)
        if not base:
            return _say(_not_loaded(role_kind, epoch), taken)
        question = _question(c, session)
        words = subject_words(question, payload.get("prompt"))
        subject = subject_key(c, question, words) if words else None
        units = _units(base)
        lrows = ledger.rows(c, session, epoch)
        got = ledger.check_transcript(payload.get("transcript_path"), _check_rows(c, session, epoch, vkind, lrows))
        # An unread transcript speaks against no part: the parts not sent yet go first, or none but the first ever would.
        whole = not lrows or (not got["ok"] and not (got["unread"] and _unsent(units, lrows)))
        if whole:
            lrows = []
        pend = _unsent(units, lrows)
        sent = _send_base(out, pend)
        rows = _rows_of(sent)
        if whole:
            out.line("view sent whole%s: %s" % (", in turn" if len(sent) < len(pend) else "",
                                                got["why"] or "the ledger holds no part of it"))
        held = _held_map([(r["part"], r["key"], r["seq"]) for r in lrows] + rows)
        waiting = {k for u in pend[len(sent):] for k in next(r["keys"] for r in base if r["part"] == u["part"])}
        seq = c.execute("SELECT coalesce(max(seq), 0) FROM txn").fetchone()[0]
        deltas = _deltas(c, session, epoch, vkind, base, held, waiting, words, seq, role_kind == "sitting")
        part = "P%d" % seq
        pst = {"part": part, "seq": seq, "sha256": "0" * 8, "items": 99999}
        took, notice = _fit(deltas, out.left() - 1 - len(stamp(pst) + _items(pst)))
        if notice:
            out.line(notice)
        ptext, pkeys = "\n".join(t for _, t, _ in took), [k for ks, _, _ in took for k in ks]
        if took:
            pst = {**pst, "sha256": _sha(ptext), "items": len(pkeys)}
            out.add(ptext + "\n" + stamp(pst) + _items(pst))
        moves = _subject_moves(c, session, subject)
    except sqlite3.Error as e:
        return _say("%s: %s" % (STORE_UNREACHABLE, e), taken)
    finally:
        c.close()
    if rows or took or moves:
        shown = sorted({int(k[2:]) for k in pkeys + [k for _, k, _ in rows] if k.startswith(("n:", "l:"))})
        why = _prompt_write(session, epoch, vkind, role_kind, subject, whole, rows, part if took else None, ptext,
                            pkeys, shown, seq, home)
        if why is not None:
            out.line(_unwritten(why))
    return out.text()
