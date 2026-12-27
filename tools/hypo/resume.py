"""resume — the mechanical steps of resuming a sitting, run in order.

A session that resumes a sitting reads durable state and the page's store
again (`skills/office-hours/parts/opening.md`). Most of that is mechanical: tools
the speaker runs and reads. `tools/resume.py` runs them, once the speaker
has saved, with ArtifactData `get` and `out_dir` set to
`$SCRATCH/speaker`, the documents `ordo/current`, `ordo/session`,
`ordo/rule` (and `ordo/ticks-<the Rule day>` where it stands) and the
`lines` export. Each sub-tool is run by a fixed argv, `sys.executable` and
the tool's path beside this module's tools directory, never from a stored
string, under a time limit, its output kept whole in
`$SCRATCH/speaker/resume/<step>.txt`.

The steps, in order, each by its name in the opening's progress where it
has one:

- `state.py scratch` and `state.py where`: the sitting, `$SCRATCH` and
  `$STATE`; where either refuses, nothing more is run.
- `progress.py status`, printed whole.
- `agents`: the project's `.claude/agents/*.md` against the plugin's
  `agents/`, byte for byte; marked done where none differs, and where one
  does nothing more is run (the skill says stop).
- `card`: `card.py holds` over the card, the Rule and the day's marks,
  printed whole; where `next` carries a `reload` not resolved, `reload.py
  check --current … --write $SCRATCH/speaker --rule …`, printed whole, its
  files named as store writes. Not marked: the writes are the speaker's.
- `open-lines`: the export's files counted; reading them is the speaker's.
- `board`: `board.py status` and `board.py verify`, each printed whole;
  marked done where both exit 0 and no restore's mark stands, and owed
  otherwise (a restore reconciled, or each problem `verify` prints put on
  the page). `line-doc-read`: the line doc the last probe names, which the
  speaker reads.
- `session`: the list in `$STATE` against the session record by their
  times and content, as the continuity check reads them; where the list is
  the newer, `inhand.py export` writes `$SCRATCH/speaker/session/`, whose
  batch is a store write; where the record is, the seed is owed. A restore
  not reconciled is owed before any export. `inhand.py list`, printed
  whole, and the hand-over's next step, as handed over and never run.
- `smoke`: `smoke.py status`, printed whole; marked done once read.
- `timed`: `inhand.py hold $STATE`, then `inhand.py timed --plan`, whose
  lines are the scheduler lines to make. Not marked: the jobs are the
  speaker's to make and record.
- `predictions`: `predictions.py stamp` over `$SCRATCH/graph.json` where it
  stands, its print saved to `$SCRATCH/speaker/stamp.txt` and printed
  whole; the tool marks the step itself, and it is listed as marked only
  where its stderr says the step "is marked done".
- `comments`: owed; the comments are read with ArtifactComments.

A step is marked done only where the whole of it was this tool's own
(`agents`, `board` where status and verify run clean, `smoke`;
`predictions` by the stamp, where it says so). Every sub-tool
that exits other than as expected, and every line of its output that opens
`FAULT`, `REFUSED` or `ERROR`, is a failure, said word for word under what
needs judgment; the run then exits 1.

Where the record is the store (`hypo.record`), it stops once the sitting and
`$STATE` are known, before any mark, and names the commands to use instead:
the tools it runs are plain ones, whose writes the store refuses.

What it writes: `$SCRATCH/speaker/resume/`, the progress marks named, the
hold of the timed jobs in `$STATE`, the files `reload.py check --write`
makes, the export where the list is the newer, and the stamp. Nothing
reaches the page's store, the scheduler or the notebook.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
from typing import Callable, Dict, List, Optional, Tuple

#: how long one sub-tool may run; the reload's clone has sixty seconds of its own
TIMEOUT = 180
#: a line of a sub-tool's output that is a failure
FAILED = re.compile(r"^(FAULT|REFUSED|ERROR)\b")
#: the store's documents the speaker saves before the run, under $SCRATCH/speaker
SAVED = ("ordo/current.json", "ordo/session.json", "ordo/rule.json")

#: said where the record of this sitting is the store: the sub-tools here are plain tools, with
#: no call record, and the store takes no write from them
AT_STORE = ("resume stopped: the record is the store, which takes no write from the tools "
            "resume.py runs; nothing was marked. Take opening.md's steps for a resume one by "
            "one, each of these by its command: `principal progress …`, `principal board …`, "
            "`principal inhand …`, `principal smoke …`")

Runner = Callable[[str, List[str]], Tuple[int, str, str]]


def runner(tools: str, cwd: str, env: Dict[str, str], timeout: int = TIMEOUT) -> Runner:
    """A sub-tool run by fixed argv: this interpreter, the tool's path in
    ``tools``, its arguments; (exit code, stdout, stderr)."""
    def run(tool: str, args: List[str]) -> Tuple[int, str, str]:
        try:
            done = subprocess.run([sys.executable, os.path.join(tools, tool)] + list(args),
                                  cwd=cwd, env=env, capture_output=True, text=True,
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, "", "ERROR: %s did not end within %d seconds" % (tool, timeout)
        except OSError as exc:
            return 127, "", "ERROR: %s could not be run: %s" % (tool, exc)
        return done.returncode, done.stdout, done.stderr
    return run


class Report:
    """What the run read, owes and found, in the order it is printed."""

    def __init__(self) -> None:
        self.head: List[str] = []
        self.read: List[Tuple[str, str]] = []
        self.handed: List[str] = []
        self.writes: List[str] = []
        self.scheduler: List[str] = []
        self.judgment: List[str] = []
        self.marked: List[str] = []
        self.owed: List[str] = []
        self.failed = False

    def lines(self) -> List[str]:
        out = list(self.head)
        for title, text in self.read:
            out.append("")
            out.append("== %s ==" % title)
            out.extend(text.rstrip("\n").splitlines() or ["(nothing printed)"])
        for title, items, numbered in (
                ("HANDED OVER, NOT RUN", self.handed, False),
                ("STORE WRITES TO SEND, in order", self.writes, True),
                ("SCHEDULER LINES TO MAKE", self.scheduler, False),
                ("NEEDS JUDGMENT", self.judgment, False),
                ("MARKED DONE BY resume.py", self.marked, False),
                ("OWED BY THE SPEAKER, each marked once done", self.owed, False)):
            out.append("")
            out.append("%s:" % title)
            if not items:
                out.append("  none")
            for n, item in enumerate(items, 1):
                out.append("  %d. %s" % (n, item) if numbered else "  - %s" % item)
        return out


def _keep(scratch: str, step: str, code: int, out: str, err: str) -> str:
    where = os.path.join(scratch, "speaker", "resume")
    os.makedirs(where, exist_ok=True)
    path = os.path.join(where, step + ".txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("exit %d\n--- stdout\n%s--- stderr\n%s" % (code, out, err))
    return path


def _failures(tool: str, code: int, ok: Tuple[int, ...], out: str, err: str) -> List[str]:
    found = ["%s: %s" % (tool, line.strip()) for line in (out + "\n" + err).splitlines()
             if FAILED.match(line.strip())]
    if code not in ok:
        found.append("%s exited %d%s" % (tool, code, "" if found else ": " + (
            (err.strip() or out.strip()).splitlines() or ["no output"])[-1]))
    return found


def _load(path: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _data(doc):
    if isinstance(doc, dict) and isinstance(doc.get("data"), dict):
        return doc["data"]
    return doc


def agents_differ(project: str, plugin: str) -> List[str]:
    """The project's agent definitions that are not the plugin's byte for
    byte, as the skill's loop finds them."""
    mine = os.path.join(project, ".claude", "agents")
    if not os.path.isdir(mine):
        return []
    out = []
    for name in sorted(os.listdir(mine)):
        if not name.endswith(".md"):
            continue
        try:
            with open(os.path.join(mine, name), "rb") as a, \
                    open(os.path.join(plugin, "agents", name), "rb") as b:
                same = a.read() == b.read()
        except OSError:
            same = False
        if not same:
            out.append(os.path.join(".claude", "agents", name))
    return out


def resume(tools: str, cwd: str, env: Dict[str, str], now: datetime.datetime,
           run: Optional[Runner] = None, test_clock: bool = False) -> Report:
    """Run the steps; ``now`` is the clock, aware."""
    from . import board, brief, card, continuity, inhand, progress, record as flag, rule as rules
    # a record that cannot be told stops the run before any step is marked
    flag.which()
    run = run or runner(tools, cwd, env)
    rep = Report()
    at = card.clock_text(now)
    #: the clock in UTC, as the work in hand and the stamp write it
    utc = now.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    scratch_box: List[str] = []

    def step(name: str, tool: str, args: List[str], ok: Tuple[int, ...] = (0,),
             title: Optional[str] = None, show: bool = True) -> Tuple[int, str, str]:
        code, out, err = run(tool, args)
        if scratch_box:
            _keep(scratch_box[0], name, code, out, err)
        if show:
            rep.read.append((title or "%s %s" % (tool, " ".join(args[:1])),
                             out + (("\n" + err) if err.strip() else "")))
        bad = _failures(tool, code, ok, out, err)
        if bad:
            rep.failed = True
            rep.judgment.extend(bad)
        return code, out, err

    def mark(name: str) -> None:
        code, out, err = run("progress.py", ["done", name, "--detail", "by-resume.py"])
        if code == 0:
            rep.marked.append(name)
        else:
            rep.failed = True
            rep.judgment.extend(_failures("progress.py", code, (0,), out, err))

    # the sitting, $SCRATCH and $STATE
    code, out, err = step("scratch", "state.py", ["scratch"], show=False)
    if code != 0:
        rep.head.append("resume stopped: tools/state.py scratch refused; opening.md's "
                        "**Resuming** says what each refusal asks")
        return rep
    sitting, scratch = out.splitlines()[0], out.splitlines()[1]
    age = out.splitlines()[2] if len(out.splitlines()) > 2 else ""
    scratch_box.append(scratch)
    _keep(scratch, "scratch", code, out, err)
    code, out, err = step("where", "state.py", ["where"], show=False)
    if code != 0:
        rep.head.append("resume stopped: tools/state.py where refused; opening.md's "
                        "**Resuming** says what each refusal asks")
        return rep
    state_dir = out.strip().splitlines()[-1]
    # each asked, so that a record that cannot be told stops here
    rows = [inhand.kept(state_dir), board.kept(os.path.join(state_dir, board.FILE)),
            progress.kept(sitting)]
    if any(rows):
        rep.head.append(AT_STORE)
        return rep
    speaker = os.path.join(scratch, "speaker")
    rep.head.append("resume of the sitting %s (%s), at %s" % (sitting, age, at))
    rep.head.append("$SCRATCH %s" % scratch)
    rep.head.append("$STATE %s" % state_dir)
    rep.head.append("every sub-tool's whole output: %s" % os.path.join(speaker, "resume"))

    step("progress", "progress.py", ["status"])

    # agents
    project = brief.project_root(cwd, env) or cwd
    differ = agents_differ(project, os.path.dirname(tools))
    if differ:
        rep.failed = True
        rep.judgment.append("agents: %s differ from the installed plugin's: stop, and tell "
                            "the principal to refresh the plugin and start the sitting again "
                            "(SKILL.md)" % ", ".join(differ))
        rep.head.append("resume stopped at the agents compared")
        return rep
    mark("agents")

    saved = {name: _load(os.path.join(speaker, name)) for name in SAVED}
    for name, doc in saved.items():
        if doc is None:
            rep.failed = True
            rep.judgment.append("%s is not saved or not JSON: save it with ArtifactData get, "
                                "out_dir $SCRATCH/speaker, and run resume.py again"
                                % os.path.join(speaker, name))
    current_path = os.path.join(speaker, "ordo", "current.json")
    rule_path = os.path.join(speaker, "ordo", "rule.json")
    rule_doc = _data(saved["ordo/rule.json"])
    ticks_path = None
    if isinstance(rule_doc, dict):
        day = rules.rule_day(rule_doc, now)
        maybe = os.path.join(speaker, "ordo", "ticks-%s.json" % day.name)
        if os.path.exists(maybe):
            ticks_path = maybe
        else:
            rep.judgment.append("no marks of the Rule day %s saved (%s): the card is read with "
                                "every item open; save ordo/ticks-%s with get where it stands"
                                % (day.name, maybe, day.name))

    # card
    if saved["ordo/current.json"] is not None and isinstance(rule_doc, dict):
        args = [current_path, "--rule", rule_path, "--at", at]
        if ticks_path:
            args[3:3] = ["--ticks", ticks_path]
        step("card", "card.py", ["holds"] + args, title="card.py holds")
        nxt = _data(saved["ordo/current.json"]).get("next") \
            if isinstance(_data(saved["ordo/current.json"]), dict) else None
        if isinstance(nxt, dict) and nxt.get("reload"):
            res, put = card._when(nxt.get("resolved_at")), card._when(nxt.get("put_at"))
            if res is None or (put is not None and res < put):
                args = ["check", "--current", current_path, "--write", speaker,
                        "--rule", rule_path]
                if ticks_path:
                    args += ["--ticks", ticks_path]
                if test_clock:
                    args += ["--now", at]
                code, out, err = step("reload", "reload.py", args, ok=(0, 1),
                                      title="reload.py check --write")
                if code == 1 and out.lstrip().startswith("no"):
                    rep.judgment.append("reload: the copy running is not at the card's commit: "
                                        "the action stands (opening.md)")
                for name in ("resolve.json", "clear.json"):
                    if os.path.exists(os.path.join(speaker, name)) and \
                            "written: %s" % name in out:
                        rep.writes.append("ordo/current, an update, checked as written: %s"
                                          % os.path.join(speaker, name))
    rep.owed.append("card: send the card's writes above, if any, saying so in the action "
                    "context; then tools/progress.py done card")

    # open lines
    lines_dir = os.path.join(speaker, "lines")
    count = sum(len(files) for _, _, files in os.walk(lines_dir)) \
        if os.path.isdir(lines_dir) else None
    rep.owed.append("open-lines: read the open documents of lines, %s; then "
                    "tools/progress.py done open-lines"
                    % ("%d file(s) under %s" % (count, lines_dir) if count is not None
                       else "not exported to %s yet" % lines_dir))

    # board
    code, out, err = step("board", "board.py", ["status"])
    probe = [line for line in out.splitlines() if line.startswith("line doc of the last probe:")]
    restored = code == 0 and "refuse" in out
    vcode, vout, verr = step("verify", "board.py", ["verify"], ok=(0, 1),
                             title="board.py verify")
    if code == 0 and vcode == 0 and not restored:
        mark("board")
    else:
        if restored:
            rep.judgment.append("board: a restore is not reconciled (board.md)")
        elif vcode == 1:
            rep.failed = True
            rep.judgment.append("board: board.py verify found problems, each printed above: "
                                "put each on the page (board.md)")
        rep.owed.append("board: reconcile a restore and put every problem board.py verify "
                        "prints on the page, until status and verify run clean (board.md); "
                        "then tools/progress.py done board")
    doc = probe[0].split(":", 1)[1].strip() if probe else "none"
    rep.owed.append("line-doc-read: read the line doc the last probe names, %s, whose head "
                    "holds the questions set and spent; then tools/progress.py done "
                    "line-doc-read" % doc)

    # session
    try:
        kept = inhand.load(state_dir) if os.path.isdir(state_dir) else None
    except inhand.Refused as exc:
        kept = None
        rep.failed = True
        rep.judgment.append("session: the list in $STATE cannot be read (%s): no export and no "
                            "hand-over told before it is mended" % exc)
    record = inhand.stored(saved["ordo/session.json"]) \
        if saved["ordo/session.json"] is not None else None
    if kept is not None and record is not None:
        if inhand.unreconciled(state_dir) is not None:
            rep.judgment.append("session: the list in $STATE was restored and is not "
                                "reconciled: tools/inhand.py reconcile %s %s first; no export "
                                "before it" % (state_dir, os.path.join(speaker, "ordo",
                                                                       "session.json")))
        else:
            said = continuity.work_in_hand(kept, record)
            if said and "is newer than the session record" in said[0] or \
                    said and "after the session record" in said[0]:
                args = ["export", state_dir, "--at", utc, "--out",
                        os.path.join(speaker, "session")]
                version = saved["ordo/session.json"].get("version") \
                    if isinstance(saved["ordo/session.json"], dict) else None
                if isinstance(version, int) and not isinstance(version, bool):
                    args += ["--if-version", str(version)]
                code, out, err = step("export", "inhand.py", args, show=False)
                if code == 0:
                    rep.writes.append("ordo/session, the batch as written: %s"
                                      % os.path.join(speaker, "session", "batch.json"))
                rep.owed.append("session: the list is the newer; send the export, then "
                                "tools/progress.py done session")
            elif said:
                rep.judgment.append(said[0])
                rep.owed.append("session: the record is the newer: tools/inhand.py seed %s %s "
                                "--at <time>, then export and send it; then tools/progress.py "
                                "done session" % (state_dir, os.path.join(
                                    speaker, "ordo", "session.json")))
            else:
                rep.owed.append("session: the list and the record agree; take up or take off "
                                "each entry listed, then tools/progress.py done session")
        for item in kept.get("in_hand") or []:
            if inhand.is_handover(item):
                step_ = inhand._next_of(item)
                if step_ is not None:
                    rep.handed.append(inhand.next_words(step_))
    step("list", "inhand.py", ["list", state_dir], title="inhand.py list")

    # smoke
    code, out, err = step("smoke", "smoke.py", ["status"], ok=(0, 1))
    if code in (0, 1) and not _failures("smoke.py", code, (0, 1), out, err):
        mark("smoke")
        if code == 1:
            rep.judgment.append("smoke: no passing check stands for the current key: run "
                                "tools/smoke.py check once a coordinator has come back "
                                "(opening.md)")

    # timed
    step("hold", "inhand.py", ["hold", state_dir], show=False)
    if isinstance(rule_doc, dict):
        code, out, err = step("timed", "inhand.py", ["timed", "--plan", rule_path],
                              title="inhand.py timed --plan")
        if code == 0:
            rep.scheduler.extend(line for line in out.splitlines()
                                 if line.strip() and not line.startswith("#"))
    rep.owed.append("timed: list the scheduler's jobs, end those of an earlier sitting, make "
                    "each line above that is absent, record each with tools/inhand.py job %s "
                    "<bell-check or evening-seal> --next-run <the next run> --bell <HH:MM, the bell "
                    "its next run follows (bell check) or precedes (seal)>, and export; then tools/progress.py done timed" % state_dir)
    rep.owed.append("comments: read the page's comment threads with ArtifactComments, "
                    "tools/inhand.py comments %s --read <time>; then tools/progress.py done "
                    "comments" % state_dir)

    # predictions
    graph = os.path.join(scratch, "graph.json")
    if os.path.exists(graph):
        added = os.path.join(scratch, "predictions")
        args = ["stamp", graph, "--at", utc] + (["--added", added] if os.path.isdir(added)
                                                else [])
        code, out, err = step("predictions", "predictions.py", args,
                              title="predictions.py stamp, read it whole")
        if code == 0:
            with open(os.path.join(speaker, "stamp.txt"), "w", encoding="utf-8") as fh:
                fh.write(out)
        if code == 0 and "is marked done" in err:
            rep.marked.append("predictions (by the stamp itself)")
        elif code == 0:
            rep.owed.append("predictions: the stamp did not mark the step (%s); once its "
                            "evidence stands, tools/progress.py done predictions"
                            % ((err.strip().splitlines() or ["it said nothing"])[-1]))
    else:
        rep.judgment.append("predictions: no %s, so no stamp: the sitting's graph is read first "
                            "(procedure 1)" % graph)
    return rep
