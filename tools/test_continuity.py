"""The durable state of a sitting and its check: `state.py`, the work in
hand kept in `$STATE` (`inhand.py` and the hook that prints it), `card.py
clear`, a line's `pr`, `continuity.py check` and `persist.py backup`, each
run as a process where it is one."""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from hypo import card, lines

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
HOOKS = os.path.join(ROOT, "hooks")
T = "2030-01-02T03:04:05Z"
LATER = "2030-01-03T03:04:05Z"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "x", "conventions": "wording"}, fh)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT",
                                 "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID")}
        self.env["HOME"] = os.path.join(self.tmp, "home")
        self.state = os.path.join(self.tmp, "durable", "state")

    def tool(self, name, *args, code=0, cwd=None):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, name)] + list(args),
                              cwd=cwd or self.project, capture_output=True, text=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        return done

    def hook(self, name, call, *args):
        call = dict(call)
        call.setdefault("cwd", self.project)
        done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, name)] + list(args),
                              input=json.dumps(call).encode(), capture_output=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.decode()

    def write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            if isinstance(data, str):
                fh.write(data)
            else:
                json.dump(data, fh)
        return path


class StateTest(Base):
    def test_where_refuses_until_set_and_then_prints_it(self):
        self.assertIn("REFUSED:", self.tool("state.py", "where", code=1).stderr)
        self.assertEqual(self.tool("state.py", "set", self.state).stdout.strip(),
                         os.path.realpath(self.state))
        self.assertEqual(self.tool("state.py", "where").stdout.strip(),
                         os.path.realpath(self.state))
        self.assertEqual(stat.S_IMODE(os.stat(self.state).st_mode), 0o700)
        config = os.path.join(self.env["HOME"], ".claude", "principal", "state.json")
        with open(config) as fh:
            self.assertEqual(json.load(fh), {"projects": {os.path.realpath(self.project):
                                                          os.path.realpath(self.state)},
                                             "sittings": {}})
        self.assertEqual(stat.S_IMODE(os.stat(config).st_mode), 0o600)

    def test_set_refuses_a_place_in_a_checkout_the_project_or_relative(self):
        self.tool("state.py", "set", "relative/state", code=1)
        self.tool("state.py", "set", os.path.join(self.project, "state"), code=1)
        checkout = os.path.join(self.tmp, "checkout")
        os.makedirs(os.path.join(checkout, ".git"))
        said = self.tool("state.py", "set", os.path.join(checkout, "state"), code=1).stderr
        self.assertIn("checkout", said)
        self.tool("state.py", "where", code=1)

    def test_the_open_sitting_s_scratch_is_recorded_and_found_again(self):
        self.tool("state.py", "scratch", code=1)
        scratch = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.assertEqual(self.tool("state.py", "open", "s203001020304", scratch).stdout,
                         "s203001020304\n%s\n" % scratch)
        self.assertEqual(self.tool("state.py", "scratch").stdout,
                         "s203001020304\n%s\n" % scratch)
        # the same sitting again is a resume; another is refused while it is open
        self.tool("state.py", "open", "s203001020304", scratch)
        self.tool("state.py", "open", "s203001020305", scratch, code=1)
        self.assertEqual(self.tool("state.py", "close").stdout, "closed: s203001020304\n")
        self.tool("state.py", "close", code=1)
        self.tool("state.py", "scratch", code=1)

    def test_a_scratch_the_harness_may_clear_is_refused(self):
        for bad in (os.path.join(self.tmp, "claude-1", "p", "scratchpad", "s"),
                    os.path.join(self.project, "s"), "relative/s",
                    os.path.join(self.tmp, "a b")):
            self.tool("state.py", "open", "s203001020304", bad, code=1)
        self.tool("state.py", "open", "s1", os.path.join(self.tmp, "s"), code=1)

    def test_outside_a_project_it_refuses(self):
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        self.tool("state.py", "where", code=1, cwd=other)


class InhandStateTest(Base):
    def setUp(self):
        super().setUp()
        self.tool("state.py", "set", self.state)
        self.state = os.path.realpath(self.state)

    def test_the_list_is_the_project_s_and_a_new_session_sees_it(self):
        self.assertEqual(self.tool("inhand.py", "add", self.state, "a reviewer of the build",
                                   "--at", T, "--session", "sess-a").stdout.strip(), "w1")
        self.tool("inhand.py", "add", self.state, "the evening bell", "--schedule", "--at", T,
                  "--session", "sess-a")
        call = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "sess-b"}
        said = self.hook("brief-session.py", call, "inhand")
        self.assertIn("Work in hand of session sess-b", said)
        self.assertIn("- w1 (since %s, " % T, said)
        self.assertIn("; session sess-a) a reviewer of the build", said)
        self.assertIn("- s2 (since %s, " % T, said)
        self.assertIn(os.path.join(self.state, "inhand.json"), said)
        # the new session takes off what the old one left
        self.tool("inhand.py", "done", self.state, "w1", "--session", "sess-b")
        said = self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact",
                                                  "trigger": "auto", "session_id": "sess-b"})
        self.assertNotIn("a reviewer of the build", said)
        self.assertIn("the evening bell", said)

    def test_every_change_raises_the_count_and_the_export_carries_it(self):
        self.tool("inhand.py", "add", self.state, "one", "--at", T, "--session", "sess-a")
        self.tool("inhand.py", "add", self.state, "two", "--at", T, "--session", "sess-a")
        self.tool("inhand.py", "done", self.state, "w1", "--session", "sess-a")
        self.tool("inhand.py", "job", self.state, "bell-check", "--made", T,
                  "--session", "sess-a")
        out = os.path.join(self.tmp, "scratch", "speaker", "session")
        printed = self.tool("inhand.py", "export", self.state, "--at", LATER, "--if-version",
                            "4", "--out", out, "--session", "sess-a").stdout.strip()
        self.assertEqual(printed, os.path.join(out, "batch.json"))
        with open(printed) as fh:
            batch = json.load(fh)
        self.assertEqual(batch, [{"op": "set", "collection": "ordo", "doc_id": "session",
                                  "if_version": 4,
                                  "file_path": os.path.join(out, "session.json")}])
        with open(os.path.join(out, "session.json")) as fh:
            doc = json.load(fh)
        self.assertEqual(doc, {"at": LATER, "rev": 4,
                               "in_hand": [{"id": "w2", "text": "two", "at": T,
                                            "session": "sess-a"}],
                               "schedule": [],
                               "jobs": {"bell-check": {"made_at": T, "session": "sess-a"}}})
        self.tool("inhand.py", "export", self.state, "--out", "relative", code=1)

    def test_a_timed_job_made_and_gone(self):
        self.tool("inhand.py", "job", self.state, "evening-seal", "--made", T,
                  "--session", "sess-a")
        self.tool("inhand.py", "job", self.state, "nightly", "--made", T, code=1)
        self.tool("inhand.py", "job", self.state, "evening-seal", "--gone")
        self.tool("inhand.py", "job", self.state, "evening-seal", "--gone", code=1)
        with open(os.path.join(self.state, "inhand.json")) as fh:
            self.assertEqual(json.load(fh)["jobs"], {})

    def test_an_old_session_s_list_is_imported_once(self):
        old = os.path.join(self.tmp, "scratch", "speaker")
        self.tool("inhand.py", "add", old, "awaiting the sheet", "--at", T,
                  "--session", "sess-old")
        self.tool("inhand.py", "add", old, "the morning bell", "--schedule", "--at", T,
                  "--session", "sess-old")
        call = {"hook_event_name": "SessionStart", "source": "startup",
                "session_id": "sess-old"}
        said = self.hook("brief-session.py", call, "inhand")
        self.assertIn("tools/inhand.py import %s %s" % (self.state, os.path.realpath(
            os.path.join(old, "inhand.json"))), said)
        self.assertIn("2 entry(ies) taken in: w1 s2",
                      self.tool("inhand.py", "import", self.state, old,
                                "--session", "sess-old").stdout)
        self.assertIn("0 entry(ies) taken in",
                      self.tool("inhand.py", "import", self.state,
                                os.path.join(old, "inhand.json"),
                                "--session", "sess-old").stdout)
        with open(os.path.join(self.state, "inhand.json")) as fh:
            kept = json.load(fh)
        self.assertEqual(kept["in_hand"], [{"id": "w1", "text": "awaiting the sheet",
                                            "at": T, "session": "sess-old"}])
        self.tool("inhand.py", "import", self.state, self.state, code=1)

    def test_with_no_state_set_the_hook_says_so(self):
        os.remove(os.path.join(self.env["HOME"], ".claude", "principal", "state.json"))
        said = self.hook("brief-session.py", {"hook_event_name": "SessionStart",
                                              "source": "startup", "session_id": "s"},
                         "inhand")
        self.assertIn("No state directory is recorded for this project", said)

    def test_seed_takes_entries_and_jobs_back(self):
        record = self.write(os.path.join(self.tmp, "scratch", "speaker", "ordo",
                                         "session.json"),
                            {"data": {"at": T, "rev": 3,
                                      "in_hand": [{"id": "w9", "text": "a fetch", "at": T,
                                                   "session": "sess-a"}, "a plain one"],
                                      "schedule": [],
                                      "jobs": {"bell-check": {"made_at": T,
                                                              "session": "sess-a"}}}})
        self.assertIn("2 entry(ies) taken back",
                      self.tool("inhand.py", "seed", self.state, record, "--at", LATER,
                                "--session", "sess-b").stdout)
        with open(os.path.join(self.state, "inhand.json")) as fh:
            kept = json.load(fh)
        self.assertEqual([(e["text"], e["session"]) for e in kept["in_hand"]],
                         [("a fetch", "sess-a"), ("a plain one", "sess-b")])
        self.assertEqual(kept["jobs"], {"bell-check": {"made_at": T, "session": "sess-a"}})


class CardClearTest(unittest.TestCase):
    RESOLVED = {"next": {"kind": "review", "prompt": "Approve the rows?", "case": "A case.",
                         "line": "Line: x", "recommendation": "Approve.",
                         "put_at": T, "resolved_at": LATER},
                "updated": LATER}

    def test_clear_removes_what_the_card_showed(self):
        write, found = card.clear(self.RESOLVED, LATER)
        self.assertEqual(found, [])
        self.assertEqual(write, {"next": {k: {"__delete__": True}
                                          for k in ("prompt", "case", "line",
                                                    "recommendation")},
                                 "updated": LATER})
        self.assertEqual(card.check(write), [])
        partial = {"next": {"kind": "work", "prompt": "Water.", "put_at": T,
                            "resolved_at": LATER}}
        self.assertEqual(card.clear(partial, LATER)[0]["next"],
                         {"prompt": {"__delete__": True}})

    def test_clear_refuses_what_is_not_resolved_or_already_clear(self):
        pending = {"next": {"kind": "work", "prompt": "Water.", "put_at": LATER,
                            "resolved_at": T}}
        self.assertEqual(card.clear(pending, LATER)[0], None)
        self.assertEqual(card.clear({"next": {"kind": "work", "prompt": "x"}}, LATER)[0],
                         None)
        self.assertEqual(card.clear({"next": {"put_at": T, "resolved_at": LATER}},
                                    LATER)[0], None)
        self.assertEqual(card.clear(self.RESOLVED, "now")[0], None)
        self.assertEqual(card.clear({"data": self.RESOLVED}, LATER)[1], [])

    def test_check_refuses_a_resolved_card_that_carries_a_prompt(self):
        self.assertEqual(len(card.check(self.RESOLVED)), 1)
        self.assertEqual(card.check({"next": {"resolved_at": LATER}, "updated": LATER}), [])

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "current.json")
            with open(path, "w") as fh:
                json.dump(self.RESOLVED, fh)
            done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "card.py"),
                                   "clear", path, "--at", LATER], capture_output=True,
                                  text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads(done.stdout)["next"]["prompt"], {"__delete__": True})
            done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "card.py"),
                                   "check", path], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 1)
            self.assertIn("resolved_at and a prompt", done.stderr)


class LinePrTest(unittest.TestCase):
    def test_pr_is_an_address_or_absent(self):
        base = {"id": "l203001020304", "title": "A build", "kind": "work", "state": "open"}
        self.assertEqual(lines.shape(dict(base, pr="https://example.invalid/pull/7")), [])
        self.assertEqual(lines.shape(dict(base, pr=None)), [])
        self.assertEqual(len(lines.shape(dict(base, pr="#7"))), 1)
        self.assertEqual(len(lines.shape(dict(base, pr=7))), 1)


def git(*args, cwd):
    done = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True,
                          timeout=60, env=dict(os.environ, GIT_AUTHOR_NAME="a",
                                               GIT_AUTHOR_EMAIL="a@example.invalid",
                                               GIT_COMMITTER_NAME="a",
                                               GIT_COMMITTER_EMAIL="a@example.invalid"))
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout.strip()


class ContinuityTest(Base):
    def check(self, *args, code=None):
        done = self.tool("continuity.py", "check", "--now", LATER, *args,
                         code=code if code is not None else 0)
        return done.stdout

    def faults(self, *args):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "continuity.py"),
                               "check", "--now", LATER] + list(args), cwd=self.project,
                              capture_output=True, text=True, env=self.env, timeout=120)
        self.assertIn(done.returncode, (0, 1), done.stderr)
        return [l for l in done.stdout.splitlines() if l.startswith(("FAULT:", "UNCHECKED:"))]

    def record(self, **data):
        return self.write(os.path.join(self.tmp, "record.json"), {"data": data})

    def kept(self, rev):
        os.makedirs(self.state, exist_ok=True)
        self.write(os.path.join(self.state, "inhand.json"),
                   {"in_hand": [], "schedule": [], "next": 1, "rev": rev, "jobs": {}})

    def test_nothing_given_is_ok(self):
        self.assertEqual(self.check(), "ok: nothing was given to check\n")

    def test_work_in_hand_newer_than_its_export(self):
        self.kept(5)
        self.write(os.path.join(self.state, "LAST-BACKUP"), LATER + "\n")
        jobs = {"bell-check": {"made_at": T, "session": "s1"},
                "evening-seal": {"made_at": T, "session": "s1"}}
        self.assertEqual(self.faults("--state", self.state, "--session-record",
                                     self.record(rev=5, jobs=jobs), "--session", "s1"), [])
        found = self.faults("--state", self.state, "--session-record",
                            self.record(rev=4, jobs=jobs), "--session", "s1")
        self.assertEqual(len(found), 1)
        self.assertIn("change 5 in $STATE is newer than the session record's change 4",
                      found[0])
        found = self.faults("--state", self.state, "--session-record",
                            os.path.join(self.tmp, "absent.json"), "--session", "s1")
        self.assertTrue(any("no session record" in f for f in found))

    def test_timed_jobs(self):
        old = "2029-12-27T03:04:05Z"
        found = self.faults("--session-record", self.record(
            rev=1, jobs={"bell-check": {"made_at": old, "session": "s1"},
                         "evening-seal": {"made_at": T, "session": "s0"}}),
                            "--session", "s1")
        self.assertEqual(len(found), 2)
        self.assertIn("timed job bell-check: made %s, more than 5 days ago" % old, found[0])
        self.assertIn("timed job evening-seal: made by session s0", found[1])
        found = self.faults("--session-record", self.record(rev=1), "--session", "s1")
        self.assertEqual(len(found), 2)
        self.assertTrue(all("no time of its making" in f for f in found))

    def test_backup_age(self):
        os.makedirs(self.state)
        self.assertEqual(len(self.faults("--state", self.state)), 1)
        self.write(os.path.join(self.state, "LAST-BACKUP"), "2030-01-02T02:00:00Z\n")
        self.assertIn("more than 24 hours ago", self.faults("--state", self.state)[0])
        self.assertEqual(self.faults("--state", self.state, "--backup-age", "48"), [])
        self.write(os.path.join(self.state, "LAST-BACKUP"), "yesterday")
        self.assertIn("holds no time", self.faults("--state", self.state)[0])

    def test_a_resolved_card_with_a_prompt(self):
        cur = self.write(os.path.join(self.tmp, "current.json"),
                         {"next": {"kind": "work", "prompt": "Water.", "put_at": T,
                                   "resolved_at": LATER}, "updated": LATER})
        self.assertEqual(len(self.faults("--current", cur)), 1)
        self.write(cur, {"next": {"kind": "work", "put_at": T, "resolved_at": LATER},
                         "updated": LATER})
        self.assertEqual(self.faults("--current", cur), [])
        self.write(cur, {"next": {"kind": "work", "prompt": "Water.", "put_at": LATER,
                                  "resolved_at": T}, "updated": LATER})
        self.assertEqual(self.faults("--current", cur), [])

    def test_a_sealed_prediction_left_ungraded(self):
        scratch = os.path.join(self.tmp, "scratch")
        board = os.path.join(scratch, "speaker", "board")
        reply = os.path.join(scratch, "coordinator", "replies", "s1-b1-1-seal")
        self.write(os.path.join(board, "jobs", "s1-b1-1-seal.json"),
                   {"id": "s1-b1-1-seal", "kind": "seal", "state": "done",
                    "inputs": {"question": os.path.join(scratch, "questions", "1.md")},
                    "result": {"reply": reply}, "updated": "2030-01-01T00:00:00Z"})
        self.write(os.path.join(board, "jobs", "s1-b1-2-seal.json"),
                   {"id": "s1-b1-2-seal", "kind": "seal", "state": "done",
                    "inputs": {"question": os.path.join(scratch, "questions", "2.md")},
                    "result": {"reply": reply + "-2"}, "updated": T})
        self.write(os.path.join(board, "jobs", "s1-b1-2-grade.json"),
                   {"id": "s1-b1-2-grade", "kind": "grade", "state": "queued",
                    "inputs": {"sealed": reply + "-2"}, "updated": T})
        sealed = self.write(os.path.join(scratch, "sealed", "review-3.md"), "x\n")
        found = self.faults("--board", board, "--scratch", scratch)
        self.assertEqual(found, [
            "FAULT: sealed: %s has no grade and no answer after 24 hours" % reply,
            "FAULT: sealed: %s has no grade and no answer after 24 hours" % sealed])
        # a seal made within the age is not yet a fault
        self.assertEqual(self.faults("--board", board, "--scratch", scratch, "--seal-age",
                                     "1000000"), [])
        self.write(os.path.join(scratch, "answers", "1.md"), "restated\n")
        self.write(os.path.join(scratch, "answers", "review-3.md"), "restated\n")
        self.assertEqual(self.faults("--board", board, "--scratch", scratch), [])

    def test_an_open_line_whose_pull_request_is_merged(self):
        base = os.path.join(self.tmp, "lines")
        url = "https://example.invalid/o/r/pull/7"
        self.write(os.path.join(base, "lines", "l1.json"),
                   {"id": "l1", "title": "A build", "kind": "work", "state": "open",
                    "pr": url})
        self.write(os.path.join(base, "lines", "l2.json"),
                   {"id": "l2", "title": "Done", "kind": "work", "state": "closed",
                    "closed_by": {"sentence": "Done."}, "pr": url})
        prs = self.write(os.path.join(self.tmp, "prs.json"),
                         [{"url": url, "state": "MERGED", "headRefName": "b",
                           "headRefOid": "0" * 40}])
        found = self.faults("--lines", base, "--prs", prs)
        self.assertEqual(found, ["FAULT: line l1: its pull request %s is merged and the line "
                                 "is still open" % url])
        self.write(prs, [{"url": url, "state": "OPEN"}])
        self.assertEqual(self.faults("--lines", base, "--prs", prs), [])

    def test_the_repository(self):
        remote = os.path.join(self.tmp, "remote.git")
        git("init", "--bare", "-b", "main", remote, cwd=self.tmp)
        main = os.path.join(self.tmp, "main")
        git("clone", "-q", remote, main, cwd=self.tmp)
        git("checkout", "-q", "-b", "main", cwd=main)
        self.write(os.path.join(main, "f"), "1\n")
        git("add", "f", cwd=main)
        git("commit", "-q", "-m", "one", cwd=main)
        git("push", "-q", "-u", "origin", "main", cwd=main)
        # a merged build in a worktree, a merged branch, and a branch still open
        tree = os.path.join(self.tmp, "tree")
        git("worktree", "add", "-q", "-b", "build", tree, cwd=main)
        self.write(os.path.join(tree, "g"), "2\n")
        git("add", "g", cwd=tree)
        git("commit", "-q", "-m", "two", cwd=tree)
        build_tip = git("rev-parse", "HEAD", cwd=tree)
        git("branch", "done", "main", cwd=main)
        git("branch", "open", "main", cwd=main)
        done_tip = git("rev-parse", "done", cwd=main)
        prs = self.write(os.path.join(self.tmp, "prs.json"), [
            {"url": "u/1", "state": "MERGED", "headRefName": "build", "headRefOid": build_tip},
            {"url": "u/2", "state": "MERGED", "headRefName": "done", "headRefOid": done_tip},
            {"url": "u/3", "state": "MERGED", "headRefName": "open", "headRefOid": "f" * 40}])
        found = self.faults("--repo", main, "--prs", prs)
        self.assertEqual(found, [
            "FAULT: worktree %s: its branch build is the head of u/1, merged; remove the "
            "worktree" % os.path.realpath(tree),
            "FAULT: branch build: the head of u/1, merged; delete it",
            "FAULT: branch done: the head of u/2, merged; delete it"])
        # the remote moves on: the main checkout is behind
        other = os.path.join(self.tmp, "other")
        git("clone", "-q", remote, other, cwd=self.tmp)
        self.write(os.path.join(other, "h"), "3\n")
        git("add", "h", cwd=other)
        git("commit", "-q", "-m", "three", cwd=other)
        git("push", "-q", cwd=other)
        git("worktree", "remove", "--force", tree, cwd=main)
        git("branch", "-q", "-D", "build", "done", cwd=main)
        self.assertEqual(self.faults("--repo", main, "--prs", prs), [])
        found = self.faults("--repo", main, "--prs", prs, "--fetch")
        self.assertEqual(len(found), 1)
        self.assertIn("1 commit(s) behind its upstream", found[0])
        git("merge", "-q", "--ff-only", "origin/main", cwd=main)
        self.assertIn("ok: repository", self.check("--repo", main, "--prs", prs))

    def test_a_repository_that_cannot_be_read_is_unchecked(self):
        prs = self.write(os.path.join(self.tmp, "prs.json"), [])
        found = self.faults("--repo", os.path.join(self.tmp, "none"), "--prs", prs)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("UNCHECKED: repository"))

    def test_an_input_that_cannot_be_read_is_refused(self):
        bad = self.write(os.path.join(self.tmp, "bad.json"), "{")
        self.assertIn("REFUSED:", self.tool("continuity.py", "check", "--current", bad,
                                            code=2).stderr)
        self.tool("continuity.py", "check", "--now", "soon", code=2)


class PersistTest(Base):
    def setUp(self):
        super().setUp()
        self.tool("state.py", "set", self.state)
        self.state = os.path.realpath(self.state)
        self.other = os.path.join(self.tmp, "durable", "other")
        self.dest = os.path.join(self.tmp, "backup", "here")
        self.config = os.path.join(self.env["HOME"], ".claude", "principal", "persist.json")
        self.write(os.path.join(self.state, "inhand.json"), "{}\n")
        self.write(os.path.join(self.state, "lines", "a.json"), "{}\n")
        self.write(os.path.join(self.other, "notes.txt"), "kept\n")

    def configure(self, **more):
        self.write(self.config, dict({"destination": self.dest, "sources": [self.other]},
                                     **more))

    def test_a_mirror_with_private_modes_and_the_time_written(self):
        self.configure()
        said = self.tool("persist.py", "backup", "--now", T).stdout.splitlines()
        self.assertEqual(said, ["state: 2 copied, 0 unchanged, 0 removed",
                                "other: 1 copied, 0 unchanged, 0 removed"])
        for path in ("state/inhand.json", "state/lines/a.json", "other/notes.txt"):
            full = os.path.join(self.dest, path)
            self.assertEqual(stat.S_IMODE(os.stat(full).st_mode), 0o600, path)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.dest, "state", "lines"))
                                      .st_mode), 0o700)
        for where in (self.dest, self.state):
            with open(os.path.join(where, "LAST-BACKUP")) as fh:
                self.assertEqual(fh.read(), T + "\n")
        # a file gone from the source goes from the mirror; one unchanged is kept
        os.remove(os.path.join(self.state, "lines", "a.json"))
        said = self.tool("persist.py", "backup", "--now", LATER).stdout.splitlines()
        self.assertEqual(said[0], "state: 1 copied, 1 unchanged, 1 removed")
        self.assertFalse(os.path.exists(os.path.join(self.dest, "state", "lines", "a.json")))
        self.assertTrue(os.path.exists(os.path.join(self.dest, "state", "LAST-BACKUP")))

    def test_the_open_sitting_s_scratch_is_backed_up(self):
        self.configure(sources=[])
        scratch = os.path.join(self.tmp, "jobs", "j1", "tmp", "s")
        self.write(os.path.join(scratch, "sealed", "review-1.md"), "sealed\n")
        self.tool("state.py", "open", "s203001020304", scratch)
        said = self.tool("persist.py", "backup", "--now", T).stdout.splitlines()
        self.assertEqual(said[1], "scratch: 1 copied, 0 unchanged, 0 removed")
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "scratch", "sealed",
                                                    "review-1.md")))

    def test_a_destination_open_to_others_is_refused(self):
        self.configure()
        os.makedirs(self.dest)
        os.chmod(self.dest, 0o750)
        said = self.tool("persist.py", "backup", "--now", T, code=1).stderr
        self.assertIn("is not private to this account", said)
        self.assertFalse(os.path.exists(os.path.join(self.state, "LAST-BACKUP")))
        os.chmod(self.dest, 0o700)
        self.tool("persist.py", "backup", "--now", T)

    def test_an_access_list_that_grants_another_is_read(self):
        from hypo import persist

        def entry(tag, perm):
            return tag.to_bytes(2, "little") + perm.to_bytes(2, "little") + \
                (0).to_bytes(4, "little")
        head = (2).to_bytes(4, "little")
        owner_only = head + entry(1, 7) + entry(4, 0) + entry(0x20, 0)
        self.assertEqual(persist.acl_grants(owner_only), [])
        shared = head + entry(1, 7) + entry(2, 5) + entry(4, 0) + entry(0x10, 5) \
            + entry(0x20, 0)
        self.assertEqual(persist.acl_grants(shared), ["a named user"])

    def test_a_required_mount_that_is_absent_refuses_and_writes_nothing(self):
        self.configure(require_mount=os.path.join(self.tmp, "backup"))
        said = self.tool("persist.py", "backup", "--now", T, code=1).stderr
        self.assertIn("is not mounted", said)
        self.assertFalse(os.path.exists(self.dest))
        self.assertFalse(os.path.exists(os.path.join(self.state, "LAST-BACKUP")))
        self.configure(require_mount="/")
        self.tool("persist.py", "backup", "--now", T)

    def test_refusals(self):
        self.tool("persist.py", "backup", code=1)
        self.configure(sources=[os.path.join(self.tmp, "missing")])
        self.tool("persist.py", "backup", code=1)
        self.configure(sources=[self.tmp])
        self.assertIn("overlap", self.tool("persist.py", "backup", code=1).stderr)
        self.configure(sources=[{"path": self.other, "name": "state"}])
        self.assertIn("two sources", self.tool("persist.py", "backup", code=1).stderr)
        checkout = os.path.join(self.tmp, "checkout")
        os.makedirs(os.path.join(checkout, ".git"))
        self.write(self.config, {"destination": os.path.join(checkout, "b"), "sources": []})
        self.assertIn("checkout", self.tool("persist.py", "backup", code=1).stderr)
        self.write(self.config, {"destination": "relative", "sources": []})
        self.tool("persist.py", "backup", code=1)


class ManifestTest(unittest.TestCase):
    def test_the_manifest_lists_the_files(self):
        with open(os.path.join(ROOT, ".principal", "bootstrap.json"), encoding="utf-8") as fh:
            apps = json.load(fh)["applications"]
        entry = [a for a in apps
                 if a["application"] == "the continuity of a sitting across sessions"]
        self.assertEqual(len(entry), 1)
        for f in ("tools/state.py", "tools/continuity.py", "tools/persist.py",
                  "tools/inhand.py", "hooks/brief-session.py", "tools/card.py",
                  "skills/sit/SKILL.md", ".principal/bootstrap.json"):
            self.assertIn(f, entry[0]["files"])
        for f in entry[0]["files"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, f)), f)


if __name__ == "__main__":
    unittest.main()
