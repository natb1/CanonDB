"""The readings of words out of reach by the record's flag: at `files` what `reach.py` printed and wrote before the
store (`SAID`, `FILE`, taken from the code before it), at `store` the same words from the one row and no file, each
project's own readings, and a write another write came before. Every word and id here is invented; the homes are
temporary."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import model, readings, record, state  # noqa: E402
from store import core, doc_rows, journal, transfer  # noqa: E402
from support import fixture  # noqa: E402

GRAPH = fixture("invalid-reach")
T0, T1 = "2020-01-01T03:04:05Z", "2020-01-02T03:04:05Z"
#: a reading of a tab the graph holds whose use is gone, and one of a tab it does not hold
GONE = {"key": "k-gone", "question": "canon", "word": "lantern", "part": "definition 9", "hash": "0" * 8,
        "verdict": "term", "by": "tester", "at": T0, "reason": "A made-up reason."}
AFAR = {"key": "k-afar", "question": "no-such-tab", "word": "kettle", "part": "definition 1", "hash": "1" * 8,
        "verdict": "ordinary", "by": "tester", "at": T0, "reason": "Another made-up reason."}
SAID = {
    "unread": "1 use(s) not yet read -> TMP/handed.json\n",
    "list-before": "term     canon 'lantern' in definition 9, by tester at 2020-01-01T03:04:05Z [gone]: A made-up "
                   "reason.\n"
                   "ordinary no-such-tab 'kettle' in definition 1, by tester at 2020-01-01T03:04:05Z [not read]: "
                   "Another made-up reason.\n"
                   "unread   canon 'grade' in \u2261 assent (b476ee6f9c56a982)\n",
    "prune": "pruned: canon 'lantern' in definition 9, read term by tester at 2020-01-01T03:04:05Z\n"
             "1 reading(s) pruned from TMP/state-one/reach-readings.json\n",
    "add": "read: canon 'grade' in \u2261 assent as ordinary\n",
    "again": "replaced: canon 'grade' in \u2261 assent, read ordinary by a reader\n"
             "read: canon 'grade' in \u2261 assent as term\n",
    "take": "replaced: canon 'grade' in \u2261 assent, read term by another reader\n"
            "read: canon 'grade' in \u2261 assent as ordinary\n",
    "list": "ordinary no-such-tab 'kettle' in definition 1, by tester at 2020-01-01T03:04:05Z [not read]: Another "
            "made-up reason.\n"
            "ordinary canon 'grade' in \u2261 assent, by a third at 2020-01-02T03:04:05Z [stands]: Read once more.\n"}
FILE = """{
 "readings": [
  {
   "at": "2020-01-01T03:04:05Z",
   "by": "tester",
   "hash": "11111111",
   "key": "k-afar",
   "part": "definition 1",
   "question": "no-such-tab",
   "reason": "Another made-up reason.",
   "verdict": "ordinary",
   "word": "kettle"
  },
  {
   "at": "2020-01-02T03:04:05Z",
   "by": "a third",
   "hash": "348d61bba625",
   "key": "b476ee6f9c56a982",
   "part": "\\u2261 assent",
   "question": "canon",
   "reason": "Read once more.",
   "verdict": "ordinary",
   "word": "grade"
  }
 ]
}
"""


class Base(unittest.TestCase):
    at_store = False

    def setUp(self):
        self.h = kit.home(self)
        self.tmp = os.path.dirname(self.h)
        self.config = os.path.join(self.tmp, "config")
        os.makedirs(os.path.join(self.config, "principal"))
        self.projects, self.dirs, self.roots = {}, {}, {}
        for name in ("one", "two"):
            root = os.path.join(self.tmp, name)
            os.makedirs(os.path.join(root, ".principal"))
            with open(os.path.join(root, ".principal", "notebook.json"), "w") as fh:
                json.dump({"artifact": "made-up-" + name}, fh)
            self.dirs[name] = os.path.join(self.tmp, "state-" + name)
            os.makedirs(self.dirs[name])
            self.roots[name], self.projects[name] = root, state.project_key(root)
        recorded = {self.projects[n]: self.dirs[n] for n in self.dirs}
        core.merge_state({"projects": recorded}, self.h)
        with open(os.path.join(self.config, "principal", "state.json"), "w") as fh:
            json.dump({"projects": recorded, "sittings": {}}, fh)
        self.key = readings.uses(model.load(GRAPH))[0].detail["key"]

    def record(self, word):
        record.set_made_up(self.h, word, carried={"reach": [self.projects["one"]]})

    def env(self, kind="sitting"):
        env = kit.call(self.h, kind) if kind else dict(os.environ, PRINCIPAL_HOME=self.h)
        for k in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "PRINCIPAL_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID"):
            env.pop(k, None)
        env.update(CLAUDE_CONFIG_DIR=self.config, HOME=os.path.join(self.tmp, "account"), PRINCIPAL_BUSY_MS="4000")
        return env

    def tool(self, *args, project="one", kind="sitting", code=0):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "reach.py"), *args],
                              cwd=self.roots[project], capture_output=True, text=True, env=self.env(kind),
                              stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        return done

    def graph(self, project="one", option="--graph"):
        """The words that name the graph: none where the store keeps the readings and the graph is its own."""
        return [] if project == "one" and self.at_store else [option, GRAPH] if option else [GRAPH]

    def add(self, verdict="ordinary", by="a reader", reason="The plain word for a level.", at=T1, **kw):
        return self.tool("add", *self.graph(kw.get("project", "one")), "--key", self.key, "--verdict", verdict, "--by", by,
                         "--reason", reason, "--at", at, **kw)

    def file(self, project="one"):
        return os.path.join(self.dirs[project], readings.FILE)

    def row(self):
        c = core.open_store(self.h, "ro")
        try:
            return doc_rows.get(c, "reach", self.projects["one"])
        finally:
            c.close()

    def run_through(self):
        """What each command prints, the temporary directory aside."""
        handed = os.path.join(self.tmp, "handed.json")
        said = {}
        for name, args in (("unread", ("unread", *self.graph(option=None), "-o", handed)),
                           ("list-before", ("list", *self.graph())), ("prune", ("prune", *self.graph()))):
            said[name] = self.tool(*args).stdout
        said["add"] = self.add().stdout
        said["again"] = self.add("term", "another reader", "The defined sense.").stdout
        with open(handed) as fh:
            items = json.load(fh)
        for item in items:
            item.update(verdict="ordinary", reason="Read once more.")
        with open(handed, "w") as fh:
            json.dump(items, fh)
        said["take"] = self.tool("take", handed, *self.graph(), "--by", "a third", "--at", T1).stdout
        said["list"] = self.tool("list", *self.graph()).stdout
        return {k: v.replace(self.tmp, "TMP") for k, v in said.items()}

    def main(self, *args, kind="sitting"):
        """The tool's own `main`, in this process: its exit, stdout and stderr."""
        spec = importlib.util.spec_from_file_location("reach_tool", os.path.join(HERE, "reach.py"))
        mod = importlib.util.module_from_spec(spec)
        out, err, here = io.StringIO(), io.StringIO(), os.getcwd()
        os.chdir(self.roots["one"])
        try:
            with mock.patch.dict(os.environ, self.env(kind), clear=True), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                spec.loader.exec_module(mod)
                code = mod.main(list(args))
        finally:
            os.chdir(here)
        return code, out.getvalue(), err.getvalue()

    def between(self, times, after=0):
        """Another write of the row after each of `times` reads of it, those past the first `after`; the reads."""
        real, seen = doc_rows.read, []

        def read(kind, id, home=None):
            got = real(kind, id, home)
            seen.append(1)
            if after < len(seen) <= after + times:
                body = {"readings": [dict(AFAR, key="k-other-%d" % n) for n in range(len(seen))]}
                doc_rows.put(kit.actor("recorder", "s9"), kind, id, body, got[1] if got else None, home=self.h)
            return got
        patch = mock.patch.object(doc_rows, "read", read)
        patch.start()
        self.addCleanup(patch.stop)
        return seen


class FilesTest(Base):
    def test_the_old_output_and_file(self):
        self.record("files")
        with open(self.file(), "w") as fh:
            json.dump({"readings": [GONE, AFAR]}, fh)
        self.assertEqual(self.run_through(), SAID)
        with open(self.file()) as fh:
            self.assertEqual(fh.read(), FILE)
        self.assertIsNone(self.row())

    def test_a_home_with_no_store_and_a_file_named_anywhere(self):
        elsewhere = os.path.join(self.tmp, "named.json")
        env = dict(self.env(None), PRINCIPAL_HOME=os.path.join(self.tmp, "no-home"))
        with mock.patch.object(self, "env", lambda kind: env):
            self.tool(
                "add", "--graph", GRAPH, "--key", self.key, "--verdict", "ordinary", "--by", "a reader",
                "--reason", "Plain.", "--file", elsewhere)
        self.assertEqual(len(readings.load_file(elsewhere)), 1)


class StoreTest(Base):
    """The graph is the store's own, so none is named; what a sitting is not shown of it: tools/test_reach_store.py."""
    at_store = True

    def setUp(self):
        super().setUp()
        self.record("store")
        transfer.import_graph(GRAPH, actor=kit.IMPORTER, home=self.h)

    def test_the_same_output_and_no_file(self):
        """But for the reading of a tab the store does not hold, which a sitting is told of by number alone."""
        want = dict(SAID)
        for name in ("list-before", "list"):
            want[name] = "".join(line for line in SAID[name].splitlines(True) if "kettle" not in line) + \
                "1 more not shown\n"
        want["prune"] += "1 reading(s) not shown, left as they are\n"
        doc_rows.put(kit.actor("sitting"), "reach", self.projects["one"], {"readings": [GONE, AFAR]}, None, home=self.h)
        self.assertEqual(self.run_through(), want)
        self.assertEqual(self.row()[0], json.loads(FILE))
        self.assertEqual(os.listdir(self.dirs["one"]), [])

    def test_a_second_project_keeps_its_file(self):
        self.add()
        with open(self.file("two"), "w") as fh:
            json.dump({"readings": [AFAR]}, fh)
        before = self.row()
        listed = self.tool("list", project="two").stdout
        self.assertIn("kettle", listed)
        self.assertNotIn("grade", listed)
        self.add(project="two")
        self.assertEqual([r["key"] for r in readings.load_file(self.file("two"))], ["k-afar", self.key])
        self.assertEqual(self.row(), before)
        self.assertNotIn("kettle", self.tool("list").stdout)

    def test_the_file_left_behind_is_not_read(self):
        with open(self.file(), "w") as fh:
            json.dump({"readings": [AFAR]}, fh)
        self.assertNotIn("kettle", self.tool("list").stdout)

    def test_another_file_beside_it_is_refused(self):
        other = os.path.join(self.dirs["one"], "copy.json")
        with open(other, "w") as fh:
            json.dump({"readings": [AFAR]}, fh)
        done = self.tool("list", "--file", other, code=1)
        self.assertIn("copy.json is not its file", done.stderr)

    def test_a_file_of_no_project_is_a_fault(self):
        done = self.tool("list", "--file", os.path.join(self.tmp, "x.json"), code=2)
        self.assertTrue(done.stderr.startswith("RECORD-FAULT no-project"), done.stderr)
        self.assertEqual(done.stdout, "")

    def test_who_may_write(self):
        done = self.add(kind=None, code=1)
        self.assertIn("run it as `principal reach", done.stderr)
        self.add(kind="grader", code=1)
        self.assertIsNone(self.row())
        self.assertEqual(journal.lines(home=self.h), [])
        self.add(kind="recorder")
        self.assertEqual(len(self.row()[0]["readings"]), 1)

    def test_a_flip_while_the_lock_was_waited_for_writes_no_file(self):
        with mock.patch.dict(os.environ, self.env(), clear=True), \
                mock.patch.object(readings, "_kept_as", side_effect=[None, self.projects["one"]]):
            readings.add(self.file(), [AFAR])
        self.assertFalse(os.path.exists(self.file()))
        self.assertEqual(self.row()[0], {"readings": [AFAR]})

    def test_another_write_between_is_read_again(self):
        seen = self.between(2)
        code, out, err = self.main("add", "--key", self.key, "--verdict", "ordinary", "--by",
                                   "a reader", "--reason", "Plain.", "--at", T1)
        self.assertEqual((code, out, err), (0, SAID["add"], ""))
        self.assertEqual(len(seen), 3)
        self.assertEqual([r["key"] for r in self.row()[0]["readings"]], ["k-other-0", "k-other-1", self.key])
        self.assertEqual(journal.lines(home=self.h), [])

    def test_the_third_time_it_exits_3(self):
        seen = self.between(9)
        code, out, err = self.main("add", "--key", self.key, "--verdict", "ordinary", "--by",
                                   "a reader", "--reason", "Plain.", "--at", T1)
        self.assertEqual((code, out, len(seen)), (3, "", 3))
        open_ = journal.lines(home=self.h)
        self.assertEqual([r["state"] for r in open_], ["stale"])
        self.assertIn("(attempt %s)" % open_[0]["id"], err)
        self.assertNotIn(self.key, [r["key"] for r in self.row()[0]["readings"]])

    def test_nothing_left_to_prune_names_the_line_left_open(self):
        doc_rows.put(kit.actor("sitting"), "reach", self.projects["one"], {"readings": [GONE]}, None, home=self.h)
        self.between(1, after=1)                                 # the tool reads the list once before it prunes
        code, out, err = self.main("prune")
        self.assertEqual((code, out.splitlines()[0][:23]), (0, "0 reading(s) pruned fro"))
        self.assertIn("attempt %s," % journal.lines(home=self.h)[0]["id"], err)


if __name__ == "__main__":
    unittest.main()
