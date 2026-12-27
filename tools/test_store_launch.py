"""Tests of the launch gate's third rule (hooks/launch-gate.py): the kinds no launcher starts once the record is the
store. Made-up data and temporary homes only. Run: cd tools && python3 -m unittest test_store_launch"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GATE = os.path.join(ROOT, "hooks", "launch-gate.py")
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import record  # noqa: E402
from store import core  # noqa: E402

COMMANDS = {"clean-reader": "principal seal-turn", "question-reader": "principal draft-question",
            "grader": "principal grade", "import-fetcher": "the copy is done"}
SPEAKER = {"agent_type": "principal:interviewer"}
COORD = {"agent_type": "principal:coordinator", "agent_id": "a1"}
LAUNCHERS = (SPEAKER, COORD, {}, {"agent_type": "principal:reviewer", "agent_id": "a2"},
             {"agent_type": "general-purpose", "agent_id": "a3"})
OTHERS = ("recorder", "comparer", "reviewer", "checker", "ai-recorder")


class Launch(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        self.top = os.path.dirname(self.h)
        self.env = {"PRINCIPAL_HOME": self.h, "PATH": os.environ["PATH"], "HOME": self.top}
        self.p = os.path.join(self.top, "project")            # one that uses the plugin
        os.makedirs(os.path.join(self.p, ".principal"))
        with open(os.path.join(self.p, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
            json.dump({"artifact": "https://example.invalid/artifact/doc-made-up"}, fh)
        spec = importlib.util.spec_from_file_location("launch_gate", GATE)
        self.g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.g)

    def at(self, where):
        """`files`, `store`, or a fault: the two places differ."""
        record.set_made_up(self.h, "store" if where == "store" else "files")
        if where == "fault":
            st = core.read_state(self.h)
            st["record"] = "store"
            core.write_state(st, self.h)
            with self.assertRaises(record.RecordFault):
                record.read(self.h)

    def said(self, kind, who=COORD, cwd=None):
        """The reason of a denial, or None."""
        out = self.g.decide(dict(who, tool_name="Agent", session_id="sess-1", cwd=cwd or self.p,
                                 tool_input={"subagent_type": kind, "prompt": "p"}), self.env)
        if not out:
            return None
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        return out["hookSpecificOutput"]["permissionDecisionReason"]

    def test_retired_kinds_at_store_by_any_launcher(self):
        self.at("store")
        for kind, command in COMMANDS.items():
            for who in LAUNCHERS:
                for name in ("principal:" + kind, kind, " Principal:%s " % kind.title()):
                    got = self.said(name, who)
                    self.assertTrue(got and got.startswith("retired-kind: %s, " % kind), (name, who, got))
                    self.assertIn(command, got)

    def test_at_files_all_is_as_it_was(self):
        self.at("files")
        for kind in ("clean-reader", "question-reader", "grader", "fetcher"):
            for who in LAUNCHERS[1:]:
                self.assertIsNone(self.said("principal:" + kind, who), (kind, who))
            self.assertEqual(self.said("principal:" + kind, SPEAKER), self.g.SPEAKER)
        for who in LAUNCHERS[2:]:
            self.assertEqual(self.said("principal:import-fetcher", who), self.g.REFUSED)
        self.assertIn("not offered", self.said("principal:import-fetcher"))

    def test_the_copy_at_files_is_not_stopped(self):
        self.at("files")
        self.g.offered = lambda env, cwd: True
        self.assertIsNone(self.said("principal:import-fetcher"))
        for where in ("store", "fault"):                      # the stricter of the two rules holds
            self.at(where)
            self.assertTrue(self.said("principal:import-fetcher"), where)

    def test_a_fetcher(self):
        dictate = {}                                          # a session of no kind, outside a sitting
        self.at("files")
        self.assertIsNone(self.said("principal:fetcher", dictate))
        self.at("store")
        self.assertIsNone(self.said("principal:fetcher"))
        self.assertIsNone(self.said("fetcher"))
        no_id = {"agent_type": "principal:coordinator"}       # a main thread of the name is no helper
        for who in (dictate, no_id) + LAUNCHERS[3:]:
            for name in ("principal:fetcher", "fetcher"):
                self.assertEqual(self.said(name, who), self.g.READS, (name, who))
        self.assertTrue(self.said("principal:fetcher", SPEAKER))
        self.at("fault")
        self.assertIsNone(self.said("principal:fetcher"))
        self.assertIn("cannot be told", self.said("principal:fetcher", dictate))

    def test_on_a_fault(self):
        self.at("fault")
        for kind in COMMANDS:
            for who in LAUNCHERS:
                got = self.said("principal:" + kind, who)
                self.assertTrue(got and "cannot be told" in got, (kind, who, got))
                self.assertNotIn("retired-kind", got)         # that would say the record is the store

    def test_record_py_not_loading_is_a_fault(self):
        self.at("files")
        self.g.RECORD = os.path.join(self.top, "no-such.py")
        self.assertIn("cannot be told", self.said("principal:grader"))

    def test_a_word_of_the_record_that_is_not_known_is_a_fault(self):
        """record.py says `files` or `store`; another word, from a later record.py, is not taken as told."""
        self.at("files")
        self.g.RECORD = os.path.join(self.top, "later.py")
        cut = json.dumps({"tool_name": "Agent", "tool_input": {"subagent_type": "principal:grader"}})[:-1].encode()
        for word in ("mirror", "", "STORE", True, None):
            with open(self.g.RECORD, "w", encoding="utf-8") as fh:
                fh.write("class F:\n    record = %r\n\n\ndef read(home=None):\n    return F\n" % (word,))
            self.assertIsNone(self.g.record_is(self.env), word)
            for kind in tuple(COMMANDS) + ("fetcher",):
                self.assertEqual(self.said("principal:" + kind, {}), self.g.FAULT % kind, (word, kind))
            self.assertIsNone(self.said("principal:fetcher"), word)   # the coordinator's
            self.assertTrue(self.g.unparsed(cut), word)

    def test_no_store_and_no_key_is_files(self):
        empty = tempfile.mkdtemp(prefix="principal-none-")
        self.addCleanup(shutil.rmtree, empty, True)
        self.env.update(PRINCIPAL_HOME=os.path.join(empty, "none"))
        for kind in ("clean-reader", "question-reader", "grader", "fetcher"):
            self.assertIsNone(self.said("principal:" + kind, {}, cwd=empty), kind)
        self.assertEqual(os.listdir(empty), [])

    def test_another_plugin_s_and_a_project_s_own_agents_pass(self):
        bare = os.path.join(self.top, "bare")                 # a project that does not use the plugin
        os.makedirs(bare)
        for where in ("store", "fault"):
            self.at(where)
            for kind in ("clean-reader", "question-reader", "grader", "fetcher"):
                self.assertIsNone(self.said("another:" + kind, {}), (where, kind))
                self.assertIsNone(self.said(kind, {}, cwd=bare), (where, kind))

    def test_every_other_kind_is_launched_and_the_record_not_asked(self):
        for where in ("files", "store", "fault"):
            self.at(where)
            self.g.record_is = None                           # asking it would raise
            for kind in OTHERS:
                self.assertIsNone(self.said("principal:" + kind), (where, kind))
            self.assertIsNone(self.said("general-purpose", {}))
            self.assertIsNone(self.said("principal:coordinator", SPEAKER))
            self.assertIsNone(self.said(None, {}))

    def test_a_cwd_that_cannot_be_read(self):
        self.at("store")
        self.assertIn("retired-kind", self.said("grader", {}, cwd=self.p + "\x00x"))
        self.assertTrue(self.said("fetcher", {}, cwd=self.p + "\x00x"))

    def test_as_the_harness_runs_it(self):
        def run(raw):
            p = subprocess.run([sys.executable, "-B", GATE], input=raw, capture_output=True, env=self.env, cwd=self.p,
                               timeout=60)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            return json.loads(p.stdout).get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
        whole = json.dumps({"tool_name": "Agent", "cwd": self.p, "tool_input": {"subagent_type": "principal:grader"}})
        escaped = whole.replace("grader", "gr\\u0061der")
        for where, want in (("files", False), ("store", True), ("fault", True)):
            self.at(where)
            for raw in (whole, whole[:-1], escaped[:-1], whole[:whole.index("grader") + 6]):     # the last three cut off
                self.assertEqual(run(raw.encode()), want, (where, raw))
            self.assertFalse(run(whole.replace("grader", "recorder")[:-1].encode()), where)


if __name__ == "__main__":
    unittest.main()
