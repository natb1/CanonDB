"""Triage of a question before it is put to the blind answerer (PRIMING §4a; CONTRACT wave 2 "triage.py").

A question is judged once per question_sha, ever: a scripted floor, then a clean run of clean/triager.md, then the
settling gate. `judge` runs outside any transaction (it calls a model); `record` writes inside the caller's
transaction (D's draft-question attempt). `verdict_cmd` is the user's word on a held question, and the word that one
leaked. Private means facts, not principles; a question worded so that it could be anyone's is not private, one about a
person's own life or specific enough to be theirs is, read beside its rows (item 40); a leading question with no
particular is not the triager's matter."""
from __future__ import annotations

import hashlib
import json
import re

from . import bound, clean, core, packets
from .roles import CleanFail, Refused, require_command

CLASSES = ("health", "money", "household", "names", "places", "dates", "work", "identifiers", "contacts", "legal",
           "event", "implied", "none")
SPEC = "triager"
QUESTIONER = "questioner"
QUESTIONER_TIER = "opus"          # the questioner's tier when its spec is not there to read (CONTRACT: D writes opus)
WATCH_RUN = 10                    # a sample watch ends after this many clean samples in a row (R11)
SHA = re.compile(r"[0-9a-f]{64}")

# ---------------------------------------------------------------- the scripted floor

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December", "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))
CURRENCY = (r"dollars?|pounds?|euros?|yen|francs?|kronor|krona|rupees?|pesos?|bucks|quid|cents?|pence|usd|eur|gbp")
_SYM = r"[$£€¥]"
SPELLED = (r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
           r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|"
           r"million|billion|a|and")

_DATE = [re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
         re.compile(r"\b(?:%s)\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?\b" % _MON),
         re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:%s)\b(?:,?\s+\d{4})?" % _MON),
         re.compile(r"\b(?:%s)\.?,?\s+\d{4}\b" % _MON)]
_MONEY = [re.compile(r"%s\s?\d[\d,]*(?:\.\d+)?" % _SYM),
          re.compile(r"\b\d[\d,]*(?:\.\d+)?\s?(?:%s)\b" % CURRENCY, re.I),
          re.compile(r"\b(?:(?:%s)[\s-]+)*(?:%s)\s+(?:%s)\b" % (SPELLED, SPELLED, CURRENCY), re.I)]
_ADDRESS = re.compile(r"\b\d{1,6}[A-Za-z]?\s+(?:[A-Z][a-z]+\s?)+")
_NUMBER = re.compile(r"\b\d[\d,.\-/]*\d\b|\b\d\b")
_CAP = re.compile(r"\b[A-Z][a-zA-Z'\-]+\b")
# the row headers of packets.triager_text and their counts are the store's, not the rows' words
_HEADER = [re.compile(r"^\[user\] node \d+ \S+: ", re.M), re.compile(r"^\[user\] thesis \d+:\d+ \[\w+\] ", re.M),
           re.compile(r"^\[user\] case \S+$", re.M), re.compile(r"^\[user\] standing \(.*$", re.M),
           re.compile(r"^\[user\] (?:situation|verdict|reason): ", re.M), re.compile(r"^\[user\] ", re.M),
           re.compile(r"\b(?:node|thesis|case|answer|line|inbox):[\w:.\-]+")]


def _scrub(rows_text: str) -> str:
    for rx in _HEADER:
        rows_text = rx.sub(" ", rows_text)
    return rows_text


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _openers(text: str) -> set:
    """Start offsets of words that open a sentence (or the text, or a line)."""
    out = set()
    for m in re.finditer(r"(?:^|[.!?:;]\s+|\n\s*|[\"'(]\s*)([A-Za-z])", text):
        out.add(m.start(1))
    return out


def floor(question: str, rows_text: str, names_text: str | None = None) -> list:
    """Every number, date, address or capitalised name of the question that is found in the rows too:
    [{'token', 'kind', 'class'}]. Only tightens: a hit makes the verdict held; it never refuses. The name pass reads
    `names_text` (the rows less the tradition side) when given, and skips an all-capitals word: a tradition's author
    or a word like 'AI' is not private (§4a; JUDGE S0-2 R4)."""
    q, rows = question or "", _scrub(rows_text or "")
    name_rows = rows if names_text is None else _scrub(names_text)
    rows_n = _norm(rows)
    hits, seen, spans = [], set(), []

    def hit(tok, kind, cls, span=None):
        key = (_norm(tok), kind)
        if key in seen:
            return
        seen.add(key)
        hits.append({"token": tok.strip(), "kind": kind, "class": cls})
        if span:
            spans.append(span)

    def taken(span):
        return any(a <= span[0] < b or a < span[1] <= b for a, b in spans)

    def in_rows_ci(tok):
        return _norm(tok) and _norm(tok) in rows_n

    for rx in _DATE:
        for m in rx.finditer(q):
            if in_rows_ci(m.group(0)):
                hit(m.group(0), "date", "dates", m.span())
    for rx in _MONEY:
        for m in rx.finditer(q):
            tok = m.group(0)
            digits = re.sub(r"\D", "", tok)
            if in_rows_ci(tok) or (digits and re.search(r"(?<!\d)%s(?!\d)" % re.escape(digits),
                                                        re.sub(r"[,]", "", rows))):
                hit(tok, "sum", "money", m.span())
    for m in _ADDRESS.finditer(q):
        if not taken(m.span()) and in_rows_ci(m.group(0)):
            hit(m.group(0), "address", "places", m.span())
    for m in _NUMBER.finditer(q):
        if taken(m.span()):
            continue
        tok = m.group(0)
        if re.search(r"(?<![\w])%s(?![\w])" % re.escape(tok), rows):
            hit(tok, "number", "identifiers", m.span())
    openers = _openers(q)
    for m in _CAP.finditer(q):
        if m.start() in openers or taken(m.span()) or m.group(0) in MONTHS or m.group(0) in DAYS or len(m.group(0)) < 2:
            continue
        if m.group(0).isupper():
            continue
        if re.search(r"(?<![\w])%s(?![\w])" % re.escape(m.group(0)), name_rows):
            hit(m.group(0), "name", "names", m.span())
    return hits


# ---------------------------------------------------------------- the triager's reply

def parse(output) -> tuple:
    """The last non-empty line: 'clear none' -> ('clear', 'none'); 'held CLASS' -> ('held', CLASS). Any line that is
    itself 'held CLASS' makes the verdict held, whatever follows (a hedge is held; JUDGE S0-2 R7). A `clear` naming a
    class of private fact is a contradiction, read held of that class. Anything else (refused, a hedge, a class not
    in CLASSES, an empty output): ('held', 'malformed')."""
    if not isinstance(output, str):
        return ("held", "malformed")
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    if not lines:
        return ("held", "malformed")
    for ln in lines:
        p = ln.split()
        if len(p) == 2 and p[0] == "held":
            return ("held", p[1] if p[1] in CLASSES else "malformed")
    parts = lines[-1].split()
    if len(parts) != 2 or parts[0] not in ("clear", "held") or parts[1] not in CLASSES:
        return ("held", "malformed")
    word, cls = parts
    if word == "clear" and cls != "none":
        return ("held", cls)
    return (word, cls)


# ---------------------------------------------------------------- settling

def settled(conn, spec_sha, model) -> bool:
    """A settling row passed for this spec hash and this model."""
    if not spec_sha or not model:
        return False
    r = conn.execute("SELECT passed FROM settling WHERE spec_sha=? AND model=?", (spec_sha, model)).fetchone()
    return bool(r and r[0] == 1)


# ---------------------------------------------------------------- judging (no transaction)

def _questioner_tier() -> str:
    try:
        return clean.spec(QUESTIONER)["tier"]
    except CleanFail:
        return QUESTIONER_TIER


def prompt_of(question: str, origin: str, rows_text: str) -> str:
    # the origin is not shown: the wording decides, never the question's source
    return ("Judge the question below by your instructions.\n<<< question >>>\n" + question.strip()
            + "\n<<< rows >>>\n" + rows_text.strip() + "\n")


def _out(verdict, cls, spec_sha=None, model=None, output="", hits=(), why="", rows=(), before=None) -> dict:
    return {"verdict": verdict, "class": cls, "spec_sha": spec_sha, "model": model, "output": output or "",
            "floor": list(hits), "why": why, "rows": [r for r in rows],
            "before_settling": before or verdict}


def judge_text(question, origin, rows_text, runner=None, conn=None, names_text=None) -> dict:
    """The floor and the triager over a question and a rows text already rendered. With a connection the settling
    gate applies (a `clear` of an unsettled spec and model is `held` class `unsettled`); without one (the settling
    harness) it does not, and `before_settling` is the verdict either way. A fault of any kind is `held`."""
    if not isinstance(question, str) or not question.strip():
        raise Refused("no question to triage")
    try:
        sp = clean.spec(SPEC)
    except CleanFail as e:
        return _out("held", "fault", why=f"the triager's spec: {e}")
    if not clean.tier_at_least(sp["tier"], _questioner_tier()):
        return _out("held", "fault", spec_sha=sp["sha256"],
                    why=f"the triager's tier {sp['tier']} is below the questioner's {_questioner_tier()}")
    for what, text in (("the question", question), ("the rows", rows_text), ("the origin", str(origin))):
        if "<<<" in text or ">>>" in text:
            return _out("held", "fault", spec_sha=sp["sha256"], why=f"{what} holds a packet mark")
    hits = floor(question, rows_text, names_text)
    try:
        got = clean.run_clean(SPEC, prompt_of(question, origin, rows_text), runner)
    except CleanFail as e:
        return _out("held", "fault", spec_sha=sp["sha256"], hits=hits, why=f"the triager's run: {e}")
    verdict, cls = parse(got["answer"])
    why = "" if cls != "malformed" else "the triager's last line is not a verdict"
    if hits and verdict == "clear":
        verdict, cls, why = "held", hits[0]["class"], "the floor found %r in the rows" % hits[0]["token"]
    before = verdict
    if conn is not None and verdict == "clear" and not settled(conn, got["spec_sha"], got["model"]):
        verdict, cls, why = "held", "unsettled", "the triager's spec and model have not passed settling"
    return _out(verdict, cls, spec_sha=got["spec_sha"], model=got["model"], output=got["answer"], hits=hits,
                why=why, before=before)


TOPIC_LINE = "The aim's topic, written by the sitting: "


def judge(conn, question, origin, rows, runner=None, unreadable=False, actor=None, topic=None) -> dict:
    """Outside any transaction. The question, its origin and the user-side rows of the questioner's list (an AI row:
    Refused), and a `new` aim's topic, which the questioner read and the sitting wrote: it goes to the triager and the
    floor as a row (build4 F3). An aim flagged unreadable: held, no run. No user row: the wording is judged all the same,
    on the topic line or on no rows (item 41; build4 review 2 F3). Returns {verdict,
    class, spec_sha, model, output, floor, why, rows, before_settling}."""
    if actor is not None:
        require_command(actor, "draft-question")
    rows = list(rows or [])
    for r in rows:
        row, side = (r.get("row"), r.get("side")) if isinstance(r, dict) else (r, None)
        if side == "ai" or (isinstance(row, str) and row.startswith("answer:")):
            raise Refused(f"an AI node in the triager's packet: {row}")
    ids = [r.get("row") if isinstance(r, dict) else r for r in rows]
    if unreadable:
        out = _out("held", "unreadable", why="an aim row is named and unreadable")
    else:
        extra = ("\n" + TOPIC_LINE + " ".join(topic.split())) if isinstance(topic, str) and topic.strip() else ""
        out = judge_text(question, origin, (packets.triager_text(conn, rows) if rows else "") + extra, runner,
                         conn=conn, names_text=(packets.triager_text(
                             conn, [r for r in rows if not _tradition_row(conn, r)]) if rows else "") + extra)
    out["rows"] = ids
    return out


def _tradition_row(conn, r) -> bool:
    """A node of the tradition side, or a thesis of one or marked side tradition (the floor's name pass skips it)."""
    row = r.get("row") if isinstance(r, dict) else r
    if not isinstance(row, str):
        return False
    form, _, rest = row.partition(":")
    if form not in ("node", "thesis"):
        return False
    parts = rest.split(":")
    if not parts[0].isdigit():
        return False
    n = conn.execute("SELECT side FROM node WHERE rid=?", (int(parts[0]),)).fetchone()
    if n and n[0] == "tradition":
        return True
    if form == "thesis" and len(parts) == 2 and parts[1].isdigit():
        th = conn.execute("SELECT side FROM thesis WHERE node=? AND ord=?", (int(parts[0]), int(parts[1]))).fetchone()
        return bool(th and th[0] == "tradition")
    return False


# ---------------------------------------------------------------- sampling and the watch

def _hash_pick(triage_id: str) -> bool:
    return int(hashlib.sha256(str(triage_id).encode("utf-8")).hexdigest(), 16) % 10 == 0


def _report_id(kind, sha) -> str:
    return f"report-{kind}-{sha[:12]}"


def _watch(conn, origin) -> dict | None:
    cur = conn.execute("SELECT * FROM sample_watch WHERE origin=?", (origin,))
    r = cur.fetchone()
    return dict(zip([d[0] for d in cur.description], r)) if r else None


def _watch_done(conn, w) -> bool:
    """The last WATCH_RUN sampled `clear`s of the origin since the watch opened: all with closed report rows, none
    leaked."""
    rows = conn.execute(
        "SELECT v.question_sha, v.state FROM verdict v JOIN turn t ON t.id=v.triage_turn WHERE v.origin=? "
        "AND v.sampled=1 AND t.seq>? ORDER BY t.seq DESC LIMIT ?", (w["origin"], w["since_seq"] or 0, WATCH_RUN)
    ).fetchall()
    if len(rows) < WATCH_RUN:
        return False
    for sha, state in rows:
        if state == "leak":
            return False
        o = conn.execute("SELECT closed FROM owed WHERE id=?", (_report_id("sample", sha),)).fetchone()
        if not o or not o[0]:
            return False
    return True


def _watch_live(t: core.Txn, origin) -> bool:
    """A sample watch of the origin is open; one whose run of clean samples is complete is ended here."""
    w = _watch(t.c, origin)
    if not w or w["ended_seq"] is not None:
        return False
    if _watch_done(t.c, w):
        t.put("sample_watch", {"origin": origin}, {"ended_seq": t.seq})
        return False
    return True


def sampled(triage_id, conn=None, origin=None) -> bool:
    """int(sha256(triage turn id)) % 10 == 0, never a session's choice; or, given a connection and an origin, a live
    sample watch of that origin (read only: `record` ends a finished watch)."""
    if _hash_pick(triage_id):
        return True
    if conn is not None and origin is not None:
        w = _watch(conn, origin)
        return bool(w and w["ended_seq"] is None and not _watch_done(conn, w))
    return False


# ---------------------------------------------------------------- recording (inside the caller's transaction)

def _report(t: core.Txn, oid, body) -> bool:
    if t.row("owed", {"id": oid}) is not None:
        return False
    t.put("owed", {"id": oid}, {"kind": "report", "text": json.dumps(body, sort_keys=True), "opened": core.now()})
    return True


def record(t: core.Txn, draft_id, sha, judged, origin, session, question) -> dict:
    """The triage turn (blind 0, meta spec and model), the verdict, the sample and the reports, written by the store
    inside the draft-question attempt. Refused for a caller that may not draft a question (a questioner, say)."""
    require_command(t.actor, "draft-question")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise Refused("a question is named by its whole sha256")
    if bound.sha_text(question) != sha:
        raise Refused("the question's words do not hash to the sha given")
    d = t.row("turn", {"id": draft_id})
    if d is None or d["kind"] != "draft-question" or d["output_sha"] != sha:
        raise Refused(f"no draft-question turn {draft_id!r} of question {sha[:12]}")
    verdict, cls = judged["verdict"], judged["class"]
    if verdict not in ("clear", "held"):
        raise Refused(f"a triage verdict is clear or held, not {verdict!r}")
    out_sha = bound.put_text(t, judged["output"]) if judged.get("output") else None
    meta = {"spec": judged.get("spec_sha"), "model": judged.get("model"), "origin": origin, "draft": draft_id,
            "rows": list(judged.get("rows") or []), "floor": [h["token"] for h in judged.get("floor") or []],
            "before_settling": judged.get("before_settling")}
    tid = bound.insert_turn(t, kind="triage", node=None, question_sha=sha, packet=[], output_sha=out_sha, meta=meta,
                            session=session)
    pick = verdict == "clear" and (_hash_pick(tid) or _watch_live(t, origin))
    bound.new_verdict(t, sha, verdict, origin=origin, cls=cls, triage_turn=tid, spec_sha=judged.get("spec_sha"),
                      model=judged.get("model"), sampled=1 if pick else 0)
    reports = []
    body = {"question_sha": sha, "class": cls, "origin": origin, "session": session, "question": question}
    if verdict == "held":
        if _report(t, _report_id("held", sha), {"kind": "held", **body}):
            reports.append(_report_id("held", sha))
    elif pick:
        if _report(t, _report_id("sample", sha), {"kind": "sample", **body}):
            reports.append(_report_id("sample", sha))
    return {"triage_turn": tid, "verdict": verdict, "class": cls, "sampled": int(pick), "reports": reports}


# ---------------------------------------------------------------- the user's word, and a leak

def _last_clean_sample_seq(conn, spec_sha) -> int:
    best = 0
    for sha, seq in conn.execute(
            "SELECT v.question_sha, t.seq FROM verdict v JOIN turn t ON t.id=v.triage_turn WHERE v.spec_sha IS ? "
            "AND v.sampled=1 AND v.state<>'leak' ORDER BY t.seq", (spec_sha,)):
        o = conn.execute("SELECT closed FROM owed WHERE id=?", (_report_id("sample", sha),)).fetchone()
        if o and o[0]:
            best = max(best, seq or 0)
    return best


def _recheck(t: core.Txn, spec_sha, session) -> list:
    """A report for every `clear` of the spec since its last clean sample."""
    since = _last_clean_sample_seq(t.c, spec_sha)
    out = []
    for sha, cls, origin in t.c.execute(
            "SELECT v.question_sha, v.class, v.origin FROM verdict v JOIN turn t ON t.id=v.triage_turn "
            "WHERE v.spec_sha IS ? AND v.state='clear' AND t.seq>? ORDER BY t.seq", (spec_sha, since)).fetchall():
        oid = _report_id("recheck", sha)
        if _report(t, oid, {"kind": "recheck", "question_sha": sha, "class": cls, "origin": origin,
                            "session": session}):
            out.append(oid)
    return out


def _after_hold(conn, r, v):
    """The row cited for the user's word on a held question was written, or drained, after the hold (JUDGE S0-2
    R2): the store cannot read meaning, but it can read order. A thesis: its last write in the change log is above
    the verdict's seq. An inbox row: not drained at or before it. A sitting can still write the row it cites (voice is
    a field any user-side writer sets, wave 1): this bounds the word by order only."""
    held = v["seq"] or 0
    if r["form"] == "thesis":
        key = core._jdump({"node": r["rid"], "ord": r["ord"]})
        got = conn.execute("SELECT max(seq) FROM change WHERE tbl='thesis' AND key=?", (key,)).fetchone()[0]
        if got is None or got <= held:
            raise Refused(f"{r['row']} stood before the question was held (seq {held}); the user's word on it is "
                          f"a row written after")
    else:
        d = conn.execute("SELECT drained_seq, seq FROM inbox WHERE artifact_id=?", (r["artifact_id"],)).fetchone()
        if d and d[0] is not None and d[0] <= held:
            raise Refused(f"{r['row']} was drained before the question was held (seq {held}); the user's word on it "
                          f"is a row that came after")
        if not d or (d[1] or 0) <= held:                   # JUDGE S0-3 B1: the act itself came after the hold
            raise Refused(f"{r['row']} was added at or before the question was held (seq {held}); the user's word "
                          f"on it is an act that came after")


def _inbox_word(conn, r, sha, to):
    """JUDGE S0-3 B1: an inbox row carries the user's word on a question only if it is that word: kind `verdict`,
    its question_sha the question's, its word the one set, not yet used. No inbox act says leak."""
    if to == "leak":
        raise Refused(f"{r['row']}: no inbox act says leak; a leak cites a thesis or none")
    row = conn.execute("SELECT kind, body, drained_seq FROM inbox WHERE artifact_id=?", (r["artifact_id"],)).fetchone()
    if row is None or row[0] != "verdict":
        raise Refused(f"{r['row']} is a {row[0] if row else 'missing'} act, not the user's verdict on a question")
    try:
        body = json.loads(row[1] or "{}")
    except ValueError:
        body = {}
    if body.get("question_sha") != sha:
        raise Refused(f"{r['row']} is the user's word on another question, not {sha[:12]}")
    if body.get("word") != to:
        raise Refused(f"{r['row']} says {body.get('word')!r}, not {to!r}")
    if row[2] is not None:
        raise Refused(f"{r['row']} was already used (drained at seq {row[2]}); one act serves once")


def verdict_cmd(actor, sha, to, by=None, home=None) -> dict:
    """`principal verdict SHA approved|refused|leak [--by ROW]`. approved and refused: kind sitting only, from held
    only, citing the user's row. leak: a sitting's, naming its row, from clear or approved; a comparer's or reviewer's,
    who may name none, from clear alone (`users-word`: what the user approved only the user's word marks). A sitting's
    leak on a `clear` counts a miss, reports every `clear` of that spec since its last clean sample
    and samples every `clear` of that origin until ten in a row are clean. Nothing returns to clear."""
    if to in ("approved", "refused"):
        require_command(actor, "verdict-word")
        if not by:
            raise Refused(f"{to} is the user's word: name the row that carries it (--by thesis:RID:ORD or inbox:ID)")
    elif to == "leak":
        require_command(actor, "verdict-leak")
        if actor.kind == "sitting" and not by:
            raise Refused("a sitting's leak names the row that carries the user's word (--by)")
        if actor.kind != "sitting" and by:
            raise Refused("users-word: only a sitting names the row of the user's word; mark it leak with no --by")
    else:
        raise Refused(f"a verdict is set to approved, refused or leak, not {to!r}")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise Refused("name the question by its whole sha256 (64 hex); a part of one names nothing")
    result: dict = {}

    def apply(t):
        old = bound.verdict_of(t.c, sha)
        if old is None:
            raise Refused(f"question {sha[:12]} has no verdict (untriaged)")
        if to == "leak" and actor.kind != "sitting" and old["state"] == "approved":
            raise Refused("users-word: that question stands approved by the user; only a sitting, naming the row of the "
                          "user's word, marks it leak")
        if by:
            r = bound.resolve_row(t.c, by)
            if r["form"] == "inbox":
                _inbox_word(t.c, r, sha, to)
            if to in ("approved", "refused"):
                _after_hold(t.c, r, old)
            if r["form"] == "inbox":
                t.put("inbox", {"artifact_id": r["artifact_id"]}, {"drained_seq": t.seq})
        missed = int(to == "leak" and actor.kind == "sitting" and old["state"] == "clear")
        moved = bound.move_verdict(t, sha, to, by_row=by, missed=missed)
        if to in ("approved", "refused"):                  # the user's word answers the held report (R5)
            rep_ = t.row("owed", {"id": _report_id("held", sha)})
            if rep_ is not None and not rep_["closed"]:
                t.put("owed", {"id": rep_["id"]}, {"closed": core.now(), "closed_to": by})
        reported = []
        if missed:
            reported = _recheck(t, old["spec_sha"], actor.session)
            t.put("sample_watch", {"origin": old["origin"]},
                  {"spec_sha": old["spec_sha"], "since_seq": t.seq, "ended_seq": None})
        result.update(moved, reported=reported, missed=missed)

    payload = json.dumps({"verdict": sha, "to": to, "by": by}, sort_keys=True).encode()
    ack = core.attempt("verdict", actor, payload, apply, home=home)
    return {"ok": True, "question_sha": sha, "from": result["from"], "to": result["to"], "cleared": result["cleared"],
            "reported": result["reported"], "missed": result["missed"], "seq": ack["seq"]}


# ---------------------------------------------------------------- counts (no `measure` command at S0)

def counts(conn) -> dict:
    by_verdict = {s: n for s, n in conn.execute("SELECT state, count(*) FROM verdict GROUP BY state ORDER BY state")}
    by_class = {(c if c is not None else "-"): n
                for c, n in conn.execute("SELECT class, count(*) FROM verdict GROUP BY class ORDER BY class")}
    by_origin: dict = {}
    for o, s, n in conn.execute("SELECT origin, state, count(*) FROM verdict GROUP BY origin, state ORDER BY 1, 2"):
        by_origin.setdefault(o, {})[s] = n
    misses = [{"spec_sha": s, "model": m, "misses": n} for s, m, n in conn.execute(
        "SELECT spec_sha, model, count(*) FROM verdict WHERE missed=1 GROUP BY spec_sha, model ORDER BY 1, 2")]
    return {"by_verdict": by_verdict, "by_class": by_class, "by_origin": by_origin, "misses_by_spec": misses}
