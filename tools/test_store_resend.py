"""A retry and an undo for a recorder (tools/store/core.py `_resend`, `undo`; CODE-C-DESIGN §3), the shape of a report and
the op `place`.

The sitting here has no side `user`: the word is taken out of `roles.KINDS` in setUp, so the cases hold before and after it
goes. Every case runs in a temporary PRINCIPAL_HOME with made-up nodes; a kill is a subprocess's."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_store_core as C  # noqa: E402
from store import core, journal, paths, roles  # noqa: E402
from store.roles import Actor, Refused, Stale, StoreFail  # noqa: E402

SITTING = Actor(kind="sitting", session="s-sit", call="c-sit")
HELPER = Actor(kind="sitting", session="s-sit", agent_id="helper-1")
RECORDER = Actor(kind="recorder", session="s-sit", agent_id="rec-1")
AI_RECORDER = Actor(kind="ai-recorder", session="s-sit", agent_id="air-1")
COMPARER = Actor(kind="comparer", session="s-sit", agent_id="cmp-1")
REVIEWER = Actor(kind="reviewer", session="s-sit", agent_id="rev-1")
DICTATE = Actor(kind="dictate", session="s-dict")
PLANT = "omega-planted"                                  # a word of the AI's side


class Base(C.Base):
    def setUp(self):
        super().setUp()
        k = roles.KINDS["sitting"]
        p = mock.patch.dict(roles.KINDS, {"sitting": {**k, "write": k["write"] - {"user"}}})
        p.start()
        self.addCleanup(p.stop)
        self.seeded()
        core.write([{"op": "node", "id": PLANT, "raiser": "omega", "fields": {"question": "o?"}}], C.IMPORT)

    def ops(self, body="two", node="beta", if_seq=None):
        return [{"op": "set", "node": node, "if_seq": self.seq_of(node) if if_seq is None else if_seq,
                 "fields": {"body": body}}]

    def body(self, node="beta"):
        return self.q("SELECT body FROM node WHERE id=?", node)[0][0]

    @contextlib.contextmanager
    def lock(self):
        c = sqlite3.connect(paths.db(self.home), isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        try:
            with mock.patch.object(paths, "busy_ms", lambda *a, **k: 50):
                yield
        finally:
            c.execute("ROLLBACK")
            c.close()

    def failed(self, actor=RECORDER, ops=None, retry=None):
        """The id of a line of `actor`'s whose write failed on a held lock."""
        ops = self.ops() if ops is None and not retry else ops
        with self.lock(), self.assertRaisesRegex(StoreFail, "attempt a") as cm:
            core.write(ops, actor, retry=retry)
        aid = C.attempt_id(str(cm.exception))
        self.assertEqual(self.line(aid)["state"], "failed")
        return aid

    def killed(self, kind, ops, fault="kill_before_commit"):
        code, _, _ = C.run_sub(self.home, ops, fault=fault, kind=kind, session="s-sit")
        self.assertEqual(code, -9)
        return [r for r in journal.lines(home=self.home) if r["state"] == "open"][-1]["id"]

    def stands(self, aid):
        with open(paths.journal_bin(self.home), "rb") as fh:
            raw = fh.read()
        try:
            with open(paths.payload_file(aid, self.home), "rb") as fh:
                kept = fh.read()
        except FileNotFoundError:
            kept = None
        return raw, kept, self.q("SELECT max(seq) FROM txn"), self.q("SELECT count(*) FROM change")

    def refused_whole(self, word, aid, actor, ops=None):
        """Refused with `word`; the journal's bytes, the payload kept and the store as they were."""
        was = self.stands(aid)
        with self.assertRaisesRegex(Refused, "^" + word) as cm:
            core.write(ops, actor, retry=aid)
        self.assertEqual(self.stands(aid), was)
        self.assertIn(aid, str(cm.exception))
        return str(cm.exception)

    def by(self, seq):
        return self.q("SELECT actor, session FROM txn WHERE seq=?", seq)[0]


class TResend(Base):
    def test_a_recorder_s_killed_write_lands_by_the_sitting(self):
        aid = self.killed("recorder", self.ops())
        self.assertNotEqual(self.body(), "two")
        logs = self.q("SELECT count(*) FROM log")
        ack = core.write(None, SITTING, retry=aid)
        self.assertEqual((ack["ok"], ack["client_id"], self.body()), (True, aid, "two"))
        self.assertEqual(self.by(ack["seq"]), ("recorder", "s-sit"))
        self.assertEqual(self.q("SELECT count(*) FROM log"), logs)
        line = self.line(aid)
        self.assertEqual((line["state"], line["kind"], line["call"], line["pid"], line["made_by"]),
                         ("struck", "sitting", "c-sit", os.getpid(), "recorder"))

    def test_a_first_resend_fails_and_a_second_lands(self):
        aid = self.failed()
        self.assertEqual(self.failed(SITTING, retry=aid), aid)
        line = self.line(aid)
        self.assertEqual((line["kind"], line["made_by"], line["tries"]), ("sitting", "recorder", 2))
        ack = core.write(None, SITTING, retry=aid)
        self.assertEqual((self.by(ack["seq"])[0], self.body()), ("recorder", "two"))

    def test_the_bytes_kept_were_changed(self):
        aid = self.failed()
        with open(paths.payload_file(aid, self.home), "w") as fh:
            json.dump({"ops": self.ops("not the recorder's")}, fh)
        for who in (SITTING, RECORDER, C.PRINCIPAL):
            with self.subTest(who.kind):
                self.refused_whole("resend-changed", aid, who)

    def test_new_words_are_the_recorder_s_alone(self):
        aid = self.failed()
        self.refused_whole("resend-only", aid, SITTING, self.ops("the sitting's"))
        ack = core.write(self.ops("the recorder's"), RECORDER, retry=aid)
        self.assertEqual((self.by(ack["seq"])[0], self.body()), ("recorder", "the recorder's"))

    def test_nobody_else_sends_a_recorder_s_again(self):
        for made, node in ((RECORDER, "beta"), (AI_RECORDER, "omega")):
            aid = self.failed(made, self.ops(node=node))
            other = AI_RECORDER if made is RECORDER else RECORDER
            for who in (HELPER, DICTATE, COMPARER, other):
                with self.subTest(made=made.kind, by=who.kind, agent=who.agent_id):
                    self.refused_whole("resend-not-yours", aid, who)

    def test_an_ai_recorder_s_line(self):
        aid = self.failed(AI_RECORDER, self.ops("made", "omega"))
        ack = core.write(None, SITTING, retry=aid)
        self.assertEqual((self.by(ack["seq"])[0], self.body("omega")), ("ai-recorder", "made"))
        self.assertEqual(set(ack), {"ok", "seq", "client_id"})

    def test_no_word_of_the_ai_s_in_what_a_sitting_is_told(self):
        stale = self.ops("made", PLANT)
        aid = self.failed(AI_RECORDER, stale)
        core.write(self.ops("another", PLANT), AI_RECORDER)
        refused = self.failed(AI_RECORDER, [{"op": "node", "id": PLANT, "raiser": "omega"}])
        for a, cls, word in ((aid, Stale, "stale"), (refused, Refused, "refused")):
            with self.subTest(word), self.assertRaises(cls) as cm:
                core.write(None, SITTING, retry=a)
            self.assertNotIn(PLANT, str(cm.exception))
            self.assertNotIn(PLANT, json.dumps(self.line(a)))
            self.assertIn(word, str(cm.exception))
            self.assertIn(a, str(cm.exception))
            self.assertEqual(self.line(a)["state"], word)
        with self.assertRaisesRegex(Stale, PLANT):       # its own kind is told all
            core.write(None, AI_RECORDER, retry=aid)

    def test_an_ai_recorder_s_not_confirmed(self):
        aid = self.failed(AI_RECORDER, self.ops("made", "omega"))
        with mock.patch.dict(os.environ, {"PRINCIPAL_FAULT": "readback"}), self.assertRaises(StoreFail) as cm:
            core.write(None, SITTING, retry=aid)
        seq = self.q("SELECT max(seq) FROM txn")[0][0]
        self.assertIn(f"landed at seq {seq}, not confirmed", str(cm.exception))
        self.assertNotIn("injected", str(cm.exception))
        self.assertEqual(core.write(None, SITTING, retry=aid)["seq"], seq)

    def test_a_stale_one_is_not_sent_to_be_read_again(self):
        """A sitting has no words to mend it by: it is told to withdraw, not to retry, which could never land."""
        ops = self.ops()
        aid = self.failed(ops=ops)
        core.write(self.ops("another"), RECORDER)
        with self.assertRaisesRegex(Stale, f"withdraw {aid} and give the job again") as cm:
            core.write(None, SITTING, retry=aid)
        self.assertNotIn("--retry", str(cm.exception))
        with self.assertRaisesRegex(Stale, "read again, then write --retry"):
            core.write(None, RECORDER, retry=aid)

    def test_other_kinds_lines_go_by_the_retrier_s_right(self):
        for made, node in ((DICTATE, "beta"), (COMPARER, "omega")):
            with self.subTest(made.kind):
                aid = self.failed(made, self.ops(node=node))
                with self.assertRaisesRegex(Refused, "kind 'sitting' may not write"):
                    core.write(None, SITTING, retry=aid)
                self.assertNotEqual(self.body(node), "two")
                self.assertEqual(self.line(aid)["made_by"], made.kind)

    def test_own_new_payload_then_bare(self):
        aid = self.failed(ops=self.ops("old"))
        was = self.line(aid)["psha"]
        self.failed(RECORDER, self.ops("new"), retry=aid)
        with open(paths.payload_file(aid, self.home), "rb") as fh:
            self.assertEqual(self.line(aid)["psha"], core._sha(fh.read())[:32])
        self.assertNotEqual(self.line(aid)["psha"], was)
        core.write(None, SITTING, retry=aid)
        self.assertEqual(self.body(), "new")

    def test_a_line_that_holds_no_hash(self):
        """A line of before `psha`: none for a stand-in, as ever for its own kind; so too where `made_by` is wanting."""
        for gone in (("psha",), ("psha", "made_by")):
            aid = self.failed(ops=self.ops(f"without {gone}"))
            self.unwrite(aid, *gone)
            with self.subTest(gone):
                self.refused_whole("resend-unheld", aid, SITTING)
                core.write(None, RECORDER, retry=aid)
                self.assertEqual(self.line(aid)["state"], "struck")

    def test_no_payload_kept(self):
        aid = self.failed()
        os.unlink(paths.payload_file(aid, self.home))
        self.refused_whole("resend-unheld", aid, SITTING)

    def test_a_withdrawn_line(self):
        aid = self.failed()
        journal.journal(self.home).set(journal.journal(self.home).find(aid)[0], pid=None)
        core.withdraw(aid, "given up", SITTING)
        self.refused_whole(f"line {aid} is withdrawn", aid, SITTING)

    def unwrite(self, aid, *fields):
        J = journal.journal(self.home)
        i, line = J.find(aid)
        with open(J.path, "r+b") as fh:
            fh.seek(i * journal.SLOT)
            fh.write(journal.encode({k: v for k, v in line.items() if k not in fields}))

    def test_a_landed_one_is_struck_whatever_is_kept(self):
        for change, same in ((None, True), ("changed", False), ("gone", None)):
            aid = self.killed("recorder", self.ops(f"landed {change}"), fault="kill_after_commit")
            pf = paths.payload_file(aid, self.home)
            if change == "changed":
                with open(pf, "w") as fh:
                    fh.write("words that never landed")
            if change == "gone":
                os.unlink(pf)
            self.unwrite(aid, "psha")
            n = self.q("SELECT max(seq) FROM txn")[0][0]
            with self.subTest(change):
                ack = core.write(None, SITTING, retry=aid)
                self.assertEqual((ack["seq"], ack["earlier"], ack["same_payload"]), (n, True, same))
                self.assertEqual((self.line(aid)["state"], self.line(aid)["seq"]), ("struck", n))
                self.assertEqual(self.q("SELECT max(seq) FROM txn")[0][0], n)
                self.assertEqual((os.path.exists(pf), ack.get("kept")), (same is False, True if same is False else None))

    def test_landed_while_the_retry_waited(self):
        """A commit of other bytes falls between the retry's look-ups and its own transaction."""
        aid = self.failed()
        real, seen = core._free, []

        def free(home):
            if not seen:
                seen.append(1)
                c = sqlite3.connect(paths.db(self.home))
                c.execute("INSERT INTO txn(at, actor, session, kind, client_id, payload_sha) "
                          "VALUES('t','recorder','s','write',?,?)", (aid, "0" * 64))
                c.commit()
                c.close()
            return real(home)
        with mock.patch.object(core, "_free", free):
            ack = core.write(None, SITTING, retry=aid)
        self.assertEqual((ack["earlier"], ack["same_payload"], ack["kept"]), (True, False, True))
        self.assertEqual((self.line(aid)["state"], os.path.exists(paths.payload_file(aid, self.home))), ("struck", True))

    def test_the_bytes_are_judged_again_once_the_line_is_held(self):
        aid = self.failed()
        real = core._resend

        def then_changed(*a):
            as_ = real(*a)
            with open(paths.payload_file(aid, self.home), "w") as fh:
                json.dump({"ops": self.ops("slipped in")}, fh)
            return as_
        with mock.patch.object(core, "_resend", then_changed), self.assertRaisesRegex(Refused, "resend-changed"):
            core.write(None, SITTING, retry=aid)
        self.assertNotEqual(self.body(), "slipped in")

    def test_a_store_not_reached_leaves_the_line(self):
        aid = self.failed()
        was = self.stands(aid)
        with mock.patch.object(core, "open_store", side_effect=StoreFail("not reached")), self.assertRaises(StoreFail):
            core.write(None, SITTING, retry=aid)
        self.assertEqual(self.stands(aid), was)

    def test_a_direct_write_of_the_sitting(self):
        with self.assertRaisesRegex(Refused, "may not write user"):
            core.write(self.ops(), SITTING)


class TLine(Base):
    def test_the_line_names_its_maker_and_its_bytes(self):
        aid = self.failed()
        with open(paths.payload_file(aid, self.home), "rb") as fh:
            sha = core._sha(fh.read())
        self.assertEqual((self.line(aid)["made_by"], self.line(aid)["psha"]), ("recorder", sha[:32]))
        self.assertIn(self.line(aid), journal.lines(home=self.home))

    def test_neither_the_hook_s_own_nor_a_sealed_one(self):
        for aid, kw in (("a000000000001", {"own": "ack made-up"}), ("a000000000002", {"sealed": True})):
            with self.subTest(kw), self.assertRaisesRegex(Refused, "changes no row"):
                core.attempt("write", RECORDER, b"x", lambda t: None, home=self.home, client_id=aid, **kw)
            self.assertFalse({"made_by", "psha"} & set(self.line(aid)))

    def test_whole_after_a_long_cause(self):
        aid = self.failed()
        J = journal.journal(self.home)
        i, line = J.find(aid)
        J.set(i, cause="z" * 2000)
        got = J.find(aid)[1]
        self.assertEqual({k: got[k] for k in journal.WHOLE}, {k: line[k] for k in journal.WHOLE})
        self.assertEqual(got["cut"], 1)

    def test_the_five_are_never_cut(self):
        """Every other text shorter than `psha`, and still too much of it: those are cut, not the five."""
        five = {"id": "a" + "1" * 12, "state": "unconfirmed", "kind": "ai-recorder", "made_by": "ai-recorder",
                "psha": "f" * 32}
        for size, n in ((30, 14), (0, 80)):
            rec = {**five, **{f"field-{k:02d}": "z" * size for k in range(n)}}
            with self.subTest(size):
                raw = journal.encode(rec)
                self.assertEqual(len(raw), journal.SLOT)
                got = journal.decode(raw)
                self.assertEqual({k: got.get(k) for k in five}, five)


class TUndo(Base):
    def test_a_recorder_s_seq_and_that_undo(self):
        a = core.write(self.ops("written"), RECORDER)
        logs = self.q("SELECT count(*) FROM log")
        b = core.undo(a["seq"], SITTING)
        self.assertNotEqual(self.body(), "written")
        self.assertEqual(self.by(b["seq"]), ("recorder", "s-sit"))
        self.assertEqual((self.line(b["client_id"])["kind"], self.line(b["client_id"])["pid"]), ("sitting", os.getpid()))
        c = core.undo(b["seq"], SITTING)
        self.assertEqual((self.body(), self.by(c["seq"])[0]), ("written", "recorder"))
        self.assertEqual(self.q("SELECT undoes FROM txn WHERE seq=?", c["seq"]), [(b["seq"],)])
        self.assertEqual(self.q("SELECT count(*) FROM log"), logs)

    def test_no_other_s_seq(self):
        for who, node in ((AI_RECORDER, "omega"), (COMPARER, "omega"), (DICTATE, "beta"), (C.PRINCIPAL, "beta"),
                          (C.IMPORT, "beta")):
            a = core.write(self.ops(f"by {who.kind}", node), who)
            with self.subTest(who.kind), self.assertRaisesRegex(Refused, "kind 'sitting' may not write"):
                core.undo(a["seq"], SITTING)
            self.assertEqual(self.body(node), f"by {who.kind}")

    def test_nobody_but_the_main_thread_of_a_sitting(self):
        a = core.write(self.ops("written"), RECORDER)
        for who in (HELPER, COMPARER, Actor(kind="consult", session="s-sit")):
            with self.subTest(who.kind), self.assertRaisesRegex(Refused, "may not write user"):
                core.undo(a["seq"], who)
        self.assertEqual(self.body(), "written")


class TReport(Base):
    def report(self, body, who=COMPARER, **kw):
        return core.write([{"op": "owed", "kind": "report", "text": body if isinstance(body, str) else
                            json.dumps(body), **kw}], who)

    def shaped(self, body, who=COMPARER, **kw):
        with self.assertRaisesRegex(Refused, "^report-shape") as cm:
            self.report(body, who, **kw)
        self.assertNotIn("sentence", str(cm.exception))

    def test_a_case_is_of_the_user_s_rows(self):
        rid = {n: self.q("SELECT rid FROM node WHERE id=?", n)[0][0] for n in ("beta", "omega")}
        self.report({"kind": "case", "rid": rid["beta"]})
        self.shaped({"kind": "case", "rid": rid["omega"]})
        self.shaped({"kind": "case", "rids": [rid["beta"], rid["omega"]]})
        self.shaped({"kind": "case", "rid": 99999})
        self.report({"kind": "divergence", "rids": [rid["beta"], rid["omega"]], "n": 2})

    def test_no_words_beside_the_shape(self):
        for body in ('{"kind":"a sentence","kind":"late"}', {"kind": "late", "why": "a sentence"},
                     {"kind": "late", "n": "sentence"},
                     {"kind": "late", "n": True}, {"kind": "late", "n": 1.5}, {"kind": "late", "rid": -1}, {"kind": ["late"]},
                     {"kind": "late", "rids": 3}, {"kind": "late", "rids": {"a sentence": 1}}, [], "[" * 399):
            for who in (COMPARER, REVIEWER, AI_RECORDER):
                with self.subTest(body=body, by=who.kind):
                    self.shaped(body, who)
        self.shaped({"kind": "late"}, id="a-sentence-in-an-id")
        self.shaped({"kind": "late"}, id="report-a-sentence-0")
        self.report({"kind": "late"}, id="report-late-0123456789ab")


class TPlace(Base):
    OP = {"op": "place", "turn": "t-made-up"}

    def draws(self, place):
        m = types.ModuleType("store.draws")
        if place:
            m.place = place
        return mock.patch.dict(sys.modules, {"store.draws": m})

    def place(self, t, op, actor):
        self.got = (op, actor.kind)
        t.put("node", {"owner": core.DEFAULT_OWNER, "id": "placed"}, {"side": "ai", "question": PLANT, "seq": t.seq})
        return {"rid": 7}

    def test_by_draws(self):
        with self.draws(self.place):
            ack = core.write([self.OP], AI_RECORDER)
        self.assertEqual((self.got, ack["placed"]), ((self.OP, "ai-recorder"), [{"rid": 7}]))

    def test_sent_again_by_the_sitting(self):
        aid = self.failed(AI_RECORDER, [self.OP])
        with self.draws(self.place):
            ack = core.write(None, SITTING, retry=aid)
        self.assertEqual(self.got[1], "ai-recorder")
        self.assertEqual(set(ack), {"ok", "seq", "client_id"})

    def test_the_right_is_the_ai_s_side(self):
        with self.draws(self.place):
            for who in (SITTING, RECORDER):
                with self.subTest(who.kind), self.assertRaisesRegex(Refused, "may not write ai"):
                    core.write([self.OP], who)
        self.assertFalse(hasattr(self, "got"))

    def test_not_built(self):
        with self.draws(None), self.assertRaisesRegex(Refused, "^not-built: place"):
            core.write([self.OP], AI_RECORDER)
        gone = ModuleNotFoundError("no", name="store.draws")
        with mock.patch.object(core.importlib, "import_module", side_effect=gone), \
                self.assertRaisesRegex(Refused, "^not-built: place"):
            core.write([self.OP], AI_RECORDER)


if __name__ == "__main__":
    unittest.main()
