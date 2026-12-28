"""The shape of what the write ops leave (store/core.py): a new node's defaults, and the refusals `node-shape`,
`thesis-shape`, `edge-shape` and `extra-dropped`, by which no write leaves a row `principal check` cannot read. Made-up
data and temporary homes only."""
import json
import os
import re
import sqlite3
import tempfile
import unittest

import store_testkit as kit
from store import checkcmd, core, paths, reads, transfer
from store.roles import Refused

HERE = os.path.dirname(os.path.abspath(__file__))
GRAPH = os.path.join(HERE, "fixtures", "store", "store-graph.json")
AI_ROOT = os.path.join(HERE, "fixtures", "store", "store-ai-root.json")
ME = kit.actor("principal")
SECRET = "marmalade"                                     # a value no refusal may say
THESIS = {"title": "a title", "text": "made-up words", "state": "held", "assent": "none"}
# ops that write none of these rows, or (place, unplace) by t.put alone, with tests of their own
APART = {"owed", "close_owed", "row", "place", "unplace"}


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)

    def q(self, sql, *a):
        c = sqlite3.connect("file:%s?mode=ro" % paths.db(self.h), uri=True)
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def seq(self, nid):
        return self.q("SELECT seq FROM node WHERE id=?", nid)[0][0]

    def op(self, op, nid=None, **more):
        """One op; `nid` is the node edited, at the seq it has."""
        at = {} if nid is None else {"src" if op in ("edge", "unedge") else "node": nid, "if_seq": self.seq(nid)}
        return {"op": op, **at, **more}

    def w(self, op, nid=None, **more):
        """`op` written; `with`: another op of the same write."""
        beside = more.pop("with", None)
        return core.write([self.op(op, nid, **more)] + ([self.op(beside[0], beside[1], **beside[2])] if beside else []),
                          ME, home=self.h)

    def refused(self, word, names, op, nid=None, **more):
        """Refused by its class word, naming these and no value, and nothing is written."""
        before = self.q("SELECT count(*), max(seq) FROM change")
        with self.assertRaises(Refused) as e:
            self.w(op, nid, **more)
        said = str(e.exception)
        self.assertTrue(said.startswith(word + ": "), said)
        self.assertEqual(re.search(r"\(([^()]*)\) \(attempt", said)[1], ", ".join(names))
        self.assertNotIn(SECRET, said)
        self.assertEqual(self.q("SELECT count(*), max(seq) FROM change"), before)

    def pair(self):
        """A root `r` with an answer, and its child `c`, by the ops alone."""
        self.w("node", id="r", root=True, side="user", fields={"question": "what is r"})
        self.w("thesis", "r", ord=0, fields=THESIS)
        self.w("node", id="c", raiser="r", fields={"question": "what is c"})

    def node(self, nid):
        c = core.open_store(self.h, "ro")
        try:
            return reads.show(c, ME, nid, whole=True)["node"]
        finally:
            c.close()

    def extra(self, nid):
        return json.loads(self.node(nid)["extra"])

    def whole(self, nid):
        """What `show --whole` prints of the node, but its seq."""
        c = core.open_store(self.h, "ro")
        try:
            out = reads.show(c, ME, nid, whole=True)
        finally:
            c.close()
        return {**out, "node": {k: v for k, v in out["node"].items() if k != "seq"}}


class T1EveryOp(Base):
    def reads_all(self):
        said = checkcmd.check(ME, home=self.h)["text"]
        self.assertNotIn("questions[", said)
        self.assertNotIn("cannot be read", said)
        live = self.q("SELECT count(*) FROM node WHERE state IS NOT 'withdrawn'")[0][0]
        self.assertEqual(int(re.search(r"(\d+) questions", said)[1]), live, said)

    def test_the_smallest_form_of_every_op_leaves_every_question_read(self):
        steps = [("node", None, {"id": "r", "root": True, "side": "user", "fields": {"question": "what is r"}}),
                 ("thesis", "r", {"ord": 0, "fields": THESIS}),
                 ("node", None, {"id": "c", "raiser": "r", "fields": {"question": "what is c"}}),
                 ("node", None, {"id": "m", "raiser": "r", "fields": {"question": "what is m"}}),
                 ("edge", "r", {"dst": "m", "kind": "mention", "fields": {"title": "a title"}}),
                 ("node", None, {"id": "a", "root": True, "side": "tradition",
                                "fields": {"question": "what is a", "party": "a made-up party"}}),
                 ("set", "c", {"fields": {"question": "what is c now"}}),
                 ("set", "c", {"fields": {"extra": {"tab": "c", "fenced": True}}}),
                 ("thesis", "r", {"ord": 0, "fields": {"text": "other words"}}),
                 ("thesis", "c", {"ord": 0, "fields": THESIS}),
                 ("edge", "c", {"dst": "m", "kind": "term", "fields": {"title": "a title"}}),
                 ("edge", "c", {"dst": "m", "kind": "mention", "fields": {"title": "a title"}}),
                 ("edge", "c", {"dst": "a", "kind": "tradition", "relation": "support"}),
                 ("application", "c", {"fields": {"name": "one", "what": "a file", "standing": "held"}}),
                 ("item", "c", {"kind": "note", "fields": {"body": {"section": "s", "body": "b"}}}),
                 ("thesis", "m", {"ord": 0, "fields": THESIS}),
                 ("thesis", "m", {"ord": 0, "drop": True}),
                 ("unedge", "c", {"dst": "m", "kind": "term"}),
                 ("unedge", "c", {"dst": "m", "kind": "mention"}),
                 ("unedge", "r", {"dst": "m", "kind": "mention"}),       # what leads to it goes before it
                 ("withdraw_node", "m", {"reason": "made up", "with": ("unedge", "r", {"dst": "m", "kind": "term"})})]
        self.assertEqual({op for op, *_ in steps}, set(core.OPS) - APART)
        for i, (op, nid, more) in enumerate(steps):
            with self.subTest(i=i, op=op):
                self.w(op, nid, **more)
                self.reads_all()


class T2NewNode(Base):
    def test_the_defaults(self):
        self.pair()
        for nid, kind in (("r", "root"), ("c", "definitional")):
            n = self.node(nid)
            self.assertEqual({k: n[k] for k in ("kind", "state", "pressure", "body", "pressure_by")},
                             {"kind": kind, "state": "held", "pressure": "0", "body": nid, "pressure_by": None})
            self.assertEqual(json.loads(n["extra"]), {"tab": nid})

    def test_what_is_given_stands(self):
        self.pair()
        given = {"question": "q", "kind": "empirical", "state": "in thread", "pressure": 3, "pressure_by": "row-1",
                 "body": "own-body"}
        self.w("node", id="x", raiser="r", fields={**given, "extra": {"tab": "own-tab", "hinge": {"question": "h"}}})
        n = self.node("x")
        self.assertEqual({k: n[k] for k in given}, {**given, "pressure": "3"})
        self.assertEqual(json.loads(n["extra"]), {"tab": "own-tab", "hinge": {"question": "h"}})

    def test_extra_without_a_tab_gets_it_beside_the_rest(self):
        self.pair()
        for nid, extra in (("x", {"fenced": True, "tab": None}), ("y", '{"fenced":true}')):
            self.w("node", id=nid, raiser="r", fields={"question": "q", "extra": extra})
            self.assertEqual(self.extra(nid), {"fenced": True, "tab": nid})

    def test_an_id_that_reads_as_a_number_is_read_back_as_words(self):
        self.pair()
        self.w("node", id="2024", raiser="r", fields={"question": "1066"})
        self.assertEqual(self.node("2024")["body"], '"2024"')
        self.assertEqual(self.q("SELECT title FROM edge e JOIN node d ON d.rid=e.dst WHERE d.id='2024'"), [('"1066"',)])

    def test_the_edge_s_title_and_anchor(self):
        self.pair()
        self.w("node", id="x", raiser="r", title="its title", anchor=["made-up words"], fields={"question": "q"})
        self.assertEqual(self.q("SELECT d.id, e.title, e.anchor FROM edge e JOIN node d ON d.rid=e.dst ORDER BY e.ord"),
                         [("c", "what is c", None), ("x", "its title", '["made-up words"]')])

    def test_a_root_takes_neither(self):
        for k in ("title", "anchor"):
            self.refused("node-shape", [k], "node", id="r", root=True, side="user", fields={"question": "q"},
                         **{k: SECRET})

    def test_no_question(self):
        self.pair()
        for f in ({}, {"question": ""}, {"question": "  "}, {"question": None}):
            self.refused("node-shape", ["question"], "node", id="x", raiser="r", fields={**f, "project": SECRET})

    def test_a_field_given_as_null_and_an_extra_that_is_none(self):
        self.pair()
        for k in ("kind", "state", "body", "pressure"):
            self.refused("node-shape", [k], "node", id="x", raiser="r", fields={"question": SECRET, k: None})
        for extra in (None, [SECRET], SECRET, 3, "[1]"):
            self.refused("node-shape", ["extra"], "node", id="x", raiser="r", fields={"question": "q", "extra": extra})

    def test_pressure(self):
        """0 is no priority; anything else is one, and names its source. A `set` is judged as it was."""
        self.pair()
        for i, p in enumerate((0, "0")):
            self.w("node", id="p%d" % i, raiser="r", fields={"question": "q", "pressure": p})
            self.assertEqual(self.node("p%d" % i)["pressure"], "0")
        for p in (1, "1", -1, False, "00"):
            with self.assertRaisesRegex(Refused, "pressure_by"):
                self.w("node", id="x", raiser="r", fields={"question": "q", "pressure": p})
        for p in (1, "1"):
            with self.assertRaisesRegex(Refused, "pressure_by"):
                self.w("set", "c", fields={"pressure": p})
        self.w("set", "c", fields={"pressure": 1, "pressure_by": "row-1"})
        with self.assertRaisesRegex(Refused, "pressure_by"):     # a lift to 0 is a change too
            self.w("set", "c", fields={"pressure": 0})


class T3Thesis(Base):
    def test_a_new_one_needs_what_the_check_reads(self):
        self.pair()
        for k in THESIS:
            left = {**{x: SECRET for x in THESIS}, "state": "held"}
            for f in ({x: v for x, v in left.items() if x != k}, {**left, k: None}):
                self.refused("thesis-shape", [k], "thesis", "c", ord=0, fields=f)
        self.refused("thesis-shape", ["state", "assent"], "thesis", "c", ord=0,
                     fields={"title": SECRET, "text": SECRET})
        self.assertEqual(self.q("SELECT count(*) FROM thesis"), [(1,)])
        self.w("thesis", "c", ord=0, fields=THESIS)
        self.assertEqual(self.q("SELECT count(*) FROM thesis"), [(2,)])

    def test_none_of_them_is_nulled(self):
        self.pair()
        for k in THESIS:
            self.refused("thesis-shape", [k], "thesis", "r", ord=0, fields={k: None})

    def test_an_old_one_that_lacks_them_is_still_edited(self):
        """No old row is asked for them, and a null that stands is given back."""
        kit.seed(self.h)
        self.w("thesis", "alpha", ord=0, fields={"text": "other words", "state": None})
        self.assertEqual(self.q("SELECT t.text, t.state FROM thesis t JOIN node n ON n.rid=t.node "
                                "WHERE n.id='alpha' AND t.ord=0"),
                         [("other words", None)])


class T4Set(Base):
    def test_none_of_the_five_is_nulled(self):
        self.pair()
        self.assertEqual(core.NODE_ASKED, ("question", "kind", "state", "body", "pressure"))
        for k in core.NODE_ASKED:
            self.refused("node-shape", [k], "set", "c", fields={k: None, "project": SECRET, "pressure_by": "row-1"})

    def imported(self):
        """`alpha` as an import leaves it: `~theses`, a hinge, `fenced`, and a key that stands as null."""
        with open(GRAPH, encoding="utf-8") as fh:
            G = json.load(fh)
        a = G["questions"][0]
        a.update(fenced=True, spare=None)
        a["theses"][0]["terms"][0]["deadlock"] = {"counter": "a made-up counter"}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "graph.json")
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(G, fh)
            transfer.import_graph(p, ai_root=AI_ROOT, home=self.h)
        self.assertEqual(set(self.extra("alpha")), {"tab", "hinge", "fenced", "spare", "~theses"})

    def round_trip(self, nid):
        text = self.node(nid)["extra"]                   # as `show --whole` prints it
        self.assertIsInstance(text, str)
        stands, before = json.loads(text), self.whole(nid)
        added = {**stands, "dictated": {"0": SECRET}}
        for given in (added, json.dumps({**added, "more": 1})):     # an object, and its JSON text
            self.w("set", nid, fields={"extra": given})
            want = given if isinstance(given, dict) else json.loads(given)
            now = self.whole(nid)
            self.assertEqual(json.loads(now["node"].pop("extra")), want)
            self.assertEqual(now, {**before, "node": {k: v for k, v in before["node"].items() if k != "extra"}})
        for k in want:
            left = {x: v for x, v in want.items() if x != k}
            for given in (left, json.dumps(left)):
                self.refused("extra-dropped", [k], "set", nid, fields={"extra": given})
        self.refused("extra-dropped", sorted(want), "set", nid, fields={"extra": {}})
        for given in (None, [SECRET], SECRET, "[1]", 3):
            self.refused("node-shape", ["extra"], "set", nid, fields={"extra": given})
        for k in [k for k in want if k != "tab"]:
            held_null = want[k] is None
            self.w("set", nid, fields={"question": "asked again " + k, "extra": {**want, k: None}})
            if held_null:
                self.assertIsNone(self.extra(nid)[k])
                self.assertIn(k, self.extra(nid))
            else:
                del want[k]
            self.assertEqual(self.extra(nid), want)

    def test_the_round_trip_on_an_imported_node(self):
        self.imported()
        self.round_trip("alpha")

    def test_the_round_trip_on_a_withdrawn_node(self):
        self.pair()
        self.w("withdraw_node", "c", reason="made up", **{"with": ("unedge", "r", {"dst": "c", "kind": "term"})})
        self.assertEqual(set(self.extra("c")), {"tab", "withdrawn"})
        self.round_trip("c")

    def test_the_tab_is_not_dropped(self):
        self.pair()
        self.refused("node-shape", ["extra.tab"], "set", "c", fields={"extra": {"tab": None}})
        self.w("set", "c", fields={"extra": {"tab": "another"}})
        self.assertEqual(self.extra("c"), {"tab": "another"})

    def test_an_old_node_with_no_tab_is_still_edited(self):
        kit.seed(self.h)
        self.w("set", "alpha", fields={"extra": {"dictated": {"0": "L1"}}, "kind": None})
        self.assertEqual(self.extra("alpha"), {"dictated": {"0": "L1"}})


class T5Edge(Base):
    def test_a_term_and_a_mention_need_a_title(self):
        self.pair()
        for kind in ("term", "mention"):
            with self.subTest(kind=kind):
                at = {"dst": "r", "kind": kind}
                for f in ({}, {"title": ""}, {"title": None}):
                    self.refused("edge-shape", ["title"], "edge", "c", fields={**f, "note": SECRET}, **at)
                self.w("edge", "c", fields={"title": "a title"}, **at)
                for t in (None, ""):
                    self.refused("edge-shape", ["title"], "edge", "c", fields={"title": t, "note": SECRET}, **at)
                self.w("edge", "c", fields={"anchor": ["words"]}, **at)
                self.assertEqual(self.q("SELECT title, anchor FROM edge WHERE kind=? AND src=(SELECT rid FROM node "
                                        "WHERE id='c')", kind), [("a title", '["words"]')])

    def test_a_tradition_edge_as_it_was(self):
        self.pair()
        self.w("edge", "c", dst="r", kind="tradition", relation="support")
        self.assertEqual(self.q("SELECT title FROM edge WHERE kind='tradition'"), [(None,)])

    def test_an_old_one_with_no_title_is_still_edited(self):
        kit.seed(self.h)
        self.w("edge", "alpha", dst="beta", kind="term", fields={"anchor": ["words"], "title": None})
        self.assertEqual(self.q("SELECT anchor FROM edge e JOIN node d ON d.rid=e.dst WHERE d.id='beta'"),
                         [('["words"]',)])


class T6Types(Base):
    """A value of a type the check's reader cannot read is refused too, and words that read as JSON stay words."""
    ODD = (5, 1.5, True, [SECRET], {"a": SECRET})

    def questions(self):
        out = os.path.join(self.h, "export.json")
        transfer.export_graph(out, home=self.h)
        with open(out, encoding="utf-8") as fh:
            return {q["id"]: q for q in json.load(fh)["questions"]}

    def test_words_that_read_as_json_are_read_back_as_words(self):
        self.pair()
        for v in ("42", "null", "true", "[1]"):
            with self.subTest(v=v):
                self.w("thesis", "r", ord=0, fields={k: v for k in THESIS})
                self.w("edge", "r", dst="c", kind="term", fields={k: v for k in ("title", "cue", "note", "counter",
                                                                                 "suspended")})
                self.w("set", "c", fields={"body": v, "question": v})
                q = self.questions()
                t = q["r"]["theses"][0]
                self.assertEqual({k: t[k] for k in THESIS}, {k: v for k in THESIS})
                self.assertEqual({t["terms"][0][k] for k in ("title", "cue", "note", "counter", "suspended")}, {v})
                self.assertEqual((q["c"]["body"], q["c"]["question"]), (v, v))
        self.w("node", id="x", raiser="r", title="7", fields={"question": "q", "body": "8"})
        q = self.questions()
        self.assertEqual((q["r"]["theses"][0]["terms"][1]["title"], q["x"]["body"]), ("7", "8"))
        self.assertEqual(checkcmd._readable({"questions": list(q.values())}), {})

    def test_words_kept_encoded_are_given_back_as_they_stand(self):
        self.pair()
        self.w("thesis", "r", ord=0, fields={"text": "42"})
        stands = self.q("SELECT text FROM thesis")[0][0]
        self.assertEqual(stands, '"42"')
        self.w("thesis", "r", ord=0, fields={"text": stands, "title": "another"})
        self.assertEqual(self.q("SELECT text FROM thesis"), [(stands,)])

    def test_a_null_an_import_kept_is_given_back(self):
        """`assent: null` in the graph file stands as the text `null`, and is no word."""
        T4Set.imported(self)
        self.assertEqual(self.q("SELECT assent FROM thesis t JOIN node n ON n.rid=t.node WHERE n.id='beta'"), [("null",)])
        self.w("thesis", "beta", ord=0, fields={"assent": "null", "text": "other words"})
        self.assertIsNone(self.questions()["beta"]["theses"][0]["assent"])

    def test_what_is_no_string_is_refused(self):
        self.pair()
        for v in self.ODD:
            for k in ("body", *core.NODE_WORDS):
                self.refused("node-shape", [k], "set", "c", fields={k: v})
                self.refused("node-shape", [k], "node", id="x", raiser="r", fields={"question": "q", k: v})
            for k in THESIS:
                self.refused("thesis-shape", [k], "thesis", "r", ord=0, fields={k: v})
                self.refused("thesis-shape", [k], "thesis", "c", ord=0, fields={**THESIS, k: v})
            for k in ("title", "cue", "counter", "note", "suspended"):
                self.refused("edge-shape", [k], "edge", "r", dst="c", kind="term", fields={k: v})
            self.refused("edge-shape", ["title"], "node", id="x", raiser="r", title=v, fields={"question": "q"})
        for v in (5, True):
            self.refused("node-shape", ["id"], "node", id=v, root=True, side="user", fields={"question": "q"})

    def test_pressure_and_rev_are_whole_numbers(self):
        self.pair()
        for k in ("pressure", "rev"):
            for v in ("", "00", "null", 1.5, True, [1], SECRET):
                more = {k: v, "pressure_by": "row-1"}
                self.refused("node-shape", [k], "set", "c", fields=more)
                self.refused("node-shape", [k], "node", id="x", raiser="r", fields={"question": "q", **more})
            for v in (7, "8"):
                self.w("set", "c", fields={k: v, "pressure_by": "row-1"})
                self.assertEqual(self.questions()["c"][k], int(v))

    def test_an_anchor_is_a_list_of_words(self):
        self.pair()
        for v in ("", SECRET, 5, True, [1], {"a": 1}, '"words"', "[1]"):
            self.refused("edge-shape", ["anchor"], "edge", "r", dst="c", kind="term", fields={"anchor": v})
            self.refused("edge-shape", ["anchor"], "node", id="x", raiser="r", anchor=v, fields={"question": "q"})
        for v in (["words"], '["words"]', [], None):
            self.w("edge", "r", dst="c", kind="term", fields={"anchor": v, "cue": "cue %r" % (v,)})
        self.assertEqual(checkcmd._readable({"questions": list(self.questions().values())}), {})

    def test_a_new_tradition_edge_names_its_relation(self):
        self.pair()
        self.refused("edge-shape", ["relation"], "edge", "c", dst="r", kind="tradition", fields={"note": SECRET})
        self.refused("edge-shape", ["relation"], "node", id="x", raiser="r", edge_kind="tradition",
                     fields={"question": "q"})
        self.w("node", id="x", raiser="r", edge_kind="tradition", relation="support",
               fields={"question": "q", "kind": "root", "party": "a made-up party"})

    EXTRAS = [("~theses", v) for v in (
        5, {"0": 5}, {"0": {"fields": 5}}, {"0": {"fields": {"term:0": 5}}}, {"0": {"fields": {"odd:0": {}}}},
        {"0": {"absent": 5}}, {"0": {"absent": ["title"]}}, {"0": {"extra": 5}}, {"0": {"extra": {"title": 5}}},
        {"0": {"extra": {"terms": [5]}}}, {"0": {"fields": {"term:0": {"deadlock": 5}}}},
        {"0": {"fields": {"term:0": {"to": [1]}}}})] + [
        ("id", 5), ("id", [1]), ("id", "r"), ("question", SECRET), ("pressure", 5), ("state", "held"), ("rev", 1),
        ("theses", []), ("notes", [5]), ("definitions", []), ("works", []), ("tab", 5), ("hinge", SECRET),
        ("hinge", {"end": 5}), ("cases", 5), ("cases", [{}]), ("cases", [5]), ("fenced", "yes"), ("blocks", 5),
        ("links", [5])]

    def test_an_extra_the_check_cannot_read(self):
        self.pair()
        for k, v in self.EXTRAS:
            with self.subTest(k=k, v=v):
                self.refused("node-shape", ["extra." + k], "set", "c", fields={"extra": {"tab": "c", k: v}})
                self.refused("node-shape", ["extra." + k], "node", id="x", raiser="r",
                             fields={"question": "q", "extra": {k: v}})
        good = {"tab": "c", "hinge": {"end": "e"}, "cases": [{"name": "one"}], "fenced": True, "unknown": 5,
                "~theses": {"0": {"absent": ["terms"], "extra": {"odd": 1},
                                  "fields": {"term:0": {"deadlock": {"counter": "c"}}, "application:0": {"odd": 1}}}}}
        self.w("set", "c", fields={"extra": good})
        self.assertEqual(self.extra("c"), good)

    def test_one_is_not_true(self):
        self.pair()
        self.w("set", "c", fields={"extra": {"tab": "c", "fenced": True}})
        self.refused("node-shape", ["extra.fenced"], "set", "c", fields={"extra": {"tab": "c", "fenced": 1}})

    def test_a_column_given_is_not_hidden_by_a_null_an_import_kept(self):
        T4Set.imported(self)
        stands = self.extra("gamma")
        self.assertIsNone(stands.pop("state"))
        self.w("set", "gamma", fields={"question": "asked again"})
        self.assertIsNone(self.questions()["gamma"]["state"])
        self.w("set", "gamma", fields={"state": "held", "pressure": 1, "pressure_by": "row-1"})
        self.assertEqual(self.extra("gamma"), stands)
        q = self.questions()["gamma"]
        self.assertEqual((q["state"], q["question"]), ("held", "asked again"))
        self.assertNotIn("gamma", checkcmd._readable({"questions": list(self.questions().values())}))

    def test_an_old_row_the_check_cannot_read_is_given_back_and_edited(self):
        self.pair()

        def old(t):
            r, c = (t.node(core.DEFAULT_OWNER, i)["rid"] for i in "rc")
            t.put("node", {"owner": core.DEFAULT_OWNER, "id": "c"}, {"pressure": "odd", "rev": "odd"})
            t.put("edge", {"src": c, "thesis": 0, "kind": "tradition", "dst": r, "relation": ""},
                  {"anchor": "odd", "note": "5"})
        kit._attempt(self.h, "import", {}, old)
        self.w("set", "c", fields={"pressure": "odd", "rev": "odd", "question": "asked again"})
        self.w("edge", "c", dst="r", kind="tradition", fields={"anchor": "odd", "note": "5", "cue": "a cue"})
        self.assertEqual(self.q("SELECT anchor, note, cue FROM edge WHERE kind='tradition'"), [("odd", "5", "a cue")])

    def test_an_old_fault_in_extra_bars_no_edit(self):
        """What an import left unreadable stands beside a new key, and is added to where it is made no worse."""
        kit.seed(self.h)
        old = {"cases": [{}], "hinge": 5, "state": 5}
        kit._attempt(self.h, "import", {}, lambda t: t.put(
            "node", {"owner": core.DEFAULT_OWNER, "id": "alpha"}, {"extra": old}))
        self.w("set", "alpha", fields={"extra": {**old, "dictated": {"0": "L1"}}})
        self.w("set", "alpha", fields={"extra": {**old, "dictated": {"0": "L1"}, "cases": [{}, {"name": "two"}]}})
        self.refused("node-shape", ["extra.cases"], "set", "alpha", fields={
            "extra": {**old, "dictated": {"0": "L1"}, "cases": [{}, {}]}})
        self.w("set", "alpha", fields={"extra": {**old, "dictated": None, "cases": None, "hinge": None, "state": None}})
        self.assertEqual(self.extra("alpha"), {})


class T6HalfAPair(Base):
    """Half a surrogate pair lands as an escape, and then neither the check nor an export can be made of the graph."""

    def test_in_no_field_of_any_op(self):
        self.pair()
        half, note = "half \ud800 a pair", {"section": "thesis"}
        for names, op, nid, more in (
                (["question"], "set", "r", {"fields": {"question": half}}),
                (["question"], "set", "r", {"fields": {"question": json.dumps(half)}}),      # read back as the half itself
                (["body"], "item", "r", {"kind": "note", "fields": {"body": {**note, "body": half}}}),
                (["text"], "thesis", "c", {"ord": 0, "fields": {**THESIS, "text": half}}),
                (["note"], "edge", "r", {"dst": "c", "kind": "mention", "fields": {"title": "t", "note": [half]}})):
            with self.subTest(op=op, names=names):
                self.refused("shape", names, op, nid, **more)
        transfer.export_graph(os.path.join(self.h, "export.json"), home=self.h)

    def test_a_whole_pair_and_an_escape_that_is_words_land(self):
        self.pair()
        self.w("item", "r", kind="note", fields={"body": {"section": "thesis", "body": "a lamp \U0001f4a1"}})
        self.w("set", "r", fields={"question": "what is \\ud800"})
        transfer.export_graph(os.path.join(self.h, "export.json"), home=self.h)


class T7Side(Base):
    def test_an_ai_s_answer_on_a_user_s_node_keeps_its_mark(self):
        """A null side is the node's: an AI's answer without its mark would be read as the user's words."""
        self.pair()
        ai = kit.actor("ai-work")
        for more in ({}, {"side": None}):                 # unmarked it is the user's, which no kind of the AI writes
            with self.assertRaisesRegex(Refused, "may not write user"):
                core.write([{"op": "thesis", "node": "r", "ord": 1, "if_seq": self.seq("r"),
                             "fields": {**THESIS, **more}}], ai, home=self.h)
        core.write([{"op": "thesis", "node": "r", "ord": 1, "if_seq": self.seq("r"),
                     "fields": {**THESIS, "side": "ai"}}], ai, home=self.h)
        with self.assertRaisesRegex(Refused, r"^thesis-shape: .*\(side\)"):
            core.write([{"op": "thesis", "node": "r", "ord": 1, "if_seq": self.seq("r"), "fields": {"side": None}}],
                       ai, home=self.h)
        self.refused("thesis-shape", ["side"], "thesis", "r", ord=1, fields={"side": None})
        self.w("thesis", "r", ord=0, fields={"side": None, "text": "other words"})     # a null that stands is given back
        self.assertEqual(self.q("SELECT ord, side FROM thesis ORDER BY ord"), [(0, None), (1, "ai")])


class T8Again(Base):
    def export(self):
        out = os.path.join(self.h, "export.json")
        transfer.export_graph(out, home=self.h)
        with open(out, "rb") as fh:
            return fh.read()

    def test_a_refused_write_is_refused_when_sent_again(self):
        self.pair()
        before = self.export()
        bad = {"op": "thesis", "node": "c", "ord": 0, "if_seq": self.seq("c"), "fields": {"title": SECRET}}
        good = {"op": "set", "node": "r", "if_seq": self.seq("r"), "fields": {"question": "asked again"}}
        with self.assertRaises(Refused) as e:
            core.write([good, bad], ME, home=self.h)     # whole or not at all
        aid = re.search(r"\(attempt (\w+)\)", str(e.exception))[1]
        with self.assertRaises(Refused):
            core.write(None, ME, retry=aid, home=self.h)
        self.assertEqual(self.q("SELECT count(*) FROM txn WHERE client_id=?", aid), [(0,)])
        self.assertEqual(self.export(), before)

    def test_an_undo_gives_the_export_back(self):
        T4Set.imported(self)
        stands = self.extra("alpha")
        for op, nid, more in (
                ("set", "alpha", {"fields": {"extra": {**stands, "hinge": None, "~theses": None, "fenced": None}}}),
                ("set", "alpha", {"fields": {"body": "42"}}),              # `rev` only rises, undone or not
                ("thesis", "alpha", {"ord": 0, "fields": {"text": "42"}}),
                ("thesis", "delta", {"ord": 0, "fields": THESIS}),
                ("edge", "beta", {"dst": "gamma", "kind": "mention", "fields": {"title": "7", "anchor": ["w"]}}),
                ("edge", "gamma", {"dst": "beta", "kind": "term", "fields": {"title": "7"}})):
            with self.subTest(op=op, nid=nid):
                before = self.export()
                ack = self.w(op, nid, **more)
                self.assertNotEqual(self.export(), before)
                core.undo(ack["seq"], ME, home=self.h)
                self.assertEqual(self.export(), before)


if __name__ == "__main__":
    unittest.main()
