"""skills/office-hours/store/batch-point.md, held to the code: each command and each file of ops it shows is read out of the
text, filled with made-up names and run on a made-up store, printed by the sitting and written by the recorder."""
from __future__ import annotations

import contextlib
import inspect
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest import mock

import test_offsite
import test_ops_inplace as ops_inplace
import test_store_resend
import test_text_store as S
from hypo import offsite, persist, record
from store import checkcmd, cli, core, journal, paths, reading
from store.roles import Actor, Refused, Stale

PART = os.path.join(S.ROOT, "skills", "office-hours", "store", "batch-point.md")
DICTATE = os.path.join(S.ROOT, "skills", "dictate", "store.md")
RECORDER = ops_inplace.RECORDER
SITTING = Actor(kind="sitting", session="s1", call="made-up")
HEADLINE = "Each side owes the other what only it can give."
BACKUP, CHECK, OFF = ("principal backup", "offsite.py check\n", "state.py close")
REFUSED_UNDO = {"later": "a later write touched a row of seq",
                "made": "undo would delete a node; withdraw it instead",
                "right": "a recorder writes it: give the ops to a record job",
                "user": "undo-the-user-s", "other": "undo-another-s", "structure": "one-root"}


def text() -> str:
    with open(PART, encoding="utf-8") as fh:
        return fh.read()


def flat(words) -> str:
    return " ".join(words.split())


def section(words, head) -> str:
    """The section of `## head`, to the next head of its level."""
    m = re.search(r"(?ms)^## %s\n(.*?)(?=^## |\Z)" % re.escape(head), words)
    if m is None:
        raise AssertionError("no section %r" % head)
    return m[1]


def blocks(words) -> list:
    return ["\n".join(b.lines) for b in S.pieces(words)[0]]


def shown_ops(words) -> list:
    return [b for b in blocks(words) if b.startswith('{"ops"')]


def filled(block, names, seqs=()) -> list:
    """The ops of an example, each bare SEQ in its turn a number, each word in capitals of `names` the name it has there."""
    seqs = iter(seqs)
    made = re.sub(r"(?<![\w\"])SEQ\b", lambda _m: str(next(seqs)), block)
    made = re.sub(r"(?<![\w])(%s)(?![\w])" % "|".join(sorted(names, key=len, reverse=True)),
                  lambda m: json.dumps(names[m[1]])[1:-1], made)
    if next(seqs, None) is not None:
        raise AssertionError("a seq the example has no place for")
    return json.loads(made)["ops"]


# ---------------------------------------------------------------- what the text must say

SAYS = (
    # who writes, and in which order
    ("The ops file", "the store writes nothing for either, and the user's side is written by the recorder alone"),
    ("The ops file", "So a file holds at most one op on any node"),
    ("The record job", "then writes its own row, naming that seq"),
    ("The record job", "never before the seq is known"),
    ("The record job", "Read the node again, look at what changed, make the ops anew, and give a new job"),
    # moves
    ("Moves and structure", "It is not put to the user as a review."),
    ("Moves and structure", "A row that changes any word is put as a review, even one that also moves something"),
    ("Moves and structure", "No op `thesis` is ever used for structure"),
    ("Moves and structure", "that node gets another raiser in the same write"),
    ("Moves and structure", "It lands with no answer, and none is supplied: its question is put to the user as any question "
     "is"),
    ("Moves and structure", "it waits for that answer"),
    ("Moves and structure", "the shares rank nothing until it has one again"),
    # no graph in an error state
    ("No graph is left in an error state", "No round, batch point, close or hand-over ends with the check showing an "
     "`ERROR` that is not on the page as the next thing owed."),
    ("No graph is left in an error state", "never by the speaker's word, so the rule is not met by silencing"),
    ("No graph is left in an error state", "is put to the user as the next action in the same round"),
    # words out of reach
    ("Words out of reach are read", "No kind of the sitting carries this reading"),
    ("Words out of reach are read", "its words stand in the file and never in a command line"),
    ("Words out of reach are read", "is a count of uses the sitting may not see, and nothing more is guessed of them"),
    ("Words out of reach are read", "owner, in the terminal: `principal reach list`"),
    ("Words out of reach are read", "owner, in the terminal: `principal reach add --key KEY"),
    ("Words out of reach are read", "so do not paste them"),
    # continuity
    ("Continuity at a batch point", "no copy of a row is kept in them for safety"),
    ("Continuity at a batch point", "A source skipped is never mended by running it again"),
    ("Continuity at a batch point", "`restore state` is refused here, `the record is the store`"),
    ("Continuity at a batch point", "none is mended silently"),
    # the close
    ("Closing", "A sitting does not close, nor hand over to another session, while an `ERROR` of the record stands "
     "without saying so"),
    ("Closing", "a line without its row"), ("Closing", "an open intent"), ("Closing", "an unread report"),
    ("Closing", "Nothing is written to the store after it"),
    ("Closing", "None of the four holds the close"),
    ("Closing", "The speaker repeats it to the user as it is printed"),
    ("Closing", "The sitting starts no backup job and waits for none"),
    ("Closing", "never that this close is saved offsite"),
    ("Closing", "is off the machine after the next nightly run that ends well, not at its close"),
    ("Closing", "that the session's timed jobs end with it"),
)


def says_faults(words) -> list:
    return [(head, said) for head, said in SAYS if flat(said) not in flat(section(words, head))]


def order_faults(words) -> list:
    """The close: the last write, the store's copy, the nightly backup looked at, the sitting off; no backup job."""
    said = section(words, "Closing")
    said = said[said.index("**The order of the close**"):]
    at = [said.find(w) for w in ("1. the last write", BACKUP, CHECK, OFF)]
    out = [] if -1 not in at and at == sorted(at) else [at]
    return out + re.findall(r"offsite\.py (?!check\n)[^\n]*", said)


def exits_of(words) -> dict:
    return {int(m[1]): m[2] for m in re.finditer(r"(?m)^\| (\d) \| (.+) \|$", section(words, "Closing"))}


class Says(unittest.TestCase):
    maxDiff = None

    def test_each_rule_stands_in_its_section(self):
        self.assertEqual(says_faults(text()), [])

    def test_each_rule_is_missed_where_it_is_gone(self):
        words = text()
        for head, said in SAYS:
            pattern = r"\s+".join(map(re.escape, said.split()))
            wrong = re.sub(pattern, "gone", words)
            self.assertIn((head, said), says_faults(wrong), said)

    def test_the_order_of_the_close(self):
        words = text()
        self.assertEqual(order_faults(words), [])
        self.assertTrue(order_faults(words.replace(CHECK, "@@").replace(OFF, CHECK).replace("@@", OFF)))
        for other in ("offsite.py start\n", "offsite.py check --wait 300\n"):
            self.assertTrue(order_faults(words.replace(CHECK, other)))
            self.assertTrue(order_faults(words.replace(CHECK, CHECK + other)))
        self.assertTrue(order_faults(words.replace("1. the last write", "1. the last look")))

    def test_the_four_exits_are_the_tool_s(self):
        self.assertEqual(set(exits_of(text())),
                         {offsite.WELL, offsite.NOT_WELL, offsite.RUNNING, offsite.NOTHING})
        self.assertIn("Exit 2, `RECORD-FAULT`, is none of them", flat(text()))

    def test_no_op_thesis_moves_anything(self):
        for block in shown_ops(text()):
            self.assertNotIn('"op": "thesis"', block)

    def test_no_file_or_job_of_the_old_record(self):
        for gone in ("rows file", "line doc", "notebook", "ifRev", "op_id", "continuity.py", "graph.json", "--graph",
                     "the principal", "sealed/"):
            self.assertNotIn(gone, text())

    def test_the_words_of_a_refused_undo_are_the_code_s(self):
        said = flat(section(text(), "No graph is left in an error state"))
        for words in REFUSED_UNDO.values():
            self.assertIn("- `" + words, said)

    def test_a_restore_of_the_state_is_refused_with_the_word_given(self):
        self.assertIn("the record is the store", inspect.getsource(persist))


# ---------------------------------------------------------------- the ops, landed

class AtStore(ops_inplace.AtStore):
    """The commands of the text by `principal` itself, words from files under a scratch root the gates know."""

    def setUp(self):
        super().setUp()
        top = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, top, True)
        self.scratch = os.path.join(top, "made-up", "scratchpad")
        os.makedirs(self.scratch)
        self.made = 0

    def file(self, words) -> str:
        self.made += 1
        path = os.path.join(self.scratch, "f%d" % self.made)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(words)
        return path

    def seq(self, nid) -> int:
        return self.show(nid)["node"]["seq"]

    def line(self, start) -> str:
        """The one command of the text that begins so."""
        found = [ln for b in blocks(text()) for ln in b.split("\n") if ln.startswith("principal " + start)]
        self.assertEqual(len(found), 1, (start, found))
        return found[0]

    def principal(self, words) -> tuple:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(words)
        return code, out.getvalue(), err.getvalue()

    def printed(self, start, read=None, files=(), **names) -> dict:
        """What the line prints: READ a saved show, each FILE a file of the next words."""
        line, files = self.line(start), list(files)
        if read:
            code, out, err = self.principal(["show", read, "--whole"])
            self.assertEqual(code, 0, err)
            names["READ"] = self.file(out)
        line = re.sub(r"\bFILE\b", lambda _m: self.file(files.pop(0)), line)
        self.assertEqual(files, [])
        words = [re.sub(r"\b(%s)\b" % "|".join(names), lambda m: names[m[1]], w) if names else w
                 for w in line.split()[1:]]
        code, out, err = self.principal(words)
        self.assertEqual(code, 0, (words, err))
        return json.loads(out)

    def lands(self, ops) -> int:
        """Refused of the sitting with the word the text gives, written by the recorder."""
        with self.assertRaisesRegex(Refused, re.escape(REFUSED_UNDO["right"])):
            core.write(ops, SITTING)
        got = core.write(ops, RECORDER)
        self.assertTrue(got["ok"])
        return got["seq"]

    def errors(self, *args) -> dict:
        return checkcmd.check(SITTING, args, home=self.h)

    def before(self) -> str:
        """The check kept before a write, by the text's two lines."""
        self.assertIn("principal check --json", blocks(text()))
        self.assertIn("jq -r .text FILE1 > FILE2", blocks(text()))
        return self.file(self.errors("--json")["text"])


class EachAct(AtStore):
    def test_a_sentence(self):
        words = self.question("party")["theses"][0]["text"].replace("Neither can do", "Neither one does")
        self.lands(self.printed("ops inplace thesis replace", read="party", files=[words])["ops"])
        self.assertEqual(self.question("party")["theses"][0]["text"], words)

    def test_a_term_added_and_taken_off(self):
        self.lands(self.printed("ops inplace term insert", files=["The file", "not a message in a thread"],
                                NODE="canon", CHILD="party")["ops"])
        self.assertEqual(self.question("canon")["theses"][0]["terms"][-1]["to"], "party")
        self.lands(self.printed("ops inplace term delete", read="canon", CHILD="party")["ops"])
        self.assertEqual([t["to"] for t in self.question("canon")["theses"][0]["terms"]], ["attenuation"])

    def test_a_note_added_and_taken_off(self):
        self.lands(self.printed("ops inplace note insert", read="canon", files=["a second note"], PART="note:0")["ops"])
        self.assertEqual(self.question("canon")["notes"][-1], {"section": "thesis", "body": "a second note"})
        self.lands(self.printed("ops inplace note delete", read="canon")["ops"])
        self.assertEqual([n["body"] for n in self.question("canon")["notes"]], ["a second note"])

    def test_a_hinge(self):
        self.lands(self.printed("ops inplace hinge amend", read="canon", DATE="2030-01-02", WHO="someone",
                                SOURCE="reading")["ops"])
        self.assertIn("amended 2030-01-02 by someone, from reading", self.question("canon")["hinge"]["thesis"])

    def test_an_application(self):
        self.lands(self.printed("ops application insert", read="ti-esti", files=["what it does", HEADLINE, "c.md"],
                                NODE="ti-esti", NAME="third")["ops"])
        self.assertEqual(self.question("ti-esti")["theses"][0]["applications"][-1],
                         {"name": "third", "what": "what it does", "link": "c.md", "standing": "postulate"})

    def test_two_ops_of_one_node_are_two_writes(self):
        one = self.printed("ops inplace note insert", read="canon", files=["one"], PART="note:0")["ops"]
        two = self.printed("ops inplace note insert", read="canon", files=["two"], PART="note:0")["ops"]
        with self.assertRaises(Stale):
            core.write(one + two, RECORDER)
        self.lands(one)
        with self.assertRaisesRegex(Stale, r"canon at seq \d+, read at \d+"):      # the present seq is told
            core.write(two, RECORDER)

    def test_two_nodes_in_one_file(self):
        joined = "jq -s '{ops: (map(.ops) | add)}' FILE1 FILE2"
        self.assertIn(joined, blocks(text()))
        made = [self.file(json.dumps(self.printed("ops inplace note insert", read=n, files=["x"], PART="thesis:0")))
                for n in ("canon", "party")]
        if shutil.which("jq") is None:
            self.skipTest("no jq here")
        done = subprocess.run(joined.replace("FILE1", made[0]).replace("FILE2", made[1]), shell=True, text=True,
                              capture_output=True, check=True)
        got = json.loads(done.stdout)
        self.assertEqual([o["node"] for o in got["ops"]], ["canon", "party"])
        self.lands(got["ops"])

    def test_a_read_that_is_only_held(self):
        read = self.file(json.dumps({"ok": True, "held": True, "id": "canon"}))
        code, out, err = self.principal(["ops", "inplace", "note", "delete", read, "--block", "note:0"])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("show --whole canon", err)


class Structure(AtStore):
    NAMES = {"OLD": "ti-esti", "CHILD": "party", "TITLE": "Two sides", "CUE": "a made-up cue"}
    MADE = {"NEW": "new", "QUESTION": "What is owed first?", "PRESUPPOSED": "that a debt has an order", "MODEL": "m",
            "HARNESS": "h", "CANON": "c", "TITLE": "What comes first",
            "ANCHOR": "Authority to act follows how settled the question is"}

    def setUp(self):
        super().setUp()
        self.move, self.node = shown_ops(section(text(), "Moves and structure"))
        with open(DICTATE, encoding="utf-8") as fh:
            self.dictate = fh.read()
        self.moved, self.gone = (next(b for b in shown_ops(self.dictate[self.dictate.index(head):]))
                                 for head in ("**A node moved** from", "**A node withdrawn**: first"))

    def raised_by(self, nid) -> list:
        return sorted(n for n in ("ti-esti", "canon", "party", "new")
                      if any(e["dst"] == nid and e["kind"] == "term" for e in self.edges(n)))

    def edges(self, nid) -> list:
        c = core.open_store(self.h, "ro")
        try:
            there = c.execute("SELECT 1 FROM node WHERE id=?", (nid,)).fetchone()
        finally:
            c.close()
        return self.show(nid)["edges"] if there else []

    def test_the_move(self):
        before = self.before()
        ops = filled(self.move, dict(self.NAMES, NEW="canon", ANCHOR="a file"), [self.seq("canon"), self.seq("ti-esti")])
        self.lands(ops)
        self.assertEqual(self.raised_by("party"), ["canon"])
        got = self.errors("--since", before)
        self.assertEqual((got["exit"], "stood ERROR" in got["text"]), (0, True), got["text"])

    def no_new_error(self, before) -> str:
        got = self.errors("--since", before)
        self.assertEqual((got["exit"], "stood ERROR" in got["text"]), (0, True), got["text"])
        return got["text"]

    def added(self) -> int:
        """The first write of a node added above -> its seq."""
        return self.lands(filled(self.node, dict(self.NAMES, **self.MADE)))

    def test_a_node_added_above(self):
        """Two writes, the check with no new error after either; it lands with no answer, and what is left to the store is
        given by it."""
        before = self.before()
        seq = self.added()
        self.no_new_error(before)
        got = self.show("new")
        self.assertEqual((got["theses"], got["node"]["state"], got["node"]["kind"]), ([], "held", "definitional"))
        self.assertEqual(self.raised_by("party"), ["ti-esti"])
        self.assertEqual([(e["title"], e["anchors"]) for e in self.question("ti-esti")["theses"][0]["terms"]
                          if e["to"] == "new"], [(self.MADE["TITLE"], [self.MADE["ANCHOR"]])])
        # the answer, which no op of this part gives
        new = core.write([{"op": "thesis", "node": "new", "ord": 0, "if_seq": self.seq("new"), "fields": {
            "title": "The standing.", "text": "The standing is owed first.", "state": "held", "assent": "made up"}}],
            RECORDER)["seq"]
        self.lands(filled(self.move, dict(self.NAMES, NEW="new", ANCHOR="The standing is owed"), [new, seq]))
        self.assertEqual(self.raised_by("party"), ["new"])
        self.no_new_error(before)

    def test_the_child_moved_before_the_answer_has_no_raiser(self):
        """Why the text has the move wait."""
        before, old = self.before(), self.added()
        with self.assertRaisesRegex(Refused, r"^one-root: .*\(party\)"):
            core.write(filled(self.move, dict(self.NAMES, NEW="new", ANCHOR="x"), [self.seq("new"), old]), RECORDER)
        self.no_new_error(before)
        self.assertIn("so sent before it the move is refused, `one-root`", flat(section(text(), "Moves and structure")))

    def test_an_added_node_is_structure_and_no_review(self):
        said = flat(section(text(), "Moves and structure"))
        self.assertIn("A node added above another, with no answer of its own, is structure too: what any part of this skill "
                      "says of a move holds of it, and its question is told in the action context with the rest.", said)
        self.assertIn("is two writes.", said)
        self.assertNotIn("pressure", said)

    def test_a_node_withdrawn(self):
        """The one recipe, which stands in the dictation's text and is pointed to here: each file by the recorder, each
        followed by the check."""
        said = flat(section(text(), "Moves and structure"))
        self.assertIn("is the recipe of `${CLAUDE_PLUGIN_ROOT}/skills/dictate/store.md`, **A node withdrawn**", said)
        self.assertNotIn('"withdraw_node"', text())
        self.assertNotIn("vocabulary", text() + self.dictate)
        for part in (text(), self.dictate):                                 # the rule is a refusal, and no error that lands
            for m in re.finditer("one-root", flat(part)):
                self.assertRegex(flat(part)[max(0, m.start() - 200):m.end() + 90], "refused", m)
        # a node `leaf` that canon alone raises
        self.lands([{"op": "node", "id": "leaf", "raiser": "canon", "title": "The book", "anchor": ["in the repository"],
                     "fields": {"question": "What is a made-up book?", "extra": {"hinge": {
                         "question": "that there is one", "thesis": "model: m · harness: h · canon: c"}}}}])
        before = self.before()
        names = {"NODE": "canon", "RAISER": "ti-esti", "REASON": "made up", "N": "0"}
        with self.assertRaisesRegex(Refused, r"^withdrawn-raised.*\(ti-esti\)"):         # the raiser's term left on
            core.write(filled(self.gone, names, [self.seq("canon"), self.seq("ti-esti")])[:1], RECORDER)
        self.lands(filled(self.moved, {"OLD": "canon", "NEW": "party", "CHILD": "leaf", "HEADLINE": "The book",
                                       "ANCHOR": "the disagreement is recorded", "CUE": "a made-up cue", "N": "0"},
                          [self.seq("party"), self.seq("canon")]))
        self.no_new_error(before)
        self.lands(filled(self.gone, names, [self.seq("canon"), self.seq("ti-esti")]))
        self.assertEqual(self.show("canon")["node"]["state"], "withdrawn")
        self.assertEqual([n for n in ("ti-esti", "party") if "leaf" in [e["dst"] for e in self.edges(n)]], ["party"])
        self.assertIn("withdrawn nodes left out of the check: 1", self.no_new_error(before).strip().split("\n")[-1])

    def test_two_edges_from_one_node_are_two_writes(self):
        """A mention, too, is taken off before a withdrawal lands."""
        core.write([{"op": "edge", "src": "ti-esti", "dst": "canon", "kind": "mention", "thesis": 0,
                     "if_seq": self.seq("ti-esti"), "fields": {"title": "Seen beside"}}], RECORDER)
        self.assertIn("Two edges from one node are two writes, the first sent before this one.", flat(self.dictate))
        names = {"NODE": "canon", "RAISER": "ti-esti", "REASON": "made up", "N": "0"}
        gone = lambda: filled(self.gone, names, [self.seq("canon"), self.seq("ti-esti")])  # noqa: E731
        with self.assertRaisesRegex(Refused, "^withdrawn-raised"):
            core.write(gone(), RECORDER)
        self.lands([{"op": "unedge", "src": "ti-esti", "dst": "canon", "kind": "mention", "thesis": 0,
                     "if_seq": self.seq("ti-esti")}])
        self.lands(gone())

    def test_the_warn_of_two_entries_is_the_code_s(self):
        said = "the first is taken as its root, and the shares stand on it"
        self.assertIn(said, flat(text()))
        with self.assertRaisesRegex(Refused, r"^one-root: .*\(party\)"):          # no write leaves it: an older store may
            core.write([{"op": "unedge", "src": "ti-esti", "dst": "party", "kind": "term", "thesis": 0,
                         "if_seq": self.seq("ti-esti")}], RECORDER)
        self.assertIn("taken off alone it is refused, `one-root`", flat(text()))
        self.assertIn("nothing landed, so there is nothing to undo", flat(section(text(), "The record job")))
        with contextlib.closing(sqlite3.connect(paths.db(self.h))) as c, c:
            c.execute("DELETE FROM edge WHERE kind='term' AND dst=(SELECT rid FROM node WHERE id='party')")
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            reading.reading(SITTING, "shares", [], home=self.h)
        self.assertIn(said, err.getvalue())
        # the mend the text gives, and an undo of it, which would bring the fault back
        self.assertIn("A node stood with no raiser before, since no write leaves one so: the shares rank nothing until it has "
                      "one again, and giving it one, by the `edge` op of the move above with no `unedge`, is the next thing "
                      "done.", flat(text()))
        mend = filled(self.move, dict(self.NAMES, NEW="ti-esti", ANCHOR="the other holds the work"),
                      [self.seq("ti-esti"), 0])[:1]
        seq = self.lands(mend)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            reading.reading(SITTING, "shares", [], home=self.h)
        self.assertNotIn(said, err.getvalue())
        with self.assertRaisesRegex(Refused, "^one-root"):
            core.undo(seq, SITTING)
        self.assertIn("`one-root`, or another rule of the check by its name, as a write is refused: what it puts back would "
                      "bring an error of structure with it", flat(text()))


class Undo(AtStore):
    def note(self, actor=RECORDER) -> int:
        return core.write([{"op": "item", "node": "canon", "kind": "note", "if_seq": self.seq("canon"),
                            "fields": {"body": {"section": "thesis", "body": "x"}}}], actor)["seq"]

    def test_a_recorder_s_write_and_the_undo_itself(self):
        self.assertIn("principal undo SEQ", blocks(text()))
        was = self.question("canon")["notes"]
        back = core.undo(self.note(), SITTING)["seq"]
        self.assertEqual(self.question("canon")["notes"], was)
        core.undo(back, SITTING)
        self.assertEqual(len(self.question("canon")["notes"]), len(was) + 1)

    def refused(self, why, seq):
        with self.assertRaisesRegex(Refused, re.escape(REFUSED_UNDO[why])):
            core.undo(seq, SITTING)

    def test_what_is_the_user_s_or_another_session_s(self):
        doc = [{"op": "row", "table": "page_doc", "key": {"name": "made-up"}, "fields": {"body": "x"}}]
        self.refused("user", core.write(doc, Actor(kind="principal", session="s9", call="made-up"))["seq"])
        self.refused("right", self.note(Actor(kind="principal", session="s9", call="made-up")))
        held = [{"op": "row", "table": "intent", "key": {"id": "i1"}, "fields": {"session": "s2", "what": "x"}}]
        self.refused("other", core.write(held, Actor(kind="sitting", session="s2", call="made-up"))["seq"])
        said = flat(text())
        self.assertIn("the import's or the user's own.", said)
        self.assertIn("`undo-the-user-s`: the user wrote it in the terminal, and no session undoes it.", said)
        self.assertIn("`undo-another-s`: it is what another session holds in hand", said)
        self.assertEqual([c.kind for c in S.commands("skills/office-hours/store/batch-point.md")
                          if c.text == "principal undo SEQ"], ["sitting", "principal"])

    def test_the_three_refusals(self):
        first = self.note()
        self.note()
        self.refused("later", first)
        self.refused("right", self.note(Actor(kind="dictate", session="s2", call="made-up")))
        self.refused("made", core.write([{"op": "node", "id": "new", "raiser": "ti-esti", "fields": {"question": "q"}}],
                                        RECORDER)["seq"])


class GivenUp(test_store_resend.Base):
    """`parts/record.md`: a line withdrawn is sent again by nobody."""

    def test_a_withdrawn_line_is_not_sent_again(self):
        with open(os.path.join(S.ROOT, S.RECORD), encoding="utf-8") as fh:
            said = flat(fh.read())
        named = said[said.index("Five refusals of a resend"):said.index("## When the store cannot be reached")]
        code = inspect.getsource(core) + inspect.getsource(journal)
        self.assertEqual(set(re.findall(r"`(resend-[a-z]+)`", named)), set(re.findall(r"\b(resend-[a-z]+): ", code)))
        self.assertIn("`resend-withdrawn`, or `line ID is withdrawn`: the line was given up and stays so. Send nothing again, "
                      "say it in one line and go on.", named)
        mine = self.failed(SITTING, [{"op": "row", "table": "page_doc", "key": {"name": "p"}, "fields": {"body": "x"}}])
        theirs = self.failed(RECORDER)
        for aid, why in ((mine, "^resend-withdrawn: "), (theirs, "resend-withdrawn|line a[0-9a-f]+ is withdrawn")):
            slots = journal.journal(self.home)
            slots.set(slots.find(aid)[0], pid=None)                          # its writer is gone
            core.withdraw(aid, "made up", SITTING)
            with self.assertRaisesRegex(Refused, why):
                core.write(None, SITTING, retry=aid)
            self.assertEqual(self.line(aid)["state"], "withdrawn")


class Exits(test_offsite.Base):
    """The sentence of each exit is the tool's: the four, by its own runs, against the text's table."""

    def test_each_exit_of_the_text_is_reached(self):
        said = exits_of(text())
        self.assertIn("goes with the next run", self.run_tool("check", offsite.WELL))
        self.assertIn("this close's copy goes with the next one", said[offsite.WELL])
        self.shows(began=1, ActiveState="activating")
        self.assertIn("running now", self.run_tool("check", offsite.RUNNING))
        self.assertIn("a run is under way", said[offsite.RUNNING])
        for kw, printed, row in ((dict(test_offsite.GOOD, ActiveState="failed"), "last run failed", "the last run failed"),
                                 (dict(began=50, ended=47), "36 hours", "none ended in the last 36 hours"),
                                 ({}, "no run", "none is known"),
                                 (dict(LoadState="not-found"), "not installed", "no such unit is installed here"),
                                 (dict(ActiveState=""), "cannot be read", "it cannot be read")):
            self.shows(**kw)
            self.assertIn(printed, self.run_tool("check", offsite.NOT_WELL))
            self.assertIn(row, said[offsite.NOT_WELL])
        with mock.patch.dict(os.environ, {offsite.UNIT_ENV: "x"}):
            self.assertIn("REFUSED:", self.run_tool("check", offsite.NOT_WELL))
        self.assertIn("`REFUSED:`", said[offsite.NOT_WELL])
        record.set_made_up(self.home, "files")
        self.assertIn("nothing to look for", self.run_tool("check", offsite.NOTHING))
        self.assertIn("nothing to look for", said[offsite.NOTHING])


if __name__ == "__main__":
    unittest.main()
