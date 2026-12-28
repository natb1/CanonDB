"""The switch's small acts: `switch check` (what stands, before the night), `freeze` and `unfreeze` (the key file and the
flag), `machine` (which way the second machine is held), `keys` (the key files of this machine's other checkouts).

The freeze stands in two places: `"frozen": true` in the project's `.principal/notebook.json`, which travels with the
repository, and the flag (hypo/record.py), which names the document. The key file is written first and cleared last, so a
stop between the two leaves the docs gate (hooks/docs-write-gate.py) shut; the same command again finishes. A home with
no store (the second machine) takes the flag alone, in state.json, from the user's terminal, by the other machine's code,
and prints the proof that `switch machine --way gated` asks for here.

Messages and results carry counts, words, versions, the code and the proof; never a document's id or an address, nor a
path but those `keys` lists."""
from __future__ import annotations

import collections
import datetime
import glob
import hashlib
import hmac
import json
import os
import re
import signal
import sqlite3
import subprocess

from hypo import confdir, record

from . import core, journal, paths
from .carry import no_swap
from .roles import Actor, Refused, StoreFail, Usage, require_command

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UNKNOWN = "unknown"                                  # a session the harness lists under no version of the plugin
FRESH = 10                                           # minutes: a transcript written since may be of a session that runs


def _terminal(actor) -> bool:
    return bool(actor and actor.terminal and actor.kind == "principal")


def _stop(point):
    if paths.fault() == point:
        os.kill(os.getpid(), signal.SIGKILL)


# ---------------------------------------------------------------- the key file

def _key() -> tuple:
    """(path, object, document id) of this project's notebook file."""
    got = record.key_file(os.getcwd())
    doc = record.document_id(got[1].get("artifact")) if got else None
    if doc is None:
        raise Refused("no-notebook: no notebook file of a project here names a document; run it in the project's directory")
    return got[0], got[1], doc


def _with_frozen(text, want):
    """`text`, a key file's JSON, with `frozen` put in or taken out and every other byte as it was; None where no such
    edit gives exactly `want`."""
    said = re.compile(r'"frozen"\s*:\s*(true|false|null)')
    tries = []
    if want.get("frozen") is True:
        tries += [text[:m.start(1)] + "true" + text[m.end(1):] for m in said.finditer(text)]
        end, first = re.search(r"\s*\}\s*\Z", text), re.match(r'\s*\{(\s*)"', text)
        if end and first:
            gap = first.group(1) or (" " if '": ' in text else "")
            tries.append(text[:end.start()] + "," + gap + '"frozen": true' + text[end.start():])
    else:
        for m in said.finditer(text):
            before, after = re.search(r",\s*\Z", text[:m.start()]), re.match(r"\s*,\s*", text[m.end():])
            if before:
                tries.append(text[:before.start()] + text[m.end():])
            elif after:
                tries.append(text[:m.start()] + text[m.end() + after.end():])
    whole = json.dumps(want, sort_keys=True)
    for new in tries:
        try:
            if json.dumps(json.loads(new), sort_keys=True) == whole:
                return new
        except ValueError:
            pass
    return None


def _key_says(path, named, frozen: bool):
    """`frozen` said in the key file, whole or not at all; its other bytes and the file's mode are kept (where the text
    cannot be edited so, its other keys and their order). Unfrozen is the key's absence."""
    if (named.get("frozen") is True) if frozen else ("frozen" not in named):
        return
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        same = json.loads(raw) == named
    except ValueError:
        same = False
    if not same:
        raise Refused("key-changed: a notebook file changed while it was being written, and is left as it is; run it again")
    want = {k: v for k, v in named.items() if k != "frozen"}
    if frozen:
        want["frozen"] = True
    try:
        new = _with_frozen(raw.decode("utf-8"), want)
    except UnicodeDecodeError:
        new = None
    if new is None:
        new = json.dumps(want, indent=2, ensure_ascii=False) + "\n"
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(tmp, "wb") as fh:
            fh.write(new.encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, os.stat(path).st_mode & 0o777)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)                           # ours, and never the key file
        except OSError:
            pass
        raise
    core._fsync_dir(os.path.dirname(path))


# ---------------------------------------------------------------- freeze, unfreeze

def _flag(home):
    """The flag, or None where a call was stopped between its two places: `set_flag` alone may finish that."""
    try:
        return record.read(home)
    except record.RecordFault as e:
        if e.why != "differs":
            raise
        return None


def _same(frozen, doc):
    if frozen and frozen != doc:
        raise Refused("other-document: the notebook frozen is not this project's; nothing changed")


def proof_of(code) -> str:
    return hashlib.sha256(("second:" + code).encode()).hexdigest()[:8]


def freeze(actor: Actor, code=None, home=None) -> dict:
    """The key file, then the flag. {frozen, already, key_file, code}; with no store, the flag alone and `proof` too."""
    require_command(actor, "switch")
    no_swap(home)
    flag = _flag(home)
    if flag is not None and not flag.store and not _terminal(actor):
        raise Refused("on a home with no store the notebook is frozen from the user's terminal alone")
    path, named, doc = _key()
    if flag is not None:
        _same(flag.frozen, doc)
        if not flag.store:
            got = record.set_flag(actor, frozen=doc, home=home, code=code)
            return {"ok": True, "frozen": True, "already": got["already"], "key_file": named.get("frozen") is True,
                    "code": got["freeze_id"], "proof": proof_of(got["freeze_id"])}
        if flag.record != record.FILES and not flag.frozen:
            raise Refused("not-files: the record is the store already; nothing changed")
    if code is not None:
        raise Refused("a code is for a home with no store; this one has its own; nothing changed")
    if flag is None:                                 # the gate is shut by the fault itself until the flag is whole
        got = record.set_flag(actor, frozen=doc, home=home)
        _key_says(path, named, True)
    else:
        _key_says(path, named, True)
        _stop("freeze-between")
        got = record.set_flag(actor, frozen=doc, home=home)
    return {"ok": True, "frozen": True, "already": got["already"], "key_file": True, "code": got["freeze_id"]}


def _still_files(t):
    row = t.row("meta", {"k": "record"})
    if row and row["v"] == record.STORE:
        raise Refused("not-files: the record is the store; nothing changed")


def unfreeze(actor: Actor, home=None) -> dict:
    """The flag, then the key file; only at `files`. {frozen, already, key_file, code: null}."""
    require_command(actor, "switch")
    no_swap(home)
    flag = _flag(home)
    if flag is not None and not flag.store:
        if not _terminal(actor):
            raise Refused("on a home with no store the notebook is unfrozen from the user's terminal alone")
        got = record.set_flag(actor, frozen="", home=home)
        try:                                         # it came with the repository, and goes with it
            key = record.key_file(os.getcwd())
        except record.RecordFault:
            key = None
        return {"ok": True, "frozen": False, "already": got["already"],
                "key_file": bool(key) and key[1].get("frozen") is True, "code": None}
    if flag is not None and flag.record != record.FILES:
        from . import discard
        if "flip-pending" in discard.would_refuse(home):
            raise Refused("flip-pending: a flip or a way back is not finished; nothing changed")
        raise Refused("not-files: the record is the store; `switch flip-back` comes before; nothing changed")
    path, named, doc = _key()
    if flag is None:
        _same(record.document_id((core.read_state(home) or {}).get("docs_frozen")), doc)
    else:
        _same(flag.frozen, doc)
    got = record.set_flag(actor, frozen="", home=home, check=_still_files)
    _stop("unfreeze-between")
    _key_says(path, named, False)
    return {"ok": True, "frozen": False, "already": got["already"], "key_file": False, "code": None}


# ---------------------------------------------------------------- the second machine

def _second(home):
    """meta `second_machine` as an object, or None."""
    c = core.open_store(home, "ro")
    try:
        row = c.execute("SELECT v FROM meta WHERE k='second_machine'").fetchone()
    finally:
        c.close()
    try:
        d = json.loads(row[0]) if row and row[0] else None
    except ValueError:
        d = None
    return d if isinstance(d, dict) else None


def machine(actor: Actor, way, proof=None, home=None) -> dict:
    """How the second machine is held in this freeze: `gated`, by the proof its own freeze printed, or `off`, the user's
    word. Both from the user's terminal alone: the proof can be worked out from the code, which the session has, so it
    shows the other machine frozen only where the user read it there. {second_machine: way, already}."""
    require_command(actor, "switch")
    if way not in ("gated", "off"):
        raise ValueError(way)
    if not _terminal(actor):
        raise Refused("how the second machine is held is said from the user's terminal alone")
    no_swap(home)
    flag = record.read(home)
    if not flag.store:
        raise Refused("no-store: the way of the second machine is recorded where the store is")
    if not flag.frozen:
        raise Refused("not-frozen: the way of the second machine is recorded of a freeze; nothing changed")
    if way == "gated" and not (isinstance(proof, str) and hmac.compare_digest(
            proof.strip().lower().encode(), proof_of(flag.freeze_id).encode())):
        raise Refused("wrong-proof: this is not what the second machine prints for this freeze's code; nothing changed")
    new = {"way": way, "freeze_id": flag.freeze_id}
    if _second(home) == new:
        return {"ok": True, "second_machine": way, "already": True}

    def run(t):
        row = t.row("meta", {"k": "freeze_id"})
        if not row or row["v"] != flag.freeze_id:
            raise Refused("not-frozen: the freeze changed meanwhile; nothing changed")
        t.put("meta", {"k": "second_machine"}, {"v": json.dumps(new, sort_keys=True)})

    ack = core.attempt("write", actor, json.dumps({"second_machine": way}).encode(), run, home=home)
    return {"ok": True, "second_machine": way, "already": False, "seq": ack["seq"]}


# ---------------------------------------------------------------- the sessions, by the harness's own lists

def _transcripts(projects):
    """(session id, path) of every session's transcript and of its helpers'."""
    for top, dirs, names in os.walk(projects):
        dirs.sort()
        steps = os.path.relpath(top, projects).split(os.sep)
        for n in sorted(names):
            if n.endswith(".jsonl"):
                if len(steps) == 1 and steps != ["."]:
                    yield n[:-len(".jsonl")], os.path.join(top, n)
                elif len(steps) > 2 and steps[2] == "subagents":
                    yield steps[1], os.path.join(top, n)


def _version_pattern(name):
    return re.compile(rb"/plugins/cache/[^/\"\\\s]+/" + re.escape(name.encode()) + rb"/([A-Za-z0-9._+-]+)")


def _installed(base, name) -> set:
    """The versions of the plugin installed now: by the harness's own list, else the one this file is part of."""
    out = set()
    try:
        with open(os.path.join(base, "plugins", "installed_plugins.json"), encoding="utf-8") as fh:
            for key, entries in json.load(fh)["plugins"].items():
                if key.split("@", 1)[0] == name:
                    out |= {os.path.basename(e["installPath"].rstrip("/")) for e in entries}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        out = set()
    if not out:
        m = _version_pattern(name).search((ROOT + "/").encode())
        out = {m.group(1).decode()} if m else set()
    return out


def _lives(pid, start) -> bool:
    """Whether the process of that number, begun at `start`, still runs; where no start can be compared, whether one of
    that number does."""
    if os.path.isdir("/proc/self"):
        now = journal.pstart(pid)
        return now is not None and (start is None or str(start) == now)
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except OSError:                                  # another account's: it runs
        pass
    return True


def _by_pid(path):
    """(pid, object) of one file that the harness keeps for a process and names by its number, where the process still
    runs; the object is {} where the file cannot be read. None where it runs no more, or the file is of no process."""
    name = os.path.basename(path).split(".")[0]
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except FileNotFoundError:                        # taken away meanwhile: the process has ended
        return None
    except (OSError, ValueError, RecursionError):
        d = None
    d = d if isinstance(d, dict) else {}
    pid = d.get("pid") if type(d.get("pid")) is int else int(name) if re.fullmatch(r"[0-9]{1,18}", name) else None
    return (pid, d) if pid and _lives(pid, d.get("procStart")) else None


def _live(base, name):
    """{pid: [session id, directory, {versions}]} of the sessions that run now, by two lists the harness keeps under its
    own directory: `sessions/PID.json`, one for each session, and `.in_use/PID` in the directory of each version of a
    plugin that a session has loaded. A process that only the second names is a session too. None where the first list
    cannot be read."""
    try:
        listed = sorted(os.listdir(os.path.join(base, "sessions")))
    except OSError:
        return None
    out = {}
    for n in listed:
        got = _by_pid(os.path.join(base, "sessions", n)) if n.endswith(".json") else None
        if got:
            pid, d = got
            out[pid] = [d.get("sessionId"), d.get("cwd"), set()]
    marks = os.path.join(glob.escape(base), "plugins", "cache", "*", glob.escape(name), "*", ".in_use", "*")
    for path in sorted(glob.glob(marks)):
        got = _by_pid(path)
        if got:
            out.setdefault(got[0], [None, None, set()])[2].add(path.split(os.sep)[-3])
    return out


def _named_by_process(ids) -> set:
    """Those of the session `ids` that a running process was started with, as a word of its command line."""
    out = set()
    for path in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            with open(path, "rb") as fh:
                words = fh.read().split(b"\0")
        except OSError:                              # ended meanwhile, or another account's
            continue
        out |= {os.fsdecode(w).rsplit("=", 1)[-1] for w in words} & ids
    return out


def _of_notebook(dirs, docs):
    """Whether a session that works in `dirs` could write one of the notebooks `docs`: one of them is under a notebook
    file that names it, or no directory is known, or a file is not to be read. None where nothing but a directory that
    is gone, and is under no notebook file, keeps it from being told."""
    if not docs or not dirs:
        return True
    from . import branch
    gone = False
    for d in dirs:
        try:
            path = branch.key_path(d)
            if path is None:
                gone = gone or not os.path.isdir(d)
            elif record.document_id(branch.key_says(path).get("artifact")) in docs:
                return True
        except (OSError, ValueError, record.RecordFault):
            return True
    return None if gone else False


def _docs(home) -> set:
    """The notebook this is asked of: the one frozen, and this directory's own."""
    out = set()
    for get in (lambda: record.read(home).frozen, lambda: _key()[2]):
        try:
            out.add(get())
        except (record.RecordFault, StoreFail, OSError, ValueError):
            pass
    return {record.document_id(d) for d in out if d} - {None}


def sessions(hours=24, env=None, home=None) -> dict:
    """The sessions of this machine that run now, this one too, and the version of the plugin each has loaded, by the
    lists the harness keeps (`_live`); never by what a transcript says. Another machine's are not seen. Each is in one
    of the first three numbers:

    `sessions_alive`: those that could write this notebook: their directory, or one their transcript or a helper's gives
    as its own, is under a notebook file that names it; or that cannot be told, the directory they are in now gone among
    it. `sessions_dir_gone`: those whose directory of now is another project's, and that worked once in one that is gone
    and may have been this notebook's: no more is known of them. `sessions_elsewhere`: the others that run.

    `sessions_unlisted`: those of all three that neither list names and that may run all the same: a transcript of
    theirs was written in the last `FRESH` minutes, or a process was started with their id. One that ended is among them
    until those minutes are over. `sessions_older` and `plugin_versions` are of `sessions_alive` alone: how many have
    loaded a version that is not installed now (one that changed its version while it ran counts, since the older stays
    listed), and {version: n}, `unknown` for one whose version the harness did not list, each unlisted one among them.
    `sessions_closed`: those with a transcript changed within `hours` of which nothing says that they run: in neither
    list, named by no process, silent for `FRESH` minutes. It is no proof that each has ended. `transcripts_unread`: of
    those that run. All are None where the harness's list cannot be read, or lists nobody though this is run in a
    session; `sessions_older` too where what is installed cannot be told."""
    from . import hook
    env = os.environ if env is None else env
    name = hook.kinds_mod().plugin_name() or "principal"
    base = confdir.config_home(env)
    live = _live(base, name)
    if live is None or not live and env.get("CLAUDE_CODE_SESSION_ID"):
        return dict.fromkeys(SESSION_KEYS)
    clock = datetime.datetime.now().timestamp()
    theirs, written, ids = collections.defaultdict(list), {}, {s[0] for s in live.values() if isinstance(s[0], str)}
    for sid, path in _transcripts(os.path.join(base, "projects")):
        theirs[sid].append(path)
        if sid not in ids:
            try:
                written[sid] = max(written.get(sid, 0), os.path.getmtime(path))
            except OSError:
                pass
    unlisted = {sid for sid, at in written.items() if at >= clock - FRESH * 60} | _named_by_process(set(written))
    closed = {sid for sid, at in written.items() if at >= clock - hours * 3600} - unlisted
    docs, now = _docs(home), _installed(base, name)
    n, versions = collections.Counter(), collections.Counter()
    older = unread = 0
    for pid, (sid, cwd, loaded) in [*live.items(), *((None, (sid, None, set())) for sid in sorted(unlisted))]:
        here, lost = {cwd} if isinstance(cwd, str) and os.path.isabs(cwd) else set(), 0
        if not here and pid is not None:
            try:
                here = {os.readlink("/proc/%d/cwd" % pid)}
            except OSError:
                pass
        dirs = set(here)
        for path in theirs.get(sid, ()) if isinstance(sid, str) else ():
            got = _own_dirs(path)
            lost += got is None
            dirs |= got or set()
        unread += lost
        could = lost or (pid is not None and not here) or _of_notebook(dirs, docs)
        if could is None and not (here and all(map(os.path.isdir, here))):
            could = True                             # where it is now is gone, or not known
        n["dir_gone" if could is None else "alive" if could else "elsewhere"] += 1
        if could:
            versions.update(loaded or {UNKNOWN})
            older += bool(loaded - now)
    return {"sessions_alive": n["alive"], "sessions_dir_gone": n["dir_gone"], "sessions_elsewhere": n["elsewhere"],
            "sessions_unlisted": len(unlisted), "sessions_closed": len(closed), "sessions_older": older if now else None,
            "plugin_versions": dict(versions), "transcripts_unread": unread}


SESSION_KEYS = ("sessions_alive", "sessions_dir_gone", "sessions_elsewhere", "sessions_unlisted", "sessions_closed",
                "sessions_older", "plugin_versions", "transcripts_unread")


# ---------------------------------------------------------------- the key files of this machine

GIT_TIMEOUT = 30
_CWD = re.compile(rb'"cwd"\s*:\s*"((?:[^"\\]|\\.)*)"')


def _git(where, *words):
    """What a git command that changes nothing prints, as bytes; None where there is no git, no repository, or it fails.
    No lock is taken: `status` would else write the index."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        p = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false",
                            "-C", where, *words], stdin=subprocess.DEVNULL, capture_output=True, timeout=GIT_TIMEOUT,
                           env=env)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def _own_dirs(path):
    """The directories a transcript's lines name as their own, or None where it cannot be read. Nothing else is kept."""
    dirs, seen = set(), set()
    try:
        with open(path, "rb") as fh:
            for line in fh:
                for raw in _CWD.findall(line):
                    if raw in seen:
                        continue
                    try:                             # a line's own `cwd`, not one inside what a tool said
                        d = json.loads(line).get("cwd")
                        if isinstance(d, str) and os.path.isabs(d):
                            dirs.add(d)
                            if json.loads(b'"' + raw + b'"') == d:
                                seen.add(raw)
                    except (ValueError, AttributeError, RecursionError):
                        pass
    except OSError:
        return None
    return dirs


def _worked_in(projects) -> tuple:
    """(every directory the transcripts name as a line's own, how many transcripts named none or could not be read)."""
    dirs, unread = set(), 0
    for _, path in _transcripts(projects):
        got = _own_dirs(path)
        dirs |= got or set()
        unread += not got
    return dirs, unread


def _checkout(d):
    """The top of the git checkout `d` is in, or None."""
    while True:
        if os.path.lexists(os.path.join(d, ".git")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def _keys_of(dirs) -> tuple:
    """({directory: the key file it is under, or None}, of `dirs` and of the same place in every worktree of each one's
    repository; how many checkouts git listed no worktrees of). A directory that is gone still tells of a checkout above it."""
    from . import branch
    out, trees, unlisted = {}, {}, 0

    def look(d):
        if d not in out:
            try:
                out[d] = branch.key_path(d)
            except ValueError:                       # no name a file can have
                out[d] = None

    for d in sorted(dirs):
        look(d)
        try:
            top = _checkout(os.path.realpath(d))
        except ValueError:
            continue
        if top is None:
            continue
        if top not in trees:
            said = _git(top, "worktree", "list", "--porcelain", "-z")
            unlisted += said is None
            trees[top] = [os.fsdecode(w[len(b"worktree "):]) for w in (said or b"").split(b"\0") if w.startswith(b"worktree ")]
        below = os.path.relpath(os.path.realpath(d), top)
        for tree in trees[top]:
            look(os.path.normpath(os.path.join(tree, below)))
    return out, unlisted


def _in_git(path) -> tuple:
    """(tracked, committed as it stands), each None where git does not say."""
    where, name = os.path.split(path)
    said = _git(where, "ls-files", "-v", "--", name)
    if said is None:
        return None, None
    if not said:
        return False, False
    dirty = _git(where, "status", "--porcelain", "--", name)
    if dirty is None or said[:1] == b"S" or said[:1].islower():     # git was told not to look at it
        return True, None
    return True, not dirty


def _marked(path, doc):
    """(whether the key at `path` is listed, what it says of the freeze: None where that cannot be told, its object)."""
    from . import branch
    try:
        named = branch.key_says(path)
    except record.RecordFault:
        return os.path.lexists(path), None, None     # it may name this notebook: said, never written
    if record.document_id(named.get("artifact")) != doc:
        return False, None, None
    try:
        return True, branch.says_frozen(named), named
    except record.RecordFault:
        return True, None, None


def keys(actor: Actor, mark=False, unmark=False, roots=(), home=None) -> dict:
    """This machine's key files that name the same notebook as this directory's, by the directories in the transcripts,
    `roots`, and the worktrees of each; with `mark` or `unmark`, `frozen` said or taken out in each. {ok, floor: true,
    keys: [{path, marked, tracked, committed}], unread, unlisted, roots_without}: `floor` because the list can miss one (the home's
    flag decides, not these); `marked` as each stands after, None where it cannot be told (such a file is never written);
    `unread`: transcripts that named no directory; `unlisted`: checkouts git
    listed no worktrees of; `roots_without`: the `roots` under no key of this notebook."""
    from . import branch
    require_command(actor, "switch")
    if mark and unmark:
        raise Usage("switch keys: one of --mark and --unmark")
    roots = [os.path.abspath(r) for r in roots]
    if not all(os.path.isdir(r) for r in roots):
        raise Usage("switch keys: a --root is no directory")
    try:
        cwd = os.getcwd()
    except OSError:
        raise Refused("no-notebook: the directory this was run in is gone") from None
    here = branch.key_path(cwd)
    doc = record.document_id(branch.key_says(here).get("artifact")) if here else None
    if doc is None:
        raise Refused("no-notebook: no notebook file here names a document; run it in the project's directory")
    if mark or unmark:
        no_swap(home)
        flag = record.read(home)
        if not flag.store and not _terminal(actor):
            raise Refused("on a home with no store the notebook files are marked from the user's terminal alone")
        if mark and not flag.frozen:
            raise Refused("not-frozen: the notebook is not frozen; nothing changed")
        if unmark and flag.frozen:
            raise Refused("frozen: the notebook is frozen; nothing changed")
        _same(flag.frozen, doc)
    dirs, unread = _worked_in(os.path.join(confdir.config_home(), "projects"))
    found, unlisted = _keys_of(dirs | set(roots) | {cwd})
    listed, failed = [], 0
    for path in sorted({p for p in found.values() if p}):
        ours, marked, named = _marked(path, doc)
        if not ours:
            continue
        if named is not None and (mark or unmark):
            try:
                _key_says(path, named, bool(mark))
            except (OSError, Refused):
                failed += 1
            ours, marked, named = _marked(path, doc)
            if not ours:
                continue
        tracked, committed = _in_git(path)
        listed.append({"path": path, "marked": marked, "tracked": tracked, "committed": committed})
    out = {"ok": not failed, "floor": True, "keys": listed, "unread": unread, "unlisted": unlisted,
           "roots_without": sum(found.get(r) not in {k["path"] for k in listed} for r in roots)}
    if failed:
        e = StoreFail("%d of the notebook files could not be written; each is listed as it stands" % failed)
        e.reply = out
        raise e
    return out


# ---------------------------------------------------------------- check

FAULTS = (StoreFail, record.RecordFault, OSError, ValueError, sqlite3.Error)   # Refused is a StoreFail


def _or_none(fn, *args):
    try:
        return fn(*args)
    except FAULTS:
        return None


def _would_leave(home):
    from . import carry
    return carry.would_leave(home)


def _way(home):
    d = _second(home)
    return {"way": d.get("way"), "this_freeze": record.second_recorded(home)} if d else None


def _import_this_freeze(home, flag) -> bool:
    """Whether the import that stands here was made in the freeze that stands: `import_freeze`, which the first import
    writes in its own transaction, against the flag's. False where none stands."""
    c = core.open_store(home, "ro")
    try:
        row = c.execute("SELECT v FROM meta WHERE k='import_freeze'").fetchone()
    finally:
        c.close()
    return bool(row and row[0]) and row[0] == flag.freeze_id


def check_cmd(actor: Actor, hours=24, home=None) -> dict:
    """What stands, as counts and words. It changes nothing and refuses nothing: what cannot be told is null, and a
    fault of the flag is `fault`, with ok false. `import_this_freeze`: whether the import that stands was made in this
    freeze, false where none stands; null where nothing is frozen, no store is here, or that cannot be told.
    `would_be_left`: at `files`, {project: {class: n}} of the state files that no import can take, so that the flip would
    leave them. `discard_would_refuse` is {word: n}, `written` among them where the
    store holds rows that only the user's `--with-written` goes over. `flip_begun`: `flip` or `flip-back`, the one that is
    to be run again where `flip_pending` is true."""
    require_command(actor, "switch")
    from . import discard
    flag, fault = None, None
    try:
        flag = record.read(home)
    except record.RecordFault as e:
        fault = str(e)
    out = {"ok": fault is None, "record": flag and flag.record, "frozen": flag and flag.frozen is not None,
           "fault": fault}
    out.update(_or_none(lambda: sessions(hours, home=home)) or dict.fromkeys(SESSION_KEYS))
    lines = _or_none(lambda: journal.lines(open_only=True, home=home))
    out["open_lines"] = None if lines is None else len(lines)
    out["second_machine"] = _or_none(_way, home) if flag and flag.store else None
    out["import_this_freeze"] = _or_none(_import_this_freeze, home, flag) if flag and flag.store and flag.freeze_id else None
    out["left_on_files"] = None if flag is None else {} if flag.record == record.FILES else \
        _or_none(core._left_on_files, home)
    out["would_be_left"] = None if flag is None else {} if flag.record == record.STORE else _or_none(_would_leave, home)
    try:
        out["swap_pending"] = discard.pending(home) is not None
    except FAULTS:                                   # begun, and its record not to be read
        out["swap_pending"] = True
    words = _or_none(discard.would_refuse, home)
    told = flag is not None and words is not None and not {"record-fault", "swap-pending"} & set(words)
    out["flip_pending"] = "flip-pending" in words if told else None
    out["flip_begun"] = _or_none(discard.flip_begun, home, flag) if told else None
    out["discard_would_refuse"] = words
    return out
