"""The switch night by its own words (skills/office-hours/store/switch.md): its fifteen steps in order, every command line
taken out of the text, its capitals filled, through the hooks as the harness hands them, on a made-up home with a made-up
notebook and page; the table **Which step is next** read off what the commands print at each stage; **Again** and **Back**
from where the text gives them; and its tables of refusals against the words the code raises. No model, no connector: the
two services are the classes `Notebook` and `Page` here. Made-up data and temporary homes only.

Run: cd tools && python3 -B -m unittest test_text_night"""
from __future__ import annotations

import ast
import datetime
import filecmp
import json
import os
import pty
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_docs_gate as gates  # noqa: E402  (the modules, not their classes: their tests are not this file's)
import test_lines  # noqa: E402
import test_progress  # noqa: E402
import test_store_discard as old  # noqa: E402
import test_store_frozen as frozen_made  # noqa: E402
import test_store_import_fetch as fetch  # noqa: E402
import test_store_switch as harness_made  # noqa: E402
import test_text_store as S  # noqa: E402
from hypo import model, record, render  # noqa: E402
from store import core, discard, first_import, hook, s1local, s1page, switch, view as view_  # noqa: E402
from test_text_dictate_line import filled, flat  # noqa: E402

TEXT = S._read(S.ROOT, S.SWITCH)
SAID = [(c.kind, flat(c.text), c.block is None) for c in S.commands(S.SWITCH)]
BIN = os.path.join(S.ROOT, "bin")
PLUGIN = "principal:interviewer"
SESSION, SID = fetch.SESSION, test_progress.SID
DOC, ART = fetch.DOC, fetch.ART
PAGE = "https://page.invalid/artifact/PAGEID"
SERVER = gates.SERVERS[0]
SENTENCE = "THE RECORD HAS MOVED TO THE STORE. Nothing is to be written here."
T = "2030-01-02T03:04:05Z"
KILLED = (-9, 137)                                  # what a shell gives of a command stopped dead


def step(n) -> str:
    """The words of step n."""
    a = TEXT.index("\n## %d. " % n)
    b = re.search(r"\n## ", TEXT[a + 4:])
    return TEXT[a:a + 4 + b.start()]


def part(head) -> str:
    a = TEXT.index("\n## %s\n" % head)
    b = re.search(r"\n## ", TEXT[a + 4:])
    return TEXT[a:a + 4 + b.start()] if b else TEXT[a:]


def table(words) -> dict:
    """{word: the other cell} of a step's table of refusals; a row of several words is a row for each."""
    out = {}
    for ln in words.split("\n"):
        m = re.match(r"\| (`.*?) \| (.*) \|$", ln)
        if m:
            for w in re.findall(r"`([^`]+)`", m[1]):
                out[w] = m[2]
    return out


def shell(words, start) -> str:
    """The one line of a step's blocks that is no `principal` line and begins so."""
    got = [ln.strip() for b in S.pieces(words)[0] for ln in b.lines if ln.strip().startswith(start)]
    if len(got) != 1:
        raise AssertionError("%d lines begin with %r" % (len(got), start))
    return got[0]


ANCHOR = "The lamp is lit at dusk"


def question(name, tab, kind, words, *raises) -> dict:
    return {"id": name, "tab": tab, "body": "n" + tab[1:], "question": "What is %s?" % name, "state": "held", "kind": kind,
            "answerer": "principal", "definitions": [], "pressure": 0, "theses": [
                {"title": "The answer of %s." % name, "assent": "none", "state": "held", "text": words, "traditions": [],
                 "applications": [], "terms": [{"title": "What follows", "to": to, "anchors": [ANCHOR]} for to in raises]}],
            "hinge": {"question": "that there is one", "end": "a made-up end", "method": "by asking",
                      "thesis": "model: m \u00b7 harness: h \u00b7 canon: c"}}


def view(graph, name, rev) -> str:
    """A tab as the whole read of it gives it: the renderer's words, as blocks."""
    out, n = [], 0

    def runs(words):
        nonlocal n
        got = ""
        for mark, mention, plain in re.findall(r"\*([^*]+)\*|<\?claude block m_(\w+)\?>|([^*<]+)", words):
            n += 1
            got += ("<mention id='.%d' ref='file/x' label='%s'/>" % (n, mention.replace("_", "-")) if mention else
                    "<text id='.%d'>%s</text>" % (n, "<italic>%s</italic>" % mark if mark else plain))
        return got
    for piece in render.body(graph, name).split("\n\n"):
        n += 1
        head = re.match(r"(#+) ", piece)
        words = runs(re.sub(r"^(#+|-) ", "", piece.strip()))
        block = "<paragraph id='.%d'%s>%s</paragraph>" % (n, " heading='%d'" % len(head[1]) if head else "", words)
        out.append("<list id='.%d0' kind='bullet'><listItem id='.%d1'>%s</listItem></list>" % (n, n, block)
                   if piece.startswith("- ") else block)
    node = next(q.body for q in graph.questions if q.id == name)
    return "<doc node='%s' rev='%d' sinceRev='0'>%s</doc>" % (node, rev, "".join(out))


class Notebook:
    """The made-up document: {node: [name, revision, words, side, node of the tab above]}, what a read of it gives, and the
    one update the night makes."""

    def __init__(self):
        self.tabs = {"n1": ["root-q", 3, "root-q", None], "n2": ["child-q", 3, "child-q", "n1"],
                     "n3": ["ai-root", 3, "ai-root", None], "n4": ["ai-q", 3, "ai-q", "n3"],
                     "n9": ["lease", 8, "lease", None]}
        self.graph = {"artifact": "x", "questions": [
            question("root-q", "t1", "root", ANCHOR + ".", "child-q"),
            question("child-q", "t2", "definitional", "Dusk is when the gate is shut."),
            question("ai-root", "t3", "root", ANCHOR + " by the other.", "ai-q"),
            question("ai-q", "t4", "definitional", "It is told by the clock.")]}

    def list(self) -> dict:
        """The tab list as the copy's plan and its fetchers hold it."""
        tabs = {"t" + n[1:]: {"name": v[0], "order": ("b" if v[3] else "a") + n[1:], **({"subtabOf": "t" + v[3][1:]} if v[3] else {})}
                for n, v in self.tabs.items()}
        return tabs

    def now(self) -> dict:
        """As a fetcher of revisions reads it: {node: (name, revision[, the tab above])}."""
        return {n: (v[0], v[1]) + ((v[3],) if v[3] else ()) for n, v in self.tabs.items()}

    def first(self, node):
        return self.tabs[node][2]

    def insert(self, call):
        """The edit of step 14, taken as the service takes it: only at the revision the tab stands at."""
        tab, p = self.tabs[call["ref"]["id"]], call["payload"]
        assert type(p["ifRev"]) is int, "bad_request: ifRev is the integer doc rev"
        assert p["ifRev"] == tab[1], "a revision that is not the tab's"
        op, = p["ops"]
        if op["op"] == "insert":
            assert op["side"] == "before" and op["target"]["ids"] == ["b-" + tab[0]]
            tab[2] = op["source"]["from"]["content"].lstrip("# ")
        else:
            assert op["target"]["ids"] == ["b-sentence"] and op["ifHash"]
            tab[2] = tab[0]
        tab[1] += 1


class Page:
    """The page's own database, as the page tool answers: {collection: {id: [version, body]}}."""

    def __init__(self):
        self.docs = {
            "ordo": {"current": [3, {"next": {"title": "the switch night is under way", "due_by": T}}],
                     "rule": [1, {"r": [1, 2]}]},
            "lines": {"l-a": [4, test_lines.rec("l-a", anchors=[{"tab": "root-q", "words": "Words."}])]}}

    def files(self, coll, out, docs):
        d = os.path.join(out, coll)
        os.makedirs(d, mode=0o700, exist_ok=True)
        got = []
        for name, (version, body) in docs:
            path = os.path.join(d, name + ".json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(body, indent=2) + "\n")
            got.append({"id": name, "version": version, "updatedAt": "t", "bytes": os.path.getsize(path), "path": path})
        return d, got

    def list(self, coll, out, limit=1000, cursor=None):
        """(the call's input, what it gives): some documents, each saved, and the next cursor."""
        at = int(cursor or 0)
        every = sorted(self.docs[coll].items())
        d, files = self.files(coll, out, every[at:at + limit])
        db = {"op": "list", "collection": coll, "saved": {"dir": d, "files": files, "skipped": []},
              "docs": [{"id": f["id"], "version": f["version"], "updatedAt": "t", "data": {}} for f in files]}
        if at + limit < len(every):
            db["next_cursor"] = str(at + limit)
        return {"action": "list", "url": PAGE, "collection": coll, "out_dir": out,
                "query": {"limit": limit, **({"cursor": cursor} if cursor else {})}}, {"db_read": db}

    def batch(self, writes):
        for w in writes:
            docs = self.docs[w["collection"]]
            if w["op"] == "delete":
                del docs[w["doc_id"]]
                continue
            was = docs.get(w["doc_id"], [0])[0]
            assert w.get("if_version", 0) == was, "a version that is not the document's"
            with open(w["file_path"], encoding="utf-8") as fh:
                docs[w["doc_id"]] = [was + 1, json.load(fh)]


class Rig(test_progress.Base):
    """A made-up home at `files`: a store holding an import of a rehearsal, a sitting, a notebook, a page; the harness."""

    PATHS = (S.SWITCH,)
    session, agent = SESSION, PLUGIN                                    # whose calls the hooks are told of; `None`: a plain one's

    def setUp(self):
        super().setUp()
        self.h = os.path.join(self.env["HOME"], ".claude", "principal")
        self.env.update(CLAUDE_CODE_SESSION_ID=SESSION, CLAUDE_PROJECT_DIR=self.project, CLAUDE_PLUGIN_ROOT=S.ROOT,
                        PATH=BIN + os.pathsep + self.env["PATH"], PYTHONDONTWRITEBYTECODE="1", NO_REAL_CLEAN_TURN="1")
        for k in ("PRINCIPAL_HOME", "PRINCIPAL_CONFIG_DIR", "PRINCIPAL_CALL", "PRINCIPAL_FAULT"):
            self.env.pop(k, None)
        for p in (mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(os, "fsync", lambda fd: None)):
            p.start()
            self.addCleanup(p.stop)
        self.key()
        self.open_sitting()
        core.init(self.h, mode="chat")
        self.tool("board.py", "init", "--notebook", ART)
        self.file("notes.md", "made up")
        old.imported(self.h)                                            # a rehearsal's, no import of the notebook
        self.book, self.page, self.n, self.tick = Notebook(), Page(), 0, 0
        self.said = {(k, t) for p in self.PATHS for k, t in ((c.kind, flat(c.text)) for c in S.commands(p))}
        self.ran, self.note = set(), {}
        self.sess = os.path.join(self.env["HOME"], ".claude", "projects", "-made-up", SESSION)
        for d in ("subagents", "tool-results"):
            os.makedirs(os.path.join(self.sess, d))
        self.subagents = os.path.join(self.sess, "subagents")
        self.harness = harness_made.Harness(self, os.path.join(self.env["HOME"], ".claude"))
        self.alive(SESSION)
        plugins = os.path.join(self.env["HOME"], ".claude", "plugins")
        os.makedirs(plugins, exist_ok=True)
        with open(os.path.join(plugins, "installed_plugins.json"), "w", encoding="utf-8") as fh:
            json.dump({"plugins": {"principal@made-up": [{"installPath": "/made/up/plugins/cache/made-up/principal/2.0"}]}}, fh)
        with open(os.path.join(self.h, "persist.json"), "w", encoding="utf-8") as fh:
            json.dump({"destination": os.path.join(self.tmp, "copies"), "sources": []}, fh)
        self.ev("start", source="startup")

    def key(self, **more):
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
            json.dump({"artifact": ART, "ai_root": [{"tab": "t3", "node": "n3"}, {"tab": "t4", "node": "n4"}], "page": PAGE,
                       "conventions": "wording", **more}, fh, indent=2)

    def alive(self, session, version="2.0"):
        """A session that runs in the project with that version of the plugin; what its transcript says of versions is
        none of it. Its process, for `harness.end`."""
        with open(os.path.join(os.path.dirname(self.sess), session + ".jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"cwd": self.project, "said": "/made/up/plugins/cache/made-up/principal/1.9./bin"}) + "\n")
        p = self.harness.process()
        start = harness_made.journal.pstart(p.pid)
        self.harness.put("sessions/%d.json" % p.pid,
                         {"pid": p.pid, "sessionId": session, "cwd": self.project, "procStart": start})
        self.harness.loaded(p, version)
        return p

    # -- the harness
    def ev(self, event, **call):
        who = {"session_id": self.session, "cwd": self.project, **({"agent_type": self.agent} if self.agent else {})}
        code, text = hook.main(event, json.dumps({**who, **call}), dict(os.environ))
        self.assertEqual(code, 0)
        self.assertNotIn("STORE FAULT", text or "")
        return json.loads(text) if text else {}

    def go(self, line, code=0, **fill):
        """A line of the text for the session: through the hook before, run by a shell, through the hook after. The JSON it
        printed, else its words; at another code all it said."""
        kind = {k for k, t in self.said if t == line}
        self.assertTrue(kind, "the text has no line %r" % line)
        self.assertNotEqual(kind, {"principal"}, "a line for the terminal alone: %r" % line)
        self.ran.add(line)
        words = []
        for w in line.split():
            got = fill.get(w)
            words += got if isinstance(got, list) else [filled(w, **{k: v for k, v in fill.items() if isinstance(v, str)})
                                                        .strip('"')]
        return self.run_(words, code)

    def run_(self, words, code=0):
        self.n += 1
        call = {"tool_name": "Bash", "tool_use_id": "t%d" % self.n}
        out = self.ev("pre", **call, tool_input={"command": shlex.join(words)}).get("hookSpecificOutput", {})
        self.assertNotEqual(out.get("permissionDecision"), "deny", (words, out))
        cmd = out["updatedInput"]["command"]
        done = subprocess.run(["/bin/sh", "-c", cmd], cwd=self.project, capture_output=True, text=True, timeout=120,
                              stdin=subprocess.DEVNULL)
        self.assertIn(done.returncode, KILLED if code == KILLED else (code,), (words, done.stdout[-1500:], done.stderr[-1500:]))
        self.ev("failure" if code else "post", **call, tool_input={"command": cmd},
                **({"error": "Exit code %d\n%s" % (done.returncode, done.stderr)} if code else
                   {"tool_response": {"stdout": done.stdout, "stderr": done.stderr, "interrupted": False}}))
        if code:
            return done.stdout + done.stderr
        try:
            return json.loads(done.stdout)
        except ValueError:
            return done.stdout

    def owner(self, line, code=0, env=None, cwd=None, **fill):
        """A line the text hands over for the terminal, typed there by the user."""
        self.assertIn(("principal", line), self.said, "no terminal line of the text")
        self.ran.add(line)
        env = {k: v for k, v in (env or self.env).items() if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PROJECT_DIR")}
        master, slave = pty.openpty()
        try:
            done = subprocess.run([os.path.join(BIN, "principal")] + [filled(w, **fill) for w in line.split()][1:], stdin=slave,
                                  cwd=cwd or self.project, env=env, capture_output=True, text=True, timeout=120)
        finally:
            os.close(master)
            os.close(slave)
        self.assertEqual(done.returncode, code, (line, done.stdout, done.stderr))
        return json.loads(done.stdout) if not code else done.stdout + done.stderr

    def sh(self, line, code=0):
        """A line of the text that is no `principal` line, by a shell."""
        done = subprocess.run(["/bin/sh", "-c", line], cwd=self.project, capture_output=True, text=True, timeout=120,
                              stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, code, (line, done.stdout, done.stderr))
        return done.stdout

    def file(self, name, data):
        path = os.path.join(self.scratch, "speaker", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def new(self, name) -> str:
        """A new directory of the page's data, where the text says each stands."""
        self.tick += 1
        path = os.path.join(self.scratch, "speaker", "%s-%d" % (name, self.tick))
        os.makedirs(path, mode=0o700)
        return path

    # -- the two services
    def data(self, call, response, name="ArtifactData"):
        """A call of the page's tool after it was made: both hooks that follow it."""
        self.n += 1
        c = {"session_id": SESSION, "cwd": self.project, "agent_type": PLUGIN, "hook_event_name": "PostToolUse",
             "tool_name": name, "tool_use_id": "p%d" % self.n, "tool_input": call, "tool_response": response, "duration_ms": 1}
        done = subprocess.run([sys.executable, "-B", os.path.join(S.ROOT, "hooks", "page-capture.py")],
                              input=json.dumps(c).encode(), cwd=self.project, capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.ev("post", **{k: v for k, v in c.items() if k not in ("session_id", "cwd", "agent_type")})
        return response

    def lists(self, out, **kw) -> dict:
        """Both collections to their end, each next by its cursor; {`ordo/current`: version}."""
        got = {}
        for coll in ("ordo", "lines"):
            cursor = None
            while True:
                db = self.data(*self.page.list(coll, out, cursor=cursor, **kw))["db_read"]
                got.update({"%s/%s" % (coll, d["id"]): d["version"] for d in db["docs"]})
                cursor = db.get("next_cursor")
                if not cursor:
                    break
        return got

    def update(self, call, server=SERVER, who=PLUGIN) -> set:
        """A Docs `update` by this session, through every hook hooks.json gives for it; the names of those that deny it.
        Where none does, the document takes it. `who` None: an ordinary session of the user's."""
        c = {"hook_event_name": "PreToolUse", "tool_name": server + "update", "session_id": SESSION if who else "s-plain",
             "cwd": self.project, "tool_use_id": "u%d" % self.n, "tool_input": call, **({"agent_type": who} if who else {})}
        self.words, no = "", set()
        with open(gates.HOOKS, encoding="utf-8") as fh:
            entries = json.load(fh)["hooks"]["PreToolUse"]
        for command in [h["command"] for e in entries if re.fullmatch(e["matcher"], c["tool_name"]) for h in e["hooks"]]:
            done = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(c), text=True, capture_output=True,
                                  cwd=self.project, timeout=60)
            self.assertEqual((done.returncode, done.stderr), (0, ""), command)
            out = (json.loads(done.stdout) if done.stdout.strip() else {}).get("hookSpecificOutput", {})
            if out.get("permissionDecision") == "deny":
                no.add(re.search(r"hooks/([a-z-]+)\.py", command)[1])
                self.words += out["permissionDecisionReason"] + "\n"
        if not no and call["payload"]["ops"]:
            self.book.insert(call)
        return no

    # -- what the commands say, and which step the table gives
    def health(self) -> dict:
        """What `principal health` prints, a fault too: exit 2, and the same one object."""
        gone = not os.path.exists(os.path.join(self.h, "store", "principal.db"))
        got = self.go("principal health", 2 if gone else 0)
        return json.JSONDecoder().raw_decode(got[got.index("{"):])[0] if gone else got

    def seen(self) -> dict:
        """The commands at the head of **Which step is next**, the role taken, and the note."""
        health = self.health()
        if health.get("swap_pending"):                                  # "run nothing else"
            return {"note": self.note, "branch": health["branch"], "swap_pending": True}
        check, init = (self.go(line) for line in ("principal switch check --hours 24", "principal init-check"))
        return {"note": self.note, "branch": health["branch"], "docs_frozen": health.get("docs_frozen"),
                "first_import": init["first_import"]["state"],
                **{k: check[k] for k in ("swap_pending", "flip_pending", "second_machine", "import_this_freeze", *COUNTS)}}

    def next(self) -> str:
        return which(self.seen())


# ---------------------------------------------------------------- the table

#: step 2's table: the counts that must be met; the others may stand at any number
COUNTS = ("sessions_alive", "sessions_older", "plugin_versions", "transcripts_unread", "open_lines")


def met(s) -> bool:
    """Whether the counts are as step 2 wants them, by its own table; null is not met."""
    must = table(step(2))
    if tuple(must) != COUNTS or not must["plugin_versions"].startswith("one version, the installed one, with 1 |"):
        raise AssertionError("step 2's table is of other counts: %r" % list(must))
    versions = s["plugin_versions"] or {}
    return list(versions.values()) == [1] and "unknown" not in versions and all(
        s[k] == int(must[k][0]) and s[k] is not None for k in COUNTS if k != "plugin_versions")


#: what a row says of the note, in the words it says it: whether the note is so
NOTE = {
    "the note says that Again or Back was begun, and not that it has ended": lambda n, s: "back" in n,
    "the note has no line for step 12": lambda n, s: 12 not in n,
    "the note has no line for step 1": lambda n, s: 1 not in n,
    "the note has no line for step 4": lambda n, s: 4 not in n,
    "the counts of `switch check` are not as step 2 wants them": lambda n, s: not met(s),
    "the note has no baseline of this same evening": lambda n, s: 3 not in n,
    "the note has a baseline of this same evening": lambda n, s: 3 in n,
    "the note has no ack of the page": lambda n, s: 13 not in n,
    "the note has the ack": lambda n, s: 13 in n and 14 not in n,
    "the note has step 14 whole": lambda n, s: 14 in n,
}


def rows() -> list:
    """[(what is read, next)] of the table, in its order."""
    got = re.findall(r"(?m)^\| (.*?) \| (.*) \|$", part("Which step is next"))
    return [(a, b) for a, b in got if a not in ("what is read", "|-") and not set(a) <= set("-|")]


def fits(cell, s) -> bool:
    """Whether a row's first cell is so of what was read. Every word of the cell is taken by one of these forms: a form of
    words not known here is an error, never passed over."""
    left, ok = cell, True

    def took(pattern, test):
        nonlocal left, ok
        for m in list(re.finditer(pattern, left)):
            ok = ok and test(*m.groups())
        left = re.sub(pattern, "", left)
    for words, test in NOTE.items():
        if words in left:
            ok, left = ok and test(s["note"], s), left.replace(words, "")
    took(r"`second_machine` is null or its `this_freeze` is false",
         lambda: not s["second_machine"] or not s["second_machine"]["this_freeze"])
    took(r"`(branch|first_import)` (?:reads )?`([a-z-]+)`", lambda k, v: s[k] == v)
    took(r"`import_this_freeze` is (null|false)", lambda v: s["import_this_freeze"] is {"null": None, "false": False}[v])
    took(r"`(swap_pending|flip_pending|docs_frozen)` true", lambda k: s[k] is True)
    if re.sub(r"\band\b|[,\s]", "", left):
        raise AssertionError("words of a row that are not known: %r" % left)
    return ok


def which(s) -> str:
    """The next step as the table gives it: the first row that fits."""
    for cell, then in rows():
        if fits(cell, s):
            return then
    raise AssertionError("no row fits %r" % s)


class Steps(Rig):
    """Each step by its lines, as a method: what the night does, and what the text says must be seen."""

    def s1(self):
        go = self.go
        self.assertEqual(go("principal health")["branch"], "files")
        go("principal role sitting")                                    # at the head, before the table
        self.assertTrue(self.next().startswith("step 1"))               # not before it: `FirstLook`, below
        self.stands()
        self.assertEqual(go("principal switch check --hours 24")["plugin_versions"], {"2.0": 1})     # the one just loaded
        path = go("principal backup")["path"]
        with open(path, "rb") as fh:
            self.first_backup = os.path.basename(path), fh.read()
        self.sh(shell(step(1), "python3 ${CLAUDE_PLUGIN_ROOT}/tools/persist.py backup").replace("${CLAUDE_PLUGIN_ROOT}", S.ROOT))
        go('principal inhand add STATE "WORDS"', STATE=self.state, **{'"WORDS"': [
            "the switch night is under way and goes by store/switch.md until its step 15 is done"]})
        self.note[1] = T

    def stands(self):
        """The role stands: the act is refused, and the line it leaves is withdrawn, as the head of the text says."""
        again = self.go("principal role sitting", 4)
        self.assertIn("already took a role in epoch", again)
        self.go('principal withdraw ID "the role stands already"', ID=re.search(r"\ba[0-9a-f]{12}\b", again)[0],
                **{'"the': ["the role stands already"], "role": [], "stands": [], 'already"': []})

    def s2(self):
        got = self.go("principal switch check --hours 24")
        self.assertEqual([got[k] for k in ("sessions_older", "transcripts_unread", "open_lines")], [0, 0, 0])
        self.assertEqual((got["sessions_alive"], got["sessions_elsewhere"], got["plugin_versions"]), (1, 0, {"2.0": 1}))

    def s3(self):
        """The baseline, of the made-up notebook: the graph that the old order is read with."""
        self.assertIn("in a new directory under `$SCRATCH/speaker/`", flat(step(3)))
        self.graph = self.file("baseline/graph.json", self.book.graph)     # and step 7's plan takes it: `Apart`
        self.note[3] = self.graph

    def trial(self):
        call = json.loads(filled(shell(step(4), '{"ref"'), NODE="n1", DOC=DOC))
        return self.update(call)

    def s4(self):
        self.assertIsNotNone(self.go("principal switch check")["would_be_left"])
        got = self.go("principal switch freeze")
        self.assertEqual((got["frozen"], got["already"], got["key_file"]), (True, False, True))
        self.note["code"] = got["code"]
        self.assertTrue(self.go("principal switch freeze")["already"])
        self.go("principal switch keys")
        keys = self.go("principal switch keys --mark --root DIR", DIR=self.project)["keys"]
        self.assertEqual([k["marked"] for k in keys], [True])
        self.assertEqual(self.go("principal health")["branch"], "moving")
        self.assertIn("docs-write-gate", self.trial())
        self.assertIn("The notebook is frozen and is not written any more", self.words)
        self.note[4] = T

    def second(self) -> dict:
        """The other machine: a home with no store, and a checkout of the same project."""
        top = os.path.join(self.tmp, "second")
        if not os.path.isdir(top):
            shutil.copytree(self.project, os.path.join(top, "project"))
            key = Path(top, "project", ".principal", "notebook.json")       # this machine's mark did not travel yet
            key.write_text(json.dumps({k: v for k, v in json.loads(key.read_text()).items() if k != "frozen"}, indent=2))
            os.makedirs(os.path.join(top, "home"))
        env = {k: v for k, v in self.env.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PROJECT_DIR")}
        return {"env": dict(env, HOME=os.path.join(top, "home")), "cwd": os.path.join(top, "project")}

    def s5(self, way="gated"):
        there = self.second()
        if way == "off":
            self.assertTrue(self.owner("principal switch machine --way off")["ok"])
        else:
            proof = self.owner("principal switch freeze --code CODE", CODE=self.note["code"], **there)
            self.assertIs(proof["key_file"], False)                     # the freeze there marks nothing: the next line does
            self.assertIn("It marks no checkout, so `key_file` may be false", flat(step(5)))
            self.assertEqual([k["marked"] for k in self.owner("principal switch keys --mark", **there)["keys"]], [True])
            self.assertIn("wrong-proof", self.owner("principal switch machine --way gated --proof WORDS", 4, WORDS="made-up"))
            self.owner("principal switch machine --way gated --proof WORDS", WORDS=proof["proof"])
        self.assertIs(self.go("principal switch check")["second_machine"]["this_freeze"], True)

    def s6(self):
        self.assertFalse(self.go("principal switch check")["discard_would_refuse"])
        self.note[6] = self.go("principal switch discard")["kept"]
        self.go("principal role sitting")
        self.assertEqual(self.go("principal init-check")["first_import"]["state"], "offered")

    IMPORT = "principal first-import --confirmed-in-chat HOST "

    def fi(self, tail, code=0, **fill):
        return self.go(self.IMPORT + tail, code, HOST=self.go("principal init-check")["host"], SCRATCH=self.scratch,
                       SITTING=SID, **fill)

    def fetched(self, helper, nodes):
        """An import fetcher's transcript, as the harness writes it."""
        tabs, graph = self.book.list(), model.load(self.graph)
        lines = [fetch.tool_call("c0", {"object": "project", "id": DOC}, {"kind": "file"}),
                 fetch.tool_result("c0", {"verdict": "allow", "data": fetch.doclist(tabs)})]
        for i, n in enumerate(nodes, 1):
            name, rev = self.book.tabs[n][:2]
            xml = view(graph, name, rev)
            lines += [fetch.tool_call("c%d" % i, {"object": "node", "id": n}, {"kind": "view", "sinceRev": 0}),
                      fetch.tool_result("c%d" % i, {"verdict": "allow", "rev": rev, "data": {"rev": rev, "xml": xml,
                                                                                             "complete": True}})]
        lines.append(fetch.handed("tab list complete\n" + "".join("%s %d complete\n" % (n, self.book.tabs[n][1])
                                                                  for n in nodes) + "status: ok"))
        base = os.path.join(self.subagents, "agent-" + helper)
        with open(base + ".jsonl", "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        with open(base + ".meta.json", "w", encoding="utf-8") as fh:
            json.dump({"agentType": "principal:import-fetcher"}, fh)
        where = first_import.fetch_sessions_dir(self.h)                 # what the launch gate notes of the launch
        os.makedirs(where, exist_ok=True)
        open(os.path.join(where, SESSION), "w").close()

    def s7(self, batch="imp1", check=0):
        if self.go("principal init-check")["fetch_left"]:
            self.fi("--clean --scratch SCRATCH")
        d = os.path.join(self.scratch, "coordinator", "lists", SID + "-open-1-fetch")
        os.makedirs(d, exist_ok=True)
        self.doclist = os.path.join(d, "doc-%s.json" % DOC)
        with open(self.doclist, "w", encoding="utf-8") as fh:
            json.dump(fetch.doclist(self.book.list()), fh)
        out = os.path.join(self.scratch, "speaker", "first-import-page")
        self.fi("--capture-open --scratch SCRATCH")
        cursor = self.data(*self.page.list("ordo", out, limit=1))["db_read"]["next_cursor"]
        self.data(*self.page.list("ordo", out, limit=1, cursor=cursor))
        self.data(*self.page.list("lines", out, limit=1))
        plan = self.fi("--plan DOCLIST --out SCRATCH/coordinator/import-plan --sitting SITTING --batch BATCH",
                       DOCLIST=self.doclist, BATCH=batch)
        with open(plan["jobs_file"], encoding="utf-8") as fh:
            jobs = json.load(fh)
        self.jobs = [j["id"] for j in jobs]
        self.go("principal board add --jobs SCRATCH/coordinator/import-plan/jobs.json", SCRATCH=self.scratch)
        for i, j in enumerate(jobs, 1):
            token = self.go("principal board lease take --by SITTING --for coordinator", SITTING=SID)
            token = re.search(r"\b[0-9a-f]{16}\b", token if isinstance(token, str) else json.dumps(token))[0]
            with open(j["inputs"]["nodes"], encoding="utf-8") as fh:
                nodes = fh.read().split()
            helper = "%sh%d" % (batch, i)
            self.tool("board.py", "claim", j["id"], "--by", "coordinator", "--lease", token)
            self.fetched(helper, nodes)
            self.tool("board.py", "done", j["id"], "--by", "coordinator", "--lease", token, "--result", self.file(
                "result.json", {"helper": helper, "status": "ok", "tabs": len(nodes)}))
            self.tool("board.py", "lease", "drop", "--by", "coordinator", "--lease", token)
        time.sleep(1.1)                                                 # the board's times are whole seconds
        self.fi("--capture-open --scratch SCRATCH")
        self.lists(out)
        return self.fi("--capture-check", check)

    def s8(self, code=0):
        got = self.fi("--jobs JOB", code, JOB=self.jobs)
        if code:
            return got
        self.assertEqual((got["compare"]["ok"], self.go("principal init-check")["first_import"]["state"]), (True, "checked-ok"))
        self.counted(got)
        lacks = self.go("principal switch discard --lacks")
        self.assertLessEqual({"by_source", "by_word", "written", "unaccounted"}, set(lacks))
        if lacks["unaccounted"]:
            ids = os.path.join(self.new("lacks"), "ids.json")
            self.go("principal switch discard --lacks --out FILE", FILE=ids)
            self.account(ids)
            self.assertFalse(self.go("principal switch discard --lacks")["unaccounted"])
        return got

    def counted(self, got):
        """The counts step 8 names, each worked out from the graph of step 3 as the text says, against the reply."""
        self.assertEqual((got["compare"]["differing"], got["compare"]["counts_equal"], got["sides"]["ai"]), (0, True, "ok"))
        words = step(8)
        words = words[words.index("The reply counts the user's side"):words.index("Three things have no number")]
        ai = {node for node, tab in self.book.tabs.items() if tab[2] in ("ai-root", "ai-q")}
        with open(self.graph, encoding="utf-8") as fh:
            mine = [q for q in json.load(fh)["questions"] if q["body"] not in ai]
        theses = [t for q in mine for t in q["theses"]]
        party = sum(q.get("project") == "tradition" for q in mine)
        want = {"sides": {"user": len(mine) - party, "tradition": party},
                "tables": {"thesis": len(theses), "application": sum(len(t["applications"]) for t in theses),
                           "item": sum(len(q.get(k) or []) for q in mine for k in ("notes", "works", "definitions"))},
                "edges": {k: sum(len(t.get(k + "s") or []) for t in theses) for k in ("term", "mention", "tradition")}}
        named = {}
        for key, more in re.findall(r"(?m)^- `(\w+)`, its ([^:]+):", words):
            named.setdefault(key, set()).update(re.findall(r"`(\w+)`", more))
        self.assertEqual(named, {k: set(v) for k, v in want.items()})
        self.assertEqual({k: {w: got[k][w] for w in v} for k, v in want.items()}, want)
        self.assertGreater(want["sides"]["user"], 0)
        self.assertIn("the counts of it that step 8 names", flat(step(3)))

    def account(self, path):
        """The user's reason for each id, in the list the text's own line makes of the ids."""
        line = "principal switch discard --account REASONFILE"
        self.assertIn("account-malformed", self.owner(line, 4, REASONFILE=path))        # the ids are not the reasons
        made = json.loads(self.sh(shell(step(8), "jq ").replace("FILE", path)))
        self.assertIn("account-no-why", self.owner(line, 4, REASONFILE=self.file("reasons.json", made)))
        for e in made:
            e["why"] = "a rehearsal's, never in the notebook"
        self.owner(line, REASONFILE=self.file("reasons.json", made))

    def s9(self):
        got = self.go("principal check")
        self.assertEqual((got["ok"], got["errors"]), (True, 0), got)

    def s10(self):
        copy = self.go("principal backup")["path"]
        self.assertIn("FILE is the `path` just printed", flat(step(10)))
        held = Path(copy).read_bytes()
        out, back, there = (os.path.join(self.tmp, "%s-%d-" % (n, self.n)) for n in ("out", "back", "restored"))
        block = next(b.lines for b in S.pieces(step(10))[0] if b.lines[0].startswith("owner"))
        for i, more in enumerate(({}, {"PRINCIPAL_CONFIG_DIR": self.h})):       # a terminal without the variable, and one with it
            env, got = dict(self.env, **more), None
            place = {"DIR": there + str(i), "OUTFILE": out + str(i), "BACKFILE": back + str(i), "FILE": copy}
            os.makedirs(place["DIR"], mode=0o700)
            for line in block[1:]:                                      # each as it is printed, in its order
                m = re.fullmatch(r"export (\w+)=(\w+)|unset (\w+)", line)
                if not m:
                    got = self.owner(line, env=env, **place)
                elif m[3]:
                    env.pop(m[3], None)
                else:
                    env[m[1]] = place[m[2]]
            self.assertEqual((got["ok"], got["differing"]), (True, 0))
        self.assertEqual(Path(copy).read_bytes(), held)                 # the day's copy stands as it was made
        beside = sorted(p.name for p in Path(copy).parent.glob(Path(copy).name + "?*"))
        self.assertIn("leaves two files beside it, %s and %s, which" % tuple(
            n.replace(Path(copy).name, "FILE") for n in reversed(beside)), flat(step(10)))
        for name in beside:                                             # the user removes them, and the copy is whole
            os.remove(os.path.join(os.path.dirname(copy), name))
        self.assertEqual(Path(copy).read_bytes(), held)

        # the backup of step 1, whose name this one took, is as it was: in the kept store, or under its own day
        name, was = self.first_backup
        places = [os.path.dirname(copy)] + [d for d, _, _ in os.walk(discard.kept_dir(self.h))]
        held = [p for p in (os.path.join(d, name) for d in places) if os.path.exists(p)]
        self.assertIn(was, [Path(p).read_bytes() for p in held])
        self.assertIn("that backup was copied first into the kept store NAME", flat(step(10)))

    def s11(self):
        self.go("principal switch carry --check")
        got = self.go("principal switch carry")
        self.assertFalse(got["differing"] or got["not_carried"] or got["left_on_files"], got)
        self.assertIs(got["ok"], True)

    def s12(self):
        got = self.go("principal switch check")
        self.assertEqual((got["sessions_older"], got["sessions_alive"], got["open_lines"]), (0, 1, 0))
        records = self.new("old")
        versions = {k: v for k, v in self.lists(records).items() if k.startswith("lines/")}
        at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = shell(step(12), "python3 ").replace("${CLAUDE_PLUGIN_ROOT}", S.ROOT)
        before = self.sh(re.sub(r"\bT$", at, filled(line, RECORDS=records + "/lines", V=self.file("v.json", versions),
                                                    GRAPH=self.graph)))
        flip = self.flip()
        after = self.go("principal ops lines order --at T", T=at)
        jq = shell(step(12), "jq ")
        one, two = (self.sh(jq.replace("OLDFILE", self.file(n, d if isinstance(d, str) else json.dumps(d))))
                    for n, d in (("old.json", before), ("new.json", after)))
        self.assertTrue(one.strip())
        self.assertEqual([ln.split()[0] for ln in one.splitlines()], [ln.split()[0] for ln in two.splitlines()])
        self.sh("ls " + shell(step(12), "ls ").split()[1].replace("HOME", self.go("principal init-check")["home"]))
        self.note[12] = T
        return flip, one, two

    def flip(self, view=True):
        got = self.go("principal switch flip")
        self.assertEqual((got["ok"], got["record"], got.get("late"), got.get("gone")), (True, "store", None, None), got)
        health = self.go("principal health")
        self.assertEqual((health["branch"], health["docs_frozen"]), ("store", True))
        if view:
            self.view()
        return got

    def view(self):
        """The view, by the text's own line after the flip: the role that stands is filled, and no prompt says any more
        that it is not loaded; nor is a role taken twice."""
        words = step(12)
        self.assertLess(words.index("\nprincipal switch flip\n"), words.index("**The view.**"))
        self.assertIn("VIEW NOT LOADED", json.dumps(self.ev("prompt", prompt="made up")))
        self.assertTrue(self.go(shell(words, "principal role "))["parts"])
        self.assertNotIn("VIEW NOT LOADED", json.dumps(self.ev("prompt", prompt="made up")))
        c = core.open_store(self.h, "ro")
        try:
            self.assertEqual(c.execute("SELECT count(*) FROM session_role WHERE session=?", (SESSION,)).fetchone()[0], 1)
        finally:
            c.close()

    def made(self, name) -> str:
        """A new directory, made by step 13's own line."""
        path = self.new(name)
        os.rmdir(path)
        self.sh(re.sub(r"\bDIR\b", path, shell(step(13), "mkdir ")))
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)
        return path

    def project(self, now, **kw):
        out = self.made("projection")
        return out, self.go("principal project ordo DIR --page-now DIR_COPY", DIR=out, DIR_COPY=now, **kw)

    def s13(self):
        self.copy = self.new("copy")
        versions = self.lists(self.copy)
        out, got = self.project_(self.copy)
        self.assertIn("projected and not acked", str(self.behind()))
        writes = []
        for coll in ("lines", "ordo"):
            for name in sorted(os.listdir(os.path.join(out, coll))):
                v = versions.get("%s/%s" % (coll, name[:-5]))
                writes.append({"op": "set", "collection": coll, "doc_id": name[:-5], "file_path": os.path.join(out, coll, name),
                               **({"if_version": v} if v else {})})
        self.page.batch(writes)
        self.data({"action": "batch", "url": PAGE, "writes": writes}, {"db_write": {"op": "batch", "committed": True}})
        self.assertEqual(self.behind(), [])
        self.note[13] = T
        return got

    def behind(self) -> list:
        """What the hook would say, two minutes on, of a projection whose ack is not noted."""
        c = core.open_store(self.h, "ro")
        try:
            return view_._page_items(c, time.time() + 2 * view_.PAGE_LATE_S)
        finally:
            c.close()

    project_ = project                                                  # `project` is the directory's name in the base

    def edit(self, name="BODY", **more):
        call = json.loads(filled(shell(step(14), '{"ref":{"object":"node","id":"BODY"},"container"'), BODY="n1", DOC=DOC,
                                 REV=str(self.book.tabs["n1"][1]), FIRST="b-" + self.book.tabs["n1"][0]))
        return dict(call, **more)

    def s14(self, broken=None):
        # the three checks come before the opening
        call = self.file("call.json", {"tool_name": SERVER + "update", "cwd": self.project, "tool_input": self.edit()})
        line = shell(step(14), "python3 ${CLAUDE_PLUGIN_ROOT}/hooks/convention-gate.py")
        self.assertEqual(self.sh(re.sub(r"\bCALL\b", call, line.replace("${CLAUDE_PLUGIN_ROOT}", S.ROOT))).strip(), "{}")
        self.assertIn("line-never-opened", self.go("principal switch line done", 4))
        self.assertTrue(self.update(self.edit()))                       # no opening stands
        self.go("principal switch line open")
        self.assertIn("line-open", self.go("principal switch line open", 4))
        quoted = self.edit()
        quoted["payload"] = dict(quoted["payload"], ifRev=str(quoted["payload"]["ifRev"]))
        self.assertEqual(self.update(quoted), {"docs-write-gate"})      # and the opening still stands
        for said in (self.words, flat(step(14)).replace("`ifRev`'s own words, that it `must", "must")):
            self.assertIn("must be the tab's revision as a bare integer", said)
        self.assertEqual(self.update(self.edit()), set(), self.words)
        self.assertEqual(self.book.first("n1"), SENTENCE)
        self.go("principal switch line done")
        self.assertIn("line-done", self.go("principal switch line open", 4))
        self.assertTrue(self.update(self.edit()))
        return self.since(broken)

    def explore(self):
        """Step 13, 5: refused before the user's own word, and given after it."""
        address = "https://page.invalid/artifact/EXPLORE"
        out, held = self.made("explore"), self.file("address", address + "\n")
        self.assertIn("access-no-word", self.go("principal project explore DIR --access FILE", 4, DIR=out, FILE=held))
        self.assertIs(self.owner("principal page-word give ADDRESS", ADDRESS=address)["ok"], True)
        self.go("principal project explore DIR --access FILE", DIR=out, FILE=held)
        self.assertEqual(os.listdir(out), ["explore.json"])

    def since(self, broken=None, code=0):
        """The files of tabs, their jobs, each read by a fetcher, and the save. `broken`: a tab whose last read failed."""
        d = self.new("revs")
        line = shell(step(14), "python3 -c ")
        n = self.sh(line.replace(" LISTFILE DIR", " %s %s" % (self.doclist, d))).strip()
        self.assertEqual(n, str(len(self.book.tabs)))
        jobs = [{"id": "%s-revs%d-%d-fetch" % (SID, self.tick, i), "sitting": SID, "batch": "revs%d" % self.tick, "row": str(i),
                 "kind": "fetch", "tier": "small", "waits_on": [],
                 "inputs": {"purpose": "revs", "notebook": ART, "tabs": os.path.join(d, name)}}
                for i, name in enumerate(sorted(os.listdir(d)), 1)]
        self.go("principal board add --jobs FILE", FILE=self.file("revs-jobs.json", jobs))
        time.sleep(1.1)                                                 # a read is after `line done`, to the second
        script = frozen_made.Script(datetime.datetime.now(datetime.timezone.utc), DOC)
        script.every(self.book.now())
        frozen_made.Reads.put(self, "revs1", script.denied(broken) if broken else script)
        got = self.go("principal switch revs save --helper ID --helper ID", 4 if broken else code, ID="revs1")
        return got if broken or code else got["since_copy"]

    def s14_seen(self, since):
        self.compared = since["file"]
        self.assertEqual([c["node"] for c in since["changed"]], ["n1"])
        self.assertEqual((since["gone"], since["new"], since["left_out"], since["no_rev"]), ([], [], ["n9"], []))
        self.note[14] = T

    def s15(self):
        self.assertIn("no role is taken here, and the line would be refused", flat(step(15)))
        self.assertNotIn("VIEW NOT LOADED", json.dumps(self.ev("prompt", prompt="made up")))     # loaded at step 12
        rows_ = next("\n".join(b.lines) for b in S.pieces(step(15))[0] if b.lines[0].startswith('{"ops"'))
        got = self.go("principal write --from FILE", FILE=self.file("first.json", rows_))
        self.assertIs(got["ok"], True)
        owed = [o["text"] for o in self.go("principal owed")["owed"]]
        self.assertEqual(sorted(owed), sorted(o["text"] for o in json.loads(rows_)["ops"]))

    def entry(self) -> str:
        """The id of the night's entry in the work in hand."""
        said = self.go("principal inhand list STATE", STATE=self.state)
        return re.search(r"(?m)^- (\w+) \(.*\) the switch night is under way", said)[1]

    def to(self, n):
        """The steps from the first to n."""
        for i in range(1, n + 1):
            getattr(self, "s%d" % i)() if i != 14 else self.s14_seen(self.s14())


class Night(Steps):
    #: the step the table names before step i: from 9 on it sends to 9, where the note says no more
    TABLE = {i: i for i in range(3, 16)} | {8: 7, 10: 9, 11: 9, 12: 9}

    def test_the_steps_in_order(self):
        """From the first line to the last; before each step, the table names it."""
        self.s1()
        other = self.alive("s-other")
        self.assertEqual(self.next(), "step 2")
        self.harness.end(other)                                         # closed a moment ago; its transcript stays
        self.assertEqual(self.next(), "step 2")                         # still counted: "wait, and run the command again"
        self.assertIn("One closed just now is counted until ten minutes after its last word", table(step(2))["sessions_alive"])
        self.assertEqual(switch.FRESH, 10)
        past = time.time() - (switch.FRESH + 1) * 60
        os.utime(os.path.join(os.path.dirname(self.sess), "s-other.jsonl"), (past, past))
        self.s2()
        for i in range(3, 16):
            self.assertRegex(self.next(), r"^step %d\b" % self.TABLE[i], "before step %d" % i)
            self.s14_seen(self.s14()) if i == 14 else getattr(self, "s%d" % i)()
            if i == 13:
                self.explore()
            if i == 14:
                compared = self.compared
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        late = self.go("principal ops lines late --compare FILE --at T", FILE=compared, T=now)
        self.assertEqual(len(late["ops"]), 1)                           # printed and not written, as opening.md says
        self.assertNotIn("late-", json.dumps(self.run_(["principal", "lines"])))
        self.go("principal inhand done STATE ID", STATE=self.state, ID=self.entry())
        self.assertIn("record-written", self.go("principal switch flip-back --page-restored", 4))       # no return
        self.assertEqual(self.go("principal measure")["counts"]["sitting_on_user_side"], {"n": 0})
        self.assertIn("What must be seen: `sitting_on_user_side` with `n` 0.", flat(TEXT))
        # what is left are the ways back and on, below, and those that are not run
        self.assertEqual(sorted({t for _, t in self.said} - self.ran), sorted(ELSEWHERE | NEVER))


#: lines of the text that this order has no place for: each is run by a test of `Ways` or `Apart`
ELSEWHERE = {
    "principal first-import --confirmed-in-chat HOST --clean --scratch SCRATCH",
    "principal switch discard --with-written", "principal switch flip --with-left", "principal switch flip-back", "principal switch keys --unmark",
    "principal switch keys --unmark --root DIR", "principal switch machine --way off", "principal switch put-back",
    "principal switch put-back NAME", "principal switch unfreeze"}
#: the smoke check wants a helper that was truly started; the two others are named by the text as not to be run
NEVER = {"principal smoke check --since T", "principal board init", "principal write"}


class Ways(Steps):
    """**Again** and **Back**, from where the text gives them, and what was cut off, gone on with."""

    def dead(self, line, point, then, **fill):
        """The command stopped dead at `point`; the table's next begins so."""
        with mock.patch.dict(os.environ, PRINCIPAL_FAULT=point):
            self.go(line, KILLED, **fill)
        self.assertTrue(self.next().startswith(then), (point, self.next()))

    def test_what_was_cut_off_and_again_from_after_the_flip(self):
        self.to(5)
        self.dead("principal switch discard", "discard-4", "step 6")    # and once the store is moved: `Apart`
        self.note[6] = self.go("principal switch discard")["kept"]
        self.go("principal role sitting")
        self.assertRegex(self.next(), r"^step 7\b")
        for i in range(7, 12):
            getattr(self, "s%d" % i)()
        self.dead("principal switch flip", "flip-move", "step 12")
        self.flip()
        # the flip taken back and made again with no import between: the view stands, and the line is not run
        self.assertEqual(self.go("principal switch flip-back")["record"], "files")
        self.flip(view=False)
        self.assertNotIn("VIEW NOT LOADED", json.dumps(self.ev("prompt", prompt="made up")))
        self.assertIn("the view stands already, and the line is not run", flat(step(12)))
        self.stands()
        # Again 2: the way back from the flip first, itself cut off; then 4 and 5
        self.note["back"] = T                                           # "before its first command"
        self.dead("principal switch flip-back", "flipback-move", "that section")
        self.assertIs(self.seen()["flip_pending"], True)                # and by its word, without the note: `Apart`
        self.assertEqual(self.go("principal switch flip-back")["record"], "files")
        self.assertEqual(self.go("principal health")["branch"], "moving")
        self.assertIn("not-store", self.go("principal switch flip-back", 4))
        del self.note["back"]
        first = self.note[6]
        self.s6()
        self.assertNotEqual(self.note[6], first)
        self.assertRegex(self.next(), r"^step 7\b")
        self.s7("imp2")
        for i in range(8, 13):
            getattr(self, "s%d" % i)()
        self.assertRegex(self.next(), r"^step 13\b")

    def test_again_after_an_import_that_was_refused(self):
        self.to(7)
        self.assertTrue(self.go("principal init-check")["fetch_left"])
        self.s7("imp2")                                                 # begun again before 8: its first line is `--clean`
        self.assertIn("principal first-import --confirmed-in-chat HOST --clean --scratch SCRATCH", self.ran)
        writes = [{"op": "set", "collection": "ordo", "doc_id": "rule", "if_version": 1, "file_path": self.file(
            "rule.json", {"r": [3]})}]
        self.page.batch(writes)
        self.data({"action": "batch", "url": PAGE, "writes": writes}, {"db_write": {"op": "batch", "committed": True}})
        said = self.s8(4)
        self.assertIn("page-written-after-capture", said)
        self.assertIn("step 7 again", table(step(8))["page-written-after-capture"])
        got = self.go("principal init-check")
        self.assertEqual(got["first_import"]["state"], "offered")       # it imported nothing
        self.assertRegex(self.next(), r"^step 7\b")
        self.s7("imp3")
        self.s8()
        self.assertRegex(self.next(), r"^step 9\b")

    def test_a_store_that_holds_rows_of_its_own(self):
        self.to(5)
        old.attempt(self.h, "import", old.IMPORT, lambda t: old.node(t, "gamma"))
        self.assertIn("written", self.go("principal switch check")["discard_would_refuse"])
        self.assertIn("written", self.go("principal switch discard", 4))
        got = self.owner("principal switch discard --with-written")
        self.assertTrue(got["ok"] and got["kept"])

    def back(self, page):
        """**Back**, its parts in order, from where the flip stands or not. `page`: something was projected."""
        if self.go("principal health")["branch"] == "store":
            self.assertEqual("page-projected" in str(self.go("principal switch flip-back", 4 if page else 0)), page)
            if page:
                self.restore()
                self.assertEqual(self.go("principal switch flip-back --page-restored")["record"], "files")
        self.assertIn("frozen", self.go("principal switch keys --unmark --root DIR", 4, DIR=self.project))
        self.assertIs(self.go("principal switch unfreeze")["frozen"], False)
        self.assertEqual([k["marked"] for k in self.go("principal switch keys --unmark --root DIR", DIR=self.project)["keys"]],
                         [False])
        if os.path.isdir(os.path.join(self.tmp, "second")):
            there = self.second()
            self.assertIs(self.owner("principal switch unfreeze", **there)["frozen"], False)
            self.assertEqual([k["marked"] for k in self.owner("principal switch keys --unmark", **there)["keys"]], [False])
        if self.book.first("n1") == SENTENCE:
            call = json.loads(filled(next(ln for b in S.pieces(part("Back"))[0] for ln in b.lines if '"delete"' in ln),
                                     BODY="n1", DOC=DOC, REV=str(self.book.tabs["n1"][1]), ID="b-sentence", HASH="h"))
            self.assertEqual(self.update(call, who=None), set(), self.words)    # an ordinary session of the user's
            self.assertEqual(self.book.first("n1"), "root-q")
        self.assertEqual(self.go("principal health")["branch"], "files")
        self.trial()
        self.assertNotIn("frozen", self.words)
        self.go("principal inhand done STATE ID", STATE=self.state, ID=self.entry())
        self.assertNotIn("the switch night", self.go("principal inhand list STATE", STATE=self.state))

    def restore(self):
        """The page as it was, from DIR_COPY; and `diff -r`, as the text writes it."""
        now = self.new("look")
        versions, writes = self.lists(now), []
        for coll in sorted(os.listdir(now)):
            for name in sorted(os.listdir(os.path.join(now, coll))):
                old_, key = os.path.join(self.copy, coll, name), "%s/%s" % (coll, name[:-5])
                at = {"collection": coll, "doc_id": name[:-5], "if_version": versions[key]}
                if not os.path.exists(old_):
                    writes.append({"op": "delete", **at})
                elif not filecmp.cmp(old_, os.path.join(now, coll, name), shallow=False):
                    writes.append({"op": "set", "file_path": old_, **at})
        self.assertTrue(writes)
        line = shell(part("Back"), "diff -r")
        self.sh(filled(line, DIR_COPY=self.copy, DIR_NOW=now), 1)       # as it is now: not as it was
        self.page.batch(writes)
        self.data({"action": "batch", "url": PAGE, "writes": writes}, {"db_write": {"op": "batch", "committed": True}})
        now = self.new("now")
        self.lists(now)
        self.assertEqual(self.sh(filled(line, DIR_COPY=self.copy, DIR_NOW=now)), "")

    def test_back_after_the_store_was_set_aside(self):
        self.to(4)
        self.s5("off")
        self.s6()
        first = self.note[6]
        self.go("principal switch put-back")
        self.assertIn("no-name", self.go("principal switch put-back", 4))
        self.go("principal switch put-back NAME", NAME=first)
        self.back(False)

    def test_back_from_the_sentence_and_the_night_begun_again(self):
        self.to(14)
        code = self.note["code"]
        self.back(True)
        # Again, after the edit: from step 2, a new freeze, a new code, a new proof
        self.note = {1: T}
        for i in range(2, 9):
            self.assertRegex(self.next(), r"^step %d\b" % {2: 3, 8: 7}.get(i, i))
            self.s7("imp2") if i == 7 else getattr(self, "s%d" % i)()
        self.assertNotEqual(self.note["code"], code)
        out = os.path.join(self.tmp, "last-out")
        self.owner("principal export --out OUTFILE", OUTFILE=out)
        with open(out, encoding="utf-8") as fh:
            words = fh.read()
        self.assertIn(ANCHOR, words)
        self.assertNotIn("THE RECORD HAS MOVED", words)


class Apart(Steps):
    """Where the text and the code were once found not to agree: each state is made, and what the text says of it is done."""

    CHECK = "principal switch check --hours 24"
    PUT = "principal switch put-back"

    def look(self) -> str:
        """The first look as the text orders it, every line of **Which step is next** in its turn, none refused; what the
        table then says. The withdrawal is for a role that stood already."""
        lines = [ln.strip() for b in S.pieces(part("Which step is next"))[0] for ln in b.lines]
        self.assertIn("state.py scratch", lines[0])                     # the note is found before any row is read
        self.night()
        for line in lines[1:]:
            if not line.startswith("principal withdraw "):
                self.go(line)
        return self.next()

    def night(self) -> str:
        """The night's sitting and its directory, by the text's own line, from any session: no role, no variable of the harness."""
        line = shell(part("Which step is next"), "python3 ").replace("${CLAUDE_PLUGIN_ROOT}", S.ROOT)
        said = self.sh("unset CLAUDE_CODE_SESSION_ID; " + line).splitlines()
        self.assertEqual((said[0], os.path.realpath(said[1])), (SID, os.path.realpath(self.scratch)))
        return os.path.join(said[1], "speaker", "night.md")

    def test_the_note_is_found_and_the_import_of_tonight_stands(self):
        """After a `/clear` past step 8: the note is found by the text's line, and no row sends to `switch discard`. With
        no note the text runs no row at all."""
        self.to(8)
        with open(self.file("night.md", "\n".join("%s" % k for k in self.note)), encoding="utf-8") as fh:
            wrote = fh.read()
        self.ev("start", source="clear")
        self.assertRegex(self.look(), r"^step 9\b")
        self.assertEqual(Path(self.night()).read_text(encoding="utf-8"), wrote)
        head = flat(part("Which step is next"))
        self.assertIn("run no row of the table, and never `switch discard`", head)
        self.assertLess(head.index("tools/state.py scratch"), head.index("| what is read"))
        # the note lost for good: the store says whose the import is, and the user is not asked
        self.assertIs(self.go(self.CHECK)["import_this_freeze"], True)
        self.assertIn("is read and not remembered: `import_this_freeze` of `principal switch check`", head)
        self.note = {1: T, 3: self.graph, 4: T}
        self.assertRegex(self.next(), r"^step 9\b")

    def test_an_import_of_an_older_freeze_is_set_aside_though_the_note_has_step_6(self):
        self.to(5)
        self.assertIs(self.go(self.CHECK)["import_this_freeze"], False)     # the rehearsal's
        self.note[6] = "made up"
        self.assertRegex(self.next(), r"^step 6: what stands there is not of this freeze")
        self.assertIn("gives `import_this_freeze` true, the import that stands is tonight's", flat(step(6)))
        self.s6()
        self.assertIs(self.go(self.CHECK)["import_this_freeze"], False)     # none stands
        self.assertRegex(self.next(), r"^step 7\b")

    def test_the_tab_the_sentence_stands_on_is_never_one_of_the_ai_s(self):
        """An `order` is a place among the tabs under one parent: the AI's root and what is under it may have the lowest there
        is. The two texts choose the tab in the same words, and the gate lets the edit by on no tab of the AI's."""
        rule = ("of the tabs at the top level, which have no `subtabOf`, leave out each that `ai_root` of", "lists, by its `tab` or its `node`",
                "whose `order` is lowest, compared as text; of two alike, the one whose tab id is.")
        for words in (flat(step(14)), flat(S._read(S.ROOT, S.RECORD))):
            for w in rule:
                self.assertIn(w.lower(), words.lower())
            self.assertNotIn("the tab whose `order` is lowest", words)
        with open(os.path.join(self.project, ".principal", "notebook.json"), encoding="utf-8") as fh:
            ai = {i for e in json.load(fh)["ai_root"] for i in (e["tab"], e["node"])}
        tabs = self.book.list()
        for t, order in (("t1", "a1"), ("t3", "a0"), ("t4", "Zz"), ("t2", "a0")):
            tabs[t]["order"] = order
        got = fetch.doclist(tabs)
        body = {f["id"]: f["content"]["id"] for f in got["files"]}
        self.assertIn(body[min(tabs, key=lambda t: tabs[t]["order"])], ai)      # as the words were before
        left = [t for t, m in tabs.items() if "subtabOf" not in m and not {t, body[t]} & ai]
        self.assertEqual(body[min(left, key=lambda t: (tabs[t]["order"], t))], "n1")
        self.to(13)
        self.go("principal switch line open")
        for node in ("n3", "n4"):
            self.assertTrue(self.update(dict(self.edit(), ref={"object": "node", "id": node})), node)
        self.assertEqual(self.update(self.edit()), set(), self.words)

    def test_the_tab_rule_places_a_tab_with_no_order(self):
        """The two texts say it in the same words, from the tabs left on."""
        said = []
        for words in (flat(step(14)), flat(S._read(S.ROOT, S.RECORD))):
            a = words.index("is lowest, compared as text; of two alike, the one whose tab id is.")
            said.append(words[a:words.index("```", a)].strip())
        self.assertEqual(said[0], said[1])
        self.assertTrue(said[0].endswith("A tab with no `order` stands after every tab that has one, and among those by tab id."))

    def test_a_store_that_never_held_an_import(self):
        """Step 6 answers `no-import` and sets nothing aside: its line says so, no later row sends back to it, and where the
        night stops there is nothing to put back."""
        shutil.rmtree(os.path.join(self.h, "store"))
        state = Path(self.h, "state.json")
        got = json.loads(state.read_text())
        state.write_text(json.dumps({k: v for k, v in got.items() if k in ("projects", "sittings", "served_root")}))
        core.init(self.h, mode="chat")
        self.tool("board.py", "init", "--notebook", ART) if not os.path.exists(os.path.join(self.state, "board.json")) else None
        self.ev("start", source="clear")
        self.to(5)
        self.assertEqual(self.go(self.CHECK)["discard_would_refuse"], {"no-import": 1})
        self.assertIn("or hold `no-import` alone", flat(step(6)))
        self.assertRegex(self.next(), r"^step 7; .*where the note has no line for it, write one first, .*`no-import` where none was set aside")
        self.note[6] = "no-import"
        self.assertIn("no-import", self.go("principal switch discard", 4))
        self.assertIn("no-kept", self.go(self.PUT, 4))
        self.assertIn("`no-import`, Back alone, since no store was kept", flat(step(7)))
        self.s7()
        self.s8()
        self.assertRegex(self.next(), r"^step 9\b")

    def test_a_new_name_at_the_top_of_the_scratch_is_refused_and_step_3_s_place_is_not(self):
        os.makedirs(os.path.join(self.scratch, "speaker", "baseline"))
        Path(self.scratch, "speaker", "baseline", "graph.json").write_text("{}")
        s1local.sweep(self.h)
        os.makedirs(os.path.join(self.scratch, "baseline"))
        with self.assertRaisesRegex(Exception, "local-unclassed"):
            s1local.sweep(self.h)
        self.assertIn("`local-unclassed`", step(3))
        self.assertIn("moved under `$SCRATCH/speaker/`", table(step(8))["local-unclassed"])

    def test_the_second_machine_is_the_user_s_word_alone(self):
        """The proof can be worked out from the code, so the session is refused with the right one too."""
        self.to(4)
        self.assertIn("a session that runs it is refused", flat(step(5)))
        for tail in (["--way", "off"], ["--way", "gated", "--proof", switch.proof_of(self.note["code"])]):
            self.assertIn("alone", self.run_(["principal", "switch", "machine", *tail], 4).replace("own shell only", "alone"))

    def test_what_the_live_rounds_asked_of_the_words(self):
        whole = '{"ref":{"object":"node","id":"BODY"},"engine":"prose","container":{"kind":"project","id":"DOC"},' \
                '"payload":{"kind":"view","sinceRev":0}}'
        self.assertIn(whole, step(14))                                  # the outline cuts the heading short
        self.assertIn("of a failed job too: write each in the note as it comes", flat(step(14)))
        self.assertIn("the failed job's among them", table(step(14))["revs-reread"])
        self.assertIn("Never run the board's tool by its path", flat(S._read(S.ROOT, "agents/coordinator.md")))

    def test_a_second_project_s_files_are_carried(self):
        """Another project of the notebook, with a list of its own: nothing is left, and the flip needs no word of the user."""
        other = os.path.join(self.tmp, "other-state")
        os.makedirs(other, mode=0o700)
        path = Path(self.h, "state.json")
        got = json.loads(path.read_text())
        got["projects"]["made-up-other"] = other
        path.write_text(json.dumps(got))
        self.to(1)
        shutil.copy(os.path.join(self.state, "inhand.json"), other)
        self.assertEqual(self.go("principal switch check")["would_be_left"], {})
        for i in range(2, 11):
            getattr(self, "s%d" % i)()
        got = self.go("principal switch carry")
        self.assertEqual((got["ok"], got["left_on_files"]), (True, {}))
        self.assertEqual(self.go("principal switch flip")["left_on_files"], {})

    def test_a_file_the_store_does_not_hold(self):
        """Told and decided before the freeze; `carry` says it with `ok` true, the flip is refused, and the user's own line
        lets it stay."""
        for d in ("made-up-1", "made-up-2"):
            p = Path(self.h, "brief", d, "sessions", "s-two-places")
            p.mkdir(parents=True)
            (p / "launches.json").write_text("[]")
        left = {"a project that is not recorded": {"launches": 1}}
        self.to(1)
        self.assertEqual(self.go("principal switch check")["would_be_left"], left)
        said = flat(step(4))
        for w in ("`would_be_left` must be empty", "tell the user each project, class and number", "Then ask, and wait",
                  "No freeze is made before it"):
            self.assertLess(said.index(w), said.index("principal switch freeze"))
        for i in range(2, 11):
            getattr(self, "s%d" % i)()
        got = self.go("principal switch carry")
        self.assertEqual((got["ok"], got["left_on_files"]), (True, left))
        self.assertIn("`left_on_files` empty. `ok` does not speak for the last", flat(step(11)))
        self.assertIn("it may hold `launches` alone, a session's second file, and only what the user said at step 4 may stay. It never "
                      "holds `inhand`, `board`, `reach` or `smoke`", flat(step(11)))
        self.assertIn("left-on-files", self.go("principal switch flip", 4))
        self.assertIn("**The files that are left**", table(step(12))["left-on-files"])
        said = flat(step(12))
        a = said.index("**The files that are left.**")
        for w in ("tell the user each project, class and number", "the user decides", "The session never runs the line below, which is refused to it, "
                  "and never proposes it", "only once the user has said, of the files so named, that they may stay"):
            self.assertLess(a, said.index(w))
            self.assertLess(said.index(w), said.index("`principal switch flip --with-left`"))
        self.assertIn("own shell only", self.run_(["principal", "switch", "flip", "--with-left"], 4))
        got = self.owner("principal switch flip --with-left")
        self.assertEqual((got["ok"], got["record"], got["left_on_files"]), (True, "store", left))

    def test_the_smoke_check_comes_after_a_helper(self):
        self.assertNotIn("principal smoke check", step(1))
        self.assertIn("Once the first coordinator of this fetch has come back having started a helper", flat(step(3)))
        self.assertIn("\nprincipal smoke check --since T\n", step(3))

    def test_the_table_s_first_command_before_step_1(self):
        self.assertIn("no kind may not run switch", self.go(self.CHECK, 4))     # the right stands: the role comes first
        self.assertTrue(self.look().startswith("step 1"))

    def test_the_table_s_first_command_after_a_clear(self):
        self.to(4)
        self.ev("start", source="clear")
        self.assertIn("no kind may not run switch", self.go(self.CHECK, 4))
        self.assertRegex(self.look(), r"^step 5\b")

    def test_the_role_after_a_put_back(self):
        """The store put back has the role of the night: none is taken, and the way back goes on."""
        self.assertIn("so none is taken; only where a command is then refused for `an actor with no kind`", flat(step(6)))
        self.to(6)
        self.go(self.PUT)
        self.go(self.CHECK)
        self.assertIn("already took a role in epoch", self.go("principal role sitting", 4))

    def test_the_form_of_the_file_of_reasons(self):
        """The three keys are said; the list is made by the text's own line in `account`, which `s8` goes by."""
        for word in ("table", "key", "why"):
            self.assertIn("`%s`" % word, step(8))
        path = self.file("ids.json", {"lacks": {}, "unaccounted": {"node": [["one"], ["two"]], "edge": [["one", 2]], "doc": []}})
        self.assertEqual(json.loads(self.sh(shell(step(8), "jq ").replace("FILE", path))), [
            {"table": "node", "key": ["one"], "why": ""}, {"table": "node", "key": ["two"], "why": ""},
            {"table": "edge", "key": ["one", 2], "why": ""}])

    def test_the_table_after_a_discard_killed_with_the_store_moved(self):
        """No role stands and `health` is a fault: it says the swap all the same, and the command it names ends it."""
        self.to(5)
        with mock.patch.dict(os.environ, PRINCIPAL_FAULT="discard-5"):
            self.go("principal switch discard", KILLED)
        self.assertIn("store-gone", self.go("principal health", 2))
        self.assertTrue(os.path.isdir(os.path.join(self.h, "store")))   # what the plain look goes by still stands
        record = S._read(S.ROOT, S.RECORD)                              # `untold` is a stop there, but for this one case
        self.assertIn("where it prints `swap_pending` true, a step of the switch night was cut off",
                      flat(record[record.index("### `untold`"):record.index("## When the command cannot run")]))
        self.assertIn("no kind may not run switch", self.go(self.CHECK, 4))
        self.assertTrue(self.next().startswith("step 6"))
        self.assertIs(self.go("principal switch " + self.health()["swap_begun"])["ok"], True)
        self.assertNotIn("swap_pending", self.health())
        self.note[6] = "made up"
        self.assertRegex(self.look(), r"^step 7\b")

    def test_a_way_back_cut_off_is_read_by_its_word(self):
        self.to(12)
        with mock.patch.dict(os.environ, PRINCIPAL_FAULT="flipback-move"):
            self.go("principal switch flip-back", KILLED)
        self.assertTrue(self.next().startswith("step 12"))              # the note did not get its line: the commands stand
        self.assertEqual(self.go("principal switch " + self.go(self.CHECK)["flip_begun"])["record"], "files")

    def test_a_tab_whose_last_read_failed_is_read_again_and_saved(self):
        self.to(13)
        self.assertIn("nothing was saved", table(step(14))["revs-reread"])
        self.assertIn("then again with its fetcher's id added", table(step(14))["revs-reread"])
        said = self.s14(broken="n2")
        self.assertIn("revs-reread: the latest read of 1 tab(s) gave no revision: n2; nothing saved", said)
        self.assertFalse(os.path.exists(os.path.join(self.h, "switch", "revs.json")))
        time.sleep(1.1)                                                 # the job after it reads later, to the second
        again = frozen_made.Script(datetime.datetime.now(datetime.timezone.utc), DOC).outline("n2", self.book.tabs["n2"][1])
        frozen_made.Reads.put(self, "revs2", again)
        got = self.go("principal switch revs save --helper ID --helper ID", ID=["revs1", "--helper", "revs2"])
        self.assertIs(got["ok"], True)
        self.s14_seen(got["since_copy"])


STORE = os.path.join(HERE, "store")
#: a table of refusals -> the files whose words it lists
TABLES = {4: ("switch",), 5: ("switch",), 6: ("discard",), 8: ("first_import", "s1page", "s1local", "ids", "cli", "core"),
          11: ("carry",), 12: ("flip", "carry", "ids"), 13: ("project",), 14: ("frozen", "cli"), "Back": ("flip",)}
#: words that one of those files raises and no table of the text lists: the head of the text says "One that is not listed:
#: stop, tell the user". A new one is written into a table, or here
UNLISTED = {"no-row", "no-word", "not-built", "kept-unreadable", "not-whole",
            "revs-malformed", "revs-not-saved", "revs-other-freeze", "revs-other-form",       # of the compares after it
            "late-not-whole", "late-no-line", "late-ai", "late-no-page"}


def constants(name) -> list:
    """Every string of a file that is no docstring."""
    with open(os.path.join(STORE, name + ".py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    said = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in said]


def raised(name) -> set:
    """The class words a file refuses with: the first of what it hands `Refused`, and the keys of its `words`."""
    with open(os.path.join(STORE, name + ".py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    out = set()
    for n in ast.walk(tree):
        got = None
        if isinstance(n, ast.Call) and n.args and getattr(n.func, "id", getattr(n.func, "attr", "")) in ("Refused", "refused"):
            got = n.args[0]
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript) and \
                getattr(n.targets[0].value, "id", "") == "words":
            got = n.targets[0].slice
        first = next((c.value for c in ast.walk(got) if isinstance(c, ast.Constant) and isinstance(c.value, str)), "") \
            if got is not None else ""
        m = re.match(r"(?:first-import: )?([a-z]+(?:-[a-z]+)+)(?=: | \(|$|;|,)", first)
        if m and m[1] != "first-import":
            out.add(m[1])
    return out


class Words(unittest.TestCase):
    """The tables of refusals against the code."""

    def test_every_revision_of_a_payload_is_a_bare_number(self):
        """The service takes `ifRev` as an integer alone, in every text of the store."""
        seen, texts = 0, os.path.join(S.ROOT, "skills", "office-hours", "store")
        for name in sorted(os.listdir(texts)):
            for value in re.findall(r'"ifRev"\s*:\s*([^,}]*)', S._read(texts, name)):
                seen += 1
                self.assertRegex(value, r"^(?:REV|\d+)$", name)
        self.assertGreaterEqual(seen, 3)

    def test_a_line_for_the_terminal_names_the_program_by_its_path(self):
        """A plain terminal has no `principal` on its path: the rule is said once, at the head of the night, and at the block of
        step 10; and its two `ls` lines, run by a shell, print the program's path."""
        record_ = S._read(S.ROOT, S.RECORD)
        said = record_[record_.index("\n## A line for the terminal\n"):]
        for words in ("the bare word `principal` stands for the program's own path, and the line is handed over with that path "
                      "written out in its place", "never as the bare word and never with a variable",
                      "The path to take is the one whose version, the directory above `bin`, is this session's own"):
            self.assertIn(words, flat(said))
        self.assertLess(said.index("stands for the"), said.index("`principal failed --all`"))
        self.assertIn("The word `principal` in such a line stands for the program's own path, written out as that part says, on the "
                      "other machine that machine's own.", flat(TEXT[:TEXT.index("\n## Which step is next")]))
        ten = flat(step(10))
        rule = "Each `principal` of these lines is handed over as the program's own path, written out"
        self.assertIn(rule, ten)
        self.assertLess(ten.index(rule), ten.index("principal export --out OUTFILE"))

        def sh(line, **env):
            done = subprocess.run(["/bin/sh", "-c", line], capture_output=True, text=True, timeout=60,
                                  env={"PATH": os.environ["PATH"], **env})
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout.split("\n")[:-1]
        self.assertEqual(sh(shell(said, "ls "), CLAUDE_PLUGIN_ROOT=S.ROOT), [os.path.join(S.ROOT, "bin", "principal")])
        there = re.search(r"in the terminal: `(ls [^`]+)`", said)[1]
        with tempfile.TemporaryDirectory() as top:
            for base, env in ((".claude", {"HOME": top}), ("other", {"HOME": top, "CLAUDE_CONFIG_DIR": os.path.join(top, "other")})):
                want = [os.path.join(top, base, "plugins", "cache", "made-up", "principal", v, "bin", "principal") for v in "ab"]
                for p in want:
                    os.makedirs(os.path.dirname(p))
                    open(p, "w").close()
                self.assertEqual(sh(there, **env), want)

    def test_the_night_starts_nothing_offsite(self):
        """Step 10 takes the day's copy on this machine; the road from offsite was walked before, and step 1 asks."""
        ten, asked = flat(step(10)), flat(step(1))
        for words in ("nothing offsite is started or waited for", "under their own account and not as root",
                      "removes OUTFILE, BACKFILE and DIR: they hold", "FILE is not removed", "that the three are removed, and the two beside FILE",
                      "which hold nothing of the record. The user removes those two as well, and nothing else there",
                      "the next opening looks at that (`opening.md`, 2)",
                      "off this machine after the next nightly run that ends well"):
            self.assertIn(words, ten)
        for words in ("whether the rehearsal of the offsite restore passed. In it an earlier night's copy of the store is "
                      "brought back from the nightly backup's repository into a new, private directory that the user's own "
                      "account can write, restored and compared by the lines of step 10, 0 differing.", "with nothing written to the store since that copy",
                      "After it that whole directory is removed, with the other three",
                      "Where it was not done or did not pass, stop"):
            self.assertIn(words, asked)
        for gone in ("offsite job", "brought back from it", "file brought back", "the four are removed"):
            self.assertNotIn(gone, flat(TEXT))
        self.assertIn("tools/offsite.py last", S._read(S.ROOT, "skills/office-hours/store/opening.md"))

    def test_no_empty_line_cuts_a_table(self):
        """A row after an empty line is a table's head, with the line of dashes below it."""
        lines = TEXT.split("\n")
        for i, ln in enumerate(lines):
            if ln.startswith("|") and not lines[i - 1].startswith("|"):
                self.assertRegex(lines[i + 1], r"^\|(?:-+\|)+$", "line %d: %s" % (i + 1, ln))

    def test_every_word_of_a_table_is_one_its_code_says(self):
        for at, files in TABLES.items():
            words = table(part(at) if at == "Back" else step(at))
            self.assertGreater(len(words), 2, at)
            said = [c for f in files for c in constants(f)]
            for w in words:
                self.assertTrue(any(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(w), c) for c in said), (at, w))

    def test_every_word_the_code_raises_is_in_the_text(self):
        files = {f for fs in TABLES.values() for f in fs} - {"cli", "core"}
        got = set().union(*(raised(f) for f in files))
        self.assertGreater(len(got), 60)
        spans = set(re.findall(r"`([a-z][a-z-]+)`", TEXT))
        self.assertEqual(got - spans, UNLISTED)

    def test_every_word_of_the_local_files_is_in_the_table_of_step_8(self):
        self.assertEqual(set(s1local.WORDS) - set(table(step(8))), set())
        self.assertEqual({w for w in s1page.WORDS} - set(table(step(8))), set())

    def test_what_a_table_sends_to_is_there(self):
        """`step N` of any row is a step, and a word it calls the table's is in one."""
        for at in TABLES:
            for w, then in table(part(at) if at == "Back" else step(at)).items():
                for n in re.findall(r"\bsteps? (\d+)", then):
                    self.assertIn(int(n), range(1, 16), (at, w))


class TheTable(unittest.TestCase):
    """**Which step is next**, by itself: every state the night can be read in has one row, and the order of the rows
    is what tells two that fit apart."""

    STATE = {"note": {}, "branch": "files", "docs_frozen": False, "first_import": "not-covered", "swap_pending": False,
             "flip_pending": False, "sessions_older": 0, "sessions_alive": 1, "plugin_versions": {"2.0": 1},
             "transcripts_unread": 0, "open_lines": 0, "second_machine": None,
             "import_this_freeze": None}
    HERE = {"second_machine": {"this_freeze": True}, "import_this_freeze": True}
    OLDER = {"import_this_freeze": False}

    def next(self, note=(), **more):
        return which({**self.STATE, "note": dict.fromkeys(note, T), **more})

    def test_each_row_by_its_state(self):
        far = {1, 3, 4, 6}
        moving = {"branch": "moving", **self.HERE}
        store = {"branch": "store", "docs_frozen": True, "first_import": "checked-ok", **self.HERE}
        for want, note, more in (
                ("that section", far | {"back"}, {"swap_pending": True}),
                ("step 6", far, {"swap_pending": True, "flip_pending": True}),
                ("step 12", far, {"flip_pending": True}),
                ("step 1", set(), {"sessions_alive": 3}),
                ("step 2", {1}, {"sessions_alive": 2}), ("step 2", {1, 3}, {"sessions_older": 1}),
                ("step 2", {1}, {"plugin_versions": {"unknown": 1}}), ("step 2", {1}, {"plugin_versions": {"1.9": 1, "2.0": 1}}),
                ("step 2", {1}, dict.fromkeys(COUNTS)), ("step 2", {1}, {"open_lines": 1}),
                ("step 3", {1}, {}), ("step 4", {1, 3}, {}),            # this session alone is no reason for step 2
                ("step 4, from `principal switch freeze` on", {1, 3}, {"branch": "moving"}),
                ("step 5", {1, 3, 4}, {"branch": "moving"}),
                ("step 5", {1, 3, 4}, {"branch": "moving", "second_machine": {"this_freeze": False}}),
                ("step 6", {1, 3, 4}, {"first_import": "checked-ok", **moving, **self.OLDER}),
                ("step 6", {1, 3, 4}, {"first_import": "not-covered", **moving, **self.OLDER}),
                ("step 6", {1, 3, 4}, {"first_import": "committed-unchecked", **moving, **self.OLDER}),
                ("step 6", far, {"first_import": "checked-ok", **moving, **self.OLDER}),       # the note says less than the store
                ("step 7", {1, 3, 4}, {"first_import": "offered", **moving, **self.OLDER}),
                ("step 7", far, {"first_import": "offered", **moving, **self.OLDER}),
                ("none: the store cannot be read", far, {"first_import": "not-covered", **moving, "import_this_freeze": None}),
                ("step 9", {1, 3, 4}, {"first_import": "checked-ok", **moving}),               # of tonight, the note lacking
                ("step 8", far, {"first_import": "committed-unchecked", **moving}),
                ("Again or Back", far, {"first_import": "checked-differing", **moving}),
                ("none: stop", far, {"first_import": "not-covered", **moving}),
                ("step 9", far, {"first_import": "checked-ok", **moving}),
                ("step 12, from the `health` after its flip", far, store),
                ("step 13", far | {12}, store),
                ("step 14", far | {12, 13}, store),
                ("step 15", far | {12, 13, 14}, store)):
            got = self.next(note, **more)
            self.assertRegex(got, r"^%s(?![0-9])" % want, (note, more))

    def test_no_row_sends_to_a_discard_over_an_import_of_tonight(self):
        """Whatever the import reads, and whether the note has a line for step 6 or was lost."""
        for note in ({1, 3, 4, 6}, {1, 3, 4}):
            for said in ("offered", "committed-unchecked", "checked-differing", "checked-ok", "not-covered"):
                got = self.next(note, branch="moving", first_import=said, **self.HERE)
                self.assertNotRegex(got, r"^step 6", said)

    def test_every_count_is_named_by_step_2(self):
        """Each of the harness's counts is in the table of those that must be met or in the list of those that may stand."""
        may = set(re.findall(r"(?m)^- `(sessions_\w+)` counts", step(2)))
        self.assertEqual(set(COUNTS) - {"open_lines"} | may, set(switch.SESSION_KEYS))
        self.assertFalse(may & set(COUNTS))

    def test_every_row_is_reached_by_that_test(self):
        self.assertEqual(len(rows()), 20)
        for cell, _ in rows():
            fits(cell, {**self.STATE})                                  # each cell's every word is of a known form


if __name__ == "__main__":
    unittest.main()
