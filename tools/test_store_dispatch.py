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
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
HOOKS = os.path.join(os.path.dirname(HERE), "hooks")

import store_testkit as K  # noqa: E402
from hypo import lines, record  # noqa: E402
from store import cli, core, paths, roles  # noqa: E402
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
    (["switch", "flip"], "flip", "flip", {"with_left": False}),
    (["switch", "flip-back"], "flip", "flip_back", {"page_restored": False}),
    (["switch", "flip-back", "--page-restored"], "flip", "flip_back", {"page_restored": True}),
    (["switch", "discard"], "discard", "discard", {"with_written": False}),
    (["switch", "discard", "--with-written"], "discard", "discard", {"with_written": True}),
    (["switch", "flip", "--with-left"], "flip", "flip", {"with_left": True}),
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
    (["switch", "revs", "save", "--helper", "h1"], "frozen", "revs", {"act": "save", "helpers": ("h1",)}),
    (["switch", "revs", "compare", "--helper", "h1", "--helper", "h2"], "frozen", "revs",
     {"act": "compare", "helpers": ("h1", "h2")}),
    (["switch", "revs", "late", "--helper", "h1", "--node", "n1"], "frozen", "late",
     {"helper": "h1", "node": "n1", "out": None, "start": 1}),
    (["switch", "revs", "late", "--helper", "h1", "--node", "n1", "--out", "f"], "frozen", "late",
     {"helper": "h1", "node": "n1", "out": "f", "start": 1}),
    (["switch", "revs", "late", "--helper", "h1", "--node", "n1", "--from", "3"], "frozen", "late",
     {"helper": "h1", "node": "n1", "out": None, "start": 3}),
    (["switch", "keys"], "switch", "keys", {"mark": False, "unmark": False, "roots": ()}),
    (["switch", "keys", "--mark", "--root", "d1", "--root", "d2"], "switch", "keys",
     {"mark": True, "unmark": False, "roots": ("d1", "d2")}),
    (["switch", "keys", "--unmark"], "switch", "keys", {"mark": False, "unmark": True, "roots": ()}),
    (["check"], "checkcmd", "check", {"args": []}),
    (["check", "--since", "x", "y"], "checkcmd", "check", {"args": ["--since", "x", "y"]}),
    (["grade", "c1"], "grade", "grade", {"case": "c1", "by_draw": False, "runner": None}),
    (["grade", "c1", "--by-draw"], "grade", "grade", {"case": "c1", "by_draw": True, "runner": None}),
]
CASES = {"sitting", "anticipate", "dictate", "consult", "bootstrap", "comparer", "reviewer", "principal"}
SPEAKER = {"sitting", "principal"}
# the commands beside `switch`: argv -> (module, function, the arguments it is called with, who may)
NEW = [
    (["rows", "case"], "rows", "rows", {"table": "case", "id": None, "line": None, "all": False},
     CASES | {"interview", "ai-work"}),
    (["rows", "round", "r1", "--line", "L1", "--all"], "rows", "rows",
     {"table": "round", "id": "r1", "line": "L1", "all": True}, CASES | {"interview", "ai-work"}),
    (["drawn", "t1"], "draws", "drawn", {"turn": "t1", "line": None, "start": 1}, {"comparer", "reviewer", "principal"}),
    (["drawn", "--line", "L1", "--from", "4"], "draws", "drawn", {"turn": None, "line": "L1", "start": 4},
     {"comparer", "reviewer", "principal"}),
    (["reading", "shares", "--project", "p1", "-h"], "reading", "reading",
     {"tool": "shares", "args": ["--project", "p1", "-h"]}, CASES),
    (["seal-own", "--question", "q", "--prediction", "p", "--read", "abc"], "seal_own", "seal_own",
     {"question": "q", "prediction": "p", "read": "abc"}, SPEAKER),
    (["seal-own", "--give-up", "s1"], "seal_own", "give_up", {"seal": "s1"}, SPEAKER),
    (["admit", "--n", "2", "--from", "f"], "admit", "admit", {"n": 2, "src": "f", "line": None, "new": False},
     {"interview"}),
    (["admit", "--n", "1", "--from", "f", "--new"], "admit", "admit", {"n": 1, "src": "f", "line": None, "new": True},
     {"interview"}),
    (["admit", "--n", "1", "--from", "f", "--line", "L1"], "admit", "admit",
     {"n": 1, "src": "f", "line": "L1", "new": False}, {"interview"}),
]
TERMINAL_ONLY = (["restore", "f"], ["export", "--out", "f"], ["import", "g"], ["import-turns", "d"],
                 ["compare", "a", "b"], ["switch", "discard", "--with-written"], ["switch", "flip", "--with-left"], ["switch", "discard", "--account", "f"],
                 ["switch", "machine", "--way", "off"],
                 ["switch", "machine", "--way", "gated", "--proof", "p1"], ["page-word", "give", "https://example.invalid/p"],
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


class NewCommands(Base):
    """`rows`, `drawn`, `reading`, `seal-own`, `admit`; `done --left`; the new forms of `switch`."""
    # `carry` is no session's kind: a record that names it gives none
    KINDS = [k for k in sorted(roles.KINDS) if k != "carry"] + [None]

    def test_every_kind_at_the_store(self):
        for argv, module, func, kw, who in NEW:
            calls = self.stub(module, **{func: 0 if module == "reading" else {"ok": True}})
            for kind in self.KINDS:
                with self.subTest(argv=argv, kind=kind):
                    del calls[:]
                    got = self.run_(argv, kind)
                    if kind not in who:
                        self.refused(got, "may not run " + argv[0])
                        self.assertEqual(calls, [])
                        continue
                    self.assertEqual(got[0], 0, got[3])
                    (name, args, given), = calls
                    self.assertEqual((name, args[0].kind, len(args), given), (func, kind, 1, kw))

    def test_every_kind_at_files(self):
        record.set_made_up(self.h, "files")
        for argv, module, func, _, who in NEW:
            calls = self.stub(module, **{func: 0 if module == "reading" else {"ok": True}})
            for kind in self.KINDS:
                if kind != "principal":
                    self.refused(self.run_(argv, kind), "record-files: the store is behind")
            self.assertEqual(calls, [], argv)

    def test_the_terminal_is_told_the_store_is_behind(self):
        """`of` in the JSON and the same words on stderr, of what reads; `seal-own` is refused before its attempt."""
        of = "the store, which is behind the notebook"
        for flag in ("files", "store"):
            record.set_made_up(self.h, flag)
            late = flag == "files"
            for argv, module, func, _, who in NEW:
                if "principal" not in who:
                    continue
                calls = self.stub(module, **{func: 0 if module == "reading" else {"ok": True}})
                with self.subTest(argv=argv, flag=flag):
                    code, js, _, err = self.run_(argv, who=TERMINAL)
                    if argv[0] == "seal-own" and late:
                        self.refused((code, js, _, err), "record-files: the store is behind")
                        self.assertEqual(calls, [])
                        continue
                    self.assertEqual(len(calls), 1)
                    reads = late and argv[0] in ("rows", "drawn", "reading")
                    self.assertEqual((code, err), (0, "of: %s\n" % of if reads else ""))
                    if argv[0] != "reading":
                        self.assertEqual(js, {"ok": True, **({"of": of} if reads else {})})

    def test_a_seal_at_files_leaves_no_line(self):
        from store import journal
        K.seed(self.h)
        record.set_made_up(self.h, "files")
        for name in ("q", "p"):
            with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as fh:
                fh.write("Made-up words of %s?" % name)
        was = len(list(journal.lines()))
        with mock.patch.object(roles, "scratch_file", lambda p, *a, **k: p):
            self.refused(self.run_(["seal-own", "--give-up", "s1"], who=TERMINAL), "no prediction is sealed")
        self.assertEqual(len(list(journal.lines())), was)

    def test_a_reading_at_files(self):
        """Its JSON object says it too; its other text and its exit stand as they are."""
        record.set_made_up(self.h, "files")
        of = "the store, which is behind the notebook"
        for text, want in (("made-up text\n", None), ("[1, 2]\n", None), ('{\n  "count": 2\n}\n', {"of": of, "count": 2}),
                           ('{"é": 1}\n', {"of": of, "é": 1})):
            def reading(actor, tool, args):
                print(text, end="")
                print("WARN made-up", file=sys.stderr)
                return 2
            self.put_module("reading", types.SimpleNamespace(reading=reading))
            code, _, out, err = self.run_(["reading", "crossing"], who=TERMINAL)
            self.assertEqual((code, err), (2, "WARN made-up\nof: %s\n" % of))
            self.assertEqual(out if want is None else json.loads(out), text if want is None else want)

        def refuses(actor, tool, args):
            raise roles.Refused("made up")
        self.put_module("reading", types.SimpleNamespace(reading=refuses))
        self.assertEqual(self.run_(["reading", "crossing"], who=TERMINAL)[3], "REFUSED made up\n")   # its first word

    def test_hidden_is_not_built(self):
        self.absent("rows", "draws", "reading", "seal_own", "admit")
        for argv, *_, who in NEW:
            self.refused(self.run_(argv, min(who)), "not-built: " + argv[0])

    def test_a_reading_s_exit_and_text_are_its_own(self):
        def reading(actor, tool, args):
            print("made-up text")
            return 2
        self.put_module("reading", types.SimpleNamespace(reading=reading))
        code, _, text, err = self.run_(["reading", "crossing"], "sitting")
        self.assertEqual((code, text, err), (2, "made-up text\n", ""))

    def test_a_module_s_own_usage(self):
        def reading(actor, tool, args):
            raise roles.Usage("no such option")
        self.put_module("reading", types.SimpleNamespace(reading=reading))
        code, js, _, err = self.run_(["reading", "shares", "--added"], "sitting")
        self.assertEqual((code, js["code"], err), (64, 64, "USAGE no such option\n"))

    def test_usage(self):
        for m in ("rows", "draws", "reading", "seal_own", "admit", "frozen", "switch"):
            self.stub(m)                                    # a form let through says not-built, exit 4
        for argv in (["rows"], ["rows", "line"], ["rows", "case", "a", "b"], ["rows", "case", "--al"],
                     ["drawn"], ["drawn", "t1", "--line", "L1"], ["drawn", "t1", "--from", "0"], ["reading"],
                     ["reading", "frontier"], ["seal-own"], ["seal-own", "--question", "q", "--prediction", "p"],
                     ["seal-own", "--give-up", "s1", "--read", "x"], ["seal-own", "--give", "s1"],
                     ["switch", "keys", "--mark", "--unmark"], ["switch", "keys", "--ma"],
                     ["switch", "revs", "save"], ["switch", "revs", "save", "f", "--helper", "h"],
                     ["switch", "revs", "compare", "f", "--node", "n"], ["switch", "revs", "save", "f", "--out", "o"],
                     ["switch", "revs", "save", "f", "--from", "1"], ["switch", "revs", "late", "--helper", "h"],
                     ["switch", "revs", "late", "--node", "n"],
                     ["switch", "revs", "late", "f", "--helper", "h", "--node", "n"],
                     ["switch", "revs", "late", "--helper", "h", "--helper", "i", "--node", "n"],
                     ["switch", "revs", "late", "--helper", "h", "--node", "n", "--out", "o", "--from", "2"],
                     ["switch", "revs", "late", "--helper", "h", "--node", "n", "--from", "0"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_(argv, who=TERMINAL)[0], 64)
        for argv in (["admit"], ["admit", "--n", "1"], ["admit", "--from", "f"], ["admit", "--n", "0", "--from", "f"],
                     ["admit", "--n", "x", "--from", "f"], ["admit", "--n", "1", "--from", "f", "--line", "L", "--new"]):
            self.assertEqual(self.run_(argv, "interview")[0], 64, argv)

    def test_the_reviewer_runs_revs_late_and_no_other_form(self):
        late = ["switch", "revs", "late", "--helper", "h1", "--node", "n1"]
        others = [argv for argv, *_ in FILLED if argv[0] == "switch" and argv[:3] != late[:3]]
        acts = next(a for a in commands()["switch"]._actions if isinstance(a, argparse._SubParsersAction)).choices
        self.assertEqual({a[1] for a in others}, set(acts))             # an act added later is asked of here too
        for m in ("switch", "flip", "ids", "carry"):
            self.stub(m)
        self.stub("discard", pending=None)
        self.stub("frozen", late={"ok": True})
        for flag in ("store", "files"):
            record.set_made_up(self.h, flag)
            self.assertEqual(self.run_(late, "reviewer", agent_id="a1")[0], 0)
            self.assertEqual(self.run_(late + ["--from", "2"], "reviewer")[0], 0)
            self.assertEqual(self.run_(late + ["--out", "f"], "reviewer")[0], 64)
            self.assertEqual(self.run_(late + ["--out", "f"], "sitting")[0], 0)
            for argv in others:
                with self.subTest(argv=argv, flag=flag):
                    self.refused(self.run_(argv, "reviewer"), "may not run switch")
            for kind in self.KINDS:
                if kind not in ("sitting", "reviewer", "principal"):
                    self.refused(self.run_(late, kind), "may not run revs-late")
                    self.refused(self.run_(["switch", "keys"], kind), "may not run switch")

    def test_helpers_a_module_does_not_take_are_not_built(self):
        def old(actor, act, file, home=None):
            return {"ok": True}
        self.put_module("frozen", types.SimpleNamespace(revs=old))
        self.assertEqual(self.run_(["switch", "revs", "save", "f"], "sitting")[0], 0)
        self.refused(self.run_(["switch", "revs", "save", "--helper", "h"], "sitting"), "not-built: switch revs save")

    def test_marks_with_no_store_here_are_the_terminal_s(self):
        self.stub("switch", keys={"ok": True})
        for argv in (["switch", "keys", "--mark"], ["switch", "keys", "--unmark"]):
            self.assertEqual(self.run_(argv, "sitting")[0], 0)
        os.rename(os.path.join(self.h, "store", "principal.db"), os.path.join(self.h, "store", "aside"))
        with open(os.path.join(self.h, "state.json"), "w") as fh:
            fh.write("{}")
        for argv in (["switch", "keys", "--mark"], ["switch", "keys", "--unmark"]):
            self.refused(self.run_(argv, "sitting"), "own shell")
            self.assertEqual(self.run_(argv, who=TERMINAL)[0], 0)
        self.assertEqual(self.run_(["switch", "keys"], "sitting")[0], 0)

    def test_done_left(self):
        from store import doc_rows
        with mock.patch.object(doc_rows, "done", lambda actor, id, home=None: {"ok": True, "id": id}):
            self.assertEqual(self.run_(["done", "i1"], "sitting")[1], {"ok": True, "id": "i1"})
            self.refused(self.run_(["done", "i1", "--left"], "sitting"), "not-built: done --left")
        seen = []
        with mock.patch.object(doc_rows, "done", lambda actor, id, left=False: seen.append(left) or {"ok": True}):
            self.assertEqual(self.run_(["done", "i1", "--left"], "sitting")[0], 0)
            self.assertEqual(self.run_(["done", "i1"], "dictate")[0], 0)
            for kind in ("dictate", "ai-work", "comparer", None):
                self.refused(self.run_(["done", "i1", "--left"], kind), "may not run done-left")
        self.assertEqual(seen, [True, False])

    def test_the_interview_reads_nothing_else(self):
        for argv in (["show", "alpha"], ["find", "alpha"], ["near", "alpha"], ["lines"]):
            self.refused(self.run_(argv, "interview"), "may not read")


class NoStore(Base):
    def test_a_lost_state_file_is_said(self):
        os.remove(os.path.join(self.h, "state.json"))
        for argv in (["show", "alpha"], ["write"], ["failed"], ["rows", "case"]):
            code, js, _, err = self.run_(argv, "sitting")
            self.assertEqual((code, js["ok"]), (2, False))
            self.assertTrue(err.startswith("STORE-FAIL RECORD-FAULT state-lost: "), (argv, err))

    def test_none_at_all(self):
        os.remove(os.path.join(self.h, "state.json"))
        os.rename(os.path.join(self.h, "store", "principal.db"), os.path.join(self.h, "store", "aside"))
        self.assertEqual(self.run_(["show", "alpha"], "sitting")[3], "STORE-FAIL no store here\n")

    def test_a_store_that_stands_keeps_its_own_words(self):
        with mock.patch.object(core, "open_store", side_effect=core.StoreFail("store unreadable: locked")), \
                mock.patch.object(record, "read", side_effect=record.RecordFault("store-unreadable", "made up")):
            self.assertEqual(self.run_(["show", "alpha"], "sitting")[3], "STORE-FAIL store unreadable: locked\n")


class Health(Base):
    def on(self, **got):
        self.where = []
        self.put_module("branch", types.SimpleNamespace(
            where=lambda home=None, cwd=None: self.where.append((home, cwd)) or dict(got)))
        return self.run_(["health"], "sitting")

    def test_without_the_module_as_it_was(self):
        self.absent("branch")
        code, js, _, err = self.run_(["health"], "sitting")
        want = dict(core.health(), actor=js["actor"])
        self.assertEqual((code, err, set(js)), (0, "", set(want)))
        self.assertNotIn("branch", js)

    def test_laid_over(self):
        code, js, text, err = self.on(branch="store", ok=True, store=True, key="same", fault=None, exit=0, said=None)
        self.assertEqual((code, err, js["branch"], js["key"], js["ok"], js["quick_check"]),
                         (0, "", "store", "same", True, "ok"))
        self.assertEqual(len(text.splitlines()), 1)
        self.assertFalse({"exit", "said"} & set(js))
        self.assertIn("actor", js)
        self.assertEqual(self.where, [(self.h, os.getcwd())])

    def test_the_branch_s_exit_with_every_field(self):
        code, js, text, err = self.on(branch="elsewhere", ok=True, key="same", exit=2, said="STORE-FAIL no store here")
        self.assertEqual((code, err), (2, "STORE-FAIL no store here\n"))
        self.assertEqual((js["branch"], js["code"], js["error"], js["readback"]),
                         ("elsewhere", 2, "STORE-FAIL no store here", True))
        self.assertEqual(len(text.splitlines()), 1)

    def test_a_sick_store_and_none(self):
        with mock.patch.object(core, "health", return_value={"ok": False, "quick_check": "made up"}):
            code, js, _, err = self.on(branch="files", ok=True, exit=0, said=None)
        self.assertEqual((code, js["ok"], js["branch"], js["quick_check"]), (2, False, "files", "made up"))
        self.assertTrue(err.startswith("STORE-FAIL health: "), err)
        with mock.patch.object(core, "health", side_effect=core.StoreFail("no store here")):
            code, js, _, err = self.on(branch="files", ok=False, store=False, exit=2, said=None)
        self.assertEqual((code, js["ok"], js["branch"], err), (2, False, "files", "STORE-FAIL no store here\n"))


class FromAFile(Base):
    """§9a: words that a shell would eat arrive letter for letter."""
    WORDS = "-it's \"so\" $(x) `y` = 1 \\\n\nand a second part"

    def setUp(self):
        super().setUp()
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        self.scratch = os.path.join(root, "made-up", "scratchpad")
        os.makedirs(self.scratch)

    def file(self, text, name="words.txt"):
        path = os.path.join(self.scratch, name)
        with open(path, "wb") as fh:
            fh.write(text if isinstance(text, bytes) else text.encode())
        return path

    def tools(self, body):
        d = tempfile.mkdtemp(dir=self.tmp)
        for name in cli.OPS:
            with open(os.path.join(d, name + ".py"), "w") as fh:
                fh.write("import argparse, json, sys\n" + body)
        p = mock.patch.object(cli, "TOOLS_DIR", d)
        p.start()
        self.addCleanup(p.stop)

    ECHO = "def main(argv):\n    print(json.dumps(argv))\n"

    def test_letter_for_letter_each_option_of_each_tool(self):
        self.tools(self.ECHO)
        f = self.file(self.WORDS + "\n")
        want = {"inplace": "text body situation verdict reason question title anchor",
                "lines": "sentence ground evidence by-user-word", "application": "what link note standing clause thesis",
                "predictions": "lesson price text"}
        self.assertEqual({k: set(v) for k, v in cli.FILED.items()}, {k: set(v.split()) for k, v in want.items()})
        import application
        self.assertEqual(set(cli.FILED["application"]), set(application.FIELDS))
        calls = self.stub("reading", reading=0)
        for name, options in cli.FILED.items():
            for o in options:
                for words in (["--%s-file" % o, f], ["--%s-file=%s" % (o, f)]):
                    argv = ([] if name == "predictions" else ["a"]) + words + ["--after", "b"]
                    code, js, _, err = self.run_((["reading", name] if name == "predictions" else ["ops", name]) + argv,
                                                 "sitting")
                    self.assertEqual(code, 0, err)
                    got = calls[-1][2]["args"] if name == "predictions" else js
                    self.assertEqual(got, argv[:-4 if len(words) == 2 else -3] + ["--%s=%s" % (o, self.WORDS),
                                                                                "--after", "b"])

    def test_one_newline_goes(self):
        self.tools(self.ECHO)
        for raw, want in (("a\n\n", "a\n"), ("a", "a"), ("a\r\n", "a\r"), (" a ", " a ")):
            self.assertEqual(self.run_(["ops", "inplace", "--text-file", self.file(raw)], "sitting")[1], ["--text=" + want])

    def test_the_real_tool_takes_them(self):
        """argparse gives the words back whole, a leading dash and a line break too."""
        self.tools("def main(argv):\n    p = argparse.ArgumentParser()\n    p.add_argument('--text')\n"
                   "    print(json.dumps(p.parse_args(argv).text))\n")
        for words in (self.WORDS, "--", "--text", "-h", "a\n-b"):
            self.assertEqual(self.run_(["ops", "inplace", "--text-file", self.file(words)], "sitting")[1], words)

    def test_an_anchor_twice(self):
        self.tools(self.ECHO)
        a, b = self.file("one", "a"), self.file("two", "b")
        self.assertEqual(self.run_(["ops", "inplace", "--anchor-file", a, "--anchor-file", b], "sitting")[1],
                         ["--anchor=one", "--anchor=two"])

    def test_refused(self):
        self.tools(self.ECHO)
        good = self.file("marrow words", "good")
        os.symlink(good, os.path.join(self.scratch, "link"))
        os.mkdir(os.path.join(self.scratch, "dir"))
        os.symlink(os.path.join(self.scratch, "dir"), os.path.join(self.scratch, "way"))
        self.file("marrow words", "dir/in")
        os.link(self.file("marrow words", "two-names"), os.path.join(self.scratch, "other-name"))
        os.mkfifo(os.path.join(self.scratch, "pipe"))
        outside = os.path.join(self.tmp, "outside")
        shutil.copyfile(good, outside)
        n = self.file("", "empty"), self.file("\n", "newline"), self.file(b"\xff", "bytes")
        for f in [os.path.join(self.scratch, x) for x in ("link", "dir", "way/in", "two-names", "pipe", "none")] + [
                outside, "", "-", os.path.join(self.scratch, "..", "..", "x")] + list(n):
            for argv in (["ops", "inplace", "--text-file", f], ["intend", "--from", f], ["withdraw", "a1", "--from", f]):
                with self.subTest(argv=argv):
                    code, _, text, err = self.run_(argv, "sitting")
                    self.assertEqual(code, 64, err)
                    self.assertIn("--from: " if argv[0] != "ops" else "--text-file: ", err)
                    self.assertFalse(len(f) > 1 and f in err + text)
                    self.assertNotIn("marrow", err + text)
        for more in (["--text", "x"], ["--text=x"], ["--te", "x"], ["--text-file", good]):
            for argv in (["--text-file", good] + more, more + ["--text-file", good]):
                code, _, text, err = self.run_(["ops", "inplace"] + argv, "sitting")
                self.assertEqual(code, 64, argv)
                self.assertIn("--text-file", err)
                self.assertNotIn(good, err + text)
        for argv in (["ops", "lines", "--text-file", good], ["ops", "inplace", "--bogus-file", good],
                     ["ops", "inplace", "--text-file"], ["ops", "relink", "--text-file", good],
                     ["reading", "shares", "--text-file", good]):
            code, _, text, err = self.run_(argv, "sitting")
            self.assertEqual(code, 64, argv)
            self.assertNotIn(good, err + text)

    def test_a_tool_s_refusal_says_none_of_the_words(self):
        self.tools("def main(argv):\n    p = argparse.ArgumentParser(prog='made-up')\n    p.parse_args(argv)\n")
        code, _, text, err = self.run_(["ops", "inplace", "--text-file", self.file(self.WORDS)], "sitting")
        self.assertEqual(code, 2)
        self.assertIn("unrecognized arguments: --text=(the file's words)", err)
        self.assertNotIn("second part", err + text)
        self.tools("def main(argv):\n    sys.stderr.write('REFUSED %r\\n' % argv[0][7:])\n    return 1\n")
        self.assertEqual(self.run_(["ops", "inplace", "--text-file", self.file("a\nb's")], "sitting")[3],
                         "REFUSED \"(the file's words)\"\n")

    LONG = 'quagga walks by the "made-up" hedge in the *long* rain,\nand then über alles it rests\u2014twice'
    TOLD = ("'%s'" % LONG[:60], repr(LONG[:33]), " ".join(LONG.split()), LONG.replace("*", ""), json.dumps(LONG[9:70]),
            json.dumps(LONG, ensure_ascii=False), repr(LONG.split()), LONG.upper(), LONG.replace("*long*", "<b>long</b>"),
            LONG.replace('"', "&quot;"), "%r..." % LONG[:9], "'%s'" % LONG[7:15], ascii(LONG), LONG[-30:])

    def left(self, said):
        """The longest run of letters of `said` that LONG holds, the mark that stands for the words apart."""
        def bare(t):
            return "".join(c for c in t.casefold() if c.isalnum())
        s, w = [bare(p) for p in said.split(cli.THE_WORDS)], bare(self.LONG)
        return max((j - i for p in s for i in range(len(p)) for j in range(i, len(p) + 1) if p[i:j] in w), default=0)

    def test_the_words_cut_folded_or_quoted_anew(self):
        for said in self.TOLD:
            with self.subTest(said=said):
                got = cli.none_of([self.LONG], "REFUSED the block no longer stands: %s (block b1)\n" % said)
                self.assertTrue(got.startswith("REFUSED the block no longer stands: "), got)
                self.assertTrue(got.endswith(" (block b1)\n"), got)
                self.assertLess(self.left(got[36:-12]), 7, got)

    def test_a_tool_s_own_words_stand(self):
        for words, said in ((["no"], "nothing is not known here"), (["a hedge"], "hedges: 'text' is no heading"),
                            ([self.LONG], "USAGE one of --text and --body, by 'b1'"), ([""], "x"), (["--"], "a-b")):
            self.assertEqual(cli.none_of(words, said), said)

    def test_a_tool_s_cut_anchor(self):
        """By the command: a tool that says `anchor[:60]`, as tools/hypo/inplace.py does; and one that raises it."""
        a = self.file(self.LONG, "a")
        self.tools("def main(argv):\n    sys.stderr.write('REFUSED no longer: %r\\n' % argv[0][9:][:60])\n    return 1\n")
        code, _, text, err = self.run_(["ops", "inplace", "--anchor-file", a], "sitting")
        self.assertEqual((code, err), (1, "REFUSED no longer: '(the file's words) '\n"))      # the cut ends at a blank
        self.tools("from store.roles import Refused\ndef main(argv):\n    raise Refused('no longer: %r' % argv[0][9:][:60])\n")
        code, _, text, err = self.run_(["ops", "inplace", "--anchor-file", a], "sitting")
        self.assertEqual(code, 4)
        self.assertNotIn("quagga", err + text)
        self.assertIn("no longer", err)

    def test_intend_and_withdraw(self):
        from store import doc_rows
        f, seen = self.file(self.WORDS + "\n"), []
        with mock.patch.object(doc_rows, "intend", lambda a, what: seen.append(what) or {"ok": True}), \
                mock.patch.object(core, "withdraw", lambda i, why, a: seen.append((i, why)) or {"ok": True}):
            for argv in (["intend", "--from", f], ["withdraw", "a1", "--from", f], ["withdraw", "--from", f, "a1"],
                         ["intend", "x"], ["withdraw", "a1", "y"]):
                self.assertEqual(self.run_(argv, "sitting")[0], 0, argv)
            for argv in (["intend", "x", "--from", f], ["withdraw", "a1", "y", "--from", f], ["withdraw", "a1"]):
                self.assertEqual(self.run_(argv, "sitting")[0], 64, argv)
        self.assertEqual(seen, [self.WORDS, ("a1", self.WORDS), ("a1", self.WORDS), "x", ("a1", "y")])

    def test_a_new_file(self):
        there = self.file("x")
        self.assertEqual(roles.scratch_file(there), there)
        self.assertEqual(roles.scratch_file(there + ".new", new=True), there + ".new")
        os.symlink(there + ".none", there + ".link")
        os.mkfifo(there + ".pipe")
        for path in (self.scratch, there + ".pipe", there + ".link"):       # each read as text fails too: asked here alone
            self.assertRaises(roles.Refused, roles.scratch_file, path)
        for path in (there, there + ".link", os.path.join(self.scratch, "no-dir", "x"), os.path.join(self.tmp, "x")):
            with self.assertRaises(roles.Refused) as cm:
                roles.scratch_file(path, new=True)
            self.assertNotIn(path, str(cm.exception))


class HelpersAtFiles(Base):
    """§6: at `files` a helper gets nothing of the store, which is behind."""
    # what goes on there, and why
    NAMED = {"board": "its rows are not carried: it reads the board file there",
             "inhand": "as the board", "progress": "as the board", "reach": "as the board", "smoke": "as the board",
             "health": "says how the store is, no row of it", "init-check": "asks for a store, reads none",
             "switch": "`revs late` alone: it asks for its own line's row, and lifts a fetch's text, not the store's"}
    # forms of a command that takes words; every other is asked bare
    FORMS = {"board": ["board status"], "inhand": ["inhand list %(d)s"], "show": ["show alpha", "show alpha --whole"],
             "find": ["find alpha"], "write": ["write --from %(f)s", "write --from -", "write"], "near": ["near alpha"],
             "names": ["names p1"], "rows": ["rows case", "rows case c1"], "drawn": ["drawn t1", "drawn --line L1"],
             "reading": ["reading shares", "reading hinges"], "view": ["view both all --out %(f)s"],
             "switch": ["switch revs late --helper h1 --node n1", "switch check", "switch flip"],
             "role": ["role sitting"], "withdraw": ["withdraw a1 x"], "undo": ["undo 1"],
             "draft-question": ["draft-question L1 aim"], "verdict": ["verdict x leak"], "answer": ["answer t1"],
             "draw": ["draw t1"], "seal-turn": ["seal-turn reader --question %(f)s"], "project": ["project ordo d"],
             "inbox": ["inbox add %(f)s"], "intend": ["intend x"], "done": ["done i1"], "grade": ["grade c1"],
             "open-seal": ["open-seal s1 --answer %(f)s"], "opened-seal": ["opened-seal s1"],
             "seal-own": ["seal-own --give-up s1"], "ops": ["ops lines list"], "compare": ["compare a b"],
             "export": ["export --out %(f)s"]}

    def test_every_helper_kind_by_what_its_gate_admits(self):
        gate = load("kind-bash-gate")
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        d = os.path.join(root, "made-up", "scratchpad")
        os.makedirs(d)
        f = os.path.join(d, "ops.json")
        with open(f, "w") as fh:
            json.dump({"ops": []}, fh)
        record.set_made_up(self.h, "files")
        ran, unlisted = set(), []
        for kind in gate.CONFINED:
            for cmd in commands():
                for form in self.FORMS.get(cmd, [cmd]):
                    words = form % {"d": d, "f": f}
                    said = gate.decide({"agent_type": "principal:" + kind, "tool_name": "Bash", "cwd": self.tmp,
                                        "tool_input": {"command": "principal " + words}}, os.environ, "principal")
                    if said:
                        continue
                    if cmd in self.NAMED:
                        self.assertTrue(cmd != "switch" or (kind, words.split()[:3]) == ("reviewer", ["switch", "revs", "late"]))
                        continue
                    code, _, _, err = self.run_(words.split(), kind, agent_id="a1")
                    ran.add(cmd)
                    if code != 4 or "record-files: " not in err:
                        unlisted.append((kind, words, code, err))
        self.assertEqual(unlisted, [])
        self.assertLessEqual({"write", "show", "find", "check"}, ran)       # the gate was asked in its own forms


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
        with mock.patch.object(core, "health", side_effect=lambda home=None: {"ok": True}):
            code, js, _, err = self.run_(["health"], "sitting")     # it answers, and says that the record is not to be told
        self.assertEqual((code, js["branch"], js["ok"], js["store"]), (2, "untold", True, True))
        self.assertTrue(js["fault"].startswith("RECORD-FAULT differs"), js)
        self.assertTrue(err.startswith("STORE-FAIL RECORD-FAULT differs"), err)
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


class ABodyNoObject(Base):
    """A row the graph is made with whose body is no JSON object: each command that makes the graph refuses, exit 4, and says
    which row; none of the row's words, no file, no traceback. A `row` op writes no such row."""
    BODIES = ("[1,2]", "not json", "null", "3", '"umbrellas"', "[" * 100000, '{"umbrellas": "\\ud800"}')

    def put(self, table, row):
        with contextlib.closing(sqlite3.connect(paths.db(self.h))) as c, c:
            c.execute("INSERT OR REPLACE INTO %s(%s) VALUES(%s)" % (table, ", ".join(row), ", ".join("?" * len(row))), tuple(row.values()))

    def test_the_graph_s_top_row(self):
        record.set_made_up(self.h, "store")
        K.seed(self.h)
        to = os.path.join(self.tmp, "g.json")
        for body in self.BODIES:
            self.put("doc", {"owner": core.DEFAULT_OWNER, "kind": "graph", "id": "top", "body": body, "seq": 1})
            for argv, as_ in ((["export", "--out", to], {"who": TERMINAL}), (["reading", "shares"], {"kind": "sitting"}),
                              (["reading", "crossing"], {"kind": "sitting"}), (["ops", "lines", "order", "--at", "2026-01-02T00:00:00Z"], {"kind": "sitting"}),
                              (["ops", "lines", "check"], {"kind": "sitting"})):
                with self.subTest(body=body[:14], argv=argv[:3]):
                    code, _js, out, err = self.run_(argv, **as_)
                    self.assertEqual(code, 4, err)
                    self.assertRegex(err, "^REFUSED:? shape: doc graph/top, .* is not a JSON object")
                    self.assertNotIn("umbrellas", out + err)
                    self.assertFalse(os.path.exists(to))
        self.put("doc", {"owner": core.DEFAULT_OWNER, "kind": "graph", "id": "top", "body": '{"artifact": 3}', "seq": 1})
        self.assertNotEqual(self.run_(["reading", "shares"], "sitting")[0], 4)
        self.assertEqual(self.run_(["export", "--out", to], who=TERMINAL)[0], 0)
        with open(to, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["artifact"], 3)

    def test_a_line_s_body_and_an_override_s(self):
        """The lines' own read goes on over the others, the row named as a fault; an override that is none is refused."""
        record.set_made_up(self.h, "store")
        for body in ("[1,2]", "null", "3", '"umbrellas"'):   # the table takes JSON alone
            with self.subTest(line=body):
                self.put("line", {"owner": core.DEFAULT_OWNER, "id": "bad", "body": body, "state": "open", "seq": 1})
                code, _js, out, err = self.run_(["ops", "lines", "check"], "sitting")
                self.assertEqual(code, 1, err)
                self.assertRegex(out, "(?m)^ERROR bad is not an object")
                self.assertNotIn("umbrellas", out + err)
        for body in self.BODIES:
            with self.subTest(override=body[:14]):
                self.put("doc", {"owner": core.DEFAULT_OWNER, "kind": lines.OVERRIDE_KIND, "id": "o1", "body": body, "seq": 1})
                code, _js, out, err = self.run_(["ops", "lines", "report"], "sitting")
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(err, "REFUSED: the store's override 1 is not an override\n")

    def test_no_row_op_writes_the_top_row(self):
        for kind in ("sitting", "principal"):
            who = TERMINAL if kind == "principal" else K.actor(kind)
            with self.assertRaisesRegex(core.Refused, "^doc kind graph has its own path"):
                core.write([{"op": "row", "table": "doc", "key": {"kind": "graph", "id": "top"}, "fields": {"body": "[1]"}}], who,
                           home=self.h)


class Rights(Base):
    USER = {"user", "tradition"}
    ROWS = {
        "sitting": (USER, {"line_round", "line", "page_doc", "case", "case_node", "intent", "doc", "owed",
                           "report", "job"}),
        "dictate": (USER, {"user", "line", "line_round", "case", "case_node", "owed"}),
        "anticipate": (USER, {"user", "line", "line_round", "case", "case_node", "owed"}),
        "recorder": (USER, {"user", "line_round", "case", "case_node"}),
        "carry": (set(), {"job", "doc"}),
        "comparer": (USER | {"ai", "both"}, {"line_round", "proposal", "report"}),
        "reviewer": (USER | {"ai", "both"}, {"line_round", "proposal", "report"}),
        "interview": (set(), set()),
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
                    "draw", "seal-turn", "verdict", "project", "inbox", "intend", "done", "grade", "seal-own", "admit"):
            self.assertEqual(roles.write_act([cmd, "x"]), "journaled", cmd)
        for cmd in ("init", "backup", "page-word", "board", "inhand", "progress", "reach", "smoke", "switch"):
            self.assertEqual(roles.write_act([cmd]), "alone", cmd)
        for act in ("freeze", "unfreeze", "machine", "flip", "flip-back", "discard", "put-back", "carry", "line", "revs", "keys"):
            self.assertEqual(roles.write_act(["switch", act]), "alone", act)
        self.assertEqual(roles.write_act(["switch", "carry", "--check"]), "alone")
        self.assertIsNone(roles.write_act(["switch", "check", "--hours", "2"]))
        said = ["first-import", "--confirmed-in-chat", "a-host"]
        self.assertEqual(roles.write_act(said + ["--jobs", "j"]), "journaled")
        self.assertEqual(roles.write_act(said + ["--jobs=j"]), "journaled")
        for more in ([], ["--plan", "f"], ["--clean"], ["--capture-open"], ["--capture-check"]):
            self.assertEqual(roles.write_act(said + more), "alone", more)
        for words in ([], ["show", "write"], ["health"], ["init-check"], ["check"], ["ops", "lines"], ["export"],
                      ["view"], ["measure"], ["rows"], ["drawn"], ["reading"], ["no-such"]):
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
