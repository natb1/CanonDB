"""The board's gate: one local file in `$STATE`, found as `state.py where`
finds it; every mode and every refusal, the lock, the rev, the clock, the
lease and the drain's bounds, the restore's mark, the import of the old
artifact export, and repair."""

import fcntl
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from hypo import atomic, board
from support import run

HERE = os.path.dirname(os.path.abspath(__file__))
T0 = "2030-01-02T03:04:05Z"
T1 = "2030-01-02T03:10:00Z"
T2 = "2030-01-02T05:10:00Z"
KEY = "notebook:x#"
META = {"cap_full": 2, "max_attempts": 3, "notebook": "doc:abc/project:p1", "stamp": T0}

TOOL = importlib.import_module("board")
TOK = "0123456789abcdef"


def lease(at=T0, jobs=(), by="coordinator", token=TOK, taken_by="s2"):
    return {"by": by, "at": at, "jobs": list(jobs), "token": token, "taken_by": taken_by}


def job(sitting="s1", batch="b1", row="r1", kind="seal", tier="small", state="queued",
        waits_on=(), inputs=None, result=None, attempts=0, created=T0, updated=None, **more):
    out = {"id": "%s-%s-%s-%s" % (sitting, batch, row, kind), "sitting": sitting,
           "batch": batch, "row": row, "kind": kind, "tier": tier, "state": state,
           "waits_on": list(waits_on), "inputs": dict(inputs or {}),
           "result": dict(result or {}), "attempts": attempts, "created": created,
           "updated": updated or created}
    out.update(more)
    return out


def given(j):
    """A job as a jobs file gives it."""
    return {k: j[k] for k in board.GIVEN}


def made(jobs=(), meta=None, rev=1):
    """A board as the module reads one, sound."""
    m = dict(META if meta is None else meta)
    m.setdefault("jobs", len(jobs))
    return board.Board(m, {j["id"]: j for j in jobs}, rev, [])


def content(jobs=(), meta=None, rev=1):
    """A board's file content."""
    m = dict(META if meta is None else meta)
    m.setdefault("jobs", len(jobs))
    return {"schema": 2, "rev": rev, "meta": m, "jobs": {j["id"]: j for j in jobs}}


class Home:
    """A project whose `$STATE` is recorded in a state config under a home
    of its own, as `tools/state.py set` records it; the tool run in it."""

    def __init__(self, test):
        self.test = test
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        test.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = os.path.join(self.tmp, "home")
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "x"}, fh)
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.state, mode=0o700)
        self.config = os.path.join(self.home, ".claude", "principal", "state.json")
        self.write_config({"projects": {KEY: self.state}, "sittings": {}})
        self.path = os.path.join(self.state, board.FILE)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "CLAUDE_CONFIG_DIR")}
        self.env["HOME"] = self.home

    def write_config(self, data):
        os.makedirs(os.path.dirname(self.config), exist_ok=True)
        with open(self.config, "w") as fh:
            json.dump(data, fh)
        os.chmod(self.config, 0o600)

    def put(self, data):
        with open(self.path, "w") as fh:
            json.dump(data, fh)

    def data(self):
        with open(self.path) as fh:
            return json.load(fh)

    def board(self):
        return board.load(self.path)

    def file(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as fh:
            json.dump(data, fh)
        return path

    def run(self, *args, at=T1):
        """The tool in this process, its clock reading ``at``."""
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(TOOL, "clock", lambda: at):
            return run("board.py", *args, cwd=self.project)

    def process(self, *args):
        """The tool as a process of its own, reading the real clock."""
        return subprocess.run([sys.executable, "-B", os.path.join(HERE, "board.py")] + list(args),
                              cwd=self.project, env=self.env, capture_output=True, text=True,
                              timeout=60)

    def begun(self, jobs=(), meta=None, rev=1):
        self.put(content(jobs, meta, rev))
        return self

    def helper(self, name="a1", reached="a tab with nothing sealed on it"):
        """A helper's transcript where the harness keeps it, one tool result
        holding ``reached``; the env set to find it; the helper's id."""
        where = os.path.join(self.home, ".claude", "projects", "-p", "sess1", "subagents")
        os.makedirs(where, exist_ok=True)
        with open(os.path.join(where, "agent-%s.jsonl" % name), "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1",
                 "content": [{"type": "text", "text": reached}]}]}}) + "\n")
        self.env["CLAUDE_CODE_SESSION_ID"] = "sess1"
        return name

    def take(self, at=T1):
        """The coordinator's lease, taken by the speaking session; its token."""
        done = self.run("lease", "take", "--by", "s2", "--for", "coordinator", at=at)
        self.test.assertEqual(done.returncode, 0, done.stdout)
        return done.stdout.splitlines()[-1].split()[1]


class Refusals:
    def refused(self, done, words):
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(lines and all(l.startswith("REFUSED: ") for l in lines), lines)
        self.assertIn(words, done.stdout)

    def unchanged(self, h, before):
        with open(h.path) as fh:
            self.assertEqual(json.load(fh), before)


class AddressTest(unittest.TestCase):
    def test_an_address_is_short_and_has_no_space(self):
        for ok in ("a", "doc:abc/tab#s1.4", "x@y+z~w-v_u.t", "A" * 200, 0, 42, -1):
            self.assertTrue(board.is_address(ok), ok)
        for bad in ("", "two words", "tab\tid", "line\n", "A" * 201, "é", "a,b", "q?",
                    True, None, 1.5, float("nan"), [], {}):
            self.assertFalse(board.is_address(bad), bad)

    def test_a_sentence_run_together_is_an_address_all_the_same(self):
        self.assertTrue(board.is_address("the_user_said_that_the_thing_is_good"))
        self.assertIn("convention", board.__doc__)

    def test_a_fingerprint_is_lowercase_hex_of_sixteen_or_more(self):
        self.assertTrue(board.is_fingerprint("0123456789abcdef"))
        self.assertTrue(board.is_fingerprint("ab" * 200))
        self.assertFalse(board.is_fingerprint("0123456789abcde"))
        self.assertFalse(board.is_fingerprint("0123456789ABCDEF"))

    def test_inputs_take_addresses_and_nothing_else(self):
        self.assertEqual(board.inputs_problems({"tab": "doc:1/tab", "rev": 4}), [])
        self.assertEqual(len(board.inputs_problems({"case": "the user said so"})), 1)
        self.assertEqual(len(board.inputs_problems({"fp": "ab" * 120})), 1)
        self.assertEqual(len(board.inputs_problems({"nested": {"a": 1}})), 1)
        self.assertEqual(len(board.inputs_problems({"list": ["a"]})), 1)
        self.assertEqual(len(board.inputs_problems({"Bad": "a"})), 1)
        self.assertEqual(board.inputs_problems([]), ["inputs is not an object"])

    def test_a_result_also_takes_a_long_fingerprint(self):
        self.assertEqual(board.result_problems({"sealed": "ab" * 120, "rev": 9}), [])
        self.assertEqual(len(board.result_problems({"verdict": "yes, because"})), 1)

    def test_a_time_is_iso_utc(self):
        self.assertEqual(board.parse_time("2030-01-02T03:04:05Z").isoformat(),
                         "2030-01-02T03:04:05+00:00")
        for bad in ("2030-01-02", "2030-01-02T03:04:05", "2030-01-02T03:04:05+01:00",
                    "yesterday", 5, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                board.parse_time(bad)


class VerifyTest(unittest.TestCase):
    def verify(self, data):
        h = Home(self)
        h.put(data)
        return h.run("verify")

    def assert_problem(self, words, data):
        done = self.verify(data)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(words, done.stdout)
        return done

    def test_a_sound_board_verifies(self):
        a = job()
        b = job(row="r2", kind="grade", waits_on=[a["id"]])
        done = self.verify(content([a, b]))
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(done.stdout, "")
        self.assertIn("rev 1, 2 job(s)", done.stderr)

    def test_each_problem_of_a_job(self):
        cases = [
            (job(kind="poem"), "kind 'poem'"),
            (job(tier="huge"), "tier 'huge'"),
            (job(state="lost"), "state 'lost'"),
            (job(attempts=-1), "attempts"),
            (job(created="2030-01-02 03:04"), "created is not an ISO 8601 UTC time"),
            (job(inputs={"note": "a sentence here"}), "inputs.note is not an address"),
            (job(result={"why": "a sentence here"}), "result.why"),
            (job(colour="red"), "unknown field 'colour'"),
            (job(state="claimed"), "claimed by no one"),
            (job(state="failed"), "failed with no reason"),
            (job(reason="timeout"), "queued and carries a reason"),
            (job(waits_on=["nope"]), "which is not a job id"),
            (job(row="r" * 200), "longer than 200"),
        ]
        for j, words in cases:
            with self.subTest(words=words):
                self.assert_problem(words, content([j]))

    def test_a_key_that_holds_another_job(self):
        data = content([job()])
        data["jobs"] = {"s1-b1-r2-seal": job()}
        self.assert_problem("holds the job 's1-b1-r1-seal'", data)

    def test_a_wait_off_the_board_and_a_cycle(self):
        self.assert_problem("which is not on the board",
                            content([job(waits_on=["s1-b1-r0-seal"])]))
        self.assert_problem("cycle", content([job(waits_on=["s1-b1-r1-seal"])]))

    def test_a_count_other_than_the_jobs_held(self):
        self.assert_problem("the board counts 3 job(s) and holds 1",
                            content([job()], meta=dict(META, jobs=3)))

    def test_the_file_s_own_shape(self):
        self.assert_problem("schema", dict(content(), schema=1))
        self.assert_problem("rev", dict(content(), rev=0))
        self.assert_problem("unknown field 'x'", dict(content(), x=1))
        self.assert_problem("meta has no stamp",
                            content(meta={k: v for k, v in META.items() if k != "stamp"}))
        self.assert_problem("meta cap_full", content(meta=dict(META, cap_full=0)))
        self.assert_problem("meta carries an unknown field 'claims'",
                            content(meta=dict(META, claims=1)))
        self.assert_problem("lease", content(meta=dict(META, lease={"by": "a b"})))

    def test_an_unreadable_file_is_said_not_raised(self):
        h = Home(self)
        with open(h.path, "w") as fh:
            fh.write("{not json")
        done = h.run("verify")
        self.assertEqual(done.returncode, 1)
        self.assertIn("cannot be read", done.stdout)
        self.assertNotIn("Traceback", done.stdout + done.stderr)

    def test_no_board_does_not_verify(self):
        done = Home(self).run("verify")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no board stands", done.stdout)


class WhereTest(Refusals, unittest.TestCase):
    """The board is found as `state.py where` finds `$STATE`, and never made
    where that refuses."""

    def test_no_state_recorded(self):
        h = Home(self)
        h.write_config({"projects": {}, "sittings": {}})
        self.refused(h.run("init", "--notebook", "doc:abc"), "no state directory is recorded")
        self.assertFalse(os.path.exists(h.path))

    def test_a_state_recorded_and_gone_is_never_made(self):
        h = Home(self)
        os.rmdir(h.state)
        self.refused(h.run("init", "--notebook", "doc:abc"), "is recorded and is gone")
        self.assertFalse(os.path.exists(h.state))

    def test_a_required_mount_absent(self):
        h = Home(self)
        mount = os.path.join(h.tmp, "mnt")
        h.write_config({"projects": {KEY: os.path.join(mount, "served", "state", "p")},
                        "sittings": {}, "served_root": os.path.join(mount, "served"),
                        "require_mount": mount})
        done = h.run("init", "--notebook", "doc:abc")
        self.assertEqual(done.returncode, 1)
        self.assertIn("REFUSED:", done.stdout + done.stderr)
        self.assertIn("is not mounted", done.stdout + done.stderr)
        self.assertFalse(os.path.exists(mount))

    def test_no_mode_takes_a_path_to_the_board(self):
        done = Home(self).run("status", "/some/board")
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("--now", TOOL.__doc__)
        self.assertNotIn("--out", TOOL.__doc__)
        self.assertNotIn("--versions FILE", TOOL.__doc__.split("import DIR")[0])


class InitTest(Refusals, unittest.TestCase):
    def test_it_begins_the_board_at_rev_one(self):
        h = Home(self)
        done = h.run("init", "--notebook", "doc:abc", "--cap", "3")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(h.data(), {"schema": 2, "rev": 1, "jobs": {},
                                    "meta": {"cap_full": 3, "max_attempts": 3,
                                             "notebook": "doc:abc", "jobs": 0, "stamp": T1}})
        self.assertEqual(os.stat(h.path).st_mode & 0o777, 0o600)
        self.assertEqual(h.run("verify").returncode, 0)

    def test_it_is_refused_where_the_board_exists(self):
        h = Home(self).begun()
        self.refused(h.run("init", "--notebook", "doc:abc"), "already exists")

    def test_a_notebook_that_is_not_an_address(self):
        h = Home(self)
        self.refused(h.run("init", "--notebook", "a b"), "notebook is not an address")
        self.assertFalse(os.path.exists(h.path))


class WriteTest(Refusals, unittest.TestCase):
    """Every writing mode: whole, rev one higher, stamp the clock's."""

    def test_add_queues_the_jobs_and_raises_the_rev(self):
        h = Home(self).begun()
        a, b = job(row="r1"), job(row="r2", kind="grade", waits_on=["s1-b1-r1-seal"])
        done = h.run("add", "--jobs", h.file("jobs.json", [given(b), given(a)]))
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(done.stdout, "added s1-b1-r1-seal\nadded s1-b1-r2-grade\n")
        data = h.data()
        self.assertEqual(data["rev"], 2)
        self.assertEqual(data["meta"]["jobs"], 2)
        self.assertEqual(data["meta"]["stamp"], T1)
        self.assertEqual(data["jobs"]["s1-b1-r1-seal"]["state"], "queued")
        self.assertEqual(data["jobs"]["s1-b1-r1-seal"]["created"], T1)

    def test_an_identical_re_add_writes_nothing(self):
        a = job()
        h = Home(self).begun([a])
        done = h.run("add", "--jobs", h.file("jobs.json", [given(a)]))
        self.assertEqual(done.returncode, 0)
        self.assertIn("nothing to write", done.stderr)
        self.assertEqual(h.data()["rev"], 1)

    def test_add_refusals(self):
        h = Home(self).begun([job()])
        before = h.data()
        cases = [
            ([dict(given(job()), row="r1", tier="full")], "on the board with other tier"),
            ([given(job(row="r2", waits_on=["s1-b1-r9-seal"]))], "neither on the board"),
            ([dict(given(job(row="r2")), state="done")], "the gate sets"),
            ([given(job(row="r2", inputs={"why": "a sentence"}))], "is not an address"),
            ({"not": "a list"}, "not a list"),
        ]
        for jobs, words in cases:
            with self.subTest(words=words):
                self.refused(h.run("add", "--jobs", h.file("jobs.json", jobs)), words)
                self.unchanged(h, before)

    def test_claim_done_fail_retry_wait_resume(self):
        a, b = job(row="r1"), job(row="r2")
        h = Home(self).begun([a, b])
        self.assertEqual(h.run("claim", a["id"], "--by", "s2").returncode, 0)
        self.assertEqual(h.data()["jobs"][a["id"]]["claimed_by"], "s2")
        result = h.file("r.json", {"reply": "/x/r", "fingerprint": "0123456789abcdef"})
        self.refused(h.run("done", a["id"], "--by", "other", "--result", result),
                     "claimed by s2, not other")
        self.assertEqual(h.run("done", a["id"], "--by", "s2", "--result", result).returncode, 0)
        self.assertEqual(h.data()["jobs"][a["id"]]["result"]["reply"], "/x/r")
        self.assertEqual(h.run("wait", b["id"]).returncode, 0)
        self.assertEqual(h.data()["jobs"][b["id"]]["state"], "waiting")
        self.assertEqual(h.run("resume", b["id"]).returncode, 0)
        self.assertEqual(h.run("claim", b["id"], "--by", "s2").returncode, 0)
        self.assertEqual(h.run("fail", b["id"], "--by", "s2", "--reason", "error").returncode, 0)
        self.assertEqual(h.run("retry", b["id"]).returncode, 0)
        got = h.data()["jobs"][b["id"]]
        self.assertEqual((got["state"], got["attempts"]), ("queued", 1))
        self.assertEqual(h.data()["rev"], 8)

    def test_superseded_takes_a_queued_job_with_no_claim(self):
        a = job()
        h = Home(self).begun([a])
        self.assertEqual(h.run("fail", a["id"], "--by", "s2", "--reason",
                               "superseded").returncode, 0)
        self.assertEqual(h.data()["jobs"][a["id"]]["reason"], "superseded")

    def test_superseded_takes_a_failed_job_by_the_cli_under_the_lock(self):
        a = job(state="failed", reason="error", attempts=1)
        b = job(row="r2", waits_on=[a["id"]])
        h = Home(self).begun([a, b])
        lines = h.run("status").stdout.splitlines()
        self.assertIn("failed with attempts left: %s" % a["id"], lines)
        self.assertEqual(h.run("fail", a["id"], "--by", "s2", "--reason", "superseded",
                               "--if-rev", "0").returncode, 1)
        rev = h.data()["rev"]
        self.assertEqual(h.run("fail", a["id"], "--by", "s2", "--reason", "superseded",
                               "--if-rev", str(rev)).returncode, 0)
        self.assertEqual(h.data()["jobs"][a["id"]]["reason"], "superseded")
        lines = h.run("status").stdout.splitlines()
        self.assertIn("failed with attempts left: none", lines)
        self.assertIn("blocked by a failed job: none", lines)
        self.assertIn("behind a superseded job: %s" % b["id"], lines)
        done = h.run("next")
        self.assertNotIn("blocked by a failed job", done.stderr)
        self.assertIn("behind a superseded job: %s" % b["id"], done.stderr)
        self.refused(h.run("retry", a["id"]), "its purpose is outlived")

    def test_status_names_the_line_doc_of_the_last_probe_done(self):
        h = Home(self).begun([job(sitting="s1", kind="probe", tier="mid")])
        self.assertIn("line doc of the last probe: none", h.run("status").stdout.splitlines())
        old = job(sitting="s1", kind="probe", tier="mid", state="done",
                  result={"line_doc": "doc-old"}, updated=T0)
        new = job(sitting="s2", kind="probe", tier="mid", state="done",
                  result={"line_doc": "doc-new"}, updated=T1)
        h = Home(self).begun([new, old])
        self.assertIn("line doc of the last probe: doc-new (%s, done %s)" % (new["id"], T1),
                      h.run("status").stdout.splitlines())
        self.assertEqual(json.loads(h.run("status", "--json").stdout)["last_probe"]["line_doc"],
                         "doc-new")

    def test_a_board_that_does_not_verify_takes_nothing(self):
        h = Home(self)
        h.put(content([job()], meta=dict(META, cap_full=0)))
        before = h.data()
        self.refused(h.run("claim", "s1-b1-r1-seal", "--by", "s2"), "does not verify")
        self.unchanged(h, before)

    def test_no_board_no_add(self):
        h = Home(self)
        self.refused(h.run("add", "--jobs", h.file("j.json", [])), "run board.py init")
        self.assertFalse(os.path.exists(h.path))


class RevTest(Refusals, unittest.TestCase):
    def test_if_rev_refuses_another_rev(self):
        a = job()
        h = Home(self).begun([a], rev=4)
        before = h.data()
        self.refused(h.run("claim", a["id"], "--by", "s2", "--if-rev", "3"),
                     "the board is at rev 4, not 3")
        self.unchanged(h, before)
        self.assertEqual(h.run("claim", a["id"], "--by", "s2", "--if-rev", "4").returncode, 0)
        self.assertEqual(h.data()["rev"], 5)

    def test_without_it_the_state_under_the_lock_is_the_compare_and_swap(self):
        a = job()
        h = Home(self).begun([a])
        self.assertEqual(h.run("claim", a["id"], "--by", "s2").returncode, 0)
        self.refused(h.run("claim", a["id"], "--by", "s3"), "is claimed, not queued")


class ClockTest(Refusals, unittest.TestCase):
    def test_the_clock_stepped_back_is_refused(self):
        a = job()
        h = Home(self).begun([a], meta=dict(META, stamp=T1))
        before = h.data()
        done = h.run("claim", a["id"], "--by", "s2", at=T0)
        self.refused(done, "earlier than the board's last write at %s" % T1)
        self.assertIn("stepped back", done.stdout)
        self.unchanged(h, before)
        self.assertEqual(h.run("claim", a["id"], "--by", "s2", at=T1).returncode, 0)

    def test_the_module_takes_the_time_as_a_parameter(self):
        b = made([job()], meta=dict(META, stamp=T1))
        with self.assertRaisesRegex(board.Refused, "stepped back"):
            board.claim(b, "s1-b1-r1-seal", "s2", T0)
        self.assertEqual(board.claim(b, "s1-b1-r1-seal", "s2", T2).jobs["s1-b1-r1-seal"]
                         ["updated"], T2)

    def test_a_real_clock_writes_a_real_stamp(self):
        h = Home(self)
        done = h.process("init", "--notebook", "doc:abc")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(board.is_time(h.data()["meta"]["stamp"]))


class LockTest(Refusals, unittest.TestCase):
    def test_two_processes_writing_at_once_lose_no_write(self):
        h = Home(self)
        self.assertEqual(h.process("init", "--notebook", "doc:abc").returncode, 0)
        procs = []
        for n in range(8):
            path = h.file("jobs-%d.json" % n, [given(job(row="r%d" % n))])
            procs.append(subprocess.Popen(
                [sys.executable, "-B", os.path.join(HERE, "board.py"), "add", "--jobs", path],
                cwd=h.project, env=h.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        for p in procs:
            p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0)
        data = h.data()
        self.assertEqual(sorted(data["jobs"]), sorted("s1-b1-r%d-seal" % n for n in range(8)))
        self.assertEqual(data["rev"], 9)
        self.assertEqual(data["meta"]["jobs"], 8)

    def test_a_lock_not_had_in_time_is_refused(self):
        a = job()
        h = Home(self).begun([a])
        before = h.data()
        fd = os.open(h.path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        with mock.patch.object(TOOL, "LOCK_TIMEOUT", 0.2):
            done = h.run("claim", a["id"], "--by", "s2")
        self.refused(done, "the board's lock was not had within 0.2 seconds")
        self.unchanged(h, before)
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual(h.run("claim", a["id"], "--by", "s2").returncode, 0)

    def test_a_read_needs_no_lock(self):
        h = Home(self).begun([job()])
        fd = os.open(h.path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        with mock.patch.object(TOOL, "LOCK_TIMEOUT", 0.2):
            self.assertEqual(h.run("status").returncode, 0)
            self.assertEqual(h.run("next").stdout, "s1-b1-r1-seal\n")


class RepairTest(Refusals, unittest.TestCase):
    def test_a_write_cut_off_between_its_temporary_and_the_rename(self):
        a = job()
        h = Home(self).begun([a])
        before = h.data()
        # what a write killed before its rename leaves: a temporary beside
        # the board, and the board as it stood
        tmp = os.path.join(h.state, ".board.json.cut.tmp")
        with open(tmp, "w") as fh:
            fh.write('{"schema": 2, "rev": 2, "me')
        self.assertEqual(h.board().problems, [])
        self.assertEqual(h.run("next").stdout, a["id"] + "\n")
        done = h.run("verify")
        self.assertEqual(done.returncode, 1)
        self.assertIn("left by a write cut off: run board.py repair", done.stdout)
        done = h.run("repair")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("removed %s" % tmp, done.stdout)
        self.assertFalse(os.path.exists(tmp))
        self.unchanged(h, before)
        self.assertEqual(h.run("verify").returncode, 0)

    def test_it_sets_the_count_right(self):
        h = Home(self).begun([job()], meta=dict(META, jobs=2))
        done = h.run("repair")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("set the count of jobs to 1", done.stdout)
        self.assertEqual((h.data()["meta"]["jobs"], h.data()["rev"]), (1, 2))

    def test_it_refuses_anything_else(self):
        h = Home(self).begun([job(kind="poem")])
        before = h.data()
        self.refused(h.run("repair"), "repair mends a temporary file and the count of jobs alone")
        self.unchanged(h, before)

    def test_a_kill_between_temp_and_rename_in_the_writer_itself(self):
        a = job()
        h = Home(self).begun([a])
        before = h.data()

        def killed(src, dst):
            raise KeyboardInterrupt

        with mock.patch.object(atomic.os, "replace", killed), \
                self.assertRaises(KeyboardInterrupt):
            h.run("claim", a["id"], "--by", "s2")
        self.unchanged(h, before)
        self.assertEqual(atomic.temporaries(h.path), [])


class NextTest(unittest.TestCase):
    def test_runnable_oldest_first_then_by_id(self):
        a = job(row="r1", created=T1)
        b = job(row="r2", created=T0)
        c = job(row="r3", waits_on=[a["id"]])
        h = Home(self).begun([a, b, c])
        self.assertEqual(h.run("next").stdout, "%s\n%s\n" % (b["id"], a["id"]))
        self.assertEqual(json.loads(h.run("next", "--json").stdout),
                         {"runnable": [b["id"], a["id"]], "withheld": []})

    def test_for_an_id_lists_it_and_what_it_waits_on(self):
        rec = job(row="r1", kind="record", created=T1)
        other = job(row="r9", created=T0)
        dep = job(row="r0", kind="fetch", created=T0)
        rev = job(row="r1", kind="review", waits_on=[rec["id"]])
        chk = job(row="r2", kind="check", waits_on=[rev["id"], dep["id"]])
        h = Home(self).begun([rec, other, dep, rev, chk])
        self.assertEqual(h.run("next", "--for", chk["id"]).stdout,
                         "%s\n%s\n" % (dep["id"], rec["id"]))
        self.assertEqual(h.run("next", "--for", rec["id"]).stdout, rec["id"] + "\n")
        self.assertEqual(h.run("next", "--for", other["id"]).stdout, other["id"] + "\n")
        done = h.run("next", "--for", "s1-b1-r7-seal")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no job s1-b1-r7-seal", done.stdout)

    def test_for_a_job_behind_a_failure(self):
        a = job(row="r1", state="failed", reason="error")
        b = job(row="r2", waits_on=[a["id"]])
        h = Home(self).begun([a, b])
        done = h.run("next", "--for", b["id"])
        self.assertEqual(done.stdout, "")
        self.assertIn("blocked by a failed job: %s" % b["id"], done.stderr)

    def test_the_cap_withholds_the_full_tier(self):
        jobs = [job(row="r%d" % n, tier="full", state="claimed", claimed_by="x")
                for n in range(2)] + [job(row="r9", tier="full")]
        h = Home(self).begun(jobs)
        done = h.run("next")
        self.assertEqual(done.stdout, "")
        self.assertIn("withheld by the cap: s1-b1-r9-seal", done.stderr)


class LeaseTest(Refusals, unittest.TestCase):
    def test_take_and_drop(self):
        h = Home(self).begun()
        token = h.take()
        self.assertRegex(token, r"\A[0-9a-f]{16}\Z")
        self.assertEqual(h.data()["meta"]["lease"], lease(T1, token=token))
        self.refused(h.run("lease", "take", "--by", "s2", "--for", "coordinator", at=T1),
                     "taken by s2, stands")
        self.refused(h.run("lease", "take", "--by", "s2"), "--for coordinator")
        self.refused(h.run("lease", "drop", "--by", "s9"), "was taken by s2, not s9")
        self.refused(h.run("lease", "drop", "--by", "coordinator"), "not the standing lease's")
        self.refused(h.run("lease", "drop", "--by", "coordinator", "--lease", TOK),
                     "not the standing lease's")
        self.assertEqual(h.run("lease", "drop", "--by", "coordinator", "--lease",
                               token).returncode, 0)
        self.assertNotIn("lease", h.data()["meta"])
        self.refused(h.run("lease", "drop", "--by", "coordinator", "--lease", token),
                     "no lease stands")

    def test_the_session_that_took_it_drops_it_for_a_coordinator_gone(self):
        h = Home(self).begun()
        h.take()
        self.assertEqual(h.run("lease", "drop", "--by", "s2").returncode, 0)
        self.assertNotIn("lease", h.data()["meta"])

    def test_a_take_is_for_the_coordinator_alone(self):
        h = Home(self).begun()
        done = h.run("lease", "take", "--by", "s2", "--for", "s3")
        self.assertNotEqual(done.returncode, 0)
        with self.assertRaisesRegex(board.Refused, "for the coordinator alone"):
            board.take_lease(made(), "s2", T1, TOK, holder="s3")

    def test_no_output_carries_the_token(self):
        a = job(state="claimed", claimed_by="coordinator", lease=board.lease_print(TOK))
        h = Home(self).begun([a], meta=dict(META, lease=lease(T0, [a["id"]])))
        for args in (("status",), ("status", "--json"), ("show", a["id"]), ("verify",),
                     ("next",)):
            with self.subTest(args=args):
                done = h.run(*args)
                self.assertNotIn(TOK, done.stdout + done.stderr)
        self.assertNotIn("token", json.loads(h.run("status", "--json").stdout)["lease"])

    def test_a_claim_made_under_a_lapsed_lease_is_marked_by_no_other(self):
        """A new launch's token marks nothing a lapsed launch claimed: that
        job goes back by release."""
        a = job()
        h = Home(self).begun([a])
        old = h.take(at=T0)
        h.run("claim", a["id"], "--by", "coordinator", "--lease", old, at=T0)
        self.assertEqual(h.data()["jobs"][a["id"]]["lease"], board.lease_print(old))
        self.assertNotIn(old, json.dumps(h.data()["jobs"]))
        new = h.take(at=T2)
        result = h.file("r.json", {"reply": "/x"})
        self.refused(h.run("done", a["id"], "--by", "coordinator", "--result", result,
                           "--lease", new, at=T2), "claimed under another lease")
        self.refused(h.run("fail", a["id"], "--by", "coordinator", "--reason", "helper",
                           "--lease", new, at=T2), "claimed under another lease")
        h.run("release", a["id"], "--older-than", "60", at=T2)
        self.assertNotIn("lease", h.data()["jobs"][a["id"]])

    def test_a_lease_older_than_the_bound_may_be_taken(self):
        h = Home(self).begun(meta=dict(META, lease=lease(T0)))
        token = h.take(at=T2)
        self.assertEqual(h.data()["meta"]["lease"]["at"], T2)
        self.assertNotEqual(token, TOK)

    def test_a_coordinator_s_claim_needs_the_lease_and_its_token_and_renews_it(self):
        a = job()
        h = Home(self).begun([a])
        done = h.run("claim", a["id"], "--by", "coordinator")
        self.refused(done, "holds no lease: the speaking session takes one for it")
        self.assertNotIn("lease take --by coordinator", done.stdout)
        token = h.take(at=T0)
        self.refused(h.run("claim", a["id"], "--by", "coordinator"), "not the standing lease's")
        self.refused(h.run("claim", a["id"], "--by", "coordinator", "--lease", TOK),
                     "not the standing lease's")
        self.assertEqual(h.run("claim", a["id"], "--by", "coordinator", "--lease", token,
                               at=T1).returncode, 0)
        self.assertEqual(h.data()["meta"]["lease"], lease(T1, [a["id"]], token=token))
        result = h.file("r.json", {"reply": "/x"})
        self.refused(h.run("done", a["id"], "--by", "coordinator", "--result", result),
                     "not the standing lease's")
        h.run("done", a["id"], "--by", "coordinator", "--result", result, "--lease", token,
              "--helper", h.helper(), at=T2)
        self.assertEqual(h.data()["meta"]["lease"]["at"], T2)

    def test_a_coordinator_refused_take_cannot_use_the_first_s_lease(self):
        """The second launch, its take refused, has no token: it claims
        nothing, marks nothing and drops nothing of the first's."""
        a, b = job(row="r1"), job(row="r2", state="claimed", claimed_by="coordinator")
        h = Home(self).begun([a, b])
        first = h.take()
        self.refused(h.run("lease", "take", "--by", "s2", "--for", "coordinator"),
                     "one coordinator at a time")
        for args in (("claim", a["id"], "--by", "coordinator"),
                     ("fail", b["id"], "--by", "coordinator", "--reason", "helper"),
                     ("lease", "drop", "--by", "coordinator")):
            with self.subTest(args=args):
                self.refused(h.run(*args), "not the standing lease's")
        self.assertEqual(h.data()["meta"]["lease"]["token"], first)

    def test_a_launch_whose_lease_was_taken_over_marks_nothing(self):
        """A helper ran past the bound and a second launch took the lease: the
        first launch's later marks and drop carry the old token, and are
        refused, so none counts under the second's lease or ends it."""
        a = job(state="claimed", claimed_by="coordinator")
        h = Home(self).begun([a], meta=dict(META, lease=lease(T0, [a["id"]])))
        second = h.take(at=T2)
        result = h.file("r.json", {"reply": "/x"})
        self.refused(h.run("done", a["id"], "--by", "coordinator", "--result", result,
                           "--lease", TOK, at=T2), "not the standing lease's")
        self.refused(h.run("lease", "drop", "--by", "coordinator", "--lease", TOK, at=T2),
                     "not the standing lease's")
        self.assertEqual(h.data()["meta"]["lease"]["token"], second)
        self.assertEqual(h.data()["meta"]["lease"]["jobs"], [])

    def test_one_launch_claims_at_most_five(self):
        jobs = [job(row="r%d" % n) for n in range(6)]
        h = Home(self).begun(jobs)
        token = h.take()
        for j in jobs[:5]:
            self.assertEqual(h.run("claim", j["id"], "--by", "coordinator", "--lease",
                                   token).returncode, 0)
        self.refused(h.run("claim", jobs[5]["id"], "--by", "coordinator", "--lease", token),
                     "5 jobs were claimed under this lease")

    def test_a_drain_never_spans_record_to_review_nor_seal_to_grade(self):
        for first, then in (("record", "review"), ("seal", "grade")):
            with self.subTest(first=first):
                a = job(row="r1", kind=first)
                b = job(row="r1", kind=then, waits_on=[a["id"]])
                c = job(row="r2", kind=then)
                h = Home(self).begun([a, b, c])
                token = h.take(at=T0)
                h.run("claim", a["id"], "--by", "coordinator", "--lease", token, at=T0)
                h.run("done", a["id"], "--by", "coordinator", "--result",
                      h.file("r.json", {"reply": "/x"}), "--lease", token,
                      "--helper", h.helper(), at=T0)
                self.refused(h.run("claim", b["id"], "--by", "coordinator", "--lease", token,
                                   at=T0), "never held the %s's reply" % first)
                # another row's is not this launch's pair
                self.assertEqual(h.run("claim", c["id"], "--by", "coordinator", "--lease",
                                       token, at=T0).returncode, 0)
                # the launch drops its lease and cannot take another of its own
                h.run("lease", "drop", "--by", "coordinator", "--lease", token, at=T0)
                self.refused(h.run("lease", "take", "--by", "coordinator", "--for",
                                   "coordinator", at=T0), "takes no lease for itself")
                # a second launch, its token the speaker's, takes the review at once
                again = h.take(at=T0)
                self.assertEqual(h.data()["meta"]["lease"]["jobs"], [])
                self.assertEqual(h.run("claim", b["id"], "--by", "coordinator", "--lease",
                                       again, at=T0).returncode, 0)

    def test_release_clears_a_quiet_lease_and_one_job_by_id(self):
        a = job(row="r1", state="claimed", claimed_by="coordinator", updated=T0)
        b = job(row="r2", state="claimed", claimed_by="coordinator", updated=T0)
        h = Home(self).begun([a, b], meta=dict(META, lease=lease(T0, [a["id"], b["id"]])))
        done = h.run("release", a["id"], "--older-than", "60")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("released %s" % a["id"], done.stdout)
        self.assertIn("cleared the lease", done.stdout)
        data = h.data()
        self.assertEqual(data["jobs"][a["id"]]["state"], "queued")
        self.assertEqual(data["jobs"][b["id"]]["state"], "claimed")
        self.assertNotIn("lease", data["meta"])
        self.refused(h.run("release", a["id"], "--older-than", "60"), "is queued, not claimed")

    def test_release_of_one_not_quiet_is_refused(self):
        a = job(state="claimed", claimed_by="x", updated=T1)
        h = Home(self).begun([a], meta=dict(META, stamp=T1))
        self.refused(h.run("release", a["id"], "--older-than", "600", at=T1),
                     "not more than 600 seconds")

    def test_release_of_all_and_the_limit(self):
        a = job(row="r1", state="claimed", claimed_by="x", updated=T0)
        b = job(row="r2", state="claimed", claimed_by="x", updated=T0, attempts=3)
        h = Home(self).begun([a, b])
        h.run("release", "--older-than", "60")
        data = h.data()["jobs"]
        self.assertEqual((data[a["id"]]["state"], data[a["id"]]["attempts"]), ("queued", 1))
        self.assertEqual((data[b["id"]]["state"], data[b["id"]]["reason"]), ("failed", "timeout"))
        done = h.run("release", "--older-than", "60")
        self.assertIn("nothing to write", done.stderr)


class RestoreTest(Refusals, unittest.TestCase):
    def restored(self, jobs):
        h = Home(self).begun(jobs)
        board.mark_restored(h.state, T0, T1)
        return h

    def test_while_the_mark_stands_add_and_claim_refuse(self):
        a = job(row="r1")
        h = self.restored([a])
        before = h.data()
        self.refused(h.run("claim", a["id"], "--by", "s2"), "restored from a copy of %s" % T0)
        self.refused(h.run("add", "--jobs", h.file("j.json", [given(job(row="r2"))])),
                     "until then add, claim, init and import refuse")
        self.unchanged(h, before)
        self.assertIn("not reconciled", h.run("verify").stdout)
        self.assertIn("not reconciled", h.run("status").stdout)

    def test_reconcile_supersedes_every_job_not_done_and_clears_the_mark(self):
        jobs = [job(row="r1", state="done", claimed_by="coordinator"),
                job(row="r2"), job(row="r3", state="claimed", claimed_by="coordinator"),
                job(row="r4", state="waiting"), job(row="r5", state="failed", reason="error")]
        lease_ = lease(T0)
        h = Home(self).begun(jobs, meta=dict(META, lease=lease_))
        board.mark_restored(h.state, T0, T1)
        done = h.run("reconcile", "--by", "s3")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(done.stdout.splitlines(),
                         ["superseded s1-b1-r2-seal", "superseded s1-b1-r3-seal",
                          "superseded s1-b1-r4-seal", "the restore's mark cleared"])
        data = h.data()
        self.assertEqual(data["jobs"]["s1-b1-r1-seal"]["state"], "done")
        self.assertEqual(data["jobs"]["s1-b1-r5-seal"]["reason"], "error")
        for row in ("r2", "r3", "r4"):
            self.assertEqual(data["jobs"]["s1-b1-%s-seal" % row]["reason"], "superseded")
        self.assertNotIn("lease", data["meta"])
        self.assertIsNone(board.restored(h.state))
        self.assertEqual(h.run("verify").returncode, 0)
        self.refused(h.run("reconcile", "--by", "s3"), "carries no mark of a restore")

    def test_persist_s_restore_leaves_the_mark(self):
        from hypo import persist
        tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        dest = os.path.join(tmp, "dest")
        copy = os.path.join(dest, "p", "state")
        os.makedirs(copy, mode=0o700)
        os.chmod(dest, 0o700)
        with open(os.path.join(copy, board.FILE), "w") as fh:
            json.dump(content([job()]), fh)
        target = os.path.join(tmp, "state")
        persist.restore({"destination": dest}, "p", "state", target, T1)
        self.assertEqual(board.restored(target)["restored_at"], T1)
        # a copy that holds no board leaves the mark all the same
        os.remove(os.path.join(copy, board.FILE))
        with open(os.path.join(copy, "inhand.json"), "w") as fh:
            fh.write("{}")
        other = os.path.join(tmp, "state2")
        persist.restore({"destination": dest}, "p", "state", other, T1)
        self.assertIsNotNone(board.restored(other))

    def test_a_reconcile_with_nothing_open_still_takes_off_the_lease(self):
        h = Home(self).begun([job(state="done", claimed_by="coordinator")],
                             meta=dict(META, lease=lease(T0)))
        board.mark_restored(h.state, T0, T1)
        done = h.run("reconcile", "--by", "s3")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertNotIn("lease", h.data()["meta"])
        self.assertEqual(h.data()["meta"]["reconciled"], {"by": "s3", "at": T1})
        self.assertEqual(h.data()["rev"], 2)
        self.assertIsNone(board.restored(h.state))

    def test_a_restore_with_no_board_reconciles_the_mark_alone_and_bars_init_till_then(self):
        h = Home(self)
        board.mark_restored(h.state, T0, T1)
        self.refused(h.run("init", "--notebook", "doc:abc"), "not reconciled")
        self.assertFalse(os.path.exists(h.path))
        done = h.run("reconcile", "--by", "s3")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("nothing of a board lost since is known", done.stdout)
        self.assertIsNone(board.restored(h.state))
        self.assertEqual(h.run("init", "--notebook", "doc:abc").returncode, 0)


class RestampTest(Refusals, unittest.TestCase):
    def test_a_stamp_ahead_of_the_clock_refuses_every_write_until_restamped(self):
        a = job(state="claimed", claimed_by="x", updated=T0)
        h = Home(self).begun([a], meta=dict(META, stamp=T2))
        board.mark_restored(h.state, T0, T1)
        for args in (("release", "--older-than", "60"), ("reconcile", "--by", "s3")):
            with self.subTest(args=args):
                self.refused(h.run(*args, at=T1), "stepped back")
        done = h.run("restamp", "--by", "s3", at=T1)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("restamped: %s, ahead of the clock, to %s" % (T2, T1), done.stdout)
        meta = h.data()["meta"]
        self.assertEqual(meta["stamp"], T1)
        self.assertEqual(meta["restamped"], {"by": "s3", "at": T1, "from": T2})
        self.assertEqual(h.data()["jobs"][a["id"]]["updated"], T0)
        self.assertEqual(h.run("reconcile", "--by", "s3", at=T1).returncode, 0)
        self.refused(h.run("restamp", "--by", "s3", at=T1), "not ahead of the clock")

    def test_restamp_takes_off_a_lease_renewed_ahead_of_the_clock(self):
        h = Home(self).begun(meta=dict(META, stamp=T2, lease=lease(T2)))
        done = h.run("restamp", "--by", "s3", at=T1)
        self.assertIn("took off the lease of coordinator, renewed at %s" % T2, done.stdout)
        self.assertNotIn("lease", h.data()["meta"])
        h.take(at=T1)


class VerifyWarningTest(unittest.TestCase):
    def test_verify_warns_of_a_network_filesystem_and_does_not_fail(self):
        h = Home(self).begun()
        with mock.patch.object(TOOL.state, "on_network", lambda path: "nfs4"):
            done = h.run("verify")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("WARNING: $STATE stands on a network filesystem (nfs4)", done.stderr)


class RefusalsTest(Refusals, unittest.TestCase):
    """The module's refusals, each as it stood before the board was a file."""

    def test_claim_refused_at_the_cap_and_for_a_wait_not_done(self):
        held = [job(row="r%d" % n, tier="full", state="claimed", claimed_by="x")
                for n in range(2)]
        full = job(row="r9", tier="full")
        a = job(row="r5")
        b = job(row="r6", waits_on=[a["id"]])
        found = made(held + [full, a, b])
        with self.assertRaisesRegex(board.Refused, "the cap is reached: 2 of the full tier"):
            board.claim(found, full["id"], "s2", T1)
        with self.assertRaisesRegex(board.Refused, "waits on %s, not done" % a["id"]):
            board.claim(found, b["id"], "s2", T1)
        self.assertEqual(board.claim(made([full]), full["id"], "s2", T1)
                         .jobs[full["id"]]["state"], "claimed")
        one = job(row="r8", tier="full", state="claimed", claimed_by="x")
        with self.assertRaisesRegex(board.Refused, "the cap is reached: 1 of the full tier"):
            board.claim(made([full, one], meta=dict(META, cap_full=1)), full["id"], "s2", T1)

    def test_retry_off_failed_and_at_the_limit(self):
        with self.assertRaisesRegex(board.Refused, "is queued, not failed"):
            board.retry(made([job()]), "s1-b1-r1-seal", T1)
        with self.assertRaisesRegex(board.Refused, "at the limit of 3 attempts"):
            board.retry(made([job(state="failed", reason="error", attempts=3)]),
                        "s1-b1-r1-seal", T1)

    def test_wait_and_resume_in_the_wrong_state(self):
        with self.assertRaisesRegex(board.Refused, "is waiting, not queued"):
            board.wait(made([job(state="waiting")]), "s1-b1-r1-seal", T1)
        with self.assertRaisesRegex(board.Refused, "is queued, not waiting"):
            board.resume(made([job()]), "s1-b1-r1-seal", T1)

    def test_done_and_fail_on_a_job_not_claimed_and_an_unknown_reason(self):
        found = made([job()])
        with self.assertRaisesRegex(board.Refused, "is queued, not claimed"):
            board.done(found, "s1-b1-r1-seal", "s2", {}, T1)
        with self.assertRaisesRegex(board.Refused, "is queued, not claimed"):
            board.fail(found, "s1-b1-r1-seal", "s2", "error", T1)
        with self.assertRaisesRegex(board.Refused, "the reason 'bored' is not one of"):
            board.fail(made([job(state="claimed", claimed_by="s2")]), "s1-b1-r1-seal", "s2",
                       "bored", T1)

    def test_superseded_passes_neither_the_cap_nor_a_claim(self):
        claimed = job(row="r1", state="claimed", claimed_by="x")
        with self.assertRaisesRegex(board.Refused, "claimed by x, not s2"):
            board.fail(made([claimed]), claimed["id"], "s2", "superseded", T1)
        held = [job(row="r%d" % n, tier="full", state="claimed", claimed_by="x")
                for n in range(2)]
        full = job(row="r9", tier="full")
        got = board.fail(made(held + [full]), full["id"], "s2", "superseded", T1)
        self.assertEqual(board.claimed_full(got), 2)

    def test_superseded_takes_a_failed_job_and_no_retry_is_offered(self):
        failed = job(row="r1", state="failed", reason="error", attempts=1)
        after = job(row="r2", waits_on=[failed["id"]])
        found = made([failed, after])
        self.assertEqual(board.retryable(found), [failed["id"]])
        self.assertEqual(board.blocked(found), [after["id"]])
        got = board.fail(found, failed["id"], "s2", "superseded", T1)
        self.assertEqual((got.jobs[failed["id"]]["state"], got.jobs[failed["id"]]["reason"],
                          got.jobs[failed["id"]]["attempts"]), ("failed", "superseded", 1))
        self.assertEqual(board.retryable(got), [])
        self.assertEqual(board.blocked(got), [])
        self.assertEqual(board.behind_superseded(got), [after["id"]])
        with self.assertRaisesRegex(board.Refused, "its purpose is outlived"):
            board.retry(got, failed["id"], T1)
        with self.assertRaisesRegex(board.Refused, "failed superseded already"):
            board.fail(got, failed["id"], "s2", "superseded", T1)
        with self.assertRaisesRegex(board.Refused, "is failed, not claimed"):
            board.fail(found, failed["id"], "s2", "error", T1)
        found_status = board.status(got)
        self.assertEqual(found_status["retryable"], [])
        self.assertEqual(found_status["behind_superseded"], [after["id"]])

    def test_add_twice_in_one_file_a_skip_and_a_cycle(self):
        a = job()
        with self.assertRaisesRegex(board.Refused, "given twice with different fields"):
            board.add(made(), [given(a), dict(given(a), tier="full")], T1)
        self.assertEqual(board.add(made(), [given(a), given(a)], T1)[1], [a["id"]])
        b = job(row="r2", waits_on=[a["id"], "s1-b1-r3-seal"])
        c = job(row="r3")
        found = made([a, b, c])
        moved = dict(given(b), waits_on=["s1-b1-r3-seal", a["id"]])
        self.assertEqual(board.add(found, [moved, given(c)], T1)[1], [])
        x = job(row="x1", waits_on=["s1-b1-x2-seal"])
        y = job(row="x2", waits_on=["s1-b1-x1-seal"])
        with self.assertRaisesRegex(board.Refused, "would run in a cycle"):
            board.add(made(), [given(x), given(y)], T1)

    def test_release_bounds(self):
        a = job(state="claimed", claimed_by="x", updated=T0)
        with self.assertRaisesRegex(board.Refused, "--older-than is not a whole number"):
            board.release(made([a]), -1, T1)
        # exactly the limit of seconds is not more than it
        at = "2030-01-02T03:05:05Z"
        self.assertEqual(board.release(made([a]), 60, at)[1], [])
        # a claim updated after now is not quiet
        late = job(state="claimed", claimed_by="x", updated=T2)
        self.assertEqual(board.release(made([late]), 0, T2)[1], [])

    def test_oldest_is_by_the_time_not_its_spelling(self):
        a = job(row="r1", created="2030-01-02T03:04:05Z")
        b = job(row="r2", created="2030-01-02T03:04:04Z")
        self.assertEqual(board.runnable(made([a, b]))[0], [b["id"], a["id"]])

    def test_shape_of_meta_lease_and_job(self):
        cases = [
            (dict(META, max_attempts=-1), "meta max_attempts"),
            (dict(META, notebook="a b"), "notebook is not an address"),
            (dict(META, stamp="soon"), "stamp is not an ISO 8601"),
            (dict(META, lease=dict(lease(), token="X")), "lease token is not a token"),
            (dict(META, lease=dict(lease(), at="soon")), "lease at"),
            (dict(META, lease=dict(lease(), jobs=["nope"])), "lease jobs"),
            (dict(META, lease=dict(lease(), extra=1)), "lease carries an unknown field"),
            (dict(META, lease=dict(lease(), taken_by="a b")), "lease taken_by"),
            (dict(META, reconciled={"by": "s3"}), "reconciled at"),
            (dict(META, restamped={"by": "s3", "at": T0}), "restamped from"),
        ]
        for meta, words in cases:
            with self.subTest(words=words):
                _, _, _, problems = board.problems_of(content(meta=meta))
                self.assertTrue(any(words in p for p in problems), problems)
        for j, words in ((job(state="claimed", claimed_by="two words"), "claimed_by"),
                         (job(state="failed", reason="bored"), "reason 'bored'"),
                         (job(attempts=1.0), "attempts"),
                         (job(updated="yesterday"), "updated is not")):
            with self.subTest(words=words):
                _, _, _, problems = board.problems_of(content([j]))
                self.assertTrue(any(words in p for p in problems), problems)


class ImportRefusalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.dir = os.path.join(self.tmp, "export")
        os.makedirs(os.path.join(self.dir, "meta"))
        os.makedirs(os.path.join(self.dir, "jobs"))
        self.put("meta", "board", {"schema": 1, "cap_full": 2, "max_attempts": 3,
                                   "notebook": "doc:abc", "claims": 0, "jobs": 1})
        self.put("jobs", "s1-b1-r1-seal", job())
        self.versions = self.write({"meta/board": 1, "jobs/s1-b1-r1-seal": 1})

    def put(self, coll, doc, data):
        os.makedirs(os.path.join(self.dir, coll), exist_ok=True)
        with open(os.path.join(self.dir, coll, doc + ".json"), "w") as fh:
            json.dump(data, fh)

    def write(self, data):
        path = os.path.join(self.tmp, "versions.json")
        with open(path, "w") as fh:
            json.dump(data, fh)
        return path

    def problems(self):
        return board.load_export(self.dir, self.versions)[2]

    def test_a_sound_export_has_no_problem(self):
        self.assertEqual(self.problems(), [])

    def test_each_refusal(self):
        os.remove(self.versions)
        self.assertTrue(any("versions file cannot be read" in p for p in self.problems()))
        self.versions = self.write({"meta/board": 1})
        self.assertTrue(any("does not name jobs/s1-b1-r1-seal" in p for p in self.problems()))
        self.versions = self.write({"meta/board": 1, "jobs/s1-b1-r1-seal": 1})
        self.put("notes", "n1", {})
        self.put("meta", "other", {})
        found = self.problems()
        self.assertTrue(any("unknown collection notes" in p for p in found), found)
        self.assertTrue(any("unknown document meta/other" in p for p in found), found)
        shutil.rmtree(os.path.join(self.dir, "notes"))
        os.remove(os.path.join(self.dir, "meta", "other.json"))
        self.put("meta", "board", {"schema": 2, "cap_full": 2, "max_attempts": 3,
                                   "notebook": "doc:abc", "claims": 0, "jobs": 1})
        self.assertTrue(any("schema is 2, not 1" in p for p in self.problems()))
        with self.assertRaisesRegex(board.Refused, "the export does not verify"):
            board.import_export(board.Board(None, {}, 0, []), self.dir, self.versions, T1)
        shutil.rmtree(self.dir)
        self.assertTrue(any("no export directory" in p for p in self.problems()))


class ImportTest(Refusals, unittest.TestCase):
    def export(self, h, jobs, meta_jobs=None):
        where = os.path.join(h.tmp, "export")
        os.makedirs(os.path.join(where, "meta"))
        os.makedirs(os.path.join(where, "jobs"))
        meta = {"schema": 1, "cap_full": 2, "max_attempts": 3, "notebook": "doc:abc",
                "claims": 7, "jobs": len(jobs) if meta_jobs is None else meta_jobs}
        with open(os.path.join(where, "meta", "board.json"), "w") as fh:
            json.dump(meta, fh)
        versions = {"meta/board": 3}
        for j in jobs:
            with open(os.path.join(where, "jobs", j["id"] + ".json"), "w") as fh:
                json.dump(j, fh)
            versions["jobs/" + j["id"]] = 2
        return where, h.file("versions.json", versions)

    def test_the_old_shape_is_taken_where_no_board_stands(self):
        h = Home(self)
        a, b = job(row="r1", state="done"), job(row="r2", waits_on=["s1-b1-r1-seal"])
        where, versions = self.export(h, [a, b])
        done = h.run("import", where, "--versions", versions)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("imported 2 job(s)", done.stdout)
        data = h.data()
        self.assertEqual(data["rev"], 1)
        self.assertEqual(data["jobs"], {a["id"]: a, b["id"]: b})
        self.assertEqual(data["meta"], {"cap_full": 2, "max_attempts": 3, "notebook": "doc:abc",
                                        "jobs": 2, "stamp": T1})
        self.assertEqual(h.run("verify").returncode, 0)
        self.refused(h.run("import", where, "--versions", versions), "a board stands already")

    def test_a_partial_export_is_refused(self):
        h = Home(self)
        where, versions = self.export(h, [job()], meta_jobs=3)
        self.refused(h.run("import", where, "--versions", versions), "the export is partial")
        self.assertFalse(os.path.exists(h.path))


class StatusTest(unittest.TestCase):
    def test_counts_waits_blocks_fit_rev_and_lease(self):
        a = job(row="r1", state="failed", reason="error")
        b = job(row="r2", waits_on=[a["id"]])
        c = job(row="r3", state="waiting")
        d = job(row="r4", state="failed", reason="superseded")
        lease_ = lease(T0)
        h = Home(self).begun([a, b, c, d], meta=dict(META, lease=lease_), rev=7)
        lines = h.run("status").stdout.splitlines()
        self.assertEqual(lines[0], "rev 7, last written %s" % T0)
        self.assertEqual(lines[1], "lease: coordinator, renewed %s, 0 job(s) claimed under it"
                         % T0)
        self.assertIn("waiting on the principal: %s" % c["id"], lines)
        self.assertIn("blocked by a failed job: %s" % b["id"], lines)
        self.assertIn("fit seal: failed 1, retried 0", lines)
        got = json.loads(h.run("status", "--json").stdout)
        self.assertEqual((got["rev"], got["restored"]), (7, None))

    def test_show_prints_one_job(self):
        a = job()
        h = Home(self).begun([a])
        self.assertEqual(json.loads(h.run("show", a["id"]).stdout), a)
        self.assertEqual(h.run("show", "s1-b1-r9-seal").returncode, 1)


class MoveTest(unittest.TestCase):
    def test_unfinished_names_what_a_move_would_strand_and_why(self):
        h = Home(self)
        self.assertIsNone(board.unfinished(h.path))
        h.begun([job(state="done")])
        self.assertIsNone(board.unfinished(h.path))
        h.begun([job()])
        self.assertIn("$SCRATCH a move leaves", board.unfinished(h.path))
        self.assertIsNone(board.unfinished(h.path, state_moves=True, scratch_moves=False))
        h.begun([job(state="claimed", claimed_by="x")])
        self.assertIn("while $STATE is copied",
                      board.unfinished(h.path, state_moves=True, scratch_moves=False))
        h.begun(meta=dict(META, lease=lease()))
        for moves in ((True, False), (False, True)):
            self.assertIn("lease stands", board.unfinished(h.path, *moves))


class UsageTest(unittest.TestCase):
    def test_the_mode_table_is_in_the_help(self):
        done = run("board.py", "--help")
        self.assertEqual(done.returncode, 0)
        self.assertIn("release [ID] --older-than SECONDS", done.stdout)
        self.assertIn("next [--for ID] [--json]", done.stdout)
        done = run("board.py", "claim", "--help")
        self.assertIn("the job's id", done.stdout)
        self.assertNotIn("--now", done.stdout)


if __name__ == "__main__":
    unittest.main()


class ScanTest(Refusals, unittest.TestCase):
    """At done, a seal, lead or compare the coordinator ran is held to a
    transcript whose tool results carry no sealed prediction's mark."""

    def marked_done(self, kind, helper):
        a = job(kind=kind)
        h = Home(self).begun([a])
        token = h.take(at=T0)
        h.run("claim", a["id"], "--by", "coordinator", "--lease", token, at=T0)
        result = h.file("r.json", {"reply": "/x"})
        args = [a["id"], "--by", "coordinator", "--result", result, "--lease", token]
        return h, a, h.run("done", *(args + [w for w in helper(h)]), at=T1)

    def test_a_clean_transcript_is_done(self):
        for kind in ("seal", "lead", "compare"):
            with self.subTest(kind=kind):
                h, a, done = self.marked_done(kind, lambda h: ["--helper", h.helper()])
                self.assertEqual(done.returncode, 0, done.stdout)
                self.assertEqual(h.data()["jobs"][a["id"]]["state"], "done")

    def test_a_mark_that_reached_the_helper_fails_the_job(self):
        reached = "note · Sealed\u00a0Prediction (Claude's): the user would refuse"
        h, a, done = self.marked_done("seal", lambda h: ["--helper", h.helper(reached=reached)])
        self.assertEqual(done.returncode, 1)
        self.assertIn("a sealed prediction's mark reached it, in t1", done.stdout)
        self.assertNotIn("refuse", done.stdout)
        got = h.data()["jobs"][a["id"]]
        self.assertEqual((got["state"], got["reason"]), ("failed", "helper"))

    def test_a_compare_hit_is_failed_superseded_and_never_retried(self):
        reached = "a note · sealed prediction (Claude's): the user would refuse"
        h, a, done = self.marked_done("compare",
                                      lambda h: ["--helper", h.helper(reached=reached)])
        self.assertEqual(done.returncode, 1)
        got = h.data()["jobs"][a["id"]]
        self.assertEqual((got["state"], got["reason"]), ("failed", "superseded"))
        self.refused(h.run("retry", a["id"]), "not run again")

    def test_no_transcript_fails_the_job_and_no_helper_is_refused(self):
        h, a, done = self.marked_done("lead", lambda h: ["--helper", "nobody"])
        self.assertEqual(done.returncode, 1)
        self.assertIn("cannot be scanned", done.stdout)
        self.assertEqual(h.data()["jobs"][a["id"]]["state"], "failed")
        h, a, done = self.marked_done("compare", lambda h: [])
        self.refused(done, "is marked done with --helper")
        self.assertEqual(h.data()["jobs"][a["id"]]["state"], "claimed")

    def test_other_kinds_are_not_scanned(self):
        h, a, done = self.marked_done("record", lambda h: [])
        self.assertEqual(done.returncode, 0, done.stdout)
