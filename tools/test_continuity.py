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
import threading
import unittest
from unittest import mock

from hypo import card, continuity, lines, state
from support import fixture

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
HOOKS = os.path.join(ROOT, "hooks")
T = "2030-01-02T03:04:05Z"
LATER = "2030-01-03T03:04:05Z"
#: a time before the clock, for what refuses a time ahead of it
OLD = "2020-01-02T03:04:05Z"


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


KEY = "notebook:x#"


class StateTest(Base):
    def scratch(self, job="j1"):
        return os.path.join(self.tmp, "home", ".claude", "jobs", job, "tmp", "s")

    def test_where_refuses_until_set_and_then_prints_it(self):
        self.assertIn("REFUSED:", self.tool("state.py", "where", code=1).stderr)
        self.assertEqual(self.tool("state.py", "set", self.state).stdout.strip(),
                         os.path.realpath(self.state))
        self.assertEqual(self.tool("state.py", "where").stdout.strip(),
                         os.path.realpath(self.state))
        self.assertEqual(stat.S_IMODE(os.stat(self.state).st_mode), 0o700)
        with open(os.path.join(self.state, ".principal-dir")) as fh:
            self.assertRegex(fh.read(), r"^state [0-9a-f]{32}\n$")
        config = os.path.join(self.env["HOME"], ".claude", "principal", "state.json")
        with open(config) as fh:
            self.assertEqual(json.load(fh), {"projects": {KEY: os.path.realpath(self.state)},
                                             "sittings": {}})
        self.assertEqual(stat.S_IMODE(os.stat(config).st_mode), 0o600)

    def test_set_default_names_a_directory_under_the_config_home(self):
        got = self.tool("state.py", "set", "--default").stdout.strip()
        self.assertTrue(got.startswith(os.path.join(self.env["HOME"], ".claude", "principal",
                                                    "state", "")), got)
        self.assertTrue(os.path.isdir(got))
        self.tool("state.py", "set", "--default", self.state, code=1)
        self.tool("state.py", "set", code=1)

    def test_every_checkout_of_one_notebook_finds_the_same_state(self):
        self.tool("state.py", "set", self.state)
        other = os.path.join(self.tmp, "worktree")
        os.makedirs(os.path.join(other, ".principal"))
        shutil.copy(os.path.join(self.project, ".principal", "notebook.json"),
                    os.path.join(other, ".principal", "notebook.json"))
        self.assertEqual(self.tool("state.py", "where", cwd=other).stdout.strip(),
                         os.path.realpath(self.state))
        # a notebook of another project is another project
        with open(os.path.join(other, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "x", "project": "two"}, fh)
        self.tool("state.py", "where", code=1, cwd=other)

    def test_set_refuses_a_place_in_a_checkout_the_project_or_relative(self):
        self.tool("state.py", "set", "relative/state", code=1)
        self.tool("state.py", "set", os.path.join(self.project, "state"), code=1)
        checkout = os.path.join(self.tmp, "checkout")
        os.makedirs(os.path.join(checkout, ".git"))
        said = self.tool("state.py", "set", os.path.join(checkout, "state"), code=1).stderr
        self.assertIn("checkout", said)
        self.tool("state.py", "where", code=1)

    def test_set_takes_a_directory_that_stands_only_where_it_is_private(self):
        shared = os.path.join(self.tmp, "shared")
        os.makedirs(shared)
        os.chmod(shared, 0o755)
        self.assertIn("not private", self.tool("state.py", "set", shared, code=1).stderr)
        self.assertEqual(stat.S_IMODE(os.stat(shared).st_mode), 0o755)
        os.chmod(shared, 0o700)
        self.tool("state.py", "set", shared)

    def test_a_lost_state_directory_is_refused_and_never_made_again(self):
        self.tool("state.py", "set", self.state)
        shutil.rmtree(self.state)
        self.assertIn("is lost", self.tool("state.py", "where", code=1).stderr)
        said = self.tool("inhand.py", "add", os.path.realpath(self.state), "x", "--at", T,
                         "--session", "a", code=1).stderr
        self.assertIn("restore it", said)
        self.assertFalse(os.path.exists(self.state))

    def test_set_refuses_a_recorded_directory_that_is_gone(self):
        self.tool("state.py", "set", self.state)
        shutil.rmtree(self.state)
        self.assertIn("restore it", self.tool("state.py", "set", self.state, code=1).stderr)
        self.assertFalse(os.path.exists(self.state))
        said = self.hook("brief-session.py", {"hook_event_name": "SessionStart",
                                              "source": "startup", "session_id": "s"},
                         "inhand")
        self.assertIn("The state directory recorded for this project, %s, is gone."
                      % os.path.realpath(self.state), said)

    def test_a_scratch_made_again_without_its_marker_is_refused(self):
        scratch = self.scratch()
        self.tool("state.py", "open", "s203001020304", scratch)
        os.remove(os.path.join(scratch, ".principal-dir"))
        self.assertIn("move it aside and restore it",
                      self.tool("state.py", "scratch", code=1).stderr)
        self.tool("state.py", "close")
        self.tool("state.py", "open", "s209901020304", self.scratch("j9"))
        self.assertIn("ahead of the clock", self.tool("state.py", "scratch").stdout)

    def test_the_open_sitting_s_scratch_is_recorded_and_found_again(self):
        self.tool("state.py", "scratch", code=1)
        scratch = self.scratch()
        self.assertEqual(self.tool("state.py", "open", "s203001020304", scratch).stdout,
                         "s203001020304\n%s\n" % scratch)
        self.assertEqual(stat.S_IMODE(os.stat(scratch).st_mode), 0o700)
        self.assertEqual(self.tool("state.py", "scratch", "--now", LATER).stdout,
                         "s203001020304\n%s\nopened 2030-01-02T03:04Z, 24.0 hours ago\n"
                         % scratch)
        # the same sitting again is a resume; another is refused while it is open
        self.tool("state.py", "open", "s203001020304", scratch)
        self.tool("state.py", "open", "s203001020304", self.scratch("j2"), code=1)
        self.tool("state.py", "open", "s203001020305", self.scratch("j2"), code=1)
        self.assertEqual(self.tool("state.py", "close").stdout,
                         "closed: s203001020304\nrecord: no backup is configured, so no "
                         "copy's record to write\n")
        self.tool("state.py", "close", code=1)
        self.tool("state.py", "scratch", code=1)
        # a new sitting's scratch is new
        self.write(os.path.join(self.scratch("j3"), "x"), "x")
        self.tool("state.py", "open", "s203001020306", self.scratch("j3"), code=1)

    def test_a_lost_scratch_is_refused_and_never_made_again(self):
        scratch = self.scratch()
        self.tool("state.py", "open", "s203001020304", scratch)
        shutil.rmtree(scratch)
        self.assertIn("is lost", self.tool("state.py", "scratch", code=1).stderr)
        self.assertIn("is lost", self.tool("state.py", "open", "s203001020304", scratch,
                                           code=1).stderr)
        self.assertFalse(os.path.exists(scratch))

    def test_a_sitting_under_way_is_carried_into_a_durable_scratch(self):
        old = os.path.join(self.tmp, "claude-1", "p", "scratchpad", "s")
        self.write(os.path.join(old, "sealed", "review-1.md"), "sealed\n")
        scratch = self.scratch()
        self.tool("state.py", "open", "s203001020304", scratch, "--adopt", old)
        with open(os.path.join(scratch, "sealed", "review-1.md")) as fh:
            self.assertEqual(fh.read(), "sealed\n")
        self.tool("state.py", "open", "s203001020304", scratch, "--adopt", old, code=1)

    def test_a_scratch_the_gates_do_not_recognise_or_the_harness_may_clear_is_refused(self):
        for bad in (os.path.join(self.tmp, "claude-1", "p", "scratchpad", "s"),
                    os.path.join(self.project, "s"), "relative/s",
                    os.path.join(self.tmp, "a b"), os.path.join(self.tmp, "elsewhere"),
                    os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "s")):
            self.tool("state.py", "open", "s203001020304", bad, code=1)
        self.tool("state.py", "open", "s1", self.scratch(), code=1)
        self.tool("state.py", "open", "s203013020304", self.scratch(), code=1)

    def test_outside_a_project_it_refuses(self):
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        self.tool("state.py", "where", code=1, cwd=other)

    def test_concurrent_writers_of_the_config_lose_nothing(self):
        from hypo import state
        roots = []
        for i in range(12):
            root = os.path.join(self.tmp, "p%d" % i)
            os.makedirs(os.path.join(root, ".principal"))
            with open(os.path.join(root, ".principal", "notebook.json"), "w") as fh:
                json.dump({"artifact": "x", "project": "p%d" % i}, fh)
            roots.append(root)
        env = dict(self.env)
        errors = []

        def record(i):
            try:
                state.record(roots[i], os.path.join(self.tmp, "durable", "s%d" % i), env)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=record, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        with open(state.config_path(env)) as fh:
            self.assertEqual(len(json.load(fh)["projects"]), 12)


class InhandStateTest(Base):
    def setUp(self):
        super().setUp()
        self.tool("state.py", "set", self.state)
        self.state = os.path.realpath(self.state)

    def kept(self):
        with open(os.path.join(self.state, "inhand.json")) as fh:
            return json.load(fh)

    def test_the_list_is_the_project_s_and_a_new_session_sees_it(self):
        self.assertEqual(self.tool("inhand.py", "add", self.state, "a reviewer of the build",
                                   "--at", T, "--session", "sess-a").stdout.strip(), "w1")
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.state, "inhand.json"))
                                      .st_mode), 0o600)
        self.tool("inhand.py", "add", self.state, "the evening bell", "--schedule", "--at", T,
                  "--session", "sess-a")
        call = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "sess-b"}
        said = self.hook("brief-session.py", call, "inhand")
        self.assertIn("Work in hand of the project, kept at", said)
        self.assertIn("- w1 (since %s, " % T, said)
        self.assertIn("; session sess-a) a reviewer of the build", said)
        self.assertIn("- s2 (since %s, " % T, said)
        self.assertIn(os.path.join(self.state, "inhand.json"), said)
        # with no session's id the project's list is still shown
        said = self.hook("brief-session.py", {"hook_event_name": "SessionStart",
                                              "source": "startup"}, "inhand")
        self.assertIn("a reviewer of the build", said)
        # the new session takes off what the old one left
        self.tool("inhand.py", "done", self.state, "w1", "--session", "sess-b")
        said = self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact",
                                                  "trigger": "auto", "session_id": "sess-b"})
        self.assertNotIn("a reviewer of the build", said)
        self.assertIn("the evening bell", said)

    def test_concurrent_sessions_lose_no_entry(self):
        procs = [subprocess.Popen([sys.executable, "-B", os.path.join(HERE, "inhand.py"),
                                   "add", self.state, "entry %d" % i, "--at", T,
                                   "--session", "sess-%d" % (i % 2)],
                                  cwd=self.project, env=self.env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE)
                 for i in range(40)]
        for p in procs:
            self.assertEqual(p.wait(timeout=120), 0, p.stderr.read())
            p.stdout.close()
            p.stderr.close()
        kept = self.kept()
        self.assertEqual(sorted(e["text"] for e in kept["in_hand"]),
                         sorted("entry %d" % i for i in range(40)))
        self.assertEqual(len({e["id"] for e in kept["in_hand"]}), 40)
        self.assertEqual(kept["rev"], 40)
        self.assertEqual([n for n in os.listdir(self.state) if n.endswith(".tmp")], [])

    def test_one_hand_over_replaced_whole_and_shown_first(self):
        self.tool("inhand.py", "add", self.state, "an act in hand", "--at", T,
                  "--session", "sess-a")
        self.assertEqual(self.tool("inhand.py", "handover", self.state,
                                   "the review is owed; then the close", "--at", T,
                                   "--session", "sess-a").stdout, "w2\n")
        self.assertEqual(self.tool("inhand.py", "handover", self.state,
                                   "the close is next; nothing else", "--at", LATER,
                                   "--session", "sess-b").stdout, "w3, replacing w2\n")
        kept = self.kept()
        self.assertEqual(kept["in_hand"], [
            {"id": "w3", "text": "the close is next; nothing else", "at": LATER,
             "session": "sess-b", "handover": True},
            {"id": "w1", "text": "an act in hand", "at": T, "session": "sess-a"}])
        self.assertEqual(kept["rev"], 3)
        self.tool("inhand.py", "handover", self.state, "  ", "--session", "sess-b", code=1)
        for said in (self.tool("inhand.py", "list", self.state, "--session", "sess-b").stdout,
                     self.hook("brief-session.py", {"hook_event_name": "SessionStart",
                                                    "source": "startup",
                                                    "session_id": "sess-c"}, "inhand"),
                     self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact",
                                                        "trigger": "auto",
                                                        "session_id": "sess-b"})):
            self.assertIn("Hand-over w3, from session sess-b, written %s, " % LATER, said)
            self.assertIn("the close is next; nothing else", said)
            self.assertNotIn("the review is owed", said)
            self.assertLess(said.index("Hand-over w3"), said.index("In hand:"))
            self.assertNotIn("- w3 ", said)
            self.assertIn("- w1 (since %s, " % T, said)
        # the export carries the mark, and a seed from it keeps it
        out = os.path.join(self.tmp, "scratch", "speaker", "session")
        batch = self.tool("inhand.py", "export", self.state, "--at", LATER, "--out", out,
                          "--session", "sess-b").stdout.strip()
        with open(os.path.join(out, "session.json")) as fh:
            doc = json.load(fh)
        self.assertEqual(doc["in_hand"][0], {"id": "w3", "text": "the close is next; nothing "
                                             "else", "at": LATER, "session": "sess-b",
                                             "handover": True})
        self.assertTrue(os.path.isfile(batch))
        record = self.record(**dict(doc, at="2999-01-01T00:00:00Z"))
        os.remove(os.path.join(self.state, "inhand.json"))
        self.tool("inhand.py", "seed", self.state, record, "--at", LATER, "--session", "sess-c")
        self.assertEqual([(e["id"], e.get("handover")) for e in self.kept()["in_hand"]],
                         [("w3", True), ("w1", None)])
        # the hand-over is taken off as any entry
        self.tool("inhand.py", "done", self.state, "w3", "--session", "sess-c")
        self.assertNotIn("Hand-over", self.tool("inhand.py", "list", self.state).stdout)

    def test_the_mark_is_what_the_list_and_its_record_agree_on(self):
        from hypo import inhand
        plain = {"in_hand": [{"id": "w1", "text": "x", "session": "a"}], "schedule": []}
        marked = {"in_hand": [{"id": "w1", "text": "x", "session": "a", "handover": True}],
                  "schedule": []}
        self.assertNotEqual(inhand.content(plain), inhand.content(marked))
        self.assertEqual(continuity.work_in_hand(dict(marked, rev=1, changed=T),
                                                 dict(marked, at=LATER, rev=1)), [])

    def test_entries_without_the_mark_stay_ordinary(self):
        old = os.path.join(self.tmp, "scratch", "speaker")
        self.write(os.path.join(old, "inhand.json"),
                   {"in_hand": [{"id": "w1", "text": "a hand-over written as an entry",
                                 "at": T}], "schedule": [], "next": 2})
        self.tool("inhand.py", "import", self.state, old, "--session", "sess-a")
        record = self.record(at="2999-01-01T00:00:00Z", schedule=[],
                             in_hand=[{"id": "w4", "text": "an older note", "at": T},
                                      {"id": "w5", "text": "a note marked", "at": T,
                                       "handover": "yes"}])
        self.tool("inhand.py", "seed", self.state, record, "--at", LATER, "--session", "sess-a")
        self.assertEqual([e.get("handover") for e in self.kept()["in_hand"]], [None, None])
        self.assertNotIn("Hand-over", self.tool("inhand.py", "list", self.state).stdout)

    def test_a_reconcile_leaves_one_hand_over_the_latest(self):
        from hypo import inhand
        self.tool("inhand.py", "handover", self.state, "as the copy held it", "--at", OLD,
                  "--session", "sess-a")
        inhand.mark_unreconciled(self.state, OLD, T)
        self.tool("inhand.py", "handover", self.state, "written after the restore", "--at", T,
                  "--session", "sess-b")
        record = self.record(at=LATER, schedule=[],
                             in_hand=[{"id": "w7", "text": "as the record held it", "at": OLD,
                                       "session": "sess-a", "handover": True}])
        self.tool("inhand.py", "reconcile", self.state, record, "--at", LATER,
                  "--session", "sess-b")
        kept = self.kept()["in_hand"]
        self.assertEqual([(e["text"], e.get("handover")) for e in kept],
                         [("written after the restore", True),
                          ("Superseded hand-over, not current: as the record held it", None)])
        self.assertIn("Superseded hand-over, not current: as the record held it",
                      self.tool("inhand.py", "list", self.state).stdout)

    def test_the_latest_hand_over_is_told_by_its_instant_and_written_in_utc(self):
        from hypo import inhand
        self.assertEqual(self.tool("inhand.py", "handover", self.state, "one", "--at",
                                   "2020-01-02T05:00:00+03:00", "--session", "a").stdout,
                         "w1\n")
        self.assertEqual(self.kept()["in_hand"][0]["at"], "2020-01-02T02:00:00Z")
        self.tool("inhand.py", "handover", self.state, "two", "--at", "yesterday",
                  "--session", "a", code=1)
        # by the string the offset form would sort last; by the instant it is first
        data = {"in_hand": [{"id": "w1", "text": "earlier", "at": "2030-01-02T05:00:00+03:00",
                             "handover": True},
                            {"id": "w2", "text": "later", "at": "2030-01-02T03:00:00Z",
                             "handover": True}], "schedule": []}
        inhand.single_handover(data)
        self.assertEqual([(e["id"], e.get("handover"), e["text"]) for e in data["in_hand"]],
                         [("w2", True, "later"),
                          ("w1", None, inhand.SUPERSEDED + "earlier")])
        inhand.single_handover(data)
        self.assertEqual(data["in_hand"][1]["text"], inhand.SUPERSEDED + "earlier")

    def test_an_undated_hand_over_seeded_loses_to_a_dated_one(self):
        record = self.record(at="2999-01-01T00:00:00Z", schedule=[], in_hand=[
            {"id": "w1", "text": "undated", "handover": True},
            {"id": "w2", "text": "dated", "at": OLD, "handover": True}])
        self.tool("inhand.py", "seed", self.state, record, "--at", LATER, "--session", "s")
        kept = self.kept()["in_hand"]
        self.assertEqual([(e["id"], e.get("handover"), e["text"]) for e in kept],
                         [("w2", True, "dated"),
                          ("w1", None, "Superseded hand-over, not current: undated")])

    def test_an_undated_hand_over_stays_undated_through_export_and_seed(self):
        record = self.record(at="2999-01-01T00:00:00Z", schedule=[], in_hand=[
            {"id": "w1", "text": "undated", "handover": True}])
        self.tool("inhand.py", "seed", self.state, record, "--at", LATER, "--session", "s")
        out = os.path.join(self.tmp, "scratch", "speaker", "session")
        self.tool("inhand.py", "export", self.state, "--at", LATER, "--out", out,
                  "--session", "s")
        with open(os.path.join(out, "session.json")) as fh:
            doc = json.load(fh)
        self.assertNotIn("at", doc["in_hand"][0])
        os.remove(os.path.join(self.state, "inhand.json"))
        again = self.record(**dict(doc, at="2999-01-02T00:00:00Z"))
        self.tool("inhand.py", "seed", self.state, again, "--at", LATER, "--session", "s")
        self.assertEqual(self.kept()["in_hand"][0]["at"], "")
        said = self.tool("inhand.py", "list", self.state).stdout
        self.assertIn("Hand-over w1, from session s, carrying no time: undated", said)
        self.assertNotIn("unreadable", said.split("Hand-over")[1].split("\n")[0])
        from hypo import inhand
        self.assertIn("carrying no time: undated", inhand.listing(self.kept()))

    def test_concurrent_hand_overs_leave_one(self):
        procs = [subprocess.Popen([sys.executable, "-B", os.path.join(HERE, "inhand.py"),
                                   "handover", self.state, "hand-over %d" % i, "--at", T,
                                   "--session", "sess-%d" % (i % 3)],
                                  cwd=self.project, env=self.env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE)
                 for i in range(20)]
        for p in procs:
            self.assertEqual(p.wait(timeout=120), 0, p.stderr.read())
            p.stdout.close()
            p.stderr.close()
        kept = self.kept()
        self.assertEqual(len(kept["in_hand"]), 1)
        self.assertTrue(kept["in_hand"][0]["handover"])
        self.assertEqual(kept["rev"], 20)
        self.assertEqual(kept["next"], 21)
        self.assertEqual([n for n in os.listdir(self.state) if n.endswith(".tmp")], [])

    def test_the_export_carries_the_list_whole(self):
        self.tool("inhand.py", "add", self.state, "one", "--at", T, "--session", "sess-a")
        self.tool("inhand.py", "add", self.state, "two", "--at", T, "--session", "sess-a")
        self.tool("inhand.py", "done", self.state, "w1", "--session", "sess-a")
        self.tool("inhand.py", "job", self.state, "bell-check", "--made", OLD,
                  "--session", "sess-a")
        self.tool("inhand.py", "comments", self.state, "--read", OLD,
                  "--session", "sess-a")
        changed = self.kept()["changed"]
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
        self.assertEqual(doc, {"at": LATER, "rev": 5, "changed": changed,
                               "in_hand": [{"id": "w2", "text": "two", "at": T,
                                            "session": "sess-a"}],
                               "schedule": [],
                               "jobs": {"bell-check": {"made_at": OLD, "session": "sess-a"}},
                               "holder": "sess-a", "scheduler": True,
                               "comments_read": OLD})
        self.tool("inhand.py", "export", self.state, "--out", "relative", code=1)

    def test_a_timed_job_made_held_and_gone(self):
        said = self.tool("inhand.py", "job", self.state, "evening-seal",
                         "--session", "sess-a").stdout
        self.assertTrue(said.startswith("evening-seal: made 20"), said)
        self.tool("inhand.py", "job", self.state, "nightly", "--made", OLD,
                  "--session", "sess-a", code=1)
        self.assertIn("later than the clock",
                      self.tool("inhand.py", "job", self.state, "bell-check", "--made",
                                "2999-01-01T00:00:00Z", "--session", "sess-a", code=1).stderr)
        for bad in ("tomorrow-ish", "2030-01-02T03:04:05"):
            self.tool("inhand.py", "job", self.state, "bell-check", "--made", bad,
                      "--session", "sess-a", code=1)
        self.tool("inhand.py", "job", self.state, "bell-check", "--made", OLD, code=1)
        self.assertEqual(self.tool("inhand.py", "holds", self.state, "--session",
                                   "sess-a").stdout, "yes\n")
        self.assertIn("held by session sess-a",
                      self.tool("inhand.py", "holds", self.state, "--session", "sess-b",
                                code=1).stdout)
        self.tool("inhand.py", "job", self.state, "evening-seal", "--gone",
                  "--session", "sess-a")
        self.tool("inhand.py", "job", self.state, "evening-seal", "--gone",
                  "--session", "sess-a", code=1)
        self.assertEqual(self.kept()["jobs"], {})

    def test_a_new_holder_quiets_the_jobs_of_the_one_before(self):
        self.tool("inhand.py", "job", self.state, "bell-check", "--made", OLD,
                  "--session", "sess-a")
        self.tool("inhand.py", "hold", self.state, "--session", "sess-b")
        kept = self.kept()
        self.assertEqual((kept["holder"], kept["jobs"]), ("sess-b", {}))
        self.tool("inhand.py", "holds", self.state, "--session", "sess-a", code=1)
        self.tool("inhand.py", "timed", self.state, "--no-scheduler", "--session", "sess-b")
        self.assertIs(self.kept()["scheduler"], False)
        self.tool("inhand.py", "hold", self.state, code=1)

    def test_no_session_takes_the_hold_but_by_hold(self):
        self.tool("inhand.py", "holds", self.state, code=1)
        self.assertIn("held by session -",
                      self.tool("inhand.py", "holds", self.state, "--session", "",
                                code=1).stdout)
        self.tool("inhand.py", "hold", self.state, "--session", "sess-a")
        for args in (("job", self.state, "bell-check"), ("timed", self.state,
                                                         "--no-scheduler")):
            self.assertIn("held by session sess-a",
                          self.tool("inhand.py", *args, "--session", "sess-b",
                                    code=1).stderr)
        self.assertEqual(self.kept()["holder"], "sess-a")

    def test_an_old_session_s_list_is_imported_once_and_the_hook_only_records_it(self):
        old = os.path.join(self.tmp, "scratch", "speaker")
        self.tool("inhand.py", "add", old, "awaiting the sheet", "--at", T,
                  "--session", "sess-old")
        self.tool("inhand.py", "add", old, "the morning bell", "--schedule", "--at", T,
                  "--session", "sess-old")
        # a session of another id is shown the list, as a record and no instruction
        call = {"hook_event_name": "SessionStart", "source": "startup",
                "session_id": "sess-new"}
        said = self.hook("brief-session.py", call, "inhand")
        self.assertIn("A list session sess-old kept apart from the project's stands at %s."
                      % os.path.realpath(os.path.join(old, "inhand.json")), said)
        self.assertNotIn("inhand.py import", said)
        self.assertNotIn("take it in", said)
        self.assertIn("2 entry(ies) taken in: w1 s2",
                      self.tool("inhand.py", "import", self.state, old,
                                "--session", "sess-old").stdout)
        self.assertIn("0 entry(ies) taken in",
                      self.tool("inhand.py", "import", self.state,
                                os.path.join(old, "inhand.json"),
                                "--session", "sess-old").stdout)
        self.assertEqual(self.kept()["in_hand"], [{"id": "w1", "text": "awaiting the sheet",
                                                   "at": T, "session": "sess-old"}])
        self.tool("inhand.py", "import", self.state, self.state, code=1)

    def test_the_hook_records_the_helpers_of_another_session(self):
        from hypo import brief, inhand
        where = brief.brief_dir(self.project, self.env)
        inhand.launched(where, "sess-a", "principal:grader", "grade it", T)
        said = self.hook("brief-session.py", {"hook_event_name": "SessionStart",
                                              "source": "startup", "session_id": "sess-b"},
                         "inhand")
        self.assertIn("Helpers session sess-a recorded as started and not ended: "
                      "h1 principal:grader.", said)

    def test_with_no_state_set_the_hook_says_so(self):
        os.remove(os.path.join(self.env["HOME"], ".claude", "principal", "state.json"))
        said = self.hook("brief-session.py", {"hook_event_name": "SessionStart",
                                              "source": "startup", "session_id": "s"},
                         "inhand")
        self.assertIn("No state directory is recorded for this project", said)
        self.assertNotIn("state.py set", said)

    def record(self, **data):
        return self.write(os.path.join(self.tmp, "scratch", "speaker", "ordo", "session.json"),
                          {"data": data})

    def test_seed_takes_entries_and_jobs_back_under_their_ids(self):
        record = self.record(at=T, rev=3,
                             in_hand=[{"id": "w9", "text": "a fetch", "at": T,
                                       "session": "sess-a"}, "a plain one"],
                             schedule=[], holder="sess-a",
                             jobs={"bell-check": {"made_at": T, "session": "sess-a"}})
        self.assertIn("2 entry(ies) taken back: w9 w10",
                      self.tool("inhand.py", "seed", self.state, record, "--at", LATER,
                                "--session", "sess-b").stdout)
        kept = self.kept()
        self.assertEqual([(e["id"], e["text"], e["session"]) for e in kept["in_hand"]],
                         [("w9", "a fetch", "sess-a"), ("w10", "a plain one", "sess-b")])
        self.assertEqual(kept["jobs"], {"bell-check": {"made_at": T, "session": "sess-a"}})
        self.assertEqual(kept["holder"], "sess-a")

    def test_seed_refuses_where_the_list_is_the_newer(self):
        self.tool("inhand.py", "job", self.state, "bell-check", "--made", OLD,
                  "--session", "sess-b")
        record = self.record(at="2000-01-01T00:00:00Z", in_hand=[{"id": "w1", "text": "gone"}],
                             schedule=[])
        self.assertIn("the list is the newer",
                      self.tool("inhand.py", "seed", self.state, record, "--at", LATER,
                                "--session", "sess-b", code=1).stderr)
        self.assertEqual(self.kept()["jobs"],
                         {"bell-check": {"made_at": OLD, "session": "sess-b"}})
        self.tool("inhand.py", "seed", self.state, self.record(in_hand=[], schedule=[]),
                  "--at", LATER, "--session", "sess-b", code=1)

    def test_seed_from_a_newer_record_makes_the_list_the_record_s(self):
        # the list as a restore left it: an entry finished since, and none added since
        self.tool("inhand.py", "add", self.state, "finished since", "--at", OLD,
                  "--session", "sess-a")
        self.tool("inhand.py", "add", self.state, "still in hand", "--at", OLD,
                  "--session", "sess-a")
        record = self.record(at="2999-01-01T00:00:00Z", schedule=[],
                             in_hand=[{"id": "w2", "text": "still in hand", "at": OLD,
                                       "session": "sess-a"},
                                      {"id": "w3", "text": "added since", "at": OLD,
                                       "session": "sess-a"}],
                             jobs={"bell-check": {"made_at": OLD, "session": "sess-a"}},
                             holder="sess-a")
        self.assertIn("1 entry(ies) taken back: w3",
                      self.tool("inhand.py", "seed", self.state, record, "--at", OLD,
                                "--session", "sess-b").stdout)
        kept = self.kept()
        self.assertEqual([e["text"] for e in kept["in_hand"]], ["still in hand", "added since"])
        self.assertEqual((kept["holder"], kept["jobs"]),
                         ("sess-a", {"bell-check": {"made_at": OLD, "session": "sess-a"}}))
        self.assertEqual(self.tool("inhand.py", "add", self.state, "next", "--at", OLD,
                                   "--session", "sess-b").stdout.strip(), "w4")


class CardClearTest(unittest.TestCase):
    RESOLVED = {"next": {"kind": "work", "prompt": "Approve the rows?", "case": "A case.",
                         "line": "Line: x", "recommendation": "Approve.", "how": "Say so.",
                         "lead_review": "y", "asks": True,
                         "put_at": T, "resolved_at": LATER},
                "updated": LATER}

    def test_clear_removes_every_field_but_what_the_page_reads_for_a_carry(self):
        write, found = card.clear(self.RESOLVED, LATER)
        self.assertEqual(found, [])
        self.assertEqual(write, {"next": {k: {"__delete__": True}
                                          for k in ("prompt", "case", "line", "how",
                                                    "kind", "lead_review",
                                                    "recommendation")},
                                 "updated": LATER})
        self.assertEqual(card.check(write), [])
        partial = {"next": {"prompt": "Water.", "put_at": T, "resolved_at": LATER}}
        self.assertEqual(card.clear(partial, LATER)[0]["next"],
                         {"prompt": {"__delete__": True}})

    def test_clear_refuses_what_is_not_resolved_or_already_clear(self):
        pending = {"next": {"kind": "work", "prompt": "Water.", "put_at": LATER,
                            "resolved_at": T}}
        self.assertEqual(card.clear(pending, LATER)[0], None)
        self.assertEqual(card.clear({"next": {"kind": "work", "prompt": "x"}}, LATER)[0],
                         None)
        self.assertEqual(card.clear({"next": {"put_at": T, "resolved_at": LATER,
                                              "asks": False}}, LATER)[0], None)
        self.assertEqual(card.clear(self.RESOLVED, "now")[0], None)
        self.assertEqual(card.clear({"data": self.RESOLVED}, LATER)[1], [])

    def test_check_refuses_a_resolved_card_that_carries_a_prompt_and_no_other(self):
        self.assertEqual(len(card.check(self.RESOLVED)), 1)
        self.assertEqual(card.check({"next": {"resolved_at": LATER}, "updated": LATER}), [])
        # a new action put after a stale resolution is not resolved
        newer = {"next": {"kind": "work", "prompt": "Water.", "put_at": LATER,
                          "resolved_at": T}, "updated": LATER}
        self.assertEqual(card.check(newer), [])
        bare = {"next": {"kind": "work", "prompt": "Water.", "resolved_at": T},
                "updated": LATER}
        self.assertEqual(len(card.check(bare)), 1)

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
            self.assertIn("a resolved action is written clear", done.stderr)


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
    def run_check(self, *args, env=None):
        return subprocess.run([sys.executable, "-B", os.path.join(HERE, "continuity.py"),
                               "check", "--now", LATER] + list(args), cwd=self.project,
                              capture_output=True, text=True, env=env or self.env,
                              timeout=120)

    def faults(self, *args, code=None, env=None):
        """The FAULT and UNCHECKED lines; the exit is 1 where there are any and
        0 where there are none, unless ``code`` says otherwise."""
        done = self.run_check(*args, env=env)
        found = [l for l in done.stdout.splitlines() if l.startswith(("FAULT:", "UNCHECKED:"))]
        self.assertEqual(done.returncode, code if code is not None else (1 if found else 0),
                         (done.stdout, done.stderr))
        return found

    def notes(self, *args):
        done = self.run_check(*args)
        return [l for l in done.stdout.splitlines() if l.startswith("NOTE:")]

    def record(self, **data):
        return self.write(os.path.join(self.tmp, "record.json"), {"data": data})

    def kept(self, **more):
        os.makedirs(self.state, exist_ok=True)
        state.mark(self.state, state.STATE_KIND)
        data = dict({"in_hand": [], "schedule": [], "next": 1, "rev": 1, "jobs": {},
                     "changed": T}, **more)
        self.write(os.path.join(self.state, "inhand.json"), data)
        self.write(os.path.join(self.state, "LAST-BACKUP"), LATER + "\n")
        return data

    def test_nothing_given_is_ok(self):
        done = self.run_check()
        self.assertEqual((done.returncode, done.stdout), (0, "ok: nothing was given to check\n"))

    def test_every_input_named_and_missing_or_empty_is_a_fault(self):
        absent = os.path.join(self.tmp, "absent")
        empty_file = self.write(os.path.join(self.tmp, "empty.json"), "")
        empty_doc = self.write(os.path.join(self.tmp, "empty-doc.json"), "{}")
        bad = self.write(os.path.join(self.tmp, "bad.json"), "{")
        empty_dir = os.path.join(self.tmp, "empty-dir")
        os.makedirs(empty_dir)
        for args in (("--current", absent), ("--current", empty_file), ("--current", bad),
                     ("--current", empty_doc), ("--session-record", absent, "--session", "a"),
                     ("--state", absent), ("--state", empty_dir), ("--lines", absent),
                     ("--lines", empty_dir), ("--state", absent, "--scratch", empty_dir),
                     ("--state", empty_dir, "--scratch", absent), ("--scratch", empty_dir),
                     ("--prs", bad)):
            found = self.faults(*args)
            self.assertTrue(found and all(f.startswith("FAULT:") for f in found), (args, found))
        # a state directory with no marker, or with no list in it, is a fault too
        os.makedirs(self.state)
        self.write(os.path.join(self.state, "LAST-BACKUP"), LATER)
        self.assertIn("carries no marker", self.faults("--state", self.state)[0])
        state.mark(self.state, state.STATE_KIND)
        self.assertIn("inhand.json is missing", self.faults("--state", self.state)[0])
        self.assertIn("is lost: restore it (persist.py restore state)",
                      self.faults("--state", absent)[0])
        self.tool("continuity.py", "check", "--now", "soon", code=2)
        self.tool("continuity.py", "check", "--now", "2030-01-02T03:04:05", code=2)

    def test_work_in_hand_and_its_record_compared_by_content_and_time(self):
        entry = {"id": "w1", "text": "a fetch", "at": T, "session": "s1"}
        kept = self.kept(in_hand=[entry], rev=40, holder="s1", scheduler=False)
        same = dict(at=LATER, rev=40, in_hand=[entry], schedule=[], jobs={}, holder="s1",
                    scheduler=False)
        self.assertEqual(self.faults("--state", self.state, "--session-record",
                                     self.record(**same), "--session", "s1"), [])
        # a list rebuilt after a loss counts again from one: the count is never read;
        # the record, written after the list's change, is the newer: seed from it
        self.kept(in_hand=[entry, dict(entry, id="w2", text="new")], rev=3, holder="s1",
                  scheduler=False)
        found = self.faults("--state", self.state, "--session-record", self.record(**same),
                            "--session", "s1")
        self.assertEqual(found, [
            "FAULT: work in hand: the session record (ordo/session), written at %s, is newer "
            "than the list in $STATE, changed at %s, and they differ; seed the list from the "
            "record (inhand.py seed), then export it" % (LATER, T)])
        # the list changed after the record and differs: send the record again
        self.kept(in_hand=[], rev=4, holder="s1", scheduler=False,
                  changed="2030-01-04T00:00:00Z")
        found = self.faults("--state", self.state, "--session-record", self.record(**same),
                            "--session", "s1")
        self.assertEqual(found, [
            "FAULT: work in hand: the list in $STATE, changed at 2030-01-04T00:00:00Z, is newer "
            "than the session record (ordo/session), written at %s, and they differ; export "
            "it again and send it" % LATER])
        # the list changed after the record was written
        self.kept(**dict(kept, changed="2030-01-04T00:00:00Z"))
        found = self.faults("--state", self.state, "--session-record", self.record(**same),
                            "--session", "s1")
        self.assertEqual(len(found), 1)
        self.assertIn("changed at 2030-01-04T00:00:00Z, after", found[0])
        self.kept(**kept)
        found = self.faults("--state", self.state, "--session-record",
                            self.record(**dict(same, at=None)), "--session", "s1")
        self.assertIn("no time it was written at", found[0])

    def test_a_restore_is_noted_with_the_time_of_its_copy(self):
        self.kept(changed=T)
        self.write(os.path.join(self.state, "RESTORED"), "%s %s\n" % (T, LATER))
        done = self.run_check("--state", self.state)
        self.assertEqual(done.stdout.splitlines()[0],
                         "NOTE: state: restored at %s from a copy of %s; what changed after "
                         "that copy is lost" % (LATER, T))
        self.assertEqual(done.returncode, 0)
        # once the list changes after the restore the note goes
        self.kept(changed="2030-01-03T04:00:00Z")
        self.write(os.path.join(self.state, "RESTORED"), "%s %s\n" % (T, LATER))
        self.assertEqual(self.notes("--state", self.state, "--now", "2030-01-03T05:00:00Z"),
                         [])

    def test_timed_jobs(self):
        old = "2029-12-27T03:04:05Z"
        base = dict(at=T, in_hand=[], schedule=[], holder="s1")
        found = self.faults("--session-record", self.record(
            jobs={"bell-check": {"made_at": old, "session": "s1"},
                  "evening-seal": {"made_at": T, "session": "s0"}}, **base), "--session", "s1")
        self.assertEqual(found, [
            "FAULT: timed job bell-check: made %s, more than 5 days ago; make it again" % old,
            "FAULT: timed job evening-seal: made by session s0, and ended with it"])
        found = self.faults("--session-record", self.record(**base), "--session", "s1")
        self.assertEqual(len(found), 2)
        self.assertTrue(all("no time of its making" in f for f in found))
        found = self.faults("--session-record", self.record(
            jobs={"bell-check": {"made_at": "2031-01-01T00:00:00Z", "session": "s1"},
                  "evening-seal": {"made_at": "tomorrow-ish", "session": "s1"}}, **base),
                            "--session", "s1")
        self.assertIn("ahead of the clock", found[0])
        self.assertIn("is no time", found[1])
        self.assertIn("is no time", self.faults("--session-record", self.record(
            jobs={"bell-check": {"made_at": "2030-01-02T03:04:05", "session": "s1"},
                  "evening-seal": {"made_at": T, "session": "s1"}}, **base),
            "--session", "s1")[0])
        # held by another session, or no session known
        found = self.faults("--session-record", self.record(**base), "--session", "s2")
        self.assertEqual(found, ["FAULT: timed jobs: held by session s1, not by this one; take "
                                 "them (inhand.py hold) and make them"])
        found = self.faults("--session-record", self.record(**base))
        self.assertIn("the session's id is not known", found[0])
        # no scheduler: a standing note, and no fault
        quiet = self.record(scheduler=False, **base)
        self.assertEqual(self.faults("--session-record", quiet, "--session", "s1"), [])
        self.assertEqual(len(self.notes("--session-record", quiet, "--session", "s1")), 1)

    def test_backup_age(self):
        self.kept()
        os.remove(os.path.join(self.state, "LAST-BACKUP"))
        self.assertIn("no LAST-BACKUP", self.faults("--state", self.state)[0])
        self.write(os.path.join(self.state, "LAST-BACKUP"), "2030-01-02T02:00:00Z\n")
        self.assertIn("more than 24 hours ago", self.faults("--state", self.state)[0])
        self.assertEqual(self.faults("--state", self.state, "--backup-age", "48"), [])
        self.write(os.path.join(self.state, "LAST-BACKUP"), "yesterday")
        self.assertIn("holds no time", self.faults("--state", self.state)[0])
        self.write(os.path.join(self.state, "LAST-BACKUP"), "2031-01-01T00:00:00Z")
        self.assertIn("ahead of the clock", self.faults("--state", self.state)[0])

    def test_a_resolved_card_with_a_prompt(self):
        cur = self.write(os.path.join(self.tmp, "current.json"),
                         {"next": {"kind": "work", "prompt": "Water.", "put_at": T,
                                   "resolved_at": LATER}, "updated": LATER})
        self.assertEqual(len(self.faults("--current", cur)), 1)
        # held by a carried office: a note, and no fault
        self.assertEqual(self.faults("--current", cur, "--office-carried"), [])
        self.assertEqual(len(self.notes("--current", cur, "--office-carried")), 1)
        self.write(cur, {"next": {"kind": "work", "prompt": "Water.", "put_at": T,
                                  "resolved_at": LATER, "asks": False}, "updated": LATER})
        self.assertEqual(len(self.faults("--current", cur, "--office-carried")), 1)
        self.write(cur, {"next": {"kind": "work", "put_at": T, "resolved_at": LATER},
                         "updated": LATER})
        self.assertEqual(self.faults("--current", cur), [])
        self.write(cur, {"next": {"kind": "work", "prompt": "Water.", "put_at": LATER,
                                  "resolved_at": T}, "updated": LATER})
        self.assertEqual(self.faults("--current", cur), [])

    def board(self):
        """A sitting's scratch, and the `$STATE` whose board the test writes
        job by job (`put_job`)."""
        scratch = os.path.join(self.tmp, "scratch")
        os.makedirs(os.path.join(scratch, "questions"), exist_ok=True)
        state.mark(scratch, state.SITTING_KIND)
        self.kept()
        return scratch, self.state

    def put_job(self, home, doc):
        path = os.path.join(home, "board.json")
        data = {"schema": 2, "rev": 1, "meta": {}, "jobs": {}}
        if os.path.exists(path):
            with open(path) as fh:
                data = json.load(fh)
        data["jobs"][doc["id"]] = doc
        self.write(path, data)

    def test_a_sealed_prediction_left_ungraded(self):
        scratch, board = self.board()
        reply = os.path.join(scratch, "coordinator", "replies", "s1-b1-1-seal")
        self.put_job(board,
                   {"id": "s1-b1-1-seal", "kind": "seal", "state": "done",
                    "inputs": {"question": os.path.join(scratch, "questions", "1.md")},
                    "result": {"reply": reply}, "updated": "2030-01-01T00:00:00Z"})
        self.put_job(board,
                   {"id": "s1-b1-2-seal", "kind": "seal", "state": "done",
                    "inputs": {"question": os.path.join(scratch, "questions", "2.md")},
                    "result": {"reply": reply + "-2"}, "updated": T})
        self.put_job(board,
                   {"id": "s1-b1-2-grade", "kind": "grade", "state": "queued",
                    "inputs": {"sealed": reply + "-2"}, "updated": T})
        sealed = self.write(os.path.join(scratch, "sealed", "review-3.md"), "x\n")
        found = self.faults("--state", board, "--scratch", scratch)
        self.assertEqual(found, [
            "FAULT: sealed: %s has no grade and no answer after 24 hours" % reply,
            "FAULT: sealed: %s has no grade and no answer after 24 hours" % sealed])
        # a seal made within the age is not yet a fault
        self.assertEqual(self.faults("--state", board, "--scratch", scratch, "--seal-age",
                                     "1000000"), [])
        self.write(os.path.join(scratch, "answers", "1.md"), "restated\n")
        self.write(os.path.join(scratch, "answers", "review-3.md"), "restated\n")
        self.assertEqual(self.faults("--state", board, "--scratch", scratch), [])

    def test_a_board_restored_and_not_reconciled(self):
        from hypo import board as board_mod
        scratch, home = self.board()
        self.put_job(home, {"id": "s1-b1-1-fetch", "kind": "fetch", "state": "done"})
        self.assertEqual(self.faults("--state", home, "--scratch", scratch), [])
        board_mod.mark_restored(home, T, LATER)
        found = self.faults("--state", home, "--scratch", scratch)
        self.assertEqual(len(found), 1)
        self.assertIn("board.py reconcile", found[0])

    def test_a_reply_for_a_job_the_board_does_not_hold_warns(self):
        from hypo import board as board_mod
        scratch, home = self.board()
        empty = board_mod.Board(None, {}, 0, [])
        begun = board_mod.init(empty, "doc:abc", T)
        with open(os.path.join(home, "board.json"), "w") as fh:
            json.dump(board_mod.commit(empty, begun, T), fh)
        reply = self.write(os.path.join(scratch, "coordinator", "replies", "s1-b2-3-fetch"),
                           "status: ok\n")
        self.write(os.path.join(scratch, "coordinator", "replies", "notes"), "x\n")
        # no restore recorded: said, none recorded
        done = self.run_check("--state", home, "--scratch", scratch)
        self.assertIn("(none recorded)", done.stdout)
        self.write(os.path.join(home, "RESTORED"), "- 2000-01-01T00:00:00Z\n")
        done = self.run_check("--state", home, "--scratch", scratch)
        warned = [l for l in done.stdout.splitlines() if l.startswith("WARNING:")]
        self.assertEqual(len(warned), 1, done.stdout)
        self.assertIn(reply, warned[0])
        self.assertIn("persist.py restored state", warned[0])
        # a warning is no fault
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("ok:", done.stdout)
        # a restore recorded after the reply was written explains it
        self.write(os.path.join(home, "RESTORED"), "- 2099-01-01T00:00:00Z\n")
        done = self.run_check("--state", home, "--scratch", scratch)
        self.assertNotIn("WARNING:", done.stdout)
        # a job the board holds is no sign
        self.write(os.path.join(home, "RESTORED"), "- 2000-01-01T00:00:00Z\n")
        given = [{"id": "s1-b2-3-fetch", "sitting": "s1", "batch": "b2", "row": "3",
                  "kind": "fetch", "tier": "small", "waits_on": [], "inputs": {}}]
        added, _ = board_mod.add(begun._replace(rev=1), given, T)
        with open(os.path.join(home, "board.json"), "w") as fh:
            json.dump(board_mod.commit(begun._replace(rev=1), added, T), fh)
        done = self.run_check("--state", home, "--scratch", scratch)
        self.assertNotIn("WARNING:", done.stdout)

    def test_a_job_added_between_the_reads_is_never_named(self):
        import importlib
        from unittest import mock
        from hypo import board as board_mod
        tool = importlib.import_module("continuity")
        scratch, home = self.board()
        self.write(os.path.join(home, "RESTORED"), "- 2000-01-01T00:00:00Z\n")
        empty = board_mod.Board(None, {}, 0, [])
        begun = board_mod.init(empty, "doc:abc", T)
        self.write(os.path.join(home, "board.json"), board_mod.commit(empty, begun, T))
        self.write(os.path.join(scratch, "coordinator", "replies", "s1-b2-3-fetch"), "x\n")
        given = [{"id": "s1-b2-3-fetch", "sitting": "s1", "batch": "b2", "row": "3",
                  "kind": "fetch", "tier": "small", "waits_on": [], "inputs": {}}]
        added, _ = board_mod.add(begun._replace(rev=1), given, T)
        real = os.listdir

        def listing(path):
            got = real(path)
            if path.endswith("replies"):
                # the job is added while the directory is read
                self.write(os.path.join(home, "board.json"),
                           board_mod.commit(begun._replace(rev=1), added, T))
            return got
        with mock.patch.object(tool.os, "listdir", listing):
            self.assertEqual(tool._lost_replies(home, scratch), [])

    def test_a_seal_is_matched_to_its_grade_only_by_a_grade_done(self):
        now = continuity.when(LATER)
        seal = {"id": "a-seal", "kind": "seal", "state": "done",
                "inputs": {"question": "/q/1.md"}, "result": {"reply": "/r/1"}, "updated": T}
        grade = {"id": "a-grade", "kind": "grade", "state": "done",
                 "inputs": {"sealed": "/r/1"},
                 "result": {"reply": "agrees. The same reason.\nstatus: ok"}}
        self.assertEqual(continuity.sealed([seal, grade], {}, [], now, 1), [])
        self.assertEqual(len(continuity.sealed([seal, dict(grade, state="failed")], {}, [],
                                               now, 1)), 1)
        self.assertEqual(len(continuity.sealed([seal, dict(grade, inputs={"sealed": "/r/2"})],
                                               {}, [], now, 1)), 1)
        self.assertEqual(continuity.sealed([dict(seal, state="claimed")], {}, [], now, 1), [])
        # a seal with no time is a fault whatever the age
        self.assertEqual(len(continuity.sealed([dict(seal, updated=None)], {}, [], now,
                                               1e9)), 1)

    def test_a_grade_is_read_from_the_head_of_the_grader_s_reply(self):
        for words, grade in (
                ("agrees. The deciding reason is the same in both.\nstatus: ok\n", "agrees"),
                ("`silent`: the record does not decide.\n\nstatus: ok", "silent"),
                ("**diverges in part**, the second reason is missed.\nstatus: ok",
                 "diverges in part"),
                ("Grade: verdict only. Same verdict, other reason.\nstatus: ok",
                 "verdict only"),
                ("diverges: another verdict.\nstatus: ok", "diverges"),
                ("agrees. A reason.\nstatus: failed", None),
                ("agreesome words\nstatus: ok", None),
                ("I could not read the answer.\nstatus: failed", None),
                ("agrees.", None),
                ("The grade is `agrees`: the same reason.\nstatus: ok", "agrees"),
                ("**Grade:** agrees. The same reason.\nstatus: ok", "agrees"),
                ("agrees in general but gives no verdict: short of the edge.\nstatus: ok",
                 None),
                ("agrees with the verdict only; another reason.\nstatus: ok", None)):
            self.assertEqual(continuity.grade_of(words), grade, words)

    def sitting_with_seals(self):
        """A sitting's scratch and board, the grader's replies in its own form:
        a speaker's seal agreed, one failed and noted, one failed and not
        noted, one never graded; a clean reader's seal agreed, one failed and
        noted, one whose grade job failed."""
        scratch, board = self.board()
        replies = os.path.join(scratch, "coordinator", "replies")
        sealed = {n: self.write(os.path.join(scratch, "sealed", n + ".md"), "x\n")
                  for n in ("review-1", "review-2", "review-3", "review-4")}
        seals = {}
        for jid in ("s9-b1-1-seal", "s9-b1-2-seal", "s9-b1-3-seal"):
            seals[jid] = self.write(os.path.join(replies, jid), "the sealed answer\n")
            self.put_job(board,
                       {"id": jid, "kind": "seal", "state": "done",
                        "inputs": {"question": os.path.join(scratch, "questions", jid)},
                        "result": {"reply": seals[jid]}, "updated": T})

        def grade(jid, target, words, state_="done"):
            reply = self.write(os.path.join(replies, jid), words)
            self.put_job(board,
                       {"id": jid, "kind": "grade", "state": state_,
                        "inputs": {"sealed": target}, "result": {"reply": reply},
                        "updated": T})
        grade("g1", sealed["review-1"], "agrees. The same reason.\nstatus: ok\n")
        grade("g2", sealed["review-2"], "diverges: another verdict.\nstatus: ok\n")
        grade("g3", sealed["review-3"], "verdict only. Another reason.\nstatus: ok\n")
        grade("g4", seals["s9-b1-1-seal"], "silent: the record does not decide.\nstatus: ok\n")
        grade("g5", seals["s9-b1-2-seal"], "diverges in part: one reason.\nstatus: ok\n")
        grade("g6", seals["s9-b1-3-seal"], "agrees.\nstatus: ok\n", state_="failed")
        noted = ["s203001020304-review-2", "s9-b1-2-seal"]
        return scratch, board, sealed, seals, noted

    def test_graded_sealed_texts_and_those_left(self):
        scratch, board, sealed, seals, noted = self.sitting_with_seals()
        with open(os.path.join(board, "board.json")) as fh:
            jobs = list(json.load(fh)["jobs"].values())
        done, left = continuity.graded(jobs, sealed.values(), noted, "s203001020304")
        self.assertEqual(sorted(done), sorted([sealed["review-1"], sealed["review-2"],
                                               seals["s9-b1-1-seal"], seals["s9-b1-2-seal"]]))
        self.assertEqual(sorted(left), sorted([sealed["review-3"], sealed["review-4"],
                                               seals["s9-b1-3-seal"]]))
        # a failed grade whose note is not on the notebook is left
        self.assertNotIn(sealed["review-2"],
                         continuity.graded(jobs, sealed.values(), [], "s203001020304")[0])

    def test_prune_removes_what_is_graded_and_recorded_and_names_what_is_left(self):
        scratch, board, sealed, seals, noted = self.sitting_with_seals()
        # a note that only waits in the scratch is not the notebook's
        self.write(os.path.join(scratch, "predictions", "s203001020304-review-3.txt"),
                   "divergence: prediction s203001020304-review-3 by speaker of a review, "
                   "graded verdict only, direction other · action: x · whose: ai · price: "
                   "none · budget: none")
        outside = self.write(os.path.join(self.tmp, "outside.md"), "x\n")
        os.symlink(outside, os.path.join(scratch, "sealed", "review-5.md"))
        with open(fixture("valid"), encoding="utf-8") as fh:
            data = json.load(fh)
        q = next(x for x in data["questions"] if x["id"] == "canon")
        q["notes"] = [{"section": "hinge", "body":
                       "divergence: prediction %s by speaker of a review, graded diverges, "
                       "direction other · action: read more · whose: ai · price: none · "
                       "budget: none" % seal} for seal in noted]
        graph = self.write(os.path.join(self.tmp, "graph.json"), data)
        done = self.tool("continuity.py", "prune", "--scratch", scratch, "--state", board,
                         "--graph", graph, "--sitting", "s203001020304")
        said = done.stdout.splitlines()
        self.assertEqual(sorted(l for l in said if l.startswith("removed: ")), sorted(
            "removed: %s" % p for p in (sealed["review-1"], sealed["review-2"],
                                        seals["s9-b1-1-seal"], seals["s9-b1-2-seal"])))
        self.assertEqual(sorted(l for l in said if l.startswith("ungraded: ")), sorted(
            "ungraded: %s" % p for p in (sealed["review-3"], sealed["review-4"],
                                         seals["s9-b1-3-seal"])))
        self.assertEqual(sorted(os.listdir(os.path.join(scratch, "sealed"))),
                         ["review-3.md", "review-4.md", "review-5.md"])
        self.assertTrue(os.path.isfile(outside))
        self.assertFalse(os.path.exists(seals["s9-b1-1-seal"]))
        self.tool("continuity.py", "prune", "--scratch", scratch, "--state", board,
                  "--graph", graph, "--sitting", "s1", code=1)
        self.tool("continuity.py", "prune", "--scratch", scratch, "--state",
                  os.path.join(self.tmp, "no-board"), "--graph", graph,
                  "--sitting", "s203001020304", code=1)

    def lines_with(self, url):
        base = os.path.join(self.tmp, "lines")
        self.write(os.path.join(base, "lines", "l1.json"),
                   {"id": "l1", "title": "A build", "kind": "work", "state": "open",
                    "pr": url})
        return base

    def test_an_open_line_whose_pull_request_is_merged(self):
        url = "https://example.invalid/o/r/pull/7"
        base = self.lines_with(url)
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

    def test_a_pull_request_that_cannot_be_read_is_unchecked_and_exits_one(self):
        url = "https://example.invalid/o/r/pull/7"
        base = self.lines_with(url)
        prs = self.write(os.path.join(self.tmp, "prs.json"), [{"url": "other", "state": "OPEN"}])
        self.assertEqual(self.faults("--lines", base, "--prs", prs, code=1),
                         ["UNCHECKED: line pull request %s: not among --prs" % url])
        fake = os.path.join(self.tmp, "bin")
        self.write(os.path.join(fake, "gh"), "#!/bin/sh\necho 'not logged in' >&2\nexit 1\n")
        os.chmod(os.path.join(fake, "gh"), 0o755)
        env = dict(self.env, PATH=fake + os.pathsep + self.env.get("PATH", ""))
        found = self.faults("--lines", base, code=1, env=env)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("UNCHECKED: line pull request %s: gh pr view"
                                            % url), found[0])

    def repo(self):
        remote = os.path.join(self.tmp, "remote.git")
        git("init", "--bare", "-b", "main", remote, cwd=self.tmp)
        main = os.path.join(self.tmp, "main")
        git("clone", "-q", remote, main, cwd=self.tmp)
        git("checkout", "-q", "-b", "main", cwd=main)
        self.write(os.path.join(main, "f"), "1\n")
        git("add", "f", cwd=main)
        git("commit", "-q", "-m", "one", cwd=main)
        git("push", "-q", "-u", "origin", "main", cwd=main)
        git("remote", "set-head", "origin", "main", cwd=main)
        return remote, main

    def test_the_repository(self):
        remote, main = self.repo()
        # a merged build in a worktree, a merged branch, and a branch still open
        tree = os.path.join(self.tmp, "tree")
        git("worktree", "add", "-q", "-b", "build", tree, cwd=main)
        self.write(os.path.join(tree, "g"), "2\n")
        git("add", "g", cwd=tree)
        git("commit", "-q", "-m", "two", cwd=tree)
        build_tip = git("rev-parse", "HEAD", cwd=tree)
        # a branch whose tip comes before the merged head is merged too
        git("branch", "early", "main", cwd=main)
        git("branch", "done", "main", cwd=main)
        git("branch", "open", "main", cwd=main)
        git("branch", "fork", "main", cwd=main)
        done_tip = git("rev-parse", "done", cwd=main)
        main_tip = git("rev-parse", "main", cwd=main)
        prs = self.write(os.path.join(self.tmp, "prs.json"), [
            {"url": "u/1", "state": "MERGED", "headRefName": "build", "headRefOid": build_tip},
            {"url": "u/2", "state": "MERGED", "headRefName": "done", "headRefOid": done_tip},
            {"url": "u/3", "state": "MERGED", "headRefName": "open", "headRefOid": "f" * 40},
            {"url": "u/4", "state": "MERGED", "headRefName": "early", "headRefOid": build_tip},
            {"url": "u/5", "state": "MERGED", "headRefName": "fork", "headRefOid": main_tip,
             "isCrossRepository": True},
            {"url": "u/6", "state": "MERGED", "headRefName": "main", "headRefOid": main_tip}])
        found = self.faults("--repo", main, "--prs", prs)
        self.assertEqual(found, [
            "FAULT: worktree %s: its branch build is the head of u/1, merged"
            % os.path.realpath(tree),
            "FAULT: branch build: the head of u/1, merged",
            "FAULT: branch done: the head of u/2, merged",
            "FAULT: branch early: the head of u/4, merged"])
        # the remote moves on: the main checkout is behind
        other = os.path.join(self.tmp, "other")
        git("clone", "-q", remote, other, cwd=self.tmp)
        self.write(os.path.join(other, "h"), "3\n")
        git("add", "h", cwd=other)
        git("commit", "-q", "-m", "three", cwd=other)
        git("push", "-q", cwd=other)
        git("worktree", "remove", "--force", tree, cwd=main)
        git("branch", "-q", "-D", "build", "done", "early", cwd=main)
        self.assertEqual(self.faults("--repo", main, "--prs", prs), [])
        found = self.faults("--repo", main, "--prs", prs, "--fetch")
        self.assertEqual(found, ["FAULT: main checkout %s: 1 commit(s) behind its upstream"
                                 % os.path.realpath(main)])
        git("merge", "-q", "--ff-only", "origin/main", cwd=main)
        done = self.run_check("--repo", main, "--prs", prs)
        self.assertEqual((done.returncode, done.stdout),
                         (0, "ok: repository %s\n" % main))
        # changes not committed, another branch, no upstream
        self.write(os.path.join(main, "f"), "changed\n")
        self.assertEqual(self.faults("--repo", main, "--prs", prs),
                         ["FAULT: main checkout %s: holds changes not committed"
                          % os.path.realpath(main)])
        git("checkout", "-q", "--", "f", cwd=main)
        git("checkout", "-q", "-b", "local", cwd=main)
        found = self.faults("--repo", main, "--prs", prs)
        self.assertEqual(found, [
            "FAULT: main checkout %s: stands on local, not on main" % os.path.realpath(main),
            "FAULT: main checkout %s: no upstream to compare with" % os.path.realpath(main)])

    def test_the_main_checkout_s_own_branch_is_never_flagged(self):
        trees = [{"path": "/m", "branch": "develop", "head": "a"}]
        merged = [{"url": "u", "headRefName": "develop", "headRefOid": "a"},
                  {"url": "v", "headRefName": "trunk", "headRefOid": "b"}]
        self.assertEqual(continuity.repository(trees, {"develop": "a", "trunk": "b"}, merged,
                                               lambda tip, oid: False, 0),
                         ["branch trunk: the head of v, merged"])
        self.assertEqual(continuity.repository(trees, {"develop": "a", "trunk": "b"}, merged,
                                               lambda tip, oid: False, 0, default="trunk"),
                         ["main checkout /m: stands on develop, not on trunk"])

    def test_a_repository_that_cannot_be_read_is_unchecked(self):
        prs = self.write(os.path.join(self.tmp, "prs.json"), [])
        found = self.faults("--repo", os.path.join(self.tmp, "none"), "--prs", prs, code=1)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("UNCHECKED: repository"))


class RecordTest(Base):
    """The check and the prune by the record's flag."""
    board, kept, record = ContinuityTest.board, ContinuityTest.kept, ContinuityTest.record

    def begun(self):
        """A state directory and a scratch that give a fault of each kind the board and the
        list give; the arguments of the check."""
        from test_board import content, job
        scratch, home = self.board()
        entry = {"id": "w1", "text": "a fetch", "at": T, "session": "s1"}
        os.makedirs(self.state, exist_ok=True)
        self.assertEqual(home, self.state)
        self.kept(in_hand=[entry], rev=4)
        reply = os.path.join(scratch, "coordinator", "replies", "s1-b1-r1-seal")
        self.write(os.path.join(home, "board.json"), content([
            job(row="r1", kind="seal", state="done", created="2030-01-01T00:00:00Z",
                inputs={"question": os.path.join(scratch, "questions", "1.md")},
                result={"reply": reply})]))
        self.write(reply, "status: ok\n")
        self.write(os.path.join(scratch, "coordinator", "replies", "s1-b2-r3-fetch"), "x\n")
        self.config([self.state])
        return ("--state", home, "--scratch", scratch, "--session-record",
                self.record(at=LATER, rev=4, in_hand=[], schedule=[], jobs={}), "--session", "s1")

    def config(self, states):
        path = self.write(os.path.join(self.env["HOME"], ".claude", "principal", "state.json"),
                          {"projects": {KEY + str(n or ""): s for n, s in enumerate(states)},
                           "sittings": {}})
        os.chmod(path, 0o600)

    def said(self, args, tools=HERE):
        done = subprocess.run([sys.executable, "-B", os.path.join(tools, "continuity.py"), "check",
                               "--now", LATER, *args], cwd=self.project, capture_output=True,
                              text=True, env=self.env, timeout=120)
        return done.returncode, done.stdout, done.stderr

    def test_at_files_as_before_and_at_store_the_same(self):
        from test_combined import before, to_store
        args = self.begun()
        want = self.said(args)
        self.assertEqual((want[0], want[2]), (1, ""))
        for words in ("FAULT: work in hand: the session record", "FAULT: sealed: ",
                      "s1-b2-r3-fetch"):
            self.assertIn(words, want[1])
        self.assertEqual(self.said(args, before(self)), want)
        to_store(self.env, {KEY: self.state})
        for name in ("board.json", "inhand.json"):
            self.assertFalse(os.path.exists(os.path.join(self.state, name)))
        self.assertEqual(self.said(args), want)

    def test_none_stands_in_the_store_said_as_no_file(self):
        from test_combined import to_store
        args = self.begun()
        for name in ("board.json", "inhand.json"):
            os.remove(os.path.join(self.state, name))
        want = self.said(args)
        self.assertIn("inhand.json is missing", want[1])
        self.assertIn("board.json is missing", want[1])
        to_store(self.env, {KEY: self.state})
        self.assertEqual(self.said(args), want)

    def test_a_state_directory_with_its_marker_alone_is_not_empty_at_store(self):
        from test_combined import to_store
        self.begun()
        for name in os.listdir(self.state):
            if name not in (state.MARKER, "board.json", "inhand.json"):
                os.remove(os.path.join(self.state, name))
        to_store(self.env, {KEY: self.state})
        self.assertEqual(os.listdir(self.state), [state.MARKER])
        code, out, _ = self.said(("--state", self.state))
        self.assertNotIn("is empty", out)
        self.assertIn("backup", out)

    def test_a_fault_is_said_with_exit_2_and_prunes_nothing(self):
        from test_combined import fault, to_store
        args = self.begun()
        to_store(self.env, {KEY: self.state})
        scratch = args[3]
        sealed = self.write(os.path.join(scratch, "sealed", "review-1.md"), "x\n")
        fault(self.env)
        code, out, err = self.said(args)
        self.assertEqual((code, out), (2, ""), err)
        self.assertTrue(err.startswith("RECORD-FAULT store-gone"), err)
        self.assertEqual(len(err.splitlines()), 1)
        done = self.tool("continuity.py", "prune", "--scratch", scratch, "--state", self.state,
                         "--graph", fixture("brief.json"), "--sitting", "s203001020304", code=2)
        self.assertTrue(done.stderr.startswith("RECORD-FAULT store-gone"), done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertTrue(os.path.exists(sealed))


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
        from hypo import state
        self.copy = os.path.join(self.dest, state.project_name(self.project))

    def configure(self, **more):
        self.write(self.config, dict({"destination": self.dest, "sources": [self.other]},
                                     **more))

    def test_a_mirror_with_private_modes_and_the_time_written(self):
        self.configure()
        said = self.tool("persist.py", "backup", "--now", T).stdout.splitlines()
        self.assertEqual(said, ["state: 3 copied, 0 unchanged, 0 removed",
                                "other: 1 copied, 0 unchanged, 0 removed"])
        for path in ("state/inhand.json", "state/lines/a.json", "other/notes.txt"):
            full = os.path.join(self.copy, path)
            self.assertEqual(stat.S_IMODE(os.stat(full).st_mode), 0o600, path)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.copy, "state", "lines"))
                                      .st_mode), 0o700)
        for where in (self.copy, self.state):
            with open(os.path.join(where, "LAST-BACKUP")) as fh:
                self.assertEqual(fh.read(), T + "\n")
        # file times are kept
        self.assertEqual(os.stat(os.path.join(self.copy, "state", "inhand.json")).st_mtime_ns,
                         os.stat(os.path.join(self.state, "inhand.json")).st_mtime_ns)
        # a file gone from the source goes from the mirror; one unchanged is kept; one
        # changed in place, of the same size, is copied again
        os.remove(os.path.join(self.state, "lines", "a.json"))
        target = os.path.join(self.state, "inhand.json")
        with open(target, "w") as fh:
            fh.write("[]\n")
        os.utime(target, (1e9, 1e9))
        said = self.tool("persist.py", "backup", "--now", LATER).stdout.splitlines()
        self.assertEqual(said[0], "state: 2 copied, 1 unchanged, 1 removed")
        self.assertFalse(os.path.exists(os.path.join(self.copy, "state", "lines", "a.json")))
        with open(os.path.join(self.copy, "state", "inhand.json")) as fh:
            self.assertEqual(fh.read(), "[]\n")

    def test_symbolic_links_are_neither_followed_nor_copied(self):
        self.configure(sources=[])
        outside = os.path.join(self.tmp, "outside")
        self.write(os.path.join(outside, "secret.txt"), "not a source\n")
        os.symlink(os.path.join(outside, "secret.txt"), os.path.join(self.state, "file-link"))
        os.symlink(outside, os.path.join(self.state, "dir-link"))
        said = self.tool("persist.py", "backup", "--now", T).stdout.splitlines()
        self.assertEqual(said, ["state: 3 copied, 0 unchanged, 0 removed, 2 link(s) or "
                                "special file(s) not copied"])
        for name in ("file-link", "dir-link"):
            self.assertFalse(os.path.lexists(os.path.join(self.copy, "state", name)))

    def test_two_projects_against_one_destination_keep_their_own_copies(self):
        self.configure(sources=[])
        second = os.path.join(self.tmp, "project2")
        os.makedirs(os.path.join(second, ".principal"))
        with open(os.path.join(second, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "y"}, fh)
        state2 = os.path.join(self.tmp, "durable", "state2")
        self.tool("state.py", "set", state2, cwd=second)
        self.write(os.path.join(state2, "inhand.json"), "{\"b\": 1}\n")
        self.tool("persist.py", "backup", "--now", T)
        said = self.tool("persist.py", "backup", "--now", T, cwd=second).stdout
        self.assertEqual(said, "state: 2 copied, 0 unchanged, 0 removed\n")
        self.tool("persist.py", "backup", "--now", T)
        from hypo import state
        copy2 = os.path.join(self.dest, state.project_name(second))
        self.assertNotEqual(copy2, self.copy)
        self.assertTrue(os.path.isfile(os.path.join(self.copy, "state", "lines", "a.json")))
        with open(os.path.join(copy2, "state", "inhand.json")) as fh:
            self.assertEqual(fh.read(), "{\"b\": 1}\n")

    def test_the_open_sitting_s_scratch_is_backed_up_under_its_id_and_restored(self):
        self.configure(sources=[])
        scratch = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "open", "s203001020304", scratch)
        self.write(os.path.join(scratch, "sealed", "review-1.md"), "sealed\n")
        said = self.tool("persist.py", "backup", "--now", T).stdout.splitlines()
        self.assertEqual(said[1], "sittings/s203001020304: 2 copied, 0 unchanged, 0 removed")
        kept = os.path.join(self.copy, "sittings", "s203001020304", "sealed", "review-1.md")
        self.assertTrue(os.path.isfile(kept))
        # the scratch is lost; a scratch made again by anything else is never mirrored
        self.tool("persist.py", "restore", "scratch", code=1)
        shutil.rmtree(scratch)
        self.write(os.path.join(scratch, "stray.md"), "x\n")
        done = self.tool("persist.py", "backup", "--now", LATER, code=1)
        self.assertIn("carries no marker", done.stdout)
        self.assertTrue(os.path.isfile(kept))
        with open(os.path.join(self.state, "LAST-BACKUP")) as fh:
            self.assertEqual(fh.read(), T + "\n")
        shutil.rmtree(scratch)
        self.assertIn("restored %s" % scratch,
                      self.tool("persist.py", "restore", "scratch").stdout)
        with open(os.path.join(scratch, "sealed", "review-1.md")) as fh:
            self.assertEqual(fh.read(), "sealed\n")
        self.tool("state.py", "scratch")

    def test_a_lost_or_empty_state_never_empties_its_copy(self):
        self.configure(sources=[])
        self.tool("persist.py", "backup", "--now", T)
        kept = os.path.join(self.copy, "state", "inhand.json")
        # emptied: skipped, the run fails, no time written
        for name in ("inhand.json", "LAST-BACKUP"):
            os.remove(os.path.join(self.state, name))
        shutil.rmtree(os.path.join(self.state, "lines"))
        done = self.tool("persist.py", "backup", "--now", LATER, code=1)
        self.assertIn("state: skipped: the source %s is empty" % self.state, done.stdout)
        self.assertTrue(os.path.isfile(kept))
        self.assertFalse(os.path.exists(os.path.join(self.state, "LAST-BACKUP")))
        # lost: skipped the same way, and restored only into the missing directory
        shutil.rmtree(self.state)
        done = self.tool("persist.py", "backup", "--now", LATER, code=1)
        self.assertIn("is lost; restore it", done.stdout)
        self.assertFalse(os.path.exists(self.state))
        self.tool("persist.py", "restore", "state")
        self.assertTrue(os.path.isfile(os.path.join(self.state, "inhand.json")))
        self.assertIn("never over one", self.tool("persist.py", "restore", "state",
                                                  code=1).stderr)
        self.tool("state.py", "where")

    def test_a_restore_cut_off_leaves_nothing_and_the_next_one_completes(self):
        self.configure(sources=[])
        self.tool("persist.py", "backup", "--now", T)
        shutil.rmtree(self.state)
        from hypo import persist
        real = persist.mirror
        calls = []

        def broken(src, dst):
            calls.append(dst)
            os.makedirs(dst)
            with open(os.path.join(dst, "inhand.json"), "w") as fh:
                fh.write("{}")
            raise OSError(28, "No space left on device")
        with mock.patch.object(persist, "mirror", broken):
            with self.assertRaises(OSError):
                persist.restore(persist.load(self.config), self.project_name(), "state",
                                self.state, LATER)
        self.assertEqual(calls, [persist.restoring(self.state)])
        self.assertFalse(os.path.lexists(self.state))
        self.assertFalse(os.path.lexists(persist.restoring(self.state)))
        # a temporary a killed restore left: the backup refuses, the next restore removes it
        os.makedirs(persist.restoring(self.state))
        self.write(os.path.join(persist.restoring(self.state), "half"), "x")
        done = self.tool("persist.py", "backup", "--now", LATER, code=1)
        self.assertIn("a restore into %s is under way or was cut off" % self.state, done.stdout)
        self.assertIs(persist.mirror, real)
        said = self.tool("persist.py", "restore", "state", "--now", LATER).stdout
        self.assertEqual(said.splitlines()[0], "restored %s from the copy of %s: 3 file(s), 0 "
                         "link(s) or special file(s) not copied" % (self.state, T))
        self.assertTrue(os.path.isfile(os.path.join(self.state, "UNRECONCILED")))
        self.assertFalse(os.path.lexists(persist.restoring(self.state)))
        self.assertFalse(os.path.exists(os.path.join(self.state, "half")))
        with open(os.path.join(self.state, "RESTORED")) as fh:
            self.assertEqual(fh.read(), "%s %s\n" % (T, LATER))
        with open(os.path.join(self.state, "LAST-BACKUP")) as fh:
            self.assertEqual(fh.read(), T + "\n")
        self.tool("persist.py", "backup", "--now", LATER)

    def project_name(self):
        from hypo import state
        return state.project_name(self.project)

    def test_restore_refuses_where_no_copy_stands_or_the_destination_is_open(self):
        self.configure(sources=[])
        shutil.rmtree(self.state)
        self.assertIn("no copy stands", self.tool("persist.py", "restore", "state",
                                                  code=1).stderr)
        self.assertFalse(os.path.lexists(self.state))
        os.makedirs(self.state)
        state_mod = __import__("hypo.state", fromlist=["state"])
        state_mod.mark(self.state, state_mod.STATE_KIND)
        self.write(os.path.join(self.state, "inhand.json"), "{}\n")
        self.tool("persist.py", "backup", "--now", T)
        shutil.rmtree(self.state)
        os.chmod(self.dest, 0o750)
        self.assertIn("not private", self.tool("persist.py", "restore", "state",
                                               code=1).stderr)
        self.assertFalse(os.path.lexists(self.state))

    def test_a_backup_never_removes_more_than_half_of_a_copy(self):
        self.configure(sources=[])
        for i in range(8):
            self.write(os.path.join(self.state, "rows", "%d.json" % i), "{}\n")
        self.tool("persist.py", "backup", "--now", T)
        for i in range(8):
            os.remove(os.path.join(self.state, "rows", "%d.json" % i))
        done = self.tool("persist.py", "backup", "--now", LATER, code=1)
        self.assertIn("would remove 8 of the 11 files of its copy", done.stdout)
        self.assertTrue(os.path.isfile(os.path.join(self.copy, "state", "rows", "0.json")))
        # three files, or fewer than half, go as a mirror's removals go
        self.write(os.path.join(self.state, "lines", "a.json"), "{}\n")
        for i in range(3):
            self.write(os.path.join(self.state, "rows", "%d.json" % i), "{}\n")
        said = self.tool("persist.py", "backup", "--now", LATER).stdout
        self.assertIn("5 removed", said)

    def test_a_new_home_against_an_old_destination_never_shrinks_the_copy(self):
        self.configure(sources=[])
        scratch = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "open", "s203001020304", scratch)
        self.write(os.path.join(scratch, "sealed", "review-1.md"), "sealed\n")
        for i in range(5):
            self.write(os.path.join(self.state, "rows", "%d.json" % i), "{}\n")
        self.tool("persist.py", "backup", "--now", T)
        with open(os.path.join(self.copy, "record.json")) as fh:
            record = json.load(fh)
        self.assertEqual((record["state"], record["sitting"]["id"], record["at"]),
                         (self.state, "s203001020304", T))
        # the home is lost, with the state, the scratch and both configs
        shutil.rmtree(os.path.join(self.tmp, "home"))
        shutil.rmtree(self.state)
        # a state made again at the same path is told apart by its marker
        self.tool("state.py", "set", self.state)
        self.write(os.path.join(self.state, "inhand.json"), "{\"new\": 1}\n")
        self.configure(sources=[])
        done = self.tool("persist.py", "backup", "--now", LATER, code=1)
        self.assertIn("their markers differ", done.stdout)
        self.assertEqual(len(os.listdir(os.path.join(self.copy, "state", "rows"))), 5)
        # the home is taken back from the copy, and both directories by name
        shutil.rmtree(os.path.join(self.tmp, "home"))
        shutil.rmtree(self.state)
        self.tool("persist.py", "restore", "config", code=1)
        said = self.tool("persist.py", "restore", "config", "--destination", self.dest).stdout
        self.assertEqual(said.splitlines(), [
            "recorded: state %s" % self.state,
            "recorded: sitting s203001020304, scratch %s, restored and to be confirmed "
            "(tools/state.py confirm)" % scratch,
            "recorded: the backup's config at %s" % self.config])
        self.tool("state.py", "where", code=1)
        self.tool("persist.py", "restore", "state")
        self.tool("persist.py", "restore", "scratch")
        self.tool("state.py", "confirm")
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.state)
        with open(os.path.join(scratch, "sealed", "review-1.md")) as fh:
            self.assertEqual(fh.read(), "sealed\n")
        self.tool("persist.py", "backup", "--now", LATER)
        self.assertEqual(len(os.listdir(os.path.join(self.copy, "state", "rows"))), 5)

    def test_a_close_writes_the_copy_s_record_and_a_restore_never_reopens_it(self):
        self.configure(sources=[])
        scratch = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "open", "s203001020304", scratch)
        self.write(os.path.join(scratch, "a.md"), "x\n")
        self.tool("persist.py", "backup", "--now", T)
        said = self.tool("state.py", "close", "--now", LATER).stdout.splitlines()
        self.assertEqual(said[0], "closed: s203001020304")
        with open(os.path.join(self.copy, "record.json")) as fh:
            record = json.load(fh)
        self.assertEqual((record["sitting"], record["closed"], record["state"]),
                         (None, "s203001020304", self.state))
        # a new home: the closed sitting stays closed
        shutil.rmtree(os.path.join(self.tmp, "home"))
        said = self.tool("persist.py", "restore", "config", "--destination", self.dest).stdout
        self.assertNotIn("sitting", said)
        self.tool("state.py", "scratch", code=1)

    def test_a_sitting_a_restore_records_open_waits_to_be_confirmed(self):
        self.configure(sources=[])
        scratch = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "open", "s203001020304", scratch)
        self.write(os.path.join(scratch, "a.md"), "x\n")
        self.tool("persist.py", "backup", "--now", T)
        shutil.rmtree(os.path.join(self.tmp, "home"))
        said = self.tool("persist.py", "restore", "config", "--destination", self.dest).stdout
        self.assertIn("restored and to be confirmed", said)
        self.tool("persist.py", "restore", "scratch")
        done = self.tool("state.py", "scratch", "--now", LATER, code=1)
        self.assertIn("is not confirmed (opened 2030-01-02T03:04Z, 24.0 hours ago)",
                      done.stderr)
        self.tool("state.py", "open", "s203001020304", scratch, code=1)
        self.assertEqual(self.tool("state.py", "confirm", "--now", LATER).stdout,
                         "confirmed: s203001020304, opened 2030-01-02T03:04Z, 24.0 hours ago\n")
        self.tool("state.py", "confirm", code=1)
        self.assertEqual(self.tool("state.py", "scratch").stdout.splitlines()[0],
                         "s203001020304")

    def test_restore_config_refuses_a_record_not_of_this_project_or_unfit(self):
        from hypo import state
        self.configure(sources=[])
        self.tool("persist.py", "backup", "--now", T)
        path = os.path.join(self.copy, "record.json")
        with open(path) as fh:
            good = json.load(fh)
        for bad in (dict(good, key="notebook:other#"),
                    dict(good, state=os.path.join(self.project, "inside")),
                    dict(good, sitting={"id": "s203001020304",
                                        "scratch": os.path.join(self.tmp, "elsewhere")})):
            self.write(path, bad)
            self.tool("persist.py", "restore", "config", "--destination", self.dest, code=1)
        self.write(path, good)
        other = os.path.join(self.tmp, "durable", "other-state")
        with self.assertRaises(state.Refused):
            state.adopt_record(self.project, dict(good, state=other), self.env)
        self.tool("persist.py", "restore", "config", "--destination", "relative", code=1)
        os.chmod(self.dest, 0o750)
        self.assertIn("not private", self.tool("persist.py", "restore", "config",
                                               "--destination", self.dest, code=1).stderr)

    def test_a_restored_list_is_reconciled_with_the_record_and_never_exported_first(self):
        self.configure(sources=[])
        add = lambda words: self.tool("inhand.py", "add", self.state, words, "--at", OLD,
                                      "--session", "a").stdout.strip()
        self.write(os.path.join(self.state, "inhand.json"),
                   json.dumps({"in_hand": [], "schedule": [], "next": 1, "rev": 0,
                               "jobs": {}}))
        self.assertEqual((add("one"), add("two")), ("w1", "w2"))
        self.tool("persist.py", "backup", "--now", T)
        # after the copy: w1 finished, w3 and w4 added, the record sent
        self.tool("inhand.py", "done", self.state, "w1", "--session", "a")
        add("three")
        add("four")
        out = os.path.join(self.tmp, "out")
        self.tool("inhand.py", "export", self.state, "--at", "2030-01-02T04:00:00Z",
                  "--out", out, "--session", "a")
        record = os.path.join(out, "session.json")
        shutil.rmtree(self.state)
        said = self.tool("persist.py", "restore", "state", "--now", LATER).stdout
        self.assertIn("not yet reconciled", said)
        # an ordinary write after the restore keeps the mark
        self.assertEqual(add("five"), "w3")
        found = [l for l in self.tool("continuity.py", "check", "--now", LATER, "--state",
                                      self.state, "--session-record", record, "--session",
                                      "a", code=1).stdout.splitlines()
                 if l.startswith("FAULT: work in hand")]
        self.assertEqual(found, ["FAULT: work in hand: restored from a copy of %s, not yet "
                                 "reconciled with the session record; reconcile it (inhand.py "
                                 "reconcile), then export it" % T])
        self.assertIn("not yet reconciled",
                      self.tool("inhand.py", "export", self.state, code=1).stderr)
        self.assertIn("reconcile it", self.tool("inhand.py", "seed", self.state, record,
                                                code=1).stderr)
        said = self.tool("inhand.py", "reconcile", self.state, record, "--at", LATER,
                         "--session", "a").stdout
        self.assertTrue(said.startswith("reconciled: "), said)
        with open(os.path.join(self.state, "inhand.json")) as fh:
            kept = json.load(fh)
        self.assertEqual(sorted((e["id"], e["text"]) for e in kept["in_hand"]),
                         [("w2", "two"), ("w3", "three"), ("w4", "four"), ("w5", "five")])
        self.assertFalse(os.path.exists(os.path.join(self.state, "UNRECONCILED")))
        self.tool("inhand.py", "export", self.state)
        self.tool("inhand.py", "reconcile", self.state, record, code=1)

    def test_a_backup_never_removes_another_sitting_s_copy(self):
        self.configure(sources=[])
        old = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "open", "s203001020304", old)
        self.write(os.path.join(old, "a.md"), "x\n")
        self.tool("persist.py", "backup", "--now", T)
        self.tool("state.py", "close")
        new = os.path.join(self.tmp, "home", ".claude", "jobs", "j2", "tmp", "s")
        self.tool("state.py", "open", "s203001030304", new)
        self.write(os.path.join(new, "b.md"), "x\n")
        self.tool("persist.py", "backup", "--now", LATER)
        self.assertEqual(sorted(os.listdir(os.path.join(self.copy, "sittings"))),
                         ["s203001020304", "s203001020304.at", "s203001030304",
                          "s203001030304.at"])

    def test_a_destination_open_to_others_is_refused(self):
        self.configure()
        os.makedirs(self.dest)
        os.chmod(self.dest, 0o750)
        said = self.tool("persist.py", "backup", "--now", T, code=1).stderr
        self.assertIn("is not private to this account", said)
        self.assertFalse(os.path.exists(os.path.join(self.state, "LAST-BACKUP")))
        os.chmod(self.dest, 0o700)
        self.tool("persist.py", "backup", "--now", T)

    def test_a_destination_of_another_owner_or_an_access_list_is_refused(self):
        from hypo import persist
        os.makedirs(self.dest, mode=0o700)
        self.assertEqual(persist.private_check(self.dest), [])
        with mock.patch.object(persist.os, "getuid", return_value=os.getuid() + 1):
            self.assertEqual(persist.private_check(self.dest),
                             ["it is not owned by this account"])

        def entry(tag, perm):
            return tag.to_bytes(2, "little") + perm.to_bytes(2, "little") + \
                (0).to_bytes(4, "little")
        head = (2).to_bytes(4, "little")
        owner_only = head + entry(1, 7) + entry(4, 0) + entry(0x20, 0)
        for granted, who in ((entry(2, 5), "a named user"), (entry(8, 5), "a named group")):
            shared = head + entry(1, 7) + granted + entry(4, 0) + entry(0x10, 5) \
                + entry(0x20, 0)
            self.assertEqual(persist.acl_grants(shared), [who])
        self.assertEqual(persist.acl_grants(owner_only), [])
        self.assertEqual(persist.acl_grants(head + entry(1, 7) + entry(4, 5) + entry(0x20, 1)),
                         ["the group", "others"])
        for attr in ("system.posix_acl_access", "system.posix_acl_default"):
            def getxattr(path, name, _attr=attr):
                if name == _attr:
                    return head + entry(1, 7) + entry(2, 5) + entry(0x20, 0)
                raise OSError(61, "no attribute")
            with mock.patch.object(persist.os, "getxattr", getxattr, create=True):
                self.assertEqual(persist.private_check(self.dest),
                                 ["its access list (%s) grants a named user access" % attr])
        self.configure()
        with mock.patch.object(persist.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaises(persist.Refused):
                persist.backup(persist.load(self.config), self.state, T, "p")
        self.assertFalse(os.path.exists(os.path.join(self.state, "LAST-BACKUP")))

    def test_a_required_mount_that_is_absent_or_not_above_refuses_and_writes_nothing(self):
        self.configure(require_mount=os.path.join(self.tmp, "backup"))
        said = self.tool("persist.py", "backup", "--now", T, code=1).stderr
        self.assertIn("is not mounted", said)
        self.assertFalse(os.path.exists(self.dest))
        self.assertFalse(os.path.exists(os.path.join(self.state, "LAST-BACKUP")))
        elsewhere = next((m for m in ("/proc", "/sys", "/dev") if os.path.ismount(m)), None)
        if elsewhere:
            self.configure(require_mount=elsewhere)
            self.assertIn("is not under the required mount",
                          self.tool("persist.py", "backup", "--now", T, code=1).stderr)
            self.assertFalse(os.path.exists(self.dest))
        self.configure(require_mount="/")
        self.tool("persist.py", "backup", "--now", T)

    def test_refusals(self):
        self.tool("persist.py", "backup", code=1)
        self.configure(sources=[os.path.join(self.tmp, "missing")])
        done = self.tool("persist.py", "backup", code=1)
        self.assertIn("missing: skipped", done.stdout)
        self.configure(sources=[self.tmp])
        self.assertIn("overlap", self.tool("persist.py", "backup", code=1).stderr)
        for name in ("state", "sittings", "LAST-BACKUP"):
            self.configure(sources=[{"path": self.other, "name": name}])
            self.assertIn("cannot stand", self.tool("persist.py", "backup", code=1).stderr)
        self.configure(sources=[self.other, {"path": self.other, "name": "other"}])
        self.assertIn("two sources", self.tool("persist.py", "backup", code=1).stderr)
        checkout = os.path.join(self.tmp, "checkout")
        os.makedirs(os.path.join(checkout, ".git"))
        self.write(self.config, {"destination": os.path.join(checkout, "b"), "sources": []})
        self.assertIn("checkout", self.tool("persist.py", "backup", code=1).stderr)
        self.write(self.config, {"destination": "relative", "sources": []})
        self.tool("persist.py", "backup", code=1)
        self.configure()
        os.remove(os.path.join(self.env["HOME"], ".claude", "principal", "state.json"))
        self.assertIn("no state directory is recorded",
                      self.tool("persist.py", "backup", code=1).stderr)


class ManifestTest(unittest.TestCase):
    FILES = {
        ".principal/bootstrap.json", "README.md", "agents/interviewer.md",
        ".claude/agents/interviewer.md", "hooks/brief-session.py", "hooks/hooks.json",
        "hooks/inhand-precompact.py", "skills/sit/SKILL.md", "skills/office-hours/SKILL.md",
        "skills/office-hours/parts/ai-line.md",
        "skills/office-hours/parts/arrangement.md", "skills/office-hours/parts/attenuation.md",
        "skills/office-hours/parts/batch-point.md", "skills/office-hours/parts/bells.md",
        "skills/office-hours/parts/board.md", "skills/office-hours/parts/brief.md",
        "skills/office-hours/parts/departures.md", "skills/office-hours/parts/ground-rules.md",
        "skills/office-hours/parts/open-lines.md", "skills/office-hours/parts/opening.md",
        "skills/office-hours/parts/page.md", "skills/office-hours/parts/predictions.md",
        "skills/office-hours/parts/round.md", "tools/card.py", "tools/continuity.py",
        "tools/inhand.py", "tools/persist.py", "tools/state.py", "tools/hypo/atomic.py",
        "tools/hypo/board.py", "tools/hypo/card.py", "tools/hypo/continuity.py",
        "tools/hypo/inhand.py", "tools/hypo/lines.py", "tools/hypo/persist.py",
        "tools/hypo/state.py", "tools/test_agents.py", "tools/test_brief.py",
        "tools/test_cli.py", "tools/test_continuity.py", "tools/test_office_hours_skill.py"}

    def test_the_manifest_lists_the_files(self):
        with open(os.path.join(ROOT, ".principal", "bootstrap.json"), encoding="utf-8") as fh:
            apps = json.load(fh)["applications"]
        entry = [a for a in apps
                 if a["application"] == "the continuity of a sitting across sessions"]
        self.assertEqual(len(entry), 1)
        self.assertEqual(set(entry[0]["files"]), self.FILES)
        self.assertEqual(len(entry[0]["files"]), len(self.FILES))
        for f in entry[0]["files"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, f)), f)


if __name__ == "__main__":
    unittest.main()
