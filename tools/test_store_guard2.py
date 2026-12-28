"""Guard 2 as `core.attempt` runs it, `health` with the flag, and `restore`, which keeps the flag and knows its
generation (tools/store/core.py). Made-up rows and temporary homes only."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402  (loads `record` before any test names a home)
from hypo import record  # noqa: E402
from store import core, journal, paths, project, transfer, turns  # noqa: E402
from store.roles import Actor, Refused, StoreFail  # noqa: E402

TERMINAL = kit.actor("principal")
SITTING = kit.actor("sitting")
OWNER = core.DEFAULT_OWNER
DOC = "MadeUpDocument0001"
GRAPH = os.path.join(HERE, "fixtures", "store", "store-graph.json")

RESTORE = r"""
import sys
sys.path.insert(0, sys.argv[1])
from store import core
core.restore(sys.argv[3], home=sys.argv[2])
"""


def content_rows(rid) -> dict:
    """One made-up row of every content table of the schema: (key, values)."""
    o = {"owner": OWNER}
    return {
        "principal": ({"id": "another"}, {}),
        "project": ({**o, "id": "p9"}, {}),
        "node": ({**o, "id": "delta"}, {"side": "user"}),
        "thesis": ({"node": rid["beta"], "ord": 9}, {"title": "made up"}),
        "edge": ({"src": rid["beta"], "thesis": 0, "kind": "mention", "dst": rid["gamma"], "relation": ""}, {}),
        "application": ({"node": rid["beta"], "thesis": 0, "ord": 9}, {"name": "made up"}),
        "item": ({"node": rid["beta"], "kind": "note", "ord": 9}, {"lead": "made up"}),
        "alias": ({**o, "old": "older"}, {"new": "beta"}),
        "owed": ({"id": "ow9"}, {"kind": "job", "text": "made up"}),
        "proposal": ({"id": "pr9"}, {"state": "open"}),
        "job": ({"id": "j9"}, {"kind": "seal", "state": "open", "body": "{}"}),
        "inhand": ({"id": "i9"}, {"kind": "note", "body": "{}"}),
        "session": ({"id": "s9"}, {}),
        "line": ({**o, "id": "L9"}, {"state": "open"}),
        "line_round": ({**o, "line": "L1", "id": "r9"}, {"state": "open"}),
        "page_doc": ({**o, "name": "ordo/made-up"}, {"body": "{}"}),
        "doc": ({**o, "kind": "progress", "id": "d9"}, {"body": "{}"}),
        "seal": ({"id": "se9"}, {"body": "b", "sha256": "0", "sealed_at": "x"}),
        "turn": ({"id": "t9"}, {"kind": "answer"}),
        "turn_text": ({"sha": "9"}, {"body": "made up"}),
        "verdict": ({"question_sha": "9"}, {"state": "clear", "origin": "line"}),
        "settling": ({"spec_sha": "9", "model": "m"}, {}),
        "sample_watch": ({"origin": "o9"}, {}),
        "inbox": ({"artifact_id": "art-9"}, {"kind": "tick"}),
        "intent": ({"id": "in9"}, {"session": "s1", "what": "made up"}),
        "case": ({**o, "id": "c9"}, {}),
        "case_node": ({**o, "case": "c1", "node": rid["beta"]}, {}),
        "prediction": ({"id": 9}, {"owner": OWNER, "case": "c1", "target": "user"}),
    }


class Base(unittest.TestCase):
    def setUp(self):
        free = mock.patch.dict(os.environ, {"PRINCIPAL_MIN_FREE": "0"})
        free.start()
        self.addCleanup(free.stop)
        self.h = kit.home(self)
        self.tmp = tempfile.mkdtemp(prefix="guard2-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def dump(self) -> dict:
        """Every row of every table but health's own."""
        c = sqlite3.connect(paths.db(self.h))
        try:
            names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            return {n: sorted(map(repr, c.execute(f'SELECT * FROM "{n}"'))) for n in names if n != "health_probe"}
        finally:
            c.close()

    def sql(self, *stmts):
        c = sqlite3.connect(paths.db(self.h))
        try:
            for s in stmts:
                c.execute(*s) if isinstance(s, tuple) else c.execute(s)
            c.commit()
        finally:
            c.close()

    def meta(self, h=None) -> dict:
        c = sqlite3.connect(paths.db(h or self.h))
        try:
            return dict(c.execute("SELECT k, v FROM meta"))
        finally:
            c.close()

    def put(self, tbl, key, vals, actor=SITTING, kind="write"):
        return core.attempt(kind, actor, json.dumps([tbl, key]).encode(), lambda t: t.put(tbl, key, vals), home=self.h)

    def last(self) -> dict:
        return max((r for r in journal.journal(self.h).read() if r), key=lambda r: r["at"])

    def refused(self, call, *a, **kw) -> str:
        """The attempt id of a call refused by guard 2, which leaves the store as it was."""
        before = self.dump()
        with self.assertRaises(Refused) as e:
            call(*a, **kw)
        words, line = str(e.exception), self.last()
        self.assertTrue(words.startswith("record-files: "), words)
        self.assertIn("withdraw this attempt", words)
        self.assertIn(line["id"], words)
        self.assertEqual(line["state"], "refused")
        self.assertEqual(self.dump(), before)
        return line["id"]


class Guard2(Base):
    def test_every_content_table_refused_at_files_passes_at_store(self):
        rows = content_rows(kit.seed(self.h))
        self.assertEqual(set(rows), set(self.dump()) - record.BOOKKEEPING)    # a table added later: a row of it here
        for tbl, (key, vals) in rows.items():
            with self.subTest(at="files", table=tbl):
                self.sql("UPDATE meta SET v='files' WHERE k='record'")
                core.merge_state({"record": "files"}, self.h)
                self.refused(self.put, tbl, key, vals)
            with self.subTest(at="store", table=tbl):
                self.sql("UPDATE meta SET v='store' WHERE k='record'")
                core.merge_state({"record": "store"}, self.h)
                self.assertTrue(self.put(tbl, key, vals)["ok"])

    def test_the_refused_line_is_withdrawn_cleanly(self):
        record.set_made_up(self.h, "files")
        aid = self.refused(core.write, [{"op": "node", "id": "alpha", "root": True, "side": "user",
                                         "fields": {"question": "A made-up question?"}}], TERMINAL, home=self.h)
        with mock.patch.object(journal, "alive", return_value=False):      # its writer is this very process
            core.withdraw(aid, "its words go to the notebook", TERMINAL, home=self.h)
        self.assertEqual(journal.journal(self.h).find(aid)[1]["state"], "withdrawn")
        self.assertEqual(journal.lines(open_only=True, home=self.h), [])
        self.assertEqual(self.dump()["node"], [])

    def test_an_unknown_table_counts_as_content(self):
        self.sql("CREATE TABLE added_later(id TEXT NOT NULL PRIMARY KEY, body TEXT)")
        record.set_made_up(self.h, "files")
        self.refused(self.put, "added_later", {"id": "x"}, {"body": "made up"})
        record.set_made_up(self.h, "store")
        self.put("added_later", {"id": "x"}, {"body": "made up"})

    def test_one_content_row_among_bookkeeping_is_refused(self):
        record.set_made_up(self.h, "files")

        def apply(t):
            t.put("subject", {"rid": 1}, {"session": "s1", "text": "made up"})
            t.put("line", {"owner": OWNER, "id": "L9"}, {"state": "open"})
            t.put("meta", {"k": "made-up"}, {"v": "1"})
        self.refused(core.attempt, "write", SITTING, b"x", apply, home=self.h)

    def test_bookkeeping_acts_pass_at_files(self):
        rid = kit.seed(self.h)
        record.set_made_up(self.h, "files")
        for act in (lambda: core.open_epoch(SITTING, "startup", self.h),
                    lambda: self.put("session_role", {"session": "s1", "epoch": 1}, {"kind": "sitting"}, kind="role"),
                    lambda: self.put("view", {"session": "s1", "epoch": 1, "kind": "user", "part": "made up"}, {"seq": 1},
                                     kind="delivery"),
                    lambda: self.put("ledger", {"session": "s1", "epoch": 1, "part": "made up", "key": "k"}, {},
                                     kind="delivery"),
                    lambda: self.put("subject", {"rid": 1}, {"session": "s1", "text": "made up"}, kind="opened"),
                    lambda: self.put("log", {"subject": 1, "node": rid["alpha"], "act": "opened", "actor": "sitting",
                                             "seal": ""}, {}, kind="opened"),
                    lambda: self.put("projection", {"name": "made-up"}, {"seq": 1}, kind="project"),
                    lambda: project.ack("made-up", "2026-01-01T00:00:00Z", home=self.h),
                    lambda: record.set_flag(TERMINAL, frozen=DOC, home=self.h),
                    lambda: core.restore(core.backup(self.h), home=self.h)):
            before = self.dump()["txn"]
            act()
            self.assertEqual(len(self.dump()["txn"]), len(before) + 1)
        self.assertTrue(core.health(self.h)["ok"])
        self.assertEqual(record.read(self.h).record, "files")

    def test_a_fault_stops_the_write_and_closes_its_line(self):
        core.merge_state({"record": "files"}, self.h)                       # the store still says `store`
        before = self.dump()
        with self.assertRaises(StoreFail) as e:
            self.put("line", {"owner": OWNER, "id": "L9"}, {"state": "open"})
        self.assertNotIsInstance(e.exception, Refused)
        self.assertEqual(e.exception.code, 2)
        self.assertIn("RECORD-FAULT differs", str(e.exception))
        self.assertEqual(self.dump(), before)
        line = self.last()
        self.assertEqual(line["state"], "failed")
        self.assertIn(line["id"], str(e.exception))

    def test_carry_and_the_first_import_pass_at_files(self):
        record.set_made_up(self.h, "files")
        self.put("job", {"id": "j9"}, {"kind": "seal", "state": "open", "body": "{}"}, Actor(kind="carry", session="s1"),
                 "job")
        self.assertTrue(transfer.import_graph(GRAPH, actor=kit.IMPORTER, home=self.h)["ok"])

    def turn_dir(self) -> str:
        """A made-up line's directory of one answer, as a clean run leaves it."""
        def sha(b):
            return hashlib.sha256(b).hexdigest()
        d = os.path.join(self.tmp, "line", "1", "draws")
        os.makedirs(d)
        head = {"kind": "answerer", "packet_sha256": sha(b""), "question_sha256": sha(b"What is alpha?")}
        files = {"draw-1.json": {**head, "index": 1, "answer": "Made up.", "answer_sha256": sha(b"Made up.")},
                 "manifest.json": {**head, "draws": [{"index": 1, "file": "draw-1.json"}], "of_record": "draw-1.json"},
                 "../packet.md.fingerprint.json": {"tool": "packet.py", "sha256": sha(b""), "answers": 0, "line": []}}
        for name, body in files.items():
            with open(os.path.join(d, name), "w") as fh:
                json.dump(body, fh)
        open(os.path.join(d, "..", "packet.md"), "w").close()
        return d

    def test_the_terminals_imports_are_refused_at_files_pass_at_store(self):
        d = self.turn_dir()
        record.set_made_up(self.h, "files")
        self.refused(transfer.import_graph, GRAPH, home=self.h)
        self.refused(turns.import_turns, [d], home=self.h)
        record.set_made_up(self.h, "store")
        self.assertTrue(transfer.import_graph(GRAPH, home=self.h)["ok"])
        self.assertEqual(turns.import_turns([d], home=self.h)["turns"], 1)

    def test_the_import_actor_passes_by_no_other_kind(self):
        record.set_made_up(self.h, "files")
        self.refused(self.put, "line", {"owner": OWNER, "id": "L9"}, {"state": "open"}, kit.IMPORTER, "write")
        self.refused(self.put, "line", {"owner": OWNER, "id": "L9"}, {"state": "open"}, SITTING, "import")


class Health(Base):
    def test_the_flag_is_said_and_no_id(self):
        h = core.health(self.h)
        self.assertEqual((h["ok"], h["record"], h["docs_frozen"], h["flag_fault"]), (True, "store", False, None))
        record.set_flag(TERMINAL, frozen=DOC, home=self.h)
        h = core.health(self.h)
        self.assertEqual((h["ok"], h["docs_frozen"]), (True, True))
        said = json.dumps(h, default=str)
        for word in (DOC, record.read(self.h).freeze_id, self.meta()["store_id"]):
            self.assertNotIn(word, said)

    def test_a_fault_is_not_ok(self):
        core.merge_state({"record": "files"}, self.h)
        h = core.health(self.h)
        self.assertEqual((h["ok"], h["quick_check"], h["readback"], h["record"]), (False, "ok", True, None))
        self.assertTrue(h["flag_fault"].startswith("RECORD-FAULT differs"))

    def test_files_left_in_their_place_are_counted_at_store_alone(self):
        rows = [("/x/a", "board", "p1", True), ("/x/b", "board", "p2", False), ("/x/c", "reach", "p2", False),
                ("/x/d", "board", "p3", False)]
        from store import carry
        stub = mock.Mock(state_files=lambda home=None: rows, left=carry.left)
        core.merge_state({"projects": {"/x/%s" % p: "/x/state-%s" % p for p in ("p1", "p2", "p3")}}, self.h)
        rows = [(path, cls, "/x/" + key, carried) for path, cls, key, carried in rows]
        with mock.patch.object(core.importlib.util, "find_spec", return_value=object()), \
                mock.patch.dict(sys.modules, {"store.carry": stub}), \
                mock.patch.object(sys.modules["store"], "carry", stub, create=True):
            self.assertEqual(core.health(self.h)["left_on_files"], {"p2": {"board": 1, "reach": 1}, "p3": {"board": 1}})
            record.set_made_up(self.h, "files")
            self.assertEqual(core.health(self.h)["left_on_files"], {})

    def test_two_backups_take_turns(self):
        os.makedirs(paths.backup_dir(self.h), exist_ok=True)
        fd = os.open(paths.backup_dir(self.h), os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)                                  # another session's backup is running
            got = []
            th = threading.Thread(target=lambda: got.append(core.backup(self.h)))
            th.start()
            th.join(0.5)
            self.assertEqual((th.is_alive(), os.listdir(paths.backup_dir(self.h))), (True, []))
        finally:
            os.close(fd)
        th.join(30)
        self.assertTrue(os.path.exists(got[0]))


class Restore(Base):
    def setUp(self):
        super().setUp()
        record.set_made_up(self.h, "files")

    def backup(self, name="b.db") -> str:
        """A backup under a name of its own: the day's file is replaced by the next."""
        return shutil.copy(core.backup(self.h), os.path.join(self.tmp, name))

    def files(self) -> list:
        """The files set aside and a restore's own copies."""
        return sorted(f for f in os.listdir(paths.store_dir(self.h)) if ".aside-" in f or ".restore" in f)

    def freeze(self):
        record.set_flag(TERMINAL, frozen=DOC, home=self.h)
        return record.read(self.h).freeze_id

    def other(self) -> str:
        return os.path.join(self.tmp, "another-home")

    def test_after_a_freeze_still_frozen_after_a_flip_still_store(self):
        before = self.backup()                                              # neither frozen nor flipped
        fid = self.freeze()
        r = core.restore(before, home=self.h)
        self.assertEqual((r["flag"], r["from_backup"], r["generation"], r["docs_frozen"]), ("kept", [], "same", True))
        self.assertEqual(record.read(self.h)[:4], ("files", DOC, fid, True))
        record.set_flag(TERMINAL, record="store", home=self.h)
        self.assertEqual(core.restore(before, home=self.h)["record"], "store")
        self.assertEqual(record.read(self.h)[:4], ("store", DOC, fid, True))
        self.assertTrue(core.health(self.h)["ok"])

    def test_an_unfreeze_is_kept_too(self):
        self.freeze()
        frozen = self.backup()
        record.set_flag(TERMINAL, frozen="", home=self.h)
        core.restore(frozen, home=self.h)
        self.assertEqual(record.read(self.h)[:3], ("files", None, None))

    def test_second_machine_and_discarded_of_the_store_replaced(self):
        self.sql("INSERT INTO meta(k, v) VALUES('second_machine', 'old')")
        before = self.backup()
        self.sql("UPDATE meta SET v='new' WHERE k='second_machine'",
                 "INSERT INTO meta(k, v) VALUES('discarded', '[\"one\"]')")
        r = core.restore(before, home=self.h, generation=True)
        self.assertEqual((self.meta()["second_machine"], self.meta()["discarded"], r["flag"]), ("new", '["one"]', "kept"))
        self.sql("DELETE FROM meta WHERE k='second_machine'")               # cleared since: not brought back
        core.restore(before, home=self.h, generation=True)
        self.assertNotIn("second_machine", self.meta())

    def test_an_empty_home_takes_the_backups(self):
        fid = self.freeze()
        self.sql("INSERT INTO meta(k, v) VALUES('second_machine', 'way')")
        record.set_flag(TERMINAL, record="store", home=self.h)
        r = core.restore(self.backup(), home=self.other())
        self.assertEqual((r["flag"], r["generation"]), ("from-backup", "same"))
        self.assertEqual(r["from_backup"], ["record", "docs_frozen", "freeze_id", "second_machine"])
        self.assertEqual(record.read(self.other())[:4], ("store", DOC, fid, True))
        self.assertEqual(self.meta(self.other())["second_machine"], "way")

    def test_the_store_gone_state_json_says_it(self):
        before = self.backup()                                              # neither frozen nor flipped
        fid = self.freeze()
        for suf in ("", "-wal", "-shm"):
            if os.path.exists(paths.db(self.h) + suf):
                os.replace(paths.db(self.h) + suf, os.path.join(self.tmp, "lost.db" + suf))
        r = core.restore(before, home=self.h)
        self.assertEqual((r["flag"], r["docs_frozen"]), ("kept", True))
        self.assertEqual(record.read(self.h)[:4], ("files", DOC, fid, True))

    def test_state_json_gone_the_store_replaced_says_it(self):
        before = self.backup()
        fid = self.freeze()
        os.replace(paths.state_json(self.h), os.path.join(self.tmp, "state-aside.json"))
        self.assertEqual(core.restore(before, home=self.h)["flag"], "kept")
        self.assertEqual(record.read(self.h)[:4], ("files", DOC, fid, True))

    def test_a_second_machine_frozen_by_code_learns_of_the_flip(self):
        """It knows of the freeze alone: its own `files` is not what a store restored there is said to be."""
        fid = self.freeze()
        record.set_flag(TERMINAL, record="store", home=self.h)
        os.makedirs(self.other())
        record.set_flag(TERMINAL, frozen=DOC, code=fid, home=self.other())
        r = core.restore(self.backup(), home=self.other())
        self.assertEqual((r["flag"], r["from_backup"]), ("from-backup", ["record"]))
        self.assertEqual(record.read(self.other())[:4], ("store", DOC, fid, True))

    def test_a_backup_of_another_generation(self):
        self.sql("INSERT INTO meta(k, v) VALUES('import_freeze', 'aa11')")
        core.merge_state({"first_import": {"freeze_id": "aa11"}}, self.h)
        before = self.backup()
        for what, sql, key in (
                ("discarded", "INSERT INTO meta(k, v) VALUES('discarded', '[\"one\"]')", "aa11"),
                ("import_freeze", "UPDATE meta SET v='bb22' WHERE k='import_freeze'", "aa11"),
                ("state.json", None, "bb22")):
            with self.subTest(differs=what):
                if sql:
                    self.sql(sql)
                core.merge_state({"first_import": {"freeze_id": key}}, self.h)
                live, files = self.dump(), self.files()
                with self.assertRaisesRegex(Refused, "^other-generation: "):
                    core.restore(before, home=self.h)
                self.assertEqual(self.dump(), live)
                self.assertEqual(self.files(), files)
                r = core.restore(before, home=self.h, generation=True)
                self.assertEqual(r["generation"], "other-generation")
                self.assertTrue(all(os.path.exists(p) for p in r["aside"]))
                self.sql("DELETE FROM meta WHERE k='discarded'")            # as before, for the next
        core.merge_state({"first_import": {"freeze_id": "aa11"}}, self.h)
        self.assertEqual(core.restore(before, home=self.h)["generation"], "same")

    def test_two_in_one_second_keep_both_asides(self):
        before = self.backup()
        with mock.patch.object(core.time, "strftime", return_value="20260101T000000"):
            one = core.restore(before, home=self.h)["aside"]
            kept = {p: os.path.getsize(p) for p in one}
            two = core.restore(before, home=self.h)["aside"]
        self.assertEqual((set(one) & set(two), {p: os.path.getsize(p) for p in one}), (set(), kept))
        self.assertTrue(all(os.path.exists(p) for p in two))

    def test_a_flag_that_cannot_be_read_stops_it_with_nothing_moved(self):
        before = self.backup()
        core.merge_state({"docs_frozen": True}, self.h)
        live = self.dump()
        with self.assertRaisesRegex(record.RecordFault, "bad-value"):
            core.restore(before, home=self.h)
        self.assertEqual(self.dump(), live)

    def test_a_stopped_restores_own_copy_is_not_a_backup(self):
        p = shutil.copy(self.backup(), paths.db(self.h) + ".restore")
        with self.assertRaises(Refused):
            core.restore(p, home=self.h)
        self.assertTrue(os.path.exists(p))

    def killed(self, fault, file, home):
        env = {**os.environ, "PRINCIPAL_FAULT": fault}
        p = subprocess.run([sys.executable, "-B", "-c", RESTORE, HERE, home, file], env=env, capture_output=True, timeout=60)
        self.assertEqual(p.returncode, -9, p.stderr)

    def test_killed_at_each_step_never_live_without_its_flag(self):
        before = self.backup()
        fid = self.freeze()
        for fault in ("restore-stamped", "restore-aside", "restore-live"):
            with self.subTest(fault=fault):
                live = self.dump()
                self.killed(fault, before, self.h)
                if fault == "restore-aside":                                # no store for a moment: every tool stops
                    with self.assertRaisesRegex(record.RecordFault, "store-gone"):
                        record.read(self.h)
                else:
                    self.assertEqual(record.read(self.h)[:3], ("files", DOC, fid))
                if fault == "restore-stamped":
                    self.assertEqual(self.dump(), live)
                core.restore(before, home=self.h)
                self.assertEqual(record.read(self.h)[:3], ("files", DOC, fid))

    def test_killed_live_on_an_empty_home_it_says_its_flag(self):
        fid = self.freeze()
        record.set_flag(TERMINAL, record="store", home=self.h)
        f = self.backup()
        self.killed("restore-live", f, self.other())
        self.assertEqual(self.meta(self.other())["record"], "store")
        with self.assertRaisesRegex(record.RecordFault, "state-lost"):      # stopped, never read as `files`
            record.read(self.other())
        core.restore(f, home=self.other())
        self.assertEqual(record.read(self.other())[:3], ("store", DOC, fid))


if __name__ == "__main__":
    unittest.main()
