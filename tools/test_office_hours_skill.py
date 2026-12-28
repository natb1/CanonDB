"""The sitting as its commands run.

Every line the skill and the coordinator's and the checker's definitions
give is extracted from the files, its placeholders filled, and run by the
shell as written: the coordinator's and the checker's first through the
plugin's shell gate, as those kinds, and only on no opinion. They run
against an invented store (a batch applied all or nothing, each write
the board's file in an invented `$STATE`, which `tools/board.py` finds as
`tools/state.py where` does, an invented fetcher transcript found by the
fetcher's id, and views of the
fixture graph. A placeholder left unfilled fails the test. Then the
sentences that hold what no tool decides.

The head: the other parts are in test_office_opening.py, test_office_rounds.py
and test_office_lines.py, the shared bases in office_testkit.py.
"""

import json
import os
import re
import unittest

from office_testkit import (
    ROOT, SKILL, PARTS, PART_ORDER, COORDINATOR, T, LATER, flat, lines, line, Walk,
)


class SpeakerTest(Walk):
    def test_no_board_line_names_the_board_a_time_or_a_rev(self):
        for each in lines(SKILL, "board.py") + lines(COORDINATOR, "board.py"):
            for word in ("--now", "--out", "--if-rev", "speaker/board ", "coordinator/board"):
                self.assertNotIn(word, each)
        self.assertEqual(len(lines(COORDINATOR, "board.py")), 6)
        for each in lines(COORDINATOR, "views.py") + lines(COORDINATOR, "sha256sum") \
                + [l for l in lines(COORDINATOR, "board.py") if "--result" in l]:
            self.assertIn("$SCRATCH/coordinator/", each)

    def test_finding_11_an_empty_board_is_begun_before_status(self):
        text = flat(SKILL)
        self.assertLess(text.index(line(SKILL, "board.py", "init")),
                        text.index(line(SKILL, "board.py", "status")))

    def test_the_speaker_s_own_lines_from_begin_to_close(self):
        """init, status, verify; an earlier sitting's queued chain failed
        superseded; the probe claimed and done with its line doc; a turn
        held with wait and queued again with resume; a quiet claim released."""
        self.begin()
        self.assertEqual(self.speak("verify").returncode, 0)
        self.add([
            {"id": "s1-b2-2-seal", "sitting": "s1", "batch": "b2", "row": "2",
             "kind": "seal", "tier": "full", "inputs": {"question": "/q/questions/2.md"}},
            {"id": "s1-b2-2-grade", "sitting": "s1", "batch": "b2", "row": "2",
             "kind": "grade", "tier": "mid", "waits_on": ["s1-b2-2-seal"]},
            {"id": "s2-open-linedoc-probe", "sitting": "s2", "batch": "open",
             "row": "linedoc", "kind": "probe", "tier": "mid"},
            {"id": "s2-b1-1-turn", "sitting": "s2", "batch": "b1", "row": "1",
             "kind": "turn", "tier": "full", "inputs": {"question": "q7"}},
            {"id": "s2-b1-2-observe", "sitting": "s2", "batch": "b1", "row": "2",
             "kind": "observe", "tier": "mid", "inputs": {"subject": "doc:abc"}},
        ])
        for jid in ("s1-b2-2-grade", "s1-b2-2-seal"):
            self.speak("fail", jid)
            self.assertEqual(self.job(jid)["reason"], "superseded")
        self.speak("claim", "s2-open-linedoc-probe")
        result = os.path.join(self.scratch, "speaker", "probe.json")
        os.makedirs(os.path.dirname(result), exist_ok=True)
        with open(result, "w") as fh:
            json.dump({"line_doc": "0123abcd00004000800000000000beef"}, fh)
        self.speak("done", "s2-open-linedoc-probe", **{"<the result file>": result})
        self.assertEqual(self.job("s2-open-linedoc-probe")["result"]["line_doc"],
                         "0123abcd00004000800000000000beef")
        self.speak("wait", "s2-b1-1-turn")
        self.assertEqual(self.job("s2-b1-1-turn")["state"], "waiting")
        self.speak("resume", "s2-b1-1-turn")
        self.assertEqual(self.job("s2-b1-1-turn")["state"], "queued")
        self.speak("claim", "s2-b1-2-observe")
        # its claimant read as gone, an hour quiet
        data = self.board()
        data["jobs"]["s2-b1-2-observe"]["updated"] = "2020-01-01T00:00:00Z"
        with open(os.path.join(self.state, "board.json"), "w") as fh:
            json.dump(data, fh)
        self.speak("release", **{"--older-than N": "--older-than 60"})
        self.assertEqual(self.job("s2-b1-2-observe")["state"], "queued")
        status = self.speak("status")
        self.assertIn("blocked by a failed job: none", status.stdout)
        self.assertEqual(self.speak("verify").returncode, 0)

    def test_a_line_left_unfilled_fails(self):
        with self.assertRaises(AssertionError):
            self.fill(line(SKILL, "board.py", "claim"), {"<this sitting's id>": "s2"})
        with self.assertRaises(AssertionError):
            self.fill(line(SKILL, "board.py", "release"), {})

    def test_a_restore_is_reconciled_by_the_skill_s_line(self):
        self.begin()
        self.add([{"id": "s1-b1-1-fetch", "sitting": "s1", "batch": "b1", "row": "1",
                   "kind": "fetch", "tier": "small"}])
        from hypo import board as gate
        gate.mark_restored(self.state, T, LATER)
        done = self.sh(line(SKILL, "board.py", "claim"),
                       {"<id>": "s1-b1-1-fetch", "<this sitting's id>": "s2"}, code=1)
        self.assertIn("not reconciled", done.stdout)
        done = self.speak("reconcile")
        self.assertIn("superseded s1-b1-1-fetch", done.stdout)
        self.assertEqual(self.job("s1-b1-1-fetch")["reason"], "superseded")

    def test_an_old_artifact_export_is_imported_by_the_skill_s_line(self):
        export = os.path.join(self.scratch, "speaker", "board-export")
        os.makedirs(os.path.join(export, "meta"))
        os.makedirs(os.path.join(export, "jobs"))
        with open(os.path.join(export, "meta", "board.json"), "w") as fh:
            json.dump({"schema": 1, "cap_full": 2, "max_attempts": 3, "notebook": "doc:abc",
                       "claims": 0, "jobs": 0}, fh)
        with open(os.path.join(self.scratch, "speaker", "board-versions.json"), "w") as fh:
            json.dump({"meta/board": 4}, fh)
        self.speak("import")
        self.assertEqual(self.board()["meta"]["notebook"], "doc:abc")
        self.assertEqual(self.speak("verify").returncode, 0)


class PartsTest(unittest.TestCase):
    """The core a session keeps whole, and every part it names, each opening
    with when it is read."""

    def test_the_core_is_short_and_indexes_every_part(self):
        with open(SKILL, encoding="utf-8") as fh:
            core = fh.read()
        self.assertLessEqual(len(core.splitlines()), 250)
        # record.md is read before the core and is no part of its index
        self.assertEqual(sorted(f[:-3] for f in os.listdir(PARTS)
                                if f.endswith(".md") and f != "record.md"),
                         sorted(PART_ORDER))
        index = core[core.index("## The parts"):]
        self.assertEqual(re.findall(r"^\| `([\w-]+)\.md` \|", index, re.M), PART_ORDER)
        for name in PART_ORDER:
            with open(os.path.join(PARTS, name + ".md"), encoding="utf-8") as fh:
                self.assertTrue(fh.readline().startswith("Read this part "), name)


class HeadStandsAloneTest(unittest.TestCase):
    """The head carries, in short form, what a session must do after a
    compaction with no part read: the smoke check and a restore by another
    road."""

    def test_the_smoke_check_and_a_hand_restore_in_short_form(self):
        core = flat(SKILL)
        head = core[:core.index("## The parts")]
        for words in ("`tools/smoke.py status` is read at the opening and at every resume",
                      "`tools/smoke.py check --since",
                      "bars drafting a `lead` job until the principal has looked at it",
                      "`tools/smoke.py seen --by <this sitting>`",
                      "by any other road than `tools/persist.py restore`, "
                      "`tools/persist.py restored state`",
                      "where none is set, or while either stands outside it, "
                      "`tools/persist.py backup` copies them"):
            self.assertIn(words, head)


class SensitiveRuleTest(unittest.TestCase):
    """Ground rule 9 is held by reading: each place where it binds carries its
    own sentences, and the skill says no tool decides it."""

    def part(self, name):
        return flat(os.path.join(PARTS, name + ".md"))

    def skill(self, name):
        return flat(os.path.join(ROOT, "skills", name, "SKILL.md"))

    def has(self, text, *sentences):
        for words in sentences:
            self.assertIn(words, text)

    def test_the_ground_rule_in_full(self):
        rules = self.part("ground-rules")
        self.has(rules,
                 "9. **What the principal reports of the principal's own life is sensitive, and "
                 "goes nowhere a stranger can read.**",
                 "it notes there, in words, that the fact is sensitive; a form for a mark that "
                 "records carry is not yet defined.",
                 "the notebook, the page and its store, the line doc, the sitting's `$SCRATCH`, "
                 "the brief's directory under the config home (`tools/brief.py where`), "
                 "the destination `tools/persist.py backup` is configured with, which it "
                 "refuses unless it is private to the principal's account, "
                 "and a project's own private repository only where a standing rule already "
                 "places such a record there",
                 "Whether a private repository may hold more is the principal's to decide.",
                 "nor a message to another session, a document other than the notebook and the "
                 "line doc, or an artifact other than the page, unless that place is private.",
                 "carries this rule in substance",
                 "an example in it is invented and neutral",
                 "it stops and hands that back to the speaker, without judging whose the fact is.",
                 "is doing its work when it handles such a fact, and does not stop on it.",
                 "A helper that builds cannot know that a fact is the principal's",
                 "the speaker and the full tier's adversarial reviewer each read the pull "
                 "request's whole text",
                 "commit messages, branch, tag and file names, and diff",
                 "no search for strings stands in for it",
                 "no history is rewritten without the principal's word.",
                 "This rule binds a sitting and the publish steps of `/principal:bootstrap` and "
                 "`/principal:dictate`; a session outside those is not reached by it")
        # the hand-back is scoped to a helper whose work leaves (B1 of the second review)
        hand_back = rules.index("carries it no further: it stops and hands that back")
        self.assertIn("A helper whose work leaves for a repository or any published place, and "
                      "that finds in what it handles", rules[hand_back - 200:hand_back])
        # the line doc is among the private places (B2 of the second review)
        self.assertNotIn("recorded only in the notebook, the page and its store, and `$SCRATCH`",
                         rules)

    def test_the_core(self):
        with open(SKILL, encoding="utf-8") as fh:
            core = " ".join(fh.read().split())
        self.has(core, "**Ground rules** 1 to 9 in full",
                 "9. What the principal reports of the principal's own state",
                 "the notebook, the page and its store, the line doc, `$SCRATCH`, the brief's "
                 "directory, the backup's destination, and a private "
                 "repository only where a standing rule puts such a record",
                 "a helper of the notebook handles it as its work",
                 "Before a merge the speaker and the full tier's reviewer read the pull "
                 "request's whole text",
                 "The rule binds a sitting and the publish steps of bootstrap and dictate, and no "
                 "session outside those.")

    def test_the_round(self):
        self.has(self.part("round"),
                 "Each brief, the implementing helper's and the adversarial reviewer's, states "
                 "the mechanism wanted and never the occasion",
                 "carries ground rule 9 in substance",
                 "The reviewer reads the pull request for such a fact as well as for its faults.",
                 "comments, commit messages, branch, tag and file names, and diff, as a reader "
                 "looking for the principal, the reviewer having read it so too, and says in "
                 "the action context that it did and what it read (ground rule 9)")

    def test_the_brief_and_attenuation(self):
        self.has(self.part("brief"),
                 "(ground rule 9). The speaker composes such a brief from the rule",
                 "carries the rule itself in substance")
        self.has(self.part("attenuation"),
                 "**Sensitive information is held by reading.** No tool decides ground rule 9.",
                 "A helper that builds cannot know a fact is the principal's",
                 "It binds a sitting and the publish steps of bootstrap and dictate; a session "
                 "outside those is not reached by it.")

    def test_bootstrap_and_dictate(self):
        for name in ("bootstrap", "dictate"):
            self.has(self.skill(name),
                     "an example is invented and neutral",
                     "commit messages, branch, tag and file names, and diff, as a reader looking "
                     "for the principal, and says that it did and what it read",
                     "in for that reading.",
                     "reported to the principal at once, with what its removal would take, and "
                     "no history is rewritten without the principal's word.")
        self.has(self.skill("dictate"), "kept only in the private places ground rule 9 of "
                 "`/principal:office-hours` names (the notebook, the page and its store, the line doc, "
                 "the sitting's scratch, the brief's directory")
        self.assertNotIn("recorded only in the notebook", self.skill("dictate"))
        self.has(self.skill("bootstrap"), "Before a merge, its own or the author's",
                 "the full tier's adversarial reviewer is briefed with this rule, never the "
                 "occasion, and reads for it too")


class NoErrorStateTest(unittest.TestCase):
    """No graph is left in an error state: the user's notebook, by every
    skill that writes it, and the AI's own graph, by the placing of a clean
    answer. Each stated once where it governs, its short form in the core."""

    def has(self, text, *phrases):
        for phrase in phrases:
            self.assertIn(" ".join(phrase.split()), text)

    def test_the_core_keeps_the_short_form(self):
        with open(SKILL, encoding="utf-8") as fh:
            core = " ".join(fh.read().split())
        self.has(core, "**No graph is left in an error state** (`batch-point.md`, `ai-line.md`).",
                 "compared with the check before the write (`tools/check.py --since`)",
                 "`WAIT`, `OWED` and `NOTE` are no errors",
                 "never by the speaker's word")

    def test_the_batch_point_holds_the_user_s_notebook(self):
        part = flat(os.path.join(PARTS, "batch-point.md"))
        self.has(part, "**No graph is left in an error state: the user's notebook.**",
                 "No round, batch point, close or hand-over ends with the check showing an "
                 "ERROR that is not on the page as the next thing owed.",
                 "never by the speaker's word, so the rule is not met by silencing",
                 "--since $SCRATCH/speaker/check-before/<record job id>.json",
                 "A sitting does not close, nor hand over to another session, while an ERROR "
                 "of the notebook stands without saying so")

    def test_the_ai_line_holds_the_ai_s_graph(self):
        part = flat(os.path.join(PARTS, "ai-line.md"))
        self.has(part, "**No graph is left in an error state: the AI's own.**",
                 "with no question put to the principal for it",
                 "once the root has its answer of record, everything under it is held to no "
                 "errors")
        self.has(flat(os.path.join(PARTS, "attenuation.md")),
                 "no tool keeps it open while an ERROR it brought stands")

    def test_dictate_and_bootstrap_hold_it_too(self):
        dictate = flat(os.path.join(ROOT, "skills", "dictate", "SKILL.md"))
        self.has(dictate, "`tools/check.py $SCRATCH/graph.json --since $SCRATCH/check-before.json`",
                 "never by the run's word")
        boot = flat(os.path.join(ROOT, "skills", "bootstrap", "SKILL.md"))
        self.has(boot, "no graph is left in an error state", "(`tools/check.py --since`)",
                 "never by the run's word")

    def test_words_out_of_reach_are_read_by_the_speaker_in_the_open_way(self):
        part = flat(os.path.join(PARTS, "batch-point.md"))
        self.has(part, "**Words out of reach are read.**",
                 "No kind of the sitting carries this reading",
                 "So the speaker reads them in the open way",
                 "`tools/reach.py take <that file> --graph <the graph> --by <who read them>`")


if __name__ == "__main__":
    unittest.main()
