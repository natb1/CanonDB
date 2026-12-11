#!/usr/bin/env python3
"""The readers' read gate: the question each was handed, the notebook's
filtered views, and nothing else.

A PreToolUse hook on Read and on every tool of the document connector
(`…Claude_Docs__<verb>`, under any server's name), installed by the plugin
and so fired on every such call of every turn in a project that has the
plugin. It decides nothing for any turn but the three guarded kinds', the
clean reader's, the question reader's and the comparer's: for every other
turn it answers with no opinion, and the harness's ordinary permissions
apply. The speaker, the grader, the reviewer, the fetcher, the checker and
the recorders are not guarded here: the speaker draws and grades its own
predictions, and the others must see a note whole or draw no answer of the
user's.

None of the three reads the notebook live. A note on a question's tab may
carry a sealed prediction after the mark `sealed prediction (`, which must
not reach a reader that draws or judges against the user's record; a filter
on the connector's reply fails open, so each takes the notebook from a
job's filtered views instead, written by `tools/hypo/views.py` with every
marked part cut: `<scratch root>/…/coordinator/filtered/<job id>/`, its
`manifest.json` and one file a tab, a plain name, no directory of the
sitting's names between the scratch root and `coordinator`, held as
`kinds.py` holds a path. Such a file gets no opinion, never an allow. Every
call of the connector by the three is refused but `guide`, which returns
no text of a document, and the comparer's `update`, which the notebook's
write gate decides; the definitions grant none of them the connector's
read, so this is the second of two guards. Raw views, the harness's saved
reads under `tool-results/` and transcripts are refused with the rest.

The one other place a clean reader may read: a file whose parent directory
is named `questions`, with no directory on its path named `answers`,
`replies`, `results`, `sealed`, `rows`, `check` or `coordinator`, its links
resolved, held as `kinds.py` holds a path (outside the project, the
plugin's root and `~/.claude`, a session's `~/.claude/jobs/<id>/tmp` aside),
and below a scratch root the gates recognise (`/tmp/claude-*/…/scratchpad/`,
`~/.claude/jobs/<id>/tmp/`, or a served root's `sittings/`, `kinds.py`): the
sitting's scratch, where the entry point writes each question. Such a file
is admitted with an allow. A file of that shape that is not below a
recognised scratch root gets no opinion, never an allow, and the harness's
ordinary permissions apply to it; every other read is refused. The project
is found as every gate of the plugin finds it: `CLAUDE_PROJECT_DIR`, the
cwd, and the nearest ancestor of the cwd that holds `.principal` or `.git`.
Which question it was handed is not known here, so a reader could open
another question of the same sitting; a question holds no answer, and that
is the residue. A sitting's scratch therefore has no directory of those
names on its own path, as the sitting's entry point says.

The question reader, which reads a question drafted for the AI's own record
for whether it leads the answerer, is held the same way to one shape of
file: a question's `question.md` in a line's directory of the sitting's
scratch, `<scratch root>/…/lines/<line>/<n>/question.md`, `<n>` a number in
ASCII digits from 1, below a scratch root the gates recognise, with no
directory of the sitting's names (`kinds.py`) between the root and it, held
as `kinds.py` holds a path. Such a file gets no opinion, never an allow, so
that the harness's own permissions still decide it; every other read of the
question reader is refused, the line's packet, draws and records among them.
It could open another question of a line, which holds no answer.

The comparer reads a line of the AI's answers whole: any file of a line's
directory, `<scratch root>/…/lines/<line>/…`, outside what the line set
aside (`held/`), with no directory of the sitting's names anywhere on its
path below the root, held as `kinds.py` holds a path. Such a file gets no
opinion, never an allow. The sealed replies, the speaker's prediction
words, the rows files, the graph and the brief's copy are not under a
line's directory, and are refused.

Which turn is which kind: `kinds.py`, which every gate of this plugin
shares. By this plugin's name in front of it always; by its bare name in a
project whose own definition is byte for byte the plugin's, or that names a
notebook (a differing copy there is confined all the same); and where the
plugin's manifest cannot be read, by any name ending `:clean-reader` (or
`:question-reader`, `:comparer`).

A guarded turn fails closed: a call the gate cannot make sense of is
refused, input that does not parse among them where it names a guarded
kind by any name. A refusal is one line and names no file.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.join(os.path.dirname(HERE), "agents")


def _sibling(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: what the gates take from `kinds.py`; a file without them is no rule
SHARED = ("kind_of", "named_any", "spelled", "plugin_name", "places", "defined_here",
          "consumer", "held", "resolved", "within", "within_folded", "claude_home",
          "in_jobs_tmp", "project_roots", "plugin_roots", "under", "below_scratch")

try:
    KINDS = _sibling("principal_kinds", "kinds.py")
    if not all(callable(getattr(KINDS, n, None)) for n in SHARED):
        raise ImportError("kinds.py")
except BaseException:  # no rule is no decision: the call is blocked
    sys.stderr.write("The plugin's hooks/kinds.py does not load, so this gate blocks every "
                     "call until the plugin is whole again.\n")
    sys.exit(2)

#: the agents this gate guards
AGENT = "clean-reader"
QUESTION_READER = "question-reader"
COMPARER = "comparer"
GUARDED = (AGENT, QUESTION_READER, COMPARER)
#: a question's directory of a line: a number in ASCII digits, from 1
NUMBER = re.compile(r"[1-9][0-9]*")
LINES = "lines"
QUESTION_FILE = "question.md"
#: what a line set aside, which its index leaves out
HELD = "held"

#: the directory a question stands in, and those no path may pass through
QUESTIONS = "questions"
FORBIDDEN = ("answers", "replies", "results", "sealed", "rows", "check", "coordinator")

#: the filtered views of a job: `<scratch>/…/coordinator/filtered/<job id>/<file>`
COORDINATOR = "coordinator"
FILTERED = "filtered"
#: a job's id, as the board and the shell gate hold it
JOB_ID = re.compile(r"[a-z0-9]+-[a-z0-9]+-[a-z0-9]+-[a-z]+\Z")
#: a file of a filtered directory: the manifest, or a view by a plain name
VIEW_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,254}\Z")

#: the document connector's tools, under any server's name: `…Claude_Docs__<verb>`
DOCS = "Claude_Docs__"
#: the connector's verbs that return no text of a document, open to every guarded kind
DOCS_OPEN = ("guide",)
#: the verb the comparer writes by, which the notebook's write gate decides
DOCS_COMPARER = ("update",)

REFUSED = ("a clean reader reads the question file it was handed, in the "
           "sitting's questions directory, and the notebook's filtered views, "
           "and nothing else")
REFUSED_QUESTION = ("a question reader reads the question file it was handed, a question's "
                    "question.md in a line's directory of the sitting's scratch, and the "
                    "notebook's filtered views, and nothing else")
REFUSED_COMPARER = ("a comparer reads the files of a line's directory of the sitting's "
                    "scratch and the notebook's filtered views, and nothing else")
REFUSED_DOCS = ("this reader takes the notebook from its filtered views, never from the "
                "document connector")


def guarded(call: dict, env, plugin: str, own: str = AGENTS) -> bool:
    """Whether the turn making the call is the clean reader's."""
    return KINDS.kind_of(call.get("agent_type"), (AGENT,), plugin, call.get("cwd"),
                         env, own) == AGENT


def question_reader(call: dict, env, plugin: str, own: str = AGENTS) -> bool:
    """Whether the turn making the call is the question reader's."""
    return KINDS.kind_of(call.get("agent_type"), (QUESTION_READER,), plugin, call.get("cwd"),
                         env, own) == QUESTION_READER


def comparer(call: dict, env, plugin: str, own: str = AGENTS) -> bool:
    """Whether the turn making the call is the comparer's."""
    return KINDS.kind_of(call.get("agent_type"), (COMPARER,), plugin, call.get("cwd"),
                         env, own) == COMPARER


def _below(path: str, cwd, env):
    """The components of a path below a recognised scratch root, its links
    resolved and held as `kinds.py` holds a path; None where it is not."""
    if isinstance(cwd, str) and cwd and not os.path.isabs(path):
        path = os.path.join(cwd, path)
    where = KINDS.held(path, cwd, env)
    if not where:
        return None
    return KINDS.below_scratch(where, env) or None


def is_filtered(path: str, cwd, env) -> bool:
    """Whether a path is a file of a job's filtered views,
    `<scratch root>/…/coordinator/filtered/<job id>/<file>`: `<file>` a plain
    name (the manifest, or a view), no directory of the sitting's names
    between the root and `coordinator`."""
    parts = _below(path, cwd, env)
    if not parts or len(parts) < 4:
        return False
    coordinator, filtered, job, name = parts[-4:]
    if coordinator != COORDINATOR or filtered != FILTERED or not JOB_ID.match(job):
        return False
    if not VIEW_FILE.match(name) or ".." in name:
        return False
    return not any(p in KINDS.SITTING or p in FORBIDDEN for p in parts[:-4])


def is_line_file(path: str, cwd, env) -> bool:
    """Whether a path is a file of a line's directory,
    `<scratch root>/…/lines/<line>/…/<file>`, outside what the line set aside
    (`held`), no directory of the sitting's names on its path below the root."""
    parts = _below(path, cwd, env)
    if not parts or LINES not in parts[:-1]:
        return False
    at = parts.index(LINES)
    rest = parts[at + 1:]
    if len(rest) < 2 or not all(rest):
        return False
    if HELD in rest[:-1] or any(p in KINDS.SITTING or p in FORBIDDEN for p in parts):
        return False
    return True


def is_line_question(path: str, cwd, env) -> bool:
    """Whether a path is a question's file of a line, `…/lines/<line>/<n>/question.md`
    below a recognised scratch root, through no directory of the sitting's
    names, held outside the project, the plugin's root and `~/.claude`."""
    if isinstance(cwd, str) and cwd and not os.path.isabs(path):
        path = os.path.join(cwd, path)
    where = KINDS.held(path, cwd, env)
    if not where:
        return False
    parts = KINDS.below_scratch(where, env)
    if not parts or len(parts) < 4:
        return False
    lines, line, number, name = parts[-4:]
    if lines != LINES or not line or not NUMBER.fullmatch(number) or name != QUESTION_FILE:
        return False
    return not any(p in KINDS.SITTING or p in FORBIDDEN for p in parts[:-4])


def is_question(path: str, cwd, env) -> str:
    """Whether a path is a question file: its parent named `questions`,
    through no forbidden directory, held outside the project, the plugin's
    root and `~/.claude`. "scratch" where it stands below a recognised
    scratch root, "elsewhere" where not, '' where it is no question."""
    if isinstance(cwd, str) and cwd and not os.path.isabs(path):
        path = os.path.join(cwd, path)
    where = KINDS.held(path, cwd, env)
    if not where:
        return ""
    parts = where.split(os.sep)
    if len(parts) < 3 or parts[-2] != QUESTIONS or not parts[-1]:
        return ""
    if any(p in FORBIDDEN for p in parts[:-1]):
        return ""
    return "scratch" if KINDS.under(where, QUESTIONS, env) else "elsewhere"


def _answer(decision: str, reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


def _docs(tool, kind: str):
    """The decision on a call of the document connector by a guarded kind,
    or None where the tool is not the connector's: a verb that returns no
    text of a document gets no opinion, the comparer's write is the
    notebook's write gate's to decide, and every other verb, a read, a
    search, the comments' query and an export among them, is refused."""
    if not isinstance(tool, str) or DOCS not in tool:
        return None
    verb = tool.rsplit(DOCS, 1)[1]
    if verb in DOCS_OPEN or (kind == COMPARER and verb in DOCS_COMPARER):
        return {}
    return _answer("deny", REFUSED_DOCS)


def decide(call, env=None, plugin=None, own: str = AGENTS) -> dict:
    """The permission decision for one tool call, as the hook's JSON output.
    An empty object is no decision, which is what every turn but a guarded
    kind's gets."""
    if not isinstance(call, dict):
        return {}
    env = os.environ if env is None else env
    plugin = KINDS.plugin_name() if plugin is None else plugin
    tool = call.get("tool_name", "")
    tool_input = call.get("tool_input")
    path = tool_input.get("file_path", "") if isinstance(tool_input, dict) else ""
    cwd = call.get("cwd")
    reading = tool == "Read" and isinstance(path, str) and bool(path)
    if question_reader(call, env, plugin, own):
        docs = _docs(tool, QUESTION_READER)
        if docs is not None:
            return docs
        try:
            admitted = reading and (is_line_question(path, cwd, env)
                                    or is_filtered(path, cwd, env))
        except (TypeError, ValueError, OSError):
            admitted = False
        # admitted is no opinion, never an allow: the harness's permissions decide it
        return {} if admitted else _answer("deny", REFUSED_QUESTION)
    if comparer(call, env, plugin, own):
        docs = _docs(tool, COMPARER)
        if docs is not None:
            return docs
        try:
            admitted = reading and (is_line_file(path, cwd, env)
                                    or is_filtered(path, cwd, env))
        except (TypeError, ValueError, OSError):
            admitted = False
        # admitted is no opinion, never an allow: the harness's permissions decide it
        return {} if admitted else _answer("deny", REFUSED_COMPARER)
    if not guarded(call, env, plugin, own):
        return {}
    docs = _docs(tool, AGENT)
    if docs is not None:
        return docs
    try:
        admitted = reading and is_question(path, cwd, env)
    except (TypeError, ValueError, OSError):  # a path the system cannot resolve is no question
        admitted = ""
    if admitted == "scratch":
        return _answer("allow", "the question")
    if admitted == "elsewhere":
        return {}
    try:
        filtered = reading and is_filtered(path, cwd, env)
    except (TypeError, ValueError, OSError):
        filtered = False
    # a filtered view is no opinion, never an allow
    return {} if filtered else _answer("deny", REFUSED)


def _refusal(agent: str) -> str:
    """The refusal's sentence for the guarded kind a name names."""
    if KINDS.named_any(agent, (QUESTION_READER,)):
        return REFUSED_QUESTION
    if KINDS.named_any(agent, (COMPARER,)):
        return REFUSED_COMPARER
    return REFUSED


#: an agent type in input that does not parse
NAMED = re.compile(rb'"agent_type"\s*:\s*"((?:[^"\\]|\\.)*)"')


def unparsed(raw: bytes) -> dict:
    """Input that does not parse: refused where it names either reader by
    any name, no opinion otherwise."""
    found = NAMED.search(raw)
    if not found:
        return {}
    agent = KINDS.spelled(found.group(1))
    return _answer("deny", _refusal(agent)) if KINDS.named_any(agent, GUARDED) else {}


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
    except Exception:  # pragma: no cover - a guarded turn fails closed
        agent = call.get("agent_type") if isinstance(call, dict) else None
        decision = _answer("deny", _refusal(agent)) \
            if isinstance(agent, str) and KINDS.named_any(agent, GUARDED) else {}
    print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
