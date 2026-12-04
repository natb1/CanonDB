"""reload: whether the plugin copy running is at or after a commit.

When a build is merged, the speaker puts the reload of the plugin to the
principal as a `work` action on the page, the merge's commit in its
`next.reload`. A session that resumes a sitting asks whether that reload
was made, and this module answers it from the copy of the plugin a tool
runs from, never from anyone's word:

- **the copy running** is the plugin's root this module stands under. The
  skill runs every tool by `${CLAUDE_PLUGIN_ROOT}/tools/`, so that root is
  the copy the session loaded. Its commit is read in one of two ways: where
  the root is the top of a git checkout, its `HEAD` (changes not committed
  are not read); where it is a directory of the harness's plugin cache, its
  name, which is the first twelve characters of the commit it was installed
  from. Where neither holds, what runs cannot be told.
- **at or after** is a question of history, and asked of git: the commit
  asked for is the running one, or an ancestor of it
  (`git merge-base --is-ancestor`). A cache directory holds no history, so
  the question goes to a repository that holds both commits, the first of:
  one named (`--repo`); the running root, where it is a checkout; the
  marketplace's clone beside the cache, `<plugins>/marketplaces/<name>` for
  a root at `<plugins>/cache/<name>/<plugin>/<commit>`; and the checkout the
  shell stands in. A commit not yet fetched there is not known there. Where
  the two are the same commit, by their common prefix of at least seven
  characters, no repository is asked.

The answer is `yes` or `no` with what was found, or a refusal that says
why it cannot be told. Nothing here fetches, writes or reaches the network.
"""

from __future__ import annotations

import os
import re
import subprocess
from typing import List, Optional, Tuple

#: a commit's id as one may be given or read: seven to forty hex digits
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")
#: the name the harness's cache gives an installed copy: a commit's twelve
CACHED = re.compile(r"^[0-9a-f]{12}$")
#: how long one call of git may take
TIMEOUT = 30


class Refused(ValueError):
    pass


def plugin_root() -> str:
    """The plugin's root this module stands under, its links resolved."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


def _git(repo: str, *args: str) -> Tuple[int, str]:
    try:
        done = subprocess.run(["git", "-C", repo] + list(args), capture_output=True,
                              text=True, timeout=TIMEOUT,
                              env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return done.returncode, done.stdout.strip()


def toplevel(path: str) -> Optional[str]:
    """The top of the git checkout ``path`` stands in, or None."""
    if not os.path.isdir(path):
        return None
    code, out = _git(path, "rev-parse", "--show-toplevel")
    return os.path.realpath(out) if code == 0 and out else None


def running(root: str) -> Tuple[str, str]:
    """The commit of the copy at ``root``, and how it was read. Refused
    where it cannot be told."""
    if toplevel(root) == os.path.realpath(root):
        code, out = _git(root, "rev-parse", "--verify", "HEAD^{commit}")
        if code == 0 and COMMIT.match(out):
            return out, "the checkout's HEAD at %s" % root
        raise Refused("%s is a checkout whose HEAD cannot be read" % root)
    name = os.path.basename(os.path.realpath(root))
    if CACHED.match(name):
        return name, "the name of the plugin cache's directory %s" % root
    raise Refused("%s is neither a git checkout nor a directory of the plugin cache named "
                  "by a commit, so the commit running cannot be told" % root)


def marketplace(root: str) -> Optional[str]:
    """The marketplace's clone for a root in the harness's plugin cache,
    `<plugins>/cache/<name>/<plugin>/<commit>`: `<plugins>/marketplaces/<name>`,
    where it stands; else None."""
    real = os.path.realpath(root)
    plugin = os.path.dirname(real)
    name = os.path.dirname(plugin)
    cache = os.path.dirname(name)
    if os.path.basename(cache) != "cache":
        return None
    clone = os.path.join(os.path.dirname(cache), "marketplaces", os.path.basename(name))
    return clone if os.path.isdir(clone) else None


def candidates(root: str, repo: Optional[str], cwd: Optional[str]) -> List[str]:
    """The repositories asked, in order, each once."""
    out: List[str] = []
    for path in (repo, root if toplevel(root) else None, marketplace(root),
                 toplevel(cwd) if cwd else None):
        if path and os.path.isdir(path):
            real = os.path.realpath(path)
            if real not in out:
                out.append(real)
    return out


def _resolve(repo: str, rev: str) -> Optional[str]:
    code, out = _git(repo, "rev-parse", "--verify", "--quiet", rev + "^{commit}")
    return out if code == 0 and COMMIT.match(out) else None


def check(commit: str, root: Optional[str] = None, repo: Optional[str] = None,
          cwd: Optional[str] = None) -> Tuple[bool, List[str]]:
    """Whether the copy at ``root`` (the one running by default) is at or
    after ``commit``: (the answer, the lines saying what was found).
    Refused where it cannot be told."""
    commit = (commit or "").strip().lower()
    if not COMMIT.match(commit):
        raise Refused("%r is not a commit's id of seven to forty hex digits" % commit)
    root = os.path.realpath(root or plugin_root())
    if repo and toplevel(repo) is None:
        raise Refused("%s is not a git checkout" % repo)
    have, how = running(root)
    said = ["The copy running is %s, read from %s." % (have, how)]
    n = min(len(have), len(commit))
    if have[:n] == commit[:n]:
        said.append("It is the commit %s asked for." % commit)
        return True, said
    asked = candidates(root, repo, cwd)
    for place in asked:
        mine, theirs = _resolve(place, have), _resolve(place, commit)
        if not (mine and theirs):
            said.append("%s does not hold %s." % (place, " and ".join(
                c for c, r in ((have, mine), (commit, theirs)) if not r)))
            continue
        code, _ = _git(place, "merge-base", "--is-ancestor", theirs, mine)
        if code == 0:
            said.append("In %s, %s is an ancestor of %s: the copy running is after it."
                        % (place, theirs[:12], mine[:12]))
            return True, said
        if code == 1:
            said.append("In %s, %s is not an ancestor of %s: the copy running is not at or "
                        "after it." % (place, theirs[:12], mine[:12]))
            return False, said
        said.append("%s could not compare the two." % place)
    raise Refused(" ".join(said[1:] + [
        "No repository at hand holds both %s and %s%s, so whether the copy running is at or "
        "after it cannot be told; fetch the repository, or name one with --repo"
        % (have, commit, " (asked: %s)" % ", ".join(asked) if asked else "")]))


def of_card(current) -> str:
    """The commit a stored `ordo/current` (as `get` saves it) asks a reload
    of, `next.reload`; Refused where it asks none."""
    if isinstance(current, dict) and isinstance(current.get("data"), dict) \
            and "next" not in current:
        current = current["data"]
    nxt = current.get("next") if isinstance(current, dict) else None
    got = nxt.get("reload") if isinstance(nxt, dict) else None
    if not isinstance(got, str) or not got.strip():
        raise Refused("the card's next carries no reload: it asks for no reload of the plugin")
    return got.strip()
