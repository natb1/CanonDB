"""A command that only holds the word `principal` is left alone; one that runs it is matched; and the program itself tells
a Claude session from the owner's own terminal. Made-up homes, process trees and commands.

Run: cd tools && python3 -m unittest test_store_word_match"""
import json
import os
import pty
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "principal")
CLI = os.path.join(ROOT, "tools", "store", "cli.py")

from hypo import record  # noqa: E402
from store import cli, core, hook, journal, paths, roles, session, view  # noqa: E402
from store.roles import Actor  # noqa: E402

S = "sess-1"
FORCE = {session.FORCE: "1"}
P = session.Proc


class Tree:
    """A made-up reader: the caller is pid 100, its parent the first of `procs`, each the child of the next."""

    def __init__(self, *procs, gone=False):
        self.at = {}
        for i, p in enumerate(procs):
            p.pid, p.ppid = 200 + i, 201 + i if i + 1 < len(procs) or gone else 1
            self.at[p.pid] = p

    def me(self):
        return 100, 200 if self.at else 1

    def get(self, pid):
        return self.at.get(pid)


def shell(*names, name="zsh"):
    return P(0, 0, name, [name], "/bin/" + name, set(names))


def manager():
    """The owner's own user manager: its environment and program cannot be read, by the owner either."""
    return P(0, 0, "systemd", ["systemd"], None, None)


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-word-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.h, self.work = os.path.join(self.tmp, "home"), os.path.join(self.tmp, "work")
        os.makedirs(self.work)
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("PRINCIPAL_", "CLAUDE"))}
        self.env = dict(clean, PRINCIPAL_HOME=self.h)
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        core.init(home=self.h)
        record.set_made_up(self.h, "store")
        me = Actor(kind=None, session=S)
        core.open_epoch(me, "startup", home=self.h)
        view.role_act(me, "sitting", home=self.h)

    def ev(self, event, **payload):
        code, text = hook.main(event, json.dumps({"session_id": S, "cwd": self.work, **payload}), self.env)
        self.assertEqual(code, 0)
        return json.loads(text) if text else {}

    def pre(self, command, **kw):
        return self.ev("pre", tool_name="Bash", tool_input={"command": command}, **kw)

    def calls(self):
        with open(paths.calls_bin(self.h), "rb") as fh:
            return fh.read()

    def kept(self):
        return [r["command"] for r in journal.calls(self.h).read() if r]


def denied(out):
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"


def given(out):
    return "PRINCIPAL_CALL=" in ((out.get("hookSpecificOutput") or {}).get("updatedInput") or {}).get("command", "")


class T1Why(unittest.TestCase):
    """`session.why` over made-up trees."""

    def why(self, *procs, env=(), **kw):
        return session.why({k: "x" for k in env}, Tree(*procs, **kw))

    def test_a_plain_terminal(self):
        self.assertIsNone(self.why(shell(), P(0, 0, "foot", ["foot"], "/bin/foot", {"HOME"}), manager()))
        self.assertIsNone(self.why())

    def test_the_owner_s_unreadable_manager_is_no_session(self):
        self.assertIsNone(self.why(shell(), manager()))

    def test_its_own_environment(self):
        for v in session.VARS:
            self.assertIn("%s in the environment of this command, pid 100" % v, self.why(shell(), env=[v]))
        self.assertIsNone(self.why(shell("CLAUDE_CODE_SSE_PORT"), env=["CLAUDE_CODE_SSE_PORT"]))      # an editor's

    def test_an_ancestor_s_environment_names_the_farthest(self):
        w = self.why(shell("CLAUDECODE"), P(0, 0, "tmux: server", ["tmux"], None, {"CLAUDECODE"}), manager())
        self.assertEqual(w, "CLAUDECODE in the environment of pid 201 `tmux: server`")

    def test_an_ancestor_s_name(self):
        for p in (P(0, 0, "claude", ["x"]), P(0, 0, ".claude-unwrapp", ["x"]), P(0, 0, "node", ["/a/bin/claude"]),
                  P(0, 0, "x", ["x"], "/u/.local/share/claude/versions/1.2"), P(0, 0, "x", ["x"], "/nix/store/a/claude-code-1/bin/y"),
                  P(0, 0, "x", ["x"], "/nix/store/abc-claude-code-2.1/bin/y"),
                  P(0, 0, "node", ["node", "/l/@anthropic-ai/claude-code/cli.js"]), P(0, 0, "node", ["node", "/l/claude-code/cli.js"])):
            self.assertIn("pid 201 `%s` is Claude Code" % p.name, self.why(shell(), p, manager()) or "")
        for p in (P(0, 0, "Claude", ["Claude"]), P(0, 0, "vi", ["vi", "claude"]), P(0, 0, "vi", ["vi"], "/claude-code/vi"),
                  P(0, 0, "zsh", ["zsh"], "/nix/store/abc-zsh-5.9/bin/zsh")):
            self.assertIsNone(self.why(shell(), p, manager()), p.argv)

    def test_the_ends_of_the_walk(self):
        self.assertIsNone(self.why(shell(), gone=True))
        self.assertIn("more than 64", self.why(*[shell() for _ in range(80)]))

    def test_proc_is_read_as_the_kernel_writes_it(self):
        root = tempfile.mkdtemp(prefix="principal-proc-")
        self.addCleanup(shutil.rmtree, root, True)

        def put(pid, name, ppid, argv=b"", env=None):
            d = os.path.join(root, str(pid))
            os.makedirs(d)
            for leaf, data in (("stat", b"%d (%s) S %d 1 1" % (100 if pid == "self" else pid, name, ppid)), ("cmdline", argv), ("environ", env)):
                if data is not None:
                    with open(os.path.join(d, leaf), "wb") as fh:
                        fh.write(data)
        put("self", b"python3", 90)
        put(90, b"a) S 7 (b", 80, b"zsh\0", b"HOME=/x\0")
        put(80, b"systemd", 1, b"systemd\0")
        with mock.patch("os.getppid", return_value=0):                  # as in a new pid namespace with the old /proc
            self.assertIsNone(session.why({}, session.ProcFS(root)))
            with open(os.path.join(root, "90", "environ"), "wb") as fh:
                fh.write(b"HOME=/x\0CLAUDECODE=1\0")
            self.assertEqual(session.why({}, session.ProcFS(root)), "CLAUDECODE in the environment of pid 90 `a) S 7 (b`")
        self.assertIn("cannot be read", session.why({}, session.ProcFS(os.path.join(root, "none"))))

    def test_ps(self):
        me = os.getpid()

        def ps(text=None, code=0, error=None):
            def run(*a, **kw):
                if error:
                    raise error
                return types.SimpleNamespace(returncode=code, stdout=text.encode())
            return session.why({}, session.PS(run))
        self.assertIsNone(ps("%d 40 /usr/bin/python3 python3 x\n40 30 -zsh -zsh\n30 1 /A/Terminal /A/Terminal\n" % me))
        for line in ("/u/bin/claude claude", "/u/share/claude/versions/2.1 claude", "node node /l/@anthropic-ai/claude-code/cli.js"):
            self.assertIn("pid 40", ps("%d 40 python3 python3\n40 1 %s\n" % (me, line)) or "", line)
        for kw in ({"text": "", "code": 1}, {"text": ""}, {"error": FileNotFoundError()}, {"error": subprocess.TimeoutExpired("ps", 5)},
                   {"text": "%d 40 python3 python3\n" % me}):
            self.assertIn("the process tree cannot be read", ps(**kw) or "", kw)


class T2Actor(Home):
    """Who the caller is taken for."""

    def who(self, tree, tty=True, force=True, **env):
        return roles.resolve_actor({**self.env, **(FORCE if force else {}), **env}, stdin_tty=tty, read=tree)

    def test_a_plain_terminal_is_the_owner_s(self):
        a = self.who(Tree(shell(), manager()))
        self.assertEqual((a.kind, a.terminal, a.why), ("principal", True, None))

    def test_a_session_is_not(self):
        for tree, env in ((Tree(shell()), {"CLAUDECODE": "1"}), (Tree(shell("CLAUDE_CODE_SESSION_ID")), {}),
                          (Tree(shell(), P(0, 0, "claude")), {})):
            a = self.who(tree, **env)
            self.assertEqual((a.kind, a.terminal), (None, False))
            self.assertIn("descends from a Claude session", a.why)
            self.assertIn("from a terminal no session started", a.why)

    def test_a_call_id_that_names_no_record_is_nobody_s(self):
        a = self.who(Tree(shell()), PRINCIPAL_CALL="c0123456789ab")
        self.assertEqual((a.kind, a.terminal), (None, False))

    def test_the_tree_is_read_only_where_the_answer_would_be_the_terminal(self):
        boom = types.SimpleNamespace(me=mock.Mock(side_effect=AssertionError))
        self.assertIsNone(self.who(boom, tty=False).kind)
        self.assertIsNone(self.who(boom, PRINCIPAL_CALL="c0123456789ab").kind)
        self.assertEqual(self.who(boom, force=False).kind, "principal")          # a home of its own: not held to it

    def test_terminal_only_commands(self):
        """Through the program: refused in a session, with what made it one; passed at a made-up terminal."""
        out = os.path.join(self.tmp, "gone.db")
        argvs = (["restore", out], ["page-word", "give", "https://example.invalid/p"], ["switch", "machine", "--way", "off"], ["switch", "discard", "--with-written"])
        for argv in argvs:
            for tree, env, said in ((Tree(shell()), {"CLAUDECODE": "1"}, "CLAUDECODE in the environment of this command"),
                                    (Tree(shell(), P(0, 0, "claude")), {}, "pid 201 `claude` is Claude Code"),
                                    (Tree(shell(), manager()), {}, None)):
                err = []
                with mock.patch.dict(os.environ, {**FORCE, **env}), mock.patch("os.isatty", return_value=True), \
                        mock.patch.object(session, "reader", return_value=tree), \
                        mock.patch.object(cli, "fail", side_effect=lambda code, words, *a: err.append((code, words)) or code), \
                        mock.patch.object(cli, "out"):
                    code = cli.main(list(argv))
                words = err[0][1] if err else ""
                if said:
                    self.assertEqual(code, 4, (argv, words))
                    self.assertIn(said, words, argv)
                else:
                    self.assertNotIn("own shell", words, argv)
                    self.assertNotIn("no kind", words, argv)
                    self.assertNotIn("descends", words, argv)

    def test_health_says_who(self):
        def said(tree, tty=True, env=()):
            return roles.told_apart({**self.env, **dict(env)}, stdin_tty=tty, read=tree)
        self.assertEqual(said(Tree(shell(), manager()), env=FORCE), "terminal")
        self.assertEqual(said(Tree(shell(), manager()), tty=False, env=FORCE), "none (no terminal on stdin)")
        self.assertEqual(said(Tree(P(0, 0, "claude")), tty=False, env=FORCE), "session (pid 200 `claude` is Claude Code)")
        self.assertEqual(said(Tree(shell())), "terminal; " + session.ELSEWHERE)
        cid = journal.record_call({"session": S, "kind": "sitting"}, home=self.h)
        self.assertEqual(said(Tree(P(0, 0, "claude")), env={**FORCE, "PRINCIPAL_CALL": cid}),
                         "session (call %s, kind sitting; pid 200 `claude` is Claude Code)" % cid)
        r = subprocess.run([BIN, "health"], capture_output=True, stdin=subprocess.DEVNULL, env={**self.env, "CLAUDECODE": "1"}, timeout=60)
        self.assertRegex(json.loads(r.stdout)["actor"], r"^session \(.*(pid \d+)")


class T3Seam(Home):
    """Where the test is held: never lifted from the owner's default home. The account's home is a made-up one."""

    def setUp(self):
        super().setUp()
        self.account = os.path.join(self.tmp, "account")
        self.real = os.path.join(self.account, ".claude", "principal")
        os.makedirs(os.path.join(self.real, "store"))
        me = os.getuid()
        who = mock.patch.object(pwd, "getpwuid", side_effect=lambda uid: types.SimpleNamespace(
            pw_dir=self.account if uid == me else "/nonexistent"))
        who.start()
        self.addCleanup(who.stop)

    def test_the_default_home_by_any_road(self):
        link, other = os.path.join(self.tmp, "link"), os.path.join(self.tmp, "other")
        os.symlink(self.real, link)
        os.makedirs(other)
        os.symlink(os.path.join(self.real, "store"), os.path.join(other, "store"))
        with mock.patch.dict(os.environ, HOME="/x"):
            for h in (self.real, link, other):
                self.assertTrue(session.guarded(h, {}), h)
        self.assertFalse(session.guarded(self.h, {}))
        self.assertTrue(session.guarded(self.h, FORCE))

    def test_a_default_home_not_made_yet(self):
        shutil.rmtree(os.path.join(self.account, ".claude"))
        self.assertTrue(session.guarded(self.real, {}))

    def test_no_mark_file_lifts_it(self):
        for name in (".x", "made-up", ".session-test", "test"):
            open(os.path.join(self.real, name), "w").close()
        self.assertTrue(session.guarded(self.real, {}))

    def test_by_the_owner_of_the_home_not_the_caller(self):
        with mock.patch("os.getuid", return_value=os.getuid() + 1):
            self.assertTrue(session.guarded(self.real, {}))

    def test_init_by_hand(self):
        """`HOME=/x PRINCIPAL_HOME=<the default one>` is no home of its own."""
        with mock.patch.dict(os.environ, HOME="/x", PRINCIPAL_HOME=self.real), mock.patch("os.isatty", return_value=False):
            with self.assertRaises(core.Refused):
                cli.by_hand()
        for tree, ok in ((Tree(shell(), manager()), True), (Tree(P(0, 0, "claude")), False)):
            with mock.patch.dict(os.environ, HOME="/x", PRINCIPAL_HOME=self.real), mock.patch("os.isatty", return_value=True), \
                    mock.patch.object(session, "reader", return_value=tree):
                if ok:
                    cli.by_hand()
                else:
                    self.assertRaisesRegex(core.Refused, "is Claude Code", cli.by_hand)


@unittest.skipUnless(sys.platform.startswith("linux"), "reads /proc")
class T4Pty(Home):
    """Real terminals made inside a session, on a made-up home held to the test: each is refused, with the words."""

    def run_tty(self, argv, force=True, **env):
        master, slave = pty.openpty()
        try:
            return subprocess.run(argv, stdin=slave, capture_output=True, timeout=60, cwd=os.path.join(ROOT, "tools"),
                                  env={**self.env, **(FORCE if force else {}), "PATH": os.path.dirname(BIN) + ":" + os.environ["PATH"], **env})
        finally:
            os.close(master)
            os.close(slave)

    def test_each_way_round_the_hook(self):
        page = ["page-word", "give", "https://example.invalid/p"]
        script = os.path.join(self.work, "x.sh")
        with open(script, "w") as fh:
            fh.write("#!/bin/sh\nexec principal %s\n" % " ".join(page))
        os.chmod(script, stat.S_IRWXU)
        split = "import subprocess, sys; sys.exit(subprocess.call(['prin' + 'cipal'] + sys.argv[1:]))"
        outer = ["env", "CLAUDECODE=1", "sh", "-c", '"$@"; exit $?', "_"]                  # a session's shell, whose child unsets it
        for argv in ([script], [sys.executable, "-c", split, *page], [sys.executable, CLI, *page],
                     [sys.executable, "-m", "store.cli", *page], ["sh", "-c", "exec env -u CLAUDECODE principal " + " ".join(page)]):
            r = self.run_tty(outer + argv)
            self.assertEqual(r.returncode, 4, (argv, r.stderr))
            self.assertIn(b"descends from a Claude session", r.stderr, argv)
        self.assertEqual(self.run_tty([BIN, *page], force=False).returncode, 0)            # a home of its own: as the suite's are


class T5Match(Home):
    """What the hook takes for a run of `principal`, on a home held to the session's test."""

    def setUp(self):
        super().setUp()
        self.env.update(FORCE)

    def test_where_the_program_does_not_tell_every_word_counts(self):
        """A home of its own is not held to the test: a run the hook passed over would be the terminal's."""
        read = "python3 -c \"import pty; pty.spawn(['principal', 'show', 'a'])\""
        write = "python3 -c \"import os; os.system('principal undo 3')\""
        self.assertEqual((self.pre(read), self.pre(write)), ({}, {}))
        del self.env[session.FORCE]
        self.assertFalse(session.guarded(self.h, self.env))
        self.assertTrue(given(self.pre(read)))
        self.assertTrue(denied(self.pre(write)))
        with mock.patch.object(session, "guarded", return_value=True):
            self.assertEqual((self.pre(read), self.pre(write)), ({}, {}))

    def test_a_carrier_s_program_that_cannot_be_told(self):
        for c in ("echo ssh | xargs -I{} {} -tt host principal restore x", "env $S -tt host principal restore x",
                  "timeout 9 ${S:-/usr/bin/ssh} h principal undo 3", "env $(which ssh) h principal undo 3",
                  "echo 'h principal undo 3' | xargs $S", "echo ssh | xargs -I{} sh -c '{} h principal undo 3'",
                  "parallel {} h principal undo 3 ::: ssh", "watch -n 5 '$S h principal undo 3'"):
            self.assertTrue(denied(self.pre(c)), c)
        for c in ("timeout 9 $X f; echo 'principal write'", "eval \"$(ssh-agent -s)\"; git commit -m 'principal write'",
                  "timeout 9 $HOME/bin/tool principal write", "xargs -I{} grep -c principal {}", "env $PY loan.py --principal 100"):
            self.assertEqual(self.pre(c), {}, c)

    UNTOUCHED = (
        "python3 -c \"principal = 1000\"", "python3 -c \"print('the principal role of the fund')\"",
        "python3 -c \"print('principal withdraw of 100')\"", "timeout 9 rg principal write", "timeout 5 grep principal f",
        "find . -name principal", "find . -name '*.py' -exec grep -l principal {} +", "rg -l principal | xargs -I{} grep -c principal {}",
        "cat src/principal/store.py", "python3 calc/principal.py withdraw 100", "python3 principal.py report", "./principal.py init",
        "python3 -m principal write", "python3 app/cli.py hook", "./hook.py start", "bash -c 'echo the principal balance'",
        "echo 'the principal role of the fund'", "git commit -m 'principal write'", "command -v principal",
        "python3 - <<'EOF'\nd['principal'] = d['principal'] - 100\nprincipal = 3\nEOF", "sqlite3 l.db <<'EOF'\nselect principal, interest\nfrom loan;\nEOF",
        "python3 - <<'EOF'\ndf[['principal','interest']].sum()\nprint('principal undo 3')\nEOF", "node -e 'const principal = 1; principal'",
        "psql -c 'update loan set principal = 0'", "env X=1 python3 loan.py --principal 100", "xargs -n 1 echo principal < f",
        "echo \"$(grep principal f)\"", "watch -n 5 'grep principal f'",
        "uv run rg principal write", "nice -n 5 rg principal write", "for f in *; do timeout 9 rg principal write $f; done")

    READS = ("principal lines", "/x/bin/principal lines", "env principal lines", "env -u X A=1 principal lines", "command principal lines",
             "exec principal lines", "exec -a z principal lines", "echo a | xargs principal show", "xargs -I {} principal show {}",
             "timeout 9 principal lines", "timeout -s KILL 9 principal lines", "timeout -k 5 9s principal lines", "bash -c 'principal lines'",
             "bash -euo pipefail -c 'cd x && principal lines'", "sh -c 'pri\"ncip\"al lines'", "time -p principal lines", "nohup principal lines",
             "setsid -f principal lines", "setsid --fork --wait principal lines", "flock --wait 5 /tmp/l principal lines",
             "env --argv0 x principal lines", "xargs --max-lines principal show","nice -n 5 principal lines", "stdbuf -oL principal lines", "flock /tmp/l principal lines",
             "flock /tmp/l -c 'principal lines'", "find . -exec principal show {} \\;", "find . -exec sh -c 'principal show \"$1\"' _ {} \\;",
             "watch -n 5 principal lines", "eval 'principal lines'", "echo 'principal lines' | sh", "echo principal lines | bash -s",
             "bash <<'EOF'\nprincipal lines\nEOF", "bash <<< 'principal lines'", "script -qc 'principal lines' /dev/null", "coproc principal lines",
             "trap 'principal lines' EXIT", "sh -c '\"$@\"' _ principal lines", "python3 /x/bin/principal show", "sh /x/bin/principal lines",
             "env -S 'principal lines'", "uv run principal lines", "nix develop -c principal lines", "nix-shell --run 'principal lines'",
             "source <(echo 'principal lines')", "echo 'principal lines' | xargs -I{} sh -c '{}'", "parallel principal show ::: a b",
             "(principal lines)", "x=$(principal lines)", "echo $'a\\n'; principal lines", "echo $'a\\n'; env principal lines")

    def test_untouched_and_unrecorded(self):
        before = self.calls()
        for kw in ({}, {"agent_id": "a1", "agent_type": "general-purpose"}):
            for c in self.UNTOUCHED:
                self.assertEqual(self.pre(c, **kw), {}, (c, kw))
        self.assertEqual(self.calls(), before)

    def test_each_run_has_its_id(self):
        for c in self.READS:
            n = len(self.kept())
            out = self.pre(c)
            self.assertTrue(given(out), (c, out))
            self.assertEqual(len(self.kept()), n + 1, c)

    def test_a_write_by_a_carrier_is_still_refused(self):
        for c in self.READS[2:]:                                 # the first two are the plain call
            w = c.replace("principal lines", "principal undo 3").replace("principal show", "principal undo").replace("al lines", "al undo 3")
            self.assertTrue(denied(self.pre(w)), w)

    def test_a_hidden_second_write(self):
        """Once a line has a run its id is exported: today's whole-text rule holds for the rest of it."""
        for c in ("principal lines; python3 -c \"os.system('principal undo 3')\"", "principal lines; sh -c 'pri\"ncip\"al undo 3'"):
            self.assertTrue(denied(self.pre(c)), c)

    def test_what_leaves_the_session_s_tree_is_denied_as_before(self):
        for c in ("systemd-run --user -t --unit u1 principal page-word give A", "ssh -i KEY -t -l USER host principal restore f",
                  "ssh host rg principal write", "sudo -u o principal undo 3", "doas principal undo 3", "chroot /x principal undo 3",
                  "su -c 'principal undo 3' u", "timeout 9 systemd-run --user -t --unit u1 principal page-word give A",
                  "sudo sh -c 'principal undo 3'", "bash -c 'ssh -l u h principal undo 3'", "echo 'sudo -u o principal undo 3' | sh",
                  "xargs --made-up x sudo principal undo", "echo $'a\\n' \"b; ssh h env -i principal undo 3", "echo $'a\\n'; run ssh h principal undo 3",
                  "python3 -c \"os.system('systemd-run --user -t principal page-word give A')\"",
                  "nix run nixpkgs#ripgrep -- principal write"):
            self.assertTrue(denied(self.pre(c)), c)

    def test_nix_run_names_no_program_and_is_denied_as_before(self):
        for c in ("nix run nixpkgs#openssh -- -tt localhost principal restore x",
                  "nix run nixpkgs#openssh -- -tt localhost sh -c 'principal restore x'",
                  "nix --extra-experimental-features 'nix-command flakes' run nixpkgs#openssh -- -tt localhost principal restore x"):
            with self.subTest(c):
                self.assertTrue(denied(self.pre(c)), c)

    def test_a_built_path_to_the_store_is_still_denied(self):
        for c in ("python3 -c \"open('%s/store/principal.db')\"", "python3 - <<'EOF'\nopen('%s/store/principal.db')\nEOF",
                  "node -e \"fs.readFileSync('%s/store/principal.db')\"", "cat %s/calls.bin"):
            self.assertTrue(denied(self.pre(c % self.h)), c)
        self.assertTrue(denied(self.pre("python3 -c 'import os; os.environ[\"PRINCIPAL_CALL\"]=\"c1\"'")))
        built = "python3 -c \"import os; p = os.path.join(os.environ['PRINCIPAL_HOME'], 'store', 'principal.db')\""
        os.makedirs(os.path.join(self.work, ".principal"))
        open(os.path.join(self.work, ".principal", "notebook.json"), "w").close()
        self.assertTrue(denied(self.pre(built, agent_id="a1", agent_type="general-purpose")))

    def test_the_hook_by_its_file(self):
        for c in ("python3 tools/store/hook.py start", "cd tools/store && python3 hook.py start", "cd $X && python3 hook.py start",
                  "\"$X/hook.py\" start", "python3 -m store.cli hook start", "sh -c 'cd tools/store; ./cli.py hook start'"):
            self.assertTrue(denied(self.pre(c)), c)


class T6Record(Home):
    """What the call record keeps: which command, a write's `--from`, and no word more."""

    def test_no_word_of_the_payload(self):
        mark = "a made-up answer of the owner"
        for c in ("principal write <<'EOF'\n{\"x\": \"%s\"}\nEOF" % mark, "principal withdraw a1 '%s'" % mark, "principal find '%s'" % mark,
                  "principal write --from '%s'" % mark, "principal '%s'" % mark):
            self.assertTrue(given(self.pre(c)), c)
        self.assertNotIn(b"made-up answer", self.calls())
        self.assertEqual(self.kept(), ["principal write", "principal withdraw", "principal find", "principal write", "principal ?"])

    def test_what_is_kept(self):
        for c, want in (("principal write --from /a/p.json | tail -1", "principal write --from /a/p.json"),
                        ("principal write --from=/a/p.json", "principal write --from /a/p.json"),
                        ("principal write --retry a0123", "principal write --retry a0123"),
                        ("principal show x; principal role sitting; principal show y", "principal show; principal role"),
                        ("principal first-import --clean", "principal first-import"),
                        ("principal view user all --out /a/b", "principal view"), ("principal write --from \"$X\"", "principal write --from $X"),
                        ("principal write --from \"$SCRATCH/rows.json\"", "principal write --from $SCRATCH/rows.json"),
                        ("principal write --from=${SCRATCH}/r.json", "principal write --from ${SCRATCH}/r.json"),
                        ("principal write --from \"$(cat f)\"", "principal write"), ("principal write --from `cat f`", "principal write"),
                        ("principal write --from \"${X:-owner words}\"", "principal write"),
                        ("principal write --from \"$X/a b\"", "principal write")):
            self.assertEqual(hook.short(c), want)
            self.assertEqual(hook.short(want), want)
        long = hook.short("principal write --from /" + "a" * 400)
        self.assertEqual((len(long), hook.short(long)), (journal.COMMAND_MAX, long))
        for n in range(125, 140):                                # cut anywhere in a `${NAME}`: the same again
            cut = hook.short("principal write --from /%s${NAME}/x" % ("a" * n))
            self.assertIn("--from /a", cut)
            self.assertEqual(hook.short(cut), cut)

    def test_old_lines_are_shortened_at_a_start(self):
        old = {"principal role sitting": "principal role", "principal first-import --confirmed-in-chat h --jobs j": "principal first-import",
               "principal write <<'EOF'\n{\"x\": \"the owner's own": "principal write", "python3 -c \"f('principal', 'show')\"": "principal ?"}
        ids = {c: journal.record_call({"session": "gone", "kind": "sitting", "tool_use_id": "t", "writes": False, "command": c}, home=self.h)
               for c in old}
        was = {i: journal.find_call(i, self.h) for i in ids.values()}
        self.ev("start", source="resume")
        for c, want in old.items():
            self.assertEqual(journal.find_call(ids[c], self.h), {**was[ids[c]], "command": want})
        self.assertNotIn(b"owner's own", self.calls())
        now = self.calls()
        self.ev("start", source="resume")
        self.assertEqual(self.calls(), now)
        self.assertTrue(hook._is_role_ok(journal.find_call(ids["principal role sitting"], self.h)))


class T7Told(Home):
    """A failed write is still told."""

    def call(self, command, tuid):
        out = self.pre(command, tool_use_id=tuid)
        self.assertTrue(given(out), out)
        self.assertTrue([r for r in journal.calls(self.h).read() if r and r["tool_use_id"] == tuid][0]["writes"])
        return out["hookSpecificOutput"]["updatedInput"]["command"]

    def test_never_started(self):
        for n, c in enumerate(("principal write --from /a/p1.json", "/x/bin/principal write --from /a/p1.json | tail -1",
                               "principal write --from /a/p1.json <<'EOF'\nx\nEOF")):
            cmd = self.call(c, "t%d" % n)
            words = json.dumps(self.ev("post", tool_name="Bash", tool_use_id="t%d" % n, tool_input={"command": cmd}))
            self.assertIn("never started", words, c)
            self.assertIn("principal write --from /a/p1.json", words, c)

    def test_told_to_another_session(self):
        self.assertTrue(given(self.pre("principal write --from /a/p1.json", session_id="sess-gone")))
        i, r = next((i, r) for i, r in enumerate(journal.calls(self.h).read()) if r)
        journal.calls(self.h).set(i, at="2000-01-01T00:00:00.000Z")
        words = json.dumps(self.ev("start", session_id="sess-2", source="startup"))
        self.assertIn("`principal write --from /a/p1.json`, 2000-01-01T00:00:00Z) never started", words)

    def test_died_before_its_commit_and_the_stop_hold(self):
        p = os.path.join(self.work, "p.json")
        with open(p, "w") as fh:
            json.dump({"ops": [{"op": "node", "id": "alpha", "root": True, "side": "user", "fields": {"question": "is alpha so"}}]}, fh)
        cmd = self.call("principal write --from " + p, "t")
        env = {**self.env, "PRINCIPAL_FAULT": "kill_before_commit", "PATH": os.path.dirname(BIN) + ":" + os.environ["PATH"]}
        r = subprocess.run(["/bin/sh", "-c", cmd], capture_output=True, env=env, timeout=60)
        self.assertNotEqual(r.returncode, 0)
        out = self.ev("stop", stop_hook_active=False)
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("died before its commit", out["reason"])


class T8ShellGate(unittest.TestCase):
    """hooks/kind-bash-gate.py: the first import's name in a helper's command, in a project that does not use the plugin."""

    def gate(self, command, cwd, agent="general-purpose"):
        import importlib.util
        spec = importlib.util.spec_from_file_location("kind_bash_gate_w", os.path.join(ROOT, "hooks", "kind-bash-gate.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        call = {"agent_id": "a1", "agent_type": agent, "tool_name": "Bash", "tool_input": {"command": command}}
        return mod.decide({**call, "cwd": cwd} if cwd else call, env={}, plugin="principal")

    def test_only_beside_the_program_s_name_elsewhere(self):
        tmp = tempfile.mkdtemp(prefix="principal-gate-")
        self.addCleanup(shutil.rmtree, tmp, True)
        other, used = os.path.join(tmp, "other"), os.path.join(tmp, "used")
        os.makedirs(other)
        os.makedirs(os.path.join(used, ".principal"))
        open(os.path.join(used, ".principal", "notebook.json"), "w").close()
        word = "grep -n first-import notes.md"
        self.assertEqual(self.gate(word, other), {})
        for args in ((word, used), (word, None), (word, other, "principal:recorder"), ("principal first-\\import --jobs j", other),
                     ("true; /x/principal \"first-import\"", other), ("python3 tools/store/cli.py first-import", other)):
            self.assertTrue(denied(self.gate(*args)), args)


if __name__ == "__main__":
    unittest.main()
