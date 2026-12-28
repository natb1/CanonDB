"""The swap, `switch discard` (store/discard.py): made-up data, temporary homes.

The first rule is what every test here asks: nothing is lost. `facts(h)` is one reading of a home, every row of every
store and the bytes of every file. The kills are real ones, of a process of its own (`run`, PRINCIPAL_FAULT)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from hypo import record  # noqa: E402
import store_testkit as kit  # noqa: E402
from store import cli, core, discard as D, first_import as FI, ids, journal, paths  # noqa: E402
from store.roles import Actor, Refused, StoreFail  # noqa: E402

TERMINAL = Actor(kind="principal", session="terminal", terminal=True)
IMPORT = Actor(kind="import", session="A")
CARRY = Actor(kind="carry", session="A")
DOC = "madeupdocument0001"
OWNER = core.DEFAULT_OWNER
TEMPLATE = tempfile.TemporaryDirectory(prefix="principal-swap-")
WIN_KINDS = ("board", "inhand", "progress", "reach", "smoke")


def who(session="A", kind="sitting", agent_id=None):
    return Actor(kind=kind, session=session, call="c1", agent_id=agent_id)


# ---------------------------------------------------------------- a made-up home that holds an import

def attempt(h, kind, actor, apply):
    return core.attempt(kind, actor, json.dumps({"made-up": os.urandom(4).hex()}).encode(), apply, home=h)["seq"]


def node(t, nid, side="user", text="made-up words"):
    t.put("node", {"owner": OWNER, "id": nid}, {"side": side, "question": "what of " + nid, "seq": t.seq})
    t.put("thesis", {"node": t.node(OWNER, nid)["rid"], "ord": 0}, {"title": nid, "text": text})


def imported(h, tag="one"):
    """A made-up first import: its rows, report, exports and key, as the real one leaves them."""
    def rows(t):
        node(t, "alpha-" + tag)
        node(t, "beta-" + tag, text="b\u00e9ta \u2014 \u8a9e")
        t.put("line", {"owner": OWNER, "id": "L-" + tag}, {"state": "open", "seq": t.seq})
        t.put("job", {"id": "j-" + tag}, {"kind": "check", "state": "done", "body": "{}", "seq": t.seq})
        t.put("settling", {"spec_sha": "s-" + tag, "model": "m"}, {"n": 3, "seq": t.seq})
    seq = attempt(h, "import", IMPORT, rows)
    os.makedirs(FI.s1_dir(h), 0o700, exist_ok=True)
    rep = {"seq": seq, "client_id": "a-" + tag, "compare": {"ok": False, "differing": 1}, "tag": tag}
    for path, d in ((FI.report_path(h), rep), (FI.imported_path(h), {"questions": [], "tag": tag}),
                    (FI.export_path(h), {"exported": tag})):
        with open(path, "w") as fh:
            json.dump(d, fh)
    with core.state_lock(h):
        core.merge_state({FI.STATE_KEY: {"seq": seq, "graph_sha256": tag}}, h)
    return seq


def freeze(h):
    record.set_flag(TERMINAL, frozen=DOC, home=h)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-swap-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.h = os.path.join(self.tmp, "home")
        env = mock.patch.dict(os.environ, {"PRINCIPAL_HOME": self.h})
        sync = mock.patch.object(os, "fsync", lambda fd: None)     # a kill keeps what was written: the disk is not tested
        for p in (env, sync):
            p.start()
            self.addCleanup(p.stop)
        for k in ("PRINCIPAL_CALL", "PRINCIPAL_FAULT"):
            os.environ.pop(k, None)
        if not os.path.exists(TEMPLATE.name + "/home"):          # made once: a store's making is slow
            core.init(self.h, mode="chat")
            core.merge_state({"unrelated": {"kept": True}}, self.h)
            freeze(self.h)
            imported(self.h)
            shutil.copytree(self.h, TEMPLATE.name + "/home")
        else:
            shutil.copytree(TEMPLATE.name + "/home", self.h)

    # ---- readings

    def rows(self, path=None):
        """Every row of a store file, read from a copy of it and its -wal: reading changes nothing."""
        path = path or paths.db(self.h)
        d = tempfile.mkdtemp(dir=self.tmp)
        for s in ("", "-wal"):
            if os.path.exists(path + s):
                shutil.copyfile(path + s, os.path.join(d, "x.db" + s))
        c = sqlite3.connect(os.path.join(d, "x.db"))
        try:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            return D.digest(c)
        finally:
            c.close()
            shutil.rmtree(d)

    def facts(self, top=None):
        """One reading of the home (or of one directory of it): each store's rows, each other file's bytes."""
        out, top = {}, top or self.h
        for d, _, names in os.walk(top):
            for n in names:
                p = os.path.join(d, n)
                if n.endswith((".lock", "-wal", "-shm")) or p == os.path.join(FI.s1_dir(self.h), "lock"):
                    continue
                out[os.path.relpath(p, top)] = self.rows(p) if n.endswith(".db") else D._sha_file(p)
        return out

    def kept(self, name):
        return os.path.join(D.kept_dir(self.h), name)

    def bytes_of(self, name):
        d = self.kept(name)
        return {os.path.relpath(os.path.join(x, n), d): D._sha_file(os.path.join(x, n))
                for x, _, ns in os.walk(d) for n in ns}

    def state(self):
        return core.read_state(self.h)

    def meta(self, path=None):
        c = core._ro_immutable(path or paths.db(self.h))
        try:
            return D._meta(c)
        finally:
            c.close()

    def words(self, fn, *a, **kw):
        with self.assertRaises(Refused) as cm:
            fn(*a, **kw)
        self.assertNotIn(self.h, str(cm.exception))
        return str(cm.exception).split(": ", 1)[0].split(", ")

    def refused(self, word, fn, *a, **kw):
        """Refused with this one word, and nothing changed: every row, every byte."""
        before = self.facts()
        self.assertEqual(self.words(fn, *a, **kw), [word])
        self.assertEqual(self.facts(), before)

    # ---- acts

    def run_(self, op, fault=None, session="A", rc=None, how="none", name=None):
        env = dict(os.environ, PRINCIPAL_HOME=self.h, PRINCIPAL_FAULT=fault or "")
        got = subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "run", op, session, how] +
                             ([name] if name else []), env=env, capture_output=True, text=True)
        self.assertEqual(got.returncode, rc if rc is not None else (-9 if fault else 0), got.stderr[-2000:])
        return json.loads(got.stdout) if got.returncode == 0 else got.stderr

    def health(self):
        """What `principal health` says of a swap, whether the store stands or not."""
        got = subprocess.run([sys.executable, "-B", "-m", "store.cli", "health"], capture_output=True, text=True,
                             cwd=os.path.dirname(os.path.abspath(__file__)), env=dict(os.environ, PRINCIPAL_HOME=self.h))
        js = json.loads(got.stdout)
        self.assertEqual(got.returncode, 0 if js["ok"] else 2, got.stderr[-2000:])
        return {k: js[k] for k in ("swap_pending", "swap_begun") if k in js}

    def child(self):
        """Another process with the store open (the write connection every command opens); it takes orders."""
        p = subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), "child", paths.db(self.h)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def end():
            p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()
        self.addCleanup(end)

        def say(word, wait=True):
            p.stdin.write(word + "\n")
            p.stdin.flush()
            return p.stdout.readline().strip() if wait else None
        self.assertEqual(p.stdout.readline().strip(), "open")
        return say

    def raw(self, sql, *a):
        c = core._connect(paths.db(self.h), "rw", 1000)
        try:
            c.execute(sql, a)
        finally:
            c.close()

    def carried(self):
        attempt(self.h, "job", CARRY, lambda t: t.put("job", {"id": "carried"}, {
            "kind": "check", "state": "done", "body": "{}", "seq": t.seq}))

    # ---- what must hold of a store set aside

    def whole(self, name, was, stores=("store.db", "original.db")):
        for s in stores:
            self.assertEqual(self.rows(os.path.join(self.kept(name), s)), was["store/principal.db"], s)
        man = D._load(os.path.join(self.kept(name), "manifest.json"))
        for f, d in man["files"].items():
            self.assertEqual(D._sha_file(os.path.join(self.kept(name), f)), d["sha256"], f)

    def empty(self, name):
        """The live store is an empty one of the same id, frozen as before, and an import is offered to it."""
        c = core.open_store(self.h, "ro")
        try:
            self.assertIsNone(FI.why_not_first(c, None, self.state()))
            self.assertEqual(D._discarded(D._meta(c))[-1], name)
        finally:
            c.close()
        flag = record.read(self.h)
        self.assertEqual((flag.record, flag.frozen, flag.store), ("files", DOC, True))
        self.assertEqual(self.state()["unrelated"], {"kept": True})
        self.assertNotIn(FI.STATE_KEY, self.state())
        self.assertIsNone(D.pending(self.h))


class Whole(Base):
    def test_a_discard_sets_all_aside_and_leaves_an_empty_store(self):
        self.carried()
        core.backup(self.h)
        was, meta, key = self.facts(), self.meta(), self.state()[FI.STATE_KEY]
        jr = D._sha_file(paths.journal_bin(self.h))
        got = D.discard(who())
        name = got["kept"]
        self.assertRegex(name, r"^\d{8}T\d{9}Z-seq%d-discard$" % got["seq"])
        self.assertEqual(got["written"], {})
        self.assertEqual(got["tables"]["node"], 2)
        self.whole(name, was)
        self.empty(name)
        d = self.kept(name)
        for f, rel in (("report.json", "report.json"), ("imported.json", "imported.json"), ("export.json", "export.json")):
            self.assertEqual(D._sha_file(os.path.join(d, "s1", f)), was["store/s1/" + rel])
            self.assertFalse(os.path.exists(os.path.join(FI.s1_dir(self.h), rel)))
        self.assertEqual(D._sha_file(os.path.join(d, "graph.json")), was["store/s1/imported.json"])
        self.assertFalse(os.path.exists(os.path.join(d, "graph-export.json")))
        self.assertEqual(D._load(os.path.join(d, "state-key.json")), key)
        c = core._ro_immutable(os.path.join(d, "store.db"))
        self.assertEqual(D._load(os.path.join(d, "ids.json")), json.loads(json.dumps(ids.ids_of(c))))
        c.close()
        self.assertTrue(os.path.exists(os.path.join(d, "done.json")))
        now = self.meta()
        for k in record.FLAG:
            self.assertEqual(now[k], meta[k])
        self.assertEqual(json.loads(now["discarded"]), [name])
        self.assertEqual(now["init_mode"], "chat")
        self.assertNotIn("carried", now)
        self.assertEqual(D._sha_file(paths.journal_bin(self.h)), jr)
        self.assertEqual(os.stat(d).st_mode & 0o777, 0o700)
        self.assertTrue(all(os.stat(os.path.join(d, f)).st_mode & 0o077 == 0 for f in os.listdir(d)))

    def test_a_clean_import_s_graph_is_exported(self):
        os.unlink(FI.imported_path(self.h))
        d = self.kept(D.discard(who())["kept"])
        G = D._load(os.path.join(d, "graph-export.json"))
        self.assertEqual({q["id"] for q in G["questions"]}, {"alpha-one", "beta-one"})
        self.assertFalse(os.path.exists(os.path.join(d, "graph.json")))

    def test_the_lock_the_permits_and_the_fetch_stay(self):                      # F4
        s1 = FI.s1_dir(self.h)
        for f in ("permits/p1.json", "fetch/f1/tab", "fetch-sessions/A"):
            os.makedirs(os.path.dirname(os.path.join(s1, f)), exist_ok=True)
            open(os.path.join(s1, f), "w").close()
        open(os.path.join(s1, "lock"), "a").close()
        ino = os.stat(os.path.join(s1, "lock")).st_ino
        d = self.kept(D.discard(who())["kept"])
        self.assertEqual(sorted(os.listdir(s1)), ["fetch", "fetch-sessions", "lock", "permits"])
        self.assertEqual(os.stat(os.path.join(s1, "lock")).st_ino, ino)
        self.assertEqual(sorted(os.listdir(os.path.join(d, "s1"))), ["export.json", "imported.json", "report.json"])

    def test_the_backup_of_the_day_is_kept(self):                                # F5
        b = core.backup(self.h)
        was = D._sha_file(b)
        name = D.discard(who())["kept"]
        before = self.bytes_of(name)
        self.assertEqual(before[os.path.basename(b)], was)
        core.backup(self.h)
        self.assertNotEqual(D._sha_file(b), was)
        self.assertEqual(self.bytes_of(name), before)

    def test_a_second_discard_keeps_both(self):
        one_was = self.facts()
        one = D.discard(who())["kept"]
        before = self.bytes_of(one)
        imported(self.h, "two")
        two_was = self.facts()
        two = D.discard(who())["kept"]
        self.assertEqual(self.bytes_of(one), before)
        self.whole(one, one_was)
        self.whole(two, two_was)
        self.assertEqual(json.loads(self.meta()["discarded"]), [one, two])

    def test_the_copy_must_read_back_equal(self):
        real = D._backup_into

        def short(src, path):
            real(src, path)
            c = sqlite3.connect(path)
            c.execute("UPDATE thesis SET text='other words' WHERE title='alpha-one'")
            c.commit()
            c.close()
        was = self.rows()
        with mock.patch.object(D, "_backup_into", short), self.assertRaises(StoreFail):
            D.discard(who())
        self.assertEqual(self.rows(), was)
        self.assertIsNone(D.pending(self.h))
        self.assertTrue(all(n.endswith(".part") for n in os.listdir(D.kept_dir(self.h))))

    def test_a_fault_of_the_disk_is_a_class_word(self):
        was = self.rows()
        with mock.patch.object(D, "_copy", side_effect=OSError(28, "no space", self.h)), \
                self.assertRaises(StoreFail) as cm:
            D.discard(who())
        self.assertIn("(OSError)", str(cm.exception))
        self.assertNotIn(self.h, str(cm.exception))
        self.assertEqual(self.rows(), was)

    def test_digest_tells_type_order_and_schema(self):
        def one(*sql):
            c = sqlite3.connect(":memory:")
            for s in ("CREATE TABLE a(k TEXT PRIMARY KEY, v)",) + sql:
                c.execute(s)
            return D.digest(c)
        base = one("INSERT INTO a VALUES('x', 1)", "INSERT INTO a VALUES('y', 2)")
        self.assertEqual(base, one("INSERT INTO a VALUES('y', 2)", "INSERT INTO a VALUES('x', 1)"))
        self.assertNotEqual(base, one("INSERT INTO a VALUES('x', '1')", "INSERT INTO a VALUES('y', 2)"))
        self.assertNotEqual(one("INSERT INTO a VALUES('x', '01')"), one("INSERT INTO a VALUES('x', x'01')"))
        self.assertNotEqual(base["schema"], one("CREATE INDEX i ON a(v)")["schema"])


class Refusals(Base):
    def test_not_frozen(self):
        record.set_flag(TERMINAL, frozen="", home=self.h)
        self.refused("not-frozen", D.discard, who())

    def test_not_files(self):
        record.set_flag(TERMINAL, record="store", home=self.h)
        self.refused("not-files", D.discard, who())

    def test_flip_pending(self):
        d = os.path.join(self.h, "switch")
        os.mkdir(d)
        for n, done in (("flip-1.json", True), ("flip-2.json", False)):
            with open(os.path.join(d, n), "w") as fh:
                json.dump({"files": [], "done": done}, fh)
        self.assertEqual(D.would_refuse(self.h), {})             # at files no file is aside: the flag comes back last
        record.set_flag(TERMINAL, record="store", home=self.h)
        self.assertEqual(self.words(D.discard, who()), ["flip-pending", "not-files"])
        flag = record.read(self.h)
        self.assertEqual(D.flip_begun(self.h, flag), "flip")
        for said, begun in ((json.dumps({"done": True, "back": True}), "flip-back"), ("{half", "unknown"), ("[]", "unknown")):
            with open(os.path.join(d, "flip-2.json"), "w") as fh:
                fh.write(said)
            self.assertEqual((D.flip_begun(self.h, flag), D.would_refuse(self.h)), (begun, {"flip-pending": 1, "not-files": 1}))
        with open(os.path.join(d, "flip-2.json"), "w") as fh:
            json.dump({"done": True}, fh)
        self.assertEqual(D.would_refuse(self.h), {"not-files": 1})
        self.assertIsNone(D.flip_begun(self.h, flag))

    def test_record_fault(self):
        core.merge_state({"freeze_id": "0" * 16}, self.h)
        self.refused("record-fault", D.discard, who())

    def test_no_import(self):
        st = self.state()
        key = st.pop(FI.STATE_KEY)
        core.write_state(st, self.h)
        self.assertIn("no-import", self.words(D.discard, who()))
        core.merge_state({FI.STATE_KEY: key}, self.h)
        name = D.discard(who())["kept"]
        self.refused("no-import", D.discard, who())
        self.assertTrue(os.path.isdir(self.kept(name)))

    def test_no_store(self):
        h = os.path.join(self.tmp, "bare")
        self.assertEqual(self.words(D.discard, who(), home=h), ["no-import"])
        self.assertEqual(self.words(D.put_back, who(), home=h), ["no-import"])
        self.assertFalse(os.path.exists(h))

    def test_in_use(self):
        say = self.child()
        say("begin")
        with mock.patch.dict(os.environ, PRINCIPAL_BUSY_MS="100"):
            self.refused("in-use", D.discard, who())
            self.assertEqual(D.would_refuse(self.h), {"in-use": 1})
            with mock.patch.object(core, "_store_in_use", return_value=False):   # and one that came after the look
                self.refused("in-use", D.discard, who())
        say("rollback")
        with FI._lock(self.h):
            self.refused("in-use", D.discard, who())
        say("close")
        D.discard(who())

    def test_line_open(self):
        with self.assertRaises(Refused):                         # the failed write: guard 2 refuses it at files
            attempt(self.h, "write", TERMINAL, lambda t: node(t, "gamma"))
        self.refused("line-open", D.discard, who())
        i, line = journal.journal(self.h).find(journal.lines(home=self.h)[0]["id"])
        journal.journal(self.h).set(i, pid=0)                    # its writer has gone
        core.withdraw(line["id"], "made up", TERMINAL, home=self.h)
        self.assertEqual(D.would_refuse(self.h), {})

    def test_a_start_under_the_lock_is_no_open_line(self):
        self.assertIn("STORE UNREACHABLE", kit.start_under_lock(self.h))
        self.assertEqual(D.would_refuse(self.h), {})
        with self.assertRaises(StoreFail), mock.patch.object(core, "_free", return_value=0):      # the session's own bars
            attempt(self.h, "write", who("another"), lambda t: node(t, "gamma"))
        self.refused("line-open", D.discard, who())
        j = journal.journal(self.h)
        j.set(j.find(journal.lines(home=self.h)[0]["id"])[0], state="struck")
        D.discard(who())

    def test_line_open_after_the_first_look(self):
        lines = [[], [{"id": "x", "state": "failed", "pid": 0}]]
        with mock.patch.object(D, "_lines", side_effect=lambda home: lines.pop(0)):
            self.refused("line-open", D.discard, who())

    def test_no_space(self):
        n = D._size(self.h)
        with mock.patch.object(core, "_free", return_value=3 * n - 1):
            self.refused("no-space", D.discard, who())

    def test_would_refuse_says_every_word(self):
        record.set_flag(TERMINAL, frozen="", home=self.h)
        with mock.patch.object(core, "_free", return_value=1):
            self.assertEqual(D.would_refuse(self.h), {"not-frozen": 1, "no-space": 1})


class Written(Base):
    def change(self, tbl, key, actor="sitting", seq=None, kind="write"):
        c = core._connect(paths.db(self.h), "rw", 1000)
        try:
            seq = c.execute("INSERT INTO txn(seq, at, actor, kind, client_id) VALUES(?, 'now', ?, ?, ?)",
                            (seq, actor, kind, os.urandom(6).hex())).lastrowid
            c.execute("INSERT INTO change(seq, n, tbl, key, op) VALUES(?, 1, ?, ?, 'upd')", (seq, tbl, json.dumps(key)))
        finally:
            c.close()
        return seq

    def test_each_content_table(self):
        c = core.open_store(self.h, "ro")
        tables = [t for t in D._tables(c) if t not in record.BOOKKEEPING]
        c.close()
        self.assertIn("settling", tables)
        self.assertGreater(len(tables), 25)
        want = {}
        for t in tables:
            self.change(t, {"id": "x"})
            want[t] = 1
            c = core.open_store(self.h, "ro")
            self.assertEqual({k: len(v) for k, v in D._written(c, self.h).items()}, want, t)
            c.close()
        self.refused("written", D.discard, who())
        for t in sorted(record.BOOKKEEPING):
            self.change(t, {"id": "x"})
        self.assertEqual(D.would_refuse(self.h), {"written": len(tables)})

    def test_a_settling_row_alone(self):
        self.change("settling", {"spec_sha": "s", "model": "m"}, kind="settle")
        self.refused("written", D.discard, who())

    def test_a_row_from_before_the_import(self):
        seq = self.state()[FI.STATE_KEY]["seq"]
        self.assertGreater(seq, 1)                               # the freeze stands before it
        c = core._connect(paths.db(self.h), "rw", 1000)
        c.execute("INSERT INTO change(seq, n, tbl, key, op) VALUES(?, 90, 'node', '{\"id\":\"early\"}', 'ins')", (seq - 1,))
        c.close()
        self.refused("written", D.discard, who())

    def test_the_import_only_where_key_and_report_agree(self):
        rep = FI.read_report(self.h)
        with open(FI.report_path(self.h), "w") as fh:
            json.dump(dict(rep, seq=rep["seq"] + 1), fh)
        self.refused("written", D.discard, who())

    def test_another_import_is_written(self):
        attempt(self.h, "import", IMPORT, lambda t: node(t, "gamma"))
        self.refused("written", D.discard, who())

    def test_the_carry_passes(self):
        self.carried()
        self.assertEqual(D.would_refuse(self.h), {})

    def window(self, inside):
        """A flip, the rows `inside` writes, and the way back."""
        record.set_flag(TERMINAL, record="store", home=self.h)
        inside()
        record.set_flag(TERMINAL, record="files", home=self.h)

    def state_rows(self):
        for t in ("job", "inhand", "session"):
            self.change(t, {"id": "x"}, kind=t)
        for k in WIN_KINDS:
            self.change("doc", {"id": "x", "kind": k, "owner": OWNER}, kind="doc")

    def test_a_closed_window_s_state_rows_pass(self):                            # B3
        self.window(self.state_rows)
        self.assertEqual(D.would_refuse(self.h), {})
        D.discard(who())

    def test_the_same_rows_outside_it_are_written(self):
        self.window(lambda: None)
        self.state_rows()
        self.assertEqual(D.would_refuse(self.h), {"written": 8})

    def test_an_open_window_exempts_nothing(self):
        record.set_flag(TERMINAL, record="store", home=self.h)
        self.state_rows()
        self.assertEqual(D.would_refuse(self.h), {"not-files": 1, "written": 8})

    def test_other_rows_in_a_window_are_written(self):
        self.window(lambda: (self.change("line", {"owner": OWNER, "id": "L9"}),
                             self.change("doc", {"id": "x", "kind": "conventions", "owner": OWNER})))
        self.assertEqual(D.would_refuse(self.h), {"written": 2})

    def test_with_written_is_the_terminal_s(self):
        attempt(self.h, "import", IMPORT, lambda t: node(t, "gamma"))
        for a in (who(), who(kind="principal"), who(kind=None), None, Actor("sitting", "terminal", terminal=True)):
            before = self.facts()
            with self.assertRaises(Refused):
                D.discard(a, with_written=True)
            self.assertEqual(self.facts(), before)

    def test_with_written_goes_on_and_names_the_keys(self):
        def rows(t):
            node(t, "gamma")
            t.put("owed", {"id": "o-stays"}, {"kind": "job", "text": "made up"})
            t.put("owed", {"id": "o-gone"}, {"kind": "job", "text": "made up"})
        attempt(self.h, "import", IMPORT, rows)
        attempt(self.h, "import", IMPORT, lambda t: t.drop("owed", {"id": "o-gone"}))
        was = self.facts()
        got = D.discard(TERMINAL, with_written=True)
        self.assertEqual(got["written"], {"node": 1, "thesis": 1, "owed": 2})
        d = self.kept(got["kept"])
        rows, all_ids = D._load(os.path.join(d, "written.json")), D._load(os.path.join(d, "ids.json"))
        self.assertEqual({t: len(k) for t, k in rows.items()}, {"node": 1, "thesis": 1, "owed": 1})
        for t, keys in rows.items():
            for k in keys:
                self.assertIn(k, all_ids[t])
        self.assertIn("gamma", json.dumps(rows["node"]))
        self.assertIn("o-stays", json.dumps(rows["owed"]))
        self.assertEqual(D._load(os.path.join(d, "manifest.json"))["written_gone"], {"owed": [{"id": "o-gone"}]})
        self.whole(got["kept"], was)
        self.empty(got["kept"])

    def test_with_written_passes_over_that_word_alone(self):
        self.change("line", {"id": "x"})
        record.set_flag(TERMINAL, frozen="", home=self.h)
        self.assertEqual(self.words(D.discard, TERMINAL, with_written=True), ["not-frozen"])


class Kills(Base):
    def test_every_step(self):
        """Killed after each step, run again by the same session with no kind, and once put back."""
        base = os.path.join(self.tmp, "base")
        shutil.copytree(self.h, base)
        for n in [str(i) for i in range(1, 11)] + ["5a", "5b", "5c", "7a", "8a"]:
            with self.subTest(n):
                shutil.rmtree(self.h)
                shutil.copytree(base, self.h)
                was, key = self.facts(), self.state()[FI.STATE_KEY]
                self.run_("discard", "discard-" + n)
                step = int(n[0]) if n != "10" else 10
                begun = [f for f in os.listdir(D.kept_dir(self.h)) if f != D.PENDING]
                self.assertEqual(len(begun), 1)
                first = self.bytes_of(begun[0])
                if step < 4:
                    self.assertIsNone(D.pending(self.h))
                    self.assertEqual(self.rows(), was["store/principal.db"])
                elif step < 10:
                    self.assertEqual(set(D.pending(self.h)) & {"op", "name", "session"}, {"op", "name", "session"})
                    self.assertEqual(self.words(D.discard, who("B")), ["swap-pending"])
                    self.assertEqual(self.words(D.discard, who(agent_id="h1")), ["swap-pending"])
                    self.assertEqual(self.words(D.put_back, who()), ["swap-pending"])
                    self.assertEqual(D.would_refuse(self.h), {"swap-pending": 1})
                    if step > 4:                                 # at 4 its own probe row would go into the store looked at below
                        self.assertEqual(self.health(), {"swap_pending": True, "swap_begun": "discard"})
                if n in ("5", "5a", "5b", "5c", "6"):
                    with self.assertRaises(record.RecordFault) as cm:
                        record.read(self.h)
                    self.assertEqual(cm.exception.why, "store-gone")
                if n in ("7", "8", "8a"):                        # the state key still bars an import
                    c = core.open_store(self.h, "ro")
                    self.assertIn("recorded in state.json", FI.why_not_first(c, None, self.state()))
                    c.close()
                if step == 10:
                    self.assertEqual(self.words(D.discard, who(kind=None)), ["no-import"])
                    self.assertEqual(self.health(), {})
                    name = begun[0]
                else:
                    name = self.run_("discard")["kept"]
                self.assertEqual(name == begun[0] or begun[0] == name + ".part", step >= 4)
                self.whole(name, was)
                self.empty(name)
                now = self.bytes_of(begun[0])
                self.assertEqual({f: now[f] for f in first if not f.startswith("original")},
                                 {f: v for f, v in first.items() if not f.startswith("original")})
                self.assertEqual(now["s1/report.json"] if step >= 4 else was["store/s1/report.json"],
                                 was["store/s1/report.json"])
                self.assertEqual("stale-new.db" in os.listdir(self.kept(name)), step == 3)   # N1
                kept = self.bytes_of(name)
                self.run_("put-back")
                self.assertEqual(self.bytes_of(name), kept)
                self.assertEqual(self.state()[FI.STATE_KEY], key)
                self.assertEqual(D._sha_file(FI.report_path(self.h)), was["store/s1/report.json"])
                now = self.rows()["tables"]
                self.assertEqual({t: v for t, v in now.items() if t != "meta"},
                                 {t: v for t, v in was["store/principal.db"]["tables"].items() if t != "meta"})

    def test_the_terminal_finishes_another_s(self):
        self.run_("discard", "discard-4")
        self.assertEqual(self.words(D.discard, who("unknown", None)), ["swap-pending"])
        D.discard(TERMINAL)
        self.assertIsNone(D.pending(self.h))

    def test_the_command_line_finishes_it_whatever_the_kind(self):
        """Its role stood in the store set aside: at step 5 no store stands, and the session's call has no kind."""
        self.run_("discard", "discard-5")

        def cli_(session):
            call = journal.record_call({"session": session, "kind": None}, home=self.h)
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.dict(os.environ, PRINCIPAL_CALL=call), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                return cli.main(["switch", "discard"]), out.getvalue(), err.getvalue()
        code, _, err = cli_("B")
        self.assertEqual(code, 4)
        self.assertIn("swap-pending", err)
        code, out, err = cli_("A")
        self.assertEqual(code, 0, err)
        self.empty(json.loads(out)["kept"])

    def test_finished_where_the_config_directory_is_moved(self):
        """D5: with PRINCIPAL_CONFIG_DIR set, a swap stopped while no live store stands is finished by the same command."""
        base = os.path.join(self.tmp, "base")
        os.chmod(self.h, 0o700)
        shutil.copytree(self.h, base)
        account = os.path.join(self.tmp, "account")
        os.makedirs(account)
        for n in ("5a", "5", "6"):
            with self.subTest(n):
                shutil.rmtree(self.h)
                shutil.copytree(base, self.h)
                self.run_("discard", "discard-" + n)
                self.assertFalse(os.path.lexists(paths.db(self.h)))
                call = journal.record_call({"session": "A", "kind": None}, home=self.h)
                env = dict(os.environ, HOME=account, PRINCIPAL_HOME=os.path.realpath(self.h), PRINCIPAL_CALL=call,
                           PRINCIPAL_CONFIG_DIR=os.path.realpath(self.h))
                env.pop("CLAUDE_CONFIG_DIR", None)
                got = subprocess.run([sys.executable, "-B", os.path.join(HERE, "store", "cli.py"), "switch", "discard"],
                                     env=env, cwd=account, capture_output=True, text=True, stdin=subprocess.DEVNULL)
                self.assertEqual(got.returncode, 0, got.stderr)
                self.empty(json.loads(got.stdout)["kept"])

    def test_no_restore_while_a_swap_is_begun(self):
        """D2: the swap would then call the restored store its own empty one."""
        base = os.path.join(self.tmp, "base")
        shutil.copytree(self.h, base)
        for n in ("5", "7"):
            with self.subTest(n):
                shutil.rmtree(self.h)
                shutil.copytree(base, self.h)
                backup, was = core.backup(self.h), self.facts()["store/principal.db"]
                self.run_("discard", "discard-" + n)
                self.refused("swap-pending", core.restore, backup, home=self.h, generation=True)
                name = self.run_("discard")["kept"]
                self.empty(name)
                self.whole(name, {"store/principal.db": was})
                c = core.open_store(self.h, "ro")
                self.addCleanup(c.close)
                self.assertEqual(c.execute("SELECT count(*) FROM node").fetchone()[0], 0)
                key = D._load(os.path.join(self.kept(name), "state-key.json"))
                self.assertEqual(key["graph_sha256"], "one")
                self.assertEqual(core.restore(backup, home=self.h, generation=True)["generation"], "other-generation")

    def test_an_unreadable_pending_stops_all(self):
        self.run_("discard", "discard-5")
        with open(os.path.join(D.kept_dir(self.h), D.PENDING), "w") as fh:
            fh.write("{")
        self.assertEqual(self.health(), {"swap_pending": True, "swap_begun": None})
        for fn in (lambda: D.discard(who()), lambda: D.put_back(who()), lambda: D.would_refuse(self.h)):
            with self.assertRaises(StoreFail) as cm:
                fn()
            self.assertIn("swap-pending", str(cm.exception))


class Late(Base):
    """Another process that has the store open, or a -wal of its own at the live path: the row is in the store that is
    live or in the one kept, and no file is a mixture."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(D, "HELD_WAIT", 0.3)
        p.start()
        self.addCleanup(p.stop)
        self.was = self.facts()

    def at_step_6(self, act):
        real = D._late

        def late(*a):
            act()
            return real(*a)
        return mock.patch.object(D, "_late", late)

    def back(self, extra=0):
        """All as it was, the copy kept, PENDING ended as refused, and the next discard goes on."""
        name, = (n for n in os.listdir(D.kept_dir(self.h)) if n.endswith("-discard"))
        self.assertIsNone(D.pending(self.h))
        self.assertTrue(os.path.exists(os.path.join(self.kept(name), "refused.json")))
        self.assertFalse(os.path.exists(os.path.join(self.kept(name), "original.db")))
        now, was = self.rows()["tables"], self.was["store/principal.db"]["tables"]
        changed = {t for t in was if now[t] != was[t]}
        self.assertEqual(changed, {"txn"} if extra else set())
        self.assertEqual(now["txn"]["rows"], was["txn"]["rows"] + extra)
        self.whole(name, self.was, stores=("store.db",))
        for f in ("report.json", "imported.json", "export.json"):
            self.assertEqual(D._sha_file(os.path.join(FI.s1_dir(self.h), f)), self.was["store/s1/" + f])
        self.assertTrue(record.read(self.h).store)
        return name

    def test_a_write_after_step_5_that_stays_open(self):
        say = self.child()
        with self.at_step_6(lambda: self.assertEqual(say("write"), "written")):
            self.assertEqual(self.words(D.discard, who()), ["late-write"])
        self.assertEqual(say("write"), "written")                # its -wal is where it takes it to be
        say("close")
        self.back(extra=2)

    def test_a_write_after_step_5_that_closed(self):
        say = self.child()
        with self.at_step_6(lambda: (self.assertEqual(say("write"), "written"), say("close"))):
            self.assertEqual(self.words(D.discard, who()), ["late-write"])
        self.back(extra=1)

    def test_a_writer_that_waited_for_the_lock(self):
        say = self.child()
        real = D._build_new

        def build(*a):
            say("write", wait=False)
            return real(*a)
        with mock.patch.object(D, "_build_new", build), mock.patch.object(D, "HELD_WAIT", 2), \
                self.at_step_6(lambda: self.assertEqual(say(""), "written")):
            self.assertEqual(self.words(D.discard, who()), ["late-write"])
        say("close")
        self.back(extra=1)

    def test_an_idle_connection_is_waited_for_then_refused(self):
        """It could write into the moved file later, and its close could unlink the new store's -wal by the path."""
        say = self.child()
        self.assertEqual(self.words(D.discard, who()), ["late-write"])
        say("close")
        self.back()
        say = self.child()
        with self.at_step_6(lambda: say("close")):
            self.empty(D.discard(who())["kept"])

    def test_our_own_close_unlinks_nothing_at_the_live_path(self):
        wal = paths.db(self.h) + "-wal"
        real = D._Held.close

        def close(held):
            if held.w is not None:
                with open(wal, "w") as fh:
                    fh.write("another's")
            real(held)
        with mock.patch.object(D._Held, "close", close):
            self.assertEqual(self.words(D.discard, who()), ["late-write"])
        name = self.back()
        with open(os.path.join(self.kept(name), "stray.db-wal")) as fh:
            self.assertEqual(fh.read(), "another's")

    def test_a_planted_wal_before_and_after_step_7(self):                        # F3
        base = os.path.join(self.tmp, "base")
        shutil.copytree(self.h, base)
        for n in ("5", "6", "7a"):
            for s in ("-wal", "-shm"):
                with self.subTest(n + s):
                    shutil.rmtree(self.h)
                    shutil.copytree(base, self.h)
                    self.run_("discard", "discard-" + n)
                    with open(paths.db(self.h) + s, "w") as fh:
                        fh.write("planted")
                    self.assertEqual(self.words(D.discard, who(kind=None)), ["late-write"])
                    name = self.back()
                    with open(os.path.join(self.kept(name), "stray.db" + s)) as fh:
                        self.assertEqual(fh.read(), "planted")
                    self.assertEqual(os.path.exists(os.path.join(self.kept(name), "stray.db")), n == "7a")
                    again = D.discard(who())["kept"]
                    self.whole(again, self.was)
                    self.empty(again)

    def test_a_wal_that_comes_as_the_new_store_goes_live(self):
        """Not there at step 6, there once the new file is: they and the new file go into NAME."""
        real, new = D._move, D._new_path(self.h)

        def move(src, dst):
            got = real(src, dst)
            if src == new:
                with open(dst + "-wal", "w") as fh:
                    fh.write("planted")
            return got
        with mock.patch.object(D, "_move", move):
            self.assertEqual(self.words(D.discard, who()), ["late-write"])
        name = self.back()
        with open(os.path.join(self.kept(name), "stray.db-wal")) as fh:
            self.assertEqual(fh.read(), "planted")
        self.assertTrue(os.path.exists(os.path.join(self.kept(name), "stray.db")))

    def test_a_stray_wal_is_never_taken_for_the_original_s(self):
        """Even where the original's own is gone from NAME, folded in by one who opened it there."""
        self.run_("discard", "discard-5")
        name = D.pending(self.h)["name"]
        org = os.path.join(self.kept(name), "original.db")
        c = core._connect(org, "rw", 1000)
        c.execute("SELECT * FROM meta").fetchall()
        c.close()
        self.assertFalse(os.path.exists(org + "-wal"))
        with open(paths.db(self.h) + "-wal", "w") as fh:
            fh.write("planted")
        self.assertEqual(self.words(D.discard, who()), ["late-write"])
        self.back()
        self.assertTrue(os.path.exists(os.path.join(self.kept(name), "stray.db-wal")))

    def test_the_moving_back_killed_at_every_point(self):
        base = os.path.join(self.tmp, "base")
        shutil.copytree(self.h, base)
        for n in "abcd":
            with self.subTest(n):
                shutil.rmtree(self.h)
                shutil.copytree(base, self.h)
                self.run_("discard", "discard-7a")
                with open(paths.db(self.h) + "-wal", "w") as fh:
                    fh.write("planted")
                self.run_("discard", "discard-back-" + n)
                self.assertIn("late-write", self.run_("discard", rc=4))
                self.back()

    def test_a_write_between_a_kill_and_the_next_run(self):
        self.run_("discard", "discard-4")
        core.open_epoch(who("C"), "startup", home=self.h)
        now = self.rows()
        self.assertEqual(self.words(D.discard, who()), ["late-write"])
        self.assertEqual(self.rows(), now)

    def test_after_the_new_store_is_live_its_own_wal_is_no_fault(self):
        self.run_("discard", "discard-7")
        c = core.open_store(self.h, "ro")
        c.execute("SELECT * FROM meta").fetchall()
        c.close()
        self.assertTrue(os.path.exists(paths.db(self.h) + "-wal"))
        self.empty(self.run_("discard")["kept"])

    def test_a_move_never_overwrites(self):
        a, b = (os.path.join(self.tmp, n) for n in "ab")
        for p in (a, b):
            with open(p, "w") as fh:
                fh.write(p[-1])
        self.assertTrue(D._move(a, b))
        self.assertEqual([D._sha_file(p) for p in (b, b + ".2")], [core._sha(b"b"), core._sha(b"a")])
        self.assertFalse(D._move(a, b))


# ---------------------------------------------------------------- processes of their own

def _child(path):
    c = core._connect(path, "rw", 5000)
    c.execute("SELECT count(*) FROM txn").fetchone()
    print("open", flush=True)
    for line in sys.stdin:
        w = line.strip()
        if w == "begin":
            c.execute("BEGIN IMMEDIATE")
        elif w == "rollback":
            c.execute("ROLLBACK")
        elif w == "write":
            c.execute("INSERT INTO txn(at, kind, client_id) VALUES('late', 'write', ?)", (os.urandom(6).hex(),))
            w = "written"
        elif w == "close":
            c.close()
        elif not w:
            continue
        print(w, flush=True)


def _run(op, session, how, name=None):
    actor = TERMINAL if how == "terminal" else who(session, None if how == "none" else how)
    try:
        got = D.discard(actor) if op == "discard" else D.put_back(actor, name=name)
    except StoreFail as e:
        print(e, file=sys.stderr)
        return e.code
    print(json.dumps(got))
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["child"]:
        _child(sys.argv[2])
    elif sys.argv[1:2] == ["run"]:
        os.fsync = lambda fd: None
        if os.path.exists(paths.home()):
            sys.exit(_run(*sys.argv[2:]))
    else:
        unittest.main()
