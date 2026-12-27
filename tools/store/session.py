"""Whether a command stands in a Claude session or in the principal's own shell: by its environment, its ancestors'
environments where they can be read, and its ancestors' names. A stop for a slip, no wall: a process cut loose from
the session's tree (`systemd-run`, ssh to this host, a new pid namespace) has no such ancestor.

`why(env)` says what made it a session, with the pid and the process, or None. `guarded(home)` says whether the test
is held on this home: on every home that shares a file with the default one of an account that owns any of it or of the
caller, and on any home where PRINCIPAL_SESSION_TEST is set (which can only make it stricter). Nothing else lifts it: no
mark file, no HOME, no directory of another account."""
from __future__ import annotations

import os
import pwd
import re
import subprocess
import sys

VARS = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID")     # by exact name: an editor's extension sets others of the prefix
FORCE = "PRINCIPAL_SESSION_TEST"
STEPS = 64
PS_WAIT_S = 5
ELSEWHERE = "this home is not the default one: a session with a terminal is not told apart on it"


class Unreadable(Exception):
    """The process tree cannot be read: never taken for a terminal."""


class Proc:
    """One process as far as it can be read; `environ` the names of its variables, None where it cannot be read."""
    __slots__ = ("pid", "ppid", "name", "argv", "exe", "environ")

    def __init__(self, pid, ppid, name, argv=(), exe=None, environ=None):
        self.pid, self.ppid, self.name, self.argv = pid, ppid, name, list(argv)
        self.exe, self.environ = exe, environ


class ProcFS:
    """/proc. `me()` is the caller's own pid and parent, `get(pid)` a process, None where it is gone."""

    def __init__(self, root="/proc"):
        self.root = root

    def _bytes(self, pid, leaf):
        with open(os.path.join(self.root, str(pid), leaf), "rb") as fh:
            return fh.read()

    def _stat(self, pid):
        raw = self._bytes(pid, "stat").decode("utf-8", "replace")
        a, b = raw.index("("), raw.rindex(")")          # the name may hold either
        return int(raw[:a]), raw[a + 1:b], int(raw[b + 1:].split()[1])

    def me(self):
        """From /proc/self/stat, not getppid(): in a new pid namespace with the old /proc that answers 0."""
        try:
            pid, _, ppid = self._stat("self")
        except (OSError, ValueError, IndexError) as e:
            raise Unreadable(type(e).__name__)
        return pid, ppid

    def get(self, pid):
        try:
            _, name, ppid = self._stat(pid)
        except (FileNotFoundError, ProcessLookupError):
            return None
        except (OSError, ValueError, IndexError) as e:
            raise Unreadable(type(e).__name__)
        p = Proc(pid, ppid, name)
        try:
            p.argv = [w.decode("utf-8", "replace") for w in self._bytes(pid, "cmdline").split(b"\0")]
        except OSError:
            pass
        try:
            p.environ = {w.split(b"=", 1)[0].decode("utf-8", "replace")
                         for w in self._bytes(pid, "environ").split(b"\0")}
        except OSError:
            pass                                         # unknown, whoever owns it: never "a session"
        try:
            p.exe = os.readlink(os.path.join(self.root, str(pid), "exe"))
        except OSError:
            pass
        return p


PS_LINE = re.compile(r"\s*(\d+)\s+(\d+)\s+(\S.*)")


def _column(rows):
    """Where the words begin in a listing of `ps`, which pads the program's column to one width: the first place, past
    the program's start, where every line begins a word. None where the lines share no such place."""
    common = None
    for m in rows:
        here = {b.end() for b in re.finditer(r" (?=[^ ])", m.string) if b.end() > m.start(3)}
        common = here if common is None else common & here
    return min(common) if common else None


class PS:
    """Where there is no /proc (macOS): one `ps` of every process. No environment of another process is had there."""

    def __init__(self, run=subprocess.run):
        self.run, self.table = run, {}

    def me(self):
        ps = "/bin/ps" if os.path.exists("/bin/ps") else "ps"
        try:
            r = self.run([ps, "-axo", "pid=,ppid=,comm=,args="], capture_output=True, timeout=PS_WAIT_S)
        except (OSError, subprocess.SubprocessError) as e:
            raise Unreadable("ps: " + type(e).__name__)
        if r.returncode != 0:
            raise Unreadable("ps: exit %d" % r.returncode)
        rows = [m for m in map(PS_LINE.match, r.stdout.decode("utf-8", "replace").splitlines()) if m]
        at = _column(rows)
        for m in rows:
            exe, args = (m.string[m.start(3):at].rstrip(), m.string[at:]) if at else (m[3].split(None, 1) + [""])[:2]
            whole = args == exe or args.startswith(exe + " ")        # a path with a blank is one word of the line too
            argv = [exe] + args[len(exe):].split() if whole else args.split()
            self.table[int(m[1])] = Proc(int(m[1]), int(m[2]), _last(exe), argv, exe)
        pid = os.getpid()
        if pid not in self.table:
            raise Unreadable("ps: this process is not in its list")
        return pid, self.table[pid].ppid

    def get(self, pid):
        if pid not in self.table:                        # one listing: nothing goes away in the middle of it
            raise Unreadable("ps: pid %d is not in its list" % pid)
        return self.table[pid]


def reader():
    return ProcFS() if sys.platform.startswith("linux") else PS()


def _last(word):
    return word.rstrip("/").rsplit("/", 1)[-1]


def _named(p) -> bool:
    """Whether the process is Claude Code itself. The names by exact case: the desktop app is `Claude`."""
    for name in [p.name] + [_last(w) for w in p.argv[:1]]:
        if name == "claude" or name.startswith(".claude-unwrapp"):       # the kernel cuts a name to 15 letters
            return True
    if p.exe and ("/claude/versions/" in p.exe or any(w.startswith("claude-code-") or "-claude-code-" in w for w in p.exe.split("/"))):
        return True
    return any(w.endswith("claude-code/cli.js") or "@anthropic-ai/claude-code" in w for w in p.argv)


def _var(names):
    return next((v for v in VARS if v in names), None)


def why(env, read=None) -> str | None:
    """What makes this a session, or None. Of several ancestors that do, the nearest that is Claude Code itself, else
    the farthest that holds the variable: the window or the server to leave."""
    own = _var(env)
    try:
        read = reader() if read is None else read
        pid, at = read.me()
        held = None
        for _ in range(STEPS):
            if at in (0, 1):
                break
            p = read.get(at)
            if p is None:                                # gone while it was looked for: the chain ends there
                break
            if _named(p):
                return "pid %d `%s` is Claude Code" % (p.pid, p.name)
            v = _var(p.environ or ())
            if v:
                held = "%s in the environment of pid %d `%s`" % (v, p.pid, p.name)
            at = p.ppid
        else:
            raise Unreadable("more than %d ancestors" % STEPS)
        return held or (own and "%s in the environment of this command, pid %d" % (own, pid))
    except Unreadable as e:
        return "%s in the environment of this command" % own if own else "the process tree cannot be read: %s" % e


def _same(a, b) -> bool:
    if os.path.realpath(a) == os.path.realpath(b):
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


LEAVES = ("", "store", "store/principal.db")


def default_homes(home) -> list:
    """`~ACCOUNT/.claude/principal` of the caller and of each account that owns the home in use, its store or its
    database, links followed: a home in another account's directory may hold a link to the real store. None in the list
    for an account that cannot be told."""
    uids = {os.getuid()}
    for leaf in LEAVES:
        try:
            uids.add(os.stat(os.path.join(home, leaf)).st_uid)
        except OSError:
            pass                                         # not there yet, or not to be read: the others decide
    out = []
    for uid in sorted(uids):
        try:
            out.append(os.path.join(pwd.getpwuid(uid).pw_dir, ".claude", "principal"))
        except KeyError:
            out.append(None)
    return out


def guarded(home, env) -> bool:
    if env.get(FORCE):
        return True
    return any(default is None or any(_same(os.path.join(home, leaf), os.path.join(default, leaf)) for leaf in LEAVES)
               for default in default_homes(home))


def words(reason) -> str:
    """The refusal's words: what made it a session, and whose act it is. They name no way round for a session."""
    return ("no call record, and this shell descends from a Claude session (%s): a session runs `principal ...` plainly, "
            "as the command itself; what is refused to it so is the owner's own act, from a terminal no session started"
            % reason)
