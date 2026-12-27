"""lead.py: the record that a question drafted on the user's side was read, by a helper of the
question-reader kind, for whether it leads the answerer; and packet.py's refusal to carry a
question found to have led."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hypo import board, brief, inhand, lead  # noqa: E402

JOB = "s1-b1-1-lead"
ADDED = "2030-01-02T03:00:00Z"
DONE = "2030-01-02T03:10:00Z"
CLOCK = "2030-01-02T03:11:00Z"
SESSION = "sess-1"
#: a board begun that holds no job
EMPTY = board.Board({"cap_full": 2, "max_attempts": 3, "notebook": "doc1", "jobs": 0,
                     "stamp": ADDED}, {}, 1, [])
#: the token of the coordinator's lease in these tests
TOKEN = "0123456789abcdef"
REPLY = "verdict: does not lead\nreason: It states the case and the ends to be served.\nstatus: ok\n"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Store:
    """The board's file in a `$STATE` of its own, written as the tool writes
    it: each change committed whole, its stamp the latest time it holds."""

    def __init__(self, directory):
        self.dir = directory
        os.makedirs(directory)
        self.path = os.path.join(directory, board.FILE)

    def send(self, got):
        new = got if isinstance(got, board.Board) else got[0]
        times = [new.meta["stamp"]] + [j["updated"] for j in new.jobs.values()]
        if new.meta.get("lease"):
            times.append(new.meta["lease"]["at"])
        board_ = self.load()
        with open(self.path, "w") as fh:
            json.dump(board.commit(board_, new, max(times)), fh)

    def load(self):
        """The board, its last stamp read as long ago: these tests place
        marks out of the clock's order, which the board's own tests hold."""
        got = board.load(self.path)
        if got.meta is None:
            return got
        return got._replace(meta=dict(got.meta, stamp="2000-01-01T00:00:00Z"))

    def force(self, jid, **fields):
        """A job's fields set as a test needs them, out of the clock's order:
        a mark the tests place before a later one already written."""
        with open(self.path) as fh:
            data = json.load(fh)
        data["jobs"][jid].update(fields)
        with open(self.path, "w") as fh:
            json.dump(data, fh)

    def claim(self, jid, at):
        """A claim by the coordinator, under its lease."""
        if not self.load().meta.get("lease"):
            self.send(board.take_lease(self.load(), "s1", at, TOKEN))
        self.send(board.claim(self.load(), jid, "coordinator", at, TOKEN))


class Base(unittest.TestCase):
    ADDED, CLAIMED, DONE = ADDED, "2030-01-02T03:00:30Z", DONE
    LAUNCHED, STARTED, ENDED = "2030-01-02T03:01:00Z", "2030-01-02T03:01:01Z", \
        "2030-01-02T03:09:00Z"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.n = os.path.join(self.tmp, "lines", "l1", "1")
        os.makedirs(self.n)
        self.question = os.path.join(self.n, "question.md")
        with open(self.question, "w", encoding="utf-8") as fh:
            fh.write("What is a kept record for, and what must it never do?\n")
        self.reply = os.path.join(self.tmp, "coordinator", "replies", JOB)
        os.makedirs(os.path.dirname(self.reply))
        self.write_reply(REPLY)
        self.store = Store(os.path.join(self.tmp, "state"))
        self.store.send(board.init(self.store.load(), "doc1", self.ADDED))
        self.add()
        self.launches = [{"id": "h1", "kind": "principal:question-reader", "description": JOB,
                          "at": self.LAUNCHED, "agent_id": "a1", "started": self.STARTED,
                          "ended": self.ENDED}]

    def write_reply(self, text):
        with open(self.reply, "w", encoding="utf-8") as fh:
            fh.write(text)

    def qsha(self):
        with open(self.question, "rb") as fh:
            return sha(fh.read())

    def add(self, kind="lead", inputs=None, jid=JOB):
        sitting, batch, row, _ = jid.split("-")
        given = {"id": jid, "sitting": sitting, "batch": batch, "row": row, "kind": kind,
                 "tier": "full", "inputs": inputs if inputs is not None else
                 {"notebook": "doc1", "question": self.question,
                  "question_fingerprint": self.qsha()}}
        self.store.send(board.add(self.store.load(), [given], self.ADDED))

    def finish(self, jid=JOB, fingerprint=None):
        self.store.claim(jid, self.CLAIMED)
        with open(self.reply, "rb") as fh:
            got = sha(fh.read())
        self.store.send(board.done(self.store.load(), jid, "coordinator",
                                   {"reply": self.reply, "fingerprint": fingerprint or got},
                                   self.DONE, TOKEN))

    def record(self, clock=CLOCK, launches=None):
        return lead.record(self.question, self.store.load(), JOB,
                           self.launches if launches is None else launches, "principal", clock)


class RecordTest(Base):
    def test_a_reading_done_and_launched_is_recorded(self):
        self.finish()
        got = self.record()
        self.assertEqual(got["tool"], "lead.py record")
        self.assertEqual(got["sha256"], self.qsha())
        self.assertEqual(got["verdict"], "does not lead")
        self.assertEqual(got["read"], CLOCK)
        self.assertEqual(got["job"], JOB)
        self.assertEqual(got["helper"], {"kind": "principal:question-reader", "agent_id": "a1",
                                         "launched": "2030-01-02T03:01:00Z",
                                         "started": "2030-01-02T03:01:01Z",
                                         "ended": "2030-01-02T03:09:00Z",
                                         "tied_by": "row-start"})

    def test_the_record_holds_no_word_of_the_reason(self):
        self.finish()
        self.assertNotIn("ends to be served", json.dumps(self.record()))

    def test_a_verdict_that_it_leads_is_recorded_as_such(self):
        self.write_reply("verdict: leads\nreason: Its second sentence states the design.\n"
                         "status: ok\n")
        self.finish()
        self.assertEqual(self.record()["verdict"], "leads")

    def test_a_job_not_done_or_of_another_kind_is_refused(self):
        with self.assertRaisesRegex(lead.Refused, "not done by the coordinator"):
            self.record()
        self.add(kind="seal", jid="s1-b1-2-seal")
        with self.assertRaisesRegex(lead.Refused, "of the kind 'seal'"):
            lead.record(self.question, self.store.load(), "s1-b1-2-seal", self.launches,
                        "principal", CLOCK)
        with self.assertRaisesRegex(lead.Refused, "no job"):
            lead.record(self.question, self.store.load(), "s1-b1-9-lead", self.launches,
                        "principal", CLOCK)

    def test_a_reading_of_another_text_is_refused(self):
        self.finish()
        with open(self.question, "a", encoding="utf-8") as fh:
            fh.write("And one clause more.\n")
        with self.assertRaisesRegex(lead.Refused, "read it again"):
            self.record()

    def test_a_reading_of_another_file_is_refused(self):
        other = os.path.join(self.tmp, "lines", "l1", "2")
        os.makedirs(other)
        with open(os.path.join(other, "question.md"), "w") as fh:
            fh.write("What is a kept record for, and what must it never do?\n")
        self.finish()
        with self.assertRaisesRegex(lead.Refused, "another file"):
            lead.record(os.path.join(other, "question.md"), self.store.load(), JOB,
                        self.launches, "principal", CLOCK)

    def test_a_reply_that_does_not_match_its_fingerprint_is_refused(self):
        self.finish()
        self.write_reply(REPLY.replace("does not lead", "leads"))
        with self.assertRaisesRegex(lead.Refused, "fingerprint"):
            self.record()

    def test_a_reply_out_of_its_three_lines_is_refused(self):
        long = "reason: " + "x" * (lead.REASON + 1)
        for text in ("verdict: does not lead\nstatus: ok\n",
                     "verdict: does not lead\nreason: Fine.\nA better wording: ...\nstatus: ok\n",
                     "verdict: maybe\nreason: Fine.\nstatus: ok\n",
                     "verdict: does not lead\nreason: Fine.\nstatus: failed\n",
                     "verdict: does not lead\nreason:  \nstatus: ok\n",
                     "verdict: does not lead\n%s\nstatus: ok\n" % long,
                     "verdict: does not lead\nreason: Fine.\n"):
            with self.subTest(text=text):
                with self.assertRaises(lead.Refused):
                    lead.reply(text)
        self.assertEqual(lead.reply("verdict: leads\nreason: Its list of choices.\nstatus: ok"),
                         ("leads", "Its list of choices."))

    def test_a_reading_the_hooks_did_not_record_is_refused(self):
        self.finish()
        for rows, words in (([], "recorded no launch"),
                            ([dict(self.launches[0], kind="principal:clean-reader")],
                             "recorded no launch"),
                            ([dict(self.launches[0], description="s1-b1-2-lead")],
                             "recorded no launch"),
                            ([{k: v for k, v in self.launches[0].items() if k != "ended"}],
                             "beyond doubt"),
                            ([dict(self.launches[0], at="2030-01-02T02:59:00Z")],
                             "while it stood on the board"),
                            ([dict(self.launches[0], ended="2030-01-02T03:10:01Z")],
                             "beyond doubt")):
            with self.subTest(rows=rows):
                with self.assertRaisesRegex(lead.Refused, words):
                    self.record(launches=rows)

    def test_a_job_done_by_another_claimant_is_refused(self):
        self.finish()
        self.store.force(JOB, claimed_by="s2")
        with self.assertRaisesRegex(lead.Refused, "not done by the coordinator"):
            self.record()

    # -- B2: a launch tied to its helper by its own call, not by the order of starts

    def test_a_launch_that_never_started_lends_no_row_to_a_later_job(self):
        # h0 was launched for an earlier job and never started; the reader of
        # this job's start was given to h0, the oldest unstarted row of the
        # kind, and its own row h1 stayed bare; the call's return names it
        self.finish()
        stale = {"id": "h0", "kind": "principal:question-reader",
                 "description": "s1-b0-1-lead", "at": "2030-01-02T02:00:00Z",
                 "agent_id": "a1", "started": "2030-01-02T03:01:01Z",
                 "ended": "2030-01-02T03:09:00Z"}
        bare = {"id": "h1", "kind": "principal:question-reader", "description": JOB,
                "at": "2030-01-02T03:01:00Z", "returned": "2030-01-02T03:09:01Z",
                "returned_agent": "a1"}
        got = self.record(launches=[stale, bare])
        self.assertEqual((got["helper"]["agent_id"], got["helper"]["started"]),
                         ("a1", "2030-01-02T03:01:01Z"))
        # the record says which road tied the launch to its helper
        self.assertEqual(got["helper"]["tied_by"], "agent-return")
        # with no return to name the helper, the bare row attests nothing
        with self.assertRaisesRegex(lead.Refused, "a new lead job is added"):
            self.record(launches=[stale, {k: v for k, v in bare.items()
                                          if not k.startswith("returned")}])

    def test_two_launches_at_once_whose_starts_crossed(self):
        # B's reader b started first and was given A's row; A's reader a then
        # B's row; each call's return names its own helper
        self.finish()
        a_row = {"id": "h1", "kind": "principal:question-reader", "description": "s1-b1-2-lead",
                 "at": "2030-01-02T03:01:00Z", "agent_id": "b", "started": "2030-01-02T03:01:05Z",
                 "ended": "2030-01-02T03:05:00Z", "returned_agent": "a"}
        b_row = {"id": "h2", "kind": "principal:question-reader", "description": JOB,
                 "at": "2030-01-02T03:01:02Z", "agent_id": "a", "started": "2030-01-02T03:01:06Z",
                 "ended": "2030-01-02T03:06:00Z", "returned_agent": "b"}
        got = self.record(launches=[a_row, b_row])
        self.assertEqual((got["helper"]["agent_id"], got["helper"]["ended"]),
                         ("b", "2030-01-02T03:05:00Z"))
        # without the returns the crossing cannot be read, and nothing is attested
        plain = [{k: v for k, v in r.items() if k != "returned_agent"} for r in (a_row, b_row)]
        with self.assertRaisesRegex(lead.Refused, "beyond doubt"):
            self.record(launches=plain)

    def test_a_returned_helper_that_ended_after_the_mark_of_done_is_refused(self):
        self.finish()
        rows = [dict(self.launches[0], returned_agent="a2"),
                {"id": "h2", "kind": "principal:question-reader", "description": "",
                 "at": "2030-01-02T03:01:00Z", "agent_id": "a2",
                 "started": "2030-01-02T03:01:01Z", "ended": "2030-01-02T03:11:00Z"}]
        with self.assertRaises(lead.Refused):
            self.record(launches=rows)

    def test_a_helper_started_before_its_launch_is_refused(self):
        self.finish()
        rows = [dict(self.launches[0], started="2030-01-02T03:00:59Z")]
        with self.assertRaisesRegex(lead.Refused, "beyond doubt"):
            self.record(launches=rows)
        rows = [dict(self.launches[0], returned_agent="a1", agent_id="a1",
                     started="2030-01-02T03:00:59Z")]
        with self.assertRaisesRegex(lead.Refused, "beyond doubt"):
            self.record(launches=rows)

    def test_a_launch_that_never_started_is_closed_by_failing_its_job(self):
        # no return names the helper; the dead launch h0 of job s1-b0-1 took
        # this reader's start, and stands open until its job is failed
        dead = "s1-b0-1-lead"
        self.add(jid=dead)
        stale = {"id": "h0", "kind": "principal:question-reader", "description": dead,
                 "at": "2030-01-02T03:00:10Z", "agent_id": "a1",
                 "started": "2030-01-02T03:01:01Z", "ended": "2030-01-02T03:09:00Z"}
        bare = {"id": "h1", "kind": "principal:question-reader", "description": JOB,
                "at": "2030-01-02T03:01:00Z"}
        self.store.claim(dead, "2030-01-02T03:00:05Z")
        self.finish()
        with self.assertRaisesRegex(lead.Refused, "closed by failing its job"):
            self.record(launches=[stale, bare])
        self.store.force(dead, state="failed", reason="refused", updated="2030-01-02T03:00:20Z")
        got = self.record(launches=[stale, bare])
        self.assertEqual(got["helper"]["agent_id"], "a1")
        # a closed row that fits for two launches at once attests neither
        other = dict(stale, id="h2", agent_id="a2")
        with self.assertRaises(lead.Refused):
            self.record(launches=[stale, other, bare])

    def test_a_dead_launch_is_closed_only_by_a_mark_before_this_launch(self):
        dead = "s1-b0-1-lead"
        self.add(jid=dead)
        stale = {"id": "h0", "kind": "principal:question-reader", "description": dead,
                 "at": "2030-01-02T03:00:10Z", "agent_id": "a1",
                 "started": "2030-01-02T03:01:01Z", "ended": "2030-01-02T03:09:00Z"}
        bare = {"id": "h1", "kind": "principal:question-reader", "description": JOB,
                "at": "2030-01-02T03:01:00Z"}
        self.store.claim(dead, "2030-01-02T03:00:05Z")
        self.finish()
        # failed after this launch was made: not closed when it was made
        self.store.force(dead, state="failed", reason="refused", updated="2030-01-02T03:05:00Z")
        with self.assertRaisesRegex(lead.Refused, "beyond doubt"):
            self.record(launches=[stale, bare])

    def test_a_start_whose_return_names_another_helper_is_no_fallback(self):
        dead = "s1-b0-1-lead"
        self.add(jid=dead)
        self.store.claim(dead, "2030-01-02T03:00:05Z")
        self.store.force(dead, state="failed", reason="refused", updated="2030-01-02T03:00:20Z")
        self.finish()
        stale = {"id": "h0", "kind": "principal:question-reader", "description": dead,
                 "at": "2030-01-02T03:00:10Z", "agent_id": "a1", "returned_agent": "zz",
                 "started": "2030-01-02T03:01:01Z", "ended": "2030-01-02T03:09:00Z"}
        bare = {"id": "h1", "kind": "principal:question-reader", "description": JOB,
                "at": "2030-01-02T03:01:00Z"}
        with self.assertRaisesRegex(lead.Refused, "beyond doubt"):
            self.record(launches=[stale, bare])
        stale.pop("returned_agent")
        self.assertEqual(self.record(launches=[stale, bare])["helper"]["agent_id"], "a1")

    # -- B1 and the bound on readings

    def test_a_led_record_is_final_and_one_text_is_read_once(self):
        self.finish()
        out = os.path.join(self.n, "lead.json")
        lead.write(out, lead.led(self.question, CLOCK))
        with self.assertRaisesRegex(lead.Refused, "final for that number"):
            self.record()
        lead.write(out, {"tool": "lead.py record", "sha256": self.qsha(),
                         "verdict": "does not lead"})
        with self.assertRaisesRegex(lead.Refused, "read already"):
            self.record()
        with self.assertRaisesRegex(lead.Refused, "read already"):
            lead.job(self.question, "s1-b1-3-lead", "doc1", self.store.load())

    def test_a_job_prints_the_jobs_file_of_one_reading(self):
        # the text is on the board already, in the job setUp added
        with self.assertRaisesRegex(lead.Refused, "on the board already, in the lead job"):
            lead.job(self.question, "s1-b2-4-lead", "doc1", self.store.load())
        got = lead.job(self.question, "s1-b2-4-lead", "doc1", EMPTY)
        self.assertEqual(got, [{"id": "s1-b2-4-lead", "sitting": "s1", "batch": "b2",
                                "row": "4", "kind": "lead", "tier": "full", "waits_on": [],
                                "inputs": {"notebook": "doc1",
                                           "question": os.path.abspath(self.question),
                                           "question_fingerprint": self.qsha()}}])
        self.assertEqual(board.given_problems(got[0], "job"), [])
        for jid in ("s1-b2-4-seal", "nope"):
            with self.assertRaises(lead.Refused):
                lead.job(self.question, jid, "doc1", EMPTY)
        with self.assertRaisesRegex(lead.Refused, "question.md on a line"):
            lead.job(self.reply, "s1-b2-4-lead", "doc1", EMPTY)

    def test_a_clock_earlier_than_the_mark_of_done_is_refused(self):
        self.finish()
        with self.assertRaisesRegex(lead.Refused, "clock"):
            self.record(clock="2030-01-02T03:09:59Z")

    def test_a_board_that_does_not_verify_is_refused(self):
        self.finish()
        self.store.force(JOB, colour="red")
        with self.assertRaisesRegex(lead.Refused, "not sound"):
            self.record()

    def test_led_records_a_question_found_to_have_led(self):
        got = lead.led(self.question, CLOCK)
        self.assertEqual(got, {"tool": "lead.py led", "sha256": self.qsha(),
                               "verdict": "leads", "found": CLOCK})


class RolledBackTest(Base):
    """A board rolled back, restored from a copy made before a reading, no
    longer holds that reading's job: the records the line keeps still bar a
    second reading of the text."""

    def test_a_board_without_the_job_still_bars_a_second_reading(self):
        self.finish()
        lead.write(os.path.join(self.n, "lead.json"), self.record())
        rolled_back = EMPTY
        self.assertNotIn(JOB, rolled_back.jobs)
        with self.assertRaisesRegex(lead.Refused, "read already"):
            lead.job(self.question, "s1-b2-1-lead", "doc1", rolled_back)

    def test_a_reading_sent_and_lost_with_the_board_bars_by_its_pending_mark(self):
        sent = "2030-01-02T03:00:00Z"
        lead.mark_pending(self.question, self.qsha(), "s1-b5-1-lead", sent)
        self.assertEqual(lead.pending(self.question),
                         [{"sha256": self.qsha(), "job": "s1-b5-1-lead", "at": sent}])
        # no restore known: the job never reached the board, and read nothing
        lead.job(self.question, "s1-b2-1-lead", "doc1", EMPTY)
        # a restore at or after the entry: the job was lost with the board
        with self.assertRaisesRegex(lead.Refused, "which the board no longer holds"):
            lead.job(self.question, "s1-b2-1-lead", "doc1", EMPTY,
                     restored_at="2030-01-02T04:00:00Z")
        reconciled = EMPTY._replace(meta=dict(EMPTY.meta, reconciled={
            "by": "s2", "at": "2030-01-02T04:00:00Z"}))
        with self.assertRaisesRegex(lead.Refused, "which the board no longer holds"):
            lead.job(self.question, "s1-b2-1-lead", "doc1", reconciled)
        # a restore before the entry was written lost nothing of it
        lead.job(self.question, "s1-b2-1-lead", "doc1", EMPTY,
                 restored_at="2030-01-02T02:00:00Z")
        # while the board holds the job, the board's rules decide
        lead.mark_pending(self.question, self.qsha(), JOB, sent, self.store.load())
        with self.assertRaisesRegex(lead.Refused, "on the board already"):
            lead.job(self.question, "s1-b2-1-lead", "doc1", self.store.load())

    def test_entries_never_added_and_entries_recorded_are_taken_off(self):
        sent = "2030-01-02T03:00:00Z"
        lead.mark_pending(self.question, "a" * 64, "s1-b5-1-lead", sent)
        self.finish()
        lead.write(os.path.join(self.n, "lead.json"), self.record())
        lead.mark_pending(self.question, self.qsha(), JOB, sent, self.store.load())
        # the next entry: the never-added one and the one done and recorded go
        lead.mark_pending(self.question, "b" * 64, "s1-b6-1-lead", sent, self.store.load())
        self.assertEqual([e["job"] for e in lead.pending(self.question)], ["s1-b6-1-lead"])

    def test_a_reading_set_aside_bars_it_with_the_job_gone_too(self):
        self.write_reply("verdict: leads\nreason: It states the design.\nstatus: ok\n")
        self.finish()
        lead.write(os.path.join(self.n, "lead.json"), self.record())
        with open(self.question, "rb") as fh:
            text = fh.read()
        lead.aside(os.path.dirname(self.n), "1")
        os.makedirs(self.n)
        with open(self.question, "wb") as fh:
            fh.write(text)
        with self.assertRaisesRegex(lead.Refused, "set aside"):
            lead.job(self.question, "s1-b2-1-lead", "doc1", EMPTY)


class CommandTest(Base):
    """lead.py as the skill runs it, the hooks' record found by the session's id, the
    board's times in the past of the clock it reads."""
    ADDED, CLAIMED, DONE = "2020-01-02T03:00:00Z", "2020-01-02T03:00:30Z", "2020-01-02T03:10:00Z"
    LAUNCHED, STARTED, ENDED = "2020-01-02T03:01:00Z", "2020-01-02T03:01:01Z", \
        "2020-01-02T03:09:00Z"

    def setUp(self):
        super().setUp()
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"notebook": "doc1"}, fh)
        self.config = os.path.join(self.tmp, "config")
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=self.config,
                        CLAUDE_CODE_SESSION_ID=SESSION)
        self.env.pop("CLAUDE_PROJECT_DIR", None)
        where = brief.brief_dir(os.path.realpath(self.project), self.env)
        rows = inhand.session_dir(where, SESSION)
        os.makedirs(rows)
        # the launch is in the past of the clock the tool reads
        self.launches = [dict(self.launches[0])]
        with open(os.path.join(rows, "launches.json"), "w") as fh:
            json.dump(self.launches, fh)
        self.out = os.path.join(self.n, "lead.json")
        # the board is found in the project's `$STATE`, as state.py records it
        config = os.path.join(self.config, "principal", "state.json")
        os.makedirs(os.path.dirname(config), exist_ok=True)
        with open(config, "w") as fh:
            json.dump({"projects": {os.path.realpath(self.project): self.store.dir},
                       "sittings": {}}, fh)

    def run_tool(self, *argv):
        return subprocess.run([sys.executable, os.path.join(HERE, "lead.py")] + list(argv),
                              cwd=self.project, env=self.env, capture_output=True, text=True)

    def recorded(self):
        return self.run_tool("record", "--question", self.question, "--job", JOB, "-o", self.out)

    def test_record_writes_the_record_the_clean_turn_takes(self):
        self.finish()
        done = self.recorded()
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(self.out, encoding="utf-8") as fh:
            got = json.load(fh)
        self.assertEqual((got["tool"], got["verdict"], got["sha256"]),
                         ("lead.py record", "does not lead", self.qsha()))
        self.assertTrue(board.is_time(got["read"]))

    def test_a_verdict_that_it_leads_exits_2_and_is_recorded(self):
        self.write_reply("verdict: leads\nreason: Its second sentence states the design.\n"
                         "status: ok\n")
        self.finish()
        done = self.recorded()
        self.assertEqual(done.returncode, 2, done.stderr)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["verdict"], "leads")

    def test_a_refusal_leaves_the_record_that_stood(self):
        # B1: a withholding is never removed by a refused record
        done = self.run_tool("led", "--question", self.question, "-o", self.out)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(self.out, "rb") as fh:
            before = fh.read()
        for job in ("nope", JOB):
            done = self.run_tool("record", "--question", self.question, "--job", job,
                                 "-o", self.out)
            self.assertEqual(done.returncode, 1)
            self.assertIn("REFUSED:", done.stderr)
            with open(self.out, "rb") as fh:
                self.assertEqual(fh.read(), before)
        self.finish()
        done = self.recorded()
        self.assertEqual(done.returncode, 1)
        self.assertIn("final for that number", done.stderr)
        with open(self.out, "rb") as fh:
            self.assertEqual(fh.read(), before)
        self.assertEqual([n for n in os.listdir(self.n) if n.endswith(".tmp")], [])

    def test_a_store_or_a_flag_that_cannot_be_read_is_said_plainly(self):
        """Each in a line, no traceback: the launches refused by a store not read (1), the record not told (2)."""
        import contextlib
        import importlib.util
        import io
        from unittest import mock
        from hypo import record
        self.finish()
        spec = importlib.util.spec_from_file_location("lead_tool", os.path.join(HERE, "lead.py"))
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.project)
        for exc, code, words in ((inhand.Refused("the store cannot be read: x"), 1, "REFUSED: the store cannot"),
                                 (record.RecordFault("differs", "x"), 2, "RECORD-FAULT differs")):
            err = io.StringIO()
            with mock.patch.dict(os.environ, self.env, clear=True), contextlib.redirect_stderr(err), \
                    mock.patch.object(inhand, "launches", side_effect=exc):
                got = tool.main(["record", "--question", self.question, "--job", JOB, "-o", self.out])
            self.assertEqual(got, code)
            self.assertTrue(err.getvalue().startswith(words), err.getvalue())
            self.assertFalse(os.path.exists(self.out))

    def test_no_session_s_id_is_refused(self):
        self.finish()
        self.env.pop("CLAUDE_CODE_SESSION_ID")
        done = self.recorded()
        self.assertEqual(done.returncode, 1)
        self.assertIn("session's id", done.stderr)

    def test_job_writes_a_timed_entry_and_a_job_never_added_bars_nothing(self):
        n2 = os.path.join(self.tmp, "lines", "l1", "2")
        os.makedirs(n2)
        q2 = os.path.join(n2, "question.md")
        for k, text in enumerate(("First draft?\n", "First draft?\n", "Second?\n", "Third?\n",
                                  "Fourth?\n")):
            with open(q2, "w") as fh:
                fh.write(text)
            done = self.run_tool("job", "--question", q2, "--id", "s1-b9-%d-lead" % k,
                                 "--notebook", "doc1")
            # the same text twice, and drafts never added, are no readings
            self.assertEqual(done.returncode, 0, done.stderr)
        got = lead.pending(q2)
        self.assertEqual([e["job"] for e in got], ["s1-b9-4-lead"])
        self.assertTrue(board.is_time(got[0]["at"]))
        # while a restore's mark stands, nothing is sent and nothing written
        board.mark_restored(self.store.dir, None, "2099-01-01T00:00:00Z")
        before = lead.pending(q2)
        done = self.run_tool("job", "--question", q2, "--id", "s1-b9-5-lead",
                             "--notebook", "doc1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("not reconciled", done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(lead.pending(q2), before)

    def test_a_dry_run_refuses_as_job_does_and_writes_nothing(self):
        n2 = os.path.join(self.tmp, "lines", "l1", "2")
        os.makedirs(n2)
        q2 = os.path.join(n2, "question.md")
        with open(q2, "w") as fh:
            fh.write("A fresh draft?\n")
        done = self.run_tool("job", "--question", q2, "--id", "s1-b9-1-lead",
                             "--notebook", "doc1", "--dry-run")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("dry run", done.stdout)
        self.assertNotIn("{", done.stdout)
        self.assertEqual(lead.pending(q2), [])
        self.assertFalse(os.path.exists(os.path.join(n2, lead.PENDING)))
        # the text on the board already: refused, as job is
        done = self.run_tool("job", "--question", self.question, "--id", "s1-b9-2-lead",
                             "--notebook", "doc1", "--dry-run")
        self.assertEqual(done.returncode, 1)
        self.assertIn("on the board already", done.stderr)
        # the restore's mark: refused
        board.mark_restored(self.store.dir, None, "2099-01-01T00:00:00Z")
        done = self.run_tool("job", "--question", q2, "--id", "s1-b9-3-lead",
                             "--notebook", "doc1", "--dry-run")
        self.assertEqual(done.returncode, 1)
        self.assertIn("not reconciled", done.stderr)
        self.assertFalse(os.path.exists(os.path.join(n2, lead.PENDING)))

    def test_a_reading_lost_with_a_copy_that_held_no_board_still_bars(self):
        """The copy held no board: reconcile takes off the mark and writes no
        board, init begins an empty one, and the RESTORED file persist.py
        wrote still tells the restore came after the reading was sent."""
        n2 = os.path.join(self.tmp, "lines", "l1", "2")
        os.makedirs(n2)
        q2 = os.path.join(n2, "question.md")
        with open(q2, "w") as fh:
            fh.write("Sent and lost?\n")
        done = self.run_tool("job", "--question", q2, "--id", "s1-b9-1-lead",
                             "--notebook", "doc1")
        self.assertEqual(done.returncode, 0, done.stderr)
        # the restore: a copy with no board, its RESTORED file, the mark
        os.remove(os.path.join(self.store.dir, board.FILE))
        with open(os.path.join(self.store.dir, "RESTORED"), "w") as fh:
            fh.write("2020-01-01T00:00:00Z 2099-01-01T00:00:00Z\n")
        board.mark_restored(self.store.dir, "2020-01-01T00:00:00Z", "2099-01-01T00:00:00Z")
        tool = os.path.join(HERE, "board.py")
        for argv in (["reconcile", "--by", "s2"], ["init", "--notebook", "doc1"]):
            got = subprocess.run([sys.executable, tool] + argv, cwd=self.project,
                                 env=self.env, capture_output=True, text=True)
            self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        done = self.run_tool("job", "--question", q2, "--id", "s1-b9-2-lead",
                             "--notebook", "doc1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("which the board no longer holds", done.stderr)
        self.assertEqual([e["job"] for e in lead.pending(q2)], ["s1-b9-1-lead"])

    def test_an_unreadable_pending_file_refuses_and_is_kept(self):
        with open(os.path.join(self.n, lead.PENDING), "w") as fh:
            fh.write("{not json")
        with self.assertRaisesRegex(lead.Refused, "cannot be read"):
            lead.job(self.question, "s1-b2-1-lead", "doc1", EMPTY)
        with self.assertRaisesRegex(lead.Refused, "put to the principal"):
            lead.mark_pending(self.question, self.qsha(), "s1-b2-1-lead",
                              "2030-01-02T03:00:00Z")
        with open(os.path.join(self.n, lead.PENDING)) as fh:
            self.assertEqual(fh.read(), "{not json")

    def test_led_writes_a_record_that_withholds(self):
        done = self.run_tool("led", "--question", self.question, "-o", self.out)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["verdict"], "leads")


class RestoredFileTest(CommandTest):
    """`$STATE/RESTORED` read strictly, and a restore by another road marked
    with `persist.py restored state` read as a restore is."""

    def persist(self, *argv):
        return subprocess.run([sys.executable, os.path.join(HERE, "persist.py")] + list(argv),
                              cwd=self.project, env=self.env, capture_output=True, text=True)

    def board_tool(self, *argv):
        return subprocess.run([sys.executable, os.path.join(HERE, "board.py")] + list(argv),
                              cwd=self.project, env=self.env, capture_output=True, text=True)

    def test_an_unreadable_restored_file_refuses_job_and_record(self):
        n2 = os.path.join(self.tmp, "lines", "l1", "2")
        os.makedirs(n2)
        q2 = os.path.join(n2, "question.md")
        with open(q2, "w") as fh:
            fh.write("A second question?\n")
        self.finish()
        path = os.path.join(self.store.dir, "RESTORED")
        for words in ("", "\n", "garbage\n", "2020-01-01T00:00:00Z\n",
                      "- 2020-01-01T00:00:00+00:00\n", "- 2020-01-01T00:00:00Z extra\n",
                      "soon 2020-01-01T00:00:00Z\n"):
            with self.subTest(words=words):
                with open(path, "w") as fh:
                    fh.write(words)
                done = self.run_tool("job", "--question", q2, "--id", "s1-b9-1-lead",
                                     "--notebook", "doc1")
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("put the file to the principal", done.stderr)
                self.assertEqual(done.stdout, "")
                self.assertFalse(os.path.exists(os.path.join(n2, lead.PENDING)))
                done = self.recorded()
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("put the file to the principal", done.stderr)
                self.assertFalse(os.path.exists(self.out))
        for words in ("- 2020-01-01T00:00:00Z\n", "2019-01-01T00:00:00Z 2020-01-01T00:00:00Z"):
            with open(path, "w") as fh:
                fh.write(words)
            self.assertEqual(self.recorded().returncode, 0)
            os.remove(self.out)

    def test_a_restore_by_another_road_marked_by_hand_reads_as_a_restore(self):
        n2 = os.path.join(self.tmp, "lines", "l1", "2")
        os.makedirs(n2)
        q2 = os.path.join(n2, "question.md")
        with open(q2, "w") as fh:
            fh.write("Sent, and lost with a served location's restore?\n")
        done = self.run_tool("job", "--question", q2, "--id", "s1-b9-1-lead",
                             "--notebook", "doc1")
        self.assertEqual(done.returncode, 0, done.stderr)
        # the served location brought $STATE back from its own backup: no mark stands
        for name in ("RESTORED", board.RESTORED, inhand.UNRECONCILED):
            self.assertFalse(os.path.exists(os.path.join(self.store.dir, name)))
        listing = sorted(os.listdir(self.store.dir))
        done = self.persist("restored", "state", "--copy-at", "2020-01-01T00:00:00Z")
        self.assertEqual(done.returncode, 0, done.stderr)
        # the three marks, nothing copied
        self.assertEqual(sorted(os.listdir(self.store.dir)),
                         sorted(listing + ["RESTORED", board.RESTORED, inhand.UNRECONCILED,
                                           "LAST-BACKUP"]))
        with open(os.path.join(self.store.dir, "LAST-BACKUP")) as fh:
            self.assertEqual(fh.read().strip(), "2020-01-01T00:00:00Z")
        with open(os.path.join(self.store.dir, "RESTORED")) as fh:
            copy, at = fh.read().split()
        self.assertEqual(copy, "2020-01-01T00:00:00Z")
        self.assertTrue(board.is_time(at))
        self.assertEqual(board.restored(self.store.dir),
                         {"copy_at": "2020-01-01T00:00:00Z", "restored_at": at})
        self.assertEqual(inhand.unreconciled(self.store.dir)["restored_at"], at)
        # as after a real restore: the board refuses, and so does lead.py job
        jobs = os.path.join(self.tmp, "jobs.json")
        with open(jobs, "w") as fh:
            json.dump([], fh)
        for argv in (["add", "--jobs", jobs], ["claim", JOB, "--by", "s2"],
                     ["init", "--notebook", "doc1"]):
            got = self.board_tool(*argv)
            self.assertEqual(got.returncode, 1, argv)
            self.assertIn("restored", got.stdout + got.stderr)
        done = self.run_tool("job", "--question", q2, "--id", "s1-b9-2-lead",
                             "--notebook", "doc1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("not reconciled", done.stderr)
        # a second mark is refused while the first stands
        done = self.persist("restored", "state")
        self.assertEqual(done.returncode, 1)
        self.assertIn("reconcile first", done.stderr)
        # reconciled, the reading sent before the restore still bars its text
        got = self.board_tool("reconcile", "--by", "s2")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        done = self.run_tool("job", "--question", q2, "--id", "s1-b9-2-lead",
                             "--notebook", "doc1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("which the board no longer holds", done.stderr)

    def test_a_mark_cut_off_midway_leaves_the_bar_and_a_run_again_completes_it(self):
        from unittest import mock
        from hypo import persist
        d = self.store.dir
        with mock.patch.object(inhand, "mark_unreconciled", side_effect=OSError("cut")):
            with self.assertRaises(OSError):
                persist.mark_restored_elsewhere(d, "2020-01-01T00:00:00Z",
                                                "2020-06-01T00:00:00Z")
        # the board's bar stands; nothing after it was written
        self.assertIsNotNone(board.restored(d))
        for name in ("RESTORED", inhand.UNRECONCILED, "LAST-BACKUP"):
            self.assertFalse(os.path.exists(os.path.join(d, name)))
        # a run again, later, completes the rest with the standing mark's times
        with self.assertRaisesRegex(persist.Refused, "disagrees with the board's restore mark"):
            persist.mark_restored_elsewhere(d, "2019-01-01T00:00:00Z", "2021-01-01T00:00:00Z")
        written, at, copy = persist.mark_restored_elsewhere(d, None, "2021-01-01T00:00:00Z")
        self.assertEqual((at, copy), ("2020-06-01T00:00:00Z", "2020-01-01T00:00:00Z"))
        self.assertEqual(sorted(os.path.basename(w) for w in written),
                         ["LAST-BACKUP", "RESTORED", inhand.UNRECONCILED])
        with open(os.path.join(d, "RESTORED")) as fh:
            self.assertEqual(fh.read().split(), ["2020-01-01T00:00:00Z", "2020-06-01T00:00:00Z"])
        with open(os.path.join(d, "LAST-BACKUP")) as fh:
            self.assertEqual(fh.read().strip(), "2020-01-01T00:00:00Z")
        self.assertEqual(inhand.unreconciled(d)["restored_at"], "2020-06-01T00:00:00Z")
        with self.assertRaisesRegex(persist.Refused, "the run finished"):
            persist.mark_restored_elsewhere(d, None, "2021-01-01T00:00:00Z")

    def test_no_mark_between_the_two_reconciles(self):
        from hypo import persist
        # (d) marked, the list reconciled by hand, an entry added: refused, as finished
        done = self.persist("restored", "state")
        self.assertEqual(done.returncode, 0, done.stderr)
        os.remove(os.path.join(self.store.dir, inhand.UNRECONCILED))
        data = inhand.load(self.store.dir)
        inhand.add(data, "an act begun after the restore", "2030-01-01T00:00:00Z")
        inhand.save(self.store.dir, data)
        done = self.persist("restored", "state")
        self.assertEqual(done.returncode, 1)
        self.assertIn("the run finished", done.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.store.dir, inhand.UNRECONCILED)))
        # (c) the board reconciled: RESTORED stands, no mark; a new restore only with --again
        got = self.board_tool("reconcile", "--by", "s2")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        done = self.persist("restored", "state")
        self.assertEqual(done.returncode, 1)
        self.assertIn("--again", done.stderr)
        self.assertIn("is already marked in", done.stderr)
        self.assertIn("and was reconciled since: compare that time", done.stderr)
        self.assertIn("with no copy time recorded", done.stderr)
        self.assertIsNone(board.restored(self.store.dir))
        done = self.persist("restored", "state", "--again")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIsNotNone(board.restored(self.store.dir))
        # the list's mark without the board's: refused
        got = self.board_tool("reconcile", "--by", "s2")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        with self.assertRaisesRegex(persist.Refused, "without the board's"):
            persist.mark_restored_elsewhere(self.store.dir, None, "2099-01-01T00:00:00Z", True)

    def test_a_completing_run_prints_the_times_it_wrote(self):
        board.mark_restored(self.store.dir, "2020-01-01T00:00:00Z", "2020-06-01T00:00:00Z")
        done = self.persist("restored", "state")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("marked restored at 2020-06-01T00:00:00Z, from a copy of "
                      "2020-01-01T00:00:00Z", done.stdout)
        # with no copy time, the words say so, never None
        os.remove(os.path.join(self.store.dir, inhand.UNRECONCILED))
        os.remove(os.path.join(self.store.dir, "RESTORED"))
        os.remove(os.path.join(self.store.dir, board.RESTORED))
        board.mark_restored(self.store.dir, None, "2020-07-01T00:00:00Z")
        done = self.persist("restored", "state", "--copy-at", "2020-01-01T00:00:00Z")
        self.assertEqual(done.returncode, 1)
        self.assertIn("which records no copy time", done.stderr)
        self.assertNotIn("None", done.stderr)
        done = self.persist("restored", "state")
        self.assertIn("marked restored at 2020-07-01T00:00:00Z, no copy time recorded",
                      done.stdout)

    def test_restored_scratch_writes_the_mark_a_restore_of_it_leaves(self):
        scratch = os.path.join(self.tmp, "scratch-s1")
        os.makedirs(scratch)
        config = os.path.join(self.config, "principal", "state.json")
        with open(config) as fh:
            data = json.load(fh)
        data["sittings"] = {os.path.realpath(self.project): {"id": "s203001020304",
                                                              "scratch": scratch}}
        with open(config, "w") as fh:
            json.dump(data, fh)
        done = self.persist("restored", "scratch", "--copy-at", "2020-01-01T00:00:00Z")
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(scratch, "RESTORED")) as fh:
            copy, at = fh.read().split()
        self.assertEqual(copy, "2020-01-01T00:00:00Z")
        self.assertTrue(board.is_time(at))
        # nothing of $STATE is marked
        for name in ("RESTORED", board.RESTORED, inhand.UNRECONCILED):
            self.assertFalse(os.path.exists(os.path.join(self.store.dir, name)))

    def test_restored_refuses_a_time_that_is_not_one(self):
        for argv in (["restored", "state", "--copy-at", "yesterday"],
                     ["restored", "state", "--copy-at", "2020-01-01T00:00:00+00:00"],
                     ["restored", "state", "--copy-at", "2999-01-01T00:00:00Z"],
                     ["restore", "state", "--now", "2020-01-01T00:00:00+00:00"],
                     ["restore", "state", "--now", "soon"]):
            done = self.persist(*argv)
            self.assertEqual(done.returncode, 1, argv)
            self.assertIn("REFUSED:", done.stderr)
            self.assertIn("ISO 8601 UTC time ending in Z" if "2999" not in argv[-1]
                          else "later than", done.stderr)
        for name in ("RESTORED", board.RESTORED, inhand.UNRECONCILED):
            self.assertFalse(os.path.exists(os.path.join(self.store.dir, name)))


class PacketTest(unittest.TestCase):
    """packet.py carries no draw of a question found to have led."""

    def setUp(self):
        import packet
        self.packet = packet
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.line = tmp.name
        for n, (q, a) in enumerate((("What is it for?\n", "It is for keeping."),
                                    ("How is it kept?\n", "By hand.")), 1):
            where = os.path.join(self.line, str(n))
            os.makedirs(os.path.join(where, "draws"))
            with open(os.path.join(where, "question.md"), "w", encoding="utf-8") as fh:
                fh.write(q)
            qsha = sha(q.encode("utf-8"))
            with open(os.path.join(where, "draws", "draw-1.json"), "w") as fh:
                json.dump({"kind": "answerer", "answer": a,
                           "answer_sha256": sha(a.encode("utf-8")), "question_sha256": qsha}, fh)
            with open(os.path.join(where, "draws", "manifest.json"), "w") as fh:
                json.dump({"kind": "answerer", "question_sha256": qsha,
                           "draws": [{"index": 1, "file": "draw-1.json"}]}, fh)

    def reading(self, n, verdict):
        with open(os.path.join(self.line, str(n), "question.md"), "rb") as fh:
            qsha = sha(fh.read())
        with open(os.path.join(self.line, str(n), "lead.json"), "w") as fh:
            json.dump({"tool": "lead.py record", "verdict": verdict, "sha256": qsha}, fh)

    def test_a_line_with_no_reading_is_carried_as_before(self):
        pairs, _ = self.packet.line(self.line)
        self.assertEqual(len(pairs), 2)

    def test_a_reading_that_it_does_not_lead_is_carried(self):
        self.reading(1, "does not lead")
        pairs, _ = self.packet.line(self.line)
        self.assertEqual(len(pairs), 2)

    def test_a_question_found_to_have_led_is_not_carried(self):
        for verdict in ("leads", None, "Does not lead"):
            with self.subTest(verdict=verdict):
                self.reading(2, verdict)
                with self.assertRaisesRegex(self.packet.Refused,
                                            "question 2 of the line was found to lead"):
                    self.packet.line(self.line)

    def test_a_reading_that_cannot_be_read_is_refused(self):
        with open(os.path.join(self.line, "1", "lead.json"), "w") as fh:
            fh.write("not json")
        with self.assertRaises(self.packet.Refused):
            self.packet.line(self.line)

    def test_a_question_put_on_a_reading_whose_record_is_gone_is_not_carried(self):
        manifest = os.path.join(self.line, "1", "draws", "manifest.json")
        with open(manifest) as fh:
            doc = json.load(fh)
        doc["origin"] = {"approval_sha256": "0" * 64, "lead_sha256": "1" * 64,
                         "read": "2030-01-02T03:00:00Z"}
        with open(manifest, "w") as fh:
            json.dump(doc, fh)
        with self.assertRaisesRegex(self.packet.Refused, "whose record is gone"):
            self.packet.line(self.line)
        self.reading(1, "does not lead")
        self.assertEqual(len(self.packet.line(self.line)[0]), 2)


class AsideTest(PacketTest):
    """B3: a question led mid-line cuts the line there; it and every later
    question, and the drawer turns that carried them, are set aside together."""

    def setUp(self):
        super().setUp()
        where = os.path.join(self.line, "3")
        os.makedirs(where)
        with open(os.path.join(where, "question.md"), "w") as fh:
            fh.write("Not yet answered?\n")
        for name, carried in (("drawn-1", [{"n": 1}]), ("drawn-2", [{"n": 1}, {"n": 2}])):
            os.makedirs(os.path.join(self.line, name))
            with open(os.path.join(self.line, name, "packet.md"), "w") as fh:
                fh.write("x")
            with open(os.path.join(self.line, name, "packet.md.fingerprint.json"), "w") as fh:
                json.dump({"tool": "packet.py", "line": carried}, fh)
        with open(os.path.join(self.line, "2", "place.json"), "w") as fh:
            fh.write("{}")

    def test_the_led_question_and_all_after_it_are_set_aside_and_the_line_reads_on(self):
        with self.assertRaisesRegex(lead.Refused, "not recorded as leading"):
            lead.aside(self.line, "2")
        self.reading(2, "leads")
        got = lead.aside(self.line, "2")
        self.assertEqual(got["held"], os.path.join(self.line, "held", "1"))
        self.assertEqual((got["questions"], got["drawn"], got["placed"], got["led_drafts"]),
                         ([2, 3], ["drawn-2"], [2], 1))
        self.assertEqual(sorted(os.listdir(os.path.join(self.line, "held", "1"))),
                         ["2", "3", "drawn-2"])
        self.assertTrue(os.path.isdir(os.path.join(self.line, "drawn-1")))
        pairs, _ = self.packet.line(self.line)
        self.assertEqual(len(pairs), 1)
        # a new draft at 2: the bound counts the drafts set aside as leading
        os.makedirs(os.path.join(self.line, "2"))
        for k in (2, 3):
            with open(os.path.join(self.line, "2", "question.md"), "w") as fh:
                fh.write("Draft %d?\n" % k)
            self.assertEqual(lead.job(os.path.join(self.line, "2", "question.md"),
                                      "s1-b1-%d-lead" % k, "doc1", EMPTY)[0]["kind"], "lead")
            self.reading(2, "leads")
            self.assertEqual(lead.aside(self.line, "2")["led_drafts"], k)
            os.makedirs(os.path.join(self.line, "2"))
        with open(os.path.join(self.line, "2", "question.md"), "w") as fh:
            fh.write("Draft 4?\n")
        with self.assertRaisesRegex(lead.Refused, "could not be drafted without leading"):
            lead.job(os.path.join(self.line, "2", "question.md"), "s1-b1-4-lead", "doc1", EMPTY)

    def test_a_text_set_aside_is_not_read_again(self):
        self.reading(2, "leads")
        with open(os.path.join(self.line, "2", "lead.json"), "w") as fh:
            json.dump({"tool": "lead.py led", "verdict": "leads",
                       "sha256": sha(b"How is it kept?\n")}, fh)
        lead.aside(self.line, "2")
        os.makedirs(os.path.join(self.line, "2"))
        with open(os.path.join(self.line, "2", "question.md"), "w") as fh:
            fh.write("How is it kept?\n")
        with self.assertRaisesRegex(lead.Refused, "set aside"):
            lead.job(os.path.join(self.line, "2", "question.md"), "s1-b1-5-lead", "doc1", EMPTY)

    def test_the_command_prints_what_it_set_aside(self):
        self.reading(2, "leads")
        done = subprocess.run([sys.executable, os.path.join(HERE, "lead.py"), "aside",
                               "--line", self.line, "--from", "2"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("question(s) 2, 3; drawer turn(s) drawn-2", done.stdout)
        self.assertIn("open note of kind change: question(s) 2", done.stdout)
        self.assertIn("1 of 3 drafts of question 2", done.stdout)


class ReturnTest(unittest.TestCase):
    """The hooks tie a launch to the helper it ran by the Agent call's own return."""

    def test_the_helper_s_id_is_read_from_the_result(self):
        for response, want in (({"agentId": "ab12cd"}, "ab12cd"),
                               ({"agent_id": "ab12cd"}, "ab12cd"),
                               ({"content": [{"type": "text", "text": "done\nagentId: ab12cd "
                                              "(for resuming)"}]}, "ab12cd"),
                               ("agentId: ab12cd", "ab12cd"),
                               ({"content": "nothing"}, None), (None, None)):
            with self.subTest(response=response):
                self.assertEqual(inhand.agent_of(response), want)

    def test_the_newest_launch_of_its_kind_and_description_is_marked_returned(self):
        with tempfile.TemporaryDirectory() as where:
            for at in ("2030-01-02T03:00:00Z", "2030-01-02T03:01:00Z"):
                inhand.launched(where, SESSION, "principal:question-reader", JOB, at)
            inhand.launched(where, SESSION, "principal:question-reader", "s1-b1-2-lead",
                            "2030-01-02T03:02:00Z")
            inhand.returned(where, SESSION, "principal:question-reader", JOB, "x1",
                            "2030-01-02T03:05:00Z")
            rows = inhand.launches(where, SESSION)
            self.assertEqual([r.get("returned_agent") for r in rows], [None, "x1", None])
            inhand.returned(where, SESSION, "principal:question-reader", JOB, None,
                            "2030-01-02T03:06:00Z")
            rows = inhand.launches(where, SESSION)
            self.assertEqual([bool(r.get("returned")) for r in rows], [True, True, False])

    def test_the_hook_records_the_return(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "inhand_log", os.path.join(os.path.dirname(HERE), "hooks", "inhand-log.py"))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        with tempfile.TemporaryDirectory() as tmp:
            project = os.path.join(tmp, "p")
            os.makedirs(os.path.join(project, ".principal"))
            with open(os.path.join(project, ".principal", "notebook.json"), "w") as fh:
                json.dump({}, fh)
            env = {"CLAUDE_CONFIG_DIR": os.path.join(tmp, "c"), "HOME": tmp}
            base = {"session_id": SESSION, "cwd": project, "tool_name": "Agent",
                    "tool_input": {"subagent_type": "principal:question-reader",
                                   "description": JOB}}
            self.assertTrue(hook.record(dict(base, hook_event_name="PreToolUse"), env))
            self.assertTrue(hook.record(dict(base, hook_event_name="PostToolUse",
                                             tool_response={"agentId": "q9q9"}), env))
            where = brief.brief_dir(os.path.realpath(project), env)
            rows = inhand.launches(where, SESSION)
            self.assertEqual(rows[0]["returned_agent"], "q9q9")
        with open(os.path.join(os.path.dirname(HERE), "hooks", "hooks.json")) as fh:
            post = json.load(fh)["hooks"]["PostToolUse"]
        self.assertIn({"matcher": "Agent|Task", "hooks": [{
            "type": "command", "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/inhand-log.py\"",
            "timeout": 30}]}, post)


class BoardReadingTest(Base):
    """N2: the readings the board holds count, not only the records written."""

    def other_text(self, words):
        with open(self.question, "w", encoding="utf-8") as fh:
            fh.write(words)

    def test_a_second_job_for_a_text_on_the_board_is_refused_until_it_failed(self):
        for _ in range(2):
            with self.assertRaisesRegex(lead.Refused, "on the board already"):
                lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())
        self.store.claim(JOB, self.CLAIMED)
        self.store.send(board.fail(self.store.load(), JOB, "coordinator", "timeout", self.DONE,
                                   TOKEN))
        self.assertEqual(lead.job(self.question, "s1-b1-5-lead", "doc1",
                                  self.store.load())[0]["id"], "s1-b1-5-lead")

    def test_a_reply_that_leads_bars_its_text_though_never_recorded(self):
        self.write_reply("verdict: leads\nreason: Its second sentence states the design.\n"
                         "status: ok\n")
        self.finish()
        with self.assertRaisesRegex(lead.Refused, "on the board already"):
            lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())

    def test_a_clear_reply_not_recorded_may_be_read_again(self):
        self.finish()
        lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())

    def test_the_drafts_on_the_board_count_toward_the_bound(self):
        for k in (2, 3, 4):
            self.other_text("Draft %d?\n" % k)
            self.add(jid="s1-b1-%d-lead" % k)
        self.other_text("Draft 5?\n")
        with self.assertRaisesRegex(lead.Refused, "could not be drafted without leading"):
            lead.job(self.question, "s1-b1-6-lead", "doc1", self.store.load())

    def test_record_refuses_where_another_job_read_the_text(self):
        self.add(jid="s1-b1-2-lead")
        self.finish()
        with self.assertRaisesRegex(lead.Refused, "s1-b1-2-lead"):
            self.record()

    def fail(self, jid=JOB):
        self.store.claim(jid, self.CLAIMED)
        self.store.send(board.fail(self.store.load(), jid, "coordinator", "timeout", self.DONE,
                                   TOKEN))

    def test_a_job_that_failed_after_its_reply_was_written_bars_by_that_reply(self):
        self.write_reply("verdict: leads\nreason: Its list of choices.\nstatus: ok\n")
        self.fail()
        with self.assertRaisesRegex(lead.Refused, "on the board already"):
            lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())
        self.write_reply("not the three lines\n")
        with self.assertRaisesRegex(lead.Refused, "on the board already"):
            lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())
        os.unlink(self.reply)
        lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())

    NOTHING = "Could not read the notebook.\nstatus: failed\n"

    def test_a_failed_reply_that_read_nothing_does_not_bar(self):
        self.write_reply(self.NOTHING)
        self.fail()
        lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())

    def test_a_failed_reply_that_holds_a_reading_in_any_form_bars(self):
        self.fail()
        for text in ("verdict: leads\nstatus: failed\n",
                     "verdict: perhaps\nreason: Unsure.\nstatus: failed\n",
                     "Verdict: leads\nstatus: failed\n",
                     "**verdict:** leads\nstatus: failed\n",
                     "  verdict: leads\nstatus: failed\n",
                     "This question leads the answerer by its list.\n",
                     "It does not lead.\nstatus: failed\n",
                     "The question is leading.\nstatus: failed\n",
                     "LEADING, plainly.\nstatus: failed\n",
                     "no verdict: could not read\nstatus: failed\n",
                     "Could not read the notebook.\nAnd more.\nstatus: failed\n",
                     "Could not read the notebook.\nstatus: failed.\n",
                     "Could not read the notebook.\n",
                     ""):
            self.write_reply(text)
            with self.assertRaisesRegex(lead.Refused, "on the board already", msg=text):
                lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())

    def test_the_reader_s_fixed_line_reads_nothing(self):
        for text in ("could not read: the notebook\nstatus: failed\n",
                     "could not read: the question's file\nstatus: failed\n"):
            self.assertTrue(lead.read_nothing(text), text)
        for text in ("The question is leading.\nstatus: failed\n",
                     "no verdict: could not read\nstatus: failed\n"):
            self.assertFalse(lead.read_nothing(text), text)
        self.write_reply("could not read: the notebook\nstatus: failed\n")
        self.fail()
        lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())

    def test_a_failed_reply_that_says_it_does_not_lead_is_clear(self):
        self.write_reply("verdict: does not lead\nreason: Fine.\nstatus: ok\n")
        self.fail()
        lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())

    def reply_of(self, jid, text):
        with open(os.path.join(self.tmp, "coordinator", "replies", jid), "w") as fh:
            fh.write(text)

    def test_failed_replies_that_read_nothing_are_no_drafts(self):
        self.write_reply(self.NOTHING)
        self.fail()
        for k in (2, 3, 4):
            self.other_text("Draft %d?\n" % k)
            jid = "s1-b1-%d-lead" % k
            self.add(jid=jid)
            self.reply_of(jid, self.NOTHING)
            self.fail(jid=jid)
        self.other_text("Draft 5?\n")
        lead.job(self.question, "s1-b1-6-lead", "doc1", self.store.load())
        for k in (2, 3, 4):
            self.reply_of("s1-b1-%d-lead" % k, "Verdict: leads\nstatus: failed\n")
        with self.assertRaisesRegex(lead.Refused, "could not be drafted without leading"):
            lead.job(self.question, "s1-b1-6-lead", "doc1", self.store.load())

    def test_a_second_job_of_a_text_whose_first_read_nothing_is_recorded(self):
        self.write_reply(self.NOTHING)
        self.fail()
        second = "s1-b1-2-lead"
        self.add(jid=second)
        self.reply = os.path.join(self.tmp, "coordinator", "replies", second)
        self.write_reply(REPLY)
        self.finish(jid=second)
        launches = [dict(self.launches[0], description=second)]
        made = lead.record(self.question, self.store.load(), second, launches, "principal",
                           CLOCK)
        self.assertEqual(made["verdict"], lead.CLEAR)

    def test_a_job_of_another_kind_naming_the_text_does_not_bar(self):
        board_ = self.store.load()
        seal = dict(board_.jobs[JOB], id="s1-b1-9-seal", kind="seal")
        got = board.Board(board_.meta, {"s1-b1-9-seal": seal}, board_.rev, [])
        lead.job(self.question, "s1-b1-5-lead", "doc1", got)

    def test_clear_readings_of_other_texts_and_jobs_of_other_paths_are_no_drafts(self):
        self.finish()
        for k in (2, 3, 4):
            self.other_text("Draft %d?\n" % k)
            jid = "s1-b1-%d-lead" % k
            self.add(jid=jid)
            self.finish(jid=jid)
        other = os.path.join(self.tmp, "lines", "l1", "2", "question.md")
        os.makedirs(os.path.dirname(other))
        for k in (5, 6, 7):
            with open(other, "w") as fh:
                fh.write("Elsewhere %d?\n" % k)
            with open(other, "rb") as fh:
                fp = sha(fh.read())
            self.add(jid="s1-b1-%d-lead" % k,
                     inputs={"notebook": "doc1", "question": other, "question_fingerprint": fp})
        self.other_text("Draft 8?\n")
        lead.job(self.question, "s1-b1-8-lead", "doc1", self.store.load())

    def test_a_reply_changed_since_its_fingerprint_is_not_known_clear(self):
        self.finish()
        self.write_reply(REPLY + "\n")
        with self.assertRaisesRegex(lead.Refused, "on the board already"):
            lead.job(self.question, "s1-b1-5-lead", "doc1", self.store.load())

    def test_job_refuses_an_unsound_export_and_an_id_on_the_board(self):
        with self.assertRaisesRegex(lead.Refused, "not sound"):
            lead.job(self.question, "s1-b1-5-lead", "doc1", None)
        with self.assertRaisesRegex(lead.Refused, "not sound"):
            lead.job(self.question, "s1-b1-5-lead", "doc1", board.Board(None, {}, 0, ["x"]))
        self.fail()
        os.unlink(self.reply)
        with self.assertRaisesRegex(lead.Refused, "holds a job s1-b1-1-lead already"):
            lead.job(self.question, JOB, "doc1", self.store.load())


class CarryTest(PacketTest):
    """N1: a question set aside only for standing after a led one, read as not
    leading, is put again in its own words, its reading carried over."""

    def test_the_reading_of_an_innocent_later_question_is_carried_over(self):
        self.reading(1, "leads")
        self.reading(2, "does not lead")
        lead.aside(self.line, "1")
        for n, words in ((1, "A new first question?\n"), (2, "How is it kept?\n")):
            os.makedirs(os.path.join(self.line, str(n)))
            with open(os.path.join(self.line, str(n), "question.md"), "w") as fh:
                fh.write(words)
        # the old question 2, set aside only for standing after 1, is carried
        later = os.path.join(self.line, "2", "question.md")
        with self.assertRaisesRegex(lead.Refused, "carried over"):
            lead.job(later, "s1-b1-7-lead", "doc1", EMPTY)
        got = lead.carry(later)
        self.assertEqual((got["verdict"], got["sha256"]),
                         ("does not lead", sha(b"How is it kept?\n")))
        self.assertTrue(got["carried_from"].endswith(os.path.join("held", "1", "2",
                                                                  "lead.json")))
        lead.write(os.path.join(self.line, "2", "lead.json"), got)
        with self.assertRaises(lead.Refused):
            lead.carry(later)
        with self.assertRaisesRegex(lead.Refused, "read already"):
            lead.job(later, "s1-b1-7-lead", "doc1", EMPTY)
        # the led one is not carried, and is refused in its own words
        first = os.path.join(self.line, "1", "question.md")
        with open(first, "w") as fh:
            fh.write("What is it for?\n")
        with self.assertRaisesRegex(lead.Refused, "no reading set aside"):
            lead.carry(first)
        with self.assertRaisesRegex(lead.Refused, "read as leading and set aside"):
            lead.job(first, "s1-b1-8-lead", "doc1", EMPTY)

    def test_a_text_later_found_to_have_led_is_not_carried(self):
        # C1: 1 led, 2 clear; 2 set aside with 1, put again and carried, then found
        # to have led: no record of it may be carried again
        self.reading(1, "leads")
        self.reading(2, "does not lead")
        lead.aside(self.line, "1")
        for n, words in ((1, "A new first question?\n"), (2, "How is it kept?\n")):
            os.makedirs(os.path.join(self.line, str(n)))
            with open(os.path.join(self.line, str(n), "question.md"), "w") as fh:
                fh.write(words)
        later = os.path.join(self.line, "2", "question.md")
        lead.write(os.path.join(self.line, "2", "lead.json"), lead.carry(later))
        lead.write(os.path.join(self.line, "2", "lead.json"), lead.led(later, CLOCK))
        lead.aside(self.line, "2")
        os.makedirs(os.path.join(self.line, "2"))
        with open(later, "w") as fh:
            fh.write("How is it kept?\n")
        with self.assertRaisesRegex(lead.Refused, "no reading set aside"):
            lead.carry(later)
        with self.assertRaisesRegex(lead.Refused, "read as leading and set aside"):
            lead.job(later, "s1-b1-9-lead", "doc1", EMPTY)

    def test_only_a_record_lead_py_record_wrote_is_carried(self):
        self.reading(1, "leads")
        self.reading(2, "does not lead")
        held = os.path.join(self.line, "2", "lead.json")
        with open(held) as fh:
            doc = json.load(fh)
        doc["tool"] = "by hand"
        with open(held, "w") as fh:
            json.dump(doc, fh)
        lead.aside(self.line, "1")
        os.makedirs(os.path.join(self.line, "2"))
        with open(os.path.join(self.line, "2", "question.md"), "w") as fh:
            fh.write("How is it kept?\n")
        with self.assertRaisesRegex(lead.Refused, "no reading set aside"):
            lead.carry(os.path.join(self.line, "2", "question.md"))


if __name__ == "__main__":
    unittest.main()
