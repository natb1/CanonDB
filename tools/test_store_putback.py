"""The way back of the swap, `switch put-back` (store/discard.py): made-up data, temporary homes. The helpers, and the
processes that are killed, are test_store_discard's."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import unittest
from unittest import mock

import store_testkit as kit
import test_store_discard as T
from test_store_discard import D, FI, core, record, who
from store.roles import Refused, StoreFail


class Back(T.Base):
    """A home whose first store was discarded, and whose second holds a new import."""

    def setUp(self):
        super().setUp()
        self.one_was, self.one_key, self.one_meta = self.facts(), self.state()[FI.STATE_KEY], self.meta()
        self.one = D.discard(who())["kept"]
        self.one_bytes = self.bytes_of(self.one)

    def second(self):
        T.imported(self.h, "two")
        self.two_was, self.two_key = self.facts(), self.state()[FI.STATE_KEY]

    def content(self, d):
        return {t: v for t, v in d["tables"].items() if t != "meta"}

    def live_is(self, was, key, report="store/s1/report.json"):
        """The live store holds that store's rows, all but the flag's, with its report and its key."""
        self.assertEqual(self.content(self.rows()), self.content(was["store/principal.db"]))
        self.assertEqual(self.rows()["schema"], was["store/principal.db"]["schema"])
        self.assertEqual(self.state().get(FI.STATE_KEY), key)
        self.assertEqual(self.state()["unrelated"], {"kept": True})
        if report in was:
            self.assertEqual(D._sha_file(FI.report_path(self.h)), was[report])
        else:
            self.assertFalse(os.path.exists(FI.report_path(self.h)))
        self.assertTrue(record.read(self.h).store)
        self.assertIsNone(D.pending(self.h))


class Whole(Back):
    def test_a_put_back_over_an_empty_store(self):
        was = self.facts()
        got = D.put_back(who())
        self.assertEqual(got["put_back"], self.one)
        self.assertRegex(got["kept"], r"-putback$")
        self.live_is(self.one_was, self.one_key)
        self.assertEqual(self.bytes_of(self.one), self.one_bytes)
        self.whole(got["kept"], was)
        self.assertIsNone(D._load(os.path.join(self.kept(got["kept"]), "state-key.json")))
        self.assertEqual(json.loads(self.meta()["discarded"]), [got["kept"]])

    def test_a_put_back_over_a_new_import_keeps_it(self):
        self.second()
        got = D.put_back(who(), name=self.one)
        self.live_is(self.one_was, self.one_key)
        self.whole(got["kept"], self.two_was)
        s1 = os.path.join(self.kept(got["kept"]), "s1")
        for f in ("report.json", "imported.json", "export.json"):
            self.assertEqual(D._sha_file(os.path.join(s1, f)), self.two_was["store/s1/" + f])
        self.assertEqual(sorted(os.listdir(FI.s1_dir(self.h))), ["lock", "report.json"])
        self.assertEqual(self.bytes_of(self.one), self.one_bytes)
        self.assertEqual(D.would_refuse(self.h), {})             # its import is known as its import again

    def test_put_back_twice_and_discard_again(self):
        self.second()
        p1 = D.put_back(who())["kept"]
        got = D.put_back(who(), name=p1)
        self.assertEqual(got["put_back"], p1)
        self.live_is(self.two_was, self.two_key)
        self.assertEqual(json.loads(self.meta()["discarded"]), [self.one, got["kept"]])
        name = D.discard(who())["kept"]
        self.whole(name, {"store/principal.db": self.rows(os.path.join(self.kept(name), "original.db"))})
        self.assertEqual(json.loads(self.meta()["discarded"]), [self.one, got["kept"], name])
        self.assertEqual(self.bytes_of(self.one), self.one_bytes)

    def test_a_second_put_back_needs_a_name(self):
        """D7: with none it would bring back the empty store the first one set aside."""
        empty = D.put_back(who())["kept"]
        self.refused("no-name", D.put_back, who())
        self.live_is(self.one_was, self.one_key)
        self.assertEqual(D.put_back(who(), name=empty)["put_back"], empty)
        self.assertEqual(self.content(self.rows())["node"]["rows"], 0)
        name = D.put_back(who(), name=self.one)["kept"]
        self.live_is(self.one_was, self.one_key)
        discarded = D.discard(who())["kept"]                     # after a discard the default is that store again
        self.assertNotEqual(discarded, name)
        self.assertEqual(D.put_back(who())["put_back"], discarded)

    def test_the_flag_is_the_present_one_and_the_import_s_rows_its_own(self):
        """Put back in another freeze: it carries the import_freeze it had, so it cannot be flipped as this one's."""
        for k, v in (("import_freeze", "new-one"), ("carried", "{}"), ("second_machine", "{}")):
            self.raw("INSERT INTO meta(k, v) VALUES(?, ?)", k, v)
        record.set_flag(T.TERMINAL, frozen="", home=self.h)
        T.freeze(self.h)
        self.raw("INSERT INTO meta(k, v) VALUES('second_machine', 'this freeze''s')")
        now = self.meta()
        self.assertNotEqual(now["freeze_id"], self.one_meta["freeze_id"])
        D.put_back(who())
        meta = self.meta()
        for k in record.FLAG + ("second_machine",):
            self.assertEqual(meta[k], now[k], k)
        self.assertEqual({k: v for k, v in meta.items() if k not in record.SWITCH_META},
                         {k: v for k, v in self.one_meta.items() if k not in record.SWITCH_META})
        self.assertNotIn("import_freeze", meta)

    def test_a_flag_row_the_present_store_lacks_is_not_brought_back(self):
        T.imported(self.h, "two")
        self.raw("INSERT INTO meta(k, v) VALUES('second_machine', 'of the old freeze')")
        name = D.discard(who())["kept"]
        self.raw("DELETE FROM meta WHERE k='second_machine'")
        D.put_back(who(), name=name)
        self.assertNotIn("second_machine", self.meta())


class Refusals(Back):
    def test_at_store(self):
        record.set_flag(T.TERMINAL, record="store", home=self.h)
        self.refused("not-files", D.put_back, who())

    def test_written(self):
        T.attempt(self.h, "import", T.IMPORT, lambda t: T.node(t, "gamma"))
        self.refused("written", D.put_back, who())
        self.refused("written", D.put_back, T.TERMINAL)

    def test_line_open_in_use_and_a_fault(self):
        with self.assertRaises(Refused):
            T.attempt(self.h, "write", T.TERMINAL, lambda t: T.node(t, "gamma"))
        self.refused("line-open", D.put_back, who())
        j = T.journal.journal(self.h)
        j.set(j.find(T.journal.lines(home=self.h)[0]["id"])[0], state="struck")
        with FI._lock(self.h):
            self.refused("in-use", D.put_back, who())
        core.merge_state({"freeze_id": "0" * 16}, self.h)
        self.refused("record-fault", D.put_back, who())

    def test_a_start_under_the_lock_is_no_open_line(self):
        self.assertIn("STORE UNREACHABLE", kit.start_under_lock(self.h))
        D.put_back(who())

    def test_not_frozen_is_no_bar(self):
        record.set_flag(T.TERMINAL, frozen="", home=self.h)
        D.put_back(who())
        self.assertIsNone(record.read(self.h).frozen)

    def test_a_kept_store_not_equal_to_its_manifest(self):
        for f in ("store.db", "report.json", "state-key.json", "ids.json"):
            with self.subTest(f):
                p = os.path.join(self.kept(self.one), f)
                shutil.copyfile(p, p + ".was")
                if f == "store.db":
                    c = sqlite3.connect(p)
                    c.execute("UPDATE thesis SET text='other' WHERE title='alpha-one'")
                    c.commit()
                    c.close()
                else:
                    with open(p, "a") as fh:
                        fh.write(" ")
                self.refused("kept-differs", D.put_back, who())
                os.replace(p + ".was", p)
        os.rename(os.path.join(self.kept(self.one), "ids.json"), os.path.join(self.tmp, "ids"))
        self.refused("kept-differs", D.put_back, who())

    def test_a_name_that_is_none(self):
        os.mkdir(os.path.join(D.kept_dir(self.h), "20260101T000000000Z-seq1-discard.part"))
        for n in ("..", "../kept/" + self.one, "20260101T000000000Z-seq1-discard", "20260101T000000000Z-seq1-discard.part",
                  self.kept(self.one)):
            self.refused("no-kept", D.put_back, who(), name=n)
        self.raw("DELETE FROM meta WHERE k='discarded'")
        self.refused("no-kept", D.put_back, who())


class Kills(Back):
    def test_every_step(self):
        """Killed after each step, run again by the same session with no kind, and once put back."""
        self.second()
        base = os.path.join(self.tmp, "base")
        shutil.copytree(self.h, base)
        for n in [str(i) for i in range(1, 11)] + ["5a", "5b", "5c", "7a", "8a"]:
            with self.subTest(n):
                shutil.rmtree(self.h)
                shutil.copytree(base, self.h)
                self.run_("put-back", "putback-" + n, name=self.one)
                step = int(n[0]) if n != "10" else 10
                begun, = (f for f in os.listdir(D.kept_dir(self.h)) if f not in (D.PENDING, self.one))
                if step < 4:
                    self.assertEqual(self.rows(), self.two_was["store/principal.db"])
                elif step < 10:
                    self.assertEqual(self.words(D.discard, who()), ["swap-pending"])
                    self.assertEqual(self.words(D.put_back, who("B")), ["swap-pending"])
                    self.assertEqual(self.words(D.put_back, who(), name="another"), ["swap-pending"])
                if n in ("7", "8", "8a"):                        # nothing is offered: the key still stands
                    self.assertEqual(self.state()[FI.STATE_KEY], self.two_key)
                if step == 10:
                    name = begun
                else:
                    name = self.run_("put-back", name=self.one if step < 4 else None)["kept"]
                self.assertEqual(name == begun or begun == name + ".part", step >= 4)
                self.live_is(self.one_was, self.one_key)
                self.whole(name, self.two_was)
                self.assertEqual(self.bytes_of(name)["s1/report.json"], self.two_was["store/s1/report.json"])
                self.assertEqual(sorted(os.listdir(os.path.join(self.kept(name), "s1"))),
                                 ["export.json", "imported.json", "report.json"])
                self.assertEqual("stale-new.db" in os.listdir(self.kept(name)), step == 3)
                self.assertEqual(self.bytes_of(self.one), self.one_bytes)
                kept = self.bytes_of(name)
                self.run_("put-back", name=name)
                self.live_is(self.two_was, self.two_key)
                self.assertEqual(self.bytes_of(name), kept)

    def test_a_late_write_moves_all_back(self):
        self.second()
        for n in ("6", "7a"):
            with self.subTest(n):
                self.run_("put-back", "putback-" + n, name=self.one)
                with open(core.paths.db(self.h) + "-wal", "w") as fh:
                    fh.write("planted")
                self.assertEqual(self.words(D.put_back, who()), ["late-write"])
                self.live_is(self.two_was, self.two_key)
                self.assertEqual(self.rows(), self.two_was["store/principal.db"])
                self.assertEqual(self.bytes_of(self.one), self.one_bytes)

    def test_the_new_file_must_be_the_kept_store_s(self):
        """Read back before it goes live, and again after."""
        real = D._backup_into

        def other(src, path):
            real(src, path)
            if path.endswith(".new"):
                c = sqlite3.connect(path)
                c.execute("UPDATE thesis SET text='other' WHERE title='alpha-one'")
                c.commit()
                c.close()
        was = self.rows()
        with mock.patch.object(D, "_backup_into", other), self.assertRaises(StoreFail) as cm:
            D.put_back(who())
        self.assertIn("did not read back", str(cm.exception))    # step 3: before anything has moved
        self.assertEqual(self.rows(), was)
        self.assertIsNone(D.pending(self.h))
        self.run_("put-back", "putback-6")
        c = sqlite3.connect(D._new_path(self.h))
        c.execute("UPDATE thesis SET text='other' WHERE title='alpha-one'")
        c.commit()
        c.close()
        self.assertEqual(self.words(D.put_back, who()), ["late-write"])
        self.assertEqual(self.rows(), was)


if __name__ == "__main__":
    unittest.main()
