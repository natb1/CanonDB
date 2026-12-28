#!/usr/bin/env python3
"""The shell gate of the sitting's kinds: each runs what its work needs, over
its own files, and nothing else.

A PreToolUse hook on Bash, installed by the plugin and so fired on every
Bash call of every turn in a project that has the plugin. It decides for
this plugin's kinds, and on one thing for every helper: a turn that
carries an `agent_id` (any helper, of this plugin or not) is denied a
command holding `--confirmed-in-chat`, the flag with which `principal
init` makes the store at the principal's yes in the chat (item 42, G5),
or the word `first-import`, the store's first import at the same yes
(item 43, G5b). A main thread (no `agent_id`) whose command runs `principal
first-import` is denied unless the turn is this plugin's interviewer and the
command stands alone; for the interviewer the gate writes a one-use permit
under the store's `s1/permits`, by which the command knows its speaker
where its call carries no call id of the store's own hook (build7 B1). That rule only denies or falls through to the kinds' rules; quotes and
backslashes inside the flag do not split it, but it does not stop a
script file, the flag built from a variable, or the store's code called
from Python. Every other turn gets no opinion, the main thread (which
carries no `agent_id`, and no `agent_type` unless it runs as the
interviewer) and the interviewer among them, and the harness's ordinary
permissions apply. Bash is the whole machine: the
network, a push, a session of its own with no `agent_type`, which no other
gate binds. So a kind that holds it is held here to its work:

- the checker runs the three tools of its fixed sequence, `page.py`,
  `read.py` and `check.py`, each by its absolute path under this plugin's
  `tools/`, with the options the sequence uses and no other: `page.py`
  over views, `-o` once; `read.py` over a tab list and a tabs directory,
  `--scope` its one listing and `-o` once; `check.py` over one graph. Its
  one listing, `$(ls <dir>/tabs | sed -n 's/\\.md$//p')`, is admitted inside
  the `read.py` command, once, as the `--scope` it builds, over the tabs
  directory that command reads, and no other substitution anywhere; the
  word the listing stands as while the command is read, typed, refuses
  it. What it writes, every `-o`, stands under a directory named `check`;
  what it reads, under a directory named `check` or `coordinator`; each
  below a scratch root the gates recognise (`/tmp/claude-*/…/scratchpad/`,
  `~/.claude/jobs/<id>/tmp/`, or a served root's `sittings/`, `kinds.py`)
  and held as `kinds.py` holds a path
  (outside the project, the plugin's root and `~/.claude`). The views it
  reads are named by one `*` in the last component and no other pattern,
  and a view, or a tab in the directory `read.py` lists, whose name
  begins with `-` refuses the command, since that name becomes a word of
  the next tool's arguments;
- the coordinator runs `board.py` and `views.py` by their absolute paths
  under this plugin's `tools/`, `date -u` with at most a format,
  `sha256sum` over files, `mkdir -p`, and `jq` over files, and every path
  it names stands under a directory named `coordinator` below a scratch
  root, held as above (`mkdir -p` may name that directory itself).
  `board.py` finds the board itself, so no path to it is given; the
  coordinator runs these shapes of it and no other: `next [--for ID]
  [--json]`, `claim ID --by coordinator --lease TOKEN`, `done ID --by
  coordinator --result FILE --lease TOKEN` (the file under its
  `coordinator` directory), `fail ID --by coordinator --reason CODE --lease
  TOKEN` (`refused`, `error`, `timeout` or `helper`: never `superseded`,
  which fails a job no one claimed), `status [--json]`, `verify`, `show
  ID` and `lease drop --by coordinator --lease TOKEN`, never `lease take`,
  which the speaking session runs and hands it the token of; each option once, an ID a job's id, a TOKEN lower-case
  hexadecimal, and never `--if-rev`, `restamp`, `reconcile` or any other
  mode. A tool is named by the file itself, never by a link to it, in a
  directory that is the plugin's `tools/`, its links resolved;
  `views.py` in two shapes: `--helper ID OUT` with at most one of
  `--list-only`, `--doc FILE` and `--names FILE`, ID a helper's id of
  letters and digits alone, which the tool resolves itself to the
  transcript the harness keeps for that helper in the session's
  `subagents` directory, read and never written, and OUT and FILE paths,
  never a transcript's path; and `filter OUT`, OUT exactly
  `<scratch>/coordinator/filtered/<job id>`, the filtered views a guarded
  job's reader holds; `done` may carry `--helper ID` as well, the helper
  whose transcript `board.py` scans;
  `jq` with none of `-n`, `-f`, `-L`, `--rawfile`, `--slurpfile`, `--args`
  or `--jsonargs`, and a program that names neither the environment
  (`env`, `$ENV`, `$JQ_BUILD_CONFIGURATION`) nor where it stands
  (`input_filename`, `$__loc__`, `get_prog_origin`) nor a module
  (`modulemeta`); `mkdir -p` of its own directories;
- the recorder, the AI's recorder, the comparer and the reviewer run three
  commands of the store, each alone in its call: `principal write --from
  FILE`, FILE a file that stands under a scratch root, held as above, no
  link and reached through none; `principal show ID [--whole]`; and
  `principal find WORDS`. The last three of them hold no tool that makes a
  file, so they may also give the payload itself, in one form and no other:
  the line `principal write --from - <<'NAME'`, the payload, and the line
  `NAME`, which ends the call. The name stands in single quotes, so that the
  shell changes nothing in the payload, and in no line of it;
- the comparer and the reviewer run, besides, each alone: `principal rows
  TABLE [ID] [--line L] [--all]`, `principal drawn` with a TURN or `--line L`
  and `[--from N]`, and `principal reading TOOL` with `--project`,
  `--price`, `--model`, `--propose`, `--json`, `--by-share`; the comparer
  also `principal verdict SHA leak`, two words and no option, SHA the
  whole sha of a question, 64 lower-case hexadecimal, and never another
  verdict, which is the user's word; the reviewer
  also `principal switch revs late --helper ID --node N [--from K]`, never
  `--out` and no other act of `switch`. Each option once. Which table and
  which reading are whose, the store's command says, not this gate;
- the coordinator and the checker run, besides, `principal board …`: the
  coordinator in the shapes of `board.py` above, the checker in those that
  only read, `next`, `status`, `verify` and `show`; and `principal inhand
  list|add|done DIR …`, DIR the `$STATE` the state config records; the
  checker also `principal check`, with no option. The store's command is
  named by its plain name, `principal`; no other command of it is any
  kind's, and no path of the store is given to one;
- the fetcher, the import fetcher, the clean reader, the question reader
  and the grader run nothing.

The command is read as the shell would read it, quotes and all, and is
refused where it holds what would make it more than the one program named:
`;`, `&`, `|`, a redirection, a parenthesis, a brace, a line break, a
backslash outside single quotes, `$` or a backtick outside single quotes
(every expansion and substitution), the checker's one listing aside, `#`,
`~`, and a pattern (`*`, `?`, `[`) outside quotes, the checker's one `*`
aside. A program is named by its absolute path for a tool, by its plain
name otherwise; a word in front of it that the shell takes for an
assignment (`NAME=…`, `NAME+=…`) refuses the command, and so does a
program word that holds `=`. Every option is spelled whole: a shortened
one, a joined value (`--out=x`, `-ox`), and one the program's work does not
use are refused.

Which turn is a kind, and which path is held: `kinds.py`, which every gate
of this plugin shares.

A refusal is one plain sentence saying what the kind may run. A confined
turn fails closed: a call the gate cannot make sense of is refused.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import re
import shlex
import stat
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
AGENTS = os.path.join(ROOT, "agents")


def _sibling(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: what the gates take from `kinds.py`; a file without them is no rule
SHARED = ("kind_of", "named_any", "spelled", "plugin_name", "places", "defined_here",
          "consumer", "held", "resolved", "within", "within_folded", "claude_home",
          "in_jobs_tmp", "project_roots", "plugin_roots", "under", "below_scratch", "in_store",
          "state_configs")

try:
    KINDS = _sibling("principal_kinds", "kinds.py")
    if not all(callable(getattr(KINDS, n, None)) for n in SHARED):
        raise ImportError("kinds.py")
except BaseException:  # no rule is no decision: the call is blocked
    sys.stderr.write("The plugin's hooks/kinds.py does not load, so this gate blocks every "
                     "call until the plugin is whole again.\n")
    sys.exit(2)

CHECKER = "checker"
COORDINATOR = "coordinator"
#: the kinds that run commands of the store and nothing else
STORE_HELPERS = ("ai-recorder", "comparer", "recorder", "reviewer")
#: of these, the ones that may give a write's payload in the call itself
PAYLOAD_HELPERS = ("ai-recorder", "comparer", "reviewer")
#: of these, the ones that read the store's lists, draws and readings
READING_HELPERS = ("comparer", "reviewer")
#: the one that reads a late write of the AI's side
LATE_HELPER = "reviewer"
#: the one that marks a question it finds to give the user's answer away
LEAK_HELPER = "comparer"
#: the kinds that run nothing in the shell
NO_SHELL = ("clean-reader", "fetcher", "grader", "import-fetcher", "question-reader")
CONFINED = (CHECKER, COORDINATOR) + STORE_HELPERS + NO_SHELL

CHECKER_TOOLS = ("page.py", "read.py", "check.py")
COORDINATOR_TOOLS = ("board.py", "views.py")
#: the store's command, by its plain name
PRINCIPAL = "principal"

#: the checker's one listing, as its definition writes it, over a path of
#: the letters a session's scratch is spelled in
LISTING = re.compile(r"\$\(ls ([A-Za-z0-9_./+-]+)/tabs \| sed -n 's/\\\.md\$//p'\)")
#: the word the listing stands as while the rest is read
SCOPE = "__scope_listing__"

#: outside quotes, each of these makes more than one program, or more than
#: one word of what is written
OPERATORS = set(";&|<>(){}\n\r#~")
PATTERNS = set("*?[")
#: a word the shell takes for an assignment in front of a program
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")

#: the board's modes the coordinator runs: whether each takes a job's id,
#: the options it may take (a path, a value or a flag), and those it must
BOARD_SHAPES = {
    "next": (False, {"--for": "id", "--json": None}, ()),
    "claim": (True, {"--by": "by", "--lease": "token"}, ("--by", "--lease")),
    "done": (True, {"--by": "by", "--result": "path", "--lease": "token", "--helper": "helper"},
             ("--by", "--result", "--lease")),
    "fail": (True, {"--by": "by", "--reason": "reason", "--lease": "token"},
             ("--by", "--reason", "--lease")),
    "status": (False, {"--json": None}, ()),
    "verify": (False, {}, ()),
    "show": (True, {}, ()),
    "lease": (False, {"--by": "by", "--lease": "token"}, ("--by", "--lease")),
}
BOARD_MODES = tuple(BOARD_SHAPES)
#: the board's modes that only read, the checker's
BOARD_READS = ("next", "status", "verify", "show")
#: the modes of the work in hand the coordinator and the checker run: how
#: many words follow the directory, and the options
INHAND_SHAPES = {"list": (0, ()), "add": (1, ("--schedule",)), "done": (1, ())}
#: the acts of `lease`
LEASE_ACTS = ("take", "drop")
#: the reasons the coordinator fails a job it claimed with
COORDINATOR_REASONS = ("refused", "error", "timeout", "helper")
JOB_ID = re.compile(r"[a-z0-9]+-[a-z0-9]+-[a-z0-9]+-[a-z]+")
#: a lease's token, as `board.py lease take` prints it
TOKEN = re.compile(r"[0-9a-f]{16,64}")
#: the first line of a write that gives its payload in the call
HERE_LINE = re.compile(r"principal write --from - <<'([A-Za-z][A-Za-z0-9_]*)'")
#: a question's whole sha256, as `principal drawn` gives it
SHA = re.compile(r"[0-9a-f]{64}")
#: a number of `--from`: an answer, a page
WHOLE = re.compile(r"[1-9][0-9]{0,8}")
VIEWS_PATHS = ("--doc", "--names")
VIEWS_FLAGS = ("--list-only",)
#: a helper's id, as `views.py --helper` takes it
HELPER_ID = re.compile(r"[A-Za-z0-9]{1,64}")
#: jq's options the coordinator may give, and what its program may not name
JQ_FLAGS = set("rcesjaS")
JQ_LONG = ("--raw-output", "--compact-output", "--exit-status", "--slurp", "--join-output",
           "--ascii-output", "--sort-keys")
JQ_PAIRS = ("--arg", "--argjson")
JQ_NAMES = re.compile(r"\benv\b|\$ENV|\binput_filename\b|\$__loc__|\$__prog|\bimport\b"
                      r"|\binclude\b|\bget_search_list\b|\binput_line_number\b"
                      r"|\bget_prog_origin\b|\$JQ_BUILD_CONFIGURATION\b|\bmodulemeta\b")

SAYS = {
    CHECKER: ("a checker runs only page.py, read.py and check.py by their absolute "
              "paths under the plugin's tools directory, with the options and the one "
              "listing its definition gives, writing only under a check directory, and principal "
              "check, board (its modes that read) and inhand, each alone"),
    COORDINATOR: ("a coordinator runs only board.py and views.py by their absolute paths "
                  "under the plugin's tools directory, date -u, sha256sum, mkdir -p and "
                  "jq, each alone, over paths under its own coordinator directory, and principal "
                  "board and inhand, each alone"),
}
SAYS.update({k: "this kind runs only principal write --from a file under the sitting's scratch%s, "
                "principal show%s and principal find, each alone in its call" % (
                    " (or --from - <<'NAME', the payload and a last line NAME)" if k in PAYLOAD_HELPERS else "",
                    (", rows, drawn, reading" if k in READING_HELPERS else "")
                    + (", verdict SHA leak" if k == LEAK_HELPER else "")
                    + (", switch revs late with no --out" if k == LATE_HELPER else ""))
             for k in STORE_HELPERS})
NOTHING = "this kind runs nothing in the shell; its work is done with the tools it was given"


class Refused(Exception):
    """A command the gate will not admit, with why."""


def kind_of(agent, plugin: str, cwd, env, own: str = AGENTS) -> str:
    """The confined kind a turn is, or ''."""
    return KINDS.kind_of(agent, CONFINED, plugin, cwd, env, own)


def scan(command: str, star: bool = False) -> None:
    """Refuse a command that is more than one program: an operator outside
    quotes, an expansion outside single quotes, a backslash, a pattern
    outside quotes (a `*` only where ``star``), an unclosed quote."""
    quote = ""
    for ch in command:
        if quote == "'":
            if ch == "'":
                quote = ""
            continue
        if ch in "$`":
            raise Refused("an expansion or a substitution (%s)" % ch)
        if ch == "\\":
            raise Refused("a backslash outside single quotes")
        if quote == '"':
            if ch == '"':
                quote = ""
            elif ch in "\n\r":
                raise Refused("a line break")
            continue
        if ch in "'\"":
            quote = ch
        elif ch in OPERATORS:
            raise Refused("an operator (%r): one program a call" % ch)
        elif ch in PATTERNS and not (star and ch == "*"):
            raise Refused("a pattern (%r)" % ch)
    if quote:
        raise Refused("an unclosed quote")


def tools_dirs(env) -> list:
    """Where this plugin's tools stand: beside this hook, and under
    `CLAUDE_PLUGIN_ROOT` where it is set."""
    out = [os.path.join(ROOT, "tools")]
    root = env.get("CLAUDE_PLUGIN_ROOT")
    if isinstance(root, str) and root:
        out.append(os.path.join(root, "tools"))
    return [os.path.realpath(d) for d in out]


def is_tool(word: str, names: tuple, env) -> bool:
    """Whether a program word is one of the named tools by its absolute
    path: no `=` in it, an existing file, which is the plugin's own."""
    if not os.path.isabs(word) or "=" in word or "\0" in word:
        return False
    if os.path.basename(word) not in names or not os.path.isfile(word):
        return False
    # a link to the tool, placed where a kind may write, would run the
    # tool beside whatever stands there: the word names the file itself,
    # in a directory that is the plugin's tools directory, links resolved
    if os.path.islink(word):
        return False
    where = os.path.realpath(word)
    if os.path.realpath(os.path.dirname(word)) not in tools_dirs(env):
        return False
    return any(where == os.path.join(d, os.path.basename(word)) for d in tools_dirs(env))


def program(argv: list) -> str:
    """The program word, refusing a command that opens with an assignment."""
    if not argv:
        raise Refused("no program")
    if ASSIGNMENT.match(argv[0]):
        raise Refused("an assignment in front of the program")
    return argv[0]


def parse(args: list, paths=(), values=(), flags=()) -> tuple:
    """A command's words after the program: the positionals, and each
    option with its value, every option spelled whole and known."""
    positional, options = [], []
    i = 0
    while i < len(args):
        word = args[i]
        if word.startswith("-"):
            if word in flags:
                options.append((word, None))
                i += 1
                continue
            if word in paths or word in values:
                if i + 1 >= len(args):
                    raise Refused("%s with no value" % word)
                options.append((word, args[i + 1]))
                i += 2
                continue
            raise Refused("an option its work does not use (%s)" % word)
        positional.append(word)
        i += 1
    return positional, options


def path_in(path: str, names: tuple, cwd, env, star: bool = False, last: bool = False) -> None:
    """Refuse a path that is not held, or not under a directory of one of
    ``names`` below a scratch root; with ``star``, the last component may
    hold one `*`; with ``last``, the path may be that directory itself."""
    if any(ch in path for ch in "*?["):
        head, tail = os.path.split(path)
        if not star or any(ch in head for ch in "*?[") or any(ch in tail for ch in "?[") \
                or tail.count("*") != 1:
            raise Refused("a pattern in a path")
        where = KINDS.held(head, cwd, env)
        where = os.path.join(where, tail) if where else ""
    else:
        where = KINDS.held(path, cwd, env)
    if not where:
        raise Refused("a path outside its scratch (%s)" % path)
    if not any(KINDS.under(where, n, env, last) for n in names):
        raise Refused("a path under no %s directory (%s)" % (" or ".join(names), path))


def no_option_names(pattern: str) -> None:
    """Refuse where a file the shell would list for ``pattern`` (one `*` in
    its last component, or none) is named as an option, `-…`: a view's name
    becomes a tab's, and a tab's a word of `read.py`'s scope."""
    head, tail = os.path.split(pattern)
    try:
        names = os.listdir(head)
    except OSError:
        return
    if any(n.startswith("-") and fnmatch.fnmatchcase(n, tail) for n in names):
        raise Refused("a file named as an option")


def no_link(path: str, env) -> None:
    """Refuse a path that is a link, or passes through one that stands below
    a scratch root or leads there. A link above the roots, as the machine's
    own `/tmp` may be, is not the sitting's to place."""
    here = os.path.normpath(path)
    while True:
        up = os.path.dirname(here)
        if os.path.islink(here):
            stands = os.path.join(os.path.realpath(up), os.path.basename(here))
            if any(KINDS.below_scratch(p, env) is not None
                   for p in (stands, os.path.realpath(here))):
                raise Refused("a link in the file's path")
        if up == here:
            return
        here = up


def no_store_path(args: list, cwd, env) -> None:
    if any(KINDS.in_store(a, env, cwd) for a in args):
        raise Refused("a path of the store")


def payload_here(command: str) -> bool:
    """Whether a command opens as a write that gives its payload in the call,
    which is then held to its one form: the payload stands between the first
    line and the first line that is the name alone, and nothing after it but
    one line end. What the payload holds is the store's to judge."""
    first, _, rest = command.partition("\n")
    opens = HERE_LINE.fullmatch(first)
    if not opens:
        return False
    if "\0" in command:             # a shell drops it: a line of the payload could become the name
        raise Refused("a zero byte in the payload")
    lines = rest.split("\n")
    if lines[-1] == "":
        lines.pop()
    if opens.group(1) not in lines:
        raise Refused("a payload with no last line %s" % opens.group(1))
    if lines.index(opens.group(1)) != len(lines) - 1:
        raise Refused("more after the payload's end")
    return True


def once(args: list, values=(), flags=()) -> tuple:
    """`parse`, each option at most once and no option taken for a value:
    the positionals, and the options by name."""
    positional, options = parse(args, values=values, flags=flags)
    if len(dict(options)) != len(options):
        raise Refused("an option twice")
    for name, value in options:
        if value is not None and (not value or value.startswith("-")):
            raise Refused("%s with no value" % name)
    if "" in positional:
        raise Refused("an empty word")
    return positional, dict(options)


def store_reader(name: str, args: list, kind: str) -> bool:
    """The commands only some kinds have; False where ``name`` is none of
    this kind's."""
    if name == "rows" and kind in READING_HELPERS:
        positional, _ = once(args, values=("--line",), flags=("--all",))
        if len(positional) not in (1, 2):
            raise Refused("principal rows other than one table and at most one id")
    elif name == "drawn" and kind in READING_HELPERS:
        positional, options = once(args, values=("--line", "--from"))
        if (len(positional), "--line" in options) not in ((1, False), (0, True)):
            raise Refused("principal drawn other than one turn or one --line, --from at most once")
        if not WHOLE.fullmatch(options.get("--from", "1")):
            raise Refused("--from other than a number from 1")
    elif name == "reading" and kind in READING_HELPERS:
        positional, _ = once(args, values=("--project", "--price", "--model"),
                             flags=("--propose", "--json", "--by-share"))
        if len(positional) != 1:
            raise Refused("principal reading other than one reading and its options")
    elif name == "verdict" and kind == LEAK_HELPER:
        if len(args) != 2 or not SHA.fullmatch(args[0]) or args[1] != "leak":
            raise Refused("principal verdict other than a question's whole sha and leak, with no option")
    elif name == "switch" and kind == LATE_HELPER:
        positional, options = once(args, values=("--helper", "--node", "--from"))
        if positional != ["revs", "late"] or not {"--helper", "--node"} <= set(options):
            raise Refused("principal switch other than revs late --helper ID --node N [--from K]")
        if not HELPER_ID.fullmatch(options["--helper"]) or not WHOLE.fullmatch(options.get("--from", "1")):
            raise Refused("--helper other than a helper's id, or --from other than a number from 1")
    else:
        return False
    return True


def store_helper(command: str, cwd, env, kind: str) -> None:
    """`principal write --from FILE`, `show ID [--whole]` or `find WORDS`;
    what `payload_here` and `store_reader` admit, for the kinds that have it."""
    if kind in PAYLOAD_HELPERS and payload_here(command):
        return
    scan(command)
    argv = shlex.split(command)
    if program(argv) != PRINCIPAL:
        raise Refused("a program it does not run")
    name, args = (argv[1] if len(argv) > 1 else ""), argv[2:]
    no_store_path(args, cwd, env)
    if name == "write":
        positional, options = parse(args, paths=("--from",))
        if positional or [o for o, _ in options] != ["--from"]:
            raise Refused("principal write other than --from one file")
        path = options[0][1]
        where = KINDS.held(path, cwd, env)
        if not where or not KINDS.below_scratch(where, env):
            raise Refused("a file outside the sitting's scratch (%s)" % path)
        no_link(path, env)
        try:
            st = os.lstat(path)
        except OSError:
            raise Refused("no such file (%s)" % path)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise Refused("no plain file, or one with another name (%s)" % path)
    elif name == "show":
        positional, options = parse(args, flags=("--whole",))
        if len(positional) != 1 or len(options) > 1:
            raise Refused("principal show other than one id, --whole at most once")
    elif name == "find":
        positional, _ = parse(args)
        if not positional:
            raise Refused("principal find with no words")
    elif not store_reader(name, args, kind):
        raise Refused("a command of the store it does not run")


def inhand(args: list, cwd, env) -> None:
    """`list DIR`, `add DIR WORDS [--schedule]` or `done DIR ID`, DIR a
    `$STATE` the state config records."""
    if not args or args[0] not in INHAND_SHAPES:
        raise Refused("a mode of the work in hand it does not run")
    words, flags = INHAND_SHAPES[args[0]]
    positional, options = parse(args[1:], flags=flags)
    if len(positional) != 1 + words or len(options) > 1:
        raise Refused("principal inhand %s other than over the state directory%s"
                      % (args[0], " and one word" if words else ""))
    known = set()
    for data in KINDS.state_configs(env):
        projects = data.get("projects") if data else None
        if isinstance(projects, dict):
            known |= {os.path.realpath(p) for p in projects.values()
                      if isinstance(p, str) and os.path.isabs(p) and "\0" not in p}
    where = KINDS.resolved(positional[0])
    if not where or where not in known:
        raise Refused("a directory that is no recorded state directory (%s)" % positional[0])


def checker(command: str, cwd, env) -> None:
    if SCOPE in command:
        raise Refused("the listing's stand-in word typed")
    found = LISTING.findall(command)
    if len(found) > 1:
        raise Refused("the listing more than once")
    if found:
        command = LISTING.sub(SCOPE, command)
    scan(command, star=True)
    argv = shlex.split(command)
    word = program(argv)
    if word == PRINCIPAL:
        scan(command)                             # no pattern here
        name, rest = (argv[1] if len(argv) > 1 else ""), argv[2:]
        no_store_path(rest, cwd, env)
        if found:
            raise Refused("the listing anywhere but as read.py's --scope")
        if name == "check" and not rest:
            return None
        if name == "board" and rest[:1] and rest[0] in BOARD_READS:
            return board(rest, cwd, env)
        if name == "inhand":
            return inhand(rest, cwd, env)
        raise Refused("a command of the store it does not run")
    if not is_tool(word, CHECKER_TOOLS, env):
        raise Refused("a program outside the sequence")
    name, args = os.path.basename(word), argv[1:]
    if SCOPE in args and name != "read.py":
        raise Refused("the listing anywhere but as read.py's --scope")
    reads = ("check", "coordinator")
    if name == "page.py":
        positional, options = parse(args, paths=("-o",))
        if not positional or [o for o, _ in options] != ["-o"]:
            raise Refused("page.py other than over views, -o once")
        for p in positional:
            path_in(p, reads, cwd, env, star=True)
            no_option_names(p)
        path_in(options[0][1], ("check",), cwd, env)
    elif name == "read.py":
        if not found:
            raise Refused("read.py with a scope other than its listing")
        positional, options = parse(args, paths=("-o", "--scope"))
        if [o for o, _ in options] != ["--scope", "-o"] and \
                [o for o, _ in options] != ["-o", "--scope"]:
            raise Refused("read.py other than --scope its listing and -o once")
        given = dict(options)
        if given["--scope"] != SCOPE or len(positional) != 2 or SCOPE in positional:
            raise Refused("read.py other than a tab list, a tabs directory and its listing")
        listed, tabs = positional
        if found[0] + "/tabs" != tabs:
            raise Refused("the listing of a directory read.py does not read")
        path_in(listed, reads, cwd, env)
        path_in(tabs, ("check",), cwd, env)
        no_option_names(os.path.join(tabs, "*.md"))
        path_in(given["-o"], ("check",), cwd, env)
    else:
        positional, options = parse(args)
        if len(positional) != 1 or options:
            raise Refused("check.py other than over one graph")
        path_in(positional[0], ("check",), cwd, env)


def board(args: list, cwd, env) -> None:
    if not args or args[0] not in BOARD_MODES:
        raise Refused("a mode of the board it does not run")
    mode = args[0]
    takes_id, allowed, required = BOARD_SHAPES[mode]
    positional, options = parse(
        args[1:], paths=tuple(o for o, k in allowed.items() if k == "path"),
        values=tuple(o for o, k in allowed.items()
                     if k in ("id", "by", "reason", "token", "helper")),
        flags=tuple(o for o, k in allowed.items() if k is None))
    named = [o for o, _ in options]
    if len(set(named)) != len(named):
        raise Refused("an option given twice")
    if any(o not in named for o in required):
        raise Refused("board.py %s without %s" % (mode, " and ".join(required)))
    if mode == "lease":
        if positional != ["drop"]:
            raise Refused("board.py lease other than drop: the speaking session takes the "
                          "lease and hands the coordinator its token")
    elif len(positional) != (1 if takes_id else 0):
        raise Refused("board.py %s other than %s" % (
            mode, "a job's id" if takes_id else "with no word but its options"))
    elif takes_id and not JOB_ID.fullmatch(positional[0]):
        raise Refused("a job's id that is not <sitting>-<batch>-<row>-<kind>")
    for option, value in options:
        kind = allowed[option]
        if kind == "path":
            path_in(value, ("coordinator",), cwd, env)
        elif kind == "by" and value != COORDINATOR:
            raise Refused("--by other than coordinator")
        elif kind == "reason" and value not in COORDINATOR_REASONS:
            raise Refused("--reason other than %s" % ", ".join(COORDINATOR_REASONS))
        elif kind == "id" and not JOB_ID.fullmatch(value):
            raise Refused("--for other than a job's id")
        elif kind == "token" and not TOKEN.fullmatch(value):
            raise Refused("--lease other than a lease's token")
        elif kind == "helper" and not HELPER_ID.fullmatch(value):
            raise Refused("--helper other than a helper's id, letters and digits")


def views(args: list, cwd, env) -> None:
    if args[:1] == ["filter"]:
        # the one other shape: a guarded job's filtered views, written under
        # <scratch>/coordinator/filtered/<job id> and nowhere else
        positional, options = parse(args[1:])
        if len(positional) != 1 or options:
            raise Refused("views.py filter other than one out dir")
        path_in(positional[0], ("coordinator",), cwd, env)
        parent, job = os.path.split(os.path.normpath(positional[0]))
        coordinator, filtered = os.path.split(parent)
        if filtered != "filtered" or os.path.basename(coordinator) != "coordinator" \
                or not JOB_ID.fullmatch(job):
            raise Refused("views.py filter other than into <scratch>/coordinator/filtered/"
                          "<job id>")
        return None
    positional, options = parse(args, paths=VIEWS_PATHS, values=("--helper",),
                                flags=VIEWS_FLAGS)
    named = [o for o, _ in options]
    if len(positional) != 1 or named.count("--helper") != 1 or len(named) > 2:
        raise Refused("views.py other than --helper, an out dir and at most one of its "
                      "options")
    path_in(positional[0], ("coordinator",), cwd, env)
    for option, value in options:
        if option == "--helper":
            if not HELPER_ID.fullmatch(value):
                raise Refused("--helper other than a helper's id, letters and digits")
        elif value is not None:
            path_in(value, ("coordinator",), cwd, env)


def jq(args: list, cwd, env) -> None:
    text, files, i = None, [], 0
    while i < len(args):
        word = args[i]
        if text is None and word.startswith("-"):
            if word in JQ_PAIRS:
                if i + 2 >= len(args):
                    raise Refused("%s with no name or value" % word)
                i += 3
                continue
            if word in JQ_LONG or (len(word) > 1 and not word.startswith("--")
                                   and set(word[1:]) <= JQ_FLAGS):
                i += 1
                continue
            raise Refused("a jq option it does not use (%s)" % word)
        if text is None:
            text = word
        else:
            files.append(word)
        i += 1
    if text is None or not files:
        raise Refused("jq other than a program over files")
    if JQ_NAMES.search(text):
        raise Refused("a jq program that names the environment, a file or a module")
    for path in files:
        path_in(path, ("coordinator",), cwd, env)


def coordinator(command: str, cwd, env) -> None:
    scan(command)
    argv = shlex.split(command)
    word, args = program(argv), argv[1:]
    if is_tool(word, ("board.py",), env):
        return board(args, cwd, env)
    if is_tool(word, ("views.py",), env):
        return views(args, cwd, env)
    if word == PRINCIPAL:
        no_store_path(args[1:], cwd, env)
        if args[:1] == ["board"]:
            return board(args[1:], cwd, env)
        if args[:1] == ["inhand"]:
            return inhand(args[1:], cwd, env)
        raise Refused("a command of the store it does not run")
    if word == "date":
        if args[:1] == ["-u"] and (len(args) == 1 or (len(args) == 2 and args[1].startswith("+"))):
            return None
        raise Refused("date other than date -u with a format")
    if word == "sha256sum":
        if args and not any(a.startswith("-") for a in args):
            for path in args:
                path_in(path, ("coordinator",), cwd, env)
            return None
        raise Refused("sha256sum other than over files")
    if word == "mkdir":
        if args[:1] == ["-p"] and len(args) > 1:
            for path in args[1:]:
                path_in(path, ("coordinator",), cwd, env, last=True)
            return None
        raise Refused("mkdir other than mkdir -p of its own directories")
    if word == "jq":
        return jq(args, cwd, env)
    raise Refused("a program it does not run")


def _answer(decision: str, reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


#: the flag that lifts init's terminal rule (item 42); a helper never runs it
CHAT_INIT = "--confirmed-in-chat"
HELPER_INIT = ("a helper may not make the store: init from the chat is the speaking session's, at the "
               "principal's own yes")


#: the first import, at the same yes (item 43, G5b); a helper never runs it. G5b is broad on purpose: it denies
#: every helper command that holds the word, a path under `$SCRATCH/first-import/` among them, so no helper reads
#: the import's own copy of the notebook (a wall worth keeping, judge N4); in a project that does not use the plugin
#: only beside the program's name (`import_here`)
FIRST_IMPORT = "first-import"
HELPER_IMPORT = ("a helper may not import into the store: the first import is the speaking session's, at the "
                 "principal's own yes")


def import_here(call, env, plugin, own, text) -> bool:
    """Whether the import's name counts in a helper's command: always in a project that uses the plugin, for a
    kind of the plugin's, and where the call says no directory; in another project's only beside the program that
    has the command."""
    cwd = call.get("cwd")
    if "principal" in text or "cli.py" in text or not isinstance(cwd, str):
        return True
    agent = call.get("agent_type")
    if isinstance(agent, str) and ":" in agent and (not plugin or agent.startswith(plugin + ":")):
        return True
    return KINDS.consumer(cwd, env) or bool(kind_of(agent, plugin, cwd, env, own))


def helper_init(call, env, plugin, own: str = AGENTS) -> dict:
    """G5 (item 42): a deny where a turn with an `agent_id` (a helper) runs a
    command holding the init flag, wherever it stands in the command, save in
    the payload of a `principal write` in the form `payload_here` admits; else
    None, and the kind dispatch runs after it. It never returns no-opinion
    itself. A turn with `agent_type` and no `agent_id` is a main thread
    (the confined speaker) and gets nothing from it."""
    if not call.get("agent_id"):
        return None
    tool_input = call.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    try:                                          # a payload given in the one form is data: its words run nothing
        if isinstance(command, str) and payload_here(command):
            tool_input = {**tool_input, "command": command.partition("\n")[0]}
    except Refused:                               # not that form: every word counts
        pass
    try:
        text = tool_input if isinstance(tool_input, str) else json.dumps(tool_input)
    except (TypeError, ValueError):
        text = str(tool_input)
    text = re.sub(r"[\\'\"]", "", text)           # quotes and backslashes split no flag
    if FIRST_IMPORT in text and import_here(call, env, plugin, own, text):
        return _answer("deny", HELPER_IMPORT)     # G5b (item 43); first: the command holds the init flag too
    if CHAT_INIT in text:
        return _answer("deny", HELPER_INIT)
    return None


#: build7 B1 (b2): beside the store's own hook, which mints a call record
#: that the command asks first, this gate writes the speaker's record of a
#: first-import, for a call that comes with no call id: a one-use permit `principal first-import` takes within
#: PERMIT_AGE seconds (tools/store/first_import.py `take_permit`). The
#: command's state check reads this version to know the permit is had here.
PERMIT_VERSION = 1
INTERVIEWER = "interviewer"
SPEAKER_IMPORT = ("first-import is the speaking session's, run as the interviewer: a main "
                  "session started as no interviewer may not run it")
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}\Z")


def first_import_alone(command) -> bool:
    """Whether a command is `principal first-import …` alone: its first word a
    program named `principal`, by any path, the second `first-import`, and no
    operator, expansion or pattern anywhere."""
    if not isinstance(command, str):
        return False
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if len(words) < 2 or os.path.basename(words[0]) != "principal" or words[1] != FIRST_IMPORT:
        return False
    return not any(ch in command for ch in OPERATORS | {"$", "`", "\\"})


def speaker_permit(call, env, plugin, own: str = AGENTS) -> dict:
    """B1 (b2): for a main-thread call (no `agent_id`) whose command names
    `first-import`: where it is the interviewer's, alone, a permit is written
    under the store's `s1/permits` and no opinion is given; any other main
    thread is denied. None where the command does not name the word."""
    tool_input = call.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if call.get("agent_id") or not isinstance(command, str) or FIRST_IMPORT not in command:
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    if not any(os.path.basename(a) == "principal" and b == FIRST_IMPORT
               for a, b in zip(words, words[1:])):
        return None                               # the word, not the command: no opinion
    if KINDS.kind_of(call.get("agent_type"), (INTERVIEWER,), plugin, call.get("cwd"), env,
                     own) != INTERVIEWER:
        return _answer("deny", SPEAKER_IMPORT)
    if not first_import_alone(command):
        return _answer("deny", "first-import runs alone in its call: `principal "
                               "first-import …` and nothing else")
    session = call.get("session_id")
    if not isinstance(session, str) or not SESSION.match(session):
        return _answer("deny", "first-import: the session's id cannot be read; nothing is run")
    try:                                          # build10 B2: before any permit is written
        KINDS.principal_config(env)
    except Exception as exc:  # noqa: BLE001 - ValueError, or no reader: no permit
        return _answer("deny", "first-import: PRINCIPAL_CONFIG_DIR is not honoured (%s); nothing "
                               "is run" % exc)
    store = os.path.join(KINDS.store_home(env), "store")
    if not os.path.isdir(store):
        return {}                                 # no store: the command says so itself
    where = os.path.join(store, "s1", "permits")
    try:
        os.makedirs(where, mode=0o700, exist_ok=True)
        import time
        at = time.time()
        path = os.path.join(where, "%s.%d.json" % (session, int(at * 1e6)))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"session": session, "at": at, "agent_type": call.get("agent_type"),
                       "command": command[:400], "version": PERMIT_VERSION}, fh)
    except OSError:
        return _answer("deny", "first-import: the speaker's permit cannot be written; nothing is run")
    return {}


def decide(call, env=None, plugin=None, own: str = AGENTS) -> dict:
    """The permission decision for one Bash call, as the hook's JSON output;
    an empty object for every turn that is not a confined kind."""
    if not isinstance(call, dict):
        return {}
    env = os.environ if env is None else env
    plugin = KINDS.plugin_name() if plugin is None else plugin
    held = helper_init(call, env, plugin, own)
    if held:
        return held
    permit = speaker_permit(call, env, plugin, own)
    if permit is not None:
        return permit
    cwd = call.get("cwd")
    kind = kind_of(call.get("agent_type"), plugin, cwd, env, own)
    if not kind:
        return {}
    tool = call.get("tool_name")
    # only a name plainly of another tool passes by; "", "bash" or "Bash "
    # is read as the shell
    if isinstance(tool, str) and tool.strip() and tool.strip().lower() != "bash":
        return {}
    if kind in NO_SHELL:
        return _answer("deny", NOTHING)
    tool_input = call.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    try:
        if not isinstance(command, str) or not command.strip():
            raise Refused("no command")
        if kind in STORE_HELPERS:
            store_helper(command, cwd, env, kind)
        else:
            {CHECKER: checker, COORDINATOR: coordinator}[kind](command, cwd, env)
    except (Refused, ValueError, TypeError, KeyError) as exc:
        return _answer("deny", "%s; refused: %s" % (SAYS[kind], exc))
    return {}


#: an agent type in input that does not parse
AGENT = re.compile(rb'"agent_type"\s*:\s*"((?:[^"\\]|\\.)*)"')


def raw_helper_init(raw: bytes) -> bool:
    bare = re.sub(rb"[\\'\"]", b"", raw)
    return b'"agent_id"' in raw and (CHAT_INIT.encode() in bare or FIRST_IMPORT.encode() in bare)


def unparsed(raw: bytes) -> dict:
    """Input that does not parse: refused where it names one of the confined
    kinds by any name, or holds both `"agent_id"` and the init flag (G5),
    no opinion otherwise."""
    if raw_helper_init(raw):
        bare = re.sub(rb"[\\'\"]", b"", raw)
        return _answer("deny", HELPER_IMPORT if FIRST_IMPORT.encode() in bare else HELPER_INIT)
    found = AGENT.search(raw)
    if not found:
        return {}
    agent = KINDS.spelled(found.group(1))
    if KINDS.named_any(agent, CONFINED):
        return _answer("deny", "the call cannot be read; nothing is run")
    return {}


def main() -> int:
    plugin = KINDS.plugin_name()
    try:
        raw = sys.stdin.buffer.read()
    except (OSError, ValueError):
        raw = b""
    try:
        call = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError, MemoryError):
        print(json.dumps(unparsed(raw)))
        return 0
    try:
        decision = decide(call, plugin=plugin)
    except Exception:  # pragma: no cover - a confined turn fails closed
        agent = call.get("agent_type") if isinstance(call, dict) else None
        decision = _answer("deny", "the call cannot be read; nothing is run") \
            if (isinstance(agent, str) and KINDS.named_any(agent, CONFINED)) or raw_helper_init(raw) else {}
    print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
