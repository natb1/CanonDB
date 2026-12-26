"""Tests of the store's hooks (B3a): the call record, one write a call, faults that reach the session.

Temporary PRINCIPAL_HOME; made-up nodes. Each fault case runs bare and behind a pipe (`| tail -1`), since the shell's
exit hides it there (DESIGN §5). Run: cd tools && python3 -m unittest test_store_hooks"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "principal")

from hypo import record  # noqa: E402  (loaded before any test names a home)
from store import core, hook, journal, paths, view  # noqa: E402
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

    def node_payload(self):
        self.n += 1
        return self.payload({"op": "node", "id": "alpha%d" % self.n, "root": True, "side": "user",
                             "fields": {"question": "is alpha%d so" % self.n}})

    def run_call(self, command, fault=None, path=True, busy=None, agent_id=None, tuid=None, post=True):
        """Pre, then the (rewritten) command in a shell, then post or failure by its exit. -> (proc, post output)."""
        tuid = tuid or "tu%d" % self.n
        pre = self.ev("pre", tool_name="Bash", tool_input={"command": command}, tool_use_id=tuid,
                      agent_id=agent_id, cwd=self.work)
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
        p = subprocess.run(["/bin/sh", "-c", cmd], capture_output=True, env=env, timeout=60, cwd=self.work)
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
        self.assertEqual(self.ev("pre", tool_name="Read", tool_input={"file_path": paths.journal_bin(self.h)},
                                 agent_id="ag1", agent_type="recorder"), {})

    def test_calls_bin_as_the_store(self):
        cb = paths.calls_bin(self.h)
        for agent in (None, "ag1"):
            for tool, tin in (("Read", {"file_path": cb}), ("Bash", {"command": "xxd %s | head" % cb}),
                              ("Bash", {"command": "strings $PRINCIPAL_HOME/calls.bin"})):
                out = self.ev("pre", tool_name=tool, tool_input=tin, agent_id=agent, agent_type="recorder", cwd=self.h)
                self.assertTrue(self.deny(out), (agent, tool, tin))
        self.assertTrue(self.deny(self.ev("pre", tool_name="Bash", tool_input={"command": "od -c calls.bin"},
                                          agent_id="ag1", agent_type="recorder", cwd=self.work)))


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
        for p, out in self.both(lambda: "principal write --from %s" % self.node_payload(), fault="kill_before_commit"):
            self.assertIn("STORE FAULT", self.words(out))
            self.assertIn("died before its commit", self.words(out))
        # told once
        self.assertNotIn("died before", self.words(self.ev("prompt")))

    def test_kill_after_commit_struck(self):
        for p, out in self.both(lambda: "principal write --from %s" % self.node_payload(), fault="kill_after_commit"):
            self.assertNotIn("STORE FAULT", self.words(out))
        self.assertEqual([r for r in journal.lines(S, home=self.h) if r["kind"] == "sitting"], [])
        self.assertTrue(any(r.get("by") == "hook found it landed"
                            for r in journal.lines(S, open_only=False, home=self.h)))

    def test_plain_write_no_fault(self):
        for p, out in self.both(lambda: "principal write --from %s" % self.node_payload()):
            self.assertNotIn("STORE", self.words(out))


class T4Failed(Base):
    def test_lock_wait_failed(self):
        c = sqlite3.connect(paths.db(self.h), isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        try:
            for p, out in self.both(lambda: "principal write --from %s" % self.node_payload(), busy=200):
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
        for p, out in self.both(lambda: "principal write --from %s" % self.node_payload(), path=False):
            self.assertIn("never started", self.words(out))

    def test_read_never_flagged(self):
        p, out = self.run_call("principal lines")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("STORE", self.words(out))


class T5Owed(Base):
    def seed(self):
        p, _ = self.run_call("principal write --from %s" % self.payload(
            {"op": "node", "id": "beta", "root": True, "side": "user", "fields": {"question": "beta?"}}))
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_stale_and_refused_owed_at_stop(self):
        self.seed()
        stale = lambda: "principal write --from %s" % self.payload(  # noqa: E731
            {"op": "set", "node": "beta", "if_seq": 1, "fields": {"question": "beta again"}})
        refused = lambda: "principal write --from %s" % self.payload(  # noqa: E731
            {"op": "node", "id": "beta", "root": True, "side": "user", "fields": {}})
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
            {"op": "set", "node": "beta", "if_seq": 1, "fields": {"question": "beta again"}}))
        aid = [r for r in journal.lines(S, home=self.h) if r["state"] == "stale"][0]["id"]
        p, out = self.run_call("principal withdraw %s 'given up'" % aid)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.ev("stop", stop_hook_active=False), {})


class T6Unreadable(Base):
    def test_store_unreadable(self):
        for piped in ("", " | tail -1"):                   # lines no Post has told yet
            self.run_call("principal write --from %s%s" % (self.node_payload(), piped), fault="kill_before_commit",
                          post=False)
        os.chmod(paths.db(self.h), 0)
        out = self.ev("prompt")
        self.assertIn("died before its commit", self.words(out))
        self.assertIn("store unreadable", self.words(out))
        os.chmod(paths.db(self.h), 0o600)
        os.remove(paths.db(self.h))
        p, out = self.run_call("principal write --from %s" % self.node_payload())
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
        p, out = self.run_call("principal write --from %s | tail -1" % self.node_payload(), fault="kill_before_commit",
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


class T8Gates(unittest.TestCase):
    def test_existing_gate_tests(self):
        p = subprocess.run([sys.executable, "-m", "unittest", "test_gate_kinds", "test_kind_bash_gate",
                            "test_kind_write_gate", "test_reader_gate", "test_notebook_gate"],
                           capture_output=True, cwd=HERE, timeout=600)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])


if __name__ == "__main__":
    unittest.main()
