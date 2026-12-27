"""state: where a project's durable state directory, `$STATE`, and its open
sitting's `$SCRATCH` are found.

What a sitting needs to resume in a new session is never only in that
session's context: the work in hand and the record of the timed jobs are
kept in `$STATE`, a directory that outlives every session and is backed up
(`tools/persist.py`), and the sitting's own files in its `$SCRATCH`, which
outlives the session too, from the sitting's opening to its close. Where
both are is recorded in a small config file outside every repository,
`<config home>/principal/state.json`, the config home being
`$CLAUDE_CONFIG_DIR` where set and `~/.claude` otherwise, or
`$PRINCIPAL_CONFIG_DIR/state.json` where that is set and honoured (`principal`,
`hypo.confdir`; then nothing of the default config is shared, `shared`):

    {"projects": {"<project>": "<the state directory>"},
     "sittings": {"<project>": {"id": "<the sitting's id>",
                                "scratch": "<the sitting's $SCRATCH>"}}}

The project is named by the notebook its `.principal/notebook.json` names
and the project that file gives (`notebook:<artifact>#<project>`), so that
every checkout and worktree of one project finds the same state and the
same open sitting; a project whose file names no artifact is named by its
root's real path. The project's root is the one `hypo.brief.project_root`
finds.

Where the account has a location that is itself backed up, the config may
name it as the served root, and the primary data is served from there with
nothing copied (`tools/persist.py` copies neither):

    {"served_root": "<an absolute directory>",
     "require_mount": "<a mount point at or above it>"}

`$STATE` is then `<served root>/state/<the project's name>` where none is
named, and a sitting's scratch `<served root>/sittings/<the sitting's id>`.
The served root is private to the account, as `private_check` reads it
(its owner, its mode, an access list it can read), outside every checkout,
`~/.claude` and the config home; where `require_mount` is given, nothing of
`$STATE` or `$SCRATCH` is read or written while it is not mounted
(`served_down`), so that nothing lands on the disk beneath an absent mount.

A state directory is an absolute path outside every checkout and outside
the project, made 0700 where it is new; one that stands already is taken
only where it is private to this account. A recorded directory that is gone
is lost: it is never made again here, and `tools/persist.py restore` copies
it back. A sitting's scratch is a directory below `~/.claude/jobs/<id>/tmp/`,
`~` by `HOME` as the gates read it, the one root the gates recognise that no
session's end clears, or, where a served root is set, below its `sittings/`,
which the gates recognise too; never a session's scratchpad. The config is changed
under an exclusive lock and written whole (`hypo.atomic`). Nothing here
names a machine or a user: the config carries the paths.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import filecmp
import shutil
import uuid
from typing import Dict, List, Optional

from . import atomic, brief, regular

CONFIG = "state.json"
#: the file in `$STATE` a successful backup writes its time to
LAST_BACKUP = "LAST-BACKUP"
#: the marker this tool writes in `$STATE` and in a sitting's scratch, so
#: that one made again by anything else after a loss is told apart
MARKER = ".principal-dir"
STATE_KIND = "state"
SITTING_KIND = "sitting"
#: the directories of a served root: each project's `$STATE`, and each
#: sitting's `$SCRATCH`
SERVED_STATE = "state"
SERVED_SITTINGS = "sittings"


class Refused(ValueError):
    pass


def principal(env) -> str:
    """The plugin's state config directory (`hypo.confdir`), or Refused
    saying why `PRINCIPAL_CONFIG_DIR` is not honoured: never the default
    after a refusal."""
    try:
        return brief.principal_dir(env)
    except ValueError as exc:
        raise Refused(str(exc))


def config_path(env) -> str:
    return os.path.join(principal(env), CONFIG)


def shared(path: str, env) -> Optional[str]:
    """With `PRINCIPAL_CONFIG_DIR` set, the place of the default config that
    ``path`` is in, above or equal to: its `principal/`, its served root's
    `state/` and `sittings/`, each `$STATE` it records; None where none, and
    always None where the variable is unset. The default config is read for
    this refusal alone; where it stands and cannot be read, every path is
    refused, since what it names cannot be told."""
    from . import confdir
    if not confdir.moved(env) or not isinstance(path, str) or not os.path.isabs(path):
        return None
    try:                                     # build10 J3: the variable naming the default itself moves nothing
        if confdir.is_default(confdir.config_dir(env, real=True), env):
            return None
    except ValueError:
        pass
    base = confdir.default_dir(env, real=True)
    places = [base]
    try:
        data = _read(os.path.join(base, CONFIG))
    except Refused:
        return "the default state config %s, which cannot be read" % os.path.join(base, CONFIG)
    root = data.get("served_root")
    if isinstance(root, str) and os.path.isabs(root):
        places += [os.path.join(root, SERVED_STATE), os.path.join(root, SERVED_SITTINGS)]
    places += [p for p in data["projects"].values() if isinstance(p, str) and os.path.isabs(p)]
    for place in places:
        for a, b in ((os.path.normpath(path), os.path.normpath(place)),
                     (os.path.realpath(path), os.path.realpath(place))):
            if a == b or a.startswith(b.rstrip(os.sep) + os.sep) \
                    or b.startswith(a.rstrip(os.sep) + os.sep):
                return place
    return None


def unshared(path: str, env, what: str) -> None:
    """Refused where ``path`` is `shared` with the default config."""
    place = shared(path, env)
    if place:
        raise Refused("%s %s is in, above or at %s, a place of the default state config; "
                      "with PRINCIPAL_CONFIG_DIR set nothing of it is shared" % (what, path, place))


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
    `<served root>/state/<the project's name>` where a served root is set,
    `<config home>/principal/state/<the project's name>` otherwise."""
    got = served_or_none(env)
    if got:
        return os.path.join(got["root"], SERVED_STATE, project_name(root))
    return os.path.join(principal(env), "state", project_name(root))


def _read(path: str) -> Dict[str, object]:
    """The state config, read as a store is (`hypo.regular`): only where it
    is a regular file, never blocking on what stands in its place."""
    try:
        text = regular.read_text(path)
        if text is None:
            return {"projects": {}, "sittings": {}}
        data = json.loads(text)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("projects", {}), dict) \
            or not isinstance(data.get("sittings", {}), dict):
        raise Refused("%s is not {\"projects\": {…}, \"sittings\": {…}}" % path)
    for key in ("served_root", "require_mount"):
        if key in data and not (isinstance(data[key], str) and os.path.isabs(data[key])):
            raise Refused("%s: %s is not an absolute path" % (path, key))
    if "require_mount" in data and "served_root" not in data:
        raise Refused("%s: require_mount is given with no served_root" % path)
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


def lost(found: str) -> str:
    """What to do about the recorded state directory ``found``, which is
    gone: where the store holds its files as rows, only the directory is
    lost, and `persist.py restore state` would refuse; else, or where that
    cannot be told, the copy is the way back."""
    from . import persist, record as flag
    try:
        kept = persist.kept_files(persist.STATE_NAME, found)
    except flag.RecordFault:
        kept = {}
    head = "the state directory %s is recorded and is gone: " % found
    if not kept:
        return head + ("it is lost, and is not made again empty; restore it (tools/persist.py "
                       "restore)")
    left = sorted(set(persist.CLASS_FILES) - set(kept))
    return head + persist.make_again(kept) + (
        "; first, for what was left on files (%s), tools/persist.py restore state, which refuses "
        "where the copy holds none of it" % ", ".join(left) if left else "")


def where(root: Optional[str], env) -> str:
    """The project's `$STATE`, as `tools/state.py where` prints it: Refused
    where no project is found, where a served root is set and is down
    (`guard`), where none is recorded, and where the one recorded is gone,
    which is lost and is never made again here. Every tool that finds
    `$STATE` for itself, `tools/board.py` among them, finds it by this."""
    if not root:
        raise Refused("no project here names a notebook")
    guard(env)
    found = recorded(root, env)
    if found and not os.path.isdir(found):
        raise Refused(lost(found))
    if not found:
        raise Refused("no state directory is recorded for %s in %s; set one with "
                      "tools/state.py set" % (root, config_path(env)))
    unshared(found, env, "the state directory")
    return found


#: the filesystems a lock taken with `flock` is not safe on, by the names
#: Linux's mount table and macOS's `mount` give them
NETWORK_FS = ("nfs", "nfs4", "cifs", "smb", "smb2", "smb3", "smbfs", "afpfs", "webdav",
              "davfs", "fuse.sshfs", "sshfs", "9p", "ceph", "glusterfs", "fuse.glusterfs",
              "lustre", "afs", "ncpfs", "fuse.rclone", "osxfuse", "macfuse")


def _mount_rows() -> List[tuple]:
    """Each mount as (its mount point, its filesystem's type): from
    `/proc/self/mounts` where it stands, else from `mount`'s output."""
    rows = []
    try:
        with open("/proc/self/mounts", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 3:
                    rows.append((parts[1].replace("\\040", " "), parts[2]))
        return rows
    except OSError:
        pass
    import subprocess
    try:
        out = subprocess.run(["mount"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return rows
    for line in out.splitlines():
        m = re.match(r".* on (.+) \(([^,)]+)", line)
        if m:
            rows.append((m.group(1), m.group(2).strip()))
    return rows


def filesystem(path: str) -> Optional[str]:
    """The type of the filesystem ``path`` stands on, by the deepest mount
    point at or above it; None where it cannot be told."""
    real = os.path.realpath(path)
    best, kind = "", None
    for point, fstype in _mount_rows():
        if _inside(real, point) and len(point) >= len(best):
            best, kind = point, fstype
    return kind


def on_network(path: str) -> Optional[str]:
    """The filesystem's type where ``path`` stands on a network filesystem,
    on which the board's lock is not safe; None otherwise, and where it
    cannot be told."""
    kind = filesystem(path)
    return kind if kind and (kind.lower() in NETWORK_FS or kind.lower().startswith("nfs")
                             or kind.lower().startswith("smb")) else None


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


def is_private(path: str) -> bool:
    st = os.stat(path)
    return not (st.st_mode & 0o077) and (not hasattr(os, "getuid")
                                         or st.st_uid == os.getuid())


def _inside(path: str, root: str) -> bool:
    real, real_root = os.path.realpath(path), os.path.realpath(root)
    return real == real_root or real.startswith(real_root.rstrip(os.sep) + os.sep)


def served(env) -> Optional[dict]:
    """The served root the config records, ``{"root", "require_mount"}``,
    or None where none is; Refused where the config cannot be read."""
    data = _read(config_path(env))
    if "served_root" not in data:
        return None
    unshared(data["served_root"], env, "the served root")
    return {"root": data["served_root"], "require_mount": data.get("require_mount")}


def served_or_none(env) -> Optional[dict]:
    """`served`, None where the config cannot be read: what reads the
    config cannot then tell a served root, and the tool that writes it
    refuses on its own."""
    try:
        return served(env)
    except Refused:
        return None


def served_down(got: Optional[dict]) -> Optional[str]:
    """Why the served root ``got`` cannot be read or written now: its
    required mount is not mounted, it is not at or under that mount, or it
    does not stand; None where it can, and where no served root is set."""
    if not got:
        return None
    root, mount = got["root"], got.get("require_mount")
    if mount:
        if not os.path.ismount(mount):
            return ("the served root %s requires the mount %s, which is not mounted: nothing "
                    "of $STATE or $SCRATCH is read or written, so that nothing lands on the "
                    "disk beneath it" % (root, mount))
        if not _inside(root, mount):
            return "the served root %s is not at or under its required mount %s" % (root, mount)
    if os.path.islink(root) or not os.path.isdir(root):
        return "the served root %s does not stand" % root
    return None


def guard(env) -> Optional[dict]:
    """The served root where one is set and can be read and written, None
    where none is set; Refused where it is down (`served_down`), and where
    the state config stands and cannot be read, since a served root it may
    name cannot then be told: nothing is made before that refusal."""
    got = served(env)
    why = served_down(got)
    if why:
        raise Refused(why)
    return got


def under_served(path: str, got: Optional[dict], part: str = SERVED_SITTINGS) -> bool:
    """Whether ``path`` stands below `<served root>/<part>/`."""
    if not got or not isinstance(path, str) or not os.path.isabs(path):
        return False
    base = os.path.join(got["root"], part)
    for there, top in ((os.path.normpath(path), os.path.normpath(base)),
                       (os.path.realpath(path), os.path.realpath(base))):
        if there.startswith(top.rstrip(os.sep) + os.sep):
            return True
    return False


def in_served(path: str, got: Optional[dict]) -> bool:
    """Whether ``path`` is the served root or stands under it."""
    if not got or not isinstance(path, str) or not os.path.isabs(path):
        return False
    there, top = os.path.normpath(path), os.path.normpath(got["root"])
    return _inside(path, got["root"]) or there == top \
        or there.startswith(top.rstrip(os.sep) + os.sep)


def _private_parent(path: str) -> None:
    """Make the directory above ``path`` with private modes, as a served
    root's `state/` and `sittings/` are."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    os.chmod(parent, 0o700)


def serve(directory: str, mount: Optional[str], env, project: Optional[str] = None) -> dict:
    """Record ``directory`` as the served root, with ``mount`` the mount
    point it requires, or none. It is an absolute path spelled in letters,
    digits and `_ . + -`, with no part named `.claude` or `.principal`,
    outside every checkout, the project, `~/.claude` and the config home, at
    or under ``mount`` where that is given and mounted; made private where
    it is new, and taken where it stands only where it is private."""
    if not isinstance(directory, str) or not _SPELLED.match(directory) \
            or ".." in directory.split("/"):
        raise Refused("the served root is an absolute path spelled in letters, digits and "
                      "_ . + -")
    if any(p in (".claude", ".principal") for p in directory.split("/")):
        raise Refused("the served root %s holds a part named .claude or .principal, which the "
                      "gates refuse" % directory)
    if mount is not None:
        if not isinstance(mount, str) or not os.path.isabs(mount):
            raise Refused("the required mount is named by an absolute path")
        if not os.path.ismount(mount):
            raise Refused("%s is not mounted; the served root is set only while it is" % mount)
        if not _inside(directory, mount):
            raise Refused("the served root %s is not at or under the required mount %s"
                          % (directory, mount))
    real = os.path.realpath(directory)
    unshared(real, env, "the served root")
    home = env.get("HOME") or os.path.expanduser("~")
    for kept in (os.path.realpath(os.path.join(home, ".claude")), brief.config_home(env),
                 principal(env)) \
            + ((os.path.realpath(project),) if project else ()):
        if _inside(real, kept) or _inside(kept, real):
            raise Refused("the served root %s is in or above %s" % (real, kept))
    probe = real
    while not os.path.exists(probe) and os.path.dirname(probe) != probe:
        probe = os.path.dirname(probe)
    checkout = brief.in_checkout(probe)
    if checkout:
        raise Refused("the served root %s would stand in the checkout %s" % (real, checkout))
    if os.path.islink(directory) or (os.path.lexists(real) and not os.path.isdir(real)):
        raise Refused("%s is not a directory" % real)
    probe = real
    while not os.path.exists(probe) and os.path.dirname(probe) != probe:
        probe = os.path.dirname(probe)
    network = on_network(probe)
    if network:
        raise Refused("the served root %s stands on a network filesystem (%s), on which the "
                      "lock every write of the board and the work in hand takes is not safe"
                      % (real, network))
    if not os.path.isdir(real):
        private(real)
    found = private_check(real)
    if found:
        raise Refused("the served root %s is not private to this account: %s"
                      % (real, "; ".join(found)))
    entry = {"root": real, "require_mount": mount}

    def change(data):
        old = data.get("served_root")
        if old is not None and os.path.realpath(old) != real:
            why = _held_under(data, old)
            if why:
                raise Refused(why)
        data["served_root"] = real
        if mount is None:
            data.pop("require_mount", None)
        else:
            data["require_mount"] = mount
    _change(env, change)
    return entry


def _held_under(data: dict, root: str) -> Optional[str]:
    """Why the served root ``root`` cannot be taken off the config, or
    replaced in it, now: a sitting recorded open with its scratch under it,
    which the gates would then no longer recognise; or, while it is down, a
    `$STATE` recorded under it, which would then read as lost and be
    restored beneath the absent mount. None where it can."""
    got = {"root": root, "require_mount": data.get("require_mount")}
    for held in data["sittings"].values():
        if isinstance(held, dict) and in_served(held.get("scratch"), got):
            return ("the sitting %s is recorded open with its scratch under the served root "
                    "%s; close it first" % (held.get("id"), root))
    why = served_down(got)
    if why:
        for home in data["projects"].values():
            if in_served(home, got):
                return ("the state directory %s is recorded under the served root, and %s; "
                        "mount it first" % (home, why))
    return None


def unserve(env) -> str:
    """Take the served root off the config; refused where `_held_under`
    says. The state directories recorded under it stay where they are."""
    def change(data):
        root = data.get("served_root")
        if root is None:
            raise Refused("no served root is set")
        why = _held_under(data, root)
        if why:
            raise Refused(why)
        data.pop("served_root", None)
        data.pop("require_mount", None)
        return root
    return _change(env, change)


def leave(confirm: str, env) -> List[str]:
    """Leave a served root whose required mount will not return: take the
    root off the config, with every `$STATE` recorded under it and every
    sitting recorded open with its scratch under it, at the principal's
    word, ``confirm`` naming the root as the config records it. Nothing on
    disk is read under it or removed. Refused where no root is set, where
    ``confirm`` is not that root, and where the root is up (`unserve` is
    the way then). Returns a line for each thing taken off the record."""
    def change(data):
        root = data.get("served_root")
        if root is None:
            raise Refused("no served root is set")
        if not isinstance(confirm, str) or os.path.normpath(confirm) != os.path.normpath(root):
            raise Refused("leave takes --confirm <the served root>, %s, as the config records "
                          "it" % root)
        got = {"root": root, "require_mount": data.get("require_mount")}
        if not served_down(got):
            raise Refused("the served root %s is up: leave it with tools/state.py unserve"
                          % root)
        said = []
        for key in sorted(data["projects"]):
            home = data["projects"][key]
            if in_served(home, got):
                del data["projects"][key]
                said.append("off the record: the state directory %s of %s" % (home, key))
        for key in sorted(data["sittings"]):
            held = data["sittings"][key]
            if isinstance(held, dict) and in_served(held.get("scratch"), got):
                del data["sittings"][key]
                said.append("off the record: the sitting %s of %s, its scratch %s"
                            % (held.get("id"), key, held.get("scratch")))
        data.pop("served_root", None)
        data.pop("require_mount", None)
        said.append("off the record: the served root %s%s" % (
            root, ", requiring the mount %s" % got["require_mount"]
            if got["require_mount"] else ""))
        return said
    return _change(env, change)


def record(root: str, directory: str, env) -> str:
    """Record ``directory`` as the project's state directory, and make it
    where it is new; one that stands is taken only where it is private."""
    if not os.path.isabs(directory):
        raise Refused("the state directory is named by an absolute path")
    got = guard(env)
    real = os.path.realpath(directory)
    unshared(real, env, "the state directory")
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
        if in_served(real, got):
            _private_parent(real)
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
    unshared(scratch, env, "the scratch")
    if under_served(scratch, served_or_none(env)):
        probe = os.path.realpath(scratch)
        while not os.path.exists(probe) and os.path.dirname(probe) != probe:
            probe = os.path.dirname(probe)
        checkout = brief.in_checkout(probe)
        if checkout:
            raise Refused("the scratch %s would stand in the checkout %s" % (scratch, checkout))
        return
    parts = os.path.relpath(os.path.realpath(scratch), jobs_root(env)).split(os.sep)
    if parts[0] in ("..", ".") or len(parts) < 3 or parts[1] != "tmp":
        raise Refused("the scratch %s is not below ~/.claude/jobs/<id>/tmp/, nor below a "
                      "served root's sittings/, the roots the gates recognise that no "
                      "session's end clears" % scratch)


def open_sitting(root: str, sid: str, scratch: Optional[str], env,
                 adopt: Optional[str] = None) -> dict:
    """Record the sitting ``sid`` open with its scratch. A new sitting's
    scratch is made empty, or filled from ``adopt``, the scratch of a
    sitting under way that is carried into it. The open sitting opened
    again is a resume: its scratch must be the one recorded, and stand.
    Where a served root is set, a new sitting's scratch is
    `<served root>/sittings/<sid>`, and ``scratch`` may be left out."""
    if opened_at(sid) is None:
        raise Refused("a sitting's id is s and twelve digits, as date -u +s%Y%m%d%H%M")
    got = guard(env)
    held = sitting(root, env)
    if scratch is None:
        if held and held.get("id") == sid:
            scratch = held["scratch"]
        elif got:
            scratch = os.path.join(got["root"], SERVED_SITTINGS, sid)
        else:
            raise Refused("name the sitting's scratch: no served root is set")
    elif got and not (held and held.get("id") == sid):
        want = os.path.join(got["root"], SERVED_SITTINGS, sid)
        if os.path.normpath(scratch) != os.path.normpath(want):
            raise Refused("a served root is set, so a new sitting's scratch is %s, not %s"
                          % (want, scratch))
    _scratch_ok(scratch, root, env)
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
        if under_served(scratch, got):
            _private_parent(scratch)
        os.makedirs(os.path.dirname(scratch), exist_ok=True)
        shutil.copytree(adopt, scratch, symlinks=True)
    elif under_served(scratch, got):
        _private_parent(scratch)
    private(scratch)
    mark(scratch, SITTING_KIND)
    entry = {"id": sid, "scratch": scratch}
    if adopt:
        # what the scratch was carried from, so that what stands in it is known
        # to be another sitting's (`hypo.progress.adopt` refuses it)
        entry["adopted"] = os.path.realpath(adopt)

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
    unshared(home, env, "the state directory")               # build10 J1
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


def _differs(src: str, copy: str) -> Optional[str]:
    """What of ``src`` its copy ``copy`` does not hold as it is: a
    directory, a file and its bytes, a symbolic link and where it points;
    None where every one is the same."""
    def entries(top):
        out = {}
        for here, dirs, files in os.walk(top):
            for name in dirs + files:
                full = os.path.join(here, name)
                rel = os.path.relpath(full, top)
                if os.path.islink(full):
                    out[rel] = ("link", os.readlink(full))
                elif os.path.isdir(full):
                    out[rel] = ("dir", None)
                elif os.path.isfile(full):
                    out[rel] = ("file", None)
                else:
                    out[rel] = ("special", None)
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
        return out
    a, b = entries(src), entries(copy)
    if set(a) != set(b):
        return "%d entr(y/ies) differ" % len(set(a) ^ set(b))
    for rel, (kind, where) in sorted(a.items()):
        if b[rel] != (kind, where):
            return "%s differs" % rel
        if kind == "file" and not filecmp.cmp(os.path.join(src, rel), os.path.join(copy, rel),
                                              shallow=False):
            return "%s differs" % rel
    return None


def journal_path(root: str, env) -> str:
    """Where a move of the project's state into the served root records
    what it moves until it is done: beside the state config."""
    return os.path.join(os.path.dirname(config_path(env)), "move-%s.json" % project_name(root))


def read_journal(path: str) -> List[dict]:
    """The record of a move at ``path``: [] where none stands; Refused where
    it stands and cannot be read as a list of moves."""
    return _read_journal(path)


def _read_journal(path: str) -> List[dict]:
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise Refused("the record of a move, %s, cannot be read: %s" % (path, exc))
    if not isinstance(got, list) or not all(
            isinstance(e, dict) and e.get("what") in ("state", "scratch")
            and all(isinstance(e.get(k), str) and os.path.isabs(e[k])
                    for k in ("src", "target")) for e in got):
        raise Refused("the record of a move, %s, is not a list of moves" % path)
    return got


def _names(root: str, env, what: str) -> Optional[str]:
    """What the config now records for the project: its `$STATE`, or the
    open sitting's scratch."""
    if what == "state":
        return recorded(root, env)
    held = sitting(root, env)
    return held.get("scratch") if held else None


def _not_placed(src: str, target: str) -> Optional[str]:
    """Why ``src`` is not proved a copy of ``target``, placed by a move:
    ``target`` does not stand, the two do not carry the same marker, or
    ``src`` holds an entry that ``target`` lacks or holds otherwise; None
    where it is proved."""
    if os.path.islink(target) or not os.path.isdir(target):
        return "%s, where it was placed, does not stand" % target
    mine, theirs = identity(src), identity(target)
    if not mine or mine != theirs:
        return "%s and %s do not carry the same marker" % (src, target)
    for here, dirs, files in os.walk(src):
        for name in dirs + files:
            full = os.path.join(here, name)
            rel = os.path.relpath(full, src)
            other = os.path.join(target, rel)
            if os.path.islink(full):
                if not os.path.islink(other) or os.readlink(other) != os.readlink(full):
                    return "%s holds %s, which %s lacks" % (src, rel, target)
            elif os.path.isdir(full):
                if os.path.islink(other) or not os.path.isdir(other):
                    return "%s holds %s, which %s lacks" % (src, rel, target)
            elif os.path.islink(other) or not os.path.isfile(other) \
                    or not filecmp.cmp(full, other, shallow=False):
                return "%s holds %s, which %s lacks or holds otherwise" % (src, rel, target)
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
    return None


def _keep_journal(jpath: str, journal: List[dict]) -> None:
    """Keep the move's record while an old directory it names stands, and
    take it off once none does."""
    left = [e for e in journal if os.path.lexists(e["src"])]
    if left:
        atomic.write_json(jpath, left)
    elif os.path.lexists(jpath):
        os.remove(jpath)


def move_in(root: str, env) -> List[str]:
    """Move the project's recorded `$STATE`, and its open sitting's
    `$SCRATCH`, into the served root, all or nothing, under one lock held
    for the whole move: each is copied to a temporary sibling of its place
    there, the copy read against it, the copy renamed into place, the
    record changed to name it, and only then the old removed. What it moves
    is written first to a record of the move beside the state config
    (`journal_path`), taken off once the old is removed. A move cut off at
    any point is finished by running it again: a temporary left is removed
    and made again; a place that stands as a whole copy of what is to move
    is taken as placed; an old directory that the record no longer names,
    the move's record naming it, is removed. Never removed is a directory
    the record names. Refused where no served root is set or it is down or
    not private, where a place there stands and is not a whole copy of what
    is to move, where a directory to move is lost or carries no marker of
    its tool, where the open sitting was recorded by a restore and is
    not confirmed, and where the project's board, in `$STATE` or in the
    store by the record (`hypo.board.load`), bars it
    (`hypo.board.unfinished`): a coordinator's lease standing; a job
    claimed, where `$STATE` moves; a job queued, claimed or waiting, where
    the open sitting's `$SCRATCH` moves.
    Returns a line for each thing done."""
    got = guard(env)
    if not got:
        raise Refused("no served root is set (tools/state.py serve)")
    found = private_check(got["root"])
    if found:
        raise Refused("the served root %s is not private to this account: %s"
                      % (got["root"], "; ".join(found)))
    checkout = brief.in_checkout(os.path.realpath(got["root"]))
    if checkout:
        raise Refused("the served root %s stands in the checkout %s: nothing private is moved "
                      "there" % (got["root"], checkout))
    # the board, read below, is where the record is (`hypo.record`): where that
    # cannot be told the move stops here (RecordFault), nothing yet removed
    from . import record as place
    place.which()
    private(os.path.dirname(config_path(env)))
    jpath = journal_path(root, env)
    with atomic.locked(jpath):
        return _move_locked(root, env, got, jpath)


def _move_locked(root: str, env, got: dict, jpath: str) -> List[str]:
    said = []
    # a move cut off after its record changed: an old directory it names
    # goes now, only where it is proved a copy of the one placed
    journal = _read_journal(jpath)
    for e in journal:
        names = _names(root, env, e["what"])
        if not os.path.lexists(e["src"]) or in_served(e["src"], got) or names == e["src"]:
            continue
        if names not in (e["target"], None):
            raise Refused("the move's record names %s, moved to %s, and the config now "
                          "records %s: %s and %s are left as they stand; the principal reads "
                          "them" % (e["src"], e["target"], names, e["src"], e["target"]))
        why = _not_placed(e["src"], e["target"])
        if why:
            raise Refused("%s, left by a move cut off, is not removed: %s. Both %s and %s are "
                          "left as they stand; the principal reads them, and once nothing in "
                          "%s is needed it is moved aside by hand and the move run again"
                          % (e["src"], why, e["src"], e["target"], e["src"]))
        shutil.rmtree(e["src"])
        said.append("%s: removed %s, left by a move cut off after its record changed; %s "
                    "holds all of it%s" % (e["what"], e["src"], e["target"],
                                           "" if names else " (its sitting since closed)"))
    moves = []
    home = recorded(root, env)
    if home and not in_served(home, got):
        if not os.path.isdir(home):
            raise Refused("the state directory %s is recorded and is gone: restore it first "
                          "(tools/persist.py restore state)" % home)
        if not marked(home, STATE_KIND):
            raise Refused("the state directory %s carries no marker of its tool" % home)
        moves.append(("state", home, os.path.join(got["root"], SERVED_STATE,
                                                  project_name(root))))
    open_ = sitting(root, env)
    if open_ and not under_served(open_["scratch"], got):
        if "restored" in open_:
            raise Refused("the sitting %s was recorded open by a restore and is not confirmed"
                          % open_["id"])
        if not os.path.isdir(open_["scratch"]):
            raise Refused("the scratch %s is gone: restore it first (tools/persist.py restore "
                          "scratch)" % open_["scratch"])
        if not marked(open_["scratch"], SITTING_KIND):
            raise Refused("the scratch %s carries no marker of the sitting" % open_["scratch"])
        moves.append(("scratch", open_["scratch"], os.path.join(
            got["root"], SERVED_SITTINGS, open_["id"])))
    if moves and home and os.path.isdir(home):
        from . import board
        why = board.unfinished(os.path.join(home, board.FILE),
                               state_moves=any(m[0] == "state" for m in moves),
                               scratch_moves=any(m[0] == "scratch" for m in moves))
        if why:
            raise Refused("%s; move at a batch point with none" % why)
    if not moves:
        _keep_journal(jpath, journal)
        return said or ["nothing to move: $STATE and the open sitting's $SCRATCH, where "
                        "recorded, stand under the served root %s" % got["root"]]
    whole = set()
    for _, src, target in moves:
        if not os.path.lexists(target):
            continue
        if os.path.isdir(target) and not os.path.islink(target) \
                and _differs(src, target) is None:
            whole.add(target)
            continue
        raise Refused("%s stands and is not a whole copy of %s: a move never writes over what "
                      "stands. Where a move was cut off and %s changed since, read both; once "
                      "nothing in %s is needed, it is moved aside by hand and the move run "
                      "again" % (target, src, src, target))
    journal = [e for e in journal if os.path.lexists(e["src"])] + \
        [{"what": w, "src": a, "target": b} for w, a, b in moves]
    atomic.write_json(jpath, journal)
    copies, placed = [], []
    key = project_key(root)
    try:
        for _, src, target in moves:
            if target in whole:
                continue
            _private_parent(target)
            tmp = os.path.join(os.path.dirname(target),
                               ".%s.moving" % os.path.basename(target))
            if os.path.lexists(tmp):
                if os.path.isdir(tmp) and not os.path.islink(tmp):
                    shutil.rmtree(tmp)
                else:
                    os.remove(tmp)
            copies.append(tmp)
            shutil.copytree(src, tmp, symlinks=True)
            os.chmod(tmp, 0o700)
            why = _differs(src, tmp)
            if why:
                raise Refused("the copy of %s is not whole (%s): nothing is moved" % (src, why))
        for _, _, target in moves:
            if target in whole:
                continue
            tmp = os.path.join(os.path.dirname(target),
                               ".%s.moving" % os.path.basename(target))
            os.rename(tmp, target)
            placed.append(target)

        def change(data):
            for what, src, target in moves:
                if what == "state":
                    if data["projects"].get(key) != src:
                        raise Refused("the record of the state directory changed while it "
                                      "was moved: nothing is moved")
                    data["projects"][key] = target
                else:
                    held = data["sittings"].get(key)
                    if not isinstance(held, dict) or held.get("scratch") != src:
                        raise Refused("the record of the open sitting changed while its "
                                      "scratch was moved: nothing is moved")
                    held["scratch"] = target
        _change(env, change)
    except BaseException:
        for path in copies:
            shutil.rmtree(path, ignore_errors=True)
        for what, _, target in moves:
            # never what the record now names
            if target in placed and _names(root, env, what) != target:
                shutil.rmtree(target, ignore_errors=True)
        raise
    for what, src, target in moves:
        said.append("%s: moved %s to %s" % (what, src, target))
        try:
            shutil.rmtree(src)
        except OSError as exc:
            said.append("%s: the old %s could not be removed (%s); the next move removes it"
                        % (what, src, exc))
    _keep_journal(jpath, journal)
    return said
