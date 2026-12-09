"""A view read spells as the export did, so the reader takes it unchanged."""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hypo import apply, appline, page, read  # noqa: E402
from support import load, read_fixture, run

FIXTURES = os.path.join(HERE, "fixtures")


class SpellingTest(unittest.TestCase):
    def test_a_real_tab_spells_as_its_export_did(self):
        self.assertEqual(page.markdown(read_fixture("view-wording.xml")), read_fixture("view-wording.md"))

    def test_the_tool_result_is_taken_as_well_as_its_xml(self):
        xml = read_fixture("view-wording.xml")
        wrapped = json.dumps({"verdict": "allow", "rev": 6, "data": {"rev": 6, "xml": xml}})
        self.assertEqual(page.markdown(wrapped), page.markdown(xml))
        self.assertEqual(page.markdown(json.loads(wrapped)), page.markdown(xml))

    def test_the_reader_parses_what_it_spells(self):
        tab = read.parse_tab(page.markdown(read_fixture("view-wording.xml")))
        self.assertEqual(tab["id"], "wording")
        self.assertEqual(tab["theses"][0]["applications"][0]["link"],
                         "[skills/dictate/SKILL.md](https://github.com/natb1/CanonDB/blob/main/skills/dictate/SKILL.md)")

    def test_a_mark_the_page_holds_as_a_character_is_spelled_behind_a_backslash(self):
        """The exporter escaped a literal star or bracket and the reader keeps
        the escape; spelled bare, the next render wrote a mark. Inside code
        nothing is a mark, so a code run is spelled as it stands."""
        xml = ("<doc><paragraph id='s.1'><text id='.2'>a * b, [c] and </text>"
               "<text id='.3'><code>x*y</code></text><text id='.4'> with \\ in it</text>"
               "</paragraph></doc>")
        self.assertEqual(page.markdown(xml), "a \\* b, \\[c\\] and `x*y` with \\\\ in it\n")
        self.assertEqual(read.parse_tab("⌂ root\n\n# q\n\n*%s*\n" % page.markdown(xml).strip())["question"],
                         "a \\* b, \\[c\\] and `x*y` with \\\\ in it")

    def test_a_split_link_is_one_link(self):
        xml = ("<doc><paragraph id='s.1'><text id='.2'><link href='u'>a/</link></text>"
               "<text id='.3'><link href='u'>b.md</link></text><text id='.4'> · x</text></paragraph></doc>")
        self.assertEqual(page.markdown(xml), "[a/b.md](u) · x\n")

    def test_nested_marks_spell_as_the_export_did(self):
        xml = ("<doc><paragraph id='s.1'><text id='.2'><italic><bold>Be predictable.</bold></italic></text>"
               "<text id='.3'><italic> Keep the same conventions.</italic></text></paragraph></doc>")
        self.assertEqual(page.markdown(xml), "***Be predictable.** Keep the same conventions.*\n")

    def test_table_note_list_and_headings(self):
        xml = ("<doc node='n' rev='3'><gone id='s.0' rev='1'/>"
               "<paragraph id='s.1' heading='2'><text id='.2'>Cited by</text></paragraph>"
               "<table id='.3'><row id='.4'><cell id='.5' header='true'><paragraph id='.6'><text id='.7'>question</text></paragraph></cell>"
               "<cell id='.8' header='true'><paragraph id='.9'><text id='.10'>waits on</text></paragraph></cell></row>"
               "<row id='.11'><cell id='.12'><paragraph id='.13'><mention id='.14' ref='file/x' label='canon'/></paragraph></cell>"
               "<cell id='.15'><paragraph id='.16'><text id='.17'><link href='#s.99'>Put it</link></text><text id='.18'>, </text>"
               "<text id='.19'><link href='#s.98'>Write it</link></text></paragraph></cell></row></table>"
               "<blockquote id='.20'><paragraph id='.21'><text id='.22'>Consider </text><text id='.23'><code>x</code></text>"
               "<text id='.24'> too.</text></paragraph></blockquote>"
               "<paragraph id='.25'><text id='.26'><bold>Support</bold></text></paragraph>"
               "<list id='.27' kind='bullet'><listItem id='.28'><paragraph id='.29'><text id='.30'>Polus concedes. </text>"
               "<mention id='.31' ref='file/p' label='Plato'/></paragraph></listItem></list>"
               "<paragraph id='.32'><text id='.33'>state: </text><dropdown id='.34' enum='e' index='1'>in thread</dropdown></paragraph>"
               "</doc>")
        self.assertEqual(page.markdown(xml), "\n\n".join([
            "## Cited by",
            "| question | waits on |\n| --- | --- |\n| canon | [Put it](#s.99), [Write it](#s.98) |",
            "> Consider `x` too.",
            "**Support**",
            "- Polus concedes. Plato",
            "state: in thread",
        ]) + "\n")

    def test_blocks_carry_their_ids_in_full(self):
        ids = [bid for bid, _ in page.blocks(read_fixture("view-wording.xml"))]
        self.assertEqual(ids[0], "mg8a8pjx8b4.9")
        self.assertIn("mg8a8pjx8b4.1421", ids)
        self.assertNotIn("mg8a8pjx8b4.0", ids)  # gone

    def test_the_session_carries_over_a_run_s_id_inside_a_block(self):
        """A read prints the full id on whatever carries one first, a run of
        text inside a block included: the block after it is short under that
        run's session, and is named so here as ``appline.blocks`` names it."""
        xml = ("<doc rev='1' sinceRev='0'><paragraph id='abc.1'><text id='.2'>one </text>"
               "<text id='xyz.3'>two</text></paragraph>"
               "<paragraph id='.4'><text id='.5'>three</text></paragraph></doc>")
        self.assertEqual([bid for bid, _ in page.blocks(xml)], ["abc.1", "xyz.4"])
        self.assertEqual(sorted(appline.blocks(xml)), ["abc.1", "xyz.4"])

    def test_the_cli_writes_one_md_per_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "wording.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump({"data": {"xml": read_fixture("view-wording.xml")}}, fh)
            bad = os.path.join(tmp, "broken.xml")
            with open(bad, "w") as fh:
                fh.write("<doc><paragraph>")
            out = os.path.join(tmp, "tabs")
            proc = run("page.py", src, "-o", out)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with open(os.path.join(out, "wording.md"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), read_fixture("view-wording.md"))
            proc = run("page.py", bad, "-o", out)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("ERROR", proc.stderr)

    def test_the_cli_writes_the_outline_beside_the_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "wording.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump({"data": {"xml": read_fixture("view-wording.xml")}}, fh)
            out, shapes = os.path.join(tmp, "tabs"), os.path.join(tmp, "outlines")
            proc = run("page.py", src, "-o", out, "--outlines", shapes)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with open(os.path.join(shapes, "wording.xml"), encoding="utf-8") as fh:
                shape = fh.read()
            self.assertEqual(shape, page.outline(read_fixture("view-wording.xml")))
            self.assertEqual(apply.outline_rev(shape), 6)
            self.assertTrue(os.path.exists(os.path.join(out, "wording.md")))


class OutlineTest(unittest.TestCase):
    # the prefix stands on the retired block alone, as the read prints it
    VIEW = ("<doc node='n' rev='3' sinceRev='0'>"
            "<gone id='mq2x81a0kfd.0' rev='2' was='a &gt; b'/>"
            "<paragraph id='.1' h='aa' heading='1'><text id='.2'>canon</text></paragraph>"
            "<paragraph id='.3' h='bb'><text id='.4'>words <?claude block k?></text></paragraph>"
            "</doc>")

    def test_the_retired_block_goes_and_the_ids_after_it_stay_whole(self):
        shape = page.outline(self.VIEW)
        self.assertNotIn("<gone", shape)
        self.assertIn("id='mq2x81a0kfd.1'", shape)
        self.assertIn("id='mq2x81a0kfd.4'", shape)
        self.assertIn("<?claude block k?>", shape)
        self.assertIn("rev='3'", shape)

    def test_the_writer_takes_it_as_the_whole_tab(self):
        blocks = apply.parse_outline(page.outline(self.VIEW))
        self.assertEqual([b.id for b in blocks], ["mq2x81a0kfd.1", "mq2x81a0kfd.3"])
        ops = apply.body_ops(load("valid"), "canon", blocks, 3)
        self.assertEqual(ops[0]["target"]["ids"], ["mq2x81a0kfd.1", "mq2x81a0kfd.3"])

    def test_the_read_as_printed_is_refused_for_its_retired_block(self):
        with self.assertRaises(apply.Unresolved):
            apply.body_ops(load("valid"), "canon", apply.parse_outline(self.VIEW), 3)

    def test_a_partial_view_gives_no_outline(self):
        with self.assertRaises(ValueError):
            page.outline("<doc rev='9' sinceRev='4'><paragraph id='a.1'><text>x</text>"
                         "</paragraph><gap blocks='7'/></doc>")

    def test_the_tool_result_is_taken(self):
        self.assertEqual(page.outline({"data": {"xml": self.VIEW}}), page.outline(self.VIEW))


class AnchorsTest(unittest.TestCase):
    """What the export lost and a link's check needs: the blocks' ids, and
    each link to a place in the document with its block, target and words."""

    VIEW = ("<doc node='n' rev='3' sinceRev='0'>"
            "<gone id='mq2x81a0kfd.0' rev='2'/>"
            "<paragraph id='.1' h='aa' heading='1'><text id='.2'>canon</text></paragraph>"
            "<paragraph id='.3' h='bb'><text id='.4'>see <link href='#mq2x81a0kfd.1'>the "
            "</link></text><text id='.5'><link href='#mq2x81a0kfd.1'>top</link> and "
            "<link href='https://claude.ai/artifact/x#tab-02.s.7'>there</link> and "
            "<link href='https://example.org/page'>out</link></text></paragraph>"
            "<list id='.6' kind='bullet'><listItem id='.7'><paragraph id='.8' h='cc'>"
            "<text id='.9'><link href='#gone.1'>item</link></text></paragraph></listItem>"
            "</list></doc>")

    def test_the_blocks_and_the_links_in_the_document(self):
        got = page.anchors(self.VIEW)
        self.assertNotIn("mq2x81a0kfd.0", got["blocks"])
        for bid in ("mq2x81a0kfd.1", "mq2x81a0kfd.3", "mq2x81a0kfd.6", "mq2x81a0kfd.8"):
            self.assertIn(bid, got["blocks"])
        self.assertEqual(got["links"], [
            {"block": "mq2x81a0kfd.3", "href": "#mq2x81a0kfd.1", "words": "the top"},
            {"block": "mq2x81a0kfd.3", "href": "https://claude.ai/artifact/x#tab-02.s.7",
             "words": "there"},
            {"block": "mq2x81a0kfd.8", "href": "#gone.1", "words": "item"}])

    def test_the_cli_writes_them_beside_the_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "canon.xml")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(self.VIEW)
            out = os.path.join(tmp, "tabs")
            proc = run("page.py", src, "-o", out)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with open(os.path.join(out, "canon.links.json"), encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), page.anchors(self.VIEW))


class WalkTest(unittest.TestCase):
    def test_the_letters_of_an_element_the_walker_does_not_know_are_kept(self):
        import xml.etree.ElementTree as ET
        node = ET.fromstring("<paragraph><text>due </text><date value='2026-10-06'>6 Oct 2026"
                             "</date><text> sharp</text></paragraph>")
        self.assertEqual(page.inline(node), "due 6 Oct 2026 sharp")

    def test_a_partial_view_spells_no_tab(self):
        with self.assertRaises(ValueError):
            page.markdown("<doc rev='9' sinceRev='4'><paragraph id='a.1'><text>x</text>"
                          "</paragraph><gap blocks='7'/></doc>")

    def test_a_block_the_grammar_does_not_hold_is_said(self):
        with self.assertRaises(ValueError):
            page.markdown("<doc rev='1' sinceRev='0'><paragraph id='a.1'><text>x</text>"
                          "</paragraph><codeBlock id='.2'>print(1)</codeBlock></doc>")

    HELD = ("<doc rev='1' sinceRev='0' node='n'><paragraph id='a.1' heading='1'><text>"
            "q-one</text></paragraph><codeBlock id='.2' h='0' language='text'>"
            "<text id='.3'><![CDATA[Why?]]></text></codeBlock>%s</doc>")

    def test_a_code_block_is_spelled_word_for_word_on_a_held_tab_alone(self):
        """On a tab whose question is a held text, a code block of one is
        spelled as it stands under a fence longer than any run of backticks
        in it, its CDATA sections joined; on any other tab, and in any other
        language, a code block is refused."""
        words = "**A** * b_ [c] &amp; <d>\n\n- e\n1. f  \n```g````\n```python\n\tt & u ]]> v"
        cdata = "<![CDATA[%s]]>" % words.replace("]]>", "]]]]><![CDATA[>")
        answer = ("<codeBlock id='.4' h='0' language='text'><text id='.5'>%s</text>"
                  "</codeBlock>" % cdata)
        xml = self.HELD % answer
        self.assertIn("]]]]><![CDATA[>", xml)
        self.assertEqual(page.markdown(xml),
                         "# q-one\n\n```text\nWhy?\n```\n\n`````text\n%s\n`````\n" % words)
        self.assertEqual(page.blocks(xml)[2][0], "a.4")
        for bad in (xml.replace("heading='1'", "heading='2'"),
                    self.HELD.replace("language='text'", "language='python'") % "",
                    self.HELD % answer.replace("language='text'", "language='python'"),
                    self.HELD % answer.replace(" language='text'", "")):
            with self.subTest(bad=bad[:90]):
                with self.assertRaises(ValueError):
                    page.markdown(bad)

    def test_a_read_without_xml_is_said(self):
        with self.assertRaises(ValueError):
            page.view_xml({"data": {"rev": 1}})


if __name__ == "__main__":
    unittest.main()
