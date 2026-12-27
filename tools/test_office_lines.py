"""The line: its commands as the skill writes them, the brief's lines and
the reading of a question."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

import office_testkit
from office_testkit import (
    HERE, ROOT, SKILL, PARTS, COORDINATOR, TOOLS, T, LATER, UNFILLED, flat, lines,
    _code, line,
)


class LineTest(unittest.TestCase):
    """The line in the AI's graph, and what the sitting's other rules say of
    it: the key sentences."""

    def setUp(self):
        self.skill = flat(SKILL)
        self.line = self.skill[self.skill.index("## The line in the AI's graph"):
                               self.skill.index("## Attenuation")]

    def test_a_clean_turn_is_a_run_of_its_own(self):
        for words in ("Each is put in a clean turn: a run of the harness of its own, started by "
                      "`tools/clean_turn.py`",
                      "A clean turn is never a helper of this session",
                      "the speaker runs `tools/clean_turn.py probe`; where it exits other than 0 "
                      "no line is drawn",
                      "the tool refuses a question of the graph the AI does not answer, or that "
                      "holds no answer past held, a graph on which `only-ai-put` or "
                      "`state-order` fails, a gap in the line"):
            self.assertIn(words, self.line)

    def test_the_nine_rules(self):
        for words in (
                # 1, the order
                "The principal's requirement is recorded on the user's side first",
                "Then the build, whose brief cites the AI's answers by their opening words and "
                "never the principal's requirement. Then the build is checked against the record",
                "Nothing is built straight from the principal's words unless the principal asks "
                "for that explicitly, once",
                # 2, intention
                "Every line opens at the purpose: what the thing is for, and what it must never "
                "do. A question of how stands only beneath an answer of why.",
                "Each answer names the answers it rests on",
                "a back-brief is drawn",
                "A difference of intention is repaired by drawing again higher up, never by "
                "correcting the mechanism.",
                "one of them is a case where the letter of the mechanism and its purpose part",
                # 3, questions
                "Only a question read as `does not lead` becomes its own action on the page, "
                "a `review` whose prompt is the question word for word, its `next.reading` the "
                "path of its `lead.json`, for the principal to approve or revise;",
                "and the question is put to the AI only on that approval.",
                "A revision is written over `question.md`, checked and read again before it "
                "is shown again, and only the text the principal approved is put.",
                "`{\"sha256\": <the fingerprint of the question file as approved>, "
                "\"approved\": <the time, from the clock>}`, and the clean turn refuses any "
                "other text",
                "breaks the notebook's rule for naming the user, saying what it found",
                "A question the AI's own record raises comes verbatim from a drawer turn",
                "Case situations go to the AI's record as questions; verdicts and reasons stay "
                "on the user's side, with the comparing run.",
                # 4, draws
                "All are kept, none is chosen by what it says, and the first kept is the answer "
                "of record (above). Where they part in what they would do, that is the "
                "finding, and the question is drawn higher.",
                # 5, the signal
                "the drawer refuses words that do not open exactly one answer of the packet, "
                "or hold fewer than four words",
                # 5, a divergence
                "The comparing run hands back only the redraw signal",
                "After two redraws of one divergence, the default,",
                "which stands in the AI's record in the principal's words by way of a further "
                "approved question",
                "a further question, a stated position, a build straight from the notebook as a "
                "stopgap, or the principal does it",
                # 6, budget
                "A line spends at most twenty-four clean turns, the default",
                "the turns spent against the budget and the cost the draws recorded",
                # 7, the AI's action
                "as the AI's action, naming the answers it rests on by their opening words, so "
                "that the principal is prompted to review it",
                # 8, four signals
                "Before the speaker treats any constraint as binding it tests four signals and "
                "says which apply: marked stale by a later note; a mechanism standing as a "
                "principle",
                "its price, the divergences recorded on it, beside the share it carries; and "
                "unjustified, no edge to a principle nearer the root",
                # 11, new ideas in the draws
                "reads every kept draw for ideas new to the sitting: every kept draw of a "
                "question, a drawer turn's draw and the back-brief",
                "An idea is new where neither the user's record, the page, a document of "
                "`lines` whatever its state, nor the AI's own record as the packet carried it "
                "already holds it, and it was not already returned in this sitting",
                "what counts as one idea, and whether it is new, is the speaker's reading",
                "a `review`, put with no recommendation, since it states no position of the "
                "notebook's",
                "In a drawer turn's draw, the questions it raises go on by rule 3 and are not "
                "`ai-draw` lines; anything else it says is read as any draw is.",
                "an `ai-draw` line is not put as the next action while its naming is held",
                "A build's brief cites the answers of record as rule 1 gives.",
                "Each such idea opens an open line of origin `ai-draw` (**The open lines**) in "
                "the same round",
                "The speaker makes no judgment of which are worth following, and the principal "
                "drops what is not wanted",
                "citing the line, the question's number, or the drawer turn or the back-brief, "
                "and the draw's index, and saying whether that draw is the answer of record",
                "Where a context already stands for the round, the naming is a record in "
                "`context.log`.",
                "While a question or review of principle is put on the page, or another action "
                "is the next to be put and the idea bears on it, the naming is held and given "
                "after its answer",
                "A held naming, and an owed statement that no new idea was found, are kept in "
                "the work in hand, `tools/inhand.py add $STATE",
                "For each question, drawer turn or back-brief read, the action context says "
                "that its draws yielded no new idea where they yielded none.",
                "Until the principal has answered the idea's line, the speaker carries no idea "
                "of a draw not of record anywhere, a build's brief among them, and no idea of "
                "any draw in its own drafting of a question or a redraw signal",
                "What `tools/packet.py` carries of the answer of record, and a question a "
                "drawer turn raised, go on as rules 3 and 4 give.",
                "An idea dropped, or closed without being taken up, stays out of the speaker's "
                "drafting of a question or a redraw signal, and, where it comes from a draw not "
                "of record, out of a build's brief, for good, unless the principal states it; a "
                "brief that cites an answer of record holding it cites it as rule 1 gives.",
                "it goes on the tab the idea bears on, and where it bears on none, at the end of "
                "the `dictate` tab's Hinge section, or of its last section where it has none",
                "A line of origin `ai-draw` is never queued to a clean turn unasked.",
                "it enters the AI's record only by rules 1, 3 and 5, in an approved question",
                "the note says it is an idea from the AI's draws and not a position of the "
                "user's",
                "Nothing of this changes which draw is the answer of record, the first kept "
                "(rule 4)."):
            self.assertIn(words, self.line)

    def test_the_action_context_is_appended_to_within_a_round(self):
        for words in ("once it is written for a round, nothing in it is changed until the "
                      "principal answers",
                      "appended to the same context as a record carrying its time, in "
                      "`context.log`, each record `{at, paragraphs}`",
                      "never kept as a separate log beside the context",
                      "After the principal answers, the context is written anew."):
            self.assertIn(words, self.skill)

    def test_every_helper_is_started_with_a_model_named_for_the_job(self):
        self.assertIn("Every helper the speaker starts is started with a model named for the "
                      "job, never left to inherit", self.skill)
        self.assertIn("Lookups and mechanical checks go to the smallest tier that can do them.",
                      self.skill)

    def test_the_table_and_the_turns(self):
        for row in ("| `turn` | `full` | none: the speaker, by `tools/clean_turn.py` |",
                    "| `compare` | `full` | `comparer` |",
                    "| `place` | `mid` | `ai-recorder` |"):
            self.assertIn(row, self.skill)
        self.assertIn("(`state`, `remedy`, `line`) has no helper defined for it", self.skill)
        self.assertIn("No other session puts a question to the AI's record.", self.skill)
        self.assertNotIn("/principal:ask` in a session of the principal's own", self.skill)
        self.assertNotIn("refuses a packet `tools/packet.py` did not write", self.skill)
        self.assertIn("| `compare` | `full` | `comparer` | `notebook`, `index`: the line's index, "
                      "`$SCRATCH/lines/<line>/index` |", self.skill)

    def test_a_line_is_many_questions_deep(self):
        """B2: the packet carries the line's earlier answers, each under its
        question, the first kept draw of each the answer of record."""
        for words in ("`tools/packet.py $SCRATCH/graph.json --under <id> --line "
                      "$SCRATCH/lines/<line> -o $SCRATCH/lines/<line>/<n>/packet.md`",
                      "then the line's own earlier questions and answers, in the order they "
                      "were put, each answer under the question it was given to, marked "
                      "`<<< question >>>` and `<<< answer >>>`",
                      "a question of how reaches the answer of why above it on the line, however "
                      "many questions deep",
                      "the first draw a question's manifest lists as kept is the answer of "
                      "record, the one every later packet carries; the others are the evidence "
                      "of whether that answer is stable",
                      "A drawer turn's packet is cut by the same line as the question it draws "
                      "under",
                      "and `index`, every file of the line by its absolute path, one a line",
                      "The clean turn refuses a question in which a token opens with `@`"):
            self.assertIn(words, self.line)

    def test_the_open_lines_have_one_home(self):
        lines = self.skill[self.skill.index("## The open lines"):self.skill.index("## Procedure")]
        for words in ("Every open line still to be put to the principal is one document of the "
                      "page's database, in the collection `lines`, beside `ordo`, and nothing "
                      "waits anywhere else: not in the speaker's context, not only in the line "
                      "doc, not only as a note in the notebook.",
                      "An item of the line doc's *Opened* section and an open note on a tab each "
                      "name the line's id and point to it",
                      "`ai` for a drawer turn, `ai-draw` for an idea new to the sitting in a kept "
                      "draw (**The line in the AI's graph**, rule 11), which is never queued to a "
                      "clean turn unasked",
                      "`ordo/current.queue` is a projection of the open documents of `lines`, in "
                      "the order of their `rank`, for the page to draw",
                      "the page reads `ordo` alone, and never `lines`",
                      "The speaker starts every sitting, and resumes after its context is "
                      "compacted, by reading `ordo/current` and the open documents of `lines` "
                      "with `ArtifactData`, and trusts them over anything it remembers",
                      "A line is closed only by the principal's answer to it; by the principal's "
                      "own later sentence settling it in terms, the line then closed with that "
                      "sentence quoted in `closed_by` and listed in the action context, so "
                      "that the principal can reopen it; or by the principal dropping it. Never "
                      "because a reader predicts the answer",
                      "No tool reads, orders or sweeps it but `tools/lines.py`, which reads an "
                      "export of it and prints the writes it needs, and nothing else decides how "
                      "a line closes",
                      "where the user has said no such sentence, the line stays open, "
                      "however sure a reading is",
                      "which is a proposal for the user and nothing more"):
            self.assertIn(words, lines)
        for field in ("`id`", "`title`", "`kind`", "`state`", "`ask`", "`why`", "`source`",
                      "`anchors`", "`seal`", "`parent` and `children`", "`answered_by`",
                      "`rank`", "`opened_at` and `touched_at`", "`review_count`", "`origin`"):
            self.assertIn("- " + field, lines)
        for state in ("`open`", "`put`", "`answered`", "`closed`", "`merged`", "`dropped`"):
            self.assertIn(state, lines)
        self.assertIn("`{case, prompt, recommendation}`", lines)
        self.assertIn("`{tab, block, h, words}`", lines)
        example = json.loads(_code(SKILL, "## The open lines"))
        self.assertEqual(set(example), {"id", "title", "kind", "state", "ask", "why", "source",
                                        "anchors", "seal", "parent", "children", "answered_by",
                                        "rank", "opened_at", "touched_at", "review_count",
                                        "origin"})
        self.assertIn("**1 — Read.** Read `ordo/current` and the open documents of `lines` "
                      "first", self.skill)
        self.assertIn("drawn from the open documents of `lines` (**The open lines**), which is "
                      "where each waits", self.skill)

    def test_the_attenuation_says_what_a_tool_holds_and_what_reading_holds(self):
        for words in ("**What holds a clean turn, and what only reading holds.**",
                      "are plain files: each binds a check to an exact text and catches drift, "
                      "and none is a signature, so one written by hand with the right hash "
                      "passes",
                      "**\"None chosen\" is per directory.**",
                      "While the key is unset the guard lets the comparer insert on any tab, and "
                      "its definition alone keeps it off a tab that holds an answer of the AI's.",
                      "**The open lines are held by reading.**",
                      "**The sides of the notebook are held by node, not by block.**",
                      "**The line's rules are held by reading.**",
                      "the reading of every kept draw for ideas new to the sitting, and their "
                      "return to the principal through the session and the page alone",
                      "**An idea from a draw is kept out of the line by reading.**",
                      "nor for good once it is dropped unless the principal states it, or that "
                      "a line of origin `ai-draw` is never queued to a clean turn unasked. What "
                      "counts as one idea, and whether it is new, is the speaker's reading.",
                      "The principal's approval of a question does not show where a phrase of it "
                      "came from"):
            self.assertIn(words, self.skill)


class LineWalk(office_testkit.LineWalk):
    """The line's commands as the skill writes them: the packet, the leak
    check, the reading of whether the question leads and a clean turn, the
    turn dry-run."""

    def test_a_question_is_read_before_it_is_shown_and_put_only_so(self):
        """Rule 3 walked: the question checked, a `lead` job done by the
        coordinator with the reader's reply, the hooks' record of its launch,
        the skill's `lead.py record` line, the approval after it, the turn."""
        from hypo import board as gate, brief, inhand
        shutil.copy(os.path.join(TOOLS, "fixtures", "valid.json"),
                    os.path.join(self.scratch, "graph.json"))
        n = os.path.join(self.scratch, "lines", "l1", "1")
        os.makedirs(n)
        values = {"<line>": "l1", "<n>": "1", "<id>": "ti-esti"}
        self.sh(line(SKILL, "packet.py"), values)
        with open(os.path.join(n, "question.md"), "w", encoding="utf-8") as fh:
            fh.write("What is the thing for, and what must it never do?\n")
        self.sh(line(SKILL, "public.py", "question"), values)
        with open(os.path.join(n, "question.md"), "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        # the `lead` job as board.md's table gives its inputs, done by the coordinator
        jid = "s2-b1-1-lead"
        reply = os.path.join(self.scratch, "coordinator", "replies", jid)
        os.makedirs(os.path.dirname(reply))
        with open(reply, "w", encoding="utf-8") as fh:
            fh.write("verdict: does not lead\nreason: It states the case and its ends.\n"
                     "status: ok\n")
        with open(reply, "rb") as fh:
            fingerprint = hashlib.sha256(fh.read()).hexdigest()
        path = os.path.join(self.state, "board.json")

        def apply(got, at):
            """A change written as the tool writes it, at a time of the test's."""
            new = got if isinstance(got, gate.Board) else got[0]
            with open(path, "w") as fh:
                json.dump(gate.commit(gate.load(path), new, at), fh)

        def loaded():
            return gate.load(path)
        apply(gate.init(loaded(), "doc:abc", "2020-01-02T02:00:00Z"), "2020-01-02T02:00:00Z")
        os.makedirs(os.path.join(self.scratch, "speaker"), exist_ok=True)
        written = [w for w in lines(SKILL, "lead.py") if "--question" in w or "--line" in w]
        self.assertEqual([w.split()[1] for w in written],
                         ["job", "record", "led", "aside", "carry"])
        self.sh(written[0], dict(values, **{"<job id>": jid,
                                            "<the notebook's address>": "doc:abc"}))
        with open(os.path.join(self.scratch, "speaker", "jobs.json")) as fh:
            given = json.load(fh)
        self.assertEqual(given[0]["inputs"]["question_fingerprint"], digest)
        for at, change in (
                ("2020-01-02T03:00:00Z", lambda b, at: gate.add(b, given, at)),
                ("2020-01-02T03:00:10Z",
                 lambda b, at: gate.take_lease(b, "s2", at, "0123456789abcdef")),
                ("2020-01-02T03:00:30Z",
                 lambda b, at: gate.claim(b, jid, "coordinator", at, "0123456789abcdef")),
                ("2020-01-02T03:10:00Z", lambda b, at: gate.done(
                    b, jid, "coordinator", {"reply": reply, "fingerprint": fingerprint}, at,
                    "0123456789abcdef"))):
            apply(change(loaded(), at), at)
        # the hooks' record of the launch, under the session's id
        self.env["CLAUDE_CODE_SESSION_ID"] = "sess-1"
        where = inhand.session_dir(brief.brief_dir(os.path.realpath(self.project), self.env),
                                   "sess-1")
        os.makedirs(where)
        with open(os.path.join(where, "launches.json"), "w") as fh:
            json.dump([{"id": "h1", "kind": "principal:question-reader", "description": jid,
                        "at": "2020-01-02T03:01:00Z", "agent_id": "a1",
                        "started": "2020-01-02T03:01:01Z", "ended": "2020-01-02T03:09:00Z"}],
                      fh)
        self.sh(written[1], dict(values, **{"<job id>": jid}))
        with open(os.path.join(n, "lead.json"), encoding="utf-8") as fh:
            reading = json.load(fh)
        self.assertEqual((reading["verdict"], reading["sha256"]), ("does not lead", digest))
        # the card that shows it names its reading, and card.py holds the order
        from hypo import card
        shown = {"next": {"kind": "review", "prompt": "What is the thing for, and what must it "
                          "never do?", "reading": os.path.join(n, "lead.json")}, "updated": T}
        self.assertEqual(card.check(shown), [])
        # a second reading of the same text is refused
        self.sh(written[0], dict(values, **{"<job id>": "s2-b1-2-lead",
                                            "<the notebook's address>": "doc:abc"}), code=1)
        # an approval made before the reading is taken once the reading is clear
        with open(os.path.join(n, "approval.json"), "w") as fh:
            json.dump({"sha256": digest, "approved": "2020-01-02T03:00:00Z"}, fh)
        done = self.sh(line(SKILL, "clean_turn.py", "answer") + " --dry-run", values)
        self.assertIn("What is the thing for", done.stdout)
        # found later to have led: the skill's `lead.py led` line, the turn and the card
        # refuse it, and `aside` cuts the line there
        self.sh(written[2], values)
        self.sh(line(SKILL, "clean_turn.py", "answer") + " --dry-run", values, code=15)
        self.assertTrue(card.check(shown))
        done = self.sh(written[3], values)
        self.assertIn("question(s) 1", done.stdout)
        self.assertEqual(os.listdir(os.path.join(self.scratch, "lines", "l1")), ["held"])
        # the index the skill writes leaves out what the line set aside
        with open(os.path.join(self.scratch, "lines", "l1", "requirement"), "w") as fh:
            fh.write("rotation\n")
        self.sh(line(SKILL, "find"), values)
        with open(os.path.join(self.scratch, "lines", "l1", "index")) as fh:
            listed = fh.read().split()
        self.assertEqual([os.path.basename(f) for f in listed], ["requirement"])

    def test_a_question_from_packet_to_dry_run(self):
        shutil.copy(os.path.join(TOOLS, "fixtures", "valid.json"),
                    os.path.join(self.scratch, "graph.json"))
        n = os.path.join(self.scratch, "lines", "l1", "1")
        os.makedirs(n)
        values = {"<line>": "l1", "<n>": "1", "<id>": "ti-esti"}
        self.sh(line(SKILL, "packet.py"), values)
        self.assertTrue(os.path.exists(os.path.join(n, "packet.md.fingerprint.json")))
        with open(os.path.join(n, "question.md"), "w", encoding="utf-8") as fh:
            fh.write("What is the thing for, and what must it never do?\n")
        self.sh(line(SKILL, "public.py", "question"), values)
        with open(os.path.join(n, "question.md"), "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        with open(os.path.join(n, "approval.json"), "w") as fh:
            json.dump({"sha256": digest, "approved": T}, fh)
        self.read_as_clear(n)
        done = self.sh(line(SKILL, "clean_turn.py", "answer") + " --dry-run", values)
        self.assertIn("--system-prompt-file", done.stdout)
        self.assertIn("What is the thing for", done.stdout)
        drawn = os.path.join(self.scratch, "lines", "l1", "drawn-1")
        os.makedirs(drawn)
        self.sh(line(SKILL, "packet.py").replace("/<n>/", "/drawn-<n>/"), values)
        done = self.sh(line(SKILL, "clean_turn.py", "draw") + " --dry-run", values)
        self.assertIn("A relationship that continues", done.stdout)
        done = self.sh(line(SKILL, "clean_turn.py", "probe") + " --dry-run")
        self.assertIn("--tools", done.stdout)

    def test_the_second_question_carries_the_first_s_answer_of_record(self):
        """B2 walked: question 1 drawn (the harness mocked), question 2's
        packet cut by the skill's line holds question 1 and its first kept
        draw, and a redraw signal from that answer reaches the drawer."""
        import shlex
        import clean_turn
        from test_clean_turn import Harness
        shutil.copy(os.path.join(TOOLS, "fixtures", "valid.json"),
                    os.path.join(self.scratch, "graph.json"))
        base = os.path.join(self.scratch, "lines", "l1")

        def put(n, words):
            values = {"<line>": "l1", "<n>": str(n), "<id>": "ti-esti"}
            os.makedirs(os.path.join(base, str(n)))
            self.sh(line(SKILL, "packet.py"), values)
            with open(os.path.join(base, str(n), "question.md"), "w", encoding="utf-8") as fh:
                fh.write(words)
            self.sh(line(SKILL, "public.py", "question"), values)
            with open(os.path.join(base, str(n), "question.md"), "rb") as fh:
                digest = hashlib.sha256(fh.read()).hexdigest()
            with open(os.path.join(base, str(n), "approval.json"), "w") as fh:
                json.dump({"sha256": digest, "approved": T}, fh)
            self.read_as_clear(os.path.join(base, str(n)))
            return values

        values = put(1, "What is the morning for, and what must it never do?\n")
        argv = shlex.split(self.fill(line(SKILL, "clean_turn.py", "answer"), values))[1:]
        h = Harness(answers=("The morning is for the plants, before anything is sent.",
                             "The morning is for the post.", "The morning is for rest."))
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(clean_turn.main(argv, runner=h), 0)
        values = put(2, "How is the morning kept?\n")
        with open(os.path.join(base, "2", "packet.md"), encoding="utf-8") as fh:
            pairs = __import__("packet").parse(fh.read())
        self.assertEqual(pairs[-1], ("What is the morning for, and what must it never do?",
                                     "The morning is for the plants, before anything is sent."))
        self.assertNotIn("The morning is for the post.", str(pairs))
        done = self.sh(line(SKILL, "clean_turn.py", "answer") + " --dry-run", values)
        self.assertIn("The morning is for the plants", done.stdout)
        self.assertTrue(done.stdout.rstrip().endswith("How is the morning kept?"))
        os.makedirs(os.path.join(base, "drawn-1"))
        self.sh(line(SKILL, "packet.py").replace("/<n>/", "/drawn-<n>/"),
                dict(values, **{"<n>": "1"}))
        drawn = line(SKILL, "clean_turn.py", "draw") + ' --from "The morning is for the" --dry-run'
        done = self.sh(drawn, {"<line>": "l1", "<n>": "1"})
        self.assertIn("Draw from the answer that opens: The morning is for the", done.stdout)


class BriefLinesTest(unittest.TestCase):
    """The brief's and the work in hand's lines, run as the skill gives them,
    in a project naming a notebook, with the brief's directory under an
    invented home."""

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.project = os.path.join(self.base, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "doc:abc", "conventions": "wording"}, fh)
        self.scratch = os.path.join(self.base, "home", ".claude", "jobs", "0f82a3c4", "tmp", "s")
        os.makedirs(os.path.join(self.scratch, "speaker", "lines", "lines"))
        shutil.copyfile(os.path.join(HERE, "fixtures", "brief.json"),
                        os.path.join(self.scratch, "graph.json"))
        with open(os.path.join(self.scratch, "speaker", "lines", "lines", "l1.json"), "w") as fh:
            json.dump({"id": "l1", "title": "Rest a bed", "state": "open", "rank": 1}, fh)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "CLAUDE_CONFIG_DIR")}
        self.env["HOME"] = os.path.join(self.base, "home")

    def run_line(self, program, *first, values=None, having=None):
        text = line(SKILL, program, *first) if having is None else \
            [s for s in lines(SKILL, program) if having in s][0]
        text = text.replace("$SCRATCH", self.scratch)
        text = TOOLS + text[len("tools"):]
        for key, value in (values or {}).items():
            text = text.replace(key, value)
        self.assertIsNone(UNFILLED.search(text), text)
        done = subprocess.run(["bash", "-c", text], cwd=self.project, capture_output=True,
                              text=True, env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, (text, done.stderr))
        return done.stdout

    def test_install_where_and_check(self):
        where = self.run_line("brief.py", "install",
                              values={"<the line's questions>": "rotation", "<time>": T})
        where = where.strip().splitlines()[-1]
        self.assertEqual(self.run_line("brief.py", "where").strip(), where)
        with open(os.path.join(where, "standing.md")) as fh:
            standing = fh.read()
        self.assertIn("[lines/l1] Rest a bed", standing)
        self.assertIn("[wording/a1.s1]", standing)
        self.assertEqual(self.run_line("brief.py", "check", values={
            "<the brief's file>": os.path.join(where, "neighbourhood.md")}), "fresh\n")

    def test_the_work_in_hand(self):
        state = os.path.join(self.base, "durable", "state")
        self.assertEqual(self.run_line("state.py", "set", values={
            "<an absolute directory>": state}).strip(), os.path.realpath(state))
        self.assertEqual(self.run_line("state.py", "where").strip(), os.path.realpath(state))
        env = dict(self.env, CLAUDE_CODE_SESSION_ID="s1")
        self.env = env
        self.assertEqual(self.run_line("inhand.py", "add", values={
            "<what is in hand>": "a coordinator for the seal", "<time>": T,
            "$STATE": state}).strip(), "w1")
        self.assertEqual(self.run_line("inhand.py", values={
            "<a time to come back>": "the evening bell", "<time>": T, "$STATE": state},
            having="--schedule").strip(), "s2")
        self.run_line("inhand.py", "hold", values={"$STATE": state})
        self.run_line("inhand.py", "job", values={
            "<bell-check or evening-seal>": "bell-check", "$STATE": state})
        self.assertEqual(self.run_line("inhand.py", "holds", values={"$STATE": state}),
                         "yes\n")
        said = self.run_line("inhand.py", "list", values={"$STATE": state})
        self.assertIn("a coordinator for the seal", said)
        self.assertIn("- bell-check (made ", said)
        self.assertIn("Timed jobs held by session s1.", said)
        self.run_line("inhand.py", "comments", values={"$STATE": state,
                                                       "<time>": "2020-01-02T03:04:05Z"})
        batch = self.run_line("inhand.py", "export", values={"<time>": T, "$STATE": state})
        with open(batch.strip()) as fh:
            write = json.load(fh)[0]
        self.assertEqual((write["collection"], write["doc_id"]), ("ordo", "session"))
        with open(write["file_path"]) as fh:
            doc = json.load(fh)
        self.assertEqual((doc["rev"], doc["holder"], doc["comments_read"]),
                         (5, "s1", "2020-01-02T03:04:05Z"))
        os.makedirs(os.path.join(self.scratch, "speaker", "ordo"))
        with open(os.path.join(self.scratch, "speaker", "ordo", "session.json"), "w") as fh:
            json.dump({"at": "2999-01-01T00:00:00Z",
                       "in_hand": [{"id": "w1", "text": "a coordinator for the seal"}],
                       "schedule": ["the morning bell"]}, fh)
        self.assertIn("1 entry", self.run_line("inhand.py", "seed", values={
            "<time>": T, "$STATE": state}))
        self.run_line("inhand.py", "done", values={"<entry id>": "w1", "$STATE": state})
        self.assertNotIn("a coordinator", self.run_line("inhand.py", "list",
                                                        values={"$STATE": state}))
        old = os.path.join(self.scratch, "speaker")
        with open(os.path.join(old, "inhand.json"), "w") as fh:
            json.dump({"in_hand": [{"id": "w1", "text": "an old act", "at": T}],
                       "schedule": [], "next": 2}, fh)
        self.assertIn("1 entry(ies) taken in", self.run_line("inhand.py", "import", values={
            "<that list>": os.path.join(old, "inhand.json"), "$STATE": state}))
        self.run_line("inhand.py", values={"$STATE": state}, having="--no-scheduler")
        self.run_line("state.py", "set", "--default")

    def test_the_timed_jobs_planned_and_their_next_runs_checked(self):
        """bells.md's plan line over an invented Rule, and its job line with the next run."""
        state = os.path.join(self.base, "durable", "state")
        self.run_line("state.py", "set", values={"<an absolute directory>": state})
        self.env = dict(self.env, CLAUDE_CODE_SESSION_ID="s1")
        os.makedirs(os.path.join(self.scratch, "speaker", "ordo"))
        with open(os.path.join(self.scratch, "speaker", "ordo", "rule.json"), "w") as fh:
            json.dump({"data": {"bells": [{"time": "08:00"},
                                          {"time": "21:00", "time_by_day": {"sat": "22:30"}}]}},
                      fh)
        said = self.run_line("inhand.py", "timed", "--plan").splitlines()
        self.assertTrue(said[0].startswith("# assumed:"))
        self.assertIn("evening-seal\t23 20 * * 0-5\tbefore the 21:00 bell: seal only where "
                      "the clock reads before 21:00", said)
        self.assertIn("evening-seal\t53 21 * * 6\tbefore the 22:30 bell: seal only where "
                      "the clock reads before 22:30", said)
        self.assertEqual(os.listdir(os.path.join(self.scratch, "speaker", "ordo")),
                         ["rule.json"])
        self.assertIn("evening-seal: made", self.run_line("inhand.py", values={
            "<bell-check or evening-seal>": "evening-seal", "$STATE": state,
            "<the next run>": "2030-01-02T20:47:00", "<HH:MM>": "21:00"},
            having="--next-run"))

    def test_the_hand_over_s_next_step_is_checked(self):
        skill = flat(SKILL)
        self.assertIn("`tools/inhand.py handover $STATE \"<words>\" --next-lead --question "
                      "$SCRATCH/lines/<line>/<n>/question.md --id <job id> --notebook <the "
                      "notebook's address>`", skill)
        self.assertIn("Where it refuses, nothing is written and the hand-over standing before "
                      "stands: the hand-over is written again without the step, its words "
                      "naming the refusal as the next thing owed", skill)
        self.assertIn("nor one whose reply read nothing: at most two lines, the last "
                      "`status: failed`, with no word on the stem `lead` and no `verdict`, "
                      "without case, as the question-reader's fixed line, `could not read: "
                      "<what>` then `status: failed`, says it could not read", skill)

    def test_the_sitting_s_scratch_recorded_resumed_and_restored(self):
        state = os.path.join(self.base, "durable", "state")
        self.run_line("state.py", "set", values={"<an absolute directory>": state})
        shutil.rmtree(self.scratch)
        opening = [t for t in lines(SKILL, "state.py") if t.startswith("tools/state.py open")]
        self.assertEqual(len(opening), 3, opening)
        self.run_line("state.py", values={"<the sitting's id>": "s203001020304"},
                      having=opening[0])
        self.assertIn("--adopt <its scratchpad's directory>", opening[1])
        said = self.run_line("state.py", "scratch").splitlines()
        self.assertEqual(said[:2], ["s203001020304", self.scratch])
        self.assertTrue(said[2].startswith("opened 2030-01-02T03:04Z, "))
        with open(os.path.join(self.scratch, "answers.md"), "w") as fh:
            fh.write("x\n")
        config = os.path.join(self.base, "home", ".claude", "principal", "persist.json")
        with open(config, "w") as fh:
            json.dump({"destination": os.path.join(self.base, "backup"), "sources": []}, fh)
        with open(os.path.join(state, "inhand.json"), "w") as fh:
            fh.write("{}\n")
        os.makedirs(os.path.join(self.scratch, "speaker"))
        self.run_line("persist.py", having="backup.txt")
        shutil.rmtree(self.scratch)
        self.run_line("persist.py", "restore", "scratch")
        with open(os.path.join(self.scratch, "answers.md")) as fh:
            self.assertEqual(fh.read(), "x\n")
        shutil.rmtree(state)
        self.run_line("persist.py", "restore", "state")
        self.assertTrue(os.path.isfile(os.path.join(state, "inhand.json")))
        self.run_line("state.py", "close")

    def open_sitting(self, state):
        """The sitting recorded open with this scratch, as `state.py open`
        records it."""
        from hypo import state as state_mod
        self.run_line("state.py", "set", values={"<an absolute directory>": state})
        state_mod.mark(self.scratch, state_mod.SITTING_KIND)
        config = os.path.join(self.base, "home", ".claude", "principal", "state.json")
        with open(config) as fh:
            data = json.load(fh)
        data["sittings"]["notebook:doc:abc#"] = {"id": "s203001020304", "scratch": self.scratch}
        with open(config, "w") as fh:
            json.dump(data, fh)

    def test_the_opening_s_progress_marked_and_read(self):
        self.env = dict(self.env, CLAUDE_CODE_SESSION_ID="s1")
        self.open_sitting(os.path.join(self.base, "durable", "state"))
        progress_lines = lines(SKILL, "progress.py")
        self.assertIn("tools/progress.py status", progress_lines)
        self.assertIn("tools/progress.py steps", progress_lines)
        self.run_line("progress.py", "done", values={"<step>": "agents", " --detail <word>": ""},
                      having="done <step>")
        self.run_line("progress.py", "blocked", values={
            "<step>": "tabs", "<why, in a few words>": "one tab not fetched"})
        said = self.run_line("progress.py", "status")
        self.assertIn("Done: agents.", said)
        self.assertIn("- tabs (once): blocked ", said)
        self.assertTrue(said.endswith("Next: card.\n"), said)
        # each step the skill names is one the tool knows, in its order
        from hypo import progress
        opening = flat(os.path.join(PARTS, "opening.md"))
        named = opening[opening.index("**The opening's progress.**"):
                        opening.index("**A reload the card asks for.**")]
        listed = re.findall(r"`([a-z-]+)`", named[named.index("`agents`"):
                                                   named.index("a name outside")])
        self.assertEqual(tuple(listed), progress.NAMES)
        # the brief installed over the sitting's graph marks its own step
        self.run_line("brief.py", "install",
                      values={"<the line's questions>": "rotation", "<time>": T})
        self.assertIn("Done: agents, brief.", self.run_line("progress.py", "status"))

    def test_the_hand_over_written_by_the_skill_s_line(self):
        state = os.path.join(self.base, "durable", "state")
        self.env = dict(self.env, CLAUDE_CODE_SESSION_ID="s1")
        self.run_line("state.py", "set", values={"<an absolute directory>": state})
        words = {"<what is not finished; what comes next, in order; what not to do>":
                 "the review is owed; then the close; no new line", "<time>": T,
                 "$STATE": state}
        self.assertEqual(self.run_line("inhand.py", values=words,
                                       having="handover $STATE").strip(), "w1")
        self.assertEqual(self.run_line("inhand.py", values=words,
                                       having="handover $STATE").strip(), "w2, replacing w1")
        said = self.run_line("inhand.py", "list", values={"$STATE": state})
        self.assertIn("Hand-over w2, from session s1", said)

    @unittest.skipUnless(shutil.which("git") and os.path.exists(os.path.join(ROOT, ".git")),
                         "the plugin runs from no checkout here")
    def test_the_reload_the_card_asks_for_checked_by_the_skill_s_line(self):
        head = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True,
                              text=True, timeout=60).stdout.strip()
        os.makedirs(os.path.join(self.scratch, "speaker", "ordo"))
        with open(os.path.join(self.scratch, "speaker", "ordo", "current.json"), "w") as fh:
            json.dump({"next": {"kind": "work", "prompt": "Reload the plugin.",
                                "reload": head, "put_at": T}, "updated": T}, fh)
        # the plugin here runs from a checkout: the session is recorded as
        # starting from it after the action was put, as the start hook records it
        from hypo import brief, reload
        self.env = dict(self.env, CLAUDE_CODE_SESSION_ID="s1")
        where = os.path.join(brief.brief_dir(os.path.realpath(self.project), self.env),
                             "sessions", "s1")
        os.makedirs(where)
        with open(os.path.join(where, reload.STARTED), "w") as fh:
            json.dump({"at": LATER, "source": "startup", "root": os.path.realpath(ROOT),
                       "head": head}, fh)
        text = [s for s in lines(SKILL, "reload.py") if "--current" in s][0]
        self.assertIn("--current $SCRATCH/speaker/ordo/current.json", text)
        said = self.run_line("reload.py", "check", having="--current")
        self.assertTrue(said.startswith("yes\n"), said)

    def test_a_time_is_stamped_and_the_hold_read_by_the_skill_s_lines(self):
        import datetime
        os.makedirs(os.path.join(self.scratch, "speaker", "ordo"))
        path = os.path.join(self.scratch, "speaker", "next.json")
        with open(path, "w") as fh:
            json.dump({"next": {"kind": "work", "prompt": "Water the plants.", "put_at": "now"}},
                      fh)
        text = [s for s in lines(SKILL, "card.py") if "--stamp" in s][0]
        self.assertEqual(self.run_line("card.py", values={"<that file>": path},
                                       having="--stamp"), "ok\n", text)
        with open(path) as fh:
            got = json.load(fh)
        self.assertEqual(got["next"]["put_at"], got["updated"])
        put = datetime.datetime(2030, 1, 2, 8, 50).astimezone().isoformat()
        # the Rule's day begins at midnight: today's date, read from the clock as the tool reads it
        today = datetime.date.today().isoformat()
        for name, body in (("current", {"next": {"kind": "question", "prompt": "Which room?",
                                                 "put_at": put}, "updated": put}),
                           ("rule", {"data": {"bells": [{"time": "09:00",
                                                         "office": ["Stretch"]}]}}),
                           ("ticks-" + today, {"data": {}})):
            with open(os.path.join(self.scratch, "speaker", "ordo", name + ".json"), "w") as fh:
                json.dump(body, fh)
        said = self.run_line("card.py", "holds", values={"<the Rule day>": today})
        self.assertIn("holds through the next bell: ", said)
        self.assertIn("rule day ", said)

    def test_the_continuity_check_and_the_backup(self):
        state = os.path.join(self.base, "durable", "state")
        self.env = dict(self.env, CLAUDE_CODE_SESSION_ID="s1")
        self.run_line("state.py", "set", values={"<an absolute directory>": state})
        self.run_line("inhand.py", "add", values={
            "<what is in hand>": "a fetch", "<time>": T, "$STATE": state})
        config = os.path.join(self.base, "home", ".claude", "principal", "persist.json")
        with open(config, "w") as fh:
            json.dump({"destination": os.path.join(self.base, "backup"), "sources": []}, fh)
        self.run_line("persist.py", having="backup.txt")
        with open(os.path.join(self.scratch, "speaker", "backup.txt")) as fh:
            self.assertEqual(fh.read(), "state: 3 copied, 0 unchanged, 0 removed\n")
        os.makedirs(os.path.join(self.scratch, "speaker", "ordo"))
        with open(os.path.join(self.scratch, "speaker", "ordo", "session.json"), "w") as fh:
            json.dump({"at": T, "rev": 0, "in_hand": [], "schedule": [], "jobs": {},
                       "holder": "s1"}, fh)
        with open(os.path.join(self.scratch, "speaker", "ordo", "current.json"), "w") as fh:
            json.dump({"next": {"kind": "work", "prompt": "Water.", "put_at": T,
                                "resolved_at": T}, "updated": T}, fh)
        from hypo import state as state_mod
        state_mod.mark(self.scratch, state_mod.SITTING_KIND)
        with open(os.path.join(state, "board.json"), "w") as fh:
            json.dump({"schema": 2, "rev": 1, "meta": {}, "jobs": {}}, fh)
        text = [s for s in lines(SKILL, "continuity.py") if "--state" in s][0] \
            .replace("$STATE", state).replace("$SCRATCH", self.scratch)
        text = TOOLS + text[len("tools"):]
        self.assertIsNone(UNFILLED.search(text), text)
        done = subprocess.run(["bash", "-c", text], cwd=self.project, capture_output=True,
                              text=True, env=self.env, timeout=60)
        self.assertEqual(done.returncode, 1, done.stderr)
        with open(os.path.join(self.scratch, "speaker", "continuity.txt")) as fh:
            said = fh.read().splitlines()
        self.assertEqual(len(said), 4, said)
        self.assertTrue(said[0].startswith("FAULT: work in hand: the session record "
                                           "(ordo/session), written at"))
        self.assertIn("seed the list from the record", said[0])
        self.assertTrue(all(s.startswith("FAULT: timed job") for s in said[1:3]))
        self.assertTrue(said[3].startswith("FAULT: card:"))
        clear = line(SKILL, "card.py", "clear").replace("$SCRATCH", self.scratch) \
            .replace("<time>", T)
        done = subprocess.run(["bash", "-c", TOOLS + clear[len("tools"):]], cwd=self.project,
                              capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(self.scratch, "speaker", "clear.json")) as fh:
            self.assertEqual(json.load(fh)["next"], {"kind": {"__delete__": True},
                                                     "prompt": {"__delete__": True}})
        # the close's removal of graded sealed texts
        prune = [s for s in lines(SKILL, "continuity.py") if "prune" in s][0] \
            .replace("$SCRATCH", self.scratch).replace("$STATE", state) \
            .replace("<this sitting's id>", "s203001020304")
        self.assertIsNone(UNFILLED.search(prune), prune)
        os.makedirs(os.path.join(self.scratch, "predictions"))
        with open(os.path.join(self.scratch, "sealed.md"), "w") as fh:
            fh.write("x\n")
        done = subprocess.run(["bash", "-c", TOOLS + prune[len("tools"):]], cwd=self.project,
                              capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_skill_says_who_receives_a_brief_and_the_order(self):
        skill = flat(SKILL)
        section = skill[skill.index("## The brief and the neighbourhood"):
                        skill.index("## What the sitting serves")]
        for words in ("defaults to nobody", "the clean reader receives nothing",
                      "the AI's own answers alone", "no worktree is made for a brief",
                      "The order today: conventions;",
                      "then the glossary entries in full; then the tradition on the line; then "
                      "by share",
                      "outside every repository", "is recorded by the hooks as it launches",
                      "every piece of work a kind carries is a job on the board",
                      "the speaker adds no entry of a job awaited for work that is a job on the "
                      "board", "an act that is no job, is an entry the speaker adds",
                      "Three stores stay three, each with its own writer",
                      "and writes none of them; a store it cannot read it says in one line",
                      "the list's alone and the same as before the view: no job of the board "
                      "and no launch goes into it",
                      "the oldest first, and never an entry of the list",
                      "a helper of no kind, or of a kind the list does not name, nothing",
                      "is an open line for the principal",
                      "never a later sentence without the one before it",
                      "reserved before lineage takes the rest",
                      "It is the project's and not one session's: kept in `$STATE`",
                      "no hook approves a launch", "A read is never checked.", "`ordo/session.schedule`",
                      "goes to the notebook's statement of conventions first"):
            self.assertIn(words, section)


class QuestionReadByMeaningTest(unittest.TestCase):
    """Rule 3 of the line: a question drafted on the user's side is read by
    meaning for whether it leads, before it is shown, and the word search is
    gone from its path."""

    @staticmethod
    def part(name):
        return flat(os.path.join(PARTS, name + ".md"))

    def test_rule_3_orders_the_reading_before_the_showing(self):
        text = self.part("ai-line")
        rule = text[text.index("3. **Two kinds of question.**"):text.index("4. **Draws.**")]
        for words in ("Then, before it is shown to the principal, it is read for whether it "
                      "leads the answerer, in a `lead` job",
                      "judges by meaning whether the question hands over an answer, a design or "
                      "a position of the user's record, so that the reply would echo that "
                      "record instead of being the AI's own",
                      "Stating a problem and the ends to be served is not leading; sharing "
                      "words with the record is not leading.",
                      "neither quotes nor paraphrases the notebook, and proposes no rewording",
                      "A question read as `leads` is never shown",
                      "Only a question read as `does not lead` becomes its own action on the "
                      "page",
                      "A revision is written over `question.md`, checked and read again before "
                      "it is shown again",
                      "It does not compare the approval's time with the reading's",
                      "one text is read once",
                      "or by a `lead` job of it the board holds, whatever was recorded of it",
                      "the job is never retried under its id: a new `lead` job, under a new id",
                      "Once three drafts of one question have been read as leading, no draft is "
                      "read again",
                      "saying that the question could not be drafted without leading",
                      "`tools/card.py check` refuses such a card unless that record is of "
                      "exactly the question the prompt shows and says `does not lead`",
                      "looks for no run of the user's words"):
            self.assertIn(words, rule)
        self.assertNotIn("repeats masked words", rule)
        self.assertLess(rule.index("before it is shown to the principal"),
                        rule.index("becomes its own action on the page"))

    def test_rule_4_backs_a_question_out_that_led_all_the_same(self):
        text = self.part("ai-line")
        rule = text[text.index("4. **Draws.**"):text.index("5. **On a divergence.**")]
        self.assertIn("--lead $SCRATCH/lines/<line>/<n>/lead.json", rule)
        for words in ("A question found later to have led all the same, on a later reading or "
                      "at the principal's word, cuts the line there.",
                      "sets aside together the led question and every later question of the "
                      "line, whose packets carried its answer",
                      "moved under the line's `held/`, nothing renumbered by hand and nothing "
                      "deleted",
                      "The line goes on from that number with a newly drafted question",
                      "each is carried as an open note of kind `change`",
                      "carries its earlier reading over, the same text being read once"):
            self.assertIn(words, rule)

    def test_the_board_s_table_and_the_coordinator_s_mapping_name_the_lead_job(self):
        self.assertIn("| `lead` | `full` | `question-reader` | `notebook`, `question`: the "
                      "question's file, `$SCRATCH/lines/<line>/<n>/question.md`, "
                      "`question_fingerprint`: its SHA-256 | `reply`: the verdict and the "
                      "reason, `fingerprint` |", self.part("board"))
        self.assertIn("| `lead` | question-reader | `full` |", flat(COORDINATOR))
        from hypo import board
        self.assertIn("lead", board.KINDS)

    def test_attenuation_says_the_verdict_is_a_reading(self):
        text = self.part("attenuation")
        for words in ("**Whether a question leads is a reading.** No tool decides it",
                      "its verdict is its reading and no more",
                      "What the tools hold is only that a reading was made, once for one text "
                      "as the board and the records hold the readings",
                      "a launch that never started is closed once its job is marked failed",
                      "a card that names no reading passes",
                      "cannot hand one job's run to another",
                      "A refused record leaves the record that stood",
                      "is held by its definition alone",
                      "is untested in a live sitting",
                      "whether it leads the answerer"):
            self.assertIn(words, text)


if __name__ == "__main__":
    unittest.main()
