"""`switch check`, `freeze`, `unfreeze`, `machine`, `keys` (store/switch.py). Made-up data, temporary homes, made-up transcripts.

Run: cd tools && python3 -m unittest test_store_switch"""

import contextlib
import datetime
import hashlib
import io
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
import test_docs_gate as gated  # noqa: E402
from hypo import record  # noqa: E402
from store import cli, core, discard, journal, paths, switch  # noqa: E402
from store.roles import Refused, StoreFail, Usage  # noqa: E402

USER = kit.actor("principal", "terminal")
ME = kit.actor("sitting", "sess-now")
DOC, OTHER, LINK = gated.DOC, gated.OTHER, gated.LINK
CODE = "ab" * 8
RUN = ("import sys; sys.path.insert(0, %r)\n"
       "import store_testkit as kit\nfrom store import switch\n"
       "getattr(switch, sys.argv[1])(kit.actor('sitting', 'sess-now'))\n" % HERE)


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        record.set_made_up(self.h, "files")
        self.top = os.path.dirname(self.h)
        self.p = os.path.join(self.top, "project")
        self.key = os.path.join(self.p, ".principal", "notebook.json")
        os.makedirs(os.path.dirname(self.key))
        self.named = {"zeta": 1, "artifact": LINK + DOC, "project": "made-up é"}
        self.write(self.named)
        os.chmod(self.key, 0o644)
        self.conf = os.path.join(self.top, "conf")
        for k, v in (("CLAUDE_CONFIG_DIR", self.conf), ("CLAUDE_PROJECT_DIR", None), ("PRINCIPAL_FAULT", None)):
            self.addCleanup(self.setenv, k, os.environ.get(k))
            self.setenv(k, v)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.p)

    @staticmethod
    def setenv(k, v):
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

    def write(self, d):
        with open(self.key, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)

    def js(self):
        with open(self.key, encoding="utf-8") as fh:
            return json.load(fh)

    def meta(self, k):
        c = core.open_store(self.h, "ro")
        try:
            row = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        finally:
            c.close()
        return row and row[0]

    def shut(self, doc=DOC):
        """Whether the docs gate denies a write of `doc` from this project."""
        return bool(gated.load_gate().decide(
            {"tool_name": gated.SERVERS[0] + "update", "session_id": "s", "cwd": self.p, "tool_input": gated.given(doc)},
            {"PRINCIPAL_HOME": os.environ["PRINCIPAL_HOME"]}))

    def refused(self, word, fn, *a, **kw):
        with self.assertRaises(Refused) as e:
            fn(*a, **kw)
        said = str(e.exception)
        self.assertIn(word, said)
        for bad in (DOC, OTHER, self.top):
            self.assertNotIn(bad, said)

    def killed(self, act, point):
        p = subprocess.run([sys.executable, "-B", "-c", RUN, act], cwd=self.p, capture_output=True, timeout=60,
                           env={**os.environ, "PRINCIPAL_FAULT": point})
        self.assertEqual(p.returncode, -signal.SIGKILL, p.stderr[-800:])

    def swap(self):
        os.makedirs(discard.kept_dir(self.h))
        with open(os.path.join(discard.kept_dir(self.h), "PENDING.json"), "w") as fh:
            fh.write("{}")


class Freeze(Base):
    def test_freeze_and_again(self):
        self.assertFalse(self.shut())
        got = switch.freeze(ME)
        self.assertEqual((got["frozen"], got["already"], got["key_file"]), (True, False, True))
        self.assertEqual(got["code"], record.read(self.h).freeze_id)
        self.assertNotIn(DOC, json.dumps(got))
        self.assertEqual(record.read(self.h).frozen, DOC)
        self.assertEqual(list(self.js().items()), [*self.named.items(), ("frozen", True)])
        self.assertEqual(stat.S_IMODE(os.stat(self.key).st_mode), 0o644)
        self.assertTrue(self.shut())
        self.assertFalse(self.shut(OTHER))
        self.assertEqual(switch.freeze(ME), {**got, "already": True})
        self.write(self.named)                                        # a checkout put the old key file back
        self.assertTrue(switch.freeze(ME)["already"])
        self.assertIs(self.js()["frozen"], True)

    def test_unfreeze(self):
        switch.freeze(ME)
        got = switch.unfreeze(ME)
        self.assertEqual(got, {"ok": True, "frozen": False, "already": False, "key_file": False, "code": None})
        self.assertEqual(self.js(), self.named)
        self.assertFalse(self.shut())
        self.assertTrue(switch.unfreeze(ME)["already"])

    def test_killed_between_the_key_file_and_the_flag(self):
        self.killed("freeze", "freeze-between")
        self.assertIsNone(record.read(self.h).frozen)
        self.assertTrue(self.shut())
        self.assertFalse(switch.freeze(ME)["already"])
        self.assertEqual(record.read(self.h).frozen, DOC)

    def test_killed_inside_the_flag(self):
        for act, frozen in (("freeze", DOC), ("unfreeze", None)):
            self.killed(act, "flag-between")
            self.assertRaises(record.RecordFault, record.read, self.h)
            self.assertTrue(self.shut(), act)
            getattr(switch, act)(ME)
            self.assertEqual(record.read(self.h).frozen, frozen)
            self.assertEqual(self.js().get("frozen", False), bool(frozen))

    def test_unfreeze_killed_between(self):
        switch.freeze(ME)
        self.killed("unfreeze", "unfreeze-between")
        self.assertIsNone(record.read(self.h).frozen)
        self.assertTrue(self.shut())
        switch.unfreeze(ME)
        self.assertFalse(self.shut())

    def test_unfreeze_refused_at_store(self):
        switch.freeze(ME)
        record.set_flag(USER, record="store", home=self.h)
        self.refused("not-files", switch.unfreeze, ME)
        self.assertTrue(self.shut())
        d = os.path.join(self.h, "switch")
        os.makedirs(d)
        with open(os.path.join(d, "flip-20260101T000000Z.json"), "w") as fh:
            json.dump({"done": False}, fh)
        self.refused("flip-pending", switch.unfreeze, ME)

    def test_the_record_moved_while_unfreezing(self):
        switch.freeze(ME)
        read = record.read(self.h)
        record.set_flag(USER, record="store", home=self.h)
        real, record.read = record.read, lambda home=None: read      # what was read before the flip
        try:
            self.refused("not-files", switch.unfreeze, ME)
        finally:
            record.read = real
        self.assertEqual(record.read(self.h).frozen, DOC)

    def test_refusals_change_nothing(self):
        self.refused("a code is for", switch.freeze, ME, code=CODE)
        self.assertEqual(self.js(), self.named)
        self.refused("may not run switch", switch.freeze, kit.actor("recorder"))
        self.write({"project": "p"})
        self.refused("no-notebook", switch.freeze, ME)
        self.write(self.named)
        switch.freeze(ME)
        self.write({"artifact": LINK + OTHER})
        self.refused("other-document", switch.freeze, ME)
        self.refused("other-document", switch.unfreeze, ME)
        self.assertEqual(record.read(self.h).frozen, DOC)
        self.assertNotIn("frozen", self.js())

    def test_not_frozen_first_at_store(self):
        record.set_made_up(self.h, "store")
        self.refused("not-files", switch.freeze, ME)
        self.assertEqual(self.js(), self.named)

    def test_a_swap_begun(self):
        self.swap()
        for fn in (switch.freeze, switch.unfreeze):
            self.refused("swap-pending", fn, ME)
        self.refused("swap-pending", switch.machine, USER, "off")
        self.assertEqual(self.js(), self.named)


class NoStore(Base):
    def setUp(self):
        super().setUp()
        self.h2 = os.path.join(self.top, "second")
        os.environ["PRINCIPAL_HOME"] = self.h2

    def test_frozen_by_code(self):
        got = switch.freeze(USER, code=CODE)
        self.assertEqual(got, {"ok": True, "frozen": True, "already": False, "key_file": False, "code": CODE,
                               "proof": hashlib.sha256(("second:" + CODE).encode()).hexdigest()[:8]})
        self.assertEqual(self.js(), self.named)                       # state.json alone
        self.assertFalse(os.path.exists(paths.db(self.h2)))
        self.assertTrue(self.shut())                                  # by the id
        self.assertFalse(self.shut(OTHER))
        self.assertTrue(switch.freeze(USER, code=CODE)["already"])
        self.assertFalse(switch.unfreeze(USER)["frozen"])
        self.assertFalse(self.shut())

    def test_what_shuts_the_gate_on_a_machine_whose_home_says_nothing(self):
        """No store here and no flag, as on the second machine or where both places are lost: nothing on the machine says
        that the notebook is frozen, so an unmarked checkout, or a worktree made before the mark was committed, still
        writes. The freeze by the code shuts every checkout and one with no key; a committed mark shuts its own."""
        bare = os.path.join(self.top, "bare")
        os.makedirs(bare)
        marked = dict(self.named, frozen=True)
        self.assertFalse(self.shut())
        self.write(marked)
        self.assertTrue(self.shut())
        self.write(self.named)
        self.assertFalse(self.shut())
        switch.freeze(USER, code=CODE)
        self.assertTrue(self.shut())
        os.chdir(bare)
        project, self.p = self.p, bare
        self.assertTrue(self.shut())
        self.assertFalse(self.shut(OTHER))
        self.p = project

    def test_not_from_a_session_and_not_without_the_code(self):
        self.refused("terminal alone", switch.freeze, ME, code=CODE)
        self.refused("needs the code", switch.freeze, USER)
        self.assertFalse(self.shut())
        switch.freeze(USER, code=CODE)
        self.refused("terminal alone", switch.unfreeze, ME)
        self.assertTrue(self.shut())


class Machine(Base):
    def test_gated_by_the_proof_of_this_freeze(self):
        self.refused("not-frozen", switch.machine, USER, "gated", "00000000")
        code = switch.freeze(ME)["code"]
        for p in (switch.proof_of("cd" * 8), "", None, code):
            self.refused("wrong-proof", switch.machine, USER, "gated", p)
        self.assertFalse(record.second_recorded(self.h))
        self.assertEqual(switch.machine(USER, "gated", switch.proof_of(code))["second_machine"], "gated")
        self.assertTrue(record.second_recorded(self.h))
        n = kit.txn_count(self.h)
        self.assertTrue(switch.machine(USER, "gated", switch.proof_of(code))["already"])
        self.assertEqual(kit.txn_count(self.h), n)

    def test_gated_is_the_terminal_s(self):
        """The proof can be worked out from the code, which the session has: only the user's word is that it was read there."""
        code = switch.freeze(ME)["code"]
        self.refused("terminal alone", switch.machine, ME, "gated", switch.proof_of(code))
        self.assertFalse(record.second_recorded(self.h))

    def test_off_is_the_terminal_s(self):
        switch.freeze(ME)
        self.refused("terminal alone", switch.machine, ME, "off")
        self.assertEqual(switch.machine(USER, "off")["second_machine"], "off")
        self.assertTrue(record.second_recorded(self.h))

    def test_a_new_freeze_forgets_it(self):
        switch.freeze(ME)
        switch.machine(USER, "off")
        old = record.read(self.h).freeze_id
        switch.unfreeze(ME)
        self.assertIsNone(self.meta("second_machine"))
        self.assertNotEqual(switch.freeze(ME)["code"], old)
        self.assertFalse(record.second_recorded(self.h))
        self.refused("wrong-proof", switch.machine, USER, "gated", switch.proof_of(old))

    def test_no_store(self):
        os.environ["PRINCIPAL_HOME"] = os.path.join(self.top, "second")
        self.refused("no-store", switch.machine, USER, "off")


class Harness:
    """What the harness keeps under its own directory `conf`, made up: its list of the sessions that run, each version's
    list of the processes that have loaded it, and the transcripts. A session is a process that waits."""

    def __init__(self, test, conf):
        self.test, self.conf = test, conf
        os.makedirs(os.path.join(conf, "sessions"), exist_ok=True)

    def put(self, where, words):
        path = os.path.join(self.conf, where)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(words if isinstance(words, str) else json.dumps(words))
        return path

    def process(self):
        p = subprocess.Popen(["sleep", "600"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        self.test.addCleanup(self.end, p)
        return p

    @staticmethod
    def end(p):
        p.kill()
        p.wait()

    def session(self, sid, cwd, *versions, start=None, lines=()):
        """One that runs in `cwd`, with these versions of the plugin loaded, one after the other."""
        p = self.process()
        start = journal.pstart(p.pid) if start is None else start
        self.put("sessions/%d.json" % p.pid, {"pid": p.pid, "sessionId": sid, "cwd": cwd, "procStart": start, "version": "9.9"})
        for v in versions:
            self.loaded(p, v, start)
        self.transcript(sid, *([{"cwd": cwd}] if cwd else []), *lines)
        return p

    def loaded(self, p, version, start=None):
        self.put("plugins/cache/mkt/principal/%s/.in_use/%d" % (version, p.pid),
                 {"pid": p.pid, "procStart": start or journal.pstart(p.pid)})

    def transcript(self, where, *lines, ago=0):
        path = self.put("projects/-p/%s.jsonl" % where, "".join(json.dumps(x) + "\n" for x in lines))
        t = datetime.datetime.now().timestamp() - ago * 3600
        os.utime(path, (t, t))
        return path

    def installed(self, version):
        self.put("plugins/installed_plugins.json", {"version": 2, "plugins": {
            "principal@mkt": [{"installPath": "/made/up/plugins/cache/mkt/principal/" + version}],
            "other@mkt": [{"installPath": "/made/up/plugins/cache/mkt/other/zz"}]}})


class Check(Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.setenv, "CLAUDE_CODE_SESSION_ID", os.environ.get("CLAUDE_CODE_SESSION_ID"))
        self.setenv("CLAUDE_CODE_SESSION_ID", None)
        self.hs = Harness(self, self.conf)
        self.hs.installed("bbb")
        self.other = os.path.join(self.top, "other")
        os.makedirs(self.other)

    def counts(self, **kw):
        got = switch.check_cmd(ME, **kw)
        return got["sessions_alive"], got["sessions_elsewhere"], got["sessions_older"], got["plugin_versions"]

    def test_a_version_is_the_one_the_harness_lists(self):
        """Nothing a transcript says is one: not a path in it, whole or cut off."""
        said = ["/made/up/plugins/cache/mkt/principal/%s/bin" % v for v in ("aaa", "bbb.", "2.0", "82")]
        self.hs.session("s-new", self.p, "bbb", lines=[{"text": " ".join(said)}, {"attachment": {"command": said[0]}}])
        self.assertEqual(self.counts(), (1, 0, 0, {"bbb": 1}))
        self.hs.session("s-old", self.p, "aaa", lines=[{"text": "/plugins/cache/mkt/principal/bbb/x"}])
        self.assertEqual(self.counts(), (2, 0, 1, {"aaa": 1, "bbb": 1}))
        self.hs.session("s-none", self.p, lines=[{"text": said[1]}])     # it could write, and its version cannot be told
        self.assertEqual(self.counts(), (3, 0, 1, {"aaa": 1, "bbb": 1, "unknown": 1}))

    def test_one_that_changed_its_version_while_it_ran_is_older(self):
        self.hs.session("s", self.p, "aaa", "bbb")
        self.assertEqual(self.counts(), (1, 0, 1, {"aaa": 1, "bbb": 1}))

    def test_a_closed_session_is_told_apart(self):
        ended = self.hs.session("s-ended", self.p, "aaa")
        self.hs.end(ended)                                            # stopped dead: both lists still name it
        self.hs.session("s-number-taken", self.p, "aaa", start="1")   # another process has its number now
        for sid in ("s-ended", "s-number-taken", "s-gone", "s-parent/subagents/agent-1"):
            self.hs.transcript(sid, {"cwd": self.p}, ago=1)
        self.hs.transcript("s-long-ago", {"cwd": self.p}, ago=48)
        got = switch.check_cmd(ME)
        self.assertEqual((got["sessions_alive"], got["sessions_older"], got["plugin_versions"], got["sessions_closed"]),
                         (0, 0, {}, 4))
        self.assertEqual(switch.sessions(hours=50)["sessions_closed"], 5)

    def test_one_in_neither_list_that_may_run_is_unknown(self):
        """Its transcript was just written, or a process was started with its id: it bars, as a version not known does."""
        self.hs.session("s-this", self.p, "bbb")
        self.hs.transcript("s-writes", {"cwd": self.p})
        got = switch.check_cmd(ME)
        self.assertEqual((got["sessions_alive"], got["sessions_unlisted"], got["sessions_closed"], got["plugin_versions"]),
                         (2, 1, 0, {"bbb": 1, "unknown": 1}))
        self.hs.transcript("s-writes", {"cwd": self.p}, ago=1)          # silent since: nothing says it runs
        self.hs.transcript("s-writes/subagents/agent-1", {"cwd": self.p}, ago=1)
        got = switch.check_cmd(ME)
        self.assertEqual((got["sessions_alive"], got["sessions_unlisted"], got["sessions_closed"]), (1, 0, 1))
        self.hs.transcript("s-writes/subagents/agent-1", {"cwd": self.p})     # a helper of it writes
        self.assertEqual(switch.check_cmd(ME)["sessions_unlisted"], 1)
        self.hs.transcript("s-writes/subagents/agent-1", {"cwd": self.p}, ago=1)
        for words in (["s-writes"], ["--resume=s-writes"]):
            p = subprocess.Popen([sys.executable, "-c", "input()", *words], stdin=subprocess.PIPE)
            try:
                if os.path.isdir("/proc/self"):
                    self.assertEqual((switch.check_cmd(ME)["sessions_unlisted"], switch.check_cmd(ME)["sessions_closed"]), (1, 0))
            finally:
                p.kill()
                p.wait()
                p.stdin.close()
        self.hs.transcript("s-far", {"cwd": self.other})
        self.assertEqual(self.counts(), (1, 1, 0, {"bbb": 1}))

    def test_one_whose_old_directory_is_gone_is_named_apart(self):
        """It works in another project now; where it once worked is gone, and may have been this notebook's."""
        gone = os.path.join(self.top, "worktree-gone")
        self.hs.session("s-this", self.p, "bbb")
        self.hs.session("s-far", self.other, "aaa", lines=[{"cwd": gone}])
        got = switch.check_cmd(ME)
        self.assertEqual([got[k] for k in ("sessions_alive", "sessions_dir_gone", "sessions_elsewhere", "sessions_older")],
                         [1, 1, 0, 0])
        self.assertEqual(got["plugin_versions"], {"bbb": 1})
        self.hs.session("s-in-it-now", gone, "aaa", lines=[{"cwd": self.other}])
        self.hs.session("s-here-once", self.other, "aaa", lines=[{"cwd": gone}, {"cwd": self.p}])
        self.hs.transcript("s-unlisted", {"cwd": gone}, {"cwd": self.other})   # where it is now is not known
        got = switch.check_cmd(ME)
        self.assertEqual((got["sessions_alive"], got["sessions_dir_gone"], got["sessions_older"]), (4, 1, 2))

    def test_a_session_of_another_project_is_told_apart(self):
        self.hs.session("s-far", self.other, "aaa")
        self.hs.session("s-far-too", self.other)
        self.assertEqual(self.counts(), (0, 2, 0, {}))
        os.makedirs(os.path.join(self.other, ".principal"))
        with open(os.path.join(self.other, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
            json.dump({"artifact": LINK + OTHER}, fh)
        self.assertEqual(self.counts(), (0, 2, 0, {}))
        with open(os.path.join(self.other, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
            json.dump({"artifact": LINK + DOC}, fh)                   # another checkout of this notebook's
        self.assertEqual(self.counts(), (2, 0, 1, {"aaa": 1, "unknown": 1}))

    def test_one_that_could_write_the_record_is_never_put_elsewhere(self):
        """It worked here once, or a helper of it did; or where it works cannot be told."""
        self.hs.session("s-was-here", self.other, "aaa", lines=[{"cwd": os.path.join(self.p, "deep")}])
        self.hs.session("s-helper", self.other, "aaa")
        self.hs.transcript("s-helper/subagents/agent-1", {"cwd": self.p})
        self.hs.session("s-place-gone", os.path.join(self.top, "gone"), "aaa")
        bad = os.path.join(self.top, "bad")
        os.makedirs(os.path.join(bad, ".principal"))
        with open(os.path.join(bad, ".principal", "notebook.json"), "w") as fh:
            fh.write("{half")
        self.hs.session("s-key-unread", bad, "aaa")
        self.assertEqual(self.counts(), (4, 0, 4, {"aaa": 4}))
        lost = self.hs.session("s-transcript-unread", self.other, "aaa")
        self.assertEqual(self.counts()[:2], (4, 1))
        with mock.patch.object(switch, "_own_dirs", lambda path: None if "s-transcript-unread" in path else {self.p}):
            got = switch.check_cmd(ME)
        self.assertEqual((got["sessions_alive"], got["transcripts_unread"]), (5, 1))
        self.hs.end(lost)

    def test_which_notebook_is_asked_of_cannot_be_told(self):
        self.hs.session("s-far", self.other, "aaa")
        os.chdir(self.top)
        self.assertEqual(self.counts(), (1, 0, 1, {"aaa": 1}))
        os.chdir(self.p)
        switch.freeze(ME)
        os.chdir(self.top)                                            # the frozen one is
        self.assertEqual(self.counts(), (0, 1, 0, {}))

    def test_a_process_that_one_list_alone_names(self):
        p = self.hs.process()                                         # it runs in this directory
        self.hs.loaded(p, "aaa")
        q = self.hs.process()
        self.hs.put("sessions/%d.json" % q.pid, "{half")
        self.assertEqual(self.counts(), (2, 0, 1, {"aaa": 1, "unknown": 1}))

    def test_the_harness_s_list_cannot_be_read(self):
        none = (None, None, None, None)
        self.setenv("CLAUDE_CODE_SESSION_ID", "s-this")               # in a session, and nobody listed
        self.assertEqual(self.counts(), none)
        self.setenv("CLAUDE_CODE_SESSION_ID", None)
        self.assertEqual(self.counts(), (0, 0, 0, {}))
        os.rmdir(os.path.join(self.conf, "sessions"))
        self.assertEqual(self.counts(), none)
        self.assertTrue(switch.check_cmd(ME)["ok"])

    def test_what_is_installed_cannot_be_told(self):
        self.hs.session("s", self.p, "aaa")
        os.remove(os.path.join(self.conf, "plugins", "installed_plugins.json"))
        self.assertIsNone(switch.sessions()["sessions_older"])

    def test_what_it_prints(self):
        got = switch.check_cmd(ME)
        self.assertEqual(set(got), {
            "ok", "record", "frozen", "fault", "sessions_alive", "sessions_dir_gone", "sessions_elsewhere",
            "sessions_unlisted", "sessions_closed", "sessions_older", "plugin_versions", "transcripts_unread",
            "open_lines", "second_machine", "import_this_freeze", "left_on_files", "would_be_left", "swap_pending", "flip_pending", "flip_begun",
            "discard_would_refuse"})
        self.assertEqual((got["ok"], got["record"], got["frozen"], got["fault"], got["open_lines"], got["left_on_files"],
                          got["swap_pending"], got["flip_pending"], got["second_machine"]),
                         (True, "files", False, None, 0, {}, False, False, None))
        self.assertEqual(got["would_be_left"], {})
        for p in ("aa", "bb"):
            d = os.path.join(core.paths.home(), "brief", p, "sessions", "s1")
            os.makedirs(d)
            with open(os.path.join(d, "launches.json"), "w") as fh:
                fh.write("[]")
        self.assertEqual(switch.check_cmd(ME)["would_be_left"], {"a project that is not recorded": {"launches": 1}})
        self.assertIn("not-frozen", got["discard_would_refuse"])
        switch.freeze(ME)
        switch.machine(USER, "off")
        got = switch.check_cmd(ME)
        self.assertEqual((got["frozen"], got["second_machine"]), (True, {"way": "off", "this_freeze": True}))
        self.assertNotIn(DOC, json.dumps(got))
        self.assertNotIn("not-frozen", got["discard_would_refuse"])

    def test_which_way_written_stands(self):
        self.assertNotIn("written", switch.check_cmd(ME)["discard_would_refuse"])
        record.set_made_up(self.h, "store")
        kit.seed(self.h)
        record.set_made_up(self.h, "files")
        self.assertGreater(switch.check_cmd(ME)["discard_would_refuse"]["written"], 0)

    def test_an_open_line(self):
        journal.journal(self.h).claim({"id": "w-made-up", "state": "open", "session": "s", "pid": 1})
        self.assertEqual(switch.check_cmd(ME)["open_lines"], 1)

    def test_a_fault_is_said_and_refuses_nothing(self):
        core.merge_state({"record": "store"}, self.h)
        before = {n: os.stat(os.path.join(self.h, n)).st_mtime_ns for n in ("state.json",)}
        got = switch.check_cmd(ME)
        self.assertFalse(got["ok"])
        self.assertIn("RECORD-FAULT differs", got["fault"])
        self.assertEqual((got["record"], got["frozen"], got["flip_pending"]), (None, None, None))
        self.assertEqual(got["discard_would_refuse"], {"record-fault": 1})
        self.assertEqual(before["state.json"], os.stat(paths.state_json(self.h)).st_mtime_ns)

    def test_a_swap_whose_record_cannot_be_read(self):
        self.swap()
        got = switch.check_cmd(ME)
        self.assertEqual((got["swap_pending"], got["flip_pending"], got["discard_would_refuse"]), (True, None, None))
        self.assertIsNone(got["flip_begun"])

    def test_no_store(self):
        os.environ["PRINCIPAL_HOME"] = os.path.join(self.top, "second")
        got = switch.check_cmd(USER)
        self.assertEqual((got["ok"], got["record"], got["second_machine"]), (True, "files", None))


class Keys(Base):
    """`switch keys`: this machine's key files of the same notebook, listed, marked, unmarked."""

    def setUp(self):
        super().setUp()
        for k in ("PATH", "GIT_DIR"):
            self.addCleanup(self.setenv, k, os.environ.get(k))
        self.top = os.path.realpath(self.top)
        self.key = os.path.realpath(self.key)

    def git(self, where, *words):
        p = subprocess.run(["git", "-c", "user.name=made up", "-c", "user.email=" + kit.EMAIL, "-c", "commit.gpgsign=false",
                            "-c", "init.defaultBranch=made", "-c", "core.hooksPath=/dev/null", "-C", where, *words],
                           capture_output=True, text=True, timeout=60,
                           env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"})
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def project(self, *steps, text=None, **named):
        """A made-up project directory with a key file; its (directory, key file)."""
        d = os.path.join(self.top, *steps)
        key = os.path.join(d, ".principal", "notebook.json")
        os.makedirs(os.path.dirname(key))
        self.put(key, json.dumps(named or {"artifact": DOC}) if text is None else text)
        return d, key

    @staticmethod
    def put(path, text):
        with open(path, "wb") as fh:
            fh.write(text if isinstance(text, bytes) else text.encode())

    @staticmethod
    def bytes(path):
        with open(path, "rb") as fh:
            return fh.read()

    def said(self, name, *dirs, extra=()):
        path = os.path.join(self.conf, "projects", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.put(path, "\n".join([*(json.dumps({"type": "user", "cwd": d}) for d in dirs), *extra]) + "\n")

    def keys(self, **kw):
        got = switch.keys(kw.pop("actor", ME), **kw)
        self.assertEqual((got["ok"], got["floor"]), (True, True))
        self.assertEqual([k["path"] for k in got["keys"]], sorted({k["path"] for k in got["keys"]}))
        return got

    def marks(self, **kw):
        return {k["path"]: k["marked"] for k in self.keys(**kw)["keys"]}

    def frozen(self):
        """The home's flag alone: no key file is touched."""
        record.set_flag(ME, frozen=DOC, home=self.h)

    def test_found_by_the_transcripts(self):
        a, ka = self.project("a")
        os.makedirs(os.path.join(a, "deep", "er"))
        b, kb = self.project("b", artifact=LINK + DOC, frozen=True)
        c, _ = self.project("c", artifact=OTHER)
        d, kd = self.project("d")
        e, _ = self.project("e")                                      # named only inside what a tool said
        gone, _ = self.project("gone")
        shutil.rmtree(gone)
        self.said("-p/s1.jsonl", os.path.join(a, "deep", "er"), b, a, extra=["{half", "[]"])
        self.said("-p/s1/subagents/agent-1.jsonl", c, os.path.join(d, "taken", "away"), gone)
        self.said("-p/s2.jsonl", extra=[json.dumps({"type": "user", "toolUseResult": {"cwd": e}, "text": "PRIVATE"})])
        got = self.keys()
        self.assertEqual({k["path"]: k["marked"] for k in got["keys"]}, {self.key: False, ka: False, kb: True, kd: False})
        self.assertEqual((got["unread"], got["roots_without"], got["unlisted"]), (1, 0, 0))
        self.assertNotIn("PRIVATE", json.dumps(got))
        self.assertNotIn(DOC, json.dumps(got))

    def test_the_other_address_of_the_notebook_is_the_notebook(self):
        long, short = "f0e1d2c3-aaaa-4bbb-8ccc-0000000000aa", "WkDgykNX5Knm7Hzv1BMgxy"
        a, ka = self.project("a", artifact=LINK + short)
        b, kb = self.project("b", artifact=LINK + "A-title-" + long.upper())
        self.said("-p/s.jsonl", a, b)
        os.chdir(b)
        code = switch.freeze(ME)["code"]
        for d in (a, b):                                              # each is the frozen one, and no new freeze is made
            os.chdir(d)
            got = switch.freeze(ME)
            self.assertEqual((got["already"], got["code"]), (True, code))
            self.assertEqual(self.marks(mark=True), {ka: True, kb: True})
        self.assertTrue(record.set_flag(ME, frozen=LINK + short, home=self.h)["already"])
        os.chdir(a)
        self.assertFalse(switch.unfreeze(ME)["frozen"])
        self.assertEqual(self.marks(unmark=True), {ka: False, kb: False})

    def test_a_line_whose_own_directory_comes_after_a_tool_s(self):
        a, ka = self.project("a")
        self.said("-p/s.jsonl", extra=[json.dumps({"toolUseResult": {"cwd": self.top}, "cwd": self.p}),
                                       json.dumps({"toolUseResult": {"cwd": a}, "cwd": self.p}),
                                       json.dumps({"cwd": a})])
        self.assertIn(ka, self.marks())

    def test_a_root(self):
        a, ka = self.project("a")
        self.assertEqual(self.marks(), {self.key: False})
        got = self.keys(roots=(a, self.project("c", artifact=OTHER)[0], self.top))
        self.assertEqual([k["path"] for k in got["keys"]], [ka, self.key])
        self.assertEqual(got["roots_without"], 2)
        with self.assertRaises(Usage):
            switch.keys(ME, roots=(a, os.path.join(self.top, "no-such")))

    def test_the_project_the_session_was_started_in_is_not_asked(self):
        c, _ = self.project("c", artifact=OTHER)
        self.setenv("CLAUDE_PROJECT_DIR", c)
        self.assertEqual(self.marks(), {self.key: False})

    def repo(self):
        """A repository whose project stands below its top, with a second worktree elsewhere."""
        r = os.path.join(self.top, "repo")
        d, key = self.project("repo", "sub")
        self.git(r, "init", "-q")
        self.git(r, "add", ".")
        self.git(r, "commit", "-qm", "made up")
        tree = os.path.join(self.top, "tree é")
        self.git(r, "worktree", "add", "-qb", "second", tree)
        return r, d, key, tree, os.path.join(tree, "sub", ".principal", "notebook.json")

    def test_a_worktree_is_found(self):
        _, d, key, tree, other = self.repo()
        self.assertEqual(set(self.marks(roots=(d,))), {self.key, key, other})
        self.assertEqual(set(self.marks(roots=(os.path.join(tree, "sub"),))), {self.key, key, other})
        self.setenv("GIT_DIR", os.path.join(self.top, "nowhere"))     # what a hook of git leaves in the environment
        self.assertEqual(set(self.marks(roots=(d,))), {self.key, key, other})

    def test_tracked_and_committed(self):
        r, d, key, tree, other = self.repo()

        def told():
            return {k["path"]: (k["tracked"], k["committed"]) for k in self.keys(roots=(d,))["keys"]}
        self.assertEqual(told(), {self.key: (None, None), key: (True, True), other: (True, True)})
        index = self.bytes(os.path.join(r, ".git", "index"))
        text = self.bytes(key)
        self.put(key, b" " + text)
        self.assertEqual(told()[key], (True, False))
        self.assertEqual(told()[other], (True, True))
        self.put(key, text)                                           # the same words, another time: git would refresh
        os.utime(key, (1, 1))
        self.assertEqual(told()[key], (True, True))
        self.assertEqual(self.bytes(os.path.join(r, ".git", "index")), index)
        self.put(key, b" " + text)
        self.git(r, "add", ".")                                       # staged is not committed
        self.assertEqual(told()[key], (True, False))
        self.git(r, "commit", "-qm", "again")
        self.assertEqual(told()[key], (True, True))
        self.git(r, "update-index", "--assume-unchanged", "sub/.principal/notebook.json")
        self.put(key, text)
        self.assertEqual(told()[key], (True, None))                   # git does not look, so it cannot say
        self.git(r, "update-index", "--no-assume-unchanged", "sub/.principal/notebook.json")
        self.git(r, "rm", "-q", "--cached", "sub/.principal/notebook.json")
        self.assertEqual(told()[key], (False, False))
        self.setenv("PATH", self.top)                                 # no git at all
        got = self.keys(roots=(d,))
        self.assertEqual({(k["tracked"], k["committed"]) for k in got["keys"]}, {(None, None)})
        self.assertEqual(got["unlisted"], 1)

    def test_mark_keeps_every_other_byte_and_the_mode(self):
        pairs = {
            b'{"artifact": "%s"}': b'{"artifact": "%s", "frozen": true}',
            b'{"artifact":"%s","n":1.50}': b'{"artifact":"%s","n":1.50,"frozen": true}',
            b'{\n    "x": [1,  2],\n    "artifact": "%s"\n}': b'{\n    "x": [1,  2],\n    "artifact": "%s",\n    "frozen": true\n}',
            b'{\r\n\t"artifact": "%s",\r\n\t"e": "\\u00e9 \xc3\xa9"\r\n}\r\n\n':
                b'{\r\n\t"artifact": "%s",\r\n\t"e": "\\u00e9 \xc3\xa9",\r\n\t"frozen": true\r\n}\r\n\n',
        }
        made = []
        for n, (was, then) in enumerate(pairs.items()):
            d, key = self.project("m%d" % n, text=was % DOC.encode())
            os.chmod(key, 0o640)
            made.append((d, key, was % DOC.encode(), then % DOC.encode()))
        roots = tuple(m[0] for m in made)
        self.frozen()
        self.assertEqual(set(self.marks(roots=roots, mark=True).values()), {True})
        for _, key, _, then in made:
            self.assertEqual(self.bytes(key), then)
            self.assertEqual(stat.S_IMODE(os.stat(key).st_mode), 0o640)
        self.assertEqual(set(self.marks(roots=roots, mark=True).values()), {True})            # again: nothing
        self.assertEqual([self.bytes(m[1]) for m in made], [m[3] for m in made])
        record.set_flag(ME, frozen="", home=self.h)
        self.assertEqual(set(self.marks(roots=roots, unmark=True).values()), {False})
        for _, key, was, _ in made:
            self.assertEqual(self.bytes(key), was)
            self.assertEqual(stat.S_IMODE(os.stat(key).st_mode), 0o640)
            self.assertEqual(os.listdir(os.path.dirname(key)), ["notebook.json"])

    def test_the_mark_said_first_within_and_as_false(self):
        texts = (b'{"frozen": %s, "in": {"frozen": false}, "artifact": "' + DOC.encode() + b'"}',
                 b'{"in": {"frozen": false}, "artifact": "' + DOC.encode() + b'",  "frozen": %s,\n "z": 1}')
        made = [self.project("w%d" % n, text=t % b"false") for n, t in enumerate(texts)]
        roots = tuple(m[0] for m in made)
        self.frozen()
        self.keys(roots=roots, mark=True)
        self.assertEqual([self.bytes(k) for _, k in made], [t % b"true" for t in texts])
        record.set_flag(ME, frozen="", home=self.h)
        self.keys(roots=roots, unmark=True)
        self.assertEqual([self.bytes(k) for _, k in made],
                         [texts[0].replace(b'"frozen": %s, ', b""), texts[1].replace(b',  "frozen": %s', b"")])

    def test_a_key_that_cannot_be_read_is_listed_and_never_written(self):
        bad = {"b1": b"{half", "b2": b"[]", "b3": b'{"artifact": "%s", "frozen": "yes"}' % DOC.encode()}
        made = {self.project(n, text=t)[1]: t for n, t in bad.items()}
        roots = tuple(os.path.join(self.top, n) for n in bad)
        self.frozen()
        self.assertEqual(self.marks(roots=roots, mark=True), {self.key: True, **{k: None for k in made}})
        record.set_flag(ME, frozen="", home=self.h)
        self.assertEqual(self.marks(roots=roots, unmark=True), {self.key: False, **{k: None for k in made}})
        self.assertEqual({k: self.bytes(k) for k in made}, made)

    def test_refused_and_nothing_written(self):
        a, ka = self.project("a", artifact=DOC, frozen=True)
        c, kc = self.project("c", artifact=OTHER)
        was = [self.bytes(k) for k in (self.key, ka, kc)]
        self.refused("not-frozen", switch.keys, ME, mark=True, roots=(a,))
        self.assertEqual([self.bytes(k) for k in (self.key, ka, kc)], was)
        self.frozen()
        self.refused("frozen: the notebook is frozen", switch.keys, ME, unmark=True, roots=(a,))
        self.refused("may not run", switch.keys, kit.actor("fetcher"))
        with self.assertRaises(Usage):
            switch.keys(ME, mark=True, unmark=True)
        os.chdir(c)
        self.refused("other-document", switch.keys, ME, mark=True)
        os.chdir(self.top)
        self.refused("no-notebook", switch.keys, ME)
        os.chdir(self.p)
        self.swap()
        self.refused("swap-pending", switch.keys, ME, mark=True)
        self.assertEqual([self.bytes(k) for k in (self.key, ka, kc)], was)
        self.assertEqual(self.marks(roots=(a,)), {self.key: False, ka: True})                 # a listing asks no flag

    def test_no_store_is_the_terminal_s(self):
        os.environ["PRINCIPAL_HOME"] = os.path.join(self.top, "second")
        record.set_flag(USER, frozen=DOC, code=CODE)
        was = self.bytes(self.key)
        self.refused("terminal alone", switch.keys, ME, mark=True)
        self.assertEqual(self.bytes(self.key), was)
        self.assertEqual(self.marks(), {self.key: False})
        self.assertEqual(self.marks(actor=USER, mark=True), {self.key: True})
        record.set_flag(USER, frozen="")
        self.refused("terminal alone", switch.keys, ME, unmark=True)
        self.assertEqual(self.marks(actor=USER, unmark=True), {self.key: False})
        self.assertEqual(self.bytes(self.key), was)

    def test_one_that_cannot_be_written_is_said_and_stops_no_other(self):
        a, ka = self.project("a")
        was = self.bytes(ka)
        self.frozen()
        real = os.replace

        def replace(src, dst):
            if dst == ka:
                raise PermissionError(13, "made up")
            return real(src, dst)
        with mock.patch.object(os, "replace", replace), self.assertRaises(StoreFail) as e:
            switch.keys(ME, mark=True, roots=(a,))
        self.assertIn("1 of the notebook files could not be written", str(e.exception))
        self.assertNotIn(self.top, str(e.exception))
        self.assertIs(e.exception.reply["ok"], False)
        self.assertEqual({k["path"]: k["marked"] for k in e.exception.reply["keys"]}, {ka: False, self.key: True})
        self.assertEqual(self.bytes(ka), was)
        self.assertEqual(os.listdir(os.path.dirname(ka)), ["notebook.json"])

    def test_a_key_changed_meanwhile_is_left(self):
        named = self.js()
        self.write({**named, "new": 1})
        self.refused("key-changed", switch._key_says, self.key, named, True)
        self.assertEqual(self.js(), {**named, "new": 1})


class Dispatch(Base):
    def test_keys(self):
        env = kit.call(self.h, "sitting", "sess-now")
        self.assertEqual(self.run_cli(env, "switch", "keys", "--mark")[0], 4)
        self.run_cli(env, "switch", "freeze")
        self.write(self.named)
        code, got, err = self.run_cli(env, "switch", "keys", "--mark", "--root", self.p)
        self.assertEqual((code, [k["marked"] for k in got["keys"]]), (0, [True]), err)

    def run_cli(self, env, *words):
        saved = dict(os.environ)
        os.environ.update(env)
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main(list(words))
        finally:
            os.environ.clear()
            os.environ.update(saved)
        return code, (json.loads(out.getvalue()) if out.getvalue().strip() else None), err.getvalue()

    def test_from_a_session(self):
        env = kit.call(self.h, "sitting", "sess-now")
        code, got, err = self.run_cli(env, "switch", "freeze")
        self.assertEqual((code, got["frozen"]), (0, True), err)
        self.assertEqual(self.run_cli(env, "switch", "machine", "--way", "off")[0], 4)
        code, got2, err = self.run_cli(env, "switch", "machine", "--way", "gated", "--proof", switch.proof_of(got["code"]))
        self.assertEqual((code, "own shell" in json.dumps(got2)), (4, True), err)
        code, got, err = self.run_cli(env, "switch", "check", "--hours", "2")
        self.assertEqual((code, got["frozen"]), (0, True), err)
        self.assertEqual(self.run_cli(env, "switch", "unfreeze")[1]["frozen"], False)


if __name__ == "__main__":
    unittest.main()
