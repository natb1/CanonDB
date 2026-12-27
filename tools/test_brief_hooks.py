"""The brief's hooks, run as processes as the harness runs them: the
session's brief at start and after a compaction, a helper's own brief at its
launch by the allow-list, the work in hand into a compaction, and the
wiring. The launch log is in test_launch_log, the convention check in
test_convention_gate."""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import store_testkit as kit
from hypo import record
from store import paths
from support import fixture

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
HOOKS = os.path.join(ROOT, "hooks")
GRAPH = fixture("brief")
T = "2030-01-02T03:04:05Z"
#: the harness keeps at most this much of one hook's output in context
CAP = 10000


def load_hook(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"),
                                                  os.path.join(HOOKS, name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "x", "conventions": "wording"}, fh)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT",
                                 "CLAUDE_CONFIG_DIR")}
        self.env["HOME"] = os.path.join(self.tmp, "home")
        self.graph = os.path.join(self.tmp, "scratch", "graph.json")
        os.makedirs(os.path.dirname(self.graph))
        shutil.copyfile(GRAPH, self.graph)

    def tool(self, name, *args, code=0):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, name)] + list(args),
                              cwd=self.project, capture_output=True, text=True, env=self.env,
                              timeout=60)
        self.assertEqual(done.returncode, code, done.stderr)
        return done.stdout

    def install(self, line="rotation"):
        return self.tool("brief.py", "install", self.graph, "--line", line, "--at", T) \
            .strip().splitlines()[-1]

    def hook(self, name, call, *args, cwd=None):
        call = dict(call)
        call.setdefault("cwd", cwd or self.project)
        done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, name)] + list(args),
                              input=json.dumps(call).encode(), capture_output=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.decode()

    def decision(self, name, call, cwd=None):
        return json.loads(self.hook(name, call, cwd=cwd))


class SessionTest(Base):
    START = {"hook_event_name": "SessionStart", "source": "startup"}

    def parts(self, source="startup"):
        call = dict(self.START, source=source)
        return [self.hook("brief-session.py", call, str(n)) for n in range(1, 5)]

    def test_no_notebook_nothing(self):
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        self.assertEqual(self.hook("brief-session.py", self.START, "1", cwd=other), "")
        self.assertEqual(self.hook("brief-session.py", self.START, "inhand", cwd=other), "")

    def test_no_brief_one_line(self):
        first = self.parts()[0]
        self.assertIn("No brief is installed for this project", first)
        self.assertEqual(len(first.strip().splitlines()), 2)

    def test_the_brief_and_the_neighbourhood_at_each_source(self):
        self.install()
        for source in ("startup", "resume", "compact"):
            parts = self.parts(source)
            whole = "".join(parts)
            for p in parts:
                self.assertLessEqual(len(p), CAP)
            self.assertIn("The brief matches the graph it was made from", parts[0])
            self.assertIn("# Brief: standing (side all)", whole)
            self.assertIn("# Brief: neighbourhood of the line (side all)", whole)
            self.assertIn("[planting/a1.t1.1] raises rotation", whole)
            self.assertEqual(parts[1:], ["", "", ""])

    def test_a_moved_graph_is_said_stale(self):
        self.install()
        with open(self.graph, "a") as fh:
            fh.write("\n")
        self.assertIn("The brief is stale", self.parts()[0])

    def test_a_graph_gone_cannot_be_told_fresh(self):
        self.install()
        os.unlink(self.graph)
        self.assertIn("cannot be told", self.parts()[0])

    def test_a_blind_or_wordless_session_is_given_nothing(self):
        self.install()
        for agent in ("principal:grader", "principal:fetcher"):
            self.assertEqual(self.hook("brief-session.py", dict(self.START, agent_type=agent),
                                       "1"), "")
        self.assertIn("Brief", self.hook("brief-session.py",
                                         dict(self.START, agent_type="principal:interviewer"),
                                         "1"))

    def test_parts_cut_at_line_ends_under_the_cap(self):
        session = load_hook("brief-session.py")
        words = "".join("line %d %s\n" % (n, "x" * 90) for n in range(400))
        parts = session.split(words, session.PART - 120)
        self.assertEqual("".join(parts), words)
        self.assertTrue(all(len(p) <= session.PART - 120 for p in parts))
        self.assertTrue(all(p.endswith("\n") for p in parts))
        self.assertGreaterEqual(session.PARTS * (session.PART - 120), 32000 + 1000)

    def test_the_work_in_hand_after_a_compaction_is_this_session_s(self):
        call = dict(self.START, source="compact", session_id="sess-a")
        said = self.hook("brief-session.py", call, "inhand")
        self.assertIn("Work in hand of session sess-a", said)
        self.assertIn("kept no list of its own", said)
        speaker = os.path.join(self.tmp, "scratch", "speaker")
        self.tool("inhand.py", "add", speaker, "the reviewer of the page", "--at", T,
                  "--session", "sess-a")
        self.tool("inhand.py", "add", speaker, "the evening bell", "--at", T, "--schedule",
                  "--session", "sess-a")
        said = self.hook("brief-session.py", call, "inhand")
        self.assertIn("- w1 (since %s, " % T, said)
        self.assertIn("the reviewer of the page", said)
        self.assertIn("- s2 (since %s, " % T, said)
        other = self.hook("brief-session.py", dict(call, session_id="sess-b"), "inhand")
        self.assertNotIn("the reviewer of the page", other)
        self.assertIn("Work in hand of session sess-b", other)
        self.assertIn("No session's id", self.hook("brief-session.py", dict(self.START),
                                                   "inhand"))


class KeyedByProjectTest(Base):
    """The brief's directory is the project's, named as `tools/state.py`
    names it, so another worktree of the project finds it; a brief installed
    before under the checkout's path is read where the project's holds none."""

    START = {"hook_event_name": "SessionStart", "source": "startup"}

    def worktree(self):
        other = os.path.join(self.tmp, "worktree")
        os.makedirs(os.path.join(other, ".principal"))
        shutil.copy(os.path.join(self.project, ".principal", "notebook.json"),
                    os.path.join(other, ".principal", "notebook.json"))
        return other

    def test_another_worktree_of_the_project_finds_the_brief(self):
        from hypo import brief, state
        where = self.install()
        root = os.path.realpath(self.project)
        self.assertEqual(where, brief.brief_dir(root, self.env))
        self.assertEqual(os.path.basename(where), state.project_name(root))
        other = self.worktree()
        self.assertEqual(brief.brief_dir(os.path.realpath(other), self.env), where)
        first = self.hook("brief-session.py", self.START, "1", cwd=other)
        self.assertIn("The brief matches the graph it was made from", first)
        self.assertIn("from %s" % where, first)
        helper = json.loads(self.hook("brief-subagent.py", {
            "hook_event_name": "SubagentStart", "agent_id": "a1",
            "agent_type": "principal:comparer"}, "1", cwd=other))
        self.assertIn("additionalContext", helper.get("hookSpecificOutput", {}))
        # a notebook of another project is another brief
        with open(os.path.join(other, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "x", "project": "two"}, fh)
        self.assertIn("No brief is installed for this project",
                      self.hook("brief-session.py", self.START, "1", cwd=other))

    def test_a_brief_installed_under_the_checkout_s_path_is_still_read(self):
        from hypo import brief
        root = os.path.realpath(self.project)
        where = self.install()
        old = brief.checkout_dir(root, self.env)
        self.assertNotEqual(old, where)
        shutil.move(where, old)
        self.assertEqual(brief.read_dir(root, self.env), old)
        first = self.hook("brief-session.py", self.START, "1")
        self.assertIn("The brief matches the graph it was made from", first)
        self.assertIn("from %s" % old, first)
        got = self.decision("convention-gate.py", {
            "tool_name": "Bash", "tool_input": {"command": "git commit -m 'Let the human "
                                                           "choose the beds'"}})
        self.assertIn("[check:user-named]",
                      got["hookSpecificOutput"]["permissionDecisionReason"])
        # an install writes the project's, which is read from then on
        self.assertEqual(self.install(), where)
        self.assertEqual(brief.read_dir(root, self.env), where)
        self.assertIn("from %s" % where, self.hook("brief-session.py", self.START, "1"))
        # where neither holds a brief, the project's is named
        shutil.rmtree(where)
        shutil.rmtree(old)
        self.assertEqual(brief.read_dir(root, self.env), where)

    def test_a_project_naming_no_artifact_keeps_its_old_place(self):
        from hypo import brief
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"conventions": "wording"}, fh)
        root = os.path.realpath(self.project)
        self.assertEqual(brief.brief_dir(root, self.env), brief.checkout_dir(root, self.env))


class PreCompactTest(Base):
    def test_the_list_and_its_path_go_into_the_compaction(self):
        call = {"hook_event_name": "PreCompact", "trigger": "auto", "custom_instructions": None,
                "session_id": "sess-a"}
        self.assertIn("kept no list of its own", self.hook("inhand-precompact.py", call))
        speaker = os.path.join(self.tmp, "scratch", "speaker")
        self.tool("inhand.py", "add", speaker, "a fetch of the tabs", "--at", T,
                  "--session", "sess-a")
        said = self.hook("inhand-precompact.py", call)
        self.assertIn(os.path.realpath(os.path.join(speaker, "inhand.json")), said)
        self.assertIn("a fetch of the tabs", said)
        self.assertIn("not an instruction", said)
        self.assertLessEqual(len(said), CAP)

    def test_no_notebook_nothing(self):
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        self.assertEqual(self.hook("inhand-precompact.py", {"trigger": "manual"}, cwd=other), "")

    def test_a_helper_s_compaction_is_given_nothing(self):
        """RB1: inside a helper, or where the input cannot tell, nothing."""
        speaker = os.path.join(self.tmp, "scratch", "speaker")
        self.tool("inhand.py", "add", speaker, "awaiting the reply on the sheet", "--at", T,
                  "--session", "sess-a")
        base = {"hook_event_name": "PreCompact", "trigger": "auto", "session_id": "sess-a"}
        for more in ({"agent_type": "principal:grader", "agent_id": "g1"},
                     {"agent_id": "x1"}, {"agent_type": "principal:comparer", "agent_id": "c1"},
                     {"agent_type": "principal:fetcher"}):
            self.assertEqual(self.hook("inhand-precompact.py", dict(base, **more)), "", more)
            self.assertEqual(self.hook("brief-session.py", dict(base, **more), "inhand"), "",
                             more)
        done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, "inhand-precompact.py")],
                              input=b"not json", capture_output=True, env=self.env, timeout=60,
                              cwd=self.project)
        self.assertEqual(done.stdout, b"")
        self.assertIn("awaiting the reply", self.hook("inhand-precompact.py", base))


class SubagentTest(Base):
    def start(self, agent, n=1):
        call = {"hook_event_name": "SubagentStart", "agent_id": "a1", "session_id": "sess-a"}
        if agent is not None:
            call["agent_type"] = agent
        return self.decision("brief-subagent.py", call) if n == 1 else \
            json.loads(self.hook("brief-subagent.py", call, str(n)))

    def test_the_allow_list_by_kind_defaults_to_nobody(self):
        self.install()
        expect = {"principal:comparer": "all", "principal:grader": "ai",
                  "principal:reviewer": "ai", "principal:canon-answer": "ai",
                  "PRINCIPAL:Grader": "ai", "grader": "ai", "Comparer": "all",
                  "general-purpose": None, "Explore": None, "Plan": None, "fork": None,
                  "claude-code-guide": None, "other-plugin:grader": None, "": None,
                  None: None, "principal:clean-reader": None, "principal:fetcher": None,
                  "principal:checker": None, "principal:coordinator": None,
                  "principal:recorder": None, "principal:ai-recorder": None,
                  "principal:a-kind-nobody-listed": None}
        for helper, side in expect.items():
            with self.subTest(helper=helper):
                got = self.start(helper)
                if side is None:
                    self.assertEqual(got, {})
                    continue
                out = got["hookSpecificOutput"]
                self.assertEqual(out["hookEventName"], "SubagentStart")
                self.assertNotIn("updatedInput", out)
                self.assertNotIn("permissionDecision", out)
                words = out["additionalContext"]
                self.assertLessEqual(len(words), CAP)
                self.assertIn("# Brief: standing (side %s)" % side, words)
                if side == "ai":
                    self.assertNotIn("one sheet", words)
                    self.assertNotIn("named the user", words)
                    self.assertIn("[planting/a1.h]", words)
                else:
                    self.assertIn("[rotation/a1.s1]", words)

    def test_a_part_past_the_last_gives_nothing(self):
        self.install()
        self.assertEqual(self.start("principal:comparer", 2), {})

    def test_fail_open(self):
        self.assertEqual(self.start("principal:comparer"), {})
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        call = {"hook_event_name": "SubagentStart", "agent_type": "principal:comparer"}
        self.assertEqual(self.decision("brief-subagent.py", call, cwd=other), {})

    def test_no_launch_is_rewritten_or_approved(self):
        with open(os.path.join(HOOKS, "hooks.json"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn("brief-agent.py", text)
        self.assertFalse(os.path.exists(os.path.join(HOOKS, "brief-agent.py")))
        for name in os.listdir(HOOKS):
            if name.endswith(".py") and name.startswith(("brief", "inhand")):
                with open(os.path.join(HOOKS, name), encoding="utf-8") as fh:
                    code = fh.read()
                self.assertNotIn('"updatedInput"', code, name)
                self.assertNotIn('"allow"', code, name)


class RecordTest(Base):
    """The briefs by the record: as ever at `files`, silent at `store`, one line where it cannot be told."""

    START = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "sess-a"}
    HELPER = {"hook_event_name": "SubagentStart", "agent_id": "a1", "agent_type": "principal:comparer"}
    RUNS = ("1", "2", "3", "4", "inhand")

    def outputs(self):
        return [self.hook("brief-session.py", self.START, n) for n in self.RUNS] \
            + [self.hook("brief-subagent.py", self.HELPER, n) for n in self.RUNS[:4]]

    def made_up(self):
        self.home = kit.home(self)
        self.env["PRINCIPAL_HOME"] = self.home

    def test_silent_at_store_and_unchanged_at_files(self):
        self.install()
        before = self.outputs()                           # a home with no store
        self.assertIn("# Brief: standing", before[0])
        self.assertIn("Work in hand", before[4])
        self.assertIn("# Brief: standing", before[5])
        self.made_up()
        started = [os.path.join(d, n) for d, _, names in os.walk(self.env["HOME"]) for n in names
                   if n == "started.json"]
        self.assertEqual(len(started), 1)
        os.unlink(started[0])
        self.assertEqual(self.outputs(), [""] * 5 + ["{}\n"] * 4)
        self.assertTrue(os.path.isfile(started[0]))       # the start is recorded all the same
        record.set_made_up(self.home, "files")
        self.assertEqual(self.outputs(), before)

    def test_a_fault_is_one_line(self):
        self.install()
        self.made_up()
        os.rename(paths.db(self.home), paths.db(self.home) + ".aside")
        got = self.outputs()
        for i in (0, 4):
            self.assertRegex(got[i], r"\ARECORD-FAULT [^\n]+\n\Z")
        self.assertEqual(got[1:4], [""] * 3)
        words = json.loads(got[5])["hookSpecificOutput"]["additionalContext"]
        self.assertRegex(words, r"\ARECORD-FAULT [^\n]+\Z")
        self.assertEqual(got[6:], ["{}\n"] * 3)
        for agent in ("principal:grader", "principal:fetcher"):
            self.assertEqual(self.hook("brief-session.py", dict(self.START, agent_type=agent), "1"), "")
        self.assertEqual(self.decision("brief-subagent.py", dict(self.HELPER, agent_type="principal:fetcher")), {})

    def test_a_fault_out_of_a_state_tool_is_said(self):
        """The flag reads `files`, and a state tool the hook calls cannot tell where its own record is."""
        session = load_hook("brief-session.py")
        fault = record.RecordFault("elsewhere", "made-up words")
        out = io.StringIO()
        raw = json.dumps(dict(self.START, cwd=self.project)).encode()
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(session, "inhand_words", side_effect=fault), \
                mock.patch.object(session.sys, "stdin", mock.Mock(buffer=io.BytesIO(raw))), \
                contextlib.redirect_stdout(out):
            self.assertEqual(session.main(["brief-session.py", "inhand"]), 0)
        self.assertEqual(out.getvalue(), str(fault) + "\n")


class WiringTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(HOOKS, "hooks.json"), encoding="utf-8") as fh:
            self.hooks = json.load(fh)["hooks"]
        with open(os.path.join(HOOKS, "brief-sides.json"), encoding="utf-8") as fh:
            self.sides = json.load(fh)

    def commands(self, event):
        return [h["command"] for e in self.hooks[event] for h in e["hooks"]]

    def test_session_start_runs_every_part_and_the_work_in_hand(self):
        [entry, store] = self.hooks["SessionStart"]
        self.assertEqual(store["matcher"], entry["matcher"])
        self.assertEqual(sorted(entry["matcher"].split("|")),
                         ["clear", "compact", "resume", "startup"])
        session = load_hook("brief-session.py")
        want = ["python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/brief-session.py\" %s" % n
                for n in list(range(1, session.PARTS + 1)) + ["inhand"]]
        want.append("\"${CLAUDE_PLUGIN_ROOT}/bin/principal\" hook start")          # the store's, in an entry of its own
        self.assertEqual(self.commands("SessionStart"), want)

    def test_pre_compact(self):
        [entry] = self.hooks["PreCompact"]
        self.assertEqual(sorted(entry["matcher"].split("|")), ["auto", "manual"])
        self.assertEqual(self.commands("PreCompact"),
                         ["python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/inhand-precompact.py\""])

    def test_the_launch_log_the_helper_s_brief_and_the_convention_gate(self):
        by = {}
        for e in self.hooks["PreToolUse"]:
            for h in e["hooks"]:
                by[h["command"].rsplit("/", 1)[-1].rstrip('"')] = e["matcher"]
        self.assertEqual(by["inhand-log.py"], "Agent|Task")
        gate = load_hook("convention-gate.py")
        self.assertEqual(sorted(by["convention-gate.py"].split("|")),
                         sorted(gate.CONNECTOR + (gate.STORE, gate.SHELL)))
        [start] = self.hooks["SubagentStart"]
        self.assertNotIn("matcher", start)
        self.assertEqual(self.commands("SubagentStart"),
                         ["python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/brief-subagent.py\" %d" % n
                          for n in range(1, 5)]
                         + ["python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/inhand-log.py\""])
        self.assertEqual(self.commands("SubagentStop"),
                         ["python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/inhand-log.py\""])

    def test_the_allow_list_names_every_kind_and_gives_nobody_else_anything(self):
        kinds = {n[:-3] for n in os.listdir(os.path.join(ROOT, "agents")) if n.endswith(".md")}
        self.assertTrue(kinds <= set(self.sides["kinds"]))
        for wordless in ("fetcher", "checker", "coordinator", "recorder", "ai-recorder"):
            self.assertIsNone(self.sides["kinds"][wordless])
        for blind in ("grader", "reviewer", "canon-answer"):
            self.assertEqual(self.sides["kinds"][blind], "ai")
        self.assertIsNone(self.sides["kinds"]["clean-reader"])
        # the question reader holds the notebook already, and needs no brief of it
        self.assertIsNone(self.sides["kinds"]["question-reader"])
        self.assertIsNone(self.sides["no_kind"])
        briefing = load_hook("briefing.py")
        table = briefing.sides()
        # a kind the plugin defines and the list does not name gets nothing
        self.assertIsNone(briefing.side_for("principal:grader", None, {},
                                            {"no_kind": "all", "kinds": {}},
                                            os.path.join(ROOT, "agents")))
        self.assertEqual(briefing.side_for("general-purpose", None, {},
                                           {"no_kind": None, "kinds": {}}), None)
        self.assertEqual(table["kinds"]["grader"], "ai")

    def test_the_clean_reader_is_one_line_of_configuration(self):
        with open(os.path.join(HOOKS, "brief-sides.json"), encoding="utf-8") as fh:
            lines = [l for l in fh if '"clean-reader"' in l]
        self.assertEqual(len(lines), 1)


if __name__ == "__main__":
    unittest.main()
