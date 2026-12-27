"""The resume's mechanical steps: run in order by resume.py over an invented
sitting, each sub-tool's output kept, only the steps it completed itself
marked, the store writes and scheduler lines printed for the speaker, every
failure under what needs judgment, and the hand-over's next step printed and
never run."""

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from hypo import resume

HERE = os.path.dirname(os.path.abspath(__file__))
SID = "s203001020304"

#: an invented Rule
RULE = {"day_start": "04:00", "bells": [
    {"time": "09:00", "name": "Morning", "office": ["Stretch"]},
    {"time": "18:00", "name": "Evening", "office": ["Review the day"]}]}


def local(*parts):
    return datetime.datetime(*parts).astimezone()


NOW = local(2030, 1, 2, 10, 0)


class ResumeTest(unittest.TestCase):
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
        self.env["CLAUDE_CODE_SESSION_ID"] = "sess-1"
        self.state = os.path.join(self.tmp, "durable", "state")
        self.scratch = os.path.join(self.env["HOME"], ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "set", self.state)
        self.tool("state.py", "open", SID, self.scratch)
        self.tool("board.py", "init", "--notebook", "doc-1")
        self.speaker = os.path.join(self.scratch, "speaker")
        os.makedirs(os.path.join(self.speaker, "ordo"))
        self.save("rule", {"data": RULE})
        self.save("current", {"data": {"next": {
            "kind": "question", "prompt": "Which room first?",
            "put_at": local(2030, 1, 2, 8, 50).isoformat()},
            "updated": local(2030, 1, 2, 8, 50).isoformat()}})
        # the list added to after the record was written: the list is the newer
        self.tool("inhand.py", "add", self.state, "a fetch",
                  "--at", "2030-01-02T13:00:00Z")
        self.save("session", {"data": {"at": "2030-01-02T12:00:00Z", "rev": 0, "in_hand": [],
                                       "schedule": [], "jobs": {}}, "version": 3})

    def tool(self, name, *args, code=0):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, name)] + list(args),
                              cwd=self.project, capture_output=True, text=True,
                              env=self.env, timeout=120)
        self.assertEqual(done.returncode, code, (name, args, done.stdout, done.stderr))
        return done

    def save(self, name, body):
        with open(os.path.join(self.speaker, "ordo", name + ".json"), "w") as fh:
            json.dump(body, fh)

    def section(self, out, title):
        lines = out.splitlines()
        at = lines.index(title + ":")
        got = []
        for line in lines[at + 1:]:
            if not line.startswith("  "):
                break
            got.append(line.strip())
        return got

    def test_a_resume_runs_the_steps_and_prints_what_is_owed(self):
        done = self.tool("resume.py", "--now", NOW.isoformat())
        out = done.stdout
        self.assertIn("resume of the sitting %s" % SID, out)
        for title in ("== progress.py status ==", "== card.py holds ==",
                      "== board.py status ==", "== board.py verify ==", "== inhand.py list ==",
                      "== smoke.py status ==", "== inhand.py timed --plan =="):
            self.assertIn(title, out)
        # what the card holds, read whole
        self.assertIn("the card puts now: the action, the carried office after it", out)
        self.assertIn("line doc of the last probe: none", out)
        # the list is the newer: the export is written and named, with the version
        writes = self.section(out, "STORE WRITES TO SEND, in order")
        self.assertEqual(writes, ["1. ordo/session, the batch as written: %s"
                                  % os.path.join(self.speaker, "session", "batch.json")])
        with open(os.path.join(self.speaker, "session", "batch.json")) as fh:
            self.assertEqual(json.load(fh)[0]["if_version"], 3)
        # the scheduler lines, from the plan
        lines = self.section(out, "SCHEDULER LINES TO MAKE")
        self.assertTrue(any(s.startswith("- bell-check\t") for s in lines), lines)
        self.assertTrue(any(s.startswith("- evening-seal\t") for s in lines), lines)
        # the steps it completed itself, and none the speaker owes: board, as status
        # and verify both ran clean over a board with no restore's mark
        marked = self.section(out, "MARKED DONE BY resume.py")
        self.assertEqual(marked, ["- agents", "- board", "- smoke"])
        status = self.tool("progress.py", "status").stdout
        self.assertIn("Done: agents, board, smoke.", status)
        for owed in ("card", "open-lines", "line-doc-read", "session", "timed", "comments"):
            self.assertTrue(any(s.startswith("- %s: " % owed)
                                for s in self.section(out, "OWED BY THE SPEAKER, each marked "
                                                           "once done")), owed)
        # what needs judgment: no smoke pass, no marks of the day, no graph
        judged = "\n".join(self.section(out, "NEEDS JUDGMENT"))
        self.assertIn("smoke: no passing check stands", judged)
        self.assertIn("no marks of the Rule day 2030-01-02 saved", judged)
        self.assertIn("predictions: no ", judged)
        self.assertNotIn("== predictions.py stamp", out)
        # the hold taken, and every output kept
        self.assertEqual(self.tool("inhand.py", "holds", self.state).stdout.strip(), "yes")
        kept = sorted(os.listdir(os.path.join(self.speaker, "resume")))
        for step in ("board", "verify", "card", "export", "hold", "list", "progress", "smoke", "timed"):
            self.assertIn(step + ".txt", kept)

    def test_the_stamp_is_made_saved_and_printed_whole(self):
        shutil.copyfile(os.path.join(HERE, "fixtures", "brief.json"),
                        os.path.join(self.scratch, "graph.json"))
        out = self.tool("resume.py", "--now", NOW.isoformat()).stdout
        self.assertIn("== predictions.py stamp, read it whole ==", out)
        with open(os.path.join(self.speaker, "stamp.txt")) as fh:
            stamp = fh.read()
        self.assertIn("predictions-read: ", stamp)
        self.assertIn(stamp.strip().splitlines()[-1], out)
        self.assertIn("- predictions (by the stamp itself)",
                      self.section(out, "MARKED DONE BY resume.py"))

    def test_a_reload_not_resolved_is_checked_and_its_writes_named(self):
        ran = []

        def fake(tool, args):
            ran.append((tool, list(args)))
            if tool == "state.py":
                return (0, "%s\n%s\n1 hour\n" % (SID, self.scratch), "") \
                    if args == ["scratch"] else (0, self.state + "\n", "")
            if tool == "reload.py":
                for name in ("resolve.json", "clear.json"):
                    with open(os.path.join(self.speaker, name), "w") as fh:
                        fh.write("{}")
                return 0, "yes\nwritten: resolve.json, …\nwritten: clear.json: …\n", ""
            if tool == "board.py":
                return 0, "line doc of the last probe: doc-9 (x, done y)\n", ""
            if tool == "predictions.py":
                return 0, "", ""
            if tool == "smoke.py":
                return 0, "smoke: a pass stands\n", ""
            if tool == "inhand.py" and args[:1] == ["timed"]:
                return 1, "", "REFUSED: no Rule\n"
            return 0, "", ""
        self.save("current", {"next": {"kind": "work", "prompt": "Reload the plugin.",
                                       "reload": "a" * 40,
                                       "put_at": local(2030, 1, 2, 8, 50).isoformat()},
                              "updated": local(2030, 1, 2, 8, 50).isoformat()})
        rep = resume.resume(HERE, self.project, self.env, NOW, run=fake)
        tools = [t for t, _ in ran]
        self.assertLess(tools.index("reload.py"), tools.index("board.py"))
        args = dict(ran)["reload.py"]
        self.assertEqual(args[:5], ["check", "--current",
                                    os.path.join(self.speaker, "ordo", "current.json"),
                                    "--write", self.speaker])
        self.assertEqual([w.split(": ")[-1] for w in rep.writes[:2]],
                         [os.path.join(self.speaker, "resolve.json"),
                          os.path.join(self.speaker, "clear.json")])
        self.assertTrue(any("doc-9" in o for o in rep.owed), rep.owed)
        # a sub-tool's refusal is a failure, word for word
        self.assertTrue(rep.failed)
        self.assertIn("inhand.py: REFUSED: no Rule", rep.judgment)

    def fake_of(self, board=None, stamp_err=""):
        def fake(tool, args):
            if tool == "state.py":
                return (0, "%s\n%s\n1 hour\n" % (SID, self.scratch), "") \
                    if args == ["scratch"] else (0, self.state + "\n", "")
            if tool == "board.py" and board and args[:1] == [board[0]]:
                return board[1]
            if tool == "predictions.py":
                return 0, "predictions-read: 0\n", stamp_err
            return 0, "", ""
        return fake

    def test_board_is_owed_where_verify_finds_a_problem_or_a_restore_stands(self):
        for board, said in (
                (("verify", (1, "job j1 names no kind\n", "")), "board.py verify found problems"),
                (("status", (0, "jobs: 0\nthe board was restored; until then add, claim, init "
                                "and import refuse\n", "")), "a restore is not reconciled")):
            rep = resume.resume(HERE, self.project, self.env, NOW, run=self.fake_of(board))
            self.assertNotIn("board", rep.marked, board)
            self.assertTrue(any(o.startswith("board: ") for o in rep.owed), rep.owed)
            self.assertTrue(any(said in j for j in rep.judgment), rep.judgment)
        rep = resume.resume(HERE, self.project, self.env, NOW, run=self.fake_of())
        self.assertIn("board", rep.marked)
        self.assertFalse(any(o.startswith("board: ") for o in rep.owed), rep.owed)

    def test_predictions_listed_as_marked_only_where_the_stamp_says_so(self):
        shutil.copyfile(os.path.join(HERE, "fixtures", "brief.json"),
                        os.path.join(self.scratch, "graph.json"))
        rep = resume.resume(HERE, self.project, self.env, NOW, run=self.fake_of(
            stamp_err="the opening's step predictions is not marked: no session's id is "
                      "known\n"))
        self.assertNotIn("predictions (by the stamp itself)", rep.marked)
        self.assertTrue(any(o.startswith("predictions: ") for o in rep.owed), rep.owed)
        rep = resume.resume(HERE, self.project, self.env, NOW, run=self.fake_of(
            stamp_err="the opening's step predictions is marked done\n"))
        self.assertIn("predictions (by the stamp itself)", rep.marked)

    def test_a_reload_refused_is_not_said_to_be_another_commit(self):
        self.save("current", {"next": {"kind": "work", "prompt": "Reload the plugin.",
                                       "reload": "a" * 40,
                                       "put_at": local(2030, 1, 2, 8, 50).isoformat()},
                              "updated": local(2030, 1, 2, 8, 50).isoformat()})
        words = "reload: the copy running is not at the card's commit"
        for result, said in (((1, "no\nthe copy runs b\n", ""), True),
                             ((1, "", "REFUSED: --rule: x\n"), False)):
            base = self.fake_of()

            def fake(tool, args, result=result, base=base):
                return result if tool == "reload.py" else base(tool, args)
            rep = resume.resume(HERE, self.project, self.env, NOW, run=fake)
            self.assertEqual(any(j.startswith(words) for j in rep.judgment), said, rep.judgment)

    def test_a_hand_over_s_next_step_is_printed_and_never_run(self):
        from hypo import inhand
        data = inhand.load(self.state)
        step = {"tool": "lead.job", "checked_at": "2030-01-02T09:00:00Z",
                "question": "/q/question.md", "id": "s1-b1-r1-lead", "notebook": "doc-1"}
        with inhand.locked(self.state):
            data = inhand.load(self.state)
            inhand.handover(data, "the lead job is next", "2030-01-02T09:00:00Z",
                            session="sess-1", step=step)
            inhand.save(self.state, data)
        ran = []

        def fake(tool, args):
            ran.append(tool)
            if tool == "state.py":
                return (0, "%s\n%s\n1 hour\n" % (SID, self.scratch), "") \
                    if args == ["scratch"] else (0, self.state + "\n", "")
            return 0, "", ""
        rep = resume.resume(HERE, self.project, self.env, NOW, run=fake)
        self.assertEqual(len(rep.handed), 1)
        self.assertTrue(rep.handed[0].startswith("next step, as handed over, not run: "
                                                 "lead.py job --question /q/question.md"))
        self.assertNotIn("lead.py", ran)

    def test_agents_that_differ_stop_the_resume(self):
        agents = os.path.join(self.project, ".claude", "agents")
        os.makedirs(agents)
        with open(os.path.join(agents, "coordinator.md"), "w") as fh:
            fh.write("an older definition\n")
        done = self.tool("resume.py", "--now", NOW.isoformat(), code=1)
        self.assertIn("agents: .claude/agents/coordinator.md differ", done.stdout)
        self.assertIn("resume stopped at the agents compared", done.stdout)
        self.assertNotIn("== board.py status ==", done.stdout)
        self.assertEqual(resume.agents_differ(self.tmp, os.path.dirname(HERE)), [])

    def test_no_sitting_stops_at_once(self):
        env = dict(self.env, HOME=os.path.join(self.tmp, "elsewhere"))
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "resume.py")],
                              cwd=self.project, capture_output=True, text=True, env=env,
                              timeout=60)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("resume stopped: tools/state.py scratch refused", done.stdout)


    def resumed(self, tools=HERE):
        """A resume by the tools in ``tools``: exit, both streams, and what stands after it in
        the scratch, the whole put back as it was before."""
        was = os.path.join(os.path.dirname(self.tmp), os.path.basename(self.tmp) + "-was")
        self.addCleanup(shutil.rmtree, was, ignore_errors=True)
        shutil.copytree(self.tmp, was, symlinks=True)
        done = subprocess.run([sys.executable, "-B", os.path.join(tools, "resume.py"), "--now",
                               NOW.isoformat()], cwd=self.project, capture_output=True, text=True,
                              env=self.env, timeout=120)
        kept = sorted(os.listdir(os.path.join(self.speaker, "resume"))) \
            if os.path.isdir(os.path.join(self.speaker, "resume")) else []
        shutil.rmtree(self.tmp)
        os.rename(was, self.tmp)
        # the smoke check names the plugin's root and the digests of its hooks, which are
        # not this tool's: others for the tools as they were
        out = re.sub(r"(?m)of \S+ (\(the root beside smoke\.py\):).*$", r"\1", done.stdout)
        return done.returncode, out, done.stderr, kept

    def stored(self):
        """The record made the store, and the environment that of a call of the speaker's."""
        import store_testkit as kit
        from hypo import brief
        from test_combined import to_store
        home = os.path.join(self.env["HOME"], ".claude", "principal")
        with open(os.path.join(home, "state.json")) as fh:
            states = json.load(fh)["projects"]
        to_store(self.env, states, brief.brief_dir(os.path.realpath(self.project), self.env))
        self.env = dict(kit.call(home, "sitting", "sess-1"), HOME=self.env["HOME"],
                        CLAUDE_CODE_SESSION_ID="sess-1")
        self.assertFalse(os.path.exists(os.path.join(self.state, "board.json")))
        self.assertFalse(os.path.exists(os.path.join(self.state, "inhand.json")))

    def test_at_files_as_before(self):
        from test_combined import before
        want = self.resumed()
        self.assertEqual((want[0], want[2]), (0, ""), want)
        self.assertEqual(self.resumed(before(self)), want)

    def test_at_store_it_stops_and_says_what_to_run(self):
        self.stored()
        for call in (True, False):                              # with a call's record or, as it is run, none
            if not call:
                self.env.pop("PRINCIPAL_CALL")
            code, out, err, kept = self.resumed()
            self.assertEqual((code, err, kept), (1, "", ["scratch.txt", "where.txt"]), out)
            self.assertIn("resume stopped: the record is the store", out)
            for words in ("principal progress", "principal board", "principal inhand"):
                self.assertIn(words, out)
            self.assertNotIn("NEEDS JUDGMENT:\n  - ", out)
            self.assertIn("MARKED DONE BY resume.py:\n  none", out)

    def test_a_list_that_cannot_be_read_is_said_and_the_rest_run(self):
        with open(os.path.join(self.state, "inhand.json"), "w") as fh:
            fh.write("[1]")
        code, out, err, kept = self.resumed()
        self.assertEqual((code, err), (1, ""))
        self.assertIn("session: the list in $STATE cannot be read", out)
        self.assertIn("list.txt", kept)

    def test_a_fault_stops_it_with_nothing_marked_and_no_report(self):
        from test_combined import fault
        self.stored()
        fault(self.env)
        code, out, err, kept = self.resumed()
        self.assertEqual((code, out, kept), (2, "", []), err)
        self.assertTrue(err.startswith("RECORD-FAULT store-gone"), err)
        self.assertEqual(len(err.splitlines()), 1)

    def test_a_state_directory_of_no_project_stops_it_before_a_step_is_marked(self):
        self.stored()
        ran = []

        def fake(tool, args):
            ran.append(tool)
            return (0, "%s\n%s\n1 hour\n" % (SID, self.scratch), "") if args == ["scratch"] \
                else (0, self.tmp + "\n", "")
        from hypo import record
        with mock.patch.dict(os.environ, self.env, clear=True), \
                self.assertRaises(record.RecordFault):
            resume.resume(HERE, self.project, self.env, NOW, run=fake)
        self.assertEqual(ran, ["state.py", "state.py"])


if __name__ == "__main__":
    unittest.main()
