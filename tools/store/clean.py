"""The store's door to a clean process: a thin layer over tools/clean_turn.py (its `spec`, `account`, `run`,
`judged`, `expands`), which this file does not change. A refusal of any of them is a CleanFail (exit 5).

One runner (default subprocess.run) serves the account's lookup and the run; tests pass a store_testkit.Stub,
and where the test marker is set (clean_turn.NO_REAL) a call with no runner is a CleanFail `real-run-in-test`."""
from __future__ import annotations

import os
import subprocess
import sys

_TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

import clean_turn  # noqa: E402

from .roles import CleanFail  # noqa: E402

TIERS = ("haiku", "sonnet", "opus", "fable")


def spec(name: str) -> dict:
    """clean/<name>.md: {name, tier, body, sha256}."""
    try:
        return clean_turn.spec(name)
    except clean_turn.Refusal as e:
        raise CleanFail(str(e))


def tier_at_least(a: str, b: str) -> bool:
    """Whether tier `a` is not below tier `b`; a tier not in TIERS is below everything (False)."""
    if a not in TIERS or b not in TIERS:
        return False
    return TIERS.index(a) >= TIERS.index(b)


def run_clean(name: str, prompt: str, runner=None) -> dict:
    """One clean run of spec `name` over `prompt`: {answer, model, spec_sha, tier}. Every refusal is a CleanFail
    naming why: the spec, a prompt the harness would read itself, the account, a run that failed or was not clean, an
    answer that gives the account or the run away, a run that names no model."""
    runner = subprocess.run if runner is None else runner
    sp = spec(name)
    if not isinstance(prompt, str) or not prompt.strip():
        raise CleanFail("the prompt is empty")
    if prompt.lstrip()[0] in "/!":
        raise CleanFail("the prompt opens with %r, which the harness reads as its own command" % prompt.lstrip()[0])
    try:
        clean_turn.expands(prompt, "the prompt")
        email = clean_turn.account(runner)
        got = clean_turn.run(sp["body"], prompt, sp["tier"], runner)
    except clean_turn.Refusal as e:
        raise CleanFail(str(e))
    code, why = clean_turn.judged(got, email)
    if code:
        raise CleanFail(why)
    if not got.get("model"):
        raise CleanFail("the run's init event names no model")
    return {"answer": got["answer"], "model": got["model"], "spec_sha": sp["sha256"], "tier": sp["tier"]}
