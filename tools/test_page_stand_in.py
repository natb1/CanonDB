"""The tools a session may hold in the place of `ArtifactData`, those of a `claude-artifacts` server: no gate can read what
they write and no hook what they answer, so each is refused before it runs unless plainly a read; one that ran all the
same is no ack, and is said. Made-up payloads and temporary homes only."""

import json
import os
import re
import subprocess
import sys
import unittest

import test_docs_gate as docs
import test_page_capture as capture
from store import project

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = "mcp__claude-artifacts__"
STAND_INS = (SERVER + "db_write", SERVER + "db_write_files")
WRITES = STAND_INS + tuple(SERVER + w for w in ("db_delete", "publish", "db_read_and_write", "get_or_create", "run", "",
                                                "Read", "db")) + ("mcp__claude_ai_Claude_Artifacts__db_write",)
READS = tuple(SERVER + w for w in ("db_read", "db_list", "db_query", "read_file", "get"))
GIVEN = {STAND_INS[0]: {"slug": "made-up", "collection": "ordo", "doc_id": "rule", "data": {}, "ifVersion": 2},
         STAND_INS[1]: {"slug": "made-up", "files": [{"collection": "ordo", "doc_id": "rule", "path": "/x"}]}}


def matchers(event, program):
    with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as fh:
        return [e.get("matcher", "") for e in json.load(fh)["hooks"][event] for h in e["hooks"] if program in h["command"]]


class Gate_(docs.Base):
    def ask(self, tool, ti=None, **more):
        got = self.g.decide({"tool_name": tool, "session_id": "s", "cwd": self.p,
                             "tool_input": GIVEN.get(tool, {"slug": "made-up"}) if ti is None else ti, **more}, self.env)
        return got and got["hookSpecificOutput"]["permissionDecisionReason"]


class Gate(Gate_):
    def setUp(self):
        super().setUp()
        self.freeze()

    def test_before_the_switch_no_call_gets_a_word(self):
        """At `files` with nothing frozen the plugin has no opinion of these tools, as it had none before the switch."""
        docs.record.set_flag(docs.USER, frozen="", home=self.h)
        for tool in WRITES + READS:
            for agent in (None, "principal:interviewer", "principal:recorder", "general-purpose"):
                for ti in (GIVEN[STAND_INS[0]], {"slug": docs.LINK + docs.DOC}, "text", None):
                    got = self.g.decide({"tool_name": tool, "session_id": "s", "cwd": self.p, "agent_type": agent,
                                         "tool_input": ti}, self.env)
                    self.assertEqual(got, {}, (tool, agent, ti))
        gate = os.path.join(ROOT, "hooks", "docs-write-gate.py")
        whole = json.dumps({"tool_name": STAND_INS[0], "tool_input": GIVEN[STAND_INS[0]], "cwd": self.p})
        for raw in (whole, whole[:-3]):
            done = subprocess.run([sys.executable, "-B", gate], input=raw, text=True, capture_output=True, env=self.env,
                                  cwd=self.p, timeout=60)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_a_key_file_s_mark_alone_or_one_not_to_be_read_is_the_switch_begun(self):
        docs.record.set_flag(docs.USER, frozen="", home=self.h)
        self.assertFalse(self.ask(STAND_INS[0]))
        self.key(docs.DOC, frozen=True)
        self.assertIn("page-tool-unjudged", self.ask(STAND_INS[0]))
        with open(os.path.join(self.p, ".principal", "notebook.json"), "w") as fh:
            fh.write("{")
        self.assertIn("page-tool-unjudged", self.ask(STAND_INS[0]))

    def test_a_flag_that_cannot_be_told_is_the_switch_begun(self):
        docs.record.set_flag(docs.USER, frozen="", home=self.h)
        self.state(docs_frozen=docs.DOC)                    # the two places differ
        self.assertIn("page-tool-unjudged", self.ask(STAND_INS[0]))

    def test_each_write_is_refused_frozen_or_at_store_of_whoever_makes_it(self):
        for store in (False, True):
            if store:
                docs.record.set_made_up(self.h, "store")
            for tool in WRITES:
                for agent in (None, "principal:interviewer", "principal:recorder", "general-purpose"):
                    said = self.ask(tool, agent_type=agent)
                    self.assertTrue(said and said.startswith("page-tool-unjudged: "), (tool, agent))
                    self.assertIn("Use `ArtifactData`; where this session does not have it, stop", said)
            self.assertFalse(self.ask("ArtifactData", {"action": "set", "url": "u", "collection": "ordo", "doc_id": "a"}))

    def test_a_plain_read_passes(self):
        for tool in READS:
            self.assertFalse(self.ask(tool), tool)
            self.assertFalse(self.ask(tool, agent_type="general-purpose"), tool)

    def test_a_read_that_gives_what_a_write_gives_is_refused(self):
        for ti in ({"slug": "a", "files": []}, {"slug": "a", "ifVersion": 1}, {"writes": []}, {"action": "set"}, "text", [], None):
            got = self.g.decide({"tool_name": READS[0], "cwd": self.p, "tool_input": ti}, self.env)
            self.assertIn("page-tool-unjudged", json.dumps(got), ti)

    def test_an_action_that_is_no_word_is_a_write_and_raises_nothing(self):
        kinds = self.g._load("made_up_kinds", self.g.KINDS)
        for act in ([], {}, ["read"], None, 7, True):
            self.assertEqual(kinds.page_stand_in(READS[0], {"slug": "a", "action": act}), "write", act)
            self.assertIn("page-tool-unjudged", self.ask(READS[0], {"slug": "a", "action": act}), act)

    def test_a_read_no_gate_can_hold_is_refused(self):
        for agent in ("principal:interviewer", "principal:coordinator", "principal:clean-reader"):
            self.assertTrue(self.ask(READS[0], agent_type=agent), agent)
        self.assertTrue(self.ask(READS[0], {"slug": docs.LINK + docs.DOC}, agent_type="general-purpose"))
        self.assertFalse(self.ask(READS[0], {"slug": docs.LINK + docs.OTHER}, agent_type="general-purpose"))

    def test_as_the_harness_runs_it(self):
        """The process: a call of it, and one that cannot be read."""
        gate = os.path.join(ROOT, "hooks", "docs-write-gate.py")
        whole = json.dumps({"tool_name": STAND_INS[0], "tool_input": GIVEN[STAND_INS[0]], "cwd": self.p})
        for raw in (whole, whole[:-3]):
            done = subprocess.run([sys.executable, "-B", gate], input=raw, text=True, capture_output=True, env=self.env,
                                  cwd=self.p, timeout=60)
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            self.assertIn('"deny"', done.stdout)
            self.assertIn("page-tool-unjudged", done.stdout)


class Elsewhere(Gate_):
    """A project with no notebook: a stand-in gets no word unless it names what is this home's."""

    PAGE = "https://page.invalid/artifact/22222222-3333-4444-5555-666666666666"
    THEIRS = "33333333-4444-5555-6666-777777777777"

    def setUp(self):
        super().setUp()
        self.away = os.path.join(os.path.dirname(self.h), "unrelated")
        os.makedirs(self.away)
        docs.record.set_made_up(self.h, "store")            # the switch done; which notebook was frozen is each test's

    def said(self, *names, tool=STAND_INS[0], **more):
        return self.ask(tool, {"slug": "x", "data": {"deep": [{"to": n} for n in names]}, "ifVersion": 1}, cwd=self.away,
                        **more)

    def test_an_unrelated_write_passes_with_no_word(self):
        self.freeze()
        for tool in WRITES:
            for agent in (None, "general-purpose"):
                self.assertFalse(self.said("made-up", docs.LINK + docs.OTHER, tool=tool, agent_type=agent), (tool, agent))

    def test_one_that_names_the_frozen_notebook_is_refused(self):
        self.assertFalse(self.said(docs.LINK + docs.DOC))
        self.freeze()
        for name in (docs.LINK + docs.DOC, docs.DOC.upper()):
            self.assertIn("page-tool-unjudged", self.said(name))
        self.assertFalse(self.ask(READS[0], {"slug": docs.LINK + docs.DOC}, cwd=self.away))     # a read is no write

    def test_one_that_names_a_recorded_project_s_notebook_is_refused(self):
        self.assertFalse(self.said(docs.LINK + self.THEIRS))
        self.state(projects={"notebook:%s#made-up" % (docs.LINK + self.THEIRS): self.away})
        self.assertIn("page-tool-unjudged", self.said(docs.LINK + self.THEIRS))
        self.assertFalse(self.said(docs.LINK + docs.OTHER))

    def test_one_that_names_a_page_the_user_gave_their_word_on_is_refused(self):
        self.assertFalse(self.said(self.PAGE))
        project.page_word(docs.USER, "give", self.PAGE, home=self.h)
        self.assertIn("page-tool-unjudged", self.said(self.PAGE))
        self.assertFalse(self.said(docs.LINK + docs.OTHER))

    def test_what_cannot_be_told_is_refused(self):
        self.assertTrue(self.ask(STAND_INS[0], cwd=""))
        with open(os.path.join(self.h, "store", "page-word.json"), "w") as fh:
            fh.write("{")
        self.assertIn("page-tool-unjudged", self.said("made-up"))

    def test_a_call_that_cannot_be_read(self):
        gate = os.path.join(ROOT, "hooks", "docs-write-gate.py")
        self.freeze()
        for name, denied in (("made-up", False), (docs.DOC, True)):
            raw = json.dumps({"tool_name": STAND_INS[0], "cwd": self.away, "tool_input": {"slug": name}})[:-1]
            done = subprocess.run([sys.executable, "-B", gate], input=raw, text=True, capture_output=True, env=self.env,
                                  cwd=self.away, timeout=60)
            self.assertEqual(("page-tool-unjudged" in done.stdout, done.returncode, done.stderr), (denied, 0, ""), name)


class Matchers(unittest.TestCase):
    def test_each_hook_starts_for_every_tool_of_the_server(self):
        for event, program in (("PreToolUse", "docs-write-gate.py"), ("PostToolUse", "page-capture.py"),
                               ("PostToolUse", "hook post"), ("PostToolUseFailure", "page-capture.py")):
            for tool in WRITES + READS:
                self.assertTrue(any(re.search(m, tool) for m in matchers(event, program)), (event, program, tool))
            for tool in ("mcp__Claude_Docs__read", "mcp__other__db_write", "ArtifactComments"):
                self.assertFalse(any(re.search(m, tool) for m in matchers(event, program)), (event, program, tool))


class Capture(capture.Base):
    """One that ran all the same, while the first import's window stands."""

    def ran(self, tool, ti, **kw):
        c = dict(self.call(ti, **kw), tool_name=tool)
        self.run_hook(c)
        return c["tool_use_id"]

    def test_a_write_is_of_any_collection_and_a_read_is_nothing(self):
        self.window()
        for tool in STAND_INS:
            rec = self.record("w", self.ran(tool, {**GIVEN[tool], "action": "list"}))
            self.assertEqual((rec["kind"], rec["collections"], rec["failed"]), ("write", ["*"], False))
        self.assertTrue(self.record("w", self.ran(STAND_INS[0], GIVEN[STAND_INS[0]], event="PostToolUseFailure"))["failed"])
        rec = self.record("w", self.ran(READS[0], {"slug": "made-up", "action": ["read"]}))      # no word: not left out
        self.assertEqual(rec["collections"], ["*"])
        n = len(self.entries())
        self.ran(READS[0], {"slug": "made-up", "collection": "ordo"})
        self.assertEqual(len(self.entries()), n)


if __name__ == "__main__":
    unittest.main()
