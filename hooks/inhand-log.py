#!/usr/bin/env python3
"""The helpers a session starts, recorded with no act of the session.

One hook on three events, installed by the plugin, each by the session's id
the harness gives it (`hypo/inhand.py`):

- PreToolUse on the Agent tool: a launch is recorded, its kind (the
  `subagent_type`, `general-purpose` where none is named), its description
  and the time;
- SubagentStart: the oldest launch of that kind not yet started is given the
  helper's id; a start with no launch recorded is added;
- SubagentStop: the helper's launch is marked ended, and is no longer in
  hand;
- PostToolUse on the Agent tool: the newest launch of that kind and
  description not yet returned is marked returned, with the helper's id the
  tool's result names, so that a launch is tied to the helper it ran by its
  own call, whatever row the start was given.

Each row it writes carries the session id of the hook's own input and the
SHA-256 of this file, `mixed` where two versions of it wrote one row.

What is recorded is printed back, with its age, before a compaction
(`inhand-precompact.py`) and after one (`brief-session.py inhand`), beside
the list the session keeps itself. The record is kept in the brief's
directory under the session's id, outside every repository, or, where the
record is the store (`hypo.record`), in the session's row of the store. The
hook decides nothing; where the project names no notebook, or the call cannot
be read, it records nothing.

What could not be recorded is never lost unseen: it is kept in a file of its
own, 0600, under `switch/` in the principal's home, and said. On the Agent
tool's own events it is said to the session, as additional context; on a
helper's start and stop it is said to the user, since what a start adds goes
into the helper's own context, which holds nothing but what its kind is given.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))


#: the most of a fault's words said
SAID = 300


def _words():
    spec = importlib.util.spec_from_file_location("principal_hookwords",
                                                  os.path.join(HERE, "hookwords.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def own_hash():
    """The SHA-256 of this hook's own file, stamped on each row it writes,
    so that `tools/smoke.py` takes only rows written by the code its key
    names; None where the file cannot be read."""
    try:
        with open(os.path.abspath(__file__), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


def recordable(call) -> bool:
    """Whether the call is one this hook records."""
    event = call.get("hook_event_name")
    if event in ("PreToolUse", "PostToolUse"):
        return call.get("tool_name") in ("Agent", "Task")
    return event in ("SubagentStart", "SubagentStop") and bool(call.get("agent_id"))


def _why(exc) -> str:
    """The fault as it may be said: the record's own words, which name no id
    and no path; of any other, its class, the whole being in the kept file."""
    if type(exc).__name__ == "RecordFault":
        return " ".join(str(exc).split())[:SAID]
    if type(exc).__name__ == "Stale":
        return "other writes came between, three times"
    return type(exc).__name__


def keep(call, exc, env=None) -> str:
    """The launch not recorded, and the whole of the fault, in a 0600 file of
    its own under the principal's home; its name there. The home is found
    here, by the environment as `store/paths.py` finds it, so that a tool that
    does not load loses nothing."""
    env = os.environ if env is None else env
    home = env.get("PRINCIPAL_HOME") or os.path.join(os.path.expanduser("~"), ".claude",
                                                     "principal")
    where = os.path.join(os.path.abspath(home), "switch")
    os.makedirs(where, mode=0o700, exist_ok=True)
    given = call.get("tool_input") if isinstance(call.get("tool_input"), dict) else {}
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "event": call.get("hook_event_name"), "session": call.get("session_id"),
           "cwd": call.get("cwd"), "kind": given.get("subagent_type") or call.get("agent_type"),
           "description": given.get("description"), "agent_id": call.get("agent_id"),
           "why": "%s: %s" % (type(exc).__name__, exc)}
    if call.get("hook_event_name") == "PostToolUse":
        try:
            from hypo import inhand
            row["agent_id"] = inhand.agent_of(call.get("tool_response"))
        except Exception:  # noqa: BLE001 - the rest is kept all the same
            pass
    fd, path = tempfile.mkstemp(prefix="launch-%s-" % time.strftime("%Y%m%dT%H%M%SZ",
                                                                   time.gmtime()),
                                suffix=".json", dir=where)        # mkstemp makes it 0600
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(row, fh, indent=1, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    return "switch/" + os.path.basename(path)


def lost(call, exc, env=None) -> dict:
    """What the hook prints where the call was not recorded."""
    try:
        kept = "it is kept in %s under the principal's home" % keep(call, exc, env)
    except Exception as other:  # noqa: BLE001 - said, whatever it was
        kept = "and it could not be kept either (%s)" % type(other).__name__
    event = call.get("hook_event_name")
    words = "LAUNCH NOT RECORDED: this %s of a helper is not in the record of launches (%s); %s." \
        % ({"PreToolUse": "launch", "PostToolUse": "return", "SubagentStart": "start"}.get(
            event, "stop"), _why(exc), kept)
    if event in ("PreToolUse", "PostToolUse"):
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": words}}
    return {"systemMessage": words}


def record(call, env=None, b=None) -> bool:
    env = os.environ if env is None else env
    if not isinstance(call, dict):
        return False
    if not recordable(call):
        return False
    b = b or _words()
    root, directory = b.where(call.get("cwd"), env)
    if not root or not directory:
        return False
    from hypo import inhand
    from store.roles import Actor
    session = call.get("session_id")
    # the store's own hook, of the session the harness names: no kind, no call
    by = {"actor": Actor(kind=None, session=session, call=None, agent_id=None, terminal=False),
          "cwd": call.get("cwd")}
    event = call.get("hook_event_name")
    at = inhand.now()
    hook = own_hash()
    if event == "PreToolUse" and call.get("tool_name") in ("Agent", "Task"):
        given = call.get("tool_input") if isinstance(call.get("tool_input"), dict) else {}
        return inhand.launched(directory, session, given.get("subagent_type"),
                               given.get("description"), at, hook, **by)
    if event == "SubagentStart" and call.get("agent_id"):
        return inhand.started(directory, session, call.get("agent_type"), call["agent_id"], at,
                              hook, **by)
    if event == "PostToolUse" and call.get("tool_name") in ("Agent", "Task"):
        given = call.get("tool_input") if isinstance(call.get("tool_input"), dict) else {}
        return inhand.returned(directory, session, given.get("subagent_type"),
                               given.get("description"), inhand.agent_of(
                                   call.get("tool_response")), at, hook, **by)
    if event == "SubagentStop" and call.get("agent_id"):
        return inhand.stopped(directory, session, call["agent_id"], at, hook, **by)
    return False


def main() -> int:
    try:
        raw = sys.stdin.buffer.read()
    except (OSError, ValueError):
        raw = b""
    out = {}
    try:
        call = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError, MemoryError):
        call = None
    if isinstance(call, dict) and recordable(call):
        try:
            record(call)
        except Exception as exc:  # noqa: BLE001 - a launch lost is said and kept
            out = lost(call, exc)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
