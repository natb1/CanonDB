"""Whether the plugin copy running is at or after a commit: `reload.py
check`, run as a process over an invented repository, a copy that is a
checkout of it, copies laid out as the harness's plugin cache, a shallow
marketplace clone, and the session-start hook's record of a start."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from hypo import brief, reload

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.join(os.path.dirname(HERE), "hooks")
SESSION = "sess-r"


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@example.invalid",
               GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@example.invalid",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    done = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True,
                          env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@unittest.skipUnless(shutil.which("git"), "no git here")
class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        self.commits = []
        for n in range(3):
            with open(os.path.join(self.repo, "f"), "w") as fh:
                fh.write("%d\n" % n)
            git(self.repo, "add", "f")
            git(self.repo, "commit", "-q", "-m", "c%d" % n)
            self.commits.append(git(self.repo, "rev-parse", "HEAD"))
        # a side branch off the first commit, which no commit of main follows
        git(self.repo, "checkout", "-q", "-b", "side", self.commits[0])
        with open(os.path.join(self.repo, "g"), "w") as fh:
            fh.write("side\n")
        git(self.repo, "add", "g")
        git(self.repo, "commit", "-q", "-m", "side")
        self.side = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        self.elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(self.elsewhere)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith("GIT_") and k not in (
                        "CLAUDE_PROJECT_DIR", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID")}
        self.env["HOME"] = os.path.join(self.tmp, "home")

    def cached(self, commit, clone="full", url=None):
        """A copy laid out as the harness's cache lays one out, and the
        marketplace's clone beside it: whole, shallow, or none."""
        plugins = os.path.join(self.tmp, "plugins")
        root = os.path.join(plugins, "cache", "market", "principal", commit[:12])
        os.makedirs(root, exist_ok=True)
        market = os.path.join(plugins, "marketplaces", "market")
        if clone and not os.path.isdir(market):
            os.makedirs(os.path.dirname(market), exist_ok=True)
            source = "file://" + self.repo
            if clone == "shallow":
                git(self.tmp, "clone", "-q", "--depth", "1", source, market)
            else:
                git(self.tmp, "clone", "-q", source, market)
            if url:
                git(market, "remote", "set-url", "origin", url)
        return root

    def check(self, *args, code=0, cwd=None, env=None):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "reload.py"),
                               "check"] + list(args), cwd=cwd or self.elsewhere,
                              capture_output=True, text=True, timeout=300,
                              env=env or self.env)
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        return done


class CacheTest(Base):
    def test_the_same_commit_is_yes_with_no_repository(self):
        root = self.cached(self.commits[1], clone=None)
        said = self.check(self.commits[1], "--root", root).stdout.splitlines()
        self.assertEqual(said[0], "yes")
        self.assertIn("read from the name of the plugin cache's directory %s" % root, said[1])
        self.assertIn("is the copy the session loaded, so when the session started is not "
                      "asked", said[2])
        self.assertIn("It is the commit", said[3])

    def test_an_older_commit_is_yes_and_a_newer_no_by_a_whole_clone(self):
        root = self.cached(self.commits[1])
        said = self.check(self.commits[0], "--root", root).stdout
        self.assertTrue(said.startswith("yes\n"), said)
        self.assertIn("marketplaces/market, %s is an ancestor of %s"
                      % (self.commits[0][:12], self.commits[1][:12]), said)
        said = self.check(self.commits[2], "--root", root, code=1).stdout
        self.assertTrue(said.startswith("no\n"), said)
        self.assertTrue(self.check(self.side, "--root", root, code=1).stdout
                        .startswith("no\n"))

    def test_a_shallow_clone_is_passed_over_for_a_temporary_clone_of_its_remote(self):
        root = self.cached(self.commits[1], clone="shallow")
        market = os.path.join(self.tmp, "plugins", "marketplaces", "market")
        before = git(market, "rev-parse", "HEAD"), sorted(os.listdir(market))
        said = self.check(self.commits[0], "--root", root).stdout
        self.assertTrue(said.startswith("yes\n"), said)
        self.assertIn("is shallow, its history cut, and is passed over", said)
        self.assertIn("A temporary clone of file://%s was made and removed after" % self.repo,
                      said)
        said = self.check(self.commits[2], "--root", root, code=1).stdout
        self.assertTrue(said.startswith("no\n"), said)
        # the marketplace's clone is left as it was, and still shallow
        self.assertEqual((git(market, "rev-parse", "HEAD"), sorted(os.listdir(market))),
                         before)
        self.assertEqual(git(market, "rev-parse", "--is-shallow-repository"), "true")
        # with no fetch, a shallow clone alone cannot tell, and says so
        done = self.check(self.commits[0], "--root", root, "--no-fetch", code=2)
        self.assertIn("cannot be told", done.stderr)

    def test_a_clone_that_fails_is_a_refusal_never_a_no(self):
        root = self.cached(self.commits[1], clone="shallow",
                           url="file://" + os.path.join(self.tmp, "gone"))
        done = self.check(self.commits[0], "--root", root, code=2)
        self.assertEqual(done.stdout, "")
        self.assertIn("could not be made", done.stderr)
        self.assertIn("tried:", done.stderr)

    def test_a_named_or_standing_repository_is_asked_before_any_clone(self):
        root = self.cached(self.commits[1], clone=None)
        self.assertIn("cannot be told", self.check(self.commits[0], "--root", root,
                                                   code=2).stderr)
        self.assertTrue(self.check(self.commits[0], "--root", root, "--repo", self.repo)
                        .stdout.startswith("yes\n"))
        self.assertTrue(self.check(self.commits[0], "--root", root, cwd=self.repo)
                        .stdout.startswith("yes\n"))
        self.assertIn("does not hold", self.check("ab" * 20, "--root", root, "--repo",
                                                  self.repo, code=2).stderr)

    def test_a_redirecting_git_variable_is_taken_out(self):
        root = self.cached(self.commits[1], clone=None)
        env = dict(self.env, GIT_DIR=os.path.join(self.repo, ".git"),
                   GIT_WORK_TREE=self.repo)
        said = self.check(self.commits[1], "--root", root, env=env).stdout
        self.assertIn("the name of the plugin cache's directory", said)
        plain = os.path.join(self.tmp, "copy")
        os.makedirs(plain)
        self.assertIn("neither a git checkout", self.check(self.commits[1], "--root", plain,
                                                          env=env, code=2).stderr)


class LayoutTest(Base):
    def test_a_name_of_twelve_hex_outside_the_cache_is_no_cache_copy(self):
        root = os.path.join(self.tmp, "elsewhere", "copies", self.commits[1][:12])
        os.makedirs(root)
        self.assertIn("neither a git checkout nor a directory of the plugin cache",
                      self.check(self.commits[1], "--root", root, code=2).stderr)

    def test_only_a_whole_commit_id_is_asked(self):
        root = self.cached(self.commits[1], clone=None)
        for bad in (self.commits[1][:7], self.commits[1][:12], "g" * 40, "not-a-commit"):
            with self.subTest(bad=bad):
                self.assertIn("is not a commit's whole id",
                              self.check(bad, "--root", root, code=2).stderr)
        self.check("--root", root, code=2)
        self.check(self.commits[0], "--current", "x", "--root", root, code=2)
        self.assertIn("is not a git checkout",
                      self.check(self.commits[0], "--root", root, "--repo", self.elsewhere,
                                 code=2).stderr)

    def test_the_tool_s_own_copy_is_asked_by_default(self):
        self.assertEqual(reload.plugin_root(), os.path.dirname(os.path.realpath(HERE)))


class CheckoutTest(Base):
    """A checkout answers only for a session recorded as starting from it
    after the action was put."""

    PUT = "2030-01-02T03:04:05Z"

    def setUp(self):
        super().setUp()
        self.root = os.path.join(self.tmp, "checkout")
        git(self.repo, "worktree", "add", "-q", "--detach", self.root, self.commits[1])
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "x"}, fh)
        self.env["CLAUDE_CODE_SESSION_ID"] = SESSION

    def started(self, at, root=None, head=True):
        where = os.path.join(brief.brief_dir(os.path.realpath(self.project), self.env),
                             "sessions", SESSION)
        os.makedirs(where, exist_ok=True)
        made = {"at": at, "source": "startup", "root": os.path.realpath(root or self.root)}
        if head:
            made["head"] = self.commits[1] if head is True else head
        with open(os.path.join(where, reload.STARTED), "w") as fh:
            json.dump(made, fh)

    def ask(self, commit, *more, code=0):
        return self.check(commit, "--root", self.root, *more, code=code, cwd=self.project)

    def test_no_put_at_or_no_start_recorded_cannot_tell(self):
        self.assertIn("--put-at", self.ask(self.commits[0], code=2).stderr)
        self.assertIn("no start of this session", self.ask(self.commits[0], "--put-at",
                                                           self.PUT, code=2).stderr)
        self.started("2030-01-02T04:00:00Z", root=self.elsewhere)
        self.assertIn("no start of this session", self.ask(self.commits[0], "--put-at",
                                                           self.PUT, code=2).stderr)

    def test_a_session_that_loaded_before_the_action_was_put_cannot_tell(self):
        self.started("2030-01-02T03:00:00Z")
        self.assertIn("loaded its plugin at 2030-01-02T03:00:00Z, before the action was put",
                      self.ask(self.commits[1], "--put-at", self.PUT, code=2).stderr)

    def test_a_session_started_after_reads_the_head(self):
        self.started("2030-01-02T05:00:00+01:00")
        said = self.ask(self.commits[0], "--put-at", self.PUT).stdout
        self.assertTrue(said.startswith("yes\n"), said)
        self.assertIn("read from the start of this session from the checkout %s"
                      % os.path.realpath(self.root), said)
        self.assertIn("after the action was put", said)
        self.assertIn("the live HEAD is not read", said)
        self.assertTrue(self.ask(self.commits[2], "--put-at", self.PUT, code=1).stdout
                        .startswith("no\n"))

    def test_the_card_gives_the_commit_and_put_at(self):
        self.started("2030-01-02T04:00:00Z")
        card = os.path.join(self.tmp, "current.json")
        with open(card, "w") as fh:
            json.dump({"data": {"next": {"kind": "work", "prompt": "Reload the plugin.",
                                         "reload": self.commits[0], "put_at": self.PUT}}}, fh)
        self.assertTrue(self.check("--current", card, "--root", self.root, cwd=self.project)
                        .stdout.startswith("yes\n"))
        with open(card, "w") as fh:
            json.dump({"next": {"kind": "work", "prompt": "Water the plants."}}, fh)
        self.assertIn("asks for no reload", self.check("--current", card, "--root", self.root,
                                                       cwd=self.project, code=2).stderr)
        with open(card, "w") as fh:
            fh.write("{")
        self.assertIn("cannot be read as JSON", self.check("--current", card, "--root",
                                                           self.root, code=2).stderr)


class MovedHeadTest(CheckoutTest):
    def test_a_head_moved_under_the_session_is_not_what_it_runs(self):
        # the session loaded commit 0; the checkout has since moved to commit 1
        self.started("2030-01-02T04:00:00Z", head=self.commits[0])
        said = self.ask(self.commits[1], "--put-at", self.PUT, code=1).stdout
        self.assertTrue(said.startswith("no\n"), said)
        self.assertIn("The copy running is %s" % self.commits[0], said)
        self.started("2030-01-02T04:00:00Z", head=False)
        self.assertIn("recorded no commit", self.ask(self.commits[1], "--put-at", self.PUT,
                                                     code=2).stderr)


class KillTest(Base):
    def test_an_ended_tool_kills_its_clone_and_removes_the_directory(self):
        """A git that hangs on clone, named first on the PATH; the tool ended
        by SIGTERM kills its group and removes the temporary directory."""
        import signal
        import time
        root = self.cached(self.commits[1], clone="shallow")
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        said = os.path.join(self.tmp, "said")
        real = shutil.which("git")
        with open(os.path.join(bin_dir, "git"), "w") as fh:
            fh.write("#!/bin/sh\n"
                     'case " $* " in *" clone "*)\n'
                     '  for a in "$@"; do last="$a"; done\n'
                     '  mkdir -p "$last"\n'
                     '  echo "$$ $last" > %s.tmp && mv %s.tmp %s\n'
                     '  exec sleep 120;;\n'
                     'esac\n'
                     'exec %s "$@"\n' % (said, said, said, real))
        os.chmod(os.path.join(bin_dir, "git"), 0o755)
        env = dict(self.env, PATH=bin_dir + os.pathsep + self.env.get("PATH", ""))
        proc = subprocess.Popen([sys.executable, "-B", os.path.join(HERE, "reload.py"),
                                 "check", self.commits[0], "--root", root],
                                cwd=self.elsewhere, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        until = time.monotonic() + 60
        while not os.path.exists(said) and time.monotonic() < until:
            time.sleep(0.05)
        with open(said) as fh:
            pid, bare = fh.read().split()
        self.assertTrue(os.path.isdir(bare))
        proc.send_signal(signal.SIGTERM)
        out, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 128 + signal.SIGTERM, err)
        self.assertFalse(os.path.exists(os.path.dirname(bare)))
        time.sleep(0.2)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid), 0)

    def test_the_url_follows_a_double_dash(self):
        import inspect
        self.assertIn('"--", url, bare', inspect.getsource(reload._clone))
        self.assertEqual(reload.CLONE_TIMEOUT, 60)


class HeadTest(Base):
    def test_the_head_is_read_in_one_call_within_its_limit(self):
        from unittest import mock
        root = os.path.join(self.tmp, "checkout")
        git(self.repo, "worktree", "add", "-q", "--detach", root, self.commits[1])
        self.assertEqual(reload.head_of(root, reload.HOOK_TIMEOUT), self.commits[1])
        self.assertLessEqual(reload.HOOK_TIMEOUT, 5)
        self.assertIsNone(reload.head_of(os.path.join(root, "sub-not-there")))
        self.assertIsNone(reload.head_of(self.elsewhere))
        calls = []
        real = subprocess.run

        def counted(*args, **kw):
            calls.append(kw.get("timeout"))
            return real(*args, **kw)
        with mock.patch.object(reload.subprocess, "run", counted):
            reload.head_of(root, reload.HOOK_TIMEOUT)
        self.assertEqual(calls, [reload.HOOK_TIMEOUT])
        # a git that does not answer in time gives no head, and the hook still records
        with mock.patch.object(reload.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("git", 3)):
            self.assertIsNone(reload.head_of(root, reload.HOOK_TIMEOUT))


class StartRecordTest(Base):
    def test_the_session_start_hook_records_a_start_and_not_a_compaction(self):
        project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(project, ".principal"))
        with open(os.path.join(project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "x"}, fh)
        where = os.path.join(brief.brief_dir(os.path.realpath(project), self.env),
                             "sessions", "sess-h", reload.STARTED)

        def start(source):
            call = {"hook_event_name": "SessionStart", "source": source,
                    "session_id": "sess-h", "cwd": project}
            done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS,
                                                                      "brief-session.py"),
                                   "inhand"], input=json.dumps(call).encode(),
                                  capture_output=True, env=self.env, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)

        start("compact")
        start("clear")
        self.assertFalse(os.path.exists(where))
        start("resume")
        with open(where) as fh:
            got = json.load(fh)
        root = os.path.dirname(os.path.realpath(HERE))
        self.assertEqual((got["source"], got["root"]), ("resume", root))
        self.assertEqual(got.get("head"), reload.head_of(root))
        # a git that cannot answer: the start is recorded all the same, with no head
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, "git"), "w") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(bin_dir, "git"), 0o755)
        self.env["PATH"] = bin_dir + os.pathsep + self.env.get("PATH", "")
        os.remove(where)
        start("startup")
        with open(where) as fh:
            got = json.load(fh)
        self.assertEqual(got["source"], "startup")
        self.assertNotIn("head", got)
        self.assertIsNotNone(reload._when(got["at"]))


def local(*parts):
    """An invented moment of this machine's local time, aware."""
    import datetime
    return datetime.datetime(*parts).astimezone()


#: an invented Rule: a morning bell with one item of the principal's and one
#: the session runs, and an evening bell
RULE = {"day_start": "04:00", "bells": [
    {"time": "09:00", "name": "Morning",
     "office": ["Stretch", {"label": "Plan", "by": "session"}]},
    {"time": "18:00", "name": "Evening", "office": ["Review the day"]}]}


def reload_card(put, commit="a" * 40):
    return {"next": {"kind": "work", "prompt": "Reload the plugin.", "reload": commit,
                     "put_at": put.isoformat()}, "updated": put.isoformat()}


class ResolutionTest(unittest.TestCase):
    """On a yes, the writes the reload owes: resolved_at the clock only,
    clear.json only where no office the action carried is unresolved."""

    def test_resolve_then_clear_where_no_office_is_carried(self):
        from hypo import card
        now = local(2030, 1, 2, 8, 40)
        files, said = reload.resolution(reload_card(local(2030, 1, 2, 8, 30)), now, RULE, {})
        at = card.clock_text(now)
        self.assertEqual(files[reload.RESOLVE], {"next": {"resolved_at": at}, "updated": at})
        self.assertEqual(files[reload.CLEAR]["updated"], at)
        self.assertEqual(set(files[reload.CLEAR]["next"]), {"kind", "prompt", "reload"})
        for write in files.values():
            self.assertEqual(card.check(write, now), [])
        self.assertTrue(said[0].startswith("written: resolve.json"), said)
        self.assertTrue(said[1].startswith("written: clear.json"), said)

    def test_no_clear_while_a_carried_office_is_unresolved(self):
        now = local(2030, 1, 2, 9, 20)
        put = local(2030, 1, 2, 8, 50)
        files, said = reload.resolution(reload_card(put), now, RULE, {})
        self.assertEqual(list(files), [reload.RESOLVE])
        self.assertIn("not written: clear.json: the action carried the 09:00 bell, with 1 "
                      "item(s)", said[1])
        # the item done: the office it carried is resolved, and the clear is made
        files, said = reload.resolution(reload_card(put), now, RULE,
                                        {"bell-0900-stretch": now.isoformat()})
        self.assertIn(reload.CLEAR, files)
        # no Rule given: no clear, and why
        files, said = reload.resolution(reload_card(put), now)
        self.assertEqual(list(files), [reload.RESOLVE])
        self.assertIn("no Rule was given", said[1])

    def test_nothing_where_the_clock_is_before_put_at_or_resolved_at_stands(self):
        now = local(2030, 1, 2, 8, 40)
        files, said = reload.resolution(reload_card(local(2030, 1, 2, 8, 45)), now, RULE)
        self.assertEqual(files, {})
        self.assertIn("is before the action's put_at", said[0])
        c = reload_card(local(2030, 1, 2, 8, 30))
        c["next"]["resolved_at"] = local(2030, 1, 2, 8, 35).isoformat()
        files, said = reload.resolution(c, now, RULE)
        self.assertEqual(files, {})
        self.assertIn("already stands", said[0])


class WriteTest(Base):
    def test_a_yes_writes_the_two_files_and_a_no_none(self):
        root = self.cached(self.commits[1], clone=None)
        out = os.path.join(self.tmp, "speaker")
        os.makedirs(out)
        put, now = local(2030, 1, 2, 8, 30), local(2030, 1, 2, 8, 40)
        card_path, rule_path = os.path.join(self.tmp, "current.json"), \
            os.path.join(self.tmp, "rule.json")
        with open(card_path, "w") as fh:
            json.dump({"data": reload_card(put, self.commits[1])}, fh)
        with open(rule_path, "w") as fh:
            json.dump({"data": RULE}, fh)
        with open(os.path.join(out, reload.CLEAR), "w") as fh:
            fh.write("{}")
        said = self.check("--current", card_path, "--root", root, "--write", out,
                          "--rule", rule_path, "--now", now.isoformat())
        self.assertIn("removed: ", said.stderr)
        self.assertIn("written: resolve.json", said.stdout)
        for name in (reload.RESOLVE, reload.CLEAR):
            with open(os.path.join(out, name)) as fh:
                self.assertEqual(json.load(fh)["updated"], now.replace(microsecond=0)
                                 .isoformat())
        # --write needs the card
        self.assertIn("--write needs the card", self.check(
            self.commits[1], "--root", root, "--write", out, code=2).stderr)
        # a no writes nothing
        os.remove(os.path.join(out, reload.RESOLVE))
        os.remove(os.path.join(out, reload.CLEAR))
        with open(card_path, "w") as fh:
            json.dump(reload_card(put, self.commits[2]), fh)
        root0 = self.cached(self.commits[0], clone=None)
        self.check("--current", card_path, "--root", root0, "--write", out, "--no-fetch",
                   code=2)
        self.assertEqual(os.listdir(out), [])

    def test_marks_of_another_day_and_a_clock_without_offset_are_refused(self):
        root = self.cached(self.commits[1], clone=None)
        out = os.path.join(self.tmp, "speaker")
        os.makedirs(out)
        put, now = local(2030, 1, 2, 8, 30), local(2030, 1, 2, 8, 40)
        card_path, rule_path = os.path.join(self.tmp, "current.json"), \
            os.path.join(self.tmp, "rule.json")
        with open(card_path, "w") as fh:
            json.dump({"data": reload_card(put, self.commits[1])}, fh)
        with open(rule_path, "w") as fh:
            json.dump({"data": RULE}, fh)
        paths = {}
        for day in ("2030-01-01", "2030-01-02"):
            paths[day] = os.path.join(self.tmp, "ticks-%s.json" % day)
            with open(paths[day], "w") as fh:
                json.dump({"data": {}}, fh)
        base = ["--current", card_path, "--root", root, "--write", out, "--no-fetch"]
        said = self.check(*base, "--rule", rule_path, "--ticks", paths["2030-01-01"],
                          "--now", now.isoformat(), code=2)
        self.assertIn("are the marks of 2030-01-01, and the Rule day at the clock is "
                      "2030-01-02", said.stderr)
        self.assertEqual(os.listdir(out), [])
        said = self.check(*base, "--ticks", paths["2030-01-02"], "--now", now.isoformat(),
                          code=2)
        self.assertIn("--ticks needs --rule", said.stderr)
        said = self.check(*base, "--rule", rule_path, "--now", "2030-01-02T08:40:00", code=2)
        self.assertIn("REFUSED: --now: 2030-01-02T08:40:00 is not an ISO time with its offset",
                      said.stderr)
        self.assertNotIn("Traceback", said.stderr)
        # the marks of the Rule day at the clock are taken
        said = self.check(*base, "--rule", rule_path, "--ticks", paths["2030-01-02"],
                          "--now", now.isoformat())
        self.assertIn("written: resolve.json", said.stdout)


if __name__ == "__main__":
    unittest.main()
