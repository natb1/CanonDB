"""Tests of store/ids.py: what the present store lacks of every kept one, and how it is accounted for. Made-up data in
temporary homes; the kept directories are built by hand, by the names the swap gives them.

Run: cd tools && python3 -m unittest test_store_ids"""
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import unittest

import store_testkit as kit
from hypo import record
from store import core, first_import, ids, paths, s1local
from store.roles import Refused, resolve_actor

USER = kit.actor("principal")
SITTING = kit.actor("sitting")
OWNER = core.DEFAULT_OWNER
TABS = {"T1": 5, "T2": 8}
PAGE = {"cards": 3, "L1": 2}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        self.db = paths.db(self.h)
        self.empty = self.db + ".empty"
        c = sqlite3.connect(self.db)
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.close()
        shutil.copyfile(self.db, self.empty)
        self.kept = os.path.join(paths.store_dir(self.h), "kept")
        self.n = 0

    # -- a made-up import
    def sql(self, *statements):
        c = sqlite3.connect(self.db)
        with c:
            for s in statements:
                c.execute(*(s if isinstance(s, tuple) else (s,)))
        c.close()

    def insert(self, tbl, **vals):
        return ('INSERT INTO "%s"(%s) VALUES(%s)' % (tbl, ", ".join('"%s"' % k for k in vals), ", ".join("?" * len(vals))),
                tuple(vals.values()))

    def node(self, nid, tab, rev, rid=None, seq=7):
        return self.insert("node", rid=rid, owner=OWNER, id=nid, side="user", rev=None if rev is None else str(rev),
                           seq=seq, extra=json.dumps({"tab": tab} if tab else {}))

    def report(self, tabs=None, page=None, files=None, seq=7, sources=True):
        rep = {"seq": seq, "local": {"files": files or {}}}
        if sources:
            rep["sources"] = {"tabs": TABS if tabs is None else tabs, "page": PAGE if page is None else page}
        first_import.write_report(rep, self.h)
        core.merge_state({"first_import": {"seq": 7}}, self.h)

    def graph(self, tabs=TABS, first=1, turn="t-one", pred=1, drop=()):
        """alpha on T1 with a thesis and an edge to beta, beta on T2, a turn, a case and its prediction."""
        a, b = first, first + 1
        rows = {"alpha": self.node("alpha", "T1", tabs.get("T1"), a), "beta": self.node("beta", "T2", tabs.get("T2"), b),
                "thesis": self.insert("thesis", node=a, ord=0, title="a made-up reading"),
                "edge": self.insert("edge", src=a, thesis=0, kind="term", dst=b),
                "turn": self.insert("turn", id=turn, kind="answer", question_sha="q1", output_sha="o1", draw_index=0),
                "case": self.insert("case", owner=OWNER, id="c1"),
                "prediction": self.insert("prediction", id=pred, owner=OWNER, case="c1", target="user", draw=0)}
        self.sql(*[r for k, r in rows.items() if k not in drop])

    def page(self, *names):
        self.sql(*[self.insert("page_doc", owner=OWNER, name=n, seq=7) for n in names if n != "L1"])
        if "L1" in names:
            self.sql(self.insert("line", owner=OWNER, id="L1", seq=7),
                     self.insert("doc", owner=OWNER, kind="line-rev", id="L1", seq=7))

    def fresh(self):
        for s in ("", "-wal", "-shm"):
            if os.path.exists(self.db + s):
                os.unlink(self.db + s)
        shutil.copyfile(self.empty, self.db)

    def set_aside(self, op="discard", done=True, written=None):
        """The present store and report into a kept directory, and an empty store in its place."""
        self.n += 1
        name = "20261201T00000%dZ-seq7-%s" % (self.n, op)
        d = os.path.join(self.kept, name)
        os.makedirs(d)
        src, dst = sqlite3.connect(self.db), sqlite3.connect(os.path.join(d, "store.db"))
        src.backup(dst)
        self.put(os.path.join(d, "ids.json"), ids.ids_of(src))
        src.close()
        dst.close()
        if os.path.exists(first_import.report_path(self.h)):
            os.rename(first_import.report_path(self.h), os.path.join(d, "report.json"))
        if written:
            self.put(os.path.join(d, "written.json"), written)
        if done:
            self.put(os.path.join(d, "done.json"), {})
        self.fresh()
        return d

    def put(self, path, value):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(value, fh)
        return path

    # -- what is said
    def parts(self, **want):
        got = ids.lacks(self.h)
        self.assertEqual({p: got[p] for p in ids.PARTS if got[p]}, want)
        return got


class Forms(Base):
    def test_every_content_table_has_ids_and_a_rid_is_its_node(self):
        self.graph()
        self.sql(self.insert("case_node", owner=OWNER, case="c1", node=1), self.insert("inbox", artifact_id="art-1"),
                 self.insert("application", node=2, thesis=0, ord=1), self.insert("item", node=2, kind="note", ord=0))
        c = core.open_store(self.h, "ro")
        try:
            got = ids.ids_of(c)
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            image = c.execute("SELECT * FROM edge")
            row = dict(zip([d[0] for d in image.description], image.fetchone()))
            self.assertEqual([ids.key_of(c, "edge", row)], got["edge"])
        finally:
            c.close()
        self.assertEqual(set(got), {t for t in tables if t not in record.BOOKKEEPING})
        self.assertEqual(got["node"], [["alpha"], ["beta"]])
        self.assertEqual(got["edge"], [["alpha", 0, "term", "beta", ""]])
        self.assertEqual(got["case_node"], [[OWNER, "c1", "alpha"]])
        self.assertEqual((got["application"], got["item"]), ([["beta", 0, 1]], [["beta", "note", 0]]))
        self.assertEqual(got["turn"], [["answer", "q1", "o1"]])
        self.assertEqual(got["prediction"], [["c1", "user", None, 0]])
        self.assertEqual(got["inbox"], [["art-1"]])
        self.assertEqual(got["seal"], [])

    def test_ids_minted_anew_are_not_lacking(self):
        self.graph()
        self.report()
        self.set_aside()
        self.graph(first=41, turn="t-two", pred=9)
        self.report()
        got = self.parts()
        self.assertEqual(got["kept"], {"node": 2, "thesis": 1, "edge": 1, "turn": 1, "case": 1, "prediction": 1,
                                       "principal": 1})

    def test_one_of_two_turns_alike_is_lacking(self):
        self.graph()
        self.sql(self.insert("turn", id="t-again", kind="answer", question_sha="q1", output_sha="o1", draw_index=1))
        self.report()
        self.set_aside()
        self.graph()
        self.report()
        self.parts(lacks={"turn": [["answer", "q1", "o1"]]}, unaccounted={"turn": [["answer", "q1", "o1"]]})

    def test_a_kept_file_in_another_form_is_refused(self):
        self.graph()
        self.report()
        d = self.set_aside(written={"thesis": [[1, 0]]})                 # a rid where the node's id belongs
        with self.assertRaisesRegex(Refused, "kept-unreadable: .*written.json"):
            ids.lacks(self.h)
        os.unlink(os.path.join(d, "written.json"))
        self.put(os.path.join(d, "ids.json"), {"turn": [["t-one"]]})
        with self.assertRaisesRegex(Refused, "kept-unreadable: .*ids.json"):
            ids.lacks(self.h)
        os.unlink(os.path.join(d, "ids.json"))
        with self.assertRaisesRegex(Refused, "kept-unreadable"):
            ids.lacks(self.h)


class ByTab(Base):
    LOST = {"node": [["alpha"]], "thesis": [["alpha", 0]], "edge": [["alpha", 0, "term", "beta", ""]]}
    DROP = ("alpha", "thesis", "edge")

    def again(self, tabs, **kw):
        self.graph()
        self.report()
        self.set_aside()
        self.graph(tabs=tabs, drop=self.DROP)
        self.report(tabs=tabs, **kw)

    def test_at_the_same_revision_unaccounted_though_another_tab_changed(self):
        self.again({"T1": 5, "T2": 9})
        self.parts(lacks=self.LOST, unaccounted=self.LOST)

    def test_at_a_changed_revision(self):
        self.again({"T1": 6, "T2": 8})
        self.parts(lacks=self.LOST, by_source=self.LOST)

    def test_its_tab_gone(self):
        self.again({"T2": 8})
        self.parts(lacks=self.LOST, by_source=self.LOST)

    def test_no_report_of_this_import_accounts_for_nothing(self):
        self.again({"T2": 8}, seq=6)
        self.parts(lacks=self.LOST, unaccounted=self.LOST)
        self.report(tabs={"T2": 8}, sources=False)
        self.parts(lacks=self.LOST, unaccounted=self.LOST)

    def test_sources_in_another_form_account_for_nothing(self):
        self.again({"T1": 6, "T2": 8})
        self.report(tabs={"a name": 6, "another": 8})                    # beta's own tab is not among them
        self.parts(lacks=self.LOST, unaccounted=self.LOST)
        self.report(tabs={"T1": "rev-6", "T2": "rev-8"})                 # nor at beta's own revision
        self.parts(lacks=self.LOST, unaccounted=self.LOST)

    def test_a_node_with_no_tab_or_no_revision(self):
        self.sql(self.node("loose", None, 5), self.node("bare", "T1", None))
        self.report()
        self.set_aside()
        self.report(tabs={"T1": 6})
        lost = {"node": [["bare"], ["loose"]]}
        self.parts(lacks=lost, unaccounted=lost)

    def test_written_is_never_by_source(self):
        self.graph()
        self.report()
        self.set_aside(written={"node": [["alpha"]]})
        self.graph(tabs={"T1": 6, "T2": 8}, drop=self.DROP)
        self.report(tabs={"T1": 6, "T2": 8})
        rest = {k: v for k, v in self.LOST.items() if k != "node"}
        self.parts(lacks=self.LOST, by_source=rest, written={"node": [["alpha"]]}, unaccounted={"node": [["alpha"]]})


class ByPage(Base):
    def test_by_name(self):
        self.page("cards", "notes", "L1")
        self.report(page=dict(PAGE, notes=1))
        self.set_aside()
        self.report(page={"cards": 4})                                   # cards changed, but it stands: never by source
        gone = {"doc": [[OWNER, "line-rev", "L1"]], "line": [[OWNER, "L1"]], "page_doc": [[OWNER, "notes"]]}
        self.parts(lacks=dict(gone, page_doc=[[OWNER, "cards"], [OWNER, "notes"]]), by_source=gone,
                   unaccounted={"page_doc": [[OWNER, "cards"]]})

    def test_names_under_their_collection(self):
        self.page("cards", "L1")
        self.report()
        self.set_aside()
        self.page("cards")
        self.report(page={"ordo/cards": 4, "lines/L1": 2})
        lost = {"doc": [[OWNER, "line-rev", "L1"]], "line": [[OWNER, "L1"]]}
        self.parts(lacks=lost, unaccounted=lost)
        self.report(page={"ordo/cards": 4})
        self.parts(lacks=lost, by_source=lost)

    def test_names_in_another_form_account_for_nothing(self):
        self.page("cards", "L1")
        self.report()
        self.set_aside()
        self.page("cards")
        self.report(page={"a hash": 4})                                  # cards itself is not among them
        lost = {"doc": [[OWNER, "line-rev", "L1"]], "line": [[OWNER, "L1"]]}
        self.parts(lacks=lost, unaccounted=lost)


class ByFile(Base):
    ROW = [OWNER, "rows", "s1/one.json"]

    def setUp(self):
        super().setUp()
        self.scr = os.path.join(os.path.dirname(self.h), "scratch")
        for n in ("one", "two"):
            self.put(self.file(n), {"made": "up", "n": n})
        core.merge_state({"sittings": {"a": {"id": "s1", "scratch": self.scr}}}, self.h)
        self.sweep_in()
        self.set_aside()

    def file(self, n):
        return os.path.join(self.scr, "rows", n + ".json")

    def sweep_in(self, but=(), files=None):
        sw = s1local.sweep(self.h)
        self.sql(*[self.insert(t, **dict(full, seq=7)) for t, k, full in sw.rows if list(k.values()) not in list(but)])
        self.report(files=sw.files if files is None else files)
        return sw

    def intent(self, n):
        return ["i" + sha("s1/%s.json" % n)[:12]]

    def test_gone_from_the_files_and_the_class_changed(self):
        os.unlink(self.file("one"))
        self.sweep_in()
        lost = {"doc": [self.ROW], "intent": [self.intent("one")]}
        self.parts(lacks=lost, by_source=lost)

    def test_the_class_changed_but_the_files_give_it(self):
        self.put(self.file("two"), {"made": "up", "n": "changed"})
        self.sweep_in(but=[self.ROW])
        self.parts(lacks={"doc": [self.ROW]}, unaccounted={"doc": [self.ROW]})

    def test_gone_from_the_files_but_the_class_as_it_was(self):
        files = s1local.sweep(self.h).files
        os.unlink(self.file("one"))
        self.sweep_in(files=files)                                       # the import read it, and lost it
        lost = {"doc": [self.ROW], "intent": [self.intent("one")]}
        self.parts(lacks=lost, unaccounted=lost)

    def test_a_row_of_no_digested_class(self):
        self.fresh()
        self.sql(self.insert("seal", id="s1-one", body="made up", sha256="x", sealed_at=""))
        self.report(files={"rows:0": "a"})
        self.set_aside()
        os.unlink(self.file("one"))
        self.sweep_in()
        got = ids.lacks(self.h)
        self.assertEqual(got["unaccounted"], {"seal": [["s1-one"]]})

    def test_nothing_is_left_of_the_sweep(self):
        before = sorted(os.listdir(paths.store_dir(self.h)))
        self.test_gone_from_the_files_and_the_class_changed()
        self.assertEqual([f for f in os.listdir(paths.store_dir(self.h)) if f.startswith("ids-")], [])
        self.assertLessEqual(set(before), set(os.listdir(paths.store_dir(self.h))) | {"principal.db-wal", "principal.db-shm"})


class OlderForm(Base):
    """A kept store of the time when it held one project's list, readings and smoke record, on rows that named none."""
    P = "a-made-up-project"

    def old(self, carried):
        self.sql(self.insert("inhand", id="w1", kind="in_hand", body="{}"), self.insert("inhand", id="w2", kind="in_hand", body="{}"),
                 *[self.insert("doc", owner=OWNER, kind=k, id=i) for k, i in ids.OLD_ID.items()],
                 ("INSERT OR REPLACE INTO meta(k, v) VALUES('carried', ?)", (json.dumps(carried),)))
        self.report()
        return self.set_aside(written={"inhand": [["w2"]]})

    def now(self):
        rid = lambda e: s1local.inhand_rows.row_id(self.P, e)               # noqa: E731
        self.sql(self.insert("inhand", id=rid("w1"), kind="in_hand", body="{}"),
                 *[self.insert("doc", owner=OWNER, kind=k, id=self.P) for k in ids.OLD_ID])
        self.report()
        return rid

    def test_they_are_told_by_the_project_it_carried(self):
        d = self.old({k: [self.P] for k in ids.OLD_ID})
        rid = self.now()
        lost = {"inhand": [[rid("w2")]]}
        self.parts(lacks=lost, unaccounted=lost, written=lost)
        self.put(os.path.join(d, "accounted.json"), [{"table": "inhand", "key": ["w2"], "why": "taken off by hand"}])
        self.parts(lacks=lost, by_word=lost, written=lost)

    def test_never_guessed(self):
        self.old({"inhand": [self.P], "reach": [self.P, "another"], "smoke": []})
        self.now()
        self.assertEqual(ids.lacks(self.h)["unaccounted"]["doc"], [[OWNER, "reach", "readings"], [OWNER, "smoke", "main"]])


class EveryKept(Base):
    def test_lost_two_imports_ago(self):
        self.sql(self.node("old", "T1", 5), self.node("new", "T1", 5))
        self.report()
        self.set_aside()
        self.sql(self.node("new", "T1", 5))
        self.report()
        self.set_aside()
        self.sql(self.node("new", "T1", 5))
        self.report()
        self.parts(lacks={"node": [["old"]]}, unaccounted={"node": [["old"]]})

    def test_a_put_back_s_set_aside_store_is_read_and_one_not_finished_is_not(self):
        self.sql(self.node("first", "T1", 5))
        self.report()
        self.set_aside()
        self.sql(self.node("first", "T1", 5), self.node("second", "T1", 5))
        self.report()
        self.set_aside("putback")
        self.sql(self.node("third", "T1", 5))
        self.set_aside(done=False)
        self.sql(self.node("first", "T1", 5))
        self.report()
        self.parts(lacks={"node": [["second"]]}, unaccounted={"node": [["second"]]})

    def test_by_source_must_hold_for_every_store_that_held_it(self):
        self.sql(self.node("x", "T1", 5))
        self.report()
        self.set_aside()
        self.sql(self.node("x", "T1", 6))
        self.report(tabs={"T1": 6})
        self.set_aside()
        self.report(tabs={"T1": 6})                                      # changed since the first, not since the second
        self.parts(lacks={"node": [["x"]]}, unaccounted={"node": [["x"]]})

    def test_none_kept(self):
        self.assertEqual(ids.lacks(self.h), {"kept": {}, **{p: {} for p in ids.PARTS}})


class Command(Base):
    def setUp(self):
        super().setUp()
        self.graph()
        self.report()
        self.d = self.set_aside()
        self.graph(drop=("turn", "prediction"))
        self.report()
        self.lost = [["turn", ["answer", "q1", "o1"]], ["prediction", ["c1", "user", None, 0]]]
        self.out = os.path.join(os.path.dirname(self.h), "out.json")

    def file(self, entries):
        return self.put(os.path.join(os.path.dirname(self.h), "account.json"), entries)

    def entry(self, i, why="the draw was taken back in the source"):
        return {"table": self.lost[i][0], "key": self.lost[i][1], "why": why}

    def accounts(self):
        return sorted(f for f in os.listdir(self.d) if f.startswith("accounted"))

    def test_counts_on_stdout_ids_to_the_file_alone(self):
        got = ids.lacks_cmd(SITTING, out=self.out)
        self.assertEqual(got["ids"], {"turn": 1, "prediction": 1})
        self.assertEqual(got["unaccounted"], got["ids"])
        self.assertNotIn("q1", json.dumps(got))
        self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), 0o600)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["lacks"]["turn"], [["answer", "q1", "o1"]])

    def test_a_file_that_stands_is_not_written_over(self):
        self.put(self.out, "mine")
        with self.assertRaisesRegex(Refused, "out-exists"):
            ids.lacks_cmd(SITTING, out=self.out)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), "mine")

    def test_account_is_the_users(self):
        f = self.file([self.entry(0)])
        sitting = resolve_actor(kit.call(self.h, "sitting"), home=self.h)
        self.assertEqual(sitting.kind, "sitting")
        called = resolve_actor(kit.call(self.h, "principal"), home=self.h)      # the kind alone is not the terminal
        for a in (sitting, called, None):
            with self.assertRaisesRegex(Refused, "account-is-the-users"):
                ids.account(a, file=f)
        self.assertEqual(self.accounts(), [])

    def test_from_the_terminal_and_a_second(self):
        got = ids.account(USER, file=self.file([self.entry(0)]))
        self.assertEqual((got["accounted"], got["unaccounted"]), ({"turn": 1}, {"prediction": 1}))
        first = os.path.join(self.d, "accounted.json")
        with open(first, "rb") as fh:
            before = fh.read()
        self.assertEqual(ids.account(USER, file=self.file([self.entry(1)]))["unaccounted"], {})
        self.assertEqual(self.accounts(), ["accounted-2.json", "accounted.json"])
        with open(first, "rb") as fh:
            self.assertEqual(fh.read(), before)
        got = ids.lacks(self.h)
        self.assertEqual((got["by_word"], got["unaccounted"]), (got["lacks"], {}))

    def test_refused_whole(self):
        other = {"table": "turn", "key": ["answer", "q1", "another"], "why": "made up"}
        for entries, word in (([self.entry(0), other], "account-not-lacking"),
                              ([self.entry(0), dict(self.entry(1), table="node")], "account-not-lacking"),
                              ([self.entry(0), self.entry(1, " \n")], "account-no-why"),
                              ([self.entry(0), {"table": "turn", "key": self.lost[0][1]}], "account-malformed"),
                              ([], "account-malformed"), ({}, "account-malformed")):
            with self.subTest(word), self.assertRaisesRegex(Refused, word) as e:
                ids.account(USER, file=self.file(entries))
            self.assertNotIn("another", str(e.exception))
        self.assertEqual(self.accounts(), [])

    def test_a_word_does_not_cover_a_later_loss(self):
        ids.account(USER, file=self.file([self.entry(0), self.entry(1)]))
        self.fresh()
        self.graph()                                                     # an import that has them again
        self.report()
        self.set_aside()
        self.graph(drop=("turn",))
        self.report()
        self.parts(lacks={"turn": [self.lost[0][1]]}, unaccounted={"turn": [self.lost[0][1]]})


if __name__ == "__main__":
    unittest.main()
