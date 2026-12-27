"""The draws read and one placed (store/draws.py). Made-up data; temporary PRINCIPAL_HOME; no model is called.

Run: cd tools && python3 -m unittest test_store_draws"""
import copy
import glob
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
import test_store_ask as A  # noqa: E402
from hypo import hinges, model, record  # noqa: E402
from store import ask, bound, checkcmd, core, draws, packets, paths, roles, transfer  # noqa: E402
from store.roles import Refused, Usage  # noqa: E402

MARK = "ZANZIBARMARK"
#: two spaces, a line's own spaces, blank lines and a quotation: what a reflow or a strip of its lines would change
TEXT = ("Weigh the  promise, " + MARK + ", against the harm.  \n\n\n> quoted\n  - kept as it is.\n\n"
        "Rests on: nothing earlier\nPresupposes:\n- that a promise binds %s\n- that a reason can go")
PLAIN = "An answer in words, %s.\n\nRests on: nothing earlier\nPresupposes:\n- nothing"
Q1, Q2, Q3 = A.Q1, A.Q2, A.Q3


def read(path) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


class Base(A.Base):
    def setUp(self):
        super().setUp()
        self.cmp = K.actor("comparer")
        self.rec = K.actor("ai-recorder", session="s2")
        self.root, self.one = self.r["ai-root"], self.r["ai-one"]
        self.n = 0

    def drawn(self, *a, **kw):
        return draws.drawn(self.cmp, *a, home=self.h, **kw)

    def draws_of(self, question=Q1, aim=None, answers=(TEXT % "one", TEXT % "two"), line="L1"):
        """(draft id, answer turn ids) of a question drafted, triaged and answered by the commands themselves."""
        d, _ = self.draft(question=question, aim=aim or self.aim1, line=line)
        got = ask.answer(self.sit, d["turn"], draws=len(answers), runner=A.model(answer=list(answers)), home=self.h)
        return d["turn"], [t["id"] for t in got["turns"]]

    def redraw(self, draft, text):
        return ask.draw(self.sit, draft, runner=A.model(answer=text), home=self.h)["turn"]

    def place(self, turn, actor=None, op=None):
        self.n += 1
        op = op or {"op": "place", "turn": turn}
        box, actor = {}, actor or self.rec
        payload = json.dumps({"ops": [op], "n": self.n}).encode()
        core.attempt("write", actor, payload, lambda t: box.update(draws.place(t, op, actor)), home=self.h)
        return box

    def refused(self, word, turn=None, **kw):
        """Refused by its own word, first in the words; the store as it was; no word of an answer said."""
        was = K.txn_count(self.h), self.q("SELECT count(*) FROM node")
        with self.assertRaises(Refused) as e:
            self.place(turn, **kw)
        self.assertTrue(str(e.exception).startswith(word), str(e.exception))
        self.assertNotIn(MARK, str(e.exception))
        self.assertEqual((K.txn_count(self.h), self.q("SELECT count(*) FROM node")), was)

    def node(self, rid):
        c = core.open_store(self.h, "ro")
        try:
            cur = c.execute("SELECT * FROM node WHERE rid=?", (rid,))
            return dict(zip([d[0] for d in cur.description], cur.fetchone()))
        finally:
            c.close()


class Placed(Base):
    def test_letter_for_letter_and_what_the_node_is(self):
        draft, (first, _second) = self.draws_of()
        got = self.place(first)
        sha = self.q("SELECT output_sha, question_sha FROM turn WHERE id=?", (first,))[0]
        self.assertEqual(got, {"rid": got["rid"], "turn": first, "thesis_sha": sha[0], "question_sha": sha[1]})
        title, text, state, side = self.q("SELECT title, text, state, side FROM thesis WHERE node=? AND ord=0",
                                          (got["rid"],))[0]
        self.assertEqual(text, TEXT % "one")
        self.assertEqual(bound.sha_text(text), sha[0])
        self.assertEqual((title, state, side), ("answer of record of L1/1", "in thread", "ai"))
        n = self.node(got["rid"])
        self.assertEqual((n["side"], n["kind"], n["state"], n["answerer"], n["question"], n["project"], n["root"]),
                         ("ai", "definitional", "in thread", "ai", Q1, "p1", 0))
        self.assertRegex(n["id"], r"^ai-[0-9a-f]{12}$")
        self.assertEqual(self.q("SELECT src, thesis, kind, relation FROM edge WHERE dst=?", (got["rid"],)),
                         [(self.one, 0, "term", "")])
        self.assertEqual(self.node(self.one)["seq"], n["seq"])           # the raiser is touched, as `_op_node` does

    def test_the_number_is_the_round_s(self):
        self.draws_of(question=Q2, aim=self.aim2)
        _d, (first,) = self.draws_of(answers=[TEXT % "one"])
        got = self.place(first)
        self.assertEqual(self.q("SELECT title FROM thesis WHERE node=?", (got["rid"],)), [("answer of record of L1/2",)])
        self.assertIn("came in by L1/2)", json.loads(self.node(got["rid"])["extra"])["hinge"]["question"])

    def test_the_next_packet_shows_the_answer(self):
        _d, (first, _s) = self.draws_of()
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        aim = packets.parse_aim(c, self.aim1)
        self.assertNotIn(MARK, packets.answerer_packet(c, aim, "q").text)
        c.close()
        rid = self.place(first)["rid"]
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        p = packets.answerer_packet(c, aim, "q")
        self.assertIn(f"<<< node {rid} parent {self.one} >>>\n<<< question >>>\n{Q1}\n<<< answer >>>\n{TEXT % 'one'}", p.text)
        self.assertEqual(p.ids, [first])

    def test_no_word_of_the_answer_said(self):
        _d, (first, second) = self.draws_of()
        kept, save = [], core._payload_save

        def saved(aid, payload, home):
            kept.append(payload)
            return save(aid, payload, home)
        with mock.patch.object(core, "_payload_save", saved):
            got = self.place(first)
            self.refused("placed", second)
            self.refused("placed", first)
        said = json.dumps(got).encode() + b"".join(kept) + read(paths.journal_bin(self.h))
        left = [read(p) for p in glob.glob(os.path.join(paths.payload_dir(self.h), "*"))]
        self.assertEqual((len(kept), len(left)), (3, 2))
        for word in (MARK, "Weigh", "promise", "Presupposes"):
            self.assertNotIn(word.encode(), said + b"".join(left), word)

    def test_a_hinge_that_hinges_reads(self):
        _d, (first, _s) = self.draws_of()
        _d, (none,) = self.draws_of(question=Q2, aim=self.aim2, answers=[PLAIN % "short"])
        a, b = self.place(first)["rid"], self.place(none)["rid"]
        G = self.export()
        for rid, words in ((a, ["that a promise binds one", "that a reason can go"]), (b, [])):
            raw = next(q for q in G["questions"] if q["id"] == self.node(rid)["id"])
            r = model._Reader()
            q = model.Question.read(r, raw, "q")
            self.assertEqual(r.problems, [])
            self.assertEqual([(h.words, h.justified_by) for h in hinges.read(q)], [(w, None) for w in words])
            self.assertTrue(q.hinge.question.strip() and q.hinge.thesis.startswith("model: stub-model"), q.hinge)
            self.assertEqual(sorted(raw["hinge"]), ["question", "thesis"])

    def export(self):
        d = tempfile.mkdtemp(prefix="draws-")
        self.addCleanup(shutil.rmtree, d, True)
        transfer.export_graph(os.path.join(d, "g.json"), home=self.h)
        with open(os.path.join(d, "g.json"), encoding="utf-8") as fh:
            return json.load(fh)

    def test_its_undo_is_refused_and_a_withdrawal_mends_it(self):
        _d, (first, _s) = self.draws_of()
        rid = self.place(first)["rid"]
        n = self.node(rid)
        with self.assertRaisesRegex(Refused, "withdraw it instead"):
            core.undo(n["seq"], self.rec, home=self.h)
        self.assertEqual(self.node(rid), n)
        core.write([{"op": "withdraw_node", "node": n["id"], "if_seq": n["seq"], "reason": "a made-up reason"},
                    {"op": "unedge", "src": "ai-one", "if_seq": self.node(self.one)["seq"], "dst": n["id"], "kind": "term"}],
                   K.actor("ai-work"), home=self.h)
        self.assertNotEqual(self.place(first)["rid"], rid)               # withdrawn, it is no longer `placed`

    def test_through_core_write(self):
        _d, (first, _s) = self.draws_of()
        ack = core.write([{"op": "place", "turn": first}], self.rec, home=self.h)
        self.assertEqual(self.q("SELECT text FROM thesis WHERE title='answer of record of L1/1'"), [(TEXT % "one",)])
        self.assertNotIn(MARK, json.dumps(ack))


class NotPlaced(Base):
    def test_right_and_fields(self):
        _d, (first, _s) = self.draws_of()
        for kind in ("sitting", "answerer", "recorder", "bootstrap"):
            self.refused("kind '%s' may not write ai" % kind, first, actor=K.actor(kind))
        for more in ({"title": MARK}, {"kind": "root"}, {"parent": "ai-root"}, {"owner": "x"}, {MARK: 1}):
            self.refused("place takes", op={"op": "place", "turn": first, **more})
        for turn in (None, "", 3, ["t"]):
            self.refused("place takes", op={"op": "place", "turn": turn})
        self.refused("place takes", op={"op": "place"})
        self.place(first, actor=self.rec)

    def test_no_turn(self):
        draft, (first, _s) = self.draws_of()
        self.refused("no-turn", draft)
        self.refused("no-turn", first[:-1])

    def test_not_of_record(self):
        _d, (first, second) = self.draws_of()
        self.refused("not-of-record", second)
        self.put(lambda t: t.put("turn", {"id": first}, {"kept": 0}), "unkept")
        self.refused("not-of-record", first)
        self.place(second)

    def test_placed(self):
        draft, (first, second) = self.draws_of()
        rid = self.place(first)["rid"]
        self.refused("placed", first)
        self.refused("placed", second)
        # a redraw on the node itself: no twin below it
        nid = self.node(rid)["id"]
        self.put(lambda t: t.put("turn", {"id": draft}, {"meta": {"line": "L1", "origin": "questioner",
                                                                  "aim": f"node:{rid}:unsettled"}}), "aim")
        again = self.redraw(draft, TEXT % "three")
        self.assertEqual(self.q("SELECT node FROM turn WHERE id=?", (again,)), [(rid,)])
        self.refused("placed", again)
        self.assertEqual(self.q("SELECT count(*) FROM node WHERE question=?", (Q1,)), [(1,)], nid)

    def test_the_same_question_on_another_node_is_not_placed_there(self):
        self.ai_question("ai-two", Q1)
        _d, (first, _s) = self.draws_of()                                 # drawn under ai-one; ai-two is no child of it
        self.assertEqual(self.q("SELECT node FROM turn WHERE id=?", (first,)), [(self.one,)])
        self.place(first)

    def test_imported(self):
        _d, (first, second) = self.draws_of()
        self.put(lambda t: t.put("turn", {"id": first}, {"node": None, "meta": {"origin": "imported", "line": "L1"}}), "i")
        self.put(lambda t: t.put("turn", {"id": second}, {"node": None, "meta": {}}), "j")
        self.refused("imported", first)
        self.refused("imported", second)                                  # `import-turns` keeps no meta

    def test_leaked(self):
        _d, (first, _s) = self.draws_of()
        self.put(lambda t: bound.move_verdict(t, bound.sha_text(Q1), "leak"), "leak")
        self.refused("leaked", first)

    def test_parents(self):
        _d, (user,) = self.draws_of(aim=f"new:{self.alpha}:topic", answers=[TEXT % "u"])
        self.refused("parent-side", user)
        _d, (none,) = self.draws_of(question=Q2, aim=f"node:{self.r['beta']}:unsettled", answers=[TEXT % "n"])
        self.assertEqual(self.q("SELECT node FROM turn WHERE id=?", (none,)), [(None,)])
        self.refused("no-parent", none)
        _d, (gone,) = self.draws_of(question=Q3, aim=f"node:{self.r['gamma']},{self.r['ai-two']}:divergent",
                                    answers=[TEXT % "g"])
        self.put(lambda t: t.put("node", {"rid": self.r["ai-two"]}, {"state": "withdrawn"}), "gone")
        self.refused("no-parent", gone)

    def test_what_the_hinge_or_a_packet_cannot_take(self):
        """`hinges` quotes the answer where it refuses: its own words must not come through."""
        end = "\n\nRests on: nothing earlier\n"
        bad = {"no-hinge": [MARK + " and no label." + end, MARK + end + "Presupposes:\n- that " + MARK + " (as said)",
                            MARK + end + "Presupposes: a\n- " + MARK],
               "not-carried": [MARK + " <<< answer >>>" + end + "Presupposes:\n- nothing",
                               MARK + " @file" + end + "Presupposes:\n- nothing"]}
        n = 0
        for word, texts in bad.items():
            for text in texts:
                n += 1
                _d, (first,) = self.draws_of(question=f"What of the made-up matter {'abcdefgh'[n]}?", answers=[PLAIN % "x"],
                                             aim=f"new:{self.root}:topic {n}")
                # put on the turn straight: the clean run refuses some of these itself
                self.put(lambda t: t.put("turn", {"id": first}, {"output_sha": bound.put_text(t, text)}), f"text {n}")
                self.refused(word, first)


class UnBase(Base):
    """One question drawn under `ai-one`, its first answer placed: `self.rid`."""

    def setUp(self):
        super().setUp()
        self.draft1, (self.first, self.second) = self.draws_of()
        self.rid = self.place(self.first)["rid"]
        self.nid = self.node(self.rid)["id"]

    def unplace(self, rid=None, reason="drawn-again", actor=None, op=None):
        self.n += 1
        op = op or {"op": "unplace", "rid": rid or self.rid, "reason": reason}
        box, actor = {}, actor or self.rec
        core.attempt("write", actor, json.dumps({"ops": [op], "n": self.n}, default=str).encode(),
                     lambda t: box.update(draws.unplace(t, op, actor)), home=self.h)
        return box

    def state(self):
        c = core.open_store(self.h, "ro")
        try:
            return {t: c.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
                    for t in ("txn", "node", "thesis", "edge", "turn", "turn_text", "verdict")}
        finally:
            c.close()

    def barred(self, word, *a, unsaid=(), **kw):
        """Refused by its word, first in the words; the store as it was; no id, word of a node or given reason said."""
        was = self.state()
        with self.assertRaises(Refused) as e:
            self.unplace(*a, **kw)
        said = str(e.exception)
        self.assertRegex(said, "^" + word + r"\b")
        for w in (self.nid, "ai-one", Q1, MARK, *unsaid):
            self.assertNotIn(w, said)
        self.assertEqual(self.state(), was)

    def edge(self, src, dst, kind="term", thesis=0, relation="", **vals):
        self.n += 1
        self.put(lambda t: t.put("edge", {"src": src, "thesis": thesis, "kind": kind, "dst": dst, "relation": relation}, vals),
                 f"edge {self.n}")

    def set_node(self, name, **vals):
        self.n += 1
        self.put(lambda t: t.put("node", {"owner": core.DEFAULT_OWNER, "id": name}, vals), f"set {self.n}")

    def item(self, name, body):
        self.n += 1
        self.put(lambda t: t.put("item", {"node": self.r[name], "kind": "definition", "ord": 0}, {"body": json.dumps(body)}),
                 f"item {self.n}")


class DrawnAgain(UnBase):
    """A question drawn again in the same words: its new answer can be placed, and the one it replaces does not come back."""

    def words(self, rid):
        return self.q("SELECT text FROM thesis WHERE node=? AND ord=0", (rid,))[0][0]

    def of_record(self):
        return [a["turn"] for a in self.drawn(turn=self.draft1)["questions"][0]["answers"] if a["of_record"]]

    def test_the_new_answer_is_placed_and_the_old_is_not(self):
        new = self.redraw(self.draft1, TEXT % "three")
        self.assertEqual(self.of_record(), [self.first])
        self.unplace()
        self.assertEqual(self.of_record(), [new])
        for old in (self.first, self.second):
            self.refused("not-of-record", old)
        rid = self.place(new)["rid"]
        self.assertEqual(self.words(rid), TEXT % "three")
        self.assertEqual(self.of_record(), [new])
        self.unplace(rid)                                # and again
        last = self.redraw(self.draft1, TEXT % "four")
        self.refused("not-of-record", new)
        self.assertEqual(self.words(self.place(last)["rid"]), TEXT % "four")

    def test_a_later_packet_shows_the_answer_placed(self):
        """Not the first kept: that one is the withdrawn node's. A draw that is not blind is still not shown."""
        def packet():
            c = core.open_store(self.h, "ro")
            self.addCleanup(c.close)
            aim = packets.parse_aim(c, self.aim1)
            return packets.answerer_packet(c, aim, "q"), [r["row"] for r in packets.row_list(c, aim) if r["side"] == "ai"]
        self.assertEqual(packet()[0].ids, [self.first])
        self.unplace()
        new = self.redraw(self.draft1, TEXT % "three")
        self.assertEqual(packet()[0].ids, [])
        rid = self.place(new)["rid"]
        p, rows = packet()
        self.assertIn(f"<<< node {rid} parent {self.one} >>>\n<<< question >>>\n{Q1}\n<<< answer >>>\n{TEXT % 'three'}", p.text)
        self.assertNotIn(TEXT % "one", p.text)
        self.assertEqual((p.ids, rows), ([new], ["answer:" + new]))
        self.put(lambda t: t.put("turn", {"id": new}, {"blind": 0}), "not blind")
        p, rows = packet()
        self.assertEqual((p.ids, rows), ([], []))
        self.assertNotIn(TEXT % "three", p.text)

    def test_drawn_after_it_was_set_aside(self):
        self.unplace()
        got = ask.answer(self.sit, self.draft1, draws=2, runner=A.model(answer=[TEXT % "three", TEXT % "four"]), home=self.h)
        self.refused("not-of-record", self.first)
        self.assertEqual(self.words(self.place(got["turns"][1]["id"])["rid"]), TEXT % "four")

    def test_the_same_question_drafted_again(self):
        self.unplace()
        _d, (new,) = self.draws_of(answers=[TEXT % "three"])
        self.assertEqual(self.words(self.place(new)["rid"]), TEXT % "three")

    def test_with_no_new_draw_none_is_placed(self):
        self.unplace()
        self.assertEqual(self.of_record(), [])
        for old in (self.first, self.second):
            self.refused("draw-anew", old)
        self.place(self.redraw(self.draft1, TEXT % "three"))

    def test_a_chain_each_set_aside_in_its_turn(self):
        """None set aside comes back, whatever was set aside after it; and a new draw is always taken."""
        gone, rid = [self.first, self.second], self.rid
        for text in ("B", "C", "D"):
            self.unplace(rid)
            self.assertEqual(self.of_record(), [])
            for old in gone:
                self.refused("draw-anew", old)
            new = self.redraw(self.draft1, TEXT % text)
            self.assertEqual(self.of_record(), [new])
            for old in gone:
                self.refused("not-of-record", old)
            rid = self.place(new)["rid"]
            self.assertEqual(self.words(rid), TEXT % text)
            gone.append(new)

    def test_of_several_later_draws_the_newest_alone(self):
        b, c = self.redraw(self.draft1, TEXT % "B"), self.redraw(self.draft1, TEXT % "C")
        self.unplace()
        self.assertEqual(self.of_record(), [c])
        for old in (self.first, b):
            self.refused("not-of-record", old)
        self.unplace(self.place(c)["rid"])
        for old in (self.first, b, c):
            self.refused("draw-anew", old)

    def test_a_chain_of_the_same_words(self):
        """The node set aside is told apart by when it was made, not by its words alone."""
        self.unplace()
        same = self.redraw(self.draft1, TEXT % "one")
        self.unplace(self.place(same)["rid"])
        for old in (self.first, same):
            self.refused("draw-anew", old)
        self.place(self.redraw(self.draft1, TEXT % "one"))

    def test_a_chain_whose_last_was_set_aside_for_the_check(self):
        self.unplace()
        new = self.redraw(self.draft1, TEXT % "three")
        self.unplace(self.place(new)["rid"], reason="check-error")
        for old in (self.first, new):
            self.refused("draw-anew", old)

    def test_a_chain_whose_first_was_set_aside_for_the_check(self):
        self.unplace(reason="check-error")
        new = self.redraw(self.draft1, TEXT % "three")
        self.unplace(self.place(new)["rid"])
        for old in (self.first, new):
            self.refused("draw-anew", old)

    def test_one_set_aside_and_kept_no_more_still_counts(self):
        self.redraw(self.draft1, TEXT % "B")
        new = self.redraw(self.draft1, TEXT % "C")
        self.unplace()
        self.unplace(self.place(new)["rid"])
        self.put(lambda t: t.put("turn", {"id": new}, {"kept": 0}), "unkept")
        self.assertEqual(self.of_record(), [])

    def test_the_words_of_the_node_set_aside_changed_after(self):
        self.unplace()
        self.put(lambda t: t.put("thesis", {"node": self.rid, "ord": 0}, {"text": "Other words."}), "words")
        self.refused("draw-anew", self.first)

    def test_an_undo_of_the_setting_aside_gives_back_what_was_placeable(self):
        self.unplace()
        new = self.redraw(self.draft1, TEXT % "three")
        rid = self.place(new)["rid"]
        self.assertEqual(self.of_record(), [new])
        self.unplace(rid)
        self.assertEqual(self.of_record(), [])
        core.undo(self.node(rid)["seq"], self.rec, home=self.h)
        self.assertEqual(self.of_record(), [new])
        self.refused("placed", new)
        self.unplace(rid)
        self.refused("draw-anew", new)

    def test_an_undo_of_the_first_setting_aside(self):
        self.unplace()
        self.refused("draw-anew", self.first)
        core.undo(self.node(self.rid)["seq"], self.rec, home=self.h)
        self.assertEqual(self.of_record(), [self.first])
        self.unplace(reason="check-error")
        self.assertEqual(self.words(self.place(self.first)["rid"]), TEXT % "one")

    def test_the_same_words_drawn_again(self):
        self.unplace()
        new = self.redraw(self.draft1, TEXT % "one")
        self.refused("not-of-record", self.first)
        self.place(new)

    def test_only_a_kept_turn(self):
        self.unplace()
        new = self.redraw(self.draft1, TEXT % "three")
        self.put(lambda t: t.put("turn", {"id": new}, {"kept": 0}), "unkept")
        for old in (new, self.first):
            self.refused("draw-anew", old)

    def test_set_aside_for_the_check_either_is_placed(self):
        self.unplace(reason="check-error")
        new = self.redraw(self.draft1, TEXT % "three")
        self.refused("not-of-record", self.second)
        rid = self.place(new)["rid"]
        self.unplace(rid, reason="check-error")
        self.assertEqual(self.words(self.place(self.first)["rid"]), TEXT % "one")

    def test_a_blind_one_goes_before_one_that_is_not(self):
        """A question that stood after a leaked one, drawn again: no node of it stood."""
        draft, (old,) = self.draws_of(question=Q2, answers=[TEXT % "old"])
        self.put(lambda t: t.put("turn", {"id": old}, {"blind": 0}), "no longer blind")
        self.assertEqual(self.drawn(turn=draft)["questions"][0]["answers"][0]["of_record"], True)
        new = self.redraw(draft, TEXT % "new")
        self.refused("not-of-record", old)
        self.assertEqual(self.words(self.place(new)["rid"]), TEXT % "new")


    def test_a_blind_later_draw_goes_before_a_newer_one_that_is_not(self):
        self.unplace()
        b, c = self.redraw(self.draft1, TEXT % "B"), self.redraw(self.draft1, TEXT % "C")
        self.put(lambda t: t.put("turn", {"id": c}, {"blind": 0}), "not blind")
        self.refused("not-of-record", c)
        self.unplace(self.place(b)["rid"])
        self.refused("not-of-record", b)
        self.place(c)


class Unplaced(UnBase):
    def test_set_aside_and_put_back_on_a_new_node(self):
        turn, said = (self.q("SELECT * FROM turn ORDER BY id"), self.q("SELECT * FROM turn_text ORDER BY sha"),
                      self.q("SELECT * FROM verdict")), self.q("SELECT * FROM thesis WHERE node=?", (self.rid,))
        for reason, actor in (("check-error", K.actor("principal")), ("drawn-again", self.rec)):
            was = json.loads(self.node(self.rid)["extra"])
            self.assertEqual(self.unplace(reason=reason, actor=actor), {"rid": self.rid, "unplaced": True})
            n = self.node(self.rid)
            self.assertEqual((n["state"], json.loads(n["extra"])),
                             ("withdrawn", {**was, "withdrawn": {"reason": reason, "from": "in thread"}}))
            self.assertEqual(self.q("SELECT count(*) FROM edge WHERE dst=?", (self.rid,)), [(0,)])
            self.assertEqual(self.node(self.one)["seq"], n["seq"])
            self.assertEqual(self.q("SELECT max(seq) FROM txn"), [(n["seq"],)])            # both halves in one write
            self.assertEqual(self.q("SELECT * FROM thesis WHERE node=?", (self.rid,)), said)
            self.assertEqual((self.q("SELECT * FROM turn ORDER BY id"), self.q("SELECT * FROM turn_text ORDER BY sha"),
                              self.q("SELECT * FROM verdict")), turn)
            if reason == "drawn-again":
                self.refused("draw-anew", self.first)
                break
            again = self.place(self.first)["rid"]
            self.assertNotEqual(again, self.rid)
            self.rid = again
            said = self.q("SELECT * FROM thesis WHERE node=?", (again,))

    def test_its_undo_brings_the_node_and_the_term_back(self):
        was = self.node(self.rid), self.q("SELECT * FROM edge WHERE dst=?", (self.rid,))
        self.unplace()
        core.undo(self.node(self.rid)["seq"], self.rec, home=self.h)
        now = self.node(self.rid), self.q("SELECT * FROM edge WHERE dst=?", (self.rid,))
        for n in (was[0], now[0]):
            n.pop("seq"), n.pop("rev")
        self.assertEqual(now, was)

    def test_what_it_takes(self):
        for more in ({"node": self.nid}, {"by": "thesis:1:0"}, {"text": MARK}, {MARK: 1}, {"if_seq": 1}):
            self.barred("unplace takes", op={"op": "unplace", "rid": self.rid, "reason": "drawn-again", **more})
        for rid in (None, str(self.rid), True, 1.0, -1, 2 ** 63, [self.rid], self.nid):
            self.barred("unplace takes", op={"op": "unplace", "rid": rid, "reason": "drawn-again"})
        self.barred("unplace takes", op={"op": "unplace", "rid": self.rid})
        self.barred("unplace takes", op={"op": "unplace", "reason": "drawn-again"})

    def test_who(self):
        for kind in [*roles.KINDS, None]:
            if kind not in ("ai-recorder", "principal"):
                with self.subTest(kind=kind):
                    self.barred("kind", actor=K.actor(kind))
        self.unplace(actor=K.actor("principal"))

    def test_a_reason_off_the_list(self):
        for word in ("users-word", "user's word", "leaked ", "Leaked", MARK, "", None, 1, ["leaked"], {"leaked": 1}):
            self.barred("reason", op={"op": "unplace", "rid": self.rid, "reason": word},
                        unsaid=[word] if isinstance(word, str) and word.strip() not in ("", "leaked") else [])

    def test_leaked_only_where_the_question_is_marked_so(self):
        self.barred("not-leaked", reason="leaked")
        self.put(lambda t: bound.move_verdict(t, bound.sha_text(Q1), "leak"), "leak")
        self.unplace(reason="leaked")
        self.assertEqual(self.q("SELECT state FROM verdict"), [("leak",)])

    def test_no_node(self):
        self.barred("no-node", 999999)
        for name in ("alpha", "trad"):                                    # its side is not told
            self.barred("no-node", self.r[name], unsaid=(name, "side user", "tradition"))

    def test_withdrawn(self):
        self.unplace()
        self.barred("withdrawn")

    def test_placed_is_told_by_the_record(self):
        self.barred("not-placed", self.r["ai-two"])
        # by hand, with every mark a placed node carries
        self.set_node("ai-two", extra={"fenced": True, "tab": "ai-two", "hinge": {"question": "nothing", "thesis": "x"}})
        self.barred("not-placed", self.r["ai-two"])
        # an imported one, its answer imported with it and naming the same words
        def imported(t, meta):
            t.put("node", {"rid": self.r["ai-two"]}, {"question": Q3})
            t.put("thesis", {"node": self.r["ai-two"], "ord": 0}, {"text": TEXT % "imp"})
            bound.insert_turn(t, kind="answer", node=None, question_sha=bound.put_text(t, Q3), packet=[],
                              output_sha=bound.put_text(t, TEXT % "imp"), session="kit", meta=meta)
        self.put(lambda t: imported(t, {"origin": "imported", "line": "L1"}), "imp")
        self.put(lambda t: imported(t, {}), "imp2")
        self.barred("not-placed", self.r["ai-two"])
        # a placed one changed since, and one whose turn is no longer kept
        text = self.q("SELECT text FROM thesis WHERE node=? AND ord=0", (self.rid,))[0][0]
        for tbl, key, col, new, old in (("thesis", {"node": self.rid, "ord": 0}, "text", text + " And more.", text),
                                        ("node", {"rid": self.rid}, "question", Q2, Q1),
                                        ("turn", {"id": self.first}, "kept", 0, 1)):
            with self.subTest(col=col):
                self.put(lambda t: t.put(tbl, key, {col: new}), "to " + col)
                self.barred("not-placed")
                self.put(lambda t: t.put(tbl, key, {col: old}), "back " + col)
        self.unplace()

    def test_one_made_by_hand_of_a_kept_turn_s_words_is_not_placed(self):
        """The same question and answer, letter for letter, and every mark of a placed one: the write that made it tells."""
        extra = {k: v for k, v in json.loads(self.node(self.rid)["extra"]).items() if k != "tab"}
        seq = self.node(self.one)["seq"]
        got = core.write([{"op": "node", "id": "ai-hand", "raiser": "ai-one", "if_seq": seq, "title": "answer of record of L1/1",
                           "fields": {"question": Q1, "state": "in thread", "answerer": "ai", "extra": extra}}],
                         K.actor("ai-work"), home=self.h)
        text, title = self.q("SELECT text, title FROM thesis WHERE node=? AND ord=0", (self.rid,))[0]
        rid = self.q("SELECT rid FROM node WHERE id='ai-hand'")[0][0]
        core.write([{"op": "thesis", "node": "ai-hand", "ord": 0, "if_seq": got["seq"], "fields": {
            "title": title, "text": text, "state": "in thread", "assent": "none"}}], K.actor("ai-work"), home=self.h)
        self.barred("not-placed", rid)
        # nor with an edge that carries the note, made in another write than the node
        self.put(lambda t: t.put("edge", {"src": self.r["ai-two"], "thesis": 0, "kind": "term", "dst": rid, "relation": ""},
                                 {"note": draws.EDGE_NOTE}), "note")
        self.barred("not-placed", rid)
        self.unplace()

    def test_one_made_by_hand_in_the_write_that_placed_another(self):
        _d, (other,) = self.draws_of(question=Q2, aim=f"new:{self.one}:topic", answers=[PLAIN % "short"])
        core.write([{"op": "place", "turn": other},
                    {"op": "node", "id": "ai-hand", "raiser": "ai-two", "if_seq": self.node(self.r["ai-two"])["seq"],
                     "fields": {"question": Q1}},
                    {"op": "thesis", "node": "ai-hand", "ord": 0, "if_seq": self.q("SELECT max(seq) + 1 FROM txn")[0][0],
                     "fields": {"title": "t", "text": TEXT % "one", "state": "in thread", "assent": "none"}}],
                   K.actor("ai-work"), home=self.h)
        self.barred("not-placed", self.q("SELECT rid FROM node WHERE id='ai-hand'")[0][0])

    def test_of_two_terms_at_one_ord_the_fields_are_the_first_s(self):
        """As an export reads them: they go with the first, and stay where the second goes."""
        _d, (other,) = self.draws_of(question=Q2, aim=f"new:{self.one}:topic", answers=[PLAIN % "short"])
        low = self.place(other)["rid"]
        at = self.q("SELECT ord FROM edge WHERE dst=?", (self.rid,))[0][0]
        self.put(lambda t: t.put("edge", {"src": self.one, "thesis": 0, "kind": "term", "dst": low, "relation": ""},
                                 {"ord": at}), "one ord")
        extra = {"~theses": {"0": {"fields": {f"term:{at}": {"x": 1}}}}}
        self.set_node("ai-one", extra=extra)
        self.unplace(low)
        self.assertEqual(json.loads(self.node(self.one)["extra"]), extra)
        self.unplace()
        self.assertEqual(json.loads(self.node(self.one)["extra"]), {"~theses": {"0": {"fields": {}}}})

    def test_moved_under_another_it_is_still_a_placed_one(self):
        self.put(lambda t: t.drop("edge", {"src": self.one, "thesis": 0, "kind": "term", "dst": self.rid, "relation": ""}), "off")
        self.edge(self.r["ai-two"], self.rid, title="moved")
        self.unplace()

    def test_a_withdrawn_raiser_loses_the_term_and_no_more(self):
        """Its withdrawal undone after, it leads to no withdrawn node; and that undo is not barred. No write now withdraws
        a node over a living child: this one is of an older store."""
        n = self.node(self.one)
        off = [{"op": "withdraw_node", "node": "ai-one", "if_seq": n["seq"], "reason": "a made-up reason"},
                    {"op": "unedge", "src": "ai-root", "if_seq": self.node(self.root)["seq"], "dst": "ai-one", "kind": "term"}]
        with self.assertRaisesRegex(Refused, "^one-root: "):
            core.write(off, K.actor("ai-work"), home=self.h)
        with mock.patch.object(core, "_left_sound", core._none_left_raised):
            core.write(off, K.actor("ai-work"), home=self.h)
        was = self.node(self.one)
        self.unplace(reason="check-error")
        self.assertEqual(self.node(self.one), was)
        self.assertEqual(self.q("SELECT count(*) FROM edge WHERE dst=?", (self.rid,)), [(0,)])
        core.undo(was["seq"], K.actor("ai-work"), home=self.h)
        self.assertEqual(self.node(self.one)["state"], n["state"])
        self.place(self.first)

    def test_a_withdrawn_node_s_rows_but_an_ai_raiser_s_term_stay(self):
        """The user's side is not changed, nor a mention, though the node that holds them is withdrawn."""
        self.edge(self.r["alpha"], self.rid)
        self.edge(self.r["ai-two"], self.rid, "mention")
        for name in ("alpha", "ai-two"):
            self.set_node(name, state="withdrawn")
        self.unplace()
        self.assertEqual(self.q("SELECT src, kind FROM edge WHERE dst=? ORDER BY src", (self.rid,)),
                         sorted([(self.r["alpha"], "term"), (self.r["ai-two"], "mention")]))

    def test_its_marks_taken_off_it_is_still_a_placed_one(self):
        self.set_node(self.nid, extra={}, body="another")
        self.unplace()

    def test_raises(self):
        for kind in ("term", "mention", "tradition"):
            self.edge(self.rid, self.r["trad" if kind == "tradition" else "ai-two"], kind)
            self.barred("raises")
            self.put(lambda t: t.drop("edge", {"src": self.rid, "thesis": 0, "kind": kind, "relation": "",
                                               "dst": self.r["trad" if kind == "tradition" else "ai-two"]}), "drop " + kind)
        self.edge(self.rid, self.r["ai-two"])
        self.set_node("ai-two", state="withdrawn")                        # what it led to stands no more
        self.unplace()

    def test_the_raiser_s_other_rows_stand_as_they_were(self):
        """The raiser's term goes with what stood beside it, the others keep their ord and what stood beside them."""
        _d, (other,) = self.draws_of(question=Q2, aim=f"new:{self.one}:topic", answers=[PLAIN % "short"])
        low = self.place(other)["rid"]
        ords = dict(self.q("SELECT dst, ord FROM edge WHERE src=? AND thesis=0", (self.one,)))
        self.assertNotEqual(ords[low], ords[self.rid])
        fields = {f"term:{ords[self.rid]}": {"x": 1}, f"term:{ords[low]}": {"y": 2}, f"mention:{ords[self.rid]}": {"z": 3}}
        self.set_node("ai-one", extra={"kept": 1, "~theses": {"0": {"fields": fields}}})
        rows = "SELECT * FROM edge WHERE dst<>? ORDER BY src, thesis, kind, dst"
        was = self.q(rows, (self.rid,))
        self.unplace()
        self.assertEqual(self.q(rows, (self.rid,)), was)
        self.assertEqual(self.q("SELECT count(*) FROM edge WHERE dst=?", (self.rid,)), [(0,)])
        del fields[f"term:{ords[self.rid]}"]
        self.assertEqual(json.loads(self.node(self.one)["extra"]), {"kept": 1, "~theses": {"0": {"fields": fields}}})


class Cited(UnBase):
    """Each thing that stands on a placed node bars its setting aside; of a withdrawn node's rows none does."""

    def bars(self, name):
        """What `name` holds bars it, and no longer once `name` is withdrawn."""
        self.barred("cited")
        self.set_node(name, state="withdrawn")
        self.unplace()

    def test_another_edge_in(self):
        self.edge(self.r["ai-two"], self.rid, "mention")
        self.bars("ai-two")

    def test_a_tradition_edge_in(self):
        self.edge(self.r["alpha"], self.rid, "tradition")
        self.bars("alpha")

    def test_a_mention_alone_is_no_raiser(self):
        self.put(lambda t: t.drop("edge", {"src": self.one, "thesis": 0, "kind": "term", "dst": self.rid, "relation": ""}), "off")
        self.edge(self.r["ai-two"], self.rid, "mention")
        self.bars("ai-two")

    def test_a_term_of_the_users_side_is_no_raiser(self):
        self.put(lambda t: t.drop("edge", {"src": self.one, "thesis": 0, "kind": "term", "dst": self.rid, "relation": ""}), "off")
        self.edge(self.r["alpha"], self.rid)
        self.bars("alpha")

    def test_a_second_raiser(self):
        self.edge(self.r["ai-two"], self.rid)
        self.bars("ai-two")

    def test_the_raiser_s_second_term(self):
        self.edge(self.one, self.rid, thesis=1)
        self.barred("cited")

    def test_a_hinge(self):
        for extra in ({"hinge": {"question": f"that a made-up thing holds (justified by {self.nid})", "thesis": "x"}},
                      {"hinge": {"question": "x", "parts": [{"justified_by": self.nid}]}}, {"justified_by": [self.nid]}):
            with self.subTest(extra=list(extra)):
                self.set_node("ai-two", extra=extra)
                self.barred("cited")
        self.bars("ai-two")

    def test_a_hinge_by_an_id_left_behind(self):
        self.put(lambda t: t.put("alias", {"owner": core.DEFAULT_OWNER, "old": "ai-before"}, {"new": self.nid, "seq": t.seq}), "al")
        self.unplaced_after(lambda: self.set_node("ai-two", extra={"justified_by": "ai-before"}), "ai-two")

    def unplaced_after(self, act, name):
        act()
        self.bars(name)

    def test_its_own_rows_do_not_bar_it(self):
        self.set_node(self.nid, extra={"justified_by": self.nid})
        self.put(lambda t: t.put("item", {"node": self.rid, "kind": "definition", "ord": 0},
                                 {"body": json.dumps({"word": "w", "body": "b", "question": self.nid})}), "own")
        self.unplace()

    def test_an_application_s_target(self):
        self.put(lambda t: t.put("application", {"node": self.r["ai-two"], "thesis": 0, "ord": 0},
                                 {"name": "a made-up build", "target": self.rid}), "app")
        self.bars("ai-two")

    def test_a_case(self):
        self.put(lambda t: t.put("case_node", {"owner": core.DEFAULT_OWNER, "case": "c1", "node": self.rid}, {"seq": t.seq}), "cn")
        self.barred("cited")

    def test_a_definition_s_pointer(self):
        self.item("alpha", {"word": "w", "body": "b", "question": self.nid})
        self.bars("alpha")

    def test_a_definition_s_borrowing(self):
        self.item("alpha", {"word": "w", "tradition": {"to": self.nid}})
        self.bars("alpha")

    def test_an_end_of_a_proposal_in_any_state(self):
        for i, (end, state) in enumerate((("a", "open"), ("b", "withdrawn"), ("a", "refused"), ("b", "made"))):
            with self.subTest(end=end, state=state):
                pid = {"id": "p%012x" % i}
                self.put(lambda t: t.put("proposal", pid, {"a": "ai-two", "b": "ai-two", end: self.nid, "state": state,
                                                           "seq": t.seq}), f"p{i}")
                self.barred("cited")
                self.put(lambda t: t.put("proposal", pid, {end: "ai-two"}), f"q{i}")
        self.unplace()

    def test_a_kept_answer_under_it_to_another_question(self):
        _d, (below,) = self.draws_of(question=Q2, aim=f"node:{self.rid}:unsettled", answers=[PLAIN % "short"])
        self.assertEqual(self.q("SELECT node FROM turn WHERE id=?", (below,)), [(self.rid,)])
        self.barred("cited")
        low = self.place(below)["rid"]                                    # placed, it is an edge out
        self.barred("raises")
        self.unplace(low)
        self.barred("cited")                                              # set aside, it is put back only while this stands
        self.put(lambda t: t.put("turn", {"id": below}, {"kept": 0}), "unkept")
        self.unplace()

    def test_a_redraw_of_its_own_question_does_not_bar_it(self):
        self.put(lambda t: t.put("turn", {"id": self.draft1}, {"meta": {"line": "L1", "origin": "questioner",
                                                                        "aim": f"node:{self.rid}:unsettled"}}), "aim")
        again = self.redraw(self.draft1, TEXT % "three")
        self.assertEqual(self.q("SELECT node FROM turn WHERE id=?", (again,)), [(self.rid,)])
        self.unplace()


class Checked(Base):
    """`principal check` over a store with placed nodes: no ERROR that was not there."""

    def setUp(self):
        self.h = K.home(self)
        K.settle(self.h, A.SPEC_SHA, "stub-model")
        self.sit, self.rec, self.n = K.actor("sitting"), K.actor("ai-recorder", session="s2"), 0
        with open(os.path.join(HERE, "fixtures", "valid.json"), encoding="utf-8") as fh:
            G = copy.deepcopy(json.load(fh))
        d = tempfile.mkdtemp(prefix="draws-")
        self.addCleanup(shutil.rmtree, d, True)
        for name, obj in (("g.json", G), ("root.json", [{"node": "ti-esti", "tab": None}])):
            with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                json.dump(obj, fh)
        transfer.import_graph(os.path.join(d, "g.json"), ai_root=os.path.join(d, "root.json"), actor=K.IMPORTER, home=self.h)
        self.put(lambda t: t.put("line", {"owner": core.DEFAULT_OWNER, "id": "L1"}, {"state": "open", "seq": t.seq}), "L1")
        self.top = self.q("SELECT rid FROM node WHERE id='ti-esti'")[0][0]

    def errors(self):
        got = checkcmd.check(K.actor("principal"), ["--json", "--no-readings"], home=self.h)
        text = json.loads(got["text"])
        return sorted((f["check"], f["question"] or "", f["message"]) for f in text["findings"]
                      if f["severity"] == "ERROR"), got["errors"]

    def test_no_error_added(self):
        was = self.errors()
        self.assertEqual(was, ([], 0))
        made = []
        for q, text in ((Q1, TEXT % "one"), (Q2, TEXT % "two"), (Q3, PLAIN % "short")):
            _d, (first,) = self.draws_of(question=q, aim=f"new:{self.top}:topic of {q}", answers=[text])
            made.append(self.place(first)["rid"])
            self.assertEqual(self.errors(), was)
        _d, (below,) = self.draws_of(question="What is owed to a third?", aim=f"node:{made[0]}:unsettled",
                                     answers=[TEXT % "four"])
        self.place(below)                                                  # below a placed one
        self.assertEqual(self.errors(), was)

    def test_no_error_added_by_a_placement_set_aside_and_put_back(self):
        was, rids = self.errors(), []
        _d, (first,) = self.draws_of(aim=f"new:{self.top}:topic", answers=[TEXT % "one"])
        for _ in range(2):
            rids.append(self.place(first)["rid"])
            self.assertEqual(self.errors(), was)
            op = {"op": "unplace", "rid": rids[-1], "reason": "check-error"}
            core.attempt("write", self.rec, json.dumps([op, rids]).encode(), lambda t: draws.unplace(t, op, self.rec),
                         home=self.h)
            self.assertEqual(self.errors(), was)
        rids.append(self.place(first)["rid"])
        self.assertEqual(self.errors(), was)
        self.assertEqual(len(set(rids)), 3)

    def test_undone_the_store_is_as_it_was_byte_for_byte(self):
        """`unplace` and its undo: the export the same bytes, by shape; and no error at any step."""
        _d, (first,) = self.draws_of(aim=f"new:{self.top}:topic", answers=[TEXT % "one"])
        rid, low = self.place(first)["rid"], []

        def export():
            p = os.path.join(tempfile.mkdtemp(prefix="draws-"), "g.json")
            self.addCleanup(shutil.rmtree, os.path.dirname(p), True)
            transfer.export_graph(p, home=self.h)
            return read(p)

        def round_trip(name, node):
            with self.subTest(shape=name):
                was, self.n = export(), self.n + 1
                op = {"op": "unplace", "rid": node, "reason": "check-error"}
                core.attempt("write", self.rec, json.dumps([op, self.n]).encode(),
                             lambda t: draws.unplace(t, op, self.rec), home=self.h)
                self.assertNotEqual(export(), was)
                self.assertEqual(self.errors(), ([], 0))
                core.undo(self.node(node)["seq"], self.rec, home=self.h)
                self.assertEqual(export(), was)
                self.assertEqual(self.errors(), ([], 0))
        round_trip("leaf", rid)
        _d, (beside,) = self.draws_of(question=Q3, aim=f"new:{self.top}:another", answers=[PLAIN % "short"])
        self.place(beside)
        round_trip("one placed beside it", rid)
        _d, (under,) = self.draws_of(question=Q2, aim=f"new:{rid}:below", answers=[TEXT % "two"])
        low.append(self.place(under)["rid"])
        round_trip("below a placed one", low[0])
        self.redraw(_d, TEXT % "three")
        round_trip("with another draw of its question", low[0])

    def test_the_edge_says_no_reader_chose_its_sentence(self):
        opening = "A relationship that continues is not a series of errands."
        # a question that says the opening again is not hung on it
        for q, on in ((Q1, True), ("Is it so that a relationship that continues is not a series of errands.", False)):
            _d, (first,) = self.draws_of(question=q, aim=f"new:{self.top}:topic of {q}", answers=[TEXT % "x"])
            rid = self.place(first)["rid"]
            anchor, title, note = self.q("SELECT anchor, title, note FROM edge WHERE dst=?", (rid,))[0]
            (said,) = json.loads(anchor)
            self.assertEqual(said == opening, on, said)
            self.assertIn(said, self.q("SELECT text FROM thesis WHERE node=? AND ord=0", (self.top,))[0][0])
            self.assertIn("no reader chose", note)
            self.assertTrue(title.startswith("answer of record of L1/"))
            self.assertEqual(self.errors(), ([], 0))

    def test_a_sentence_another_edge_holds_a_part_of_is_not_taken(self):
        to = self.q("SELECT dst FROM edge WHERE src=? AND thesis=0 AND kind='term' ORDER BY ord", (self.top,))[0][0]
        self.put(lambda t: t.put("edge", {"src": self.top, "thesis": 0, "kind": "term", "dst": to, "relation": ""},
                                 {"anchor": json.dumps(["a series of errands"])}), "part")
        was = self.errors()
        _d, (first,) = self.draws_of(aim=f"new:{self.top}:topic", answers=[TEXT % "x"])
        rid = self.place(first)["rid"]
        self.assertNotIn("a series of errands", self.q("SELECT anchor FROM edge WHERE dst=?", (rid,))[0][0])
        self.assertEqual(self.errors(), was)

    def test_a_parent_with_no_answer_is_given_no_anchor(self):
        self.put(lambda t: [t.drop("thesis", {"node": self.top, "ord": 0})], "bare")
        _d, (first,) = self.draws_of(aim=f"new:{self.top}:topic", answers=[TEXT % "x"])
        rid = self.place(first)["rid"]
        self.assertEqual(self.q("SELECT thesis, anchor FROM edge WHERE dst=?", (rid,)), [(0, None)])


class Drawn(Base):
    def test_who(self):
        draft, _ = self.draws_of()
        for kind in ("comparer", "reviewer", "principal"):
            self.assertTrue(draws.drawn(K.actor(kind), turn=draft, home=self.h)["ok"])
        for kind in ("sitting", "ai-recorder", "dictate", "answerer", "ai-work", None):
            with self.assertRaisesRegex(Refused, "may not run drawn"):
                draws.drawn(K.actor(kind), turn=draft, home=self.h)

    def test_a_draft_and_a_line(self):
        draft, (first, second) = self.draws_of()
        self.put(lambda t: t.put("turn", {"id": second}, {"kept": 0}), "unkept")
        third = self.redraw(draft, TEXT % "three")
        other, (fourth,) = self.draws_of(question=Q2, aim=self.aim2, answers=[PLAIN % "short"])
        was = K.txn_count(self.h), K.log_rows(self.h)
        got = self.drawn(turn=draft)
        self.assertEqual(got, {"ok": True, "questions": [
            {"turn": draft, "line": "L1", "aim": self.aim1, "question": Q1, "question_sha": bound.sha_text(Q1),
             "verdict": "clear", "unkept": 1, "answers": [
                {"turn": first, "draw_index": 1, "blind": 1, "of_record": True, "text": TEXT % "one"},
                {"turn": third, "draw_index": 3, "blind": 1, "of_record": False, "text": TEXT % "three"}]}]})
        whole = self.drawn(line="L1")
        self.assertEqual([q["turn"] for q in whole["questions"]], [draft, other])
        self.assertEqual(whole["questions"][0], got["questions"][0])
        self.assertEqual([a["turn"] for a in whole["questions"][1]["answers"]], [fourth])
        self.assertEqual((K.txn_count(self.h), K.log_rows(self.h)), was)

    def test_a_store_that_is_behind_says_so_within_its_pages(self):
        draft, ids = self.draws_of(answers=[TEXT % n for n in range(6)])
        self.assertNotIn("of", self.drawn(turn=draft))
        record.set_made_up(self.h, "files")
        whole = self.drawn(turn=draft)
        self.assertEqual(whole["of"], "the store, which is behind the notebook")
        for limit in range(900, draws._size(whole) + 40, 97):
            with mock.patch.object(draws, "PAGE_BYTES", limit):
                pages = self.pages(turn=draft)
            for p in pages:
                self.assertEqual(p["of"], whole["of"])
                self.assertTrue(draws._size(p) <= limit or len(p["questions"][0]["answers"]) == 1)

    def test_of_record_as_the_packet_tells_it_after_a_placement(self):
        draft, (first, _s) = self.draws_of()
        rid = self.place(first)["rid"]
        self.put(lambda t: t.put("turn", {"id": draft}, {"meta": {"line": "L1", "origin": "questioner",
                                                                  "aim": f"node:{rid}:unsettled"}}), "aim")
        again = self.redraw(draft, TEXT % "three")
        self.assertEqual({a["turn"] for a in self.drawn(turn=draft)["questions"][0]["answers"] if a["of_record"]}, {first})
        self.assertNotEqual(again, first)

    def test_leaked_is_shown(self):
        draft, _ = self.draws_of()
        self.put(lambda t: bound.move_verdict(t, bound.sha_text(Q1), "leak"), "leak")
        q = self.drawn(turn=draft)["questions"][0]
        self.assertEqual((q["verdict"], q["question"], len(q["answers"])), ("leak", Q1, 2))

    def test_what_is_not_there_is_said(self):
        draft, (first, _s) = self.draws_of()
        for kw in ({"turn": first}, {"turn": draft[:-1]}, {"line": "L9"}, {"line": "L"}, {"turn": draft, "start": 3}):
            with self.assertRaises(Refused):
                self.drawn(**kw)
        for kw in ({}, {"turn": draft, "line": "L1"}, {"turn": draft, "start": 0}, {"turn": draft, "start": True}):
            with self.assertRaises(Usage):
                self.drawn(**kw)
        self.put(lambda t: t.put("line", {"owner": core.DEFAULT_OWNER, "id": "L2"}, {"state": "open", "seq": t.seq}), "L2")
        self.assertEqual(self.drawn(line="L2"), {"ok": True, "questions": []})
        self.assertNotIn("imported", self.drawn(line="L1"))
        self.put(lambda t: bound.insert_turn(t, kind="answer", node=None, question_sha="0" * 64, packet=[],
                                             output_sha="1" * 64, session="kit", meta={"origin": "imported", "line": "L2"}),
                 "imp")
        self.assertEqual(self.drawn(line="L2"), {"ok": True, "questions": [], "imported": 1})

    def pages(self, **kw):
        out, start = [], 1
        while True:
            got = self.drawn(start=start, **kw)
            out.append(got)
            if "next" not in got:
                return out
            self.assertGreater(got["next"], start)
            start = got["next"]

    def test_pages_stop_at_a_whole_answer(self):
        def text(n, size):
            return ("é" * (size // 6)) + f" answer {n}\n\nRests on: nothing earlier\nPresupposes:\n- nothing"
        # printed, an accented letter is six bytes: counted in characters all of these would fit one page
        d1, a1 = self.draws_of(answers=[text(1, 9000), text(2, 9000), text(3, 9000)])
        bare, _ = self.draft(question=Q3, aim=self.aim3)
        d2, a2 = self.draws_of(question=Q2, aim=self.aim2, answers=[text(4, 40000), text(5, 100)])
        pages = self.pages(line="L1")
        got = [[(q["turn"], [a["turn"] for a in q["answers"]]) for q in p["questions"]] for p in pages]
        self.assertEqual(got, [[(d1, a1[:2])], [(d1, a1[2:]), (bare["turn"], [])], [(d2, a2[:1])], [(d2, a2[1:])]])
        self.assertEqual([p.get("next") for p in pages], [3, 5, 6, None])
        for p in pages:
            for q in p["questions"]:
                self.assertEqual(q["question_sha"], bound.sha_text(q["question"]))         # on both pages of one cut in two
                for a in q["answers"]:
                    self.assertEqual(bound.sha_text(a["text"]),
                                     self.q("SELECT output_sha FROM turn WHERE id=?", (a["turn"],))[0][0])
        printed = [len(json.dumps(p, sort_keys=True).encode()) + 1 for p in pages]
        self.assertTrue(all(n <= draws.PAGE_BYTES for i, n in enumerate(printed) if i != 2), printed)
        self.assertGreater(printed[2], 40000)

    def test_a_page_is_as_full_as_it_can_be(self):
        draft, ids = self.draws_of(answers=[TEXT % n for n in range(6)])
        whole = self.drawn(turn=draft)
        for limit in (*range(900, draws._size(whole) + 40, 97), draws._size(whole) + 40):
            with mock.patch.object(draws, "PAGE_BYTES", limit):
                pages = self.pages(turn=draft)
            self.assertEqual([a["turn"] for p in pages for q in p["questions"] for a in q["answers"]], ids)
            for p in pages:
                self.assertTrue(draws._size(p) <= limit or len(p["questions"][0]["answers"]) == 1)
        self.assertEqual(len(pages), 1)


if __name__ == "__main__":
    unittest.main()
