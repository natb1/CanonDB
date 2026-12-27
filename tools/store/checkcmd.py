"""`principal check`: tools/check.py over the store, by a private export that is gone on every exit (CONTRACT section 3).

The export stands in `<home>/switch/check-<pid>/` (0700; the file 0600) and is removed when the check ends, by whatever
end: its own, an error, a refusal, SIGTERM, SIGHUP, SIGINT. After a kill nothing of ours runs, so each start first removes
what a run now dead left there. It is a copy of the store and no record: removing it deletes no data.

The principal's own shell is shown everything. Every other kind is shown the findings of the user's side and of the
tradition's; one of a node of side `ai`, or one that names such a node or holds its words, is a number. The side is the
node's in the store, and what has no side there is not shown either. It runs at `files` too, and says there that the
store is behind; a helper, which was handed views to check, is refused there."""
from __future__ import annotations

import contextlib
import fcntl
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import stat
import sys
import time

from hypo import record

from . import core, paths, roles, transfer
from .roles import Refused

NAME = re.compile(r"check-([0-9]+)")
FILE = "graph.json"
BEHIND = "the store, which is behind the notebook"
OPEN_SIDES = roles.USER                      # the sides whose findings every kind that may check is shown
RUN = 5                                      # so many words of the ai side in a row, and nowhere on the others, are its words
UNHELD_S = 60                                # a directory no process holds, its pid in use again: left alone so long
STOPS = tuple(getattr(signal, s) for s in ("SIGTERM", "SIGHUP") if hasattr(signal, s))
WORDS = re.compile(r"\w+")


class Stopped(BaseException):
    """A signal that ends the process, brought here first so that the export goes. No `except Exception` holds it."""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


# ---------------------------------------------------------------- the export, and its end

def _alive(pid) -> bool:
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        pass
    return True


def _hold(path):
    """A descriptor holding the directory locked for as long as the process lives, or None where another holds it."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _left(path, pid) -> bool:
    """Whether the run that made `path` is dead: its pid is no process's, or is another's by now and nobody holds it."""
    if pid == os.getpid() or not _alive(pid):
        return True
    fd = _hold(path)
    if fd is None:
        return False
    try:
        return time.time() - os.fstat(fd).st_mtime > UNHELD_S
    finally:
        os.close(fd)


def sweep(top) -> int:
    """Removes the exports of runs that are dead, and nothing else in `top`. How many."""
    n = 0
    for name in sorted(os.listdir(top)):
        m = NAME.fullmatch(name)
        path = os.path.join(top, name)
        try:
            if not m or not stat.S_ISDIR(os.lstat(path).st_mode) or not _left(path, int(m[1])):
                continue
            shutil.rmtree(path)
            n += 1
        except FileNotFoundError:           # another run's sweep came first
            continue
    return n


@contextlib.contextmanager
def _export(home, write=None):
    """The path of a private export of the store, removed on every way out, with whatever else was put beside it.
    `write(path)` fills the file in place of the whole export."""
    before, state = {}, {"closing": False, "late": None}

    def stop(signum, _frame):
        if state["closing"]:                # the removal is under way: it is finished first
            state["late"] = signum
            return
        raise Stopped(signum)

    d = fd = None
    try:
        try:
            for s in STOPS:
                if signal.getsignal(s) != signal.SIG_IGN:
                    before[s] = signal.signal(s, stop)
        except ValueError:                  # not the main thread: no signal is handled here
            pass
        top = os.path.join(paths.home(home), "switch")
        os.makedirs(top, mode=0o700, exist_ok=True)
        sweep(top)
        d = os.path.join(top, "check-%d" % os.getpid())
        os.mkdir(d, 0o700)
        fd = _hold(d)
        path = os.path.join(d, FILE)
        if write is None:
            transfer.export_graph(path, home=home)
        else:
            write(path)
            os.chmod(path, 0o600)
        if core._fault("check-export"):
            os.kill(os.getpid(), signal.SIGKILL)
        yield path
    finally:
        state["closing"] = True
        try:
            if d is not None and os.path.lexists(d):
                shutil.rmtree(d)
        finally:
            if fd is not None:
                os.close(fd)
            for s, was in before.items():
                signal.signal(s, was if was is not None else signal.SIG_DFL)
            if state["late"] is not None:
                raise Stopped(state["late"])


# ---------------------------------------------------------------- what is shown to whom

def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


def _runs(v) -> set:
    out = set()
    for s in _strings(v):
        w = WORDS.findall(s.lower())
        out.update(tuple(w[i:i + RUN]) for i in range(len(w) - RUN + 1))
    return out


def _sides(home) -> dict:
    conn = core.open_store(home, "ro")
    try:
        return dict(conn.execute("SELECT id, side FROM node WHERE owner=?", (transfer.OWNER,)))
    finally:
        conn.close()


class Shown:
    """What a kind that is not the principal is shown of a check over the graph `G`, by the sides in the store."""

    def __init__(self, G, sides):
        self.open = {i for i, s in sides.items() if s in OPEN_SIDES}
        self.order = [q["id"] for q in G["questions"]]
        ai = [q for q in G["questions"] if q["id"] not in self.open]
        user = [q for q in G["questions"] if q["id"] in self.open]
        unread = G.get("unread")                                # tabs that are no node: of no side known
        unread = [u for u in unread if isinstance(u, dict)] if isinstance(unread, list) else []

        def of(rows, key):
            return {r[key] for r in rows if isinstance(r.get(key), str) and r[key]}
        names = {q["id"] for q in ai} | {i for i in sides if i not in self.open} | of(unread, "name")
        names = (names | (of(ai + unread, "project") - of(user, "project"))) - self.open
        self.tabs = of(ai + unread, "tab") - of(user, "tab")
        self.names = re.compile(r"(?<![\w-])(?:%s)(?![\w-])" % "|".join(
            re.escape(n) for n in sorted(names, key=len, reverse=True))) if names else None
        self.words = _runs([ai, unread]) - _runs(user)

    def name(self, name) -> bool:
        return name in self.open

    def finding(self, f) -> bool:
        q, said = f.get("question"), list(_strings(f))
        if q is None:
            # a problem of the file's shape names its question by its place in the file alone
            at = [int(n) for s in said for n in re.findall(r"questions\[(\d+)\]", s)]
            if any(n >= len(self.order) or self.order[n] not in self.open for n in at):
                return False
        elif not isinstance(q, str) or q not in self.open:
            return False
        return not (any(self.names and self.names.search(s) for s in said)
                    or any(t in s for t in self.tabs for s in said)
                    or _runs(f) & self.words)


# ---------------------------------------------------------------- the command

def _tool():
    """tools/check.py, by its path."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "check.py")
    spec = importlib.util.spec_from_file_location("principal_tool_check", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(tool, words, view) -> dict:
    """check.py's own run, its words held until the export is gone."""
    said, errs = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(errs):
        try:
            code = tool.run_on(words, view)
        except SystemExit as e:             # argparse's: --help, or words it does not take
            code = e.code or 0
            if code:
                last = "".join(errs.getvalue().strip().splitlines()[-1:])
                raise Refused("usage: check takes check.py's options and no graph file: %s"
                              % last.partition("error: ")[2]) from None
    return {"ok": code == 0, "exit": code, "errors": view.errors, "warnings": view.warnings,
            "text": said.getvalue() + errs.getvalue()}


def _of(actor, home) -> dict:
    """`{"of": …}` where the store is behind, else {}. A helper is refused there, and where the record cannot be told."""
    helper = bool(actor.agent_id) or actor.kind == "checker"
    try:
        behind = not record.at_store(home)
    except record.RecordFault:
        if helper:
            raise
        return {}
    if behind and helper:
        raise Refused("record-files: the store is behind; check the views you were handed")
    return {"of": BEHIND} if behind else {}


def check(actor, args=(), home=None) -> dict:
    """`principal check [ARGS…]`: check.py's exit, counts and text over the store. `ok` is exit 0, and
    the command's own exit is `exit` (cli.py): 1 where check.py found errors. `errors` and `warnings` are of every
    finding, whoever asks, and None where nothing was checked."""
    roles.require_command(actor, "check")
    of = _of(actor, home)
    tool, args = _tool(), list(args)
    if "--list" in args:
        return _run(tool, args, tool.View())
    try:
        with _export(home) as path:
            if actor.terminal and actor.kind == "principal":
                return {**_run(tool, [path] + args, tool.View()), **of}
            with open(path, encoding="utf-8") as fh:
                shown = Shown(json.load(fh), _sides(home))
            view = tool.View(shown.finding, shown.name)
            return {**_run(tool, [path] + args, view), "side_ai": view.hidden, **of}
    except Stopped as e:
        sys.exit(128 + e.signum)
