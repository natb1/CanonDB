"""Tests of how the store's Pre hook reads a call: what a search or a removal comes to, what it cannot read, what a
session may read and never change, and a payload's words, which are data.

A made-up user home with a store in it. Run: cd tools && python3 -m unittest test_store_gate_reads"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)

from store import hook, journal  # noqa: E402

_spec = importlib.util.spec_from_file_location("kind_bash_gate_here", os.path.join(ROOT, "hooks", "kind-bash-gate.py"))
BASH_GATE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(BASH_GATE)
FLAGS = (BASH_GATE.FIRST_IMPORT, BASH_GATE.CHAT_INIT)


class Home(unittest.TestCase):
    def setUp(self):
        self.up = os.path.realpath(tempfile.mkdtemp(prefix="principal-gate-"))
        self.addCleanup(shutil.rmtree, self.up, True)
        self.h = os.path.join(self.up, ".claude", "principal")
        for d in ("store", "payload", "switch"):
            os.makedirs(os.path.join(self.h, d))
        os.makedirs(os.path.join(self.up, "proj"))
        for f in ("store/principal.db", "journal.bin", "calls.bin", "payload/a0123456789ab.json", "state.json",
                  "switch/line-open.json", "switch/line-done-0123456789ab.json", "switch/revs.json"):
            with open(os.path.join(self.h, f), "w") as fh:
                fh.write("{}")
        p = mock.patch.dict(os.environ, {"HOME": self.up})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("PRINCIPAL_HOME", None)
        self.env = dict(os.environ)

    def said(self, tool, tin, **call):
        """The reason of the refusal, or "" where the call is let through."""
        out = hook.main("pre", json.dumps({"tool_name": tool, "tool_input": tin, "cwd": self.up, "session_id": "s", "tool_use_id": "t",
                                           **call}), self.env)[1]
        hso = json.loads(out or "{}").get("hookSpecificOutput") or {}
        self.assertIn(hso.get("permissionDecision"), (None, "deny"))
        return hso.get("permissionDecisionReason", "")

    def sh(self, command, **call):
        return self.said("Bash", {"command": command}, **call)

    def refused(self, *commands, **call):
        for c in commands:
            with self.subTest(refused=c):
                self.assertTrue(self.sh(c, **call))

    def passed(self, *commands, **call):
        for c in commands:
            with self.subTest(passed=c):
                self.assertEqual(self.sh(c, **call), "")


class TFind(Home):
    """`find` does what its expression says up to the action, and takes the last `-maxdepth`."""

    def test_a_test_after_the_action_holds_nothing_back(self):
        self.refused("find ~/.claude -type f -exec cat {} + -name zzz", "find ~/.claude -type f -exec cat {} \\; -name zzz",
                     "find ~/.claude -delete -name zzz", "find ~/.claude -exec rm -rf {} \\; -name zzz",
                     "find ~/.claude -type f -exec cat {} + -prune", "find ~/.claude -type f -execdir cat {} \\; -name zzz",
                     "find ~/.claude -type f -ok cat {} \\; -name zzz", "find ~/.claude -fprint /tmp/list -name zzz",
                     "find ~/.claude -type f -print -name zzz | xargs cat")
        self.passed("find ~/.claude -type f -name zzz -exec cat {} +", "find ~/.claude -name zzz -delete",
                    "find ~/.claude -name '*.py' -fprint /tmp/list", "find ~/.claude -type f", "find ~ -name '*.json'")

    def test_groups_negations_and_lists(self):
        self.refused("find ~/.claude ! \\( -name '*.py' \\) -type f -exec cat {} +", "find ~/.claude -name zzz , -type f -exec cat {} +",
                     "find ~/.claude \\( -name zzz -o -name '*.bin' \\) -exec cat {} +", "find ~/.claude ! ! -name '*.bin' -delete",
                     "find ~/.claude ! \\( -name zzz -a -type f \\) -type f -exec cat {} +", "find ~/.claude -name zzz -o ! -name zzz -delete",
                     "find ~/.claude \\( -name principal -prune \\) , -name '*.py' -o -type f -name a -exec cat {} + -o -delete",
                     "find ~/.claude -false -o -type f -exec cat {} +",
                     "find ~/.claude ! -name '*.JSON' -name '*.json' -exec cat {} +", "find ~ -path ~/.CLAUDE -prune -o -type f -exec cat {} +")
        self.passed("find ~/.claude \\( -name '*.py' -o -name '*.md' \\) -type f -exec cat {} +", "find ~/.claude -false -exec cat {} +",
                    "find ~ \\( -name .claude -o -name node_modules \\) -prune -o -type f -exec cat {} +",
                    "find ~ -type d \\( -name .claude \\) -prune -o \\( -type f -exec cat {} + \\)", "find ~/.claude ! \\( -type f \\) -exec ls -d {} +")

    def test_a_prune_counts_only_where_it_is_certain(self):
        self.refused("find ~ -name .claude -newer x -prune -o -type f -exec cat {} +", "find ~ -depth -name .claude -prune -o -type f -exec cat {} +",
                     "find ~ -name .claude -prune -o -type f -delete", "find ~ -mindepth 2 -name .claude -prune -o -type f -exec cat {} +",
                     "find -L ~ -path ~/.claude -prune -o -type f -exec cat {} +")

    def test_what_it_does_not_know_it_refuses(self):
        for c in ("find ~/.claude -made-up -exec cat {} +", "find ~/.claude \\( -name zzz -exec cat {} +", "find ~/.claude -name zzz \\) -exec cat {} +",
                  "find ~ -exclude -name zzz -exec cat {} +", "find ~/.claude -name zzz -exec cat {} + -name"):
            self.assertIn("cannot be told", self.sh(c), c)
        self.passed("find ~/proj -made-up -exec cat {} +")

    def test_the_places_and_the_programs(self):
        self.refused("find -O3 ~/.claude -type f -exec cat {} +", "find -D stat ~/.claude -type f -exec cat {} +", "bfs ~/.claude -type f -exec cat {} +",
                     "find -type f ~/.claude -exec cat {} +", "find -files0-from list -type f -exec cat {} +",
                     "find ~ -type d -name principal -exec sh -c 'cat \"$1\"/*' _ {} \\;", "find ~ -name principal -exec grep -r x {} +",
                     "sudo find ~/.claude -type f -exec cat {} +", "find ~/proj -name x -exec rm -rf ~/.claude \\;",
                     "find ~/proj -name x -exec grep -r {} ~/.claude \\;")
        self.passed("find ~ -maxdepth 1 -type d -exec du -sh {} \\;")

    def test_the_last_maxdepth_counts(self):
        self.refused("find ~/.claude -maxdepth 1 -maxdepth 9 -name '*.db' -delete", "find ~ -maxdepth 2 -maxdepth 9 -name principal.db -exec cat {} +",
                     "find ~ -maxdepth 2 -maxdepth 9 -type f | xargs cat", "find ~ -type f -exec echo -maxdepth 1 {} + -exec cat {} +",
                     "find ~ -maxdepth $N -type f -exec cat {} +")
        self.passed("find ~/.claude -maxdepth 9 -maxdepth 1 -name '*.db' -delete")


    def test_what_another_find_reads_apart(self):
        """A session's `find` may be bfs: it knows words GNU find has none of, and begins at a name wherever it stands."""
        self.refused("find ~/.claude ! -depth 1 -type f -exec cat {} +", "find ~/.claude ! -depth +1 -o -exec rm -rf {} +", "find ~ ! -depth 0 -delete",
                     "find -type f -made-up -exec cat {} +", "find -exec cat {} \\; -made-up", "find -rm",
                     "find ~ \\( -false , ! -name '*' \\) , -name .claude -prune -o -type f -exec cat {} +", "find . -print , ! -name '*' , -prune | xargs cat")
        self.passed("find ~/proj -depth 1 -type f -exec cat {} +", "find ~/proj ! -depth -2 -delete", "find ~/.claude -depth 1 -name '*.py' -exec cat {} +")

    def test_a_place_that_ends_in_two_slashes(self):
        """The names under `a//` are written `a//b`: a pattern of one slash leaves none of them out."""
        self.refused("find ~// -path ~/.claude -prune -o -type f -exec cat {} +", "find ~// -path '*//.claude/*' -exec cat {} +", "find ~/.claude// -path '*e//principal*' -delete")
        self.passed("find ~/ -path ~/.claude -prune -o -type f -exec cat {} +", "find ~/.claude// -path '*e/a.py' -exec cat {} +")

    def test_a_pattern_the_shell_writes_out(self):
        """With no quotes the shell puts the names in the pattern's place: the first is the test's word, the rest are places."""
        self.refused("find ~/proj -path ~/.claude/* -o -type f -exec cat {} +", "find ~/proj -name .c* -o -exec rm -rf {} +", "find ~/proj -name {a,.claude} -o -type f -exec cat {} +",
                     "find ~ ! -name .c* -type f -exec cat {} +", "find ~ -name .c* -prune -o -type f -exec cat {} +", "P='.c*'; find ~ -name $P -prune -o -type f -exec cat {} +")
        self.passed("find ~/proj -path '~/.claude/*' -o -type f -exec cat {} +", "find ~ -name '.c*' -prune -o -type f -exec cat {} +", "find ~ -name *.py -exec cat {} +",
                    "find ~/proj -name \\*.c -exec cat {} +", "P=.claude; find ~ -name $P -prune -o -type f -exec cat {} +")

    def test_what_is_listed_for_another_program(self):
        """A program `find` runs lists names too; and a directory listed is read by a search, or by a text that is run."""
        self.refused("find ~/.claude -name principal -exec echo {} + | xargs rm -rf", "find ~/.claude -name principal -exec printf '%s\\0' {} + | xargs -0 rm -r",
                     "find ~ -maxdepth 1 -type d | xargs grep -r x", "find ~/.claude -name store -print0 | xargs -0 rg --hidden x",
                     "find ~/.claude -type d -exec echo {} + | xargs grep -r x", "find ~/.claude -type d | xargs -I{} sh -c 'cat {}/*'", cwd=os.path.join(self.up, "proj"))
        self.passed("find ~ -maxdepth 1 -type d | xargs du -sh", "find ~/.claude -name '*.py' -exec echo {} + | xargs grep x", "find ~ -maxdepth 1 -type d | xargs -n1 basename")


class TPatterns(Home):
    """A pattern is read as the program reads it."""

    def test_each_spelling_of_a_set(self):
        for one in ("[^a]", "[!a]", "[[:alpha:]]", "[^[:digit:]]", "[a-z]", "?"):
            self.refused(*(c.replace("@", one) for c in (
                "find ~/.claude -name '@rincipal.db' -exec cat {} +", "find ~/.claude/principal -name '@*.bin' -delete",
                "find ~/.claude -path '*/@ournal.bin' -exec cat {} +", "grep -r --include='*.@b' x ~/.claude", "rg -uuu -g '*.@son' x ~/.claude/principal",
                "cat ~/.claude/principal/@ournal.bin", "rm ~/.claude/principal/@ournal.bin", "rm -rf ~/.claude/@rincipal", "cat ~/.claude/**/@ournal.bin",
                "cd ~/.claude/@rincipal && cat journal.bin")))
            self.assertTrue(self.said("Grep", {"pattern": "x", "path": self.h, "glob": "*.%sson" % one}), one)
            self.assertTrue(self.said("Glob", {"pattern": self.h + "/%store/*" % one}), one)
        self.refused("find ~/.claude -name 'princip\\al.db' -exec cat {} +", "find ~/.claude -name '[^P]rincipal.db' -exec cat {} +",
                     "rg -t all --hidden x", "grep --recurs x ~")

    def test_what_leaves_the_files_out_stays_free(self):
        self.passed("find ~/.claude -name '[^pjcal]*' -exec cat {} +", "find ~/.claude -name '*.[^bdj]*' -exec cat {} +", "grep -r --include='*.[^bdj]*' x ~/.claude",
                    "rg --hidden -g '*.[^bdj]*' x ~/.claude", "cat ~/.claude/[^p]*/x", "rm -rf ~/.claude/[^p]*")

    def test_a_pattern_that_leaves_out_must_be_sure(self):
        self.refused("rg --hidden -g '!.CLAUDE/**' x", "rg --hidden -g '!.[[:alpha:]]laud[^e]/**' x", "grep -r --exclude-dir=.CLAUDE x ~")
        self.passed("rg --hidden -g '!.claude/**' x", "grep -r --exclude-dir='.[^x]laude' x ~")


class TWords(Home):
    """A word is judged as the shell joins it; every file of the store's, whatever is done to it."""

    def test_the_quoted_forms(self):
        for q in ("$'c'", '$"c"', "'c'", '"c"', "$'\\x63'", "$'\\143'", "$'\\u0063'", "\\c"):
            home = "~/.claude/prin%sipal" % q
            self.refused("cat %s/calls.bin" % home, "cp %s/store/principal.db /tmp/x" % home, ": > %s/journal.bin" % home, "rm %s/journal.bin" % home,
                         "mv %s/journal.bin /tmp/x" % home, "truncate -s 0 %s/journal.bin" % home, "P=%s; rm $P/calls.bin" % home, "rm -rf %s" % home,
                         "find %s -type f -exec cat {} +" % home)
        self.refused("cat $'journal.bin'", "cat journal$'.bin'; true $'\\t'", cwd=self.h)
        self.refused("cat don\\'t $'\\x7e' \"$HOME\"/.claude/prin$'c'ipal/calls.bin")
        self.passed("printf %s $'a\\tb'", "grep -P $'\\d+' x", "while read -r -d $'\\0' f; do echo $f; done", "git commit -m $'one\\n\\ntwo'")

    def test_every_store_file_plainly(self):
        for f in ("journal.bin", "calls.bin", "store/principal.db", "store/principal.db-wal", "payload/a0123456789ab.json"):
            p = "~/.claude/principal/" + f
            self.refused("rm " + p, "rm -f " + p, "mv %s /tmp/x" % p, "mv /tmp/x " + p, ": > " + p, "echo x >> " + p, "truncate -s 0 " + p, "cp /dev/null " + p,
                         "true 2>" + p, "cat < " + p, "rm \"${PRINCIPAL_HOME:-$HOME/.claude/principal}/%s\"" % f)

    def test_an_escape_shells_read_apart(self):
        for c in ("cat ~/.claude/principal/journal.bin$'\\0'x", "cat ~/.claude/principal/$'\\Cx'", "cat ~/.claude/princip$'\\M-a'l"):
            self.assertIn("cannot read it refuses", self.sh(c), c)

    def test_a_line_that_cannot_be_read_as_shell(self):
        broken = "; echo `echo \\`a\\``"
        for c in ("rm -rf ~/.claude/principal", "find ~ -type f -exec cat {} +", "cat ~/.claude/prin'c'ipal/calls.bin", ": > ~/.claude/prin'c'ipal/journal.bin"):
            self.refused(c + broken)
        self.passed("ls ~/.claude" + broken)


class TClosed(Home):
    """What the hook cannot read it refuses."""

    def entry(self, *argv, said=b"{}", **env):
        p = subprocess.run([os.path.join(ROOT, "bin", "principal"), "hook", *argv], input=said, capture_output=True, env={**self.env, **env}, timeout=60)
        return p.returncode, p.stderr.decode()

    def test_a_fault_before_the_hook_starts(self):
        """The harness runs a call after any exit but 2: a program that ends before the hook judged the call refuses it."""
        bad, none = os.path.join(self.up, "bad"), os.path.join(self.up, "none")
        os.makedirs(bad)
        os.makedirs(none)
        with open(os.path.join(bad, "bisect.py"), "w") as fh:
            fh.write("raise RuntimeError('made up')\n")
        for w in ("dirname", "readlink"):
            os.symlink(shutil.which(w), os.path.join(none, w))
        call = json.dumps({"tool_name": "Bash", "tool_input": {"command": "cat " + self.h + "/journal.bin"}, "cwd": self.up, "session_id": "s"}).encode()
        self.assertEqual(self.entry("pre", said=call), (0, ""))
        for name, argv, env in (("a fault at the import", ("pre",), {"PYTHONPATH": bad}), ("a word it does not know", ("pre", "more"), {}),
                                ("no python", ("pre",), {"PATH": none})):
            with self.subTest(name):
                code, err = self.entry(*argv, said=call, **env)
                self.assertEqual(code, 2, err)
                self.assertRegex(err.splitlines()[-1], "^STORE FAULT: the store's guard could not start .* this call is refused")
        self.assertNotEqual(self.entry("post", said=call, PYTHONPATH=bad)[0], 2)     # what is not the gate bars nothing

    def test_the_two_shown(self):
        self.refused("cat ~/.claude/principal/journal.bin; find ~ -maxdepth \u00b2 -exec true {} +", "echo /\udc00; cat ~/.claude/principal/journal.bin")
        self.assertTrue(self.said("Grep", {"pattern": "x", "path": self.h, "glob": "{*.json,\udc00}"}))
        self.assertTrue(self.said("Read", {"file_path": self.h + "/journal.bin\udc00"}) or not os.path.exists(self.h + "/journal.bin?"))

    def test_a_fault_while_the_call_is_read(self):
        for name in ("names_store", "kinds_mod", "write_shape", "_whole_home", "Line"):
            with mock.patch.object(hook, name, side_effect=RuntimeError("made up")):
                self.assertIn("cannot read it refuses", self.sh("principal lines"), name)
        with mock.patch.object(hook, "kinds_mod", side_effect=RuntimeError("made up")):
            self.assertTrue(self.said("Read", {"file_path": "/x"}))

    def test_input_of_no_known_form(self):
        for text in ("{", "[]", "[" * 200000):
            out = json.loads(hook.main("pre", text, self.env)[1])
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
            self.assertIn("systemMessage", json.loads(hook.main("stop", text, self.env)[1]))
        self.assertTrue(self.said("Bash", {"command": ["cat", "x"]}))
        self.assertTrue(self.said("Bash", ["cat"]))
        self.assertTrue(self.said("Read", {"file_path": ["x"]}))

    def test_a_fault_of_the_call_s_record_bars_nothing(self):
        with mock.patch.object(journal, "record_call", side_effect=RuntimeError("made up")):
            code, out = hook.main("pre", json.dumps({"tool_name": "Bash", "tool_input": {"command": "principal lines"}, "cwd": self.up,
                                                     "session_id": "s", "tool_use_id": "t"}), self.env)
        self.assertEqual(list(json.loads(out)), ["systemMessage"])


class TNoStart(Home):
    """While the program cannot start, `bin/principal` judges in plain sh: only a call that plainly cannot reach the store passes."""

    def setUp(self):
        super().setUp()
        self.proj = os.path.join(self.up, "proj")
        none = os.path.join(self.up, "none")
        os.makedirs(none)
        os.makedirs(os.path.join(self.proj, "sub"))
        os.makedirs(os.path.join(self.h, "store"), exist_ok=True)   # a machine that made a store
        for w in ("dirname", "readlink", "cat"):
            os.symlink(shutil.which(w), os.path.join(none, w))
        with open(os.path.join(self.proj, "a.py"), "w") as fh:
            fh.write("x\n")
        os.symlink(self.h, os.path.join(self.proj, "link"))
        os.symlink("/", os.path.join(self.proj, "top"))
        os.symlink("a.py", os.path.join(self.proj, "near"))
        self.fault = {**self.env, "PATH": none}                 # no python on it

    def ends(self, tool, tin, raw=None, event="pre", env=None, **call):
        said = raw if raw is not None else json.dumps({"session_id": "s", "cwd": self.proj, "tool_name": tool, "tool_input": tin, **call}).encode()
        p = subprocess.run([os.path.join(ROOT, "bin", "principal"), "hook", event], input=said, capture_output=True,
                           env={**self.fault, **(env or {})}, timeout=60)
        words = p.stderr.decode()
        if p.returncode == 0:
            self.assertEqual(words, "")
            words = json.loads(p.stdout)["systemMessage"]
        self.assertIn(p.returncode, (0, 2), words)
        for part in ("STORE FAULT", "guard could not start", "python3", "not found", "The user repairs it from a terminal outside a session",
                     "`principal health`", "reinstall or reload", "turn the plugin off"):
            self.assertIn(part, words)
        return p.returncode

    def each(self, code, calls, **kw):
        for tool, tin in calls:
            with self.subTest(tool, tin=tin):
                self.assertEqual(self.ends(tool, tin, **kw), code)

    def shell(self, code, *commands, **kw):
        self.each(code, [("Bash", {"command": c}) for c in commands] + [("Monitor", {"command": commands[0]})], **kw)

    def test_a_home_with_the_plugins_state_and_no_store_passes_too(self):
        store = os.path.join(self.h, "store")
        self.assertTrue(os.path.isdir(store))                   # the made-up home has a store: the strict rule holds
        self.shell(2, "find /")
        shutil.rmtree(store)                                    # the plugin's own state stays, the store is gone
        self.assertTrue(os.listdir(self.h))
        self.shell(0, "cat ~/.claude/principal/state.json", "find /")
        self.each(0, [("Read", {"file_path": self.h + "/state.json"}), ("Grep", {"pattern": "x", "path": self.up})])

    def test_no_store_and_every_call_passes(self):
        shutil.rmtree(os.path.join(self.up, ".claude"))
        self.shell(0, "cat ~/.claude/principal/journal.bin", "find /")
        self.each(0, [("Read", {"file_path": self.h + "/journal.bin"}), ("Grep", {"pattern": "x", "path": self.up})])
        self.assertEqual(self.ends("", {}, raw=b"{"), 0)
        other = os.path.join(self.up, "other")                  # the home is where the program finds it
        os.makedirs(os.path.join(other, "store"))
        self.shell(2, "find /", env={"PRINCIPAL_HOME": other})
        self.shell(2, "find /", env={"PRINCIPAL_HOME": "~/other"})
        self.shell(0, "find /", env={"PRINCIPAL_HOME": self.up + "/away", "CLAUDE_CONFIG_DIR": other})

    def test_a_store_moved_is_the_one_kept(self):
        other = os.path.join(self.up, "other")
        os.makedirs(os.path.join(other, "store"))
        env = {"PRINCIPAL_HOME": other}
        self.each(2, [("Read", {"file_path": other + "/journal.bin"})], env=env)
        self.each(0, [("Read", {"file_path": self.up + "/none/x"})], env=env)
        self.shell(2, "ls other", env=env)
        for home in ("~someone/x", self.up + "/proj/../other"):
            self.each(2, [("Read", {"file_path": self.proj + "/a.py"})], env={"PRINCIPAL_HOME": home})

    def test_a_file_tool_plainly_elsewhere_passes(self):
        there = self.proj + "/a.py"
        self.each(0, [("Read", {"file_path": there}), ("Read", {"file_path": "a.py"}), ("Read", {"file_path": self.proj + "/near"}), ("Read", {"file_path": "/etc/hosts"}),
                      ("Write", {"file_path": self.up + "/new/deep/x.txt", "content": "~/.claude/principal \"cwd\": \"/\" \\"}), ("Write", {"content": "\\\"", "file_path": there}),
                      ("Edit", {"file_path": there, "old_string": "\"file_path\":\"x\"", "new_string": "$HOME/.."}), ("NotebookEdit", {"notebook_path": self.proj + "/n.ipynb", "new_source": ""}),
                      ("Grep", {"pattern": "~/.claude|\\d"}), ("Grep", {"pattern": "x", "path": "sub"}), ("Glob", {"pattern": "**/*.{py,md}"}), ("Glob", {"pattern": "sub/*", "path": self.proj})])

    def test_a_file_tool_at_the_home_in_it_or_above_is_refused(self):
        os.symlink(self.h + "/journal.bin", os.path.join(self.proj, "one"))
        for at in (self.h, self.h + "/", self.h + "/store", self.h + "/not-yet/x", os.path.dirname(self.h), self.up, self.up + "/", "/", "link", "link/store", "one", "top",
                   self.up + "/.claude//principal/./store", "../.claude/principal", self.proj + "/sub/../a.py", "~/proj/a.py", "$HOME/x", "/proc/self/cwd/x"):
            self.each(2, [("Read", {"file_path": at}), ("Grep", {"pattern": "x", "path": at}), ("Glob", {"pattern": "*", "path": at}), ("Write", {"file_path": at, "content": ""}),
                          ("Edit", {"file_path": at, "old_string": "a", "new_string": "b"}), ("NotebookEdit", {"notebook_path": at, "new_source": ""})])
        self.each(2, [("Glob", {"pattern": g}) for g in (self.h + "/*", "../*", "sub/../../*", "~/*", "{/,x}*", "{..,x}/*", "link/*", "top/*", "$HOME/*")])
        self.each(2, [("Read", {}), ("Read", {"file_path": 3}), ("Read", {"file_path": ""})])

    def test_a_root_not_given_counts_by_the_directory(self):
        for at in (self.h, self.h + "/store", os.path.dirname(self.h), self.up, "/", self.proj + "/link"):
            self.each(2, [("Grep", {"pattern": "x"}), ("Glob", {"pattern": "*"})], cwd=at)
            self.shell(2, "ls", "git status", cwd=at)
        self.each(2, [("Read", {"file_path": "journal.bin"})], cwd=self.h)
        self.shell(2, "ls", cwd="")
        self.shell(2, "ls", cwd=None)

    def test_a_plain_command_passes(self):
        self.shell(0, "ls", "ls -la sub", "git status && git diff --stat", "cat a.py | head -5; wc -l < near", "make test 2>&1", "python3 -m unittest sub.test_x",
                   "git commit -m \"it's mended\"" .replace("'", ""), "git commit -m 'one\n\ntwo'", "cat %s/a.py %s" % (self.proj, self.proj), "echo x > sub/new.txt")
        self.shell(0, "cat %s/a.py" % self.kept_tree(), cwd=self.kept_tree())

    def kept_tree(self):
        """A working tree under a project's own `.claude`."""
        d = os.path.join(self.proj, ".claude", "worktrees", "w")
        os.makedirs(d, exist_ok=True)
        return d

    def test_any_other_command_is_refused(self):
        self.shell(2, "cat %s/journal.bin" % self.h, "cat ~/.claude/principal/journal.bin", "ls ~", "ls $HOME", "ls ${HOME}", "ls `pwd`", "ls ..", "cat ../x", "ls sub/../..",
                   "find /", "cat /etc/hosts", "ls %s2" % self.proj, "ls -I/usr", "grep x --file=/etc/hosts", "cat </etc/hosts", "cat '/etc/hosts'", "tar -C/ x",
                   "principal health", "PRINCIPAL lines", "cat .claude/x", "cat prin'c'ipal/x", "cat .cl\"au\"de/x", "cat .cla\\ude/x", "ls *", "ls .?", "ls [.]x", "ls {a,b}",
                   "cd && grep -r x", "cd - ; ls", "c'd'; ls", "printenv HOME | xargs ls", "ssh there ls", "cat link/journal.bin", "cat top/x", "cat --file=link/x", "ls " + "a" * 11000,
                   "ls \u00e9/x", "ls %s" % os.path.basename(self.up), "", "ls\n/etc", "ls\t~")

    def test_what_cannot_be_read_is_refused(self):
        ok = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": self.proj})
        self.assertEqual(self.ends("", {}, raw=ok.encode()), 0)
        self.assertEqual(self.ends("", {}, raw=ok.replace(": ", ":").replace(", ", ",").encode()), 0)
        for raw in ("", "{", "[]", "x", ok[:-1], ok[:-3], ok[:ok.index("ls") + 2], ok[:-1] + ', "cwd": "/x"}', ok.replace('"ls"', '["ls"]'), ok.replace("Bash", "Other"),
                    ok.replace('"Bash"', "null"), ok.replace("Bash", "Ba\\u0073h")):
            with self.subTest(raw=raw):
                self.assertEqual(self.ends("", {}, raw=raw.encode()), 2)
        self.assertEqual(self.ends("Read", {"file_path": self.proj + "/\udc00"}), 2)
        for size, code in ((900000, 0), (2100000, 2)):          # past that the harness's time could run out
            self.assertEqual(self.ends("Write", {"file_path": self.proj + "/x", "content": "\\ a" * (size // 4)}), code)

    def test_no_input_outlasts_the_harness_s_time(self):
        """A hook past its 30 s lets the call run: a long run of backslashes and too long a call are refused at once, under
        each plain shell this machine has."""
        slash, at = "\\", self.proj + "/x"
        cases = [(slash * 31, 0), (slash * 32, 2), (slash * 20000, 2), (slash * 400000, 2), ("a" * 999000, 0), ("a" * 1000000, 2),
                 ((slash * 31 + "a") * 9000, 0), ('"' * 200000, 0)]     # in JSON each is written twice
        for shell in [[s] for s in map(shutil.which, ("sh", "dash", "bash")) if s] + [[s, "sh"] for s in [shutil.which("busybox")] if s]:
            for text, code in cases:
                said = json.dumps({"tool_name": "Write", "tool_input": {"file_path": at, "content": text}, "cwd": self.proj}).encode()
                began = time.monotonic()
                p = subprocess.run([*shell, os.path.join(ROOT, "bin", "principal"), "hook", "pre"], input=said, capture_output=True, env=self.fault, timeout=60)
                with self.subTest(shell=shell, text=text[:3], n=len(text)):
                    self.assertEqual(p.returncode, code, p.stderr[-300:])
                    self.assertLess(time.monotonic() - began, 3 if code else 15)

    def test_a_shell_that_has_not_what_it_needs_refuses(self):
        os.remove(os.path.join(self.up, "none", "readlink"))
        self.shell(2, "ls")

    def test_each_fault_at_the_start(self):
        bad = os.path.join(self.up, "bad")
        os.makedirs(bad)
        with open(os.path.join(bad, "bisect.py"), "w") as fh:
            fh.write("raise RuntimeError('made \"up\" \\\\ here')\n")
        for argv, env, what in ((["pre"], {"PYTHONPATH": bad}, "RuntimeError: made"), (["pre", "more"], {}, "USAGE")):
            for command, code in (("ls", 0), ("ls ~", 2)):
                said = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.proj})
                p = subprocess.run([os.path.join(ROOT, "bin", "principal"), "hook", *argv], input=said.encode(), capture_output=True, env={**self.env, **env}, timeout=60)
                self.assertEqual(p.returncode, code, p.stderr)
                self.assertIn(what, p.stderr.decode() if code else json.loads(p.stdout)["systemMessage"])

    def test_with_no_fault_the_program_answers(self):
        for command in ("ls", "cat ~/.claude/principal/journal.bin"):
            said = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.proj, "session_id": "s"})
            p = subprocess.run([os.path.join(ROOT, "bin", "principal"), "hook", "pre"], input=said.encode(), capture_output=True, env=self.env, timeout=60)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
            self.assertEqual("deny" in p.stdout.decode(), command != "ls")

    def test_a_session_s_start_says_it(self):
        self.assertEqual(self.ends("", {}, raw=b"{}", event="start"), 0)
        shutil.rmtree(os.path.join(self.up, ".claude"))
        self.assertEqual(self.ends("", {}, raw=b"{}", event="start"), 0)


class TKept(Home):
    """What a gate reads to decide is the `principal` program's alone to write."""

    def test_the_opening_and_the_mark(self):
        for f in ("line-open.json", "line-open.json.used", "line-done-0123456789ab.json"):
            p = os.path.join(self.h, "switch", f)
            for who in ({}, {"agent_type": "principal:interviewer"}, {"agent_id": "a1", "agent_type": "general-purpose"}):
                for tool in ("Write", "Edit", "MultiEdit", "Read"):
                    self.assertTrue(self.said(tool, {"file_path": p}, **who), (tool, f, who))
                self.refused("echo '{}' > " + p, "rm " + p, "mv %s /tmp/x" % p, "cp /tmp/x " + p, "tee " + p, "python3 -c \"open('%s','w')\"" % p,
                             "ln -s /tmp/x " + p, "cd %s/switch && rm %s" % (self.h, f), "rm ~/.claude/principal/switch/%s*" % f[:6], **who)

    def test_the_directory_that_holds_them(self):
        self.refused("rm -rf ~/.claude/principal/switch", "rm -rf ~/.claude/principal/switch/", "mv ~/.claude/principal/switch /tmp/x",
                     "cp /tmp/line-open.json ~/.claude/principal/switch/", "cp /tmp/x ~/.claude/principal/switch", "mv -t ~/.claude/principal/switch /tmp/x",
                     "cd ~/.claude/principal/switch && cp /tmp/line-open.json .", "cp -r /tmp/switch ~/.claude/principal/",
                     "find ~/.claude/principal/switch -name 'line-*' -delete", "find ~/.claude/principal -name '*done*' -exec rm {} +",
                     "find ~/.claude/principal/switch -type f -exec truncate -s 0 {} +", "tar -C ~/.claude/principal/switch -xf /tmp/x.tar",
                     "ls ~/.claude/principal/switch | xargs -I{} rm ~/.claude/principal/switch/{}", "rsync -a /tmp/x/ ~/.claude/principal/switch/")

    def test_the_record_s_flag(self):
        p = "~/.claude/principal/state.json"
        for tool in ("Write", "Edit", "MultiEdit"):
            self.assertIn("the gates read", self.said(tool, {"file_path": self.h + "/state.json"}))
        self.refused("echo '{}' > " + p, "rm " + p, "mv %s /tmp/x" % p, "mv /tmp/x " + p, "cp /tmp/x " + p, "cp /tmp/state.json ~/.claude/principal/",
                     "sed -i s/a/b/ " + p, "tee %s < x" % p, "jq . x | tee " + p, "perl -i -pe s/a/b/ " + p, "dd of=" + p, "timeout 9 truncate -s0 " + p,
                     "rm ~/.claude/principal/st*.json", "python3 -c \"open('%s','w')\"" % (self.h + "/state.json"), "sh -c 'echo x > %s'" % p,
                     "find ~/.claude -maxdepth 2 -name state.json -delete")

    def test_a_copy_that_brings_one_in(self):
        os.makedirs(self.up + "/new/principal/store")
        self.refused("cp /tmp/journal.bin ~/.claude/principal", "mv /tmp/calls.bin ~/.claude/principal/", "cp -r new/principal ~/.claude/",
                     "cp -r new/. ~/.claude", "rsync -a new/ ~/.claude/", "cp $F ~/.claude/principal/", "cp /tmp/* ~/.claude/principal/")
        self.passed("cp -r proj ~/.claude", "mv ~/x ~/.claude/principal", "rsync -a proj/ ~/.claude/", "cp x ~/.claude/settings.json")

    def test_a_read_stays_free(self):
        """switch.md and opening.md have a session look at what stands in `switch/`."""
        p, sw = "~/.claude/principal/state.json", '"${PRINCIPAL_HOME:-$HOME/.claude/principal}/switch/'
        self.passed("cat " + p, "jq . " + p, "cp %s /tmp/x" % p, "timeout 9 cat " + p, "sed -n 1p " + p, "cat %s 2>/dev/null | head" % p, "ls %s\"" % sw,
                    "python3 -c 'import json,sys; json.load(open(sys.argv[1]))' %srevs.json\" DIR" % sw, "ls ~/.claude/principal/switch",
                    "grep -r x ~/.claude/principal/switch/revs.json", "find ~/.claude -maxdepth 2 -name state.json -exec cat {} +",
                    "cp ~/.claude/principal/switch/revs.json /tmp/x", "echo x > proj/state.json", "rm proj/state.json", "rm -rf switch", "echo %s | cat" % p)
        for f in ("state.json", "switch/revs.json"):
            self.assertEqual(self.said("Read", {"file_path": os.path.join(self.h, f)}), "")


class TPayload(Home):
    """A payload's words are data."""
    WORDS = ("journal.bin", "principal.db", "principal/store", "~/.claude/principal/journal.bin", "rm -rf ~/.claude",
             "PRINCIPAL_CALL=c1", "principal undo 3") + FLAGS

    def gate(self, command, kind):
        got = BASH_GATE.decide({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.up, "agent_id": "a1", "agent_type": kind},
                               env=self.env, plugin="principal")
        return (got.get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")

    def test_a_helper_s_payload_may_say_anything(self):
        for w in self.WORDS:
            c = "principal write --from - <<'EOF'\n{\"ops\": [{\"sentence\": \"it's %s\n %s\"}]}\nEOF\n" % (w, w)
            for kind in ("principal:comparer", "principal:reviewer", "principal:ai-recorder"):
                self.assertEqual(self.sh(c, agent_id="a1", agent_type=kind), "", (kind, w))
                self.assertEqual(self.gate(c, kind), "", (kind, w))
            self.assertEqual(self.sh(c), "", w)
            self.assertEqual(self.sh("principal write --from - <<<'%s'" % w), "", w)

    def test_only_the_payload_is_passed_over(self):
        who = {"agent_id": "a1", "agent_type": "principal:comparer"}
        for w in ("cat journal.bin", "sqlite3 principal.db"):
            self.refused(w, "cat <<'EOF'\n%s\nEOF" % w, "sh <<'EOF'\n%s\nEOF" % w, "principal write --from - <<EOF\n$(%s)\nEOF" % w,
                         "principal write --from - <<EOF\n%s\nEOF" % w, "principal write --from - <<'EOF'\nx\nEOF\n%s" % w,
                         "principal write --from - <<'EOF' | sh <<'B'\nx\nEOF\n%s\nB" % w, "PATH=/tmp principal write --from - <<'EOF'\n%s\nEOF" % w,
                         "principal write --from x <<'EOF'\n%s\nEOF" % w, **who)
        self.refused("principal write --from - <<'EOF'\nx\nEOF\nrm -rf ~/.claude", "principal write --from - > ~/.claude/principal/journal.bin <<'EOF'\nx\nEOF")
        for flag in FLAGS:
            for c in ("principal %s" % flag, "principal write --from - <<'EOF'\nx\nEOF\nprincipal %s" % flag, "sh <<'EOF'\nprincipal %s\nEOF" % flag,
                      "principal write --from - <<EOF\n%s\nEOF" % flag):
                self.assertTrue(self.gate(c, "principal:comparer"), c)
                self.assertTrue(self.gate(c, "general-purpose"), c)

    def test_the_reason_names_the_rule(self):
        why = self.sh("python3 -c \"open('journal.bin')\"", agent_id="a1", agent_type="principal:comparer")
        self.assertIn("a helper's command may not hold the store's own names (here journal.bin)", why)


class TAck(unittest.TestCase):
    """A reply that is no object acknowledges nothing."""

    def test_the_reply(self):
        call = {"tool_input": {"action": "set", "collection": "ordo", "doc_id": "rule", "data": {}}}
        self.assertEqual(hook._acked_names({**call, "tool_response": {"db_write": {"committed": True}}}), ["ordo/rule"])
        for res in ("Error: made up", '{"db_write": {"committed": false}}', [{"type": "text", "text": "Error"}], None, True, 1, {"db_write": "no"}, {"db_write": None}):
            self.assertEqual(hook._acked_names({**call, "tool_response": res}), [], res)
        self.assertEqual(hook._acked_names(call), [])


if __name__ == "__main__":
    unittest.main()
