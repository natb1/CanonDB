"""Tests of the first import's local records and past rounds (build8 S1REST-DESIGN §1, §4, §5; items 44, 45).

A made-up home of the measured shapes (REVIEW M-c to M-f): two projects' `$STATE`, launches under the brief, an
open sitting and a closed one under a served root, with seals, answers, grades, notes, rows files, line files and
blind draws. Temporary PRINCIPAL_HOME only; made-up data only; no model, no MCP tool.

Run: cd tools && python3 -m unittest test_store_s1local"""
import hashlib
import json
import os
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_store_first_import import BIN, RECORD, RUNNER, RUNNER_SHIPPED, Base  # noqa: E402

from hypo import atomic, board as hboard, inhand as hinhand  # noqa: E402
from store import core, first_import, paths, s1local, turns  # noqa: E402
from store.roles import Actor, Refused  # noqa: E402

MARK = "ZQXMARK"
SEALMARK = "ZQXSEALBODY"
NOW = "2026-12-01T10:00:00Z"


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


class Local(Base):
    def setUp(self):
        super().setUp()
        self.served = os.path.join(self.tmp, "served")
        self.scr = os.path.join(self.served, "sittings", "s1")
        self.closed = os.path.join(self.served, "sittings", "s0")
        self.stA = os.path.join(self.tmp, "stateA")
        self.stB = os.path.join(self.tmp, "stateB")
        for d in (self.scr, self.closed, self.stA, self.stB):
            os.makedirs(d)
        self.jobs = []
        self.build()

    # -- the made-up home
    def put(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def job(self, kind, row, inputs, result, sitting="s1"):
        jid = hboard.job_id(sitting, "b1", row, kind)
        self.jobs.append((jid, {"id": jid, "sitting": sitting, "batch": "b1", "row": row, "kind": kind,
                                "tier": "small", "inputs": inputs}, result))
        return jid

    def write_board(self):
        b = hboard.init(hboard.Board(None, {}, 0, []), "nb", NOW)
        b, _ = hboard.add(b, [g for _, g, _ in self.jobs], NOW)
        for jid, _, res in self.jobs:
            b = hboard.claim(b, jid, "c1", NOW)
            b = hboard.done(b, jid, "c1", res, NOW)
        content = hboard.commit(hboard.Board(None, {}, 0, []), b, NOW)
        self.write(os.path.join(self.stA, "board.json"), content)

    def build(self):
        s = self.scr
        # the speaker's seal and its answer, graded by a job; a note with the mark
        self.put(os.path.join(s, "sealed", "review-a.md"), "the speaker's seal " + SEALMARK)
        self.put(os.path.join(s, "answers", "review-a.md"), "answer a " + MARK)
        self.put(os.path.join(s, "coordinator", "replies", "g1.md"), "diverges\nreason\nstatus: ok\n")
        self.job("grade", "1", {"sealed": os.path.join(s, "sealed", "review-a.md"),
                                "answer": os.path.join(s, "answers", "review-a.md")},
                 {"reply": os.path.join(s, "coordinator", "replies", "g1.md")})
        self.put(os.path.join(s, "predictions", "s1-review-a.txt"),
                 "prediction s1-review-a by speaker of a review, graded diverges, direction other: x "
                 "sealed prediction (Claude's, not the user's position) " + SEALMARK)
        # a clean reader's seal (a job), answered (a numbered answer), graded twice (a redraw)
        rep = self.put(os.path.join(s, "coordinator", "replies", "seal1.md"), "a clean seal " + SEALMARK)
        self.seal_job = self.job("seal", "2", {"question": os.path.join(s, "questions", "3.md")},
                                 {"reply": rep, "fingerprint": sha(open(rep, "rb").read())})
        self.put(os.path.join(s, "questions", "3.md"), "q")
        self.put(os.path.join(s, "answers", "3.md"), "answer three")
        for row, g in (("3", "agrees"), ("4", "verdict only")):
            self.put(os.path.join(s, "coordinator", "replies", "g%s.md" % row), "%s\nr\nstatus: ok\n" % g)
            self.job("grade", row, {"sealed": rep, "answer": os.path.join(s, "answers", "3.md")},
                     {"reply": os.path.join(s, "coordinator", "replies", "g%s.md" % row)})
        # an aporia seal, unanswered
        self.put(os.path.join(s, "sealed", "aporia-b.md"), "aporia " + SEALMARK)
        # rows: one landed by a record job, one open
        self.put(os.path.join(s, "rows", "r1.json"), json.dumps([{"node": "n", "payload": {}, "op_id": "o"}]))
        self.put(os.path.join(s, "rows", "r2.json"), json.dumps([{"node": "n", "payload": {"m": MARK},
                                                                   "op_id": "p"}]))
        self.put(os.path.join(s, "rows", "r2.err"), MARK)
        self.job("record", "5", {"rows": os.path.join(s, "rows", "r1.json"), "notebook": "nb"}, {"reply": "ok"})
        # speaker: progress (absent), unwritten notes, saves
        self.put(os.path.join(s, "speaker", "unwritten", "requirement-x.md"), "req " + MARK)
        self.put(os.path.join(s, "speaker", "unwritten", "note-y.md"), "note " + MARK)
        self.put(os.path.join(s, "speaker", "ordo", "current.json"), "{}")
        # lines: lead and place, held, a drawn dir, a draws dir with one answerer draw
        rnd = os.path.join(s, "lines", "l1", "1")
        self.write(os.path.join(rnd, "lead.json"), {"lead": MARK})
        self.write(os.path.join(rnd, "place.json"), {"place": 1})
        self.put(os.path.join(rnd, "question.md"), "q")
        self.put(os.path.join(s, "lines", "l1", "held", "x.json"), "{}")
        self.put(os.path.join(s, "lines", "l1", "drawn-1", "manifest.json"), "{}")
        self.draws(rnd)
        for top in ("tabs", "outlines", "check", "tradition"):
            self.put(os.path.join(s, top, "f.txt"), MARK)
        self.put(os.path.join(s, "graph.json"), "{}")
        self.put(os.path.join(s, ".principal-dir"), "")
        # the closed sitting: one rows file
        self.put(os.path.join(self.closed, "rows", "c1.json"), "[]")
        # $STATE: board, in-hand in both projects (B's is left), locks and marker
        self.write_board()
        self.write(os.path.join(self.stA, "inhand.json"), hinhand.empty())
        self.write(os.path.join(self.stB, "inhand.json"), hinhand.empty())
        for d in (self.stA, self.stB):
            self.put(os.path.join(d, ".principal-dir"), "")
            self.put(os.path.join(d, "inhand.json.lock"), "")
        # launches
        self.write(os.path.join(self.h, "brief", "pA", "sessions", "sessA", "launches.json"),
                   [{"agent_id": "a1", "at": NOW, "description": MARK, "id": "x", "kind": "k", "started": NOW}])
        self.put(os.path.join(self.h, "brief", "pA", "sessions", "sessA", "started.json"), "{}")
        self.put(os.path.join(self.h, "brief", "pA", "standing.md"), MARK)
        core.merge_state({"projects": {"pA": self.stA, "pB": self.stB},
                          "sittings": {"pA": {"id": "s1", "scratch": self.scr}},
                          "served_root": self.served}, self.h)

    def draws(self, rnd):
        d = os.path.join(rnd, "draws")
        ans = "an AI answer " + MARK
        q, p = sha("question"), sha("packet")
        rec = {"answer": ans, "answer_sha256": sha(ans), "question_sha256": q, "packet_sha256": p, "index": 0}
        self.write(os.path.join(d, "draw-0.json"), rec)
        self.write(os.path.join(d, "manifest.json"), {"kind": "answerer", "state": "done", "question_sha256": q,
                                                      "packet_sha256": p, "draws": [{"file": "draw-0.json",
                                                                                     "index": 0}]})
        self.write(os.path.join(rnd, "packet.md.fingerprint.json"), {"sha256": p, "line": [], "answers": 0})
        self.answer_sha = sha(ans)

    # -- helpers
    def ok(self, r):
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-2000:])
        return self.js(r)

    def refused_with(self, r, word):
        self.assertEqual(r.returncode, 4, r.stderr.decode()[-800:])
        self.assertIn(word, r.stderr.decode() + r.stdout.decode())
        self.assertEqual(self.record_rows(), 0)
        self.assertEqual(self.count("SELECT count(*) FROM job"), 0)
        self.assertEqual(self.count("SELECT count(*) FROM session"), 0)
        self.no_mark(r)

    def no_mark(self, r):
        out = r.stdout.decode() + r.stderr.decode()
        self.assertNotIn(MARK, out)
        self.assertNotIn(SEALMARK, out)


class Imports(Local):
    def test_whole_home_imports_and_compares(self):
        out = self.ok(self.run_fi())
        loc = out["local"]
        t = loc["tables"]
        self.assertEqual(t["job"], 4 + 1)                       # 3 grades, a seal, a record
        self.assertGreater(t["session"], 0)
        self.assertEqual(self.count("SELECT count(*) FROM doc WHERE kind='line-local'"), 2)
        self.assertEqual(self.count("SELECT count(*) FROM doc WHERE kind='rows'"), 3)   # the closed sitting's too
        self.assertEqual(self.count("SELECT count(*) FROM intent"), 2)                 # r2 and the closed c1
        self.assertEqual(loc["history"]["landed"], 1)
        self.assertEqual([k for k in loc["left"] if k.endswith("-other") and k not in ("lines-other", "rows-other")], [])
        self.assertEqual(self.count("SELECT count(*) FROM doc WHERE kind='inhand'"), 2)             # each project's list
        self.assertEqual(loc["turns"], "ok")
        self.assertNotIn("turn", t)                               # no count of the AI's rows (F3)
        self.assertTrue(out["compare"]["ok"])
        self.assertEqual(out["compare"].get("local_differing"), [])
        self.assertEqual(self.check()["state"], "checked-ok")

    def test_nothing_of_a_record_on_stdout(self):
        r = self.run_fi()
        self.ok(r)
        self.no_mark(r)

    def test_seals_cases_predictions(self):
        self.ok(self.run_fi())
        c = self.db()
        try:
            seals = dict(c.execute("SELECT id, opened_at IS NOT NULL FROM seal"))
            self.assertEqual(seals, {"s1-review-a": 1, self.seal_job: 1, "s1-aporia-b": 0})
            body, digest, ans = c.execute("SELECT body, sha256, answer FROM seal WHERE id='s1-aporia-b'").fetchone()
            self.assertEqual(digest, sha(body))
            self.assertIsNone(ans)                                # H3: unopened
            cases = c.execute('SELECT id, voice, situation, verdict, reason FROM "case" ORDER BY id').fetchall()
            self.assertEqual([x[0] for x in cases], ["s1-3", "s1-review-a"])
            self.assertTrue(all(x[1] == "unmarked" and x[2] is None and x[3] is None and x[4] is None
                                for x in cases))
            preds = c.execute('SELECT "case", draw, verdict_ok, reason_ok, class, direction, context FROM prediction '
                              'ORDER BY "case", draw').fetchall()
            self.assertEqual([(p[0], p[1]) for p in preds], [("s1-3", 0), ("s1-3", 1), ("s1-review-a", 0)])
            self.assertEqual(preds[0][2:4], (1, 1))              # agrees
            self.assertEqual(preds[1][2:5], (1, 0, "verdict only"))
            self.assertEqual(preds[2][2:6], (0, 0, "diverges", "other"))
            self.assertEqual(json.loads(preds[2][6])["by"], "speaker")
            self.assertEqual(json.loads(preds[0][6])["by"], "clean-reader")
            # R7: the note is not in the made-up notebook: owed, cut before the sealed text
            text = c.execute("SELECT text FROM owed WHERE id='s1/predictions/s1-review-a'").fetchone()[0]
            self.assertNotIn(SEALMARK, text)
            kinds = dict(c.execute("SELECT id, kind FROM owed WHERE id LIKE 's1/unwritten/%'"))
            self.assertEqual(kinds, {"s1/unwritten/requirement-x.md": "requirement",
                                     "s1/unwritten/note-y.md": "failed"})
        finally:
            c.close()

    def test_turns_carry_their_provenance(self):
        self.ok(self.run_fi())
        c = self.db()
        try:
            rows = c.execute("SELECT node, blind, meta, output_sha FROM turn").fetchall()
            self.assertEqual(len(rows), 1)
            node, blind, meta, osha = rows[0]
            self.assertIsNone(node)
            self.assertEqual(blind, 1)
            m = json.loads(meta)
            self.assertEqual(sorted(m), ["draw_sha256", "line", "manifest_sha256", "n", "origin", "packet_sha256",
                                         "question_sha256"])
            self.assertEqual((m["origin"], m["line"], m["n"]), ("imported", "l1", "1"))
            self.assertEqual(osha, self.answer_sha)
            self.assertEqual(c.execute("SELECT count(*) FROM turn_text WHERE sha=?", (osha,)).fetchone()[0], 1)
        finally:
            c.close()

    def test_no_draws_is_no_fault(self):
        import shutil
        shutil.rmtree(os.path.join(self.scr, "lines", "l1", "1", "draws"))
        out = self.ok(self.run_fi())
        self.assertEqual(out["local"]["turns"], "ok")

    def test_seal_body_only_in_the_store(self):
        self.ok(self.run_fi())
        for root, _, files in os.walk(self.h):
            for f in files:
                p = os.path.join(root, f)
                if p.startswith(paths.db(self.h)):
                    continue
                with open(p, "rb") as fh:
                    self.assertNotIn(SEALMARK.encode(), fh.read(), p)
        self.assertEqual(self.count("SELECT count(*) FROM change WHERE new LIKE ?", "%" + SEALMARK + "%"), 0)

    def test_closed_sitting_imported_not_refused(self):
        self.ok(self.run_fi())
        self.assertEqual(self.count("SELECT count(*) FROM doc WHERE kind='rows' AND id='s0/c1.json'"), 1)


class Refusals(Local):
    def test_unclassed_file(self):
        self.put(os.path.join(self.stA, "strange-" + MARK), "x")
        self.refused_with(self.run_fi(), "local-unclassed: 1")

    def test_malformed_board_says_its_class_only(self):
        self.put(os.path.join(self.stA, "board.json"), '{"jobs": {"%s": 1}}' % MARK)
        self.refused_with(self.run_fi(), "local-malformed (board)")

    def test_open_sitting_gone(self):
        core.merge_state({"sittings": {"pA": {"id": "s9", "scratch": os.path.join(self.tmp, "nowhere")}}}, self.h)
        self.refused_with(self.run_fi(), "sitting-gone: 1")

    def test_grade_whose_answer_is_gone(self):
        os.unlink(os.path.join(self.scr, "answers", "3.md"))
        self.refused_with(self.run_fi(), "history-unpaired: 2")

    def test_answer_of_no_seal(self):
        self.put(os.path.join(self.scr, "answers", "stray.md"), "x")
        self.refused_with(self.run_fi(), "history-unpaired: 1")

    def test_reply_outside_the_scratch(self):
        out = self.put(os.path.join(self.tmp, "elsewhere.md"), "x")
        self.jobs = [j for j in self.jobs if j[0] != self.seal_job]
        self.job("seal", "9", {"question": "q"}, {"reply": out})
        self.write_board()
        self.refused_with(self.run_fi(), "history-path: 1")

    def test_reply_through_a_link(self):
        real = self.put(os.path.join(self.tmp, "elsewhere.md"), "x")
        os.symlink(real, os.path.join(self.scr, "coordinator", "link.md"))
        self.job("seal", "9", {"question": "q"}, {"reply": os.path.join(self.scr, "coordinator", "link.md")})
        self.write_board()
        self.refused_with(self.run_fi(), "history-path: 1")
        self.assertEqual(open(real).read(), "x")

    def test_grade_answer_outside_the_scratch(self):
        """build8 verify: a grade's answer path outside its sitting's scratch refuses (history-path)."""
        out = self.put(os.path.join(self.tmp, "elsewhere.md"), "x")
        for i, (jid, given, res) in enumerate(self.jobs):
            if given["kind"] == "grade" and given["row"] == "1":
                self.jobs[i] = (jid, dict(given, inputs=dict(given["inputs"], answer=out)), res)
        self.write_board()
        self.refused_with(self.run_fi(), "history-path: 1")

    def test_grade_of_a_file_that_is_no_seal(self):
        """build8 verify: a grade whose sealed input is a file of the scratch that is no seal refuses."""
        for i, (jid, given, res) in enumerate(self.jobs):
            if given["kind"] == "grade" and given["row"] == "1":
                q = os.path.join(self.scr, "questions", "3.md")
                self.jobs[i] = (jid, dict(given, inputs=dict(given["inputs"], sealed=q)), res)
        self.write_board()
        self.refused_with(self.run_fi(), "history-unpaired: 1")

    def test_seal_reply_gone_and_no_grade_names_it(self):
        """build8 verify: a done seal job whose reply is gone and that no grade names refuses."""
        self.jobs = [j for j in self.jobs if not (j[1]["kind"] == "grade" and j[1]["row"] in ("3", "4"))]
        self.write_board()
        os.unlink(os.path.join(self.scr, "coordinator", "replies", "seal1.md"))
        os.unlink(os.path.join(self.scr, "answers", "3.md"))
        self.refused_with(self.run_fi(), "history-unpaired: 1")

    def test_links_and_strays_are_unclassed(self):
        """build8 verify (L4): a link where files are imported (a file, a directory, a line's lead) and an entry of
        the served sittings that is no directory refuse `local-unclassed`, and nothing is read through the link."""
        import shutil
        outside = os.path.join(self.tmp, "outside")
        self.put(os.path.join(outside, "x.md"), "outside " + MARK)
        self.write(os.path.join(outside, "lead.json"), {"lead": MARK})
        cases = (("answers file", lambda: os.symlink(os.path.join(outside, "x.md"),
                                                     os.path.join(self.scr, "answers", "x.md"))),
                 ("rows dir", lambda: (shutil.rmtree(os.path.join(self.closed, "rows")),
                                       os.symlink(outside, os.path.join(self.closed, "rows")))),
                 ("lead file", lambda: (os.unlink(os.path.join(self.scr, "lines", "l1", "1", "lead.json")),
                                        os.symlink(os.path.join(outside, "lead.json"),
                                                   os.path.join(self.scr, "lines", "l1", "1", "lead.json")))),
                 ("sitting link", lambda: os.symlink(outside, os.path.join(self.served, "sittings", "s9"))),
                 ("sittings stray", lambda: self.put(os.path.join(self.served, "sittings", "stray.md"), "x")))
        for name, make in cases:
            with self.subTest(name):
                snap = os.path.join(self.tmp, "snap")
                shutil.rmtree(snap, True)
                shutil.copytree(self.served, snap, symlinks=True)
                make()
                try:
                    self.refused_with(self.run_fi(), "local-unclassed: 1")
                finally:
                    shutil.rmtree(self.served)
                    shutil.copytree(snap, self.served, symlinks=True)
        self.ok(self.run_fi())

    def test_seal_moved(self):
        with open(os.path.join(self.scr, "coordinator", "replies", "seal1.md"), "a") as fh:
            fh.write("more")
        self.refused_with(self.run_fi(), "seal-moved: 1")

    def test_pruned_seal_is_counted_not_refused(self):
        os.unlink(os.path.join(self.scr, "sealed", "review-a.md"))
        out = self.ok(self.run_fi())
        self.assertEqual(out["local"]["history"]["pruned"], 1)
        self.assertEqual(self.count("SELECT count(*) FROM prediction WHERE seal IS NULL"), 1)

    def test_rows_in_use_refuse_before_any_put(self):
        c = core.open_store(self.h, "rw")
        jid = self.jobs[0][0]
        c.execute("INSERT INTO job(id, sitting, batch, kind, state, body) VALUES(?, 'x', 'b', 'k', 'done', '{}')",
                  (jid,))
        c.commit()
        c.close()
        r = self.run_fi()
        self.assertEqual(r.returncode, 4, r.stderr.decode()[-500:])
        self.assertIn("local-in-use: 1", r.stderr.decode())
        self.assertEqual(self.record_rows(), 0)
        self.assertEqual(self.count("SELECT count(*) FROM job"), 1)

    def test_fault_after_the_last_kind_leaves_nothing(self):
        r = self.run_fi(PRINCIPAL_FAULT="import_after_local")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.record_rows(), 0)
        for t in ("job", "inhand", "session", "intent"):
            self.assertEqual(self.count('SELECT count(*) FROM "%s"' % t), 0, t)
        self.no_mark(r)

    def test_lock_held_refuses(self):
        s1local.LOCK_WAIT  # noqa: B018 - the wait is the module's; the child waits it out
        lockp = os.path.join(self.stA, "board.json")
        with atomic.locked(lockp):
            r = self.run_fi()
        self.refused_with(r, "local-locked")


class Units(Local):
    def test_apply_into_refused_outside_the_first_import(self):
        class T:
            actor = Actor(kind="import", session="s", terminal=True)
        with self.assertRaises(Refused):
            turns.apply_into(T(), [], "s", object())
        with self.assertRaises(Refused):
            turns.apply_into(type("U", (), {"actor": Actor(kind="sitting", session="s")})(), [], "s",
                             turns.FirstImportOnly)

    def test_store_differing_after_is_found(self):
        self.ok(self.run_fi())
        rep = first_import.read_report(self.h)
        c = core.open_store(self.h, "rw")
        c.execute("UPDATE owed SET text='changed' WHERE id='s1/unwritten/note-y.md'")
        c.commit()
        c.close()
        res = first_import._local_check(rep, self.h)
        self.assertFalse(res["ok"])
        self.assertEqual(res["differing"], ["owed"])

    def test_check_of_the_command_counts_a_local_difference(self):
        g = self.graph()
        self.ok(self.run_fi(graph=g))
        rep = first_import.read_report(self.h)
        rep.pop("compare", None)
        c = core.open_store(self.h, "rw")
        c.execute("UPDATE owed SET text='changed' WHERE id='s1/unwritten/note-y.md'")
        c.commit()
        c.close()
        with open(g, "rb") as fh, open(first_import.imported_path(self.h), "wb") as out:
            out.write(fh.read())
        res = first_import._check(rep, self.h)
        self.assertFalse(res["ok"])
        self.assertEqual(res["local_differing"], ["owed"])
        self.assertEqual(self.check()["state"], "checked-differing")

    def test_owed_only_for_a_note_not_in_the_notebook(self):
        """build8 verify (R7): a prediction note whose seal id the notebook names is no owed row."""
        oid = {"id": "s1/predictions/s1-review-a"}
        named = s1local.sweep(self.h, b'{"x": "s1-review-a"}')
        self.assertNotIn(oid, [k for t, k, _ in named.rows if t == "owed"])
        other = s1local.sweep(self.h, b"{}")
        self.assertIn(oid, [k for t, k, _ in other.rows if t == "owed"])

    def test_opened_at_is_the_earlier_of_answer_and_grade(self):
        """build8 verify (B6 (d)): the answer file is newer than its grade job; opened_at is the grade's time."""
        self.ok(self.run_fi())
        c = self.db()
        try:
            at = c.execute("SELECT opened_at FROM seal WHERE id='s1-review-a'").fetchone()[0]
        finally:
            c.close()
        self.assertTrue(at.startswith("2026-12-01T10:00"), at)

    def test_rows_of_a_later_seq_are_not_this_import(self):
        """build8 verify (R1): a job row of a later seq is not digested as this import's."""
        self.ok(self.run_fi())
        rep = first_import.read_report(self.h)
        cp = os.path.join(self.tmp, "copy.db")
        import shutil
        import sqlite3
        shutil.copy(paths.db(self.h), cp)
        c = sqlite3.connect(cp)
        try:
            row = c.execute("SELECT * FROM job LIMIT 1")
            cols = [d[0] for d in row.description]
            d = dict(zip(cols, row.fetchone()))
            d.update(id="later-job", seq=rep["seq"] + 1)
            c.execute("INSERT INTO job(%s) VALUES(%s)" % (",".join(d), ",".join("?" * len(d))), tuple(d.values()))
            got = s1local.actual(c, rep["seq"], rep["local"]["projects"])
        finally:
            c.close()
        # the job table's digest takes this import's seq only; the board reassembled by the old loader reads every
        # job row of the project (no writer puts job rows in the store after the import today: build8 VERIFY note)
        self.assertNotIn("job", s1local.compare(rep["local"]["expected"], got)["differing"])

    def test_sitting_config_elsewhere_refuses(self):
        r = self.run_fi(CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "other-config"))
        self.refused_with(r, "local-malformed (state)")

    def test_grade_table_covers_every_grade(self):
        from hypo import continuity
        self.assertEqual(set(s1local.GRADE_OK), set(continuity.GRADES))

    def test_plan_runs_the_sweep_before_any_job(self):
        self.put(os.path.join(self.stA, "board.json"), "not json " + MARK)
        with self.assertRaises(Refused) as cm:
            s1local.sweep(self.h)
        self.assertIn("local-malformed (board)", str(cm.exception))
        self.assertNotIn(MARK, str(cm.exception))
        import inspect
        src = inspect.getsource(first_import.plan)
        self.assertLess(src.index("_s1local().sweep(home"), src.index("_plan_dir(out, env)"))


class Mends(Local):
    """build8 judge's blockers and real fixes (JUDGE.md B1, B2, R1 to R8): each test fails when its mend is reverted."""

    def init_check(self):
        r = subprocess.run([BIN, "init-check"], input=b"", capture_output=True, env=self.env(), timeout=60,
                           cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.js(r)

    # B1, flipped by build9 PAGE-DELTA §4: the page part is built; with no capture the import is refused
    def test_shipped_waits_for_the_page_part(self):
        r = self.run_fi(jobs=("--jobs", "s1-imp-1-copy"), runner=RUNNER_SHIPPED)
        self.refused_with(r, "page-not-captured (hook-silent)")
        self.assertNotIn("Traceback", r.stderr.decode())
        ic = self.init_check()
        self.assertEqual(ic["first_import"]["state"], "offered")
        self.assertEqual(ic["page_part"], "built")
        self.assertEqual(ic["fetch_left"], 0)
        self.assertEqual(self.fetch_left(), [])

    def test_shipped_value_is_true_by_source(self):
        import re
        with open(first_import.__file__) as fh:
            src = fh.read()
        self.assertEqual(re.findall(r"(?m)^PAGE_PART_BUILT = (\w+)$", src), ["True"])
        rest = src.split("PAGE_PART_BUILT = True", 1)[1]
        self.assertEqual(rest.count("if not PAGE_PART_BUILT:"), 2)          # the two raises stay
        self.assertEqual(len(re.findall(r'if not PAGE_PART_BUILT:\n +raise Fault\("page-not-captured"\)', rest)), 2)
        self.assertNotIn("PAGE_PART_BUILT", rest.replace("if not PAGE_PART_BUILT:", ""))   # no other line

    # B2
    def owed_texts(self):
        c = self.db()
        try:
            return dict(c.execute("SELECT id, text FROM owed"))
        finally:
            c.close()

    def test_sealed_part_cut_as_the_gate_finds_it(self):
        note = os.path.join(self.scr, "predictions", "s1-review-a.txt")
        head = "prediction s1-review-a by speaker of a review, graded diverges, direction other: x "
        for mark in ("Sealed prediction (", "sealed  prediction (", "sealed\nprediction (",
                     "sealed\u200b prediction ("):
            with self.subTest(mark=mark):
                self.put(note, head + mark + "Claude's) " + SEALMARK)
                self.put(os.path.join(self.scr, "speaker", "unwritten", "note-y.md"),
                         "note " + mark + "x) " + SEALMARK)
                sw = s1local.sweep(self.h, b"{}")
                texts = {k["id"]: v["text"] for t, k, v in sw.rows if t == "owed"}
                for t in texts.values():
                    self.assertNotIn(SEALMARK, t or "")
                self.assertTrue(texts["s1/predictions/s1-review-a"].startswith("prediction s1-review-a"))
                self.assertTrue(texts["s1/unwritten/note-y.md"].startswith("note"))
                self.assertEqual(sw.hist["sealed-cut"], 2)
        out = self.ok(self.run_fi())                            # the last spelling, through the command
        for t in self.owed_texts().values():
            self.assertNotIn(SEALMARK, t or "")
        self.assertEqual(out["local"]["history"]["sealed-cut"], 2)

    def test_note_holding_its_seal_body_refuses(self):
        self.put(os.path.join(self.scr, "predictions", "s1-review-a.txt"),
                 "graded diverges; it said: The speaker's   seal " + SEALMARK)
        self.refused_with(self.run_fi(), "local-malformed (predictions)")

    # R1
    def test_pruned_round_keeps_the_answer(self):
        os.unlink(os.path.join(self.scr, "sealed", "review-a.md"))
        out = self.ok(self.run_fi())
        self.assertEqual(out["local"]["history"]["answers-apart"], 1)
        c = self.db()
        try:
            body = c.execute("SELECT body FROM doc WHERE kind='answer' AND id='s1/review-a'").fetchone()[0]
        finally:
            c.close()
        self.assertEqual(json.loads(body), "answer a " + MARK)
        self.assertTrue(out["compare"]["ok"])
        self.assertEqual(out["compare"].get("local_differing"), [])

    # R2
    def set_reply(self, row, reply):
        for i, (jid, given, res) in enumerate(self.jobs):
            if given["kind"] == "grade" and given["row"] == row:
                self.jobs[i] = (jid, given, {"reply": reply})
        self.write_board()

    def test_grade_read_as_continuity_reads_it(self):
        """A reply that names no file is read as its own words (continuity._grades); the board holds a reply only
        as an address (no space, no line break), so those words give no grade: `grade-unread`, never `graded`."""
        from hypo import continuity
        self.set_reply("4", "agrees")
        out = self.ok(self.run_fi())
        self.assertEqual(out["local"]["history"]["grade-unread"], 1)
        self.assertEqual(out["local"]["history"]["graded"], 2)
        self.assertIsNone(continuity._grades([{"kind": "grade", "state": "done", "inputs": {"sealed": "x"},
                                               "result": {"reply": "agrees"}}])["x"])
        c = self.db()
        try:
            got = c.execute('SELECT verdict_ok, reason_ok, class FROM prediction WHERE "case"=\'s1-3\' AND draw=1'
                            ).fetchone()
        finally:
            c.close()
        self.assertEqual(got, (None, None, None))

    def test_grade_unread_file_is_not_graded(self):
        self.put(os.path.join(self.scr, "coordinator", "replies", "g4.md"), "no grade here")
        out = self.ok(self.run_fi())
        self.assertEqual(out["local"]["history"]["grade-unread"], 1)
        self.assertEqual(out["local"]["history"]["graded"], 2)

    # R3
    def test_unlistable_directory_refuses(self):
        d = os.path.join(self.scr, "answers", "sub")
        os.makedirs(d)
        os.chmod(d, 0)
        self.addCleanup(os.chmod, d, 0o700)
        self.refused_with(self.run_fi(), "local-malformed (answers)")

    def test_unlistable_state_directory_refuses(self):
        os.chmod(self.stB, 0)
        self.addCleanup(os.chmod, self.stB, 0o700)
        with self.assertRaises(Refused) as cm:
            s1local.sweep(self.h)
        self.assertIn("local-malformed (state)", str(cm.exception))
        self.assertNotIn(self.tmp, str(cm.exception))
        self.refused_with(self.run_fi(), "local-malformed (state)")

    def test_a_file_where_a_directory_stands(self):
        import shutil
        shutil.rmtree(os.path.join(self.closed, "rows"))
        self.put(os.path.join(self.closed, "rows"), "x")
        self.refused_with(self.run_fi(), "local-unclassed: 1")

    def test_served_sitting_named_as_an_open_one_elsewhere(self):
        import shutil
        other = os.path.join(self.tmp, "elsewhere-s0")
        shutil.copytree(self.closed, other)
        core.merge_state({"sittings": {"pA": {"id": "s1", "scratch": self.scr},
                                       "pB": {"id": "s0", "scratch": other}}}, self.h)
        self.refused_with(self.run_fi(), "local-unclassed: 1")

    def test_fifo_is_unclassed_not_opened(self):
        os.mkfifo(os.path.join(self.closed, "rows", "f.json"))
        self.refused_with(self.run_fi(), "local-unclassed: 1")

    # R5
    def put_row(self, sql, *a):
        c = core.open_store(self.h, "rw")
        c.execute(sql, a)
        c.commit()
        c.close()

    def test_rows_of_a_swept_project_under_another_id(self):
        for name, sql in (("job", "INSERT INTO job(id, sitting, batch, kind, state, body) "
                                  "VALUES('other-id', 'pA', 'b', 'k', 'done', '{}')"),
                          ("inhand", "INSERT INTO inhand(id, session, kind, body) VALUES('other-id', 's', 'k', '{}')")):
            with self.subTest(name):
                self.put_row(sql)
                try:
                    r = self.run_fi()
                    self.assertEqual(r.returncode, 4, r.stderr.decode()[-500:])
                    self.assertIn("local-in-use: 1", r.stderr.decode())
                    self.assertEqual(self.record_rows(), 0)
                    self.assertEqual(self.check()["state"], "offered")
                finally:
                    self.put_row('DELETE FROM "%s"' % name)

    # R6
    def test_notes_said_as_they_are_done(self):
        self.put(os.path.join(self.scr, "predictions", "s1-aporia-b.txt"), "a note of an unopened seal")
        self.put(os.path.join(self.scr, "predictions", "s1-gone.txt"), "a note whose seal is gone")
        out = self.ok(self.run_fi())
        texts = self.owed_texts()
        self.assertNotIn("s1/predictions/s1-aporia-b", texts)
        self.assertIn("s1/predictions/s1-gone", texts)
        self.assertEqual(out["local"]["left"]["notes-of-unopened"], 1)
        self.assertEqual(out["local"]["history"]["notes-pruned"], 1)
        self.assertNotIn("notes-other", out["local"]["left"])

    # R7
    def test_checked_copies_stay_under_the_store(self):
        import glob
        import signal
        self.write(os.path.join(self.stA, "reach-readings.json"), {"x": MARK})
        sleeper = RUNNER.replace("sys.exit(cli.main", "import time\nfrom hypo import readings\n"
                                 "readings.load_file = lambda *a, **k: time.sleep(60)\nsys.exit(cli.main")
        env = self.env(self.call(), FI_TEST_GRAPH=self.graph(), FI_TEST_AI="[]")
        p = subprocess.Popen([sys.executable, "-c", sleeper, "first-import", "--confirmed-in-chat",
                              socket_host(), "--jobs", "s1-imp-1-copy"], env=env, cwd=self.proj,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = os.path.join(first_import.s1_dir(self.h), first_import.FETCH)
        found = []
        try:
            for _ in range(300):
                found = glob.glob(os.path.join(base, "*", "doc-check-*"))
                if found or p.poll() is not None:
                    break
                time.sleep(0.05)
        finally:
            p.send_signal(signal.SIGKILL)
            p.wait()
        self.assertTrue(found, "the checked copy is not under the store's s1/fetch")
        self.assertGreater(self.init_check()["fetch_left"], 0)
        self.ok(self.run_fi(jobs=(), extra=("--clean",)))
        self.assertEqual(glob.glob(os.path.join(self.h, "**", "doc-check-*"), recursive=True), [])
        self.assertFalse(any(os.path.exists(f) for f in found))

    # R8
    def test_blind_zero_draws_said_as_redraw(self):
        rnd = os.path.join(self.scr, "lines", "l1", "1")
        fp = os.path.join(rnd, "packet.md.fingerprint.json")
        with open(fp) as fh:
            side = json.load(fh)
        side.update(line=[{"answer_sha256": sha("a carried answer")}], answers=1)
        self.write(fp, side)
        out = self.ok(self.run_fi())
        self.assertEqual(out["local"]["history"]["redraw"], "some")
        self.assertEqual(self.count("SELECT count(*) FROM turn WHERE blind=0"), 1)
        self.assertEqual(first_import.read_report(self.h)["local"]["redraw"], 1)

    def test_no_redraw_said_none(self):
        out = self.ok(self.run_fi())
        self.assertEqual(out["local"]["history"]["redraw"], "none")


def socket_host():
    import socket
    return socket.gethostname()


if __name__ == "__main__":
    unittest.main()
