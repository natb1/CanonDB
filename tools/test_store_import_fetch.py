"""Tests of the import fetch (build7 AIFETCH-DESIGN): the `copy` jobs, the import fetcher's reads lifted by
`principal first-import --jobs` alone, the sides mapped from the key, the plan, the removal, the gates. Made-up data
only; temporary homes only; no model, no MCP tool.

Run: cd tools && python3 -m unittest test_store_import_fetch"""
import datetime
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
HOOKS = os.path.join(ROOT, "hooks")

from hypo import board as hboard, views as hviews  # noqa: E402
from store import core, first_import, journal  # noqa: E402
from store.roles import Refused  # noqa: E402
from test_store_first_import import freeze  # noqa: E402
from test_board import META, T1, content, job, run as run_tool  # noqa: E402

TOOL = "mcp__claude_ai_Claude_Docs__read"
DOC = "doc0123456789abcdef0"
ART = "https://x.invalid/artifact/" + DOC
SESSION = "0a1b2c3d-4e5f-6071-8293-a4b5c6d7e8f9"
MARK = "zqmarkqz"
#: the made-up notebook: two tabs of the user's, the AI's root and a tab under it
TABS = {"t1": {"name": "root-q", "order": "a"}, "t2": {"name": "child-q", "order": "b", "subtabOf": "t1"},
        "t3": {"name": "ai-root", "order": "c"}, "t4": {"name": "ai-q", "order": "d", "subtabOf": "t3"}}
AI = [{"tab": "t3", "node": "n3"}, {"tab": "t4", "node": "n4"}]


def stamp(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def xml(node, name, line=True):
    q = ("<paragraph id='.3'><text id='.4'>question: open · definitional · answerer: principal · pressure 0 · "
         "backlog 0 · load 0</text></paragraph>") if line else ""
    return ("<doc node='%s' rev='3' sinceRev='0'><paragraph id='.1' heading='1'><text id='.2'>%s</text></paragraph>"
            "%s<paragraph id='.5'><text id='.6'><italic>What is %s?</italic></text></paragraph></doc>"
            % (node, name, q, name))


def doclist(tabs):
    return {"files": [{"id": t, "content": {"id": "n" + t[1:]}} for t in tabs], "value": {"tabs": tabs},
            "frame": {"artifactUrl": ART}}


def tool_call(cid, ref, payload):
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": cid, "name": TOOL, "input": {"ref": ref, "payload": payload}}]}})


def tool_result(cid, obj):
    return json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": cid, "content": [{"type": "text", "text": json.dumps(obj)}]}]}})


def said(text):
    return json.dumps({"type": "assistant", "message": {"role": "assistant",
                                                        "content": [{"type": "text", "text": text}]}})


def handed(message, *before):
    """A helper's report by the harness's tool (Claude Code 2.1.357), after any text of the same message."""
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "text", "text": t} for t in before] + [
        {"type": "tool_use", "id": "hb", "name": "SubagentHandback", "input": {"message": message}}]}})


class ReplyShape(unittest.TestCase):
    """What a fetcher handed back, read from its transcript."""
    GOOD = "tab list complete\nn1 3 complete\nn2 - saved\nstatus: ok"
    BAD = "I have read them all."

    def shape(self, *lines):
        return first_import.reply_shape(list(lines))

    def test_the_hand_back_is_the_reply(self):
        self.assertTrue(self.shape(handed(self.GOOD)))                              # no final text at all
        self.assertTrue(self.shape(said(self.BAD), handed(self.GOOD)))              # narration, then the hand-back
        self.assertTrue(self.shape(handed(self.GOOD, self.BAD)))                    # both in one message
        self.assertFalse(self.shape(said(self.GOOD), handed(self.BAD)))             # the text is never read instead
        self.assertTrue(self.shape(handed(self.BAD), handed(self.GOOD)))            # the last of two
        self.assertFalse(self.shape(handed(self.GOOD), handed(self.BAD)))

    def test_words_after_the_hand_back_are_no_reply(self):
        """A run can go on past the call; which of the two reached the caller is not known, so neither is taken."""
        def plain(text):                                                            # a content that is a str
            return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": text}})
        for after in (said, plain):
            with self.subTest(after=after.__name__):
                self.assertFalse(self.shape(handed(self.GOOD), after(self.BAD)))
                self.assertFalse(self.shape(handed(self.BAD), after(self.GOOD)))
                self.assertFalse(self.shape(handed(self.GOOD), after(self.GOOD)))
                self.assertTrue(self.shape(handed(self.GOOD), after(self.BAD), handed(self.GOOD)))
                self.assertTrue(self.shape(handed(self.GOOD), after(" \n")))         # blank: no words
        one = json.loads(handed(self.GOOD))                                         # after it in the same message
        one["message"]["content"].append({"type": "text", "text": self.BAD})
        self.assertFalse(self.shape(json.dumps(one)))

    def test_a_hand_back_whose_message_is_no_str_is_no_reply(self):
        for message in (None, 7, [self.GOOD], {"text": self.GOOD}):
            with self.subTest(message=type(message).__name__):
                self.assertFalse(self.shape(said(self.GOOD), handed(message)))
        self.assertFalse(self.shape(handed(self.GOOD), handed(None)))

    def test_only_an_assistant_s_call_of_that_tool_is_a_hand_back(self):
        self.assertTrue(self.shape(said(self.GOOD), handed(self.BAD).replace("SubagentHandback", "Other")))
        self.assertTrue(self.shape(said(self.GOOD), handed(self.BAD).replace('"role": "assistant"', '"role": "user"')))
        self.assertTrue(self.shape(said(self.GOOD), handed(self.BAD).replace('"tool_use"', '"other"')))

    def test_without_a_hand_back_the_last_text_is_the_reply(self):
        self.assertTrue(self.shape(said(self.BAD), said(self.GOOD)))
        self.assertFalse(self.shape(said(self.GOOD), said(self.BAD)))
        self.assertFalse(self.shape())

    def test_spaces_or_tabs_between_the_fields_and_nothing_else(self):
        def row(r):
            return self.shape(said("tab list\tcomplete\n%s\nstatus: ok" % r))
        for r in ("n1 3 complete", "n1\t3\tcomplete", "n1  3 \t saved", "\tn1 -\tsaved ", "n1\tnone\tincomplete: cut"):
            self.assertTrue(row(r), r)
        for r in ("n1,3,complete", "n1\u00a03\u00a0complete", "n1\t3complete", "n1\tcomplete", "n1\t3\tdone",
                  "n1\t3\tcomplete\tyes", "a word n1\t3\tcomplete"):
            self.assertFalse(row(r), r)
        self.assertFalse(self.shape(said("tab list complete\nn1 3 complete\nstatus:\tok")))

    def fault(self, text):
        return first_import.reply_fault([handed(text)])

    def test_the_first_line_is_the_word_with_or_without_tab_list(self):
        """build14: many real fetchers wrote the bare word; free words after `tab list` are not the form."""
        for first in ("saved", "complete", "incomplete: cut", "tab list saved", "tab list complete",
                      "tab list: saved", "tab list:\t complete", "tab list\tsaved", "tab list incomplete cut"):
            with self.subTest(first=first):
                self.assertIsNone(self.fault(first + "\nn1 3 complete\nstatus: ok"))
        for first in ("tab list of my shelf", "tab list", "tab list:", "tab list:saved", "tab listsaved",
                      "tab list saved shelf", "tab list complete shelf", "tab list of my shelf saved", "saved shelf",
                      "complete shelf", "the list saved", "```",
                      "Saved", "incompletely", "n1 3 complete", "All read."):
            with self.subTest(first=first):
                self.assertEqual(self.fault(first + "\nn1 3 complete\nstatus: ok"), ("first-line", None))

    def test_a_broken_reply_names_the_first_rule_it_breaks(self):
        good = "tab list saved\nn1 3 complete\n"
        for text, want in ((good + "status: ok", None),
                           ("", ("no-reply", None)), (" \n\n", ("no-reply", None)),
                           (self.BAD, ("first-line", None)), ("status: ok", ("first-line", None)),
                           (self.BAD + "\nn1 three\nstatus: failed", ("first-line", None)),
                           ("saved", ("last-line", None)), (good, ("last-line", None)),
                           (good + "status: failed", ("last-line", None)),
                           (good + "status: ok.", ("last-line", None)),
                           (good + "status: ok\n" + self.BAD, ("last-line", None)),
                           (good + "n2 three\nstatus: failed", ("last-line", None)),
                           (good + "n2 three complete\nstatus: ok", ("rows", 1)),
                           (good + "n2 three\nn4 1 saved\nn3 1 read\nstatus: ok", ("rows", 2))):
            with self.subTest(text=text):
                self.assertEqual(self.fault(text), want)
        for lines in ([], [handed(self.GOOD), said(self.BAD)], [said(self.GOOD), handed(None)]):
            with self.subTest(lines=len(lines)):                # nothing handed back, or not known what was
                self.assertEqual(first_import.reply_fault(lines), ("no-reply", None))


class Fetch(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="principal-if-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        from store import s1page                                  # build9: the fetch's own tests; the page part's
        self.real_probe, real_gather = first_import.page_probe, first_import.page_gather       # seams stubbed
        self.addCleanup(setattr, first_import, "page_probe", self.real_probe)
        self.addCleanup(setattr, first_import, "page_gather", real_gather)
        first_import.page_probe = lambda *a, **k: {"ordo": 0, "lines": 0}
        first_import.page_gather = lambda *a, **k: s1page.PageSet()
        self.home = os.path.join(self.tmp, "home")
        self.ph = os.path.join(self.tmp, "ph")
        core.init(home=self.ph, mode="chat")
        self.fid = freeze(self.ph, ART)
        self.project = os.path.join(self.tmp, "project")
        self.nb(AI)
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.state, mode=0o700)
        cfg = os.path.join(self.home, ".claude", "principal", "state.json")
        os.makedirs(os.path.dirname(cfg))
        with open(cfg, "w") as fh:
            json.dump({"projects": {"notebook:%s#" % ART: self.state}, "sittings": {}}, fh)
        os.chmod(cfg, 0o600)
        base = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, base, True)
        self.coord = os.path.join(base, SESSION, "scratchpad", "coordinator")
        self.plan_dir = os.path.join(self.coord, "import-plan")
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_CONFIG_DIR", "PRINCIPAL_CALL", "CLAUDE_PLUGIN_ROOT", "PRINCIPAL_FAULT")}
        self.env.update(HOME=self.home, CLAUDE_CODE_SESSION_ID=SESSION, PRINCIPAL_HOME=self.ph,
                        CLAUDE_PROJECT_DIR=self.project)
        self.subagents = os.path.join(self.home, ".claude", "projects", "-p", SESSION, "subagents")
        os.makedirs(self.subagents)
        # build10 R4: the launch gate records the session whose import fetchers it admits (TLaunchGate tests it)
        os.makedirs(first_import.fetch_sessions_dir(self.ph))
        open(os.path.join(first_import.fetch_sessions_dir(self.ph), SESSION), "w").close()
        self.tabs = json.loads(json.dumps(TABS))
        self.n = 0

    # -- the project and the permit
    def nb(self, ai_root):
        os.makedirs(os.path.join(self.project, ".principal"), exist_ok=True)
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": ART, "ai_root": ai_root}, fh)

    def permit(self, age=0):
        d = first_import.permits_dir(self.ph)
        os.makedirs(d, exist_ok=True)
        self.n += 1
        at = time.time() - age
        with open(os.path.join(d, "%s.%d.json" % (SESSION, self.n)), "w") as fh:
            json.dump({"session": SESSION, "at": at, "agent_type": "principal:interviewer",
                       "command": "principal first-import"}, fh)

    # -- the plan, the board, the fetchers
    def opening_list(self, tabs=None):
        d = os.path.join(self.coord, "lists", "s1-b1-r1-fetch")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "doc-%s.json" % DOC)
        with open(p, "w") as fh:
            json.dump(doclist(tabs or self.tabs), fh)
        return p

    def plan(self, tabs=None, out=None):
        self.permit()
        return first_import.plan(self.opening_list(tabs), out or self.plan_dir, "s1", env=self.env, home=self.ph,
                                 cwd=self.project)

    def nodes(self, n):
        with open(os.path.join(self.plan_dir, "%d.nodes" % n)) as fh:
            return [x.strip() for x in fh if x.strip()]

    def jobs_given(self):
        with open(os.path.join(self.plan_dir, "jobs.json")) as fh:
            return json.load(fh)

    def transcript(self, helper, nodes, tabs=None, kind="principal:import-fetcher", doc=DOC, reply=None,
                   names=None, nolines=(), hand_back=False, sep=None):
        tabs = tabs or self.tabs
        names = names or {"n" + t[1:]: m["name"] for t, m in tabs.items()}
        lines = [tool_call("c0", {"object": "project", "id": doc}, {"kind": "file"}),
                 tool_result("c0", {"verdict": "allow", "data": doclist(tabs)})]
        for i, node in enumerate(nodes, 1):
            v = {"verdict": "allow", "rev": 3, "data": {"rev": 3, "xml": xml(node, names[node],
                                                                             node not in nolines),
                                                         "complete": True}}
            lines += [tool_call("c%d" % i, {"object": "node", "id": node}, {"kind": "view", "sinceRev": 0}),
                      tool_result("c%d" % i, v)]
        if hand_back:                       # as seen live: narration, then the report by the harness's tool
            lines += [said("All read."),
                      handed("tab list complete\n" + "".join("%s 3 complete\n" % n for n in nodes) + "status: ok")]
        else:
            lines.append(said(reply if reply is not None else
                              "tab list complete\n" + "".join("%s 3 complete\n" % n for n in nodes) + "status: ok"))
        if sep:                             # in a tab's words, raw, as the harness writes such a character
            lines = [x.replace("What is ", "What%sis " % sep) for x in lines]
        path = os.path.join(self.subagents, "agent-%s.jsonl" % helper)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        with open(path[:-len(".jsonl")] + ".meta.json", "w") as fh:
            json.dump({"agentType": kind}, fh)
        return path

    def board(self, jobs, done_at=None, extra=()):
        t = stamp(time.time() - 60 if done_at is None else done_at)
        made = stamp(time.time() - 120)
        out = {}
        for j in jobs:
            out[j["id"]] = dict(j, state="done", attempts=0, created=made, updated=t, waits_on=[],
                                result=j.get("result") or {})
        for j in extra:
            out[j["id"]] = j
        meta = dict(META, notebook=ART)
        with open(os.path.join(self.state, hboard.FILE), "w") as fh:
            json.dump(content(list(out.values()), meta), fh)
        got = hboard.load(os.path.join(self.state, hboard.FILE))
        self.assertEqual(got.problems, [])

    def fetched(self, **kw):
        """The plan, each job fetched by its own import fetcher, the board holding them done."""
        self.plan()
        jobs = self.jobs_given()
        for n, j in enumerate(jobs, 1):
            self.transcript("h%d" % n, self.nodes(n), **kw)
            j["result"] = {"helper": "h%d" % n, "status": "ok", "tabs": len(self.nodes(n))}
        self.board(jobs)
        return [j["id"] for j in jobs]

    def run_fi(self, jobs):
        self.permit()
        return first_import.first_import(jobs, env=self.env, home=self.ph, cwd=self.project)

    def refused(self, jobs, word):
        with self.assertRaises(Refused) as cm:
            self.run_fi(jobs)
        self.assertIn(word, str(cm.exception))
        self.assertEqual(self.count("SELECT count(*) FROM node"), 0)
        self.assertNotIn(MARK, str(cm.exception))
        self.left()
        return cm.exception

    def count(self, sql):
        c = core.open_store(self.ph, "ro")
        try:
            return c.execute(sql).fetchone()[0]
        finally:
            c.close()

    def left(self):
        """§2, F2: no fetch directory, no import fetcher's transcript, no file under the home with a graph in it."""
        d = os.path.join(first_import.s1_dir(self.ph), first_import.FETCH)
        self.assertEqual(os.listdir(d) if os.path.isdir(d) else [], [])
        self.assertEqual(hviews.import_fetchers(self.env, [SESSION]), [])
        for n in os.listdir(self.subagents):                    # what is left is no import fetcher's
            if n.endswith(".jsonl"):
                self.assertFalse(hviews.import_fetch(os.path.join(self.subagents, n)))
        for dp, _, fs in os.walk(self.ph):
            for f in fs:
                with open(os.path.join(dp, f), "rb") as fh:
                    self.assertNotIn(b'"questions"', fh.read(), os.path.join(dp, f))


class TCopy(Fetch):
    def test_build10_a_transcript_of_a_session_not_recorded_is_not_lifted(self):
        """build10 R4: gather lifts only from a session the launch gate recorded; fails with the check reverted."""
        jobs = self.fetched()
        os.unlink(os.path.join(first_import.fetch_sessions_dir(self.ph), SESSION))
        e = self.refused(jobs, "not-import-fetch")
        self.assertEqual(e.detail, "the transcript's session is not recorded")

    def other_fetcher(self, session):
        """An import fetcher's transcript of ``session``, recorded by the launch gate as another launch of this store."""
        sub = os.path.join(self.home, ".claude", "projects", "-p", session, "subagents")
        os.makedirs(sub, exist_ok=True)
        path = os.path.join(sub, "agent-o1.jsonl")
        with open(path, "w") as fh:
            fh.write("{}\n")
        with open(path[:-len(".jsonl")] + ".meta.json", "w") as fh:
            json.dump({"agentType": "principal:import-fetcher"}, fh)
        open(os.path.join(first_import.fetch_sessions_dir(self.ph), session), "w").close()
        return path

    def outside_env(self):
        """The process environment with no PRINCIPAL_HOME: what the store reads comes from ``home`` alone."""
        return mock.patch.dict(os.environ, {k: v for k, v in self.env.items() if k != "PRINCIPAL_HOME"}, clear=True)

    def test_build10_every_exit_removes_the_recorded_sessions_fetchers(self):
        """build10 R4 (verify): a refused run removes the fetchers of every session this store recorded, read from
        the store it was handed (`remove_fetchers(env, home)` in first_import's finally), not only its own."""
        jobs = self.fetched()
        other = self.other_fetcher("rec-9")
        os.unlink(os.path.join(first_import.fetch_sessions_dir(self.ph), SESSION))
        with self.outside_env():
            self.refused(jobs, "not-import-fetch")
        self.assertFalse(os.path.exists(other))
        open(os.path.join(first_import.fetch_sessions_dir(self.ph), SESSION), "w").close()
        jobs = self.fetched()
        with self.outside_env():
            self.assertTrue(self.run_fi(jobs)["compare"]["ok"])
        other = self.other_fetcher("rec-7")                      # "not the first", after the lock: the finally alone
        with self.outside_env(), self.assertRaises(Refused) as cm:
            self.run_fi(jobs)
        self.assertIn("not the first", str(cm.exception))
        self.assertFalse(os.path.exists(other))

    def test_build10_clean_removes_recorded_fetchers_and_drops_emptied_records(self):
        """build10 R4 (verify): `--clean` removes a recorded session's fetcher through the store it was handed and
        drops the records of the sessions with nothing left."""
        other = self.other_fetcher("rec-9")
        open(os.path.join(first_import.fetch_sessions_dir(self.ph), "rec-8"), "w").close()
        self.permit()
        with self.outside_env():
            got = first_import.clean(self.env, self.ph)
        self.assertTrue(got["ok"], got)
        self.assertFalse(os.path.exists(other))
        self.assertEqual(first_import.recorded_sessions(self.ph), set())

    def test_build10_drop_keeps_a_record_with_a_fetcher_left(self):
        """build10 R4 (verify): only the records of sessions no fetcher's transcript is left of are dropped."""
        self.other_fetcher("rec-1")
        open(os.path.join(first_import.fetch_sessions_dir(self.ph), "rec-2"), "w").close()
        first_import._drop_emptied_sessions(self.ph, self.env)
        self.assertEqual(first_import.recorded_sessions(self.ph), {"rec-1"})

    def test_fetchers_that_hand_back_by_the_harness_s_tool_import(self):
        jobs = self.fetched(hand_back=True)
        self.assertTrue(self.run_fi(jobs)["compare"]["ok"])

    def test_a_read_whose_line_holds_a_raw_line_separator_imports(self):
        """The harness writes U+2028 raw into a transcript: it is cut at its newlines and nowhere else."""
        jobs = self.fetched(sep="\u2028", hand_back=True)
        with open(os.path.join(self.subagents, "agent-h1.jsonl"), encoding="utf-8") as fh:
            self.assertIn("What\u2028is ", fh.read())
        self.assertTrue(self.run_fi(jobs)["compare"]["ok"])

    def test_a_hand_back_whose_line_holds_a_raw_line_separator_is_judged(self):
        jobs = self.fetched()                                   # the last text is the reply's shape
        with open(os.path.join(self.subagents, "agent-h1.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(handed("All@read.").replace("@", "\u2028") + "\n")
        self.refused(jobs, "reply-shape (first-line)")

    def replied(self, reply):
        """The plan's jobs, each fetcher's reply `reply(its nodes)`, the board holding them done."""
        self.plan()
        jobs = self.jobs_given()
        for n, j in enumerate(jobs, 1):
            self.transcript("h%d" % n, self.nodes(n), reply=reply(self.nodes(n)))
            j["result"] = {"helper": "h%d" % n, "status": "ok", "tabs": len(self.nodes(n))}
        self.board(jobs)
        return [j["id"] for j in jobs]

    def test_fetchers_whose_first_line_is_the_bare_word_import(self):
        jobs = self.replied(lambda nodes: "complete\n%sstatus: ok" % "".join("%s 3 complete\n" % x for x in nodes))
        self.assertTrue(self.run_fi(jobs)["compare"]["ok"])

    def test_the_command_s_refusal_names_the_rule_and_no_word_of_the_reply(self):
        """build14: through cli.main in its own process, as bin/principal runs it."""
        for reply, word in (("tab list of @\nn1 3 complete\nstatus: ok", "reply-shape (first-line)"),
                            ("tab list saved\nn1 3 complete\nstatus: ok @", "reply-shape (last-line)"),
                            ("saved\nn1 @\n@\nstatus: ok", "reply-shape (rows): 2")):
            with self.subTest(word=word):
                jobs = self.replied(lambda nodes: reply.replace("@", MARK))
                self.permit()
                r = subprocess.run([sys.executable, "-c", CLI_CHILD, HERE, "first-import", "--confirmed-in-chat",
                                    socket.gethostname(), "--jobs"] + jobs, env=self.env, cwd=self.project,
                                   stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 4, r.stderr[-600:])
                self.assertTrue(r.stderr.startswith("REFUSED"), r.stderr[-600:])
                self.assertIn(" %s; nothing imported" % word, r.stderr)
                self.assertNotIn(MARK, r.stdout + r.stderr)
                self.assertNotIn(MARK, json.dumps(first_import.read_report(self.ph)))
                self.left()

    def test_end_to_end_both_sides(self):
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "offered")
        got = self.plan()
        self.assertEqual((got["jobs"], got["tabs"]), (2, 4))                          # side-pure: user, ai
        self.assertEqual((self.nodes(1), self.nodes(2)), (["n1", "n2"], ["n3", "n4"]))
        jobs = self.fetched()
        out = self.run_fi(jobs)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["sides"], {"user": 2, "tradition": 0, "ai": "ok"})
        self.assertEqual(out["tables"]["node"], 2)                                    # N3
        self.assertEqual(self.count("SELECT count(*) FROM node WHERE side='ai'"), 2)
        self.assertNotIn("n3", json.dumps(out))
        self.assertFalse(os.path.exists(self.plan_dir))                               # F6: by name, then rmdir
        self.left()
        rep = first_import.read_report(self.ph)
        self.assertEqual([s["tool"] for s in rep["steps"]], ["page.py", "read.py"])  # F3: captured
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "checked-ok")

    def test_bare_entries_land_on_side_ai(self):
        self.nb(["n3", "n4"])
        jobs = self.fetched()
        self.assertTrue(self.run_fi(jobs)["ok"])
        self.assertEqual(self.count("SELECT count(*) FROM node WHERE side='ai'"), 2)

    def test_the_key_is_read_once(self):
        """F1: a key rewritten after the run read it does not change the run's sides."""
        jobs = self.fetched()
        real = first_import.read_notebook
        def read_then_rewrite(env=None, cwd=None):
            got = real(env, cwd)
            self.nb([])
            return got
        with mock.patch.object(first_import, "read_notebook", read_then_rewrite):
            self.assertTrue(self.run_fi(jobs)["ok"])
        self.assertEqual(self.count("SELECT count(*) FROM node WHERE side='ai'"), 2)

    def test_unmapped_nested_tab_or_node_mismatch_refused(self):
        for ai in ([{"tab": "t3", "node": "n3"}], [{"tab": "t3", "node": "n9"}, {"tab": "t4"}],
                   [{"tab": "t9"}], ["n9"], [{"tab": "t3"}, {"tab": "t1"}]):
            with self.subTest(ai=ai):
                self.nb(ai)
                with self.assertRaises(Refused) as cm:
                    self.plan()
                self.assertIn("ai-side", str(cm.exception))

    def test_side_mapping_at_the_import_too(self):
        jobs = self.fetched()
        self.nb([{"tab": "t3", "node": "n3"}])                                        # t4 under t3, unlisted
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "offered")
        self.refused(jobs, "ai-side")
        self.assertEqual(first_import.read_report(self.ph)["fault"]["class"], "ai-side")   # refused by B3.5

    def test_a_key_the_gates_cannot_read_refuses_before_the_lift_and_removes_the_transcripts(self):
        """A tab-only entry is no shape of the key the gates read (kinds.py `_ai_entries`): the state reads
        not-covered, the import is refused before anything is lifted, and the fetchers' transcripts still go."""
        jobs = self.fetched()
        self.nb([{"tab": "t3"}])
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "not-covered")
        self.refused(jobs, "not offered")

    def test_a_bare_entry_is_a_node_id_never_a_tab_id(self):
        """As the gates read the key (kinds.py `_ai_entries`): a bare tab id names no node of the list."""
        for ai in (["t3", "t4"], ["t3", "n4"]):
            with self.subTest(ai=ai):
                self.nb(ai)
                with self.assertRaises(Refused) as cm:
                    self.plan()
                self.assertIn("ai-side", str(cm.exception))

    def test_list_changed_between_jobs(self):
        self.plan()
        jobs = self.jobs_given()
        moved = json.loads(json.dumps(self.tabs))
        moved["t2"]["subtabOf"] = "t3"                                                 # re-parented, same id set
        self.transcript("h1", self.nodes(1))
        self.transcript("h2", self.nodes(2), tabs=moved)
        for n, j in enumerate(jobs, 1):
            j["result"] = {"helper": "h%d" % n, "status": "ok", "tabs": 2}
        self.board(jobs)
        self.refused([j["id"] for j in jobs], "not-whole")

    def test_missing_and_twice_read_tabs(self):
        for nodes2 in (["n3"], ["n3", "n4", "n1"]):
            with self.subTest(nodes2=nodes2):
                self.plan()
                jobs = self.jobs_given()
                self.transcript("h1", self.nodes(1))
                self.transcript("h2", nodes2)
                for n, j in enumerate(jobs, 1):
                    j["result"] = {"helper": "h%d" % n, "status": "ok", "tabs": 2}
                self.board(jobs)
                self.refused([j["id"] for j in jobs], "not-whole")

    def test_eleven_tabs_make_two_jobs_and_an_eleven_tab_job_is_refused(self):
        many = {"t%d" % i: {"name": "q%d" % i, "order": "a%02d" % i} for i in range(1, 12)}
        self.nb([])
        got = self.plan(tabs=many)
        self.assertEqual(got["jobs"], 2)
        self.assertEqual(len(self.nodes(1)), 10)
        # a plan forged to one job of 11
        with open(os.path.join(self.plan_dir, "1.nodes"), "w") as fh:
            fh.write("".join("n%d\n" % i for i in range(1, 12)))
        pl = json.load(open(os.path.join(self.plan_dir, "plan.json")))
        pl["files"]["1.nodes"] = first_import._sha(os.path.join(self.plan_dir, "1.nodes"))
        os.unlink(os.path.join(self.plan_dir, "2.nodes"))
        del pl["files"]["2.nodes"]
        pl["jobs"] = pl["jobs"][:1]
        json.dump(pl, open(os.path.join(self.plan_dir, "plan.json"), "w"))
        self.tabs = many
        j = self.jobs_given()[0]
        self.transcript("h1", ["n%d" % i for i in range(1, 12)], tabs=many)
        j["result"] = {"helper": "h1", "status": "ok", "tabs": 11}
        self.board([j])
        self.refused([j["id"]], "not-whole")


class TFour(Fetch):
    """F4: the classes beyond the tab set."""

    def test_stale(self):
        jobs = self.fetched()
        with open(os.path.join(self.state, hboard.FILE)) as fh:
            b = json.load(fh)
        for j in b["jobs"].values():
            j["updated"] = stamp(time.time() - 2 * 3600)
        with open(os.path.join(self.state, hboard.FILE), "w") as fh:
            json.dump(b, fh)
        self.refused(jobs, "fetch-stale")

    def test_written_during_fetch(self):
        self.plan()
        jobs = self.jobs_given()
        for n, j in enumerate(jobs, 1):
            self.transcript("h%d" % n, self.nodes(n))
            j["result"] = {"helper": "h%d" % n, "status": "ok", "tabs": 2}
        rec = {"id": "s1-b2-r1-record", "sitting": "s1", "batch": "b2", "row": "r1", "kind": "record",
               "tier": "mid", "state": "done", "waits_on": [], "inputs": {}, "result": {}, "attempts": 0,
               "created": stamp(time.time() - 300), "updated": stamp(time.time() - 30)}
        self.board(jobs, extra=[rec])
        self.refused([j["id"] for j in jobs], "written-during-fetch")

    def test_helper_twice_and_not_import_fetch_and_other_document(self):
        for case in ("twice", "kind", "doc", "reply"):
            with self.subTest(case=case):
                self.plan()
                jobs = self.jobs_given()
                for n, j in enumerate(jobs, 1):
                    h = "h1" if case == "twice" else "h%d" % n
                    self.transcript(h, self.nodes(n),
                                    kind="principal:fetcher" if case == "kind" else "principal:import-fetcher",
                                    doc="docother0123456789ab" if case == "doc" else DOC,
                                    reply=MARK if case == "reply" else None)
                    j["result"] = {"helper": h, "status": "ok", "tabs": 2}
                self.board(jobs)
                word = {"twice": "helper-twice", "kind": "not-import-fetch", "doc": "other-document",
                        "reply": "reply-shape (first-line)"}[case]
                self.refused([j["id"] for j in jobs], word)
                for n in os.listdir(self.subagents):                    # a fetcher's file the run left (kind)
                    os.unlink(os.path.join(self.subagents, n))

    def test_mixed_job(self):
        self.plan()
        jobs = self.jobs_given()
        # a plan rewritten so that one job holds a tab of each side
        for n, nodes in ((1, ["n1", "n3"]), (2, ["n2", "n4"])):
            with open(os.path.join(self.plan_dir, "%d.nodes" % n), "w") as fh:
                fh.write("".join(x + "\n" for x in nodes))
        pl = json.load(open(os.path.join(self.plan_dir, "plan.json")))
        for n in (1, 2):
            pl["files"]["%d.nodes" % n] = first_import._sha(os.path.join(self.plan_dir, "%d.nodes" % n))
        json.dump(pl, open(os.path.join(self.plan_dir, "plan.json"), "w"))
        for n, j in enumerate(jobs, 1):
            self.transcript("h%d" % n, self.nodes(n))
            j["result"] = {"helper": "h%d" % n, "status": "ok", "tabs": 2}
        self.board(jobs)
        self.refused([j["id"] for j in jobs], "mixed-job")


class TEight(Fetch):
    """F8, F3: tabs that do not parse, two tabs of one name; no word of a tab leaves."""

    def test_tab_unparsed_and_no_marker_leaves(self):
        self.tabs["t4"]["name"] = "ai-" + MARK
        jobs = self.fetched(nolines=("n4",))
        e = self.refused(jobs, "tab-unparsed")
        for line in journal.lines(open_only=False, home=self.ph):
            self.assertNotIn(MARK, json.dumps(line))
        with open(first_import.report_path(self.ph)) as fh:
            self.assertIn("tab-unparsed", fh.read())
        self.assertNotIn(MARK, str(e))

    def test_duplicate_names(self):
        """At the import too: the plan's list was clean, the list the fetchers read holds one name, folded."""
        read = json.loads(json.dumps(self.tabs))
        read["t2"]["name"] = "Root-Q"
        jobs = self.fetched(tabs=read)
        self.refused(jobs, "duplicate-names: 1")

    def test_refusal_inside_apply_leaves_no_graph(self):
        """F2 (1): two tabs whose questions carry one id: refused in apply; no payload, no imported bytes."""
        jobs = self.fetched(names={"n1": "root-q", "n2": "root-q", "n3": "ai-root", "n4": "ai-q"})
        self.refused(jobs, "duplicate-ids")


class TPlanPath(Fetch):
    """F6."""

    def test_plan_outside_scratch_or_through_a_link(self):
        with self.assertRaises(Refused) as cm:
            self.plan(out=os.path.join(self.tmp, "coordinator", "import-plan"))
        self.assertIn("plan-path", str(cm.exception))
        victim = os.path.join(self.tmp, "victim")
        os.makedirs(victim)
        os.makedirs(self.coord, exist_ok=True)
        os.symlink(victim, self.plan_dir)
        with self.assertRaises(Refused):
            self.plan()
        self.assertEqual(os.listdir(victim), [])

    def test_jobs_naming_a_plan_outside_refused_before_removal(self):
        jobs = self.fetched()
        victim = os.path.join(self.tmp, "victim")
        os.makedirs(victim)
        with open(os.path.join(victim, "1.nodes"), "w") as fh:
            fh.write("keep\n")
        with open(os.path.join(self.state, hboard.FILE)) as fh:
            b = json.load(fh)
        for j in b["jobs"].values():
            j["inputs"]["nodes"] = os.path.join(victim, "1.nodes")
        with open(os.path.join(self.state, hboard.FILE), "w") as fh:
            json.dump(b, fh)
        self.refused(jobs, "plan-path")
        self.assertTrue(os.path.exists(os.path.join(victim, "1.nodes")))


class TMend8(Fetch):
    """build8 judge B1 and R4, in-process: the plan waits for the page part; an unforeseen shape is a class word."""

    def test_plan_waits_for_the_page_part(self):
        first_import.page_probe = self.real_probe                 # build9: no capture, the probe as shipped
        with self.assertRaises(first_import.Fault) as cm:
            self.plan()
        self.assertEqual(cm.exception.cls_word, "page-not-captured (hook-silent)")
        self.assertFalse(os.path.exists(self.plan_dir))

    def test_plan_unreadable_state_is_a_class_word(self):
        d = os.path.join(self.tmp, "state-shut")
        os.makedirs(d)
        core.merge_state({"projects": {"pX": d}}, self.ph)
        os.chmod(d, 0)
        self.addCleanup(os.chmod, d, 0o700)
        with self.assertRaises(first_import.Fault) as cm:
            self.plan()
        self.assertEqual(cm.exception.cls_word, "local-malformed (state)")
        self.assertNotIn(self.tmp, str(cm.exception))
        base = os.path.join(first_import.s1_dir(self.ph), first_import.FETCH)
        self.assertEqual(os.listdir(base) if os.path.isdir(base) else [], [])

    def test_plan_unforeseen_shape_is_a_class_word(self):
        from store import s1local
        real = s1local.sweep

        def odd(*a, **k):
            raise TypeError("a value at %s" % self.tmp)
        s1local.sweep = odd
        self.addCleanup(setattr, s1local, "sweep", real)
        with self.assertRaises(first_import.Fault) as cm:
            self.plan()
        self.assertEqual(cm.exception.cls_word, "malformed (TypeError)")
        self.assertNotIn(self.tmp, str(cm.exception))


class TClean(Fetch):
    def test_clean_and_fetch_left(self):
        self.fetched()
        os.makedirs(os.path.join(first_import.s1_dir(self.ph), first_import.FETCH, "fabcdefabcdef"))
        self.assertEqual(first_import.fetch_left(self.ph, self.env), 3)
        self.permit()
        got = first_import.clean(self.env, self.ph)
        self.assertEqual(got["fetch_left"], 0)
        self.assertEqual([n for n in os.listdir(self.subagents)], [])


class TMend9(Fetch):
    """build9 judge R1 and B1 (c), in-process."""

    def test_clean_with_a_scratch_that_does_not_pass_still_cleans(self):
        from store import s1page
        self.fetched()                                            # the import fetchers' transcripts stand
        os.makedirs(os.path.join(first_import.s1_dir(self.ph), first_import.FETCH, "fabcdefabcdef"))
        out = s1page.check_scratch(os.path.dirname(self.coord), self.env)
        s1page.open_window(self.ph, SESSION, out)                 # and a window
        self.assertEqual(first_import.fetch_left(self.ph, self.env), 4)
        self.permit()
        with self.assertRaises(first_import.Fault) as cm:
            first_import.clean(self.env, self.ph, scratch=os.path.join(self.tmp, "not-a-scratch"))
        self.assertEqual(cm.exception.cls_word, "plan-path")
        self.assertEqual(first_import.fetch_left(self.ph, self.env), 0)
        self.assertEqual(os.listdir(self.subagents), [])
        self.assertFalse(os.path.lexists(out))

    def test_rows_that_cannot_be_digested_are_a_class_word(self):
        from store import s1page

        def odd(*a, **k):
            ps = s1page.PageSet()
            ps.add("page_doc", {"owner": s1page.OWNER, "name": "current", "body": '{"s":"\ud83d"}', "rev": 3})
            return ps
        first_import.page_gather = odd
        jobs = self.fetched()
        e = self.refused(jobs, "malformed (UnicodeEncodeError)")
        self.assertNotIn("Traceback", str(e))


class TSpeaker(Fetch):
    """B1: the permit, and the state where no record can be had."""

    def test_permit_taken_once_and_not_old(self):
        self.permit()
        self.assertTrue(first_import.take_permit(self.env, self.ph))
        self.assertIsNone(first_import.take_permit(self.env, self.ph))                # used
        self.permit(age=31)
        self.assertIsNone(first_import.take_permit(self.env, self.ph))                # older than 30 s
        self.permit()
        self.assertIsNone(first_import.take_permit(dict(self.env, CLAUDE_CODE_SESSION_ID="other"), self.ph))
        with self.assertRaises(Refused):
            first_import.speaker_only(dict(self.env, CLAUDE_CODE_SESSION_ID="other"), self.ph)

    def test_no_speaker_record_not_covered_and_nothing_planned_or_added(self):
        bare = os.path.join(self.tmp, "plugin")
        os.makedirs(os.path.join(bare, "hooks"))
        with open(os.path.join(bare, "hooks", "hooks.json"), "w") as fh:
            json.dump({"hooks": {"PreToolUse": []}}, fh)
        st = first_import.state(self.ph, self.env, self.project, root=bare)
        self.assertEqual(st["state"], "not-covered")
        self.assertTrue(st["why"].startswith("no-speaker-record:"), st)
        self.assertEqual(first_import.record_source(ROOT), "store-hook")            # wave B: the call record
        with mock.patch.object(first_import, "record_source", lambda root=None: None):
            with self.assertRaises(Refused):
                self.plan()
            given = os.path.join(self.tmp, "jobs.json")
            with open(given, "w") as fh:
                json.dump([{"id": "s1-imp-1-copy", "sitting": "s1", "batch": "imp", "row": "1", "kind": "copy",
                            "tier": "small", "inputs": {}}], fh)
            self.board([])
            with mock.patch.dict(os.environ, self.env, clear=True):
                out = run_tool("board.py", "add", "--jobs", given, cwd=self.project)
        self.assertNotEqual(out[0], 0)
        self.assertIn("offered", out[1])


class TBoard(Fetch):
    """L1, V1, V2."""

    def test_v2_a_copy_result_holds_three_keys(self):
        j = {"id": "s1-imp-1-copy", "kind": "copy"}
        self.assertTrue(hboard.copy_result_problems(j["id"], {"helper": "h", "status": "ok", "tabs": 2,
                                                               "views": "/x"}))
        self.assertTrue(hboard.copy_result_problems(j["id"], {"helper": "h", "status": "ok"}))
        self.assertEqual(hboard.copy_result_problems(j["id"], {"helper": "h", "status": "ok", "tabs": 2}), [])

    def test_v2_board_done_refuses_views_on_a_copy(self):
        path = os.path.join(self.state, hboard.FILE)
        j = job(kind="copy", row="1", batch="imp", state="claimed", claimed_by="s1")
        with open(path, "w") as fh:
            json.dump(content([j]), fh)
        found = hboard.load(path)
        with self.assertRaises(hboard.Refused):
            hboard.done(found, j["id"], "s1", {"helper": "h", "status": "ok", "tabs": 2, "views": "/x"}, T1)
        hboard.done(found, j["id"], "s1", {"helper": "h", "status": "ok", "tabs": 2}, T1)

    def test_v1_board_done_helper_refuses_an_import_fetcher(self):
        """B3: `board.py done --helper` names an import fetcher: refused before anything is scanned."""
        self.transcript("h1", ["n1"])
        path = os.path.join(self.state, hboard.FILE)
        j = job(kind="seal", state="claimed", claimed_by="s1")
        with open(path, "w") as fh:
            json.dump(content([j]), fh)
        res = os.path.join(self.tmp, "res.json")
        with open(res, "w") as fh:
            json.dump({"reply": "r"}, fh)
        with mock.patch.dict(os.environ, self.env, clear=True):
            out = run_tool("board.py", "done", j["id"], "--by", "s1", "--result", res, "--helper", "h1",
                           cwd=self.project)
        self.assertNotEqual(out[0], 0)
        self.assertIn("import fetcher", out[1])

    def test_l1_add_refused_once_committed(self):
        self.fetched()
        self.assertTrue(self.run_fi([j["id"] for j in self.jobs_given()] if os.path.exists(self.plan_dir)
                                    else ["s1-imp-1-copy", "s1-imp-2-copy"])["ok"])
        given = os.path.join(self.tmp, "jobs.json")
        with open(given, "w") as fh:
            json.dump([{"id": "s2-imp-1-copy", "sitting": "s2", "batch": "imp", "row": "1", "kind": "copy",
                        "tier": "small", "inputs": {}}], fh)
        with mock.patch.dict(os.environ, self.env, clear=True):
            out = run_tool("board.py", "add", "--jobs", given, cwd=self.project)
        self.assertNotEqual(out[0], 0)
        self.assertIn("checked-ok", out[1])

    def test_v1_views_and_done_refuse_an_import_fetcher(self):
        path = self.transcript("h1", ["n1", "n2"])
        out = os.path.join(self.coord, "views", "s1-imp-1-copy")
        with mock.patch.dict(os.environ, self.env, clear=True):
            a = run_tool("views.py", "--helper", "h1", out, cwd=self.project)
            b = run_tool("views.py", path, out, cwd=self.project)
        for got in (a, b):
            self.assertEqual(got[0], 1)
            self.assertNotIn("root-q", got[1])
        self.assertFalse(os.path.exists(out) and os.listdir(out))
        # an ordinary fetcher's transcript is lifted as before
        self.transcript("h2", ["n1"], kind="principal:fetcher")
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(run_tool("views.py", "--helper", "h2", out, cwd=self.project)[0], 0)


class TVerify(Fetch):
    """build7 verify: guards whose revert no earlier test caught."""

    def fetched_with(self, edit):
        """fetched(), then `edit(board_jobs)` on the board file's jobs."""
        jobs = self.fetched()
        path = os.path.join(self.state, hboard.FILE)
        with open(path) as fh:
            b = json.load(fh)
        edit(b["jobs"])
        with open(path, "w") as fh:
            json.dump(b, fh)
        return jobs

    def test_a_copy_job_not_done_or_not_ok_is_refused(self):
        jobs = self.fetched_with(lambda J: J[sorted(J)[0]].update(state="claimed", claimed_by="s1"))
        self.refused(jobs, "jobs")
        jobs = self.fetched_with(lambda J: J[sorted(J)[0]]["result"].update(status="failed"))
        self.refused(jobs, "not-whole")

    def test_a_read_not_whole_is_refused(self):
        jobs = self.fetched()
        p = os.path.join(self.subagents, "agent-h1.jsonl")
        with open(p) as fh:
            lines = fh.read().splitlines()
        o = json.loads(lines[3])
        part = o["message"]["content"][0]["content"][0]
        inner = json.loads(part["text"])
        inner["data"]["complete"] = False
        part["text"] = json.dumps(inner)
        lines[3] = json.dumps(o)
        with open(p, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        self.refused(jobs, "fetch-not-whole: 1")

    def test_a_tab_name_no_file_can_carry_is_refused(self):
        """At the import too: the plan's list was clean, the list the fetchers read is not."""
        read = json.loads(json.dumps(self.tabs))
        read["t2"]["name"] = "/" + MARK
        jobs = self.fetched(tabs=read)
        e = self.refused(jobs, "tab-name: 1")
        self.assertNotIn(MARK, str(e))

    def test_plan_of_another_document_refused(self):
        self.permit()
        lst = self.opening_list()
        other = os.path.join(os.path.dirname(lst), "doc-docother0123456789ab.json")
        os.rename(lst, other)
        with self.assertRaises(Refused) as cm:
            first_import.plan(other, self.plan_dir, "s1", env=self.env, home=self.ph, cwd=self.project)
        self.assertIn("other-document", str(cm.exception))
        self.assertFalse(os.path.exists(self.plan_dir))

    def test_reads_of_another_document_than_the_plans_refused(self):
        """The plan is of another document than the one frozen, named by the key and read: refused. (A key changed after
        the plan is stopped before, by guard 1: the freeze is of the old document.)"""
        jobs = self.fetched()
        p = os.path.join(self.plan_dir, "plan.json")
        with open(p) as fh:
            pl = json.load(fh)
        with open(p, "w") as fh:
            json.dump(dict(pl, document="docother0123456789ab"), fh)
        self.refused(jobs, "other-document")

    def test_a_permit_naming_another_session_inside_is_not_taken(self):
        d = first_import.permits_dir(self.ph)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "%s.1.json" % SESSION), "w") as fh:
            json.dump({"session": "another", "at": time.time()}, fh)
        self.assertIsNone(first_import.take_permit(self.env, self.ph))

    def test_record_source_needs_the_gate_under_bash(self):
        bare = os.path.join(self.tmp, "plugin")
        os.makedirs(os.path.join(bare, "hooks"))
        shutil.copy(os.path.join(HOOKS, "kind-bash-gate.py"), os.path.join(bare, "hooks"))
        for pre in ([], [{"matcher": "Read", "hooks": [{"type": "command",
                                                         "command": "python3 hooks/kind-bash-gate.py"}]}]):
            with open(os.path.join(bare, "hooks", "hooks.json"), "w") as fh:
                json.dump({"hooks": {"PreToolUse": pre}}, fh)
            self.assertIsNone(first_import.record_source(bare), pre)
        with open(os.path.join(bare, "hooks", "hooks.json"), "w") as fh:
            json.dump({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": "python3 hooks/kind-bash-gate.py"}]}]}}, fh)
        self.assertEqual(first_import.record_source(bare), "permit")

    def test_the_resume_removes_import_fetchers_transcripts(self):
        jobs = self.fetched()
        with mock.patch.object(first_import, "_check", side_effect=OSError("cut")):
            with self.assertRaises(OSError):
                self.run_fi(jobs)
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "committed-unchecked")
        self.transcript("h9", ["n1"])                       # a fetcher's transcript left after the commit
        self.assertTrue(hviews.import_fetchers(self.env, [SESSION]))
        self.assertTrue(self.run_fi(None)["ok"])
        self.assertEqual(hviews.import_fetchers(self.env, [SESSION]), [])

    def test_l1_claim_refused_once_committed(self):
        jobs = self.fetched()
        self.assertTrue(self.run_fi(jobs)["ok"])
        q = job(kind="copy", row="9", batch="imp", state="queued", created=stamp(time.time() - 60),
                updated=stamp(time.time() - 60))
        with open(os.path.join(self.state, hboard.FILE), "w") as fh:
            json.dump(content([q], dict(META, notebook=ART, stamp=stamp(time.time() - 3600))), fh)
        with mock.patch.dict(os.environ, self.env, clear=True):
            out = run_tool("board.py", "claim", q["id"], "--by", "s1", cwd=self.project)
        self.assertNotEqual(out[0], 0)
        self.assertIn("offered", out[1])

    def test_the_import_fetcher_holds_no_role_in_the_store(self):
        from store import roles
        self.assertEqual(roles.KINDS["import-fetcher"], roles._k((), ()))


#: the command itself, the page's seams stubbed as in Fetch.setUp
CLI_CHILD = """import sys
sys.path.insert(0, sys.argv[1])
from store import cli, first_import, s1page
first_import.page_probe = lambda *a, **k: {"ordo": 0, "lines": 0}
first_import.page_gather = lambda *a, **k: s1page.PageSet()
sys.exit(cli.main(sys.argv[2:]))
"""

CHILD = """import json, sys
sys.path.insert(0, sys.argv[1])
from store import first_import, s1page
first_import.page_probe = lambda *a, **k: {"ordo": 0, "lines": 0}
first_import.page_gather = lambda *a, **k: s1page.PageSet()
fn = sys.argv[2]
try:
    if fn == "clean":
        first_import.clean(home=sys.argv[3])
    else:
        first_import.first_import(sys.argv[5:], home=sys.argv[3], cwd=sys.argv[4])
except Exception as e:
    print(type(e).__name__, e)
    sys.exit(4)
"""


class TJudge(Fetch):
    """build7 judge: B1, B2, R1 to R4."""

    def child(self, jobs, fault, signum=None):
        """`first-import --jobs` in its own process, as bin/principal runs it; with `signum`, the signal sent once
        the payload file stands (the harness stops a shell task with SIGTERM, measured)."""
        from store import paths
        self.permit()
        env = dict(self.env, PRINCIPAL_FAULT=fault, PRINCIPAL_FAULT_SLEEP="40")
        p = subprocess.Popen([sys.executable, "-c", CHILD, HERE, "jobs", self.ph, self.project] + list(jobs),
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        if signum is not None:
            pay = paths.payload_dir(self.ph)
            for _ in range(300):
                if os.path.isdir(pay) and os.listdir(pay):
                    break
                time.sleep(0.05)
            self.assertTrue(os.listdir(pay), "the run did not reach its attempt")
            time.sleep(0.3)
            p.send_signal(signum)
        try:
            out, err = p.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
            self.fail("the run did not end on the signal")
        return p.returncode, out + err

    def stopped(self, signum):
        """One run in a fresh home (a second run's own withdrawal of the first's line also sleeps in BEGIN)."""
        jobs = self.fetched()
        rc, _ = self.child(jobs, "sleep_in_begin", signum)
        self.assertNotEqual(rc, 0)
        self.left()
        self.assertFalse(os.path.exists(self.plan_dir))
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "offered")
        self.assertEqual(first_import.fetch_left(self.ph, self.env), 0)
        self.assertEqual(self.count("SELECT count(*) FROM node"), 0)

    def test_b1_a_stop_by_sigterm_removes_both_graphs(self):
        import signal
        self.stopped(signal.SIGTERM)

    def test_b1_a_hang_up_removes_both_graphs(self):
        import signal
        self.stopped(signal.SIGHUP)

    def test_b2_clean_and_fetch_left_see_a_killed_runs_copies(self):
        from store import paths
        jobs = self.fetched()
        rc, _ = self.child(jobs, "kill_before_commit")
        self.assertEqual(rc, -9)
        pays = os.listdir(paths.payload_dir(self.ph))
        self.assertEqual(len(pays), 1)
        self.assertTrue(os.path.exists(first_import.imported_path(self.ph)))
        d = os.path.join(first_import.s1_dir(self.ph), first_import.FETCH)
        # the fetch directory, two transcripts, the payload file, imported.json
        self.assertEqual(first_import.fetch_left(self.ph, self.env),
                         len(os.listdir(d)) + len(hviews.import_fetchers(self.env, [SESSION])) + 2)
        self.assertEqual(first_import._copies_left(self.ph), 2)
        self.permit()
        got = first_import.clean(self.env, self.ph)
        self.assertEqual(got["fetch_left"], 0)
        self.left()
        self.assertFalse(os.path.exists(first_import.imported_path(self.ph)))
        self.assertFalse(os.path.exists(first_import.report_path(self.ph)))

    def test_b2_clean_after_a_commit_keeps_what_the_resume_needs(self):
        jobs = self.fetched()
        rc, _ = self.child(jobs, "kill_after_commit")
        self.assertEqual(rc, -9)
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "committed-unchecked")
        self.assertEqual(first_import._copies_left(self.ph), 0)
        self.permit()
        first_import.clean(self.env, self.ph)
        self.assertTrue(os.path.exists(first_import.imported_path(self.ph)))
        self.assertTrue(os.path.exists(first_import.report_path(self.ph)))
        self.assertTrue(self.run_fi(None)["ok"])
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "checked-ok")

    def test_n10_clean_sweeps_used_permits_only(self):
        self.permit()
        first_import.take_permit(self.env, self.ph)
        self.permit()
        first_import.clean(self.env, self.ph)
        self.assertEqual([n for n in os.listdir(first_import.permits_dir(self.ph)) if n.endswith(".used")], [])

    def test_r1_a_compare_job_claimed_during_the_fetch(self):
        self.plan()
        jobs = self.jobs_given()
        for n, j in enumerate(jobs, 1):
            self.transcript("h%d" % n, self.nodes(n))
            j["result"] = {"helper": "h%d" % n, "status": "ok", "tabs": 2}
        cmp_ = {"id": "s1-b2-r1-compare", "sitting": "s1", "batch": "b2", "row": "r1", "kind": "compare",
                "tier": "mid", "state": "claimed", "claimed_by": "s1", "waits_on": [], "inputs": {}, "result": {},
                "attempts": 0, "created": stamp(time.time() - 300), "updated": stamp(time.time() - 30)}
        self.board(jobs, extra=[cmp_])
        self.refused([j["id"] for j in jobs], "written-during-fetch: 1")

    def test_r2_the_removal_spares_a_file_a_tab_only_names(self):
        jobs = self.fetched()
        t = os.path.join(self.subagents, "agent-h1.jsonl")
        root = hviews.tool_results_of(t)
        os.makedirs(root, exist_ok=True)
        own = os.path.join(root, "c77.json")
        victim = os.path.join(root, "mcp-claude_ai_Claude_Docs-read-other1.txt")
        for p in (own, victim):
            with open(p, "w") as fh:
                fh.write("{}")
        saved = {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "c77", "content": [{"type": "text", "text":
                "<persisted-output>\nOutput too large (12KB). Full output saved to: %s\npre@view" % own}]}]}}
        with open(t, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(saved).replace("pre@view", "pre\u2028view") + "\n")    # raw, as the harness writes it
            fh.write(tool_result("c78", {"verdict": "allow", "data": {"text": "see %s." % victim}}) + "\n")
        self.assertEqual(hviews.saved_reads(t), [own])
        try:
            self.run_fi(jobs)
        except Refused:
            pass
        self.assertFalse(os.path.exists(own))
        self.assertTrue(os.path.exists(victim))

    def test_r3_the_report_keeps_no_tool_words_after_exit_0_and_clean_removes_it(self):
        self.tabs["t2"]["name"] = "child-" + MARK
        jobs = self.fetched()
        self.assertTrue(self.run_fi(jobs)["ok"])
        with open(first_import.report_path(self.ph)) as fh:
            rep = fh.read()
        self.assertNotIn(MARK, rep)
        self.assertEqual([s.get("rc") for s in json.loads(rep)["steps"]], [0, 0])

    def test_r3_a_refusals_report_keeps_them_until_clean(self):
        self.tabs["t4"]["name"] = "ai-" + MARK
        jobs = self.fetched(nolines=("n4",))
        self.refused(jobs, "tab-unparsed")
        with open(first_import.report_path(self.ph)) as fh:
            self.assertIn(MARK, fh.read())
        self.permit()
        first_import.clean(self.env, self.ph)
        self.assertFalse(os.path.exists(first_import.report_path(self.ph)))

    def test_r4_the_plan_refuses_what_the_list_shows(self):
        cases = {"duplicate-names: 1": lambda T: T["t2"].update(name="Root-Q"),
                 "tab-name: 1": lambda T: T["t2"].update(name="/" + MARK)}
        for word, edit in cases.items():
            with self.subTest(word=word):
                tabs = json.loads(json.dumps(TABS))
                edit(tabs)
                with self.assertRaises(Refused) as cm:
                    self.plan(tabs)
                self.assertIn(word, str(cm.exception))
                self.assertNotIn(MARK, str(cm.exception))
                self.assertFalse(os.path.exists(os.path.join(self.plan_dir, "jobs.json")))

    def test_r4_the_plan_refuses_a_bodiless_tab(self):
        self.permit()
        p = self.opening_list()
        with open(p) as fh:
            lst = json.load(fh)
        del lst["files"][1]["content"]
        with open(p, "w") as fh:
            json.dump(lst, fh)
        with self.assertRaises(Refused) as cm:
            first_import.plan(p, self.plan_dir, "s1", env=self.env, home=self.ph, cwd=self.project)
        self.assertIn("not-whole", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.plan_dir, "jobs.json")))
        lst["files"].pop(1)                                  # a tab of value.tabs with no entry in files
        with open(p, "w") as fh:
            json.dump(lst, fh)
        self.permit()
        with self.assertRaises(Refused) as cm:
            first_import.plan(p, self.plan_dir, "s1", env=self.env, home=self.ph, cwd=self.project)
        self.assertIn("not-whole", str(cm.exception))


class TLaunchGate(unittest.TestCase):
    """L2: the launch gate, run as a process as the harness runs it."""

    def run_gate(self, call, raw=None):
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT")}
        env["PRINCIPAL_HOME"] = self.ph
        data = raw if raw is not None else json.dumps(call).encode()
        r = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, "launch-gate.py")], input=data,
                           capture_output=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ph = os.path.join(self.tmp, "ph")
        self.project = os.path.join(self.tmp, "p")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": ART, "ai_root": []}, fh)

    def call(self, target, agent_type=None, agent_id=None):
        c = {"tool_name": "Agent", "cwd": self.project, "tool_input": {"subagent_type": target, "prompt": "p"}}
        if agent_type:
            c["agent_type"] = agent_type
        if agent_id:
            c["agent_id"] = agent_id
        return c

    def denied(self, got):
        return got.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def test_who_and_when(self):
        coord = self.call("principal:import-fetcher", "principal:coordinator", "a1")
        coord["session_id"] = SESSION                                                 # build10 R4: the call's id
        self.assertTrue(self.denied(self.run_gate(coord)))                           # no store: not offered
        core.init(home=self.ph, mode="chat")
        self.assertTrue(self.denied(self.run_gate(coord)))                           # not frozen: not offered
        freeze(self.ph, ART)
        self.assertEqual(self.run_gate(coord), {})                                   # offered: allowed
        self.assertEqual(first_import.recorded_sessions(self.ph), {SESSION})         # and recorded
        for c in (self.call("principal:import-fetcher"),                              # the main thread
                  self.call("import-fetcher", "principal:interviewer"),               # the interviewer
                  self.call("x:import-fetcher", "principal:recorder", "a2"),          # another helper
                  self.call("Principal:Import-Fetcher", "principal:recorder", "a3")):  # judge N1: any case
            c["session_id"] = "1b2c3d4e-0000-4000-8000-0000000000aa"                # build10 verify: a readable id,
            self.assertTrue(self.denied(self.run_gate(c)), c)                         # so the denial is L2's own
        self.assertEqual(first_import.recorded_sessions(self.ph), {SESSION})         # none of them recorded
        self.assertEqual(self.run_gate(self.call("principal:fetcher")), {})          # no opinion on others
        self.assertTrue(self.denied(self.run_gate(None, raw=b'{"tool_input": {"subagent_type": "import-fetcher"')))
        self.assertEqual(self.run_gate(None, raw=b'{"tool_input": {"subagent_type": "fetcher"'), {})

    def test_build10_the_launch_records_its_session_or_is_denied(self):
        core.init(home=self.ph, mode="chat")
        freeze(self.ph, ART)
        other = "1b2c3d4e-0000-4000-8000-000000000001"
        for sid in (SESSION, other):                                                  # two launches: both kept
            c = self.call("principal:import-fetcher", "principal:coordinator", "a1")
            c["session_id"] = sid
            self.assertEqual(self.run_gate(c), {})
        self.assertEqual(first_import.recorded_sessions(self.ph), {SESSION, other})
        for sid in (None, "../x", "", "a/b", 7):                                     # no id, or not an id: denied
            c = self.call("principal:import-fetcher", "principal:coordinator", "a1")
            if sid is not None:
                c["session_id"] = sid
            self.assertTrue(self.denied(self.run_gate(c)), sid)
        self.assertEqual(sorted(os.listdir(first_import.fetch_sessions_dir(self.ph))), sorted([SESSION, other]))
        shutil.rmtree(first_import.fetch_sessions_dir(self.ph))                       # a record that cannot be made
        with open(first_import.fetch_sessions_dir(self.ph), "w"):
            pass
        c = self.call("principal:import-fetcher", "principal:coordinator", "a1")
        c["session_id"] = SESSION
        self.assertTrue(self.denied(self.run_gate(c)))

    def test_build11_the_interviewer_starts_the_coordinator_alone(self):
        """The interviewer's main thread is denied every launch but principal:coordinator;
        a helper's launches and another session's are not touched. Fails with the rule reverted."""
        iv = "principal:interviewer"
        for target in ("principal:fetcher", "principal:recorder", "principal:import-fetcher",
                       "coordinator", "Principal:Coordinator", "x:coordinator", " principal:coordinator"):
            self.assertTrue(self.denied(self.run_gate(self.call(target, iv))), target)
        missing = self.call("principal:coordinator", iv)
        del missing["tool_input"]["subagent_type"]
        self.assertTrue(self.denied(self.run_gate(missing)))                         # no subagent_type
        number = self.call(7, iv)
        self.assertTrue(self.denied(self.run_gate(number)))                          # not a string
        self.assertEqual(self.run_gate(self.call("principal:coordinator", iv)), {})  # its one launch
        dup = (b'{"tool_name": "Agent", "agent_type": "principal:interviewer", "cwd": %s, '
               b'"tool_input": {"subagent_type": "principal:fetcher", "subagent_type": '
               b'"principal:coordinator", "prompt": "p"}}' % json.dumps(self.project).encode())
        self.assertTrue(self.denied(self.run_gate(None, raw=dup)))                   # duplicate keys
        for name in ("x:coordinator", " Principal:Coordinator "):                    # build11 judge F2: an escaped
            esc = (b'{"tool_name": "Agent", "agent_type": "principal:interviewer", "cwd": %s, '  # key hides the
                   b'"tool_input": {"subagent_typ\\u0065": %s, "prompt": "p"}}'      # name from the raw check, so
                   % (json.dumps(self.project).encode(), json.dumps(name).encode()))  # only the exact compare
            self.assertTrue(self.denied(self.run_gate(None, raw=esc)), name)        # denies these
        bad = (b'{"tool_name": "Agent", "agent_type": "principal:interviewer", '
               b'"tool_input": {"subagent_type": "principal:coordinator"')
        self.assertTrue(self.denied(self.run_gate(None, raw=bad)))                   # does not parse
        self.assertEqual(self.run_gate(self.call("principal:fetcher", "principal:coordinator", "a1")), {})
        self.assertEqual(self.run_gate(self.call("principal:fetcher", iv, "a9")), {})  # a helper's turn
        self.assertEqual(self.run_gate(self.call("principal:fetcher")), {})          # not the interviewer
        self.assertEqual(self.run_gate(self.call("principal:fetcher", "other:interviewer")), {})

    def test_build11_judge_the_launch_gate_is_registered_on_every_launch(self):
        """build11 judge F1: hooks.json's PreToolUse holds an Agent|Task entry that runs
        hooks/launch-gate.py; without it the interviewer's wide list is no bound."""
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            pre = json.load(fh)["hooks"]["PreToolUse"]
        found = [e for e in pre if e.get("matcher") == "Agent|Task"
                 and any(h.get("type") == "command"
                         and h.get("command") == 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/launch-gate.py"'
                         for h in e.get("hooks", []))]
        self.assertEqual(len(found), 1, pre)

    def test_build11_verify_a_read_that_raises_for_the_interviewer_fails_closed(self):
        """build11 verify: where reading the interviewer's turn raises (a cwd with a NUL byte
        makes the bare name's project lookup raise), the launch is denied; fails with the
        interviewer dropped from main's exception path."""
        c = self.call("principal:fetcher", "interviewer")
        c["cwd"] = self.project + "\x00x"
        self.assertTrue(self.denied(self.run_gate(c)))
        c["agent_type"] = "principal:recorder"                                       # not the speaker
        self.assertEqual(self.run_gate(c), {})
        # the bare name in a project that uses the plugin is the interviewer (kinds.kind_of)
        self.assertTrue(self.denied(self.run_gate(self.call("principal:fetcher", "interviewer"))))
        self.assertEqual(self.run_gate(self.call("principal:coordinator", "interviewer")), {})


if __name__ == "__main__":
    unittest.main()
