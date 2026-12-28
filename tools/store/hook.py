"""The store's hooks: `principal hook EVENT` (DESIGN §5 lines 140-152, binding rules 1, 2, 5, 8; CONTRACT "Hook protocol").

main(event, stdin_text, env) -> (exit, stdout_json). Always exit 0: a hook that fails says so in its output.

- pre (PreToolUse; Bash, Monitor and the file tools): a shell call running `principal` is recorded in the call record
  (H/calls.bin) and given its call id by `updatedInput` (a write: `PRINCIPAL_CALL=<id> ` prefixed; a read:
  `export PRINCIPAL_CALL=<id>; `), with no permission decision. The line is read as the shell reads it (`Line`): the
  program run counts, not the text; text that is itself run (`sh -c`, a shell's input) is read as shell in its turn, an
  interpreter's never counts. A miss is harmless: with no call id the program refuses (`session.py`). Where a word of the
  line leaves the session's process tree (`LEAVERS`, or a carrier's program that is a variable or `{}`) the program
  could not tell, and every word counts; so too on a home the program does not hold to that test (`session.guarded`).
  Refused (deny): a call holding more than one store write, or a store write that is not the first command
  (rule 1; which commands: `roles.write_act`), or one in the background; any call naming a path under H/store/ or
  H/payload/ (the saved payloads), the call record H/calls.bin or the journal H/journal.bin, by every agent session, the
  speaker too (rule 5: an agent turn by the path test and, in a project that uses the plugin or for a kind of its own,
  the bare names `principal/store`, `principal.db`, `calls.bin`, `journal.bin`, anywhere but in the payload of a
  `principal write --from -`, `_without_payload`;
  the main session by the path test only, each `cd` of the line
  followed, so a session working on the store's code keeps its source); so too the marks under H/switch/ by which the
  notebook gates let one insert pass; any call that may change H/state.json or put a file in H/switch/ (`_changes`); a
  search or a removal that comes to one of the store's files (`_whole_home`; `find` by its whole expression, `_Find`);
  any Bash call running the `hook`
  subcommand, or this file or cli.py for it (the harness runs hooks, no tool call does: a hook prints a session's stored
  view to whoever runs it); any Bash call giving `PRINCIPAL_CALL` (the
  call id is the hook's to give: a command naming its own would take another call's kind); and a call it cannot read.
- post, failure, prompt, stop, start: this session's journal lines are read against its call records: a dead open line
  with no txn died before its commit; a failed line failed; a recorded write with no line never started; a dead open or
  unconfirmed line whose id has a txn landed (struck here, no fault); a stale or refused line is owed. Faults go out at
  once (`STORE FAULT: ...`), owed lines at Stop as a block once a turn (`STORE OWED: ...`), a dead session's lines at
  the next start. The store is read with a 200 ms busy wait; when it cannot be opened the journal alone answers and
  "store unreadable" is added. An unreadable journal is itself a fault (rule 8). A command that answered (refused
  before a journal line) is no "never started".
- post of ArtifactData: each `ordo/*`, `lines/*` document of a set that succeeded is acked (`project.ack`).
  A write by a tool standing in its place (`page_stand_in` of hooks/kinds.py), which hooks/docs-write-gate.py refuses
  before it runs, is acked never and, where it could reach the record (that gate's `reaches`), said: what the page took
  of it cannot be told.

The writes the hook makes for itself (an epoch, a page's ack, a view's ledger) are told apart by their line's `own`: one
that failed is no fault of the session's, bars no command, and is tried again here at each call (`own_writes`).
A fault is told once: its journal line (or call record) is marked `told`. Owed lines are named at every Stop that may
block until retried or withdrawn. Another session's lines are named at a start but never marked told there: the
writer's own hooks still tell it, and a dead session's line is named at each start until retried or withdrawn.
No store here (state.json names no store_id and there is no call record file; the plugin's registry may share
state.json): every event is silent."""
from __future__ import annotations

import glob
import importlib.util
import itertools
import json
import os
import re
import shlex
import sqlite3
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "store"

from . import journal, paths, roles  # noqa: E402
from . import session as sessions  # noqa: E402

HOOK_BUSY_MS = 200
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KINDS_PY = os.path.join(ROOT, "hooks", "kinds.py")
# Which commands are held to rule 1, and which must leave a journal line, is `roles.write_act`'s.
# `principal` as a word or a path's last part, then its subcommand: read in text that is itself run (`Line.text`)
INVOKE = re.compile(r"(?:^|(?<=[\s;&|(`$/'\"]))principal(?=[\s'\"]|$)['\"]?(?:\s+['\"]?([A-Za-z][\w-]*))?")
ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=(?:'[^']*'|\"[^\"]*\"|[^\s;&|]*)\s+")
# the hook run by its file or through cli.py, not by the name `principal`
RUN_HOOK = re.compile(r"([^\s'\"=(]*\bhook\.py)['\"]?\s+['\"]?(?:pre|post|failure|prompt|stop|start)\b"
                      r"|([^\s'\"=(]*\bcli\.py)['\"]?\s+['\"]?hook\b")
HOOK_EVENTS = frozenset({"pre", "post", "failure", "prompt", "stop", "start"})
CALL_NAME = "PRINCIPAL_CALL"
SET_CALL = re.compile(r"\$\{" + CALL_NAME + r":?=")
SHELL_TOOLS = ("Bash", "Monitor")
FILE_WRITERS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
NEVER_GIVEN = ("principal", "import", "carry")    # kinds no call's record is ever given
# programs that run the program named in their words
CARRIERS = frozenset({"env", "command", "exec", "builtin", "nohup", "setsid", "nice", "ionice", "time", "timeout",
                      "gtimeout", "stdbuf", "sudo", "doas", "su", "noglob", "nocorrect", "chroot", "flock", "strace",
                      "systemd-run", "find", "fd", "nix", "nix-shell", "uv", "xargs", "parallel", "watch", "ssh",
                      "script", "eval", "coproc", "trap"})
# of these, the ones whose program is no child of the session's process tree, or another account's: there the program
# itself cannot tell a session (`session.py`), so every word of such a line counts
LEAVERS = frozenset({"ssh", "systemd-run", "su", "sudo", "doas", "chroot"})
LEAVES = re.compile(r"(?<![\w-])(?:" + "|".join(sorted(LEAVERS)) + r")(?![\w-])")
# the options of the others that take the next word: by letter, then the long ones
VALUED = {"env": "uCa", "exec": "a", "timeout": "ks", "gtimeout": "ks", "nice": "n", "ionice": "cnpPu", "time": "of",
          "stdbuf": "ioe", "flock": "wE", "strace": "abeoOpPsSuUEIX", "xargs": "adEILnPsJRS", "parallel": "aCdEIjJLnNPsS",
          "watch": "nq", "script": "EIOBTmo", "uv": "p"}
VALUED_LONG = {b: frozenset(words.split()) for b, words in {
    "env": "--unset --chdir --argv0", "timeout": "--kill-after --signal", "gtimeout": "--kill-after --signal",
    "nice": "--adjustment", "ionice": "--class --classdata --pid --pgid --uid", "time": "--format --output",
    "stdbuf": "--input --output --error", "flock": "--timeout --wait --conflict-exit-code",
    "strace": "--output --user --attach --trace --signal --status --string-limit --columns --env --summary-sort-by",
    "xargs": "--arg-file --delimiter --max-args --max-procs --max-chars --process-slot-var",
    "parallel": "--arg-file --delimiter --max-args --max-procs --max-chars --jobs --timeout --delay --retries --colsep "
                "--joblog --results --halt --tmpdir --workdir --sshlogin --sshloginfile --env --tagstring --load --block",
    "watch": "--interval --equexit", "script": "--echo --log-io --log-in --log-out --log-timing --logging-format --output-limit",
    "uv": "--with --with-editable --with-requirements --python --from --directory --project --package --env-file --group "
          "--extra --index --default-index --index-url --config-file --cache-dir"}.items()}
ATTEMPT_ID = re.compile(r"a[0-9a-f]{12}")      # of a `withdraw`, what the record keeps: as core.attempt makes it, no one's words
KEPT_WORD = re.compile(r"(?:[^\s$`'\"\\]|\$[A-Za-z_]\w*|\$\{[A-Za-z_]\w*\})+")   # of a `--from`, what the record keeps
SKIPPED = re.compile(r"[\d.]+[smhd]?$|[A-Za-z_]\w*=")            # a number, an assignment: before the program
FIND_RUNS = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
FIND_PATHS = frozenset({"-path", "-ipath", "-wholename", "-iwholename"})
FD_RUNS = frozenset({"-x", "-X", "--exec", "--exec-batch"})
SHELLS = re.compile(r"(?:sh|bash|zsh|dash|ksh|fish)$")
INTERPRETERS = re.compile(r"(?:python[\d.]*|pypy[\d.]*|perl|ruby|node|bun|deno|osascript)$")
RUN_WORDS = frozenset({"eval", "xargs", "parallel", "watch", "ssh", "su", "script", "trap"})  # their words, or input, are run
SETTERS = frozenset({"export", "declare", "typeset", "local", "readonly", "read", "mapfile", "readarray", "let",
                     "getopts", "for", "select", "printf", "integer", "vared"})
RESERVED = frozenset({"if", "then", "elif", "else", "fi", "do", "done", "while", "until", "!", "time", "{", "}", "esac"})
# a program's own refusal, seen by the session in the call's output (cli.py `fail`); STORE-FAIL is not among them
ANSWERED = re.compile(r"^(?:REFUSED|STALE|CLEAN-FAIL|USAGE) ", re.M)
NEVER_STARTED_AFTER_S = 60          # another session's recorded write older than this, with no line: never started
EVENT_NAMES = {"pre": "PreToolUse", "post": "PostToolUse", "failure": "PostToolUseFailure",
               "prompt": "UserPromptSubmit", "stop": "Stop", "start": "SessionStart"}


# ---------------------------------------------------------------- shared

_KINDS = None


def kinds_mod():
    """hooks/kinds.py, loaded by its path (it is no package)."""
    global _KINDS
    if _KINDS is None:
        spec = importlib.util.spec_from_file_location("principal_kinds", KINDS_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _KINDS = mod
    return _KINDS


def _home(env):
    return paths.home(env=env)


def store_here(home) -> bool:
    """A store is here when state.json names a store_id (the plugin's registry may keep other keys in the same file)
    or the call record exists (made by `init`)."""
    if os.path.exists(paths.calls_bin(home)):
        return True
    try:
        with open(paths.state_json(home)) as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(st, dict) and bool(st.get("store_id"))


_store_here = store_here


def _out(event, words=None, **extra):
    if not words and not extra:
        return None
    hso = {"hookEventName": EVENT_NAMES[event]}
    if words:
        hso["additionalContext"] = words
    hso.update(extra)
    return {"hookSpecificOutput": hso}


def _deny(reason):
    return _out("pre", permissionDecision="deny", permissionDecisionReason=reason)


def _open_ro(home):
    """The store read-only with the hook's busy wait; (conn, None) or (None, why)."""
    from . import core
    try:
        return core.open_store(home, "ro", busy_ms=HOOK_BUSY_MS), None
    except (roles.StoreFail, sqlite3.Error, OSError) as e:
        return None, str(e) or type(e).__name__


# ---------------------------------------------------------------- pre: the command line read as the shell reads it

class Cmd:
    """One simple command: where it starts, its words dequoted as [(text, start, end)], its assignments, the operator
    that ends it, whether a reserved word stands before its program, whether it is inside `(`, `$(` or a backtick; its
    redirections [(operator, target)], and where the quoted text stands that its input is given in the line."""
    __slots__ = ("start", "words", "assigns", "sep", "reserved", "nested", "redirs", "docs")

    def __init__(self, start, nested):
        self.start, self.nested, self.redirs, self.docs = start, nested, [], []
        self.words, self.assigns, self.sep, self.reserved = [], [], "", False

    def texts(self):
        return [w[0] for w in self.words]


_REDIRECT = re.compile(r"(?:\d+|\{\w+\})?(&>>|&>|<<<|<<-|<<|<>|<&|>>|>\||>&|<(?!\()|>(?!\())")
_OPERATOR = re.compile(r"&&|\|\||;;&|;;|;&|\|&|\||&|;")
_ASSIGNED = re.compile(r"([A-Za-z_]\w*)(?:\[[^\]]*\])?\+?=")


_ANSI = re.compile(r"\\(?:([abeEfnrtv\\'\"?])|x([0-9A-Fa-f]{1,2})|u([0-9A-Fa-f]{1,4})|U([0-9A-Fa-f]{1,8})|([0-7]{1,3}))")
_ANSI_ONE = dict(zip("abeEfnrtv\\'\"?", "\a\b\x1b\x1b\f\n\r\t\v\\'\"?"))


def _ansi(body) -> str:
    """What a `$'...'` says, its escapes read; ValueError where shells read one apart. A zero byte is nothing where it
    is all the text there is, as in `read -d $'\\0'`, and is no text to be read where more stands with it."""
    if re.fullmatch(r"\\(?:0{1,3}|x0{1,2})", body):
        return ""
    out, i = b"", 0
    while i < len(body):
        if body[i] != "\\":
            out, i = out + body[i].encode("utf-8", "surrogatepass"), i + 1
            continue
        m = _ANSI.match(body, i)
        if not m:
            raise ValueError("an escaped word")
        one, x, u, wide, octal = m.groups()
        code = int(x, 16) if x else int(octal, 8) & 255 if octal else int(u or wide, 16) if u or wide else None
        if code == 0:
            raise ValueError("a zero byte in a word")
        out += _ANSI_ONE[one].encode() if one else bytes([code]) if x or octal else chr(code).encode("utf-8", "surrogatepass")
        i = m.end()
    return out.decode("utf-8", "surrogateescape")


class _Loose(str):
    """A word that holds a pattern no quote holds back: the shell may put in its place the names that match it."""


class _Shell:
    """The commands of a shell text; ValueError where it cannot be read (an open quote or backtick), or, without
    `escapes`, where a `$'...'` holds one: which program runs is then judged by the whole text, what it names is not."""

    def __init__(self, text, escapes=False):
        self.escapes = escapes
        self.s, self.n, self.cmds, self.bodies, self.tick = text, len(text), [], [], False
        self.given = []                                       # what its here-documents and here-strings hold
        self.block(0, None, False)

    def block(self, i, close, nested):
        s, n, cmd = self.s, self.n, None

        def end(sep):
            nonlocal cmd
            if cmd is not None:
                cmd.sep = sep
                self.cmds.append(cmd)
                cmd = None
        while i < n:
            ch = s[i]
            if ch in " \t\r":
                i += 1
            elif s.startswith("\\\n", i):
                i += 2
            elif ch == "\n":
                end("\n")
                i = self.here(i + 1)
            elif ch == "#":
                j = s.find("\n", i)
                i = n if j < 0 else j
            elif ch == ")" or (ch == "`" and close == "`"):
                end(ch)
                i += 1
                if ch == close:
                    return i
            elif ch == "(":
                end("(")
                i = self.block(i + 1, ")", True)
            else:
                m = _REDIRECT.match(s, i)
                if m:
                    cmd = cmd or Cmd(i, nested)
                    i = m.end()
                    while i < n and s[i] in " \t":
                        i += 1
                    text, j = self.word(i)
                    if m.group(1) in ("<<", "<<-"):
                        self.bodies.append((text, m.group(1) == "<<-", text != s[i:j], cmd))
                    elif m.group(1) == "<<<":
                        self.given.append(text)
                        if s[i:j] == "'%s'" % text:
                            cmd.docs.append((i, j))
                    else:
                        cmd.redirs.append((m.group(1), text))
                    i = j
                    continue
                m = _OPERATOR.match(s, i)
                if m:
                    end(m.group(0))
                    i = m.end()
                    continue
                cmd = cmd or Cmd(i, nested)
                text, j = self.word(i)
                if j == i:
                    raise ValueError("no word")
                a = None if cmd.words else _ASSIGNED.match(text)
                if a and _ASSIGNED.match(s, i):
                    cmd.assigns.append((a.group(1), text[a.end():]))
                elif not cmd.words and text in RESERVED and s[i:j] == text:
                    cmd.reserved = True
                else:
                    cmd.words.append((text, i, j))
                i = j
        if close:
            raise ValueError("not closed")
        end("")
        return i

    def here(self, i):
        """Past the here-documents that begin at this line; what an unquoted one substitutes is read."""
        for mark, tabs, quoted, cmd in self.bodies:
            start = end = i
            while i < self.n:
                j = self.s.find("\n", i)
                j = self.n if j < 0 else j
                line = self.s[i:j]
                i = min(j + 1, self.n)
                if (line.lstrip("\t") if tabs else line) == mark:
                    break
                end = i
            self.given.append(self.s[start:end])
            if quoted:
                cmd.docs.append((start, end))
            else:
                k = start
                while k < i:
                    if self.s[k] == "\\":
                        k += 2
                        continue
                    got = self.dollar(k) if self.s[k] in "$`" else None
                    k = got[1] if got else k + 1
        self.bodies = []
        return i

    def dollar(self, i):
        """A `$(`, `${` or backtick at i: (its text, where it ends), or None."""
        s = self.s
        if s[i] == "`":
            if self.tick:
                raise ValueError("a backtick inside backticks")
            self.tick = True
            j = self.block(i + 1, "`", True)
            self.tick = False
            if "\\`" in s[i:j]:
                raise ValueError("a backtick inside backticks")
            return "$()", j
        if s.startswith("$((", i):
            j = s.find("))", i)
            if j > 0 and "$(" not in s[i + 2:j] and "`" not in s[i:j]:
                return "$()", j + 2
        if s.startswith("$(", i):
            return "$()", self.block(i + 2, ")", True)
        if s.startswith("${", i):
            j = i + 2
            while j < self.n and s[j] != "}":
                if s[j] == "\\":
                    j += 2
                    continue
                got = self.dollar(j) if s[j] in "$`" else None
                j = got[1] if got else j + 1
            if j >= self.n:
                raise ValueError("not closed")
            return s[i:j + 1], j + 1
        return None

    def word(self, i):
        s, n, out, zero, loose = self.s, self.n, [], None, False
        while i < n:
            ch = s[i]
            if zero is not None and ch not in " \t\r\n;&|()<>":
                raise ValueError("a zero byte in a word")      # one shell joins what follows it, another drops it
            if s.startswith(("<(", ">("), i):
                i = self.block(i + 2, ")", True)
                out.append("$()")
            elif ch in " \t\r\n;&|()<>" or (ch == "`" and self.tick):
                break
            elif ch == "\\":
                if s[i + 1:i + 2] != "\n":
                    out.append(s[i + 1:i + 2])
                i += 2
            elif ch == "'" or s.startswith("$'", i):
                ansi = ch == "$"
                j = i + (2 if ansi else 1)
                k = j
                while k < n and s[k] != "'":
                    k += 2 if ansi and s[k] == "\\" else 1
                if k >= n:
                    raise ValueError("an open quote")
                if ansi and "\\" in s[j:k] and not self.escapes:
                    raise ValueError("an escaped word")
                out.append(_ansi(s[j:k]) if ansi else s[j:k])
                i = k + 1
                zero = i if ansi and k > j and not out[-1] else zero
            elif ch == '"' or s.startswith('$"', i):
                i += 1 if ch == '"' else 2
                while i < n and s[i] != '"':
                    if s[i] == "\\" and s[i + 1:i + 2] in ("$", "`", '"', "\\", "\n"):
                        out.append("" if s[i + 1] == "\n" else s[i + 1])
                        i += 2
                        continue
                    got = self.dollar(i) if s[i] in "$`" else None
                    out.append(got[0] if got else s[i])
                    i = got[1] if got else i + 1
                if i >= n:
                    raise ValueError("an open quote")
                i += 1
            else:
                loose |= ch in "*?[$" or ch == "{" and s[i + 1:i + 2] != "}"
                got = self.dollar(i) if ch in "$`" else None
                out.append(got[0] if got else ch)
                i = got[1] if got else i + 1
        return _Loose("".join(out)) if loose else "".join(out), i


def _base(word):
    return word.rstrip("/").rsplit("/", 1)[-1]


class Inv:
    """One run of `principal`: where, the words after it, whether it is the first command of the line, its own."""
    __slots__ = ("start", "words", "first")

    def __init__(self, start, words, first):
        self.start, self.words, self.first = start, words, first

    @property
    def sub(self):
        return self.words[0] if self.words else ""

    @property
    def act(self):
        return roles.write_act(self.words)


def _program(b, rest, positional=0):
    """Where carrier `b`'s program stands in the words after it: past its options, numbers, assignments and
    `positional` words of its own. An option misread is a miss, which the program refuses."""
    i, letters, long = 0, VALUED.get(b, ""), VALUED_LONG.get(b, ())
    while i < len(rest):
        w = rest[i]
        i += 1
        if w.startswith("--"):
            i += w in long
        elif w.startswith("-") and len(w) > 1:
            k = next((k for k, ch in enumerate(w) if k and ch in letters), None)
            i += k is not None and k == len(w) - 1
        elif SKIPPED.match(w):
            pass
        elif positional:
            positional -= 1
        else:
            return i - 1
    return len(rest)


def _option_text(rest, letter, long):
    """The word given to an option whose value is itself run, `-c TEXT`, `-qc TEXT`, `-cTEXT`, `--command=TEXT`, with
    what follows it: [text, ...]; None where it is not there."""
    for i, w in enumerate(rest):
        if w == long:
            return rest[i + 1:]
        if w.startswith(long + "="):
            return [w.split("=", 1)[1]] + rest[i + 1:]
        m = re.match(r"-[A-Za-z]*?" + letter, w)
        if m:
            return ([w[m.end():]] if w[m.end():] else []) + rest[i + 1:]
    return None


def _nix_runs(rest) -> bool:
    """`nix run PKG -- ARGS`: the program is the package's own and stands nowhere in the line."""
    head = rest[:rest.index("--")] if "--" in rest else rest
    return "run" in head and not any(w in ("-c", "--command") for w in head)


def _carried(b, rest):
    """What carrier `b` runs: (words, None) of a program, or (None, text) of a shell's text; `(None, None)` where it runs
    its input."""
    if b in ("find", "fd"):
        names = FIND_RUNS if b == "find" else FD_RUNS
        return [(rest[i + 1:], None) for i, w in enumerate(rest) if w in names]
    if b == "eval":
        return [(None, " ".join(rest))]
    if b == "trap":
        return [(None, w) for w in rest if not w.startswith("-")][:1]
    if b == "command" and re.match(r"-[pvV]*[vV]", rest[0] if rest else ""):
        return []                                             # it says where the program is and runs nothing
    if b == "coproc" and "{" in rest:
        return [(rest[rest.index("{") + 1:], None)]
    if b == "nix":
        got = next((rest[i + 1:] for i, w in enumerate(rest) if w in ("-c", "--command")), None)
        return [(got, None)] if got else []
    if b == "nix-shell":
        return [(None, rest[i + 1]) for i, w in enumerate(rest[:-1]) if w in ("--run", "--command")]
    if b == "uv":
        k = next((k for k, w in enumerate(rest) if w in ("run", "x")), len(rest))
        rest = rest[k + 1:]
    if b == "env":
        got = _option_text(rest[:_program(b, rest) + 1], "S", "--split-string")
        if got:
            return [(None, " ".join(got + rest[_program(b, rest) + 1:]))]
    if b == "script":
        got = _option_text(rest, "c", "--command")
        if got:
            return [(None, got[0])]
    own = 1 if b in ("flock", "script") else 0
    k = _program(b, rest, own)
    got = rest[k:]
    if b == "flock":
        for i, w in enumerate(rest[:k]):
            if w in ("-c", "--command") and rest[i + 1:]:
                return [(None, " ".join(rest[i + 1:]))]
    if b == "watch":
        return [(None, " ".join(got))]
    if b == "parallel":
        k = next((k for k, w in enumerate(got) if w.startswith(":::")), len(got))
        return [(None, " ".join(got[:k]))] if k else [(None, w) for w in got[1:]] or [(None, None)]
    return [(got, None)] if got else []


class _Runs:
    """Where a command text runs `principal`: `hits` [(depth, the words after it)], depth 0 being the text's own
    commands. `leaves`: some of it is run outside the session's process tree, or it nests too deep to be told."""

    def __init__(self, command):
        self.command, self.hits, self.leaves, self.fed, self.left = command, [], False, False, 200
        self.shell(command, 0)

    def shell(self, text, depth):
        self.left -= 1
        if depth > 8 or self.left < 0:
            self.leaves = True
            return
        before, self.fed = self.fed, False
        try:
            sh = _Shell(text)
            cmds, given = [c.texts() for c in sh.cmds], sh.given
        except (ValueError, RecursionError):                  # unreadable: whatever stands where a command may begin
            self.leaves |= bool(LEAVES.search(text))
            cmds, given = [], []
            for part in re.split(r"[;&|(`\n]", text):
                words = [w.strip("'\"") for w in part.split()]
                while words and (words[0] in RESERVED or not words[0] or _ASSIGNED.match(words[0])):
                    words = words[1:]
                cmds.append(words)
        for words in cmds:
            self.words(words, depth)
        if self.fed:                                          # a shell reads its input: what the line may give it
            for words in cmds:
                given = given + [" ".join(words[1:])] + [w for w in words[1:] if re.search(r"\s", w)]
            for t in dict.fromkeys(given):
                if "principal" in t:
                    self.shell(t, depth + 1)
        self.fed = before

    def _untold(self, b, prog) -> bool:
        """Whether carrier `b`'s program is a variable or what `{}` stands for, with `principal` in the words it is given
        (of `xargs` and `parallel`, whose input is words too, anywhere in the line): it may be one of LEAVERS."""
        name = _base(re.sub(r"\$\{[^}]*\}", "$", prog[0])) if prog else ""
        return ("$" in name or "{}" in name) and "principal" in (
            self.command if b in ("xargs", "parallel") else " ".join(prog[1:]))

    def words(self, words, depth):
        while words and words[0].startswith("-"):             # `time -p`
            words = words[1:]
        if not words:
            return
        if depth and "{}" in words[0]:                        # `xargs -I{} sh -c '{} ...'`
            self.leaves |= self._untold("sh", words)
        b, rest = _base(words[0]), words[1:]
        if b == "principal":
            self.hits.append((depth, rest))
        elif b in CARRIERS:
            if any(_base(w) in LEAVERS for w in words) or (b == "nix" and _nix_runs(rest)):
                self.leaves = True
                return
            for prog, text in _carried(b, rest):
                self.leaves |= self._untold(b, prog if prog is not None else (text or "").split())
                if prog is not None:
                    self.words(prog, depth)
                elif text is None:
                    self.fed = True
                else:
                    self.shell(text, depth + 1)
        elif b in ("source", "."):
            self.fed |= rest[:1] != [] and (rest[0].startswith("/dev/") or "$(" in rest[0])
        elif SHELLS.match(b):
            self._sh(rest, depth)
        elif INTERPRETERS.match(b):
            self._interpreter(rest, depth)

    def _sh(self, rest, depth):
        i = 0
        while i < len(rest):
            w = rest[i]
            i += 1
            if re.match(r"-[A-Za-z]*c$", w):
                rest = [x for k, x in enumerate(rest[i:]) if k or not x.startswith("-")]
                text = rest[0] if rest else ""
                self.fed |= "{}" in text                      # what `xargs` puts there
                if re.search(r"\$\{?[@*\d]", text):           # its own words are run, from `$0` or `$1` on
                    self.words(rest[1:], depth)
                    self.words(rest[2:], depth)
                return self.shell(text, depth + 1)
            if w in ("-", "-s") or w.startswith("/dev/"):
                break
            if re.match(r"[-+][A-Za-z]*[oO]$|--(?:rcfile|init-file)$", w):
                i += 1
            elif not w.startswith(("-", "+")):
                if _base(w) == "principal":
                    self.hits.append((depth, rest[i:]))
                return
        self.fed = True

    def _interpreter(self, rest, depth):
        """The script it is given counts, by its name; the text it is given never does: a word there may be anything."""
        i = 0
        while i < len(rest):
            w = rest[i]
            i += 1
            if re.match(r"-[A-Za-z]*[ceE]$|--eval$", w) or w == "-" or w.startswith("/dev/"):
                break
            if w == "-m":
                return
            if w in ("-W", "-X", "-r", "--require", "-I"):
                i += 1
            elif not w.startswith("-"):
                if _base(w) == "principal":
                    self.hits.append((depth, rest[i:]))
                return
        self.leaves |= bool(LEAVES.search(self.command))


class Line:
    """A command line judged by the programs it runs (`_Runs`): with no run of `principal` there is none in it (`invs`
    empty). `text`: some of its text is itself run (`sh -c`, `eval`, a shell or an interpreter reading its input,
    `xargs`), or it cannot be read as shell; the paths and the call id are then looked for in its whole text, and once it
    has a run so are the others, failing closed: the call id given it would reach a hidden second write.
    `narrow` False: every word counts. So it is on a home where the program itself does not tell a session from the
    terminal (`session.guarded`): what is passed over here nothing else would stop."""

    def __init__(self, command, narrow=True):
        self.command = command or ""
        self.text, self.inner, self.runs_hook, self.hook_files, self.unread = False, [], False, [], False
        in_text = self._every_word()
        runs = _Runs(self.command)
        if narrow and not runs.hits and not runs.leaves:
            self.invs = []
            return
        seen, none = [v.sub for v in in_text], not self.invs
        for depth, words in runs.hits:                        # those the words of the line did not show
            sub = words[0] if words else ""
            if depth and sub in seen:
                seen.remove(sub)
            elif depth or none:
                self.invs.append(Inv(len(self.command), words, False))

    def _hook_text(self):
        self.hook_files += [a or b for a, b in RUN_HOOK.findall(self.command)]

    def _every_word(self):
        """`invs` by every word of a carrier's line, and by the whole text where some of it is run; those of the text."""
        try:
            self.cmds = sorted(_Shell(self.command).cmds, key=lambda c: c.start)
        except (ValueError, RecursionError):
            self.cmds, self.text, self.unread = [], True, True
            i = first_command_start(self.command)
            self.invs = [Inv(m.start(), [m.group(1)] if m.group(1) else [],
                             _program_at(self.command, i, m.start())) for m in INVOKE.finditer(self.command)]
            self._hook_text()
            return self.invs
        self.top = [c for c in self.cmds if not c.nested]
        self.invs, spans = [], []
        for c in self.cmds:
            words = c.texts()
            if not words:
                continue
            carrier = _base(words[0]) in CARRIERS or SHELLS.match(_base(words[0])) or \
                INTERPRETERS.match(_base(words[0]))
            for k in (range(len(words)) if carrier else (0,)):
                b, rest = _base(words[k]), words[k + 1:]
                if b == "principal":
                    while rest[:1] == ["--"]:
                        rest = rest[1:]
                    first = k == 0 and not c.reserved and c is self.cmds[0] and not c.nested
                    self.invs.append(Inv(c.start if first else c.words[k][1], rest, first))
                    spans.append(c.words[k][1:])
                elif b in ("hook.py", "store.hook", "cli.py", "store.cli"):
                    if rest[:1] == ["hook"] if b.endswith(("cli.py", ".cli")) else rest[:1] != [] and rest[0] in HOOK_EVENTS:
                        self.runs_hook |= b.startswith("store.")
                        self.hook_files += [words[k]] if b.endswith(".py") else []
                self._runs_text(b, rest)
        in_text = []
        if self.text:
            self._hook_text()
            in_text = [Inv(m.start(), [m.group(1)] if m.group(1) else [], False)
                       for m in INVOKE.finditer(self.command)
                       if not any(a <= m.start() < b for a, b in spans)]
            self.invs = sorted(self.invs + in_text, key=lambda v: v.start)
        return in_text

    def _runs_text(self, b, rest):
        shell = SHELLS.match(b)
        if b in RUN_WORDS:
            self.text = True
            self.inner.append(" ".join(rest))
        elif b in ("source", "."):
            self.text |= rest[:1] != [] and (rest[0].startswith("/dev/") or "$(" in rest[0])
        elif shell and any(re.match(r"-[A-Za-z]*c$", w) for w in rest):
            k = next(k for k, w in enumerate(rest) if re.match(r"-[A-Za-z]*c$", w))
            self.text = True
            self.inner += [w for w in rest[k + 1:] if not w.startswith("-")][:1]
        elif shell or INTERPRETERS.match(b):
            for w in rest:
                if not shell and re.match(r"-[A-Za-z]*[ceE]$|--eval$", w):
                    break
                if w in ("-", "-s") or w.startswith("/dev/"):
                    break
                if w == "-m" or not w.startswith("-"):
                    return                                     # a script or a module: its own text is not here
            self.text = True

    def runs_a_hook(self, env, cwd):
        """Whether the line runs the store's hook by its file, or cli.py for it: a file that, from the call's directory
        and each `cd`, ends in `store/hook.py` or `store/cli.py`. Where that cannot be told, yes."""
        if self.runs_hook or any(v.sub == "hook" for v in self.invs):
            return True
        if not self.hook_files:
            return False
        cmds, unread = list(self.cmds), False
        for inner in self.inner:
            try:
                cmds += _Shell(inner).cmds
            except (ValueError, RecursionError):
                unread = True
        at, unknown, names = _places(cmds, env, cwd)
        unknown |= unread
        unknown |= not at or (not self.cmds and bool(re.search(r"\b(?:cd|pushd|chdir)\b", self.command)))
        for f in self.hook_files:
            f = os.path.expanduser(_expand(f, names, env))
            if "$" in f or (unknown and not os.path.isabs(f)):
                return True
            for p in [os.path.join(d, f) for d in at or ["/"]]:
                if any(q.endswith(("/store/hook.py", "/store/cli.py")) for q in (os.path.normpath(p), os.path.realpath(p))):
                    return True
        return False

    def names_call(self):
        """Whether the line gives or takes the call id: it is the hook's to give."""
        if self.text:
            return CALL_NAME in self.command
        if SET_CALL.search(self.command):
            return True
        for c in self.cmds:
            if any(name == CALL_NAME or CALL_NAME in value for name, value in c.assigns):
                return True
            words = c.texts()
            p = _base(words[0]) if words else ""
            if p in SETTERS and not (p == "printf" and "-v" not in words) and any(
                    re.match(CALL_NAME + r"\b", w) for w in words[1:]):
                return True
            if p in CARRIERS and any(w.startswith(CALL_NAME + "=") for w in words[1:]):
                return True
        return False

    def _after(self, seps):
        """The operators after the first command, while they are among `seps`, and the one that ends the run."""
        got = []
        for c in self.top:
            got.append(c.sep)
            if c.sep not in seps:
                break
        return got

    def in_background(self):
        """Whether the first command is put in the background by `&`."""
        return bool(self.cmds) and self._after(("&&", "||", "|", "|&"))[-1:] == ["&"]

    def one_pipeline(self):
        """Whether the line is its first command alone, or piped on, so that what it printed is that command's."""
        return bool(self.cmds) and len(self.cmds) == len(self.top) == len(self._after(("|", "|&")))


def invocations(command: str) -> list:
    """[(start, subcommand)] of each `principal` the command runs."""
    return [(v.start, v.sub) for v in Line(command).invs]


def short(command: str) -> str:
    """What the call record keeps of a command: `principal SUB` of each run, `; ` between them, SUB `?` where it is no
    command of the program's; of a write the word after `--from` or `--retry` too, so that one that failed can be told
    (with a variable's name, `$NAME`, in it: that is no one's words; what a `$(` or a default holds may be).
    Of a `withdraw`, the attempt's id where its first word is one written out, so that `found_landed` tells one from another.
    No other word, no payload: a here-document's may be the owner's own. Of its own output it makes the same again."""
    line = Line(command)
    invs = line.invs or [Inv(m.start(), [m.group(1)] if m.group(1) else [], False) for m in INVOKE.finditer(command or "")]
    out = []
    for v in invs or [Inv(0, [], False)]:
        s = "principal " + (v.sub if v.sub in roles.COMMAND_WORDS else "?")
        if v.sub == "withdraw":
            s += "".join(" " + w for w in v.words[1:2] if ATTEMPT_ID.fullmatch(w))
        elif v.act == "journaled":
            for i, w in enumerate(v.words[1:], 1):
                k, eq, val = w.partition("=")
                val = val if eq else "".join(v.words[i + 1:i + 2])
                if k in ("--from", "--retry") and KEPT_WORD.fullmatch(val):
                    s += (" %s %s" % (k, val))[:journal.COMMAND_MAX - len(s)]
                    s = re.sub(r"\$(?:\{\w*)?$", "", s)        # a name cut inside its `${`: no shell reads it again
                    break
        if s not in out and len("; ".join(out + [s])) <= journal.COMMAND_MAX:
            out.append(s)
    return "; ".join(out)


def first_command_start(command: str) -> int:
    """Where the first command's program word begins: leading blanks and VAR=value assignments skipped."""
    i = len(command) - len(command.lstrip())
    while True:
        m = ASSIGN.match(command, i)
        if not m:
            return i
        i = m.end()


def _program_at(command: str, i: int, start: int) -> bool:
    """Whether the invocation found at `start` is the program word beginning at `i` (a path to it counts)."""
    if start == i:
        return True
    word = command[i:start]
    bare = word.rstrip("'\"")
    return not re.search(r"[\s;&|()`]", word) and (bare == "" or bare.endswith("/"))


def write_shape(command, background=False):
    """None when the call may run; else why it is refused (rule 1)."""
    line = command if isinstance(command, Line) else Line(command)
    prose = " If this is text and no command, put it in a file and run the file." if line.text else ""
    for v in line.invs:
        if re.search(r"[$`*?\[{]", v.sub):
            return "the word after `principal` is not written out; name the command itself." + prose
    writes = [v for v in line.invs if v.act]
    if len(writes) > 1:
        return "more than one store write in one call (%s); one write a call: a batch is many ops in one write.%s" % (
            ", ".join(v.sub for v in writes), prose)
    if writes:
        if not writes[0].first:
            return ("`principal %s` is not the first command of the call (a loop, `;`, `&&` or a pipe into it); run it "
                    "alone, first, with its payload from `--from FILE` or a here-document.%s" % (writes[0].sub, prose))
        if background or line.in_background():
            return ("`principal %s` may not run in the background: what became of it would not be seen; run it in "
                    "the foreground" % writes[0].sub)
    return None


def _path_words(command: str, run=False) -> list:
    """The words of a command that may be paths; with `run`, the pieces of quoted text too (it is run)."""
    try:
        words = shlex.split(command, comments=False, posix=True)
    except ValueError:
        words = command.split()
    out = []
    for w in words:
        out.append(w)
        for sep in ("=", ":"):
            if sep in w:
                out.append(w.split(sep, 1)[1])
        for piece in re.split(r"[;&|<>()`'\",\s]" if run else r"[;&|<>()`]", w):
            if piece and piece != w:
                out.append(piece)
    return list(dict.fromkeys(out))


def _expand(word, names, env):
    """`$NAME` and `${NAME}` by the line's own assignments, then the environment, `${NAME:-WORD}` by WORD where the name
    has none; what is not known stays."""
    def given(m):
        v = names.get(m.group(1), env.get(m.group(1)))
        return v if isinstance(v, str) and (v or not m.group(2)) else m.group(3)

    def put(m):
        k = m.group(1) or m.group(2)
        v = names.get(k, env.get(k))
        return v if isinstance(v, str) else m.group(0)
    return re.sub(r"\$(?:\{(\w+)\}|(\w+))", put, re.sub(r"\$\{(\w+)(:?)[-=]([^{}]*)\}", given, word))


def _cd_to(words):
    """Where a command's words change the directory to, or None where they do not."""
    while words and _base(words[0]) in ("builtin", "command"):
        words = words[1:]
    if words and words[0] in ("cd", "pushd", "chdir") and "-" not in words:
        args = [w for w in words[1:] if w != "--" and not re.match(r"[-+]\w*$", w)]
        if args or len(words) == 1:
            return args[-1] if args else "~"
    return None


def _places(cmds, env, cwd):
    """(directories a relative path of the line may be read from, whether one of them cannot be told, the line's own
    variables): the call's directory and each `cd`, `pushd` or `-C DIR` after it. None is ever dropped: what a
    subshell or `||` leaves behind is not worked out."""
    at, unknown, names = [cwd] if isinstance(cwd, str) and cwd else [], False, {}
    for c in cmds:
        for name, value in c.assigns:
            names[name] = _expand(value, names, env)
        words = c.texts()
        moved = _cd_to(words)
        to = [] if moved is None else [moved]
        for a, b in zip(words[1:], words[2:]):
            if a in ("-C", "--directory", "--chdir"):
                to.append(b)
        to += [w.split("=", 1)[1] for w in words[1:] if w.startswith(("--directory=", "--chdir="))]
        for d in to:
            d = os.path.expanduser(_expand(d, names, env))
            if "$" in d:
                unknown = True
                continue
            new = [d] if os.path.isabs(d) else [os.path.join(b, d) for b in at]
            if not new:
                unknown = True
            for p in new:
                for q in (sorted(glob.glob(_negated(p)))[:50] if re.search(r"[*?\[]", p) else [p]):
                    if q not in at:
                        at.append(q)
    return at, unknown, names


# A pattern is read here as find, grep, ripgrep and the shell read it, not as Python's fnmatch does: `[^x]` is `[!x]`, a
# backslash makes the next letter plain, a set may hold a class (`[[:alpha:]]`).

_SET = re.compile(r"([!^]?)(\]?(?:\[[:.=].*?[:.=]\]|\\.|[^\]\\])*)\]", re.S)


def _negated(pat) -> str:
    """The pattern as Python's glob has it: each `[^` as `[!`, a set with a class or a backslash in it as any letter."""
    return re.sub(r"\[" + _SET.pattern, lambda m: "?" if re.search(r"\\|\[[:.=]", m.group(2)) else "[%s%s]" % (
        m.group(1) and "!", m.group(2)), pat, flags=re.S)


def _glyphs(pat) -> list:
    """A pattern's parts: `*`, `?`, a set as (whether it is of the others, [(first, last)]), a letter as a set of one;
    None: one letter, which cannot be told."""
    out, i = [], 0
    while i < len(pat):
        ch, i = pat[i], i + 1
        m = _SET.match(pat, i) if ch == "[" else None
        if m:
            neg, body, i = m.group(1), m.group(2), m.end()
            spans = [(a, b or a) for a, b in re.findall(r"(.)(?:-(.))?", body, re.S)]
            odd = "\\" in body or re.search(r"\[[:.=]", body) or any(a > b for a, b in spans)
            out.append(None if odd else (bool(neg), spans))
        elif ch == "*":
            out += ["*"] if out[-1:] != ["*"] else []
        elif ch == "?":
            out.append("?")
        else:
            if ch == "\\" and i < len(pat):
                ch, i = pat[i], i + 1
            out.append((False, [(ch, ch)]))
    return out


def _fits(name, pat, sure=False, fold=False) -> bool:
    """Whether a pattern may match a name, in either case; with `sure`, only where it does for certain, in the case it is
    written in unless `fold`: what leaves a file out of a search must be sure, what lets it in need not be."""
    parts = _glyphs(pat)

    def whole(fold):
        def one(p, ch):
            if p == "?" or p is None:
                return p == "?" or not sure
            forms = {ch, ch.lower(), ch.upper()} if fold else {ch}
            return p[0] != any(a <= c <= b for a, b in p[1] for c in forms)
        i = k = 0
        star = back = -1
        while i < len(name):
            if k < len(parts) and parts[k] == "*":
                star, back, k = k, i, k + 1
            elif k < len(parts) and one(parts[k], name[i]):
                i, k = i + 1, k + 1
            elif star >= 0:
                back += 1
                i, k = back, star + 1
            else:
                return False
        return all(p == "*" for p in parts[k:])
    return whole(fold) if sure else whole(False) or whole(True)


def _glob_reaches(word, base, env, names_only=False, leaves=None) -> bool:
    """Whether a pattern can match what `in_store` holds: a directory of the store's, what is under it, or one of its
    files; or one of `leaves`, by where they stand in the home. After a `**`, only
    where it goes on to name one of the store's own files, or, as a shell reads it, matches one. `names_only` (the Glob
    tool): a last `*` that lists the home itself is let through."""
    if not re.search(r"[*?\[{]", word):
        return False
    p = os.path.expanduser(re.sub(r"\{[^{}]*\}", "*", word))
    if not os.path.isabs(p):
        if not base:
            return False
        p = os.path.join(base, p)
    pat = os.path.normpath(p).split("/")
    for h in set(_homes(env)):
        for leaf in leaves or kinds_mod().STORE_LEAVES + GATE_FILES:
            root = os.path.join(h, leaf).split("/")
            if not names_only and "**" in pat and _parts_match(root, pat, dots=True):
                return True
            for k, r in enumerate(root):
                if k >= len(pat):
                    break
                if pat[k] == "**":
                    if not leaves and re.search(r"principal\.db|calls\.bin|journal\.bin|page-word\.json|/payload/|line-open\.json"
                                                r"|line-done-", "/".join(pat[k:]).casefold()):
                        return True
                    break
                if not _fits(r, pat[k]):
                    break
            else:
                if not (names_only and len(pat) == len(root) and pat[-1] == "*"):
                    return True
        if not leaves and not names_only and "**" in pat and any(
                _parts_match(os.path.join(h, f).split("/"), pat, dots=True) for f in STORE_FILES):
            return True
    return False


# A search of all that is under a directory prints what the store's files hold, though it names none of them. The home
# itself may be named (`ls`, state.json), so a search is told from a listing: by the tool, or by the program and its options.

GREPS = re.compile(r"(?:[efgz]|bz|xz|zstd)?grep$")
SEEKERS = frozenset({"rg", "ag", "ack", "ugrep", "ug"})             # these search what is below with no option for it
# the options that take a value: letters of grep and of the others, and long ones, whose value may be the next word
GREP_VALUED, SEEK_VALUED = "ABCDdefm", "ABCEMTdefgjmrt"
LONG_VALUED = frozenset("--after-context --before-context --context --regexp --file --glob --iglob --type --type-not --max-count "
                        "--max-depth --include --exclude --exclude-dir --replace --threads --sort --max-columns "
                        "--binary-files --devices --directories --label --ignore-file --encoding".split())
# files the store's home holds, by where they stand in it: what a pattern is tested against
STORE_FILES = ("store/principal.db", "store/principal.db-wal", "store/page-word.json", "journal.bin", "calls.bin",
               "payload/a0123456789ab.json")
# one of each of kinds.SWITCH_MARKS: no secret, and a removal or a change of it opens or shuts a gate
GATE_FILES = ("switch/line-open.json", "switch/line-done-0123456789ab.json")
# programs that take away or move what they name with all that is under it
REMOVERS = frozenset({"rm", "mv", "trash", "trash-put", "rmtrash", "srm"})


class Said(str):
    """A refusal's words, whole, where the call names no path of the store's: `names_store`."""


def _homes(env) -> tuple:
    """The store's home, resolved, and as it is given."""
    home = kinds_mod().store_home(env)
    return home, os.path.abspath(os.path.expanduser(env.get("PRINCIPAL_HOME") or os.path.join("~", ".claude", "principal")))


def _stands(env) -> bool:
    """Whether a store stands on this machine: with none there is nothing a search could print or a removal lose."""
    return any(os.path.lexists(os.path.join(h, leaf)) for h in _homes(env) for leaf in ("store", "payload"))


def _tail(full, top):
    """The path from `top` down to `full`, `.` where they are one, None where it is not under it; as `full` spells it."""
    if not kinds_mod().within_folded(full, top):
        return None
    return "/".join(full.rstrip("/").split("/")[len([p for p in top.split("/") if p]) + 1:]) or "."


def _below(top, env, hidden=True):
    """The path from `top` down to the store's home where `top` is the home or above it, `.` for the home itself; else
    None. `hidden` False: None too where the way down has a directory whose name begins with a dot."""
    for h in _homes(env):
        for p in (os.path.realpath(top), os.path.normpath(top)):
            down = _tail(h, p)
            if down and (hidden or not any(s.startswith(".") and s != "." for s in down.split("/"))):
                return down
    return None


def _braces(word) -> list:
    """A pattern's `{a,b}` written out; past six of them, or 200 patterns, one pattern of everything."""
    out, more = [word], word.count("{") <= 6
    while more and len(out) <= 200:
        more = False
        for k, w in enumerate(out):
            m = re.search(r"\{([^{}]*)\}", w)
            if m:
                out[k:k + 1], more = [w[:m.start()] + alt + w[m.end():] for alt in m.group(1).split(",")], True
                break
    return ["**"] if len(out) > 200 or word.count("{") > 6 else out


def _parts_match(path, pat, dots=False, sure=False) -> bool:
    """A path's names against a pattern's, `**` any number of them; `dots`: as a shell, for which no `*` begins a hidden
    name; `sure`: as `_fits` has it."""
    if not pat:
        return not path
    if pat[0] == "**":
        while pat[1:2] == ["**"]:
            pat = pat[1:]
        if not pat[1:]:
            return bool(path) and not (dots and any(p.startswith(".") for p in path))
        for k in range(len(path) + 1):
            if _parts_match(path[k:], pat[1:], dots, sure):
                return True
            if dots and path[k:k + 1] and path[k].startswith("."):
                return False
        return False
    return bool(path) and not (dots and path[0].startswith(".") and not pat[0].startswith(".")) and \
        _fits(path[0], pat[0], sure) and _parts_match(path[1:], pat[1:], dots, sure)


def _glob_takes(path, g, sure=False) -> bool:
    """ripgrep's rule: a pattern with no `/` but a last one is of the name, at any depth; another is of the whole path."""
    pat = [p for p in g.split("/") if p]
    return _parts_match(path.split("/"), pat if "/" in g.rstrip("/") else ["**"] + pat, sure=sure)


def _held_to(globs, rels) -> bool:
    """Whether a search held to `globs` (`!g` leaves out; the last that matches decides) comes to one file of the store's:
    `rels`, its path from where the search begins and from where it is run (None: not known), since a tool may read a
    pattern from either: one that lets in counts from either, one that leaves out only from both."""
    said, kept = None, False
    for g in (g for w in globs for g in _braces(w)):
        if g.startswith("!"):
            if all(r and any(_glob_takes("/".join(r.split("/")[:k + 1]), g[1:], sure=True) for k in range(r.count("/") + 1))
                   for r in rels):
                said = False
        else:
            kept = True
            if any(r and _glob_takes(r, g) for r in rels):
                said = True
    return not kept if said is None else said


def _globbed(globs, down, at, env) -> bool:
    """`_held_to` of each file of the store's; `down`: the home's path from where the search begins, `at`: where it is run."""
    home = _homes(env)[0]
    for f in STORE_FILES:
        rel = os.path.normpath(os.path.join(down, f))
        full, base = os.path.join(home, f), os.path.realpath(at) if at else None
        run = None if base is None else os.path.relpath(full, base) if kinds_mod().within(full, base) else full.lstrip("/")
        if _held_to(globs, (rel, run)):
            return True
    return False


def _tool_globs(glob_, kind) -> list:
    """What the Grep tool is held to: its `glob`, which may be several parted by spaces or commas, and its `type`, which
    ripgrep leaves aside where a glob lets the file in or out."""
    globs = [g for w in (glob_.split() if isinstance(glob_, str) else ()) for g in ([w] if "{" in w else w.split(",")) if g]
    if isinstance(kind, str) and kind and all(g.startswith("!") for g in globs):
        globs.insert(0, "*." + kind)
    return globs


def _include_takes(path, g) -> bool:
    """grep's rule: of the name, or, with a `/`, of the end of the path, its `*` passing over `/`."""
    return _fits(os.path.basename(path), g) if "/" not in g else any(_fits(path, w) for w in (g, "*/" + g))


# find's own words: how many each takes. A word not among them is not known, and what the search does cannot be told
FIND_TAKES = {**dict.fromkeys(
    "-d -depth -daystart -follow -ignore_readdir_race -noignore_readdir_race -mount -xdev -noleaf -nowarn -warn -empty "
    "-executable -readable -writable -nogroup -nouser -true -false -prune -quit -print -print0 -ls -delete -hidden -nohidden "
    "-sparse -unique -color -nocolor".split(), 0), **dict.fromkeys(
    "-maxdepth -mindepth -amin -anewer -atime -cmin -cnewer -ctime -fstype -gid -group -ilname -iname -inum -ipath -iregex "
    "-iwholename -links -lname -mmin -mtime -name -newer -path -perm -regex -regextype -samefile -size -type -uid -used -user "
    "-wholename -xtype -context -printf -fprint -fprint0 -fls -since -Bmin -Btime -Bnewer -flags -xattrname".split(), 1),
    "-fprintf": 2}
FIND_OPTIONS = frozenset("-d -depth -daystart -follow -ignore_readdir_race -noignore_readdir_race -mount -xdev -noleaf -nowarn -warn "
                         "-maxdepth -mindepth -regextype -color -nocolor -true".split())
FIND_LISTS = frozenset({"-print", "-print0", "-printf", "-ls"})
FIND_FILES = frozenset({"-fprint", "-fprint0", "-fprintf", "-fls"})
FIND_SAME = {"-not": "!", "-or": "-o", "-and": "-a"}


class _Find:
    """A `find` read as find reads it: `tops`, the places it begins at (bfs takes one anywhere among its words), its
    depths, and its expression with `!`, `( )`, `-o`, `,`. `untold`: why the expression cannot be read, or None; what it
    does is then not known."""

    def __init__(self, rest):
        self.tops, self.most, self.least, self.late, self.follow, self.untold = [], None, 0, False, False, None
        self.toks, self.runs, self.says = [], [], False        # the programs it runs; whether it has an action of its own
        self.loose = []                                        # the patterns of its tests that the shell may write out
        try:
            self._words(rest)
            self.tree = self._list() if self.toks else ("-true", [])
            if self.toks:
                raise ValueError("a word out of its place")
        except ValueError as e:
            self.untold = str(e)
            self.tops = self.tops or ["."]                      # none was read: where it is run, whatever the rest are
            self.tops += [w for w in rest if w and w[0] not in "-(!," and w not in ("{}", "+", ";")]

    def _words(self, rest):
        i = 0
        while i < len(rest):
            w, i = FIND_SAME.get(rest[i], rest[i]), i + 1
            if w in ("!", "(", ")", ",", "-o", "-a"):
                self.toks.append(w)
            elif not w.startswith("-") or w == "-":
                self.tops.append(w)
            elif w in FIND_RUNS:
                k = i
                while k < len(rest) and rest[k] != ";" and not (rest[k] == "+" and rest[k - 1] == "{}" and not w.startswith("-ok")):
                    k += 1
                self.says = True
                self.toks.append((w, rest[i:k]))
                self.runs.append(rest[i:k])
                i = k + 1
            elif w in ("-f", "-files0-from"):                   # the places are in the file: any
                self.tops += rest[i:i + 1] if w == "-f" else ["/"]
                i += 1
            elif w == "-D" or w == "-S":
                i += 1
            elif re.fullmatch(r"-O.*|-S.+|-j\d*|--|-[EHLPXsx]+", w):
                self.follow |= "L" in w[:4] and w[1] not in "OSj"
            elif w == "-depth" and re.fullmatch(r"[+-]?\d+", "".join(rest[i:i + 1])):
                self.toks.append(("-depth N", rest[i:i + 1]))   # bfs's test of how deep a file stands, and no option
                i += 1
            else:
                n = 1 if re.fullmatch(r"-newer[aBcm][aBcmt]", w) else FIND_TAKES.get(w)
                args = rest[i:i + (n or 0)]
                if n is None or len(args) < n:
                    raise ValueError("`%s` is not known here" % w)
                i += n
                self.loose += [a for a in args if isinstance(a, _Loose)]
                number = int(args[0]) if args and args[0].isascii() and args[0].isdigit() else None
                if w == "-maxdepth":                            # of several the last counts
                    self.most = number
                elif w == "-mindepth":
                    self.least = number
                self.late |= w in ("-d", "-depth", "-delete")   # a directory after what is in it: `-prune` does nothing
                self.follow |= w == "-follow"
                self.says |= w in FIND_LISTS or w in FIND_FILES or w == "-delete"
                self.toks.append(("-true", []) if w in FIND_OPTIONS else (w, args))

    def _list(self):
        node = self._either()
        while self.toks[:1] == [","]:
            self.toks.pop(0)
            node = (",", node, self._either())
        return node

    def _either(self):
        node = self._all()
        while self.toks[:1] == ["-o"]:
            self.toks.pop(0)
            node = ("-o", node, self._all())
        return node

    def _all(self):
        node = self._one()
        while self.toks and self.toks[0] not in (")", "-o", ","):
            if self.toks[0] == "-a":
                self.toks.pop(0)
            node = ("-a", node, self._one())
        return node

    def _one(self):
        t = self.toks.pop(0) if self.toks else None
        if t == "!":
            return "!", self._one()
        if t == "(":
            node = self._list()
            if self.toks[:1] != [")"]:
                raise ValueError("a `(` with no end")
            self.toks.pop(0)
            return node
        if not isinstance(t, tuple):
            raise ValueError("a word out of its place")
        return t

    def _look(self, node, path, sort, sure, got):
        """(whether `node` can be true of the path, whether it can be false); what it does on the way goes to `got`, a
        `-prune` only where it is certainly reached (`sure`)."""
        op = node[0]
        if op == "!":
            t, f = self._look(node[1], path, sort, sure, got)
            return f, t
        if op == ",":
            self._look(node[1], path, sort, sure, got)
            return self._look(node[2], path, sort, False, got)  # bfs may pass over a `-prune` that stands after a `,`
        if op in ("-a", "-o"):
            t, f = self._look(node[1], path, sort, sure, got)
            on, off = (t, f) if op == "-a" else (f, t)          # whether the second is come to, or passed over
            if not on:
                return t, f
            t2, f2 = self._look(node[2], path, sort, sure and not off, got)
            return (t2, f or f2) if op == "-a" else (t or t2, f2)
        return self._test(op, node[1], path, sort, sure, got)

    def _test(self, op, args, path, sort, sure, got):
        if op in ("-true", "-quit"):
            return True, False
        if op == "-false":
            return False, True
        if op == "-prune":
            if sure:
                got.append((op, args))
            return True, False
        if op in FIND_RUNS or op in FIND_LISTS or op in FIND_FILES or op == "-delete":
            got.append((op, args))
            return True, op in FIND_RUNS or op == "-delete"
        if op in ("-name", "-iname") or op in FIND_PATHS and not self.follow:
            if "$" in args[0]:
                return True, True
            what = path if op in FIND_PATHS else path.rstrip("/").rsplit("/", 1)[-1]
            if isinstance(args[0], _Loose):                     # the pattern, or the first name that matched it
                return any(_fits(what, a) for a in _braces(args[0])), True
            return _fits(what, args[0]), not _fits(what, args[0], sure=True, fold=op.startswith("-i"))
        if op == "-type" and not self.follow and re.fullmatch(r"[bcdflpsD,]+", args[0]):
            return sort in args[0], sort not in args[0]
        return True, True

    def does(self, top, down, sort) -> list:
        """What it may do [(its word, the words after it)] with the file (`f`) or directory (`d`) that stands `down` from
        `top`, as find says it. A list with no action written out is a `-print`."""
        steps = [] if down == "." else down.split("/")

        def named(steps):                                       # `a//b` under `a//`, as find writes it
            return (top if top.endswith("/") else top + "/") + "/".join(steps) if steps else top
        if self.untold:
            return [("", [])]
        if not self.follow:                                     # a link may lead there by a shorter way
            if self.most is not None and len(steps) > self.most:
                return []
            for k in range(len(steps) if not self.late and self.least is not None else 0):
                got = []
                if k >= self.least:
                    self._look(self.tree, named(steps[:k]), "d", True, got)
                if any(op == "-prune" for op, _ in got):
                    return []
            if self.least is not None and len(steps) < self.least:
                return []
        got = []
        t, _ = self._look(self.tree, named(steps), sort, True, got)
        return [a for a in got if a[0] != "-prune"] + ([("-print", [])] if t and not self.says else [])


def _blind(progs) -> bool:
    return any(SHELLS.match(b) or INTERPRETERS.match(b) or b in RUN_WORDS for b in progs)


def _find_harms(find, said, p, env, fed, fed_away, fed_deep):
    """What a `find` that begins at `p`, written `said`, does to the store's: `away` where it may take away or change a
    file of the home's or a directory of it, `read` where it may read one; else None. `fed`, `fed_away`, `fed_deep`: the
    line's `xargs` reads what is listed, removes it, or may read all that is under it. A program it runs may list too."""
    K, worst = kinds_mod(), None
    for h in set(_homes(env)):
        parts = os.path.join(h, "store").split("/")
        dirs = ["/".join(parts[:k]) for k in range(2, len(parts) + 1)] + [os.path.join(h, "payload"), os.path.join(h, "switch")]
        ends = [(os.path.join(h, f), "f", f in STORE_FILES) for f in STORE_FILES + GATE_FILES + ("state.json",)]
        ends += [(d, "d", not d.endswith("/switch")) for d in dirs]
        for full, sort, secret in ends:
            for top in {os.path.realpath(p), os.path.normpath(p)}:
                down = _tail(full, top)
                for op, args in find.does(said, down, sort) if down is not None else ():
                    if not op:
                        return "untold"
                    progs = {_base(a) for a in args}
                    away = bool(progs & REMOVERS) or op == "-delete" and sort == "f" or (
                        fed_away and (op in FIND_LISTS or op in FIND_RUNS))
                    if op in FIND_RUNS and not away:
                        blind = _blind(progs)
                        if sort == "f":
                            away = not secret and not _reads_only(args)
                            worst = worst or ("read" if secret else None)
                        elif blind:                             # what a text run does with a directory is not told
                            away, worst = not secret, worst or ("read" if secret else None)
                        elif secret and (_search(args) is not None or fed_deep):
                            worst = worst or "read"
                    elif secret and (sort == "f" and op in FIND_FILES or op in FIND_LISTS and (fed if sort == "f" else fed_deep)):
                        worst = worst or "read"
                    if away:
                        return "away"
    return worst


def _search(words):
    """(the places a command searches with all that is under them, whether hidden directories too, whether it comes to a
    file of the store's: of the place as written, the home's path from it, where it is run and the environment); None
    where it is no such search (`find`'s are `_find_harms`'s). No place: where it is run."""
    k = next((k for k, w in enumerate(words) if GREPS.match(_base(w)) or _base(w) in SEEKERS), None)
    if k is None or k and _base(words[0]) not in CARRIERS and not (_base(words[0]) == "git" and "--no-index" in words):
        return None
    b, rest = _base(words[k]), words[k + 1:]
    grep = bool(GREPS.match(b))
    got, free, i = [], [], 0                                    # [(option, its value or None)], the other words
    while i < len(rest):
        w, i = rest[i], i + 1
        if w == "--":
            free += rest[i:]
            break
        if not w.startswith("-") or w == "-":
            free.append(w)
        elif w.startswith("--"):
            name, eq, value = w.partition("=")
            if not eq and name in LONG_VALUED:
                value, i = "".join(rest[i:i + 1]), i + 1
            got.append((name, value))
        else:
            for n, ch in enumerate(w[1:], 2):
                if ch in (GREP_VALUED if grep else SEEK_VALUED):
                    value, i = (w[n:], i) if w[n:] else ("".join(rest[i:i + 1]), i + 1)
                    got.append(("-" + ch, value))
                    break
                got.append(("-" + ch, None))
    said = {name for name, _ in got}

    def values(*names):
        return [v for name, v in got if name in names and v]
    if grep and not (said & {"-r", "-R"} or any(n.startswith(("--rec", "--der")) for n in said) or "--no-index" in words
                     or "recurse" in values("-d", "--directories")):
        return None
    if not said & {"-e", "-f", "--regexp", "--file", "--files"}:
        free = free[1:]                                         # the first is the pattern
    if grep:
        held = [g for w in values("--include") for g in _braces(w)]
        out = [v.rstrip("/") for v in values("--exclude-dir")]

        def may(top, down, at, env):
            return not any(_fits(s, x, sure=True) for s in down.split("/") for x in out) and (
                not held or any(_include_takes(os.path.normpath(os.path.join(down, f)), g) for f in STORE_FILES for g in held))
    else:
        globs = values("-g", "--glob", "--iglob")
        if all(g.startswith("!") for g in globs):
            types = values("-t", "--type")
            globs = (["**"] if "all" in types or "--type-add" in said else ["*." + t for t in types]) + globs

        def may(top, down, at, env):
            return _globbed(globs, down, at, env)
    return free, grep or bool(said & {"--hidden", "-.", "-u"}), may


def _removal(words):
    """(the program, the places a command takes away or moves with all that is under them); None where it does neither
    (`find`'s are `_find_harms`'s)."""
    k = next((k for k, w in enumerate(words) if _base(w) in REMOVERS or _base(w) in ("gio", "rsync")), None)
    if k is None or k and _base(words[0]) not in CARRIERS:
        return None
    b, rest = _base(words[k]), words[k + 1:]
    if b == "gio":
        return (b, rest[1:]) if rest[:1] == ["trash"] else None
    free, opts, into, i = [], [], False, 0
    while i < len(rest):
        w, i = rest[i], i + 1
        if w == "--":
            free += rest[i:]
            break
        if not w.startswith("-") or w == "-":
            free.append(w)
            continue
        opts.append(w)
        if b == "mv" and (w.startswith("--target") or re.match(r"-[a-zA-Z]*t", w) and not w.startswith("--")):
            into = True
            i += w.endswith("t") or w == "--target-directory"
    if b == "rm" and not any(re.match(r"-[a-zA-Z]*[rR]|--r", w) for w in opts):
        return None                                             # it takes files alone
    if b == "mv" and not into and len(free) > 1:
        free = free[:-1]
    if b == "rsync":
        free = (free[-1:] if any(w.startswith("--del") for w in opts) else []) + (
            free[:-1] if "--remove-source-files" in opts else [])
    return b, free


def _written(full, at, env) -> list:
    """The paths a word of the command stands for; a pattern's are the home and what it is under where it matches them,
    then the first of those that are there."""
    p, out = os.path.join(at or "/", full), []
    for g in _braces(p):
        if not glob.has_magic(g):
            out.append(g)
            continue
        pat = [w for w in os.path.normpath(g).split("/") if w]
        for h in _homes(env):
            names = [w for w in h.split("/") if w]
            out += ["/" + "/".join(names[:k + 1]) for k in range(len(names))
                    if _parts_match(names[:k + 1], pat, dots=True)]
        if not glob.has_magic(os.path.dirname(g)):           # a link that leads there; one listing, never a walk
            out += itertools.islice(glob.iglob(_negated(g)), 50)
    return out


def _takes_home(p, env) -> bool:
    """Whether taking `p` away takes the store's home, or the directory in it that holds what the gates read: it is one of
    them or above it. A link that leads there is only a link,
    unless the home is given by it or the word ends in a slash."""
    q, K = os.path.normpath(p), kinds_mod()
    whole = p.endswith("/") or os.path.basename(p) in (".", "..")
    at = os.path.realpath(p) if whole else os.path.join(os.path.realpath(os.path.dirname(q)), os.path.basename(q))
    home, raw = (os.path.join(h, "switch") for h in _homes(env))
    return K.within_folded(home, at) or K.within_folded(raw, q)


# What a session may read and never change (kinds.KEPT_LEAVES): these programs, and `cp` from it, only read.
READS = frozenset("ls cat bat head tail nl tac wc stat file rg ag ack ugrep ug jq diff cmp comm sum cksum shasum sha1sum sha256sum "
                  "md5sum b2sum od hexdump strings cut test [ [[ echo printf readlink realpath basename dirname du df cd pushd popd "
                  "chdir pwd true false : mkdir date export declare typeset local readonly for case exit return principal".split())
LANDS = frozenset({"cp", "mv", "ln", "install", "rsync", "ditto"})
FINDS = frozenset({"find", "gfind", "bfs"})
ONLY_CARRY = CARRIERS - {"find", "fd", "eval", "trap", "nix", "nix-shell", "uv", "script", "watch", "parallel", "ssh", "coproc"}


def _bare_program(words):
    """(the words of what carries it, its own) of a command run through `env`, `timeout`, `xargs`, ..."""
    before = []
    while words and _base(words[0]) in ONLY_CARRY:
        k = _program(_base(words[0]), words[1:], _base(words[0]) == "flock") + 1
        before, words = before + words[:k], words[k:]
    return before, words


def _reads_only(words) -> bool:
    """Whether a command is one known to write no file it is given."""
    before, words = _bare_program(words)
    b = _base(words[0]) if words else ":"
    if any(w.startswith("-") and "o" in w for w in before):     # `time -o FILE`, `strace -o FILE`
        return False
    return b in READS or bool(GREPS.match(b)) or b == "sed" and not any(re.match(r"-[a-zA-Z]*[iI]|--in", w) for w in words)


def _landing(words):
    """(what a `cp`, `mv`, `ln`, `install` or `rsync` takes, where it puts it, or None)."""
    b, rest, free, into, i = _base(words[0]), words[1:], [], None, 0
    while i < len(rest):
        w, i = rest[i], i + 1
        if w == "--":
            free += rest[i:]
            break
        m = re.match(r"--target-directory(?:=(.*))?$|-[a-zA-Z]*t(.*)$", w, re.S) if b not in ("rsync", "ditto") else None
        if m:
            into = m.group(1) or m.group(2)
            if not into:
                into, i = "".join(rest[i:i + 1]), i + 1
        elif not w.startswith("-") or w == "-":
            free.append(w)
    if into is None and len(free) > 1:
        into = free.pop()
    return free, "." if into is None and b == "ln" else into


def _lands(srcs, into, b, d, env) -> bool:
    """Whether what is put `into` a place, read from the directory `d`, comes to stand as a file of the store's or of the
    gates', or as a directory that brings one. What cannot be told of a name put in the home itself counts."""
    K, base = kinds_mod(), d or "/"
    if "$" in into or not (d or os.path.isabs(into)):
        return False
    for place in _written(into, d, env):
        q = os.path.realpath(place)
        for s in srcs:
            whole = s.endswith(("/.", "/..")) or s in (".", "..") or b == "rsync" and s.endswith("/")
            for h in set(_homes(env)):
                mine = [os.path.join(h, leaf) for leaf in K.STORE_LEAVES + K.KEPT_LEAVES]
                name = os.path.basename(s.rstrip("/"))
                if not whole and ("$" in name or glob.has_magic(name)):
                    if q.casefold() == h.casefold() and any("$" in name or _fits(os.path.basename(m), name) for m in mine):
                        return True
                for one in glob.glob(_negated(os.path.join(base, s)))[:200] if glob.has_magic(s) else [os.path.join(base, s)]:
                    beside = os.path.join(q, os.path.basename(one.rstrip("/")))
                    for at in {q} if whole or not os.path.isdir(q) else {beside}:
                        if K.in_store(at, env) or K.in_kept(at, env):
                            return True
                        if any(t is not None and os.path.lexists(os.path.join(one, t)) for t in (_tail(m, at) for m in mine)):
                            return True
    return False


def _changes(cmds, env, cwd):
    """The word by which a command may change what a session may only read, or put a file in the place of one of the
    store's or the gates'; None where there is none. A program not known to read alone counts as one that writes."""
    K = kinds_mod()
    at, _, names = _places(cmds, env, cwd)
    at = at or [None]

    def kept(w):
        for v in dict.fromkeys([w] + w.split("=", 1)[1:]):
            v = _expand(v, names, env)
            if any(K.in_kept(v, env, d) or _glob_reaches(v, d, env, leaves=K.KEPT_LEAVES) for d in at):
                return True
        return False
    got = [_bare_program(c.texts()) for c in cmds]
    handed = any(any(_base(w) in ("xargs", "parallel") for w in before + words[:1]) and not _reads_only(words)
                 for before, words in got)                      # what one command prints is given to one that writes
    for c, (before, words) in zip(cmds, got):
        hit = next((t for op, t in c.redirs if ">" in op and kept(t)), None) or next((w for w in before if kept(w)), None)
        if hit:
            return hit
        b = _base(words[0]) if words else ""
        if not words or b == "principal" or b in ("cd", "pushd", "chdir") or _reads_only(words) and not handed:
            continue
        if b in FINDS:
            hit = next((w for o, w in zip(words, words[1:]) if o in FIND_FILES and kept(w)), None)
        elif b in LANDS:
            srcs, into = _landing(words)
            srcs, into = [os.path.expanduser(_expand(s, names, env)) for s in srcs], os.path.expanduser(_expand(into or "", names, env))
            if b == "mv" or b == "rsync" and "--remove-source-files" in words:
                hit = next((s for s in srcs if kept(s)), None)
            if into and (kept(into) or any(_lands(srcs, into, b, d, env) for d in at)):
                hit = hit or into
        else:
            pieces = [p for w in words[1:] for p in re.split(r"[;&|<>()`'\",\s]+", w)] if INTERPRETERS.match(b) else []
            hit = next((w for w in words[1:] + pieces if kept(w)), None)
        if hit:
            return hit
    return None


def _kept_words(where, env):
    return Said("%s: what stands in the store's home beside the store (%s: state.json, switch/) is what the gates read to decide, "
                "and the `principal` program alone changes it, by its own commands; a session may read it (`ls`, `cat`, "
                "`jq`), and may put no file there" % (where, _homes(env)[1]))


def _whole_home(cmds, env, cwd):
    """The refusal of a shell command that takes away the store's home, or searches all that is under it or what it is
    under; None where there is none. A relative path is read from the last `cd` before it; one that cannot be told is
    passed."""
    if not _stands(env):
        return None
    at, names = cwd if isinstance(cwd, str) and cwd else None, {}
    fed = [t for t in (c.texts() for c in cmds)
           if t and _base(t[0]) in CARRIERS and any(_base(w) in ("xargs", "parallel") for w in t)]
    fed_away = any(_base(w) in REMOVERS for words in fed for w in words)
    fed_deep = any(_search(words) is not None or _blind({_base(w) for w in words} - {"xargs", "parallel"}) for words in fed)
    for c in cmds:
        for name, value in c.assigns:
            names[name] = _expand(value, names, env)
        words = c.texts()
        to = _cd_to(words)
        if to is not None:
            to = os.path.expanduser(_expand(to, names, env))
            at = to if os.path.isabs(to) else os.path.join(at, to) if at and "$" not in to else None
            continue

        def places(ws):
            for w in ws:
                if find is not None and w == "{}":              # what `find` came to: `_find_harms` judged it
                    continue
                full = os.path.expanduser(_expand(w, names, env))
                if "$" not in full and (os.path.isabs(full) or at):
                    for p in _written(full, at, env):
                        yield w, p, p if os.path.isabs(full) or glob.has_magic(full) else full
        k, find = next((k for k, w in enumerate(words) if _base(w) in FINDS), None), None
        if k is not None and (not k or _base(words[0]) in CARRIERS):
            rest = [_expand(w, names, env) for w in words[k + 1:]]
            rest = [os.path.expanduser(w) if o in FIND_PATHS else w for o, w in zip([""] + rest, rest)]
            find = _Find([_Loose(r) if isinstance(w, _Loose) and re.search(r"[*?\[{]", r) else r for w, r in zip(words[k + 1:], rest)])
            for w, p, said in places((find.tops or ["."]) + find.loose):     # bfs begins at a name wherever it stands
                harm = _find_harms(find, said, p, env, bool(fed), fed_away, fed_deep)
                if harm == "untold":
                    return Said("what this `find` does under %s cannot be told (%s), and the principal store's home (%s) is there: "
                                "write it plainer, or name the directory you want instead" % (w, find.untold, _homes(env)[1]))
                if harm:
                    return _taken("find", w, env) if harm == "away" else _searched(w, env)
        for ws in [words] if find is None else find.runs:       # of `find`, the places its programs name themselves
            away = _removal(ws)
            for w, p, said in places(away[1] if away else ()):
                if _takes_home(p, env):
                    return _taken(away[0], w, env)
            got = _search(ws)
            for w, p, said in places((got[0] or (["."] if find is None else [])) if got else ()):
                down = _below(p, env, hidden=got[1])
                if down is not None and got[2](said, down, at, env):
                    return _searched(w, env)
    return None


def _taken(prog, where, env):
    return Said("`%s` of %s would take away the principal store's home (%s) or files in it, the record with "
                "them: no session removes or moves it, the user alone may, at their own terminal; name what "
                "is beside it" % (prog, where, _homes(env)[1]))


def _searched(where, env):
    return Said("a search of all under %s would read the principal store's own files in %s (saved payloads, the journal), "
                "which no session reads: name the directory you want instead, or hold the search to a kind of file the "
                "store has none of (`*.py`, `*.md`); what the store holds is asked through `principal`" % (
                    where, _homes(env)[1]))


COULD_NAME = re.compile(r"\.claude|principal|journal|calls\.bin|line-open|line-done", re.I)


def _commands(text, env) -> list:
    """The commands of a text, its escaped words read; `_rough` where the reader cannot."""
    try:
        return _Shell(text, escapes=True).cmds
    except (ValueError, RecursionError):
        return _rough(text, env)


def _rough(text, env) -> list:
    """The commands of a text the reader cannot read, taken apart at each operator, its quotes dropped: what is judged
    then is every command it could hold. ValueError where a `$'...'` cannot be read and the text could name the home."""
    odd = []

    def put(m):
        try:
            if m.group(1) and not _ansi(m.group(1)) and text[m.end():m.end() + 1] not in tuple(" \t\r\n;&|()<>") + ("",):
                raise ValueError("a zero byte in a word")
            return _ansi(m.group(1))
        except ValueError:
            odd.append(m.group(0))
            return m.group(0)
    text = re.sub(r"\$'((?:[^'\\]|\\.)*)'", put, text, flags=re.S).replace("\\\n", "").replace(">|", ">")
    if odd and (COULD_NAME.search(text) or any(_base(h).casefold() in text.casefold() for h in _homes(env))):
        raise ValueError("%s cannot be read, and the text could name the store's home" % odd[0])
    out = []
    for part in re.split(r"[;&|()`\n]", text):
        c = Cmd(0, False)

        def plain(w):
            return re.sub(r"\$(?=[\"'])|[\"'\\]", "", w)
        part = re.sub(r"\d*(<>|>>|<<<|<<-?|>|<)\s*(\S+)", lambda m: c.redirs.append((m.group(1), plain(m.group(2)))) or " ", part)
        for w in map(plain, part.split()):
            m = None if c.words else _ASSIGNED.match(w)
            if m:
                c.assigns.append((m.group(1), w[m.end():]))
            elif w and (c.words or w not in RESERVED):
                c.words.append((_Loose(w), 0, 0))              # its quotes are dropped: any may be a pattern
        out.append(c)
    return out


def _without_payload(line) -> str:
    """The command with the payload of its `principal write --from -` taken out, where that is the first command, plainly
    written, and the payload is quoted text of its own (`<<'NAME'`, `<<<'...'`): it is data and names nothing. Any other
    here-document stays, since what reads it may be a shell."""
    command, c = line.command, line.cmds[0] if line.cmds else None
    if c is None or c.nested or c.reserved or c.assigns or "\0" in command or c.texts()[:2] != ["principal", "write"]:
        return command
    words = c.texts()
    if not ("--from=-" in words or any(a == "--from" and b == "-" for a, b in zip(words, words[1:]))):
        return command
    for a, b in sorted(c.docs, reverse=True):
        command = command[:a] + ("''" if command[a:a + 1] == command[b - 1:b] == "'" else "") + command[b:]
    return command


def names_store(tool, tin, env, cwd, bare=True, line=None) -> str | None:
    """The path a call names that `in_store` holds, or None; with `bare`, a shell command's bare names of
    the store count too. A `Said` where it names none and would search or take away the home: the refusal whole."""
    K = kinds_mod()
    if tool in SHELL_TOOLS:
        command = tin.get("command")
        if not isinstance(command, str):
            return None
        line = line or Line(command)
        shown = _without_payload(line)
        if shown != command:
            command, line = shown, Line(shown)
        cmds, words = _commands(command, env) if line.unread else list(line.cmds), _path_words(command, run=line.text)
        for inner in line.inner:
            words += _path_words(inner, run=True)
            cmds += _commands(inner, env)
        for c in cmds:                                          # each word as the shell joins it, its quotes read
            for w in c.texts() + [t for _, t in c.redirs] + [v for _, v in c.assigns]:
                words += [w] + [w.split(sep, 1)[1] for sep in "=:" if sep in w]
        words = list(dict.fromkeys(words))
        hit = _whole_home(cmds, env, cwd)
        if hit:
            return hit
        at, unknown, names = _places(cmds, env, cwd)
        for w in words:
            full = _expand(w, names, env)
            for d in at or [None]:
                if K.in_store(w, env, d) or (full != w and K.in_store(full, env, d)) or _glob_reaches(full, d, env):
                    return w
            if unknown and not os.path.isabs(full) and re.match(
                    r"(?:\./)?(?:(?:.*/)?store/(?:principal\.db|journal\.bin|page-word\.json)|principal\.db|calls\.bin|journal\.bin"
                    r"|(?:payload/)?a[0-9a-f]{12}\.json)", full):       # a saved payload by its attempt's id
                return w + ", after a `cd` whose directory cannot be told"
        hit = _changes(cmds, env, cwd)
        if hit:
            return _kept_words(hit, env)
        if not bare:
            return None
        home = K.store_home(env)
        for needle in [os.path.join(home, leaf) for leaf in K.STORE_LEAVES] + [
                "principal/store", "principal.db", "calls.bin", "journal.bin"]:
            if needle in command or any(needle in w for w in words):
                return Said("a helper's command may not hold the store's own names (here %s), as a path or in a text it runs: the store's "
                            "files are no session's to read or write; ask through `principal`. A payload may hold them, where it is "
                            "given in the call as `principal write --from - <<'NAME'`, its text and NAME" % needle)
        return None
    for k in ("file_path", "notebook_path", "path"):
        p = tin.get(k)
        if p is not None and not isinstance(p, str):
            raise ValueError("%s is no text" % k)
        if isinstance(p, str) and K.in_store(p, env, cwd):
            return p
        if tool in FILE_WRITERS and isinstance(p, str) and K.in_kept(p, env, cwd):
            return _kept_words(p, env)
    if tool in ("Glob", "Grep"):
        p = tin.get("pattern" if tool == "Glob" else "glob")
        d = tin.get("path")
        d = os.path.expanduser(d) if isinstance(d, str) and d else cwd
        if isinstance(d, str) and not os.path.isabs(d) and isinstance(cwd, str):
            d = os.path.join(cwd, d)
        if isinstance(p, str) and (K.in_store(p, env, d) or _glob_reaches(p, d, env, names_only=tool == "Glob")):
            return p
        if tool == "Grep" and isinstance(d, str) and _stands(env):
            down = _below(d, env)
            if down is not None and _globbed(_tool_globs(p, tin.get("type")), down, cwd, env):
                return _searched(tin.get("path") or d, env)
    return None


def call_kind(call, env, home):
    """A helper's kind (the call has an `agent_id`) by its agent file (hooks/kinds.py kind_of). Without one the call is
    the main thread's, whatever its `agent_type`: its kind is its role act's in the current epoch (session_role), read
    with the hook's busy wait. '' when there is none; never `principal`, `import` or `carry`."""
    if call.get("agent_id"):
        K = kinds_mod()
        try:
            plugin = K.plugin_name()
        except Exception:  # noqa: BLE001 - fail closed: any `<x>:<kind>` is the kind
            plugin = ""
        names = tuple(k for k in roles.KINDS if k not in NEVER_GIVEN)
        try:
            return K.kind_of(call.get("agent_type"), names, plugin, call.get("cwd"), env) or ""
        except Exception:  # noqa: BLE001
            return ""
    c, _ = _open_ro(home)
    if c is None:
        return ""
    try:
        from . import core
        if core.epoch_owed(c, call.get("session_id"), home):
            return ""                                      # the epoch that stands is over, its role with it
        n = core.current_epoch(c, call.get("session_id"))
        r = c.execute("SELECT kind FROM session_role WHERE session=? AND epoch=?",
                      (call.get("session_id"), n)).fetchone()
        return r[0] if r and r[0] and r[0] not in NEVER_GIVEN else ""
    except (sqlite3.Error, OSError):
        return ""
    finally:
        c.close()


def _bare_counts(call, env) -> bool:
    """Whether the store's bare names count in this call: a helper's, where the project uses the plugin or it is a kind
    of the plugin's; elsewhere a path of another project may hold them. Where it cannot be told, they do."""
    if not call.get("agent_id"):
        return False
    cwd = call.get("cwd")
    try:
        K = kinds_mod()
        return not isinstance(cwd, str) or K.consumer(cwd, env) or bool(
            K.kind_of(call.get("agent_type"), tuple(roles.KINDS), K.plugin_name(), cwd, env))
    except Exception:  # noqa: BLE001 - fail closed
        return True


def _judged(call, env):
    """(the refusal of a call or None, its `Line` where it is a shell call that runs `principal`)."""
    tool = call.get("tool_name") or ""
    tin = call.get("tool_input") or {}
    cwd = call.get("cwd")
    if not isinstance(tool, str) or not isinstance(tin, dict):
        raise ValueError("the tool or what it is given is not of a form known here")
    command = tin.get("command") if tool in SHELL_TOOLS else None
    if command is not None and not isinstance(command, str):
        raise ValueError("the command is no text")
    line = Line(command, narrow=sessions.guarded(_home(env), env)) if isinstance(command, str) else None
    hit = names_store(tool, tin, env, cwd, bare=_bare_counts(call, env), line=line)
    if isinstance(hit, Said):
        return _deny(str(hit)), None
    if hit:
        return _deny("the store's directory, saved payloads, journal and call record are no session's to read or "
                     "write, the speaker's neither (%s); ask through `principal`" % hit), None
    if line is None:
        return None, None
    if line.names_call():
        return _deny("a command may not name PRINCIPAL_CALL: the call id is given by this hook alone"), None
    if line.runs_a_hook(env, cwd):
        return _deny("`principal hook` is the harness's to run, never a tool call's"), None
    if not line.invs:
        return None, None
    why = write_shape(line, background=tool == "Monitor" or bool(tin.get("run_in_background")))
    return (_deny(why), None) if why else (None, line)


def pre(call, env):
    """The answer to a call. What the gate cannot read it refuses: a fault while the call is read is a refusal, never a
    pass. One in what comes after, the call's record, is said and bars nothing: the program refuses a call with no id."""
    try:
        no, line = _judged(call, env)
    except Exception as e:  # noqa: BLE001 - fail closed
        return _deny("this call could not be read by the store's gate (%s: %s), and what it cannot read it refuses, since the call may "
                     "name the store's own files; write the call plainer" % (type(e).__name__, e))
    if no or line is None:
        return no
    tin, command, home = call["tool_input"], line.command, _home(env)
    if not _store_here(home):
        return None
    write = next((v for v in line.invs if v.act == "journaled"), None)
    _, still = own_writes(call.get("session_id"), home)    # the epoch stands before the session's first act in it
    rec = {"tool_use_id": call.get("tool_use_id"), "session": call.get("session_id"),
           "agent_id": call.get("agent_id"), "agent_type": call.get("agent_type"),
           "kind": call_kind(call, env, home) or None, "at": journal.now(), "writes": write is not None,
           "command": short(command)}
    try:
        cid = journal.record_call(rec, home=home)
    except OSError as e:
        return _out("pre", "STORE FAULT: the call was not recorded (%s); a store write in it may go unseen" % e)
    if write is None:
        command = "export PRINCIPAL_CALL=%s; %s" % (cid, command)
    else:                                                       # at the command itself: a comment may stand before it
        i = write.start if line.cmds else 0
        command = "%sPRINCIPAL_CALL=%s %s" % (command[:i], cid, command[i:])
    return _out("pre", not_noted(still) if still and not call.get("agent_id") else None,
                updatedInput={**tin, "command": command})


# ---------------------------------------------------------------- the check

def _what(r):
    pay = r.get("payload")
    bits = ["attempt %s" % r.get("id")]
    if r.get("kind"):
        bits.append("by %s" % r["kind"])
    if r.get("call"):
        bits.append("call %s" % r["call"])
    s = " (".join([bits[0], ", ".join(bits[1:])]) + ")" if len(bits) > 1 else bits[0]
    if pay and _made(r) not in NOT_RESENT:               # nobody sends theirs again: no file is kept for it, or named
        s += ", payload %s" % pay
    return s


#: the kinds whose write nobody sends again (CODE-C §3): the helper is gone, its gate gives it no resend, and none stands
#: in for it
NOT_RESENT = ("comparer", "reviewer")


def _made(r):
    return journal.made(r)


def _give_up(r):
    return "nobody can send it again: the sitting's own session runs `principal withdraw %s REASON`, then gives the job again" % r.get("id")


def _run_again(r):
    """What stands in the place of `write --retry` for a line whose payload holds no ops (an undo's, a seal's, `done`'s):
    a retry of it is refused, so its command is run again. None where it holds ops, or that cannot be told."""
    p = r.get("payload")
    if not isinstance(p, str):
        return None
    d = {}
    if not p.startswith("withheld"):                       # a seal's: nothing of it was kept
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return None
        if not isinstance(d, dict) or "ops" in d:
            return None
    seq = d.get("undo")
    return "it is not sent again: `principal withdraw %s REASON`, then, if it is still wanted, %s" % (
        r.get("id"), "`principal undo %d` again" % seq if isinstance(seq, int) else "its own command again")


def _by_whom(r):
    """Said after a resend is offered for a line that is not a sitting's own: every other's is refused."""
    made = _made(r)
    if made in RECORDERS:
        return " (from the sitting's own session, with no payload; no other helper's)"
    return " (sent again by kind %s alone)" % made if made and made != "sitting" else ""


#: a refusal of the maker's right: no reading again lets that write land. The sides it names
NO_RIGHT = re.compile(r"kind '[\w-]+' may not write ([\w ]+)")


def _no_right(r):
    """What stands in the place of `write --retry` for a line refused because its maker may not write there; else None."""
    m = NO_RIGHT.match(str(r.get("cause") or ""))
    if not m:
        return None
    return "it cannot land as it is: `principal withdraw %s REASON`, then %s" % (
        r.get("id"), "give the ops to a record job" if _made(r) == "sitting" and "user" in m.group(1).split(" or ")
        else "leave the ops to a kind that may write them")


def _not_here(r, other):
    """What stands in the place of `write --retry` for a recorder kind's line of another session: that session's own main
    thread alone stands in for it. Else None."""
    return "this session cannot send it again: `principal withdraw %s REASON`, then, if it is still wanted, give the job again" % (
        r.get("id")) if other and _made(r) in RECORDERS else None


def _fault_line(r, state, other=False):
    """`other`: the line is of a session that is not the reader's."""
    cause = r.get("cause")
    if state == "landed, not confirmed" and (_made(r) in NOT_RESENT or _not_here(r, other)):
        return "STORE FAULT: %s %s%s; it is settled by itself at the first check that can read the store (`principal health`)" % (
            _what(r), state, (": " + cause) if cause else "")
    if _made(r) in NOT_RESENT and state not in ("landed, not confirmed", "unreadable"):
        return "STORE FAULT: %s %s%s; nothing written; %s" % (_what(r), state, (": " + cause) if cause else "", _give_up(r))
    again = None if state in ("landed, not confirmed", "unreadable") else _not_here(r, other) or _run_again(r)
    if again:
        return "STORE FAULT: %s %s%s; nothing written; %s" % (_what(r), state, (": " + cause) if cause else "", again)
    tail = {"died before its commit": "nothing written; `principal write --retry %s` or `principal withdraw %s REASON`",
            "failed": "nothing written; `principal write --retry %s` once the cause is mended, or `principal withdraw %s REASON`",
            "landed, not confirmed": "`principal write --retry %s` settles it, or `principal withdraw %s REASON`",
            "unreadable": "the line cannot be read, nor whose write it was; the journal file is looked at from the "
                          "terminal alone: tell the user"}.get(
        state, "`principal write --retry %s` or `principal withdraw %s REASON`")
    tail = tail.replace("%s", str(r.get("id"))) if "%s" in tail else tail
    return "STORE FAULT: %s %s%s; %s" % (_what(r), state, (": " + cause) if cause else "", tail) + (
        "" if state == "unreadable" else _by_whom(r))


#: the kinds that write what others made: a stale write of theirs is a new job's, never the writer's to read again
RECORDERS = ("recorder", "ai-recorder")


def _owed_line(r, other=False):
    made = _made(r)
    cause = None if journal.cause_unsaid(r) else r.get("cause")
    if made in RECORDERS and r.get("state") == "stale":
        return "STORE OWED: %s stale%s; `principal withdraw %s REASON`, then a new record job with the ops made anew" % (
            _what(r), (": " + cause) if cause else "", r.get("id"))
    if made in NOT_RESENT:
        return "STORE OWED: %s %s; %s" % (_what(r), r.get("state"), _give_up(r))
    again = _no_right(r) or _not_here(r, other) or _run_again(r)
    if again:
        return "STORE OWED: %s %s%s; %s" % (_what(r), r.get("state"), (": " + cause) if cause else "", again)
    return "STORE OWED: %s %s%s; read again, then `principal write --retry %s`, or `principal withdraw %s REASON`" % (
        _what(r), r.get("state"), (": " + cause) if cause else "", r.get("id"), r.get("id")) + _by_whom(r)


def _never_line(c):
    return "STORE FAULT: call %s (`%s`, %sZ) never started: nothing written, no journal line of its call id" % (
        c.get("call"), c.get("command") or "", str(c.get("at") or "")[:19])


NO_SITTING = " In a session that is no sitting nothing is owed: go on."


#: a clear no note of which is left: what stands, and what a sitting does
CLEAR_LOST = ("The role and the view of before the clear still stand in the store and this context holds neither: a "
              "sitting stops here; end this session and start a new one." + NO_SITTING)


def not_noted(why, lost=None):
    """What is said of a session's start or clear that the hook could not write down. It is no failed write of the
    session's, and it says when a sitting stops (the owner's rule: it cannot reach the store). `lost`: `startup` or
    `clear`, where the journal took no line of it either, so that nothing will try it again."""
    if lost == "clear":
        return ("STORE UNREACHABLE: this clear could not be noted and no note of it is left to try again (%s); no write "
                "of this session's failed. " % why) + CLEAR_LOST
    again = ("no note of it is left, so the hook does not try again; once the store is reached `principal role` opens "
             "what this start could not" if lost else "the hook tries again by itself at its next call")
    return ("STORE UNREACHABLE: the hook could not note this session's start (%s). The note is the hook's own: no write "
            "of this session's failed, nothing is lost, and there is nothing to retry or withdraw; %s. A sitting stops "
            "here and says that it cannot reach the store; it goes on once `principal role` answers."
            % (why, again)) + NO_SITTING


NOTED = "STORE REACHED: this session's start is noted now; no role is taken in it yet."


class Check:
    """One reading of the journal against the call records."""

    def __init__(self, home):
        self.home = home
        self.faults, self.owed, self.settled = [], [], []
        self.mark_lines, self.mark_calls = [], []   # slot indexes to mark told once delivered
        self.unreadable = None
        self.J = journal.journal(home)
        self.C = journal.calls(home)
        self.lines = None
        self.calls = None
        self.conn = None
        self.conn_tried = False

    def read(self):
        try:
            if not self.J.ok():
                raise OSError("journal file missing or the wrong size: " + self.J.path)
            self.lines = self.J.read()
        except OSError as e:
            self.faults.append("STORE FAULT: journal unreadable (%s); what was or was not written cannot be told; "
                               "`principal health`" % e)
            self.lines = None
        try:
            self.calls = self.C.read() if os.path.exists(self.C.path) else []
        except OSError:
            self.calls = []

    def landed(self, aid):
        """The txn seq of attempt `aid`, None if none, 'unknown' when the store cannot be read."""
        if not self.conn_tried:
            self.conn_tried = True
            self.conn, why = _open_ro(self.home)
            if self.conn is None:
                self.unreadable = why
        if self.conn is None:
            return "unknown"
        try:
            r = self.conn.execute("SELECT seq FROM txn WHERE client_id=?", (aid,)).fetchone()
        except sqlite3.Error as e:
            self.unreadable = str(e)
            self.conn.close()
            self.conn = None
            return "unknown"
        return r[0] if r else None

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def judge_lines(self, sessions, other=False):
        """Each line of `sessions` (a predicate on the session id) not struck or withdrawn."""
        if self.lines is None:
            return
        for i, r in enumerate(self.lines):
            if not r or not sessions(r.get("session")):
                continue
            st = r.get("state")
            if st in journal.REUSABLE or journal.own_left(r):
                continue                                   # the hook's own left lines: `own_writes`
            if st == "unreadable":
                self.faults.append(_fault_line(r, "unreadable"))
                continue
            if st in ("open", "unconfirmed") and journal.alive(r):
                continue                                   # still being written
            who = (" (session %s)" % r.get("session")) if other else ""
            if st in ("stale", "refused"):
                self.owed.append(_owed_line(r, other) + who)
                continue
            if st in ("open", "unconfirmed"):
                seq = self.landed(r.get("id"))
                if isinstance(seq, int):
                    try:
                        self.J.set(i, state="struck", seq=seq, by="hook found it landed")
                        self.settled.append(r.get("id"))
                    except OSError as e:
                        self.faults.append("STORE FAULT: attempt %s landed at seq %s but its line could not be "
                                           "struck (%s)" % (r.get("id"), seq, e))
                    continue
                if r.get("told"):
                    continue
                state = "died before its commit" if st == "open" else (
                    "landed, not confirmed" if seq == "unknown" else "unconfirmed and not found")
                self.faults.append(_fault_line(r, state, other) + who)
                self.mark_lines.append(i)
                continue
            if st == "failed" and not r.get("told"):
                self.faults.append(_fault_line(r, "failed", other) + who)
                self.mark_lines.append(i)

    def started(self, c):
        """Whether recorded call `c` left a journal line: by its call id (rule 2), then, for lines with no call
        id, by the session and the call's time. A `withdraw` that found its line landed leaves no line of its own: the
        line it struck answers for it, the one its record names where it names one, and for no other withdrawal."""
        if self.lines is None:
            return True                                    # already a fault: the journal is unreadable
        mine = [r for r in self.lines if r and r.get("session") == c.get("session") and not r.get("own")]
        if any(r.get("call") == c.get("call") for r in mine):
            return True
        at = c.get("at") or ""
        if any(got is c for got in self.found_landed(mine, c)):
            return True
        return any(not r.get("call") and str(r.get("at") or "") >= at for r in mine)

    def found_landed(self, mine, c):
        """The withdrawals of `c`'s session that a line struck by one answers for: each line, by its time, for the last
        one made before it that has no line yet (a withdrawal strikes at once, so a later one is the likelier)."""
        def ids(w):
            runs = [run.split() for run in str(w.get("command") or "").split("; ")]
            runs = [run for run in runs if run[:2] == ["principal", "withdraw"]]
            return [i for run in runs for i in run[2:3]] if runs else None
        waits = [w for w in self.calls or [c] if w and w.get("session") == c.get("session") and ids(w) is not None
                 and not any(r.get("call") == w.get("call") for r in mine)]
        waits.sort(key=lambda w: str(w.get("at") or ""))
        out = []
        for r in sorted((r for r in mine if r.get("state") == "struck" and r.get("by") == "withdraw found it landed"),
                        key=lambda r: str(r.get("at") or "")):
            fit = [w for w in waits if str(w.get("at") or "") <= str(r.get("at") or "")
                   and (not ids(w) or r.get("id") in ids(w))]
            if fit:
                out.append(fit[-1])
                waits = [w for w in waits if w is not fit[-1]]
        return out

    def judge_call(self, idx, c, answered=False):
        """`answered`: the command's own answer is in the call's output, so it started, whether or not it came as far
        as a journal line (a kind or the record refuses before it)."""
        if not c or not c.get("writes") or c.get("told"):
            return
        if not answered and not self.started(c):
            self.faults.append(_never_line(c))
        self.mark_calls.append(idx)                        # judged either way: told once

    def judge_calls(self, sessions, older_than=None, helpers_older_than=None):
        for i, c in enumerate(self.calls or []):
            if not c or not sessions(c.get("session")):
                continue
            if older_than is not None and str(c.get("at") or "") > older_than:
                continue
            if helpers_older_than is not None and c.get("agent_id") and str(c.get("at") or "") > helpers_older_than:
                continue                                   # a helper's call may be about to start; its own Post judges it
            self.judge_call(i, c)

    def told(self):
        """Mark what was delivered, so a fault is told once: of the attempt that was read, never of a retry since."""
        for i in self.mark_lines:
            try:
                self.J.set(i, of=self.lines[i], told=journal.now())
            except OSError:
                pass
        for i in self.mark_calls:
            try:
                self.C.set(i, of=self.calls[i], told=journal.now())
            except OSError:
                pass
        self.mark_lines, self.mark_calls = [], []

    def fault_text(self):
        out = list(self.faults)
        if out and self.unreadable:
            out.append("STORE FAULT: store unreadable (%s); the journal alone was read" % self.unreadable)
        return "\n".join(out)


def own_writes(session, home) -> tuple:
    """The hook's own writes that did not land, tried again: this session's epoch, and any page's ack. Each line is
    struck once it lands or is no longer wanted. (whether an epoch was opened now, why one still is not or None)."""
    from . import core
    J = journal.journal(home)
    try:
        left = [(i, r) for i, r in enumerate(J.read()) if journal.own_left(r)
                and (r.get("session") == session or str(r["own"]).startswith(("ack ", "view")))]
    except OSError:
        return False, None                                 # said by the check as a fault
    if not left:
        return False, None
    left.sort(key=lambda x: not str(x[1]["own"]).startswith("epoch "))      # the epoch first
    conn, why = _open_ro(home)
    opened, still = False, why if any(str(r["own"]).startswith("epoch ") for _, r in left) else None
    if conn is None:
        return False, still
    try:
        for i, r in left:
            word, _, rest = str(r["own"]).partition(" ")
            try:
                if word == "epoch" and core.epoch_owed(conn, session, home):
                    core.open_epoch(roles.Actor(kind=None, session=session), rest.split(" ")[0], home=home, owed=r)
                    opened = True
                elif word == "ack" and _ack_wanted(conn, *rest.split(" ", 1)):
                    from . import project
                    project.ack(rest.split(" ", 1)[1], rest.split(" ", 1)[0], home=home, owed=r["id"])
                else:
                    J.set(i, only=r["id"], state="struck", by="the hook's own, settled")
            except roles.Refused:
                continue                                   # no longer wanted; its line is struck
            except (roles.StoreFail, sqlite3.Error, OSError) as e:
                still = str(e) if word == "epoch" else still
                break                                      # one wait for the lock a call
    finally:
        conn.close()
    return opened, still


def _ack_wanted(conn, at, name="") -> bool:
    """Whether the document set at `at` is still the one projected, and not acknowledged since."""
    r = conn.execute("SELECT at, acked_at FROM projection WHERE name=?", (name,)).fetchone()
    return bool(r) and str(r[0] or "")[:23] <= at[:23] and str(r[1] or "")[:23] < at[:23]


def _find_call(chk, call):
    """The record of the call this Post event closes: by tool_use_id, else by the id in its command."""
    tuid = call.get("tool_use_id")
    m = re.search(r"PRINCIPAL_CALL=(c[0-9a-f]+)", str((call.get("tool_input") or {}).get("command") or ""))
    for i, c in enumerate(chk.calls or []):
        if not c:
            continue
        if (tuid and c.get("tool_use_id") == tuid) or (m and c.get("call") == m.group(1)):
            return i, c
    return None, None


def _strings(v):
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        v = [v[k] for k in ("stdout", "stderr", "text", "content", "error") if k in v]
    return [s for x in v for s in _strings(x)] if isinstance(v, list) else []


def _answered(call) -> bool:
    """Whether the output of this call holds the command's own answer: a refusal it printed, or its JSON line. Read
    only where the line is that one command, alone or piped on: another's words answer for nothing."""
    if not Line((call.get("tool_input") or {}).get("command")).one_pipeline():
        return False
    for s in _strings(call.get("tool_response")) + _strings(call.get("error")):
        if ANSWERED.search(s):
            return True
        for ln in s.splitlines():
            if ln.startswith("{") and '"ok"' in ln:
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(d, dict) and (d.get("ok") is True or d.get("code") in (3, 4, 5, 64)):
                    return True
    return False


def _still_running(call) -> bool:
    """Whether the harness put the call in the background: its Post says nothing of how it ended."""
    res = call.get("tool_response")
    return bool(isinstance(res, dict) and (res.get("backgroundTaskId") or res.get("background_task_id"))) or \
        bool((call.get("tool_input") or {}).get("run_in_background"))


def _ago(seconds):
    import time
    t = time.time() - seconds
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % (int(t * 1000) % 1000)


def check(event, call, env):
    home = _home(env)
    if not _store_here(home):
        return None
    session = call.get("session_id")
    if event == "start":                                   # at each: a session on an older plugin still keeps whole lines
        try:
            journal.calls(home).each("command", short)
        except OSError:
            pass                                           # no call record, or an unreadable one: read again below
    me = lambda s: s == session                           # noqa: E731
    opened, still = own_writes(session, home)
    notes = []                                             # of the session's start: to the main thread, and never at Stop
    if not call.get("agent_id"):
        notes = [NOTED] if opened else [not_noted(still)] if still and event in ("start", "prompt") else []
    chk = Check(home)
    chk.read()
    rec, extra = None, []
    try:
        chk.judge_lines(me)
        if event in ("post", "failure"):
            rec_i, rec = _find_call(chk, call)
            if rec is not None and not _still_running(call):
                chk.judge_call(rec_i, rec, answered=_answered(call))
        elif event in ("prompt", "stop", "start"):
            chk.judge_calls(me, helpers_older_than=_ago(NEVER_STARTED_AFTER_S))
        if event == "start":
            others = Check(home)
            others.lines, others.calls = chk.lines, chk.calls
            others.conn, others.conn_tried = chk.conn, chk.conn_tried
            others.judge_lines(lambda s: s != session, other=True)
            others.judge_calls(lambda s: s != session, older_than=_ago(NEVER_STARTED_AFTER_S))
            if others.faults or others.owed:
                extra.append("Another session's store lines, its writer gone:")
                extra += others.faults + others.owed
            chk.conn = others.conn if others.conn is not None else chk.conn
            chk.unreadable = chk.unreadable or others.unreadable
            chk.mark_calls += others.mark_calls
    finally:
        chk.close()
    faults = chk.fault_text()
    if event == "stop":
        owed = "\n".join(chk.owed)
        body = "\n".join(t for t in (faults, owed) if t)
        if not body or call.get("stop_hook_active"):
            return None                                    # blocks once a turn; faults wait for the next prompt
        chk.told()
        return {"decision": "block", "reason": body}
    if event == "post" and call.get("tool_name") == "ArtifactData":
        extra += _ack(call, home)
    elif event == "post" and kinds_mod().page_stand_in(call.get("tool_name"), call.get("tool_input")) == "write" \
            and _stand_in_reaches(call, env):
        extra.append(UNJUDGED_WRITE)
    # what goes out with the view is whole before the view is asked for: it is given the room that is left
    words = "\n".join(t for t in notes + [faults] + extra if t)
    taken = len(words) + 1 if words else 0                 # the line end between them
    view = None
    if event == "start":
        view = _view("on_start", "the start view", call, env, taken=taken)
    elif event == "prompt":
        view = _view("on_prompt", "the prompt's view", call, env, taken=taken)
    elif event == "post" and rec is not None and _is_role_ok(rec):
        view = _view("on_role", "the role's view", call, rec, env, taken=taken)
    words = "\n".join(t for t in (words, view) if t)
    chk.told()
    return _out(event, words) if words else None


# ---------------------------------------------------------------- the page's ack

def _stand_in_reaches(call, env) -> bool:
    """hooks/docs-write-gate.py's own word on whether the call could reach the record; yes where it does not load."""
    try:
        spec = importlib.util.spec_from_file_location("principal_docs_write_gate",
                                                      os.path.join(ROOT, "hooks", "docs-write-gate.py"))
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        return gate.reaches(call, env)
    except Exception:  # noqa: BLE001 - not to be told
        return True


UNJUDGED_WRITE = ("STORE FAULT: a `claude-artifacts` tool ran in place of `ArtifactData`, and what it wrote cannot be told: no "
                  "ack of the page is noted. If it wrote the page, project again and send that with `ArtifactData`")


def _acked_names(call) -> list:
    """The projections (`ordo/<name>`, `lines/<id>`) a successful ArtifactData call set, each once."""
    tin, res = call.get("tool_input"), call.get("tool_response")
    if not isinstance(tin, dict) or not isinstance(res, dict):         # a reply that is no object says no write was kept
        return []
    if res.get("error") or res.get("is_error") or res.get("isError") or res.get("success") is False or res.get("ok") is False:
        return []
    done = res.get("db_write", {})
    if not isinstance(done, dict) or done.get("committed") is False:   # the page's service took the call and kept nothing
        return []
    action, sets = tin.get("action"), []
    if action == "set":
        sets = [tin]
    elif action == "batch" and isinstance(tin.get("writes"), list):
        sets = [w for w in tin["writes"] if isinstance(w, dict) and w.get("op") == "set"]
    names = ["%s/%s" % (w["collection"], w["doc_id"]) for w in sets
             if w.get("collection") in ("ordo", "lines") and isinstance(w.get("doc_id"), str) and w["doc_id"]]
    return list(dict.fromkeys(names))


def _ack_fault(home, why) -> list:
    """The words of an ack the store could not be asked for: none while the record is the files, where none is wanted;
    said where the record cannot be told."""
    from hypo import record
    try:
        if not record.at_store(home):
            return []
    except record.RecordFault:
        pass
    return ["STORE FAULT: the page's ack was not kept (%s)" % why]


def _ack(call, home) -> list:
    """`project.ack` for each document set that the store projected; the words of a failure. A document that is no
    projection of the store's (a page of another kind) is none of its business and leaves no line."""
    names = _acked_names(call)
    if not names:
        return []
    conn, why = _open_ro(home)
    if conn is None:
        return _ack_fault(home, why)
    try:
        known = {r[0] for r in conn.execute("SELECT name FROM projection")}
    except sqlite3.Error as e:
        return _ack_fault(home, e)
    finally:
        conn.close()
    from . import project
    at, bad = journal.now(), []
    for name in names:
        if name in known:
            try:
                project.ack(name, at, home=home)
            except (roles.StoreFail, sqlite3.Error, OSError) as e:
                bad.append("STORE UNREACHABLE: the page's ack of one document was not kept (%s). It is the hook's own "
                           "note: the page has the document, no write of this session's failed, and the hook tries "
                           "again by itself at its next call" % e)
    return bad


# ---------------------------------------------------------------- the view (hook_view.py)

def _hook_view():
    try:
        if importlib.util.find_spec(__package__ + ".hook_view") is None:
            return None
    except (ImportError, ValueError):
        return None
    return importlib.import_module(__package__ + ".hook_view")


def _is_role_ok(rec):
    return not rec.get("agent_id") and any(sub == "role" for _, sub in invocations(rec.get("command") or ""))


def _view(func, what, *args, taken=0):
    """hook_view's `func`, told how many characters stand before its words in the same output."""
    f = getattr(_hook_view(), func, None)
    if f is None:
        return None
    try:
        return f(*args, taken=taken)
    except Exception as e:  # noqa: BLE001 - fail visible
        return "STORE FAULT: %s was not delivered (%s: %s)" % (what, type(e).__name__, e)


# ---------------------------------------------------------------- entry

def main(event, stdin_text, env=None):
    """(exit, stdout_json or None). Always exit 0; a failure is said in the output."""
    env = os.environ if env is None else env
    if event not in EVENT_NAMES:
        return 0, json.dumps({"systemMessage": "STORE FAULT: no hook event %r" % event})
    try:
        call = json.loads(stdin_text or "{}")
        if not isinstance(call, dict):
            raise ValueError("hook input is not an object")
    except (ValueError, RecursionError) as e:
        words = "STORE FAULT: hook %s got unreadable input (%s)" % (event, e)
        return 0, json.dumps(_deny(words + "; a call it cannot read is refused") if event == "pre" else {"systemMessage": words})
    old = os.environ.get("PRINCIPAL_BUSY_MS")
    os.environ["PRINCIPAL_BUSY_MS"] = str(HOOK_BUSY_MS)   # a hook waits 200 ms, also inside core.attempt
    try:
        res = pre(call, env) if event == "pre" else check(event, call, env)
    except Exception as e:  # noqa: BLE001 - fail visible, never silent
        words = "STORE FAULT: hook %s failed (%s: %s)" % (event, type(e).__name__, e)
        res = {"systemMessage": words} if event in ("pre", "stop") else _out(event, words)
    finally:
        if old is None:
            os.environ.pop("PRINCIPAL_BUSY_MS", None)
        else:
            os.environ["PRINCIPAL_BUSY_MS"] = old
    return 0, (json.dumps(res) if res else None)


if __name__ == "__main__":
    ev = sys.argv[1] if len(sys.argv) > 1 else ""
    code, text = main(ev, sys.stdin.read(), os.environ)
    if text:
        print(text)
    sys.exit(code)
