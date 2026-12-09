"""reload: whether the plugin copy running is at or after a commit.

When a build is merged, the speaker puts the reload of the plugin to the
principal as a `work` action on the page, the merge's full commit id in its
`next.reload`. A session that resumes a sitting asks whether that reload
was made, and this module answers it from the copy of the plugin a tool
runs from, never from anyone's word:

- **the copy running** is the plugin's root this module stands under. The
  skill runs every tool by `${CLAUDE_PLUGIN_ROOT}/tools/`, so that root is
  the copy the session loaded. Where the root sits in the harness's plugin
  cache, `cache/<marketplace>/<plugin>/<twelve hex>`, the directory's name is
  the first twelve characters of the commit it was installed from, and it is
  the copy loaded: what is there never changes under the session. Where the
  root is the top of a git checkout, its live `HEAD` is never what the
  session runs: a checkout moves under a session that loaded it. What
  answers is the commit the session-start hook recorded as that root's
  `HEAD` when this session started (``started``: a startup or a resume, the
  two that load the plugin afresh), and only where the session started from
  that root after the action was put (``put_at``). Where neither holds,
  what runs cannot be told.
- **at or after** is a question of history, asked of git in this order:
  (a) the copy running is the commit named, by the commit's first twelve
  characters against the cache's name, or the whole id against `HEAD`;
  (b) a repository at hand with whole history holds both, and the one is an
  ancestor of the other (`git merge-base --is-ancestor`): one named
  (`--repo`), the running root where it is a checkout, the marketplace's
  clone beside the cache, the checkout the shell stands in; a shallow one is
  passed over, since its ancestry is cut; (c) where neither settles it, a
  temporary bare clone of the marketplace clone's own remote, without
  blobs or trees (`--filter=tree:0`, the URL after `--`), made under a time
  limit of ``CLONE_TIMEOUT`` seconds into a temporary directory removed
  after, its git started in a process group of its own and killed whole,
  the directory removed, where the limit passes or the tool is ended by
  SIGTERM or SIGINT; the marketplace clone and the cache never touched;
  (d) a refusal saying what was tried. A clone that fails, the network
  among it, is a refusal and never a `no`.

Every call of git runs with the variables that would point it at another
repository (``REDIRECTING``) taken out of its environment, and with no
prompt for credentials.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
from typing import List, Optional, Tuple

#: a commit's whole id, as the card carries it and the check is asked of
FULL = re.compile(r"^[0-9a-f]{40}$")
#: the name the harness's cache gives an installed copy: a commit's twelve
CACHED = re.compile(r"^[0-9a-f]{12}$")
#: how long one call of git may take, and the temporary clone
TIMEOUT, CLONE_TIMEOUT = 30, 60
#: how long the session-start hook gives git to read a checkout's HEAD
HOOK_TIMEOUT = 3
#: the variables that point git at another repository than the one asked
REDIRECTING = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
               "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE",
               "GIT_PREFIX", "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM",
               "GIT_QUARANTINE_PATH", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE",
               "GIT_REPLACE_REF_BASE", "GIT_NO_REPLACE_OBJECTS")
#: where the session-start hook records a session's start, in the session's
#: directory of the brief's
STARTED = "started.json"


class Refused(ValueError):
    pass


def plugin_root() -> str:
    """The plugin's root this module stands under, its links resolved."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


def git_env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in REDIRECTING}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _git(repo: Optional[str], *args: str, timeout: int = TIMEOUT) -> Tuple[int, str]:
    cmd = ["git"] + (["-C", repo] if repo else []) + list(args)
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              env=git_env())
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return done.returncode, done.stdout.strip()


def toplevel(path: Optional[str]) -> Optional[str]:
    """The top of the git checkout ``path`` stands in, or None."""
    if not path or not os.path.isdir(path):
        return None
    code, out = _git(path, "rev-parse", "--show-toplevel")
    return os.path.realpath(out) if code == 0 and out else None


def cache_parts(root: str) -> Optional[Tuple[str, str]]:
    """For a root in the cache's layout, `<plugins>/cache/<marketplace>/
    <plugin>/<twelve hex>`, the plugins directory and the marketplace's
    name; else None."""
    real = os.path.realpath(root)
    plugin = os.path.dirname(real)
    market = os.path.dirname(plugin)
    cache = os.path.dirname(market)
    if not CACHED.match(os.path.basename(real)) or os.path.basename(cache) != "cache":
        return None
    return os.path.dirname(cache), os.path.basename(market)


def running(root: str) -> Tuple[str, str, bool]:
    """The commit of the copy at ``root``, how it was read, and whether it is
    a checkout (which moves under a session). Refused where it cannot be
    told."""
    if cache_parts(root):
        return os.path.basename(os.path.realpath(root)), \
            "the name of the plugin cache's directory %s" % root, False
    if toplevel(root) == os.path.realpath(root):
        code, out = _git(root, "rev-parse", "--verify", "HEAD^{commit}")
        if code == 0 and FULL.match(out):
            return out, "the checkout's HEAD at %s" % root, True
        raise Refused("%s is a checkout whose HEAD cannot be read" % root)
    raise Refused("%s is neither a git checkout nor a directory of the plugin cache "
                  "(cache/<marketplace>/<plugin>/<commit>), so the commit running cannot be "
                  "told" % root)


def marketplace(root: str) -> Optional[str]:
    """The marketplace's clone for a root in the cache's layout,
    `<plugins>/marketplaces/<name>`, where it stands; else None."""
    got = cache_parts(root)
    if not got:
        return None
    clone = os.path.join(got[0], "marketplaces", got[1])
    return clone if os.path.isdir(clone) else None


def candidates(root: str, repo: Optional[str], cwd: Optional[str]) -> List[str]:
    """The repositories at hand, in order, each once."""
    out: List[str] = []
    for path in (repo, root if toplevel(root) else None, marketplace(root), toplevel(cwd)):
        if path and os.path.isdir(path):
            real = os.path.realpath(path)
            if real not in out:
                out.append(real)
    return out


def shallow(repo: str) -> bool:
    code, out = _git(repo, "rev-parse", "--is-shallow-repository")
    return code != 0 or out != "false"


def _resolve(repo: str, rev: str) -> Optional[str]:
    code, out = _git(repo, "rev-parse", "--verify", "--quiet", rev + "^{commit}")
    return out if code == 0 and FULL.match(out) else None


def _ask(place: str, have: str, commit: str, said: List[str]) -> Optional[bool]:
    """Ask one repository with whole history; None where it cannot settle."""
    mine, theirs = _resolve(place, have), _resolve(place, commit)
    if not (mine and theirs):
        said.append("%s does not hold %s." % (place, " and ".join(
            c for c, r in ((have, mine), (commit, theirs)) if not r)))
        return None
    code, _ = _git(place, "merge-base", "--is-ancestor", theirs, mine)
    if code == 0:
        said.append("In %s, %s is an ancestor of %s: the copy running is at or after it."
                    % (place, theirs[:12], mine[:12]))
        return True
    if code == 1:
        said.append("In %s, %s is not an ancestor of %s: the copy running is not at or "
                    "after it." % (place, theirs[:12], mine[:12]))
        return False
    said.append("%s could not compare the two." % place)
    return None


def remote_of(clone: Optional[str]) -> Optional[str]:
    if not clone:
        return None
    code, out = _git(clone, "remote", "get-url", "origin")
    return out if code == 0 and out else None


def _kill(proc) -> None:
    """End a child started in a process group of its own, the group whole."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.SubprocessError:
        pass


def _clone(url: str, bare: str, where: str) -> int:
    """Run the temporary clone, its git in a group of its own, under the time
    limit; on SIGTERM or SIGINT the group is killed and ``where`` removed
    before the tool ends. Returns git's exit code, or 124 past the limit."""
    proc = subprocess.Popen(["git", "clone", "--quiet", "--bare", "--no-tags",
                             "--filter=tree:0", "--", url, bare],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env=git_env(), start_new_session=True)

    def stop(signum, _frame):
        _kill(proc)
        shutil.rmtree(where, ignore_errors=True)
        raise SystemExit(128 + signum)

    before = {}
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            before[sig] = signal.signal(sig, stop)
        except ValueError:  # not the main thread: the limit still holds
            pass
    try:
        return proc.wait(timeout=CLONE_TIMEOUT)
    except subprocess.TimeoutExpired:
        _kill(proc)
        return 124
    finally:
        for sig, old in before.items():
            signal.signal(sig, old)
        if proc.poll() is None:
            _kill(proc)


def _fetched(url: str, have: str, commit: str, said: List[str]) -> Optional[bool]:
    """A temporary bare clone of ``url`` without blobs or trees, asked and
    removed; None where it cannot be made or cannot settle."""
    where = tempfile.mkdtemp(prefix="principal-reload-")
    try:
        bare = os.path.join(where, "clone.git")
        code = _clone(url, bare, where)
        if code != 0:
            said.append("A temporary clone of %s could not be made (%s)." % (
                url, "past the limit of %d seconds" % CLONE_TIMEOUT if code == 124
                else "no network, or the remote refused"))
            return None
        said.append("A temporary clone of %s was made and removed after." % url)
        return _ask(bare, have, commit, said)
    finally:
        shutil.rmtree(where, ignore_errors=True)


def _when(value) -> Optional[datetime.datetime]:
    if not isinstance(value, str):
        return None
    try:
        got = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return got if got.tzinfo is not None else None


def started(brief_dir: Optional[str], session: Optional[str]) -> Optional[dict]:
    """What the session-start hook recorded of ``session``'s start, or None."""
    from . import inhand
    where = inhand.session_dir(brief_dir, session) if brief_dir else None
    if not where:
        return None
    try:
        with open(os.path.join(where, STARTED), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def head_of(root: str, timeout: int = TIMEOUT) -> Optional[str]:
    """The whole commit id of the checkout's HEAD at ``root``, where ``root``
    is the top of a checkout; else None. One call of git, within
    ``timeout`` seconds; a failure or a time out is None. The session-start
    hook records it, with a limit of ``HOOK_TIMEOUT``."""
    code, out = _git(root, "rev-parse", "--show-toplevel", "HEAD^{commit}", timeout=timeout)
    lines = out.splitlines()
    if code != 0 or len(lines) != 2 or os.path.realpath(lines[0]) != os.path.realpath(root) \
            or not FULL.match(lines[1]):
        return None
    return lines[1]


def _loaded(root: str, put_at: Optional[str], start: Optional[dict]) -> Tuple[str, str]:
    """For a checkout: the commit this session loaded, as the session-start
    hook recorded it, and the words saying so; refused unless the session
    started from ``root`` after ``put_at`` and its commit was recorded."""
    put = _when(put_at)
    if put is None:
        raise Refused("the copy running is a checkout, whose HEAD moves under a session that "
                      "loaded it earlier; the action's put_at (--put-at) is needed to tell "
                      "whether this session loaded its plugin after the action was put")
    at = _when((start or {}).get("at"))
    if at is None or os.path.realpath(str(start.get("root") or "")) != os.path.realpath(root):
        raise Refused("no start of this session from %s is recorded, so whether it loaded its "
                      "plugin after the action was put cannot be told" % root)
    if at <= put:
        raise Refused("this session loaded its plugin at %s, before the action was put at %s: "
                      "the checkout's HEAD is not what the session runs" % (start["at"], put_at))
    head = start.get("head")
    if not (isinstance(head, str) and FULL.match(head)):
        raise Refused("the start of this session recorded no commit of %s, so what it loaded "
                      "cannot be told" % root)
    return head, ("This session started from %s at %s, after the action was put at %s, and "
                  "loaded %s, the HEAD recorded then; the live HEAD is not read."
                  % (root, start["at"], put_at, head))


def check(commit: str, root: Optional[str] = None, repo: Optional[str] = None,
          cwd: Optional[str] = None, put_at: Optional[str] = None,
          start: Optional[dict] = None, fetch: bool = True) -> Tuple[bool, List[str]]:
    """Whether the copy at ``root`` (the one running by default) is at or
    after ``commit``, a whole commit id: (the answer, the lines saying what
    was found). Refused where it cannot be told."""
    commit = (commit or "").strip().lower()
    if not FULL.match(commit):
        raise Refused("%r is not a commit's whole id of forty hex digits" % commit)
    root = os.path.realpath(root or plugin_root())
    if repo and toplevel(repo) is None:
        raise Refused("%s is not a git checkout" % repo)
    have, how, checkout = running(root)
    if checkout:
        have, words = _loaded(root, put_at, start)
        said = ["The copy running is %s, read from the start of this session from the "
                "checkout %s." % (have, root), words]
    else:
        said = ["The copy running is %s, read from %s." % (have, how)]
        said.append("The cache's directory is the copy the session loaded, so when the session "
                    "started is not asked.")
    if commit.startswith(have):
        said.append("It is the commit %s asked for." % commit)
        return True, said
    tried = []
    for place in candidates(root, repo, cwd):
        tried.append(place)
        if shallow(place):
            said.append("%s is shallow, its history cut, and is passed over." % place)
            continue
        got = _ask(place, have, commit, said)
        if got is not None:
            return got, said
    url = remote_of(marketplace(root))
    if fetch and url:
        tried.append("a temporary clone of %s" % url)
        got = _fetched(url, have, commit, said)
        if got is not None:
            return got, said
    raise Refused(" ".join(said + [
        "Whether the copy running is at or after %s cannot be told (tried: %s)."
        % (commit, ", ".join(tried) or "nothing")]))


def of_card(current) -> Tuple[str, Optional[str]]:
    """The commit a stored `ordo/current` (as `get` saves it) asks a reload
    of, `next.reload`, and the action's `put_at`; Refused where it asks
    none."""
    if isinstance(current, dict) and isinstance(current.get("data"), dict) \
            and "next" not in current:
        current = current["data"]
    nxt = current.get("next") if isinstance(current, dict) else None
    got = nxt.get("reload") if isinstance(nxt, dict) else None
    if not isinstance(got, str) or not got.strip():
        raise Refused("the card's next carries no reload: it asks for no reload of the plugin")
    put = nxt.get("put_at")
    return got.strip(), put if isinstance(put, str) else None


# --- the writes a yes owes, made ready -------------------------------------

#: the files `check --write` makes, in the order the speaker sends them
RESOLVE, CLEAR = "resolve.json", "clear.json"


def resolution(current, now: datetime.datetime, rule_doc=None, ticks=None
               ) -> Tuple[dict, List[str]]:
    """On a `yes`, the writes of `ordo/current` the reload owes, each
    passing `card.check` at ``now``: ``resolve.json``, `next.resolved_at`
    and `updated` the clock; and ``clear.json``, what `card.clear` prints
    for the card once resolved, with the same `updated`, only where no
    office the action carried is unresolved by the Rule and the day's
    marks. Returns ({file name: write}, what was said). Writes nothing
    where `resolved_at` already stands, nor where the clock is before the
    action's `put_at`: that card was written ahead of the clock."""
    from . import card
    said: List[str] = []
    stored = current
    if isinstance(stored, dict) and isinstance(stored.get("data"), dict) \
            and "next" not in stored:
        stored = stored["data"]
    nxt = stored.get("next") if isinstance(stored, dict) else None
    if not isinstance(nxt, dict):
        return {}, ["written: nothing: the card has no next"]
    at = card.clock_text(now)
    put = _when(nxt.get("put_at"))
    res = _when(nxt.get("resolved_at"))
    if res is not None and (put is None or res >= put):
        return {}, ["written: nothing: next.resolved_at %s already stands; where the action "
                    "still shows, card.py clear writes it clear (page.md)" % nxt["resolved_at"]]
    if put is not None and now < put:
        return {}, ["written: nothing: the clock, %s, is before the action's put_at, %s, so "
                    "resolved_at cannot be written yet; that card was written ahead of the "
                    "clock, and the write can be made from %s on" % (at, nxt["put_at"],
                                                                     nxt["put_at"])]
    out = {}
    resolve = {"next": {"resolved_at": at}, "updated": at}
    findings = card.check(resolve, now)
    if findings:
        return {}, ["written: nothing: %s would be refused: %s" % (RESOLVE, "; ".join(findings))]
    out[RESOLVE] = resolve
    said.append("written: %s, next.resolved_at %s: send it first, as an update of ordo/current"
                % (RESOLVE, at))
    if rule_doc is None:
        said.append("not written: %s: no Rule was given (--rule), so whether an office the "
                    "action carried is unresolved cannot be read; clear it once none is "
                    "(page.md)" % CLEAR)
        return out, said
    resolved = json.loads(json.dumps(stored))
    resolved["next"]["resolved_at"] = at
    got = card.carried(resolved, rule_doc, ticks, now)
    left = [(b, items) for b, items in got["carry"] if items]
    if left:
        said.append("not written: %s: the action carried %s, with %d item(s) of the "
                    "principal's unresolved; the office comes next, and the action is written "
                    "clear once none is (page.md)" % (
                        CLEAR, " and ".join("the %s bell" % b.at for b, _ in left),
                        sum(len(items) for _, items in left)))
        return out, said
    write, findings = card.clear(resolved, at)
    if not findings:
        findings = card.check(write, now)
    if findings:
        said.append("not written: %s: %s" % (CLEAR, "; ".join(findings)))
        return out, said
    out[CLEAR] = write
    said.append("written: %s: send it second, where nothing is put as next in the same round "
                "(page.md)" % CLEAR)
    return out, said
