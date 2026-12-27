"""The shared bases and helpers of the tests of the sitting's skill
(test_office_*.py). Holds no test."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import clean_turn
import test_cli
import test_inplace
import test_views
from hypo import render
from support import load

#: no test of a kit starts the real clean program, nor any process it starts
os.environ[clean_turn.NO_REAL] = "1"

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SKILL = os.path.join(ROOT, "skills", "office-hours", "SKILL.md")
#: the parts of the skill, read on demand, in the order the skill's text runs
PARTS = os.path.join(ROOT, "skills", "office-hours", "parts")
PART_ORDER = ["arrangement", "brief", "serves", "ground-rules", "page", "bells", "open-lines",
              "predictions", "board", "opening", "round", "batch-point", "ai-line",
              "attenuation", "departures"]
PAGE = os.path.join(ROOT, "web", "ordo.html")
COORDINATOR = os.path.join(ROOT, "agents", "coordinator.md")
CHECKER = os.path.join(ROOT, "agents", "checker.md")
GATE = os.path.join(ROOT, "hooks", "kind-bash-gate.py")
TOOLS = os.path.join(ROOT, "tools")
T = "2030-01-02T03:04:05Z"
LATER = "2030-01-03T03:04:05Z"
DOC = "p1"
#: what is left of a placeholder once a line is filled
UNFILLED = re.compile(r"<[^<>]*>|\[ID\]|\$SCRATCH|(?<![\w./-])(?:READ|ID|N|T)(?![\w./-])")


def read(path):
    """A file's text; the sitting's skill read as its core and then its parts,
    in the order the skill's text runs."""
    if os.path.realpath(path) != os.path.realpath(SKILL):
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    texts = []
    for each in [SKILL] + [os.path.join(PARTS, name + ".md") for name in PART_ORDER]:
        with open(each, encoding="utf-8") as fh:
            texts.append(fh.read())
    return "\n".join(texts)


def flat(path):
    return " ".join(read(path).split())


def spans(path):
    """Every code span of a file, in its order, its code blocks left out."""
    text = re.sub(r"```.*?```", "", read(path), flags=re.S)
    return re.findall(r"`([^`]+)`", " ".join(text.split()))


def lines(path, program):
    """Every code span of a file that runs ``program`` with words after it,
    in the file's order: a tool by `tools/<name>` or `<tools>/<name>`, a
    plain program by its name."""
    out = []
    for span in spans(path):
        word = span.split(" ", 1)[0]
        if " " in span and (word == program or word in ("tools/" + program,
                                                         "<tools>/" + program)):
            out.append(span)
    return out


def _code(path, heading):
    """The first JSON code block of a file after ``heading``."""
    text = read(path)
    return re.search(r"```json\n(.*?)```", text[text.index(heading):], re.S).group(1)


def line(path, program, *first):
    """The first line of ``program`` whose words after it open with ``first``."""
    found = [s for s in lines(path, program) if s.split()[1:1 + len(first)] == list(first)]
    if not found:
        raise AssertionError("no line of %s %s in %s" % (program, " ".join(first), path))
    return found[0]


def labelled(xml, graph):
    """A view whose chips are labelled with the tab names they name, as the
    document labels them."""
    names = {render.chip_key(q.id)[2:]: q.id for q in graph.questions}
    return re.sub(r'label="([^"]*)"',
                  lambda m: 'label="%s"' % names.get(m.group(1), m.group(1)), xml)


class Walk(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.project = os.path.join(self.base, "project")
        self.home = os.path.join(self.base, "home")
        # a job's scratch, a root the gates recognise
        self.scratch = os.path.join(self.home, ".claude", "jobs", "0f82a3c4", "tmp", "s")
        for d in (self.project, self.scratch, os.path.join(self.project, ".principal")):
            os.makedirs(d)
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "doc:abc"}, fh)
        # the project's `$STATE`, recorded as `tools/state.py set` records it
        self.state = os.path.join(self.base, "state")
        os.makedirs(self.state, mode=0o700)
        config = os.path.join(self.home, ".claude", "principal", "state.json")
        os.makedirs(os.path.dirname(config))
        with open(config, "w") as fh:
            json.dump({"projects": {"notebook:doc:abc#": self.state}, "sittings": {}}, fh)
        os.chmod(config, 0o600)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "CLAUDE_CONFIG_DIR")}
        self.env.update({"HOME": self.home, clean_turn.NO_REAL: "1"})
        self.graph = load()

    # -- a line as written -------------------------------------------------

    def fill(self, text, values=None):
        text = text.replace("$SCRATCH", self.scratch).replace("<tools>/", TOOLS + "/")
        if text.startswith("tools/"):
            text = TOOLS + text[len("tools"):]
        for key, value in (values or {}).items():
            text = text.replace(key, value)
        left = UNFILLED.search(text)
        self.assertIsNone(left, "a placeholder left unfilled: %r in %s" % (
            left and left.group(0), text))
        return text

    def gate(self, kind, command):
        call = {"agent_type": "principal:" + kind, "cwd": self.project, "tool_name": "Bash",
                "tool_input": {"command": command}}
        done = subprocess.run([sys.executable, "-B", GATE], input=json.dumps(call).encode(),
                              capture_output=True, env=self.env, timeout=60)
        self.assertEqual(json.loads(done.stdout), {}, (kind, command))

    def sh(self, text, values=None, kind=None, code=0):
        command = self.fill(text, values)
        if kind:
            self.gate(kind, command)
        done = subprocess.run(["bash", "-c", command], cwd=self.project, capture_output=True,
                              text=True, env=self.env, timeout=120)
        if code is not None:
            self.assertEqual(done.returncode, code, (command, done.stdout, done.stderr))
        return done

    def board(self):
        with open(os.path.join(self.state, "board.json")) as fh:
            return json.load(fh)

    def job(self, jid):
        return self.board()["jobs"][jid]

    # -- the speaker's lines -----------------------------------------------

    def speak(self, mode, jid=None, *first, **more):
        values = {"<id>": jid or "", "<this sitting's id>": "s2",
                  "<the notebook's address>": "doc:abc"}
        values.update(more)
        return self.sh(line(SKILL, "board.py", mode, *first), values)

    def begin(self):
        """Step 1 on a board not yet begun: `init`, and its status read."""
        self.assertFalse(os.path.exists(os.path.join(self.state, "board.json")))
        self.speak("init")
        self.assertEqual(self.board()["rev"], 1)

    def add(self, jobs):
        path = os.path.join(self.scratch, "jobs-%d.json" % len(os.listdir(self.scratch)))
        with open(path, "w") as fh:
            json.dump(jobs, fh)
        self.speak("add", **{"<file>": path})

    # -- the coordinator's lines -------------------------------------------

    def coordinate(self, mode, jid=None, reason="helper", first=(), code=0):
        values = {"<job id>": jid or "", "<awaited id>": jid or "", "<reason>": reason,
                  "<token>": getattr(self, "token", "")}
        done = self.sh(line(COORDINATOR, "board.py", mode, *first), values, kind="coordinator",
                       code=code)
        return done

    def claim(self, jid):
        """Steps 1, 2 and 4: the lease taken where this launch holds none,
        its token kept, `next --for`, `claim`, and the job read back with
        `show`, claimed by the coordinator."""
        if not self.board()["meta"].get("lease"):
            # the speaker's line: the lease taken for the coordinator, its token handed over
            done = self.speak("lease", None, "take")
            self.token = done.stdout.splitlines()[-1].split()[1]
        self.assertIn(jid, self.coordinate("next", jid).stdout.split())
        self.coordinate("claim", jid)
        shown = json.loads(self.coordinate("show", jid).stdout)
        self.assertEqual((shown["state"], shown["claimed_by"]), ("claimed", "coordinator"))

    def reply(self, jid, text, **result):
        """Step 4: the reply written whole, its fingerprint by the line the
        definition gives, and the result file beside it."""
        mine = os.path.join(self.scratch, "coordinator")
        os.makedirs(os.path.join(mine, "replies"), exist_ok=True)
        os.makedirs(os.path.join(mine, "results"), exist_ok=True)
        path = os.path.join(mine, "replies", jid)
        with open(path, "w") as fh:
            fh.write(text)
        done = self.sh(line(COORDINATOR, "sha256sum"), {"<job id>": jid}, kind="coordinator")
        fingerprint = done.stdout.split()[0]
        with open(path, "rb") as fh:
            self.assertEqual(fingerprint, hashlib.sha256(fh.read()).hexdigest())
        with open(os.path.join(mine, "results", jid + ".json"), "w") as fh:
            json.dump(dict(reply=path, fingerprint=fingerprint, **result), fh)
        return text.rstrip("\n").rsplit("\n", 1)[-1]

    def transcript(self, tabs, broken=False, saved=()):
        """A fetcher's transcript where the harness keeps one: the document's
        tab list read by its bare id, then a whole view of each tab; a tab
        in ``saved`` read too large for the conversation, its result saved
        to a file under the session's tool-results directory."""
        where = os.path.join(self.base, "fixture-%d" % len(os.listdir(self.base)))
        os.makedirs(where)
        with open(test_cli.document(where)[0], encoding="utf-8") as fh:
            manifest = json.load(fh)
        out = [test_views.call("c0", {"object": "project", "id": DOC}, {}),
               test_views.result("c0", json.dumps({"verdict": "allow", "rev": 2,
                                                   "data": manifest}))]
        for n, qid in enumerate(tabs, 1):
            xml = labelled(test_inplace.view_of(self.graph, qid)[0], self.graph)
            if broken and qid == tabs[-1]:
                xml = re.sub(r">question: [a-z ]+? ·", ">question: bogus ·", xml, count=1)
            # where the harness keeps it: the session's subagents directory, under
            # the project's directory, the helper named by its id alone
            session = self.env.setdefault("CLAUDE_CODE_SESSION_ID", "sess-walk")
            where_session = os.path.join(self.home, ".claude", "projects",
                                         re.sub(r"[^A-Za-z0-9]", "-", self.project), session)
            read = {"verdict": "allow", "rev": 6, "data": {"rev": 6, "xml": xml}}
            if qid in saved:
                # saved whole: its tag names the node read, and it says it is complete
                body = self.graph.get(qid).body
                read["data"].update(complete=True,
                                    xml=xml.replace("<doc ", '<doc node="%s" ' % body, 1))
                side = test_views.side_path(os.path.join(where_session, "tool-results"), n)
                os.makedirs(os.path.dirname(side), exist_ok=True)
                test_views.write_side(side, read)
                out += [test_views.call("c%d" % n, test_views.node(body),
                                        {"kind": "view", "sinceRev": 0}),
                        test_views.result("c%d" % n, test_views.saved_words(side))]
                continue
            out += test_views.answered("c%d" % n, self.graph.get(qid).body, read,
                                       payload={"kind": "view", "sinceRev": 0})
        session = self.env.setdefault("CLAUDE_CODE_SESSION_ID", "sess-walk")
        helper = "a%dc0ffee" % len(os.listdir(self.base))
        path = os.path.join(self.home, ".claude", "projects",
                            re.sub(r"[^A-Za-z0-9]", "-", self.project), session, "subagents",
                            "agent-%s.jsonl" % helper)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n")
        return helper

    def lift(self, jid, helper):
        """The fetch's lift, by the coordinator's two views.py lines, the
        fetcher named by the id the harness gave it."""
        values = {"<helper id>": helper, "<job id>": jid, "<document id>": DOC}
        listed = self.sh(line(COORDINATOR, "views.py", "--helper"), values, kind="coordinator")
        self.assertEqual(listed.stdout, "1 saved: doc-%s\n" % DOC)
        doc_line = [s for s in lines(COORDINATOR, "views.py") if "--doc" in s][0]
        return self.sh(doc_line, values, kind="coordinator")

    def fetch(self, jid, tabs, broken=False, large=()):
        self.claim(jid)
        saved = self.lift(jid, self.transcript(tabs, broken, large))
        self.assertEqual(saved.stdout, "%d saved: %s\n" % (len(tabs), " ".join(sorted(tabs))))
        views = os.path.join(self.scratch, "coordinator", "views", jid)
        listed = os.path.join(self.scratch, "coordinator", "lists", jid, "doc-%s.json" % DOC)
        self.assertEqual(self.reply(jid, "read the tabs\nstatus: ok\n", views=views,
                                    list=listed), "status: ok")
        self.coordinate("done", jid)
        self.assertEqual(self.job(jid)["state"], "done")
        return views, listed

    def check(self, jid):
        """A check job as the coordinator runs it: the checker's three lines
        from its definition, each through the gate as the checker, run in
        order until one exits other than 0; the status its rule gives."""
        self.claim(jid)
        inputs = self.job(jid)["inputs"]
        values = {"<views>": inputs["views"], "<list>": inputs["list"],
                  "<work>": os.path.join(self.scratch, "check", jid)}
        said, codes = [], []
        for each in lines(CHECKER, "page.py") + lines(CHECKER, "read.py") \
                + lines(CHECKER, "check.py"):
            done = self.sh(each, values, kind="checker", code=None)
            codes.append(done.returncode)
            said.append(done.stdout)
            if done.returncode:
                break
        failed = len(codes) < 3 or any(codes) or any("ERROR" in s for s in said)
        return codes, "status: failed" if failed else "status: ok"


class LineWalk(Walk):
    """The line's commands as the skill writes them: the packet, the leak
    check, the reading of whether the question leads and a clean turn, the
    turn dry-run."""

    def read_as_clear(self, n_dir, approved=T):
        """The record lead.py record writes of a reading that the question does
        not lead, written as a plain file, as an approval is; the reading
        made before the approval."""
        with open(os.path.join(n_dir, "question.md"), "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        with open(os.path.join(n_dir, "lead.json"), "w") as fh:
            json.dump({"tool": "lead.py record", "sha256": digest, "verdict": "does not lead",
                       "read": "2030-01-02T03:00:00Z"}, fh)
