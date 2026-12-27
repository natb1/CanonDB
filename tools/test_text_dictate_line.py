"""skills/dictate/store-line.md: its command lines and example rows, taken out of the text, filled and run as kind
`dictate` over a made-up store; and the sentences of it that carry a rule. No model is called: a dictated question is
judged by none."""

import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unittest

import store_testkit as K
import test_text_store as S
from store import ask, cli, core, paths, transfer
from store.roles import Refused

PATH = "skills/dictate/store-line.md"
FILE = os.path.join(S.ROOT, PATH)
T = "2030-01-02T03:04:05Z"


def text():
    with open(FILE, encoding="utf-8") as fh:
        return fh.read()


def flat(s):
    return " ".join(s.split())


def section(said, head):
    """The words under a head, to the next one."""
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(head), said, re.M | re.S)
    if m is None:
        raise AssertionError("no head %r" % head)
    return m[1]


def shown(said, head, holds):
    """The one JSON example under a head that holds the words `holds`, as it stands."""
    got = [b for b in ("\n".join(b.lines) for b in S.pieces(section(said, head))[0]) if b[:1] == "{" and holds in b]
    if len(got) != 1:
        raise AssertionError("%d examples with %r under %r" % (len(got), holds, head))
    return got[0]


def lines_of(said, head):
    """The `principal` lines in blocks under a head."""
    return [b.lines[0] for b in S.pieces(section(said, head))[0] if b.lines[0].startswith("principal ")]


def filled(s, **names):
    """The text with its placeholders filled, whole words only."""
    return s if not names else re.sub(r"\b(%s)\b" % "|".join(names), lambda m: str(names[m[0]]), s)


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.r = K.seed(self.h)
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        self.scratch = os.path.join(root, "made-up", "scratchpad")
        os.makedirs(self.scratch)
        self.n = 0
        self.said = text()

    def file(self, body):
        self.n += 1
        p = os.path.join(self.scratch, "f%d.json" % self.n)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(body if isinstance(body, str) else json.dumps(body))
        return p

    def run_(self, line, kind="dictate", code=0, **names):
        """One line of the text, filled and run: what it printed, or at another code what it said."""
        os.environ["PRINCIPAL_CALL"] = K.call(self.h, kind)["PRINCIPAL_CALL"]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            got = cli.main(filled(line, **names).split()[1:])
        self.assertEqual(got, code, (line, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue()) if code == 0 else out.getvalue() + err.getvalue()

    def write(self, ops, kind="dictate", code=0):
        return self.run_("principal write --from FILE", kind, code, FILE=self.file(ops))

    def q(self, sql, *a):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def node(self, nid):
        return self.run_("principal show NODE --whole", NODE=nid)["node"]

    def open(self):
        return self.open_at("beta")

    def open_at(self, node):
        """The text's own line, opened by the text's own two lines -> its id."""
        head = "A contradiction opens a line"
        doc = json.loads(filled(shown(self.said, head, '"kind"'), NODE=node, PROJECT="p1"))
        make, land = lines_of(self.said, head)
        self.run_(land, FILE=self.file(self.run_(make, FILE=self.file(doc), T=T)))
        return doc["id"]

    def round(self, line, state, body, rid=None):
        """A round by the text's own lines; the state is the one asked for."""
        new, _put, old = lines_of(self.said, "The rounds")
        given = re.sub(r"--state \w+", "--state " + state, new if rid is None else old)
        ops = self.run_(given, LINE=line, ROUND=rid, FILE=self.file(body))
        self.write(ops)
        return ops["ops"][0]["key"]["id"]


class TheLine(Base):
    def test_a_contradiction_changes_no_node(self):
        was = self.q("SELECT * FROM node"), self.q("SELECT * FROM thesis"), self.q("SELECT * FROM edge")
        lid = self.open()
        self.assertEqual((self.q("SELECT * FROM node"), self.q("SELECT * FROM thesis"), self.q("SELECT * FROM edge")), was)
        self.assertEqual(self.q("SELECT state FROM line WHERE id=?", lid), [("open",)])
        self.assertEqual(self.q("SELECT t.actor FROM line l JOIN txn t ON t.seq=l.seq WHERE l.id=?", lid), [("dictate",)])
        self.run_("principal ops lines order --shares FILE --at T", "sitting", FILE=self.file({"beta": 0.5}), T=T)   # sound

    def test_a_round_from_drafted_to_closed(self):
        """The two examples of a round's body, one laid over the other; each state the text gives is one the code takes."""
        lid = self.open()
        first = json.loads(shown(self.said, "The rounds", '"predicted"'))
        then = json.loads(shown(self.said, "The rounds", '"admission"'))
        rid = self.round(lid, "drafted", first)
        self.assertEqual(rid, "r1")
        for state, body in (("asked", {}), ("answered", then), ("closed", {})):
            self.assertEqual(self.round(lid, state, body, rid), "r1")
            self.assertEqual(self.q("SELECT state FROM line_round WHERE line=?", lid), [(state,)])
        got = self.run_("principal rows round rN --line LINE", rN="r1", LINE=lid)["row"]["body"]
        self.assertEqual(got, {**first, **then})
        self.assertEqual(self.round(lid, "open", {"parked": "a made-up thing"}), "r2")
        states = re.findall(r"^\| `(\w+)` \|", section(self.said, "The rounds"), re.M)
        from hypo import lines
        self.assertEqual(sorted(states), sorted(lines.ROUND_STATES))

    def test_a_stale_round_is_run_again(self):
        lid = self.open()
        self.round(lid, "drafted", {"question": "one"})
        _new, put, old = lines_of(self.said, "The rounds")
        ops = self.run_(old, LINE=lid, ROUND="r1", FILE=self.file({"admission": "a"}))
        self.write(self.run_(put, LINE=lid, ROUND="r1"))
        self.assertIn("STALE", self.write(ops, code=3))
        self.assertIn("at `STALE`, run it again", flat(self.said))

    def test_closing_and_ordering_are_a_sittings(self):
        lid = self.open()
        for line in ("principal ops lines close %s --sentence s --by-answer a --at %s" % (lid, T),
                     "principal ops lines order --at %s" % T):
            self.assertIn("may not read what a line says", self.run_(line, code=4))
        self.run_("principal ops lines order --shares FILE --at %s" % T, "sitting", FILE=self.file({"beta": 0.5}))
        self.assertNotRegex(self.said, r"ops lines (?:close|order)")
        self.assertIn("Closing a line, ordering the lines and grading in the record of predictions are a sitting's alone",
                      flat(self.said))

    def test_the_first_round_says_what_the_line_is_on(self):
        """This role is shown no title: without that round the next session could not tell the line."""
        self.open()
        self.assertNotIn("Letters before errands", json.dumps(self.run_("principal lines")))
        self.assertIn("4. Write its first round, state `open`", self.said)

    def test_taken_up_again_from_the_store_alone(self):
        lid = self.open()
        for state in ("closed", "answered", "asked"):
            self.round(lid, state, {"question": state})
        got = {l["id"]: l for l in self.run_("principal lines")["lines"]}
        self.assertEqual([r["state"] for r in got[lid]["rounds"]], ["answered", "asked"])
        got = self.run_("principal rows round --line LINE", LINE=lid)
        self.assertEqual([(r["id"], r["state"]) for r in got["rows"]], [("r1", "closed"), ("r2", "answered"), ("r3", "asked")])
        said = section(self.said, "Taken up again")
        for line in ("principal lines", "principal rows round --line LINE", "principal rows round rN --line LINE"):
            self.assertIn("`%s`" % line, said)
        for state in ("drafted", "asked", "answered"):
            self.assertIn("at `%s`:" % state, said)

    def test_the_user_reads_it(self):
        lid = self.open()
        self.round(lid, "asked", {"question": "one"})
        self.assertEqual(self.run_("principal rows round --line LINE", "principal", LINE=lid)["held"], 0)
        self.run_("principal rows round r1 --line LINE", "principal", LINE=lid)
        self.assertIn("owner, in the terminal: `principal rows round --line LINE`, then `principal rows round rN --line LINE`",
                      flat(section(self.said, "What the user is told")))


class TheFault(Base):
    def rows(self):
        return filled(shown(self.said, "A stated fault", '"fault"'), NODE="beta", T=T)

    def test_the_case_lands_and_mends_nothing(self):
        was = self.q("SELECT * FROM node"), self.q("SELECT * FROM thesis")
        ops = json.loads(self.rows())
        self.write(ops)
        cid = ops["ops"][0]["key"]["id"]
        self.assertEqual((self.q("SELECT * FROM node"), self.q("SELECT * FROM thesis")), was)
        self.assertEqual(self.q('SELECT source, voice, state, said_at, seal FROM "case" WHERE id=?', cid),
                         [("fault", "user", "open", T, None)])
        land, read = lines_of(self.said, "A stated fault")
        self.assertEqual(land, "principal write --from FILE")
        row = self.run_(read, CASE=cid)["row"]
        self.assertEqual(row["nodes"], [{"node": "beta", "thesis": 0}])
        self.assertEqual((row["situation"], row["verdict"], row["reason"]),
                         tuple(ops["ops"][0]["fields"][k] for k in ("situation", "verdict", "reason")))

    def test_with_no_node_the_second_row_is_left_out(self):
        ops = json.loads(self.rows())
        self.write({"ops": ops["ops"][:1]})
        self.assertIn("leave the second row out", flat(self.said))

    def test_a_sitting_writes_it_itself(self):
        self.write(self.rows(), "sitting")


class TheAsk(Base):
    HEAD = "An ask for the AI's record"

    def asked(self, lid, mark=True):
        """Steps 2 and 3 by the text's own ops -> (the number of the node, the row)."""
        n = self.node("beta")
        self.write(filled(shown(self.said, self.HEAD, '"thesis"'), NODE="beta", SEQ=n["seq"], N=1))
        if mark:
            self.write(filled(shown(self.said, self.HEAD, '"set"'), NODE="beta", SEQ=self.node("beta")["seq"], N=1, LINE=lid))
        return n["rid"], "thesis:%d:1" % n["rid"]

    def draft(self, lid, aim, row, **kw):
        line, = lines_of(self.said, self.HEAD)
        return self.run_(line, LINE=lid, AIM=aim, ROW=row, **kw)

    def test_approved_by_its_origin(self):
        lid = self.open()
        rid, row = self.asked(lid)
        got = self.draft(lid, "node:%d:unsettled" % rid, row)
        self.assertEqual((got["verdict"], got["origin"]), ("approved", "dictated"))
        self.assertEqual(self.q("SELECT state FROM line_round WHERE line=?", lid), [("approved",)])
        self.assertEqual(self.q("SELECT count(*) FROM turn WHERE kind='triage'"), [(0,)])

    def test_without_the_mark_it_is_refused_in_the_words_given(self):
        lid = self.open()
        rid, row = self.asked(lid, mark=False)
        words = "is not marked as a question dictated for line"
        self.assertIn(words, self.draft(lid, "node:%d:unsettled" % rid, row, code=4))
        self.assertIn("`%s`" % words, self.said)

    def test_the_mark_replaces_extra_whole(self):
        n = self.node("beta")
        self.write({"ops": [{"op": "set", "node": "beta", "if_seq": n["seq"], "fields": {"extra": {"kept": 1}}}]})
        self.asked(self.open())
        self.assertNotIn("kept", self.node("beta")["extra"])
        self.assertIn("`extra` is replaced whole, so give all that `principal show NODE --whole` prints under `extra`",
                      flat(self.said))

    def test_answered_in_a_sitting_and_placed_under_a_node_of_the_ais(self):
        """On the user's node alone the answer has nowhere to stand; the sitting's second draft stays approved."""
        lid = self.open()
        rid, row = self.asked(lid)
        first = self.draft(lid, "node:%d:unsettled" % rid, row)
        with self.assertRaises(Refused):
            ask.answer(K.actor("dictate"), first["turn"], draws=1, runner=K.Stub(), home=self.h)
        sit = K.actor("sitting")
        got = ask.answer(sit, first["turn"], draws=1, runner=K.Stub(), home=self.h)["turns"][0]["id"]
        with self.assertRaisesRegex(Refused, "no-parent"):
            core.write([{"op": "place", "turn": got}], K.actor("ai-recorder"), home=self.h)
        again = self.draft(lid, "node:%d,%d:unsettled" % (rid, self.r["ai-one"]), row, kind="sitting")
        self.assertEqual(again["verdict"], "approved")
        got = ask.answer(sit, again["turn"], draws=1, runner=K.Stub(), home=self.h)["turns"][0]["id"]
        self.assertEqual(self.q("SELECT node FROM turn WHERE id=?", got), [(self.r["ai-one"],)])

    def test_the_check_finds_nothing_new(self):
        """On a store the check passes, the rows of an ask and of a fault leave it so; without its state the thesis makes
        the whole record unreadable to it."""
        self.h = K.home(self)
        with open(os.path.join(S.ROOT, "tools", "fixtures", "valid.json"), encoding="utf-8") as fh:
            nid = next(q["id"] for q in json.load(fh)["questions"] if q["answerer"] == "principal")
        root = self.file([])
        transfer.import_graph(os.path.join(S.ROOT, "tools", "fixtures", "valid.json"), ai_root=root, actor=K.IMPORTER,
                              home=self.h)
        self.assertEqual(self.run_("principal check", "sitting")["errors"], 0)
        lid = self.open_at(nid)
        was = json.loads(self.node(nid)["extra"])
        op = json.loads(filled(shown(self.said, self.HEAD, '"thesis"'), NODE=nid, SEQ=self.node(nid)["seq"], N=1))
        bare = json.loads(json.dumps(op))
        del bare["ops"][0]["fields"]["state"]
        got = self.write(bare)
        self.assertIn("missing 'state'", self.run_("principal check", "sitting", code=1))
        self.run_("principal undo SEQ", SEQ=got["seq"])
        op["ops"][0]["if_seq"] = self.node(nid)["seq"]
        self.write(op)
        mark = json.loads(filled(shown(self.said, self.HEAD, '"set"'), NODE=nid, SEQ=self.node(nid)["seq"], N=1, LINE=lid))
        mark["ops"][0]["fields"]["extra"].update(was)
        self.write(mark)
        self.write(filled(shown(self.said, "A stated fault", '"fault"'), NODE=nid, T=T))
        self.assertEqual(self.run_("principal check", "sitting")["errors"], 0)

    def test_what_the_user_is_told(self):
        said = flat(section(self.said, self.HEAD))
        for s in ("with no check of what it gives away",
                  "it holds nothing of the user's record, no person, sum or date, and no hint of the answer",
                  "it is answered in the next sitting, not here"):
            self.assertIn(s, said)


class TheInterview(Base):
    HEAD = "An interview's line"

    def admitted(self):
        for n in (1, 2, 3):
            got = self.run_("principal admit --n N --from FILE", "interview", N=n,
                            FILE=self.file({"section": "admissions", "text": "a made-up admission %d" % n}))
        return got["line"]

    def test_read_back_whole(self):
        lid = self.admitted()
        every, one = lines_of(self.said, self.HEAD)
        got = self.run_(every, LINE=lid)
        self.assertEqual(([r["id"] for r in got["rows"]], got["held"]), (["r1", "r2", "r3"], 0))
        for r in got["rows"]:
            body = self.run_(one, rN=r["id"], LINE=lid)["row"]["body"]
            self.assertEqual(sorted(body), ["section", "text"])
            self.assertTrue(body["text"].endswith(r["id"][1:]))

    def test_nothing_is_written_on_it(self):
        lid = self.admitted()
        ops = self.run_("principal ops lines round --line LINE --state asked", LINE=lid)
        self.assertIn("interview-line", self.write(ops, code=4))
        self.assertIn("Nothing is written on that line: `interview-line` is the refusal.", flat(self.said))

    def test_a_sitting_does_not_see_it(self):
        lid = self.admitted()
        words = "no such line for this kind (the whole id)"
        self.assertIn(words, self.run_("principal rows round --line LINE", "sitting", code=4, LINE=lid))
        said = flat(section(self.said, self.HEAD))
        self.assertIn("`%s`" % words, said)
        self.assertIn("told to start this entry point in a new session", said)
        self.assertNotIn(lid, [x["id"] for x in self.run_("principal lines")["lines"]])
        self.assertIn("An interview's line is never on the page.", flat(self.said))


#: each a sentence that carries a rule, under its head, and a word of it whose loss turns the rule
RULES = [
    ("What the user's words are", "ask the user one question, alone in the message, and wait", "alone"),
    ("What the user's words are", "Never pick the likelier and go on.", "Never"),
    ("A contradiction opens a line", "Change no node for it.", "no"),
    ("A contradiction opens a line", "say what is in question and never what you expect the user to answer", "never"),
    ("The rounds", "It holds admissions, never a transcript", "never"),
    ("The rounds", "never word for word at length", "never"),
    ("The rounds", "No date, sum or person's name enters it", "No"),
    ("The rounds", "stays in the store and goes nowhere else", "nowhere"),
    ("Before a question", "would the answer change a node in scope? If not, it is not asked", "not"),
    ("Before a question", "A question the record already answers is not put.", "not"),
    ("Before a question", "that principle is asked, in the user's terms and with a case, never in the tooling's", "never"),
    ("Before a question", "write it to the store; only then put the question", "only"),
    ("Before a question", "never let the question lean toward it", "never"),
    ("The step", "One question a message.", "One"),
    ("The step", "no recommendation, no tradition, no hint of what is expected", "no"),
    ("The step", "what tradition says for and against the **previous** answer", "**previous** "),
    ("The step", "let the user confirm or correct the restatement; then write the round", "then"),
    ("The step", "Do not praise an answer or soften a draft to please.", "not"),
    ("The step", "**No action is taken in a dictation.**", "No"),
    ("When to stop", "A line does not end at an answer.", "not"),
    ("When to stop", "every admission is carried by a row, that every row rests on one", "every"),
    ("When to stop", "A pointer is no carrier", "no"),
    ("When to stop", "**The writer does not review its own record.**", "not"),
    ("When to stop", "A dictation does not close its line.", "not"),
    ("A stated fault", "never your guess at one", "never"),
    ("A stated fault", "The case mends nothing.", "nothing"),
    ("An interview's line", "never a reason to change the standing answer in the same run", "never"),
    ("An interview's line", "Every admission ends in a row of the plan, in a line, or in a sentence to the user", "Every"),
    ("Taken up again", "asked for again and never written from memory", "never"),
    ("How a question is worded", "You assert nothing; a view of yours enters as a question or not at all.", "nothing"),
    ("How a question is worded", "Presuppose only what the asking makes true", "only"),
    ("How a question is worded", "One question a question", "One"),
    ("How a question is worded", "Never restate the term that raised it", "Never"),
    ("How a question is worded", "is broken down, not put off: ask the one it presupposes", "not"),
]


def lost(said):
    """The rules a text does not hold under their heads."""
    return [(h, s) for h, s, _ in RULES if s not in flat(section(said, h))]


class TheRules(unittest.TestCase):
    def test_each_stands_under_its_head(self):
        self.assertEqual(lost(text()), [])

    def test_a_text_that_turns_one_is_seen(self):
        said = flat(text().replace("\n## ", "\n@@ ")).replace("@@ ", "\n## ")
        for head, s, word in RULES:
            with self.subTest(rule=s):
                self.assertIn(s, said)
                heads = re.sub(r"\n## (%s) " % "|".join(re.escape(h) for h in dict.fromkeys(r[0] for r in RULES)),
                               r"\n## \1\n", said)
                self.assertEqual(lost(heads), [])
                self.assertIn((head, s), lost(heads.replace(s, s.replace(word, "", 1))))

    def test_the_eight_kinds_have_a_home(self):
        self.assertEqual(re.findall(r"^(\d)\. ", section(text(), "When to stop"), re.M), list("12345678"))

    def test_nothing_of_the_line_document(self):
        said = text()
        for word in ("line doc", "Claude Doc", "lease", "line.py", "fingerprint", "tab body", "the principal", "sealed/"):
            self.assertNotRegex(said, r"\b%s(?!\w)" % re.escape(word))
        self.assertNotRegex(said, r"Docs|\bcreate`")
        self.assertNotRegex(said, r"\b(?:he|she|his|her|him)\b")

    def test_every_line_is_one_the_kind_may_run(self):
        got = S.commands(PATH)
        self.assertGreater(len(got), 15)
        self.assertEqual([(c.text, S.check_line(c.text, c.kind, c.block is None)) for c in got
                          if S.check_line(c.text, c.kind, c.block is None)], [])


if __name__ == "__main__":
    unittest.main()
