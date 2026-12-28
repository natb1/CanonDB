"""smoke.py: the on-demand check that the hooks' record of an Agent call's
return names the helper its row's start named; its record kept by the key
of the harness's version and the hooks' code; and the hooks' reading of a
return that names no id."""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import store_testkit as kit
from hypo import brief, inhand, record, smoke
from store import core, doc_rows, inhand_rows, journal, paths, roles
from test_board import KEY, Home

HERE = os.path.dirname(os.path.abspath(__file__))
SESSION = "sess-a"
T0, T1, T2, T3 = ("2030-01-02T03:00:00Z", "2030-01-02T03:01:00Z", "2030-01-02T03:02:00Z",
                  "2030-01-02T03:30:00Z")


def row(n, kind, at, start=None, back=None, returned=True, description=None):
    got = {"id": "h%d" % n, "kind": kind, "description": description or "s1-b1-r%d-fetch" % n,
           "at": at}
    if start:
        got.update(agent_id=start, started=at)
    if returned:
        got["returned"] = at
    if back is not None:
        got["returned_agent"] = back
    return got


GOOD = [row(1, "principal:coordinator", T0, "c0ffee01", "c0ffee01", description="s1-b1-r1-seal"),
        row(2, "principal:fetcher", T1, "a1b2c3d4", "a1b2c3d4"),
        row(3, "principal:fetcher", T2, "e5f6a7b8", "e5f6a7b8")]


HELPER = GOOD[1]
#: the hook's code the key names, as it stamps each row it writes
with open(os.path.join(os.path.dirname(HERE), "hooks", "inhand-log.py"), "rb") as _fh:
    HOOK = hashlib.sha256(_fh.read()).hexdigest()


_spec = importlib.util.spec_from_file_location("smoke_tool", os.path.join(HERE, "smoke.py"))
TOOL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(TOOL)


def judged(*rows):
    return smoke.check(list(rows), [])


class VerdictTest(unittest.TestCase):
    def test_a_row_passes_only_on_an_id_a_start_gave(self):
        for r, ok, words in ((HELPER, True, "found"),
                             (row(1, "k", T0, "a1b2c3d4"), False, "named no id"),
                             (row(1, "k", T0, "a1b2c3d4", "none"), False, "'none' is no id"),
                             (row(1, "k", T0, "a1b2c3d4", "NULL"), False, "is no id"),
                             (row(1, "k", T0, "a1b2c3d4", "abcdefgh"), False, "is no id"),
                             (row(1, "k", T0, "a1b2c3d4", "2030-01-02T03"), False, "is no id"),
                             (row(1, "k", T0, "a1b2c3d4", "f00dbabe"), False,
                              "no start of its kind read here was given that id"),
                             (row(1, "k", T0, None, "a1b2c3d4"), False,
                              "no start of its kind"),
                             (row(1, "k", T0, "a1b2c3d4", returned=False), False,
                              "not yet back")):
            with self.subTest(row=r):
                got, lines, _ = judged(r)
                self.assertEqual(got, ok, lines)
                self.assertIn(words, lines[0])

    def test_a_tied_row_passes_only_where_its_transcript_is_found(self):
        asked = []

        def resolve(helper):
            asked.append(helper)
            if helper == "e5f6a7b8":
                raise ValueError("no transcript of helper %s" % helper)
            return "/x/agent-%s.jsonl" % helper
        ok, lines, _ = smoke.check(list(GOOD), [], resolve)
        self.assertFalse(ok)
        self.assertEqual(asked, ["c0ffee01", "a1b2c3d4", "e5f6a7b8"])
        self.assertTrue(lines[1].endswith(": found"))
        self.assertIn("found, failed, its transcript is not found where the lift looks: no "
                      "transcript of helper e5f6a7b8", lines[2])
        self.assertTrue(smoke.check(list(GOOD), [], lambda helper: "/x")[0])
        # a row that ran no helper of its own is asked nothing
        asked.clear()
        rows = [row(1, "principal:grader", T0, "a1a1a1a1"),
                row(2, "principal:grader", T1, None, "a1a1a1a1")]
        self.assertTrue(smoke.check(rows, [], lambda h: asked.append(h) or "/x")[0])
        self.assertEqual(asked, ["a1a1a1a1"])

    def test_a_launch_still_running_is_not_yet_back_not_a_mismatch(self):
        got, lines, _ = judged(HELPER, row(4, "principal:fetcher", T2, "e5f6a7b8",
                                           returned=False))
        self.assertFalse(got)
        self.assertIn("failed, not yet back", lines[1])
        self.assertNotIn("differ", "\n".join(lines))
        self.assertIn("a launch is not yet back", lines[-1])

    def test_crossed_starts_pass_each_matched_once(self):
        # two of a kind started out of order: each start went to the other's row
        a = row(1, "principal:fetcher", T0, "b2b2b2b2", "a1a1a1a1")
        b = row(2, "principal:fetcher", T1, "a1a1a1a1", "b2b2b2b2")
        got, lines, pair = judged(a, b)
        self.assertTrue(got, lines)
        self.assertTrue(all("crossed" in x for x in lines), lines)
        self.assertTrue(pair)
        # one start is never matched twice
        got, lines, _ = judged(row(1, "principal:grader", T0, "c3c3c3c3", "c3c3c3c3"),
                               row(2, "principal:grader", T1, None, "c3c3c3c3"))
        self.assertFalse(got)
        self.assertIn("named by another return", lines[1])

    def test_a_refused_launch_as_the_hooks_record_it(self):
        """PreToolUse records the refused launch and no PostToolUse comes; the
        next launch's start is given to it, the oldest not yet started, and
        its SubagentStop ends it; the launch that ran returns that id."""
        refused = row(1, "principal:grader", T0, "c3c3c3c3", returned=False)
        refused["ended"] = T2
        ran = row(2, "principal:grader", T1, None, "c3c3c3c3")
        got, lines, _ = judged(refused, ran)
        self.assertTrue(got, lines)
        self.assertIn("no helper of its own ran (its start was named by h2's return)", lines[0])
        self.assertIn("crossed, the start given to h1", lines[1])
        # refused with no later start of its kind yet: never started, a later one was
        never = row(1, "principal:checker", T0, returned=False)
        got, lines, _ = judged(never, row(2, "principal:checker", T1, "d4d4d4d4", "d4d4d4d4"))
        self.assertTrue(got, lines)
        self.assertIn("never started, and a later launch of its kind was", lines[0])
        # a helper that ran and ended with no return recorded fails, not as running
        ended = row(1, "principal:checker", T0, "e5e5e5e5", returned=False)
        ended["ended"] = T1
        got, lines, _ = judged(ended, HELPER)
        self.assertFalse(got)
        self.assertIn("ran and ended and no return of it was recorded", lines[0])
        self.assertNotIn("not yet back", "\n".join(lines))

    def test_rows_that_name_no_id_never_pass(self):
        # repro 1: every row came back, none started, none named an id
        rows = [row(1, "principal:coordinator", T0), row(2, "principal:fetcher", T1),
                row(3, "principal:fetcher", T2)]
        got, lines, _ = judged(*rows)
        self.assertFalse(got, lines)
        self.assertIn("the return named no id", lines[1])
        # repro 2: two launches before the window took the starts; the window's
        # rows have none and dropped their ids
        before = [row(0, "principal:coordinator", "2030-01-02T02:00:00Z", "c0c0c0c0",
                      returned=False),
                  row(9, "principal:fetcher", "2030-01-02T02:00:01Z", "f0f0f0f0",
                      returned=False)]
        got, lines, _ = judged(*rows[:2])
        self.assertFalse(got)
        # a launch before the window, unstarted and not back, fails the check
        early = row(8, "principal:fetcher", "2030-01-02T02:00:02Z", returned=False)
        said = smoke.stale([HELPER], before + [early, HELPER])
        self.assertEqual(len(said), 1)
        self.assertIn("h8 principal:fetcher", said[0])
        self.assertIn("a start of its kind may have gone to it", said[0])
        self.assertEqual(smoke.stale([HELPER], before + [HELPER]), [])

    def test_a_launch_before_the_window_given_a_start_inside_it_fails(self):
        T1b = "2030-01-02T03:01:30Z"
        h1 = row(1, "principal:fetcher", "2030-01-02T02:59:00Z", "aaaa1111", returned=False)
        h1.update(started=T1, ended=T2)
        h2 = row(2, "principal:coordinator", T0, "c0ffee02", "c0ffee02",
                 description="s1-b1-r1-seal")
        h3 = row(3, "principal:fetcher", T1, "bbbb2222")
        h3["started"] = T1b
        h4 = row(4, "principal:fetcher", T3, None, "bbbb2222")
        every = [h1, h2, h3, h4]
        rows, failed, _ = smoke.chosen(every, T0)
        said = smoke.stale(rows, every, T0)
        self.assertEqual(len(said), 1)
        self.assertIn("h1 principal:fetcher", said[0])
        self.assertIn("inside the window", said[0])
        self.assertIn("run the check with a window that holds it", said[0])
        self.assertFalse(smoke.check(rows, failed + said)[0])

    def test_only_stamped_rows_of_the_caller_are_taken(self):
        mine = dict(HELPER, hook="h" * 64, session=SESSION)
        rows, failed = smoke.stamped([mine, dict(mine, hook="x" * 64),
                                      dict(mine, session="sess-b"), dict(HELPER)],
                                     "h" * 64, SESSION)
        self.assertEqual(rows, [mine])
        self.assertEqual(len(failed), 3)
        self.assertIn("other hook code than the key's", failed[0])
        self.assertIn("not the caller's", failed[1])

    def test_the_coordinator_s_own_row_alone_is_not_enough(self):
        got, lines, _ = judged(GOOD[0])
        self.assertFalse(got)
        self.assertIn("no helper but the coordinator was tied", lines[-1])
        self.assertTrue(judged(GOOD[0], HELPER)[0])

    def test_an_unreadable_row_fails_and_crashes_nothing(self):
        bad = dict(HELPER, kind=["principal", "fetcher"])
        rows, failed, _ = smoke.chosen([GOOD[0], bad, GOOD[2]], T0)
        self.assertIn("unreadable: its kind is not text", failed[0])
        got, lines, _ = smoke.check(rows, failed)
        self.assertFalse(got)

    def test_the_window_and_the_jobs(self):
        rows, failed, left = smoke.chosen(GOOD, T1, T2)
        self.assertEqual([r["id"] for r in rows], ["h2", "h3"])
        self.assertEqual((failed, left), ([], 0))
        rows, failed, left = smoke.chosen(GOOD, T0, T1)
        self.assertEqual(left, 1)
        rows, failed, left = smoke.chosen(GOOD, jobs=("s1-b1-r1-seal", "s9-b9-r9-lead"))
        self.assertEqual([r["id"] for r in rows], ["h1"])
        self.assertIn("s9-b9-r9-lead: no readable launch", failed[0])
        self.assertEqual(left, 2)
        ok, lines, pair = smoke.check(*smoke.chosen(GOOD, T0)[:2])
        self.assertTrue(ok)
        self.assertTrue(pair)
        ok, lines, pair = smoke.check(*smoke.chosen(GOOD, T3)[:2])
        self.assertFalse(ok)
        self.assertIn("no launch was read", lines[-1])
        with self.assertRaises(smoke.Refused):
            smoke.chosen(GOOD, "yesterday")

    def test_the_key_changes_with_a_hook_s_hash_and_the_harness(self):
        with tempfile.TemporaryDirectory() as root:
            for name in smoke.FILES:
                os.makedirs(os.path.join(root, os.path.dirname(name)), exist_ok=True)
                with open(os.path.join(root, name), "w") as fh:
                    fh.write("# the code\n")
            first, made = smoke.key("1.0.0 (Claude Code)", root)
            self.assertEqual(sorted(made), sorted(("harness",) + smoke.FILES))
            self.assertEqual(smoke.key("1.0.0 (Claude Code)", root)[0], first)
            with open(os.path.join(root, "hooks", "inhand-log.py"), "a") as fh:
                fh.write("# changed\n")
            second = smoke.key("1.0.0 (Claude Code)", root)[0]
            self.assertNotEqual(second, first)
            with open(os.path.join(root, "tools", "hypo", "inhand.py"), "a") as fh:
                fh.write("# changed\n")
            third = smoke.key("1.0.0 (Claude Code)", root)[0]
            self.assertNotIn(third, (first, second))
            self.assertNotEqual(smoke.key("1.0.1 (Claude Code)", root)[0], third)

    def test_the_plugin_root_the_hooks_run_from(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(smoke.plugin_root({"CLAUDE_PLUGIN_ROOT": root}, "/beside"),
                             ("/beside", "the root beside smoke.py"))
            os.makedirs(os.path.join(root, "hooks"))
            open(os.path.join(root, smoke.FILES[0]), "w").close()
            self.assertEqual(smoke.plugin_root({"CLAUDE_PLUGIN_ROOT": root}, "/beside"),
                             (root, "CLAUDE_PLUGIN_ROOT"))
        for name in ("hooks/hookwords.py", "hooks/hooks.json", "tools/hypo/atomic.py", "tools/hypo/record.py",
                     "tools/store/inhand_rows.py"):
            self.assertIn(name, smoke.FILES)
        for name in smoke.FILES:                            # a file moved away would be hashed as `missing`, for ever
            self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(HERE), name)), name)

    def test_the_harness_s_version_or_unknown(self):
        def ran(out, code=0):
            return lambda *a, **k: subprocess.CompletedProcess(a, code, out, "")

        def missing(*a, **k):
            raise FileNotFoundError("claude")
        self.assertEqual(smoke.harness_version(ran("2.1.0 (Claude Code)\n")),
                         "2.1.0 (Claude Code)")
        self.assertEqual(smoke.harness_version(ran("", 0)), "unknown")
        self.assertEqual(smoke.harness_version(ran("x", 1)), "unknown")
        self.assertEqual(smoke.harness_version(missing), "unknown")


class AgentOfTest(unittest.TestCase):
    """The hooks never take a word such as `none` for the helper's id."""

    def test_no_id_is_read_as_none(self):
        for response, want in (({"agentId": "none"}, None), ({"agent_id": "None"}, None),
                               ({"agentId": "null"}, None),
                               ("agentId: none", None), ("agent_id: undefined", None),
                               ("agentId: none\nagentId: 9f8e7d6c", "9f8e7d6c"),
                               ({"agentId": "a1b2c3d4"}, "a1b2c3d4"),
                               ({"content": [{"type": "text", "text": "agentId: unknown"}]},
                                None),
                               ({"agentId": None,
                                 "content": "The field agent_id: 2030-01-02T03 was absent"},
                                None),
                               ("agentId: a1b2c3d4\nlater agentId: f00d1234 (to resume)",
                                "f00d1234"),
                               ('{"agentId": "ab12cd34"}', "ab12cd34"),
                               ('{"content": [{"type": "text", "text": "agentId: ab12cd34"}]}',
                                "ab12cd34"),
                               ("agent_id: ab12@example", None),
                               ("agentId: worker1.example.org", None),
                               ("agentId: 20300102T030405", None)):
            with self.subTest(response=response):
                self.assertEqual(inhand.agent_of(response), want)


class Command(unittest.TestCase):
    def setUp(self):
        self.h = Home(self)
        self.bin = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.bin, ignore_errors=True)
        self.version("2.1.0 (Claude Code)")
        self.brief = brief.brief_dir(os.path.realpath(self.h.project), self.h.env)
        self.rows(GOOD)

    def transcript(self, helper, slug=None):
        """A helper's transcript where the harness keeps one for the session."""
        slug = slug or "".join(c if c.isalnum() else "-" for c in self.h.project)
        where = os.path.join(self.h.home, ".claude", "projects", slug, SESSION, "subagents")
        os.makedirs(where, exist_ok=True)
        path = os.path.join(where, "agent-%s.jsonl" % helper)
        open(path, "w").close()
        return path

    def version(self, words):
        path = os.path.join(self.bin, "claude")
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\necho '%s'\n" % words)
        os.chmod(path, stat.S_IRWXU)

    def rows(self, rows, stamp=True):
        for each in rows:
            if str(each.get("returned_agent") or "").isalnum():
                self.transcript(each["returned_agent"])
        if stamp:
            rows = [dict({"hook": HOOK, "session": SESSION}, **r) for r in rows]
        where = inhand.session_dir(self.brief, SESSION)
        os.makedirs(where, exist_ok=True)
        with open(os.path.join(where, "launches.json"), "w") as fh:
            json.dump(rows, fh)

    def run_tool(self, *args, **more):
        env = dict(self.h.env, CLAUDE_CODE_SESSION_ID=SESSION,
                   PATH=self.bin + os.pathsep + os.environ.get("PATH", ""), **more)
        return subprocess.run([sys.executable, "-B", os.path.join(HERE, "smoke.py")]
                              + list(args), cwd=self.h.project, env=env, capture_output=True,
                              text=True, timeout=60)


class CommandTest(Command):
    def test_a_pass_is_kept_and_stands_for_its_key(self):
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("no passing record stands", done.stdout)
        done = self.run_tool("check", "--since", T0)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(lines[-1], "smoke: ok")
        self.assertIn("the root beside smoke.py", lines[0])
        self.assertEqual(len(lines), 5)
        self.assertIn("h2 principal:fetcher s1-b1-r2-fetch, launched %s: start gave a1b2c3d4, "
                      "return named a1b2c3d4: found" % T1, lines[2])
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("a passing record stands for the current key (harness 2.1.0 (Claude "
                      "Code)", done.stdout)
        self.assertIn("session %s, since %s, checked" % (SESSION, T0), done.stdout)
        self.assertIn("two helpers of one kind among them", done.stdout)
        with open(os.path.join(self.h.state, smoke.FILE)) as fh:
            kept = json.load(fh)
        [record] = kept["records"].values()
        self.assertEqual((record["result"], record["standing"], record["launches"],
                          record["key"]["harness"], record["session"], record["since"]),
                         ("ok", True, 3, "2.1.0 (Claude Code)", SESSION, T0))
        # a new harness is a new key: nothing stands for it
        self.version("2.2.0 (Claude Code)")
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no passing record stands", done.stdout)

    def test_a_helper_s_transcript_not_found_fails_the_check(self):
        os.unlink(self.transcript(GOOD[2]["returned_agent"]))
        done = self.run_tool("check", "--since", T0)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("h3 principal:fetcher s1-b1-r3-fetch, launched %s: start gave e5f6a7b8, "
                      "return named e5f6a7b8: found, failed, its transcript is not found where "
                      "the lift looks: no transcript of helper e5f6a7b8 in session %s's "
                      "subagents" % (T2, SESSION), done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], "smoke: failed")

    def test_a_session_kept_under_another_project_s_directory_passes(self):
        """The main session's shell is given the project, and the harness keeps
        the session under a directory named otherwise: the check still finds
        each transcript by the session's id."""
        projects = os.path.join(self.h.home, ".claude", "projects")
        __import__("shutil").rmtree(projects)
        for each in GOOD:
            self.transcript(each["returned_agent"], slug="-work-worktrees-branch-one")
        done = self.run_tool("check", "--since", T0, CLAUDE_PROJECT_DIR=self.h.project)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stdout.splitlines()[-1], "smoke: ok")

    def test_failures(self):
        for bad, words in (
                (row(4, "principal:checker", T2, "a1b2c3d4"), "the return named no id"),
                (row(4, "principal:checker", T2, "a1b2c3d4", "none"), "'none' is no id"),
                (row(4, "principal:checker", T2, "a1b2c3d4", "f00dbabe"), "the two differ"),
                (dict(row(4, "principal:checker", T2, "a1b2c3d4", "a1b2c3d4"), kind=7),
                 "unreadable: its kind is not text")):
            with self.subTest(words=words):
                self.rows(GOOD[:2] + [bad])
                done = self.run_tool("check", "--since", T0)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(words, done.stdout)
                self.assertEqual(done.stdout.splitlines()[-1], "smoke: failed")
                done = self.run_tool("status")
                self.assertEqual(done.returncode, 1)
                self.assertIn("the last check for it failed", done.stdout)
                self.assertIn("not yet seen", done.stdout)

    def test_a_failure_after_a_pass_takes_its_place_and_is_marked_seen(self):
        self.assertEqual(self.run_tool("check", "--since", T0).returncode, 0)
        self.assertEqual(self.run_tool("status").returncode, 0)
        self.assertIn("nothing to mark seen", self.run_tool("seen", "--by", "s1").stderr)
        self.rows(GOOD + [row(4, "principal:grader", T2, "e5e5e5e5", "none")])
        self.assertEqual(self.run_tool("check", "--since", T0).returncode, 1)
        self.assertEqual(self.run_tool("status").returncode, 1)
        done = self.run_tool("seen", "--by", "s1")
        self.assertEqual(done.returncode, 0, done.stderr)
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 1)
        self.assertIn("failed and seen by s1 at", done.stdout)
        self.assertEqual(self.run_tool("seen", "--by", "a sentence").returncode, 1)

    def test_the_hook_stamps_each_row_with_its_hash_and_session(self):
        def hook(**call):
            call.update(session_id=SESSION, cwd=self.h.project)
            done = subprocess.run([sys.executable, "-B", os.path.join(
                os.path.dirname(HERE), "hooks", "inhand-log.py")],
                input=json.dumps(call).encode(), env=self.h.env, capture_output=True,
                timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.rows([], stamp=False)
        hook(hook_event_name="PreToolUse", tool_name="Agent",
             tool_input={"subagent_type": "principal:fetcher", "description": "s1-b1-r9-fetch"})
        hook(hook_event_name="SubagentStart", agent_type="principal:fetcher", agent_id="a9b8c7d6")
        hook(hook_event_name="PostToolUse", tool_name="Agent",
             tool_input={"subagent_type": "principal:fetcher", "description": "s1-b1-r9-fetch"},
             tool_response={"agentId": "a9b8c7d6"})
        with open(os.path.join(inhand.session_dir(self.brief, SESSION), "launches.json")) as fh:
            [got] = json.load(fh)
        self.assertEqual((got["hook"], got["session"], got["returned_agent"]),
                         (HOOK, SESSION, "a9b8c7d6"))

    def test_a_row_first_written_unstamped_never_takes_the_hash(self):
        from hypo import inhand as ih
        where = self.brief
        self.rows([dict(row(1, "principal:fetcher", T0), returned=None)], stamp=False)
        ih.started(where, SESSION, "principal:fetcher", "a9b8c7d6", T1, HOOK)
        with open(os.path.join(ih.session_dir(where, SESSION), "launches.json")) as fh:
            [got] = json.load(fh)
        self.assertEqual(got["hook"], "unstamped")
        self.assertNotIn("session", got)
        ih.returned(where, SESSION, "principal:fetcher", got["description"], "a9b8c7d6", T2,
                    "x" * 64)
        with open(os.path.join(ih.session_dir(where, SESSION), "launches.json")) as fh:
            self.assertEqual(json.load(fh)[0]["hook"], "unstamped")
        ih.stopped(where, SESSION, "a9b8c7d6", T3, HOOK)
        with open(os.path.join(ih.session_dir(where, SESSION), "launches.json")) as fh:
            self.assertEqual(json.load(fh)[0]["hook"], "unstamped")

    def test_unstamped_rows_fail(self):
        self.rows(GOOD, stamp=False)
        done = self.run_tool("check", "--since", T0)
        self.assertEqual(done.returncode, 1)
        self.assertIn("written by other hook code than the key's", done.stdout)

    def test_a_pass_after_an_unseen_failure_needs_its_window(self):
        bad = row(4, "principal:grader", T2, "e5e5e5e5", "none")
        self.rows(GOOD + [bad])
        self.assertEqual(self.run_tool("check", "--since", T0).returncode, 1)
        # the failing row is skipped by a later window: the pass does not stand
        self.rows(GOOD + [bad, row(5, "principal:grader", T3, "f6f6f6f6", "f6f6f6f6")])
        done = self.run_tool("check", "--since", T3)
        self.assertIn("a failed check from %s stands for this key, not yet seen" % T0,
                      done.stdout)
        self.assertEqual(self.run_tool("status").returncode, 1)
        # marked seen, a later pass stands
        self.rows(GOOD + [bad])
        self.assertEqual(self.run_tool("check", "--since", T0).returncode, 1)
        self.assertEqual(self.run_tool("seen", "--by", "s1").returncode, 0)
        self.rows(GOOD + [bad, row(5, "principal:grader", T3, "f6f6f6f6", "f6f6f6f6")])
        self.assertEqual(self.run_tool("check", "--since", T3).returncode, 0)
        self.assertEqual(self.run_tool("status").returncode, 0)

    def test_an_unseen_failure_is_kept_by_a_later_failure_and_a_later_pass(self):
        bad = row(4, "principal:grader", T2, "e5e5e5e5", "none")
        later = row(5, "principal:grader", T3, "f6f6f6f6", "f6f6f6f6")
        self.rows(GOOD + [bad, later])
        self.assertEqual(self.run_tool("check", "--since", T0, "--until", T2).returncode, 1)
        # a check over a window with no launch fails, and keeps the earlier failure
        self.assertEqual(self.run_tool("check", "--since", "2030-01-02T03:20:00Z", "--until",
                                       "2030-01-02T03:25:00Z").returncode, 1)
        done = self.run_tool("check", "--since", T3)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("a failed check from %s stands for this key, not yet seen" % T0,
                      done.stdout)
        # a pass that does not stand keeps it too
        done = self.run_tool("check", "--since", T3)
        self.assertIn("a failed check from %s stands" % T0, done.stdout)
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 1)
        self.assertIn("a failure from %s stands unseen" % T0, done.stdout)
        # seen clears it
        self.assertEqual(self.run_tool("seen", "--by", "s1").returncode, 0)
        self.assertEqual(self.run_tool("check", "--since", T3).returncode, 0)
        self.assertEqual(self.run_tool("status").returncode, 0)

    def test_a_partial_pass_never_clears_an_unseen_failure(self):
        bad = row(4, "principal:grader", T2, "e5e5e5e5", "none")
        self.rows(GOOD + [bad, row(5, "principal:grader", T3, "f6f6f6f6", "f6f6f6f6")])
        self.assertEqual(self.run_tool("check", "--since", T0, "--until", T2).returncode, 1)
        done = self.run_tool("check", "--since", T0, "--until", T1)
        self.assertIn("partial:", done.stdout)
        done = self.run_tool("check", "--since", T3)
        self.assertIn("a failed check from %s stands for this key, not yet seen" % T0,
                      done.stdout)
        self.assertEqual(self.run_tool("status").returncode, 1)

    def test_status_names_an_unseen_failure_of_other_code(self):
        self.rows(GOOD + [row(4, "principal:grader", T2, "e5e5e5e5", "none")])
        self.assertEqual(self.run_tool("check", "--since", T0).returncode, 1)
        self.version("2.2.0 (Claude Code)")
        self.rows(GOOD)
        self.assertEqual(self.run_tool("check", "--since", T0).returncode, 0)
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("1 failure(s) of other code (another harness or hook) stand unseen, the "
                      "earliest from %s: a note for the page, barring nothing" % T0, done.stdout)
        self.assertIn("a passing record stands for the current key", done.stdout)

    def test_a_partial_pass_does_not_stand(self):
        for args in (("--since", T0, "--until", T1), ("--job", "s1-b1-r1-seal",
                                                      "--job", "s1-b1-r2-fetch")):
            with self.subTest(args=args):
                done = self.run_tool("check", *args)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn("partial: 1 launch(es)", done.stdout)
                done = self.run_tool("status")
                self.assertEqual(done.returncode, 1)
                self.assertIn("is partial, it left out 1 launch(es)", done.stdout)

    def test_another_session_is_refused(self):
        done = self.run_tool("check", "--since", T0, "--session", "sess-b")
        self.assertEqual(done.returncode, 1)
        self.assertIn("is not the calling session's", done.stderr)
        self.assertEqual(self.run_tool("check", "--since", T0, "--session", SESSION).returncode,
                         0)
        env = dict(self.h.env, PATH=self.bin + os.pathsep + os.environ.get("PATH", ""))
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "smoke.py"), "check",
                               "--since", T0, "--session", SESSION], cwd=self.h.project,
                              env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertIn("calling session's id is not known", done.stderr)

    def test_nothing_read_fails_and_a_bad_call_is_refused(self):
        done = self.run_tool("check", "--since", T3)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout.splitlines()[-1], "smoke: failed")
        for args in (("check",), ("check", "--since", T0, "--job", "s1-b1-r1-seal"),
                     ("check", "--since", "now")):
            done = self.run_tool(*args)
            self.assertEqual(done.returncode, 1, args)
            self.assertIn("REFUSED:", done.stderr)

    def test_an_unknown_harness_keeps_no_standing_pass(self):
        with open(os.path.join(self.bin, "claude"), "w") as fh:
            fh.write("#!/bin/sh\nexit 3\n")
        done = self.run_tool("check", "--since", T0)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("could not be read: the result is kept as not standing", done.stdout)
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 1)
        self.assertIn("the harness's version could not be read", done.stdout)
        os.remove(os.path.join(self.bin, "claude"))
        env = dict(self.h.env, CLAUDE_CODE_SESSION_ID=SESSION, PATH=self.bin)
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "smoke.py"), "status"],
                              cwd=self.h.project, env=env, capture_output=True, text=True,
                              timeout=60)
        self.assertIn("harness unknown", done.stdout)
        self.assertEqual(done.returncode, 1)

    def test_a_pipe_in_place_of_the_record_never_hangs(self):
        os.mkfifo(os.path.join(self.h.state, smoke.FILE))
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 1)
        self.assertIn("not a regular file", done.stderr)


#: a run at `files`: each command, and what the tool printed before the store (`settled`)
STATUS_NONE = "smoke: no passing record stands for the current key (KEYED)\n"
SAID = "session sess-a, since %s, checked NOW, %%d launch(es)" % T0
GOLDEN = (
    (("status",), 1, STATUS_NONE, ""),
    (("seen", "--by", "s2"), 1, "", "REFUSED: no failed check stands unseen for the current key: nothing to mark seen\n"),
    (("check", "--since", T0), 0,
     "key: KEYED\n"
     "h1 principal:coordinator s1-b1-r1-seal, launched " + T0 + ": start gave c0ffee01, return named c0ffee01: found\n"
     "h2 principal:fetcher s1-b1-r2-fetch, launched " + T1 + ": start gave a1b2c3d4, return named a1b2c3d4: found\n"
     "h3 principal:fetcher s1-b1-r3-fetch, launched " + T2 + ": start gave e5f6a7b8, return named e5f6a7b8: found\n"
     "smoke: ok\n", ""),
    (("status",), 0, "smoke: a passing record stands for the current key (KEYED): %s; two helpers of one kind among "
     "them\n" % (SAID % 3), ""),
    (("check", "--since", T3), 1,
     "key: KEYED\nno launch was read: nothing is shown\nsmoke: failed\n", ""),
    (("seen", "--by", "s2"), 0, "smoke: the failed check for the current key marked seen by s2\n", ""),
    (("status",), 1, "smoke: no passing record stands for the current key (KEYED): the last check for it failed "
     "(session sess-a, since %s, checked NOW, 0 launch(es)); failed and seen by s2 at NOW\n" % T3, ""),
)


def settled(text):
    """What a run printed, less what differs from run to run and by the code hashed."""
    text = re.sub(r"harness [^;]*; files of .*?: hooks/[^)\n]*", "KEYED", text)
    return re.sub(r"(checked|at) 20[0-9T:-]+Z", r"\1 NOW", text)


class AtFilesTest(Command):
    """The words, the exits and the file as before the store."""

    def test_the_run_reads_as_before(self):
        got = []
        for args, *_ in GOLDEN:
            done = self.run_tool(*args)
            got.append((args, done.returncode, settled(done.stdout), settled(done.stderr)))
        self.maxDiff = None
        self.assertEqual(got, list(GOLDEN))
        with open(os.path.join(self.h.state, smoke.FILE)) as fh:
            text = fh.read()
        kept = json.loads(text)
        self.assertEqual(text, json.dumps(kept, indent=1, sort_keys=True) + "\n")


class AtStoreTest(Command):
    """The launches and the result by the record's flag."""

    def setUp(self):
        super().setUp()
        self.p = os.path.dirname(self.h.config)
        self.h.env["PRINCIPAL_HOME"] = self.p
        core.init(self.p)
        os.chmod(self.h.config, 0o600)
        self.at("store")
        with open(self.launches_file()) as fh:
            rows = json.load(fh)
        os.remove(self.launches_file())
        inhand_rows.session_put(kit.actor("sitting", SESSION), SESSION, {"launches": rows}, 0, home=self.p)

    def at(self, word, **carried):
        record.set_made_up(self.p, word, carried=dict({"smoke": [KEY], "launches": ["*"]}, **carried))

    def launches_file(self):
        return os.path.join(inhand.session_dir(self.brief, SESSION), "launches.json")

    def called(self, kind="sitting"):
        cid = journal.record_call({"session": SESSION, "kind": kind, "agent_id": None, "tool_use_id": "t",
                                   "agent_type": None, "command": "principal"}, home=self.p)
        return {"PRINCIPAL_CALL": cid}

    def row(self, key=KEY):
        c = core.open_store(self.p, "ro")
        self.addCleanup(c.close)
        return doc_rows.get(c, "smoke", key)

    def inside(self):
        return mock.patch.dict(os.environ, dict(self.h.env, **self.called()), clear=True)

    def file(self):
        return os.path.join(self.h.state, smoke.FILE)

    def no_file(self):
        self.assertEqual([n for n in os.listdir(self.h.state) if n.startswith("smoke")], [])

    def open_lines(self):
        return [x["state"] for x in journal.lines(home=self.p)]

    def test_carried_it_reads_and_keeps_in_the_table(self):
        for args, code, out, err in GOLDEN:
            done = self.run_tool(*args, **self.called())
            self.assertEqual((done.returncode, settled(done.stdout), settled(done.stderr)), (code, out, err), args)
        body, _ = self.row()
        (kept,) = body["records"].values()
        self.assertEqual((kept["result"], kept["seen"]["by"]), ("failed", "s2"))
        self.no_file()
        self.assertEqual(self.open_lines(), [])

    def test_not_carried_it_reads_and_keeps_its_file(self):
        self.at("store", smoke=["notebook:another#"])
        doc_rows.put(kit.actor("sitting"), "smoke", "notebook:another#", {"records": {"theirs": {"result": "ok"}}}, None,
                     home=self.p)
        self.assertEqual(self.run_tool("status").returncode, 1)
        self.assertEqual(self.run_tool("check", "--since", T0).returncode, 0)      # no call record: a file asks none
        self.assertEqual(self.run_tool("status").returncode, 0)
        with open(self.file()) as fh:
            self.assertEqual(len(json.load(fh)["records"]), 1)
        self.assertEqual(self.row("notebook:another#")[0], {"records": {"theirs": {"result": "ok"}}})

    def test_a_file_left_behind_is_not_read(self):
        with open(self.file(), "w") as fh:
            fh.write("not a record")
        self.assertEqual(self.run_tool("status").returncode, 1)
        self.assertEqual(self.run_tool("check", "--since", T0, **self.called()).returncode, 0)
        with open(self.file()) as fh:
            self.assertEqual(fh.read(), "not a record")

    def test_a_flip_while_the_lock_was_waited_for_writes_no_file(self):
        with self.inside(), mock.patch.object(smoke, "_kept_as", side_effect=[None, KEY]):
            smoke.keep(self.h.state, "d", {"result": "ok"})
        self.assertFalse(os.path.exists(self.file()))
        self.assertEqual(self.row()[0]["records"], {"d": {"result": "ok"}})

    def racing(self, times):
        """`doc_rows.read`, another write landing after each of the first ``times`` reads."""
        real, left = doc_rows.read, [times]

        def read(*args):
            got = real(*args)
            if left[0]:
                left[0] -= 1
                doc_rows.put(kit.actor("sitting", "other"), "smoke", KEY,
                             {"records": {"other%d" % left[0]: {"result": "ok"}}}, got and got[1], home=self.p)
            return got
        return mock.patch.object(doc_rows, "read", read)

    def test_another_write_between_is_read_again(self):
        with self.inside(), self.racing(2):
            smoke.keep(self.h.state, "d", {"result": "ok"})
        self.assertEqual(sorted(self.row()[0]["records"]), ["d", "other0"])
        self.assertEqual(self.open_lines(), [])

    def test_a_third_time_stops_with_three(self):
        with self.inside(), self.racing(3), self.assertRaises(roles.Stale):
            smoke.keep(self.h.state, "d", {"result": "ok"})
        self.assertEqual(sorted(self.row()[0]["records"]), ["other0"])
        self.assertEqual(self.open_lines(), ["stale"])
        with mock.patch.object(TOOL.smoke, "keep", side_effect=roles.Stale("x")), \
                mock.patch.object(TOOL.smoke, "harness_version", return_value="1"), self.inside(), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            os.environ["CLAUDE_CODE_SESSION_ID"] = SESSION
            here = os.getcwd()
            os.chdir(self.h.project)
            try:
                self.assertEqual(TOOL.main(["check", "--since", T0]), 3)
            finally:
                os.chdir(here)
        self.assertIn("the result was not kept", err.getvalue())

    def test_no_call_record_is_told_how(self):
        done = self.run_tool("check", "--since", T0)
        self.assertEqual(done.returncode, 1)
        self.assertIn("run it as `principal smoke", done.stderr)
        self.assertIsNone(self.row())
        self.no_file()

    def test_a_fault_stops_it_with_two(self):
        core.merge_state({"record": "files"}, self.p)
        for args in (("status",), ("check", "--since", T0), ("seen", "--by", "s2")):
            done = self.run_tool(*args, **self.called())
            self.assertEqual((done.returncode, done.stderr[:13]), (2, "RECORD-FAULT "), args)
        self.no_file()

    def test_a_store_gone_is_never_the_file(self):
        os.rename(paths.db(self.p), paths.db(self.p) + ".gone")
        with open(self.file(), "w") as fh:
            json.dump({"records": {}}, fh)
        self.assertEqual(self.run_tool("status").returncode, 2)

    def test_a_directory_of_no_project_stops(self):
        with self.inside(), self.assertRaises(record.RecordFault) as cm:
            smoke.load(self.h.tmp)
        self.assertEqual(cm.exception.why, "no-project")


if __name__ == "__main__":
    unittest.main()
