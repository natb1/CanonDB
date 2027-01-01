"""The opening at the store, as its text gives it (skills/office-hours/store/opening.md): the order of its steps, the words it
relays, no reading of the notebook by the speaking session; and every command line of it run over a made-up home, in a made-up
sitting, with made-up helpers. Temporary homes and made-up data only.

Run: cd tools && python3 -B -m unittest test_text_opening"""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
import test_docs_gate as gates  # noqa: E402
import test_offsite  # noqa: E402
import test_progress  # noqa: E402  (the modules, not their classes: their tests are not this file's)
import test_store_frozen as made  # noqa: E402
import test_text_store as S  # noqa: E402
from hypo import board, progress, record  # noqa: E402
from store import core, transfer  # noqa: E402

PATH = S.OH + "store/opening.md"
with open(os.path.join(S.ROOT, PATH), encoding="utf-8") as _fh:
    TEXT = _fh.read()
SID = test_progress.SID
SWITCH, RECORD, CORE = (S._read(S.ROOT, p) for p in (S.SWITCH, S.RECORD, S.CORE))

#: what must stand, in this order
ORDER = ("tools/state.py scratch", "\nprincipal progress status", "\nprincipal board status", "\nprincipal inhand list STATE",
         "\nprincipal owed", "\nprincipal lines", "\nprincipal rows intent", "\nprincipal rows case", "\nprincipal rows seal",
         "before anything new is asked, sealed or written", "tools/offsite.py last", "\nprincipal check\n",
         "\nprincipal reading shares", "\nprincipal reading residue --by-share", "\nprincipal reading divergence",
         "\nprincipal reading digest", "\nprincipal switch revs compare --helper ID --helper ID",
         "\nprincipal ops lines late --compare FILE --at T", "\nprincipal write --from FILE",
         "\nprincipal switch revs late --helper ID --node NODE --out FILE", "\nprincipal smoke status",
         "\nprincipal inhand hold STATE", "`ArtifactComments`", "## 6. The report")
WORDS = ("revs-reread", "revs-old", "revs-missing", "revs-no-transcript", "revs-other-form", "revs-not-saved", "late-ai",
         "late-no-line", "late-not-whole", "intent-live", "STORE OWED")
#: sentences that carry a rule
RULES = ("never from what a session before it held in its context",
         "No step is marked done that was not, nor from what an earlier session is remembered to have done.",
         "Resume at the first step the status names not done, a blocked one among them, and do again nothing it shows done.",
         "The store's copies go offsite with the machine's own nightly backup.", "None of the other four holds the opening",
         "It starts and writes nothing", "nothing is started to mend one",
         "Exit 0, the last run ended well, and the copies made before it began went with it. Two times are printed, the run's "
         "end first and then its beginning: the last close's copy is among them where that close was before the second, when "
         "the run began, and not where it was only before the end. Exit 1, it did not end well, or that is not known. Exit 3, a "
         "run is under way. Exit 4, there is nothing to look for. Exit 2, it could not be told where the record is:",
         "Exit 1 means findings, not a failure.", "This session reads no tab itself.", "It is done once a day",
         "until two sittings have been held and `days`, which the comparison prints, is 14 or more; both must hold",
         "the end is never read off it", "A second comparison on the same day adds nothing.", "at most 40 tabs a file",
         "the line it gives first in every launch", "None of them means that nothing changed.",
         "This session never reads it: `late-ai` is the refusal.", "No step of this opening needs it whole: go on.",
         "tell the user which part is not loaded", "`no`: the action stands.", "blocks nothing",
         "Take them:", "The page is not watched, and it is read again at each resume.")


def flat(text):
    return re.sub(r"\s+", " ", text)


def faults(text) -> list:
    """What of the opening's own rules `text` breaks."""
    out, at = [], 0
    for piece in ORDER:
        got = text.find(piece, at)
        if got < 0:
            out.append("order: " + piece.strip())
        else:
            at = got
    out += ["word: " + w for w in WORDS if "`%s`" % w not in text]
    out += ["rule: " + r for r in RULES if r not in flat(text)]
    if re.search(r"offsite\.py (?!last\b)", text):
        out.append("the nightly backup is looked at as a close does")
    out += ["docs: " + m for m in re.findall(r"mcp__\w+|\bDocs\b|\bsinceRev\b", text)]
    for m in re.finditer(r"`fetch` job", text):
        if not re.search(r"`purpose` `(?:revs|late)`", flat(text[m.start():m.start() + 60])):
            out.append("a fetch with no purpose, or another")
    out += ["fetch: " + p for p in re.findall(r"`purpose` `([\w-]+)`", flat(text)) if p not in board.FETCH_PURPOSES]
    named = set(re.findall(r"`([a-z-]+)`", text))
    out += ["step: " + n for n in progress.NAMES if n not in named]
    said = re.search(r"Some steps are done once for the sitting; (.*?) are done again", flat(text))
    each = {n for n, k in progress.KIND.items() if k == progress.SESSION}
    if not said or set(re.findall(r"`([a-z-]+)`", said[1])) != each:
        out.append("the steps done again by each session")
    return out


class Words(unittest.TestCase):
    def test_the_opening_holds_its_rules(self):
        self.assertEqual(faults(TEXT), [])

    def test_a_wrong_text_is_seen(self):
        for old, new, want in (
                ("tools/offsite.py last", "tools/offsite.py check", "the nightly backup is looked at as"),
                ("\nprincipal rows intent\n", "\n", "order: principal rows intent"),
                ("\nprincipal check\n", "\n", "order: principal check"),
                ("`revs-reread`", "a word", "word: revs-reread"), ("`late-ai`", "a word", "word: late-ai"),
                ("inputs `purpose` `revs`", "inputs", "a fetch with no purpose"),
                ("`purpose` `late`, `helper`", "`purpose` `views`, `helper`", "fetch: views"),
                ("reads no tab itself", "reads the tabs", "rule: This session reads no tab"),
                ("`comments` and `predictions` are done again", "`comments` are done again", "the steps done again"),
                ("both must hold", "either is enough", "rule: until two sittings"),
                ("## 6. The report", "Read it with the Docs tool.\n\n## 6. The report", "docs: Docs"),
                ("not a failure", "a failure", "rule: Exit 1 means"), ("`reach-read`", "it", "step: reach-read")):
            with self.subTest(old):
                self.assertIn(old, TEXT)
                got = faults(TEXT.replace(old, new))
                self.assertTrue([f for f in got if f.startswith(want)], got)

    def test_what_is_unfinished_comes_before_what_is_new(self):
        """The table of what a session left is before the last copy, the check, a job and the first action."""
        table = TEXT.index("| what is found | what is done |")
        for later in ("## 2. ", "## 3. ", "## 4. ", "## 5. ", "Then the first action is put"):
            self.assertLess(table, TEXT.index(later), later)


class TheNight(gates.LineBase):
    """Step 14 of the switch night by its own words, through both gates (test_docs_gate.py's made-up home); and the way back
    to it after a compaction."""

    hooks, deniers = gates.Line.hooks, gates.Line.deniers

    def step(self):
        return flat(SWITCH[SWITCH.index("## 14. "):SWITCH.index("## 15. ")])

    def test_the_words_of_step_14(self):
        said = self.step()
        for words in ("this session makes the one edit itself, and no recorder or other helper",
                      "nothing was sent, and the opening still stands", "the opening is spent. Read the tab again",
                      "open again, by 2, and one more update", "the plugin loaded is older than this text",
                      "one id, the lease tab's. More than one is a stop",
                      "A second tab of the lease's name, or a tab under it, is listed here, and is a stop as any other",
                      "write those ids, one a line, to the new `tabs` file of one more job"):
            self.assertIn(words, said)
        self.assertNotIn("an older gate stands in the way", said)
        self.assertLess(said.index("**Three checks**"), said.index("principal switch line open"))
        for key in ("changed", "gone", "new", "left_out", "no_rev"):
            self.assertIn("- `%s`:" % key, said)
        for prefix in gates.SERVERS[:2]:
            self.assertIn("`%s`" % prefix, said)

    def test_a_refused_edit_keeps_the_opening_and_a_sent_one_spends_it(self):
        other = gates.edit(payload={"name": "Another name"})
        self.open()
        self.assertTrue(self.alone(other).startswith("only the recorder writes the notebook"))
        self.assertIn("notebook-gate", self.deniers(other))
        self.assertTrue(os.path.exists(self.path))
        self.key(gates.OTHER, frozen=True)                             # the first of the three checks
        self.assertIn("notebook-gate", self.deniers())
        self.key(gates.DOC, frozen=True, ai_root=[gates.AI_TAB])
        # the second: under another server's name the notebook's own gate is not started, and the other lets nothing by
        self.assertTrue(self.g.decide(self.call(tool=gates.SERVERS[2] + "update"), self.env))
        self.assertEqual(self.deniers(), set())
        self.assertFalse(os.path.exists(self.path))                    # spent, whatever the service then said
        self.open()
        self.assertEqual(self.deniers(), set())

    def test_the_sentence_through_the_convention_gate(self):
        line = [ln for ln in SWITCH.split("\n") if ln.startswith("python3 ") and "convention-gate.py" in ln]
        self.assertEqual(len(line), 1)

        def gate(content):
            ti = gates.step14()
            ti["payload"]["ops"][0]["source"]["from"]["content"] = content or ti["payload"]["ops"][0]["source"]["from"]["content"]
            call = os.path.join(self.p, "call.json")
            with open(call, "w", encoding="utf-8") as fh:
                json.dump({"tool_name": gates.SERVERS[0] + "update", "cwd": self.p, "tool_input": ti}, fh)
            done = subprocess.run(["/bin/sh", "-c", re.sub(r"\bCALL\b", call, line[0])], env=self.env, cwd=self.p,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout.strip()
        self.assertEqual(gate(None), "{}")
        self.assertIn("deny", gate("# Ask the human whether the made-up lamp is lit."))

    def test_the_trial_write_of_step_4(self):
        """Either sentence, from an ordinary session too: what the text rests the freeze on where one alone is shown."""
        trial = {"ref": {"object": "node", "id": gates.BODY}, "container": {"kind": "project", "id": gates.DOC},
                 "engine": "prose", "payload": {"ifRev": 0, "ops": []}}
        for agent in (gates.INTERVIEWER, None):
            self.assertLessEqual({"notebook-gate", "docs-write-gate"}, self.deniers(trial, agent=agent))
        self.key(gates.DOC)
        gates.record.set_flag(gates.USER, frozen="", home=self.h)
        self.assertEqual(self.deniers(trial, agent=None), set())
        self.assertIn("it must be denied too, by either sentence, since with nothing frozen no gate denies it there", flat(SWITCH))

    def test_the_directories_of_the_page_s_data(self):
        self.assertIn("DIR_OLD, DIR_COPY, DIR_NOW and the DIR of step 13, are each a new one under `$SCRATCH/speaker/`",
                      flat(SWITCH))

    def test_after_a_compaction_the_night_is_gone_back_to(self):
        row = RECORD[RECORD.index("### `store`"):RECORD.index("### `moving`")]
        self.assertIn("\nprincipal inhand list STATE\n", row)
        for words in ("a sitting's first act here is to read its work in hand, before that role and that file",
                      "Where an entry says that the switch night is under way, the night is not over: read `store/switch.md`"):
            self.assertIn(words, flat(row))
        after = flat(CORE[CORE.index("## After a compaction"):CORE.index("## Before anything")])
        first = after.index("The first act is `principal inhand list STATE`, alone in its call")
        self.assertLess(after.index("`store/switch.md` is read, whole, before this file"), after.index("Nothing is done from"))
        self.assertLess(first, after.index("1. `${CLAUDE_PLUGIN_ROOT}"))
        self.assertIn("a sentence saying that the switch night is under way", flat(SWITCH))

    def test_what_the_hook_no_longer_says_of_a_withdrawal(self):
        self.assertIn("take its `seq`, and give no new job.", flat(RECORD))
        self.assertNotIn("may then call the withdrawal itself", flat(RECORD))


class Run(test_progress.Base):
    """The lines of the text, taken out of it, their capitals filled, run by bin/principal in a made-up sitting."""

    def setUp(self):
        super().setUp()
        self.h = os.path.join(self.env["HOME"], ".claude", "principal")
        self.env.update(PRINCIPAL_HOME=self.h, CLAUDE_CODE_SESSION_ID=made.SESSION)
        self.env.pop("PRINCIPAL_CALL", None)
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": made.DOC, "conventions": "wording"}, fh)
        self.open_sitting()
        core.init(self.h)
        record.set_made_up(self.h, "store")
        p = mock.patch.dict(os.environ, self.env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        with open(os.path.join(HERE, "fixtures", "valid.json"), encoding="utf-8") as fh:
            graph = json.load(fh)
        for q in graph["questions"]:
            q["body"] = "b-" + q["id"]
        transfer.import_graph(None, actor=kit.IMPORTER, home=self.h, payload=json.dumps(graph).encode(),
                              ai_tabs={graph["questions"][-1]["tab"]})
        record.set_flag(made.USER, frozen=made.DOC, home=self.h)
        self.sess = os.path.join(self.env["HOME"], ".claude", "projects", "-made-up", made.SESSION)
        for d in ("subagents", "tool-results"):
            os.makedirs(os.path.join(self.sess, d))
        self.tabs = {q["body"]: (q["id"], 1) for q in graph["questions"]}
        self.ai, self.user = graph["questions"][-1]["body"], graph["questions"][0]["body"]
        self.ran = set()
        self.said = {re.sub(r"\s+", " ", c.text) for c in S.commands(PATH)}

    def go(self, line, code=0, **fill):
        """A line of the text as it stands there, run as the sitting; what it printed."""
        self.assertIn(line, self.said, "the text has no such line")
        self.ran.add(line)
        words = [fill.get(w, w) for w in line.split()]
        env = dict(self.env, PRINCIPAL_CALL=kit.call(self.h, "sitting", session=made.SESSION)["PRINCIPAL_CALL"])
        done = subprocess.run([os.path.join(S.ROOT, "bin", "principal")] + words[1:], cwd=self.project, env=env,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, code, (line, done.stdout, done.stderr))
        return done

    def file(self, name, data):
        path = os.path.join(self.scratch, "speaker", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def put(self, helper, script):
        return made.Reads.put(self, helper, script)

    def script(self):
        return made.Script(datetime.datetime.now(datetime.timezone.utc))

    def row(self, table, key, fields):
        core.attempt("write", kit.actor("sitting", "sess-old"), json.dumps([table, key]).encode(),
                     lambda t: t.put(table, key, {**fields, "seq": t.seq}), home=self.h)

    def switch(self, *words):
        env = dict(self.env, PRINCIPAL_CALL=kit.call(self.h, "sitting", session=made.SESSION)["PRINCIPAL_CALL"])
        done = subprocess.run([os.path.join(S.ROOT, "bin", "principal"), "switch", *words], cwd=self.project, env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def later(self):
        """The marks a read is set against are cut to their second: a second later than now."""
        import time
        time.sleep(1.1)

    def test_the_opening_from_its_first_line_to_its_last(self):
        go = self.go
        T = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        # 1. what stands
        self.assertIn(SID, self.tool("state.py", "scratch").stdout)
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.state)
        self.assertIn("Next: agents.", go("principal progress status").stdout)
        self.assertIn("no board stands yet", go("principal board status", 1).stdout)
        self.assertIn("Work in hand", go("principal inhand list STATE", STATE=self.state).stdout)
        self.assertEqual(json.loads(go("principal owed").stdout)["owed"], [])
        go("principal lines")
        i = "i0123456789ab"
        self.row("intent", {"id": i}, {"session": "sess-silent", "what": "send a made-up card"})
        self.row("intent", {"id": i[:-1] + "c"}, {"session": "sess-old", "what": "send another"})   # it wrote just now
        got = json.loads(go("principal rows intent").stdout)["rows"]
        self.assertEqual([(r["id"], r["left"]) for r in got], [(i, True), (i[:-1] + "c", True)])
        go("principal done ID --left", ID=i)
        self.assertEqual([r["id"] for r in json.loads(go("principal rows intent").stdout)["rows"]], [i[:-1] + "c"])
        self.assertIn("intent-live", go("principal done ID --left", 4, ID=i[:-1] + "c").stderr)
        digest = json.loads(go("principal reading predictions").stdout)["digest"]
        env = dict(self.env, PRINCIPAL_CALL=kit.call(self.h, "sitting", session=made.SESSION)["PRINCIPAL_CALL"])
        sealed = subprocess.run([os.path.join(S.ROOT, "bin", "principal"), "seal-own", "--question",
                                 self.file("q.md", "May the made-up lamp be lit?"), "--prediction",
                                 self.file("p.md", "yes, for a made-up reason"), "--read", digest], env=env,
                                cwd=self.project, capture_output=True, text=True, timeout=60)
        seal = json.loads(sealed.stdout)["seal"]
        rows = json.loads(go("principal rows seal").stdout)["rows"]
        self.assertEqual([(r["id"], r["state"], r["case"]) for r in rows], [(seal, "sealed", None)])
        go("principal seal-own --give-up SEAL", SEAL=seal)
        self.assertEqual(json.loads(go("principal rows seal").stdout)["rows"], [])
        self.assertEqual((json.loads(go("principal rows case").stdout)["rows"],
                          json.loads(go("principal rows proposal").stdout)["rows"]), ([], []))
        self.assertIn("no such row", go("principal rows page ordo/current", 4).stderr)
        self.row("page_doc", {"owner": "principal", "name": "ordo/current"},
                 {"body": json.dumps({"next": {"reload": "a" * 40, "put_at": T}})})
        card = json.loads(go("principal rows page ordo/current").stdout)["row"]["body"]["next"]
        asked = self.tool("reload.py", "check", card["reload"], "--put-at", card["put_at"], code=2)
        self.assertTrue(asked.stderr.startswith("REFUSED"), asked.stderr)
        # 2. the nightly backup, by a stand-in: no real unit is reached
        d = test_offsite.stub_dir(self, test_offsite.unit_shows(**test_offsite.GOOD))
        said = self.tool("offsite.py", "last", env=dict(self.env, PATH=d)).stdout
        self.assertRegex(said, r"ended well at \S+; .* made before it began, at \S+, went with it")      # the end, then the beginning
        # 3. the check and the readings
        found = go("principal check", self.check_exit())
        self.assertLessEqual({"text", "side_ai", "errors"}, set(json.loads(found.stdout)))
        for line in ("shares", "residue --by-share", "divergence", "digest"):
            go("principal reading " + line)
        # 4. late writes
        self.late(T)
        # 5. smoke, timed jobs, comments
        self.assertIn("no passing record", go("principal smoke status", 1).stdout)
        self.assertIn("no launch was read", go("principal smoke check --since T", 1, T=T).stdout)
        go("principal smoke seen --by SITTING", SITTING=SID)
        go("principal inhand hold STATE", STATE=self.state)
        go("principal inhand timed STATE --no-scheduler", STATE=self.state)
        go("principal inhand comments STATE --read T", STATE=self.state, T=T)
        # the marks
        for name in progress.NAMES[:-1]:
            go("principal progress done STEP", STEP=name)
        go("principal progress blocked STEP --reason WORDS", STEP="report", WORDS="made-up")
        self.assertIn("Next: report.", go("principal progress status").stdout)
        self.assertEqual(self.said - self.ran, {"principal show ID", "principal board show ID", "principal board retry ID",
                                                "principal rows round --line LINE", "principal find", "principal health"})

    def check_exit(self):
        env = dict(self.env, PRINCIPAL_CALL=kit.call(self.h, "checker", session=made.SESSION)["PRINCIPAL_CALL"])
        return subprocess.run([os.path.join(S.ROOT, "bin", "principal"), "check"], cwd=self.project, env=env,
                              capture_output=True, timeout=60).returncode

    def unread(self, look):
        """The revisions saved, spoiled for a moment: each table's word for it, and what is tried again after."""
        path = os.path.join(self.h, "switch", "revs.json")
        with open(path, encoding="utf-8") as fh:
            was = fh.read()
        for bad, word in (("[]", "revs-unread"), (was.replace(json.loads(was)["freeze_id"], "another"), "revs-other-freeze")):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(bad)
            self.assertIn(word, look("save", "save", 4).stderr)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(was)

    def late(self, T):
        go, compare = self.go, "principal switch revs compare --helper ID --helper ID"
        both = "principal switch revs compare --helper %s --helper %s"

        def look(a, b, code=0):
            """The one line, each of its two ids filled."""
            self.said.add(both % (a, b))
            self.ran |= {compare, both % (a, b)}
            return go(both % (a, b), code)
        self.assertIn(compare, self.said)
        self.assertIn("revs-not-saved", look("h1", "h2", 4).stderr)
        self.switch("line", "open")
        self.switch("line", "done")
        self.later()
        self.put("save", self.script().every(self.tabs))
        self.switch("revs", "save", "--helper", "save")
        self.assertIn("revs-old", look("save", "save", 4).stderr)
        self.unread(look)
        self.later()
        now = {**self.tabs, self.user: ("ti-esti", 2), self.ai: ("x", 3), "b-new": ("New", 1)}
        gone = sorted(set(self.tabs) - {self.user, self.ai})[0]
        del now[gone]
        self.put("one", self.script().every(now, skip=("b-new",)))
        self.assertIn("revs-no-transcript", look("one", "nobody", 4).stderr)
        self.assertRegex(look("one", "one", 4).stderr, r"revs-missing: 1 of \d+ tabs .*: b-new\b")    # named, as the text says
        self.put("two", self.script().list(now).outline("b-new", 1).errored("b-new"))
        again = look("one", "two", 4)
        self.assertIn("revs-reread", again.stderr)
        self.assertEqual(json.loads(again.stdout)["reread_tabs"], ["b-new"])
        ops = "principal ops lines late --compare FILE --at T"
        go(ops, 64, FILE=json.loads(again.stdout)["file"], T=T)                     # its file is not used
        self.put("two", self.script().list(now).outline("b-new", 1))
        got = json.loads(look("one", "two").stdout)
        self.assertEqual({k: [(r["node"], r["side"]) for r in got[k]] for k in ("changed", "gone", "new")},
                         {"changed": sorted([(self.user, "user"), (self.ai, "ai")]), "gone": [(gone, "user")],
                          "new": [("b-new", "unknown")]})
        self.assertIsInstance(got["days"], int)
        made_ops = go(ops, FILE=got["file"], T=T).stdout
        self.assertEqual(len(json.loads(made_ops)["ops"]), 4)
        lifted = "principal switch revs late --helper ID --node NODE --out FILE"
        self.put("whole", self.script().view(self.user, 2, "made-up words").view(self.ai, 3, "made-up words"))
        out = os.path.join(self.scratch, "speaker", "late.xml")
        self.assertIn("late-no-line", go(lifted, 4, ID="whole", NODE=self.user, FILE=out).stderr)
        go("principal write --from FILE", FILE=self.file("late.json", made_ops))    # the sitting's own rows
        self.assertIn("stands and the compare says it does not", go(ops, 1, FILE=got["file"], T=T).stderr)
        twice = json.loads(look("one", "two").stdout)
        self.assertEqual(json.loads(go(ops, FILE=twice["file"], T=T).stdout)["ops"], [])
        go(lifted, ID="whole", NODE=self.user, FILE=out)
        self.assertTrue(os.path.getsize(out))
        self.assertIn("late-ai", go(lifted, 4, ID="whole", NODE=self.ai, FILE=out + "2").stderr)
        self.assertIn("late-not-whole", go(lifted, 4, ID="whole", NODE=gone, FILE=out + "3").stderr)
        go("principal show ID --whole", ID="ti-esti")

    def test_every_refusal_of_a_look_at_the_revisions_has_its_row(self):
        """The words `frozen.py` raises where the reads are a helper's, in the table of the text that runs the command: the
        night's save, and the days' comparison."""
        code = S._read(S.ROOT, "tools/store/frozen.py")
        words = set(re.findall(r'Refused\(\s*f?"(revs-[a-z-]+): ', code)) | {"revs-reread"}
        words -= {"revs-malformed"}                                          # of the list given as a file, which no text gives
        self.assertIn("revs-unread", words)
        for text, not_said in ((SWITCH, {"revs-not-saved", "revs-other-form", "revs-other-freeze"}), (TEXT, {"revs-saved"})):
            cells = " ".join(re.findall(r"(?m)^\| (`[a-z-]+`(?:, `[a-z-]+`)*) \|", text))
            self.assertEqual({w for w in re.findall(r"`(revs-[a-z-]+)`", cells)}, words - not_said)
        row = next(ln for ln in SWITCH.split("\n") if ln.startswith("| `revs-unread` |"))
        for said in ("`HOME/switch/revs.json`", "nothing was saved now", "No session may move that file",
                     "the user, who moves it out of `HOME/switch` in a terminal"):
            self.assertIn(said, row)

    def test_the_files_of_tabs(self):
        """The text's own line writes every tab saved once, at most 40 a file, its node id alone on a line; the night's
        line does the same from the list of tabs, and the coordinator's text reads both."""
        line = re.search(r"(?m)^python3 -c .*$", TEXT)[0]
        os.makedirs(os.path.join(self.h, "switch"), exist_ok=True)
        nodes = ["b-%03d" % i for i in range(95)]
        with open(os.path.join(self.h, "switch", "revs.json"), "w") as fh:
            json.dump({"tabs": {n: ["1", None] for n in nodes}}, fh)
        with tempfile.TemporaryDirectory() as d:
            for env in (self.env, {k: v for k, v in self.env.items() if k != "PRINCIPAL_HOME"}):
                done = subprocess.run(["/bin/sh", "-c", re.sub(r"\bDIR$", d, line)], env=env, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)
            got = []
            for name in sorted(os.listdir(d)):
                with open(os.path.join(d, name), encoding="utf-8") as fh:
                    got.append(fh.read().splitlines())
        self.assertEqual([len(x) for x in got], [40, 40, 15])
        self.assertEqual([r for x in got for r in x], nodes)
        night = [ln for ln in SWITCH.split("\n") if ln.startswith("python3 -c ") and "revs-" in ln]
        self.assertEqual(len(night), 1)
        with tempfile.TemporaryDirectory() as d:
            made_list, out = os.path.join(d, "list.json"), os.path.join(d, "out")
            os.makedirs(out)
            with open(made_list, "w") as fh:
                json.dump({"files": [{"id": "t" + n, "content": {"id": n}} for n in nodes]}, fh)
            line = re.sub(r"\bLISTFILE DIR$", "%s %s" % (made_list, out), night[0])
            done = subprocess.run(["/bin/sh", "-c", line], capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout.strip()), (0, "95"), done.stderr)
            got = []
            for name in sorted(os.listdir(out)):
                with open(os.path.join(out, name), encoding="utf-8") as fh:
                    got += fh.read().splitlines()
        self.assertEqual(got, nodes)
        for part in ("agents/coordinator.md", ".claude/agents/coordinator.md"):
            self.assertIn("Each line of that file is one node id and nothing more; the form of the read is yours to write.",
                          flat(S._read(S.ROOT, part)))

    def test_the_jobs_of_a_look_are_taken(self):
        """A fetch of the two purposes, and the review of a late write, as the text gives their inputs."""
        jobs = [dict(id="%s-open-%d-%s" % (SID, n, kind), sitting=SID, batch="open", row=str(n), kind=kind, tier=tier,
                     waits_on=[], inputs=given)
                for n, (kind, tier, given) in enumerate((
                    ("fetch", "small", {"purpose": "revs", "notebook": made.DOC, "tabs": "/made/up/revs-1.txt"}),
                    ("fetch", "small", {"purpose": "late", "notebook": made.DOC, "tabs": "/made/up/late.txt"}),
                    ("review", "full", {"purpose": "late", "helper": "a1b2", "node": "b-new"})), 1)]
        self.env["PRINCIPAL_CALL"] = kit.call(self.h, "sitting", session=made.SESSION)["PRINCIPAL_CALL"]
        self.tool("board.py", "init", "--notebook", made.DOC)
        self.tool("board.py", "add", "--jobs", self.file("jobs.json", jobs))
        jobs = [dict(jobs[0], id=SID + "-open-9-fetch", row="9", inputs={"notebook": made.DOC, "tabs": "/made/up/x"})]
        self.assertIn("retired-kind", self.tool("board.py", "add", "--jobs", self.file("jobs.json", jobs), code=1).stdout)


if __name__ == "__main__":
    unittest.main()
