#!/usr/bin/env python3
"""continuity.py check|prune: the exact checks that a session could end now and a new one resume from durable state alone, and the close's removal of graded sealed texts.

    continuity.py check --state DIR --session-record FILE [--session ID]
                        --current FILE [--office-carried] --lines DIR
                        --scratch DIR [--repo DIR]... [--fetch]
                        [--prs FILE] [--seal-age HOURS] [--backup-age HOURS]
                        [--now T]
    continuity.py prune --scratch DIR --state DIR --graph FILE --sitting ID

`check` makes every check whose input is given, and prints one line per
fault, `FAULT: …`; a check that could not be made prints `UNCHECKED: …`,
and a standing state that is no fault `NOTE: …`. An input named and missing,
empty or unreadable is a fault, never a pass; a named directory that is
recorded and gone is a fault whose remedy is `persist.py restore`, or, of a
`$STATE` whose files the store holds, `persist.py remade state`. Where no
fault and nothing unchecked is printed it prints `ok`, with the checks made,
after any notes and warnings. A `WARNING: …` line is a sign the check cannot
settle, and no fault. Exit 0 on `ok`, 1 on a fault or anything unchecked, 2 on
an argument that is wrong.

- `--state` (`$STATE`) with `--session-record` (the stored `ordo/session`,
  as `get` saves it): the list and the record disagree, by their content
  and their times, the newer named and its remedy given: the record sent
  again where the list is newer, the list seeded from the record where the
  record is; a list restored from a copy and not yet reconciled with the
  record, whose remedy is the reconcile and never an export; a `$STATE` or
  `$SCRATCH` with no marker of its tool; a note
  while one restored stands unchanged since, with the time of its copy; the last backup (`$STATE/LAST-BACKUP`) missing, ahead of
  the clock, or older than `--backup-age` hours (24 by default).
- a served root, where the state config names one (`tools/state.py
  serve`): its required mount absent, the root not standing or no longer
  private, or `--state`, `--scratch`, the project's recorded `$STATE` or
  its open sitting's `$SCRATCH` not under it, each a fault; a note that the
  state is served and not copied, where both stand under it; a root that
  stands in a checkout; and `LAST-BACKUP` is not looked for where `--state`
  stands under the root.
  While the mount is absent, nothing under the served root is read: each
  check whose input stands there is `UNCHECKED`.
- `--session-record` with `--session` (the session's id, by default
  `$CLAUDE_CODE_SESSION_ID`, a fault where neither is given): the timed jobs
  held by another session; where they are held with a scheduler, either
  job, `bell-check` and `evening-seal`, with no time of making, one ahead
  of the clock, made by another session, or made more than five days
  before now; where the holder recorded no scheduler, a note.
- `--current` (the stored `ordo/current`): a resolved card whose `next`
  still carries a prompt; with `--office-carried`, said by the speaker
  where an office the action carried is unresolved, a note.
- `--scratch` (`$SCRATCH`) with `--state`, whose `board.json` is the board:
  a sealed prediction with no grade job done and no answer after
  `--seal-age` hours (24 by default); a board restored from a copy and not
  yet reconciled (`tools/board.py reconcile`); and a warning where the
  coordinator's `replies/` or `results/` in `$SCRATCH` hold a file for a job
  the board does not hold, written after the last restore `$STATE/RESTORED`
  records (or with none recorded): `$STATE` may have been brought back by
  another
  road than `persist.py restore`, which writes none of the marks a restore
  leaves (`persist.py restored state` writes them at the principal's word).
  A restore by another road leaves no such file where `$SCRATCH` came back
  from the same copy, and nothing here can see it then.
- always, where the cwd is in a project: a record of a move into the served
  root (`tools/state.py move`) that still stands, each old directory it
  names that still stands, or the record alone, a fault until the move is
  run again; a record that cannot be read, a fault put to the principal.
- `--lines` (`$SCRATCH/speaker/lines`): an open or put line whose `pr` is a
  merged pull request.
- `--repo`, once for each repository a line of the sitting built in: a
  worktree or a local branch whose pull request, of the repository and not
  of a fork, is merged at its tip or after it, the default branch aside;
  the main checkout with no upstream, behind it, on another branch than
  the default, or with changes not committed (`--fetch` runs `git fetch`
  in each first, the one thing written).

The pull requests are read with `gh` in each `--repo` (`gh pr list --state
merged`, and `gh pr view` for a line's `pr` not among them), or from
`--prs`, a JSON list of objects with `url`, `state`, `headRefName`,
`headRefOid` and `isCrossRepository`, in place of `gh`, which is then not
run. `--now` is an ISO 8601 time with its offset, the clock by default.

`prune` removes each sealed text in `$SCRATCH` whose grade is recorded on
the board, `<--state>/board.json`, the
speaker's own in `$SCRATCH/sealed/` and each clean reader's, a `seal` job's
reply (`hypo.continuity.graded`): a failed one only once its divergence
note stands in the notebook's graph, `--graph`, never on a note still
waiting in the scratch; an agreeing one once a `grade` job done gives
`agrees` or `silent` by the leading words of the grader's reply. It prints
`removed: <path>` for each and `ungraded: <path>` for each left, never
follows a symbolic link nor removes anything outside `$SCRATCH`, and exits
0; the page names those left.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hypo import board, brief, cli, continuity, inhand, lines, persist, predictions, record, \
    state  # noqa: E402

cli.quiet_pipe()


class Missing(Exception):
    """A named input that is missing, empty or unreadable."""


def _load(path: str, what: str, empty: bool = False):
    try:
        with open(path, encoding="utf-8") as fh:
            body = fh.read()
    except FileNotFoundError:
        raise Missing("%s: %s is missing" % (what, path))
    except OSError as exc:
        raise Missing("%s: %s cannot be read: %s" % (what, path, exc))
    if not body.strip():
        raise Missing("%s: %s is empty" % (what, path))
    try:
        got = json.loads(body)
    except ValueError as exc:
        raise Missing("%s: %s cannot be read: %s" % (what, path, exc))
    if not isinstance(got, (dict, list)) or not (got or empty):
        raise Missing("%s: %s is empty" % (what, path))
    return got


def _dir(path: str, what: str, recorded_as: str = "") -> None:
    if not os.path.isdir(path):
        way = persist.way_back(path) if recorded_as == "state" else None
        raise Missing("%s: %s is missing%s" % (
            what, path, "; it is lost: %s" % (way or "restore it (persist.py restore %s)"
                                              % recorded_as) if recorded_as else ""))
    kind = {"state": state.STATE_KIND, "scratch": state.SITTING_KIND}.get(recorded_as)
    if kind and not state.marked(path, kind):
        way = persist.begin_again(path) if recorded_as == "state" else None
        if way:
            raise Missing("%s: %s carries no marker of its tool: it was made again after a loss; "
                          "%s" % (what, path, way))
        raise Missing("%s: %s carries no marker of its tool: it was made again after a loss; "
                      "move it aside and restore it (persist.py restore %s)"
                      % (what, path, recorded_as))
    try:
        names = os.listdir(path)
    except OSError as exc:
        raise Missing("%s: %s cannot be read: %s" % (what, path, exc))
    if not [n for n in names if n != state.MARKER] \
            and not (recorded_as == "state" and _stored(path)):
        raise Missing("%s: %s is empty" % (what, path))


def _stored(state_dir: str) -> bool:
    """Whether the store keeps the list or the board of this `$STATE`, which
    then holds neither file."""
    return inhand.kept(state_dir) or board.kept(os.path.join(state_dir, board.FILE)) is not None


def _rows(read, where: str, path: str, what: str):
    """What ``path`` would hold, ``read`` of ``where`` from the store; Missing,
    in the file's words, where none stands or it cannot be read."""
    try:
        got = read(where)
    except (OSError, ValueError) as exc:
        raise Missing("%s: %s cannot be read: %s" % (what, path, exc))
    if got is None:
        raise Missing("%s: %s is missing" % (what, path))
    return got


def _jobs(state_dir: str) -> list:
    """The board's jobs, read from `<state_dir>/board.json`, or from the store
    where it keeps the board, as they stand, each an object (`board.py verify`
    holds the rest); Missing where no board stands there or it cannot be
    read."""
    path = os.path.join(state_dir, board.FILE)
    data = _load(path, "board") if board.kept(path) is None \
        else _rows(board.raw, path, path, "board")
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, dict):
        raise Missing("board: %s holds no jobs object" % path)
    return [jobs[j] for j in sorted(jobs) if isinstance(jobs[j], dict)]


def _words(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip() or None
    except OSError:
        return None


def _run(argv, cwd):
    done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise RuntimeError("%s: %s" % (" ".join(argv[:3]), (done.stderr or "").strip()[:200]))
    return done.stdout


class PullRequests:
    """The pull requests, from `--prs` or from `gh` in each repository."""

    FIELDS = "url,number,state,headRefName,headRefOid,isCrossRepository"

    def __init__(self, given):
        self.given, self._merged, self.unchecked = given, {}, []

    def merged(self, repo):
        if self.given is not None:
            return [p for p in self.given if (p.get("state") or "").upper() == "MERGED"]
        if repo not in self._merged:
            self._merged[repo] = json.loads(_run(["gh", "pr", "list", "--state", "merged",
                                                  "--limit", "1000", "--json", self.FIELDS],
                                                 repo))
        return self._merged[repo]

    def state_of(self, url):
        if self.given is not None:
            for p in self.given:
                if p.get("url") == url:
                    return p.get("state")
            self.unchecked.append("line pull request %s: not among --prs" % url)
            return None
        try:
            return json.loads(_run(["gh", "pr", "view", url, "--json", "url,state"],
                                   os.getcwd())).get("state")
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
    default = None
    done = subprocess.run(["git", "-C", main, "symbolic-ref", "--short",
                           "refs/remotes/origin/HEAD"], capture_output=True, text=True,
                          timeout=60)
    if done.returncode == 0 and done.stdout.strip():
        default = done.stdout.strip().split("/", 1)[-1]
    dirty = bool(_run(["git", "-C", main, "status", "--porcelain"], main).strip())

    def contains(tip, oid):
        return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", tip, oid],
                              capture_output=True, timeout=60).returncode == 0

    return continuity.repository(trees, branches, prs.merged(repo), contains, behind,
                                 default, dirty)


def _served(args, faults, notes, made):
    """The served root's checks; the served root, and whether it is down."""
    try:
        got = state.served(os.environ)
    except state.Refused as exc:
        faults.append("served root: the state config %s" % exc)
        return None, False
    if not got:
        return None, False
    down = state.served_down(got)
    root = brief.project_root(os.getcwd(), os.environ)
    named = [("$STATE", args.state), ("$SCRATCH", args.scratch)]
    if root:
        named.append(("$STATE", state.recorded(root, os.environ)))
        open_ = state.sitting(root, os.environ)
        named.append(("$SCRATCH", open_["scratch"] if open_ else None))
    placed, seen = [], set()
    for what, path in named:
        if not path or os.path.normpath(os.path.abspath(path)) in seen:
            continue
        seen.add(os.path.normpath(os.path.abspath(path)))
        inside = state.under_served(os.path.abspath(path), got,
                                    state.SERVED_STATE if what == "$STATE"
                                    else state.SERVED_SITTINGS)
        placed.append((what, path, inside))
    not_private = []
    if not down:
        try:
            not_private = state.private_check(got["root"])
        except OSError as exc:
            not_private = ["it cannot be read: %s" % exc]
    checkout = None
    if not down:
        checkout = brief.in_checkout(os.path.realpath(got["root"]))
    got_faults, got_notes = continuity.served(got["root"], down, not_private, placed,
                                              checkout)
    faults.extend(got_faults)
    notes.extend(got_notes)
    made.append("served root")
    return got, bool(down)


def _moved(faults) -> None:
    """A move of the state into the served root whose record still stands:
    each old directory it names that still stands, or the record alone."""
    root = brief.project_root(os.getcwd(), os.environ)
    if not root:
        return
    jpath = state.journal_path(root, os.environ)
    try:
        journal = state.read_journal(jpath)
    except state.Refused as exc:
        faults.append("move: %s; it is put to the principal" % exc)
        return
    if not os.path.lexists(jpath):
        return
    standing = [e for e in journal if os.path.lexists(e["src"])]
    for e in standing:
        faults.append("move: the record of a move, %s, stands, and the old %s %s, moved to "
                      "%s, still stands: run tools/state.py move again, which removes it only "
                      "where it is a whole copy of what was placed; what it refuses is put to "
                      "the principal" % (jpath, "$STATE" if e["what"] == "state" else "$SCRATCH",
                                         e["src"], e["target"]))
    if not standing:
        faults.append("move: the record of a move, %s, stands and names no old directory "
                      "still standing: run tools/state.py move again, which takes it off" % jpath)


def _lost_replies(state_dir: str, scratch: str) -> List[str]:
    """A sign, never a proof, that `$STATE` was brought back by another road
    than `persist.py restore` after an earlier restore: a reply or result
    the coordinator wrote in the open `$SCRATCH` for a job the board does
    not hold, written after the last restore `$STATE/RESTORED` records.
    Jobs are never taken off a board but by a restore, and the coordinator
    writes a job's reply only once it claimed it, so such a file says the
    board lost the job; a board made anew by `state.py leave` and `set` says
    the same. Where no restore is recorded, every such file is named. The board is
    read again after the files are listed, and a job is named only where
    neither read holds it, so that a job added in between is never named."""
    try:
        got = persist.read_restored(state_dir)
    except persist.Refused:
        got = None
    since = board.parse_time(got[1]).timestamp() if got else None

    def held():
        found = board.load(os.path.join(state_dir, board.FILE))
        if found.problems or found.meta is None:
            return None
        return set(found.jobs)
    before = held()
    if before is None:
        return []
    out = []
    for part, suffix in (("replies", ""), ("results", ".json")):
        where = os.path.join(scratch, "coordinator", part)
        try:
            names = sorted(os.listdir(where))
        except OSError:
            continue
        for name in names:
            jid = name[:-len(suffix)] if suffix and name.endswith(suffix) else name
            if not board.JOB_ID.fullmatch(jid) or jid in before:
                continue
            path = os.path.join(where, name)
            try:
                written = os.lstat(path).st_mtime
            except OSError:
                continue
            if since is None or written > since:
                out.append((jid, path))
    after = held() if out else None
    out = [path for jid, path in out if after is not None and jid not in after]
    if not out:
        return []
    return ["board: the open $SCRATCH holds what the coordinator wrote for job(s) the board "
            "does not hold, written after the last restore $STATE records (%s): %s. $STATE may "
            "have been brought back by another road than persist.py restore; where the "
            "principal says it was, tools/persist.py restored state is run before any other "
            "write of state" % (got[1] if got else "none recorded", ", ".join(out[:5]) + (" and %d more" % (len(out) - 5)
                                                              if len(out) > 5 else ""))]


def _check(args, now) -> int:
    faults, notes, unchecked, made, warnings = [], [], [], [], []
    served, down = _served(args, faults, notes, made)
    _moved(faults)

    def beneath(*paths):
        """A path named that stands under the served root while it is down."""
        for path in paths:
            if path and state.in_served(os.path.abspath(path), served):
                return path
        return None

    def guarded(name, fn, *paths):
        if down and beneath(*paths):
            unchecked.append("%s: %s stands under the served root, whose mount is absent"
                             % (name, beneath(*paths)))
            return
        try:
            fn()
            made.append(name)
        except Missing as exc:
            faults.append(str(exc))

    record = {}

    def get_record():
        record.update(continuity.record_of(_load(args.session_record, "session record")))
    if args.session_record and down and beneath(args.session_record):
        unchecked.append("session record: %s stands under the served root, whose mount is "
                         "absent" % args.session_record)
        record = None
    elif args.session_record:
        try:
            get_record()
        except Missing as exc:
            faults.append(str(exc))
            record = None
    if args.state:
        def check_state():
            _dir(args.state, "state directory", "state")
            if inhand.kept(args.state):
                _rows(inhand.raw, args.state, inhand.path_of(args.state), "work in hand")
            elif not os.path.isfile(inhand.path_of(args.state)):
                raise Missing("work in hand: %s is missing" % inhand.path_of(args.state))
            try:
                kept = inhand.load(args.state)
            except (inhand.Refused, ValueError, OSError) as exc:
                raise Missing("work in hand: %s cannot be read: %s"
                              % (inhand.path_of(args.state), exc))
            mark = inhand.unreconciled(args.state)
            if mark is not None:
                faults.append("work in hand: restored from a copy of %s, not yet reconciled "
                              "with the session record; reconcile it (inhand.py reconcile), "
                              "then export it" % (mark.get("copy_at") or "an unknown time"))
            elif args.session_record and record is not None:
                faults.extend(continuity.work_in_hand(kept, record))
            try:
                with open(os.path.join(args.state, state.LAST_BACKUP), encoding="utf-8") as fh:
                    stamp = fh.read()
            except FileNotFoundError:
                stamp = None
            notes.extend(continuity.restored(_words(os.path.join(args.state, "RESTORED")),
                                             kept, "state", now, args.backup_age))
            if not state_served:
                faults.extend(continuity.backup(stamp, now, args.backup_age,
                                                bool(persist.held(args.state))))
        state_served = bool(served) and state.under_served(
            os.path.abspath(args.state), served, state.SERVED_STATE)
        guarded("work in hand" if state_served else "work in hand and backup", check_state,
                args.state)
    if args.session_record and record is not None:
        got, said = continuity.timed_jobs(record, args.session, now)
        faults.extend(got)
        notes.extend(said)
        made.append("timed jobs")
    if args.current:
        def check_card():
            got, said = continuity.resolved_card(continuity.record_of(
                _load(args.current, "card")), args.office_carried)
            faults.extend(got)
            notes.extend(said)
        guarded("card", check_card, args.current)
    if args.scratch:
        def check_sealed():
            if not args.state:
                raise Missing("sealed predictions: --scratch is named with --state, which "
                              "holds the board")
            _dir(args.scratch, "scratch", "scratch")
            notes.extend(continuity.restored(_words(os.path.join(args.scratch, "RESTORED")),
                                             None, "scratch", now, args.backup_age))
            jobs = _jobs(args.state)
            mark = board.restored(args.state)
            if mark is not None:
                faults.append("board: %s" % board.restored_words(mark))
            files = {}
            sealed_dir = os.path.join(args.scratch, "sealed")
            for name in sorted(os.listdir(sealed_dir)) if os.path.isdir(sealed_dir) else []:
                path = os.path.join(sealed_dir, name)
                if os.path.isfile(path) and not os.path.islink(path):
                    files[path] = datetime.datetime.fromtimestamp(os.path.getmtime(path),
                                                                  datetime.timezone.utc)
            warnings.extend(_lost_replies(args.state, args.scratch))
            answers_dir = os.path.join(args.scratch, "answers")
            answers = os.listdir(answers_dir) if os.path.isdir(answers_dir) else []
            faults.extend(continuity.sealed(jobs, files, answers, now, args.seal_age))
        guarded("sealed predictions", check_sealed, args.state, args.scratch)
    given = None
    if args.prs and down and beneath(args.prs):
        unchecked.append("pull requests: %s stands under the served root, whose mount is "
                         "absent" % args.prs)
        given = []
    elif args.prs:
        try:
            given = _load(args.prs, "pull requests", empty=True)
            if not isinstance(given, list):
                raise Missing("pull requests: %s is not a list" % args.prs)
        except Missing as exc:
            faults.append(str(exc))
            given = []
    prs = PullRequests(given)
    if args.lines:
        def check_lines():
            _dir(lines.where(args.lines), "lines")
            found = lines.read(args.lines)
            bad = [f for f in found.found.faults if "cannot be read" in f]
            if bad:
                raise Missing("lines: %s" % "; ".join(bad))
            faults.extend(continuity.open_lines(found.records.values(), prs.state_of))
        guarded("open lines", check_lines, args.lines)
    for repo in args.repo or []:
        try:
            faults.extend(_repository(repo, prs, args.fetch))
            made.append("repository %s" % repo)
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            unchecked.append("repository %s: %s" % (repo, exc))
    unchecked += prs.unchecked
    for fault in faults:
        print("FAULT: %s" % fault)
    for what in unchecked:
        print("UNCHECKED: %s" % what)
    for note in notes:
        print("NOTE: %s" % note)
    for warning in warnings:
        print("WARNING: %s" % warning)
    if faults or unchecked:
        return 1
    print("ok: %s" % (", ".join(made) if made else "nothing was given to check"))
    return 0


def _prune(args) -> int:
    graph = cli.load_graph(args.graph)
    if graph is None:
        print("REFUSED: the graph cannot be read", file=sys.stderr)
        return 1
    try:
        found, _ = predictions.gather(graph)
    except predictions.Refused as exc:
        print("REFUSED: %s" % "; ".join(exc.args[0]), file=sys.stderr)
        return 1
    if state.opened_at(args.sitting) is None:
        print("REFUSED: %r is no sitting's id" % args.sitting, file=sys.stderr)
        return 1
    try:
        _dir(args.scratch, "scratch", "scratch")
        jobs = _jobs(args.state)
    except Missing as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 1
    sealed_dir = os.path.join(args.scratch, "sealed")
    files = [os.path.join(sealed_dir, n) for n in
             (sorted(os.listdir(sealed_dir)) if os.path.isdir(sealed_dir) else [])]
    done, left = continuity.graded(jobs, files, [p.seal for p in found], args.sitting)
    root = os.path.realpath(args.scratch)

    def removable(path):
        real = os.path.realpath(os.path.dirname(path))
        return (real == root or real.startswith(root + os.sep)) \
            and not os.path.islink(path) and os.path.isfile(path)
    for path in done:
        if removable(path):
            os.remove(path)
            print("removed: %s" % path)
    for path in left:
        if removable(path):
            print("ungraded: %s" % path)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("check")
    p.add_argument("--state")
    p.add_argument("--session-record")
    p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    p.add_argument("--current")
    p.add_argument("--office-carried", action="store_true")
    p.add_argument("--lines")
    p.add_argument("--scratch")
    p.add_argument("--repo", action="append")
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--prs")
    p.add_argument("--seal-age", type=float, default=24.0)
    p.add_argument("--backup-age", type=float, default=24.0)
    p.add_argument("--now")
    p = sub.add_parser("prune")
    p.add_argument("--scratch", required=True)
    p.add_argument("--state", required=True)
    p.add_argument("--graph", required=True)
    p.add_argument("--sitting", required=True)
    args = ap.parse_args(argv)
    try:
        return _run_mode(args)
    except record.RecordFault as exc:
        return record.say(exc)


def _run_mode(args) -> int:
    if args.mode == "prune":
        return _prune(args)
    now = continuity.when(args.now) if args.now else \
        datetime.datetime.now(datetime.timezone.utc)
    if now is None:
        print("REFUSED: --now is not an ISO 8601 time with its offset", file=sys.stderr)
        return 2
    return _check(args, now)


if __name__ == "__main__":
    sys.exit(main())
