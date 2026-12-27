"""The frozen notebook (store/frozen.py): the single opening for its last line, the tabs' revisions saved and compared.
Made-up data and temporary homes only.

Run: cd tools && python3 -m unittest test_store_frozen"""
import contextlib
import datetime
import hashlib
import io
import json
import os
import re
import stat
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import record  # noqa: E402
from store import frozen, paths  # noqa: E402
from store.roles import Refused, Usage  # noqa: E402

ME = kit.actor("sitting", "sess-now")
USER = kit.actor("principal", "terminal")
DOC = "doc-made-up-1"


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        record.set_made_up(self.h, "files")
        record.set_flag(USER, frozen=DOC, home=self.h)
        self.d = os.path.join(self.h, "switch")
        self.open = os.path.join(self.d, "line-open.json")

    def refused(self, word, fn, *args, **kw):
        with self.assertRaises(Refused) as e:
            fn(*args, **kw)
        self.assertTrue(str(e.exception).startswith(word), str(e.exception))
        return str(e.exception)

    def js(self, path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def swap(self):
        os.makedirs(os.path.join(paths.store_dir(self.h), "kept"))
        with open(os.path.join(paths.store_dir(self.h), "kept", "PENDING.json"), "w") as fh:
            fh.write("{}")


class Line(Base):
    def test_open(self):
        got = frozen.line(ME, act="open", home=self.h)
        self.assertEqual(sorted(got), ["ok", "open", "until"])
        body = self.js(self.open)
        self.assertEqual((sorted(body), body["session"], body["doc"]), (["at", "doc", "session"], "sess-now", DOC))
        at, until = (datetime.datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (body["at"], got["until"]))
        self.assertEqual(until - at, datetime.timedelta(minutes=10))
        self.assertEqual(stat.S_IMODE(os.stat(self.open).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.d).st_mode), 0o700)

    def test_a_second_open_while_one_stands(self):
        frozen.line(ME, act="open", home=self.h)
        before = self.js(self.open)
        self.refused("line-open", frozen.line, kit.actor("sitting", "sess-other"), act="open", home=self.h)
        self.assertEqual(self.js(self.open), before)

    def test_an_expired_one_is_set_aside(self):
        frozen.line(ME, act="open", home=self.h)
        body = self.js(self.open)
        with open(self.open, "w", encoding="utf-8") as fh:
            json.dump({**body, "at": "2026-01-01T00:00:00Z"}, fh)
        frozen.line(ME, act="open", home=self.h)
        self.assertEqual(len([n for n in os.listdir(self.d) if ".expired-" in n]), 1)

    def test_no_open_after_done(self):
        frozen.line(ME, act="open", home=self.h)
        os.rename(self.open, self.open + ".used")                     # as the gate does
        self.assertEqual(frozen.line(ME, act="done", home=self.h), {"ok": True, "done": True, "already": False})
        self.refused("line-done", frozen.line, ME, act="open", home=self.h)
        self.assertFalse(os.path.exists(self.open))
        self.assertTrue(frozen.line(ME, act="done", home=self.h)["already"])

    def test_done_closes_an_unused_opening(self):
        frozen.line(ME, act="open", home=self.h)
        frozen.line(ME, act="done", home=self.h)
        self.assertFalse(os.path.exists(self.open))
        self.assertEqual(len([n for n in os.listdir(self.d) if ".closed-" in n]), 1)

    def test_a_new_freeze_has_its_own_line(self):
        frozen.line(ME, act="open", home=self.h)
        frozen.line(ME, act="done", home=self.h)
        record.set_flag(USER, frozen="", home=self.h)
        record.set_flag(USER, frozen=DOC, home=self.h)
        self.assertTrue(frozen.line(ME, act="open", home=self.h)["open"])

    def test_refusals(self):
        self.refused("line-never-opened", frozen.line, ME, act="done", home=self.h)
        self.refused("no-session", frozen.line, USER, act="open", home=self.h)
        self.refused("no-session", frozen.line, kit.actor("sitting", "unknown"), act="open", home=self.h)
        self.swap()
        self.refused("swap-pending", frozen.line, ME, act="open", home=self.h)

    def test_unfrozen(self):
        record.set_flag(USER, frozen="", home=self.h)
        self.refused("not-frozen", frozen.line, ME, act="open", home=self.h)
        self.assertFalse(os.path.exists(self.open))


def tab_list(tabs, **data):
    """A made-up read of the tab list: {tab: (name, rev)}; a rev of None is not said."""
    return {"verdict": "ok", "data": {
        "files": [{"id": t, "content": {"id": "n-" + t, **({} if r is None else {"rev": r})}}
                  for t, (_, r) in tabs.items()],
        "value": {"tabs": {t: {"name": n} for t, (n, _) in tabs.items()}}, **data}}


TABS = {"t1": ("Alpha", 3), "t2": ("Beta", 5), "t3": ("Gamma", 1)}


class Revs(Base):
    def file(self, data, name="read.json"):
        path = os.path.join(os.path.dirname(self.h), name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return path

    def save(self, data):
        return frozen.revs(ME, act="save", file=self.file(data), home=self.h)

    def compare(self, data):
        return frozen.revs(ME, act="compare", file=self.file(data), home=self.h)

    def test_changed_new_gone(self):
        self.assertEqual(self.save(tab_list(TABS)), {"ok": True, "saved": 3})
        got = self.compare(tab_list({"t1": ("Alpha", 4), "t3": ("Gamma", 1), "t4": ("Delta", 1)}))
        self.assertEqual((got["changed"], got["new"], got["gone"]), (1, 1, 1))
        for word in ("Alpha", "Beta", "Delta", "t1", DOC):
            self.assertNotIn(word, json.dumps(got))
        path = os.path.join(self.d, got["names"])
        names = self.js(path)
        self.assertEqual((names["changed"], names["new"], names["gone"]), (["Alpha"], ["Delta"], ["Beta"]))
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_the_same(self):
        self.save(tab_list(TABS))
        got = self.compare(tab_list(TABS))
        self.assertEqual((got["changed"], got["new"], got["gone"]), (0, 0, 0))

    def test_a_manifest(self):
        rows = [{"tab": "Alpha", "node": "n1", "rev": "3", "file": "n1.json"}]
        self.save(rows)
        self.assertEqual(self.compare([{**rows[0], "rev": "4"}])["changed"], 1)
        self.refused("revs-other-form", self.compare, tab_list(TABS))

    def test_a_tab_with_no_revision(self):
        self.refused("revs-missing: 1 of 1", self.save, tab_list({"t1": ("Alpha", None)}))

    def test_not_whole_or_no_list(self):
        self.refused("revs-not-whole", self.save, tab_list(TABS, complete=False))
        for bad in ({}, [], "x", {"data": {"files": [], "value": {}}}, [{"tab": "Alpha"}]):
            self.refused("revs-malformed", self.save, bad)

    def test_a_second_save_sets_the_first_aside(self):
        self.save(tab_list(TABS))
        self.save(tab_list(TABS))
        self.assertEqual(len([n for n in os.listdir(self.d) if n.startswith("revs.json.aside-")]), 1)

    def test_refusals(self):
        self.refused("revs-not-saved", self.compare, tab_list(TABS))
        self.save(tab_list(TABS))
        record.set_flag(USER, frozen="", home=self.h)
        self.refused("not-frozen", self.compare, tab_list(TABS))
        record.set_flag(USER, frozen=DOC, home=self.h)
        self.refused("revs-other-freeze", self.compare, tab_list(TABS))
        self.swap()
        self.refused("swap-pending", self.compare, tab_list(TABS))


# ---------------------------------------------------------------- the reads of helpers

#: One compare as `switch revs compare --helper` prints and writes it, over the made-up store and transcripts of
#: `Reads.compared`: a user tab and an AI tab changed, one gone, one new. The time, the freeze and the home are made
#: fixed. `ops lines late` is tested on it too (test_ops_lines).
COMPARED = """{
 "at": "2026-12-30T12:00:00Z",
 "changed": [
  {"line": "late-b4684502edf8", "name": null, "node": "ai-one", "open": false, "rev": "3", "rev_was": "2",
   "side": "ai"},
  {"line": "late-89155c7129e5", "name": "Beta", "node": "beta", "open": false, "rev": "6", "rev_was": "5",
   "side": "user"}
 ],
 "compares": 1,
 "days": 3,
 "file": "/made-up/home/switch/revs-compare-20261230T120000Z-000000.json",
 "freeze_id": "made-up-freeze",
 "gone": [
  {"line": "late-827c22c590d8", "name": "Old reading", "node": "trad", "open": false, "rev": null, "rev_was": "1",
   "side": "tradition"}
 ],
 "new": [
  {"line": "late-972ebb55097a", "name": null, "node": "n-new", "open": false, "rev": "1", "rev_was": null,
   "side": "unknown"}
 ],
 "ok": true,
 "reread_failed": 0,
 "reread_tabs": []
}"""

T0 = datetime.datetime(2026, 12, 27, 12, 0, 0, tzinfo=datetime.timezone.utc)
SESSION = "sess-now"
TOOL = "mcp__claude_ai_Claude_Docs__read"
#: node: (tab name, revision); the names of the AI's tabs and of the unknown one hold SECRET
SECRET = "Hidden"
BEFORE = {"alpha": ("Alpha", 3), "beta": ("Beta", 5), "trad": ("Old reading", 1), "ai-one": (SECRET + " one", 2)}
AFTER = {"alpha": ("Alpha", 3), "beta": ("Beta", 6), "ai-one": (SECRET + " one", 3), "n-new": (SECRET + " new", 1)}
WORDS = "words-of-a-tab"                                       # stands in every made-up view: never printed by `revs`


class Script:
    """A helper's transcript in the harness's shape, seen live 2026-12-27: `assistant` and `user` lines with a time, and
    `api-request-blob` lines that say the calls again with none."""

    def __init__(self, at, doc=DOC):
        self.at, self.doc, self.rows, self.n, self.side = at, doc, [], 0, []

    def line(self, kind, content, stamp=True):
        row = {"type": kind, "agentId": "a", "sessionId": SESSION, "message": {"role": kind, "content": content}}
        if stamp:
            row["timestamp"] = self.at.strftime("%Y-%m-%dT%H:%M:%S.250Z")
        self.rows.append(row)

    def read(self, ref, found, payload=None, stamp=True, filed=False, took=0, **given):
        self.n += 1
        cid = "toolu_%d" % self.n
        use = {"type": "tool_use", "id": cid, "name": TOOL,
               "input": {"ref": ref, **({"payload": payload} if payload else {}), **given}}
        self.line("assistant", [use], stamp)
        self.rows.append({"type": "api-request-blob", "agentId": "a", "hash": "h", "sessionId": SESSION,
                          "message": {"role": "assistant", "content": [use]}})
        self.at += datetime.timedelta(seconds=took)
        content = [{"type": "text", "text": found if isinstance(found, str) else json.dumps(found) + "\nsupport: r"}]
        if filed:
            self.side.append((cid, content))
            content = cid
        self.line("user", [{"type": "tool_result", "tool_use_id": cid, "content": content}], stamp)
        return self

    def list(self, tabs, doc=None, stamp=True, **more):
        return self.read({"object": "project", "id": doc or self.doc}, {
            "verdict": "allow", "frame": "f", "value": {"name": "Made up", "tabs": {
                "t-" + n: {"name": name, "order": "a0"} for n, (name, _) in tabs.items()}},
            "files": [{"id": "t-" + n, "name": name, "content": {"id": n, "kind": "node"}}
                      for n, (name, _) in tabs.items()], **more}, stamp=stamp)

    def outline(self, node, rev, of=None, box=None, **kw):
        xml = "<doc node='%s'%s outline='true'><paragraph>%s</paragraph></doc>" % (
            of or node, "" if rev is None else " rev='%s'" % rev, WORDS)
        data = {"xml": xml, "complete": kw.pop("complete", True), **({} if rev is None else {"rev": rev})}
        return self.read({"object": "node", "id": node}, {"verdict": "allow", "data": data,
                         **({} if rev is None else {"rev": rev})}, {"projection": "outline"}, engine="prose",
                         container={"kind": "project", "id": box or self.doc}, **kw)

    def errored(self, node, answered=True):
        """A read the harness failed, its words no object; or, not `answered`, one cut off before its answer."""
        self.read({"object": "node", "id": node}, "API Error: 503 upstream", {"projection": "outline"},
                  container={"kind": "project", "id": self.doc})
        if not answered:
            self.rows.pop()
        return self

    def denied(self, node):
        return self.read({"object": "node", "id": node}, {"verdict": "deny", "reason": "intent-shape", "detail": "d"},
                         {"projection": "outline"}, container={"kind": "project", "id": self.doc})

    def view(self, node, rev, body, complete=True, since="0", cursor=None, mark="", **kw):
        xml = "<doc node='%s' rev='%s' sinceRev='%s'%s>%s</doc>" % (node, rev, since, mark, body)
        return self.read({"object": "node", "id": node}, {"verdict": "allow", "rev": rev, "data": {
            "rev": rev, "xml": xml, **({} if complete is None else {"complete": complete})}},
            {"kind": "view", "sinceRev": 0, **({"from": cursor} if cursor else {})}, engine="prose",
            container={"kind": "project", "id": self.doc}, **kw)

    def every(self, tabs, skip=()):
        self.list(tabs)
        for n, (_, rev) in tabs.items():
            if n not in skip:
                self.outline(n, rev)
        return self


class Reads(Base):
    def setUp(self):
        super().setUp()
        kit.seed(self.h)
        self.now = T0
        p = mock.patch.object(frozen, "_now", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        self.conf = os.path.join(os.path.dirname(self.h), "own", ".claude")
        self.sess = os.path.join(self.conf, "projects", "-made-up", SESSION)
        self.scratch = os.path.join(self.conf, "jobs", "j1", "tmp")
        for d in (os.path.join(self.sess, "subagents"), os.path.join(self.sess, "tool-results"), self.scratch):
            os.makedirs(d)
        p = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.conf, "HOME": os.path.dirname(self.conf),
                                          "CLAUDE_CODE_SESSION_ID": SESSION})
        p.start()
        self.addCleanup(p.stop)
        frozen.line(ME, act="open", home=self.h)
        frozen.line(ME, act="done", home=self.h)
        self.tick(minutes=5)

    def tick(self, **kw):
        self.now += datetime.timedelta(**kw)

    def script(self, doc=DOC):
        """A transcript that begins a minute ago."""
        return Script(self.now - datetime.timedelta(minutes=1), doc)

    def put(self, helper, script, kind="principal:fetcher"):
        base = os.path.join(self.sess, "subagents", "agent-" + helper)
        for cid, content in script.side:
            path = os.path.join(self.sess, "tool-results", cid + ".json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(content, fh)
            for r in script.rows:
                for part in r["message"]["content"]:
                    if part.get("content") == cid:
                        part["content"] = ("<persisted-output>\nOutput too large (60KB). Full output saved to: %s\n\n"
                                           "Preview:\n%s\n</persisted-output>" % (path, WORDS))
        with open(base + ".jsonl", "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(r) + "\n" for r in script.rows))
        with open(base + ".meta.json", "w", encoding="utf-8") as fh:
            json.dump({"agentType": kind}, fh)
        return helper

    def go(self, act, *helpers):
        self.addCleanup(os.umask, os.umask(0))                 # so that a mode is the file's own
        return frozen.revs(ME, act=act, helpers=helpers, home=self.h)

    def saved(self, tabs=BEFORE):
        got = self.go("save", self.put("save1", self.script().every(tabs)))
        self.tick(minutes=5)
        return got

    def row(self, line, state="open", body=None):
        kit._attempt(self.h, "import", {"line": line, "body": body}, lambda t: t.put(
            "line", {"owner": "principal", "id": line}, {"state": state, "body": json.dumps(body or {}), "seq": t.seq}))

    def compared(self):
        self.saved()
        self.now = T0 + datetime.timedelta(days=3, minutes=5)
        got = self.go("compare", self.put("cmp1", self.script().every(AFTER)))
        return got

    def tree(self):
        """Every word of every file under `<home>/switch/`."""
        out = []
        for n in sorted(os.listdir(self.d)):
            with open(os.path.join(self.d, n), encoding="utf-8") as fh:
                out.append(fh.read())
        return "".join(out)


def line_of(node, rev):
    return "late-" + hashlib.sha256(("%s:%s" % (node, rev)).encode()).hexdigest()[:12]


class ByReads(Reads):
    def test_a_transcript_saves(self):
        self.assertEqual(self.saved(), {"ok": True, "saved": 4, "reread_failed": 0, "reread_tabs": []})
        got = self.js(os.path.join(self.d, "revs.json"))
        self.assertEqual((got["form"], got["tabs"]), ("reads", {
            "alpha": ["3", "Alpha"], "beta": ["5", "Beta"], "trad": ["1", "Old reading"], "ai-one": ["2", None]}))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.d, "revs.json")).st_mode), 0o600)

    def test_the_constant_is_a_run(self):
        self.tick(minutes=-5)                                  # the save on the hour: `days` is whole
        frozen_line = frozen._done_path(self.d, record.read(self.h))
        with open(frozen_line, "w", encoding="utf-8") as fh:
            json.dump({"at": "2026-12-27T11:00:00Z"}, fh)
        self.saved()
        self.now = T0 + datetime.timedelta(days=3)
        got = self.go("compare", self.put("cmp1", self.script().every(AFTER)))
        self.assertEqual(self.js(got["file"]), got)            # what is written is what is printed
        self.assertEqual(stat.S_IMODE(os.stat(got["file"]).st_mode), 0o600)
        self.assertEqual(os.path.dirname(got["file"]), self.d)
        self.assertEqual(got["freeze_id"], record.read(self.h).freeze_id)
        fixed = {**got, "freeze_id": "made-up-freeze",
                 "file": re.sub(r"-[0-9a-f]{6}\.json$", "-000000.json", got["file"].replace(self.h, "/made-up/home"))}
        self.assertEqual(fixed, json.loads(COMPARED))

    def test_no_name_and_no_text_of_the_ai_side(self):
        said = json.dumps(self.compared()) + self.tree()
        self.assertNotIn(SECRET, said)
        self.assertNotIn(WORDS, said)
        self.assertIn("Beta", said)

    def test_a_missing_tab(self):
        said = self.refused("revs-missing: 1 of 4", self.go, "save",
                            self.put("a1", self.script().every(BEFORE, ["beta"])))
        self.assertNotIn("Beta", said)
        self.assertFalse(os.path.exists(os.path.join(self.d, "revs.json")))
        two = self.script().list(BEFORE).outline("beta", 5)
        self.assertEqual(self.go("save", self.put("a1", self.script().every(BEFORE, ["beta"])), self.put("a2", two)),
                         {"ok": True, "saved": 4, "reread_failed": 0, "reread_tabs": []})             # what one helper left out another read

    def test_nothing_lifted_is_no_look(self):
        s = self.script().list(BEFORE)
        for n in BEFORE:
            s.denied(n)
        self.refused("revs-missing: 4 of 4", self.go, "save", self.put("a1", s))
        self.refused("revs-missing", self.go, "save", self.put("a2", self.script()))
        self.refused("revs-missing", self.go, "save", self.put("a3", self.script().list({})))
        self.refused("revs-missing: 1 of 4", self.go, "save",
                     self.put("a4", self.script().every({**BEFORE, "beta": ("Beta", None)})))

    def test_a_denied_read_and_its_repeat(self):
        s = self.script().list(BEFORE)
        for n in BEFORE:
            s.denied(n)
        for n, (_, rev) in BEFORE.items():
            s.outline(n, rev)
        s.denied("beta")                                       # after a read: that read stands, and it is said
        self.assertEqual(self.go("save", self.put("a1", s)),
                         {"ok": True, "saved": 4, "reread_failed": 1, "reread_tabs": ["beta"]})

    def test_a_later_read_that_gave_nothing_is_said(self):
        """Each way a later read can give no revision: the earlier one stands, the compare is not whole and not counted."""
        self.saved()
        lost = os.path.join(self.sess, "tool-results", "lost.json")
        ways = {"denied": lambda s: s.denied("beta"), "errored": lambda s: s.errored("beta"),
                "never answered": lambda s: s.errored("beta", answered=False),
                "its side file gone": lambda s: s.read(
                    {"object": "node", "id": "beta"}, "<persisted-output>\nOutput too large (60KB). Full output saved to: "
                    "%s\n\nPreview:\nx\n</persisted-output>" % lost, {"projection": "outline"}),
                "no revision": lambda s: s.outline("beta", None), "another's view": lambda s: s.outline("beta", 9, of="trad"),
                "by its tab's id": lambda s: s.denied("t-beta")}
        for way, then in ways.items():
            with self.subTest(way=way):
                s = self.script().every(BEFORE)
                then(s)
                got = self.go("compare", self.put("c1", s))
                self.assertEqual((got["ok"], got["reread_failed"], got["reread_tabs"], got["compares"], got["changed"]),
                                 (False, 1, ["beta"], 0, []))
                self.assertEqual(self.js(got["file"]), got)
                s.outline("beta", 6)                           # read again: whole
                got = self.go("compare", self.put("c1", s))
                self.assertEqual((got["ok"], got["reread_failed"], [r["rev"] for r in got["changed"]]), (True, 0, ["6"]))
                self.assertEqual(got["compares"], 1)
                os.unlink(got["file"])                         # so that each way counts from none
        two = self.go("compare", self.put("c1", self.script().every(BEFORE)),
                      self.put("c2", Script(self.now - datetime.timedelta(seconds=5)).errored("alpha").denied("trad")))
        self.assertEqual((two["reread_failed"], two["reread_tabs"]), (2, ["alpha", "trad"]))    # by another helper too

    def test_an_errored_read_is_no_read(self):
        self.refused("revs-missing: 1 of 4", self.go, "save",
                     self.put("a1", self.script().every(BEFORE, ["beta"]).errored("beta")))

    def test_a_later_tab_list_that_gave_nothing(self):
        for found in ({"verdict": "deny", "reason": "r"}, "API Error: 503 upstream"):
            s = self.script().every(BEFORE)
            s.read({"object": "project", "id": DOC}, found)
            self.refused("revs-not-whole", self.go, "save", self.put("a1", s))

    def test_a_compare_not_whole_by_the_command(self):
        from store import cli
        self.saved()
        for more, code, word in ((True, 4, "REFUSED revs-reread: the latest read of 1 tab(s)"), (False, 0, "")):
            s = self.script().every(BEFORE)
            if more:
                s.denied("beta")
            self.put("c1", s)
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(cli, "actor", return_value=ME), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                self.assertEqual(cli.main(["switch", "revs", "compare", "--helper", "c1"]), code, err.getvalue())
            self.assertEqual(json.loads(out.getvalue())["ok"], not more)
            self.assertTrue(err.getvalue().startswith(word) and bool(err.getvalue()) == more, err.getvalue())

    def test_the_later_read_counts(self):
        self.saved()
        early = Script(self.now - datetime.timedelta(minutes=2)).every({**BEFORE, "beta": ("Beta", 5)})
        late = self.script().list(BEFORE).outline("beta", 7)
        for order in (("e1", "l1"), ("l1", "e1")):
            self.put("e1", early)
            self.put("l1", late)
            got = self.go("compare", *order)
            self.assertEqual([(r["node"], r["rev"]) for r in got["changed"]], [("beta", "7")])

    def test_a_read_by_the_other_address_is_a_read_of_the_notebook(self):
        """Left out as another document's, a later read would hide a late write behind the earlier one."""
        long, short = "f0e1d2c3-aaaa-4bbb-8ccc-0000000000aa", "WkDgykNX5Knm7Hzv1BMgxy"
        record.set_flag(USER, frozen="", home=self.h)
        record.set_flag(USER, frozen=long, home=self.h)
        self.now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        frozen.line(ME, act="open", home=self.h)
        frozen.line(ME, act="done", home=self.h)
        self.tick(minutes=5)
        self.assertEqual(self.go("save", self.put("s1", self.script(short).every(BEFORE)))["saved"], len(BEFORE))
        self.tick(minutes=5)
        self.put("e1", Script(self.now - datetime.timedelta(minutes=2), long).every(BEFORE))
        self.put("l1", self.script("https://example.invalid/artifact/" + short).outline("beta", 7))
        self.assertEqual([(r["node"], r["rev"]) for r in self.go("compare", "e1", "l1")["changed"]], [("beta", "7")])

    def test_a_tab_list_not_whole_or_of_another_document(self):
        self.refused("revs-not-whole", self.go, "save", self.put("a1", self.script().every(BEFORE).list(
            BEFORE, complete=False)))
        self.refused("revs-other-document", self.go, "save", self.put("a2", self.script("doc-made-up-2").every(BEFORE)))
        s = self.script().every(BEFORE, ["beta"]).outline("beta", 5, box="doc-made-up-2")
        self.refused("revs-missing: 1 of 4", self.go, "save", self.put("a3", s))
        s = self.script().every(BEFORE, ["beta"]).outline("beta", 5, of="alpha")
        self.refused("revs-missing: 1 of 4", self.go, "save", self.put("a4", s))

    def test_a_side_file(self):
        s = self.script().every(BEFORE, ["beta"])
        s.outline("beta", 5, filed=True, complete=False)       # a first page is enough
        self.assertEqual(self.go("save", self.put("a1", s))["saved"], 4)
        os.unlink(os.path.join(self.sess, "tool-results", s.side[0][0] + ".json"))
        self.tick(minutes=5)
        s = self.script().every(BEFORE).outline("beta", 9, filed=True)
        self.put("a2", s)
        os.unlink(os.path.join(self.sess, "tool-results", s.side[0][0] + ".json"))
        got = self.go("compare", "a2")                         # the later read's revision is not known
        self.assertEqual((got["ok"], got["reread_tabs"]), (False, ["beta"]))

    def test_old_reads(self):
        self.saved()
        self.put("cmp1", self.script().every(AFTER))
        self.assertEqual(len(self.go("compare", "cmp1")["changed"]), 2)
        self.tick(hours=1)
        self.refused("revs-old", self.go, "compare", "cmp1")
        fresh_list = self.script().list(AFTER)
        self.refused("revs-old", self.go, "compare", "cmp1", self.put("cmp2", fresh_list))
        self.put("cmp3", Script(self.now - datetime.timedelta(minutes=61)).list(AFTER))    # an old list, new outlines
        outlines = self.script()
        for n, (_, rev) in AFTER.items():
            outlines.outline(n, rev)
        self.refused("revs-old", self.go, "compare", "cmp3", self.put("cmp4", outlines))

    def test_a_read_with_no_time(self):
        for s in (self.script().every(BEFORE).outline("beta", 5, stamp=False),
                  self.script().list(BEFORE, stamp=False).every(BEFORE)):
            self.refused("revs-old", self.go, "save", self.put("a1", s))

    def test_a_save_older_than_the_line(self):
        s = Script(T0 - datetime.timedelta(minutes=1)).every(BEFORE)
        self.refused("revs-old", self.go, "save", self.put("a1", s))
        s = Script(T0 - datetime.timedelta(seconds=30)).list(BEFORE)          # called before the end, answered after
        s.outline("alpha", 3, took=60)
        for n in ("beta", "trad", "ai-one"):
            s.outline(n, BEFORE[n][1])
        s.at = T0 + datetime.timedelta(minutes=1)
        self.refused("revs-old", self.go, "save", self.put("a2", s.list(BEFORE)))
        s = Script(T0 + datetime.timedelta(minutes=1)).every(BEFORE)
        self.assertTrue(self.go("save", self.put("a3", s))["ok"])

    def test_no_save_before_the_line_is_done(self):
        os.unlink(frozen._done_path(self.d, record.read(self.h)))
        self.refused("line-not-done", self.go, "save", self.put("a1", self.script().every(BEFORE)))

    def test_a_compare_wants_reads_after_the_save(self):
        self.saved()
        self.refused("revs-old", self.go, "compare", "save1")

    def test_the_baseline_is_written_once(self):
        self.saved()
        path = os.path.join(self.d, "revs.json")
        before = self.js(path)
        self.put("a2", self.script().every(AFTER))
        self.refused("revs-saved", self.go, "save", "a2")
        listed = os.path.join(os.path.dirname(self.h), "read.json")
        with open(listed, "w", encoding="utf-8") as fh:
            json.dump(tab_list(TABS), fh)
        self.refused("revs-saved", frozen.revs, ME, act="save", file=listed, home=self.h)
        for n in (1, 2):
            got = self.go("compare", "a2")
            self.assertEqual((got["compares"], got["days"], len(got["changed"])), (n, 0, 2))
        self.tick(days=15)
        got = self.go("compare", self.put("a3", self.script().every(AFTER)))
        self.assertEqual((got["compares"], got["days"], len(got["changed"])), (3, 15, 2))
        self.assertEqual(self.js(path), before)

    def test_a_new_freeze_keeps_the_old_baseline_aside(self):
        self.compared()
        record.set_flag(USER, frozen="", home=self.h)
        record.set_flag(USER, frozen=DOC, home=self.h)
        self.put("n1", self.script().every(BEFORE))
        self.refused("revs-other-freeze", self.go, "compare", "n1")
        frozen.line(ME, act="open", home=self.h)
        frozen.line(ME, act="done", home=self.h)
        self.tick(minutes=5)
        self.assertTrue(self.go("save", self.put("n1", self.script().every(BEFORE)))["ok"])
        self.assertEqual(len([n for n in os.listdir(self.d) if n.startswith("revs.json.aside-")]), 1)
        self.tick(minutes=5)
        self.assertEqual(self.go("compare", self.put("n2", self.script().every(BEFORE)))["compares"], 1)

    def test_a_manifest_against_outlines(self):
        path = os.path.join(os.path.dirname(self.h), "m.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump([{"tab": "Alpha", "node": "alpha", "rev": "3"}], fh)
        frozen.revs(ME, act="save", file=path, home=self.h)
        self.tick(minutes=5)
        self.refused("revs-other-form", self.go, "compare", self.put("a1", self.script().every(BEFORE)))

    def test_open_in_any_state(self):
        for state in ("open", "closed"):
            node, rev = {"open": ("beta", 6), "closed": ("n-new", 1)}[state]
            self.row(line_of(node, rev), state)
        got = self.compared()
        self.assertEqual({r["node"]: r["open"] for k in ("changed", "gone", "new") for r in got[k]},
                         {"beta": True, "n-new": True, "ai-one": False, "trad": False})

    def test_an_alias_has_its_nodes_side(self):
        kit._attempt(self.h, "import", {"alias": 1}, lambda t: t.put(
            "alias", {"owner": "principal", "old": "n-new"}, {"new": "gamma", "seq": t.seq}))
        self.assertEqual([(r["side"], r["name"]) for r in self.compared()["new"]], [("user", SECRET + " new")])

    def test_no_transcript(self):
        self.refused("revs-no-transcript", self.go, "save", "nobody")
        self.refused("revs-no-transcript", self.go, "save", "../x")
        self.put("i1", self.script().every(BEFORE), kind="principal:import-fetcher")
        self.refused("revs-no-transcript", self.go, "save", "i1")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "another"}):
            self.refused("revs-no-transcript", self.go, "save", self.put("a1", self.script().every(BEFORE)))

    def test_refusals(self):
        self.put("a1", self.script().every(BEFORE))
        self.refused("revs-not-saved", self.go, "compare", "a1")
        for kw in ({}, {"file": "x", "helpers": ("a1",)}):
            with self.assertRaises(Usage):
                frozen.revs(ME, act="save", home=self.h, **kw)
        self.swap()
        self.refused("swap-pending", self.go, "save", "a1")


LETTER = "é — a \"made-up\" line of a tab"
BODY = "\n".join("<paragraph id='p%d'>%s %d</paragraph>" % (i, LETTER, i) for i in range(1500))


class Late(Reads):
    def setUp(self):
        super().setUp()
        self.cmp = self.compared()
        for r in self.cmp["changed"] + self.cmp["new"]:
            self.row(r["line"], "closed" if r["node"] == "n-new" else "open")
        self.out = os.path.join(self.scratch, "late.txt")

    def late(self, helper, node, who=ME, **kw):
        self.addCleanup(os.umask, os.umask(0))
        return frozen.late(who, helper, node, home=self.h, **kw)

    def test_to_a_file(self):
        self.put("f1", self.script().denied("beta").view("beta", 6, BODY))
        got = self.late("f1", "beta", out=self.out)
        with open(self.out, encoding="utf-8", newline="") as fh:
            text = fh.read()
        self.assertEqual(text, "<doc node='beta' rev='6' sinceRev='0'>%s</doc>" % BODY)
        self.assertEqual(got, {"ok": True, "node": "beta", "out": os.path.realpath(self.out), "rev": "6",
                               "bytes": len(text.encode())})
        self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), 0o600)
        with self.assertRaises(Refused):                       # never an old one
            self.late("f1", "beta", out=self.out)
        with self.assertRaises(Refused):                       # nor outside the scratch
            self.late("f1", "beta", out=os.path.join(os.path.dirname(self.h), "x.txt"))

    def pages(self, node, who):
        out, k = [], 1
        while k:
            got = self.late("f1", node, who, start=k)
            self.assertLessEqual(len(json.dumps(got["text"])), 25_002)
            out.append(got["text"])
            k = got.get("next")
        return out

    def test_the_reviewer_reads_the_ai_side_by_pages(self):
        self.put("f1", self.script().view("ai-one", 3, BODY))
        got = self.pages("ai-one", kit.actor("reviewer", SESSION))
        self.assertGreater(len(got), 3)
        self.assertEqual("".join(got), "<doc node='ai-one' rev='3' sinceRev='0'>%s</doc>" % BODY)
        self.assertTrue(all(p.endswith("\n") for p in got[:-1]))
        self.refused("late-no-page", self.late, "f1", "ai-one", kit.actor("reviewer"), start=len(got) + 1)

    def test_a_line_longer_than_a_page(self):
        for body in (BODY.replace("\n", ""), "<paragraph>%s</paragraph>" % ("é" * 30_000)):
            self.put("f1", self.script().view("beta", 6, body))
            self.assertEqual("".join(self.pages("beta", ME)), "<doc node='beta' rev='6' sinceRev='0'>%s</doc>" % body)

    def test_the_ai_side_is_not_the_sittings(self):
        self.put("f1", self.script().view("ai-one", 3, WORDS).view("n-new", 1, WORDS))
        for node in ("ai-one", "n-new"):
            for kw in ({}, {"out": self.out}):
                self.assertNotIn(WORDS, self.refused("late-ai", self.late, "f1", node, **kw))
            self.refused("late-ai", self.late, "f1", node, USER, out=self.out)
            self.assertIn(WORDS, self.late("f1", node, kit.actor("reviewer"))["text"])
        self.assertEqual(os.listdir(self.scratch), [])

    def test_a_reviewer_names_no_file(self):
        self.put("f1", self.script().view("beta", 6, WORDS))
        with self.assertRaises(Usage):
            self.late("f1", "beta", kit.actor("reviewer"), out=self.out)
        self.assertEqual(os.listdir(self.scratch), [])

    def test_no_line_row(self):
        with mock.patch.object(frozen, "_Transcript", side_effect=AssertionError("opened")):
            self.refused("late-no-line", self.late, "f1", "alpha")
            self.refused("late-no-line", self.late, "f1", "trad")
        self.put("f1", self.script().view("beta", 8, WORDS))   # moved on since its line
        self.refused("late-no-line", self.late, "f1", "beta", out=self.out)
        self.assertEqual(os.listdir(self.scratch), [])

    def test_a_line_that_names_the_node_with_no_compare_kept(self):
        self.put("f1", self.script().view("gamma", 4, WORDS))
        self.refused("late-no-line", self.late, "f1", "gamma")
        self.row(line_of("gamma", 4), body={"node": "gamma"})
        self.assertEqual(self.late("f1", "gamma")["rev"], "4")

    def test_not_whole(self):
        for s in (self.script().outline("beta", 6),
                  self.script().view("beta", 6, WORDS, complete=False),
                  self.script().view("beta", 6, WORDS, complete=None),
                  self.script().view("beta", 6, WORDS, since="4"),
                  self.script().view("beta", 6, WORDS, mark=" outline='true'"),
                  self.script().view("alpha", 3, WORDS)):
            self.put("f1", s)
            self.assertNotIn(WORDS, self.refused("late-not-whole", self.late, "f1", "beta", out=self.out))
        self.assertEqual(os.listdir(self.scratch), [])

    def test_two_pieces_and_a_side_file(self):
        s = self.script().view("beta", 6, "<paragraph id='a'>one</paragraph>", complete=False)
        self.put("f1", s.view("beta", 6, "<paragraph id='b'>two</paragraph>", cursor="k"))
        self.assertIn("one</paragraph><paragraph id='b'>two", self.late("f1", "beta")["text"])
        self.put("f1", self.script().view("beta", 6, BODY, filed=True))
        self.assertGreater(self.late("f1", "beta", out=self.out)["bytes"], 50_000)

    def test_by_the_command(self):
        from store import cli
        form = dict(file=None, node=None, out=None, start=None)
        self.put("f1", self.script().view("beta", 6, WORDS))
        got = cli.revs(ME, SimpleNamespace(what="late", helper=["f1"], **{**form, "node": "beta", "out": self.out}))
        self.assertEqual((got["rev"], os.path.exists(self.out)), ("6", True))
        self.put("a1", self.script().every(AFTER))
        got = cli.revs(ME, SimpleNamespace(what="compare", helper=["a1"], **form))
        self.assertEqual((got["compares"], got["changed"][1]["open"]), (2, True))

    def test_old_and_absent(self):
        self.refused("revs-no-transcript", self.late, "nobody", "beta")
        self.put("f1", self.script().view("beta", 6, WORDS))
        self.put("f2", self.script().view("beta", 6, WORDS, stamp=False))
        self.refused("revs-old", self.late, "f2", "beta")
        self.tick(hours=1)
        self.refused("revs-old", self.late, "f1", "beta", out=self.out)
        record.set_flag(USER, frozen="", home=self.h)
        self.refused("not-frozen", self.late, "f1", "beta")


if __name__ == "__main__":
    unittest.main()
