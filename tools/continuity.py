#!/usr/bin/env python3
"""continuity.py check [inputs] — the exact checks that a session could end now and a new one resume from durable state alone.

    continuity.py check [--state DIR] [--session-record FILE] [--session ID]
                        [--current FILE] [--lines DIR] [--board DIR]
                        [--scratch DIR] [--repo DIR] [--fetch] [--prs FILE]
                        [--seal-age HOURS] [--backup-age HOURS] [--now T]

Each check runs only where its inputs are given, and prints one line per
fault, `FAULT: …`; a check that could not be made prints `UNCHECKED: …`.
Where neither is printed it prints `ok`, with the checks made. Exit 0 on
`ok`, 1 otherwise, 2 on an input that cannot be read.

- `--state` (`$STATE`) with `--session-record` (the stored `ordo/session`,
  as `get` saves it): the work in hand newer than its export. `--state`
  alone: the last backup (`$STATE/LAST-BACKUP`) missing or older than
  `--backup-age` hours (24 by default).
- `--session-record` with `--session` (the session's id, by default
  `$CLAUDE_CODE_SESSION_ID`): each timed job, `bell-check` and
  `evening-seal`, with no time of making recorded, made by another session,
  or made more than five days before now.
- `--current` (the stored `ordo/current`): a resolved card whose `next`
  still carries a prompt.
- `--board` (`$SCRATCH/speaker/board`) with `--scratch` (`$SCRATCH`): a
  sealed prediction with no grade job and no answer after `--seal-age`
  hours (24 by default).
- `--lines` (`$SCRATCH/speaker/lines`): an open or put line whose `pr` is a
  merged pull request.
- `--repo` (the main checkout of the skill's repository): a worktree or a
  local branch whose pull request is merged at its tip, and the main
  checkout behind its upstream (`--fetch` runs `git fetch` first).

The pull requests are read with `gh` in `--repo` (`gh pr list --state
merged`, and `gh pr view` for a line's `pr` not among them), or from
`--prs`, a JSON list of objects with `url`, `state`, `headRefName` and
`headRefOid`, in place of `gh`. `--now` is an ISO 8601 time, the clock by
default. Nothing is mended and nothing is written.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import cli, continuity, inhand, lines, state  # noqa: E402

cli.quiet_pipe()


class Unreadable(Exception):
    pass


def _load(path: str):
    try:
        return continuity.load_json(path)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise Unreadable("%s cannot be read: %s" % (path, exc))


def _run(argv, cwd):
    done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise RuntimeError("%s: %s" % (" ".join(argv[:3]), (done.stderr or "").strip()[:200]))
    return done.stdout


class PullRequests:
    """The pull requests, from `--prs` or from `gh` in the repository."""

    FIELDS = "url,number,state,headRefName,headRefOid"

    def __init__(self, given, repo):
        self.given, self.repo, self._merged, self.unchecked = given, repo, None, []

    def merged(self):
        if self._merged is None:
            if self.given is not None:
                self._merged = [p for p in self.given if (p.get("state") or "").upper()
                                == "MERGED"]
            else:
                self._merged = json.loads(_run(["gh", "pr", "list", "--state", "merged",
                                                "--limit", "200", "--json", self.FIELDS],
                                               self.repo))
        return self._merged

    def state_of(self, url):
        if self.given is not None:
            for p in self.given:
                if p.get("url") == url:
                    return p.get("state")
            return None
        try:
            for p in self.merged() if self.repo else []:
                if p.get("url") == url:
                    return p.get("state") or "MERGED"
            return json.loads(_run(["gh", "pr", "view", url, "--json", "url,state"],
                                   self.repo or os.getcwd())).get("state")
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            self.unchecked.append("line pull request %s: %s" % (url, exc))
            return None


def _repository(repo, prs, fetch):
    git = ["git", "-C", repo]
    if fetch:
        _run(git + ["fetch", "--quiet"], repo)
    trees = continuity.worktrees(_run(git + ["worktree", "list", "--porcelain"], repo))
    branches = {}
    for row in _run(git + ["for-each-ref", "--format=%(refname:short) %(objectname)",
                           "refs/heads"], repo).splitlines():
        name, _, tip = row.partition(" ")
        if name:
            branches[name] = tip
    main = trees[0]["path"] if trees else repo
    behind = None
    done = subprocess.run(["git", "-C", main, "rev-list", "--count", "HEAD..@{upstream}"],
                          capture_output=True, text=True, timeout=60)
    if done.returncode == 0 and done.stdout.strip().isdigit():
        behind = int(done.stdout.strip())

    def contains(tip, oid):
        return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", tip, oid],
                              capture_output=True, timeout=60).returncode == 0

    return continuity.repository(trees, branches, prs.merged(), contains, behind)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("check")
    p.add_argument("--state")
    p.add_argument("--session-record")
    p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    p.add_argument("--current")
    p.add_argument("--lines")
    p.add_argument("--board")
    p.add_argument("--scratch")
    p.add_argument("--repo")
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--prs")
    p.add_argument("--seal-age", type=float, default=24.0)
    p.add_argument("--backup-age", type=float, default=24.0)
    p.add_argument("--now")
    args = ap.parse_args(argv)
    now = continuity.when(args.now) if args.now else \
        datetime.datetime.now(datetime.timezone.utc)
    if now is None:
        print("REFUSED: --now is not an ISO 8601 time with its offset", file=sys.stderr)
        return 2
    faults, unchecked, made = [], [], []
    try:
        record = None
        if args.session_record:
            got = _load(args.session_record)
            record = continuity.record_of(got) if got is not None else None
        if args.state:
            kept = inhand.load(args.state) if os.path.isfile(inhand.path_of(args.state)) \
                else None
            if args.session_record:
                faults += continuity.work_in_hand(kept, record)
                made.append("work in hand")
            try:
                with open(os.path.join(args.state, state.LAST_BACKUP), encoding="utf-8") as fh:
                    stamp = fh.read()
            except FileNotFoundError:
                stamp = None
            faults += continuity.backup(stamp, now, args.backup_age)
            made.append("backup")
        if args.session_record:
            faults += continuity.timed_jobs(record, args.session, now)
            made.append("timed jobs")
        if args.current:
            got = _load(args.current)
            faults += continuity.resolved_card(continuity.record_of(got))
            made.append("card")
        if args.board and args.scratch:
            base = os.path.join(args.board, "jobs")
            jobs = []
            for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
                if name.endswith(".json"):
                    jobs.append(_load(os.path.join(base, name)))
            files = {}
            sealed_dir = os.path.join(args.scratch, "sealed")
            for name in sorted(os.listdir(sealed_dir)) if os.path.isdir(sealed_dir) else []:
                path = os.path.join(sealed_dir, name)
                if os.path.isfile(path):
                    files[path] = datetime.datetime.fromtimestamp(os.path.getmtime(path),
                                                                  datetime.timezone.utc)
            answers_dir = os.path.join(args.scratch, "answers")
            answers = os.listdir(answers_dir) if os.path.isdir(answers_dir) else []
            faults += continuity.sealed(jobs, files, answers, now, args.seal_age)
            made.append("sealed predictions")
        given = _load(args.prs) if args.prs else None
        if args.prs and not isinstance(given, list):
            raise Unreadable("%s is not a list of pull requests" % args.prs)
        prs = PullRequests(given, args.repo)
        if args.lines:
            found = lines.read(args.lines)
            faults += continuity.open_lines(found.records.values(), prs.state_of)
            made.append("open lines")
        if args.repo:
            try:
                faults += _repository(args.repo, prs, args.fetch)
                made.append("repository")
            except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
                unchecked.append("repository: %s" % exc)
        unchecked += prs.unchecked
    except (Unreadable, inhand.Refused) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 2
    for fault in faults:
        print("FAULT: %s" % fault)
    for what in unchecked:
        print("UNCHECKED: %s" % what)
    if faults or unchecked:
        return 1
    print("ok: %s" % (", ".join(made) if made else "nothing was given to check"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
