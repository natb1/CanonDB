"""state: where a project's durable state directory, `$STATE`, is found.

`$SCRATCH` is a session's own and goes with it; what a sitting needs to
resume in a new session is kept in `$STATE` instead, a directory that
outlives every session and is backed up (`tools/persist.py`). Where it is
for a project is recorded in a small config file outside every repository,
`<config home>/principal/state.json`, the config home being
`$CLAUDE_CONFIG_DIR` where set and `~/.claude` otherwise:

    {"projects": {"<the project's root, as a real path>": "<the state directory>"}}

The project is the one `hypo.brief.project_root` finds, the nearest of
`CLAUDE_PROJECT_DIR`, the cwd and its ancestors that holds
`.principal/notebook.json`. A state directory is an absolute path outside
every checkout and outside the project; it is made with private modes.
Nothing here names a machine or a user: the config carries the paths.
"""

from __future__ import annotations

import json
import os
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
        return {"projects": {}}
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("projects", {}), dict):
        raise Refused("%s is not {\"projects\": {root: directory}}" % path)
    data.setdefault("projects", {})
    return data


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
    private(os.path.dirname(path))
    private(real)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.chmod(path + ".tmp", 0o600)
    os.replace(path + ".tmp", path)
    return real
