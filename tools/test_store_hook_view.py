"""Tests of the start view, the epochs and the docs-write gate (B3b).

Temporary PRINCIPAL_HOME; made-up nodes. Run: cd tools && python3 -m unittest test_store_hook_view"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)

from store import core, hook_view, paths, view  # noqa: E402
from store.roles import Actor  # noqa: E402

ME = Actor(kind="principal", session="terminal", call=None, agent_id=None, terminal=True)
S = "sess-v"
STAMP = re.compile(r"^\[view (A|B|C|ai)-\d{3} seq \d+ sha [0-9a-f]{8}( piece \d+/\d+)?\]( items \d+)?$")


def load_gate():
    spec = importlib.util.spec_from_file_location("docs_write_gate", os.path.join(ROOT, "hooks", "docs-write-gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-view-")
        self.h = os.path.join(self.tmp, "home")
        self.env = dict(os.environ, PRINCIPAL_HOME=self.h)
        core.init(home=self.h)
        self.w({"op": "node", "id": "alpha", "root": True, "side": "user", "fields": {"question": "alpha asks"}})
        s = self.w({"op": "node", "id": "gamma", "root": True, "side": "ai", "fields": {"question": "zeta hidden"}})
        self.w({"op": "thesis", "node": "gamma", "if_seq": s, "ord": 0, "fields": {"title": "zeta answer", "voice": "draft"}})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def w(self, *ops):
        return core.write(list(ops), ME, home=self.h)["seq"]

    def start(self, source, session=S):
        return hook_view.on_start({"session_id": session, "source": source}, self.env)

    def role(self, kind="sitting", session=S):
        return view.role_act(Actor(kind=None, session=session), kind, home=self.h)

    def on_role(self, session=S, agent_id=None):
        return hook_view.on_role({"session_id": session}, {"session": session, "agent_id": agent_id}, self.env)

    def epochs(self, session=S):
        c = core.open_store(self.h, "ro")
        try:
            return [tuple(r) for r in c.execute("SELECT n, closed IS NOT NULL, reason FROM epoch WHERE session=? "
                                                "ORDER BY n", (session,))]
        finally:
            c.close()


class T1Epochs(Base):
    def test_startup_clear_compact_resume(self):
        self.assertIsNone(self.start("startup"))
        self.assertEqual(self.epochs(), [(1, 0, "startup")])
        self.role()
        first = self.on_role()
        self.assertIn("alpha", first)
        self.assertEqual(self.start("compact"), first)               # byte for byte, same stamps
        self.assertEqual(self.epochs(), [(1, 0, "startup")])          # no epoch opened
        self.assertIsNone(self.start("resume"))
        self.assertIsNone(self.start("clear"))
        self.assertEqual(self.epochs(), [(1, 1, "startup"), (2, 0, "clear")])
        self.assertIsNone(self.start("compact"))                    # the new epoch holds no role
        self.assertIn("no role recorded", self.on_role())

    def test_startup_twice_opens_one_epoch(self):
        self.start("startup")
        self.start("startup")
        self.assertEqual(self.epochs(), [(1, 0, "startup")])


class T2OnRole(Base):
    def test_user_parts_no_ai(self):
        self.start("startup")
        self.role()
        text = self.on_role()
        self.assertIn("alpha asks", text)
        self.assertNotIn("gamma", text)
        self.assertNotIn("zeta", text)
        c = core.open_store(self.h, "ro")
        rows = view.stored_view(c, S, 1)
        c.close()
        for t in hook_view.part_texts(rows):
            self.assertLess(len(t), 10000)
            self.assertRegex(t.splitlines()[-1], STAMP)
        for line in text.splitlines():                              # delivered stamps carry the item count
            if line.startswith("[view ") and " sha " in line:
                self.assertRegex(line, STAMP)
                self.assertIn(" items ", line)

    def test_long_part_split_with_stamp(self):
        row = {"part": "user-001", "seq": 7, "sha256": "ab" * 32, "text": "x" * 25000}
        ts = hook_view.part_texts([row])
        self.assertEqual(len(ts), 3)
        for k, t in enumerate(ts, 1):
            self.assertLess(len(t), 10000)
            self.assertEqual(t.splitlines()[-1], "[view user-001 seq 7 sha abababab piece %d/3]" % k)
        self.assertEqual("".join(t.rsplit("\n", 1)[0] for t in ts), "x" * 25000)

    def test_helper_gets_nothing(self):
        self.start("startup")
        self.role()
        self.assertIsNone(self.on_role(agent_id="ag1"))

    def test_role_without_view_by_design(self):
        self.start("startup")
        self.role("consult")
        self.assertIsNone(self.on_role())


class T3Faults(Base):
    def test_view_not_loaded(self):
        self.start("startup")
        self.role()
        c = core.open_store(self.h, "rw")
        c.execute("DELETE FROM view")                                # a stored view lost
        c.close()
        self.assertTrue(self.on_role().startswith("VIEW NOT LOADED"))
        self.assertTrue(self.start("compact").startswith("VIEW NOT LOADED"))

    def test_store_unreachable(self):
        self.start("startup")
        self.role()
        os.remove(paths.db(self.h))
        self.assertTrue(self.on_role().startswith("STORE UNREACHABLE"))
        self.assertTrue(self.start("compact").startswith("STORE UNREACHABLE"))

    def test_no_store_silent(self):
        env = dict(self.env, PRINCIPAL_HOME=os.path.join(self.tmp, "none"))
        self.assertIsNone(hook_view.on_start({"session_id": S, "source": "startup"}, env))

    def test_registry_state_json_silent(self):
        """F1: state.json holding the plugin's registry keys and no store_id is no store: no STORE UNREACHABLE."""
        reg = os.path.join(self.tmp, "reg")
        os.makedirs(reg)
        with open(os.path.join(reg, "state.json"), "w") as fh:
            json.dump({"projects": {}, "require_mount": False, "served_root": "/x", "sittings": {}}, fh)
        env = dict(self.env, PRINCIPAL_HOME=reg)
        for source in ("startup", "clear", "compact"):
            self.assertIsNone(hook_view.on_start({"session_id": S, "source": source}, env), source)
        self.assertEqual(os.listdir(reg), ["state.json"])


class T4Confined(Base):
    def test_role_before_startup_delivered_once(self):
        me = Actor(kind=None, session=S)
        core.open_epoch(me, "startup", home=self.h)                 # the launcher's epoch and role, before the start
        self.role()
        got = self.start("startup")
        self.assertIn("alpha asks", got)
        self.assertEqual(self.epochs(), [(1, 0, "startup")])
        self.assertIsNone(self.start("resume"))
        self.assertIsNone(self.start("clear"))

    def test_no_role_nothing(self):
        self.assertIsNone(self.start("startup"))


class T5DocsGate(Base):
    TOOLS = ("mcp__claude_ai_Claude_Docs__update", "mcp__claude_ai_Claude_Docs__batch",
             "mcp__claude_ai_Claude_Docs__create", "mcp__claude_ai_Claude_Docs__delete",
             "mcp__Claude_Docs__update", "mcp__Claude_Docs__batch", "mcp__Claude_Docs__create",
             "mcp__Claude_Docs__delete")
    READS = ("mcp__claude_ai_Claude_Docs__read", "mcp__claude_ai_Claude_Docs__query",
             "mcp__claude_ai_Claude_Docs__guide", "mcp__claude_ai_Claude_Docs__export", "Read")

    def freeze(self, v):
        st = core.read_state(self.h)
        if v is None:
            st.pop("docs_frozen", None)
        else:
            st["docs_frozen"] = v
        core.write_state(st, self.h)

    def test_frozen_denies_writes_only(self):
        g = load_gate()
        self.freeze(True)
        for t in self.TOOLS:
            out = g.decide({"tool_name": t}, self.env)
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", t)
            self.assertIn("principal", out["hookSpecificOutput"]["permissionDecisionReason"])
        for t in self.READS:
            self.assertEqual(g.decide({"tool_name": t}, self.env), {}, t)

    def test_not_frozen_or_unreadable(self):
        g = load_gate()
        for v in (False, None):
            self.freeze(v)
            for t in self.TOOLS:
                self.assertEqual(g.decide({"tool_name": t}, self.env), {}, (v, t))
        os.chmod(paths.state_json(self.h), 0)
        try:
            self.assertEqual(g.decide({"tool_name": self.TOOLS[0]}, self.env), {})
        finally:
            os.chmod(paths.state_json(self.h), 0o600)

    def test_subprocess(self):
        self.freeze(True)
        gate = os.path.join(ROOT, "hooks", "docs-write-gate.py")
        p = subprocess.run([sys.executable, gate], input=json.dumps({"tool_name": self.TOOLS[0]}).encode(),
                           capture_output=True, env=self.env, timeout=60)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        p = subprocess.run([sys.executable, gate], input=json.dumps({"tool_name": self.READS[0]}).encode(),
                           capture_output=True, env=self.env, timeout=60)
        self.assertEqual(p.stdout.strip(), b"")


class T6HooksJson(unittest.TestCase):
    def test_store_hooks_json(self):
        with open(os.path.join(ROOT, "hooks", "store-hooks.json")) as fh:
            d = json.load(fh)
        cmds = [h["command"] for evs in d["hooks"].values() for e in evs for h in e["hooks"]]
        self.assertTrue(cmds)
        for c in cmds:
            self.assertTrue("bin/principal\" hook " in c or "docs-write-gate.py" in c, c)
        self.assertEqual(set(d["hooks"]), {"PreToolUse", "PostToolUse", "PostToolUseFailure", "UserPromptSubmit",
                                           "Stop", "SessionStart"})

    def test_live_files_unchanged(self):
        p = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", ".claude-plugin/plugin.json"], cwd=ROOT)
        self.assertEqual(p.returncode, 0, ".claude-plugin/plugin.json")
        # build7 B2: hooks.json gains the launch gate; the store's own hook stays out of it
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            live = fh.read()
        for word in ("store-hooks", "principal hook", "tools/store", "cli.py"):
            self.assertNotIn(word, live)
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json")) as fh:
            self.assertNotIn("store-hooks", fh.read())


if __name__ == "__main__":
    unittest.main()
