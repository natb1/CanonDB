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
from store import core, hook, journal, paths, roles  # noqa: E402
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
        # What is tested is whose line is sent again, on one op for all: `set`. So the comparer, the reviewer and the
        # ai-recorder may write it here; that none of them may is test_store_rights'.
        ai = {n: {**roles.KINDS[n], "write": roles.KINDS[n]["write"] | {"ai"}} for n in ("comparer", "reviewer")}
        for p in (mock.patch.dict(roles.KINDS, {"sitting": {**k, "write": k["write"] - {"user"}}, **ai}),
                  mock.patch.object(core, "_held_to_its_ops", lambda k, op, actor: None)):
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
        ack = core.write(None, SITTING, retry=aid)
        self.assertEqual((ack["ok"], ack["client_id"], self.body()), (True, aid, "two"))
        self.assertEqual(self.by(ack["seq"]), ("recorder", "s-sit"))
        self.assertEqual(self.q("SELECT l.act, l.actor, s.session FROM log l JOIN subject s ON s.rid=l.subject WHERE l.seq=?",
                                ack["seq"]), [("written", "recorder", "s-sit")])       # as when the helper wrote it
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

    def test_no_other_kind_s_line_is_sent_again(self):
        """Not even one whose every row the retrier may write: it would land as the retrier's own (F1)."""
        round_ = [{"op": "row", "table": "line_round", "key": {"line": "l-made", "id": "r1"}, "fields": {"body": "{}"}}]
        report = [{"op": "owed", "kind": "report", "text": PLANT}]
        lines = [(COMPARER, round_), (COMPARER, report), (REVIEWER, round_), (COMPARER, self.ops(node="omega")),
                 (DICTATE, self.ops())]
        for made, ops in lines:
            aid = self.failed(made, ops)
            for who in (SITTING, HELPER, RECORDER, Actor(kind="bootstrap", session="s-sit")):
                for new in (None, self.ops("the retrier's")):
                    with self.subTest(made=made.kind, op=ops[0]["op"], by=who.kind, new=bool(new)):
                        self.assertNotIn("sitting", self.refused_whole("resend-not-yours", aid, who, new))
            self.clear(aid, SITTING)
        self.assertEqual(self.q("SELECT count(*) FROM line_round WHERE line='l-made'"), [(0,)])

    def test_the_maker_s_kind_and_the_terminal_send_any_again(self):
        for by in (COMPARER, C.PRINCIPAL):
            aid = self.failed(COMPARER, self.ops(f"by {by.kind}", "omega"))
            ack = core.write(None, by, retry=aid)
            self.assertEqual((self.by(ack["seq"])[0], self.body("omega")), ("comparer", f"by {by.kind}"))

    def test_who_is_shown_the_terminal_s_resend_goes_by_the_maker(self):
        """A resend by the terminal, bare or with the payload, lands as the maker's: no sitting is shown its words."""
        from store import rows
        core.write([{"op": "row", "table": "line", "key": {"id": "l-made"}, "fields": {"state": "open"}}], SITTING)
        for n, made in enumerate((COMPARER, REVIEWER)):
            for bare in (True, False):
                rid = f"r{2 * n + bare + 1}"
                ops = [{"op": "row", "table": "line_round", "key": {"line": "l-made", "id": rid}, "fields": {"body": {"t": PLANT}}}]
                aid = self.failed(made, ops)
                self.failed(C.PRINCIPAL, retry=aid)      # and once more after a resend that failed
                ack = core.write(None if bare else ops, C.PRINCIPAL, retry=aid)
                with self.subTest(made=made.kind, bare=bare):
                    self.assertEqual(self.by(ack["seq"])[0], made.kind)
                    with self.assertRaises(Refused):
                        rows.rows(SITTING, "round", rid, line="l-made")
                    self.assertEqual(rows.rows(C.PRINCIPAL, "round", rid, line="l-made")["row"]["body"], {"t": PLANT})
        self.assertEqual(rows.rows(SITTING, "round", line="l-made")["held"], 4)
        aid = self.failed(COMPARER, [{"op": "owed", "kind": "report", "text": PLANT}])
        with self.assertRaisesRegex(Refused, "report-shape"):        # its report is held to its shape
            core.write(None, C.PRINCIPAL, retry=aid)
        aid = self.failed(ops=self.ops("a recorder's"))
        self.assertEqual(self.by(core.write(None, C.PRINCIPAL, retry=aid)["seq"])[0], "principal")

    def test_a_line_of_before_made_by_keeps_its_maker(self):
        aid = self.failed(COMPARER, self.ops("old", "omega"))
        self.unwrite(aid, "made_by")
        self.failed(C.PRINCIPAL, retry=aid)
        self.assertEqual((self.line(aid)["kind"], self.line(aid)["made_by"]), ("principal", "comparer"))
        self.assertEqual(self.by(core.write(None, C.PRINCIPAL, retry=aid)["seq"])[0], "comparer")

    def test_the_terminal_is_told_all_of_an_ai_recorder_s(self):
        aid = self.failed(AI_RECORDER, self.ops("made", PLANT))
        core.write(self.ops("another", PLANT), AI_RECORDER)
        with self.assertRaisesRegex(Stale, PLANT + ".*read again, then write --retry"):
            core.write(None, C.PRINCIPAL, retry=aid)

    def test_no_payload_is_kept_of_a_write_nobody_sends_again(self):
        """A comparer's or reviewer's, once stale or refused, and its line and its writer are told; no other's, no other state."""
        for made in (COMPARER, REVIEWER, AI_RECORDER, RECORDER, SITTING):
            goes = made in (COMPARER, REVIEWER)
            for state, cls in (("stale", Stale), ("refused", Refused)):
                node = "beta" if made is RECORDER else "omega"
                ops = self.ops(f"{made.kind} {state}", node, if_seq=0 if state == "stale" else None)
                if state == "refused":
                    ops = [{"op": "set", "node": "no-such", "if_seq": 1, "fields": {"body": "x"}}]
                if made is SITTING:
                    ops = [{"op": "row", "table": "page_doc", "key": {"name": "p"}, "fields": {"body": "x"}}]
                    if state == "stale":
                        core.write(ops, made)
                        ops[0]["if_seq"] = 0
                for by in (made, C.PRINCIPAL):
                    aid = self.failed(made, ops)
                    pf = paths.payload_file(aid, self.home)
                    self.assertTrue(os.path.exists(pf))  # `failed` may yet be sent as it stands
                    with self.subTest(made=made.kind, state=state, by=by.kind):
                        with self.assertRaises(cls) as cm:
                            core.write(None, by, retry=aid)
                        line = self.line(aid)
                        self.assertEqual((line["state"], os.path.exists(pf)), (state, not goes))
                        self.assertEqual("payload file is removed" in str(cm.exception), goes)
                        self.assertEqual(line["payload"].startswith("removed"), goes)
                    self.clear(aid, SITTING)

    def test_a_payload_that_cannot_be_removed_is_said(self):
        ops = self.ops("made", "omega", if_seq=1)
        with mock.patch.object(core.os, "unlink", side_effect=PermissionError(13, "made-up fault")), \
                self.assertRaisesRegex(Stale, "could not be removed: made-up fault") as cm:
            core.write(ops, COMPARER)
        aid = C.attempt_id(str(cm.exception))
        self.assertEqual(self.line(aid)["payload"], paths.payload_file(aid, self.home))

    def test_ops_made_anew_land_on_a_stale_line_of_the_comparer_s(self):
        with self.assertRaisesRegex(Stale, "with its ops made anew") as cm:
            core.write(self.ops("made", "omega", if_seq=1), COMPARER)
        aid = C.attempt_id(str(cm.exception))
        core.write(self.ops("made anew", "omega"), COMPARER, retry=aid)
        self.assertEqual((self.body("omega"), self.line(aid)["state"]), ("made anew", "struck"))

    def test_no_cause_of_another_s_stale_write_is_told(self):
        aid = self.failed(COMPARER, self.ops("made", PLANT))
        core.write(self.ops("another", PLANT), AI_RECORDER)
        self.assertNotIn(PLANT, self.refused_whole("resend-not-yours", aid, SITTING))
        with self.assertRaisesRegex(Stale, PLANT):
            core.write(None, COMPARER, retry=aid)
        self.assertNotIn(PLANT, self.refused_whole("resend-not-yours", aid, SITTING))

    def test_the_stand_in_is_of_the_line_s_own_session(self):
        for made, node in ((RECORDER, "beta"), (AI_RECORDER, "omega")):
            aid = self.failed(made, self.ops("stood for " + node, node))
            for ses in ("s-other", "unknown", None):
                with self.subTest(made=made.kind, session=ses):
                    self.refused_whole("resend-not-yours", aid, Actor(kind="sitting", session=ses))
            ack = core.write(None, SITTING, retry=aid)
            self.assertEqual((self.by(ack["seq"]), self.body(node)), ((made.kind, "s-sit"), "stood for " + node))
        for ses in ("unknown", None):                    # two sessions not known are not one
            aid = self.failed(Actor(kind="recorder", session=ses), self.ops("lost"))
            self.refused_whole("resend-not-yours", aid, Actor(kind="sitting", session=ses))
            self.clear(aid, SITTING)

    def test_whoever_s_line_is_withdrawn_by_any_sitting(self):
        """No line is left that nobody can clear: `withdraw` asks no kind and no session."""
        for kind in sorted(roles.KINDS):
            for state in ("failed", "stale", "refused", "open", "unconfirmed"):
                aid = "a%012x" % (1000 + self.n_lines())
                journal.journal(self.home).claim({"id": aid, "session": "s-gone", "pid": None, "kind": kind,
                                                  "made_by": kind, "state": state, "at": core.now()})
                with self.subTest(kind=kind, state=state):
                    self.clear(aid, SITTING)

    def test_a_landed_one_of_another_kind_is_cleared_by_withdraw(self):
        landed = [{"op": "row", "table": "proposal", "key": {"id": "p0123456789ab"}, "fields": {"state": "open"}}]
        aid = self.killed("comparer", landed, fault="kill_after_commit")
        self.assertIn(f"withdraw {aid}", self.refused_whole("resend-not-yours", aid, SITTING))
        self.assertTrue(core.withdraw(aid, "given up", SITTING)["landed"])
        self.assertEqual((self.line(aid)["state"], self.q("SELECT state FROM proposal")), ("struck", [("open",)]))

    def n_lines(self):
        return len([r for r in journal.journal(self.home).read() if r])

    def clear(self, aid, who):
        J = journal.journal(self.home)
        J.set(J.find(aid)[0], pid=None)                  # its writer is gone
        core.withdraw(aid, "given up", who)
        self.assertEqual(self.line(aid)["state"], "withdrawn")
        self.assertFalse(os.path.exists(paths.payload_file(aid, self.home)))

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

    def test_a_withdrawn_line_stays_so_for_its_maker_and_the_terminal(self):
        for made in (SITTING, RECORDER, COMPARER):
            ops = self.ops("given up", "omega" if made is not RECORDER else "beta")
            if made is SITTING:
                ops = [{"op": "row", "table": "page_doc", "key": {"name": "p"}, "fields": {"body": "x"}}]
            aid = self.failed(made, ops)
            self.clear(aid, SITTING)
            for who in (made, C.PRINCIPAL):
                for sent in (None, ops):
                    with self.subTest(made=made.kind, by=who.kind, bare=sent is None):
                        self.refused_whole("resend-withdrawn", aid, who, sent)
                        self.assertEqual(self.line(aid)["state"], "withdrawn")
            self.assertEqual(self.q("SELECT count(*) FROM txn WHERE client_id=?", aid), [(0,)])

    def test_withdrawn_while_the_retry_started(self):
        """The line is given up between the retry's look at it and its taking the line."""
        aid = self.failed()
        real = core._resend

        def then_withdrawn(*a):
            got = real(*a)
            self.clear(aid, SITTING)
            return got
        with mock.patch.object(core, "_resend", then_withdrawn), self.assertRaisesRegex(Refused, "^resend-withdrawn"):
            core.write(self.ops("too late"), RECORDER, retry=aid)
        self.assertEqual(self.line(aid)["state"], "withdrawn")
        self.assertNotEqual(self.body(), "too late")

    def test_a_withdrawal_that_lands_while_the_retry_runs(self):
        """The withdrawal's own write is in and its line not yet marked: the retry may not land after it, or what was given
        up would stand in the graph while the journal says withdrawn."""
        for bare in (True, False):
            with self.subTest(bare=bare):
                body = "too late %s" % bare
                aid = self.failed(ops=self.ops(body))
                J, real, said = journal.journal(self.home), core.attempt, []
                J.set(J.find(aid)[0], pid=None)

                def then_a_retry(kind, *a, **k):
                    got = real(kind, *a, **k)
                    if kind == "withdraw":
                        with self.assertRaisesRegex(Refused, "^resend-withdrawn: line %s " % aid) as cm:
                            core.write(None if bare else self.ops(body), RECORDER, retry=aid)
                        said.append((str(cm.exception), self.line(aid)["state"]))
                    return got
                with mock.patch.object(core, "attempt", then_a_retry):
                    core.withdraw(aid, "given up", SITTING)
                self.assertEqual([s for _, s in said], ["withdrawn"])
                self.assertEqual(self.line(aid)["state"], "withdrawn")
                self.assertNotEqual(self.body(), body)
                self.assertFalse(os.path.exists(paths.payload_file(aid, self.home)))
                self.assertEqual(self.q("SELECT count(*) FROM txn WHERE client_id=?", aid), [(0,)])

    def test_a_retry_s_line_is_not_marked_as_told(self):
        """What the hook said of the first attempt it has not said of the retry: `told` goes when the line is taken."""
        for fault, state in (("kill_before_commit", "open"), (None, "failed")):
            aid = self.failed(SITTING, [{"op": "row", "table": "page_doc", "key": {"name": "p"}, "fields": {"body": "x"}}])
            J = journal.journal(self.home)
            J.set(J.find(aid)[0], told=journal.now(), by="made up")
            with self.subTest(state):
                if fault:
                    pid = os.fork()
                    if not pid:
                        os.environ["PRINCIPAL_FAULT"] = fault
                        with contextlib.suppress(BaseException):
                            core.write(None, SITTING, retry=aid)
                        os._exit(3)
                    self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), -9)
                else:
                    self.failed(SITTING, retry=aid)
                line = self.line(aid)
                self.assertEqual((line["state"], line["tries"]), (state, 2))
                self.assertFalse({"told", "by"} & set(line))
                self.assertEqual(line["made_by"], "sitting")     # what is of the write itself is kept
                if fault:
                    c = object.__new__(hook.Check)
                    c.lines, c.J, c.faults, c.owed, c.settled, c.mark_lines = J.read(), J, [], [], [], []
                    c.landed = lambda _id: None
                    c.judge_lines(lambda s: s == "s-sit")
                    said, = [f for f in c.faults if aid in f]
                    self.assertIn("died before its commit", said)

    def test_a_retry_since_the_line_was_read_is_not_marked_as_told(self):
        """The hook read the first attempt; a retry fails again before the hook marks what it told: that failure is
        still to be told, and the hook that reads it tells and marks it."""
        op = [{"op": "row", "table": "page_doc", "key": {"name": "p"}, "fields": {"body": "x"}}]
        aid = self.failed(SITTING, op)
        J = journal.journal(self.home)

        def read():
            c = hook.Check(self.home)
            c.read()
            c.judge_lines(lambda s: s == "s-sit")
            c.close()
            return c
        first = read()
        self.assertEqual(len([f for f in first.faults if aid in f]), 1)
        self.failed(SITTING, retry=aid)
        first.told()
        line = J.find(aid)[1]
        self.assertEqual((line["state"], line["tries"]), ("failed", 2))
        self.assertNotIn("told", line)
        second = read()
        self.assertEqual(len([f for f in second.faults if aid in f]), 1)
        second.told()
        self.assertIn("told", J.find(aid)[1])
        self.assertEqual([f for f in read().faults if aid in f], [])

    def test_a_mark_is_of_the_line_and_the_attempt_that_were_read(self):
        J = journal.journal(self.home)
        i = J.claim({"id": "a-one", "state": "failed"})
        read = J.read()[i]
        J.set(i, tries=2)
        J.set(i, of=read, told="then")
        self.assertNotIn("told", J.read()[i])
        J.set(i, of=J.read()[i], told="then")            # as it stands: marked
        self.assertEqual(J.read()[i]["told"], "then")
        J.set(i, of={"id": "a-two", "tries": 2}, told="later")
        self.assertEqual(J.read()[i]["told"], "then")

    def test_a_call_s_mark_is_not_put_on_another_call(self):
        C_ = journal.calls(self.home)
        journal.record_call({"call": "c-one", "session": "s-sit", "writes": True}, home=self.home)
        c = hook.Check(self.home)
        c.read()
        i = C_.find("c-one")[0]
        c.mark_calls = [i]
        C_.set(i, call="c-two")                          # the slot was taken for another call since
        c.told()
        self.assertNotIn("told", C_.find("c-two")[1])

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
