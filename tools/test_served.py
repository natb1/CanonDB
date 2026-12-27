"""State served from a location that is itself backed up: `state.py serve`,
`unserve` and `move`, `set --default` and `open` under a served root, the
refusal of every tool while its required mount is absent, `persist.py
backup` copying nothing of `$STATE` and `$SCRATCH`, `continuity.py check`'s
faults of a served root, and the gates recognising its `sittings/`. Each
tool run as a process, as the skill runs it; and, where no served root is
set, what each did before."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import store_testkit as kit
from hypo import record, state
from store import board_rows, core
from test_notebook_gate import OTHER, SITE, call, load_gate, project

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
HOOKS = os.path.join(ROOT, "hooks")
TOOLS = HERE
T = "2030-01-02T03:04:05Z"
LATER = "2030-01-03T03:04:05Z"
SID = "s203001020304"
KEY = "notebook:x#"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": "x", "conventions": "wording"}, fh)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT",
                                 "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID")}
        self.env["HOME"] = os.path.join(self.tmp, "home")
        self.served = os.path.join(self.tmp, "backed", "served")
        self.config = os.path.join(self.tmp, "home", ".claude", "principal", "state.json")

    def tool(self, name, *args, code=0, cwd=None):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, name)] + list(args),
                              cwd=cwd or self.project, capture_output=True, text=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        return done

    def write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            if isinstance(data, str):
                fh.write(data)
            else:
                json.dump(data, fh)
        return path

    def recorded(self):
        with open(self.config, encoding="utf-8") as fh:
            return json.load(fh)

    def serve(self, *more, code=0):
        return self.tool("state.py", "serve", self.served, *more, code=code)

    def absent(self):
        """A served root whose required mount is not mounted: the config as
        `serve` would have written it while it was."""
        mount = os.path.join(self.tmp, "mnt")
        root = os.path.join(mount, "served")
        data = self.recorded() if os.path.exists(self.config) else {"projects": {},
                                                                     "sittings": {}}
        data.update({"served_root": root, "require_mount": mount})
        self.write(self.config, data)
        os.chmod(self.config, 0o600)
        return mount, root


class ServeTest(Base):
    def test_serve_records_a_private_root_and_unserve_clears_it(self):
        got = self.serve().stdout
        self.assertEqual(got.strip(), "served: %s" % self.served)
        self.assertEqual(os.stat(self.served).st_mode & 0o777, 0o700)
        self.assertEqual(self.recorded()["served_root"], self.served)
        self.assertNotIn("require_mount", self.recorded())
        self.tool("state.py", "serve", self.served, "--require-mount", "/")
        self.assertEqual(self.recorded()["require_mount"], "/")
        self.assertIn("unserved: %s" % self.served, self.tool("state.py", "unserve").stdout)
        self.assertNotIn("served_root", self.recorded())
        self.assertNotIn("require_mount", self.recorded())
        self.assertIn("no served root is set", self.tool("state.py", "unserve", code=1).stderr)

    def test_serve_refuses_what_is_not_private_or_stands_where_the_gates_refuse(self):
        os.makedirs(self.served, mode=0o755)
        os.chmod(self.served, 0o755)
        self.assertIn("is not private to this account", self.serve(code=1).stderr)
        self.assertFalse(os.path.exists(self.config))
        home = os.path.join(self.tmp, "home")
        for bad in (os.path.join(home, ".claude", "served"), os.path.join(self.project, "s"),
                    os.path.join(self.tmp, "a", ".principal", "s"), "relative/path",
                    os.path.join(self.tmp, "x y"), self.tmp):
            with self.subTest(bad=bad):
                self.assertIn("REFUSED:", self.tool("state.py", "serve", bad, code=1).stderr)
        mount = os.path.join(self.tmp, "mnt")
        os.makedirs(mount)
        said = self.tool("state.py", "serve", os.path.join(mount, "s"), "--require-mount",
                         mount, code=1).stderr
        self.assertIn("is not mounted", said)
        self.assertFalse(os.path.exists(os.path.join(mount, "s")))

    def test_unserve_is_refused_while_a_sitting_s_scratch_is_under_it(self):
        self.serve()
        self.tool("state.py", "open", SID)
        self.assertIn("close it first", self.tool("state.py", "unserve", code=1).stderr)
        self.tool("state.py", "close")
        self.tool("state.py", "unserve")


class ServedStateTest(Base):
    def test_set_default_puts_state_under_the_served_root(self):
        self.serve()
        got = self.tool("state.py", "set", "--default").stdout.strip()
        self.assertEqual(got, os.path.join(self.served, "state", state.project_name(
            self.project)))
        self.assertTrue(state.marked(got, state.STATE_KIND))
        for d in (got, os.path.dirname(got)):
            self.assertEqual(os.stat(d).st_mode & 0o777, 0o700, d)
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), got)

    def test_with_no_served_root_set_default_and_open_are_as_they_were(self):
        got = self.tool("state.py", "set", "--default").stdout.strip()
        self.assertEqual(got, os.path.join(self.tmp, "home", ".claude", "principal", "state",
                                           state.project_name(self.project)))
        self.assertIn("name the sitting's scratch",
                      self.tool("state.py", "open", SID, code=1).stderr)
        jobs = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.assertEqual(self.tool("state.py", "open", SID, jobs).stdout.split(),
                         [SID, jobs])
        self.assertNotIn("served_root", self.recorded())
        self.assertIn("nor below a served root's sittings/",
                      self.tool("state.py", "open", SID, os.path.join(self.tmp, "else"),
                                code=1).stderr)

    def test_open_makes_the_scratch_under_the_served_root(self):
        self.serve()
        want = os.path.join(self.served, "sittings", SID)
        self.assertEqual(self.tool("state.py", "open", SID).stdout.split(), [SID, want])
        self.assertTrue(state.marked(want, state.SITTING_KIND))
        self.assertEqual(os.stat(os.path.dirname(want)).st_mode & 0o777, 0o700)
        # a resume, with or without the path; another path for it is refused
        self.assertEqual(self.tool("state.py", "open", SID).stdout.split(), [SID, want])
        self.assertEqual(self.tool("state.py", "open", SID, want).stdout.split(), [SID, want])
        self.assertEqual(self.tool("state.py", "scratch", "--now", LATER).stdout.split()[:2],
                         [SID, want])
        self.tool("state.py", "close")
        jobs = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.assertIn("a new sitting's scratch is %s" % os.path.join(
            self.served, "sittings", "s203001020305"),
            self.tool("state.py", "open", "s203001020305", jobs, code=1).stderr)
        self.assertFalse(os.path.exists(jobs))

    def test_adopt_carries_a_scratch_into_the_served_root(self):
        self.serve()
        old = os.path.join(self.tmp, "old")
        self.write(os.path.join(old, "questions", "1.md"), "a question")
        want = os.path.join(self.served, "sittings", SID)
        self.tool("state.py", "open", SID, "--adopt", old)
        with open(os.path.join(want, "questions", "1.md")) as fh:
            self.assertEqual(fh.read(), "a question")
        self.assertTrue(state.marked(want, state.SITTING_KIND))
        self.assertEqual(state.sitting(self.project, self.env)["scratch"], want)


class AbsentMountTest(Base):
    def test_every_state_mode_refuses_and_makes_nothing(self):
        mount, root = self.absent()
        for args in (("where",), ("set", "--default"), ("open", SID), ("scratch",),
                     ("close",), ("confirm",), ("move",)):
            with self.subTest(args=args):
                said = self.tool("state.py", *args, code=1).stderr
                self.assertIn("REFUSED:", said)
                self.assertIn("is not mounted", said)
        self.assertFalse(os.path.exists(mount))
        self.tool("state.py", "unserve")

    def test_a_tool_given_a_path_under_the_served_root_refuses(self):
        mount, root = self.absent()
        under = os.path.join(root, "state", "p")
        said = self.tool("inhand.py", "add", under, "a fetch", "--session", "s1",
                         code=1).stderr
        self.assertIn("is not mounted", said)
        said = self.tool("board.py", "done", "s1-b1-r1-seal", "--by", "s2",
                         "--result=" + os.path.join(root, "sittings", SID, "r.json"),
                         code=1).stderr
        self.assertIn("REFUSED:", said)
        self.assertIn("REFUSED:", self.tool("lines.py", "--help", code=1,
                                            cwd=self._made(root)).stderr)
        self.assertFalse(os.path.exists(os.path.join(root, "state")))
        # a path elsewhere is the tool's as before
        elsewhere = os.path.join(self.tmp, "elsewhere")
        self.tool("inhand.py", "add", elsewhere, "a fetch", "--session", "s1")

    def _made(self, root):
        """The served root stands on the disk beneath the absent mount, as it
        would after something wrote there: a shell standing in it."""
        os.makedirs(root)
        return root

    def test_the_hook_that_prints_the_work_in_hand_reads_nothing(self):
        self.absent()
        call = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "s",
                "cwd": self.project}
        done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, "brief-session.py"),
                               "inhand"], input=json.dumps(call).encode(),
                              capture_output=True, env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("The work in hand is not read: the served root", done.stdout.decode())

    def test_every_other_tool_refuses_in_a_shell_standing_under_it(self):
        mount, root = self.absent()
        os.makedirs(root)
        scripts = sorted(n for n in os.listdir(HERE) if n.endswith(".py")
                         and not n.startswith("test_") and n not in
                         ("support.py", "store_testkit.py", "office_testkit.py", "state.py",
                          "persist.py", "continuity.py"))
        self.assertTrue(scripts)
        for script in scripts:
            with self.subTest(script=script):
                self.assertIn("is not mounted",
                              self.tool(script, "--help", code=1, cwd=root).stderr)

    def test_persist_refuses(self):
        self.absent()
        self.assertIn("is not mounted", self.tool("persist.py", "backup", code=1).stderr)
        self.assertIn("is not mounted",
                      self.tool("persist.py", "restore", "state", code=1).stderr)


class PersistServedTest(Base):
    def setUp(self):
        super().setUp()
        self.dest = os.path.join(self.tmp, "dest")
        self.persist = os.path.join(self.tmp, "home", ".claude", "principal", "persist.json")

    def test_with_no_backup_config_it_is_a_clean_no_op(self):
        self.serve()
        home = self.tool("state.py", "set", "--default").stdout.strip()
        self.tool("state.py", "open", SID)
        done = self.tool("persist.py", "backup", "--now", T)
        self.assertIn("served from %s" % self.served, done.stdout)
        self.assertFalse(os.path.exists(os.path.join(home, "LAST-BACKUP")))

    def test_other_sources_are_still_mirrored_and_state_is_not_copied(self):
        self.serve()
        home = self.tool("state.py", "set", "--default").stdout.strip()
        self.write(os.path.join(home, "inhand.json"), {"in_hand": []})
        self.tool("state.py", "open", SID)
        notes = os.path.join(self.tmp, "notes")
        self.write(os.path.join(notes, "a.md"), "a")
        self.write(self.persist, {"destination": self.dest, "sources": [notes]})
        done = self.tool("persist.py", "backup", "--now", T)
        self.assertIn("state: not copied: served from %s" % self.served, done.stdout)
        self.assertIn("sittings/%s: not copied" % SID, done.stdout)
        copy = os.path.join(self.dest, state.project_name(self.project))
        self.assertTrue(os.path.isfile(os.path.join(copy, "notes", "a.md")))
        self.assertFalse(os.path.exists(os.path.join(copy, "state")))
        self.assertFalse(os.path.exists(os.path.join(copy, "sittings")))
        self.assertTrue(os.path.isfile(os.path.join(copy, "LAST-BACKUP")))
        self.assertFalse(os.path.exists(os.path.join(home, "LAST-BACKUP")))

    def test_with_no_served_root_the_backup_copies_state_as_before(self):
        home = os.path.join(self.tmp, "durable", "state")
        self.tool("state.py", "set", home)
        self.write(os.path.join(home, "inhand.json"), {"in_hand": []})
        self.write(self.persist, {"destination": self.dest})
        self.tool("persist.py", "backup", "--now", T)
        copy = os.path.join(self.dest, state.project_name(self.project))
        self.assertTrue(os.path.isfile(os.path.join(copy, "state", "inhand.json")))
        with open(os.path.join(home, "LAST-BACKUP")) as fh:
            self.assertEqual(fh.read().strip(), T)
        os.remove(self.persist)
        self.assertIn("no backup is configured",
                      self.tool("persist.py", "backup", code=1).stderr)

    def test_restore_keeps_working_with_a_destination(self):
        home = os.path.join(self.tmp, "durable", "state")
        self.tool("state.py", "set", home)
        self.write(os.path.join(home, "inhand.json"), {"in_hand": []})
        self.write(self.persist, {"destination": self.dest})
        self.tool("persist.py", "backup", "--now", T)
        self.serve()
        shutil.rmtree(home)
        self.assertIn("restored %s" % home,
                      self.tool("persist.py", "restore", "state", "--now", LATER).stdout)
        self.assertTrue(os.path.isfile(os.path.join(home, "inhand.json")))


class ContinuityServedTest(Base):
    def run_check(self, *args):
        return subprocess.run([sys.executable, "-B", os.path.join(HERE, "continuity.py"),
                               "check", "--now", LATER] + list(args), cwd=self.project,
                              capture_output=True, text=True, env=self.env, timeout=120)

    def kept(self, home):
        self.write(os.path.join(home, "inhand.json"),
                   {"in_hand": [], "schedule": [], "next": 1, "rev": 1, "jobs": {},
                    "changed": T})

    def test_a_missing_last_backup_is_no_fault_and_the_state_is_served(self):
        self.serve()
        home = self.tool("state.py", "set", "--default").stdout.strip()
        self.kept(home)
        done = self.run_check("--state", home)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("NOTE: state is served from %s" % self.served, done.stdout)
        self.assertIn("ok: served root, work in hand", done.stdout)

    def test_with_no_served_root_a_missing_last_backup_is_a_fault(self):
        home = os.path.join(self.tmp, "durable", "state")
        self.tool("state.py", "set", home)
        self.kept(home)
        done = self.run_check("--state", home)
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAULT: backup: no LAST-BACKUP in $STATE", done.stdout)
        self.assertNotIn("served", done.stdout)

    def test_state_or_scratch_not_under_the_served_root_is_a_fault(self):
        home = os.path.join(self.tmp, "durable", "state")
        self.tool("state.py", "set", home)
        self.kept(home)
        jobs = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "open", SID, jobs)
        self.serve()
        done = self.run_check("--state", home)
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAULT: served root: $STATE %s is not under the served root" % home,
                      done.stdout)
        self.assertIn("FAULT: served root: $SCRATCH %s is not under the served root" % jobs,
                      done.stdout)

    def test_a_served_root_no_longer_private_is_a_fault(self):
        self.serve()
        home = self.tool("state.py", "set", "--default").stdout.strip()
        self.kept(home)
        os.chmod(self.served, 0o750)
        done = self.run_check("--state", home)
        self.assertEqual(done.returncode, 1)
        self.assertIn("is no longer private to this account", done.stdout)

    def test_an_absent_mount_is_a_fault_and_nothing_under_it_is_read(self):
        mount, root = self.absent()
        home = os.path.join(root, "state", "p")
        done = self.run_check("--state", home, "--lines",
                              os.path.join(root, "sittings", SID, "speaker", "lines"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAULT: served root: the served root %s requires the mount %s, which is "
                      "not mounted" % (root, mount), done.stdout)
        self.assertIn("UNCHECKED: work in hand: %s stands under the served root" % home,
                      done.stdout)
        self.assertIn("UNCHECKED: open lines:", done.stdout)
        self.assertFalse(os.path.exists(mount))


class MoveTest(Base):
    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.tmp, "durable", "state")
        self.jobs = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "set", self.home)
        self.write(os.path.join(self.home, "inhand.json"), {"in_hand": [1]})
        self.tool("state.py", "open", SID, self.jobs)
        self.write(os.path.join(self.jobs, "questions", "1.md"), "q")
        os.symlink("questions/1.md", os.path.join(self.jobs, "link"))

    def test_it_moves_state_and_scratch_and_records_them(self):
        ids = (state.identity(self.home), state.identity(self.jobs))
        self.assertIn("no served root is set", self.tool("state.py", "move", code=1).stderr)
        self.serve()
        done = self.tool("state.py", "move").stdout
        home = os.path.join(self.served, "state", state.project_name(self.project))
        scratch = os.path.join(self.served, "sittings", SID)
        self.assertIn("state: moved %s to %s" % (self.home, home), done)
        self.assertIn("scratch: moved %s to %s" % (self.jobs, scratch), done)
        self.assertFalse(os.path.exists(self.home))
        self.assertFalse(os.path.exists(self.jobs))
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), home)
        self.assertEqual(state.sitting(self.project, self.env)["scratch"], scratch)
        self.assertEqual((state.identity(home), state.identity(scratch)), ids)
        with open(os.path.join(scratch, "questions", "1.md")) as fh:
            self.assertEqual(fh.read(), "q")
        self.assertEqual(os.readlink(os.path.join(scratch, "link")), "questions/1.md")
        self.assertEqual(os.listdir(os.path.dirname(scratch)), [SID])
        self.assertIn("nothing to move", self.tool("state.py", "move").stdout)

    def test_it_refuses_where_a_place_stands_and_changes_nothing(self):
        self.serve()
        before = self.recorded()
        scratch = os.path.join(self.served, "sittings", SID)
        os.makedirs(scratch)
        self.assertIn("a move never writes over what stands",
                      self.tool("state.py", "move", code=1).stderr)
        self.assertEqual(self.recorded(), before)
        self.assertTrue(os.path.isdir(self.home))
        self.assertTrue(os.path.isdir(self.jobs))
        self.assertFalse(os.path.exists(os.path.join(self.served, "state",
                                                     state.project_name(self.project))))
        self.assertEqual(os.listdir(os.path.join(self.served, "sittings")), [SID])


    def test_it_refuses_while_the_board_holds_a_job_not_finished(self):
        self.serve()
        before = self.recorded()
        self.tool("board.py", "init", "--notebook", "doc:abc")
        jobs = self.write(os.path.join(self.tmp, "jobs.json"), [
            {"id": "s1-b1-1-fetch", "sitting": "s1", "batch": "b1", "row": "1",
             "kind": "fetch", "tier": "small"}])
        self.tool("board.py", "add", "--jobs", jobs)
        said = self.tool("state.py", "move", code=1).stderr
        self.assertIn("queued, claimed or waiting: s1-b1-1-fetch", said)
        self.assertEqual(self.recorded(), before)
        self.assertTrue(os.path.isdir(self.home))
        self.tool("board.py", "fail", "s1-b1-1-fetch", "--by", "s1", "--reason", "superseded")
        self.assertIn("state: moved", self.tool("state.py", "move").stdout)
        self.assertEqual(self.tool("board.py", "status").returncode, 0)


class MoveStateOnlyTest(MoveTest):
    def test_moving_state_alone_is_barred_by_a_lease_or_a_claim_not_a_queued_job(self):
        self.tool("state.py", "close")
        self.serve()
        self.tool("board.py", "init", "--notebook", "doc:abc")
        jobs = self.write(os.path.join(self.tmp, "jobs.json"), [
            {"id": "s1-b1-%d-fetch" % n, "sitting": "s1", "batch": "b1", "row": str(n),
             "kind": "fetch", "tier": "small"} for n in (1, 2)])
        self.tool("board.py", "add", "--jobs", jobs)
        self.tool("board.py", "claim", "s1-b1-1-fetch", "--by", "s1")
        said = self.tool("state.py", "move", code=1).stderr
        self.assertIn("claimed: s1-b1-1-fetch", said)
        self.assertIn("while $STATE is copied", said)
        self.assertNotIn("$SCRATCH a move leaves", said)
        self.tool("board.py", "fail", "s1-b1-1-fetch", "--by", "s1", "--reason", "error")
        token = self.tool("board.py", "lease", "take", "--by", "s1", "--for",
                          "coordinator").stdout.split()[-1]
        self.assertIn("lease stands", self.tool("state.py", "move", code=1).stderr)
        self.tool("board.py", "lease", "drop", "--by", "coordinator", "--lease", token)
        # a job queued stays queued, and $STATE moves with it
        self.assertIn("state: moved", self.tool("state.py", "move").stdout)
        self.assertIn("queued 1", self.tool("board.py", "status").stdout)


class NetworkTest(Base):
    def test_serve_refuses_a_network_filesystem(self):
        with mock.patch.object(state, "_mount_rows", lambda: [("/", "ext4"),
                                                               (self.tmp, "nfs4")]):
            with self.assertRaisesRegex(state.Refused, "network filesystem \\(nfs4\\)"):
                state.serve(self.served, None, self.env, self.project)
        self.assertFalse(os.path.exists(self.served))
        with mock.patch.object(state, "_mount_rows", lambda: [("/", "ext4")]):
            self.assertIsNone(state.on_network(self.tmp))
        with mock.patch.object(state, "_mount_rows", lambda: [("/", "ext4"),
                                                               (self.tmp, "smbfs")]):
            self.assertEqual(state.on_network(os.path.join(self.tmp, "x")), "smbfs")


def _private_config(home, data):
    path = os.path.join(home, ".claude", "principal", "state.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.chmod(path, 0o600)
    return path


class GateServedTest(unittest.TestCase):
    """Each gate that recognises a scratch root recognises a served root's
    `sittings/` where the state config records one it can read safely, and
    nothing else new."""

    def setUp(self):
        self.project = tempfile.mkdtemp()
        self.home = tempfile.mkdtemp()
        self.place = os.path.realpath(tempfile.mkdtemp())
        for d in (self.project, self.home, self.place):
            self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.root = os.path.join(self.place, "served")
        os.makedirs(self.root, mode=0o700)
        os.chmod(self.root, 0o700)
        self.scratch = os.path.join(self.root, "sittings", SID)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT",
                                 "CLAUDE_CONFIG_DIR")}
        self.env["HOME"] = self.home

    def configure(self, **more):
        data = {"projects": {}, "sittings": {}, "served_root": self.root}
        data.update(more)
        return _private_config(self.home, data)

    def hook(self, gate, agent, tool_input, tool):
        c = {"cwd": self.project, "tool_name": tool, "tool_input": tool_input,
             "agent_type": agent}
        done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, gate)],
                              input=json.dumps(c).encode(), capture_output=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        got = json.loads(done.stdout)
        return got.get("hookSpecificOutput", {}).get("permissionDecision", "none")

    def write_gate(self, path, agent="principal:coordinator"):
        return self.hook("kind-write-gate.py", agent, {"file_path": path}, "Write")

    def read_gate(self, path):
        return self.hook("reader-gate.py", "principal:clean-reader", {"file_path": path},
                         "Read")

    def bash_gate(self, command):
        return self.hook("kind-bash-gate.py", "principal:coordinator", {"command": command},
                         "Bash")

    def board(self, base):
        m = base + "/coordinator"
        return ("%s/board.py done s1-b1-r1-seal --by coordinator --result %s/results/x.json "
                "--lease 0123456789abcdef" % (TOOLS, m))

    def test_unset_none_of_it_is_recognised(self):
        self.assertEqual(self.write_gate(self.scratch + "/coordinator/x"), "deny")
        self.assertEqual(self.read_gate(self.scratch + "/questions/1.md"), "none")
        self.assertEqual(self.bash_gate(self.board(self.scratch)), "deny")

    def test_set_the_sittings_are_recognised_by_every_gate(self):
        self.configure()
        self.assertEqual(self.write_gate(self.scratch + "/coordinator/x"), "none")
        self.assertEqual(self.read_gate(self.scratch + "/questions/1.md"), "allow")
        self.assertEqual(self.bash_gate(self.board(self.scratch)), "none")
        # the line's question, for the question reader
        self.assertEqual(self.hook("reader-gate.py", "principal:question-reader",
                                   {"file_path": self.scratch + "/lines/l1/1/question.md"},
                                   "Read"), "none")
        # and nothing else new: the served root outside sittings/, and a
        # sitting's name between the root and the kind's directory
        for path in (self.root + "/coordinator/x", self.root + "/state/coordinator/x",
                     self.scratch + "/questions/coordinator/x"):
            with self.subTest(path=path):
                self.assertEqual(self.write_gate(path), "deny")
        self.assertEqual(self.read_gate(self.root + "/questions/1.md"), "none")
        self.assertEqual(self.read_gate(self.scratch + "/answers/1.md"), "deny")

    def test_the_notebook_gate_holds_a_kind_s_local_files_there(self):
        self.configure()
        gate = load_gate()
        tmp = project({"artifact": SITE + "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
                       "project": "x"})
        self.addCleanup(tmp.cleanup)
        mine = self.scratch + "/speaker/page"

        def decide(env):
            got = gate.decide(call(tmp.name, "principal:interviewer", "ArtifactData",
                                   tool_input={"url": SITE + OTHER, "action": "get",
                                               "collection": "ordo", "doc_id": "current",
                                               "out_dir": mine}),
                              env=env, plugin="principal")
            return got.get("hookSpecificOutput", {}).get("permissionDecision", "none")
        self.assertEqual(decide({"HOME": self.home}), "none")
        os.remove(os.path.join(self.home, ".claude", "principal", "state.json"))
        self.assertEqual(decide({"HOME": self.home}), "deny")

    def test_a_config_or_root_not_read_safely_admits_nothing(self):
        path = self.configure()
        os.chmod(path, 0o622)
        self.assertEqual(self.write_gate(self.scratch + "/coordinator/x"), "deny")
        os.chmod(path, 0o600)
        os.chmod(self.root, 0o755)
        self.assertEqual(self.write_gate(self.scratch + "/coordinator/x"), "deny")
        os.chmod(self.root, 0o700)
        self.configure(require_mount=os.path.join(self.place, "absent"))
        self.assertEqual(self.write_gate(self.scratch + "/coordinator/x"), "deny")
        self.configure(require_mount="/")
        self.assertEqual(self.write_gate(self.scratch + "/coordinator/x"), "none")
        with open(path, "w") as fh:
            fh.write("{")
        self.assertEqual(self.write_gate(self.scratch + "/coordinator/x"), "deny")

    def test_a_served_root_in_the_project_is_still_held_off(self):
        inside = os.path.join(self.project, "served")
        os.makedirs(inside, mode=0o700)
        os.chmod(inside, 0o700)
        _private_config(self.home, {"projects": {}, "sittings": {}, "served_root": inside})
        self.assertEqual(self.write_gate(inside + "/sittings/%s/coordinator/x" % SID), "deny")


class BackupByPlaceTest(Base):
    """The backup decides for each directory by where it
    stands, and never says one outside the root is served."""

    def setUp(self):
        super().setUp()
        self.dest = os.path.join(self.tmp, "dest")
        self.persist = os.path.join(self.tmp, "home", ".claude", "principal", "persist.json")
        self.home = os.path.join(self.tmp, "durable", "state")
        self.jobs = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "set", self.home)
        self.write(os.path.join(self.home, "inhand.json"), {"in_hand": [], "schedule": [],
                                                           "next": 1, "rev": 1, "jobs": {},
                                                           "changed": T})
        self.tool("state.py", "open", SID, self.jobs)
        self.write(os.path.join(self.jobs, "a.md"), "a")
        self.serve()

    def test_state_and_scratch_outside_the_root_are_copied_and_never_said_served(self):
        self.assertIn("no backup is configured",
                      self.tool("persist.py", "backup", "--now", T, code=1).stderr)
        self.write(self.persist, {"destination": self.dest})
        done = self.tool("persist.py", "backup", "--now", T)
        self.assertNotIn("served", done.stdout)
        copy = os.path.join(self.dest, state.project_name(self.project))
        self.assertTrue(os.path.isfile(os.path.join(copy, "state", "inhand.json")))
        self.assertTrue(os.path.isfile(os.path.join(copy, "sittings", SID, "a.md")))
        with open(os.path.join(self.home, "LAST-BACKUP")) as fh:
            self.assertEqual(fh.read().strip(), T)

    def test_each_directory_by_where_it_stands(self):
        self.tool("state.py", "close")
        self.tool("state.py", "open", "s203001020305")
        self.write(os.path.join(self.served, "sittings", "s203001020305", "b.md"), "b")
        self.write(self.persist, {"destination": self.dest})
        done = self.tool("persist.py", "backup", "--now", T).stdout
        self.assertIn("sittings/s203001020305: not copied: served from", done)
        self.assertNotIn("state: not copied", done)
        copy = os.path.join(self.dest, state.project_name(self.project))
        self.assertTrue(os.path.isfile(os.path.join(copy, "state", "inhand.json")))
        self.assertFalse(os.path.exists(os.path.join(copy, "sittings")))

    def test_the_check_gives_no_served_note_and_looks_for_last_backup(self):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "continuity.py"),
                               "check", "--now", LATER, "--state", self.home],
                              cwd=self.project, capture_output=True, text=True,
                              env=self.env, timeout=120)
        self.assertNotIn("NOTE: state is served", done.stdout)
        self.assertIn("FAULT: backup: no LAST-BACKUP in $STATE", done.stdout)


#: run `move_in` in a process of its own with one function replaced, to cut
#: it off at a stage as a kill would
CUT = """
import os, sys, shutil
sys.path.insert(0, %(here)r)
import store_testkit as kit
from hypo import record, state
from store import board_rows, core
stage = %(stage)r
real_change, real_rmtree = state._change, shutil.rmtree
if stage == "before-record":
    state._change = lambda env, change: os._exit(9)
elif stage == "after-record":
    def rmtree(path, *a, **k):
        if not path.startswith(%(served)r):
            os._exit(9)
        return real_rmtree(path, *a, **k)
    state.shutil.rmtree = rmtree
elif stage == "record-returns":
    def change(env, fn):
        real_change(env, fn)
        raise KeyboardInterrupt
    state._change = change
elif stage == "mid-copy":
    state._differs = lambda a, b: os._exit(9)
try:
    state.move_in(%(project)r, os.environ)
except KeyboardInterrupt:
    sys.exit(3)
"""


class MoveSetup(Base):
    """A state and an open sitting outside a served root, to be moved in."""

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.tmp, "durable", "state")
        self.jobs = os.path.join(self.tmp, "home", ".claude", "jobs", "j1", "tmp", "s")
        self.tool("state.py", "set", self.home)
        self.write(os.path.join(self.home, "inhand.json"), {"in_hand": [1]})
        self.tool("state.py", "open", SID, self.jobs)
        self.write(os.path.join(self.jobs, "sealed", "1.md"), "sealed")
        self.serve()
        self.new_home = os.path.join(self.served, "state", state.project_name(self.project))
        self.new_scratch = os.path.join(self.served, "sittings", SID)

    def cut(self, stage):
        return subprocess.run([sys.executable, "-B", "-c", CUT % {
            "here": HERE, "stage": stage, "served": self.served, "project": self.project}],
            cwd=self.project, env=self.env, capture_output=True, text=True, timeout=60)

    def finished(self):
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.new_home)
        self.assertEqual(state.sitting(self.project, self.env)["scratch"], self.new_scratch)
        with open(os.path.join(self.new_scratch, "sealed", "1.md")) as fh:
            self.assertEqual(fh.read(), "sealed")
        self.assertFalse(os.path.exists(self.home))
        self.assertFalse(os.path.exists(self.jobs))
        self.assertFalse(os.path.exists(state.journal_path(self.project, self.env)))
        self.assertIn("nothing to move", self.tool("state.py", "move").stdout)



class MoveCutOffTest(MoveSetup):
    """A move survives being cut off at each stage, and a run again
    finishes it."""

    def test_cut_off_mid_copy_then_run_again(self):
        self.assertEqual(self.cut("mid-copy").returncode, 9)
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.home)
        self.tool("state.py", "move")
        self.finished()
        self.assertEqual(sorted(os.listdir(os.path.join(self.served, "sittings"))), [SID])

    def test_cut_off_after_the_renames_before_the_record_then_run_again(self):
        self.assertEqual(self.cut("before-record").returncode, 9)
        self.assertTrue(os.path.isdir(self.new_home))
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.home)
        self.tool("state.py", "move")
        self.finished()

    def test_cut_off_after_the_record_before_the_old_is_removed_then_run_again(self):
        self.assertEqual(self.cut("after-record").returncode, 9)
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.new_home)
        self.assertTrue(os.path.isdir(self.jobs))
        said = self.tool("state.py", "move").stdout
        self.assertIn("removed %s, left by a move cut off" % self.jobs, said)
        self.finished()

    def test_interrupted_as_the_record_returns_keeps_what_the_record_names(self):
        self.assertEqual(self.cut("record-returns").returncode, 3)
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.new_home)
        self.assertTrue(os.path.isdir(self.new_scratch))
        self.assertEqual(self.tool("state.py", "scratch", "--now", LATER).stdout.split()[1],
                         self.new_scratch)
        self.tool("state.py", "move")
        self.finished()

    def test_a_place_standing_that_is_not_a_whole_copy_is_refused(self):
        self.write(os.path.join(self.new_scratch, "other.md"), "x")
        said = self.tool("state.py", "move", code=1).stderr
        self.assertIn("is not a whole copy of %s" % self.jobs, said)
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.home)
        self.assertFalse(os.path.exists(self.new_home))

    def test_one_lock_is_held_for_the_whole_move(self):
        from hypo import atomic
        jpath = state.journal_path(self.project, self.env)
        with atomic.locked(jpath):
            with self.assertRaises(subprocess.TimeoutExpired):
                subprocess.run([sys.executable, "-B", os.path.join(HERE, "state.py"), "move"],
                               cwd=self.project, env=self.env, capture_output=True,
                               timeout=3)
        self.tool("state.py", "move")
        self.finished()


class MoveRerunTest(MoveSetup):
    """A rerun after a move cut off once its record changed removes an old
    directory only where the place recorded is proved to hold all of it."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.cut("after-record").returncode, 9)
        self.jpath = state.journal_path(self.project, self.env)

    def test_the_check_reports_the_record_and_the_old_directories_until_rerun(self):
        def check():
            return subprocess.run([sys.executable, "-B", os.path.join(HERE, "continuity.py"),
                                   "check", "--now", LATER], cwd=self.project, env=self.env,
                                  capture_output=True, text=True, timeout=60)
        done = check()
        self.assertEqual(done.returncode, 1, done.stdout)
        found = [l for l in done.stdout.splitlines() if l.startswith("FAULT: move:")]
        self.assertEqual(len(found), 2, done.stdout)
        self.assertTrue(any(self.home in l and "$STATE" in l for l in found), found)
        self.assertTrue(any(self.jobs in l and "$SCRATCH" in l for l in found), found)
        self.assertNotIn("ok:", done.stdout)
        self.tool("state.py", "move")
        done = check()
        self.assertNotIn("move:", done.stdout)
        # a record that cannot be read is a fault put to the principal
        self.write(self.jpath, "{")
        done = check()
        self.assertIn("FAULT: move: the record of a move", done.stdout)
        self.assertIn("put to the principal", done.stdout)

    def test_the_placed_copy_gone_refuses_and_keeps_both(self):
        aside = os.path.join(self.tmp, "aside")
        os.makedirs(aside)
        shutil.move(self.new_home, os.path.join(aside, "state"))
        shutil.move(self.new_scratch, os.path.join(aside, "scratch"))
        said = self.tool("state.py", "move", code=1).stderr
        self.assertIn("is not removed", said)
        self.assertIn(self.new_home, said)
        self.assertTrue(os.path.isdir(self.home))
        self.assertTrue(os.path.isdir(self.jobs))
        self.assertTrue(os.path.exists(self.jpath))

    def test_the_old_changed_since_the_cut_refuses_and_keeps_both(self):
        self.write(os.path.join(self.jobs, "sealed", "2.md"), "later")
        said = self.tool("state.py", "move", code=1).stderr
        self.assertIn("sealed/2.md", said)
        self.assertIn(self.new_scratch, said)
        self.assertTrue(os.path.isfile(os.path.join(self.jobs, "sealed", "2.md")))
        self.assertTrue(os.path.exists(self.jpath))

    def test_the_sitting_closed_since_the_old_scratch_is_proved_and_removed(self):
        self.tool("state.py", "close")
        said = self.tool("state.py", "move").stdout
        self.assertIn("removed %s" % self.jobs, said)
        self.assertIn("its sitting since closed", said)
        self.assertFalse(os.path.exists(self.jobs))
        self.assertFalse(os.path.exists(self.home))
        self.assertFalse(os.path.exists(self.jpath))

    def test_the_sitting_closed_and_its_old_scratch_changed_is_named(self):
        self.tool("state.py", "close")
        self.write(os.path.join(self.jobs, "sealed", "2.md"), "later")
        said = self.tool("state.py", "move", code=1).stderr
        self.assertIn(self.jobs, said)
        self.assertTrue(os.path.isdir(self.jobs))
        self.assertTrue(os.path.exists(self.jpath))

    def test_an_entry_is_never_trusted_alone(self):
        other = os.path.join(self.tmp, "other")
        self.write(os.path.join(other, "f"), "x")
        with open(self.jpath) as fh:
            journal = json.load(fh)
        journal.append({"what": "state", "src": other, "target": self.new_home})
        self.write(self.jpath, journal)
        self.assertIn("do not carry the same marker",
                      self.tool("state.py", "move", code=1).stderr)
        self.assertTrue(os.path.isfile(os.path.join(other, "f")))


class MoveCheckoutTest(Base):
    def test_move_refuses_a_served_root_in_a_checkout(self):
        home = os.path.join(self.tmp, "durable", "state")
        self.tool("state.py", "set", home)
        self.serve()
        os.makedirs(os.path.join(self.served, ".git"))
        self.assertIn("stands in the checkout", self.tool("state.py", "move", code=1).stderr)
        self.assertTrue(os.path.isdir(home))
        self.assertFalse(os.path.exists(os.path.join(self.served, "state")))
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), home)


class LeaveTest(Base):
    """A way out of a served root whose mount will not return."""

    def test_leave_takes_the_root_and_what_is_under_it_off_and_removes_nothing(self):
        mount, root = self.absent()
        other = os.path.join(self.tmp, "elsewhere", "state")
        data = self.recorded()
        data["projects"] = {KEY: os.path.join(root, "state", "p"), "notebook:y#": other}
        data["sittings"] = {KEY: {"id": SID, "scratch": os.path.join(root, "sittings", SID)}}
        self.write(self.config, data)
        beneath = os.path.join(root, "state", "p", "f")
        self.write(beneath, "on the disk beneath")
        self.assertIn("REFUSED:", self.tool("state.py", "unserve", code=1).stderr)
        self.tool("state.py", "leave", code=2)
        self.assertIn("leave takes --confirm",
                      self.tool("state.py", "leave", "--confirm", "/else", code=1).stderr)
        self.assertEqual(self.recorded()["served_root"], root)
        said = self.tool("state.py", "leave", "--confirm", root).stdout
        self.assertIn("off the record: the state directory %s of %s"
                      % (os.path.join(root, "state", "p"), KEY), said)
        self.assertIn("off the record: the sitting %s of %s" % (SID, KEY), said)
        self.assertIn("off the record: the served root %s, requiring the mount %s"
                      % (root, mount), said)
        self.assertIn("nothing on disk was removed", said)
        got = self.recorded()
        self.assertNotIn("served_root", got)
        self.assertNotIn("require_mount", got)
        self.assertEqual(got["projects"], {"notebook:y#": other})
        self.assertEqual(got["sittings"], {})
        self.assertTrue(os.path.isfile(beneath))
        self.assertIn("REFUSED:", self.tool("state.py", "where", code=1).stderr)

    def test_leave_refuses_a_root_that_is_up(self):
        self.serve()
        self.assertIn("unserve",
                      self.tool("state.py", "leave", "--confirm", self.served, code=1).stderr)
        self.assertEqual(self.recorded()["served_root"], self.served)


class AbsentMountWritesTest(Base):
    """With the mount absent nothing writes beneath it."""

    def test_an_attached_short_option_is_caught(self):
        mount, root = self.absent()
        out = os.path.join(root, "sittings", SID, "check", "out")
        said = self.tool("page.py", "view.json", "-o" + out, code=1).stderr
        self.assertIn("is not mounted", said)
        self.assertFalse(os.path.exists(mount))

    def test_an_unreadable_config_refuses_before_anything_is_made(self):
        self.write(self.config, {"projects": {}, "sittings": {}, "served_root": "relative"})
        local = os.path.join(self.tmp, "home", ".claude", "principal", "state")
        for args in (("where",), ("set", "--default"),
                     ("open", SID, os.path.join(self.tmp, "home", ".claude", "jobs", "j1",
                                                "tmp", "s"))):
            with self.subTest(args=args):
                said = self.tool("state.py", *args, code=1).stderr
                self.assertIn("REFUSED:", said)
                self.assertIn("state.json", said)
        self.assertFalse(os.path.exists(local))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "home", ".claude", "jobs")))
        under = os.path.join(self.tmp, "mnt", "served", "state", "p")
        self.assertIn("cannot be told",
                      self.tool("inhand.py", "add", under, "x", "--session", "s1",
                                code=1).stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "mnt")))
        self.assertIn("REFUSED:", self.tool("persist.py", "backup", code=1).stderr)

    def write_gate(self, path, agent=None):
        c = {"cwd": self.project, "tool_name": "Write", "tool_input": {"file_path": path}}
        if agent:
            c["agent_type"] = agent
        done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, "kind-write-gate.py")],
                              input=json.dumps(c).encode(), capture_output=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout).get("hookSpecificOutput", {}).get(
            "permissionDecision", "none")

    def test_the_write_gate_refuses_every_turn_beneath_a_root_that_is_down(self):
        mount, root = self.absent()
        path = os.path.join(root, "sittings", SID, "questions", "1.md")
        self.assertEqual(self.write_gate(path), "deny")
        self.assertEqual(self.write_gate(path, "principal:interviewer"), "deny")
        self.assertEqual(self.write_gate(os.path.join(self.tmp, "elsewhere.md")), "none")
        self.serve()
        self.assertEqual(self.write_gate(os.path.join(self.served, "sittings", SID, "q.md")),
                         "none")


class ServeOverRootTest(Base):
    """Serve over a root holds unserve's refusals, and a
    served root in a checkout is faulted and given no scratch."""

    def test_serve_over_a_root_with_a_sitting_under_it_is_refused(self):
        self.serve()
        self.tool("state.py", "open", SID)
        other = os.path.join(self.tmp, "backed", "other")
        self.assertIn("close it first",
                      self.tool("state.py", "serve", other, code=1).stderr)
        self.assertEqual(self.recorded()["served_root"], self.served)

    def test_state_under_a_root_that_is_down_holds_both(self):
        self.serve()
        self.tool("state.py", "set", "--default")
        mount, _ = self.absent()
        data = self.recorded()
        data["served_root"] = self.served
        self.write(self.config, data)
        self.assertIn("mount it first", self.tool("state.py", "unserve", code=1).stderr)
        self.assertIn("mount it first",
                      self.tool("state.py", "serve", os.path.join(self.tmp, "backed", "o2"),
                                code=1).stderr)
        self.assertEqual(self.recorded()["served_root"], self.served)

    def test_a_served_root_in_a_checkout_is_faulted_and_given_no_scratch(self):
        self.serve()
        home = self.tool("state.py", "set", "--default").stdout.strip()
        self.write(os.path.join(home, "inhand.json"), {"in_hand": [], "schedule": [],
                                                      "next": 1, "rev": 1, "jobs": {},
                                                      "changed": T})
        os.makedirs(os.path.join(self.served, ".git"))
        self.assertIn("would stand in the checkout",
                      self.tool("state.py", "open", SID, code=1).stderr)
        self.assertFalse(os.path.exists(os.path.join(self.served, "sittings", SID)))
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "continuity.py"),
                               "check", "--now", LATER, "--state", home],
                              cwd=self.project, capture_output=True, text=True,
                              env=self.env, timeout=120)
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAULT: served root: %s stands in the checkout" % self.served,
                      done.stdout)


class StampTest(unittest.TestCase):
    def test_a_stamp_s_temporary_carries_the_tmp_suffix(self):
        from hypo import persist
        from unittest import mock
        made = []
        real = tempfile.mkstemp

        def spy(*a, **k):
            made.append(k.get("suffix"))
            return real(*a, **k)
        where = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, where, ignore_errors=True)
        with mock.patch.object(persist.tempfile, "mkstemp", spy):
            persist.stamp(os.path.join(where, "LAST-BACKUP"), T)
        self.assertEqual(made, [".tmp"])
        self.assertEqual(os.listdir(where), ["LAST-BACKUP"])


class BoardByRecordTest(Base):
    """`move` reads the board where the record keeps it (`hypo.record`): the
    same words from the store's row as from the file, and a fault of the
    record said plainly, before anything is moved or removed."""

    JOB = "s1-b1-1-fetch"

    def setUp(self):
        super().setUp()
        # one directory is the state config's and the store's home, as in life;
        # not the account's default, which is never a made-up one
        self.place = os.path.join(self.tmp, "place", "principal")
        os.makedirs(self.place, mode=0o700)
        self.config = os.path.join(self.place, "state.json")
        self.env.pop("PRINCIPAL_CALL", None)
        self.env.update(PRINCIPAL_CONFIG_DIR=self.place, PRINCIPAL_HOME=self.place)
        with mock.patch.dict(os.environ, self.env, clear=True):
            core.init(self.place)                               # a store, and the record the files
        self.home = os.path.join(self.tmp, "durable", "state")
        self.tool("state.py", "set", self.home)
        self.serve()
        self.tool("board.py", "init", "--notebook", "doc:abc")
        jobs = self.write(os.path.join(self.tmp, "jobs.json"), [
            {"id": self.JOB, "sitting": "s1", "batch": "b1", "row": "1", "kind": "fetch",
             "tier": "small"}])
        self.tool("board.py", "add", "--jobs", jobs)

    def at_store(self):
        """The board's row as its file is now, the record the store."""
        with mock.patch.dict(os.environ, self.env, clear=True):
            record.set_made_up(self.place, "store")
            with open(os.path.join(self.home, "board.json"), encoding="utf-8") as fh:
                data = json.load(fh)
            key = record.project_of(self.home)
            core.attempt("import", kit.IMPORTER, b"{}",
                         lambda t: board_rows._write_content(t, key, data), home=self.place)

    def test_the_same_words_from_the_row(self):
        self.tool("board.py", "claim", self.JOB, "--by", "s1")
        said = self.tool("state.py", "move", code=1)
        self.assertIn("claimed: " + self.JOB, said.stderr)
        self.at_store()
        os.remove(os.path.join(self.home, "board.json"))       # the row alone says it
        again = self.tool("state.py", "move", code=1)
        self.assertEqual((again.stdout, again.stderr), (said.stdout, said.stderr))
        self.assertTrue(os.path.isdir(self.home))

    def test_a_stale_file_bars_nothing_where_the_row_does_not(self):
        self.at_store()
        path = os.path.join(self.home, "board.json")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        data["jobs"][self.JOB]["state"] = "claimed"
        self.write(path, data)
        self.assertIn("state: moved", self.tool("state.py", "move").stdout)
        self.assertTrue(os.path.exists(os.path.join(
            self.served, "state", state.project_name(self.project), "board.json")))

    def test_a_record_fault_is_said_and_nothing_moves(self):
        self.at_store()
        data = self.recorded()
        data["record"] = "files"                                # the store says otherwise
        self.write(self.config, data)
        done = self.tool("state.py", "move", code=2)
        self.assertEqual(done.stdout, "")
        self.assertTrue(done.stderr.startswith("RECORD-FAULT differs"), done.stderr)
        self.assertEqual(len(done.stderr.splitlines()), 1)
        self.assertTrue(os.path.isdir(self.home))
        self.assertEqual(self.recorded(), data)
        # what asks nothing of the board goes on
        self.assertEqual(self.tool("state.py", "where").stdout.strip(), self.home)

    def test_a_fault_raised_inside_a_tool_it_calls(self):
        """`board.load` raises it too, for a directory of no project: said, no traceback."""
        code = ("import sys; sys.path.insert(0, %r); import state as tool\n"
                "from hypo import board, record\n"
                "def load(path): raise record.RecordFault('no-project', 'made up')\n"
                "board.load = load\nsys.exit(tool.main(['move']))" % HERE)
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=self.project, env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (2, "", "RECORD-FAULT no-project: made up\n"))
        self.assertTrue(os.path.isdir(self.home))

    def test_a_fault_comes_before_what_a_cut_move_left_is_removed(self):
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(state, "_move_locked") as begun, \
                mock.patch.object(record, "which", side_effect=record.RecordFault("differs", "x")):
            self.assertRaises(record.RecordFault, state.move_in, self.project, self.env)
        begun.assert_not_called()


class ManifestTest(unittest.TestCase):
    def test_the_manifest_lists_the_files(self):
        with open(os.path.join(ROOT, ".principal", "bootstrap.json"), encoding="utf-8") as fh:
            apps = json.load(fh)["applications"]
        entry = [a for a in apps
                 if a["application"] == "state served from a backed-up location"]
        self.assertEqual(len(entry), 1)
        for f in ("tools/hypo/state.py", "hooks/kinds.py", "tools/test_served.py",
                  "skills/office-hours/parts/ground-rules.md"):
            self.assertIn(f, entry[0]["files"])
        for f in entry[0]["files"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, f)), f)


if __name__ == "__main__":
    unittest.main()
