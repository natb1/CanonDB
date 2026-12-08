"""A body write retires the blocks other tabs link into, and relink repoints them."""

import unittest

import test_apply
import test_render
from hypo import apply, render
import relink

load = test_render.load


def pages_with(graph, session):
    """Every tab as the document would export it, its links applied against
    outlines the document minted in ``session``."""
    by_tab = test_apply.outlines(graph, session)
    pages = {}
    for q in graph.questions:
        out = render.body(graph, q.id)
        for entry in render.links(graph, q.id)["links"]:
            href = apply.resolve(graph, entry["target"], by_tab, graph.artifact, q.tab)
            if href is None:
                continue
            find = entry["find"]
            found = out.split(find["text"])
            if len(found) <= find["nth"]:
                continue
            before = find["text"].join(found[:find["nth"]])
            after = find["text"].join(found[find["nth"]:])
            out = "%s[%s](%s)%s" % (before, find["text"], href, after)
        pages[q.id] = out
    return pages


class RelinkTest(unittest.TestCase):
    def setUp(self):
        self.graph = load("valid")
        self.pages = pages_with(self.graph, "old")

    def outline(self, qid, session):
        return {self.graph.get(qid).tab:
                apply.parse_outline(test_apply.outline_of(self.graph, qid, session))}

    def test_nothing_to_repoint_while_the_blocks_stand(self):
        self.assertEqual(relink.stale_links(self.graph, ["ti-esti"], self.pages,
                                            self.outline("ti-esti", "old")), {})

    def test_a_rewrite_retires_what_other_tabs_point_at(self):
        out = relink.stale_links(self.graph, ["ti-esti"], self.pages,
                                 self.outline("ti-esti", "new"))
        linking = {q.id for q in self.graph.questions
                   if q.id != "ti-esti" and "#tab-01." in self.pages[q.id]}
        self.assertEqual(set(out), linking)
        self.assertTrue(linking)
        for qid, ops in out.items():
            for op in ops:
                href = op["add"][0]["href"]
                self.assertIn("#tab-01.new.", href)
                self.assertEqual(op["op"], "format")
                self.assertIn(op["target"]["text"], self.pages[qid])

    def test_the_rewritten_tab_itself_is_left_alone(self):
        out = relink.stale_links(self.graph, ["ti-esti"], self.pages,
                                 self.outline("ti-esti", "new"))
        self.assertNotIn("ti-esti", out)

    def test_links_into_other_tabs_are_not_touched(self):
        out = relink.stale_links(self.graph, ["ti-esti"], self.pages,
                                 self.outline("ti-esti", "new"))
        for ops in out.values():
            for op in ops:
                self.assertIn("#tab-01.", op["add"][0]["href"])

    def test_every_op_points_at_a_block_the_new_outline_holds(self):
        new = self.outline("ti-esti", "new")
        ids = {b.id for blocks in new.values() for b in blocks if b.id}
        out = relink.stale_links(self.graph, ["ti-esti"], self.pages, new)
        for ops in out.values():
            for op in ops:
                self.assertIn(op["add"][0]["href"].rsplit("#", 1)[-1].split(".", 1)[1], ids)



class UnresolvedTest(unittest.TestCase):
    def test_an_outline_that_pairs_with_no_render_is_said_not_passed(self):
        """Nothing repointed is not the same as nothing stale."""
        graph = load("valid")
        pages = pages_with(graph, "old")
        tab = graph.get("canon").tab
        self.assertTrue(any(("#%s." % tab) in page for page in pages.values()))
        drifted = {tab: apply.parse_outline(test_apply.outline_of(graph, "canon", "new"))}
        drifted[tab].append(apply.Block(id="new.99", kind="paragraph", heading=2, text="Another"))
        with self.assertRaises(apply.Unresolved):
            relink.stale_links(graph, ["canon"], pages, drifted)


class SectionRewriteTest(unittest.TestCase):
    """A write of one section mints new ids for that section's blocks alone,
    so the only links other tabs must repoint are the ones into it."""

    def setUp(self):
        self.graph = load("valid")
        self.pages = pages_with(self.graph, "old")
        self.old = apply.parse_outline(test_apply.outline_of(self.graph, "canon", "old"))
        self.new = apply.parse_outline(test_apply.outline_of(self.graph, "canon", "new"))

    def mixed(self, section):
        start = next(i for i, b in enumerate(self.old)
                     if b.heading == 2 and b.text.lower() == section)
        end = next((i for i in range(start + 1, len(self.old)) if self.old[i].heading == 2),
                   len(self.old))
        return self.old[:start] + self.new[start:end] + self.old[end:], (start, end)

    def test_a_rewritten_hinge_leaves_every_other_tab_alone(self):
        outline, _ = self.mixed("hinge")
        out = relink.stale_links(self.graph, ["canon"], self.pages,
                                 {self.graph.get("canon").tab: outline})
        self.assertEqual(out, {})

    def test_a_rewritten_terms_section_repoints_only_the_links_into_it(self):
        outline, (start, end) = self.mixed("terms")
        out = relink.stale_links(self.graph, ["canon"], self.pages,
                                 {self.graph.get("canon").tab: outline})
        self.assertTrue(out)
        minted = {b.id for b in self.new[start:end]}
        for ops in out.values():
            for op in ops:
                self.assertIn(op["add"][0]["href"].rpartition(".")[2]
                              if "#" in op["add"][0]["href"] else "",
                              {bid.rpartition(".")[2] for bid in minted})


class DanglingTest(unittest.TestCase):
    """A glossary entry moved to another tab leaves the link from its word
    pointing at a block its tab no longer holds; the one entry of that word
    the tab reaches is where it now points."""

    GONE = "#mq2x81a0kfd.999"

    def setUp(self):
        import test_inplace
        self.graph = load("valid")
        self.said = "A settled entry acts silently."
        self.view, self.by_id = test_inplace.view_of(
            self.graph, "attenuation",
            edit=lambda md: md.replace(self.said, self.said + " It needs [assent](%s)."
                                       % self.GONE))
        self.canon = {self.graph.get("canon").tab: apply.parse_outline(
            test_apply.outline_of(self.graph, "canon", "new"))}

    def test_the_link_goes_to_the_one_entry_the_tab_reaches(self):
        out, left = relink.dangling_links(self.graph, {"attenuation": self.view}, self.canon)
        self.assertEqual(left, [])
        href = "%s#%s.new.10" % (self.graph.artifact, self.graph.get("canon").tab)
        # counted over the tab as the document counts: the run before the
        # link's own, among them the metadata line's, come first
        from hypo import inplace, text
        whole = "\n".join(words for _, words in inplace.tab_letters(self.view))
        at = whole.index(self.said + " It needs assent") + len(self.said + " It needs ")
        nth = next(r.nth for r in text.occurrences(whole, "assent") if r.at == at)
        self.assertGreater(nth, 1)
        found = {"kind": "find", "text": "assent", "nth": nth}
        self.assertEqual(out, {"attenuation": [
            {"op": "format", "target": found, "remove": [{"type": "link"}]},
            {"op": "format", "target": found, "add": [{"type": "link", "href": href}]}]})

    def test_a_retired_block_in_a_saved_view_is_not_held(self):
        """A fetch's view prints the entry that went as <gone> with its id;
        that is no block that stands, as the check holds it too."""
        view = self.view.replace(">", "><gone id='mq2x81a0kfd.999' rev='6'/>", 1)
        out, left = relink.dangling_links(self.graph, {"attenuation": view}, self.canon)
        self.assertEqual(left, [])
        self.assertEqual([list(op)[-1] for op in out["attenuation"]], ["remove", "add"])

    def test_two_links_to_one_gone_block_that_lead_apart_are_left(self):
        from hypo import model
        self.graph.get("canon").definitions.append(
            model.Definition(word="grant", body="Invented, a word to tell apart."))
        view = self.view.replace("It needs ", "It needs <link href='%s'>grant</link> and "
                                 % self.GONE, 1)
        self.assertNotEqual(view, self.view)
        canon = {self.graph.get("canon").tab: apply.parse_outline(
            test_apply.outline_of(self.graph, "canon", "new"))}
        out, left = relink.dangling_links(self.graph, {"attenuation": view}, canon)
        self.assertEqual(out, {})
        self.assertIn("more than one entry", left[0])

    def test_the_cli_says_a_file_that_is_no_view(self):
        import os
        import shutil
        import tempfile
        from support import run
        where = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, where)
        with open(os.path.join(where, "attenuation.xml"), "w") as fh:
            fh.write("<doc><paragraph>")
        done = run("relink.py", self.graph.path, "--outlines", where, "--dangling")
        self.assertEqual(done.returncode, 1)
        self.assertIn("ERROR outline", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_a_link_that_stands_is_left_alone(self):
        bid = test_inplace_block(self.by_id, "## Thesis")
        view = self.view.replace(self.GONE, "#" + bid)
        self.assertEqual(relink.dangling_links(self.graph, {"attenuation": view},
                                               self.canon), ({}, []))

    def test_a_word_no_tab_it_reaches_defines_is_left_and_said(self):
        view = self.view.replace(">assent<", ">elsewhere<")
        out, left = relink.dangling_links(self.graph, {"attenuation": view}, self.canon)
        self.assertEqual(out, {})
        self.assertIn("no tab it reaches defines the word", left[0])

    def test_a_word_two_tabs_it_reaches_define_is_left_and_said(self):
        from hypo import model
        self.graph.get("ti-esti").definitions.append(
            model.Definition(word="assent", body="Invented, a second sense."))
        out, left = relink.dangling_links(self.graph, {"attenuation": self.view}, self.canon)
        self.assertEqual(out, {})
        self.assertIn("2 tabs it reaches define it (canon, ti-esti)", left[0])

    def test_a_tab_that_cannot_reach_the_entry_is_left(self):
        import test_inplace
        view, _ = test_inplace.view_of(
            self.graph, "plato",
            edit=lambda md: md + " [assent](%s)" % self.GONE if md.startswith("question:")
            else md)
        out, left = relink.dangling_links(self.graph, {"plato": view}, self.canon)
        self.assertEqual(out, {})
        self.assertTrue(left)

    def test_the_cli_prints_the_repoint(self):
        import os
        import shutil
        import tempfile
        from support import run
        where = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, where)
        with open(os.path.join(where, "attenuation.xml"), "w") as fh:
            fh.write(self.view)
        with open(os.path.join(where, "canon.xml"), "w") as fh:
            fh.write(test_apply.outline_of(self.graph, "canon", "new"))
        done = run("relink.py", self.graph.path, "--outlines", where, "--dangling")
        self.assertEqual(done.returncode, 0, done.stderr)
        import json
        got = json.loads(done.stdout)
        self.assertEqual([list(op)[-1] for op in got["attenuation"]], ["remove", "add"])
        self.assertIn("1 tab(s), 1 link(s)", done.stderr)


def test_inplace_block(by_id, starts):
    return next(bid for bid, md in by_id.items() if md.startswith(starts))


if __name__ == "__main__":
    unittest.main()
