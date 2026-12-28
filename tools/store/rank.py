"""rank: the order of the leads (RELEVANCE §1 "The rank of C").

Two lists. *words*: BM25 of the subject's text against each candidate's whole text. *log*: the number of distinct
subjects, of the last 100, under which the node was cited or written. A node scores 1/(10+place) from each list it is
in, place counted from 0; the rest follow by share. The log is empty on the first day, so the rank is words alone
until it fills. The graph does not weight the rank (RELEVANCE §2: undecided, not weighted now).

Every function reads; none writes. A rank over `sides` reads no row of another side: the corpus of the words, the
counts of the log are made of nodes of `sides` only, so a row of the AI's moves no place of the user's, nor the other
way. The shares of the user's side are read over the tradition's nodes too, which may hand some on (`shares`).
`rank_b` takes no connection at all.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from hypo.model import AUTHOR

K1 = 1.2
B = 0.75
RRF = 10                    # a list gives 1/(RRF + place), place from 0
LAST = 100                  # the log counts the last LAST subjects
UNKNOWN = "unknown"         # the subject of acts no hook placed: never a subject of the count
COUNTED = ("cited", "written")

_WORD = re.compile(r"\w+")


def tokens(text) -> list:
    """Lower-case word runs, digits kept, no stop list."""
    return _WORD.findall((text or "").lower())


def bm25(docs: dict, query, k1=K1, b=B) -> dict:
    """key -> score of `query` (its tokens as a set) against each doc; docs scoring 0 are absent.
    idf = ln(1 + (N - df + .5)/(df + .5)); a doc's length is its number of tokens."""
    toks = {k: tokens(t) for k, t in docs.items()}
    n = len(toks)
    if not n:
        return {}
    avg = sum(len(t) for t in toks.values()) / n
    df = Counter(w for t in toks.values() for w in set(t))
    qs = sorted(set(tokens(query)))
    out = {}
    for key, t in toks.items():
        tf, length, s = Counter(t), len(t), 0.0
        for w in qs:
            f = tf.get(w, 0)
            if f:
                idf = math.log(1 + (n - df[w] + .5) / (df[w] + .5))
                s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * length / avg))
        if s > 0:
            out[key] = s
    return out


def _by_score(score: dict) -> list:
    return sorted(score, key=lambda k: (-score[k], k))


def _marks(seq) -> str:
    return ",".join("?" * len(seq))


def log_order(conn, sides, last=LAST) -> list:
    """Node rids of `sides` by the number of distinct subjects, among the last `last` by subject.rid, under which the
    node has a `cited` or `written` row; count desc, then rid. Subjects whose text is `unknown` are no subjects of the
    count; a row naming a seal counts only once that seal is opened; nodes counting 0 are absent."""
    sides = tuple(sides)
    if not sides or last <= 0:
        return []
    rows = conn.execute(
        "SELECT l.node, COUNT(DISTINCT l.subject) FROM log l JOIN node n ON n.rid = l.node"
        " LEFT JOIN seal s ON s.id = l.seal"
        " WHERE l.act IN (" + _marks(COUNTED) + ") AND n.side IN (" + _marks(sides) + ")"
        " AND l.subject IN (SELECT rid FROM subject WHERE text <> ? ORDER BY rid DESC LIMIT ?)"
        " AND (l.seal = '' OR (s.opened_at IS NOT NULL AND s.opened_at <> ''))"
        " GROUP BY l.node", COUNTED + sides + (UNKNOWN, int(last))).fetchall()
    return _by_score({rid: n for rid, n in rows if n})


def _part(pressure) -> float:
    """A child's part of what its raiser hands on: one and its pressure (hypo/share.py `_weight`)."""
    try:
        return 1.0 + float(pressure)
    except (TypeError, ValueError):
        return 1.0


def _entry_of_tradition(nodes, raises) -> set:
    """The rids of side `tradition` that carry one: a project's entry that nothing raises, as hypo/project.py `roots`
    gives it, worked out here since the import sets `root` on no node of that side. `nodes`: rid -> (id, side, project,
    party's?), the user's and the tradition's; `raises`: the term edges among them."""
    raised, within = set(), set()
    for src, dst in raises:
        raised.add(dst)
        if not nodes[src][3] and nodes[src][2] == nodes[dst][2]:
            within.add(dst)
    first = {}
    for rid, (nid, _side, project, partys) in nodes.items():
        if not partys and rid not in within and (project not in first or nid < nodes[first[project]][0]):
            first[project] = rid
    return {rid for rid in first.values() if rid not in raised and nodes[rid][1] == "tradition"}


def shares(conn, sides=("user",)) -> dict:
    """rid -> the share of the root the node carries, for the nodes of `sides` not withdrawn (hypo/share.py's rule on
    the store's rows). Each node with `root=1` carries one; a node hands what it carries to the nodes its term edges
    lead to, each child's part one and its pressure; a node raised by several carries the sum; a node no root reaches
    carries 0. Who takes part goes by party, as in the files, not by side: the user's and the tradition's nodes are one
    graph, in which a node of the author's takes its part, hands it on and may be an entry on either side, and a node of
    another party carries 0 and hands nothing on. The AI's nodes take part only where `sides` names them."""
    sides = tuple(sides)
    if not sides:
        return {}
    read = sides
    if "user" in sides or "tradition" in sides:
        read = tuple(dict.fromkeys(sides + ("user", "tradition")))
    carry, part, out, nodes = {}, {}, {}, {}
    for rid, nid, side, project, party, pressure, root in conn.execute(
            "SELECT rid, id, side, project, party, pressure, root FROM node WHERE side IN (" + _marks(read) + ")"
            " AND (state IS NULL OR state <> 'withdrawn') ORDER BY rid", read):
        if side in sides:
            out[rid] = 0.0
        partys = side != "ai" and (party or AUTHOR) != AUTHOR
        if side != "ai":
            nodes[rid] = (nid, side, project or "", partys)
        if partys:
            continue
        carry[rid] = 1.0 if root else 0.0
        part[rid] = _part(pressure)
    kids = {rid: [] for rid in carry}
    raises = []
    for src, dst in conn.execute("SELECT src, dst FROM edge WHERE kind = 'term' ORDER BY src, thesis, ord, dst"):
        if src in nodes and dst in nodes:
            raises.append((src, dst))
        if src in carry and dst in carry and dst not in kids[src]:
            kids[src].append(dst)
    for rid in _entry_of_tradition(nodes, raises):
        carry[rid] = 1.0
    # every raiser before what it raises; a node on a cycle is never ready and hands nothing on
    indeg = {rid: 0 for rid in carry}
    for src in kids:
        for dst in kids[src]:
            indeg[dst] += 1
    ready = sorted(rid for rid, n in indeg.items() if n == 0)
    while ready:
        cur = ready.pop(0)
        total = sum(part[k] for k in kids[cur])
        for k in kids[cur]:
            if carry[cur] and total > 0:
                carry[k] += carry[cur] * part[k] / total
            indeg[k] -= 1
            if indeg[k] == 0:
                ready.append(k)
                ready.sort()
    return {rid: carry.get(rid, 0.0) for rid in out}


def fuse(lists, tie=None) -> list:
    """Each list gives a key 1/(10+place), place from 0; the sums in order, largest first; equal sums by tie(key)
    desc, then key asc. A key appearing twice in one list takes its first place only."""
    score: dict = {}
    for seq in lists:
        seen = set()
        for place, key in enumerate(seq):
            if key in seen:
                continue
            seen.add(key)
            score[key] = score.get(key, 0.0) + 1.0 / (RRF + place)
    if tie is None:
        return _by_score(score)
    return sorted(score, key=lambda k: (-score[k], -(tie(k) or 0.0), k))


def node_text(conn, rid, sides=None) -> str:
    """A node's whole text: question, body, each thesis's title and text in ord, each item's lead and body (a JSON
    body as its text). With `sides`, a thesis marked with a side outside them is left out. Sealed text is held in
    the seal table only and is never part of it."""
    row = conn.execute("SELECT question, body FROM node WHERE rid = ?", (rid,)).fetchone()
    if row is None:
        return ""
    parts = [row[0], row[1]]
    for title, text, side in conn.execute("SELECT title, text, side FROM thesis WHERE node = ? ORDER BY ord", (rid,)):
        if sides is not None and side is not None and side not in sides:
            continue
        parts += [title, text]
    for lead, body in conn.execute("SELECT lead, body FROM item WHERE node = ? ORDER BY kind, ord", (rid,)):
        parts += [lead, body]
    return "\n".join(p for p in parts if p)


def _candidates(conn, sides, rids=None) -> list:
    rows = conn.execute("SELECT rid FROM node WHERE side IN (" + _marks(sides) + ")"
                        " AND (state IS NULL OR state <> 'withdrawn') ORDER BY rid", sides).fetchall()
    own = [r[0] for r in rows]
    if rids is None:
        return own
    asked = set(rids)
    return [r for r in own if r in asked]


def rank_leads(conn, sides, subject, rids=None) -> list:
    """Every candidate exactly once: fuse(words, log), then the candidates in neither list by share desc, then rid.
    Candidates: `rids` of `sides` and not withdrawn; without `rids`, every such node. A rid of another side is
    dropped, never ranked."""
    sides = tuple(sides)
    if not sides:
        return []
    cands = _candidates(conn, sides, rids)
    if not cands:
        return []
    own = set(cands)
    words = _by_score(bm25({rid: node_text(conn, rid) for rid in cands}, subject or ""))   # each node whole (R5)
    log = [rid for rid in log_order(conn, sides) if rid in own]
    share = shares(conn, sides)
    head = fuse([words, log], tie=lambda rid: share.get(rid, 0.0))
    placed = set(head)
    rest = sorted((rid for rid in cands if rid not in placed), key=lambda rid: (-share.get(rid, 0.0), rid))
    return head + rest


def rank_b(entries, question) -> list:
    """The (b) packet's fallback order: BM25 of the question against each entry's question and answer; the entries
    that score first, score desc then rid; the rest by rid. No log, no share, no connection: a function of its
    arguments only, returning every entry once."""
    entries = list(entries)

    def rid_key(i):
        rid = entries[i].get("rid")
        return (rid is None, rid if rid is not None else 0, i)

    docs = {i: (e.get("question") or "") + "\n" + (e.get("answer") or "") for i, e in enumerate(entries)}
    score = bm25(docs, question or "")
    first = sorted(score, key=lambda i: (-score[i],) + rid_key(i))
    rest = sorted((i for i in range(len(entries)) if i not in score), key=rid_key)
    return [entries[i] for i in first + rest]
