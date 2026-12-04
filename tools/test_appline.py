"""One application written in place: read off the page, checked, rebuilt."""

import hashlib
import json
import os
import unittest

from hypo import appline
from support import HERE, read_fixture, run

HERE = os.path.dirname(os.path.abspath(__file__))

LINE_RUNS = ("<text id='.2'><code>tools/x.py</code></text>"
             "<text id='.3'>, a tool · ◆ A thesis · </text>"
             "<text id='.4'><link href='https://example.com/x.py'>tools/x.py</link></text>"
             "<text id='.5'> · postulate (while the principal answers this question)</text>")
LINE_TEXT = ("tools/x.py, a tool · ◆ A thesis · tools/x.py · postulate "
             "(while the principal answers this question)")
LINE_MD = ("`tools/x.py`, a tool · ◆ A thesis · [tools/x.py](https://example.com/x.py)"
           " · postulate (while the principal answers this question)")


def h(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def view(line_h=None, head_h=None, hit=False):
    runs = LINE_RUNS
    if hit:
        runs = runs.replace("> · ◆ A thesis", "><hit n='1'> · ◆ </hit>A thesis")
    return ("<doc rev='3'><paragraph id='abc.0' h='%s' heading='3'>"
            "<text id='.1'>⚙ the tool</text></paragraph>"
            "<paragraph id='.9' h='%s'>%s</paragraph></doc>"
            % (head_h or h("⚙ the tool"), line_h or h(LINE_TEXT), runs))


class ReadTest(unittest.TestCase):
    def test_a_line_reads_back_and_rebuilds_as_the_page_holds_it(self):
        fields = appline.read_line(view(), "abc.9")
        self.assertEqual(fields["h"], h(LINE_TEXT))
        self.assertEqual(appline.line(fields), LINE_MD)
        self.assertEqual(fields["clause"], "while the principal answers this question")

    def test_a_search_hit_is_folded_back_into_its_run(self):
        self.assertEqual(appline.line(appline.read_line(view(hit=True), "abc.9")), LINE_MD)

    def test_a_read_that_is_not_the_page_is_refused(self):
        with self.assertRaises(appline.Refused):
            appline.read_line(view(line_h="00000000"), "abc.9")

    def test_a_mention_contributes_nothing_to_the_hash(self):
        import xml.etree.ElementTree as ET
        node = ET.fromstring("<paragraph><text>see </text><mention label='x'/></paragraph>")
        self.assertEqual(appline.digest(node), h("see "))


class PageTest(unittest.TestCase):
    """A real read of a tab, as the document printed it."""

    def setUp(self):
        self.view = read_fixture("view-wording.xml")

    def test_every_block_hashes_as_the_document_printed(self):
        """A dropdown's word is the enum's and not the block's letters: the
        question line and an answer's line hash without it."""
        ids = appline.blocks(self.view)
        self.assertTrue(ids)
        for bid in ids:
            appline.block(self.view, bid)

    def test_the_session_is_taken_from_whatever_prints_it_first(self):
        """Here a retired block's ``gone`` prints it, and every id after is
        short."""
        self.assertIn("mg8a8pjx8b4.1421", appline.blocks(self.view))
        fields = appline.read_line(self.view, "mg8a8pjx8b4.1421")
        self.assertEqual((fields["h"], fields["rev"]), ("3b254abd", 6))


class OpsTest(unittest.TestCase):
    def test_replace_is_guarded_by_the_hash_read(self):
        fields = appline.read_line(view(), "abc.9")
        fields["what"] = "`tools/x.py`, a better tool"
        op = appline.replace_op(fields)
        self.assertEqual(op["ifHash"], h(LINE_TEXT))
        self.assertEqual(op["ifRev"], 3)  # the read's, which the document asks for too
        self.assertEqual(op["target"]["ids"], ["abc.9"])
        self.assertTrue(op["with"]["from"]["content"].startswith("`tools/x.py`, a better tool · ◆"))

    def test_insert_writes_a_heading_and_its_line(self):
        fields = {"what": "w", "thesis": "T", "link": "not yet written", "standing": "postulate"}
        op = appline.insert_op("abc.9", "new", fields)
        self.assertEqual(op["source"]["from"]["content"], "### ⚙ new\n\nw · ◆ T · not yet written · postulate")

    def test_a_standing_outside_the_vocabulary_is_refused(self):
        with self.assertRaises(appline.Refused):
            appline.line({"what": "w", "thesis": "T", "link": "", "standing": "built"})

    def test_delete_takes_the_heading_and_the_line_each_guarded(self):
        ops = appline.delete_ops(view(), "abc.0", "abc.9")
        self.assertEqual([o["target"]["ids"][0] for o in ops], ["abc.0", "abc.9"])
        self.assertEqual(ops[0]["ifHash"], h("⚙ the tool"))
        self.assertEqual([o["ifRev"] for o in ops], [3, 3])

    def test_a_read_with_no_rev_is_refused(self):
        with self.assertRaises(appline.Refused):
            appline.read_line(view().replace(" rev='3'", ""), "abc.9")

    def test_delete_refuses_a_heading_that_is_not_an_application(self):
        bad = view().replace("⚙ the tool", "Thesis").replace(h("⚙ the tool"), h("Thesis"))
        with self.assertRaises(appline.Refused):
            appline.delete_ops(bad, "abc.0", "abc.9")


def tab_view(answerer="ai", state="held", title="A thesis"):
    """The least view an insert reads: the question line, one answer with
    its metadata line, and an application under it."""
    question = ("question: held · definitional%s · pressure 1 · backlog 1 · load 1"
                % (" · answerer: %s" % answerer if answerer else ""))
    heading = "◆ %s" % title
    assent = "assent: none · %s · provenance: thesis hinge" % state
    return ("<doc rev='3' sinceRev='0'>"
            "<paragraph id='abc.0' h='%s'><text id='.1'>%s</text></paragraph>"
            "<paragraph id='.2' h='%s' heading='3'><text id='.3'>%s</text></paragraph>"
            "<paragraph id='.4' h='%s'><text id='.5'>assent: none · </text>"
            "<dropdown id='.6' enum='e' index='0'>%s</dropdown>"
            "<text id='.7'> · provenance: </text>"
            "<text id='.8'><link href='#abc.9'>thesis hinge</link></text></paragraph>"
            "<paragraph id='.10' h='%s' heading='3'><text id='.11'>⚙ the tool</text></paragraph>"
            "<paragraph id='.12' h='%s'>%s</paragraph></doc>"
            % (h(question), question, h(heading), heading,
               h("assent: none ·  · provenance: thesis hinge"), state,
               h("⚙ the tool"), h(LINE_TEXT), LINE_RUNS))


class ClauseTest(unittest.TestCase):
    """The discharge clause an insert carries is the renderer's, read off the
    tab: who answers, and whether the answer has landed."""

    def test_the_clause_follows_the_answerer_and_the_state(self):
        for answerer, state, clause in (
                ("ai", "held", "until this answer lands and the artifact is diffed against it"),
                ("ai", "in thread", "until this answer lands and the artifact is diffed against it"),
                ("ai", "landed", "until the artifact is diffed against this answer"),
                ("principal", "held", "while the principal answers this question"),
                ("", "held", "")):
            with self.subTest(answerer=answerer, state=state):
                self.assertEqual(appline.clause_of(tab_view(answerer, state), "A thesis",
                                                   "postulate"), clause)

    def test_a_derived_application_has_no_clause(self):
        self.assertEqual(appline.clause_of(tab_view(), "A thesis", "derived"), "")

    def test_a_read_without_the_question_line_is_refused(self):
        """A search for the application lines shows neither the question line
        nor the answer's state: the insert takes the view."""
        with self.assertRaises(appline.Refused) as caught:
            appline.clause_of(view(), "A thesis", "postulate")
        self.assertIn("question line", str(caught.exception))

    def test_an_answer_the_tab_does_not_hold_is_refused(self):
        with self.assertRaises(appline.Refused) as caught:
            appline.clause_of(tab_view(), "Another thesis", "postulate")
        self.assertIn("Another thesis", str(caught.exception))

    def test_the_state_is_the_dropdown_s_word(self):
        """The state is an atom the hash leaves out and the word the read
        shows; the clause is read off the word."""
        self.assertEqual(appline.clause_of(tab_view(state="landed"), "A thesis", "postulate"),
                         "until the artifact is diffed against this answer")


class CliTest(unittest.TestCase):
    def test_insert_derives_the_clause_from_the_read(self):
        out = run("application.py", "insert", "-", "--after", "abc.12", "--name", "new",
                  "--what", "w", "--thesis", "A thesis", "--link", "not yet written",
                  "--standing", "postulate", stdin=tab_view())
        self.assertEqual(out.returncode, 0, out.stderr)
        content = json.loads(out.stdout)["ops"][0]["source"]["from"]["content"]
        self.assertTrue(content.endswith(
            "w · ◆ A thesis · not yet written · postulate "
            "(until this answer lands and the artifact is diffed against it)"), content)

    def test_insert_takes_no_clause_from_anyone(self):
        out = run("application.py", "insert", "-", "--after", "abc.12", "--name", "new",
                  "--what", "w", "--thesis", "A thesis", "--link", "x", "--standing",
                  "postulate", "--clause", "whenever", stdin=tab_view())
        self.assertEqual(out.returncode, 2)

    def test_insert_over_a_search_is_refused_and_says_why(self):
        out = run("application.py", "insert", "-", "--after", "abc.9", "--name", "new",
                  "--what", "w", "--thesis", "A thesis", "--link", "x", "--standing",
                  "postulate", stdin=view())
        self.assertEqual(out.returncode, 1)
        self.assertIn("REFUSED", out.stderr)
        self.assertIn("question line", out.stderr)

    def test_replace_prints_the_ops_of_one_update(self):
        out = run("application.py", "replace", "-", "--block", "abc.9", "--note", "n",
                  stdin=view())
        self.assertEqual(out.returncode, 0, out.stderr)
        ops = json.loads(out.stdout)["ops"]
        self.assertTrue(ops[0]["with"]["from"]["content"].endswith(" · n"))



class LineTest(unittest.TestCase):
    FIELDS = {"what": "a tool", "thesis": "A thesis", "link": "tools/x.py", "standing": "postulate"}

    def test_a_field_carrying_the_separator_is_refused(self):
        for field in ("what", "thesis", "link"):
            with self.subTest(field=field), self.assertRaises(appline.Refused):
                appline.line(dict(self.FIELDS, **{field: "a · b"}))

    def test_the_note_may_carry_the_separator(self):
        self.assertTrue(appline.line(dict(self.FIELDS, note="a · b")).endswith(" · a · b"))

    def test_a_clause_with_a_bracket_does_not_read_back(self):
        with self.assertRaises(appline.Refused):
            appline.line(dict(self.FIELDS, clause="a) b"))

    def test_a_note_breaking_a_line_is_refused(self):
        with self.assertRaises(appline.Refused):
            appline.line(dict(self.FIELDS, note="one\ntwo"))


def two_applications():
    return ("<doc rev='3'>"
            "<paragraph id='abc.0' h='%s' heading='3'><text id='.1'>⚙ one</text></paragraph>"
            "<paragraph id='.10' h='%s'>%s</paragraph>"
            "<paragraph id='.11' h='%s' heading='3'><text id='.12'>⚙ two</text></paragraph>"
            "<paragraph id='.13' h='%s'>%s</paragraph></doc>"
            % (h("⚙ one"), h(LINE_TEXT), LINE_RUNS, h("⚙ two"), h(LINE_TEXT), LINE_RUNS))


class DeleteTest(unittest.TestCase):
    def test_the_line_deleted_is_the_heading_s_own(self):
        self.assertEqual(len(appline.delete_ops(two_applications(), "abc.0", "abc.10")), 2)
        with self.assertRaises(appline.Refused):
            appline.delete_ops(two_applications(), "abc.0", "abc.13")

    def test_a_read_that_is_not_one_is_refused(self):
        with self.assertRaises(appline.Refused):
            appline.blocks("<doc rev='1'><paragraph id='a.1'>unclosed</doc>")
        with self.assertRaises(appline.Refused):
            appline.blocks(json.dumps({"data": {"rev": 1}}))



class ReadErrorTest(unittest.TestCase):
    def test_a_read_that_is_not_there_is_said_not_tracebacked(self):
        done = run("application.py", "replace", os.path.join(HERE, "nope.xml"), "--block", "a.1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("ERROR read", done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        done = run("application.py", "replace", "-", "--block", "a.1",
                   stdin="<doc rev='1'><paragraph id='a.1'>unclosed</doc>")
        self.assertEqual(done.returncode, 1)
        self.assertIn("REFUSED", done.stderr)


#: an application whose line was broken across blocks: the description in a
#: paragraph of its own, a list under it, and the rest of the line after
BROKEN_WHAT = "tools/y.py, a second tool"
BROKEN_END = "◆ A thesis · tools/y.py · postulate (while the principal answers this question)"


def broken_view(extra="", end_h=None):
    item = "the first thing it does"
    return ("<doc rev='7'>"
            "<paragraph id='abc.0' h='%s' heading='3'><text id='.1'>⚙ the second tool</text>"
            "</paragraph>"
            "<paragraph id='.2' h='%s'><text id='.3'>%s</text></paragraph>"
            "<list id='.4' h='0000aaaa' kind='bullet'><listItem id='.5' h='0000bbbb'>"
            "<paragraph id='.6' h='%s'><text id='.7'>%s</text></paragraph></listItem></list>"
            "%s"
            "<paragraph id='.8' h='%s'><text id='.9'>%s</text></paragraph>"
            "<paragraph id='.10' h='%s' heading='2'><text id='.11'>Works</text></paragraph>"
            "</doc>" % (h("⚙ the second tool"), h(BROKEN_WHAT), BROKEN_WHAT, h(item), item,
                        extra, end_h or h(BROKEN_END), BROKEN_END, h("Works")))


class MendTest(unittest.TestCase):
    """A line broken across blocks, made one line again where it stands."""

    def test_the_first_block_takes_the_whole_line_and_the_ending_goes(self):
        ops, whole = appline.mend_ops(broken_view(), "abc.0")
        self.assertEqual(whole, "%s · %s" % (BROKEN_WHAT, BROKEN_END))
        self.assertEqual([o["op"] for o in ops], ["replace", "delete"])
        self.assertEqual(ops[0]["target"]["ids"], ["abc.2"])
        self.assertEqual((ops[0]["ifHash"], ops[0]["ifRev"]), (h(BROKEN_WHAT), 7))
        self.assertEqual(ops[0]["with"]["from"]["content"], whole)
        self.assertEqual(ops[1]["target"]["ids"], ["abc.8"])
        self.assertEqual((ops[1]["ifHash"], ops[1]["ifRev"]), (h(BROKEN_END), 7))
        # the list stays under the line
        self.assertNotIn("abc.4", [o["target"]["ids"][0] for o in ops])

    def test_two_endings_make_no_one_line(self):
        extra = "<paragraph id='.20' h='%s'><text id='.21'>%s</text></paragraph>" % (
            h(BROKEN_END), BROKEN_END)
        with self.assertRaises(appline.Refused):
            appline.mend_ops(broken_view(extra), "abc.0")

    def test_a_paragraph_between_is_refused(self):
        extra = "<paragraph id='.20' h='%s'><text id='.21'>a stray</text></paragraph>" % h(
            "a stray")
        with self.assertRaises(appline.Refused):
            appline.mend_ops(broken_view(extra), "abc.0")

    def test_a_whole_line_is_not_mended(self):
        with self.assertRaises(appline.Refused):
            appline.mend_ops(view(), "abc.0")

    def test_an_ending_that_is_not_the_page_is_refused(self):
        with self.assertRaises(appline.Refused):
            appline.mend_ops(broken_view(end_h="00000000"), "abc.0")

    def test_a_note_after_the_ending_stays_and_does_not_defeat_the_mend(self):
        note = ("<blockquote id='.20' h='0000cccc'><paragraph id='.21' h='%s'><text id='.22'>"
                "pending: a later run says more</text></paragraph></blockquote>"
                % h("pending: a later run says more"))
        shape = broken_view().replace("<paragraph id='.10'", note + "<paragraph id='.10'")
        ops, whole = appline.mend_ops(shape, "abc.0")
        self.assertEqual([o["target"]["ids"][0] for o in ops], ["abc.2", "abc.8"])

    def test_a_block_that_is_no_note_after_the_ending_is_refused(self):
        stray = "<paragraph id='.20' h='%s'><text id='.21'>a stray</text></paragraph>" % h(
            "a stray")
        shape = broken_view().replace("<paragraph id='.10'", stray + "<paragraph id='.10'")
        with self.assertRaises(appline.Refused):
            appline.mend_ops(shape, "abc.0")

    def test_the_tool_prints_the_ops(self):
        done = run("application.py", "mend", "-", "--heading", "abc.0", stdin=broken_view())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(json.loads(done.stdout)["ops"]), 2)


if __name__ == "__main__":
    unittest.main()


class ChipsAloneTest(unittest.TestCase):
    """A paragraph of chips and no letters: the document hashes it its own
    way (8acbe133 for a Cited by line naming the root alone), and the read is
    guarded by the h it printed rather than refused."""

    CITED = ("<doc rev='5' sinceRev='0'>"
             "<paragraph id='abc.1' h='8acbe133'>"
             "<mention id='.2' ref='file/t' label='ti-esti'/></paragraph></doc>")

    def test_a_chips_alone_paragraph_is_read_by_the_h_printed(self):
        node = appline.block(self.CITED, "abc.1")
        self.assertEqual(node.get("h"), "8acbe133")
        self.assertEqual(appline.guarded_delete(self.CITED, ["abc.1"])[0]["ifHash"], "8acbe133")

    def test_a_paragraph_with_letters_is_still_checked(self):
        bad = self.CITED.replace("<mention", "<text id='.3'>see </text><mention")
        with self.assertRaises(appline.Refused):
            appline.block(bad, "abc.1")


def sectioned_view(applications=False):
    """A tab with a Thesis and a Hinge section and, as asked, an Applications
    section between them."""
    question = "question: held · definitional · answerer: ai · pressure 1 · backlog 1 · load 1"
    heading = "◆ A thesis"
    parts = ["<doc rev='3' sinceRev='0'>",
             "<paragraph id='abc.0' h='%s'><text id='.1'>%s</text></paragraph>" % (h(question), question),
             "<paragraph id='.2' h='%s' heading='2'><text id='.3'>Thesis</text></paragraph>" % h("Thesis"),
             "<paragraph id='.4' h='%s' heading='3'><text id='.5'>%s</text></paragraph>" % (h(heading), heading),
             "<paragraph id='.6' h='%s'><text id='.7'>assent: none · </text>"
             "<dropdown id='.8' enum='e' index='0'>held</dropdown>"
             "<text id='.9'> · provenance: thesis hinge</text></paragraph>"
             % h("assent: none ·  · provenance: thesis hinge"),
             "<paragraph id='.10' h='%s'><text id='.11'>The answer.</text></paragraph>" % h("The answer.")]
    if applications:
        parts += ["<paragraph id='.12' h='%s' heading='2'><text id='.13'>Applications</text></paragraph>"
                  % h("Applications"),
                  "<paragraph id='.14' h='%s' heading='3'><text id='.15'>⚙ the tool</text></paragraph>"
                  % h("⚙ the tool"),
                  "<paragraph id='.16' h='%s'>%s</paragraph>" % (h(LINE_TEXT), LINE_RUNS)]
    parts += ["<paragraph id='.20' h='%s' heading='2'><text id='.21'>Hinge</text></paragraph>" % h("Hinge"),
              "<paragraph id='.22' h='%s'><text id='.23'>Inherits the root's.</text></paragraph>"
              % h("Inherits the root's."),
              "</doc>"]
    return "".join(parts)


class SectionTest(unittest.TestCase):
    """An application inserted on a tab with no Applications section opens
    it, where the renderer puts it: ahead of Cited by and Hinge."""

    ARGS = ("--name", "new", "--what", "w", "--thesis", "A thesis",
            "--link", "not yet written", "--standing", "postulate")

    def insert(self, after, stdin):
        return run("application.py", "insert", "-", "--after", after, *self.ARGS, stdin=stdin)

    def test_the_section_is_opened_after_the_last_block_before_hinge(self):
        out = self.insert("abc.10", sectioned_view())
        self.assertEqual(out.returncode, 0, out.stderr)
        content = json.loads(out.stdout)["ops"][0]["source"]["from"]["content"]
        self.assertTrue(content.startswith("## Applications\n\n### ⚙ new\n\n"), content)

    def test_an_insert_past_hinge_is_refused(self):
        out = self.insert("abc.22", sectioned_view())
        self.assertEqual(out.returncode, 1)
        self.assertIn("no Applications section", out.stderr)

    def test_an_insert_inside_an_earlier_section_is_refused(self):
        out = self.insert("abc.4", sectioned_view())
        self.assertEqual(out.returncode, 1)
        self.assertIn("last block before", out.stderr)

    def test_a_tab_with_the_section_is_written_as_before(self):
        out = self.insert("abc.16", sectioned_view(applications=True))
        self.assertEqual(out.returncode, 0, out.stderr)
        content = json.loads(out.stdout)["ops"][0]["source"]["from"]["content"]
        self.assertTrue(content.startswith("### ⚙ new"), content)
