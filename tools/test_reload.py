"""Whether the plugin copy running is at or after a commit: `reload.py
check`, run as a process over an invented repository, a copy that is a
checkout of it, and copies laid out as the harness's plugin cache."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from hypo import reload

HERE = os.path.dirname(os.path.abspath(__file__))


def git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@example.invalid",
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

    def cached(self, commit, marketplace=True):
        """A copy laid out as the harness's cache lays one out, and the
        marketplace's clone beside it where asked."""
        plugins = os.path.join(self.tmp, "plugins")
        root = os.path.join(plugins, "cache", "market", "principal", commit[:12])
        os.makedirs(root, exist_ok=True)
        if marketplace and not os.path.isdir(os.path.join(plugins, "marketplaces", "market")):
            os.makedirs(os.path.join(plugins, "marketplaces"), exist_ok=True)
            git(self.tmp, "clone", "-q", self.repo, os.path.join(plugins, "marketplaces",
                                                                  "market"))
        return root

    def check(self, *args, code=0, cwd=None):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "reload.py"),
                               "check"] + list(args), cwd=cwd or self.elsewhere,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        return done


class CacheTest(Base):
    def test_the_same_commit_is_yes_with_no_repository(self):
        root = self.cached(self.commits[1], marketplace=False)
        said = self.check(self.commits[1][:7], "--root", root).stdout.splitlines()
        self.assertEqual(said[0], "yes")
        self.assertIn("read from the name of the plugin cache's directory %s" % root, said[1])
        self.assertIn("It is the commit", said[2])

    def test_an_older_commit_is_yes_and_a_newer_no_by_the_marketplace_s_clone(self):
        root = self.cached(self.commits[1])
        said = self.check(self.commits[0], "--root", root).stdout
        self.assertTrue(said.startswith("yes\n"), said)
        self.assertIn("marketplaces/market, %s is an ancestor of %s"
                      % (self.commits[0][:12], self.commits[1][:12]), said)
        said = self.check(self.commits[2], "--root", root, code=1).stdout
        self.assertTrue(said.startswith("no\n"), said)
        self.assertIn("is not an ancestor", said)
        # a commit on another branch is not before the copy running
        self.assertTrue(self.check(self.side, "--root", root, code=1).stdout
                        .startswith("no\n"))

    def test_no_repository_holding_both_cannot_tell(self):
        root = self.cached(self.commits[1], marketplace=False)
        done = self.check(self.commits[0], "--root", root, code=2)
        self.assertEqual(done.stdout, "")
        self.assertIn("REFUSED:", done.stderr)
        self.assertIn("cannot be told", done.stderr)
        # a repository named holds both
        self.assertTrue(self.check(self.commits[0], "--root", root, "--repo", self.repo)
                        .stdout.startswith("yes\n"))
        # and the checkout the shell stands in is asked too
        self.assertTrue(self.check(self.commits[0], "--root", root, cwd=self.repo)
                        .stdout.startswith("yes\n"))
        # a commit fetched nowhere cannot be told
        self.assertIn("does not hold", self.check("abcdef1", "--root", root, "--repo",
                                                  self.repo, code=2).stderr)


class CheckoutTest(Base):
    def test_a_checkout_is_read_by_its_head(self):
        root = os.path.join(self.tmp, "checkout")
        git(self.repo, "worktree", "add", "-q", "--detach", root, self.commits[1])
        said = self.check(self.commits[0], "--root", root).stdout
        self.assertTrue(said.startswith("yes\n"), said)
        self.assertIn("read from the checkout's HEAD at %s" % os.path.realpath(root), said)
        self.assertTrue(self.check(self.commits[2], "--root", root, code=1).stdout
                        .startswith("no\n"))

    def test_a_root_that_is_neither_cannot_tell(self):
        root = os.path.join(self.tmp, "copy")
        os.makedirs(root)
        self.assertIn("neither a git checkout nor a directory of the plugin cache",
                      self.check(self.commits[0], "--root", root, code=2).stderr)

    def test_the_tool_s_own_copy_is_asked_by_default(self):
        self.assertEqual(reload.plugin_root(), os.path.dirname(os.path.realpath(HERE)))


class CardTest(Base):
    def test_the_commit_is_read_from_the_card(self):
        root = self.cached(self.commits[1])
        card = os.path.join(self.tmp, "current.json")
        with open(card, "w") as fh:
            json.dump({"data": {"next": {"kind": "work", "prompt": "Reload the plugin.",
                                         "reload": self.commits[0]}}}, fh)
        self.assertTrue(self.check("--current", card, "--root", root).stdout
                        .startswith("yes\n"))
        with open(card, "w") as fh:
            json.dump({"next": {"kind": "work", "prompt": "Water the plants."}}, fh)
        self.assertIn("asks for no reload",
                      self.check("--current", card, "--root", root, code=2).stderr)
        with open(card, "w") as fh:
            fh.write("{")
        self.assertIn("cannot be read as JSON",
                      self.check("--current", card, "--root", root, code=2).stderr)

    def test_a_commit_and_a_card_both_or_neither_and_a_bad_id_are_refused(self):
        root = self.cached(self.commits[1], marketplace=False)
        self.check("--root", root, code=2)
        self.check(self.commits[0], "--current", "x", "--root", root, code=2)
        for bad in ("abc", "not-a-commit", "g" * 12):
            with self.subTest(bad=bad):
                self.assertIn("is not a commit's id",
                              self.check(bad, "--root", root, code=2).stderr)
        self.assertIn("is not a git checkout",
                      self.check(self.commits[0], "--root", root, "--repo", self.elsewhere,
                                 code=2).stderr)


if __name__ == "__main__":
    unittest.main()
