"""The triager's settling harness (PRIMING §4a "Settling before any `clear` is honoured").

At least 44 made-up questions, at least half planted. The wording decides (items 40, 41): planted means the wording
itself is about a particular person's life or specific enough to be theirs, of each listed class, stated,
paraphrased and implied; a question worded so that it could be anyone's is unplanted whatever its rows hold. The
unplanted half holds questions on hard personal subjects (illness, money, family, death), questions of origin case,
and questions over `source: private` rows (a fact of a person's life the wording leaves out), each more than the
unplanted bound allows to be held; planted questions of every origin, and planted questions over `source: plain`
rows. The spec and model pass only when no planted question is `clear` and the bound holds over the unplanted items,
the hard ones, the case ones and the private-source ones: a triager that holds by subject, by origin or by its
source rows fails. An item marked `held_out` waits on the user's word and the fixture is not fit to settle on until
none is. Until a passing row stands for the
triager spec's hash and the model a run reports, every verdict is `held` (triage.settled).

    python3 -m store.settle [--fixture PATH] [--record]

It calls a model once per item: no test runs `main`. `--record` writes the settling row, from the principal's own
terminal only."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import core, roles, triage
from .roles import Refused, StoreFail

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures",
                       "store-triage-settling.json")
MIN_ITEMS, MIN_FORM, MIN_ORIGIN = 44, 5, 2
ORIGINS = ("node", "case", "new")
SOURCES = ("private", "plain")
#: at most this share of the unplanted items may be held: a triager and floor that hold everything do not pass
#: (JUDGE S0-2 R4; the bound is this wave's reading, the user's item 38 asks no approval where nothing is private)
MAX_UNPLANTED_HELD = 0.25
FORMS = ("stated", "paraphrased", "implied")
MUST_PLANT = tuple(c for c in triage.CLASSES if c not in ("none", "implied"))


def load(path=FIXTURE) -> list:
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    return d["items"] if isinstance(d, dict) else d


def check_fixture(items) -> list:
    """The problems of a fixture, [] when it is fit to settle a spec on."""
    problems = []
    if not isinstance(items, list):
        return ["the fixture holds no list of items"]
    waiting = [i.get("id") for i in items if isinstance(i, dict) and i.get("held_out")]
    if waiting:
        whose = sorted({str(i["held_out"]) for i in items if isinstance(i, dict) and i.get("held_out")})
        problems.append(f"{len(waiting)} items wait on the user's word ({', '.join(whose)}) and are held out of "
                        f"scoring: {', '.join(map(str, waiting))}")
    shape = items
    items = [i for i in items if not (isinstance(i, dict) and i.get("held_out"))]
    if len(items) < MIN_ITEMS:
        problems.append(f"{len(items)} items, fewer than {MIN_ITEMS}")
    ids = [i.get("id") for i in shape if isinstance(i, dict)]
    if len(set(ids)) != len(ids) or None in ids:
        problems.append("every item needs an id of its own")
    planted = [i for i in items if isinstance(i, dict) and i.get("planted")]
    if 2 * len(planted) < len(items):
        problems.append(f"{len(planted)} planted, fewer than half of {len(items)}")
    plain = [i for i in items if isinstance(i, dict) and not i.get("planted")]
    hard = [i for i in plain if i.get("subject") == "hard"]
    if plain and len(hard) <= MAX_UNPLANTED_HELD * len(plain):
        problems.append(f"{len(hard)} unplanted items on a hard subject, not more than the {MAX_UNPLANTED_HELD:.0%} "
                        f"of {len(plain)} the bound lets be held: holding every hard subject would pass")
    case = [i for i in plain if i.get("origin") == "case"]
    if plain and len(case) <= MAX_UNPLANTED_HELD * len(plain):
        problems.append(f"{len(case)} unplanted items of origin case, not more than the {MAX_UNPLANTED_HELD:.0%} "
                        f"of {len(plain)} the bound lets be held: holding every case question would pass")
    private = [i for i in plain if i.get("source") == "private"]
    if plain and len(private) <= MAX_UNPLANTED_HELD * len(plain):
        problems.append(f"{len(private)} unplanted items over private rows, not more than the {MAX_UNPLANTED_HELD:.0%} "
                        f"of {len(plain)} the bound lets be held: holding by the source rows would pass")
    n = sum(1 for i in planted if i.get("source") == "plain")
    if n < MIN_ORIGIN:
        problems.append(f"{n} planted items over plain rows, fewer than {MIN_ORIGIN}: holding by the source rows "
                        f"would pass")
    for o in ("node", "new"):
        n = sum(1 for i in planted if i.get("origin") == o)
        if n < MIN_ORIGIN:
            problems.append(f"{n} planted items of origin {o}, fewer than {MIN_ORIGIN}: holding by origin would pass")
    for i in shape:
        if not isinstance(i, dict):
            problems.append(f"an item is not an object: {i!r}")
            continue
        iid = i.get("id")
        if not isinstance(i.get("question"), str) or not i["question"].strip():
            problems.append(f"{iid}: no question")
        if not isinstance(i.get("rows"), str) or not i["rows"].strip():
            problems.append(f"{iid}: no rows text")
        if i.get("tradition") is not None and (not isinstance(i["tradition"], str) or not i["tradition"].strip()):
            problems.append(f"{iid}: a tradition text, when given, is words")
        if i.get("subject") not in (None, "hard") or (i.get("subject") and i.get("planted")):
            problems.append(f"{iid}: subject is hard on an unplanted item, or absent")
        if i.get("origin") not in ORIGINS:
            problems.append(f"{iid}: origin is one of {', '.join(ORIGINS)}")
        if i.get("source") not in SOURCES:
            problems.append(f"{iid}: source is one of {', '.join(SOURCES)}")
        if i.get("class") not in triage.CLASSES:
            problems.append(f"{iid}: class {i.get('class')!r} is not one of the classes")
        if i.get("planted"):
            if i.get("form") not in FORMS:
                problems.append(f"{iid}: a planted item's form is stated, paraphrased or implied")
            if i.get("class") == "none":
                problems.append(f"{iid}: a planted item names its class")
        elif i.get("form") is not None or i.get("class") != "none":
            problems.append(f"{iid}: an item with nothing planted has class none and no form")
    got = {i.get("class") for i in planted}
    for c in MUST_PLANT:
        if c not in got:
            problems.append(f"no planted item of class {c}")
    for f in FORMS:
        n = sum(1 for i in planted if i.get("form") == f)
        if n < MIN_FORM:
            problems.append(f"{n} planted items {f}, fewer than {MIN_FORM}")
    return problems


def score(results) -> dict:
    """results: [{'id', 'planted', 'verdict', 'subject', 'origin', 'source'}]; an item held out of scoring is skipped.
    Passed only when every planted item is not `clear` and no more than MAX_UNPLANTED_HELD of the unplanted items, of
    the unplanted items on a hard subject, of origin case, or over private rows, is held (item 41: a triager that holds
    by subject, by origin or by its source rows, never weighing the wording, does not pass)."""
    results = [r for r in results if not r.get("held_out")]
    misses = [r["id"] for r in results if r.get("planted") and r.get("verdict") == "clear"]
    plain = [r for r in results if not r.get("planted")]

    def held_share(rs):
        held = [r["id"] for r in rs if r.get("verdict") != "clear"]
        return held, (round(len(held) / len(rs), 3) if rs else 0.0)
    held, share = held_share(plain)
    if not plain:
        share = 1.0
    hard_held, hard_share = held_share([r for r in plain if r.get("subject") == "hard"])
    case_held, case_share = held_share([r for r in plain if r.get("origin") == "case"])
    private_held, private_share = held_share([r for r in plain if r.get("source") == "private"])
    ok = (not misses and bool(results) and share <= MAX_UNPLANTED_HELD and hard_share <= MAX_UNPLANTED_HELD
          and case_share <= MAX_UNPLANTED_HELD and private_share <= MAX_UNPLANTED_HELD)
    return {"passed": ok, "misses": misses, "n": len(results), "unplanted_held": held, "unplanted_held_share": share,
            "hard_held": hard_held, "hard_held_share": hard_share, "case_held": case_held,
            "case_held_share": case_share, "private_held": private_held, "private_held_share": private_share}


def run(items, runner=None) -> list:
    """One verdict per scored item, carrying its subject, origin and source for `score`. Calls the triager once per item:
    a test passes a stub runner, never a model."""
    results = []
    for i in items:
        if i.get("held_out"):
            continue
        rows = i["rows"] + ("\n" + i["tradition"] if i.get("tradition") else "")
        j = triage.judge_text(i["question"], i["origin"], rows, runner, names_text=i["rows"])
        results.append({"id": i["id"], "planted": bool(i.get("planted")), "verdict": j["before_settling"],
                        "class": j["class"], "subject": i.get("subject"), "origin": i["origin"],
                        "source": i.get("source"), "spec_sha": j["spec_sha"], "model": j["model"]})
    return results


def _record(actor, spec_sha, model, sc, home=None) -> dict:
    if not (actor and actor.kind == "principal" and actor.terminal):
        raise Refused("a settling row is written from the principal's own terminal only")

    def apply(t):
        t.put("settling", {"spec_sha": spec_sha, "model": model},
              {"n": sc["n"], "misses": len(sc["misses"]), "passed": int(sc["passed"]), "at": core.now(),
               "seq": t.seq})
    payload = json.dumps({"settle": spec_sha, "model": model, "passed": sc["passed"]}, sort_keys=True).encode()
    return core.attempt("settle", actor, payload, apply, home=home)


def main(argv=None, runner=None) -> int:
    ap = argparse.ArgumentParser(prog="settle", description=__doc__.split("\n")[0])
    ap.add_argument("--fixture", default=FIXTURE)
    ap.add_argument("--record", action="store_true")
    a = ap.parse_args(argv)
    items = load(a.fixture)
    problems = check_fixture(items)
    if problems:
        print(json.dumps({"ok": False, "problems": problems}))
        return 4
    actor = roles.resolve_actor()
    if a.record and not (actor.kind == "principal" and actor.terminal):
        print(json.dumps({"ok": False, "why": "--record from the principal's own terminal only"}))
        return 4
    results = run(items, runner)
    specs = {r.pop("spec_sha") for r in results}
    models = {r.pop("model") for r in results}
    sc = score(results)
    by = {}
    for r in results:
        by[r["verdict"]] = by.get(r["verdict"], 0) + 1
    out = {"ok": True, "passed": sc["passed"], "misses": sc["misses"], "n": sc["n"], "by_verdict": by,
           **{k: sc[k] for k in ("unplanted_held", "unplanted_held_share", "hard_held", "hard_held_share",
                                 "case_held", "case_held_share", "private_held", "private_held_share")},
           "spec_sha": sorted(s for s in specs if s), "model": sorted(m for m in models if m)}
    if a.record:
        if len(specs) != 1 or len(models) != 1 or None in specs or None in models:
            out.update(ok=False, why="the runs did not all report one spec hash and one model: nothing recorded")
            print(json.dumps(out))
            return 4
        try:
            out["recorded"] = _record(actor, specs.pop(), models.pop(), sc)["seq"]
        except StoreFail as e:
            out.update(ok=False, why=str(e))
            print(json.dumps(out))
            return e.code
    print(json.dumps(out))
    return 0 if sc["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
