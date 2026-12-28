"""`principal seal-own` and `principal reading predictions` (store/seal_own.py, store/predicted.py): the speaker's own
prediction sealed unseen, and the lessons of those that failed. Made-up data; temporary homes; no model is called.

Run: cd tools && python3 -m unittest test_store_seal_own"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from hypo import predictions as P  # noqa: E402
from store import cli, core, journal, paths, predicted, roles, seal_open, seal_own  # noqa: E402
from store.roles import Refused, Stale, StoreFail, Usage  # noqa: E402

OWNER = core.DEFAULT_OWNER
DB = os.path.basename(paths.db("x"))
QUESTION = "Is a made-up errand run before the rain?"
WORD = "quagmirish"
SEALED = "Verdict: go now\nReason: the %s path floods" % WORD
SHA = hashlib.sha256(SEALED.encode()).hexdigest()
LESSON, PRICE = "read the tab on made-up paths first", "one read"


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.r = K.seed(self.h)
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        self.scratch = os.path.join(root, "made-up", "scratchpad")
        os.makedirs(self.scratch)
        self.sit = K.actor("sitting")

    def file(self, name, text):
        p = os.path.join(self.scratch, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        return p

    def q(self, sql, args=()):
        c = core.open_store(self.h, "ro")
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def digest(self):
        c = core.open_store(self.h, "ro")
        try:
            return predicted.digest(c)
        finally:
            c.close()

    def own(self, words=SEALED, question=QUESTION, read=None, actor=None):
        return seal_own.seal_own(actor or self.sit, question=self.file("q.md", question),
                                 prediction=self.file("p.md", words), read=read or self.digest(), home=self.h)

    def cli(self, *argv, kind="sitting", stub=None):
        """(exit, stdout, stderr)"""
        o, e = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "actor", lambda: K.actor(kind)), contextlib.redirect_stdout(o), \
                contextlib.redirect_stderr(e):
            code = cli.main(list(argv), runner=stub)
        return code, o.getvalue(), e.getvalue()

    def reading(self, *args, actor=None):
        """(stdout, stderr) of `reading predictions ARGS`"""
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            self.assertEqual(predicted.run(actor or self.sit, list(args), home=self.h), 0)
        return o.getvalue(), e.getvalue()

    def tally(self):
        return json.loads(self.reading()[0])

    def add_note(self, words, node="alpha", ord_=0):
        K._attempt(self.h, "import", {"note": [node, ord_, words]}, lambda t: t.put(
            "item", {"node": self.r[node], "kind": "note", "ord": ord_}, {"body": {"section": "notes", "body": words}}))

    def add_seal(self, sid, kind, opened=None, body=SEALED):
        def apply(t):
            t.put("seal", {"id": sid}, {"body": body, "sha256": hashlib.sha256(body.encode()).hexdigest(),
                                        "sealed_at": "y", "answer": opened and "said", "opened_at": opened})
            if kind:
                t.put("turn", {"id": "t-" + sid}, {"kind": "seal", "session": "s-old", "seq": t.seq,
                                                   "meta": {"kind": kind, "seal": sid}})
        K._attempt(self.h, "import", {"seal": sid}, apply)

    def add_grade(self, pid, seal, v, r, target="user", **context):
        K._attempt(self.h, "import", {"grade": [pid, v, r]}, lambda t: t.put("prediction", {"id": pid}, {
            "owner": OWNER, "case": "c1", "target": target, "seal": seal, "verdict_ok": v, "reason_ok": r,
            "context": context}))

    def note_args(self, seal, **kw):
        kw = {"kind": "question", "lesson": LESSON, "price": PRICE, "direction": "expected-more-limits", **kw}
        return ["--note", seal] + [w for k, v in kw.items() if v is not None for w in ("--" + k, v)]

    def lines(self):
        return [r for r in journal.lines(home=self.h, open_only=True) if r["state"] not in ("struck", "withdrawn")]

    def refused(self, why, call, exc=Refused):
        """Refused before any line: no transaction, nothing to withdraw, no word of the prediction said."""
        before = K.txn_count(self.h), self.lines()
        with self.assertRaisesRegex(exc, why) as cm:
            call()
        self.assertEqual((K.txn_count(self.h), self.lines()), before)
        self.assertNotIn(WORD, str(cm.exception))
        self.assertNotIn(self.scratch, str(cm.exception))


class TSeals(Base):
    def test_what_is_written(self):
        res = self.own()
        self.assertEqual(set(res), {"ok", "seal", "turn", "question_sha", "seq"})
        self.assertEqual(self.q("SELECT id, body, sha256, answer, opened_at FROM seal"),
                         [(res["seal"], SEALED, SHA, None, None)])
        kind, qsha, session, meta = self.q("SELECT kind, question_sha, session, meta FROM turn WHERE id=?",
                                           (res["turn"],))[0]
        self.assertEqual((kind, qsha, session), ("seal", res["question_sha"], "s1"))
        self.assertEqual({k: json.loads(meta)[k] for k in ("kind", "seal")}, {"kind": "speaker", "seal": res["seal"]})
        self.assertEqual(self.q("SELECT body FROM turn_text WHERE sha=?", (qsha,)), [(QUESTION,)])
        self.assertEqual(self.q("SELECT kind FROM txn WHERE seq=?", (res["seq"],)), [("seal",)])

    def places(self):
        """Every byte the home keeps but the database, and every row of it but the seal's own and its change."""
        for d, _, names in os.walk(self.h):
            for n in names:
                if not n.startswith(DB):
                    with open(os.path.join(d, n), "rb") as fh:
                        yield os.path.join(d, n), fh.read().decode("utf-8", "replace")
        for (t,) in self.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('seal', 'change')"):
            yield "table " + t, repr(self.q('SELECT * FROM "%s"' % t))
        yield "change", repr(self.q("SELECT old, new FROM change")).replace(SHA, "")     # its body by hash (DESIGN §9)

    def test_the_words_and_their_hash_are_nowhere_else(self):
        """Landed and failed both; the payload's own hash is of nothing drawn from the prediction."""
        seen = []
        real = core.attempt

        def attempt(kind, actor, payload, apply, **kw):
            seen.append((payload, kw.get("sealed")))
            return real(kind, actor, payload, apply, **kw)
        with mock.patch.object(core, "attempt", attempt):
            with mock.patch.object(core.record, "guard_content", side_effect=StoreFail("made-up fault")):
                with self.assertRaises(StoreFail):
                    self.own()
            kept = list(self.places())
            self.assertTrue(any("withheld: sealed" in s for _, s in kept))
            res = self.own()
        self.assertTrue(any(n.startswith(DB) for _, _, f in os.walk(self.h) for n in f))
        for where, said in kept + list(self.places()):
            self.assertNotIn(WORD, said, where)
            self.assertNotIn(SHA, said, where)
        for payload, sealed in seen:
            self.assertTrue(sealed)
            self.assertNotIn(WORD.encode(), payload)
            self.assertNotIn(SHA.encode(), payload)
        self.assertNotIn(SHA, json.dumps(res))

    def test_a_failed_one_is_sealed_anew(self):
        """The line comes first; it says what to do, which is not to send it again."""
        with mock.patch.object(core.record, "guard_content", side_effect=StoreFail("made-up fault")):
            with self.assertRaisesRegex(StoreFail, "seal it anew") as cm:
                self.own()
        self.assertNotIn("--retry", str(cm.exception))
        line, = self.lines()
        self.assertEqual((line["state"], line["payload"]), ("failed", "withheld: sealed"))
        self.assertEqual(self.q("SELECT count(*) FROM seal"), [(0,)])
        with self.assertRaisesRegex(Refused, "no payload"):
            core.write(None, self.sit, retry=line["id"], home=self.h)
        self.assertTrue(self.own()["ok"])

    def test_one_that_landed_is_not_said_to_have_failed(self):
        with mock.patch.dict(os.environ, {"PRINCIPAL_FAULT": "readback"}):
            with self.assertRaisesRegex(StoreFail, "^landed, not confirmed") as cm:
                self.own()
        self.assertNotIn("anew", str(cm.exception))
        sid = self.q("SELECT id FROM seal")[0][0]
        self.refused("^sealed: " + sid, self.own)

    def test_one_at_a_time(self):
        first = self.own()["seal"]
        self.refused("^sealed: " + first, self.own)
        self.assertTrue(self.own(actor=K.actor("sitting", session="s2"))["ok"])       # this session's alone
        seal_open.open_seal(self.sit, first, self.file("said.md", "Yes."), home=self.h)
        second = self.own()["seal"]
        self.refused("^sealed: " + second, self.own)
        seal_own.give_up(self.sit, seal=second, home=self.h)
        self.assertTrue(self.own()["ok"])

    def test_a_reader_s_seal_holds_nothing_up(self):
        K._attempt(self.h, "import", {"x": 1}, lambda t: (
            t.put("seal", {"id": "sr"}, {"body": "b", "sha256": "0", "sealed_at": "y"}),
            t.put("turn", {"id": "tr"}, {"kind": "seal", "session": "s1", "meta": {"kind": "reader", "seal": "sr"}})))
        self.assertTrue(self.own()["ok"])

    def test_unread_predictions(self):
        read = self.digest()
        self.add_note(P.compose("s-x", "speaker", "act", "diverges", LESSON, PRICE, "other", "made-up"))
        self.refused("^predictions-unread", lambda: self.own(read=read), Stale)
        self.assertTrue(self.own()["ok"])

    def test_both_are_decided_inside_the_write(self):
        """What came between the first look and the write: another seal, then a note."""
        real, done = core.attempt, []

        def between(act):
            done.clear()

            def attempt(*a, **kw):
                if not done:
                    done.append(1)
                    act()
                return real(*a, **kw)
            return mock.patch.object(core, "attempt", attempt)
        with between(lambda: self.add_seal_of("s1", "s-other")), self.assertRaisesRegex(Refused, "^sealed: s-other"):
            self.own()
        seal_own.give_up(self.sit, seal="s-other", home=self.h)
        with between(lambda: self.add_note("divergence: a lesson recurs · action: x · whose: ai · price: y")):
            with self.assertRaisesRegex(Stale, "^predictions-unread") as cm:
                self.own()
        self.assertEqual(self.q("SELECT id FROM seal"), [("s-other",)])
        self.assertIn("seal it anew", str(cm.exception))
        self.assertNotIn("--retry", str(cm.exception) + json.dumps(self.lines()))

    def add_seal_of(self, session, sid):
        K._attempt(self.h, "import", {"x": sid}, lambda t: (
            t.put("seal", {"id": sid}, {"body": "b", "sha256": "0", "sealed_at": "y"}),
            t.put("turn", {"id": "t" + sid}, {"kind": "seal", "session": session,
                                              "meta": {"kind": "speaker", "seal": sid}})))


class TRefused(Base):
    def test_the_files(self):
        out = os.path.join(os.path.dirname(self.h), "out.md")
        with open(out, "w") as fh:
            fh.write(SEALED)
        good, read = self.file("good.md", QUESTION), self.digest()
        for q, p in ((out, good), (good, out), (good, os.path.join(self.scratch, "none"))):
            self.refused("no plain file under", lambda: seal_own.seal_own(self.sit, question=q, prediction=p, read=read,
                                                                           home=self.h))

    def test_the_words(self):
        self.refused("one paragraph", lambda: self.own(question="One.\n\nTwo."))
        self.refused("an empty file", lambda: self.own(" \n"))
        # what `grade` could never take: refused now, none of it said
        self.refused("opening with @", lambda: self.own("go to @%s now" % WORD))
        self.refused("marks a packet", lambda: self.own("%s <<< the question >>>" % WORD))
        self.refused("nothing but a stamp", lambda: self.own("predictions-read: %s now" % ("0" * 64)))
        self.refused("the same words", lambda: self.own(QUESTION))

    def test_kinds(self):
        for kind in roles.KINDS:
            a = K.actor(kind)
            if kind in ("sitting", "principal"):
                continue
            self.refused("may not run seal-own", lambda: self.own(actor=a))
            self.refused("may not run seal-own", lambda: seal_own.give_up(a, seal="s1", home=self.h))
            self.refused("may not run reading", lambda: predicted.run(a, [], home=self.h))


class TGiveUp(Base):
    def test_given_up(self):
        sid = self.own()["seal"]
        row = self.q("SELECT * FROM seal")
        res = seal_own.give_up(K.actor("sitting", session="s-later"), seal=sid, home=self.h)
        self.assertEqual((res["ok"], res["seal"]), (True, sid))
        self.assertEqual(self.q("SELECT * FROM seal"), row)
        meta = json.loads(self.q("SELECT meta FROM turn WHERE kind='seal'")[0][0])
        self.assertEqual((meta["given_up"], meta["kind"], meta["seal"]), (res["given_up"], "speaker", sid))
        self.refused("^given-up", lambda: seal_open.open_seal(self.sit, sid, self.file("a.md", "Yes."), home=self.h))
        self.refused("^given-up", lambda: self.reading(*self.note_args(sid)))
        self.refused("^not-sealed.*already", lambda: seal_own.give_up(self.sit, seal=sid, home=self.h))
        t = self.tally()
        self.assertEqual((t["given_up"], t["never_opened"], t["rows"]), ({"speaker": 1}, {}, {}))

    def test_which(self):
        self.add_seal("s-reader", "reader")
        for sid, kind, opened in (("s-prior", "prior", None), ("s-open", "speaker", "y"), ("s-old", None, None)):
            self.add_seal(sid, kind, opened)
        for sid in ("s-prior", "s-open", "s-old", "s-none"):
            self.refused("^not-sealed", lambda: seal_own.give_up(self.sit, seal=sid, home=self.h))
        self.assertTrue(seal_own.give_up(self.sit, seal="s-reader", home=self.h)["ok"])
        t = self.tally()
        self.assertEqual((t["given_up"], t["never_opened"], t["opened_ungraded"], t["priors_left_out"]),
                         ({"clean-reader": 1}, {"unknown": 1}, {"speaker": 1}, 1))

    def test_opened_in_between(self):
        sid = self.own()["seal"]
        real, done = core.attempt, []

        def attempt(*a, **kw):
            if not done:
                done.append(1)
                seal_open.open_seal(self.sit, sid, self.file("a.md", "Yes."), home=self.h)
            return real(*a, **kw)
        with mock.patch.object(core, "attempt", attempt), self.assertRaisesRegex(Refused, "^not-sealed"):
            seal_own.give_up(self.sit, seal=sid, home=self.h)
        self.assertNotIn("given_up", self.q("SELECT meta FROM turn WHERE kind='seal'")[0][0])


class TDigest(Base):
    def moved(self, act, moves=True):
        before = self.digest()
        act()
        (self.assertNotEqual if moves else self.assertEqual)(self.digest(), before)

    def test_what_moves_it(self):
        one = P.compose("s-x", "speaker", "act", "diverges", LESSON, PRICE, "other", "made-up")
        self.moved(lambda: self.add_note(one))
        self.moved(lambda: self.add_note(one.replace("path", "road")))                       # reworded
        self.moved(lambda: self.add_note(one.replace(" · ", "  ·\n ").replace("path", "road")), False)      # spacing
        self.moved(lambda: self.add_note(one, "trad"))                                       # a tradition's side
        self.moved(lambda: self.add_note(one, "trad", 1))                                    # the same words twice
        self.moved(lambda: self.add_note("divergence: a lesson recurs · action: x · whose: ai · price: y", "beta"))
        self.moved(lambda: self.add_note("divergence: prediction out of its form", "beta", 1))
        self.moved(lambda: self.add_note(one, "ai-one"), False)
        self.moved(lambda: self.add_note("divergence: the made-up path floods · action: x", "gamma"), False)
        self.moved(lambda: self.add_note("a plain note on a prediction", "gamma", 1), False)
        self.add_seal("s1", "speaker", "y")
        self.moved(lambda: self.add_grade(1, "s1", 1, 1, kind="speaker"))
        self.moved(lambda: self.add_grade(1, "s1", 1, 0, kind="speaker"))
        self.moved(lambda: self.add_grade(2, "s1", 0, 0, target="prior", kind="prior"), False)

    def test_sql_alone(self):
        """No export and no other connection: it runs under the write's lock."""
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        with mock.patch.object(core, "open_store", side_effect=AssertionError("opened")):
            self.assertRegex(predicted.digest(c), r"^[0-9a-f]{64}$")


class TReading(Base):
    def test_rows_by_drawer_and_grade(self):
        for i, (kind, v, r) in enumerate((("speaker", 1, 1), ("speaker", 1, 0), ("speaker", 1, 0), ("reader", 0, 0))):
            self.add_seal(f"s{i}", kind, "y")
            self.add_grade(i, f"s{i}", v, r, kind=kind)
        self.add_seal("old", None, "y")
        self.add_grade(8, "old", 0, None, by="clean-reader", kind="question", grade="diverges in part")
        self.add_seal("s9", "prior", "y")
        self.add_grade(9, "s9", 0, 0, target="prior", kind="prior", grade="diverges")
        t = self.tally()
        self.assertEqual(t["rows"], {"speaker": {"agrees": 1, "verdict only": 2},
                                     "clean-reader": {"diverges": 1, "diverges in part": 1}})
        self.assertEqual((t["unwritten"], t["unwritten_seals"]), (4, ["old", "s1", "s2", "s3"]))
        self.assertEqual((t["given_up"], t["never_opened"], t["opened_ungraded"]), ({}, {}, {}))
        self.assertEqual(t["digest"], self.digest())

    def test_notes(self):
        for i in (0, 1):
            self.add_note(P.compose(f"s-{i}", "speaker", "act", "diverges", LESSON, PRICE, "other", "made-up"), ord_=i)
        self.add_note("divergence: prediction out of its form", "beta")
        self.add_note(P.compose("s-ai", "speaker", "act", "diverges", LESSON, PRICE, "other", "made-up"), "ai-one")
        t = self.tally()
        self.assertEqual((t["notes"]["failed"], t["malformed"]), (2, ["beta note 0"]))
        self.assertEqual(t["notes"]["lessons"], [{"lesson": LESSON, "count": 2, "written": False}])
        self.add_note("divergence: a lesson recurs · action: %s · whose: ai · price: y" % LESSON, "gamma")
        self.assertTrue(self.tally()["notes"]["lessons"][0]["written"])


class TNote(Base):
    def failed(self, kind="speaker", v=0, r=0, body=SEALED):
        self.add_seal("s1", kind, "y", body)
        self.add_grade(1, "s1", v, r, kind=kind)

    def test_its_words_and_nothing_else(self):
        for kind, by, v, grade in (("speaker", "speaker", 1, "verdict only"), ("reader", "clean-reader", 0, "diverges")):
            with self.subTest(kind):
                self.setUp()
                self.failed(kind, v)
                self.assertEqual(self.tally()["unwritten"], 1)
                out, err = self.reading(*self.note_args("s1", text="made-up words"))
                self.assertEqual((out, err), (P.compose("s1", by, "question", grade, LESSON, PRICE,
                                                        "expected-more-limits", "made-up words", SEALED) + "\n", ""))
                self.assertIn(P.fold(SEALED), out)
                self.add_note(out.rstrip("\n"))                     # as the recorder writes it
                t = self.tally()
                self.assertEqual((t["unwritten"], t["notes"]["failed"], t["malformed"]), (0, 1, []))

    def test_the_joined_form(self):
        self.failed()
        args = ["--note=s1", "--kind=act", "--lesson=a = b", "--price=" + PRICE, "--direction=other", "--text=so"]
        self.assertIn("action: a = b ·", self.reading(*args)[0])

    def test_a_sealed_text_that_would_part_the_note(self):
        """Left out, and said: else the failure could never be written."""
        self.failed(body="go · %s" % WORD)
        out, err = self.reading(*self.note_args("s1"))
        self.assertNotIn(WORD, out + err)
        self.assertIn("left out of the note", err)
        self.assertEqual(P.parse(out, "x").seal, "s1")

    def test_seals_with_no_note(self):
        self.add_seal("s-shut", "speaker")
        self.add_seal("s-bare", "speaker", "y")
        self.add_seal("s-prior", "prior", "y")
        self.add_grade(1, "s-prior", 0, 0, target="prior", kind="prior")
        self.add_seal("s-good", "speaker", "y")
        self.add_grade(2, "s-good", 1, 1, kind="speaker")
        for sid, why in (("s-shut", "is not open"), ("s-bare", "has no grade"), ("s-prior", "a prior's"),
                         ("s-good", "is graded agrees"), ("s-none", "no seal")):
            self.refused(why, lambda: self.reading(*self.note_args(sid)))

    def test_options(self):
        self.failed()
        good = self.note_args("s1")
        for name in ("by", "grade", "sealed"):
            self.refused("--%s is not taken" % name, lambda: self.reading(*good, "--" + name, WORD))
        for args in (good + ["--added", WORD], good + [WORD], good + ["--lesson=" + WORD], good[:-1],
                     ["--note", "s1"], ["--lesson", WORD]):
            self.refused("reading predictions", lambda: self.reading(*args), Usage)
        self.refused("give a direction", lambda: self.reading(*self.note_args("s1", direction=None)))
        self.refused("the lesson holds", lambda: self.reading(*self.note_args("s1", lesson="a · " + WORD)))


class TRound(Base):
    def test_unseen_until_opened_then_graded(self):
        """Seal, look everywhere, open, case, grade, note: each by its command where it is built."""
        def good(*argv, **kw):
            code, out, err = self.cli(*argv, **kw)
            self.assertEqual(code, 0, (argv, err))
            return json.loads(out)
        sid = good("seal-own", "--question", self.file("q.md", QUESTION), "--prediction", self.file("p.md", SEALED),
                   "--read", self.digest())["seal"]
        self.assertEqual(self.tally()["never_opened"], {"speaker": 1})
        view, graph = os.path.join(self.scratch, "view"), os.path.join(self.scratch, "graph.json")
        built, not_built = 0, []
        for argv, kind in ((["show", "alpha", "--whole"], "sitting"), (["find", WORD], "sitting"),
                           (["view", "user", "all", "--out", view], "sitting"), (["owed"], "sitting"),
                           (["failed", "--all"], "sitting"), (["rows", "seal", "--all"], "sitting"),
                           (["rows", "seal", sid], "sitting"), (["reading", "predictions"], "sitting"),
                           (["opened-seal", sid], "sitting"), (["export", "--out", graph], "principal")):
            code, out, err = self.cli(*argv, kind=kind)
            self.assertNotIn(WORD, (out + err).replace(json.dumps([WORD]), ""), argv)
            if "not-built" in err:
                not_built.append(argv[0])
                continue
            built += 1
            self.assertEqual(code, 4 if argv[0] == "opened-seal" else 0, (argv, err))
        self.assertGreaterEqual(built, 7)
        self.assertLessEqual(set(not_built), {"rows", "reading"})
        for top in (view, graph):
            self.assertTrue(os.path.exists(top))
        for d, _, names in list(os.walk(self.scratch)) + list(os.walk(self.h)):
            for n in names:
                if n != "p.md" and not n.startswith(DB):
                    with open(os.path.join(d, n), "rb") as fh:
                        self.assertNotIn(WORD.encode(), fh.read(), n)
        said = self.file("said.md", "Go now, since the made-up shop closes early.")
        self.assertEqual(good("open-seal", sid, "--answer", said)["body"], SEALED)
        good("write", "--from", self.file("case.json", json.dumps({"ops": [
            {"op": "row", "table": "case", "key": {"id": "c2"},
             "fields": {"situation": "a made-up errand", "voice": "user", "state": "open", "seal": sid}}]})))
        read, stub = self.digest(), K.Stub(("verdict-only",))
        self.assertEqual(good("grade", "c2", stub=stub)["grade"], "verdict only")
        self.assertIn(QUESTION, stub.prompts[0][1])
        target, seal, ctx = self.q("SELECT target, seal, context FROM prediction")[0]
        self.assertEqual((target, seal, json.loads(ctx)["kind"]), ("user", sid, "speaker"))
        self.refused("^predictions-unread", lambda: self.own(read=read), Stale)           # a new grade too
        t = self.tally()
        self.assertEqual((t["rows"], t["unwritten"]), ({"speaker": {"verdict only": 1}}, 1))
        self.add_note(self.reading(*self.note_args(sid))[0].rstrip("\n"))
        self.assertEqual(self.tally()["unwritten"], 0)


if __name__ == "__main__":
    unittest.main()
