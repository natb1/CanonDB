"""Package J: the job board, work in hand and session records on tables. Made-up boards and lists only; temporary
homes (state.json holding other keys); no model. Each guard is gone round: another kind, a kindless actor,
bin/principal run as a subprocess with no gate record, a row of the other side through core.write."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import board as hboard  # noqa: E402
from store import board_rows, core, inhand_rows  # noqa: E402
from store.roles import Actor, Refused, Stale  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin", "principal")
T0, T1, T2 = "2030-01-02T03:04:05Z", "2030-01-02T04:00:00Z", "2030-01-02T05:00:00Z"
SIT = "s9"
PROJ = "p1"
META = {"cap_full": 2, "max_attempts": 3, "notebook": "doc:made-up/project:p1", "stamp": T0}


def job(batch, row, kind="seal", state="queued", sitting=SIT, **more):
    out = {"id": "%s-%s-%s-%s" % (sitting, batch, row, kind), "sitting": sitting, "batch": batch, "row": row,
           "kind": kind, "tier": "small", "state": state, "waits_on": [], "inputs": {}, "result": {},
           "attempts": 0, "created": T0, "updated": T0}
    out.update(more)
    return out


def board_dict(jobs, rev=4):
    return {"schema": hboard.SCHEMA, "rev": rev, "meta": dict(META, jobs=len(jobs)),
            "jobs": {j["id"]: j for j in jobs}}


FIVE = [job("b1", "r1"), job("b1", "r2", "fetch"), job("b1", "r3", "check"), job("b2", "r1"),
        job("b2", "r2", "record")]

INHAND = {"in_hand": [{"id": "w3", "text": "hand over the made-up garden notes", "at": T0, "session": "sa",
                       "handover": True},
                      {"id": "w1", "text": "sort the made-up letters", "at": T0, "session": "sa"}],
          "schedule": [{"id": "s2", "text": "bell check at nine", "at": T0}],
          "next": 4, "rev": 7, "jobs": {"bell-check": {"made": T0, "session": "sa"}}, "changed": T0}


def kindless():
    return Actor(kind=None, session="unknown", call=None, agent_id=None, terminal=False)


def hook_actor(session="sh"):
    return Actor(kind=None, session=session, call=None, agent_id=None, terminal=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        self.tmp = tempfile.mkdtemp(prefix="j-files-", dir=os.path.dirname(self.h))

    def file(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return p

    def ro(self):
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        return c

    def import_board(self, jobs=FIVE, rev=4):
        return board_rows.import_file(kit.actor("principal"), self.file("board.json", board_dict(jobs, rev)), SIT,
                                      home=self.h)

    def changes(self, seq):
        return self.ro().execute("SELECT tbl, key, op FROM change WHERE seq=? ORDER BY n", (seq,)).fetchall()


class T1RoundTrip(Base):
    def test_board_file_rows_export(self):
        n = kit.txn_count(self.h)
        ack = self.import_board()
        self.assertEqual(kit.txn_count(self.h), n + 1)
        self.assertEqual(ack["jobs"], 5)
        c = self.ro()
        self.assertEqual(board_rows.export(c, SIT), board_dict(FIVE))
        b = board_rows.load(c, SIT)
        self.assertEqual((b.rev, b.problems, sorted(b.jobs)), (4, [], sorted(j["id"] for j in FIVE)))
        self.assertEqual(c.execute("SELECT count(DISTINCT batch) FROM job WHERE sitting=?", (SIT,)).fetchone()[0], 2)
        self.assertEqual(c.execute("SELECT state, kind FROM job WHERE id=?", (FIVE[1]["id"],)).fetchone(),
                         ("queued", "fetch"))

    def test_board_import_twice_refused(self):
        self.import_board()
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            self.import_board()
        self.assertIn("already stands", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)

    def test_no_board_is_empty(self):
        b = board_rows.load(self.ro(), "nothing")
        self.assertEqual(b, hboard.Board(None, {}, 0, []))
        self.assertEqual(board_rows.export(self.ro(), "nothing"), {})

    def test_inhand_file_rows_export(self):
        n = kit.txn_count(self.h)
        inhand_rows.import_file(kit.actor("principal"), PROJ, self.file("inhand.json", INHAND), home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        c = self.ro()
        self.assertEqual(inhand_rows.export(c, PROJ), INHAND)
        self.assertEqual([e["id"] for e in inhand_rows.load(c, PROJ)["in_hand"]], ["w3", "w1"])   # the hand-over first
        self.assertEqual(c.execute("SELECT kind, session FROM inhand WHERE id=?", (inhand_rows.row_id(PROJ, "s2"),)).fetchone(), ("schedule", None))

    def test_inhand_import_refused_when_not_a_list_or_standing(self):
        with self.assertRaises(Refused):
            inhand_rows.import_file(kit.actor("principal"), PROJ, self.file("bad.json", {"in_hand": {}}), home=self.h)
        inhand_rows.import_file(kit.actor("principal"), PROJ, self.file("inhand.json", INHAND), home=self.h)
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused):
            inhand_rows.import_file(kit.actor("principal"), PROJ, self.file("inhand.json", INHAND), home=self.h)
        self.assertEqual(kit.txn_count(self.h), n)

    def test_no_inhand_is_empty(self):
        self.assertEqual(inhand_rows.load(self.ro(), PROJ), inhand_rows.hinhand.empty())


class T2Commit(Base):
    def new_board(self, old):
        jobs = {k: dict(v) for k, v in old.jobs.items()}
        gone = FIVE[4]["id"]
        del jobs[gone]
        jobs[FIVE[0]["id"]]["state"] = "claimed"
        jobs[FIVE[0]["id"]]["claimed_by"] = "coordinator"
        add = job("b2", "r3", "review")
        jobs[add["id"]] = add
        return hboard.Board(dict(old.meta), jobs, old.rev, []), gone, add["id"]

    def test_add_change_remove_one_txn(self):
        self.import_board()
        old = board_rows.load(self.ro(), SIT)
        new, gone, added = self.new_board(old)
        n = kit.txn_count(self.h)
        try:
            ack = board_rows.commit(kit.actor("coordinator"), old, new, T1, home=self.h, sitting=SIT)
        except Refused as e:
            self.fail(e)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        b = board_rows.load(self.ro(), SIT)
        self.assertEqual((b.rev, b.problems), (old.rev + 1, []))
        self.assertNotIn(gone, b.jobs)
        self.assertIn(added, b.jobs)
        self.assertEqual(b.jobs[FIVE[0]["id"]]["state"], "claimed")
        self.assertEqual((b.meta["jobs"], b.meta["stamp"]), (5, T1))
        self.assertEqual(board_rows.export(self.ro(), SIT), hboard.commit(old, new, T1))
        ops = {(tbl, op) for tbl, _, op in self.changes(ack["seq"])}
        self.assertEqual(ops, {("job", "ins"), ("job", "upd"), ("job", "del"), ("doc", "upd")})
        txn = self.ro().execute("SELECT kind, actor FROM txn WHERE seq=?", (ack["seq"],)).fetchone()
        self.assertEqual(txn, ("job", "coordinator"))

    def test_removed_job_history_kept(self):
        self.import_board()
        old = board_rows.load(self.ro(), SIT)
        new, gone, _ = self.new_board(old)
        ack = board_rows.commit(kit.actor("coordinator"), old, new, T1, home=self.h, sitting=SIT)
        c = self.ro()
        self.assertIsNone(c.execute("SELECT 1 FROM job WHERE id=?", (gone,)).fetchone())
        rows = c.execute("SELECT seq, op, old FROM change WHERE tbl='job' AND key=?",
                         (core._jdump({"id": gone}),)).fetchall()
        self.assertEqual([r[1] for r in rows], ["ins", "del"])
        self.assertEqual(rows[1][0], ack["seq"])
        self.assertEqual(json.loads(json.loads(rows[1][2])["body"])["id"], gone)

    def test_sitting_taken_from_jobs(self):
        self.import_board()
        old = board_rows.load(self.ro(), SIT)
        new, _, _ = self.new_board(old)
        board_rows.commit(kit.actor("checker"), old, new, T1, home=self.h)
        self.assertEqual(board_rows.load(self.ro(), SIT).rev, old.rev + 1)

    def test_first_board_from_nothing(self):
        old = board_rows.load(self.ro(), SIT)
        new = hboard.init(old, "doc:made-up/project:p1", T0)
        board_rows.commit(kit.actor("principal"), old, new, T0, home=self.h, sitting=SIT)
        b = board_rows.load(self.ro(), SIT)
        self.assertEqual((b.rev, b.jobs, b.problems), (1, {}, []))

    def test_stale_second_commit(self):
        self.import_board()
        a, b = board_rows.load(self.ro(), SIT), board_rows.load(self.ro(), SIT)
        na, _, _ = self.new_board(a)
        board_rows.commit(kit.actor("coordinator"), a, na, T1, home=self.h, sitting=SIT)
        after = board_rows.export(self.ro(), SIT)
        nb = hboard.Board(dict(b.meta), {k: dict(v, state="failed", reason="error") if k == FIVE[2]["id"] else v
                                          for k, v in b.jobs.items()}, b.rev, [])
        n = kit.txn_count(self.h)
        with self.assertRaises(Stale) as cm:
            board_rows.commit(kit.actor("coordinator"), b, nb, T2, home=self.h, sitting=SIT)
        self.assertEqual(cm.exception.code, 3)
        self.assertIn("at rev 5, read at rev 4", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(board_rows.export(self.ro(), SIT), after)

    def test_shape_problem_refused_at_import_and_commit(self):
        bad = board_dict(FIVE)
        bad["jobs"]["s9-b9-r9-seal"] = dict(FIVE[0])            # the key differs from the job's id
        bad["meta"]["jobs"] = 6
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            board_rows.import_file(kit.actor("principal"), self.file("bad.json", bad), SIT, home=self.h)
        self.assertIn("holds the job", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(board_rows.export(self.ro(), SIT), {})
        self.import_board()
        old = board_rows.load(self.ro(), SIT)
        jobs = dict(old.jobs)
        jobs["s9-b9-r9-seal"] = dict(FIVE[1])
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            board_rows.commit(kit.actor("coordinator"), old, hboard.Board(dict(old.meta), jobs, old.rev, []), T1,
                              home=self.h, sitting=SIT)
        self.assertIn("does not verify", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)

    def test_job_of_another_board_refused(self):
        self.import_board()
        other = "s8"
        old = board_rows.load(self.ro(), other)
        new = hboard.Board(dict(META, jobs=1), {FIVE[0]["id"]: FIVE[0]}, 0, [])
        with self.assertRaises(Refused) as cm:
            board_rows.commit(kit.actor("principal"), old, new, T1, home=self.h, sitting=other)
        self.assertIn("stands on the board of sitting s9", str(cm.exception))


class T3InHand(Base):
    def setUp(self):
        super().setUp()
        inhand_rows.import_file(kit.actor("principal"), PROJ, self.file("inhand.json", INHAND), home=self.h)

    def test_add_and_done_one_txn_done_seq_set(self):
        old = inhand_rows.load(self.ro(), PROJ)
        new = json.loads(json.dumps(old))
        eid = inhand_rows.hinhand.add(new, "fetch the made-up seed list", T1, session="sb")
        inhand_rows.hinhand.done(new, "w1")
        n = kit.txn_count(self.h)
        ack = inhand_rows.save(kit.actor("sitting"), PROJ, old, new, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        c = self.ro()
        got = inhand_rows.load(c, PROJ)
        self.assertEqual(got["rev"], 8)
        self.assertEqual([e["id"] for e in got["in_hand"]], ["w3", eid])
        self.assertEqual(c.execute("SELECT done_seq FROM inhand WHERE id=?", (inhand_rows.row_id(PROJ, "w1"),)).fetchone()[0], ack["seq"])
        self.assertIsNone(c.execute("SELECT done_seq FROM inhand WHERE id=?", (inhand_rows.row_id(PROJ, eid),)).fetchone()[0])

    def test_stale(self):
        a, b = inhand_rows.load(self.ro(), PROJ), inhand_rows.load(self.ro(), PROJ)
        na = json.loads(json.dumps(a))
        inhand_rows.hinhand.add(na, "one", T1)
        inhand_rows.save(kit.actor("checker"), PROJ, a, na, home=self.h)
        nb = json.loads(json.dumps(b))
        inhand_rows.hinhand.add(nb, "two", T1)
        n = kit.txn_count(self.h)
        with self.assertRaises(Stale) as cm:
            inhand_rows.save(kit.actor("coordinator"), PROJ, b, nb, home=self.h)
        self.assertEqual(cm.exception.code, 3)
        self.assertIn("at rev 8, read at rev 7", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertNotIn("two", [e["text"] for e in inhand_rows.load(self.ro(), PROJ)["in_hand"]])

    def test_not_a_list_refused(self):
        old = inhand_rows.load(self.ro(), PROJ)
        with self.assertRaises(Refused):
            inhand_rows.save(kit.actor("sitting"), PROJ, old, {"in_hand": "x", "schedule": []}, home=self.h)
        dup = json.loads(json.dumps(old))
        dup["schedule"].append(dict(dup["in_hand"][1]))
        with self.assertRaises(Refused) as cm:
            inhand_rows.save(kit.actor("sitting"), PROJ, old, dup, home=self.h)
        self.assertIn("stands twice", str(cm.exception))

    def test_kinds(self):
        old = inhand_rows.load(self.ro(), PROJ)
        new = json.loads(json.dumps(old))
        inhand_rows.hinhand.add(new, "x", T1)
        n = kit.txn_count(self.h)
        for a in (kit.actor("answerer"), kit.actor("recorder"), kit.actor("fetcher"), kindless(), hook_actor()):
            with self.assertRaises(Refused, msg=a.kind):
                inhand_rows.save(a, PROJ, old, new, home=self.h)
            with self.assertRaises(Refused, msg=a.kind):
                inhand_rows.import_file(a, PROJ, self.file("i.json", INHAND), home=self.h)
        self.assertEqual(kit.txn_count(self.h), n)


class T4Kinds(Base):
    def test_board_writers(self):
        self.import_board()
        old = board_rows.load(self.ro(), SIT)
        new, _, _ = T2Commit.new_board(self, old)
        n = kit.txn_count(self.h)
        for a in (kit.actor("answerer"), kit.actor("recorder"), kit.actor("fetcher"), kindless(), hook_actor()):
            with self.assertRaises(Refused, msg=a.kind) as cm:
                board_rows.commit(a, old, new, T1, home=self.h, sitting=SIT)
            self.assertIn("may not write job", str(cm.exception))
            with self.assertRaises(Refused, msg=a.kind):
                board_rows.import_file(a, self.file("b.json", board_dict(FIVE)), "s7", home=self.h)
        self.assertEqual(kit.txn_count(self.h), n)
        board_rows.commit(kit.actor("coordinator"), old, new, T1, home=self.h, sitting=SIT)
        self.assertEqual(kit.txn_count(self.h), n + 1)

    def test_session_writers(self):
        n = kit.txn_count(self.h)
        body = {"launches": [{"id": "h1", "kind": "general-purpose", "description": "made up", "at": T0}],
                "record": {"opened": T0}}
        ack = inhand_rows.session_put(kit.actor("sitting", "sa"), "sa", body, None, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        self.assertEqual(inhand_rows.session_get(self.ro(), "sa"), (body, ack["seq"]))
        recorded = Actor(kind=None, session="sa", call="c-made-up", agent_id=None, terminal=False)
        for a in (kit.actor("fetcher"), kit.actor("checker"), kit.actor("answerer"), kindless(), recorded,
                  Actor(kind=None, session="sa", call=None, agent_id="agent-1", terminal=False)):
            with self.assertRaises(Refused, msg=repr(a)):
                inhand_rows.session_put(a, "sa", body, ack["seq"], home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        ack2 = inhand_rows.session_put(hook_actor("sa"), "sa", dict(body, launches=[]), ack["seq"], home=self.h)
        ack3 = inhand_rows.session_put(kit.actor("coordinator"), "sa", body, ack2["seq"], home=self.h)
        self.assertEqual(inhand_rows.session_get(self.ro(), "sa")[1], ack3["seq"])

    def test_session_stale_and_shape(self):
        ack = inhand_rows.session_put(kit.actor("principal"), "sb", {"record": {}}, None, home=self.h)
        n = kit.txn_count(self.h)
        with self.assertRaises(Stale) as cm:
            inhand_rows.session_put(kit.actor("principal"), "sb", {"record": {"x": 1}}, ack["seq"] - 1, home=self.h)
        self.assertEqual(cm.exception.code, 3)
        with self.assertRaises(Refused):
            inhand_rows.session_put(kit.actor("principal"), "sb", {"record": {"x": 1}}, None, home=self.h)
        with self.assertRaises(Stale):
            inhand_rows.session_put(kit.actor("principal"), "sc", {}, 5, home=self.h)
        for bad in ([], {"launches": {}}, {"record": []}, {"other": 1}):
            with self.assertRaises(Refused):
                inhand_rows.session_put(kit.actor("principal"), "sd", bad, None, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(inhand_rows.session_get(self.ro(), "sb")[0], {"launches": [], "record": {}})

    def test_bin_principal_with_no_gate_record(self):
        self.import_board()
        n = kit.txn_count(self.h)
        env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
        env["PRINCIPAL_HOME"] = self.h
        for op in ({"op": "row", "table": "job", "key": {"id": "x"}, "fields": {"kind": "seal", "state": "queued",
                                                                                 "body": "{}"}},
                   {"op": "row", "table": "doc", "key": {"kind": "board", "id": SIT}, "fields": {"body": "{}"}}):
            w = subprocess.run([BIN, "write"], input=json.dumps({"ops": [op]}).encode(), stdin=None,
                               capture_output=True, env=env, timeout=60)
            self.assertEqual(w.returncode, 4, w.stderr)
            self.assertTrue(w.stderr.strip())
        code = ("import sys, json; sys.path.insert(0, %r)\n"
                "from store import roles, board_rows, inhand_rows, core\n"
                "a = roles.resolve_actor()\n"
                "c = core.open_store(mode='ro'); old = board_rows.load(c, %r); c.close()\n"
                "bad = 0\n"
                "for f in (lambda: board_rows.commit(a, old, old, %r, sitting=%r),\n"
                "          lambda: inhand_rows.save(a, 'p1', {'rev': 0}, {'in_hand': [], 'schedule': []}),\n"
                "          lambda: inhand_rows.session_put(a, 'unknown', {}, None)):\n"
                "    try:\n"
                "        f()\n"
                "    except roles.Refused as e:\n"
                "        sys.stderr.write(str(e) + '\\n'); bad += 1\n"
                "sys.exit(4 if bad == 3 else 0)\n") % (HERE, SIT, T1, SIT)
        r = subprocess.run([sys.executable, "-c", code], stdin=subprocess.DEVNULL, capture_output=True, env=env,
                           timeout=60)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(r.stderr.decode().count("an actor with no kind may not write"), 3)
        self.assertEqual(kit.txn_count(self.h), n)


class T5OtherSide(Base):
    def test_rows_through_write_refused(self):
        self.import_board()
        n = kit.txn_count(self.h)
        ops = [{"op": "row", "table": "job", "key": {"id": FIVE[0]["id"]}, "fields": {"state": "done"}, "if_seq": 0},
               {"op": "row", "table": "inhand", "key": {"id": "w9"}, "fields": {"kind": "in_hand", "body": "{}"}},
               {"op": "row", "table": "session", "key": {"id": "sx"}, "fields": {"body": "{}"}},
               {"op": "row", "table": "doc", "key": {"kind": "board", "id": SIT}, "fields": {"body": "{}"},
                "if_seq": 0},
               {"op": "row", "table": "doc", "key": {"kind": "inhand", "id": PROJ}, "fields": {"body": "{}"}}]
        for a in (kit.actor("principal"), kit.actor("coordinator")):
            for op in ops:
                with self.assertRaises(Refused, msg=(a.kind, op["table"])) as cm:
                    core.write([op], a, home=self.h)
                self.assertTrue("own path" in str(cm.exception) or "may not write" in str(cm.exception),
                                str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(board_rows.export(self.ro(), SIT), board_dict(FIVE))


class T6State(Base):
    def test_other_keys_untouched(self):
        before = core.read_state(self.h)
        self.import_board()
        old = board_rows.load(self.ro(), SIT)
        board_rows.commit(kit.actor("coordinator"), old, T2Commit.new_board(self, old)[0], T1, home=self.h,
                          sitting=SIT)
        inhand_rows.import_file(kit.actor("principal"), PROJ, self.file("inhand.json", INHAND), home=self.h)
        inhand_rows.session_put(kit.actor("sitting"), "sa", {}, None, home=self.h)
        after = core.read_state(self.h)
        self.assertEqual(after, before)
        for k, v in kit.OTHER_KEYS.items():
            self.assertEqual(after.get(k), v)

    def test_no_file_written(self):
        names = set(os.listdir(self.tmp))
        self.import_board()
        inhand_rows.session_put(kit.actor("sitting"), "sa", {}, None, home=self.h)
        self.assertEqual(set(os.listdir(self.tmp)), names | {"board.json"})


if __name__ == "__main__":
    unittest.main()
