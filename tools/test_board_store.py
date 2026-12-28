"""The board by the flag (`hypo.board.kept`): the file as it was, or rows of the store under the project's key.
Made-up jobs, temporary homes; the tool runs as a process of its own, its clock fixed."""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

import store_testkit as kit
from hypo import board, combined, record
from store import board_rows, core, journal, roles
from test_board import META, TOK, content, given, job

HERE = os.path.dirname(os.path.abspath(__file__))
BEFORE = "82c7f19"                       # the last commit before the board chose by the flag
PRE = "import sys; sys.path.insert(0, %r); import board; board.clock = lambda: %r; "
MAIN = "sys.exit(board.main(sys.argv[1:]))"
#: many steps in one process, given as JSON on its command line: each step's stdout, stderr and exit
STEPS = """
import contextlib, io, json
said = []
for n, args in enumerate(json.loads(sys.argv[1])):
    board.clock = lambda: "2030-01-02T03:%02d:00Z" % (10 + n)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = board.main(args)
    said.append([args[0], out.getvalue(), err.getvalue(), code])
print(json.dumps(said))
"""
A, B = job(row="r1", kind="check"), job(row="r2", kind="check", waits_on=["s1-b1-r1-check"])
WORDS = ("PRINCIPAL_HOME", "PRINCIPAL_CALL", "PRINCIPAL_CONFIG_DIR", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT",
         "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID")


class Place:
    """A home with two projects, p and q, each with a `$STATE`; its record `files` or `store`."""

    def __init__(self, test, at, carried=None):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="board-store-"))
        test.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home", ".claude", "principal")
        self.keys, self.cwd, self.path = {}, {}, {}
        for name in "pq":
            self.keys[name] = "notebook:made-up-%s#" % name
            self.cwd[name] = os.path.join(self.tmp, name)
            os.makedirs(os.path.join(self.cwd[name], ".principal"))
            with open(os.path.join(self.cwd[name], ".principal", "notebook.json"), "w") as fh:
                json.dump({"artifact": "made-up-" + name}, fh)
            state = os.path.join(self.tmp, "state-" + name)
            os.makedirs(state, mode=0o700)
            self.path[name] = os.path.join(state, board.FILE)
        self.env = {k: v for k, v in os.environ.items() if k not in WORDS}
        self.env.update(HOME=os.path.join(self.tmp, "home"), PRINCIPAL_HOME=self.home)
        core.init(self.home)
        core.merge_state({"projects": {self.keys[n]: os.path.dirname(self.path[n]) for n in "pq"},
                          "sittings": {}}, self.home)
        os.chmod(os.path.join(self.home, "state.json"), 0o600)
        record.set_made_up(self.home, at, carried)
        self.jobs = self.file("jobs.json", [given(A), given(B)])
        self.result = self.file("result.json", {"helper": "h1"})

    def file(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as fh:
            json.dump(data, fh)
        return path

    def called(self, kind="sitting"):
        """The env of a call of `kind`, as `principal board` has it."""
        cid = journal.record_call({"session": "s1", "kind": kind, "agent_id": None, "tool_use_id": "t",
                                   "agent_type": None, "command": "principal"}, home=self.home)
        return dict(self.env, PRINCIPAL_CALL=cid)

    def run(self, *args, project="p", at="2030-01-02T03:10:00Z", tools=HERE, env=None, pre="", main=MAIN):
        return subprocess.run([sys.executable, "-B", "-c", PRE % (tools, at) + pre + main] + list(args),
                              cwd=self.cwd[project], env=self.called() if env is None else env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)

    def left(self, name="p"):
        return sorted(os.listdir(os.path.dirname(self.path[name])))

    def steps(self, tools=HERE):
        """One made-up run; each step's (stdout, stderr, exit), its temporary directory left out."""
        a, b = A["id"], B["id"]
        steps = [
                ("status",), ("init", "--notebook", META["notebook"]), ("add", "--jobs", self.jobs),
                ("add", "--jobs", self.jobs), ("next",), ("claim", a, "--by", "s1"), ("claim", a, "--by", "s1"),
                ("done", a, "--by", "s1", "--result", self.result), ("next", "--json"), ("claim", b, "--by", "s1"),
                ("fail", b, "--by", "s1", "--reason", "error"), ("status",), ("retry", b), ("retry", b),
                ("reconcile", "--by", "s1"), ("claim", b, "--by", "s1", "--if-rev", "3"), ("repair",),
                ("status",), ("status", "--json"), ("show", b), ("verify",)]
        done = self.run(json.dumps(steps), tools=tools, main="\n" + STEPS)
        if done.returncode:
            raise AssertionError(done.stderr)
        return json.loads(done.stdout.replace(self.tmp, "TMP"))

    def rows(self, name="p"):
        c = core.open_store(self.home, "ro")
        try:
            return board_rows.export(c, self.keys[name])
        finally:
            c.close()

    def carry(self, jobs, name="p"):
        """The board of `name` in the store with `jobs` on it, as the flip carries one."""
        with self.inside():
            old = board.load(self.path[name])
            meta = old.meta or dict(META, jobs=0)
            board_rows.commit(kit.actor("carry"), old, board.Board(meta, {j["id"]: j for j in jobs}, old.rev, []),
                              meta["stamp"], home=self.home, sitting=self.keys[name], rev=old.rev + 1)

    def open_lines(self):
        return [r for r in journal.journal(self.home).read()
                if r and r.get("state") not in journal.REUSABLE]

    def inside(self, call=None):
        """This process as the place's: its env, its cwd the project's."""
        return mock.patch.dict(os.environ, self.env if call is None else call, clear=True)


class RunTest(unittest.TestCase):
    maxDiff = None

    def test_at_files_as_before_the_change(self):
        got = subprocess.run(["git", "-C", os.path.dirname(HERE), "archive", BEFORE + ":tools"], capture_output=True)
        if got.returncode:
            self.skipTest("the code before the change is not in this checkout's history")
        old = tempfile.mkdtemp(prefix="board-before-")
        self.addCleanup(shutil.rmtree, old, True)
        with tarfile.open(fileobj=io.BytesIO(got.stdout)) as tar:
            tar.extractall(old, filter="data")
        was, now = Place(self, "files"), Place(self, "files")
        self.assertEqual(now.steps(), was.steps(tools=old))
        with open(was.path["p"], "rb") as f, open(now.path["p"], "rb") as g:
            self.assertEqual(g.read(), f.read())
        self.assertEqual(now.left(), was.left())
        self.assertEqual(now.rows(), {})

    def test_at_store_the_same_words_and_no_file(self):
        files, stored = Place(self, "files"), Place(self, "store")
        want = files.steps()
        self.assertEqual({s[0]: s[3] for s in want if s[3] == 0}.keys(),
                         {"status", "init", "add", "next", "claim", "done", "fail", "retry", "repair", "show",
                          "verify"})
        self.assertEqual(stored.steps(), want)
        self.assertEqual(stored.left(), [])
        with open(files.path["p"]) as fh:
            self.assertEqual(stored.rows(), json.load(fh))
        self.assertEqual(stored.open_lines(), [])

    def test_two_projects_do_not_mix(self):
        h = Place(self, "store")
        for name in "pq":
            self.assertEqual(h.run("init", "--notebook", META["notebook"], project=name).returncode, 0)
        self.assertEqual(h.run("add", "--jobs", h.jobs).returncode, 0)
        before = h.rows()
        done = h.run("next", project="q")
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        # a job's id is a row's key: the same id on a second board is refused, never read or taken over
        done = h.run("add", "--jobs", h.jobs, project="q")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("another project's board", done.stdout)
        self.assertNotIn("made-up", done.stdout + done.stderr)
        self.assertEqual((h.rows("p"), h.rows("q")["jobs"]), (before, {}))
        other = job(sitting="s2", row="r1", kind="check")
        self.assertEqual(h.run("add", "--jobs", h.file("q.json", [given(other)]), project="q").returncode, 0)
        self.assertEqual(h.run("next", project="q").stdout, other["id"] + "\n")
        self.assertEqual(h.rows("p"), before)


class StoreTest(unittest.TestCase):
    def begun(self, at="store", **kw):
        h = Place(self, at, **kw)
        self.assertEqual(h.run("init", "--notebook", META["notebook"]).returncode, 0)
        self.assertEqual(h.run("add", "--jobs", h.jobs).returncode, 0)
        return h

    def racing(self, times, change="found"):
        """Another writer between the read and the write, `times` times: the board's rev raised in the store."""
        return ("""
from hypo import board as hb
from store import board_rows, roles
left, real = [%d], hb.store_board
def race(path, old, new, now, again=None):
    if left[0]:
        left[0] -= 1
        found = hb.load(path)
        board_rows.commit(roles.resolve_actor(), found, %s, now, sitting=hb.kept(path))
    return real(path, old, new, now, again)
hb.store_board = race
""" % (times, change))

    def test_stale_reads_again(self):
        h = self.begun()
        rev = h.rows()["rev"]
        done = h.run("claim", A["id"], "--by", "s1", pre=self.racing(2))
        self.assertEqual((done.returncode, done.stdout), (0, "claimed %s\n" % A["id"]), done.stderr)
        self.assertEqual(h.rows()["rev"], rev + 3)
        self.assertEqual(h.rows()["jobs"][A["id"]]["state"], "claimed")
        self.assertEqual(h.open_lines(), [])

    def test_stale_three_times_exits_3(self):
        h = self.begun()
        rev = h.rows()["rev"]
        done = h.run("claim", A["id"], "--by", "s1", pre=self.racing(3))
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("another write came between", done.stdout)
        self.assertEqual(h.rows()["rev"], rev + 3)
        self.assertEqual(h.rows()["jobs"][A["id"]]["state"], "queued")
        self.assertEqual([x["state"] for x in h.open_lines()], ["stale"])

    def test_stale_then_refused_names_its_attempt(self):
        h = self.begun()
        took = "hb.claim(found, %r, 's9', now)" % A["id"]
        done = h.run("claim", A["id"], "--by", "s1", pre=self.racing(1, took))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("REFUSED: ", done.stdout)
        self.assertEqual(h.rows()["jobs"][A["id"]]["claimed_by"], "s9")
        left = h.open_lines()
        self.assertEqual([x["state"] for x in left], ["stale"])
        self.assertIn(left[0]["id"], done.stderr)

    def test_no_call_record_is_refused(self):
        h = self.begun()
        before = h.rows()
        done = h.run("claim", A["id"], "--by", "s1", env=h.env)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("run it as `principal board", done.stdout)
        self.assertEqual(h.run("next", env=h.env).stdout, A["id"] + "\n")
        done = h.run("claim", A["id"], "--by", "s1", env=h.called("grader"))
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("REFUSED: ", done.stdout)
        self.assertEqual((h.rows(), h.left()), (before, []))

    def test_a_project_not_carried_keeps_its_file(self):
        h = Place(self, "store", carried={"board": ["notebook:made-up-q#"]})
        with open(h.path["p"], "w") as fh:
            json.dump(content([A]), fh)
        done = h.run("claim", A["id"], "--by", "s1", env=h.env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        with open(h.path["p"]) as fh:
            self.assertEqual(json.load(fh)["jobs"][A["id"]]["state"], "claimed")
        self.assertEqual(h.rows(), {})
        with h.inside():
            self.assertEqual(board.raw(h.path["p"])["rev"], 2)
            board.mark_restored(os.path.dirname(h.path["p"]), None, "2030-01-02T03:04:05Z")
            self.assertIsNotNone(board.restored(os.path.dirname(h.path["p"])))

    def test_a_directory_of_no_project(self):
        h = self.begun()
        nowhere = os.path.join(h.tmp, "nowhere")
        os.makedirs(nowhere)
        path = os.path.join(nowhere, board.FILE)
        with open(path, "w") as fh:
            json.dump(content([A]), fh)
        with h.inside(h.called()):
            for act in (board.load, board.raw, lambda p: board.store_board(p, board.Board(dict(META), {}, 0, []),
                                                                            board.Board(dict(META), {}, 0, []), "x")):
                with self.assertRaises(record.RecordFault) as cm:
                    act(path)
                self.assertEqual(cm.exception.why, "no-project")

    def test_a_fault_is_said(self):
        h = self.begun()
        core.merge_state({"record": "files"}, h.home)
        for args in (("status",), ("claim", A["id"], "--by", "s1")):
            done = h.run(*args)
            self.assertEqual((done.returncode, done.stdout), (2, ""))
            self.assertTrue(done.stderr.startswith("RECORD-FAULT "), done.stderr)
        self.assertEqual(h.left(), [])

    def test_a_board_set_aside_is_not_begun_anew(self):
        """D3: the record back at files by a restore, the board's file still where the flip set it aside."""
        h = self.begun("files")
        os.rename(h.path["p"], h.path["p"] + ".aside-20300102T031000000000Z")
        was = h.left()
        for args in (("status",), ("init", "--notebook", META["notebook"]), ("add", "--jobs", h.jobs), ("verify",)):
            done = h.run(*args)
            self.assertEqual(done.returncode, 1, args)
            self.assertIn("a board set aside stands beside it: do not init; see the runbook", done.stdout)
            self.assertNotIn("run board.py init", done.stdout)
            self.assertNotIn(h.tmp, done.stdout)
        with h.inside():
            self.assertIn("a board set aside", str(combined.board_lines(os.path.dirname(h.path["p"]), None)))
        self.assertEqual(h.left(), was)
        os.rename(h.path["p"] + ".aside-20300102T031000000000Z", h.path["p"])
        self.assertEqual(h.run("status").returncode, 0)

    def test_a_state_directory_lost_at_store_is_made_again(self):
        """D4: the rows stand; each tool says the one step that works, and after it they work."""
        h = self.begun()
        state = os.path.dirname(h.path["p"])
        os.rename(state, state + "-lost")

        def inhand(*args):
            return subprocess.run([sys.executable, "-B", os.path.join(HERE, "inhand.py"), args[0], state, *args[1:]],
                                  cwd=h.cwd["p"], env=h.called(), stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, timeout=60)
        for done in (h.run("status"), inhand("add", "sweep the made-up shed")):
            said = done.stdout + done.stderr
            self.assertEqual(done.returncode, 1, said)
            self.assertIn("stand in the store: make the directory again, empty, mode 0700, then run "
                          "tools/persist.py remade state", said)
            self.assertNotIn("restore", said)
        self.assertFalse(os.path.lexists(state))
        os.mkdir(state, 0o700)
        self.assertIn("queued 2", h.run("status").stdout)
        self.assertEqual(inhand("add", "sweep the made-up shed").returncode, 0)
        self.assertIn("sweep the made-up shed", inhand("list").stdout)

    def test_a_state_directory_lost_at_files_is_restored(self):
        h = self.begun("files")
        state = os.path.dirname(h.path["p"])
        os.rename(state, state + "-lost")
        self.assertIn("it is lost, and is not made again empty; restore it (tools/persist.py restore)",
                      h.run("status").stdout)

    def test_the_files_restore_mark_is_not_read_nor_written(self):
        h = self.begun()
        state = os.path.dirname(h.path["p"])
        with h.inside():
            board.mark_restored(state, None, "2030-01-02T03:04:05Z")
            self.assertEqual(h.left(), [])
            with open(os.path.join(state, board.RESTORED), "w") as fh:
                json.dump({"copy_at": None, "restored_at": "2030-01-02T03:04:05Z"}, fh)
            self.assertIsNone(board.restored(state))
            # a copy's own directory is no project's: its mark is of files still
            copy = os.path.join(h.tmp, "copy")
            os.makedirs(copy)
            board.mark_restored(copy, None, "2030-01-02T03:04:05Z")
            self.assertIsNotNone(board.restored(copy))
        self.assertEqual(h.run("claim", A["id"], "--by", "s1").returncode, 0)
        self.assertEqual(h.left(), [board.RESTORED])

    def test_a_cut_off_files_temporary_is_left_alone(self):
        h = self.begun()
        with mock.patch.object(os, "replace", side_effect=OSError("cut off")), \
                mock.patch.object(os, "unlink", lambda *a, **k: None), \
                mock.patch.object(os, "remove", lambda *a, **k: None):
            try:
                board.atomic.write_json(h.path["p"], {})
            except OSError:
                pass
        before = h.left()
        self.assertTrue(board.atomic.temporaries(h.path["p"]))
        self.assertEqual(h.run("verify").returncode, 0)
        self.assertEqual(h.run("repair").returncode, 0)
        self.assertEqual(h.left(), before)

    def test_raw_and_a_store_not_read(self):
        h = Place(self, "store")
        with h.inside():
            self.assertIsNone(board.raw(h.path["p"]))
            self.assertEqual(board.load(h.path["p"]), board.Board(None, {}, 0, []))
        h = self.begun()
        with h.inside():
            self.assertEqual(board.raw(h.path["p"]), h.rows())
            with mock.patch.object(core, "open_store", side_effect=roles.StoreFail("made-up")):
                self.assertIn("cannot be read", board.load(h.path["p"]).problems[0])
                with self.assertRaises(OSError):
                    board.raw(h.path["p"])

    def test_the_carry_keeps_the_files_rev(self):
        h = self.begun()
        with h.inside():
            old = board.load(h.path["p"])
        new = old._replace(jobs={A["id"]: old.jobs[A["id"]]})
        args = dict(home=h.home, sitting=h.keys["p"], rev=old.rev + 7)
        with self.assertRaises(roles.Refused):
            board_rows.commit(kit.actor("sitting"), old, new, old.meta["stamp"], **args)
        with self.assertRaises(roles.Stale):
            board_rows.commit(kit.actor("carry"), old._replace(rev=old.rev + 1), new, old.meta["stamp"], **args)
        got = board_rows.commit(kit.actor("carry"), old, new, old.meta["stamp"], **args)
        self.assertEqual((got["rev"], h.rows()["rev"], list(h.rows()["jobs"])), (old.rev + 7, old.rev + 7, [A["id"]]))
        with self.assertRaises(roles.Refused):
            board_rows.commit(kit.actor("carry"), old._replace(rev=old.rev + 7), new, old.meta["stamp"],
                              **dict(args, rev=0))

    def test_lead_reads_the_board_through_load(self):
        """N11: tools/lead.py `_board`, and hypo.lead on what it gives."""
        import lead as tool
        from hypo import lead
        h = self.begun()
        with open(h.path["p"], "w") as fh:
            json.dump(content(), fh)                    # a stale file beside the store: never read
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(h.cwd["p"])
        with h.inside():
            found, restored = tool._board(with_mark=True)
        self.assertEqual((sorted(found.jobs), found.problems, restored), ([A["id"], B["id"]], [], None))
        question = job(row="q1", kind="lead", inputs={"question": "a" * 64})
        h.carry([A, B, question])                       # a lead is added at the store no more
        with h.inside():
            found = tool._board()[0]
        self.assertEqual(found.jobs[question["id"]]["kind"], "lead")
        self.assertTrue(callable(lead.record))


INSTEAD = {"seal": "principal seal-turn", "lead": "principal draft-question", "grade": "principal grade",
           "copy": "principal view", "fetch": "principal view"}
PURPOSES = ("revs", "late")


class RetiredTest(unittest.TestCase):
    """CODE-C-DESIGN §9e: the kinds a command of the store does now, on the board."""

    def begun(self, at, jobs=None, **kw):
        h = Place(self, at, **kw)
        if jobs is None:
            self.assertEqual(h.run("init", "--notebook", META["notebook"]).returncode, 0)
        elif at == "store" and not kw:
            h.carry(jobs)
        else:
            with open(h.path["p"], "w") as fh:
                json.dump(content(jobs), fh)
        return h

    def add(self, h, *jobs):
        return h.run("add", "--jobs", h.file("some.json", [given(j) for j in jobs]))

    def refused(self, done, *starts):
        self.assertEqual((done.returncode, done.stderr), (1, ""), done.stdout)
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), len(starts), lines)
        for line, start in zip(lines, starts):
            self.assertTrue(line.startswith("REFUSED: retired-kind: %s, use %s" % (start, INSTEAD[start])), line)

    def test_the_commands_named_are_the_stores(self):
        from store import cli
        import argparse
        self.assertEqual(board.RETIRED, INSTEAD)
        subs = [a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction)]
        for command in INSTEAD.values():
            self.assertIn(command.split()[1], subs[0].choices)

    def test_each_kind_at_files_as_ever(self):
        h = self.begun("files")
        jobs = [job(row=k, kind=k) for k in ("seal", "lead", "grade", "fetch")]
        jobs += [job(row="p%d" % n, kind="fetch", inputs={"purpose": p}) for n, p in enumerate(PURPOSES + ("graph",))]
        done = self.add(h, *jobs)
        self.assertEqual((done.returncode, done.stdout),
                         (0, "".join("added %s\n" % i for i in sorted(j["id"] for j in jobs))))
        for j in jobs:
            done = h.run("claim", j["id"], "--by", "s1")
            self.assertEqual((done.returncode, done.stdout), (0, "claimed %s\n" % j["id"]))
        # a copy is held to the first import's offer alone, in its own words
        done = self.add(h, job(kind="copy"))
        self.assertEqual(done.returncode, 1)
        self.assertTrue(done.stdout.startswith("REFUSED: a copy job is added only while"), done.stdout)

    def test_each_kind_at_store_is_refused_by_add_and_by_claim(self):
        jobs = [job(row=k, kind=k) for k in INSTEAD]
        h = self.begun("store", jobs)
        before = h.rows()
        for j in jobs:
            with self.subTest(kind=j["kind"]):
                self.refused(self.add(h, dict(j, id="s1-b1-new-" + j["kind"], row="new")), j["kind"])
                self.refused(self.add(h, j), j["kind"])                     # carried, the same fields
                done = h.run("claim", j["id"], "--by", "s1")
                self.refused(done, j["kind"])
                self.assertIn("job %s is queued: fail it with the reason superseded" % j["id"], done.stdout)
        self.assertEqual((h.rows(), h.open_lines(), h.left()), (before, [], []))

    def test_every_other_kind_at_store_is_taken(self):
        h = self.begun("store")
        jobs = [job(row=k, kind=k) for k in board.KINDS if k not in INSTEAD]
        self.assertEqual(self.add(h, *jobs).returncode, 0)
        for j in jobs:
            self.assertEqual(h.run("claim", j["id"], "--by", "s1").returncode, 0)

    def test_a_fetch_at_store_by_its_purpose(self):
        h = self.begun("store")
        for n, purpose in enumerate(PURPOSES):
            j = job(row="y%d" % n, kind="fetch", inputs={"purpose": purpose, "tabs": 2})
            self.assertEqual(self.add(h, j).returncode, 0)
            self.assertEqual(h.run("claim", j["id"], "--by", "s1").returncode, 0)
        for n, inputs in enumerate(({}, {"purpose": "graph"}, {"purpose": 1}, {"purpose": "Revs"}, {"why": "revs"})):
            done = self.add(h, job(row="n%d" % n, kind="fetch", inputs=inputs))
            self.refused(done, "fetch")
            self.assertIn("inputs.purpose is revs or late", done.stdout)
        self.refused(self.add(h, job(row="s", inputs={"purpose": "revs"})), "seal")     # a fetch's word alone
        self.assertEqual(len(h.rows()["jobs"]), 2)

    def test_a_fault_is_the_records(self):
        for at in ("files", "store"):
            jobs = [job(row=k, kind=k) for k in INSTEAD]
            h = self.begun(at, jobs)
            core.merge_state({"record": "store" if at == "files" else "files"}, h.home)
            for j in jobs:
                for done in (self.add(h, dict(j, id="s1-b1-new-" + j["kind"], row="new")),
                             h.run("claim", j["id"], "--by", "s1")):
                    self.assertEqual((done.returncode, done.stdout), (2, ""))
                    self.assertTrue(done.stderr.startswith("RECORD-FAULT "), done.stderr)

    def test_a_carried_seal_is_failed_and_nothing_runnable_is_left(self):
        seal, grade = job(), job(kind="grade", waits_on=[job()["id"]])
        held = job(row="r2", kind="lead", state="waiting")
        h = self.begun("store", [seal, grade, held])
        self.assertEqual(h.run("next").stdout, seal["id"] + "\n")
        self.refused(h.run("claim", seal["id"], "--by", "s1"), "seal")
        for j in (seal, grade, held):
            done = h.run("fail", j["id"], "--by", "s1", "--reason", "superseded")
            self.assertEqual((done.returncode, done.stdout), (0, "failed %s: superseded\n" % j["id"]))
        done = h.run("next", "--json")
        self.assertEqual(json.loads(done.stdout), {"runnable": [], "withheld": []})
        self.assertIn("queued 0", h.run("status").stdout)
        # said no more of a job there is nothing left to clear of
        done = h.run("claim", seal["id"], "--by", "s1")
        self.refused(done, "seal")
        self.assertTrue(done.stdout.endswith("job %s is failed\n" % seal["id"]), done.stdout)

    def test_a_carried_claim_is_done_under_its_lease(self):
        seal = job()
        h = self.begun("files", [seal])
        took = h.run("lease", "take", "--by", "s1", "--for", "coordinator")
        token = took.stdout.splitlines()[-1].split()[1]
        self.assertEqual(h.run("claim", seal["id"], "--by", "coordinator", "--lease", token).returncode, 0)
        with open(h.path["p"]) as fh:
            carried = json.load(fh)
        s = self.begun("store", list(carried["jobs"].values()))
        with s.inside(s.called()):
            old = board.load(s.path["p"])
            board.store_board(s.path["p"], old, old._replace(meta=dict(old.meta, lease=carried["meta"]["lease"])),
                              old.meta["stamp"])
        done = s.run("claim", seal["id"], "--by", "s1")
        self.refused(done, "seal")
        self.assertNotIn("fail it", done.stdout)                            # its claimant holds it
        done = s.run("fail", seal["id"], "--by", "coordinator", "--reason", "error", "--lease", token)
        self.assertEqual((done.returncode, done.stdout), (0, "failed %s: error\n" % seal["id"]), done.stderr)
        self.assertEqual(s.run("lease", "drop", "--by", "coordinator", "--lease", token).returncode, 0)
        self.assertIn("fail it with the reason superseded", s.run("claim", seal["id"], "--by", "s1").stdout)
        mine = job(row="r3", state="claimed", claimed_by="s1")
        s = self.begun("store", [mine])
        self.assertEqual(s.run("done", mine["id"], "--by", "s1", "--result", s.result).returncode, 0)

    def test_one_retired_job_among_good_ones_adds_none(self):
        h = self.begun("store")
        before = h.rows()
        self.refused(self.add(h, A, job(row="r7", kind="grade"), B, job(row="r8")), "grade", "seal")
        self.assertEqual(h.rows(), before)
        self.assertEqual(self.add(h, A, B).returncode, 0)

    def test_a_board_the_flip_left_in_its_file(self):
        """The record is the store all the same: its helpers are not started."""
        seal = job()
        h = self.begun("store", [seal], carried={"board": ["notebook:made-up-q#"]})
        self.refused(self.add(h, job(row="r2")), "seal")
        self.refused(h.run("claim", seal["id"], "--by", "s1"), "seal")
        self.assertEqual(h.run("fail", seal["id"], "--by", "s1", "--reason", "superseded").returncode, 0)

    def test_what_is_no_job_is_refused_as_ever(self):
        h = self.begun("store")
        for said in ({}, ["seal"], [{"kind": ["seal"]}], [None]):
            done = h.run("add", "--jobs", h.file("bad.json", said))
            self.assertEqual((done.returncode, done.stderr), (1, ""))
            self.assertNotIn("retired-kind", done.stdout)
        done = h.run("add", "--jobs", h.file("bad.json", [{"kind": "seal", "id": "two words", "state": "queued"}]))
        self.refused(done, "seal")
        self.assertNotIn("two words", done.stdout)
        self.assertNotIn("fail it", done.stdout)
        self.assertIn("no job", h.run("claim", "s1-b1-r1-seal", "--by", "s1").stdout)


class PurposeTest(unittest.TestCase):
    def test_a_purpose_is_a_word_like_another(self):
        for word in PURPOSES + ("graph",):
            self.assertEqual(board.inputs_problems({"purpose": word}), [])


if __name__ == "__main__":
    unittest.main()
