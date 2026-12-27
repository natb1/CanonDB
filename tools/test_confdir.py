"""Tests of the plugin's own config seam (build10): `PRINCIPAL_CONFIG_DIR`, read by `hypo.confdir.config_dir` alone,
moves the plugin's state config (state.json, brief, the default `$STATE`s, persist.json) and nothing of Claude
Code's own; it is honoured only where it is the store's own home with a store standing there. Unset, every reader
gives the string it gave before. Made-up data and temporary homes only.

Run: cd tools && python3 -m unittest test_confdir"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
HOOKS = os.path.join(ROOT, "hooks")

from hypo import brief, confdir, persist, state, views as hviews  # noqa: E402
from store import cli, core, first_import, s1local  # noqa: E402
from store.roles import Refused as StoreRefused  # noqa: E402
from test_store_first_import import freeze  # noqa: E402

ART = "https://x.invalid/artifact/doc0123456789abcdef0"
KEY = "notebook:%s#" % ART
CLEAR = ("CLAUDE_CONFIG_DIR", "PRINCIPAL_CONFIG_DIR", "PRINCIPAL_HOME", "CLAUDE_PROJECT_DIR",
         "CLAUDE_PLUGIN_ROOT", "CLAUDE_CODE_SESSION_ID", "PRINCIPAL_CALL", "PRINCIPAL_FAULT")


def load_kinds():
    spec = importlib.util.spec_from_file_location("principal_kinds_t10", os.path.join(HOOKS, "kinds.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


KINDS = load_kinds()


def tree_hash(top):
    """Every path under ``top`` with its bytes and mode: a change anywhere changes it."""
    h = hashlib.sha256()
    for dp, dns, fs in sorted(os.walk(top)):
        dns.sort()
        h.update(("D %s %o\n" % (os.path.relpath(dp, top), os.stat(dp).st_mode)).encode())
        for f in sorted(fs):
            p = os.path.join(dp, f)
            h.update(("F %s %o\n" % (os.path.relpath(p, top), os.lstat(p).st_mode)).encode())
            if not os.path.islink(p):
                with open(p, "rb") as fh:
                    h.update(fh.read())
    return h.hexdigest()


def made_store(path):
    """A store made in-process, from the chat, as the tests and the rehearsal make theirs (B1)."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    core.init(home=path, mode="chat")
    freeze(path, ART)                                                     # guard 1: an import is offered only frozen
    os.chmod(path, 0o700)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="principal-cd-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.default = os.path.join(self.home, ".claude", "principal")
        os.makedirs(os.path.join(self.default, "brief", "x"), mode=0o700)
        self.served = os.path.join(self.tmp, "served")                   # the default config's served root
        self.sstate = os.path.join(self.tmp, "sstate")                   # and a `$STATE` it records, unmarked
        for d in (self.served, os.path.join(self.served, "sittings"), self.sstate):
            os.makedirs(d, mode=0o700)
        with open(os.path.join(self.sstate, "board.json"), "w") as fh:
            fh.write("{}")
        self.write_json(os.path.join(self.default, "state.json"),
                        {"projects": {KEY: self.sstate}, "sittings": {}, "served_root": self.served})
        with open(os.path.join(self.default, "brief", "x", "standing.md"), "w") as fh:
            fh.write("sentinel")
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        self.write_json(os.path.join(self.project, ".principal", "notebook.json"),
                        {"artifact": ART, "ai_root": [], "conventions": "wording"})
        self.t = made_store(os.path.join(self.tmp, "t"))
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR}
        self.env.update(HOME=self.home, PRINCIPAL_HOME=self.t, PRINCIPAL_CONFIG_DIR=self.t)
        self.sentinels = {p: tree_hash(p) for p in (self.default, self.served, self.sstate)}

    def write_json(self, path, data):
        with open(path, "w") as fh:
            json.dump(data, fh)
        os.chmod(path, 0o600)

    def untouched(self):
        for p, h in self.sentinels.items():
            self.assertEqual(tree_hash(p), h, p)

    def tool(self, name, *args, env=None, code=None):
        r = subprocess.run([sys.executable, "-B", os.path.join(HERE, name)] + list(args), cwd=self.project,
                           env=env or self.env, capture_output=True, text=True, timeout=60)
        self.assertNotIn("Traceback", r.stderr, (name, args))
        if code is not None:
            self.assertEqual(r.returncode, code, (name, args, r.stdout, r.stderr))
        return r

    def hook(self, name, call, *args, env=None):
        call = dict(call)
        call.setdefault("cwd", self.project)
        r = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, name)] + list(args),
                           input=json.dumps(call).encode(), env=env or self.env, capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, (name, r.stderr))
        self.assertNotIn(b"Traceback", r.stderr, name)
        return r.stdout.decode()

    def cli(self, argv, env):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(argv)
        return code, json.loads(out.getvalue().strip().splitlines()[-1])


class TUnset(Base):
    """Unset (or empty), every reader gives today's string, character for character (R1)."""

    def test_unset_is_todays_two_strings(self):
        target = os.path.join(self.tmp, "target")
        os.makedirs(os.path.join(target, "principal"))
        linked = os.path.join(self.tmp, "lh")
        os.makedirs(linked)
        os.symlink(target, os.path.join(linked, ".claude"))
        for env in ({"HOME": self.home}, {"HOME": self.home, "PRINCIPAL_CONFIG_DIR": ""},
                    {"HOME": linked}, {"HOME": self.home, "CLAUDE_CONFIG_DIR": os.path.join(linked, ".claude")}):
            base = env.get("CLAUDE_CONFIG_DIR") or os.path.join(env["HOME"], ".claude")
            raw, real = os.path.join(base, "principal"), os.path.join(os.path.realpath(base), "principal")
            self.assertEqual(confdir.config_dir(env), raw)
            self.assertEqual(confdir.config_dir(env, real=True), real)
            self.assertEqual(KINDS.principal_config(env), os.path.join(KINDS.config_home(env), "principal"))
            self.assertEqual(KINDS.state_places(env)[0], raw)
            self.assertEqual(state.config_path(env), os.path.join(brief.config_home(env), "principal",
                                                                  "state.json"))
            self.assertEqual(persist.config_path(env), os.path.join(brief.config_home(env), "principal",
                                                                    "persist.json"))
            if not state.served_or_none(env):
                self.assertEqual(state.default_dir(self.project, env),
                                 os.path.join(real, "state", state.project_name(self.project)))
            self.assertTrue(brief.brief_dir(self.project, env).startswith(os.path.join(real, "brief") + os.sep))
            self.assertIsNone(state.shared(self.served, env))
        # `principal` itself a link: still joined, never resolved
        os.rmdir(os.path.join(target, "principal"))
        os.symlink(self.default, os.path.join(target, "principal"))
        self.assertEqual(confdir.config_dir({"HOME": linked}, real=True), os.path.join(target, "principal"))
        self.assertEqual(confdir.config_dir({"HOME": linked}), os.path.join(linked, ".claude", "principal"))

    def test_transcripts_stay_with_claude_code(self):
        env = dict(self.env, CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "cc"))
        self.assertEqual(hviews.config_home(env), os.path.join(self.tmp, "cc"))
        self.assertEqual(hviews.config_home(self.env), os.path.join(self.home, ".claude"))


class TValue(Base):
    """§1 and B2: honoured only at the store's own home with a store standing there; anything else raises."""

    def refused(self, env, word):
        with self.assertRaises(ValueError) as cm:
            confdir.config_dir(env)
        self.assertIn(word, str(cm.exception))
        with self.assertRaises(ValueError):
            KINDS.principal_config(env)
        with self.assertRaises(state.Refused):
            state.config_path(env)
        with self.assertRaises(persist.Refused):
            persist.config_path(env)
        with self.assertRaises(brief.Refused):
            brief.brief_dir(self.project, env)

    def test_honoured_at_the_stores_home(self):
        self.assertEqual(confdir.config_dir(self.env), self.t)
        self.assertEqual(confdir.config_dir(self.env, real=True), self.t)
        self.assertEqual(state.config_path(self.env), os.path.join(self.t, "state.json"))
        self.assertEqual(persist.config_path(self.env), os.path.join(self.t, "persist.json"))
        self.assertEqual(state.default_dir(self.project, self.env),
                         os.path.join(self.t, "state", state.project_name(self.project)))
        self.assertTrue(brief.brief_dir(self.project, self.env).startswith(self.t + os.sep))

    def test_each_failing_value_raises(self):
        self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR="t"), "absolute")
        self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR=self.t + "/../t"), "'..'")
        link = os.path.join(self.tmp, "tl")
        os.symlink(self.t, link)
        self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR=link, PRINCIPAL_HOME=link), "link")
        os.chmod(self.t, 0o750)
        self.refused(self.env, "group")
        os.chmod(self.t, 0o700)
        u = made_store(os.path.join(self.tmp, "u"))
        self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR=u), "not the store's home")       # (b)
        self.refused(dict(self.env, PRINCIPAL_HOME=os.path.join(self.tmp, "x"), PRINCIPAL_CONFIG_DIR=u),
                     "not the store's home")
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty, mode=0o700)
        self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR=empty, PRINCIPAL_HOME=empty), "store_id")   # (a)
        nodb = os.path.join(self.tmp, "nodb")
        os.makedirs(nodb, mode=0o700)
        self.write_json(os.path.join(nodb, "state.json"), {"store_id": "abc"})
        self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR=nodb, PRINCIPAL_HOME=nodb), "principal.db")
        swap = os.path.join(nodb, "store", "kept", "PENDING.json")       # a swap begun, but by a link: still none
        os.makedirs(os.path.dirname(swap))
        self.write_json(os.path.join(self.tmp, "elsewhere.json"), {})
        os.symlink(os.path.join(self.tmp, "elsewhere.json"), swap)
        self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR=nodb, PRINCIPAL_HOME=nodb), "principal.db")
        os.unlink(swap)
        self.write_json(swap, {})
        self.assertEqual(confdir.config_dir(dict(self.env, PRINCIPAL_CONFIG_DIR=nodb, PRINCIPAL_HOME=nodb)), nodb)
        os.symlink(os.path.join(self.t, "store", "principal.db"), os.path.join(nodb, "store", "principal.db"))
        self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR=nodb, PRINCIPAL_HOME=nodb), "principal.db")
        for mark in (".git", ".principal"):
            top = os.path.join(self.tmp, "r" + mark.strip("."))
            os.makedirs(os.path.join(top, mark))
            inner = made_store(os.path.join(top, "deep", "s"))
            self.refused(dict(self.env, PRINCIPAL_CONFIG_DIR=inner, PRINCIPAL_HOME=inner), mark)
        os.makedirs(os.path.join(self.t, "plugin"))
        self.refused(dict(self.env, CLAUDE_PLUGIN_ROOT=os.path.join(self.t, "plugin")), "plugin's root")
        # unset PRINCIPAL_HOME: the default home is the store's; the variable elsewhere is refused
        env = {k: v for k, v in self.env.items() if k != "PRINCIPAL_HOME"}
        self.refused(env, "not the store's home")

    def test_a_refused_value_admits_nothing_and_writes_nothing(self):
        """B2 (a), (b): a planted state.json naming a served root is never read; `state.py set` refuses, no change."""
        for value in (os.path.join(self.tmp, "plain"), made_store(os.path.join(self.tmp, "u"))):
            os.makedirs(value, mode=0o700, exist_ok=True)
            planted = os.path.join(value, "state.json")
            if not os.path.exists(planted):
                self.write_json(planted, {"projects": {}, "sittings": {}, "served_root": self.served})
            env = dict(self.env, PRINCIPAL_CONFIG_DIR=value)
            self.assertEqual(KINDS.served_sittings(env), "")
            before = tree_hash(value)
            r = self.tool("state.py", "set", os.path.join(self.tmp, "newstate"), env=env)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("PRINCIPAL_CONFIG_DIR", r.stderr + r.stdout)
            self.assertEqual(tree_hash(value), before)
            self.assertFalse(os.path.exists(os.path.join(self.tmp, "newstate")))
        self.untouched()


class TStoreGates(Base):
    """B1, B2 (c), (d), R5 (ii), and the sweep: the store and the hooks that write into it ask the one reader."""

    def test_b1_only_an_in_process_chat_store_is_offered(self):
        cli_home = os.path.join(self.tmp, "cli-made")
        env = dict(self.env, PRINCIPAL_HOME=cli_home, PRINCIPAL_CONFIG_DIR="")
        code, _ = self.cli(["init"], env)
        self.assertEqual(code, 0)
        with mock.patch.dict(os.environ, env, clear=True):
            got = first_import.state(env=env, cwd=self.project)
        self.assertEqual(got["state"], "not-covered")
        self.assertIn("init_mode terminal", got["why"])
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(first_import.state(env=self.env, cwd=self.project)["state"], "offered")

    def test_b2_the_store_refuses_every_command_but_hook(self):
        u = made_store(os.path.join(self.tmp, "u"))
        env = dict(self.env, PRINCIPAL_CONFIG_DIR=u)
        before = tree_hash(self.t)
        for argv in (["init-check"], ["init"], ["init", "--confirmed-in-chat", "h"],
                     ["first-import", "--confirmed-in-chat", "h", "--clean"]):
            code, out = self.cli(argv, env)
            self.assertEqual(code, 4, argv)
            self.assertIn("local-malformed (state)", out["error"])
        self.assertEqual(tree_hash(self.t), before)
        with mock.patch.dict(os.environ, env, clear=True):
            got = first_import.state(env=env, cwd=self.project)
            self.assertEqual(got["state"], "not-covered")
            self.assertTrue(got["why"].startswith("config: "))
            with self.assertRaises(StoreRefused) as cm:
                s1local.sweep(self.t)
            self.assertIn("local-malformed (state)", str(cm.exception))
        with mock.patch.dict(os.environ, self.env, clear=True):
            s1local.sweep(self.t)                                    # honoured: the sweep passes the check

    def test_r5_init_check_says_where_the_config_is(self):
        code, out = self.cli(["init-check"], self.env)
        self.assertEqual((code, out["config_dir"], out["config_is_home"]), (0, self.t, True))
        alone = dict(self.env, PRINCIPAL_CONFIG_DIR="")
        code, out = self.cli(["init-check"], alone)
        self.assertEqual((code, out["config_dir"], out["config_is_home"]),
                         (0, os.path.join(self.home, ".claude", "principal"), False))
        cc = made_store(os.path.join(self.tmp, "cc", "principal"))
        code, out = self.cli(["init-check"], dict(alone, PRINCIPAL_HOME=cc,
                                                  CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "cc")))
        self.assertEqual((code, out["config_is_home"]), (0, True))
        code, out = self.cli(["init-check"], dict(self.env, PRINCIPAL_CONFIG_DIR=os.path.join(self.tmp, "no")))
        self.assertEqual(code, 4)
        self.assertIn("fetch_foreign", self.cli(["init-check"], self.env)[1])

    def gate(self, name, call, env):
        r = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, name)], input=json.dumps(call).encode(),
                           env=env, capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout or b"{}")

    def denied(self, got):
        return got.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def test_b2_c_the_launch_gate_denies_and_records_nothing(self):
        call = {"tool_name": "Agent", "cwd": self.project, "agent_id": "a1", "agent_type": "principal:coordinator",
                "session_id": "sess-1", "tool_input": {"subagent_type": "principal:import-fetcher", "prompt": "p"}}
        u = made_store(os.path.join(self.tmp, "u"))
        self.assertTrue(self.denied(self.gate("launch-gate.py", call, dict(self.env, PRINCIPAL_CONFIG_DIR=u))))
        self.assertFalse(os.path.exists(first_import.fetch_sessions_dir(self.t)))
        self.assertEqual(self.gate("launch-gate.py", call, self.env), {})          # honoured: admitted, recorded
        self.assertEqual(first_import.recorded_sessions(self.t), {"sess-1"})

    def test_b2_d_the_bash_gate_writes_no_permit(self):
        cmd = "bin/principal first-import --confirmed-in-chat h --jobs a-b-1-copy"
        call = {"cwd": self.project, "tool_name": "Bash", "tool_input": {"command": cmd},
                "session_id": "sess1", "agent_type": "principal:interviewer"}
        permits = os.path.join(self.t, "store", "s1", "permits")
        u = made_store(os.path.join(self.tmp, "u"))
        got = self.gate("kind-bash-gate.py", call, dict(self.env, PRINCIPAL_CONFIG_DIR=u))
        self.assertTrue(self.denied(got))
        self.assertFalse(os.path.exists(permits))
        self.assertEqual(self.gate("kind-bash-gate.py", call, self.env), {})       # honoured: a permit
        self.assertEqual(len(os.listdir(permits)), 1)


class TShared(Base):
    """B3: with the variable set nothing of the default config is shared: served root, `$STATE`, scratch."""

    def set_t_state(self, **kw):
        path = os.path.join(self.t, "state.json")
        with open(path) as fh:
            data = json.load(fh)
        data.update(kw)
        self.write_json(path, data)

    def test_nothing_of_the_default_is_taken(self):
        for d in (self.served, os.path.join(self.served, "sittings", "x"), os.path.join(self.served, "state")):
            with self.assertRaises(state.Refused) as cm:
                state.serve(d, None, self.env)
            self.assertIn("default state config", str(cm.exception))
        for d in (self.sstate, os.path.join(self.served, "state", "p"), self.default):
            with self.assertRaises(state.Refused):
                state.record(self.project, d, self.env)
        self.set_t_state(projects={KEY: self.sstate})                    # hand-written to name S
        with self.assertRaises(state.Refused) as cm:
            state.where(self.project, self.env)
        self.assertIn("default state config", str(cm.exception))
        sid = "s202601010000"
        self.set_t_state(projects={}, sittings={KEY: {"id": sid, "scratch": os.path.join(self.served, "sittings",
                                                                                          sid)}})
        os.makedirs(os.path.join(self.served, "sittings", sid))
        self.sentinels[self.served] = tree_hash(self.served)
        with self.assertRaises(state.Refused):
            state.open_sitting(self.project, sid, None, self.env)
        self.set_t_state(sittings={}, served_root=self.served)            # hand-written to name R
        with self.assertRaises(state.Refused):
            state.served(self.env)
        with self.assertRaises(state.Refused):
            state.guard(self.env)
        self.untouched()
        unset = dict(self.env, PRINCIPAL_CONFIG_DIR="", PRINCIPAL_HOME=self.default)
        self.assertIsNone(state.shared(self.served, unset))              # unset: nothing of this applies

    def test_r2_refusals_read_both_configs(self):
        """R2: the write gate's places are the union of the default config and the moved one."""
        mount = os.path.join(self.tmp, "nomount")
        os.makedirs(mount)
        moved_root = os.path.join(self.tmp, "mroot")
        self.set_t_state(served_root=moved_root, require_mount=mount)     # the moved config's root, down
        for p in (os.path.join(self.sstate, "x"), os.path.join(self.served, "state", "p", "x"),
                  os.path.join(self.default, "x"), os.path.join(self.t, "x")):
            self.assertTrue(KINDS.in_state(p, self.env), p)
        self.assertTrue(KINDS.beneath_down_root(os.path.join(moved_root, "sittings", "x"), self.env))
        self.write_json(os.path.join(self.default, "state.json"),
                        {"projects": {}, "sittings": {}, "served_root": self.served, "require_mount": mount})
        self.assertTrue(KINDS.beneath_down_root(os.path.join(self.served, "x"), self.env))
        unset = dict(self.env, PRINCIPAL_CONFIG_DIR="")
        self.assertFalse(KINDS.in_state(os.path.join(self.t, "x"), unset))
        self.assertFalse(KINDS.beneath_down_root(os.path.join(moved_root, "x"), unset))

    def test_r8_serve_refuses_the_config_dir_and_the_config_home(self):
        deep = made_store(os.path.join(self.tmp, "a", "b", "t2"))
        env = dict(self.env, PRINCIPAL_HOME=deep, PRINCIPAL_CONFIG_DIR=deep)
        for d in (os.path.join(deep, "x"), os.path.join(self.tmp, "a", "b")):
            with self.assertRaises(state.Refused) as cm:
                state.serve(d, None, env)
            self.assertIn("in or above %s" % deep, str(cm.exception))
        cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(cfg)
        with self.assertRaises(state.Refused) as cm:
            state.serve(os.path.join(cfg, "x"), None, dict(env, CLAUDE_CONFIG_DIR=cfg))
        self.assertIn("in or above %s" % cfg, str(cm.exception))


class TVerify(Base):
    """The verifier's tests (build10 verify): guards no other test fails with reverted."""

    def test_the_value_as_written_is_checked_for_a_repository_too(self):
        """A value whose resolved path is outside every repository but whose path as written runs through one."""
        top = os.path.join(self.tmp, "rg")
        os.makedirs(os.path.join(top, ".git"))
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        made_store(os.path.join(elsewhere, "s"))
        os.symlink(elsewhere, os.path.join(top, "lk"))
        value = os.path.join(top, "lk", "s")
        with self.assertRaises(ValueError) as cm:
            confdir.config_dir(dict(self.env, PRINCIPAL_CONFIG_DIR=value, PRINCIPAL_HOME=value))
        self.assertIn(".git", str(cm.exception))

    def test_kinds_without_the_reader_refuses_a_set_value(self):
        with mock.patch.object(KINDS, "_CONFDIR", [None]):
            with self.assertRaises(ValueError):
                KINDS.principal_config(self.env)
            self.assertEqual(KINDS.served_sittings(self.env), "")
            unset = dict(self.env, PRINCIPAL_CONFIG_DIR="")
            self.assertEqual(KINDS.principal_config(unset), os.path.join(self.home, ".claude", "principal"))

    def test_a_marker_on_the_moved_served_root_never_refuses_its_sittings(self):
        """R2: the served-root stop of the walk is the union too (a marker on the moved root is no `$STATE`)."""
        moved_root = os.path.join(self.tmp, "mroot")
        os.makedirs(os.path.join(moved_root, "sittings"), mode=0o700)
        with open(os.path.join(moved_root, KINDS.STATE_MARKER), "w") as fh:
            fh.write(KINDS.STATE_KIND + "\n")
        path = os.path.join(self.t, "state.json")
        with open(path) as fh:
            data = json.load(fh)
        data["served_root"] = moved_root
        self.write_json(path, data)
        self.assertFalse(KINDS.in_state(os.path.join(moved_root, "sittings", "x"), self.env))
        self.assertTrue(KINDS.in_state(os.path.join(moved_root, "sittings", "x"), dict(self.env,
                                                                                    PRINCIPAL_CONFIG_DIR="")))

    def test_an_unreadable_config_of_either_refuses_state_files(self):
        """R2: `in_state`'s unreadable-config branch reads every config, not the default one alone."""
        loose = os.path.join(self.tmp, "loose")
        os.makedirs(loose)
        with mock.patch.object(KINDS, "state_configs", lambda env: [{"projects": {}}, False]):
            self.assertTrue(KINDS.in_state(os.path.join(loose, "board.json"), self.env))
        with mock.patch.object(KINDS, "state_configs", lambda env: [{"projects": {}}, None]):
            self.assertFalse(KINDS.in_state(os.path.join(loose, "board.json"), self.env))

    def test_an_unreadable_default_config_refuses_every_place(self):
        """B3: where the default config stands and cannot be read, what it names cannot be told: all refused."""
        with open(os.path.join(self.default, "state.json"), "w") as fh:
            fh.write("{not json")
        with self.assertRaises(state.Refused) as cm:
            state.record(self.project, os.path.join(self.tmp, "fresh"), self.env)
        self.assertIn("cannot be read", str(cm.exception))

    def test_a_scratch_the_default_config_names_is_refused(self):
        """B3: a sitting's scratch that the default config records as a `$STATE` (under the jobs root, so no other
        check refuses it) is not taken."""
        scratch = os.path.join(self.home, ".claude", "jobs", "j1", "tmp", "s202601010000")
        self.write_json(os.path.join(self.default, "state.json"),
                        {"projects": {KEY + "x": scratch}, "sittings": {}})
        with self.assertRaises(state.Refused) as cm:
            state.open_sitting(self.project, "s202601010000", scratch, self.env)
        self.assertIn("default state config", str(cm.exception))
        self.assertFalse(os.path.exists(scratch))

    def test_the_sweep_says_the_value_is_refused(self):
        u = made_store(os.path.join(self.tmp, "u"))
        env = dict(self.env, PRINCIPAL_CONFIG_DIR=u)
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(StoreRefused) as cm:
                s1local.sweep(self.t)
        self.assertTrue(cm.exception.detail.startswith("PRINCIPAL_CONFIG_DIR: "), cm.exception.detail)


class TJudge(Base):
    """The judge's mends (build10 J1-J4): what a moved config's state.json names, the command's own store home,
    the variable naming the default itself, and the guards no other test failed with reverted."""

    MARK = "zqdecoymark"

    def set_t_state(self, **kw):
        path = os.path.join(self.t, "state.json")
        with open(path) as fh:
            data = json.load(fh)
        data.update(kw)
        self.write_json(path, data)

    def seed_s(self):
        """S as a real `$STATE` is: marked by its tool, holding work in hand that names MARK (made unset)."""
        state.mark(self.sstate, state.STATE_KIND)
        unset = {k: v for k, v in self.env.items() if k not in ("PRINCIPAL_HOME", "PRINCIPAL_CONFIG_DIR")}
        self.tool("inhand.py", "add", self.sstate, "%s work in hand" % self.MARK, "--session", "real-sess",
                  env=unset, code=0)
        self.sentinels = {p: tree_hash(p) for p in self.sentinels}     # made unset: the default may change

    def test_j1_a_moved_config_naming_a_default_place_is_refused(self):
        self.seed_s()
        sid = "s202601010000"
        scratch = os.path.join(self.served, "sittings", sid)
        for kw in ({"projects": {KEY: self.sstate}}, {"projects": {KEY: os.path.dirname(self.sstate)}},
                   {"served_root": self.served}, {"sittings": {KEY: {"id": sid, "scratch": scratch}}}):
            self.set_t_state(**kw)
            for real in (False, True):
                with self.assertRaises(ValueError) as cm:
                    confdir.config_dir(self.env, real=real)
                self.assertIn("a place of the default state config", str(cm.exception))
            self.assertEqual(KINDS.served_sittings(self.env), "")
            out = self.hook("brief-session.py", TProcesses.START, "1", env=self.env) \
                + self.hook("brief-session.py", TProcesses.START, "inhand", env=self.env)
            self.assertTrue(out.startswith("No brief: PRINCIPAL_CONFIG_DIR"), out)
            self.assertNotIn(self.MARK, out)
            with mock.patch.dict(os.environ, self.env, clear=True):
                with self.assertRaises(StoreRefused) as cm:
                    s1local.sweep(self.t)
            self.assertIn("local-malformed (state)", str(cm.exception))
            self.set_t_state(projects={}, sittings={}, served_root=None)
            with open(os.path.join(self.t, "state.json")) as fh:
                data = json.load(fh)
            data.pop("served_root")
            self.write_json(os.path.join(self.t, "state.json"), data)
        own = os.path.join(self.tmp, "own-served")
        os.makedirs(own, mode=0o700)
        self.set_t_state(projects={KEY: self.sstate}, served_root=own)
        r = self.tool("state.py", "move", env=self.env)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertFalse(os.path.exists(os.path.join(own, "state")) and os.listdir(os.path.join(own, "state")))
        self.untouched()

    def test_j1_an_unreadable_default_state_json_refuses_the_value(self):
        with open(os.path.join(self.default, "state.json"), "w") as fh:
            fh.write("[1]")
        with self.assertRaises(ValueError) as cm:
            confdir.config_dir(self.env)
        self.assertIn("cannot be read", str(cm.exception))

    def test_j1_adopt_record_naming_the_defaults_state_is_refused(self):
        before = tree_hash(self.t)
        with self.assertRaises(state.Refused) as cm:
            state.adopt_record(self.project, {"key": KEY, "state": self.sstate}, self.env)
        self.assertIn("default state config", str(cm.exception))
        self.assertEqual(tree_hash(self.t), before)

    def test_j2_a_command_runs_only_on_the_configs_own_home(self):
        """`PRINCIPAL_HOME` not absolute is refused; wherever a command does not exit 4 its home is the config's."""
        work = os.path.join(self.tmp, "wd")
        os.makedirs(os.path.join(work, "~"))
        os.symlink(self.t, os.path.join(work, "~", "t2"))
        os.symlink(self.t, os.path.join(work, "rel-t"))
        for ph in ("~/t2", "rel-t", "t", self.t):
            env = dict(self.env, PRINCIPAL_HOME=ph)
            if ph != self.t:
                with self.assertRaises(ValueError) as cm:
                    confdir.config_dir(env)
                self.assertIn("PRINCIPAL_HOME", str(cm.exception))
            cwd = os.getcwd()
            os.chdir(work)
            try:
                code, out = self.cli(["init-check"], env)
            finally:
                os.chdir(cwd)
            self.assertEqual(code, 4 if ph != self.t else 0, (ph, out))
        # the reader honours the value (mocked to agree) and the command's home is elsewhere: refused
        other = made_store(os.path.join(self.tmp, "other"))
        with mock.patch.object(cli.paths, "home", lambda h=None, env=None: other):
            self.assertIn("not this command's store home", cli.config_refused(self.env))
            with mock.patch.dict(os.environ, self.env, clear=True):
                got = first_import.state(env=self.env, cwd=self.project)
            self.assertEqual(got["state"], "not-covered")
            self.assertIn("not this store's home", got["why"])
        self.assertIsNone(cli.config_refused(self.env))

    def test_j3_the_variable_naming_the_default_itself_moves_nothing(self):
        home2 = os.path.join(self.tmp, "home2")
        d2 = made_store(os.path.join(home2, ".claude", "principal"))
        mine = os.path.join(self.tmp, "mine2")
        os.makedirs(mine, mode=0o700)
        state.mark(mine, state.STATE_KIND)
        with open(os.path.join(d2, "state.json")) as fh:
            data = json.load(fh)
        data.update(projects={KEY: mine}, sittings={})
        self.write_json(os.path.join(d2, "state.json"), data)
        env = dict(self.env, HOME=home2, PRINCIPAL_HOME=d2, PRINCIPAL_CONFIG_DIR=d2)
        self.assertEqual(confdir.config_dir(env), d2)
        self.assertIsNone(state.shared(mine, env))
        self.assertEqual(state.where(self.project, env), mine)
        self.assertNotIn("PRINCIPAL_CONFIG_DIR", self.hook("brief-session.py", TProcesses.START, "1", env=env))

    def test_j4_the_default_homes_old_checkout_brief_is_never_given(self):
        unset = {k: v for k, v in self.env.items() if k not in ("PRINCIPAL_HOME", "PRINCIPAL_CONFIG_DIR")}
        old = brief.checkout_dir(self.project, unset)
        os.makedirs(old, mode=0o700, exist_ok=True)
        with open(os.path.join(old, brief.FILES["standing"]), "w") as fh:
            fh.write("%s old checkout brief\n" % self.MARK)
        outs = [self.hook("brief-session.py", TProcesses.START, part) for part in ("1", "2", "3", "4", "inhand")]
        outs.append(self.hook("brief-subagent.py", {"hook_event_name": "SubagentStart", "agent_id": "a1",
                                                    "agent_type": "principal:interviewer", "session_id": "sess-a"}))
        for o in outs:
            self.assertNotIn(self.MARK, o)

    def test_j4_a_value_in_the_plugins_root_is_refused(self):
        with self.assertRaises(ValueError) as cm:
            confdir.config_dir(dict(self.env, CLAUDE_PLUGIN_ROOT=self.tmp))
        self.assertIn("plugin's root %s" % self.tmp, str(cm.exception))

    def test_j4_the_start_line_is_not_given_to_a_helper(self):
        for call in (dict(TProcesses.START, agent_id="a1"),
                     dict(TProcesses.START, agent_id="a1", agent_type="principal:fetcher")):
            for part in ("1", "2", "inhand"):
                self.assertNotIn("PRINCIPAL_CONFIG_DIR", self.hook("brief-session.py", call, part))


class TProcesses(Base):
    """R3, R10, B2 (e): the entry points as processes. Honoured: every file made is under the moved home, the
    scratch, the sitting's `$STATE` or Claude Code's own `projects`; the default tree is untouched. Refused:
    each refuses or is silent, with no traceback, and writes nothing anywhere."""

    START = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "sess-a"}

    def run_all(self, env, mine):
        sid = "s202601010000"
        scratch = os.path.join(self.home, ".claude", "jobs", "j1", "tmp", sid)
        out = {"set": self.tool("state.py", "set", mine, env=env),
               "open": self.tool("state.py", "open", sid, scratch, env=env),
               "where": self.tool("state.py", "where", env=env),
               "board": self.tool("board.py", "next", env=env),
               "brief": self.tool("brief.py", "where", env=env),
               "persist": self.tool("persist.py", "backup", env=env),
               "close": self.tool("state.py", "close", env=env)}
        out["s1"] = self.hook("brief-session.py", self.START, "1", env=env)
        out["si"] = self.hook("brief-session.py", self.START, "inhand", env=env)
        self.hook("brief-subagent.py", {"hook_event_name": "SubagentStart", "agent_id": "a1",
                                        "agent_type": "principal:interviewer", "session_id": "sess-a"}, env=env)
        self.hook("inhand-log.py", {"hook_event_name": "PreToolUse", "tool_name": "Agent", "session_id": "sess-a",
                                    "tool_input": {"subagent_type": "principal:fetcher", "description": "d"}},
                  env=env)
        self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact", "session_id": "sess-a"}, env=env)
        return out, scratch

    def test_r10_honoured_every_write_lands_in_the_moved_home(self):
        mine = os.path.join(self.tmp, "mystate")
        out, scratch = self.run_all(self.env, mine)
        self.assertEqual(out["set"].returncode, 0, out["set"].stderr)
        self.assertEqual(out["open"].returncode, 0, out["open"].stderr)
        self.assertEqual(out["where"].stdout.strip(), mine)
        self.untouched()
        with open(os.path.join(self.t, "state.json")) as fh:
            self.assertEqual(json.load(fh)["projects"], {KEY: mine})
        self.assertTrue(out["s1"].startswith("(Say to the user in the first reply: the plugin's state config is "
                                             "%s (PRINCIPAL_CONFIG_DIR), not the default.)" % self.t), out["s1"])
        self.assertIn(os.path.join(self.t, "brief"), out["brief"].stdout)
        made = []
        for dp, _, fs in os.walk(self.tmp):
            for f in fs:
                made.append(os.path.join(dp, f))
        allowed = (self.t, scratch, mine, os.path.join(self.home, ".claude", "projects"), self.default,
                   self.served, self.sstate, self.project)
        stray = [p for p in made if not any(p == a or p.startswith(a + os.sep) for a in allowed)]
        self.assertEqual(stray, [])
        self.assertTrue(any(p.startswith(os.path.join(self.t, "brief") + os.sep) for p in made))   # hooks wrote

    def test_r3_refused_nothing_is_written_and_nothing_falls_back(self):
        for value in (os.path.join(self.tmp, "plain"), made_store(os.path.join(self.tmp, "u"))):
            os.makedirs(value, mode=0o700, exist_ok=True)
            env = dict(self.env, PRINCIPAL_CONFIG_DIR=value)
            before = {p: tree_hash(p) for p in (value, self.t)}
            mine = os.path.join(self.tmp, "mystate")
            out, scratch = self.run_all(env, mine)
            for name in ("set", "open", "where", "board", "brief", "close"):
                self.assertNotEqual(out[name].returncode, 0, (name, out[name].stdout))
            self.assertTrue(out["s1"].startswith("No brief: PRINCIPAL_CONFIG_DIR"), out["s1"])
            self.assertEqual(len(out["s1"].splitlines()), 1, out["s1"])          # said once, and nothing read
            self.assertEqual(out["si"], "")
            self.untouched()
            self.assertEqual({p: tree_hash(p) for p in (value, self.t)}, before)
            self.assertFalse(os.path.exists(mine))
            self.assertFalse(os.path.exists(scratch))

    def test_unset_says_nothing_of_the_variable(self):
        env = dict(self.env, PRINCIPAL_CONFIG_DIR="")
        self.assertNotIn("PRINCIPAL_CONFIG_DIR", self.hook("brief-session.py", self.START, "1", env=env))


class TFetchers(Base):
    """R4: the removal and the count reach the sessions this store recorded and its own; another's are counted."""

    def fetcher(self, session, helper="h1"):
        sub = os.path.join(self.home, ".claude", "projects", "-p", session, "subagents")
        os.makedirs(sub, exist_ok=True)
        path = os.path.join(sub, "agent-%s.jsonl" % helper)
        with open(path, "w") as fh:
            fh.write("{}\n")
        with open(path[:-len(".jsonl")] + ".meta.json", "w") as fh:
            json.dump({"agentType": "principal:import-fetcher"}, fh)
        return path

    def test_recorded_and_own_are_swept_another_is_counted(self):
        rec, own, other = "rec-1", "own-1", "other-1"
        paths = {s: self.fetcher(s) for s in (rec, own, other)}
        os.makedirs(first_import.fetch_sessions_dir(self.t))
        open(os.path.join(first_import.fetch_sessions_dir(self.t), rec), "w").close()
        env = dict(self.env, CLAUDE_CODE_SESSION_ID=own)
        self.assertEqual(first_import.swept_sessions(self.t, env), {rec, own})
        self.assertEqual(sorted(hviews.import_fetchers(env, first_import.swept_sessions(self.t, env))),
                         sorted([paths[rec], paths[own]]))
        self.assertEqual(first_import.fetch_foreign(self.t, env), 1)
        self.assertEqual(first_import.fetch_left(self.t, env), 2)
        self.assertEqual(first_import.remove_fetchers(env, self.t), 0)
        self.assertFalse(os.path.exists(paths[rec]) or os.path.exists(paths[own]))
        self.assertTrue(os.path.exists(paths[other]))                     # another run's: never removed
        self.assertEqual(first_import.fetch_foreign(self.t, env), 1)
        with self.assertRaises(TypeError):
            hviews.import_fetchers(env)                                  # `sessions` is required
        first_import._drop_emptied_sessions(self.t, env)
        self.assertEqual(first_import.recorded_sessions(self.t), set())


if __name__ == "__main__":
    unittest.main()
