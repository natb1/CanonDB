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
        # no ERROR, and the notebook not read whole: its own exit
        self.assertEqual(done.returncode, 3, done.stdout)
        self.assertIn("partial: the notebook was not read whole; 1 tab(s) the document lists "
                      "were not read: canon", done.stdout)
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

    def test_in_thread_its_end_is_owed(self):
        def mutate(d):
            root = q(d, "ti-esti")
            root["state"] = "in thread"
            root["hinge"]["end"] = ""
            root["hinge"]["method"] = ""
        found = spec.run(rewrite("valid", mutate))
        self.assertFalse(spec.errors(found), [f.line() for f in spec.errors(found)])
        owed = by(found, "end-stated", spec.OWED)
        self.assertEqual(len(owed), 1)
        self.assertIn("holds no answer of record yet", owed[0].message)

    def test_what_stands_beneath_its_one_root_unraised_is_owed_and_the_count_with_it(self):
        found = spec.run(rewrite("valid", self.unanswered("in thread")))
        self.assertFalse(spec.errors(found), [f.line() for f in spec.errors(found)])
        owed = [f for f in by(found, "one-root", spec.OWED) if f.question]
        self.assertEqual(sorted(f.question for f in owed), ["canon", "party"])
        counts = [f for f in by(found, "one-root") if f.question is None]
        self.assertEqual([f.severity for f in counts], [spec.OWED])

    def test_two_roots_owe_nothing_whether_answered_or_not(self):
        """A second root-kind question with no answer excuses nothing."""
        for state in ("in thread", "landed"):
            with self.subTest(first_root=state):
                self.two_roots(state)

    def two_roots(self, state):
        def mutate(d):
            self.unanswered(state)(d)
            extra = json.loads(json.dumps(q(d, "attenuation")))
            extra.update(id="second-root", tab="tab-77", body="body-77", kind="root",
                         state="in thread", theses=[], definitions=[])
            d["questions"].append(extra)
        found = spec.run(rewrite("valid", mutate))
        self.assertFalse(by(found, "one-root", spec.OWED), [f.line() for f in found])
        counts = [f for f in by(found, "one-root") if f.question is None]
        self.assertEqual([f.severity for f in counts], [spec.ERROR])
        self.assertFalse(by(found, "end-stated", spec.OWED))
        self.assertTrue(by(found, "end-stated", spec.ERROR))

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
        self.assertEqual(f["key"], spec.reading_key("canon", "grade", f["part"], f["hash"],
                                                    f["senses"]))
        self.assertEqual([x["tab"] for x in f["senses"]], ["attenuation"])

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
        self.assertIn("stood ERROR reach", worse.stdout)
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


def mutated(where, name, mutate, source="invalid-reach"):
    with open(fixture(source), encoding="utf-8") as fh:
        data = json.load(fh)
    mutate(data)
    return write(where, name, data)


class ReviewTest(Scratch):
    """The faults a review of the first build found, each held."""

    def setUp(self):
        super().setUp()
        self.file = os.path.join(self.dir, "readings.json")

    def test_a_second_use_alike_to_one_that_stood_is_new(self):
        """B1: a note added that uses the same word as one that stood gives
        a message alike to it; by its key it is new, and fails."""
        def one(d):
            q(d, "canon")["notes"] = [{"section": "thesis", "body": "A grade is said."}]

        def two(d):
            one(d)
            q(d, "canon")["notes"].append({"section": "thesis", "body": "A grade again."})
        before = run("check.py", mutated(self.dir, "one.json", one, "valid"), "--json",
                     "--no-readings")
        saved = os.path.join(self.dir, "before.json")
        with open(saved, "w", encoding="utf-8") as fh:
            fh.write(before.stdout)
        after = mutated(self.dir, "after.json", two, "valid")
        messages = [f.message for f in spec.run(model.load(after), only=["reach"])]
        self.assertEqual(len(set(messages)), 1)  # alike in words, two uses
        done = run("check.py", after, "--since", saved, "--no-readings")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("1 new (1 errors), 1 stood before (1 errors)", done.stdout)

    def test_an_edit_of_a_block_holding_a_standing_use_re_keys_it_and_passes(self):
        """N2: the use stood; its block was edited; it stands re-keyed, and a
        second use beyond those that stood is new."""
        def once(d):
            q(d, "canon")["notes"] = [{"section": "thesis", "body": "A grade is said."}]
        saved = os.path.join(self.dir, "before.json")
        with open(saved, "w", encoding="utf-8") as fh:
            fh.write(run("check.py", mutated(self.dir, "a.json", once, "valid"), "--json",
                         "--no-readings").stdout)

        def edited(d):
            q(d, "canon")["notes"] = [{"section": "thesis", "body": "A grade is said, twice: grade."}]
        done = run("check.py", mutated(self.dir, "b.json", edited, "valid"), "--since", saved,
                   "--no-readings")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("stood (re-keyed) ERROR reach", done.stdout)
        self.assertIn("0 new (0 errors), 1 stood before (1 errors), 0 gone", done.stdout)

        def more(d):
            edited(d)
            q(d, "canon")["notes"].append({"section": "thesis", "body": "Another grade."})
        done = run("check.py", mutated(self.dir, "c.json", more, "valid"), "--since", saved,
                   "--no-readings")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("1 new (1 errors), 1 stood before (1 errors), 0 gone", done.stdout)

    def test_findings_of_other_checks_are_counted(self):
        """B1: two findings alike where one stood: one of them is new."""
        def one(d):
            q(d, "canon")["theses"][0]["terms"][0]["to"] = "nowhere"
        saved = os.path.join(self.dir, "before.json")
        with open(saved, "w", encoding="utf-8") as fh:
            fh.write(run("check.py", mutated(self.dir, "one.json", one, "valid"),
                         "--json", "--no-readings").stdout)

        def two(d):
            one(d)
            terms = q(d, "canon")["theses"][0]["terms"]
            terms.append(dict(terms[0], anchors=list(terms[0]["anchors"])))
        done = run("check.py", mutated(self.dir, "two.json", two, "valid"), "--since", saved,
                   "--no-readings", "--only", "term-target")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("1 new (1 errors), 1 stood before (1 errors)", done.stdout)

    def test_a_reading_falls_when_the_definition_it_was_read_against_changes(self):
        """L1: the defining side is in the key."""
        graph = fixture("invalid-reach")
        key = readings.uses(model.load(graph))[0].detail["key"]
        run("reach.py", "add", "--graph", graph, "--key", key, "--verdict", "ordinary",
            "--by", "a reader", "--reason", "Plain.", "--file", self.file)
        self.assertEqual(run("check.py", graph, "--readings", self.file).returncode, 0)

        def rewritten(d):
            q(d, "attenuation")["definitions"][0]["body"] = "Another sense altogether."
        self.assertEqual(run("check.py", mutated(self.dir, "a.json", rewritten),
                             "--readings", self.file).returncode, 1)

        def second(d):
            q(d, "party")["definitions"] = [{"word": "grade", "body": "A second sense."}]
        done = run("check.py", mutated(self.dir, "b.json", second), "--readings", self.file,
                   "--only", "reach")
        self.assertIn("has not been read", done.stdout)

    def test_an_answer_with_a_second_use_beside_a_title_s_words_is_kept(self):
        """L2: the answer holds the term's title, and the word once more."""
        def mutate(d):
            thesis = q(d, "canon")["theses"][0]
            thesis["terms"][0]["title"] = "The grade held down"
            thesis["text"] += " The grade held down is one thing; its grade later another."
        found = [f for f in spec.run(mutated_graph(mutate), only=["reach"])
                 if f.question == "canon" and f.detail["word"] == "grade"]
        parts = sorted(f.detail["part"] for f in found if not f.detail["part"].startswith("≡"))
        self.assertEqual(len(parts), 2, parts)
        self.assertIn("an answer", parts)

    def test_a_note_read_as_the_term_still_waits_and_says_so(self):
        """L5: a term reading on a use in a pending note waits, said; an
        ordinary one is read."""
        def mutate(d):
            q(d, "canon")["notes"] = [
                {"section": "thesis", "body": "pending: the grade is to be said here"}]
        graph = mutated(self.dir, "p.json", mutate, "valid")
        f = readings.uses(model.load(graph))[0]
        found = spec.run(model.load(graph), only=["reach"], readings={
            f.detail["key"]: {"key": f.detail["key"], "verdict": "term", "by": "a reader",
                              "at": "2030-01-02T03:04:05Z", "reason": "Defined."}})
        self.assertEqual(found[0].severity, spec.WAIT)
        self.assertIn("read as the defined sense by a reader", found[0].message)
        self.assertIn("falls due when the note is applied", found[0].message)
        found = spec.run(model.load(graph), only=["reach"], readings={
            f.detail["key"]: {"key": f.detail["key"], "verdict": "ordinary"}})
        self.assertEqual(found[0].severity, spec.READ)

    def test_a_word_that_only_begins_with_pending_is_no_pending_note(self):
        """L6."""
        def mutate(d):
            q(d, "canon")["notes"] = [
                {"section": "thesis", "body": "Pendingness aside, the grade is lower."},
                {"section": "thesis", "body": "pending: the grade is to be said."},
                {"section": "thesis", "body": "Pending the merge, a grade waits."}]
        graph = mutated_graph(mutate)
        severities = [f.severity for f in spec.run(graph, only=["reach"])
                      if f.question == "canon" and f.detail["part"] == "a note"]
        self.assertEqual(sorted(severities), [spec.ERROR, spec.WAIT, spec.WAIT])
        self.assertEqual(len(spec.run(graph, only=["dictation-pending"])), 2)

    def test_a_scoped_read_missing_tabs_exits_zero(self):
        """L7: only a read without a scope is short."""
        def mutate(d):
            d["scope"] = ["canon"]
            d["unread"] = [{"name": "elsewhere"}]
        done = run("check.py", mutated(self.dir, "s.json", mutate, "valid"), "--no-readings")
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_take_resolves_by_key_then_by_hash_and_says_every_failure(self):
        """L4: two uses sharing question, word and part are told apart by
        key or by hash; a reply names every item it could not resolve."""
        def mutate(d):
            q(d, "canon")["notes"] = [
                {"section": "thesis", "body": "A grade is said here."},
                {"section": "thesis", "body": "And a grade again, otherwise."}]
        graph = mutated(self.dir, "two.json", mutate)
        handed = os.path.join(self.dir, "handed.json")
        done = run("reach.py", "unread", graph, "-o", handed, "--file", self.file)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(handed, encoding="utf-8") as fh:
            items = json.load(fh)
        self.assertEqual(len(items), 3)
        self.assertTrue(all(i["definitions"][0]["tab"] == "attenuation" for i in items))
        self.assertTrue(all(i["block"] for i in items))
        reply = [dict(i, verdict="ordinary", reason="Plain.") for i in items]
        reply[1] = {"question": "canon", "word": "grade", "hash": items[1]["hash"],
                    "verdict": "ordinary", "reason": "Plain."}
        bad = reply + [{"question": "canon", "word": "grade", "where": "a note",
                        "verdict": "ordinary", "reason": "Plain."},
                       dict(reply[0], verdict="Ordinary")]
        source = write(self.dir, "bad.json", bad)
        done = run("reach.py", "take", source, "--graph", graph, "--by", "a reader",
                   "--file", self.file)
        self.assertEqual(done.returncode, 1)
        self.assertIn("item 4", done.stderr)
        self.assertIn("neither of the two verdicts, ordinary and term", done.stderr)
        source = write(self.dir, "good.json", reply)
        done = run("reach.py", "take", source, "--graph", graph, "--by", "a reader",
                   "--file", self.file)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(readings.load(self.file)), 3)

    def test_a_readings_file_of_no_objects_is_refused_cleanly(self):
        """L8."""
        write(self.dir, "readings.json", {"readings": ["not a reading"]})
        done = run("reach.py", "list", "--file", self.file)
        self.assertEqual(done.returncode, 1)
        self.assertIn("REFUSED", done.stderr)
        self.assertNotIn("Traceback", done.stderr)


def mutated_graph(mutate, source="invalid-reach"):
    return rewrite(source, mutate)


if __name__ == "__main__":
    unittest.main()
