"""The sitting's opening, its resume and when a bootstrap is asked for."""

import json
import os
import unittest

from hypo import page
from office_testkit import ROOT, SKILL, PARTS, DOC, read, flat, spans, line, Walk


class OpeningTest(Walk):
    """The opening's read over every tab, and a rows file of one note made
    by the skill's own lines."""

    def test_the_opening_and_a_rows_file(self):
        jid = "s2-open-1-fetch"
        every = sorted(q.id for q in self.graph.questions)
        self.lift(jid, self.transcript(every))
        values = {"<job id>": jid, "<document id>": DOC}
        self.sh(line(SKILL, "page.py"), values)
        built = self.sh(line(SKILL, "read.py"), values)
        self.assertIn("%d questions" % len(every), built.stdout)
        self.sh(line(SKILL, "residue.py", "list"))
        self.sh(line(SKILL, "divergence.py", "list"))

        # a note on canon's Thesis, its words printed to a file
        record = "s2-b4-1-record"
        rows = os.path.join(self.scratch, "rows", record)
        os.makedirs(rows)
        read = os.path.join(self.scratch, "coordinator", "views", jid, "canon.json")
        with open(read, encoding="utf-8") as fh:
            blocks = page.blocks(fh.read())
        start = next(i for i, (_, md) in enumerate(blocks) if md == "## Thesis")
        end = next(i for i in range(start + 1, len(blocks)) if blocks[i][1].startswith("## "))
        words = os.path.join(rows, "note.txt")
        with open(words, "w") as fh:
            fh.write("open: w · kind: work · whose: ai · from: f · returns: r\n")
        text = [s for s in spans(SKILL) if s.startswith("--text \"$(cat")][0]
        insert = line(SKILL, "inplace.py", "note", "insert").replace("--text T", text)
        out = os.path.join(rows, "1.json")
        done = self.sh(insert + " > " + out, {"READ": read, "ID": blocks[end - 1][0],
                                               "<that file>": words})
        self.assertIn("on: Thesis", done.stderr)
        values = {"<node id>": self.graph.get("canon").body, "<job id>": record, "<n>": "1",
                  "<every .entry file, named in order>": os.path.join(rows, "1.entry")}
        self.sh(line(SKILL, "jq", "-c"), values)
        self.sh(line(SKILL, "jq", "-s"), values)
        with open(os.path.join(self.scratch, "rows", record + ".json")) as fh:
            made = json.load(fh)
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0]["node"], self.graph.get("canon").body)
        self.assertEqual(made[0]["op_id"], record + "-1")
        self.assertEqual(made[0]["payload"]["ops"][0]["op"], "insert")


class ResumeTest(unittest.TestCase):
    """What a session resuming a sitting reads from durable state alone: the
    opening's progress, a reload the card asks for, the one hand-over, and
    the brief keyed by the project."""

    def setUp(self):
        self.skill = flat(SKILL)

    def test_the_opening_s_progress_is_data(self):
        for words in ("Which steps of the opening are done is kept as data, never only in the "
                      "session's words",
                      "written and read only by `tools/progress.py`",
                      "counts as done only for the session that marked it",
                      "`tools/brief.py install` marks `brief` itself, and "
                      "`tools/predictions.py stamp` marks `predictions`, the stamp made",
                      "reading what the stamp printed is the speaker's act",
                      "the line doc the last `probe` names read",
                      "The first steps, read before a new sitting is opened, are marked once the "
                      "sitting is recorded open, in the order they were done.",
                      "the speaker runs `tools/progress.py adopt`",
                      "a step with no evidence is not done",
                      "`shares`, `residue`, `divergence` and `lines` are run again over the "
                      "graph; `report` is never made again on a resume where an action was put, "
                      "or the session record written, after this sitting opened",
                      "it refuses a scratch carried from another sitting",
                      "The opening's jobs are added in the batch `open`.",
                      "`tools/progress.py aside` renames it beside itself under the time, never "
                      "deleting it",
                      "resumes at the first step it names not done, a blocked one among them, "
                      "doing again nothing it shows done",
                      "and it reads the opening's progress, `tools/progress.py status`, and "
                      "resumes the opening at the first step it names not done",
                      "a session resuming reads `tools/progress.py status` and resumes at the "
                      "first step it names not done",
                      "the work in hand in `$STATE` and `tools/progress.py status`"):
            self.assertIn(words, self.skill)

    def test_a_reload_checks_itself(self):
        for words in ("naming the merge's whole commit id in its `next.reload` (`page.md`), so "
                      "that a "
                      "session resuming checks the reload itself and clears the action on a yes",
                      "names the reload owed, its commit in `next.reload`, which every resume "
                      "checks with `tools/reload.py check` and clears on a yes",
                      "On `yes` the reload was made: the speaker writes the action's "
                      "`resolved_at` and then writes it clear (`page.md`), and says so in the "
                      "action context",
                      "On `no` the action stands.",
                      "Where it refuses, the action stands",
                      "a `next.reload` that is not a commit's whole id or stands on any kind but "
                      "`work`",
                      "taking the commit and the action's `put_at` from the card",
                      "the commit asked of is the `HEAD` the session-start hook recorded when "
                      "this session started or resumed, and only where that was after the "
                      "action was put",
                      "The two writes are made ready by the check itself",
                      "The speaker sends `resolve.json` first and `clear.json` second, "
                      "`clear.json` only where nothing is put as `next` in the same round",
                      "the tool writes no `clear.json` while an office the action carried has "
                      "an item of the principal's unresolved (rule 7)"):
            self.assertIn(words, self.skill)

    def test_the_resume_is_run_by_a_tool_and_the_times_by_the_clock(self):
        for words in ("the mechanical steps run by `tools/resume.py`",
                      "It marks done only the steps whose whole is its own, `agents`, `board` "
                      "(only where `status` and `verify` both exit 0 and no restore's mark "
                      "stands; otherwise it is owed) and `smoke`, and the stamp marks "
                      "`predictions`, listed as marked only where the stamp says it marked it",
                      "the next step a hand-over named, as handed over and not run",
                      "The steps this part gives stay the procedure, and the tool only runs "
                      "them: where it stops, or a step's tool fails, the speaker does that step "
                      "by hand as given here.",
                      "The lines are never reckoned by hand: `tools/inhand.py timed --plan "
                      "$SCRATCH/speaker/ordo/rule.json`",
                      "No time is typed",
                      "more than sixty seconds after it",
                      "That is read, never reasoned by hand: `tools/card.py holds"):
            self.assertIn(words, self.skill)
        self.assertIn("--next-run <the next run> --bell <HH:MM>`, where `HH:MM` is the bell its "
                      "next run follows (a bell check) or precedes (a seal)",
                      flat(os.path.join(PARTS, "opening.md")))

    def test_the_store_once_question(self):
        """Item 42 as the judge mended it: the options, the act no command undoes, the
        place unwritten, any refusal checked again, a failed tool call no no, and the chat exception in rule 10."""
        opening = flat(os.path.join(PARTS, "opening.md"))
        for words in ('"None exists yet: make it here, on `<host>`, and import"', '"Do not make it"',
                      '"Finish it here, on `<host>`"', '"Leave it"',
                      "No command unmakes it; taking it back is done by hand from your terminal.",
                      "Finishing records it as this machine's store; it is empty.",
                      "Where `client_tests` is empty",
                      "Where the reply's `place.written` is false",
                      "On exit 4, whatever its words, the check is run again",
                      "A dismissed, denied or failed tool call is neither a yes nor a no",
                      "Only the principal's own declining",
                      "the action context says in a line that a question waits in the chat"):
            self.assertIn(words, opening)
        self.assertNotIn("a dismissed or denied tool call and silence are a no", opening)
        self.assertNotIn("no served root and no `PRINCIPAL_STORE_HOST`", opening)
        self.assertIn("in order.** The one exception is the question of **The store, once** (`opening.md`), "
                      "which is asked in the chat and answered there.", flat(os.path.join(PARTS, "round.md")))
        self.assertIn("in order (but the one question of **The store, once** (`opening.md`), which is asked in "
                      "the chat and answered there)", flat(SKILL))

    def test_the_first_import_at_the_same_yes(self):
        """Item 43, build7: the import fetch's commands; acts on `offered` only; the words never infer from the
        exit (B4.1, F14); nothing past the first import (F13); no count of the AI's rows said."""
        opening = flat(os.path.join(PARTS, "opening.md"))
        for words in ("The speaker acts on `offered` and nothing else",
                      # build7 B1 (a): nothing planned, added, claimed or launched but on `offered`
                      "on any other state nothing is planned, added, claimed or launched and `first-import` is "
                      "not run",
                      "\"The copy of your notebook into the store waits: this installation cannot yet check that "
                      "the copy is run by the speaking session. The store is still empty.\"",
                      # build7 F5: the stale removal first
                      "where `init-check`'s `fetch_left` is not 0, `bin/principal first-import --confirmed-in-chat "
                      "<host> --clean --scratch $SCRATCH` runs first, alone in its call, before anything else of "
                      "the import",
                      # build7 §4: the plan, the copy jobs, the import
                      "--plan $SCRATCH/coordinator/lists/<job id>/doc-<document id>.json --out "
                      "$SCRATCH/coordinator/import-plan --sitting <sitting>`",
                      "`tools/board.py add --jobs $SCRATCH/coordinator/import-plan/jobs.json`",
                      "--confirmed-in-chat <host> --jobs <job id>...`, every `copy` job of the plan, run with a Bash "
                      "timeout of 600000 ms",
                      "the AI's own record copied whole",
                      "\"N tabs of the notebook carry the name of another; nothing was copied\"",
                      "The session never reads those views, the graph, the export or the report; no tab's name or "
                      "word reaches it.",
                      "never retried with `principal write --retry`",
                      "that it runs under the yes that made the store",
                      # verify: the bash gate refuses `$` in a first-import command, so paths are written out
                      "the bash gate refuses a `first-import` command holding `$`, so `$SCRATCH` below stands for the "
                      "sitting's scratch path",
                      "The import comes before any prior is drawn.",
                      "\"the store is still empty\" only on `offered`",
                      "on `committed-unchecked`, never \"copied\"",
                      "the session's local records and the history of past rounds, your answers as the sitting "
                      "restated them. Not copied: the records `local.left` counts",
                      # build9: the page part is built; the wait stays only where no ArtifactData is held (N7)
                      "Where the speaker holds no `ArtifactData`, the page cannot be read: no capture, nothing is "
                      "planned, added or launched, `first-import` is not run, and the notebook waits with the page; "
                      "the words, once a sitting in the action context: \"The copy into the store waits: the page's "
                      "state and the open lines cannot be read for it in this session, and the one copy takes them "
                      "with the notebook. The store is still empty.\"",
                      # build9 §4: the speaker never reads the page's copy (R1: no cursor file)
                      "the speaker opens no file of `$SCRATCH/speaker/first-import-page`",
                      "with `out_dir` set to `$SCRATCH/speaker/first-import-page`; each next `query.cursor` is the "
                      "value of the tool's own text line `next_cursor: \"<value>\"`",
                      "the page whose address is the `page` key of `.principal/notebook.json`",
                      # build9 §0b: the probe, two linked ordo calls and one of lines (R9)
                      "The probe: `bin/principal first-import --confirmed-in-chat <host> --capture-open --scratch "
                      "$SCRATCH`, which opens the capture window; then a `list` of `ordo` with `query.limit` 1, the "
                      "same again with its `next_cursor`, and one `list` of `lines` with `query.limit` 1",
                      "and `page_left` where a window could not be removed",
                      # build9 §3b: the time left (N4), limit 1000 (N1), the capture check (R9)
                      "the speaker says the time left of the hour that began when the first `copy` job was done; "
                      "where under 20 minutes remain, it says so and stops there, before the window",
                      "a `list` of `ordo` with `query.limit` 1000, each next with its `next_cursor`, to the end",
                      # build9 judge R5: what the capture check cannot see, said once before the window
                      "Else, before the window, the speaker says, once: \"From now until the copy ends, leave the "
                      "page as it is: a change made on the page itself, or from another session, in these minutes "
                      "is not seen by the check, and the copy would hold the page as it stood when it was read.\" "
                      "Then `bin/principal first-import --confirmed-in-chat <host> --capture-open --scratch "
                      "$SCRATCH`",
                      "`bin/principal first-import --confirmed-in-chat <host> --capture-check`, which reads the "
                      "captures and removes nothing. No other tool call between the first `list` and step 6.",
                      # build12 judge: the harness's unknown keys, with the measured count; never an assurance (F1)
                      "K today is 1 (`__artifactDisplayTarget` on every list); another K: say it, go on, and "
                      "re-measure HOOK-SHAPE after the run.",
                      "\"The harness sent K input keys of its own with the page's reads that the plugin did not know; "
                      "they were noted and not refused; the plugin cannot tell what they did, so P and L are to be "
                      "read against the page.\"",
                      # build9: the exit-0 words carry the page's state and the open lines from `page`
                      "Copied with it: the page's state, P documents, and the open lines, L; the session's local "
                      "records",
                      "(P and L are the `ordo` and `lines` of the reply's `page`.)",
                      # build14: the reply's refusal names the rule it broke
                      "of a fetcher's reply: `reply-shape (<rule>)` with its rule, and its count where it gives one;",
                      # build9: the page's refusal words (R7, N9, N11)
                      "of the page: `page-not-captured (<why>)` with its why, `page-capture-shape`, "
                      "`page-not-whole`, `page-before-fetch`, `page-stale`, `page-written-after-capture`, never said "
                      "as \"your page was written\", `page-capture-other` with \"another session's capture of the "
                      "page is open: wait 15 minutes\", `page-moved`, `page-other`, `page-unnamed`)",
                      # build9: a refusal of any step is a stop (the session's decision)
                      "A refusal of any step, of the probe, the plan, the capture check or the import, is said and "
                      "the run stops there: no step is retried",
                      "with a made-up page of its own, published beforehand and named by the made-up project's "
                      "`.principal/notebook.json`",
                      "No grade, seal or answer is written and no sitting opened or closed between the plan and the "
                      "import",
                      "`grade-unread`", "its `redraw` is `some`",
                      "`history-unpaired`, `history-path`, `seal-moved`",
                      "no `import` through a pseudo-terminal, no `tools/store` called from Python",
                      "No helper runs `first-import`, and no session but the speaker's.",
                      # build7 judge R1, R5
                      "No `record`, `place` or `compare` job is claimed, and the speaker itself writes nothing to "
                      "the notebook, between step 4 and this.",
                      "where its `fetch_left` is not 0, `bin/principal first-import --confirmed-in-chat <host> "
                      "--clean --scratch $SCRATCH` runs at once, alone in its call",
                      "If the call is moved to the background, the speaker waits for its end; it never stops it and "
                      "never starts a second (a second is refused by the lock, exit 4, and removes nothing), and runs "
                      "`init-check` only after it ended.",
                      "the same command is run again at once; it stood before the lock and removed nothing."):
            self.assertIn(words, opening)
        for gone in ("where the key `ai_root` lists any tab, the command refuses", "under item 43",
                     "the import runs without them", "their copy waits on a further build",
                     "until the switch", "--work $SCRATCH/first-import", "The copy cannot run yet",
                     "$SCRATCH/first-import/graph.json", "M of the AI's own",
                     # build9: the page part's wait is struck (kept only as the no-ArtifactData case)
                     "Until their copy is built the first import waits", "`page_part` is `not-built`",
                     "cannot yet be read for it", "--confirmed-in-chat <host> --clean`",
                     "between step 3 and this", "`.cursor-", "\"Your page was written",
                     "they were noted, and changed nothing"):
            self.assertNotIn(gone, opening)
        # build9: one wait sentence only, said once (N7)
        self.assertEqual(opening.count("\"The copy into the store waits:"), 1)
        # the order of the steps: probe, plan, copy jobs, capture, capture check, import
        order = [opening.index(w) for w in (
            "--capture-open --scratch $SCRATCH`, which opens", "--plan $SCRATCH/coordinator/lists",
            "`tools/board.py add --jobs", "`query.limit` 1000", "--capture-check`", "--jobs <job id>...`")]
        self.assertEqual(order, sorted(order))

    def test_one_hand_over(self):
        for words in ("One entry is the hand-over, `tools/inhand.py handover`, shown first: "
                      "exactly one, rewritten whole at each batch point and whenever what it "
                      "says has changed before a turn ends, never added beside an older one",
                      "It holds what is not finished, the order of what comes next and what "
                      "not to do, and nothing the opening's progress",
                      "An entry written before the mark, with none, is an ordinary entry",
                      "The hand-over is rewritten whole, `tools/inhand.py handover`, and the "
                      "work in hand exported and sent if this round changed it"):
            self.assertIn(words, self.skill)

    def test_the_brief_is_the_project_s(self):
        for words in ("`principal/brief/<the project's name>` there, the name `tools/state.py` "
                      "gives the project by the notebook it names",
                      "so that a session in any checkout or worktree of the project finds the "
                      "brief another installed",
                      "the hooks read the one installed before under `principal/brief/<the "
                      "checkout's path>`, so that nothing installed there is lost"):
            self.assertIn(words, self.skill)
        self.assertNotIn("one directory to a checkout", self.skill)
        self.assertIn("a session that spans the reload that moved the brief does not see, "
                      "once, the helpers it launched before", self.skill)


class WhenToAskForABootstrapTest(unittest.TestCase):
    """Rule 1 of the line: where the speaker itself asks for a bootstrap.
    A rule about meaning is not guarded by matching its words, so this holds
    only what a test can: the rule stands where the parts table and the
    cross-references say, the references resolve, its text has no dash, and
    the manifest lists its files. Its meaning is held by the adversarial
    reader before the merge and by the speaker's reading (attenuation.md)."""

    HEADING = "**When the speaker asks for a bootstrap.**"

    @staticmethod
    def part(name):
        return flat(os.path.join(PARTS, name + ".md"))

    def rule(self):
        text = self.part("ai-line")
        line = text[text.index("## The line in the AI's graph"):]
        return line[line.index("1. **The order.**"):line.index("2. **Intention is carried")]

    def test_the_rule_stands_in_rule_1_of_the_line(self):
        self.assertEqual(self.part("ai-line").count(self.HEADING), 1)
        self.assertIn(self.HEADING, self.rule())

    def test_the_cross_references_resolve(self):
        core = flat(SKILL)
        for text in (self.part("round"), core):
            self.assertIn("the three cases of **The line in the AI's graph**, rule 1,", text)
        self.assertIn("rule 1 of the line", self.part("departures"))
        self.assertIn("rule 1 of the line", self.part("attenuation"))
        self.assertIn("**When the speaker asks for a bootstrap is held by reading.**",
                      self.part("attenuation"))
        # the bold names the rule cites stand where it says
        self.assertIn("**Written as the round goes.**", self.part("round"))
        self.assertIn("**The round** (`round.md`", core)
        self.assertIn("**Attenuation**", core)

    def test_the_part_is_read_when_a_build_is_first_owed(self):
        with open(os.path.join(PARTS, "ai-line.md"), encoding="utf-8") as fh:
            self.assertIn("when a build is first owed", fh.readline())
        row = [r for r in flat(SKILL).split("| `") if r.startswith("ai-line.md` |")]
        self.assertEqual(len(row), 1)
        self.assertIn("when a build is first owed", row[0])

    def test_no_dash_in_the_rule(self):
        for dash in ("\u2014", "\u2013"):
            self.assertNotIn(dash, self.rule())

    def test_the_manifest_lists_the_files(self):
        with open(os.path.join(ROOT, ".principal", "bootstrap.json"), encoding="utf-8") as fh:
            apps = json.load(fh)["applications"]
        entry = [a for a in apps if a["application"] == "the request for a bootstrap"]
        self.assertEqual(len(entry), 1)
        files = entry[0]["files"]
        for f in ("skills/office-hours/SKILL.md", "skills/office-hours/parts/ai-line.md",
                  "skills/office-hours/parts/round.md", "skills/office-hours/parts/attenuation.md",
                  "skills/office-hours/parts/departures.md", "tools/test_office_hours_skill.py"):
            self.assertIn(f, files)
        for f in files:
            self.assertTrue(os.path.exists(os.path.join(ROOT, f)), f)


if __name__ == "__main__":
    unittest.main()
