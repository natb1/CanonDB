"""The store core (tools/store): init, the write path and its faults, withdraw, undo, backup, restore, reads by kind.

Every case runs in a temporary PRINCIPAL_HOME with made-up nodes; faults run in a subprocess with PRINCIPAL_FAULT."""

from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hypo import record  # noqa: E402  (loaded before any test names a home)
from store import core, journal, paths, roles  # noqa: E402
from store.roles import Actor, Refused, Stale, StoreFail  # noqa: E402

PRINCIPAL = Actor(kind="principal", session="s-test", terminal=True)
IMPORT = Actor(kind="import", session="s-import")

# One helper run in a subprocess: stdin = JSON {home, kind, session, ops, retry, op}; prints one JSON line.
RUNNER = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
from store import core
from store.roles import Actor, StoreFail
a = json.loads(sys.stdin.read())
os.environ["PRINCIPAL_HOME"] = a["home"]
actor = Actor(kind=a.get("kind", "principal"), session=a.get("session", "s-sub"))
try:
    if a.get("op") == "withdraw":
        ack = core.withdraw(a["id"], a["reason"], actor)
    else:
        ack = core.write(a.get("ops"), actor, retry=a.get("retry"))
    print(json.dumps({"code": 0, "ack": ack}))
except StoreFail as e:
    print(json.dumps({"code": e.code, "err": str(e)}))
    sys.exit(e.code)
"""


# init in a subprocess: argv = tools dir, home, barrier file (waited for), mode; prints one JSON line.
INIT_RUNNER = r"""
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from store import core
from store.roles import StoreFail
home, barrier = sys.argv[2], sys.argv[3]
while barrier != "-" and not os.path.exists(barrier):
    time.sleep(0.005)
try:
    print(json.dumps({"code": 0, "r": core.init(home, mode=sys.argv[4])}))
except StoreFail as e:
    print(json.dumps({"code": e.code, "err": str(e)}))
    sys.exit(e.code)
"""


def init_sub(home, barrier="-", mode="chat", fault=None, wait=True):
    env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_FAULT"}
    if fault:
        env["PRINCIPAL_FAULT"] = fault
    cmd = [sys.executable, "-c", INIT_RUNNER, HERE, home, barrier, mode]
    if not wait:
        return subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)


def run_sub(home, ops=None, fault=None, timeout=60, wait=True, **kw):
    env = {**os.environ, "PRINCIPAL_HOME": home}
    env.pop("PRINCIPAL_FAULT", None)
    if fault:
        env["PRINCIPAL_FAULT"] = fault
    env.update({k: str(v) for k, v in kw.pop("env", {}).items()})
    arg = json.dumps({"home": home, "ops": ops, **kw})
    cmd = [sys.executable, "-c", RUNNER, HERE]
    if not wait:
        p = subprocess.Popen(cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p.stdin.write(arg)
        p.stdin.close()
        return p
    p = subprocess.run(cmd, env=env, input=arg, capture_output=True, text=True, timeout=timeout)
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = {}
    return p.returncode, out, p.stderr


def attempt_id(err: str) -> str | None:
    for w in err.replace(")", " ").replace(";", " ").split():
        if w.startswith("a") and len(w) == 13 and all(ch in "0123456789abcdef" for ch in w[1:]):
            return w
    return None


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="store-test-")
        self._env = {k: os.environ.get(k) for k in ("PRINCIPAL_HOME", "PRINCIPAL_FAULT", "PRINCIPAL_MIN_FREE")}
        os.environ["PRINCIPAL_HOME"] = self.home
        os.environ.pop("PRINCIPAL_FAULT", None)
        os.environ["PRINCIPAL_MIN_FREE"] = "0"
        core._COLS.clear()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.home, ignore_errors=True)

    def seeded(self):
        """A store with roots `alpha` (user) and `omega` (ai) and a node `beta` raised by alpha."""
        core.init(self.home)
        record.set_made_up(self.home, "store")
        core.write([{"op": "node", "id": "alpha", "root": True, "side": "user", "fields": {"question": "a?"}},
                    {"op": "node", "id": "omega", "root": True, "side": "ai",
                     "fields": {"question": "o?", "project": "machine"}},
                    {"op": "node", "id": "beta", "raiser": "alpha", "fields": {"question": "b?"}}], IMPORT)

    def q(self, sql, *a):
        c = sqlite3.connect(paths.db(self.home))
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def seq_of(self, nid):
        return self.q("SELECT seq FROM node WHERE id=?", nid)[0][0]

    def line(self, aid):
        return journal.journal(self.home).find(aid)[1]


class T1Init(Base):
    def test_init_makes_files(self):
        r = core.init(self.home)
        db = paths.db(self.home)
        self.assertEqual(stat.S_IMODE(os.stat(db).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(paths.store_dir(self.home)).st_mode), 0o700)
        for f in (paths.journal_bin(self.home), paths.calls_bin(self.home)):
            with open(f, "rb") as fh:
                b = fh.read()
            self.assertEqual(len(b), 1 << 20)
            self.assertEqual(b.count(0), 1 << 20)
        st = core.read_state(self.home)
        self.assertEqual((st["store_id"], st["host"], st["docs_frozen"]), (r["store_id"], socket.gethostname(), False))
        self.assertEqual(self.q("SELECT v FROM meta WHERE k='schema_version'"), [(str(paths.SCHEMA_VERSION),)])
        c = core.open_store(self.home)
        self.assertEqual(c.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        c.close()

    # item 42, link a closed, checked file; state.json last; adopt a half store only on an exact match
    def test_init_records_mode(self):
        r = core.init(self.home, mode="chat")
        meta = dict(self.q("SELECT k, v FROM meta"))
        self.assertEqual((meta["init_mode"], meta["host"], r["init_mode"]), ("chat", socket.gethostname(), "chat"))
        self.assertTrue(meta["init_at"] and r["init_at"] == meta["init_at"])
        with self.assertRaises(ValueError):
            core.init(self.home, mode="helper")

    def test_init_link_after_close(self):
        core.init(self.home)
        db = paths.db(self.home)
        copy = os.path.join(self.home, "alone.db")
        with open(db, "rb") as a, open(copy, "wb") as b:      # the published file read alone, with no -wal
            b.write(a.read())
        c = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
        try:
            self.assertEqual(dict(c.execute("SELECT k, v FROM meta"))["store_id"], core.read_state(self.home)["store_id"])
        finally:
            c.close()
        self.assertEqual([f for f in os.listdir(paths.store_dir(self.home)) if ".init-" in f], [])

    def test_init_twice_at_once(self):
        barrier = os.path.join(self.home, "go")
        ps = [init_sub(self.home, barrier, wait=False) for _ in range(2)]
        time.sleep(0.3)
        open(barrier, "w").close()
        outs = [p.communicate(timeout=60) for p in ps]
        codes = sorted(p.returncode for p in ps)
        self.assertEqual(codes, [0, 4], outs)
        ok = [json.loads(o[0].strip().splitlines()[-1]) for o, p in zip(outs, ps) if p.returncode == 0][0]
        self.assertEqual(core.read_state(self.home)["store_id"], ok["r"]["store_id"])
        self.assertEqual(dict(self.q("SELECT k, v FROM meta"))["store_id"], ok["r"]["store_id"])

    def test_init_waits_on_the_state_lock(self):
        """G3, deterministic: while another holds state.json's lock, init makes nothing; it goes on once the
        lock is let go."""
        os.makedirs(paths.home(self.home), exist_ok=True)
        with core.state_lock(self.home):
            p = init_sub(self.home, wait=False)
            try:
                deadline = time.time() + 1.5
                while time.time() < deadline and p.poll() is None:
                    time.sleep(0.05)
                self.assertIsNone(p.poll(), "init finished while the lock was held")
                self.assertFalse(os.path.exists(paths.db(self.home)))
            except BaseException:
                p.kill()
                p.communicate()
                raise
        out = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0, out)
        self.assertTrue(core.read_state(self.home)["store_id"])

    def test_init_link_never_over_a_standing_file(self):
        """A file that comes to stand between the build and the link is never replaced: the link refuses."""
        from unittest import mock
        real = core._build

        def build_then_race(tmp, sid, mode):
            real(tmp, sid, mode)
            with open(paths.db(self.home), "wb") as fh:
                fh.write(b"another's")
        with mock.patch.object(core, "_build", build_then_race):
            with self.assertRaises(Refused):
                core.init(self.home)
        with open(paths.db(self.home), "rb") as fh:
            self.assertEqual(fh.read(), b"another's")
        self.assertIsNone(core.read_state(self.home))
        self.assertEqual([f for f in os.listdir(paths.store_dir(self.home)) if ".init-" in f], [])

    def half(self):
        """A store linked and not recorded: the state a crash after the link leaves."""
        p = init_sub(self.home, fault="kill_after_link")
        self.assertNotEqual(p.returncode, 0)
        self.assertTrue(os.path.exists(paths.db(self.home)))
        self.assertIsNone(core.read_state(self.home))
        return dict(self.q("SELECT k, v FROM meta"))["store_id"]

    def test_init_crash_before_slots(self):
        sid = self.half()
        for f in (paths.journal_bin(self.home), paths.calls_bin(self.home)):
            self.assertFalse(os.path.exists(f))
        r = core.init(self.home, mode="chat")
        self.assertEqual((r["store_id"], r["finished"]), (sid, True))
        self.assertEqual(core.read_state(self.home)["store_id"], sid)
        for slots in (journal.journal(self.home), journal.calls(self.home)):
            self.assertTrue(slots.ok())
        core.open_store(self.home, "ro").close()

    def test_init_half_finished_keeps_whole_slots(self):
        sid = self.half()
        journal.journal(self.home).make()
        journal.journal(self.home).claim({"id": "a0000000000aa", "state": "open", "session": "s"})
        before = open(paths.journal_bin(self.home), "rb").read()
        core.init(self.home)
        self.assertEqual(open(paths.journal_bin(self.home), "rb").read(), before)   # never made over a whole file
        self.assertEqual(core.read_state(self.home)["store_id"], sid)

    def test_init_half_with_settling_refused(self):
        self.half()
        c = sqlite3.connect(paths.db(self.home))
        try:
            c.execute("INSERT INTO settling(spec_sha, model, n, misses, passed, at) VALUES('s', 'm', 1, 0, 1, 'x')")
            c.commit()
        finally:
            c.close()
        with self.assertRaises(Refused) as cm:
            core.init(self.home, mode="chat")
        self.assertIn("settling", str(cm.exception))
        self.assertIsNone(core.read_state(self.home))

    def test_init_half_with_rows_only_in_wal_refused(self):
        """A row written through WAL by a writer that died before its checkpoint stands only in the
        -wal; the immutable read does not see it, so a -wal beside the file is refused."""
        self.half()
        db = paths.db(self.home)
        code = ("import os, sqlite3; c = sqlite3.connect(%r, isolation_level=None); "
                "c.execute('PRAGMA journal_mode=WAL'); c.execute('PRAGMA wal_autocheckpoint=0'); "
                "c.execute(\"INSERT INTO settling(spec_sha, model, n, misses, passed, at) "
                "VALUES('s', 'm', 1, 0, 1, 'x')\"); os._exit(0)" % db)
        subprocess.run([sys.executable, "-c", code], check=True, timeout=60)
        self.assertGreater(os.path.getsize(db + "-wal"), 0)
        self.assertEqual(core.init_check(self.home, env={})["state"], "unregistered")
        with self.assertRaises(Refused) as cm:
            core.init(self.home, mode="chat")
        self.assertIn("-wal", str(cm.exception))
        self.assertIsNone(core.read_state(self.home))

    def test_init_half_with_rows_refused(self):
        self.half()
        c = sqlite3.connect(paths.db(self.home))
        try:
            c.execute("INSERT INTO meta(k, v) VALUES('restored', '{}')")
            c.commit()
        finally:
            c.close()
        with self.assertRaises(Refused):
            core.init(self.home)
        self.assertIsNone(core.read_state(self.home))

    def test_init_half_with_another_owner_refused(self):
        self.half()
        c = sqlite3.connect(paths.db(self.home))
        try:
            c.execute("INSERT INTO principal(id) VALUES('someone-else')")
            c.commit()
        finally:
            c.close()
        with self.assertRaises(Refused):
            core.init(self.home, mode="chat")
        self.assertIsNone(core.read_state(self.home))

    def test_init_half_made_on_another_host_refused(self):
        self.half()
        c = sqlite3.connect(paths.db(self.home))
        try:
            c.execute("UPDATE meta SET v='other-than-this-host' WHERE k='host'")
            c.commit()
        finally:
            c.close()
        with self.assertRaises(Refused) as cm:
            core.init(self.home, mode="chat")
        self.assertIn("made on", str(cm.exception))
        self.assertIsNone(core.read_state(self.home))

    def test_init_half_finished_removes_stale_temps(self):
        self.half()
        stale = os.path.join(paths.store_dir(self.home), "principal.db.init-99999")
        open(stale, "w").close()
        core.init(self.home, mode="chat")
        self.assertFalse(os.path.exists(stale))

    def test_init_not_ok_unless_slots_whole(self):
        """_verify_made: init never says ok where a slot file is not whole."""
        from unittest import mock
        with mock.patch.object(journal.Slots, "make", lambda self: None):
            with self.assertRaises(StoreFail):
                core.init(self.home, mode="chat")

    def test_second_init_refused(self):
        core.init(self.home)
        with self.assertRaises(Refused):
            core.init(self.home)

    def test_open_missing_db_creates_nothing(self):
        with self.assertRaises(StoreFail) as cm:
            core.open_store(self.home)
        self.assertIn("no store here", str(cm.exception))
        core.init(self.home)
        os.unlink(paths.db(self.home))
        with self.assertRaises(StoreFail) as cm:
            core.open_store(self.home)
        self.assertIn("no store here", str(cm.exception))
        self.assertFalse(os.path.exists(paths.db(self.home)))

    def test_other_host_refused(self):
        core.init(self.home)
        st = core.read_state(self.home)
        core.write_state({**st, "host": "not-" + socket.gethostname()}, self.home)
        with self.assertRaises(StoreFail):
            core.open_store(self.home)

    def test_newer_schema_refuses_write_not_read(self):
        core.init(self.home)
        c = sqlite3.connect(paths.db(self.home))
        c.execute("UPDATE meta SET v=? WHERE k='schema_version'", (str(paths.SCHEMA_VERSION + 1),))
        c.commit()
        c.close()
        with self.assertRaises(StoreFail):
            core.open_store(self.home, "rw")
        core.open_store(self.home, "ro").close()

    def test_older_schema_refuses_write_not_read(self):
        core.init(self.home)
        c = sqlite3.connect(paths.db(self.home))
        c.execute("UPDATE meta SET v='1' WHERE k='schema_version'")
        c.commit()
        c.close()
        with self.assertRaises(StoreFail) as cm:
            core.open_store(self.home, "rw")
        self.assertIn("init a new home", str(cm.exception))
        core.open_store(self.home, "ro").close()


class T2Lands(Base):
    def test_write_lands(self):
        self.seeded()
        ack = core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "x"}}], PRINCIPAL)
        self.assertTrue(ack["ok"])
        self.assertEqual(self.q("SELECT kind, client_id FROM txn WHERE seq=?", ack["seq"]), [("write", ack["client_id"])])
        self.assertGreater(self.q("SELECT count(*) FROM change WHERE seq=?", ack["seq"])[0][0], 0)
        self.assertEqual(self.line(ack["client_id"])["state"], "struck")
        self.assertFalse(os.path.exists(paths.payload_file(ack["client_id"], self.home)))
        self.assertEqual(journal.lines(home=self.home), [])

    def test_change_append_only(self):
        self.seeded()
        c = sqlite3.connect(paths.db(self.home))
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("UPDATE change SET op='del'")
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("DELETE FROM change")
        c.close()

    def test_new_node_takes_raiser_side_and_edge(self):
        self.seeded()
        self.assertEqual(self.q("SELECT side FROM node WHERE id='beta'"), [("user",)])
        self.assertEqual(self.q("SELECT e.kind FROM edge e JOIN node s ON s.rid=e.src JOIN node d ON d.rid=e.dst "
                                "WHERE s.id='alpha' AND d.id='beta'"), [("term",)])


class T3StaleRetry(Base):
    def test_stale_then_retry(self):
        self.seeded()
        s0 = self.seq_of("beta")
        core.write([{"op": "set", "node": "beta", "if_seq": s0, "fields": {"body": "one"}}], PRINCIPAL)
        with self.assertRaises(Stale) as cm:
            core.write([{"op": "set", "node": "beta", "if_seq": s0, "fields": {"body": "two"}}], PRINCIPAL)
        self.assertEqual(cm.exception.code, 3)
        aid = attempt_id(str(cm.exception))
        self.assertEqual(self.line(aid)["state"], "stale")
        fresh = [{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "two"}}]
        ack = core.write(fresh, PRINCIPAL, retry=aid)
        self.assertEqual(ack["client_id"], aid)
        self.assertEqual(self.line(aid)["state"], "struck")
        again = core.write(fresh, PRINCIPAL, retry=aid)
        self.assertEqual((again["earlier"], again["same_payload"], again["seq"]), (True, True, ack["seq"]))
        n = self.q("SELECT count(*) FROM txn")[0][0]
        with self.assertRaises(Refused):
            core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "3"}}],
                       PRINCIPAL, retry=aid)
        self.assertEqual(self.line(aid)["state"], "refused")
        self.assertEqual(self.q("SELECT count(*) FROM txn")[0][0], n)

    def test_retry_unknown_id(self):
        self.seeded()
        with self.assertRaises(StoreFail):
            core.write([], PRINCIPAL, retry="a000000000000")


class T4Rules(Base):
    def refused(self, ops, actor=PRINCIPAL):
        with self.assertRaises(Refused) as cm:
            core.write(ops, actor)
        self.assertEqual(cm.exception.code, 4)
        aid = attempt_id(str(cm.exception))
        self.assertEqual(self.line(aid)["state"], "refused")
        return cm.exception

    def test_edit_without_if_seq(self):
        self.seeded()
        self.refused([{"op": "set", "node": "beta", "fields": {"body": "x"}}])
        core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "x"}}], PRINCIPAL)

    def test_id_in_use(self):
        self.seeded()
        self.refused([{"op": "node", "id": "beta", "raiser": "alpha", "fields": {"question": "b?"}}])
        core.write([{"op": "row", "table": "alias", "key": {"old": "gamma"}, "fields": {"new": "beta"}}], PRINCIPAL)
        self.refused([{"op": "node", "id": "gamma", "raiser": "alpha", "fields": {"question": "g?"}}])
        core.write([{"op": "node", "id": "delta", "raiser": "alpha", "fields": {"question": "d?"}}], PRINCIPAL)

    def test_no_raiser_no_root(self):
        self.seeded()
        self.refused([{"op": "node", "id": "loose", "fields": {"question": "l?"}}])
        core.write([{"op": "node", "id": "root2", "root": True, "side": "user",
                     "fields": {"question": "r?", "project": "another"}}], PRINCIPAL)

    def test_kind_side(self):
        self.seeded()
        rec = Actor(kind="recorder", session="s1")
        air = Actor(kind="ai-work", session="s1")
        self.refused([{"op": "node", "id": "eps", "raiser": "omega", "fields": {"question": "e?"}}], rec)
        self.refused([{"op": "node", "id": "eps", "raiser": "alpha", "fields": {"question": "e?"}}], air)
        self.refused([{"op": "node", "id": "eps", "raiser": "alpha", "fields": {"question": "e?"}}], Actor(kind=None, session="s1"))
        core.write([{"op": "node", "id": "eps", "raiser": "omega", "fields": {"question": "e?"}}], air)
        core.write([{"op": "node", "id": "zeta", "raiser": "alpha", "fields": {"question": "z?"}}], rec)
        self.assertEqual(dict(self.q("SELECT id, side FROM node WHERE id IN ('eps','zeta')")), {"eps": "ai", "zeta": "user"})

    def test_forbidden_ops(self):
        self.seeded()
        for op in ("turn", "seal", "txn", "change", "meta", "view", "session_role", "epoch"):
            self.refused([{"op": op, "id": "x"}])
            self.refused([{"op": "row", "table": op, "key": {"id": "x"}}])
        core.write([{"op": "row", "table": "line", "key": {"id": "l1"}, "fields": {"state": "open"}}], PRINCIPAL)

    def test_a_report_is_a_kind_and_numbers(self):
        """From the kinds that read the AI's side a report holds no words (CODE-C §1); a sitting's own is as it was."""
        self.seeded()
        rep = lambda text: [{"op": "owed", "kind": "report", "text": text}]          # noqa: E731
        full = json.dumps({"kind": "late", "rids": list(range(1, 21))})
        bad = ("a made-up sentence", json.dumps({"kind": "late", "rids": list(range(1, 22))}), full.ljust(401),
               json.dumps({"kind": "made-up"}))
        for kind in ("comparer", "reviewer", "ai-recorder"):
            who = Actor(kind=kind, session="s-test", agent_id="h1")
            for text in bad:
                with self.subTest(kind=kind, text=text[:30]):
                    self.assertRegex(str(self.refused(rep(text), who)), "^report-shape")
            for text in (full.ljust(400), '{"kind":"attenuation","rid":3,"n":1}', '{"kind":"case"}'):
                self.assertTrue(core.write(rep(text), who)["ok"])
        for text in bad:
            self.assertTrue(core.write(rep(text), Actor(kind="sitting", session="s-test"))["ok"])

    def test_no_op_attempt(self):
        self.seeded()
        s = self.seq_of("beta")
        self.refused([{"op": "set", "node": "beta", "if_seq": s, "fields": {"question": "b?"}}])
        core.write([{"op": "set", "node": "beta", "if_seq": s, "fields": {"question": "b2?"}}], PRINCIPAL)

    def test_row_guard(self):
        self.seeded()
        a = core.write([{"op": "row", "table": "page_doc", "key": {"name": "rule"}, "fields": {"body": "r1"}}], PRINCIPAL)
        self.refused([{"op": "row", "table": "page_doc", "key": {"name": "rule"}, "fields": {"body": "r2"}}])
        with self.assertRaises(Stale):
            core.write([{"op": "row", "table": "page_doc", "key": {"name": "rule"}, "if_seq": a["seq"] - 1,
                         "fields": {"body": "r2"}}], PRINCIPAL)
        core.write([{"op": "row", "table": "page_doc", "key": {"name": "rule"}, "if_seq": a["seq"],
                     "fields": {"body": "r2"}}], PRINCIPAL)

    def test_prediction_target_ai(self):
        self.seeded()
        core.write([{"op": "row", "table": "case", "key": {"id": "k1"}, "fields": {"situation": "s"}}], PRINCIPAL)

        def put(target):
            return lambda t: t.put("prediction", {"id": None}, {"owner": "principal", "case": "k1", "target": target})

        with self.assertRaises(Refused):
            core.attempt("prediction", PRINCIPAL, b'{"p":"ai"}', put("ai"), home=self.home)
        core.attempt("prediction", PRINCIPAL, b'{"p":"prior"}', put("prior"), home=self.home)
        self.assertEqual(self.q("SELECT target FROM prediction"), [("prior",)])

    def test_bad_state_and_dangling_edge(self):
        self.seeded()
        self.refused([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"state": "bogus"}}])
        self.refused([{"op": "edge", "src": "beta", "if_seq": self.seq_of("beta"), "kind": "term", "dst": "nowhere",
                       "fields": {"title": "a title"}}])
        core.write([{"op": "edge", "src": "beta", "if_seq": self.seq_of("beta"), "kind": "mention", "dst": "alpha",
                     "fields": {"title": "a title"}}], PRINCIPAL)

    def test_withdraw_node_keeps_row(self):
        self.seeded()
        core.write([{"op": "withdraw_node", "node": "beta", "if_seq": self.seq_of("beta"), "reason": "merged"},
                    {"op": "unedge", "src": "alpha", "if_seq": self.seq_of("alpha"), "dst": "beta", "kind": "term"}], PRINCIPAL)
        self.assertEqual(self.q("SELECT state FROM node WHERE id='beta'"), [("withdrawn",)])


class T5Faults(Base):
    OPS = [{"op": "row", "table": "line", "key": {"id": "k1"}, "fields": {"state": "open"}}]

    def test_kill_before_commit(self):
        self.seeded()
        code, out, err = run_sub(self.home, self.OPS, fault="kill_before_commit")
        self.assertEqual(code, -9)
        self.assertEqual(self.q("SELECT count(*) FROM line"), [(0,)])
        ls = journal.lines(session="s-sub", home=self.home)
        self.assertEqual([r["state"] for r in ls], ["open"])
        self.assertFalse(journal.alive(ls[0]))
        self.assertEqual(self.q("SELECT count(*) FROM txn WHERE client_id=?", ls[0]["id"]), [(0,)])

    def test_kill_after_commit(self):
        self.seeded()
        code, out, err = run_sub(self.home, self.OPS, fault="kill_after_commit")
        self.assertEqual(code, -9)
        ls = journal.lines(session="s-sub", home=self.home)
        self.assertEqual([r["state"] for r in ls], ["open"])
        self.assertEqual(self.q("SELECT count(*) FROM txn WHERE client_id=?", ls[0]["id"]), [(1,)])
        self.assertEqual(self.q("SELECT count(*) FROM line"), [(1,)])

    def test_readback_then_retry(self):
        self.seeded()
        code, out, err = run_sub(self.home, self.OPS, fault="readback")
        self.assertEqual(code, 2)
        self.assertIn("landed, not confirmed", out["err"])
        aid = attempt_id(out["err"])
        self.assertEqual(self.line(aid)["state"], "unconfirmed")
        n = self.q("SELECT count(*) FROM txn")[0][0]
        code, out, err = run_sub(self.home, None, retry=aid)
        self.assertEqual(code, 0, err)
        self.assertEqual((out["ack"]["earlier"], out["ack"]["same_payload"]), (True, True))
        self.assertEqual(self.q("SELECT count(*) FROM txn")[0][0], n)
        self.assertEqual(self.line(aid)["state"], "struck")


class T6Withdraw(Base):
    def test_withdraw_refused_while_alive(self):
        self.seeded()
        p = run_sub(self.home, [{"op": "row", "table": "line", "key": {"id": "w1"}, "fields": {}}],
                    fault="sleep_in_begin", wait=False, env={"PRINCIPAL_FAULT_SLEEP": "30"})
        try:
            for _ in range(200):
                ls = journal.lines(session="s-sub", home=self.home)
                if ls:
                    break
                time.sleep(0.05)
            aid = ls[0]["id"]
            with self.assertRaises(Refused):
                core.withdraw(aid, "given up", PRINCIPAL, home=self.home)
        finally:
            p.kill()
            p.wait()
        ack = core.withdraw(aid, "given up", PRINCIPAL, home=self.home)
        self.assertEqual(self.line(aid)["state"], "withdrawn")
        self.assertEqual(self.q("SELECT kind FROM txn WHERE seq=?", ack["seq"]), [("withdraw",)])
        self.assertEqual(journal.lines(session="s-sub", home=self.home), [])

    def test_withdraw_struck_refused(self):
        self.seeded()
        ack = core.write([{"op": "row", "table": "line", "key": {"id": "w2"}, "fields": {"state": "x"}}], PRINCIPAL)
        with self.assertRaises(Refused):
            core.withdraw(ack["client_id"], "late", PRINCIPAL, home=self.home)

    def own_line(self):
        """A line of the hook's own, its write failed under a held lock."""
        def apply(t):
            t.put("node", {"owner": core.DEFAULT_OWNER, "id": "beta"}, {"body": "the hook's"})
        c = sqlite3.connect(paths.db(self.home), isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaises(StoreFail):
                core.attempt("project", PRINCIPAL, b"made up", apply, home=self.home, own="ack made-up")
        finally:
            c.execute("ROLLBACK")
            c.close()
        line, = [r for r in journal.journal(self.home).read() if r and r.get("own")]
        self.assertEqual(line["state"], "failed")
        return line, apply

    def refused_as_own(self, fn, line):
        def stands():
            with open(paths.journal_bin(self.home), "rb") as fh:
                return fh.read(), self.q("SELECT max(seq) FROM txn"), sorted(os.listdir(paths.payload_dir(self.home)))
        was = stands()
        with self.assertRaisesRegex(Refused, "that line is the hook's own"):
            fn()
        self.assertEqual(self.line(line["id"]), line)
        self.assertEqual(stands(), was)

    def test_a_retry_of_the_hook_s_own_line_is_refused(self):
        self.seeded()
        line, apply = self.own_line()
        ops = [{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "a session's"}}]
        self.refused_as_own(lambda: core.write(ops, PRINCIPAL, retry=line["id"], home=self.home), line)
        self.refused_as_own(lambda: core.write(None, PRINCIPAL, retry=line["id"], home=self.home), line)
        core.attempt("project", PRINCIPAL, b"made up", apply, home=self.home, retry=line["id"], own=line["own"])
        self.assertEqual(self.line(line["id"])["state"], "struck")           # the hook's own retry goes
        self.assertEqual(self.q("SELECT body FROM node WHERE id='beta'"), [("the hook's",)])

    def test_a_withdrawal_of_the_hook_s_own_line_is_refused(self):
        self.seeded()
        line, _ = self.own_line()
        gone = {**line, "pid": None}                                         # its writer gone: no other bar stands
        i, _ = journal.journal(self.home).find(line["id"])
        journal.journal(self.home).set(i, pid=None)
        self.refused_as_own(lambda: core.withdraw(line["id"], "given up", PRINCIPAL, home=self.home), gone)

    def test_a_line_of_the_hook_s_own_open_or_unconfirmed_is_no_session_s(self):
        """N2: refused in every state it can stand in, not in `failed` alone; its writer gone, no other bar stands."""
        self.seeded()
        line, _ = self.own_line()
        J = journal.journal(self.home)
        i, _ = J.find(line["id"])
        ops = [{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "a session's"}}]
        for state in ("open", "unconfirmed", "failed"):
            with self.subTest(state):
                J.set(i, state=state, pid=None)
                now = {**line, "state": state, "pid": None}
                self.refused_as_own(lambda: core.write(ops, PRINCIPAL, retry=line["id"], home=self.home), now)
                self.refused_as_own(lambda: core.withdraw(line["id"], "given up", PRINCIPAL, home=self.home), now)


CONC = r"""
import json, os, sqlite3, sys
sys.path.insert(0, sys.argv[2])
from store import core
from store.roles import Actor, Stale
home, me, k = sys.argv[1], sys.argv[3], int(sys.argv[4])
os.environ["PRINCIPAL_HOME"] = home
actor = Actor(kind="principal", session=me)
def seq():
    c = sqlite3.connect("file:" + home + "/store/principal.db?mode=ro", uri=True, timeout=30)
    try:
        return c.execute("SELECT seq FROM node WHERE id='beta'").fetchone()[0]
    finally:
        c.close()
st = {"landed": 0, "stale": 0, "other": 0}
for i in range(k):
    ops = lambda: [{"op": "set", "node": "beta", "if_seq": seq(), "fields": {"body": me + "-" + str(i)}}]
    retry = None
    while True:
        try:
            core.write(ops(), actor, retry=retry); st["landed"] += 1; break
        except Stale as e:
            st["stale"] += 1; retry = [w for w in str(e).split() if w.startswith("a") and len(w) == 13][-1]
        except Exception as e:
            st["other"] += 1; sys.stderr.write(repr(e) + "\n"); break
print(json.dumps(st))
"""


class T7Concurrent(Base):
    def test_eight_writers(self):
        self.seeded()
        n, k = 8, 20
        env = {**os.environ, "PRINCIPAL_HOME": self.home, "PRINCIPAL_MIN_FREE": "0"}
        ps = [subprocess.Popen([sys.executable, "-c", CONC, self.home, HERE, f"w{i}", str(k)], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(n)]
        res = []
        for p in ps:
            o, e = p.communicate(timeout=300)
            res.append(json.loads(o.strip().splitlines()[-1]))
        tot = {x: sum(r[x] for r in res) for x in res[0]}
        self.assertEqual((tot["landed"], tot["other"]), (n * k, 0), tot)
        self.assertEqual(self.q("SELECT count(*) FROM txn WHERE session LIKE 'w%'")[0][0], n * k)
        self.assertEqual(journal.lines(home=self.home), [])
        self.assertEqual(len({r[0] for r in self.q("SELECT client_id FROM txn")}), self.q("SELECT count(*) FROM txn")[0][0])


class T8Space(Base):
    def test_min_free_refuses_line_written(self):
        self.seeded()
        code, out, err = run_sub(self.home, [{"op": "row", "table": "line", "key": {"id": "f1"}, "fields": {}}],
                                 env={"PRINCIPAL_MIN_FREE": str(1 << 62)})
        self.assertEqual(code, 2)
        self.assertIn("free space", out["err"])
        aid = attempt_id(out["err"])
        self.assertEqual(self.line(aid)["state"], "failed")
        self.assertEqual(self.q("SELECT count(*) FROM line"), [(0,)])

    def test_full_disk_tmpfs(self):
        tmpfs = os.environ.get("PRINCIPAL_TEST_TMPFS")
        if not tmpfs:
            self.skipTest("PRINCIPAL_TEST_TMPFS names no small tmpfs; full-disk case skipped (no sudo in tests)")
        home = tempfile.mkdtemp(prefix="full-", dir=tmpfs)
        try:
            core.init(home)
            core.write([{"op": "node", "id": "alpha", "root": True, "side": "user",
                         "fields": {"question": "a?"}}], IMPORT, home=home)
            subprocess.run(f"dd if=/dev/zero of={home}/fill bs=4k 2>/dev/null", shell=True)
            big = [{"op": "row", "table": "line", "key": {"id": f"b{i}"}, "fields": {"body": {"x": "y" * 3000}}}
                   for i in range(50)]
            code, out, err = run_sub(home, big, env={"PRINCIPAL_MIN_FREE": "0"})
            self.assertNotEqual(code, 0)
            ls = journal.lines(session="s-sub", home=home)
            self.assertEqual([r["state"] for r in ls], ["failed"])
            os.unlink(home + "/fill")
            code, out, err = run_sub(home, big[:1], env={"PRINCIPAL_MIN_FREE": "0"})
            self.assertEqual(code, 0, out)
            c = sqlite3.connect(paths.db(home))
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            c.close()
        finally:
            shutil.rmtree(home, ignore_errors=True)


class T9Undo(Base):
    def test_undo(self):
        self.seeded()
        a = core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "new"}}], PRINCIPAL)
        u = core.undo(a["seq"], PRINCIPAL, home=self.home)
        self.assertGreater(u["seq"], a["seq"])
        self.assertEqual(self.q("SELECT body, seq FROM node WHERE id='beta'"), [("beta", u["seq"])])
        self.assertEqual(self.q("SELECT undoes FROM txn WHERE seq=?", u["seq"]), [(a["seq"],)])

    def test_undo_refused_after_later_write(self):
        self.seeded()
        a = core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "1"}}], PRINCIPAL)
        core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "2"}}], PRINCIPAL)
        with self.assertRaises(Refused):
            core.undo(a["seq"], PRINCIPAL, home=self.home)
        self.assertEqual(self.q("SELECT body FROM node WHERE id='beta'"), [('"2"',)])     # words, kept as the import does

    def test_undo_row_insert(self):
        self.seeded()
        a = core.write([{"op": "row", "table": "line", "key": {"id": "u1"}, "fields": {"state": "open"}}], PRINCIPAL)
        core.undo(a["seq"], PRINCIPAL, home=self.home)
        self.assertEqual(self.q("SELECT count(*) FROM line"), [(0,)])


BG = r"""
import os, sys
sys.path.insert(0, sys.argv[2])
from store import core
from store.roles import Actor
os.environ["PRINCIPAL_HOME"] = sys.argv[1]
a = Actor(kind="principal", session="bg")
for i in range(int(sys.argv[3])):
    core.write([{"op": "row", "table": "line", "key": {"id": "bg%d" % i}, "fields": {"state": "open"}}], a)
"""


class T10BackupRestore(Base):
    def test_backup_restore(self):
        self.seeded()
        env = {**os.environ, "PRINCIPAL_HOME": self.home}
        p = subprocess.Popen([sys.executable, "-c", BG, self.home, HERE, "60"], env=env)
        time.sleep(0.2)
        f = core.backup(self.home)
        p.wait(timeout=120)
        self.assertEqual(stat.S_IMODE(os.stat(f).st_mode), 0o600)
        sid = core.read_state(self.home)["store_id"]
        kept = sqlite3.connect(f).execute("SELECT max(seq) FROM txn").fetchone()[0]
        # into an empty home: no state.json, no journal
        empty = tempfile.mkdtemp(prefix="restore-")
        try:
            os.rmdir(empty)
            r = core.restore(f, home=empty)
            self.assertEqual((r["store_id"], r["integrity"], r["lost_seqs"]), (sid, "ok", []))
            self.assertEqual(core.read_state(empty)["store_id"], sid)
            self.assertEqual(core.read_state(empty)["host"], socket.gethostname())
            self.assertTrue(journal.journal(empty).ok() and journal.calls(empty).ok())
            c = core.open_store(empty, "ro")
            self.assertEqual(c.execute("SELECT kind FROM txn WHERE seq=?", (r["seq"],)).fetchone()[0], "restore")
            c.close()
        finally:
            shutil.rmtree(empty, ignore_errors=True)
        # over the live home: the seqs after the backup are named lost
        total = self.q("SELECT max(seq) FROM txn")[0][0]
        r = core.restore(f, home=self.home)
        self.assertEqual(r["lost_seqs"], list(range(kept + 1, total + 1)))
        self.assertTrue(all(os.path.exists(a) for a in r["aside"]))

    def test_restore_refused_other_store(self):
        self.seeded()
        f = core.backup(self.home)
        other = tempfile.mkdtemp(prefix="other-")
        try:
            core.init(other)
            with self.assertRaises(Refused):
                core.restore(f, home=other)
        finally:
            shutil.rmtree(other, ignore_errors=True)

    def test_backup_keeps_seven(self):
        self.seeded()
        d = paths.backup_dir(self.home)
        for i in range(9):
            open(os.path.join(d, f"principal-2020-01-0{i + 1}.db"), "w").close()
        core.backup(self.home)
        self.assertEqual(len([x for x in os.listdir(d) if x.endswith(".db")]), 7)


class T11Reads(Base):
    def test_require_read_by_kind(self):
        for kind, spec in roles.KINDS.items():
            a = Actor(kind=kind, session="s")
            for side in ("user", "ai", "tradition", "both"):
                if side in spec["read"]:
                    roles.require_read(a, side)
                else:
                    with self.assertRaises(Refused, msg=f"{kind} {side}"):
                        roles.require_read(a, side)
        roles.require_read(Actor(kind="recorder", session="s"), ["user", "tradition"])
        with self.assertRaises(Refused):
            roles.require_read(Actor(kind="recorder", session="s"), "ai")
        with self.assertRaises(Refused):
            roles.require_read(Actor(kind="ai-recorder", session="s"), "user")
        with self.assertRaises(Refused):
            roles.require_read(Actor(kind="recorder", session="s"), "both")
        roles.require_read(Actor(kind="comparer", session="s"), "both")
        for side in ("user", "ai", "tradition", "both"):
            with self.assertRaises(Refused):
                roles.require_read(Actor(kind=None, session="s"), side)

    def test_resolve_actor(self):
        core.init(self.home)
        cid = journal.record_call({"session": "s9", "kind": "recorder", "agent_id": "ag1", "command": "principal x" * 50},
                                  home=self.home)
        a = roles.resolve_actor({"PRINCIPAL_CALL": cid}, stdin_tty=False, home=self.home)
        self.assertEqual((a.kind, a.session, a.agent_id, a.terminal), ("recorder", "s9", "ag1", False))
        self.assertEqual(len(journal.find_call(cid, self.home)["command"]), 160)
        nokind = journal.record_call({"session": "s9"}, home=self.home)
        self.assertIsNone(roles.resolve_actor({"PRINCIPAL_CALL": nokind}, stdin_tty=True, home=self.home).kind)
        self.assertEqual(roles.resolve_actor({}, stdin_tty=True, home=self.home).kind, "principal")
        self.assertIsNone(roles.resolve_actor({}, stdin_tty=False, home=self.home).kind)
        self.assertIsNone(roles.resolve_actor({"PRINCIPAL_CALL": "c000"}, stdin_tty=False, home=self.home).kind)


class TJournal(Base):
    def test_slots_full_and_truncation(self):
        core.init(self.home)
        j = journal.journal(self.home)
        i = j.claim({"id": "x", "state": "open", "at": "1", "cause": "z" * 2000})
        self.assertLessEqual(len(journal.encode(j.read()[i])), journal.SLOT)
        for k in range(journal.NSLOT - 1):
            j.claim({"id": f"y{k}", "state": "struck" if k == 5 else "open", "at": str(k + 2)})
        self.assertEqual(j.claim({"id": "full", "state": "open", "at": "z"}), 6)
        self.assertIsNone(j.claim({"id": "full2", "state": "open", "at": "z"}))
        c = journal.calls(self.home)
        for k in range(journal.NSLOT + 1):
            c.claim({"call": f"c{k}", "at": f"{k:06d}"})
        self.assertEqual(c.find("c0"), (None, None))

    def test_health(self):
        self.seeded()
        h = core.health(self.home)
        self.assertTrue(h["ok"], h)
        self.assertEqual(h["quick_check"], "ok")
        self.assertIsNone(h["backup_age_h"])
        core.backup(self.home)
        self.assertIsNotNone(core.health(self.home)["backup_age_h"])

    def test_epochs(self):
        core.init(self.home)
        a = Actor(kind="sitting", session="sx")
        self.assertEqual(core.open_epoch(a, "startup", self.home), 1)
        self.assertEqual(core.open_epoch(a, "clear", self.home), 2)
        self.assertEqual(self.q("SELECT n, closed IS NOT NULL FROM epoch ORDER BY n"), [(1, 1), (2, 0)])

    def test_sealed_payload_not_saved(self):
        self.seeded()
        secret = "zebra-quartz-711"
        ack = core.attempt("seal", PRINCIPAL, secret.encode(),
                           lambda t: t.put("seal", {"id": "S1"}, {"body": secret, "sha256": core._sha(secret.encode()),
                                                                  "sealed_at": core.now()}),
                           sealed=True, home=self.home)
        with open(paths.journal_bin(self.home), "rb") as fh:
            self.assertNotIn(secret.encode(), fh.read())
        self.assertEqual(os.listdir(paths.payload_dir(self.home)), [])
        self.assertNotIn(secret, json.dumps(self.q("SELECT old, new FROM change WHERE seq=?", ack["seq"])))
        self.assertEqual(self.q("SELECT body FROM seal"), [(secret,)])


if __name__ == "__main__":
    unittest.main()


REGISTRY = {"projects": {"made-up": "/x/state"}, "sittings": {"s1": {}}, "served_root": "/x", "require_mount": "/x"}


class TMends(Base):
    """The judge's mends of wave S0-1 (B1, B4, B5, F3, F5, pressure_by); made-up rows only."""

    def put_registry(self):
        with open(paths.state_json(self.home), "w") as fh:
            json.dump(REGISTRY, fh)

    def state(self):
        with open(paths.state_json(self.home)) as fh:
            return json.load(fh)

    # B1: init and restore merge into the registry's state.json, under its lock
    def test_init_restore_keep_registry_keys(self):
        self.put_registry()
        core.init(self.home)
        st = self.state()
        for k, v in REGISTRY.items():
            self.assertEqual(st[k], v)
        self.assertTrue(st["store_id"])
        self.assertIs(st["docs_frozen"], False)
        b = core.backup(self.home)
        st.update(docs_frozen="MadeUpDocument0001", freeze_id="aa11")
        with open(paths.state_json(self.home), "w") as fh:
            json.dump(st, fh)
        core.restore(b, self.home)
        st2 = self.state()
        for k, v in REGISTRY.items():
            self.assertEqual(st2[k], v)
        self.assertEqual(st2["store_id"], st["store_id"])
        self.assertEqual((st2["docs_frozen"], st2["freeze_id"]), ("MadeUpDocument0001", "aa11"))

    def test_init_refuses_unreadable_state(self):
        with open(paths.state_json(self.home), "w") as fh:
            fh.write('{"projects": {"made-up"')
        with self.assertRaises(Refused):
            core.init(self.home)
        with open(paths.state_json(self.home)) as fh:
            self.assertEqual(fh.read(), '{"projects": {"made-up"')
        self.assertFalse(os.path.exists(paths.db(self.home)))

    def test_init_waits_on_registry_lock(self):
        import fcntl
        import threading
        fd = os.open(paths.state_json(self.home) + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        box = {}
        th = threading.Thread(target=lambda: box.setdefault("r", core.init(self.home)))
        th.start()
        th.join(0.5)
        self.assertTrue(th.is_alive())
        self.assertFalse(os.path.exists(paths.state_json(self.home)))
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
        th.join(10)
        self.assertTrue(box["r"]["ok"])

    # B4: the old row's side; a NULL side is its node's
    def test_ai_kinds_refused_user_thesis(self):
        self.seeded()
        core.write([{"op": "thesis", "node": "alpha", "if_seq": self.seq_of("alpha"), "ord": 0,
                     "fields": {"title": "one", "text": "made-up user words", "state": "held", "assent": "none"}}], IMPORT)
        core.write([{"op": "thesis", "node": "alpha", "if_seq": self.seq_of("alpha"), "ord": 1,
                     "fields": {"title": "two", "text": "more made-up words", "state": "held", "assent": "none"}}], IMPORT)
        for kind in ("ai-work", "comparer", "reviewer"):
            a = Actor(kind=kind, session="s1")
            with self.assertRaises(Refused, msg=kind):
                core.write([{"op": "thesis", "node": "alpha", "if_seq": self.seq_of("alpha"), "ord": 0,
                             "fields": {"side": "ai", "text": "overwritten"}}], a)
            with self.assertRaises(Refused, msg=kind):
                core.write([{"op": "thesis", "node": "alpha", "if_seq": self.seq_of("alpha"), "ord": 1,
                             "drop": True, "fields": {"side": "ai"}}], a)
        self.assertEqual(self.q("SELECT ord, text FROM thesis ORDER BY ord"),
                         [(0, "made-up user words"), (1, "more made-up words")])
        # a new AI-side thesis on the user's node is the AI's own to write, and not a kind's that reads both sides
        new = [{"op": "thesis", "node": "alpha", "if_seq": self.seq_of("alpha"), "ord": 2,
                "fields": {"side": "ai", "title": "three", "text": "an answer", "state": "held", "assent": "none"}}]
        for kind in ("comparer", "reviewer"):
            with self.assertRaisesRegex(Refused, "may not write ai", msg=kind):
                core.write(new, Actor(kind=kind, session="s1"))
        core.write(new, Actor(kind="ai-work", session="s1"))

    # B5: a row op names the whole primary key; put and drop change one row
    def test_row_partial_key_refused(self):
        self.seeded()
        core.write([{"op": "row", "table": "line", "key": {"id": "L1"}, "fields": {"state": "open"}}], PRINCIPAL)
        for r in ("r1", "r2"):
            core.write([{"op": "row", "table": "line_round", "key": {"line": "L1", "id": r},
                         "fields": {"state": "open"}}], PRINCIPAL)
        s = self.q("SELECT max(seq) FROM line_round")[0][0]
        with self.assertRaises(Refused):
            core.write([{"op": "row", "table": "line_round", "key": {"line": "L1"}, "if_seq": s,
                         "fields": {"state": "closed"}}], PRINCIPAL)
        self.assertEqual(self.q("SELECT id, state FROM line_round ORDER BY id"), [("r1", "open"), ("r2", "open")])

    def test_put_drop_refuse_many_rows(self):
        self.seeded()
        core.write([{"op": "row", "table": "line", "key": {"id": "L1"}, "fields": {"state": "open"}}], PRINCIPAL)
        for r in ("r1", "r2"):
            core.write([{"op": "row", "table": "line_round", "key": {"line": "L1", "id": r},
                         "fields": {"state": "open"}}], PRINCIPAL)
        part = {"owner": "principal", "line": "L1"}
        with self.assertRaises(Refused):
            core.attempt("write", PRINCIPAL, b'{"p":1}', lambda t: t.put("line_round", part, {"state": "closed"}),
                         home=self.home)
        with self.assertRaises(Refused):
            core.attempt("write", PRINCIPAL, b'{"p":2}', lambda t: t.drop("line_round", part), home=self.home)
        self.assertEqual(self.q("SELECT id, state FROM line_round ORDER BY id"), [("r1", "open"), ("r2", "open")])

    # F3: a retry looks its id up before saving a payload; withdraw strikes a landed line
    def _landed_line(self):
        core.init(self.home)
        record.set_made_up(self.home, "store")
        code, out, err = run_sub(self.home, [{"op": "owed", "kind": "job", "text": "made-up"}],
                                 fault="kill_after_commit")
        self.assertNotEqual(code, 0)
        aid = [l for l in journal.lines(home=self.home) if l["state"] == "open"][-1]["id"]
        return aid

    def test_retry_other_payload_then_saved(self):
        aid = self._landed_line()
        code, out, err = run_sub(self.home, [{"op": "owed", "kind": "job", "text": "another"}], retry=aid)
        self.assertEqual(code, 4, out)
        code, out, err = run_sub(self.home, None, retry=aid)
        self.assertEqual(code, 0, out)
        self.assertTrue(out["ack"]["earlier"])
        self.assertEqual(self.line(aid)["state"], "struck")
        self.assertEqual(self.q("SELECT text FROM owed"), [("made-up",)])

    def test_withdraw_landed_strikes(self):
        aid = self._landed_line()
        code, out, err = run_sub(self.home, [{"op": "owed", "kind": "job", "text": "another"}], retry=aid)
        self.assertEqual(code, 4, out)
        n = self.q("SELECT count(*) FROM txn")[0][0]
        code, out, err = run_sub(self.home, op="withdraw", id=aid, reason="give up")
        self.assertEqual(code, 0, out)
        self.assertTrue(out["ack"]["landed"])
        self.assertEqual(self.line(aid)["state"], "struck")
        self.assertEqual(self.q("SELECT count(*) FROM txn")[0][0], n)
        self.assertEqual([l for l in journal.lines(home=self.home) if l["state"] not in ("struck", "withdrawn")], [])

    # F5 and the designs' later columns
    def test_schema_values(self):
        self.seeded()
        core.write([{"op": "row", "table": "line", "key": {"id": "L1"}, "fields": {"state": "open"}}], PRINCIPAL)
        for i, st in enumerate(("clear", "held", "refused", "approved", "leak")):
            core.write([{"op": "row", "table": "line_round", "key": {"line": "L1", "id": f"r{i}"},
                         "fields": {"state": st}}], PRINCIPAL)
        core.attempt("triage", PRINCIPAL, b'{"t":1}',
                     lambda t: t.put("turn", {"id": "t1"}, {"kind": "triage", "question_sha": "0" * 64}),
                     home=self.home)
        self.assertEqual(self.q("SELECT kind FROM turn"), [("triage",)])
        self.assertIn(("triage",), self.q("SELECT kind FROM txn"))
        self.assertIn("pressure_by", core._cols(sqlite3.connect(paths.db(self.home)), "node"))

    def test_pressure_needs_pressure_by(self):
        self.seeded()
        with self.assertRaises(Refused):
            core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"pressure": "2"}}],
                       PRINCIPAL)
        with self.assertRaises(Refused):
            core.write([{"op": "node", "id": "eta", "raiser": "alpha",
                         "fields": {"question": "h?", "pressure": "1"}}], PRINCIPAL)
        core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"),
                     "fields": {"pressure": "2", "pressure_by": "row-1"}}], PRINCIPAL)
        with self.assertRaises(Refused):                 # a lift is a change too
            core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"pressure": None}}],
                       PRINCIPAL)
        core.write([{"op": "set", "node": "beta", "if_seq": self.seq_of("beta"), "fields": {"body": "b"}}], PRINCIPAL)
        self.assertEqual(self.q("SELECT pressure, pressure_by FROM node WHERE id='beta'"), [("2", "row-1")])
