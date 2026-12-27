"""The frozen notebook (store/frozen.py): the single opening for its last line, the tabs' revisions saved and compared.
Made-up data and temporary homes only.

Run: cd tools && python3 -m unittest test_store_frozen"""
import datetime
import json
import os
import stat
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import record  # noqa: E402
from store import frozen, paths  # noqa: E402
from store.roles import Refused  # noqa: E402

ME = kit.actor("sitting", "sess-now")
USER = kit.actor("principal", "terminal")
DOC = "doc-made-up-1"


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        record.set_made_up(self.h, "files")
        record.set_flag(USER, frozen=DOC, home=self.h)
        self.d = os.path.join(self.h, "switch")
        self.open = os.path.join(self.d, "line-open.json")

    def refused(self, word, fn, *args, **kw):
        with self.assertRaises(Refused) as e:
            fn(*args, **kw)
        self.assertTrue(str(e.exception).startswith(word), str(e.exception))
        return str(e.exception)

    def js(self, path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def swap(self):
        os.makedirs(os.path.join(paths.store_dir(self.h), "kept"))
        with open(os.path.join(paths.store_dir(self.h), "kept", "PENDING.json"), "w") as fh:
            fh.write("{}")


class Line(Base):
    def test_open(self):
        got = frozen.line(ME, act="open", home=self.h)
        self.assertEqual(sorted(got), ["ok", "open", "until"])
        body = self.js(self.open)
        self.assertEqual((sorted(body), body["session"], body["doc"]), (["at", "doc", "session"], "sess-now", DOC))
        at, until = (datetime.datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (body["at"], got["until"]))
        self.assertEqual(until - at, datetime.timedelta(minutes=10))
        self.assertEqual(stat.S_IMODE(os.stat(self.open).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.d).st_mode), 0o700)

    def test_a_second_open_while_one_stands(self):
        frozen.line(ME, act="open", home=self.h)
        before = self.js(self.open)
        self.refused("line-open", frozen.line, kit.actor("sitting", "sess-other"), act="open", home=self.h)
        self.assertEqual(self.js(self.open), before)

    def test_an_expired_one_is_set_aside(self):
        frozen.line(ME, act="open", home=self.h)
        body = self.js(self.open)
        with open(self.open, "w", encoding="utf-8") as fh:
            json.dump({**body, "at": "2026-01-01T00:00:00Z"}, fh)
        frozen.line(ME, act="open", home=self.h)
        self.assertEqual(len([n for n in os.listdir(self.d) if ".expired-" in n]), 1)

    def test_no_open_after_done(self):
        frozen.line(ME, act="open", home=self.h)
        os.rename(self.open, self.open + ".used")                     # as the gate does
        self.assertEqual(frozen.line(ME, act="done", home=self.h), {"ok": True, "done": True, "already": False})
        self.refused("line-done", frozen.line, ME, act="open", home=self.h)
        self.assertFalse(os.path.exists(self.open))
        self.assertTrue(frozen.line(ME, act="done", home=self.h)["already"])

    def test_done_closes_an_unused_opening(self):
        frozen.line(ME, act="open", home=self.h)
        frozen.line(ME, act="done", home=self.h)
        self.assertFalse(os.path.exists(self.open))
        self.assertEqual(len([n for n in os.listdir(self.d) if ".closed-" in n]), 1)

    def test_a_new_freeze_has_its_own_line(self):
        frozen.line(ME, act="open", home=self.h)
        frozen.line(ME, act="done", home=self.h)
        record.set_flag(USER, frozen="", home=self.h)
        record.set_flag(USER, frozen=DOC, home=self.h)
        self.assertTrue(frozen.line(ME, act="open", home=self.h)["open"])

    def test_refusals(self):
        self.refused("line-never-opened", frozen.line, ME, act="done", home=self.h)
        self.refused("no-session", frozen.line, USER, act="open", home=self.h)
        self.refused("no-session", frozen.line, kit.actor("sitting", "unknown"), act="open", home=self.h)
        self.swap()
        self.refused("swap-pending", frozen.line, ME, act="open", home=self.h)

    def test_unfrozen(self):
        record.set_flag(USER, frozen="", home=self.h)
        self.refused("not-frozen", frozen.line, ME, act="open", home=self.h)
        self.assertFalse(os.path.exists(self.open))


def tab_list(tabs, **data):
    """A made-up read of the tab list: {tab: (name, rev)}; a rev of None is not said."""
    return {"verdict": "ok", "data": {
        "files": [{"id": t, "content": {"id": "n-" + t, **({} if r is None else {"rev": r})}}
                  for t, (_, r) in tabs.items()],
        "value": {"tabs": {t: {"name": n} for t, (n, _) in tabs.items()}}, **data}}


TABS = {"t1": ("Alpha", 3), "t2": ("Beta", 5), "t3": ("Gamma", 1)}


class Revs(Base):
    def file(self, data, name="read.json"):
        path = os.path.join(os.path.dirname(self.h), name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return path

    def save(self, data):
        return frozen.revs(ME, act="save", file=self.file(data), home=self.h)

    def compare(self, data):
        return frozen.revs(ME, act="compare", file=self.file(data), home=self.h)

    def test_changed_new_gone(self):
        self.assertEqual(self.save(tab_list(TABS)), {"ok": True, "saved": 3})
        got = self.compare(tab_list({"t1": ("Alpha", 4), "t3": ("Gamma", 1), "t4": ("Delta", 1)}))
        self.assertEqual((got["changed"], got["new"], got["gone"]), (1, 1, 1))
        for word in ("Alpha", "Beta", "Delta", "t1", DOC):
            self.assertNotIn(word, json.dumps(got))
        path = os.path.join(self.d, got["names"])
        names = self.js(path)
        self.assertEqual((names["changed"], names["new"], names["gone"]), (["Alpha"], ["Delta"], ["Beta"]))
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_the_same(self):
        self.save(tab_list(TABS))
        got = self.compare(tab_list(TABS))
        self.assertEqual((got["changed"], got["new"], got["gone"]), (0, 0, 0))

    def test_a_manifest(self):
        rows = [{"tab": "Alpha", "node": "n1", "rev": "3", "file": "n1.json"}]
        self.save(rows)
        self.assertEqual(self.compare([{**rows[0], "rev": "4"}])["changed"], 1)
        self.refused("revs-other-form", self.compare, tab_list(TABS))

    def test_a_tab_with_no_revision(self):
        self.refused("revs-missing: 1 of 1", self.save, tab_list({"t1": ("Alpha", None)}))

    def test_not_whole_or_no_list(self):
        self.refused("revs-not-whole", self.save, tab_list(TABS, complete=False))
        for bad in ({}, [], "x", {"data": {"files": [], "value": {}}}, [{"tab": "Alpha"}]):
            self.refused("revs-malformed", self.save, bad)

    def test_a_second_save_sets_the_first_aside(self):
        self.save(tab_list(TABS))
        self.save(tab_list(TABS))
        self.assertEqual(len([n for n in os.listdir(self.d) if n.startswith("revs.json.aside-")]), 1)

    def test_refusals(self):
        self.refused("revs-not-saved", self.compare, tab_list(TABS))
        self.save(tab_list(TABS))
        record.set_flag(USER, frozen="", home=self.h)
        self.refused("not-frozen", self.compare, tab_list(TABS))
        record.set_flag(USER, frozen=DOC, home=self.h)
        self.refused("revs-other-freeze", self.compare, tab_list(TABS))
        self.swap()
        self.refused("swap-pending", self.compare, tab_list(TABS))


if __name__ == "__main__":
    unittest.main()
