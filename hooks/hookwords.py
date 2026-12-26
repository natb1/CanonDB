"""What the hooks share without the brief: the project and its directory, the side a kind receives, and the combined
view of the work in hand.

Not a hook: `hooks.json` names none of it. Loaded by its path beside the hook, as `briefing.py` is. The functions are
those of `briefing.py` and of `brief-session.py`, copied: those two stand until nothing loads them, and
`tools/test_store_dispatch.py` holds the copies to them.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOLS = os.path.join(ROOT, "tools")
AGENTS = os.path.join(ROOT, "agents")
SIDES_FILE = os.path.join(HERE, "brief-sides.json")

if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from hypo import brief  # noqa: E402


def _sibling(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    KINDS = _sibling("principal_kinds", "kinds.py")
except BaseException:  # pragma: no cover - the gates say so; here no side is given
    KINDS = None


def sides(path: str = SIDES_FILE) -> dict:
    """The allow-list: {"no_kind": side or None, "kinds": {kind: side or None}};
    a file that cannot be read gives nobody anything."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"no_kind": None, "kinds": {}}
    kinds = data.get("kinds") if isinstance(data, dict) else None
    out = {"no_kind": data.get("no_kind") if isinstance(data, dict) else None,
           "kinds": kinds if isinstance(kinds, dict) else {}}
    for key in list(out["kinds"]):
        if out["kinds"][key] not in brief.SIDES:
            out["kinds"][key] = None
    if out["no_kind"] not in brief.SIDES:
        out["no_kind"] = None
    return out


def defined_kinds(own: str = AGENTS) -> tuple:
    try:
        return tuple(sorted(n[:-3] for n in os.listdir(own) if n.endswith(".md")))
    except OSError:
        return ()


def side_for(agent, cwd, env, table=None, own: str = AGENTS, main: bool = True):
    """The side a turn or a helper of type ``agent`` receives, or None. A
    turn that names no agent is the main thread, the speaker's, and receives
    all where ``main``; a helper that names none receives nothing. A kind is
    matched with case folded, with or without the plugin's name in front;
    a helper of no kind receives what `no_kind` gives, nothing by default."""
    table = sides() if table is None else table
    if not isinstance(agent, str) or not agent.strip():
        return "all" if main else None
    names = {k.lower(): k for k in set(defined_kinds(own)) | set(table["kinds"])}
    name = agent.strip().lower()
    plugin = ((KINDS.plugin_name() if KINDS is not None else "") or "principal").lower()
    if name.startswith(plugin + ":"):
        name = name[len(plugin) + 1:]
    if name in names:
        return table["kinds"].get(names[name])
    return table["no_kind"]


def where(cwd, env):
    """The project and the brief's directory, where every write goes, or
    (None, None)."""
    root = brief.project_root(cwd, env)
    if not root:
        return None, None
    try:
        return root, brief.brief_dir(root, env)
    except brief.Refused:
        return root, None


def reading(cwd, env):
    """The project and the directory the brief is read from: the brief's
    directory, or the checkout's old one where only that holds a brief; or
    (None, None)."""
    root = brief.project_root(cwd, env)
    if not root:
        return None, None
    try:
        return root, brief.read_dir(root, env)
    except brief.Refused:
        return root, None


def source(directory: str) -> dict:
    try:
        with open(os.path.join(directory, brief.FILES["source"]), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def graph(directory: str):
    """The graph the brief was made from, as copied beside it, or None."""
    from hypo import model
    try:
        return model.load(os.path.join(directory, brief.FILES["graph"]))
    except model.ShapeError:
        return None


def call(raw: bytes):
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError, MemoryError):
        return None
    return data if isinstance(data, dict) else None


def inhand_words(directory: str, session, root=None) -> str:
    """A record, never an instruction: the combined view
    (`hypo.combined`), the project's work in hand kept in its state
    directory, the board's jobs not done, a standing lease and restore mark,
    the helpers the hooks recorded as started and not yet ended, this
    session's and the others', and any list a session kept apart from the
    project's. Where no state directory is recorded, this session's own list
    kept before in its scratch, and no board. Each store that cannot be read
    is said in one line, and the rest is printed all the same."""
    from hypo import combined, inhand, state
    down = state.served_down(state.served_or_none(os.environ))
    if down:
        return "The work in hand is not read: %s.\n" % down
    recorded = state.recorded(root, os.environ) if root else None
    home = state.find(root, os.environ) if root else None
    opening = opening_words(root, session)
    if recorded and not home:
        return ("The state directory recorded for this project, %s, is gone.\n" % recorded
                + combined.cut(combined.others_view(directory, session, None), inhand.SHOWN,
                               "tools/inhand.py list $STATE") + opening)
    if home:
        where = inhand.path_of(home)
        return combined.view(where, session, directory, home, where, project=True,
                             others=True, home=home,
                             absent="No work in hand is kept in %s yet." % home) + opening
    path = inhand.pointer(directory, session)
    if not path:
        return ("No session's id was given and no state directory is recorded for this "
                "project, so no work in hand can be shown.\n")
    try:
        kept = (combined.read_text(path) or "").strip()
    except Exception as exc:  # noqa: BLE001 - a store not read is said, never raised
        kept = ""
        said = "Where this session kept its list could not be read: %s." % exc
    else:
        said = ""
    standing = bool(kept) and os.path.isfile(kept)
    extra = [said] if said else []
    if kept and not standing:
        extra.append("Its list was last kept at %s, which is gone." % kept)
    elif not kept and not said:
        extra.append("The session has kept no list of its own.")
    extra.append("No state directory is recorded for this project.")
    return combined.view(kept if standing else None, session, directory,
                         where=kept if standing else "", extra=tuple(extra)) + opening


def opening_words(root, session) -> str:
    """Where a sitting is open, its opening's progress as `tools/progress.py
    status` prints it (`hypo.progress`), a record and never an instruction,
    after the combined view and within `progress.SHOWN` characters of its
    own, so that it pushes no row of the board or the launches out; nothing
    where none is open, and one line where it cannot be read."""
    from hypo import combined, progress
    if not root:
        return ""
    try:
        got = progress.open_sitting(root, os.environ)
    except progress.Refused:
        return ""
    try:
        data, other = progress.load(got["scratch"], got["id"])
        return progress.bounded(progress.status(data, session,
                                                progress.path_of(got["scratch"]), other))
    except Exception as exc:  # noqa: BLE001 - a store not read is said, never raised
        return ("The opening's progress of sitting %s could not be read: %s; tools/progress.py "
                "aside sets it aside, so that a new record can start.\n"
                % (combined.clean(got.get("id")), combined.clean(exc)))
