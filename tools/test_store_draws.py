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
from store import ask, bound, checkcmd, core, draws, packets, paths, transfer  # noqa: E402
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
        core.write([{"op": "withdraw_node", "node": n["id"], "if_seq": n["seq"], "reason": "a made-up reason"}], self.rec,
                   home=self.h)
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
        self.place(first, actor=self.cmp)                                 # a comparer holds the side `ai`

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
            {"turn": draft, "line": "L1", "aim": self.aim1, "question": Q1, "verdict": "clear", "unkept": 1, "answers": [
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
                for a in q["answers"]:
                    self.assertEqual(bound.sha_text(a["text"]),
                                     self.q("SELECT output_sha FROM turn WHERE id=?", (a["turn"],))[0][0])
        printed = [len(json.dumps(p, sort_keys=True).encode()) + 1 for p in pages]
        self.assertTrue(all(n <= draws.PAGE_BYTES for i, n in enumerate(printed) if i != 2), printed)
        self.assertGreater(printed[2], 40000)

    def test_a_page_is_as_full_as_it_can_be(self):
        draft, ids = self.draws_of(answers=[TEXT % n for n in range(6)])
        whole = self.drawn(turn=draft)
        for limit in range(900, draws._size(whole) + 40, 97):
            with mock.patch.object(draws, "PAGE_BYTES", limit):
                pages = self.pages(turn=draft)
            self.assertEqual([a["turn"] for p in pages for q in p["questions"] for a in q["answers"]], ids)
            for p in pages:
                self.assertTrue(draws._size(p) <= limit or len(p["questions"][0]["answers"]) == 1)
        self.assertEqual(len(pages), 1)


if __name__ == "__main__":
    unittest.main()
