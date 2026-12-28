"""Tests of the store's hooks (B3a): the call record, one write a call, faults that reach the session.

Temporary PRINCIPAL_HOME; made-up nodes. Each fault case runs bare and behind a pipe (`| tail -1`), since the shell's
exit hides it there (DESIGN §5). Run: cd tools && python3 -m unittest test_store_hooks"""
import contextlib
import io
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "principal")

from hypo import record  # noqa: E402  (loaded before any test names a home)
from store import clean, cli, core, hook, journal, paths, project, roles, view  # noqa: E402
from store.roles import Actor  # noqa: E402

S = "sess-1"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-hooks-")
        self.h = os.path.join(self.tmp, "home")
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.work)
        self._old = os.environ.get("PRINCIPAL_HOME")
        os.environ["PRINCIPAL_HOME"] = self.h
        self.env = dict(os.environ, PRINCIPAL_HOME=self.h)
        core.init(home=self.h)
        record.set_made_up(self.h, "store")
        me = Actor(kind=None, session=S)
        core.open_epoch(me, "startup", home=self.h)
        view.role_act(me, "sitting", home=self.h)
        self.n = 0

    def tearDown(self):
        if self._old is None:
            os.environ.pop("PRINCIPAL_HOME", None)
        else:
            os.environ["PRINCIPAL_HOME"] = self._old
        for p in (paths.db(self.h), paths.journal_bin(self.h), paths.store_dir(self.h)):
            if os.path.exists(p):
                os.chmod(p, 0o700)
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers
    def ev(self, event, **payload):
        payload.setdefault("session_id", S)
        code, text = hook.main(event, json.dumps(payload), self.env)
        self.assertEqual(code, 0)
        return json.loads(text) if text else {}

    def words(self, out):
        return (out.get("hookSpecificOutput") or {}).get("additionalContext", "") or out.get("reason", "")

    def payload(self, *ops):
        self.n += 1
        p = os.path.join(self.work, "p%d.json" % self.n)
        with open(p, "w") as fh:
            json.dump({"ops": list(ops)}, fh)
        return p

    def own_payload(self):
        """A write the sitting itself may do: a line's row."""
        self.n += 1
        return self.payload({"op": "row", "table": "line", "key": {"id": "alpha%d" % self.n}, "fields": {"state": "open"}})

    def node_payload(self):
        """A write of the user's side: a recorder's."""
        self.n += 1
        return self.payload({"op": "node", "id": "alpha%d" % self.n, "root": True, "side": "user",
                             "fields": {"question": "is alpha%d so" % self.n}})

    def run_call(self, command, fault=None, path=True, busy=None, agent_id=None, tuid=None, post=True, agent_type=None):
        """Pre, then the (rewritten) command in a shell, then post or failure by its exit. -> (proc, post output)."""
        tuid = tuid or "tu%d" % self.n
        pre = self.ev("pre", tool_name="Bash", tool_input={"command": command}, tool_use_id=tuid,
                      agent_id=agent_id, agent_type=agent_type, cwd=self.work)
        hso = pre.get("hookSpecificOutput") or {}
        self.assertNotIn("permissionDecision", hso, pre)
        cmd = hso["updatedInput"]["command"]
        env = dict(self.env)
        env.pop("PRINCIPAL_CALL", None)
        env["PATH"] = (os.path.dirname(BIN) + os.pathsep if path else "") + "/usr/bin:/bin:" + env.get("PATH", "")
        if not path:
            env["PATH"] = "/nonexistent"
        if fault:
            env["PRINCIPAL_FAULT"] = fault
        if busy:
            env["PRINCIPAL_BUSY_MS"] = str(busy)
        p = subprocess.run(["/bin/sh", "-c", cmd], stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=60, cwd=self.work)
        if not post:                                   # the session died with its call: no Post event
            return p, {}
        event = "post" if p.returncode == 0 else "failure"
        tin = {"command": cmd}
        return p, self.ev(event, tool_name="Bash", tool_input=tin, tool_use_id=tuid, cwd=self.work)

    def both(self, make_cmd, **kw):
        """The call bare and behind a pipe."""
        out = []
        for piped in (False, True):
            c = make_cmd()
            out.append(self.run_call(c + (" | tail -1" if piped else ""), **kw))
        return out


class T1Pre(Base):
    def test_write_gets_prefix_and_record(self):
        out = self.ev("pre", tool_name="Bash", tool_input={"command": "principal write --from x.json",
                                                            "description": "d"}, tool_use_id="t1")
        ui = out["hookSpecificOutput"]["updatedInput"]
        self.assertRegex(ui["command"], r"^PRINCIPAL_CALL=c[0-9a-f]{12} principal write --from x.json$")
        self.assertEqual(ui["description"], "d")
        self.assertNotIn("permissionDecision", out["hookSpecificOutput"])
        cid = ui["command"].split("=", 1)[1].split()[0]
        rec = journal.find_call(cid, home=self.h)
        self.assertEqual((rec["tool_use_id"], rec["session"], rec["kind"], rec["writes"]), ("t1", S, "sitting", True))

    def test_read_gets_export(self):
        out = self.ev("pre", tool_name="Bash", tool_input={"command": "principal show alpha"})
        self.assertRegex(out["hookSpecificOutput"]["updatedInput"]["command"],
                         r"^export PRINCIPAL_CALL=c[0-9a-f]{12}; principal show alpha$")
        out = self.ev("pre", tool_name="Bash", tool_input={"command": "\"${CLAUDE_PLUGIN_ROOT}/bin/principal\" write"})
        self.assertRegex(out["hookSpecificOutput"]["updatedInput"]["command"], r"^PRINCIPAL_CALL=c[0-9a-f]{12} \"")
        out = self.ev("pre", tool_name="Bash", tool_input={"command": "ls; \"$P/bin/principal\" 'write'"})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_denied_shapes(self):
        for c in ("principal write; principal write", "principal write --from a && principal undo 3",
                  "x && principal write", "for f in a b; do principal write --from $f; done",
                  "echo x | principal write", "ls; principal withdraw a1 why", "true || principal role sitting"):
            out = self.ev("pre", tool_name="Bash", tool_input={"command": c})
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", c)

    def test_allowed_shapes(self):
        for c in ("principal write --from a | tail -1", "X=1 principal write --from a", "principal lines && principal owed",
                  "/opt/x/bin/principal write --from a"):
            out = self.ev("pre", tool_name="Bash", tool_input={"command": c})
            self.assertNotIn("permissionDecision", out.get("hookSpecificOutput", {}), c)
            self.assertIn("updatedInput", out["hookSpecificOutput"], c)

    def test_plain_command_no_output(self):
        self.assertEqual(self.ev("pre", tool_name="Bash", tool_input={"command": "ls -l"}), {})
        self.assertEqual(self.ev("pre", tool_name="Bash", tool_input={"command": "cat principality.txt"}), {})

    def test_subprocess_shape(self):
        p = subprocess.run([BIN, "hook", "pre"], input=json.dumps({"session_id": S, "tool_name": "Bash",
                                                                   "tool_input": {"command": "principal lines"}}).encode(),
                           capture_output=True, env=self.env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("updatedInput", json.loads(p.stdout)["hookSpecificOutput"])
        p = subprocess.run([BIN, "hook", "pre"], input=b"not json", capture_output=True, env=self.env, timeout=60)
        self.assertEqual(p.returncode, 0)
        self.assertIn("STORE FAULT", p.stdout.decode())


class T1bInit(Base):
    """Item 42, `init-check` reads, and `init` writes no journal line of its call; neither is a store
    write the post hook judges, so neither raises "never started"."""

    def test_init_check_and_a_refused_init_are_silent(self):
        for command, code in (("principal init-check", 0), ("principal init", 4)):
            with self.subTest(command=command):
                self.n += 1
                p, out = self.run_call(command)
                self.assertEqual(p.returncode, code, p.stderr)
                self.assertNotIn("never started", self.words(out))
                self.assertEqual(self.words(out), "", out)
                with self.subTest("the call is recorded as no write"):
                    rec = [c for c in journal.calls(self.h).read() if c and c.get("command") == command]
                    self.assertTrue(rec)
                    self.assertFalse(rec[-1].get("writes"))

    def test_init_still_runs_alone(self):
        self.assertIsNotNone(hook.write_shape("true; principal init"))
        self.assertIsNone(hook.write_shape("principal init-check; true"))


class T2StorePaths(Base):
    def test_agent_denied(self):
        db = paths.db(self.h)
        for tool, tin in (("Bash", {"command": "cat %s" % db}), ("Read", {"file_path": db}),
                          ("Bash", {"command": "sqlite3 -readonly %s 'select 1'" % db}),
                          ("Bash", {"command": "sqlite3 $PRINCIPAL_HOME/store/principal.db .tables"}),
                          ("Edit", {"file_path": os.path.join(paths.store_dir(self.h), "x")}),
                          ("Write", {"file_path": "store/principal.db"})):
            out = self.ev("pre", tool_name=tool, tool_input=tin, agent_id="ag1", agent_type="recorder",
                          cwd=self.h)
            self.assertEqual(out.get("hookSpecificOutput", {}).get("permissionDecision"), "deny", (tool, tin))

    def deny(self, out):
        return (out.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"

    def test_main_session_denied_by_path(self):
        """Rule 5, the speaker too: the main session (no agent_id) is refused the store by the path test."""
        db = paths.db(self.h)
        for tool, tin in (("Read", {"file_path": db}), ("Bash", {"command": "cat %s" % db}),
                          ("Bash", {"command": "sqlite3 -readonly %s 'select 1'" % db}),
                          ("Bash", {"command": "sqlite3 $PRINCIPAL_HOME/store/principal.db .tables"}),
                          ("Edit", {"file_path": os.path.join(paths.store_dir(self.h), "x")}),
                          ("Write", {"file_path": "store/principal.db"})):
            self.assertTrue(self.deny(self.ev("pre", tool_name=tool, tool_input=tin, cwd=self.h)), (tool, tin))

    def test_main_session_keeps_the_code(self):
        """The main session's bare names of the store are not refused: its source and a grep stay free."""
        for tool, tin in (("Read", {"file_path": os.path.join(ROOT, "tools", "store", "core.py")}),
                          ("Bash", {"command": "grep -n principal.db tools/store/paths.py"}),
                          ("Bash", {"command": "ls tools/store principal/store"})):
            self.assertFalse(self.deny(self.ev("pre", tool_name=tool, tool_input=tin, cwd=ROOT)), (tool, tin))
        self.assertEqual(self.ev("pre", tool_name="Read", tool_input={"file_path": os.path.join(self.h, "state.json")},
                                 agent_id="ag1", agent_type="recorder"), {})

    def test_calls_bin_as_the_store(self):
        cb = paths.calls_bin(self.h)
        for agent in (None, "ag1"):
            for tool, tin in (("Read", {"file_path": cb}), ("Bash", {"command": "xxd %s | head" % cb}),
                              ("Bash", {"command": "strings $PRINCIPAL_HOME/calls.bin"})):
                out = self.ev("pre", tool_name=tool, tool_input=tin, agent_id=agent, agent_type="recorder", cwd=self.h)
                self.assertTrue(self.deny(out), (agent, tool, tin))
        # the bare name: in a project that uses the plugin, or for a kind of the plugin's by its full name (F7)
        used = os.path.join(self.tmp, "used")
        os.makedirs(os.path.join(used, ".principal"))
        with open(os.path.join(used, ".principal", "notebook.json"), "w") as fh:
            fh.write("{}")
        for cwd, kind, want in ((used, "general-purpose", True), (used, "recorder", True), (None, "general-purpose", True),
                                (self.work, "principal:recorder", True), (self.work, "general-purpose", False)):
            out = self.ev("pre", tool_name="Bash", tool_input={"command": "od -c calls.bin"}, agent_id="ag1", agent_type=kind, cwd=cwd)
            self.assertEqual(self.deny(out), want, (cwd, kind))


class T2bNoCallerHook(Base):
    def deny(self, out):
        return (out.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"

    def test_hook_subcommand_denied(self):
        """B3: no tool call runs `principal hook` (it prints a session's stored view to whoever runs it)."""
        for agent in (None, "ag1"):
            for c in ("echo '{}' | principal hook start", "principal hook start < x.json",
                      "printf %s '{}' | \"$P/bin/principal\" hook post", "python3 tools/store/hook.py start < f",
                      "python3 tools/store/cli.py hook start < f"):
                out = self.ev("pre", tool_name="Bash", tool_input={"command": c}, agent_id=agent,
                              agent_type="general-purpose")
                self.assertTrue(self.deny(out), (agent, c))
        out = self.ev("pre", tool_name="Bash", tool_input={"command": "sed -n 1,40p tools/store/hook.py"})
        self.assertFalse(self.deny(out))

    def test_principal_call_named_denied(self):
        """F6: a command naming PRINCIPAL_CALL would take another call's kind."""
        for c in ("PRINCIPAL_CALL=cdeadbeef0000 principal write --from f",
                  "export PRINCIPAL_CALL=cdeadbeef0000; principal view user all --out f",
                  "env PRINCIPAL_CALL=cdeadbeef0000 python3 tools/store/cli.py view user all --out f"):
            out = self.ev("pre", tool_name="Bash", tool_input={"command": c}, agent_id="ag1",
                          agent_type="general-purpose")
            self.assertTrue(self.deny(out), c)
            self.assertTrue(self.deny(self.ev("pre", tool_name="Bash", tool_input={"command": c})), c)


class T2cRegistryHome(unittest.TestCase):
    """F1: the plugin's registry keeps state.json with its own keys; with no store_id no store is here."""

    def test_registry_state_json_silent(self):
        tmp = tempfile.mkdtemp(prefix="principal-reg-")
        try:
            with open(os.path.join(tmp, "state.json"), "w") as fh:
                json.dump({"projects": {"p1": {}}, "require_mount": False, "served_root": "/x", "sittings": {}}, fh)
            env = dict(os.environ, PRINCIPAL_HOME=tmp)
            self.assertFalse(hook.store_here(tmp))
            for ev, extra in (("pre", {"tool_name": "Bash", "tool_input": {"command": "principal write --from f"}}),
                              ("post", {"tool_name": "Bash", "tool_input": {"command": "principal lines"}}),
                              ("failure", {"tool_name": "Bash", "tool_input": {"command": "principal lines"}}),
                              ("prompt", {"prompt": "hi"}), ("stop", {"stop_hook_active": False}),
                              ("start", {"source": "startup"}), ("start", {"source": "compact"})):
                code, text = hook.main(ev, json.dumps({"session_id": S, **extra}), env)
                self.assertEqual((code, text), (0, None), (ev, extra))
            self.assertEqual(sorted(os.listdir(tmp)), ["state.json"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class T3Kill(Base):
    def test_kill_before_commit(self):
        for p, out in self.both(lambda: "principal write --from %s" % self.own_payload(), fault="kill_before_commit"):
            self.assertIn("STORE FAULT", self.words(out))
            self.assertIn("died before its commit", self.words(out))
        # told once
        self.assertNotIn("died before", self.words(self.ev("prompt")))

    def test_a_recorder_s_killed_write_is_sent_again_as_the_hook_says(self):
        """The helper is gone with its call; the sitting's own session runs the command the words hold, and no helper may."""
        self.run_call("principal write --from %s" % self.node_payload(), fault="kill_before_commit", agent_id="rec-1",
                      agent_type="principal:recorder", post=False)
        w = self.words(self.ev("prompt"))
        self.assertIn("died before its commit", w)
        self.assertIn("(from the sitting's own session, with no payload; no other helper's)", w)
        again = re.search(r"`(principal write --retry a[0-9a-f]{12})`", w).group(1)
        p, _ = self.run_call(again, agent_id="cmp-1", agent_type="principal:comparer", tuid="h1")
        self.assertIn("resend-not-yours", p.stderr.decode())
        p, out = self.run_call(again, tuid="m1")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("STORE", self.words(out))
        c = sqlite3.connect(paths.db(self.h))
        try:
            self.assertEqual(c.execute("SELECT t.actor, t.session FROM node n JOIN txn t ON t.seq=n.seq WHERE n.id LIKE 'alpha%'").fetchall(),
                             [("recorder", S)])
        finally:
            c.close()
        self.assertEqual(journal.lines(S, home=self.h), [])

    def test_kill_after_commit_struck(self):
        for p, out in self.both(lambda: "principal write --from %s" % self.own_payload(), fault="kill_after_commit"):
            self.assertNotIn("STORE FAULT", self.words(out))
        self.assertEqual([r for r in journal.lines(S, home=self.h) if r["kind"] == "sitting"], [])
        self.assertTrue(any(r.get("by") == "hook found it landed"
                            for r in journal.lines(S, open_only=False, home=self.h)))

    def test_plain_write_no_fault(self):
        for p, out in self.both(lambda: "principal write --from %s" % self.own_payload()):
            self.assertIn('"ok"', p.stdout.decode())
            self.assertNotIn("STORE", self.words(out))


class T4Failed(Base):
    def test_lock_wait_failed(self):
        c = sqlite3.connect(paths.db(self.h), isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        try:
            for p, out in self.both(lambda: "principal write --from %s" % self.own_payload(), busy=200):
                self.assertIn("STORE FAULT", self.words(out))
                self.assertIn("failed", self.words(out))
        finally:
            c.execute("ROLLBACK")
            c.close()

    def test_never_started_no_line(self):
        out = self.ev("pre", tool_name="Bash", tool_input={"command": "principal write --from x"}, tool_use_id="tn")
        cmd = out["hookSpecificOutput"]["updatedInput"]["command"]
        post = self.ev("post", tool_name="Bash", tool_input={"command": cmd}, tool_use_id="tn")
        self.assertIn("never started", self.words(post))

    def test_command_not_found(self):
        for p, out in self.both(lambda: "principal write --from %s" % self.own_payload(), path=False):
            self.assertIn("never started", self.words(out))

    def test_read_never_flagged(self):
        p, out = self.run_call("principal lines")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("STORE", self.words(out))


class T5Owed(Base):
    def seed(self):
        p, _ = self.run_call("principal write --from %s" % self.payload(
            {"op": "row", "table": "line", "key": {"id": "beta"}, "fields": {"state": "open"}}))
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_stale_and_refused_owed_at_stop(self):
        self.seed()
        stale = lambda: "principal write --from %s" % self.payload(  # noqa: E731
            {"op": "row", "table": "line", "key": {"id": "beta"}, "if_seq": 1, "fields": {"state": "x"}})
        refused = lambda: "principal write --from %s" % self.payload(  # noqa: E731
            {"op": "row", "table": "line", "key": {"id": "beta"}, "fields": {"state": "x"}})
        for mk in (stale, refused):
            for p, out in self.both(mk):
                self.assertNotIn("STORE", self.words(out))
        st = self.ev("stop", stop_hook_active=False)
        self.assertEqual(st.get("decision"), "block")
        self.assertEqual(st["reason"].count("STORE OWED"), 4)
        self.assertIn("stale", st["reason"])
        self.assertIn("refused", st["reason"])
        self.assertEqual(self.ev("stop", stop_hook_active=True), {})

    def test_withdrawn_says_nothing(self):
        self.seed()
        p, _ = self.run_call("principal write --from %s" % self.payload(
            {"op": "row", "table": "line", "key": {"id": "beta"}, "if_seq": 1, "fields": {"state": "x"}}))
        aid = [r for r in journal.lines(S, home=self.h) if r["state"] == "stale"][0]["id"]
        p, out = self.run_call("principal withdraw %s 'given up'" % aid)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.ev("stop", stop_hook_active=False), {})

    def landed(self):
        """A failed line whose write is in the store all the same: a withdrawal finds it landed."""
        p, _ = self.run_call("principal write --from %s" % self.own_payload())
        self.assertEqual(p.returncode, 0, p.stderr)
        c = core.open_store(self.h, "ro")
        aid = c.execute("SELECT client_id FROM txn ORDER BY seq DESC LIMIT 1").fetchone()[0]
        c.close()
        J = journal.journal(self.h)
        J.set(J.find(aid)[0], state="failed", told=1, by=None, pid=None)
        return aid

    def test_a_withdrawal_that_found_its_line_landed(self):
        aid = self.landed()
        p, _ = self.run_call("principal withdraw %s 'given up'" % aid, post=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(journal.journal(self.h).find(aid)[1]["by"], "withdraw found it landed")
        self.assertEqual(self.ev("stop", stop_hook_active=False), {})

    def test_a_withdrawal_that_never_ran(self):
        aid = self.landed()
        tin = {"command": "principal withdraw %s 'given up'" % aid}
        J = journal.journal(self.h)
        i = J.find(aid)[0]
        for n, kw in enumerate((
                {}, {"state": "struck", "by": "retry found it landed", "at": "2999-01-01T00:00:00.000Z"},
                {"state": "struck", "by": "withdraw found it landed", "at": "2000-01-01T00:00:00.000Z"},
                {"state": "struck", "by": "withdraw found it landed", "at": "2999-01-01T00:00:00.000Z", "session": "s-other"})):
            self.ev("pre", tool_name="Bash", tool_input=tin, tool_use_id="tw%d" % n, cwd=self.work)
            J.set(i, **kw)
            with self.subTest(kw=kw):
                self.assertIn("never started", self.words(self.ev("stop", stop_hook_active=False)))

    def test_two_withdrawals_one_of_which_never_ran(self):
        """One struck line answers for one withdrawal: for the one that struck it, before or after the other."""
        for first in (True, False):
            with self.subTest(never_ran_first=first):
                aid, tuid = self.landed(), "never-%s" % first
                never = lambda: self.ev("pre", tool_name="Bash", tool_input={  # noqa: E731
                    "command": "principal withdraw %s 'given up'" % aid}, tool_use_id=tuid, cwd=self.work)
                if first:
                    never()
                    time.sleep(0.005)
                p, _ = self.run_call("principal withdraw %s 'given up'" % aid, post=False)
                self.assertEqual(p.returncode, 0, p.stderr)
                if not first:
                    time.sleep(0.005)
                    never()
                said = self.words(self.ev("stop", stop_hook_active=False))
                self.assertEqual(said.count("never started"), 1, said)
                mine = [c for c in journal.calls(self.h).read() if c and c.get("command") == "principal withdraw %s" % aid][-2:]
                self.assertIn("call %s " % mine[0 if first else 1]["call"], said)

    def test_two_withdrawals_that_both_landed(self):
        ck = object.__new__(hook.Check)
        w = [{"call": "c%d" % n, "session": S, "at": str(n), "command": "principal withdraw"} for n in range(1, 5)]
        ck.calls = w
        struck = lambda at: {"id": "a" + at, "session": S, "call": "old", "state": "struck", "at": at,  # noqa: E731
                             "by": "withdraw found it landed"}
        ck.lines = [struck("6"), struck("5"), {"id": "b", "session": S, "call": "c4", "state": "withdrawn", "at": "7"}]
        self.assertEqual([ck.started(c) for c in w], [False, True, True, True])

    def test_a_struck_line_answers_for_its_own_withdrawal_alone(self):
        ck = object.__new__(hook.Check)
        ck.calls = None
        ck.lines = [{"id": "a1", "session": S, "call": "c0", "state": "struck", "by": "withdraw found it landed", "at": "2"}]
        for command, want in (("principal withdraw", True), ("principal withdraw a1", True), ("principal withdraw a2", False),
                              ("principal write", False), ("principal show; principal withdraw", True)):
            self.assertEqual(ck.started({"call": "c1", "session": S, "at": "1", "command": command}), want, command)


class T5bWhoseLine(Base):
    """What a line that waits says, by the kind that made the write: `made_by` where the line has it, else `kind`."""

    PLANTED = "node zeta-hidden moved; read again"

    def line(self, state, kind, made_by=None):
        self.n += 1
        r = {"id": "awho%09d" % self.n, "session": S, "pid": 1, "pstart": "0", "at": journal.now(), "call": "cW", "actor": "main",
             "kind": kind, "state": state, "payload": None, "seq": None, "cause": self.PLANTED}
        journal.journal(self.h).claim(dict(r, made_by=made_by) if made_by else r)
        return r["id"]

    def said(self, aid):
        got = [ln for ln in self.words(self.ev("stop", stop_hook_active=False)).splitlines() if aid in ln]
        self.assertEqual(len(got), 1, got)
        return got[0]

    def test_an_ai_side_s_cause_is_not_said(self):
        for state in ("stale", "refused"):
            for kind, made in [(k, m) for k in ("ai-recorder", "comparer", "reviewer", "ai-work") for m in (None, k)] + [
                    ("sitting", "ai-recorder"), ("sitting", "comparer"), ("principal", "ai-work")]:
                self.assertNotIn("zeta-hidden", self.said(self.line(state, kind, made)), (state, kind, made))
            for kind, made in (("sitting", None), ("sitting", "sitting"), ("recorder", None), ("sitting", "recorder"), ("dictate", None),
                               ("ai-recorder", "sitting")):
                self.assertIn(self.PLANTED, self.said(self.line(state, kind, made)), (state, kind, made))

    def test_a_recorder_s_stale_line_asks_a_new_job(self):
        for kind, made in (("recorder", None), ("recorder", "recorder"), ("sitting", "recorder"), ("ai-recorder", None), ("sitting", "ai-recorder")):
            aid = self.line("stale", kind, made)
            said = self.said(aid)
            self.assertTrue(said.endswith("; `principal withdraw %s REASON`, then a new record job with the ops made anew" % aid), said)
            self.assertNotIn("--retry", said)

    def test_a_line_nobody_can_send_again_offers_no_resend(self):
        for kind, made in (("comparer", None), ("comparer", "comparer"), ("reviewer", None), ("sitting", "reviewer")):
            for state in ("stale", "refused"):
                aid = self.line(state, kind, made)
                self.assertEqual(self.said(aid), "STORE OWED: attempt %s (by %s, call cW) %s; nobody can send it again: the sitting's own "
                                 "session runs `principal withdraw %s REASON`, then gives the job again" % (aid, kind, state, aid))
            for state in ("open", "failed"):                    # dead before its commit, or failed
                said = self.said(self.line(state, kind, made))
                self.assertNotIn("--retry", said)
                self.assertIn("the sitting's own session runs `principal withdraw ", said)
        aid = self.line("stale", "comparer", "comparer")        # and what is said can be done
        core.withdraw(aid, "a made-up reason", Actor(kind="sitting", session=S), home=self.h)
        self.assertNotIn(aid, json.dumps(self.ev("stop", stop_hook_active=False)))

    def test_every_other_line_says_what_it_said(self):
        for state, kind, made in (("stale", "sitting", None), ("stale", "sitting", "sitting"), ("refused", "recorder", None),
                                  ("refused", "sitting", "recorder"), ("stale", "dictate", None)):
            aid = self.line(state, kind, made)
            self.assertEqual(self.said(aid), "STORE OWED: attempt %s (by %s, call cW) %s: %s; read again, then `principal write --retry %s`, "
                             "or `principal withdraw %s REASON`" % (aid, kind, state, self.PLANTED, aid, aid)
                             + (" (from the sitting's own session, with no payload; no other helper's)" if "recorder" in (kind, made)
                                else " (sent again by kind dictate alone)" if kind == "dictate" else ""))

    def test_a_write_its_maker_may_not_make_offers_no_resend(self):
        """A right's refusal comes again at each retry: the words give the way that lands, and it is the program's own cause
        they are read from."""
        p, out = self.run_call("principal write --from %s" % self.node_payload())
        r = [r for r in journal.lines(S, home=self.h) if r["state"] == "refused"][-1]
        with self.assertRaisesRegex(core.Refused, "may not write user"):                    # no retry lands
            core.write(None, Actor(kind="sitting", session=S), retry=r["id"], home=self.h)
        J = journal.journal(self.h)
        J.set(J.find(r["id"])[0], pid=1, pstart="0")                                          # the retry was made in this process
        said = self.said(r["id"])
        self.assertTrue(said.endswith("; it cannot land as it is: `principal withdraw %s REASON`, then give the ops to a record job" % r["id"]), said)
        self.assertNotIn("--retry", said)
        core.withdraw(r["id"], "a made-up reason", Actor(kind="sitting", session=S), home=self.h)
        self.assertEqual(self.ev("stop", stop_hook_active=False), {})
        for kind, sides, end in (("sitting", "user", "give the ops to a record job"), ("sitting", "ai or user", "give the ops to a record job"),
                                 ("sitting", "ai", "leave the ops to a kind that may write them"), ("dictate", "ai", "leave the ops to a kind that may write them"),
                                 ("recorder", "ai", "leave the ops to a kind that may write them")):
            with mock.patch.object(type(self), "PLANTED", "kind %r may not write %s" % (kind, sides)):
                said = self.said(self.line("refused", kind, kind))
            self.assertTrue(said.endswith("REASON`, then " + end), said)
            self.assertNotIn("--retry", said)
        with mock.patch.object(type(self), "PLANTED", "the words \"kind 'x' may not write user\" stand in a row"):
            self.assertIn("--retry", self.said(self.line("refused", "sitting", "sitting")))  # another cause that holds the words

    def test_a_recorder_s_line_of_another_session_is_not_offered_to_this_one(self):
        """Its own session's main thread alone stands in for the recorder."""
        for state in ("refused", "failed", "open"):
            for made in ("recorder", "ai-recorder"):
                aid = self.line(state, made, made)
                there = [ln for ln in self.words(self.ev("start", session_id="sess-9", source="startup")).splitlines() if aid in ln]
                self.assertEqual(len(there), 1, (state, made))
                self.assertIn("this session cannot send it again: `principal withdraw %s REASON`" % aid, there[0])
                self.assertNotIn("--retry", there[0])
        aid = self.line("refused", "sitting", "sitting")            # a sitting sends a sitting's
        there = [ln for ln in self.words(self.ev("start", session_id="sess-8", source="startup")).splitlines() if aid in ln]
        self.assertIn("--retry", there[0])
        for made, other, want in (("recorder", True, 0), ("recorder", False, 1), ("comparer", False, 0), ("sitting", True, 1)):
            said = hook._fault_line({"id": aid, "kind": made, "state": "unconfirmed"}, "landed, not confirmed", other)
            self.assertEqual("--retry" in said, bool(want), said)
            self.assertEqual("settled by itself" in said, not want, said)

    def test_no_payload_is_named_of_a_line_nobody_sends_again(self):
        for made in ("comparer", "reviewer"):
            r = {"id": "awho1", "kind": made, "made_by": made, "state": "stale", "payload": "/made/up.json"}
            self.assertNotIn("payload", hook._owed_line(r))
            self.assertNotIn("payload", hook._fault_line(dict(r, state="open"), "died before its commit"))
        self.assertIn("payload /made/up.json", hook._owed_line(dict(r, made_by="recorder")))

    def test_a_line_with_no_ops_asks_its_command_again(self):
        """A bare retry of an undo's line that did not land is refused, and it is not offered."""
        me, J = Actor(kind="sitting", session=S), journal.journal(self.h)
        with self.assertRaises(core.Refused):
            core.undo(999999, me, home=self.h)
        i, r = next((i, r) for i, r in enumerate(J.read()) if r and r["state"] == "refused")
        with self.assertRaisesRegex(core.Refused, "no ops"):
            core.write(None, me, retry=r["id"], home=self.h)
        words = "; it is not sent again: `principal withdraw %s REASON`, then, if it is still wanted, `principal undo 999999` again" % r["id"]
        for state in ("refused", "stale", "failed", "open"):
            J.set(i, state=state, pid=1, pstart="0", told=None)
            said = self.said(r["id"])
            self.assertTrue(said.endswith(words), (state, said))
            self.assertNotIn("--retry", said.replace(str(J.read()[i].get("cause")), ""))
        core.withdraw(r["id"], "a made-up reason", me, home=self.h)
        for state in ("refused", "stale", "failed"):            # a write's own payload is sent again
            aid = self.line(state, "sitting", "sitting")
            with open(paths.payload_file(aid, self.h), "w") as fh:
                json.dump({"ops": []}, fh)
            J.set(J.find(aid)[0], payload=paths.payload_file(aid, self.h))
            self.assertIn("`principal write --retry %s`" % aid, self.said(aid))
        for state, payload in (("refused", {"done": 3}), ("failed", None)):
            aid = self.line(state, "sitting", "sitting")
            i, _ = J.find(aid)
            with open(paths.payload_file(aid, self.h), "w") as fh:
                json.dump(payload, fh)
            J.set(i, payload=paths.payload_file(aid, self.h) if payload else "withheld: sealed")
            said = self.said(aid)
            self.assertTrue(said.endswith("its own command again"), said)
            self.assertNotIn("--retry", said)

    def test_an_unreadable_line_sends_no_one_to_the_journal(self):
        self.assertNotIn("and the journal file", hook._fault_line({"id": None, "state": "unreadable"}, "unreadable"))


class T6Unreadable(Base):
    def test_store_unreadable(self):
        for piped in ("", " | tail -1"):                   # lines no Post has told yet
            self.run_call("principal write --from %s%s" % (self.own_payload(), piped), fault="kill_before_commit",
                          post=False)
        os.chmod(paths.db(self.h), 0)
        out = self.ev("prompt")
        self.assertIn("died before its commit", self.words(out))
        self.assertIn("store unreadable", self.words(out))
        os.chmod(paths.db(self.h), 0o600)
        os.remove(paths.db(self.h))
        p, out = self.run_call("principal write --from %s" % self.own_payload())
        self.assertIn("STORE FAULT", self.words(out))
        self.assertIn("store unreadable", self.words(out))

    def test_journal_unreadable(self):
        os.chmod(paths.journal_bin(self.h), 0)
        out = self.ev("prompt")
        self.assertIn("STORE FAULT: journal unreadable", self.words(out))
        os.chmod(paths.journal_bin(self.h), 0o600)
        self.assertNotIn("STORE FAULT", self.words(self.ev("prompt")))


class T7DeadSession(Base):
    def test_dead_session_line_at_next_start(self):
        p, out = self.run_call("principal write --from %s | tail -1" % self.own_payload(), fault="kill_before_commit",
                               post=False)
        st = self.ev("start", session_id="sess-2", source="startup")
        self.assertIn("Another session", self.words(st))
        self.assertIn("died before its commit", self.words(st))

    def test_other_live_sessions_fault_not_taken(self):
        """F2: a start names another session's failed line but never marks it told; its writer still hears it."""
        J = journal.journal(self.h)
        J.claim({"id": "afail00000001", "session": "sess-A", "pid": 1, "pstart": "0", "at": journal.now(),
                 "call": "cA", "actor": "main", "kind": "sitting", "state": "failed", "payload": None, "seq": None,
                 "cause": "made-up failure"})
        st = self.ev("start", session_id="sess-B", source="resume")
        self.assertIn("afail00000001", self.words(st))
        self.assertIn("afail00000001", self.words(self.ev("start", session_id="sess-C", source="resume")))
        own = self.ev("failure", session_id="sess-A", tool_use_id="zz", tool_name="Bash",
                      tool_input={"command": "ls"})
        self.assertIn("afail00000001", self.words(own))
        self.assertNotIn("afail00000001", self.words(self.ev("prompt", session_id="sess-A")))

    def test_dead_session_never_started_and_none(self):
        self.assertNotIn("STORE", self.words(self.ev("start", session_id="sess-2", source="startup")))
        journal.record_call({"session": "sess-0", "kind": "sitting", "writes": True, "command": "principal write",
                             "at": "2000-01-01T00:00:00.000Z"}, home=self.h)
        st = self.ev("start", session_id="sess-3", source="startup")
        self.assertIn("never started", self.words(st))
        self.assertNotIn("never started", self.words(self.ev("start", session_id="sess-4", source="startup")))


class T9Subprocess(Base):
    def test_each_event_as_subprocess(self):
        for ev, extra in (("post", {"tool_name": "Bash", "tool_input": {"command": "ls"}}),
                          ("failure", {"tool_name": "Bash", "tool_input": {"command": "ls"}}),
                          ("prompt", {"prompt": "hi"}), ("stop", {"stop_hook_active": False}),
                          ("start", {"source": "resume"})):
            p = subprocess.run([BIN, "hook", ev], input=json.dumps({"session_id": S, **extra}).encode(),
                               capture_output=True, env=self.env, timeout=60)
            self.assertEqual(p.returncode, 0, (ev, p.stderr))
            if ev == "prompt":      # wave 3: a role with a stored view and no transcript gets the view whole
                self.assertIn(b"view sent whole: no transcript path", p.stdout, (ev, p.stdout))
                self.assertRegex(p.stdout, rb"\[view A-001 seq \d+ sha [0-9a-f]{8}\]")
                continue
            self.assertEqual(p.stdout.strip(), b"", (ev, p.stdout))

    def test_no_store_silent(self):
        env = dict(self.env, PRINCIPAL_HOME=os.path.join(self.tmp, "none"))
        p = subprocess.run([BIN, "hook", "pre"], input=json.dumps(
            {"session_id": S, "tool_name": "Bash", "tool_input": {"command": "principal init"}}).encode(),
            capture_output=True, env=env, timeout=60)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, b""))


class T10View(Base):
    def test_start_then_role_delivers_view(self):
        S2 = "sess-r"
        core.write([{"op": "node", "id": "omega", "root": True, "side": "user", "fields": {"question": "omega?"}}],
                   Actor(kind="principal", session="terminal", terminal=True), home=self.h)
        self.ev("start", session_id=S2, source="startup")
        pre = self.ev("pre", session_id=S2, tool_name="Bash", tool_input={"command": "principal role sitting"},
                      tool_use_id="tr")
        cmd = pre["hookSpecificOutput"]["updatedInput"]["command"]
        env = dict(self.env, PATH=os.path.dirname(BIN) + os.pathsep + os.environ["PATH"])
        p = subprocess.run(["/bin/sh", "-c", cmd], capture_output=True, env=env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = self.ev("post", session_id=S2, tool_name="Bash", tool_input={"command": cmd}, tool_use_id="tr")
        self.assertRegex(self.words(out), r"\[view A-001 seq \d+ sha [0-9a-f]{8}\]")
        self.assertNotIn("STORE FAULT", self.words(out))


def denied(out):
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"


class T11Kind(Base):
    """CONTRACT section 2, the kind of a call: by `agent_id`; the main thread's by its role act, whatever its type."""

    def kind(self, session=S, **kw):
        out = self.ev("pre", session_id=session, tool_name="Bash", tool_input={"command": "principal lines"},
                      cwd=self.work, **kw)
        cid = out["hookSpecificOutput"]["updatedInput"]["command"].split("=", 1)[1].split(";")[0]
        return journal.find_call(cid, home=self.h)["kind"]

    def test_the_interviewer_is_sitting_after_its_role_act(self):
        me = Actor(kind=None, session="sess-i")
        core.open_epoch(me, "startup", home=self.h)
        for agent_type in ("principal:interviewer", None):
            self.assertIsNone(self.kind("sess-i", agent_type=agent_type))
        view.role_act(me, "sitting", home=self.h)
        for agent_type in ("principal:interviewer", None, "principal:recorder"):
            self.assertEqual(self.kind("sess-i", agent_type=agent_type), "sitting", agent_type)

    def test_a_helper_by_its_agent_file(self):
        self.assertEqual(self.kind(agent_id="ag1", agent_type="principal:recorder"), "recorder")
        for name in ("carry", "import", "principal", "interviewer"):
            for agent_type in ("principal:" + name, name):
                self.assertIsNone(self.kind(agent_id="ag1", agent_type=agent_type), agent_type)
        self.assertIsNone(self.kind(agent_id="ag1"))             # a helper of no type never takes the main thread's

    def test_a_role_row_never_gives_the_reserved_kinds(self):
        for name in hook.NEVER_GIVEN:
            c = sqlite3.connect(paths.db(self.h))
            c.execute("UPDATE session_role SET kind=? WHERE session=?", (name, S))
            c.commit()
            c.close()
            self.assertIsNone(self.kind(), name)


class T12ProgramNotText(Base):
    """G2: the program run is judged, not the text."""

    def pre(self, command, tool="Bash", agent_id=None, **tin):
        return self.ev("pre", tool_name=tool, tool_input={"command": command, **tin}, cwd=self.work,
                       agent_id=agent_id)

    def test_text_passes(self):
        for c in ('git commit -m "make principal write safe"', 'rg "principal undo" docs; ls',
                  "grep -rn PRINCIPAL_CALL tools", "echo 'principal write; principal undo 3'",
                  "cat > n.md <<'EOF'\nthen run principal write\nand PRINCIPAL_CALL=x principal hook start\nEOF\nls",
                  "ls # principal undo 3", "git add bin/principal", "env -u PRINCIPAL_CALL python3 -m unittest x"):
            self.assertEqual(self.pre(c), {}, c)

    def test_a_payload_may_name_commands(self):
        c = "principal write <<'EOF' | tail -1\n{\"ops\": [\"`principal undo 3` it's PRINCIPAL_CALL=\"]}\nEOF"
        out = self.pre(c)
        self.assertFalse(denied(out), out)
        self.assertRegex(out["hookSpecificOutput"]["updatedInput"]["command"], r"^PRINCIPAL_CALL=c\w+ principal write <<")

    def test_text_that_is_run_is_judged(self):
        for c in ("sh -c 'principal write --from a'", "echo 'principal write --from a' | sh", "bash <<EOF\nprincipal undo 3\nEOF",
                  "eval \"principal undo 3\"", "echo 3 | xargs principal undo", "x=$(principal undo 3)", "`principal undo 3`",
                  "(principal undo 3)", "if true; then principal undo 3; fi", "cat <<EOF\n$(principal undo 3)\nEOF",
                  "timeout 9 principal undo 3", "env principal undo 3", "echo \"$(principal undo 3)\"",
                  "ls 'open; principal undo 3", "pri\"ncipal\" lines; prin\\cipal undo 3", "echo `ls a` `principal undo 3`",
                  "principal write --from a; echo \"$(principal undo 3)\""):
            self.assertTrue(denied(self.pre(c)), c)

    def test_the_denial_of_text_says_what_to_do_with_prose(self):
        words = "If this is text and no command, put it in a file and run the file."
        for c, said in (("sh -c 'principal write --from a'", True), ("bash <<EOF\nprincipal undo 3\nprincipal write\nEOF", True),
                        ("sh -c 'principal $X'", True), ("true; principal undo 3", False), ("env principal undo 3", False)):
            out = self.pre(c)
            self.assertTrue(denied(out), c)
            self.assertEqual(words in out["hookSpecificOutput"]["permissionDecisionReason"], said, c)

    def test_the_call_id_given_is_refused(self):
        for c in ("sh -c 'PRINCIPAL_CALL=c1 principal lines'", "PRINCIPAL\"_CALL\"=c1; export PRINCIPAL\"_CALL\"=c1; principal lines",
                  "read PRINCIPAL_CALL < f; principal lines", "for PRINCIPAL_CALL in c1; do principal lines; done",
                  "echo ${PRINCIPAL_CALL:=c1}; principal lines", "python3 -c 'import os; os.environ[\"PRINCIPAL_CALL\"]=\"c1\"'"):
            self.assertTrue(denied(self.pre(c)), c)

    def test_the_hook_run_is_refused(self):
        for c in ("timeout 9 principal hook start < f", "python3 -m store.hook start < f", "sh -c 'principal hook start'"):
            self.assertTrue(denied(self.pre(c)), c)
        self.assertEqual(self.pre("grep -n 'hook.py start' docs"), {})

    def test_a_command_not_written_out(self):
        for c in ("W=undo; principal $W 3", "principal $(echo undo) 3", "principal \"$@\""):
            self.assertTrue(denied(self.pre(c)), c)

    def test_every_writing_command_first_and_alone(self):
        """INV-checks gap 2: `roles.write_act` says which."""
        from store import roles
        for w in sorted(roles.JOURNALED | roles.ALONE) + ["switch flip", "switch discard"]:
            for c in ("ls; principal %s x" % w, "principal %s x; principal done 1" % w):
                self.assertTrue(denied(self.pre(c)), c)
        self.assertFalse(denied(self.pre("ls; principal switch check")))

    def test_background_write_refused(self):
        for c in ("principal write --from a", "principal done 3 | tail -1", "principal backup"):
            self.assertTrue(denied(self.pre(c, run_in_background=True)), c)
            self.assertTrue(denied(self.pre(c, tool="Monitor")), c)
            self.assertTrue(denied(self.pre(c + " &")), c)
            self.assertTrue(denied(self.pre(c + " && ls &")), c)
            self.assertFalse(denied(self.pre(c)), c)
        self.assertFalse(denied(self.pre("principal write --from a; sleep 9 &")))
        for tool in ("Bash", "Monitor"):                         # a read may, and has its call id
            out = self.pre("principal lines", tool=tool, run_in_background=True)
            self.assertIn("export PRINCIPAL_CALL=", out["hookSpecificOutput"]["updatedInput"]["command"])

    def test_the_id_stands_at_the_command(self):
        out = self.pre("# a note\nprincipal done 3")
        self.assertRegex(out["hookSpecificOutput"]["updatedInput"]["command"],
                         r"^# a note\nPRINCIPAL_CALL=c[0-9a-f]{12} principal done 3$")


class T13Paths(Base):
    """INV-hooks 7 and 8: every tool that names a path, and each way a `cd` makes one relative."""

    def test_each_tool_of_the_matcher(self):
        sd, db = paths.store_dir(self.h), paths.db(self.h)
        for tool, tin in (("Read", {"file_path": db}), ("Edit", {"file_path": db}), ("Write", {"file_path": db}),
                          ("MultiEdit", {"file_path": db}), ("NotebookEdit", {"notebook_path": sd + "/n.ipynb"}),
                          ("Grep", {"pattern": "x", "path": sd}), ("Grep", {"pattern": "x", "path": self.h, "glob": "store/*"}),
                          ("Glob", {"pattern": "*", "path": sd}), ("Glob", {"pattern": sd + "/*"}),
                          ("Glob", {"pattern": "store/**/*", "path": self.h}), ("Glob", {"pattern": self.h + "/st*/*.db"}),
                          ("Glob", {"pattern": "**/principal.db", "path": self.tmp}),
                          ("Monitor", {"command": "tail -f " + db}), ("Bash", {"command": "cat " + db})):
            for agent in (None, "ag1"):
                out = self.ev("pre", tool_name=tool, tool_input=tin, cwd=self.work, agent_id=agent)
                self.assertTrue(denied(out), (tool, tin, agent))
        for tool, tin in (("Glob", {"pattern": "**/*.py", "path": self.tmp}), ("Glob", {"pattern": "*", "path": self.h}),
                          ("Grep", {"pattern": "principal.db", "path": self.work, "glob": "*.py"}),
                          ("Monitor", {"ws": {"url": "wss://made.up"}})):
            self.assertEqual(self.ev("pre", tool_name=tool, tool_input=tin, cwd=self.work), {}, (tool, tin))

    def test_no_session_reads_a_saved_payload_or_the_journal(self):
        """A saved payload holds a write of either side whole, and the journal every kind's causes."""
        aid = "a0123456789ab"
        pd, pf, jb = paths.payload_dir(self.h), paths.payload_file(aid, self.h), paths.journal_bin(self.h)
        with open(pf, "w") as fh:
            fh.write("{}")
        link = os.path.join(self.work, "link")
        os.symlink(pd, link)
        calls = [(tool, {"file_path": p}) for tool in ("Read", "Write", "Edit") for p in (pf, pd + "/x", jb, link + "/x")]
        calls += [("Bash", {"command": c}) for c in (
            "cat " + pf, "cat %s/x" % pd, "ls " + pd, "cp %s ." % jb, "cat link/x", "cat ../home/payload/x",
            "strings $PRINCIPAL_HOME/journal.bin", "cat ${PRINCIPAL_HOME}/payload/x", "cd %s && cat payload/x" % self.h,
            "cd %s/payload; cat x" % self.h, "cat %s/pay*/*" % self.h, "cat %s/j*.bin" % self.h, "cat %s/**/payload/*" % self.tmp,
            "cd $(echo x) && cat journal.bin", "cd $(echo x) && cat payload/%s.json" % aid, "cd $(echo x) && cat %s.json" % aid,
            "echo x > %s/x" % pd, "principal write --from " + pf)]
        calls += [("Grep", {"pattern": "x", "path": pd}), ("Grep", {"pattern": "x", "path": self.h, "glob": "payload/*"}),
                  ("Glob", {"pattern": pd + "/*"}), ("Glob", {"pattern": "**/payload/*", "path": self.h})]
        for kind in (None, "general-purpose") + tuple("principal:" + k for k in sorted(roles.KINDS)):
            for agent in (None, "ag1"):
                for tool, tin in calls:
                    out = self.ev("pre", tool_name=tool, tool_input=tin, cwd=self.work, agent_id=agent, agent_type=kind)
                    self.assertTrue(denied(out), (kind, agent, tool, tin))
        # as a helper's bare names, where no path is written: run by an interpreter
        for c in ("python3 -c \"open('%s/x')\"" % pd, "python3 -c \"open('journal.bin')\""):
            self.assertTrue(denied(self.ev("pre", tool_name="Bash", tool_input={"command": c}, cwd=self.work, agent_id="ag1",
                                           agent_type="principal:comparer")), c)

    def search(self, tool, tin, cwd=None, agent=None):
        return denied(self.ev("pre", tool_name=tool, tool_input=tin, cwd=cwd or self.work, agent_id=agent))

    def test_a_search_over_the_home_is_refused(self):
        """It names no file of the store's and would print the saved payloads: the home whole, and what is above it."""
        h, up = self.h, self.tmp
        link = os.path.join(self.work, "to-home")
        os.symlink(h, link)
        calls = [("Grep", {"pattern": "x", "path": p}, None) for p in (h, h + "/", up, link, "../home", "..")]
        calls += [("Grep", {"pattern": "x"}, h), ("Grep", {"pattern": "x", "path": h, "glob": "*.json"}, None),
                  ("Grep", {"pattern": "x", "path": h, "type": "json"}, None), ("Grep", {"pattern": "x", "path": h, "glob": "*.{py,json}"}, None)]
        calls += [("Bash", {"command": c}, None) for c in (
            "grep -r x " + h, "grep -rn x %s/" % h, "grep -R x " + up, "grep -inr -A 3 x " + h, "grep --recursive -e x " + h, "egrep -r x " + h,
            "grep -d recurse x " + h, "grep -r x ../home", "grep -r x $PRINCIPAL_HOME", "cd %s && grep -r x" % h, "cd %s; grep -rl x ." % h,
            "D=%s; grep -r x $D" % h, "grep -r --include '*.json' x " + h, "rg x " + h, "rg -t json x " + h, "cd %s && rg x" % h, "ag x " + h,
            "git grep --no-index x " + h, "timeout 9 grep -r x " + h, "sh -c 'grep -r x %s'" % h, "echo a | cat; (grep -r x %s | head)" % h,
            "find %s -type f -exec grep x {} +" % h, "find %s -type f | xargs grep x" % h, "grep -r x %s/ho*" % up, "grep -r x " + link)]
        for tool, tin, cwd in calls:
            for agent in (None, "ag1"):
                self.assertTrue(self.search(tool, tin, cwd, agent), (tool, tin, cwd, agent))
        self.assertTrue(self.search("Monitor", {"command": "grep -r x " + h}))

    def test_a_search_elsewhere_and_a_listing_stay_free(self):
        h, up = self.h, self.tmp
        os.makedirs(os.path.join(h, "switch"))
        os.makedirs(os.path.join(self.work, "home"))
        calls = [("Grep", {"pattern": h, "path": self.work}, None), ("Grep", {"pattern": "x"}, None), ("Grep", {"pattern": "x", "path": "home"}, None),
                 ("Grep", {"pattern": "x", "path": up, "glob": "*.py"}, None), ("Grep", {"pattern": "x", "path": up, "type": "py"}, None),
                 ("Grep", {"pattern": "x", "path": h + "/state.json"}, None), ("Grep", {"pattern": "x", "path": h + "/switch"}, None),
                 ("Glob", {"pattern": "*", "path": h}, None)]
        calls += [("Bash", {"command": c}, cwd) for c, cwd in (
            ("ls " + h, None), ("ls -la " + h, None), ("grep x %s/state.json" % h, None), ("grep x " + h, None), ("grep -r x .", None), ("grep -r x", None),
            ("grep -r / .", None), ("grep -rA 3 / .", None), ("grep -r -e x .", None), ("rg / .", None), ("grep -r x %s/switch" % h, None),
            ("cd %s && grep -r x ." % self.work, up), ("cd work && grep -r x", up), ("grep -r --include='*.py' x " + up, None),
            ("grep -r --exclude-dir=home x " + up, None), ("rg -t py x " + up, None), ("rg -g '*.py' x " + up, None), ("git grep x", up),
            ("find %s -maxdepth 1" % h, None), ("find %s -name '*.py' -exec grep x {} +" % up, None), ("echo grep -r x " + h, None),
            ("cd $(echo x) && grep -r x", None), ("stat %s | grep x" % h, None))]
        for tool, tin, cwd in calls:
            self.assertFalse(self.search(tool, tin, cwd), (tool, tin, cwd))

    def at_user_home(self):
        """A made-up user home: the store's under `.claude/principal`, and a directory `proj` beside it."""
        up = os.path.join(self.tmp, "u")
        h = os.path.join(up, ".claude", "principal")
        for d in (h, os.path.join(h, "store"), os.path.join(h, "payload"), os.path.join(up, "proj", "a"), os.path.join(up, ".claude", "projects")):
            os.makedirs(d, exist_ok=True)
        return up, dict(self.env, PRINCIPAL_HOME=h, HOME=up)

    def said(self, tool, tin, env, cwd):
        with mock.patch.dict(os.environ, {"HOME": env["HOME"], "PRINCIPAL_HOME": env["PRINCIPAL_HOME"]}):
            out = hook.pre({"tool_name": tool, "tool_input": tin, "cwd": cwd, "session_id": S, "tool_use_id": "t"}, env) or {}
        return (out.get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")

    def test_a_pattern_with_a_directory_part_is_read_against_the_home_s_path(self):
        up, env = self.at_user_home()
        for pat, kind, want in (
                (None, None, 1), ("proj/**", None, 0), ("proj/**/*.json", None, 0), ("proj/*", None, 0), ("/proj/**", None, 0), ("*/*.json", None, 0),
                ("{proj,src}/**", None, 0), ("{proj/**,*.md}", None, 0), ("**/proj/**", None, 0), ("**/*.py", None, 0), ("proj/a/*.db", None, 0),
                (".claude/projects/**", None, 0), ("!.claude/**", None, 0), ("!.claude", None, 0), ("*.py *.md", None, 0), ("*.py,*.md", None, 0),
                ("**", None, 1), ("**/*", None, 1), ("**/*.json", None, 1), ("*/principal/**", None, 1), (".claude/**", None, 1), (".CLAUDE/**", None, 1),
                ("{proj,.claude}/**", None, 1), ("{proj/**,*.json}", None, 1), ("!proj/**", None, 1), ("!*.json", None, 1), ("*.py *.json", None, 1),
                ("*.py,*.json", None, 1), (".claude/principal/pay*/*", None, 1), (".claude/*/payload/a1*", None, 1), ("!.claude/** *.json", None, 1),
                ("*.{py,json}", None, 1), ("*.{py,md}", None, 0),
                # where a glob lets a file in, ripgrep leaves the type aside
                ("*.json", "py", 1), ("proj/**", "json", 0), ("*.py", "json", 0), ("!*.md", "py", 0), ("!*.md", "json", 1), (None, "py", 0), (None, "json", 1)):
            tin = {"pattern": "x", "path": up, **({"glob": pat} if pat else {}), **({"type": kind} if kind else {})}
            self.assertEqual(bool(self.said("Grep", tin, env, up)), bool(want), (pat, kind))
        # one that leaves out is read from where the tool runs too: from elsewhere it leaves nothing out
        self.assertTrue(self.said("Grep", {"pattern": "x", "path": up, "glob": "!.claude/**"}, env, self.work))
        self.assertFalse(self.said("Grep", {"pattern": "x", "path": up, "glob": "!.claude"}, env, self.work))
        self.assertTrue(self.said("Grep", {"pattern": "x", "path": up, "glob": "u/.claude/**"}, env, self.tmp))

    def test_a_shell_search_s_patterns_too(self):
        up, env = self.at_user_home()
        for c, want in (
                ("rg --hidden -g 'proj/**' x", 0), ("rg --hidden -g '!.claude/**' x", 0), ("rg --hidden -g '.claude/**' x", 1), ("rg --hidden -g '!*.md' x", 1),
                ("rg --hidden -g '*.{py,md}' x", 0), ("rg --hidden -g '*.{py,json}' x", 1), ("rg --hidden -g '*.json' -t py x", 1),
                ("rg --hidden --regexp x", 1), ("rg --hidden --regexp x proj", 0), ("rg --hidden --file f ~", 1), ("rg --hidden --files", 1), ("cd proj && rg --hidden --file f ~", 1),
                ("cd proj && rg --hidden --files ~", 1), ("cd proj && rg --hidden x", 0), ("rg --hidden -g '*.py' -t json x", 0), ("ug --hidden x ~", 1),
                ("grep -r --include='proj/*' x .", 0), ("grep -r --include='*.{json,py}' x .", 1), ("grep -r --include='pay*/*' x .", 1),
                ("grep -r --exclude-dir=.claude x .", 0), ("grep -r x ~/*", 0), ("grep -r x ~/.c*", 1), ("grep -r x ~/{proj,.claude}", 1), ("grep -r x ~/{proj,src}", 0),
                ("find . -path './proj/*' -exec grep x {} +", 0), ("find . -not -path '*/.claude/*' -type f -exec grep x {} +", 0),
                ("find . ! -path './.claude/*' -exec grep x {} +", 0), ("find . -path ./.claude -prune -o -type f -exec grep x {} +", 0),
                ("find ~ -path ~/.claude -prune -o -type f -exec grep x {} +", 0), ("find ~ -not -path \"$HOME/.claude/*\" -exec grep x {} +", 0),
                ("find ~ -wholename ~/.claude/principal/journal.bin -exec grep x {} +", 1),
                ("find . -name node_modules -prune -o -type f -exec grep x {} +", 1), ("find . -name '*.py' -o -name '*.json' -exec grep x {} +", 1),
                ("find . -name '*.json' -path './proj/*' -exec grep x {} +", 0), ("find . -maxdepth 2 -type f -exec grep x {} +", 0),
                ("find . -maxdepth 4 -type f -exec grep x {} +", 1), ("find . -not -name '*.json' -exec grep x {} +", 1),
                ("find . -type f -ok grep x {} ';'", 1), ("find . -type f | parallel grep x", 1), ("find -L . -type f -exec grep x {} +", 1)):
            self.assertEqual(bool(self.said("Bash", {"command": c}, env, up)), bool(want), c)

    def test_with_no_store_on_the_machine_no_search_is_refused(self):
        up, env = self.at_user_home()
        h = env["PRINCIPAL_HOME"]
        calls = [("Grep", {"pattern": "x"}), ("Grep", {"pattern": "x", "path": up + "/.claude"}), ("Grep", {"pattern": "x", "path": "/"}),
                 ("Bash", {"command": "grep -r x ~"}), ("Bash", {"command": "rg --hidden x ~"}), ("Bash", {"command": "find ~ -type f | xargs grep x"}),
                 ("Bash", {"command": "rm -rf ~/.claude/principal"})]
        for tool, tin in calls:
            self.assertTrue(self.said(tool, tin, env, up), (tool, tin))
        os.rmdir(h + "/store")
        self.assertTrue(self.said("Grep", {"pattern": "x"}, env, up))                # the saved payloads alone stand
        os.rmdir(h + "/payload")
        with open(h + "/state.json", "w") as fh:                                     # the plugin's registry is no store
            fh.write("{}")
        for tool, tin in calls:
            self.assertEqual(self.said(tool, tin, env, up), "", (tool, tin))
        os.rmdir(up + "/.claude/projects")
        shutil.rmtree(up + "/.claude")
        for tool, tin in calls:
            self.assertEqual(self.said(tool, tin, env, up), "", (tool, tin))

    def test_what_is_refused_is_told_and_the_way_round_passes(self):
        up, env = self.at_user_home()
        h = env["PRINCIPAL_HOME"]
        for tool, tin, where in (("Grep", {"pattern": "x"}, up), ("Bash", {"command": "grep -r x ~"}, "~")):
            self.assertEqual(self.said(tool, tin, env, up), "a search of all under %s would read the principal store's own files in %s (saved "
                             "payloads, the journal), which no session reads: name the directory you want instead, or hold the search to a kind of "
                             "file the store has none of (`*.py`, `*.md`); what the store holds is asked through `principal`" % (where, h))
        for tool, tin in (("Grep", {"pattern": "x", "path": up + "/proj"}), ("Grep", {"pattern": "x", "glob": "*.py"}), ("Grep", {"pattern": "x", "glob": "*.md"}),
                          ("Bash", {"command": "grep -r x ~/proj"}), ("Bash", {"command": "grep -r --include='*.md' x ~"})):
            self.assertEqual(self.said(tool, tin, env, up), "", tin)
        self.assertEqual(self.said("Bash", {"command": "rm -rf ~/.claude"}, env, up), "`rm` of ~/.claude would take away the principal store's home "
                         "(%s) or files in it, the record with them: no session removes or moves it, the user alone may, at their own terminal; "
                         "name what is beside it" % h)

    def test_the_home_is_not_taken_away(self):
        up, env = self.at_user_home()
        os.symlink(env["PRINCIPAL_HOME"], up + "/link")
        for c in ("rm -rf ~/.claude/principal", "rm -r ~/.claude/principal/", "rm --recursive --force ~/.claude/principal", "rm -fR .claude/principal", "rm -rf -- ~/.claude",
                  "rm -rf $PRINCIPAL_HOME", "D=~/.claude; rm -rf $D/principal", "cd ~/.claude && rm -rf principal", "cd ~/.claude/principal; rm -rf .",
                  "rm -rf proj ~/.claude/principal", "rm -rf ~/.claude/*", "rm -rf ~/.claude/{principal,projects}", "rm -rf ~/.c*", "rm -rf ~/.c*/prin*", "rm -rf ~", "rm -rf link/",
                  "rm -rf ~/.CLAUDE/principal", "mv ~/.claude/principal /tmp/x", "mv ~/.claude ~/old", "mv -t /tmp ~/.claude/principal", "mv -S .b ~/.claude x",
                  "mv --target-directory=/tmp proj ~/.claude", "timeout 9 rm -rf ~/.claude", "sudo rm -rf ~/.claude", "sh -c 'rm -rf ~/.claude'", "true && (rm -rf ~/.claude)",
                  "trash ~/.claude/principal", "gio trash ~/.claude", "find ~ -delete", "find ~/.claude/principal -type f -delete", "find ~ -name '*.json' -delete",
                  "find ~ -mtime +9 -delete", "find ~ -name principal -exec rm -rf {} +", "find ~ -type d -name .claude | xargs rm -rf",
                  "find ~ -maxdepth 1 -name '.c*' -exec mv {} /tmp ';'", "echo x | xargs rm -rf ~/.claude", "rsync -a --delete proj/ ~/.claude/",
                  "rsync -a --remove-source-files ~/.claude /tmp/x",
                  "rm -rf ~/.claude/principal/switch"):                          # what the notebook gates read to decide
            why = self.said("Bash", {"command": c}, env, up)
            self.assertIn("would take away the principal store's home", why, c)
        self.assertTrue(self.said("Monitor", {"command": "rm -rf ~/.claude"}, env, up))
        for c in ("rm -rf ~/proj", "rm -rf ~/*", "rm -rf ~/.claude/projects", "rm -f ~/.claude/*", "rm -rf ~/.claude/principal/other", "rm ~/.claude/principal", "rm -rf link",
                  "rm -rf ~/.claude/principal-old", "mv ~/x ~/.claude", "mv ~/x ~/.claude/principal", "mv -t ~/.claude proj", "find ~ -name '*.pyc' -delete",
                  "find ~ -name __pycache__ -exec rm -rf {} +", "find ~ -name node_modules -type d | xargs rm -rf", "find ~/proj -delete", "find ~ -path './proj/*' -delete",
                  "find ~ -type f -name principal -exec rm {} +", "find ~ -maxdepth 1 -type f -delete", "echo rm -rf ~/.claude", "git rm -r .claude", "ls ~/.claude", "cd ~/.claude && ls",
                  "rsync -a ~/.claude /tmp/x", "rsync -a --delete ~/.claude /tmp/x", "cp -r proj ~/.claude", "rm -rf $UNKNOWN/principal", "cd proj && rm -rf ."):
            self.assertEqual(self.said("Bash", {"command": c}, env, up), "", c)

    def test_a_hidden_home_is_passed_by_a_search_that_passes_hidden_ones(self):
        env = dict(self.env, PRINCIPAL_HOME=os.path.join(self.tmp, ".conf", "principal"))
        os.makedirs(env["PRINCIPAL_HOME"] + "/store")
        for c, want in (("rg x " + self.tmp, None), ("rg --hidden x " + self.tmp, 1), ("rg -uu x " + self.tmp, 1), ("grep -r x " + self.tmp, 1),
                        ("rg x " + env["PRINCIPAL_HOME"], 1)):
            self.assertEqual(bool(hook.names_store("Bash", {"command": c}, env, self.work)), bool(want), c)

    def test_a_project_s_own_payload_stays_free(self):
        own = os.path.join(self.work, "payload")
        os.makedirs(own)
        for agent in (None, "ag1"):
            for tool, tin in (("Read", {"file_path": own + "/x"}), ("Write", {"file_path": own + "/x"}), ("Edit", {"file_path": "payload/x"}),
                              ("Bash", {"command": "cat payload/x %s/y" % own}), ("Bash", {"command": "cd %s && cat payload/x" % self.work}),
                              ("Bash", {"command": "cd $(echo x) && cat payload/x.json"}), ("Bash", {"command": "ls %s-not" % paths.payload_dir(self.h)}),
                              ("Glob", {"pattern": "**/payload/*", "path": self.work}), ("Grep", {"pattern": "payload", "path": own}),
                              ("Read", {"file_path": os.path.join(self.h, "state.json")})):
                self.assertEqual(self.ev("pre", tool_name=tool, tool_input=tin, cwd=self.work, agent_id=agent), {}, (agent, tool, tin))

    def test_a_payload_given_in_the_call(self):
        """The form the shell gate gives a kind with no file tool: one write, with its call id, its payload untouched."""
        body = '{"ops": [{"op": "node", "id": "delta", "root": true, "side": "user",\n"fields": {"question": "is $HOME `id` it\'s"}}]}'
        c = "principal write --from - <<'EOF'\n%s\nEOF" % body
        with mock.patch.object(hook, "call_kind", lambda *a: "anticipate"):
            out = self.ev("pre", tool_name="Bash", tool_input={"command": c}, cwd=self.work, agent_id="ag1", agent_type="principal:comparer")
        self.assertRegex(out["hookSpecificOutput"]["updatedInput"]["command"], r"^PRINCIPAL_CALL=c\w+ " + re.escape(c) + "$")
        self.assertIn("principal write --from -", [r["command"] for r in journal.calls(self.h).read() if r])

    def test_the_page_s_word_is_the_store_s(self):
        """The owner's word for the exploring page is given at the terminal alone: no session's tool reaches its file."""
        w = project._word_file(self.h)
        self.assertEqual(os.path.dirname(w), paths.store_dir(self.h))
        for tool, tin in (("Bash", {"command": "cat " + w}), ("Bash", {"command": "echo '{}' > " + w}),
                          ("Bash", {"command": "cd %s && cp x store/page-word.json" % self.h}),
                          ("Bash", {"command": "tee $PRINCIPAL_HOME/store/page-word.json"}),
                          ("Bash", {"command": "cat %s/**/page-word.json" % self.h}),
                          ("Bash", {"command": "cd $(echo x) && cat store/page-word.json"}),
                          ("Read", {"file_path": w}), ("Write", {"file_path": w}), ("Edit", {"file_path": w}),
                          ("Glob", {"pattern": "**/page-word.json", "path": self.h}),
                          ("Glob", {"pattern": self.h + "/st*/page-*.json"})):
            for agent in (None, "ag1"):
                out = self.ev("pre", tool_name=tool, tool_input=tin, cwd=self.work, agent_id=agent)
                self.assertTrue(denied(out), (tool, tin, agent))

    def test_cd_forms(self):
        h = self.h
        for c in ("cd %s && cat store/principal.db", "cd %s && cat calls.bin", "cd %s; cat ./calls.bin", "(cd %s; cat calls.bin)",
                  "cd %s/store && cat principal.db", "cd -- %s && cat calls.bin", "cd -P \"%s\"\ncat calls.bin", "pushd %s; cat calls.bin",
                  "D=%s; cd $D && cat calls.bin", "D=%s; cat ${D}/calls.bin", "cd %s && cat s*/principal.db",
                  "tar -C %s -cf - store", "sh -c 'cd %s && cat calls.bin'", "false || cd %s && cat {calls.bin,x}"):
            for agent in (None, "ag1"):
                out = self.ev("pre", tool_name="Bash", tool_input={"command": c % h}, cwd=self.work, agent_id=agent)
                self.assertTrue(denied(out), (c, agent))
        for c in ("cd .. && cd home && cat calls.bin", "cd $PRINCIPAL_HOME && cat calls.bin", "cd $(echo x) && cat calls.bin",
                  "cd ../h* && cat calls.bin"):
            self.assertTrue(denied(self.ev("pre", tool_name="Bash", tool_input={"command": c}, cwd=self.work)), c)
        for c in ("cd %s && cat state.json" % h, "cd %s && grep -n principal.db tools/store/paths.py" % ROOT, "cd - && ls"):
            self.assertFalse(denied(self.ev("pre", tool_name="Bash", tool_input={"command": c}, cwd=self.work)), c)


class T14Answered(unittest.TestCase):
    """N8: one good and one refused call of each journaled command, each with no "never started". The commands run
    in this process through cli.main, a clean process being a stub; the hooks see what the harness would hand them."""

    def setUp(self):
        import store_testkit
        self.K = store_testkit
        self.h = self.K.home(self)
        self.r = self.K.seed(self.h)
        self.K.settle(self.h, clean.spec("triager")["sha256"], "stub-model")
        self.tmp = tempfile.mkdtemp(prefix="principal-answered-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        me = Actor(kind=None, session=S)
        core.open_epoch(me, "startup", home=self.h)
        view.role_act(me, "sitting", home=self.h)
        self.env, self.n = dict(os.environ, PRINCIPAL_HOME=self.h), 0

    def ev(self, event, **payload):
        code, text = hook.main(event, json.dumps({"session_id": S, "cwd": self.tmp, **payload}), self.env)
        self.assertEqual(code, 0)
        return json.loads(text) if text else {}

    RECORDER = {"agent_id": "rec-1", "agent_type": "principal:recorder"}

    def run_one(self, *argv, answers=("made up",), stderr=True, who={}):
        """-> (exit, the command's JSON, the Post hook's words); by the sitting, or by the helper `who`."""
        self.n += 1
        out = self.ev("pre", **who, tool_name="Bash", tool_use_id="t%d" % self.n, tool_input={"command": shlex.join(["principal", *argv])})
        self.assertFalse(denied(out), (argv, out))
        cmd = out["hookSpecificOutput"]["updatedInput"]["command"]
        o, e = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"PRINCIPAL_CALL": re.search(r"PRINCIPAL_CALL=(\w+)", cmd).group(1)}), \
                contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = cli.main(list(argv), runner=self.K.Stub(answers=answers))
        res = {"tool_response": {"stdout": o.getvalue(), "stderr": "", "interrupted": False}} if code == 0 else {
            "error": "Exit code %d\n%s" % (code, e.getvalue() if stderr else o.getvalue())}
        post = self.ev("failure" if code else "post", **who, tool_name="Bash", tool_use_id="t%d" % self.n,
                       tool_input={"command": cmd}, **res)
        words = ((post.get("hookSpecificOutput") or {}).get("additionalContext") or "")
        later = json.dumps([self.ev("prompt", prompt="x"), self.ev("stop", stop_hook_active=False)])
        return code, json.loads(o.getvalue()), words + later

    def file(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return p

    def good(self, *argv, **kw):
        code, res, words = self.run_one(*argv, **kw)
        self.assertEqual(code, 0, (argv, res))
        self.assertNotIn("never started", words, argv)
        self.seen.add(argv[0])
        return res

    def bad(self, *argv, codes=(4,), **kw):
        for stderr in (True, False):                             # bare, and what is left of it behind a pipe
            code, res, words = self.run_one(*argv, stderr=stderr, **kw)
            self.assertIn(code, codes, (argv, res))
            self.assertNotIn("never started", words, argv)
        self.seen.add(argv[0])
        return res

    def test_good_and_refused(self):
        self.seen = set()
        node = self.file("n.json", {"ops": [{"op": "node", "id": "delta", "root": True, "side": "user",
                                             "fields": {"question": "is delta so"}}]})
        self.bad("write", "--from", node)                       # of the user's side: not the sitting's to write
        wrote = self.good("write", "--from", node, who=self.RECORDER)
        self.bad("write", "--from", node, who=self.RECORDER)    # the id is taken: a refused line
        wrote = self.good("write", "--from", self.file("s.json", {"ops": [
            {"op": "set", "node": "delta", "if_seq": wrote["seq"], "fields": {"question": "is delta so now"}}]}), who=self.RECORDER)
        self.good("undo", str(wrote["seq"]))
        self.bad("undo", "999999")
        J = journal.journal(self.h)
        i, line = next((i, r) for i, r in enumerate(J.read()) if r and r["state"] == "refused")
        J.set(i, pid=1, pstart="0")                             # its writer, this process, is taken for gone
        aid = line["id"]
        self.good("withdraw", aid, "a made-up reason")
        self.bad("withdraw", "a000000000000", "none")
        core.open_epoch(Actor(kind=None, session=S), "clear", home=self.h)
        self.good("role", "sitting")
        self.bad("role", "nobody")
        did = self.good("intend", "a made-up deed")["id"]
        self.bad("intend", " ")
        self.good("done", str(did))
        self.bad("done", "nothing")
        os.makedirs(os.path.join(self.tmp, "g", ".git"))
        core.attempt("import", self.K.IMPORTER, b"{}", lambda t: t.put(
            "page_doc", {"owner": core.DEFAULT_OWNER, "name": "agenda"}, {"body": "{}"}), home=self.h)
        now = os.path.join(self.tmp, "now")                     # the page read just now, as it was imported
        for coll, name in (("ordo", "agenda.json"), ("lines", "L1.json")):
            os.makedirs(os.path.join(now, coll))
            self.file(os.path.join("now", coll, name), "{}")
        self.good("project", "ordo", self.tmp, "--page-now", now)
        self.bad("project", "ordo", os.path.join(self.tmp, "g"))
        tick = self.file("t.json", {"artifact_id": "art-9", "kind": "tick", "body": {"day": "2026-01-01", "key": "k", "v": True}})
        self.good("inbox", "add", tick)
        self.bad("inbox", "add", tick)
        q = self.file("q.txt", "Should the made-up garden be watered on a dry day?")
        sid = self.good("seal-turn", "reader", "--question", q, "--packet", "view",
                        answers=("Verdict: water\nReason: dry",))["seal"]
        said = self.file("said.md", "Water it, since it is dry.")
        self.good("open-seal", sid, "--answer", said)
        self.bad("open-seal", sid, "--answer", said)
        self.bad("seal-turn", "reader", "--question", os.path.join(self.tmp, "none"), "--packet", "view")
        aim = "node:%s,%s:divergent" % (self.r["alpha"], self.r["ai-one"])

        def model(verdict):
            def reply(system, stdin):
                if system.startswith("You judge one question"):
                    return verdict
                if system.startswith("You are given a packet and an aim"):
                    return "What should one weigh before keeping a promise whose reason is gone?"
                return "Weigh the promise against the harm. Rests on: nothing earlier"
            return (reply,)
        clear, held = model("commonplace shape\nclear none"), model("a name may be read\nheld names")
        d = self.good("draft-question", "L1", aim, answers=held)
        self.bad("draft-question", "no-line", aim)
        self.bad("answer", str(d["turn"]))                      # held
        self.bad("draw", str(d["turn"]))
        self.bad("verdict", d["question_sha"], "approved")      # no row of the user's word
        core.attempt("import", self.K.IMPORTER, b"{}", lambda t: t.put(
            "thesis", {"node": self.r["alpha"], "ord": 9}, {"title": "w", "text": "a made-up word", "voice": "user"}), home=self.h)
        self.good("verdict", d["question_sha"], "approved", "--by", "thesis:%s:9" % self.r["alpha"])
        self.good("answer", str(d["turn"]), "--draws", "1", answers=clear)
        self.good("draw", str(d["turn"]), answers=clear)
        for argv in (("restore", "none"), ("import", "none"), ("import-turns", "none")):
            self.bad(*argv)                                     # the terminal's alone: from a session refused, never good
        self.good("write", "--from", self.file("case.json", {"ops": [
            {"op": "row", "table": "case", "key": {"id": "c2"},
             "fields": {"situation": "a made-up errand", "voice": "user", "state": "open", "seal": sid}}]}))
        self.good("grade", "c2", answers=("agrees",))
        self.bad("grade", "no-case")
        from store import predicted
        conn = core.open_store(self.h, "ro")
        read = predicted.digest(conn)
        conn.close()
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        scratch = os.path.join(root, "made-up", "scratchpad")   # where alone these commands read a file
        os.makedirs(scratch)
        own = ("seal-own", "--question", self.file(os.path.join(scratch, "own-q.txt"), "Should the made-up gate be painted this year?"),
               "--prediction", self.file(os.path.join(scratch, "own-p.txt"), "Yes: the made-up paint is peeling."), "--read")
        sid = self.good(*own, read)["seal"]
        self.bad(*own, read)                                    # one of this session's stands unopened
        self.good("seal-own", "--give-up", sid)
        self.bad("seal-own", "--give-up", sid)
        self.bad(*own, "0" * 64, codes=(3,))                    # not the lessons of now
        core.open_epoch(Actor(kind=None, session=S), "clear", home=self.h)
        self.good("role", "interview")
        said = self.file(os.path.join(scratch, "round.json"), {"section": "aims", "text": "a made-up admission, restated"})
        self.good("admit", "--n", "1", "--from", said)
        self.bad("admit", "--n", "3", "--from", said)           # a gap
        r = next(r for r in journal.lines(home=self.h) if "n-gap" in str(r.get("cause")))
        code, _, words = self.run_one("admit", "--n", "3", "--from", said)
        self.assertEqual(code, 4)                               # refused under the lock: owed, and what is said to do can be done
        self.assertIn(": n-gap: ", words)
        self.assertIn("; it is not sent again: `principal withdraw %s REASON`, then, if it is still wanted, its own command again" % r["id"], words)
        self.assertNotIn("write --retry %s" % r["id"], words)
        self.assertEqual(self.seen, set(roles.JOURNALED))

    def test_only_the_command_s_own_words_answer(self):
        """A write that never started is still said, whatever stands beside it in the output."""
        for cmd, res in (("principal write --from x; principal show y", {"stderr": "sh: principal: not found\nREFUSED no kind"}),
                         ("principal write --from x", {"stderr": "sh: principal: not found"}),
                         ("principal write --from x; cat old", {"stdout": '{"ok": true}'}), ("principal write --from x", {})):
            self.n += 1
            tid = "t%d" % self.n
            out = self.ev("pre", tool_name="Bash", tool_use_id=tid, tool_input={"command": cmd})
            post = self.ev("post", tool_name="Bash", tool_use_id=tid, tool_response=res,
                           tool_input={"command": out["hookSpecificOutput"]["updatedInput"]["command"]})
            self.assertIn("never started", json.dumps(post), (cmd, res))

    def test_alone_commands_are_no_writes_to_judge(self):
        for argv in ("backup", "board --help", "inhand", "smoke", "reach", "progress", "switch flip", "switch carry", "init"):
            self.n += 1
            tid = "t%d" % self.n
            out = self.ev("pre", tool_name="Bash", tool_use_id=tid, tool_input={"command": "principal " + argv})
            post = self.ev("post", tool_name="Bash", tool_use_id=tid,
                           tool_input={"command": out["hookSpecificOutput"]["updatedInput"]["command"]})
            self.assertNotIn("never started", json.dumps(post), argv)

    def test_a_call_put_in_the_background_is_not_judged_at_its_post(self):
        out = self.ev("pre", tool_name="Bash", tool_use_id="tb", tool_input={"command": "principal write --from x"})
        tin = {"command": out["hookSpecificOutput"]["updatedInput"]["command"]}
        post = self.ev("post", tool_name="Bash", tool_use_id="tb", tool_input=tin, tool_response={"backgroundTaskId": "b1"})
        self.assertNotIn("never started", json.dumps(post))
        self.assertIn("never started", json.dumps(self.ev("prompt", prompt="x")))      # by then it has begun, or never will

    def test_a_helper_s_call_about_to_start(self):
        self.ev("pre", tool_name="Bash", tool_use_id="th", tool_input={"command": "principal write --from x"}, agent_id="ag1")
        self.assertNotIn("never started", json.dumps(self.ev("prompt", prompt="x")))


class T15Taken(Base):
    """CONTRACT section 5: the faults are whole before the view is asked for, and it is told the room they took."""

    def setUp(self):
        super().setUp()
        self.asked = []

    def with_view(self, size):
        def give(*args, taken):
            self.asked.append(taken)
            return "V" * max(0, size - taken) or None
        return mock.patch.object(hook, "_hook_view", lambda: types.SimpleNamespace(on_start=give, on_prompt=give, on_role=give))

    def fault(self, n=1, session=S):
        for i in range(n):
            self.n += 1
            journal.journal(self.h).claim({"id": "afail%08d" % self.n, "session": session, "pid": 1, "pstart": "0", "at": journal.now(),
                                           "call": "cA", "actor": "main", "kind": "sitting", "state": "failed", "payload": None,
                                           "seq": None, "cause": "a made-up failure " + "x" * 100})

    def test_taken_is_what_is_added(self):
        for event, extra in (("prompt", {"prompt": "x"}), ("start", {"source": "resume"})):
            for faults in (0, 3):
                self.fault(faults)
                if event == "start" and faults:
                    self.fault(2, session="sess-gone")
                with self.with_view(9900):
                    text = self.words(self.ev(event, **extra))
                self.assertEqual(self.asked[-1], len(text) - text.count("V"), (event, faults))
                self.assertEqual(len(text), 9900)
                self.assertEqual(text.count("STORE FAULT") > 0, faults > 0)
                journal_left = [r for r in journal.lines(home=self.h) if r["session"] == "sess-gone"]
                self.assertEqual("Another session" in text, bool(journal_left))

    def test_taken_at_a_role_act(self):
        out = self.ev("pre", tool_name="Bash", tool_input={"command": "principal role sitting"}, tool_use_id="tr")
        self.fault()
        with self.with_view(9900):
            text = self.words(self.ev("post", tool_name="Bash", tool_use_id="tr", tool_response={"stdout": '{"ok": true}'},
                                      tool_input=out["hookSpecificOutput"]["updatedInput"]))
        self.assertEqual((len(text), self.asked[-1]), (9900, len(text) - text.count("V")))
        self.assertIn("STORE FAULT", text)

    def test_faults_whole_when_the_view_does_not_fit(self):
        self.fault(60)
        with self.with_view(9900):
            text = self.words(self.ev("prompt", prompt="x"))
        self.assertGreater(len(text), 9900)
        self.assertEqual(text.count("STORE FAULT: attempt"), 60)
        self.assertNotIn("V" * 5, text)


class T16Ack(Base):
    """One ack for each `ordo/*`, `lines/*` document of a set that succeeded."""

    def setUp(self):
        super().setUp()

        def apply(t):
            for name in ("ordo/rule", "ordo/agenda", "lines/L1"):
                t.put("projection", {"name": name}, {"seq": 1, "at": "2026-01-01T00:00:00Z"})
        core.attempt("project", Actor(kind="principal", session="terminal", terminal=True), b"{}", apply, home=self.h)

    def acked(self):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return {n for n, a in c.execute("SELECT name, acked_at FROM projection") if a}
        finally:
            c.close()

    def set(self, event="post", response=None, **tin):
        before = self.txns()
        out = self.ev(event, tool_name="ArtifactData", tool_input={"url": "u", **tin}, tool_response=response or {"db_write": {}})
        self.assertNotIn("STORE FAULT", self.words(out))
        return self.txns() - before

    def txns(self):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute("SELECT count(*) FROM txn WHERE session='hook'").fetchone()[0]
        finally:
            c.close()

    def test_none_but_a_set_that_succeeded(self):
        one = {"action": "set", "collection": "ordo", "doc_id": "rule", "data": {}}
        self.assertEqual(self.set(event="failure", **one), 0)
        self.assertEqual(self.set(response={"error": "made up"}, **one), 0)
        self.assertEqual(self.set(response={"db_write": {"op": "set", "committed": False}, "owned": True}, **one), 0)
        for action in ("get", "delete", "update"):
            self.assertEqual(self.set(**{**one, "action": action}), 0)
        self.assertEqual(self.set(**{**one, "collection": "inbox"}), 0)
        self.assertEqual(self.acked(), set())

    def test_one_each(self):
        # the reply's keys as recorded live of a good `set`
        good = {"db_write": {"op": "set", "collection": "ordo", "doc_id": "rule", "committed": True, "version": 2,
                             "usage": {"documents": 3, "max_documents": 9}}, "owned": True, "written": {"url": "u"}}
        self.assertEqual(self.set(response=good, action="set", collection="ordo", doc_id="rule", data={}), 1)
        self.assertEqual(self.acked(), {"ordo/rule"})
        ws = [{"op": "set", "collection": "ordo", "doc_id": "agenda", "data": {}}, {"op": "set", "collection": "lines", "doc_id": "L1", "data": {}},
              {"op": "delete", "collection": "ordo", "doc_id": "rule"}, {"op": "set", "collection": "asks", "doc_id": "a", "data": {}}]
        self.assertEqual(self.set(action="batch", writes=ws), 2)
        self.assertEqual(self.acked(), {"ordo/rule", "ordo/agenda", "lines/L1"})

    def test_a_tool_in_its_place_is_no_ack_and_is_said(self):
        """Its answer is of no known shape: whatever it says, nothing is acked by it. A plain read is nothing."""
        for tool in ("db_write", "db_write_files"):
            before = self.txns()
            out = self.ev("post", tool_name="mcp__claude-artifacts__" + tool, tool_response={"db_write": {"committed": True}},
                          tool_input={"slug": "u", "action": "set", "collection": "ordo", "doc_id": "rule", "data": {}})
            self.assertIn("no ack of the page is noted", self.words(out))
            self.assertEqual((self.txns(), self.acked()), (before, set()))
        away, ours = os.path.join(self.tmp, "unrelated"), os.path.join(self.tmp, "ours")
        os.makedirs(away)
        os.makedirs(os.path.join(ours, ".principal"))
        with open(os.path.join(ours, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "made-up"}, fh)
        for cwd, said in ((away, False), (ours, True)):                    # the scope of the refusal before it
            out = self.ev("post", tool_name="mcp__claude-artifacts__db_write", tool_response={}, cwd=cwd,
                          tool_input={"slug": "u", "collection": "ordo", "doc_id": "rule"})
            self.assertEqual("no ack of the page is noted" in self.words(out), said, cwd)
        self.assertEqual(self.ev("post", tool_name="mcp__claude-artifacts__db_read", tool_response={}, tool_input={"slug": "u"}), {})

    def test_a_document_never_projected_leaves_no_line(self):
        self.assertEqual(self.set(action="set", collection="ordo", doc_id="other", data={}), 0)
        self.assertEqual([r for r in journal.lines(home=self.h) if r["session"] == "hook"], [])

    def test_a_failed_ack_is_said(self):
        with mock.patch("store.project.ack", side_effect=core.StoreFail("made up")):
            out = self.ev("post", tool_name="ArtifactData", tool_response={"db_write": {}},
                          tool_input={"action": "set", "collection": "ordo", "doc_id": "rule", "data": {}})
        self.assertIn("ack of one document was not kept", self.words(out))

    def test_no_ack_is_wanted_at_the_files(self):
        """Where the store cannot be opened: a fault at `store`, nothing at `files`."""
        call = {"tool_name": "ArtifactData", "tool_response": {"db_write": {}},
                "tool_input": {"action": "set", "collection": "ordo", "doc_id": "rule", "data": {}}}
        with mock.patch.object(hook, "_open_ro", return_value=(None, "made up")):
            self.assertIn("the page's ack was not kept (made up)", self.words(self.ev("post", **call)))
            record.set_made_up(self.h, "files")
            self.assertEqual(self.ev("post", **call), {})

    def test_a_record_that_cannot_be_told_is_not_silent(self):
        call = {"tool_name": "ArtifactData", "tool_response": {"db_write": {}},
                "tool_input": {"action": "set", "collection": "ordo", "doc_id": "rule", "data": {}}}
        with mock.patch.object(hook, "_open_ro", return_value=(None, "made up")), \
                mock.patch.object(record, "at_store", side_effect=record.RecordFault("differs", "made up")):
            self.assertIn("the page's ack was not kept (made up)", self.words(self.ev("post", **call)))


class T17Own(Base):
    """The hook's own writes under a held lock: said as its own, tried again by it, barring nothing."""

    @contextlib.contextmanager
    def locked(self):
        c = sqlite3.connect(paths.db(self.h), isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        try:
            yield
        finally:
            c.execute("ROLLBACK")
            c.close()

    def epochs(self, session):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return [tuple(r) for r in c.execute("SELECT n, closed IS NOT NULL, reason FROM epoch WHERE session=? ORDER BY n",
                                                (session,))]
        finally:
            c.close()

    def said_as_its_own(self, w):
        self.assertIn("STORE UNREACHABLE: the hook could not note this session's start (lock wait: database is locked)", w)
        self.assertIn("no write of this session's failed", w)
        self.assertIn("tries again by itself", w)
        self.assertIn("A sitting stops here and says that it cannot reach the store", w)
        self.assertIn("In a session that is no sitting nothing is owed: go on.", w)
        for bad in ("STORE FAULT", "attempt", "--retry", "principal withdraw", "nothing written"):
            self.assertNotIn(bad, w)

    def test_a_start_under_the_lock(self):
        with self.locked():
            self.said_as_its_own(self.words(self.ev("start", session_id="new", source="startup")))
            self.assertEqual(journal.lines(home=self.h), [])                 # what discard, flip and put-back count
            self.assertEqual(self.ev("stop", session_id="new"), {})
            self.assertEqual(self.ev("prompt", session_id="new", agent_id="a1"), {})   # no helper's to hear
            self.said_as_its_own(self.words(self.ev("prompt", session_id="new")))      # still: said at each prompt
            other = self.words(self.ev("start", session_id=S, source="resume"))
            self.assertNotIn("STORE", other)                                 # and never as another session's line
        self.assertEqual(self.epochs("new"), [])
        out = self.words(self.ev("prompt", session_id="new"))
        self.assertEqual(out, hook.NOTED)
        self.assertEqual(self.epochs("new"), [(1, 0, "startup")])
        self.assertEqual(self.ev("prompt", session_id="new"), {})
        self.assertEqual([r for r in journal.journal(self.h).read() if r and r["state"] not in journal.REUSABLE], [])
        self.assertEqual([r for r in journal.journal(self.h).read() if r and r.get("own") and r["payload"]], [])

    def test_a_start_that_left_no_line(self):
        """The journal full: nothing tries it again, and the words do not say so; the role act opens the epoch."""
        with mock.patch.object(journal.Slots, "claim", return_value=None):
            w = self.words(self.ev("start", session_id="new", source="startup"))
        self.assertIn("could not note this session's start (journal full", w)
        self.assertIn("no note of it is left, so the hook does not try again", w)
        self.assertIn("In a session that is no sitting nothing is owed: go on.", w)
        self.assertNotIn("by itself", w)
        self.assertEqual(self.ev("prompt", session_id="new"), {})
        self.assertEqual(self.epochs("new"), [])
        view.role_act(Actor(kind=None, session="new"), "sitting", home=self.h)
        self.assertEqual(self.epochs("new"), [(1, 0, "startup")])

    def test_a_line_that_is_not_this_start_s_promises_nothing(self):
        """Another session's line left to try again, and one of this session's struck: neither will note this start."""
        J = journal.journal(self.h)
        line = {"pid": 1, "pstart": "0", "at": journal.now(), "call": None, "own": "epoch startup made-up"}
        for n, (session, state) in enumerate((("other", "failed"), ("new", "struck"))):
            with self.subTest(session=session, state=state):
                J.claim({"id": "aown0000000%d" % n, "session": session, "state": state, **line})
                with mock.patch.object(journal.Slots, "claim", return_value=None):
                    w = self.words(self.ev("start", session_id="new", source="startup"))
                self.assertIn("no note of it is left, so the hook does not try again", w)
                self.assertNotIn("by itself", w)

    def test_each_next_call_opens_it(self):
        for n, (event, kw) in enumerate([("prompt", {}), ("stop", {}), ("post", {"tool_name": "Bash", "tool_input": {"command": "ls"}}),
                                         ("failure", {"tool_name": "Bash", "tool_input": {"command": "ls"}}),
                                         ("start", {"source": "resume"}), ("start", {"source": "startup"}),
                                         ("pre", {"tool_name": "Bash", "tool_input": {"command": "principal lines"}})]):
            s = "new%d" % n
            with self.locked():
                self.ev("start", session_id=s, source="startup")
            self.ev(event, session_id=s, **kw)
            self.assertEqual(self.epochs(s), [(1, 0, "startup")], event)

    def test_a_clear_under_the_lock(self):
        """The epoch before the clear is over at once: its role gives no kind and no view; the next call opens the new."""
        write = {"tool_name": "Bash", "tool_input": {"command": "principal write --from x"}}
        with self.locked():
            self.said_as_its_own(self.words(self.ev("start", source="clear")))
            out = self.ev("pre", tool_use_id="t-c", **write)
            self.said_as_its_own(self.words(out))
            self.assertIn("PRINCIPAL_CALL=", out["hookSpecificOutput"]["updatedInput"]["command"])
            self.assertIsNone([r for r in journal.calls(self.h).read() if r and r["tool_use_id"] == "t-c"][0]["kind"])
            self.assertNotIn("[view", self.words(self.ev("prompt", prompt="made up")))
        self.assertEqual(self.epochs(S), [(1, 0, "startup")])
        self.ev("pre", tool_use_id="t-d", **write)
        self.assertEqual(self.epochs(S), [(1, 1, "startup"), (2, 0, "clear")])
        self.assertIsNone([r for r in journal.calls(self.h).read() if r and r["tool_use_id"] == "t-d"][0]["kind"])

    def test_the_role_act_opens_what_is_owed(self):
        """A role taken before the hook came round again stands: its epoch settles the note, and none follows it."""
        with self.locked():
            self.ev("start", source="clear")
        self.assertEqual(view.role_act(Actor(kind=None, session=S), "sitting", home=self.h)["epoch"], 2)
        self.assertNotIn("STORE", self.words(self.ev("prompt", prompt="made up")))
        self.assertEqual(self.epochs(S), [(1, 1, "startup"), (2, 0, "clear")])

    def test_a_role_act_between_the_hook_s_look_and_its_write(self):
        with self.locked():
            self.ev("start", source="clear")
        J = journal.journal(self.h)
        i, line = next((i, r) for i, r in enumerate(J.read()) if journal.own_left(r))
        J.set(i, state="open", pid=os.getpid(), pstart=journal.pstart(os.getpid()))       # a hook is writing it now
        self.assertEqual(hook.call_kind({"session_id": S}, self.env, self.h), "")
        self.assertEqual(view.role_act(Actor(kind=None, session=S), "sitting", home=self.h)["epoch"], 2)
        with self.assertRaises(core.Refused):
            core.open_epoch(Actor(kind=None, session=S), "clear", home=self.h, owed=line)
        self.assertEqual(self.epochs(S), [(1, 1, "startup"), (2, 0, "clear")])
        self.assertEqual(J.read()[i]["state"], "struck")
        self.assertEqual(hook.call_kind({"session_id": S}, self.env, self.h), "sitting")

    def test_a_hook_killed_in_its_own_write(self):
        """Its line is left `open`: it bars nothing once the writer is gone, and is settled like a failed one."""
        env = dict(self.env, PRINCIPAL_FAULT="kill_before_commit")
        p = subprocess.run([BIN, "hook", "start"], input=json.dumps({"session_id": "new", "source": "startup"}),
                           capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(p.returncode, -9)
        self.assertEqual([r["state"] for r in journal.journal(self.h).read() if r and r.get("own") and r["session"] == "new"], ["open"])
        self.assertEqual(journal.lines(home=self.h), [])
        self.ev("prompt", session_id="new")
        self.assertEqual(self.epochs("new"), [(1, 0, "startup")])
        self.assertEqual([r["state"] for r in journal.journal(self.h).read() if r and r.get("own") and r["session"] == "new"], ["struck"])

    def test_landed_not_confirmed(self):
        with mock.patch.dict(os.environ, PRINCIPAL_FAULT="readback"):
            self.ev("start", session_id="new", source="startup")
        self.assertEqual(journal.lines(home=self.h), [])
        self.assertEqual(self.ev("prompt", session_id="new"), {})
        self.assertEqual(self.epochs("new"), [(1, 0, "startup")])

    def test_one_that_can_never_land_is_struck(self):
        with self.assertRaises(core.Refused) as e:
            project.ack("ordo/none", journal.now(), home=self.h)
        self.assertNotIn("attempt", str(e.exception))
        self.assertEqual([r["state"] for r in journal.journal(self.h).read() if r and str(r.get("own")).startswith("ack ")], ["struck"])

    def test_a_view_s_ledger(self):
        self.run_call("principal write --from %s" % self.own_payload())
        with self.locked():
            w = self.words(self.ev("post", tool_name="Bash", tool_use_id="r", tool_input={"command": self.role_call()}))
            self.assertIn("ledger not written: lock wait: database is locked; the hook's own note, no write of this session's", w)
            self.assertNotIn("attempt", w)
        self.assertEqual(journal.lines(home=self.h), [])
        self.assertNotIn("STORE", self.words(self.ev("prompt", prompt="made up")))

    def role_call(self):
        out = self.ev("pre", tool_name="Bash", tool_use_id="r", tool_input={"command": "principal role sitting"})
        return out["hookSpecificOutput"]["updatedInput"]["command"]

    def test_an_ack(self):
        def apply(t):
            for name in ("ordo/rule", "ordo/agenda"):
                t.put("projection", {"name": name}, {"seq": 1, "at": "2026-01-01T00:00:00Z"})
        me = Actor(kind="principal", session="terminal", terminal=True)
        core.attempt("project", me, b"{}", apply, home=self.h)
        call = {"tool_name": "ArtifactData", "tool_response": {"db_write": {}}}
        with self.locked():
            for name in ("rule", "agenda"):
                w = self.words(self.ev("post", tool_input={"action": "set", "collection": "ordo", "doc_id": name}, **call))
                self.assertIn("ack of one document was not kept (lock wait: database is locked)", w)
                self.assertIn("no write of this session's failed", w)
                self.assertNotIn("STORE FAULT", w)
        self.assertEqual(journal.lines(home=self.h), [])
        later = lambda t: t.put("projection", {"name": "ordo/agenda"}, {"at": "2999-01-01T00:00:00Z"})  # noqa: E731
        core.attempt("project", me, b"{1}", later, home=self.h)
        self.assertNotIn("STORE", self.words(self.ev("prompt", session_id="other")))      # any session's next call
        with contextlib.closing(sqlite3.connect(paths.db(self.h))) as c:
            got = dict(c.execute("SELECT name, acked_at FROM projection"))
        self.assertTrue(got["ordo/rule"])
        self.assertIsNone(got["ordo/agenda"])                                 # projected anew since: that is not this ack
        self.assertEqual([r for r in journal.journal(self.h).read() if journal.own_left(r)], [])

    def test_the_session_s_own_failed_write_stands(self):
        """Told as a fault, counted, and a later line of the hook's own answers for no call that never started."""
        with self.locked():
            p, out = self.run_call("principal write --from %s" % self.own_payload(), busy=200)
            self.ev("start", session_id="new", source="startup")
        self.assertIn("STORE FAULT: attempt", self.words(out))
        self.assertEqual([r["state"] for r in journal.lines(home=self.h)], ["failed"])
        self.ev("pre", tool_name="Bash", tool_input={"command": "principal write --from x"}, tool_use_id="tn")
        J = journal.journal(self.h)
        J.claim({"id": "aown00000001", "session": S, "pid": 1, "pstart": "0", "at": journal.now(), "call": None,
                 "state": "struck", "own": "view"})
        self.assertIn("never started", self.words(self.ev("prompt")))

    def test_a_full_journal_takes_an_own_line_s_place(self):
        J = journal.journal(self.h)
        with mock.patch.object(journal, "NSLOT", 3):
            os.truncate(J.path, 0)
            J.make()
            for n, own in enumerate((None, "epoch startup x", None)):
                J.claim({"id": "a%d" % n, "at": str(n), "state": "failed", "pid": 1, "pstart": "0", **({"own": own} if own else {})})
            self.assertEqual(J.claim({"id": "new", "state": "open"}), 1)
            self.assertIsNone(J.claim({"id": "new2", "state": "failed"}) if J.set(1, state="failed") else None)
            self.assertIsNone(J.claim({"id": "new3", "state": "open"}))
            J.set(1, only="other", state="struck")
            self.assertEqual(J.read()[1]["state"], "failed")


class T8Gates(unittest.TestCase):
    def test_existing_gate_tests(self):
        p = subprocess.run([sys.executable, "-m", "unittest", "test_gate_kinds", "test_kind_bash_gate",
                            "test_kind_write_gate", "test_reader_gate", "test_notebook_gate"],
                           capture_output=True, cwd=HERE, timeout=600)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])


if __name__ == "__main__":
    unittest.main()
