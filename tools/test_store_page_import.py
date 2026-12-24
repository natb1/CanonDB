"""Tests of the page part's commands (build9 PAGE-DELTA §3, §4): `first-import --capture-open`, the probe at
`--plan`, `--capture-check`, the page's rows and their check at `--jobs`, the resume, `--clean --scratch`, the flip.

Through the CLI, with the runner of test_store_first_import (its made-up graph in place of the lift) and the page
part's two seams as shipped; the hook's records are written by hand in the seam's format (build9 PACKAGES.md "The
seam") into the window the command opened. Temporary PRINCIPAL_HOME and HOME, saved files under a temporary
`/tmp/claude-<x>/.../scratchpad`; made-up data only.

Run: cd tools && python3 -m unittest test_store_page_import"""
import ast
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)

from test_store_first_import import BIN, RUNNER_SHIPPED, S, Base  # noqa: E402
from test_store_import_fetch import AI, ART, DOC, TABS, Fetch, doclist  # noqa: E402

from store import first_import, paths, s1page  # noqa: E402

ADDR = "PAGEID"
URL = "https://example.invalid/artifact/" + ADDR
MARK = "ZQXPAGEMARK"
#: the runner with the page part's seams real; its made-up lift sets `copy_done` from FI_TEST_COPY_DONE
_G = "    G = json.loads(payload)\n"
RUN = RUNNER_SHIPPED.replace(_G, _G + "    if os.environ.get('FI_TEST_COPY_DONE'):\n"
                             "        rep['copy_done'] = float(os.environ['FI_TEST_COPY_DONE'])\n")
assert RUN != RUNNER_SHIPPED and "first_import.page_gather = lambda" not in RUN


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def jd(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"))


class P(Base):
    def setUp(self):
        super().setUp()
        self.claude = tempfile.mkdtemp(prefix="claude-", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.claude, True)
        self.scr = os.path.join(self.claude, "proj", "sess", "scratchpad", "s1")
        os.makedirs(self.scr)
        self.fake_home = os.path.join(self.tmp, "fakehome")
        os.makedirs(self.fake_home)
        self.write(self.ai, {"artifact": ART, "ai_root": AI, "page": URL})
        self.n = 0

    # -- the command
    def cmd(self, *flags, call="mint", **kw):
        kw.setdefault("HOME", self.fake_home)
        return self.run_fi(jobs=flags, call=call, runner=RUN, **kw)

    def opened(self, scr=None):
        r = self.cmd("--capture-open", "--scratch", scr or self.scr)
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        got = self.js(r)
        self.assertEqual(got["window"], "open")
        self.win = self.window()
        self.out = self.win["out_dir"]
        self.assertEqual(got["out_dir"], self.out)
        self.nd = os.path.join(self.wdir(), self.win["nonce"])
        return got

    def wdir(self, session=S):
        return os.path.join(s1page.root(self.h), session)

    def window(self, session=S):
        with open(os.path.join(self.wdir(session), "window.json")) as fh:
            return json.load(fh)

    def tree(self, top=None):
        """Every file under the page's root and the save directory, with its bytes (what a read-only run keeps)."""
        out = {}
        for base in (top or s1page.root(self.h), getattr(self, "out", None)):
            if not base or not os.path.isdir(base):
                continue
            for dp, _, fs in os.walk(base):
                for f in fs:
                    with open(os.path.join(dp, f), "rb") as fh:
                        out[os.path.join(dp, f)] = fh.read()
        return out

    # -- records in the seam's format
    def raw(self, name, data: bytes, d=None):
        p = os.path.join(d or self.nd, name)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, data)
        os.close(fd)
        return p

    def rec(self, prefix, rec):
        return self.raw("%s-%s.json" % (prefix, sha(rec["tool_use_id"])[:24]), jd(rec).encode())

    def tid(self):
        self.n += 1
        return "toolu_x%d" % self.n

    def lst(self, coll, docs, cursor_in=None, next_cursor=None, began=None, **kw):
        began = self.win["opened"] + 1 + self.n if began is None else began
        out = []
        for i, v, b in docs:
            raw = jd(b).encode()
            self.raw("b-%s.json" % sha(raw), raw)
            out.append({"id": i, "version": v, "sha256": sha(raw), "bytes": len(raw)})
        r = {"v": 1, "kind": "capture", "at": began + 0.3, "began": began, "tool_use_id": self.tid(), "url": URL,
             "action": "list", "collection": coll, "cursor_in": cursor_in, "input_extra": [], "doc_id_in": False,
             "out_dir": self.out, "saved_dir": os.path.join(self.out, coll), "next_cursor": next_cursor,
             "skipped": 0, "found": None, "docs": out, "problems": []}
        r.update(kw)
        self.rec("c", r)
        return r

    def write_rec(self, at, collections=("ordo",)):
        self.rec("w", {"v": 1, "kind": "write", "at": at, "tool_use_id": self.tid(), "action": "batch",
                       "collections": list(collections), "failed": False})

    def probe_captures(self, linked=True):
        """RUNBOOK §0b: `ordo` with limit 1, the same with its next_cursor, one `lines` with limit 1."""
        self.lst("ordo", [("current", 3, {"t": "now " + MARK})], next_cursor="c2")
        self.lst("ordo", [("session", 1, {"s": 1})], cursor_in="c2" if linked else "zz", next_cursor="c3")
        self.lst("lines", [("l-a", 4, {"state": "open"})], next_cursor="l2")

    def whole(self, began=None):
        b = (lambda k: None) if began is None else (lambda k: began + k)
        self.lst("ordo", [("current", 3, {"t": "now " + MARK}), ("session", 1, {"s": 1})], next_cursor="c2",
                 began=b(0))
        self.lst("ordo", [("rule", 2, {"r": [1, 2]})], cursor_in="c2", began=b(1))
        self.lst("lines", [("l-a", 4, {"state": "open", "q": MARK}), ("l-b", 1, {"state": 7})], began=b(2))

    def jobs(self, copy_done=None, **kw):
        cd = self.win["opened"] - 100 if copy_done is None else copy_done
        return self.cmd("--jobs", "s1-imp-1-copy", FI_TEST_COPY_DONE=repr(cd), **kw)

    def page_rows(self):
        return {t: self.count('SELECT count(*) FROM "%s"' % t) for t in ("page_doc", "line")} | {
            "doc": self.count("SELECT count(*) FROM doc WHERE kind='line-rev'")}

    def refused_word(self, r, word, code=4):
        self.assertEqual(r.returncode, code, (r.stdout.decode()[-400:], r.stderr.decode()[-600:]))
        out = r.stdout.decode() + r.stderr.decode()
        self.assertIn(word, out)
        self.assertNotIn(MARK, out)
        self.assertNotIn("Traceback", out)

    def init_check(self):
        r = subprocess.run([BIN, "init-check"], input=b"", capture_output=True,
                           env=self.env(HOME=self.fake_home), timeout=60, cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.js(r)

    def foreign(self, opened, session="sess-other"):
        d = self.wdir(session)
        os.makedirs(os.path.join(d, "f" * 32))
        self.raw("window.json", jd({"v": 1, "session": session, "nonce": "f" * 32, "opened": opened,
                                    "out_dir": os.path.join(self.claude, "elsewhere")}).encode(), d)
        return d


class TCaptureOpen(P):
    def test_opens_the_window_of_the_seam(self):
        got = self.opened()
        self.assertEqual(got["read_seconds"], s1page.AGE)
        self.assertEqual(self.win["session"], S)
        self.assertEqual(self.out, os.path.realpath(os.path.join(self.scr, "speaker", "first-import-page")))
        self.assertEqual(os.stat(self.out).st_mode & 0o777, 0o700)
        self.assertTrue(os.path.isdir(self.nd))
        self.assertEqual(os.listdir(self.nd), [])
        self.assertEqual(self.init_check()["fetch_left"], 1)            # §4: `fetch_left` adds the window

    def test_i1_no_call_record_opens_nothing(self):
        r = self.cmd("--capture-open", "--scratch", self.scr, call=None)
        self.refused_word(r, "no call record")
        self.assertFalse(os.path.exists(s1page.root(self.h)))
        self.assertFalse(os.path.exists(os.path.join(self.scr, "speaker")))

    def test_not_offered_opens_nothing(self):
        from store import core
        core.merge_state({"first_import": {"seq": 7}}, self.h)          # a first import recorded: not-covered
        r = self.cmd("--capture-open", "--scratch", self.scr)
        self.refused_word(r, "not offered")
        self.assertFalse(os.path.exists(self.wdir()))

    def test_removes_earlier_windows(self):
        self.opened()
        first = self.win["nonce"]
        self.whole()
        old = self.foreign(time.time() - 2 * s1page.AGE)                 # another session's, old: removed
        self.opened()
        self.assertNotEqual(self.win["nonce"], first)
        self.assertEqual(os.listdir(self.nd), [])
        self.assertFalse(os.path.exists(old))
        self.assertEqual(os.listdir(self.out), [])

    def test_scratch_outside_a_root_or_through_a_link_opens_nothing(self):
        other = os.path.join(self.tmp, "not-scratch")
        os.makedirs(other)
        link_scr = os.path.join(self.claude, "proj", "sess", "scratchpad", "s2")
        os.makedirs(link_scr)
        os.symlink(os.path.join(self.claude, "elsewhere"), os.path.join(link_scr, "speaker"))
        os.makedirs(os.path.join(self.claude, "elsewhere"))
        for scr in (other, link_scr):
            with self.subTest(scr):
                r = self.cmd("--capture-open", "--scratch", scr)
                self.refused_word(r, "plan-path")
                self.assertFalse(os.path.exists(self.wdir()))
        self.assertEqual(os.listdir(os.path.join(self.claude, "elsewhere")), [])

    def test_a_directory_shape_nobody_foresaw_is_a_class_word(self):
        """build9 judge R2: `speaker` a file; `store/s1` not writable: exit 4 `malformed (<Type>)`, no traceback,
        no path."""
        sp = os.path.join(self.scr, "speaker")
        with open(sp, "w") as fh:
            fh.write("a file where the directory should stand")
        r = self.cmd("--capture-open", "--scratch", self.scr)
        self.refused_word(r, "malformed (FileExistsError)")
        self.assertNotIn(self.scr, r.stdout.decode() + r.stderr.decode())
        os.unlink(sp)
        s1 = os.path.dirname(s1page.root(self.h))
        os.makedirs(s1, exist_ok=True)
        os.close(os.open(os.path.join(s1, "lock"), os.O_RDWR | os.O_CREAT, 0o600))
        shutil.rmtree(s1page.root(self.h), True)
        os.chmod(s1, 0o500)
        try:
            r = self.cmd("--capture-open", "--scratch", self.scr)
        finally:
            os.chmod(s1, 0o700)
        self.refused_word(r, "malformed (PermissionError)")
        self.assertNotIn(self.h, r.stdout.decode() + r.stderr.decode())

    def test_scratch_needed_and_only_with_its_commands(self):
        from store import cli
        r = self.cmd("--capture-open")
        self.assertEqual(r.returncode, cli.USAGE, r.stderr)
        self.assertFalse(os.path.exists(s1page.root(self.h)))
        r = self.cmd("--jobs", "s1-imp-1-copy", "--scratch", self.scr)
        self.assertEqual(r.returncode, cli.USAGE, r.stderr)
        self.assertEqual(self.imports(), 0)


class TPlanProbe(P):
    def plan_args(self, scr=None):
        scr = scr or self.scr
        lists = os.path.join(scr, "coordinator", "lists", "s1-b1-r1-fetch")
        os.makedirs(lists, exist_ok=True)
        dl = self.write(os.path.join(lists, "doc-%s.json" % DOC), doclist(json.loads(json.dumps(TABS))))
        self.plan_dir = os.path.join(scr, "coordinator", "import-plan")
        return ("--plan", dl, "--out", self.plan_dir, "--sitting", "s1")

    def test_probe_passes_and_the_plan_removes_the_window(self):
        self.opened()
        self.probe_captures()
        r = self.cmd(*self.plan_args())
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        got = self.js(r)
        self.assertEqual(got["page"], {"ordo": 2, "lines": 1, "harness_extra": 0})
        self.assertNotIn("page_left", got)
        self.assertTrue(os.path.exists(os.path.join(self.plan_dir, "plan.json")))
        self.assertFalse(os.path.exists(s1page.root(self.h)))           # §4: removed on exit
        self.assertFalse(os.path.exists(self.out))
        self.assertNotIn(MARK, r.stdout.decode() + r.stderr.decode())

    def test_second_call_not_linked_refuses(self):
        self.opened()
        self.probe_captures(linked=False)
        r = self.cmd(*self.plan_args())
        self.refused_word(r, "page-not-whole: 1")
        self.assertFalse(os.path.exists(self.plan_dir))
        self.assertFalse(os.path.exists(s1page.root(self.h)))           # a refusal after P4 removes too

    def test_no_capture_refuses(self):
        r = self.cmd(*self.plan_args())
        self.refused_word(r, "page-not-captured (hook-silent)")
        self.assertFalse(os.path.exists(self.plan_dir))

    def test_saved_to_another_scratch_is_shape(self):
        other = os.path.join(self.claude, "proj", "sess", "scratchpad", "s9")
        os.makedirs(other)
        self.opened(other)
        self.probe_captures()
        r = self.cmd(*self.plan_args())
        self.refused_word(r, "page-capture-shape")
        self.assertFalse(os.path.exists(self.plan_dir))

    def test_r8_no_permit_leaves_the_probe_standing_and_the_rerun_passes(self):
        self.opened()
        self.probe_captures()
        before = self.tree()
        r = self.cmd(*self.plan_args(), call=None)
        self.refused_word(r, "no call record")
        self.assertEqual(self.tree(), before)
        r = self.cmd(*self.plan_args())
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        self.assertEqual(self.js(r)["page"], {"ordo": 2, "lines": 1, "harness_extra": 0})

    def test_p4_refuses_every_command_and_removes_nothing(self):
        self.opened()
        self.probe_captures()
        other = self.foreign(time.time() - 10)
        before = self.tree()
        for flags in (("--capture-open", "--scratch", self.scr), ("--capture-check",), self.plan_args(),
                      ("--jobs", "s1-imp-1-copy"), ("--clean", "--scratch", self.scr)):
            with self.subTest(flags[0]):
                r = self.cmd(*flags)
                self.refused_word(r, "page-capture-other: 1")
                self.assertEqual(self.tree(), before)
                self.assertTrue(os.path.exists(other))
        self.assertEqual(self.imports(), 0)


class TCaptureCheck(P):
    def checked(self, setup, word):
        self.opened()
        setup()
        before = self.tree()
        self.assertTrue(before)
        r = self.cmd("--capture-check")
        self.refused_word(r, word)
        self.assertEqual(self.tree(), before)                            # read-only: the captures stand
        self.assertGreater(self.init_check()["fetch_left"], 0)

    def test_not_whole(self):
        def setup():
            self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")       # its next page never listed
            self.lst("lines", [("l-a", 1, {"state": "open"})])
        self.checked(setup, "page-not-whole: 1")

    def test_written_after_capture(self):
        def setup():
            self.whole()
            self.write_rec(self.win["opened"] + 30)
        self.checked(setup, "page-written-after-capture: 1")

    def test_shape(self):
        def setup():
            self.whole()
            self.raw("stray.json", b"{}")
        self.checked(setup, "page-capture-shape: 1")

    def test_other_page(self):
        def setup():
            self.lst("ordo", [("current", 3, {"a": 1})], url="https://example.invalid/artifact/OTHERPAGE")
            self.lst("lines", [("l-a", 1, {"state": "open"})])
        self.checked(setup, "page-other: 1")

    def test_moved(self):
        def setup():
            self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")
            self.lst("ordo", [("current", 3, {"a": 1})], cursor_in="c2")
            self.lst("lines", [("l-a", 1, {"state": "open"})])
        self.checked(setup, "page-moved: 1")

    def test_declined(self):
        self.checked(lambda: self.rec("d", {"v": 1, "kind": "declined", "at": self.win["opened"] + 2,
                                            "tool_use_id": self.tid(), "word": "helper"}),
                     "page-not-captured (helper)")

    def test_i1_no_call_record_reads_nothing(self):
        self.opened()
        self.whole()
        self.write_rec(self.win["opened"] + 30)                           # it would refuse: I1 comes first
        before = self.tree()
        r = self.cmd("--capture-check", call=None)
        self.refused_word(r, "no call record")
        self.assertNotIn("page-written", r.stdout.decode() + r.stderr.decode())
        self.assertEqual(self.tree(), before)

    def test_hook_silent(self):
        self.opened()
        r = self.cmd("--capture-check")
        self.refused_word(r, "page-not-captured (hook-silent)")
        self.assertTrue(os.path.isdir(self.nd))

    def test_r9_whole_passes_then_jobs_pass(self):
        self.opened()
        self.whole()
        before = self.tree()
        r = self.cmd("--capture-check")
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        self.assertEqual(self.js(r)["page"], {"ordo": 3, "lines": 2, "harness_extra": 0})
        self.assertNotIn(MARK, r.stdout.decode())
        self.assertEqual(self.tree(), before)                            # exit 0 removes nothing either
        r = self.jobs()
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-800:])
        got = self.js(r)
        self.assertEqual(got["page"], {"ordo": 3, "lines": 2, "harness_extra": 0})     # §3: stdout `page`
        self.assertTrue(got["compare"]["ok"])
        self.assertNotIn(MARK, r.stdout.decode() + r.stderr.decode())
        self.assertEqual(self.page_rows(), {"page_doc": 3, "line": 2, "doc": 2})
        rep = first_import.read_report(self.h)
        self.assertEqual(rep["page"]["address_sha256"], sha(ADDR))
        self.assertEqual(rep["page"]["expected"]["page_doc"]["n"], 3)
        self.assertTrue(rep["page_compare"]["ok"])
        self.assertFalse(os.path.exists(s1page.root(self.h)))           # §4: removed on exit 0
        self.assertFalse(os.path.exists(self.out))
        c = self.db()
        try:
            body = c.execute("SELECT body FROM page_doc WHERE name='current'").fetchone()[0]
            st = dict(c.execute("SELECT id, state FROM line"))
        finally:
            c.close()
        self.assertIn(MARK, body)                                        # the `b-` copy, in the store only
        self.assertEqual(st, {"l-a": "open", "l-b": None})


class TJobs(P):
    def noted(self):
        for noted in (["__artifactNewA", "__artifactNewB"], ["__artifactNewB"]):
            r = self.lst("ordo", [], action="get", harness_extra=noted, doc_id_in=True, out_dir=None,
                         saved_dir=None, found=True)
            self.rec("c", dict(r, docs=[{"id": "current", "version": 3, "sha256": None, "bytes": None}]))

    def counted(self, r, page):
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-800:])
        self.assertEqual(self.js(r)["page"], dict(page, harness_extra=2))
        self.assertNotIn("__artifact", r.stdout.decode() + r.stderr.decode())

    def test_harness_extra_is_counted_on_exit_0_and_never_named(self):
        self.opened()
        self.whole()
        self.noted()
        self.counted(self.cmd("--capture-check"), {"ordo": 3, "lines": 2})       # said before the commit too
        self.counted(self.jobs(), {"ordo": 3, "lines": 2})

    def test_harness_extra_is_counted_at_the_plan_and_never_named(self):
        self.opened()
        self.probe_captures()
        self.noted()
        self.counted(self.cmd(*TPlanProbe.plan_args(self)), {"ordo": 2, "lines": 1})

    def test_p0_capture_before_the_copy_refuses(self):
        for late in (True, False):
            with self.subTest(late=late):
                self.opened()
                self.whole()
                # the first capture began at opened + 1: a copy done 0.5 s before it is too close (N12)
                r = self.jobs(copy_done=self.win["opened"] + 0.5) if late else self.cmd("--jobs", "s1-imp-1-copy")
                self.refused_word(r, "page-before-fetch")
                self.assertEqual(self.record_rows(), 0)
                self.assertFalse(os.path.exists(s1page.root(self.h)))

    def test_p2_stale_refuses(self):
        self.opened()
        began = time.time() - s1page.AGE - 60
        self.whole(began=began)
        r = self.jobs(copy_done=began - 100)
        self.refused_word(r, "page-stale")
        self.assertEqual(self.record_rows(), 0)
        self.assertFalse(os.path.exists(s1page.root(self.h)))

    def test_review_b1_e_a_write_after_the_gather_rolls_back(self):
        self.opened()
        self.whole()
        args = [sys.executable, "-c", RUN, "first-import", "--confirmed-in-chat", __import__("socket").gethostname(),
                "--jobs", "s1-imp-1-copy"]
        env = self.env(self.call(), HOME=self.fake_home, FI_TEST_GRAPH=self.graph(), FI_TEST_AI="[]",
                       FI_TEST_COPY_DONE=repr(self.win["opened"] - 100), PRINCIPAL_FAULT="sleep_in_begin",
                       PRINCIPAL_FAULT_SLEEP="3")
        p = subprocess.Popen(args, env=env, cwd=self.proj, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
        pay = paths.payload_dir(self.h)
        for _ in range(400):                                             # the attempt stands: gather returned
            if os.path.isdir(pay) and os.listdir(pay):
                break
            time.sleep(0.05)
        self.assertTrue(os.path.isdir(pay) and os.listdir(pay), "the run did not reach its attempt")
        self.write_rec(self.win["opened"] + 100)                        # dated after every capture began
        out, err = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 4, (out[-300:], err[-600:]))
        self.assertIn(b"page-written-after-capture: 1", out + err)
        self.assertEqual(self.record_rows(), 0)
        self.assertEqual(self.imports(), 0)

    def test_fault_after_the_page_rows_imports_nothing(self):
        self.opened()
        self.whole()
        r = self.jobs(PRINCIPAL_FAULT="import_after_page")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("store-fault", r.stdout.decode() + r.stderr.decode())
        self.assertEqual(self.record_rows(), 0)
        self.assertEqual(self.imports(), 0)

    def test_refusals_of_the_layer_are_classed(self):
        for word in s1page.WORDS:
            with self.subTest(word):
                msg = str(first_import.Fault(word, 2)) + " (attempt a0)"
                self.assertEqual(first_import.classify(msg), word + ": 2")
        self.assertEqual(first_import.classify(str(first_import.Fault("page-not-captured (no-list)"))),
                         "page-not-captured (no-list)")


class TResume(P):
    def committed(self):
        self.opened()
        self.whole()
        r = self.jobs(PRINCIPAL_FAULT="kill_after_commit")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.imports(), 1)
        self.assertTrue(os.path.exists(self.wdir()))                     # killed: the window still stands

    def resume(self):
        return self.cmd()

    def reply(self, r):
        """A differing run prints its error first, then the reply."""
        return json.loads([ln for ln in r.stdout.decode().splitlines() if '"compare"' in ln][-1])

    def test_resume_checks_the_page_and_removes_the_window(self):
        self.committed()
        r = self.resume()
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        got = self.js(r)
        self.assertTrue(got["resumed"])
        self.assertEqual(got["page"], {"ordo": 3, "lines": 2, "harness_extra": 0})
        self.assertFalse(os.path.exists(s1page.root(self.h)))           # R8: the resume removes too

    def test_r2_report_without_page_is_differing(self):
        self.committed()
        rep = first_import.read_report(self.h)
        del rep["page"]
        first_import.write_report(rep, self.h)
        r = self.resume()
        self.assertEqual(r.returncode, 4, r.stderr.decode()[-600:])
        got = self.reply(r)
        self.assertFalse(got["ok"])
        self.assertIn("page", got["compare"]["local_differing"])

    def test_r2_page_doc_changed_after_the_commit_is_differing(self):
        self.committed()
        c = sqlite3.connect(paths.db(self.h))
        try:
            c.execute("UPDATE page_doc SET body='{}' WHERE name='rule'")
            c.commit()
        finally:
            c.close()
        r = self.resume()
        self.assertEqual(r.returncode, 4, r.stderr.decode()[-600:])
        got = self.reply(r)
        self.assertEqual(got["compare"]["local_differing"], ["page.page_doc"])


class TClean(P):
    def test_clean_scratch_removes_windows_and_saved_files(self):
        self.opened()
        self.whole()
        stray = os.path.join(self.claude, "proj", "sess", "scratchpad", "s3")
        os.makedirs(os.path.join(stray, "speaker", "first-import-page", "ordo"))
        r = self.cmd("--clean", "--scratch", stray)
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        self.assertEqual(self.js(r)["fetch_left"], 0)
        self.assertFalse(os.path.exists(s1page.root(self.h)))
        self.assertFalse(os.path.exists(self.out))
        self.assertFalse(os.path.exists(os.path.join(stray, "speaker", "first-import-page")))

    def test_clean_scratch_through_a_link_is_refused(self):
        bad = os.path.join(self.tmp, "nowhere")
        os.makedirs(bad)
        r = self.cmd("--clean", "--scratch", bad)
        self.refused_word(r, "plan-path")


class TFlip(P):
    def test_init_check_reads_built(self):
        self.assertEqual(self.init_check()["page_part"], "built")
        self.assertTrue(first_import.PAGE_PART_BUILT)

    def test_hook_holds_the_loaders_ages(self):
        with open(os.path.join(ROOT, "hooks", "page-capture.py")) as fh:
            tree = ast.parse(fh.read())
        vals = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in ("AGE", "WRITE_AGE"):
                    vals[node.targets[0].id] = ast.literal_eval(node.value)
        self.assertEqual(vals, {"AGE": s1page.AGE, "WRITE_AGE": s1page.WRITE_AGE})


class TCopyDone(Fetch):
    """P0's time from the real lift: `gather` sets `rep["copy_done"]` to the newest done time of the copy jobs."""

    def test_gather_sets_copy_done(self):
        seen = {}

        def rec(home, session, address, out_dir, copy_done, lock_at):
            seen.update(copy_done=copy_done, address=address)
            return s1page.PageSet()
        first_import.page_gather = rec
        jobs = self.fetched()
        from hypo import board as hboard
        with open(os.path.join(self.state, hboard.FILE)) as fh:
            b = json.load(fh)
        done = max(first_import._parse_time(b["jobs"][j]["updated"]) for j in jobs)
        self.assertTrue(self.run_fi(jobs)["ok"])
        self.assertEqual(seen["copy_done"], done)
        self.assertIsNone(seen["address"])                              # this notebook names no page


if __name__ == "__main__":
    unittest.main()
