"""persist: the backup of the durable state, and its restore.

What a sitting needs to resume in a new session is kept in `$STATE`
(`hypo.state`) and in the open sitting's `$SCRATCH`, and both are backed
up: they and the other sources a config names are mirrored into a
destination the config names. The config is a file outside every
repository, `<config home>/principal/persist.json`:

    {"destination": "<an absolute directory>",
     "sources": ["<an absolute directory>", {"path": "<…>", "name": "<…>"}],
     "require_mount": "<an absolute mount point>"}

Every copy stands under the project's own directory, `<destination>/<project>`,
`<project>` being `hypo.state.project_name`, so that two projects backed up
to one destination never touch each other's copies: `$STATE` is mirrored to
`<destination>/<project>/state`, the open sitting's `$SCRATCH` to
`<destination>/<project>/sittings/<the sitting's id>`, and each other source
to `<destination>/<project>/<its name>`, its name being the last part of its
path where none is given. Each copy's time is written beside it, `<the
copy>.at`, and the project's record, its entry of the state config and the
backup's config, to `<destination>/<project>/record.json`, so that a new
home takes them back (`hypo.state.adopt_record`). Nothing outside the
project's own directory, and no other sitting's copy, is ever removed.

A mirror is what `rsync -a --delete --chmod=D700,F600` would leave: every
directory and regular file of the source, the files' times kept, nothing
else; a file is copied again where its size or its time differs; what the
copy held that the source does not is removed; directories are made 0700
and files 0600. A symbolic link is not followed and not copied, and is
counted.

A source that is missing, or empty (no regular file in it, its marker
aside), is never mirrored: it is skipped, the others are mirrored, and the
run fails saying so, with no time written. `$STATE` and a sitting's scratch
carry a marker their tool writes (`hypo.state.MARKER`); one without its
marker was made again by something else after a loss, and is refused the
same way, and so is one whose marker's identity is not its copy's, so that a
remade directory never empties the copy of the lost one; so is a source a
restore is filling, and one whose mirror would remove from its copy more
than REMOVE_FLOOR files and more than half of those it holds. `restore`
copies a copy back into a directory that is missing, never over one that
stands, by a temporary sibling renamed into place once whole, and writes
into it RESTORED, the copy's time and the restore's; a restored `$STATE`
also carries the mark of a list not yet reconciled with the page's session
record (`hypo.inhand.UNRECONCILED`), which only `inhand.py reconcile`
clears, and the mark of a board not yet reconciled (`hypo.board.RESTORED`),
whether the copy holds a board or not, which only `board.py reconcile`
clears and while which `board.py add`, `claim`, `init` and `import` refuse.
A `$STATE` brought back by any other road, a served location's own backup
among them, carries none of the three; `mark_restored_elsewhere` writes
them, copying nothing, at the principal's word that such a restore was made.

Where `require_mount` is given, the backup is refused unless it is a mount
point and the destination's parent is it or under it, so that nothing is
written to the disk under an absent mount. The destination must be private
to the account that runs the backup, since it holds what the sitting's
private places hold: it is refused where it is not owned by that account,
where its mode gives the group or others any access, or where an access
list it can read (`system.posix_acl_access` or `system.posix_acl_default`)
grants a named user or group, or the group or others, anything. On success
the time is written to `<destination>/<project>/LAST-BACKUP` and to
`$STATE/LAST-BACKUP`.

Where the state config names a served root (`hypo.state.served`), `$STATE`
and the sitting's `$SCRATCH` are served from a location that is itself
backed up, and nothing of either is copied where it stands under that root:
`backup` decides for each directory by where it stands, says that one
under the root is served and copies it not, copies one outside it as where
no root is set, and writes the time to `$STATE/LAST-BACKUP` only where it
copied `$STATE`. Nothing here names a machine or a user: the config
carries the paths.

Where the record is the store (`hypo.record`), a file the store holds as rows
(`kept_files`) is not the record, and none is brought back as if it were. The
files the switch set aside, `<name>.aside-<stamp>`, are files like any other:
mirrored, and brought back under that name. A restore of a `$STATE` of which
the store keeps every file there is is refused: the rows stand in the store,
and the directory made again, empty, is the way back; one of a project some
of whose files were left on files copies those back as ever, and what the
copy holds of the others comes back set aside. A mark of a restore is left only for what is a file.
The directory so made again is not the one the copy is of, and no backup is
made over that copy: `remade` marks the directory, sets the old copy aside
beside the new one, whole, and begins the copy anew.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import tempfile
from typing import Dict, List, Optional, Tuple

from . import atomic, board, brief, inhand, state as state_mod

CONFIG = "persist.json"
STATE_NAME = "state"
SITTINGS = "sittings"
LAST_BACKUP = "LAST-BACKUP"
#: the project's record in its copy: the state config's entry for the
#: project, and the backup's config, so that a new home can take them back
RECORD = "record.json"
#: the file a restore writes into what it restored: the time of the copy
#: and the time of the restore
RESTORED = "RESTORED"
#: a copy's time is written beside it, `<the copy>.at`
AT = ".at"
RESERVED = (LAST_BACKUP, SITTINGS, RECORD)
#: a run never removes from one copy more files than this, nor more than
#: half of those it holds, without failing
REMOVE_FLOOR = 3
#: the files of `$STATE` the store may hold as rows, by class
CLASS_FILES = {"board": board.FILE, "inhand": inhand.NAME, "reach": "reach-readings.json",
               "smoke": "smoke.json"}
#: in the name of a file set aside, `<name>.aside-<stamp>`
ASIDE = ".aside-"


class Refused(ValueError):
    pass


def config_path(env) -> str:
    """`<the plugin's state config directory>/persist.json`; Refused where
    `PRINCIPAL_CONFIG_DIR` is set and not honoured (`hypo.confdir`)."""
    try:
        return os.path.join(brief.principal_dir(env), CONFIG)
    except ValueError as exc:
        raise Refused(str(exc))


def kept_files(name: str, target: str) -> Dict[str, str]:
    """The files the store holds as rows, {class: path under it}, of the
    directory ``target``, standing or lost, whose copy is ``name``: of a
    `$STATE` by its project, of a sitting's scratch its progress. RecordFault
    where that cannot be told."""
    from . import progress, record
    if record.which() == record.FILES:
        return {}
    if name == STATE_NAME:
        project = record.project_of(target)
        return {cls: path for cls, path in CLASS_FILES.items()
                if record.which(cls=cls, project=project) == record.STORE}
    if os.path.dirname(name) == SITTINGS and record.which(
            cls="progress", project=os.path.basename(name)) == record.STORE:
        return {"progress": progress.FILE}
    return {}


def held(directory: str) -> Dict[str, str]:
    """`kept_files` of the `$STATE` ``directory``, for the words said of it:
    nothing where it cannot be told."""
    from . import record
    try:
        return kept_files(STATE_NAME, directory)
    except record.RecordFault:
        return {}


def way_back(directory: str) -> Optional[str]:
    """The way back of the `$STATE` ``directory``, which is gone, where the
    store holds its files as rows; None where the copy is the way back."""
    kept = held(directory)
    if not kept:
        return None
    left = sorted(set(CLASS_FILES) - set(kept))
    return make_again(kept) + (
        "; first, for what was left on files (%s), tools/persist.py restore state, and this only "
        "where it refuses, the copy holding none of it" % ", ".join(left) if left else "")


def begin_again(directory: str) -> Optional[str]:
    """What is run in the `$STATE` ``directory``, made again after a loss,
    where the store holds its files as rows; None where the copy is the way
    back."""
    kept = held(directory)
    return kept and ("its rows (%s) stand in the store: run tools/persist.py remade state, which "
                     "marks it and sets the old copy aside, whole" % ", ".join(sorted(kept))) or None


def _inside(path: str, root: str) -> bool:
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


#: the privacy check is the state's, which a served root is held to too
acl_grants = state_mod.acl_grants
private_check = state_mod.private_check


def destination(config: dict) -> str:
    """The config's destination, checked; or Refused."""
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
    return dest


def plan(config: dict, state_dir: str, project: str, sitting: Optional[dict] = None,
         state_served: bool = False, scratch_served: bool = False
         ) -> Tuple[str, List[Tuple[str, str, Optional[str]]]]:
    """The project's copy, `<destination>/<project>`, and each (the copy's
    path under it, the source, the marker it must carry) to mirror; or
    Refused. `$STATE` is not among them where ``state_served``, nor the
    sitting's scratch where ``scratch_served``: each served from the served
    root, as it stands under it."""
    dest = destination(config)
    if not project or os.sep in project or project in (".", ".."):
        raise Refused("the project's name %r cannot stand in the destination" % project)
    base = os.path.join(dest, project)
    pairs: List[Tuple[str, str, Optional[str]]] = [] if state_served else \
        [(STATE_NAME, state_dir, state_mod.STATE_KIND)]
    if sitting and not scratch_served:
        sid = sitting.get("id")
        if not isinstance(sid, str) or state_mod.opened_at(sid) is None:
            raise Refused("the open sitting's id %r is no sitting's id" % (sid,))
        pairs.append((os.path.join(SITTINGS, sid), sitting.get("scratch"),
                      state_mod.SITTING_KIND))
    sources = config.get("sources", [])
    if not isinstance(sources, list):
        raise Refused("the config's sources are not a list")
    for item in sources:
        path = item.get("path") if isinstance(item, dict) else item
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(path, str) or not os.path.isabs(path):
            raise Refused("a source %r is not an absolute path" % (item,))
        name = name or os.path.basename(os.path.normpath(path))
        if not name or name in (".", "..", STATE_NAME) or os.sep in name or name in RESERVED \
                or name.endswith(AT) or name.startswith("."):
            raise Refused("a source's name %r cannot stand in the destination" % name)
        pairs.append((name, path, None))
    seen: Dict[str, str] = {}
    for name, path, _ in pairs:
        if not isinstance(path, str) or not os.path.isabs(path):
            raise Refused("the source %r is not an absolute path" % (path,))
        if name in seen:
            raise Refused("two sources are named %s" % name)
        seen[name] = path
        if _inside(dest, path) or _inside(path, dest):
            raise Refused("the source %s and the destination %s overlap" % (path, dest))
    return base, pairs


def unfit(path: str, kind: Optional[str]) -> Optional[str]:
    """Why the source ``path`` is not mirrored: missing, not a directory,
    without its marker, or empty; None where it is mirrored."""
    ours = kind == state_mod.STATE_KIND
    if os.path.lexists(restoring(path)):
        return "a restore into %s is under way or was cut off (%s stands): restore it " \
               "again before any backup%s" % (
                   path, restoring(path), "; where the restore is refused, the store holding its "
                   "files, move %s aside" % restoring(path) if ours and held(path) else "")
    if os.path.islink(path) or not os.path.isdir(path):
        way = way_back(path) if ours else None
        return "the source %s is missing or not a directory: it is lost; %s" % (
            path, way or "restore it (tools/persist.py restore)")
    again = begin_again(path) if ours else None
    if kind and not state_mod.marked(path, kind):
        if again:
            return "the source %s carries no marker of its tool: it was made again after a " \
                   "loss; %s" % (path, again)
        return ("the source %s carries no marker of its tool: it was made again after a "
                "loss; restore the copy (tools/persist.py restore) before anything else "
                "writes there" % path)
    for here, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
        for name in files:
            full = os.path.join(here, name)
            if name != state_mod.MARKER and not os.path.islink(full) and os.path.isfile(full):
                return None
    return "the source %s is empty: an empty source is never mirrored%s" % (
        path, "; where it was made again after a loss, %s" % again if again else "")


def restoring(target: str) -> str:
    """The temporary sibling a restore into ``target`` fills before it is
    renamed into place."""
    target = os.path.abspath(target)
    return os.path.join(os.path.dirname(target), ".%s.restoring" % os.path.basename(target))


def _files(root: str) -> set:
    """Every regular file under ``root``, by its path relative to it,
    symbolic links neither followed nor counted."""
    out = set()
    for here, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
        for name in files:
            full = os.path.join(here, name)
            if not os.path.islink(full) and os.path.isfile(full):
                out.add(os.path.relpath(full, root))
    return out


def too_many_removed(src: str, copy: str) -> Optional[str]:
    """Why mirroring ``src`` over ``copy`` would remove too much: more than
    REMOVE_FLOOR files and more than half of the copy's. A file set aside in
    its place, or back from it, since the copy was made is not removed."""
    if not os.path.isdir(copy):
        return None
    held = _files(copy)
    now = _files(src)
    aside = {name.split(ASIDE)[0] for name in now - held if ASIDE in name}
    gone = {name for name in held - now if name not in aside
            and not (ASIDE in name and name.split(ASIDE)[0] in now - held)}
    if len(gone) > REMOVE_FLOOR and len(gone) * 2 > len(held):
        return ("mirroring %s would remove %d of the %d files of its copy %s, more than "
                "half: a source that lost so much is not mirrored. Where the loss is meant, "
                "the principal removes those files from the copy by hand and the backup is "
                "run again; where it is not, the source is moved aside and restored"
                % (src, len(gone), len(held), copy))
    return None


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
            st = os.lstat(source)
            if os.path.isdir(target) and not os.path.islink(target):
                shutil.rmtree(target)
            try:
                tt = os.lstat(target)
                same = (not os.path.islink(target) and tt.st_size == st.st_size
                        and tt.st_mtime_ns == st.st_mtime_ns)
            except FileNotFoundError:
                same = False
            if same:
                counts["kept"] += 1
            else:
                if os.path.lexists(target):
                    os.remove(target)
                shutil.copyfile(source, target, follow_symlinks=False)
                os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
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
    where = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp",
                               dir=where)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(at + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _private_dest(dest: str) -> None:
    found = private_check(dest)
    if found:
        raise Refused("the destination %s is not private to this account: %s"
                      % (dest, "; ".join(found)))


def backup(config: dict, state_dir: str, at: str, project: str,
           sitting: Optional[dict] = None, record: Optional[dict] = None,
           served: Optional[str] = None, state_served: bool = False,
           scratch_served: bool = False) -> Tuple[List[str], List[str]]:
    """Mirror every source fit to be mirrored; write LAST-BACKUP only where
    every one was. ``record`` is the project's entry of the state config,
    kept beside the copies with the backup's config, again only where
    every source was mirrored. ``served``, the served root where one is
    set; ``state_served`` and ``scratch_served``, whether `$STATE` and the
    sitting's scratch each stand under it: each that does is not copied,
    and is said so, and where `$STATE` does, LAST-BACKUP is written in the
    copy alone. Each that does not is copied as where no root is set.
    Returns a line a
    source mirrored, and a line a source skipped (the run then fails)."""
    state_served, scratch_served = bool(served and state_served), \
        bool(served and scratch_served)
    base, pairs = plan(config, state_dir, project, sitting, state_served, scratch_served)
    dest = os.path.dirname(base)
    if not os.path.isdir(dest):
        _private_dir(dest)
    _private_dest(dest)
    _private_dir(base)
    said, skipped = [], []
    if state_served:
        said.append("%s: not copied: served from %s, which is itself backed up"
                    % (STATE_NAME, served))
    if sitting and scratch_served:
        said.append("%s: not copied: served from %s, which is itself backed up"
                    % (os.path.join(SITTINGS, str(sitting.get("id"))), served))
    for name, src, kind in pairs:
        target = os.path.join(base, name)
        why = unfit(src, kind)
        if not why and kind and os.path.isdir(target):
            theirs, mine = state_mod.identity(target), state_mod.identity(src)
            if theirs and theirs != mine:
                why = ("the copy %s is of another directory than %s (their markers differ): "
                       "the directory was made again after a loss; %s" % (
                           target, src,
                           (begin_again(src) if kind == state_mod.STATE_KIND else None)
                           or "restore it from the copy (tools/persist.py restore) after moving "
                              "it aside"))
        if not why:
            why = too_many_removed(src, target)
        if why:
            skipped.append("%s: skipped: %s" % (name, why))
            continue
        _private_dir(os.path.dirname(target))
        c = mirror(src, target)
        stamp(target + AT, at)
        said.append("%s: %d copied, %d unchanged, %d removed%s" % (
            name, c["copied"], c["kept"], c["removed"],
            ", %d link(s) or special file(s) not copied" % c["links"] if c["links"] else ""))
    if not skipped and record is not None:
        atomic.write_json(os.path.join(base, RECORD),
                          {"key": record.get("key"), "state": state_dir,
                           "sitting": sitting, "persist": config, "at": at})
    if not skipped:
        stamp(os.path.join(base, LAST_BACKUP), at)
        if not state_served:
            stamp(os.path.join(state_dir, LAST_BACKUP), at)
    return said, skipped


def copy_time(config: dict, project: str, name: str) -> Optional[str]:
    """The time the copy `<destination>/<project>/<name>` was made, or None."""
    try:
        with open(os.path.join(destination(config), project, name) + AT,
                  encoding="utf-8") as fh:
            return fh.read().strip() or None
    except OSError:
        return None


def close_record(config: dict, project: str, key: str, state_dir: Optional[str],
                 sid: str, at: str) -> str:
    """Write the project's record in its copy anew with no sitting open,
    naming the one just closed, so that no restore records it open again.
    Returns the record's path."""
    base = os.path.join(destination(config), project)
    if not os.path.isdir(base):
        raise Refused("no copy of the project stands at %s" % base)
    _private_dest(os.path.dirname(base))
    path = os.path.join(base, RECORD)
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
    except (OSError, ValueError):
        old = {}
    atomic.write_json(path, {"key": key, "state": state_dir or (old or {}).get("state"),
                             "sitting": None, "closed": sid, "persist": config, "at": at})
    return path


def read_record(dest: str, project: str) -> dict:
    """The project's record as the backup kept it at ``dest``."""
    if os.path.isdir(dest):
        _private_dest(dest)
    path = os.path.join(dest, project, RECORD)
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        raise Refused("no record of the project stands at %s" % path)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
    if not isinstance(got, dict):
        raise Refused("%s is not an object" % path)
    return got


def make_again(kept: Dict[str, str]) -> str:
    """The way back of a `$STATE` that is gone while the store holds
    ``kept`` of it."""
    return ("its rows (%s) stand in the store: make the directory again, empty, mode 0700, then "
            "run tools/persist.py remade state" % ", ".join(sorted(kept)))


def restore(config: dict, project: str, name: str, target: str, now: str
            ) -> Tuple[Dict[str, int], Optional[str]]:
    """Copy `<destination>/<project>/<name>` back into ``target``, which
    must be missing: a restore never writes over a directory that stands.
    It fills a temporary sibling (`restoring`) and renames it into place
    only once whole, so that one cut off leaves nothing at ``target``; a
    temporary left by one cut off is removed first. It writes RESTORED in
    what it restored, `<the copy's time> <now>`. Returns the counts and the
    copy's time.

    What the store holds (`kept_files`) is never put back in its place: a
    `$STATE` whose copy holds nothing of a file left on files is refused, and
    otherwise what the copy holds of it comes back set aside, the counts
    naming each under ``aside``."""
    kept = kept_files(name, target)
    base = os.path.join(destination(config), project)
    source = os.path.join(base, name)
    if os.path.islink(source) or not os.path.isdir(source):
        raise Refused("no copy stands at %s" % source)
    _private_dest(os.path.dirname(base))
    if os.path.lexists(target):
        raise Refused("%s stands: a restore copies only into a directory that is missing, "
                      "never over one" % target)
    if name == STATE_NAME and kept and not any(
            os.path.isfile(os.path.join(source, path))
            for cls, path in CLASS_FILES.items() if cls not in kept):
        raise Refused("the record is the store: %s (the copy holds no file of this project that "
                      "was left on files; nothing was copied, and the copy stands as it is)"
                      % make_again(kept))
    parent = os.path.dirname(os.path.abspath(target))
    if not os.path.isdir(parent):
        os.makedirs(parent, mode=0o700)
    tmp = restoring(target)
    if os.path.lexists(tmp):
        if os.path.isdir(tmp) and not os.path.islink(tmp):
            shutil.rmtree(tmp)
        else:
            os.remove(tmp)
    at = copy_time(config, project, name)
    try:
        counts = mirror(source, tmp)
        for path in kept.values():
            if os.path.isfile(os.path.join(tmp, path)):
                there = "%s%srestore-%s" % (path, ASIDE, re.sub(r"[^0-9A-Za-z]", "", now))
                os.rename(os.path.join(tmp, path), os.path.join(tmp, there))
                counts.setdefault("aside", []).append(there)
        with open(os.path.join(tmp, RESTORED), "w", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (at or "-", now))
        os.chmod(os.path.join(tmp, RESTORED), 0o600)
        if name == STATE_NAME:
            if at:
                stamp(os.path.join(tmp, LAST_BACKUP), at)
            if "inhand" not in kept:
                inhand.mark_unreconciled(tmp, at, now)
            # always: a board made after the copy, and lost with $STATE,
            # is known to the copy not at all
            if "board" not in kept:
                board.mark_restored(tmp, at, now)
        os.rename(tmp, target)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return counts, at


def _beside_marker(directory: str) -> List[str]:
    return sorted(n for n in os.listdir(directory) if n != state_mod.MARKER)


@contextlib.contextmanager
def _alone(directory: str):
    """Hold ``directory`` against a second `remade` while the block runs. The
    lock is on the directory itself: a lock file in it would be more than its
    marker. Refused where another holds it; a process that ends lets it go."""
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            raise Refused("another run of remade state is under way in %s" % directory) from None
        yield
    finally:
        os.close(fd)


def _bytes(path: str) -> Optional[bytes]:
    """The bytes of the file at ``path``, None where none stands."""
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as fh:
        return fh.read()


def remade(config: dict, project: str, directory: str, now: str
           ) -> Tuple[Optional[str], int, str, Optional[str]]:
    """Begin the copy of ``directory`` anew, a `$STATE` that was lost and
    made again, empty, while the store holds its files as rows: mark it where
    it carries no marker, set the old copy aside as `state.aside-<stamp>`, its
    time beside it, and mirror the directory as it stands, writing the copy's
    time and `$STATE/LAST-BACKUP`. The old copy is renamed and never opened to
    be written, so that it is put back by renaming it again. Returns where it
    stands, None where none was set aside by this run, the files it holds, the
    new copy's path, and, where no copy stood and the newest aside is of a run
    that finished, that aside, None where a run cut off is completed.

    Refused, with nothing written, in every other case. A run cut off is
    completed by a run again: `LAST-BACKUP`, written last, says it finished.
    One run at a time: ``directory`` is held from the checks to that."""
    if not board.is_time(now):
        raise Refused("the time %r is not an ISO 8601 UTC time ending in Z" % (now,))
    kept = kept_files(STATE_NAME, directory)
    if not kept:
        raise Refused("the store holds no file of %s as rows: its copy is the way back, and is "
                      "not set aside (tools/persist.py restore state, where the directory is "
                      "missing)" % directory)
    if os.path.islink(directory) or not os.path.isdir(directory):
        raise Refused("%s is missing or not a directory: %s" % (directory, make_again(kept)))
    with _alone(directory):
        return _remade(config, project, directory, now, kept)


def _remade(config: dict, project: str, directory: str, now: str, kept: Dict[str, str]
            ) -> Tuple[Optional[str], int, str, Optional[str]]:
    """`remade`, the directory held."""
    if os.path.lexists(restoring(directory)):
        raise Refused("a restore into %s is under way or was cut off: move %s aside, and run "
                      "this again" % (directory, restoring(directory)))
    found = private_check(directory)
    if found:
        raise Refused("%s is not private to this account: %s" % (directory, "; ".join(found)))
    there = _beside_marker(directory)
    if there:
        raise Refused("%s holds more than its marker (%s%s): it is not a directory just made "
                      "again. Where its backup is refused all the same, move these out, run this "
                      "again, and move them back" % (directory, ", ".join(there[:5]),
                                                     ", …" if len(there) > 5 else ""))
    marker = os.path.join(directory, state_mod.MARKER)
    if not state_mod.marked(directory, state_mod.STATE_KIND) and os.path.lexists(marker) \
            and (os.path.islink(marker) or os.path.getsize(marker)):
        raise Refused("%s is no marker of a state directory: move it out, and run this again"
                      % marker)
    base, _ = plan(config, directory, project)
    copy = os.path.join(base, STATE_NAME)
    if os.path.lexists(copy) and (os.path.islink(copy) or not os.path.isdir(copy)):
        raise Refused("%s is not a directory" % copy)
    asides = sorted(os.path.join(base, n) for n in (os.listdir(base) if os.path.isdir(base) else ())
                    if n.startswith(STATE_NAME + ASIDE) and os.path.isdir(os.path.join(base, n)))
    # a run cut off leaves a copy with this directory's own marker, or none, and nothing beside it
    whole = os.path.isdir(copy) and bool(_beside_marker(copy) or state_mod.identity(copy) not in (
        None, state_mod.identity(directory)))
    if not whole and not asides:
        raise Refused("no copy stands at %s, so there is none to set aside: tools/state.py set %s "
                      "marks the directory, and tools/persist.py backup copies it once a file "
                      "stands in it" % (copy, directory))
    _private_dest(os.path.dirname(base))
    old = copy if whole else asides[-1]
    # a run cut off after its rename had marked the directory, and leaves the copy's time and the aside's the same;
    # one that finished wrote the copy a time of its own
    older = None if whole or os.path.lexists(copy) or (
        state_mod.marked(directory, state_mod.STATE_KIND)
        and _bytes(copy + AT) == _bytes(old + AT)) else old
    left = [path for cls, path in sorted(CLASS_FILES.items())
            if cls not in kept and os.path.isfile(os.path.join(old, path))]
    if left:
        raise Refused("the copy %s holds what was left on files (%s), which the store does not: "
                      "move %s aside and restore it (tools/persist.py restore state)"
                      % (old, ", ".join(left), directory))
    state_mod.mark(directory, state_mod.STATE_KIND)
    aside = None
    if whole:
        name = "%s%s%s" % (copy, ASIDE, re.sub(r"[^0-9A-Za-z]", "", now))
        # the time a run cut off before its rename left, with no copy beside it: this run's, by a rename
        at = _bytes(copy + AT)
        orphan = next((p for p in sorted(os.path.join(base, n) for n in os.listdir(base)
                                         if n.startswith(STATE_NAME + ASIDE) and n.endswith(AT))
                       if at is not None and not os.path.lexists(p[:-len(AT)]) and _bytes(p) == at), None)
        aside, n = name, 1
        while os.path.lexists(aside) or (os.path.lexists(aside + AT) and aside + AT != orphan):
            n += 1
            aside = "%s-%d" % (name, n)
        if orphan:
            os.rename(orphan, aside + AT)
        elif at is not None:                        # copied, so that a cut leaves the copy its time
            shutil.copy2(copy + AT, aside + AT)
        os.rename(copy, aside)
        old = aside
    mirror(directory, copy)
    stamp(copy + AT, now)
    stamp(os.path.join(directory, LAST_BACKUP), now)
    return aside, len(_files(old)), copy, older


def mark_restored_elsewhere(directory: str, copy_at: Optional[str], now: str,
                            again: bool = False) -> Tuple[List[str], str, Optional[str]]:
    """Leave in ``directory``, a `$STATE` brought back by another road than
    ``restore`` (a served location's own backup among them), the marks a
    restore of `$STATE` leaves, ``now`` the restore's time, copying nothing:
    the board's mark first, then the list's mark not yet reconciled, then
    RESTORED, and, with ``copy_at``, LAST-BACKUP the copy's time, as a
    restore stamps it; so that one cut off midway leaves the board's bar
    standing. Returns the paths written and the restore's and the copy's
    times written.

    Only a run cut off is completed: the board's mark alone, or with the
    list's, and RESTORED absent or older than it; the marks missing are
    written with the board's mark's times, and a ``copy_at`` that disagrees
    with it is refused. Refused where the list's mark stands without the
    board's (the board reconciled, the list not), where the board's mark
    stands with RESTORED at its time (a run finished), and where RESTORED
    stands with no mark at all, an earlier restore reconciled, unless
    ``again``, the principal's word that this is a second restore. Refused
    too where the store keeps the board and the list, which no copy of files
    brought back; where it keeps one, that one's mark is not left."""
    kept = kept_files(STATE_NAME, directory)
    if "board" in kept and "inhand" in kept:
        raise Refused("the record is the store: the board and the list are not files of $STATE, "
                      "and no copy of it brought them back; where the directory was lost and made "
                      "again, empty, run tools/persist.py remade state")
    if not board.is_time(now):
        raise Refused("the restore's time %r is not an ISO 8601 UTC time ending in Z" % (now,))
    if copy_at is not None and not board.is_time(copy_at):
        raise Refused("the copy's time %r is not an ISO 8601 UTC time ending in Z" % (copy_at,))
    if copy_at is not None and board.parse_time(copy_at) > board.parse_time(now):
        raise Refused("the copy's time %s is later than the restore's, %s" % (copy_at, now))
    if not os.path.isdir(directory) or os.path.islink(directory):
        raise Refused("%s is not a directory" % directory)
    mark = board.restored(directory)
    listed = os.path.lexists(os.path.join(directory, inhand.UNRECONCILED))
    try:
        words = read_restored(directory)
    except Refused:
        words = None
        if os.path.lexists(os.path.join(directory, RESTORED)):
            raise
    if mark is None and listed and "board" not in kept:
        raise Refused("the list's restore mark stands in %s without the board's: the board was "
                      "reconciled and the list not; reconcile the list (tools/inhand.py "
                      "reconcile), and mark a new restore only at the principal's word"
                      % directory)
    if mark is not None:
        if not board.is_time(mark.get("restored_at")):
            raise Refused("the board's restore mark in %s cannot be read: it is put to the "
                          "principal" % directory)
        at = mark["restored_at"]
        given = mark.get("copy_at") if board.is_time(mark.get("copy_at")) else None
        if copy_at is not None and copy_at != given:
            raise Refused("--copy-at %s disagrees with the board's restore mark, which records "
                          "%s: a run cut off is completed with the mark's times"
                          % (copy_at, "a copy of %s" % given if given else "no copy time"))
        if words is not None and board.parse_time(words[1]) >= board.parse_time(at):
            raise Refused("the marks of a restore at %s stand in %s and RESTORED records it: "
                          "the run finished; reconcile first (tools/inhand.py reconcile, "
                          "tools/board.py reconcile)" % (at, directory))
        now, copy_at = at, given
    elif words is not None and not again:
        raise Refused("a restore at %s%s is already marked in %s and was reconciled since: "
                      "compare that time with the restore the principal names; only where it "
                      "is another, later restore, at the principal's word, run this again with "
                      "--again" % (words[1], ", from a copy of %s" % words[0]
                                   if words[0] != "-" else ", with no copy time recorded",
                                   os.path.join(directory, RESTORED)))
    written = []
    if mark is None and "board" not in kept:
        board.mark_restored(directory, copy_at, now)
        written.append(os.path.join(directory, board.RESTORED))
    if not listed and "inhand" not in kept:
        inhand.mark_unreconciled(directory, copy_at, now)
        written.append(os.path.join(directory, inhand.UNRECONCILED))
    path = os.path.join(directory, RESTORED)
    stamp(path, "%s %s" % (copy_at or "-", now))
    written.append(path)
    if copy_at:
        stamp(os.path.join(directory, LAST_BACKUP), copy_at)
        written.append(os.path.join(directory, LAST_BACKUP))
    return written, now, copy_at


def mark_scratch_restored(directory: str, copy_at: Optional[str], now: str) -> str:
    """Leave in ``directory``, a sitting's `$SCRATCH` brought back by another
    road than ``restore``, the one mark a restore of it leaves, RESTORED,
    copying nothing. Returns its path."""
    if not board.is_time(now):
        raise Refused("the restore's time %r is not an ISO 8601 UTC time ending in Z" % (now,))
    if copy_at is not None and not board.is_time(copy_at):
        raise Refused("the copy's time %r is not an ISO 8601 UTC time ending in Z" % (copy_at,))
    if copy_at is not None and board.parse_time(copy_at) > board.parse_time(now):
        raise Refused("the copy's time %s is later than the restore's, %s" % (copy_at, now))
    if not os.path.isdir(directory) or os.path.islink(directory):
        raise Refused("%s is not a directory: a scratch lost is restored with restore scratch"
                      % directory)
    path = os.path.join(directory, RESTORED)
    stamp(path, "%s %s" % (copy_at or "-", now))
    return path


def _copy_time(word: str) -> bool:
    return word == "-" or board.is_time(word) or inhand.when(word) is not None


def read_restored(directory: str) -> Optional[Tuple[str, str]]:
    """The copy's time and the restore's in ``directory``'s RESTORED, as a
    restore writes it, `<the copy's time> <the restore's time>`, the copy's
    time `-` where it is not known and the restore's an ISO 8601 UTC time
    ending in Z; None where no RESTORED stands. Refused where it stands and
    is anything else, an empty file among them: the time of the last restore
    is then not known, and the file is put to the principal."""
    from . import combined
    path = os.path.join(directory, RESTORED)
    try:
        text = combined.read_text(path)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read (%s): the time of the last restore of $STATE is not "
                      "known; put the file to the principal, who mends or removes it" % (path, exc))
    if text is None:
        return None
    words = text.split()
    if len(words) != 2 or not _copy_time(words[0]) or not board.is_time(words[1]):
        raise Refused("%s does not read `<the copy's time> <the restore's time>`, the second an "
                      "ISO 8601 UTC time ending in Z: the time of the last restore of $STATE is "
                      "not known; put the file to the principal, who mends or removes it" % path)
    return words[0], words[1]


def load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise Refused("no backup is configured: %s is missing" % path)
    except (OSError, ValueError) as exc:
        raise Refused("%s cannot be read: %s" % (path, exc))
