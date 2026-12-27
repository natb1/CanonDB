"""`principal open-seal` (store/seal_open.py): one seal opened once, with the user's answer, and then graded.
Made-up data; temporary homes; no model is called (store_testkit.Stub).

Run: cd tools && python3 -m unittest test_store_seal_open"""
import contextlib
import hashlib
import io
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from hypo import record  # noqa: E402
from store import bound, cli, core, hook, journal, roles, seal_open  # noqa: E402
from store.roles import Refused  # noqa: E402

QUESTION = "Is a made-up errand run before the rain?"
SEALED = "Verdict: go now\nReason: the made-up path floods"
SAID = "Go now, since the made-up shop closes early.\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.tmp = os.path.dirname(self.h)
        K.seed(self.h)
        self.sit = K.actor("sitting")
        self.said = self.file("said.md", SAID)

    def file(self, name, text):
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        return p

    def q(self, sql, args=()):
        c = core.open_store(self.h, "ro")
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def seal(self, sid="s1", body=SEALED, sha=None, kind="reader"):
        """A seal and its turn, as seal-turn leaves them."""
        def apply(t):
            good = hashlib.sha256(body.encode()).hexdigest()
            t.put("seal", {"id": sid}, {"body": body, "sha256": sha or good, "sealed_at": "2026-01-05T00:00:00Z"})
            bound.insert_turn(t, kind="seal", node=None, question_sha=bound.put_text(t, QUESTION), packet=[],
                              output_sha=good, session="s-drawer", meta={"seal": sid, "kind": kind})
        K._attempt(self.h, "import", {"seed": sid}, apply)

    def open(self, sid="s1", answer=None, actor=None):
        return seal_open.open_seal(actor or self.sit, sid, answer or self.said, home=self.h)

    def row(self, sid="s1"):
        return self.q("SELECT body, sha256, sealed_at, answer, opened_at FROM seal WHERE id=?", (sid,))

    def lines(self):
        return [r for r in journal.lines(home=self.h, open_only=True) if r["state"] not in ("struck", "withdrawn")]

    def refused(self, why, *args, **kw):
        """Refused, no row changed, no transaction, no line left to withdraw."""
        before = (self.q("SELECT * FROM seal ORDER BY id"), K.txn_count(self.h), self.lines())
        with self.assertRaisesRegex(Refused, why) as e:
            self.open(*args, **kw)
        self.assertEqual((self.q("SELECT * FROM seal ORDER BY id"), K.txn_count(self.h), self.lines()), before)
        self.assertNotIn("made-up", str(e.exception))

    def cli(self, *argv, kind="sitting", stub=None):
        env = {"PRINCIPAL_CALL": K.call(self.h, kind)["PRINCIPAL_CALL"]}
        o, e = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = cli.main(list(argv), runner=stub)
        return code, json.loads(o.getvalue()), e.getvalue()


class TOpens(Base):
    def test_opens_once(self):
        self.seal()
        self.seal("s2")
        body, sha, sealed_at, _, _ = self.row()[0]
        res = self.open()
        self.assertEqual(set(res), {"ok", "seal", "opened_at", "body", "seq"})
        self.assertEqual((res["ok"], res["seal"], res["body"]), (True, "s1", SEALED))
        self.assertTrue(res["opened_at"])
        self.assertEqual(self.row(), [(body, sha, sealed_at, SAID, res["opened_at"])])
        self.assertEqual(self.row("s2")[0][3:], (None, None))            # this seal and no other
        self.assertEqual(self.q("SELECT kind, actor FROM txn WHERE seq=?", (res["seq"],)), [("seal", "sitting")])
        self.assertEqual(self.q("SELECT tbl, op FROM change WHERE seq=?", (res["seq"],)), [("seal", "upd")])
        self.assertNotIn(SEALED.split("\n")[0], str(self.q("SELECT old, new FROM change WHERE seq=?", (res["seq"],))))

    def test_journaled(self):
        """A line first: a failure after it leaves the line, no row, and the answer's file as it was."""
        self.seal()
        with mock.patch.object(core.record, "guard_content", side_effect=roles.StoreFail("made-up fault")):
            with self.assertRaises(roles.StoreFail):
                self.open()
        self.assertEqual([r["state"] for r in self.lines()], ["failed"])
        self.assertEqual(self.row()[0][3:], (None, None))
        self.assertTrue(self.open()["ok"])

    def test_a_prior_s_words_are_not_given(self):
        self.seal(kind="prior")
        res = self.open()
        self.assertIsNone(res["body"])
        self.assertEqual(self.row()[0][3:], (SAID, res["opened_at"]))


class TRead(Base):
    """`opened-seal`: the words again, for a call whose output was lost."""

    def words(self, sid="s1", kind="sitting"):
        return self.cli("opened-seal", sid, kind=kind)

    def test_an_opened_seal_is_read_again(self):
        self.seal()
        at = self.open()["opened_at"]
        before = (self.q("SELECT * FROM seal"), K.txn_count(self.h), len(journal.lines(home=self.h)))
        for _ in range(2):
            self.assertEqual(self.words()[:2], (0, {"ok": True, "seal": "s1", "opened_at": at, "body": SEALED}))
        self.assertEqual((self.q("SELECT * FROM seal"), K.txn_count(self.h), len(journal.lines(home=self.h))), before)
        self.assertIsNone(roles.write_act(["opened-seal", "s1"]))

    def test_a_closed_one_is_not(self):
        self.seal()
        code, res, err = self.words()
        self.assertEqual(code, 4)
        self.assertIn("is not open", err)
        for word in SEALED.split():
            if len(word) > 4:
                self.assertNotIn(word, err + json.dumps(res))
        self.assertIn("no seal", self.words("s9")[2])

    def test_a_prior_s_words_are_not_given(self):
        self.seal(kind="prior")
        self.open()
        self.assertIsNone(self.words()[1]["body"])

    def test_kinds_and_the_record(self):
        self.seal()
        self.open()
        for kind in roles.KINDS:
            if kind not in ("sitting", "principal"):
                with self.assertRaisesRegex(Refused, "may not run opened-seal"):
                    seal_open.opened_seal(K.actor(kind), "s1", home=self.h)
        record.set_made_up(self.h, "files")
        code, _, err = self.words()
        self.assertEqual(code, 4)
        self.assertIn("record-files", err)


class TOnce(Base):
    def test_a_second_open_refused(self):
        self.seal()
        self.open()
        row = self.row()
        self.refused("is open already", answer=self.file("other.md", "Another answer."))
        self.refused("is open already")
        self.assertEqual(self.row(), row)

    def test_an_open_that_came_between(self):
        """The check inside the attempt: another opening lands after the first check."""
        self.seal()
        real, row = core.attempt, []

        def attempt(*a, **kw):
            if not row:
                row.append(None)
                self.open(answer=self.file("first.md", "The first answer."))
                row[0] = self.row()
            return real(*a, **kw)
        with mock.patch.object(core, "attempt", attempt), self.assertRaisesRegex(Refused, "is open already"):
            self.open()
        self.assertEqual(self.row(), row[0])
        self.assertEqual(self.row()[0][3], "The first answer.")

    def test_undo_closes_none(self):
        self.seal()
        seq = self.open()["seq"]
        row = self.row()
        for who in (self.sit, K.actor("principal")):
            with self.assertRaisesRegex(Refused, "undo does not restore"):
                core.undo(seq, who, home=self.h)
        self.assertEqual(self.row(), row)


class TGivenUp(Base):
    """A seal given up (test_store_seal_own has the command) is never opened, and is not said to await an answer."""

    def give_up(self, sid="s1"):
        def apply(t):
            turn, meta = seal_open.turn_of(t.c, sid)
            t.put("turn", {"id": turn}, {"meta": {**meta, "given_up": "2026-01-06T00:00:00Z"}})
        K._attempt(self.h, "import", {"give-up": sid}, apply)

    def test_never_opened(self):
        self.seal(kind="speaker")
        self.seal("s2", kind="speaker")
        self.give_up()
        self.refused("^given-up: seal s1")
        code, res, err = self.cli("opened-seal", "s1")
        self.assertEqual(code, 4)
        self.assertIn("given-up: seal s1", err)
        self.assertNotIn("once the answer is in", err)
        self.assertEqual(self.open("s2")["body"], SEALED)                # that seal and no other

    def test_given_up_in_between(self):
        self.seal(kind="speaker")
        real, done = core.attempt, []

        def attempt(*a, **kw):
            if not done:
                done.append(1)
                self.give_up()
            return real(*a, **kw)
        with mock.patch.object(core, "attempt", attempt), self.assertRaisesRegex(Refused, "given-up"):
            self.open()
        self.assertEqual(self.row()[0][3:], (None, None))


class TRefused(Base):
    def test_no_answer_yet(self):
        self.seal()
        self.refused("cannot be read", answer=os.path.join(self.tmp, "none.md"))
        self.refused("is empty", answer=self.file("empty.md", " \n"))

    def test_an_answer_no_grade_could_take(self):
        self.seal()
        self.refused("marks a packet", answer=self.file("m.md", "so <<< the question >>> it goes"))

    def test_the_seal_as_it_was_sealed(self):
        self.refused("no seal", "s9")
        self.seal("s2", sha="0" * 64)
        self.refused("not as it was sealed", "s2")

    def test_kinds(self):
        self.seal()
        for kind in roles.KINDS:
            if kind not in ("sitting", "principal"):
                self.refused("may not run open-seal", actor=K.actor(kind))
        self.refused("no kind", actor=roles.Actor(kind=None, session="s1"))
        code, _, err = self.cli("open-seal", "s1", "--answer", self.said, kind="clean-reader")
        self.assertEqual(code, 4)
        self.assertIn("may not run open-seal", err)

    def test_at_files(self):
        self.seal()
        record.set_made_up(self.h, "files")
        n = K.txn_count(self.h)
        code, _, err = self.cli("open-seal", "s1", "--answer", self.said)
        self.assertEqual(code, 4)
        self.assertIn("record-files: the store is behind", err)
        with self.assertRaisesRegex(Refused, "record-files: the record is still"):       # guard 2, past the table
            self.open()
        self.assertEqual((self.row()[0][3:], K.txn_count(self.h)), ((None, None), n))


class TRound(Base):
    def test_draw_open_grade(self):
        """The round at `store`, each step by its command, `grade` with a stub in place of the clean process."""
        def good(*argv, **kw):
            code, res, err = self.cli(*argv, **kw)
            self.assertEqual(code, 0, (argv, err))
            return res
        sid = good("seal-turn", "reader", "--question", self.file("q.md", QUESTION), "--packet", "view",
                   stub=K.Stub((SEALED,)))["seal"]
        good("write", "--from", self.file("case.json", json.dumps({"ops": [
            {"op": "row", "table": "case", "key": {"id": "c2"},
             "fields": {"situation": "a made-up errand", "voice": "user", "state": "open", "seal": sid}}]})))
        stub = K.Stub(("agrees",))
        code, _, err = self.cli("grade", "c2", stub=stub)
        self.assertEqual(code, 4, err)
        self.assertIn("no opened seal", err)
        self.assertEqual(stub.runs(), 0)
        self.assertEqual(good("open-seal", sid, "--answer", self.said)["body"], SEALED)
        self.assertEqual(good("grade", "c2", stub=stub)["grade"], "agrees")
        self.assertIn(SAID.strip(), stub.prompts[0][1])
        self.assertEqual(self.q('SELECT "case", seal, verdict_ok, reason_ok FROM prediction'), [("c2", sid, 1, 1)])


class THook(Base):
    def pre(self, command, **tin):
        code, text = hook.main("pre", json.dumps({"session_id": "s1", "cwd": self.tmp, "tool_name": "Bash",
                                                  "tool_input": {"command": command, **tin}}), dict(os.environ))
        self.assertEqual(code, 0)
        return (json.loads(text) if text else {}).get("hookSpecificOutput") or {}

    def test_a_writing_command(self):
        c = "principal open-seal s1 --answer said.md"
        self.assertEqual(roles.write_act(c.split()[1:]), "journaled")
        for line in ("ls; " + c, c + "; principal done 1", c + " &"):
            self.assertEqual(self.pre(line).get("permissionDecision"), "deny", line)
        self.assertEqual(self.pre(c, run_in_background=True).get("permissionDecision"), "deny")
        out = self.pre(c)
        self.assertNotIn("permissionDecision", out)
        self.assertRegex(out["updatedInput"]["command"], r"^PRINCIPAL_CALL=\w+ principal open-seal ")


if __name__ == "__main__":
    unittest.main()
