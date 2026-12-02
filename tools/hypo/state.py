"""state: where a project's durable state directory, `$STATE`, and its open
sitting's `$SCRATCH` are found.

What a sitting needs to resume in a new session is never only in that
session's context: the work in hand and the record of the timed jobs are
kept in `$STATE`, a directory that outlives every session and is backed up
(`tools/persist.py`), and the sitting's own files in its `$SCRATCH`, which
outlives the session too, from the sitting's opening to its close. Where
both are is recorded in a small config file outside every repository,
`<config home>/principal/state.json`, the config home being
`$CLAUDE_CONFIG_DIR` where set and `~/.claude` otherwise:

    {"projects": {"<project>": "<the state directory>"},
     "sittings": {"<project>": {"id": "<the sitting's id>",
                                "scratch": "<the sitting's $SCRATCH>"}}}

The project is named by the notebook its `.principal/notebook.json` names
and the project that file gives (`notebook:<artifact>#<project>`), so that
every checkout and worktree of one project finds the same state and the
same open sitting; a project whose file names no artifact is named by its
root's real path. The project's root is the one `hypo.brief.project_root`
finds.

A state directory is an absolute path outside every checkout and outside
the project, made 0700 where it is new; one that stands already is taken
only where it is private to this account. A recorded directory that is gone
is lost: it is never made again here, and `tools/persist.py restore` copies
it back. A sitting's scratch is a directory below `~/.claude/jobs/<id>/tmp/`,
`~` by `HOME` as the gates read it, the one root the gates recognise that no
session's end clears; never a session's scratchpad. The config is changed
under an exclusive lock and written whole (`hypo.atomic`). Nothing here
names a machine or a user: the config carries the paths.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import uuid
from typing import Dict, Optional

from . import atomic, brief

CONFIG = "state.json"
#: the file in `$STATE` a successful backup writes its time to
LAST_BACKUP = "LAST-BACKUP"
#: the marker this tool writes in `$STATE` and in a sitting's scratch, so
#: that one made again by anything else after a loss is told apart
MARKER = ".principal-dir"
STATE_KIND = "state"
SITTING_KIND = "sitting"


class Refused(ValueError):
    pass


def config_path(env) -> str:
    return os.path.join(brief.config_home(env), "principal", CONFIG)


def project_key(root: str) -> str:
    """The project's name in the config: its notebook and project, else its
    root's real path."""
    try:
        with open(os.path.join(root, ".principal", "notebook.json"), encoding="utf-8") as fh:
            named = json.load(fh)
    except (OSError, ValueError):
        named = None
    artifact = named.get("artifact") if isinstance(named, dict) else None
    if isinstance(artifact, str) and artifact.strip():
        project = named.get("project")
        return "notebook:%s#%s" % (artifact.strip(),
                                   project.strip() if isinstance(project, str) else "")
    return os.path.realpath(root)


def project_name(root: str) -> str:
    """The project's name as one directory name."""
    return brief.slug(project_key(root))


def default_dir(root: str, env) -> str:
    """The state directory a project is given where none is named:
    `<config home>/principal/state/<the project's name>`."""
    return os.path.join(brief.config_home(env), "principal", "state", project_name(root))


def _read(path: str) -> Dict[str, object]:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {"projects": {}, "sittings": {}}
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("projects", {}), dict) \
            or not isinstance(data.get("sittings", {}), dict):
        raise Refused("%s is not {\"projects\": {…}, \"sittings\": {…}}" % path)
    data.setdefault("projects", {})
    data.setdefault("sittings", {})
    return data


def private(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    os.chmod(path, 0o700)


def mark(path: str, kind: str) -> None:
    """Write the marker of ``kind`` into the directory ``path``, with an
    identity of its own, so that a directory made again at the same path is
    told apart from the one lost; one already marked of ``kind`` is kept."""
    target = os.path.join(path, MARKER)
    if os.path.islink(target):
        raise Refused("%s is a symbolic link" % target)
    if marked(path, kind):
        return
    with open(target, "w", encoding="utf-8") as fh:
        fh.write("%s %s\n" % (kind, uuid.uuid4().hex))
    os.chmod(target, 0o600)


def identity(path: str) -> Optional[str]:
    """The marker's words in the directory ``path``, or None."""
    target = os.path.join(path, MARKER)
    if os.path.islink(target):
        return None
    try:
        with open(target, encoding="utf-8") as fh:
            return " ".join(fh.read().split()) or None
    except OSError:
        return None


def marked(path: str, kind: str) -> bool:
    """Whether the directory ``path`` carries the marker of ``kind``."""
    got = identity(path)
    return bool(got) and got.split()[0] == kind


def _change(env, change):
    """Read the config, change it and write it whole, under its lock."""
    path = config_path(env)
    private(os.path.dirname(path))
    with atomic.locked(path):
        data = _read(path)
        got = change(data)
        atomic.write_json(path, data)
    return got


def recorded(root: Optional[str], env) -> Optional[str]:
    """The state directory recorded for the project, standing or not."""
    if not root:
        return None
    try:
        got = _read(config_path(env))["projects"].get(project_key(root))
    except Refused:
        return None
    return got if isinstance(got, str) and os.path.isabs(got) else None


def find(root: Optional[str], env) -> Optional[str]:
    """The state directory recorded for the project, where it stands."""
    got = recorded(root, env)
    return got if got and os.path.isdir(got) else None


def is_private(path: str) -> bool:
    st = os.stat(path)
    return not (st.st_mode & 0o077) and (not hasattr(os, "getuid")
                                         or st.st_uid == os.getuid())


def _inside(path: str, root: str) -> bool:
    real, real_root = os.path.realpath(path), os.path.realpath(root)
    return real == real_root or real.startswith(real_root.rstrip(os.sep) + os.sep)


def record(root: str, directory: str, env) -> str:
    """Record ``directory`` as the project's state directory, and make it
    where it is new; one that stands is taken only where it is private."""
    if not os.path.isabs(directory):
        raise Refused("the state directory is named by an absolute path")
    real = os.path.realpath(directory)
    if _inside(real, root):
        raise Refused("the state directory %s is inside the project" % real)
    probe = real
    while not os.path.exists(probe) and os.path.dirname(probe) != probe:
        probe = os.path.dirname(probe)
    checkout = brief.in_checkout(probe)
    if checkout:
        raise Refused("the state directory %s would stand in the checkout %s"
                      % (real, checkout))
    if recorded(root, env) == real and not os.path.isdir(real):
        raise Refused("the state directory %s is recorded and is gone: it is lost, and is not "
                      "made again; restore it (tools/persist.py restore state)" % real)
    if os.path.isdir(real):
        if not is_private(real):
            raise Refused("the state directory %s stands and is not private to this account "
                          "(mode 0700, its own); name a new directory" % real)
    elif os.path.lexists(real):
        raise Refused("%s is not a directory" % real)
    else:
        private(real)
    mark(real, STATE_KIND)

    def change(data):
        data["projects"][project_key(root)] = real
    _change(env, change)
    return real


_SITTING = re.compile(r"^s(\d{12})$")
_SPELLED = re.compile(r"^/[A-Za-z0-9_.+/-]+$")


def jobs_root(env) -> str:
    home = env.get("HOME") or os.path.expanduser("~")
    return os.path.realpath(os.path.join(home, ".claude", "jobs"))


def opened_at(sid: str) -> Optional[datetime.datetime]:
    """The time a sitting's id gives, or None."""
    m = _SITTING.match(sid or "")
    if not m:
        return None
    try:
        return datetime.datetime.strptime(m.group(1), "%Y%m%d%H%M").replace(
            tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def sitting(root: Optional[str], env) -> Optional[dict]:
    """The open sitting recorded for the project, {id, scratch}, or None."""
    if not root:
        return None
    try:
        got = _read(config_path(env))["sittings"].get(project_key(root))
    except Refused:
        return None
    if isinstance(got, dict) and isinstance(got.get("scratch"), str) \
            and isinstance(got.get("id"), str):
        return got
    return None


def _scratch_ok(scratch: str, root: str, env) -> None:
    if not _SPELLED.match(scratch or "") or ".." in scratch.split("/"):
        raise Refused("the scratch is an absolute path spelled in letters, digits and _ . + -")
    if "scratchpad" in scratch.split("/"):
        raise Refused("%s is a session's scratchpad, which the harness may clear; a "
                      "sitting's scratch survives the session" % scratch)
    if _inside(scratch, root):
        raise Refused("the scratch %s is inside the project" % scratch)
    parts = os.path.relpath(os.path.realpath(scratch), jobs_root(env)).split(os.sep)
    if parts[0] in ("..", ".") or len(parts) < 3 or parts[1] != "tmp":
        raise Refused("the scratch %s is not below ~/.claude/jobs/<id>/tmp/, the root the "
                      "gates recognise that no session's end clears" % scratch)


def open_sitting(root: str, sid: str, scratch: str, env, adopt: Optional[str] = None) -> dict:
    """Record the sitting ``sid`` open with its scratch. A new sitting's
    scratch is made empty, or filled from ``adopt``, the scratch of a
    sitting under way that is carried into it. The open sitting opened
    again is a resume: its scratch must be the one recorded, and stand."""
    if opened_at(sid) is None:
        raise Refused("a sitting's id is s and twelve digits, as date -u +s%Y%m%d%H%M")
    _scratch_ok(scratch, root, env)
    held = sitting(root, env)
    if held and held.get("id") != sid:
        raise Refused("the sitting %s is still recorded open; close it first" % held["id"])
    if held and "restored" in held:
        raise Refused("the sitting %s was recorded open by a restore and is not confirmed: "
                      "confirm it (tools/state.py confirm) or close it" % sid)
    if held:
        if held.get("scratch") != scratch:
            raise Refused("the sitting %s is recorded with the scratch %s, not %s"
                          % (sid, held["scratch"], scratch))
        if not os.path.isdir(scratch):
            raise Refused("the scratch %s of the sitting %s is gone: it is lost, and is not "
                          "made again empty; restore it (tools/persist.py restore)"
                          % (scratch, sid))
        if adopt:
            raise Refused("the sitting %s is already open; nothing is carried into it" % sid)
        return held
    if os.path.lexists(scratch) and not (os.path.isdir(scratch) and not os.listdir(scratch)):
        raise Refused("%s already stands and is not an empty directory; a new sitting's "
                      "scratch is new" % scratch)
    if adopt:
        if not os.path.isdir(adopt) or os.path.islink(adopt):
            raise Refused("%s, the scratch to carry, is not a directory" % adopt)
        if os.path.isdir(scratch):
            os.rmdir(scratch)
        os.makedirs(os.path.dirname(scratch), exist_ok=True)
        shutil.copytree(adopt, scratch, symlinks=True)
    private(scratch)
    mark(scratch, SITTING_KIND)
    entry = {"id": sid, "scratch": scratch}

    def change(data):
        data["sittings"][project_key(root)] = entry
    _change(env, change)
    return entry


def adopt_record(root: str, record: dict, env) -> dict:
    """Take a project's record, as the backup copied it, into the config:
    its state directory and its open sitting, each only where the config
    records none for the project, and refused where it records another."""
    key = project_key(root)
    if not isinstance(record, dict) or record.get("key") != key:
        raise Refused("the copy's record is not of this project (%s)" % key)
    home, open_ = record.get("state"), record.get("sitting")
    if not isinstance(home, str) or not os.path.isabs(home):
        raise Refused("the copy's record names no state directory")
    if _inside(home, root):
        raise Refused("the copy's record names a state directory inside the project")
    if isinstance(open_, dict) and isinstance(open_.get("scratch"), str):
        _scratch_ok(open_["scratch"], root, env)

    def change(data):
        held = data["projects"].get(key)
        if held not in (None, home):
            raise Refused("the config already records %s for this project, not %s"
                          % (held, home))
        data["projects"][key] = home
        if isinstance(open_, dict) and isinstance(open_.get("id"), str) \
                and isinstance(open_.get("scratch"), str):
            now = data["sittings"].get(key)
            if now not in (None, open_):
                raise Refused("the config already records the sitting %s open"
                              % now.get("id"))
            data["sittings"][key] = {"id": open_["id"], "scratch": open_["scratch"],
                                     "restored": record.get("at") or "-"}
        return {"state": home, "sitting": data["sittings"].get(key)}
    return _change(env, change)


def confirm_sitting(root: str, env) -> dict:
    """Confirm a sitting a restore recorded open, so that a session resumes
    it: the speaker does so on resuming, having said its age."""
    key = project_key(root)

    def change(data):
        held = data["sittings"].get(key)
        if not isinstance(held, dict):
            raise Refused("no sitting is recorded open for this project")
        if "restored" not in held:
            raise Refused("the sitting %s needs no confirming" % held.get("id"))
        held.pop("restored")
        return held
    return _change(env, change)


def close_sitting(root: str, env) -> dict:
    key = project_key(root)

    def change(data):
        gone = data["sittings"].pop(key, None)
        if gone is None:
            raise Refused("no sitting is recorded open for this project")
        return gone
    return _change(env, change)
