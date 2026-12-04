"""What the check throws as an ERROR is a fault; the rest is said below it.

A tab the read did not take, a root not yet answered, a definition used
below its tab, a word standing only in a pending note, a use already read
as the plain word: each is said, at its own severity, and none counts among
the errors. Every text here is invented, on the fixture notebook.
"""

import json
import os
import shutil
import tempfile
import unittest

from hypo import model, readings, spec
from support import fixture, rewrite, run
from test_cli import document


def by(findings, check, severity=None):
    return [f for f in findings if f.check == check
            and (severity is None or f.severity == severity)]


def q(data, qid):
    return next(x for x in data["questions"] if x["id"] == qid)


def write(where, name, data):
    path = os.path.join(where, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    return path


class Scratch(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)


class PartialReadTest(Scratch):
    """A read with no scope that lacks a tab the document lists."""

    def setUp(self):
        super().setUp()
        self.manifest, self.tabs = document(self.dir)
        self.out = os.path.join(self.dir, "graph.json")

    def drop(self, *names):
        for name in names:
            os.unlink(os.path.join(self.tabs, name + ".md"))

    def test_the_tabs_not_read_are_recorded_and_said(self):
        self.drop("canon")
        done = run("read.py", self.manifest, self.tabs, "-o", self.out, cwd=self.dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("partial: 1 tab(s) the document lists were not read: canon", done.stdout)
        graph = model.load(self.out)
        self.assertEqual([u.name for u in graph.unread], ["canon"])
        self.assertFalse(graph.partial)
        self.assertTrue(graph.incomplete)
        # attenuation's header list names canon among its raisers
        self.assertEqual(graph.unread[0].raises, ["attenuation"])

    def test_a_term_to_a_tab_not_read_waits_on_it(self):
        self.drop("canon")
        run("read.py", self.manifest, self.tabs, "-o", self.out, cwd=self.dir)
        done = run("check.py", self.out, "--no-readings")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("partial: 1 tab(s) the document lists were not read: canon", done.stdout)
        self.assertIn("WAIT  term-target", done.stdout)
        self.assertIn("waits on 'canon', whose tab was not read", done.stdout)
        self.assertNotIn("ERROR", done.stdout)
        self.assertIn("1 waiting", done.stdout)

    def test_a_question_whose_raiser_was_not_read_waits(self):
        """canon and party are raised by ti-esti alone, whose tab was not
        read: nothing read raises them, and that waits on ti-esti."""
        self.drop("ti-esti")
        run("read.py", self.manifest, self.tabs, "-o", self.out, cwd=self.dir)
        found = spec.run(model.load(self.out))
        self.assertFalse(spec.errors(found), [f.line() for f in spec.errors(found)])
        waits = by(found, "one-root", spec.WAIT)
        self.assertTrue(waits)
        for f in waits:
            self.assertIn("ti-esti", f.detail["waits_on"])

    def test_a_name_outside_ascii_is_recorded_and_said(self):
        with open(self.manifest, encoding="utf-8") as fh:
            manifest = json.load(fh)
        manifest["value"]["tabs"]["tab-99"] = {"name": "ἀρχή", "order": "a1",
                                               "subtabOf": "tab-01"}
        write(self.dir, "manifest.json", manifest)
        done = run("read.py", self.manifest, self.tabs, "-o", self.out, cwd=self.dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("ἀρχή", done.stdout)
        with open(self.out, encoding="utf-8") as fh:
            self.assertIn("ἀρχή", fh.read())  # written as itself, not escaped
        self.assertEqual([u.name for u in model.load(self.out).unread], ["ἀρχή"])
        shown = run("check.py", self.out, "--no-readings")
        self.assertIn("were not read: ἀρχή", shown.stdout)

    def test_a_scoped_read_records_what_lies_outside_it_and_stays_quiet(self):
        for name in ("party", "attenuation", "plato"):
            self.drop(name)
        done = run("read.py", self.manifest, self.tabs, "-o", self.out, "--scope", "canon",
                   cwd=self.dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        graph = model.load(self.out)
        self.assertEqual(sorted(u.name for u in graph.unread),
                         ["attenuation", "party", "plato"])
        checked = run("check.py", self.out, "--no-readings")
        self.assertEqual(checked.returncode, 0, checked.stdout)
        self.assertIn("partial: scoped, and 3 tab(s)", checked.stdout)
        self.assertNotIn("term-target", checked.stdout)  # today's quiet, kept


class WaitTest(unittest.TestCase):
    def test_a_term_to_a_tab_no_list_names_is_still_an_error(self):
        def mutate(d):
            q(d, "canon")["theses"][0]["terms"][0]["to"] = "nowhere"
            d["unread"] = [{"name": "ἀρχή"}]
        found = spec.run(rewrite("valid", mutate), only=["term-target"])
        self.assertEqual([f.severity for f in found], [spec.ERROR])
        self.assertIn("which is no question", found[0].message)

    def test_a_term_to_an_unread_tab_outside_ascii_waits_on_it(self):
        def mutate(d):
            q(d, "canon")["theses"][0]["terms"][0]["to"] = "ἀρχή"
            d["unread"] = [{"name": "ἀρχή"}]
        found = spec.run(rewrite("valid", mutate), only=["term-target"])
        self.assertEqual([f.severity for f in found], [spec.WAIT])
        self.assertEqual(found[0].detail["waits_on"], ["ἀρχή"])

    def test_a_wait_is_no_error_and_exits_zero(self):
        def mutate(d):
            q(d, "canon")["theses"][0]["terms"][0]["to"] = "elsewhere"
            d["unread"] = [{"name": "elsewhere"}]
        graph = rewrite("valid", mutate)
        self.assertFalse(spec.errors(spec.run(graph)))


class UnansweredRootTest(unittest.TestCase):
    """A root put and not yet answered: its end, and what stands beneath it
    unraised, are owed, not faults; answered, they are errors as before."""

    @staticmethod
    def unanswered(state):
        def mutate(d):
            root = q(d, "ti-esti")
            root["state"] = state
            root["hinge"]["end"] = ""
            root["hinge"]["method"] = ""
            root["theses"][0]["terms"] = []
        return mutate

    def test_in_thread_it_is_owed(self):
        found = spec.run(rewrite("valid", self.unanswered("in thread")))
        self.assertFalse(spec.errors(found), [f.line() for f in spec.errors(found)])
        self.assertTrue(by(found, "end-stated", spec.OWED))
        owed = by(found, "one-root", spec.OWED)
        self.assertTrue(owed)
        self.assertTrue(all("holds no answer of record yet" in f.message for f in owed))

    def test_landed_it_is_an_error_as_before(self):
        found = spec.run(rewrite("valid", self.unanswered("landed")))
        self.assertTrue(by(found, "end-stated", spec.ERROR))
        self.assertTrue(by(found, "one-root", spec.ERROR))
        self.assertFalse(by(found, "one-root", spec.OWED))


#: an invented process word, defined on the root and used only below it
WORD = "handover"


class AnchoredBelowTest(unittest.TestCase):
    def graph(self, used_in=("canon", "party"), body="How work passes from one side to "
              "the other at the end of an entry."):
        def mutate(d):
            q(d, "ti-esti")["definitions"].append({"word": WORD, "body": body})
            for qid in used_in:
                thesis = q(d, qid)["theses"][0]
                thesis["text"] += " Each %s is written down." % WORD
        return rewrite("valid", mutate)

    def test_a_definition_on_an_ancestor_used_by_two_descendants_is_no_error(self):
        found = spec.run(self.graph(), only=["definition-anchorable"])
        self.assertEqual([f.severity for f in found], [spec.NOTE])
        self.assertIn("canon, party", found[0].message)

    def test_used_by_nothing_that_reaches_it_it_is_an_error(self):
        found = spec.run(self.graph(used_in=()), only=["definition-anchorable"])
        self.assertEqual([f.severity for f in found], [spec.ERROR])

    def test_used_only_by_a_tab_that_does_not_reach_it_it_is_an_error(self):
        """plato is no descendant of canon: a word there does not anchor
        canon's entry."""
        def mutate(d):
            q(d, "canon")["definitions"].append({"word": WORD, "body": "Invented."})
            q(d, "plato")["theses"][0]["text"] += " A %s is named." % WORD
        found = spec.run(rewrite("valid", mutate), only=["definition-anchorable"])
        self.assertEqual([f.severity for f in found], [spec.ERROR])

    def test_the_entry_s_own_words_are_read_from_its_own_tab(self):
        """grade is fixed on attenuation, below the root: the root's entry
        that uses it is out of reach, as before."""
        graph = self.graph(body="How the grade of an entry passes on.")
        found = [f for f in spec.run(graph, only=["reach"]) if f.question == "ti-esti"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].severity, spec.ERROR)
        self.assertEqual(found[0].detail["part"], "≡ %s" % WORD)

    def test_over_a_scope_a_tab_below_not_read_is_waited_on(self):
        def mutate(d):
            q(d, "canon")["definitions"].append({"word": WORD, "body": "Invented."})
            d["questions"] = [x for x in d["questions"] if x["id"] in ("ti-esti", "canon")]
            d["scope"] = ["canon"]
        found = spec.run(rewrite("valid", mutate), only=["definition-anchorable"])
        self.assertEqual([f.severity for f in found], [spec.WAIT])
        self.assertIn("attenuation", found[0].detail["waits_on"])


class PendingNoteTest(unittest.TestCase):
    def test_a_word_out_of_reach_only_in_a_pending_note_waits(self):
        def mutate(d):
            q(d, "canon")["notes"] = [
                {"section": "thesis", "body": "pending: the grade of an entry is to be said here"}]
        found = spec.run(rewrite("valid", mutate), only=["reach"])
        canon = [f for f in found if f.question == "canon" and f.detail["part"] == "a note"]
        self.assertEqual([f.severity for f in canon], [spec.WAIT])
        self.assertIn("pending note", canon[0].message)

    def test_the_same_word_in_a_note_not_pending_is_an_error(self):
        def mutate(d):
            q(d, "canon")["notes"] = [
                {"section": "thesis", "body": "pending: the grade of an entry is to be said here"},
                {"section": "thesis", "body": "The grade is lower until it is marked."}]
        found = spec.run(rewrite("valid", mutate), only=["reach"])
        notes = sorted(f.severity for f in found if f.question == "canon"
                       and f.detail["part"] == "a note")
        self.assertEqual(notes, [spec.ERROR, spec.WAIT])

    def test_an_import_used_only_in_a_pending_note_waits_on_the_note(self):
        def mutate(d):
            q(d, "plato")["definitions"] = [{"word": "aporia", "body": "Being at a loss."}]
            q(d, "canon")["definitions"].append(
                {"word": "aporia", "body": "", "tradition": {"to": "plato"}})
            q(d, "canon")["notes"] = [
                {"section": "thesis", "body": "pending: where the entry ends in aporia"}]
        found = [f for f in spec.run(rewrite("valid", mutate), only=["definition-anchorable"])
                 if f.question == "canon"]
        self.assertEqual([f.severity for f in found], [spec.WAIT])


class OneUseTest(unittest.TestCase):
    def test_a_note_and_the_note_on_a_citation_are_one_use(self):
        words = "the grade of the opening move is asked first"

        def mutate(d):
            root = q(d, "ti-esti")
            root["theses"][0]["traditions"][0]["note"] = words
            root["notes"] = [{"section": "thesis", "body": words}]
        found = [f for f in spec.run(rewrite("valid", mutate), only=["reach"])
                 if f.question == "ti-esti"]
        self.assertEqual(len(found), 1, [f.line() for f in found])
        self.assertEqual(found[0].detail["part"], "the note on plato")

    def test_a_headline_said_again_in_its_answer_is_one_use(self):
        def mutate(d):
            thesis = q(d, "canon")["theses"][0]
            thesis["title"] = "The grade waits on assent"
            thesis["text"] = "The grade waits on assent. " + thesis["text"]
        found = [f for f in spec.run(rewrite("valid", mutate), only=["reach"])
                 if f.question == "canon" and f.detail["word"] == "grade"]
        self.assertEqual(len(found), 1, [f.line() for f in found])
        self.assertEqual(found[0].detail["part"], "an answer")


class ReadingTest(Scratch):
    """A use read as the plain word is no finding; one read as the term is
    an error that says so; one not read says it has not been."""

    def setUp(self):
        super().setUp()
        self.graph = fixture("invalid-reach")
        self.file = os.path.join(self.dir, "readings.json")

    def key(self):
        found = readings.uses(model.load(self.graph))
        self.assertEqual(len(found), 1)
        return found[0].detail["key"]

    def test_not_read_it_says_so(self):
        done = run("check.py", self.graph, "--no-readings")
        self.assertEqual(done.returncode, 1)
        self.assertIn("this use has not been read", done.stdout)

    def test_the_json_carries_the_block_and_its_hash(self):
        done = run("check.py", self.graph, "--json", "--no-readings")
        f = json.loads(done.stdout)["findings"][0]
        self.assertEqual(f["hash"], spec.block_hash(f["block"]))
        self.assertEqual(f["key"], spec.reading_key("canon", "grade", f["part"], f["hash"]))

    def test_read_as_ordinary_it_is_counted_and_not_thrown(self):
        done = run("reach.py", "add", "--graph", self.graph, "--key", self.key(),
                   "--verdict", "ordinary", "--by", "a reader", "--reason",
                   "The plain word for a level.", "--at", "2030-01-02T03:04:05Z",
                   "--file", self.file)
        self.assertEqual(done.returncode, 0, done.stderr)
        checked = run("check.py", self.graph, "--readings", self.file)
        self.assertEqual(checked.returncode, 0, checked.stdout)
        self.assertNotIn("ERROR", checked.stdout)
        self.assertIn("1 reach uses read as ordinary", checked.stdout)

    def test_read_as_the_term_it_stays_an_error(self):
        run("reach.py", "add", "--graph", self.graph, "--key", self.key(), "--verdict", "term",
            "--by", "a reader", "--reason", "The defined sense.", "--file", self.file)
        checked = run("check.py", self.graph, "--readings", self.file)
        self.assertEqual(checked.returncode, 1)
        self.assertIn("read as the defined sense by a reader", checked.stdout)

    def test_a_changed_block_is_read_again(self):
        run("reach.py", "add", "--graph", self.graph, "--key", self.key(), "--verdict",
            "ordinary", "--by", "a reader", "--reason", "Plain.", "--file", self.file)

        def mutate(d):
            entry = q(d, "canon")["definitions"][0]
            entry["body"] = entry["body"].replace("lower", "lower still")
        changed = os.path.join(self.dir, "changed.json")
        with open(self.graph, encoding="utf-8") as fh:
            data = json.load(fh)
        mutate(data)
        write(self.dir, "changed.json", data)
        checked = run("check.py", changed, "--readings", self.file)
        self.assertEqual(checked.returncode, 1)
        self.assertIn("has not been read", checked.stdout)
        listed = run("reach.py", "list", "--graph", changed, "--file", self.file)
        self.assertIn("[gone]", listed.stdout)
        self.assertIn("unread", listed.stdout)
        pruned = run("reach.py", "prune", "--graph", changed, "--file", self.file)
        self.assertIn("pruned: canon 'grade'", pruned.stdout)
        self.assertEqual(readings.load(self.file), [])

    def test_a_key_no_finding_has_is_refused(self):
        done = run("reach.py", "add", "--graph", self.graph, "--key", "0" * 16, "--verdict",
                   "ordinary", "--by", "a reader", "--reason", "Plain.", "--file", self.file)
        self.assertEqual(done.returncode, 1)
        self.assertFalse(os.path.exists(self.file))

    def test_a_reason_of_more_than_one_line_is_refused(self):
        done = run("reach.py", "add", "--graph", self.graph, "--key", self.key(), "--verdict",
                   "ordinary", "--by", "a reader", "--reason", "One.\nTwo.", "--file", self.file)
        self.assertEqual(done.returncode, 1)

    def test_a_reader_s_file_is_taken_whole_or_not_at_all(self):
        good = {"question": "canon", "word": "grade", "where": "≡ assent",
                "verdict": "ordinary", "reason": "The plain word."}
        source = write(self.dir, "read.json", [good, dict(good, question="party")])
        done = run("reach.py", "take", source, "--graph", self.graph, "--by", "a reader",
                   "--file", self.file)
        self.assertEqual(done.returncode, 1)
        self.assertIn("item 2", done.stderr)
        self.assertFalse(os.path.exists(self.file))
        source = write(self.dir, "read.json", [good])
        done = run("reach.py", "take", source, "--graph", self.graph, "--by", "a reader",
                   "--file", self.file)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(readings.load(self.file)[0]["key"], self.key())
        self.assertEqual(run("check.py", self.graph, "--readings", self.file).returncode, 0)

    def test_a_reader_s_file_naming_a_finding_twice_over_is_refused(self):
        """Two uses of the word on one tab: a reading that names no part
        cannot say which it read."""
        def mutate(d):
            q(d, "canon")["notes"] = [{"section": "thesis", "body": "A grade is said here."}]
        with open(self.graph, encoding="utf-8") as fh:
            data = json.load(fh)
        mutate(data)
        graph = write(self.dir, "two.json", data)
        source = write(self.dir, "read.json", [{"question": "canon", "word": "grade",
                                                "verdict": "term", "reason": "Defined."}])
        done = run("reach.py", "take", source, "--graph", graph, "--by", "a reader",
                   "--file", self.file)
        self.assertEqual(done.returncode, 1)
        self.assertIn("names 2 reach findings", done.stderr)


class SinceTest(Scratch):
    def test_only_what_is_new_is_printed_and_only_a_new_error_fails(self):
        before = run("check.py", fixture("invalid-reach"), "--json", "--no-readings")
        saved = os.path.join(self.dir, "before.json")
        with open(saved, "w", encoding="utf-8") as fh:
            fh.write(before.stdout)
        same = run("check.py", fixture("invalid-reach"), "--since", saved, "--no-readings")
        self.assertEqual(same.returncode, 0, same.stdout)
        self.assertIn("0 new (0 errors), 1 stood before (1 errors), 0 gone", same.stdout)

        def mutate(d):
            q(d, "canon")["theses"][0]["terms"][0]["to"] = "nowhere"
        with open(fixture("invalid-reach"), encoding="utf-8") as fh:
            data = json.load(fh)
        mutate(data)
        after = write(self.dir, "after.json", data)
        worse = run("check.py", after, "--since", saved, "--no-readings")
        self.assertEqual(worse.returncode, 1)
        self.assertIn("term-target", worse.stdout)
        self.assertNotIn("reach ", worse.stdout)
        mended = run("check.py", fixture("valid"), "--since", saved, "--no-readings")
        self.assertEqual(mended.returncode, 0)
        self.assertIn("1 gone", mended.stdout)

    def test_a_file_that_is_no_check_output_is_refused(self):
        bad = write(self.dir, "bad.json", {"nothing": 1})
        done = run("check.py", fixture("valid"), "--since", bad)
        self.assertEqual(done.returncode, 1)


class PartialGraphToolsTest(Scratch):
    """What installs a brief or stamps predictions from a graph refuses one
    read for a scope, and says loudly of one that did not read every tab."""

    def graph(self, **extra):
        with open(fixture("valid"), encoding="utf-8") as fh:
            data = json.load(fh)
        data.update(extra)
        return write(self.dir, "graph.json", data)

    def test_a_stamp_over_a_scoped_graph_is_refused(self):
        done = run("predictions.py", "stamp", self.graph(scope=["canon"]),
                   "--at", "2030-01-02T03:04:05Z", cwd=self.dir)
        self.assertEqual(done.returncode, 1)
        self.assertIn("read for canon alone", done.stderr)

    def test_a_stamp_over_a_graph_missing_a_tab_says_so(self):
        done = run("predictions.py", "stamp", self.graph(unread=[{"name": "ἀρχή"}]),
                   "--at", "2030-01-02T03:04:05Z", cwd=self.dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("PARTIAL:", done.stderr)
        self.assertIn("ἀρχή", done.stderr)

    def test_a_brief_from_a_scoped_graph_is_not_installed(self):
        done = run("brief.py", "install", self.graph(scope=["canon"]), "--line", "canon",
                   cwd=self.dir)
        self.assertEqual(done.returncode, 1)
        self.assertIn("read for canon alone", done.stderr)


if __name__ == "__main__":
    unittest.main()
