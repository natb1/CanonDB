"""Tests of the reads of the store (tools/store/reads.py) through cli.main: a node by its number, one refusal for a node
of the AI's side and one that is not there, the projects, the words of the items. Made-up rows, temporary homes.

Run: cd tools && python3 -m unittest test_store_reads"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
import test_store_cli3 as cli3  # noqa: E402
from store import cli, core, roles, rows  # noqa: E402

OWNER = core.DEFAULT_OWNER
COLUMNS = {"id", "side", "project", "question", "seq"}


class Base(cli3.Base):
    def rows(self, *puts):
        """[(table, key, values)] written by the importer in one attempt."""
        self._r = getattr(self, "_r", 0) + 1

        def apply(t):
            for tbl, key, vals in puts:
                t.put(tbl, key, vals)
        K._attempt(self.h, "import", {"reads": self._r}, apply)

    def node(self, nid, side="user", project="p1", **more):
        self.rows(("node", {"owner": OWNER, "id": nid}, {"side": side, "project": project, "question": "what of it", **more}))
        c = core.open_store(self.h, "ro")
        try:
            return c.execute("SELECT rid FROM node WHERE owner=? AND id=?", (OWNER, nid)).fetchone()[0]
        finally:
            c.close()

    def alias(self, old, new):
        self.rows(("alias", {"owner": OWNER, "old": old}, {"new": new}))


class ByNumber(Base):
    def test_a_number_gives_what_the_id_gives(self):
        rid = str(self.ids["u-water"])
        for cmd in ("show", "near"):
            by_id, _ = self.ok([cmd, "u-water"])
            by_rid, _ = self.ok([cmd, rid])
            self.assertEqual(by_rid, by_id)
        self.assertEqual(self.ok(["show", rid])[0]["node"]["id"], "u-water")

    def test_an_id_of_digits_wins_and_so_does_an_alias(self):
        rid = str(self.ids["u-water"])
        self.node(rid)
        self.assertEqual(self.ok(["show", rid])[0]["node"]["id"], rid)
        self.assertEqual(self.ok(["near", rid])[0]["id"], rid)
        other = str(self.ids["u-post"])
        self.alias(other, "u-beds")
        self.assertEqual(self.ok(["show", other])[0]["node"]["id"], "u-beds")

    def test_no_number_of_a_node(self):
        for word in ("0", "987654", "9" * 18, "9" * 19, "9" * 5000, "\u0663", "1.0", "+1"):
            err = self.refused(["show", word], "sitting")
            self.assertIn(f"no node {word}", err)


class OneRefusal(Base):
    def test_a_node_of_the_ai_side_is_not_there(self):
        """By id, by alias, by number: the words, the exit and the store are those of a node that is not there."""
        self.alias("old-one", "a-one")
        for cmd in ("show", "near"):
            said = set()
            for word in ("a-one", "old-one", str(self.ids["a-one"]), "nothing-here", "987654"):
                before = K.log_rows(self.h)
                code, out, err = self.main([cmd, word], "sitting")
                self.assertEqual(code, 4)
                self.assertEqual(K.log_rows(self.h), before, word)
                self.assertIn(f"no node {word}", err)
                said.add((out.replace(word, "WORD"), err.replace(word, "WORD")))
            self.assertEqual(len(said), 1, said)

    def test_whoever_reads_the_side_sees_it(self):
        self.alias("old-one", "a-one")
        for kind in ("ai-work", "principal"):
            for word in ("a-one", "old-one", str(self.ids["a-one"])):
                self.assertEqual(self.ok(["show", word], kind)[0]["node"]["id"], "a-one")
                self.assertEqual(self.ok(["near", word], kind)[0]["id"], "a-one")

    def test_the_other_refusals_as_before(self):
        self.refused(["show", "u-water"], "ai-work", "may not read user")
        for word in ("u-water", "a-one", "nothing-here"):
            self.assertIn("may not read", self.refused(["show", word], "grader"))


class Projects(Base):
    def setUp(self):
        super().setUp()
        self.rows(*[("project", {"owner": OWNER, "id": i}, {"ord": o}) for i, o in (
            ("zinnia", 0), ("p1", 1), ("aster", 2), ("machine", 3), ("gone", 4), ("empty", 5))])
        self.node("n-aster", project="aster")
        self.node("n-zinnia", project="zinnia")
        self.node("n-machine", "ai", project="machine")
        self.node("n-gone", project="gone", state="withdrawn")
        self.node("n-half", project="aster", state="withdrawn")
        self.node("n-yarrow", project="yarrow", state="held")       # named by a node alone
        self.node("n-basil", project="basil")
        self.node("n-none", project=None)

    def test_the_order_is_the_tables(self):
        self.assertEqual(self.ok(["names"])[0], {"ok": True, "projects": ["zinnia", "p1", "aster", "basil", "yarrow"]})

    def test_the_sides_the_kind_reads(self):
        self.assertEqual(self.ok(["names"], "principal")[0]["projects"],
                         ["zinnia", "p1", "aster", "machine", "basil", "yarrow"])
        self.assertEqual(self.ok(["names"], "ai-work")[0]["projects"], ["p1", "machine"])
        self.refused(["names"], "grader")

    def test_with_a_project_as_before(self):
        self.assertEqual(self.ok(["names", "aster"])[0], {"ok": True, "project": "aster", "nodes": [
            {"id": "n-aster", "question": "what of it"}, {"id": "n-half", "question": "what of it"}]})
        self.assertEqual(self.ok(["names", "machine"])[0], {"ok": True, "project": "machine", "nodes": []})


class FindInItems(Base):
    def setUp(self):
        super().setUp()
        item = [("u-water", "note", 0, None, {"section": "glossary", "body": "Ask the plumber about the café \"Quince\"."}),
                ("u-water", "work", 0, None, {"key": "KW-1", "work": "The Kettle Almanack", "author": "A. Nonesuch"}),
                ("u-beds", "definition", 0, None, {"word": "tilth", "body": "how crumbly the soil is", "question": "a-one",
                                                   "tradition": {"to": "a-two", "note": "borrowed of ploughmen"}}),
                ("u-post", "note", 0, "a leading marmalade", None),
                ("u-post", "note", 1, None, "half a pair \ud800 and a pelican"),
                ("a-one", "note", 0, None, {"section": "thesis", "body": "the secret walrus"})]
        self.rows(*[("item", {"node": self.ids[n], "kind": k, "ord": o},
                     {"lead": lead, "body": None if body is None else core._jdump(body)}) for n, k, o, lead, body in item])

    def found(self, *words, kind="sitting"):
        code, out, err = self.main(["find", *words], kind)
        self.assertEqual(code, 0, err)
        nodes = self.one(out)["nodes"]
        for n in nodes:
            self.assertEqual(set(n), COLUMNS)
        self.out = out
        return [n["id"] for n in nodes]

    def test_the_words_of_each_kind(self):
        for word, nid in (("plumber", "u-water"), ("café", "u-water"), ('"Quince"', "u-water"), ("almanack", "u-water"),
                          ("KW-1", "u-water"), ("tilth", "u-beds"), ("crumbly", "u-beds"), ("ploughmen", "u-beds"),
                          ("marmalade", "u-post"), ("pelican", "u-post")):
            self.assertEqual(self.found(word), [nid], word)

    def test_two_words_in_two_places(self):
        self.assertEqual(self.found("watered", "plumber"), ["u-water"])
        self.assertEqual(self.found("watered", "marmalade"), [])

    def test_no_word_of_an_item_in_the_answer(self):
        self.found("plumber")
        for w in ("plumber", "caf", "Quince", "Kettle", "note", "items"):
            self.assertNotIn(w, self.out)

    def test_a_note_of_the_ai_side(self):
        self.assertEqual(self.found("walrus"), [])
        self.assertEqual(self.found("walrus", kind="ai-work"), ["a-one"])
        self.assertEqual(self.found("walrus", kind="principal"), ["a-one"])

    def test_what_is_no_word(self):
        """An id a definition points to, the keys, a note's section, the escapes of the stored text."""
        for w in ("a-one", "a-two", "tradition", "section", "glossary", "\\u00e9", "u00e9"):
            self.assertEqual(self.found(w), [], w)

    def test_a_withdrawn_node_is_found_as_before(self):
        rid = self.node("u-old", state="withdrawn")
        self.rows(("item", {"node": rid, "kind": "note", "ord": 0}, {"body": core._jdump({"body": "a heron"})}))
        self.assertEqual(self.found("heron"), ["u-old"])


class AiRootWord(Base):
    def test_the_word_reaches_the_rows(self):
        """cli.py lets `rows ai-root` through; before its table is in rows.py the refusal is that module's own usage."""
        self.assertEqual(cli.parser().parse_args(["rows", "ai-root"]).table, "ai-root")
        if "ai-root" not in rows.TABLES:
            with self.assertRaises(roles.Usage):
                rows.rows(K.actor("principal"), "ai-root", home=self.h)


if __name__ == "__main__":
    unittest.main()
