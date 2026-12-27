"""Who is the terminal: whose default home a home is held to, how a `ps` listing is read, and what a refusal says.
Made-up accounts, listings and homes.

Run: cd tools && python3 -m unittest test_store_session"""
import os
import pwd
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from store import roles, session  # noqa: E402

ME, OTHER, THIRD = 70001, 70002, 70003


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-session-")
        self.addCleanup(shutil.rmtree, self.tmp, True)


class T1Default(Temp):
    """The account ME has the real home; `owners` says who owns what a path leads to, `caller` who asks."""

    def setUp(self):
        super().setUp()
        self.real = os.path.join(self.tmp, "me", ".claude", "principal")
        self.home = os.path.join(self.tmp, "shared")
        os.makedirs(os.path.join(self.real, "store"))
        os.makedirs(self.home)
        open(os.path.join(self.real, "store", "principal.db"), "w").close()

    def guarded(self, caller, home=None, known=(ME, OTHER, THIRD), **owners):
        home = home or self.home
        by = {os.path.join(home, leaf): owners[k] for leaf, k in (("", "top"), ("store", "store"), ("store/principal.db", "db"))
              if k in owners}
        real_stat = os.stat

        def stat(path, *a, **kw):
            st = real_stat(path, *a, **kw)
            uid = by.get(path, by.get(str(path) + "/"))
            return st if uid is None else os.stat_result(st[:4] + (uid,) + st[5:])

        def account(uid):
            if uid not in known:
                raise KeyError(uid)
            return types.SimpleNamespace(pw_dir=os.path.join(self.tmp, {ME: "me", OTHER: "other", THIRD: "third"}[uid]))
        with mock.patch.object(os, "stat", stat), mock.patch.object(os, "getuid", return_value=caller), \
                mock.patch.object(pwd, "getpwuid", side_effect=account):
            return session.guarded(home, {})

    def link(self, leaf):
        os.makedirs(os.path.dirname(os.path.join(self.home, leaf)), exist_ok=True)
        os.symlink(os.path.join(self.real, leaf), os.path.join(self.home, leaf))

    def test_a_store_linked_from_another_account_s_directory_by_the_caller(self):
        self.link("store")
        self.assertTrue(self.guarded(ME, top=OTHER, store=OTHER, db=OTHER))

    def test_by_the_owner_of_the_store(self):
        self.link("store")
        self.assertTrue(self.guarded(THIRD, top=OTHER, store=ME, db=OTHER))

    def test_by_the_owner_of_the_database(self):
        self.link("store/principal.db")
        self.assertTrue(self.guarded(THIRD, top=OTHER, store=OTHER, db=ME))

    def test_by_the_owner_of_the_home(self):
        self.assertTrue(self.guarded(THIRD, home=self.real, top=ME, store=OTHER, db=OTHER))

    def test_an_account_that_cannot_be_told_is_held(self):
        self.assertTrue(self.guarded(ME, known=(ME,), top=OTHER))

    def test_a_home_that_shares_nothing_is_not(self):
        os.makedirs(os.path.join(self.home, "store"))
        self.assertFalse(self.guarded(ME, top=OTHER, store=ME))
        self.assertFalse(self.guarded(ME, home=os.path.join(self.tmp, "none")))


class T2Ps(unittest.TestCase):
    """A listing as `ps` pads it: the program's column to its widest."""

    def read(self, *procs, pad=True):
        procs = [(os.getpid(), 40, "/usr/bin/python3", "python3 x.py")] + list(procs)
        wide = max(len(p[2]) for p in procs) if pad else 0
        text = "".join("%7d %5d %s %s\n" % (pid, ppid, comm.ljust(wide), args) for pid, ppid, comm, args in procs)
        ps = session.PS(lambda *a, **kw: types.SimpleNamespace(returncode=0, stdout=text.encode()))
        ps.me()
        return ps

    APP = "/Users/u/Library/Application Support/Made Up/Contents/MacOS/Made Up"

    def test_a_program_s_path_with_blanks_is_whole(self):
        for longer in ((), [(30, 1, "/a/" + "long" * 30, "/a/long -x")]):       # the widest line, then a padded one
            p = self.read((40, 1, self.APP, self.APP + " --flag one"), *longer).get(40)
            self.assertEqual((p.name, p.exe, p.argv), ("Made Up", self.APP, [self.APP, "--flag", "one"]))

    def test_the_words_of_a_plain_program(self):
        p = self.read((40, 1, self.APP, self.APP), (30, 1, "-zsh", "-zsh")).get(os.getpid())
        self.assertEqual((p.name, p.exe, p.argv), ("python3", "/usr/bin/python3", ["python3", "x.py"]))

    def test_a_session_under_a_path_with_blanks(self):
        for exe, pad in (("/Users/u/Library/Application Support/Made Up/bin/claude", True), ("/Users/u/Application Support/bin/claude", False)):
            ps = self.read((40, 1, exe, exe + " --resume"), (30, 1, "-zsh", "-zsh"), pad=pad)
            self.assertIn("pid 40", session.why({}, ps) or "")

    def test_a_listing_with_no_common_column_is_split_by_blanks(self):
        ps = self.read((40, 30, "/usr/bin/login", "login -p"), (30, 1, "/bin/launch", "launch"), pad=False)
        self.assertEqual([ps.get(n).name for n in (40, 30)], ["login", "launch"])
        self.assertEqual(ps.get(40).argv, ["login", "-p"])


class T3Words(Temp):
    """What a refusal says."""

    def test_a_call_id_that_names_no_record_is_said(self):
        for home in (self.tmp, os.path.join(self.tmp, "none")):
            a = roles.resolve_actor({"PRINCIPAL_CALL": "c0123456789ab"}, stdin_tty=True, home=home)
            self.assertEqual((a.kind, a.terminal, a.why), (None, False, "the call id names no record"))
            with self.assertRaisesRegex(roles.Refused, "; the call id names no record$"):
                roles.require_read(a, "user")

    def test_a_record_of_calls_that_cannot_be_read(self):
        with mock.patch.object(roles.journal, "find_call", side_effect=ValueError):
            a = roles.resolve_actor({"PRINCIPAL_CALL": "c0123456789ab"}, stdin_tty=True, home=self.tmp)
        self.assertEqual((a.kind, a.why), (None, "the call id names no record"))

    def test_a_session_is_told_whose_act_it_is_and_no_way_round(self):
        said = session.words("pid 7 `claude` is Claude Code")
        self.assertIn("(pid 7 `claude` is Claude Code)", said)
        self.assertIn("the owner's own act, from a terminal no session started", said)
        self.assertNotIn("new terminal", said)
        self.assertNotIn("new login", said)


if __name__ == "__main__":
    unittest.main()
