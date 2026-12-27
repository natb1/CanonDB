"""Tests of bin/principal (B1b): reads, role, view and the CLI's exit codes. Made-up nodes; temporary PRINCIPAL_HOME.

Run: cd tools && python3 -m unittest test_store_cli"""
import hashlib
import importlib.util
import json
import os
import pty
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")

from hypo import record  # noqa: E402  (loaded before any test names a home)
from store import core, journal  # noqa: E402
from store.roles import Actor  # noqa: E402

ME = Actor(kind="principal", session="terminal", call=None, agent_id=None, terminal=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-cli-")
        self.h = os.path.join(self.tmp, "home")
        self._old = os.environ.get("PRINCIPAL_HOME")
        os.environ["PRINCIPAL_HOME"] = self.h
        r = self.cli("init")
        self.assertEqual(r.returncode, 0, r.stderr)
        record.set_made_up(self.h, "store")               # at `files` the reads and writes here are refused
        self.seed()

    def tearDown(self):
        if self._old is None:
            os.environ.pop("PRINCIPAL_HOME", None)
        else:
            os.environ["PRINCIPAL_HOME"] = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers
    def cli(self, *args, stdin=b"", call=None, tty=False):
        env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
        env["PRINCIPAL_HOME"] = self.h
        if call:
            env["PRINCIPAL_CALL"] = call
        if tty:
            master, slave = pty.openpty()
            try:
                return subprocess.run([BIN, *args], stdin=slave, capture_output=True, env=env, timeout=60)
            finally:
                os.close(master)
                os.close(slave)
        return subprocess.run([BIN, *args], input=stdin, capture_output=True, env=env, timeout=60)

    def js(self, r):
        return json.loads(r.stdout.decode().strip().splitlines()[-1])

    def call(self, kind, session="s1", agent_id=None):
        return journal.record_call({"session": session, "kind": kind, "agent_id": agent_id, "tool_use_id": "t",
                                    "agent_type": None, "command": "principal"}, home=self.h)

    def w(self, *ops, actor=ME):
        return core.write(list(ops), actor, home=self.h)["seq"]

    def seed(self):
        """alpha (user root, p1) raises beta; trad a tradition root; gamma (ai root) raises delta."""
        s = self.w({"op": "node", "id": "alpha", "root": True, "side": "user",
                    "fields": {"project": "p1", "question": "what does alpha hold"}})
        self.w({"op": "thesis", "node": "alpha", "if_seq": s, "ord": 0,
                "fields": {"title": "alpha holds firmly", "text": "plain words of alpha", "voice": "user", "state": "held",
                           "assent": "none"}})
        self.w({"op": "node", "id": "beta", "raiser": "alpha", "fields": {"project": "p1", "question": "is beta near"}})
        self.w({"op": "node", "id": "trad", "root": True, "side": "tradition",
                "fields": {"project": "p1", "party": "a made-up party", "question": "an old reading"}})
        s = self.w({"op": "node", "id": "gamma", "root": True, "side": "ai",
                    "fields": {"project": "p2", "question": "zeta machine question"}})
        self.w({"op": "thesis", "node": "gamma", "if_seq": s, "ord": 0,
                "fields": {"title": "zeta machine answer", "text": "", "voice": "draft", "state": "held", "assent": "none"}})
        self.w({"op": "node", "id": "delta", "raiser": "gamma", "fields": {"project": "p2", "question": "zeta two"}})
        # two roots of one project, which no write leaves: as an older store may hold them
        core.attempt("write", ME, b"{}", lambda t: [t.put("node", {"owner": core.DEFAULT_OWNER, "id": n}, {"project": "p1"})
                                                    for n in ("gamma", "delta")], home=self.h)

    def node_seq(self, nid):
        c = sqlite3.connect("file:%s?mode=ro" % os.path.join(self.h, "store", "principal.db"), uri=True)
        try:
            return c.execute("SELECT seq FROM node WHERE id=?", (nid,)).fetchone()[0]
        finally:
            c.close()


class T1Store(Base):
    def test_init_health(self):
        r = self.cli("health")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.js(r)["ok"])

    def test_no_store_here(self):
        """A state file lost beside a store that carries the flag is said to be that; no store at all, no store."""
        for said in ("STORE-FAIL RECORD-FAULT state-lost", "STORE-FAIL no store here"):
            self.no_store(said)
            db = os.path.join(self.h, "store", "principal.db")
            if os.path.exists(db):
                os.rename(db, db + ".aside")

    def no_store(self, said):
        if os.path.exists(os.path.join(self.h, "state.json")):
            os.remove(os.path.join(self.h, "state.json"))
        c = self.call("sitting")
        for args in (["health"], ["failed"], ["role", "sitting"], ["show", "alpha"], ["find", "alpha"],
                     ["near", "alpha"], ["names", "p1"], ["lines"], ["owed"], ["write"], ["withdraw", "a1", "x"],
                     ["undo", "1"], ["view", "user", "all", "--out", os.path.join(self.tmp, "v")],
                     ["export", "--out", os.path.join(self.tmp, "e")], ["backup"]):
            r = self.cli(*args, stdin=b'{"ops":[]}', call=c)
            self.assertEqual(r.returncode, 2, (args, r.stderr))
            self.assertTrue(r.stderr.decode().startswith(said), (args, r.stderr))


class T2Write(Base):
    def test_write_stdin_and_file(self):
        c = self.call("recorder", agent_id="a1")
        ops = {"ops": [{"op": "node", "id": "eps", "raiser": "alpha", "fields": {"question": "eps", "project": "p1"}}]}
        r = self.cli("write", stdin=json.dumps(ops).encode(), call=c)
        self.assertEqual(r.returncode, 0, r.stderr)
        ack = self.js(r)
        self.assertTrue(ack["ok"])
        self.assertIn("seq", ack)
        f = os.path.join(self.tmp, "ops.json")
        with open(f, "w") as fh:
            json.dump({"ops": [{"op": "node", "id": "zed", "raiser": "alpha",
                                "fields": {"question": "zed", "project": "p1"}}]}, fh)
        r = self.cli("write", "--from", f, call=c)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_dash_is_standard_input(self):
        """A helper with no Write tool hands its payload so."""
        c = self.call("recorder", agent_id="a1")
        ops = {"ops": [{"op": "node", "id": "eps", "raiser": "alpha", "fields": {"question": "eps", "project": "p1"}}]}
        r = self.cli("write", "--from", "-", stdin=json.dumps(ops).encode(), call=c)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.cli("write", "--from", "-", stdin=b"no", call=c).returncode, 64)

    def test_stale_refused_usage(self):
        c = self.call("sitting")
        stale = {"ops": [{"op": "set", "node": "alpha", "if_seq": 0, "fields": {"question": "x"}}]}
        r = self.cli("write", stdin=json.dumps(stale).encode(), call=c)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertTrue(r.stderr.startswith(b"STALE"))
        bad = {"ops": [{"op": "node", "id": "orphan"}]}
        r = self.cli("write", stdin=json.dumps(bad).encode(), call=c)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertTrue(r.stderr.startswith(b"REFUSED"))
        r = self.cli("write", "--bogus", call=c)
        self.assertEqual(r.returncode, 64, r.stderr)
        r = self.cli("write", stdin=b"not json", call=c)
        self.assertEqual(r.returncode, 64, r.stderr)

    def test_tail_hides_exit(self):
        """Behind `| tail -1` the shell sees 0 whatever the store said: the hooks see the fault (B3a)."""
        c = self.call("sitting")
        env = dict(os.environ, PRINCIPAL_HOME=self.h, PRINCIPAL_CALL=c)
        for payload, code in ((b'{"ops":[{"op":"set","node":"alpha","if_seq":0,"fields":{}}]}', 3),
                              (b'{"ops":[{"op":"node","id":"orphan"}]}', 4)):
            direct = subprocess.run([BIN, "write"], input=payload, capture_output=True, env=env)
            self.assertEqual(direct.returncode, code)
            piped = subprocess.run(["sh", "-c", '"$0" write | tail -1', BIN], input=payload, capture_output=True,
                                   env=env)
            self.assertEqual(piped.returncode, 0)


class T3Kinds(Base):
    def test_sitting_show(self):
        c = self.call("sitting")
        r = self.cli("show", "alpha", call=c)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = self.js(r)
        self.assertEqual(d["theses"][0]["voice"], "user")
        self.assertEqual([e["dst"] for e in d["edges"]], ["beta"])
        r = self.cli("show", "gamma", call=c)
        self.assertEqual(r.returncode, 4, r.stderr)

    def test_find_near_names_within_sides(self):
        c = self.call("sitting")
        d = self.js(self.cli("find", "zeta", call=c))
        self.assertEqual(d["nodes"], [])
        d = self.js(self.cli("find", "alpha", "firmly", call=c))
        self.assertEqual([n["id"] for n in d["nodes"]], ["alpha"])
        d = self.js(self.cli("near", "beta", call=c))
        self.assertEqual([e["id"] for e in d["in"]], ["alpha"])
        d = self.js(self.cli("names", "p1", call=c))
        self.assertEqual(sorted(n["id"] for n in d["nodes"]), ["alpha", "beta", "trad"])
        a = self.call("ai-work")
        d = self.js(self.cli("find", "zeta", call=a))
        self.assertEqual(sorted(n["id"] for n in d["nodes"]), ["delta", "gamma"])

    def test_recorder_view_both(self):
        out = os.path.join(self.tmp, "v")
        r = self.cli("view", "both", "all", "--out", out, call=self.call("recorder"))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertFalse(os.path.exists(out))
        r = self.cli("view", "both", "all", "--out", out, call=self.call("comparer"))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_kindless(self):
        out = os.path.join(self.tmp, "v")
        for c in (None, self.call(None)):
            for args in (["show", "alpha"], ["find", "alpha"], ["view", "user", "all", "--out", out],
                         ["names", "p1"], ["lines"], ["owed"], ["near", "alpha"]):
                r = self.cli(*args, call=c)
                self.assertEqual(r.returncode, 4, (c, args, r.stderr))
        r = self.cli("show", "alpha", tty=True)          # no record, a terminal: the principal
        self.assertEqual(r.returncode, 0, r.stderr)

    def _epoch(self, session):
        return core.open_epoch(Actor(kind=None, session=session), "startup", home=self.h)

    def test_role_helper_unknown_second(self):
        self._epoch("s1")
        r = self.cli("role", "sitting", call=self.call(None, agent_id="agent-1"))
        self.assertEqual(r.returncode, 4, r.stderr)
        r = self.cli("role", "bogus", call=self.call(None))
        self.assertEqual(r.returncode, 4, r.stderr)
        r = self.cli("role", "recorder", call=self.call(None))
        self.assertEqual(r.returncode, 4, r.stderr)
        r = self.cli("role", "sitting", call=self.call(None))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.cli("role", "dictate", call=self.call(None))
        self.assertEqual(r.returncode, 4, r.stderr)
        self._epoch("s1")                                 # a /clear: a new epoch takes a new role
        r = self.cli("role", "dictate", call=self.call(None))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_role_opens_a_missing_epoch(self):
        def epochs():
            c = core.open_store(self.h, "ro")
            try:
                return c.execute("SELECT count(*) FROM epoch WHERE session='s9'").fetchone()[0]
            finally:
                c.close()
        self.assertEqual(epochs(), 0)
        for code in (0, 4):                               # the second finds the one the first opened, its role taken
            r = self.cli("role", "sitting", call=self.call(None, session="s9"))
            self.assertEqual(r.returncode, code, r.stderr)
            self.assertEqual(epochs(), 1)

    def test_answerer_view_ai(self):
        out = os.path.join(self.tmp, "ai.txt")
        r = self.cli("view", "ai", "all", "--out", out, call=self.call("answerer"))
        self.assertEqual(r.returncode, 0, r.stderr)
        text = open(out).read()
        self.assertIn("rid ", text)
        for word in ("alpha", "beta", "trad", "old reading", "zeta"):
            self.assertNotIn(word, text)
        r = self.cli("view", "user", "all", "--out", out, call=self.call("answerer"))
        self.assertEqual(r.returncode, 4, r.stderr)

    def test_sitting_view_user(self):
        out = os.path.join(self.tmp, "u.txt")
        r = self.cli("view", "user", "p1", "--out", out, call=self.call("sitting"))
        self.assertEqual(r.returncode, 0, r.stderr)
        text = open(out).read()
        self.assertIn("[alpha] alpha holds firmly", text)
        self.assertIn("voice user", text)
        self.assertIn("traditions: trad", text)
        self.assertNotIn("zeta", text)
        self.assertNotIn("gamma", text)
        r = self.cli("view", "ai", "p1", "--out", out, call=self.call("sitting"))
        self.assertEqual(r.returncode, 4, r.stderr)


class T4View(Base):
    def test_role_stores_view_prints_hashes(self):
        core.open_epoch(Actor(kind=None, session="s1"), "startup", home=self.h)
        r = self.cli("role", "sitting", call=self.call(None))
        self.assertEqual(r.returncode, 0, r.stderr)
        d = self.js(r)
        self.assertEqual((d["session"], d["epoch"], d["kind"]), ("s1", 1, "sitting"))
        self.assertNotIn(b"alpha", r.stdout)
        self.assertTrue(d["parts"])
        c = sqlite3.connect("file:%s?mode=ro" % os.path.join(self.h, "store", "principal.db"), uri=True)
        try:
            rows = c.execute("SELECT part, text, sha256, seq FROM view WHERE session='s1' AND epoch=1").fetchall()
            role = c.execute("SELECT kind, opened_seq FROM session_role WHERE session='s1' AND epoch=1").fetchone()
        finally:
            c.close()
        self.assertEqual(role, ("sitting", d["view_seq"]))
        self.assertEqual(sorted(p["part"] for p in d["parts"]), sorted(x[0] for x in rows))
        for part, text, sha, seq in rows:
            self.assertEqual(sha, hashlib.sha256(text.encode()).hexdigest())
            self.assertEqual(seq, d["view_seq"])
            self.assertLess(len(text), 10000)
        self.assertTrue(any("alpha holds firmly" in x[1] for x in rows))
        from store import view
        c = core.open_store(self.h, "ro")
        try:
            self.assertEqual(len(view.stored_view(c, "s1", 1)), len(rows))
            self.assertEqual(view.stored_view(c, "s1", 2), [])
        finally:
            c.close()

    def test_view_out_hash(self):
        out = os.path.join(self.tmp, "u.txt")
        r = self.cli("view", "user", "all", "--out", out, call=self.call("sitting"))
        self.assertEqual(r.returncode, 0, r.stderr)
        d = self.js(r)
        self.assertEqual(set(d), {"path", "sha256"})
        self.assertNotIn(b"alpha", r.stdout)
        self.assertEqual(hashlib.sha256(open(out, "rb").read()).hexdigest(), d["sha256"])
        with open(out, "a") as fh:
            fh.write("tampered")
        self.assertNotEqual(hashlib.sha256(open(out, "rb").read()).hexdigest(), d["sha256"])

    def test_parts_split_under_limit(self):
        from store import view
        lines = ["x" * 900] * 40
        parts = view._parts("user", lines)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p["text"]) < 10000 for p in parts))
        self.assertEqual("\n".join(p["text"] for p in parts), "\n".join(lines))


class T5Journal(Base):
    def test_failed_lists_stale_not_struck(self):
        c = self.call("sitting")
        ok = self.cli("write", stdin=b'{"ops":[{"op":"row","table":"line","key":{"id":"eps"},"fields":{"state":"open"}}]}', call=c)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        struck = self.js(ok)["client_id"]
        bad = self.cli("write", stdin=b'{"ops":[{"op":"row","table":"line","key":{"id":"eps"},"if_seq":0,"fields":{"state":"x"}}]}',
                       call=c)
        self.assertEqual(bad.returncode, 3)
        d = self.js(self.cli("failed", call=c))
        ids = {l["id"]: l["state"] for l in d["lines"]}
        self.assertNotIn(struck, ids)
        self.assertIn("stale", ids.values())
        self.assertEqual(self.js(self.cli("failed", call=self.call("sitting", session="other")))["lines"], [])
        self.assertTrue(self.js(self.cli("failed", "--all", call=self.call("sitting", session="other")))["lines"])

    def test_failed_keeps_an_ai_side_s_cause(self):
        """By the hook's one rule (`journal.cause_unsaid`): of these the list says that a cause is withheld, never it."""
        from store import journal
        rows = [("ai-recorder", None), ("sitting", "ai-recorder"), ("comparer", None), ("reviewer", None), ("ai-work", None),
                ("sitting", None), ("recorder", None), ("ai-recorder", "sitting")]
        J, planted = journal.journal(self.h), "node zeta-hidden moved"
        for state in ("stale", "refused"):
            for n, (kind, made) in enumerate(rows):
                J.claim({"id": "%s-%d" % (state, n), "session": "s1", "state": state, "kind": kind, "cause": planted,
                         **({"made_by": made} if made else {})})
        J.claim({"id": "fault", "session": "s1", "state": "failed", "kind": "ai-recorder", "cause": "the disk is full"})
        for kind in ("sitting", "ai-recorder"):
            for more in ((), ("--all",)):
                got = {r["id"]: r for r in self.js(self.cli("failed", *more, call=self.call(kind, session="s1")))["lines"]}
                self.assertEqual(len(got), 17)
                for i, r in got.items():
                    if i == "fault":
                        self.assertEqual(r["cause"], "the disk is full")
                    elif int(i[-1]) < 5:
                        self.assertNotIn("zeta-hidden", json.dumps(r), (kind, i))
                        self.assertTrue(r["cause"].startswith("withheld"), r)
                    else:
                        self.assertEqual(r["cause"], planted, (kind, i))
        self.assertEqual(self.as_owner_reads(), 16)

    def as_owner_reads(self):
        """How many causes the owner's own terminal is shown whole."""
        import contextlib
        import io
        from unittest import mock
        from store import cli
        from store.roles import Actor
        o = io.StringIO()
        with mock.patch.dict(os.environ, {"PRINCIPAL_HOME": self.h}), contextlib.redirect_stdout(o), \
                mock.patch.object(cli, "actor", return_value=Actor(kind="principal", session="terminal", terminal=True)):
            self.assertEqual(cli.main(["failed", "--all"]), 0)
        return o.getvalue().count("zeta-hidden")

    def test_undo(self):
        """What a recorder wrote of the user's side, taken back by the sitting's own session; so too its own row."""
        c, rec = self.call("sitting"), self.call("recorder", agent_id="a1")
        s = self.node_seq("beta")
        r = self.cli("write", stdin=json.dumps({"ops": [{"op": "thesis", "node": "beta", "if_seq": s, "ord": 3,
                                                         "fields": {"title": "beta later", "text": "",
                                                                    "state": "held", "assent": "none"}}]}).encode(), call=rec)
        seq = self.js(r)["seq"]
        r = self.cli("undo", str(seq), call=self.call("sitting", agent_id="a2"))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(len(self.js(self.cli("show", "beta", call=c))["theses"]), 1)
        r = self.cli("undo", str(seq), call=c)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.js(self.cli("show", "beta", call=c))["theses"], [])
        r = self.cli("undo", "99999", call=c)
        self.assertEqual(r.returncode, 4, r.stderr)
        r = self.cli("write", stdin=b'{"ops":[{"op":"row","table":"line","key":{"id":"L9"},"fields":{"state":"open"}}]}', call=c)
        self.assertEqual(self.cli("undo", str(self.js(r)["seq"]), call=c).returncode, 0)

    def test_backup_by_the_speaker_restore_terminal_only(self):
        for c in (self.call("recorder"), self.call(None), None):
            r = self.cli("backup", call=c)
            self.assertEqual(r.returncode, 4, r.stderr)
        r = self.cli("backup", call=self.call("sitting"))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.cli("backup", tty=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        path = self.js(r)["path"]
        self.assertTrue(os.path.exists(path))
        r = self.cli("restore", path, call=self.call("sitting"))
        self.assertEqual(r.returncode, 4, r.stderr)
        r = self.cli("restore", path, tty=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.cli("show", "alpha", call=self.call("sitting")).returncode, 0)

    def test_page_word_at_the_terminal_only(self):
        page = "https://example.invalid/p"
        for c in (self.call("sitting"), self.call("principal"), None):
            for act in ("give", "withdraw"):
                r = self.cli("page-word", act, page, call=c)
                self.assertEqual(r.returncode, 4, r.stderr)
                self.assertIn(b"own shell only", r.stderr)
        for act, key in (("give", "already"), ("withdraw", "withdrawn")):
            r = self.cli("page-word", act, page, tty=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(key, self.js(r))
        for words in ((), ("give",), (page,), ("give", page, page), (page, "give")):
            r = self.cli("page-word", *words, tty=True)
            self.assertEqual(r.returncode, 64, r.stderr)
            self.assertNotIn(b"example.invalid", r.stdout + r.stderr)


class T6Turn(Base):
    def test_turn_refused(self):
        c = self.call("answerer")
        for op in ({"op": "row", "table": "turn", "key": {"id": "t1"}, "fields": {"kind": "answer"}},
                   {"op": "turn", "id": "t1"}):
            r = self.cli("write", stdin=json.dumps({"ops": [op]}).encode(), call=c)
            self.assertEqual(r.returncode, 4, r.stderr)
        for kind, code in (("sitting", 4), ("recorder", 0)):                    # and of the user's side, a recorder's alone
            r = self.cli("write", stdin=b'{"ops":[{"op":"node","id":"eps","raiser":"alpha",'
                                        b'"fields":{"question":"eps"}}]}', call=self.call(kind))
            self.assertEqual(r.returncode, code, (kind, r.stderr))


class T7Transfer(Base):
    def test_import_export_smoke(self):
        if importlib.util.find_spec("store.transfer") is None:
            self.skipTest("store.transfer not built (B2)")
        fx = os.path.join(HERE, "fixtures", "store", "store-graph.json")
        if not os.path.exists(fx):
            self.skipTest("no fixture store-graph.json (B2)")
        self.h = os.path.join(self.tmp, "fresh")          # an empty store for the import
        os.environ["PRINCIPAL_HOME"] = self.h
        self.assertEqual(self.cli("init").returncode, 0)
        record.set_made_up(self.h, "store")
        args = ["import", fx]
        ai = os.path.join(HERE, "fixtures", "store", "store-ai-root.json")
        if os.path.exists(ai):
            args += ["--ai-root", ai]
        r = self.cli(*args, call=self.call("sitting"))
        self.assertEqual(r.returncode, 4, r.stderr)
        r = self.cli(*args, tty=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = os.path.join(self.tmp, "export.json")
        r = self.cli("export", "--out", out, tty=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(out))
        r = self.cli("compare", fx, out, tty=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class T8Hook(Base):
    def test_hook_dispatch_or_not_built(self):
        r = self.cli("hook", "pre", stdin=b"{}")
        if importlib.util.find_spec("store.hook") is None:
            self.assertEqual(r.returncode, 2)
            self.assertTrue(r.stderr.startswith(b"STORE-FAIL not built"))
        else:
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()


class TMends(Base):
    """The judge's mends of wave S0-1 at the command line (B7, F4); made-up rows only."""

    def test_owed_lines_need_user_side(self):
        self.w({"op": "owed", "kind": "requirement", "text": "made-up owed text"})
        self.w({"op": "row", "table": "line", "key": {"id": "L1"}, "fields": {"state": "open"}})
        for kind in ("answerer", "ai-work", "ai-recorder"):
            c = self.call(kind)
            for cmd in ("owed", "lines"):
                r = self.cli(cmd, call=c)
                self.assertEqual(r.returncode, 4, (kind, cmd, r.stderr))
                self.assertNotIn(b"made-up owed text", r.stdout)
        c = self.call("sitting")
        r = self.cli("owed", call=c)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([o["text"] for o in self.js(r)["owed"]], ["made-up owed text"])
        self.assertEqual(self.cli("lines", call=c).returncode, 0)

    def test_init_by_hand_only(self):
        fake = os.path.join(self.tmp, "fakehome")
        os.makedirs(fake)
        env = {k: v for k, v in os.environ.items() if k not in ("PRINCIPAL_HOME", "PRINCIPAL_CALL")}
        env["HOME"] = fake                               # the default home lands in a temporary HOME, never ~
        r = subprocess.run([BIN, "init"], input=b"", capture_output=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertTrue(r.stderr.startswith(b"REFUSED"), r.stderr)
        self.assertFalse(os.path.exists(os.path.join(fake, ".claude", "principal")))
        # PRINCIPAL_HOME naming the default home is no home of its own: still refused with no terminal
        r = subprocess.run([BIN, "init"], input=b"", capture_output=True, timeout=60,
                           env={**env, "PRINCIPAL_HOME": os.path.join(fake, ".claude", "principal")})
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(fake, ".claude", "principal", "store")))
        master, slave = pty.openpty()
        try:
            r = subprocess.run([BIN, "init"], stdin=slave, capture_output=True, env=env, timeout=60)
        finally:
            os.close(master)
            os.close(slave)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(fake, ".claude", "principal", "store", "principal.db")))


class TInitChat(unittest.TestCase):
    """Item 42: init from the chat, at the principal's yes (G2, G6, G7). The
    flag runs with HOME=<tmp> and PRINCIPAL_HOME unset, never against ~; no model."""
    STRIP = ("PRINCIPAL_HOME", "PRINCIPAL_CALL", "PRINCIPAL_STORE_HOST", "CLAUDE_CONFIG_DIR", "PRINCIPAL_FAULT")

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-chat-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake = os.path.join(self.tmp, "fakehome")
        os.makedirs(self.fake)
        self.h = os.path.join(self.fake, ".claude", "principal")
        self.host = __import__("socket").gethostname()

    def env(self, **kw):
        env = {k: v for k, v in os.environ.items() if k not in self.STRIP}
        env["HOME"] = self.fake
        env.update(kw)
        return env

    def run_bin(self, *args, **kw):
        return subprocess.run([BIN, *args], input=b"", capture_output=True, env=self.env(**kw), timeout=60)

    def js(self, r):
        return json.loads(r.stdout.decode().strip().splitlines()[-1])

    def check(self, **kw):
        r = self.run_bin("init-check", **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.js(r)

    def db(self):
        return os.path.join(self.h, "store", "principal.db")

    def half(self):
        """A store linked and not recorded (a crash after the link), in the default home of the fake HOME."""
        code = ("import os, sys; sys.path.insert(0, %r); from store import core; core.init(%r, mode='chat')"
                % (HERE, self.h))
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60,
                           env=self.env(PRINCIPAL_FAULT="kill_after_link"))
        self.assertNotEqual(p.returncode, 0)
        self.assertTrue(os.path.exists(self.db()))

    def test_init_chat_confirmed(self):
        self.assertTrue(self.check()["init_required"])
        r = self.run_bin("init", "--confirmed-in-chat", self.host)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.js(r)
        self.assertEqual((got["init_mode"], got["host"]), ("chat", self.host))
        self.assertFalse(got["place"]["written"])                   # no served root named in a fresh home
        c = sqlite3.connect(self.db())
        try:
            meta = dict(c.execute("SELECT k, v FROM meta"))
        finally:
            c.close()
        self.assertEqual((meta["init_mode"], meta["host"]), ("chat", self.host))
        ck = self.check()
        self.assertEqual((ck["state"], ck["init_required"]), ("made", False))
        self.assertEqual(self.run_bin("health").returncode, 0)
        r = self.run_bin("init", "--confirmed-in-chat", self.host)  # once only
        self.assertEqual(r.returncode, 4, r.stderr)

    def test_init_chat_other_host_refused(self):
        r = self.run_bin("init", "--confirmed-in-chat", "not-" + self.host)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.fake, ".claude")))
        r = self.run_bin("init", "--confirmed-in-chat")              # a bare flag is a usage error
        self.assertEqual(r.returncode, 64, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.fake, ".claude")))

    def test_init_flag_not_abbreviated(self):
        """The gate's G5 matches the whole flag; an abbreviation would pass it, so the CLI takes none."""
        for flag in ("--confirmed-in", "--conf", "--c"):
            r = self.run_bin("init", flag, self.host)
            self.assertEqual(r.returncode, 64, (flag, r.stderr))
            self.assertFalse(os.path.exists(os.path.join(self.fake, ".claude")), flag)

    def test_init_chat_call_unreadable(self):
        r = self.run_bin("init", "--confirmed-in-chat", self.host, PRINCIPAL_CALL="c0123456789ab")
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertTrue(r.stderr.startswith(b"REFUSED"), r.stderr)
        self.assertFalse(os.path.exists(self.db()))

    def test_init_chat_half_helper_refused(self):
        """Only the `half` state can hold a call record before init; this is no cover for "a helper may never
        initialise", which is G5's (test_kind_bash_gate)."""
        self.half()
        journal.calls(self.h).make()
        helper = journal.record_call({"session": "s", "agent_id": "a1", "kind": None}, home=self.h)
        kinded = journal.record_call({"session": "s", "agent_id": None, "kind": "recorder"}, home=self.h)
        main = journal.record_call({"session": "s", "agent_id": None, "kind": None}, home=self.h)
        for cid in (helper, kinded, "c0000000000ff"):
            with self.subTest(call=cid):
                r = self.run_bin("init", "--confirmed-in-chat", self.host, PRINCIPAL_CALL=cid)
                self.assertEqual(r.returncode, 4, r.stderr)
                self.assertFalse(os.path.exists(os.path.join(self.h, "state.json")))
        self.assertEqual(self.check()["state"], "half")
        self.assertTrue(self.check()["finish_required"])
        r = self.run_bin("init", "--confirmed-in-chat", self.host, PRINCIPAL_CALL=main)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.js(r)["finished"])
        self.assertEqual(self.check()["state"], "made")

    def test_init_chat_not_offered(self):
        own = os.path.join(self.tmp, "own")
        r = self.run_bin("init", "--confirmed-in-chat", self.host, PRINCIPAL_HOME=own)
        self.assertEqual(r.returncode, 4, r.stderr)                 # a home of its own: no offer from the chat
        self.assertFalse(os.path.exists(os.path.join(own, "store", "principal.db")))
        os.makedirs(os.path.join(self.h, "store", "backup"))
        open(os.path.join(self.h, "store", "backup", "principal-2026-01-01.db"), "w").close()
        r = self.run_bin("init", "--confirmed-in-chat", self.host)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertFalse(os.path.exists(self.db()))
        r = self.run_bin("init", "--confirmed-in-chat", self.host, PRINCIPAL_STORE_HOST="other-than-" + self.host)
        self.assertEqual(r.returncode, 4, r.stderr)

    def test_init_check(self):
        got = self.check()
        self.assertEqual((got["state"], got["init_required"], got["default_home"], got["host"]),
                         ("none", True, True, self.host))
        self.assertEqual(got["home"], os.path.realpath(self.h))
        self.assertFalse(os.path.exists(os.path.join(self.fake, ".claude")))     # no directory made
        self.assertEqual(got["client_tests"], [])
        # a served root named here and down (mount not mounted, or not standing) cannot tell
        os.makedirs(self.h)
        notmount = os.path.join(self.tmp, "notmount")
        os.makedirs(notmount)
        for st in ({"served_root": os.path.join(notmount, "s"), "require_mount": notmount},
                   {"served_root": os.path.join(self.tmp, "absent")}):
            with self.subTest(st=st):
                with open(os.path.join(self.h, "state.json"), "w") as fh:
                    json.dump(st, fh)
                got = self.check()
                self.assertEqual((got["state"], got["init_required"], got["client_tests"]),
                                 ("cannot-tell", False, []))
                r = self.run_bin("init", "--confirmed-in-chat", self.host)
                self.assertEqual(r.returncode, 4, r.stderr)
                self.assertFalse(os.path.exists(self.db()))
        served = os.path.join(self.tmp, "served-up")
        os.makedirs(served)
        with open(os.path.join(self.h, "state.json"), "w") as fh:
            json.dump({"served_root": served}, fh)
        got = self.check()
        self.assertEqual((got["state"], got["client_tests"]), ("none", ["served_root"]))
        shutil.rmtree(self.h)
        own = self.check(PRINCIPAL_HOME=os.path.join(self.tmp, "own"))
        self.assertEqual((own["state"], own["init_required"], own["default_home"]), ("none", False, False))
        other = self.check(PRINCIPAL_STORE_HOST="other-than-" + self.host)
        self.assertEqual((other["state"], other["init_required"], other["store_host"]),
                         ("elsewhere", False, "other-than-" + self.host))
        os.makedirs(self.h)
        with open(os.path.join(self.h, "state.json"), "w") as fh:        # the registry names another store host
            json.dump({"host": "other-than-" + self.host}, fh)
        got = self.check()
        self.assertEqual((got["state"], got["init_required"], got["store_host"]),
                         ("elsewhere", False, "other-than-" + self.host))
        self.assertEqual(self.run_bin("init", "--confirmed-in-chat", self.host).returncode, 4)
        self.assertFalse(os.path.exists(self.db()))
        with open(os.path.join(self.h, "state.json"), "w") as fh:
            fh.write('{"projects": ')
        self.assertEqual((self.check()["state"], self.check()["init_required"]), ("unreadable", False))
        os.remove(os.path.join(self.h, "state.json"))
        os.makedirs(os.path.join(self.h, "store", "backup"))
        bk = os.path.join(self.h, "store", "backup", "principal-2026-01-01.db")
        open(bk, "w").close()
        got = self.check()
        self.assertEqual((got["state"], got["init_required"], got["backups"]), ("restorable", False, 1))
        os.remove(bk)
        aside = os.path.join(self.h, "store", "principal.db.aside-20260101T000000")
        open(aside, "w").close()
        self.assertEqual(self.check()["state"], "restorable")
        os.remove(aside)
        self.assertEqual(self.run_bin("init", "--confirmed-in-chat", self.host).returncode, 0)
        self.assertEqual((self.check()["state"], self.check()["init_required"]), ("made", False))
        os.rename(self.db(), self.db() + ".gone")
        got = self.check()
        self.assertEqual((got["state"], got["init_required"]), ("missing", False))
        os.rename(self.db() + ".gone", self.db())
        with open(os.path.join(self.h, "state.json")) as fh:
            st = json.load(fh)
        st.pop("store_id")
        with open(os.path.join(self.h, "state.json"), "w") as fh:
            json.dump(st, fh)
        self.assertEqual(self.check()["state"], "half")           # a file init made, not recorded
        c = sqlite3.connect(self.db())
        try:
            c.execute("INSERT INTO meta(k, v) VALUES('restored', '{}')")
            c.commit()
        finally:
            c.close()
        got = self.check()
        self.assertEqual((got["state"], got["init_required"], got["finish_required"]),
                         ("unregistered", False, False))

    def test_init_check_served_root(self):
        """The store's place: written by init into a local served root; a place naming another host,
        or a served root on a network filesystem, is `elsewhere`. In-process, the network test mocked."""
        from unittest import mock
        served = os.path.join(self.tmp, "served")
        os.makedirs(served)
        os.makedirs(self.h)
        with open(os.path.join(self.h, "state.json"), "w") as fh:
            json.dump({"served_root": served}, fh)
        with mock.patch.dict(os.environ, self.env(), clear=True):
            self.assertEqual(core.init_check()["state"], "none")
            with mock.patch("hypo.state.on_network", return_value="cifs"):
                got = core.init_check()
                self.assertEqual((got["state"], got["init_required"]), ("elsewhere", False))
            with open(os.path.join(served, core.PLACE_FILE), "w") as fh:
                json.dump({"host": "other-than-" + self.host, "store_id": "x"}, fh)
            got = core.init_check()
            self.assertEqual((got["state"], got["store_host"]), ("elsewhere", "other-than-" + self.host))
            os.remove(os.path.join(served, core.PLACE_FILE))
            core.init(mode="chat")
            place = core.write_place()
            self.assertTrue(place["written"], place)
            with open(os.path.join(served, core.PLACE_FILE)) as fh:
                self.assertEqual(json.load(fh)["host"], self.host)
            self.assertEqual(core.init_check()["state"], "made")
