"""Tests of hooks/store-hooks.json and that hooks/hooks.json, which the harness reads, holds each of its entries."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from test_store_hook_view import ROOT


#: the server whose tools may stand in for ArtifactData (test_page_stand_in.py)
PAGE_SERVER = "^mcp__(.*_)?[Cc]laude[-_][Aa]rtifacts__"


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
                self.assertTrue(re.search(gate[0], "mcp__%s__%s" % (server, verb)), (server, verb))
            # by search, as a pattern may be read: a longer name of another connector starts no process
            for verb in ("read", "guide", "update_file", "create_event"):
                self.assertFalse(re.search(gate[0], "mcp__%s__%s" % (server, verb)), (server, verb))
        self.assertEqual(of("PostToolUse", "post"), {"Bash", "ArtifactData", PAGE_SERVER})
        self.assertEqual(of("PostToolUseFailure", "failure"), {"Bash"})

    def test_the_live_docs_gate_takes_the_page_tool(self):
        """hooks.json itself: both servers' Docs tools and the page tool, by its whole name; read by search and by whole
        match, as a pattern may be."""
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            live = json.load(fh)["hooks"]["PreToolUse"]
        gate = [e["matcher"] for e in live for h in e["hooks"] if "docs-write-gate.py" in h["command"]]
        self.assertEqual(len(gate), 1)
        for how in (re.search, re.fullmatch):
            for tool in ["Artifact"] + ["mcp__%s__%s" % (s, v) for s in ("Claude_Docs", "claude_ai_Claude_Docs")
                                        for v in ("update", "batch", "create", "delete")]:
                self.assertTrue(how(gate[0], tool), tool)
            for tool in ("ArtifactData", "ArtifactComments", "XArtifact", "mcp__Claude_Docs__read", "Read", "Agent"):
                self.assertFalse(how(gate[0], tool), tool)

    def test_live_files_hold_every_entry(self):
        """The switch, wave B: each entry stands in hooks.json as store-hooks.json keeps it, once, beside the others."""
        with open(os.path.join(ROOT, "hooks", "store-hooks.json")) as fh:
            kept = json.load(fh)["hooks"]
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            live = json.load(fh)["hooks"]
        for event, entries in kept.items():
            for e in entries:
                self.assertEqual(live.get(event, []).count(e), 1, (event, e.get("matcher")))

        def ours(d):
            return sorted((ev, h["command"]) for ev, es in d.items() for e in es for h in e["hooks"]
                          if "bin/principal" in h["command"] or "docs-write-gate" in h["command"])
        self.assertEqual(ours(live), ours(kept))            # none that is not kept there: a stale matcher runs twice
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json")) as fh:
            self.assertNotIn("hooks", json.load(fh))         # the harness reads hooks/hooks.json by its place

    def test_every_live_command_runs_with_no_store_and_says_nothing(self):
        """Each command as hooks.json words it, by a shell, on a home with no store: exit 0 and no word, no file made."""
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            live = json.load(fh)["hooks"]
        tmp = tempfile.mkdtemp(prefix="principal-live-")
        self.addCleanup(shutil.rmtree, tmp, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PRINCIPAL_", "CLAUDE_"))}
        env.update(HOME=tmp, CLAUDE_PLUGIN_ROOT=ROOT, PRINCIPAL_HOME=os.path.join(tmp, "none"),
                   PYTHONDONTWRITEBYTECODE="1")
        ran = 0
        for event, entries in live.items():
            for e in entries:
                for h in e["hooks"]:
                    if "bin/principal" not in h["command"] and "docs-write-gate" not in h["command"]:
                        continue
                    tool = "mcp__made_up__update" if "docs" in h["command"] else "Bash"
                    call = {"hook_event_name": event, "session_id": "s1", "cwd": tmp, "tool_name": tool,
                            "tool_use_id": "t1", "tool_input": {"command": "principal health"},
                            "tool_response": {"stdout": "", "stderr": ""}, "prompt": "made-up", "source": "startup"}
                    p = subprocess.run(["/bin/sh", "-c", h["command"]], input=json.dumps(call), text=True,
                                       capture_output=True, env=env, cwd=tmp, timeout=60)
                    self.assertEqual((p.returncode, p.stdout.strip() in ("", "{}"), p.stderr), (0, True, ""),
                                     (event, h["command"], p.stdout))
                    ran += 1
        self.assertEqual(ran, 8)
        self.assertEqual(os.listdir(tmp), [])


if __name__ == "__main__":
    unittest.main()
