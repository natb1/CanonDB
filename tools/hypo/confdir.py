"""confdir: where the plugin's own state config lives, `<config home>/principal`
(state.json, `brief/`, the default `state/<project>`, persist.json), read by
one function, `config_dir`, for every reader: the hooks (`hooks/kinds.py`
loads this file by path), the hypo tools and the store.

Unset or empty, `PRINCIPAL_CONFIG_DIR` changes nothing: the directory is
`<config home>/principal`, the config home being `$CLAUDE_CONFIG_DIR` where
set and `~/.claude` by `HOME` otherwise, each reader's own expression as
before (`real`: the hypo tools resolve the config home, the hooks do not).
What is Claude Code's own (the `projects` transcripts, plugins, login) is
never found here.

Set, the value is honoured only where it is the store's own home and a store
stands there: an absolute path with no `..` or NUL, not a link, a directory
of this account that the group and others cannot reach; resolved, the same
directory as the store's home (`PRINCIPAL_HOME`, else `~/.claude/principal`);
holding a `state.json` that names a `store_id` and a regular file
`store/principal.db`, or, that file away while a swap is begun and not
finished, a regular file `store/kept/PENDING.json`, so that the command that
finishes it runs; with no directory at or above it holding `.git` or
`.principal`; and neither at, in nor above the plugin's root. Where it is
not the default config directory itself, its state.json may name nothing
(served root, `$STATE`, scratch) in, above or at a place of the default
config (`default_places`), and a default state.json that stands and cannot
be read refuses it; `PRINCIPAL_HOME`, where set, must be an absolute path.
Every test is a property of the value and the environment alone. Anything else raises
`ConfigDirRefused` (a ValueError), for every reader, and no reader then
falls back to the default. So a project's settings alone cannot move the
state: they would need a made store at a path they can name, and the store
then is the one the sitting writes. Stdlib only.
"""

from __future__ import annotations

import json
import os
import stat

VAR = "PRINCIPAL_CONFIG_DIR"
#: the plugin's root: three levels above this file (tools/hypo/confdir.py)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
#: at most this many bytes of the store's state.json are read
STATE_MAX = 1 << 20


class ConfigDirRefused(ValueError):
    """`PRINCIPAL_CONFIG_DIR` is set and is not honoured; the words say why.
    Loaded by path in the hooks and imported in hypo, this is two classes:
    catch ValueError across that line."""


def _env(env):
    return os.environ if env is None else env


def config_home(env=None) -> str:
    """`$CLAUDE_CONFIG_DIR` where set, else `~/.claude` by `HOME`, unresolved."""
    env = _env(env)
    base = env.get("CLAUDE_CONFIG_DIR")
    if not isinstance(base, str) or not base:
        home = env.get("HOME")
        if not isinstance(home, str) or not home:
            home = os.path.expanduser("~")
        base = os.path.join(home, ".claude")
    return base


def default_dir(env=None, real: bool = False) -> str:
    """`<config home>/principal`: joined to the config home as written
    (`real` False, the hooks' form) or to it resolved (`real` True, the hypo
    tools' form); `principal` itself is never resolved."""
    base = config_home(env)
    return os.path.join(os.path.realpath(base) if real else base, "principal")


def moved(env=None) -> bool:
    """Whether the variable is set (to anything): honoured or refused, never
    the default."""
    v = _env(env).get(VAR)
    return isinstance(v, str) and v != ""


def store_home(env=None) -> str:
    """The store's home, resolved: `PRINCIPAL_HOME`, else
    `~/.claude/principal`, as `hooks/kinds.py store_home` reads it."""
    env = _env(env)
    h = env.get("PRINCIPAL_HOME") or os.path.join(os.path.expanduser("~"), ".claude", "principal")
    return os.path.realpath(os.path.abspath(os.path.expanduser(h)))


def _within(path: str, top: str) -> bool:
    return path == top or path.startswith(top.rstrip(os.sep) + os.sep)


def _ancestors(path: str):
    here = path
    while True:
        yield here
        up = os.path.dirname(here)
        if up == here:
            return
        here = up


def _default_state(base: str) -> dict:
    """The default config's state.json as an object; {} where none stands;
    ConfigDirRefused where one stands and cannot be read as an object (what
    it names cannot then be told)."""
    path = os.path.join(base, "state.json")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except FileNotFoundError:
        return {}
    except OSError:
        fd = None
    data = None
    if fd is not None:
        try:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                chunks, left = [], STATE_MAX + 1
                while left > 0:
                    got = os.read(fd, min(left, 1 << 16))
                    if not got:
                        break
                    chunks.append(got)
                    left -= len(got)
                raw = b"".join(chunks)
                if len(raw) <= STATE_MAX:
                    data = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError, RecursionError):
            data = None
        finally:
            os.close(fd)
    if not isinstance(data, dict) or not isinstance(data.get("projects", {}), dict) \
            or not isinstance(data.get("sittings", {}), dict):
        raise ConfigDirRefused("%s: the default state config %s stands and cannot be read" % (VAR, path))
    return data


def default_places(env=None) -> list:
    """The places of the default state config (build10 J1): its
    `principal/`, its served root's `state/` and `sittings/`, each absolute
    `projects` value; ConfigDirRefused where its state.json stands and cannot
    be read."""
    base = default_dir(env, real=True)
    data = _default_state(base)
    places = [base]
    root = data.get("served_root")
    if isinstance(root, str) and os.path.isabs(root):
        places += [os.path.join(root, "state"), os.path.join(root, "sittings")]
    places += [p for p in data.get("projects", {}).values() if isinstance(p, str) and os.path.isabs(p)]
    return places


def place_of(path, places):
    """The place ``path`` is in, above or equal to, as written or resolved;
    None where none (or where ``path`` is no absolute path)."""
    if not isinstance(path, str) or "\0" in path or not os.path.isabs(path):
        return None
    for place in places:
        for a, b in ((os.path.normpath(path), os.path.normpath(place)),
                     (os.path.realpath(path), os.path.realpath(place))):
            if _within(a, b) or _within(b, a):
                return place
    return None


def _named(data: dict) -> list:
    """What a state.json names: `served_root`, each `projects` value, each
    `sittings[*].scratch`."""
    out = [data.get("served_root")]
    projects = data.get("projects")
    if isinstance(projects, dict):
        out += list(projects.values())
    sittings = data.get("sittings")
    if isinstance(sittings, dict):
        out += [s.get("scratch") for s in sittings.values() if isinstance(s, dict)]
    return [p for p in out if isinstance(p, str)]


def is_default(real: str, env=None) -> bool:
    """Whether ``real`` (an honoured value, resolved) is the default config
    directory itself (build10 J3): nothing is then moved."""
    return os.path.realpath(real) == os.path.realpath(default_dir(env, real=True))


def check(value: str, env=None) -> str:
    """``value`` resolved where it is honoured (the module's text says when);
    else ConfigDirRefused saying why."""
    env = _env(env)
    if not isinstance(value, str) or "\0" in value or not os.path.isabs(value):
        raise ConfigDirRefused("%s is not an absolute path" % VAR)
    ph = env.get("PRINCIPAL_HOME")
    if isinstance(ph, str) and ph and not os.path.isabs(ph):
        raise ConfigDirRefused("%s is set and PRINCIPAL_HOME %s is not an absolute path" % (VAR, ph))
    if ".." in value.split("/"):
        raise ConfigDirRefused("%s holds a part '..'" % VAR)
    if os.path.islink(value.rstrip("/") or "/"):
        raise ConfigDirRefused("%s %s is a link" % (VAR, value))
    try:
        st = os.stat(value)
    except OSError:
        raise ConfigDirRefused("%s %s does not stand" % (VAR, value))
    if not os.path.isdir(value):
        raise ConfigDirRefused("%s %s is not a directory" % (VAR, value))
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        raise ConfigDirRefused("%s %s is not this account's" % (VAR, value))
    if st.st_mode & 0o077:
        raise ConfigDirRefused("%s %s is open to the group or others" % (VAR, value))
    real = os.path.realpath(value)
    home = store_home(env)
    if real != home:
        raise ConfigDirRefused("%s %s is not the store's home %s" % (VAR, real, home))
    try:
        with open(os.path.join(real, "state.json"), "rb") as fh:
            raw = fh.read(STATE_MAX + 1)
        data = json.loads(raw.decode("utf-8")) if len(raw) <= STATE_MAX else None
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        data = None
    sid = data.get("store_id") if isinstance(data, dict) else None
    if not isinstance(sid, str) or not sid:
        raise ConfigDirRefused("%s %s holds no store's state.json (no store_id)" % (VAR, real))
    db = os.path.join(real, "store", "principal.db")
    swap = os.path.join(real, "store", "kept", "PENDING.json")
    away = not os.path.lexists(db) and os.path.isfile(swap) and not os.path.islink(swap)
    if not away and (os.path.islink(db) or not os.path.isfile(db)):
        raise ConfigDirRefused("%s %s holds no store (store/principal.db)" % (VAR, real))
    if not is_default(real, env):
        places = default_places(env)
        for named in _named(data):
            place = place_of(named, places)
            if place:
                raise ConfigDirRefused("%s %s names %s, which is in, above or at %s, a place of the default "
                                       "state config" % (VAR, real, named, place))
    for there in {real, os.path.normpath(value)}:
        for d in _ancestors(there):
            for mark in (".git", ".principal"):
                if os.path.lexists(os.path.join(d, mark)):
                    raise ConfigDirRefused("%s %s stands at or below %s, which holds %s"
                                           % (VAR, real, d, mark))
    roots = [os.path.realpath(ROOT)]
    plugin = env.get("CLAUDE_PLUGIN_ROOT")
    if isinstance(plugin, str) and plugin:
        roots.append(os.path.realpath(plugin))
    for root in roots:
        if _within(real, root) or _within(root, real):
            raise ConfigDirRefused("%s %s is at, in or above the plugin's root %s"
                                   % (VAR, real, root))
    return real


def config_dir(env=None, real: bool = False) -> str:
    """The plugin's state config directory: `default_dir(env, real)` where
    the variable is unset or empty; the value resolved where it is honoured;
    ConfigDirRefused otherwise."""
    env = _env(env)
    if not moved(env):
        return default_dir(env, real)
    return check(env.get(VAR), env)
