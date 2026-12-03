"""smoke.py: the on-demand check that the hooks' record of an Agent call's
return names the helper its row's start named; its record kept by the key
of the harness's version and the hooks' code; and the hooks' reading of a
return that names no id."""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from hypo import brief, inhand, smoke
from test_board import Home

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


class VerdictTest(unittest.TestCase):
    def test_a_row_passes_only_on_an_id_matching_its_start(self):
        for r, ok, words in ((GOOD[1], True, "found"),
                             (row(1, "k", T0, "a1b2c3d4"), False, "named no id"),
                             (row(1, "k", T0, "a1b2c3d4", "none"), False, "'none' is no id"),
                             (row(1, "k", T0, "a1b2c3d4", "NULL"), False, "is no id"),
                             (row(1, "k", T0, "a1b2c3d4", "abcdefgh"), False, "is no id"),
                             (row(1, "k", T0, "a1b2c3d4", "f00dbabe"), False, "the two differ"),
                             (row(1, "k", T0, None, "a1b2c3d4"), False, "no start"),
                             (row(1, "k", T0, "a1b2c3d4", returned=False), False,
                              "has not come back")):
            with self.subTest(row=r):
                got, said = smoke.verdict(r)
                self.assertEqual(got, ok, said)
                self.assertIn(words, said)

    def test_the_window_and_the_jobs(self):
        rows, failed = smoke.chosen(GOOD, T1, T2)
        self.assertEqual([r["id"] for r in rows], ["h2", "h3"])
        self.assertEqual(failed, [])
        rows, failed = smoke.chosen(GOOD, jobs=("s1-b1-r1-seal", "s9-b9-r9-lead"))
        self.assertEqual([r["id"] for r in rows], ["h1"])
        self.assertIn("s9-b9-r9-lead: no launch", failed[0])
        ok, lines, pair = smoke.check(*smoke.chosen(GOOD, T0))
        self.assertTrue(ok)
        self.assertTrue(pair)
        ok, lines, pair = smoke.check(*smoke.chosen(GOOD, T3))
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
                                None)):
            with self.subTest(response=response):
                self.assertEqual(inhand.agent_of(response), want)


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.h = Home(self)
        self.bin = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.bin, ignore_errors=True)
        self.version("2.1.0 (Claude Code)")
        self.brief = brief.brief_dir(os.path.realpath(self.h.project), self.h.env)
        self.rows(GOOD)

    def version(self, words):
        path = os.path.join(self.bin, "claude")
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\necho '%s'\n" % words)
        os.chmod(path, stat.S_IRWXU)

    def rows(self, rows):
        where = inhand.session_dir(self.brief, SESSION)
        os.makedirs(where, exist_ok=True)
        with open(os.path.join(where, "launches.json"), "w") as fh:
            json.dump(rows, fh)

    def run_tool(self, *args):
        env = dict(self.h.env, CLAUDE_CODE_SESSION_ID=SESSION,
                   PATH=self.bin + os.pathsep + os.environ.get("PATH", ""))
        return subprocess.run([sys.executable, "-B", os.path.join(HERE, "smoke.py")]
                              + list(args), cwd=self.h.project, env=env, capture_output=True,
                              text=True, timeout=60)

    def test_a_pass_is_kept_and_stands_for_its_key(self):
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("no passing record stands", done.stdout)
        done = self.run_tool("check", "--since", T0)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(lines[-1], "smoke: ok")
        self.assertEqual(len(lines), 4)
        self.assertIn("h2 principal:fetcher s1-b1-r2-fetch, launched %s: start gave a1b2c3d4, "
                      "return named a1b2c3d4: found" % T1, lines[1])
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("a passing record stands for the current key (harness 2.1.0 (Claude "
                      "Code)", done.stdout)
        self.assertIn("two helpers of one kind among them", done.stdout)
        with open(os.path.join(self.h.state, smoke.FILE)) as fh:
            kept = json.load(fh)
        [record] = kept["records"].values()
        self.assertEqual((record["result"], record["launches"], record["key"]["harness"]),
                         ("ok", 3, "2.1.0 (Claude Code)"))
        # a new harness is a new key: nothing stands for it
        self.version("2.2.0 (Claude Code)")
        done = self.run_tool("status")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no passing record stands", done.stdout)

    def test_failures(self):
        for bad, words in (
                (row(4, "principal:checker", T2, "a1b2c3d4"), "the return named no id"),
                (row(4, "principal:checker", T2, "a1b2c3d4", "none"), "'none' is no id"),
                (row(4, "principal:checker", T2, "a1b2c3d4", "f00dbabe"), "the two differ")):
            with self.subTest(words=words):
                self.rows(GOOD[:2] + [bad])
                done = self.run_tool("check", "--since", T0)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(words, done.stdout)
                self.assertEqual(done.stdout.splitlines()[-1], "smoke: failed")
                done = self.run_tool("status")
                self.assertEqual(done.returncode, 1)
                self.assertIn("the last check for it failed", done.stdout)

    def test_a_failure_after_a_pass_takes_its_place(self):
        self.assertEqual(self.run_tool("check", "--job", "s1-b1-r1-seal").returncode, 0)
        self.assertEqual(self.run_tool("status").returncode, 0)
        self.assertIn("no two helpers of one kind", self.run_tool("status").stdout)
        self.rows([row(1, "principal:coordinator", T0, "c0ffee01", "none",
                       description="s1-b1-r1-seal")])
        self.assertEqual(self.run_tool("check", "--job", "s1-b1-r1-seal").returncode, 1)
        self.assertEqual(self.run_tool("status").returncode, 1)

    def test_nothing_read_fails_and_a_bad_call_is_refused(self):
        done = self.run_tool("check", "--since", T3)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout.splitlines()[-1], "smoke: failed")
        for args in (("check",), ("check", "--since", T0, "--job", "s1-b1-r1-seal"),
                     ("check", "--since", "now")):
            done = self.run_tool(*args)
            self.assertEqual(done.returncode, 1, args)
            self.assertIn("REFUSED:", done.stderr)

    def test_no_harness_reads_unknown(self):
        os.remove(os.path.join(self.bin, "claude"))
        env = dict(self.h.env, CLAUDE_CODE_SESSION_ID=SESSION, PATH=self.bin)
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "smoke.py"), "status"],
                              cwd=self.h.project, env=env, capture_output=True, text=True,
                              timeout=60)
        self.assertIn("harness unknown", done.stdout)


if __name__ == "__main__":
    unittest.main()
