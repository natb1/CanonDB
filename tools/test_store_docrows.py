"""Wave 3, package T: doc rows (progress, reach, smoke, conventions) and the intents of a batch (intend, done).

Made-up records only; temporary homes (store_testkit.home); no model call. Each guard is tried by a caller that goes
round it (another kind, a kindless actor, the `write` op `row` on table doc, bin/principal run directly)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import record  # noqa: E402
from store import cli, core, doc_rows, journal, paths  # noqa: E402
from store.roles import Actor, Refused, Stale  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")
SITTING = kit.actor("sitting", "s1")
PRINCIPAL = kit.actor("principal", "terminal")
RECORDER = kit.actor("recorder", "s1")
KINDLESS = Actor(kind=None, session="unknown")

SID = "s209901010101"
PROGRESS = {"sitting": SID, "rev": 2, "steps": {
    "agents": {"state": "done", "at": "2099-01-01T01:02:03Z", "session": "s-made-up"},
    "card": {"state": "blocked", "at": "2099-01-01T01:03:00Z", "session": "s-made-up", "reason": "a made-up stop"}}}
READINGS = {"readings": [
    {"key": "k-one", "question": "a made-up question?", "word": "lantern", "part": "body", "hash": "0" * 8,
     "verdict": "in reach", "by": "tester", "reason": "a made-up reason.", "at": "2099-01-01T00:00:00Z"}]}
SMOKE = {"records": {"d" * 64: {"result": "passed", "at": "2099-01-01T00:00:00Z", "key": {"harness": "0.0"}}}}
CONVENTIONS_TEXT = "Made-up conventions.\nOne line per rule; nothing of anyone's life.\n"
BODIES = {("progress", SID): PROGRESS, ("reach", "readings"): READINGS, ("smoke", "main"): SMOKE,
          ("conventions", "sitting"): {"text": CONVENTIONS_TEXT}}


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)

    def conn(self):
        return core.open_store(self.h, "ro")

    def get(self, kind, id):
        c = self.conn()
        try:
            return doc_rows.get(c, kind, id)
        finally:
            c.close()

    def doc_count(self):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute("SELECT count(*) FROM doc").fetchone()[0]
        finally:
            c.close()

    def file(self, name, data):
        p = os.path.join(os.path.dirname(self.h), name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return p

    def cli_main(self, argv, kind, stdin=None):
        env = kit.call(self.h, kind)
        old = os.environ.get("PRINCIPAL_CALL")
        os.environ["PRINCIPAL_CALL"] = env["PRINCIPAL_CALL"]
        o, e = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
                code = cli.main(argv)
        finally:
            if old is None:
                os.environ.pop("PRINCIPAL_CALL", None)
            else:
                os.environ["PRINCIPAL_CALL"] = old
        return code, o.getvalue(), e.getvalue()


class T1RoundTrip(Base):
    def test_each_kind_file_import_export(self):
        for (kind, id), body in BODIES.items():
            with self.subTest(kind=kind):
                if kind == "conventions":
                    p, who = self.file("conventions.md", CONVENTIONS_TEXT), PRINCIPAL
                else:
                    p, who = self.file(kind + ".json", body), SITTING
                n = kit.txn_count(self.h)
                ack = doc_rows.import_file(who, kind, id, p, home=self.h)
                self.assertEqual(kit.txn_count(self.h), n + 1)
                c = self.conn()
                try:
                    self.assertEqual(doc_rows.export(c, kind, id), body)
                    self.assertEqual(doc_rows.get(c, kind, id), (body, ack["seq"]))
                finally:
                    c.close()

    def test_import_refused_when_the_row_stands(self):
        p = self.file("p.json", PROGRESS)
        doc_rows.import_file(SITTING, "progress", SID, p, home=self.h)
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            doc_rows.import_file(SITTING, "progress", SID, p, home=self.h)
        self.assertIn("already stands", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)

    def test_export_of_nothing_refused(self):
        c = self.conn()
        try:
            self.assertIsNone(doc_rows.get(c, "smoke", "main"))
            with self.assertRaises(Refused):
                doc_rows.export(c, "smoke", "main")
        finally:
            c.close()


class T2Guard(Base):
    def test_put_new_then_at_seq_lands_one_txn_each(self):
        n = kit.txn_count(self.h)
        a = doc_rows.put(SITTING, "smoke", "main", SMOKE, None, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        new = {"records": {}}
        b = doc_rows.put(SITTING, "smoke", "main", new, a["seq"], home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 2)
        self.assertEqual(self.get("smoke", "main"), (new, b["seq"]))
        c = sqlite3.connect(paths.db(self.h))
        try:
            self.assertEqual(c.execute("SELECT kind FROM txn WHERE seq=?", (b["seq"],)).fetchone()[0], "doc")
            self.assertEqual(c.execute("SELECT owner, rev FROM doc").fetchone(), (core.DEFAULT_OWNER, 2))
        finally:
            c.close()

    def test_stale_if_seq_exit_3_nothing_lands(self):
        a = doc_rows.put(SITTING, "smoke", "main", SMOKE, None, home=self.h)
        n = kit.txn_count(self.h)
        for bad in (a["seq"] - 1, None):
            with self.assertRaises(Stale) as cm:
                doc_rows.put(SITTING, "smoke", "main", {"records": {}}, bad, home=self.h)
            self.assertEqual(cm.exception.code, 3)
            self.assertIn(f"at seq {a['seq']}", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(self.get("smoke", "main"), (SMOKE, a["seq"]))

    def test_new_row_with_if_seq_refused(self):
        with self.assertRaises(Refused) as cm:
            doc_rows.put(SITTING, "smoke", "main", SMOKE, 1, home=self.h)
        self.assertEqual(cm.exception.code, 4)
        self.assertIn("names no if_seq", str(cm.exception))
        self.assertEqual(self.doc_count(), 0)


class T2Retry(Base):
    def lines(self):
        return [(r["id"], r["state"]) for r in journal.lines(home=self.h)]

    def test_a_stale_write_tried_again_takes_over_its_line(self):
        a = doc_rows.put(SITTING, "smoke", "main", SMOKE, None, home=self.h)
        with self.assertRaises(Stale):
            doc_rows.put(SITTING, "smoke", "main", {"records": {}}, None, home=self.h, client_id="amadeup00001")
        self.assertEqual(self.lines(), [("amadeup00001", "stale")])
        b = doc_rows.put(SITTING, "smoke", "main", {"records": {}}, a["seq"], home=self.h, retry="amadeup00001")
        self.assertEqual(b["client_id"], "amadeup00001")
        self.assertEqual(self.lines(), [])
        self.assertEqual(self.get("smoke", "main"), ({"records": {}}, b["seq"]))


class T3Checker(Base):
    def test_the_copy_checked_is_read_as_a_file_wherever_the_record_is(self):
        for word in ("store", "files"):
            for carried in (None, {}):
                record.set_made_up(self.h, word, carried=carried)
                for (kind, id), body in BODIES.items():
                    with self.subTest(record=word, carried=carried, kind=kind):
                        doc_rows.check(kind, id, body)

    def test_malformed_progress_refused_with_reason(self):
        for body, why in (({"sitting": SID, "steps": []}, "is not a record of the opening's progress"),
                          ({"sitting": "s-other", "rev": 0, "steps": {}}, "record of sitting 's-other'"),
                          (["not", "an", "object"], "is a JSON object")):
            with self.subTest(why=why):
                with self.assertRaises(Refused) as cm:
                    doc_rows.put(SITTING, "progress", SID, body, None, home=self.h)
                self.assertIn(why, str(cm.exception))
        self.assertEqual(self.doc_count(), 0)
        doc_rows.put(SITTING, "progress", SID, PROGRESS, None, home=self.h)
        self.assertEqual(self.doc_count(), 1)

    def test_malformed_reach_smoke_conventions_refused(self):
        cases = (("reach", "readings", {"readings": [{"no": "key"}]}, SITTING, "no list of readings"),
                 ("reach", "readings", {"rows": []}, SITTING, "cannot be read as readings"),
                 ("smoke", "main", {"records": []}, SITTING, "not a record of smoke checks"),
                 ("conventions", "sitting", {"text": 5}, PRINCIPAL, "conventions body"))
        for kind, id, body, who, why in cases:
            with self.subTest(kind=kind, why=why):
                with self.assertRaises(Refused) as cm:
                    doc_rows.put(who, kind, id, body, None, home=self.h)
                self.assertIn(why, str(cm.exception))
                self.assertNotIn("doc-check-", str(cm.exception))   # the temp path is not named
        self.assertEqual(self.doc_count(), 0)

    def test_other_kind_and_wrong_id_refused(self):
        for kind, id in (("board", "x"), ("page_doc", "x"), ("smoke", "other"), ("reach", "main"),
                         ("progress", "two words")):
            with self.subTest(kind=kind, id=id):
                with self.assertRaises(Refused):
                    doc_rows.put(kit.actor("principal"), kind, id, {"records": {}}, None, home=self.h)
        self.assertEqual(self.doc_count(), 0)


class T4Writers(Base):
    def test_conventions_principal_only(self):
        body = {"text": CONVENTIONS_TEXT}
        for who in (SITTING, RECORDER, Actor(kind="principal", session="s1", terminal=False)):
            with self.subTest(who=who.kind, terminal=who.terminal):
                with self.assertRaises(Refused) as cm:
                    doc_rows.put(who, "conventions", "sitting", body, None, home=self.h)
                self.assertIn("conventions", str(cm.exception))
        self.assertEqual(self.doc_count(), 0)
        doc_rows.put(PRINCIPAL, "conventions", "sitting", body, None, home=self.h)
        self.assertEqual(self.get("conventions", "sitting")[0], body)

    def test_progress_by_other_kinds_refused(self):
        for who in (kit.actor("answerer"), RECORDER, KINDLESS, kit.actor("import")):
            with self.subTest(who=who.kind):
                with self.assertRaises(Refused) as cm:
                    doc_rows.put(who, "progress", SID, PROGRESS, None, home=self.h)
                self.assertIn("doc kind progress", str(cm.exception))
                self.assertEqual(cm.exception.code, 4)
        self.assertEqual(self.doc_count(), 0)

    def test_reach_by_recorder_lands_smoke_by_recorder_refused(self):
        doc_rows.put(RECORDER, "reach", "readings", READINGS, None, home=self.h)
        with self.assertRaises(Refused):
            doc_rows.put(RECORDER, "smoke", "main", SMOKE, None, home=self.h)
        self.assertEqual(self.doc_count(), 1)

    def test_carry_brings_what_stands_in_files_and_no_conventions(self):
        carry = kit.actor("carry")
        for (kind, id), body in BODIES.items():
            with self.subTest(kind=kind):
                if kind == "conventions":
                    with self.assertRaises(Refused):
                        doc_rows.put(carry, kind, id, body, None, home=self.h)
                else:
                    doc_rows.put(carry, kind, id, body, None, home=self.h)
                    self.assertEqual(self.get(kind, id)[0], body)
        self.assertEqual(self.doc_count(), 3)

    def test_the_kinds_ids_and_the_other_writers_stand(self):
        self.assertEqual(doc_rows.KINDS, ("progress", "reach", "smoke", "conventions"))
        self.assertEqual(doc_rows.FIXED_ID, {"reach": "readings", "smoke": "main", "conventions": "sitting"})
        self.assertEqual({k: set(v) - {"carry"} for k, v in doc_rows.WRITERS.items()}, {
            "progress": {"sitting", "principal"}, "smoke": {"sitting", "principal"},
            "reach": {"sitting", "recorder", "principal"}, "conventions": {"principal"}})

    def test_write_row_op_round_this_module_refused(self):
        ops = {"ops": [{"op": "row", "table": "doc", "key": {"kind": "progress", "id": SID},
                        "fields": {"body": json.dumps(PROGRESS)}}]}
        p = self.file("ops.json", ops)
        n = kit.txn_count(self.h)
        for kind in ("sitting", "principal"):
            with self.subTest(kind=kind):
                code, out, err = self.cli_main(["write", "--from", p], kind)
                self.assertEqual(code, 4, err)
                self.assertTrue(err.strip())
        env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
        env["PRINCIPAL_HOME"] = self.h
        w = subprocess.run([BIN, "write"], input=json.dumps(ops).encode(), stdin=None, capture_output=True,
                           env=env, timeout=60)
        self.assertEqual(w.returncode, 4, w.stderr)
        self.assertIn(b"no kind", w.stderr)
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(self.doc_count(), 0)


class T5Intents(Base):
    def open(self, session):
        c = self.conn()
        try:
            return doc_rows.open_intents(c, session)
        finally:
            c.close()

    def test_intend_then_done(self):
        n = kit.txn_count(self.h)
        a = doc_rows.intend(SITTING, "file the made-up rows at the batch point", home=self.h)
        self.assertRegex(a["id"], r"^i[0-9a-f]{12}$")
        self.assertEqual(kit.txn_count(self.h), n + 1)
        self.assertEqual(self.open("s1"), [{"id": a["id"], "what": "file the made-up rows at the batch point",
                                             "seq": a["seq"]}])
        self.assertEqual(self.open("s2"), [])
        d = doc_rows.done(SITTING, a["id"], home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 2)
        self.assertEqual(self.open("s1"), [])
        c = sqlite3.connect(paths.db(self.h))
        try:
            self.assertEqual(c.execute("SELECT done_seq FROM intent").fetchone()[0], d["seq"])
            self.assertEqual([r[0] for r in c.execute("SELECT kind FROM txn WHERE seq>?", (n,))], ["intend", "done"])
        finally:
            c.close()

    def test_what_bounds(self):
        doc_rows.intend(SITTING, "x" * 200, home=self.h)
        n = kit.txn_count(self.h)
        for what in ("x" * 201, "two\nlines", "", "   "):
            with self.subTest(what=what[:10]):
                with self.assertRaises(Refused):
                    doc_rows.intend(SITTING, what, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n)

    def test_done_twice_other_session_unknown_refused(self):
        a = doc_rows.intend(SITTING, "one made-up thing", home=self.h)
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            doc_rows.done(kit.actor("sitting", "s2"), a["id"], home=self.h)
        self.assertIn("of session s1, not s2", str(cm.exception))
        with self.assertRaises(Refused) as cm:
            doc_rows.done(SITTING, "i000000000000", home=self.h)
        self.assertIn("no intent", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        doc_rows.done(SITTING, a["id"], home=self.h)
        with self.assertRaises(Refused) as cm:
            doc_rows.done(SITTING, a["id"], home=self.h)
        self.assertIn("was done at seq", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n + 1)

    def test_intend_by_other_kinds_refused(self):
        a = doc_rows.intend(SITTING, "one made-up thing", home=self.h)
        n = kit.txn_count(self.h)
        for who in (kit.actor("answerer"), KINDLESS, RECORDER):
            with self.subTest(who=who.kind):
                with self.assertRaises(Refused) as cm:
                    doc_rows.intend(who, "a made-up aim", home=self.h)
                self.assertIn("may not run intend", str(cm.exception))
                with self.assertRaises(Refused):
                    doc_rows.done(who, a["id"], home=self.h)
        self.assertEqual(kit.txn_count(self.h), n)


class T5Left(Base):
    """`done ID --left`: an intent another session left open, closed by a sitting or the principal."""
    WHAT = "words of a made-up aim of the other side"

    def setUp(self):
        super().setUp()
        self.id = doc_rows.intend(kit.actor("ai-work", "s-gone"), self.WHAT, home=self.h)["id"]

    def age(self, hours):
        """Every write so far made `hours` old."""
        at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - hours * 3600)) + ".000Z"
        c = core.open_store(self.h, "rw")
        c.execute("UPDATE txn SET at=?", (at,))
        c.close()

    def called(self, session, hours):
        at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - hours * 3600)) + ".000Z"
        journal.record_call({"session": session, "kind": "ai-work", "command": "principal", "at": at}, home=self.h)

    def refused(self, actor, word, id=None, left=True):
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            doc_rows.done(actor, id or self.id, home=self.h, left=left)
        self.assertIn(word, str(cm.exception))
        self.assertNotIn(self.WHAT, str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        return str(cm.exception)

    def test_refused_while_the_session_wrote_within_12_hours(self):
        self.refused(SITTING, "intent-live: ")
        self.age(11.9)
        self.refused(SITTING, "intent-live: ")
        self.age(12.1)
        got = doc_rows.done(SITTING, self.id, home=self.h, left=True)
        self.assertEqual(got, {"ok": True, "id": self.id, "seq": got["seq"]})
        c = self.conn()
        self.addCleanup(c.close)
        self.assertEqual(c.execute("SELECT done_seq FROM intent WHERE id=?", (self.id,)).fetchone()[0], got["seq"])

    def test_refused_while_a_call_of_the_session_is_recorded_within_12_hours(self):
        self.age(20)
        self.called("s-gone", 11.9)
        self.refused(SITTING, "intent-live: ")

    def test_another_sessions_acts_and_an_old_call_hold_nothing(self):
        self.age(20)
        doc_rows.intend(kit.actor("sitting", "s-other"), "a made-up aim", home=self.h)
        self.called("s-gone", 12.1)
        self.called("s-other", 0)
        self.assertTrue(doc_rows.done(SITTING, self.id, home=self.h, left=True)["ok"])

    def test_a_call_record_that_cannot_be_read_closes_nothing(self):
        self.age(20)
        p = paths.calls_bin(self.h)
        os.rename(p, p + ".kept")
        os.mkdir(p)
        self.refused(SITTING, "cannot be told")

    def test_not_left_for_ones_own_and_plain_done_still_closes_it(self):
        own = doc_rows.intend(SITTING, "a made-up aim", home=self.h)["id"]
        self.age(20)
        self.refused(SITTING, "not-left: ", id=own)
        self.assertTrue(doc_rows.done(SITTING, own, home=self.h)["ok"])

    def test_without_left_another_sessions_stays_refused(self):
        self.age(20)
        self.refused(SITTING, "of session s-gone, not s1", left=False)

    def test_one_done_or_unknown_is_refused_and_so_are_the_other_kinds(self):
        self.age(20)
        self.refused(kit.actor("ai-work", "s9"), "may not run done-left")
        self.refused(SITTING, "no intent", id="i000000000000")
        doc_rows.done(kit.actor("principal", "s2"), self.id, home=self.h, left=True)
        self.refused(SITTING, "was done at seq")

    def test_the_words_are_in_no_output_of_the_command(self):
        for hours, want in ((1, 4), (20, 0)):
            self.age(hours)
            code, out, err = self.cli_main(["done", self.id, "--left"], "sitting")
            self.assertEqual(code, want, err)
            self.assertNotIn("made-up aim", out + err)
            if not want:
                self.assertEqual(set(json.loads(out)) - {"actor"}, {"ok", "id", "seq"})
        with open(paths.journal_bin(self.h), "rb") as fh:
            self.assertNotIn(b"made-up aim", fh.read())


class T6State(Base):
    def test_other_keys_untouched(self):
        before = core.read_state(self.h)
        doc_rows.put(SITTING, "progress", SID, PROGRESS, None, home=self.h)
        a = doc_rows.intend(SITTING, "one made-up thing", home=self.h)
        doc_rows.done(SITTING, a["id"], home=self.h)
        st = core.read_state(self.h)
        self.assertEqual(st, before)
        for k, v in kit.OTHER_KEYS.items():
            self.assertEqual(st.get(k), v)


if __name__ == "__main__":
    unittest.main()
