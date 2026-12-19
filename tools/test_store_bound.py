"""Tests of wave 2's package A: schema 2, COMMANDS, the binding (bound.py), the clean door (clean.py), the testkit.
Made-up data; temporary PRINCIPAL_HOME; no model is called (store_testkit.Stub).

Run: cd tools && python3 -m unittest test_store_bound"""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")

import store_testkit as K  # noqa: E402
from store import bound, clean, core, paths, roles  # noqa: E402
from store.roles import CleanFail, Refused, StoreFail  # noqa: E402


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.r = K.seed(self.h)
        self.n = 0

    def tx(self, fn, kind="verdict"):
        """Run fn(t) in one attempt; returns what fn returned."""
        out = {}
        self.n += 1

        def apply(t):
            out["v"] = fn(t)
        core.attempt(kind, K.IMPORTER, json.dumps({"n": self.n, "k": kind}).encode(), apply, home=self.h)
        return out.get("v")

    def raw(self):
        c = sqlite3.connect(paths.db(self.h), isolation_level=None)
        self.addCleanup(c.close)
        return c

    def q(self, sql, *a):
        c = core.open_store(self.h, "ro")
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def turn(self, kind="answer", qsha=None, packet=(), out=None, meta=None):
        return self.tx(lambda t: bound.insert_turn(t, kind=kind, node=None, question_sha=qsha or sha("q"),
                                                    packet=list(packet), output_sha=out or sha(f"o{self.n}"),
                                                    meta=meta, session="s1"), kind="answer")

    def blind(self, tid):
        return self.q("SELECT blind FROM turn WHERE id=?", tid)[0][0]

    def draft(self, words, state, origin="line"):
        """A draft-question turn of `words` and its verdict in `state` (reached by allowed moves)."""
        s = sha(words)

        def fn(t):
            bound.put_text(t, words)
            tid = bound.insert_turn(t, kind="draft-question", node=None, question_sha=None, packet=[], output_sha=s,
                                    meta={"line": "L1", "aim": "node:1:unsettled", "origin": origin}, session="s1")
            first = {"refused": "held", "leak": "clear"}.get(state, state)
            bound.new_verdict(t, s, first, origin=origin)
            if first != state:
                bound.move_verdict(t, s, state)
            return tid
        return self.tx(fn), s


class T1Schema(Base):
    def test_fresh_home_is_version_2(self):
        self.assertEqual(paths.SCHEMA_VERSION, 2)
        self.assertEqual(self.q("SELECT v FROM meta WHERE k='schema_version'"), [("2",)])
        core.open_store(self.h, "rw").close()

    def test_version_1_refused_for_rw_read_still_opens(self):
        c = self.raw()
        c.execute("UPDATE meta SET v='1' WHERE k='schema_version'")
        with self.assertRaises(StoreFail) as cm:
            core.open_store(self.h, "rw")
        self.assertIn("made before wave 2; no store holds data before S1: init a new home", str(cm.exception))
        with self.assertRaises(StoreFail):                # the write path goes round nothing: it opens rw too
            core.write([{"op": "row", "table": "line", "key": {"id": "L9"}, "fields": {"state": "open"}}],
                       K.actor("principal"), home=self.h)
        core.open_store(self.h, "ro").close()


class T2WriteRefused(Base):
    def cli(self, env, ops):
        return subprocess.run([BIN, "write"], input=json.dumps({"ops": ops}).encode(), capture_output=True, env=env,
                              timeout=60)

    def test_ops_on_store_tables_refused(self):
        for kind in ("principal", "import", "sitting"):
            env = K.call(self.h, kind)
            for tbl in ("verdict", "turn_text", "settling", "sample_watch", "turn"):
                for op in ({"op": "row", "table": tbl, "key": {"question_sha": "0" * 64}, "fields": {"state": "clear"}},
                           {"op": tbl, "question_sha": "0" * 64}):
                    r = self.cli(env, [op])
                    self.assertEqual(r.returncode, 4, (kind, tbl, r.stderr))
                    self.assertIn(b"not written through write", r.stderr)
        self.assertEqual(self.q("SELECT count(*) FROM verdict"), [(0,)])

    def test_a_row_op_still_lands(self):
        r = self.cli(K.call(self.h, "principal"), [{"op": "row", "table": "line", "key": {"id": "L2"},
                                                   "fields": {"state": "open"}}])
        self.assertEqual(r.returncode, 0, r.stderr)


class T3VerdictMoves(Base):
    def test_allowed_moves(self):
        for to in ("approved", "refused"):
            _, s = self.draft("allowed " + to, "held")
            got = self.tx(lambda t: bound.move_verdict(t, s, to, by_row="inbox:art-1"))
            self.assertEqual(got, {"from": "held", "to": to, "cleared": 0})
            self.assertEqual(self.q("SELECT state, by_row FROM verdict WHERE question_sha=?", s), [(to, "inbox:art-1")])

    def test_forbidden_moves_by_move_verdict(self):
        for frm, to in (("held", "clear"), ("refused", "approved"), ("leak", "clear"), ("clear", "held"),
                        ("leak", "approved"), ("held", "leak"), ("refused", "leak")):
            _, s = self.draft(f"from {frm} to {to}", frm)
            with self.assertRaises(Refused, msg=(frm, to)) as cm:
                self.tx(lambda t: bound.move_verdict(t, s, to))
            self.assertIn(f"not {frm} to {to}", str(cm.exception))
            self.assertEqual(self.q("SELECT state FROM verdict WHERE question_sha=?", s), [(frm,)])

    def test_trigger_holds_on_a_raw_connection(self):
        c = self.raw()
        for i, (frm, to) in enumerate((("held", "clear"), ("refused", "approved"), ("leak", "clear"),
                                       ("clear", "held"), ("leak", "approved"))):
            c.execute("INSERT INTO verdict(question_sha, state, origin) VALUES(?,?,'line')", (f"r{i}", frm))
            with self.assertRaises(sqlite3.IntegrityError, msg=(frm, to)) as cm:
                c.execute("UPDATE verdict SET state=? WHERE question_sha=?", (to, f"r{i}"))
            self.assertIn("a verdict moves only", str(cm.exception))
        c.execute("INSERT INTO verdict(question_sha, state, origin) VALUES('ok', 'held', 'line')")
        c.execute("UPDATE verdict SET state='approved' WHERE question_sha='ok'")
        c.execute("UPDATE verdict SET state='leak' WHERE question_sha='ok'")
        with self.assertRaises(sqlite3.IntegrityError):
            c.execute("DELETE FROM verdict WHERE question_sha='ok'")
        # R8: INSERT OR REPLACE deletes without the delete trigger; a verdict and a turn are inserted once
        c.execute("INSERT INTO verdict(question_sha, state, origin) VALUES('h', 'held', 'line')")
        for sql in ("INSERT OR REPLACE INTO verdict(question_sha, state, origin) VALUES('h', 'clear', 'line')",
                    "REPLACE INTO verdict(question_sha, state, origin) VALUES('h', 'approved', 'line')"):
            with self.assertRaises(sqlite3.IntegrityError, msg=sql) as cm:
                c.execute(sql)
            self.assertIn("inserted once", str(cm.exception))
        self.assertEqual(c.execute("SELECT state FROM verdict WHERE question_sha='h'").fetchall(), [("held",)])
        c.execute("INSERT INTO turn(id, kind, blind) VALUES('tx', 'answer', 0)")
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            c.execute("INSERT OR REPLACE INTO turn(id, kind, blind) VALUES('tx', 'answer', 1)")
        self.assertIn("inserted once", str(cm.exception))
        self.assertEqual(c.execute("SELECT blind FROM turn WHERE id='tx'").fetchall(), [(0,)])

    def test_new_verdict_twice_and_bad_state_refused(self):
        _, s = self.draft("twice", "clear")
        with self.assertRaises(Refused) as cm:
            self.tx(lambda t: bound.new_verdict(t, s, "held", origin="line"))
        self.assertIn("inherits", str(cm.exception))
        for st in ("refused", "leak"):
            with self.assertRaises(Refused):
                self.tx(lambda t: bound.new_verdict(t, sha("fresh " + st), st, origin="line"))


class T4OneTriage(Base):
    def test_second_triage_refused(self):
        a = self.turn("triage", qsha=sha("one"))
        b = self.turn("triage", qsha=sha("two"))
        self.assertNotEqual(a, b)
        with self.assertRaises(Refused) as cm:
            self.turn("triage", qsha=sha("one"))
        self.assertIn("one per question", str(cm.exception))
        with self.assertRaises(sqlite3.IntegrityError):  # the unique index itself, round the binding
            self.raw().execute("INSERT INTO turn(id, kind, question_sha) VALUES('tx', 'triage', ?)", (sha("one"),))
        self.raw().execute("INSERT INTO turn(id, kind, question_sha) VALUES('ty', 'answer', ?)", (sha("one"),))


class T5InsertTurn(Base):
    def test_blind_and_under(self):
        a1 = self.turn(packet=["att:x"])
        a2 = self.turn()
        self.assertEqual((self.blind(a1), self.blind(a2)), (1, 1))
        a3 = self.turn(packet=[a1, a2, "att:y"])
        self.assertEqual(self.blind(a3), 1)
        self.assertEqual(json.loads(self.q("SELECT under FROM turn WHERE id=?", a3)[0][0]), ["att:x", "att:y"])
        s = self.turn("seal")
        self.assertEqual(self.blind(s), 0)
        over = self.turn(packet=[a1, s])
        self.assertEqual(self.blind(over), 0)
        for kind in ("seal", "draft-question", "triage"):
            tid = self.turn(kind, qsha=sha("k " + kind), packet=[a1, a2])
            self.assertEqual(self.blind(tid), 0, kind)
            self.assertEqual(json.loads(self.q("SELECT under FROM turn WHERE id=?", tid)[0][0]), ["att:x"])
        self.assertRegex(a1, r"^t[0-9a-f]{12}$")

    def test_refusals_and_trigger(self):
        with self.assertRaises(Refused):
            self.turn(packet=["tnothere0000"])
        with self.assertRaises(Refused):
            self.turn(kind="drawer")
        a = self.turn()
        c = self.raw()
        c.execute("UPDATE turn SET blind=0 WHERE id=?", (a,))
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            c.execute("UPDATE turn SET blind=1 WHERE id=?", (a,))
        self.assertIn("blind never returns to 1", str(cm.exception))


class T6Leak(Base):
    def test_leak_clears_three_levels_and_mirrors_rounds(self):
        d, s = self.draft("a leaked question", "clear")
        x1 = self.turn(qsha=s)
        x2 = self.turn(qsha=s)
        y = self.turn(qsha=sha("other"), packet=[x1])
        z = self.turn(qsha=sha("third"), packet=[y, "att:z"])
        w = self.turn(qsha=sha("apart"))
        d2, s2 = self.draft("an untouched question", "clear")

        def rounds(t):
            for rid, turn in (("r1", d), ("r2", d), ("r3", d2)):
                t.put("line_round", {"owner": core.DEFAULT_OWNER, "line": "L1", "id": rid},
                      {"state": "clear", "turn": turn, "seq": t.seq})
        self.tx(rounds)
        got = self.tx(lambda t: bound.move_verdict(t, s, "leak", by_row="inbox:art-1", missed=1))
        self.assertEqual(got, {"from": "clear", "to": "leak", "cleared": 4})
        self.assertEqual([self.blind(i) for i in (x1, x2, y, z, w)], [0, 0, 0, 0, 1])
        self.assertEqual(self.q("SELECT id, state FROM line_round ORDER BY id"),
                         [("r1", "leak"), ("r2", "leak"), ("r3", "clear")])
        self.assertEqual(self.q("SELECT state, missed FROM verdict WHERE question_sha=?", s), [("leak", 1)])

    def test_approved_to_leak_and_no_second_leak(self):
        _, s = self.draft("approved then leaked", "approved")
        a = self.turn(qsha=s)
        self.assertEqual(self.tx(lambda t: bound.move_verdict(t, s, "leak"))["cleared"], 1)
        self.assertEqual(self.blind(a), 0)
        with self.assertRaises(Refused):
            self.tx(lambda t: bound.move_verdict(t, s, "leak"))


class T7RequirePut(Base):
    def test_refusals(self):
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        held, _ = self.draft("held words", "held")
        refused, _ = self.draft("refused words", "refused")
        leak, _ = self.draft("leaked words", "leak")
        tri = self.turn("triage", qsha=sha("held words"))
        for bad, why in (("tnothere0000", "no turn"), (held[:6], "no turn"), ("", "whole id"),
                         (tri, "not a draft-question"), (held, "is held"), (refused, "is refused"),
                         (leak, "is leak")):
            with self.assertRaises(Refused, msg=bad) as cm:
                bound.require_put(c, bad)
            self.assertIn(why, str(cm.exception))

    def test_approved_and_clear_returned(self):
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        for st in ("approved", "clear"):
            d, s = self.draft("words " + st, st)
            got = bound.require_put(c, d)
            self.assertEqual((got["turn"]["id"], got["verdict"]["state"], got["text"]), (d, st, "words " + st))
        self.assertEqual([t["id"] for t in bound.drafts_on(c, "L1", "node:1:unsettled")], [
            r[0] for r in c.execute("SELECT id FROM turn WHERE kind='draft-question' ORDER BY seq, id")])
        self.assertEqual(bound.drafts_on(c, "L1", "node:9:unsettled"), [])


class T8ResolveRow(Base):
    def test_refusals(self):
        r = self.r
        answer = "a made-up answer copied as a thesis"
        self.turn(out=bound.sha_text(answer))

        def more(t):
            t.put("thesis", {"node": r["alpha"], "ord": 2}, {"text": "the AI on alpha", "voice": "user", "side": "ai"})
            t.put("thesis", {"node": r["alpha"], "ord": 3}, {"text": answer, "voice": "user"})
            t.put("thesis", {"node": r["ai-root"], "ord": 1}, {"text": "user voice on the AI side", "voice": "user"})
        self.tx(more, "import")
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        a = r["alpha"]
        for row, why in ((f"thesis:{a}", "not a whole thesis row"), (f"thesis:{a}:x", "not a whole thesis row"),
                         ("thesis:999:0", "no node"), (f"thesis:{a}:9", "no thesis"),
                         (f"thesis:{r['ai-root']}:1", "AI's side"), (f"thesis:{a}:2", "the AI's thesis"),
                         (f"thesis:{a}:1", "voice 'assent'"), (f"thesis:{r['beta']}:0", "voice 'draft'"),
                         (f"thesis:{a}:3", "an answer's text"), ("inbox:missing", "no inbox row"),
                         ("inbox:art", "no inbox row"), ("inbox:", "no artifact"), ("node:alpha", "thesis:RID:ORD"),
                         ("alpha", "thesis:RID:ORD")):
            with self.assertRaises(Refused, msg=row) as cm:
                bound.resolve_row(c, row)
            self.assertIn(why, str(cm.exception), row)

    def test_user_thesis_and_inbox_pass(self):
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        got = bound.resolve_row(c, f"thesis:{self.r['alpha']}:0")
        self.assertEqual((got["form"], got["node"]), ("thesis", "alpha"))
        self.assertEqual(bound.resolve_row(c, "inbox:art-1")["form"], "inbox")


class T9Commands(unittest.TestCase):
    def test_outside_kinds_refused_naming_the_kind(self):
        for name, allowed in roles.COMMANDS.items():
            outside = [k for k in roles.KINDS if k not in allowed]
            for h in ("questioner", "answerer", "triager"):
                self.assertIn(h, outside, name)
            for kind in outside + [None]:
                with self.assertRaises(Refused, msg=(name, kind)) as cm:
                    roles.require_command(K.actor(kind), name)
                self.assertIn(repr(kind) if kind else "no kind", str(cm.exception))
            with self.assertRaises(Refused):
                roles.require_command(None, name)

    def test_inside_kinds_pass(self):
        for name, allowed in roles.COMMANDS.items():
            for kind in allowed:
                self.assertIn(kind, roles.KINDS)
                roles.require_command(K.actor(kind), name)
        with self.assertRaises(Refused):
            roles.require_command(K.actor("principal"), "no-such-command")
        self.assertEqual((CleanFail.code, CleanFail.word), (5, "CLEAN-FAIL"))
        self.assertEqual(roles.KINDS["triager"], {"read": frozenset(), "write": frozenset()})


class T10Clean(unittest.TestCase):
    def test_run_clean_with_stub(self):
        stub = K.Stub(["A made-up reply."], model="stub-model-x")
        got = clean.run_clean("probe", "Reply with one word.", runner=stub)
        with open(os.path.join(os.path.dirname(HERE), "clean", "probe.md"), "rb") as fh:
            want = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(got, {"answer": "A made-up reply.", "model": "stub-model-x", "spec_sha": want,
                               "tier": clean.spec("probe")["tier"]})
        self.assertEqual(stub.prompts[0][1], "Reply with one word.")
        self.assertTrue(clean.tier_at_least("opus", "sonnet"))
        self.assertTrue(clean.tier_at_least("fable", "fable"))
        self.assertFalse(clean.tier_at_least("haiku", "sonnet"))
        self.assertFalse(clean.tier_at_least("unknown", "haiku"))

    def test_unclean_runs_fail_code_5(self):
        for stub, why in ((K.Stub(turns=2), "model turn"), (K.Stub(init={"tools": ["Bash"]}), "residue"),
                          (K.Stub(["write to " + K.EMAIL]), "email"), (K.Stub(init={"model": K.GONE}), "no model"),
                          (K.Stub(email=None), "email address could not be read"),
                          (K.Stub(returncode=1), "failed")):
            with self.assertRaises(CleanFail, msg=why) as cm:
                clean.run_clean("probe", "Reply with one word.", runner=stub)
            self.assertEqual(cm.exception.code, 5)
            self.assertIn(why, str(cm.exception))
        for prompt in ("see @etc/passwd here", "/help me", ""):
            with self.assertRaises(CleanFail):
                clean.run_clean("probe", prompt, runner=K.Stub())
        with self.assertRaises(CleanFail):
            clean.run_clean("no-such-spec", "Reply.", runner=K.Stub())


class T11Testkit(Base):
    def test_other_keys_kept(self):
        st = core.read_state(self.h)
        for k, v in K.OTHER_KEYS.items():
            self.assertEqual(st[k], v)
        core.write([{"op": "row", "table": "line", "key": {"id": "L3"}, "fields": {"state": "open"}}],
                   K.actor("principal"), home=self.h)
        K.settle(self.h, "f" * 64, "stub-model")
        st2 = core.read_state(self.h)
        self.assertEqual({k: st2[k] for k in K.OTHER_KEYS}, K.OTHER_KEYS)
        self.assertEqual(st2["store_id"], st["store_id"])
        self.assertEqual(self.q("SELECT passed FROM settling"), [(1,)])

    def test_second_init_refused_keys_kept(self):
        with self.assertRaises(Refused):
            core.init(self.h)
        self.assertEqual({k: core.read_state(self.h)[k] for k in K.OTHER_KEYS}, K.OTHER_KEYS)
        env = K.call(self.h, "sitting")
        self.assertEqual(roles.resolve_actor(env, stdin_tty=False, home=self.h).kind, "sitting")


if __name__ == "__main__":
    unittest.main()
