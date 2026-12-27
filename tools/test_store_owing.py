"""Package C10c1: what is owing (store/owing.py), each function against rows put by the testkit. Made-up rows only;
temporary PRINCIPAL_HOME; no model call.

Run: cd tools && python3 -m unittest test_store_owing"""
import hashlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from store import core, owing  # noqa: E402

OWNER = core.DEFAULT_OWNER
SITTING = K.actor("sitting")
SECRET = "the sealed words of a made-up guess"


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.n = 0

    def put(self, apply, actor=SITTING):
        self.n += 1
        return core.attempt("write", actor, json.dumps({"test": self.n}).encode(), apply, home=self.h)["seq"]

    def seal(self, sid, kind="reader", opened=False, actor=SITTING, turn=True, question="q", **meta):
        self.n += 1
        at = f"2026-01-01T00:00:{self.n:02d}Z"

        def apply(t):
            t.put("seal", {"id": sid}, {"body": SECRET, "sha256": hashlib.sha256(SECRET.encode()).hexdigest(),
                                        "sealed_at": at})
            if turn:
                t.put("turn", {"id": "t-" + sid}, {"kind": "seal", "question_sha": question, "seq": t.seq,
                                                   "session": "s1", "meta": {"seal": sid, "kind": kind, **meta}})
        self.put(apply, actor)
        if opened:
            self.open(sid)
        return at

    def open(self, sid):
        self.put(lambda t: t.put("seal", {"id": sid}, {"answer": "yes", "opened_at": "2026-01-02T00:00:00Z"}))

    def case(self, cid, seal=None, state="open", actor=SITTING):
        return self.put(lambda t: t.put("case", {"owner": OWNER, "id": cid},
                                        {"seal": seal, "state": state, "seq": t.seq}), actor)

    def grade(self, cid, seal, verdict_ok=1, context=None):
        def apply(t):
            pid = t.c.execute("SELECT coalesce(max(id), 0) + 1 FROM prediction").fetchone()[0]
            t.put("prediction", {"id": pid}, {"owner": OWNER, "case": cid, "target": "user", "seal": seal,
                                              "verdict_ok": verdict_ok, "context": context})
        self.put(apply)

    def ask(self, f, *a):
        c = core.open_store(self.h, "ro")
        try:
            return getattr(owing, f)(c, *a)
        finally:
            c.close()

    def seals(self):
        return {s["id"]: (s["state"], s["case"]) for s in self.ask("seals")}

    def cases(self):
        return [c["id"] for c in self.ask("cases")]


class T1Seals(Base):
    def test_the_row_as_given(self):
        at = self.seal("s-a", "speaker")
        self.seal("s-b", "reader", opened=True)
        got = self.ask("seals")
        self.assertEqual(got[0], {"id": "s-a", "drawer": "speaker", "turn": "t-s-a", "sealed_at": at,
                                  "state": "sealed", "case": None})
        self.assertEqual([(s["id"], s["drawer"], s["state"]) for s in got],
                         [("s-a", "speaker", "sealed"), ("s-b", "reader", "opened")])
        self.assertNotIn(SECRET, json.dumps(got))

    def test_from_sealed_to_graded(self):
        self.seal("s-a")
        self.assertEqual(self.seals(), {"s-a": ("sealed", None)})
        self.open("s-a")
        self.assertEqual(self.seals(), {"s-a": ("opened", None)})
        self.case("c-a", "s-a")
        self.assertEqual(self.seals(), {"s-a": ("opened", "c-a")})
        self.grade("c-a", "s-a", None, json.dumps({"grade": None}))     # a grade that could not be read is none
        self.assertEqual(self.seals(), {"s-a": ("opened", "c-a")})
        self.grade("c-a", "s-a", None, json.dumps({"grade": "agrees"}))
        self.assertEqual(self.seals(), {})

    def test_a_priors_is_never_here(self):
        self.seal("s-p", "prior")
        self.seal("s-q", "prior", opened=True)
        self.seal("s-r")
        self.assertEqual(self.seals(), {"s-r": ("sealed", None)})

    def test_one_given_up_is_not_owed(self):
        self.seal("s-a", given_up="2026-01-03T00:00:00Z")
        self.seal("s-b", "speaker", given_up=True)
        self.seal("s-c", given_up=None)
        self.seal("s-d", given_up=False)
        self.case("c-a", "s-a")
        self.case("c-c", "s-c")
        self.assertEqual(self.seals(), {"s-c": ("sealed", "c-c"), "s-d": ("sealed", None)})
        self.assertEqual(self.cases(), ["c-c"])

    def test_a_second_seal_of_a_reworded_question(self):
        self.seal("s-1", opened=True, question="q1")
        self.seal("s-2", opened=True, question="q2")
        self.seal("s-3", opened=True, question="q1")               # the same question, drawn again
        self.case("c-1", "s-1")
        self.grade("c-1", "s-1")
        self.assertEqual(self.seals(), {"s-2": ("opened", None), "s-3": ("opened", None)})
        self.grade("c-1", "s-3")                                   # `grade --by-draw` names both
        self.assertEqual(self.seals(), {"s-2": ("opened", None)})

    def test_what_the_import_wrote_goes_by_the_turns_seq(self):
        self.seal("s-old", actor=K.IMPORTER)
        self.seal("s-bare", turn=False)
        self.seal("s-new")
        self.assertEqual(self.seals(), {"s-new": ("sealed", None)})

    def test_a_case_superseded_holds_no_seal_and_a_leak_settles_an_opened_one(self):
        self.seal("s-1", opened=True)
        self.case("c-1", "s-1", "superseded")
        self.assertEqual(self.seals(), {"s-1": ("opened", None)})
        self.case("c-2", "s-1")
        self.assertEqual(self.seals(), {"s-1": ("opened", "c-2")})
        self.seal("s-2", opened=True)
        self.seal("s-3")
        self.case("c-3", "s-2", "leak")
        self.case("c-4", "s-3", "leak")
        self.assertEqual(self.seals(), {"s-1": ("opened", "c-2"), "s-3": ("sealed", None)})


class T2Cases(Base):
    def test_from_sealed_to_graded(self):
        self.seal("s-a")
        seq = self.case("c-a", "s-a")
        want = [{"id": "c-a", "seal": "s-a", "state": "open", "seq": seq}]
        self.assertEqual(self.ask("cases"), want)
        self.open("s-a")
        self.assertEqual(self.ask("cases"), want)
        self.grade("c-a", "s-a", None, "not json")
        self.assertEqual(self.ask("cases"), want)
        self.grade("c-a", "s-a", 0)                                # a wrong prediction is a grade
        self.assertEqual(self.ask("cases"), [])

    def test_no_seal_and_not_open_owe_nothing_and_a_seal_unknown_is_said(self):
        self.seal("s-a", opened=True)
        self.case("c-none")
        self.case("c-blank", "")
        self.case("c-over", "s-a", "superseded")
        self.case("c-leak", "s-a", "leak")
        self.assertEqual(self.cases(), [])
        self.case("c-lost", "s-nowhere")
        self.assertEqual(self.cases(), ["c-lost"])

    def test_an_imported_one_is_not_owed_until_written_again(self):
        self.seal("s-a", opened=True, actor=K.IMPORTER)
        self.case("c-a", "s-a", actor=K.IMPORTER)
        self.assertEqual(self.cases(), [])
        self.case("c-a", "s-a")
        self.assertEqual(self.cases(), ["c-a"])


class T3Intents(Base):
    def intent(self, iid, session, actor, done=None):
        return self.put(lambda t: t.put("intent", {"id": iid}, {"session": session, "what": "aim " + iid,
                                                                "done_seq": done, "seq": t.seq}), actor)

    def test_of_a_session_and_of_all_with_the_writers_kind(self):
        a = self.intent("i-a", "s1", SITTING)
        b = self.intent("i-b", "s2", K.actor("ai-work", "s2"))
        self.intent("i-done", "s1", SITTING, done=1)
        self.intent("i-old", "import:x", K.IMPORTER)
        one = {"id": "i-a", "session": "s1", "kind": "sitting", "what": "aim i-a", "seq": a}
        two = {"id": "i-b", "session": "s2", "kind": "ai-work", "what": "aim i-b", "seq": b}
        self.assertEqual(self.ask("intents"), [one, two])
        self.assertEqual(self.ask("intents", "s1"), [one])
        self.assertEqual(self.ask("intents", "s2"), [two])
        self.assertEqual(self.ask("intents", "import:x"), [])


class T4Anchors(Base):
    def line(self, lid, state, anchors, body_state=None, actor=K.IMPORTER):
        body = {"anchors": anchors, **({"state": body_state} if body_state else {})}
        self.put(lambda t: t.put("line", {"owner": OWNER, "id": lid}, {"state": state, "body": body,
                                                                      "seq": t.seq}), actor)

    def test_live_lines_whose_block_is_no_thesis_whoever_wrote_them(self):
        old, new = {"tab": "alpha", "block": "b-old"}, {"tab": "alpha", "block": "thesis:0", "h": "x"}
        whole = {"tab": "alpha"}
        near = [{"tab": "alpha", "block": b} for b in ("thesis:", "thesis:0:1", "a thesis:0", "thesis:0\n")]
        self.line("L-open", "open", [old, new, whole])
        self.line("L-put", "put", near, actor=SITTING)
        self.line("L-body", None, [old], body_state="open")
        for st in ("closed", "merged", "dropped"):
            self.line("L-" + st, st, [old])
        self.line("L-none", "open", None)
        self.assertEqual(self.ask("anchors"),
                         [{"line": "L-body", "anchor": old}, {"line": "L-open", "anchor": old},
                          {"line": "L-open", "anchor": whole}] + [{"line": "L-put", "anchor": a} for a in near])

    def test_live_is_as_the_lines_own_module_has_it(self):
        from hypo import lines
        self.assertEqual(set(owing.LIVE_LINE), set(lines.LIVE))


class T5Reads(Base):
    def test_none_writes_and_each_runs_on_an_empty_store(self):
        n = K.txn_count(self.h)
        for f in ("seals", "cases", "intents", "anchors"):
            self.assertEqual(self.ask(f), [], f)
        self.assertEqual(K.txn_count(self.h), n)


if __name__ == "__main__":
    unittest.main()
