"""Tests of wave 3's CLI wiring (W): project, inbox add, measure, intend, done, show --whole, seal-turn reader.
Through cli.main with PRINCIPAL_HOME and PRINCIPAL_CALL set, and through bin/principal as a subprocess with no gate
record. Made-up rows (store_testkit.seed_view); temporary homes whose state.json holds other keys; no model is called.

Run: cd tools && python3 -m unittest test_store_cli3"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")

import store_testkit as K  # noqa: E402
from store import cli, core, measure  # noqa: E402
from store.roles import Actor  # noqa: E402

QUESTION = "Should the garden be watered before the market on a dry Friday?"
ANSWER = "Verdict: water first\nReason: the made-up beds dry out"
SEEDED = ["what makes a quiet week go well", "how is the garden kept", "which errands come first",
          "how often is the garden watered", "when is the post office visited", "what goes into the long letter",
          "the garden this week", "the errands of Friday", "a letter to answer", "a made-up sealed answer",
          "a made-up requirement on letters", "a made-up job: weed the beds", "made-up words on", "zebra quartz",
          "Is the gate left open at night?", "u-garden", "u-water"]


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.ids = K.seed_view(self.h)
        self.tmp = tempfile.mkdtemp(prefix="principal-cli3-")
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)

    def main(self, argv, kind, session="s1", agent_id=None, runner=None):
        env = K.call(self.h, kind, session=session, agent_id=agent_id)
        old = os.environ.get("PRINCIPAL_CALL")
        os.environ["PRINCIPAL_CALL"] = env["PRINCIPAL_CALL"]
        o, e = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
                code = cli.main(argv, runner=runner)
        finally:
            if old is None:
                os.environ.pop("PRINCIPAL_CALL", None)
            else:
                os.environ["PRINCIPAL_CALL"] = old
        return code, o.getvalue(), e.getvalue()

    def one(self, out):
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 1, out)
        return json.loads(lines[0])

    def ok(self, argv, kind="sitting", **kw):
        before = K.txn_count(self.h)
        code, out, err = self.main(argv, kind, **kw)
        self.assertEqual(code, 0, err + out)
        return self.one(out), K.txn_count(self.h) - before

    def refused(self, argv, kind, word=None, **kw):
        before = K.txn_count(self.h)
        code, out, err = self.main(argv, kind, **kw)
        self.assertEqual(code, 4, err + out)
        self.assertTrue(err.startswith("REFUSED"), err)
        if word:
            self.assertIn(word, err)
        self.assertFalse(self.one(out)["ok"])
        self.assertEqual(K.txn_count(self.h), before)
        return err

    def bin(self, *args):
        env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
        env["PRINCIPAL_HOME"] = self.h
        return subprocess.run([BIN, *args], stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=60)

    def file(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return p

    def other_keys_kept(self):
        st = core.read_state(self.h)
        for k, v in K.OTHER_KEYS.items():
            self.assertEqual(st.get(k), v)

    def sql(self, *stmts, put=None):
        """Fixture rows by plain SQL in one importer attempt; `put` (table, key, fields) is the attempt's tracked
        row (a `session` row by default, which no count reads)."""
        self._n = getattr(self, "_n", 0) + 1
        tbl, key, vals = put or ("session", {"id": "fixture-%d" % self._n}, {"body": "{}"})

        def apply(t):
            for s, args in stmts:
                t.c.execute(s, args)
            t.put(tbl, key, vals)
        K._attempt(self.h, "import", {"fixture": self._n}, apply)


class T1Project(Base):
    def test_ordo_into_temp_dir(self):
        self.sql(put=("page_doc", {"owner": core.DEFAULT_OWNER, "name": "agenda"}, {"body": "{}"}))
        self.refused(["project", "ordo", self.tmp], "sitting", "page-now-needed")
        os.makedirs(os.path.join(self.tmp, "now", "ordo"))
        self.file(os.path.join("now", "ordo", "agenda.json"), "{}")
        d, n = self.ok(["project", "ordo", self.tmp, "--page-now", os.path.join(self.tmp, "now")])
        self.assertTrue(d["ok"])
        self.assertEqual(n, 1)
        self.assertIn("projected_at", d)
        self.other_keys_kept()

    def test_explore_refused_with_no_word_of_the_user(self):
        self.refused(["project", "explore", self.tmp], "sitting", "access-unread")
        page = self.file("page", "https://example.invalid/p")
        self.refused(["project", "explore", self.tmp, "--access", page], "sitting", "access-no-word")
        os.remove(page)
        self.assertEqual(os.listdir(self.tmp), [])

    def test_explore_into_temp_dir_prints_no_text(self):
        from store import project
        page = "https://example.invalid/p"
        project.page_word(Actor(kind="principal", session="terminal", terminal=True), "give", page)
        code, out, err = self.main(["project", "explore", self.tmp, "--access", self.file("page", page)], "principal")
        self.assertEqual(code, 0, err)
        d = self.one(out)
        self.assertEqual(d["nodes"], 16)                    # 14 user nodes and two traditions; no AI node
        for s in SEEDED:
            self.assertNotIn(s, out)

    def test_into_git_tree_refused(self):
        g = os.path.join(self.tmp, "tree")
        os.makedirs(os.path.join(g, ".git"))
        os.makedirs(os.path.join(g, "sub"))
        for what in ("ordo", "explore"):
            self.refused(["project", what, os.path.join(g, "sub")], "sitting", "git work tree")
        self.assertEqual(os.listdir(os.path.join(g, "sub")), [])

    def test_kind_refused(self):
        for kind in ("answerer", "recorder", None):
            self.refused(["project", "ordo", self.tmp], kind, "project")
        self.assertEqual(os.listdir(self.tmp), [])

    def test_usage(self):
        for argv in (["project"], ["project", "ordo"], ["project", "page", self.tmp]):
            code, out, err = self.main(argv, "sitting")
            self.assertEqual(code, 64, argv)
            self.assertTrue(err.startswith("USAGE"))


class T2Inbox(Base):
    TICK = {"artifact_id": "art-9", "kind": "tick", "body": {"day": "2026-01-01", "key": "k1", "v": True}}

    def test_add_tick(self):
        p = self.file("tick.json", self.TICK)
        d, n = self.ok(["inbox", "add", p])
        self.assertEqual((d["artifact_id"], d["kind"], n), ("art-9", "tick", 1))
        self.refused(["inbox", "add", p], "sitting", "already")      # the same artifact again
        self.other_keys_kept()

    def test_word_kind_refused(self):
        p = self.file("word.json", {"artifact_id": "art-8", "kind": "word", "body": {"text": "made-up words"}})
        self.refused(["inbox", "add", p], "sitting", "dictation")
        self.refused(["inbox", "add", p], "principal")

    def test_kind_refused(self):
        p = self.file("tick.json", self.TICK)
        self.refused(["inbox", "add", p], "answerer", "inbox")
        self.refused(["inbox", "add", p], "bootstrap", "inbox")

    def test_usage(self):
        for argv in (["inbox"], ["inbox", "add"], ["inbox", "edit", "x"]):
            self.assertEqual(self.main(argv, "sitting")[0], 64, argv)


class T3Measure(Base):
    def fixture(self):
        """An epoch of s-view before its subjects; the lead of u-garden held there; a held-twice key; two opened rows;
        a fourth subject whose words rank nothing; a correction opened twice."""
        g, s1 = self.ids["u-garden"], self.ids["subj-1"]
        self.sql(("INSERT INTO epoch(session, n, opened, reason) VALUES('s-view', 1, '2026-01-01T00:00:00Z', "
                  "'startup')", ()),
                 ("INSERT INTO view(session, epoch, seq, kind, part, text, sha256) VALUES('s-view', 1, 1, 'user', "
                  "'C-001', ?, '')", ("x" * 100,)),
                 ("INSERT INTO view(session, epoch, seq, kind, part, text, sha256) VALUES('s-view', 1, 5, 'user', "
                  "'P5', ?, '')", ("y" * 40,)),
                 ("INSERT INTO ledger(session, epoch, part, key, seq) VALUES('s-view', 1, 'C-001', ?, 1)",
                  ("l:%d" % g,)),
                 ("INSERT INTO ledger(session, epoch, part, key, seq) VALUES('s-view', 1, 'C-001', 'n:999', 1)", ()),
                 ("INSERT INTO ledger(session, epoch, part, key, seq) VALUES('s-view', 1, 'P5', ?, 5)",
                  ("l:%d" % g,)),
                 ("INSERT INTO log(subject, node, act, actor, side, seal, seq) VALUES(?, ?, 'opened', 'sitting', "
                  "'user', '', 1)", (s1, g)),
                 ("INSERT INTO log(subject, node, act, actor, side, seal, seq) VALUES(?, ?, 'opened', 'sitting', "
                  "'user', '', 1)", (s1, self.ids["u-post"])),
                 ("INSERT INTO subject(session, text, opened) VALUES('s-view', 'unknown', '2026-01-02T00:00:00Z')",
                  ()),
                 ("INSERT INTO subject(session, text, opened) VALUES('s-view', 'zebra quartz', "
                  "'2026-01-08T00:00:00Z')", ()),
                 ("INSERT INTO owed(id, kind, text, opened) VALUES('ow-c1', 'correction', 'made-up fix', 'x')", ()),
                 ("INSERT INTO owed(id, kind, text, opened) VALUES('ow-c2', 'correction', 'made-up fix', 'y')", ()))
        c = core.open_store(self.h, "ro")
        try:
            unk, zq = [r[0] for r in c.execute("SELECT rid FROM subject WHERE text IN ('unknown', 'zebra quartz') "
                                               "ORDER BY text")]
        finally:
            c.close()
        self.sql(("INSERT INTO log(subject, node, act, actor, side, seal, seq) VALUES(?, ?, 'cited', 'sitting', "
                  "'user', '', 1)", (zq, self.ids["u-beds"])),
                 ("INSERT INTO log(subject, node, act, actor, side, seal, seq) VALUES(?, ?, 'opened', 'answerer', "
                  "'user', '', 1)", (unk, g)))

    def test_seed_numbers_and_no_text(self):
        d, n = self.ok(["measure"])
        self.assertEqual(n, 0)                               # read-only
        c = d["counts"]
        self.assertIsNone(c["missed"])
        self.assertIn("whole user side", c["missed_reason"])
        for k in ("fetched", "opened", "by_log_alone", "held_twice", "faults", "corrected_again"):
            self.assertIsInstance(c[k]["n"], int, k)
            for v in c[k].values():
                self.assertIsInstance(v, int, k)
        self.assertIn("triage", c)
        # no ledger: every user node cited or written under a counted subject is fetched, with no path to a lead;
        # u-thanks's row names an unopened seal and does not count; tradition and AI rows are not the user's
        self.assertEqual(c["fetched"], {"n": 6, "one_edge": 0, "farther": 0, "no_path": 6})
        self.assertEqual(c["opened"]["n"], 0)
        self.assertEqual(c["by_log_alone"]["n"], 0)
        self.assertEqual(c["corrected_again"]["n"], 0)       # ow-done is one correction
        self.assertEqual(c["faults"]["n"], 0)
        for s in SEEDED:
            self.assertNotIn(s, json.dumps(d))

    def test_worked_example(self):
        self.fixture()
        d, _ = self.ok(["measure"], "reviewer")
        c = d["counts"]
        # u-garden's lead held: u-water and u-beds one edge, u-market, u-post, u-reply, u-long three edges
        self.assertEqual(c["fetched"], {"n": 6, "one_edge": 2, "farther": 4, "no_path": 0})
        self.assertEqual(c["opened"], {"n": 2, "held": 1, "not_held": 1})   # the helper's row under unknown: none
        self.assertEqual(c["by_log_alone"], {"n": 1, "nodes": 1, "citations": 1})
        self.assertEqual(c["held_twice"]["superseded_chars"], 50)           # C-001: 100 characters over 2 keys
        self.assertEqual(c["held_twice"]["current_chars"], 90)              # n:999's 50 and P5's 40
        self.assertEqual(c["corrected_again"], {"n": 1, "texts": 1, "rows": 2})
        out = json.dumps(d)
        for s in SEEDED + ["made-up fix"]:
            self.assertNotIn(s, out)

    def test_opened_seal_counts(self):
        self.sql(("UPDATE seal SET opened_at='2026-01-06T00:00:00Z' WHERE id='seal-v1'", ()))
        c = self.ok(["measure"])[0]["counts"]
        self.assertEqual(c["fetched"]["n"], 7)              # u-thanks now counts

    def test_failed_journal_line_counted(self):
        from store import journal
        rec_id = journal.record_call({"session": "s1", "kind": "sitting", "agent_id": None, "tool_use_id": "t",
                                      "agent_type": None, "command": "principal"}, home=self.h)
        self.assertTrue(rec_id)
        j = journal.journal(self.h)
        j.claim({"id": "f-1", "session": "s1", "state": "failed"})
        c = self.ok(["measure"])[0]["counts"]
        self.assertEqual(c["faults"]["journal_failed"], 1)
        self.assertEqual(c["faults"]["n"], 1)

    def test_kinds(self):
        for kind in ("comparer", "principal"):
            self.ok(["measure"], kind)
        for kind in ("answerer", "recorder", "bootstrap", None):
            self.refused(["measure"], kind, "measure")

    def test_counts_direct(self):
        c = core.open_store(self.h, "ro")
        try:
            got = measure.counts(c, self.h)
        finally:
            c.close()
        self.assertEqual(got["fetched"]["n"], 6)

    def test_usage(self):
        self.assertEqual(self.main(["measure", "extra"], "sitting")[0], 64)


class T4IntendDone(Base):
    def test_intend_done_done_again(self):
        d, n = self.ok(["intend", "weed the made-up beds"])
        self.assertEqual(n, 1)
        self.assertTrue(d["id"])
        d2, n = self.ok(["done", d["id"]])
        self.assertEqual((d2["id"], n), (d["id"], 1))
        self.refused(["done", d["id"]], "sitting")
        self.other_keys_kept()

    def test_done_by_other_session_refused(self):
        d, _ = self.ok(["intend", "made-up intent"])
        self.refused(["done", d["id"]], "sitting", session="s2")

    def test_kind_refused(self):
        self.refused(["intend", "x"], "answerer", "intend")
        d, _ = self.ok(["intend", "made-up intent"])
        self.refused(["done", d["id"]], "answerer", "done")
        self.refused(["intend", "x"], None)

    def test_usage(self):
        for argv in (["intend"], ["done"], ["intend", "a", "b"]):
            self.assertEqual(self.main(argv, "sitting")[0], 64, argv)


class T5Show(Base):
    def hold(self, nid, session="s1", key="w"):
        core.open_epoch(Actor(kind=None, session=session), "startup", home=self.h)
        c = core.open_store(self.h, "ro")
        try:
            epoch = core.current_epoch(c, session)
            seq = c.execute("SELECT max(seq) FROM txn").fetchone()[0]
        finally:
            c.close()
        self.sql(("INSERT INTO ledger(session, epoch, part, key, seq) VALUES(?, ?, 'C-001', ?, ?)",
                  (session, epoch, "%s:%d" % (key, self.ids[nid]), seq)))

    def test_lead_or_name_held_is_not_the_node_whole(self):
        """JUDGE S0-3 R4: a lead or a name held gets the node whole; only a `w:` key (a show confirmed) gets the
        stub."""
        for k in ("l", "n"):
            self.hold("u-water", key=k)
            d, _ = self.ok(["show", "u-water"])
            self.assertNotIn("held", d)
            self.assertEqual(d["node"]["id"], "u-water")

    def test_whole_passes_through(self):
        self.hold("u-water")
        d, n = self.ok(["show", "u-water"])
        self.assertTrue(d.get("held"))
        self.assertEqual(n, 1)                               # one `opened` write
        d, n = self.ok(["show", "--whole", "u-water"])          # the form `held` asks for
        self.assertNotIn("held", d)
        self.assertEqual(d["node"]["id"], "u-water")
        self.assertEqual(n, 1)
        d2, _ = self.ok(["show", "u-water", "--whole"])
        self.assertEqual(d2["node"]["id"], "u-water")
        self.other_keys_kept()

    def test_helper_unchanged(self):
        self.hold("u-water")
        d, _ = self.ok(["show", "u-water"], agent_id="helper-1")
        self.assertNotIn("held", d)                          # a helper never holds the main session's view
        d2, _ = self.ok(["show", "u-water", "--whole"], agent_id="helper-1")
        self.assertEqual(d, d2)

    def test_other_side_refused(self):
        self.refused(["show", "a-one", "--whole"], "sitting")


class T6SealReader(Base):
    def test_view_packet(self):
        q = self.file("q.txt", QUESTION)
        stub = K.Stub(answers=(ANSWER,))
        d, n = self.ok(["seal-turn", "reader", "--question", q, "--packet", "view"], runner=stub)
        self.assertEqual(n, 1)
        self.assertEqual(stub.runs(), 1)
        self.assertTrue(d["seal"] and d["turn"] and d["sha256"])
        out = json.dumps(d)
        for s in (QUESTION, "Verdict", "made-up beds"):
            self.assertNotIn(s, out)
        self.other_keys_kept()

    def test_walk_packet_with_anchor(self):
        q = self.file("q.txt", QUESTION)
        stub = K.Stub(answers=(ANSWER,))
        self.ok(["seal-turn", "reader", "--question", q, "--packet", "walk", "--anchor", "u-water"], "reviewer",
                runner=stub)

    def test_packet_file_refused(self):
        q = self.file("q.txt", QUESTION)
        pk = self.file("packet.txt", "a made-up packet")
        stub = K.Stub(answers=(ANSWER,))
        for packet in ("./packet.txt", pk):
            self.refused(["seal-turn", "reader", "--question", q, "--packet", packet], "sitting", runner=stub)
        self.assertEqual(stub.runs(), 0)

    def test_missing_question_file_refused(self):
        stub = K.Stub(answers=(ANSWER,))
        missing = os.path.join(self.tmp, "none.txt")
        err = self.refused(["seal-turn", "reader", "--question", missing, "--packet", "view"], "sitting",
                           "question file", runner=stub)
        self.assertNotIn(missing, err)
        bad = os.path.join(self.tmp, "bad.txt")
        with open(bad, "wb") as fh:
            fh.write(b"\xff\xfe\x00bad")
        self.refused(["seal-turn", "reader", "--question", bad, "--packet", "view"], "sitting", runner=stub)
        self.refused(["seal-turn", "reader", "--question", self.tmp, "--packet", "view"], "sitting", runner=stub)
        self.assertEqual(stub.runs(), 0)

    def test_kind_refused(self):
        q = self.file("q.txt", QUESTION)
        stub = K.Stub(answers=(ANSWER,))
        for kind in ("answerer", "prior", None):
            self.refused(["seal-turn", "reader", "--question", q, "--packet", "view"], kind, runner=stub)
        self.assertEqual(stub.runs(), 0)

    def test_prior_anchor_refused(self):
        stub = K.Stub(answers=(ANSWER,))
        self.refused(["seal-turn", "prior", "--question", "t-none", "--anchor", "u-water"], "sitting", "anchor",
                     runner=stub)

    def test_usage(self):
        self.assertEqual(self.main(["seal-turn", "reader", "--packet", "view"], "sitting")[0], 64)


class T7Bin(Base):
    """bin/principal with no gate record and no terminal: kind None, refused before any write."""

    def test_every_new_command_refused(self):
        tick = self.file("tick.json", T2Inbox.TICK)
        q = self.file("q.txt", QUESTION)
        before = K.txn_count(self.h)
        for args in (["project", "ordo", self.tmp], ["project", "explore", self.tmp], ["inbox", "add", tick],
                     ["measure"], ["intend", "made-up"], ["done", "i-none"],
                     ["seal-turn", "reader", "--question", q, "--packet", "view"], ["backup"], ["grade", "c1"],
                     ["switch", "check"], ["switch", "flip"], ["switch", "discard"], ["check"], ["board", "show"],
                     ["rows", "case"], ["drawn", "t1"], ["reading", "shares"], ["seal-own", "--give-up", "s1"],
                     ["admit", "--n", "1", "--from", q], ["switch", "keys"], ["done", "i-none", "--left"],
                     ["switch", "revs", "late", "--helper", "h1", "--node", "n1"],
                     ["inhand", "list"], ["progress", "status"], ["reach"], ["smoke"], ["ops", "lines"]):
            r = self.bin(*args)
            self.assertEqual(r.returncode, 4, (args, r.stderr))
            self.assertTrue(r.stderr.startswith(b"REFUSED"), r.stderr)
            self.assertIn(b"no kind", r.stderr)
            self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        self.assertEqual(K.txn_count(self.h), before)
        self.assertEqual(os.listdir(self.tmp), ["tick.json", "q.txt"] if os.listdir(self.tmp)[0] == "tick.json"
                         else ["q.txt", "tick.json"])
        self.other_keys_kept()

    def test_usage_exit(self):
        r = self.bin("project", "ordo")
        self.assertEqual(r.returncode, 64)

    def test_help_lists_new_commands(self):
        r = self.bin("--help")
        self.assertEqual(r.returncode, 0)
        for cmd in (b"project", b"inbox", b"measure", b"intend", b"done", b"seal-turn", b"switch", b"check", b"grade",
                    b"board", b"inhand", b"progress", b"reach", b"smoke", b"ops",
                    b"rows", b"drawn", b"reading", b"seal-own", b"admit"):
            self.assertIn(cmd, r.stdout)


if __name__ == "__main__":
    unittest.main()
