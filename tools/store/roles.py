"""Kinds, actors and the read and write gates (PRIMING §1 table; DESIGN §9 lines 233-237).

Sides of the graph: `user`, `ai`, `tradition` (tradition is read with the user's graph, PRIMING §1). `both` names
the joint view (`view both`). A write set also holds row tokens for rows that are not a node's: `line_round`,
`proposal`, `application`, `report` (an `owed` row of kind report), `owed` (any other kind), `seal`, `turn`,
`prediction`, `attenuation`, `job`, and the `row` op's tables. Actor, kind and session come from the call record,
never from the environment."""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass

from . import journal, paths, session as sessions


class StoreFail(Exception):
    """No store, other host, newer schema, space, lock wait, unconfirmed (exit 2)."""
    code = 2
    word = "STORE-FAIL"


class Stale(StoreFail):
    """The guard's seq differs from the one the writer read (exit 3)."""
    code = 3
    word = "STALE"


class Refused(StoreFail):
    """CHECK or foreign key, a rule, the kind, a retry with another payload, an attempt changing no row (exit 4)."""
    code = 4
    word = "REFUSED"


class CleanFail(StoreFail):
    """A clean process refused: a spec, the account, a run not clean, an answer giving something away (exit 5)."""
    code = 5
    word = "CLEAN-FAIL"


class Usage(StoreFail):
    """A form the command line does not take (exit 64); a module that reads its own words raises it."""
    code = 64
    word = "USAGE"


@dataclass
class Actor:
    kind: str | None
    session: str
    call: str | None = None
    agent_id: str | None = None
    terminal: bool = False
    why: str | None = None      # with no kind and no call record found: what kept it from being the terminal


SIDES = frozenset({"user", "ai", "tradition"})
USER = frozenset({"user", "tradition"})
AI = frozenset({"ai"})
ALL_READ = frozenset({"user", "ai", "tradition", "both"})
ROW_TABLES = frozenset({"page_doc", "doc", "line", "line_round", "intent", "case", "case_node", "alias", "proposal"})
ALL_WRITE = SIDES | ROW_TABLES | frozenset({"application", "report", "owed", "seal", "turn", "prediction",
                                            "attenuation", "job"})


def _k(read, write):
    return {"read": frozenset(read), "write": frozenset(write)}


_SPOKEN = frozenset({"user", "line", "line_round", "case", "case_node", "owed"})     # what a dictation leaves behind

# PRIMING §1, the "graph" and "writes" columns. "through the recorder" is read as the kind's own write set,
# but for a sitting's side `user`.
KINDS: dict[str, dict] = {
    # no `user`: a recorder writes it for a sitting; a retry and an undo go with the recorder's right (core.attempt, undo)
    "sitting": _k(USER, {"line_round", "line", "page_doc", "case", "case_node", "intent", "doc", "owed",
                         "report", "job"}),
    "anticipate": _k(USER, _SPOKEN),
    "dictate": _k(USER, _SPOKEN),
    "consult": _k(USER, ()),
    "bootstrap": _k(ALL_READ, {"application"}),
    "interview": _k((), ()),
    "answerer": _k(AI, {"turn"}),
    "prior": _k((), {"seal", "turn"}),
    "questioner": _k(ALL_READ, {"turn", "report"}),
    "ai-work": _k(AI, {"ai"}),
    # no `ai`: they read the user's side, and a word of theirs on the AI's would reach its blind answerer
    "comparer": _k(ALL_READ, {"line_round", "proposal", "report"}),
    "reviewer": _k(ALL_READ, {"line_round", "proposal", "report"}),
    "clean-reader": _k(USER, {"seal"}),
    "grader": _k((), {"prediction"}),
    "recorder": _k(USER, {"user", "line_round", "case", "case_node"}),
    # `ai` for its undo alone: its ops are a list (core.py `_held_to_its_ops`)
    "ai-recorder": _k(AI, {"ai", "attenuation", "report"}),
    "structure-reader": _k(ALL_READ, {"proposal"}),
    "fetcher": _k(USER, ()),
    # build7: the import fetch reads the notebook for `first-import` alone; of the store it reads and writes nothing
    "import-fetcher": _k((), ()),
    "coordinator": _k((), {"job"}),
    "checker": _k((), {"job"}),
    # added by the contract: the user's own terminal (reads all, moves nothing, writes all) and the importer (B2)
    "principal": _k(ALL_READ, ALL_WRITE),
    "import": _k(ALL_READ, ALL_WRITE),
    # the switch: what the files hold, carried into the store; made by carry.py alone (`resolve_actor` never gives it)
    "carry": _k((), {"job", "doc"}),
    # wave 2: the triager is a clean process; it reads nothing of the store and writes nothing (the store writes
    # its triage turn and verdict)
    "triager": _k((), ()),
}

# Which kinds may run each store command (WAVE.md R5). Kept beside KINDS, not in it: a command is not a side.
# The helper kinds (questioner, answerer, triager) are clean processes the commands start; none runs a command.
_PUT = frozenset({"sitting", "comparer", "reviewer", "principal"})
_INTEND = frozenset({"sitting", "anticipate", "dictate", "bootstrap", "ai-work", "principal"})
_SPEAKER = frozenset({"sitting", "principal"})
_CASES = frozenset({"sitting", "anticipate", "dictate", "consult", "bootstrap", "comparer", "reviewer", "principal"})
_HELD = frozenset({"sitting", "coordinator", "checker", "principal"})
COMMANDS: dict[str, frozenset] = {
    "draft-question": frozenset({"sitting", "comparer", "reviewer", "bootstrap", "principal"}),
    "dictated": frozenset({"sitting", "dictate"}),
    "answer": _PUT,
    "draw": _PUT,
    "seal-turn": _PUT | {"import"},
    "verdict-word": frozenset({"sitting"}),
    "verdict-leak": frozenset({"sitting", "comparer", "reviewer"}),
    # wave 3 (CONTRACT "roles.py"); the importer runs none of project, inbox, measure
    "project": frozenset({"sitting", "principal"}),
    "inbox": frozenset({"sitting", "principal"}),
    "measure": frozenset({"sitting", "comparer", "reviewer", "principal"}),
    "intend": _INTEND,
    "done": _INTEND,
    "seal-turn-reader": frozenset({"sitting", "comparer", "reviewer", "principal"}),
    # the switch; which of its forms are the terminal's alone is cli.py's
    "switch": _SPEAKER,
    "backup": _SPEAKER,
    "grade": _SPEAKER,
    "open-seal": _SPEAKER,
    "opened-seal": _SPEAKER,
    "check": frozenset({"sitting", "checker", "principal"}),
    "board": _HELD,
    "inhand": _HELD,
    "progress": _SPEAKER,
    "smoke": _SPEAKER,
    "reach": frozenset({"sitting", "recorder", "principal"}),
    "ops": frozenset({"sitting", "dictate", "anticipate", "bootstrap", "principal"}),
    # the reads and writes the record's text needs; rows.py and reading.py narrow the first two by table and by tool
    "rows": _CASES | {"interview", "ai-work"},
    "reading": _CASES,
    "drawn": frozenset({"comparer", "reviewer", "principal"}),
    "seal-own": _SPEAKER,
    "admit": frozenset({"interview"}),
    "done-left": _SPEAKER,                      # `done ID --left`
    "revs-late": _SPEAKER | {"reviewer"},       # `switch revs late`, and no other form of `switch`
}

# What the hooks hold a command line to. Every command of the parser is in one of the three sets, or is one of the two
# that `write_act` tells by their further words (test_store_dispatch).
STATE_TOOLS = frozenset({"board", "inhand", "progress", "reach", "smoke"})
JOURNALED = frozenset({"write", "withdraw", "undo", "role", "restore", "import", "import-turns", "draft-question",
                       "answer", "draw", "seal-turn", "verdict", "project", "inbox", "intend", "done", "grade",
                       "open-seal", "seal-own", "admit"})
ALONE = STATE_TOOLS | {"init", "backup", "page-word"}
PLAIN = frozenset({"init-check", "health", "failed", "show", "find", "near", "names", "lines", "owed", "view", "export",
                   "compare", "measure", "check", "ops", "hook", "opened-seal", "rows", "reading", "drawn"})


# every command's word that may stand in the call record
COMMAND_WORDS = JOURNALED | ALONE | PLAIN | {"first-import", "switch"}


def write_act(words) -> str | None:
    """By the words after `principal`: "journaled", the first command of its line, alone, which must leave a journal
    line; "alone", first and alone too, never judged "never started"; None, neither."""
    words = list(words)
    if not words:
        return None
    cmd, rest = words[0], words[1:]
    if cmd == "first-import":
        return "journaled" if any(w.split("=", 1)[0] == "--jobs" for w in rest) else "alone"
    if cmd == "switch":
        return None if rest[:1] == ["check"] else "alone"
    if cmd in JOURNALED:
        return "journaled"
    return "alone" if cmd in ALONE else None


def may_read(actor: Actor, side: str) -> bool:
    k = KINDS.get(actor.kind) if actor and actor.kind else None
    return bool(k) and side in k["read"]


def may_write(actor: Actor, side: str) -> bool:
    k = KINDS.get(actor.kind) if actor and actor.kind else None
    return bool(k) and side in k["write"]


def _who(actor):
    return f"kind {actor.kind!r}" if actor and actor.kind else "an actor with no kind"


def _because(actor):
    """The end of a refusal: why the actor is not the terminal, where that is what it lacks."""
    return f"; {actor.why}" if actor and not actor.kind and actor.why else ""


def require_command(actor: Actor, name: str):
    """Refused naming the kind (an actor with no kind too) unless the kind may run command `name`."""
    allowed = COMMANDS.get(name)
    if allowed is None:
        raise Refused(f"no command {name!r}")
    if not (actor and actor.kind and actor.kind in allowed):
        raise Refused(f"{_who(actor)} may not run {name} (only {', '.join(sorted(allowed))}){_because(actor)}")


def require_read(actor: Actor, sides):
    if isinstance(sides, str):
        sides = (sides,)
    for s in sides:
        if not may_read(actor, s):
            raise Refused(f"{_who(actor)} may not read {s}{_because(actor)}")


def _instead(actor, sides):
    """Who writes it now, where a sitting asks for the user's side."""
    return "; a recorder writes it: give the ops to a record job" if (
        actor and actor.kind == "sitting" and "user" in sides) else ""


def require_write(actor: Actor, side: str):
    if not may_write(actor, side):
        raise Refused(f"{_who(actor)} may not write {side}{_instead(actor, (side,))}{_because(actor)}")


def require_any_write(actor: Actor, sides):
    if not any(may_write(actor, s) for s in sides):
        raise Refused(f"{_who(actor)} may not write {' or '.join(sides)}{_instead(actor, sides)}{_because(actor)}")


# ---------------------------------------------------------------- a file handed to a command

NO_FILE = "no plain file under the sitting's scratch"


def scratch_file(path, new=False, env=None) -> str:
    """The resolved path of a plain file under a scratch root the gates recognise, no link in its path from there down;
    with `new`, of one that is not there yet, in a directory that is. Else Refused, the path not said."""
    from . import hook
    env = os.environ if env is None else env
    below = hook.kinds_mod().below_scratch
    if not isinstance(path, str) or not path or "\0" in path:
        raise Refused(NO_FILE)
    here = os.path.abspath(path)
    where = os.path.join(os.path.realpath(os.path.dirname(here)), os.path.basename(here))
    if not below(where, env):
        raise Refused(NO_FILE)
    while here != os.path.dirname(here):
        up = os.path.dirname(here)
        if os.path.islink(here) and any(below(p, env) is not None for p in (
                os.path.join(os.path.realpath(up), os.path.basename(here)), os.path.realpath(here))):
            raise Refused(NO_FILE)
        here = up
    if new:
        if os.path.lexists(where) or not os.path.isdir(os.path.dirname(where)):
            raise Refused("no new file in a directory under the sitting's scratch")
        return where
    try:
        st = os.lstat(where)
    except OSError:
        raise Refused(NO_FILE) from None
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise Refused(NO_FILE)
    return where


def scratch_text(path, env=None) -> str:
    """The words of such a file, letter for letter but one last newline. Refused where it holds none."""
    from hypo import regular
    where = scratch_file(path, env=env)
    try:
        text = regular.read_text(where)
    except (OSError, ValueError):
        raise Refused("a file that cannot be read as text") from None
    text = (text or "").removesuffix("\n")
    if not text.strip():
        raise Refused("an empty file")
    return text


NO_TERMINAL = "no call record and no terminal: run `principal ...` plainly, as the command itself"
NO_RECORD = "the call id names no record"


def _tty():
    try:
        return os.isatty(0)
    except OSError:
        return False


def resolve_actor(env=None, stdin_tty=None, home=None, read=None) -> Actor:
    """By PRINCIPAL_CALL's record: its kind, session, agent. A record with no kind, or a call id that names no record:
    kind None (refused everything), a terminal on stdin or not. No call id at all: `principal`, the owner's own shell,
    only with a tty on stdin and no Claude session around it (`session.why`), else kind None. `read`: a reader of the
    process tree other than this machine's own."""
    env = os.environ if env is None else env
    call = env.get("PRINCIPAL_CALL") or None
    try:
        rec = journal.find_call(call, home) if call else None
    except (OSError, ValueError):                   # a home with no record of calls, or none to be read: nobody's
        return Actor(kind=None, session="unknown", call=call, why=NO_RECORD)
    if rec:
        kind = rec.get("kind") or None
        if kind is not None and (kind not in KINDS or kind == "carry"):
            kind = None
        return Actor(kind=kind, session=rec.get("session") or "unknown", call=call,
                     agent_id=rec.get("agent_id"), terminal=False)
    if call:
        return Actor(kind=None, session="unknown", call=call, why=NO_RECORD)
    if not (_tty() if stdin_tty is None else stdin_tty):
        return Actor(kind=None, session="unknown", why=NO_TERMINAL)
    if sessions.guarded(paths.home(home, env), env):
        why = sessions.why(env, read)
        if why:
            return Actor(kind=None, session="unknown", why=sessions.words(why))
    return Actor(kind="principal", session="terminal", terminal=True)


def told_apart(env=None, stdin_tty=None, home=None, read=None) -> str:
    """`principal health`'s `actor`: `terminal`, `session (why)` or `none (why)`. It reads the process tree whatever the
    home and the terminal, says what it found, and gives no right."""
    env = os.environ if env is None else env
    a = resolve_actor(env, stdin_tty, home, read)
    found = ["call %s, %s" % (a.call, "kind " + a.kind if a.kind else "no kind")] if a.call and a.session != "unknown" else []
    why = sessions.why(env, read)
    found += [why] if why else []
    note = "" if sessions.guarded(paths.home(home, env), env) else "; " + sessions.ELSEWHERE
    if found:
        return "session (%s)%s" % ("; ".join(found), note)
    if a.terminal:
        return "terminal" + note
    return "none (%s)" % (NO_RECORD if a.call else "no terminal on stdin")
