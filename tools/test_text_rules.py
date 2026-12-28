"""The store's ground rules and departures: the nine rules by the sentences that carry them, the ninth equal to
today's but for the places marked here, and every departure naming a rule that the other text has."""
import os
import re
import unittest

import test_text_store as S

STORE = os.path.join(S.ROOT, S.OH, "store")
OLD = os.path.join(S.ROOT, S.OH, "parts", "ground-rules.md")


def flat(text):
    return re.sub(r"\s+", " ", text)


def text_of(*path):
    with open(os.path.join(*path), encoding="utf-8") as fh:
        return fh.read()


def rules_of(text) -> dict:
    """{number: words} of a text's numbered rules, each on one line."""
    body = text[text.index("## Ground rules"):]
    starts = [(int(m[1]), m.start()) for m in re.finditer(r"^(\d+)\. \*\*", body, re.M)]
    ends = [at for _, at in starts[1:]] + [len(body)]
    return {n: flat(body[at:end]).strip() for (n, at), end in zip(starts, ends)}


#: rule 9: (today's words, the store's), each once; what is outside them is today's, "the principal" now the user
MARKED = (
    ("Such a fact is kept only in the private places the sitting already uses: the notebook, the page and its store, "
     "the line doc, the sitting's `$SCRATCH`, the brief's directory under the config home (`tools/brief.py where`), "
     "the destination `tools/persist.py backup` is configured with, which it refuses unless it is private to the "
     "user's account, and a project's own private repository only where a standing rule already places such a record "
     "there (an observation, by ground rule 4; a figure of the ledger, in that project's own repository and thread). "
     "Whether a private repository may hold more is the user's to decide.",
     "Such a fact is kept in the store, and in a project's own private repository only where a standing rule already "
     "places such a record there (an observation, by ground rule 4; a figure of the ledger, in that project's own "
     "repository and thread). Whether a private repository may hold more is the user's to decide. Besides these it "
     "stands on the page, which is made from the store and which only the user reads; in a file of the sitting's "
     "`$SCRATCH`, only on its way in, until the store holds it; and in the copies made for recovery, of the store by "
     "`principal backup`, of `$SCRATCH` by the destination `tools/persist.py backup` is configured with, which it "
     "refuses unless it is private to the user's account."),
    ("nothing else of the served root is. It never goes",
     "nothing else of the served root is. It never stands in a command line, in a job's text or anything else on the "
     "board, or in a commit but that private repository's own: a command names the file that holds it. It never goes"),
    ("a document other than the notebook and the line doc, or an artifact",
     "a document, the frozen notebook among them, or an artifact"),
    ("A helper that reads or writes the notebook, the page, the board or the line doc is doing",
     "A helper that reads or writes the store is doing"),
    ("(**Attenuation**)", "(`attenuation.md`)"),
)

#: rule 9 narrowed past the user's word
NARROWED = re.compile(r"the store alone|[Nn]o repository is a place")

#: a number of questions that the user sets, or that is spent
NUMBER = re.compile(r"number the user sets|user sets how many|number (?:set|spent)\b|questions spent|principle is counted|"
                    r"counted as it is put")

#: the sentences that carry each rule
KEY = {
    1: ("**One session speaks.**", 'claude --bg --name <name> --agent principal:interviewer -- "/principal:office-hours"',
        "No helper asks the user anything: what a helper needs of the user it hands back, and the speaker raises it."),
    2: ("**It writes its own rows and never the user's side.**", "written by `principal write`",
        "Every write to the user's side goes to the recorder as a file of ops, through a job on the board",
        "The recorder's write lands first, and then the speaker writes the row of its own that names its seq.",
        "it is never written, and this text alone keeps the speaker from reading it.",
        "The sitting opens no document of its own."),
    3: ("**Everything that must outlive the sitting is in the store, by the seq it was acked with.**",
        "Nothing is kept in a file, in a page body or in the session's memory alone"),
    4: ("**An act is one of four kinds: to do, to observe, to ask, to grant.**",
        "Every act is put to the user as the next action, save an office item the Rule gives the session to run",
        "A question of principle is ranked with every other act, and the user skips what is not wanted",
        "how many questions a sitting may spend is never asked, and no number is set or counted", "and never on the board"),
    5: ("**A share is computed; an act's weight is judgment.**", "principal reading shares",
        "each is said to be judgment where it is said.",
        "Before an act is put, what the user is expected to choose is sealed"),
    6: ("**What is unsure in the ranking is a question.**", "is not settled by the speaker"),
    7: ("**Tiers.**", "never left to inherit", "Lookups and mechanical checks go to the smallest tier that can do them.",
        "at most two jobs of tier `full` are claimed at once",
        "the coordinator, the recorder, the AI's recorder, the comparer, the reviewer, the checker and the fetcher",
        "has no helper defined for it, and no job of it is added"),
    8: ("**No sitting ends without residue, and none waits to.**", "is a line of the store at the step that opened it",
        "No reading of the speaker's that awaits confirmation, and no predicted answer, is ever written as such a note",
        "none states the user's answer or a case",
        "which states the party's position and never the answer it was given after, the question or its case",
        "carries the sealed text only marked as Claude's prediction and never as the user's position",
        "that part is cut from every packet a clean reader is given (`round.md`), and from nothing a comparer reads."),
    9: ("**What the user reports of the user's own life is sensitive, and goes nowhere a stranger can read.**",),
}


class GroundRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = text_of(STORE, "ground-rules.md")
        cls.rules, cls.old = rules_of(cls.text), rules_of(text_of(OLD))

    def test_nine_rules_numbered_as_today(self):
        self.assertEqual(list(self.rules), list(range(1, 10)))
        self.assertEqual(list(self.rules), list(self.old))

    def test_the_sentences_that_carry_each(self):
        for n, sentences in KEY.items():
            for words in sentences:
                with self.subTest(rule=n, words=words):
                    self.assertIn(words, self.rules[n])

    def test_rule_nine_is_today_s_but_for_the_marked_places(self):
        want = self.old[9].replace("the principal", "the user").replace("The principal", "The user")
        for old, new in MARKED:
            self.assertEqual(want.count(old), 1, old)
            want = want.replace(old, new)
        self.assertEqual(self.rules[9], want)

    def test_the_user_s_clause_is_not_narrowed(self):
        """The private repository of a standing rule is the user's own clause: no text of this package takes it away."""
        for name in ("ground-rules.md", "departures.md"):
            with self.subTest(file=name):
                text = flat(text_of(STORE, name))
                self.assertNotRegex(text, NARROWED)
                self.assertRegex(text, r"private repository (?:holds it as before, )?only where a standing rule")

    def test_no_number_of_questions_is_asked_for(self):
        """The user's rule, in every text of the store: the questions are ranked, and none of them says a number is set."""
        for t in S.text_files():
            with self.subTest(file=t.path):
                self.assertNotRegex(flat(t.text), NUMBER)

    def test_the_kinds_left_are_the_plugin_s(self):
        said = re.search(r"The kinds left are (.*?);", self.rules[7])[1]
        names = re.split(r", | and ", said.replace("the ", "").replace("AI's recorder", "ai-recorder"))
        self.assertEqual(set(names), set(S.HELPERS) - set(S.RETIRED_KINDS))


#: an entry point, "the line of" it, and the names in bold of one departure
_ENTRY = re.compile(r"(the line of )?`/principal:([a-z-]+)`")


def departures(text) -> list:
    head = "## Where this entry point departs from the others"
    body = text[text.index(head) + len(head):]
    body = body[:body.index("\n## ")]
    return [flat(x).strip() for x in re.split(r"^- ", body, flags=re.M)[1:]]


def said_of(item) -> list:
    """[(file under skills/, name in bold)] of one departure."""
    m = _ENTRY.search(item)
    path = "dictate/store-line.md" if m[1] else "%s/store.md" % m[2]
    return [(path, name.strip(".")) for name in re.findall(r"\*\*(.+?)\*\*", item)]


class Departures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = text_of(STORE, "departures.md")
        cls.items = departures(cls.text)

    def test_each_names_the_other_entry_point_or_its_rule(self):
        self.assertGreater(len(self.items), 12)
        for item in self.items:
            with self.subTest(item=item[:60]):
                self.assertTrue(_ENTRY.search(item))
                for _, name in _ENTRY.findall(item):
                    self.assertTrue(os.path.isdir(os.path.join(S.ROOT, "skills", name)), name)

    def test_each_rule_named_is_in_the_other_text(self):
        absent, asked = set(), 0
        for item in self.items:
            for path, name in said_of(item):
                full = os.path.join(S.ROOT, "skills", path)
                if not os.path.isfile(full):
                    absent.add(path)
                    continue
                asked += 1
                with self.subTest(file=path, rule=name):
                    self.assertRegex(flat(text_of(full)), r"(?:\*\*|#+ )%s\b" % re.escape(name))
        if absent:
            self.skipTest("not written yet: " + ", ".join(sorted(absent)))
        self.assertGreater(asked, 5)

    def test_what_the_contract_has_differ(self):
        have = " ".join(self.items)
        for words in ("The check is run here, alone in its call, after every write to the user's side",
                      "`/principal:dictate` may not run it and leaves it owed (**5. The check is owed**)",
                      "the check of `/principal:bootstrap` is run by a sitting or by the user in the terminal",
                      "a line `/principal:interview` makes is closed from the start and on no page"):
            self.assertIn(words, have)

    def test_the_reversals_that_stand(self):
        text = flat(self.text[self.text.index("## What the store reverses"):])
        for words in ("There is no line document.", "A sealed text is a row that nothing deletes, opened once.",
                      "only where a standing rule places it there (ground rule 9)",
                      "An ordinary session may run a sitting, the open way", "A question is put alone",
                      "Every ask of the user is an action on the page",
                      "is the one exception, a node added above counted with it"):
            self.assertIn(words, text)

    def test_what_the_reader_is_told_is_no_reversal(self):
        """The clean process is told to predict that the user declines to pick, as the round says: nothing reverses it."""
        told = "predict that the person declines to pick, and say in the reason what is missing"
        self.assertIn(told, flat(text_of(S.ROOT, "clean", "reader.md")))
        self.assertNotIn("always predicts a verdict", self.text)
        self.assertIn("Readings of tradition are written on the party's node at the round", flat(self.text))


class WrongTexts(unittest.TestCase):
    """The readers above see a wrong text."""

    def test_a_number_set(self):
        for words in ("Only a question of principle is counted, against the number the user sets at the opening.",
                      "the questions spent against the number set"):
            self.assertRegex(words, NUMBER)

    def test_a_rule_lost_or_one_too_many(self):
        text = text_of(STORE, "ground-rules.md")
        self.assertNotIn(6, rules_of(text.replace("6. **What", "**What")))
        self.assertIn(10, rules_of(text + "10. **Another.**\n"))

    def test_a_rule_narrowed(self):
        for words in ("Such a fact is kept in the store alone.", "No repository is a place for one."):
            self.assertRegex(words, NARROWED)

    def test_a_departure_s_file_and_name(self):
        self.assertEqual(said_of("Here, where `/principal:bootstrap` **Supersession** says so."),
                         [("bootstrap/store.md", "Supersession")])
        self.assertEqual(said_of("Here, where the line of `/principal:dictate`, **The line**, says so."),
                         [("dictate/store-line.md", "The line")])


if __name__ == "__main__":
    unittest.main()
