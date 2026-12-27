"""Import a graph file into the store, export it back in the same format, compare two graph files.

DESIGN §3 (tables, side, loose, no `OR IGNORE`, `rev` kept), §9 (unopened seal bodies left out of an export and counted),
§12 (equality field for field, counts per kind of edge and of application). The mapping is carried over from the
prototype round trip: node columns, `extra` for every other key of a question, items, theses, edges in their stored
`ord`, applications.

Encoding of a value in a TEXT column (`enc`/`dec`): a string is stored as it is unless it reads as JSON, in which case it
is stored JSON-encoded; every other value (number, list, object, true/false, null) is stored as JSON. `dec` reverses it,
so strings written raw by `principal write` read back as themselves. NULL means the key was absent.

Presence the columns cannot hold goes to `node.extra`: a question key whose value is null or of a type its column cannot
take, an empty notes/works/definitions list, and under the reserved key `~theses` (by thesis ord) the thesis keys that
were absent, any thesis key with no column, and edge or application keys with no column (`fields`, by kind:ord). An export removes `~theses` again."""
from __future__ import annotations

import collections
import hashlib
import json
import os
import sqlite3

from . import core, paths
from .roles import SIDES, Actor, Refused

OWNER = core.DEFAULT_OWNER
EDGE_KINDS = (("term", "terms"), ("mention", "mentions"), ("tradition", "traditions"))
ITEM_KINDS = (("note", "notes"), ("work", "works"), ("definition", "definitions"))
# question keys held in node columns: raw string columns, and columns that always hold a JSON-or-string value
RAW_COLS = ("question", "state", "kind", "party", "project", "answerer")
ENC_COLS = ("pressure", "body", "rev")
NODE_SKIP = frozenset(("id", "theses") + tuple(k for _, k in ITEM_KINDS))
THESIS_COLS = ("title", "text", "state", "assent")
THESIS_LISTS = tuple(k for _, k in EDGE_KINDS) + ("applications",)
# edge key in the graph file -> column
EDGE_COLS = (("anchors", "anchor"), ("cue", "cue"), ("counter", "counter"), ("note", "note"), ("title", "title"),
             ("suspended", "suspended"))
EDGE_KEYS = ("to", "relation") + tuple(a for a, _ in EDGE_COLS)
APP_COLS = ("name", "what", "link", "standing", "note")
NODE_STATES = frozenset({"held", "in thread", "landed", "withdrawn"})
TOP_DOC = ("graph", "top")                               # doc(kind, id) holding the graph file's other top-level keys
THESES_KEY = "~theses"

IMPORT_ACTOR = Actor(kind="import", session="terminal", terminal=True)


def _j(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def enc(v):
    if isinstance(v, str):
        try:
            json.loads(v)
        except ValueError:
            return v
    return _j(v)


def dec(s):
    if s is None:
        return None
    try:
        return json.loads(s)
    except ValueError:
        return s


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _ai_root(path):
    """`--ai-root FILE`: `.principal/notebook.json`'s shape ({"ai_root": [{tab, node}]}) or the list alone."""
    if not path:
        return set(), set()
    d = _load(path)
    rows = d.get("ai_root") if isinstance(d, dict) else d
    if not isinstance(rows, list):
        raise Refused("--ai-root names no ai_root list")
    nodes = {r.get("node") for r in rows if isinstance(r, dict) and r.get("node")}
    tabs = {r.get("tab") for r in rows if isinstance(r, dict) and r.get("tab")}
    return nodes, tabs


def side_of(q, ai_nodes, ai_tabs):
    if q.get("id") in ai_nodes or (isinstance(q.get("tab"), str) and q.get("tab") in ai_tabs):
        return "ai"
    return "tradition" if q.get("project") == "tradition" else "user"


# ---------------------------------------------------------------- import

def _node_vals(q, o, side):
    vals, extra = {"side": side, "ord": o}, {}
    for k, v in q.items():
        if k in NODE_SKIP:
            continue
        if k in RAW_COLS and isinstance(v, str) and (k != "state" or v in NODE_STATES):
            vals[k] = v
        elif k in ENC_COLS and v is not None:
            vals[k] = enc(v)
        else:
            extra[k] = v                                 # null, an odd type, or a key with no column
    for _, key in ITEM_KINDS:
        if key in q and not q[key]:
            extra[key] = q[key]                          # an empty list stated, kept as stated
    shapes = {}
    for i, t in enumerate(q.get("theses") or []):
        if not isinstance(t, dict):
            raise Refused(f"{q['id']}: thesis {i} is not an object")
        s = {}
        absent = [k for k in THESIS_LISTS if k not in t]
        if absent:
            s["absent"] = absent
        odd = {k: v for k, v in t.items() if k not in THESIS_COLS + THESIS_LISTS}
        if odd:
            s["extra"] = odd
        more = {}                                        # edge and application keys with no column (e.g. deadlock)
        for kind, key in EDGE_KINDS + (("application", "applications"),):
            known = APP_COLS if kind == "application" else EDGE_KEYS
            for o, e in enumerate(t.get(key) or []):
                if isinstance(e, dict):
                    x = {k: v for k, v in e.items() if k not in known}
                    if x:
                        more[f"{kind}:{o}"] = x
        if more:
            s["fields"] = more
        if s:
            shapes[str(i)] = s
    if shapes:
        extra[THESES_KEY] = shapes
    vals["extra"] = extra
    return vals


def _incoming_terms(Q):
    raised = set()
    for q in Q:
        for t in q.get("theses") or []:
            for e in t.get("terms") or []:
                if isinstance(e, dict):
                    raised.add(e.get("to"))
    return raised


def _roots(G, sides):
    """The ids `node.root` is 1 for, or None where hypo's reader has a problem with the file: `sides` is id -> side. Of
    the user's, what the files' rule gives (hypo/project.py `roots`: a project's entry that nothing raises) over the file
    without the AI's questions, the traditions left out: hypo/share.py gives one to the same. Of the AI's, its questions
    of kind `root` that none of its side raises. The kind alone makes no root: an entry raised from an earlier project
    is of kind `root` too, and no op sets `root` after the import."""
    import dataclasses

    from hypo import model, project
    r = model._Reader()
    whole = model.Graph.read(r, G)
    if r.problems:
        return None
    ai = [q for q in whole.questions if sides[q.id] == "ai"]
    rest = dataclasses.replace(whole, questions=[q for q in whole.questions if sides[q.id] != "ai"])
    party = {q.id for q in rest.questions if q.tradition or sides[q.id] == "tradition"}
    raised = {term.to for q in ai for term in q.terms()}
    return ({i for i in project.roots(rest) if i not in party}
            | {q.id for q in ai if q.kind == "root" and q.id not in raised})


class Classed(Refused):
    """build7 F3: a refusal whose message is a class word alone; the words that name ids stand in `detail`, which
    the journal never holds."""

    def __init__(self, word, detail=""):
        super().__init__(word)
        self.cls_word = word
        self.detail = detail


def import_graph(graph, ai_root=None, actor: Actor | None = None, home=None, guard=None, client_id=None,
                 payload: bytes | None = None, ai_tabs=None, expect_ai=None, classify=None, then=None) -> dict:
    """One attempt of kind `import`: every row of the graph file, or none. `first-import` (item 43) passes the bytes
    it read once (`payload`), its own `guard(t)` run as the first statement of apply, and the attempt id it named;
    build7: the AI's tab ids mapped from the notebook's key (`ai_tabs`, never a path, F1), the count of questions it
    computed on those tabs apart from this function (`expect_ai`: any other count on side `ai` rolls back), and
    `classify(msg) -> word`, which makes every refusal of apply a `Classed` one (F3). build8: `then(t)`, run last in
    the same transaction, puts the first import's local records and past rounds (s1local.apply_into).
    `roots` of the ack: how many nodes carry `root` (`_roots`), None where hypo's reader could not read the file."""
    if payload is None:
        with open(graph, "rb") as fh:
            payload = fh.read()
    G = json.loads(payload)
    Q = G.get("questions")
    if not isinstance(Q, list):
        raise Refused("the graph file holds no questions list")
    ai_nodes, root_tabs = _ai_root(ai_root)
    ai_tabs = set(root_tabs) | set(ai_tabs or ())
    actor = actor or IMPORT_ACTOR
    if actor.kind != "import":
        raise Refused("an import runs as actor kind import")
    raised = _incoming_terms(Q)
    well = all(isinstance(q, dict) and isinstance(q.get("id"), str) for q in Q)     # else the import is refused below
    roots = _roots(G, {q["id"]: side_of(q, ai_nodes, ai_tabs) for q in Q}) if well else None
    out = {"nodes": 0, "edges": collections.Counter(), "applications": 0, "items": 0, "loose": [],
           "sides": collections.Counter()}

    def apply(t: core.Txn):
        if classify is None:
            return _apply(t)
        try:
            return _apply(t)
        except Classed:
            raise
        except Refused as e:
            raise Classed(classify(str(e)), str(e))

    def _apply(t: core.Txn):
        if guard is not None:
            guard(t)
        ids = [q.get("id") for q in Q]
        if any(not isinstance(i, str) or not i for i in ids):
            raise Refused("a question has no id")
        dup = [i for i, n in collections.Counter(ids).items() if n > 1]
        if dup:
            raise Refused(f"question ids twice in the file: {', '.join(sorted(dup)[:5])}")
        used = [i for i in ids if t.node(OWNER, i) is not None
                or t.c.execute("SELECT 1 FROM alias WHERE owner=? AND old=?", (OWNER, i)).fetchone()]
        if used:
            raise Refused(f"ids in use in this store: {len(used)} (first {used[0]}); nothing imported")
        rid = {}
        for o, q in enumerate(Q):
            side = side_of(q, ai_nodes, ai_tabs)
            vals = _node_vals(q, o, side)
            loose = 1 if q.get("kind") != "root" and q["id"] not in raised else 0
            t.put("node", {"owner": OWNER, "id": q["id"]}, {**vals, "seq": t.seq, "loose": loose,
                                                               "root": 1 if q["id"] in (roots or ()) else 0})
            rid[q["id"]] = t.node(OWNER, q["id"])["rid"]
            out["nodes"] += 1
            out["sides"][side] += 1
            if out["nodes"] == 1 and core._fault("import_after_first_node"):
                raise sqlite3.OperationalError("injected fault after the first node")
            if loose:
                out["loose"].append(q["id"])
        for q in Q:
            n = rid[q["id"]]
            for kind, key in ITEM_KINDS:
                for i, it in enumerate(q.get(key) or []):
                    t.put("item", {"node": n, "kind": kind, "ord": i}, {"body": _j(it)})
                    out["items"] += 1
            for i, th in enumerate(q.get("theses") or []):
                t.put("thesis", {"node": n, "ord": i}, {k: enc(th[k]) for k in THESIS_COLS if k in th})
                for kind, key in EDGE_KINDS:
                    for o2, e in enumerate(th.get(key) or []):
                        if not isinstance(e, dict):
                            raise Refused(f"{q['id']}: a {kind} edge is not an object")
                        rel = e.get("relation")
                        if rel is not None and not isinstance(rel, str):
                            raise Refused(f"{q['id']}: {kind} edge relation is not a string")
                        if e.get("to") not in rid:
                            raise Refused(f"FOREIGN KEY: {kind} edge {q['id']} -> {e.get('to')}: no such node")
                        key_ = {"src": n, "thesis": i, "kind": kind, "dst": rid[e["to"]], "relation": rel or ""}
                        if t.row("edge", key_) is not None:
                            raise Refused(f"{q['id']}: {kind} edge to {e['to']} twice in one thesis")
                        t.put("edge", key_, {"ord": o2, **{c: enc(e[a]) for a, c in EDGE_COLS if a in e}})
                        out["edges"][kind] += 1
                for a, ap in enumerate(th.get("applications") or []):
                    if not isinstance(ap, dict):
                        raise Refused(f"{q['id']}: an application is not an object")
                    t.put("application", {"node": n, "thesis": i, "ord": a},
                          {c: enc(ap[c]) for c in APP_COLS if c in ap} or {"target": None})
                    out["applications"] += 1
        for o, p in enumerate(G.get("projects") or []):
            if not isinstance(p, str):
                raise Refused("projects holds a non-string")
            if t.row("project", {"owner": OWNER, "id": p}) is not None:
                raise Refused(f"project {p} in use in this store")
            t.put("project", {"owner": OWNER, "id": p}, {"ord": o})
        top = {k: v for k, v in G.items() if k not in ("questions", "projects")}
        if top:
            if t.row("doc", {"owner": OWNER, "kind": TOP_DOC[0], "id": TOP_DOC[1]}) is not None:
                raise Refused("the graph file's top-level doc is in use in this store")
            t.put("doc", {"owner": OWNER, "kind": TOP_DOC[0], "id": TOP_DOC[1]}, {"body": _j(top), "seq": t.seq})
        if expect_ai is not None and out["sides"]["ai"] != expect_ai:
            raise Refused("ai-side: %d node(s) on side ai, %d question(s) on the AI's tabs"
                          % (out["sides"]["ai"], expect_ai))
        if then is not None:
            then(t)

    ack = core.attempt("import", actor, payload, apply, home=home, client_id=client_id)
    return {**ack, "nodes": out["nodes"], "sides": dict(out["sides"]), "edges": dict(out["edges"]),
            "applications": out["applications"], "items": out["items"], "loose": out["loose"],
            "roots": None if roots is None else len(roots)}


# ---------------------------------------------------------------- export

def _graph(conn) -> tuple[dict, int]:
    """The whole store in the graph file's shape, and how many unopened seals were left out."""
    sealed = conn.execute("SELECT count(*) FROM seal WHERE opened_at IS NULL").fetchone()[0]
    return _build(conn)[0], sealed


def graph_of(conn, sides, withdrawn=False) -> tuple[dict, dict]:
    """(G, left_out): the graph file's shape over the nodes of `sides` alone, `{"questions": N, "edges": M}` counting
    the questions left out and the edges that led to one. A node withdrawn is left out too, as in rank.py, or its share
    would go on being told; `withdrawn=True` keeps it. With it a project that only nodes left out stand in goes, and a
    definition's pointer to one (counted with the edges). A thesis marked with a side outside `sides` goes with its
    edges, as in rank.node_text, and is counted as `theses`, a key there only where one went."""
    sides = frozenset((sides,) if isinstance(sides, str) else sides)
    if not sides or sides - SIDES:
        raise Refused("a graph is of the sides user, ai, tradition, one or more")
    return _build(conn, sides, withdrawn)


def _build(conn, sides=None, withdrawn=True) -> tuple[dict, dict]:
    names, kept, gone, stay, left_projects = {}, set(), set(), set(), set()
    for rid, nid, side, state, project in conn.execute("SELECT rid, id, side, state, project FROM node"):
        names[rid] = nid
        if (sides is None or side in sides) and (withdrawn or state != "withdrawn"):
            kept.add(rid)
            stay.add(project)
        else:
            gone.add(nid)
            left_projects.add(project)
    left_projects -= stay
    left = {"questions": len(gone), "edges": 0}
    Q = []
    cur = conn.execute("SELECT * FROM node WHERE owner=? ORDER BY ord, rid", (OWNER,))
    cols = [d[0] for d in cur.description]
    for r in cur.fetchall():
        r = dict(zip(cols, r))
        if r["rid"] not in kept:
            continue
        extra = json.loads(r["extra"] or "{}")
        shapes = extra.pop(THESES_KEY, {})
        q = {"id": r["id"]}
        for k in RAW_COLS:
            if r[k] is not None:
                q[k] = r[k]
        for k in ENC_COLS:
            if r[k] is not None:
                q[k] = dec(r[k])
        q.update(extra)
        n = r["rid"]
        for kind, key in ITEM_KINDS:
            items = [json.loads(b) for b, in conn.execute(
                "SELECT body FROM item WHERE node=? AND kind=? ORDER BY ord", (n, kind))]
            if kind == "definition" and gone:
                items = [d for d in (_unpointed(d, gone, left) for d in items) if d is not None]
            if items:
                q[key] = items
        theses = []
        for i, mark, *tcols in conn.execute(
                "SELECT ord, side, title, text, state, assent FROM thesis WHERE node=? ORDER BY ord", (n,)):
            if sides is not None and mark is not None and mark not in sides:
                left["theses"] = left.get("theses", 0) + 1
                left["edges"] += conn.execute("SELECT count(*) FROM edge WHERE src=? AND thesis=?", (n, i)).fetchone()[0]
                continue
            t = {k: dec(v) for k, v in zip(THESIS_COLS, tcols) if v is not None}
            shape = shapes.get(str(i), {})
            fields = shape.get("fields", {})             # by kind:ord, the row's own ord and not its place among those left
            for kind, key in EDGE_KINDS:
                L, seen = [], set()
                for d, rel, o, *v in conn.execute(
                        "SELECT dst, relation, ord, anchor, cue, counter, note, title, suspended FROM edge "
                        "WHERE src=? AND thesis=? AND kind=? ORDER BY ord, rowid", (n, i, kind)):
                    x = {} if o in seen else fields.get(f"{kind}:{o}", {})
                    seen.add(o)
                    if d not in kept:
                        left["edges"] += 1
                        continue
                    e = {"to": names[d]}
                    if rel:
                        e["relation"] = rel
                    e.update({a: dec(y) for (a, _), y in zip(EDGE_COLS, v) if y is not None})
                    e.update(x)
                    L.append(e)
                t[key] = L
            t["applications"] = [
                {**{c: dec(v) for c, v in zip(APP_COLS, a) if v is not None}, **fields.get(f"application:{o}", {})}
                for o, *a in conn.execute("SELECT ord, name, what, link, standing, note FROM application "
                                      "WHERE node=? AND thesis=? ORDER BY ord", (n, i))]
            for k in shape.get("absent", []):
                if not t.get(k):
                    t.pop(k, None)
            t.update(shape.get("extra", {}))
            theses.append(t)
        q["theses"] = theses
        Q.append(q)
    G = {}
    row = conn.execute("SELECT body FROM doc WHERE owner=? AND kind=? AND id=?", (OWNER, *TOP_DOC)).fetchone()
    if row and row[0]:
        G.update(_top(row[0]))
    if sides is not None and sides != SIDES and isinstance(G.get("unread"), list):
        left["questions"] += len(G.pop("unread"))        # tabs that are no node: of no side known
    projects = [p for p, in conn.execute("SELECT id FROM project WHERE owner=? ORDER BY ord, id", (OWNER,))
                if p not in left_projects]
    if projects:
        G["projects"] = projects
    G["questions"] = Q
    return G, left


def _top(body) -> dict:
    """The graph's other top-level keys, of the row that holds them; Refused where it is no JSON object a file can hold."""
    try:
        top = json.loads(body)
        json.dumps(top, ensure_ascii=False).encode("utf-8")
        if isinstance(top, dict):
            return top
    except (ValueError, TypeError, RecursionError):
        pass
    raise Refused("shape: doc %s/%s, the graph's other top-level keys, is not a JSON object the graph file can hold; "
                  "no graph is made of the store" % TOP_DOC)


def _unpointed(d, gone, left):
    """A definition without what points at a node left out; None where nothing but the pointer defined the word."""
    if not isinstance(d, dict):
        return d
    d = dict(d)
    if isinstance(d.get("question"), str) and d["question"] in gone:
        del d["question"]
        left["edges"] += 1
    lent = d.get("tradition")
    if isinstance(lent, dict) and isinstance(lent.get("to"), str) and lent["to"] in gone:
        del d["tradition"]
        left["edges"] += 1
        if not str(d.get("body") or "").strip():
            return None
    return d


def write_private(out, obj) -> bytes:
    """`obj` as the graph file is written, in a file of mode 0600. The bytes."""
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    old = os.umask(0o077)
    try:
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
    finally:
        os.umask(old)
    return data


def export_graph(out, home=None) -> dict:
    """The graph file back from the store, field for field. Unopened seal bodies are never in it; counted."""
    conn = core.open_store(home, "ro")
    try:
        G, sealed = _graph(conn)
    finally:
        conn.close()
    data = write_private(out, G)
    c = counts(G)
    return {"ok": True, "path": out, "sha256": hashlib.sha256(data).hexdigest(), "questions": len(G["questions"]),
            "edges": c["edges"], "applications": c["applications"], "seals_left_out": sealed}


# ---------------------------------------------------------------- compare

def counts(G) -> dict:
    e, apps = collections.Counter(), collections.Counter()
    for q in G.get("questions") or []:
        for t in q.get("theses") or []:
            for kind, key in EDGE_KINDS:
                e[kind] += len(t.get(key) or [])
            for ap in t.get("applications") or []:
                apps[ap.get("standing") if isinstance(ap, dict) and isinstance(ap.get("standing"), str) else "-"] += 1
    return {"edges": {k: e.get(k, 0) for k, _ in EDGE_KINDS}, "applications": sum(apps.values()),
            "applications_by_standing": dict(sorted(apps.items()))}


LISTS = ("terms", "mentions", "traditions", "applications", "theses", "notes", "works", "definitions")


def _walk(a, b, p, D, F):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            _walk(a.get(k, "<none>"), b.get(k, "<none>"), f"{p}.{k}" if p else k, D, F)
    elif isinstance(a, list) and isinstance(b, list) and p.rsplit(".", 1)[-1] in LISTS:
        F[0] += 1
        D[p + " (length)"] += len(a) != len(b)
        for x, y in zip(a, b):
            _walk(x, y, p, D, F)
    else:
        F[0] += 1
        D[p] += _j(a) != _j(b)


def compare(a, b) -> dict:
    """Field for field over two graph files, questions matched by id, lists in their order. Field names and counts
    only, never a value."""
    A, B = _load(a), _load(b)
    D, F = collections.Counter(), [0]
    qa = {q.get("id"): q for q in A.get("questions") or []}
    qb = {q.get("id"): q for q in B.get("questions") or []}
    F[0] += 1
    D["questions (ids)"] += set(qa) != set(qb)
    F[0] += 1
    D["questions (order)"] += [q for q in qa if q in qb] != [q for q in qb if q in qa]
    for k in sorted((set(A) | set(B)) - {"questions"}):
        _walk(A.get(k, "<none>"), B.get(k, "<none>"), k, D, F)
    for i in qa:
        if i in qb:
            _walk(qa[i], qb[i], "", D, F)
    ca, cb = counts(A), counts(B)
    differing = sum(D.values())
    return {"ok": differing == 0 and ca == cb, "compared": F[0], "differing": differing,
            "fields": {k: v for k, v in sorted(D.items()) if v},
            "missing": {"a": len(set(qb) - set(qa)), "b": len(set(qa) - set(qb))},
            "counts_equal": ca == cb, "counts": {"a": ca, "b": cb}}
