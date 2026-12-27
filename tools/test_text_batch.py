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
import subprocess
import tempfile
import unittest

import offsite as offsite_tool
import test_offsite
import test_ops_inplace as ops_inplace
import test_text_store as S
from hypo import offsite, persist
from store import checkcmd, cli, core, reading
from store.roles import Actor, Refused, Stale

PART = os.path.join(S.ROOT, "skills", "office-hours", "store", "batch-point.md")
RECORDER = ops_inplace.RECORDER
SITTING = Actor(kind="sitting", session="s1", call="made-up")
HEADLINE = "Each side owes the other what only it can give."
BACKUP, START, CHECK, OFF = ("principal backup", "offsite.py start", "offsite.py check --wait 300", "state.py close")
REFUSED_UNDO = {"later": "a later write touched a row of seq",
                "made": "undo would delete a node; withdraw it instead",
                "right": "a recorder writes it: give the ops to a record job"}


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
    ("Moves and structure", "every node it alone raised gets another raiser in the same write"),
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
    ("Closing", "that the session's timed jobs end with it"),
)


def says_faults(words) -> list:
    return [(head, said) for head, said in SAYS if flat(said) not in flat(section(words, head))]


def order_faults(words) -> list:
    """The close: the last write, the store's copy, the copy off the machine asked for, looked at, the sitting off."""
    said = section(words, "Closing")
    said = said[said.index("**The order of the close**"):]
    at = [said.find(w) for w in ("1. the last write", BACKUP, START, CHECK, OFF)]
    return [] if -1 not in at and at == sorted(at) else [at]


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
        swapped = words.replace(START, "@@").replace(CHECK, START).replace("@@", CHECK)
        self.assertTrue(order_faults(swapped))
        self.assertTrue(order_faults(words.replace("1. the last write", "1. the last look")))

    def test_the_four_exits_are_the_tool_s(self):
        self.assertEqual(set(exits_of(text())),
                         {offsite.SAVED, offsite.NOT_SAVED, offsite.NOT_YET, offsite.NOTHING})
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

    def setUp(self):
        super().setUp()
        self.move, self.node, self.title, self.gone = shown_ops(section(text(), "Moves and structure"))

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

    def added(self) -> int:
        """The first two writes of a node added above."""
        names = dict(self.NAMES, NEW="new", QUESTION="What is owed first?", ROW="L1", PRESUPPOSED="that a debt has an order",
                     MODEL="m", HARNESS="h", CANON="c", ANCHOR="the other holds the work")
        seq = self.lands(filled(self.node, names))
        self.assertIn("missing 'title'", self.errors()["text"])
        names["ANCHOR"] = "Authority to act follows how settled the question is"
        return self.lands(filled(self.title, names, [seq]))

    def test_a_node_added_above(self):
        before = self.before()
        old = self.added()
        got = self.errors("--since", before)
        self.assertEqual(got["exit"], 0, got["text"])                   # no error while it waits for its answer
        self.assertEqual(self.raised_by("party"), ["ti-esti"])
        # the answer, which no op of this part gives
        new = core.write([{"op": "thesis", "node": "new", "ord": 0, "if_seq": self.seq("new"), "fields": {
            "title": "The standing.", "text": "The standing is owed first.", "state": "held", "assent": "made up"}}],
            RECORDER)["seq"]
        self.lands(filled(self.move, dict(self.NAMES, NEW="new", ANCHOR="The standing is owed"), [new, old]))
        self.assertEqual(self.raised_by("party"), ["new"])

    def test_the_child_moved_before_the_answer_has_no_raiser(self):
        """Why the text has the third write wait."""
        before, old = self.before(), self.added()
        core.write(filled(self.move, dict(self.NAMES, NEW="new", ANCHOR="x"), [self.seq("new"), old]), RECORDER)
        self.assertIn("nothing raises it", self.errors("--since", before)["text"])

    def test_every_field_of_the_node_is_needed(self):
        names = dict(self.NAMES, NEW="new", QUESTION="q", ROW="L1", PRESUPPOSED="p", MODEL="m", HARNESS="h", CANON="c")
        for field in ("kind", "state", "pressure", "body", "extra"):
            ops = filled(self.node, names)
            del ops[0]["fields"][field]
            ops[0]["id"] = "new-" + field
            core.write(ops, RECORDER)
            self.assertIn("(new-%s): missing" % field, self.errors()["text"])

    def test_a_node_withdrawn(self):
        before = self.before()
        self.lands(filled(self.gone, dict(self.NAMES, OTHER="party", CHILD="plato", NODE="canon", REASON="made up",
                                          ANCHOR="One side persists"), [self.seq("party"), self.seq("canon")]))
        self.assertEqual(self.show("canon")["node"]["state"], "withdrawn")
        self.assertIn("party", self.raised_by("plato"))
        self.assertRegex(self.errors("--since", before)["text"], r"ERROR vocabulary +canon ")

    def test_the_warn_of_two_entries_is_the_code_s(self):
        said = "the first is taken as its root, and the shares stand on it"
        self.assertIn(said, flat(text()))
        core.write([{"op": "unedge", "src": "ti-esti", "dst": "party", "kind": "term", "thesis": 0,
                     "if_seq": self.seq("ti-esti")}], RECORDER)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            reading.reading(SITTING, "shares", [], home=self.h)
        self.assertIn(said, err.getvalue())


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

    def test_the_three_refusals(self):
        first = self.note()
        self.note()
        self.refused("later", first)
        self.refused("right", self.note(Actor(kind="dictate", session="s2", call="made-up")))
        self.refused("made", core.write([{"op": "node", "id": "new", "raiser": "ti-esti", "fields": {"question": "q"}}],
                                        RECORDER)["seq"])


class Exits(test_offsite.Base):
    """The sentence of each exit is the tool's: the four, by its own runs, against the text's table."""

    def test_each_exit_of_the_text_is_reached(self):
        said = exits_of(text())
        self.run_tool("check", code=offsite.NOTHING)                    # no close has asked
        t0 = self.asked()
        self.stub("show", test_offsite.BUSY)
        self.run_tool("check", code=offsite.NOT_YET)
        self.stub("show", test_offsite.IDLE)
        copy = self.copy()
        self.say(t0 + 1, started=t0 + 1, copy=copy)
        self.assertIn("saved offsite at", self.run_tool("check", code=offsite.SAVED))
        t0 = self.asked()
        self.say(t0 + 2, started=t0 + 1, result="failed", exit="21")
        self.assertIn("not offsite", self.run_tool("check", code=offsite.NOT_SAVED))
        self.assertIn("holds the last write", said[offsite.SAVED])
        self.assertIn("not yet", said[offsite.NOT_YET])
        self.assertIn("did not go, or is not known", said[offsite.NOT_SAVED])
        self.assertIn("nothing", said[offsite.NOTHING])

    def test_the_wait_parses(self):
        self.assertEqual(offsite_tool.seconds("300"), 300.0)



if __name__ == "__main__":
    unittest.main()
