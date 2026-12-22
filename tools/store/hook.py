"""The store's hooks: `principal hook EVENT` (DESIGN §5 lines 140-152, binding rules 1, 2, 5, 8; CONTRACT "Hook protocol").

main(event, stdin_text, env) -> (exit, stdout_json). Always exit 0: a hook that fails says so in its output.

- pre (PreToolUse; Bash, Read, Edit, Write): a Bash call naming `principal` is recorded in the call record
  (H/calls.bin) and given its call id by `updatedInput` (a write: `PRINCIPAL_CALL=<id> ` prefixed; a read:
  `export PRINCIPAL_CALL=<id>; `), with no permission decision. Refused (deny): a call holding more than one store
  write, or a store write that is not the first command (rule 1); any call naming a path under H/store/ or the call
  record H/calls.bin, by every agent session, the speaker too (rule 5: an agent turn by the path test and the bare
  names `principal/store`, `principal.db`, `calls.bin`; the main session by the path test only, so a session working
  on the store's code keeps its source); any Bash call running the `hook` subcommand (the harness runs hooks, no tool
  call does: a hook prints a session's stored view to whoever runs it); any Bash call naming `PRINCIPAL_CALL` (the
  call id is the hook's to give: a command naming its own would take another call's kind).
- post, failure, prompt, stop, start: this session's journal lines are read against its call records: a dead open line
  with no txn died before its commit; a failed line failed; a recorded write with no line never started; a dead open or
  unconfirmed line whose id has a txn landed (struck here, no fault); a stale or refused line is owed. Faults go out at
  once (`STORE FAULT: ...`), owed lines at Stop as a block once a turn (`STORE OWED: ...`), a dead session's lines at
  the next start. The store is read with a 200 ms busy wait; when it cannot be opened the journal alone answers and
  "store unreadable" is added. An unreadable journal is itself a fault (rule 8).

A fault is told once: its journal line (or call record) is marked `told`. Owed lines are named at every Stop that may
block until retried or withdrawn. Another session's lines are named at a start but never marked told there: the
writer's own hooks still tell it, and a dead session's line is named at each start until retried or withdrawn.
No store here (state.json names no store_id and there is no call record file; the plugin's registry may share
state.json): every event is silent."""
from __future__ import annotations

import importlib.util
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

HOOK_BUSY_MS = 200
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KINDS_PY = os.path.join(ROOT, "hooks", "kinds.py")
STORE_WRITES = frozenset({"write", "withdraw", "undo", "role", "restore", "import", "import-turns",
                          "first-import"})
# rule 1 (first command, alone) binds these; `init` is among them but writes no journal line of its call (it makes,
# finishes or refuses the store), so it is no write the post hook judges (item 42). `init-check` reads.
ALONE = STORE_WRITES | {"init"}
# `principal` as a word or a path's last part, then its subcommand (proto/mend/principal.py's WRITES, widened)
INVOKE = re.compile(r"(?:^|(?<=[\s;&|(`$/'\"]))principal(?:\.py)?(?=[\s'\"]|$)['\"]?(?:\s+['\"]?([A-Za-z][\w-]*))?")
ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=(?:'[^']*'|\"[^\"]*\"|[^\s;&|]*)\s+")
# the hook run by its file or through cli.py, not by the name `principal`
RUN_HOOK = re.compile(r"\bhook\.py['\"]?\s+['\"]?(?:pre|post|failure|prompt|stop|start)\b|\bcli\.py['\"]?\s+['\"]?hook\b")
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


# ---------------------------------------------------------------- pre

def invocations(command: str) -> list:
    """[(start, subcommand)] of each `principal` named in the command."""
    return [(m.start(), (m.group(1) or "")) for m in INVOKE.finditer(command or "")]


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


def write_shape(command: str):
    """None when the call may run; else why it is refused (rule 1)."""
    inv = invocations(command)
    writes = [(s, sub) for s, sub in inv if sub in ALONE]
    if len(writes) > 1:
        return "more than one store write in one call (%s); one write a call: a batch is many ops in one write" % (
            ", ".join(sub for _, sub in writes))
    if writes:
        s, sub = writes[0]
        i = first_command_start(command)
        if not _program_at(command, i, s):
            return ("`principal %s` is not the first command of the call (a loop, `;`, `&&` or a pipe into it); "
                    "run it alone, first, with its payload from `--from FILE` or a here-document" % sub)
    return None


def _path_words(command: str) -> list:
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
        for piece in re.split(r"[;&|<>()`]", w):
            if piece and piece != w:
                out.append(piece)
    return out


def names_store(tool, tin, env, cwd, bare=True) -> str | None:
    """The path under H/store/ (or H/calls.bin) a call names, or None; with `bare`, a Bash command's bare names of
    the store count too."""
    K = kinds_mod()
    if tool == "Bash":
        command = tin.get("command") or ""
        for w in _path_words(command):
            if K.in_store(w, env, cwd):
                return w
        if not bare:
            return None
        home = K.store_home(env)
        for needle in (os.path.join(home, "store"), os.path.join(home, "calls.bin"), "principal/store",
                       "principal.db", "calls.bin"):
            if needle in command:
                return needle
        return None
    for k in ("file_path", "notebook_path", "path"):
        p = tin.get(k)
        if isinstance(p, str) and K.in_store(p, env, cwd):
            return p
    return None


def call_kind(call, env, home):
    """An agent turn's kind by its agent file (hooks/kinds.py kind_of); the main session's by its role act in the
    current epoch (session_role), read with the hook's busy wait; '' when there is none."""
    agent_type = call.get("agent_type")
    if call.get("agent_id") or agent_type:
        K = kinds_mod()
        try:
            plugin = K.plugin_name()
        except Exception:  # noqa: BLE001 - fail closed: any `<x>:<kind>` is the kind
            plugin = ""
        names = tuple(k for k in roles.KINDS if k not in ("principal", "import"))
        try:
            return K.kind_of(agent_type, names, plugin, call.get("cwd"), env) or ""
        except Exception:  # noqa: BLE001
            return ""
    c, _ = _open_ro(home)
    if c is None:
        return ""
    try:
        from . import core
        n = core.current_epoch(c, call.get("session_id"))
        r = c.execute("SELECT kind FROM session_role WHERE session=? AND epoch=?",
                      (call.get("session_id"), n)).fetchone()
        return r[0] if r else ""
    except sqlite3.Error:
        return ""
    finally:
        c.close()


def pre(call, env):
    tool = call.get("tool_name") or ""
    tin = call.get("tool_input") or {}
    cwd = call.get("cwd")
    if not isinstance(tin, dict):
        return None
    hit = names_store(tool, tin, env, cwd, bare=bool(call.get("agent_id")))
    if hit:
        return _deny("the store's directory and call record are no session's to read or write, the speaker's "
                     "neither (%s); ask through `principal`" % hit)
    if tool != "Bash":
        return None
    command = tin.get("command")
    if not isinstance(command, str):
        return None
    if "PRINCIPAL_CALL" in command:
        return _deny("a command may not name PRINCIPAL_CALL: the call id is given by this hook alone")
    if RUN_HOOK.search(command) or any(sub == "hook" for _, sub in invocations(command)):
        return _deny("`principal hook` is the harness's to run, never a tool call's")
    if not invocations(command):
        return None
    why = write_shape(command)
    if why:
        return _deny(why)
    home = _home(env)
    if not _store_here(home):
        return None
    writes = any(sub in STORE_WRITES for _, sub in invocations(command))
    rec = {"tool_use_id": call.get("tool_use_id"), "session": call.get("session_id"),
           "agent_id": call.get("agent_id"), "agent_type": call.get("agent_type"),
           "kind": call_kind(call, env, home) or None, "at": journal.now(), "writes": writes, "command": command}
    try:
        cid = journal.record_call(rec, home=home)
    except OSError as e:
        return _out("pre", "STORE FAULT: the call was not recorded (%s); a store write in it may go unseen" % e)
    prefix = ("PRINCIPAL_CALL=%s " % cid) if writes else ("export PRINCIPAL_CALL=%s; " % cid)
    return _out("pre", updatedInput={**tin, "command": prefix + command})


# ---------------------------------------------------------------- the check

def _what(r):
    pay = r.get("payload")
    bits = ["attempt %s" % r.get("id")]
    if r.get("kind"):
        bits.append("by %s" % r["kind"])
    if r.get("call"):
        bits.append("call %s" % r["call"])
    s = " (".join([bits[0], ", ".join(bits[1:])]) + ")" if len(bits) > 1 else bits[0]
    if pay:
        s += ", payload %s" % pay
    return s


def _fault_line(r, state):
    cause = r.get("cause")
    tail = {"died before its commit": "nothing written; `principal write --retry %s` or `principal withdraw %s REASON`",
            "failed": "nothing written; `principal write --retry %s` once the cause is mended, or `principal withdraw %s REASON`",
            "landed, not confirmed": "`principal write --retry %s` settles it, or `principal withdraw %s REASON`",
            "unreadable": "the line cannot be read; `principal failed --all` and the journal file"}.get(
        state, "`principal write --retry %s` or `principal withdraw %s REASON`")
    tail = tail.replace("%s", str(r.get("id"))) if "%s" in tail else tail
    return "STORE FAULT: %s %s%s; %s" % (_what(r), state, (": " + cause) if cause else "", tail)


def _owed_line(r):
    cause = r.get("cause")
    return "STORE OWED: %s %s%s; read again, then `principal write --retry %s`, or `principal withdraw %s REASON`" % (
        _what(r), r.get("state"), (": " + cause) if cause else "", r.get("id"), r.get("id"))


def _never_line(c):
    return "STORE FAULT: call %s (`%s`) never started: nothing written, no journal line of its call id" % (
        c.get("call"), (c.get("command") or "")[:100])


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
            if st in journal.REUSABLE:
                continue
            if st == "unreadable":
                self.faults.append(_fault_line(r, "unreadable"))
                continue
            if st in ("open", "unconfirmed") and journal.alive(r):
                continue                                   # still being written
            who = (" (session %s)" % r.get("session")) if other else ""
            if st in ("stale", "refused"):
                self.owed.append(_owed_line(r) + who)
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
                self.faults.append(_fault_line(r, state) + who)
                self.mark_lines.append(i)
                continue
            if st == "failed" and not r.get("told"):
                self.faults.append(_fault_line(r, "failed") + who)
                self.mark_lines.append(i)

    def started(self, c):
        """Whether recorded call `c` left a journal line: by its call id (rule 2), then, for lines with no call
        id, by the session and the call's time."""
        if self.lines is None:
            return True                                    # already a fault: the journal is unreadable
        mine = [r for r in self.lines if r and r.get("session") == c.get("session")]
        if any(r.get("call") == c.get("call") for r in mine):
            return True
        at = c.get("at") or ""
        return any(not r.get("call") and str(r.get("at") or "") >= at for r in mine)

    def judge_call(self, idx, c):
        if not c or not c.get("writes") or c.get("told"):
            return
        if not self.started(c):
            self.faults.append(_never_line(c))
        self.mark_calls.append(idx)                        # judged either way: told once

    def judge_calls(self, sessions, older_than=None):
        for i, c in enumerate(self.calls or []):
            if not c or not sessions(c.get("session")):
                continue
            if older_than is not None and str(c.get("at") or "") > older_than:
                continue
            self.judge_call(i, c)

    def told(self):
        """Mark what was delivered, so a fault is told once."""
        for i in self.mark_lines:
            try:
                self.J.set(i, told=journal.now())
            except OSError:
                pass
        for i in self.mark_calls:
            try:
                self.C.set(i, told=journal.now())
            except OSError:
                pass
        self.mark_lines, self.mark_calls = [], []

    def fault_text(self):
        out = list(self.faults)
        if out and self.unreadable:
            out.append("STORE FAULT: store unreadable (%s); the journal alone was read" % self.unreadable)
        return "\n".join(out)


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


def _ago(seconds):
    import time
    t = time.time() - seconds
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % (int(t * 1000) % 1000)


def check(event, call, env):
    home = _home(env)
    if not _store_here(home):
        return None
    session = call.get("session_id")
    me = lambda s: s == session                           # noqa: E731
    chk = Check(home)
    chk.read()
    try:
        chk.judge_lines(me)
        rec_i, rec = None, None
        if event in ("post", "failure"):
            rec_i, rec = _find_call(chk, call)
            if rec is not None:
                chk.judge_call(rec_i, rec)
        elif event in ("prompt", "stop"):
            chk.judge_calls(me)
        extra = []
        if event == "start":
            chk.judge_calls(me)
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
        if event == "post" and rec is not None and rec.get("command") and _is_role_ok(rec, call):
            extra.append(_role_view(call, rec, env))
        if event == "start":
            extra.insert(0, _start_view(call, env))
        if event == "prompt":
            extra.append(_prompt_view(call, env))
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
    words = "\n".join(t for t in [faults] + [x for x in extra if x] if t)
    chk.told()
    return _out(event, words) if words else None


# ---------------------------------------------------------------- B3b's view, when present

def _hook_view():
    try:
        if importlib.util.find_spec(__package__ + ".hook_view") is None:
            return None
    except (ImportError, ValueError):
        return None
    return importlib.import_module(__package__ + ".hook_view")


def _is_role_ok(rec, call):
    subs = [s for _, s in invocations(rec.get("command") or "")]
    return "role" in subs and not rec.get("agent_id")


def _role_view(call, rec, env):
    hv = _hook_view()
    if hv is None:
        return None
    try:
        return hv.on_role(call, rec, env)
    except Exception as e:  # noqa: BLE001 - fail visible
        return "STORE FAULT: the role's view was not delivered (%s: %s)" % (type(e).__name__, e)


def _start_view(call, env):
    hv = _hook_view()
    if hv is None:
        return None
    try:
        return hv.on_start(call, env)
    except Exception as e:  # noqa: BLE001
        return "STORE FAULT: the start view was not delivered (%s: %s)" % (type(e).__name__, e)


def _prompt_view(call, env):
    hv = _hook_view()
    if hv is None or not hasattr(hv, "on_prompt"):
        return None
    try:
        return hv.on_prompt(call, env)
    except Exception as e:  # noqa: BLE001
        return "STORE FAULT: the prompt's view was not delivered (%s: %s)" % (type(e).__name__, e)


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
    except ValueError as e:
        return 0, json.dumps({"systemMessage": "STORE FAULT: hook %s got unreadable input (%s)" % (event, e)})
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
