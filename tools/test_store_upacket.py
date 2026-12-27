"""Wave 3, package U: the U packets (view and walk), mask, and `seal-turn reader`. Made-up data only (store_testkit's
seed_view); temporary homes whose state.json holds other keys; no model is called (store_testkit.Stub in-process; a
bin/principal subprocess is refused before any run)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from store import ask, bound, cli, core, paths, rank, upacket, view  # noqa: E402
from store.roles import Refused  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")
QUESTION = "Should the garden be watered before the market on a dry Friday?"
TURN_TEXT = "a made-up turn text body about the hedge"
AI_TEXT = ("made-up AI words of", "the machine's", "an AI-side reading", "an AI reading")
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
        found = [ln.strip() for ln in src.splitlines() if re.search(r"""['"]ai['"]""", ln)]
        # the one look that keeps the other side's ids out of a packet
        self.assertEqual(found, [
            """for nid, tab in conn.execute("SELECT id, json_extract(extra, '$.tab') FROM node WHERE side='ai'"):"""])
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
            with self.assertRaisesRegex(Refused, "not a node of the user's side") as e:
                upacket.walk_packet(self.conn, self.r[nid])
            self.assertNotIn(nid, str(e.exception))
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


SECRET = "zebra crossing words"
MARK = "sealed prediction (Claude's, not the user's position): " + SECRET
SPELT = {"plain": MARK, "zero-width": MARK.replace("sealed", "sea\u200bled"),
         "wide": MARK.replace("prediction", "".join(chr(ord(c) + 0xFEE0) for c in "prediction")),
         "past ASCII": "caf\u00e9 \U0001d400 " + MARK}


#: the id `a-one` of the other side's, each in one disguise
DISGUISED = {"tags": "a-<b>one</b>", "a tag after": "a&#45;one<br>and", "another tag": "a-<x>one</x>", "tags and a break": "a-<b>one</b><br>and",
             "in a tag": '<b title="a&#45;one">', "emphasis": "a-**one**",
             "entity": "a&#45;one", "entity in an entity": "a&amp;#45;one", "zero-width": "a-\u200bone", "shape": "a-o\ufe0fne",
             "wide": "a\uff0d\uff4fne", "non-breaking hyphen": "a\u2011one", "short dash": "a\u2013one", "capitals": "A-One",
             "all at once": "<i>A</i>&#8209;*O\u200bn*\uff25"}


class TLeaks(Base):
    """What may not reach a clean reader, for each kind of packet; `kept`: the words that must still stand."""

    def put(self, *rows):
        self.n = getattr(self, "n", 0) + 1
        K._attempt(self.h, "import", {"seed": "leak%d" % self.n}, lambda t: [t.put(*r) for r in rows])

    def thesis(self, nid, ord_, title, text, voice="user", side=None):
        return ("thesis", {"node": self.r[nid], "ord": ord_},
                {"title": title, "text": text, "voice": voice, "side": side})

    def item(self, nid, kind, ord_, body, ascii_=True, lead=None):
        return ("item", {"node": self.r[nid], "kind": kind, "ord": ord_},
                {"body": json.dumps(body, ensure_ascii=ascii_), "lead": lead})

    def packet(self, kind, anchor="u-water"):
        return upacket.build(self.conn, kind, QUESTION, self.r[anchor] if kind == "walk" else None).text

    def each(self):
        for kind in upacket.KINDS:
            with self.subTest(packet=kind):
                yield kind, self.packet(kind)

    # -- a thesis of the other side
    def test_an_ai_thesis_first(self):
        self.put(self.thesis("u-water", 0, "machine title", "machine words", "draft", "ai"),
                 self.thesis("u-water", 2, "mornings hold", "water in the morning", "user"),
                 self.thesis("u-beds", 0, "machine title", "machine words", "draft", "ai"))
        for kind, t in self.each():
            self.assertNotIn("machine title", t)
            self.assertNotIn("machine words", t)
            self.assertNotIn("an AI-side reading", t)
            if kind == "view":
                self.assertRegex(t, r"\[u-water\] mornings hold \(.*\) voice user")
                self.assertIn("[u-water] how often is the garden watered voice user\n  water in the morning", t)
                self.assertRegex(t, r"\[u-beds\] when are the beds turned \(.*\) voice unmarked")
            else:
                self.assertIn("  voice user: mornings hold water in the morning", t)

    def test_an_ai_thesis_after(self):
        for kind, t in self.each():                                    # seed_view's own, on u-water at ord 1
            self.assertNotIn("an AI reading", t)
            self.assertNotIn("an AI-side reading", t)
            self.assertIn("water holds", t)

    # -- an ask
    def asks(self, nid, *ords):
        return ("node", {"rid": self.r[nid]}, {"extra": json.dumps({"dictated": {str(o): "line-1" for o in ords}})})

    def test_an_ask_is_no_answer(self):
        self.put(self.thesis("u-water", 0, "ask title one", "ask words one"),
                 self.thesis("u-water", 2, "mornings hold", "water in the morning", "assent"),
                 self.thesis("u-water", 3, "ask title two", "ask words two"),
                 self.thesis("u-water", 4, "evenings too", "water at dusk"), self.asks("u-water", 0, 3),
                 self.thesis("u-beds", 0, "ask title three", "ask words three"), self.asks("u-beds", 0))
        for kind, t in self.each():
            self.assertNotIn("ask title", t)
            self.assertNotIn("ask words", t)
            self.assertIn("mornings hold", t)
            if kind == "view":
                self.assertIn("[u-water] how often is the garden watered voice assent\n  water in the morning", t)
                self.assertRegex(t, r"\[u-beds\] when are the beds turned \(.*\) voice unmarked")
                self.assertRegex(t, r"(?m)^\[u-beds\] when are the beds turned voice unmarked$")
            else:
                self.assertIn("  voice user: evenings too water at dusk", t)
                self.assertRegex(t, r"(?m)\[u-beds\].* when are the beds turned$")

    # -- a sealed prediction's words
    def test_a_marked_thesis(self):
        for how, mark in SPELT.items():
            for nid in ("u-water", "u-beds"):                          # the walk's anchor, and a sibling
                self.put(self.thesis(nid, 0, "hit: a lesson", "read the beds first. " + mark))
                with self.subTest(how=how, node=nid):
                    for kind, t in self.each():
                        self.assertNotIn("zebra", t)
                        self.assertIn("hit: a lesson", t)
                        self.assertIn("read the beds first.", t)
            for title, text in (("title stands " + mark, SECRET), ("title stands sealed", mark[len("sealed "):])):
                if text != SECRET and how != "plain":
                    continue
                self.put(self.thesis("u-water", 0, title, text))
                with self.subTest(how=how, title=title):
                    for kind, t in self.each():
                        self.assertNotIn("zebra", t)
                        self.assertIn("title stands", t)
            self.put(self.thesis("u-water", 0, "water holds", "x"), self.thesis("u-beds", 0, "beds holds", "x"))

    def test_a_marked_later_thesis(self):
        self.put(self.thesis("u-water", 2, "later", "stands. " + MARK))
        for kind, t in self.each():
            self.assertNotIn("zebra", t)
            self.assertEqual("stands." in t, kind != "view")

    def test_a_marked_lead_is_cut_before_it_is_shortened(self):
        self.put(self.thesis("u-water", 0, "water holds", "Short words. " + MARK + ". " + "More of it. " * 100))
        self.assertIn("[u-water] how often is the garden watered voice user\n  Short words.\n",
                      self.packet("view"))

    def test_marked_bodies_and_items(self):
        for how, mark in SPELT.items():
            words = "graded hit. the lesson stands. " + mark
            for esc in (True, False):
                self.put(("node", {"rid": self.r["u-water"]}, {"body": json.dumps([words, SECRET], ensure_ascii=esc)}),
                         ("node", {"rid": self.r["u-beds"]}, {"body": words}),
                         self.item("u-water", "note", 0, {"body": words, "section": "pending", "esc": esc}, esc),
                         self.item("u-water", "note", 1, words, esc),
                         self.item("u-water", "note", 2, {"body": SECRET}, esc, lead=words),
                         self.item("u-water", "work", 0, {"key": "k", "work": "a made-up book", "note": words}, esc))
                with self.subTest(how=how, escaped=esc):
                    for kind, t in self.each():
                        self.assertNotIn("zebra", t)
                        self.assertNotIn("Claude", t)
                        if kind == "whole":
                            self.assertEqual(t.count("the lesson stands."), 6)
                            self.assertIn('"section": "pending"', t)
                            self.assertIn('"work": "a made-up book"', t)

    def test_an_item_with_no_mark_is_as_it_was(self):
        self.put(self.item("u-water", "note", 0, {"body": "caf\u00e9, a sealed prediction in prose", "section": "n"}))
        self.assertIn('  note: {"body": "caf\\u00e9, a sealed prediction in prose", "section": "n"}', self.packet("whole"))

    # -- the mark broken by markup, by escapes, or from one string into the next
    BROKEN = {"tags": "sea<b>led</b> prediction <i>(</i>x): ", "emphasis": "**sealed** _prediction_ `(`x): ",
              "entities": "&#115;ealed&nbsp;prediction &#40;x): ", "escapes": "\\u0073ealed prediction \\u0028x): "}

    def test_a_mark_that_markup_breaks(self):
        for how, mark in self.BROKEN.items():
            words = "the lesson stands. " + mark + SECRET
            self.put(self.thesis("u-water", 0, "water holds", words), self.thesis("u-beds", 0, "beds hold", words),
                     ("node", {"rid": self.r["u-seeds"]}, {"body": words}), self.item("u-water", "note", 0, {"body": words}),
                     self.item("u-water", "work", 0, "x", lead=words))
            with self.subTest(how=how):
                for kind, t in self.each():
                    self.assertNotIn("zebra", t)
                    self.assertEqual(t.count("the lesson stands."), {"view": 2, "walk": 2, "whole": 5}[kind])
                for text in (words, json.dumps(words), "1 < " + words + " > 2"):
                    with self.assertRaisesRegex(Refused, "^packet-leak: the mark"):
                        upacket._packet(self.conn, text, [])

    def test_a_mark_over_two_strings(self):
        rest = "diction (x): " + SECRET
        for how, body, lead in (("list", ["it stands. sealed pre", rest, "zebra"], None),
                                ("runs", {"a": [{"t": "it stands. sealed pre"}, {"t": rest}], "n": 3, "z": "zebra"}, None),
                                ("then whole", ["it stands. sealed pre", rest, MARK], None),
                                ("lead and body", rest, "it stands. sealed pre")):
            self.put(self.item("u-water", "note", 0, body, lead=lead),
                     ("node", {"rid": self.r["u-beds"]}, {"body": json.dumps(body) if lead is None else None}))
            with self.subTest(how=how):
                t = self.packet("whole")
                self.assertNotIn("zebra", t)
                self.assertNotIn("diction", t)
                self.assertNotIn("sealed", t)
                self.assertEqual(t.count("it stands."), 2 if lead is None else 1)

    def test_the_strings_before_a_split_mark_stand_whole(self):
        self.put(self.item("u-water", "note", 0, ["one", "two", 3, {"a": "four"}, "five. sealed", "prediction (x)", "zebra"]))
        self.assertIn('  note: ["one", "two", 3, {"a": "four"}, "five. ", "", ""]', self.packet("whole"))

    def test_a_tradition_s_own_thesis_stands(self):
        self.put(self.thesis("t-craft", 0, "craft", "turn the soil", None, "tradition"))
        self.assertIn("craft turn the soil", self.packet("whole"))

    def test_markup_with_no_mark_stands(self):
        words = "a <b>sealed</b> *prediction* &amp; 1 < 2, so 3 > 2"
        self.put(self.thesis("u-water", 0, "water holds", words))
        for kind, t in self.each():
            self.assertIn(words, t)

    # -- a pointer
    def test_a_definition_that_points_across(self):
        self.put(("alias", {"owner": core.DEFAULT_OWNER, "old": "older", "new": "old-one"}, {"seq": 1}),
                 ("alias", {"owner": core.DEFAULT_OWNER, "old": "old-one", "new": "a-one"}, {"seq": 1}),
                 self.item("u-water", "definition", 0, {"word": "soak", "body": "a slow watering", "question": "a-one"}),
                 self.item("u-water", "definition", 1, {"word": "damp", "body": "not dry", "tradition": {"to": "older"}}),
                 self.item("u-water", "definition", 2, {"word": "hollow", "tradition": {"to": "a-two"}}),
                 self.item("u-water", "definition", 3, {"word": "bed", "body": "a plot", "question": "u-beds"}))
        for kind, t in self.each():
            for gone in ("a-one", "a-two", "older", "old-one", "hollow"):
                self.assertNotIn(gone, t)
            if kind == "whole":
                self.assertIn('  definition: {"word": "soak", "body": "a slow watering"}', t)
                self.assertIn('  definition: {"word": "damp", "body": "not dry"}', t)
                self.assertIn('"question": "u-beds"', t)               # one to the user's own node stands

    # -- the last look
    def test_the_packet_is_refused(self):
        self.put(("node", {"owner": core.DEFAULT_OWNER, "id": "clay"}, {"side": "ai", "question": "x", "seq": 1}),
                 ("alias", {"owner": core.DEFAULT_OWNER, "old": "a-gone", "new": "a-two"}, {"seq": 1}))
        for text in ("the clay is wet", "a-onerous, not-a-one", "a sealed prediction in prose", '"word": "clay"'):
            self.assertEqual(upacket._packet(self.conn, text, []).text, text)
        for text in ["zebra " + m for m in SPELT.values()] + [json.dumps("zebra " + m) for m in SPELT.values()] + [
                "zebra a-one.", "zebra (a-gone)", "zebra [clay]", 'zebra {"question": "clay"}', 'zebra {"to":"clay"}',
                "zebra \\u0061-one"]:
            with self.subTest(text=text), self.assertRaisesRegex(Refused, "^packet-leak") as e:
                upacket._packet(self.conn, text, [])
            for w in ("zebra", "a-one", "a-gone", "clay", "Claude"):
                self.assertNotIn(w, str(e.exception))

    def test_a_disguised_id_refuses_each_kind(self):
        for how, words in DISGUISED.items():
            self.put(self.thesis("u-water", 0, "water holds", "zebra %s says" % words))
            for kind in upacket.KINDS:
                with self.subTest(how=how, packet=kind), self.assertRaises(Refused) as e:
                    self.packet(kind)
                self.assertEqual(str(e.exception), "packet-leak: an id of the other side's stands in the packet, in "
                                 "what it says of [u-water]: not carried")

    def test_a_disguised_plain_word_is_sought_as_an_id_alone(self):
        self.put(("node", {"owner": core.DEFAULT_OWNER, "id": "clay"}, {"side": "ai", "question": "x", "seq": 1}))
        for text in ("the cl<b>ay</b> is wet, Clay, **clay**", "[the clay]", '"word": "Clay"'):
            self.assertEqual(upacket._packet(self.conn, text, []).text, text)
        for text in ("[cl<b>ay</b>]", "[**clay**]", "[Clay]", "[cl\u200bay]", '{"question": "cl&#97;y"}'):
            with self.subTest(text=text), self.assertRaisesRegex(Refused, "^packet-leak"):
                upacket._packet(self.conn, text, [])

    def test_what_only_resembles_an_id_stands(self):
        """`Canon` is an id of letters with a capital: a word too, so no other capitals of it are one."""
        self.put(*[("node", {"owner": core.DEFAULT_OWNER, "id": i}, {"side": "ai", "question": "x", "seq": 1})
                   for i in ("Canon", "u-Beds", "a_two")])
        words = ("a canon of the garden; a-<b>one</b>rous, not-a-**one**, a\u2014one, a one, A1, atwo, a - one, "
                 "<i>sealed</i> prediction, the letters \"sealed prediction\" quoted, 1 < 2 &amp; 3 > 2")
        self.assertEqual(upacket._packet(self.conn, words, []).text, words)
        self.put(self.thesis("u-water", 0, "water holds", words))
        for kind, t in self.each():                                    # and the user's own [u-beds] is printed in each
            self.assertIn(words, t)
            self.assertIn("[u-beds]", t)
        for text in ("a Ca<b>non</b>", "[canon]", "an A_Two"):
            with self.subTest(text=text), self.assertRaisesRegex(Refused, "^packet-leak"):
                upacket._packet(self.conn, text, [])

    def test_an_id_by_an_underscore_or_in_a_compound_of_ids(self):
        self.put(*[("node", {"owner": core.DEFAULT_OWNER, "id": i}, {"side": side, "question": "x", "seq": 1})
                   for i, side in (("a_two", "ai"), ("ai-0123456789ab", "ai"), ("clay", "ai"), ("a-one_bed", "user"),
                                   ("a-one-a-two", "user"))])
        long = "ai-0123456789ab"
        for text in ("_a_two_ says", "__a_two__ says", "a_two_v2", "v_a-one", "_a-one", "a-one-a-two-a-one", "a_two-a-one",
                     "%s-a-one-u-water" % long, "u-water-%s" % long, "clay-a-one", "%s--%s" % (long, long), "%s--it" % long,
                     "_A_Two_", "a-one_beds", "a-<b>one</b>-u-water"):
            with self.subTest(text=text), self.assertRaisesRegex(Refused, "^packet-leak"):
                upacket._packet(self.conn, "see %s now" % text, [])
            with self.subTest(question=text), self.assertRaisesRegex(Refused, "^packet-leak"):
                ask._question_filtered(self.conn, "see %s now" % text)
        for text in ("x-a-one", "a-ones", "xa_two", "a_twos", "x-%s" % long, "the clay-water pot", "a-one_bed", "_a-one_bed_",
                     "a-one-a-two", "water_beds"):              # the last but one an id of the user's own
            with self.subTest(stands=text):
                self.assertEqual(upacket._packet(self.conn, "see %s now" % text, []).text, "see %s now" % text)
        for kind, t in self.each():                              # and each packet prints the user's own two
            if kind != "walk":
                self.assertIn("[a-one_bed]", t)

    def test_an_id_in_the_user_s_own_words_refuses_each_kind(self):
        self.put(self.thesis("u-water", 0, "see a-one", "as a-one says"))
        for kind in upacket.KINDS:
            with self.subTest(packet=kind), self.assertRaisesRegex(Refused, "packet-leak"):
                self.packet(kind)

    def test_a_tab_of_the_other_side(self):
        self.put(("node", {"rid": self.r["a-one"]}, {"extra": json.dumps({"tab": "18829c81-made"})}),
                 ("node", {"rid": self.r["a-two"]}, {"extra": json.dumps({"tab": "shared-tab"})}),
                 ("node", {"rid": self.r["u-beds"]}, {"extra": json.dumps({"tab": "shared-tab"})}),
                 self.thesis("u-water", 0, "see shared-tab", "x"))
        for kind, t in self.each():
            self.assertIn("see shared-tab", t)                         # a user's node stands there too
        self.put(self.thesis("u-water", 0, "see 18829c81-made", "x"))
        for kind in upacket.KINDS:
            with self.subTest(packet=kind), self.assertRaisesRegex(Refused, "^packet-leak"):
                self.packet(kind)

    def test_a_refusal_says_where_and_no_word(self):
        for nid in ("u-water", "u-beds"):
            for words in ("as a-one says", "[a-one] says"):
                self.put(self.thesis("u-water", 0, "x", "x"), self.thesis("u-beds", 0, "x", "x"), self.thesis(nid, 0, "", words))
                for kind in upacket.KINDS:
                    with self.subTest(packet=kind, node=nid, words=words), self.assertRaises(Refused) as e:
                        self.packet(kind)
                    self.assertEqual(str(e.exception), "packet-leak: an id of the other side's stands in the packet, in "
                                     "what it says of [%s]: not carried" % nid)
        self.put(self.thesis("u-beds", 0, "x", "x"), ("node", {"rid": self.r["u-beds"]}, {"question": "when " + MARK}))
        for kind in upacket.KINDS:
            with self.subTest(packet=kind), self.assertRaisesRegex(Refused, r"mark .* in what it says of \[u-beds\]: not"):
                self.packet(kind)

    def test_no_run_on_a_refused_packet(self):
        self.put(("node", {"rid": self.r["u-water"]}, {"question": "how often " + MARK}))
        stub = K.Stub(answers=(ANSWER,))
        for kind in upacket.KINDS:
            with self.subTest(packet=kind), self.assertRaisesRegex(Refused, "packet-leak"):
                ask.seal_turn(K.actor("sitting"), "reader", QUESTION, packet=kind, runner=stub, home=self.h,
                              **({"anchor": "u-water"} if kind == "walk" else {}))
        self.assertEqual(stub.runs(), 0)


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
        self.assertIn("declines to pick, and say in the reason what is missing", stub.prompts[0][0])
        self.assert_clean(stub.prompts[0][1])

    def test_every_kind_is_told_to_decline(self):
        for kind in upacket.KINDS:
            stub = K.Stub(answers=(ANSWER,))
            ask.seal_turn(K.actor("sitting"), "reader", QUESTION, packet=kind, runner=stub, home=self.h,
                          **({"anchor": "u-water"} if kind == "walk" else {}))
            with self.subTest(packet=kind):
                self.assertIn("Where they cannot decide it, predict that the person declines to pick, and say in the reason "
                              "what is missing.", stub.prompts[0][0])

    def test_refusals_before_any_run(self):
        stub = K.Stub(answers=(ANSWER,))
        before = self.rows()
        cases = [
            (self.sit, dict(packet="/tmp/x"), "view, walk or whole"),
            (self.sit, dict(packet=None), "view, walk or whole"),
            (self.sit, dict(packet="whole", anchor="u-water"), "takes no anchor"),
            (self.sit, dict(packet="walk"), "needs --anchor"),
            (self.sit, dict(packet="view", anchor="u-water"), "takes no anchor"),
            (self.sit, dict(packet="walk", anchor="a-one"), "^no node 'a-one' to anchor the walk$"),
            (self.sit, dict(packet="walk", anchor=str(self.r["a-one"])), "^no node '%d' to anchor the walk$" % self.r["a-one"]),
            (self.sit, dict(packet="walk", anchor="no-such"), "^no node 'no-such' to anchor the walk$"),
            (self.sit, dict(packet="walk", anchor="t-craft"), "not a node of the user's side"),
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

    def test_an_anchor_of_the_other_side_is_not_there(self):
        """By the command: the refusals of an AI node's id, alias and number and of what is no node differ in the word given
        alone, and a number past SQLite's is refused as they are."""
        K._attempt(self.h, "import", {"alias": 1}, lambda t: [
            t.put("alias", {"owner": core.DEFAULT_OWNER, "old": old}, {"new": new}) for old, new in (("old-one", "a-one"),
                                                                                                  ("old-water", "u-water"))])
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        qfile = os.path.join(root, "made-up", "scratchpad", "q.txt")
        os.makedirs(os.path.dirname(qfile))
        with open(qfile, "w") as fh:
            fh.write(QUESTION)
        stub = K.Stub(answers=(ANSWER,))

        def go(word):
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.dict(os.environ, K.call(self.h, "sitting")), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                code = cli.main(["seal-turn", "reader", "--question", qfile, "--packet", "walk", "--anchor", word], runner=stub)
            return code, out.getvalue(), err.getvalue()
        said = set()
        for word in ("a-one", "old-one", str(self.r["a-one"]), "nope", "987654", "9" * 20, "9" * 5000, "a\udcff"):
            code, out, err = go(word)
            self.assertEqual(code, 4, err)
            self.assertIn(repr(word), err)
            said.add(err.replace(repr(word), "WORD"))
            if word != "a-one":
                self.assertNotIn("a-one", out + err)
        self.assertEqual(said, {"REFUSED no node WORD to anchor the walk\n"})
        self.assertEqual(stub.runs(), 0)
        for word in ("u-water", "old-water", str(self.r["u-water"])):
            self.assertEqual(go(word)[0], 0, word)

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
