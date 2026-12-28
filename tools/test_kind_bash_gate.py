"""The kinds' shell gate: the checker runs its sequence, the coordinator the
board's tools and a few plain programs over its own scratch, the kinds with
no shell run nothing, and every other turn keeps what the harness gives it.
Run as a process, as the harness runs it."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
GATE = os.path.join(ROOT, "hooks", "kind-bash-gate.py")
HOOKS = os.path.join(ROOT, "hooks", "hooks.json")
TOOLS = os.path.join(ROOT, "tools")

NO_SHELL = ("question-reader", "clean-reader", "fetcher", "import-fetcher", "grader")
#: the kinds that run commands of the store and nothing else
STORE_HELPERS = ("recorder", "ai-recorder", "comparer", "reviewer")

#: the two shapes a session's scratch takes, below the root each stands in
SESSION = "claude-1000/-home-u-proj/0b7c6f2e-1d2a-4c3b-9e8f-7a6b5c4d3e2f/scratchpad/sit"
JOBS = ".claude/jobs/0f82a3c4/tmp/sit"


def checker_lines():
    """The checker's lines as agents/checker.md writes them."""
    with open(os.path.join(ROOT, "agents", "checker.md"), encoding="utf-8") as fh:
        body = fh.read()
    return re.findall(r"^\s*`(<tools>/[^`]+)`\s*$", body, re.M)


class Gate(unittest.TestCase):
    def setUp(self):
        self.project = tempfile.mkdtemp()
        # a session's scratchpad stands under /tmp/claude-*/…/scratchpad
        self.base = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.home = tempfile.mkdtemp()
        for d in (self.project, self.base, self.home):
            self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.scratch = os.path.join(self.base, SESSION)
        self.mine = self.scratch + "/coordinator"
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT")}
        self.env["HOME"] = self.home
        # build7: the gate writes the speaker's permit under the store's home; never the real one
        self.env["PRINCIPAL_HOME"] = os.path.join(self.home, "principal")

    def run_hook(self, agent, command, tool="Bash", cwd=None, raw=None, gate=GATE, env=None):
        c = {"cwd": cwd or self.project, "tool_name": tool,
             "tool_input": {"command": command}}
        if agent is not None:
            c["agent_type"] = agent
        data = raw if raw is not None else json.dumps(c).encode()
        done = subprocess.run([sys.executable, "-B", gate], input=data,
                              capture_output=True, env=env or self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stderr, b"")
        lines = done.stdout.decode().splitlines()
        self.assertEqual(len(lines), 1, lines)
        return json.loads(lines[0])

    def denied(self, agent, command, **kw):
        got = self.run_hook(agent, command, **kw)
        self.assertEqual(got.get("hookSpecificOutput", {}).get("permissionDecision"), "deny",
                         (agent, command))
        return got["hookSpecificOutput"]["permissionDecisionReason"]

    def silent(self, agent, command, **kw):
        self.assertEqual(self.run_hook(agent, command, **kw), {}, (agent, command))


class CheckerTest(Gate):
    def fill(self, line, scratch=None):
        s = scratch or self.scratch
        return (line.replace("<tools>", TOOLS)
                .replace("<views>", s + "/coordinator/views/j1")
                .replace("<list>", s + "/coordinator/lists/j1/doc-p1.json")
                .replace("<work>", s + "/check/j2"))

    def test_the_definition_s_own_lines_pass(self):
        """The three lines of agents/checker.md, its placeholders filled."""
        lines = checker_lines()
        self.assertEqual(len(lines), 3, lines)
        for line in lines:
            self.silent("principal:checker", self.fill(line))

    def test_both_shapes_of_a_session_s_scratch(self):
        """Minor 12: the scratch of a session, under /tmp and under
        ~/.claude/jobs/<id>/tmp, passes the listing and the paths."""
        for scratch in (os.path.join(self.base, SESSION), os.path.join(self.home, JOBS)):
            for line in checker_lines():
                with self.subTest(scratch=scratch, line=line):
                    self.silent("principal:checker", self.fill(line, scratch))

    def test_anything_else_is_refused(self):
        t, w = TOOLS, self.scratch + "/check/j2"
        v = self.scratch + "/coordinator/views/j1"
        lst = self.scratch + "/coordinator/lists/j1/doc-p1.json"
        listing = "$(ls %s/tabs | sed -n 's/\\.md$//p')" % w
        far = "/.." * 14
        for command in (
                "ls %s" % w,
                "curl https://example.invalid",
                "git push",
                "claude -p hello",
                "python3 %s/page.py %s/*.json -o %s/tabs" % (t, v, w),
                "%s/board.py status x --versions y" % t,
                "%s/page.py %s/*.json -o %s/tabs; rm -rf %s" % (t, v, w, w),
                "%s/page.py %s/*.json -o %s/tabs && claude -p hi" % (t, v, w),
                "%s/page.py %s/*.json -o %s/tabs | tee z" % (t, v, w),
                "%s/check.py %s/graph.json > %s/out" % (t, w, w),
                "%s/check.py $(claude -p hi)" % t,
                "%s/check.py `claude -p hi`" % t,
                "%s/check.py \"$(claude -p hi)\"" % t,
                "%s/check.py $HOME/g.json" % t,
                "X=1 %s/check.py %s/graph.json" % (t, w),
                "%s/check.py %s/graph.json\nclaude -p hi" % (t, w),
                "%s/check.py 'unclosed" % t,
                "/tmp/page.py x.json -o y",
                "%s/page.py %s/*.json --scope %s" % (t, v, listing),
                "%s/read.py %s %s/tabs --scope %s %s -o %s/graph.json"
                % (t, lst, w, listing, listing, w),
                "%s/read.py %s %s/tabs -o %s" % (t, lst, w, listing),
                "%s/read.py l t --scope $(ls %s/tabs | sed -n 's/\\.md$//p'; claude)" % (t, w),
                "",
                # B1: an assignment word whose value resolves to a tool
                "X=%s%s/check.py claude -p 'write the notebook'" % (far, t),
                "X=%s%s/board.py bash -c 'id -un; echo joined'" % (far, t),
                # B2: verify.py is no longer in the sequence
                "%s/verify.py %s/graph.json %s/tabs" % (t, w, w),
                # S2: an output anywhere but a check directory outside the project
                "%s/read.py %s %s/tabs -o %s/hooks/kind-bash-gate.py" % (t, lst, w, ROOT),
                "%s/page.py %s/*.json -o %s/.claude/agents" % (t, v, self.project),
                "%s/page.py %s/*.json -o %s/elsewhere/tabs" % (t, v, self.scratch),
                "%s/page.py %s/*.json -o %s/check" % (t, v, self.scratch),
                "%s/page.py %s/*.json -o %s/.claude/projects/check/j2/tabs" % (t, v, self.home),
                "%s/page.py %s/*.json -o %s/check/j2/tabs" % (t, v, self.project),
                "%s/page.py %s/*.json -o %s/check/../../x" % (t, v, self.scratch),
                "%s/page.py %s/*.json -o %s/tabs --outlines %s/outlines" % (t, v, w, w),
                "%s/page.py %s/*.json --out %s/tabs" % (t, v, w),
                "%s/page.py %s/*.json --ou %s/tabs" % (t, v, w),
                "%s/page.py %s/*.json -o%s/tabs" % (t, v, w),
                "%s/page.py %s/*.json --out=%s/tabs" % (t, v, w),
                "%s/page.py %s/*.json -o %s/tabs -o %s/x" % (t, v, w, self.project),
                "%s/page.py %s/*.json" % (t, v),
                "%s/page.py %s/../../*/x.json -o %s/tabs" % (t, v, w),
                "%s/page.py %s/*/x.json -o %s/tabs" % (t, self.scratch + "/coordinator", w),
                "%s/page.py %s/?.json -o %s/tabs" % (t, v, w),
                "%s/page.py %s/canon/*.json -o %s/tabs" % (t, ROOT, w),
                "%s/page.py ~/x.json -o %s/tabs" % (t, w),
                "%s/read.py %s %s/tabs --scope canon -o %s/graph.json" % (t, lst, w, w),
                "%s/read.py %s %s/tabs --scope $(ls %s/other/tabs | sed -n 's/\\.md$//p') "
                "-o %s/graph.json" % (t, lst, w, self.scratch + "/check", w),
                "%s/read.py %s %s/tabs --scope %s -o %s/graph.json --project x"
                % (t, lst, w, listing, w),
                "%s/read.py %s %s/tabs --scope %s --state-enum e -o %s/graph.json"
                % (t, lst, w, listing, w),
                "%s/read.py /etc/passwd %s/tabs --scope %s -o %s/graph.json" % (t, w, listing, w),
                "%s/check.py %s/graph.json --only acyclic" % (t, w),
                "%s/check.py --list" % t,
                "%s/check.py %s/graph.json %s/other.json" % (t, w, w),
                "%s/check.py %s/.principal/notebook.json" % (t, self.project),
                # minor 1: braces
                "%s/check.py %s/{graph,other}.json" % (t, w),
        ):
            with self.subTest(command=command):
                why = self.denied("principal:checker", command)
                self.assertIn("a checker runs only", why)

    def test_a_tool_by_a_relative_path_is_refused(self):
        """B1's fix: a program word is absolute."""
        self.denied("principal:checker", "tools/check.py %s/check/j/graph.json"
                    % self.scratch, cwd=ROOT)
        self.denied("principal:checker", "./check.py %s/check/j/graph.json"
                    % self.scratch, cwd=TOOLS)


class AssignmentFuzzTest(Gate):
    """B1 and its neighbours: whatever is in front of the tool's path, the
    shell would run something else, and the gate refuses it."""

    def forms(self, tool, args):
        far = "/.." * 14
        path = "%s/%s" % (TOOLS, tool)
        return [
            "X=%s%s bash -c 'id -un'" % (far, path),
            "X=%s%s %s %s" % (far, path, path, args),
            "X=1 %s %s" % (path, args),
            "X=1\t%s %s" % (path, args),
            "\tX=1 %s %s" % (path, args),
            "X+=1 %s %s" % (path, args),
            "_x9=%s %s %s" % (path, path, args),
            "'X'=1 %s %s" % (path, args),
            "\"X=%s%s\" bash" % (far, path),
            "X=%s%s" % (far, path),
            "env X=1 %s %s" % (path, args),
            "env %s %s" % (path, args),
            "command %s %s" % (path, args),
            "exec %s %s" % (path, args),
            "builtin %s %s" % (path, args),
            "nohup %s %s" % (path, args),
            "time %s %s" % (path, args),
            "%s \\\n%s" % (path, args),
            "%s %s\\\n; bash" % (path, args),
            "%s %s\nbash" % (path, args),
            "%s %s\rbash" % (path, args),
            "/nonexistent/..%s %s" % (path, args),
            "%s/../tools/%s %s" % (TOOLS, "x" + tool, args),
            "%s%s %s" % (path, "=", args),
            "'%s=' %s" % (path, args),
            "%s/%s %s" % (self.base, tool, args),
        ]

    def test_the_checker(self):
        w = self.scratch + "/check/j2"
        for command in self.forms("check.py", "%s/graph.json" % w):
            with self.subTest(command=command):
                self.denied("principal:checker", command)

    def test_the_coordinator(self):
        m = self.mine
        args = "next %s/board --versions %s/versions.json" % (m, m)
        for command in self.forms("board.py", args):
            with self.subTest(command=command):
                self.denied("principal:coordinator", command)

    def test_quotes_around_the_program_word_name_the_same_program(self):
        w = self.scratch + "/check/j2"
        self.silent("principal:checker", "'%s/check.py' %s/graph.json" % (TOOLS, w))
        self.silent("principal:checker", "\"%s/check.py\"\t%s/graph.json" % (TOOLS, w))
        self.silent("principal:checker", "%s/../tools/check.py %s/graph.json" % (TOOLS, w))


class CoordinatorTest(Gate):
    def test_what_it_runs(self):
        t, m = TOOLS, self.mine
        for command in (
                "%s/board.py next" % t,
                "%s/board.py next --for s1-b1-r1-review" % t,
                "%s/board.py next --for s1-b1-r1-review --json" % t,
                "%s/board.py claim s1-b1-r1-seal --by coordinator --lease 0123456789abcdef" % t,
                "%s/board.py done s1-b1-r1-seal --by coordinator --result "
                "%s/results/s1-b1-r1-seal.json --lease 0123456789abcdef" % (t, m),
                "%s/board.py fail s1-b1-r1-seal --by coordinator --reason helper "
                "--lease 0123456789abcdef" % t,
                "%s/board.py fail s1-b1-r1-seal --lease 0123456789abcdef --reason refused "
                "--by coordinator" % t,
                "%s/board.py status" % t,
                "%s/board.py status --json" % t,
                "%s/board.py verify" % t,
                "%s/board.py show s1-b1-r1-seal" % t,
                "%s/board.py lease drop --by coordinator --lease 0123456789abcdef" % t,
                "%s/views.py --helper a0b1c2d3e4f5a6b7c %s/lists/j1 --list-only" % (t, m),
                "%s/views.py --helper a1 %s/views/j1 --doc %s/lists/j1/doc-p1.json"
                % (t, m, m),
                "%s/views.py %s/views/j1 --helper a1 --names %s/n.tsv" % (t, m, m),
                "%s/views.py --helper a1 %s/views/j1" % (t, m),
                "%s/views.py filter %s/filtered/s1-b1-r1-seal" % (t, m),
                "%s/board.py done s1-b1-r1-seal --by coordinator --result "
                "%s/results/s1-b1-r1-seal.json --lease 0123456789abcdef --helper a1b2" % (t, m),
                "date -u",
                "date -u +%Y-%m-%dT%H:%M:%SZ",
                "sha256sum %s/replies/j1" % m,
                "mkdir -p %s/results" % m,
                "mkdir -p %s/results %s/replies" % (m, m),
                "jq -r '.runnable[0]' %s/next.json" % m,
                "jq '.[] | .id' %s/x.json" % m,
                "jq -c --arg k v '{k: $k}' %s/x.json" % m,
        ):
            with self.subTest(command=command):
                self.silent("principal:coordinator", command)

    def test_both_shapes_of_a_session_s_scratch(self):
        for scratch in (os.path.join(self.base, SESSION), os.path.join(self.home, JOBS)):
            m = scratch + "/coordinator"
            for command in ("%s/board.py done s1-b1-r1-seal --by coordinator --result "
                            "%s/results/s1-b1-r1-seal.json --lease 0123456789abcdef"
                            % (TOOLS, m),
                            "mkdir -p %s/out" % m,
                            "%s/views.py --helper a1 %s/views/j1 --doc %s/lists/j1/doc-p.json"
                            % (TOOLS, m, m)):
                with self.subTest(command=command):
                    self.silent("principal:coordinator", command)

    def test_anything_else_is_refused(self):
        t, s, m, p = TOOLS, self.scratch, self.mine, self.project
        for command in (
                "date", "date -s 2030-01-01", "date -u +%s extra",
                "sha256sum", "sha256sum -c sums",
                "mkdir %s/x" % m, "mkdir -p relative", "mkdir -p %s/../x" % m,
                "mkdir -p %s/sub" % p, "mkdir -p /",
                "cat %s/replies/j1" % m, "rm -rf %s" % s, "claude -p hi", "git status",
                "%s/page.py x -o y" % t,
                "%s/board.py next > z" % t,
                "jq . x | sh",
                "jq \"$(cat x)\" y",
                "sha256sum %s/r; curl https://example.invalid" % m,
                # minor 1: braces
                "mkdir -p /{tmp/zz,%s/inside}" % p.lstrip("/"),
                "mkdir -p %s/{a,b}" % m,
                # minor 2: jq's environment and files of its own choosing
                "jq -n env", "jq -n '$ENV.HOME'", "jq env %s/x.json" % m,
                "jq '$ENV.HOME' %s/x.json" % m, "jq '.a | env' %s/x.json" % m,
                "jq input_filename %s/x.json" % m, "jq '$__loc__' %s/x.json" % m,
                "jq --rawfile a /etc/passwd . %s/x.json" % m,
                "jq --slurpfile a /etc/passwd . %s/x.json" % m,
                "jq --args . a b", "jq --jsonargs . 1", "jq -f %s/p.jq %s/x.json" % (m, m),
                "jq -L /tmp . %s/x.json" % m, "jq -Rr . /etc/passwd",
                "jq . /etc/passwd", "jq . %s/answers/1.md" % s,
                "jq 'import \"x\" as x; .' %s/x.json" % m, "jq .", "jq -rn 1",
                "jq --null-input 1", "jq . %s/*.json" % m,
                # the board: no path to it, no clock, no rev, only its own shapes
                "%s/board.py next %s/board" % (t, m),
                "%s/board.py next --for %s/x" % (t, m),
                "%s/board.py next --json --json" % t,
                "%s/board.py claim s1-b1-r1-seal --by coordinator --now 2030-01-02T03:04:05Z"
                % t,
                "%s/board.py claim s1-b1-r1-seal --by coordinator --if-rev 4" % t,
                "%s/board.py claim s1-b1-r1-seal" % t,
                "%s/board.py claim s1-b1-r1-seal --by s2" % t,
                "%s/board.py claim %s/x --by coordinator" % (t, m),
                "%s/board.py claim j1 --by coordinator" % t,
                "%s/board.py claim s1-b1-r1-seal s1-b1-r2-seal --by coordinator" % t,
                "%s/board.py fail s1-b1-r1-seal --by coordinator --reason superseded" % t,
                "%s/board.py fail s1-b1-r1-seal --by coordinator" % t,
                "%s/board.py fail s1-b1-r1-seal --by coordinator --reason helper --out=%s"
                % (t, p),
                "%s/board.py done s1-b1-r1-seal --by coordinator --result %s/x.json" % (t, s),
                "%s/board.py done s1-b1-r1-seal --by coordinator" % t,
                "%s/board.py add --jobs %s/j.json" % (t, m),
                "%s/board.py init --notebook doc:abc" % t,
                "%s/board.py retry s1-b1-r1-seal" % t,
                "%s/board.py release --older-than 1" % t,
                "%s/board.py release s1-b1-r1-seal --older-than 1" % t,
                "%s/board.py wait s1-b1-r1-seal" % t,
                "%s/board.py reconcile --by coordinator" % t,
                "%s/board.py repair" % t,
                "%s/board.py import %s/export --versions %s/v.json" % (t, m, m),
                "%s/board.py lease take" % t,
                "%s/board.py lease take --by s2" % t,
                "%s/board.py lease steal --by coordinator" % t,
                "%s/board.py claim s1-b1-r1-seal --by coordinator --lease xyz" % t,
                "%s/board.py claim s1-b1-r1-seal --by coordinator --lease 01234567" % t,
                "%s/board.py lease take --by coordinator --lease 0123456789abcdef" % t,
                "%s/board.py lease take --by coordinator" % t,
                "%s/board.py lease take --by coordinator --for coordinator" % t,
                "%s/board.py lease take --by s2 --for coordinator" % t,
                "%s/board.py lease drop --by s2" % t,
                "%s/board.py lease drop --by s2 --lease 0123456789abcdef" % t,
                "%s/board.py lease drop --by coordinator" % t,
                "%s/board.py restamp --by coordinator" % t,
                "%s/board.py restamp --by s2" % t,
                "%s/board.py show" % t,
                "%s/board.py verify --if-rev 1" % t,
                "%s/board.py next -h" % t,
                "%s/views.py --helper a1 %s/.principal" % (t, p),
                "%s/views.py --helper a1 %s/views/j1" % (t, s),
                "%s/views.py --helper a1 %s/views/j1 --doc %s/notebook.json" % (t, m, p),
                "%s/views.py --helper a1 %s/views/j1 --names %s/n.tsv" % (t, m, s),
                "%s/views.py --helper a1 %s/views/j1 --do %s/x" % (t, m, m),
                "%s/views.py --helper a1 %s/.claude/agents/coordinator/v" % (t, self.home),
                "%s/views.py --helper a1 %s/hooks/coordinator" % (t, ROOT),
                # a transcript's path, never: the tool finds the helper's itself
                "%s/views.py %s/t.jsonl %s/lists/j1 --list-only" % (t, m, m),
                "%s/views.py /etc/passwd %s/views/j1 --list-only" % (t, m),
                "%s/views.py %s/.claude/projects/-p/s1/subagents/agent-a1.jsonl %s/v "
                "--list-only" % (t, self.home, m),
                "%s/views.py --helper a1 %s/t.jsonl %s/v --list-only" % (t, m, m),
                # an id that is not letters and digits, or given twice, or none
                "%s/views.py --helper a1/../x %s/v --list-only" % (t, m),
                "%s/views.py --helper a-1 %s/v --list-only" % (t, m),
                "%s/views.py --helper '' %s/v --list-only" % (t, m),
                "%s/views.py --helper %s %s/v --list-only" % (t, "a" * 65, m),
                "%s/views.py --helper a1 --helper b2 %s/v --list-only" % (t, m),
                # the filter into a job's filtered directory, and nowhere else
                "%s/views.py filter %s/views/s1-b1-r1-seal" % (t, m),
                "%s/views.py filter %s/filtered/j1" % (t, m),
                "%s/views.py filter %s/filtered" % (t, m),
                "%s/views.py filter %s/filtered/s1-b1-r1-seal --doc %s/d.json" % (t, m, m),
                "%s/views.py filter %s/filtered/s1-b1-r1-seal %s/x" % (t, m, m),
                "%s/views.py filter %s/coordinator/filtered/s1-b1-r1-seal" % (t, self.home),
                "%s/board.py done s1-b1-r1-seal --by coordinator --result "
                "%s/results/s1-b1-r1-seal.json --lease 0123456789abcdef --helper a-1" % (t, m),
                "%s/views.py --helper=a1 %s/v --list-only" % (t, m),
                "%s/views.py %s/v --list-only" % (t, m),
                "%s/views.py --helper a1 %s/v --list-only --doc %s/d.json" % (t, m, m),
                "%s/views.py --helper a1 %s/v --list-only --list-only" % (t, m),
                # an assignment in front of the command, whatever it names
                "CLAUDE_CODE_SESSION_ID=x %s/views.py --helper a1 %s/v --list-only" % (t, m),
                "CLAUDE_CONFIG_DIR=%s %s/views.py --helper a1 %s/v --list-only" % (m, t, m),
                "HOME=%s %s/views.py --helper a1 %s/v --list-only" % (m, t, m),
                "env CLAUDE_CODE_SESSION_ID=x %s/views.py --helper a1 %s/v" % (t, m),
                "mkdir -p %s/answers" % s,
                "mkdir -p %s/.claude/coordinator" % self.home,
                # a restore by another road is marked at the principal's word, never by it
                "%s/persist.py restored state" % t,
                "%s/persist.py restored state --copy-at 2030-01-02T03:04:05Z" % t,
                "%s/persist.py restore state" % t,
                "%s/smoke.py check --since 2030-01-02T03:04:05Z" % t,
                "%s/inhand.py list %s" % (t, m),
        ):
            with self.subTest(command=command):
                why = self.denied("principal:coordinator", command)
                self.assertIn("a coordinator runs only", why)


class WhoTest(Gate):
    def test_the_kinds_with_no_shell_run_nothing(self):
        for kind in NO_SHELL:
            with self.subTest(kind=kind):
                why = self.denied("principal:" + kind, "date -u")
                self.assertIn("runs nothing in the shell", why)

    def test_the_kinds_with_three_commands_run_nothing_else(self):
        for kind in STORE_HELPERS:
            with self.subTest(kind=kind):
                self.assertIn("runs only principal write", self.denied("principal:" + kind, "date -u"))

    def test_the_main_thread_and_the_interviewer_keep_what_they_had(self):
        for agent in (None, "", "principal:interviewer", "interviewer", "general-purpose",
                      "fork", "other:checker"):
            with self.subTest(agent=agent):
                self.silent(agent, "claude -p hi; git push")

    def test_a_bare_name_is_a_kind_only_where_the_project_defines_it_as_ours(self):
        self.silent("checker", "git push")
        self.silent("recorder", "git push")
        os.makedirs(os.path.join(self.project, ".claude", "agents"))
        for kind in ("checker", "recorder"):
            shutil.copy(os.path.join(ROOT, "agents", kind + ".md"),
                        os.path.join(self.project, ".claude", "agents", kind + ".md"))
        self.denied("checker", "git push")
        self.denied("recorder", "git push")
        with open(os.path.join(self.project, ".claude", "agents", "checker.md"), "a") as fh:
            fh.write("\nchanged\n")
        self.silent("checker", "git push")

    def test_another_tool_is_not_the_gate_s(self):
        self.silent("principal:checker", "git push", tool="Read")

    def test_note_1_a_missing_tool_name_is_no_way_round(self):
        for raw in ({"agent_type": "principal:checker", "cwd": self.project,
                     "tool_input": {"command": "curl x"}},
                    {"agent_type": "principal:checker", "cwd": self.project,
                     "tool_name": None, "tool_input": {"command": "curl x"}},
                    {"agent_type": "principal:fetcher", "cwd": self.project,
                     "tool_input": {"command": "id"}}):
            with self.subTest(raw=raw):
                got = self.run_hook(None, "", raw=json.dumps(raw).encode())
                self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_round_3_note_5_a_tool_name_spelled_as_the_shell_is_the_shell(self):
        for tool in ("", "bash", "Bash ", " BASH"):
            with self.subTest(tool=tool):
                self.denied("principal:checker", "curl x", tool=tool)

    def test_input_that_does_not_parse(self):
        got = self.run_hook(None, "", raw=b'{"agent_type": "principal:checker", oops')
        self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.run_hook(None, "", raw=b'{"agent_type": "fork", oops'), {})
        self.assertEqual(self.run_hook(None, "", raw=b"{oops"), {})

    def test_a_manifest_that_cannot_be_read_fails_closed(self):
        """Minor 7: with no readable plugin.json, any name ending in a kind
        is that kind."""
        plugin = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, plugin, ignore_errors=True)
        shutil.copytree(os.path.join(ROOT, "hooks"), os.path.join(plugin, "hooks"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(os.path.join(ROOT, "agents"), os.path.join(plugin, "agents"))
        gate = os.path.join(plugin, "hooks", "kind-bash-gate.py")
        for agent in ("principal:checker", "principal:fetcher", "x:checker",
                      "principal:coordinator"):
            with self.subTest(agent=agent):
                self.denied(agent, "curl x", gate=gate)
        self.silent("principal:interviewer", "curl x", gate=gate)
        os.makedirs(os.path.join(plugin, ".claude-plugin"))
        with open(os.path.join(plugin, ".claude-plugin", "plugin.json"), "w") as fh:
            fh.write("{not json")
        self.denied("principal:checker", "curl x", gate=gate)


class Round1cTest(Gate):
    """The third review of the gates, its minors on the shell gate."""

    def test_minor_1_a_kind_s_directory_is_one_under_a_scratch_root(self):
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        t, m, h, s = TOOLS, self.mine, self.home, self.scratch
        for path in ("/tmp/coordinator/x", h + "/coordinator/.zshenv", other + "/coordinator/x",
                     other + "/.git/refs/heads/coordinator/x",
                     h + "/.config/systemd/user/coordinator/x.service",
                     s + "/answers/coordinator/a", self.base + "/coordinator/x",
                     h + "/.claude/jobs/coordinator/x"):
            for command in ("mkdir -p %s" % path,
                            "%s/board.py next %s/board --versions %s/versions.json --out %s"
                            % (t, m, m, path)):
                with self.subTest(command=command):
                    self.denied("principal:coordinator", command)
        os.makedirs(s + "/check")
        os.symlink("/etc", s + "/check/toetc")
        w = s + "/check/j2"
        lst = m + "/lists/j1/doc-p1.json"
        listing = "$(ls %s/tabs | sed -n 's/\\.md$//p')" % w
        for out in ("/tmp/check/x", h + "/check/x", s + "/check/toetc/check/x",
                    s + "/answers/check/x"):
            with self.subTest(out=out):
                self.denied("principal:checker", "%s/read.py %s %s/tabs --scope %s -o %s"
                            % (t, lst, w, listing, out))
                self.denied("principal:checker", "%s/check.py %s" % (t, out))

    def test_minor_2_sha256sum_over_its_own_files_only(self):
        for path in (self.home + "/.ssh/id_ed25519", "/dev/zero", self.scratch + "/answers/1"):
            with self.subTest(path=path):
                self.denied("principal:coordinator", "sha256sum %s" % path)
        self.silent("principal:coordinator", "sha256sum %s/replies/j1 %s/r2" % (self.mine,
                                                                                 self.mine))

    def test_minor_6_a_view_or_a_tab_named_as_an_option(self):
        t, m, w = TOOLS, self.mine, self.scratch + "/check/j2"
        views = m + "/views/j1"
        os.makedirs(views)
        open(views + "/q1.json", "w").close()
        page = "%s/page.py %s/*.json -o %s/tabs" % (t, views, w)
        self.silent("principal:checker", page)
        open(views + "/-o.json", "w").close()
        self.denied("principal:checker", page)
        lst = m + "/lists/j1/doc-p1.json"
        read = "%s/read.py %s %s/tabs --scope $(ls %s/tabs | sed -n 's/\\.md$//p') -o %s/g.json" \
            % (t, lst, w, w, w)
        os.makedirs(w + "/tabs")
        open(w + "/tabs/q1.md", "w").close()
        self.silent("principal:checker", read)
        open(w + "/tabs/-o.md", "w").close()
        self.denied("principal:checker", read)

    def test_minor_7_the_stand_in_word_typed(self):
        t, m, w = TOOLS, self.mine, self.scratch + "/check/j2"
        lst = m + "/lists/j1/doc-p1.json"
        self.denied("principal:checker", "%s/read.py %s %s/tabs --scope __scope_listing__ -o "
                    "%s/g$(ls %s/tabs | sed -n 's/\\.md$//p')" % (t, lst, w, w, w))
        self.denied("principal:checker", "%s/check.py %s/__scope_listing__" % (t, w))

    def test_minor_10_its_own_directory_itself(self):
        self.silent("principal:coordinator", "mkdir -p %s" % self.mine)
        self.denied("principal:coordinator", "mkdir -p %s/check" % self.scratch)

    def test_minor_11_jq_names_where_it_stands(self):
        for program in ("get_prog_origin", "$JQ_BUILD_CONFIGURATION", '"a"|modulemeta'):
            with self.subTest(program=program):
                self.denied("principal:coordinator", "jq '%s' %s/x.json" % (program, self.mine))

    def test_minor_12_a_fetch_s_transcript_by_the_helper_s_id_alone(self):
        """The coordinator names the helper, never a path: what was once a
        transcript under the session's project is refused now, wherever it
        stands, and the id is admitted whatever the project."""
        env = dict(self.env, CLAUDE_PROJECT_DIR=self.project)
        mine = re.sub(r"[^A-Za-z0-9]", "-", self.project)
        projects = self.home + "/.claude/projects/"
        path = projects + mine + "/s1/subagents/agent-a1.jsonl"
        self.denied("principal:coordinator", "%s/views.py %s %s/lists/j1 --list-only"
                    % (TOOLS, path, self.mine), env=env)
        for given in (env, self.env):
            self.silent("principal:coordinator", "%s/views.py --helper a1 %s/lists/j1 "
                        "--list-only" % (TOOLS, self.mine), env=given)


class PrincipalTest(Gate):
    """The narrow allowance of the store's command: by kind, by shape, alone in its call."""

    THREE = ("write --from %(file)s", "show u-garden", "show --whole u-garden", "find 'the garden beds' water")
    BOARD = ("board next --json", "board status", "board verify", "board show s1-b1-r1-seal")
    BOARD_WRITES = ("board claim s1-b1-r1-seal --by coordinator --lease 0123456789abcdef",
                    "board done s1-b1-r1-seal --by coordinator --result %(mine)s/results/r.json "
                    "--lease 0123456789abcdef",
                    "board lease drop --by coordinator --lease 0123456789abcdef")
    INHAND = ("inhand list %(state)s", "inhand add %(state)s 'a made-up errand' --schedule",
              "inhand done %(state)s w1")

    def setUp(self):
        super().setUp()
        self.state = os.path.join(self.home, "made-up-state")
        os.makedirs(self.state)
        config = os.path.join(self.home, ".claude", "principal")
        os.makedirs(config)
        with open(os.path.join(config, "state.json"), "w") as fh:
            json.dump({"projects": {"beds": self.state}}, fh)
        self.file = os.path.join(self.scratch, "speaker", "out", "ops.json")
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as fh:
            fh.write('{"ops": []}')
        self.store = os.path.join(self.env["PRINCIPAL_HOME"], "store")
        os.makedirs(self.store)

    def spelled(self, words):
        return "principal " + words % {"file": self.file, "mine": self.mine, "state": self.state}

    def test_each_command_for_its_kinds_and_no_other(self):
        table = {words: STORE_HELPERS for words in self.THREE}
        table.update({words: ("coordinator", "checker") for words in self.BOARD + self.INHAND})
        table.update({words: ("coordinator",) for words in self.BOARD_WRITES})
        table["check"] = ("checker",)
        for words, kinds in table.items():
            for kind in STORE_HELPERS + NO_SHELL + ("coordinator", "checker"):
                with self.subTest(words=words, kind=kind):
                    (self.silent if kind in kinds else self.denied)("principal:" + kind, self.spelled(words))

    def test_only_alone_in_the_call(self):
        for kind, words in (("recorder", self.THREE[0]), ("comparer", "show u-garden"),
                            ("reviewer", "find garden"), ("coordinator", "board status"),
                            ("coordinator", self.INHAND[0]), ("checker", "check"),
                            ("checker", "board status")):
            good = self.spelled(words)
            self.silent("principal:" + kind, good)
            for bad in ("%s; id", "%s && id", "id && %s", "%s | cat", "cat x | %s", "%s > /tmp/x", "%s < /tmp/x",
                        "%s $(id)", "%s `id`", "%s \"$(id)\"", "%s $HOME", "%s &", "%s\nid", "(%s)", "%s *",
                        "PRINCIPAL_HOME=/tmp/x %s", "A+=b %s", "env %s", "command %s", "%s # x", "%s <<E\nx\nE"):
                with self.subTest(kind=kind, bad=bad % good):
                    self.denied("principal:" + kind, bad % good)

    def test_the_file_of_a_write(self):
        def make(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write("{}")
            return path
        outside = make(os.path.join(self.base, "elsewhere", "ops.json"))
        project = make(os.path.join(self.project, "ops.json"))
        in_store = make(os.path.join(self.store, "ops.json"))
        link = os.path.join(self.scratch, "speaker", "link.json")
        os.symlink(self.file, link)
        out = os.path.join(self.scratch, "speaker", "out-link.json")
        os.symlink(outside, out)
        folder = os.path.join(self.scratch, "folder")
        os.symlink(os.path.dirname(self.file), folder)
        top = os.path.join(self.scratch, "a", "b", "top")
        os.makedirs(os.path.dirname(top))
        os.symlink(self.scratch, top)
        into = os.path.join(self.base, "into")
        os.symlink(self.scratch, into)
        twice = make(os.path.join(self.scratch, "speaker", "twice.json"))
        os.link(twice, twice + ".too")
        fifo = os.path.join(self.scratch, "speaker", "fifo")
        os.mkfifo(fifo)
        for path in (outside, project, in_store, link, out, folder + "/ops.json",
                     top + "/speaker/out/ops.json", into + "/speaker/out/ops.json", twice, fifo,
                     os.path.dirname(self.file), self.file + ".none", "ops.json", "-", "/dev/stdin",
                     self.scratch + "/speaker/../speaker/out/ops.json"):
            with self.subTest(path=path):
                self.denied("principal:recorder", "principal write --from %s" % path)
        self.silent("principal:recorder", "principal write --from %s" % self.file)

    def test_no_other_shape(self):
        f = self.file
        for bad in ("principal", "principal write", "principal write %s" % f, "principal write --from",
                    "principal write --from=%s" % f, "principal write --fr %s" % f,
                    "principal write --from %s --retry x" % f, "principal write --from %s --from %s" % (f, f),
                    "principal write --from %s x" % f, "principal show", "principal show a b",
                    "principal show a --whole --whole", "principal show a --all", "principal find",
                    "principal find --x y", "principal show %s/store.db" % self.store,
                    "principal find %s/store.db" % self.store, "principal withdraw a b", "principal undo 3",
                    "principal role sitting", "principal view user all --out %s" % f, "principal near a",
                    "principal export --out %s" % f, "principal health", "/tmp/principal show a",
                    os.path.join(ROOT, "bin", "principal") + " show a", "./principal show a",
                    "cat %s/store.db" % self.store, "sqlite3 %s/store.db .dump" % self.store,
                    "principal show %s/../payload/a.json" % self.store, "principal find %s/../journal.bin" % self.store,
                    "principal write --from %s/../payload/a.json" % self.store):
            for kind in ("recorder", "ai-recorder", "comparer", "reviewer"):
                with self.subTest(kind=kind, bad=bad):
                    self.denied("principal:" + kind, bad)

    HERE = "principal write --from - <<'EOF'\n%s\nEOF"
    PAYLOAD = '{"ops": [{"why": "it\'s $HOME `id` $(id) \\\\ \\"x\\"; a | b > c # *"},\n EOF, "EOF",\n\tEOF\nEOF2\n]}'

    def test_a_payload_in_the_call(self):
        """The kinds with no tool that makes a file give a write's payload in the call; no other kind does."""
        for kind in STORE_HELPERS + NO_SHELL + ("coordinator", "checker"):
            for payload in ('{"ops": []}', self.PAYLOAD):
                for end in ("", "\n"):
                    with self.subTest(kind=kind, payload=payload, end=end):
                        (self.silent if kind in ("ai-recorder", "comparer", "reviewer") else self.denied)(
                            "principal:" + kind, self.HERE % payload + end)

    def test_a_payload_in_no_other_form(self):
        good = self.HERE % self.PAYLOAD
        for bad in (good + "\nid", good + "\n\n", good + "\n\nid", good + "; id", good + " ", self.HERE % "x\nEOF\nid",
                    good.replace("<<'EOF'", "<<EOF"), good.replace("<<'EOF'", '<<"EOF"'), good.replace("<<'EOF'", "<<\\EOF"),
                    good.replace("<<'EOF'", "<<-'EOF'"), good.replace("<<'EOF'", "<<< 'EOF'"),
                    good.replace("<<'EOF'", "<<'EOF' | tail -1"), good.replace("<<'EOF'", "<<'EOF' > /tmp/x"),
                    good.replace("<<'EOF'", "<<'EOF'; id"), good.replace("<<'EOF'", "<<'EOF' && id"),
                    good.replace("<<'EOF'", "<<'EOF' <<'EOF'"), good.replace("<<'EOF'", "<<'E F'"),
                    good.replace("<<'EOF'", "--retry a1 <<'EOF'"), good.replace("--from -", "--from %s" % self.file),
                    good.replace(" --from -", ""), good.replace("--from -", "--from /dev/stdin"),
                    good.replace("write --from -", "withdraw a1 --from -"), good.replace("write --from -", "show a"),
                    "id; " + good, "id\n" + good, "\n" + good, "A=b " + good, "(" + good + "\n)", good[:-1], good[:-4],
                    "principal write --from - <<'EOF'", "principal write --from -", "principal write --from - < " + self.file,
                    self.HERE % "x\nEO\0F\nid", self.HERE % "x\nEOF\r"[:-1] + "\r", "cat x | principal write --from -",
                    "sh <<'EOF'\nid\nEOF", "sh -c \"" + good + "\""):
            for kind in ("ai-recorder", "comparer", "reviewer"):
                with self.subTest(kind=kind, bad=bad):
                    self.denied("principal:" + kind, bad)

    @unittest.skipUnless(shutil.which("bash"), "no bash here")
    def test_the_shell_reads_the_payload_as_the_gate_does(self):
        """What the program is handed is the payload letter for letter, and nothing else is run."""
        for sh in filter(shutil.which, ("bash", "zsh", "sh")):
            done = subprocess.run([sh, "-c", "principal() { cat; }\n" + self.HERE % self.PAYLOAD], capture_output=True,
                                  text=True, env=self.env, timeout=60)
            self.assertEqual((done.stdout, done.stderr), (self.PAYLOAD + "\n", ""), sh)

    #: each reading form, and who has it
    READS = ("rows proposal", "rows case c1", "rows round --line L1 --all", "rows doc reach/x --all", "drawn t1",
             "drawn t1 --from 2", "drawn --line L1", "drawn --line L1 --from 12", "drawn --from 2 --line L1", "reading shares",
             "reading shares --project beds --price a,b --propose", "reading residue --json --by-share",
             "reading again --model made-up-model", "reading hinges")
    LATE = ("switch revs late --helper a1b2 --node n1", "switch revs late --helper a1b2 --node n1 --from 2",
            "switch revs --node n1 --helper a1b2 late")

    def test_the_readings_by_kind(self):
        for words, kinds in [(w, ("comparer", "reviewer")) for w in self.READS] + [(w, ("reviewer",)) for w in self.LATE]:
            for kind in STORE_HELPERS + NO_SHELL + ("coordinator", "checker"):
                with self.subTest(words=words, kind=kind):
                    (self.silent if kind in kinds else self.denied)("principal:" + kind, "principal " + words)

    def test_the_readings_in_no_other_shape(self):
        both, late = ("comparer", "reviewer"), "switch revs late --helper a1b2 --node n1"
        for words in ("rows proposal", "drawn t1", "drawn --line L1 --from 2", "reading shares --propose", late):
            for bad in ("%s; id", "%s;id", "%s && id", "id | %s", "%s | cat", "%s > /tmp/x", "%s>x", "%s < /tmp/x", "%s $(id)",
                        "%s \"$(id)\"", "%s `id`", "%s $HOME", "%s &", "%s\nid", "(%s)", "%s *", "A=b %s", "%s # x",
                        "%s <<'EOF'\nx\nEOF"):
                for kind in both:
                    with self.subTest(kind=kind, bad=bad % words):
                        self.denied("principal:" + kind, bad.replace("%s", "principal " + words))
        for bad in ("rows", "rows case c1 c2", "rows round --line", "rows round --line --all", "rows round --line L1 --line L2",
                    "rows case --all --all", "rows case --out x", "rows case --line=L1", "rows case --al", "rows case ''",
                    "rows case %s/payload/a.json" % self.env["PRINCIPAL_HOME"],
                    "drawn", "drawn t1 t2", "drawn t1 --line L1", "drawn --from 2", "drawn --line L1 --from 0",
                    "drawn --line L1 --from x", "drawn --line L1 --from 2 --from 3", "drawn --line L1 t1", "drawn t1 --all",
                    "reading", "reading shares x", "reading shares --graph g", "reading digest -o x", "reading digest --out x",
                    "reading shares --propose --propose", "reading shares --project a --project b", "reading shares --project",
                    "reading residue --text-file %s" % self.file, "reading again --root .", "reading gaps --repo x",
                    "reading shares --project=beds", "reading --propose",
                    late + " --out %s" % self.file, late + " --from 0", late + " --from x", late + " x", late + " --helper a3",
                    "switch revs late --helper a1b2", "switch revs late --node n1", "switch revs late",
                    "switch revs late --helper a/../b --node n1", "switch revs save --helper a1b2 --node n1",
                    "switch revs compare --helper a1b2", "switch revs save %s" % self.file, "switch revs", "switch",
                    "switch keys", "switch keys --mark", "switch check", "switch flip", "switch freeze", "switch late",
                    "switch line open", "switch carry", "switch flip late --helper a1b2 --node n1",
                    "seal-own --give-up s1", "admit --n 1 --from %s" % self.file, "done i1", "report x", "failed --all"):
            for kind in both:
                with self.subTest(kind=kind, bad=bad):
                    self.denied("principal:" + kind, "principal " + bad)

    def test_a_leak_by_the_comparer_in_one_form(self):
        sha = "0123456789abcdef" * 4
        good = "principal verdict %s leak" % sha
        for kind in STORE_HELPERS + NO_SHELL + ("coordinator", "checker"):
            with self.subTest(kind=kind):
                (self.silent if kind == "comparer" else self.denied)("principal:" + kind, good)
        for bad in ("verdict", "verdict " + sha, "verdict leak", "verdict leak " + sha, "verdict %s approved" % sha,
                    "verdict %s refused" % sha, "verdict %s Leak" % sha, "verdict %s leak" % sha[:-1],
                    "verdict %s0 leak" % sha, "verdict %s leak" % sha.upper(), "verdict %s leak" % ("g" * 64),
                    "verdict '%s\n' leak" % sha, "verdict %s leak --by thesis:1:0" % sha, "verdict %s --by leak" % sha,
                    "verdict --by=x %s leak" % sha, "verdict %s leak x" % sha, "verdict %s leak ''" % sha,
                    "verdict -- %s leak" % sha, "verdict %s leak; id" % sha, "verdict %s leak && %s" % (sha, good),
                    "verdict %s leak\n%s" % (sha, good), "verdict %s leak | cat" % sha, "verdict %s leak > /tmp/x" % sha,
                    "verdict $(id) leak", "verdict %s $X" % sha):
            with self.subTest(bad=bad):
                self.denied("principal:comparer", "principal " + bad)

    def test_what_is_said_is_what_the_kind_has(self):
        for kind, has in (("recorder", ()), ("ai-recorder", ("<<'NAME'",)), ("comparer", ("<<'NAME'", "rows, drawn, reading", "verdict SHA leak")),
                          ("reviewer", ("<<'NAME'", "rows, drawn, reading", "switch revs late with no --out"))):
            why = self.denied("principal:" + kind, "date -u")
            for words in ("<<'NAME'", "rows, drawn, reading", "verdict SHA leak", "switch revs late with no --out"):
                self.assertEqual(words in why, words in has, (kind, words))

    def test_what_no_kind_runs(self):
        """B5: the made-up record is set by no kind; nor the switch, the hook, Python, a path of the store."""
        record = os.path.join(TOOLS, "hypo", "record.py")
        for bad in ("python3 tools/hypo/record.py made-up %s store" % self.home,
                    "python3 %s made-up %s store" % (record, self.home), "%s made-up %s files" % (record, self.home),
                    "principal switch check", "principal switch flip", "principal switch freeze",
                    "principal hook pre", "python3 -c 'import store'", "principal ops lines",
                    "principal backup", "principal restore x", "principal progress status", "principal smoke run",
                    "sha256sum %s/store.db" % self.store):
            for kind in STORE_HELPERS + NO_SHELL + ("coordinator", "checker"):
                with self.subTest(kind=kind, bad=bad):
                    self.denied("principal:" + kind, bad)

    def test_the_board_and_the_work_in_hand_in_their_shapes(self):
        for kind in ("coordinator", "checker"):
            for bad in ("board lease take --by coordinator", "board restamp", "board", "board status --all",
                        "board next --if-rev 3", "inhand", "inhand list", "inhand list %s x" % self.state,
                        "inhand list %s" % self.home, "inhand list %s" % self.scratch,
                        "inhand list %s" % self.store, "inhand add %s" % self.state,
                        "inhand add %s w --at T" % self.state, "inhand handover %s w" % self.state,
                        "inhand hold %s" % self.state, "inhand export %s" % self.state,
                        "inhand import %s /x" % self.state, "check --list", "check x.json"):
                with self.subTest(kind=kind, bad=bad):
                    self.denied("principal:" + kind, "principal " + bad)
        self.denied("principal:coordinator", "principal board done s1-b1-r1-seal --by coordinator --result "
                    "/tmp/x --lease 0123456789abcdef")


class HooksFileTest(unittest.TestCase):
    def test_the_gate_fires_on_bash(self):
        with open(HOOKS, encoding="utf-8") as fh:
            entries = json.load(fh)["hooks"]["PreToolUse"]
        self.assertIn({"matcher": "Bash", "hooks": [{
            "type": "command",
            "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/kind-bash-gate.py\""}]},
            entries)



class LinkTest(Gate):
    def test_a_link_to_the_tool_where_the_coordinator_writes_is_refused(self):
        os.makedirs(self.mine, exist_ok=True)
        link = os.path.join(self.mine, "board.py")
        os.symlink(os.path.join(TOOLS, "board.py"), link)
        why = self.denied("principal:coordinator", "%s status" % link)
        self.assertIn("a coordinator runs only", why)
        self.silent("principal:coordinator", "%s/board.py status" % TOOLS)

    def test_the_tool_finds_its_own_modules_through_a_link(self):
        import subprocess
        import sys
        where = os.path.join(self.base, "shadow")
        os.makedirs(os.path.join(where, "hypo"))
        with open(os.path.join(where, "hypo", "__init__.py"), "w") as fh:
            fh.write("raise SystemExit('shadow imported')\n")
        for tool in ("board.py", "views.py"):
            os.symlink(os.path.join(TOOLS, tool), os.path.join(where, tool))
            done = subprocess.run([sys.executable, "-B", os.path.join(where, tool), "--help"],
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertNotIn("shadow imported", done.stdout + done.stderr)


class HelperInitTest(Gate):
    """G5 (item 42): a turn with an `agent_id` running the init flag is denied; a main thread,
    the confined interviewer among them (`agent_type`, no `agent_id`), gets no opinion."""

    def call(self, agent, agent_id, command):
        c = {"cwd": self.project, "tool_name": "Bash", "tool_input": {"command": command}}
        if agent is not None:
            c["agent_type"] = agent
        if agent_id is not None:
            c["agent_id"] = agent_id
        return self.run_hook(None, command, raw=json.dumps(c).encode())

    def deny(self, got):
        self.assertEqual(got.get("hookSpecificOutput", {}).get("permissionDecision"), "deny", got)
        return got["hookSpecificOutput"]["permissionDecisionReason"]

    def test_a_main_thread_gets_no_opinion(self):
        for agent in (None, "principal:interviewer"):
            with self.subTest(agent=agent):
                self.assertEqual(self.call(agent, None, "bin/principal init --confirmed-in-chat host1"), {})

    def test_a_helper_running_the_flag_is_denied(self):
        for agent in ("general-purpose", "principal:recorder", "principal:coordinator", None):
            for command in ("bin/principal init --confirmed-in-chat host1",
                            "python3 tools/store/cli.py init --confirmed-in-chat host1",
                            '"$P" init --confirmed-in-chat host1',
                            "true; PRINCIPAL_HOME=/x principal init --confirmed-in-chat=host1"):
                with self.subTest(agent=agent, command=command):
                    self.assertIn("a helper may not make the store", self.deny(self.call(agent, "a1", command)))

    def test_a_helper_with_a_quoted_or_escaped_flag_is_denied(self):
        """Quotes and a backslash inside the flag split it for a text match, not for the shell."""
        for command in ('bin/principal init --confirmed-in-"chat" host1',
                        "bin/principal init --confirmed-in-ch\\at host1",
                        "bin/principal init --confirmed-in-'chat'=host1"):
            with self.subTest(command=command):
                self.assertIn("a helper may not make the store", self.deny(self.call("general-purpose", "a1", command)))
                raw = json.dumps({"agent_id": "a1", "tool_input": {"command": command}}).encode()[:-2]
                self.deny(self.run_hook(None, "", raw=raw))           # the same, unparsed

    def test_a_helper_without_the_flag_is_left_to_the_kinds(self):
        self.assertEqual(self.call("general-purpose", "a1", "PRINCIPAL_HOME=/tmp/x bin/principal init"), {})
        self.assertEqual(self.call("general-purpose", "a1", "bin/principal init-check"), {})

    def test_a_kind_with_no_shell_running_the_check_is_still_denied(self):
        for kind in NO_SHELL:
            with self.subTest(kind=kind):
                why = self.deny(self.call("principal:" + kind, "a1", "bin/principal init-check"))
                self.assertIn("runs nothing in the shell", why)

    def test_unparsed_input_with_both_is_denied(self):
        raw = b'{"agent_id": "a1", "tool_input": {"command": "principal init --confirmed-in-chat host1"'
        got = self.run_hook(None, "", raw=raw)
        self.deny(got)
        raw = b'{"tool_input": {"command": "principal init --confirmed-in-chat host1"'
        self.assertEqual(self.run_hook(None, "", raw=raw), {})

    def test_a_decision_that_throws_denies_a_helper(self):
        """main's fail-closed path (G5, F4): where `decide` raises, a helper's call holding the flag is denied, any
        other unconfined call gets no opinion. In-process, `decide` patched to raise."""
        import importlib.util
        import io
        from unittest import mock
        spec = importlib.util.spec_from_file_location("kind_bash_gate_v", GATE)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        def boom(*a, **k):
            raise RuntimeError("boom")
        for call, want in ((
                {"agent_id": "a1", "agent_type": "general-purpose",
                 "tool_input": {"command": "principal init --confirmed-in-chat host1"}}, "deny"),
                ({"tool_input": {"command": "principal init --confirmed-in-chat host1"}}, None)):
            raw = json.dumps(call).encode()
            stdin = mock.Mock(); stdin.buffer = io.BytesIO(raw)
            with mock.patch.object(mod, "decide", boom), mock.patch.object(sys, "stdin", stdin), \
                    mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                mod.main()
            got = json.loads(out.getvalue())
            self.assertEqual(got.get("hookSpecificOutput", {}).get("permissionDecision"), want, got)

    def test_g5b_a_helper_running_first_import_is_denied(self):
        """G5b (item 43): the word `first-import` in a helper's command is denied; a main thread gets no opinion;
        unparsed input with both is denied. Fails with G5b reverted."""
        for agent in ("general-purpose", "principal:recorder", None):
            for command in ("bin/principal first-import --graph x/first-import/graph.json --ai-root r",
                            "true; principal first-\\import --graph g",
                            'python3 tools/store/cli.py "first-import" --graph g'):
                with self.subTest(agent=agent, command=command):
                    self.assertIn("a helper may not import into the store",
                                  self.deny(self.call(agent, "a1", command)))
        # build7 B1 (b2): a main thread that is not the interviewer is denied the command
        self.assertIn("speaking session's", self.deny(self.call(None, None, "bin/principal first-import --jobs j")))
        self.assertEqual(self.call(None, None, "grep -n first-import notes.md"), {})
        raw = b'{"agent_id": "a1", "tool_input": {"command": "principal first-import --graph g"'
        self.assertIn("a helper may not import", self.deny(self.run_hook(None, "", raw=raw)))
        raw = b'{"tool_input": {"command": "principal first-import --graph g"'
        self.assertEqual(self.run_hook(None, "", raw=raw), {})
        # N4: the real command holds the init flag too: the import's reason, parsed or not
        real = "bin/principal first-import --confirmed-in-chat h --graph x/first-import/graph.json"
        self.assertIn("a helper may not import", self.deny(self.call("general-purpose", "a1", real)))
        raw = b'{"agent_id": "a1", "tool_input": {"command": "principal first-\\import --confirmed-in-chat h"'
        self.assertIn("a helper may not import", self.deny(self.run_hook(None, "", raw=raw)))

    def permits(self):
        d = os.path.join(self.env["PRINCIPAL_HOME"], "store", "s1", "permits")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def speak(self, command, agent="principal:interviewer", agent_id=None, session="sess1"):
        c = {"cwd": self.project, "tool_name": "Bash", "tool_input": {"command": command},
             "session_id": session}
        if agent is not None:
            c["agent_type"] = agent
        if agent_id is not None:
            c["agent_id"] = agent_id
        return self.run_hook(None, command, raw=json.dumps(c).encode())

    def test_b1_the_interviewer_s_first_import_writes_one_permit(self):
        """build7 B1 (b2): the interviewer's main thread running `principal first-import` alone gets no opinion
        and a permit of its session under the store; fails with the permit reverted."""
        os.makedirs(os.path.join(self.env["PRINCIPAL_HOME"], "store"))
        self.assertEqual(self.speak("bin/principal first-import --confirmed-in-chat h --jobs a-b-1-copy"), {})
        got = self.permits()
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].startswith("sess1."))
        with open(os.path.join(self.env["PRINCIPAL_HOME"], "store", "s1", "permits", got[0])) as fh:
            rec = json.load(fh)
        self.assertEqual((rec["session"], rec["agent_type"]), ("sess1", "principal:interviewer"))

    def test_b1_no_permit_for_a_helper_another_main_thread_or_a_compound(self):
        os.makedirs(os.path.join(self.env["PRINCIPAL_HOME"], "store"))
        self.assertIn("a helper may not import", self.deny(self.speak(
            "bin/principal first-import --jobs j", agent="principal:coordinator", agent_id="a1")))
        self.assertIn("speaking session's", self.deny(self.speak("bin/principal first-import --jobs j",
                                                                  agent=None)))
        self.assertIn("speaking session's", self.deny(self.speak("bin/principal first-import --jobs j",
                                                                  agent="general-purpose")))
        self.assertIn("alone", self.deny(self.speak("bin/principal first-import --clean; true")))
        self.assertIn("alone", self.deny(self.speak("X=1 bin/principal first-import --clean")))
        self.assertIn("cannot be read", self.deny(self.speak("bin/principal first-import --clean",
                                                             session="../x")))
        self.assertEqual(self.permits(), [])

    def test_b1_no_store_no_permit(self):
        self.assertEqual(self.speak("bin/principal first-import --clean"), {})
        self.assertEqual(self.permits(), [])

    def test_the_interviewer_may_ask_the_user(self):
        """B2.2: the speaker puts the init question with AskUserQuestion; both copies of the kind carry it."""
        lines = []
        for path in (os.path.join(ROOT, "agents", "interviewer.md"),
                     os.path.join(ROOT, ".claude", "agents", "interviewer.md")):
            with open(path, encoding="utf-8") as fh:
                tools = [ln for ln in fh.read().splitlines() if ln.startswith("tools:")]
            self.assertEqual(len(tools), 1, path)
            self.assertIn("AskUserQuestion", [t.strip() for t in tools[0][len("tools:"):].split(",")], path)
            lines.append(tools[0])
        self.assertEqual(lines[0], lines[1])


if __name__ == "__main__":
    unittest.main()
