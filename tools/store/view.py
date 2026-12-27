"""Views and the role act (PRIMING §1, §2, §3; RELEVANCE §1, §3; DESIGN §4).

build_view (B4, wave 3):
- user (sitting, anticipate, dictate): sides user and tradition only (PRIMING §2): A the owed items and reports
  (never cut, never ranked), B the names of the user's nodes in their tree with the traditions' bare ids, C the leads
  ranked by the subject (rank.rank_leads) when one is given. No AI node, AI rid, AI count, attenuation or guard.
- ai: side ai nodes by rid and parent rid only (wave 1's safe subset), ranked by the subject when one is given.
- both: the two.
Each part stays under PART_MAX characters (RELEVANCE §3); each carries the ledger keys of what it names."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone

from . import core, journal, owing, paths, rank, roles
from hypo import board as hboard, record  # tools/ is on the path of every caller (cli.py, the hooks, the tests)
from .roles import Actor, Refused

PART_MAX = 10000
C_MAX = 8000
C_FLOOR = 4000
B_FOLD = 18000
LEAD_CHARS = 300
A_LINE = 150
FOLD_LEVEL = 3                 # roots are level 0; a branch below level 3 folds to `+n below` when B passes B_FOLD
# The S kinds a role act may take (PRIMING §1: an S kind by `principal role KIND`; a helper's from its agent file),
# and the view each stores: None stores the role only (delivered "on asking", or no graph).
ROLE_VIEW = {"sitting": "user", "anticipate": "user", "dictate": "user", "ai-work": "ai",
             "consult": None, "bootstrap": None, "interview": None}
A_READERS = ("sitting", "principal")      # part A (held questions whole, AI rids) goes to these only (R9)
OWED_KINDS = ("requirement", "correction", "failed", "job")
PAGE_LATE_S = 120              # a projection not acked this long: the page is behind (DESIGN §7)
BACKUP_LATE_S = 36 * 3600      # the newest backup older than this is said
_SENT_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _scope(scope):
    return None if scope in (None, "", "all") else scope


def _fold(text) -> str:
    return " ".join(str(text or "").split())


def _cut(text, n) -> str:
    return text if len(text) <= n else text[:n - 1] + "\u2026"


def _live(alias="n"):
    return f"({alias}.state IS NULL OR {alias}.state <> 'withdrawn')"


def _seq(conn) -> int:
    return conn.execute("SELECT coalesce(max(seq), 0) FROM txn").fetchone()[0]


def _user_rids(conn, scope) -> list:
    """Core nodes of the user's side (PRIMING §2): side 'user', not withdrawn, in scope; by rid."""
    p = _scope(scope)
    q = "SELECT rid FROM node n WHERE n.side='user' AND " + _live()
    args = []
    if p is not None:
        q += " AND n.project IS ?"
        args.append(p)
    return [r[0] for r in conn.execute(q + " ORDER BY rid", args)]


def _nid(conn, rid) -> str:
    r = conn.execute("SELECT id FROM node WHERE rid=?", (rid,)).fetchone()
    return r[0] if r else str(rid)


def _first_thesis(conn, rid, said=None):
    """`said`: given by upacket.py alone, what a packet says of a node (its theses, filtered and cut)."""
    if said is not None:
        return next(iter(said(conn, rid)), None)
    return conn.execute("SELECT title, text, voice FROM thesis WHERE node=? ORDER BY ord LIMIT 1", (rid,)).fetchone()


def _voice(th) -> str:
    return (th[2] if th and th[2] else "unmarked")


def _raisers(conn, rid) -> list:
    """Rids of the user nodes with a term edge to `rid` (its raisers), by rid."""
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT e.src FROM edge e JOIN node s ON s.rid=e.src WHERE e.dst=? AND e.kind='term'"
        " AND s.side='user' AND " + _live("s") + " ORDER BY e.src", (rid,))]


def _traditions_of(conn, rid) -> list:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT d.id FROM edge e JOIN node d ON d.rid=e.dst WHERE e.src=? AND e.kind='tradition'"
        " AND d.side='tradition' AND " + _live("d") + " ORDER BY d.id", (rid,))]


# ---------------------------------------------------------------- part A: owed, never cut, never ranked

def _report_body(text):
    try:
        b = json.loads(text or "{}")
    except ValueError:
        return {}
    return b if isinstance(b, dict) else {}


# The report kinds a line names (triage's and PRIMING §2's); any other kind is printed as the bare word `report`
# (JUDGE S0-3 B2: a body's `kind` is a writer's free text).
REPORT_KINDS = ("held", "sample", "recheck", "noquestion", "structure", "divergence", "attenuation", "prior-miss",
                "case", "late")
QUESTION_KINDS = ("held", "sample")
RIDS_MAX = 20                  # as many as a report may carry (core.py `_op_owed`)


def _store_question(conn, oid, body, kind):
    """The question of a held or sampled report, only when the store wrote the row (JUDGE S0-3 B2): its id is
    report-KIND-<sha12>, sha256 of the question is its question_sha, and a verdict of that sha stands. Else None."""
    q, sha = body.get("question"), body.get("question_sha")
    if kind not in QUESTION_KINDS or conn is None or not isinstance(q, str) or not isinstance(sha, str):
        return None
    if oid != f"report-{kind}-{sha[:12]}" or hashlib.sha256(q.encode("utf-8")).hexdigest() != sha:
        return None
    if conn.execute("SELECT 1 FROM verdict WHERE question_sha=?", (sha,)).fetchone() is None:
        return None
    return q


def _whole(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _numbers(body) -> str:
    """What a report says in numbers beside its `rid`: `rids` and the count `n`. No number is ever cut in two, which
    would name another row: past RIDS_MAX the rest are counted."""
    rids = body.get("rids")
    rids = [r for r in rids if _whole(r) and abs(r) < 1 << 63] if isinstance(rids, list) else []
    out = ""
    if rids:
        out += " rids " + ", ".join(map(str, rids[:RIDS_MAX]))
        if len(rids) > RIDS_MAX:
            out += f" and {len(rids) - RIDS_MAX} more"
    n = body.get("n")
    if _whole(n) and abs(n) < 1 << 63:
        out += f" count {n}"
    return out


def _report_line(oid, body, more=0, conn=None) -> str:
    """A report names its id, its kind (from REPORT_KINDS only), an AI rid when it carries one, and its `rids` and
    count, which may pass A_LINE and are never cut; never AI text. A
    held or sampled report the store wrote carries its question whole and its class (P5 F2, PRIMING §2): the
    other line past A_LINE."""
    from .triage import CLASSES
    kind = body.get("kind")
    kind = kind if kind in REPORT_KINDS else None
    head = f"[{oid}] report" + (f" {kind}" if kind else "")
    rid = body.get("rid")
    if isinstance(rid, int) and not isinstance(rid, bool):
        head += f" rid {rid}"
    question = _store_question(conn, oid, body, kind)
    if question is not None:
        cls = body.get("class") if body.get("class") in CLASSES else "none"
        line = f"{head} class {cls}: {_fold(question)}"
        if more:
            line += f" and {more} more {kind} in this batch"
        return line
    return _cut(head, A_LINE) + _numbers(body)


def _home_of(conn) -> str:
    """The home whose store `conn` reads: the environment's where the file is its store, else by the file."""
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    if os.path.realpath(paths.db()) == os.path.realpath(path):
        return paths.home()
    return os.path.dirname(os.path.dirname(path))


def _epoch_s(at):
    """An ISO time in seconds (its fraction dropped: an ack may carry none); None where it is no time."""
    try:
        d = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return None
    return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())


def _failed_items(conn, home) -> list:
    """The journal's writes that did not land, from where they stand (R10): failed, or left open or unconfirmed by a
    process now gone and not found in the store. The cause is never printed (a refusal's words may be any text). A
    stale or refused line is the hook's to say, at every start and prompt."""
    try:
        rows = journal.lines(open_only=True, home=home)
    except OSError:
        return [("journal:unreadable", "failed: the journal cannot be read")]
    out = []
    for r in sorted(rows, key=lambda r: str(r.get("at") or "")):
        aid, st = r.get("id"), r.get("state")
        if not aid or st not in ("failed", "open", "unconfirmed"):
            continue
        if st != "failed" and (journal.alive(r) or conn.execute("SELECT 1 FROM txn WHERE client_id=?", (aid,)
                                                                 ).fetchone()):
            continue
        out.append((aid, f"failed: a write of {r.get('at')} did not land; principal failed --all"))
    return out


def _job_items(conn) -> list:
    """The open jobs, from the board's own rows (R10)."""
    marks = ",".join("?" * len(hboard.OPEN))
    return [(jid, f"job: {_fold(kind)} {state}, board {_fold(sitting)}") for jid, kind, state, sitting in conn.execute(
        f"SELECT id, kind, state, sitting FROM job WHERE state IN ({marks}) ORDER BY sitting, id", hboard.OPEN)]


def _first_unacked(conn, waits) -> dict:
    """{name: the time of its first projection after its last ack}, of `waits`, {name: (its time now, its ack in
    seconds or None)}: from the `change` rows, newest first, back to the ack or to where the row was made. Only the
    projection's own writes are looked at (txn kind `project`), so the whole log is not read at each prompt."""
    first, left = {n: at for n, (at, _) in waits.items()}, set(waits)
    if not left:
        return first
    for key, op, new in conn.execute(
            "SELECT c.key, c.op, c.new FROM txn t CROSS JOIN change c ON c.seq=t.seq"
            " WHERE t.kind='project' AND c.tbl='projection' ORDER BY t.seq DESC, c.n DESC"):
        name = json.loads(key)["name"]
        if name not in left:
            continue
        at = json.loads(new).get("at") if new else None
        made, got = _epoch_s(at), waits[name][1]
        if made is not None and (got is None or got < made):
            first[name] = at
        if op != "upd" or (made is not None and got is not None and made <= got):
            left.discard(name)
            if not left:
                break
    return first


def _page_items(conn, now_s) -> list:
    """One line where a projection has stood PAGE_LATE_S with no ack at or after it, counted from the first one made
    after the last ack: a page projected again and again is behind since that one."""
    late, waits = [], {}
    for name, at, acked in conn.execute("SELECT name, at, acked_at FROM projection"):
        made, got = _epoch_s(at), _epoch_s(acked)
        if made is None:
            late.append((name, at))
        elif got is None or got < made:
            waits[name] = (at, got)
    for name, at in _first_unacked(conn, waits).items():
        if now_s - _epoch_s(at) > PAGE_LATE_S:
            late.append((name, at))
    if not late:
        return []
    late.sort(key=lambda r: (str(r[1] or ""), r[0]))
    return [("page:behind", f"{len(late)} projected and not acked, the first {late[0][0]} at {late[0][1]}")]


def _backup_items(conn, home, now_s) -> list:
    """One line where the newest backup is older than BACKUP_LATE_S, or where a store that old has none. The time is
    absolute, so that the line does not change from prompt to prompt."""
    names = core._backups(home)
    try:
        made = os.path.getmtime(names[-1]) if names else None
    except OSError:
        made = None
    if made is not None:
        if now_s - made <= BACKUP_LATE_S:
            return []
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(made))
        return [("backup:late", f"the newest backup is of {at}, over 36 h old")]
    first = conn.execute("SELECT min(at) FROM txn").fetchone()[0]
    born = _epoch_s(first)
    if born is None or now_s - born <= BACKUP_LATE_S:
        return []
    return [("backup:late", f"no backup stands; the store's first write is of {first}")]


def _owing_items(conn) -> list:
    """What the rows themselves say is owing (owing.py), each a count alone, with no id and no word of any row, and
    absent at 0. A seal that a case names is counted with its case."""
    return [(key, f"{words}: {n}") for key, words, n in (
        ("owing:intents", "intents left open", len(owing.intents(conn))),
        ("owing:cases", "cases owing a grade", len(owing.cases(conn))),
        ("owing:seals", "seals with no case", sum(1 for s in owing.seals(conn) if s["case"] is None)),
        ("owing:anchors", "anchors not judged", len(owing.anchors(conn)))) if n]


def a_items(conn, reader="principal") -> list:
    """[{key, text}]: the conventions, then each open owed row as one line (requirement, correction, failed, job; the
    journal's failed writes and the board's open jobs with their kind, no owed row written for them), then the page
    behind and the backup's age, then the counts of what is owing, then the reports; the held reports
    of one session as one batch line, the oldest whole. `reader` is where a later access scheme checks (today the
    principal reads all)."""
    out = []
    conv = conn.execute("SELECT body FROM doc WHERE kind='conventions' AND id='sitting' ORDER BY owner LIMIT 1"
                        ).fetchone()
    if conv is not None and conv[0]:
        b = _report_body(conv[0])
        text = b.get("text") if b else None
        out.append({"key": "conventions:sitting",
                    "text": "conventions: " + str(text if isinstance(text, str) else conv[0]).strip()
                    .replace("\n", "\n  ")})                    # R2: continuation lines indented, never keys
    else:
        out.append({"key": "conventions:none", "text": "conventions: none"})
    rows = conn.execute("SELECT id, kind, text, opened FROM owed WHERE closed IS NULL"
                        " ORDER BY coalesce(opened, ''), id").fetchall()
    home, now_s = _home_of(conn), time.time()
    standing = {"failed": _failed_items(conn, home), "job": _job_items(conn)}
    owed = {r[0] for r in rows}
    for kind in OWED_KINDS:
        for oid, k, text, _ in rows:
            if k == kind:
                out.append({"key": oid, "text": _cut(f"[{oid}] {k}: {_fold(text)}", A_LINE)})
        for key, text in standing.get(kind, ()):
            if key not in owed:
                out.append({"key": key, "text": _cut(f"[{key}] {text}", A_LINE)})
    for key, text in _page_items(conn, now_s) + _backup_items(conn, home, now_s) + _owing_items(conn):
        out.append({"key": key, "text": _cut(f"[{key}] {text}", A_LINE)})
    held: dict = {}
    for oid, k, text, _ in rows:
        if k != "report":
            continue
        body = _report_body(text)
        if body.get("kind") == "held":
            held.setdefault(str(body.get("session") or ""), []).append((oid, body))
        else:
            out.append({"key": oid, "text": _report_line(oid, body, conn=conn)})
    for session in sorted(held):
        batch = held[session]                                   # already oldest first
        oid, body = batch[0]
        out.append({"key": oid, "text": _report_line(oid, body, more=len(batch) - 1, conn=conn)})
    return out


# ---------------------------------------------------------------- part B: names, never ranked

def render_name(conn, rid, depth, said=None) -> str:
    """`[id] headline (open n, pending n, traditions n) voice V`, indented two spaces per level."""
    nid = _nid(conn, rid)
    th = _first_thesis(conn, rid, said)
    headline = _fold(th[0]) if th and _fold(th[0]) else _fold(
        (conn.execute("SELECT question FROM node WHERE rid=?", (rid,)).fetchone() or [""])[0])
    n_work = conn.execute("SELECT count(*) FROM item WHERE node=? AND kind='work'", (rid,)).fetchone()[0]
    n_note = conn.execute("SELECT count(*) FROM item WHERE node=? AND kind='note'", (rid,)).fetchone()[0]
    n_trad = conn.execute("SELECT count(*) FROM edge WHERE src=? AND kind='tradition'", (rid,)).fetchone()[0]
    return (f"{'  ' * depth}[{nid}] {headline} (open {n_work}, pending {n_note}, traditions {n_trad})"
            f" voice {_voice(th)}")


def _tree(conn, rids):
    """(roots, children): each node under its lowest-rid raiser in `rids`; `see` holds (raiser, child) for the
    other raisers."""
    own = set(rids)
    children: dict = {r: [] for r in rids}
    see: dict = {r: [] for r in rids}
    roots = []
    for r in rids:
        ups = [u for u in _raisers(conn, r) if u in own and u != r]
        if not ups:
            roots.append(r)
            continue
        children[ups[0]].append(r)
        for u in ups[1:]:
            see[u].append(r)
    return roots, children, see


def _b_lines(conn, scope, fold, said=None):
    """[(key|None, line)] of part B in tree order; with `fold`, nodes below FOLD_LEVEL become `+n below`."""
    rids = _user_rids(conn, scope)
    roots, children, see = _tree(conn, rids)
    out, placed = [], set()

    def count(r):
        n = 0
        for c in children[r]:
            if c not in placed:
                placed.add(c)                    # folded: counted here, never shown again
                n += 1 + count(c)
        return n

    def walk(r, depth):
        if r in placed:
            return
        placed.add(r)
        out.append((f"n:{r}", render_name(conn, r, depth, said)))
        if fold and depth == FOLD_LEVEL:
            n = count(r)
            if n:
                out.append((None, f"{'  ' * (depth + 1)}+{n} below"))
            return
        for c in children[r]:
            walk(c, depth + 1)
        for c in see[r]:
            out.append((None, f"{'  ' * (depth + 1)}[{_nid(conn, c)}] see above"))

    for r in roots:
        walk(r, 0)
    for r in rids:                       # a cycle with no root: shown from its lowest rid
        if r not in placed:
            walk(r, 0)
    trads = conn.execute("SELECT rid, id FROM node n WHERE n.side='tradition' AND " + _live() + " ORDER BY id"
                         ).fetchall()
    if trads:
        out.append(([f"n:{r}" for r, _ in trads], "traditions: " + " ".join(i for _, i in trads)))
    else:
        out.append((None, "traditions: none"))
    return out


# ---------------------------------------------------------------- part C: leads, ranked

def _lead_text(text) -> str:
    t = _fold(text)
    if len(t) <= LEAD_CHARS:
        return t
    head = t[:LEAD_CHARS]
    ends = [m.end() for m in _SENT_END.finditer(head)]
    if ends:
        return head[:ends[-1]]
    return t[:LEAD_CHARS - 1] + "\u2026"


def render_lead(conn, rid, said=None) -> str:
    """`[id] question` with its voice; the first thesis's text cut at the last sentence end before LEAD_CHARS;
    `up:` the raiser ids, `trad:` the tradition ids."""
    nid = _nid(conn, rid)
    q = _fold((conn.execute("SELECT question FROM node WHERE rid=?", (rid,)).fetchone() or [""])[0])
    th = _first_thesis(conn, rid, said)
    lines = [f"[{nid}] {q} voice {_voice(th)}"]
    if th and _fold(th[1]):
        lines.append("  " + _lead_text(th[1]))
    ups = [_nid(conn, u) for u in _raisers(conn, rid)]
    trad = _traditions_of(conn, rid)
    lines.append(f"  up: {' '.join(ups) or '-'} trad: {' '.join(trad) or '-'}")
    return "\n".join(lines)


def _c_part(conn, scope, subject, seq, said=None):
    rids = _user_rids(conn, scope)
    order = rank.rank_leads(conn, ("user",), subject, rids=rids)
    head = f"[view C seq {seq}] leads ranked by the subject"
    text, keys = head, []
    for rid in order:
        lead = render_lead(conn, rid) if said is None else render_lead(conn, rid, said)
        if len(text) + 1 + len(lead) <= C_MAX:
            text += "\n" + lead
            keys.append(f"l:{rid}")
        elif len(text) >= C_FLOOR:
            break
    return {"part": "C-001", "text": text, "keys": keys}


# ---------------------------------------------------------------- packing

def _pack(prefix, items, first=None, more=None):
    """[(keys, line)] into parts under PART_MAX; `first(i, n)` heads part i of n (a stamp), when given."""
    room = PART_MAX - 1 - 200                     # a stamp line's room
    groups, cur, size = [], [], 0
    for keys, line in items:
        line = line[:room]
        if cur and size + len(line) + 1 > room:
            groups.append(cur)
            cur, size = [], 0
        cur.append((keys, line))
        size += len(line) + 1
    if cur or first:
        groups.append(cur)
    parts = []
    for i, g in enumerate(groups):
        lines = [first(i, len(groups))] if first else []
        ks = []
        for keys, line in g:
            lines.append(line)
            if isinstance(keys, list):
                ks += keys
            elif keys:
                ks.append(keys)
        parts.append({"part": f"{prefix}-{i + 1:03d}", "text": "\n".join(lines), "keys": ks})
    return parts


def _parts(prefix, lines):
    """Wave 1's packing of plain lines (kept for its callers): [{part, text, keys: []}]."""
    return _pack(prefix, [(None, ln) for ln in lines])


def _user_parts(conn, scope, subject, seq, at, a=True):
    def stamp(i, n):
        if i:
            return f"[view A seq {seq} at {at}] continued from A-{i:03d}"
        s = f"[view A seq {seq} at {at}]"
        if n > 1:
            s += f" A continues in A-002 to A-{n:03d}"
        if subject is None:
            s += " C at the first prompt"
        return s

    parts = _pack("A", [(x["key"], x["text"]) for x in a_items(conn)], first=stamp) if a else []
    b = _b_lines(conn, scope, fold=False)
    if sum(len(ln) + 1 for _, ln in b) > B_FOLD:
        b = _b_lines(conn, scope, fold=True)
    parts += _pack("B", b)
    if subject is not None:
        parts.append(_c_part(conn, scope, subject, seq))
    return parts


def _ai_parts(conn, scope, subject):
    p = _scope(scope)
    q = ("SELECT n.rid, (SELECT min(e.src) FROM edge e JOIN node s ON s.rid=e.src"
         " WHERE e.dst=n.rid AND e.kind='term' AND s.side='ai') FROM node n WHERE n.side='ai'"
         " AND (n.state IS NULL OR n.state <> 'withdrawn')")
    args = []
    if p is not None:
        q += " AND n.project IS ?"
        args.append(p)
    rows = dict(conn.execute(q + " ORDER BY n.rid", args).fetchall())
    order = rank.rank_leads(conn, ("ai",), subject, rids=list(rows)) if subject is not None else list(rows)
    return _pack("ai", [(f"n:{rid}", f"rid {rid} parent {rows[rid] if rows[rid] is not None else '-'}")
                        for rid in order])


def build_view(conn, kind, scope, subject=None, reader="principal", seq=None, at=None, a=True) -> list:
    """[{part, text, keys}], each text under PART_MAX. kind user: A-001.., B-001.., C-001 (with a subject only);
    ai: the rid list (ranked by the subject when one is given); both: the two. Reads no sealed text and no turn text;
    `seq` and `at` stamp the view (default: the store's last seq, now)."""
    if kind not in ("user", "ai", "both"):
        raise Refused(f"no view {kind!r}")
    seq = _seq(conn) if seq is None else seq
    at = core.now() if at is None else at
    parts = []
    if kind in ("user", "both"):
        parts += _user_parts(conn, scope, subject, seq, at, a=a)
    if kind in ("ai", "both"):
        parts += _ai_parts(conn, scope, subject)
    return parts


def _require_view(actor, kind):
    roles.require_read(actor, {"user": "user", "ai": "ai", "both": "both"}[kind])


def role_act(actor: Actor, kind, home=None) -> dict:
    """`principal role KIND`: one role per epoch; refused for a helper and an unknown kind. Where no epoch stands (a
    session begun before the hooks loaded) one is opened, in the same write. At `files` the role is stored and no
    part. A second act in the epoch is refused, but one of the same kind, at `store`, where the epoch holds no part:
    it stores them (a role taken before the flip)."""
    if actor is None or not actor.session or actor.session == "unknown":
        raise Refused("a role act needs a session from the gate's record of the call")
    if actor.agent_id:
        raise Refused("a helper's role comes from its agent file, never by role act")
    if kind not in ROLE_VIEW:
        raise Refused(f"no role kind {kind!r}")
    vkind = ROLE_VIEW[kind] if record.at_store(home) else None         # a RecordFault stops the act, nothing written
    me = Actor(kind=kind, session=actor.session, call=actor.call, agent_id=actor.agent_id, terminal=actor.terminal)
    got = {}

    def apply(t):
        epoch = core.current_epoch(t.c, actor.session)
        owed = core.epoch_owed(t.c, actor.session, home)      # a start or a clear the hook could not write down
        if not epoch or owed:
            epoch = core.next_epoch(t, actor.session, owed["own"].split(" ")[1] if owed else "startup")
        got["epoch"] = epoch
        key = {"session": actor.session, "epoch": epoch}
        had = t.row("session_role", key)
        taken = Refused(f"session {actor.session} already took a role in epoch {epoch}; a new role needs /clear")
        if had is None:
            t.put("session_role", key, {"kind": kind, "reader": "principal", "opened_seq": t.seq})
        elif had["kind"] != kind or vkind is None or t.c.execute(       # a prompt's own part (P..) is no base part
                "SELECT 1 FROM view WHERE session=? AND epoch=? AND part NOT LIKE 'P%'",
                (actor.session, epoch)).fetchone():
            raise taken
        parts = build_view(t.c, vkind, "all", seq=t.seq, a=(kind == "sitting")) if vkind else []   # R9
        if had is not None and not parts:
            raise taken
        for p in parts:
            t.put("view", {"session": actor.session, "epoch": epoch, "kind": vkind, "part": p["part"]},
                  {"seq": t.seq, "text": p["text"], "sha256": _sha(p["text"])})
        got["parts"] = [{"part": p["part"], "sha256": _sha(p["text"]), "chars": len(p["text"]), "keys": len(p["keys"])}
                        for p in parts]

    payload = json.dumps({"role": kind, "session": actor.session}).encode()
    ack = core.attempt("role", me, payload, apply, home=home)
    return {"session": actor.session, "epoch": got["epoch"], "kind": kind, "view_seq": ack["seq"],
            "parts": got.get("parts", [])}


def view_cmd(actor: Actor, kind, scope, out, home=None) -> dict:
    """`principal view user|ai|both SCOPE --out FILE`: the packet to a file; prints its path and sha256 only."""
    _require_view(actor, kind)
    c = core.open_store(home, "ro")
    try:
        parts = build_view(c, kind, scope, a=(actor.kind in A_READERS))       # JUDGE S0-3 R9
    finally:
        c.close()
    text = "\n".join(p["text"] for p in parts)
    data = (text + "\n" if text else "").encode("utf-8")
    path = os.path.abspath(out)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    return {"path": path, "sha256": hashlib.sha256(data).hexdigest()}


def stored_view(conn, session, epoch, kind=None) -> list:
    """The view rows a role act stored, for B3b's hook to deliver."""
    q = "SELECT session, epoch, seq, kind, part, text, sha256 FROM view WHERE session=? AND epoch=?"
    args = [session, epoch]
    if kind:
        q += " AND kind=?"
        args.append(kind)
    cur = conn.execute(q + " ORDER BY kind, part", args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]
