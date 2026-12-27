"""continuity: the exact checks that a session could end now and a new one
resume from durable state alone.

Each check takes what it reads as data already loaded (an export, a list of
pull requests, what `git` printed) and returns its findings. None of them
mends anything or reads a clock; the script beside the package gathers the
inputs, and a missing, empty or unreadable input is a fault there, never a
pass.

- `work_in_hand`: the work in hand kept in `$STATE` and the session record
  in the page's store (`ordo/session`) disagree: their entries, timed jobs,
  holder or comments read differ (`hypo.inhand.content`), or the list
  changed after the record was written.
- `timed_jobs`: the session that runs the check does not hold the sitting's
  timed jobs, or is not known; or, where it holds them with a scheduler,
  either job is missing, made by another session, at a time that is no
  time or is ahead of the clock, or more than five days before now (the
  scheduler ends a recurring job seven days after it is made). Where the
  holder recorded that it has no scheduler, a standing note and no fault.
- `backup`: `$STATE/LAST-BACKUP` is missing, holds no time, is ahead of the
  clock, or is older than the age given; where a served root is set, not
  made.
- `served`: where a served root is set, its required mount is absent, it
  does not stand or is no longer private, or `$STATE` or the open
  `$SCRATCH` does not stand under it; and a standing note that the state is
  served from it and not copied.
- `resolved_card`: `ordo/current`'s `next` is resolved (`resolved_at` at or
  after `put_at`) and still carries a prompt, save while an office it
  carried is unresolved, which the speaker states and which is then a
  standing note.
- `sealed`: a seal, a clean reader's (a `seal` job done, its reply) or the
  speaker's own (a file of `$SCRATCH/sealed/`), that no `grade` job done
  names, whose answer file is not in `$SCRATCH/answers/`, and that is older
  than the age given or has no time.
- `graded`: which sealed texts of `$SCRATCH/sealed/` have their grade
  recorded, so that the close removes them: a failed one whose divergence
  note, naming its seal, stands in the notebook; an agreeing one, which the
  notebook records nothing of, once a `grade` job done gives `agrees` or
  `silent`.
- `open_lines`: an open or put line whose `pr` names a pull request that is
  merged.
- `repository`: a worktree other than the main checkout whose branch is the
  head of a merged pull request of the repository itself (not a fork's) at
  the commit it stands on or after it; a local branch, other than the main
  checkout's and the default branch, likewise; the main checkout with no
  upstream, behind its upstream, on a branch other than the default, or
  with changes not committed.
"""

from __future__ import annotations

import datetime
import json
import os
import re
from typing import Callable, Dict, Iterable, List, Optional, Tuple

#: the sitting's timed jobs, by the names `inhand.py job` records them under
JOBS = ("bell-check", "evening-seal")
#: a timed job is made again before it is this old
JOB_DAYS = 5
LIVE = ("open", "put")
#: how far ahead of the clock a time may stand and still be taken as now
SKEW = datetime.timedelta(minutes=5)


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


def work_in_hand(kept: dict, record: dict) -> List[str]:
    """``kept``: the list in `$STATE`; ``record``: the stored `ordo/session`.
    Where they differ, which is the newer is named by their times, the
    list's `changed` against the record's `at`, and the remedy is the newer
    one's: the record sent again where the list is newer, the list seeded
    from the record where the record is; never an export that would drop
    what the newer record holds."""
    from . import inhand
    changed, written = when(kept.get("changed")), when(record.get("at"))
    if written is None:
        return ["work in hand: the session record holds no time it was written at"]
    if inhand.content(kept) != inhand.content(record):
        if changed is None or written >= changed:
            return ["work in hand: the session record (ordo/session), written at %s, is newer "
                    "than the list in $STATE, changed at %s, and they differ; seed the list "
                    "from the record (inhand.py seed), then export it"
                    % (record.get("at"), kept.get("changed") or "-")]
        return ["work in hand: the list in $STATE, changed at %s, is newer than the session "
                "record (ordo/session), written at %s, and they differ; export it again and "
                "send it" % (kept.get("changed"), record.get("at"))]
    if changed is not None and changed > written:
        return ["work in hand: the list in $STATE changed at %s, after the session record "
                "was written at %s; export it again and send it"
                % (kept.get("changed"), record.get("at"))]
    return []


def restored(stamp: Optional[str], kept: Optional[dict], where: str,
             now: datetime.datetime, hours: float) -> List[str]:
    """A note while a restore is recent, within ``hours``, and, for the work
    in hand ``kept``, while the list stands unchanged since: ``stamp`` is
    RESTORED's words, `<the copy's time> <the restore's time>`."""
    if not stamp:
        return []
    parts = stamp.split()
    copy, done = (parts + ["-", "-"])[:2]
    changed, at = when(kept.get("changed")) if kept else None, when(done)
    if at is not None and (_hours(now, at) > hours
                           or (changed is not None and changed > at)):
        return []
    return ["%s: restored at %s from a copy of %s; what changed after that copy is lost"
            % (where, done, copy)]


def timed_jobs(record: dict, session: Optional[str], now: datetime.datetime
               ) -> Tuple[List[str], List[str]]:
    """The faults, and the standing notes."""
    if not session:
        return ["timed jobs: the session's id is not known (--session, or "
                "CLAUDE_CODE_SESSION_ID)"], []
    holder = record.get("holder")
    if holder != session:
        return ["timed jobs: held by session %s, not by this one; take them (inhand.py hold) "
                "and make them" % (holder or "-")], []
    if record.get("scheduler") is False:
        return [], ["timed jobs: this session holds no scheduler; the bell check and the "
                    "evening seal are not kept"]
    jobs = record.get("jobs")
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
        if at > now + SKEW:
            out.append("timed job %s: its time of making %s is ahead of the clock"
                       % (name, made.get("made_at")))
            continue
        if made.get("session") != session:
            out.append("timed job %s: made by session %s, and ended with it"
                       % (name, made.get("session") or "-"))
            continue
        if now - at > datetime.timedelta(days=JOB_DAYS):
            out.append("timed job %s: made %s, more than %d days ago; make it again"
                       % (name, made.get("made_at"), JOB_DAYS))
    return out, []


def backup(stamp: Optional[str], now: datetime.datetime, hours: float,
           in_store: bool = False) -> List[str]:
    """The fault of `$STATE`'s last backup; ``in_store``, whether the store
    holds its files as rows, no copy then being the way back."""
    if stamp is None:
        return ["backup: no LAST-BACKUP in $STATE: no backup was made of it (where it was "
                "lost and %s)" % ("made again, tools/persist.py remade state" if in_store
                                  else "a copy stands, persist.py restore state")]
    at = when(stamp)
    if at is None:
        return ["backup: LAST-BACKUP holds no time"]
    if at > now + SKEW:
        return ["backup: LAST-BACKUP's time %s is ahead of the clock" % stamp.strip()]
    if _hours(now, at) > hours:
        return ["backup: the last was at %s, more than %g hours ago; run persist.py backup"
                % (stamp.strip(), hours)]
    return []


def served(root: str, down: Optional[str], not_private: List[str],
           placed: List[Tuple[str, str, bool]], checkout: Optional[str] = None
           ) -> Tuple[List[str], List[str]]:
    """The faults, and the standing notes, of a served root ``root``:
    ``down``, why it cannot be read or written now (`hypo.state.served_down`);
    ``not_private``, why it is not private to the account; ``placed``, each
    of `$STATE` and the open `$SCRATCH` as (what, its path, whether it
    stands under the served root); ``checkout``, the checkout it stands in,
    if any. The note that the state is served is given only where each
    placed stands under it."""
    out = []
    if down:
        out.append("served root: %s; the principal is told and no state is written" % down)
    if checkout:
        out.append("served root: %s stands in the checkout %s, where nothing private may "
                   "stand" % (root, checkout))
    for why in not_private:
        out.append("served root: %s is no longer private to this account: %s" % (root, why))
    for what, path, inside in placed:
        if not inside:
            out.append("served root: %s %s is not under the served root %s; move it "
                       "(state.py move)" % (what, path, root))
    if any(not inside for _, _, inside in placed):
        return out, []
    return out, ["state is served from %s, which is itself backed up, and not copied: no "
                 "LAST-BACKUP is looked for" % root]


def resolved_card(current: dict, office_carried: bool = False
                  ) -> Tuple[List[str], List[str]]:
    """The faults, and the standing notes."""
    nxt = current.get("next")
    if not isinstance(nxt, dict):
        return [], []
    resolved, put = when(nxt.get("resolved_at")), when(nxt.get("put_at"))
    if resolved is None or (put is not None and resolved < put):
        return [], []
    prompt = nxt.get("prompt")
    if not (isinstance(prompt, str) and prompt.strip()):
        return [], []
    if office_carried and nxt.get("asks") is not False:
        return [], ["card: next was resolved at %s and keeps its prompt while an office it "
                    "carried is unresolved; written clear once it is" % nxt.get("resolved_at")]
    return ["card: next was resolved at %s and still carries its prompt; write it clear "
            "(card.py clear)" % nxt.get("resolved_at")], []


#: the grades of a prediction that did not fail
AGREEING = ("agrees", "silent")
#: every grade the grader gives, the longer first where one opens another
GRADES = ("diverges in part", "diverges", "verdict only", "short of the edge",
          "agrees", "silent")


def grade_of(words: str) -> Optional[str]:
    """The grade a grader's reply gives: its leading words, as the grader
    writes them (the grade, a sentence of reason, a last line `status:
    ok`), quotes and emphasis aside; None where it gives none, or does not
    end `status: ok`."""
    rows = [r.strip() for r in (words or "").splitlines() if r.strip()]
    if not rows or rows[-1] != "status: ok":
        return None
    head = re.sub(r"[`*_\"']", "", rows[0]).lower().strip()
    head = re.sub(r"^[\s>#-]+", "", head)
    head = re.sub(r"^(the\s+)?grade(\s+is)?\s*:?\s*", "", head)
    for grade in GRADES:
        rest = head[len(grade):]
        if head.startswith(grade) and (not rest or re.match(r"^\s*[.:;,)\u2014-]|^\s*$",
                                                            rest)):
            return grade
    return None


def _grades(jobs: List[dict]) -> Dict[str, Optional[str]]:
    """Each sealed text a `grade` job done names, by its path, with the
    grade its reply gives: the reply file the board names, read by
    `grade_of`, or the reply's own words where it names no file."""
    out: Dict[str, Optional[str]] = {}
    for j in jobs:
        if j.get("kind") != "grade" or j.get("state") != "done":
            continue
        got = (j.get("inputs") or {}).get("sealed")
        reply = (j.get("result") or {}).get("reply")
        if not isinstance(got, str) or not isinstance(reply, str):
            continue
        words = reply
        if os.path.isabs(reply):
            try:
                with open(reply, encoding="utf-8") as fh:
                    words = fh.read()
            except OSError:
                words = ""
        out[os.path.normpath(got)] = grade_of(words)
    return out


def sealed(jobs: Iterable[dict], files: Dict[str, Optional[datetime.datetime]],
           answers: Iterable[str], now: datetime.datetime, hours: float) -> List[str]:
    """``jobs``: the board's jobs; ``files``: each file of `$SCRATCH/sealed/`
    by its path, with its time; ``answers``: the names of the files of
    `$SCRATCH/answers/`."""
    jobs = [j for j in jobs if isinstance(j, dict)]
    answered = set(answers)
    graded_ = set(_grades(jobs))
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
        if os.path.normpath(path) in graded_ or (answer and answer in answered):
            continue
        if at is None or _hours(now, at) > hours:
            out.append("sealed: %s has no grade and no answer after %g hours" % (path, hours))
    return out


def graded(jobs: Iterable[dict], files: Iterable[str], recorded: Iterable[str],
           sitting: str) -> Tuple[List[str], List[str]]:
    """Of the sealed texts, those whose grade is recorded, and those left.
    ``files``: the speaker's own, `$SCRATCH/sealed/<seal>.md`, whose seal
    in the notebook is `<sitting>-<seal>`, and each clean reader's, the
    reply of a `seal` job done, whose seal is the job's id. ``recorded``:
    the seals the notebook's prediction notes name. A sealed text is
    recorded where its seal's note stands in the notebook, or where a
    `grade` job done over it gives `agrees` or `silent`, of which the
    notebook records nothing."""
    jobs = [j for j in jobs if isinstance(j, dict)]
    grades = _grades(jobs)
    noted = set(recorded)
    seals = {}
    for path in files:
        seals[os.path.normpath(path)] = "%s-%s" % (
            sitting, os.path.splitext(os.path.basename(path))[0])
    for j in jobs:
        reply = (j.get("result") or {}).get("reply")
        if j.get("kind") == "seal" and j.get("state") == "done" and isinstance(reply, str) \
                and isinstance(j.get("id"), str):
            seals[os.path.normpath(reply)] = j["id"]
    done, left = [], []
    for path in sorted(seals):
        if seals[path] in noted or grades.get(path) in AGREEING:
            done.append(path)
        else:
            left.append(path)
    return done, left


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
               contains: Callable[[str, str], bool], behind: Optional[int],
               default: Optional[str] = None, dirty: bool = False) -> List[str]:
    """``branches``: each local branch by its tip; ``merged``: the merged
    pull requests, each with `url`, `headRefName`, `headRefOid` and
    `isCrossRepository`; ``contains(tip, oid)``: whether ``tip`` is ``oid``
    or comes before it; ``behind``: how many commits the main checkout is
    behind its upstream, None where it has none; ``default``: the
    repository's default branch; ``dirty``: the main checkout holds changes
    not committed."""
    def merged_pr(branch: str, tip: Optional[str]) -> Optional[str]:
        if not branch or not tip or branch == default:
            return None
        for pr in merged:
            if pr.get("headRefName") != branch or pr.get("isCrossRepository"):
                continue
            oid = pr.get("headRefOid")
            if isinstance(oid, str) and (oid == tip or contains(tip, oid)):
                return pr.get("url") or "#%s" % pr.get("number")
        return None

    out = []
    main = trees[0] if trees else {}
    for tree in trees[1:]:
        branch = tree.get("branch")
        url = merged_pr(branch, tree.get("head"))
        if url:
            out.append("worktree %s: its branch %s is the head of %s, merged"
                       % (tree.get("path"), branch, url))
    for branch in sorted(branches):
        if branch == main.get("branch"):
            continue
        url = merged_pr(branch, branches[branch])
        if url:
            out.append("branch %s: the head of %s, merged" % (branch, url))
    where = main.get("path", "-")
    if default and main.get("branch") != default:
        out.append("main checkout %s: stands on %s, not on %s"
                   % (where, main.get("branch") or "a detached head", default))
    if dirty:
        out.append("main checkout %s: holds changes not committed" % where)
    if behind is None:
        out.append("main checkout %s: no upstream to compare with" % where)
    elif behind:
        out.append("main checkout %s: %d commit(s) behind its upstream" % (where, behind))
    return out


def load_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
