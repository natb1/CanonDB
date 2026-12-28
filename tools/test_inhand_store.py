"""The work in hand and the launches by the record's flag: at `files` what the tool and the hook printed and wrote
before the store (`GOLDEN`, taken from the code before it), at `store` the rows, each project's own list, a launch
lost said and kept, and the hooks without `briefing.py`. Every word, id and session here is invented; the homes are
temporary."""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import inhand, record  # noqa: E402
from store import core, inhand_rows, roles  # noqa: E402

ROOT = os.path.dirname(HERE)
T0, T1, T2, T3 = ("2020-01-0%dT03:04:05Z" % n for n in (1, 2, 3, 4))
LAUNCH = {"hook_event_name": "PreToolUse", "tool_name": "Agent",
          "tool_input": {"subagent_type": "principal:grader", "description": "grade two", "prompt": "x"}}
SESSION_DOC = {"at": T3, "in_hand": [{"id": "w1", "text": "count the made-up seeds", "at": T0},
                                     {"id": "w9", "text": "water the invented bed", "at": T1}],
               "schedule": [], "jobs": {}}

#: a run at `files`: each command, and what the code before the store printed
RUN = (
    (("add", "count the made-up seeds", "--at", T0), "w1\n"),
    (("add", "come back at the bell", "--at", T0, "--schedule"), "s2\n"),
    (("add", "label the trays", "--at", T1), "w3\n"),
    (("handover", "the trays are half done", "--at", T1), "w4\n"),
    (("handover", "the trays are done", "--at", T1), "w5, replacing w4\n"),
    (("done", "w3"), "done: w3\n"),
    (("hold",), "held by session sess-1\n"),
    (("holds",), "yes\n"),
    (("timed", "--no-scheduler", "--at", T1),
     "no scheduler: the timed jobs are not kept by session sess-1\n"),
    (("job", "bell-check", "--made", T1), "bell-check: made %s\n" % T1),
    (("job", "bell-check", "--gone"), "bell-check: gone\n"),
    (("comments", "--read", T1), "comments read at %s\n" % T1),
)
GOLDEN = {
    "export": {"op": "set", "collection": "ordo", "doc_id": "session", "if_version": 3, "data": {
        "at": T2, "rev": 11, "jobs": {}, "holder": "sess-1", "scheduler": True, "comments_read": T1,
        "in_hand": [{"id": "w5", "handover": True, "at": T1, "session": "sess-1", "text": "the trays are done"},
                    {"id": "w1", "at": T0, "session": "sess-1", "text": "count the made-up seeds"}],
        "schedule": [{"id": "s2", "at": T0, "session": "sess-1", "text": "come back at the bell"}]}},
    "file": """{
 "changed": "NOW",
 "in_hand": [
  {
   "at": "2020-01-02T03:04:05Z",
   "id": "w12",
   "session": "sess-1",
   "text": "mend the frame"
  },
  {
   "at": "2020-01-02T03:04:05Z",
   "id": "w9",
   "session": "sess-1",
   "text": "water the invented bed"
  },
  {
   "at": "2020-01-01T03:04:05Z",
   "id": "w13",
   "session": "sess-1",
   "text": "sweep the shed"
  }
 ],
 "jobs": {},
 "next": 14,
 "rev": 14,
 "schedule": [],
 "scheduler_at": "2020-01-02T03:04:05Z"
}
"""}


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        self.tmp = os.path.dirname(self.h)
        self.config = os.path.join(self.tmp, "config")
        os.makedirs(os.path.join(self.config, "principal"))
        self.projects, self.dirs = {}, {}
        for name in ("one", "two"):
            root = os.path.join(self.tmp, name)
            os.makedirs(os.path.join(root, ".principal"))
            with open(os.path.join(root, ".principal", "notebook.json"), "w") as fh:
                json.dump({"artifact": "made-up"}, fh)
            self.dirs[name] = os.path.join(self.tmp, "state-" + name)
            os.makedirs(self.dirs[name])
            self.projects[name] = os.path.realpath(root)
        recorded = {self.projects[n]: self.dirs[n] for n in self.dirs}
        core.merge_state({"projects": recorded}, self.h)
        with open(os.path.join(self.config, "principal", "state.json"), "w") as fh:
            json.dump({"projects": recorded, "sittings": {}}, fh)

    def record(self, word):
        record.set_made_up(self.h, word, carried={"inhand": [self.projects["one"]], "launches": ["*"]})

    def env(self, kind="sitting"):
        env = kit.call(self.h, kind) if kind else dict(os.environ, PRINCIPAL_HOME=self.h)
        for k in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "PRINCIPAL_CONFIG_DIR"):
            env.pop(k, None)
        env.update(CLAUDE_CONFIG_DIR=self.config, CLAUDE_CODE_SESSION_ID="sess-1",
                   HOME=os.path.join(self.tmp, "account"), PRINCIPAL_BUSY_MS="4000")
        return env

    def tool(self, *args, project="one", kind="sitting", code=0):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "inhand.py"), args[0], self.dirs[project],
                               *args[1:]], cwd=self.projects[project], capture_output=True, text=True,
                              env=self.env(kind), stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        return done

    def texts(self, project):
        doc = json.loads(self.tool("export", "--at", T2, project=project).stdout)
        return [e["text"] for e in doc["data"]["in_hand"]]

    def file(self, project):
        return inhand.path_of(self.dirs[project])

    def write(self, name, doc):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as fh:
            json.dump(doc, fh)
        return path

    def rows(self):
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        return inhand_rows.load(c, self.projects["one"])

    def session(self, sid="sess-1"):
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        got = inhand_rows.session_get(c, sid)
        return got and got[0]

    def hook_run(self, call, name="inhand-log.py", hooks=None, **env):
        full = self.env(None)
        full.update(env)
        return subprocess.Popen([sys.executable, "-B", os.path.join(hooks or os.path.join(ROOT, "hooks"), name)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=full,
                                cwd=self.tmp), json.dumps(dict({"session_id": "sess-1", "cwd": self.projects["one"]},
                                                               **call)).encode()

    def hook(self, call, name="inhand-log.py", hooks=None, **env):
        p, given = self.hook_run(call, name, hooks, **env)
        out, err = p.communicate(given, timeout=60)
        self.assertEqual((p.returncode, err), (0, b""))
        return out.decode()

    def kept_launches(self):
        d = os.path.join(self.h, "switch")
        return [os.path.join(d, n) for n in sorted(os.listdir(d))] if os.path.isdir(d) else []

    def no_state_file(self):
        left = [os.path.join(d, n) for top in (self.dirs["one"], self.config) for d, _, names in os.walk(top)
                for n in names if n in ("inhand.json", "launches.json")]
        self.assertEqual(left, [])


class RunMixin:
    """The one run, its stdout and its export the same wherever the list is."""

    def run_all(self):
        for args, said in RUN:
            done = self.tool(*args)
            self.assertEqual((args, done.stdout, done.stderr), (args, said, ""))
        export = self.tool("export", "--at", T2, "--if-version", "3").stdout
        self.assertEqual(self.steady(json.loads(export)), GOLDEN["export"])
        doc = self.write("doc.json", dict(SESSION_DOC, at="2099-01-01T00:00:00Z"))
        self.assertEqual(self.tool("seed", doc, "--at", T2).stdout, "1 entry(ies) taken back: w9\n")
        self.assertEqual(self.tool("holds", code=1).stdout, "no: the timed jobs are held by session -\n")
        with open(os.path.join(self.dirs["one"], inhand.UNRECONCILED), "w") as fh:
            json.dump({"copy_at": T0, "restored_at": T1, "ids": ["w1"]}, fh)
        self.assertIn("not yet reconciled", self.tool("export", code=1).stderr)
        doc = self.write("doc.json", dict(SESSION_DOC, in_hand=[{"id": "w12", "text": "mend the frame", "at": T1}]))
        self.assertEqual(self.tool("reconcile", doc, "--at", T2).stdout, "reconciled: 1 entry(ies) taken back: w12\n")
        self.assertIn("nothing to reconcile", self.tool("reconcile", doc, code=1).stderr)
        old = self.write("old.json", {"in_hand": [{"id": "w1", "text": "sweep the shed", "at": T0}], "schedule": []})
        self.assertEqual(self.tool("import", old).stdout, "1 entry(ies) taken in: w13\n")
        self.assertIn("REFUSED", self.tool("done", "w99", code=1).stderr)

    @staticmethod
    def steady(doc):
        """The document without the one time the clock gives."""
        doc["data"].pop("changed", None)
        return doc


class AtFiles(RunMixin, Base):
    def setUp(self):
        super().setUp()
        self.record("files")

    def test_the_run_prints_and_writes_as_before(self):
        self.run_all()
        with open(self.file("one"), encoding="utf-8") as fh:
            text = fh.read()
        stamp = json.loads(text)["changed"]
        self.assertEqual(text.replace(stamp, "NOW"), GOLDEN["file"])
        self.assertEqual(self.rows(), inhand.empty())
        said = self.tool("list").stdout
        self.assertIn("- w13 (since %s" % T0, said)

    def test_a_list_set_aside_is_not_begun_anew(self):
        """D3: the record back at files by a restore, the list's file still where the flip set it aside."""
        self.tool("add", "of the first", "--at", T0)
        there = self.file("one") + ".aside-20300102T031000000000Z"
        os.rename(self.file("one"), there)
        was = sorted(os.listdir(self.dirs["one"]))
        for args, code in ((("add", "x"), 1), (("export",), 1), (("list",), 2)):
            done = self.tool(*args, code=code)
            self.assertIn("a list set aside stands beside it: do not begin a new one; see the runbook", done.stderr)
            self.assertNotIn(self.tmp, done.stderr)
        self.assertEqual(sorted(os.listdir(self.dirs["one"])), was)
        os.rename(there, self.file("one"))
        self.assertEqual(self.texts("one"), ["of the first"])

    def test_the_launches_are_written_as_before(self):
        for call in (LAUNCH, {"hook_event_name": "SubagentStart", "agent_type": "principal:grader", "agent_id": "g1a1"},
                     dict(LAUNCH, hook_event_name="PostToolUse", tool_response={"agentId": "g1a1"}),
                     {"hook_event_name": "SubagentStop", "agent_id": "g1a1"}):
            self.assertEqual(self.hook(call), "{}\n")
        [path] = [os.path.join(d, n) for d, _, names in os.walk(self.config) for n in names if n == "launches.json"]
        with open(path) as fh:
            [row] = json.load(fh)
        self.assertEqual({k: row[k] for k in ("id", "kind", "description", "agent_id", "returned_agent", "session")},
                         {"id": "h1", "kind": "principal:grader", "description": "grade two", "agent_id": "g1a1",
                          "returned_agent": "g1a1", "session": "sess-1"})
        self.assertTrue(row["ended"])
        self.assertIsNone(self.session())
        self.assertEqual(self.kept_launches(), [])


class AtStore(RunMixin, Base):
    def setUp(self):
        super().setUp()
        self.record("store")

    def test_the_same_run_and_no_file(self):
        self.run_all()
        self.no_state_file()
        self.assertEqual(sorted(e["text"] for e in self.rows()["in_hand"]),
                         ["mend the frame", "sweep the shed", "water the invented bed"])

    def test_raw_is_what_the_file_would_hold(self):
        with mock.patch.dict(os.environ, self.env()):
            self.assertIsNone(inhand.raw(self.dirs["one"]))
            self.assertIsNone(inhand.raw(self.dirs["two"]))
            self.tool("add", "count the made-up seeds", "--at", T0)
            self.tool("add", "count the made-up seeds", "--at", T0, project="two")
            one, two = inhand.raw(self.dirs["one"]), inhand.raw(self.dirs["two"])
        with open(self.file("two")) as fh:
            self.assertEqual(json.load(fh), two)
        self.assertEqual(one, dict(two, changed=one["changed"]))

    def test_each_project_shows_and_changes_its_own(self):
        """B2: the table's one list is the carried project's alone."""
        self.tool("add", "of the first", "--at", T0)
        self.tool("add", "of the second", "--at", T0, project="two")
        self.assertEqual((self.texts("one"), self.texts("two")), (["of the first"], ["of the second"]))
        self.assertFalse(os.path.exists(self.file("one")))
        self.assertTrue(os.path.exists(self.file("two")))
        self.tool("done", "w1", project="two")
        self.assertEqual((self.texts("one"), self.texts("two")), (["of the first"], []))
        self.assertIn("of the first", str(self.rows()))

    def test_a_directory_of_no_project_and_a_lost_flag_stop(self):
        self.dirs["other"], self.projects["other"] = os.path.join(self.tmp, "other"), self.projects["one"]
        done = self.tool("add", "x", project="other", code=2)
        self.assertTrue(done.stderr.startswith("RECORD-FAULT no-project"))
        core.merge_state({"record": "files"}, self.h)
        for mode in (("add", "x"), ("export",), ("hold",)):
            done = self.tool(*mode, code=2)
            self.assertTrue(done.stderr.startswith("RECORD-FAULT differs"), done.stderr)
            self.assertEqual(done.stdout, "")
        self.no_state_file()

    def test_a_list_not_to_be_had_exits_2(self):
        self.tool("add", "of the first")
        self.assertEqual(self.tool("list").stderr, "")
        with mock.patch.object(core, "open_store", side_effect=roles.StoreFail("made-up")):
            code, out, err = self.main("list")
        self.assertEqual(code, 2)
        self.assertEqual(err, "the store cannot be read: made-up\n")
        self.assertIn("could not be read", out)
        self.dirs["other"], self.projects["other"] = os.path.join(self.tmp, "other"), self.projects["one"]
        self.assertTrue(self.tool("list", project="other", code=2).stderr.startswith("RECORD-FAULT no-project"))
        core.merge_state({"record": "files"}, self.h)
        done = self.tool("list", code=2)
        self.assertTrue(done.stderr.startswith("RECORD-FAULT differs"), done.stderr)
        self.assertIn("RECORD-FAULT differs", done.stdout)

    def test_a_call_with_no_record_is_told_how(self):
        done = self.tool("add", "x", kind=None, code=1)
        self.assertIn("run it as `principal inhand …`", done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.rows(), inhand.empty())

    def test_a_kind_with_no_right_is_refused(self):
        self.assertIn("may not write work in hand", self.tool("add", "x", kind="recorder", code=1).stderr)

    def main(self, *args):
        spec = importlib.util.spec_from_file_location("inhand_tool", os.path.join(HERE, "inhand.py"))
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.env()), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tool.main([args[0], self.dirs["one"], *args[1:]])
        return code, out.getvalue(), err.getvalue()

    def between(self, times):
        """Another writer's entry lands after each of the first `times` reads."""
        real, left = inhand_rows.load, [times]

        def load(conn, project):
            data = real(conn, project)
            if left[0]:
                left[0] -= 1
                new = json.loads(json.dumps(data))
                inhand.add(new, "another's %d" % left[0], T1)
                inhand_rows.save(kit.actor("checker"), project, data, new, home=self.h)
            return data
        return mock.patch.object(inhand_rows, "load", load)

    def open_lines(self):
        from store import journal
        return [r for r in journal.journal(self.h).read() if r and r.get("state") not in ("struck", "withdrawn")]

    def test_another_write_between_is_read_again(self):
        with self.between(2):
            self.assertEqual(self.main("add", "mine", "--at", T0), (0, "w3\n", ""))
        self.assertEqual([e["text"] for e in self.rows()["in_hand"]], ["another's 1", "another's 0", "mine"])
        self.assertEqual(self.open_lines(), [])

    def test_a_third_time_stops_with_three(self):
        with self.between(3):
            code, out, err = self.main("add", "mine", "--at", T0)
        self.assertEqual((code, out), (3, ""))
        self.assertIn("nothing was written", err)
        self.assertNotIn("mine", str(self.rows()))

    # -- the launches

    def test_a_launch_lands_in_the_session_s_row(self):
        for call in (LAUNCH, {"hook_event_name": "SubagentStart", "agent_type": "principal:grader", "agent_id": "g1a1"},
                     dict(LAUNCH, hook_event_name="PostToolUse", tool_response={"agentId": "g1a1"})):
            self.assertEqual(self.hook(call), "{}\n")
        [row] = self.session()["launches"]
        self.assertEqual((row["kind"], row["agent_id"], row["returned_agent"]), ("principal:grader", "g1a1", "g1a1"))
        with mock.patch.dict(os.environ, self.env()):
            self.assertEqual(inhand.launches(os.path.join(self.tmp, "any"), "sess-1"), [row])
            self.assertEqual(inhand.launches(os.path.join(self.tmp, "any"), "sess-2"), [])
        self.no_state_file()
        # a start for an id already recorded changes nothing: no fault, and no write
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        last = c.execute("SELECT max(seq) FROM txn").fetchone()
        self.assertEqual(self.hook({"hook_event_name": "SubagentStart", "agent_type": "principal:grader",
                                    "agent_id": "g1a1"}), "{}\n")
        self.assertEqual(c.execute("SELECT max(seq) FROM txn").fetchone(), last)
        self.assertEqual(self.kept_launches(), [])

    def test_launches_at_once_all_land(self):
        runs = [self.hook_run(dict(LAUNCH, tool_input={"description": "job %d" % n})) for n in range(4)]
        for p, given in runs:
            p.stdin.write(given)
            p.stdin.close()
        for p, _ in runs:
            self.assertEqual(p.stdout.read(), b"{}\n")
            p.wait(60)
            p.stdout.close()
            p.stderr.close()
        rows = self.session()["launches"]
        self.assertEqual(sorted(r["description"] for r in rows), ["job %d" % n for n in range(4)])
        self.assertEqual(len({r["id"] for r in rows}), 4)

    def launch_between(self, times):
        real, left = inhand_rows.session_get, [times]
        other = kit.actor("coordinator")

        def get(conn, sid):
            got = real(conn, sid)
            if left[0]:
                left[0] -= 1
                body, seq = got or ({}, None)
                rows = list(body.get("launches") or []) + [{"id": "h%d" % (90 - left[0]), "description": "another's"}]
                inhand_rows.session_put(other, sid, {"launches": rows, "record": {"kept": 1}}, seq, home=self.h)
            return got
        return mock.patch.object(inhand_rows, "session_get", get)

    def hook_here(self, call):
        spec = importlib.util.spec_from_file_location("inhand_log", os.path.join(ROOT, "hooks", "inhand-log.py"))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        given = io.TextIOWrapper(io.BytesIO(json.dumps(dict(
            {"session_id": "sess-1", "cwd": self.projects["one"]}, **call)).encode()))
        out = io.StringIO()
        with mock.patch.dict(os.environ, self.env(None)), mock.patch.object(sys, "stdin", given), \
                contextlib.redirect_stdout(out):
            self.assertEqual(hook.main(), 0)
        return json.loads(out.getvalue())

    def test_a_launch_written_between_is_read_again(self):
        with self.launch_between(2):
            self.assertEqual(self.hook_here(LAUNCH), {})
        got = self.session()
        self.assertEqual([r["description"] for r in got["launches"]], ["another's", "another's", "grade two"])
        self.assertEqual(got["record"], {"kept": 1})
        self.assertEqual(self.open_lines(), [])

    def lost(self, out, event, why):
        said = out["hookSpecificOutput"]
        self.assertEqual(said["hookEventName"], event)
        words = said["additionalContext"]
        self.assertIn("LAUNCH NOT RECORDED", words)
        self.assertIn(why, words)
        [path] = self.kept_launches()
        self.assertIn("switch/" + os.path.basename(path), words)
        self.assertNotIn(self.tmp, words)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path) as fh:
            row = json.load(fh)
        self.assertEqual((row["session"], row["kind"], row["description"], row["event"]),
                         ("sess-1", "principal:grader", "grade two", event))

    def test_a_third_write_between_is_said_and_kept(self):
        with self.launch_between(3):
            out = self.hook_here(LAUNCH)
        self.lost(out, "PreToolUse", "three times")

    def test_a_store_gone_is_said_and_kept(self):
        os.rename(os.path.join(self.h, "store", "principal.db"), os.path.join(self.h, "store", "aside.db"))
        self.lost(json.loads(self.hook(LAUNCH)), "PreToolUse", "RECORD-FAULT store-gone")
        self.no_state_file()

    def test_a_store_held_is_said_and_kept(self):
        self.assertEqual(self.hook(LAUNCH), "{}\n")
        c = core.open_store(self.h, "rw")
        self.addCleanup(c.close)
        c.execute("BEGIN IMMEDIATE")
        out = json.loads(self.hook(dict(LAUNCH, hook_event_name="PostToolUse", tool_response={"agentId": "g1a1"}),
                                   PRINCIPAL_BUSY_MS="100"))
        self.lost(out, "PostToolUse", "StoreFail")
        with open(self.kept_launches()[0]) as fh:
            self.assertEqual(json.load(fh)["agent_id"], "g1a1")

    def test_a_start_lost_is_not_put_into_the_helper(self):
        core.merge_state({"record": "files"}, self.h)
        out = json.loads(self.hook({"hook_event_name": "SubagentStart", "agent_type": "principal:clean-reader",
                                    "agent_id": "g1a1"}))
        self.assertEqual(list(out), ["systemMessage"])
        self.assertIn("RECORD-FAULT differs", out["systemMessage"])
        self.assertEqual(len(self.kept_launches()), 1)

    def test_what_is_no_launch_is_neither_said_nor_kept(self):
        core.merge_state({"record": "files"}, self.h)
        self.assertEqual(self.hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {}}), "{}\n")
        self.assertEqual(self.kept_launches(), [])


class Rows(Base):
    def test_the_carry_writes_both_and_keeps_a_file_s_rev(self):
        carry = roles.Actor(kind="carry", session="s", call=None, agent_id=None, terminal=False)
        data = inhand.empty()
        inhand.add(data, "count the made-up seeds", T0)
        inhand_rows.save(carry, self.projects["one"], {"rev": 0}, data, home=self.h, rev=7)
        self.assertEqual(self.rows()["rev"], 7)
        inhand_rows.session_put(carry, "sess-1", {"launches": [{"id": "h1"}]}, None, home=self.h)
        self.assertEqual(self.session()["launches"], [{"id": "h1"}])
        with self.assertRaises(roles.Refused):
            inhand_rows.save(kit.actor("sitting"), self.projects["one"], {"rev": 7}, data, home=self.h, rev=9)

    def test_a_restore_s_mark_reads_the_file_restored(self):
        self.record("store")
        copy = os.path.join(self.tmp, "copy")
        os.makedirs(copy)
        with open(inhand.path_of(copy), "w") as fh:
            json.dump({"in_hand": [{"id": "w4", "text": "x"}], "schedule": []}, fh)
        inhand.mark_unreconciled(copy, T0, T1)
        self.assertEqual(inhand.unreconciled(copy)["ids"], ["w4"])


class WithoutBriefing(Base):
    """The two hooks run where `briefing.py` and `brief-session.py` are gone."""

    def setUp(self):
        super().setUp()
        self.record("files")
        plugin = os.path.join(self.tmp, "plugin")
        shutil.copytree(os.path.join(ROOT, "hooks"), os.path.join(plugin, "hooks"),
                        ignore=shutil.ignore_patterns("__pycache__", "briefing.py", "brief-session.py"))
        for name in ("tools", "agents", ".claude-plugin"):
            if os.path.isdir(os.path.join(ROOT, name)):
                os.symlink(os.path.join(ROOT, name), os.path.join(plugin, name))
        self.hooks = os.path.join(plugin, "hooks")

    def test_both(self):
        self.tool("add", "count the made-up seeds", "--at", T0)
        self.assertEqual(self.hook(LAUNCH, hooks=self.hooks), "{}\n")
        call = {"hook_event_name": "PreCompact", "trigger": "auto"}
        said = self.hook(call, "inhand-precompact.py", self.hooks)
        self.assertIn("count the made-up seeds", said)
        self.assertIn("; not yet started) grade two", said)
        for more in ({"agent_id": "g1a1"}, {"agent_type": "principal:clean-reader"}):
            self.assertEqual(self.hook(dict(call, **more), "inhand-precompact.py", self.hooks), "")


if __name__ == "__main__":
    unittest.main()
