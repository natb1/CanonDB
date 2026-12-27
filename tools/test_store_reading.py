"""`principal reading` (store/reading.py): each old tool over a private export of its sides, the same bytes and exit as
the tool run by hand on a graph with the other side taken out. Made-up data and temporary homes only."""

import contextlib
import io
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import store_testkit as kit
from hypo import residue
from store import core, paths, reading, roles, transfer

HERE = os.path.dirname(os.path.abspath(__file__))
PLANT = "zebrafold"                                      # in every id, title, cue and project of the machine's side
ALL = ("shares", "residue", "divergence", "crossing", "digest", "predictions", "gaps", "hinges", "again")
OPEN = ("shares", "residue", "divergence", "crossing", "digest")
CASES = ("sitting", "anticipate", "dictate", "consult", "bootstrap", "comparer", "reviewer", "principal")
HINGED = ("model: %s · harness: a clean turn with no tools, over the line's packet · "
          "canon: the line L1 before question 1")
SLOW = """
import sys, time
sys.path.insert(0, %r)
import store_testkit as kit
from store import reading
def slow(name):
    print("up", file=sys.__stdout__, flush=True)
    for _ in range(600):                 # a signal just before one long sleep would wait for its end
        time.sleep(0.1)
reading._tool = slow
sys.exit(reading.reading(kit.actor("sitting"), "shares"))
"""


def said(kind, tool, *args):
    """(stdout, stderr, exit) of a reading."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = reading.reading(kit.actor(kind), tool=tool, args=list(args))
    return out.getvalue(), err.getvalue(), code


class Base(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.home = kit.home(self)
        kit.seed(self.home)
        self.tmp = tempfile.mkdtemp(prefix="reading-kit-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)                               # no checkout, no notebook file

    def sql(self, *statements):
        c = sqlite3.connect(paths.db(self.home))
        with c:
            for s in statements:
                c.execute(*((s,) if isinstance(s, str) else s))
        c.close()

    def fill(self):
        """The seed's rows given all a graph file holds, notes, a second project whose entry cannot be met, and the
        machine's side joined to the user's by an edge, all its words planted."""
        self.sql(
            "UPDATE node SET body='a body', state='held', pressure='0', kind=CASE root WHEN 1 THEN 'root' ELSE"
            " 'definitional' END, answerer=CASE side WHEN 'user' THEN 'principal' WHEN 'ai' THEN 'ai' END,"
            " party=CASE side WHEN 'tradition' THEN 'an old party' END, extra=json_object('tab', 'tab-' || id)",
            "UPDATE node SET pressure='2' WHERE id='beta'",
            "UPDATE thesis SET state='held'",
            "UPDATE edge SET title='a clause', cue='a cue'",
            "UPDATE edge SET relation='support' WHERE kind='tradition'",
            "UPDATE node SET project='p2', extra=json_set(extra, '$.hinge', json_object('end', 'an end')) WHERE id='gamma'",
            "UPDATE node SET project='%s-p' WHERE side='ai'" % PLANT,
            "UPDATE node SET id='%s-' || id, question='%s asks' WHERE side='ai'" % (PLANT, PLANT),
            "UPDATE thesis SET title='%s', text='%s says', state='in thread' WHERE node IN"
            " (SELECT rid FROM node WHERE side='ai')" % (PLANT, PLANT),
            "INSERT INTO edge(src, thesis, kind, dst, relation, title, cue, ord) SELECT a.rid, 0, 'term', b.rid, '',"
            " '%s', '%s', 9 FROM node a, node b WHERE a.id='alpha' AND b.id='%s-ai-one'" % (PLANT, PLANT, PLANT),
            "INSERT INTO project(owner, id, ord) VALUES('%s', '%s-p', 0), ('%s', 'p1', 1), ('%s', 'p2', 2)"
            % (core.DEFAULT_OWNER, PLANT, core.DEFAULT_OWNER, core.DEFAULT_OWNER))
        note = residue.compose("a thing left open", residue.KIND[0], "user", "a made-up case", "at the next one")
        unmet = "divergence: the clause cannot be met · action: ask · whose: user · price: beta · budget: none"
        for node, ord_, body in (("beta", 0, note), ("alpha", 0, note.replace("a thing", "another thing")), ("gamma", 0, unmet)):
            self.sql(("INSERT INTO item(node, kind, ord, body) SELECT rid, 'note', ?, ? FROM node WHERE id=?",
                      (ord_, json.dumps({"section": "thesis", "body": body}), node)))
        self.sql(("INSERT INTO item(node, kind, ord, body) SELECT rid, 'definition', 0, ? FROM node WHERE id='alpha'",
                  (json.dumps({"word": "errand", "body": "a walk with an end", "question": PLANT + "-ai-one"}),)))

    def by_hand(self, side="user"):
        """graph.json: the whole export, the rows of the other side taken out here and not by the store's code."""
        path = os.path.join(self.tmp, "graph.json")
        transfer.export_graph(path)
        with open(path, encoding="utf-8") as fh:
            G = json.load(fh)
        c = sqlite3.connect(paths.db(self.home))
        machine = {i for i, in c.execute("SELECT id FROM node WHERE side='ai'")}
        c.close()

        def out(i):
            return (i in machine) == (side == "user")
        G["questions"] = [q for q in G["questions"] if not out(q["id"])]
        for q in G["questions"]:
            for t in q["theses"]:
                for key in ("terms", "mentions", "traditions"):
                    t[key] = [e for e in t[key] if not out(e["to"])]
            for d in q.get("definitions", []):
                if out(d.get("question", "alpha" if side == "user" else PLANT)):
                    d.pop("question", None)
        if "projects" in G:
            G["projects"] = [p for p in G["projects"] if p.startswith(PLANT) != (side == "user")]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(G, fh)
        return path

    def tool(self, name, *args):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, name + ".py"), *args], capture_output=True,
                              text=True, cwd=self.tmp)
        return done.stdout, done.stderr, done.returncode

    def left(self):
        top = os.path.join(self.home, "switch")
        return os.listdir(top) if os.path.isdir(top) else []


class SameAsByHand(Base):
    FORMS = (("shares",), ("shares", "--price", "beta,gamma"), ("shares", "--propose"), ("shares", "--project", "p2"),
             ("shares", "--price", "nowhere"),
             ("residue",), ("residue", "--by-share"), ("residue", "--json", "--by-share"), ("residue", "--project=p1"),
             ("divergence",), ("divergence", "--project", "p1"), ("crossing",), ("crossing", "--project", "p2"),
             ("digest", "--project", "p1"), ("digest", "--project", "nowhere"), ("digest",))

    def check(self, forms, side="user"):
        path, got = self.by_hand(side), {}
        for name, *args in forms:
            mode = {"residue": ["list"], "divergence": ["list"], "hinges": ["unjustified"]}.get(name, [])
            got[(name, *args)] = mine = said("comparer", name, *args)
            self.assertEqual(mine, self.tool(name, *mode, path, *args), (name, args))
            self.assertEqual(self.left(), [])
        return got

    def test_the_seed_as_it_is(self):
        """Its rows lack what a graph file needs: the tool complains, in the same words, and names no machine's node."""
        got = self.check([(t,) for t in OPEN])
        for out, err, code in got.values():
            self.assertEqual((out, code), ("", 1))
            self.assertIn("ERROR shape: ", err)
            self.assertNotIn("ai-", err)
        self.assertIn("(ai-one)", self.check([("hinges",)], "ai")[("hinges",)][1])

    def test_the_user_side_tools(self):
        self.fill()
        got = self.check(self.FORMS)
        for form, (out, err, code) in got.items():
            self.assertNotIn(PLANT, out + err, form)
            self.assertNotIn("ERROR shape", err)
        self.assertEqual(got[("crossing",)][2], 2)               # a finding, passed on
        self.assertEqual(got[("crossing", "--project", "p2")][2], 0)
        self.assertEqual(got[("digest", "--project", "nowhere")][2], 1)
        self.assertIn("beta", got[("shares",)][0])
        self.assertIn("share ", got[("residue", "--by-share")][0])   # the first project is the user's: not rootless
        self.assertIn("a thing left open", got[("residue",)][0])
        self.assertIn("errand", got[("digest", "--project", "p1")][0])

    def test_hinges(self):
        self.fill()
        self.sql(("UPDATE node SET extra=json_set(extra, '$.hinge', json(?)) WHERE id=?", (json.dumps(
            {"question": "that rain falls (unjustified; came in by L1/1)", "thesis": HINGED % "m"}), PLANT + "-ai-one")))
        out, err, code = self.check([("hinges",)], "ai")[("hinges",)]
        self.assertEqual(([h["words"] for h in json.loads(out)], code), (["that rain falls"], 0))
        self.assertIn("1 unjustified", err)

    def test_one_text_whoever_asks(self):
        self.fill()
        for tool in OPEN:
            self.assertEqual(len({said(k, tool) for k in CASES}), 1, tool)

    def test_a_planted_node_moves_nothing(self):
        self.fill()
        before = {t: said("sitting", t) for t in OPEN}
        self.sql("INSERT INTO node(owner, id, side, project, kind, state, pressure, question, body, answerer, extra)"
                 " VALUES('%s', 'aaa-%s', 'ai', 'p1', 'root', 'held', '9', '%s', 'b', 'ai', '{\"tab\": \"t\"}')"
                 % (core.DEFAULT_OWNER, PLANT, PLANT),
                 "INSERT INTO edge(src, thesis, kind, dst, title, ord) SELECT a.rid, 0, 'term', b.rid, 'x', 3 FROM node a,"
                 " node b WHERE a.id='beta' AND b.id='aaa-%s'" % PLANT)
        self.assertEqual({t: said("sitting", t) for t in OPEN}, before)

    def test_a_withdrawn_node_carries_no_share(self):
        self.fill()
        self.sql("UPDATE node SET state='withdrawn' WHERE id='beta'")
        self.assertNotIn("beta", said("sitting", "shares")[0])
        self.assertNotIn("a thing left open", said("sitting", "residue")[0])


class ManyEntries(Base):
    """A raiser withdrawn leaves its child an entry of its project: the share codes differ there, and it is said."""
    WEIGH = (("shares",), ("shares", "--price", "beta"), ("shares", "--propose"), ("residue", "--by-share"),
             ("digest", "--project", "p1"))
    NOT = (("residue",), ("divergence",), ("crossing",))

    def orphan(self):
        """alpha raises mid, mid raises aa-kid; mid withdrawn. Over what `fill` made."""
        for i, (nid, state) in enumerate((("mid", "withdrawn"), ("aa-kid", "held"))):
            self.sql("INSERT INTO node(owner, id, side, project, kind, state, pressure, question, body, answerer, extra, ord)"
                     " VALUES('%s', '%s', 'user', 'p1', 'definitional', '%s', '0', 'q %s', 'b-%s', 'principal',"
                     " '{\"tab\": \"t-%s\"}', %d)" % (core.DEFAULT_OWNER, nid, state, nid, nid, nid, 90 + i))
        self.sql("INSERT INTO thesis(node, ord, title, text, state, assent, side) SELECT rid, 0, 't', 'x', 'held', 'none',"
                 " 'user' FROM node WHERE id='mid'",
                 *("INSERT INTO edge(src, thesis, kind, dst, title, ord) SELECT a.rid, 0, 'term', b.rid, 'x', 7 FROM node a,"
                   " node b WHERE a.id='%s' AND b.id='%s'" % e for e in (("alpha", "mid"), ("mid", "aa-kid"))))

    def test_what_ops_lines_says(self):
        self.fill()
        for form in self.WEIGH:
            self.assertNotIn("WARN", said("sitting", *form)[1], form)
        self.orphan()
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "store", "cli.py"), "ops", "lines", "order",
                               "--at", "2026-12-27T00:00:00Z"], capture_output=True, text=True,
                              env=kit.call(self.home, "sitting"), cwd=self.tmp)
        warn = [ln for ln in done.stderr.splitlines() if ln.startswith("WARN ") and " entries " in ln]
        self.assertEqual(len(warn), 1, done.stderr)
        self.assertIn("the project p1 has 2 entries (aa-kid, alpha)", warn[0])
        for form in self.WEIGH:
            self.assertEqual(said("sitting", *form)[1].splitlines()[0], warn[0], form)       # word for word
        for form in self.NOT:
            self.assertNotIn("WARN", said("sitting", *form)[1], form)

    def test_no_share_moves(self):
        self.fill()
        self.orphan()
        path = self.by_hand()
        with open(path, encoding="utf-8") as fh:
            G = json.load(fh)
        G["questions"] = [q for q in G["questions"] if q["id"] != "mid"]
        for q in G["questions"]:
            for t in q["theses"]:
                t["terms"] = [e for e in t["terms"] if e["to"] != "mid"]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(G, fh)
        out, _, code = said("sitting", "shares")
        self.assertEqual((out, code), self.tool("shares", path)[::2])
        self.assertIn("aa-kid", out)


class GapsTest(Base):
    def setUp(self):
        super().setUp()
        for c in (["init", "-q"], ["remote", "add", "origin", "https://github.com/made/up.git"]):
            subprocess.run(["git", *c], check=True)
        for name in ("one.py", "two.py"):
            open(name, "w").close()
        subprocess.run(["git", "add", "one.py", "two.py"], check=True)
        link = "https://github.com/made/up/blob/main/%s"
        for i, (node, link_) in enumerate((("alpha", link % "one.py"), ("ai-one", "not yet written"), ("beta", None),
                                           ("gamma", link % "two.py"))):
            self.sql(("INSERT INTO application(node, thesis, ord, name, link) SELECT rid, 0, ?, ?, ? FROM node WHERE id=?",
                      (i, link_ and "app-%d" % i, link_, node)))
        self.sql("UPDATE node SET state='withdrawn' WHERE id='gamma'")

    def test_the_applications_against_the_checkout(self):
        apps = [{"tab": "alpha", "name": "app-0", "link": "https://github.com/made/up/blob/main/one.py"},
                {"tab": "beta", "name": "", "link": ""}, {"tab": "ai-one", "name": "app-1", "link": "not yet written"}]
        path = os.path.join(self.tmp, "apps.json")
        with open(path, "w") as fh:
            json.dump(apps, fh)
        for args in ([], ["--repo", "made/up"], ["--repo=other/one"]):
            self.assertEqual(said("bootstrap", "gaps", *args), self.tool("gaps", path, *args), args)
            self.assertEqual(self.left(), [])
        out = said("bootstrap", "gaps")[0]
        self.assertRegex(out, r"alpha +app-0 +present")
        self.assertIn("files nothing accounts for: 1\n  two.py", out)    # a withdrawn node's application accounts for none

    def test_repo_is_a_name_and_no_path(self):
        for value in ("/srv/x", "../up", "./up", "made/..", "a/b/c", "made", "made/up/"):
            with self.assertRaises(roles.Usage, msg=value) as cm:
                said("bootstrap", "gaps", "--repo", value)
            self.assertNotIn(value, str(cm.exception))

    def test_no_checkout_is_said(self):
        shutil.rmtree(".git")
        with mock.patch.dict(os.environ, GIT_CEILING_DIRECTORIES=os.path.dirname(self.tmp)):
            with self.assertRaisesRegex(core.StoreFail, "gaps: the tool failed .*checkout"):
                said("bootstrap", "gaps")
        self.assertEqual(self.left(), [])


class AgainTest(Base):
    def setUp(self):
        super().setUp()
        self.fill()
        for nid, model in (("ai-one", "older"), ("ai-two", "today's")):
            self.sql(("UPDATE node SET state='in thread', extra=json_set(extra, '$.hinge', json(?)) WHERE id=?",
                      (json.dumps({"thesis": HINGED % model}), PLANT + "-" + nid)))
        self.sql("DELETE FROM thesis WHERE node=(SELECT rid FROM node WHERE id='%s-ai-root')" % PLANT)
        for i, (kind, kept, model) in enumerate((("answer", 1, "older"), ("answer", 1, "today's"), ("answer", 0, "unkept"),
                                                 ("seal", 1, "a seal's"))):
            self.turn(i, kind, kept, {"model": model})

    def turn(self, seq, kind, kept, meta):
        self.sql(("INSERT INTO turn(id, kind, kept, draw_index, seq, meta) VALUES(?, ?, ?, 1, ?, ?)",
                  ("t%d" % seq, kind, kept, seq, json.dumps(meta))))

    def test_an_older_model_is_due_and_todays_is_not(self):
        out, err, code = said("comparer", "again")
        self.assertEqual(out, "%s-ai-one  model: older, now today's\n" % PLANT)
        self.assertEqual((err, code), ("model: today's · canon_unread: 2\n", 0))
        self.assertEqual(self.left(), [])

    def test_the_model_named(self):
        out = said("comparer", "again", "--model", "older")[0]
        self.assertEqual(out, "%s-ai-two  model: today's, now older\n" % PLANT)
        self.assertEqual(len(said("comparer", "again", "--model=newer")[0].splitlines()), 2)

    def test_a_project(self):
        self.sql("UPDATE node SET project='other' WHERE id='%s-ai-one'" % PLANT)
        self.assertEqual(said("comparer", "again", "--project", PLANT + "-p")[:2],
                         ("", "nothing is due again\nmodel: today's · canon_unread: 1\n"))
        self.assertEqual(said("comparer", "again", "--project", "nowhere"), ("", "ERROR no question of project nowhere\n", 1))

    def test_the_checkouts_own_project_hides_none(self):
        os.mkdir(".principal")
        with open(".principal/notebook.json", "w") as fh:
            json.dump({"project": "p1"}, fh)
        self.assertIn("ai-one", said("comparer", "again")[0])

    def test_no_model_known_is_refused(self):
        self.turn(9, "answer", 1, {})
        with self.assertRaisesRegex(roles.Refused, "no-model: the newest kept answer names no model"):
            said("comparer", "again")
        self.sql("DELETE FROM turn")
        with self.assertRaisesRegex(roles.Refused, "no-model: no answer is kept"):
            said("comparer", "again")
        self.assertEqual(said("comparer", "again", "--model", "older")[2], 0)
        self.assertEqual(self.left(), [])


class FrontTest(Base):
    def test_who(self):
        may = {**{t: CASES for t in OPEN}, "predictions": ("sitting", "principal"), "gaps": ("bootstrap", "principal"),
               **{t: ("comparer", "reviewer", "bootstrap", "principal") for t in ("hinges", "again")}}
        self.assertEqual(set(may), set(ALL))
        with mock.patch.object(reading, "_run", return_value=0), mock.patch.object(
                reading.importlib, "import_module", return_value=types.SimpleNamespace(run=lambda *a, **k: 0)):
            for tool in ALL:
                for kind in CASES:
                    if kind in may[tool]:
                        self.assertEqual(said(kind, tool)[2], 0)
                    else:
                        with self.assertRaisesRegex(roles.Refused, "^not-yours: reading %s$" % tool):
                            said(kind, tool)
                for kind in sorted(set(roles.KINDS) - set(CASES)):
                    with self.assertRaisesRegex(roles.Refused, "may not run reading"):
                        said(kind, tool)

    def test_usage(self):
        """Nothing is read, and the words given are not said."""
        path = os.path.join(self.tmp, "graph.json")
        bad = [("digest", "-o", "f"), ("digest", "--out", "f"), ("digest", "--out=f"), ("shares", path), ("shares", "p1"),
               ("shares", "--"), ("shares", "--help"), ("shares", "-h"), ("shares", "--proj", "p1"), ("shares", "--json"),
               ("shares", "--project=/y"), ("shares", "--project", path), ("shares", "--price", "a,b/c"), ("shares", "--project"),
               ("shares", "--project", "--propose"), ("shares", "--project="), ("shares", "--propose=yes"), ("shares", ""),
               ("shares", "--project", "a", "--project", "b"), ("shares", "--propose", "--propose"),
               ("residue", "list"), ("residue", "--added"), ("divergence", "--json"), ("crossing", "--graph", "g"),
               ("gaps", "--root", "."), ("gaps", path), ("hinges", "unjustified"), ("hinges", "--project", "p1"),
               ("again", "--root", "."), ("again", "--json"), ("again", "--model", "a/b"), ("no-such",)]
        with mock.patch.object(core, "open_store", side_effect=AssertionError("the store was read")):
            for tool, *args in bad:
                with self.assertRaises(roles.Usage, msg=(tool, args)) as cm:
                    said("principal", tool, *args)
                self.assertNotIn(self.tmp, str(cm.exception))
                self.assertNotIn("/y", str(cm.exception))

    def test_predictions_is_passed_on_unread(self):
        got = []
        stub = types.SimpleNamespace(run=lambda actor, args, home=None: got.append((actor.kind, args, home)) or 5)
        args = ["--note", "s1", "--text=/a path in words", "--anything"]
        with mock.patch.dict(sys.modules, {"store.predicted": stub}):
            self.assertEqual(reading.reading(kit.actor("sitting"), "predictions", args, home=self.home), 5)
        self.assertEqual(got, [("sitting", args, self.home)])

    def test_predictions_not_built(self):
        with mock.patch.dict(sys.modules, {"store.predicted": types.SimpleNamespace()}):
            self.assertRaisesRegex(roles.Refused, "^not-built: reading predictions$", said, "sitting", "predictions")
        real = reading.importlib.import_module
        for absent, error in (("store.predicted", roles.Refused), ("another", ModuleNotFoundError)):
            def gone(name, *a):
                if name == "store.predicted":
                    raise ModuleNotFoundError(name=absent)
                return real(name, *a)
            with mock.patch.object(reading.importlib, "import_module", gone):
                self.assertRaises(error, said, "sitting", "predictions")

    def test_through_the_command(self):
        self.fill()
        for args, code in ((["shares"], 0), (["crossing"], 2), (["hinges"], 4), (["shares", "--project=/y"], 64)):
            done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "store", "cli.py"), "reading", *args],
                                  capture_output=True, text=True, env=kit.call(self.home, "sitting"), cwd=self.tmp)
            self.assertEqual(done.returncode, code, done.stderr)
            if code in (0, 2):
                self.assertEqual((done.stdout, done.stderr), said("sitting", *args)[:2])


class GoneAfter(Base):
    def test_private_while_it_stands_and_the_words_held_until_it_is_gone(self):
        self.fill()
        seen = {}

        def look(name):
            def main(argv):
                seen["file"], seen["dir"] = (os.stat(p).st_mode & 0o777 for p in (argv[0], os.path.dirname(argv[0])))
                with open(argv[0]) as fh:
                    seen["planted"] = PLANT in fh.read()
                print("words")
                return 3
            return types.SimpleNamespace(main=main)

        class Out(io.StringIO):
            def write(out, words):
                seen["left"] = self.left()
                return super().write(words)
        with mock.patch.object(reading, "_tool", look), contextlib.redirect_stdout(Out()) as out:
            self.assertEqual(reading.reading(kit.actor("sitting"), "shares"), 3)
        self.assertEqual((out.getvalue(), seen), ("words\n", {"file": 0o600, "dir": 0o700, "planted": False, "left": []}))

    def test_after_a_raise(self):
        def fails(name):
            def main(argv):
                print("half a reading of " + argv[0])
                raise KeyError("zebra words")
            return types.SimpleNamespace(main=main)
        with mock.patch.object(reading, "_tool", fails):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaisesRegex(core.StoreFail, r"failed \(KeyError\)$"):
                reading.reading(kit.actor("sitting"), "shares")
        self.assertEqual((out.getvalue(), self.left()), ("", []))
        with mock.patch.object(transfer, "graph_of", side_effect=OSError("made up")):
            self.assertRaises(OSError, said, "sitting", "shares")
        self.assertEqual(self.left(), [])

    def test_after_a_signal(self):
        for s in (signal.SIGTERM, signal.SIGHUP):
            p = subprocess.Popen([sys.executable, "-B", "-c", SLOW % HERE], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 env=dict(os.environ, PYTHONUNBUFFERED="1"), cwd=self.tmp, text=True)
            self.addCleanup(p.stdout.close)
            self.addCleanup(p.wait)
            self.addCleanup(p.kill)
            line = p.stdout.readline()
            self.assertEqual(line, "up\n")
            self.assertEqual(self.left(), ["check-%d" % p.pid])
            p.send_signal(s)
            self.assertEqual(p.wait(60), 128 + s)
            self.assertEqual(self.left(), [])


if __name__ == "__main__":
    unittest.main()
