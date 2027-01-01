"""The nightly backup, looked at: what its unit shows and what is said of it. `systemctl` is a stub, alone on PATH, so
that no real unit is ever reached; the homes are temporary."""

import io
import json
import os
import re
import shutil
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
from store import core

STUB = """#!%s -IS
import json, os, re, sys, time
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "calls"), "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
with open(os.path.join(here, "show")) as fh:
    said = json.load(fh)
asked = [w.partition("=")[2] for w in sys.argv if w.startswith("--property=")]      # and it prints no other
out = "".join(x for x in said["out"].splitlines(True) if x.partition("=")[0] in asked)
if "--timestamp=unix" not in sys.argv:                                              # as systemd does: a time in words
    out = re.sub("@([0-9]+)", lambda m: time.strftime("%%a %%Y-%%m-%%d %%H:%%M:%%S UTC", time.gmtime(int(m[1]))), out)
sys.stdout.write(out)
sys.exit(said["code"])
""" % sys.executable
HOUR = 3600
UNIT = "made-up-nightly.service"
TIME = r"at \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"


def stub_dir(test, out="", code=0) -> str:
    """A directory with a `systemctl` that prints `out`, and nothing else."""
    d = tempfile.mkdtemp(prefix="offsite-")
    test.addCleanup(shutil.rmtree, d, True)
    with open(os.path.join(d, "systemctl"), "w") as fh:
        fh.write(STUB)
    os.chmod(fh.name, 0o755)
    show(d, out, code)
    return d


def show(d, out="", code=0):
    with open(os.path.join(d, "show"), "w") as fh:
        json.dump({"out": out, "code": code}, fh)


def unit_shows(began=None, ended=None, **over) -> str:
    """As `systemctl show --timestamp=unix` prints a oneshot unit; `began` and `ended` in hours ago."""
    got = {"LoadState": "loaded", "ActiveState": "inactive", "Job": "", "Result": "success", "ExecMainStatus": "0"}
    for name, ago in (("InactiveExitTimestamp", began), ("InactiveEnterTimestamp", ended)):
        got[name] = "" if ago is None else "@%d" % (time.time() - ago * HOUR)
    got.update(over)
    return "".join("%s=%s\n" % kv for kv in got.items())


GOOD = dict(began=9, ended=6)


class Base(unittest.TestCase):
    def setUp(self):
        self.home = kit.home(self)
        kit.seed(self.home)
        self.bin = stub_dir(self, unit_shows(**GOOD))
        patch = mock.patch.dict(os.environ, {"PATH": self.bin, offsite.UNIT_ENV: UNIT})
        patch.start()
        self.addCleanup(patch.stop)

    def shows(self, *args, **kw):
        show(self.bin, unit_shows(*args, **kw))

    def calls(self):
        try:
            with open(os.path.join(self.bin, "calls")) as fh:
                return [json.loads(line) for line in fh]
        except FileNotFoundError:
            return []

    def run_tool(self, mode, code=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            got = tool.main([mode])
        said = out.getvalue() + err.getvalue()
        if code is not None:
            self.assertEqual(got, code, said)
        self.assertEqual(len(said.splitlines()), 1)
        return said.strip()


class LookTest(Base):
    def test_a_run_that_ended_well(self):
        self.assertRegex(self.run_tool("check", 0), "^the nightly backup's last run ended well %s; this close's copy goes "
                                                    "with the next run$" % TIME)
        self.assertRegex(self.run_tool("last", 0), "ended well %s; the store's copies made before it began, %s, went with "
                                                   "it$" % (TIME, TIME))

    def test_the_times_are_the_runs(self):
        show(self.bin, unit_shows(InactiveExitTimestamp="@1000000000", InactiveEnterTimestamp="@1000003600"))
        with mock.patch.object(offsite.time, "time", lambda: 1000003600 + HOUR):
            said = self.run_tool("last", 0)
        self.assertEqual(re.findall(TIME, said), ["at 2001-09-09T02:46:40Z", "at 2001-09-09T01:46:40Z"])

    def test_a_run_that_failed(self):
        for over in ({"ActiveState": "failed", "Result": "exit-code", "ExecMainStatus": "3"},
                     {"ActiveState": "failed", "Result": "exit-code"},          # before its main command
                     {"Result": "timeout"},
                     {"ExecMainStatus": "1"}):                                  # reset by hand since
            self.shows(**GOOD, **over)
            for mode in ("check", "last"):
                said = self.run_tool(mode, 1)
                self.assertRegex(said, "last run failed, %s; " % TIME)
                self.assertNotIn("well", said)

    def test_no_run_for_too_long(self):
        self.shows(38, 35)
        self.run_tool("check", 0)
        self.shows(40, 37)
        self.assertRegex(self.run_tool("check", 1), "has not run for more than 36 hours: its last run ended well " + TIME)
        self.shows(37, 50, ActiveState="activating")                            # it began, and hangs
        self.assertRegex(self.run_tool("check", 1), "has not ended for more than 36 hours: a run began " + TIME)

    def test_a_run_under_way_is_not_read_as_one_that_ended(self):
        self.shows(1, 30, ActiveState="activating")
        for mode in ("check", "last"):
            self.assertIn("is running now", self.run_tool(mode, 3))
        self.shows(**GOOD, Job="1234")                                          # queued behind what it comes after
        self.assertIn("is running now", self.run_tool("check", 3))

    def test_no_run_since_the_machine_started(self):
        for kw in ({}, dict(ended=6), dict(InactiveExitTimestamp="@0", InactiveEnterTimestamp="n/a")):
            self.shows(**kw)
            self.assertIn("no run of the nightly backup is known since this machine started", self.run_tool("check", 1))

    def test_a_unit_that_is_not_installed_is_said_as_that(self):
        self.shows(LoadState="not-found")
        for mode in ("check", "last"):
            self.assertIn("is not installed on this machine", self.run_tool(mode, 1))

    def test_a_unit_that_cannot_be_read(self):
        for out, code in (("", 1), ("", 0), (unit_shows(**GOOD), 1), (unit_shows(**GOOD, ActiveState=""), 0),
                          (unit_shows(9, InactiveEnterTimestamp="Wed 03:03"), 0)):
            show(self.bin, out, code)
            self.assertIn("cannot be read", self.run_tool("check", 1))
        with mock.patch.object(offsite.subprocess, "run", side_effect=offsite.subprocess.TimeoutExpired("made up", 1)):
            self.assertIn("cannot be read", self.run_tool("check", 1))
        os.remove(os.path.join(self.bin, "systemctl"))
        self.assertIn("cannot be read", self.run_tool("check", 1))

    def test_no_close_is_told_that_its_copy_went(self):
        for kw in (GOOD, {}, dict(began=1, ended=30, ActiveState="activating"), dict(GOOD, ActiveState="failed"),
                   dict(LoadState="not-found")):
            self.shows(**kw)
            self.assertNotRegex(self.run_tool("check"), r"saved|\bwent\b")


class ReadOnlyTest(Base):
    def test_one_show_of_the_unit_and_no_other_call(self):
        """It starts nothing, looks once and never waits, whatever the unit shows."""
        for kw in (GOOD, dict(began=1, ActiveState="activating"), dict(GOOD, ActiveState="failed")):
            self.shows(**kw)
            for mode in ("check", "last"):
                with mock.patch.object(offsite, "time", SimpleNamespace(time=time.time)):       # no sleep in it
                    self.run_tool(mode)
        self.assertEqual(len(self.calls()), 6)
        for call in self.calls():
            self.assertEqual((call[0], call[-1]), ("show", UNIT))
            self.assertTrue(all(w.startswith("--") for w in call[1:-1]), call)

    def test_there_is_no_start(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            tool.main(["start"])
        self.assertEqual(self.calls(), [])


class UnitTest(Base):
    def test_a_fault_of_the_system_is_a_refusal(self):
        with mock.patch.object(offsite, "look", side_effect=OSError("made up")):
            self.assertEqual(self.run_tool("check", 1), "REFUSED: made up")

    def test_the_environment_names_another(self):
        self.assertEqual(offsite.unit(), UNIT)
        for unset in ({offsite.UNIT_ENV: ""}, {}):
            with mock.patch.dict(os.environ, unset):
                if not unset:
                    del os.environ[offsite.UNIT_ENV]
                self.assertEqual(offsite.unit(), offsite.UNIT)

    def test_a_name_that_is_an_option_is_refused(self):
        for name in ("--now.service", "x", "a b.service"):
            with mock.patch.dict(os.environ, {offsite.UNIT_ENV: name}):
                self.assertIn("REFUSED: " + offsite.UNIT_ENV, self.run_tool("check", 1))
        self.assertEqual(self.calls(), [])


class RecordTest(Base):
    def test_nothing_is_looked_for_where_the_record_is_not_the_store(self):
        record.set_made_up(self.home, "files")
        self.assertIn("the record is not the store", self.run_tool("check", 4))
        self.assertEqual(self.calls(), [])

    def test_a_record_that_cannot_be_told_stops_every_mode(self):
        core.merge_state({"record": "files"}, self.home)
        for mode in ("check", "last"):
            self.assertIn("RECORD-FAULT", self.run_tool(mode, 2))
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
