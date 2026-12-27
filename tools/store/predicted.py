"""`principal reading predictions`: what the failed predictions of the user teach, read from the store (CODE-C §7).

    reading predictions
    reading predictions --note SEAL --kind K --lesson L --price P [--direction D [--text T]]

The first prints one JSON object: `notes`, hypo.predictions' tally of the prediction notes on the user's and the
tradition's sides; `rows`, the store's own graded rows by who drew the seal and by grade; the seals that carry no
grade, in classes of their own, never right or wrong: `given_up`, `never_opened`, `opened_ungraded`; `unwritten`, the
seals that failed and that no note names; `malformed`, the notes that open as a prediction's and do not hold its form
(they are in no count, but move the digest); `priors_left_out`, the AI's own priors, which predict no user; and
`digest`, which `seal-own --read` must give back as it stands at the write.

The second prints a note's words and nothing else, for `ops inplace note insert --text-file`. Who predicted, the grade
and the sealed text are the store's, never the caller's.

`digest(conn)` is SQL and hashing alone, since `seal-own` takes it again inside its write."""
from __future__ import annotations

import collections
import hashlib
import json
import sys

from hypo import divergence
from hypo import predictions as P

from . import core
from .roles import COMMANDS, Refused, Usage, require_command
from .view import _fold

#: meta.kind of a seal's turn -> who predicted, in the words of a note
BY = {"speaker": "speaker", "reader": "clean-reader"}
UNKNOWN = "unknown"
FORM = ("reading predictions [--note SEAL --kind K --lesson WORDS --price WORDS [--direction D [--text WORDS]]]")
OPTIONS = ("note", "kind", "lesson", "price", "direction", "text")
#: what a note says that the store alone knows
STORES = ("by", "grade", "sealed")


# ---------------------------------------------------------------- the record

def _notes(conn) -> list:
    """[(where, words folded)] of every note on the user's or the tradition's side that opens as a prediction or as a
    recurring lesson, read as hypo.divergence reads one."""
    out = []
    for nid, n, body in conn.execute(
            "SELECT node.id, item.ord, item.body FROM item JOIN node ON node.rid=item.node WHERE item.kind='note'"
            " AND node.side IN ('user', 'tradition') ORDER BY node.id, item.ord"):
        body = json.loads(body) if body else ""
        words = _fold(body.get("body") if isinstance(body, dict) else body)
        parts = divergence.parse(words)
        if parts and str(parts["data"]).startswith((P.OPENING.strip(), P.RECURRING)):
            out.append(("%s note %d" % (nid, n), words))
    return out


def _grade(verdict_ok, reason_ok, context) -> str:
    """A prediction row's grade in the grader's words; '' where it has none."""
    if context.get("grade"):
        return str(context["grade"])
    if verdict_ok is None:
        return ""
    return "diverges" if not verdict_ok else "agrees" if reason_ok else "verdict only"


def _context(text) -> dict:
    try:
        got = json.loads(text or "{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _rows(conn) -> list:
    """Every prediction of the user: [{id, seal, grade, by}], `by` as the import kept it or as the grade's context
    names the kind that drew it."""
    out = []
    for i, seal, v, r, ctx in conn.execute("SELECT id, seal, verdict_ok, reason_ok, context FROM prediction"
                                           " WHERE target='user' ORDER BY id"):
        ctx = _context(ctx)
        by = ctx.get("by") or BY.get(ctx.get("kind"))
        out.append({"id": i, "seal": seal, "grade": _grade(v, r, ctx), "by": by if by in P.BY else UNKNOWN})
    return out


def _digest(notes, rows) -> str:
    said = [sorted(words for _, words in notes), sorted("%s:%s:%s" % (r["id"], r["seal"] or "", r["grade"]) for r in rows)]
    return hashlib.sha256(json.dumps(said, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def digest(conn) -> str:
    """The fingerprint of what `reading predictions` shows: a note added or reworded moves it, and a new grade."""
    return _digest(_notes(conn), _rows(conn))


def _seals(conn) -> list:
    """Every seal but its words: [{id, opened, kind, given_up}]; `kind` None where no turn names it (an old one)."""
    turns = {}
    for (meta,) in conn.execute("SELECT meta FROM turn WHERE kind='seal' ORDER BY seq, id"):
        meta = json.loads(meta)
        turns.setdefault(meta.get("seal"), meta)
    return [{"id": sid, "opened": bool(opened), "kind": turns.get(sid, {}).get("kind"),
             "given_up": bool(turns.get(sid, {}).get("given_up"))}
            for sid, opened in conn.execute("SELECT id, opened_at IS NOT NULL OR answer IS NOT NULL FROM seal ORDER BY id")]


def _read(notes) -> tuple:
    """(the predictions of the notes, the lessons written as recurring, the places of those not in the form)."""
    preds, recurring, bad = [], [], []
    for where, words in notes:
        parts = divergence.parse(words)
        if str(parts["data"]).startswith(P.RECURRING):
            recurring.append(P._norm(str(parts["action"])))
            continue
        try:
            p = P.parse(words, where)
        except P.Refused:
            p = None
        if p is None:
            bad.append(where)
        else:
            preds.append(p)
    return preds, recurring, bad


def reading(conn) -> dict:
    notes, rows, seals = _notes(conn), _rows(conn), _seals(conn)
    preds, recurring, bad = _read(notes)
    named = {p.seal for p in preds}
    by_seal = {r["seal"]: r["by"] for r in rows}
    graded = {r["seal"] for r in rows if r["grade"]}
    by_who: dict = {}
    for r in rows:
        by_who.setdefault(r["by"], collections.Counter())[r["grade"] or "no grade"] += 1
    classes = {"given_up": collections.Counter(), "never_opened": collections.Counter(),
               "opened_ungraded": collections.Counter()}
    priors = 0
    for s in seals:
        if s["kind"] == "prior":
            priors += 1
            continue
        name = ("given_up" if s["given_up"] else "never_opened" if not s["opened"] else
                "opened_ungraded" if s["id"] not in graded else None)
        if name:
            classes[name][BY.get(s["kind"]) or by_seal.get(s["id"]) or UNKNOWN] += 1
    failed = [r for r in rows if r["grade"] in P.FAILED]
    unwritten = sorted({r["seal"] for r in failed if r["seal"] and r["seal"] not in named})
    return {"ok": True, "notes": P.tally(preds, recurring),
            "rows": {who: dict(sorted(n.items())) for who, n in sorted(by_who.items())},
            **{name: dict(sorted(n.items())) for name, n in classes.items()},
            "unwritten": len(unwritten), "unwritten_seals": unwritten,
            "failed_with_no_seal": sum(1 for r in failed if not r["seal"]),
            "malformed": bad, "priors_left_out": priors, "digest": _digest(notes, rows)}


# ---------------------------------------------------------------- a note's words

def note(conn, seal, kind, lesson, price, direction=None, text=None) -> tuple:
    """(the note's words, what the caller is told beside them or None)."""
    r = conn.execute("SELECT body, opened_at IS NOT NULL OR answer IS NOT NULL FROM seal WHERE id=?", (seal,)).fetchone()
    if r is None:
        raise Refused("--note names no seal (the whole id)")
    body, opened = r
    mine = next(s for s in _seals(conn) if s["id"] == seal)
    if mine["kind"] == "prior":
        raise Refused(f"seal {seal} is a prior's: it predicts no user, and no note is written of it")
    if mine["given_up"]:
        raise Refused(f"given-up: seal {seal} was given up; it is never opened, and no note is written of it")
    if not opened:
        raise Refused(f"seal {seal} is not open: a note is written once it is opened and graded")
    rows = [x for x in _rows(conn) if x["seal"] == seal and x["grade"]]
    if not rows:
        raise Refused(f"seal {seal} has no grade: a note is written once it is graded (principal grade)")
    failed = [x for x in rows if x["grade"] in P.FAILED]
    if not failed:
        raise Refused(f"seal {seal} is graded {rows[-1]['grade']}: a note is written of a prediction that failed")
    grade = failed[-1]["grade"]
    by = BY.get(mine["kind"]) or failed[-1]["by"]
    if by not in P.BY:
        raise Refused(f"the store does not say who drew seal {seal}: no note can name them")
    said, mark = None, divergence.SEP.strip()
    if mark in P.sealed_text(body):
        body, said = None, ("the sealed text is left out of the note: it holds %r, which parts a note; "
                            "`principal opened-seal %s` gives it" % (mark, seal))
    try:
        words = P.compose(seal, by, kind, grade, lesson, price, direction, text, body)
        got = P.parse(words, "the note")
    except P.Refused as e:
        raise Refused("; ".join(e.reasons)) from None
    if got is None or (got.seal, got.by, got.kind, got.grade) != (seal, by, kind, grade):
        raise Refused("the note does not read back as written; reword the lesson, the price or the direction's words")
    return words, said


def _options(args) -> dict:
    """{name: words}; no value is ever said back: a lesson may be the user's matter."""
    got, args = {}, list(args)
    while args:
        w = args.pop(0)
        name, eq, value = w[2:].partition("=") if w.startswith("--") else ("", "", "")
        if name in STORES:
            raise Refused("--%s is not taken: who predicted, the grade and the sealed text are the store's" % name)
        if name not in OPTIONS:
            raise Usage(FORM)
        if name in got:
            raise Usage("--%s twice; %s" % (name, FORM))
        if not eq:
            if not args:
                raise Usage("--%s names nothing; %s" % (name, FORM))
            value = args.pop(0)
        got[name] = value
    if got and not {"note", "kind", "lesson", "price"} <= set(got):
        raise Usage(FORM)
    return got


def run(actor, args, home=None) -> int:
    """`args`: the words after `predictions`. Prints; the exit is 0, everything else is raised."""
    require_command(actor, "reading")
    if actor.kind not in COMMANDS["seal-own"]:
        raise Refused(f"kind {actor.kind!r} may not run reading predictions (only "
                      f"{', '.join(sorted(COMMANDS['seal-own']))})")
    o = _options(args)
    conn = core.open_store(home, "ro")
    try:
        conn.execute("BEGIN")                            # one state of the store: the digest is of what is shown
        if not o:
            text, said = json.dumps(reading(conn), ensure_ascii=False), None
        else:
            text, said = note(conn, o["note"], o["kind"], o["lesson"], o["price"], o.get("direction"), o.get("text"))
    finally:
        conn.close()
    sys.stdout.write(text + "\n")
    if said:
        sys.stderr.write(said + "\n")
    return 0
