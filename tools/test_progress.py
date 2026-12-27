"""The opening's progress kept as data: `progress.py`, run as a process in a
project with a sitting open, the marks `brief.py install` and
`predictions.py stamp` make themselves, and the hooks that print it with
the work in hand."""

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
from hypo import progress, record
from store import core, doc_rows, journal
from support import fixture

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
HOOKS = os.path.join(ROOT, "hooks")
T = "2030-01-02T03:04:05Z"
OLD = "2020-01-02T03:04:05Z"
SID = "s203001020304"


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
                                 "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID")}
        self.env["HOME"] = os.path.join(self.tmp, "home")
        self.state = os.path.join(self.tmp, "durable", "state")
        self.scratch = os.path.join(self.env["HOME"], ".claude", "jobs", "j1", "tmp", "s")

    def tool(self, name, *args, code=0, cwd=None, env=None):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, name)] + list(args),
                              cwd=cwd or self.project, capture_output=True, text=True,
                              env=env or self.env, timeout=60)
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        return done

    def hook(self, name, call, *args):
        call = dict(call)
        call.setdefault("cwd", self.project)
        done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, name)] + list(args),
                              input=json.dumps(call).encode(), capture_output=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.decode()

    def open_sitting(self):
        self.tool("state.py", "set", self.state)
        self.tool("state.py", "open", SID, self.scratch)

    def record(self):
        with open(os.path.join(self.scratch, "speaker", "progress.json")) as fh:
            return json.load(fh)


class ModuleTest(unittest.TestCase):
    def test_the_steps_are_fixed_and_each_of_a_kind(self):
        self.assertEqual(len(progress.NAMES), len(set(progress.NAMES)))
        for name, kind, words in progress.STEPS:
            self.assertIn(kind, (progress.SITTING, progress.SESSION), name)
            self.assertTrue(words, name)
        self.assertEqual(progress.NAMES[0], "agents")
        self.assertEqual(progress.NAMES[-1], "report")
        self.assertLess(progress.NAMES.index("tabs"), progress.NAMES.index("graph"))
        self.assertLess(progress.NAMES.index("graph"), progress.NAMES.index("brief"))

    def test_a_step_of_the_session_counts_only_for_the_session_that_marked_it(self):
        data = progress.empty(SID)
        progress.mark(data, "agents", "done", T, "sess-a")
        progress.mark(data, "tab-list", "done", T, "sess-a")
        self.assertTrue(progress.done_now(data, "agents", "sess-a"))
        self.assertFalse(progress.done_now(data, "agents", "sess-b"))
        self.assertTrue(progress.done_now(data, "tab-list", "sess-b"))
        self.assertEqual(progress.next_step(data, "sess-a"), "card")
        self.assertEqual(progress.next_step(data, "sess-b"), "agents")
        said = "\n".join(progress.status(data, "sess-b", clock=T))
        self.assertIn("- agents (each session): done %s (0m ago) by session sess-a; not yet "
                      "done by this session" % T, said)
        self.assertIn("Done: tab-list.", said)
        self.assertNotIn("- tab-list", said)
        self.assertIn("- graph (once): not done", said)
        self.assertIn("- line-doc-read (each session): not done", said)
        self.assertTrue(said.endswith("Next: agents."))
        self.assertIn("not an instruction", said)

    def test_a_blocked_step_is_next_and_says_why(self):
        data = progress.empty(SID)
        for name in progress.NAMES:
            progress.mark(data, name, "done", T, "s")
        self.assertIsNone(progress.next_step(data, "s"))
        self.assertIn("Next: none; every step is done.", progress.status(data, "s"))
        self.assertIn("Done: %s." % ", ".join(progress.NAMES), progress.status(data, "s"))
        progress.mark(data, "tabs", "blocked", T, "s", "two tabs not fetched",
                      ["conventions", "tradition"])
        self.assertEqual(progress.next_step(data, "s"), "tabs")
        said = "\n".join(progress.status(data, "s", clock=T))
        self.assertIn("- tabs (once): blocked %s (0m ago) by session s: two tabs not fetched; "
                      "detail: conventions, tradition" % T, said)
        self.assertEqual(data["rev"], len(progress.NAMES) + 1)

    def test_what_is_refused(self):
        data = progress.empty(SID)
        for args in (("nowhere", "done", T, "s"), ("tabs", "half", T, "s"),
                     ("agents", "done", T, None), ("tabs", "blocked", T, "s", " "),
                     ("tabs", "done", T, "s", "a reason"),
                     ("tabs", "blocked", T, "s", "x" * (progress.WORDS + 1))):
            with self.subTest(args=args), self.assertRaises(progress.Refused):
                progress.mark(data, *args)
        for detail in ([" "], ["w"] * (progress.DETAILS + 1), ["x" * (progress.DETAIL + 1)]):
            with self.subTest(detail=detail[:2]), self.assertRaises(progress.Refused):
                progress.mark(data, "tabs", "done", T, "s", None, detail)
        self.assertEqual(data["steps"], {})
        # a step of the sitting needs no session
        progress.mark(data, "graph", "done", T, None)
        self.assertTrue(progress.done_now(data, "graph", None))


class CliTest(Base):
    def test_no_sitting_open_is_refused(self):
        self.assertIn("no sitting is recorded open",
                      self.tool("progress.py", "status", code=1).stderr)
        self.tool("state.py", "set", self.state)
        self.tool("progress.py", "done", "graph", code=1)
        outside = os.path.join(self.tmp, "elsewhere")
        os.makedirs(outside)
        self.assertIn("no project", self.tool("progress.py", "status", code=1,
                                              cwd=outside).stderr)
        # the steps are listed anywhere
        listed = self.tool("progress.py", "steps", cwd=outside).stdout.splitlines()
        self.assertEqual([x.split(" ", 1)[0] for x in listed], list(progress.NAMES))

    def test_done_blocked_and_status(self):
        self.open_sitting()
        said = self.tool("progress.py", "status", "--session", "sess-a").stdout
        self.assertIn("The opening of sitting %s, kept at %s" % (
            SID, os.path.join(self.scratch, "speaker", "progress.json")), said)
        self.assertTrue(said.endswith("Next: agents.\n"), said)
        self.assertIn("No record of this sitting's opening stands", said)
        self.assertFalse(os.path.exists(os.path.join(self.scratch, "speaker",
                                                     "progress.json")))
        self.assertEqual(self.tool("progress.py", "done", "agents", "--at", T, "--session",
                                   "sess-a").stdout, "agents: done at %s\n" % T)
        self.tool("progress.py", "blocked", "tabs", "--reason", "a tab not fetched",
                  "--detail", "conventions", "--session", "sess-a")
        self.tool("progress.py", "done", "card", code=1)  # no session's id
        self.assertIn("no step of the opening is named 'graf'",
                      self.tool("progress.py", "done", "graf", "--session", "sess-a",
                                code=1).stderr)
        self.tool("progress.py", "blocked", "tabs", "--session", "sess-a", code=2)
        kept = self.record()
        self.assertEqual(kept["sitting"], SID)
        self.assertEqual(kept["steps"]["tabs"], {
            "state": "blocked", "at": kept["steps"]["tabs"]["at"], "session": "sess-a",
            "reason": "a tab not fetched", "detail": ["conventions"]})
        self.assertEqual(kept["rev"], 2)
        env = dict(self.env, CLAUDE_CODE_SESSION_ID="sess-a")
        said = self.tool("progress.py", "status", env=env).stdout
        self.assertTrue(said.endswith("Next: card.\n"), said)
        said = self.tool("progress.py", "status", "--session", "sess-b").stdout
        self.assertTrue(said.endswith("Next: agents.\n"), said)
        self.assertIn("not yet done by this session", said)

    def test_a_record_of_another_sitting_is_set_aside(self):
        self.open_sitting()
        os.makedirs(os.path.join(self.scratch, "speaker"))
        with open(os.path.join(self.scratch, "speaker", "progress.json"), "w") as fh:
            json.dump({"sitting": "s202001020304", "rev": 3,
                       "steps": {"graph": {"state": "done", "at": OLD}}}, fh)
        said = self.tool("progress.py", "status").stdout
        self.assertIn("A record of sitting s202001020304 stands there and is set aside", said)
        self.assertIn("- graph (once): not done", said)
        self.tool("progress.py", "done", "shares")
        self.assertNotIn("No record of this sitting's opening stands",
                         self.tool("progress.py", "status").stdout)
        self.assertEqual(set(self.record()["steps"]), {"shares"})
        with open(os.path.join(self.scratch, "speaker", "progress.json"), "w") as fh:
            fh.write("[]")
        self.assertIn("is not a record", self.tool("progress.py", "status", code=1).stderr)

    def test_a_restored_unconfirmed_sitting_or_a_scratch_gone_is_refused(self):
        self.open_sitting()
        config = os.path.join(self.env["HOME"], ".claude", "principal", "state.json")
        with open(config) as fh:
            data = json.load(fh)
        held = data["sittings"]["notebook:x#"]
        data["sittings"]["notebook:x#"] = dict(held, restored=T)
        with open(config, "w") as fh:
            json.dump(data, fh)
        self.assertIn("not confirmed", self.tool("progress.py", "status", code=1).stderr)
        data["sittings"]["notebook:x#"] = held
        with open(config, "w") as fh:
            json.dump(data, fh)
        shutil.rmtree(self.scratch)
        self.assertIn("is gone", self.tool("progress.py", "done", "graph", code=1).stderr)

    def test_concurrent_marks_lose_nothing(self):
        self.open_sitting()
        names = [n for n, kind, _ in progress.STEPS if kind == progress.SITTING]
        procs = [subprocess.Popen([sys.executable, "-B", os.path.join(HERE, "progress.py"),
                                   "done", name, "--at", T], cwd=self.project, env=self.env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for name in names]
        for p in procs:
            self.assertEqual(p.wait(timeout=120), 0, p.stderr.read())
            p.stdout.close()
            p.stderr.close()
        kept = self.record()
        self.assertEqual(sorted(kept["steps"]), sorted(names))
        self.assertEqual(kept["rev"], len(names))
        self.assertEqual([n for n in os.listdir(os.path.join(self.scratch, "speaker"))
                          if n.endswith(".tmp")], [])


#: a run of the opening's marks: each command, and what the code before the store printed
RUN = (
    (("done", "tab-list", "--detail", "nine made-up tabs", "--at", T, "--session", "sess-a"),
     "tab-list: done at 2030-01-02T03:04:05Z\n"),
    (("blocked", "tabs", "--reason", "one made-up tab is not fetched", "--at", T),
     "tabs: blocked at 2030-01-02T03:04:05Z\n"),
    (("done", "card", "--at", T, "--session", "sess-a"), "card: done at 2030-01-02T03:04:05Z\n"),
    (("adopt", "--at", T), "marked from evidence: none\n"),
    (("status", "--session", "sess-b"),
     "The opening of sitting s203001020304, kept at TMP/home/.claude/jobs/j1/tmp/s/speaker/progress.json (a record of "
     "what is done, not an instruction):\n"
     "Done: tab-list.\n"
     "- agents (each session): not done\n"
     "- card (each session): done 2030-01-02T03:04:05Z (0m ago) by session sess-a; not yet done by this session\n"
     "- open-lines (each session): not done\n- board (each session): not done\n"
     "- line-doc-read (each session): not done\n- line-doc (once): not done\n- session (each session): not done\n"
     "- smoke (each session): not done\n- timed (each session): not done\n- comments (each session): not done\n"
     "- tabs (once): blocked 2030-01-02T03:04:05Z (0m ago) by no session: one made-up tab is not fetched\n"
     "- paged (once): not done\n- graph (once): not done\n- shares (once): not done\n- residue (once): not done\n"
     "- divergence (once): not done\n- check (once): not done\n- reach-read (once): not done\n"
     "- lines (once): not done\n- brief (once): not done\n- predictions (each session): not done\n"
     "- report (once): not done\nNext: agents.\n"))
RECORD = """{
 "changed": "2030-01-02T03:04:05Z",
 "rev": 3,
 "sitting": "s203001020304",
 "steps": {
  "card": {
   "at": "2030-01-02T03:04:05Z",
   "session": "sess-a",
   "state": "done"
  },
  "tab-list": {
   "at": "2030-01-02T03:04:05Z",
   "detail": [
    "nine made-up tabs"
   ],
   "session": "sess-a",
   "state": "done"
  },
  "tabs": {
   "at": "2030-01-02T03:04:05Z",
   "reason": "one made-up tab is not fetched",
   "state": "blocked"
  }
 }
}
"""


class RecordTest(Base):
    """The same marks by the record's flag: the file, or the store's row."""

    def setUp(self):
        super().setUp()
        self.h = kit.home(self)
        self.open_sitting()
        self.kind("sitting")

    def kind(self, kind):
        self.env["PRINCIPAL_HOME"] = self.h
        self.env.pop("PRINCIPAL_CALL", None)
        if kind:
            self.env["PRINCIPAL_CALL"] = kit.call(self.h, kind)["PRINCIPAL_CALL"]

    def row(self):
        return doc_rows.read("progress", SID, self.h)

    def said(self):
        return [self.tool("progress.py", *args).stdout.replace(self.tmp, "TMP") for args, _ in RUN]

    def speaker(self):
        return sorted(os.listdir(os.path.join(self.scratch, "speaker"))) \
            if os.path.isdir(os.path.join(self.scratch, "speaker")) else []

    def main(self, *args):
        spec = importlib.util.spec_from_file_location("progress_tool", os.path.join(HERE, "progress.py"))
        mod = importlib.util.module_from_spec(spec)
        out, err, here = io.StringIO(), io.StringIO(), os.getcwd()
        os.chdir(self.project)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                spec.loader.exec_module(mod)
                code = mod.main(list(args))
        finally:
            os.chdir(here)
        return code, out.getvalue(), err.getvalue()

    def between(self, times):
        """Another write of the row after each of the first `times` reads of it."""
        real, seen = doc_rows.read, []

        def read(kind, id, home=None):
            got = real(kind, id, home)
            seen.append(1)
            if len(seen) <= times:
                data = got[0] if got else progress.empty(SID)
                progress.mark(data, progress.NAMES[-1 - len(seen)], "done", T, "sess-other")
                doc_rows.put(kit.actor("sitting", "sess-other"), kind, id, data, got[1] if got else None, home=self.h)
            return got
        patch = mock.patch.object(doc_rows, "read", read)
        patch.start()
        self.addCleanup(patch.stop)
        return seen

    def test_at_files_the_old_output_and_file(self):
        record.set_made_up(self.h, "files")
        self.assertEqual(self.said(), [said for _, said in RUN])
        with open(os.path.join(self.scratch, "speaker", "progress.json")) as fh:
            self.assertEqual(fh.read(), RECORD)
        self.assertIsNone(self.row())

    def test_at_store_the_same_output_and_no_file(self):
        self.assertEqual(self.said(), [said for _, said in RUN])
        self.assertEqual(self.row()[0], json.loads(RECORD))
        self.assertEqual(self.speaker(), [])

    def test_a_flip_while_the_lock_was_waited_for_writes_no_file(self):
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(progress, "kept", side_effect=[False, True]):
            progress.change(self.scratch, SID, "graph", "done", T, "sess-1")
        self.assertFalse(os.path.exists(progress.path_of(self.scratch)))
        self.assertEqual(list(self.row()[0]["steps"]), ["graph"])

    def test_a_write_between_is_read_again_on_the_one_line(self):
        self.between(2)
        code, out, err = self.main("done", "graph", "--at", T)
        self.assertEqual((code, out, err), (0, "graph: done at %s\n" % T, ""))
        self.assertEqual(sorted(self.row()[0]["steps"]), sorted(["graph", "predictions", "brief"]))
        self.assertEqual(self.row()[0]["rev"], 3)
        self.assertEqual(journal.lines(home=self.h), [])

    def test_the_third_time_it_exits_3(self):
        seen = self.between(9)
        code, out, err = self.main("done", "graph", "--at", T)
        self.assertEqual((code, out, len(seen)), (3, "", 3))
        self.assertIn("(attempt %s)" % journal.lines(home=self.h)[0]["id"], err)
        self.assertNotIn("graph", self.row()[0]["steps"])

    def test_a_call_with_no_kind_and_another_kind_write_nothing(self):
        for kind, words in ((None, "run it as `principal progress"), ("recorder", "may not write doc kind progress")):
            self.kind(kind)
            self.assertIn(words, self.tool("progress.py", "done", "graph", "--at", T, code=1).stderr)
        self.assertIsNone(self.row())
        self.assertEqual(self.speaker(), [])

    def test_aside_moves_no_file_left_behind(self):
        path = os.path.join(self.scratch, "speaker", "progress.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write("{ not a record")
        self.assertIn("in the store", self.tool("progress.py", "aside", "--at", T, code=1).stderr)
        self.assertEqual(self.speaker(), ["progress.json"])
        self.assertIn("nothing is marked yet", self.tool("progress.py", "status").stdout)

    def test_a_record_that_cannot_be_told_stops_every_mode(self):
        core.merge_state({"record": "files"}, self.h)            # the store says `store`
        for args in (("status",), ("done", "graph", "--at", T), ("aside", "--at", T)):
            done = self.tool("progress.py", *args, code=2)
            self.assertTrue(done.stderr.startswith("RECORD-FAULT differs"), done.stderr)
            self.assertEqual(done.stdout, "")
        self.assertEqual(self.speaker(), [])


class SequenceTest(Base):
    def test_the_first_steps_are_marked_once_the_sitting_is_open_in_their_order(self):
        self.tool("state.py", "set", self.state)
        # read before a new sitting is opened: marking them is refused then
        self.assertIn("no sitting is recorded open",
                      self.tool("progress.py", "done", "agents", "--session", "s",
                                code=1).stderr)
        self.tool("state.py", "open", SID, self.scratch)
        for step in ("agents", "card", "open-lines", "board"):
            self.tool("progress.py", "done", step, "--session", "s")
        said = self.tool("progress.py", "status", "--session", "s").stdout
        self.assertIn("Done: agents, card, open-lines, board.", said)
        self.assertTrue(said.endswith("Next: line-doc-read.\n"), said)


class AdoptAsideTest(Base):
    def fetched(self, names, views_of, batch="open", sitting=SID, state="done"):
        """A fetch on the board, its tabs file naming ``names`` and its views
        directory holding a view of each of ``views_of``."""
        jid = "%s-%s-1-fetch" % (sitting, batch)
        views = os.path.join(self.scratch, "coordinator", "views", jid)
        os.makedirs(views, exist_ok=True)
        for n in views_of:
            with open(os.path.join(views, n + ".json"), "w") as fh:
                fh.write("{}")
        listed = os.path.join(self.scratch, "coordinator", "lists", jid, "doc-a.json")
        os.makedirs(os.path.dirname(listed), exist_ok=True)
        with open(listed, "w") as fh:
            fh.write("{}")
        tabs = os.path.join(self.scratch, "tabs-%s.txt" % jid)
        with open(tabs, "w") as fh:
            fh.write("".join(n + "\n" for n in names))
        return jid, {"state": state, "kind": "fetch", "sitting": sitting, "batch": batch,
                     "inputs": {"tabs": tabs}, "result": {"views": views, "list": listed}}

    def board(self, *jobs):
        with open(os.path.join(self.state, "board.json"), "w") as fh:
            json.dump({"jobs": dict(jobs)}, fh)

    def test_adopt_marks_only_what_its_evidence_shows(self):
        self.open_sitting()
        self.assertIn("marked from evidence: none", self.tool("progress.py", "adopt").stdout)
        graph = os.path.join(self.scratch, "graph.json")
        shutil.copyfile(fixture("brief"), graph)
        os.makedirs(os.path.join(self.scratch, "tabs"))
        with open(os.path.join(self.scratch, "tabs", "q1.md"), "w") as fh:
            fh.write("x\n")
        self.board(self.fetched(["a", "b"], ["a", "b"]),
                   ("%s-open-linedoc-probe" % SID, {"state": "queued", "kind": "probe",
                                                     "sitting": SID, "batch": "open"}))
        self.tool("progress.py", "done", "paged", "--detail", "marked by hand")
        said = self.tool("progress.py", "adopt").stdout
        self.assertEqual(said, "marked from evidence: tab-list tabs graph\n")
        steps = self.record()["steps"]
        self.assertEqual(steps["paged"]["detail"], ["marked by hand"])
        self.assertTrue(steps["graph"]["detail"][0].startswith("evidence: the graph file"))
        self.assertIn("a view of each of its 2 tabs", steps["tabs"]["detail"][0])
        for step in ("line-doc", "shares", "report"):
            self.assertNotIn(step, steps)
        # the brief installed from this graph is evidence too
        where = self.tool("brief.py", "install", graph, "--line", "rotation", "--at",
                          T).stdout.strip().splitlines()[-1]
        found = progress.evidence(self.scratch, SID, self.state, where)
        self.assertTrue(found["brief"][1][0].startswith("evidence: the brief in %s" % where))
        self.assertNotIn("brief", progress.evidence(self.scratch, SID, self.state, None))

    def test_weak_or_foreign_evidence_is_none(self):
        self.open_sitting()
        # a graph that does not read, and an empty paged tab
        with open(os.path.join(self.scratch, "graph.json"), "w") as fh:
            fh.write('{"questions": 5}')
        os.makedirs(os.path.join(self.scratch, "tabs"))
        open(os.path.join(self.scratch, "tabs", "q1.md"), "w").close()
        # a fetch of a later batch, and one of another sitting
        self.board(self.fetched(["a"], ["a"], batch="b2"),
                   self.fetched(["a"], ["a"], sitting="s202001020304"))
        self.assertEqual(progress.evidence(self.scratch, SID, self.state, None), {})
        # an object the reader takes, holding no question, is no graph
        for text in ("{}", '{"artifact": "x", "questions": []}'):
            with open(os.path.join(self.scratch, "graph.json"), "w") as fh:
                fh.write(text)
            self.assertNotIn("graph", progress.evidence(self.scratch, SID, None, None))

    def test_tabs_with_views_missing_are_blocked_with_the_names(self):
        self.open_sitting()
        names = ["t%d" % n for n in range(12)]
        self.board(self.fetched(names, names[:2]))
        self.assertIn("tabs (blocked)", self.tool("progress.py", "adopt").stdout)
        row = self.record()["steps"]["tabs"]
        self.assertEqual(row["state"], "blocked")
        self.assertEqual(row["detail"][0], "10 missing")
        self.assertEqual(row["detail"][1:], names[2:2 + progress.DETAILS - 1])

    def test_the_report_only_from_what_was_written_after_the_sitting_opened(self):
        self.open_sitting()  # SID opened 2030-01-02T03:04Z
        ordo = os.path.join(self.scratch, "speaker", "ordo")
        os.makedirs(ordo)
        card = os.path.join(ordo, "current.json")

        def put(prompt, at):
            with open(card, "w") as fh:
                json.dump({"data": {"next": {"kind": "work", "prompt": prompt,
                                             "put_at": at}}}, fh)

        for prompt, at in (("", "2030-01-02T05:00:00Z"),
                           ("Water the plants.", "2030-01-02T03:00:00Z"),
                           ("Water the plants.", None)):
            put(prompt, at)
            self.assertNotIn("report", progress.evidence(self.scratch, SID, None, None))
        put("Water the plants.", "2030-01-02T05:00:00Z")
        self.assertIn("report", self.tool("progress.py", "adopt").stdout)
        os.remove(card)
        session = os.path.join(ordo, "session.json")
        with open(session, "w") as fh:
            json.dump({"at": "2030-01-01T00:00:00Z", "in_hand": []}, fh)
        self.assertNotIn("report", progress.evidence(self.scratch, SID, None, None))
        with open(session, "w") as fh:
            json.dump({"at": "2030-01-02T04:00:00Z", "in_hand": []}, fh)
        self.assertIn("written 2030-01-02T04:00:00Z, after the sitting opened",
                      progress.evidence(self.scratch, SID, None, None)["report"][1][0])

    def test_adopt_refuses_another_sitting_s_scratch(self):
        self.open_sitting()
        with open(os.path.join(self.scratch, "graph.json"), "w") as fh:
            fh.write("{}")
        os.makedirs(os.path.join(self.scratch, "speaker"), exist_ok=True)
        with open(os.path.join(self.scratch, "speaker", "progress.json"), "w") as fh:
            json.dump({"sitting": "s202001020304", "rev": 1, "steps": {}}, fh)
        self.assertIn("a record of sitting s202001020304 stands in this scratch",
                      self.tool("progress.py", "adopt", code=1).stderr)
        # a sitting opened with a scratch carried from another
        self.tool("state.py", "close")
        old = self.scratch
        self.scratch = os.path.join(self.env["HOME"], ".claude", "jobs", "j2", "tmp", "s")
        self.tool("state.py", "open", "s203001020305", self.scratch, "--adopt", old)
        self.assertIn("carried from %s" % os.path.realpath(old),
                      self.tool("progress.py", "adopt", code=1).stderr)

    def test_an_unreadable_record_is_set_aside_never_deleted(self):
        self.open_sitting()
        path = os.path.join(self.scratch, "speaker", "progress.json")
        self.assertIn("no record stands", self.tool("progress.py", "aside", code=1).stderr)
        self.tool("progress.py", "done", "graph")
        self.assertIn("reads; nothing is set aside",
                      self.tool("progress.py", "aside", code=1).stderr)
        with open(path, "w") as fh:
            fh.write("{")
        self.tool("progress.py", "done", "shares", code=1)
        said = self.tool("progress.py", "aside", "--at", T).stdout.strip()
        self.assertEqual(said, "set aside: %s.unreadable-20300102T030405Z" % path)
        with open(said.split(": ", 1)[1]) as fh:
            self.assertEqual(fh.read(), "{")
        self.tool("progress.py", "done", "shares")
        self.assertEqual(set(self.record()["steps"]), {"shares"})


class OwnMarksTest(Base):
    def test_install_and_stamp_over_the_sitting_s_graph_mark_their_steps(self):
        self.open_sitting()
        graph = os.path.join(self.scratch, "graph.json")
        shutil.copyfile(fixture("brief"), graph)
        env = dict(self.env, CLAUDE_CODE_SESSION_ID="sess-a")
        done = self.tool("brief.py", "install", graph, "--line", "rotation", "--at", T, env=env)
        self.assertIn("the opening's step brief is marked done", done.stderr)
        done = self.tool("predictions.py", "stamp", graph, "--at", T, env=env)
        self.assertIn("predictions-read:", done.stdout)
        self.assertNotIn("marked", done.stdout)
        self.assertIn("the opening's step predictions is marked done", done.stderr)
        steps = self.record()["steps"]
        self.assertEqual((steps["brief"]["state"], steps["predictions"]["session"]),
                         ("done", "sess-a"))

    def test_another_graph_or_no_sitting_marks_nothing(self):
        other = os.path.join(self.tmp, "elsewhere", "graph.json")
        os.makedirs(os.path.dirname(other))
        shutil.copyfile(fixture("brief"), other)
        done = self.tool("brief.py", "install", other, "--line", "rotation", "--at", T)
        self.assertNotIn("the opening's step", done.stderr)
        self.open_sitting()
        done = self.tool("predictions.py", "stamp", other, "--at", T)
        self.assertEqual(done.stderr, "")
        self.assertFalse(os.path.exists(os.path.join(self.scratch, "speaker",
                                                     "progress.json")))
        # a step of the session with no session's id is said and not marked
        graph = os.path.join(self.scratch, "graph.json")
        shutil.copyfile(fixture("brief"), graph)
        done = self.tool("predictions.py", "stamp", graph, "--at", T)
        self.assertIn("is not marked: no session's id is known", done.stderr)


class HookTest(Base):
    def test_the_progress_pushes_no_row_of_the_view_out(self):
        self.open_sitting()
        call = {"hook_event_name": "SessionStart", "source": "compact", "session_id": "s"}
        before = self.hook("brief-session.py", call, "inhand")
        for n, name in enumerate(progress.NAMES):
            self.tool("progress.py", "blocked", name, "--session", "s", "--reason", "x" * 250,
                      "--detail", "d" * 200, "--detail", "e" * 200)
        after = self.hook("brief-session.py", call, "inhand")
        view = after[:after.index("The opening of sitting")]
        self.assertEqual(view, before[:before.index("The opening of sitting")])
        self.assertLessEqual(len(after) - len(view), progress.SHOWN)
        self.assertIn("Next: agents.", after)
        self.assertIn("(the rest: tools/progress.py status)", after)
        self.assertLessEqual(len(after), 10000)

    def test_the_work_in_hand_carries_the_opening_s_progress_where_a_sitting_is_open(self):
        call = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "sess-b"}
        self.tool("state.py", "set", self.state)
        self.assertNotIn("The opening of sitting", self.hook("brief-session.py", call,
                                                             "inhand"))
        self.tool("state.py", "open", SID, self.scratch)
        self.tool("inhand.py", "add", self.state, "a fetch", "--at", T, "--session", "sess-a")
        self.tool("progress.py", "done", "agents", "--session", "sess-a")
        self.tool("progress.py", "done", "tab-list", "--session", "sess-a")
        said = self.hook("brief-session.py", call, "inhand")
        self.assertIn("The opening of sitting %s" % SID, said)
        self.assertIn("Done: tab-list.", said)
        self.assertIn("Next: agents.", said)
        self.assertLess(said.index("a fetch"), said.index("The opening of sitting"))
        said = self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact",
                                                  "trigger": "auto", "session_id": "sess-a"})
        self.assertIn("Next: card.", said)
        # a record that cannot be read is one line, and the rest is printed
        with open(os.path.join(self.scratch, "speaker", "progress.json"), "w") as fh:
            fh.write("{")
        said = self.hook("brief-session.py", call, "inhand")
        self.assertIn("The opening's progress of sitting %s could not be read" % SID, said)
        self.assertIn("tools/progress.py aside sets it aside", said)
        self.assertIn("a fetch", said)


if __name__ == "__main__":
    unittest.main()
