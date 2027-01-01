"""offsite: how the machine's nightly backup last ended, read off its unit.

The backup is the machine's, not this repository's: one systemd unit, started by its own timer, that sends the folder of
the store's dated copies offsite with everything else it carries. Nothing here starts it, waits for it, or reads or
writes a file: one `systemctl show`, and one sentence of it.

What the unit shows proves how a run ended and when, and no more. That the backup takes in the folder of the store's
copies is the machine's configuration, which is not read here. So a close is never told that its copy went: it goes with
the next run. At the next open, the copies made before a good run began went with that run.

A run's times are the unit's own, from its leaving `inactive` to its coming back: `ExecMain*` are of the unit's last
command alone. systemd keeps them since the machine started and no longer, so after a restart no run may be known."""
from __future__ import annotations

import datetime
import os
import re
import subprocess
import time
from typing import NamedTuple, Optional

#: the unit of the nightly backup, where the environment's UNIT_ENV names no other
UNIT = "restic-backups-media.service"
UNIT_ENV = "PRINCIPAL_NIGHTLY_UNIT"
STALE_H = 36                                             # a nightly run that is this late did not come

WELL, NOT_WELL, RUNNING, NOTHING = 0, 1, 3, 4            # the exits; 2 is a RecordFault's, and a usage error's
CALL_S = 30                                              # a systemctl that does not answer
UNIT_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:@-]*\.service")
SHOWN = ("LoadState", "ActiveState", "Job", "Result", "ExecMainStatus", "InactiveExitTimestamp",
         "InactiveEnterTimestamp")


class Refused(Exception):
    pass


class Run(NamedTuple):
    """`state`: `well`, `failed`, `running`, `stale`, `none` (no run is known), `absent` (no such unit is installed) or
    `unknown`. The times are seconds since the epoch, None where not known; while a run is under way, `ended` is None."""
    state: str
    began: Optional[int] = None
    ended: Optional[int] = None


class Verdict(NamedTuple):
    code: int
    text: str


def unit() -> str:
    name = os.environ.get(UNIT_ENV) or UNIT
    if not UNIT_NAME.fullmatch(name):
        raise Refused("%s is not the name of a service unit" % UNIT_ENV)
    return name


def _show(name: str) -> Optional[dict]:
    try:
        done = subprocess.run(["systemctl", "show", "--timestamp=unix", *("--property=" + p for p in SHOWN), name],
                              capture_output=True, text=True, timeout=CALL_S, stdin=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if done.returncode:
        return None
    return {k: v.strip() for k, _, v in (line.partition("=") for line in done.stdout.splitlines())}


def _time(text: str) -> Optional[int]:
    """None where systemd shows no time; ValueError where it is not one."""
    if text in ("", "n/a", "@0"):
        return None
    if not re.fullmatch(r"@[0-9]{1,12}", text):
        raise ValueError("not a time")
    return int(text[1:])


def look(name: str) -> Run:
    """The unit, once."""
    got = _show(name)
    if got is None:
        return Run("unknown")
    if got.get("LoadState") == "not-found":              # `systemctl show` exits 0 on it, and says `inactive`
        return Run("absent")
    try:
        began, ended = _time(got["InactiveExitTimestamp"]), _time(got["InactiveEnterTimestamp"])
        active, result, status = got["ActiveState"], got["Result"], got["ExecMainStatus"]
    except (KeyError, ValueError):
        return Run("unknown")
    if not active:
        return Run("unknown")
    late = time.time() - STALE_H * 3600
    if active not in ("inactive", "failed"):
        return Run("stale" if began and began < late else "running", began)
    if got.get("Job", "") not in ("", "0"):              # it waits for what it comes after: `inactive`, a job queued
        return Run("running")
    if active == "failed" or result != "success" or status != "0":      # a failure reset by hand keeps its status
        return Run("failed", began, ended)
    if began is None or ended is None:
        return Run("none")
    return Run("stale" if ended < late else "well", began, ended)


def when(seconds: Optional[int]) -> str:
    if seconds is None:
        return "at a time not known"
    return "at " + datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _not_well(run: Run) -> str:
    if run.state == "absent":
        return "the nightly backup is not installed on this machine"
    if run.state == "failed":
        return "the nightly backup's last run failed, %s" % when(run.ended)
    if run.state == "stale" and run.ended is None:
        return "the nightly backup has not ended for more than %d hours: a run began %s" % (STALE_H, when(run.began))
    if run.state == "stale":
        return "the nightly backup has not run for more than %d hours: its last run ended well %s" % (
            STALE_H, when(run.ended))
    if run.state == "none":
        return "no run of the nightly backup is known since this machine started"
    return "how the nightly backup last ended cannot be read"


def check(run: Run) -> Verdict:
    """At a close, once its copy is made."""
    if run.state == "well":
        return Verdict(WELL, "the nightly backup's last run ended well %s; this close's copy goes with the next run"
                       % when(run.ended))
    if run.state == "running":
        return Verdict(RUNNING, "the nightly backup is running now, and how it ends is not known; this close's copy goes "
                                "with the next run after it")
    return Verdict(NOT_WELL, "%s; this close's copy is not known to go offsite" % _not_well(run))


def last(run: Run) -> Verdict:
    """At the next open."""
    if run.state == "well":
        return Verdict(WELL, "the nightly backup's last run ended well %s; the store's copies made before it began, %s, "
                             "went with it" % (when(run.ended), when(run.began)))
    if run.state == "running":
        return Verdict(RUNNING, "the nightly backup is running now, and how it ends is not known")
    return Verdict(NOT_WELL, "%s; the last close's copy is not known to be offsite" % _not_well(run))
