"""The flip and its way back (store/flip.py): made-up data, temporary homes.

The first rule is what every test here asks: the bytes of every state file are somewhere under the same directory after
each act, each refusal and each kill (`kept`). The kills are real ones, of a process of its own (PRINCIPAL_FAULT)."""
import collections
import contextlib
import hashlib
import io
import json
import os
import sqlite3
import stat
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
import test_store_carry as made  # noqa: E402
from hypo import atomic, board as hboard, brief, inhand as hinhand, record, smoke, state  # noqa: E402
from store import board_rows, carry, cli, core, discard, doc_rows, first_import, flip, ids, inhand_rows, paths  # noqa: E402
from store import project, roles, s1local, switch, turns  # noqa: E402
from store.roles import Actor, Refused, StoreFail  # noqa: E402

NOW, LATER, ME, USER = made.NOW, made.LATER, made.ME, made.USER
DOC = "doc-made-up-1"
CLASSES = {c: 1 for c in record.CLASSES}
OTHER_KEY = "zz/loom"                                # a project whose directory under brief/ comes after the first one's


def no_sync():
    """A kill keeps what was written: the disk is not tested."""
    return mock.patch.object(os, "fsync", lambda fd: None)


class Base(made.Base):
    """Two projects, pA with nothing of its own, pB with a file of each class; frozen, imported, the second machine off."""

    def setUp(self):
        p = no_sync()
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("PRINCIPAL_FAULT", None)
        self.graph = [("alpha", "T1", 5)]
        super().setUp()

    # -- the made-up night
    def freeze(self):
        record.set_flag(USER, frozen=DOC, home=self.h)

    def unfreeze(self):
        record.set_flag(USER, frozen="", home=self.h)

    def machine(self):
        switch.machine(USER, "off", home=self.h)

    def imported(self):
        self.freeze()
        self.import_()
        self.machine()

    def import_(self, ok=True):
        """What a first import leaves: its local rows and nodes, its report, its key, `carried`, `import_freeze`."""
        sw = s1local.sweep(self.h, b"{}")
        fid = record.read(self.h).freeze_id

        def apply(t):
            for nid, tab, rev in self.graph:
                t.put("node", {"owner": core.DEFAULT_OWNER, "id": nid},
                      {"side": "user", "question": "what of " + nid, "extra": json.dumps({"tab": tab}),
                       "rev": json.dumps(rev), "seq": t.seq})
            s1local.apply_into(t, sw, turns.FirstImportOnly)
            t.put("meta", {"k": "carried"}, {"v": json.dumps(first_import.carried_by(sw))})
            if fid:
                t.put("meta", {"k": "import_freeze"}, {"v": fid})
        ack = core.attempt("import", kit.IMPORTER, b"made up", apply, home=self.h)
        core.merge_state({first_import.STATE_KEY: {"seq": ack["seq"], "freeze_id": fid}}, self.h)
        os.makedirs(first_import.s1_dir(self.h), exist_ok=True)
        self.text((first_import.imported_path(self.h),), "{}")
        self.write((first_import.report_path(self.h),), {
            "seq": ack["seq"], "client_id": ack["client_id"], "compare": {"ok": ok, "differing": int(not ok)},
            "freeze_id": fid, "local": {"files": sw.files},
            "sources": {"tabs": {tab: rev for _, tab, rev in self.graph}, "page": {}}})

    # -- readings
    def tree(self):
        """{path: bytes} of every state file and of everything set aside, wherever it stands."""
        out = {}
        for top in (self.a, self.b, self.scr, os.path.join(self.h, "brief")):
            for d, _, names in os.walk(top):
                for n in names:
                    if not n.endswith((".lock", ".tmp")):
                        out[os.path.join(d, n)] = self.read(os.path.join(d, n))
        return out

    def kept(self, was):
        """Every file of `was` has its bytes still, as many times."""
        count = (lambda t: collections.Counter(hashlib.sha256(b).hexdigest() for b in t.values()))
        self.assertEqual(count(was) - count(self.tree()), collections.Counter())

    def carried(self):
        return {p: (c, k) for p, c, k, took in carry.state_files(self.h) if took}

    def lists(self):
        d = os.path.join(self.h, "switch")
        return [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.startswith("flip-")] if os.path.isdir(d) else []

    def newest(self):
        return json.loads(self.read(self.lists()[-1]))

    def record(self):
        return record.read(self.h).record

    # -- acts
    def flip(self):
        return flip.flip(ME, self.h)

    def back(self, **kw):
        return flip.flip_back(ME, home=self.h, **kw)

    def bars(self, word, fn=None, **kw):
        """Refused with this one word; no file, no row and not the flag moved; no path or id in what it says."""
        was, rec, at = self.tree(), self.record(), self.seq()
        with self.assertRaises(Refused) as e:
            (fn or self.flip)(**kw)
        said = str(e.exception)
        self.assertEqual(said.split(": ")[0], word)
        for private in (self.tmp, DOC, "sess1"):
            self.assertNotIn(private, said)
        self.assertEqual((self.tree(), self.record(), self.seq()), (was, rec, at))
        return said

    def killed(self, op, point):
        env = dict(os.environ, PRINCIPAL_HOME=self.h, PRINCIPAL_FAULT=point)
        got = subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "run", op], env=env,
                             capture_output=True, text=True)
        self.assertEqual(got.returncode, -9, "%s: %s" % (point, got.stderr[-2000:]))

    def claim(self):
        """A write of the board as its tool makes it at the store."""
        c = core.open_store(self.h, "ro")
        try:
            old = board_rows.load(c, "pB")
        finally:
            c.close()
        board_rows.commit(ME, old, hboard.claim(old, sorted(old.jobs)[0], "c1", LATER), LATER, home=self.h, sitting="pB")

    def projected(self, name="ordo/current"):
        """A page document projected, no ack of it."""
        core.attempt("project", ME, b"made up", lambda t: t.put("projection", {"name": name}, {"seq": 1, "at": NOW}),
                     home=self.h)

    def put(self, tbl, key, vals):
        core.attempt("write", ME, os.urandom(6).hex().encode(), lambda t: t.put(tbl, key, {**vals, "seq": t.seq}),
                     home=self.h)

    def board_path(self):
        return os.path.join(self.b, "board.json")


class Flip(Base):
    def test_each_file_goes_aside_in_its_place(self):
        was, files = self.tree(), self.carried()
        got = self.flip()
        self.assertEqual({k: got[k] for k in ("ok", "record", "moved", "left_on_files", "by_word")},
                         {"ok": True, "record": "store", "moved": CLASSES, "left_on_files": {}, "by_word": {}})
        self.assertNotIn("by_word_note", got)
        c = self.conn()
        self.assertEqual(json.loads(flip._meta(c, "flip_windows")), [{"flip": got["seq"]}])
        todo = self.newest()
        self.assertTrue(todo["done"])
        self.assertEqual({f["path"]: (f["class"], f["key"]) for f in todo["files"]}, files)
        for f in todo["files"]:
            self.assertFalse(os.path.lexists(f["path"]))
            self.assertEqual(self.read(f["aside"]), was[f["path"]])
            self.assertTrue(f["aside"].startswith(f["path"] + ".aside-"))
        self.kept(was)
        self.assertEqual(stat.S_IMODE(os.stat(self.lists()[0]).st_mode), 0o600)
        self.assertNotIn(self.tmp, json.dumps(got))
        self.bars("not-files")

    def test_a_session_s_second_launches_file_is_left(self):
        """The one class that can be left: said by project, never without the user's word, and theirs alone."""
        core.merge_state({"projects": {**core.read_state(self.h)["projects"], OTHER_KEY: self.a}}, self.h)
        path = self.write((self.h, "brief", brief.slug(OTHER_KEY), "sessions", "sess1", "launches.json"), [])
        was = self.read(path)
        said = self.bars("left-on-files")
        self.assertIn("(loom: launches 1)", said)
        self.bars("switch flip --with-left", fn=lambda: flip.flip(ME, self.h, with_left=True))
        got = flip.flip(USER, self.h, with_left=True)
        self.assertEqual((got["moved"], got["left_on_files"]), (CLASSES, {"loom": {"launches": 1}}))
        self.assertEqual(core.health(self.h)["left_on_files"], {"loom": {"launches": 1}})
        self.assertEqual(self.read(path), was)
        self.assertEqual(self.back()["returned"], CLASSES)
        self.assertEqual(self.read(path), was)

    def test_each_class_of_a_second_project_is_to_be_carried(self):
        for n, cls in (("smoke.json", "smoke"), ("reach-readings.json", "reach"), ("inhand.json", "inhand")):
            self.write((self.a, n), {"records": {}} if cls == "smoke" else {"readings": []} if cls == "reach" else
                       hinhand.empty())
            self.bars("differing", fn=lambda: flip.flip(USER, self.h, with_left=True))
        self.assertTrue(carry.carry(ME, self.h)["ok"])
        got = self.flip()
        self.assertEqual((got["left_on_files"], got["moved"]), ({}, {**CLASSES, "smoke": 2, "reach": 2, "inhand": 2}))

    def test_the_user_s_word_goes_over_nothing_else(self):
        self.launch("sess7", ["late"])
        self.bars("differing", fn=lambda: flip.flip(USER, self.h, with_left=True))

    def test_every_file_is_locked_through_all_of_it(self):
        real, seen = record.set_flag, []

        def look(*a, **kw):
            for p in self.carried():
                with self.assertRaises(atomic.Busy):
                    with atomic.locked(p, timeout=0):
                        pass
                seen.append(p)
            return real(*a, **kw)
        with mock.patch.object(record, "set_flag", look):
            self.flip()
            self.assertEqual(len(seen), 6)

    def test_a_held_file_bars_it(self):
        with mock.patch.object(flip, "LOCK_WAIT", 0.1), atomic.locked(self.board_path()):
            self.bars("file-locked")

    def test_the_newest_list_is_newest_with_the_clock_behind(self):
        self.flip()
        self.back()
        first = self.lists()[0]
        ahead = os.path.join(os.path.dirname(first), "flip-29990101T000000000000Z.json")
        os.rename(first, ahead)
        self.flip()
        self.assertEqual(self.lists()[0], ahead)
        self.assertEqual(len(self.lists()), 2)
        self.assertNotIn("flip-pending", discard.would_refuse(self.h))
        self.assertEqual(self.back()["returned"], CLASSES)

    def test_a_late_file_is_said(self):
        real = record.set_flag

        def late(*a, **kw):
            out = real(*a, **kw)
            self.launch("sess-late", ["z1"])
            return out
        with mock.patch.object(record, "set_flag", late):
            got = self.flip()
        self.assertEqual((got["ok"], got["late"], got["record"]), (False, 1, "store"))
        was = self.tree()
        self.back()
        self.kept(was)
        self.assertIn(("launches", "sess-late"), self.files())


    def test_a_file_that_comes_before_the_locks(self):
        real = flip._held

        def later(home, files):
            self.launch("sess-late", ["z1"])
            return real(home, files)
        with mock.patch.object(flip, "_held", later):
            with self.assertRaisesRegex(Refused, "files-moved"):
                self.flip()
        self.assertEqual((self.record(), self.lists()), ("files", []))

    def test_no_swap_and_no_import_beside_it(self):
        with first_import._lock(self.h):
            self.bars_locked(self.flip)
        self.flip()
        with first_import._lock(self.h):
            self.bars_locked(self.back)

    def bars_locked(self, fn):
        was, rec = self.tree(), self.record()
        with self.assertRaisesRegex(Refused, "in-use"):
            fn()
        self.assertEqual((self.tree(), self.record()), (was, rec))

    def test_by_the_command(self):
        env = kit.call(self.h, "sitting", session="sess-now")
        with mock.patch.dict(os.environ, env):
            for words, want in ((["flip"], {"record": "store", "moved": CLASSES}),
                                (["flip-back"], {"record": "files", "returned": CLASSES})):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(cli.main(["switch"] + words), 0)
                self.assertLessEqual(want.items(), json.loads(out.getvalue()).items())

    def test_a_rename_never_overwrites(self):
        a, b = self.text((self.tmp, "a"), "one"), self.text((self.tmp, "b"), "two")
        with self.assertRaisesRegex(roles.StoreFail, "nothing overwritten"):
            flip._rename(a, b)
        self.assertEqual((self.read(a), self.read(b)), (b"one", b"two"))

    def test_a_fault_of_the_disk_names_no_path(self):
        with mock.patch.object(os, "rename", side_effect=PermissionError(13, "no", self.board_path())):
            with self.assertRaises(roles.StoreFail) as e:
                self.flip()
        self.assertIn("PermissionError", str(e.exception))
        self.assertNotIn(self.tmp, str(e.exception))
        self.assertEqual(self.flip()["moved"], CLASSES)


class Refuses(Base):
    def test_not_frozen(self):
        self.unfreeze()
        self.assertIn("not-frozen", self.said())

    def said(self):
        with self.assertRaises(Refused) as e:
            self.flip()
        self.assertEqual(self.record(), "files")
        self.assertEqual(self.lists(), [])
        return str(e.exception).split(": ")[0].split(", ")

    def test_second_machine_not_recorded(self):
        core.attempt("write", USER, b"made up", lambda t: t.drop("meta", {"k": "second_machine"}), home=self.h)
        self.bars("second-machine")

    def test_not_compared_or_differing(self):
        path = first_import.report_path(self.h)
        rep = json.loads(self.read(path))
        for cmp_ in (None, {"ok": False, "differing": 1}):
            self.write((path,), {**rep, "compare": cmp_})
            self.bars("import-not-checked")

    def test_an_open_line(self):
        with self.assertRaises(Refused):
            core.attempt("write", ME, b"made up", lambda t: (_ for _ in ()).throw(Refused("made up")), home=self.h)
        self.bars("line-open")

    def test_a_start_under_the_lock_is_no_open_line(self):
        self.assertIn("STORE UNREACHABLE", kit.start_under_lock(self.h))
        self.assertEqual(self.flip()["record"], "store")

    def test_a_pending_swap(self):
        self.write((paths.store_dir(self.h), "kept", "PENDING.json"),
                   {"op": "discard", "name": "20261201T100000000Z-seq1-discard", "session": "sess-now"})
        with mock.patch.object(record, "read", side_effect=AssertionError("the store was asked")):
            for act in (self.flip, self.back):
                with self.assertRaisesRegex(Refused, "swap-pending"):
                    act()
        self.bars("swap-pending")

    def test_a_swap_that_begins_before_the_locks(self):
        real = flip._held

        def later(home, files):
            self.write((paths.store_dir(self.h), "kept", "PENDING.json"), {})
            return real(home, files)
        with mock.patch.object(flip, "_held", later), self.assertRaisesRegex(Refused, "swap-pending"):
            self.flip()
        self.assertEqual((self.record(), self.lists()), ("files", []))

    def test_a_file_that_differs(self):
        self.launch("sess1", ["x1", "x2"])
        self.assertIn("1 differing, 0 not carried", self.bars("differing"))
        self.assertEqual(self.lists(), [])

    def test_a_row_only_an_import_brings(self):
        self.text((self.scr, "sealed", "aporia-c.md"), "another made-up seal")
        self.bars("not-carried")

    def test_the_kind(self):
        for act in (flip.flip, flip.flip_back):
            with self.assertRaisesRegex(Refused, "may not run switch"):
                act(kit.actor("recorder"), home=self.h)

    def test_the_store_changed_between_the_comparison_and_the_flag(self):
        real = record.set_flag

        def between(*a, **kw):
            core.attempt("job", Actor(kind="carry", session="x"), b"made up", lambda t: t.put(
                "job", {"id": "late"}, {"kind": "fetch", "state": "done", "body": "{}", "seq": t.seq}), home=self.h)
            return real(*a, **kw)
        was = self.tree()
        with mock.patch.object(record, "set_flag", between), self.assertRaisesRegex(Refused, "written-meanwhile"):
            self.flip()
        self.assertEqual((self.record(), self.tree()), ("files", was))

    def test_the_freeze_changed_between(self):
        real = record.set_flag

        def between(*a, **kw):
            real(USER, frozen="", home=self.h)
            real(USER, frozen=DOC, home=self.h)
            return real(*a, **kw)
        with mock.patch.object(record, "set_flag", between), self.assertRaisesRegex(Refused, "import-not-of-this-freeze"):
            self.flip()
        self.assertEqual(self.record(), "files")


class Stale(Base):
    """The three stale flips: the import that stands is not of this freeze."""

    def tonight(self):
        """What `switch check` says of the import that stands."""
        return switch.check_cmd(ME, home=self.h)["import_this_freeze"]

    def test_imported_before_the_freeze(self):
        self.assertIs(self.tonight(), True)
        self.unfreeze()
        self.assertIsNone(self.tonight())                              # nothing is frozen: there is no "this"
        core.attempt("write", USER, b"made up", lambda t: t.drop("meta", {"k": "import_freeze"}), home=self.h)
        self.freeze()
        self.assertIs(self.tonight(), False)
        self.machine()
        self.bars("import-not-of-this-freeze")

    def test_frozen_anew_after_it(self):
        self.unfreeze()
        self.freeze()
        self.assertIs(self.tonight(), False)
        self.bars("import-not-of-this-freeze, second-machine")
        self.machine()
        self.bars("import-not-of-this-freeze")

    def test_a_kept_store_put_back(self):
        name = discard.discard(ME, self.h)["kept"]
        self.assertIs(self.tonight(), False)                           # set aside: none stands
        self.unfreeze()
        self.freeze()
        self.import_()
        self.machine()
        self.assertIs(self.tonight(), True)
        discard.put_back(ME, name, self.h)
        self.assertIs(self.tonight(), False)
        self.bars("import-not-of-this-freeze")


class Lacking(Base):
    """An import, a discard and a second import, by the real `discard` and `lacks`."""

    def test_an_id_no_source_accounts_for(self):
        self.graph = [("alpha", "T1", 6)]                                # the same node, its tab at another revision
        discard.discard(ME, self.h)
        self.graph = [("beta", "T1", 6)]
        os.unlink(os.path.join(self.scr, "sealed", "aporia-b.md"))
        self.import_()
        got = ids.lacks(self.h)
        self.assertEqual(got["by_source"], {"node": [["alpha"]]})
        self.assertEqual({t: len(v) for t, v in got["unaccounted"].items()}, {"seal": 1})
        self.assertIn("1 ids", self.bars("unaccounted"))
        ids.account(USER, file=self.write((self.tmp, "account.json"), [
            {"table": "seal", "key": got["unaccounted"]["seal"][0], "why": "the seal was taken away"}]), home=self.h)
        done = self.flip()
        self.assertEqual((done["ok"], done["by_word"]), (True, {"seal": 1}))
        self.assertIn("the user's own word", done["by_word_note"])

    def test_the_same_import_again_lacks_nothing(self):
        discard.discard(ME, self.h)
        self.import_()
        got = ids.lacks(self.h)
        self.assertEqual(got["lacks"], {})
        self.assertGreater(got["kept"]["job"], 0)
        self.assertTrue(self.flip()["ok"])


class KilledFlip(Base):
    def test_before_the_flag_nothing_has_moved(self):
        was = self.tree()
        self.killed("flip", "flip-list")
        self.assertEqual((self.record(), self.tree()), ("files", was))
        self.assertFalse(self.newest()["done"])
        self.assertNotIn("flip-pending", discard.would_refuse(self.h))
        self.assertEqual(self.flip()["moved"], CLASSES)
        self.assertEqual(len(self.lists()), 2)
        self.kept(was)

    def test_inside_the_flag(self):
        was = self.tree()
        self.killed("flip", "flag-between")
        self.assertEqual(self.tree(), was)
        with self.assertRaisesRegex(record.RecordFault, "differs"):
            record.read(self.h)
        got = self.flip()
        self.assertEqual((got["ok"], got["moved"], self.record()), (True, CLASSES, "store"))
        self.assertIsInstance(got["seq"], int)
        self.kept(was)

    def test_the_way_back_from_inside_the_flag(self):
        was = self.tree()
        self.killed("flip", "flag-between")
        got = self.back()
        self.assertEqual((got["ok"], got["returned"], got["rewritten"]), (True, {}, {}))
        self.assertEqual((self.record(), self.tree()), ("files", was))        # read: both places say it
        self.assertEqual(self.flip()["moved"], CLASSES)

    def test_a_file_changed_after_a_stop_inside_the_flag(self):
        """D1: the flip refuses, and flip-back finishes its flag and then goes back. What was compared stands in place, what
        came after is beside it: neither is lost, neither written over."""
        was = self.tree()
        self.killed("flip", "flag-between")
        self.text((self.board_path(),), "written by an older session since")
        now = self.tree()
        with self.assertRaisesRegex(Refused, "^file-changed: "):
            self.flip()
        self.assertEqual(self.tree(), now)
        got = self.back()
        self.assertEqual((got["ok"], got["record"], got["set_aside"], self.record()), (True, "files", 1, "files"))
        self.kept(now)
        after = self.tree()
        self.assertEqual({p: b for p, b in after.items() if ".aside-" not in p}, was)
        self.assertEqual([(os.path.dirname(p), os.path.basename(p).split(".aside-")[0], b) for p, b in after.items()
                          if ".aside-" in p], [(self.b, "board.json", b"written by an older session since")])

    def test_after_each_move(self):
        was = self.tree()
        for n, point in enumerate(["flip-flag", "flip-move"] + ["flip-move-%d" % i for i in range(2, 7)] + ["flip-moved"]):
            n = min(n, 6)
            with self.subTest(point):
                self.killed("flip", point)
                self.assertEqual(self.record(), "store")
                self.assertEqual(sum(os.path.lexists(f["path"]) for f in self.newest()["files"]), 6 - n)
                self.assertIn("flip-pending", discard.would_refuse(self.h))
                self.bars_("flip-pending", discard.discard, ME, self.h)
                self.bars_("flip-pending", switch.unfreeze, ME, self.h)
                self.kept(was)
                got = self.flip()
                self.assertEqual((got["ok"], sum(got["moved"].values())), (True, 6 - n))
                self.assertNotIn("flip-pending", discard.would_refuse(self.h))
                self.kept(was)
                self.back()
                self.assertEqual({p: b for p, b in self.tree().items() if ".aside-" not in p}, was)

    def bars_(self, word, fn, *args):
        with self.assertRaises(Refused) as e:
            fn(*args)
        self.assertIn(word, str(e.exception))

    def test_nothing_else_is_moved(self):
        self.killed("flip", "flip-move")
        f = next(f for f in self.newest()["files"] if not os.path.lexists(f["path"]))
        self.text((f["path"],), "a file that came since")
        was = self.tree()
        got = self.flip()
        self.assertEqual((got["ok"], got["late"], sum(got["moved"].values())), (False, 1, 5))
        self.assertEqual(self.read(f["path"]), b"a file that came since")
        self.kept(was)
        self.assertEqual(self.back()["set_aside"], 1)
        self.kept(was)

    def test_a_file_changed_since_stops_it(self):
        self.killed("flip", "flip-move")
        f = [f for f in self.newest()["files"] if os.path.lexists(f["path"])][-1]
        self.text((f["path"],), "written by hand since")
        self.bars("file-changed")
        was = self.tree()
        self.assertEqual(self.back()["set_aside"], 1)
        self.kept(was)
        self.assertEqual(self.record(), "files")

    def test_the_way_back_from_it(self):
        was = self.tree()
        self.killed("flip", "flip-move-3")
        self.assertEqual(sum(self.back()["returned"].values()), 3)
        self.assertEqual((self.tree(), self.record()), (was, "files"))


class Back(Base):
    def test_every_file_as_it_was(self):
        was = self.tree()
        self.flip()
        got = self.back()
        self.assertEqual(got, {"ok": True, "record": "files", "returned": CLASSES, "rewritten": {}})
        self.assertEqual((self.tree(), self.record()), (was, "files"))
        win = json.loads(flip._meta(self.conn(), "flip_windows"))
        self.assertEqual(len(win), 1)
        self.assertGreater(win[0]["back"], win[0]["flip"])
        self.bars("not-store", self.back)
        self.assertTrue(self.flip()["ok"])                               # and again, the same import

    def test_a_board_write_is_in_the_file(self):
        was = self.tree()
        self.flip()
        self.claim()
        want = carry.export_state(self.conn(), "board", "pB")
        got = self.back()
        self.assertEqual((got["rewritten"], sum(got["returned"].values())), ({"board": 1}, 5))
        self.assertEqual(self.read(self.board_path()), want)
        jobs = json.loads(want)["jobs"]
        self.assertEqual([j["state"] for j in jobs.values()], ["claimed"])
        self.kept(was)
        self.assertEqual(carry.compare(self.h), {"differing": {}, "not_carried": {}})
        self.assertNotIn("written", discard.would_refuse(self.h))        # it is in the files

    def test_each_other_class(self):
        self.flip()
        data = inhand_rows.export(self.conn(), "pB")
        new = json.loads(json.dumps(data))
        made.hinhand.add(new, "work of the night", LATER)
        inhand_rows.save(ME, "pB", data, new, home=self.h)
        body, seq = inhand_rows.session_get(self.conn(), "sess1")
        body["launches"].append({"id": "x9", "kind": "k", "at": LATER})
        inhand_rows.session_put(ME, "sess1", body, seq, home=self.h)
        for kind, id_, body in (("smoke", "pB", {"records": {}, "more": 1}), ("reach", "pB", {"readings": [
                {"key": "k1"}, {"key": "k2"}]}), ("progress", "s1", {**made.PROGRESS, "rev": 2})):
            self.put("doc", {"owner": core.DEFAULT_OWNER, "kind": kind, "id": id_}, {"body": json.dumps(body)})
        want = {(c, k): carry.export_state(self.conn(), c, k) for c, k in (
            ("inhand", "pB"), ("launches", "sess1"), ("smoke", "pB"), ("reach", "pB"), ("progress", "s1"))}
        got = self.back()
        self.assertEqual(got["rewritten"], {c: 1 for c, _ in want})
        self.assertEqual({k: self.read(self.files()[k][0]) for k in want}, want)

    def test_a_session_and_a_sitting_that_came_after(self):
        self.flip()
        self.dir("home", "brief", "a", "sessions", "sess9")              # another project's, that never launched
        d = self.dir("home", "brief", "p", "sessions", "sess9")
        self.text((d, "launches.json.lock"), "")
        rows = [{"id": "n1", "kind": "k", "at": LATER}]
        inhand_rows.session_put(ME, "sess9", {"launches": rows}, None, home=self.h)
        inhand_rows.session_put(ME, "sess8", {"launches": []}, None, home=self.h)
        self.dir("served", "sittings", "s2")
        self.put("doc", {"owner": core.DEFAULT_OWNER, "kind": "progress", "id": "s2"},
                 {"body": json.dumps({**made.PROGRESS, "sitting": "s2"})})
        got = self.back()
        self.assertEqual(got["rewritten"], {"launches": 1, "progress": 1})
        self.assertEqual(json.loads(self.read(os.path.join(d, "launches.json"))), rows)
        self.assertEqual(json.loads(self.read(os.path.join(self.tmp, "served", "sittings", "s2", "speaker",
                                                           "progress.json")))["sitting"], "s2")

    def test_rows_with_no_file_to_go_to_stop_it(self):
        self.flip()
        inhand_rows.session_put(ME, "sess9", {"launches": [{"id": "n1"}]}, None, home=self.h)
        self.bars("no-place", self.back)
        self.dir("home", "brief", "p", "sessions", "sess9")
        self.assertEqual(self.back()["rewritten"], {"launches": 1})

    def test_a_job_of_a_board_not_carried_stops_it(self):
        self.flip()
        self.put("job", {"id": "j-made-up"}, {"sitting": "pA", "kind": "fetch", "state": "done", "body": "{}"})
        self.bars("no-place", self.back)

    def test_a_content_row_stops_it(self):
        self.flip()
        self.put("line", {"owner": core.DEFAULT_OWNER, "id": "L-made-up"}, {"state": "open"})
        self.assertIn("line 1", self.bars("record-written", self.back))
        self.bars("record-written", self.back, page_restored=True)

    def test_another_doc_stops_it(self):
        self.flip()
        self.put("doc", {"owner": core.DEFAULT_OWNER, "kind": "answer", "id": "made-up"}, {"body": "{}"})
        self.bars("record-written", self.back)

    def test_an_ack_of_the_page_stops_it(self):
        for name, stops in (("explore/x", False), ("ordo/current", True), ("lines/L1", True)):
            with self.subTest(name):
                self.flip()
                core.attempt("project", project.HOOK, name.encode(), lambda t: t.put(
                    "projection", {"name": name}, {"seq": 1, "at": NOW}), home=self.h)
                project.ack(name, LATER, self.h)
                if stops:
                    self.bars("page-projected", self.back)
                self.assertTrue(self.back(page_restored=stops)["ok"])

    def test_a_page_document_with_no_ack_stops_it(self):
        """Projected and set in the page while the store is locked, or cannot be opened: no ack is kept."""
        db = paths.db(self.h)

        def locked():
            c = sqlite3.connect(db, isolation_level=None)
            c.execute("BEGIN IMMEDIATE")
            try:
                with self.assertRaises(StoreFail):
                    project.ack("ordo/session", LATER, self.h)
            finally:
                c.execute("ROLLBACK")
                c.close()

        def not_there():
            os.rename(db, db + ".away")
            try:
                with self.assertRaises(StoreFail):
                    project.ack("ordo/session", LATER, self.h)
            finally:
                os.rename(db + ".away", db)
        for n, fault in enumerate((locked, not_there)):
            with self.subTest(fault.__name__):
                self.flip()
                d = os.path.join(self.tmp, "page%d" % n)
                os.mkdir(d, 0o700)
                with mock.patch.object(project, "_require_page_unmoved"), \
                        mock.patch.object(project, "_project_here", lambda home: "pB"):
                    self.assertIn("ordo/session.json", project.project_ordo(ME, d, self.h)["files"])
                fault()
                self.assertEqual(self.conn().execute("SELECT acked_at FROM projection WHERE name='ordo/session'")
                                 .fetchone(), (None,))
                self.assertIn("page documents 1", self.bars("page-projected", self.back))
                self.assertTrue(self.back(page_restored=True)["ok"])

    def test_a_projection_of_an_earlier_flip_stops_it(self):
        """Its file may be set in the page after the later flip and the ack lost: no row tells, so it is not passed."""
        self.flip()
        self.projected()
        self.back(page_restored=True)
        self.flip()
        self.assertIn("page documents of before this flip 1", self.bars("page-projected", self.back))
        self.assertTrue(self.back(page_restored=True)["ok"])

    def test_a_projection_of_a_store_set_aside_stops_it(self):
        self.flip()
        self.projected()
        self.back(page_restored=True)
        name = discard.discard(ME, self.h)["kept"]
        self.import_()
        self.flip()
        self.assertEqual(self.conn().execute("SELECT count(*) FROM projection").fetchone(), (0,))
        self.assertIn("page documents of before this flip 1", self.bars("page-projected", self.back))
        kept = os.path.join(discard.kept_dir(self.h), name)
        for what in (os.path.join(kept, "store.db"), kept):              # it cannot be read; it is not there
            with self.subTest(os.path.basename(what) == name):
                os.rename(what, self.tmp + "/away")
                self.assertIn("not readable 1", self.bars("page-projected", self.back))
                os.rename(self.tmp + "/away", what)
        self.assertTrue(self.back(page_restored=True)["ok"])

    def test_a_store_set_aside_that_projected_nothing_does_not_stop_it(self):
        discard.discard(ME, self.h)
        self.import_()
        self.flip()
        self.assertTrue(self.back()["ok"])

    def test_a_restored_store_stops_it(self):
        """The rows after its backup are gone, a projection's among them."""
        self.flip()
        copy = os.path.join(self.tmp, "copy.db")
        with contextlib.closing(sqlite3.connect(paths.db(self.h))) as c, contextlib.closing(sqlite3.connect(copy)) as d:
            c.backup(d)
        self.projected()
        core.restore(copy, self.h)
        self.assertEqual(self.conn().execute("SELECT count(*) FROM projection").fetchone(), (0,))
        self.assertIn("stores restored", self.bars("page-projected", self.back))
        self.assertTrue(self.back(page_restored=True)["ok"])

    def set_aside(self, act=None):
        """A store set aside, `act` done in it before, and a new one flipped; the kept store's database."""
        if act:
            act()
        name = discard.discard(ME, self.h)["kept"]
        self.import_()
        self.flip()
        self.assertEqual(self.conn().execute("SELECT (SELECT count(*) FROM projection), (SELECT count(*) FROM txn WHERE "
                                             "kind='restore')").fetchone(), (0, 0))
        return os.path.join(discard.kept_dir(self.h), name, "store.db")

    def test_a_restore_inside_a_store_set_aside_stops_it(self):
        """N2: what it projected after the backup is in no row of it, nor of the store after it."""
        def act():
            copy = os.path.join(self.tmp, "copy.db")
            with contextlib.closing(sqlite3.connect(paths.db(self.h))) as c, \
                    contextlib.closing(sqlite3.connect(copy)) as d:
                c.backup(d)
            core.restore(copy, self.h)
        self.set_aside(act)
        self.assertIn("(stores restored or not readable 1)", self.bars("page-projected", self.back))
        self.assertTrue(self.back(page_restored=True)["ok"])

    def test_a_store_set_aside_with_rows_not_folded_in_stops_it(self):
        """N6: a projection that stands in the -wal alone, which an immutable read does not see."""
        db = self.set_aside()
        with contextlib.closing(sqlite3.connect(db, isolation_level=None)) as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            old = self.read(db)
            c.execute("INSERT INTO change (seq, n, tbl, key, op) VALUES (1, 999, 'projection', "
                      "'{\"name\": \"ordo/current\"}', 'ins')")
            wal = self.read(db + "-wal")
        self.assertTrue(wal)
        with open(db, "wb") as fh:
            fh.write(old)
        with contextlib.closing(core._ro_immutable(db)) as k:
            self.assertEqual(flip._projected(k, 0), set())
        for suffix, there, stops in (("-wal", wal, True), ("-wal", b"", False), ("-journal", b"x", True)):
            with self.subTest(suffix, stops=stops):
                with open(db + suffix, "wb") as fh:
                    fh.write(there)
                if stops:
                    self.assertIn("(stores restored or not readable 1)", self.bars("page-projected", self.back))
                    os.unlink(db + suffix)
        self.assertTrue(self.back()["ok"])

    def test_kept_stores_that_cannot_be_listed_stop_it(self):
        self.set_aside()
        with mock.patch.object(flip.ids, "kept_dirs", side_effect=PermissionError(13, "made up")):
            self.assertIn("stores restored or not readable", self.bars("page-projected", self.back))
        self.assertTrue(self.back()["ok"])

    def test_the_refusal_for_the_page_names_its_way_through(self):
        """N1: the flag, and whose word passing it is; not where the page is not what stops it."""
        self.flip()
        self.put("line", {"owner": core.DEFAULT_OWNER, "id": "L-made-up"}, {"state": "open"})
        self.assertNotIn("--page-restored", self.bars("record-written", self.back))
        self.projected()
        said = self.bars("page-projected, record-written", self.back)
        for words in ("--page-restored passes page-projected:", "the owner has looked at the page and it is as it was "
                      "before the flip", "the owner's word", "wanted at every flip-back once anything was projected or a "
                      "store restored"):
            self.assertIn(words, said)

    def test_a_stranger_is_kept(self):
        was = self.tree()
        self.flip()
        self.text((self.board_path(),), "a board an older session began")
        got = self.back()
        self.assertEqual((got["returned"], got["set_aside"]), (CLASSES, 1))
        now = self.tree()
        self.assertIn(b"a board an older session began", now.values())
        self.assertEqual({p: b for p, b in now.items() if ".aside-" not in p}, was)

    def test_a_file_set_aside_and_lost_or_damaged_comes_from_the_rows(self):
        was = self.tree()
        self.flip()
        by = {f["class"]: f for f in self.newest()["files"]}
        os.unlink(by["smoke"]["aside"])
        self.text((by["inhand"]["aside"],), "damaged")
        got = self.back()
        self.assertEqual(got["rewritten"], {"smoke": 1, "inhand": 1})
        self.assertEqual({p: b for p, b in self.tree().items() if ".aside-" not in p}, was)

    def test_a_flip_that_is_not_the_list_s(self):
        self.flip()
        todo = self.newest()
        self.write((self.lists()[-1],), {**todo, "after": 10 ** 6})
        self.bars("no-flip", self.back)
        self.write((self.lists()[-1],), todo)
        os.rename(self.lists()[-1], os.path.join(self.tmp, "away.json"))
        self.bars("no-flip", self.back)


class KilledBack(Base):
    def test_after_each_move(self):
        was = self.tree()
        self.flip()
        self.claim()
        want = carry.export_state(self.conn(), "board", "pB")
        for point in ["flipback-list", "flipback-move"] + ["flipback-move-%d" % i for i in range(2, 7)] + ["flipback-moved", "flag-between"]:
            with self.subTest(point):
                self.killed("back", point)
                self.kept(was)
                if point == "flag-between":
                    with self.assertRaisesRegex(record.RecordFault, "differs"):
                        self.flip()
                else:
                    self.assertEqual(self.record(), "store")
                    got = switch.check_cmd(ME)                           # a way back that was cut off is told as one
                    self.assertEqual((got["flip_pending"], got["flip_begun"]), (True, "flip-back"))
                self.assertTrue(self.back()["ok"])
                got = switch.check_cmd(ME)
                self.assertEqual((got["flip_pending"], got["flip_begun"]), (False, None))
                self.assertEqual(self.record(), "files")
                live = {p: b for p, b in self.tree().items() if ".aside-" not in p}
                self.assertEqual(live, {**was, self.board_path(): want})
                self.kept(was)
                was = live
                self.flip()
                self.claim_again()
                want = carry.export_state(self.conn(), "board", "pB")

    def claim_again(self):
        """Another write of the board in the next window: the claimed job done, or claimed anew."""
        c = core.open_store(self.h, "ro")
        try:
            old = board_rows.load(c, "pB")
        finally:
            c.close()
        jid = sorted(old.jobs)[0]
        new = hboard.Board(old.meta, {jid: {**old.jobs[jid], "inputs": {"tabs": "t%d" % old.rev}}}, old.rev, [])
        board_rows.commit(ME, old, new, LATER, home=self.h, sitting="pB")

    def test_between_the_setting_aside_and_the_writing(self):
        self.killed("flip", "flip-flag")                                 # the board stands in its place
        was = self.tree()
        self.claim()
        want = carry.export_state(self.conn(), "board", "pB")
        self.killed("back", "flipback-aside")
        self.assertFalse(os.path.lexists(self.board_path()))
        self.kept(was)
        self.bars("not-files")                                           # the flip is not to be gone on with
        self.assertEqual(self.back()["rewritten"], {"board": 1})
        self.assertEqual(self.read(self.board_path()), want)
        self.kept(was)

    def test_a_row_between_the_files_and_the_flag(self):
        was = self.tree()
        self.flip()
        real = record.set_flag

        def between(*a, **kw):
            self.claim()
            return real(*a, **kw)
        with mock.patch.object(record, "set_flag", between), self.assertRaisesRegex(Refused, "written-meanwhile"):
            self.back()
        self.assertEqual(self.record(), "store")
        self.kept(was)
        want = carry.export_state(self.conn(), "board", "pB")
        self.assertNotEqual(self.read(self.board_path()), want)
        got = self.back()
        self.assertEqual((got["rewritten"], got["returned"]), ({"board": 1}, {}))
        self.assertEqual(self.read(self.board_path()), want)
        self.kept(was)

    def test_an_ack_between_the_files_and_the_flag(self):
        self.flip()
        real = record.set_flag

        def between(*a, **kw):
            core.attempt("project", project.HOOK, b"made up", lambda t: t.put(
                "projection", {"name": "ordo/current"}, {"seq": 1, "at": NOW, "acked_at": LATER}), home=self.h)
            return real(*a, **kw)
        with mock.patch.object(record, "set_flag", between), self.assertRaisesRegex(Refused, "written-meanwhile"):
            self.back()
        self.assertEqual(self.record(), "store")
        self.bars("page-projected", self.back)

    def test_a_projection_between_the_files_and_the_flag(self):
        self.flip()
        real = record.set_flag

        def between(*a, **kw):
            self.projected()
            return real(*a, **kw)
        with mock.patch.object(record, "set_flag", between), self.assertRaisesRegex(Refused, "written-meanwhile"):
            self.back()
        self.assertEqual(self.record(), "store")
        self.bars("page-projected", self.back)


class ListBegunLater(Base):
    """The notebook's own project had no list of work in hand at the import: whenever one is begun, it is the store's."""
    OWN = "notebook:%s#mine" % DOC

    def imported(self):
        core.merge_state({"projects": {"pA": self.a, self.OWN: self.b}}, self.h)
        self.aside = os.path.join(self.tmp, "inhand.json")
        os.rename(os.path.join(self.b, "inhand.json"), self.aside)
        super().imported()

    def sent(self):
        """The page's row of the session, as it would be projected now."""
        with mock.patch.object(project, "_project_here", lambda home: self.OWN):
            return project._session_doc(self.conn(), NOW, self.h)

    def test_before_the_flip(self):
        os.rename(self.aside, os.path.join(self.b, "inhand.json"))
        self.bars("differing")
        self.assertTrue(carry.carry(ME, self.h)["ok"])
        self.assertEqual(self.flip()["left_on_files"], {})
        self.assertIn("a made-up piece of work", json.dumps(self.sent()))

    def test_after_the_flip(self):
        self.assertEqual(self.flip()["left_on_files"], {})
        self.assertIsNone(self.sent())
        with mock.patch.dict(os.environ, {"PRINCIPAL_HOME": self.h}):
            self.assertTrue(hinhand.kept(self.b))                      # its tool writes the rows, no file
        new = hinhand.empty()
        hinhand.add(new, "begun at the store", LATER)
        inhand_rows.save(ME, self.OWN, {}, new, home=self.h)
        self.assertIn("begun at the store", json.dumps(self.sent()))
        got = self.back()
        self.assertEqual(got["rewritten"], {"inhand": 1})
        self.assertIn(b"begun at the store", self.read(os.path.join(self.b, "inhand.json")))

    def test_a_list_left_on_its_file_is_never_an_old_row_on_the_page(self):
        self.flip()
        os.rename(self.aside, os.path.join(self.b, "inhand.json"))
        c = core._connect(paths.db(self.h), "rw", 1000)
        c.execute("UPDATE meta SET v=json_set(v, '$.inhand', json('[]')) WHERE k='carried'")
        c.commit()
        c.close()
        with self.assertRaisesRegex(Refused, "^session-on-files: ") as e:
            self.sent()
        self.assertNotIn(self.tmp, str(e.exception))


class TwoProjects(Base):
    """Two checkouts of the one notebook, each its own project with files of its own, and one of them with no board."""
    FIRST, SECOND = "barn", "mill"                                     # by name; `b` alone has a board
    HAS_BOARD, RUN_IN = FIRST, SECOND

    def setUp(self):
        self.roots, self.key = {}, {}
        super().setUp()

    def imported(self):
        for n in (self.FIRST, self.SECOND):
            self.roots[n] = self.dir("checkouts", n)
            self.write((self.roots[n], ".principal", "notebook.json"), {"artifact": DOC, "project": n})
            self.key[n] = state.project_key(self.roots[n])
        other = self.SECOND if self.HAS_BOARD == self.FIRST else self.FIRST
        self.at = {self.HAS_BOARD: self.b, other: self.a}
        core.merge_state({"projects": {self.key[n]: d for n, d in self.at.items()}}, self.h)
        self.other = self.SECOND if self.RUN_IN == self.FIRST else self.FIRST
        self.inhand(self.a, "work of " + other, NOW)
        self.write((self.a, "smoke.json"), {"records": {other: {}}})
        self.write((self.a, "reach-readings.json"), {"readings": [{"key": other}]})
        super().imported()

    @contextlib.contextmanager
    def session(self, name):
        """A session's own directory and home."""
        was, env = os.getcwd(), {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "PRINCIPAL_CONFIG_DIR")}
        os.chdir(self.roots[name])
        try:
            with mock.patch.dict(os.environ, {**env, "PRINCIPAL_HOME": self.h}, clear=True):
                yield self.at[name]
        finally:
            os.chdir(was)

    def add(self, name, words):
        """As `principal inhand add` does."""
        with self.session(name) as d, mock.patch.object(roles, "resolve_actor", lambda: ME), hinhand.locked(d):
            data = hinhand.load(d)
            hinhand.add(data, words, LATER)
            hinhand.changed(data, LATER)
            hinhand.save(d, data)

    def texts(self, name):
        with self.session(name) as d:
            return [e["text"] for e in hinhand.load(d)["in_hand"]]

    def page(self, name):
        with self.session(name):
            return [e["text"] for e in project._session_doc(self.conn(), NOW, self.h)["in_hand"]]

    def test_the_night(self):
        here, there = self.RUN_IN, self.other
        mine, theirs = self.texts(here), self.texts(there)
        self.assertEqual(len({*mine, *theirs}), 2)
        self.add(here, "the switch night")                              # step 1, after the first copy
        was = self.tree()
        with self.session(here):
            got = carry.carry(ME, self.h)
            self.assertEqual((got["ok"], got["not_carried"], got["left_on_files"]), (True, {}, {}))
            self.assertEqual(self.tree(), was)
            got = self.flip()
        self.assertEqual((got["ok"], got["left_on_files"], got["moved"]["inhand"]), (True, {}, 2))
        self.kept(was)
        # at the store: each its own, read, written and shown
        self.assertEqual((self.texts(here), self.texts(there)), (mine + ["the switch night"], theirs))
        self.assertEqual((self.page(here), self.page(there)), (mine + ["the switch night"], theirs))
        self.add(there, "a later piece")
        self.assertEqual((self.page(here), self.page(there)), (mine + ["the switch night"], theirs + ["a later piece"]))
        for n in (here, there):
            with self.session(n) as d:
                self.assertEqual(sorted(smoke.load(d)["records"]), [n] if d == self.a else [])
                self.assertEqual([r["key"] for r in self.stored_reach(n)], [n if d == self.a else "k1"])
        self.kept(was)
        # and back
        got = self.back()
        self.assertEqual(got["rewritten"], {"inhand": 1})
        self.kept(was)
        now = self.tree()
        path = os.path.join(self.at[there], "inhand.json")
        self.assertEqual({p: b for p, b in now.items() if ".aside-" not in p and p != path},
                         {p: b for p, b in was.items() if p != path})
        self.assertEqual((self.texts(here), self.texts(there)), (mine + ["the switch night"], theirs + ["a later piece"]))
        self.add(there, "on its file again")
        self.assertIn("on its file again", self.texts(there))

    def stored_reach(self, name):
        return doc_rows.get(self.conn(), "reach", self.key[name])[0]["readings"]

    def test_the_project_is_not_told(self):
        """No directory of a recorded project: refused, and no list is taken for the page."""
        self.flip()
        self.roots["elsewhere"] = self.dir("checkouts", "elsewhere")
        self.at["elsewhere"] = None
        with self.session("elsewhere"), self.assertRaisesRegex(Refused, "^session-no-project: ") as e:
            project._session_doc(self.conn(), NOW, self.h)
        self.assertNotIn(self.tmp, str(e.exception))


class TwoProjectsTheOtherBoard(TwoProjects):
    HAS_BOARD, RUN_IN = TwoProjects.SECOND, TwoProjects.FIRST


class TwoProjectsRunWhereTheBoardIs(TwoProjects):
    HAS_BOARD, RUN_IN = TwoProjects.FIRST, TwoProjects.FIRST


class TwoProjectsRunWhereTheBoardIsBySecondName(TwoProjects):
    HAS_BOARD, RUN_IN = TwoProjects.SECOND, TwoProjects.SECOND


def _run(op):
    with no_sync():
        {"flip": flip.flip, "back": flip.flip_back}[op](ME, home=os.environ["PRINCIPAL_HOME"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["run"]:
        _run(sys.argv[2])
    else:
        unittest.main()
