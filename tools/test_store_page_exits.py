"""Tests of the page part's removal on every exit (build9 PAGE-DELTA §4; review B2, R8): after `--jobs` exit 0,
each refusal, "not offered", the resume, SIGTERM and SIGHUP the capture windows (`store/s1/page/`) and the page's
save directory are gone; a kill -9 leaves them for `--clean --scratch`; `--clean` removes them after a committed
import too; a save directory that cannot be removed keeps its window, counted by `fetch_left`, until a `--clean`
can; saved files no window points at go with `--clean --scratch`; P4 refuses every command and removes nothing.

Through the CLI with the runner of test_store_page_import (the page part's seams as shipped); records written by
hand in the seam's format. Temporary PRINCIPAL_HOME and HOME, saved files under a temporary
`/tmp/claude-<x>/.../scratchpad`; made-up data only.

Run: cd tools && python3 -m unittest test_store_page_exits"""
import fcntl
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_store_page_import import MARK, RUN, P, jd  # noqa: E402

from store import core, first_import, paths, s1page  # noqa: E402


class X(P):
    def gone(self):
        """§4: no window, no `page/`, no save directory; `fetch_left` counts none of it."""
        self.assertFalse(os.path.lexists(s1page.root(self.h)))
        self.assertFalse(os.path.lexists(self.out))
        self.assertEqual(s1page.left(self.h, {}), 0)

    def stands(self):
        self.assertTrue(os.path.isdir(self.nd))
        self.assertTrue(os.path.isdir(self.out))
        self.assertGreater(self.init_check()["fetch_left"], 0)

    def saved(self, out=None):
        """A file the tool saved in the page's save directory (the hook copies bodies from it; it is page text)."""
        d = os.path.join(out or self.out, "ordo")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "current.json"), "w") as fh:
            fh.write(jd({"t": MARK}))
        return d

    def ready(self, whole=True):
        self.opened()
        if whole:
            self.whole()
        self.saved()

    def popen(self, fault, sleep="40"):
        args = [sys.executable, "-c", RUN, "first-import", "--confirmed-in-chat", socket.gethostname(),
                "--jobs", "s1-imp-1-copy"]
        env = self.env(self.call(), HOME=self.fake_home, FI_TEST_GRAPH=self.graph(), FI_TEST_AI="[]",
                       FI_TEST_COPY_DONE=repr(self.win["opened"] - 100), PRINCIPAL_FAULT=fault,
                       PRINCIPAL_FAULT_SLEEP=sleep)
        return subprocess.Popen(args, env=env, cwd=self.proj, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)

    def wait_attempt(self, p):
        pay = paths.payload_dir(self.h)
        for _ in range(400):
            if (os.path.isdir(pay) and os.listdir(pay)) or p.poll() is not None:
                break
            time.sleep(0.05)
        self.assertTrue(os.path.isdir(pay) and os.listdir(pay), "the run did not reach its attempt")

    def committed_killed(self):
        """An import committed by a run killed right after its commit: the window and its saved files stand."""
        self.ready()
        r = self.jobs(PRINCIPAL_FAULT="kill_after_commit")
        self.assertEqual(r.returncode, -9)
        self.assertEqual(self.imports(), 1)
        self.stands()


class TJobsExits(X):
    def test_exit_0_removes(self):
        self.ready()
        r = self.jobs()
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        got = self.js(r)
        self.assertTrue(got["ok"])
        self.assertNotIn("page_left", got)
        self.assertNotEqual(got.get("removed"), False)
        self.gone()
        self.assertEqual(self.init_check()["fetch_left"], 0)

    def refusal_removes(self, setup, word, flags=None, code=4, whole=True):
        self.ready(whole)
        setup()
        r = self.cmd(*flags) if flags is not None else self.jobs()
        self.refused_word(r, word, code)
        self.assertEqual(self.record_rows(), 0)
        self.gone()

    def test_no_jobs_removes(self):
        self.refusal_removes(lambda: None, "--jobs names the done copy jobs", flags=())

    def test_not_the_first_removes(self):
        self.refusal_removes(lambda: core.merge_state({"first_import": {"seq": 7}}, self.h), "not the first")

    def test_not_offered_removes(self):
        def unreadable():
            with open(self.ai, "w") as fh:
                fh.write("{not json")
        self.refusal_removes(unreadable, "not offered")

    def test_page_refusals_remove(self):
        def moved():
            self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")
            self.lst("ordo", [("current", 3, {"a": 1})], cursor_in="c2")
            self.lst("lines", [("l-a", 1, {"state": "open"})])

        def not_whole():
            self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")
            self.lst("lines", [("l-a", 1, {"state": "open"})])
        declined = {"v": 1, "kind": "declined", "tool_use_id": "toolu_d1", "word": "helper"}
        cases = (
            ("page-before-fetch", lambda: None, ("--jobs", "s1-imp-1-copy"), True),
            ("page-written-after-capture: 1", lambda: self.write_rec(self.win["opened"] + 30), None, True),
            ("page-capture-shape: 1", lambda: self.raw("stray.json", b"{}"), None, True),
            ("page-other: 1", lambda: self.lst("ordo", [("current", 3, {"a": 1})],
                                               url="https://example.invalid/artifact/OTHERPAGE"), None, False),
            ("page-moved: 1", moved, None, False),
            ("page-not-whole: 1", not_whole, None, False),
            ("page-not-captured (helper)", lambda: self.rec("d", dict(declined, at=self.win["opened"] + 2)),
             None, False),
            ("page-not-captured (hook-silent)", lambda: None, None, False),
        )
        for word, setup, flags, whole in cases:
            with self.subTest(word):
                self.refusal_removes(setup, word, flags, whole=whole)

    def test_store_fault_after_the_page_rows_removes(self):
        self.ready()
        r = self.jobs(PRINCIPAL_FAULT="import_after_page")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("store-fault", r.stdout.decode() + r.stderr.decode())
        self.assertEqual(self.record_rows(), 0)
        self.gone()

    def test_refused_by_the_lock_removes_nothing(self):
        """R1: a second run, refused before P4, reads and removes nothing under `s1/`."""
        self.ready()
        before = self.tree()
        fd = os.open(os.path.join(first_import.s1_dir(self.h), "lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for flags in (("--jobs", "s1-imp-1-copy"), ("--clean", "--scratch", self.scr), ()):
                with self.subTest(flags):
                    r = self.cmd(*flags)
                    self.refused_word(r, "another first-import is running")
                    self.assertEqual(self.tree(), before)
        finally:
            os.close(fd)
        self.stands()


class TResumeExits(X):
    def test_resume_removes(self):
        self.committed_killed()
        r = self.cmd()
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        self.assertTrue(self.js(r)["resumed"])
        self.gone()

    def test_differing_resume_removes(self):
        self.committed_killed()
        c = sqlite3.connect(paths.db(self.h))
        try:
            c.execute("UPDATE page_doc SET body='{}' WHERE name='rule'")
            c.commit()
        finally:
            c.close()
        r = self.cmd()
        self.assertEqual(r.returncode, 4, r.stderr.decode()[-600:])
        self.gone()

    def test_resume_refused_as_checked_removes(self):
        """A third run after the check: refused "not the first", and still removes (every exit after P4)."""
        self.committed_killed()
        self.assertEqual(self.cmd().returncode, 0)
        os.makedirs(os.path.join(self.wdir(), "a" * 32))                # a pointer left by some earlier run
        r = self.cmd()
        self.refused_word(r, "not the first")
        self.assertFalse(os.path.lexists(s1page.root(self.h)))


class TSignals(X):
    def stopped(self, signum):
        self.ready()
        p = self.popen("sleep_in_begin")
        self.wait_attempt(p)
        time.sleep(0.3)
        p.send_signal(signum)
        try:
            out, err = p.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            self.fail("the run did not end on the signal")
        self.assertNotEqual(p.returncode, 0)
        self.assertNotIn(MARK.encode(), out + err)
        self.assertEqual(self.record_rows(), 0)
        self.gone()

    def test_sigterm_removes(self):
        self.stopped(signal.SIGTERM)

    def test_sighup_removes(self):
        self.stopped(signal.SIGHUP)

    def test_kill_9_then_clean_scratch_removes(self):
        self.ready()
        p = self.popen("kill_before_commit")
        p.communicate(timeout=60)
        self.assertEqual(p.returncode, -9)
        self.stands()                                                   # nothing ran its `finally`
        r = self.cmd("--clean", "--scratch", self.scr)
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        got = self.js(r)
        self.assertTrue(got["ok"])
        self.assertEqual(got["fetch_left"], 0)
        self.gone()


class TClean(X):
    def test_clean_after_a_committed_import_removes(self):
        self.committed_killed()
        r = self.cmd("--clean")
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        self.assertTrue(self.js(r)["ok"])
        self.gone()
        self.assertTrue(os.path.exists(first_import.report_path(self.h)))  # the resume's report stays
        self.assertEqual(self.imports(), 1)

    def test_saved_files_with_no_window_go_with_clean_scratch(self):
        out = os.path.join(self.scr, "speaker", "first-import-page")
        self.out = out
        self.saved(out)
        r = self.cmd("--clean")
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        self.assertTrue(os.path.isdir(out))                             # no window points at it: out of reach
        r = self.cmd("--clean", "--scratch", self.scr)
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        self.assertTrue(self.js(r)["ok"])
        self.assertFalse(os.path.lexists(out))
        self.assertTrue(os.path.isdir(os.path.join(self.scr, "speaker")))
        self.gone()


class TUnremovable(X):
    """Review B2: an `out_dir` that cannot be removed keeps its window (the only pointer), counted by `fetch_left`;
    the reply says `removed: false` and `page_left`; once removable, `--clean` removes both."""

    def lock_parent(self):
        par = os.path.dirname(self.out)
        os.chmod(par, 0o500)
        self.addCleanup(os.chmod, par, 0o700)                           # before the temp tree's removal

    def after(self, r, code=0):
        self.assertEqual(r.returncode, code, (r.stdout.decode()[-400:], r.stderr.decode()[-600:]))
        got = self.js(r)
        self.assertEqual(got.get("removed"), False)
        self.assertEqual(got.get("page_left"), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.wdir(), "window.json")))
        self.assertTrue(os.path.isdir(self.out))
        self.assertEqual(s1page.left(self.h, {}), 1)
        self.assertGreater(self.init_check()["fetch_left"], 0)
        os.chmod(os.path.dirname(self.out), 0o700)
        r = self.cmd("--clean")
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        got = self.js(r)
        self.assertTrue(got["ok"])
        self.assertNotIn("page_left", got)
        self.assertEqual(got["fetch_left"], 0)
        self.gone()
        return got

    def test_jobs_exit_0(self):
        self.ready()
        self.lock_parent()
        r = self.jobs()
        self.assertTrue(self.js(r)["ok"])
        self.assertEqual(self.imports(), 1)
        self.after(r)

    def test_jobs_refused(self):
        self.ready()
        self.write_rec(self.win["opened"] + 30)
        self.lock_parent()
        r = self.jobs()
        self.refused_word(r, "page-written-after-capture: 1")
        self.assertTrue(os.path.isfile(os.path.join(self.wdir(), "window.json")))
        self.assertEqual(s1page.left(self.h, {}), 1)
        os.chmod(os.path.dirname(self.out), 0o700)
        self.assertEqual(self.cmd("--clean").returncode, 0)
        self.gone()

    def test_clean(self):
        self.ready()
        self.lock_parent()
        r = self.cmd("--clean")
        got = self.js(r)
        self.assertFalse(got["ok"])
        self.assertGreater(got["fetch_left"], 0)
        self.after(r, r.returncode)

    def test_plan(self):
        from test_store_page_import import TPlanProbe
        self.opened()
        self.probe_captures()
        self.saved()
        self.lock_parent()
        r = self.cmd(*TPlanProbe.plan_args(self))
        self.assertEqual(self.js(r)["page"], {"ordo": 2, "lines": 1, "harness_extra": 0})
        self.after(r)


class TP4(X):
    """P4 once per command: another session's young window refuses it; nothing removed, both windows stand."""

    def test_p4_per_command(self):
        from test_store_page_import import TPlanProbe
        self.ready()
        fout = os.path.join(self.claude, "proj", "other", "scratchpad", "s1", "speaker", "first-import-page")
        self.saved(fout)
        d = self.wdir("sess-other")
        os.makedirs(os.path.join(d, "f" * 32))
        self.raw("window.json", jd({"v": 1, "session": "sess-other", "nonce": "f" * 32,
                                    "opened": time.time() - 10, "out_dir": fout}).encode(), d)
        before = self.tree()
        before.update(self.tree(fout))
        plan = TPlanProbe.plan_args(self)
        for flags in (("--capture-open", "--scratch", self.scr), ("--capture-check",), plan,
                      ("--jobs", "s1-imp-1-copy"), ("--clean", "--scratch", self.scr)):
            with self.subTest(flags[0]):
                r = self.cmd(*flags)
                self.refused_word(r, "page-capture-other: 1")
                now = self.tree()
                now.update(self.tree(fout))
                self.assertEqual(now, before)
                self.assertTrue(os.path.isfile(os.path.join(d, "window.json")))
                self.assertTrue(os.path.isfile(os.path.join(self.wdir(), "window.json")))
        self.assertEqual(self.imports(), 0)


if __name__ == "__main__":
    unittest.main()
