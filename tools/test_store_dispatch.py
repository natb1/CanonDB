"""Tests of the switch's rights and dispatch (A0a2): the new commands filled at the call, what is refused while the
record is the files, a swap begun, the terminal's own forms, `roles.write_act`, hooks/hookwords.py.

Made-up data; temporary homes; every filled module is a stub of its signature, or made absent.

Run: cd tools && python3 -m unittest test_store_dispatch"""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
HOOKS = os.path.join(os.path.dirname(HERE), "hooks")

import store_testkit as K  # noqa: E402
from hypo import record  # noqa: E402
from store import cli, core, roles  # noqa: E402
from store.roles import Actor  # noqa: E402

TERMINAL = Actor(kind="principal", session="terminal", terminal=True)
# argv -> (module, function, the arguments it is called with)
FILLED = [
    (["switch", "check"], "switch", "check_cmd", {"hours": 24}),
    (["switch", "check", "--hours", "6"], "switch", "check_cmd", {"hours": 6}),
    (["switch", "freeze"], "switch", "freeze", {"code": None}),
    (["switch", "freeze", "--code", "abcdef0123"], "switch", "freeze", {"code": "abcdef0123"}),
    (["switch", "unfreeze"], "switch", "unfreeze", {}),
    (["switch", "machine", "--way", "gated", "--proof", "p1"], "switch", "machine", {"way": "gated", "proof": "p1"}),
    (["switch", "machine", "--way", "off"], "switch", "machine", {"way": "off", "proof": None}),
    (["switch", "flip"], "flip", "flip", {}),
    (["switch", "flip-back"], "flip", "flip_back", {"page_restored": False}),
    (["switch", "flip-back", "--page-restored"], "flip", "flip_back", {"page_restored": True}),
    (["switch", "discard"], "discard", "discard", {"with_written": False}),
    (["switch", "discard", "--with-written"], "discard", "discard", {"with_written": True}),
    (["switch", "discard", "--lacks"], "ids", "lacks_cmd", {"out": None}),
    (["switch", "discard", "--lacks", "--out", "f"], "ids", "lacks_cmd", {"out": "f"}),
    (["switch", "discard", "--account", "f"], "ids", "account", {"file": "f"}),
    (["switch", "put-back"], "discard", "put_back", {"name": None}),
    (["switch", "put-back", "n-1"], "discard", "put_back", {"name": "n-1"}),
    (["switch", "carry"], "carry", "carry", {"check": False}),
    (["switch", "carry", "--check"], "carry", "carry", {"check": True}),
    (["switch", "line", "open"], "frozen", "line", {"act": "open"}),
    (["switch", "line", "done"], "frozen", "line", {"act": "done"}),
    (["switch", "revs", "save", "f"], "frozen", "revs", {"act": "save", "file": "f"}),
    (["switch", "revs", "compare", "f"], "frozen", "revs", {"act": "compare", "file": "f"}),
    (["check"], "checkcmd", "check", {"args": []}),
    (["check", "--since", "x", "y"], "checkcmd", "check", {"args": ["--since", "x", "y"]}),
    (["grade", "c1"], "grade", "grade", {"case": "c1", "by_draw": False, "runner": None}),
    (["grade", "c1", "--by-draw"], "grade", "grade", {"case": "c1", "by_draw": True, "runner": None}),
]
TERMINAL_ONLY = (["restore", "f"], ["export", "--out", "f"], ["import", "g"], ["import-turns", "d"],
                 ["compare", "a", "b"], ["switch", "discard", "--with-written"], ["switch", "discard", "--account", "f"],
                 ["switch", "machine", "--way", "off"], ["page-word", "give", "https://example.invalid/p"],
                 ["page-word", "withdraw", "https://example.invalid/p"])


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.tmp = os.path.dirname(self.h)

    def run_(self, argv, kind=None, session="s1", agent_id=None, who=None):
        """cli.main in process: by a call record, or as `who`. (code, the JSON line or None, stdout, stderr)."""
        env = {"PRINCIPAL_CALL": ""} if who else {
            "PRINCIPAL_CALL": K.call(self.h, kind, session=session, agent_id=agent_id)["PRINCIPAL_CALL"]}
        o, e = io.StringIO(), io.StringIO()
        as_who = mock.patch.object(cli, "actor", return_value=who) if who else contextlib.nullcontext()
        nothing = mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"")))     # `write` would wait for it
        with nothing, mock.patch.dict(os.environ, env), as_who, contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = cli.main(argv)
        try:
            js = json.loads(o.getvalue().strip().splitlines()[-1])
        except (IndexError, ValueError):
            js = None
        return code, js, o.getvalue(), e.getvalue()

    def put_module(self, module, mod):
        p = mock.patch.dict(sys.modules, {"store." + module: mod})
        p.start()
        self.addCleanup(p.stop)

    def stub(self, module, **funcs):
        """`store.<module>` for this test: each function a stub noting (its name, args, kw)."""
        calls = []
        mod = types.ModuleType("store." + module)
        for name, res in funcs.items():
            def f(*args, _n=name, _r=res, **kw):
                calls.append((_n, args, kw))
                return _r
            setattr(mod, name, f)
        self.put_module(module, mod)
        return calls

    def absent(self, *modules):
        for m in modules:
            self.put_module(m, None)

    def refused(self, got, word):
        code, js, _, err = got
        self.assertEqual(code, 4, err)
        self.assertTrue(err.startswith("REFUSED "), err)
        self.assertIn(word, err)
        self.assertFalse(js["ok"])


class Filled(Base):
    def test_module_missing_is_not_built(self):
        self.absent("switch", "flip", "discard", "ids", "carry", "frozen", "checkcmd", "grade")
        for argv, *_ in FILLED:
            with self.subTest(argv=argv):
                name = " ".join(argv[:2]) if argv[0] == "switch" else argv[0]
                self.refused(self.run_(argv, who=TERMINAL), "not-built: " + name)

    def test_function_missing_is_not_built(self):
        self.stub("ids", lacks_cmd={"ok": True})
        self.refused(self.run_(["switch", "discard", "--account", "f"], who=TERMINAL), "not-built")

    def test_a_module_missing_inside_a_built_one_is_not_hidden(self):
        with mock.patch.object(cli.importlib, "import_module", side_effect=ModuleNotFoundError("x", name="other")):
            with self.assertRaises(ModuleNotFoundError):
                cli.fill("flip", "flip")

    def test_called_with_the_actor_and_args(self):
        for argv, module, func, kw in FILLED:
            with self.subTest(argv=argv):
                self.stub("discard", pending=None)
                calls = self.stub(module, **{func: {"ok": True, "made": "up"}})
                code, js, _, err = self.run_(argv, who=TERMINAL)
                self.assertEqual((code, js), (0, {"ok": True, "made": "up"}), err)
                self.assertEqual(calls, [(func, (TERMINAL,), kw)])

    def test_a_session_s_actor_is_passed_on(self):
        calls = self.stub("flip", flip={"ok": True})
        self.assertEqual(self.run_(["switch", "flip"], "sitting", session="s7")[0], 0)
        a = calls[0][1][0]
        self.assertEqual((a.kind, a.session, a.terminal), ("sitting", "s7", False))

    def test_the_runner_reaches_grade(self):
        """A test's stub in place of the clean process: without it a real grader would be started."""
        calls, runner = self.stub("grade", grade={"ok": True}), object()
        with mock.patch.object(cli, "actor", return_value=TERMINAL), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["grade", "c1"], runner=runner), 0)
        self.assertIs(calls[0][2]["runner"], runner)

    def test_grade_and_backup_are_the_speaker_s(self):
        self.stub("grade", grade={"ok": True})
        with mock.patch.object(core, "backup", return_value="made-up"):
            for argv in (["grade", "c1"], ["backup"]):
                self.assertEqual(self.run_(argv, "sitting")[0], 0)
                for kind in ("recorder", "grader", None):
                    self.refused(self.run_(argv, kind), "may not run " + argv[0])

    def test_usage(self):
        for argv in (["switch"], ["switch", "bogus"], ["switch", "machine", "--way", "gated"],
                     ["switch", "machine", "--way", "off", "--proof", "p"], ["switch", "discard", "--out", "f"],
                     ["switch", "discard", "--lacks", "--with-written"], ["switch", "revs", "save"], ["ops"],
                     ["ops", "bogus"], ["grade"], ["project", "ordo", "d", "--access", "f"],
                     ["project", "explore", "d", "--page-now", "d"],
                     # no abbreviation
                     ["switch", "discard", "--with"], ["switch", "machine", "--wa", "off"],
                     ["switch", "flip-back", "--page"], ["restore", "f", "--gen"], ["grade", "c", "--by"],
                     ["project", "ordo", "d", "--page", "x"], ["switch", "freeze", "--co", "x"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_(argv, who=TERMINAL)[0], 64)

    def test_flags_of_functions_that_stand(self):
        """`restore --generation`, `project --page-now`, `--access`: passed only where asked; not taken: not built."""
        from store import project
        seen = []

        def takes(*a, page_now=None, access=None, generation=False):
            seen.append((page_now, access, generation))
            return {"ok": True}

        def old(*a):
            return {"ok": True}
        for argv, bare, where, name, want in (
                (["project", "ordo", "d", "--page-now", "d2"], 3, project, "project_ordo", ("d2", None, False)),
                (["project", "explore", "d", "--access", "f"], 3, project, "project_explore", (None, "f", False)),
                (["restore", "f", "--generation"], 2, core, "restore", (None, None, True))):
            with self.subTest(argv=argv):
                with mock.patch.object(where, name, takes):
                    self.assertEqual(self.run_(argv, who=TERMINAL)[0], 0)
                    self.assertEqual(seen[-1], want)
                with mock.patch.object(where, name, old):
                    self.refused(self.run_(argv, who=TERMINAL), "not-built")
                    self.assertEqual(self.run_(argv[:bare], who=TERMINAL)[0], 0)


class Tools(Base):
    HEADS = [[t] for t in sorted(roles.STATE_TOOLS)] + [["ops", t] for t in cli.OPS]

    def made_up(self):
        d = os.path.join(self.tmp, "tools")
        os.makedirs(d)
        for head in self.HEADS:
            with open(os.path.join(d, head[-1] + ".py"), "w") as fh:
                fh.write("import sys\ndef main(argv=None):\n    print('%s', argv)\n"
                         "    if argv == ['words']:\n        sys.exit('made-up words')\n"
                         "    if argv == ['exit']:\n        sys.exit(2)\n"
                         "    return 3 if argv == ['three'] else None\n" % head[-1])
        p = mock.patch.object(cli, "TOOLS_DIR", d)
        p.start()
        self.addCleanup(p.stop)
        return d

    def test_own_text_and_exit_and_no_json_line(self):
        self.made_up()
        for head in self.HEADS:
            for words, want in ((["three"], 3), (["exit"], 2), (["words"], 1), ([], 0),
                                (["--state", "x", "-h", "--", "y"], 0)):
                with self.subTest(head=head, words=words):
                    code, _, text, err = self.run_(head + words, "sitting")
                    self.assertEqual((code, text), (want, "%s %s\n" % (head[-1], words)), err)
                    self.assertEqual(err, "made-up words\n" if words == ["words"] else "")

    def test_missing_is_not_built(self):
        os.remove(os.path.join(self.made_up(), "board.py"))
        self.refused(self.run_(["board", "show"], "sitting"), "not-built: board")

    def test_kinds(self):
        self.made_up()
        for argv, yes, no in ((["board"], "coordinator", "recorder"), (["inhand"], "checker", "comparer"),
                              (["progress"], "sitting", "checker"), (["smoke"], "sitting", "coordinator"),
                              (["reach"], "recorder", "checker"), (["ops", "lines"], "dictate", "recorder")):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_(argv, yes)[0], 0)
                self.refused(self.run_(argv, no), "may not run " + argv[0])
                self.refused(self.run_(argv, None), "no kind")

    def test_the_real_tools_load(self):
        for head in self.HEADS:
            code, js, text, err = self.run_(head + ["--help"], "sitting")
            self.assertEqual((code, js), (0, None), (head, err))
            self.assertIn("usage", text)


class AtFiles(Base):
    READS = (["show", "alpha"], ["find", "alpha"], ["near", "alpha"], ["names", "p1"], ["lines"], ["owed"],
             ["view", "user", "all"], ["measure"])
    WRITES = (["write"], ["undo", "1"], ["answer", "t1"], ["draw", "t1"], ["draft-question", "L1", "aim"],
              ["seal-turn", "reader", "--question", "f"], ["verdict", "0" * 64, "approved"], ["inbox", "add", "f"],
              ["intend", "x"], ["done", "x"], ["grade", "c1"], ["project", "ordo", "d"])

    def setUp(self):
        super().setUp()
        K.seed(self.h)

    def argv(self, argv):
        return argv + ["--out", os.path.join(self.tmp, "v")] if argv[0] == "view" else argv

    def test_the_store_is_behind(self):
        record.set_made_up(self.h, "files")
        n = K.txn_count(self.h)
        for kind in ("sitting", "comparer", None):
            for argv in self.READS + self.WRITES:
                with self.subTest(argv=argv, kind=kind):
                    self.refused(self.run_(self.argv(argv), kind),
                                 "record-files: the store is behind; read the notebook")
        self.assertEqual(K.txn_count(self.h), n)

    def test_what_passes(self):
        record.set_made_up(self.h, "files")
        for argv in (["health"], ["failed"], ["init-check"], ["backup"]):
            self.assertEqual(self.run_(argv, "sitting")[0], 0, argv)
        from store import first_import, project, view
        for where, name, argv in ((view, "role_act", ["role", "sitting"]),
                                  (project, "project_explore", ["project", "explore", "d"]),
                                  (core, "withdraw", ["withdraw", "a1", "made-up"]),
                                  (first_import, "clean", ["first-import", "--confirmed-in-chat",
                                                           cli.socket.gethostname(), "--clean"])):
            with mock.patch.object(where, name, lambda *a, **k: {"ok": True}):
                code, _, _, err = self.run_(argv, "sitting")
                self.assertEqual(code, 0, (argv, err))
        for argv in (["export", "--out", "f"], ["compare", "a", "b"]):      # the terminal's: refused as such
            self.refused(self.run_(argv, "sitting"), "own shell")
        self.stub("switch", check_cmd={"ok": True})
        self.stub("checkcmd", check={"ok": True})
        for argv in (["switch", "check"], ["check"], ["board", "--help"], ["ops", "lines", "--help"]):
            self.assertEqual(self.run_(argv, "sitting")[0], 0, argv)

    def test_the_terminal_reads(self):
        record.set_made_up(self.h, "files")
        for argv in self.READS:
            code, _, _, err = self.run_(self.argv(argv), who=TERMINAL)
            self.assertEqual(code, 0, (argv, err))

    def test_at_store_nothing_of_it(self):
        for argv in self.READS:
            code, _, _, err = self.run_(self.argv(argv), "sitting")
            self.assertEqual(code, 0, (argv, err))

    def test_every_word_of_the_table_is_a_command(self):
        self.assertLessEqual(cli.AT_FILES, set(commands()) | {"project explore"})

    def test_a_fault_stops_the_rest(self):
        core.merge_state({"record": "files"}, self.h)                       # the two places differ
        for who in ({"kind": "sitting"}, {"who": TERMINAL}):
            for argv in self.READS + self.WRITES:
                with self.subTest(argv=argv, who=who):
                    code, js, _, err = self.run_(self.argv(argv), **who)
                    self.assertEqual(code, 2, err)
                    self.assertIn("RECORD-FAULT differs", err)
                    self.assertFalse(js["ok"])
        with mock.patch.object(core, "health", return_value={"ok": True}) as health:
            self.assertEqual(self.run_(["health"], "sitting")[0], 0)
            health.assert_called_once_with()
        self.assertEqual(self.run_(["failed"], "sitting")[0], 0)
        self.stub("switch", check_cmd={"ok": True})
        self.assertEqual(self.run_(["switch", "check"], "sitting")[0], 0)

    def test_a_fault_out_of_a_filled_function(self):
        def bad(a, **kw):
            raise record.RecordFault("differs", "made up")
        self.put_module("flip", types.SimpleNamespace(flip=bad))
        code, js, _, err = self.run_(["switch", "flip"], "sitting")
        self.assertEqual(code, 2)
        self.assertIn("RECORD-FAULT differs", err)
        self.assertFalse(js["ok"])


class Pending(Base):
    """F1: a swap begun by session A; its role stood in the store now set aside, so A has no kind."""
    SWAPS = (["switch", "discard"], ["switch", "put-back"])

    def begin(self, session="A"):
        begun = {"op": "discard", "name": "n", "session": session} if session else None
        self.stub("flip", flip={"ok": True})
        self.stub("ids", lacks_cmd={"ok": True}, account={"ok": True})
        return self.stub("discard", pending=begun, discard={"ok": True}, put_back={"ok": True})

    def test_the_session_that_began_it_finishes_it(self):
        calls = self.begin()
        for argv in self.SWAPS:
            self.assertEqual(self.run_(argv, None, session="A")[0], 0, argv)
            self.assertEqual(self.run_(argv, "comparer", session="A")[0], 0, argv)
        self.assertEqual([c[0] for c in calls if c[0] != "pending"], ["discard"] * 2 + ["put_back"] * 2)
        self.assertEqual([c[1] for c in calls if c[0] == "pending"], [(self.h,)] * 4)

    def test_nothing_else_by_that(self):
        self.begin()
        for argv in (["switch", "flip"], ["switch", "discard", "--lacks"], ["switch", "discard", "--account", "f"],
                     ["backup"], ["show", "alpha"]):
            code, _, _, err = self.run_(argv, None, session="A")
            self.assertEqual(code, 4, (argv, err))
            self.assertIn("no kind", err)
        self.refused(self.run_(["switch", "discard", "--with-written"], None, session="A"), "own shell")

    def test_a_helper_and_another_session_refused(self):
        self.begin()
        for argv in self.SWAPS:
            for kind in (None, "sitting"):
                self.refused(self.run_(argv, kind, session="A", agent_id="agent-1"), "swap-pending")
                self.refused(self.run_(argv, kind, session="B"), "swap-pending")
            self.refused(self.run_(argv, who=Actor(kind=None, session="A")), "swap-pending")      # no call record
        self.begin("unknown")
        self.refused(self.run_(["switch", "discard"], None, session=""), "swap-pending")

    def test_the_terminal_always(self):
        self.begin()
        for argv in self.SWAPS:
            self.assertEqual(self.run_(argv, who=TERMINAL)[0], 0)

    def test_none_begun_the_rights_as_they_stand(self):
        self.begin(None)
        for argv in self.SWAPS:
            self.refused(self.run_(argv, None, session="A"), "no kind")
            self.assertEqual(self.run_(argv, "sitting", session="B")[0], 0)


class TerminalOnly(Base):
    def stubs(self):
        for m, fs in (("discard", ("discard",)), ("ids", ("account",)), ("switch", ("machine", "freeze", "unfreeze"))):
            self.stub(m, **{f: {"ok": True} for f in fs})

    def test_each_form_refused_from_a_session(self):
        self.stubs()
        for argv in TERMINAL_ONLY:
            with self.subTest(argv=argv):
                self.refused(self.run_(argv, "sitting"), "own shell")
                self.refused(self.run_(argv, "principal"), "own shell")     # the kind by a record: no terminal

    def test_freeze_on_a_home_with_no_store(self):
        self.stubs()
        argvs = (["switch", "freeze", "--code", "abcdef0123"], ["switch", "unfreeze"])
        for argv in argvs:
            self.assertEqual(self.run_(argv, "sitting")[0], 0, argv)          # its own store: the session may
        db = os.path.join(self.h, "store", "principal.db")
        os.rename(db, db + ".elsewhere")
        for state in ({}, {"store_id": "x", "host": "another-made-up-host", "record": "store"}):
            with open(os.path.join(self.h, "state.json"), "w") as fh:
                json.dump(state, fh)
            for argv in argvs:
                with self.subTest(state=state, argv=argv):
                    self.refused(self.run_(argv, "sitting"), "own shell")
                    self.assertEqual(self.run_(argv, who=TERMINAL)[0], 0)

    def test_switch_and_the_tools_need_no_store(self):
        """An empty home: they run, and say themselves what they lack. A call id nobody recorded has no kind."""
        h = os.path.join(self.tmp, "empty")
        os.makedirs(h)
        self.stub("switch", check_cmd={"ok": True})
        self.stub("checkcmd", check={"ok": True})
        o, e = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"PRINCIPAL_HOME": h, "PRINCIPAL_CALL": "c0123456789ab"}):
            with mock.patch.object(cli, "actor", return_value=TERMINAL), contextlib.redirect_stdout(o):
                for argv in (["switch", "check"], ["check"], ["board", "--help"], ["ops", "lines", "--help"]):
                    self.assertEqual(cli.main(argv), 0, argv)
            with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e), \
                    mock.patch("os.isatty", return_value=False):
                self.assertEqual(cli.main(["switch", "check"]), 4)
        self.assertIn("no kind", e.getvalue())
        self.assertFalse(os.path.exists(os.path.join(h, "store", "principal.db")))


def commands():
    sub = next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction))
    return sub.choices


class Rights(Base):
    USER = {"user", "tradition"}
    ROWS = {
        "sitting": (USER, {"user", "line_round", "line", "page_doc", "case", "case_node", "intent", "doc", "owed",
                           "report", "job"}),
        "dictate": (USER, {"user", "line", "line_round", "case", "case_node", "owed"}),
        "anticipate": (USER, {"user", "line", "line_round", "case", "case_node", "owed"}),
        "recorder": (USER, {"user", "line_round", "case", "case_node"}),
        "carry": (set(), {"job", "doc"}),
    }

    def test_rows(self):
        for kind, (read, write) in self.ROWS.items():
            self.assertEqual((set(roles.KINDS[kind]["read"]), set(roles.KINDS[kind]["write"])), (read, write), kind)

    def test_carry_runs_no_command_and_no_record_gives_it(self):
        self.assertIn("carry", roles.KINDS)
        self.assertNotIn("carry", roles.COMMANDS)
        self.assertFalse([c for c, kinds in roles.COMMANDS.items() if "carry" in kinds])
        self.assertIsNone(roles.resolve_actor(K.call(self.h, "carry"), stdin_tty=False).kind)

    def test_write_act_has_every_command(self):
        """A command added to the parser with no class fails here."""
        sets = (roles.JOURNALED, roles.ALONE, roles.PLAIN, frozenset({"first-import", "switch"}))
        for cmd in commands():
            self.assertEqual(sum(cmd in s for s in sets), 1, cmd)
        self.assertEqual(set().union(*sets), set(commands()))

    def test_write_act(self):
        for cmd in ("write", "withdraw", "undo", "role", "restore", "import", "import-turns", "draft-question", "answer",
                    "draw", "seal-turn", "verdict", "project", "inbox", "intend", "done", "grade"):
            self.assertEqual(roles.write_act([cmd, "x"]), "journaled", cmd)
        for cmd in ("init", "backup", "page-word", "board", "inhand", "progress", "reach", "smoke", "switch"):
            self.assertEqual(roles.write_act([cmd]), "alone", cmd)
        for act in ("freeze", "unfreeze", "machine", "flip", "flip-back", "discard", "put-back", "carry", "line", "revs"):
            self.assertEqual(roles.write_act(["switch", act]), "alone", act)
        self.assertEqual(roles.write_act(["switch", "carry", "--check"]), "alone")
        self.assertIsNone(roles.write_act(["switch", "check", "--hours", "2"]))
        said = ["first-import", "--confirmed-in-chat", "a-host"]
        self.assertEqual(roles.write_act(said + ["--jobs", "j"]), "journaled")
        self.assertEqual(roles.write_act(said + ["--jobs=j"]), "journaled")
        for more in ([], ["--plan", "f"], ["--clean"], ["--capture-open"], ["--capture-check"]):
            self.assertEqual(roles.write_act(said + more), "alone", more)
        for words in ([], ["show", "write"], ["health"], ["init-check"], ["check"], ["ops", "lines"], ["export"],
                      ["view"], ["measure"], ["no-such"]):
            self.assertIsNone(roles.write_act(words), words)


def load(name):
    spec = importlib.util.spec_from_file_location("t_" + name.replace("-", "_"), os.path.join(HOOKS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class HookWords(unittest.TestCase):
    """The copies give what the two hooks give, on one made-up home."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-words-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.root = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.root, ".principal"))
        os.makedirs(self.home)
        with open(os.path.join(self.root, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "made-up", "conventions": "wording"}, fh)
        drop = ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "CLAUDE_CONFIG_DIR", "PRINCIPAL_CONFIG_DIR", "PRINCIPAL_HOME")
        env = {k: v for k, v in os.environ.items() if k not in drop}
        p = mock.patch.dict(os.environ, dict(env, HOME=self.home), clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.w, self.b, self.s = load("hookwords"), load("briefing"), load("brief-session")

    def brief(self):
        root, d = self.b.where(self.root, os.environ)
        self.assertEqual(os.path.realpath(root), os.path.realpath(self.root))
        os.makedirs(d)
        shutil.copyfile(os.path.join(HERE, "fixtures", "brief.json"), os.path.join(d, "graph.json"))
        with open(os.path.join(d, "source.json"), "w") as fh:
            json.dump({"graph": "made-up", "line": ["rotation"]}, fh)
        return d

    def test_where_reading_source_graph_call(self):
        for cwd in (self.root, self.tmp):
            self.assertEqual(self.w.where(cwd, os.environ), self.b.where(cwd, os.environ))
            self.assertEqual(self.w.reading(cwd, os.environ), self.b.reading(cwd, os.environ))
        self.assertEqual(self.w.source(self.tmp), {})
        self.assertIsNone(self.w.graph(self.tmp))
        d = self.brief()
        self.assertEqual(self.w.source(d), {"graph": "made-up", "line": ["rotation"]})
        self.assertEqual(self.w.source(d), self.b.source(d))
        self.assertIsNotNone(self.w.graph(d))
        self.assertEqual(repr(self.w.graph(d)), repr(self.b.graph(d)))
        for raw in (b'{"a": 1}', b"[1]", b"no", b"\xff"):
            self.assertEqual(self.w.call(raw), self.b.call(raw))

    def test_side_for(self):
        kinds = self.b.defined_kinds()
        self.assertTrue(kinds)
        got = set()
        for agent in [None, "", "Explore", "PRINCIPAL:Comparer", "other:comparer"] + list(kinds) + [
                "principal:" + k for k in kinds]:
            for main in (True, False):
                side = self.w.side_for(agent, self.root, os.environ, main=main)
                self.assertEqual(side, self.b.side_for(agent, self.root, os.environ, main=main), agent)
                got.add(side)
        self.assertTrue({"all", None} <= got)

    def test_inhand_words(self):
        def same(d, session, root):
            words = self.w.inhand_words(d, session, root)
            self.assertEqual(words, self.s.inhand_words(self.b, d, session, root))
            return words
        d = self.brief()
        self.assertIn("No session's id was given", same(d, None, self.root))
        self.assertIn("has kept no list", same(d, "s1", self.root))
        from hypo import inhand, progress, state
        with mock.patch.object(progress, "open_sitting", return_value={"scratch": self.tmp, "id": "s-made-up"}):
            with mock.patch.object(progress, "load", side_effect=ValueError("made up")):
                said = "progress of sitting s-made-up could not be read"
                self.assertIn(said, same(d, "s1", self.root))
                for found in (self.tmp, None):
                    with mock.patch.object(state, "recorded", return_value=self.tmp), \
                            mock.patch.object(state, "find", return_value=found):
                        self.assertIn(said, same(d, "s1", self.root))
        st = os.path.join(self.tmp, "state")
        os.makedirs(st)
        with mock.patch.object(state, "recorded", return_value=st), mock.patch.object(state, "find", return_value=st):
            self.assertIn("No work in hand is kept", same(d, "s1", self.root))
            with open(inhand.path_of(st), "w") as fh:
                fh.write("- a made-up entry\n")
            self.assertTrue(same(d, "s1", self.root))
        with mock.patch.object(state, "recorded", return_value=st), mock.patch.object(state, "find", return_value=None):
            self.assertIn("is gone", same(d, "s1", self.root))
        with mock.patch.object(state, "served_down", return_value="made-up reason"):
            self.assertIn("is not read: made-up reason", same(d, "s1", self.root))


if __name__ == "__main__":
    unittest.main()
