"""Import clean_turn.py out directories as `turn` rows (PRIMING §3 "At the switch").

Each kept draw of an `answerer` manifest becomes one `answer` turn, its hash checked (the draw's answer against its
`answer_sha256`, the draw's packet and question hashes against the manifest's). Its `packet` is rebuilt by hash: the
packet's fingerprint (`packet.md.fingerprint.json` beside the out directory, as `packet.py` writes it for a line) lists
the line's carried answers by `answer_sha256`; each is matched to an answer turn of this import or of the store. An
answer whose packet held text with no blind turn (answers of the graph, which have no turn; a carried answer with no
turn or a turn not blind; a packet whose fingerprint is missing or of other bytes) is imported `blind=0` and listed for a
redraw. A directory with no manifest, or a claim that never finished, is left out and counted. A `drawer` manifest's
questions are `draft-question` turns, which need approval: left out here (B6) and counted.

`turn` is written by the store's own call only: one `core.attempt('import', ...)` for all directories, never `write`."""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid

from . import core
from .roles import Actor, Refused

IMPORT_ACTOR = Actor(kind="import", session="terminal", terminal=True)
SIDECAR = ".fingerprint.json"
DRAW = re.compile(r"draw-\d+\.json")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _json(path, what):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        return json.loads(raw), raw
    except (OSError, ValueError) as e:
        raise Refused(f"{what} cannot be read: {type(e).__name__}")


def _packet_side(d, psha):
    """The fingerprint of the packet the draws were made over, where packet.py left it beside the out directory;
    (side, why-not) with side None when it cannot be found or is of other bytes."""
    f = os.path.join(os.path.dirname(os.path.abspath(d)), "packet.md" + SIDECAR)
    if not os.path.isfile(f):
        return None, "packet fingerprint not found"
    try:
        with open(f, encoding="utf-8") as fh:
            side = json.load(fh)
    except (OSError, ValueError):
        return None, "packet fingerprint unreadable"
    if not isinstance(side, dict) or side.get("sha256") != psha:
        return None, "packet fingerprint of other bytes"
    return side, None


def _read_dir(d, out):
    """The answer candidates of one out directory, or None when it is left out."""
    mf = os.path.join(d, "manifest.json")
    if not os.path.isfile(mf):
        out["left_out"]["no_manifest"] += 1
        return None
    m, raw = _json(mf, f"the manifest of {os.path.basename(d)}")
    if not isinstance(m, dict):
        raise Refused(f"the manifest of {os.path.basename(d)} is not an object")
    if m.get("state") == "running" or "draws" not in m:
        out["left_out"]["unfinished"] += 1
        return None
    if m.get("kind") == "drawer":
        out["left_out"]["questions_for_b6"] += 1          # draft-question turns need approval (B6)
        return None
    if m.get("kind") != "answerer":
        raise Refused(f"the manifest of {os.path.basename(d)} is of kind {m.get('kind')!r}, not answerer")
    qsha, psha = m.get("question_sha256"), m.get("packet_sha256")
    if not qsha or not psha:
        raise Refused(f"the manifest of {os.path.basename(d)} names no question or packet hash")
    side, why = _packet_side(d, psha)
    found = []
    for entry in m.get("draws") or []:
        if not isinstance(entry, dict):
            raise Refused(f"the manifest of {os.path.basename(d)} lists a draw that is not an object")
        if "file" not in entry:
            out["left_out"]["refused_draws"] += 1
            continue
        name = entry["file"]
        if not isinstance(name, str) or not DRAW.fullmatch(name):
            raise Refused(f"the manifest of {os.path.basename(d)} names no draw file")
        rec, _ = _json(os.path.join(d, name), f"{name} of {os.path.basename(d)}")
        ans = rec.get("answer") if isinstance(rec, dict) else None
        if (not isinstance(ans, str) or rec.get("answer_sha256") != _sha(ans.encode("utf-8"))
                or rec.get("question_sha256") != qsha or rec.get("packet_sha256") != psha
                or rec.get("index") != entry.get("index")):
            raise Refused(f"{name} of {os.path.basename(d)}: hash does not match its manifest or its answer")
        found.append({"dir": d, "index": entry.get("index"), "question_sha": qsha, "output_sha": rec["answer_sha256"],
                      "side": side, "why": why, "manifest_sha": _sha(raw)})
    return found


def import_turns(dirs, actor: Actor | None = None, home=None) -> dict:
    actor = actor or IMPORT_ACTOR
    if actor.kind != "import":
        raise Refused("an import runs as actor kind import")
    out = {"left_out": {"no_manifest": 0, "unfinished": 0, "refused_draws": 0, "questions_for_b6": 0}}
    cands = []
    for d in dirs:
        got = _read_dir(d, out)
        if got:
            cands.extend(got)
    if not cands:
        raise Refused(f"no answer to import; left out {json.dumps(out['left_out'], sort_keys=True)}")
    for c in cands:
        c["id"] = "t" + uuid.uuid4().hex[:12]
    payload = json.dumps({"dirs": [os.path.abspath(d) for d in dirs],
                          "draws": [[os.path.abspath(c["dir"]), c["index"], c["output_sha"]] for c in cands]},
                         sort_keys=True).encode()
    redraw = []

    def apply(t: core.Txn):
        redraw.clear()
        by_sha = {}
        for c in cands:
            if t.c.execute("SELECT 1 FROM turn WHERE kind='answer' AND question_sha=? AND output_sha=? AND draw_index IS ?",
                           (c["question_sha"], c["output_sha"], c["index"])).fetchone():
                raise Refused(f"turns in use: draw {c['index']} of {os.path.basename(c['dir'])} is imported already")
            by_sha.setdefault(c["output_sha"], c)        # the first kept draw of that answer
        memo, busy = {}, set()

        def resolve(c):
            """(blind, packet ids, under, why) of one candidate; a packet turn's blindness first."""
            if c["id"] in memo:
                return memo[c["id"]]
            if c["id"] in busy:
                return (0, [], [], "packet cycle")
            busy.add(c["id"])
            side, why, ids, under, blind = c["side"], c["why"], [], [], 1
            if side is None:
                blind = 0
            else:
                line = side.get("line") or []
                graph = int(side.get("answers") or 0) - len(line)
                if graph > 0:
                    blind, why = 0, f"packet holds {graph} graph answer(s) with no turn"
                for e in line:
                    a = e.get("answer_sha256") if isinstance(e, dict) else None
                    if a in by_sha:
                        b, _, u, _ = resolve(by_sha[a])
                        ids.append(by_sha[a]["id"])
                        under += u
                    else:
                        r = t.c.execute("SELECT id, blind, under FROM turn WHERE kind='answer' AND output_sha=? "
                                        "ORDER BY seq, id LIMIT 1", (a,)).fetchone()
                        if r is None:
                            blind, why = 0, why or "carried answer with no turn"
                            continue
                        ids.append(r[0])
                        b, u = r[1], json.loads(r[2] or "[]")
                        under += u
                    if not b:
                        blind, why = 0, why or "carried answer whose turn is not blind"
            busy.discard(c["id"])
            memo[c["id"]] = (blind, ids, sorted(set(under)), why)
            return memo[c["id"]]

        for c in cands:
            blind, ids, under, why = resolve(c)
            t.put("turn", {"id": c["id"]}, {"kind": "answer", "node": None, "question_sha": c["question_sha"],
                                            "packet": ids, "draw_index": c["index"], "kept": 1,
                                            "output_sha": c["output_sha"], "blind": blind, "under": under,
                                            "session": actor.session, "seq": t.seq})
            if not blind:
                redraw.append({"dir": c["dir"], "index": c["index"], "turn": c["id"], "why": why})

    ack = core.attempt("import", actor, payload, apply, home=home)
    return {**ack, "turns": len(cands), "blind": len(cands) - len(redraw), "redraw": redraw,
            "left_out": out["left_out"],
            "note": "questions (draft-question turns) are not imported here: they need approval (B6)"}
