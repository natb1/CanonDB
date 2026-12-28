"""The backup and the restore by the record's flag: at `files` the words, the exits and the files as before the store
(`GOLDEN`, read off the code before it); at `store` the files as they stand, those set aside among them, and no file
brought back in the place of what the store holds. Every word and id is invented; the homes are temporary."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import store_testkit  # record is loaded before a test names a home
from hypo import board, inhand, persist, record, state
from store import core, inhand_rows, paths

HERE = os.path.dirname(os.path.abspath(__file__))
T0, T1, T2, T3 = ("2030-01-02T0%d:00:00Z" % n for n in range(3, 7))
SITTING = "s203001020304"
WORDS = ("PRINCIPAL_HOME", "PRINCIPAL_CALL", "PRINCIPAL_CONFIG_DIR", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT",
         "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID")
CLASSES = {"board": board.FILE, "inhand": inhand.NAME, "reach": "reach-readings.json", "smoke": "smoke.json"}
STAMP = "20300102T040506Z"

#: a run at `files`: each command (or a loss of `$STATE`), its exit, stdout and stderr
GOLDEN = (
    (("backup", "--now", T0), 0,
     "state: 6 copied, 0 unchanged, 0 removed\n"
     "sittings/s203001020304: 3 copied, 0 unchanged, 0 removed\n",
     ""),
    (("restore", "state"), 1,
     "",
     "REFUSED: TMP/state-p stands: a restore copies only into a directory that is missing, never over one\n"),
    ("lost",),
    (("backup", "--now", T1), 1,
     "sittings/s203001020304: 0 copied, 3 unchanged, 0 removed\n"
     "state: skipped: the source TMP/state-p is missing or not a directory: it is lost; restore it "
     "(tools/persist.py restore)\n",
     "FAILED: 1 source(s) skipped; no time written\n"),
    (("restore", "state", "--now", T2), 0,
     "restored TMP/state-p from the copy of 2030-01-02T03:00:00Z: 6 file(s), 0 link(s) or special file(s) "
     "not copied\n"
     "not yet reconciled: what the page's session record gained after that copy is taken back with "
     "tools/inhand.py reconcile TMP/state-p <the stored ordo/session>, before the list is exported\n"
     "board not yet reconciled: a job done after that copy reads as not done; tools/board.py reconcile "
     "--by <the sitting's id> supersedes every job not done or failed, and add, claim, init and import "
     "refuse until then\n",
     ""),
    (("restored", "state"), 1,
     "",
     "REFUSED: the marks of a restore at 2030-01-02T05:00:00Z stand in TMP/state-p and RESTORED records "
     "it: the run finished; reconcile first (tools/inhand.py reconcile, tools/board.py reconcile)\n"),
    (("restored", "scratch"), 0,
     "written: TMP/home/.claude/jobs/j1/tmp/s/RESTORED\n"
     "marked restored at NOW, no copy time recorded, nothing copied\n",
     ""),
    (("backup", "--now", T3), 0,
     "state: 4 copied, 6 unchanged, 0 removed\n"
     "sittings/s203001020304: 1 copied, 3 unchanged, 0 removed\n",
     ""),
)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="persist-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home", ".claude", "principal")
        self.env = {k: v for k, v in os.environ.items() if k not in WORDS}
        self.env.update(HOME=os.path.join(self.tmp, "home"), PRINCIPAL_HOME=self.home)
        self.dest = os.path.join(self.tmp, "backup", "here")
        self.cwd, self.state, self.key, self.copy = {}, {}, {}, {}
        core.init(self.home)
        for name in "pq":
            self.cwd[name] = os.path.join(self.tmp, name)
            self.write(os.path.join(self.cwd[name], ".principal", "notebook.json"),
                       json.dumps({"artifact": "made-up-" + name}))
            self.key[name] = state.project_key(self.cwd[name])
            self.state[name] = os.path.join(self.tmp, "state-" + name)
            self.copy[name] = os.path.join(self.dest, state.project_name(self.cwd[name]), "state")
            os.makedirs(self.state[name], mode=0o700)
            state.mark(self.state[name], state.STATE_KIND)
            for f in CLASSES.values():
                self.write(os.path.join(self.state[name], f), "%s of %s\n" % (f, name))
            self.write(os.path.join(self.state[name], "lines", "a.json"), "{}\n")
        self.scratch = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        os.makedirs(self.scratch, mode=0o700)
        state.mark(self.scratch, state.SITTING_KIND)
        self.write(os.path.join(self.scratch, "speaker", "progress.json"), "the progress\n")
        self.write(os.path.join(self.scratch, "a.md"), "x\n")
        core.merge_state({"projects": {self.key[n]: self.state[n] for n in "pq"},
                          "sittings": {self.key["p"]: {"id": SITTING, "scratch": self.scratch}}}, self.home)
        os.chmod(os.path.join(self.home, "state.json"), 0o600)
        self.write(os.path.join(self.home, "persist.json"), json.dumps({"destination": self.dest}))
        self.at("files")

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def at(self, word, **carried):
        record.set_made_up(self.home, word, carried=dict({"launches": ["*"], "progress": ["*"]}, **carried))

    def carried(self, name="p"):
        """The record is the store, every class of `name` carried; q's board as well, its other files left."""
        self.at("store", board=[self.key["p"], self.key["q"]], inhand=[self.key[name]], reach=[self.key[name]],
                smoke=[self.key[name]])

    def flip(self, name="p", classes=tuple(CLASSES)):
        """The files the flip moves, moved as it moves them."""
        for cls in classes:
            path = os.path.join(self.state[name], CLASSES[cls])
            os.rename(path, "%s.aside-%s" % (path, STAMP))

    def tool(self, *args, project="p", code=0):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "persist.py"), *args], cwd=self.cwd[project],
                              env=self.env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, code, (args, done.stdout, done.stderr))
        return done

    def tree(self, top=None):
        """Every file under `top`, by its path: its bytes."""
        out = {}
        for d, _, names in os.walk(top or self.tmp):
            for n in names:
                if not n.startswith("principal.db"):
                    with open(os.path.join(d, n), "rb") as fh:
                        out[os.path.relpath(os.path.join(d, n), top or self.tmp)] = fh.read()
        return out

    def read(self, *parts):
        with open(os.path.join(*parts)) as fh:
            return fh.read()


class AtFilesTest(Base):
    maxDiff = None

    def test_the_run_reads_as_before(self):
        got = []
        for step in GOLDEN:
            if step == ("lost",):
                shutil.rmtree(self.state["p"])
                got.append(step)
                continue
            done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "persist.py"), *step[0]],
                                  cwd=self.cwd["p"], env=self.env, capture_output=True, text=True, timeout=60)
            said, err = (re.sub(r"\b202\d-[\dT:-]+Z", "NOW", x.replace(self.tmp, "TMP"))
                         for x in (done.stdout, done.stderr))
            got.append((step[0], done.returncode, said, err))
        self.assertEqual(got, list(GOLDEN))
        self.assertEqual(sorted(self.tree(self.state["p"])), sorted(
            [".principal-dir", "BOARD-RESTORED", "LAST-BACKUP", "RESTORED", "UNRECONCILED", "lines/a.json",
             *CLASSES.values()]))
        for f in CLASSES.values():
            self.assertEqual(self.read(self.state["p"], f), "%s of p\n" % f)


class AtStoreTest(Base):
    def test_a_file_set_aside_is_mirrored(self):
        self.tool("backup", "--now", T0)
        self.flip()
        self.carried()
        said = self.tool("backup", "--now", T1).stdout
        self.assertIn("state: ", said)
        held = self.tree(self.copy["p"])
        for f in CLASSES.values():
            self.assertEqual(held["%s.aside-%s" % (f, STAMP)], b"%s of p\n" % f.encode())
            self.assertNotIn(f, held)

    def test_files_set_aside_and_back_are_no_loss(self):
        shutil.rmtree(os.path.join(self.state["p"], "lines"))       # four of the copy's few files go by the flip
        self.tool("backup", "--now", T0)
        self.flip()
        self.assertIsNone(persist.too_many_removed(self.state["p"], self.copy["p"]))
        self.carried()
        self.tool("backup", "--now", T1)
        for f in CLASSES.values():                                  # the way back
            path = os.path.join(self.state["p"], f)
            os.rename("%s.aside-%s" % (path, STAMP), path)
        self.assertIsNone(persist.too_many_removed(self.state["p"], self.copy["p"]))
        self.at("files")
        self.tool("backup", "--now", T2)
        self.assertIn(board.FILE, self.tree(self.copy["p"]))
        for f in CLASSES.values():                                  # a loss is still one
            os.remove(os.path.join(self.state["p"], f))
        self.assertIsNotNone(persist.too_many_removed(self.state["p"], self.copy["p"]))

    def test_a_set_aside_file_gone_with_its_own_copy_s_base_is_a_loss(self):
        src, copy = os.path.join(self.tmp, "src"), os.path.join(self.tmp, "copy")
        for n in range(4):
            self.write(os.path.join(src, "f%d" % n), "x")
            self.write(os.path.join(copy, "f%d" % n), "x")
            for m in range(2):
                self.write(os.path.join(copy, "f%d.aside-%d" % (n, m)), "y")
        self.assertIsNotNone(persist.too_many_removed(src, copy))

    def test_restore_of_what_the_store_keeps_is_refused(self):
        for flipped in (False, True):                               # a copy made before the flip, and one after
            with self.subTest(flipped=flipped):
                if flipped:
                    self.flip()
                self.tool("backup", "--now", T0)
                self.carried()
                kept = os.path.join(self.tmp, "moved")
                os.rename(self.state["p"], kept)
                before = self.tree()
                done = self.tool("restore", "state", "--now", T1, code=1)
                self.assertIn("REFUSED: the record is the store: its rows (board, inhand, reach, smoke) stand in the "
                              "store: make the directory again, empty, mode 0700", done.stderr)
                self.assertNotIn("restore`", done.stderr)              # D4: it no longer points on in a circle
                self.assertEqual(done.stdout, "")
                self.assertEqual(self.tree(), before)
                self.assertFalse(os.path.lexists(self.state["p"]))
                self.assertFalse(os.path.lexists(persist.restoring(self.state["p"])))
                os.rename(kept, self.state["p"])
                self.at("files")

    def test_what_is_said_of_a_directory_lost(self):
        """D4: of a project in both, the copy first for what was left on files; of one on files, the copy."""
        self.carried()
        with mock.patch.dict(os.environ, self.env, clear=True):
            both, one = state.lost(self.state["q"]), state.lost(self.state["p"])
        self.at("files")
        with mock.patch.dict(os.environ, self.env, clear=True):
            files = state.lost(self.state["q"])
        self.assertIn("its rows (board) stand in the store: make the directory again", both)
        self.assertIn("first, for what was left on files (inhand, reach, smoke), tools/persist.py restore state", both)
        self.assertIn("then run tools/persist.py remade state", one)
        self.assertNotIn("restore", one)
        self.assertIn("restore it (tools/persist.py restore)", files)

    def test_a_project_left_on_files_is_restored_as_before(self):
        self.tool("backup", "--now", T0, project="q")
        shutil.rmtree(self.state["q"])
        self.at("store", board=[self.key["p"]], inhand=[self.key["p"]], reach=[self.key["p"]], smoke=[self.key["p"]])
        said = self.tool("restore", "state", "--now", T1, project="q").stdout
        self.assertIn("not yet reconciled", said)
        self.assertIn("board not yet reconciled", said)
        self.assertNotIn("set aside", said)
        for f in (*CLASSES.values(), board.RESTORED, inhand.UNRECONCILED):
            self.assertTrue(os.path.isfile(os.path.join(self.state["q"], f)), f)

    def test_of_a_project_in_both_only_what_is_a_file_comes_back_in_its_place(self):
        self.tool("backup", "--now", T0, project="q")
        shutil.rmtree(self.state["q"])
        self.carried()                                              # q: its board in the store, the rest on files
        said = self.tool("restore", "state", "--now", T1, project="q").stdout
        there = "%s.aside-restore-20300102T040000Z" % board.FILE
        self.assertIn("set aside, the store holding it: %s\n" % there, said)
        self.assertNotIn("board not yet reconciled", said)
        self.assertIn("tools/inhand.py reconcile", said)
        got = self.tree(self.state["q"])
        self.assertEqual(got[there], b"board.json of q\n")
        self.assertEqual(got[inhand.NAME], b"inhand.json of q\n")
        self.assertIn(inhand.UNRECONCILED, got)
        for name in (board.FILE, board.RESTORED):
            self.assertNotIn(name, got)

    def test_a_file_set_aside_is_never_put_over_a_live_one(self):
        self.flip("q", ("board",))
        self.tool("backup", "--now", T0, project="q")
        shutil.rmtree(self.state["q"])
        self.carried()
        self.tool("restore", "state", "--now", T1, project="q")
        got = self.tree(self.state["q"])
        self.assertIn("%s.aside-%s" % (board.FILE, STAMP), got)
        self.assertNotIn(board.FILE, got)

    def test_a_scratch_comes_back_with_its_progress_set_aside(self):
        self.tool("backup", "--now", T0)
        shutil.rmtree(self.scratch)
        self.carried()
        said = self.tool("restore", "scratch", "--now", T1).stdout
        there = os.path.join("speaker", "progress.json.aside-restore-20300102T040000Z")
        self.assertIn(there, said)
        got = self.tree(self.scratch)
        self.assertEqual((got[there], got["a.md"]), (b"the progress\n", b"x\n"))
        self.assertNotIn(os.path.join("speaker", "progress.json"), got)

    def test_restored_marks_only_what_is_a_file(self):
        self.carried()
        before = self.tree()
        done = self.tool("restored", "state", code=1)
        self.assertIn("REFUSED: the record is the store: the board and the list are not files", done.stderr)
        self.assertIn("run tools/persist.py remade state", done.stderr)
        self.assertNotIn("principal restore", done.stderr)
        self.assertEqual(self.tree(), before)
        said = self.tool("restored", "state", project="q").stdout
        self.assertNotIn(board.RESTORED, said)
        self.assertNotIn("board not yet", said)
        self.assertIn(inhand.UNRECONCILED, said)
        self.assertTrue(os.path.isfile(os.path.join(self.state["q"], inhand.UNRECONCILED)))
        self.assertFalse(os.path.lexists(os.path.join(self.state["q"], board.RESTORED)))

    def test_a_fault_stops_every_mode_with_two(self):
        self.tool("backup", "--now", T0)
        self.carried()
        for fault in (lambda: core.merge_state({"record": "files"}, self.home),
                      lambda: os.rename(paths.db(self.home), paths.db(self.home) + ".gone")):
            fault()
            before = self.tree()
            for args in (("backup",), ("restore", "state"), ("restore", "scratch"), ("restored", "state"),
                         ("restored", "scratch"), ("remade", "state"), ("restore", "config", "--destination", self.dest)):
                done = self.tool(*args, code=2)
                self.assertEqual((done.stdout, done.stderr[:13]), ("", "RECORD-FAULT "), args)
            self.assertEqual(self.tree(), before)

    def again(self, project="p", mode=0o700):
        """`$STATE` lost, and made again by hand as the words say."""
        shutil.rmtree(self.state[project])
        os.mkdir(self.state[project], mode)

    def lost_at_store(self):
        """A copy made at `store`; `$STATE` lost and made again: the copy's files, with their times."""
        self.flip()
        self.carried()
        self.write(os.path.join(self.tmp, "list.json"), json.dumps(inhand.empty()))
        inhand_rows.import_file(store_testkit.actor("sitting"), self.key["p"], os.path.join(self.tmp, "list.json"), self.home)
        self.tool("backup", "--now", T0)
        self.again()
        return self.held(self.copy["p"])

    def held(self, top):
        return self.tree(top), {f: os.stat(os.path.join(top, f)).st_mtime_ns for f in self.tree(top)}

    def asides(self, name="p"):
        base = os.path.dirname(self.copy[name])
        return [os.path.join(base, n) for n in sorted(os.listdir(base)) if n.startswith("state.aside-")]

    def refused(self, words, *args, project="p"):
        """`remade state` refused in `words`, nothing written or moved."""
        before, dirs = self.tree(), self.asides(project)
        done = self.tool("remade", "state", *args, project=project, code=1)
        self.assertEqual(done.stdout, "")
        self.assertTrue(done.stderr.startswith("REFUSED: "), done.stderr)
        self.assertIn(words, done.stderr)
        self.assertEqual((self.tree(), self.asides(project)), (before, dirs))
        return done.stderr

    def continuity(self, now=T1):
        return subprocess.run([sys.executable, "-B", os.path.join(HERE, "continuity.py"), "check", "--state",
                               self.state["p"], "--now", now], cwd=self.cwd["p"], env=self.env, capture_output=True,
                              text=True, timeout=60).stdout

    def test_remade_sets_the_old_copy_aside_and_begins_it_anew(self):
        old = self.lost_at_store()
        self.assertIn("FAULT", self.continuity())
        said = self.tool("remade", "state", "--now", T1).stdout
        aside = self.copy["p"] + ".aside-20300102T040000Z"
        self.assertIn("set aside, whole and never removed: %s, %d file(s)\n" % (aside, len(old[0])), said)
        self.assertEqual(self.held(aside), old)                      # byte for byte, and its times
        self.assertEqual((self.read(aside + ".at"), self.read(self.copy["p"] + ".at")), (T0 + "\n", T1 + "\n"))
        self.assertEqual(sorted(self.tree(self.state["p"])), [state.MARKER, "LAST-BACKUP"])
        self.assertEqual(state.identity(self.copy["p"]), state.identity(self.state["p"]))
        self.assertNotIn("FAULT", self.continuity())
        self.tool("backup", "--now", T2)
        self.assertEqual(self.held(aside), old)
        self.refused("holds more than its marker (LAST-BACKUP)")     # a second one
        shutil.rmtree(self.copy["p"])                                # and it can be put back
        os.rename(aside, self.copy["p"])
        self.assertEqual(self.held(self.copy["p"]), old)

    def test_remade_twice_at_one_time_keeps_both_old_copies(self):
        old = self.lost_at_store()
        self.tool("remade", "state", "--now", T1)
        self.again()
        self.tool("remade", "state", "--now", T1)
        aside = self.copy["p"] + ".aside-20300102T040000Z"
        self.tool("backup", "--now", T2)
        self.again()
        self.tool("remade", "state", "--now", T1)
        self.assertEqual(self.held(aside), old)
        self.assertEqual(list(self.tree(aside + "-2")), [state.MARKER])   # one with its marker alone is kept too
        self.assertIn("LAST-BACKUP", self.tree(aside + "-3"))
        self.assertEqual(self.read(aside + "-3.at"), T2 + "\n")

    def test_remade_cut_off_is_completed_and_loses_nothing(self):
        for step in ("mirror", "stamp"):
            with self.subTest(step=step):
                old = self.lost_at_store()
                with mock.patch.dict(os.environ, self.env, clear=True), \
                        mock.patch.object(persist, step, side_effect=KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        persist.remade({"destination": self.dest}, os.path.basename(os.path.dirname(self.copy["p"])),
                                       self.state["p"], T1)
                (aside,) = [p for p in self.asides() if not p.endswith(".at")]
                self.assertEqual(self.held(aside), old)
                self.assertIn("completed", self.tool("remade", "state", "--now", T2).stdout)
                self.assertEqual(len(self.asides()), 2)              # the copy and its time, no other
                self.assertEqual((self.held(aside), self.read(aside + ".at")), (old, T0 + "\n"))
                self.tool("backup", "--now", T3)
                self.doCleanups()
                self.setUp()

    def cut(self, at, now=T1, **patch):
        """`remade` in this process, stopped where `patch` says."""
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(at, **patch):
            return persist.remade({"destination": self.dest}, os.path.basename(os.path.dirname(self.copy["p"])),
                                  self.state["p"], now)

    def test_one_remade_at_a_time(self):
        """N3: a second run while the first is between its rename and its end sets nothing aside."""
        old = self.lost_at_store()
        mirror, said = persist.mirror, []

        def second(src, dst):
            said.append(self.refused("another run of remade state is under way", "--now", T2))
            return mirror(src, dst)
        self.cut(persist, attribute="mirror", side_effect=second)
        self.assertEqual(len(said), 1)
        aside = self.copy["p"] + ".aside-20300102T040000Z"
        self.assertEqual(self.asides(), [aside, aside + ".at"])
        self.assertEqual(self.held(aside), old)
        self.assertEqual(sorted(self.tree(self.state["p"])), [state.MARKER, "LAST-BACKUP"])   # no lock file in it

    def test_the_time_a_cut_run_left_goes_with_the_copy(self):
        """N3: cut before its rename, once and again: the time it left is the next run's, and none stands alone."""
        old, rename = self.lost_at_store(), os.rename

        def stop(src, dst):
            if src == self.copy["p"]:
                raise KeyboardInterrupt
            return rename(src, dst)
        for now in (T1, T2):
            with self.assertRaises(KeyboardInterrupt):
                self.cut(persist.os, now, attribute="rename", side_effect=stop)
            self.assertEqual(len(self.asides()), 1)
            self.assertEqual(self.held(self.copy["p"]), old)
        self.tool("remade", "state", "--now", T2)                    # at the cut run's own time: its name, no second one
        aside = self.copy["p"] + ".aside-20300102T050000Z"
        self.assertEqual(self.asides(), [aside, aside + ".at"])
        self.assertEqual((self.held(aside), self.read(aside + ".at")), (old, T0 + "\n"))

    def test_a_time_that_is_not_the_copy_s_is_left(self):
        self.lost_at_store()
        other = self.copy["p"] + ".aside-20290101T000000Z.at"
        self.write(other, "2029-01-01T00:00:00Z\n")
        self.tool("remade", "state", "--now", T1)
        aside = self.copy["p"] + ".aside-20300102T040000Z"
        self.assertEqual(self.asides(), [other, aside, aside + ".at"])
        self.assertEqual((self.read(other), self.read(aside + ".at")), ("2029-01-01T00:00:00Z\n", T0 + "\n"))

    def test_an_older_aside_is_not_called_a_run_cut_off(self):
        """N3: the copy a finished run made is gone, its time with it or not."""
        for timed in (True, False):
            with self.subTest(timed=timed):
                old = self.lost_at_store()
                self.tool("remade", "state", "--now", T1)
                shutil.rmtree(self.copy["p"])
                if not timed:
                    os.remove(self.copy["p"] + ".at")
                self.again()
                said = self.tool("remade", "state", "--now", T2).stdout
                aside = self.copy["p"] + ".aside-20300102T040000Z"
                self.assertIn("no copy stands; an older aside does, and is left as it is: %s, %d file(s)\n"
                              % (aside, len(old[0])), said)
                self.assertNotIn("completed", said)
                self.assertEqual((self.asides(), self.held(aside)), ([aside, aside + ".at"], old))
                self.assertEqual(list(self.tree(self.copy["p"])), [state.MARKER])
                self.doCleanups()
                self.setUp()

    def test_remade_is_refused_in_every_other_case(self):
        self.tool("backup", "--now", T0)
        self.again()
        self.refused("the store holds no file of %s as rows" % self.state["p"])            # at `files`
        self.carried()
        os.chmod(self.state["p"], 0o755)
        self.refused("is not private to this account")
        os.chmod(self.state["p"], 0o700)
        self.write(os.path.join(self.state["p"], "x"), "a new one\n")
        self.refused("holds more than its marker (x)")
        os.remove(os.path.join(self.state["p"], "x"))
        os.mkdir(persist.restoring(self.state["p"]))
        self.refused("move %s aside" % persist.restoring(self.state["p"]))
        os.rmdir(persist.restoring(self.state["p"]))
        self.write(os.path.join(self.state["p"], state.MARKER), "another word\n")
        self.refused("is no marker of a state directory")
        os.remove(os.path.join(self.state["p"], state.MARKER))
        config = os.path.join(self.tmp, "other.json")
        self.write(config, json.dumps({"destination": self.dest, "require_mount": self.tmp}))
        self.refused("is not mounted", "--config", config)
        self.write(config, json.dumps({"destination": os.path.join(self.tmp, "none")}))
        self.refused("no copy stands", "--config", config)
        self.refused("tools/state.py set %s" % self.state["p"], "--config", config + ".gone")
        os.rmdir(self.state["p"])
        self.assertIn("make the directory again", self.refused("is recorded and is gone"))

    def test_remade_is_refused_where_a_file_was_left_on_files(self):
        self.tool("backup", "--now", T0, project="q")
        self.again("q")
        self.carried()                                               # q: its board in the store, the rest on files
        self.refused("holds what was left on files (inhand.json, reach-readings.json, smoke.json)", project="q")
        os.rmdir(self.state["q"])                                    # the way the refusal names
        self.tool("restore", "state", "--now", T1, project="q")
        self.assertEqual(self.read(self.state["q"], inhand.NAME), "inhand.json of q\n")

    def test_remade_is_refused_where_the_state_is_served(self):
        self.lost_at_store()
        core.merge_state({"served_root": os.path.join(self.tmp, "served")}, self.home)
        there = os.path.join(self.tmp, "served", "state", "p")
        os.makedirs(there, mode=0o700)
        for d in (os.path.join(self.tmp, "served"), os.path.dirname(there)):
            os.chmod(d, 0o700)
        core.merge_state({"projects": {self.key["p"]: there, self.key["q"]: self.state["q"]}}, self.home)
        self.refused("is served from ")
        self.refused("tools/state.py set %s marks" % there)
        self.tool("backup", "--now", T1)

    def test_each_word_of_a_directory_made_again_names_remade(self):
        """T5: at `store` no tool sends on to a restore, nor in a circle."""
        name = "tools/persist.py remade state"
        self.lost_at_store()

        def said():
            out = self.tool("backup", "--now", T1, code=1).stdout
            line = next(x for x in out.splitlines() if x.startswith("state: skipped"))
            self.assertIn(name, line)
            self.assertNotIn("persist.py restore", line)
            fault = next(x for x in self.continuity().splitlines() if x.startswith("FAULT"))
            self.assertIn(name, fault)
            self.assertNotIn("persist.py restore", fault)
            return line, fault
        line, fault = said()
        self.assertIn("carries no marker", line)
        self.assertIn("carries no marker", fault)
        state.mark(self.state["p"], state.STATE_KIND)
        line, fault = said()
        self.assertIn("is empty", line)
        self.assertIn("no LAST-BACKUP", fault)
        self.write(os.path.join(self.state["p"], "x"), "x\n")
        self.assertIn("their markers differ", said()[0])
        shutil.rmtree(self.state["p"])
        line, fault = said()
        self.assertIn("missing", line)
        self.assertIn("is lost: its rows", fault)
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "state.py"), "set", self.state["p"]],
                              cwd=self.cwd["p"], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertIn(name, done.stderr)
        self.assertNotIn("restore", done.stderr)
        os.mkdir(persist.restoring(self.state["p"]))
        self.assertIn("move %s aside" % persist.restoring(self.state["p"]),
                      self.tool("backup", "--now", T1, code=1).stdout)


if __name__ == "__main__":
    unittest.main()
