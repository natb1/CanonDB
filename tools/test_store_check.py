"""`principal check` (store/checkcmd.py): check.py's own exit and findings over a private export of the store that is
gone on every exit; what another kind than the principal is shown; and check.py's readings by the record. Made-up data
and temporary homes only."""

import contextlib
import copy
import glob
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest import mock

import store_testkit as kit
from hypo import model, readings, record, state
from store import checkcmd, cli, core, doc_rows, roles, transfer

HERE = os.path.dirname(os.path.abspath(__file__))
BEFORE = "82c7f19"                                       # the code before the switch
FIXTURES = sorted(p for p in glob.glob(os.path.join(HERE, "fixtures", "*.json"))
                  if os.path.basename(p).startswith(("valid", "invalid-")))
AI = "machine-side"                                      # a node of side ai, and words that stand on it alone
AI_WORDS = "zebras quietly fold umbrellas beside harbours"
TERMINAL = kit.actor("principal")


def before(test):
    """tools/ as it was before the switch, or the test is skipped."""
    got = subprocess.run(["git", "-C", os.path.dirname(HERE), "archive", BEFORE + ":tools"], capture_output=True)
    if got.returncode:
        test.skipTest("the code before the change is not in this checkout's history")
    old = tempfile.mkdtemp(prefix="check-before-")
    test.addCleanup(shutil.rmtree, old, True)
    with tarfile.open(fileobj=io.BytesIO(got.stdout)) as tar:
        tar.extractall(old, filter="data")
    return old


RUNS = """
import contextlib, io, json, sys
sys.path.insert(0, sys.argv[1])
import check
out = []
for words in json.load(sys.stdin):
    said, errs = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(errs):
        code = check.main(words)
    out.append([said.getvalue(), errs.getvalue(), code])
print(json.dumps(out))
"""


def runs(tools, calls):
    """[stdout, stderr, exit] of the check.py of `tools` for each list of words, in one process of its own."""
    done = subprocess.run([sys.executable, "-B", "-c", RUNS, tools], input=json.dumps(calls), capture_output=True,
                          text=True, timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def here(*args):
    """check.py as it is now, in this process: (what it printed, its exit)."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        code = checkcmd._tool().main(list(args))
    return said.getvalue(), code


class Base(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.home = kit.home(self)
        self.tmp = tempfile.mkdtemp(prefix="check-kit-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.graph = os.path.join(self.tmp, "graph.json")

    def load(self, G, home=None):
        """The graph into the store, its node AI, where it has one, on side ai."""
        with open(self.graph, "w", encoding="utf-8") as fh:
            json.dump(G, fh)
        root = os.path.join(self.tmp, "root.json")
        with open(root, "w", encoding="utf-8") as fh:
            json.dump([{"node": AI, "tab": None}], fh)
        transfer.import_graph(self.graph, ai_root=root, actor=kit.IMPORTER, home=home or self.home)

    def fixture(self, name="valid"):
        with open(os.path.join(HERE, "fixtures", name + ".json"), encoding="utf-8") as fh:
            return json.load(fh)

    def two_sided(self):
        """valid.json, with a faulty node of the machine's side and faults of the user's: one that names the machine's
        node, one that does not."""
        G = self.fixture()
        q = copy.deepcopy(G["questions"][1])
        q.update(id=AI, question="what do " + AI_WORDS, state="no state", tab="tab-of-the-machine")
        q["theses"][0].update(title=AI_WORDS, text=AI_WORDS)
        for key in ("terms", "mentions", "traditions", "applications"):
            q["theses"][0][key] = []
        G["questions"].append(q)
        G["questions"][2]["kind"] = "no such kind"
        G["questions"][0]["theses"][0]["terms"].append({"to": AI, "anchors": ["no such anchor"], "title": AI})
        self.load(G)

    def left(self):
        top = os.path.join(self.home, "switch")
        return os.listdir(top) if os.path.isdir(top) else []


class SameTest(Base):
    def test_check_py_prints_as_before_the_change(self):
        old = before(self)
        saved, reach = os.path.join(self.tmp, "earlier.json"), os.path.join(HERE, "fixtures", "invalid-reach.json")
        with open(saved, "w") as fh:
            fh.write(runs(HERE, [[reach, "--json", "--no-readings"]])[0][0])
        calls = [[path] + more for path in FIXTURES + [reach + ".not-there"]
                 for more in ([], ["--json"], ["--since", saved], ["--since", saved, "--json"])]
        self.assertGreater(len(calls), 200)
        for words, was, now in zip(calls, runs(old, calls), runs(HERE, calls)):
            self.assertEqual(now, was, words)

    def test_exit_and_findings_are_check_py_s_on_the_same_graph(self):
        n, exits = 0, set()
        for i, path in enumerate(FIXTURES):
            home = os.path.join(self.tmp, "h%d" % i)
            shutil.copytree(self.home, home, symlinks=True)       # the empty store as it was made
            with open(path, encoding="utf-8") as fh:
                G = json.load(fh)
            try:
                self.load(G, home)
            except roles.Refused:                        # what no store can hold: an id twice, an edge to nothing
                continue
            n += 1
            for more in ([], ["--json"]):
                want, code = here(self.graph, "--no-readings", *more)
                got = checkcmd.check(TERMINAL, ["--no-readings"] + more, home=home)
                self.assertEqual((got["text"], got["exit"], got["ok"]),
                                 (want, code, code == 0), os.path.basename(path))
                exits.add(got["exit"])
                if more:
                    d = json.loads(want)
                    self.assertEqual((got["errors"], got["warnings"]), (d["errors"], d["warnings"]))
        self.assertGreater(n, 40)
        self.assertEqual(exits, {0, 1})

    def test_it_runs_at_files_too(self):
        self.load(self.fixture())
        record.set_made_up(self.home, "files")
        self.assertNotIn("of", checkcmd.check(TERMINAL, ["--list"]))
        for who in (kit.actor("sitting"), TERMINAL):
            got = checkcmd.check(who, ["--no-readings"])
            self.assertEqual((got["exit"], got["of"]), (0, "the store, which is behind the notebook"))
        with mock.patch.object(record, "at_store", return_value=True):
            for who in (kit.actor("sitting"), TERMINAL):
                self.assertNotIn("of", checkcmd.check(who, ["--no-readings"]))

    def test_a_helper_at_files_checks_its_views(self):
        """By the kind `checker`, or by any call of a helper; at the store both check it."""
        self.load(self.fixture())
        helper = roles.Actor(kind="sitting", session="s1", agent_id="a1")
        self.assertEqual(checkcmd.check(kit.actor("checker"), ["--no-readings"])["exit"], 0)
        self.assertEqual(checkcmd.check(helper, ["--no-readings"])["exit"], 0)
        record.set_made_up(self.home, "files")
        for who in (kit.actor("checker"), helper):
            for words in ([], ["--list"]):
                with self.assertRaises(roles.Refused) as cm:
                    checkcmd.check(who, words)
                self.assertEqual(str(cm.exception),
                                 "record-files: the store is behind; check the views you were handed")
        core.merge_state({"record": "store"}, self.home)                    # the two places differ
        self.assertEqual(checkcmd.check(kit.actor("sitting"), ["--no-readings"])["exit"], 0)
        with self.assertRaises(record.RecordFault):
            checkcmd.check(helper, ["--no-readings"])

    def test_options(self):
        self.load(self.fixture())
        got = checkcmd.check(TERMINAL, ["--list"])
        self.assertEqual((got["exit"], got["errors"]), (0, None))
        self.assertIn("acyclic", got["text"])
        self.assertEqual(checkcmd.check(TERMINAL, ["--only", "acyclic", "--scope", "canon"])["exit"], 0)

    def test_by_the_command_line(self):
        self.load(self.fixture())
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "store", "cli.py"), "check", "--no-readings"],
                              env=kit.call(self.home, "sitting"), cwd=self.tmp, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        got = json.loads(done.stdout)
        self.assertEqual((got["ok"], got["exit"], got["errors"]), (True, 0, 0))
        self.assertEqual(self.left(), [])

    def test_the_command_s_exit_is_check_py_s(self):
        """Exit 1 with an error, 0 without, for the terminal and for a kind; the JSON is printed once either way."""
        for G, code in ((self.fixture(), 0), (self.fixture("invalid-reach"), 1)):
            home = os.path.join(self.tmp, "exit%d" % code)
            shutil.copytree(self.home, home, symlinks=True)
            self.load(G, home)
            for who in (TERMINAL, kit.actor("sitting")):
                said = io.StringIO()
                with mock.patch.dict(os.environ, PRINCIPAL_HOME=home), mock.patch.object(cli, "actor", lambda: who), \
                        contextlib.redirect_stdout(said):
                    got = cli.main(["check", "--no-readings"])
                d = json.loads(said.getvalue())
                self.assertEqual((got, d["exit"], d["ok"], bool(d["errors"])), (code, code, not code, bool(code)))


SLOW = """
import os, sys, time
sys.path.insert(0, %r)
from store import checkcmd, roles
real = checkcmd._run
def slow(*a):
    print("up", flush=True)
    for _ in range(600):                 # a signal just before one long sleep would wait for its end
        time.sleep(0.1)
    return real(*a)
checkcmd._run = slow
if %r:
    rm = checkcmd.shutil.rmtree
    def held(d):
        print("closing", flush=True); time.sleep(1); rm(d)
    checkcmd.shutil.rmtree = held
    checkcmd._run = real
checkcmd.check(roles.Actor(kind="principal", session="terminal", terminal=True), ["--no-readings"])
print("ended", flush=True)
"""


class GoneTest(Base):
    def setUp(self):
        super().setUp()
        self.load(self.fixture())

    def child(self, closing=False, **env):
        p = subprocess.Popen([sys.executable, "-B", "-c", SLOW % (HERE, closing)], stdout=subprocess.PIPE,
                             env=dict(os.environ, **env), cwd=self.tmp, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def killed(self):
        """A run killed with its export made; the name it left."""
        p = self.child(PRINCIPAL_FAULT="check-export")
        self.assertEqual(p.wait(60), -signal.SIGKILL)
        self.assertEqual(self.left(), ["check-%d" % p.pid])
        return self.left()[0]

    def test_private_while_it_stands_and_gone_after(self):
        seen = {}
        real = checkcmd._run

        def look(tool, words, view):
            seen["file"] = os.stat(words[0]).st_mode & 0o777
            seen["dir"] = os.stat(os.path.dirname(words[0])).st_mode & 0o777
            return real(tool, words, view)
        with mock.patch.object(checkcmd, "_run", look):
            checkcmd.check(TERMINAL)
        self.assertEqual(seen, {"file": 0o600, "dir": 0o700})
        self.assertEqual(self.left(), [])

    def test_gone_after_an_error_and_a_refusal(self):
        with mock.patch.object(checkcmd, "_run", side_effect=OSError("made up")):
            self.assertRaises(OSError, checkcmd.check, TERMINAL)
        self.assertEqual(self.left(), [])
        real = transfer.write_private

        def full(out, obj):                                      # the file written, then a fault
            real(out, obj)
            raise OSError("made up")
        with mock.patch.object(transfer, "write_private", full):
            self.assertRaises(OSError, checkcmd.check, TERMINAL)
        self.assertEqual(self.left(), [])
        for words in (["another.json"], ["--no-such"], ["--only", "no-such-check"]):
            with self.assertRaisesRegex(roles.Refused, "usage: "):
                checkcmd.check(TERMINAL, words)
            self.assertEqual(self.left(), [])
        with self.assertRaisesRegex(roles.Refused, "may not run check"):
            checkcmd.check(kit.actor("recorder"))
        self.assertEqual(self.left(), [])

    def test_filled_by_the_caller(self):
        """`_export(home, write)`: its own words in the same private place, gone after a return and a raise."""
        def write(path):
            os.umask(0o022)
            with open(path, "w") as fh:
                fh.write("made up")
            with open(os.path.join(os.path.dirname(path), "beside.json"), "w") as fh:
                fh.write("[]")
        self.addCleanup(os.umask, os.umask(0o077))
        with mock.patch.object(transfer, "export_graph", side_effect=AssertionError("the whole export")):
            with checkcmd._export(None, write) as path:
                with open(path) as fh:
                    self.assertEqual(fh.read(), "made up")
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
                self.assertEqual(os.stat(os.path.dirname(path)).st_mode & 0o777, 0o700)
                self.assertEqual(self.left(), ["check-%d" % os.getpid()])
            self.assertEqual(self.left(), [])
            with self.assertRaises(OSError):
                with checkcmd._export(None, write):
                    raise OSError("made up")
            self.assertEqual(self.left(), [])

            def bad(path):
                write(path)
                raise ValueError("made up")
            with self.assertRaises(ValueError):
                with checkcmd._export(None, bad):
                    self.fail("not filled")
            self.assertEqual(self.left(), [])

    def test_gone_after_a_signal(self):
        for s in (signal.SIGTERM, signal.SIGHUP):
            p = self.child()
            self.assertEqual(p.stdout.readline(), "up\n")
            self.assertEqual(self.left(), ["check-%d" % p.pid])
            p.send_signal(s)
            self.assertEqual(p.wait(60), 128 + s)
            self.assertEqual(self.left(), [])

    def test_a_signal_during_the_removal_waits_for_it(self):
        p = self.child(closing=True)
        self.assertEqual(p.stdout.readline(), "closing\n")
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(60), 128 + signal.SIGTERM)
        self.assertEqual(self.left(), [])

    def test_the_handlers_are_put_back(self):
        was = [signal.getsignal(s) for s in checkcmd.STOPS]
        checkcmd.check(TERMINAL)
        self.assertEqual([signal.getsignal(s) for s in checkcmd.STOPS], was)

    def test_the_next_run_removes_what_a_killed_one_left(self):
        self.killed()
        self.assertEqual(checkcmd.check(TERMINAL)["exit"], 0)
        self.assertEqual(self.left(), [])

    def test_the_sweep_takes_nothing_else(self):
        dead = self.killed()
        top = os.path.join(self.home, "switch")
        live = self.child()
        self.assertEqual(live.stdout.readline(), "up\n")             # it has swept the dead one's
        self.assertNotIn(dead, self.left())
        os.mkdir(os.path.join(top, dead))
        os.mkdir(os.path.join(top, dead + "-not"))
        os.symlink(self.tmp, os.path.join(top, "check-0000001"))
        with open(os.path.join(top, "line-open.json"), "w") as fh:
            fh.write("{}")
        old = time.time() - 3600
        os.utime(os.path.join(top, "check-%d" % live.pid), (old, old))   # held: no age makes it a leftover
        self.assertEqual(checkcmd.sweep(top), 1)
        self.assertEqual(sorted(self.left()), sorted([dead + "-not", "check-0000001", "line-open.json",
                                                      "check-%d" % live.pid]))
        self.assertTrue(os.path.exists(self.graph))

    def test_a_leftover_whose_pid_is_in_use_again(self):
        top = os.path.join(self.home, "switch")
        path = os.path.join(top, "check-%d" % os.getppid())
        os.makedirs(path)
        self.assertEqual(checkcmd.sweep(top), 0)                     # just made: its run may be about to hold it
        old = time.time() - 3600
        os.utime(path, (old, old))
        self.assertEqual(checkcmd.sweep(top), 1)


class SideTest(Base):
    def setUp(self):
        super().setUp()
        self.two_sided()

    def test_another_kind_sees_no_id_or_word_of_side_ai(self):
        every = checkcmd.check(TERMINAL, ["--no-readings"])
        self.assertIn(AI, every["text"])
        self.assertNotIn("side_ai", every)
        for kind in ("sitting", "checker"):
            for more in ([], ["--json"]):
                got = checkcmd.check(kit.actor(kind), ["--no-readings"] + more)
                for word in (AI, "umbrellas", "tab-of-the-machine"):
                    self.assertNotIn(word, json.dumps(got))
                self.assertIn("no such kind", got["text"])           # the user's own fault is shown
                self.assertGreaterEqual(got["side_ai"]["errors"], 2)
                self.assertEqual([got[k] for k in ("exit", "errors", "warnings")],
                                 [every[k] for k in ("exit", "errors", "warnings")])

    def test_a_record_that_says_principal_is_not_the_terminal(self):
        a = roles.Actor(kind="principal", session="s1", terminal=False)
        self.assertNotIn(AI, checkcmd.check(a, ["--no-readings"])["text"])

    def test_what_came_and_went_is_held_to_the_same(self):
        earlier = os.path.join(self.tmp, "earlier.json")
        gone = [{"check": "x", "severity": "ERROR", "question": q, "message": m} for q, m in
                ((AI, "one"), ("canon", "names %s here" % AI), ("no-node", "two"), ("canon", "a plain one"))]
        with open(earlier, "w") as fh:
            json.dump({"findings": gone}, fh)
        for more in ([], ["--json"]):
            words = ["--no-readings", "--since", earlier] + more
            self.assertIn(AI, checkcmd.check(TERMINAL, words)["text"])
            got = checkcmd.check(kit.actor("sitting"), words)
            self.assertNotIn(AI, got["text"])
            self.assertNotIn("no-node", got["text"])
            self.assertIn("a plain one", got["text"])

    def test_a_scope_s_and_an_unread_tab_s_names(self):
        view = checkcmd._tool().View(lambda f: True, lambda n: n != AI)
        self.assertEqual(view.listed(["canon", AI]), "canon, 1 not named")
        got = checkcmd.check(kit.actor("sitting"), ["--no-readings", "--scope", "canon", AI])
        self.assertNotIn(AI, got["text"])


class Kept(Base):
    """valid.json with a sound node of the machine's side, and rows put beside it."""
    def setUp(self):
        super().setUp()
        G = self.fixture()
        q = copy.deepcopy(G["questions"][3])                     # a sound node of the machine's side, raised by none
        q.update(id=AI, tab="tab-of-the-machine", kind="root", question="what do " + AI_WORDS, theses=[], project="apart")
        G["questions"].append(q)
        self.load(G)
        self.was = self.check()

    def check(self, who=TERMINAL, *more):
        return checkcmd.check(who, ["--no-readings", *more])

    def put(self, *rows):
        def apply(t):
            for table, key, vals in rows:
                key = {k: t.node(core.DEFAULT_OWNER, v)["rid"] if k in ("node", "src", "dst") else v for k, v in key.items()}
                t.put(table, key, {**vals, **({"seq": t.seq} if table == "node" else {})})
        kit._attempt(self.home, "import", repr(rows), apply)

    def withdraw(self, nid="late-one", side="user"):
        self.put(("node", {"owner": core.DEFAULT_OWNER, "id": nid},
                  {"side": side, "state": "withdrawn", "question": "what was asked too soon"}))

    def raised(self, src, dst="late-one", kind="term", thesis=0):
        self.put(("edge", {"src": src, "thesis": thesis, "kind": kind, "dst": dst, "relation": ""},
                  {"title": "words of the clause", "ord": 9}))

    def found(self, got, check="withdrawn-raised"):
        return [f["question"] for f in json.loads(got["text"])["findings"] if f["check"] == check]


class WithdrawnTest(Kept):
    """A withdrawn node is left out, and a live one that still leads to it is an error of its own."""
    LINE = "withdrawn nodes left out of the check: 1"

    def test_with_its_term_off_it_adds_no_error(self):
        self.assertNotIn("withdrawn", self.was["text"])
        self.withdraw()
        got = self.check()
        self.assertEqual([got[k] for k in ("errors", "warnings", "exit")], [self.was[k] for k in ("errors", "warnings", "exit")])
        self.assertEqual(got["text"], self.was["text"] + self.LINE + "\n")
        self.assertEqual(json.loads(self.check(TERMINAL, "--json")["text"])["withdrawn_left_out"], 1)
        self.assertNotIn("withdrawn_left_out", json.dumps(self.was))
        out = os.path.join(self.tmp, "whole.json")
        transfer.export_graph(out)                               # `principal export` keeps it
        self.assertIn("late-one", [q["id"] for q in json.load(open_(self, out))["questions"]])

    def test_an_edge_left_on_is_one_error(self):
        self.withdraw()
        for kind in ("term", "mention"):
            self.raised("canon", kind=kind)
            got = self.check()
            self.assertEqual((got["errors"], got["exit"]), (self.was["errors"] + 1, 1))
            line, = [x for x in got["text"].splitlines() if "withdrawn-raised" in x]
            self.assertIn("ERROR withdrawn-raised", line)
            self.assertIn(" canon ", line)
            self.assertNotRegex(line, "late-one|asked too soon|words of the clause")
        self.assertEqual(self.found(self.check(kit.actor("sitting"), "--json")), ["canon"])

    def test_a_definition_that_points_there(self):
        self.withdraw()
        for i, d in enumerate(({"word": "w", "body": "b", "question": "late-one"}, {"word": "v", "tradition": {"to": "late-one"}})):
            self.put(("item", {"node": "party", "kind": "definition", "ord": 90}, {"body": json.dumps(d)}))
            got = self.check(TERMINAL, "--json")
            self.assertEqual((self.found(got), got["exit"]), (["party"], 1), d)

    def test_a_withdrawn_node_that_leads_to_one_is_no_error(self):
        self.withdraw()
        self.withdraw("late-two")
        self.raised("late-two")
        self.assertEqual(self.check()["errors"], self.was["errors"])

    def test_since_an_earlier_check_it_stood(self):
        self.withdraw()
        self.raised("canon")
        path = os.path.join(self.tmp, "earlier.json")
        with open(path, "w") as fh:
            fh.write(self.check(TERMINAL, "--json")["text"])
        got = self.check(TERMINAL, "--since", path)
        self.assertEqual(got["exit"], 0)
        self.assertRegex(got["text"], "stood ERROR withdrawn-raised")
        self.raised("party")
        self.assertEqual(self.check(TERMINAL, "--since", path)["exit"], 1)

    def test_on_the_ai_side_a_number_to_all_but_the_terminal(self):
        self.put(("thesis", {"node": AI, "ord": 0}, {"title": "a", "text": "b", "state": "held", "assent": "none"}))
        self.withdraw("gone-of-theirs", "ai")
        before = self.check(kit.actor("sitting"))["side_ai"]["errors"]
        self.raised(AI, "gone-of-theirs")
        self.assertIn(AI, self.found(self.check(TERMINAL, "--json")))
        for more in ((), ("--json",)):
            got = self.check(kit.actor("sitting"), *more)
            self.assertNotRegex(json.dumps(got), AI + "|gone-of-theirs|umbrellas|withdrawn-raised")
            self.assertEqual((got["side_ai"]["errors"], got["exit"]), (before + 1, 1))


class ShapeTest(Kept):
    """A question the reader cannot read is one error, and every other is still checked."""

    def test_two_it_cannot_read(self):
        for nid, side in (("broken-one", "user"), ("broken-theirs", "ai")):
            self.put(("node", {"owner": core.DEFAULT_OWNER, "id": nid}, {"side": side, "question": "what " + nid}))
            self.raised("canon", nid)
        self.put(("node", {"owner": core.DEFAULT_OWNER, "id": "party"}, {"kind": "no such kind"}),      # a fault elsewhere
                 ("item", {"node": "attenuation", "kind": "definition", "ord": 90},
                  {"body": json.dumps({"word": "w", "body": "b", "question": "broken-one"})}))
        got = self.check(TERMINAL, "--json")
        d = json.loads(got["text"])
        self.assertEqual(self.found(got, "shape"), ["broken-one", "broken-theirs"])
        self.assertEqual(d["questions"], 6)
        self.assertTrue([f for f in d["findings"] if f["question"] == "party" and "no such kind" in f["message"]])
        self.assertEqual((d["errors"], got["errors"], got["exit"]),
                         (len([f for f in d["findings"] if f["severity"] == "ERROR"]),) * 2 + (1,))
        self.assertNotIn("withdrawn-raised", got["text"])        # an edge dropped so is no such error
        self.assertEqual(len([f for f in d["findings"] if "broken-" in json.dumps(f)]), 2)         # nor a dangling one
        for more in ((), ("--json",)):
            got = self.check(kit.actor("sitting"), *more)
            self.assertNotIn("broken-theirs", json.dumps(got))
            self.assertIn("broken-one", got["text"])
            self.assertGreaterEqual(got["side_ai"]["errors"], 1)
            self.assertEqual(got["errors"], d["errors"])

    def test_an_edge_with_no_title_leaves_its_own_question_out_alone(self):
        self.put(("edge", {"src": "canon", "thesis": 0, "kind": "term", "dst": "party", "relation": ""}, {"ord": 9}))
        got = self.check(TERMINAL, "--json")
        self.assertEqual((self.found(got, "shape"), json.loads(got["text"])["questions"]), (["canon"], 5))
        line, = [x for x in self.check()["text"].splitlines() if " shape " in x]
        self.assertIn("missing 'title'", line)
        self.assertNotIn("questions[", line)

    def test_a_problem_of_no_question_is_the_tools(self):
        got = self.check(TERMINAL)
        self.put(("doc", {"owner": core.DEFAULT_OWNER, "kind": "graph", "id": "top"}, {"body": json.dumps({"artifact": 3})}))
        got = self.check(TERMINAL, "--json")
        self.assertEqual((self.found(got, "shape"), got["exit"]), ([None], 1))

    def test_a_top_row_that_is_no_object_is_one_error(self):
        """The row of the graph's other top-level keys: any body can stand in it, and the rest is checked all the same."""
        whole = self.check(TERMINAL, "--json")
        for body in ("[1,2]", "not json", "null", "3", '"%s"' % AI_WORDS, "[" * 100000,
                     '{"title": "\\ud800"}'):              # an object, and no file can hold it
            self.put(("doc", {"owner": core.DEFAULT_OWNER, "kind": "graph", "id": "top"}, {"body": body}))
            with self.subTest(body[:20]):
                got = self.check(TERMINAL, "--json")
                self.assertEqual((self.found(got, "shape"), got["exit"]), ([None], 1))
                self.assertEqual(json.loads(got["text"])["questions"], json.loads(whole["text"])["questions"])
                line, = [x for x in self.check()["text"].splitlines() if " shape " in x]
                self.assertRegex(line, "ERROR shape .*doc graph/top.* is not a JSON object")
                got = self.check(kit.actor("sitting"))           # said to every kind that may check, and no word of the row's
                self.assertIn("doc graph/top", got["text"])
                self.assertNotIn("umbrellas", json.dumps(got))
                with self.assertRaisesRegex(roles.Refused, "^shape: doc graph/top.* nothing exported"):
                    with checkcmd._export(None):
                        self.fail("exported")
                self.assertEqual(self.left(), [])
        with contextlib.closing(core.open_store(self.home, "ro")) as c:  # the row itself is as it was written
            self.assertEqual(c.execute("SELECT body FROM doc WHERE kind = 'graph' AND id = 'top'").fetchone(), (body,))
        self.put(("doc", {"owner": core.DEFAULT_OWNER, "kind": "graph", "id": "top"}, {"body": "{}"}))
        self.assertEqual(self.found(self.check(TERMINAL, "--json"), "shape"), [])

    def test_a_left_out_node_of_the_ai_side_is_still_known_as_theirs(self):
        G = {"questions": [{"id": "mine", "question": "a b c d e f"}]}
        theirs = {"id": AI, "tab": "t.zz9", "question": AI_WORDS}
        s = checkcmd.Shown(G, {"mine": "user", AI: "ai"}, {"questions": G["questions"] + [theirs]})
        for m, seen in (("plain", True), ("leads to ?tab=t.zz9#b", False), ("quotes " + AI_WORDS, False)):
            self.assertEqual(s.finding({"check": "c", "question": "mine", "message": m}), seen, m)


def open_(test, path):
    fh = open(path, encoding="utf-8")
    test.addCleanup(fh.close)
    return fh


class ShownTest(unittest.TestCase):
    def shown(self, **top):
        G = {"questions": [{"id": "mine", "project": "p", "question": "a b c d e f"},
                           {"id": AI, "tab": "t.zz9", "project": "q", "question": AI_WORDS + " a b c d e f"}], **top}
        return checkcmd.Shown(G, {"mine": "user", AI: "ai"})

    def test_each_way_a_finding_names_the_side(self):
        s = self.shown(unread=[{"name": "unread-one", "tab": "t.yy8"}])

        def sees(q, m, **more):
            return s.finding(dict({"check": "c", "question": q, "message": m}, **more))
        self.assertTrue(sees("mine", "plain"))
        self.assertTrue(sees(None, "plain"))
        self.assertTrue(sees("mine", "quotes a b c d e f"))          # words the user's side has too are the user's
        self.assertTrue(sees("mine", AI + "-not"))
        self.assertTrue(sees(None, "questions[0].kind: bad"))
        self.assertFalse(sees(AI, "plain"))
        self.assertFalse(sees("unknown", "plain"))
        self.assertFalse(sees("mine", "names '%s'" % AI))
        self.assertFalse(sees(None, "in project q"))
        self.assertFalse(sees("mine", "leads to ?tab=t.zz9#b"))
        self.assertFalse(sees("mine", "waits on unread-one"))
        self.assertFalse(sees("mine", "quotes " + AI_WORDS))
        self.assertFalse(sees("mine", "plain", senses=[{"tab": AI, "text": "x"}]))
        self.assertFalse(sees(None, "questions[1].kind: bad"))
        self.assertFalse(s.name(AI) or s.name("unread-one"))


class ReadingsTest(Base):
    """check.py reads `$STATE`'s readings where the record keeps them, and a file named as the file it is."""

    def setUp(self):
        super().setUp()
        self.tool = checkcmd._tool()
        self.own = os.path.join(self.tmp, "reach-readings.json")
        self.write(self.own, "in-the-file")

    def write(self, path, key):
        with open(path, "w") as fh:
            json.dump({"readings": [{"key": key}]}, fh)

    def load_with(self, path=None, kept=False, stored=()):
        real = self.tool.readings.load
        with mock.patch.object(self.tool, "readings_path", lambda: self.own), \
                mock.patch.object(self.tool.readings, "kept", lambda p: kept, create=True), \
                mock.patch.object(self.tool.readings, "load", (lambda p: list(stored)) if kept else real):
            return self.tool.load_readings(path)

    def test_by_the_record(self):
        self.assertEqual(self.load_with(), ({"in-the-file": {"key": "in-the-file"}}, self.own))
        row = {"key": "in-the-store"}
        for path in (None, self.own):
            self.assertEqual(self.load_with(path, True, [row]), ({"in-the-store": row}, self.own))
        os.remove(self.own)
        self.assertEqual(self.load_with(None, True, [row]), ({"in-the-store": row}, self.own))
        self.assertEqual(self.load_with(None, True), ({}, ""))
        self.assertEqual(self.load_with(), ({}, ""))

    def test_a_file_named_is_that_file(self):
        other = os.path.join(self.tmp, "other.json")
        self.write(other, "named")
        self.assertEqual(self.load_with(other, True, [{"key": "in-the-store"}]), ({"named": {"key": "named"}}, other))
        self.assertRaises(ValueError, self.load_with, os.path.join(self.tmp, "none.json"))

    def test_a_record_not_to_be_told(self):
        self.load(self.fixture())
        fault = record.RecordFault("differs", "made up")
        with mock.patch.object(self.tool, "load_readings", side_effect=fault):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(self.tool.main([self.graph]), 2)
            self.assertIn("RECORD-FAULT differs", err.getvalue())
            with mock.patch.object(checkcmd, "_tool", lambda: self.tool):
                self.assertRaises(record.RecordFault, checkcmd.check, TERMINAL)   # cli.py says it, exit 2
        self.assertEqual(self.left(), [])


class ReadingsRowTest(Base):
    """The readings of a project the store keeps, with no file of them anywhere."""

    def setUp(self):
        super().setUp()
        self.root, self.dir = os.path.join(self.tmp, "project"), os.path.join(self.tmp, "state")
        os.makedirs(os.path.join(self.root, ".principal"))
        os.makedirs(self.dir)
        with open(os.path.join(self.root, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "made-up"}, fh)
        key = state.project_key(self.root)
        core.merge_state({"projects": {key: self.dir}, "sittings": {}}, self.home)
        record.set_made_up(self.home, "store", carried={"reach": [key]})
        self.load(self.fixture("invalid-reach"))
        use = readings.uses(model.load(self.graph))[0]
        self.row = readings.entry(use, "ordinary", "a reader", "The plain word.", "2030-01-02T03:04:05Z")
        doc_rows.put(kit.actor("sitting"), "reach", doc_rows.FIXED_ID["reach"],
                     {"readings": [self.row]}, None, home=self.home)
        self.assertEqual(os.listdir(self.dir), [])

    def run_in(self, *words):
        env = dict(kit.call(self.home, "sitting"), PRINCIPAL_CONFIG_DIR=self.home)
        for k in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT"):
            env.pop(k, None)
        return subprocess.run([sys.executable, "-B", *words], cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60)

    def test_the_row_is_applied_with_no_file(self):
        done = self.run_in(os.path.join(HERE, "check.py"), self.graph, "--json")
        self.assertEqual(json.loads(done.stdout)["read_as_ordinary"], 1, done.stderr)
        done = self.run_in(os.path.join(HERE, "store", "cli.py"), "check", "--json")
        self.assertEqual(json.loads(json.loads(done.stdout)["text"])["read_as_ordinary"], 1, done.stderr)

    def test_a_fault_is_said_with_no_traceback(self):
        core.merge_state({"record": "files"}, self.home)          # the store says otherwise
        for words in ([os.path.join(HERE, "check.py"), self.graph],
                      [os.path.join(HERE, "store", "cli.py"), "check"]):
            done = self.run_in(*words)
            self.assertEqual(done.returncode, 2, done.stdout)
            self.assertIn("RECORD-FAULT differs", done.stderr)
            self.assertNotIn("Traceback", done.stderr)
            self.assertEqual(len(done.stderr.splitlines()), 1)
        self.assertEqual(self.left(), [])


if __name__ == "__main__":
    unittest.main()
