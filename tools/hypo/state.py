"""state: where a project's durable state directory, `$STATE`, is found.

`$SCRATCH` is a session's own and goes with it; what a sitting needs to
resume in a new session is kept in `$STATE` instead, a directory that
outlives every session and is backed up (`tools/persist.py`). Where it is
for a project is recorded in a small config file outside every repository,
`<config home>/principal/state.json`, the config home being
`$CLAUDE_CONFIG_DIR` where set and `~/.claude` otherwise:

    {"projects": {"<the project's root, as a real path>": "<the state directory>"},
     "sittings": {"<the project's root>": {"id": "<the sitting's id>",
                                         "scratch": "<the sitting's $SCRATCH>"}}}

Beside `$STATE` it records the open sitting's `$SCRATCH` and id, written
when the sitting opens and taken off when it closes, so that a session
resuming the sitting finds its scratch again. A sitting's scratch is a
directory that survives the session: no part of its path is named
`scratchpad`, the name of the session's own scratchpad, which the harness
may clear.

The project is the one `hypo.brief.project_root` finds, the nearest of
`CLAUDE_PROJECT_DIR`, the cwd and its ancestors that holds
`.principal/notebook.json`. A state directory is an absolute path outside
every checkout and outside the project; it is made with private modes.
Nothing here names a machine or a user: the config carries the paths.
"""

from __future__ import annotations

import json
import os
import re
from typing import Dict, Optional

from . import brief

CONFIG = "state.json"
#: the file in `$STATE` a successful backup writes its time to
LAST_BACKUP = "LAST-BACKUP"


class Refused(ValueError):
    pass


def config_path(env) -> str:
    return os.path.join(brief.config_home(env), "principal", CONFIG)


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
        raise Refused("%s is not {\"projects\": {root: directory}, \"sittings\": {…}}" % path)
    data.setdefault("projects", {})
    data.setdefault("sittings", {})
    return data


def _write(path: str, data: dict) -> None:
    private(os.path.dirname(path))
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.chmod(path + ".tmp", 0o600)
    os.replace(path + ".tmp", path)


_SITTING = re.compile(r"^s\d{12}$")
_SPELLED = re.compile(r"^/[A-Za-z0-9_.+/-]+$")


def sitting(root: Optional[str], env) -> Optional[dict]:
    """The open sitting recorded for the project, {id, scratch}, or None."""
    if not root:
        return None
    try:
        got = _read(config_path(env))["sittings"].get(os.path.realpath(root))
    except Refused:
        return None
    if isinstance(got, dict) and isinstance(got.get("scratch"), str) \
            and isinstance(got.get("id"), str):
        return got
    return None


def open_sitting(root: str, sid: str, scratch: str, env) -> dict:
    """Record the sitting ``sid`` open with its scratch, refusing a scratch
    the harness may clear or that stands in the project."""
    if not _SITTING.match(sid or ""):
        raise Refused("a sitting's id is s and twelve digits, as date -u +s%Y%m%d%H%M")
    if not _SPELLED.match(scratch or "") or ".." in scratch.split("/"):
        raise Refused("the scratch is an absolute path spelled in letters, digits and _ . + -")
    if "scratchpad" in scratch.split("/"):
        raise Refused("%s is a session's scratchpad, which the harness may clear; a "
                      "sitting's scratch survives the session" % scratch)
    real_root = os.path.realpath(root)
    real = os.path.realpath(scratch)
    if real == real_root or real.startswith(real_root.rstrip(os.sep) + os.sep):
        raise Refused("the scratch %s is inside the project" % scratch)
    path = config_path(env)
    data = _read(path)
    held = data["sittings"].get(real_root)
    if isinstance(held, dict) and held.get("id") not in (None, sid):
        raise Refused("the sitting %s is still recorded open; close it first"
                      % held.get("id"))
    entry = {"id": sid, "scratch": scratch}
    data["sittings"][real_root] = entry
    _write(path, data)
    return entry


def close_sitting(root: str, env) -> Optional[dict]:
    path = config_path(env)
    data = _read(path)
    gone = data["sittings"].pop(os.path.realpath(root), None)
    if gone is None:
        raise Refused("no sitting is recorded open for this project")
    _write(path, data)
    return gone


def find(root: Optional[str], env) -> Optional[str]:
    """The state directory recorded for the project at ``root``, or None."""
    if not root:
        return None
    try:
        got = _read(config_path(env))["projects"].get(os.path.realpath(root))
    except Refused:
        return None
    return got if isinstance(got, str) and os.path.isabs(got) else None


def private(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    os.chmod(path, 0o700)


def record(root: str, directory: str, env) -> str:
    """Record ``directory`` as the project's state directory, and make it."""
    if not os.path.isabs(directory):
        raise Refused("the state directory is named by an absolute path")
    real = os.path.realpath(directory)
    real_root = os.path.realpath(root)
    if real == real_root or real.startswith(real_root.rstrip(os.sep) + os.sep):
        raise Refused("the state directory %s is inside the project" % real)
    checkout = brief.in_checkout(real if os.path.exists(real) else os.path.dirname(real))
    if checkout:
        raise Refused("the state directory %s would stand in the checkout %s"
                      % (real, checkout))
    path = config_path(env)
    data = _read(path)
    data["projects"][real_root] = real
    private(real)
    _write(path, data)
    return real
