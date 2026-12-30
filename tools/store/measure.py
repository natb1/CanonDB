"""`principal measure`: RELEVANCE §6's counts from ordinary use, as queries over log, seal, view and ledger (DESIGN §3
Relevance: no table of their own). Read-only; no write. Numbers only: never node text, a question or a seal body.

counts(conn, home=None) -> dict:
  missed           None, with `missed_reason` (number 1 needs opened seals and the clean reader's whole-side run, untried)
  whole_side       what that run would be given (upacket.whole_text): n and chars its characters, nodes; no word of it
  fetched          (2) user nodes cited or written under a counted subject with no `l:<rid>` ledger key in the
                   subject's epoch; split by edge distance from a lead held there: one_edge, farther, no_path
  opened           (3) `opened` log rows under a counted subject: held (the node's lead held in the subject's epoch),
                   not_held
  by_log_alone     (4) user nodes cited under a counted subject whose words rank (rank.bm25 of the subject's text over
                   every live user node) is past WORDS_FIRST: nodes (distinct per subject) and citations (rows)
  held_twice       (5) characters of ledger rows superseded (a newer copy of the same key held in the same epoch)
                   and of current rows; a row's characters are its part's text length over the part's ledger keys
  faults           (6) open journal lines of state failed; view_not_loaded and store_unreachable are recorded nowhere
                   yet: 0, with `faults_note`
  corrected_again  (7) owed rows of kind correction whose text was opened twice or more: texts, rows
  sitting_on_user_side  the seqs of the actor `sitting` that touch the user's side: a node of side user, or what
                   stands on one (core._side_token). None is expected: a sitting has no right to that side, and undoes
                   no such seq (store/switch.md, the end of the night)
  triage           triage.counts(conn)
A counted subject is one whose text is not `unknown` (RELEVANCE §1: such acts move no count); a log row naming a
seal counts only once that seal is opened (as rank.log_order). Each number is a dict of integers with `n`."""
from __future__ import annotations

import json
from collections import deque
from types import SimpleNamespace

from . import journal, rank

WORDS_FIRST = 25
SIDE = "user"
MISSED_REASON = ("number 1 needs opened seals and the clean reader's run on the whole user side (RELEVANCE §6: "
                 "seal-turn reader --packet whole), not yet tried; whole_side gives its size")
FAULTS_NOTE = ("VIEW NOT LOADED and STORE UNREACHABLE are said to the conversation and recorded in no table: "
               "counted 0")
EDGE_KINDS = ("term", "tradition")      # the walk's edges (raisers, children, traditions), both ways

_COUNTED_ROW = ("(l.seal = '' OR (s.opened_at IS NOT NULL AND s.opened_at <> ''))"
                " AND sj.text <> 'unknown'")


def _epoch_of(conn, session, at):
    """The epoch of `session` open at time `at` (ISO text): opened <= at and not closed before it; the latest such."""
    r = conn.execute("SELECT max(n) FROM epoch WHERE session=? AND opened <= ? AND (closed IS NULL OR closed > ?)",
                     (session, at or "", at or "")).fetchone()
    return r[0] if r and r[0] is not None else None


def _held_leads(conn, session, epoch) -> set:
    if epoch is None:
        return set()
    out = set()
    for (key,) in conn.execute("SELECT DISTINCT key FROM ledger WHERE session=? AND epoch=? AND key LIKE 'l:%'",
                               (session, epoch)):
        try:
            out.add(int(key[2:]))
        except ValueError:
            continue
    return out


def _adjacency(conn) -> dict:
    adj: dict = {}
    for a, b in conn.execute("SELECT src, dst FROM edge WHERE kind IN (%s)" % ",".join("?" * len(EDGE_KINDS)),
                             EDGE_KINDS):
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    return adj


def _distance(adj, start, targets):
    """Edges from `start` to the nearest of `targets`; None when no path."""
    if not targets:
        return None
    if start in targets:
        return 0
    seen, q = {start}, deque([(start, 0)])
    while q:
        node, d = q.popleft()
        for nb in adj.get(node, ()):
            if nb in seen:
                continue
            if nb in targets:
                return d + 1
            seen.add(nb)
            q.append((nb, d + 1))
    return None


def _subjects(conn) -> dict:
    """Counted subjects: rid -> (session, text, epoch)."""
    out = {}
    for rid, session, text, opened in conn.execute(
            "SELECT rid, session, text, opened FROM subject WHERE text <> 'unknown' ORDER BY rid"):
        out[rid] = (session, text, _epoch_of(conn, session, opened))
    return out


def _rows(conn, acts):
    return conn.execute(
        "SELECT l.subject, l.node, l.act FROM log l JOIN node n ON n.rid = l.node"
        " JOIN subject sj ON sj.rid = l.subject LEFT JOIN seal s ON s.id = l.seal"
        " WHERE n.side = ? AND l.act IN (%s) AND %s ORDER BY l.subject, l.node, l.act"
        % (",".join("?" * len(acts)), _COUNTED_ROW), (SIDE,) + tuple(acts)).fetchall()


def fetched(conn, subjects, held) -> dict:
    adj = _adjacency(conn)
    out = {"n": 0, "one_edge": 0, "farther": 0, "no_path": 0}
    pairs = sorted({(s, node) for s, node, _ in _rows(conn, ("cited", "written"))})
    for subj, node in pairs:
        leads = held[subj]
        if node in leads:
            continue
        out["n"] += 1
        d = _distance(adj, node, leads)
        out["no_path" if d is None else "one_edge" if d == 1 else "farther"] += 1
    return out


def opened(conn, subjects, held) -> dict:
    out = {"n": 0, "held": 0, "not_held": 0}
    for subj, node, _ in _rows(conn, ("opened",)):
        out["n"] += 1
        out["held" if node in held[subj] else "not_held"] += 1
    return out


def by_log_alone(conn, subjects) -> dict:
    cands = [r for (r,) in conn.execute("SELECT rid FROM node WHERE side=? AND (state IS NULL OR state <> 'withdrawn')"
                                        " ORDER BY rid", (SIDE,))]
    texts = {rid: rank.node_text(conn, rid) for rid in cands}           # each node whole (JUDGE S0-3 R5)
    rows = conn.execute(
        "SELECT l.subject, l.node FROM log l JOIN node n ON n.rid = l.node"
        " JOIN subject sj ON sj.rid = l.subject LEFT JOIN seal s ON s.id = l.seal"
        " WHERE n.side = ? AND l.act = 'cited' AND %s ORDER BY l.subject, l.node" % _COUNTED_ROW, (SIDE,)).fetchall()
    first: dict = {}
    nodes, cites = set(), 0
    for subj, node in rows:
        if subj not in first:
            score = rank.bm25(texts, subjects[subj][1])
            first[subj] = set(sorted(score, key=lambda k: (-score[k], k))[:WORDS_FIRST])
        if node not in first[subj]:
            cites += 1
            nodes.add((subj, node))
    return {"n": len(nodes), "nodes": len(nodes), "citations": cites}


def held_twice(conn) -> dict:
    size = {}
    for session, epoch, part, n in conn.execute(
            "SELECT session, epoch, part, max(length(coalesce(text, ''))) FROM view GROUP BY session, epoch, part"):
        size[(session, epoch, part)] = n
    keys_in = {}
    for session, epoch, part, n in conn.execute(
            "SELECT session, epoch, part, count(*) FROM ledger GROUP BY session, epoch, part"):
        keys_in[(session, epoch, part)] = n
    newest = {}
    for session, epoch, key, s in conn.execute(
            "SELECT session, epoch, key, max(coalesce(seq, -1)) FROM ledger GROUP BY session, epoch, key"):
        newest[(session, epoch, key)] = s
    out = {"n": 0, "superseded_chars": 0, "current_chars": 0, "superseded_rows": 0}
    for session, epoch, part, key, s in conn.execute("SELECT session, epoch, part, key, seq FROM ledger"):
        pk = (session, epoch, part)
        chars = size.get(pk, 0) // max(keys_in.get(pk, 1), 1)
        if (s if s is not None else -1) < newest[(session, epoch, key)]:
            out["superseded_chars"] += chars
            out["superseded_rows"] += 1
        else:
            out["current_chars"] += chars
    out["n"] = out["superseded_chars"]
    return out


def faults(home=None) -> dict:
    try:
        failed = sum(1 for r in journal.lines(open_only=True, home=home) if r.get("state") == "failed")
        unreadable = 0
    except Exception:                       # an unreadable journal is itself a fault, counted, never raised
        failed, unreadable = 0, 1
    return {"n": failed + unreadable, "journal_failed": failed, "journal_unreadable": unreadable,
            "view_not_loaded": 0, "store_unreachable": 0}


def corrected_again(conn) -> dict:
    rows = conn.execute("SELECT count(*) FROM owed WHERE kind='correction' AND text IS NOT NULL"
                        " GROUP BY text HAVING count(*) >= 2").fetchall()
    return {"n": len(rows), "texts": len(rows), "rows": sum(r[0] for r in rows)}


def sitting_on_user_side(conn) -> dict:
    from . import core
    on = SimpleNamespace(c=conn)
    seqs = {seq for seq, tbl, old, new in conn.execute(
        "SELECT c.seq, c.tbl, c.old, c.new FROM change c JOIN txn t ON t.seq = c.seq WHERE t.actor = 'sitting'").fetchall()
        if any(core._side_token(on, tbl, json.loads(img)) == SIDE for img in (old, new) if img)}
    return {"n": len(seqs)}


def whole_side(conn) -> dict:
    """The size of the reader's `whole` packet, measured even where a stored text would have the packet refused."""
    from . import upacket
    text, rids = upacket.whole_text(conn)
    return {"n": len(text), "chars": len(text), "nodes": len(rids)}


def counts(conn, home=None) -> dict:
    from . import triage
    subjects = _subjects(conn)
    held = {rid: _held_leads(conn, s, e) for rid, (s, _t, e) in subjects.items()}
    return {
        "missed": None, "missed_reason": MISSED_REASON, "whole_side": whole_side(conn),
        "fetched": fetched(conn, subjects, held),
        "opened": opened(conn, subjects, held),
        "by_log_alone": by_log_alone(conn, subjects),
        "held_twice": held_twice(conn),
        "faults": faults(home), "faults_note": FAULTS_NOTE,
        "corrected_again": corrected_again(conn),
        "sitting_on_user_side": sitting_on_user_side(conn),
        "triage": triage.counts(conn),
        "subjects": len(subjects),
    }


def measure_cmd(actor, home=None) -> dict:
    """`principal measure` -> {ok, counts}. Kinds per roles.COMMANDS['measure']."""
    from . import core, roles
    roles.require_command(actor, "measure")
    conn = core.open_store(home, "ro")
    try:
        return {"ok": True, "counts": counts(conn, home)}
    finally:
        conn.close()
