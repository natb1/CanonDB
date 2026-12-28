#!/usr/bin/env python3
"""The launch gate: who may start an import fetcher, and when (build7 L2);
what the interviewer may start (build11); and which kinds are started no more
once the record is the store.

A PreToolUse hook on Agent and Task, installed by the plugin and so fired on
every launch of a helper in a project that has the plugin. Its first rule: a
launch whose `subagent_type` names `import-fetcher`, by any name
(bare, or after any plugin's prefix), is denied unless the turn launching it
carries an `agent_id` and is this plugin's coordinator, and the store's first
import reads `offered` (`principal init-check`, tools/store/first_import.py
`state`). The import fetcher reads every tab of the notebook, both sides, for
the store's first import and nothing else, so a launch by the main thread,
by the interviewer, by any other helper, or once the first import is made or
cannot run, is denied. A state that cannot be read, and input that does not
parse and names the kind, are denied too.

A second rule (build11) holds the interviewer to the coordinator. A helper may
start only the kinds the session's own tools list names, so the interviewer's
list names every kind the coordinator starts; this gate gives back the bound
that list gave: a launch by a main thread (no `agent_id`) whose turn is this
plugin's interviewer is denied unless its `subagent_type` is exactly this
plugin's coordinator, `<plugin>:coordinator`, and every `subagent_type` its raw
input names is that too. Input that does not parse and names the interviewer
is denied. A helper's launches, and a session not started as the interviewer,
are not touched by it.

A third rule holds where the record is the store, and where it cannot be told
(tools/hypo/record.py; a machine with no store is told, `files`). This
plugin's clean-reader, question-reader, grader and import-fetcher are then
denied to every launcher: a `principal` command does each one's work, or it is
done. Its fetcher is denied to every launcher but the coordinator. Another
plugin's agent of the same bare name is not touched (`kind_of`), and at `files`
nothing is. It is asked first, so that the reason given names the command. The
rules above hold beside it. Every other launch gets no opinion.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
AGENTS = os.path.join(ROOT, "agents")
TOOLS = os.path.join(ROOT, "tools")

FETCHER = "import-fetcher"
COORDINATOR = "coordinator"
INTERVIEWER = "interviewer"
READER = "fetcher"
RECORD = os.path.join(TOOLS, "hypo", "record.py")
#: the kinds no launcher starts once the record is the store, and what does their work
RETIRED = {"clean-reader": "use `principal seal-turn`",
           "question-reader": "use `principal draft-question`",
           "grader": "use `principal grade`",
           FETCHER: "the copy is done"}
FAULT = ("where the record is cannot be told (`principal switch check` says why), so a %s is not "
         "launched until that is mended")
READS = ("the record is the store: a fetcher is launched by the sitting's coordinator alone; read "
         "the record with `principal view`, `show` or `find`")
REFUSED = ("an import fetcher is launched by the sitting's coordinator alone, for a copy "
           "job, while the store's first import is offered")
SPEAKER = ("the interviewer starts the coordinator alone, by the plugin's name; the "
           "coordinator starts every other kind")


def _sibling(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    KINDS = _sibling("principal_kinds", "kinds.py")
    if not all(callable(getattr(KINDS, n, None)) for n in ("kind_of", "named_any", "spelled",
                                                            "plugin_name")):
        raise ImportError("kinds.py")
except BaseException:  # no rule is no decision: the call is blocked
    sys.stderr.write("The plugin's hooks/kinds.py does not load, so this gate blocks every "
                     "call until the plugin is whole again.\n")
    sys.exit(2)


def _answer(decision: str, reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


def record_is(env):
    """`files` or `store`, as tools/hypo/record.py tells it; None where it
    cannot be told, or that file does not load."""
    try:
        if TOOLS not in sys.path:
            sys.path.insert(0, TOOLS)
        spec = importlib.util.spec_from_file_location("principal_record", RECORD)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        got = module.read(KINDS.store_home(env)).record
    except Exception:  # noqa: BLE001 - a RecordFault or none: not told
        return None
    return got if got in ("files", "store") else None


def coordinator(call, env, plugin, own) -> bool:
    return bool(call.get("agent_id")) and KINDS.kind_of(
        call.get("agent_type"), (COORDINATOR,), plugin, call.get("cwd"), env, own) == COORDINATOR


def retired_launch(call, target, env, plugin, own) -> dict:
    """The third rule; {} where it does not deny."""
    kinds = tuple(RETIRED) + (READER,)
    name = target.strip().casefold() if isinstance(target, str) else ""
    if not KINDS.named_any(name, kinds):
        return {}
    where = record_is(env)
    if where == "files":
        return {}
    try:
        kind = KINDS.kind_of(name, kinds, plugin.casefold(), call.get("cwd"), env, own)
        if not kind or kind == READER and coordinator(call, env, plugin, own):
            return {}
    except Exception:  # noqa: BLE001 - whose agent it is cannot be read: taken for this plugin's
        kind = name.rsplit(":", 1)[-1]
    if where is None:
        return _answer("deny", FAULT % kind)
    return _answer("deny", READS if kind == READER else "retired-kind: %s, %s" % (kind, RETIRED[kind]))


def offered(env, cwd) -> bool:
    """Whether the store's first import reads `offered`; False where it cannot be read."""
    try:
        if TOOLS not in sys.path:
            sys.path.insert(0, TOOLS)
        from store import first_import
        return first_import.state(env=env, cwd=cwd).get("state") == "offered"
    except Exception:  # noqa: BLE001 - a state not read is no offer
        return False


def speaker_launch(call, target, raw, env, plugin, own) -> dict:
    """build11: a main thread that is this plugin's interviewer launches its
    coordinator, by the plugin's name, and nothing else; None where the rule
    does not apply."""
    if call.get("agent_id") or KINDS.kind_of(call.get("agent_type"), (INTERVIEWER,), plugin,
                                             call.get("cwd"), env, own) != INTERVIEWER:
        return None
    wanted = plugin + ":" + COORDINATOR if plugin else None
    if not wanted or target != wanted:
        return _answer("deny", SPEAKER)
    if raw is not None and any(KINDS.spelled(m) != wanted for m in NAMED.findall(raw)):
        return _answer("deny", SPEAKER)              # a second subagent_type, or one escaped
    return {}


def decide(call, env=None, plugin=None, own: str = AGENTS, raw=None) -> dict:
    if not isinstance(call, dict):
        return {}
    env = os.environ if env is None else env
    given = call.get("tool_input")
    target = given.get("subagent_type") if isinstance(given, dict) else None
    plugin = KINDS.plugin_name() if plugin is None else plugin
    retired = retired_launch(call, target, env, plugin, own)
    if retired:
        return retired
    speaker = speaker_launch(call, target, raw, env, plugin, own)
    if speaker:
        return speaker
    if not isinstance(target, str) or not KINDS.named_any(target.strip().casefold(), (FETCHER,)):
        return {}
    cwd = call.get("cwd")
    if not coordinator(call, env, plugin, own):
        return _answer("deny", REFUSED)
    if not offered(env, cwd if isinstance(cwd, str) and cwd else None):
        return _answer("deny", REFUSED + "; it is not offered now")
    return record_session(call.get("session_id"), env)


#: a session's id, as the bash gate's SESSION reads it
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}\Z")


def record_session(session, env) -> dict:
    """build10 R4: an admitted launch records its session, one empty file
    `<store home>/store/s1/fetch-sessions/<session id>`, so that the first
    import removes and lifts the transcripts of the sessions it recorded
    alone, never another run's in the shared `projects` directory. An id
    that does not read as one, or a record that cannot be made, denies."""
    if not isinstance(session, str) or not SESSION.match(session):
        return _answer("deny", REFUSED + "; the session's id cannot be read")
    where = os.path.join(KINDS.store_home(env), "store", "s1", "fetch-sessions")
    try:
        os.makedirs(where, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(where, session), os.O_WRONLY | os.O_CREAT, 0o600)
        os.close(fd)
    except OSError:
        return _answer("deny", REFUSED + "; the launch cannot be recorded")
    return {}


#: the kind named in input that does not parse
NAMED = re.compile(rb'"subagent_type"\s*:\s*"((?:[^"\\]|\\.)*)"')


def unparsed(raw: bytes) -> dict:
    if INTERVIEWER.encode() in raw:                  # build11: the speaker's turn, unread
        return _answer("deny", "the call cannot be read; nothing is launched")
    found = NAMED.search(raw)
    if found and KINDS.named_any(KINDS.spelled(found.group(1)).strip().casefold(), (FETCHER,)):
        return _answer("deny", "the call cannot be read; nothing is launched")
    if FETCHER.encode() in raw:
        return _answer("deny", "the call cannot be read; nothing is launched")
    kinds = tuple(RETIRED) + (READER,)               # the third rule: any of them the input may name
    names = [KINDS.spelled(m).strip().casefold() for m in NAMED.findall(raw)]
    if (any(KINDS.named_any(n, kinds) for n in names) if names
            else any(k.encode() in raw for k in kinds)) and record_is(os.environ) != "files":
        return _answer("deny", "the call cannot be read; nothing is launched")
    return {}


def main() -> int:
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
        decision = decide(call, raw=raw)
    except Exception:  # pragma: no cover - a launch of the kind fails closed
        decision = _answer("deny", "the call cannot be read; nothing is launched") \
            if FETCHER.encode() in raw or INTERVIEWER.encode() in raw else {}
    print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
