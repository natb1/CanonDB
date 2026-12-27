"""inplace, application and relink: as ever at `files`, `principal write` ops at `store` (switch, package A8a)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import inplace as tool
import store_testkit as kit
from hypo import appline, inplace, model, page, record
from store import core, reads, transfer
from store.roles import Actor, Refused, Stale
from support import fixture, load, run
from test_apply import outline_of
from test_appline import broken_view, tab_view, view as line_view
from test_inplace import _quoted, block_of, view_of, work_view

NOTE = "open the made-up note"
PARTY_WORK = {"key": "AW-1", "author": "A. Writer", "date": "1901", "note": "the first part\n\nthe second part"}
CASE = {"name": "an old case", "situation": "an errand came up", "verdict": "go", "reason": "it was light",
        "clause": "Authority held down"}


def graph_file(test) -> str:
    """The valid fixture with a note, a work, a case, a shadow, a link, a deadlock and an answer of two paragraphs."""
    with open(fixture("valid"), encoding="utf-8") as fh:
        G = json.load(fh)
    q = {x["id"]: x for x in G["questions"]}
    q["canon"].update(notes=[{"section": "thesis", "body": NOTE}], cases=[dict(CASE)])
    q["canon"]["definitions"].append({"word": "entry", "body": "a pointer", "question": "ti-esti"})
    q["canon"]["theses"][0]["text"] += " It is told in [a book](https://books.invalid/one) too."
    q["plato"]["works"] = [dict(PARTY_WORK)]
    root = q["ti-esti"]["theses"][0]
    root["text"] += "\n\nA second paragraph stands here."
    root["terms"][1]["deadlock"] = {"counter": "the debts are one", "attenuation": "nothing irreversible"}
    root["applications"].append({"name": "42", "what": "a second file", "link": "b.md", "standing": "derived"})
    d = tempfile.mkdtemp(prefix="ops-")
    test.addCleanup(shutil.rmtree, d, True)
    path = os.path.join(d, "graph.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(G, fh)
    return path


def acts(parser=None) -> list:
    """Every (part, mode) of the parser."""
    def subs(p):
        return next((a.choices for a in p._actions if isinstance(a, argparse._SubParsersAction)), {})
    return sorted((part, mode) for part, p in subs(parser or tool._parser()).items() for mode in subs(p))


#: who writes the ops a sitting printed: a helper of its session
RECORDER = Actor(kind="recorder", session="s1", agent_id="rec-1")


class AtStore(unittest.TestCase):
    """The tools run as the sitting, which reads and prints; what they printed is written by a recorder."""
    kind = "sitting"

    def setUp(self):
        self.h = kit.home(self)
        transfer.import_graph(graph_file(self), home=self.h)
        self.as_kind(self.kind)

    def as_kind(self, kind):
        env = mock.patch.dict(os.environ, {"PRINCIPAL_CALL": kit.call(self.h, kind)["PRINCIPAL_CALL"]})
        env.start()
        self.addCleanup(env.stop)

    def show(self, nid) -> dict:
        c = core.open_store(self.h, "ro")
        try:
            got = reads._show(c, Actor(kind="principal", session="t", terminal=True), nid, True)
        finally:
            c.close()
        return got

    def node(self, nid) -> appline.Stored:
        return appline.Stored(self.show(nid))

    def question(self, nid) -> dict:
        """The question as the graph file has it: what check reads."""
        c = core.open_store(self.h, "ro")
        try:
            return next(q for q in transfer._graph(c)[0]["questions"] if q["id"] == nid)
        finally:
            c.close()

    def ops(self, script, *words, read=None) -> list:
        done = run(script + ".py", *words, stdin=json.dumps(self.show(read)) if read else None)
        self.assertEqual(done.returncode, 0, done.stderr)
        got = json.loads(done.stdout)
        self.assertEqual(list(got), ["ops"])
        self.err = done.stderr
        return got["ops"]

    def land(self, script, *words, read=None) -> list:
        """Printed by the sitting, refused of it, written by the recorder, whole."""
        ops = self.ops(script, *words, read=read)
        before = kit.txn_count(self.h)
        with self.assertRaisesRegex(Refused, "^kind 'sitting' may not write user"):
            core.write(ops, kit.actor("sitting"))
        self.assertEqual(kit.txn_count(self.h), before)
        self.assertTrue(core.write(ops, RECORDER)["ok"])
        return ops

    def refused(self, why, script, *words, read=None):
        done = run(script + ".py", *words, stdin=json.dumps(self.show(read)) if read else None)
        self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
        self.assertIn(why, done.stderr)


class Glossary(AtStore):
    def test_insert(self):
        self.land("inplace", "glossary", "insert", "--after", "canon", "--word", "mark", "--body", "A made-up sign.")
        self.assertEqual(self.question("canon")["definitions"][-1], {"word": "mark", "body": "A made-up sign."})

    def test_insert_opens_no_section_and_says_so(self):
        self.ops("inplace", "glossary", "insert", "--after", "party", "--word", "mark", "--body", "A sign.",
                 "--open-section")
        self.assertIn("--open-section", self.err)

    def test_a_place_is_refused(self):
        insert = ("glossary", "insert", "--word", "mark", "--body", "A sign.", "--after")
        self.refused("holds no place", "inplace", *insert, "canon/definition:0")
        self.ops("inplace", *insert, "canon/definition:1")
        self.refused("names no node", "inplace", *insert, "definition:1")
        self.refused("holds no definition:9", "inplace", *insert, "canon/definition:9")

    def test_a_word_defined_already(self):
        self.refused("defines 'assent' already", "inplace", "glossary", "insert", "--after", "canon", "--word",
                     "assent", "--body", "Again.")

    def test_replace(self):
        self.land("inplace", "glossary", "replace", "-", "--heading", "definition:0", "--block", "canon/definition:0",
                  "--body", "The mark that binds.", read="canon")
        self.assertEqual(self.question("canon")["definitions"][0],
                         {"word": "assent", "body": "The mark that binds.", "tradition": None})

    def test_replace_of_a_shadow_or_of_two_parts(self):
        words = ("glossary", "replace", "-", "--body", "x", "--heading", "definition:1", "--block")
        self.refused("a borrowing or a shadow", "inplace", *words, "definition:1", read="canon")
        self.refused("one row, named once", "inplace", *words, "definition:0", read="canon")

    def test_delete(self):
        self.land("inplace", "glossary", "delete", "-", "--heading", "definition:0", "--block", "definition:0",
                  read="canon")
        self.assertEqual([d["word"] for d in self.question("canon")["definitions"]], ["entry"])


class Term(AtStore):
    INSERT = ("term", "insert", "--title", "The file", "--to", "party", "--to-tab", "tab-03")

    def test_insert(self):
        ops = self.land("inplace", *self.INSERT, "--after", "canon/term:0:attenuation", "--anchor",
                        "not a message in a thread")
        self.assertEqual(len(ops), 1)
        self.assertEqual(self.question("canon")["theses"][0]["terms"][-1],
                         {"title": "The file", "to": "party", "anchors": ["not a message in a thread"]})

    def test_insert_over_a_read(self):
        ops = self.ops("inplace", *self.INSERT, "--after", "canon", "--anchor", "a file", "--thesis-read", "-",
                       "--thesis", "thesis:0", read="canon")
        self.assertEqual(ops[0]["if_seq"], self.show("canon")["node"]["seq"])
        self.refused("names no part of canon", "inplace", *self.INSERT, "--after", "party", "--anchor", "a file",
                     "--thesis-read", "-", "--thesis", "thesis:0", read="canon")

    def test_the_anchor_is_always_held_against_the_answer(self):
        self.refused("not a verbatim run", "inplace", *self.INSERT, "--after", "canon", "--anchor", "no such words")

    def test_a_second_term_to_one_question_is_not_written_over_the_first(self):
        self.refused("already", "inplace", "term", "insert", "--title", "Again", "--to", "attenuation", "--to-tab", "t",
                     "--after", "canon", "--anchor", "a file")

    def test_a_question_that_is_not_there(self):
        self.refused("no node nowhere", "inplace", "term", "insert", "--title", "Again", "--to", "nowhere", "--to-tab",
                     "t", "--after", "canon", "--anchor", "a file")

    def test_delete(self):
        self.land("inplace", "term", "delete", "-", "--heading", "term:0:attenuation", read="canon")
        self.assertEqual(self.question("canon")["theses"][0]["terms"], [])

    def test_a_deadlock_kept_by_place_is_never_given_to_another_term(self):
        self.assertIn("deadlock", self.question("ti-esti")["theses"][0]["terms"][1])
        for term in ("term:0:canon", "term:0:party"):
            self.refused("two writes of one node", "inplace", "term", "delete", "-", "--heading", term, read="ti-esti")


class Case(AtStore):
    INSERT = ("case", "insert", "--after", "canon/term:0:attenuation", "--name", "a new case", "--situation",
              "a letter came", "--verdict", "wait", "--reason", "nobody marked it", "--clause", "Authority held down")

    def rows(self, sql):
        c = core.open_store(self.h, "ro")
        try:
            return [tuple(r) for r in c.execute(sql)]
        finally:
            c.close()

    def test_one_insert_is_one_list_and_lands_whole(self):
        ops = self.land("inplace", *self.INSERT)
        self.assertEqual([(o["op"], o.get("table")) for o in ops],
                         [("set", None), ("row", "case"), ("row", "case_node")])
        got = dict(self.question("canon")["cases"][-1])
        cid = got.pop("id")
        self.assertEqual(got, {"name": "a new case", "situation": "a letter came", "verdict": "wait",
                               "reason": "nobody marked it", "clause": "Authority held down"})
        self.assertEqual(self.rows('SELECT id, situation, verdict, reason, voice, state FROM "case"'),
                         [(cid, "a letter came", "wait", "nobody marked it", "unmarked", "open")])
        self.assertEqual(self.rows('SELECT "case", n.id, thesis FROM case_node JOIN node n ON n.rid=node'),
                         [(cid, "canon", 0)])
        self.assertEqual(self.question("canon")["hinge"]["question"][:4], "that")       # the rest of extra stands

    def test_delete_keeps_the_row(self):
        self.land("inplace", *self.INSERT)
        self.land("inplace", "case", "delete", "-", "--heading", "case:1", "--block", "case:1:verdict", read="canon")
        self.assertEqual(self.question("canon")["cases"], [CASE])
        self.assertEqual(self.rows('SELECT state FROM "case"'), [("superseded",)])
        self.land("inplace", "case", "delete", "-", "--heading", "case:0", read="canon")
        self.assertNotIn("cases", self.question("canon"))

    def test_words_of_a_case_go_to_both(self):
        self.land("inplace", *self.INSERT)
        self.land("inplace", "words", "replace", "-", "--block", "case:1:verdict", "--text", "wait a day", read="canon")
        self.assertEqual(self.question("canon")["cases"][1]["verdict"], "wait a day")
        self.assertEqual(self.rows('SELECT verdict FROM "case"'), [("wait a day",)])

    def test_a_name_held_already(self):
        self.refused("already", "inplace", *[w if w != "a new case" else CASE["name"] for w in self.INSERT])


class Thesis(AtStore):
    def test_replace(self):
        old = self.question("canon")["theses"][0]["text"]
        new = old.replace("a file in the repository", "a page in the repository").replace(
            "[a book](https://books.invalid/one)", "a book")
        self.land("inplace", "thesis", "replace", "-", "--block", "thesis:0", "--text", new, read="canon")
        self.assertEqual(self.question("canon")["theses"][0]["text"], old.replace("a file in", "a page in"))

    def test_replace_that_would_lose_a_link(self):
        words = ("thesis", "replace", "-", "--block", "thesis:0", "--text")
        self.refused("marked run 'a book'", "inplace", *words, "Short.", read="canon")

    def test_markdown_and_the_anchors(self):
        words = ("thesis", "replace", "-", "--markdown", "--block", "thesis:0", "--text")
        self.refused("the anchor no longer stands", "inplace", *words, "Other words.", read="canon")
        new = "It is so. Authority to act on an unassented entry is held down, never removed."
        self.land("inplace", *words, new, read="canon")
        self.assertEqual(self.question("canon")["theses"][0]["text"], new)
        self.refused("no meaning at the store", "inplace", *words, new + " See [it](#s.5).", read="canon")

    def test_one_paragraph_of_two(self):
        words = ("thesis", "replace", "-", "--text", "A second one stands here.", "--block")
        self.refused("has 2 paragraphs", "inplace", *words, "thesis:0", read="ti-esti")
        before = self.question("ti-esti")["theses"][0]["text"].split("\n\n")
        self.land("inplace", *words, "thesis:0:1", read="ti-esti")
        self.assertEqual(self.question("ti-esti")["theses"][0]["text"].split("\n\n"),
                         [before[0], "A second one stands here."])

    def test_headline(self):
        ops = self.land("inplace", "thesis", "headline", "-", "--heading", "thesis:0", "--title", "42", read="ti-esti")
        self.assertEqual(len(ops), 1)
        self.assertEqual(self.question("ti-esti")["theses"][0]["title"], "42")


class Words(AtStore):
    def test_hinge_amend(self):
        old = self.question("canon")["hinge"]
        self.land("inplace", "hinge", "amend", "-", "--block", "hinge:thesis", "--date", "2026-09-30", "--by", "one",
                  "--from", "a letter", read="canon")
        self.assertEqual(self.question("canon")["hinge"],
                         dict(old, thesis=old["thesis"] + " · amended 2026-09-30 by one, from a letter"))

    def test_words_replace(self):
        for nid, block, get in (("canon", "note:0", lambda q: q["notes"][0]["body"]),
                                ("canon", "hinge:question", lambda q: q["hinge"]["question"]),
                                ("canon", "definition:0", lambda q: q["definitions"][0]["body"]),
                                ("canon", "term:0:attenuation", lambda q: q["theses"][0]["terms"][0]["cue"]),
                                ("ti-esti", "tradition:0:support:plato",
                                 lambda q: q["theses"][0]["traditions"][0]["note"]),
                                ("canon", "question", lambda q: q["question"])):
            with self.subTest(block):
                self.land("inplace", "words", "replace", "-", "--block", block, "--text", "new words of it", read=nid)
                self.assertEqual(get(self.question(nid)), "new words of it")
        self.assertEqual(self.question("canon")["theses"][0]["terms"][0]["anchors"][0][:9], "Authority")
        self.refused("application.py", "inplace", "words", "replace", "-", "--block", "application:0:0", "--text", "x",
                     read="ti-esti")

    def test_link_repoint(self):
        words = ("link", "repoint", "-", "--block", "thesis:0", "--from")
        old = self.question("canon")["theses"][0]["text"]
        self.land("inplace", *words, "https://books.invalid/one", "--to", "https://books.invalid/two", read="canon")
        self.assertEqual(self.question("canon")["theses"][0]["text"], old.replace("/one", "/two"))
        self.refused("no meaning at the store", "inplace", *words, "#s.5", "--to", "#s.6", read="canon")
        self.refused("holds no link", "inplace", *words, "https://no.invalid", "--to", "https://b.invalid",
                     read="canon")

    def test_notes(self):
        self.land("inplace", "note", "insert", "-", "--after", "definition:0", "--text", "pending a word", read="canon")
        self.assertEqual(self.question("canon")["notes"][-1], {"section": "glossary", "body": "pending a word"})
        self.land("inplace", "note", "delete", "-", "--block", "note:0", read="canon")
        self.assertEqual([n["section"] for n in self.question("canon")["notes"]], ["glossary"])

    def test_work_join(self):
        self.land("inplace", "work", "join", "-", "--heading", "work:0", read="plato")
        self.assertEqual(self.question("plato")["works"], [dict(PARTY_WORK, note="the first part the second part")])
        self.refused("one paragraph already", "inplace", "work", "join", "-", "--heading", "work:0", read="plato")


class Application(AtStore):
    TITLE = "Each side owes the other what only it can give."

    def test_insert(self):
        self.land("application", "insert", "-", "--after", "ti-esti", "--name", "third", "--what", "w", "--thesis",
                  self.TITLE, "--link", "c.md", "--standing", "postulate", read="ti-esti")
        self.assertEqual(self.question("ti-esti")["theses"][0]["applications"][-1],
                         {"name": "third", "what": "w", "link": "c.md", "standing": "postulate"})
        self.assertIn("(until this answer lands and", self.err)

    def test_insert_refused(self):
        words = ("insert", "-", "--name", "third", "--what", "w", "--link", "c.md")
        self.refused("standing 'sure'", "application", *words, "--after", "ti-esti", "--thesis", self.TITLE,
                     "--standing", "sure", read="ti-esti")
        self.refused("0 answers", "application", *words, "--after", "ti-esti", "--thesis", "none", "--standing",
                     "derived", read="ti-esti")
        self.refused("holds no place", "application", *words, "--after", "application:0:0", "--thesis", self.TITLE,
                     "--standing", "derived", read="ti-esti")

    def test_insert_after_another_answer_s(self):
        self.land_thesis()
        self.refused("of another answer", "application", "insert", "-", "--name", "third", "--what", "w", "--link", "c",
                     "--after", "application:0:1", "--thesis", "Another", "--standing", "derived", read="ti-esti")

    def land_thesis(self):
        core.write([{"op": "thesis", "node": "ti-esti", "ord": 1, "if_seq": self.show("ti-esti")["node"]["seq"],
                     "fields": {"title": "Another", "text": "Other words.", "state": "held", "assent": "none"}}], RECORDER)

    def test_replace(self):
        self.land("application", "replace", "-", "--block", "application:0:1", "--note", "n", "--what", "7",
                  read="ti-esti")
        self.assertEqual(self.question("ti-esti")["theses"][0]["applications"][1],
                         {"name": "42", "what": "7", "link": "b.md", "standing": "derived", "note": "n"})

    def test_replace_refused(self):
        words = ("replace", "-", "--block", "application:0:1")
        self.refused("the clause is derived", "application", *words, "--clause", "c", read="ti-esti")
        self.refused("two writes of one node", "application", *words, "--thesis", "other", read="ti-esti")

    def test_delete(self):
        self.land("application", "delete", "-", "--heading", "application:0:0", "--line", "application:0:0",
                  read="ti-esti")
        self.assertEqual([a["name"] for a in self.question("ti-esti")["theses"][0]["applications"]], ["42"])

    def test_mend_is_refused_by_name(self):
        self.refused("mend has no meaning", "application", "mend", "-", "--heading", "application:0:0", read="ti-esti")


class Rules(AtStore):
    def test_every_act_of_the_parser_is_in_the_table(self):
        self.assertEqual(acts(), sorted(inplace.STORE_ACTS))

    def test_the_acts_no_row_can_hold_are_refused_by_name(self):
        for words in (("lineage", "replace", "-", "--block", "b", "--graph", "g", "--question", "q"),
                      ("incoming", "first", "-", "--title", "t", "--anchor", "a", "--raiser", "r", "--raiser-tab", "t"),
                      ("incoming", "insert", "-", "--list", "l", "--anchor", "a", "--from", "f", "--from-tab", "t"),
                      ("incoming", "delete", "-", "--list", "l", "--item", "i")):
            with self.subTest(words[:2]):
                self.refused("%s %s has no meaning at the store" % words[:2], "inplace", *words)
        self.assertEqual({a for a, f in inplace.STORE_ACTS.items() if isinstance(f, str)},
                         {("lineage", "replace"), ("incoming", "first"), ("incoming", "insert"),
                          ("incoming", "delete")})
        self.refused("relink has no meaning at the store", "relink", "g.json", "--outlines", "d", "--dangling")

    def test_a_read_since_overtaken_is_stale(self):
        words = ("note", "delete", "-", "--block", "note:0")
        read = json.dumps(self.show("canon"))
        self.land("inplace", "glossary", "insert", "--after", "canon", "--word", "mark", "--body", "A sign.")
        done = run("inplace.py", *words, stdin=read)
        with self.assertRaises(Stale):
            core.write(json.loads(done.stdout)["ops"], RECORDER)
        self.refused("names no part of canon", "inplace", *words[:-1], "party/note:0", read="canon")

    def test_the_recorder_writes_what_the_speaker_printed(self):
        self.land("inplace", *Case.INSERT)
        self.land("inplace", "note", "delete", "-", "--block", "note:0", read="canon")

    def test_printing_writes_nothing(self):
        before = kit.txn_count(self.h)
        self.ops("inplace", *Case.INSERT)
        self.assertEqual(kit.txn_count(self.h), before)

    def test_a_read_that_is_no_show(self):
        words = ("note", "delete", "-", "--block", "note:0")
        for stdin, why in (("<doc rev='1'/>", "is not JSON"), ("{}", "no output of principal show"),
                           (json.dumps({"ok": True, "held": True, "id": "canon"}), "show --whole canon")):
            done = run("inplace.py", *words, stdin=stdin)
            self.assertEqual((done.returncode, done.stdout), (1, ""))
            self.assertIn(why, done.stderr)

    def test_the_store_is_read_by_the_caller_s_right(self):
        with mock.patch.dict(os.environ, {"PRINCIPAL_CALL": ""}), mock.patch("os.isatty", return_value=False):
            self.refused("REFUSED", "inplace", "glossary", "insert", "--after", "canon", "--word", "mark", "--body",
                         "A sign.")

    def test_a_fault_prints_nothing_and_is_2(self):
        core.merge_state({"record": "files"}, self.h)
        for words in (("inplace.py", *Case.INSERT), ("application.py", "mend", "-", "--heading", "h"),
                      ("relink.py", "g.json", "--outlines", "d", "--dangling")):
            done = run(*words, stdin="")
            self.assertEqual((done.returncode, done.stdout), (2, ""), words)
            self.assertTrue(done.stderr.startswith("RECORD-FAULT "), done.stderr)


def at_files() -> dict:
    """{act: (script, words, stdin)}: one good run of every act at `files`, over made-up views."""
    graph = load()
    canon, c = view_of(graph, "canon")
    linked, k = view_of(graph, "canon", edit=lambda md: md.replace("An entry is a file", "An entry is [a file](#s.5)"))
    root, r = view_of(graph, "ti-esti")
    att, a = view_of(graph, "attenuation")
    more = load()
    more.get("canon").notes.append(model.Note(section="thesis", body=NOTE))
    more.get("canon").cases.append(model.Case(name="one", situation="s", verdict="v", reason="r"))
    cased, d = view_of(more, "canon")
    noted = _quoted(cased)
    listed = next(b for b in a if a[b].startswith("- "))
    work = work_view("one part", "two part")
    heads = {md: bid for bid, md in page.blocks(work)}
    head = next(bid for md, bid in heads.items() if "❦" in md)
    term = next(b for b in c if c[b].startswith("### ▸"))
    under = list(c)[list(c).index(term) + 1]
    out = {
        "glossary insert": (("--after", "s.1", "--word", "w", "--body", "b", "--open-section"), None),
        "glossary replace": (("-", "--heading", block_of(c, "### ≡"), "--block", block_of(c, "The mark"), "--body",
                              "The mark that binds."), canon),
        "glossary delete": (("-", "--heading", block_of(c, "### ≡"), "--block", block_of(c, "The mark")), canon),
        "term insert": (("--after", "s.1", "--title", "t", "--to", "q", "--to-tab", "tab-9", "--anchor", "a"), None),
        "term delete": (("-", "--heading", term, "--block", under), canon),
        "case insert": (("--after", "s.1", "--name", "n", "--situation", "s", "--verdict", "v", "--reason", "r",
                         "--clause", "c"), None),
        "case delete": (("-", "--heading", block_of(d, "### ⚖"), "--block", block_of(d, "case: ")), cased),
        "lineage replace": (("-", "--block", block_of(c, "⌂"), "--graph", fixture("valid"), "--question", "canon"),
                            canon),
        "incoming first": (("-", "--title", block_of(r, "# "), "--anchor", "a", "--raiser", "q", "--raiser-tab", "t"),
                           root),
        "incoming insert": (("-", "--list", listed, "--anchor", "a", "--from", "zz", "--from-tab", "t"), att),
        "thesis replace": (("-", "--markdown", "--block", block_of(k, "An entry is "), "--text",
                            k[block_of(k, "An entry is ")].replace("[a file](#s.5)", "a page")), linked),
        "thesis replace words": (("-", "--block", block_of(a, "A settled"), "--text",
                                  a[block_of(a, "A settled")].replace("silently", "quietly")), att),
        "thesis headline": (("-", "--heading", block_of(r, "### ◆ "), "--title", "What each side owes"), root),
        "hinge amend": (("-", "--block", block_of(c, "model: "), "--date", "2026-09-30", "--by", "p", "--from", "d"),
                        canon),
        "words replace": (("-", "--block", block_of(c, "that a mark"), "--text", "that a mark can be made"), canon),
        "words replace markdown": (("-", "--markdown", "--block", block_of(c, "that a mark"), "--text",
                                    "that a *mark* can be made"), canon),
        "link repoint": (("-", "--block", block_of(k, "An entry is "), "--from", "#s.5", "--to", "#s.6"), linked),
        "note insert": (("-", "--after", block_of(d, "> open"), "--text", "open another"), noted),
        "note delete": (("-", "--block", block_of(d, "> open")), noted),
        "work join": (("-", "--heading", head), work),
    }
    items = [bid for bid, _ in inplace._items(att, listed)]
    out["incoming delete"] = (("-", "--list", listed, "--item", items[0]), att)
    got = {name: ("inplace.py", tuple(name.split()[:2]) + words, stdin) for name, (words, stdin) in out.items()}
    line = ("--what", "w", "--thesis", "A thesis", "--link", "x", "--standing", "postulate")
    got["application insert"] = ("application.py", ("insert", "-", "--after", "abc.12", "--name", "new") + line,
                                 tab_view())
    got["application replace"] = ("application.py", ("replace", "-", "--block", "abc.9", "--note", "n"), line_view())
    got["application delete"] = ("application.py", ("delete", "-", "--heading", "abc.0", "--line", "abc.9"),
                                 line_view())
    broken = broken_view()
    head = next(b for b, n in appline.blocks(broken).items() if n.get("heading") == "3")
    got["application mend"] = ("application.py", ("mend", "-", "--heading", head), broken)
    return got


def _digest(done) -> str:
    said = "%d\n%s\n%s" % (done.returncode, done.stdout, done.stderr)
    return "%d %s" % (done.returncode, hashlib.sha256(said.encode()).hexdigest()[:16])


def digests() -> dict:
    out = {}
    for name, (script, words, stdin) in at_files().items():
        out[name] = _digest(run(script, *words, stdin=stdin))
    with tempfile.TemporaryDirectory() as d:
        graph = load()
        view, _ = view_of(graph, "attenuation", edit=lambda md: md.replace(
            "A settled entry acts silently.", "A settled entry acts silently. It needs [assent](#mq2x81a0kfd.999)."))
        for name, words in (("attenuation", view), ("canon", outline_of(graph, "canon", "new"))):
            with open(os.path.join(d, name + ".xml"), "w", encoding="utf-8") as fh:
                fh.write(words)
        done = run("relink.py", fixture("valid"), "--outlines", d, "--dangling")
        out["relink"] = _digest(done)
    return out


#: exit and digest of the exit, stdout and stderr of each act, taken from the tools as they were before the switch
BEFORE = {
    "glossary insert": "0 82d2f02d082b569d",
    "glossary replace": "0 763ca73f3dfd1f89",
    "glossary delete": "0 73ba2a02bd05afa7",
    "term insert": "0 6f58cac19177d291",
    "term delete": "0 07db3fa595c8361b",
    "case insert": "0 cc0c45331ca576a3",
    "case delete": "0 f30303e93b4cc709",
    "lineage replace": "0 c61c616ab0d28cc6",
    "incoming first": "0 db66731eb786ca99",
    "incoming insert": "0 93391897b4691db8",
    "thesis replace": "0 24afaba21e0279f5",
    "thesis replace words": "0 58a0649bdb6ecebf",
    "thesis headline": "0 65e0fc0f334b0bb9",
    "hinge amend": "0 f899835605e4dd95",
    "words replace": "0 4fba2be46795f02e",
    "words replace markdown": "0 00518f8865c653a7",
    "link repoint": "0 50f28d8a67677c60",
    "note insert": "0 5691ccfe4ce81411",
    "note delete": "0 8181ee1cb5849a42",
    "work join": "0 3e69ca7f428adfca",
    "incoming delete": "0 2a26d285057c50b8",
    "application insert": "0 04420e9bf79006bb",
    "application replace": "0 18f643ba600c26a5",
    "application delete": "0 000421769acdb807",
    "application mend": "0 922d7dd1e8c86fa5",
    "relink": "0 b34dfb22b60def2a",
}


class AtFiles(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        h = kit.home(self)
        record.set_made_up(h, "files")

    def test_every_act_prints_what_it_printed(self):
        got = digests()
        self.assertEqual(got, BEFORE)
        self.assertEqual({tuple(n.split()[:2]) for n in got if n.split()[0] not in ("application", "relink")},
                         set(acts()))


if __name__ == "__main__":
    unittest.main()
