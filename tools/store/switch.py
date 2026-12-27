"""The switch's small acts: `switch check` (what stands, before the night), `freeze` and `unfreeze` (the key file and the
flag), `machine` (which way the second machine is held).

The freeze stands in two places: `"frozen": true` in the project's `.principal/notebook.json`, which travels with the
repository, and the flag (hypo/record.py), which names the document. The key file is written first and cleared last, so a
stop between the two leaves the docs gate (hooks/docs-write-gate.py) shut; the same command again finishes. A home with
no store (the second machine) takes the flag alone, in state.json, from the user's terminal, by the other machine's code,
and prints the proof that `switch machine --way gated` asks for here.

Messages and results carry counts, words, versions, the code and the proof; never a document's id, an address or a
path."""
from __future__ import annotations

import collections
import datetime
import hashlib
import hmac
import json
import os
import re
import signal
import sqlite3

from hypo import confdir, record

from . import core, journal, paths
from .carry import no_swap
from .roles import Actor, Refused, StoreFail, require_command

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UNKNOWN = "unknown"                                  # a session whose transcript names no version of the plugin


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


def _key_says(path, named, frozen: bool):
    """`frozen` said in the key file, whole or not at all; its other keys, their order and the file's mode are kept.
    Unfrozen is the key's absence."""
    if (named.get("frozen") is True) if frozen else ("frozen" not in named):
        return
    named = {k: v for k, v in named.items() if k != "frozen"}
    if frozen:
        named["frozen"] = True
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(named, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, os.stat(path).st_mode & 0o777)
    os.replace(tmp, path)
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
            raise Refused("flip-pending: a flip is not finished; nothing changed")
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
    word at the terminal. {second_machine: way, already}."""
    require_command(actor, "switch")
    if way not in ("gated", "off"):
        raise ValueError(way)
    if way == "off" and not _terminal(actor):
        raise Refused("that the second machine is off is said from the user's terminal alone")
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


# ---------------------------------------------------------------- the sessions, by their transcripts

def _when(line):
    """The line's own time, or None."""
    try:
        at = datetime.datetime.fromisoformat(json.loads(line)["timestamp"].replace("Z", "+00:00"))
        return at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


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


def sessions(hours=24, env=None) -> dict:
    """The sessions of this machine that wrote their transcript within `hours`, this one too, and the plugin's versions
    each named in that time (the last before it where none). Ids, times and versions are read, and nothing else kept.
    A session may be closed and still count; another machine's are not seen. `sessions_older`: those naming a version
    that is not installed now; None where that cannot be told. A session naming none is under `unknown`."""
    from . import hook
    name = hook.kinds_mod().plugin_name() or "principal"
    base = confdir.config_home(env)
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)
    pattern = _version_pattern(name)
    alive, inside, before, unread = set(), collections.defaultdict(set), {}, 0
    for sid, path in _transcripts(os.path.join(base, "projects")):
        try:
            if os.path.getmtime(path) < since.timestamp():
                continue
            tail = collections.deque(maxlen=5)
            with open(path, "rb") as fh:
                for line in fh:
                    if b'"timestamp"' in line:
                        tail.append(line)
                    found = pattern.findall(line)
                    if found:
                        at = _when(line)
                        if at is None or at >= since:
                            inside[sid].update(found)
                        elif sid not in before or at >= before[sid][0]:
                            before[sid] = (at, found[-1])
        except OSError:
            unread += 1
            continue
        last = next((at for at in map(_when, reversed(tail)) if at is not None), None)
        if last is None or last >= since:            # no time of its own: the file's, which is within
            alive.add(sid)
    now, versions, older = _installed(base, name), collections.Counter(), 0
    for sid in alive:
        said = {v.decode() for v in inside.get(sid) or ({before[sid][1]} if sid in before else set())}
        versions.update(said or {UNKNOWN})
        older += bool(said - now)
    return {"sessions_alive": len(alive), "sessions_older": older if now else None, "plugin_versions": dict(versions),
            "transcripts_unread": unread}


# ---------------------------------------------------------------- check

FAULTS = (StoreFail, record.RecordFault, OSError, ValueError, sqlite3.Error)   # Refused is a StoreFail


def _or_none(fn, *args):
    try:
        return fn(*args)
    except FAULTS:
        return None


def _way(home):
    d = _second(home)
    return {"way": d.get("way"), "this_freeze": record.second_recorded(home)} if d else None


def check_cmd(actor: Actor, hours=24, home=None) -> dict:
    """What stands, as counts and words. It changes nothing and refuses nothing: what cannot be told is null, and a
    fault of the flag is `fault`, with ok false. `discard_would_refuse` is {word: n}, `written` among them where the
    store holds rows that only the user's `--with-written` goes over."""
    require_command(actor, "switch")
    from . import discard
    flag, fault = None, None
    try:
        flag = record.read(home)
    except record.RecordFault as e:
        fault = str(e)
    out = {"ok": fault is None, "record": flag and flag.record, "frozen": flag and flag.frozen is not None,
           "fault": fault}
    out.update(_or_none(sessions, hours) or dict.fromkeys(
        ("sessions_alive", "sessions_older", "plugin_versions", "transcripts_unread")))
    lines = _or_none(lambda: journal.lines(open_only=True, home=home))
    out["open_lines"] = None if lines is None else len(lines)
    out["second_machine"] = _or_none(_way, home) if flag and flag.store else None
    out["left_on_files"] = None if flag is None else {} if flag.record == record.FILES else \
        _or_none(core._left_on_files, home)
    try:
        out["swap_pending"] = discard.pending(home) is not None
    except FAULTS:                                   # begun, and its record not to be read
        out["swap_pending"] = True
    words = _or_none(discard.would_refuse, home)
    told = flag is not None and words is not None and not {"record-fault", "swap-pending"} & set(words)
    out["flip_pending"] = "flip-pending" in words if told else None
    out["discard_would_refuse"] = words
    return out
