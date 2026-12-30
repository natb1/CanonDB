"""The offsite copy at a close: what is asked, and what the job's status proves. The status files are made up and
`systemctl` is a stub, alone on PATH, so that no real unit is ever reached; the homes are temporary."""

import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

import store_testkit as kit
import offsite as tool
from hypo import offsite, record
from store import core, paths

STUB = """#!%s -IS
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
verb = "show" if "show" in sys.argv else "start"
with open(os.path.join(here, "calls"), "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
with open(os.path.join(here, verb)) as fh:
    said = json.load(fh)
sys.stdout.write(said["out"])
sys.stdout.flush()
for src, dst in said["then"]:
    os.replace(src, dst)
sys.exit(said["code"])
""" % sys.executable
IDLE, FAILED = "ActiveState=inactive\nJob=\n", "ActiveState=failed\nJob=\n"
BUSY, QUEUED = "ActiveState=activating\nJob=\n", "ActiveState=inactive\nJob=1234\n"
#: as `systemctl show` prints a unit it does not know (exit 0), and one it does
GONE, LOADED = "LoadState=not-found\n" + IDLE, "LoadState=loaded\n" + IDLE
UNIT = "made-up-close.service"
MIN = 60 * 10 ** 9
#: the clock of a look that must not wait
NO_NAP = SimpleNamespace(monotonic=time.monotonic, time_ns=time.time_ns, sleep=mock.Mock(side_effect=AssertionError("it waits")))


class Base(unittest.TestCase):
    def setUp(self):
        self.home = kit.home(self)
        kit.seed(self.home)
        self.tmp = tempfile.mkdtemp(prefix="offsite-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state, self.status, self.bin = (os.path.join(self.tmp, n) for n in ("state", "status", "bin"))
        for d in (self.state, self.status, self.bin):
            os.mkdir(d, 0o700)
        with open(os.path.join(self.bin, "systemctl"), "w") as fh:
            fh.write(STUB)
        os.chmod(fh.name, 0o755)
        patch = mock.patch.dict(os.environ, {"PATH": self.bin})
        patch.start()
        self.addCleanup(patch.stop)
        self.copies = paths.backup_dir(self.home)
        self.stub("start")
        self.stub("show", IDLE)

    # the stub
    def stub(self, verb, out="", code=0, then=()):
        """What `systemctl <verb>` prints and exits with; `then`: files moved into place once it has answered."""
        with open(os.path.join(self.bin, verb), "w") as fh:
            json.dump({"out": out, "code": code, "then": list(then)}, fh)

    def calls(self, verb="start"):
        try:
            with open(os.path.join(self.bin, "calls")) as fh:
                return [c for c in map(json.loads, fh) if verb in c]
        except FileNotFoundError:
            return []

    # the tool
    def run_tool(self, mode, *args, code=None):
        args = [mode, "--state", self.state, *args]
        if mode != "last":
            args += ["--unit", UNIT]
        if mode != "start":
            args += ["--status-dir", self.status]
        if mode == "check":
            args += ["--every", "0.05"]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            got = tool.main(args)
        if code is not None:
            self.assertEqual(got, code, (out.getvalue(), err.getvalue()))
        self.assertEqual(len((out.getvalue() + err.getvalue()).splitlines()), 1)
        return (out.getvalue() + err.getvalue()).strip()

    def asked(self):
        self.run_tool("start", code=0)
        return int(self.kept()["t0"])

    def kept(self):
        with open(os.path.join(self.state, offsite.KEPT)) as fh:
            return json.load(fh)

    def copy(self, mtime=None):
        """A copy of the store as it stands; (its name, its time)."""
        path = core.backup(self.home)
        if mtime is not None:
            os.utime(path, ns=(mtime, mtime))
        return os.path.basename(path), os.stat(path).st_mtime_ns

    def say(self, finished, started=None, result="ok", copy=None, exit="0", name=offsite.LAST, over=()):
        d = {"started": str(finished - 1 if started is None else started), "finished": str(finished),
             "result": result, "exit": exit,
             "copy": {"name": copy[0], "mtime": str(copy[1])} if copy else None}
        d.update(over)
        path = os.path.join(self.status, name)
        with open(path, "w") as fh:
            json.dump(d, fh)
        return path

    def write_more(self, what):
        kit._attempt(self.home, "import", {"made-up": what}, lambda t: t.put(
            "inbox", {"artifact_id": what}, {"kind": "verdict", "body": "{}"}))


class StartTest(Base):
    def test_the_job_is_started_once_and_not_waited_for(self):
        before = time.time_ns()
        self.assertEqual(self.run_tool("start", code=0), "asked: the offsite copy is started, not yet offsite")
        self.assertEqual(self.calls(), [["--no-ask-password", "start", "--no-block", UNIT]])
        kept = self.kept()
        self.assertIsInstance(kept["t0"], str)
        self.assertTrue(before <= int(kept["t0"]) <= time.time_ns())
        with sqlite3.connect(paths.db(self.home)) as c:
            self.assertEqual((kept["seq"], kept["client"]),
                             c.execute("SELECT seq, client_id FROM txn ORDER BY seq DESC LIMIT 1").fetchone())
        c.close()

    def test_a_refused_start_is_said_and_what_was_asked_is_kept(self):
        self.stub("start", code=4)
        self.assertIn("could not be started (systemctl exit 4)", self.run_tool("start", code=1))
        self.assertIn("t0", self.kept())
        os.remove(os.path.join(self.state, offsite.KEPT))
        os.remove(os.path.join(self.bin, "systemctl"))
        self.assertIn("systemctl is not here", self.run_tool("start", code=1))
        self.assertIn("never went offsite", self.run_tool("last", code=1))

    def test_a_look_after_a_refused_start_waits_for_nothing(self):
        self.stub("start", code=4)
        for show in (IDLE, BUSY):
            self.stub("show", show)
            said = self.run_tool("start", code=1)
            starts = len(self.calls())
            with mock.patch.object(offsite, "time", NO_NAP):
                self.assertEqual(self.run_tool("check", "--wait", "300", code=1), said)
            self.assertEqual(len(self.calls()), starts)                         # nor is it started once more
        self.say(time.time_ns(), copy=self.copy())                              # it went all the same: another start's
        self.assertIn("saved offsite", self.run_tool("check", "--wait", "300", code=0))
        self.stub("start")
        self.asked()                                                            # the next close's start is taken
        self.stub("show", BUSY)
        self.assertIn("still running", self.run_tool("check", code=3))

    def test_a_job_that_is_not_installed_is_said_as_that(self):
        said = "not offsite: the offsite job is not installed on this machine"
        self.asked()
        self.stub("show", GONE)                                                 # taken away after the start
        with mock.patch.object(offsite, "time", NO_NAP):
            self.assertEqual(self.run_tool("check", "--wait", "300", code=1), said)
        t0 = int(self.kept()["t0"])
        self.say(t0 + 1, started=t0 - 1, result="failed", exit="1")             # and none is started once more
        self.run_tool("check", code=1)
        self.assertEqual(len(self.calls()), 1)
        self.stub("start", code=5)
        self.assertEqual(self.run_tool("start", code=1), said)
        self.assertEqual(self.run_tool("check", "--wait", "300", code=1), said)
        self.stub("show", LOADED)
        self.assertEqual(offsite.unit_state(UNIT), "idle")

    def test_nothing_is_started_where_the_record_is_not_the_store(self):
        record.set_made_up(self.home, "files")
        self.assertEqual(self.run_tool("start", code=4), "nothing sent: the record is not the store")
        self.assertEqual((self.calls(), os.listdir(self.state)), ([], []))

    def test_a_record_that_cannot_be_told_stops_every_mode(self):
        self.asked()
        core.merge_state({"record": "files"}, self.home)
        for mode in ("start", "check", "last"):
            self.assertIn("RECORD-FAULT", self.run_tool(mode, code=2))
        self.assertEqual(len(self.calls()), 1)

    def test_a_unit_that_is_an_option_is_refused(self):
        for name in ("--now.service", "x", "a b.service"):
            with self.assertRaises(offsite.Refused):
                offsite.unit_name(name)
        self.assertEqual(offsite.unit_name(offsite.UNIT), offsite.UNIT)


class FreshnessTest(Base):
    def test_saved(self):
        self.asked()
        copy = self.copy()
        self.say(time.time_ns(), copy=copy)
        self.assertRegex(self.run_tool("check", code=0), r"^saved offsite at \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(len(self.calls()), 1)

    def test_an_older_runs_status_says_nothing_of_this_close(self):
        t0 = self.asked()
        self.say(t0 - 1, copy=self.copy(t0))
        self.assertIn("did not run", self.run_tool("check", code=1))
        self.assertEqual(len(self.calls()), 1)

    def test_a_copy_a_nanosecond_too_old_is_not_saved(self):
        """As integers: the two times are one number as floats."""
        t0 = self.asked() // 256 * 256
        offsite.keep(self.state, dict(self.kept(), t0=str(t0)))
        self.assertEqual(float(t0 - 1), float(t0))
        self.say(t0 + 1, copy=self.copy(t0 - 1))
        self.stub("show", BUSY)
        self.assertIn("still running", self.run_tool("check", code=3))
        self.assertEqual(len(self.calls()), 2)

    def test_times_as_numbers_are_no_status(self):
        t0 = self.asked()
        copy = self.copy(t0)
        for over in ({"finished": t0 + MIN}, {"started": 1.5}, {"copy": {"name": copy[0], "mtime": t0}}):
            self.say(t0 + MIN, copy=copy, over=over)
            self.assertIn("status file cannot be read", self.run_tool("check", code=1))

    def test_a_copy_named_outside_the_folder_is_no_status(self):
        t0 = self.asked()
        self.say(t0 + MIN, copy=("../principal.db", t0))
        self.assertIn("status file cannot be read", self.run_tool("check", code=1))

    def test_a_copy_without_the_last_write_is_not_proved(self):
        copy = self.copy()
        self.write_more("the last")
        t0 = self.asked()
        path = os.path.join(self.copies, copy[0])
        os.utime(path, ns=(t0, t0))
        self.say(t0 + 1, copy=(copy[0], t0))
        self.stub("start", then=[(self.say(t0 + MIN, copy=(copy[0], t0), name="next"),
                                  os.path.join(self.status, offsite.LAST))])
        self.assertIn("does not hold the last write", self.run_tool("check", code=1))
        self.assertEqual(len(self.calls()), 2)

    def test_a_file_remade_since_is_not_the_one_that_went(self):
        """It holds the last write; the one that went may not."""
        t0 = self.asked()
        name, _ = self.copy(t0 + 2)
        self.stub("start", then=[(self.say(t0 + MIN, copy=(name, t0 + 1), name="next"),
                                  os.path.join(self.status, offsite.LAST))])
        self.say(t0 + 1, copy=(name, t0 + 1))
        self.assertIn("no longer the one that went", self.run_tool("check", code=1))
        self.assertEqual(len(self.calls()), 2)

    def test_another_stores_copy_is_not_proved(self):
        self.asked()
        name, _ = self.copy()
        kept = dict(self.kept(), store="another")
        st = offsite.Status(0, 1, "ok", "0", name, os.stat(os.path.join(self.copies, name)).st_mtime_ns)
        self.assertEqual(offsite.proof(self.copies, st, self.kept()), "holds")
        self.assertEqual(offsite.proof(self.copies, st, kept), "lacks")

    def test_the_proof_leaves_nothing_beside_the_copies(self):
        """The job refuses a folder with any other name in it, a -wal or -shm of a copy among them."""
        self.asked()
        name, mtime = self.copy()
        with open(os.path.join(self.copies, name), "rb") as fh:
            self.assertEqual(fh.read(20)[18:], b"\x02\x02")                     # a copy in WAL mode, as the store is
        seen = []
        real = os.stat

        def look(path, *a, **kw):
            seen.append(sorted(os.listdir(self.copies)))
            return real(path, *a, **kw)
        real_connect = sqlite3.connect

        class Spy(sqlite3.Connection):
            def close(self_):
                seen.append(sorted(os.listdir(self.copies)))
                super().close()
        with mock.patch.object(offsite.sqlite3, "connect", lambda *a, **kw: real_connect(*a, factory=Spy, **kw)):
            self.assertEqual(offsite.proof(self.copies, offsite.Status(0, 1, "ok", "0", name, mtime), self.kept()),
                             "holds")
        self.assertEqual(seen, [[name]])
        self.assertEqual(os.listdir(self.copies), [name])

    def test_a_copy_changed_while_it_is_read_is_not_the_one_that_went(self):
        self.asked()
        name, mtime = self.copy()
        path, real = os.path.join(self.copies, name), sqlite3.connect

        class Changed(sqlite3.Connection):
            def close(self_):
                super().close()
                os.utime(path, ns=(mtime + 1, mtime + 1))
        with mock.patch.object(offsite.sqlite3, "connect", lambda *a, **kw: real(*a, factory=Changed, **kw)):
            self.assertEqual(offsite.proof(self.copies, offsite.Status(0, 1, "ok", "0", name, mtime), self.kept()),
                             "replaced")

    def test_saved_is_kept_when_todays_copy_is_made_again(self):
        self.asked()
        self.say(time.time_ns(), copy=self.copy())
        first = self.run_tool("check", code=0)
        self.copy()
        self.say(time.time_ns(), result="failed", exit="1")
        self.assertEqual(self.run_tool("check", code=0), first)
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("went offsite at", self.run_tool("last", code=0))


class OutcomeTest(Base):
    def test_a_start_waiting_for_the_stores_copy_is_running(self):
        self.asked()
        for out in (BUSY, QUEUED):
            self.stub("show", out)
            self.assertEqual(self.run_tool("check", code=3), "still running, not yet offsite")
        self.assertEqual(self.calls("show")[0], ["show", "-p", "LoadState", "-p", "ActiveState", "-p", "Job", UNIT])

    def test_a_run_that_ends_between_the_two_looks_is_seen(self):
        """The unit is asked first: the other way round, this run would be said not to have run."""
        self.asked()
        ready = self.say(time.time_ns(), copy=self.copy(), name="next")
        self.stub("show", IDLE, then=[(ready, os.path.join(self.status, offsite.LAST))])
        self.assertIn("saved offsite", self.run_tool("check", code=0))

    def test_waits_for_the_end_and_no_longer_than_told(self):
        self.asked()
        ready = self.say(time.time_ns(), copy=self.copy(), name="next")
        self.stub("show", BUSY)
        self.assertIn("still running", self.run_tool("check", "--wait", "0.2", code=3))
        self.assertGreater(len(self.calls("show")), 1)
        self.stub("show", BUSY, then=[])
        real = time.sleep

        def nap(s):
            if os.path.exists(ready):
                os.replace(ready, os.path.join(self.status, offsite.LAST))
            real(s)
        with mock.patch.object(offsite.time, "sleep", nap):
            self.assertIn("saved offsite", self.run_tool("check", "--wait", "20", code=0))

    def test_an_older_run_that_failed_after_the_close_is_followed_by_one_more_start(self):
        t0 = self.asked()
        self.say(t0 + 1, started=t0 - 1, result="failed", exit="1")
        self.stub("show", BUSY)
        self.assertIn("still running", self.run_tool("check", code=3))
        self.assertEqual(len(self.calls()), 2)
        self.assertIn("still running", self.run_tool("check", code=3))          # the old status is not the new run's
        self.assertEqual(len(self.calls()), 2)
        self.say(time.time_ns(), copy=self.copy())
        self.assertIn("saved offsite", self.run_tool("check", code=0))

    def test_the_one_more_start_is_made_once(self):
        t0 = self.asked()
        old = self.copy(t0 - 1)
        self.say(t0 + 1, copy=old)
        self.stub("start", then=[(self.say(t0 + MIN, copy=old, name="next"),
                                  os.path.join(self.status, offsite.LAST))])
        for _ in range(3):
            self.assertIn("the store's copy failed; older copies are offsite", self.run_tool("check", code=1))
        self.assertEqual(len(self.calls()), 2)

    def test_one_more_start_refused(self):
        t0 = self.asked()
        self.say(t0 + 1, copy=self.copy(t0 - 1))
        self.stub("start", code=1)
        self.assertIn("could not be started once more", self.run_tool("check", code=1))
        self.assertIn("did not run", self.run_tool("check", code=1))
        self.assertEqual(len(self.calls()), 2)

    def test_failures(self):
        t0 = self.asked()
        for show, code, exit_, words in (
                (BUSY, "1", 3, "tries again by itself"), (FAILED, "1", 1, "gave up"),
                (BUSY, "20", 1, "not a dated copy"), (FAILED, "21", 1, "over the job's size limit"),
                (FAILED, "3", 1, "could not be read")):
            self.stub("show", show)
            self.say(t0 + MIN, started=t0, result="failed", exit=code)
            self.assertIn(words, self.run_tool("check", code=exit_))
        self.assertEqual(len(self.calls()), 1)

    def test_no_folder_of_copies(self):
        t0 = self.asked()
        self.say(t0 + MIN, started=t0, result="skipped", exit="1")
        self.assertIn("no folder of copies", self.run_tool("check", code=4))

    def test_the_jobs_state_cannot_be_read(self):
        t0 = self.asked()
        self.stub("show", code=1)
        self.assertIn("state cannot be read", self.run_tool("check", code=1))
        self.say(t0 + MIN, started=t0, result="failed", exit="1")
        self.assertIn("whether it is tried again cannot be read", self.run_tool("check", code=1))

    def test_nothing_was_asked(self):
        for mode in ("check", "last"):
            self.assertIn("no close here has asked", self.run_tool(mode, code=4))

    def test_what_was_asked_cannot_be_read(self):
        with open(os.path.join(self.state, offsite.KEPT), "w") as fh:
            fh.write('{"t0": 5}')
        for mode in ("check", "last"):
            self.assertIn("REFUSED: what the last close asked", self.run_tool(mode, code=1))


class LastTest(Base):
    def last(self, code):
        before = self.kept()
        said = self.run_tool("last", code=code)
        self.assertEqual((self.kept(), len(self.calls()), self.calls("show")), (before, 1, []))
        return said

    def test_never(self):
        t0 = self.asked()
        self.assertIn("never went offsite", self.last(1))
        self.say(t0 - 1, copy=self.copy(t0), name=offsite.LAST_OK)
        self.assertIn("never went offsite", self.last(1))
        self.say(t0 + MIN, copy=self.copy(t0 - 1), name=offsite.LAST_OK)
        self.assertIn("never went offsite", self.last(1))

    def test_a_copy_that_lacks_the_last_write_never_went(self):
        name, _ = self.copy()
        self.write_more("the last")
        t0 = self.asked()
        os.utime(os.path.join(self.copies, name), ns=(t0, t0))
        self.say(t0 + MIN, copy=(name, t0), name=offsite.LAST_OK)
        self.assertIn("never went offsite", self.last(1))

    def test_a_later_try_took_it(self):
        t0 = self.asked()
        self.say(t0 + MIN, result="failed", exit="1")
        self.say(t0 + 1, copy=self.copy(), name=offsite.LAST_OK)
        said = self.last(0)
        self.assertIn("went offsite at", said)
        self.assertNotIn("by the times alone", said)

    def test_the_copy_that_went_is_gone(self):
        t0 = self.asked()
        self.say(t0 + MIN, copy=("principal-2030-01-02.db", t0 + 1), name=offsite.LAST_OK)
        self.assertIn("by the times alone", self.last(0))

    def test_a_run_begun_before_the_close_is_not_passed_by_the_times(self):
        """T1: the nightly was under way at the close: it read the store before the last write and ended after it; the
        one more start remade the day's copy and could not send it."""
        name, _ = self.copy()
        self.write_more("the last")
        t0 = self.asked()
        path = os.path.join(self.copies, name)
        os.utime(path, ns=(t0 + 1, t0 + 1))
        self.say(t0 + 2, started=t0 - MIN, copy=(name, t0 + 1), name=offsite.LAST_OK)
        self.assertIn("never went offsite", self.last(1))                       # it can be looked into: it lacks it
        os.utime(path, ns=(t0 + MIN, t0 + MIN))
        said = self.last(1)
        self.assertIn("not known to be offsite: the copy that went cannot be looked into here, and its run began before "
                      "the close", said)
        self.assertNotIn("went offsite", said)
        self.say(t0 + 2, started=t0, copy=(name, t0 + 1), name=offsite.LAST_OK)
        self.assertIn("by the times alone", self.last(0))

    def test_a_run_begun_before_the_close_whose_copy_holds_the_last_write_went(self):
        t0 = self.asked()
        self.say(t0 + MIN, started=t0 - 1, copy=self.copy(), name=offsite.LAST_OK)
        self.assertNotIn("by the times", self.last(0))


if __name__ == "__main__":
    unittest.main()
