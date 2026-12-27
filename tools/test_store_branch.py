"""Which record a checkout is on (store/branch.py): each row of the table, with the rows above it made false.

Made-up data, temporary homes. Run: cd tools && python3 -m unittest test_store_branch"""
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_record as made  # noqa: E402
from hypo import record  # noqa: E402
from store import branch, cli, core, paths, switch  # noqa: E402
from store.roles import Actor  # noqa: E402

DOC, DOC2, FID = made.DOC, made.DOC2, made.FID
FIELDS = {"branch", "ok", "store", "key", "key_frozen", "fault", "exit", "said"}
FROZEN = {"docs_frozen": DOC, "freeze_id": FID}


class Base(made.Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.cwd)

    def where(self, word, code, **more):
        got = branch.where(home=self.h, cwd=self.cwd)
        self.assertEqual(set(got), FIELDS)
        self.assertEqual((got["branch"], got["exit"]), (word, code), got)
        self.assertEqual({k: got[k] for k in more}, more)
        self.assertEqual(got["said"] is None, code == 0)
        if code:
            self.assertTrue(got["said"].startswith("STORE-FAIL "), got["said"])
        for private in (DOC, DOC2, self.tmp):
            self.assertNotIn(private, json.dumps(got))
        return got

    def sicken(self):
        """The space is too small: the store reads as it did, and is not well."""
        p = mock.patch.object(core, "_free", lambda home=None: 1)
        p.start()
        self.addCleanup(p.stop)


class Rows(Base):
    def test_untold(self):
        self.init()
        self.key(artifact=DOC2, frozen=True)
        self.both(record="store", **FROZEN)
        self.state(record="files")                     # `other`, `store` and `moving` hold for one place or the other
        got = self.where("untold", 2, ok=False, store=True, key=None, key_frozen=True)
        self.assertTrue(got["fault"].startswith("RECORD-FAULT differs"))
        self.assertEqual(got["said"], "STORE-FAIL " + got["fault"])

    def test_untold_state_lost_and_store_gone(self):
        self.init()
        self.both(record="store", **FROZEN)
        os.rename(paths.state_json(self.h), os.path.join(self.tmp, "aside.json"))
        self.assertIn("state-lost", self.where("untold", 2, ok=False, store=True)["said"])
        os.rename(os.path.join(self.tmp, "aside.json"), paths.state_json(self.h))
        self.lose_store()
        self.assertIn("store-gone", self.where("untold", 2, ok=False, store=False)["said"])

    def test_untold_by_the_key(self):
        self.init()
        self.both(record="store", **FROZEN)
        self.key(artifact=DOC, frozen="yes")
        self.assertIn("bad-value", self.where("untold", 2, ok=True, store=True, key_frozen=None)["fault"])
        with open(os.path.join(self.cwd, ".principal", "notebook.json"), "w") as fh:
            fh.write("{half")
        self.where("untold", 2, ok=True, key=None, key_frozen=None)

    def test_untold_in_a_directory_that_is_gone(self):
        self.init()
        os.chdir(os.path.join(self.tmp))
        os.mkdir("lost")
        os.chdir("lost")
        os.rmdir(os.path.join(self.tmp, "lost"))
        got = branch.where(home=self.h, cwd=None)
        self.assertEqual((got["branch"], got["exit"]), ("untold", 2))
        self.assertIn("no-directory", got["said"])

    def test_it_never_raises(self):
        self.init()
        with mock.patch.object(record, "read", side_effect=RuntimeError(DOC)):
            self.where("untold", 2, fault="RECORD-FAULT untold: RuntimeError")
        with mock.patch.object(core, "health", side_effect=RuntimeError("made up")):
            self.where("files", 2, ok=False)

    def test_other_comes_before_the_store(self):
        self.init()
        self.key(artifact=DOC2, frozen=True)
        for rec in ("store", "files"):                 # else `store`, `moving`
            self.both(record=rec, **FROZEN)
            self.where("other", 0, ok=True, store=True, key="other", key_frozen=True, fault=None)

    def test_other_with_no_store(self):
        self.key(artifact=DOC2)
        self.state(**FROZEN)                           # else `elsewhere`
        self.assertIn("no store here", self.where("other", 2, ok=False, store=False, key="other")["said"])
        self.state(record="store", store_id="made-up", host="another-made-up")
        self.where("other", 2, store=False, key="other")

    def test_store(self):
        self.init()
        for kw in ({}, {"artifact": DOC}, {"artifact": DOC, "frozen": True}):      # frozen: `moving`; not: `key-left`
            self.key(**kw)
            self.both(record="store", **FROZEN)
            self.where("store", 0, ok=True, store=True, key="same" if kw else "none", fault=None)
        self.both(docs_frozen=..., freeze_id=...)
        self.where("store", 0, key=None, key_frozen=True)

    def test_the_other_address_of_the_frozen_document_is_the_same(self):
        long, short = "f0e1d2c3-aaaa-4bbb-8ccc-0000000000aa", "WkDgykNX5Knm7Hzv1BMgxy"
        self.init()
        for kept, named in ((long, short), (short, long), (long, "https://example.invalid/artifact/A-title-" + short)):
            self.both(record="store", docs_frozen=kept, freeze_id=FID)
            self.key(artifact=named)
            self.where("store", 0, ok=True, key="same")

    def test_elsewhere_by_the_record(self):
        self.init()
        self.both(record="store", **FROZEN)
        self.state(host="another-made-up")
        self.key(artifact=DOC)
        got = self.where("elsewhere", 2, ok=False, store=False, key="same", key_frozen=False)
        self.assertIn("RECORD-FAULT elsewhere", got["fault"])
        self.assertTrue(got["said"].startswith("STORE-FAIL no store here"))
        self.assertNotIn("another-made-up", json.dumps(got))
        self.state(docs_frozen=..., freeze_id=...)     # and frozen nowhere: else `files`
        self.where("elsewhere", 2, store=False, key=None, key_frozen=False)

    def test_elsewhere_by_the_home_and_by_the_key(self):
        self.key(artifact=DOC)                         # the second machine: frozen by code, its key not marked
        record.set_flag(made.TERMINAL, frozen=DOC, home=self.h, code=FID)
        self.assertIn("no store here", self.where("elsewhere", 2, key="same", key_frozen=False, fault=None)["said"])
        record.set_flag(made.TERMINAL, frozen="", home=self.h)
        self.key(artifact=DOC, frozen=True)            # a new clone on a home that says nothing yet
        self.where("elsewhere", 2, store=False, key=None, key_frozen=True)

    def test_moving(self):
        self.init()
        self.both(record="files", **FROZEN)
        for frozen in (True, False):                   # with the key's mark `key-left` would hold too
            self.key(artifact=DOC, frozen=frozen)
            self.where("moving", 0, ok=True, store=True, key="same", key_frozen=frozen)

    def test_key_left(self):
        self.init()
        self.key(artifact=DOC, frozen=True)
        self.where("key-left", 0, ok=True, store=True, key=None, key_frozen=True)

    def test_files(self):
        got = self.where("files", 2, ok=False, store=False, key="none", key_frozen=False)
        self.assertEqual(got["said"], "STORE-FAIL no store here")
        self.init()
        self.where("files", 0, ok=True, store=True, key="none", key_frozen=False, fault=None)
        self.key(artifact=DOC)
        self.where("files", 0, key=None)

    def test_a_sick_store_on_every_row(self):
        self.init()
        self.sicken()
        self.where("files", 2, ok=False, store=True)
        self.key(artifact=DOC, frozen=True)
        self.where("key-left", 2, ok=False, store=True)
        self.both(record="files", **FROZEN)
        self.where("moving", 2, ok=False, store=True)
        self.both(record="store")
        self.assertIn("STORE-FAIL health: {", self.where("store", 2, ok=False, store=True)["said"])
        self.key(artifact=DOC2)
        self.where("other", 2, ok=False, store=True)

    def test_a_store_that_is_torn(self):
        self.init()
        self.both(record="store", **FROZEN)
        with open(paths.db(self.h), "r+b") as fh:
            fh.write(b"made up" * 40)
        for more in ("-wal", "-shm"):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(paths.db(self.h) + more)
        self.assertIn("store-unreadable", self.where("untold", 2, ok=False, store=True)["said"])

    def test_the_directory_is_the_command_s_own(self):
        self.init()
        self.both(record="store", **FROZEN)
        self.key(artifact=DOC)
        started = os.path.join(self.tmp, "started")
        os.makedirs(os.path.join(started, ".principal"))
        with open(os.path.join(started, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": DOC2}, fh)
        os.environ["CLAUDE_PROJECT_DIR"] = started
        self.where("store", 0, key="same")
        os.makedirs(os.path.join(self.cwd, "deep"))
        self.assertEqual(branch.where(self.h, os.path.join(self.cwd, "deep"))["key"], "same")
        self.assertEqual(branch.where(self.h, started)["branch"], "other")
        self.assertEqual(branch.where(self.h)["branch"], "store")


class OneKeyFile(Base):
    """`health`, `switch keys`, the freeze and its undoing, and `record.which` name one key file: the directory's own, with
    another project in CLAUDE_PROJECT_DIR."""

    def setUp(self):
        super().setUp()
        self.started = os.path.join(self.tmp, "started")
        os.makedirs(os.path.join(self.started, ".principal"))
        self.theirs = os.path.join(self.started, ".principal", "notebook.json")
        self.ours = os.path.join(self.cwd, ".principal", "notebook.json")
        self.key(artifact=DOC)
        os.environ.update(CLAUDE_PROJECT_DIR=self.started, PRINCIPAL_HOME=self.h,
                          CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "conf"))
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR", None)

    def other(self, **named):
        with open(self.theirs, "w") as fh:
            json.dump(named, fh)

    def says(self, path):
        with open(path) as fh:
            return json.load(fh).get("frozen", False)

    def test_the_freeze_and_its_undoing(self):
        self.init()
        me = Actor(kind="sitting", session="s1")
        for doc in (DOC2, DOC):
            with self.subTest(same=doc == DOC):
                self.other(artifact=doc)
                self.assertTrue(switch.freeze(me)["key_file"])
                self.assertEqual((self.says(self.ours), self.says(self.theirs)), (True, False))
                self.assertEqual(record.read(self.h).frozen, DOC)
                got = branch.where(self.h)
                self.assertEqual((got["branch"], got["key_frozen"]), ("moving", True))
                self.assertEqual([(k["path"], k["marked"]) for k in switch.keys(me)["keys"]], [(os.path.realpath(self.ours), True)])
                switch.unfreeze(me)
                self.assertEqual((self.says(self.ours), self.says(self.theirs)), (False, False))
                self.assertEqual(branch.where(self.h)["branch"], "files")

    def test_which(self):
        self.other(artifact=DOC)
        self.key(artifact=DOC, frozen=True)
        self.fault("elsewhere", record.which)
        self.assertEqual(branch.where(self.h)["branch"], "elsewhere")
        self.other(artifact=DOC, frozen=True)
        self.key(artifact=DOC)
        self.assertEqual((record.which(), branch.where(self.h)["branch"]), ("files", "files"))

    def test_which_in_a_directory_that_is_gone(self):
        self.other(artifact=DOC, frozen=True)
        os.mkdir(os.path.join(self.tmp, "lost"))
        os.chdir(os.path.join(self.tmp, "lost"))
        os.rmdir(os.path.join(self.tmp, "lost"))
        self.fault("no-directory", record.which)
        self.assertEqual(branch.where(self.h)["branch"], "untold")


class Health(Base):
    """The command: one object with the fields at its top, on a failure too."""

    def cli(self, *words):
        os.environ["PRINCIPAL_HOME"] = self.h
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(words))
        return code, json.loads(out.getvalue()) if out.getvalue().strip() else None, err.getvalue()

    def test_well_and_failed(self):
        self.init()
        self.both(record="store", **FROZEN)
        code, got, err = self.cli("health")
        self.assertEqual((code, got["branch"], got["ok"], got["store"], err), (0, "store", True, True, ""))
        self.assertTrue(FIELDS - {"exit", "said"} <= set(got))
        self.assertFalse({"exit", "said"} & set(got))
        self.assertEqual(got["quick_check"], "ok")
        self.sicken()
        code, got, err = self.cli("health")
        self.assertEqual((code, got["branch"], got["ok"], got["free"]), (2, "store", False, 1))
        self.assertTrue(err.startswith("STORE-FAIL health: "))
        self.state(host="another-made-up")
        code, got, err = self.cli("health")
        self.assertEqual((code, got["branch"], got["ok"]), (2, "elsewhere", False))
        self.assertTrue(err.startswith("STORE-FAIL no store here"))

    def test_a_lost_state_is_said_by_every_command(self):
        self.init()
        self.both(record="store", **FROZEN)
        os.unlink(paths.state_json(self.h))
        for words in (("health",), ("show", "alpha")):
            code, got, err = self.cli(*words)
            self.assertEqual(code, 2)
            self.assertIn("RECORD-FAULT state-lost", err)
        self.assertEqual(self.cli("health")[1]["branch"], "untold")


if __name__ == "__main__":
    unittest.main()
