#!/usr/bin/env python3
"""The readers' read gate: the question each was handed, and nothing else.

A PreToolUse hook on Read, installed by the plugin and so fired on every
Read of every turn in a project that has the plugin. It decides nothing for
any turn but the clean reader's: for those it answers with no opinion, and
the harness's ordinary permissions apply. For the clean reader it is what
keeps a reader whose answer is the whole of a fidelity test from the
sitting's other files: the principal's answers, the sealed replies and
their grades, the rows files, the results, and the transcripts. The
reader's definition grants it Read to take the question's file, and Read is
not confined to a path by that definition, so this gate is.

The one place a clean reader may read: a file whose parent directory is
named `questions`, with no directory on its path named `answers`,
`replies`, `results`, `sealed`, `rows`, `check` or `coordinator`, its links
resolved, held as `kinds.py` holds a path (outside the project, the
plugin's root and `~/.claude`, a session's `~/.claude/jobs/<id>/tmp` aside),
and below a scratch root the gates recognise (`/tmp/claude-*/…/scratchpad/`,
`~/.claude/jobs/<id>/tmp/`, or a served root's `sittings/`, `kinds.py`): the sitting's scratch, where the entry point
writes each question. Such a file is admitted with an allow. A file of that
shape that is not below a recognised scratch root gets no opinion, never an
allow, and the harness's ordinary permissions apply to it; every other read
is refused. The project is found
as every gate of the plugin finds it: `CLAUDE_PROJECT_DIR`, the cwd, and the
nearest ancestor of the cwd that holds `.principal` or `.git`. Which
question it was handed is not known here, so a reader could open another
question of the same sitting; a question holds no answer, and that is the
residue. A sitting's scratch therefore has no directory of those five names
on its own path, as the sitting's entry point says.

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

Which turn is the clean reader or the question reader: `kinds.py`, which
every gate of this plugin shares. By this plugin's name in front of it always; by its bare name in a
project whose own definition is byte for byte the plugin's, or that names a
notebook (a differing copy there is confined all the same); and where
the plugin's manifest cannot be read, by any name ending `:clean-reader` (or
`:question-reader`).

Either reader may also read one thing more: a read of the notebook too
large for the conversation, which the harness saves to a file and tells
the reader to Read. The file stands in the session's `tool-results`
directory, `<projects>/<project>/<session>/tool-results/`, which the main
session and every helper of it share; so what admits it is not where it
stands but the reader's own transcript. It is admitted, with no opinion,
never an allow, only where the call names its session and its agent (the
hook input's `session_id`, `agent_id` and `transcript_path`); the agent's
transcript is `<session>/subagents/agent-<agent id>.jsonl` beside the
session's own `<session>.jsonl`, no step of it a link; and that transcript
holds a call of the connector's read (`mcp__…Claude_Docs__read`) whose
result is the harness's line naming that very file, read as
`tools/hypo/views.py` reads it, at its fixed place and in one of its two
shapes. The path is absolute, holds no `..`, is not a link, and stands,
resolved, directly in that session's `tool-results` directory under the
shape's name: `mcp-…Claude_Docs-read-<id>.txt`, or `<call id>.json`. A file
saved from another agent's read, the main session's, or any other tool's,
and any other file of that directory, is refused.

A guarded turn fails closed: a call the gate cannot make sense of is
refused, input that does not parse among them where it names the clean
reader by any name. A refusal is one line and names no file.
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
GUARDED = (AGENT, QUESTION_READER)
#: a question's directory of a line: a number in ASCII digits, from 1
NUMBER = re.compile(r"[1-9][0-9]*")
LINES = "lines"
QUESTION_FILE = "question.md"

#: the directory a question stands in, and those no path may pass through
QUESTIONS = "questions"
FORBIDDEN = ("answers", "replies", "results", "sealed", "rows", "check", "coordinator")

REFUSED = ("a clean reader reads the question file it was handed, in the "
           "sitting's questions directory, and the notebook, its own saved reads of it "
           "among it, and nothing else")
REFUSED_QUESTION = ("a question reader reads the question file it was handed, a question's "
                    "question.md in a line's directory of the sitting's scratch, and the "
                    "notebook, its own saved reads of it among it, and nothing else")


def guarded(call: dict, env, plugin: str, own: str = AGENTS) -> bool:
    """Whether the turn making the call is the clean reader's."""
    return KINDS.kind_of(call.get("agent_type"), (AGENT,), plugin, call.get("cwd"),
                         env, own) == AGENT


def question_reader(call: dict, env, plugin: str, own: str = AGENTS) -> bool:
    """Whether the turn making the call is the question reader's."""
    return KINDS.kind_of(call.get("agent_type"), (QUESTION_READER,), plugin, call.get("cwd"),
                         env, own) == QUESTION_READER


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


#: a helper's id and a session's id, as `tools/hypo/views.py` holds them
HELPER_ID = re.compile(r"[A-Za-z0-9]{1,64}\Z")
SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}\Z")


def _views():
    """`tools/hypo/views.py`, which reads the harness's lines for a saved read."""
    tools = os.path.join(os.path.dirname(HERE), "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    from hypo import views
    return views


def own_transcript(call: dict) -> str:
    """The transcript of the agent making the call, from the hook input:
    `<dir>/<session>/subagents/agent-<agent id>.jsonl`, `<dir>` the directory
    of the session's own `<session>.jsonl` the input names (or the input
    names the agent's transcript itself); '' where the input names no agent,
    no session, or a transcript of another shape, or a step of the path is a
    link or the transcript is no regular file."""
    agent, session = call.get("agent_id"), call.get("session_id")
    named = call.get("transcript_path")
    if not (isinstance(agent, str) and HELPER_ID.match(agent)
            and isinstance(session, str) and SESSION_ID.match(session)
            and isinstance(named, str) and os.path.isabs(named)
            and ".." not in named.split("/") and "\0" not in named):
        return ""
    leaf = "agent-%s.jsonl" % agent
    if os.path.basename(named) == leaf:
        base = os.path.dirname(os.path.dirname(os.path.dirname(named)))
        if os.path.dirname(named) != os.path.join(base, session, "subagents"):
            return ""
    elif os.path.basename(named) == session + ".jsonl":
        base = os.path.dirname(named)
    else:
        return ""
    steps = [os.path.join(base, session)]
    steps.append(os.path.join(steps[-1], "subagents"))
    steps.append(os.path.join(steps[-1], leaf))
    if any(os.path.islink(p) for p in steps) or not os.path.isfile(steps[-1]):
        return ""
    return steps[-1]


def is_own_saved_read(path: str, call: dict) -> bool:
    """Whether a path is a file the harness saved from a read of the
    notebook's connector made by the agent making the call: named, at its
    fixed place, by a result to such a read in that agent's own transcript,
    and standing, no link, directly in its session's `tool-results`."""
    if not os.path.isabs(path) or ".." in path.split("/") or "\0" in path:
        return False
    transcript = own_transcript(call)
    if not transcript or os.path.islink(path) or not os.path.isfile(path):
        return False
    views = _views()
    root = views.tool_results_of(transcript)
    if os.path.islink(root):
        return False
    real = os.path.realpath(path)
    calls = {}
    with open(transcript, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            message = row.get("message") if isinstance(row, dict) else None
            if not isinstance(message, dict) or not isinstance(message.get("content"), list):
                continue
            for part in message["content"]:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_use" and message.get("role") == "assistant":
                    if views.asked(part) is not None and isinstance(part.get("id"), str):
                        calls[part["id"]] = True
                elif part.get("type") == "tool_result" and part.get("tool_use_id") in calls:
                    saved, named = views.side_file(part.get("content"), part["tool_use_id"])
                    if saved is None or not os.path.isabs(saved):
                        continue
                    if os.path.realpath(saved) == real and not views.admitted(saved, root, named):
                        return True
    return False


def _answer(decision: str, reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


def decide(call, env=None, plugin=None, own: str = AGENTS) -> dict:
    """The permission decision for one tool call, as the hook's JSON output.
    An empty object is no decision, which is what every turn but the clean
    reader's gets."""
    if not isinstance(call, dict):
        return {}
    env = os.environ if env is None else env
    plugin = KINDS.plugin_name() if plugin is None else plugin
    tool = call.get("tool_name", "")
    tool_input = call.get("tool_input")
    path = tool_input.get("file_path", "") if isinstance(tool_input, dict) else ""
    if question_reader(call, env, plugin, own):
        try:
            admitted = tool == "Read" and isinstance(path, str) and bool(path) \
                and (is_line_question(path, call.get("cwd"), env)
                     or is_own_saved_read(path, call))
        except (TypeError, ValueError, OSError, ImportError):
            admitted = False
        # admitted is no opinion, never an allow: the harness's permissions decide it
        return {} if admitted else _answer("deny", REFUSED_QUESTION)
    if not guarded(call, env, plugin, own):
        return {}
    try:
        admitted = tool == "Read" and isinstance(path, str) and bool(path) \
            and is_question(path, call.get("cwd"), env)
    except (TypeError, ValueError, OSError):  # a path the system cannot resolve is no question
        admitted = ""
    if admitted == "scratch":
        return _answer("allow", "the question")
    if admitted == "elsewhere":
        return {}
    try:
        saved = tool == "Read" and isinstance(path, str) and bool(path) \
            and is_own_saved_read(path, call)
    except (TypeError, ValueError, OSError, ImportError):
        saved = False
    # a saved read of its own is no opinion, never an allow
    return {} if saved else _answer("deny", REFUSED)


def _refusal(agent: str) -> str:
    """The refusal's sentence for the reader a name names."""
    return REFUSED_QUESTION if KINDS.named_any(agent, (QUESTION_READER,)) else REFUSED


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
