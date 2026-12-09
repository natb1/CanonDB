"""inhand.py's hand-over with its next step (`handover --next-lead`, checked by
`lead.py job --dry-run`, stored as an object and carried through export,
seed and reconcile), and the timed jobs' plan (`timed --plan`) and next-run
check (`job --next-run --bell`). Every Rule, question and session here is
invented."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hypo import board, inhand  # noqa: E402
from test_lead import Store  # noqa: E402

SESSION = "sess-1"
OLD = "2020-01-02T03:04:05Z"
LATER = "2020-01-03T03:04:05Z"
STEP = {"tool": "lead.job", "checked_at": OLD, "question": "/x/lines/l1/1/question.md",
        "id": "s1-b1-1-lead", "notebook": "doc1"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"notebook": "doc1"}, fh)
        self.config = os.path.join(self.tmp, "config")
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT")}
        self.env.update(CLAUDE_CONFIG_DIR=self.config, CLAUDE_CODE_SESSION_ID=SESSION,
                        HOME=os.path.join(self.tmp, "home"))
        self.store = Store(os.path.join(self.tmp, "state"))
        self.state = self.store.dir
        config = os.path.join(self.config, "principal", "state.json")
        os.makedirs(os.path.dirname(config))
        with open(config, "w") as fh:
            json.dump({"projects": {os.path.realpath(self.project): self.state},
                       "sittings": {}}, fh)

    def tool(self, *args, code=0):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "inhand.py")] +
                              list(args), cwd=self.project, capture_output=True, text=True,
                              env=self.env, timeout=120)
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        return done

    def kept(self):
        with open(inhand.path_of(self.state), encoding="utf-8") as fh:
            return json.load(fh)


class NextLeadTest(Base):
    def setUp(self):
        super().setUp()
        self.store.send(board.init(self.store.load(), "doc1", "2020-01-02T03:00:00Z"))
        n = os.path.join(self.tmp, "lines", "l1", "1")
        os.makedirs(n)
        self.question = os.path.join(n, "question.md")
        with open(self.question, "w", encoding="utf-8") as fh:
            fh.write("What is a kept record for?\n")

    def handover(self, words, *more, code=0):
        return self.tool("handover", self.state, words, "--at", OLD, *more, code=code)

    def step_args(self, jid="s1-b1-1-lead"):
        return ("--next-lead", "--question", self.question, "--id", jid, "--notebook", "doc1")

    def test_a_step_whose_dry_run_passes_is_stored_as_an_object_and_shown(self):
        self.handover("the lead job of question 1 is next", *self.step_args())
        entry = self.kept()["in_hand"][0]
        self.assertTrue(entry["handover"])
        step = entry["next"]
        self.assertEqual({k: step[k] for k in ("tool", "question", "id", "notebook")},
                         {"tool": "lead.job", "question": self.question,
                          "id": "s1-b1-1-lead", "notebook": "doc1"})
        self.assertIsNotNone(inhand.when(step["checked_at"]))
        # the dry run left no mark beside the question and added no job
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.question),
                                                     "lead-pending.json")))
        self.assertEqual(self.store.load().jobs, {})
        said = self.tool("list", self.state).stdout
        self.assertIn("next step, as handed over, not run: lead.py job --question %s --id "
                      "s1-b1-1-lead --notebook doc1 (its dry run passed at %s)"
                      % (self.question, step["checked_at"]), said)
        self.assertLess(said.index("Hand-over"), said.index("next step"))

    def test_a_step_whose_dry_run_refuses_writes_nothing_and_the_old_hand_over_stands(self):
        self.handover("the hand-over before")
        with open(inhand.path_of(self.state), "rb") as fh:
            before = fh.read()
        # the text is on the board already: the dry run refuses as job would
        qsha = __import__("hashlib").sha256(open(self.question, "rb").read()).hexdigest()
        self.store.send(board.add(self.store.load(), [{
            "id": "s1-b1-1-lead", "sitting": "s1", "batch": "b1", "row": "1", "kind": "lead",
            "tier": "full", "inputs": {"notebook": "doc1", "question": self.question,
                                       "question_fingerprint": qsha}}],
            "2020-01-02T03:00:00Z"))
        done = self.handover("the lead job is next", *self.step_args("s1-b1-2-lead"), code=1)
        self.assertIn("on the board already", done.stderr)
        self.assertIn("the one standing before stands", done.stderr)
        with open(inhand.path_of(self.state), "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_the_step_s_fields_go_together(self):
        for more in (("--next-lead",), ("--next-lead", "--question", self.question),
                     ("--question", self.question)):
            done = self.handover("words", *more, code=1)
            self.assertIn("REFUSED", done.stderr)
        self.assertFalse(os.path.exists(inhand.path_of(self.state)))
        # without the step the hand-over is taken as before
        self.handover("words alone")
        self.assertNotIn("next", self.kept()["in_hand"][0])

    def test_the_step_survives_export_and_seed(self):
        self.handover("the lead job is next", *self.step_args())
        stored = self.kept()["in_hand"][0]["next"]
        out = os.path.join(self.tmp, "out")
        self.tool("export", self.state, "--at", LATER, "--out", out)
        with open(os.path.join(out, "session.json")) as fh:
            doc = json.load(fh)
        self.assertEqual(doc["in_hand"][0]["next"], stored)
        os.remove(inhand.path_of(self.state))
        record = os.path.join(self.tmp, "record.json")
        with open(record, "w") as fh:
            json.dump({"data": dict(doc, at="2999-01-01T00:00:00Z")}, fh)
        self.tool("seed", self.state, record, "--at", LATER)
        self.assertEqual(self.kept()["in_hand"][0]["next"], stored)


class StoredStepTest(unittest.TestCase):
    """What comes back from the store, or stands on disk, becomes nothing but
    a step the tools build."""

    def handed(self, step):
        return {"in_hand": [{"id": "w1", "text": "next is the lead job", "at": OLD,
                             "session": "a", "handover": True, "next": step}], "schedule": []}

    def test_a_step_that_does_not_validate_is_dropped_on_seed_reconcile_and_load(self):
        for bad in ("lead.py job --question q; rm -rf ~", {"tool": "shell", "cmd": "x"},
                    dict(STEP, extra="x"), dict(STEP, id="two\nlines"), dict(STEP, id=7),
                    dict(STEP, checked_at="yesterday"), dict(STEP, question="")):
            doc = dict(self.handed(bad), at="2999-01-01T00:00:00Z")
            data = inhand.empty()
            inhand.seed(data, doc, LATER)
            self.assertEqual(data["in_hand"][0]["next"], inhand.DROPPED, bad)
            data = inhand.empty()
            inhand.reconcile(data, doc, {"copy_at": OLD, "ids": []}, LATER)
            self.assertEqual(data["in_hand"][0]["next"], inhand.DROPPED, bad)
            loaded = inhand.checked(self.handed(bad), "x")
            self.assertEqual(loaded["in_hand"][0]["next"], inhand.DROPPED, bad)
            self.assertIn("next step dropped", inhand.listing(loaded))
            self.assertNotIn("rm -rf", inhand.listing(loaded))

    def test_a_valid_step_comes_back_as_a_copy_and_is_part_of_the_content(self):
        doc = dict(self.handed(dict(STEP)), at="2999-01-01T00:00:00Z")
        data = inhand.empty()
        inhand.reconcile(data, doc, {"copy_at": OLD, "ids": []}, LATER)
        self.assertEqual(data["in_hand"][0]["next"], STEP)
        self.assertNotEqual(inhand.content(self.handed(STEP)),
                            inhand.content(self.handed(dict(STEP, id="s1-b1-2-lead"))))
        self.assertNotEqual(inhand.content(self.handed(STEP)),
                            inhand.content({"in_hand": [{"id": "w1",
                                                         "text": "next is the lead job",
                                                         "session": "a", "handover": True}]}))

    def test_a_step_on_an_ordinary_entry_or_a_superseded_hand_over_is_taken_off(self):
        data = inhand.checked({"in_hand": [{"id": "w1", "text": "x", "next": STEP}],
                               "schedule": []}, "x")
        self.assertNotIn("next", data["in_hand"][0])
        data = {"in_hand": [dict(self.handed(STEP)["in_hand"][0]),
                            {"id": "w2", "text": "later", "at": LATER, "handover": True}],
                "schedule": []}
        inhand.single_handover(data)
        old = [e for e in data["in_hand"] if e["id"] == "w1"][0]
        self.assertNotIn("next", old)

    def test_handover_takes_only_a_valid_step(self):
        data = inhand.empty()
        with self.assertRaises(inhand.Refused):
            inhand.handover(data, "words", OLD, "a", {"tool": "lead.job"})
        inhand.handover(data, "words", OLD, "a", dict(STEP))
        self.assertEqual(data["in_hand"][0]["next"], STEP)


#: an invented Rule: a bell after midnight, one moved on Fridays, the last
#: moved on Saturdays, two bells of unequal minutes, no Sunday
RULE = {"day_start": "04:00", "days": ["mon", "tue", "wed", "thu", "fri", "sat"],
        "bells": [{"time": "07:15"}, {"time": "12:40"}, {"time": "23:58"},
                  {"time": "00:30", "time_by_day": {"sat": "01:10"}}]}


class PlanTest(Base):
    def plan(self, r, delay=30):
        return [(x["job"], x["cron"], x["bells"]) for x in inhand.plan(r, delay)]

    def test_the_plan_of_an_invented_rule(self):
        self.assertEqual(self.plan(RULE), [
            # the 23:58 bell's check crosses midnight onto the next weekday
            ("bell-check", "5 0 * * 0,2-6", ["23:58"]),
            # the 00:30 bell rings after midnight, at the end of the Rule's day
            ("bell-check", "37 0 * * 2-6", ["00:30"]),
            # the last bell moved on Saturdays, past midnight, onto Sunday
            ("bell-check", "17 1 * * 0", ["01:10"]),
            ("bell-check", "22 7 * * 1-6", ["07:15"]),
            ("bell-check", "47 12 * * 1-6", ["12:40"]),
            ("evening-seal", "33 0 * * 0", ["01:10"]),
            ("evening-seal", "53 23 * * 1-5", ["00:30"])])

    def test_bells_of_one_minute_share_a_line_and_the_delay_moves_the_seal(self):
        r = {"bells": [{"time": "08:00"}, {"time": "21:00"}]}
        self.assertEqual(self.plan(r, 10), [("bell-check", "7 8,21 * * *", ["08:00", "21:00"]),
                                            ("evening-seal", "43 20 * * *", ["21:00"])])

    def test_a_last_bell_early_in_the_day_seals_the_calendar_day_before(self):
        r = {"days": [1], "bells": [{"time": "00:20"}]}
        self.assertEqual(self.plan(r), [("bell-check", "27 0 * * 1", ["00:20"]),
                                        ("evening-seal", "43 23 * * 0", ["00:20"])])

    def test_timed_plan_prints_and_writes_nothing(self):
        path = os.path.join(self.tmp, "rule.json")
        with open(path, "w") as fh:
            json.dump({"data": RULE}, fh)
        done = self.tool("timed", "--plan", path, "--max-delay", "30")
        lines = done.stdout.splitlines()
        self.assertTrue(lines[0].startswith("# assumed: the scheduler delays a recurring job "
                                            "by at most 30 minutes"))
        self.assertIn("bell-check\t5 0 * * 0,2-6\tafter the bell(s) 23:58", lines)
        self.assertIn("evening-seal\t53 23 * * 1-5\tbefore the 00:30 bell: seal only where "
                      "the clock reads before 00:30", lines)
        self.assertEqual(os.listdir(self.state), [])
        self.tool("timed", "--plan", os.path.join(self.tmp, "none.json"), code=1)
        self.tool("timed", self.state, code=2)


class NextRunTest(Base):
    def made(self, name, run, bell, code=0):
        return self.tool("job", self.state, name, "--made", OLD, "--next-run", run,
                         "--bell", bell, code=code)

    def test_a_seal_that_would_run_after_its_bell_is_refused(self):
        done = self.made("evening-seal", "2030-01-02 21:13", "21:00", code=1)
        self.assertIn("not before the 21:00 bell", done.stderr)
        self.assertFalse(os.path.exists(inhand.path_of(self.state)))
        self.made("evening-seal", "2030-01-02 20:47", "21:00")
        self.assertEqual(self.kept()["jobs"]["evening-seal"]["next_run"], "2030-01-02 20:47")
        self.assertEqual(self.kept()["jobs"]["evening-seal"]["bell"], "21:00")

    def test_a_seal_for_a_bell_after_midnight(self):
        self.made("evening-seal", "2030-01-02 23:53", "00:30")
        self.made("evening-seal", "2030-01-03 00:40", "00:30", code=1)

    def test_a_bell_check_before_its_bell_is_refused(self):
        self.made("bell-check", "2030-01-02 23:59", "00:05", code=1)
        self.made("bell-check", "2030-01-03 00:12", "00:05")

    def test_what_is_not_read_is_refused(self):
        self.made("evening-seal", "soon", "21:00", code=1)
        self.made("evening-seal", "2030-01-02 20:47", "9pm", code=1)
        self.tool("job", self.state, "evening-seal", "--gone", "--next-run", "x", code=1)

    def test_an_aware_run_is_read_in_local_time(self):
        import datetime
        run = datetime.datetime(2030, 1, 2, 20, 47).astimezone()
        self.made("evening-seal", run.isoformat(), "21:00")
        self.made("evening-seal", (run + datetime.timedelta(minutes=20)).isoformat(), "21:00",
                  code=1)


if __name__ == "__main__":
    unittest.main()
