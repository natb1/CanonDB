"""No write and no undo lands that leaves a structural ERROR in the graph (store/sound.py, core.py `_left_sound`): each way
to a living node with no raiser, or to a second root, refused by its word with nothing written; that what stood before is no
bar; and that the rule says what `principal check` says. Made-up data and temporary homes only."""
import json
import random
import re
import sqlite3
import unittest
from unittest import mock

import store_testkit as kit
from store import checkcmd, core, paths, sound
from store.roles import Actor, Refused

ME = kit.actor("principal")
AI_WORK = Actor(kind="ai-work", session="s1", agent_id="h1")
RECORDER = Actor(kind="recorder", session="s1", agent_id="r1")
SITTING = Actor(kind="sitting", session="s1")
WORDS = "Some first words. More of them."
THESIS = {"title": "a title", "text": WORDS, "state": "held", "assent": "none"}
OLD = "a node of before the rule"


class Base(unittest.TestCase):
    """R -> A -> B on the AI's side, each with an answer, and the check with no structural ERROR over them."""
    SIDE, WHO, OF = "ai", AI_WORK, {"project": "p"}

    def setUp(self):
        self.h = kit.home(self)
        self.raw(lambda t: t.put("project", {"owner": core.DEFAULT_OWNER, "id": "p"}, {"ord": 0}))
        self.w({"op": "node", "id": "R", "root": True, "side": self.SIDE, "fields": self.f("R")})
        self.answer("R")
        for nid, up in (("A", "R"), ("B", "A")):
            self.w(self.child(nid, up))
            self.answer(nid)
        self.assertEqual(self.said(), set())

    def f(self, nid, **more):
        return {"question": f"What is {nid}?", **self.OF, **more}

    def child(self, nid, up, **more):
        return {"op": "node", "id": nid, "raiser": up, "anchor": ["Some first words."], "fields": self.f(nid), **more}

    def raw(self, apply):
        """A write by none of the ops: what an older store may hold."""
        self.raws = getattr(self, "raws", 0) + 1
        kit._attempt(self.h, "write", {"raw": self.raws}, apply)

    def q(self, sql, *a):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def at(self, op, nid, **more):
        seq = self.q("SELECT seq FROM node WHERE id=?", nid)[0][0]
        return {"op": op, "src" if op in ("edge", "unedge") else "node": nid, "if_seq": seq, **more}

    def w(self, *ops, who=ME):
        return core.write(list(ops), who, home=self.h)["seq"]

    def answer(self, nid, ord=0, **more):
        return self.w(self.at("thesis", nid, ord=ord, fields={**THESIS, "title": f"a title {ord}", **more}))

    def off(self, up, nid, **more):
        return self.at("unedge", up, dst=nid, kind="term", **more)

    def term(self, up, nid, **more):
        return self.at("edge", up, dst=nid, kind="term", fields={"title": f"What is {nid}?", "anchor": ["Some first words."]}, **more)

    def gone(self, nid, **more):
        return self.at("withdraw_node", nid, reason="made up", **more)

    def said(self):
        """{(rule, node)} of the check's own ERRORs, of the rules held here."""
        text = checkcmd.check(ME, home=self.h)["text"]
        return {(m[1], m[2]) for m in re.finditer(r"(?m)^ERROR +([\w-]+) +(\S+)", text)
                if m[1] in sound.RULES or m[1] == "withdrawn-raised"}

    def bars(self, word, act, ids=None):
        """`act` is refused by its word, and nothing is written."""
        was = self.dump()
        with self.assertRaisesRegex(Refused, "^" + word + ": ") as cm:
            act()
        if ids is not None:
            self.assertRegex(str(cm.exception), r"nothing is written \(%s\) \(attempt" % ids)
        self.assertEqual(self.dump(), was)
        self.assertEqual(self.said(), set())

    def dump(self):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return list(c.iterdump())
        finally:
            c.close()

    def without_it(self, act, rule, nid):
        """The same act where the rule is not held lands, and the check says the ERROR: so the rule is needed for it."""
        with mock.patch.object(core, "_left_sound", core._none_left_raised):
            act()
        self.assertIn((rule, nid), self.said())


class T1NoRaiser(Base):
    def test_a_node_withdrawn_over_its_child(self):
        def act():
            self.w(self.off("R", "A"), self.gone("A"), who=self.WHO)
        self.bars("one-root", act, "B")
        self.bars("one-root", lambda: self.w(self.gone("A"), self.off("R", "A"), who=self.WHO), "B")
        self.without_it(act, "one-root", "B")

    def test_a_withdrawn_node_set_to_stand_again(self):
        self.w(self.off("A", "B"), self.gone("B"), who=self.WHO)

        def act():
            self.w(self.at("set", "B", fields={"state": "held"}), who=self.WHO)
        self.bars("one-root", act, "B")
        self.without_it(act, "one-root", "B")

    def test_and_with_a_raiser_it_stands(self):
        self.w(self.off("A", "B"), self.gone("B"), who=self.WHO)
        self.w(self.at("set", "B", fields={"state": "held"}), self.term("R", "B"), who=self.WHO)
        self.assertEqual(self.said(), set())

    def test_no_set_withdraws(self):
        self.bars("set-withdrawn", lambda: self.w(self.off("A", "B"), self.at("set", "B", fields={"state": "withdrawn"}),
                                                  who=self.WHO))

    def test_its_only_term_taken_off(self):
        self.bars("one-root", lambda: self.w(self.off("A", "B"), who=self.WHO), "B")
        self.without_it(lambda: self.w(self.off("A", "B"), who=self.WHO), "one-root", "B")

    def test_a_move_in_one_write_lands_in_either_order(self):
        self.w(self.off("A", "B"), self.term("R", "B"), who=self.WHO)
        self.w(self.term("A", "B"), self.off("R", "B"), who=self.WHO)
        self.assertEqual(self.said(), set())

    def test_a_new_node_under_a_withdrawn_one(self):
        self.w(self.off("A", "B"), self.gone("B"), who=self.WHO)
        self.bars("withdrawn-raiser", lambda: self.w(self.child("N", "B"), who=self.WHO))

    def test_a_new_node_at_a_number_with_no_thesis(self):
        def act():
            self.w(self.child("N", "A", thesis=7), who=self.WHO)
        self.bars("one-root", act, "N")
        self.without_it(act, "one-root", "N")

    def test_nor_an_edge_or_an_application_there(self):
        self.bars("no-thesis", lambda: self.w(self.term("R", "B", thesis=7), who=self.WHO), "R")
        self.bars("no-thesis", lambda: self.w(self.at("application", "R", thesis=7, fields={
            "name": "a", "what": "b", "standing": "held"}), who=self.WHO), "R")
        self.w(self.term("R", "B", thesis=1),                                      # its thesis later in the same write
               self.at("thesis", "R", ord=1, fields={**THESIS, "title": "another"}) | {"if_seq": self.next()}, who=self.WHO)

    def next(self):
        return self.q("SELECT max(seq) + 1 FROM txn")[0][0]

    def test_under_a_node_with_no_answer(self):
        self.w(self.child("C", "A"))
        self.bars("one-root", lambda: self.w(self.child("D", "C"), who=self.WHO), "D")

    def test_under_a_root_with_no_answer_yet_it_is_owed(self):
        self.w({"op": "node", "id": "S", "root": True, "side": self.SIDE, "fields": self.f("S", project="q")})
        self.w(self.child("T", "S", fields=self.f("T", project="q")), who=self.WHO)
        self.assertEqual(self.said(), set())
        self.bars("one-root", lambda: self.answer("S", ord=1), "T")                # `T` hangs at 0, and would stay unraised
        self.answer("S")
        self.assertEqual(self.said(), set())

    def test_an_undo(self):
        """The write that gave `B` a second raiser, undone once the first is gone."""
        seq = self.w(self.term("R", "B"), who=self.WHO)
        self.w(self.off("A", "B"), who=self.WHO)

        def act():
            core.undo(seq, self.WHO, home=self.h)
        self.bars("one-root", act, "B")
        self.without_it(act, "one-root", "B")

    def test_an_undo_of_a_mend(self):
        self.raw(lambda t: t.drop("edge", {k: v for k, v in zip(("src", "thesis", "kind", "dst", "relation"), self.q(
            "SELECT src, thesis, kind, dst, relation FROM edge WHERE dst=(SELECT rid FROM node WHERE id='B')")[0])}))
        self.assertIn(("one-root", "B"), self.said())
        seq = self.w(self.term("R", "B"), who=self.WHO)
        self.bars("one-root", lambda: core.undo(seq, self.WHO, home=self.h), "B")

    def test_a_kind_that_does_not_make_it_so(self):
        """By a mention alone nothing is raised."""
        self.bars("one-root", lambda: self.w(self.child("N", "A", edge_kind="mention"), who=self.WHO), "N")


class T1OfTheUsers(T1NoRaiser):
    """The same acts on the user's side, by its recorder."""
    SIDE, WHO = "user", RECORDER


class T2OtherFaults(Base):
    def test_a_second_root(self):
        def act(**of):
            self.w({"op": "node", "id": "S", "root": True, "side": "ai", "fields": self.f("S", **of)}, who=AI_WORK)
        self.bars("one-root", act, "R, S")
        self.w(self.child("K", "A"))
        self.bars("one-root", lambda: self.w(self.at("set", "K", fields={"kind": "root"})), "K")
        self.bars("one-root", lambda: self.w(self.child("L", "A", fields=self.f("L", project="x")),
                                             self.child("M", "A", fields=self.f("M", project="x"))), "L, M")
        act(project="z")

    def test_a_circle(self):
        self.bars("acyclic", lambda: self.w(self.term("B", "A"), who=AI_WORK), "A, B")

    def test_a_tradition_edge_to_no_tradition(self):
        self.bars("tradition-target", lambda: self.w(self.at("edge", "B", dst="A", kind="tradition", relation="support")), "B")

    def test_a_definition_of_no_node(self):
        body = {"word": "marmalade", "body": "b", "question": "nowhere"}
        self.bars("term-target", lambda: self.w(self.at("item", "B", kind="definition", fields={"body": body})), "B")
        self.w(self.at("item", "B", kind="definition", fields={"body": {**body, "question": "A"}}))

    def test_a_term_into_a_party_s_own(self):
        self.w({"op": "node", "id": "P", "root": True, "side": "tradition",
                "fields": self.f("P", project="t", party="One party")})
        self.bars("tradition-isolated", lambda: self.w(self.term("A", "P")), "A, P|A|P")

    def test_a_tab_two_nodes_have(self):
        self.bars("unique-ids", lambda: self.w(self.at("set", "B", fields={"extra": {"tab": "A"}})), "A, B")

    def test_the_first_rule_s_word_and_no_other_side_s_id(self):
        self.w({"op": "node", "id": "U", "root": True, "side": "user", "fields": self.f("U", project="u")})
        self.answer("U")
        with self.assertRaises(Refused) as cm:           # a user's node made to stand in the AI's project
            self.w({"op": "node", "id": "V", "raiser": "U", "fields": self.f("V")}, who=RECORDER)
        self.assertRegex(str(cm.exception), r"^one-root: .*nothing is written(?: \(V\))? \(attempt")


class T3WhatStood(Base):
    def test_an_old_fault_bars_no_other_write_and_no_mend(self):
        """Three nodes unraised and a circle from before: each is mended by itself, whatever is left."""
        def apply(t):
            for i in ("X", "Y", "Z"):
                t.put("node", {"owner": core.DEFAULT_OWNER, "id": i}, {
                    "side": "ai", "project": "p", "kind": "definitional", "state": "held", "question": OLD, "pressure": "0",
                    "body": i, "extra": {"tab": i}, "seq": t.seq})
                t.put("thesis", {"node": t.node(core.DEFAULT_OWNER, i)["rid"], "ord": 0}, THESIS)
            y, z = (t.node(core.DEFAULT_OWNER, i)["rid"] for i in "YZ")
            for src, dst in ((y, z), (z, y)):
                t.put("edge", {"src": src, "thesis": 0, "kind": "term", "dst": dst, "relation": ""},
                      {"title": "t", "anchor": '["Some first words."]'})
        self.raw(apply)
        self.assertLessEqual({("one-root", "X"), ("acyclic", "Y")}, self.said())
        self.w(self.child("N", "A"), who=AI_WORK)
        self.w(self.at("set", "X", fields={"kind": "empirical"}), who=AI_WORK)
        self.w(self.off("Z", "Y"), self.term("A", "Y"), who=AI_WORK)               # out of the circle, X as it was
        self.assertEqual({n for r, n in self.said()}, {"X", "-"})
        self.bars_beside("one-root", lambda: self.w(self.off("Y", "Z"), who=AI_WORK))
        self.w(self.term("A", "X"), who=AI_WORK)
        self.assertEqual(self.said(), set())

    def bars_beside(self, word, act):
        with self.assertRaisesRegex(Refused, "^" + word):
            act()

    def test_a_document_of_the_graph_that_cannot_be_read_bars_no_write(self):
        for body in ("[1]", "not json", '{"unread": 5}', '{"unread": [5, {"name": 3}]}'):
            self.raw(lambda t: t.put("doc", {"owner": core.DEFAULT_OWNER, "kind": "graph", "id": "top"}, {"body": body}))
            with self.subTest(body):
                self.w(self.at("set", "B", fields={"question": "asked again " + body}))
                self.bars_beside("one-root", lambda: self.w(self.off("A", "B")))

    def test_a_node_whose_raiser_s_tab_was_not_read_waits(self):
        self.raw(lambda t: t.put("doc", {"owner": core.DEFAULT_OWNER, "kind": "graph", "id": "top"}, {
            "body": json.dumps({"unread": [{"name": "far", "project": "p", "raises": ["B"]}]})}))
        self.w(self.off("A", "B"))
        self.assertEqual(self.said(), set())


class T4Dropped(Base):
    """A thesis is dropped once nothing stands at it."""

    def apply_one(self, nid="A", ord=0):
        self.w(self.at("application", nid, thesis=ord, fields={"name": "old-app", "what": "a file", "standing": "held"}))

    def drop(self, nid="A", ord=0):
        return self.at("thesis", nid, ord=ord, drop=True)

    def test_not_over_an_edge_or_an_application(self):
        self.bars("thesis-stands-under", lambda: self.w(self.drop(), who=AI_WORK))
        self.apply_one("B")
        self.bars("thesis-stands-under", lambda: self.w(self.drop("B"), who=AI_WORK))
        self.bars("thesis-stands-under", lambda: self.w(self.drop("B"), self.at("thesis", "B", ord=0, fields=THESIS)))
        self.assertEqual(self.q("SELECT count(*) FROM application"), [(1,)])

    def test_and_the_next_there_takes_nothing_over(self):
        self.apply_one("B")
        seq = self.q("SELECT max(seq) + 1 FROM txn")[0][0]
        self.w(self.at("application", "B", thesis=0, ord=0, drop=True), {**self.drop("B"), "if_seq": seq}, who=AI_WORK)
        self.answer("B", text="Wholly other words.")
        q = next(q for q in self.export() if q["id"] == "B")
        self.assertEqual([(t["text"], t["terms"], t["applications"]) for t in q["theses"]], [("Wholly other words.", [], [])])

    def export(self):
        from store import transfer
        c = core.open_store(self.h, "ro")
        try:
            return transfer._graph(c)[0]["questions"]
        finally:
            c.close()

    def test_what_the_import_kept_of_it_goes_and_an_undo_brings_it_back(self):
        self.answer("B", ord=1)
        self.raw(lambda t: t.put("node", {"owner": core.DEFAULT_OWNER, "id": "B"}, {
            "extra": {"tab": "B", "~theses": {"0": {"extra": {"odd": 1}}, "1": {"extra": {"odd": 2}}}}}))
        was = self.export()
        core.undo(self.w(self.drop("B", 1), who=AI_WORK), AI_WORK, home=self.h)
        self.assertEqual(self.export(), was)
        self.w(self.drop("B", 1), who=AI_WORK)
        self.answer("B", ord=1)
        self.assertEqual([t.get("odd") for t in next(q for q in self.export() if q["id"] == "B")["theses"]], [1, None])


class T5SameAsTheCheck(Base):
    def test_every_rule_is_one_of_the_check_s_and_has_its_words(self):
        from hypo import spec
        self.assertLessEqual(set(sound.RULES), {c.id for c in spec.CHECKS if c.severity == spec.ERROR})
        self.assertEqual(set(sound.SAID), set(sound.RULES) | {"no-thesis"})

    def test_the_nodes_are_not_gone_through_once_for_each(self):
        """`Graph.by_id` goes through every node: called for each, a write of a large graph takes seconds."""
        from hypo import model

        def calls():
            c = core.open_store(self.h, "ro")
            try:
                with mock.patch.object(model.Graph, "by_id", autospec=True, side_effect=model.Graph.by_id) as by_id:
                    self.assertEqual(sound.faults(c)[0], {})
                return by_id.call_count
            finally:
                c.close()
        few = calls()
        for i in range(12):
            self.w(self.child("more%d" % i, "B"))
        self.assertEqual(calls(), few)

    def test_on_graphs_made_at_random(self):
        """Forty graphs of seven nodes, most with a fault: the bare graph gives an ERROR of a rule where the check does and
        only there, and of every node the check names."""
        dice, seen = random.Random(7), set()
        ids = [i[0] for i in self.q("SELECT id FROM node")] + ["C", "D", "E", "F"]

        def apply(t):
            rid = {}
            for i in ids:
                party = dice.choice([None] * 5 + ["One party"])
                t.put("node", {"owner": core.DEFAULT_OWNER, "id": i}, {
                    "side": "tradition" if party else dice.choice(["user", "ai"]), "party": party, "pressure": "0", "body": i,
                    "project": dice.choice(["p", "p", "p", "q", None]), "question": f"What is {i}?", "extra": {"tab": i},
                    "kind": "root" if i == "R" or not dice.randrange(6) else "definitional",
                    "state": dice.choice(["held"] * 5 + ["in thread", "withdrawn"]), "seq": t.seq})
                rid[i] = t.node(core.DEFAULT_OWNER, i)["rid"]
                key = {"node": rid[i], "ord": 0}
                t.drop("thesis", key)
                if dice.randrange(5):
                    t.put("thesis", key, THESIS)
            t.c.execute("DELETE FROM edge")
            for _ in range(9):
                src, dst = dice.sample(ids, 2)
                t.put("edge", {"src": rid[src], "thesis": 0, "kind": (kind := dice.choice(["term"] * 4 + ["mention", "tradition"])),
                               "dst": rid[dst], "relation": "support" if kind == "tradition" else ""}, {"title": "t", "anchor": '["Some first words."]'})
        self.raw(lambda t: t.put("project", {"owner": core.DEFAULT_OWNER, "id": "q"}, {"ord": 1}))
        for n in range(40):
            self.raw(apply)
            c = core.open_store(self.h, "ro")
            told = {(k[0], i) for k, ids_ in sound.faults(c)[0].items() if k[0] != "no-thesis" for i in ids_ or "-"}
            c.close()
            said = {x for x in self.said() if x[0] != "withdrawn-raised"}
            with self.subTest(n):
                self.assertEqual({r for r, _ in told}, {r for r, _ in said})
                self.assertLessEqual({x for x in said if x[1] != "-"}, told)
            seen |= {r for r, _ in said}
        self.assertLessEqual({"one-root", "acyclic", "tradition-target", "tradition-isolated", "project-order"}, seen)


if __name__ == "__main__":
    unittest.main()
