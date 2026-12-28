"""skills/dictate/store.md, held to the code: each `ops inplace` and `ops application` line as it stands there, its words
in capitals filled, run and written as `dictate`; its table of what is refused; what it says of several sessions at once
and of a compaction, through the hooks. Its raw ops are test_text_dictate_line.py's `ThePlan`. Made-up data and temporary
homes only; no model is called.

Run: cd tools && python3 -B -m unittest test_text_dictate"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest import mock

import store_testkit as kit
import test_ops_inplace as made
import test_store_hooks as hooks
import test_text_dictate_line as line
import test_text_store as S
from store import cli, transfer
from test_text_dictate_line import filled, flat, section

PATH = "skills/dictate/store.md"
TEXT = S._read(S.ROOT, PATH)
RECORD = S._read(S.ROOT, S.RECORD)
SAID = [flat(c.text) for c in S.commands(PATH)]
OPS = [s for s in SAID if s.startswith(("principal ops inplace ", "principal ops application "))]
SHOW, WRITE = "principal show NODE --whole", "principal write --from FILE"
RETRY = "principal write --retry ID --from FILE"
#: of the made-up `ti-esti`
HEADLINE = "Each side owes the other what only it can give."


def the(start) -> str:
    """The one line of the text that begins so."""
    got = [s for s in OPS if s.startswith("principal ops " + start + " ")]
    if len(got) != 1:
        raise AssertionError("%d lines begin with %r" % (len(got), start))
    return got[0]


def block(after) -> str:
    """The first file of ops below the words `after`."""
    return next(b for b in re.findall(r"(?s)```\n(\{.*?)\n```", TEXT[TEXT.index(after):]) if '"ops"' in b)


def graph(test) -> str:
    """The made-up graph, its party's node of the project the parties' nodes are in."""
    path = made.graph_file(test)
    with open(path, encoding="utf-8") as fh:
        got = json.load(fh)
    of = {q["id"]: q for q in got["questions"]}
    of["plato"]["project"] = "tradition"
    of["plato"]["works"][0]["note"] = "one part"                        # and nothing the check finds an ERROR in
    of["ti-esti"]["theses"][0]["applications"][-1]["standing"] = "postulate"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(got, fh)
    return path


class Base(line.Base):
    """A made-up store holding a graph with a part of each kind the text names."""

    def setUp(self):
        super().setUp()
        self.h = kit.home(self)
        transfer.import_graph(graph(self), home=self.h)
        self.err = ""

    def go(self, text, code=0, session="s1", kind="dictate", files=(), **names):
        """A line of the text, a FILE of it in its turn a file of `files`; what it printed, or at another code what it
        said."""
        files = [self.file(f) for f in files]
        words = [files.pop(0) if w == "FILE" else filled(w, **names) for w in text.split()]
        self.assertEqual(files, [], "a file the line has no place for")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"PRINCIPAL_CALL": kit.call(self.h, kind, session=session)["PRINCIPAL_CALL"]}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)            # the one-shot command leaves its files to its end
            got = cli.main(words[1:])
        self.err = err.getvalue()
        self.assertEqual(got, code, (words, out.getvalue(), self.err))
        return json.loads(out.getvalue()) if code == 0 else out.getvalue() + self.err

    def read(self, nid, **kw) -> dict:
        """What `show NODE --whole` prints: sent to a file, the READ of the tools."""
        return self.go(SHOW, NODE=nid, **kw)

    def seq(self, nid):
        return self.read(nid)["node"]["seq"]

    def ops(self, text, files=(), code=0, read=None, **names):
        if read:
            names["READ"] = self.file(self.read(read))
        return self.go(text, code, files=files, **names)

    def land(self, text, files=(), read=None, **names) -> list:
        """The text's order: read, make the ops, look at what stands beside them, write, read back."""
        got = self.ops(text, files, read=read, **names)
        self.assertEqual(list(got), ["ops"])
        ack = self.go(WRITE, files=[got])
        self.assertIs(ack["ok"], True)
        for nid in {o["node"] for o in got["ops"] if isinstance(o.get("node"), str)}:
            self.assertEqual(self.seq(nid), ack["seq"])                 # so a READ serves one write of its node
        return got["ops"]

    def question(self, nid) -> dict:
        """The question as the check reads it."""
        return made.AtStore.question(self, nid)

    def sound(self):
        self.go("principal check", kind="sitting")


class TheLines(Base):
    """The thirteen `inplace` lines and the three of `application`, each landed by `dictate` and read back."""

    def test_the_lines_are_these(self):
        """Each is run below by its first words: a line added to the text, or taken from it, is seen here."""
        run = set(re.findall(r'the\("([a-z ]+)"\)', S._read(S.ROOT, "tools/test_text_dictate.py")))
        self.assertEqual((len(OPS), {" ".join(s.split()[2:5]) if " inplace " in s else " ".join(s.split()[2:4]) for s in OPS}),
                         (16, run))
        for s in OPS:
            self.assertEqual(S.check_line(s, "dictate"), [], s)

    def test_a_paragraph_and_a_headline(self):
        was = self.question("ti-esti")["theses"][0]["text"].split("\n\n")
        self.land(the("inplace thesis replace"), ["A second one stands here."], read="ti-esti", N=0, P=1)
        self.assertIn("A second one stands here.", self.err + self.question("ti-esti")["theses"][0]["text"])
        self.assertEqual(self.question("ti-esti")["theses"][0]["text"].split("\n\n"), [was[0], "A second one stands here."])
        self.land(the("inplace thesis headline"), ["The debt."], read="ti-esti", N=0)
        self.assertEqual(self.question("ti-esti")["theses"][0]["title"], "The debt.")
        self.sound()

    def test_one_paragraph_is_named_without_its_number(self):
        """`thesis:N` where there is one; a link that would be cut, and an anchor that would hang on nothing."""
        self.assertIn("An answer of one paragraph is named `thesis:N`.", flat(TEXT))
        text = the("inplace thesis replace").replace("thesis:N:P", "thesis:N")
        self.assertIn("marked run", self.ops(text, ["Short."], code=1, read="canon", N=0))
        self.assertIn("Where it answers `the anchor no longer stands in the paragraph`", flat(TEXT))
        self.assertIn("the anchor no longer stands in the paragraph",
                      self.ops(text + " --markdown", ["Short."], code=1, read="canon", N=0))
        kept = "It is so. Authority to act on an unassented entry is held down, never removed. [A book](https://books.invalid/one) has it."
        self.assertIn("and `--markdown` at the end", flat(TEXT))
        self.land(text + " --markdown", [kept], read="canon", N=0)
        self.assertEqual(self.question("canon")["theses"][0]["text"], kept)

    def test_the_words_of_every_part_named(self):
        """PART in each form the sentence before the line and the table of names give it."""
        said = flat(TEXT)
        self.assertIn("The question, a note, a part of the hinge, a line of a case, a cue or the note on a reading of "
                      "tradition, PART being its name:", said)
        for nid, part, get in (
                ("canon", "question", lambda q: q["question"]),
                ("canon", "note:0", lambda q: q["notes"][0]["body"]),
                ("canon", "hinge:question", lambda q: q["hinge"]["question"]),
                ("canon", "case:0:verdict", lambda q: q["cases"][0]["verdict"]),
                ("canon", "term:0:attenuation", lambda q: q["theses"][0]["terms"][0]["cue"]),
                ("ti-esti", "tradition:0:support:plato", lambda q: q["theses"][0]["traditions"][0]["note"])):
            with self.subTest(part):
                self.land(the("inplace words replace"), ["new words of it"], read=nid, PART=part)
                self.assertEqual(get(self.question(nid)), "new words of it")
        names = [m for row in re.findall(r"(?m)^\| [^|]+ \| (`[^|]+) \|$", section(TEXT, "Procedure")) for m in
                 re.findall(r"`([^`]+)`", row)]
        for form in ("question", "note:ORD", "hinge:question", "case:N:verdict", "term:N:CHILD",
                     "tradition:N:support:PARTY"):
            self.assertIn(form, names)

    def test_a_definition(self):
        self.land(the("inplace glossary insert"), ["A made-up sign."], NODE="canon", WORD="mark")
        self.assertEqual(self.question("canon")["definitions"][-1], {"word": "mark", "body": "A made-up sign."})
        self.land(the("inplace glossary replace"), ["Another sign."], read="canon", ORD=2)
        self.assertEqual(self.question("canon")["definitions"][-1]["body"], "Another sign.")
        self.land(the("inplace glossary delete"), read="canon", ORD=2)
        self.assertNotIn("mark", [d["word"] for d in self.question("canon")["definitions"]])
        self.sound()

    def test_a_term(self):
        """The anchor a run of the answer's words; taken off only where the child keeps another raiser."""
        put = the("inplace term insert")
        self.assertIn("not a verbatim run", self.ops(put, ["The file", "no such words"], code=1, read="canon", NODE="canon",
                                                     CHILD="party", N=0))
        self.land(put, ["The file", "not a message in a thread"], read="canon", NODE="canon", CHILD="party", N=0)
        self.assertEqual(self.question("canon")["theses"][0]["terms"][-1],
                         {"title": "The file", "to": "party", "anchors": ["not a message in a thread"]})
        self.sound()
        off = the("inplace term delete")
        self.land(off, read="canon", CHILD="party", N=0)
        self.sound()
        # its other raiser keeps a deadlock by place: the raw op, as the table of what is refused says
        self.go(WRITE, files=[{"ops": [{"op": "unedge", "src": "party", "if_seq": self.seq("party"), "dst": "attenuation",
                                        "kind": "term", "thesis": 0}]}])
        got = self.ops(off, read="canon", CHILD="attenuation", N=0)     # its last raiser
        self.assertIn("one-root", self.go(WRITE, 4, files=[got]))
        self.assertIn("A term is taken off only where CHILD keeps another raiser", flat(TEXT))

    def test_a_note(self):
        self.land(the("inplace note insert"), ["pending: a made-up word"], read="canon", N=0)
        self.assertEqual(self.question("canon")["notes"][-1], {"section": "thesis", "body": "pending: a made-up word"})
        self.land(the("inplace note delete"), read="canon", ORD=1)
        self.assertEqual([n["body"] for n in self.question("canon")["notes"]], [made.NOTE])

    def test_the_hinge(self):
        was = self.question("canon")["hinge"]
        self.land(the("inplace hinge amend"), read="canon", WHO="one", WHAT="a letter", **{"YYYY-MM-DD": "2030-01-02"})
        self.assertEqual(self.question("canon")["hinge"],
                         dict(was, thesis=was["thesis"] + " · amended 2030-01-02 by one, from a letter"))

    def test_a_case(self):
        """One act, several ops, which stay together; the option left out where no clause is; its row kept at the end."""
        put = the("inplace case insert")
        words = ["a letter came", "wait", "nobody marked it"]
        ops = self.land(put, words, NODE="canon", NAME="a new case", CLAUSE=made.CASE["clause"])
        self.assertGreater(len(ops), 1)
        self.assertIn("`case insert` alone prints several ops, which stay together", flat(TEXT))
        got = dict(self.question("canon")["cases"][-1])
        got.pop("id")
        self.assertEqual(got, dict(zip(("situation", "verdict", "reason"), words), name="a new case",
                                   clause=made.CASE["clause"]))
        self.land(put.replace(" --clause CLAUSE", ""), words, NODE="canon", NAME="another")
        self.assertNotIn("clause", self.question("canon")["cases"][-1])
        self.land(the("inplace case delete"), read="canon", N=1)
        self.assertEqual([c["name"] for c in self.question("canon")["cases"]], [made.CASE["name"], "another"])
        self.assertEqual(sorted(self.q('SELECT state FROM "case"')), [("open",), ("superseded",)])

    def test_an_application(self):
        put = the("application insert")
        for standing in ("derived", "postulate"):
            self.land(put, ["what it is", HEADLINE, "c.md", standing], read="ti-esti", NODE="ti-esti", NAME="the " + standing)
            self.assertEqual(self.question("ti-esti")["theses"][0]["applications"][-1],
                             {"name": "the " + standing, "what": "what it is", "link": "c.md", "standing": standing})
        self.assertIn("standing", self.ops(put, ["w", HEADLINE, "c.md", "sure"], code=1, read="ti-esti", NODE="ti-esti", NAME="x"))
        n = len(self.question("ti-esti")["theses"][0]["applications"])
        self.land(the("application replace"), ["something else"], read="ti-esti", N=0, ORD=n - 1)
        self.assertEqual(self.question("ti-esti")["theses"][0]["applications"][-1]["what"], "something else")
        self.land(the("application delete"), read="ti-esti", N=0, ORD=n - 1)
        self.assertEqual([a["name"] for a in self.question("ti-esti")["theses"][0]["applications"]][-1], "the derived")

    def test_a_read_without_whole_is_refused(self):
        """`A read without --whole may answer only that the node is held; the tools refuse such a file.`"""
        self.assertIn("A read without `--whole` may answer only that the node is held; the tools refuse such a file.", flat(TEXT))
        held = self.file({"ok": True, "id": "canon", "held": True, "seq": self.seq("canon")})
        self.assertTrue(self.go(the("inplace note delete"), 1, READ=held, ORD=0))


class WhatIsRefused(Base):
    """The table: each row's act tried in its own words, and the words the row gives heard."""

    def rows(self) -> dict:
        part = section(TEXT, "Procedure")
        part = part[part.index("### What is refused"):part.index("### 5. ")]
        got = [[c.strip() for c in ln.strip("|").split(" | ")] for ln in part.split("\n") if ln.startswith("| ")][1:]
        return {r[0]: re.findall(r"`([^`]+)`", r[1])[0] for r in got}

    def content(self):
        return [self.q("SELECT * FROM " + t) for t in ("node", "thesis", "edge", "application", "item")]

    def test_each_row(self):
        rows = self.rows()
        read = {n: self.file(self.read(n)) for n in ("canon", "ti-esti", "plato")}
        note, put = the("inplace note insert"), the("application insert")
        tried = {
            "`relink`": lambda: self.go("principal ops relink g.json --outlines d --dangling", 1),
            "`replace` of `lineage`, in `inplace`": lambda: self.go(
                "principal ops inplace lineage replace READ --block b --graph g --question q", 1, READ=read["canon"]),
            "`incoming`, of `inplace`, any form": lambda: "".join(self.go(
                "principal ops inplace incoming " + form, 1, READ=read["canon"]) for form in (
                    "first READ --title t --anchor a --raiser r --raiser-tab t",
                    "insert READ --list l --anchor a --from f --from-tab t", "delete READ --list l --item i")),
            "`mend`, of `application`": lambda: self.go(
                "principal ops application mend READ --heading application:0:0", 1, READ=read["ti-esti"]),
            "`application` with `--clause`": lambda: self.go(
                the("application replace") + " --clause c", 1, files=["w"], READ=read["ti-esti"], N=0, ORD=0),
            "a link to another part of the notebook, inside words": lambda: self.go(
                the("inplace thesis replace").replace("thesis:N:P", "thesis:N") + " --markdown", 1,
                files=[self.question("canon")["theses"][0]["text"] + " See [it](#s.5)."], READ=read["canon"], N=0),
            "a new part placed before another of its kind": lambda: self.go(
                the("inplace glossary insert"), 1, files=["b"], NODE="canon/definition:0", WORD="mark"),
            "`term delete`, or `delete` of `application`, where a deadlock is kept by place": lambda: self.go(
                the("inplace term delete"), 1, READ=read["ti-esti"], N=0, CHILD="canon"),
            "an answer taken off, a raw `thesis` op with `\"drop\": true`, while a term, a mention, a reading or an application "
            "stands at its number": lambda: self.go(WRITE, 4, files=[{"ops": [
                {"op": "thesis", "node": "ti-esti", "ord": 0, "if_seq": self.seq("ti-esti"), "drop": True}]}]),
            "a party's own node, or a new party": lambda: self.go(WRITE, 4, files=[{"ops": [
                {"op": "set", "node": "plato", "if_seq": self.seq("plato"), "fields": {"question": "x"}}]}])}
        self.assertEqual(set(tried), set(rows))
        was = self.content()
        for what, act in tried.items():
            with self.subTest(what):
                self.assertIn(rows[what], flat(act()))
        self.assertEqual(self.content(), was, "each is refused, and nothing is written")


class SeveralSessions(Base):
    """**Several sessions**: the seq is the guard, and nothing is leased."""

    HEADLINE = the("inplace thesis headline")

    def made(self, nid, words, session="s1"):
        """Ops of one session, from its own read of now."""
        return self.go(self.HEADLINE, session=session, files=[words], N=0, READ=self.file(self.read(nid, session=session)))

    def test_the_second_of_two_is_stale_and_made_anew(self):
        one, two = self.made("canon", "The first."), self.made("canon", "The second.", "s2")
        ack = self.go(WRITE, files=[one])
        said = self.go(WRITE, 3, session="s2", files=[two])
        self.assertRegex(self.err, r"(?m)\ASTALE\b")
        # both seqs, as **After each write** says
        for seq in (ack["seq"], two["ops"][0]["if_seq"]):
            self.assertRegex(said, r"\b%d\b" % seq)
        self.assertEqual(self.question("canon")["theses"][0]["title"], "The first.")       # the words there now win
        self.assertEqual(self.read("canon", session="s2")["node"]["seq"], ack["seq"])      # and stand in its next read
        attempt = re.search(r"--retry (\S+)", said)
        self.assertTrue(attempt, said)
        again = self.made("canon", "The first, and the second.", "s2")
        self.go(RETRY, session="s2", files=[again], ID=attempt[1].strip("`'\".,;"))
        self.assertEqual(self.question("canon")["theses"][0]["title"], "The first, and the second.")

    def test_the_stale_ops_sent_again_are_stale_again(self):
        old = self.made("canon", "The old.", "s2")
        self.go(WRITE, files=[self.made("canon", "The new.")])
        for _ in range(2):
            self.go(WRITE, 3, session="s2", files=[old])
        self.assertEqual(self.question("canon")["theses"][0]["title"], "The new.")

    def test_a_read_holds_nobody_and_no_lease_is_there(self):
        """Any number of reads, a lease of the board taken by another: the write lands all the same."""
        part = flat(section(TEXT, "Several sessions"))
        self.assertIn("nothing is leased, pinned or claimed", part)
        self.assertEqual([s for s in SAID if re.search(r"\b(lease|claim|pin|board)\b", s)], [])
        for s in ("s2", "s3"):
            self.read("canon", session=s)
        self.lease()
        self.go(WRITE, files=[self.made("canon", "It lands.")])
        self.assertEqual(self.question("canon")["theses"][0]["title"], "It lands.")

    def lease(self):
        """A coordinator's lease of the board, taken by another session's sitting, as `store/board.md` of office-hours does."""
        top = tempfile.mkdtemp(prefix="principal-other-")
        self.addCleanup(shutil.rmtree, top, True)
        os.makedirs(os.path.join(top, ".principal"))
        with open(os.path.join(top, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
            json.dump({"artifact": "x"}, fh)
        env = dict(os.environ, PRINCIPAL_CONFIG_DIR=self.h, CLAUDE_CODE_SESSION_ID="s2", **{
            "PRINCIPAL_CALL": kit.call(self.h, "sitting", session="s2")["PRINCIPAL_CALL"]})
        self.addCleanup(shutil.rmtree, top + "-state", True)
        for words in (["tools/state.py", "set", top + "-state"], ["bin/principal", "board", "init", "--notebook", "x"],
                      ["bin/principal", "board", "lease", "take", "--by", "made-up", "--for", "coordinator"]):
            run = [os.path.join(S.ROOT, words[0])]
            done = subprocess.run(([sys.executable, "-B"] if run[0].endswith(".py") else []) + run + words[1:], cwd=top, env=env,
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr + done.stdout)

    def test_one_op_a_node_a_write(self):
        one, two = self.made("canon", "The first."), self.made("canon", "The second.")
        note = self.ops(the("inplace note delete"), read="canon", ORD=0)
        self.assertIn("**One op a node a write:**", TEXT)
        self.go(WRITE, 3, files=[{"ops": one["ops"] + note["ops"]}])
        self.assertEqual(len(self.question("canon")["notes"]), 1)
        self.go(WRITE, files=[{"ops": two["ops"] + self.made("ti-esti", "Another node.")["ops"]}])      # and different nodes
        self.assertEqual([self.question(n)["theses"][0]["title"] for n in ("canon", "ti-esti")], ["The second.", "Another node."])

    def test_a_write_is_whole_or_not_at_all(self):
        both = {"ops": self.made("ti-esti", "Half.")["ops"] + self.made("canon", "The other half.")["ops"]}
        self.go(WRITE, session="s2", files=[self.made("canon", "Another's.", "s2")])
        self.go(WRITE, 3, files=[both])
        self.assertEqual([self.question(n)["theses"][0]["title"] for n in ("ti-esti", "canon")], [HEADLINE, "Another's."])

    def test_two_dictations_of_different_nodes_do_not_clash(self):
        one, two = self.made("canon", "One."), self.made("ti-esti", "Two.", "s2")
        self.go(WRITE, files=[one])
        self.go(WRITE, session="s2", files=[two])
        self.assertIn("do not clash by the seq where they touch different nodes", flat(section(TEXT, "Several sessions")))

    def test_undone_in_the_same_session_before_another_touches_it(self):
        undo = "principal undo SEQ"
        self.assertIn(undo, SAID)
        seq = self.go(WRITE, files=[self.made("canon", "Wrong.")])["seq"]
        later = self.go(WRITE, session="s2", files=[self.made("canon", "Later.", "s2")])["seq"]
        self.assertIn("a later write touched", self.go(undo, 4, SEQ=seq))
        self.go(undo, session="s2", SEQ=later)
        self.assertEqual(self.question("canon")["theses"][0]["title"], "Wrong.")


class Compaction(hooks.T14Answered):
    """**After a compaction**, through the hooks as the harness hands them: the role stands, and what stands is read anew."""

    test_good_and_refused = None                                        # its own, run in test_store_hooks.py

    def setUp(self):
        self.K = kit
        self.h = kit.home(self)
        transfer.import_graph(graph(self), home=self.h)
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        self.tmp = os.path.join(root, "made-up", "scratchpad")
        os.makedirs(self.tmp)
        self.env, self.n, self.seen = dict(os.environ, PRINCIPAL_HOME=self.h), 0, set()

    def go(self, text, files=(), code=0, **names):
        files = [self.file("f%d-%d.json" % (self.n, i), f) for i, f in enumerate(files)]
        words = [files.pop(0) if w == "FILE" else filled(w, **names) for w in text.split()][1:]
        out = self.ev("pre", tool_name="Bash", tool_use_id="t%d" % self.n, tool_input={"command": shlex.join(["principal", *words])})
        self.n += 1
        cmd = out["hookSpecificOutput"]["updatedInput"]["command"]
        o, e = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"PRINCIPAL_CALL": re.search(r"PRINCIPAL_CALL=(\w+)", cmd)[1]}), \
                contextlib.redirect_stdout(o), contextlib.redirect_stderr(e), warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            got = cli.main(words)
        self.assertEqual(got, code, (words, o.getvalue(), e.getvalue()))
        self.ev("failure" if code else "post", tool_name="Bash", tool_use_id="t%d" % (self.n - 1), tool_input={"command": cmd},
                **({"error": "Exit code %d\n%s" % (code, e.getvalue())} if code else
                   {"tool_response": {"stdout": o.getvalue(), "stderr": "", "interrupted": False}}))
        return json.loads(o.getvalue()) if not code else o.getvalue() + e.getvalue()

    def headline(self, nid, words):
        return self.go(the("inplace thesis headline"), files=[words], N=0,
                       READ=self.file("read-%s-%d.json" % (nid, self.n), self.go(SHOW, NODE=nid)))

    def test_the_plan_goes_on_from_the_first_row_that_is_not_there(self):
        self.ev("start", source="startup")
        self.go("principal role dictate")
        plan = (("canon", "The first row."), ("ti-esti", "The second row."), ("party", "The third row."))
        made_before = {nid: self.headline(nid, words) for nid, words in plan}
        self.go(WRITE, files=[made_before["canon"]])
        self.ev("start", source="compact")
        # the role stands: nothing is taken again, and this session may write
        self.assertIn("The role stands.", section(TEXT, "After a compaction"))
        done = [nid for nid, words in plan if self.go(SHOW, NODE=nid)["theses"][0]["title"] == words]
        self.assertEqual(done, ["canon"])
        self.go(WRITE, files=[made_before["canon"]], code=3)            # a row that is there, sent from the summary: refused
        for nid, words in plan[len(done):]:
            self.go(WRITE, files=[self.headline(nid, words)])
        self.assertEqual([self.go(SHOW, NODE=nid)["theses"][0]["title"] for nid, _ in plan], [words for _, words in plan])

    def test_with_no_role_nothing_is_written(self):
        """What the standing role is worth: the same hooks, no `principal role`."""
        self.ev("start", source="startup")
        self.ev("start", source="compact")
        self.assertIn("REFUSED", self.go(WRITE, files=[{"ops": [{"op": "owed", "kind": "job", "text": "x"}]}], code=4))

    def test_which_files_are_read_again(self):
        said = flat(section(TEXT, "After a compaction"))
        self.assertLess(said.index("Read record.md, then this file, whole."), said.index("Nothing is written from the summary"))
        for words in ("read each node of the plan again, hold it against the rows, and go on from the first that is not there",
                      "Where the plan itself is gone, show it to the user anew, and wait for the yes again."):
            self.assertIn(words, said)
        self.assertIn("and again after a compaction", flat(TEXT).split(" # ")[0])
        self.assertIn("again after a compaction, a `/clear` or a resume", flat(RECORD).split(" # ")[0])


if __name__ == "__main__":
    unittest.main()
