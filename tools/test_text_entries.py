"""C8: the store text of anticipate, consult, bootstrap and interview, run as it is written. Every command line of the
four files is run once, as its kind, by the program itself on a made-up store; what a kind has no right to is refused by
the store and told by no text; the rules of conduct of the old files stand in the new. Made-up data only."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
import test_text_store as S  # noqa: E402
from store import core  # noqa: E402

ROOT = os.path.dirname(HERE)
KINDS = ("anticipate", "consult", "bootstrap", "interview")
CLI = os.path.join(HERE, "store", "cli.py")
#: what reads a node or names one, and the reads of the rest of the record
NODE_READS = {"show", "find", "near", "names", "view", "export", "lines", "owed", "reading"}
#: what writes, by the call; `ops` makes ops and writes none
WRITES = {"write", "ops", "admit", "draft-question", "intend", "done", "undo", "seal-turn", "seal-own", "grade", "answer"}


def path(kind):
    return "skills/%s/store.md" % kind


def text(kind):
    with open(os.path.join(ROOT, path(kind)), encoding="utf-8") as fh:
        return fh.read()


def flat(kind):
    return " ".join(text(kind).split())


def lines(kind):
    """The command lines in the text's code blocks, the owner's own left out."""
    return [c.text for c in S.commands(path(kind)) if c.block is not None and not c.handed]


def words_of(kind):
    """The command words the text has the session run, in a block or in the prose."""
    return {c.text.split()[1] for c in S.commands(path(kind)) if not c.handed}


class Rig(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        kit.seed(self.h)
        top = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, top, True)
        self.scratch, self.repo = os.path.join(top, "made-up", "scratchpad"), os.path.join(top, "repo")
        os.makedirs(self.scratch)
        os.makedirs(self.repo)
        for c in (["init", "-q"], ["remote", "add", "origin", "https://github.com/made/up.git"]):
            subprocess.run(["git", *c], cwd=self.repo, check=True)
        open(os.path.join(self.repo, "one.py"), "w").close()
        subprocess.run(["git", "add", "one.py"], cwd=self.repo, check=True)

    def file(self, name, body):
        p = os.path.join(self.scratch, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(body if isinstance(body, str) else json.dumps(body))
        return p

    def run_(self, kind, line, session="s1", **given):
        """The text's line, its placeholders filled, by the program: (exit, stdout, stderr)."""
        for k in sorted(given, key=len, reverse=True):
            line = re.sub(r"(?<![\w$.{-])%s(?![\w}])" % k, lambda _m, v=given[k]: str(v), line)
        words = S._shell(line)
        done = subprocess.run([sys.executable, "-B", CLI, *words], cwd=self.repo, capture_output=True, text=True,
                              env=dict(kit.call(self.h, kind, session), TMPDIR="/tmp"))
        return done.returncode, done.stdout, done.stderr

    def ok(self, kind, line, **given):
        code, out, err = self.run_(kind, line, **given)
        self.assertEqual(code, 0, "%s: %s%s" % (line, out, err))
        return out

    def line(self, kind, start):
        """The one line of the text that begins so."""
        whole = "principal " + start
        got = [c for c in lines(kind) if c == whole] or [c for c in lines(kind) if c.startswith(whole)]
        self.assertEqual(len(got), 1, (kind, start, got))
        return got[0]


class EveryLine(Rig):
    """Each line of each text is run, and none is left out of `ran`."""

    def reads(self, kind, starts):
        for start, given in starts:
            self.ok(kind, self.line(kind, start), **given)
        return {self.line(kind, s) for s, _ in starts}

    READS = (("role", {}), ("find", {"WORDS": "made-up words"}), ("names", {}), ("names PROJECT", {"PROJECT": "p1"}),
             ("near", {"NODE": "beta"}), ("show", {"NODE": "alpha"}), ("rows case --all", {}), ("rows case ID", {"ID": "c1"}))

    def test_consult(self):
        self.assertEqual(self.reads("consult", self.READS), set(lines("consult")))

    def test_the_projects_in_their_order_and_a_node_by_a_word_of_its_note(self):
        core.attempt("import", kit.IMPORTER, b"{}", lambda t: [
            t.put("project", {"owner": core.DEFAULT_OWNER, "id": n}, {"ord": o}) for n, o in (("p1", 2), ("early", 1))],
            home=self.h)
        core.write([{"op": "item", "node": "beta", "kind": "note", "if_seq": 1, "fields": {
            "body": {"section": "thesis", "body": "a made-up zyzzyva"}}},
            {"op": "node", "id": "zeta", "side": "user", "root": 1, "fields": {"question": "what is zeta", "project": "early"}}],
            kit.actor("principal"), home=self.h)
        for kind in ("consult", "anticipate"):
            with self.subTest(kind):
                self.assertEqual(json.loads(self.ok(kind, self.line(kind, "names")))["projects"], ["early", "p1"])
                got = json.loads(self.ok(kind, self.line(kind, "find"), WORDS="zyzzyva"))["nodes"]
                self.assertEqual([n["id"] for n in got], ["beta"])
                self.has(kind, "The projects, in their order, the earliest first:",
                         "in its question, its answers, its notes, its works or its definitions")

    def has(self, kind, *phrases):
        for phrase in phrases:
            self.assertIn(phrase, flat(kind), kind)

    def test_the_case_a_consult_reads_is_whole(self):
        row = json.loads(self.ok("consult", self.line("consult", "rows case ID"), ID="c1"))["row"]
        self.assertEqual([row["situation"], row["verdict"], row["reason"], row["nodes"][0]["node"]],
                         ["a made-up situation of an errand", "go ahead", "a made-up reason", "alpha"])

    def test_anticipate(self):
        ran = self.reads("anticipate", self.READS + (("lines", {}),))
        body = re.search(r'`(\{"aporia": "TEXT"\})`', flat("anticipate"))[1]
        made = self.ok("anticipate", self.line("anticipate", "ops lines round"), LINE="L1",
                       FILE=self.file("body.json", body.replace("TEXT", "what the record leaves open")))
        owed = next(b for b in S.pieces(text("anticipate"))[0] if '"op"' in "\n".join(b.lines))
        for name, ops in (("round.json", made), ("owed.json", "\n".join(owed.lines).replace("TEXT", "a made-up gap"))):
            self.ok("anticipate", self.line("anticipate", "write"), OPS=self.file(name, ops))
        ran |= {self.line("anticipate", "ops lines round"), self.line("anticipate", "write")}
        self.assertEqual(ran, set(lines("anticipate")))
        self.assertEqual([o["text"] for o in json.loads(self.ok("anticipate", "principal owed"))["owed"]], ["a made-up gap"])
        rounds = json.loads(self.ok("anticipate", "principal rows round --line L1"))["rows"]
        self.assertEqual([(r["id"], r["state"]) for r in rounds], [("r1", "drafted")])

    def test_bootstrap(self):
        k = "bootstrap"
        ran = self.reads(k, (("role", {}), ("find", {"WORDS": "made-up words"})))
        show, write = self.line(k, "show"), self.line(k, "write")

        def make(start, **given):
            read = self.file("read.json", self.ok(k, show, NODE="alpha"))
            made = self.ok(k, self.line(k, start), READ=read, NODE="alpha", PART="application:0:0", **given)
            self.ok(k, write, OPS=self.file("ops.json", made))
            ran.add(self.line(k, start))
            return json.loads(self.ok(k, show, NODE="alpha"))["applications"]
        link = "https://github.com/made/up/blob/main/%s"
        got = make("ops application insert", NAME="gauge", FILE=self.file("w.txt", "a gauge of the shed"),
                   HEADLINE="'alpha holds'", LINK="'not yet written'")
        self.assertEqual([(a["name"], a["what"], a["link"], a["standing"]) for a in got],
                         [("gauge", "a gauge of the shed", "not yet written", "postulate")])
        gaps = self.ok(k, self.line(k, "reading gaps"), OWNER="made", NAME="up")
        self.assertRegex(gaps, r"alpha +gauge +not yet written")
        self.assertIn("files nothing accounts for: 1\n  one.py", gaps)
        got = make("ops application replace", LINK=link % "one.py", FILE=self.file("w.txt", "a better gauge"))
        self.assertEqual([(a["what"], a["link"], a["standing"]) for a in got],
                         [("a better gauge", link % "one.py", "postulate")])
        gaps = self.ok(k, self.line(k, "reading gaps"), OWNER="made", NAME="up")
        self.assertRegex(gaps, r"alpha +gauge +present")
        self.assertIn("files nothing accounts for: 0", gaps)
        self.assertEqual(make("ops application delete"), [])
        self.assertEqual(ran | {show, write, self.line(k, "reading gaps")}, set(lines(k)))

    def test_bootstrap_what_the_text_says_is_refused(self):
        said, k = flat("bootstrap"), "bootstrap"
        read = self.file("read.json", self.ok(k, self.line(k, "show"), NODE="alpha"))
        insert = "principal ops application insert %s --after alpha --name gauge --what w --link l --standing postulate" % read
        for line, words in (
                ("principal ops application mend %s --heading application:0:0" % read, "mend has no meaning at the store"),
                (insert + " --thesis nothing", "0 answers of NODE are headed")):
            code, _, err = self.run_(k, line)
            self.assertEqual(code, 1, line)
            self.assertIn(words.replace("NODE", "alpha"), err)
            self.assertIn("`%s`" % words, said)
        self.ok(k, self.line(k, "write"), OPS=self.file("o.json", self.ok(k, insert + " --thesis 'alpha holds'")))
        read = self.file("read.json", self.ok(k, self.line(k, "show"), NODE="alpha"))
        for more, words in (("--clause x", "--clause has no meaning at the store"),
                            ("--thesis 'alpha agreed'", "an application moved to another answer is one row dropped and one written")):
            code, _, err = self.run_(k, "principal ops application replace %s --block application:0:0 %s" % (read, more))
            self.assertEqual(code, 1, more)
            self.assertIn(words, err)
            self.assertIn("`%s`" % words, said)


class Interview(Rig):
    K = "interview"

    def file_of(self, n, words, section="admissions"):
        shape = next(b for b in S.pieces(text(self.K))[0] if '"section"' in "\n".join(b.lines))
        return self.file("a%d.json" % n, "\n".join(shape.lines).replace("SECTION", section).replace("TEXT", words))

    def admit(self, n, words, lid=None, **kw):
        """Admission `n` by the text's own line, the first or the next one."""
        first = self.line(self.K, "admit --n 1")
        later = self.line(self.K, "admit --n N")
        return self.run_(self.K, first if lid is None else later, FILE=self.file_of(n, words), N=n, LINE=lid, **kw)

    def three(self):
        code, out, err = self.admit(1, "the question as it was put")
        self.assertEqual(code, 0, err)
        lid = json.loads(out)["line"]
        for n, words in ((2, "a made-up admission"), (3, "another made-up admission")):
            code, _, err = self.admit(n, words, lid)
            self.assertEqual(code, 0, err)
        return lid

    def test_every_line(self):
        self.ok(self.K, self.line(self.K, "role"))
        lid = self.three()
        rows = [c for c in lines(self.K) if c.startswith("principal rows")]
        self.assertEqual(rows, ["principal rows round", "principal rows round rN"])
        self.assertEqual([r["id"] for r in json.loads(self.ok(self.K, rows[0]))["rows"]], ["r1", "r2", "r3"])
        body = json.loads(self.ok(self.K, rows[1].replace("rN", "r2")))["row"]["body"]
        self.assertEqual(body, {"section": "admissions", "text": "a made-up admission"})
        code, _, err = self.admit(3, "not the third", lid)
        self.ok(self.K, self.line(self.K, "withdraw"), ID=re.search(r"\(attempt (\w+)\)", err)[1])
        self.assertEqual(len(lines(self.K)), 6)
        for more in ("", " r1"):                          # as the text has the comparing run and the terminal read it
            self.ok("dictate", "principal rows round%s --line %s" % (more, lid), session="s2")

    def test_a_repeat_a_gap_and_the_other_refusals_are_named(self):
        """Each word the program gives stands in the text's table, and the table holds no other."""
        lid = self.three()
        code, out, _ = self.admit(3, "another made-up admission", lid)
        self.assertEqual((code, json.loads(out)["already"]), (0, True))
        self.assertIn('`"already": true`', text(self.K))
        got = {"admission-shape": self.run_(self.K, "principal admit --n 4 --from " + self.file("bad.json", {"text": "x"})),
               "n-taken": self.admit(3, "not the third", lid), "n-gap": self.admit(5, "too soon", lid),
               "line-stands": self.run_(self.K, "principal admit --n 1 --from " + self.file_of(6, "another first")),
               "not-yours": self.admit(4, "on another's line", "L1")}
        self.assertEqual(self.admit(1, "a second question")[0], 0)
        got["line-which"] = self.run_(self.K, "principal admit --n 2 --from " + self.file_of(7, "of which"))
        got["round-which"] = self.run_(self.K, "principal rows round r1")
        table = set(re.findall(r"^\| `([a-z-]+)` \|", text(self.K), re.M))
        self.assertEqual(table, set(got))
        for word, (code, _, err) in got.items():
            self.assertEqual(code, 4, word)
            self.assertIn("REFUSED %s: " % word, err)

    def test_what_a_refusal_leaves(self):
        """Refused under the lock, a line stands and names its attempt; a file of the wrong shape leaves none."""
        lid = self.three()
        self.assertNotIn("(attempt ", self.run_(self.K, "principal admit --n 4 --from " + self.file("b.json", {"text": "x"}))[2])
        self.assertIn("(attempt ", self.admit(5, "too soon", lid)[2])
        self.assertIn("A refusal that names an attempt has left a line", flat(self.K))

    def test_no_command_that_reads_a_node(self):
        self.assertEqual(words_of(self.K), {"role", "admit", "rows", "withdraw"})
        self.assertFalse([c.text for c in S.commands(path(self.K)) if c.text.split()[1] in NODE_READS])
        for line in ("principal show alpha", "principal find made-up", "principal names p1", "principal near alpha",
                     "principal rows case c1"):
            code, _, err = self.run_(self.K, line)
            self.assertEqual(code, 4, line + err)


class Rights(Rig):
    def test_consult_has_no_write(self):
        self.assertFalse(words_of("consult") & WRITES)
        self.assertFalse([b for b in S.pieces(text("consult"))[0] if '"op"' in "\n".join(b.lines)])
        for op in ({"op": "owed", "kind": "requirement", "text": "x"},
                   {"op": "row", "table": "line_round", "key": {"line": "L1", "id": "r1"}, "fields": {"state": "open", "body": {}}}):
            self.assertEqual(self.run_("consult", "principal write --from " + self.file("o.json", {"ops": [op]}))[0], 4)

    def test_bootstrap_writes_applications_alone(self):
        for op in ({"op": "thesis", "node": "beta", "ord": 0, "if_seq": 1, "fields": {"title": "x"}},
                   {"op": "item", "node": "beta", "kind": "note", "if_seq": 1, "fields": {"body": {"text": "x"}}},
                   {"op": "owed", "kind": "requirement", "text": "x"}):
            self.assertEqual(self.run_("bootstrap", "principal write --from " + self.file("o.json", {"ops": [op]}))[0], 4)
        self.assertEqual({c.split()[2] for c in lines("bootstrap") if c.startswith("principal ops ")}, {"application"})
        self.assertEqual(self.run_("bootstrap", "principal check")[0], 4)
        self.assertIn("owner, in the terminal: `principal check`", text("bootstrap"))
        self.assertIn("**This role writes applications and nothing else.**", flat("bootstrap"))

    def test_interview_writes_admissions_alone(self):
        for op in ({"op": "owed", "kind": "requirement", "text": "x"},
                   {"op": "row", "table": "line", "key": {"id": "L9"}, "fields": {"state": "open", "body": {}}}):
            self.assertEqual(self.run_("interview", "principal write --from " + self.file("o.json", {"ops": [op]}))[0], 4)

    def test_admissions_are_the_interview_s(self):
        for kind in ("anticipate", "consult", "bootstrap"):
            self.assertNotIn("admit", words_of(kind))
            line = "principal admit --n 1 --from " + self.file("a.json", {"section": "a", "text": "b"})
            self.assertEqual(self.run_(kind, line)[0], 4)

    def test_each_takes_its_own_role(self):
        for kind in KINDS:
            self.assertEqual(self.line(kind, "role"), "principal role " + kind)


class NoHealth(unittest.TestCase):
    """`principal health` cannot run: an entry point stops only where a store stands or that cannot be told. The look is the
    line of record.md, run by a shell, and its answer is read by record.md's words."""

    def setUp(self):
        self.top = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, self.top, True)
        self.home, self.proj = os.path.join(self.top, "account"), os.path.join(self.top, "project")
        self.h = os.path.join(self.home, ".claude", "principal")
        os.makedirs(self.h)
        os.makedirs(self.proj)
        words = S._read(ROOT, S.RECORD)
        a = words.index("## When the command cannot run")
        self.said = words[a:words.index("\n## ", a + 4)]
        self.line, = [ln for b in S.pieces(self.said)[0] for ln in b.lines]

    def none(self, **env) -> bool:
        """Whether the look says, as the text reads it, that no store stands."""
        env = {k: v for k, v in {"PATH": os.environ["PATH"], "HOME": self.home, **env}.items() if v is not None}
        got = subprocess.run(["/bin/sh", "-c", self.line], cwd=self.proj, env=env, capture_output=True, text=True, timeout=60)
        return not got.stdout and bool(re.fullmatch(
            r"ls: (?:cannot access )?'?/[^\n]*/store'?: No such file or directory\n", got.stderr))

    def test_the_look(self):
        self.assertTrue(self.none())                                    # the plugin's own state and no store
        self.assertTrue(self.none(PRINCIPAL_HOME=os.path.join(self.top, "no", "home")))
        self.assertFalse(self.none(HOME=None))                          # where the home is cannot be told
        self.assertFalse(self.none(PRINCIPAL_HOME="~/elsewhere"))
        self.assertFalse(self.none(PRINCIPAL_HOME="elsewhere"))
        os.symlink("nowhere", os.path.join(self.h, "store"))
        self.assertFalse(self.none())
        os.unlink(os.path.join(self.h, "store"))
        os.mkdir(os.path.join(self.h, "store"))
        self.assertFalse(self.none())
        self.assertFalse(self.none(HOME=os.path.join(self.top, "x"), PRINCIPAL_HOME=self.h))

    def gate(self, path) -> int:
        """The exit of the hook that stands before the look."""
        call = {"hook_event_name": "PreToolUse", "session_id": "s", "cwd": self.proj, "tool_name": "Bash", "tool_use_id": "t",
                "tool_input": {"command": self.line}}
        env = {"PATH": path, "HOME": self.home, "PYTHONDONTWRITEBYTECODE": "1"}
        got = subprocess.run([os.path.join(ROOT, "bin", "principal"), "hook", "pre"], input=json.dumps(call), text=True,
                             capture_output=True, env=env, cwd=self.proj, timeout=60)
        self.assertIn(got.returncode, (0, 2), got.stderr)
        return 2 if '"deny"' in got.stdout else got.returncode

    def test_the_guard_lets_the_look_by_where_no_store_stands(self):
        """Up or down. Where a store stands and the guard is down, the look is refused as the command was: a stop."""
        none = os.path.join(self.top, "bin")
        os.mkdir(none)
        for w in ("dirname", "readlink", "cat"):
            os.symlink(shutil.which(w), os.path.join(none, w))
        self.assertEqual((self.gate(os.environ["PATH"]), self.gate(none)), (0, 0))
        os.mkdir(os.path.join(self.h, "store"))
        self.assertEqual(self.gate(none), 2)

    def test_the_words(self):
        said = " ".join(self.said.split())
        for w in ("a store stands, or that cannot be told", "you go on as on the notebook", "with `store` false, **The opening line** first",
                  "that has `frozen` true: that is `elsewhere`"):
            self.assertIn(w, said)
        self.assertIn("go by **When the command cannot run**, below, and by nothing else", " ".join(S._read(ROOT, S.RECORD).split()))
        for name in S.ENTRIES:
            block = S.marked(S._read(ROOT, "skills/%s/SKILL.md" % name))[0][0][1]
            self.assertIn("Where the call is denied or cannot be made, do what record.md says of that and nothing else", block)
            self.assertNotIn("cannot be made, tell the user so in one line and stop", block)


class Conduct(unittest.TestCase):
    """The rules of the old files that the store text keeps."""

    def has(self, kind, *phrases):
        said = flat(kind)
        for phrase in phrases:
            self.assertIn(phrase, said, kind)

    def test_anticipate(self):
        self.has("anticipate", "*a draft from the record, not the user's answer*", "confirm, or correct",
                 "After each sentence its source", "never fills where the record runs out",
                 "plausible continuation is a leak, and is never written", "how sure the record makes it",
                 "never as an answer, never with a guess at one, and never the user's words verbatim")

    def test_the_user_is_named_the_user(self):
        """In every text of the store: "the principal" is said of the word itself alone, in quotes."""
        texts = S.text_files()
        self.assertGreater(len(texts), 20)
        for t in texts:
            with self.subTest(text=t.path):
                self.assertEqual(re.findall(r'(?i)(?<!")\bthe principal\b', t.text), [])

    def test_consult(self):
        self.has("consult", "never says what to do", "**No recommendation.**", "reported as doubtful",
                 "No row, no note, no transcript, no file.", "**The user's words are not restated.**")

    def test_bootstrap(self):
        """What test_office_hours_skill.py and test_office_rounds.py hold of the old file."""
        self.has("bootstrap", "an example is invented and neutral",
                 "commit messages, branch, tag and file names, and diff, as a reader looking for the user, and says "
                 "that it did and what it read", "in for that reading.",
                 "reported to the user at once, with what its removal would take, and no history is rewritten "
                 "without the user's word.", "Before a merge, its own or the author's",
                 "the full tier's adversarial reviewer is briefed with this rule, never the occasion, and reads for it too",
                 "No graph is left in an error state", "never by the run's word",
                 "**The author merges, or this run at the user's leave.**", "those two conditions are mechanism",
                 "Wait for approval.", "Nothing under `canon/` is written",
                 "being asked once licenses nothing the next time")
        self.assertNotIn("It never merges", flat("bootstrap"))

    def test_interview(self):
        self.has("interview", "stop and say so. The draw would not be clean", "One question at a time.",
                 "never one that offers the user a formulation to accept", "restated to the user and confirmed before it "
                 "is written, and never verbatim", "offered after the answer and never before it",
                 "**No `/clear` before the end.**", "that this session has read nothing of the record and cannot",
                 "A new session with the role `dictate`", "never a reason to change the standing answer in the same run",
                 "owner, in the terminal: `principal rows round --line LINE`, then `principal rows round rN --line LINE`")

    def test_the_sections_are_the_old_ones(self):
        with open(os.path.join(ROOT, "skills", "interview", "SKILL.md"), encoding="utf-8") as fh:
            old = " ".join(fh.read().split())
        got = re.search(r"SECTION is one of: (.*?)\.", flat("interview"))[1]
        self.assertIn(got, old)
        self.assertEqual(len(got.split(", ")), 11)


if __name__ == "__main__":
    unittest.main()
