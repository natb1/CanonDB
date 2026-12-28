"""What the plugin's gates share: which turn is one of this plugin's kinds,
and which paths stand outside everything a kind must not write.

Not a hook: `hooks.json` names none of it. Each gate loads it by its path
beside the gate, so the rules below are spelled once.

Which turn is a kind. The plugin's name in front of the kind, read from the
plugin's `.claude-plugin/plugin.json`, always is. Where that file cannot be
read the gate fails closed: any name ending in `:<kind>` is the kind. The
bare name is the kind where the project's own
`.claude/agents/<kind>.md`, the nearest found from `CLAUDE_PROJECT_DIR` and
then the call's cwd and its ancestors, is byte for byte the plugin's
`agents/<kind>.md`, as in this repository's own checkout; elsewhere a bare
`reviewer` or `coordinator` is the project's own agent, and no gate has an
opinion on it.

A bare name whose project copy differs, or is missing, is still the kind
where the project uses this plugin, that is where a `.principal/notebook.json`
is found in the same places: there it is confined as the kind and never
freed by a byte of difference (fail closed), the writer excepted, which the
notebook gate takes for the writer only where the copy is the plugin's. In
a project that names no notebook a bare name is the project's own.

Which paths a kind's scratch may be. A path is held where it is absolute,
holds no `..`, and is neither in nor above the project, the plugin's root,
or `~/.claude`, save that `~/.claude/jobs/<id>/tmp` and what is under it,
which is a session's scratch, is not refused for being under `~/.claude`.
The project is `CLAUDE_PROJECT_DIR`, the call's cwd, and the nearest
ancestor of the cwd below the home directory that holds `.principal` or
`.git` (a home directory kept under git is not taken for a project, or
every session's scratch under it would be refused). The plugin's root is
the directory above this file and `CLAUDE_PLUGIN_ROOT`. A path is read with
its links resolved, so a link into the project is the project. Whether a
path is in or above one of these is read with case folded, so that on a
volume that folds case `~/.CLAUDE` is `~/.claude`; where the volume does
not, that refuses a little more and admits nothing more.

The AI's own record. `ai_tabs` reads the key `ai_root` of the nearest
`.principal/notebook.json`: the node id of the AI's root tab, or a list of
its tabs, the root's first and each tab under it after, each the node id of
the tab's body or an object `{"node": …, "tab": …}` that gives the tab's own
id beside it (`tools/ai_tab.py` writes the second). The notebook gate holds
the AI's recorder to those tabs and the comparer off them, and lets the
first make a tab only under one whose tab id `ai_parents` gives; while the
key is unset the first is refused every write but the AI's root. A tab under the root that
the key does not list is, to the gates, the user's.

A kind's own directory, `coordinator` or `check`, counts only below a
scratch root the gates recognise: `/tmp/claude-*/…/scratchpad/` (the
session's scratchpad, `/tmp` resolved), `~/.claude/jobs/<id>/tmp/`, and,
where the state config records a served root, `<served root>/sittings/`,
with no directory named for the sitting (`questions`, `answers`, `replies`,
`results`, `sealed`, `rows`, `check`, `coordinator`) between the root and
it. A directory of that name anywhere else is no kind's.

The served root is read from the state config, `<config home>/principal/
state.json` (`$CLAUDE_CONFIG_DIR`, else `~/.claude`; `$PRINCIPAL_CONFIG_DIR/
state.json` where that is set and honoured, `principal_config`, and nothing
where it is set and not), as `tools/state.py serve` writes it, and only where it is read safely: the file a regular file
of this account that the group and others cannot write, at most a
megabyte, whole JSON; `served_root` an absolute path with no `..` that
resolves to a directory of this account that the group and others cannot
reach; and `require_mount`, where given, mounted now with the root at or
under it. Anything else, the file missing among it, and no served root is
recognised: the gates then admit nothing more than they did without it.
A path under it is still held as every path is (`held`), so a served root
in or above the project, the plugin's root or `~/.claude` admits nothing.
"""

from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLUGIN = os.path.join(ROOT, ".claude-plugin", "plugin.json")
#: this plugin's own definitions, which a project's bare kind must match
AGENTS = os.path.join(ROOT, "agents")

#: what marks a project's root, above the cwd
MARKS = (".principal", ".git")
#: what marks a project that uses this plugin
NOTEBOOK = os.path.join(".principal", "notebook.json")
#: the state config, under the config home, that may record a served root
STATE_CONFIG = os.path.join("principal", "state.json")
#: the directory of a served root that holds each sitting's scratch
SERVED_SITTINGS = "sittings"
#: the most of the state config a gate reads
STATE_CONFIG_MAX = 1 << 20
#: the directories a sitting names in its scratch
SITTING = ("questions", "answers", "replies", "results", "sealed", "rows", "check",
           "coordinator", "speaker")


#: the variable that moves the plugin's state config (`tools/hypo/confdir.py`)
CONFIG_VAR = "PRINCIPAL_CONFIG_DIR"
_CONFDIR = []


def _confdir():
    """`tools/hypo/confdir.py`, loaded by path once: the one reader of where
    the plugin's state config lives; None where it does not load."""
    if not _CONFDIR:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "principal_confdir", os.path.join(ROOT, "tools", "hypo", "confdir.py"))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception:  # noqa: BLE001 - no reader: the variable is never honoured
            module = None
        _CONFDIR.append(module)
    return _CONFDIR[0]


def config_moved(env) -> bool:
    """Whether `PRINCIPAL_CONFIG_DIR` is set (to anything)."""
    v = env.get(CONFIG_VAR)
    return isinstance(v, str) and v != ""


def principal_config(env) -> str:
    """The plugin's state config directory as the hooks read it
    (`confdir.config_dir`, unresolved where the variable is unset); raises
    ValueError where `PRINCIPAL_CONFIG_DIR` is set and not honoured, and
    where it is set and the reader does not load. Unset, with or without
    the reader, `<config home>/principal` as before."""
    module = _confdir()
    if module is None:
        if config_moved(env):
            raise ValueError("%s: the plugin's tools/hypo/confdir.py does not load" % CONFIG_VAR)
        return os.path.join(config_home(env), "principal")
    return module.config_dir(env, real=False)


def plugin_name(path: str = PLUGIN) -> str:
    """This plugin's name, as its manifest gives it; '' where it cannot be
    read."""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            name = json.load(fh).get("name")
    except (OSError, ValueError, AttributeError):
        return ""
    return name if isinstance(name, str) else ""


def places(cwd, env) -> list:
    """Where a project is looked for: `CLAUDE_PROJECT_DIR` where it is set,
    then the cwd, where the call gives one, and each of its ancestors."""
    out = []
    project = env.get("CLAUDE_PROJECT_DIR")
    if isinstance(project, str) and project:
        out.append(project)
    if not isinstance(cwd, str) or not cwd:
        return out
    here = os.path.abspath(cwd)
    while True:
        out.append(here)
        up = os.path.dirname(here)
        if up == here:
            break
        here = up
    return out


def defined_here(kind: str, cwd, env, own: str = AGENTS) -> bool:
    """Whether a kind's bare name is this plugin's kind in this project: the
    nearest `.claude/agents/<kind>.md` is byte for byte this plugin's own."""
    try:
        with open(os.path.join(own, kind + ".md"), "rb") as fh:
            mine = fh.read()
    except OSError:
        return False
    for root in places(cwd, env):
        try:
            with open(os.path.join(root, ".claude", "agents", kind + ".md"), "rb") as fh:
                return fh.read() == mine
        except FileNotFoundError:
            continue
        except OSError:
            return False
    return False


def consumer(cwd, env) -> bool:
    """Whether the project uses this plugin: a `.principal/notebook.json`
    stands in one of the places a project is looked for."""
    for root in places(cwd, env):
        try:
            if os.path.lexists(os.path.join(root, NOTEBOOK)):
                return True
        except (OSError, ValueError):
            return True
    return False


def kind_of(agent, kinds, plugin: str, cwd, env, own: str = AGENTS) -> str:
    """The kind of this plugin, of ``kinds``, a turn is, or ''. A bare name
    is the kind where the project defines it byte for byte as the plugin
    does, and, failing closed, wherever the project uses this plugin."""
    if not isinstance(agent, str) or not agent:
        return ""
    for kind in kinds:
        if plugin and agent == plugin + ":" + kind:
            return kind
        if not plugin and agent.endswith(":" + kind):
            return kind
        if agent == kind and (defined_here(kind, cwd, env, own) or consumer(cwd, env)):
            return kind
    return ""


#: the server whose tools a session may hold in `ArtifactData`'s place, under any prefix the harness gives it. The same
#: pattern stands in hooks/hooks.json's matchers
PAGE_SERVER = re.compile(r"^mcp__(.*_)?[Cc]laude[-_][Aa]rtifacts__")
#: the words a tool of it is named by where it is plainly a read: one of the first, and beside it only the second
READ_WORDS = frozenset({"read", "get", "list", "query", "search"})
THING_WORDS = frozenset({"db", "doc", "docs", "document", "documents", "file", "files", "page", "artifact", "artifacts"})
#: the inputs of a write; a call that gives one is no plain read
WRITE_INPUTS = frozenset({"writes", "files", "data", "ifVersion", "if_version", "new_str", "file_path"})


def page_stand_in(tool, given) -> str:
    """What a call of a tool standing in `ArtifactData`'s place is: `read` where its name and its input plainly say so,
    else `write`, what cannot be told among them; '' for every other tool. No live shape of these tools is known, so
    none of their arguments is read for what it means."""
    found = PAGE_SERVER.match(tool) if isinstance(tool, str) else None
    if not found:
        return ""
    words = set(tool[found.end():].split("_"))
    plain = words & READ_WORDS and words <= READ_WORDS | THING_WORDS
    act = given.get("action", "read") if isinstance(given, dict) else None
    return "read" if plain and isinstance(act, str) and act in READ_WORDS and not WRITE_INPUTS & set(given) else "write"


def spelled(captured: bytes) -> str:
    """An agent type captured from input that does not parse, its JSON
    escapes read; as it stands where they cannot be."""
    try:
        text = json.loads(b'"' + captured + b'"')
        if isinstance(text, str):
            return text
    except (ValueError, RecursionError):
        pass
    return captured.decode("utf-8", "replace")


def named_any(agent: str, kinds) -> bool:
    """Whether a name read from input that does not parse names one of
    ``kinds`` by any name: bare, or after any prefix."""
    return agent.rsplit(":", 1)[-1] in kinds


def _real(path: str) -> str:
    return os.path.realpath(path)


def within(where: str, root: str) -> bool:
    """Whether ``where`` is ``root`` or under it; both already resolved."""
    return where == root or where.startswith(root.rstrip(os.sep) + os.sep)


def within_folded(where: str, root: str) -> bool:
    """`within` with case folded, for what is refused: on a volume that
    folds case another spelling is the same directory."""
    return within(where.casefold(), root.casefold())


def project_roots(cwd, env) -> list:
    """The project's roots, resolved: `CLAUDE_PROJECT_DIR`, the cwd, and the
    nearest ancestor of the cwd that holds a project's mark."""
    out = []
    project = env.get("CLAUDE_PROJECT_DIR")
    if isinstance(project, str) and project:
        out.append(_real(project))
    if isinstance(cwd, str) and cwd:
        here = _real(cwd)
        out.append(here)
        home = os.path.dirname(claude_home(env))
        while True:
            if within(home, here):
                # a home directory kept under git is no project
                break
            if any(os.path.lexists(os.path.join(here, m)) for m in MARKS):
                out.append(here)
                break
            up = os.path.dirname(here)
            if up == here:
                break
            here = up
    return out


def plugin_roots(env) -> list:
    """The plugin's roots, resolved: above this file, and
    `CLAUDE_PLUGIN_ROOT` where it is set."""
    out = [_real(ROOT)]
    root = env.get("CLAUDE_PLUGIN_ROOT")
    if isinstance(root, str) and root:
        out.append(_real(root))
    return out


def claude_home(env) -> str:
    """`~/.claude`, resolved, by the environment's HOME."""
    home = env.get("HOME")
    if not isinstance(home, str) or not home:
        home = os.path.expanduser("~")
    return _real(os.path.join(home, ".claude"))


def in_jobs_tmp(where: str, home: str) -> bool:
    """Whether a resolved path is `~/.claude/jobs/<id>/tmp` or under it."""
    if not within(where, home) or where == home:
        return False
    parts = where[len(home.rstrip(os.sep)) + 1:].split(os.sep)
    return len(parts) >= 3 and parts[0] == "jobs" and parts[1] and parts[2] == "tmp"


def resolved(path) -> str:
    """A path as written, resolved; '' where it is not absolute, holds a
    `..`, or cannot be resolved."""
    if not isinstance(path, str) or not os.path.isabs(path) or "\0" in path:
        return ""
    if ".." in path.split("/"):
        return ""
    try:
        return _real(path)
    except (OSError, ValueError):
        return ""


def held(path, cwd, env) -> str:
    """The resolved path where it is held, outside the project, the plugin's
    root and `~/.claude` (but a session's `~/.claude/jobs/<id>/tmp`), in and
    above each, case folded; '' otherwise."""
    where = resolved(path)
    if not where:
        return ""
    home = claude_home(env)
    roots = project_roots(cwd, env)
    if not roots:
        return ""
    for root in roots + plugin_roots(env):
        if within_folded(where, root) or within_folded(root, where):
            return ""
    if within_folded(home, where):
        return ""
    if within_folded(where, home) and not in_jobs_tmp(where.casefold(), home.casefold()):
        return ""
    return where


#: the key of `.principal/notebook.json` that names the AI's own record: the
#: node id of its root tab, or a list of its tabs, the root's first and then
#: each tab under it, each the node id of the tab's body or an object
#: ``{"node": <that id>, "tab": <the tab's own id>}``; unset, the AI's own
#: record has no tab yet
AI_ROOT = "ai_root"


def _ai_entries(cwd, env) -> list:
    """The AI's tabs as the nearest `.principal/notebook.json` names them
    under ``AI_ROOT``, each a pair (node id, tab id or None); empty where no
    such file is found or the key is unset. Raises ValueError where the file
    cannot be read or the key is not one of its shapes, so that a gate fails
    closed."""
    for root in places(cwd, env):
        path = os.path.join(root, NOTEBOOK)
        try:
            with open(path, encoding="utf-8-sig") as fh:
                named = json.load(fh)
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            raise ValueError("the notebook file") from exc
        if not isinstance(named, dict):
            raise ValueError("the notebook file")
        value = named.get(AI_ROOT)
        if value is None or value == "" or value == []:
            return []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            raise ValueError("the key %s" % AI_ROOT)
        out = []
        for entry in value:
            if isinstance(entry, str) and entry.strip():
                out.append((entry.strip(), None))
            elif (isinstance(entry, dict) and set(entry) == {"node", "tab"}
                  and all(isinstance(entry[k], str) and entry[k].strip()
                          for k in ("node", "tab"))):
                out.append((entry["node"].strip(), entry["tab"].strip()))
            else:
                raise ValueError("the key %s" % AI_ROOT)
        return out
    return []


def ai_tabs(cwd, env) -> frozenset:
    """The node ids of the AI's own record, as the nearest
    `.principal/notebook.json` names them under ``AI_ROOT``; empty where no
    such file is found or the key is unset. Raises ValueError where the file
    cannot be read or the key is not one of its shapes."""
    return frozenset(node for node, _ in _ai_entries(cwd, env))


def ai_parents(cwd, env) -> frozenset:
    """The tab ids of the AI's own record, those entries of ``AI_ROOT`` that
    give one: the tabs a new tab of the AI's may be made under. Raises
    ValueError as ``ai_tabs`` does."""
    return frozenset(tab for _, tab in _ai_entries(cwd, env) if tab is not None)


def _own_and_closed(st, mask: int) -> bool:
    return (not hasattr(os, "getuid") or st.st_uid == os.getuid()) and not st.st_mode & mask


def served_sittings(env) -> str:
    """`<served root>/sittings`, resolved, where the state config records a
    served root and is read safely (the module's text says how); '' where
    not, so that a gate that cannot read it admits nothing more. The state
    config is `principal_config`'s alone: where that raises, nothing."""
    try:
        path = os.path.join(principal_config(env), os.path.basename(STATE_CONFIG))
    except ValueError:
        return ""
    try:
        if os.path.islink(path):
            return ""
        st = os.stat(path)
        if not os.path.isfile(path) or not _own_and_closed(st, 0o022):
            return ""
        with open(path, "rb") as fh:
            raw = fh.read(STATE_CONFIG_MAX + 1)
        if len(raw) > STATE_CONFIG_MAX:
            return ""
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            return ""
        root, mount = data.get("served_root"), data.get("require_mount")
        if not isinstance(root, str) or not os.path.isabs(root) or "\0" in root \
                or ".." in root.split("/"):
            return ""
        if mount is not None:
            if not isinstance(mount, str) or not os.path.isabs(mount) \
                    or not os.path.ismount(mount):
                return ""
        real = _real(root)
        if os.path.islink(root) or not os.path.isdir(real):
            return ""
        if not _own_and_closed(os.stat(real), 0o077):
            return ""
        if mount is not None and not within(real, _real(mount)):
            return ""
        return os.path.join(real, SERVED_SITTINGS)
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return ""


def served_down_root(env) -> str:
    """The served root the state config records where it is down now, its
    required mount not mounted or the root not standing; '' where none is
    recorded, it is up, or the config cannot be read. Read for a refusal
    alone, so it asks nothing of the file's owner or modes: a root named
    here is only ever refused, never admitted. The default config's."""
    return _down_root(os.path.join(config_home(env), STATE_CONFIG))


def served_down_roots(env) -> list:
    """`served_down_root` of each state config a refusal reads
    (`state_configs`): the default one and, where `PRINCIPAL_CONFIG_DIR` is
    honoured, the moved one."""
    out = []
    for path in _config_files(env):
        root = _down_root(path)
        if root and root not in out:
            out.append(root)
    return out


def _down_root(path) -> str:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(STATE_CONFIG_MAX + 1)
        data = json.loads(raw.decode("utf-8")) if len(raw) <= STATE_CONFIG_MAX else None
        if not isinstance(data, dict):
            return ""
        root, mount = data.get("served_root"), data.get("require_mount")
        if not isinstance(root, str) or not os.path.isabs(root):
            return ""
        if isinstance(mount, str) and os.path.isabs(mount) and not os.path.ismount(mount):
            return os.path.normpath(root)
        if os.path.islink(root) or not os.path.isdir(root):
            return os.path.normpath(root)
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return ""
    return ""


def config_home(env) -> str:
    """The config home: `$CLAUDE_CONFIG_DIR` where set, `~/.claude`
    otherwise."""
    base = env.get("CLAUDE_CONFIG_DIR")
    if not isinstance(base, str) or not base:
        home = env.get("HOME")
        if not isinstance(home, str) or not home:
            home = os.path.expanduser("~")
        base = os.path.join(home, ".claude")
    return base


def _config_files(env) -> list:
    """The state configs a refusal reads: the default one,
    `<config home>/principal/state.json`, and, where `PRINCIPAL_CONFIG_DIR`
    is set and honoured, the moved one beside it. A value not honoured adds
    nothing: nothing of the plugin's writes there."""
    out = [os.path.join(config_home(env), STATE_CONFIG)]
    if config_moved(env):
        try:
            moved = os.path.join(principal_config(env), os.path.basename(STATE_CONFIG))
        except ValueError:
            return out
        if moved not in out:
            out.append(moved)
    return out


def _state_config(env):
    """The default state config as read for a refusal (`_read_config`)."""
    return _read_config(os.path.join(config_home(env), STATE_CONFIG))


def state_configs(env) -> list:
    """Each state config a refusal reads (`_config_files`), as
    `_read_config` reads it."""
    return [_read_config(p) for p in _config_files(env)]


def _read_config(path):
    """A state config as read for a refusal: the data, None where no file
    stands, and False where it stands and cannot be read as an object."""
    if not os.path.lexists(path):
        return None
    try:
        with open(path, "rb") as fh:
            raw = fh.read(STATE_CONFIG_MAX + 1)
        data = json.loads(raw.decode("utf-8")) if len(raw) <= STATE_CONFIG_MAX else None
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return False
    return data if isinstance(data, dict) else False


def state_places(env) -> list:
    """Every place a project's `$STATE` stands or would stand: the config
    home's `principal/`, which holds the state config and the default
    `$STATE`s; a served root's `state/`, where the state config records a
    served root; and every `$STATE` it records. Read for a refusal alone,
    so it asks nothing of the file's owner or modes: a place named here is
    only ever refused, never admitted. The union over the default config
    and, where `PRINCIPAL_CONFIG_DIR` is honoured, the moved one."""
    out = [os.path.dirname(p) for p in _config_files(env)]
    for data in state_configs(env):
        if not data:
            continue
        root = data.get("served_root")
        if isinstance(root, str) and os.path.isabs(root) and "\0" not in root:
            out.append(os.path.join(root, "state"))
        projects = data.get("projects")
        if isinstance(projects, dict):
            out.extend(p for p in projects.values()
                       if isinstance(p, str) and os.path.isabs(p) and "\0" not in p)
    return [os.path.normpath(p) for p in out]


#: the marker `tools/state.py` writes into a `$STATE` it makes, and its kind
STATE_MARKER, STATE_KIND = ".principal-dir", "state"
#: the files of `$STATE` that name it where its marker and the config fail
STATE_FILES = ("board.json", "inhand.json")


def _marked_state(directory: str) -> bool:
    try:
        with open(os.path.join(directory, STATE_MARKER), encoding="utf-8") as fh:
            return fh.read(200).split()[:1] == [STATE_KIND]
    except (OSError, ValueError):
        return False


def in_state(path, env) -> bool:
    """Whether an absolute path stands at or under a place of `$STATE`: a
    place `state_places` names, read as written and with its links
    resolved, its case folded; a directory at or above it, below any served
    root, that carries the marker of a `$STATE`, wherever it stands; and, where the state config
    stands and cannot be read, so that the places it records cannot be
    told, a file named as a file of `$STATE` or one in a directory that
    holds one."""
    if not isinstance(path, str) or not os.path.isabs(path) or "\0" in path:
        return False
    for top in state_places(env):
        for where, there in ((os.path.normpath(path), top), (_real(path), _real(top))):
            if within_folded(where, there):
                return True
    configs = state_configs(env)
    stops = set()
    for data in configs:
        served = data.get("served_root") if data else None
        if isinstance(served, str) and os.path.isabs(served) and "\0" not in served:
            stops |= {os.path.normpath(served), _real(served)}
    for start in {os.path.normpath(path), _real(path)}:
        here = start
        while True:
            # a served root, marked or not, is no `$STATE`: the walk stops there,
            # so that a marker on it never refuses its `sittings/`
            if here in stops:
                break
            if os.path.isdir(here) and _marked_state(here):
                return True
            up = os.path.dirname(here)
            if up == here:
                break
            here = up
    if any(data is False for data in configs):
        if os.path.basename(path) in STATE_FILES:
            return True
        parent = os.path.dirname(os.path.normpath(path))
        if any(os.path.exists(os.path.join(parent, f)) for f in STATE_FILES):
            return True
    return False


def beneath_down_root(path, env) -> bool:
    """Whether an absolute path stands at or under a served root that is
    down (`served_down_root`), read as written and with its links resolved."""
    if not isinstance(path, str) or not os.path.isabs(path) or "\0" in path:
        return False
    for root in served_down_roots(env):
        for where, top in ((os.path.normpath(path), root),
                           (_real(path), _real(root))):
            if within(where, top):
                return True
    return False


def below_scratch(where: str, env) -> list | None:
    """The components of a resolved path below the scratch root it stands
    under, `/tmp/claude-*/…/scratchpad`, `~/.claude/jobs/<id>/tmp` or a
    served root's `sittings` (`served_sittings`); None where it stands
    under none."""
    tmp = _real("/tmp")
    if within(where, tmp) and where != tmp:
        parts = where[len(tmp.rstrip(os.sep)) + 1:].split(os.sep)
        if parts[0].startswith("claude-") and "scratchpad" in parts[1:]:
            return parts[parts.index("scratchpad", 1) + 1:]
    home = claude_home(env)
    if in_jobs_tmp(where, home):
        return where[len(home.rstrip(os.sep)) + 1:].split(os.sep)[3:]
    sittings = served_sittings(env)
    if sittings and within(where, sittings) and where != sittings:
        return where[len(sittings.rstrip(os.sep)) + 1:].split(os.sep)
    return None


def under(where: str, name: str, env, last: bool = False) -> bool:
    """Whether a resolved path has a directory named ``name`` below a
    scratch root and above its last component (or, with ``last``, as its
    last component), with no other directory of the sitting's names between
    the root and it."""
    parts = below_scratch(where, env)
    if not parts:
        return False
    if name not in (parts if last else parts[:-1]):
        return False
    return not any(p in SITTING for p in parts[:parts.index(name)])


# The principal store (tools/store): its home is PRINCIPAL_HOME, else
# ~/.claude/principal, and its database lives in <home>/store/. No agent
# session reads or writes there, the speaker too (DESIGN §5 binding rule 5),
# nor the call record <home>/calls.bin, the journal <home>/journal.bin and the
# saved payloads <home>/payload/; the store's own Pre hook
# (tools/store/hook.py) asks `in_store` of every path a call names.

#: what of the store's home is no session's: a directory with all in it, or a file
STORE_LEAVES = ("store", "payload", "calls.bin", "journal.bin")
#: what a gate reads to let the frozen notebook's one insert pass, by the beginning of its name in the home: the
#: opening, under each name a gate gives it, and the mark that the line is done. Held as the store's own files are
SWITCH_MARKS = ("line-open.json", "line-done-")
#: what a session may read and never change: the flag of the record, and the directory that holds those marks
KEPT_LEAVES = ("state.json", "switch")

def store_home(env) -> str:
    """The store's home, resolved: PRINCIPAL_HOME, else ~/.claude/principal."""
    env = os.environ if env is None else env
    h = env.get("PRINCIPAL_HOME") or os.path.join(os.path.expanduser("~"), ".claude", "principal")
    return _real(os.path.abspath(os.path.expanduser(h)))


def _in_home(path, env, cwd):
    """(the homes, as resolved and as given; ``path``, absolute) for `in_store` and `in_kept`: `~` and
    `$PRINCIPAL_HOME` expanded, a relative path read from ``cwd``. None where it is no path, or relative to nowhere."""
    if not isinstance(path, str) or not path:
        return None
    env = os.environ if env is None else env
    home = store_home(env)
    p = path
    if p.startswith("file:"):
        p = p[5:].split("?", 1)[0]
    for name in ("${PRINCIPAL_HOME}", "$PRINCIPAL_HOME"):
        p = p.replace(name, home)
    p = os.path.expanduser(p)
    if not os.path.isabs(p):
        if not cwd:
            return None
        p = os.path.join(cwd, p)
    raw = os.path.abspath(os.path.expanduser(
        env.get("PRINCIPAL_HOME") or os.path.join("~", ".claude", "principal")))
    return {home, raw}, p


def in_store(path, env, cwd=None) -> bool:
    """Whether ``path`` is the store's directory or under it, the call record
    (<home>/calls.bin, which holds every call's id), the journal
    (<home>/journal.bin), the directory of saved payloads
    (<home>/payload) or under it, or one of the `SWITCH_MARKS` of
    <home>/switch: `~` and `$PRINCIPAL_HOME` expanded, a relative path read from ``cwd``, links
    resolved and case folded (refusing a little more, admitting nothing
    more). Not a string, or empty: False."""
    got = _in_home(path, env, cwd)
    if got is None:
        return False
    homes, p = got
    for h in homes:
        for root in (os.path.join(h, leaf) for leaf in STORE_LEAVES):
            if within_folded(_real(p), _real(root)) or within_folded(os.path.normpath(p), root):
                return True
        switch = os.path.join(h, "switch")
        for where, top in ((_real(p), _real(switch)), (os.path.normpath(p), switch)):
            if where.casefold().startswith(tuple((top.rstrip(os.sep) + os.sep + m).casefold() for m in SWITCH_MARKS)):
                return True
    return False


def in_kept(path, env, cwd=None) -> bool:
    """Whether ``path``, read as `in_store` reads it, is one of `KEPT_LEAVES`: a session may read it, and the
    `principal` program alone changes it."""
    got = _in_home(path, env, cwd)
    if got is None:
        return False
    homes, p = got
    return any(where.casefold() == top.casefold() for h in homes for leaf in KEPT_LEAVES
               for where, top in ((_real(p), _real(os.path.join(h, leaf))), (os.path.normpath(p), os.path.join(h, leaf))))
