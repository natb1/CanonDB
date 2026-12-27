"""Package M5: what a clean reader's question may not hold, no draft and no draw under a withdrawn node, and which of two
overlapping withdrawals the end of a turn names. Made-up data; temporary homes; no model is called (store_testkit.Stub)."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from store import ask, core, hook, journal, upacket  # noqa: E402
from store.roles import Refused  # noqa: E402
from test_store_ask import A1, Base, Q1, Q2, model  # noqa: E402
from test_store_upacket import DISGUISED  # noqa: E402

ORDINARY = "Should the garden be watered before the market on a dry Friday?"
MARK = "sealed prediction (Claude's, not the user's position): "
REPLY = "Verdict: water first\nReason: the made-up beds dry out"


class TReaderQuestion(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.r = K.seed_view(self.h)
        K._attempt(self.h, "import", {"seed": "m5"}, lambda t: [
            t.put("node", {"owner": core.DEFAULT_OWNER, "id": "clay"}, {"side": "ai", "question": "x", "seq": 1}),
            t.put("node", {"rid": self.r["a-one"]}, {"extra": json.dumps({"tab": "18829c81-made"})}),
            t.put("alias", {"owner": core.DEFAULT_OWNER, "old": "a-gone", "new": "a-two"}, {"seq": 1})])

    def seal(self, kind, question, stub):
        return ask.seal_turn(K.actor("sitting"), "reader", question, packet=kind, runner=stub, home=self.h,
                             **({"anchor": "u-water"} if kind == "walk" else {}))

    def refused(self, *questions):
        stub = K.Stub(answers=(REPLY,))
        for q in questions:
            for kind in upacket.KINDS:
                with self.subTest(packet=kind, question=q):
                    with self.assertRaisesRegex(Refused, "^packet-leak: the question") as e:
                        self.seal(kind, q, stub)
                    for w in ("zebra", "a-one", "a-gone", "clay", "18829c81", "Claude"):
                        self.assertNotIn(w, str(e.exception))
        self.assertEqual(stub.runs(), 0)
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        self.assertEqual(c.execute("SELECT count(*) FROM turn WHERE json_extract(meta, '$.kind')='reader'").fetchone()[0], 0)

    def test_an_id_of_the_other_side(self):
        self.refused("Does zebra a-one hold on a dry Friday?", "Does zebra a-gone hold?", "Does zebra [clay] hold?",
                     "Does zebra 18829c81-made hold?", "Does zebra \\u0061-one hold?")

    def test_an_id_in_a_disguise(self):
        for how, words in DISGUISED.items():
            with self.subTest(how=how):
                self.refused("Does zebra %s hold?" % words)

    def test_a_sealed_mark(self):
        self.refused("Is this so? " + MARK + "zebra", "Is this so?\n" + MARK + "zebra")

    def test_a_mark_broken_by_markup(self):
        self.refused("Is this so? sea<b>led</b> prediction <i>(</i>x): zebra", "Is this so? **sealed** _prediction_ `(`x): zebra",
                     "Is this so? &#115;ealed&nbsp;prediction &#40;x): zebra", "Is this so? sea\u200bled prediction (x): zebra")

    def test_an_ordinary_question_passes(self):
        stub = K.Stub(answers=(REPLY,))
        for q in (ORDINARY, "Is the clay wet after a sealed prediction in prose?",
                  "Is A one-off a-<b>one</b>rous, and Clay \"sealed prediction\" a quoted phrase?"):
            for kind in upacket.KINDS:
                with self.subTest(packet=kind, question=q):
                    self.assertTrue(self.seal(kind, q, stub)["ok"])
                    self.assertIn(q, stub.prompts[-1][1])
        self.assertEqual(stub.runs(), 9)


class TWithdrawn(Base):
    """A question is drafted, answered and drawn under a node that stands, and the write looks again."""

    def withdrawn(self, name="ai-one", state="withdrawn"):
        self.put(lambda t: t.put("node", {"rid": self.r[name]}, {"state": state}), "state")

    def turns(self):
        return self.q("SELECT count(*) FROM turn")[0][0]

    def refuses(self, act, stub, runs=0):
        n = self.turns()
        with self.assertRaisesRegex(Refused, "no-parent: "):
            act(stub)
        self.assertEqual((stub.runs(), self.turns()), (runs, n))

    def then_withdrawn(self, reply):
        """A model in whose run the node is withdrawn."""
        def run(system, stdin):
            self.withdrawn()
            return reply
        return K.Stub([run])

    def test_a_draft(self):
        self.withdrawn()
        for aim in (self.aim1, f"new:{self.r['ai-one']}:a made-up topic"):
            with self.subTest(aim=aim):
                self.refuses(lambda s: ask.draft_question(self.sit, "L1", aim, runner=s, home=self.h), model())
        self.assertTrue(self.draft(aim=self.aim3)[0]["ok"])                 # its sibling stands
        self.withdrawn(state="in thread")
        self.assertTrue(self.draft(question=Q2)[0]["ok"])                   # and it, put back

    def test_a_dictated_draft(self):
        self.put(lambda t: t.put("node", {"rid": self.alpha}, {"extra": json.dumps({"dictated": {"0": "L1"}})}), "ask")
        self.withdrawn()
        self.refuses(lambda s: ask.draft_question(self.sit, "L1", self.aim1, dictated=self.word, runner=s, home=self.h), model())

    def test_an_answer_and_a_draw(self):
        d, _ = self.draft()
        ask.answer(self.sit, d["turn"], draws=1, runner=model(), home=self.h)
        self.withdrawn()
        self.refuses(lambda s: ask.answer(self.sit, d["turn"], draws=1, runner=s, home=self.h), model())
        self.refuses(lambda s: ask.draw(self.sit, d["turn"], runner=s, home=self.h), model())
        self.withdrawn(state="in thread")
        self.assertTrue(ask.draw(self.sit, d["turn"], runner=model(), home=self.h)["ok"])

    def test_withdrawn_during_the_run(self):
        d, _ = self.draft()
        for act in (lambda s: ask.answer(self.sit, d["turn"], draws=1, runner=s, home=self.h),
                    lambda s: ask.draw(self.sit, d["turn"], runner=s, home=self.h)):
            self.withdrawn(state="in thread")
            self.refuses(act, self.then_withdrawn(A1), runs=1)

    def test_withdrawn_while_it_is_drafted(self):
        def run(system, stdin):
            if system.startswith("You judge one question"):
                return "commonplace shape\nclear none"
            self.withdrawn()
            return Q1
        self.refuses(lambda s: ask.draft_question(self.sit, "L1", self.aim1, runner=s, home=self.h), K.Stub([run]), runs=2)


class TWithdrawals(unittest.TestCase):
    A, B = "a0123456789ab", "abba987654321"

    def test_what_is_kept(self):
        for c, want in (("principal withdraw %s 'made-up words'" % self.A, "principal withdraw " + self.A),
                        ("principal withdraw '%s' why | tail -1" % self.A, "principal withdraw " + self.A),
                        ("principal withdraw \"$AID\" %s" % self.A, "principal withdraw"),
                        ("principal withdraw 'made-up words'", "principal withdraw"),
                        ("principal withdraw %sf why" % self.A, "principal withdraw"),
                        ("principal show %s" % self.A, "principal show")):
            self.assertEqual(hook.short(c), want, c)
            self.assertEqual(hook.short(want), want)

    def test_two_that_overlap_and_one_landed(self):
        """Both calls are recorded before the one line is struck: the call that names the other line is the one told."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PRINCIPAL_", "CLAUDE"))}
        for landed in (0, 1):
            with self.subTest(landed=landed):
                h = K.home(self)
                ids, session = (self.A, self.B), "s-m5-%d" % landed
                calls = [journal.record_call({"session": session, "kind": "sitting", "tool_use_id": "t%d" % i, "writes": True,
                                              "at": "2026-01-01T00:00:0%d.000Z" % i,
                                              "command": hook.short("principal withdraw %s 'given up'" % a)}, home=h)
                         for i, a in enumerate(ids)]
                journal.journal(h).claim({"id": ids[landed], "session": session, "call": "c-old", "state": "struck",
                                          "by": "withdraw found it landed", "at": "2026-01-01T00:00:05.000Z"})
                code, out = hook.main("stop", json.dumps({"session_id": session, "stop_hook_active": False}),
                                      {**env, "PRINCIPAL_HOME": h})
                self.assertEqual(code, 0)
                said = json.loads(out)["reason"]
                self.assertEqual(said.count("never started"), 1, said)
                self.assertIn("call %s (`principal withdraw %s`" % (calls[1 - landed], ids[1 - landed]), said)


if __name__ == "__main__":
    unittest.main()
