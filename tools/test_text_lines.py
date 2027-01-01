"""The store's text of the open lines, the view and the work in hand, and the arrangement: each act of it run, as it is
written, on a made-up store, giving what the text says of it; and the rules of conduct today's parts hold.
Every line, node and word here is invented."""

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import test_inhand_store
import test_text_store as S
from hypo import offsite
from store import paths
from test_lines import T, T1, rec
from test_store_frozen import COMPARED
from test_store_order import World, h, to

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STORE = "skills/office-hours/store/"
LINES, BRIEF, ARRANGEMENT = (STORE + n + ".md" for n in ("open-lines", "brief", "arrangement"))


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        return fh.read()


def flat(path):
    return " ".join(read(path).split())


def written(path):
    """Every `principal` line of a text, once each, in its order."""
    return list(dict.fromkeys(c.text for c in S.commands(path)))


def blocks(path, first):
    """The code blocks of a text that begin with `first`."""
    return ["\n".join(b.lines) for b in S.pieces(read(path))[0] if b.lines and b.lines[0].startswith(first)]


def filled(line, **values):
    """The line with each placeholder's value; one with no value is left, and fails where it is run."""
    return re.sub(r"(?<![\w$/.{-])[A-Z][A-Z]*\b(?!})", lambda m: str(values.get(m[0], m[0])), line)


class Acts(World):
    """Each act of open-lines.md, taken out of the text and run by the sitting."""

    def setUp(self):
        top = tempfile.mkdtemp(prefix="claude-", dir="/tmp")            # a scratch root the gates know
        self.addCleanup(shutil.rmtree, top, True)
        self.scratch = os.path.join(top, "scratchpad")
        os.makedirs(self.scratch)
        self.ran = set()

    def put_file(self, name, words):
        path = os.path.join(self.scratch, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(words if isinstance(words, str) else json.dumps(words))
        return path

    def act(self, begins, code=0, **values):
        """(what it printed, what it said) of the one line of the text that begins so."""
        got = [w for w in written(LINES) if w.startswith("principal " + begins)]
        self.assertEqual(len(got), 1, (begins, got))
        self.ran.add(got[0])
        words = filled(got[0], **dict({"T": T1}, **values)).split(" ")[1:]
        done = self.cli(*words)
        self.assertEqual(done[0], code, (got[0], done))
        return done[1], done[2]

    def land(self, printed):
        """Step 3 of the text: what an act printed, whole, by the sitting's own write."""
        return self.act("write --from FILE", FILE=self.put_file("printed.json", printed))

    def do(self, begins, **values):
        out = self.act(begins, **values)[0]
        self.land(out)
        return json.loads(out)

    def set_fields(self, line, fields):
        """The text's own way for a field no act writes."""
        [jq] = blocks(LINES, "jq --arg")
        given = self.put_file("lines.json", self.act("lines", LINE=line)[0])
        made = subprocess.run(["sh", "-c", filled(jq, LINE=line, T=T1, FILE=given, SET=self.put_file("set.json", fields)
                                                  ).replace("> OPS", "")], capture_output=True, text=True, check=True)
        self.act("write --from OPS", OPS=self.put_file("ops.json", made.stdout))

    @unittest.skipUnless(shutil.which("jq"), "no jq here")
    def test_a_sittings_acts_in_order(self):
        """All of them, once, each giving what the text says; and none in the text that was not run."""
        self.world([rec("a", anchors=[to("beta", h=h("Words of beta."))]), rec("b", anchors=[to("beta", h=h("Words of beta."))]),
                    rec("old", anchors=[{"tab": "gamma", "block": "b7", "h": "h7", "words": "w"}]),
                    rec("w", kind="work", owed_by="session")])
        self.assertTrue(self.act("ops lines check")[0].startswith("ok:"))
        # opening: the text's example, its hash made as the text makes it
        shown = self.put_file("node.json", self.act("show NODE --whole", NODE="gamma")[0])
        [hashed] = blocks(LINES, "jq -j")
        sha = subprocess.run(["sh", "-c", filled(hashed, N=0, FILE=shown)], capture_output=True, text=True,
                             check=True).stdout.split()[0]
        self.assertEqual(sha, h("Words of gamma."))
        doc = json.loads(blocks(LINES, '{"id"')[0].replace("HASH", sha).replace('"mornings"', '"gamma"'))
        new = doc["id"]
        self.do("ops lines open", FILE=self.put_file("line.json", doc))
        self.assertIn("there is a line %s already" % new,
                      self.act("ops lines open", 1, FILE=self.put_file("line.json", doc))[1])
        self.do("ops lines link", LINE="a", CHILD=new)
        self.assertEqual((self.rows()["a"][1]["children"], self.rows()[new][1]["parent"]), ([new], "a"))
        self.do("ops lines round --line LINE --state drafted", LINE=new, FILE=self.put_file("body.json", {"note": "Made up."}))
        self.do("ops lines round --line LINE --id ROUND", LINE=new, ROUND="r1")
        self.assertEqual(self.query("SELECT id, state, body FROM line_round WHERE line=?", new),
                         [("r1", "asked", '{"note":"Made up."}')])
        # the ground: a sentence changed, a page's anchor counted
        self.recorded({"ops": [{"op": "thesis", "node": "gamma", "ord": 0, "fields": {"text": "Other words."},
                                "if_seq": self.query("SELECT seq FROM node WHERE id='gamma'")[0][0]}]})
        got = self.do("ops lines moved")
        self.assertEqual(([x["id"] for x in got["moved"]], got["unjudged_anchors"]), ([new], 1))
        self.assertIn("ground-moved", self.rows()[new][1]["flags"])
        self.do("ops lines unflag", LINE=new)
        self.assertEqual(self.rows()[new][1]["anchors"][0]["h"], h("Other words."))
        # nothing to write is not sent
        out = self.act("ops lines orphans")[0]
        self.assertEqual(json.loads(out)["ops"], [])
        self.assertIn("REFUSED no ops", self.cli("write", "--from", self.put_file("none.json", out))[2])
        # the order, a line put, the queue
        got = self.do("ops lines order")
        self.assertEqual([x["id"] for x in got["session_work"]], ["w"])
        self.assertEqual({x["id"]: x["rank"] for x in got["order"]},
                         {i: b["rank"] for i, (_, b) in self.rows().items() if i != "w"})
        head = got["order"][0]["id"]
        self.assertEqual(head, "a")                                                    # it unblocks one more
        put, answered = [json.loads(b.replace("ANSWER", "r1")) for b in blocks(LINES, '{"state"')]
        self.set_fields("a", put)
        self.assertEqual(self.rows()["a"][0], "put")
        self.assertNotIn({"kind": "question", "title": "Line a"}, json.loads(self.act("ops lines queue")[0])["queue"])
        # the answer: what it bears on, what it settles, what it touches
        sweep = json.loads(self.act("ops lines sweep", LINE="a")[0])
        self.assertEqual([x["id"] for x in sweep["lines"]], [new, "b"])                # the child first, then the anchor
        self.assertNotIn("ops", sweep)
        self.set_fields("a", answered)
        self.assertEqual((self.rows()["a"][0], self.rows()["a"][1]["rank"]), ("answered", None))
        said = self.put_file("said.txt", "That is settled.")
        self.do("ops lines close LINE --sentence-file", LINE="b", FILE=said, ANSWER="r1")
        self.assertEqual(self.rows()["b"][1]["closed_by"], {"sentence": "That is settled.", "answer": "r1"})
        self.do("ops lines reopen", LINE="b")
        self.assertEqual((self.rows()["b"][0], self.rows()["b"][1]["rank"]), ("open", None))
        self.do("ops lines touch-flag", LINE="b", ANSWER="r1")
        self.assertEqual(self.rows()["b"][1]["flags"]["touched"]["answer"], "r1")
        fact = self.put_file("fact.txt", "The build was merged.")
        self.assertIn("only a line of work closes on evidence",
                      self.act("ops lines close LINE --evidence-file", 1, LINE="b", FILE=fact)[1])
        self.do("ops lines close LINE --evidence-file", LINE="w", FILE=fact)
        self.assertEqual(self.rows()["w"][0], "closed")
        # the override, its report, the week's lines, what the user chose
        self.do("ops lines order")
        last = json.loads(self.act("ops lines order")[0])["order"][-1]["id"]
        self.do("ops lines override", LINE=last, FILE=self.put_file("ground.txt", "Sooner."))
        self.assertEqual(json.loads(self.act("ops lines report")[0])["overrides"], 1)
        self.assertEqual([x["id"] for x in self.do("ops lines chunk")["shown"]], [last])
        self.do("ops lines decide LINE keep", LINE=last)
        word = self.put_file("word.txt", "One line of them.")
        self.do("ops lines decide LINE merge", LINE="old", OTHER="b", FILE=word)
        self.assertEqual((self.rows()["old"][0], self.rows()["old"][1]["answered_by"]), ("merged", "b"))
        self.do("ops lines decide LINE drop", LINE="b", FILE=word)
        self.assertEqual(self.rows()["b"][1]["decision"]["word"], "One line of them.")
        late = self.do("ops lines late", FILE=self.put_file("compared.json", COMPARED))
        self.assertTrue(late["ops"])
        self.assertEqual({o["fields"]["body"]["owed_by"] for o in late["ops"]}, {"session"})
        self.act("ops lines check")
        full = {w for w in written(LINES) if len(w.split()) > (3 if w.startswith("principal ops") else 1)}
        self.assertEqual(full - self.ran, set())

    def test_a_withdrawn_node_gives_the_warning_named(self):
        self.world([rec("a", anchors=[to("alpha", h=h("Words of alpha."))])])
        self.nodes({"aa-kid": ("user", "p1", 0, 0, []), "mid": ("user", "p1", 0, 0, ["aa-kid"])})
        self.edge("alpha", "mid")
        self.assertNotIn("WARN", self.act("ops lines order")[1])
        self.leaves_a_child(self.recorded)                # no write leaves it; a store may hold it from before
        self.sql("UPDATE node SET state='withdrawn' WHERE id='mid'")
        said = self.act("ops lines order")[1]
        named = "the first is taken as its root, and the shares stand on it"
        self.assertIn("`%s`" % named, flat(LINES))
        self.assertRegex(said, r"(?m)^WARN .*2 entries .*%s" % named)
        self.assertIn("comes of a node that stood with nothing to raise it before, since no write leaves one so", flat(LINES))

    def test_an_unreadable_graph_orders_nothing(self):
        self.world([rec("a")])
        self.sql("UPDATE node SET pressure='heavy' WHERE id='eps'")
        out, said = self.act("ops lines order", 1)
        self.assertEqual(out, "")
        for words in ("ERROR shape:", "REFUSED: the graph cannot be read"):
            self.assertIn(words, said)
            self.assertIn("`%s`" % words, flat(LINES))

    def test_a_close_needs_the_sentence(self):
        self.world([rec("a")])
        self.assertIn("REFUSED: a line is closed only by the user's sentence",
                      self.cli("ops", "lines", "close", "a", "--at", T1)[2])
        self.assertIn("only at the user's word", self.cli("ops", "lines", "decide", "a", "drop", "--at", T1)[2])

    def test_a_case_and_the_node_it_names_are_the_sittings(self):
        self.world([rec("a")])
        self.write({"ops": [
            {"op": "row", "table": "case", "key": {"id": "c-made-up"}, "fields": {"state": "open", "situation": "Made up."}},
            {"op": "row", "table": "case_node", "key": {"case": "c-made-up", "node": "beta"}, "fields": {}}]})
        self.assertEqual(self.query("SELECT cn.\"case\", n.id FROM case_node cn JOIN node n ON n.rid=cn.node"),
                         [("c-made-up", "beta")])

    def test_the_view_in_a_file(self):
        self.world([rec("a")])
        [line] = [w for w in written(BRIEF) if w.startswith("principal view")]
        out = os.path.join(self.scratch, "view.md")
        done = self.cli(*filled(line, SCOPE="all", FILE=out).split()[1:])
        self.assertEqual(done[0], 0, done)
        with open(out, encoding="utf-8") as fh:
            self.assertIn("alpha", fh.read())


class InHand(test_inhand_store.Base):
    """The work in hand, by the lines of brief.md, through `principal` itself."""

    def by_text(self, begins, code=0, **values):
        got = [w for w in written(BRIEF) if w.startswith("principal inhand " + begins)]
        self.assertEqual(len(got), 1, (begins, got))
        words = [filled(w.strip('"'), **dict({"STATE": self.dirs["one"], "T": T}, **values)) for w in got[0].split()]
        done = subprocess.run([os.path.join(ROOT, "bin", "principal"), *words[1:]], cwd=self.projects["one"],
                              capture_output=True, text=True, env=self.env(), stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(done.returncode, code, (words, done.stdout, done.stderr))
        return done.stdout

    def test_added_handed_over_listed_and_done(self):
        self.record("store")
        entry = self.by_text('add STATE "WORDS" --at', WORDS="sweep the shed").split()[0]
        self.by_text('add STATE "WORDS" --schedule', WORDS="look again at noon")
        first = self.by_text("handover", WORDS="the first hand-over").split()[0]
        self.assertIn(first, self.by_text("handover", WORDS="the second hand-over"))     # both ids are printed
        said = self.by_text("list")
        self.assertNotIn("the first hand-over", said)
        self.assertLess(said.index("the second hand-over"), said.index("sweep the shed"))
        self.assertLess(said.index("sweep the shed"), said.index("look again at noon"))
        self.by_text("done", ENTRY=entry)
        self.assertNotIn("sweep the shed", self.by_text("list"))
        self.assertEqual([e["text"] for e in self.rows()["schedule"]], ["look again at noon"])
        self.no_state_file()

    def test_the_state_tool_as_the_text_gives_it(self):
        """`where`, `open` and `scratch` with the record at the store, and the directory named as the text names it."""
        self.record("store")
        env = self.env()
        home = os.path.join(env["HOME"], ".claude")
        env["CLAUDE_CONFIG_DIR"] = home
        os.makedirs(home)
        shutil.move(os.path.join(self.config, "principal"), os.path.join(home, "principal"))
        sitting = "s203001020304"
        scratch = re.search(r"`~/(\.claude/jobs/SITTING/tmp/s)`", read(ARRANGEMENT))[1]
        values = {"SITTING": sitting, "SCRATCH": os.path.join(env["HOME"], scratch.replace("SITTING", sitting))}
        subprocess.run([sys.executable, "-B", os.path.join(HERE, "state.py"), "set", self.dirs["one"]],
                       cwd=self.projects["one"], env=env, capture_output=True, check=True, timeout=60)
        got = []
        for name in ("open", "scratch", "where"):
            [line] = [b for b in blocks(ARRANGEMENT, "python3") if "state.py " + name in b]
            words = filled(line, **values).replace("${CLAUDE_PLUGIN_ROOT}", ROOT).split()
            done = subprocess.run([sys.executable, "-B", *words[1:]], cwd=self.projects["one"], env=env,
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, (words, done.stdout, done.stderr))
            got.append(done.stdout)
        self.assertTrue(os.path.isdir(values["SCRATCH"]))
        self.assertIn(sitting, got[1])
        self.assertIn(values["SCRATCH"], got[1])
        self.assertEqual(got[2].split()[0], self.dirs["one"])


class Said(unittest.TestCase):
    """The rules of conduct, as test_office_lines and test_brief have them of today's parts, in the store's words."""

    def held(self, path, *words):
        text = flat(path)
        for w in words:
            with self.subTest(w[:60]):
                self.assertIn(w, text)

    def test_the_open_lines_have_one_home(self):
        self.held(LINES,
                  "Every open line still to be put to the user is one row of the store's lines, and nothing waits "
                  "anywhere else: not in the speaker's context, not only in a file, not only as a note on a node.",
                  "names the line's id and points to it",
                  "the open asks in the order of their `rank`, and never the session's own work",
                  "by reading the lines, and trusts them over anything it remembers",
                  "never written into a repository, the board or anything published",
                  "never queued to a clean turn unasked")

    def test_what_closes_a_line(self):
        self.held(LINES,
                  "Only the user's answer to it; or the user's own later sentence settling it in terms, the line then "
                  "closed with that sentence quoted and listed in the action context, so that the user can reopen it; "
                  "or the user dropping it.",
                  "Never because a reader predicts the answer, the speaker among them.",
                  "Where the user has said no such sentence, the line stays open, however sure a reading is.",
                  "a question, a review or a line put to the user is never closed on evidence",
                  "a proposal for the user and nothing more",
                  "the user's override always stands")

    def test_what_is_told_to_the_user(self):
        self.held(LINES,
                  'It is told to the user as a number, "anchors not judged: N", and never as "nothing moved".',
                  "It is relayed to the user as printed, whole",
                  "How the user reads one is in `page.md`.")

    def test_every_field_and_state_is_told(self):
        text = read(LINES)
        for field in ("id", "title", "kind", "state", "ask", "why", "source", "anchors", "parent", "children",
                      "answered_by", "origin", "project", "blocks", "waits_on", "cost", "owed_by", "pr", "rank"):
            self.assertIn("`%s`" % field, text)
        from hypo import lines
        for word in lines.STATES + lines.KINDS + lines.ROUND_STATES + lines.FLAGS:
            self.assertIn("`%s`" % word, text)

    def test_every_mode_is_told(self):
        import lines as tool
        modes = set(tool._parser(True)._subparsers._group_actions[0].choices)
        self.assertEqual({w.split()[3] for w in written(LINES) if w.startswith("principal ops lines ")}, modes)

    def test_the_view_is_no_record(self):
        self.held(BRIEF, "The view is an aid and not the record",
                  "Before a seal, an op or a note, the nodes it rests on are read where they stand",
                  "the user is named the user and never the human",
                  "The text is redrawn, never forced past it.",
                  "briefed with the mechanism wanted and never the occasion that prompted it",
                  "the user's own state, health, habits, relations or circumstances")

    def test_the_work_in_hand(self):
        self.held(BRIEF, "It is the project's and not one session's",
                  "The speaker keeps exactly one: rewritten whole at each batch point",
                  "what is not finished, the order of what comes next and what not to do",
                  "no sentence of the user")

    def test_the_arrangement(self):
        self.held(ARRANGEMENT, "changes only by the user's dictation: one session speaks, one kind writes the user's side",
                  "There is no directory of sealed texts.", "There are no filtered views",
                  "the user's answers as restated, never word for word",
                  "The recorder's write lands first, then the speaker's row that names its seq.",
                  "never what the user reported of the user's own life")

    def test_the_offsite_copy_is_the_nightly_backup_s(self):
        self.held(ARRANGEMENT, "| the machine's own nightly backup, with everything else it carries; no sitting starts it, and "
                  "`tools/offsite.py` only looks at how its last run ended | each night |",
                  "one `%s` names in the environment, or else the one `tools/hypo/offsite.py` names." % offsite.UNIT_ENV)
        self.assertNotIn("the last copy sent off this machine", flat(ARRANGEMENT))

    def test_the_names_the_gates_keep(self):
        spec = importlib.util.spec_from_file_location("kinds_here", os.path.join(ROOT, "hooks", "kinds.py"))
        kinds = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kinds)
        [said] = re.findall(r"No directory on the path is named(.*?), since", flat(ARRANGEMENT))
        self.assertEqual(set(re.findall(r"`(\w+)`", said)), set(kinds.SITTING))

    def test_nothing_of_the_files(self):
        """No export of the lines, no graph file, no list sent by hand, no pronoun for the user."""
        for path in (LINES, BRIEF, ARRANGEMENT):
            text = read(path)
            for word in ("--versions", "--blocks", "--outlines", "--graph", "--next-lead", "graph.json", "ArtifactData",
                         "if_version", "lines.py", "inhand.py", "brief.py", "inhand export", "inhand seed",
                         "$SCRATCH/sealed", "the principal "):
                with self.subTest(path=path, word=word):
                    self.assertNotIn(word, text)
            self.assertNotRegex(text, r"\b(?:he|she|his|him|hers)\b")


if __name__ == "__main__":
    unittest.main()
