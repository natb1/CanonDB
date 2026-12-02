"""persist: the backup of the durable state.

What a sitting needs to resume in a new session is kept in `$STATE`
(`hypo.state`), and `$STATE` is backed up: `$STATE` and the other sources a
config names are mirrored into a destination the config names. The config
is a file outside every repository, `<config home>/principal/persist.json`:

    {"destination": "<an absolute directory>",
     "sources": ["<an absolute directory>", {"path": "<…>", "name": "<…>"}],
     "require_mount": "<an absolute mount point>"}

`$STATE` is mirrored to `<destination>/state`, the open sitting's `$SCRATCH`
(`hypo.state.sitting`), where one is recorded, to `<destination>/scratch`,
each other source to
`<destination>/<its name>`, its name being the last part of its path where
none is given. A mirror is what `rsync -a --delete --chmod=D700,F600` would
leave: every directory and regular file of the source, the files' times
kept, nothing else; what the destination held that the source does not is
removed; directories are made 0700 and files 0600. A symbolic link is not
followed and not copied, and is counted. Where `require_mount` is given, the
backup is refused unless it is a mount point and the destination's parent
is it or under it, so that nothing is written to the disk under an absent
mount. The destination must be private to the account that runs the
backup, since it holds what the sitting's private places hold: it is
refused where it is not owned by that account, where its mode gives the
group or others any access, or where an access list it can read
(`system.posix_acl_access` or `system.posix_acl_default`) grants a named
user or group, or the group or others, anything. On success the time is written to `<destination>/LAST-BACKUP` and to
`$STATE/LAST-BACKUP`. Nothing here names a machine or a user: the config
carries the paths.
"""

from __future__ import annotations

import json
import os
import shutil
from typing import Dict, List, Tuple

from . import brief

CONFIG = "persist.json"
STATE_NAME = "state"
SCRATCH_NAME = "scratch"
LAST_BACKUP = "LAST-BACKUP"


class Refused(ValueError):
    pass


def config_path(env) -> str:
    return os.path.join(brief.config_home(env), "principal", CONFIG)


def _inside(path: str, root: str) -> bool:
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


#: the tags of a POSIX access list's entries
_ACL_USER_OBJ, _ACL_USER, _ACL_GROUP_OBJ, _ACL_GROUP, _ACL_MASK, _ACL_OTHER = \
    0x01, 0x02, 0x04, 0x08, 0x10, 0x20


def acl_grants(raw: bytes) -> List[str]:
    """What an access list, as its extended attribute holds it, grants
    beyond its owner: one word an entry."""
    out = []
    if len(raw) < 4:
        return out
    for at in range(4, len(raw) - 7, 8):
        tag = int.from_bytes(raw[at:at + 2], "little")
        perm = int.from_bytes(raw[at + 2:at + 4], "little")
        if perm and tag in (_ACL_USER, _ACL_GROUP, _ACL_GROUP_OBJ, _ACL_OTHER):
            out.append({_ACL_USER: "a named user", _ACL_GROUP: "a named group",
                        _ACL_GROUP_OBJ: "the group", _ACL_OTHER: "others"}[tag])
    return out


def private_check(path: str) -> List[str]:
    """Why ``path`` is not private to this account; empty where it is."""
    out = []
    st = os.stat(path)
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        out.append("it is not owned by this account")
    if st.st_mode & 0o077:
        out.append("its mode %o gives the group or others access" % (st.st_mode & 0o777))
    for attr in ("system.posix_acl_access", "system.posix_acl_default"):
        try:
            raw = os.getxattr(path, attr)
        except (OSError, AttributeError):
            continue
        for who in acl_grants(raw):
            out.append("its access list (%s) grants %s access" % (attr, who))
    return out


def plan(config: dict, state_dir: str, scratch: str = None) -> Tuple[str, List[Tuple[str, str]]]:
    """The destination and each (name, source) to mirror, or Refused."""
    if not isinstance(config, dict):
        raise Refused("the config is not an object")
    dest = config.get("destination")
    if not isinstance(dest, str) or not os.path.isabs(dest):
        raise Refused("the config's destination is not an absolute path")
    probe = os.path.abspath(dest)
    while not os.path.exists(probe) and os.path.dirname(probe) != probe:
        probe = os.path.dirname(probe)
    if brief.in_checkout(probe):
        raise Refused("the destination %s would stand in the checkout %s"
                      % (dest, brief.in_checkout(probe)))
    mount = config.get("require_mount")
    if mount is not None:
        if not isinstance(mount, str) or not os.path.isabs(mount):
            raise Refused("require_mount is not an absolute path")
        if not os.path.ismount(mount):
            raise Refused("%s is not mounted, and the config requires it" % mount)
        if not _inside(os.path.dirname(os.path.abspath(dest)), mount):
            raise Refused("the destination's parent %s is not under the required mount %s"
                          % (os.path.dirname(os.path.abspath(dest)), mount))
    pairs: List[Tuple[str, str]] = [(STATE_NAME, state_dir)]
    if scratch:
        pairs.append((SCRATCH_NAME, scratch))
    sources = config.get("sources", [])
    if not isinstance(sources, list):
        raise Refused("the config's sources are not a list")
    for item in sources:
        path = item.get("path") if isinstance(item, dict) else item
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(path, str) or not os.path.isabs(path):
            raise Refused("a source %r is not an absolute path" % (item,))
        name = name or os.path.basename(os.path.normpath(path))
        pairs.append((name, path))
    seen: Dict[str, str] = {}
    for name, path in pairs:
        if not name or name in (".", "..") or os.sep in name or name == LAST_BACKUP:
            raise Refused("a source's name %r cannot stand in the destination" % name)
        if name in seen:
            raise Refused("two sources are named %s" % name)
        seen[name] = path
        if not os.path.isdir(path):
            raise Refused("the source %s is not a directory" % path)
        if _inside(dest, path) or _inside(path, dest):
            raise Refused("the source %s and the destination %s overlap" % (path, dest))
    return dest, pairs


def _private_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    os.chmod(path, 0o700)


def mirror(src: str, dst: str) -> Dict[str, int]:
    """Make ``dst`` a mirror of ``src``; the counts of what was done."""
    counts = {"copied": 0, "kept": 0, "removed": 0, "links": 0}
    _private_dir(dst)
    for here, dirs, files in os.walk(src):
        rel = os.path.relpath(here, src)
        there = dst if rel == "." else os.path.join(dst, rel)
        _private_dir(there)
        wanted = set()
        for name in list(dirs):
            if os.path.islink(os.path.join(here, name)):
                dirs.remove(name)
                counts["links"] += 1
            else:
                wanted.add(name)
        for name in files:
            source = os.path.join(here, name)
            if os.path.islink(source) or not os.path.isfile(source):
                counts["links"] += 1
                continue
            wanted.add(name)
            target = os.path.join(there, name)
            st = os.stat(source)
            if os.path.isdir(target) and not os.path.islink(target):
                shutil.rmtree(target)
            try:
                tt = os.lstat(target)
                same = (not os.path.islink(target) and tt.st_size == st.st_size
                        and int(tt.st_mtime) == int(st.st_mtime))
            except FileNotFoundError:
                same = False
            if same:
                counts["kept"] += 1
            else:
                if os.path.lexists(target):
                    os.remove(target)
                shutil.copyfile(source, target)
                os.utime(target, (st.st_atime, st.st_mtime))
                counts["copied"] += 1
            os.chmod(target, 0o600)
        for name in os.listdir(there):
            if name in wanted:
                continue
            gone = os.path.join(there, name)
            if os.path.isdir(gone) and not os.path.islink(gone):
                shutil.rmtree(gone)
            else:
                os.remove(gone)
            counts["removed"] += 1
    return counts


def stamp(path: str, at: str) -> None:
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(at + "\n")
    os.chmod(path + ".tmp", 0o600)
    os.replace(path + ".tmp", path)


def backup(config: dict, state_dir: str, at: str, scratch: str = None) -> List[str]:
    """Mirror every source; write LAST-BACKUP. Returns a line a source."""
    dest, pairs = plan(config, state_dir, scratch)
    if not os.path.isdir(dest):
        _private_dir(dest)
    found = private_check(dest)
    if found:
        raise Refused("the destination %s is not private to this account: %s"
                      % (dest, "; ".join(found)))
    said = []
    for name, src in pairs:
        c = mirror(src, os.path.join(dest, name))
        said.append("%s: %d copied, %d unchanged, %d removed%s" % (
            name, c["copied"], c["kept"], c["removed"],
            ", %d link(s) or special file(s) not copied" % c["links"] if c["links"] else ""))
    stamp(os.path.join(dest, LAST_BACKUP), at)
    stamp(os.path.join(state_dir, LAST_BACKUP), at)
    return said


def load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise Refused("no backup is configured: %s is missing" % path)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
