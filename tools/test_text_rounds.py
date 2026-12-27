"""What `skills/office-hours/store/round.md` and `store/predictions.md` make a sitting do, held to the code: the order of a
seal by position and by one run of the texts' own command lines on a made-up store, the grades by grade.py's words, the
words a refusal is relayed in, and the round's ten rules by their key sentences. Every datum here is invented."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest

import store_testkit as K
import test_text_store as S
from hypo import predictions as P
from store import cli, core, grade, upacket

ROUND, PREDICTIONS = (os.path.join(S.ROOT, S.OH, "store", n) for n in ("round.md", "predictions.md"))
QUESTION = "A made-up morning: the plants are dry, and the post holds a bill. What is first?"
ANSWER = "Verdict: the plants. Reason: what withers cannot wait."
SEALED = "Verdict: the post. Reason: zyzzyva, a debt comes before a pot."
WORD = "zyzzyva"

#: a key sentence a rule: the ten, as tools/test_office_rounds.py holds them of the old text
RULES = (
    "1. **One question at a time, put as one concrete case.**",
    "Nothing accompanies it: no recommendation, no tradition on the question being put, no list of what is sealed, no "
    "line telling the user how to answer.",
    "it is on that answer, never on the question now put.",
    "it is never withdrawn and decided for the user. No question is left unasked because readers agree on its answer.",
    "2. **Seals come before it.**",
    "This session does not see the prediction until the answer is in, and stands",
    "The aporia the line is pursuing, with what each possible answer will be tested against, is written by the speaker as "
    "a round of that line before the question is put",
    "Seals exist mechanically and are not listed to the user.",
    "3. **The question's file holds no answer.**",
    "nothing of the sitting: no answer, no admission of the user's",
    "restated and never word for word",
    "First the answer as the speaker read it, a restatement and never word for word; then tradition for and against the "
    "answer that was given",
    "what was predicted, where the result diverged, and how or whether that gap is addressed",
    "unrevised when the next answer comes, it stands",
    "Every reading given is recorded in the same round, without waiting for approval, before the next action is put",
    "calls it a lead, never marked verified, stating the party's position and never the answer it was given after, the "
    "question or its case",
    "5. **The user may always override the action ranked first**",
    "An override is an observation of a gap, never a verdict",
    "the page keeps showing the deferred action beside the revised one",
    "it is kept in every body of the page's row until it is done or the user drops it",
    "6. **The next action is one of four kinds: question, office, work, review.**",
    "a review is put exactly as a question is",
    "A review of mechanism carries the speaker's recommendation, in `next.recommendation`, its own field and never in the "
    "case. A review that states or changes a principle, a grant or a row stating a principle among them, is put with no "
    "recommendation, as a question is, and the page shows none.",
    "A review that states or changes a principle carries no tradition; a review of mechanism is followed, after its answer, "
    "by tradition for and against that answer",
    "and no rule the user dictated",
    "A prediction is sealed before every review as well, by the speaker itself",
    "There are no checklists.",
    "sealed the same way as a question, and the user's choice is graded against the sealed one",
    "7. **Bells.** An unresolved office of the user's shows first unless the user has set it aside or an action put before "
    "the bell rang is still pending; items run by the session never hold the card.",
    "until each of the user's is done, overruled or marked not due, or the user sets the office aside; only then does the "
    "speaker's own next action show",
    "an item may be taken up",
    "among a bell's unresolved items the page shows a taken one first, else the first open one",
    "A `work` action has no mark: it stays `next` until the speaker changes it on the user's word.",
    "The page always shows the next bell",
    "An office item marked `by: \"session\"` is the speaker's, not the user's",
    "puts any question it raises on the page as an action, and writes its mark; the user never reports it",
    "it never holds back the speaker's own next action",
    "It is the one act not put to the user: the Rule, written at the user's word, is the grant.",
    "a transient action divergence",
    "the speaker writes `office_deferred` only at the user's word",
    "clears it when the user takes the office up again",
    "while it stands the page shows the speaker's next action with the office under it, still due",
    "The page counts it only where `since` is at or after the moment the named bell rang in the current Rule day, and the "
    "speaker removes it in its first write after a later bell has rung or the Rule's day has turned.",
    "the speaker lists those items in the action context as still due from the earlier bell until the user says done, "
    "overruled or not due for each",
    "The page writes nothing",
    "An overruled item is an observation like any other override.",
    "A measured value the user reports with an item is kept as a plain field beside the day's marks.",
    "8. **Every time the speaker stamps is read from the clock, never typed**",
    "9. **The speaker, at the full tier, writes no code, page or tooling itself.**",
    "the judge is never the tier judged",
    "states the mechanism wanted and never the occasion",
    "a fact of a real person's life met in the work is carried no further and handed back, and an example is invented",
    "merges nothing that carries a sensitive fact",
    "what was built is reported in the action context",
    "The speaker never tells the user that the process will change from now on without starting the mechanism in the same "
    "round",
    "10. **Every ask of the user is an action on the page, in order.**",
    "The speaker never leaves an ask only in the session's text.",
    "Anything that needs the user's attention is on the page: an action, a result the user should know, an error, a "
    "helper's finding, a thing owed by the user; where the page is in use, what is only in the session's text has not "
    "been presented.",
    "Every explanation, every answer to a question of the user's, and every report of what was done goes in the page's "
    "action context, `context`, as its `heading` and `paragraphs`, or in `context.log`.",
    "the session's printed text is a log of operations, each in the fewest words that identify it",
    "a pointer and not a summary",
    "Context above a question of principle still carries no recommendation (rule 1).",
    "Once the page is written again, what was said only in the session is written to the page as well",
    "Once the action context is written for a round, nothing in it is changed until the user answers",
)
#: what the store does not hold, and the text alone does
SEAL = (
    "No step is taken before the one above it has ended well.",
    "the seal is not opened while the answer may still move, and it is opened once",
    "An answer revised after this reaches no grade",
    "Restated and never word for word, it is written to `$SCRATCH/answers/N.md`",
    "nothing was sealed; run it once more. Where it fails again the question goes out unsealed, and the action context "
    "says that no prediction was sealed for it",
    "it is examined, and not counted as agreement",
    "the record is wrong, the record is silent, or the record was misread, and a misreading is still a gap",
    "a deciding reason of the user's that was not in the prediction is a failure to predict, never an addition",
    "it predicts that the user declines to pick, and says in the reason what is missing",
    "An earlier sealed text is cut from every packet, at the mark that stands before it, so a failed prediction's note bars "
    "none of the three. Its lesson stays, and reaches a clean process by `whole` alone, since `view` and `walk` hold no "
    "note.",
    "word it anew without it",
    "Seal with another packet that does not hold those words",
    "Where no packet passes, the question goes out unsealed, as below, and the mend is on the page as the next thing owed.",
    "**The note goes on the party's own node**",
    "The recorder may add a note there and nothing else",
    "Readings of several parties go in one file, one op a node",
    "two on one node are two jobs, the second made from a READ taken after the first has landed",
    "**Where the party has no node**, the note goes on the user's node `dictate`",
    "and says whose reading it is",
    "and only while no later write has touched the node",
    "A node added above another is made and reported the same way.",
    "save a move or a node added above, which is sent without one and reported in the action context",
    "Each is ops for the recorder, never this session's own write.",
)
SPEAKER = (
    "one verdict and one deciding reason, since one hedged across outcomes is no test",
    "is sealed only with the sentence of the record that says so in terms, quoted; where there is none, the sealed verdict "
    "is that the act is allowed. That is for Claude's own acts: what is the user's own act stays the user's",
    "Then, before the review is put:",
    "Then remove the prediction's file, and never write its words again",
    "Nothing is ever put in `$SCRATCH/sealed`.",
    "Read again, step 1, and seal with the new DIGEST.",
    "holds one at a time. Open it, where its answer stands, or give it up.",
    "it cannot be sent again. Withdraw the line, where one is left, and seal the prediction anew with this command.",
    "neither the answer nor the case in either",
    "marked as Claude's prediction and never as the user's position",
    "the clean process is handed neither the tally nor a lesson by the speaker",
    "A lesson reaches it only as a note of the user's side, in the packet `whole` (`round.md`), the sealed text cut.",
    "An evening's seal not yet opened (`bells.md`) bars a review's seal in the same way",
)


def read(path) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def flat(text) -> str:
    return re.sub(r"\s+", " ", re.sub(r"(?m)^> ?", "", text))


def lines_of(text) -> list:
    """Every `principal` line that stands in a block, in order."""
    return re.findall(r"(?m)^ *(principal [a-z].*)$", text)


def line(text, *words) -> str:
    """The first block line that holds every one of the words."""
    return next(x for x in lines_of(text) if all(w in x.split() for w in words))


def example(text, holds) -> object:
    """The JSON of the first block that holds the words."""
    return json.loads(next(b for b in re.findall(r"```json\n(.*?)```", text, re.S) if holds in b))


def order_faults(text) -> list:
    """What stands out of its place in the order of a seal."""
    marks = ["**1. The aporia**", "--state drafted", "**2. The seal**", "principal seal-turn reader", "**3. The question is put",
             "**4. The answer, restated.**", "**5. The seal is opened, once**", "principal open-seal", "**6. The case.**",
             '"table": "case"', "**7. The grade**", "principal grade CASE\n"]
    part = text[text.index("## The order of a seal"):]
    at = [part.find(m) for m in marks]
    return [m for m, a, b in zip(marks, at, [-1] + at) if a < 0 or a <= b]


class Text(unittest.TestCase):
    def setUp(self):
        self.round, self.own = read(ROUND), read(PREDICTIONS)

    def test_the_key_sentences(self):
        said, own = flat(self.round), flat(self.own)
        for words in RULES + SEAL:
            self.assertIn(words, said)
        for words in SPEAKER:
            self.assertIn(words, own)

    def test_the_order_of_a_seal(self):
        self.assertEqual(order_faults(self.round), [])
        early = self.round.replace("**5. The seal is opened, once**", "**4b.**").replace(
            "**3. The question is put", "**5. The seal is opened, once** **3. The question is put")
        self.assertTrue(order_faults(early))

    def test_the_seal_is_before_the_review(self):
        at = [self.own.index(w) for w in ("principal reading predictions\n", "principal seal-own --question",
                                          "**3. Put the review**", "## When one has failed", "--note SEAL")]
        self.assertEqual(at, sorted(at))

    def test_the_grades_are_the_code_s(self):
        table = re.findall(r"(?m)^\| `([^`]+)` \|", self.round)
        self.assertEqual(table[1:], [g[0] for g in grade.GRADES.values()])
        self.assertIn("`verdict only` and `diverges` have both failed", self.own)
        self.assertEqual({g[0] for g in grade.GRADES.values()} & set(P.FAILED), {"verdict only", "diverges"})
        self.assertLessEqual({"verdict only", "diverges"}, set(P.DIRECTED))         # "Both grades need one"

    def test_the_lists_are_the_code_s(self):
        self.assertEqual(re.findall(r"`((?:expected|missed)-[a-z-]+|other)`", self.own), list(P.DIRECTIONS))
        kinds = re.search(r"(?s)- KIND,.*?\n- DIRECTION", self.own)[0]
        self.assertEqual(re.findall(r"`(\w+)`", kinds), list(P.KINDS))
        self.assertEqual(tuple(re.findall(r"(?m)^- `(\w+)`: ", self.round)), upacket.KINDS)

    def test_a_prediction_is_sealed_anew_and_nothing_is_verbatim(self):
        for text in (self.round, self.own):
            self.assertNotIn("--retry", text)
            for m in re.finditer(r"word for word|verbatim", flat(text)):
                self.assertRegex(flat(text)[:m.start()][-40:], r"(never|and never) $")
            self.assertNotRegex(text, r"(?i)\bthe principal\b|\bprincipal's\b|\b(he|she|his|her|him)\b")

    def test_nothing_of_the_old_way(self):
        for text in (self.round, self.own):
            self.assertNotRegex(text, r"fingerprint|line doc|rows file|stamp\.txt|check-seal|continuity\.py|tradition\.py")
        self.assertEqual((self.round + self.own).count("$SCRATCH/sealed"), 1)       # said once, as a place never used


class Run(unittest.TestCase):
    """The texts' own lines, their placeholders filled, on a made-up store; the clean runs stubbed."""

    def setUp(self):
        self.h = K.home(self)
        self.rid = K.seed(self.h)
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        self.scratch = os.path.join(root, "made-up", "scratchpad")
        os.makedirs(self.scratch)
        self.round, self.own, self.n = read(ROUND), read(PREDICTIONS), 0

    def file(self, words):
        self.n += 1
        path = os.path.join(self.scratch, "f%d" % self.n)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(words if isinstance(words, str) else json.dumps(words))
        return path

    def run_line(self, said, files=(), kind="sitting", reply=None, **names):
        """(exit, stdout, stderr) of a line of the text: FILE by `files` in turn, each other placeholder by its name."""
        files = [self.file(f) for f in files]
        words = [files.pop(0) if w == "FILE" else names.get(w, w) for w in said.split()]
        self.assertEqual((files, [w for w in words[1:] if re.fullmatch("[A-Z]+", w)]), ([], []), said)
        os.environ["PRINCIPAL_CALL"] = K.call(self.h, kind, agent_id="made-up" if kind == "recorder" else None)[
            "PRINCIPAL_CALL"]                                                     # K.home puts it back
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            # an empty reply is a reply: a falsy runner would start the real program
            code = cli.main(words[1:], runner=None if reply is None else K.Stub((reply,)))
        return code, o.getvalue(), e.getvalue()

    def good(self, *args, **kw):
        code, out, err = self.run_line(*args, **kw)
        self.assertEqual(code, 0, (args[0], err))
        return out

    def write(self, ops, kind="sitting"):
        return json.loads(self.good(line(self.round, "write", "--from"), [ops], kind=kind))["seq"]

    def refused(self, code, why, *args, **kw):
        got = self.run_line(*args, **kw)
        self.assertEqual(got[0], code, got)
        self.assertIn(why, got[2])

    def rows(self, table):
        return json.loads(self.good("principal rows " + table))["rows"]

    def case(self, seal, cid="made-up-1"):
        ops = example(self.round, '"table": "case"')
        text = json.dumps(ops).replace('"CASE"', json.dumps(cid)).replace('"SEAL"', json.dumps(seal)).replace(
            '"NODE"', '"alpha"')
        self.assertEqual(S.check_ops(ops, "sitting"), [])
        self.write(text)
        return cid

    def note(self, words, node="alpha", part="thesis:0"):
        """The ops of a note, made by the sitting."""
        whole = self.good(line(self.round, "show"), NODE=node)
        said = line(self.round, "inplace", "insert")
        self.assertEqual(said, line(self.own, "inplace", "insert"))
        return self.good(said, [words], READ=self.file(whole), PART=part)

    def test_a_question_from_its_aporia_to_its_redrawn_result(self):
        r = self.round
        made = json.loads(self.good(line(r, "round", "drafted"), [example(r, "aporia")], LINE="L1"))
        self.write(made)
        rid = made["ops"][0]["key"]["id"]
        seal = json.loads(self.good(line(r, "reader", "view"), [QUESTION], reply=SEALED))["seal"]
        self.assertEqual([(x["id"], x["state"], x["case"]) for x in self.rows("seal")], [(seal, "sealed", None)])
        opened = line(r, "opened-seal")
        self.refused(4, "is not open", opened, SEAL=seal)
        got = self.good(line(r, "open-seal"), [ANSWER], SEAL=seal)
        self.assertEqual(json.loads(got)["body"], SEALED)
        self.refused(4, "is open already", line(r, "open-seal"), [ANSWER + " Revised."], SEAL=seal)
        self.assertEqual(json.loads(self.good(opened, SEAL=seal))["body"], SEALED)
        self.assertEqual([(x["state"], x["case"]) for x in self.rows("seal")], [("opened", None)])
        cid = self.case(seal)
        self.assertEqual([(x["state"], x["case"]) for x in self.rows("seal")], [("opened", cid)])
        graded = next(x for x in lines_of(r) if x == "principal grade CASE")
        self.refused(5, "CLEAN-FAIL", graded, reply="no word of the three", CASE=cid)
        self.assertEqual(json.loads(self.good(graded, reply="diverges", CASE=cid))["grade"], "diverges")
        self.assertEqual(self.rows("seal"), [])
        # the redrawn one: the same question and answer, no new case
        again = json.loads(self.good(line(r, "reader", "view"), [QUESTION], reply=ANSWER))["seal"]
        self.good(line(r, "open-seal"), [ANSWER], SEAL=again)
        self.assertEqual(json.loads(self.good(line(r, "grade", "--by-draw"), reply="agrees", CASE=cid))["grade"], "agrees")
        self.assertEqual(self.rows("seal"), [])
        self.write(json.loads(self.good(line(r, "round", "answered"), [{"after": "It stands."}], LINE="L1", ID=rid)))
        body = json.loads(self.good("principal rows round %s --line L1" % rid))["row"]["body"]
        self.assertEqual(set(body), {"aporia", "tested", "after"})

    def test_the_packets_and_a_failed_draw(self):
        walk = line(self.round, "reader", "walk")
        self.good(walk, [QUESTION], reply=SEALED, NODE="alpha")
        self.refused(4, "REFUSED", walk, ["Two parts.\n\nOf one question."], reply=SEALED, NODE="alpha")
        before = len(self.rows("seal"))
        self.refused(5, "CLEAN-FAIL", line(self.round, "reader", "view"), [QUESTION], reply="")
        self.assertEqual(len(self.rows("seal")), before)                       # nothing was sealed
        long = line(self.round, "reader", "view")
        most = int(re.search(r"of (\d+) characters at most", flat(self.round))[1])
        self.good(long, ["a" * most], reply=SEALED)
        self.refused(4, "characters", long, ["a" * (most + 1)], reply=SEALED)

    def test_a_review_from_the_reading_to_its_note(self):
        own, r = self.own, self.round
        tally = line(own, "reading", "predictions")
        first = json.loads(self.good(tally))
        for key in ("notes", "unwritten", "unwritten_seals", "never_opened", "opened_ungraded", "malformed", "digest"):
            self.assertIn(key, first)
            self.assertIn("`%s`" % key, own)
        self.assertIn("failed", first["notes"])
        sealing = line(own, "seal-own", "--prediction")
        self.refused(3, "predictions-unread", sealing, [QUESTION, SEALED], DIGEST="0" * 64)
        seal = json.loads(self.good(sealing, [QUESTION, SEALED], DIGEST=first["digest"]))["seal"]
        self.refused(4, "sealed: " + seal, sealing, [QUESTION, SEALED], DIGEST=first["digest"])
        self.good(line(r, "open-seal"), [ANSWER], SEAL=seal)
        cid = self.case(seal)
        self.good("principal grade CASE", reply="verdict-only", CASE=cid)
        self.assertEqual(json.loads(self.good(tally))["unwritten_seals"], [seal])
        noted = line(own, "--note")
        told = ["Read the clause on mornings first.", "one read"]
        self.refused(4, "give a direction", noted.split(" --direction")[0], told, SEAL=seal, KIND="review")
        words = self.good(noted, told, SEAL=seal, KIND="review", DIRECTION="missed-recorded-sentence")
        self.assertIn(P.SEALED, words)
        ops = self.note(words)
        self.refused(4, "a recorder writes it", line(r, "write", "--from"), [ops])
        self.write(ops, kind="recorder")
        after = json.loads(self.good(tally))
        self.assertEqual((after["unwritten"], after["notes"]["failed"], after["malformed"]), (0, 1, []))
        self.refused(3, "predictions-unread", sealing, [QUESTION, SEALED], DIGEST=first["digest"])
        # a lesson written as recurring, in the text's own form, is in no count and no fault
        recurs = flat(re.findall(r"(?m)(?:^> .*\n?)+", own)[-1]).strip()
        self.assertTrue(recurs.startswith("divergence: " + P.RECURRING))
        self.write(self.note(recurs), kind="recorder")
        last = json.loads(self.good(tally))
        self.assertEqual((last["notes"]["failed"], last["malformed"]), (1, []))
        # one that falls away
        for text in (own, r):
            held = json.loads(self.good(sealing, [QUESTION, SEALED], DIGEST=last["digest"]))["seal"]
            self.good(line(text, "--give-up"), SEAL=held)
            self.refused(4, "given-up", line(r, "open-seal"), [ANSWER], SEAL=held)

    def test_no_packet_holds_a_sealed_text_and_whole_holds_its_lesson(self):
        words = P.compose("s1", "speaker", "review", "diverges", "read first, made up", "one read",
                          "expected-more-limits", sealed=SEALED)
        self.assertIn(WORD, words)
        self.write(self.note(words), kind="recorder")
        c = core.open_store(self.h, "ro")
        try:
            got = {k: upacket.build(c, k, QUESTION, self.rid["alpha"] if k == "walk" else None).text
                   for k in upacket.KINDS}
        finally:
            c.close()
        self.assertEqual({k: WORD in t for k, t in got.items()}, {"view": False, "walk": False, "whole": False})
        self.assertEqual({k: "read first, made up" in t for k, t in got.items()},
                         {"view": False, "walk": False, "whole": True})

    def test_a_packet_that_leaks(self):
        """The refusal, told apart as the text tells it: the question's, and a node's, which it names."""
        view, walk = (line(self.round, "reader", k) for k in ("view", "walk"))
        self.refused(4, "packet-leak: the question holds", view, ["Is it as ai-one has it?"], reply=SEALED)
        self.write({"ops": [{"op": "thesis", "node": "beta", "ord": 1, "if_seq": self.seq("beta"), "fields": {
            "title": "a second", "text": "as ai-one has it", "state": "held", "assent": "made up", "voice": "user"}}]},
            kind="recorder")
        self.refused(4, "in what it says of [beta]", walk, [QUESTION], reply=SEALED, NODE="beta")
        self.assertEqual(self.rows("seal"), [])
        self.good(walk, [QUESTION], reply=SEALED, NODE="gamma")                 # another packet, without those words

    def test_an_evening_s_seal_bars_a_review_s(self):
        own = line(self.own, "seal-own", "--prediction")
        digest = json.loads(self.good(line(self.own, "reading", "predictions")))["digest"]
        held = json.loads(self.good(own, ["Which items of the made-up bell will be done?", "Both."], DIGEST=digest))["seal"]
        self.refused(4, "sealed: " + held, own, [QUESTION, SEALED], DIGEST=digest)

    def seq(self, node):
        return json.loads(self.good(line(self.round, "show"), NODE=node))["node"]["seq"]

    def readings(self):
        """The text's two examples: the note on a party's node, and the one that names its party."""
        said = self.round[self.round.index("### A reading of tradition"):]
        got = [flat(b).strip() for b in re.findall(r"(?m)(?:^> .*\n)+", said)]
        self.assertEqual([w.startswith("pending: a tradition reading given") for w in got], [True, True])
        return got

    def test_a_reading_on_its_party_s_node(self):
        """The recorder adds it, one a write; an edit, a drop and the sitting's own write are refused; the speaker takes
        back the last."""
        words, _ = self.readings()
        self.assertIn("`principal names tradition`", self.round)
        one = json.loads(self.note(words, "trad"))
        self.assertEqual([(o["op"], o["node"], o["kind"]) for o in one["ops"]], [("item", "trad", "note")])
        send = line(self.round, "write", "--from")
        self.refused(4, "may not write", send, [one])
        self.refused(3, "STALE", send, [{"ops": one["ops"] * 2}], kind="recorder")
        first = self.write(one, kind="recorder")
        for more in ({"fields": {"body": {"section": "thesis", "body": "x"}}}, {"drop": True}):
            op = {"op": "item", "node": "trad", "kind": "note", "ord": 0, "if_seq": self.seq("trad"), **more}
            self.refused(4, "may not write", send, [{"ops": [op]}], kind="recorder")
        # those of several parties in one file, and the way back
        second = self.write(self.note(words, "trad"), kind="recorder")
        back = line(self.round[self.round.index("**A reading recorded wrongly**"):], "undo")
        self.refused(4, "a later write touched", back, SEQ=str(first))
        self.good(back, SEQ=str(second))
        items = json.loads(self.good(line(self.round, "show"), NODE="trad"))["items"]
        self.assertEqual([i["kind"] for i in items], ["note"])
        # a write that holds more than readings is taken back whole
        both = json.loads(self.note(words, "trad"))["ops"] + json.loads(self.note(words, "beta"))["ops"]
        self.good(back, SEQ=str(self.write({"ops": both}, kind="recorder")))
        for nid, left in (("trad", 1), ("beta", 0)):
            self.assertEqual(len(json.loads(self.good(line(self.round, "show"), NODE=nid))["items"]), left, nid)
        self.assertIn("It takes back the write whole, with whatever else the recorder wrote in it, and only while no later "
                      "write has touched the node.", flat(self.round))

    def test_a_reading_of_a_party_with_no_node(self):
        _, words = self.readings()
        self.assertIn("One party: ", words)
        self.write({"ops": [{"op": "node", "id": "dictate", "side": "user", "root": 1, "fields": {
            "project": "p1", "question": "how is it dictated", "extra": {"hinge": {"question": "what is hinged"}}}}]},
            kind="recorder")
        self.write(self.note(words, "dictate", "hinge:question"), kind="recorder")
        self.write(self.note(words, "dictate", "hinge:question"), kind="recorder")
        # no node is made for the party
        self.refused(4, "may not write", line(self.round, "write", "--from"), [{"ops": [
            {"op": "node", "id": "one-party", "side": "tradition", "root": 1, "fields": {"question": "what is said"}}]}],
            kind="recorder")

    def test_readings_of_two_parties_are_one_write_and_one_undo(self):
        core.write([{"op": "node", "id": "trad-two", "side": "tradition", "root": 1, "fields": {
            "question": "what a second says", "project": "tradition", "extra": {"hinge": {"question": "made up"}}}}],
            K.actor("principal"), home=self.h)
        words, _ = self.readings()
        ops = [json.loads(self.note(words, n, p))["ops"][0] for n, p in (("trad", "thesis:0"),
                                                                       ("trad-two", "hinge:question"))]
        self.good("principal undo SEQ", SEQ=str(self.write({"ops": ops}, kind="recorder")))
        listed = json.loads(self.good("principal names tradition"))["nodes"]
        self.assertEqual([n["id"] for n in listed], ["trad-two"])


if __name__ == "__main__":
    unittest.main()
