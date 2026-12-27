"""`principal grade` (store/grade.py, clean/grader.md): one opened seal graded by a clean process, in one of three
grades. Made-up data; temporary homes; no model is called (store_testkit.Stub).

Run: cd tools && python3 -m unittest test_store_grade"""
import hashlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from store import bound, clean, core, grade  # noqa: E402
from store.roles import CleanFail, Refused, Stale  # noqa: E402

OWNER = core.DEFAULT_OWNER
QUESTION = "Is a made-up errand run before the rain?"
SEALED = "Verdict: go now\nReason: the made-up path floods"
SAID = "Go now, since the made-up shop closes early."
AT = "2026-01-06T00:00:00Z"


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.r = K.seed(self.h)
        self.sit = K.actor("sitting")

    def put(self, what, apply):
        K._attempt(self.h, "import", {"seed": what}, apply)

    def q(self, sql, args=()):
        c = core.open_store(self.h, "ro")
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def seal(self, sid, body=SEALED, question=QUESTION, answer=SAID, opened=AT, own=False, kind="reader", turn=True):
        """A seal and its turn as seal-turn writes them, opened with the user's answer; `own`: case c1 names it."""
        def apply(t):
            sha = hashlib.sha256(body.encode()).hexdigest()
            t.put("seal", {"id": sid}, {"body": body, "sha256": sha, "sealed_at": "2026-01-05T00:00:00Z",
                                        "answer": answer, "opened_at": opened})
            if turn:
                bound.insert_turn(t, kind="seal", node=None, question_sha=bound.put_text(t, question), packet=[],
                                  output_sha=sha, session="s-drawer",
                                  meta={"seal": sid, "kind": kind, "packet": "view", "size": 321,
                                        "model": "drawer-model", "line": "L1"})
            if own:
                t.put("case", {"owner": OWNER, "id": "c1"}, {"seal": sid})
        self.put(sid, apply)

    def grade(self, reply="agrees", **kw):
        stub = K.Stub((reply,), **kw.pop("stub", {}))
        self.stub = stub
        return grade.grade(kw.pop("actor", self.sit), kw.pop("case", "c1"), runner=stub, home=self.h, **kw)

    def rows(self):
        return self.q("SELECT seal, target, draw, verdict_ok, reason_ok, class FROM prediction ORDER BY id")


class TGrades(Base):
    def test_each_of_the_three_stored(self):
        for i, (reply, name, v, r, cls) in enumerate((("agrees", "agrees", 1, 1, None),
                                                      ("verdict-only\n", "verdict only", 1, 0, "verdict only"),
                                                      ("diverges", "diverges", 0, 0, "diverges"))):
            self.seal(f"s{i}", own=True)
            res = self.grade(reply)
            self.assertEqual(set(res), {"ok", "case", "grade", "seq"})
            self.assertEqual((res["ok"], res["case"], res["grade"]), (True, "c1", name))
            self.assertEqual(self.rows()[-1], (f"s{i}", "user", i, v, r, cls))
        self.assertEqual(len(self.rows()), 3)

    def test_the_row_names_its_run(self):
        self.seal("s1", own=True)
        res = self.grade("verdict-only")
        turn, model, size, grader, batch, ctx = self.q(
            "SELECT turn, model, size, grader, grader_batch, context FROM prediction")[0]
        self.assertEqual(self.q("SELECT id FROM turn WHERE kind='seal'"), [(turn,)])
        self.assertEqual((model, size, grader), ("drawer-model", 321, "stub-model"))
        self.assertTrue(batch)
        ctx = json.loads(ctx)
        self.assertEqual((ctx["grade"], ctx["grader_spec"]), ("verdict only", clean.spec("grader")["sha256"]))
        self.assertEqual(self.q("SELECT kind FROM txn WHERE seq=?", (res["seq"],)), [("prediction",)])
        self.assertNotIn("made-up", json.dumps(res) + json.dumps(ctx))

    def test_a_prior_is_its_own_target(self):
        self.seal("s1", own=True, kind="prior")
        self.grade()
        self.assertEqual(self.rows()[0][1], "prior")


class TCleanFail(Base):
    def test_any_other_reply_no_row(self):
        self.seal("s1", own=True)
        before = K.txn_count(self.h)
        for reply in ("silent", "agrees diverges", "agrees\nverdict-only", "verdict only", "Agrees.", "agrees: so",
                      "The grade is agrees", ""):
            with self.assertRaises(CleanFail, msg=reply) as e:
                self.grade(reply)
            if reply.strip():
                self.assertNotIn(f"'{reply}'", str(e.exception))
        self.assertEqual((self.rows(), K.txn_count(self.h)), ([], before))

    def test_a_run_of_two_turns_no_row(self):
        self.seal("s1", own=True)
        with self.assertRaisesRegex(CleanFail, "2 model turn"):
            self.grade("agrees", stub={"turns": 2})
        self.assertEqual(self.rows(), [])


class TPacket(Base):
    def test_question_seal_answer_and_nothing_else(self):
        self.seal("s-drawn", own=True, body=SEALED + "\npredictions-read: " + "0" * 64 + " " + AT)
        self.grade()
        (system, stdin), = self.stub.prompts
        self.assertEqual(stdin, "\n".join([grade.OPENING, "", grade.Q_MARK, QUESTION, "", grade.P_MARK, SEALED, "",
                                           grade.A_MARK, SAID]) + "\n")
        for s in ("L1", "c1", "s-drawn", "s-drawer", "drawer-model", "stub-model", "view", "reader", "prior",
                  "predictions-read", "made-up situation"):
            self.assertNotIn(s, stdin)
        self.assertEqual(system, clean.spec("grader")["body"])
        for word in grade.GRADES:
            self.assertIn(f"\n{word}\n", system)

    def test_the_cases_own_words_where_the_seal_holds_none(self):
        self.seal("s1", own=True, answer=None, turn=False)               # no turn: the case's situation is the question
        self.grade()
        stdin = self.stub.prompts[0][1]
        self.assertIn(f"{grade.Q_MARK}\na made-up situation of an errand\n", stdin)
        self.assertIn(f"{grade.A_MARK}\nVerdict: go ahead\nReason: a made-up reason\n", stdin)

    def test_no_answer_of_the_user_refused(self):
        self.seal("s1", own=True, answer=None)
        self.put("draft", lambda t: t.put("case", {"owner": OWNER, "id": "c1"}, {"voice": "draft"}))
        with self.assertRaisesRegex(Refused, "the user's answer"):
            self.grade()
        self.assertEqual(self.stub.runs(), 0)

    def test_a_packets_mark_in_the_words_refused(self):
        self.seal("s1", own=True, answer="so <<< the question >>> it goes")
        with self.assertRaisesRegex(Refused, "marks a packet"):
            self.grade()
        self.assertEqual(self.stub.runs(), 0)


class TRefused(Base):
    def refused(self, why, **kw):
        with self.assertRaisesRegex(Refused, why):
            self.grade(**kw)
        self.assertEqual((self.stub.runs(), self.rows()), (0, []))

    def test_no_opened_seal(self):
        self.refused("no opened seal")                                   # no seal at all
        self.seal("s1", own=True, opened=None)
        self.refused("no opened seal")
        self.refused("no opened seal", by_draw=True)

    def test_case_and_kind(self):
        self.seal("s1", own=True)
        self.refused("no case", case="c9")
        for kind in ("grader", "recorder", "comparer", None):
            self.refused("may not run grade", actor=K.Actor(kind=kind, session="s1"))
        self.put("leak", lambda t: t.put("case", {"owner": OWNER, "id": "c1"}, {"state": "leak"}))
        self.refused("is leak")

    def test_a_case_changed_during_the_run(self):
        self.seal("s1", own=True)

        def reply(_system, _stdin):
            self.seal("s2", own=True)
            return "agrees"
        with self.assertRaises(Stale):
            self.grade(reply)
        self.assertEqual(self.rows(), [])


class TByDraw(Base):
    def test_one_draw_a_call(self):
        self.seal("s1", own=True)
        self.seal("s2", body="Verdict: wait")
        self.seal("s3", body="Verdict: unopened", opened=None)
        self.seal("s4", body="Verdict: of another", question="Is another made-up question asked?")
        self.assertEqual(self.grade("agrees", by_draw=True)["grade"], "agrees")
        self.assertEqual([r[0] for r in self.rows()], ["s1"])            # one, not all
        self.grade("diverges", by_draw=True)
        self.assertIn("Verdict: wait", self.stub.prompts[0][1])
        self.assertEqual(self.stub.runs(), 1)
        self.assertEqual([(r[0], r[2]) for r in self.rows()], [("s1", 0), ("s2", 1)])
        self.assertEqual(len(set(self.q("SELECT grader_batch FROM prediction"))), 2)
        with self.assertRaisesRegex(Refused, "every opened draw is graded"):
            self.grade(by_draw=True)

    def test_without_it_the_draw_of_record_once(self):
        self.seal("s2")
        self.seal("s1", own=True)
        self.grade()
        self.assertEqual([r[0] for r in self.rows()], ["s1"])
        with self.assertRaisesRegex(Refused, "--by-draw grades the next"):
            self.grade()
        self.assertEqual(len(self.rows()), 1)

    def test_draws_by_the_cases_question(self):
        """With no seal named by the case: those drawn on a question drafted for it (a prior's)."""
        self.seal("s1", kind="prior")

        def draft(t):
            sha = bound.sha_text(QUESTION)
            bound.insert_turn(t, kind="draft-question", node=None, question_sha=sha, packet=[], output_sha=sha,
                              meta={"origin": "case", "aim": "case:c1"}, session="kit")
        with self.assertRaisesRegex(Refused, "no opened seal"):
            self.grade()
        self.put("draft", draft)
        self.grade()
        self.assertEqual(self.rows()[0][:2], ("s1", "prior"))

    def test_an_unread_import_is_not_a_grade(self):
        self.seal("s1", own=True)
        self.put("unread", lambda t: t.put("prediction", {"id": 1}, {
            "owner": OWNER, "case": "c1", "target": "user", "seal": "s1", "draw": 0,
            "context": json.dumps({"grade": None, "source": "import"})}))
        self.grade("agrees")
        self.assertEqual([r[2:5] for r in self.rows()], [(0, None, None), (1, 1, 1)])


if __name__ == "__main__":
    unittest.main()
