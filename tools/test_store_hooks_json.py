"""Tests of hooks/store-hooks.json and that the live hook files leave it out."""

import json
import os
import re
import subprocess
import unittest

from test_store_hook_view import ROOT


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

    def test_matchers(self):
        """INV-hooks 7 and 13: every tool that names a path or runs a shell; the page's writes after they succeed."""
        with open(os.path.join(ROOT, "hooks", "store-hooks.json")) as fh:
            d = json.load(fh)["hooks"]

        def of(event, name):
            return {t for e in d[event] for h in e["hooks"] if h["command"].endswith(" hook " + name)
                    for t in e["matcher"].split("|")}
        self.assertEqual(of("PreToolUse", "pre"), {"Bash", "Monitor", "Read", "Edit", "Write", "MultiEdit",
                                                   "NotebookEdit", "Grep", "Glob"})
        # the docs gate: the server's name is the user's to give, so any one's; its four writing tools alone
        gate = [e["matcher"] for e in d["PreToolUse"] for h in e["hooks"] if "docs-write-gate.py" in h["command"]]
        self.assertEqual(len(gate), 1)
        for server in ("Claude_Docs", "claude_ai_Claude_Docs", "made_up_server", "another-one"):
            for verb in ("update", "batch", "create", "delete"):
                self.assertTrue(re.fullmatch(gate[0], "mcp__%s__%s" % (server, verb)), (server, verb))
            for verb in ("read", "guide", "update_file", "create_event"):
                self.assertFalse(re.fullmatch(gate[0], "mcp__%s__%s" % (server, verb)), (server, verb))
        self.assertEqual(of("PostToolUse", "post"), {"Bash", "ArtifactData"})
        self.assertEqual(of("PostToolUseFailure", "failure"), {"Bash"})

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
