"""Tests of the docs-write gate (hooks/docs-write-gate.py).

Temporary PRINCIPAL_HOME. Run: cd tools && python3 -m unittest test_docs_gate"""

import json
import os
import subprocess
import sys
import unittest

from test_store_hook_view import ROOT, Base, load_gate
from store import core, paths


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

if __name__ == "__main__":
    unittest.main()
