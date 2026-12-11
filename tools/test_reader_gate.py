"""The readers' read gate: for the clean reader a file in the sitting's
questions directory, outside the checkout, for the question reader a line's
question, for the comparer a line's files, and for the three the notebook's
filtered views and nothing else, no read of the connector among it; every
other turn keeps what the harness gives it. Run as a process, as the harness runs it."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
GATE = os.path.join(ROOT, "hooks", "reader-gate.py")
HOOKS = os.path.join(ROOT, "hooks", "hooks.json")


class ReaderGateTest(unittest.TestCase):
    def setUp(self):
        self.checkout = tempfile.mkdtemp()
        # a session's scratchpad stands under /tmp/claude-*/…/scratchpad
        self.base = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.scratch = os.path.join(self.base, "-home-u-proj", "s", "scratchpad", "sit")
        self.addCleanup(shutil.rmtree, self.checkout, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        for sub in ("questions", "answers", "replies", "results", "sealed", "rows",
                    "replies/questions"):
            os.makedirs(os.path.join(self.scratch, sub), exist_ok=True)
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT")}
        self.env["HOME"] = self.home

    def define(self):
        os.makedirs(os.path.join(self.checkout, ".claude", "agents"), exist_ok=True)
        shutil.copy(os.path.join(ROOT, "agents", "clean-reader.md"),
                    os.path.join(self.checkout, ".claude", "agents", "clean-reader.md"))

    def run_hook(self, agent, path, tool="Read", raw=None, cwd=None, env=None, gate=GATE):
        c = {"cwd": cwd or self.checkout, "tool_name": tool, "tool_input": {"file_path": path}}
        if agent is not None:
            c["agent_type"] = agent
        done = subprocess.run([sys.executable, "-B", gate],
                              input=raw if raw is not None else json.dumps(c).encode(),
                              capture_output=True, timeout=60, env=env or self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stderr, b"")
        return json.loads(done.stdout)

    def decision(self, agent, path, **kw):
        return self.run_hook(agent, path, **kw)["hookSpecificOutput"]["permissionDecision"]

    def test_the_question_it_was_handed(self):
        self.define()
        for agent in ("principal:clean-reader", "clean-reader"):
            self.assertEqual(self.decision(agent, self.scratch + "/questions/3.md"), "allow")

    def test_both_shapes_of_a_session_s_scratch(self):
        """Minor 12: a session's scratchpad under /tmp, and a job's
        ~/.claude/jobs/<id>/tmp; any other place under ~/.claude is refused."""
        for path in (self.scratch + "/claude-1000/-home-u-proj/0b7c6f2e-1d2a-4c3b-9e8f-"
                     "7a6b5c4d3e2f/scratchpad/sit/questions/1.md",
                     self.home + "/.claude/jobs/0f82a3c4/tmp/sit/questions/1.md"):
            self.assertEqual(self.decision("principal:clean-reader", path), "allow", path)
        for path in (self.home + "/.claude/projects/x/questions/1.md",
                     self.home + "/.claude/jobs/0f82a3c4/questions/1.md",
                     ROOT + "/questions/1.md"):
            self.assertEqual(self.decision("principal:clean-reader", path), "deny", path)

    def test_minor_5_a_cwd_inside_the_project(self):
        """The project is found from a cwd below it, by its mark or by
        CLAUDE_PROJECT_DIR, and a question inside it is refused."""
        os.makedirs(os.path.join(self.checkout, ".principal"))
        sub = os.path.join(self.checkout, "sub")
        os.makedirs(os.path.join(self.checkout, "questions"))
        os.makedirs(sub)
        inside = self.checkout + "/questions/1.md"
        self.assertEqual(self.decision("principal:clean-reader", inside, cwd=sub), "deny")
        bare = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        os.makedirs(os.path.join(bare, "questions"))
        os.makedirs(os.path.join(bare, "sub"))
        env = dict(self.env, CLAUDE_PROJECT_DIR=bare)
        self.assertEqual(self.decision("principal:clean-reader", bare + "/questions/1.md",
                                       cwd=os.path.join(bare, "sub"), env=env), "deny")
        # outside the project, but under no scratch root: no opinion (round 1c's minor 5)
        self.assertEqual(self.run_hook("principal:clean-reader", bare + "/questions/1.md",
                                       cwd=os.path.join(bare, "sub")), {})

    def test_minor_6_a_bare_name_the_project_does_not_define_as_ours(self):
        for agent in ("clean-reader", "other:clean-reader"):
            self.assertEqual(self.run_hook(agent, self.scratch + "/answers/3.md"), {}, agent)
        self.define()
        self.assertEqual(self.decision("clean-reader", self.scratch + "/answers/3.md"), "deny")

    def test_everything_else_the_sitting_keeps_is_refused(self):
        s = self.scratch
        for path in (s + "/answers/3.md", s + "/replies/s1-b1-r1-seal",
                     s + "/results/s1-b1-r1-seal.json", s + "/sealed/3.md",
                     s + "/rows/s1-b1-r1-record.json", s + "/replies/questions/3.md",
                     # the record of predictions the speaker reads and the reader never
                     s + "/speaker/stamp.txt", s + "/predictions/r1.txt",
                     s + "/graph.json", s + "/lines/l1/1/place.json",
                     s + "/questions/../answers/3.md", s + "/questions",
                     s + "/q/questions.md", os.path.expanduser("~/.claude/projects/x.jsonl"),
                     "/etc/passwd", "questions/3.md", ""):
            with self.subTest(path=path):
                self.assertEqual(self.decision("principal:clean-reader", path), "deny")

    def test_a_questions_directory_inside_the_checkout_admits_nothing(self):
        os.makedirs(os.path.join(self.checkout, "questions"))
        self.assertEqual(self.decision("principal:clean-reader",
                                       self.checkout + "/questions/3.md"), "deny")

    def test_a_link_into_a_forbidden_directory_is_refused(self):
        os.symlink(os.path.join(self.scratch, "answers", "3.md"),
                   os.path.join(self.scratch, "questions", "4.md"))
        self.assertEqual(self.decision("principal:clean-reader",
                                       self.scratch + "/questions/4.md"), "deny")

    def test_another_tool_is_refused_to_the_reader(self):
        self.assertEqual(self.decision("principal:clean-reader",
                                       self.scratch + "/questions/3.md", tool="Grep"), "deny")

    def test_every_other_turn_gets_no_opinion(self):
        # the comparer is guarded too (ComparerGateTest)
        for agent in (None, "", "principal:grader", "principal:interviewer", "fork",
                      "principal:recorder"):
            with self.subTest(agent=agent):
                self.assertEqual(self.run_hook(agent, self.scratch + "/answers/3.md"), {})

    def test_input_that_does_not_parse_is_no_opinion(self):
        self.assertEqual(self.run_hook(None, "", raw=b"{oops"), {})
        self.assertEqual(self.run_hook(None, "", raw=b'{"agent_type": "fork", oops'), {})

    def test_minor_4_input_that_does_not_parse_is_refused_to_the_reader(self):
        for raw in (b'{"agent_type": "principal:clean-reader", oops',
                    b'{"agent_type": "clean-reader", "x": "\xff"',
                    b'{"agent_type": "principal:clean-reader", "x": '
                    + b"[" * 200000 + b"]" * 200000 + b"}"):
            got = self.run_hook(None, "", raw=raw)
            self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_minor_7_a_manifest_that_cannot_be_read_fails_closed(self):
        plugin = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, plugin, ignore_errors=True)
        shutil.copytree(os.path.join(ROOT, "hooks"), os.path.join(plugin, "hooks"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(os.path.join(ROOT, "agents"), os.path.join(plugin, "agents"))
        gate = os.path.join(plugin, "hooks", "reader-gate.py")
        for agent in ("principal:clean-reader", "x:clean-reader"):
            got = self.run_hook(agent, self.scratch + "/answers/3.md", gate=gate)
            self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny", agent)

    def test_1c_minor_5_outside_a_scratch_root_no_opinion(self):
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        for path in ("/etc/questions/x", self.home + "/.ssh/questions/id",
                     other + "/questions/x"):
            with self.subTest(path=path):
                self.assertEqual(self.run_hook("principal:clean-reader", path), {})
        for path in (self.scratch + "/coordinator/questions/x.md",
                     self.scratch + "/check/questions/x.md"):
            with self.subTest(path=path):
                self.assertEqual(self.decision("principal:clean-reader", path), "deny")
        self.assertEqual(self.decision("principal:clean-reader",
                                       self.scratch + "/questions/x.md"), "allow")

    def test_the_gate_fires_on_read(self):
        with open(HOOKS, encoding="utf-8") as fh:
            entries = json.load(fh)["hooks"]["PreToolUse"]
        self.assertIn({"matcher": "Read|.*Claude_Docs__.*", "hooks": [{
            "type": "command",
            "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/reader-gate.py\""}]}, entries)


class QuestionReaderGateTest(unittest.TestCase):
    """The question reader: a question's `question.md` in a line's directory
    of the sitting's scratch gets no opinion, never an allow; every other read
    is refused."""

    setUp = ReaderGateTest.setUp
    run_hook = ReaderGateTest.run_hook
    decision = ReaderGateTest.decision
    AGENT = "principal:question-reader"

    def test_the_line_s_question_gets_no_opinion_and_never_an_allow(self):
        for path in (self.scratch + "/lines/l1/1/question.md",
                     self.scratch + "/lines/rotation/12/question.md",
                     self.home + "/.claude/jobs/0f82a3c4/tmp/sit/lines/l1/3/question.md"):
            with self.subTest(path=path):
                self.assertEqual(self.run_hook(self.AGENT, path), {})

    def test_everything_else_is_refused(self):
        s = self.scratch
        for path in (s + "/lines/l1/1/packet.md", s + "/lines/l1/1/draws/draw-1.json",
                     s + "/lines/l1/1/lead.json", s + "/lines/l1/1/leak.json",
                     s + "/lines/l1/drawn-1/question.md", s + "/lines/l1/01/question.md",
                     s + "/lines/l1/0/question.md", s + "/lines/l1/index",
                     s + "/lines/question.md", s + "/questions/3.md", s + "/answers/3.md",
                     s + "/replies/lines/l1/1/question.md",
                     s + "/coordinator/lines/l1/1/question.md", s + "/graph.json",
                     s + "/lines/l1/1/../2/packet.md",
                     self.checkout + "/lines/l1/1/question.md",
                     "/etc/lines/l1/1/question.md", self.home + "/.ssh/lines/l1/1/question.md",
                     "lines/l1/1/question.md", ""):
            with self.subTest(path=path):
                self.assertEqual(self.decision(self.AGENT, path), "deny")

    def test_another_tool_is_refused(self):
        self.assertEqual(self.decision(self.AGENT, self.scratch + "/lines/l1/1/question.md",
                                       tool="Grep"), "deny")

    def test_a_link_out_of_a_line_is_refused(self):
        os.makedirs(os.path.join(self.scratch, "lines", "l1", "1"))
        os.symlink(os.path.join(self.scratch, "answers", "3.md"),
                   os.path.join(self.scratch, "lines", "l1", "1", "question.md"))
        self.assertEqual(self.decision(self.AGENT, self.scratch + "/lines/l1/1/question.md"),
                         "deny")

    def test_the_clean_reader_is_not_given_a_line_s_question(self):
        self.assertEqual(self.decision("principal:clean-reader",
                                       self.scratch + "/lines/l1/1/question.md"), "deny")

    def test_input_that_does_not_parse_is_refused_to_it(self):
        got = self.run_hook(None, "", raw=b'{"agent_type": "principal:question-reader", oops')
        self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("a question reader reads", got["hookSpecificOutput"]
                      ["permissionDecisionReason"])
        got = self.run_hook(self.AGENT, self.scratch + "/answers/3.md")
        self.assertIn("a question reader reads", got["hookSpecificOutput"]
                      ["permissionDecisionReason"])

    def test_no_decision_of_the_gate_is_an_allow_for_it(self):
        with open(GATE, encoding="utf-8") as fh:
            text = fh.read()
        body = text[text.index("    if question_reader(call, env, plugin, own):"):
                    text.index("    if not guarded(call, env, plugin, own):")]
        self.assertNotIn('"allow"', body)


class SavedReadTest(unittest.TestCase):
    """A read of the notebook too large for the conversation, which the
    harness saved to a file of the session's tool-results directory: none of
    the guarded kinds reads the notebook live, so none reads such a file,
    not even one saved from a read of its own."""

    READERS = ("principal:clean-reader", "principal:question-reader", "principal:comparer")
    SESSION = "5e55a0c1-0000-4000-8000-00000000abcd"

    def setUp(self):
        ReaderGateTest.setUp(self)
        self.project = os.path.join(self.home, ".claude", "projects", "-work-proj")
        self.main = os.path.join(self.project, self.SESSION + ".jsonl")
        self.results = os.path.join(self.project, self.SESSION, "tool-results")
        os.makedirs(os.path.join(self.project, self.SESSION, "subagents"))
        os.makedirs(self.results)
        self.own = self.saved("mcp-claude_ai_Claude_Docs-read-1800000000001-aaaaaa.txt")
        self.own_json = self.saved("toolu_01Own.json")
        self.theirs = self.saved("mcp-claude_ai_Claude_Docs-read-1800000000002-bbbbbb.txt")
        self.mains = self.saved("mcp-claude_ai_Claude_Docs-read-1800000000003-cccccc.txt")
        self.fetched = self.saved("webfetch-1800000000004-dddddd.txt")
        self.bashed = self.saved("toolu_01Bash.json")
        self.stray = self.saved("mcp-claude_ai_Claude_Docs-read-1800000000005-eeeeee.txt")
        self.outside = os.path.join(self.base, "mcp-claude_ai_Claude_Docs-read-1800000000006-f.txt")
        with open(self.outside, "w") as fh:
            fh.write("{}")
        self.link = os.path.join(self.results,
                                 "mcp-claude_ai_Claude_Docs-read-1800000000007-gggggg.txt")
        os.symlink(os.path.join(self.scratch, "answers", "3.md"), self.link)
        docs = "mcp__claude_ai_Claude_Docs__read"
        self.transcript("subagents/agent-a1.jsonl", [
            (docs, "toolu_01A", self.first(self.own)),
            ("mcp__Claude_Docs__read", "toolu_01Own", self.second(self.own_json)),
            ("Bash", "toolu_01Bash", self.second(self.bashed)),
            ("WebFetch", "toolu_01Web", self.first(self.fetched)),
            (docs, "toolu_01Out", self.first(self.outside)),
            (docs, "toolu_01Link", self.first(self.link))])
        self.transcript("subagents/agent-b2.jsonl", [(docs, "toolu_01B", self.first(self.theirs))])
        with open(self.main, "w") as fh:
            fh.write(self.rows([(docs, "toolu_01M", self.first(self.mains))]))

    def saved(self, name):
        path = os.path.join(self.results, name)
        with open(path, "w") as fh:
            fh.write('[{"type": "text", "text": "{}"}]')
        return path

    @staticmethod
    def first(path):
        return ("Error: result (70,001 characters across 1 line) exceeds maximum allowed "
                "tokens. Output has been saved to %s.\nRead it in parts." % path)

    @staticmethod
    def second(path):
        return "<persisted-output>\nOutput too large (68.4KB). Full output saved to: %s\n{" % path

    @staticmethod
    def rows(calls):
        out = []
        for name, call_id, text in calls:
            out.append(json.dumps({"message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": call_id, "name": name,
                 "input": {"ref": {"object": "project", "id": "doc1"}}}]}}))
            out.append(json.dumps({"message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": call_id,
                 "content": [{"type": "text", "text": text}]}]}}))
        return "\n".join(out) + "\n"

    def transcript(self, leaf, calls):
        with open(os.path.join(self.project, self.SESSION, leaf), "w") as fh:
            fh.write(self.rows(calls))

    def run_hook(self, agent, path, agent_id="a1", transcript=None, session=None):
        c = {"cwd": self.checkout, "tool_name": "Read", "tool_input": {"file_path": path},
             "agent_type": agent, "session_id": session or self.SESSION,
             "transcript_path": transcript or self.main}
        if agent_id is not None:
            c["agent_id"] = agent_id
        done = subprocess.run([sys.executable, "-B", GATE], input=json.dumps(c).encode(),
                              capture_output=True, timeout=60, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stderr, b"")
        return json.loads(done.stdout)

    def test_even_its_own_saved_read_is_refused(self):
        own = os.path.join(self.project, self.SESSION, "subagents", "agent-a1.jsonl")
        for agent in self.READERS:
            for path in (self.own, self.own_json):
                for transcript in (self.main, own):
                    with self.subTest(agent=agent, path=path, transcript=transcript):
                        got = self.run_hook(agent, path, transcript=transcript)
                        self.assertEqual(got["hookSpecificOutput"]["permissionDecision"],
                                         "deny")

    def test_every_other_saved_file_is_refused(self):
        r = self.results
        for agent in self.READERS:
            for path in (self.theirs, self.mains, self.fetched, self.bashed, self.stray,
                         self.outside, self.link,
                         r + "/../tool-results/" + os.path.basename(self.own),
                         r + "/../../" + self.SESSION + "/tool-results/"
                         + os.path.basename(self.own),
                         os.path.relpath(self.own, self.checkout), r, self.main):
                with self.subTest(agent=agent, path=path):
                    got = self.run_hook(agent, path)
                    self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_every_other_kind_gets_no_opinion(self):
        for agent in ("principal:grader", "general-purpose"):
            self.assertEqual(self.run_hook(agent, self.theirs), {})


class FilteredViewTest(unittest.TestCase):
    """The notebook's filtered views of a job,
    `<scratch>/…/coordinator/filtered/<job id>/<file>`: no opinion, never an
    allow, to each of the three guarded kinds; the raw views beside them, and
    every other file of the coordinator's directory, refused."""

    setUp = ReaderGateTest.setUp
    run_hook = ReaderGateTest.run_hook
    decision = ReaderGateTest.decision
    KINDS = ("principal:clean-reader", "principal:question-reader", "principal:comparer")
    JOB = "seal-q3-a1b2-seal"

    def test_the_manifest_and_a_view_get_no_opinion(self):
        f = self.scratch + "/coordinator/filtered/" + self.JOB
        for agent in self.KINDS:
            for path in (f + "/manifest.json", f + "/n1a2b3c4d5e6f7a8.json",
                         self.home + "/.claude/jobs/0f82a3c4/tmp/sit/coordinator/filtered/"
                         + self.JOB + "/manifest.json"):
                with self.subTest(agent=agent, path=path):
                    self.assertEqual(self.run_hook(agent, path), {})

    def test_every_other_file_of_the_coordinator_is_refused(self):
        s, j = self.scratch, self.JOB
        for agent in self.KINDS:
            for path in (s + "/coordinator/views/" + j + "/n1.json",
                         s + "/coordinator/lists/" + j + "/doc-d1.json",
                         s + "/coordinator/results/" + j + ".json",
                         s + "/coordinator/replies/" + j,
                         s + "/coordinator/filtered/" + j,
                         s + "/coordinator/filtered/" + j + "/sub/manifest.json",
                         s + "/coordinator/filtered/not-a-job/manifest.json",
                         s + "/coordinator/filtered/" + j + "/.hidden",
                         s + "/coordinator/filtered/" + j + "/../../views/" + j + "/n1.json",
                         s + "/sealed/coordinator/filtered/" + j + "/manifest.json",
                         s + "/filtered/" + j + "/manifest.json",
                         self.checkout + "/coordinator/filtered/" + j + "/manifest.json",
                         "/etc/coordinator/filtered/" + j + "/manifest.json",
                         "coordinator/filtered/" + j + "/manifest.json"):
                with self.subTest(agent=agent, path=path):
                    self.assertEqual(self.decision(agent, path), "deny")

    def test_a_link_out_of_the_filtered_views_is_refused(self):
        f = os.path.join(self.scratch, "coordinator", "filtered", self.JOB)
        raw = os.path.join(self.scratch, "coordinator", "views", self.JOB)
        os.makedirs(f)
        os.makedirs(raw)
        with open(os.path.join(raw, "n1.json"), "w") as fh:
            fh.write("{}")
        os.symlink(os.path.join(raw, "n1.json"), os.path.join(f, "n1.json"))
        for agent in self.KINDS:
            with self.subTest(agent=agent):
                self.assertEqual(self.decision(agent, os.path.join(f, "n1.json")), "deny")

    def test_every_other_kind_gets_no_opinion(self):
        path = self.scratch + "/coordinator/views/" + self.JOB + "/n1.json"
        for agent in ("principal:fetcher", "principal:recorder", "principal:grader", None):
            with self.subTest(agent=agent):
                self.assertEqual(self.run_hook(agent, path), {})


class ComparerGateTest(unittest.TestCase):
    """The comparer: every file of a line's directory but what the line set
    aside, and the filtered views; every other read refused."""

    setUp = ReaderGateTest.setUp
    run_hook = ReaderGateTest.run_hook
    decision = ReaderGateTest.decision
    AGENT = "principal:comparer"

    def test_the_line_s_files_get_no_opinion_and_never_an_allow(self):
        s = self.scratch
        for path in (s + "/lines/l1/index", s + "/lines/l1/requirement",
                     s + "/lines/l1/1/question.md", s + "/lines/l1/1/packet.md",
                     s + "/lines/l1/1/draws/manifest.json", s + "/lines/l1/1/draws/draw-2.json",
                     s + "/lines/l1/drawn-1/draw-1.json"):
            with self.subTest(path=path):
                self.assertEqual(self.run_hook(self.AGENT, path), {})

    def test_everything_else_is_refused(self):
        s = self.scratch
        for path in (s + "/lines/l1/held/1/draws/draw-1.json", s + "/lines/l1",
                     s + "/lines/index", s + "/sealed/s1.md", s + "/predictions/s1.txt",
                     s + "/rows/r1.json", s + "/graph.json", s + "/questions/3.md",
                     s + "/answers/3.md", s + "/coordinator/views/a-b-c-seal/n1.json",
                     s + "/sealed/lines/l1/index", s + "/coordinator/lines/l1/index",
                     s + "/lines/l1/sealed/x", s + "/lines/l1/../../sealed/s1.md",
                     self.checkout + "/lines/l1/index", self.home + "/.claude/principal/brief/x",
                     "/etc/lines/l1/index", "lines/l1/index", ""):
            with self.subTest(path=path):
                self.assertEqual(self.decision(self.AGENT, path), "deny")

    def test_another_tool_is_refused(self):
        self.assertEqual(self.decision(self.AGENT, self.scratch + "/lines/l1/index",
                                       tool="Grep"), "deny")

    def test_input_that_does_not_parse_is_refused_to_it(self):
        got = self.run_hook(None, "", raw=b'{"agent_type": "principal:comparer", oops')
        self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("a comparer reads", got["hookSpecificOutput"]["permissionDecisionReason"])

    def test_no_decision_of_the_gate_is_an_allow_for_it(self):
        with open(GATE, encoding="utf-8") as fh:
            text = fh.read()
        body = text[text.index("    if comparer(call, env, plugin, own):"):
                    text.index("    if not guarded(call, env, plugin, own):")]
        self.assertNotIn('"allow"', body)


class DocsReadTest(unittest.TestCase):
    """The document connector, under any server's name: the three guarded
    kinds are refused every verb but its guide and, for the comparer, the
    update the notebook's write gate decides; every other turn gets no
    opinion."""

    setUp = ReaderGateTest.setUp
    KINDS = ("principal:clean-reader", "principal:question-reader", "principal:comparer")
    PREFIXES = ("mcp__claude_ai_Claude_Docs__", "mcp__Claude_Docs__", "mcp__other_Claude_Docs__")

    def call(self, agent, tool, tool_input=None, raw=None):
        c = {"cwd": self.checkout, "tool_name": tool,
             "tool_input": tool_input if tool_input is not None
             else {"ref": {"object": "node", "id": "n1"}, "payload": {"kind": "view"}}}
        if agent is not None:
            c["agent_type"] = agent
        done = subprocess.run([sys.executable, "-B", GATE],
                              input=raw if raw is not None else json.dumps(c).encode(),
                              capture_output=True, timeout=60, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_every_read_shape_is_refused_to_the_guarded_kinds(self):
        for agent in self.KINDS + ("clean-reader",):
            for prefix in self.PREFIXES:
                for verb in ("read", "query", "export", "batch", "create", "delete", "search"):
                    for given in (None, {}, {"ref": '{"object":"project","id":"d1"}'},
                                  {"payload": {"kind": "view", "atRev": 3}}):
                        with self.subTest(agent=agent, tool=prefix + verb, given=given):
                            got = self.call(agent, prefix + verb, given)
                            if agent == "clean-reader":
                                # a bare name the project does not define as ours
                                self.assertEqual(got, {})
                                continue
                            self.assertEqual(
                                got["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_guide_and_the_comparer_s_update_get_no_opinion(self):
        for agent in self.KINDS:
            for prefix in self.PREFIXES:
                with self.subTest(agent=agent, prefix=prefix):
                    self.assertEqual(self.call(agent, prefix + "guide"), {})
                    got = self.call(agent, prefix + "update")
                    if agent == "principal:comparer":
                        self.assertEqual(got, {})
                    else:
                        self.assertEqual(got["hookSpecificOutput"]["permissionDecision"],
                                         "deny")

    def test_input_that_does_not_parse_is_refused_to_them(self):
        for agent in self.KINDS:
            with self.subTest(agent=agent):
                got = self.call(None, "", raw=('{"agent_type": "%s", "tool_name": '
                                                '"mcp__Claude_Docs__read", oops' % agent).encode())
                self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_every_other_turn_gets_no_opinion(self):
        for agent in ("principal:fetcher", "principal:recorder", "principal:reviewer",
                      "principal:interviewer", "general-purpose", None):
            for verb in ("read", "query", "update"):
                with self.subTest(agent=agent, verb=verb):
                    self.assertEqual(self.call(agent, "mcp__claude_ai_Claude_Docs__" + verb), {})

    def test_the_matcher_reaches_every_server_s_name(self):
        import re
        with open(HOOKS, encoding="utf-8") as fh:
            entries = json.load(fh)["hooks"]["PreToolUse"]
        matcher = next(e["matcher"] for e in entries
                       if "reader-gate.py" in e["hooks"][0]["command"])
        for tool in ("Read", "mcp__claude_ai_Claude_Docs__read", "mcp__Claude_Docs__query",
                     "mcp__x_Claude_Docs__export", "mcp__Claude_Docs__search"):
            self.assertTrue(re.search(matcher, tool), tool)


if __name__ == "__main__":
    unittest.main()
