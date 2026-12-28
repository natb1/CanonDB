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
from store import bound, cli, core, draws, reads, roles, rows, triage, view  # noqa: E402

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
    return _refusals(inspect.getsource(draws)) - (_refusals(inspect.getsource(draws.unplace))
                                                  - _refusals(inspect.getsource(draws.place)))


def _refusals(source) -> set:
    return set(re.findall(r"""Refused\(\s*f?["']([a-z][a-z-]*): """, source))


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

    def test_the_number_of_the_ai_s_root(self):
        self.put(lambda t: t.put("node", {"owner": "principal", "id": "ai-root"}, {"root": 1, "seq": t.seq}), "root")
        got = self.run_(*self.line("principal rows ai-root"))
        self.assertEqual((got["rows"], got["held"]), ([{"rid": self.root}], 0))
        d = self.node_aim(self.alpha, got["rows"][0]["rid"], runner=A.model(question=A.Q1, answer=[D.TEXT % "one"]))
        self.assertEqual(d["verdict"], "clear")
        # a number of the user's is taken as an id is, and one of the AI's is a node that is not there
        self.assertEqual(self.run_(*self._inline("principal show RID", RID=str(self.alpha)))["node"]["id"], "alpha")
        self.assertIn("no node %d" % self.one, self.run_("sitting", ["show", str(self.one)], code=4)["error"])

    def test_a_leak_the_comparing_run_marks(self):
        """The comparer's own line marks it; the sitting sees the mark, and sets the placed answer aside for it."""
        draft, (first, _second) = self.draws_of()
        rid = self.place(first)["rid"]
        lines = [c.text for c in S.commands("agents/comparer.md") if c.text.startswith("principal verdict")]
        self.assertEqual(lines, ["principal verdict SHA leak"])
        sha = self.run_("comparer", ["drawn", draft])["questions"][0]["question_sha"]
        self.unplaced("not-leaked", rid, "leaked")
        self.assertEqual(self.run_("comparer", ["verdict", sha, "leak"])["to"], "leak")
        kind, words = self._inline("principal rows round --line LINE", LINE="L1")
        self.assertEqual([r["state"] for r in self.run_(kind, words)["rows"] if r["turn"] == draft], ["leak"])
        self.unplaced(None, rid, "leaked")
        self.assertEqual(self.node(rid)["state"], "withdrawn")
        self.refused("leaked", first)

    def test_a_leak_of_a_question_the_user_approved(self):
        d = self.node_aim(self.alpha, self.one, runner=A.model(question="Would a made-up name do?", verdict=A.HELD))
        self.run_("sitting", ["inbox", "add", self.file({"artifact_id": "act-1", "kind": "verdict", "body": {
            "question_sha": d["question_sha"], "word": "approved"}})])
        self.run_("sitting", ["verdict", d["question_sha"], "approved", "--by", "inbox:act-1"])
        self.assertIn("users-word", self.run_("comparer", ["verdict", d["question_sha"], "leak"], code=4)["error"])
        rid, ord_ = self.fresh_word().split(":")[1:]
        kind, words = self.line("principal verdict SHA leak", SHA=d["question_sha"], RID=rid, ORD=ord_)
        self.assertEqual((kind, self.run_(kind, words)["to"]), ("sitting", "leak"))

    def unplaced(self, word, rid, reason="check-error"):
        """The text's own `unplace`, by the kind it is handed to: landed, or refused by `word`."""
        kind, ops = self.ops('"unplace"', RID=rid)
        self.assertEqual((kind, ops["ops"][0]["reason"]), ("ai-recorder", "check-error"))
        ops["ops"][0]["reason"] = reason
        got = self.write(kind, ops, code=4 if word else 0)
        if word:
            self.assertIn("REFUSED %s: " % word, got["error"])
        else:
            self.assertEqual(got["placed"], [{"rid": rid, "unplaced": True}])

    def test_a_placed_node_set_aside_and_put_back(self):
        _draft, (first, _second) = self.draws_of()
        rid = self.place(first)["rid"]
        kind, ops = self.ops('"unplace"', RID=rid)
        self.write("sitting", ops, code=4)
        self.unplaced("reason", rid, "users-word")
        self.unplaced(None, rid)
        self.unplaced("withdrawn", rid)
        self.unplaced("not-placed", self.one)
        self.unplaced("no-node", self.alpha)
        kind, ops = self.ops('"place"', TURN=first)
        again = self.write(kind, ops)["placed"][0]
        self.assertEqual((again["turn"], again["rid"] != rid), (first, True))
        self.assertIn("the node it makes has a new `rid`", FLAT)
        _d, (below,) = self.draws_of(question=A.Q2, aim="node:%d:unsettled" % again["rid"], answers=[D.TEXT % "three"])
        self.unplaced("cited", again["rid"])
        self.place(below)
        self.unplaced("raises", again["rid"])

    def test_a_later_draw_takes_the_place_of_one_set_aside(self):
        """`drawn-again`: the new answer is placed and the old one refused."""
        draft, (first, _second) = self.draws_of()
        rid = self.place(first)["rid"]
        kind, words = self.line("principal draw TURN", TURN=draft)
        new = self.run_(kind, words, runner=A.model(answer=[D.TEXT % "three"]))["turn"]
        kind, ops = self.ops('"unplace"', RID=rid)
        self.write(kind, {"ops": [dict(ops["ops"][0], reason="drawn-again")]})
        self.refused("not-of-record", first)
        kind, ops = self.ops('"place"', TURN=new)
        again = self.write(kind, ops)["placed"][0]
        self.assertEqual(again["turn"], new)
        self.unplaced(None, again["rid"])                                   # the later draw's own: drawn once more
        for old in (first, new):                                            # nor is the older put back for it
            self.refused("draw-anew", old)
        self.place(self.redraw(draft, D.TEXT % "four"))
        row = table("| the word |")["draw-anew"]
        for said in ("no answer kept is left to be placed: one was set aside as `drawn-again`, and none was drawn after the "
                     "last set aside.",
                     "No older answer is given again: the question is drawn once more, by the command of rule 4, and the job "
                     "is given the new draw's `id`"):
            self.assertIn(said, row)
        for said in ("It changes no answer of record, unless the node that holds the answer is then set aside as `drawn-again` "
                     "(rule 9).",
                     "Where an answer was set aside as `drawn-again` and a later draw is kept, that is the newest later draw, "
                     "and no older answer is given again",
                     "TURN the newest later draw's `id`. The old one is refused, `not-of-record`, or `draw-anew` while no "
                     "later draw is kept, and is not given again.",
                     "The later draw's own node, set aside in its turn, is not put back even after `check-error`: the "
                     "question is drawn once more.",
                     "To **put it back**, only after `check-error`, and only where no answer to that question was ever set "
                     "aside as `drawn-again`, the job of step 5 with the same turn"):
            self.assertIn(said, FLAT)

    def test_an_idea_is_read_by_the_user_s_own_line(self):
        draft, _answers = self.draws_of()
        got = [c for c in S.commands(PATH) if c.text == "principal drawn TURN"]
        self.assertEqual([c.kind for c in got], ["principal"])
        self.run_("sitting", ["drawn", draft], code=4)
        self.assertIn(D.MARK, json.dumps(draws.drawn(K.actor("principal"), draft, home=self.h)))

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
        self.assertEqual(kind, "sitting")
        self.write(kind, {"ops": [dict(ops["ops"][0], fields={"state": "withdrawn"})]}, code=4)
        self.write(kind, ops)
        self.write(kind, ops, code=3)                                  # the seq it was read at is gone: `STALE`
        self.assertEqual(self.run_("sitting", ["rows", "proposal"])["rows"][0]["state"], "made")
        for state in core.PROPOSAL_SET:
            seq = self.run_("sitting", ["rows", "proposal"])["rows"][0]["seq"]
            self.write(kind, {"ops": [dict(ops["ops"][0], if_seq=seq, fields={"state": state})]})

    def test_what_stays_the_user_s_to_withdraw(self):
        """The lines the text hands over find the node, its raiser and their seqs; the file made of them lands."""
        _d, (first, _second) = self.draws_of()
        rid = self.place(first)["rid"]
        n, r = self.node(rid), self.node(self.one)
        handed = {c.text for c in S.commands(PATH) if c.kind == "principal"}
        self.assertLessEqual({"principal find WORDS", "principal near NODE", "principal show RAISER",
                              "principal write --from FILE"}, handed)
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        raisers = reads.near(c, K.actor("principal"), n["id"])["in"]
        self.assertEqual([(e["id"], e["kind"], e["thesis"]) for e in raisers], [("ai-one", "term", 0)])
        words = re.findall(r"\{\"ops\": \[\{\"op\": \"withdraw_node\".*?\]\}", TEXT, re.S)
        self.assertEqual(len(words), 1)
        for name, value in (("NODE", n["id"]), ("REASON", "a made-up reason"), ("RAISER", "ai-one"), ("N", "0")):
            words[0] = re.sub(r"\b%s\b" % name, value, words[0])
        for seq in (n["seq"], r["seq"]):
            words[0] = re.sub(r"\bSEQ\b", str(seq), words[0], count=1)
        kind, = [S._hands(b.before, "sitting")[0] for b in S.pieces(TEXT)[0] if '"withdraw_node"' in "\n".join(b.lines)]
        self.assertEqual(kind, "principal")
        ops = json.loads(words[0])["ops"]
        with self.assertRaises(roles.Refused) as e:
            core.write(ops[:1], K.actor(kind), home=self.h)
        self.assertIn("withdrawn-raised", str(e.exception))
        core.write(ops, K.actor(kind), home=self.h)
        self.assertEqual(self.node(rid)["state"], "withdrawn")

    def test_a_node_that_raises_another_is_withdrawn_after_it(self):
        _d, (first, _second) = self.draws_of()
        rid = self.place(first)["rid"]
        _d, (below,) = self.draws_of(question=A.Q2, aim="node:%d:unsettled" % rid, answers=[D.TEXT % "three"])
        under, me = self.place(below)["rid"], K.actor("principal")

        def gone(node, raiser):
            n, r = self.node(node), self.node(raiser)
            return [{"op": "withdraw_node", "node": n["id"], "if_seq": n["seq"], "reason": "made up"},
                    {"op": "unedge", "src": r["id"], "if_seq": r["seq"], "dst": n["id"], "kind": "term", "thesis": 0}]
        with self.assertRaisesRegex(roles.Refused, "^one-root"):
            core.write(gone(rid, self.one), me, home=self.h)
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        self.assertEqual([e["id"] for e in reads.near(c, me, self.node(rid)["id"])["out"]], [self.node(under)["id"]])
        core.write(gone(under, rid), me, home=self.h)
        core.write(gone(rid, self.one), me, home=self.h)
        self.assertIn("A node it alone raises, which `principal near NODE` lists under `out`, is withdrawn first, by such a "
                      "file of its own, else it is refused, `one-root`.", FLAT)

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

    def test_every_refusal_of_a_setting_aside(self):
        words = _refusals(inspect.getsource(draws.unplace))
        self.assertGreater(len(words), 6)
        self.assertEqual(set(table("| the refusal |")) - {"place"}, words)
        said = FLAT[FLAT.index("**A placed node set aside.**"):FLAT.index("**What stays the user's**")]
        for reason in draws.REASONS:
            self.assertIn("`%s`" % reason, said)
        with open(os.path.join(S.ROOT, "agents", "ai-recorder.md"), encoding="utf-8") as fh:
            helper = re.sub(r"\s+", " ", S.marked(fh.read())[0][0][1])
        for word in words | refusals_of_place() | set(draws.REASONS):
            self.assertIn("`%s`" % word, helper)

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

    def test_the_terminal_is_handed_only_what_is_the_user_s(self):
        """No line for a proposal's state, nor for a placed node that is the AI's own to set aside."""
        proposals = TEXT[TEXT.index("## Proposals"):TEXT.index("## The rules of the line")]
        own = TEXT[TEXT.index("**A placed node set aside.**"):TEXT.index("**What stays the user's**")]
        for part in (proposals, own):
            self.assertNotIn("in the terminal", re.sub(r"\s+", " ", part))
        for words in ("The speaker has no right to the row", "no helper is told to withdraw one"):
            self.assertNotIn(words, FLAT)
        for words in ("It is the AI's act on its own graph, and needs no word of the user's.",
                      "the user's own word is no reason that job takes",
                      "`withdrawn` is its maker's alone",
                      "The speaker changes no word of the user's for it unasked, and neither seeks nor says the id",
                      "Where every packet is refused for that node, no question waits on it",
                      "names the turn, the line and the round and nothing of what the idea is",
                      "nor checked by it: the speaker checks it (rule 1)",
                      "The user is asked nothing: one line in the action context says that a question leaked"):
            self.assertIn(words, FLAT)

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
                "An arrangement needs no approval, since no word of the user's changes.",
                "that is owed, an open requirement, and the speaker neither computes it nor guesses it"):
            self.assertIn(words, FLAT)


if __name__ == "__main__":
    unittest.main()
