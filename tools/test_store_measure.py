"""`principal measure`: the size of the whole user side (RELEVANCE §6 number 1's packet). Made-up data (store_testkit's
seed_view); no model is called.

Run: cd tools && python3 -m unittest test_store_measure"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from store import core, measure, upacket  # noqa: E402
from store.roles import Refused  # noqa: E402


class TWholeSide(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.r = K.seed_view(self.h)

    def counts(self):
        return measure.measure_cmd(K.actor("sitting"), home=self.h)["counts"]

    def packet(self):
        c = core.open_store(self.h, "ro")
        try:
            return upacket.whole_packet(c)
        finally:
            c.close()

    def put(self, what, tbl, key, vals):
        K._attempt(self.h, "import", {"seed": what}, lambda t: t.put(tbl, key, vals))

    def test_size_is_the_packets(self):
        got, pk = self.counts(), self.packet()
        self.assertEqual(got["whole_side"], {"n": len(pk.text), "chars": len(pk.text), "nodes": 16})
        self.assertGreater(len(pk.text), len(K.LONG_TEXT))
        self.assertIsNone(got["missed"])                               # the run itself is not made here
        self.assertIn("--packet whole", got["missed_reason"])
        self.assertNotIn("made-up words on", json.dumps(got))

    def test_the_other_side_adds_nothing(self):
        before = self.counts()["whole_side"]
        self.put("ai", "thesis", {"node": self.r["a-one"], "ord": 3}, {"text": "more words " * 50, "voice": "draft"})
        self.put("ai-on-user", "thesis", {"node": self.r["u-water"], "ord": 3},
                 {"text": "more words " * 50, "voice": "draft", "side": "ai"})
        self.assertEqual(self.counts()["whole_side"], before)
        self.put("user", "thesis", {"node": self.r["u-water"], "ord": 4}, {"text": "ten made-up", "voice": "user"})
        self.assertGreater(self.counts()["whole_side"]["chars"], before["chars"])

    def test_what_a_packet_cuts_is_not_counted(self):
        before = self.counts()["whole_side"]["chars"]
        self.put("note", "item", {"node": self.r["u-beds"], "kind": "note", "ord": 0},
                 {"body": json.dumps("hit. sealed prediction (made up) " + "more words " * 50)})
        got = self.counts()["whole_side"]["chars"]
        self.assertEqual(got, len(self.packet().text))
        self.assertEqual(got - before, len('\n  note: "hit. "'))

    def test_measured_where_the_packet_is_refused(self):
        self.put("forged", "thesis", {"node": self.r["u-beds"], "ord": 5}, {"text": "so <<< it goes", "voice": "user"})
        with self.assertRaises(Refused):
            self.packet()
        self.assertGreater(self.counts()["whole_side"]["chars"], 0)


if __name__ == "__main__":
    unittest.main()
