"""`switch check`, `freeze`, `unfreeze`, `machine` (store/switch.py). Made-up data, temporary homes, made-up transcripts.

Run: cd tools && python3 -m unittest test_store_switch"""

import contextlib
import datetime
import hashlib
import io
import json
import os
import signal
import stat
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
import test_docs_gate as gated  # noqa: E402
from hypo import record  # noqa: E402
from store import cli, core, discard, journal, paths, switch  # noqa: E402
from store.roles import Refused  # noqa: E402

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

    def test_not_from_a_session_and_not_without_the_code(self):
        self.refused("terminal alone", switch.freeze, ME, code=CODE)
        self.refused("needs the code", switch.freeze, USER)
        self.assertFalse(self.shut())
        switch.freeze(USER, code=CODE)
        self.refused("terminal alone", switch.unfreeze, ME)
        self.assertTrue(self.shut())


class Machine(Base):
    def test_gated_by_the_proof_of_this_freeze(self):
        self.refused("not-frozen", switch.machine, ME, "gated", "00000000")
        code = switch.freeze(ME)["code"]
        for p in (switch.proof_of("cd" * 8), "", None, code):
            self.refused("wrong-proof", switch.machine, ME, "gated", p)
        self.assertFalse(record.second_recorded(self.h))
        self.assertEqual(switch.machine(ME, "gated", switch.proof_of(code))["second_machine"], "gated")
        self.assertTrue(record.second_recorded(self.h))
        n = kit.txn_count(self.h)
        self.assertTrue(switch.machine(ME, "gated", switch.proof_of(code))["already"])
        self.assertEqual(kit.txn_count(self.h), n)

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
        self.refused("wrong-proof", switch.machine, ME, "gated", switch.proof_of(old))

    def test_no_store(self):
        os.environ["PRINCIPAL_HOME"] = os.path.join(self.top, "second")
        self.refused("no-store", switch.machine, USER, "off")


class Check(Base):
    def line(self, ago, version=None, **kw):
        at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=ago)
        text = "Base directory: /made/up/plugins/cache/mkt/principal/%s/skills/x" % version if version else "words"
        return json.dumps({"sessionId": "x", "timestamp": at.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "text": text, **kw})

    def transcript(self, where, lines, ago=None):
        path = os.path.join(self.conf, "projects", where)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        if ago is not None:
            t = datetime.datetime.now().timestamp() - ago * 3600
            os.utime(path, (t, t))
        return path

    def installed(self, version):
        os.makedirs(os.path.join(self.conf, "plugins"), exist_ok=True)
        with open(os.path.join(self.conf, "plugins", "installed_plugins.json"), "w") as fh:
            json.dump({"version": 2, "plugins": {
                "principal@mkt": [{"installPath": "/made/up/plugins/cache/mkt/principal/" + version}],
                "other@mkt": [{"installPath": "/made/up/plugins/cache/mkt/other/zz"}]}}, fh)

    def test_sessions_by_their_transcripts(self):
        self.installed("bbb")
        self.transcript("-p1/s-new.jsonl", [self.line(30, "aaa"), self.line(1, "bbb"), self.line(0)])
        self.transcript("-p1/s-old.jsonl", [self.line(30, "aaa"), self.line(1), '{"cut off'])
        self.transcript("-p2/s-both.jsonl", [self.line(3, "aaa"), self.line(1, "bbb")])
        self.transcript("-p2/s-none.jsonl", [self.line(1)])
        self.transcript("-p2/s-closed.jsonl", [self.line(30, "aaa")])                       # touched since, not written
        self.transcript("-p2/s-long-ago.jsonl", [self.line(1, "aaa")], ago=48)
        self.transcript("-p2/s-parent.jsonl", [self.line(40, "aaa")], ago=40)
        self.transcript("-p2/s-parent/subagents/agent-1.jsonl", [self.line(1, "aaa")])
        self.transcript("-p2/s-parent/tool-results/x.jsonl", [self.line(1, "ccc")])
        got = switch.check_cmd(ME)
        self.assertEqual((got["sessions_alive"], got["sessions_older"]), (5, 3))
        self.assertEqual(got["plugin_versions"], {"aaa": 3, "bbb": 2, "unknown": 1})
        self.assertEqual(got["transcripts_unread"], 0)
        self.assertEqual(switch.sessions(hours=50)["sessions_alive"], 7)

    def test_what_is_installed_cannot_be_told(self):
        self.transcript("-p1/s-1.jsonl", [self.line(1, "aaa")])
        self.assertIsNone(switch.sessions()["sessions_older"])

    def test_no_transcripts(self):
        got = switch.check_cmd(ME)
        self.assertEqual((got["sessions_alive"], got["plugin_versions"]), (0, {}))

    def test_what_it_prints(self):
        got = switch.check_cmd(ME)
        self.assertEqual(set(got), {
            "ok", "record", "frozen", "fault", "sessions_alive", "sessions_older", "plugin_versions", "transcripts_unread",
            "open_lines", "second_machine", "left_on_files", "swap_pending", "flip_pending", "discard_would_refuse"})
        self.assertEqual((got["ok"], got["record"], got["frozen"], got["fault"], got["open_lines"], got["left_on_files"],
                          got["swap_pending"], got["flip_pending"], got["second_machine"]),
                         (True, "files", False, None, 0, {}, False, False, None))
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

    def test_no_store(self):
        os.environ["PRINCIPAL_HOME"] = os.path.join(self.top, "second")
        got = switch.check_cmd(USER)
        self.assertEqual((got["ok"], got["record"], got["second_machine"]), (True, "files", None))


class Dispatch(Base):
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
        self.assertEqual((code, got2["second_machine"]), (0, "gated"), err)
        code, got, err = self.run_cli(env, "switch", "check", "--hours", "2")
        self.assertEqual((code, got["frozen"]), (0, True), err)
        self.assertEqual(self.run_cli(env, "switch", "unfreeze")[1]["frozen"], False)


if __name__ == "__main__":
    unittest.main()
