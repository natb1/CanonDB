"""The store's text of the AI's line (skills/office-hours/store/ai-line.md): its commands and ops run, as the text has them,
on a made-up store with every clean run stubbed; what the code can answer is in the text, from the code's own sets.

Run: cd tools && python3 -m unittest test_text_ai"""
import contextlib
import inspect
import io
import json
import os
import re
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
import test_store_ask as A  # noqa: E402
import test_store_draws as D  # noqa: E402
import test_text_store as S  # noqa: E402
from store import bound, cli, core, draws, rows, triage, view  # noqa: E402

PATH = "skills/office-hours/store/ai-line.md"
with open(os.path.join(S.ROOT, PATH), encoding="utf-8") as _fh:
    TEXT = _fh.read()
FLAT = re.sub(r"\s+", " ", TEXT)
#: reports asked for beyond what a view prints by name (core.py `_report_shape`)
REPORTS = set(view.REPORT_KINDS) | {"case", "late"}


def table(opening) -> dict:
    """{first cell's words in backticks: the row} of the table whose heading row opens so."""
    lines = TEXT.split("\n")
    at = next(i for i, ln in enumerate(lines) if ln.strip().startswith(opening))
    out = {}
    for ln in lines[at + 2:]:
        if not ln.strip().startswith("|"):
            break
        for word in re.findall(r"`([^`]+)`", ln.split("|")[1]):
            out[word] = ln
    return out


def refusals_of_place() -> set:
    """The words `place` refuses with, read from its source."""
    return set(re.findall(r"""Refused\(\s*f?["']([a-z][a-z-]*): """, inspect.getsource(draws)))


class Commands(D.Base):
    """The text's own lines and ops, filled and run."""

    def ops(self, holds, **fill):
        """(who is to write it, the ops) of the one JSON block that holds the words given, filled."""
        got = []
        blocks, _prose, _ = S.pieces(TEXT)
        for b in blocks:
            words = "\n".join(b.lines)
            if holds in words:
                got.append((S._hands(b.before, "sitting")[0], words))
        self.assertEqual(len(got), 1, holds)
        kind, words = got[0]
        for k, v in fill.items():
            self.assertRegex(words, r"\b%s\b" % k)
            words = re.sub(r"\b%s\b" % k, str(v), words)
        return kind, json.loads(words)

    def run_(self, kind, words, runner=None, code=0, stdin=None):
        env = K.call(self.h, kind, session="s1" if kind == "sitting" else "s2", agent_id=None if kind == "sitting" else "h1")
        out, err = io.StringIO(), io.StringIO()
        held = io.TextIOWrapper(io.BytesIO((stdin or "").encode()))
        with mock.patch.dict(os.environ, {"PRINCIPAL_CALL": env["PRINCIPAL_CALL"]}), mock.patch.object(sys, "stdin", held), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            got = cli.main(list(words), runner=runner)
        self.assertEqual(got, code, out.getvalue() + err.getvalue())
        self.said = getattr(self, "said", "") + (out.getvalue() + err.getvalue() if kind == "sitting" else "")
        return json.loads(out.getvalue())

    def write(self, kind, ops, code=0):
        return self.run_(kind, ["write", "--from", "-"], stdin=json.dumps(ops), code=code)

    def file(self, body):
        self.n += 1
        path = os.path.join(os.path.dirname(self.h), "f%d" % self.n)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body if isinstance(body, str) else json.dumps(body))
        return path

    def aim(self, form, runner=None, code=0, **fill):
        kind, words = self.line("principal draft-question LINE " + form, LINE="L1", **fill)
        return self.run_(kind, words, runner=runner, code=code)

    def node_aim(self, one, other, **kw):
        kind, words = self.line("principal draft-question LINE node:", LINE="L1", RID=one)
        return self.run_(kind, [w.replace("RID", str(other)) for w in words], **kw)

    def line(self, opening, **fill):
        """(who runs it, its words) of the one block line of the text that opens so, filled once for each word given."""
        got = [c for c in S.commands(PATH) if c.block is not None and c.text.startswith(opening)]
        self.assertEqual(len(got), 1, opening)
        words = got[0].text
        for k, v in fill.items():
            self.assertRegex(words, r"\b%s\b" % k)
            words = re.sub(r"\b%s\b" % k, str(v), words, count=1)
        return got[0].kind, S._shell(words)

    def test_the_order(self):
        """Draft, answer, compare, place; and nothing the sitting was printed holds a word of an answer."""
        model = A.model(question=A.Q1, answer=[D.TEXT % "one", D.TEXT % "two", D.TEXT % "three"])
        d = self.node_aim(self.alpha, self.one, runner=model)
        self.assertEqual((d["verdict"], "question_sha" in d, "turn" in d), ("clear", True, True))
        kind, words = self.line("principal answer", TURN=d["turn"])
        a = self.run_(kind, words, runner=model)
        self.assertEqual([set(t) for t in a["turns"]], [{"id", "draw_index", "output_sha", "blind"}] * 3)
        self.assertEqual(a["refused_draws"], 0)
        # the comparing run reads the draws, and the sitting may not
        self.assertIn(D.MARK, json.dumps(self.run_("comparer", ["drawn", "--line", "L1"])))
        self.run_("sitting", ["drawn", "--line", "L1"], code=4)
        said = self.write("comparer", {"ops": [{"op": "owed", "kind": "report", "text": json.dumps(
            {"kind": "divergence", "rid": self.one})}]})
        self.assertTrue(said["ok"])
        kind, words = self.line("principal draw", TURN=d["turn"])
        self.assertEqual(self.run_(kind, words, runner=model)["draw_index"], 4)
        first = min(a["turns"], key=lambda t: t["draw_index"])["id"]
        kind, ops = self.ops('"place"', TURN=first)
        self.assertEqual(kind, "ai-recorder")
        self.write("sitting", ops, code=4)
        placed = self.write(kind, ops)["placed"][0]
        self.assertEqual(placed["turn"], first)
        # the next question is drawn under the rid the reply gave
        d2 = self.aim("'new:", RID=placed["rid"], TOPIC="what the thing is for", runner=A.model(question=A.Q2))
        self.assertEqual(self.q("SELECT json_extract(meta, '$.aim') FROM turn WHERE id=?", (d2["turn"],)),
                         [("new:%d:what the thing is for" % placed["rid"],)])
        rounds = self.run_(*self._inline("principal rows round --line LINE", LINE="L1"))
        self.assertEqual([r["turn"] for r in rounds["rows"]], [d["turn"], d2["turn"]])
        for word in (D.MARK, "Weigh", "Presupposes"):
            self.assertNotIn(word, self.said)

    def _inline(self, words, **fill):
        got = [c for c in S.commands(PATH) if c.text == words]
        self.assertTrue(got, words)
        for k, v in fill.items():
            words = re.sub(r"\b%s\b" % k, v, words)
        return got[0].kind, S._shell(words)

    def test_an_aim_of_the_user_s_nodes_alone_is_never_placed(self):
        self.assertIn("An aim that names nodes of the user's side alone gives an answer that can never be placed.", FLAT)
        _d, (first,) = self.draws_of(aim="node:%d:unsettled" % self.alpha, answers=[D.TEXT % "one"])
        self.refused("no-parent", first)

    def test_held_and_the_user_s_word(self):
        held = A.model(question="Would a made-up name do?", verdict=A.HELD)
        d = self.node_aim(self.alpha, self.one, runner=held)
        self.assertEqual((d["verdict"], d["class"]), ("held", "names"))
        kind, words = self.line("principal answer", TURN=d["turn"])
        self.run_(kind, words, code=4)
        owed = self.run_(*self.line("principal owed"))["owed"]
        self.assertTrue(owed[0]["id"].startswith("report-held-"))
        self.assertEqual(json.loads(owed[0]["text"])["question"], "Would a made-up name do?")
        _k, body = self.ops('"artifact_id"', ID="act-9", SHA=d["question_sha"])
        kind, words = self.line("principal inbox add", FILE=self.file(body))
        self.run_(kind, words)
        kind, words = self.line("principal verdict SHA approved", SHA=d["question_sha"], ID="act-9")
        self.assertEqual(self.run_(kind, words)["to"], "approved")
        self.assertEqual(self.run_("sitting", ["owed"])["owed"], [])          # "It closes the report itself."
        _k, body = self.ops('"artifact_id"', ID="act-10", SHA=d["question_sha"])
        body["body"]["word"] = "refused"
        self.run_("sitting", ["inbox", "add", self.file(body)])
        kind, words = self.line("principal verdict SHA refused", SHA=d["question_sha"], ID="act-10")
        self.run_(kind, words, code=4)                                         # from held only

    def test_the_redraft_is_spent(self):
        for n in range(2):
            self.node_aim(self.alpha, self.one, runner=A.model(question="Would name %d do?" % n, verdict=A.HELD))
        got = self.node_aim(self.alpha, self.root, runner=A.model(), code=4)      # another pairing, the same user's row
        self.assertIn("the redraft is spent", got["error"])
        self.assertIn("the redraft is spent", table("| it prints |"))

    def test_no_question(self):
        for last, why in (("NO QUESTION", "answer"), ("NO QUESTION PARTICULARS", "particulars")):
            d = self.node_aim(self.alpha, self.one, runner=A.model(question=last))
            self.assertIsNone(d["question"])
            text = [json.loads(o["text"]) for o in self.run_("sitting", ["owed"])["owed"] if o["id"] == d["report"]][0]
            self.assertEqual((text["kind"], text["why"]), ("noquestion", why))
            self.assertIn("At `%s`" % why, FLAT)

    def test_a_case_goes_to_the_prior(self):
        model = A.model(question=A.Q3)
        d = self.aim("case:", CASE_ID="c1", runner=model)
        kind, words = self.line("principal answer", TURN=d["turn"])
        said = self.run_(kind, words, runner=model, code=4)["error"]
        self.assertIn("a case's question goes to seal-turn prior", said)
        self.assertIn("`a case's question goes to seal-turn prior`", FLAT)
        kind, words = self.line("principal seal-turn prior", TURN=d["turn"])
        got = self.run_(kind, words, runner=model)
        self.assertNotIn("PRIORBODYMARK", json.dumps(got))
        got = self.run_("sitting", ["open-seal", got["seal"], "--answer", self.file("go ahead, for a made-up reason")])
        self.assertIsNone(got["body"])
        kind, words = self.line("principal grade", CASE_ID="c1")
        self.assertEqual(self.run_(kind, words, runner=K.Stub(["agrees"]))["grade"], "agrees")
        self.assertEqual(self.q("SELECT target FROM prediction"), [("prior",)])

    def test_the_leak(self):
        d, (first, _second) = self.draws_of()
        sha = self.q("SELECT question_sha FROM turn WHERE id=?", (first,))[0][0]
        rid, ord_ = self.fresh_word().split(":")[1:]
        kind, words = self.line("principal verdict SHA leak", SHA=sha, RID=rid, ORD=ord_)
        got = self.run_(kind, words)
        self.assertEqual((got["to"], got["cleared"], "reported" in got), ("leak", 2, True))
        self.refused("leaked", first)

    def test_the_sitting_s_own_rows(self):
        self.write("comparer", {"ops": [{"op": "owed", "kind": "report", "text": json.dumps(
            {"kind": "case", "rids": [self.alpha]})}]})
        oid = self.q("SELECT id FROM owed WHERE closed IS NULL")[0][0]
        kind, ops = self.ops('"case_node"', CASE_ID="c9", SITUATION="a made-up situation", RID=self.alpha)
        self.write(kind, ops)
        self.assertEqual(self.q('SELECT situation, verdict, state FROM "case" WHERE id=?', ("c9",)),
                         [("a made-up situation", None, "open")])
        kind, ops = self.ops('"close_owed"', ID=oid, WHAT="c9")
        self.write(kind, ops)
        self.assertEqual(self.q("SELECT closed_to FROM owed WHERE id=?", (oid,)), [("c9",)])

    def test_proposals(self):
        said = self.write("comparer", {"ops": [{"op": "row", "table": "proposal", "key": {"id": "p0123456789ab"}, "fields": {
            "op": "move", "trigger": "check error", "state": "open", "by": "comparer", "a": "beta", "b": "gamma"}}]})
        got = self.run_(*self.line("principal rows proposal"))
        self.assertEqual([(r["a"], r["b"], r["op"], r["state"]) for r in got["rows"]], [("beta", "gamma", "move", "open")])
        kind, ops = self.ops('"proposal"', ID="p0123456789ab", SEQ=said["seq"])
        self.assertEqual(kind, "principal")
        self.write("sitting", ops, code=4)
        core.write(ops["ops"], K.actor(kind), home=self.h)
        self.assertEqual(self.run_("sitting", ["rows", "proposal"])["rows"][0]["state"], "made")

    def test_a_placing_withdrawn(self):
        _d, (first, _second) = self.draws_of()
        rid = self.place(first)["rid"]
        n = self.node(rid)
        self.run_("sitting", ["undo", str(n["seq"])], code=4)
        kind, ops = self.ops('"withdraw_node"', NODE=n["id"], SEQ=n["seq"], REASON="a made-up reason")
        self.assertEqual(kind, "principal")
        self.assertIn("principal", [c.kind for c in S.commands(PATH) if c.text == "principal find WORDS"])
        core.write(ops["ops"], K.actor(kind), home=self.h)
        self.assertEqual(self.node(rid)["state"], "withdrawn")

    def test_the_builder_s_view(self):
        got = [c for c in S.commands(PATH) if c.text.startswith("principal view")]
        self.assertEqual([(c.kind, c.text) for c in got], [("ai-work", "principal view ai SCOPE --out FILE")])


class WhatTheCodeCanSay(unittest.TestCase):
    def test_every_verdict(self):
        states = set(bound.FIRST) | {to for _frm, to in bound.MOVES}
        words = set(re.findall(r"`([a-z]+)`", " ".join(table("| it prints |").values())))
        self.assertGreater(len(states), 4)
        self.assertFalse(states - words)

    def test_every_class_of_a_held_question(self):
        said = FLAT[FLAT.index("*Held.*"):FLAT.index("*No question.*")]
        # what judge and judge_text give besides a class of private fact
        others = set(re.findall(r"""_out\("held", "([a-z]+)\"""", inspect.getsource(triage))) | {"malformed", "unsettled"}
        self.assertLessEqual({"fault", "unreadable"}, others)
        for cls in set(triage.CLASSES) | others:
            self.assertIn("`%s`" % cls, said)

    def test_every_report_kind(self):
        self.assertEqual(set(table("| kind |")), REPORTS)
        self.assertIn('| {"case", "late"}', inspect.getsource(core._report_shape))

    def test_every_refusal_of_a_placing(self):
        words = refusals_of_place()
        self.assertGreater(len(words), 10)
        self.assertEqual(set(table("| the word |")), words)

    def test_the_words_after_which_the_question_is_worded_anew(self):
        rows_ = table("| the word |")
        self.assertIn("the question is worded anew", rows_["no-hinge"])
        self.assertIn("the same", rows_["not-carried"])

    def test_every_proposal(self):
        self.assertEqual(set(table("| `op` |")), set(rows.OPS) | {rows.NO_WORD})
        said = FLAT[FLAT.index("## Proposals"):FLAT.index("## The rules of the line")]
        for state in rows.STATES:
            self.assertIn("`%s`" % state, said)

    def test_the_default_of_draws(self):
        self.assertEqual(cli.parse(["answer", "t"]).draws, 3)
        self.assertIn("three unless the user says otherwise", FLAT)


class WhatItNeverSays(unittest.TestCase):
    def test_the_sitting_reads_nothing_of_the_ai_s(self):
        for c in S.commands(PATH):
            if c.kind == "sitting":
                self.assertNotRegex(c.text, r"principal (?:drawn|view|export|reading (?:hinges|again))", c.text)
        self.assertIn("**The speaker never holds the AI's side.** It reads no answer, asks no helper for the words of one, and "
                      "takes none from a reply that holds one", FLAT)
        self.assertIn("The words are not printed: take nothing of them, and ask for none.", FLAT)

    def test_the_draws_are_the_user_s_to_read(self):
        self.assertEqual({c.kind for c in S.commands(PATH) if c.text.startswith("principal drawn")}, {"principal"})

    def test_what_is_gone(self):
        for word in ("clean_turn", "packet.py", "ai_tab", "hinges.py", "lead.py", "question-reader", "`lead`", "`turn` job",
                     "stated position", "$SCRATCH/lines", "$SCRATCH/sealed", "graph.json", "op_id", "ai_root", "the principal"):
            self.assertNotIn(word, TEXT)
        self.assertNotRegex(TEXT, "[\u2013\u2014]")


class TheRules(unittest.TestCase):
    def test_the_numbers_other_parts_cite(self):
        rules = TEXT[TEXT.index("## The rules of the line"):]
        self.assertEqual(re.findall(r"^(\d+)\. \*\*([^*]+)\*\*", rules, re.M), [
            ("1", "The order."), ("2", "Intention is carried by the line."), ("3", "What a question may carry."),
            ("4", "Draws."), ("5", "On a divergence."), ("6", "A budget of clean turns."),
            ("7", "What is acted on is the AI's action."), ("8", "Four signals before a constraint binds."),
            ("9", "What is recorded."), ("10", "Every presupposition is a hinge."),
            ("11", "New ideas in the draws come back to the user.")])

    def test_the_sentences_that_carry_them(self):
        for words in (
                "when a build is first owed",
                "The user's requirement is recorded on the user's side first",
                "Nothing is built straight from the user's words unless the user asks for that explicitly, once",
                "**When the speaker asks for a bootstrap.**",
                "The speaker puts a request for a bootstrap unasked where one of three cases holds, and only then.",
                "is a `review` that asks for a grant, so it carries no recommendation",
                "until the build is approved, merged and loaded, the speaker says the process has not changed",
                "A question of how stands only beneath an answer of why.",
                "none is chosen by what it says, and the first kept is the answer of record",
                "After two redraws of one divergence, the default",
                "The user's position is never put to the answerer.",
                "A line spends at most twenty-four clean turns, the default",
                "naming the answers it rests on by `rid`, so that the user is prompted to review it",
                "marked stale by a later note; a mechanism standing as a principle",
                "**No graph is left in an error state: the AI's own.**",
                "with no question put to the user for it",
                "Only the user's word moves it.",
                "put with no recommendation, since it states no position of the user's",
                "An idea is never put to the AI's record unasked.",
                "saying that an idea no report names is seen in no other way",
                "An arrangement needs no approval, since no word of the user's changes.",
                "that is owed, an open requirement, and the speaker neither computes it nor guesses it"):
            self.assertIn(words, FLAT)


if __name__ == "__main__":
    unittest.main()
