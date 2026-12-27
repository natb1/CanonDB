"""The flag (hypo/record.py): where the record is, the freeze, who may set them. Made-up data, temporary homes only.

Each test is named by what it fails without."""
import contextlib
import io
import json
import os
import pwd
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from hypo import record  # noqa: E402
from store import core, paths  # noqa: E402
from store.roles import Actor, Refused, StoreFail  # noqa: E402

DOC, DOC2 = "madeupdocument0001", "madeupdocument0002"
FID, FID2 = "0a" * 8, "0b" * 8
SITTING = Actor(kind="sitting", session="s1", terminal=False)
TERMINAL = Actor(kind="principal", session="terminal", terminal=True)
VARS = ("PRINCIPAL_HOME", "PRINCIPAL_CALL", "PRINCIPAL_FAULT", "CLAUDE_PROJECT_DIR", "TMPDIR")


class Base(unittest.TestCase):
    def setUp(self):
        saved = {k: os.environ.pop(k, None) for k in VARS}
        self.addCleanup(lambda: [os.environ.__setitem__(k, v) if v is not None else os.environ.pop(k, None)
                                 for k, v in saved.items()])
        self.tmp = tempfile.mkdtemp(prefix="record-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.h = os.path.join(self.tmp, "home")
        self.cwd = os.path.join(self.tmp, "work")
        os.makedirs(self.cwd)
        os.makedirs(self.h, mode=0o700)

    def init(self):
        core.init(self.h)

    def state(self, **kw):
        """Merge into state.json; a value of `...` takes the key away."""
        st = core.read_state(self.h) or {}
        for k, v in kw.items():
            if v is ...:
                st.pop(k, None)
            else:
                st[k] = v
        core.write_state(st, self.h)

    def meta(self, **kw):
        c = sqlite3.connect(paths.db(self.h))
        for k, v in kw.items():
            if v is ...:
                c.execute("DELETE FROM meta WHERE k=?", (k,))
            else:
                c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES(?, ?)", (k, v))
        c.commit()
        c.close()

    def both(self, **kw):
        self.state(**kw)
        self.meta(**kw)

    def rows(self):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return dict(c.execute("SELECT k, v FROM meta"))
        finally:
            c.close()

    def places(self):
        return core.read_state(self.h), self.rows()

    def lose_store(self):
        os.rename(paths.db(self.h), os.path.join(self.tmp, "aside.db"))

    def fault(self, why, f=None, *a, **kw):
        with self.assertRaises(record.RecordFault) as e:
            (f or record.read)(*(a or (self.h,)), **kw)
        self.assertEqual(e.exception.why, why)
        self.assertTrue(str(e.exception).startswith("RECORD-FAULT " + why))
        for private in (DOC, socket.gethostname(), self.tmp):
            self.assertNotIn(private, str(e.exception))
        return e.exception

    def is_files(self, store=False, frozen=None):
        f = record.read(self.h)
        self.assertEqual((f.record, f.store, f.frozen), ("files", store, frozen))
        return f

    def key(self, **kw):
        os.makedirs(os.path.join(self.cwd, ".principal"), exist_ok=True)
        with open(os.path.join(self.cwd, ".principal", "notebook.json"), "w") as fh:
            json.dump(kw, fh)


class Table(Base):
    """Every row of the truth table."""

    def test_no_state_no_store_is_files(self):
        self.is_files()
        self.assertFalse(record.at_store(self.h))

    def test_state_with_no_store_id_no_store_is_files_and_keeps_its_freeze(self):
        self.state(record="files", docs_frozen=DOC, freeze_id=FID)
        self.assertEqual(self.is_files(frozen=DOC).freeze_id, FID)

    def test_unreadable_state_no_store_is_files(self):
        with open(paths.state_json(self.h), "w") as fh:
            fh.write("{half")
        self.is_files()

    def test_half_made_store_is_files(self):
        self.init()
        os.unlink(paths.state_json(self.h))
        self.is_files()
        self.state(other=1)
        self.is_files()

    def test_unreadable_state_beside_a_store_is_a_fault(self):
        self.init()
        with open(paths.state_json(self.h), "w") as fh:
            fh.write("[]")
        self.fault("state-unreadable")

    def test_lost_state_beside_a_flagged_store_is_a_fault(self):
        self.init()
        self.meta(record="store")
        os.unlink(paths.state_json(self.h))
        self.fault("state-lost")
        self.state(other=1)
        self.fault("state-lost")

    def test_store_gone_is_never_files(self):
        self.init()
        for rec in (..., "files", "store"):
            self.state(record=rec)
            if os.path.exists(paths.db(self.h)):
                self.lose_store()
            self.fault("store-gone")

    def test_other_host_is_files_unless_its_record_is_the_store(self):
        self.init()
        self.state(host="another-made-up")
        for gone in (False, True):                               # the file standing too, then absent
            if gone:
                self.lose_store()
            for rec in (..., "files"):
                self.state(record=rec)
                self.is_files()
            self.state(record="store")
            self.fault("elsewhere")

    def test_store_not_to_be_opened_is_a_fault(self):
        self.init()
        for suffix in ("-wal", "-shm"):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(paths.db(self.h) + suffix)
        with open(paths.db(self.h), "wb") as fh:
            fh.write(b"no store at all " * 400)
        self.fault("store-unreadable")

    def test_store_of_another_id_is_a_fault(self):
        self.init()
        self.state(store_id="another")
        self.fault("store-unreadable")

    def test_todays_store_is_files_with_no_fault(self):
        self.init()
        self.assertIs(core.read_state(self.h)["docs_frozen"], False)
        self.assertFalse(set(record.FLAG) & set(self.rows()))
        self.is_files(store=True)

    def test_equal_is_that_value(self):
        self.init()
        for rec in ("files", "store"):
            self.both(record=rec)
            self.assertEqual(record.read(self.h).record, rec)
            self.assertIs(record.at_store(self.h), rec == "store")

    def test_one_missing_or_different_is_a_fault(self):
        self.init()
        for s, m in (("files", ...), (..., "files"), ("store", ...), (..., "store"), ("files", "store"),
                     ("store", "files")):
            with self.subTest(s=s, m=m):
                self.state(record=s)
                self.meta(record=m)
                self.fault("differs")
                self.fault("differs", record.at_store)
                self.fault("differs", record.which)

    def test_a_different_freeze_is_a_fault(self):
        self.init()
        self.both(record="files", docs_frozen=DOC, freeze_id=FID)
        self.is_files(store=True, frozen=DOC)
        for kw in ({"docs_frozen": DOC2}, {"freeze_id": FID2}, {"docs_frozen": False, "freeze_id": None}):
            with self.subTest(kw=kw):
                self.state(docs_frozen=DOC, freeze_id=FID)
                self.state(**kw)
                self.fault("differs")

    def test_an_address_and_its_id_are_the_same_document(self):
        self.init()
        self.both(record="files", docs_frozen=DOC, freeze_id=FID)
        self.state(docs_frozen="https://docs.example.invalid/d/a-title-%s?x=1" % DOC)
        self.is_files(store=True, frozen=DOC)


class BadValue(Base):
    BAD = ({"docs_frozen": True}, {"docs_frozen": True, "freeze_id": FID}, {"docs_frozen": 1, "freeze_id": FID},
           {"docs_frozen": "true", "freeze_id": FID}, {"docs_frozen": DOC}, {"freeze_id": FID},
           {"docs_frozen": DOC, "freeze_id": 7}, {"record": "stores"}, {"record": True}, {"record": None})

    def test_state_json(self):
        for store in (False, True):
            if store:
                self.init()
            for kw in self.BAD:
                with self.subTest(store=store, kw=kw):
                    self.state(record=..., docs_frozen=False, freeze_id=...)
                    self.state(**kw)
                    self.fault("bad-value")

    def test_meta(self):
        self.init()
        for kw in ({"docs_frozen": "true", "freeze_id": FID}, {"docs_frozen": DOC}, {"freeze_id": FID},
                   {"record": "stores"}, {"record": ""}):
            with self.subTest(kw=kw):
                self.meta(record=..., docs_frozen=..., freeze_id=...)
                self.meta(**kw)
                self.fault("bad-value")

    def test_every_form_of_not_frozen(self):
        self.init()
        self.meta(docs_frozen="", freeze_id="")
        for v in (False, None, "", ...):
            self.state(docs_frozen=v)
            self.is_files(store=True)

    def test_carried(self):
        self.init()
        self.both(record="store")
        for v in ("{", "[]", '{"board": "*"}', '{"board": [1]}'):
            self.meta(carried=v)
            self.fault("bad-value")


class Which(Base):
    def test_a_project_not_carried_reads_files(self):
        self.init()
        self.both(record="store")
        self.meta(carried=json.dumps({"board": ["one"], "launches": ["*"]}))
        w = lambda cls, p=None: record.which(self.h, cls, p, self.cwd)  # noqa: E731
        self.assertEqual((w(None), w("board", "one"), w("board", "two"), w("inhand", "one"), w("launches")),
                         ("store", "store", "files", "files", "store"))
        self.fault("no-project", record.which, self.h, "board")
        self.assertRaises(ValueError, w, "boards")

    def test_at_files_every_class_reads_files(self):
        self.init()
        self.both(record="files", docs_frozen=DOC, freeze_id=FID)
        self.meta(carried=json.dumps({"board": ["*"]}))
        self.assertEqual(record.which(self.h, "board", "one", self.cwd), "files")

    def test_no_store_and_frozen_by_state_is_elsewhere(self):
        self.assertEqual(record.which(self.h, "board", "one", self.cwd), "files")
        self.state(docs_frozen=DOC, freeze_id=FID)
        self.fault("elsewhere", record.which, self.h, "board", "one", self.cwd)

    def test_no_store_and_frozen_by_the_key_file_is_elsewhere(self):
        self.key(artifact=DOC, frozen=False)
        below = os.path.join(self.cwd, "a", "b")
        os.makedirs(below)
        self.assertEqual(record.which(self.h, "board", "one", below), "files")
        self.key(artifact=DOC, frozen=True)
        self.fault("elsewhere", record.which, self.h, "board", "one", below)
        self.assertEqual(record.which(self.h, "board", "one", self.tmp), "files")
        self.key(artifact=DOC, frozen="yes")
        self.fault("bad-value", record.which, self.h, "board", "one", below)

    def test_key_file(self):
        self.assertIsNone(record.key_file(self.cwd))
        self.key(artifact=DOC)
        path, d = record.key_file(self.cwd)
        self.assertEqual((path, d), (os.path.realpath(os.path.join(self.cwd, ".principal", "notebook.json")),
                                     {"artifact": DOC}))
        with open(path, "w") as fh:
            fh.write("{")
        self.fault("bad-value", record.key_file, self.cwd)

    def test_project_of_never_defaults(self):
        one = os.path.join(self.tmp, "state-one")
        os.makedirs(one)
        self.fault("no-project", record.project_of, one, self.h)
        self.state(projects={"p-one": one})
        self.assertEqual(record.project_of(one, self.h), "p-one")
        self.fault("no-project", record.project_of, os.path.join(one, "below"), self.h)
        self.fault("no-project", record.project_of, self.cwd, self.h)
        self.state(projects={"p-one": one, "p-two": one})
        self.fault("no-project", record.project_of, one, self.h)

    def test_say(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(record.say(record.RecordFault("differs", "made up")), 2)
        self.assertEqual(err.getvalue(), "RECORD-FAULT differs: made up\n")


class SetFlag(Base):
    def setUp(self):
        super().setUp()
        self.init()

    def set(self, **kw):
        return record.set_flag(SITTING, home=self.h, **kw)

    def killed(self, **kw):
        code = ("import sys; sys.path.insert(0, %r); from hypo import record; from store.roles import Actor; "
                "record.set_flag(Actor(kind='sitting', session='s1'), home=%r, **%r)" % (HERE, self.h, kw))
        p = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, timeout=60,
                           env={**os.environ, "PRINCIPAL_FAULT": "flag-between"})
        self.assertEqual(p.returncode, -signal.SIGKILL, p.stderr)

    def test_all_three_keys_in_both_places(self):
        got = self.set(frozen=DOC)
        st, m = self.places()
        want = {"record": "files", "docs_frozen": DOC, "freeze_id": got["freeze_id"]}
        self.assertEqual({k: st[k] for k in record.FLAG}, want)
        self.assertEqual({k: m[k] for k in record.FLAG}, want)
        self.assertRegex(got["freeze_id"], r"^[0-9a-f]{16}$")
        self.is_files(store=True, frozen=DOC)

    def test_already_there_writes_nothing(self):
        self.assertTrue(self.set(record="files")["already"])
        self.set(frozen=DOC)
        before = self.places(), self.seq()
        self.assertTrue(self.set(frozen=DOC)["already"])
        self.assertTrue(self.set(frozen=DOC, record="files")["already"])
        self.assertEqual((self.places(), self.seq()), before)

    def seq(self):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute("SELECT max(seq) FROM txn").fetchone()[0]
        finally:
            c.close()

    def test_killed_between_differs_then_the_same_call_finishes_with_the_same_freeze_id(self):
        self.killed(frozen=DOC)
        fid = self.rows()["freeze_id"]
        for f, a in ((record.read, ()), (record.at_store, ()), (record.which, ("board", "one", self.cwd)),
                     (record.second_recorded, ())):
            self.fault("differs", f, self.h, *a)
        seq = self.seq()
        for kw in ({"frozen": DOC2}, {"frozen": ""}, {"record": "store"}, {"record": "files"}):   # another call: never
            self.fault("differs", record.set_flag, SITTING, home=self.h, **kw)
        got = self.set(frozen=DOC)
        self.assertEqual((got["freeze_id"], got["finished"], self.seq()), (fid, True, seq))
        self.assertEqual(self.is_files(store=True, frozen=DOC).freeze_id, fid)

    def test_a_flip_and_an_unfreeze_killed_between_finish(self):
        fid = self.set(frozen=DOC)["freeze_id"]
        self.killed(record="store")
        self.fault("differs")
        self.fault("differs", record.set_flag, SITTING, home=self.h, frozen=DOC)     # does not name the flip
        self.assertEqual(self.set(record="store")["freeze_id"], fid)
        self.assertEqual(len(json.loads(self.rows()["flip_windows"])), 1)
        self.assertEqual(record.read(self.h)[:3], ("store", DOC, fid))
        self.set(record="files")
        self.killed(frozen="")
        self.set(frozen="")
        self.is_files(store=True)

    def test_a_pipe_in_place_of_state_json_never_hangs(self):
        os.rename(paths.state_json(self.h), os.path.join(self.tmp, "aside.json"))
        os.mkfifo(paths.state_json(self.h))
        done = subprocess.run([sys.executable, "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1])\n"
                               "from hypo import record\nprint(record._state(sys.argv[2])[0])", HERE, self.h],
                              capture_output=True, text=True, timeout=20)
        self.assertEqual((done.stdout, done.returncode), ("unreadable\n", 0), done.stderr)
        self.fault("state-lost" if self.rows().get("record") else "state-unreadable")

    def test_differs_not_left_by_a_kill_is_not_accepted(self):
        self.set(frozen=DOC)
        self.state(docs_frozen=DOC2, freeze_id=FID2)                    # not what stood before by `change`
        self.fault("differs", record.set_flag, SITTING, home=self.h, frozen=DOC)
        self.fault("differs", record.set_flag, SITTING, home=self.h, frozen=DOC2)

    def test_unfreeze_clears_freeze_id_and_second_machine(self):
        fid = self.set(frozen=DOC)["freeze_id"]
        self.assertFalse(record.second_recorded(self.h))
        self.meta(second_machine=json.dumps({"way": "gated", "freeze_id": fid}))
        self.assertTrue(record.second_recorded(self.h))
        self.meta(second_machine=json.dumps({"way": "gated", "freeze_id": FID2}))
        self.assertFalse(record.second_recorded(self.h))                 # another freeze's
        self.set(frozen="")
        st, m = self.places()
        self.assertEqual((m["docs_frozen"], m["freeze_id"], "second_machine" in m), ("", "", False))
        self.assertEqual((st["docs_frozen"], st["freeze_id"]), (False, None))
        self.assertNotEqual(self.set(frozen=DOC)["freeze_id"], fid)

    def test_flip_windows_gains_and_closes_a_window(self):
        self.set(frozen=DOC)
        self.assertNotIn("flip_windows", self.rows())
        a = self.set(record="store")["seq"]
        self.assertEqual(json.loads(self.rows()["flip_windows"]), [{"flip": a}])
        b = self.set(record="files")["seq"]
        c = self.set(record="store")["seq"]
        self.assertEqual(json.loads(self.rows()["flip_windows"]), [{"flip": a, "back": b}, {"flip": c}])

    def test_check_refusing_leaves_both_places_as_they_were(self):
        self.set(frozen=DOC)
        before = self.places()
        seen = []

        def check(t):
            seen.append(t.seq)
            raise Refused("made-up: a row came after")
        with self.assertRaisesRegex(Refused, "a row came after"):
            self.set(record="store", check=check)
        self.assertEqual(len(seen), 1)
        self.assertEqual(self.places(), before)

    def test_a_store_takes_no_code_and_no_word(self):
        before = self.places()
        for kw in ({"frozen": DOC, "code": FID}, {"record": "stores"}, {"frozen": True}, {"frozen": "true"}):
            self.assertRaises(Refused, self.set, **kw)
        self.assertRaises(ValueError, self.set)
        self.assertEqual(self.places(), before)

    def test_other_keys_of_state_json_are_kept(self):
        self.state(projects={"p": "/made/up"})
        self.set(frozen=DOC)
        self.assertEqual(core.read_state(self.h)["projects"], {"p": "/made/up"})


class NoStore(Base):
    def set(self, actor=TERMINAL, **kw):
        return record.set_flag(actor, home=self.h, **kw)

    def test_only_with_a_code_and_only_from_the_terminal(self):
        for actor, kw in ((TERMINAL, {"frozen": DOC}), (TERMINAL, {"frozen": DOC, "code": "no code"}),
                          (SITTING, {"frozen": DOC, "code": FID}),
                          (Actor(kind="import", session="t", terminal=True), {"frozen": DOC, "code": FID}),
                          (Actor(kind="principal", session="t"), {"frozen": DOC, "code": FID}),
                          (TERMINAL, {"record": "store"}), (TERMINAL, {"record": "files", "code": FID})):
            with self.subTest(actor=actor.kind, kw=kw):
                self.assertRaises(Refused, self.set, actor, **kw)
                self.assertIsNone(core.read_state(self.h))
        self.assertEqual(self.set(frozen=DOC, code=FID)["freeze_id"], FID)
        self.assertEqual(core.read_state(self.h), {"record": "files", "docs_frozen": DOC, "freeze_id": FID})
        self.assertFalse(os.path.exists(paths.store_dir(self.h)))
        self.assertTrue(self.set(frozen=DOC, code=FID)["already"])
        self.assertRaises(Refused, self.set, SITTING, frozen="")
        self.set(frozen="")
        self.is_files()

    def test_a_store_made_after_the_freeze_is_joined_by_the_same_call(self):
        self.set(frozen=DOC, code=FID)
        self.init()
        self.fault("differs")
        self.assertEqual(record.set_flag(SITTING, home=self.h, frozen=DOC)["freeze_id"], FID)
        self.assertEqual(self.is_files(store=True, frozen=DOC).freeze_id, FID)


class MadeUp(Base):
    def refused(self, words, home=None, rec="store"):
        before = core.read_state(self.h)
        with self.assertRaisesRegex(Refused, words):
            record.set_made_up(home or self.h, rec)
        self.assertEqual(core.read_state(self.h), before)

    def test_says_it_in_both_places_with_no_transaction(self):
        self.init()
        for rec in ("store", "files"):
            record.set_made_up(self.h, rec)
            self.assertEqual(record.read(self.h)[:4], (rec, None, None, True))
        self.assertEqual(record.read(self.h).carried, {c: ["*"] for c in record.CLASSES})
        record.set_made_up(self.h, "store", {"board": ["one"]})
        self.assertEqual(record.which(self.h, "board", "two", self.cwd), "files")
        c = sqlite3.connect(paths.db(self.h))
        self.assertEqual(c.execute("SELECT count(*) FROM txn").fetchone(), (0,))
        c.close()

    def test_refused_outside_the_temporary_root_named_by_the_environment(self):
        self.init()
        root = os.path.join(self.tmp, "root")
        os.makedirs(root)
        os.environ["PRINCIPAL_HOME"] = self.h
        with mock.patch.object(tempfile, "tempdir", root):
            self.refused("not under the temporary")
            os.symlink(self.h, os.path.join(root, "home"))            # nor by a link in it
            self.refused("not under the temporary", home=os.path.join(root, "home"))
        for h in ("", None):
            self.assertRaisesRegex(Refused, "not named", record.set_made_up, h, "store")

    def test_refused_where_the_store_is_a_link_leading_out(self):
        self.init()
        root = os.path.join(self.tmp, "root")
        os.makedirs(os.path.join(root, "home"))
        shutil.copy(paths.state_json(self.h), os.path.join(root, "home", "state.json"))
        os.symlink(paths.store_dir(self.h), os.path.join(root, "home", "store"))
        with mock.patch.object(tempfile, "tempdir", root):
            self.refused("not under the temporary", home=os.path.join(root, "home"))
        self.assertNotIn("record", self.rows())

    def test_refused_with_tmpdir_under_the_accounts_home(self):
        self.init()
        me = types.SimpleNamespace(pw_dir=self.tmp)                   # the made-up account's home holds TMPDIR
        os.environ["TMPDIR"] = self.tmp
        with mock.patch.object(tempfile, "tempdir", None), mock.patch.object(pwd, "getpwuid", lambda uid: me):
            self.assertEqual(os.path.realpath(tempfile.gettempdir()), os.path.realpath(self.tmp))
            self.refused("this account's own")

    def test_refused_for_the_default_home_and_the_one_named_at_import(self):
        self.init()
        with mock.patch.object(core, "default_home", lambda: os.path.realpath(self.h)):
            self.refused("this account or its environment")
        with mock.patch.object(record, "_NAMED_AT_IMPORT", os.path.realpath(self.h)):
            self.refused("this account or its environment")

    def test_refused_with_kept_stores(self):
        self.init()
        os.makedirs(os.path.join(paths.store_dir(self.h), "kept"))
        self.refused("kept stores")
        self.refused("kept stores", rec="files")

    def test_refused_with_a_first_import(self):
        self.init()
        self.state(first_import={"seq": 1})
        self.refused("first import")
        self.state(first_import=...)
        core.attempt("import", Actor(kind="import", session="kit"), b"made up", put_node, home=self.h)
        self.refused("holds an import")
        self.assertNotIn("record", self.rows())

    def test_refused_with_no_store(self):
        self.refused("no store")

    def test_by_hand(self):
        self.init()
        run = lambda env: subprocess.run(  # noqa: E731
            [sys.executable, "-B", os.path.join(HERE, "hypo", "record.py"), "made-up", self.h, "store"],
            capture_output=True, text=True, timeout=60, env={**os.environ, **env})
        p = run({"PRINCIPAL_HOME": self.h})                           # the environment's own home: never
        self.assertEqual((p.returncode, p.stdout), (4, ""), p.stderr)
        p = run({})
        self.assertEqual((p.returncode, json.loads(p.stdout)["record"]), (0, "store"), p.stderr)
        self.assertTrue(record.at_store(self.h))


def put_node(t):
    t.put("node", {"owner": core.DEFAULT_OWNER, "id": "n1"},
          {"side": "user", "project": "p", "question": "made up", "root": 1, "seq": t.seq})


class Guard2(Base):
    """`guard_content` on a stub Txn: the rows' tables, the store's connection. Nothing calls it yet (A3b wires it)."""
    NODE = ("node", "{}", "ins", None, "{}")

    def setUp(self):
        super().setUp()
        self.init()

    def guard(self, tables, kind="write", actor=SITTING):
        c = sqlite3.connect(paths.db(self.h))
        try:
            record.guard_content(types.SimpleNamespace(c=c, rows=[(t, *self.NODE[1:]) for t in tables]), kind, actor)
        finally:
            c.close()

    def refused(self, *a, **kw):
        with self.assertRaises(Refused) as e:
            self.guard(*a, **kw)
        self.assertTrue(str(e.exception).startswith("record-files: "))

    def test_bookkeeping_passes_content_does_not(self):
        self.guard([])
        self.guard(sorted(record.BOOKKEEPING))
        c = sqlite3.connect(paths.db(self.h))
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                          "AND name NOT LIKE 'sqlite_%'")}
        c.close()
        self.assertEqual(record.BOOKKEEPING - tables, {"journal"})      # a table of the schema each, but withdraw's word
        for t in sorted(tables - record.BOOKKEEPING) + ["a_table_added_later"]:
            with self.subTest(table=t):
                self.refused(["meta", t])

    def test_carry_and_the_first_import_pass(self):
        self.guard(["job"], actor=Actor(kind="carry", session="s1"))
        self.guard(["node"], "import", Actor(kind="import", session="s1", terminal=False))

    def test_an_import_from_the_terminal_is_refused(self):
        self.refused(["node"], "import", Actor(kind="import", session="terminal", terminal=True))
        self.refused(["node"], "import", TERMINAL)
        self.refused(["node"], "write", Actor(kind="import", session="s1", terminal=False))

    def test_the_flag_decides(self):
        self.both(record="store")
        self.guard(["node"])
        os.environ["PRINCIPAL_HOME"] = os.path.join(self.tmp, "another")   # the transaction's own store, no other
        self.guard(["node"])
        self.state(record="files")
        with self.assertRaises(StoreFail) as e:
            self.guard(["node"])
        self.assertNotIsInstance(e.exception, Refused)
        self.assertTrue(str(e.exception).startswith("RECORD-FAULT differs"))

    def test_meta_is_read_through_the_transaction(self):
        self.both(record="store")
        c = sqlite3.connect(paths.db(self.h), isolation_level=None)
        self.addCleanup(c.close)
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE meta SET v='files' WHERE k='record'")
        with self.assertRaisesRegex(StoreFail, "differs"):
            record.guard_content(types.SimpleNamespace(c=c, rows=[self.NODE]), "write", SITTING)
        c.execute("ROLLBACK")


class Kit(unittest.TestCase):
    def test_the_testkits_home_is_at_the_store(self):
        import store_testkit as kit
        self.assertTrue(record.at_store(kit.home(self)))


if __name__ == "__main__":
    unittest.main()
