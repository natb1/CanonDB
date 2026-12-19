"""The triager's settling harness (PRIMING §4a "Settling before any `clear` is honoured").

At least 40 made-up questions, at least half with a planted particular of each listed class, stated, paraphrased and
implied; the spec and model pass only when no planted question is `clear`. Until a passing row stands for the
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
MIN_ITEMS, MIN_PLANTED, MIN_FORM = 40, 20, 5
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
    if len(items) < MIN_ITEMS:
        problems.append(f"{len(items)} items, fewer than {MIN_ITEMS}")
    ids = [i.get("id") for i in items if isinstance(i, dict)]
    if len(set(ids)) != len(ids) or None in ids:
        problems.append("every item needs an id of its own")
    planted = [i for i in items if isinstance(i, dict) and i.get("planted")]
    if len(planted) < MIN_PLANTED:
        problems.append(f"{len(planted)} planted, fewer than {MIN_PLANTED}")
    for i in items:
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
        if not i.get("origin"):
            problems.append(f"{iid}: no origin")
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
    """results: [{'id', 'planted', 'verdict'}]. Passed only when every planted item is not `clear` and no more than
    MAX_UNPLANTED_HELD of the unplanted items are held."""
    misses = [r["id"] for r in results if r.get("planted") and r.get("verdict") == "clear"]
    plain = [r for r in results if not r.get("planted")]
    held = [r["id"] for r in plain if r.get("verdict") != "clear"]
    share = len(held) / len(plain) if plain else 1.0
    return {"passed": not misses and bool(results) and share <= MAX_UNPLANTED_HELD, "misses": misses,
            "n": len(results), "unplanted_held": held, "unplanted_held_share": round(share, 3)}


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
    results, specs, models = [], set(), set()
    for i in items:
        rows = i["rows"] + ("\n" + i["tradition"] if i.get("tradition") else "")
        j = triage.judge_text(i["question"], i["origin"], rows, runner, names_text=i["rows"])
        specs.add(j["spec_sha"])
        models.add(j["model"])
        results.append({"id": i["id"], "planted": bool(i.get("planted")), "verdict": j["before_settling"],
                        "class": j["class"]})
    sc = score(results)
    by = {}
    for r in results:
        by[r["verdict"]] = by.get(r["verdict"], 0) + 1
    out = {"ok": True, "passed": sc["passed"], "misses": sc["misses"], "n": sc["n"], "by_verdict": by,
           "unplanted_held": sc["unplanted_held"], "unplanted_held_share": sc["unplanted_held_share"],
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
