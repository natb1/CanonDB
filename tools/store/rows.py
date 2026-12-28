"""`principal rows TABLE [ID] [--line LINE] [--all]`: the store's own rows, read by a session (CODE-C-DESIGN §1).

**The writer rule comes first**, for every table, form and ID; a table's columns only narrow it. A row is shown only if
every kind that wrote it (`change` joined to `txn.actor`) reads no side the asker may not read. `writers` finds the
kinds, `shown` judges them, and every row printed, and every row a printed one draws on, goes through both. One not
shown is counted in `held`; asked for by its id it is refused in the words of an id that is not there. The widenings are
two: `proposal` for a kind that reads no AI side (`_proposals`), and `ai-root`, outside the rule whole: the number of each
live root of the AI's side and nothing else of it (`_ai_roots`). What an interview wrote is narrower: `HEARERS` alone.

Nothing is written: no journal line, no `opened` log. No seal's body, no `line.body` and no prior's question is in any
output."""
from __future__ import annotations

import json
import re

from . import admit, bound, core, owing, predicted, roles
from .roles import KINDS, SIDES, USER, Refused, StoreFail, Usage

OWNER = core.DEFAULT_OWNER
NO_ROW = "no such row for this kind"
NO_LINE = "no such line for this kind (the whole id)"
WITHHELD = "withheld"                              # the state of a seal the asker may not be shown
NO_WORD = "-"                                      # a word of a proposal that is on no list below

#: who may ask for which table
_TWO = frozenset({"sitting", "principal"})
_CASES = roles._CASES
_WHOLE = frozenset({"comparer", "reviewer", "bootstrap", "principal"})
WHO = {"page": _TWO, "doc": _TWO, "seal": _TWO, "case": _CASES, "intent": roles.COMMANDS["intend"],
       "proposal": _WHOLE | {"sitting", "dictate"}, "round": _CASES | {"interview"},
       "ai-root": _TWO}

#: the kinds of `doc` that are listed; another is counted and never named
DOCS = frozenset({"conventions", "progress", "reach", "smoke", "board", "inhand", "line-override", "line-rev"})

#: writers whose rows count as the user's side, whatever they read themselves
_AS_USER = frozenset({"import", "carry", "principal"})

#: who may be shown what an interview wrote: itself (its own session's lines alone, `_rounds`), the comparing run, the
#: terminal
HEARERS = frozenset({core.INTERVIEW, "dictate", "principal"})

#: a row's key within its table, the owner left out
_KEY = {"page_doc": ("name",), "doc": ("kind", "id"), "case": ("id",), "case_node": ("case", "node"), "seal": ("id",),
        "turn": ("id",), "prediction": ("id",), "intent": ("id",), "proposal": ("id",), "line_round": ("line", "id")}

#: what of a proposal is told to a kind that reads no AI side: its maker reads both, and any other word may be the AI's
OPS = frozenset({"move", "add above", "merge", "partition", "addition"})
STATES = frozenset({"open", "made", "refused", "undone", "withdrawn"})
#: STRUCTURE §2, in its order; its number alone is taken too
TRIGGERS = ("user's word", "check error", "pressure", "failed prediction", "half gives way", "written twice",
            "cited together")
_TRIGGERS = frozenset(TRIGGERS) | {str(n) for n in range(1, len(TRIGGERS) + 1)}


# ---------------------------------------------------------------- the writer rule

def writers(conn, *tables) -> dict:
    """{(table, *key): the kinds that wrote the row}, None among them for a writer with no kind. One read of `change`,
    which has no index by key, however many the tables. Of a `line_round` those alone who changed `body`: `state`
    mirrors a verdict and is moved by whoever ran it (bound.move_verdict), and `turn` names a turn of the store and holds
    no words (core.py `_round_fields`)."""
    out: dict = {}
    for tbl, key, kind in conn.execute(
            "SELECT DISTINCT c.tbl, c.key, t.actor FROM change c LEFT JOIN txn t ON t.seq=c.seq"
            f" WHERE c.tbl IN ({','.join('?' * len(tables))}) AND (c.tbl<>'line_round'"
            " OR json_extract(c.old, '$.body') IS NOT json_extract(c.new, '$.body'))", tables):
        k = json.loads(key)
        if not set(_KEY[tbl]) <= set(k):                 # its writer could not be told from the row: never passed over
            raise StoreFail(f"a change of {tbl} names no whole key; its rows cannot be judged")
        out.setdefault((tbl, *(k[c] for c in _KEY[tbl])), set()).add(kind)
    return out


def _sides(kind) -> frozenset:
    return USER if kind in _AS_USER else KINDS[kind]["read"] & SIDES


def shown(actor, kinds) -> bool:
    """Whether a row written by `kinds` may be shown to the actor. A row with no known writer is shown to nobody."""
    mine = KINDS[actor.kind]["read"]
    if kinds and core.INTERVIEW in kinds and actor.kind not in HEARERS:    # it reads no side, so its sides would pass for all
        return False
    return bool(kinds) and all(k in KINDS and _sides(k) <= mine for k in kinds)


def _user_side(actor) -> bool:
    return "ai" not in KINDS[actor.kind]["read"]


def _body(text):
    """A stored body read as JSON where it is an object or a list and loses nothing by it, else its text."""
    def pairs(p):
        if len(dict(p)) != len(p):
            raise ValueError
        return dict(p)
    try:
        got = json.loads(text, object_pairs_hook=pairs)
    except (TypeError, ValueError, RecursionError):
        return text
    return got if isinstance(got, (dict, list)) else text


# ---------------------------------------------------------------- the tables
# Each gives [(id, whether it is shown, make)] of its rows, `every` one or those of the default listing; make(whole)
# builds the row as listed, or whole.

def _pages(conn, actor, every, line):
    w = writers(conn, "page_doc")
    out = []
    for name, rev, seq, body in conn.execute(
            "SELECT name, rev, seq, body FROM page_doc WHERE owner=? ORDER BY name", (OWNER,)):
        r = {"name": name, "rev": rev, "seq": seq, "characters": len(body or "")}
        out.append((name, shown(actor, w.get(("page_doc", name))),
                    lambda whole, r=r, body=body: {**r, "body": _body(body)} if whole else r))
    return out


def _docs(conn, actor, every, line):
    w = writers(conn, "doc")
    out = []
    for kind, did, rev, seq, body in conn.execute(
            "SELECT kind, id, rev, seq, body FROM doc WHERE owner=? ORDER BY kind, id", (OWNER,)):
        r = {"kind": kind, "id": did, "rev": rev, "seq": seq}
        out.append((f"{kind}/{did}", kind in DOCS and shown(actor, w.get(("doc", kind, did))),
                    lambda whole, r=r, body=body: {**r, "body": _body(body)} if whole else r))
    return out


def _seal_rows(conn, actor, w) -> dict:
    """{seal: {id, drawer, sealed_at, state, turn, shown}}, oldest first. A seal's drawer and whether it was given up
    stand in its turn, so its turn's writers count with its own."""
    turns = owing._seal_turns(conn)
    out = {}
    for sid, at, opened in conn.execute(
            f"SELECT s.id, s.sealed_at, {owing._OPENED} FROM seal s ORDER BY s.sealed_at, s.rowid"):
        turn, drawer, given, _ = turns.get(sid, (None, None, False, False))
        out[sid] = {"id": sid, "drawer": drawer, "sealed_at": at, "turn": turn,
                    "state": "given up" if given else "opened" if opened else "sealed",
                    "shown": shown(actor, w.get(("seal", sid)))
                    and (turn is None or shown(actor, w.get(("turn", turn))))}
    return out


def _seals(conn, actor, every, line):
    w = writers(conn, "seal", "turn", "case")
    owed = None if every else {s["id"] for s in owing.seals(conn)}
    named: dict = {}                                     # as owing.seals: the open case that names it
    for cid, sid in conn.execute(
            """SELECT id, seal FROM "case" WHERE state='open' AND seal IS NOT NULL ORDER BY seq, id"""):
        named.setdefault(sid, cid)

    def make(whole, s):
        if whole and s["drawer"] not in owing.DRAWERS:
            return {k: s[k] for k in ("id", "drawer", "state")}
        cid = named.get(s["id"])
        r = {k: s[k] for k in ("id", "drawer", "sealed_at", "state")}
        r["case"] = cid if cid is None or shown(actor, w.get(("case", cid))) else WITHHELD
        if whole:
            q = conn.execute("SELECT question_sha FROM turn WHERE id=?", (s["turn"],)).fetchone()
            r["question"] = bound.get_text(conn, q[0]) if q else None
        return r
    return [(sid, s["shown"], lambda whole, s=s: make(whole, s))
            for sid, s in _seal_rows(conn, actor, w).items() if owed is None or sid in owed]


def _cases(conn, actor, every, line):
    w = writers(conn, "case", "case_node", "prediction", "seal", "turn")
    owed = None if every else {c["id"] for c in owing.cases(conn)}
    seals = _seal_rows(conn, actor, w)
    grades: dict = {}
    for pid, cid, target, sid, context, v, r in conn.execute(
            'SELECT id, "case", target, seal, context, verdict_ok, reason_ok FROM prediction WHERE owner=?'
            ' ORDER BY id', (OWNER,)):
        # how a prior or an AI draw did is not told to a kind that reads no AI side
        ok = shown(actor, w.get(("prediction", pid))) and (target == "user" or not _user_side(actor))
        grades.setdefault(cid, []).append(ok and {
            "seal": sid, "target": target, "grade": predicted._grade(v, r, predicted._context(context)) or None})

    def make(whole, c):
        s, got = seals.get(c["seal"]), grades.get(c["id"], [])
        r = {k: c[k] for k in ("id", "source", "state", "seq", "seal")}
        r["seal_state"] = s and (s["state"] if s["shown"] else WITHHELD)
        r["grades"] = [g for g in got if g]
        if len(r["grades"]) < len(got):
            r["grades_held"] = len(got) - len(r["grades"])
        if whole:
            r.update({k: c[k] for k in ("situation", "verdict", "reason", "voice", "said_at")}, nodes=[])
            nodes = conn.execute('SELECT n.id, n.side, n.rid, j.thesis FROM case_node j JOIN node n ON n.rid=j.node'
                                 ' WHERE j.owner=? AND j."case"=? ORDER BY n.id', (OWNER, c["id"])).fetchall()
            for nid, side, rid, thesis in nodes:
                if roles.may_read(actor, side) and shown(actor, w.get(("case_node", c["id"], rid))):
                    r["nodes"].append({"node": nid, "thesis": thesis})
            if len(r["nodes"]) < len(nodes):
                r["nodes_held"] = len(nodes) - len(r["nodes"])
        return r
    cols = ("id", "source", "state", "seq", "seal", "situation", "verdict", "reason", "voice", "said_at")
    out = []
    for got in conn.execute(f"""SELECT {', '.join(cols)} FROM "case" WHERE owner=? ORDER BY seq, id""",
                            (OWNER,)).fetchall():
        c = dict(zip(cols, got))
        if owed is None or c["id"] in owed:
            out.append((c["id"], shown(actor, w.get(("case", c["id"]))), lambda whole, c=c: make(whole, c)))
    return out


def _intents(conn, actor, every, line):
    w = writers(conn, "intent")
    owed = None if every else {i["id"] for i in owing.intents(conn, None if actor.kind in _TWO else actor.session)}
    out = []
    for iid, session, what, done, seq in conn.execute(
            "SELECT id, session, what, done_seq, seq FROM intent ORDER BY seq, id"):
        if owed is None or iid in owed:
            r = {"id": iid, "session": session, "what": what, "done": done is not None, "seq": seq,
                 "left": done is None and session != actor.session}
            out.append((iid, shown(actor, w.get(("intent", iid))), lambda whole, r=r: r))
    return out


def _proposals(conn, actor, every, line):
    """The first widening of the writer rule. A proposal is made by a kind that reads both sides; to one that reads no AI
    side it is shown where both its ends are nodes that kind reads, its free words only as words of a fixed list."""
    w, narrow = writers(conn, "proposal"), _user_side(actor)
    side = dict(conn.execute("SELECT id, side FROM node WHERE owner=?", (OWNER,)).fetchall())
    for old, new in conn.execute("SELECT old, new FROM alias WHERE owner=?", (OWNER,)).fetchall():
        side.setdefault(old, side.get(new))

    def word(v, words):
        v = v and re.sub(r"[\s_-]+", " ", v.strip().lower())
        return v if v is None or v in words else NO_WORD
    out = []
    for r in conn.execute('SELECT id, op, "trigger", state, by, a, b, seq, anchor, detail FROM proposal ORDER BY seq, id'):
        r = dict(zip(("id", "op", "trigger", "state", "by", "a", "b", "seq", "anchor", "detail"), r))
        more = {"anchor": r.pop("anchor"), "detail": _body(r.pop("detail"))}
        if narrow:
            ok = bool(core.PROPOSAL_ID.fullmatch(r["id"])) and all(side.get(r[e]) in USER for e in ("a", "b"))
            r.update(op=word(r["op"], OPS), trigger=word(r["trigger"], _TRIGGERS), state=word(r["state"], STATES),
                     by=r["by"] if r["by"] is None or r["by"] in KINDS else NO_WORD)
            more = {}
        else:
            ok = shown(actor, w.get(("proposal", r["id"])))
        out.append((r["id"], ok, lambda whole, r=r, more=more: {**r, **more} if whole else r))
    return out


def _rounds(conn, actor, every, line):
    """The rounds of one line, a closed line's and closed ones too: an interview's are all closed (admit.py). A line an
    interview opened is to every kind but HEARERS a line that is not there. An interview's own lines are told by their first writer's kind and session, for a session cleared from a sitting may
    keep its id."""
    if actor.kind == "interview":
        own = admit._own(conn, actor.session) if actor.session and actor.session != "unknown" else []
        lines = own if line is None else [line] if line in own else None
    else:
        there = conn.execute("SELECT 1 FROM line WHERE owner=? AND id=?", (OWNER, line)).fetchone()
        if there and actor.kind not in HEARERS and (OWNER, line) in core.interview_lines(conn):
            there = None
        lines = [line] if there else None
    if lines is None:
        raise Refused(NO_LINE)
    w = writers(conn, "line_round")
    out = []
    for lid in lines:
        got = conn.execute("SELECT id, state, turn, seq, body FROM line_round WHERE owner=? AND line=?",
                           (OWNER, lid)).fetchall()
        for rid, state, turn, seq, body in sorted(got, key=lambda r: (len(r[0]), r[0])):
            r = {"line": lid, "id": rid, "state": state, "turn": turn, "seq": seq}
            out.append((rid, shown(actor, w.get(("line_round", lid, rid))),
                        lambda whole, r=r, body=body: {**r, "body": _body(body)} if whole else r))
    return out


def _ai_roots(conn, actor, every, line):
    """The second widening: `{"rid": N}` of each node of the AI's side marked a root and not withdrawn, whoever wrote it.
    No id, question or project, and no count of what stands below: a sitting names a root to draw under, and no more."""
    return [(str(rid), True, lambda whole, rid=rid: {"rid": rid}) for rid, in conn.execute(
        "SELECT rid FROM node WHERE owner=? AND side='ai' AND root=1 AND (state IS NULL OR state <> 'withdrawn')"
        " ORDER BY rid", (OWNER,)).fetchall()]


TABLES = {"page": _pages, "doc": _docs, "case": _cases, "seal": _seals, "intent": _intents, "proposal": _proposals,
          "round": _rounds, "ai-root": _ai_roots}


def rows(actor, table, id=None, line=None, all=False, home=None) -> dict:
    """-> {ok, table, rows, held}, for `intent` with `held_ids`; with `id` {ok, table, row}, looked for among every row.
    An id that is withheld and one that is not there are refused alike, once every row was looked at and judged."""
    roles.require_command(actor, "rows")
    if table not in TABLES:
        raise Usage(f"rows {'|'.join(TABLES)} [ID] [--line LINE] [--all]")
    if actor.kind not in WHO[table]:
        raise Refused(f"kind {actor.kind!r} may not read the rows of {table} (only {', '.join(sorted(WHO[table]))})")
    if table == "ai-root" and (id is not None or line is not None or all):
        raise Usage("rows ai-root, with no ID, --line or --all")
    if line is not None and table != "round":
        raise Usage("--line is of `rows round` alone")
    if table == "round" and line is None and actor.kind != "interview":
        raise Usage("rows round [ID] --line LINE")
    conn = core.open_store(home, "ro")
    try:
        conn.execute("BEGIN")                            # one state of the store for the row, its writers and what is owed
        try:
            got = TABLES[table](conn, actor, all or id is not None, line)
        except Refused:
            if id is None:
                raise
            got = []                                     # no such line: no such row of it
        if id is None:
            held = [i for i, ok, _ in got if not ok]
            out = {"ok": True, "table": table, "rows": [make(False) for _, ok, make in got if ok], "held": len(held)}
            if table == "intent":
                out["held_ids"] = held
            return out
        hits = [make for i, ok, make in got if ok and i == id]
        if not hits:
            raise Refused(NO_ROW)
        if len(hits) > 1:                                # an interview with two lines of its own
            raise Refused(f"round-which: {len(hits)} lines of this interview have a round {id}; name one by --line")
        return {"ok": True, "table": table, "row": hits[0](True)}
    finally:
        conn.close()
