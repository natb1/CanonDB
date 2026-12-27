"""Wave 3, package U: the U packets (view and walk), mask, and `seal-turn reader`. Made-up data only (store_testkit's
seed_view); temporary homes whose state.json holds other keys; no model is called (store_testkit.Stub in-process; a
bin/principal subprocess is refused before any run)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from store import ask, bound, core, paths, rank, upacket, view  # noqa: E402
from store.roles import Refused  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")
QUESTION = "Should the garden be watered before the market on a dry Friday?"
TURN_TEXT = "a made-up turn text body about the hedge"
AI_TEXT = ("made-up AI words of", "the machine's")   # an AI-side thesis on a user node is read with it (R5)
OWED_TEXT = ("a made-up requirement on letters", "a made-up job", "a made-up correction")
REPORT_TEXT = ("Is the gate left open at night?", "Does the market sell seeds?",
               "Is the bicycle mended on Sundays?", "Are letters answered in ink?", "report-")
ANSWER = "Verdict: water first\nReason: the made-up beds dry out"


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.r = K.seed_view(self.h)

        def extra(t):
            t.put("node", {"owner": core.DEFAULT_OWNER, "id": "u-drip"},
                  {"side": "user", "project": "p1", "question": "is a drip line laid", "root": 0, "seq": t.seq})
            rid = t.node(core.DEFAULT_OWNER, "u-drip")["rid"]
            t.put("thesis", {"node": rid, "ord": 0}, {"title": "drip holds", "text": "a slow drip line, no voice",
                                                     "voice": None, "side": None})
            t.put("edge", {"src": self.r["u-water"], "thesis": 0, "kind": "term", "dst": rid, "relation": ""}, {})
            bound.put_text(t, TURN_TEXT)
            self.r["u-drip"] = rid
        K._attempt(self.h, "import", {"seed": "upacket"}, extra)
        self.conn = core.open_store(self.h, "ro")
        self.addCleanup(self.conn.close)

    def assert_clean(self, text):
        for s in AI_TEXT + OWED_TEXT + REPORT_TEXT + ("a made-up sealed answer", TURN_TEXT):
            self.assertNotIn(s, text)
        for nid in ("a-root", "a-one", "a-two"):
            self.assertNotIn(nid, text)
        self.assertNotIn("attenuation", text.lower())


class TView(Base):
    def test_names_and_ranked_leads(self):
        p = upacket.view_packet(self.conn, QUESTION)
        self.assertEqual(p.sha, __import__("hashlib").sha256(p.text.encode()).hexdigest())
        b, _, c = p.text.partition("[view C seq")
        for nid in [k for k in self.r if isinstance(k, str) and k.startswith("u-")]:
            self.assertIn(f"[{nid}]", b, nid)
        self.assertIn("traditions: t-almanac t-craft", b)
        want = rank.rank_leads(self.conn, ("user",), QUESTION, rids=view._user_rids(self.conn, "all"))
        got = [m.group(1) for m in re.finditer(r"^\[(u-[a-z]+)\] .* voice \w+$", c, re.M)]
        ids = {self.r[k]: k for k in self.r if isinstance(k, str) and k.startswith("u-")}
        self.assertEqual(got, [ids[r] for r in want])
        self.assertNotEqual(got, sorted(got))            # a fail: the order is the ranking's, not the ids'
        self.assertNotIn(self.r["a-one"], p.ids)
        self.assertIn(self.r["u-water"], p.ids)
        self.assert_clean(p.text)

    def test_no_side_ai_in_source(self):
        with open(upacket.__file__, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIsNone(re.search(r"""['"]ai['"]""", src))
        self.assertIsNotNone(re.search(r"""['"]ai['"]""", "side IN ('ai')"))   # the grep itself catches one

    def test_needs_words(self):
        with self.assertRaisesRegex(Refused, "question's words"):
            upacket.view_packet(self.conn, "  ")


class TWalk(Base):
    def test_walk_from_level_two(self):
        p = upacket.walk_packet(self.conn, self.r["u-water"])
        t = p.text
        self.assertTrue(t.startswith("anchor [u-water] how often is the garden watered"))
        self.assertIn("raiser 1 [u-garden]", t)
        self.assertIn("raiser 2 [u-root]", t)
        for s in ("u-beds", "u-compost", "u-seeds"):
            self.assertIn(f"sibling [{s}]", t)
        self.assertIn("raises [u-drip]", t)
        for far in ("u-market", "u-long", "u-errands", "u-reply"):      # two levels away, not siblings
            self.assertNotIn(far, t)
        self.assertIn("tradition [t-almanac] almanac", t)              # joined to the raiser u-garden
        self.assertIn("tradition [t-craft] craft", t)                  # joined to the sibling u-beds
        self.assertEqual(set(p.ids), {self.r[k] for k in ("u-water", "u-garden", "u-root", "u-beds", "u-compost",
                                                          "u-seeds", "u-drip", "t-almanac", "t-craft")})
        self.assert_clean(t)

    def test_anchor_must_be_user(self):
        for nid in ("a-one", "a-root"):
            with self.assertRaisesRegex(Refused, "not a node of the user's side"):
                upacket.walk_packet(self.conn, self.r[nid])
        with self.assertRaisesRegex(Refused, "not a node of the user's side"):
            upacket.walk_packet(self.conn, self.r["t-almanac"])
        with self.assertRaisesRegex(Refused, "no node"):
            upacket.walk_packet(self.conn, 99999)
        with self.assertRaisesRegex(Refused, "rid"):
            upacket.walk_packet(self.conn, "u-water")

    def test_root_anchor_has_no_siblings(self):
        t = upacket.walk_packet(self.conn, self.r["u-root"]).text
        self.assertNotIn("sibling", t)
        self.assertNotIn("raiser", t)
        for s in ("u-garden", "u-errands", "u-letters"):
            self.assertIn(f"raises [{s}]", t)


class TWhole(Base):
    def test_every_user_and_tradition_node_whole(self):
        p = upacket.build(self.conn, "whole", QUESTION)
        mine = {v for k, v in self.r.items() if isinstance(k, str) and k[:2] in ("u-", "t-")}
        self.assertEqual(p.ids, sorted(mine))
        self.assertIn(K.LONG_TEXT, p.text)                             # no cut, no cap
        self.assertIn("node [u-water] under [u-garden] how often is the garden watered", p.text)
        self.assertIn("tradition [t-almanac] under [u-garden] what the old almanac says", p.text)
        for v in ("  voice user: beds holds", "  voice assent: water holds", "  voice draft: compost holds",
                  "  voice unmarked: seeds holds"):
            self.assertIn(v, p.text)

    def test_nothing_of_the_other_side(self):
        """No AI node, no AI thesis (one stands on u-water), no AI id, one raising a user node included."""
        def join(t):
            t.put("edge", {"src": self.r["a-one"], "thesis": 0, "kind": "term", "dst": self.r["u-seeds"],
                           "relation": ""}, {})
        K._attempt(self.h, "import", {"seed": "ai-raiser"}, join)
        text = upacket.whole_packet(self.conn).text
        self.assert_clean(text)
        self.assertNotIn("an AI", text)
        self.assertNotIn("AI-side", text)
        self.assertNotIn("the machine", text)
        self.assertFalse({self.r[a] for a in ("a-root", "a-one", "a-two")} & set(upacket.whole_packet(self.conn).ids))

    def test_withdrawn_left_out_and_marks_refused(self):
        K._attempt(self.h, "import", {"seed": "gone"},
                   lambda t: t.put("node", {"rid": self.r["u-post"]}, {"state": "withdrawn"}))
        self.assertNotIn("u-post", upacket.whole_packet(self.conn).text)
        K._attempt(self.h, "import", {"seed": "forged"},
                   lambda t: t.put("thesis", {"node": self.r["u-beds"], "ord": 5},
                                   {"title": "x", "text": "so <<< it goes", "voice": "user"}))
        with self.assertRaisesRegex(Refused, "marks a packet"):
            upacket.whole_packet(self.conn)


class TVoices(Base):
    def test_labels(self):
        w = upacket.walk_packet(self.conn, self.r["u-water"]).text
        self.assertIn("  voice assent: water holds", w)
        self.assertIn("  voice user: beds holds", w)
        self.assertIn("  voice draft: compost holds", w)
        self.assertIn("  voice unmarked: seeds holds", w)
        self.assertIn("  voice unmarked: drip holds", w)             # a NULL voice is labelled unmarked
        for line in w.splitlines():
            if line.startswith("  "):
                self.assertRegex(line, r"^  voice (user|assent|draft|unmarked): ")
        v = upacket.view_packet(self.conn, QUESTION).text
        self.assertRegex(v, r"\[u-drip\] .* voice unmarked")
        for line in v.splitlines():
            if line.startswith("[u-"):
                self.assertRegex(line, r" voice (user|assent|draft|unmarked)$")


class TSealed(Base):
    def test_no_seal_or_turn_text(self):
        for p in (upacket.view_packet(self.conn, "a made-up sealed answer hedge"),
                  upacket.walk_packet(self.conn, self.r["u-thanks"])):
            self.assertNotIn("a made-up sealed answer", p.text.replace("[view", ""))
            self.assertNotIn("sealed answer", p.text)
            self.assertNotIn(TURN_TEXT, p.text)
        # a fail: the rows are there to be read
        self.assertEqual(self.conn.execute("SELECT count(*) FROM seal WHERE opened_at IS NULL").fetchone()[0], 1)
        self.assertEqual(bound.get_text(self.conn, bound.sha_text(TURN_TEXT)), TURN_TEXT)

    def test_forged_refused(self):
        def forge(t):
            t.put("thesis", {"node": self.r["u-beds"], "ord": 1},
                  {"title": "forged", "text": "a >>> boundary", "voice": "user", "side": None})
        K._attempt(self.h, "import", {"seed": "forge"}, forge)
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        with self.assertRaisesRegex(Refused, "'>>>'"):
            upacket.walk_packet(c, self.r["u-beds"])
        upacket.walk_packet(c, self.r["u-errands"])                   # a walk that does not reach it is kept


class TMask(unittest.TestCase):
    TEXT = "The hedge is cut low in May. The gate stays shut.\n[u-x] a header line voice user"

    def test_answer_rule(self):
        out, n = upacket.mask(self.TEXT, "hedge cut low may", "")
        self.assertEqual(n, 1)
        self.assertNotIn("hedge", out)
        self.assertIn("The gate stays shut.", out)
        out, n = upacket.mask(self.TEXT, "hedge cut low", "")           # three shared: kept
        self.assertEqual((out, n), (self.TEXT, 0))

    def test_reason_rule(self):
        for reason, dropped in (("gate shut", 1), ("gate shut rain wind", 1), ("gate rain wind fog", 0)):
            out, n = upacket.mask(self.TEXT, "", reason)
            self.assertEqual(n, dropped, reason)
            self.assertEqual("gate stays" in out, not dropped, reason)
        out, n = upacket.mask(self.TEXT, "", "")
        self.assertEqual((out, n), (self.TEXT, 0))


class TSealReader(Base):
    def setUp(self):
        super().setUp()
        self.sit = K.actor("sitting")

    def rows(self):
        c = core.open_store(self.h, "ro")
        try:
            return (K.txn_count(self.h), c.execute("SELECT count(*) FROM seal").fetchone()[0],
                    c.execute("SELECT count(*) FROM turn").fetchone()[0])
        finally:
            c.close()

    def test_view_seal(self):
        stub = K.Stub(answers=(ANSWER,))
        before = self.rows()
        res = ask.seal_turn(self.sit, "reader", QUESTION, packet="view", runner=stub, home=self.h)
        self.assertEqual(self.rows(), (before[0] + 1, before[1] + 1, before[2] + 1))
        out = json.dumps(res)
        for s in (QUESTION, "Verdict", "made-up beds", "[u-", "voice"):
            self.assertNotIn(s, out)
        self.assertEqual(set(res), {"ok", "seal", "sha256", "turn", "seq", "size"})
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        kind, node, qsha, meta, osha = c.execute("SELECT kind, node, question_sha, meta, output_sha FROM turn "
                                                 "WHERE id=?", (res["turn"],)).fetchone()
        m = json.loads(meta)
        self.assertEqual((kind, node, osha), ("seal", None, res["sha256"]))
        self.assertEqual((m["origin"], m["kind"], m["packet"], m["seal"]), ("sitting", "reader", "view", res["seal"]))
        for k in ("packet_sha", "size", "spec", "model"):
            self.assertIn(k, m)
        self.assertEqual(bound.get_text(c, qsha), QUESTION)
        self.assertEqual(c.execute("SELECT body FROM seal WHERE id=?", (res["seal"],)).fetchone()[0], ANSWER)
        self.assertEqual(c.execute("SELECT kind FROM txn ORDER BY seq DESC LIMIT 1").fetchone()[0], "seal")
        system, stdin = stub.prompts[0]
        self.assertIn("recorded principles", system)
        self.assertTrue(stdin.startswith("This is one clean turn."))
        self.assertTrue(stdin.rstrip().endswith(QUESTION))
        self.assertIn("[u-water]", stdin)
        self.assert_clean(stdin)
        self.assertNotIn(ANSWER, stdin)

    def test_whole_seal(self):
        stub = K.Stub(answers=(ANSWER,))
        res = ask.seal_turn(self.sit, "reader", QUESTION, packet="whole", runner=stub, home=self.h)
        pk = upacket.whole_packet(self.conn)
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        node, meta = c.execute("SELECT node, meta FROM turn WHERE id=?", (res["turn"],)).fetchone()
        m = json.loads(meta)
        self.assertEqual((node, m["packet"], m["packet_sha"], m["size"]), (None, "whole", pk.sha, len(pk.text)))
        self.assertEqual(res["size"], len(pk.text))                    # printed as a number
        self.assertIn(pk.text, stub.prompts[0][1])
        self.assert_clean(stub.prompts[0][1])

    def test_walk_seal(self):
        stub = K.Stub(answers=(ANSWER,))
        res = ask.seal_turn(K.actor("reviewer"), "reader", QUESTION, packet="walk", anchor="u-water", runner=stub,
                            home=self.h)
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        node, meta = c.execute("SELECT node, meta FROM turn WHERE id=?", (res["turn"],)).fetchone()
        self.assertEqual((node, json.loads(meta)["packet"]), (self.r["u-water"], "walk"))
        self.assertIn("anchor [u-water]", stub.prompts[0][1])
        self.assertIn("an AI-side reading", stub.prompts[0][1])        # R5: every thesis on the anchor, voice shown
        self.assert_clean(stub.prompts[0][1])

    def test_refusals_before_any_run(self):
        stub = K.Stub(answers=(ANSWER,))
        before = self.rows()
        cases = [
            (self.sit, dict(packet="/tmp/x"), "view, walk or whole"),
            (self.sit, dict(packet=None), "view, walk or whole"),
            (self.sit, dict(packet="whole", anchor="u-water"), "takes no anchor"),
            (self.sit, dict(packet="walk"), "needs --anchor"),
            (self.sit, dict(packet="view", anchor="u-water"), "takes no anchor"),
            (self.sit, dict(packet="walk", anchor="a-one"), "not a node of the user's side"),
            (self.sit, dict(packet="walk", anchor=str(self.r["a-one"])), "not a node of the user's side"),
            (self.sit, dict(packet="walk", anchor="no-such"), "no node"),
        ]
        for a, kw, why in cases:
            with self.assertRaisesRegex(Refused, why, msg=kw):
                ask.seal_turn(a, "reader", QUESTION, runner=stub, home=self.h, **kw)
        for q, why in (("x" * 2001, "at most 2000"), ("one line\n\nanother paragraph", "one paragraph"),
                       ("  ", "empty"), ("a >>> mark", "'>>>'")):
            with self.assertRaisesRegex(Refused, why):
                ask.seal_turn(self.sit, "reader", q, packet="view", runner=stub, home=self.h)
        ask_ok = "y" * 2000
        for kind in ("answerer", "recorder", "import", "prior", None):
            with self.assertRaisesRegex(Refused, "may not run seal-turn-reader"):
                ask.seal_turn(K.Actor(kind=kind, session="s1"), "reader", ask_ok, packet="view", runner=stub,
                              home=self.h)
        self.assertEqual(stub.runs(), 0)
        self.assertEqual(self.rows(), before)
        # a fail: the same call by an allowed kind does run
        ask.seal_turn(K.actor("comparer"), "reader", ask_ok, packet="view", runner=stub, home=self.h)
        self.assertEqual(stub.runs(), 1)

    def test_bin_principal_refused(self):
        fd, qfile = tempfile.mkstemp(prefix="principal-q-")
        os.write(fd, QUESTION.encode())
        os.close(fd)
        self.addCleanup(os.unlink, qfile)
        args = ["seal-turn", "reader", "--question", qfile, "--packet", "view"]
        bare = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
        bare["PRINCIPAL_HOME"] = self.h
        before = self.rows()
        for env, who in ((bare, "an actor with no kind"), (K.call(self.h, "answerer"), "kind 'answerer'"),
                         (K.call(self.h, "recorder"), "kind 'recorder'")):
            p = subprocess.run([BIN, *args], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                               timeout=60)
            self.assertEqual(p.returncode, 4, p.stderr)
            self.assertIn(f"{who} may not run seal-turn-reader", p.stderr)
            self.assertNotIn(QUESTION, p.stdout + p.stderr)
        self.assertEqual(self.rows()[1:], before[1:])
        with open(paths.state_json(self.h), encoding="utf-8") as fh:
            st = json.load(fh)
        for k, v in K.OTHER_KEYS.items():
            self.assertEqual(st.get(k), v)


if __name__ == "__main__":
    unittest.main()
