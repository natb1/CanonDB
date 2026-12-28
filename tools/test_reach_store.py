"""`principal reach` where the store keeps the readings: the graph is the one `principal check` reads, so a reading
taken silences the finding the check printed; what a kind that is not the principal's own terminal is shown; the export
gone on every way out; and at `files` every word as before. Made-up data and temporary homes only."""

import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

import store_testkit as kit
from hypo import model, readings, record, state
from store import checkcmd, cli, core, doc_rows, roles, transfer

HERE = os.path.dirname(os.path.abspath(__file__))
BEFORE = "745277a"                                       # the code before the forms at the store
AT = "2030-01-02T03:04:05Z"
AI = "machine-side"                                      # a node of side ai, and words that stand on it alone
AI_TAB = "tab-of-the-machine"
AI_WORDS = "zebras quietly fold umbrellas beside harbours"
TERMINAL, SITTING, RECORDER = kit.actor("principal"), kit.actor("sitting"), kit.actor("recorder")
GONE = ("canon", "funnel")                               # a use of a word fixed on a withdrawn node alone
NOBODY = "f" * 16                                        # a key of no finding
MODES = ("unread", "add", "take", "list", "prune")


def tool():
    spec = importlib.util.spec_from_file_location("reach_tool", os.path.join(HERE, "reach.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def made_up():
    """The store's graph. `canon` (user) uses `grade` and `kettle`, each fixed on a user node; `lantern`, fixed on
    a user node and on the machine's; and `funnel`, fixed on a withdrawn node alone, which the check leaves out.
    `plato` (tradition) uses `grade`; the machine's node, `kettle`."""
    with open(os.path.join(HERE, "fixtures", "invalid-reach.json"), encoding="utf-8") as fh:
        G = json.load(fh)
    q = {x["id"]: x for x in G["questions"]}
    q["canon"]["notes"] = [{"section": "thesis", "body": "A kettle is said here."},
                           {"section": "thesis", "body": "And a lantern, otherwise."},
                           {"section": "thesis", "body": "A funnel too."}]
    q["attenuation"]["definitions"] += [
        {"word": "lantern", "body": "What is carried at night.", "tradition": None},
        {"word": "kettle", "body": "What is set to boil.", "tradition": None}]
    q["plato"]["theses"][0]["text"] += " So a grade is given."
    for id_, side, words in (("old-shed", "in the shed", "funnel"), (AI, AI_WORDS, "lantern")):
        new = copy.deepcopy(q["attenuation"])
        new.update(id=id_, tab="tab-of-the-shed", body="body-of-" + id_, question="What stands %s?" % side,
                   state="withdrawn", notes=[],
                   definitions=[{"word": words, "body": "What is kept %s." % side, "tradition": None}])
        new["theses"][0].update(title="It stands %s." % side, text="It stands %s." % side, applications=[])
        G["questions"].append(new)
    new.update(tab=AI_TAB, state="held", notes=[{"section": "thesis", "body": "A kettle there: %s." % AI_WORDS}])
    return G


class Base(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.h = kit.home(self)
        self.tmp = os.path.dirname(self.h)
        self.root, self.dir = os.path.join(self.tmp, "project"), os.path.join(self.tmp, "state")
        os.makedirs(os.path.join(self.root, ".principal"))
        os.makedirs(self.dir)
        with open(os.path.join(self.root, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "made-up"}, fh)
        self.project = state.project_key(self.root)
        core.merge_state({"projects": {self.project: self.dir}, "sittings": {}}, self.h)
        self.graph, self.out = os.path.join(self.tmp, "graph.json"), os.path.join(self.tmp, "handed.json")

    def env(self, **more):
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "PRINCIPAL_CALL", "CLAUDE_CODE_SESSION_ID")}
        return dict(env, PRINCIPAL_HOME=self.h, PRINCIPAL_CONFIG_DIR=self.h, HOME=os.path.join(self.tmp, "account"),
                    COLUMNS="80", **more)

    @contextlib.contextmanager
    def as_(self, who):
        was = os.getcwd()
        os.chdir(self.root)
        try:
            with mock.patch.dict(os.environ, self.env(), clear=True), \
                    mock.patch.object(roles, "resolve_actor", lambda *a, **k: who):
                yield
        finally:
            os.chdir(was)

    def left(self):
        top = os.path.join(self.h, "switch")
        return os.listdir(top) if os.path.isdir(top) else []


class AtStore(Base):
    made_up = staticmethod(made_up)
    USES = {("canon", "grade"), ("canon", "kettle"), ("canon", "lantern"), ("plato", "grade"), (AI, "kettle"), GONE}

    def setUp(self):
        super().setUp()
        record.set_made_up(self.h, "store", carried={"reach": self.carried()})
        G = self.made_up()
        with open(self.graph, "w", encoding="utf-8") as fh:
            json.dump(G, fh)
        root = os.path.join(self.tmp, "root.json")
        with open(root, "w", encoding="utf-8") as fh:
            json.dump([{"node": AI, "tab": None}], fh)
        transfer.import_graph(self.graph, ai_root=root, actor=kit.IMPORTER, home=self.h)
        self.uses = {(f.question, f.detail["word"]): f for f in readings.uses(model.load(self.graph))}
        self.assertEqual(set(self.uses), self.USES)
        self.live = set(self.uses) - {GONE}                      # those of the graph the check is over

    def carried(self):
        return [self.project]

    def key(self, question, word):
        return self.uses[question, word].detail["key"]

    def reach(self, *args, who=SITTING, code=0):
        """(stdout, stderr) of the tool as `who`; no export of it is left, and none of its words is a hidden one's."""
        out, err = io.StringIO(), io.StringIO()
        with self.as_(who), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                got = tool().main(list(args))
            except SystemExit as e:
                got = e.code
        out, err = out.getvalue(), err.getvalue()
        self.assertEqual(got, code, (out, err))
        self.assertEqual(self.left(), [])
        if who is not TERMINAL:
            self.nothing_of_the_machine(out + err)
        self.assertNotIn(os.path.join(self.h, "switch"), out + err)
        return out, err

    def nothing_of_the_machine(self, said):
        words = AI_WORDS.split()
        for w in [AI, AI_TAB, "lantern", self.key("canon", "lantern"), self.key(AI, "kettle")] + [
                " ".join(words[i:i + 5]) for i in range(len(words) - 4)]:
            self.assertNotIn(w, said)

    def add(self, key, who=SITTING, verdict="ordinary", reason="The plain word.", code=0):
        return self.reach("add", "--key", key, "--verdict", verdict, "--by", "a reader", "--reason", reason, "--at", AT,
                          who=who, code=code)

    def check(self, who=SITTING):
        """({(question, word): key} of the reach findings the check shows, the errors it counts)."""
        with self.as_(who):
            got = checkcmd.check(who, ["--json", "--only", "reach"])
        found = json.loads(got["text"])["findings"]
        return {(f["question"], f["word"]): f["key"] for f in found if f["check"] == "reach"}, got["errors"]

    def handed(self):
        with open(self.out, encoding="utf-8") as fh:
            return json.load(fh)

    def rows(self):
        got = doc_rows.read("reach", "readings", self.h)
        return got[0]["readings"] if got else []

    def put(self, *rows):
        got = doc_rows.read("reach", "readings", self.h)
        doc_rows.put(SITTING, "reach", "readings", {"readings": list(rows)}, got[1] if got else None, home=self.h)

    def row(self, question, word, **more):
        f = self.uses[question, word]
        return dict(readings.entry(f, "ordinary", "the terminal", "Read there.", AT), **more)

    def take(self, items, who=SITTING, code=0):
        source = os.path.join(self.tmp, "read.json")
        with open(source, "w", encoding="utf-8") as fh:
            json.dump(items, fh)
        return self.reach("take", source, "--by", "a reader", "--at", AT, who=who, code=code)


class KeyTest(AtStore):
    SHOWN = {("canon", "grade"), ("canon", "kettle"), ("plato", "grade")}

    def test_a_key_the_check_shows_is_taken_and_its_finding_gone(self):
        for who in (SITTING, RECORDER, TERMINAL):
            self.put()
            found, errors = self.check(SITTING if who is RECORDER else who)
            self.assertEqual(set(found), self.live if who is TERMINAL else self.SHOWN)
            for n, (use, key) in enumerate(sorted(found.items()), 1):
                out, _ = self.add(key, who=who)
                self.assertTrue(out.startswith("read: %s %r" % use), out)
                now, count = self.check(SITTING if who is RECORDER else who)
                self.assertNotIn(use, now)
                self.assertEqual(count, errors - n)
        self.assertEqual(self.check(TERMINAL), ({}, 0))

    def test_the_same_through_unread_and_take(self):
        errors = self.check()[1]
        out, _ = self.reach("unread", "-o", self.out)
        self.assertEqual(out, "3 use(s) not yet read -> %s\n2 more not shown\n" % self.out)
        items = self.handed()
        self.assertEqual({(i["question"], i["word"]): i["key"] for i in items}, self.check()[0])
        for i in items:
            i.update(verdict="ordinary", reason="The plain word.")
        out, _ = self.take(items)
        self.assertEqual(len(out.splitlines()), 3)
        self.assertEqual(self.check(), ({}, errors - 3))
        out, _ = self.reach("unread", "-o", self.out)
        self.assertEqual((self.handed(), out.splitlines()[1:]), ([], ["2 more not shown"]))

    def test_the_terminal_settles_what_no_sitting_sees(self):
        errors = self.check()[1]
        out, _ = self.reach("list", who=TERMINAL)
        self.assertIn(AI, out)
        self.assertNotIn("not shown", out)
        out, _ = self.reach("unread", "-o", self.out, who=TERMINAL)
        self.assertEqual(out, "5 use(s) not yet read -> %s\n" % self.out)
        items = [dict(i, verdict="ordinary", reason="Plain.") for i in self.handed() if i["question"] == AI]
        self.take(items, who=TERMINAL)
        self.assertEqual(self.check()[1], errors - 1)
        self.add(self.key("canon", "lantern"), who=TERMINAL)
        self.assertEqual(self.check()[1], errors - 2)

    def test_a_word_fixed_on_a_withdrawn_node_alone_is_no_use(self):
        """The check does not find it, so there is nothing to read: neither is it counted, nor has it a key."""
        for who in (SITTING, TERMINAL):
            self.assertNotIn(GONE, self.check(who)[0])
            self.reach("unread", "-o", self.out, who=who)
            self.assertNotIn("funnel", {i["word"] for i in self.handed()})
            self.assertNotIn("funnel", self.reach("list", who=who)[0])
            self.assertIn("no reach finding", self.add(self.key(*GONE), who=who, code=1)[1])
        self.assertEqual(self.rows(), [])

    def test_a_record_that_says_principal_is_not_the_terminal(self):
        who = roles.Actor(kind="principal", session="s1", terminal=False)
        self.assertIn("2 more not shown", self.reach("list", who=who)[0])


class SideTest(AtStore):
    def test_nothing_of_the_machine_s_is_said(self):
        """`reach` above looks at stdout and stderr of every mode; here the file too."""
        self.put(self.row(AI, "kettle"), self.row("canon", "lantern"),
                 self.row("canon", "grade", reason="Not as on %s." % AI),
                 dict(self.row("canon", "grade", key=NOBODY, reason="Of a tab gone."), question="no-such-tab"))
        for who in (SITTING, RECORDER):
            out, _ = self.reach("list", who=who)
            self.assertEqual(sorted(line.split(" (")[0] for line in out.splitlines()),
                             ["4 more not shown", "unread   canon 'kettle' in a note",
                              "unread   plato 'grade' in an answer"], out)
            out, _ = self.reach("unread", "-o", self.out, who=who)
            with open(self.out, encoding="utf-8") as fh:
                self.nothing_of_the_machine(fh.read())
            out, _ = self.reach("prune", who=who)
            self.assertEqual(out.splitlines()[1:], ["4 reading(s) not shown, left as they are"])
        self.assertEqual(len(self.rows()), 4)
        self.assertIn(AI, self.reach("list", who=TERMINAL)[0])

    def test_a_reading_of_a_word_fixed_on_a_withdrawn_node_of_the_machine_s(self):
        """The check has the use no more, and its reading is still not shown, nor taken off."""
        def apply(t):
            t.put("node", {"owner": core.DEFAULT_OWNER, "id": "old-shed"}, {"side": "ai", "seq": t.seq})
        kit._attempt(self.h, "import", "the shed is the machine's", apply)
        rows = [self.row(*GONE), dict(self.row(*GONE), key="an-earlier-key")]
        self.put(*rows)
        out, _ = self.reach("list")
        self.assertNotIn("funnel", out)
        self.assertIn("4 more not shown", out)
        self.assertIn("2 reading(s) not shown, left as they are", self.reach("prune")[0])
        self.assertEqual(self.rows(), rows)
        self.assertIn("funnel", self.reach("list", who=TERMINAL)[0])

    def test_a_replaced_reading_s_words_are_held_to_the_same(self):
        self.put(self.row("canon", "grade", by="one who read " + AI))
        out, _ = self.add(self.key("canon", "grade"))
        self.assertTrue(out.startswith("replaced: an earlier reading of the same use\nread: canon 'grade'"), out)
        self.put(self.row("canon", "grade"))
        self.assertIn("read ordinary by the terminal", self.add(self.key("canon", "grade"))[0])

    def test_a_hidden_key_is_answered_as_a_made_up_one(self):
        out = os.path.join(self.tmp, "none")
        for use in (("canon", "lantern"), (AI, "kettle")):
            key = self.key(*use)
            for who in (SITTING, RECORDER):
                said = []
                for k in (key, NOBODY):
                    with mock.patch.object(self, "nothing_of_the_machine", lambda said: None):   # the key it was given
                        one = self.add(k, who=who, code=1)
                        two = self.take([{"key": k, "verdict": "ordinary", "reason": "Plain."}], who=who, code=1)
                    said.append([x.replace(k, "KEY") for x in one + two])
                self.assertEqual(said[0], said[1])
                self.assertIn("no reach finding of the graph has the key KEY", said[0][1])
                self.assertIn("names 0 reach findings", said[0][3])
        self.assertEqual((self.rows(), os.path.exists(out)), ([], False))

    def test_a_hidden_use_by_its_words_or_hash_names_nothing(self):
        f = self.uses["canon", "lantern"].detail
        shown = {"question": "canon", "word": "grade", "verdict": "ordinary", "reason": "Plain."}
        for item in ({"hash": f["hash"]}, {"where": f["part"]}, {}):
            with mock.patch.object(self, "nothing_of_the_machine", lambda said: None):           # the word it was given
                _, err = self.take([shown, dict(shown, word="lantern", **item)], code=1)
            self.assertIn("names 0 reach findings", err)
            self.assertIn("nothing recorded", err)
            self.assertEqual(self.rows(), [])
        self.take([shown])
        self.assertEqual(len(self.rows()), 1)

    def test_the_items_are_resolved_as_at_files(self):
        """Over all the uses, `Own.resolve` is `readings.resolve`, and its answer to one that names none or two too."""
        G = model.load(self.graph)
        d = self.uses["canon", "grade"].detail
        wanted = ["no object", {}, {"key": d["key"], "question": "wrong"}, {"key": NOBODY},
                  {"hash": d["hash"], "question": "canon", "word": "GRADE"}, {"hash": d["hash"], "question": "party",
                                                                              "word": "grade"},
                  {"question": "canon", "word": "Grade"}, {"question": "canon", "word": "grade", "where": d["part"]},
                  {"question": "canon", "word": "grade", "where": "elsewhere"}, {"question": "plato", "word": "grade"}]
        own = tool().Own
        with self.as_(TERMINAL):
            every = own()
        for more in ([], every.found[:1]):                      # with one use twice, an item names two
            every.found += more
            with mock.patch.object(readings, "uses", lambda graph: every.found):
                (found, said), (want, words) = every.resolve(wanted), readings.resolve(G, wanted)
            self.assertEqual(said, words)
            self.assertEqual([(f.detail["key"], i) for f, i in found], [(f.detail["key"], i) for f, i in want])
        self.assertTrue(any("names 2 reach" in p for p in said))


class PruneTest(AtStore):
    def gone(self, question, word, **more):
        return self.row(question, word, key="k-%s-%s" % (question, word), **more)

    def test_a_sitting_takes_off_no_hidden_reading(self):
        plain = self.gone("canon", "grade")
        hidden = [self.gone(AI, "kettle"), self.gone("canon", "lantern"),
                  self.gone("canon", "kettle", reason="As %s has it." % AI)]
        self.put(plain, *hidden)
        out, _ = self.reach("prune")
        self.assertEqual(out.splitlines()[0],
                         "pruned: canon 'grade' in \u2261 assent, read ordinary by the terminal at " + AT)
        self.assertIn("1 reading(s) pruned from ", out)
        self.assertEqual(out.splitlines()[2:], ["3 reading(s) not shown, left as they are"])
        self.assertEqual(self.rows(), hidden)
        self.assertIn("0 reading(s) pruned", self.reach("prune")[0])
        out, _ = self.reach("prune", who=TERMINAL)
        self.assertIn("3 reading(s) pruned", out)
        self.assertNotIn("not shown", out)
        self.assertEqual(self.rows(), [])

    def test_a_standing_reading_stays(self):
        """That of a word fixed on a withdrawn node too: a graph without the node would take it off."""
        rows = [self.row(*use) for use in self.uses]
        self.put(*rows)
        for who in (SITTING, TERMINAL):
            self.assertIn("0 reading(s) pruned", self.reach("prune", who=who)[0])
        self.assertEqual(self.rows(), rows)

    def test_a_word_changed_and_its_reading_taken_off(self):
        self.add(self.key("canon", "grade"))
        self.assertNotIn(("canon", "grade"), self.check()[0])
        real, made = transfer.graph_of, []

        def changed(*a, **k):
            """The store's graph with the word fixed anew, as after a write of its definition."""
            G, left = real(*a, **k)
            for q in G["questions"]:
                for d in q.get("definitions") or []:
                    if d["word"] == "grade":
                        d["body"] = "Another sense of it."
                        made.append(q["id"])
            return G, left
        with mock.patch.object(transfer, "graph_of", changed):
            self.assertIn(("canon", "grade"), self.check()[0])
            self.assertIn("[gone]", self.reach("list")[0])
            self.assertIn("1 reading(s) pruned", self.reach("prune")[0])
        self.assertTrue(made)
        self.assertEqual(self.rows(), [])


class BothTest(AtStore):
    """A word fixed on a live node and on withdrawn ones: its key in the check is of the live one alone."""
    KETTLE = ("canon", "kettle")

    @staticmethod
    def made_up():
        """`kettle` is fixed on `attenuation`, which is live, and on two withdrawn sheds."""
        G = made_up()
        shed = next(q for q in G["questions"] if q["id"] == "old-shed")
        older = copy.deepcopy(shed)
        older.update(id="older-shed", body="body-of-older-shed", definitions=[])
        for q in (shed, older):
            q["definitions"].append({"word": "kettle", "body": "What was once boiled in the %s." % q["id"],
                                     "tradition": None})
        G["questions"].append(older)
        return G

    def write(self, node, **cols):
        kit._attempt(self.h, "import", "made up", lambda t: t.put(
            "node", {"owner": core.DEFAULT_OWNER, "id": node}, dict(cols, seq=t.seq)))

    def now(self, who=TERMINAL):
        """The use's key as the check prints it; None where the check has no such finding."""
        return self.check(who)[0].get(self.KETTLE)

    def test_a_reading_just_taken_is_not_gone(self):
        for side in ("user", "ai"):
            self.write("old-shed", side=side)
            for who in (SITTING, RECORDER, TERMINAL):
                with self.subTest(side, who=who.kind):
                    self.put()
                    key = self.now(TERMINAL if who is TERMINAL else SITTING)
                    self.assertNotIn(key, (None, self.key(*self.KETTLE)))
                    self.add(key, who=who)
                    out = self.reach("list", who=who)[0]
                    self.assertRegex(out, r"(?m)^ordinary canon 'kettle' .*\[stands\]")
                    self.assertNotIn("unread   canon 'kettle'", out)
                    for one in (who, TERMINAL):
                        self.assertIn("0 reading(s) pruned", self.reach("prune", who=one)[0])
                    self.assertEqual([r["key"] for r in self.rows()], [key])
                    self.assertIsNone(self.now())

    def test_a_use_that_came_and_was_read_while_prune_ran_is_kept(self):
        self.put()
        new, real = ("plato", "kettle"), readings._change
        self.assertNotIn(new, self.check(TERMINAL)[0])

        def then(path, make):
            """Between prune's first look at the graph and its look at the rows."""
            with mock.patch.object(readings, "_change", real):
                kit._attempt(self.h, "import", "a note", lambda t: t.put(
                    "item", {"node": t.node(core.DEFAULT_OWNER, "plato")["rid"], "kind": "note", "ord": 50},
                    {"body": json.dumps({"section": "thesis", "body": "A kettle here too."})}))
                self.add(self.check(SITTING)[0][new], who=SITTING)
            return real(path, make)
        with mock.patch.object(readings, "_change", then):
            self.assertIn("0 reading(s) pruned", self.reach("prune", who=TERMINAL)[0])
        self.assertEqual([r["question"] for r in self.rows()], ["plato"])

    def test_a_reading_made_before_a_withdrawal_is_kept_and_holds_again(self):
        """Though another node that fixes the word was withdrawn already, and is still."""
        self.write("old-shed", state="held")
        key = self.now()
        self.add(key)
        self.write("old-shed", state="withdrawn")
        self.assertNotIn(self.now(), (None, key, self.key(*self.KETTLE)))
        for who in (SITTING, TERMINAL):
            self.assertIn("0 reading(s) pruned", self.reach("prune", who=who)[0])
        self.assertEqual([r["key"] for r in self.rows()], [key])
        self.write("old-shed", state="held")
        self.assertIsNone(self.now())

    def test_a_reading_is_kept_when_the_node_that_uses_the_word_is_withdrawn(self):
        self.add(self.now(), who=TERMINAL)
        self.write("canon", state="withdrawn")
        self.assertIsNone(self.now())
        self.assertIn("0 reading(s) pruned", self.reach("prune", who=TERMINAL)[0])
        self.assertEqual(len(self.rows()), 1)

    def test_what_a_withdrawal_did_not_take_away_is_gone(self):
        """A key of no definition the nodes have, live or withdrawn, or of another block."""
        self.put(self.row(*self.KETTLE, key="k-of-another-sense"), self.row(*self.KETTLE, key="k-two", hash="0" * 12))
        self.assertEqual(self.reach("list")[0].count("[gone]"), 2)
        self.assertIn("2 reading(s) pruned", self.reach("prune")[0])
        self.assertEqual(self.rows(), [])

    def test_with_very_many_withdrawn_nodes_a_reading_of_the_block_is_kept(self):
        self.put(self.row(*self.KETTLE, key="k-of-another-sense"), self.row(*self.KETTLE, key="k-two", hash="0" * 12))
        with self.as_(TERMINAL):
            own = tool().Own()
            own.MANY = 0
            self.assertEqual(own.standing(self.rows()), {"k-of-another-sense": "stands", "k-two": "gone"})


class AboveTest(AtStore):
    """A withdrawn node that stood above `canon` fixes `kettle` too: with it kept, `canon` reaches the word."""
    @staticmethod
    def made_up():
        G = made_up()
        shed = next(q for q in G["questions"] if q["id"] == "old-shed")
        shed["definitions"].append({"word": "kettle", "body": "What was once boiled there.", "tradition": None})
        shed["theses"][0]["terms"] = [{"title": "What is kept", "to": "canon", "anchors": ["It stands in the shed."]}]
        return G

    USES = {("canon", "grade"), ("canon", "lantern"), ("plato", "grade"), (AI, "kettle")}

    def test_a_use_the_check_alone_has_stands(self):
        for who in (SITTING, TERMINAL):
            self.put()
            self.add(self.check(who)[0]["canon", "kettle"], who=who)
            self.assertRegex(self.reach("list", who=who)[0], r"(?m)^ordinary canon 'kettle' .*\[stands\]")
            self.assertIn("0 reading(s) pruned", self.reach("prune", who=who)[0])
            self.assertEqual(len(self.rows()), 1)


SLOW = """
import sys, time
sys.path.insert(0, %r)
import reach
from store import checkcmd
def slow(conn):
    print("up", flush=True)
    for _ in range(600):                 # a signal just before one long sleep would wait for its end
        time.sleep(0.1)
checkcmd._sides_of = slow
print("ended", reach.main(sys.argv[1:]), flush=True)
"""


class GoneTest(AtStore):
    def forms(self):
        source = os.path.join(self.tmp, "read.json")
        with open(source, "w") as fh:
            json.dump([], fh)
        return {"unread": ["-o", self.out], "take": [source, "--by", "a reader"], "list": [], "prune": [],
                "add": ["--key", self.key("canon", "grade"), "--verdict", "term", "--by", "a", "--reason", "Defined."]}

    def test_after_each_mode_and_each_refusal(self):
        """`reach` looks at what is left; here that an export was made, by its place."""
        made, real = [], checkcmd._export

        def seen(home, write=None):
            self.assertIsInstance(write.__self__, checkcmd._Made)        # the check's own graph
            made.append(home)
            return real(home, write)
        with mock.patch.object(checkcmd, "_export", seen):
            for mode, words in self.forms().items():
                self.reach(mode, *words)
            self.assertEqual(len(made), len(MODES))
            self.add(NOBODY, code=1)
            self.take([{"key": NOBODY}], code=1)
            _, err = self.reach("unread", "-o", os.path.join(self.tmp, "no", "such"), code=1)
            self.assertTrue(err.startswith("REFUSED: "), err)
        self.assertEqual(len(made), len(MODES) + 3)

    def test_after_a_fault_whose_words_name_no_export(self):
        real = transfer.write_private

        def full(out, obj):
            real(out, obj)
            raise OSError(28, "No space left on device", out)

        def shapeless(*a, **k):
            return {"questions": [{"id": AI, "state": 3}]}, {}
        for name, bad, code in (("write_private", full, 2), ("graph_of", shapeless, 1)):
            for who in (SITTING, TERMINAL):
                with mock.patch.object(transfer, name, bad):
                    out, err = self.reach("list", who=who, code=code)
                self.assertEqual((out, len(err.splitlines())), ("", 1))
                self.assertNotIn("check-", err)
                self.assertNotIn(AI, err)

    def test_after_a_signal(self):
        env = dict(self.env(), PRINCIPAL_CALL=kit.call(self.h, "sitting")["PRINCIPAL_CALL"])
        for mode, words in self.forms().items():
            for s in (signal.SIGTERM, signal.SIGHUP) if mode == "list" else (signal.SIGTERM,):
                p = subprocess.Popen([sys.executable, "-B", "-c", SLOW % HERE, mode, *words], cwd=self.root, env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                self.addCleanup(p.stderr.close)
                self.addCleanup(p.stdout.close)
                self.addCleanup(p.wait)
                self.addCleanup(p.kill)
                self.assertEqual(p.stdout.readline(), "up\n")
                self.assertEqual(self.left(), ["check-%d" % p.pid])
                p.send_signal(s)
                self.assertEqual(p.wait(60), 128 + s)
                self.assertEqual((self.left(), p.stdout.read(), p.stderr.read()), ([], "", ""))
        self.assertEqual(self.rows(), [])


class FormTest(AtStore):
    def test_a_graph_is_usage(self):
        forms = GoneTest.forms(self)
        with mock.patch.object(checkcmd, "_export", side_effect=AssertionError("an export for no form of it")):
            for words in ([m, *forms[m], "--graph", self.graph] for m in MODES):
                self.assertTrue(self.reach(*words, code=64)[1].startswith("USAGE: "), words)
            for words in (["unread", self.graph, "-o", self.out], ["list", self.graph], ["prune", self.graph], [],
                          ["no-such"], ["unread"], ["add", "--key", NOBODY]):
                out, err = self.reach(*words, code=64)
                self.assertEqual((out, err[:7], len(err.splitlines())), ("", "USAGE: ", 1), words)
        self.assertFalse(os.path.exists(self.out))

    def test_by_the_command_line(self):
        """The five forms as `principal` takes them, a kind that has no right to them, and the tool run plainly."""
        def run(*words, kind="sitting", script=("store", "cli.py")):
            env = self.env()
            if kind:
                env["PRINCIPAL_CALL"] = kit.call(self.h, kind)["PRINCIPAL_CALL"]
            return subprocess.run([sys.executable, "-B", os.path.join(HERE, *script), *words], cwd=self.root, env=env,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        for mode, words in self.forms().items():
            done = run("reach", mode, *words)
            self.assertEqual((done.returncode, done.stderr), (0, ""), mode)
            self.nothing_of_the_machine(done.stdout)
        self.assertEqual(run("reach", "list", "--graph", self.graph).returncode, 64)
        self.assertEqual(run("reach", "add", *self.forms()["add"][:1], NOBODY, *self.forms()["add"][2:]).returncode, 1)
        self.assertEqual(run("reach", "list", kind="checker").returncode, 4)
        for mode, words in self.forms().items():
            done = run(mode, *words, kind=None, script=("reach.py",))
            self.assertEqual((done.returncode, done.stdout), (1, ""))
            self.assertEqual(done.stderr, "REFUSED: the record is in the store, which takes no write from a call with "
                                          "no kind: run it as `principal reach \u2026`\n")
        self.assertEqual(self.left(), [])

    forms = GoneTest.forms

    def test_help_where_no_record_can_be_told(self):
        core.merge_state({"record": "files"}, self.h)            # the store says otherwise
        self.assertIn("RECORD-FAULT", self.reach("list", code=2)[1])
        self.assertIn("usage: principal reach", self.reach("--help")[0])

    def test_a_project_whose_file_was_left_keeps_the_old_forms(self):
        self.root = os.path.join(self.tmp, "second")
        os.makedirs(os.path.join(self.root, ".principal"))
        os.makedirs(self.root + "-state")
        with open(os.path.join(self.root, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "made-up-second"}, fh)
        core.merge_state({"projects": {self.project: self.dir, state.project_key(self.root): self.root + "-state"}},
                         self.h)
        with mock.patch.object(checkcmd, "_export", side_effect=AssertionError("the store's graph")):
            self.reach("list", code=0)
            out, _ = self.reach("list", "--graph", self.graph, who=TERMINAL)
            self.assertIn("unread   canon 'grade'", out)
            self.assertIn("required: --graph", self.reach("prune", code=2)[1])


class LeftTest(AtStore):
    """At the store, where the import found no readings of any project to take: the file is still theirs, and the batch
    point's own lines run for a sitting, which has no graph file and may make none."""

    DOC = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"

    def setUp(self):
        super().setUp()
        record.set_flag(TERMINAL, frozen=self.DOC, home=self.h)
        self.key_says(self.DOC)
        self.file = os.path.join(self.dir, readings.FILE)

    def carried(self):
        return []

    def key_says(self, doc):
        with open(os.path.join(self.root, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "https://page.invalid/artifact/" + doc, "frozen": True}, fh)
        core.merge_state({"projects": {state.project_key(self.root): self.dir}}, self.h)      # its key is of its notebook

    def lines(self) -> list:
        """The `principal reach` lines a sitting is given in the text, in their order."""
        with open(os.path.join(os.path.dirname(HERE), "skills", "office-hours", "store", "batch-point.md"),
                  encoding="utf-8") as fh:
            return [ln.split() for ln in fh.read().split("\n") if ln.startswith("principal reach ")]

    def go(self, words):
        env = dict(self.env(), PRINCIPAL_CALL=kit.call(self.h, "sitting")["PRINCIPAL_CALL"])
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "store", "cli.py"), *words[1:]], cwd=self.root,
                              env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""), words)
        self.nothing_of_the_machine(done.stdout)
        return done.stdout

    def test_the_lines_of_the_text_run_for_a_sitting(self):
        lines = self.lines()
        self.assertEqual([ln[2] for ln in lines], ["unread", "take", "prune"])
        unread, take, prune = ([self.out if w == "FILE" else "reader" if w == "WHO" else w for w in ln] for ln in lines)
        self.assertIn("3 use(s) not yet read -> ", said := self.go(unread), said)
        self.assertIn("2 more not shown", said)
        with open(self.out, encoding="utf-8") as fh:
            handed = json.load(fh)
        self.nothing_of_the_machine(json.dumps(handed))
        for item in handed:
            item.update(verdict="ordinary", reason="The plain word.")
        with open(self.out, "w", encoding="utf-8") as fh:
            json.dump(handed, fh)
        self.assertEqual(self.go(take).count("read: "), 3)
        self.assertEqual(len(readings.load_file(self.file)), 3)              # in the project's file, no row of the store
        self.assertIsNone(doc_rows.read("reach", doc_rows.FIXED_ID["reach"], self.h))
        self.assertIn("0 use(s) not yet read", self.go(unread))
        self.assertIn("0 reading(s) pruned", self.go(prune))
        self.assertEqual(self.left(), [])

    def test_the_reading_silences_the_check(self):
        key = self.key("canon", "grade")
        with self.as_(SITTING):
            self.assertIn(key, checkcmd.check(SITTING, ["--json"], home=self.h)["text"])
        self.add(key)
        with self.as_(SITTING):
            got = json.loads(checkcmd.check(SITTING, ["--json"], home=self.h)["text"])
        self.assertNotIn(key, [f.get("key") for f in got["findings"] if f.get("severity") == "ERROR"])

    def test_a_hidden_use_stays_hidden_and_the_terminal_sees_it(self):
        self.assertIn("2 more not shown", self.reach("list")[0])
        self.assertIn("lantern", self.reach("list", who=TERMINAL)[0])

    def test_a_graph_named_is_read_as_at_the_files(self):
        with mock.patch.object(checkcmd, "_export", side_effect=AssertionError("the store's graph")):
            self.assertIn("use(s) not yet read", self.reach("unread", self.graph, "-o", self.out, who=TERMINAL)[0])

    def test_another_notebook_s_project_names_its_graph(self):
        for doc in ("11111111-2222-3333-4444-555555555555", ""):
            self.key_says(doc)
            with mock.patch.object(checkcmd, "_export", side_effect=AssertionError("the store's graph")):
                self.assertIn("required: graph", self.reach("unread", "-o", self.out, code=2)[1])


class NoDirectory(Base):
    def test_a_directory_that_is_gone_is_said_and_is_no_traceback(self):
        for word in ("store", "files"):
            record.set_made_up(self.h, word)
            if word == "store":
                record.set_flag(kit.actor("principal", "terminal"), frozen="made-up", home=self.h)
            gone = os.path.join(self.tmp, "gone-" + word)
            os.mkdir(gone)
            done = subprocess.run(["/bin/sh", "-c", 'cd "$1" && rmdir "$1" && exec "$2" -B "$3" list', "sh", gone, sys.executable,
                                   os.path.join(HERE, "reach.py")], env=self.env(), stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual((done.returncode, done.stdout), (1, ""), word)
            self.assertRegex(done.stderr, r"\AREFUSED: [^\n]*No such file or directory[^\n]*\n\Z")


class FilesTest(Base):
    """At `files`, and with no store at all, the tool is what it was, byte for byte."""

    def test_every_word_as_before(self):
        got = subprocess.run(["git", "-C", os.path.dirname(HERE), "archive", BEFORE + ":tools"], capture_output=True)
        if got.returncode:
            self.skipTest("the code before the change is not in this checkout's history")
        old = tempfile.mkdtemp(prefix="reach-before-")           # apart from the home, which no plugin's root may hold
        self.addCleanup(shutil.rmtree, old, True)
        old = os.path.join(old, "tools")
        with tarfile.open(fileobj=io.BytesIO(got.stdout)) as tar:
            tar.extractall(old, filter="data")
        with open(self.graph, "w", encoding="utf-8") as fh:
            json.dump(made_up(), fh)
        key = [f.detail["key"] for f in readings.uses(model.load(self.graph))]
        g, by = ["--graph", self.graph], ["--by", "a reader", "--at", AT]
        first = ["add", *g, "--key", key[0], "--verdict", "ordinary", "--reason", "Plain.", *by]
        reply = os.path.join(self.tmp, "reply.json")
        gone = {"key": "k-gone", "question": "canon", "word": "w", "part": "p", "hash": "0", "verdict": "term",
                "by": "b", "at": AT, "reason": "r"}
        calls = [["list"], ["list", *g], ["unread", self.graph, "-o", self.out], ["prune", *g], first, first,
                 ["take", reply, *g, *by], ["take", self.graph, *g, *by], ["list", *g], ["list"],
                 ["unread", self.graph, "-o", os.path.join(self.tmp, "no", "such")],
                 ["add", *g, "--key", NOBODY, "--verdict", "term", "--reason", "R.", *by],
                 ["list", "--graph", self.graph + ".none"], [], ["-h"], ["no-such"], ["unread", "-o", self.out],
                 ["prune"], ["add", *g], ["take", reply, "--by", "a"], ["list", self.graph], ["list", "--file"],
                 ["add", "-h"], ["unread", "-h"], ["take", "-h"], ["list", "-h"], ["prune", "-h"],
                 ["list", "--file", os.path.join(self.tmp, "named.json")]]
        with open(reply, "w", encoding="utf-8") as fh:
            json.dump([{"key": k, "verdict": "term", "reason": "Defined."} for k in key[1:3]], fh)
        file = os.path.join(self.dir, readings.FILE)

        def run(tools):
            """Each call's stdout, stderr and exit, and the two files after it."""
            with open(file, "w", encoding="utf-8") as fh:
                json.dump({"readings": [gone]}, fh)
            said = []
            for words in calls:
                done = subprocess.run([sys.executable, "-B", os.path.join(tools, "reach.py"), *words], cwd=self.root,
                                      env=self.env(), stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
                files = []
                for path in (file, self.out):
                    if os.path.exists(path):
                        with open(path, "rb") as fh:
                            files.append(fh.read())
                said.append((words, done.stdout, done.stderr, done.returncode, files))
            os.remove(self.out)
            return said
        record.set_made_up(self.h, "files")
        was, now = run(old), run(HERE)
        self.assertEqual({r[3] for r in was}, {0, 1, 2})
        self.assertIn(b"1 reading(s) pruned", was[3][1])
        for a, b in zip(was, now):
            self.assertEqual(b, a)
        self.assertEqual(self.left(), [])


if __name__ == "__main__":
    unittest.main()
