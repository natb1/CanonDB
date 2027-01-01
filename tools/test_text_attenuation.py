"""What the rules rest on, at the store: skills/office-hours/store/attenuation.md held to the code it speaks of.

Every head stands in one of three lists; every head of the old part is answered by one of them; each gate, module and
refusal word named is in the file that is said to hold it; and what the part says slips by is tried on a made-up store,
so that a sentence of distrust goes red once the code has come to hold it."""
from __future__ import annotations

import inspect
import os
import re
import unittest

import store_testkit as K
import test_text_store as S
from store import ask, core, hook, project, roles, seal_open

PATH = S.OH + "store/attenuation.md"
OLD = S.OH + "parts/attenuation.md"
HELD, READ, GONE, LACKS = ("Held by the store, or by a gate", "Held by reading alone",
                           "Gone with the notebook and the local files", "What the store cannot do yet")

#: each head of the old part, by its first words -> the list and the first words of the head that answers it
ANSWERED = {
    "The store's first import reads both graphs": (GONE, "The first import"),
    "The speaker is not a clean context": (READ, "The speaker is not a clean context"),
    "A clean reader reads the notebook from filtered views": (HELD, "A clean reader holds what the store packed"),
    "A sealed prediction is kept from the readers by tooling": (HELD, "A closed seal is not read"),
    "The shell and the files are bound for the helpers": (READ, "The shell and the files are bound for the helpers"),
    "The speaker's refs are not checked": (HELD, "The frozen notebook takes no write"),
    "The check after a record is scoped": (GONE, "The check scoped to the tabs written"),
    "A move in the notebook is held by reading": (READ, "No `thesis` op for structure"),
    "What the check throws is held by tool": (READ, "What a finding of the check means"),
    "The guards have a blind spot outside the project": (READ, "The guards have a blind spot outside the project"),
    "The fetch stands on a transcript no tool promises": (HELD, "The late reads of the notebook stand on a transcript"),
    "A tab's name in any script": (GONE, "The notebook's fetch and its views"),
    "A reply on disk is the coordinator's copy": (READ, "A reply on disk is the coordinator's copy"),
    "The board's gate reads spaces": (HELD, "The board takes one write at a time"),
    "The board is one machine's": (HELD, "The board takes one write at a time"),
    "The lease holds by its token": (HELD, "The lease holds by its token"),
    "`$STATE` is kept from the kinds": (HELD, "`$STATE` is kept from the kinds"),
    "A tool is run by the file itself": (HELD, "The helpers' shell and files are bound"),
    "Nothing reaches the principal but through the speaker": (READ, "Nothing reaches the user but through the speaker"),
    "The session's printed text is held by reading": (READ, "The session's printed text"),
    "Whether a job's kind fits its helper is read": (READ, "Whether a job's kind fits its helper"),
    "A sealed text lives for the sitting": (HELD, "A sealed text lives in the store"),
    "The count of open lines grows": (READ, "The open lines"),
    "In the open way this text alone": (HELD, "Who writes the user's side"),
    "A recorder's write may be refused": (READ, "A recorder's write may be refused by a permission check"),
    "The page shows what its documents hold": (READ, "The page was read as code"),
    "What holds a clean turn": (HELD, "A clean turn is clean"),
    "Whether a question leads is a reading": (READ, "Whether a question leads"),
    '"None chosen" is per directory': (HELD, "No answer is chosen"),
    "The sides of the notebook are held by node": (HELD, "The two sides are held by the row"),
    "The open lines are held by reading": (READ, "The open lines"),
    "The record of predictions is held by reading": (HELD, "The record of predictions"),
    "The card's check and the readings' rows": (READ, "The card and the readings of tradition"),
    "A hinge's standing is read off its words": (HELD, "What an answer presupposes"),
    "The comparer's reply is read for its signals": (HELD, "The speaker is not shown the AI's words"),
    "The line's rules are held by reading": (READ, "The rules of the AI's line"),
    "When the speaker asks for a bootstrap": (READ, "When a bootstrap is asked for"),
    "An idea from a draw is kept out of the line": (HELD, "The speaker is not shown the AI's words"),
    "The brief is loaded by the harness": (GONE, "The brief on disk"),
    "The check on a text leaving catches its forms": (HELD, "The check on a text leaving catches its forms"),
    "Sensitive information is held by reading": (READ, "Sensitive information"),
    "A copy on disk can be read": (READ, "A copy on disk can be read"),
    "The work in hand is as whole as its records": (READ, "The view and the work in hand"),
    "The opening's progress and the hand-over": (READ, "The opening's progress and the hand-over"),
    "Continuity is held in part by reading": (READ, "Continuity"),
    "A restore by another road": (READ, "`$STATE` and `$SCRATCH`"),
    "A served root is backed up": (READ, "`$STATE` and `$SCRATCH`"),
}

#: new at the store, and held by reading alone: the head, and a sentence of it
NEW = {
    "The order of a seal": "The store holds each step and not their order.",
    "The recorder first": "Nothing ties the sitting's own row to the recorder's write",
    "The page's bodies": "The hook counts a document as delivered by its name, not by its words.",
    "No `thesis` op for structure": "A move is edges and terms alone",
    "The opening line": "At `files` with no store here",
    "Reads of the frozen notebook": "No gate refuses the speaking session a read",
    "The payload form of three helpers": "It is a hook: where it does not run, their shell is an open one",
}

#: a word the part relays -> the file that says it
WORDS = {
    "a recorder writes it: give the ops to a record job": "tools/store/roles.py",
    "retired-kind": "hooks/launch-gate.py",
    "is not open": "tools/store/seal_open.py",
    "is open already": "tools/store/seal_open.py",
    "given-up": "tools/store/seal_open.py",
    "predictions-unread": "tools/store/seal_own.py",
    "sealed": "tools/store/seal_own.py",
    "CLEAN-FAIL": "tools/store/roles.py",
    "STALE": "tools/store/roles.py",
    "the redraft is spent": "tools/store/ask.py",
    "not-of-record": "tools/store/draws.py",
    "no-hinge": "tools/store/draws.py",
    "report-shape": "tools/store/core.py",
    "ai-recorder-op": "tools/store/core.py",
    "packet-leak": "tools/store/upacket.py",
    "revs-no-transcript": "tools/store/frozen.py",
    "revs-missing": "tools/store/frozen.py",
    "revs-old": "tools/store/frozen.py",
    "VIEW WAITS": "tools/store/hook_view.py",
    "VIEW NOT LOADED": "tools/store/hook_view.py",
}


def flat(text):
    return re.sub(r"\s+", " ", text)


def lists(text) -> dict:
    """{section: [(head, the whole entry, flat)]}"""
    out = {}
    for part in re.split(r"(?m)^## ", text)[1:]:
        name, _, body = part.partition("\n")
        out[name.strip()] = [(flat(m[1]).rstrip("."), flat(e)) for e in re.split(r"(?m)^(?=- )", body)
                             for m in [re.match(r"- \*\*(.+?)\*\*", e, re.S)] if m]
    return out


class TheText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = S._read(S.ROOT, PATH)
        cls.flat, cls.lists = flat(cls.raw), lists(cls.raw)

    def entry(self, section, head):
        got = [e for h, e in self.lists[section] if h.startswith(head)]
        self.assertEqual(len(got), 1, (section, head))
        return got[0]

    def test_every_head_is_of_one_of_the_three_lists(self):
        self.assertEqual(re.findall(r"(?m)^## (.*)$", self.raw), [HELD, READ, GONE, LACKS])
        entries = re.findall(r"(?m)^- \*\*", self.raw)
        self.assertEqual(sum(map(len, self.lists.values())), len(entries))
        self.assertEqual(self.lists[LACKS], [])
        heads = [h for s in (HELD, READ, GONE) for h, _ in self.lists[s]]
        self.assertEqual(len(heads), len(set(heads)))
        for h, e in (x for s in (HELD, READ, GONE) for x in self.lists[s]):
            self.assertGreater(len(e), len(h) + 40, h)                  # a head alone says nothing

    def test_every_old_head_is_answered(self):
        old = [flat(h) for h in re.findall(r"(?ms)^- \*\*(.+?)\*\*", S._read(S.ROOT, OLD))]
        for h in old:
            self.assertEqual(len([k for k in ANSWERED if h.startswith(k)]), 1, h)
        self.assertEqual(len(old), len(ANSWERED))
        for section, head in ANSWERED.values():
            self.entry(section, head)

    def test_what_is_new_and_held_by_reading(self):
        for head, words in NEW.items():
            self.assertIn(words, self.entry(READ, head))

    def test_a_named_file_is_there_and_says_the_word(self):
        for path in set(re.findall(r"`((?:hooks|tools(?:/\w+)?)/[\w-]+\.py)`", self.raw)):
            self.assertTrue(os.path.isfile(os.path.join(S.ROOT, path)), path)
        for word, path in WORDS.items():
            self.assertIn("`%s`" % word, self.flat)
            self.assertIn(word, flat(re.sub(r'"\s*\n\s*f?"', "", S._read(S.ROOT, path))), path)

    def test_a_gate_named_is_a_hook_that_fires(self):
        hooks = S._read(S.ROOT, "hooks/hooks.json")
        for gate in re.findall(r"`hooks/([\w-]+\.py)`", self.raw):
            self.assertIn("hooks/" + gate, hooks)

    def test_what_is_untested_and_left(self):
        for words in ("is what a live session has shown for one version of the harness, 2.1.335; nothing promises it, "
                      "and it may change with the harness",
                      "The harness names a helper in the Agent call's result by its id (`agentId: <id>`), not by a path.",
                      "finds each helper's transcript the same way, and fails where one is not found",
                      "The guards have a blind spot outside the project",
                      "A reply on disk is the coordinator's copy",
                      "The shell and the files are bound for the helpers, not for the speaker",
                      "This is untested.", "Never work around a refusal.",
                      "every packet is cut at that mark, and a comparer or a reviewer reads the note uncut. What slips by: "
                      "sealed words copied without the mark, and sealed words in a later field of the same note, reach a "
                      "clean reader.",
                      "words of the AI's copied into the user's with no id beside them; and an ask that was never marked as "
                      "one",
                      "may place a kept answer, set aside one so placed and leave a report, `ai-recorder-op` for anything "
                      "else; a `comparer` and a `reviewer`, which read both sides, write nothing there.",
                      "On a tradition's node the `recorder` may add a note and nothing else.",
                      "that this backup takes in the folder of the store's copies, and that a copy can be brought back from "
                      "it, is the user's word. No close is told that its own copy went."):
            self.assertIn(words, self.flat)

    def test_the_lacks(self):
        lacks = flat(self.raw[self.raw.index("## " + LACKS):])
        for words in ("No command prints the sha of a thesis", "The frontier of the AI's record is not carried",
                      "the share codes differ", "Two nodes cannot be merged, nor one parted in two", "it is given a count"):
            self.assertIn(words, lacks)

    def test_which_answer_is_of_record_once_one_was_set_aside(self):
        """As `place` takes them (test_store_draws DrawnAgain): "whatever is drawn after" was so only until F6."""
        for words in ("no later draw changes it while it stands", "`not-of-record` refuses the placing of another",
                      "Only where it was set aside is a later draw placed",
                      "after `drawn-again` the newest one alone, or `draw-anew` where none is later"):
            self.assertIn(words, self.flat)
        self.assertNotIn("whatever is drawn after", self.flat)

    def test_the_user_is_named_the_user(self):
        said = self.flat.replace('finds "the human"', "")                # the words the gate looks for
        self.assertEqual(re.findall(r"(?i)\bthe (?:human|principal)\b|\b(?:he|she|his|her|him)\b", said), [])


class WhatSlipsBy(unittest.TestCase):
    """The sentences of distrust, tried: each is true of the code as it stands."""

    def setUp(self):
        self.h = K.home(self)
        self.ids = K.seed(self.h)
        self.sit = K.actor("sitting")

    def write(self, kind, *ops):
        return core.write(list(ops), K.actor(kind), home=self.h)

    def file(self, name, words):
        path = os.path.join(os.path.dirname(self.h), name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(words)
        return path

    def seq(self, node):
        conn = core.open_store(self.h, "ro")
        try:
            return conn.execute("SELECT seq FROM node WHERE id=?", (node,)).fetchone()[0]
        finally:
            conn.close()

    def thesis(self, node):
        return {"op": "thesis", "node": node, "ord": 0, "if_seq": self.seq(node), "fields": {"text": "retyped, made up"}}

    def seal(self, packet="view", stub=None):
        return ask.seal_turn(self.sit, "reader", "May the made-up gate stand open?", packet=packet,
                             runner=stub or K.Stub(), home=self.h)["seal"]

    def test_the_sitting_has_no_right_and_a_recorder_may_retype(self):
        with self.assertRaisesRegex(roles.Refused, "a recorder writes it: give the ops to a record job"):
            self.write("sitting", self.thesis("alpha"))
        self.assertTrue(self.write("recorder", self.thesis("alpha"))["ok"])

    def test_the_ai_s_recorder_is_held_to_its_job_and_the_readers_of_both_sides_to_the_user_s(self):
        for node in ("alpha", "ai-one"):
            with self.assertRaisesRegex(roles.Refused, "^ai-recorder-op"):
                self.write("ai-recorder", self.thesis(node))
        for kind in ("comparer", "reviewer"):
            with self.subTest(kind), self.assertRaisesRegex(roles.Refused, "may not write ai"):
                self.write(kind, self.thesis("ai-one"))

    def test_the_recorder_adds_a_note_to_a_tradition_and_nothing_else(self):
        self.write("recorder", {"op": "item", "node": "trad", "kind": "note", "if_seq": self.seq("trad"),
                                "fields": {"body": {"section": "thesis", "body": "pending: made up"}}})
        with self.assertRaisesRegex(roles.Refused, "may not write tradition"):
            self.write("recorder", self.thesis("trad"))

    def test_a_note_reaches_a_reader_on_the_whole_packet_alone_and_cut_at_the_mark(self):
        mark = " · sealed prediction (Claude's, not the user's position): "
        for body in ({"section": "answer", "body": "lesson: made up" + mark + "the gate stands open"},
                     {"section": "answer", "body": "a copy with no mark: the gate stood ajar"},
                     {"section": "answer", "body": "one more" + mark + "x", "more": "the gate stood shut"}):
            self.write("recorder", {"op": "item", "node": "alpha", "kind": "note", "if_seq": self.seq("alpha"),
                                    "fields": {"body": body}})
        for packet, there in (("view", False), ("walk", False), ("whole", True)):
            stub = K.Stub()
            ask.seal_turn(self.sit, "reader", "May the made-up gate stand open?", packet=packet,
                          anchor="alpha" if packet == "walk" else None, runner=stub, home=self.h)
            got = stub.prompts[0][1]
            with self.subTest(packet):
                self.assertNotIn("the gate stands open", got)
                for words in ("lesson: made up", "the gate stood ajar", "the gate stood shut"):  # the last two slip by
                    self.assertEqual(words in got, there, words)

    def test_a_seal_is_opened_once_and_its_order_is_not_seen(self):
        answer = self.file("answer.txt", "Made up: yes.")               # heard before the seal is made
        seal = self.seal()
        with self.assertRaisesRegex(roles.Refused, "is not open"):
            seal_open.opened_seal(self.sit, seal, home=self.h)
        self.assertTrue(seal_open.open_seal(self.sit, seal, answer, home=self.h)["ok"])     # and no case names it
        with self.assertRaisesRegex(roles.Refused, "is open already"):
            seal_open.open_seal(self.sit, seal, answer, home=self.h)

    def test_the_page_is_acknowledged_by_name(self):
        core.attempt("project", K.IMPORTER, b"{}", lambda t: t.put(
            "projection", {"name": "ordo/current"}, {"at": "2030-01-02T03:04:05Z"}), home=self.h)
        call = {"tool_name": "ArtifactData", "tool_response": {"ok": True}, "tool_input": {
            "action": "set", "collection": "ordo", "doc_id": "current", "data": {"typed": "by hand"}}}
        self.assertEqual(hook._ack(call, self.h), [])
        conn = core.open_store(self.h, "ro")
        self.addCleanup(conn.close)
        self.assertTrue(conn.execute("SELECT acked_at FROM projection WHERE name='ordo/current'").fetchone()[0])

    def test_who_may_open_a_page_rests_on_the_user_s_word(self):
        """As page.md says it: no session tries it. `explore` refuses without the word, `ordo` does not ask."""
        said = flat(S._read(S.ROOT, PATH))
        self.assertIn("Who may open a page is shown by nothing a session reads or writes, so nothing is tried on it", said)
        self.assertNotIn("is looked at in each sitting", said)
        self.assertIn("nothing is read, set or deleted on it as a test", flat(S._read(S.ROOT, S.OH + "store/page.md")))
        held = os.path.join(self.h, "address")
        with open(held, "w", encoding="utf-8") as fh:
            fh.write("https://page.invalid/artifact/EXPLORE")
        with self.assertRaisesRegex(roles.Refused, "access-no-word"):
            project.require_owner_alone(held, home=self.h)
        self.assertIn("`principal project ordo` does not ask for it", said)
        self.assertNotIn("require_owner_alone", inspect.getsource(project.project_ordo))
        self.assertIn("require_owner_alone", inspect.getsource(project.project_explore))

    def test_a_line_closed_by_a_row_is_asked_for_no_sentence(self):
        conn = core.open_store(self.h, "ro")
        seq = conn.execute("SELECT seq FROM line WHERE id='L1'").fetchone()[0]
        conn.close()
        self.assertTrue(self.write("sitting", {"op": "row", "table": "line", "key": {"id": "L1"}, "if_seq": seq,
                                               "fields": {"state": "closed"}})["ok"])

    def test_the_sitting_reads_no_word_of_the_ai_s(self):
        self.assertFalse(roles.may_read(self.sit, "ai"))
        with self.assertRaises(roles.Refused):
            roles.require_command(self.sit, "drawn")


if __name__ == "__main__":
    unittest.main()
