"""continuity: the exact checks that a session could end now and a new one
resume from durable state alone.

Each check takes what it reads as data already loaded (an export, a list of
pull requests, what `git` printed) and returns one sentence per fault. None
of them mends anything, reads a clock or reaches the network; the script
beside the package gathers the inputs.

- `work_in_hand`: the work in hand kept in `$STATE` has changed since the
  session record in the page's store (`ordo/session`) was written: its
  count of changes, `rev`, is higher than the record's, or there is no
  record.
- `timed_jobs`: each of the sitting's timed jobs the session record names is
  missing, was made by another session (it ended with it), was made at a
  time that does not parse, or more than five days before now (the
  scheduler ends a recurring job seven days after it is made).
- `backup`: `$STATE/LAST-BACKUP` is missing, holds no time, or is older than
  the age given.
- `resolved_card`: `ordo/current`'s `next` is resolved (`resolved_at` at or
  after `put_at`) and still carries a prompt.
- `sealed`: a seal, a clean reader's (a `seal` job done, its reply) or the
  speaker's own (a file of `$SCRATCH/sealed/`), that no `grade` job not
  failed names, whose answer file is not in `$SCRATCH/answers/`, and that
  is older than the age given.
- `open_lines`: an open or put line whose `pr` names a pull request that is
  merged.
- `repository`: a worktree other than the main checkout whose branch is the
  head of a merged pull request at the commit it stands on or before it; a
  local branch, other than the main checkout's, likewise; and the main
  checkout behind its upstream.
"""

from __future__ import annotations

import datetime
import json
import os
from typing import Callable, Dict, Iterable, List, Optional

#: the sitting's timed jobs, by the names `inhand.py job` records them under
JOBS = ("bell-check", "evening-seal")
#: a timed job is made again before it is this old
JOB_DAYS = 5
LIVE = ("open", "put")


def when(value) -> Optional[datetime.datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        got = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if got.tzinfo is None:
        return None
    return got


def _hours(now: datetime.datetime, then: datetime.datetime) -> float:
    return (now - then).total_seconds() / 3600.0


def record_of(doc) -> dict:
    """A stored document as `get` saves it: itself, or itself under `data`."""
    if isinstance(doc, dict) and isinstance(doc.get("data"), dict) \
            and not any(k in doc for k in ("rev", "in_hand", "next")):
        return doc["data"]
    return doc if isinstance(doc, dict) else {}


def work_in_hand(kept: Optional[dict], record: Optional[dict]) -> List[str]:
    if kept is None:
        return []
    rev = kept.get("rev") if isinstance(kept.get("rev"), int) else 0
    if record is None:
        return ["work in hand: no session record (ordo/session) is stored; export it "
                "(inhand.py export) and send it"]
    stored = record.get("rev")
    if not isinstance(stored, int):
        return ["work in hand: the session record holds no rev; export it again and send it"]
    if rev > stored:
        return ["work in hand: change %d in $STATE is newer than the session record's "
                "change %d; export it again and send it" % (rev, stored)]
    return []


def timed_jobs(record: Optional[dict], session: Optional[str],
               now: datetime.datetime) -> List[str]:
    jobs = (record or {}).get("jobs")
    jobs = jobs if isinstance(jobs, dict) else {}
    out = []
    for name in JOBS:
        made = jobs.get(name)
        if not isinstance(made, dict):
            out.append("timed job %s: no time of its making is recorded" % name)
            continue
        at = when(made.get("made_at"))
        if at is None:
            out.append("timed job %s: its time of making %r is no time"
                       % (name, made.get("made_at")))
            continue
        if session and made.get("session") != session:
            out.append("timed job %s: made by session %s, and ended with it"
                       % (name, made.get("session") or "-"))
            continue
        if now - at > datetime.timedelta(days=JOB_DAYS):
            out.append("timed job %s: made %s, more than %d days ago; make it again"
                       % (name, made.get("made_at"), JOB_DAYS))
    return out


def backup(stamp: Optional[str], now: datetime.datetime, hours: float) -> List[str]:
    if stamp is None:
        return ["backup: no LAST-BACKUP in $STATE; run persist.py backup"]
    at = when(stamp)
    if at is None:
        return ["backup: LAST-BACKUP holds no time"]
    if _hours(now, at) > hours:
        return ["backup: the last was at %s, more than %g hours ago; run persist.py backup"
                % (stamp.strip(), hours)]
    return []


def resolved_card(current: Optional[dict]) -> List[str]:
    nxt = (current or {}).get("next")
    if not isinstance(nxt, dict):
        return []
    resolved, put = when(nxt.get("resolved_at")), when(nxt.get("put_at"))
    if resolved is None or (put is not None and resolved < put):
        return []
    prompt = nxt.get("prompt")
    if isinstance(prompt, str) and prompt.strip():
        return ["card: next was resolved at %s and still carries its prompt; write it clear "
                "(card.py clear)" % nxt.get("resolved_at")]
    return []


def sealed(jobs: Iterable[dict], files: Dict[str, datetime.datetime],
           answers: Iterable[str], now: datetime.datetime, hours: float) -> List[str]:
    """``jobs``: the board's jobs; ``files``: each file of `$SCRATCH/sealed/`
    by its path, with its time; ``answers``: the names of the files of
    `$SCRATCH/answers/`."""
    jobs = [j for j in jobs if isinstance(j, dict)]
    answered = set(answers)
    graded = set()
    for j in jobs:
        if j.get("kind") == "grade" and j.get("state") != "failed":
            got = (j.get("inputs") or {}).get("sealed")
            if isinstance(got, str):
                graded.add(os.path.normpath(got))
    seals = []
    for j in jobs:
        if j.get("kind") != "seal" or j.get("state") != "done":
            continue
        reply = (j.get("result") or {}).get("reply")
        question = (j.get("inputs") or {}).get("question")
        if not isinstance(reply, str):
            continue
        seals.append((reply, when(j.get("updated")),
                      os.path.basename(question) if isinstance(question, str) else None))
    for path, at in files.items():
        seals.append((path, at, os.path.basename(path)))
    out = []
    for path, at, answer in sorted(seals, key=lambda s: s[0]):
        if os.path.normpath(path) in graded or (answer and answer in answered):
            continue
        if at is None or _hours(now, at) > hours:
            out.append("sealed: %s has no grade and no answer after %g hours" % (path, hours))
    return out


def open_lines(records: Iterable[dict], state_of: Callable[[str], Optional[str]]) -> List[str]:
    out = []
    for rec in sorted((r for r in records if isinstance(r, dict)),
                      key=lambda r: str(r.get("id"))):
        pr = rec.get("pr")
        if rec.get("state") not in LIVE or not isinstance(pr, str) or not pr:
            continue
        if (state_of(pr) or "").upper() == "MERGED":
            out.append("line %s: its pull request %s is merged and the line is still %s"
                       % (rec.get("id"), pr, rec.get("state")))
    return out


def worktrees(porcelain: str) -> List[dict]:
    """`git worktree list --porcelain` read: each {path, branch, head}, the
    main checkout first."""
    out, current = [], {}
    for raw in porcelain.splitlines() + [""]:
        if not raw.strip():
            if current:
                out.append(current)
            current = {}
            continue
        key, _, value = raw.partition(" ")
        if key == "worktree":
            current["path"] = value
        elif key == "HEAD":
            current["head"] = value
        elif key == "branch":
            current["branch"] = value[len("refs/heads/"):] \
                if value.startswith("refs/heads/") else value
    return out


def repository(trees: List[dict], branches: Dict[str, str], merged: List[dict],
               contains: Callable[[str, str], bool], behind: Optional[int]) -> List[str]:
    """``branches``: each local branch by its tip; ``merged``: the merged
    pull requests, each with `url`, `headRefName` and `headRefOid`;
    ``contains(tip, oid)``: whether ``tip`` is ``oid`` or comes before it;
    ``behind``: how many commits the main checkout is behind its upstream."""
    def merged_pr(branch: str, tip: Optional[str]) -> Optional[str]:
        for pr in merged:
            if pr.get("headRefName") != branch or not tip:
                continue
            oid = pr.get("headRefOid")
            if isinstance(oid, str) and (oid == tip or contains(tip, oid)):
                return pr.get("url") or "#%s" % pr.get("number")
        return None

    out = []
    main = trees[0] if trees else {}
    for tree in trees[1:]:
        branch = tree.get("branch")
        url = merged_pr(branch, tree.get("head")) if branch else None
        if url:
            out.append("worktree %s: its branch %s is the head of %s, merged; remove the "
                       "worktree" % (tree.get("path"), branch, url))
    for branch in sorted(branches):
        if branch == main.get("branch"):
            continue
        url = merged_pr(branch, branches[branch])
        if url:
            out.append("branch %s: the head of %s, merged; delete it" % (branch, url))
    if behind:
        out.append("main checkout %s: %d commit(s) behind its upstream; fast-forward it"
                   % (main.get("path", "-"), behind))
    return out


def load_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
