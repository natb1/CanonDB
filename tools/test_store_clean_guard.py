"""No test can start the real clean program: with the marker `NO_REAL_CLEAN_TURN` set and no runner given,
clean_turn.py refuses with `real-run-in-test`. Made-up data; temporary homes. First on PATH in every test is a stub
`claude` that leaves a file and exits 99, so that a guard that is off fails the test and still starts no model.

Run: cd tools && NO_REAL_CLEAN_TURN=1 python3 -m unittest test_store_clean_guard"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import clean_turn  # noqa: E402
import office_testkit  # noqa: E402
import store_testkit as K  # noqa: E402
import test_clean_turn  # noqa: E402
from store import clean, core  # noqa: E402
from store.roles import CleanFail  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")
MARKER = "NO_REAL_CLEAN_TURN"
WORD = "real-run-in-test"


class Guarded(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.top = tempfile.mkdtemp(prefix="clean-guard-")
        self.addCleanup(shutil.rmtree, self.top, True)
        self.started = os.path.join(self.top, "started")
        first = os.path.join(self.top, "bin")
        os.mkdir(first)
        stub = os.path.join(first, "claude")
        with open(stub, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\necho \"$@\" >> '%s'\nexit 99\n" % self.started)
        os.chmod(stub, 0o755)
        env = mock.patch.dict(os.environ, {"PATH": first + os.pathsep + os.environ["PATH"], MARKER: "1"})
        env.start()
        self.addCleanup(env.stop)
        self.assertEqual(shutil.which("claude"), stub)      # before anything that could start it
        self.runs = os.path.join(self.top, "runs")
        os.mkdir(self.runs)
        where = mock.patch.object(clean_turn, "RUNS", self.runs)
        where.start()
        self.addCleanup(where.stop)

    def nothing_started(self):
        self.assertFalse(os.path.exists(self.started), "the program was started")
        self.assertEqual(os.listdir(self.runs), [])


class TStub(Guarded):
    def test_the_stub_is_what_would_be_started(self):
        """Without the marker, or with it empty, nothing is refused: the program first on PATH is started."""
        for value in (None, ""):
            with self.subTest(value=value):
                os.environ.pop(MARKER, None)
                if value is not None:
                    os.environ[MARKER] = value
                got = clean_turn.run("a made-up spec", "a made-up prompt", "haiku")
                self.assertEqual((got["ok"], got["why"]), (False, "the run failed (exit 99)"))
                self.assertTrue(os.path.exists(self.started))
                os.unlink(self.started)


class TInProcess(Guarded):
    def refused(self, call):
        with self.assertRaises(clean_turn.Refusal) as e:
            call()
        self.assertEqual(e.exception.code, clean_turn.IN_TEST)
        self.assertTrue(str(e.exception).startswith(WORD), str(e.exception))
        self.assertNotIn("made-up", str(e.exception))
        self.assertNotIn(self.top, str(e.exception))
        self.nothing_started()

    def test_run(self):
        with mock.patch.object(tempfile, "mkdtemp", side_effect=AssertionError("a directory was made")):
            self.refused(lambda: clean_turn.run("a made-up spec", "a made-up prompt", "haiku"))

    def test_account(self):
        self.refused(clean_turn.account)

    def test_run_clean(self):
        for runner in ((), (None,)):
            with self.assertRaisesRegex(CleanFail, WORD):
                clean.run_clean("reader", "a made-up prompt", *runner)
        self.nothing_started()

    def test_run_clean_hands_on_the_refusal_of_the_run(self):
        with mock.patch.object(clean_turn, "account", return_value=K.EMAIL), \
                self.assertRaisesRegex(CleanFail, WORD):
            clean.run_clean("reader", "a made-up prompt")
        self.nothing_started()

    def test_a_falsy_runner_is_the_one_called(self):
        class Falsy(K.Stub):
            def __bool__(self):
                return False
        stub = Falsy(("A made-up answer.",))
        self.assertFalse(stub)
        self.assertEqual(clean.run_clean("reader", "a made-up prompt", stub)["answer"], "A made-up answer.")
        self.assertEqual(stub.runs(), 1)
        self.nothing_started()

    def test_a_stub_runs_as_before(self):
        stub = K.Stub(("A made-up answer.",))
        self.assertEqual(clean.run_clean("reader", "a made-up prompt", stub)["answer"], "A made-up answer.")
        self.assertEqual([c[0] for c in stub.calls], ["auth", "run"])
        self.nothing_started()

    def test_no_clean_turn_is_given_the_marker(self):
        self.assertNotIn(MARKER, clean_turn.environment())


class TMain(Guarded, test_clean_turn.Base):
    """The modes by `main`, its runner the default."""

    def refused(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = clean_turn.main(argv)
        self.assertEqual(code, clean_turn.IN_TEST, err.getvalue())
        self.assertIn(WORD, err.getvalue())
        self.assertFalse(os.path.exists(self.out))
        self.nothing_started()

    def test_probe(self):
        self.refused(["probe"])

    def test_answer(self):
        self.reading()
        self.refused(["answer", "--packet", self.packet, "--question", self.question, "--out", self.out,
                      "--leak", self.leak, "--approval", self.approval, "--lead", self.lead])

    def test_draw(self):
        self.refused(["draw", "--packet", self.packet, "--out", self.out])


class TKits(Guarded):
    def test_call_holds_the_marker(self):
        h = K.home(self)
        del os.environ[MARKER]
        self.assertEqual(K.call(h, "sitting")[MARKER], "1")

    def test_the_office_kit_holds_the_marker(self):
        del os.environ[MARKER]
        walk = office_testkit.Walk()
        self.addCleanup(walk.doCleanups)
        walk.setUp()
        self.assertEqual(walk.env[MARKER], "1")

    def test_importing_either_kit_sets_the_marker(self):
        env = {k: v for k, v in os.environ.items() if k != MARKER}
        for kit in ("store_testkit", "office_testkit"):
            done = subprocess.run([sys.executable, "-B", "-c", "import os, %s; print(os.environ.get(%r))" % (kit, MARKER)],
                                  cwd=HERE, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.stdout.strip(), "1", (kit, done.stderr[-300:]))

    def test_a_child_is_refused_and_seals_nothing(self):
        """The marker reaches `bin/principal` by the kit's environment alone."""
        h = K.home(self)
        K.seed(h)
        q = os.path.join(self.top, "q.md")
        with open(q, "w", encoding="utf-8") as fh:
            fh.write("Is a made-up errand run before the rain?")
        del os.environ[MARKER]
        before = K.txn_count(h)
        done = subprocess.run([BIN, "seal-turn", "reader", "--question", q, "--packet", "view"],
                              env=K.call(h, "sitting"), cwd=self.top, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, CleanFail.code, done.stderr[-300:])
        self.assertIn(WORD, done.stderr)
        self.assertFalse(os.path.exists(self.started), "the program was started")
        self.assertEqual(K.txn_count(h), before)
        c = core.open_store(h, "ro")
        try:
            self.assertEqual(c.execute("SELECT count(*) FROM seal").fetchone()[0], 0)
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
