"""Wave 3, package K: schema 3, the guarded tables, the log of writes, the new commands' kinds, seed_view.

Made-up data only; temporary homes (store_testkit.home); no model call. Each guard is tried by a caller that goes
round it (another kind, a kindless actor, bin/principal's code run as a subprocess with no gate record)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import record  # noqa: E402
from store import cli, core, journal, paths, rank, roles  # noqa: E402
from store.roles import Actor, Refused, StoreFail  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")
NEW_COMMANDS = {
    "project": {"sitting", "principal"},
    "inbox": {"sitting", "principal"},
    "measure": {"sitting", "comparer", "reviewer", "principal"},
    "intend": {"sitting", "anticipate", "dictate", "bootstrap", "ai-work", "principal"},
    "done": {"sitting", "anticipate", "dictate", "bootstrap", "ai-work", "principal"},
    "seal-turn-reader": {"sitting", "comparer", "reviewer", "principal"},
    # the switch
    "switch": {"sitting", "principal"},
    "backup": {"sitting", "principal"},
    "grade": {"sitting", "principal"},
    "check": {"sitting", "checker", "principal"},
    "board": {"sitting", "coordinator", "checker", "principal"},
    "inhand": {"sitting", "coordinator", "checker", "principal"},
    "progress": {"sitting", "principal"},
    "smoke": {"sitting", "principal"},
    "reach": {"sitting", "recorder", "principal"},
    "ops": {"sitting", "dictate", "anticipate", "bootstrap", "principal"},
}
SITTING = Actor(kind="sitting", session="s1", call=None, agent_id=None)
HELPER = Actor(kind="sitting", session="s1", call=None, agent_id="agent-7")
RECORDER = Actor(kind="recorder", session="s1", call=None, agent_id="agent-8")
SPEAKER = Actor(kind="dictate", session="s1", call=None, agent_id=None)      # a main session that writes side `user`


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        self.r = kit.seed(self.h)

    def q(self, sql, *a):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def raw(self, sql, *a):
        c = sqlite3.connect(paths.db(self.h))
        try:
            c.execute(sql, a)
            c.commit()
        finally:
            c.close()

    def node_seq(self, nid):
        return self.q("SELECT seq FROM node WHERE id=?", nid)[0][0]

    def cli_main(self, argv, kind="principal", stdin=None):
        """cli.main in process, as a call record of `kind`; returns (code, stdout, stderr)."""
        env = kit.call(self.h, kind)
        old = os.environ.get("PRINCIPAL_CALL")
        os.environ["PRINCIPAL_CALL"] = env["PRINCIPAL_CALL"]
        o, e = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e), \
                    mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin or b""))):
                code = cli.main(argv)
        finally:
            if old is None:
                os.environ.pop("PRINCIPAL_CALL", None)
            else:
                os.environ["PRINCIPAL_CALL"] = old
        return code, o.getvalue(), e.getvalue()

    def payload(self, ops):
        p = os.path.join(os.path.dirname(self.h), "ops-%d.json" % kit.txn_count(self.h))
        with open(p, "w") as fh:
            json.dump({"ops": ops}, fh)
        return p

    def open_subject(self, text="the beds this week", session="s1", closed=None):
        box = {}

        def apply(t):
            box["rid"] = t.c.execute("INSERT INTO subject(session, text, opened, closed) VALUES(?,?,?,?)",
                                     (session, text, core.now(), closed)).lastrowid
            t.rec("subject", {"rid": box["rid"]}, "ins", None, {"text": text})
        kit._attempt(self.h, "import", {"subject": text, "session": session}, apply)
        return box["rid"]

    def thesis_op(self, nid, text, ord_=5):
        return {"op": "thesis", "node": nid, "ord": ord_, "if_seq": self.node_seq(nid),
                "fields": {"title": "a made-up title", "text": text, "voice": "user", "state": "held", "assent": "none"}}


class T1Version(Base):
    def test_fresh_home_is_version_3_and_writes(self):
        self.assertEqual(paths.SCHEMA_VERSION, 3)
        self.assertEqual(core.OLDEST_RW, 3)
        self.assertEqual(self.q("SELECT v FROM meta WHERE k='schema_version'"), [("3",)])
        core.open_store(self.h, "rw").close()

    def test_version_2_refused_for_rw_read_still_opens(self):
        self.raw("UPDATE meta SET v='2' WHERE k='schema_version'")
        with self.assertRaises(StoreFail) as cm:
            core.open_store(self.h, "rw")
        self.assertIn("made before wave 3; no store holds data before S1: init a new home", str(cm.exception))
        n = kit.txn_count(self.h)                       # ro still reads
        with self.assertRaises(StoreFail):              # and a write goes nowhere
            core.write([self.thesis_op("alpha", "x")], kit.actor("principal"), home=self.h)
        self.assertEqual(kit.txn_count(self.h), n)

    def test_new_tables_and_checks(self):
        cols = {r[1] for r in self.q("PRAGMA table_info(inbox)")}
        self.assertIn("seq", cols)
        for tbl in ("job", "inhand", "session"):
            self.assertTrue(self.q("PRAGMA table_info(%s)" % tbl), tbl)
        self.assertEqual(self.q("SELECT kind FROM inbox WHERE artifact_id='art-1'"), [("verdict",)])

        def put(tbl, key, vals):
            return kit._attempt(self.h, "import", {"t": tbl, "k": key}, lambda t: t.put(tbl, key, vals))
        put("inbox", {"artifact_id": "art-2"}, {"kind": "tick", "body": "{}"})      # pass
        with self.assertRaises(Refused):                                               # free text kind: fail
            put("inbox", {"artifact_id": "art-3"}, {"kind": "word", "body": "a made-up word"})
        put("job", {"id": "j1"}, {"kind": "build", "state": "open", "body": "{}"})
        with self.assertRaises(Refused):
            put("job", {"id": "j2"}, {"kind": "build", "state": "open", "body": "not json"})
        for k in ("project", "inbox", "intend", "done", "job", "inhand", "session", "doc", "delivery", "opened"):
            kit._attempt(self.h, k, {"kind": k}, lambda t: t.put("intent", {"id": "i-" + k},
                                                                    {"session": "s1", "what": "made-up"}))
        with self.assertRaises(Refused):
            kit._attempt(self.h, "nosuchkind", {}, lambda t: t.put("intent", {"id": "i-x"},
                                                                    {"session": "s1", "what": "x"}))


class T2Forbidden(Base):
    TABLES = [("job", {"id": "j1"}), ("inhand", {"id": "h1"}), ("session", {"id": "s1"}),
              ("inbox", {"artifact_id": "art-9"}), ("subject", {"rid": 1}),
              ("log", {"subject": 1, "node": 1, "act": "cited", "actor": "x", "seal": ""}),
              ("ledger", {"session": "s1", "epoch": 0, "part": "A-001", "key": "k"}),
              ("projection", {"name": "ordo"})]

    def test_row_on_own_path_tables_refused_via_cli(self):
        for tbl, key in self.TABLES:
            n = kit.txn_count(self.h)
            p = self.payload([{"op": "row", "table": tbl, "key": key, "fields": {}}])
            code, out, err = self.cli_main(["write", "--from", p])
            self.assertEqual(code, 4, (tbl, err))
            self.assertIn(tbl, err)
            self.assertIn("own path", err)
            self.assertEqual(kit.txn_count(self.h), n)

    def test_doc_kinds_with_own_path_refused(self):
        for kind in sorted(core.DOC_OWN_PATH):
            p = self.payload([{"op": "row", "table": "doc", "key": {"kind": kind, "id": "d1"},
                               "fields": {"body": "{}"}}])
            code, _, err = self.cli_main(["write", "--from", p])
            self.assertEqual(code, 4, kind)
            self.assertIn("doc kind %s has its own path" % kind, err)

    def test_other_doc_kind_and_page_doc_pass(self):
        p = self.payload([{"op": "row", "table": "doc", "key": {"kind": "note", "id": "d1"}, "fields": {"body": "{}"}},
                          {"op": "row", "table": "page_doc", "key": {"name": "rule"}, "fields": {"body": "made-up"}}])
        code, out, err = self.cli_main(["write", "--from", p])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.q("SELECT count(*) FROM page_doc"), [(1,)])

    def test_other_kinds_and_direct_core_also_refused(self):
        """The wall holds for every kind, and for core.write called directly (no CLI)."""
        for kind in ("sitting", "import", "recorder"):
            with self.assertRaises(Refused) as cm:
                core.write([{"op": "row", "table": "job", "key": {"id": "j1"}, "fields": {}}],
                           kit.actor(kind), home=self.h)
            self.assertIn("job", str(cm.exception))
        with self.assertRaises(Refused):
            core.write([{"op": "row", "table": "doc", "key": {"kind": "progress", "id": "x", "owner": "principal"},
                         "fields": {}}], kit.actor("principal"), home=self.h)


class T3Log(Base):
    """A main session's write of the user's side is a dictation's: a sitting's is its recorder's, a helper."""

    def test_main_session_logs_written_and_cited(self):
        subj = self.open_subject()
        before = kit.log_rows(self.h)
        ack = core.write([self.thesis_op("alpha", "see [beta] and [trad], not [nosuch]")], SPEAKER, home=self.h)
        self.assertNotIn("log_failed", ack)
        got = {(s, n, a, side) for s, n, a, _, side, seal, _ in kit.log_rows(self.h)} - \
              {(s, n, a, side) for s, n, a, _, side, seal, _ in before}
        r = self.r
        self.assertEqual(got, {(subj, r["alpha"], "written", "user"), (subj, r["beta"], "cited", "user"),
                               (subj, r["trad"], "cited", "tradition")})
        self.assertEqual({row[5] for row in kit.log_rows(self.h)}, {""})
        self.assertEqual({row[6] for row in kit.log_rows(self.h)}, {ack["seq"]})
        self.assertFalse(self.q("SELECT 1 FROM change WHERE tbl='log'"))       # acts, not graph state

    def test_alias_followed_and_item_and_question_text(self):
        subj = self.open_subject()
        core.write([{"op": "row", "table": "alias", "key": {"old": "old-gamma"}, "fields": {"new": "gamma"}}],
                   kit.actor("principal"), home=self.h)
        core.write([{"op": "item", "node": "alpha", "kind": "note", "if_seq": self.node_seq("alpha"),
                     "fields": {"lead": "of [old-gamma]", "body": {"section": "thesis", "body": "and [beta]"}}}], SPEAKER, home=self.h)
        acts = {(n, a) for s, n, a, *_ in kit.log_rows(self.h) if s == subj}
        self.assertIn((self.r["gamma"], "cited"), acts)
        self.assertIn((self.r["beta"], "cited"), acts)
        core.write([{"op": "set", "node": "beta", "if_seq": self.node_seq("beta"),
                     "fields": {"question": "what of [gamma]?"}}], SPEAKER, home=self.h)
        acts = {(n, a) for s, n, a, *_ in kit.log_rows(self.h) if s == subj}
        self.assertIn((self.r["beta"], "written"), acts)

    def test_no_open_subject_goes_to_unknown(self):
        self.open_subject("an old subject", closed=core.now())
        core.write([self.thesis_op("alpha", "plain")], SPEAKER, home=self.h)
        unk = self.q("SELECT rid FROM subject WHERE session='s1' AND text='unknown'")
        self.assertEqual(len(unk), 1)
        self.assertEqual({r[0] for r in kit.log_rows(self.h)}, {unk[0][0]})
        core.write([self.thesis_op("beta", "plain", ord_=6)], SPEAKER, home=self.h)     # reused, not made twice
        self.assertEqual(len(self.q("SELECT rid FROM subject WHERE session='s1' AND text='unknown'")), 1)

    def test_a_recorder_s_write_is_logged_under_its_sitting_s_subject(self):
        subj = self.open_subject()
        ack = core.write([self.thesis_op("alpha", "see [beta]")], RECORDER, home=self.h)
        self.assertEqual({(r[0], r[1], r[2], r[3], r[6]) for r in kit.log_rows(self.h)},
                         {(subj, self.r["alpha"], "written", "recorder", ack["seq"]),
                          (subj, self.r["beta"], "cited", "recorder", ack["seq"])})
        c = sqlite3.connect(paths.db(self.h))
        self.addCleanup(c.close)
        self.assertEqual(rank.log_order(c, ("user",)), sorted([self.r["alpha"], self.r["beta"]]))

    def test_helper_and_unknown_session_log_nothing(self):
        self.open_subject()
        core.write([self.thesis_op("alpha", "see [beta]")], Actor(kind="dictate", session="s1", agent_id="agent-9"),
                   home=self.h)
        core.write([self.thesis_op("alpha", "see [beta]", ord_=7)],
                   Actor(kind="dictate", session="unknown"), home=self.h)
        self.assertEqual(kit.log_rows(self.h), [])
        self.assertEqual(self.q("SELECT count(*) FROM subject WHERE text='unknown'"), [(0,)])

    def test_log_failure_lands_the_write(self):
        self.open_subject()
        self.raw("DROP TABLE log")
        n = kit.txn_count(self.h)
        ack = core.write([self.thesis_op("alpha", "see [beta]")], SPEAKER, home=self.h)
        self.assertTrue(ack["ok"])
        self.assertEqual(ack["log_failed"], 2)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        self.assertEqual(self.q("SELECT text FROM thesis WHERE node=? AND ord=5", self.r["alpha"]),
                         [("see [beta]",)])

    def test_same_write_twice_one_row_per_key(self):
        self.open_subject()
        core.write([self.thesis_op("alpha", "see [beta]")], SPEAKER, home=self.h)
        first = kit.log_rows(self.h)
        core.write([self.thesis_op("alpha", "see [beta] again")], SPEAKER, home=self.h)
        self.assertEqual(kit.log_rows(self.h), first)          # same keys: no new row, seq of the first kept
        self.assertEqual(len(first), 2)

    def test_refused_write_logs_nothing(self):
        self.open_subject()
        with self.assertRaises(Refused):
            core.write([self.thesis_op("alpha", "see [beta]"), {"op": "row", "table": "job", "key": {"id": "j"}}],
                       SPEAKER, home=self.h)
        self.assertEqual(kit.log_rows(self.h), [])


class T4OneTxn(Base):
    def test_one_txn_row_per_write_call(self):
        self.open_subject()
        n = kit.txn_count(self.h)
        core.write([self.thesis_op("alpha", "see [beta]"), self.thesis_op("beta", "see [alpha]", ord_=3)],
                   SPEAKER, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        with self.assertRaises(Refused):                       # a refused call adds none
            core.write([{"op": "row", "table": "log", "key": {}}], SPEAKER, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)


WHO_NOW = "kind 'sitting' may not write %s; a recorder writes it: give the ops to a record job"


class TUserSide(Base):
    """A sitting has no right to write side `user` (CODE-C-DESIGN section 3): a recorder of its session writes there, and
    the sitting's main thread sends that write again, gives it up, and takes it back."""

    #: what a sitting wrote through `write` before the right went
    BEFORE = {"user", "line_round", "line", "page_doc", "case", "case_node", "intent", "doc", "owed", "report", "job"}

    def ops(self):
        """One of each op that writes the user's side, each as the store then stands."""
        def at(op, node, **more):
            return {"op": op, "node": node, "if_seq": self.node_seq(node), **more}
        yield {"op": "node", "id": "delta", "raiser": "alpha", "fields": {"question": "is delta so?"}}
        yield {"op": "node", "id": "eps", "root": True, "side": "user", "fields": {"question": "is eps so?"}}
        yield at("set", "beta", fields={"body": "reworded"})
        yield self.thesis_op("beta", "made-up words")
        yield {"op": "edge", "src": "beta", "if_seq": self.node_seq("beta"), "kind": "mention", "dst": "gamma",
               "fields": {"title": "a title"}}
        yield {"op": "unedge", "src": "beta", "if_seq": self.node_seq("beta"), "kind": "mention", "dst": "gamma"}
        yield at("item", "beta", kind="note", fields={"lead": "a note", "body": {"section": "thesis", "body": "y"}})
        yield at("application", "beta", fields={"name": "one", "what": "a made-up file", "standing": "derived"})
        yield {"op": "unedge", "src": "alpha", "if_seq": self.node_seq("alpha"), "kind": "term", "dst": "delta"}
        yield at("withdraw_node", "delta", reason="made up")

    def stands(self):
        return [self.q("SELECT count(*), max(seq) FROM %s" % t) for t in ("txn", "change", "node")]

    def body(self):
        return self.q("SELECT body FROM node WHERE id='beta'")[0][0]

    def set_op(self, body):
        return [{"op": "set", "node": "beta", "if_seq": self.node_seq("beta"), "fields": {"body": body}}]

    def left(self, body="held"):
        """The id of a recorder's write that a held lock kept out."""
        ops = self.set_op(body)
        c = sqlite3.connect(paths.db(self.h), isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        try:
            with mock.patch.object(paths, "busy_ms", lambda *a, **k: 50), self.assertRaises(StoreFail):
                core.write(ops, RECORDER, home=self.h)
        finally:
            c.execute("ROLLBACK")
            c.close()
        return journal.lines(home=self.h)[-1]["id"]

    def test_the_right_as_it_stands(self):
        self.assertEqual({k for k, v in roles.KINDS.items() if "user" in v["write"]},
                         {"recorder", "dictate", "anticipate", "principal", "import"})
        self.assertEqual(roles.KINDS["sitting"]["write"], self.BEFORE - {"user"})
        self.assertEqual(roles.KINDS["sitting"]["read"], {"user", "tradition"})

    def test_each_op_is_refused_a_sitting_and_lands_by_a_recorder(self):
        seen = set()
        for op in self.ops():
            seen.add(op["op"])
            was = self.stands()
            for who in (SITTING, HELPER):
                with self.subTest(op["op"], agent=who.agent_id), self.assertRaises(Refused) as cm:
                    core.write([op], who, home=self.h)
                side = "user or application" if op["op"] == "application" else "user"
                self.assertIn(WHO_NOW % side, str(cm.exception))
                self.assertEqual(self.stands(), was)
            self.assertTrue(core.write([op], RECORDER, home=self.h)["ok"])
        self.assertEqual(seen, set(core.OPS) - {"row", "owed", "close_owed", "place", "unplace"})

    def test_beside_a_row_of_its_own_nothing_lands(self):
        was = self.stands()
        with self.assertRaisesRegex(Refused, "a recorder writes it"):
            core.write([{"op": "row", "table": "line", "key": {"id": "L7"}, "fields": {"state": "open"}}] +
                       self.set_op("slipped in"), SITTING, home=self.h)
        self.assertEqual(self.stands(), was)

    def test_at_the_command_line(self):
        was = self.stands()
        code, out, err = self.cli_main(["write", "--from", self.payload(self.set_op("mine"))], "sitting")
        self.assertEqual((code, self.stands()), (4, was))
        self.assertIn("REFUSED " + WHO_NOW % "user", err)

    def test_the_words_are_no_other_kind_s(self):
        """Only a sitting has a recorder to give the ops to; and only of the user's side."""
        for kind, side in (("consult", "user"), ("comparer", "user"), (None, "user"), ("sitting", "ai"), ("sitting", "tradition")):
            with self.subTest(kind=kind, side=side), self.assertRaises(Refused) as cm:
                roles.require_write(Actor(kind=kind, session="s1"), side)
            self.assertNotIn("recorder", str(cm.exception))

    def test_nothing_it_wrote_is_left_with_no_writer(self):
        """Every right the sitting had is its own still or its recorder's; and what one printed write of the user's side
        holds together (a case's node, its row and its join) is one kind's whole."""
        mine, its = roles.KINDS["sitting"]["write"], roles.KINDS["recorder"]["write"]
        self.assertEqual(self.BEFORE - mine - its, set())
        self.assertLessEqual({"user", "case", "case_node"}, its)
        core.write(self.set_op("with its case") + [
            {"op": "row", "table": "case", "key": {"id": "c9"}, "fields": {"situation": "a made-up errand", "state": "open"}},
            {"op": "row", "table": "case_node", "key": {"case": "c9", "node": "beta"}, "fields": {}}], RECORDER, home=self.h)
        a = core.undo(self.q("SELECT max(seq) FROM txn")[0][0], SITTING, home=self.h)
        self.assertTrue(a["ok"])
        self.assertEqual(self.q('SELECT count(*) FROM "case" WHERE id=?', "c9"), [(0,)])

    def test_a_recorder_s_write_left_is_sent_again_by_no_other(self):
        aid = self.left()
        J = journal.journal(self.h)
        was, line = self.stands(), J.find(aid)[1]
        others = [HELPER] + [Actor(kind=k, session="s1") for k in roles.KINDS if k not in ("sitting", "recorder", "principal")]
        for who in others:
            with self.subTest(who.kind, agent=who.agent_id), self.assertRaisesRegex(Refused, "^resend-not-yours"):
                core.write(None, who, retry=aid, home=self.h)
        with self.assertRaisesRegex(Refused, "^resend-only"):
            core.write(self.set_op("the sitting's words"), SITTING, retry=aid, home=self.h)
        self.assertEqual((self.stands(), J.find(aid)[1]), (was, line))
        ack = core.write(None, SITTING, retry=aid, home=self.h)
        self.assertEqual((self.body(), self.q("SELECT actor, session FROM txn WHERE seq=?", ack["seq"])),
                         ("held", [("recorder", "s1")]))

    def test_one_left_can_be_given_up(self):
        aid = self.left()
        J = journal.journal(self.h)
        J.set(J.find(aid)[0], pid=1, pstart="0")               # its writer is gone
        self.assertEqual(core.withdraw(aid, "a made-up reason", SITTING, home=self.h)["withdrawn"], aid)
        self.assertEqual((journal.lines(home=self.h), self.body()), ([], None))

    def test_a_landed_one_is_taken_back(self):
        seq = core.write(self.set_op("written"), RECORDER, home=self.h)["seq"]
        with self.assertRaisesRegex(Refused, "a recorder writes it"):
            core.undo(seq, HELPER, home=self.h)
        self.assertEqual(self.body(), "written")
        back = core.undo(seq, SITTING, home=self.h)["seq"]
        self.assertEqual((self.body(), self.q("SELECT actor, undoes FROM txn WHERE seq=?", back)), (None, [("recorder", seq)]))
        core.undo(back, SITTING, home=self.h)
        self.assertEqual(self.body(), "written")

    def test_a_dictation_s_is_not(self):
        """The design's: a new write through the recorder, and the refusal says so."""
        seq = core.write(self.set_op("dictated"), SPEAKER, home=self.h)["seq"]
        with self.assertRaisesRegex(Refused, "a recorder writes it"):
            core.undo(seq, SITTING, home=self.h)
        core.write(self.set_op("mended"), RECORDER, home=self.h)
        self.assertEqual(self.body(), "mended")

    def test_at_files_nothing_changes(self):
        """What a sitting is told by each command that writes, with the right it had and without it, is one and the same."""
        own = {"op": "row", "table": "line", "key": {"id": "L7"}, "fields": {"state": "open"}}
        aid, seq = self.left(), self.q("SELECT max(seq) FROM txn")[0][0]
        calls = [["write", "--from", self.payload(self.set_op("x"))], ["write", "--from", self.payload([own])],
                 ["write", "--retry", aid], ["undo", str(seq)], ["show", "beta"], ["failed", "--all"], ["ops", "lines", "queue"]]
        record.set_made_up(self.h, "files")
        now = roles.KINDS["sitting"]
        was, told = self.stands(), []
        for rights in (now, {**now, "write": now["write"] | {"user"}}):
            with mock.patch.dict(roles.KINDS, sitting=rights):
                told.append([self.cli_main(argv, "sitting") for argv in calls])
        self.assertEqual(told[0], told[1])
        for code, _, err in told[0][:4]:
            self.assertEqual((code, err.split(":")[0]), (4, "REFUSED record-files"))
        self.assertEqual(self.stands(), was)


class T5Commands(Base):
    def test_allowed_kinds_pass(self):
        for name, kinds in NEW_COMMANDS.items():
            self.assertEqual(set(roles.COMMANDS[name]), kinds, name)
            for k in kinds:
                roles.require_command(kit.actor(k), name)

    def test_refused_kinds_named_exit_4(self):
        for name, kinds in NEW_COMMANDS.items():
            for k in ("answerer", "import", None, "questioner", "triager"):
                if k in kinds:
                    continue
                with self.assertRaises(Refused) as cm:
                    roles.require_command(Actor(kind=k, session="s1"), name)
                self.assertEqual(cm.exception.code, 4)
                self.assertIn(repr(k) if k else "an actor with no kind", str(cm.exception))
        for name in ("project", "inbox", "measure"):
            self.assertNotIn("import", roles.COMMANDS[name])

    def test_subprocess_with_no_gate_record_refused_before_any_write(self):
        """bin/principal's own actor resolution, run as a subprocess with no PRINCIPAL_CALL and no tty: kindless."""
        n = kit.txn_count(self.h)
        env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
        env["PRINCIPAL_HOME"] = self.h
        code = ("import sys; sys.path.insert(0, %r)\n"
                "from store import roles\n"
                "a = roles.resolve_actor()\n"
                "bad = 0\n"
                "for name in %r:\n"
                "    try:\n"
                "        roles.require_command(a, name)\n"
                "    except roles.Refused as e:\n"
                "        sys.stderr.write(str(e) + '\\n'); bad += 1\n"
                "sys.exit(4 if bad == %d else 0)\n") % (HERE, sorted(NEW_COMMANDS), len(NEW_COMMANDS))
        r = subprocess.run([sys.executable, "-c", code], stdin=subprocess.DEVNULL, capture_output=True, env=env,
                           timeout=60)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(r.stderr.decode().count("an actor with no kind may not run"), len(NEW_COMMANDS))
        w = subprocess.run([BIN, "write"], input=json.dumps({"ops": [self.thesis_op("alpha", "x")]}).encode(),
                           capture_output=True, env=env, timeout=60)
        self.assertEqual(w.returncode, 4, w.stderr)
        self.assertIn(b"no kind", w.stderr)
        self.assertEqual(kit.txn_count(self.h), n)


class T6State(unittest.TestCase):
    def test_other_keys_survive_init_and_write(self):
        h = kit.home(self)                                   # init, then two unrelated keys merged in
        kit.seed(h)
        core.write([{"op": "row", "table": "page_doc", "key": {"name": "n"}, "fields": {"body": "b"}}],
                   kit.actor("principal"), home=h)
        st = core.read_state(h)
        for k, v in kit.OTHER_KEYS.items():
            self.assertEqual(st.get(k), v)

    def test_init_twice_refused_keys_kept(self):
        h = kit.home(self)
        with self.assertRaises(Refused):
            core.init(h)
        self.assertEqual(core.read_state(h).get("unrelated_two"), "left alone")


class T7SeedView(unittest.TestCase):
    def test_seed_view_shape(self):
        h = kit.home(self)
        n = kit.txn_count(h)
        r = kit.seed_view(h)
        self.assertEqual(kit.txn_count(h), n + 1)
        c = sqlite3.connect(paths.db(h))
        try:
            users = c.execute("SELECT count(*) FROM node WHERE side='user'").fetchone()[0]
            self.assertEqual(users, 14)
            self.assertEqual(c.execute("SELECT count(*) FROM node WHERE side='user' AND root=1").fetchone()[0], 1)
            self.assertEqual({v for (v,) in c.execute("SELECT DISTINCT voice FROM thesis t JOIN node n "
                                                      "ON n.rid=t.node WHERE n.side='user'")},
                             {"user", "assent", "draft", "unmarked"})
            self.assertTrue(c.execute("SELECT 1 FROM thesis WHERE node=? AND length(text) > 4000",
                                      (r["u-long"],)).fetchone())
            self.assertEqual(c.execute("SELECT count(*) FROM node WHERE side='ai'").fetchone()[0], 3)
            self.assertEqual(c.execute("SELECT count(*) FROM edge WHERE kind='tradition'").fetchone()[0], 3)
            held = [json.loads(t) for (t,) in c.execute(
                "SELECT text FROM owed WHERE kind='report' AND closed IS NULL ORDER BY opened")]
            self.assertEqual([d["kind"] for d in held], ["held", "held", "held", "sample"])
            self.assertEqual({d["session"] for d in held[:3]}, {kit.VIEW_SESSION})
            self.assertTrue(held[0]["question"] and held[0]["class"])
            self.assertEqual(c.execute("SELECT count(*) FROM owed WHERE closed IS NOT NULL").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT count(*) FROM subject").fetchone()[0], 3)
            self.assertEqual(c.execute("SELECT opened_at FROM seal WHERE id='seal-v1'").fetchone(), (None,))
            acts = {a for (a,) in c.execute("SELECT DISTINCT act FROM log")}
            self.assertEqual(acts, {"cited", "written"})
        finally:
            c.close()
        self.assertEqual(sum(1 for row in kit.log_rows(h) if row[5] == "seal-v1"), 1)

    def test_seed_and_seed_view_together(self):
        h = kit.home(self)
        kit.seed(h)
        kit.seed_view(h)
        self.assertEqual(core.read_state(h).get("unrelated_one"), {"kept": True})


if __name__ == "__main__":
    unittest.main()
