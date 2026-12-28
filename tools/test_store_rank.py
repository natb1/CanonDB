"""Tests of store/rank.py (RELEVANCE §1). Made-up data only, in an in-memory sqlite made from schema.sql.
No store home is opened and nothing is written through the store: rank.py only reads."""
from __future__ import annotations

import math
import os
import random
import sqlite3
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from store import rank  # noqa: E402

SCHEMA = os.path.join(HERE, "store", "schema.sql")


OPEN: list = []


def tearDownModule():
    while OPEN:
        OPEN.pop().close()


class DB:
    """A made-up graph. Rids are given, so every expected order can be written by hand."""

    def __init__(self):
        self.c = sqlite3.connect(":memory:")
        with open(SCHEMA, encoding="utf-8") as fh:
            self.c.executescript(fh.read())
        self.subjects = 0
        OPEN.append(self.c)


    def node(self, rid, text, side="user", root=0, pressure=None, state=None):
        self.c.execute("INSERT INTO node(rid, owner, id, side, question, root, pressure, state) VALUES (?,?,?,?,?,?,?,?)",
                       (rid, "o", f"n{rid}", side, text, root, pressure, state))
        return rid

    def thesis(self, rid, ord_, title, text, side=None):
        self.c.execute("INSERT INTO thesis(node, ord, title, text, side) VALUES (?,?,?,?,?)", (rid, ord_, title, text, side))

    def item(self, rid, kind, ord_, lead, body=None):
        self.c.execute("INSERT INTO item(node, kind, ord, lead, body) VALUES (?,?,?,?,?)", (rid, kind, ord_, lead, body))

    def term(self, src, dst, thesis=0, kind="term"):
        self.c.execute("INSERT INTO edge(src, thesis, kind, dst) VALUES (?,?,?,?)", (src, thesis, kind, dst))

    def subject(self, text="a made-up subject", session="s1"):
        self.subjects += 1
        cur = self.c.execute("INSERT INTO subject(session, text) VALUES (?,?)", (session, f"{text} {self.subjects}"
                                                                                 if text != "unknown" else text))
        return cur.lastrowid

    def log(self, subject, node, act="cited", actor="main", seal=""):
        side = self.c.execute("SELECT side FROM node WHERE rid=?", (node,)).fetchone()[0]
        self.c.execute("INSERT INTO log(subject, node, act, actor, side, seal) VALUES (?,?,?,?,?,?)",
                       (subject, node, act, actor, side, seal))

    def seal(self, sid, body, opened_at=None):
        self.c.execute("INSERT INTO seal(id, body, sha256, sealed_at, opened_at) VALUES (?,?,?,?,?)",
                       (sid, body, "0" * 64, "2000-01-01T00:00:00Z", opened_at))

    def open_seal(self, sid):
        self.c.execute("UPDATE seal SET opened_at='2000-01-02T00:00:00Z' WHERE id=?", (sid,))


def eight(with_log=True):
    """Eight user nodes, each of four tokens (so the length term of BM25 is 1 for all).
    Subject "harbor lantern": N 8, df harbor 3 (1, 2, 4), df lantern 2 (1, 3).
      idf harbor ln(1 + 5.5/3.5) = .9445, idf lantern ln(1 + 6.5/2.5) = 1.2809
      1: both once = 2.2254; 2: harbor twice = .9445 * 2 * 2.2/3.2 = 1.2987; 3: lantern = 1.2809; 4: harbor = .9445
      words: 1 2 3 4
    Log: 6 under three subjects, 4 under two, 1 and 7 under one each: log: 6 4 1 7
    Share: 8 is the root (1); its children 5 (pressure 1: 2/3) and 6 (1/3); the others 0.
    Fused: 1 = 1/10 + 1/12 = .1833; 4 = 1/13 + 1/11 = .1678; 6 = 1/10; 2 = 1/11; 3 = 1/12; 7 = 1/13; rest 8, 5."""
    db = DB()
    texts = {1: "harbor lantern stone moss", 2: "harbor harbor stone moss", 3: "lantern stone moss fern",
             4: "harbor stone moss fern", 5: "stone moss fern reed", 6: "moss fern reed stone",
             7: "fern reed stone moss", 8: "reed stone moss fern"}
    for rid, text in texts.items():
        db.node(rid, text, root=1 if rid == 8 else 0, pressure="1" if rid == 5 else None)
    db.term(8, 5)
    db.term(8, 6)
    if with_log:
        s1, s2, s3 = db.subject(), db.subject(), db.subject()
        for s in (s1, s2, s3):
            db.log(s, 6)
        db.log(s1, 4)
        db.log(s2, 4, act="written")
        db.log(s3, 1)
        db.log(s1, 7, act="written")
    return db


WORDS = [1, 2, 3, 4]
LOG = [6, 4, 1, 7]
FUSED = [1, 4, 6, 2, 3, 7, 8, 5]
WORDS_ONLY = [1, 2, 3, 4, 8, 5, 6, 7]
LOG_ONLY = [6, 4, 1, 7, 8, 5, 2, 3]
SUBJECT = "Harbor, lantern!"


class Tokens(unittest.TestCase):
    def test_folded_split_digits_kept(self):
        self.assertEqual(rank.tokens("The Harbor-lantern, at 9pm; item 42."),
                         ["the", "harbor", "lantern", "at", "9pm", "item", "42"])

    def test_no_stop_list_and_empty(self):
        self.assertEqual(rank.tokens("the of a"), ["the", "of", "a"])
        self.assertEqual(rank.tokens(""), [])
        self.assertEqual(rank.tokens(None), [])


class Bm25(unittest.TestCase):
    def test_hand_computed(self):
        # N 3; lengths 2, 3, 3; avg 8/3. Query {red, fox}: df red 2, fox 1.
        docs = {"a": "red fox", "b": "Red red hen", "c": "blue hen house"}
        idf_red, idf_fox = math.log(1.6), math.log(1 + 2.5 / 1.5)
        # a: 1.2 * (.25 + .75 * 2 * 3/8) = .975 ; b: 1.2 * (.25 + .75 * 3 * 3/8) = 1.3125
        a = idf_red * 2.2 / 1.975 + idf_fox * 2.2 / 1.975
        b = idf_red * 2 * 2.2 / 3.3125
        got = rank.bm25(docs, "red fox")
        self.assertEqual(sorted(got), ["a", "b"])               # c scores 0: absent
        self.assertAlmostEqual(got["a"], a, delta=1e-9)
        self.assertAlmostEqual(got["b"], b, delta=1e-9)
        self.assertAlmostEqual(got["a"], 1.616117641, delta=1e-8)
        self.assertAlmostEqual(got["b"], 0.624306707, delta=1e-8)

    def test_query_is_a_set(self):
        docs = {"a": "red fox", "b": "red red hen", "c": "blue hen house"}
        self.assertEqual(rank.bm25(docs, "red fox"), rank.bm25(docs, "fox red RED fox"))

    def test_empty(self):
        self.assertEqual(rank.bm25({}, "red"), {})
        self.assertEqual(rank.bm25({"a": "", "b": ""}, "red"), {})
        self.assertEqual(rank.bm25({"a": "red"}, ""), {})

    def test_eight_scores(self):
        db = eight()
        got = rank.bm25({r: rank.node_text(db.c, r) for r in range(1, 9)}, SUBJECT)
        ih, il = math.log(1 + 5.5 / 3.5), math.log(1 + 6.5 / 2.5)
        want = {1: ih + il, 2: ih * 2 * 2.2 / 3.2, 3: il, 4: ih}
        self.assertEqual(sorted(got), [1, 2, 3, 4])
        for rid, v in want.items():
            self.assertAlmostEqual(got[rid], v, delta=1e-9)


class Fuse(unittest.TestCase):
    def test_places_from_zero(self):
        self.assertEqual(rank.fuse([["a", "b", "c"], ["x", "y", "a"]]), ["a", "x", "b", "y", "c"])
        # a = 1/10 + 1/12 beats x's single 1/10; b and y tie at 1/11 (key asc); c alone at 1/12
        self.assertGreater(1 / 10 + 1 / 12, 1 / 10)

    def test_tie_by_key_desc_then_key(self):
        tie = {"b": 0.1, "y": 0.9}
        self.assertEqual(rank.fuse([["a", "b"], ["x", "y"]], tie=lambda k: tie.get(k, 0.0)), ["a", "x", "y", "b"])
        self.assertEqual(rank.fuse([["a", "b"], ["x", "y"]], tie=lambda k: 0.5), ["a", "x", "b", "y"])

    def test_both_lists_beat_one(self):
        # third in both (2/12 = .1667) beats first in one (.1)
        self.assertEqual(rank.fuse([["a", "b", "c"], ["x", "y", "c"]])[0], "c")

    def test_empty(self):
        self.assertEqual(rank.fuse([]), [])
        self.assertEqual(rank.fuse([[], ["a"]]), ["a"])


class RankedOrder(unittest.TestCase):
    """The main test: words alone, log alone and fused give three different orders, each asserted exactly."""

    def test_words_list(self):
        db = eight()
        self.assertEqual(rank._by_score(rank.bm25({r: rank.node_text(db.c, r) for r in range(1, 9)}, SUBJECT)), WORDS)

    def test_log_list(self):
        self.assertEqual(rank.log_order(eight().c, ("user",)), LOG)

    def test_fused(self):
        got = rank.rank_leads(eight().c, ("user",), SUBJECT)
        self.assertEqual(got, FUSED)
        # node 1 (first in words, third in log) beats node 6 (first in the log only)
        self.assertLess(got.index(1), got.index(6))
        self.assertGreater(1 / (10 + 0) + 1 / (10 + 2), 1 / (10 + 0))
        # node 4 (fourth in words, second in log) beats node 6 too: 1/13 + 1/11 > 1/10
        self.assertGreater(1 / 13 + 1 / 11, 1 / 10)

    def test_empty_log_is_words_then_share(self):
        self.assertEqual(rank.rank_leads(eight(with_log=False).c, ("user",), SUBJECT), WORDS_ONLY)

    def test_no_words_matching_is_log_then_share(self):
        self.assertEqual(rank.rank_leads(eight().c, ("user",), "nothing here matches"), LOG_ONLY)
        self.assertEqual(rank.rank_leads(eight().c, ("user",), ""), LOG_ONLY)
        self.assertEqual(rank.rank_leads(eight().c, ("user",), None), LOG_ONLY)

    def test_no_words_no_log_is_share_then_rid(self):
        self.assertEqual(rank.rank_leads(eight(with_log=False).c, ("user",), "nothing here matches"),
                         [8, 5, 6, 1, 2, 3, 4, 7])

    def test_three_orders_differ(self):
        self.assertEqual(len({tuple(FUSED), tuple(WORDS_ONLY), tuple(LOG_ONLY)}), 3)

    def test_every_candidate_once(self):
        for db, subject in ((eight(), SUBJECT), (eight(False), SUBJECT), (eight(), "zzz"), (eight(False), "")):
            self.assertEqual(sorted(rank.rank_leads(db.c, ("user",), subject)), list(range(1, 9)))

    def test_fused_tie_goes_to_share(self):
        # 10 is second in words only, 11 second in the log only: both 1/11. 11 carries the larger share.
        db = DB()
        db.node(1, "harbor harbor", root=1)
        db.node(10, "harbor stone")
        db.node(11, "moss fern")
        db.node(12, "moss reed")
        db.term(1, 11)
        s1, s2 = db.subject(), db.subject()
        db.log(s1, 12)
        db.log(s2, 12)
        db.log(s1, 11)
        self.assertEqual(rank.rank_leads(db.c, ("user",), "harbor"), [1, 12, 11, 10])
        db.c.execute("DELETE FROM edge")                           # no share: the tie falls to the rid
        self.assertEqual(rank.rank_leads(db.c, ("user",), "harbor"), [1, 12, 10, 11])

    def test_rids_given(self):
        db = eight()
        # words among 2, 4, 5, 6 (N 4, df harbor 2): 2 then 4; log among them: 6 then 4
        # 4 = 1/11 + 1/11 = .1818; 2 = 1/10; 6 = 1/10 (share 1/3 over 0); rest 5
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT, rids=[6, 5, 4, 2]), [4, 6, 2, 5])
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT, rids=[]), [])
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT, rids=[999]), [])

    def test_withdrawn_is_no_candidate(self):
        db = eight()
        db.c.execute("UPDATE node SET state='withdrawn' WHERE rid=1")
        got = rank.rank_leads(db.c, ("user",), SUBJECT)
        self.assertNotIn(1, got)
        self.assertEqual(sorted(got), list(range(2, 9)))
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT, rids=[1, 2]), [2])


class Log(unittest.TestCase):
    def setUp(self):
        self.db = DB()
        for rid in (1, 2, 3):
            self.db.node(rid, f"made up {rid}")

    def order(self, **kw):
        return rank.log_order(self.db.c, ("user",), **kw)

    def test_twice_under_one_subject_counts_one(self):
        db = self.db
        s1, s2 = db.subject(), db.subject()
        db.log(s1, 1, act="cited")
        db.log(s1, 1, act="written")
        db.log(s1, 1, act="cited", actor="other")
        db.log(s1, 2)
        db.log(s2, 2)
        self.assertEqual(self.order(), [2, 1])                    # 2 counts 2; 1 counts 1 however often cited

    def test_three_subjects_count_three(self):
        db = self.db
        subs = [db.subject() for _ in range(3)]
        for s in subs:
            db.log(s, 3)
        for s in subs[:2]:
            db.log(s, 1)
            db.log(s, 1, act="written")
        self.assertEqual(self.order(), [3, 1])

    def test_ties_by_rid(self):
        db = self.db
        s = db.subject()
        for rid in (3, 1, 2):
            db.log(s, rid)
        self.assertEqual(self.order(), [1, 2, 3])

    def test_the_101st_subject_drops_out(self):
        db = self.db
        old = db.subject()
        db.log(old, 1)
        db.log(old, 2)
        for i in range(99):
            s = db.subject()
            if i == 0:
                db.log(s, 2)
        self.assertEqual(self.order(), [2, 1])                    # 100 subjects: the oldest still counts
        db.subject()                                               # the 101st: the oldest drops out
        self.assertEqual(self.order(), [2])
        db.subject()                                               # and then the next
        self.assertEqual(self.order(), [])
        self.assertEqual(self.order(last=200), [2, 1])

    def test_sealed_row_counts_only_once_opened(self):
        db = self.db
        s1, s2 = db.subject(), db.subject()
        db.seal("seal-1", "sealed made-up text")
        db.log(s1, 1, seal="seal-1")
        db.log(s2, 2)
        self.assertEqual(self.order(), [2])                       # 1 counts 0 before the seal opens
        db.open_seal("seal-1")
        self.assertEqual(self.order(), [1, 2])                    # and 1 after

    def test_three_rows_one_before_two_after(self):
        # DESIGN §3: three rows kept for one node, counted 1 before the seal opens, 2 after
        db = self.db
        s1, s2 = db.subject(), db.subject()
        db.seal("seal-2", "sealed made-up text")
        db.log(s1, 1)
        db.log(s1, 1, act="written")
        db.log(s2, 1, seal="seal-2")
        db.log(s1, 2)
        db.log(s2, 3)
        db.log(s1, 3, act="written")
        self.assertEqual(self.order(), [3, 1, 2])                 # 3 counts 2; 1 counts 1
        db.open_seal("seal-2")
        self.assertEqual(self.order(), [1, 3, 2])                 # 1 counts 2 now, before 3 by rid

    def test_a_seal_that_does_not_exist_counts_nothing(self):
        db = self.db
        db.log(db.subject(), 1, seal="no-such-seal")
        self.assertEqual(self.order(), [])

    def test_unknown_subject_never_counts(self):
        db = self.db
        u = db.subject("unknown")
        db.log(u, 1)
        db.log(u, 1, act="written")
        self.assertEqual(self.order(), [])
        db.log(db.subject(), 2)
        self.assertEqual(self.order(), [2])

    def test_unknown_subjects_take_no_place_among_the_last_100(self):
        db = self.db
        first = db.subject()
        db.log(first, 1)
        for _ in range(150):
            db.subject("unknown", session="another")
        self.assertEqual(self.order(), [1])

    def test_shown_opened_walked_never_count(self):
        db = self.db
        s = db.subject()
        for act in ("shown", "opened", "walked"):
            db.log(s, 1, act=act)
        self.assertEqual(self.order(), [])
        db.log(s, 1, act="cited")
        self.assertEqual(self.order(), [1])

    def test_no_sides(self):
        self.db.log(self.db.subject(), 1)
        self.assertEqual(rank.log_order(self.db.c, ()), [])


class Sides(unittest.TestCase):
    """The guard, gone round: a row of the other side, however well it matches, moves no user place."""

    def with_ai(self):
        db = eight()
        db.node(20, "harbor lantern harbor lantern", side="ai", root=1)
        db.node(21, "harbor lantern", side="ai")
        db.node(22, "a made-up tradition of the harbor lantern", side="tradition")
        db.term(20, 21)
        db.term(20, 5)                 # an AI node raising a user node hands it nothing
        db.term(8, 21)                 # and a user root's edge to an AI node takes nothing from its user children
        for _ in range(5):
            s = db.subject()
            db.log(s, 20)
            db.log(s, 21, act="written")
        return db

    def test_ai_candidate_never_appears(self):
        got = rank.rank_leads(self.with_ai().c, ("user",), SUBJECT)
        self.assertEqual(sorted(got), list(range(1, 9)))
        for rid in (20, 21, 22):
            self.assertNotIn(rid, got)

    def test_ai_rows_move_no_user_node(self):
        db = self.with_ai()
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT), FUSED)
        self.assertEqual(rank.log_order(db.c, ("user",)), LOG)
        self.assertEqual(rank.shares(db.c, ("user",)), rank.shares(eight().c, ("user",)))
        self.assertEqual(rank.rank_leads(db.c, ("user",), "nothing matches"), LOG_ONLY)

    def test_ai_rid_asked_for_by_name_is_dropped(self):
        db = self.with_ai()
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT, rids=[20, 21, 1, 2]), [1, 2])
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT, rids=[20, 21]), [])

    def test_fusion_constant_pinned(self):
        """JUDGE S0-3 R6: only 1/(10+place), place from 0, puts a before c in the first and c before a in the
        second (1/10 over 1/20 + 1/21; 1/19 + 1/20 over 1/10)."""
        f = [f"f{i}" for i in range(20)]
        g = [f"g{i}" for i in range(20)]
        one = rank.fuse([["a"] + f[:9] + ["c"], g[:11] + ["c"]])
        self.assertLess(one.index("a"), one.index("c"))
        two = rank.fuse([["a"] + f[:8] + ["c"], g[:10] + ["c"]])
        self.assertLess(two.index("c"), two.index("a"))

    def test_ai_node_moves_no_user_place_a_thesis_on_a_user_node_is_read(self):
        """JUDGE S0-3 R5: an AI node moves no user place; an AI-side thesis on a user's node is part of that node's
        whole text (PRIMING §1, RELEVANCE §1), so the rank sees what C shows."""
        db = self.with_ai()
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT), FUSED)
        before = rank.rank_leads(db.c, ("user",), "harbor lantern")
        db.thesis(5, 0, "harbor lantern", "harbor lantern harbor lantern", side="ai")
        after = rank.rank_leads(db.c, ("user",), "harbor lantern")
        self.assertLess(after.index(5), before.index(5))
        self.assertNotIn(20, after)
        self.assertIn("lantern", rank.node_text(db.c, 5))

    def test_the_ai_side_ranks_its_own(self):
        db = self.with_ai()
        got = rank.rank_leads(db.c, ("ai",), SUBJECT)
        self.assertEqual(sorted(got), [20, 21])
        self.assertEqual(rank.log_order(db.c, ("ai",)), [20, 21])
        self.assertEqual(rank.shares(db.c, ("ai",)), {20: 1.0, 21: 1.0})

    def test_no_sides_no_rows(self):
        db = self.with_ai()
        self.assertEqual(rank.rank_leads(db.c, (), SUBJECT), [])
        self.assertEqual(rank.shares(db.c, ()), {})

    def test_a_party_s_node_carries_no_share(self):
        """By its party and not by its side: the same node of the author's own takes its part, whichever sides are asked."""
        db = self.with_ai()
        db.term(8, 22)
        self.assertAlmostEqual(rank.shares(db.c)[5], 1 / 2)
        self.assertNotIn(22, rank.shares(db.c))
        self.assertGreater(rank.shares(db.c, ("user", "tradition"))[22], 0)
        db.c.execute("UPDATE node SET party='a party' WHERE rid=22")
        self.assertAlmostEqual(rank.shares(db.c)[5], 2 / 3)
        sh = rank.shares(db.c, ("user", "tradition"))
        self.assertEqual(sh[22], 0.0)
        self.assertAlmostEqual(sh[5], 2 / 3)
        got = rank.rank_leads(db.c, ("user", "tradition"), SUBJECT)
        self.assertEqual(sorted(got), list(range(1, 9)) + [22])


class Share(unittest.TestCase):
    def test_pressured_child_above_its_sibling(self):
        db = DB()
        db.node(1, "root", root=1)
        db.node(2, "plain child")
        db.node(3, "pressed child", pressure="1")
        db.node(4, "nothing reaches this")
        db.term(1, 2)
        db.term(1, 3)
        sh = rank.shares(db.c)
        self.assertEqual(sh[1], 1.0)
        self.assertAlmostEqual(sh[2], 1 / 3)
        self.assertAlmostEqual(sh[3], 2 / 3)
        self.assertEqual(sh[4], 0.0)
        self.assertEqual(rank.rank_leads(db.c, ("user",), "no word matches"), [1, 3, 2, 4])

    def test_raised_by_several_carries_the_sum(self):
        db = DB()
        db.node(1, "root", root=1)
        db.node(2, "a")
        db.node(3, "b")
        db.node(4, "raised by both")
        for src, dst in ((1, 2), (1, 3), (2, 4), (3, 4)):
            db.term(src, dst)
        db.term(1, 2, thesis=1)                                    # the same edge from a second thesis: one child still
        db.term(1, 4, kind="mention")                              # a mention hands nothing on
        sh = rank.shares(db.c)
        self.assertAlmostEqual(sh[2], .5)
        self.assertAlmostEqual(sh[3], .5)
        self.assertAlmostEqual(sh[4], 1.0)

    def test_withdrawn_takes_no_part_and_a_cycle_ends(self):
        db = DB()
        db.node(1, "root", root=1)
        db.node(2, "withdrawn child", state="withdrawn")
        db.node(3, "child")
        db.node(4, "in a cycle")
        db.node(5, "in a cycle too")
        for src, dst in ((1, 2), (1, 3), (4, 5), (5, 4)):
            db.term(src, dst)
        sh = rank.shares(db.c)
        self.assertNotIn(2, sh)
        self.assertEqual(sh[3], 1.0)
        self.assertEqual((sh[4], sh[5]), (0.0, 0.0))

    def test_pressure_not_a_number_reads_as_none(self):
        self.assertEqual(rank._part("made up"), 1.0)
        self.assertEqual(rank._part(None), 1.0)
        self.assertEqual(rank._part("2"), 3.0)


class NodeText(unittest.TestCase):
    def test_parts_in_order(self):
        db = DB()
        db.node(1, "the question")
        db.c.execute("UPDATE node SET body='the body' WHERE rid=1")
        db.thesis(1, 1, "second title", "second text")
        db.thesis(1, 0, "first title", "first text")
        db.item(1, "note", 0, "a lead", '{"k": "json words"}')
        self.assertEqual(rank.node_text(db.c, 1),
                         'the question\nthe body\nfirst title\nfirst text\nsecond title\nsecond text\na lead\n{"k": "json words"}')
        self.assertEqual(rank.node_text(db.c, 999), "")

    def test_sealed_text_is_never_in_a_node(self):
        db = DB()
        db.node(1, "a plain question")
        db.node(2, "another plain question")
        db.thesis(1, 0, "t", "a plain answer")
        db.seal("seal-9", "zanzibar sealed words about node 1")
        db.log(db.subject(), 1, seal="seal-9")
        for rid in (1, 2):
            self.assertNotIn("zanzibar", rank.node_text(db.c, rid))
        self.assertEqual(rank.bm25({r: rank.node_text(db.c, r) for r in (1, 2)}, "zanzibar"), {})
        self.assertEqual(rank.rank_leads(db.c, ("user",), "zanzibar"), [1, 2])     # unopened: no words, no log
        db.open_seal("seal-9")
        self.assertNotIn("zanzibar", rank.node_text(db.c, 1))     # opening moves the log, never the words


def entry(rid, question, answer=None, parent=None, turn=None):
    return {"rid": rid, "parent": parent, "question": question, "answer": answer, "turn": turn}


class RankB(unittest.TestCase):
    def entries(self):
        return [entry(1, "what is a made-up root"),
                entry(2, None, parent=1),
                entry(3, "how does the harbor keep its lantern", "by oil", parent=1, turn="t3"),
                entry(4, "what of moss", "the lantern is mentioned once in this longer made-up answer", parent=1),
                entry(5, None, None, parent=2)]

    def test_matching_entry_leads_and_none_sorts_in_the_rest(self):
        got = rank.rank_b(self.entries(), "the harbor lantern")
        self.assertEqual([e["rid"] for e in got], [3, 4, 1, 2, 5])

    def test_every_entry_once_and_the_same_objects(self):
        es = self.entries()
        got = rank.rank_b(es, "the harbor lantern")
        self.assertEqual(sorted(id(e) for e in got), sorted(id(e) for e in es))
        self.assertEqual(es, self.entries())                       # the argument is not changed

    def test_no_match_is_rid_order(self):
        es = list(reversed(self.entries()))
        self.assertEqual([e["rid"] for e in rank.rank_b(es, "zzz")], [1, 2, 3, 4, 5])
        self.assertEqual([e["rid"] for e in rank.rank_b(es, None)], [1, 2, 3, 4, 5])
        self.assertEqual(rank.rank_b([], "harbor"), [])

    def test_reads_no_connection(self):
        import inspect
        self.assertEqual(list(inspect.signature(rank.rank_b).parameters), ["entries", "question"])
        real = sqlite3.connect

        def refuse(*a, **k):
            raise AssertionError("rank_b opened a connection")
        sqlite3.connect = refuse
        try:
            got = rank.rank_b(self.entries(), "the harbor lantern")
        finally:
            sqlite3.connect = real
        self.assertEqual(len(got), 5)

    def test_shuffled_input_same_output(self):
        want = [e["rid"] for e in rank.rank_b(self.entries(), "the harbor lantern")]
        rnd = random.Random(7)
        for _ in range(20):
            es = self.entries()
            rnd.shuffle(es)
            self.assertEqual([e["rid"] for e in rank.rank_b(es, "the harbor lantern")], want)


class Determinism(unittest.TestCase):
    def test_same_inputs_twice(self):
        db = eight()
        self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT), rank.rank_leads(db.c, ("user",), SUBJECT))
        self.assertEqual(rank.rank_leads(eight().c, ("user",), SUBJECT), rank.rank_leads(eight().c, ("user",), SUBJECT))

    def test_shuffled_rids_same_output(self):
        db = eight()
        rnd = random.Random(11)
        rids = list(range(1, 9))
        for _ in range(20):
            rnd.shuffle(rids)
            self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT, rids=list(rids)), FUSED)
            self.assertEqual(rank.rank_leads(db.c, ("user",), SUBJECT, rids=rids + rids), FUSED)

    def test_shuffled_docs_and_lists(self):
        docs = {"a": "red fox", "b": "red red hen", "c": "blue hen house", "d": "red fox"}
        want = rank.bm25(docs, "red fox")
        rnd = random.Random(3)
        keys = list(docs)
        for _ in range(10):
            rnd.shuffle(keys)
            got = rank.bm25({k: docs[k] for k in keys}, "fox red")
            self.assertEqual(rank._by_score(got), rank._by_score(want))
            for k in want:
                self.assertAlmostEqual(got[k], want[k], delta=1e-12)
        self.assertEqual(rank._by_score(want)[:2], ["a", "d"])     # equal scores: key asc

    def test_reads_only(self):
        db = eight()
        before = db.c.total_changes
        rank.rank_leads(db.c, ("user",), SUBJECT)
        rank.log_order(db.c, ("user",))
        rank.shares(db.c)
        self.assertEqual(db.c.total_changes, before)


if __name__ == "__main__":
    unittest.main()
