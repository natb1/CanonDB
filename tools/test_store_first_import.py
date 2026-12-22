"""Tests of `principal first-import` (item 43): the first import under the chat's yes (IMPORT-DESIGN §4, I1-I9, B4,
F1-F9). Temporary PRINCIPAL_HOME only; made-up data only; no model.

Run: cd tools && python3 -m unittest test_store_first_import"""
import copy
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "principal")
FIXTURE = os.path.join(HERE, "fixtures", "store", "store-graph.json")

from store import core, first_import, hook, journal, paths, view  # noqa: E402
from store.roles import Actor  # noqa: E402

HOST = socket.gethostname()
S = "sess-fi"
STRIP = ("PRINCIPAL_HOME", "PRINCIPAL_CALL", "PRINCIPAL_STORE_HOST", "CLAUDE_CONFIG_DIR", "PRINCIPAL_FAULT")
# the record's tables: each must be empty at the first import; with ALLOWED, every table of the schema (F1)
RECORD = frozenset({"project", "node", "thesis", "edge", "application", "item", "alias", "owed", "proposal", "line",
                    "line_round", "page_doc", "doc", "seal", "turn", "turn_text", "verdict", "case", "case_node",
                    "prediction"})


def graph_user_only():
    """The fixture's made-up graph with its AI tab left out (no edge points at it)."""
    with open(FIXTURE) as fh:
        g = json.load(fh)
    g["questions"] = [q for q in g["questions"] if q["tab"] != "tab-ai"]
    for q in g["questions"]:
        for t in q.get("theses") or []:
            for key in ("terms", "mentions", "traditions"):
                t[key] = [e for e in t.get(key) or [] if e.get("to") != "ai-one"]
    return g


class Base(unittest.TestCase):
    mode = "chat"

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-fi-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.h = os.path.join(self.tmp, "home")
        core.init(home=self.h, mode=self.mode)
        self.fi = os.path.join(self.tmp, "scratch", "first-import")
        # the project: its own .principal/notebook.json, the file the command reads the AI root from (B1, R6)
        self.proj = os.path.join(self.tmp, "proj")
        self.ai = os.path.join(self.proj, ".principal", "notebook.json")
        self.write(self.ai, {"ai_root": []})

    # -- helpers
    def write(self, path, obj):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(obj, fh)
        return path

    def graph(self, g=None):
        os.makedirs(os.path.join(self.fi, "views"), exist_ok=True)
        return self.write(os.path.join(self.fi, "graph.json"), graph_user_only() if g is None else g)

    def call(self, command="principal first-import", kind="sitting", agent_id=None, agent_type=None):
        return journal.record_call({"session": S, "kind": kind, "agent_id": agent_id, "agent_type": agent_type,
                                    "writes": True, "command": command}, home=self.h)

    def env(self, call=None, **kw):
        env = {k: v for k, v in os.environ.items() if k not in STRIP}
        env["PRINCIPAL_HOME"] = self.h
        env["CLAUDE_PROJECT_DIR"] = self.proj
        if call:
            env["PRINCIPAL_CALL"] = call
        env.update(kw)
        return env

    def run_fi(self, graph=None, call="mint", host=HOST, ai=None, work=None, extra=(), **kw):
        if call == "mint":
            call = self.call()
        args = [BIN, "first-import"]
        if host is not None:
            args += ["--confirmed-in-chat", host]
        args += ["--graph", graph or self.graph()]
        if ai is not False:
            args += ["--ai-root", ai or self.ai]
        if work:
            args += ["--work", work]
        return subprocess.run(args + list(extra), input=b"", capture_output=True, env=self.env(call, **kw),
                              timeout=60, cwd=self.proj)

    def js(self, r):
        return json.loads(r.stdout.decode().strip().splitlines()[0])

    def db(self):
        return sqlite3.connect("file:%s?mode=ro" % paths.db(self.h), uri=True)

    def count(self, sql, *a):
        c = self.db()
        try:
            return c.execute(sql, a).fetchone()[0]
        finally:
            c.close()

    def record_rows(self):
        return sum(self.count('SELECT count(*) FROM "%s"' % t) for t in RECORD)

    def imports(self):
        return self.count("SELECT count(*) FROM txn WHERE kind='import'")

    def check(self):
        r = subprocess.run([BIN, "init-check"], input=b"", capture_output=True, env=self.env(), timeout=60,
                           cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.js(r)["first_import"]

    def refused(self, r, code=4):
        self.assertEqual(r.returncode, code, (r.stdout, r.stderr))
        self.assertEqual(self.record_rows(), 0)
        self.assertEqual(self.imports(), 0)


class TFirst(Base):
    def test_happy_path_and_once_only(self):
        self.assertEqual(self.check()["state"], "offered")
        work = os.path.join(self.fi, "views")
        g = self.graph()
        r = self.run_fi(graph=g, work=work)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.js(r)
        self.assertTrue(got["ok"])
        self.assertTrue(got["compare"]["ok"])
        self.assertEqual(got["tabs_read"], 5)
        self.assertEqual(got["sides"], {"user": 4, "ai": 0, "tradition": 1})
        self.assertEqual(got["tables"]["node"], 5)
        self.assertTrue(got["removed"])
        self.assertFalse(os.path.exists(g))
        self.assertFalse(os.path.exists(work))
        s1 = first_import.s1_dir(self.h)
        self.assertEqual(oct(os.stat(s1).st_mode & 0o777), "0o700")
        self.assertFalse(os.path.exists(first_import.export_path(self.h)))           # F12: removed on ok
        self.assertFalse(os.path.exists(first_import.imported_path(self.h)))
        rep = first_import.read_report(self.h)
        self.assertEqual(rep["graph_sha256"], got["graph_sha256"])
        self.assertIn("export_sha256", rep)
        self.assertEqual((core.read_state(self.h) or {})["first_import"]["seq"], got["seq"])          # F9
        self.assertEqual(self.check()["state"], "checked-ok")
        # actor: kind import, the record's session, the call id (F4)
        self.assertEqual(self.count("SELECT session FROM txn WHERE kind='import'"), S)
        r = self.run_fi()                                                            # I3
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(self.imports(), 1)
        self.assertEqual(self.count("SELECT count(*) FROM node"), 5)

    def test_terminal_only_commands_stay(self):
        """No guard loosens: import, export, compare, import-turns, backup with no terminal are refused."""
        g = self.graph()
        for args in (["import", g], ["export", "--out", os.path.join(self.tmp, "x.json")], ["compare", g, g],
                     ["import-turns", self.tmp], ["backup"]):
            with self.subTest(args=args[0]):
                r = subprocess.run([BIN, *args], input=b"", capture_output=True, env=self.env(), timeout=60)
                self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(self.record_rows(), 0)

    def test_init_check_writes_nothing_on_a_made_store(self):
        """H8 extended to a made store."""
        def listing():
            out = []
            for d, _, fs in os.walk(self.h):
                out += [(os.path.join(d, f), os.stat(os.path.join(d, f)).st_mtime_ns) for f in fs]
            return sorted(out)
        before = listing()
        self.assertEqual(self.check()["state"], "offered")
        self.assertEqual(listing(), before)


class TSpeaker(Base):
    """I1 (F5)."""

    def test_no_call_record_refused(self):
        self.refused(self.run_fi(call=None))

    def test_helper_and_kinds_refused(self):
        for call in (self.call(agent_id="a1"), self.call(kind="comparer"), self.call(command="principal health"),
                     self.call(kind=None), self.call(kind=None, agent_type="general-purpose"),
                     self.call(kind="comparer", agent_type="principal:interviewer")):
            with self.subTest(call=journal.find_call(call, self.h)):
                self.refused(self.run_fi(call=call))
        self.refused(self.run_fi(call="cnosuchcall0"))

    def test_interviewer_main_thread_runs(self):
        r = self.run_fi(call=self.call(kind=None, agent_type="principal:interviewer"))
        self.assertEqual(r.returncode, 0, r.stderr)


class THostAndArgs(Base):
    def test_host(self):
        self.refused(self.run_fi(host="not-" + HOST))                                # I2
        r = subprocess.run([BIN, "first-import", "--graph", self.graph(), "--ai-root", self.ai, "--confirmed-in-chat"],
                           input=b"", capture_output=True, env=self.env(self.call()), timeout=60)
        self.assertEqual(r.returncode, 64, r.stderr)
        self.refused(self.run_fi(host=None), 64)
        r = self.run_fi(ai=False)                     # R6: --ai-root is optional; the command reads the project's file
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_flag_not_abbreviated(self):
        r = subprocess.run([BIN, "first-import", "--conf", HOST, "--graph", self.graph(), "--ai-root", self.ai],
                           input=b"", capture_output=True, env=self.env(self.call()), timeout=60)
        self.assertEqual(r.returncode, 64, r.stderr)


class TEmpty(Base):
    """I4 (F1)."""

    def put(self, sql, *a):
        c = sqlite3.connect(paths.db(self.h))
        try:
            c.execute(sql, a)
            c.commit()
        finally:
            c.close()

    def test_rows_in_record_tables_refused(self):
        for tbl, sql in (("alias", "INSERT INTO alias(owner, old, new) VALUES('u', 'x', 'y')"),
                         ("doc", "INSERT INTO doc(owner, kind, id) VALUES('u', 'k', 'i')")):
            with self.subTest(tbl=tbl):
                self.put(sql)
                r = self.run_fi()
                self.assertEqual(r.returncode, 4, r.stderr)
                self.assertEqual(self.imports(), 0)
                self.assertIn(tbl, json.dumps(first_import.state(self.h)))
                self.put('DELETE FROM "%s"' % tbl)

    def test_an_import_txn_refused(self):
        """I3 alone: an import txn stands (its rows undone), the tables empty, no state key."""
        self.put("INSERT INTO txn(at, actor, session, kind, client_id, payload_sha) "
                 "VALUES('t', 'import', 'terminal', 'import', 'aold', 'x')")
        r = self.run_fi()
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(self.record_rows(), 0)
        self.assertEqual(self.imports(), 1)

    def test_every_table_is_listed(self):
        c = self.db()
        try:
            tables = {t for t, in c.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                             "AND name NOT LIKE 'sqlite_%'")}
        finally:
            c.close()
        self.assertEqual(tables - first_import.ALLOWED - RECORD, set())
        self.assertEqual(first_import.ALLOWED & RECORD, set())
        self.assertEqual(RECORD - tables, set())

    def test_seal_row_refused(self):
        c = sqlite3.connect(paths.db(self.h))
        try:
            cols = [r[1] for r in c.execute("PRAGMA table_info(seal)") if r[3]]
        finally:
            c.close()
        self.assertEqual(first_import.state(self.h)["state"], "offered")
        c = sqlite3.connect(paths.db(self.h))
        try:
            c.execute("PRAGMA foreign_keys=OFF")
            c.execute('INSERT INTO seal(%s) VALUES(%s)' % (", ".join(cols), ", ".join("'x'" for _ in cols)))
            c.commit()
        finally:
            c.close()
        r = self.run_fi()
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(self.imports(), 0)


class TTerminalMade(Base):
    mode = "terminal"

    def test_terminal_made_refused(self):
        self.refused(self.run_fi())
        self.assertEqual(self.check()["state"], "not-covered")


class TGraph(Base):
    """I7 (B1), I8 (B2.2), I9 (B3)."""

    def test_not_whole_refused(self):
        for key, val in (("unread", [{"name": "x", "tab": "tab-x"}]), ("scope", ["alpha"])):
            with self.subTest(key=key):
                g = graph_user_only()
                g[key] = val
                self.refused(self.run_fi(graph=self.graph(g)))

    def test_path_refused(self):
        other = self.write(os.path.join(self.tmp, "scratch", "graph.json"), graph_user_only())
        self.refused(self.run_fi(graph=other))
        self.assertTrue(os.path.exists(other))
        self.refused(self.run_fi(work=os.path.join(self.tmp, "scratch", "tabs")))

    def test_ai_side_refused(self):
        with open(FIXTURE) as fh:
            whole = json.load(fh)
        for ai in ({"ai_root": ["ai-one"]},                                          # a bare node id
                   {"ai_root": [{"node": "n-ai", "tab": "tab-ai"}]},                  # the AI's tab: no fetch yet
                   {"ai_root": [{"node": "n-ai", "tab": "tab-elsewhere"}]}):         # a tab G does not list
            with self.subTest(ai=ai):
                r = self.run_fi(graph=self.graph(whole), ai=self.write(self.ai, ai))
                self.refused(r)
        self.assertIn("ai-side", r.stderr.decode())


class TAllOrNothing(Base):
    """I5 (B5), F7."""

    def test_fault_after_first_node(self):
        r = self.run_fi(PRINCIPAL_FAULT="import_after_first_node")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.record_rows(), 0)
        self.assertEqual(self.imports(), 0)
        self.assertEqual(self.check()["state"], "offered")
        failed = [x for x in journal.lines(home=self.h) if x.get("kind") == "import"]
        self.assertEqual([x["state"] for x in failed], ["failed"])
        r = self.run_fi()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.imports(), 1)
        left = [x for x in journal.lines(home=self.h) if x.get("kind") == "import"]
        self.assertEqual(left, [])                                                   # F7: withdrawn

    def test_killed_before_commit_line_withdrawn(self):
        """F7 for a run killed before its commit: its line stays `open` with a dead writer and a payload file holding
        the whole graph; the rerun withdraws it and the payload file goes."""
        r = self.run_fi(PRINCIPAL_FAULT="kill_before_commit")
        self.assertEqual(r.returncode, -9)
        self.assertEqual(self.imports(), 0)
        self.assertEqual(self.check()["state"], "offered")
        dead = [x for x in journal.lines(home=self.h) if x.get("kind") == "import"]
        self.assertEqual([x["state"] for x in dead], ["open"])
        pf = paths.payload_file(dead[0]["id"], self.h)
        self.assertTrue(os.path.exists(pf))
        r = self.run_fi()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([x for x in journal.lines(home=self.h) if x.get("kind") == "import"], [])
        self.assertFalse(os.path.exists(pf))


class TAfterCommit(Base):
    """B4: faults after the commit are never said as an empty store; the check can be finished from the chat."""

    def test_readback_confirmed_late(self):
        r = self.run_fi(PRINCIPAL_FAULT="readback")
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.js(r)
        self.assertTrue(got["confirmed_late"])
        self.assertTrue(got["compare"]["ok"])
        self.assertEqual(self.check()["state"], "checked-ok")

    def test_kill_after_commit_then_resume(self):
        g = self.graph()
        r = self.run_fi(graph=g, PRINCIPAL_FAULT="kill_after_commit")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.imports(), 1)
        st = self.check()
        self.assertEqual(st["state"], "committed-unchecked")
        r = self.run_fi(graph=g)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.js(r)
        self.assertTrue(got["resumed"])
        self.assertTrue(got["compare"]["ok"])
        self.assertEqual(self.imports(), 1)
        self.assertEqual(self.check()["state"], "checked-ok")
        self.assertFalse(os.path.exists(g))

    def test_resume_records_state(self):
        """F9 on the resume: a run killed after its commit and before state.json was written records the key on
        the rerun, so a restore to a pre-import backup does not re-arm a second first import."""
        b = core.backup(self.h)
        self.assertNotEqual(self.run_fi(PRINCIPAL_FAULT="kill_after_commit").returncode, 0)
        self.assertFalse((core.read_state(self.h) or {}).get(first_import.STATE_KEY))
        r = self.run_fi()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.js(r)["resumed"])
        self.assertEqual(core.read_state(self.h)[first_import.STATE_KEY]["seq"], self.js(r)["seq"])
        core.restore(b, self.h)
        self.assertEqual(self.run_fi().returncode, 4)
        self.assertEqual(self.imports(), 0)

    def test_export_not_writable(self):
        os.makedirs(first_import.export_path(self.h))                                # a directory where the file goes
        r = self.run_fi()
        self.assertNotIn(r.returncode, (0, 4))
        self.assertEqual(self.imports(), 1)
        self.assertEqual(self.check()["state"], "committed-unchecked")


class TWords(Base):
    """F2, F3: the graph's ids and keys reach neither stdout, stderr nor the journal line; they reach the report."""
    MARK = "zzmarkerqq"

    def test_duplicate_id_marker(self):
        g = graph_user_only()
        dup = copy.deepcopy(g["questions"][1])
        dup["id"] = g["questions"][2]["id"] = self.MARK
        g["questions"].append(dup)
        r = self.run_fi(graph=self.graph(g))
        self.assertEqual(r.returncode, 4)
        said = (r.stdout + r.stderr).decode()
        self.assertNotIn(self.MARK, said)
        self.assertIn("duplicate-ids: 1", said)
        lines = [x for x in journal.lines(home=self.h) if x.get("kind") == "import"]
        self.assertEqual([x["cause"] for x in lines], ["duplicate-ids"])
        self.assertNotIn(self.MARK, json.dumps(lines))
        with open(first_import.report_path(self.h)) as fh:
            self.assertIn(self.MARK, fh.read())

    def test_compare_fields_and_standings_filtered(self):
        got = first_import.safe_compare({"ok": False, "differing": 3, "fields": {
            self.MARK + ".x": 1, "theses.terms.title": 1, "pressure." + self.MARK: 1, "questions (ids)": 0}})
        self.assertNotIn(self.MARK, json.dumps(got))
        self.assertEqual(got["fields"]["other"], 2)
        self.assertEqual(got["fields"]["theses.terms.title"], 1)
        g = graph_user_only()
        g["questions"][1]["theses"][0].setdefault("applications", []).append({"name": "n", "standing": self.MARK})
        r = self.run_fi(graph=self.graph(g))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(self.MARK, r.stdout.decode())
        self.assertGreaterEqual(self.js(r)["applications_by_standing"]["other"], 1)


class TRestore(Base):
    """F9: a restore to a backup taken before the import does not re-arm the first import."""

    def test_restore_pre_import_backup(self):
        b = core.backup(self.h)
        self.assertEqual(self.run_fi().returncode, 0)
        core.restore(b, self.h)
        self.assertEqual(self.imports(), 0)
        r = self.run_fi()
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(self.imports(), 0)
        self.assertEqual(self.check()["state"], "not-covered")


class THook(Base):
    """F4: the store hook knows first-import as a write."""

    def setUp(self):
        super().setUp()
        self.henv = dict(os.environ, PRINCIPAL_HOME=self.h, CLAUDE_PROJECT_DIR=self.proj)
        self.henv.pop("PRINCIPAL_CALL", None)
        me = Actor(kind=None, session=S)
        core.open_epoch(me, "startup", home=self.h)
        view.role_act(me, "sitting", home=self.h)

    def ev(self, event, **payload):
        payload.setdefault("session_id", S)
        code, text = hook.main(event, json.dumps(payload), self.henv)
        self.assertEqual(code, 0)
        return json.loads(text) if text else {}

    def test_alone_and_a_write(self):
        self.assertIn("first-import", hook.STORE_WRITES)
        why = hook.write_shape("principal health; principal first-import --graph g --ai-root r")
        self.assertIn("not the first command", why)

    def test_refused_attempt_owed_once_with_call(self):
        g = graph_user_only()
        g["questions"].append(copy.deepcopy(g["questions"][1]))                       # a duplicate id: refused
        cmd = "%s first-import --confirmed-in-chat %s --graph %s --ai-root %s" % (BIN, HOST, self.graph(g), self.ai)
        pre = self.ev("pre", tool_name="Bash", tool_input={"command": cmd}, tool_use_id="tu1", cwd=self.tmp)
        new = pre["hookSpecificOutput"]["updatedInput"]["command"]
        self.assertTrue(new.startswith("PRINCIPAL_CALL="))
        cid = new.split("=", 1)[1].split()[0]
        rec = journal.find_call(cid, self.h)
        self.assertTrue(rec["writes"])
        env = dict(self.henv)
        p = subprocess.run(["/bin/sh", "-c", new], capture_output=True, env=env, timeout=60, cwd=self.tmp)
        self.assertEqual(p.returncode, 4, p.stderr)
        self.ev("failure", tool_name="Bash", tool_input={"command": new}, tool_use_id="tu1", cwd=self.tmp)
        st = self.ev("stop", stop_hook_active=False)
        self.assertEqual(st["reason"].count("STORE OWED"), 1)
        self.assertIn(cid, st["reason"])


class TMends(Base):
    """The judge's mends of build6: B1 (a), R1, R2, R3, R4, R5, R6."""

    MARK = "ZZMARKZZ"

    def nb(self, ai_root):
        return self.write(self.ai, {"ai_root": ai_root})

    def state(self):
        return first_import.state(self.h, env={"CLAUDE_PROJECT_DIR": self.proj}, cwd=self.proj)

    def gone(self, g, work):
        self.assertFalse(os.path.exists(g))
        self.assertFalse(os.path.exists(work))

    # B1 (a)
    def test_b1_state_reads_the_ai_side(self):
        self.nb([{"node": "n-ai", "tab": "tab-ai"}])
        st = self.state()
        self.assertEqual(st["state"], "not-covered")
        self.assertTrue(st["why"].startswith("ai-side:"), st)
        self.assertEqual(st["ai_side"], 1)
        self.assertEqual(self.check()["state"], "not-covered")                       # through init-check too
        self.nb([])
        self.assertEqual(self.state()["state"], "offered")
        with open(self.ai, "w") as fh:
            fh.write("{not json")
        st = self.state()
        self.assertEqual(st["state"], "not-covered")
        self.assertTrue(st["why"].startswith("ai-side:"), st)

    def test_b1_init_check_carries_ai_side_without_a_store(self):
        shutil.rmtree(self.h)
        self.nb([{"node": "n-ai", "tab": "tab-ai"}, {"node": "n-ai2", "tab": "tab-ai2"}])
        r = subprocess.run([BIN, "init-check"], input=b"", capture_output=True, env=self.env(), timeout=60,
                           cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.js(r)["ai_side"], 2)

    # R1
    def test_r1_a_held_lock_refuses_and_touches_nothing(self):
        import fcntl
        d = first_import.s1_dir(self.h)
        os.makedirs(d, exist_ok=True)
        for p, b in ((first_import.report_path(self.h), b'{"x": 1}\n'), (first_import.imported_path(self.h), b"{}")):
            with open(p, "wb") as fh:
                fh.write(b)
        before = [open(p, "rb").read() for p in (first_import.report_path(self.h), first_import.imported_path(self.h))]
        fd = os.open(os.path.join(d, "lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            g = self.graph()
            r = self.run_fi(graph=g)
            self.refused(r)
            self.assertIn("another first-import is running", r.stderr.decode())
            self.assertTrue(os.path.exists(g))                                       # not its to remove
        finally:
            os.close(fd)
        after = [open(p, "rb").read() for p in (first_import.report_path(self.h), first_import.imported_path(self.h))]
        self.assertEqual(before, after)

    # R2
    def test_r2_work_the_graphs_own_directory_goes(self):
        g = self.graph()
        tabs = self.write(os.path.join(self.fi, "tabs", "t.md"), {"text": 1})
        r = self.run_fi(graph=g, work=self.fi)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(self.fi))
        self.assertFalse(os.path.exists(tabs))

    # R3
    def test_r3_refusals_after_i1_and_i8_remove_the_copy(self):
        whole = graph_user_only()
        bad = dict(whole, unread=[{"name": "x", "tab": "tab-x"}])
        for name, prep, g in (("I7", lambda: None, bad), ("I9", lambda: self.nb([{"node": "n", "tab": "t"}]), None)):
            with self.subTest(name=name):
                prep()
                gp = self.graph(g)
                self.refused(self.run_fi(graph=gp, work=self.fi))
                self.gone(gp, self.fi)
                self.nb([])
        self.assertEqual(self.run_fi(work=self.fi).returncode, 0)                    # the first import
        gp = self.graph()
        r = self.run_fi(graph=gp, work=self.fi)                                      # I3: not the first
        self.assertEqual(r.returncode, 4)
        self.gone(gp, self.fi)
        gp = self.graph()
        r = self.run_fi(graph=gp, work=self.fi, call=None)                           # I1: removes nothing
        self.assertEqual(r.returncode, 4)
        self.assertTrue(os.path.exists(gp))
        self.assertTrue(os.path.isdir(self.fi))

    # R4
    def test_r4_no_removal_through_a_symlink(self):
        victim = os.path.join(self.tmp, "victim")
        os.makedirs(os.path.join(victim, "keep"))
        with open(os.path.join(victim, "keep", "f"), "w") as fh:
            fh.write("x")
        g = self.graph()
        os.symlink(victim, os.path.join(self.fi, "link"))
        self.refused(self.run_fi(graph=g, work=os.path.join(self.fi, "link", "keep")))
        self.assertTrue(os.path.exists(os.path.join(victim, "keep", "f")))
        self.refused(self.run_fi(graph=g, work=os.path.join(self.fi, "link")))
        self.assertTrue(os.path.exists(os.path.join(victim, "keep", "f")))
        real = self.write(os.path.join(self.tmp, "elsewhere", "first-import", "graph.json"), graph_user_only())
        os.remove(g)
        os.symlink(real, g)
        self.refused(self.run_fi(graph=g))
        self.assertTrue(os.path.exists(real))

    # R5
    def test_r5_malformed_graphs_exit_4_without_a_traceback(self):
        M = self.MARK
        shapes = []
        g = graph_user_only(); g["questions"].append(M); shapes.append(("not an object", json.dumps(g)))
        g = graph_user_only(); g["questions"][0]["id"] = {M: M}; shapes.append(("id not a string", json.dumps(g)))
        g = graph_user_only(); g["questions"][0]["theses"] = M; shapes.append(("theses a string", json.dumps(g)))
        shapes.append(("deep nest", '{"questions": [' + "[" * 200000 + '"%s"' % M + "]" * 200000 + "]}"))
        for name, text in shapes:
            with self.subTest(shape=name):
                os.makedirs(self.fi, exist_ok=True)
                gp = os.path.join(self.fi, "graph.json")
                with open(gp, "w") as fh:
                    fh.write(text)
                r = self.run_fi(graph=gp)
                self.refused(r)
                out = r.stdout.decode() + r.stderr.decode()
                self.assertNotIn("Traceback", out)
                self.assertNotIn(M, out)
                self.assertNotIn(M, json.dumps(journal.lines(home=self.h)))
                self.assertEqual(self.check()["state"], "offered")

    # R6
    def test_r6_ai_root_is_the_projects_own_file(self):
        with open(FIXTURE) as fh:
            whole = json.load(fh)
        self.nb([{"node": "ai-one", "tab": "tab-ai"}])
        empty = self.write(os.path.join(self.tmp, "nb.json"), {"ai_root": []})
        r = self.run_fi(graph=self.graph(whole), ai=empty)                           # the judge's case
        self.refused(r)
        self.assertIn("ai-side", r.stderr.decode())
        self.refused(self.run_fi(graph=self.graph(whole), ai=False))                 # no --ai-root: the file itself
        self.nb([])
        self.refused(self.run_fi(ai=empty))                                          # another file, even an empty one


if __name__ == "__main__":
    unittest.main()
