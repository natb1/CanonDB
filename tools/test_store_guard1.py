"""Tests of guard 1 of the switch: the first import runs only while the record is the files and frozen on this notebook,
on a plan and a capture window of that same freeze; what it took and read is recorded; files set aside are known.

Temporary PRINCIPAL_HOME only; made-up data only.

Run: cd tools && python3 -m unittest test_store_guard1"""
import json
import os
import sqlite3
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from store import core, first_import, inhand_rows, paths, s1local, s1page  # noqa: E402
from store.roles import Refused  # noqa: E402
from hypo import inhand as hinhand  # noqa: E402
import test_store_import_fetch as fetch  # noqa: E402
import test_store_page_import as page  # noqa: E402
import test_store_s1local as local  # noqa: E402
from test_store_first_import import freeze  # noqa: E402

OTHER = "https://x.invalid/artifact/docother0123456789ab"
DISCARD = "store.discard"


def meta(home, key):
    c = core.open_store(home, "ro")
    try:
        row = c.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return row[0] if row else None
    finally:
        c.close()


def set_meta(home, **kv):
    """The store's side of the flag alone, by hand."""
    c = sqlite3.connect(paths.db(home))
    try:
        c.executemany("INSERT OR REPLACE INTO meta(k, v) VALUES(?, ?)", list(kv.items()))
        c.commit()
    finally:
        c.close()


def not_frozen(h):
    freeze(h, "")


def other_document(h):
    freeze(h, OTHER)


def at_store(h):
    set_meta(h, record="store")
    core.merge_state({"record": "store"}, h)


def faulty(h):
    set_meta(h, record="store")                                   # state.json still says files


#: how the flag stands -> the word every form refuses by
STANDS = ((not_frozen, "not-frozen"), (other_document, "not-frozen"), (at_store, "not-frozen"),
          (faulty, "record-fault"))


class Refuses(fetch.Fetch):
    """The plan, the window, its check and the run, each called as the command calls it."""

    def setUp(self):
        super().setUp()
        self.scr = os.path.dirname(self.coord)

    def state_(self):
        return first_import.state(self.ph, self.env, self.project)

    def ask(self, fn, *a, **kw):
        self.permit()
        return fn(*a, env=self.env, home=self.ph, cwd=self.project, **kw)

    def nothing(self):
        self.assertEqual(self.count("SELECT count(*) FROM node"), 0)
        self.assertEqual(self.count("SELECT count(*) FROM txn WHERE kind='import'"), 0)

    def says(self, word, fn, *a, **kw):
        with self.assertRaises(Refused) as cm:
            self.ask(fn, *a, **kw)
        self.assertIn(word, str(cm.exception))
        for one in (fetch.DOC, "docother0123456789ab", self.fid):
            self.assertNotIn(one, str(cm.exception))

    def test_state_and_the_same_frozen(self):
        self.assertEqual(self.state_()["state"], "offered")
        for how, word in STANDS:
            with self.subTest(how=how.__name__):
                how(self.ph)
                st = self.state_()
                self.assertEqual(st["state"], "not-covered")
                self.assertTrue(st["why"].startswith(word + ": "), st)
                self.assertNotIn(fetch.DOC, st["why"])
                self.reset()
        self.assertEqual(self.state_()["state"], "offered")

    def test_the_notebook_named_by_its_other_address(self):
        long, short = "f0e1d2c3-aaaa-4bbb-8ccc-0000000000aa", "WkDgykNX5Knm7Hzv1BMgxy"
        for named, kept in ((long, short), (short, long)):
            with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
                json.dump({"artifact": "https://example.invalid/artifact/" + named, "ai_root": []}, fh)
            freeze(self.ph, "")
            freeze(self.ph, kept)
            self.assertEqual(self.state_()["state"], "offered")
            nb = first_import.read_notebook(self.env, self.project)
            self.assertEqual(nb["document"], long)
            self.assertTrue(first_import.frozen_here(self.ph, nb["document"]))

    def reset(self):
        """Frozen on the notebook again, whatever a case left."""
        set_meta(self.ph, record="files")
        core.merge_state({"record": "files"}, self.ph)
        freeze(self.ph, fetch.ART)

    def test_plan_writes_and_probes_nothing(self):
        for how, word in STANDS:
            with self.subTest(how=how.__name__):
                how(self.ph)
                first_import.page_probe = lambda *a, **k: self.fail("the page was probed")
                self.says(word, first_import.plan, self.opening_list(), self.plan_dir, "s1")
                self.assertFalse(os.path.exists(self.plan_dir))
                self.reset()

    def test_window_not_opened(self):
        for how, word in STANDS:
            with self.subTest(how=how.__name__):
                how(self.ph)
                self.says(word, first_import.capture_open, self.scr)
                self.assertFalse(os.path.exists(s1page.root(self.ph)))
                self.assertFalse(os.path.exists(os.path.join(self.scr, "speaker")))
                self.reset()
        self.assertTrue(self.ask(first_import.capture_open, self.scr)["ok"])

    def test_check_reads_nothing(self):
        for how, word in STANDS:
            with self.subTest(how=how.__name__):
                self.ask(first_import.capture_open, self.scr)
                how(self.ph)
                with mock.patch.object(s1page, "check", side_effect=AssertionError("the captures were read")):
                    self.says(word, first_import.capture_check)
                self.assertTrue(os.path.isdir(s1page.root(self.ph)))              # read-only: the window stands
                self.reset()

    def test_run_lifts_nothing(self):
        for how, word in STANDS:
            with self.subTest(how=how.__name__):
                jobs = self.fetched()
                how(self.ph)
                with mock.patch.object(first_import, "gather", side_effect=AssertionError("it was lifted")):
                    self.says(word, first_import.first_import, jobs)
                self.nothing()
                self.reset()

    # -- the flag between the plan's fetch and the commit
    def changed_before_the_transaction(self, change):
        jobs = self.fetched()
        real = first_import._withdraw_earlier

        def then_change(actor, home=None):                        # after every read, before the attempt
            change()
            return real(actor, home)
        with mock.patch.object(first_import, "_withdraw_earlier", then_change):
            with self.assertRaises(Refused) as cm:
                self.run_fi(jobs)
        self.nothing()
        self.assertIsNone(meta(self.ph, "import_freeze"))
        self.left()
        return str(cm.exception)

    def test_guard_in_the_transaction_sees_an_unfreeze(self):
        said = self.changed_before_the_transaction(lambda: freeze(self.ph, ""))
        self.assertIn("first-import not-frozen; nothing imported", said)
        self.assertEqual(first_import.read_report(self.ph)["fault"]["class"], "not-frozen")

    def test_guard_in_the_transaction_sees_a_new_freeze(self):
        def again():
            freeze(self.ph, "")
            freeze(self.ph, fetch.ART)
        self.assertIn("first-import other-freeze; nothing imported", self.changed_before_the_transaction(again))

    def test_guard_in_the_transaction_sees_a_fault(self):
        said = self.changed_before_the_transaction(lambda: core.merge_state({"record": "store"}, self.ph))
        self.assertIn("first-import record-fault; nothing imported", said)

    # -- of this freeze
    def refreeze(self):
        freeze(self.ph, "")
        new = freeze(self.ph, fetch.ART)
        self.assertNotEqual(new, self.fid)
        return new

    def test_a_plan_of_an_earlier_freeze(self):
        jobs = self.fetched()
        with open(os.path.join(self.plan_dir, "plan.json")) as fh:
            self.assertEqual(json.load(fh)["freeze_id"], self.fid)
        self.refreeze()
        self.assertEqual(self.state_()["state"], "offered")
        e = self.refused(jobs, "other-freeze")
        self.assertEqual(e.detail, "the plan was not made in this freeze")

    def test_a_plan_that_names_no_freeze(self):
        jobs = self.fetched()
        p = os.path.join(self.plan_dir, "plan.json")
        with open(p) as fh:
            pl = json.load(fh)
        del pl["freeze_id"]
        with open(p, "w") as fh:
            json.dump(pl, fh)
        self.refused(jobs, "other-freeze")

    def test_a_window_of_an_earlier_freeze(self):
        """The plan is of this freeze, so the window alone refuses: at its check and at the run."""
        self.ask(first_import.capture_open, self.scr)
        p = os.path.join(first_import.s1_dir(self.ph), first_import.WINDOW_FREEZE)
        with open(p) as fh:
            self.assertEqual(json.load(fh)["freeze_id"], self.fid)
        self.refreeze()
        self.says("other-freeze", first_import.capture_check)
        jobs = self.fetched()                                     # its plan removes the window: opened, and made old
        self.ask(first_import.capture_open, self.scr)
        with open(p) as fh:
            now = json.load(fh)
        with open(p, "w") as fh:
            json.dump(dict(now, freeze_id=self.fid), fh)
        e = self.refused(jobs, "other-freeze")
        self.assertEqual(e.detail, "the capture window was not opened in this freeze")

    def test_a_window_with_no_word_of_its_freeze(self):
        self.ask(first_import.capture_open, self.scr)
        os.unlink(os.path.join(first_import.s1_dir(self.ph), first_import.WINDOW_FREEZE))
        self.says("other-freeze", first_import.capture_check)

    # -- what it was of, and what it read
    def test_the_freeze_and_the_tabs_are_recorded(self):
        jobs = self.fetched()
        self.assertTrue(self.run_fi(jobs)["ok"])
        self.assertEqual(meta(self.ph, "import_freeze"), self.fid)
        self.assertEqual(core.read_state(self.ph)["first_import"]["freeze_id"], self.fid)
        rep = first_import.read_report(self.ph)
        self.assertEqual(rep["freeze_id"], self.fid)
        self.assertEqual(rep["sources"], {"tabs": {"t1": 3, "t2": 3, "t3": 3, "t4": 3}, "page": {}})
        c = core.open_store(self.ph, "ro")                        # the same tab ids and form as the store's own
        try:
            for extra, rev in c.execute("SELECT extra, rev FROM node"):
                self.assertEqual(rep["sources"]["tabs"][json.loads(extra)["tab"]], json.loads(rev))
        finally:
            c.close()

    # -- a swap of the store begun and not finished
    def test_a_pending_swap_refuses_every_form_and_removes_nothing(self):
        jobs = self.fetched()
        self.ask(first_import.capture_open, self.scr)
        rep = first_import.report_path(self.ph)
        with open(rep, "w") as fh:
            fh.write("{}\n")
        stub = types.ModuleType(DISCARD)
        stub.pending = lambda home: {"op": "discard"} if home == self.ph else None
        with mock.patch.dict(sys.modules, {DISCARD: stub}):
            self.assertTrue(self.state_()["why"].startswith("swap-pending: "))
            self.says("swap-pending", first_import.plan, self.opening_list(), self.plan_dir, "s1")
            self.says("swap-pending", first_import.capture_open, self.scr)
            self.says("swap-pending", first_import.capture_check)
            self.says("swap-pending", first_import.first_import, jobs)
            self.permit()
            with self.assertRaises(Refused) as cm:
                first_import.clean(self.env, self.ph)
            self.assertIn("swap-pending", str(cm.exception))
        self.nothing()
        self.assertTrue(os.path.exists(rep))
        self.assertTrue(os.path.isdir(s1page.root(self.ph)))
        self.assertTrue(os.path.exists(os.path.join(self.plan_dir, "plan.json")))


class Committed(page.P):
    """What committed is finished and cleaned with the flag unfrozen; the page's names, from its real captures."""

    def test_resume_and_clean_unfrozen_and_the_page_s_sources(self):
        self.opened()
        self.whole()
        self.assertNotEqual(self.jobs(PRINCIPAL_FAULT="kill_after_commit").returncode, 0)
        self.assertEqual(self.imports(), 1)
        freeze(self.h, "")
        self.assertEqual(self.check()["state"], "committed-unchecked")
        r = self.cmd()
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])
        self.assertTrue(self.js(r)["resumed"])
        self.assertEqual(self.check()["state"], "checked-ok")
        self.assertEqual(core.read_state(self.h)["first_import"]["freeze_id"], self.fid)       # the resume's too
        self.assertEqual(meta(self.h, "import_freeze"), self.fid)
        self.assertEqual(first_import.read_report(self.h)["sources"]["page"],
                         {"current": 3, "session": 1, "rule": 2, "l-a": 4, "l-b": 1})
        r = self.cmd("--clean")
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-600:])


class Carried(local.Local):
    """Two projects: every file of each is taken, and `carried` names, by class, whose were and nobody else's."""

    def test_carried_names_the_one_taken(self):
        os.unlink(os.path.join(self.stA, "inhand.json"))          # the one that has a list, not the first by order
        self.ok(self.run_fi())
        self.assertEqual(json.loads(meta(self.h, "carried")),
                         {"board": ["pA"], "inhand": ["pB"], "reach": [], "smoke": [], "launches": ["*"],
                          "progress": ["*"]})

    def test_of_two_both_are_named_and_the_rows_of_both_stand(self):
        """The flip moves the files of those named here, so each named has its own rows and each file's project is named."""
        for d, words in ((self.stA, "the first's"), (self.stB, "the second's")):
            data = hinhand.empty()
            hinhand.add(data, words, "2030-01-02T03:04:05Z")
            self.write(os.path.join(d, "inhand.json"), data)
        self.ok(self.run_fi())
        self.assertEqual(json.loads(meta(self.h, "carried"))["inhand"], ["pA", "pB"])
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        self.assertEqual(inhand_rows.projects(c), ["pA", "pB"])
        self.assertEqual({p: [e["text"] for e in inhand_rows.export(c, p)["in_hand"]] for p in ("pA", "pB")},
                         {"pA": ["the first's"], "pB": ["the second's"]})

    # -- files the flip set aside
    ASIDE = ".aside-20260101T000000Z"

    def aside_files(self):
        s = os.path.join(self.h, "brief", "pA", "sessions", "sessA")
        return (os.path.join(self.stA, "board.json"), os.path.join(self.stB, "inhand.json"),
                os.path.join(s, "launches.json"), os.path.join(self.scr, "speaker", "progress.json"),
                os.path.join(self.scr, "speaker", "unwritten", "note-z.md"), os.path.join(self.scr, "graph.json"),
                os.path.join(self.served, "sittings", "s1"), os.path.join(self.scr, "sealed", "review-z.md"),
                os.path.join(self.scr, "rows", "r9.json"))

    def test_each_place_counts_admin(self):
        def rows(sw):
            return sorted(json.dumps([t, k, v], sort_keys=True) for t, k, v in sw.rows)
        s1local.sweep(self.h)                                     # the first leaves the locks of what it read
        before = s1local.sweep(self.h)
        for f in self.aside_files():
            with self.subTest(at=os.path.relpath(f, self.tmp)):
                p = self.put(f + self.ASIDE, "not to be read")
                got = s1local.sweep(self.h)                       # red without: `local-unclassed`, or a row of it
                self.assertEqual(got.left["admin"], before.left["admin"] + 1)
                self.assertEqual(rows(got), rows(before))
                self.assertEqual({k: v for k, v in got.left.items() if k != "admin"},
                                 {k: v for k, v in before.left.items() if k != "admin"})
                os.unlink(p)

    def test_the_import_passes_with_all_of_them(self):
        for f in self.aside_files():
            self.put(f + self.ASIDE, "not to be read")
        self.ok(self.run_fi())

    def test_a_link_so_named_is_still_unclassed(self):
        os.symlink(self.stA, os.path.join(self.served, "sittings", "s9" + self.ASIDE))
        self.refused_with(self.run_fi(), "local-unclassed: 1")


if __name__ == "__main__":
    unittest.main()
