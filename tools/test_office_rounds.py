"""The sitting's rounds as its commands run, and the sentences that hold
what no tool decides."""

import json
import os
import re
import unittest
from unittest import mock

import test_cli
from hypo import model
from support import fixture
from office_testkit import (
    HERE, ROOT, SKILL, PARTS, COORDINATOR, CHECKER, DOC, read, flat, line, Walk,
)


class ChainTest(Walk):
    """The chain after a record, by the coordinator's and the checker's own
    lines: the review's B2, a correct scoped page passing its check and a
    broken one failing it, and a failed link queued again by the skill's
    `retry`."""

    def chain(self, broken):
        self.begin()
        fetch, check = "s2-b3-2-fetch", "s2-b3-3-check"
        tabs = os.path.join(self.scratch, "tabs-b3.txt")
        with open(tabs, "w") as fh:
            fh.write("ti-esti\nparty\n")
        self.add([
            {"id": fetch, "sitting": "s2", "batch": "b3", "row": "2", "kind": "fetch",
             "tier": "small", "inputs": {"notebook": "doc:abc", "tabs": tabs}},
            {"id": check, "sitting": "s2", "batch": "b3", "row": "3", "kind": "check",
             "tier": "small", "waits_on": [fetch],
             "inputs": {"views": "%s/coordinator/views/%s" % (self.scratch, fetch),
                        "list": "%s/coordinator/lists/%s/doc-%s.json"
                                % (self.scratch, fetch, DOC)}},
        ])
        self.fetch(fetch, ["party", "ti-esti"], broken=broken)
        return check, self.check(check)

    def test_b2_a_correct_scoped_page_passes_its_check(self):
        check, (codes, status) = self.chain(broken=False)
        self.assertEqual((codes, status), ([0, 0, 0], "status: ok"))
        work = os.path.join(self.scratch, "check", check)
        with open(os.path.join(work, "graph.json")) as fh:
            self.assertEqual(sorted(q["id"] for q in json.load(fh)["questions"]),
                             ["party", "ti-esti"])
        self.assertEqual(self.reply(check, "page.py 0\nread.py 0\ncheck.py 0\n" + status),
                         "status: ok")
        self.coordinate("done", check)
        self.assertEqual(self.job(check)["state"], "done")

    def test_b2_a_broken_page_fails_it_and_the_link_is_retried(self):
        check, (codes, status) = self.chain(broken=True)
        self.assertEqual(codes, [0, 0, 1])
        self.assertEqual(status, "status: failed")
        self.reply(check, "check.py 1\n" + status)
        self.coordinate("fail", check)
        self.assertEqual((self.job(check)["state"], self.job(check)["reason"]),
                         ("failed", "helper"))
        # the coordinator has reported, and the speaker reads the board, not the report
        self.assertIn("never trusts the report over it", flat(SKILL))
        self.coordinate("lease", first=("drop",))
        self.speak("retry", check)
        self.assertEqual(self.job(check)["state"], "queued")


class UnicodeNameTest(ChainTest):
    """A tab whose name holds letters outside ASCII is fetched, lifted under
    its own name, and checked, by the same lines: the views tool, `page.py`,
    the checker's listing and `read.py` each take it as it stands. The name
    is invented."""

    NAME = "partí"

    def setUp(self):
        super().setUp()
        with open(fixture("valid"), encoding="utf-8") as fh:
            text = fh.read()
        renamed = text.replace('"to": "party"', '"to": "%s"' % self.NAME).replace(
            '"id": "party"', '"id": "%s"' % self.NAME)
        self.assertNotEqual(renamed, text)
        path = os.path.join(self.base, "renamed.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(renamed)
        patched = mock.patch.object(test_cli, "fixture", lambda name: path)
        patched.start()
        self.addCleanup(patched.stop)
        self.graph = model.load(path)

    def test_the_tab_is_saved_read_and_checked_under_its_name(self):
        self.begin()
        fetch, check = "s2-b3-2-fetch", "s2-b3-3-check"
        self.add([
            {"id": fetch, "sitting": "s2", "batch": "b3", "row": "2", "kind": "fetch",
             "tier": "small", "inputs": {"notebook": "doc:abc"}},
            {"id": check, "sitting": "s2", "batch": "b3", "row": "3", "kind": "check",
             "tier": "small", "waits_on": [fetch],
             "inputs": {"views": "%s/coordinator/views/%s" % (self.scratch, fetch),
                        "list": "%s/coordinator/lists/%s/doc-%s.json"
                                % (self.scratch, fetch, DOC)}},
        ])
        views, _ = self.fetch(fetch, [self.NAME, "ti-esti"])
        self.assertEqual(sorted(os.listdir(views)), sorted([self.NAME + ".json",
                                                            "ti-esti.json"]))
        codes, status = self.check(check)
        self.assertEqual((codes, status), ([0, 0, 0], "status: ok"))
        work = os.path.join(self.scratch, "check", check)
        with open(os.path.join(work, "graph.json"), encoding="utf-8") as fh:
            self.assertEqual(sorted(q["id"] for q in json.load(fh)["questions"]),
                             sorted([self.NAME, "ti-esti"]))

    def test_a_tab_too_large_for_the_conversation_is_lifted_from_its_saved_file(self):
        self.begin()
        fetch, check = "s2-b4-2-fetch", "s2-b4-3-check"
        self.add([
            {"id": fetch, "sitting": "s2", "batch": "b4", "row": "2", "kind": "fetch",
             "tier": "small", "inputs": {"notebook": "doc:abc"}},
            {"id": check, "sitting": "s2", "batch": "b4", "row": "3", "kind": "check",
             "tier": "small", "waits_on": [fetch],
             "inputs": {"views": "%s/coordinator/views/%s" % (self.scratch, fetch),
                        "list": "%s/coordinator/lists/%s/doc-%s.json"
                                % (self.scratch, fetch, DOC)}},
        ])
        self.fetch(fetch, [self.NAME, "ti-esti"], large=("ti-esti",))
        self.assertEqual(self.check(check), ([0, 0, 0], "status: ok"))

    # the chain's own tests are not run again under the new name
    test_b2_a_correct_scoped_page_passes_its_check = None
    test_b2_a_broken_page_fails_it_and_the_link_is_retried = None


class SentenceTest(unittest.TestCase):
    """What no tool decides, said where it is decided."""

    def setUp(self):
        self.skill = flat(SKILL)

    def test_the_coordinator_runs_every_review_and_is_the_only_helper_started(self):
        self.assertIn("The coordinator runs every kind the table gives a helper, every "
                      "`review` among them", self.skill)
        self.assertIn("The coordinator is the only helper this session starts", self.skill)
        self.assertNotIn("a reviewer only for a `review` job it claimed itself", self.skill)
        self.assertIn("One coordinator runs at a time", self.skill)

    def test_build11_the_launch_gate_holds_the_confined_speaker_to_the_coordinator(self):
        """The interviewer's tools list now names every kind, so the text says the gate holds it."""
        self.assertIn("It starts no helper but the coordinator, and the plugin's launch gate "
                      "holds it to that.", self.skill)
        self.assertIn("run the confined way, the launch gate lets it start neither", self.skill)
        self.assertNotIn("it can start neither", self.skill)

    def test_the_coordinator_confirms_its_claim_before_a_helper_starts(self):
        self.assertIn("A claim is made under the board's lock, against the job's state as "
                      "it stands then: where it lands the job is the coordinator's, and where it "
                      "is refused the coordinator starts nothing for that job.", self.skill)
        coordinator = flat(COORDINATOR)
        self.assertIn("Where the claim is refused, start nothing for it", coordinator)
        self.assertIn("A job failed, or a mark refused, ends the drain", coordinator)
        self.assertIn("You never retry a job.", coordinator)

    def test_the_old_board_is_imported_once_and_restamp_is_the_principal_s(self):
        self.assertIn("Where the board's `status` already shows a board standing, they were "
                      "taken in: the export and the import are not run again", self.skill)
        self.assertIn("`tools/board.py restamp --by <this sitting's id>`", self.skill)
        self.assertIn("The speaker runs it only at the principal's word", self.skill)
        self.assertIn("The jobs of a board lost and not in the copy are never added again",
                      self.skill)
        self.assertIn("the jobs of the board left behind are not added again", self.skill)
        self.assertIn("handed that token, the id of the job awaited", self.skill)
        self.assertIn("refuse the coordinator a lease of its own", self.skill)

    def test_the_drain_is_bounded_and_never_spans_a_pair(self):
        for text in (self.skill, flat(COORDINATOR)):
            self.assertIn("`record`", text)
            self.assertIn("five", text)
        self.assertIn("A drain never spans a `record` and its `review`, nor a `seal` and its "
                      "`grade`, of one row", self.skill)
        self.assertIn("in the foreground", self.skill)
        self.assertIn("that rests on the board's lease", self.skill)

    def test_questions_stand_where_the_reader_s_gate_opens(self):
        self.assertIn("`$SCRATCH/questions/<n>.md`", self.skill)
        self.assertIn("`$SCRATCH/answers/<n>.md`", self.skill)

    def test_shares_are_listed_over_the_opening_s_graph_only(self):
        self.assertIn("`residue.py list --by-share` is run over this graph, the opening's "
                      "whole-notebook read, and no other", self.skill)
        self.assertNotIn("over a fresh fetch of what the sitting wrote, and say", self.skill)

    def test_the_line_doc_goes_on_the_board_by_its_bare_id(self):
        self.assertIn("its bare id, the trailing id of its address", self.skill)

    def test_the_tabs_file_is_one_name_a_line(self):
        self.assertIn("a file of tab names, one name a line", self.skill)

    def test_the_rows_file_is_one_entry_a_run(self):
        self.assertIn("one entry per run of a tool, in the order the tools were run", self.skill)
        self.assertIn("`--text \"$(cat <that file>)\"`", self.skill)
        self.assertIn("`jq` must be installed", self.skill)

    def test_minor_10_a_failed_job_s_reply_is_read_by_its_path(self):
        self.assertIn("The speaker reads the failed job's reply, the file "
                      "`$SCRATCH/coordinator/replies/<job id>`, since a failed job carries "
                      "no result", self.skill)
        self.assertNotIn("by the `reply` its result names where there is one", self.skill)

    def test_b2_the_check_says_what_it_covers(self):
        self.assertIn("It does not run `tools/verify.py`", self.skill)
        self.assertIn("**The check after a record is scoped.**", self.skill)
        self.assertIn("It does not run `verify.py`", flat(CHECKER))

    def test_minor_12_what_the_scratch_may_be(self):
        self.assertIn("`$SCRATCH` is an absolute path spelled in letters, digits and "
                      "`_ . + -`", self.skill)
        self.assertIn("No directory on it is named `questions`, `answers`, `replies`, "
                      "`results`, `sealed`, `rows`, `check` or `coordinator`", self.skill)

    def test_the_skill_states_no_goal_of_its_own(self):
        serves = self.skill[self.skill.index("## What the sitting serves"):
                            self.skill.index("## Ground rules")]
        for words in ("This skill states no goal of its own.",
                      "The sitting serves that portion of the principal's rule of life that can "
                      "be delegated to the AI, as the notebook states it.",
                      "The AI's graph is built by a line that arrives at the principle by which "
                      "the delegated actions are carried out",
                      "This skill is meant to be a projection of the AI's graph: each of its rules "
                      "following from an answer there, and citing it.",
                      "Most of it was built straight from the principal's words, as a stopgap, "
                      "before the AI's graph held answers that cover it.",
                      "A part of it is rebuilt when the AI's graph comes to cover that part and "
                      "would build it differently",
                      "How the AI's graph realizes the user's is not fixed here.",
                      "Each is an observation and never a verdict",
                      "or to a stated reason why none is owed",
                      "A count is read, and never driven."):
            self.assertIn(words, serves)
        self.assertNotIn("## The goal", self.skill)
        self.assertNotIn("is a reconciliation of the AI's graph", self.skill)
        self.assertNotIn("weighted by the share each principle carries", self.skill)
        self.assertNotIn("the goal says", self.skill)

    def test_the_round_s_rules_each_have_their_key_sentence(self):
        round_ = self.skill[self.skill.index("**3 — One action at a time: the round.**"):
                            self.skill.index("**4 — The batch point.**")]
        for words in (
                "1. **One question at a time, put as one concrete case.**",
                "Nothing accompanies it: no recommendation, no tradition on the question being "
                "put, no list of what is sealed, no line telling the principal how to answer.",
                "The tradition on the last answer, already given, stands in the action context "
                "above it (rule 4): it is on that answer, never on the question now put.",
                "The aporia the line is pursuing, with what each possible answer will be tested "
                "against, is sealed by the speaker in a file of its own",
                "Seals exist mechanically and are not listed to the principal.",
                "3. **The question's file holds no answer.**",
                "nothing of the sitting: no answer and no admission of the principal's",
                "restated and never word for word",
                "the prediction is that the principal declines to pick and says what is missing",
                "First the answer as the speaker read it, a restatement and never word for word; "
                "then tradition for and against the answer that was given",
                "what was predicted, where the result diverged, and how or whether that gap is "
                "addressed",
                "unrevised when the next answer comes, it stands",
                "Tradition readings are recorded as the round goes, without waiting for "
                "approval",
                "as a note opening with the word *pending* that calls it a lead, never marked "
                "verified, stating the party's position and never the answer it was given "
                "after, the question or its case, through the recorder",
                "a review that states or changes a principle carries no tradition, and a review "
                "of mechanism is followed, after its answer, by tradition for and against that "
                "answer",
                "which is the speaker's reading of the principal's word that the readings given "
                "after two reviews of mechanism were good, and no rule the principal dictated",
                "ends with the stamp of the record of predictions",
                "sealed the same way as a question, and the principal's choice is graded against "
                "the sealed one",
                "once it is graded, a failed prediction is recorded and an agreeing one counted",
                "what was built is reported in the action context",
                "5. **The principal may always override the action ranked first**",
                "An override is an observation of a gap, never a verdict",
                "the page keeps showing the deferred action beside the revised one",
                "it is carried in every whole-document `set` of `ordo/current` until it is done "
                "or the principal drops it",
                "6. **The next action is one of four kinds: question, office, work, review.**",
                "a review is put exactly as a question is",
                "a review of mechanism carries the speaker's recommendation, in "
                "`next.recommendation`, its own field and never in the case, and a review that "
                "states or changes a principle, a grant or a row stating a principle among them, "
                "is put with no recommendation, as a question is, and the page shows none",
                "a prediction is sealed before every review as well, by the speaker itself",
                "the file says who predicted",
                "There are no checklists.",
                "7. **Bells.** An unresolved office of the principal's shows first unless the "
                "principal has set it aside or an action put before the bell rang is still "
                "pending; items run by the session never hold the card.",
                "until each of the principal's is done, overruled or marked not due, or the "
                "principal sets the office aside; only then does the speaker's own next action "
                "show",
                "an item may be taken up",
                "among a bell's unresolved items the page shows a taken one first, else the first "
                "open one",
                "A `work` action has no mark: it stays `next` in `ordo/current` until the speaker "
                "changes it on the principal's word.",
                "The page always shows the next bell",
                "always in the context panel, on one timeline",
                "An office item marked `by: \"session\"` is the speaker's, not the principal's",
                "puts any question it raises on the page as an action, and writes its mark; the "
                "principal never reports it",
                "a transient action divergence",
                "the speaker writes `office_deferred` only at the principal's word",
                "an observation of a gap, as **Observations** says, and never a verdict",
                "clears it when the principal takes the office up again",
                "A measured value the principal reports with an item is kept as a plain field in "
                "the day's marks document beside the marks.",
                "The page writes nothing",
                "an overruled office item is an observation like any other override",
                "8. **Every time the speaker stamps is read from the clock, never typed**",
                "9. **The speaker, at the full tier, writes no code, page or tooling itself.**",
                "the judge is never the tier judged",
                "10. **Every ask of the principal is an action on the page, in order.**",
                "The speaker never leaves an ask only in the session's text",
                # round three, S7
                "Every explanation, every answer to a question of the principal's, and every "
                "report of what was done goes in the page's action context, `context`, as its "
                "`heading` and `paragraphs`, or in `context.log`.",
                # the session's printed text is a log of operations
                "Anything that needs the principal's attention is on the page: an action, a "
                "result the principal should know, an error, a helper's finding, a thing owed by "
                "the principal; where the page is in use, what is only in the session's text has "
                "not been presented.",
                "What the speaker prints in the session never repeats what the page presents: "
                "the session's printed text is a log of operations, each in the fewest words "
                "that identify it, for example a version written, a job launched, a helper's "
                "verdict in a word, a refusal, a pull request's number and state, a wait or a "
                "stop, with no explanation, no summary of the page and no restating of a "
                "question or a recommendation.",
                "Every write of the page is logged, by the version written; where the write puts "
                "on the page something that needs the principal's attention other than the "
                "action itself, an error, a refusal, a helper's finding or a thing owed, the log "
                "line says in a word that the page holds one, a pointer and not a summary.",
                "Where the page is not in use or cannot be relied on, the session says so and "
                "says the thing itself: where the page could not be written, where the sitting "
                "runs without one, and at every stop before the page's store is read at the "
                "opening, the stops of **Before anything** among them.",
                "Once the page is written again, what was said only in the session is written "
                "to the page as well, since the page is its record.",
                "Context above a question of principle still carries no recommendation (rule 1).",
                # round three, B1, S5, S6
                "The page counts it only where `since` is at or after the moment the named bell "
                "rang in the current Rule day, and the speaker removes it in its first write "
                "after a later bell has rung or the Rule's day has turned.",
                "the speaker itself runs it, with its own tools, when the timing is right",
                "It is the one act not put to the principal: the Rule, written at the "
                "principal's word, is the grant.",
                "An office set aside, or left unresolved, when a later bell rings does not "
                "vanish: the page shows only the latest bell's office on the card, and the "
                "speaker lists those items in the action context as still due from the earlier "
                "bell until the principal says done, overruled or not due for each.",
                # round three, S8: sentences no test held
                "This session does not read the sealed file until the answer is in.",
                "while it stands the page shows the speaker's next action with the office under "
                "it, still due",
                "carries it in every whole-document `set` of `ordo/current`, and clears it",
                "it never holds back the speaker's own next action",
                "`office_deferred`'s `since`, `ordo/agenda`'s `fetched`, `context.at` and "
                "each `at` of `context.log`, and a line's `opened_at` and `touched_at`"):
            self.assertIn(words, round_)
        self.assertNotIn("a helper it starts", self.skill)
        self.assertNotIn("runs itself, or by a helper", self.skill)
        self.assertNotIn("a later bell ends it", self.skill)
        self.assertNotIn("Put the question, with the four parts of the step", self.skill)
        self.assertNotIn("Tradition readings go to the notebook only with the principal's "
                         "approval", self.skill)
        self.assertNotIn("a review of mechanism included", self.skill)
        self.assertNotIn("sealed the same way as a review", self.skill)
        self.assertNotIn("collection `predictions`", self.skill)
        self.assertNotIn("reports what they hand back in the action context", self.skill)
        self.assertNotIn("marks it as given", self.skill)
        with open(SKILL, encoding="utf-8") as fh:
            core = " ".join(fh.read().split())
        self.assertNotIn("one or two lines saying the page changed", round_)
        self.assertNotIn("one or two lines saying the page changed", core)
        for words in ("Anything that needs the principal's attention is presented here, in the "
                      "next action, the action context or its log, and the session's printed "
                      "text, a log of operations only, never repeats it (rule 10).",
                      "where the write still cannot be made, the session says so and says the "
                      "thing itself, since the page cannot carry it (rule 10)"):
            self.assertIn(words, flat(os.path.join(PARTS, "page.md")))
        self.assertIn("The session's printed text is a log of operations in the fewest words "
                      "that identify each, never repeating what the page presents; every write "
                      "of the page is logged by its version, and says in a word where it holds "
                      "an error, a refusal, a helper's finding or a thing owed. Where the page "
                      "could not be written, where the sitting runs without one, and at every "
                      "stop before the page's store is read at the opening, the session says so "
                      "and says the thing itself.", core)
        self.assertIn("where the page is in use, what is only in the session's text has not "
                      "been presented", core)
        self.assertNotIn("one or two lines saying the page changed",
                         flat(os.path.join(PARTS, "page.md")))
        departures = flat(os.path.join(PARTS, "departures.md"))
        self.assertIn("The session's printed text is a log of operations in the fewest words "
                      "that identify each, every write of the page logged by its version, where "
                      "before it was one or two lines saying the page changed.", departures)
        attenuation = flat(os.path.join(PARTS, "attenuation.md"))
        for words in ("**The session's printed text is held by reading.** Nothing checks what "
                      "the speaker prints in the session",
                      "a second voice, said as such on the page, in the action context.",
                      "the speaker says so to the principal on the page, in the action context",
                      "a kind that keeps failing is said to the principal on the page, in the "
                      "action context."):
            self.assertIn(words, attenuation)

    def test_round_two_the_count_the_brief_s_ask_and_no_speaker_write(self):
        """Round two: S2, S4, S12."""
        self.assertIn("Only a question of principle is counted", self.skill)
        self.assertIn("An office item, a review and a work action are not counted.", self.skill)
        self.assertNotIn("Every action put is counted as a question", self.skill)
        self.assertIn("put on the page as the sitting's first action, a `review`, like any other",
                      self.skill)
        self.assertIn("The speaker never writes the notebook. Never work around a refusal.",
                      self.skill)
        self.assertNotIn("gives the word for the speaker to send that write itself", self.skill)

    def test_round_three_reports_go_on_the_page(self):
        """S7: the brief, the close and a failed link are on the page."""
        for words in ("**2 — The brief.** The brief is a report, written on the page, in the "
                      "action context (rule 10), and not in the session's text.",
                      "Run `status` again and say on the page, in the action context, what "
                      "stands open",
                      "tells the principal on the page, in the action context, which link failed "
                      "and why in a sentence"):
            self.assertIn(words, self.skill)
        self.assertIn("An office item the Rule gives the session to run is run by the speaker "
                      "itself and is not put to the principal", self.skill)
        self.assertIn("save an office item the Rule gives the session to run", self.skill)
        self.assertIn("The session's shell stays in the project", self.skill)

    def test_round_three_the_turn_s_paragraph(self):
        """B1, S6, S8, S9: the turn's paragraph says what rule 7 says."""
        turn = self.skill[self.skill.index("At each turn the speaker reads and writes (rule 7)"):
                          self.skill.index("## Procedure")]
        for words in ("While the latest bell has an item of the principal's unresolved, the page "
                      "is putting the office and not `next`",
                      "or the principal sets the office aside, except while an action put "
                      "before the bell rang is still pending",
                      "the pending action is resolved after the bell, then the very next item is "
                      "the office item; items run by the session never hold the card",
                      "the speaker reads the clock and writes `taken`",
                      "the speaker lists each in the action context as still due from that bell "
                      "until the principal says done, overruled or not due for it, and lets none "
                      "lapse without that word",
                      "the speaker writes `office_deferred`, only at the principal's word",
                      "it removes it too in its first write after a later bell has rung or the "
                      "Rule's day has turned"):
            self.assertIn(words, turn)
        self.assertNotIn("lets them lapse", self.skill)

    def test_two_ways_to_start_and_what_holds_in_the_open_one(self):
        before = self.skill[self.skill.index("## Before anything"):
                            self.skill.index("## Ground rules")]
        for words in ("**The confined way.**", "**The open way.**",
                      "the gates still bind every helper by its kind",
                      "a helper that is no kind of this plugin is refused any write aimed at the "
                      "notebook",
                      "nothing but this text keeps the speaker itself off the notebook"):
            self.assertIn(words, before)
        self.assertNotIn("stops here, and tells the principal the command of ground rule 1",
                         self.skill)
        self.assertIn("**In the open way this text alone keeps the speaker off the notebook.**",
                      self.skill)
        self.assertIn("**A recorder's write may be refused by a permission check.**", self.skill)
        self.assertIn("Never work around a refusal.", self.skill)

    def test_the_departures_list_the_reversals(self):
        departs = self.skill[self.skill.index("## Where this entry point departs"):]
        for words in ("An ordinary session may run a sitting, the open way",
                      "A question is put alone, where before",
                      "Every ask of the principal is an action on the page"):
            self.assertIn(words, departs)

    def test_the_attenuation_names_what_is_untested_and_left(self):
        for words in ("is what a live session has shown for one version of the harness, "
                      "2.1.335; nothing promises it, and it may change with the harness",
                      "The harness names a helper in the Agent call's result by its id "
                      "(`agentId: <id>`), not by a path.",
                      "The shell gate admits the coordinator `views.py` by a helper's id alone, "
                      "letters and digits, never a transcript's path.",
                      "`tools/smoke.py check` finds each helper's transcript it reads the same "
                      "way, and fails where one is not found",
                      "holding a view that names the node read and says `complete: true` outright.",
                      "`tools/views.py` takes the path only from the harness's line at its fixed "
                      "place, never from a line after it, where the content may stand",
                      "That refuses, too, ordinary spellings in the scripts that write a "
                      "zero-width joiner or non-joiner inside a word; and a refused name stops the "
                      "whole run",
                      "a file of another spelling an earlier run left in the same directory is not "
                      "removed",
                      "any read refused or not whole fails it, a read of something not asked for "
                      "included",
                      "What the tool does not check is that the fetcher read every tab it was "
                      "handed",
                      "a tab whose first read is too large and not whole cannot be fetched by "
                      "this road",
                      "The check also fails where a helper's transcript is not where "
                      "`tools/views.py --helper` finds it, so a harness that keeps it elsewhere "
                      "shows there before a `fetch` fails for it.",
                      "The guards have a blind spot outside the project",
                      "A reply on disk is the coordinator's copy",
                      "The shell and the files are bound for the helpers, not for the speaker"):
            self.assertIn(words, self.skill)


class StopgapTest(unittest.TestCase):
    """What the principal said of predictions, tradition, writing as the round
    goes, merging, hinges, the head kept after a compaction and the board's
    keys, each carried by the skill, and each rule it reverses listed."""

    def setUp(self):
        self.raw = read(SKILL)
        self.skill = flat(SKILL)

    def section(self, heading, until):
        return self.skill[self.skill.index(heading):self.skill.index(until)]

    def test_after_a_compaction_is_the_first_section_and_short(self):
        headings = re.findall(r"^## .*$", self.raw, re.M)
        self.assertEqual(headings[0], "## After a compaction")
        start = self.raw.index("## After a compaction")
        body = self.raw[start:self.raw.index("\n## ", start + 3)]
        self.assertLessEqual(len(body.strip().splitlines()), 25)
        # well inside the head a compaction keeps, some 5,000 tokens
        self.assertLess(start + len(body), 5000 * 3)
        flat_body = " ".join(body.split())
        for words in ("`${CLAUDE_PLUGIN_ROOT}/skills/office-hours/SKILL.md`",
                      "with the Read tool in parts, by `offset` and `limit`, to its last line",
                      "`ordo/current`", "the open documents of `lines`",
                      "`tools/predictions.py stamp $SCRATCH/graph.json --added "
                      "$SCRATCH/predictions --at <time> > $SCRATCH/speaker/stamp.txt`",
                      "as `tools/state.py scratch` prints it with the sitting's id",
                      "whose answer is not yet in `$SCRATCH/answers/` stands: it is not sealed "
                      "again",
                      "nothing is done from what survives of it"):
            self.assertIn(words, flat_body)
        # the last line it names is the file's last section's opening
        self.assertIn("What this entry point says now that reverses what it said before:",
                      self.raw)

    def test_the_record_of_predictions_is_the_notebook(self):
        rec = self.section("## The record of predictions", "## Procedure")
        for words in ("What is learned about predicting the principal must not be transient",
                      "as a stopgap (**What the sitting serves**)",
                      "There is no store of predictions and no store of lessons beside the "
                      "notebook.",
                      "**A failed prediction is a divergence.**",
                      "names the seal graded by its id, who predicted, the kind of action, the "
                      "grade and the direction, and never the answer or the case",
                      "so that two failures in the same words are two notes",
                      "on the tab of the question whose answer it predicted",
                      "There is no tab of predictions of its own.",
                      "The speaker names the tab; no tool guesses it.",
                      "`sealed prediction (Claude's, not the user's position): …`",
                      "is written once more, on the tab where it last failed",
                      "The tally and the stamp read the prediction notes on every tab",
                      "in the line doc's Fidelity rounds section",
                      "which needs no new form",
                      "**The lessons are record.** A clean reader reads the notebook, and so "
                      "reads these notes and the lessons in them",
                      "It is never handed the stamp or the tally",
                      "**Before every prediction of the speaker's own**",
                      "Only then is its fingerprint taken."):
            self.assertIn(words, rec)
        from hypo import predictions
        for name in predictions.DIRECTIONS + predictions.FAILED:
            self.assertIn("`%s`" % name, rec)
        self.assertIn("**The record of predictions is held by reading.**", self.skill)
        self.assertNotIn("ArtifactData` `list` of `predictions`", self.skill)

    def test_every_lesson_is_the_invented_one_or_a_placeholder(self):
        """B1: the skill gives a lesson only as a placeholder, and the tests use
        one invented lesson, about weather and days."""
        self.assertEqual(re.findall(r'--lesson "([^"]*)"', self.skill), ["<the lesson>"])
        import test_predictions
        self.assertEqual(test_predictions.LESSON,
                         "A rule about days is asked about weather too.")
        with open(os.path.join(HERE, "test_predictions.py"), encoding="utf-8") as fh:
            body = fh.read()
        self.assertEqual(set(re.findall(r'lesson="([^"]*)"', body)),
                         {"a rule about days is asked about  weather too",
                          "Ask about the post as well as the plants."})

    def test_tradition_and_writing_as_the_round_goes(self):
        for words in ("The principal approved the readings of tradition given and asked that "
                      "they be recorded as the round goes.",
                      "A party's graph is expected to follow the structure of the user's and the "
                      "AI's; that change of form is not made here, and is carried as an open "
                      "line",
                      "**Written as the round goes.** The principal has given leave to write to "
                      "the notebook as the round goes.",
                      "once its restatement has been shown in the action context, so that the "
                      "principal may correct it before the job is added",
                      "None is first put as a review of rows.",
                      "Everything else, a sentence, a case, and anything that changes a standing "
                      "answer, still goes through the batch point's reviews.",
                      "Three notes are written at the round without a review of rows"):
            self.assertIn(words, self.skill)

    def test_tradition_on_a_new_fact_is_recorded_before_the_next_action(self):
        rule = self.section("4. **After the answer, in this order on the page.**",
                            "5. **The principal may always override")
        for words in ("Tradition follows an answer whenever the answer brings a new fact, "
                      "whatever the kind of action it answers",
                      "tradition on a newly reported fact is always given",
                      "every reading given, on the page or, where there is none, in the "
                      "session's words, is recorded in the notebook in the same round, before "
                      "the next action is put",
                      "on the `dictate` tab, at the end of its Hinge section, naming its party, "
                      "stating the party's position only, never the answer, the question or its "
                      "case, called a lead and never marked verified",
                      "`tools/tradition.py rows <the dictate tab's file in that fetch's views "
                      "directory> $SCRATCH/tradition/<job id>.json",
                      "The next action is not put while a reading given is unrecorded",
                      "appends to the context, in `context.log`, that the readings were "
                      "recorded",
                      "Where the `record` job fails, or its rows cannot be made",
                      "at the board's limit of attempts, or once a second set of rows drawn for "
                      "the same readings has failed or could not be made, the readings are "
                      "carried as an open note of kind `work`, the action context says that "
                      "they are not recorded, and the next action is then put.",
                      "where that tab has no Hinge section, they go at the end of its last "
                      "section, named by `--section`",
                      "those writes are not held, and what waits is the speaker's own next "
                      "action, the next write of `next`",
                      "a `fetch` job of the `dictate` tab is run first",
                      "--after <the last block of its Hinge section>"):
            self.assertIn(words, rule)
        self.assertIn("neither touches the tradition on a new fact an answer brings, which "
                      "rule 4 gives after an answer of any kind", self.skill)
        self.assertIn("5 to 10 bind every action, and so does rule 4's tradition on a new "
                      "fact and its recording", self.skill)
        build = self.section("9. **The speaker, at the full tier", "10. **Every ask")
        for words in ("The speaker never tells the principal that the process will change "
                      "from now on without starting the mechanism in the same round",
                      "it says that the process has not changed until that pull request is "
                      "merged and the plugin loaded again",
                      "A note in the speaker's own memory is not the mechanism.",
                      "the change is named to the principal as an open note of kind `change`, "
                      "and the process is said not to have changed until that lands"):
            self.assertIn(words, build)
        departs = self.skill[self.skill.rindex("What this entry point says now that "
                                               "reverses"):]
        self.assertIn("Tradition follows every answer that brings a new fact, whatever the "
                      "kind of action", departs)
        self.assertIn("**The card's check and the readings' rows hold shapes, not sense.**",
                      self.skill)
        self.assertIn("checked with `tools/card.py check <that file>`; it is sent only once "
                      "the check prints `ok`", self.skill)

    def test_merging_and_the_reload(self):
        rule = self.section("9. **The speaker, at the full tier", "10. **Every ask")
        for words in ("what was built is reported in the action context; a build that "
                      "changes what the principal decides, a rule of a skill or what the page "
                      "shows among it, is put to the principal as a review and waits for the "
                      "answer; and then the speaker may merge, unless the principal said "
                      "otherwise",
                      "The principal has given leave to merge pull requests unless the "
                      "principal says otherwise",
                      "the pull request's checks pass; the full tier's adversarial review of it "
                      "returns, with no blocker left open",
                      "The first two conditions are mechanism, the speaker's and not the "
                      "principal's words.",
                      "puts the reload of the plugin to the principal as a `work` action on the "
                      "page"):
            self.assertIn(words, rule)
        boot = flat(os.path.join(ROOT, "skills", "bootstrap", "SKILL.md"))
        self.assertIn("**The author merges, or this run at the principal's leave.**", boot)
        self.assertIn("those two conditions are mechanism", boot)
        self.assertNotIn("It never merges", boot)

    def test_hinges_in_the_ai_s_graph(self):
        line = self.section("## The line in the AI's graph", "## Attenuation")
        for words in ("10. **Every presupposition is a hinge.**",
                      "A hinge is justified only by a later answer of the AI's own that it is "
                      "linked to",
                      "`tools/hinges.py unjustified $SCRATCH/graph.json`",
                      "`tools/hinges.py place $SCRATCH/lines/<line> --n <n> --under <id> > "
                      "$SCRATCH/lines/<line>/<n>/place.json`",
                      "It reads the line's directory alone, and nothing of the user's record.",
                      "a new tab of the AI's own record needs no dictation",
                      "`tools/hinges.py rows $SCRATCH/lines/<line>/<n>/place.json --line "
                      "$SCRATCH/lines/<line> --line-name <line> --node <node id> --kind <kind> "
                      "--read <the tab's read> > $SCRATCH/rows/<job id>.json`",
                      "Placing on a new tab is two steps, in this order, and no one command "
                      "prints both"):
            self.assertIn(words, line)
        answerer = flat(os.path.join(ROOT, "clean", "answerer.md"))
        self.assertIn("\"Presupposes:\" stands on a line of its own, and under it, one to a "
                      "line, each line opening with \"- \"", answerer)

    def test_the_page_named_missing_and_the_old_board_taken_in(self):
        before = self.section("## Before anything", "## Ground rules")
        for words in ("Publish the plugin's `web/ordo.html` once as a private artifact, with the "
                      "db and user capabilities and rules that let only its owner read and "
                      "write, and put its address in `.principal/notebook.json` as `page`",
                      "Then start the sitting again.",
                      "Where `.principal/notebook.json` still names a `board`",
                      "taken in by the board tool's `import` mode and the key removed",
                      "the principal, never this session, deletes the artifact"):
            self.assertIn(words, before)
        self.assertNotIn("The project names no board", self.skill)
        self.assertNotIn("web/board.html", self.skill)
        self.assertIn("tells the principal to publish `web/ordo.html` once as above",
                      self.skill)

    def test_the_review_card_s_order_is_unchanged(self):
        self.assertIn("The page keeps that order, heading, \"Written\", paragraphs, tradition, "
                      "prediction, notes and the records, whatever the data's.", self.skill)

    def test_each_reversal_is_listed(self):
        reversals = self.skill[self.skill.rindex("What this entry point says now that "
                                                 "reverses"):]
        for words in ("A failed prediction is recorded on the notebook at the round, as a "
                      "divergence",
                      "A review of mechanism is followed by tradition for and against its "
                      "answer, where before a review carried none. This one is the speaker's "
                      "reading of the principal's word",
                      "Readings of tradition are recorded on the parties' tabs at the round, as "
                      "leads never marked verified, by a `record` job, without waiting for "
                      "approval, where before",
                      "A requirement the principal states is recorded on the notebook as a "
                      "*pending* note at the round it is said",
                      "In the open way the speaker may merge",
                      "Every presupposition a question on a line carries in is recorded as a "
                      "hinge"):
            self.assertIn(words, reversals)
        self.assertNotIn("An act is sealed by the speaker", reversals)


if __name__ == "__main__":
    unittest.main()
