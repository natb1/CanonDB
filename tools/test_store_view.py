"""Tests of the view (B4, wave 3): parts A, B, C of the user's side; the AI rid list; the gate; one write per act.
Made-up rows only (store_testkit.seed_view); temporary PRINCIPAL_HOME; no model call.

Run: cd tools && python3 -m unittest test_store_view"""
import contextlib
import io
import json
import os
import re
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from hypo import record  # noqa: E402
from store import cli, core, journal, paths, project, rank, view  # noqa: E402
from store.roles import Actor, Refused  # noqa: E402

SUBJECT = "garden letters"
ID = re.compile(r"\[([A-Za-z0-9][\w.:\-]*)\]")


def _put(h, apply):
    return K._attempt(h, "import", {"test": "view"}, apply)


def _node(t, nid, side, q, title=None, text=None, voice=None, parent=None, project="p1"):
    t.put("node", {"owner": core.DEFAULT_OWNER, "id": nid}, {"side": side, "project": project, "question": q,
                                                              "seq": t.seq})
    rid = t.node(core.DEFAULT_OWNER, nid)["rid"]
    if title is not None or text is not None:
        t.put("thesis", {"node": rid, "ord": 0}, {"title": title, "text": text, "voice": voice})
    if parent is not None:
        t.put("edge", {"src": t.node(core.DEFAULT_OWNER, parent)["rid"], "thesis": 0, "kind": "term", "dst": rid,
                       "relation": ""}, {})
    return rid


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.s = K.seed_view(self.h)

    def conn(self):
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        return c

    def parts(self, kind="user", subject=None, scope="all"):
        return view.build_view(self.conn(), kind, scope, subject=subject)

    def by(self, parts):
        return {p["part"]: p for p in parts}

    def text(self, parts):
        return "\n".join(p["text"] for p in parts)


class T1Parts(Base):
    def test_a_b_no_c_without_subject(self):
        ps = self.by(self.parts())
        self.assertEqual(sorted(ps), ["A-001", "B-001"])
        self.assertIn("C at the first prompt", ps["A-001"]["text"].splitlines()[0])
        ps = self.by(self.parts(subject=SUBJECT))
        self.assertEqual(sorted(ps), ["A-001", "B-001", "C-001"])
        self.assertNotIn("C at the first prompt", ps["A-001"]["text"])

    def test_c_in_rank_order_within_bounds(self):
        c = self.parts(subject=SUBJECT)[-1]
        self.assertEqual(c["part"], "C-001")
        conn = self.conn()
        order = rank.rank_leads(conn, ("user",), SUBJECT, rids=view._user_rids(conn, "all"))
        got = [int(k[2:]) for k in c["keys"]]
        self.assertEqual(got, [r for r in order if r in got])          # rank order kept
        self.assertEqual(got, order)                                   # all fit on this seed
        self.assertLessEqual(len(c["text"]), view.C_MAX)
        printed = [m.group(1) for m in re.finditer(r"^\[([^\]]+)\]", c["text"], re.M) if m.group(1) != "view C seq"]
        self.assertEqual(printed[1:] if printed and printed[0].startswith("view") else printed,
                         [view._nid(conn, r) for r in got])

    def test_c_fills_to_floor_and_stops_at_max(self):
        def apply(t):
            for i in range(60):
                _node(t, f"u-extra{i:02d}", "user", f"garden letters extra {i}", "extra",
                      "Garden letters are kept. " * 20, "user", parent="u-root")
        _put(self.h, apply)
        c = self.parts(subject=SUBJECT)[-1]
        self.assertLessEqual(len(c["text"]), view.C_MAX)
        self.assertGreaterEqual(len(c["text"]), view.C_FLOOR)
        n_user = len(view._user_rids(self.conn(), "all"))
        self.assertLess(len(c["keys"]), n_user)                       # the cut happened

    def test_c_skips_a_lead_longer_than_the_room_below_floor(self):
        real = view.render_lead
        conn = self.conn()
        first = rank.rank_leads(conn, ("user",), SUBJECT, rids=view._user_rids(conn, "all"))[0]

        def fat(c, rid):
            return "x" * (view.C_MAX + 1) if rid == first else real(c, rid)
        view.render_lead = fat
        self.addCleanup(setattr, view, "render_lead", real)
        c = self.parts(subject=SUBJECT)[-1]
        self.assertNotIn(f"l:{first}", c["keys"])
        self.assertTrue(c["keys"])                                     # the next were tried


class T2NoAI(Base):
    def setUp(self):
        super().setUp()
        _put(self.h, lambda t: _node(t, "a-lure", "ai", "garden letters garden letters", "lure",
                                     "garden letters of the machine", "draft", parent="a-root"))

    def test_no_ai_anything_in_user_parts(self):
        text = self.text(self.parts(subject=SUBJECT))
        conn = self.conn()
        ai = conn.execute("SELECT rid, id, question FROM node WHERE side='ai'").fetchall()
        for rid, nid, q in ai:
            self.assertNotIn(f"[{nid}]", text)
            self.assertNotIn(nid, text)
            self.assertNotIn(q, text)
            self.assertNotIn(f"rid {rid} parent", text)
        for word in ("machine", "attenuation", "guard", "prior misses", "AI"):
            self.assertNotIn(word, text)
        keys = [k for p in self.parts(subject=SUBJECT) for k in p["keys"]]
        ai_rids = {r for r, _, _ in ai}
        self.assertFalse([k for k in keys if k[:2] in ("n:", "l:") and int(k[2:]) in ai_rids])

    def test_fail_case_without_the_cut(self):
        """The lure shares every subject word: ranked over every side, it would lead."""
        conn = self.conn()
        lure = conn.execute("SELECT rid FROM node WHERE id='a-lure'").fetchone()[0]
        every = [r[0] for r in conn.execute("SELECT rid FROM node WHERE side IN ('user', 'ai')")]
        words = rank.bm25({r: rank.node_text(conn, r) for r in every}, SUBJECT)
        self.assertEqual(max(words, key=words.get), lure)
        self.assertIn(lure, rank.rank_leads(conn, ("user", "ai"), SUBJECT)[:3])
        self.assertNotIn(f"l:{lure}", self.parts(subject=SUBJECT)[-1]["keys"])

    def test_no_count_of_ai_rows(self):
        """Adding AI rows changes no character of the user parts (stamp time fixed)."""
        before = view.build_view(self.conn(), "user", "all", subject=SUBJECT, seq=7, at="2026-01-01T00:00:00Z")

        def apply(t):
            for i in range(5):
                _node(t, f"a-more{i}", "ai", f"garden letters {i}", "x", "garden letters", "draft", parent="a-root")
        _put(self.h, apply)
        after = view.build_view(self.conn(), "user", "all", subject=SUBJECT, seq=7, at="2026-01-01T00:00:00Z")
        self.assertEqual(before, after)

    def test_ai_thesis_on_user_node_stays(self):
        """Reading W7: an AI-side thesis on a user node stays with its voice; the node is the user's."""
        conn = self.conn()
        conn2 = core.open_store(self.h, "ro")
        self.addCleanup(conn2.close)
        self.assertEqual(conn2.execute("SELECT count(*) FROM thesis t JOIN node n ON n.rid=t.node "
                                       "WHERE n.id='u-water' AND t.side='ai'").fetchone()[0], 1)
        self.assertIn("[u-water]", self.text(self.parts()))
        del conn


class T3Voices(Base):
    def test_four_labels_on_their_nodes(self):
        b = self.by(self.parts())["B-001"]["text"]
        conn = self.conn()
        for nid, voice in conn.execute("SELECT n.id, t.voice FROM node n JOIN thesis t ON t.node=n.rid AND t.ord=0"
                                       " WHERE n.side='user'"):
            line = [ln for ln in b.splitlines() if f"[{nid}]" in ln][0]
            self.assertTrue(line.endswith(f"voice {voice or 'unmarked'}"), line)
        for v in ("user", "assent", "draft", "unmarked"):
            self.assertIn(f"voice {v}", b)

    def test_null_reads_unmarked(self):
        _put(self.h, lambda t: _node(t, "u-null", "user", "a null-voiced question", "null holds", "words", None,
                                     parent="u-root"))
        b = self.by(self.parts())["B-001"]["text"]
        line = [ln for ln in b.splitlines() if "[u-null]" in ln][0]
        self.assertTrue(line.endswith("voice unmarked"), line)
        self.assertNotIn("voice None", b)
        lead = view.render_lead(self.conn(), self.conn().execute("SELECT rid FROM node WHERE id='u-null'"
                                                                 ).fetchone()[0])
        self.assertIn("voice unmarked", lead)


class T4PartA(Base):
    def a(self):
        return self.by(self.parts())["A-001"]

    def test_open_owed_one_line_each(self):
        a = self.a()
        lines = a["text"].splitlines()
        for oid in self.s["owed"]:
            got = [ln for ln in lines if ln.startswith(f"[{oid}]")]
            self.assertEqual(len(got), 1)
            self.assertLessEqual(len(got[0]), view.A_LINE)
            self.assertIn(oid, a["keys"])
        self.assertNotIn(self.s["closed"], a["text"])
        self.assertNotIn(self.s["closed"], a["keys"])

    def test_long_owed_cut_to_a_line(self):
        _put(self.h, lambda t: t.put("owed", {"id": "ow-long"}, {"kind": "failed", "text": "word " * 200,
                                                                 "opened": "2026-01-01T00:05:00Z"}))
        line = [ln for ln in self.a()["text"].splitlines() if ln.startswith("[ow-long]")][0]
        self.assertLessEqual(len(line), view.A_LINE)

    def test_held_batch_whole_with_class(self):
        a = self.a()["text"]
        held = [r for r in self.s["reports"] if r.startswith("report-held-")]
        oldest = held[0]
        line = [ln for ln in a.splitlines() if ln.startswith(f"[{oldest}]")][0]
        self.assertIn("Is the gate left open at night?", line)
        self.assertIn("class household", line)
        self.assertIn(f"and {len(held) - 1} more held in this batch", line)
        for other in held[1:]:
            self.assertNotIn(other, a)
        self.assertNotIn("Does the market sell seeds?", a)

    def test_two_held_of_one_session_one_more(self):
        """Fail side: with one of three answered (closed), the batch says 1 more and the next shows."""
        held = [r for r in self.s["reports"] if r.startswith("report-held-")]
        _put(self.h, lambda t: t.put("owed", {"id": held[0]}, {"closed": "2026-01-09T00:00:00Z"}))
        a = self.a()["text"]
        self.assertIn("and 1 more held in this batch", a)
        self.assertIn("Does the market sell seeds?", a)
        self.assertNotIn(held[0], a)

    def test_held_of_two_sessions_two_batches(self):
        import hashlib
        q = "Is the shed locked?"
        qsha = hashlib.sha256(q.encode()).hexdigest()
        def apply(t):
            t.put("verdict", {"question_sha": qsha}, {"state": "held", "class": "places", "origin": "line",
                                                      "seq": t.seq})
            t.put("owed", {"id": f"report-held-{qsha[:12]}"}, {
                "kind": "report", "text": K._report_text(qsha, q, "places", session="s-other"),
                "opened": "2026-01-03T00:09:00Z"})
        _put(self.h, apply)
        a = self.a()["text"]
        self.assertIn(q, a)
        self.assertEqual(a.count("held in this batch"), 1)            # the lone one has no count

    def test_report_names_rid_never_ai_text(self):
        _put(self.h, lambda t: t.put("owed", {"id": "report-divergence-1"}, {
            "kind": "report", "opened": "2026-01-03T00:08:00Z",
            "text": json.dumps({"kind": "divergence", "rid": 17, "answer": "the machine's secret words"})}))
        a = self.a()["text"]
        line = [ln for ln in a.splitlines() if ln.startswith("[report-divergence-1]")][0]
        self.assertIn("rid 17", line)
        self.assertIn("divergence", line)
        self.assertNotIn("secret", a)
        sample = [r for r in self.s["reports"] if r.startswith("report-sample-")][0]
        sline = [ln for ln in a.splitlines() if ln.startswith(f"[{sample}]")][0]
        self.assertIn("Are letters answered in ink?", sline)          # R8: a sampled report's question is in A
        self.assertIn("class dates", sline)

    def test_unfriendly_report_rows(self):
        """JUDGE S0-3 B2: a report row written by another kind carries no AI text into A: a free-text kind, a
        held-shaped body under another id, a question whose sha is not its question_sha, one with no verdict row,
        a class out of triage's set."""
        import hashlib
        ai = "THE-AI-POSITION " * 120
        q = "A made-up question that was never triaged?"
        qsha = hashlib.sha256(q.encode()).hexdigest()
        rows = {
            "rep-u1": {"kind": ai, "rid": 3},
            "rep-u2": {"kind": "held", "question_sha": qsha, "class": "names", "question": ai},
            f"report-held-{qsha[:12]}": {"kind": "held", "question_sha": qsha, "class": "names", "question": ai},
            f"report-sample-{qsha[:12]}": {"kind": "sample", "question_sha": qsha, "class": "names", "question": q},
        }
        def apply(t):
            for i, (oid, body) in enumerate(rows.items()):
                t.put("owed", {"id": oid}, {"kind": "report", "text": json.dumps(body),
                                            "opened": f"2026-01-03T00:1{i}:00Z"})
        _put(self.h, apply)
        a = self.a()["text"]
        self.assertNotIn("THE-AI-POSITION", a)
        self.assertNotIn(q, a)                                         # no verdict row of that sha
        self.assertIn("[rep-u1] report rid 3", a)
        q2 = "A made-up triaged question?"
        s2 = hashlib.sha256(q2.encode()).hexdigest()
        _put(self.h, lambda t: (t.put("verdict", {"question_sha": s2}, {"state": "clear", "class": "x", "origin": "line",
                                                                          "seq": t.seq}),
                                t.put("owed", {"id": f"report-sample-{s2[:12]}"}, {"kind": "report", "opened":
                                      "2026-01-03T00:20:00Z", "text": json.dumps({"kind": "sample", "question_sha": s2,
                                                                                  "class": "a made-up AI class", "question": q2})})))
        line = [ln for ln in self.a()["text"].splitlines() if ln.startswith(f"[report-sample-{s2[:12]}]")][0]
        self.assertIn(q2, line)
        self.assertIn("class none", line)                              # a class out of triage's set

    def test_conventions(self):
        self.assertIn("conventions: none", self.a()["text"])
        _put(self.h, lambda t: t.put("doc", {"owner": core.DEFAULT_OWNER, "kind": "conventions", "id": "sitting"},
                                     {"body": json.dumps({"text": "made-up convention: plain words"})}))
        a = self.a()
        self.assertIn("conventions: made-up convention: plain words", a["text"])
        self.assertIn("conventions:sitting", a["keys"])

    def test_spill_to_a002_c_unchanged(self):
        before_c = view.build_view(self.conn(), "user", "all", subject=SUBJECT, seq=3, at="2026-01-01T00:00:00Z")[-1]

        def apply(t):
            for i in range(120):
                t.put("owed", {"id": f"ow-many-{i:03d}"}, {"kind": "job", "text": f"made-up job {i} " + "y" * 120,
                                                           "opened": "2026-01-02T00:00:00Z"})
        _put(self.h, apply)
        ps = view.build_view(self.conn(), "user", "all", subject=SUBJECT, seq=3, at="2026-01-01T00:00:00Z")
        names = [p["part"] for p in ps]
        self.assertIn("A-002", names)
        a1 = self.by(ps)["A-001"]["text"].splitlines()[0]
        self.assertIn("A continues in A-002", a1)
        self.assertEqual(ps[-1], before_c)
        self.assertNotIn("ow-many", ps[-1]["text"])
        for p in ps:
            self.assertLess(len(p["text"]), view.PART_MAX)
        joined = "\n".join(p["text"] for p in ps if p["part"].startswith("A-"))
        for i in range(120):
            self.assertIn(f"[ow-many-{i:03d}]", joined)                # never cut


class T4Owing(Base):
    """Part A's counts of what is owing (owing.py), and a report's numbers."""
    KEYS = ("owing:intents", "owing:cases", "owing:seals", "owing:anchors")

    def items(self):
        return view.a_items(self.conn())

    def owing(self):
        return {x["key"]: x["text"] for x in self.items() if x["key"].startswith("owing:")}

    def put(self, apply, actor=K.actor("sitting")):
        self.n = getattr(self, "n", 0) + 1
        core.attempt("write", actor, json.dumps({"test": self.n}).encode(), apply, home=self.h)

    def seal(self, sid, kind="reader", opened=None):
        def apply(t):
            t.put("seal", {"id": sid}, {"body": "words under seal", "sha256": "0", "sealed_at": "2026-01-01T00:00:00Z",
                                        "opened_at": opened, "answer": opened and "yes"})
            t.put("turn", {"id": "t-" + sid}, {"kind": "seal", "seq": t.seq, "meta": {"seal": sid, "kind": kind}})
        self.put(apply)

    def case(self, cid, seal, actor=K.actor("sitting")):
        self.put(lambda t: t.put("case", {"owner": core.DEFAULT_OWNER, "id": cid}, {"seal": seal, "seq": t.seq}), actor)

    def test_the_lines_come_and_go(self):
        before = self.items()
        self.assertEqual(self.owing(), {})
        intent = lambda i, done: self.put(lambda t: t.put("intent", {"id": i}, {  # noqa: E731
            "session": "s-x", "what": "a private aim", "done_seq": done, "seq": t.seq}))
        line = lambda block: self.put(lambda t: t.put("line", {"owner": core.DEFAULT_OWNER, "id": "L-x"}, {  # noqa: E731
            "state": "open", "body": {"anchors": [{"tab": "u-beds", "block": block}] * 3}, "seq": t.seq}))
        intent("i-1", None)
        intent("i-2", None)
        line("b-1")
        self.seal("sl-1")
        self.seal("sl-2", opened="2026-01-02T00:00:00Z")
        self.seal("sl-p", "prior")
        self.case("cs-1", "sl-2")
        now = self.items()
        self.assertEqual(self.owing(), {"owing:intents": "[owing:intents] intents left open: 2",
                                        "owing:cases": "[owing:cases] cases owing a grade: 1",
                                        "owing:seals": "[owing:seals] seals with no case: 1",
                                        "owing:anchors": "[owing:anchors] anchors not judged: 3"})
        self.assertEqual([x for x in now if not x["key"].startswith("owing:")], before)
        self.assertEqual([x["key"] for x in now if x["key"].startswith("owing:")], list(self.KEYS))
        text = self.text(self.parts())
        for x in self.owing().values():
            self.assertIn(x, text)
        intent("i-1", 1)
        self.assertEqual(self.owing()["owing:intents"], "[owing:intents] intents left open: 1")
        intent("i-2", 1)
        line("thesis:0")
        self.case("cs-2", "sl-1")
        self.put(lambda t: t.put("seal", {"id": "sl-1"}, {"opened_at": "2026-01-02T00:00:00Z", "answer": "yes"}))
        for i, (cid, sid) in enumerate((("cs-1", "sl-2"), ("cs-2", "sl-1"))):
            self.put(lambda t: t.put("prediction", {"id": 90 + i}, {"owner": core.DEFAULT_OWNER, "case": cid,
                                                                    "target": "user", "seal": sid, "verdict_ok": 1}))
        self.assertEqual(self.items(), before)                         # byte for byte what it was

    def test_an_imported_ungraded_case_raises_none(self):
        before = self.items()
        self.case("cs-old", "seal-v1", K.IMPORTER)
        self.assertEqual(self.items(), before)

    def report(self, oid, body):
        self.put(lambda t: t.put("owed", {"id": oid}, {"kind": "report", "opened": "2026-01-03T00:09:00Z",
                                                       "text": json.dumps(body)}))
        return next(x["text"] for x in self.items() if x["key"] == oid)

    def test_a_report_of_a_case_or_a_late_write_says_its_rids_and_count(self):
        self.assertEqual(self.report("r-1", {"kind": "case", "rids": [11, 12, 13], "note": "secret words"}),
                         "[r-1] report case rids 11, 12, 13")
        self.assertEqual(self.report("r-2", {"kind": "late", "rid": 7, "n": 4}), "[r-2] report late rid 7 count 4")
        self.assertEqual(self.report("r-3", {"kind": "late", "rids": ["secret", True, 5, None, 1.5], "n": "many"}),
                         "[r-3] report late rids 5")
        self.assertEqual(self.report("r-4", {"kind": "case", "rids": "secret", "n": True}), "[r-4] report case")

    def test_no_rid_is_cut_in_two(self):
        rids = [10 ** 11 + i for i in range(23)]
        self.assertEqual(self.report("r-5", {"kind": "case", "rids": rids[:20], "n": 20}),
                         "[r-5] report case rids " + ", ".join(map(str, rids[:20])) + " count 20")
        self.assertTrue(self.report("r-6", {"kind": "case", "rids": rids}).endswith(f"{rids[19]} and 3 more"))


class T5PartB(Base):
    def test_indentation_by_raiser_and_traditions(self):
        b = self.by(self.parts())["B-001"]["text"].splitlines()
        ind = {ID.search(ln).group(1): len(ln) - len(ln.lstrip(" ")) for ln in b if ln.lstrip().startswith("[")}
        self.assertEqual(ind["u-root"], 0)
        self.assertEqual(ind["u-garden"], 2)
        self.assertEqual(ind["u-beds"], 4)
        self.assertLess(b.index([x for x in b if "[u-garden]" in x][0]), b.index([x for x in b if "[u-beds]" in x][0]))
        self.assertIn("traditions: t-almanac t-craft", b)
        self.assertFalse([x for x in b if "[t-almanac]" in x])         # bare ids only
        garden = [x for x in b if "[u-garden]" in x][0]
        self.assertIn("(open 0, pending 0, traditions 1)", garden)

    def test_counts_open_pending(self):
        def apply(t):
            rid = t.node(core.DEFAULT_OWNER, "u-post")["rid"]
            t.put("item", {"node": rid, "kind": "work", "ord": 0}, {"lead": "w"})
            t.put("item", {"node": rid, "kind": "note", "ord": 0}, {"lead": "n"})
            t.put("item", {"node": rid, "kind": "note", "ord": 1}, {"lead": "n"})
        _put(self.h, apply)
        b = self.by(self.parts())["B-001"]["text"]
        self.assertIn("[u-post] post holds (open 1, pending 2, traditions 0)", b)

    def test_two_raisers_see_above(self):
        def apply(t):
            t.put("edge", {"src": t.node(core.DEFAULT_OWNER, "u-letters")["rid"], "thesis": 0, "kind": "term",
                           "dst": t.node(core.DEFAULT_OWNER, "u-market")["rid"], "relation": ""}, {})
        _put(self.h, apply)
        b = self.by(self.parts())["B-001"]["text"].splitlines()
        full = [x for x in b if "[u-market]" in x and "see above" not in x]
        see = [x for x in b if "[u-market] see above" in x]
        self.assertEqual(len(full), 1)
        self.assertEqual(len(see), 1)
        self.assertTrue(full[0].startswith("    [u-market]"))           # under u-errands, the lower rid
        i_letters = b.index([x for x in b if "[u-letters]" in x][0])
        self.assertGreater(b.index(see[0]), i_letters)

    def test_fold_past_b_fold_and_split(self):
        def apply(t):
            prev = "u-root"
            for i in range(8):                                         # a deep chain: levels 1..8
                _node(t, f"u-deep{i}", "user", f"deep {i}", f"deep {i} holds", "w", "user", parent=prev)
                prev = f"u-deep{i}"
            for i in range(220):                                       # wide, long headlines
                _node(t, f"u-wide{i:03d}", "user", f"wide {i}", f"wide {i} " + "z" * 80, "w", "draft",
                      parent="u-garden")
        _put(self.h, apply)
        ps = [p for p in self.parts() if p["part"].startswith("B-")]
        self.assertGreater(len(ps), 1)                                 # split across B parts
        b = "\n".join(p["text"] for p in ps)
        self.assertIn("[u-deep2]", b)                                  # level 3
        self.assertNotIn("[u-deep3]", b)
        self.assertIn("        +5 below", b)
        for p in ps:
            self.assertLess(len(p["text"]), view.PART_MAX)
        unfolded = view._b_lines(self.conn(), "all", fold=False)
        self.assertGreater(sum(len(x) + 1 for _, x in unfolded), view.B_FOLD)

    def test_no_fold_under_b_fold(self):
        def apply(t):
            prev = "u-root"
            for i in range(6):
                _node(t, f"u-deep{i}", "user", f"deep {i}", f"deep {i} holds", "w", "user", parent=prev)
                prev = f"u-deep{i}"
        _put(self.h, apply)
        b = self.by(self.parts())["B-001"]["text"]
        self.assertIn("[u-deep5]", b)
        self.assertNotIn("below", b)

    def test_long_lead_cut_at_sentence_end(self):
        conn = self.conn()
        lead = view.render_lead(conn, self.s["u-long"])
        body = lead.splitlines()[1].strip()
        self.assertLessEqual(len(body), view.LEAD_CHARS)
        self.assertTrue(body.endswith("rain."), body)
        self.assertGreater(len(body), view.LEAD_CHARS - 70)

    def test_a_sitting_s_view_is_not_a_packet_s(self):
        """What a packet leaves out (upacket.py) the view still shows, by the same lines as before."""
        r = self.s["u-water"]

        def apply(t):
            t.put("thesis", {"node": r, "ord": 0}, {"title": "asked", "text": "a. sealed prediction (b)",
                                                     "voice": "draft", "side": "ai"})
            t.put("node", {"rid": r}, {"extra": json.dumps({"dictated": {"0": "line-1"}})})
        _put(self.h, apply)
        name = "    [u-water] asked (open 0, pending 0, traditions 0) voice draft"
        lead = ("[u-water] how often is the garden watered voice draft\n  a. sealed prediction (b)\n"
                "  up: u-garden trad: -")
        c = self.conn()
        self.assertEqual(view.render_name(c, r, 2), name)
        self.assertEqual(view.render_lead(c, r), lead)
        got = self.by(self.parts(subject=SUBJECT))
        self.assertIn("\n" + name + "\n", got["B-001"]["text"])
        self.assertIn(lead, got["C-001"]["text"])

    def test_hard_cut_without_sentence_end(self):
        self.assertTrue(view._lead_text("w " * 400).endswith("\u2026"))
        self.assertEqual(len(view._lead_text("w " * 400)), view.LEAD_CHARS)


class T6Stamp(Base):
    def test_no_relative_time_full_iso(self):
        text = self.text(self.parts(subject=SUBJECT))
        for w in (" ago", "minutes", "yesterday", "hours"):
            self.assertNotIn(w, text)
        self.assertRegex(text.splitlines()[0], r"^\[view A seq \d+ at \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")

    def test_parts_under_max_keys_match(self):
        conn = self.conn()
        for p in self.parts("both", subject=SUBJECT):
            self.assertLess(len(p["text"]), view.PART_MAX)
            printed = set()
            if p["part"].startswith("A-"):
                for ln in p["text"].splitlines()[1:]:
                    m = re.match(r"^\[([^\]]+)\]", ln)
                    printed.add(m.group(1) if m else "conventions:" + ("none" if ln.endswith("none") else "sitting"))
                self.assertEqual(set(p["keys"]), printed)
            elif p["part"].startswith("B-"):
                for ln in p["text"].splitlines():
                    m = re.match(r"^\s*\[([^\]]+)\](?! see above)", ln)
                    if m:
                        printed.add(m.group(1))
                    if ln.startswith("traditions: "):
                        printed |= set(ln.split()[1:])
                want = {view._nid(conn, int(k[2:])) for k in p["keys"]}
                self.assertEqual(want, printed)
            elif p["part"] == "C-001":
                ids = [m.group(1) for m in re.finditer(r"^\[([^\]]+)\]", p["text"], re.M)][1:]
                self.assertEqual(ids, [view._nid(conn, int(k[2:])) for k in p["keys"]])
            else:                                                       # ai rid lines
                rids = re.findall(r"^rid (\d+)", p["text"], re.M)
                self.assertEqual([f"n:{r}" for r in rids], p["keys"])

    def test_ai_view_ranked_by_subject(self):
        conn = self.conn()
        plain = self.parts("ai")
        ranked = self.parts("ai", subject="second question")
        self.assertEqual(sorted(plain[0]["keys"]), sorted(ranked[0]["keys"]))
        want = rank.rank_leads(conn, ("ai",), "second question")
        self.assertEqual(ranked[0]["keys"], [f"n:{r}" for r in want])
        self.assertNotEqual(ranked[0]["keys"], plain[0]["keys"])
        self.assertEqual(plain[0]["keys"], sorted(plain[0]["keys"], key=lambda k: int(k[2:])))
        self.assertNotIn("u-", self.text(ranked))
        del conn

    def test_no_sealed_or_turn_text(self):
        _put(self.h, lambda t: t.put("turn_text", {"sha": "ff"}, {"body": "turn words hidden"}))
        text = self.text(self.parts("both", subject=SUBJECT))
        self.assertNotIn("a made-up sealed answer", text)
        self.assertNotIn("turn words hidden", text)


class T7Gate(Base):
    def main(self, kind, *argv, agent_id=None):
        env = K.call(self.h, kind, agent_id=agent_id)
        os.environ["PRINCIPAL_CALL"] = env["PRINCIPAL_CALL"]
        self.addCleanup(os.environ.pop, "PRINCIPAL_CALL", None)
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            code = cli.main(list(argv))
        return code, err.getvalue()

    def out(self):
        return os.path.join(os.path.dirname(self.h), "v.txt")

    def test_refusals_exit_4_with_why(self):
        for kind, vk in (("answerer", "user"), ("recorder", "both"), ("sitting", "ai")):
            code, err = self.main(kind, "view", vk, "all", "--out", self.out())
            self.assertEqual(code, 4, (kind, vk))
            self.assertIn(f"kind {kind!r} may not read", err)

    def test_allowed_views(self):
        for kind, vk in (("sitting", "user"), ("comparer", "both"), ("ai-work", "ai")):
            code, err = self.main(kind, "view", vk, "all", "--out", self.out())
            self.assertEqual(code, 0, (kind, vk, err))
        text = open(self.out()).read()
        self.assertIn("rid ", text)

    def test_no_record_refused(self):
        os.environ.pop("PRINCIPAL_CALL", None)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["view", "user", "all", "--out", self.out()])
        self.assertEqual(code, 4)
        self.assertIn("may not read", err.getvalue())

    def test_role_act_by_helper_refused(self):
        core.open_epoch(Actor(kind=None, session="s1"), "startup", home=self.h)
        n = K.txn_count(self.h)
        with self.assertRaises(Refused) as e:
            view.role_act(Actor(kind=None, session="s1", agent_id="ag-1"), "sitting", home=self.h)
        self.assertIn("helper", str(e.exception))
        self.assertEqual(K.txn_count(self.h), n)


class T8RoleAct(Base):
    def test_one_write_parts_stored_no_c(self):
        core.open_epoch(Actor(kind=None, session="s1"), "startup", home=self.h)
        n = K.txn_count(self.h)
        ack = view.role_act(Actor(kind=None, session="s1"), "sitting", home=self.h)
        self.assertEqual(K.txn_count(self.h), n + 1)
        conn = self.conn()
        rows = view.stored_view(conn, "s1", 1)
        self.assertEqual(sorted(r["part"] for r in rows), ["A-001", "B-001"])
        a = [r for r in rows if r["part"] == "A-001"][0]
        self.assertIn(f"[view A seq {ack['view_seq']} at ", a["text"])
        self.assertIn("C at the first prompt", a["text"])
        self.assertEqual(sorted(p["part"] for p in ack["parts"]), ["A-001", "B-001"])
        st = json.load(open(os.path.join(self.h, "state.json")))
        for k, v in K.OTHER_KEYS.items():
            self.assertEqual(st.get(k), v)

    def test_ai_work_stores_ai_parts(self):
        core.open_epoch(Actor(kind=None, session="s2"), "startup", home=self.h)
        view.role_act(Actor(kind=None, session="s2"), "ai-work", home=self.h)
        rows = view.stored_view(self.conn(), "s2", 1)
        self.assertTrue(rows)
        self.assertTrue(all(r["kind"] == "ai" and r["part"].startswith("ai-") for r in rows))
        self.assertNotIn("u-", "\n".join(r["text"] for r in rows))

    def act(self, kind="sitting", session="s1"):
        return view.role_act(Actor(kind=None, session=session), kind, home=self.h)

    def test_no_epoch_one_is_opened_in_the_same_write(self):
        n = K.txn_count(self.h)
        ack = self.act()
        self.assertEqual(ack["epoch"], 1)
        self.assertEqual(K.txn_count(self.h), n + 1)
        conn = self.conn()
        self.assertEqual(conn.execute("SELECT n, closed, reason FROM epoch WHERE session='s1'").fetchall(),
                         [(1, None, "startup")])
        self.assertEqual(conn.execute("SELECT epoch, kind FROM session_role WHERE session='s1'").fetchall(),
                         [(1, "sitting")])
        self.assertTrue(view.stored_view(conn, "s1", 1))

    def test_files_no_part_then_store_the_same_act_fills_it(self):
        self.h = K.home(self)                                          # unseeded: a seed is an import, never made up
        record.set_made_up(self.h, "files")
        self.assertEqual(self.act()["parts"], [])
        conn = self.conn()
        self.assertEqual(conn.execute("SELECT kind FROM session_role WHERE session='s1'").fetchall(), [("sitting",)])
        self.assertEqual(conn.execute("SELECT count(*) FROM view").fetchone()[0], 0)
        with self.assertRaisesRegex(Refused, "already took a role"):   # at files there is nothing to fill
            self.act()
        record.set_made_up(self.h, "store")
        with self.assertRaisesRegex(Refused, "already took a role"):   # another kind stays refused
            self.act("anticipate")
        with self.assertRaisesRegex(Refused, "helper"):
            view.role_act(Actor(kind=None, session="s1", agent_id="ag-1"), "sitting", home=self.h)
        self.assertEqual(view.stored_view(self.conn(), "s1", 1), [])
        _put(self.h, lambda t: t.put("view", {"session": "s1", "epoch": 1, "kind": "user", "part": "P7"},
                                     {"seq": t.seq, "text": "a prompt's part", "sha256": "00"}))
        ack = self.act()
        self.assertEqual(sorted(p["part"] for p in ack["parts"]), ["A-001", "B-001"])
        self.assertEqual(sorted(r["part"] for r in view.stored_view(self.conn(), "s1", 1)), ["A-001", "B-001", "P7"])
        n = K.txn_count(self.h)
        with self.assertRaisesRegex(Refused, "already took a role"):
            self.act()
        self.assertEqual(K.txn_count(self.h), n)

    def test_a_second_act_with_nothing_to_store_is_refused(self):
        self.h = K.home(self)                                          # no AI node: the ai view has no part
        self.assertEqual(self.act("ai-work")["parts"], [])
        n = K.txn_count(self.h)
        with self.assertRaisesRegex(Refused, "already took a role"):
            self.act("ai-work")
        self.assertEqual(K.txn_count(self.h), n)

    def test_a_record_fault_stops_the_act(self):
        core.merge_state({"record": "files"}, self.h)                  # meta says store
        n = K.txn_count(self.h)
        with self.assertRaises(record.RecordFault):
            self.act()
        self.assertEqual(K.txn_count(self.h), n)


class T9Standing(Base):
    """Part A's standing lines (R10, N5): read from the journal, the job rows, the projections and the backups."""
    WORDS = ("] failed:", "] job:", "[page:behind]", "[backup:late]")

    def iso(self, ago):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))

    def line(self, aid, state, **kw):
        journal.journal(self.h).claim({"id": aid, "session": "s9", "state": state, "at": self.iso(60),
                                       "cause": "words of a cause", "pid": 1, "pstart": "gone", **kw})

    def job(self, jid, state):
        _put(self.h, lambda t: t.put("job", {"id": jid}, {"sitting": "p1", "batch": "b1", "kind": "fetch",
                                                          "state": state, "body": "{}", "seq": t.seq}))

    def page(self, name, ago, acked=None):
        _put(self.h, lambda t: t.put("projection", {"name": name}, {
            "seq": 1, "at": self.iso(ago), "acked_at": None if acked is None else self.iso(acked)}))

    def backup(self, hours):
        d = paths.backup_dir(self.h)
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "principal-20260101T000000Z.db")
        open(p, "w").close()
        os.utime(p, (time.time() - hours * 3600,) * 2)

    def a(self):
        return {x["key"]: x["text"] for x in view.a_items(self.conn())}

    def all_wrong(self):
        self.line("a-bad", "failed")
        self.job("job-open", "queued")
        self.page("ordo/now", 300)
        self.backup(40)

    def test_each_is_said_and_no_owed_row_is_written(self):
        owed = self.conn().execute("SELECT count(*) FROM owed").fetchone()[0]
        self.all_wrong()
        a = self.a()
        self.assertTrue(a["a-bad"].startswith("[a-bad] failed: "))
        self.assertNotIn("words of a cause", a["a-bad"])
        self.assertEqual(a["job-open"], "[job-open] job: fetch queued, board p1")
        self.assertIn("ordo/now", a["page:behind"])
        self.assertIn("over 36 h", a["backup:late"])
        self.assertEqual(self.conn().execute("SELECT count(*) FROM owed").fetchone()[0], owed)
        text = self.text(self.parts())
        for w in self.WORDS:
            self.assertIn(w, text)

    def test_none_when_all_is_well(self):
        before = self.a()
        for st in ("struck", "withdrawn", "refused", "stale"):
            self.line("a-" + st, st)
        me = os.getpid()
        self.line("a-running", "open", pid=me, pstart=journal.pstart(me))
        self.job("job-done", "done")
        self.job("job-failed", "failed")
        self.page("ordo/acked", 300, acked=300)
        self.page("lines/late-ack", 900, acked=300)
        self.page("ordo/fresh", 30)
        self.backup(30)
        self.assertEqual(self.a(), before)
        for w in ("[page:behind]", "[backup:late]"):
            self.assertNotIn(w, "\n".join(before.values()))

    def test_an_ack_older_than_the_projection_is_behind(self):
        self.page("ordo/again", 300, acked=900)
        self.assertIn("ordo/again", self.a()["page:behind"])

    def project(self, name, ago):
        """A projection as project.py writes it."""
        K._attempt(self.h, "project", {"test": name}, lambda t: t.put(
            "projection", {"name": name}, {"seq": t.seq, "at": self.iso(ago)}))

    def ack(self, name, ago):
        project.ack(name, self.iso(ago), home=self.h)

    def test_a_page_projected_again_and_never_acked_is_behind(self):
        for ago in (400, 300, 200, 100, 5):
            self.project("ordo/busy", ago)
        first = self.conn().execute("SELECT json_extract(new, '$.at') FROM change WHERE tbl='projection'"
                                    " ORDER BY seq LIMIT 1").fetchone()[0]
        said = self.a()["page:behind"]
        self.assertIn("1 projected and not acked, the first ordo/busy at " + first, said)
        self.project("ordo/busy", 1)
        self.assertEqual(self.a()["page:behind"], said)                # the line stands as it was: said once

    def test_behind_is_counted_from_the_first_after_the_last_ack(self):
        self.project("ordo/busy", 900)
        self.ack("ordo/busy", 890)
        for ago in (100, 50, 5):
            self.project("ordo/busy", ago)
        self.assertNotIn("page:behind", self.a())                      # what stood before the ack is acked
        self.ack("ordo/busy", 4)
        self.assertNotIn("page:behind", self.a())
        self.project("ordo/other", 900)
        self.ack("ordo/other", 890)
        for ago in (300, 5):
            self.project("ordo/other", ago)
        self.assertIn("1 projected and not acked, the first ordo/other", self.a()["page:behind"])

    def test_a_projection_removed_and_made_again_is_counted_from_the_new_one(self):
        self.project("lines/back", 900)
        K._attempt(self.h, "project", {"test": "drop"}, lambda t: t.drop("projection", {"name": "lines/back"}))
        self.project("lines/back", 30)
        self.assertNotIn("page:behind", self.a())

    def test_a_journal_that_cannot_be_read_is_said(self):
        self.assertNotIn("journal:unreadable", self.a())
        path = paths.journal_bin(self.h)
        if os.path.exists(path):
            os.rename(path, path + ".kept")
        os.mkdir(path)                                                 # opening it fails, whoever runs the test
        self.assertEqual(self.a()["journal:unreadable"],
                         "[journal:unreadable] failed: the journal cannot be read")
        self.assertIn("the journal cannot be read", self.text(self.parts()))

    def test_a_dead_open_line_is_failed_unless_it_landed(self):
        landed = self.conn().execute("SELECT client_id FROM txn ORDER BY seq LIMIT 1").fetchone()[0]
        self.line("a-dead", "open")
        self.line("a-unconfirmed", "unconfirmed")
        i, _ = journal.journal(self.h).find(landed)
        journal.journal(self.h).set(i, state="open", pid=1, pstart="gone")
        a = self.a()
        self.assertIn("a-dead", a)
        self.assertIn("a-unconfirmed", a)
        self.assertNotIn(landed, a)

    def test_a_store_past_36_h_with_no_backup(self):
        self.assertNotIn("backup:late", self.a())                      # a new store: nothing is late
        c = core.open_store(self.h, "rw")
        c.execute("UPDATE txn SET at=? WHERE seq=(SELECT min(seq) FROM txn)", (self.iso(40 * 3600),))
        c.close()
        self.assertIn("no backup stands", self.a()["backup:late"])

    def test_read_from_the_connections_own_home(self):
        self.all_wrong()
        conn = self.conn()
        os.environ["PRINCIPAL_HOME"] = os.path.join(os.path.dirname(self.h), "elsewhere")   # K.home restores it
        a = {x["key"] for x in view.a_items(conn)}
        self.assertLessEqual({"a-bad", "backup:late"}, a)

    def test_readers_outside_a_readers_see_none(self):
        self.all_wrong()
        out = os.path.join(os.path.dirname(self.h), "v.txt")
        for kind, vk in (("anticipate", "user"), ("comparer", "both"), ("ai-work", "ai"), ("sitting", "user")):
            view.view_cmd(K.actor(kind), vk, "all", out, home=self.h)
            with open(out, encoding="utf-8") as fh:
                text = fh.read()
            for w in self.WORDS:
                (self.assertIn if kind == "sitting" else self.assertNotIn)(w, text, kind)
        for i, kind in enumerate(("anticipate", "dictate", "ai-work", "sitting")):
            view.role_act(Actor(kind=None, session=f"r{i}"), kind, home=self.h)
            text = "\n".join(r["text"] for r in view.stored_view(self.conn(), f"r{i}", 1))
            for w in self.WORDS:
                (self.assertIn if kind == "sitting" else self.assertNotIn)(w, text, kind)


if __name__ == "__main__":
    unittest.main()
