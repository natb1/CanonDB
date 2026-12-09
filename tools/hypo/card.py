"""card — the check on a write of the page's ``ordo/current`` before it is sent.

The page draws what the document holds and says nothing of a field it
cannot draw: a reading of tradition given as a plain string draws an empty
line, a prediction that is not an object draws "No prediction was sealed",
notes or paragraphs given as one string draw nothing, a kind outside the
four is drawn as `work` and then shows a recommendation, and a time that does
not parse is drawn bare. A question that carries a recommendation or a `how`
breaks the rule that a question is put alone. This module reads the object
about to be written, whole or a partial ``update`` holding any of its
fields, and returns one finding per fault. An empty list is a write the page
can draw.

A field may be removed by the deletion marker ``{"__delete__": true}``,
which is taken wherever a field may stand.

Given the clock (``now``), the check also refuses a time the write puts
more than ``AHEAD`` seconds after it: a time is read from the clock as it
is written, and one typed ahead of it bars the next session's
`resolved_at` until the clock passes it. ``stamp`` writes the clock into
the write, so that no time is typed. ``holding`` reads, for the card as
stored, the Rule and the day's marks, what the card puts now and whether
its pending action holds the card through the next bell; it refuses
nothing.

Nothing here reaches the network or writes the page.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
from typing import List, Optional, Tuple

from . import rule as rules

#: the parts of a prediction the page draws
PREDICTION = ("predicted", "diverged", "addressed")

#: the four kinds of action; the page draws any other as `work`
KINDS = ("question", "office", "work", "review")

#: the fields of `next` the card draws: a write holding one carries the action's kind and prompt
DRAWN = ("kind", "prompt", "case", "line", "recommendation", "how", "put_at")

#: an ISO 8601 time with its offset, as every stamp the speaker writes is
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$")


def deleted(value) -> bool:
    """The deletion marker, which removes the field it stands for."""
    return isinstance(value, dict) and value.get("__delete__") is True and len(value) == 1


def _texts(value) -> bool:
    """A string or a list of strings."""
    return isinstance(value, str) or _strings(value)


def _strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def _filled(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _time(value) -> bool:
    if not isinstance(value, str) or not ISO.match(value):
        return False
    try:
        datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _present(holder: dict, key: str) -> bool:
    """The field is written with a value, not removed."""
    return key in holder and not deleted(holder[key])


def _list_of_strings(holder: dict, key: str, where: str) -> List[str]:
    if not _present(holder, key):
        return []
    value = holder[key]
    if isinstance(value, str):
        return ["%s is a string; the page draws only a list of strings there, so it would show "
                "nothing" % where]
    if not _strings(value):
        return ["%s is not a list of strings" % where]
    return []


def _readings(context: dict, side: str) -> List[str]:
    value = context[side]
    if deleted(value):
        return []
    if not isinstance(value, list):
        return ["context.%s is not a list of objects {who, text}" % side]
    out = []
    for n, item in enumerate(value):
        where = "context.%s[%d]" % (side, n)
        if not isinstance(item, dict):
            out.append("%s is not an object {who, text}; the page draws it as an empty line"
                       % where)
            continue
        for key in ("who", "text"):
            if not _filled(item.get(key)):
                out.append("%s has no %s, a non-empty string" % (where, key))
    return out


def _prediction(value) -> List[str]:
    if deleted(value):
        return []
    if not isinstance(value, dict):
        return ["context.prediction is not an object of %s" % ", ".join(PREDICTION)]
    out = []
    for key in sorted(value):
        if key not in PREDICTION:
            out.append("context.prediction holds %r, which the page does not draw; its keys "
                       "are %s" % (key, ", ".join(PREDICTION)))
        elif not deleted(value[key]) and not _texts(value[key]):
            out.append("context.prediction.%s is not a string or a list of strings" % key)
    return out


def _log(value) -> List[str]:
    if deleted(value):
        return []
    if not isinstance(value, list):
        return ["context.log is not a list of records {at, paragraphs}"]
    out = []
    for n, record in enumerate(value):
        where = "context.log[%d]" % n
        if not isinstance(record, dict):
            out.append("%s is not an object {at, paragraphs}" % where)
            continue
        if "at" not in record:
            out.append("%s has no at" % where)
        elif not _time(record["at"]):
            out.append("%s.at is not an ISO time with its offset; the page would draw it "
                       "bare" % where)
        if "paragraphs" in record and not _texts(record["paragraphs"]):
            out.append("%s.paragraphs is not a string or a list of strings" % where)
    return out


def _context(context) -> List[str]:
    if deleted(context):
        return []
    if not isinstance(context, dict):
        return ["context is not an object"]
    out = []
    if _present(context, "heading") and not isinstance(context["heading"], str):
        out.append("context.heading is not a string")
    out.extend(_list_of_strings(context, "paragraphs", "context.paragraphs"))
    out.extend(_list_of_strings(context, "notes", "context.notes"))
    if _present(context, "at") and not _time(context["at"]):
        out.append("context.at is not an ISO time with its offset")
    for side in ("for", "against"):
        if side in context:
            out.extend(_readings(context, side))
    if "prediction" in context:
        out.extend(_prediction(context["prediction"]))
    if "log" in context:
        out.extend(_log(context["log"]))
    return out


def _recommends(value) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(isinstance(x, str) and x.strip() for x in value)
    return False


def _kind(holder: dict, where: str) -> List[str]:
    if _present(holder, "kind") and holder["kind"] not in KINDS:
        return ["%s.kind %r is not one of %s; the page would draw it as work"
                % (where, holder["kind"], ", ".join(KINDS))]
    return []


def _next(value) -> List[str]:
    if deleted(value):
        return []
    if not isinstance(value, dict):
        return ["next is not an object"]
    out = []
    if any(_present(value, key) for key in DRAWN):
        for key in ("kind", "prompt"):
            if not _filled(value.get(key)):
                out.append("next has no %s; a write of a field the card draws carries the "
                           "action's kind and prompt" % key)
    out.extend(_kind(value, "next"))
    for key in ("prompt", "case", "line", "how"):
        if _present(value, key) and not isinstance(value[key], str):
            out.append("next.%s is not a string" % key)
    if _present(value, "recommendation") and not _texts(value["recommendation"]):
        out.append("next.recommendation is not a string or a list of strings; the page would "
                   "show none")
    kind = value.get("kind")
    if kind == "question" and _recommends(value.get("recommendation")):
        out.append("next is a question and carries a recommendation; a question is put "
                   "with none")
    if kind in ("question", "review") and _recommends(value.get("how")):
        out.append("next is a %s and carries a how; a how is never set for a question or a "
                   "review" % kind)
    for key in ("put_at", "resolved_at"):
        if _present(value, key) and not _time(value[key]):
            out.append("next.%s is not an ISO time with its offset" % key)
    if _present(value, "resolved_at") and _filled(value.get("prompt")) \
            and _time(value.get("resolved_at")) and not (
                _time(value.get("put_at"))
                and _when(value["resolved_at"]) < _when(value["put_at"])):
        out.append("next carries a prompt and a resolved_at not before its put_at; a resolved "
                   "action is written clear (card.py clear), every field but put_at, "
                   "resolved_at and asks removed, and resolved_at alone is an update of its own")
    if _present(value, "deferred"):
        out.extend(_deferred(value["deferred"]))
    if _present(value, "reload"):
        out.extend(_reload(value))
    if _present(value, "reading"):
        out.extend(_reading(value))
    return out


#: a commit's id as `next.reload` carries it: the whole id, forty hex digits
COMMIT = re.compile(r"^[0-9a-f]{40}$")


def _reload(value: dict) -> List[str]:
    """``next.reload``, the commit of a merged build whose reload of the
    plugin the action asks for, which `tools/reload.py check --current`
    reads: a commit's id, on a `work` action alone."""
    out = []
    if not (isinstance(value["reload"], str) and COMMIT.match(value["reload"])):
        out.append("next.reload is not a commit's whole id of forty lowercase hex digits")
    if value.get("kind") != "work":
        out.append("next.reload is given on a %r; the reload of the plugin is put as a work "
                   "action" % value.get("kind"))
    return out


#: what a reading's record must say for its question to be shown
READ_TOOL, CLEAR = "lead.py record", "does not lead"


def _reading(value: dict) -> List[str]:
    """``next.reading``, the path of the record of the reading of a question
    for the AI's own record (``lead.py record``), which a review that shows
    such a question names: the record must be of exactly the question the
    prompt shows, beside it as ``question.md``, and say it does not lead."""
    path = value["reading"]
    if not isinstance(path, str) or not os.path.isabs(path):
        return ["next.reading is not the absolute path of a question's lead.json"]
    if value.get("kind") != "review":
        return ["next.reading is given on a %r; a question for the AI's record is shown "
                "as a review" % value.get("kind")]
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        with open(os.path.join(os.path.dirname(path), "question.md"), "rb") as fh:
            raw = fh.read()
    except (OSError, ValueError) as exc:
        return ["next.reading cannot be read with its question beside it: %s" % exc]
    out = []
    if not isinstance(got, dict) or got.get("tool") != READ_TOOL:
        return ["next.reading is not a record %s wrote" % READ_TOOL]
    if got.get("sha256") != hashlib.sha256(raw).hexdigest():
        out.append("next.reading is of another text than the question beside it: read it "
                   "again before it is shown")
    if got.get("verdict") != CLEAR:
        out.append("next.reading says the question leads the answerer: it is never shown")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if not isinstance(value.get("prompt"), str) or text is None \
            or " ".join(text.split()) != " ".join(value["prompt"].split()):
        out.append("next.prompt is not the question its reading was of, word for word")
    return out


def _deferred(value) -> List[str]:
    """``next.deferred``, which the page shows only where its prompt is set."""
    if not isinstance(value, dict):
        return ["next.deferred is not an object {prompt, reason, kind, line}"]
    out = []
    if not _filled(value.get("prompt")):
        out.append("next.deferred has no prompt; the page would not show it")
    for key in ("reason", "line"):
        if _present(value, key) and not isinstance(value[key], str):
            out.append("next.deferred.%s is not a string" % key)
    out.extend(_kind(value, "next.deferred"))
    return out


def _office_deferred(value) -> List[str]:
    """``office_deferred``, which the page ignores unless ``since`` is a time
    and ``bell`` a base time without its colon."""
    if deleted(value):
        return []
    if not isinstance(value, dict):
        return ["office_deferred is not an object {reason, since, bell}"]
    out = []
    if not _time(value.get("since")):
        out.append("office_deferred.since is not an ISO time with its offset; the page "
                   "would ignore the set-aside")
    if not (isinstance(value.get("bell"), str) and re.match(r"^\d{4}$", value["bell"])):
        out.append("office_deferred.bell is not a bell's base time as HHMM; the page would "
                   "ignore the set-aside")
    if _present(value, "reason") and not isinstance(value["reason"], str):
        out.append("office_deferred.reason is not a string")
    return out


def _queue(value) -> List[str]:
    if deleted(value):
        return []
    if not isinstance(value, list):
        return ["queue is not a list of actions"]
    out = []
    for n, item in enumerate(value):
        where = "queue[%d]" % n
        if not isinstance(item, dict):
            out.append("%s is not an object; the page drops it" % where)
            continue
        if not (_filled(item.get("title")) or _filled(item.get("prompt"))):
            out.append("%s has neither title nor prompt; the page drops it" % where)
        out.extend(_kind(item, where))
    return out


#: how many seconds after the clock a time written may stand
AHEAD = 60

#: the word that stands for the clock in a time field until ``stamp`` writes it
NOW = "now"


def _time_fields(update) -> List[Tuple[str, dict, object]]:
    """Every time field the write holds: (where, its holder, its key)."""
    out: List[Tuple[str, dict, object]] = []
    if not isinstance(update, dict):
        return out
    if "updated" in update:
        out.append(("updated", update, "updated"))
    nxt = update.get("next")
    if isinstance(nxt, dict):
        for key in ("put_at", "resolved_at"):
            if key in nxt:
                out.append(("next." + key, nxt, key))
    ctx = update.get("context")
    if isinstance(ctx, dict):
        if "at" in ctx:
            out.append(("context.at", ctx, "at"))
        if isinstance(ctx.get("log"), list):
            for n, record in enumerate(ctx["log"]):
                if isinstance(record, dict) and "at" in record:
                    out.append(("context.log[%d].at" % n, record, "at"))
    od = update.get("office_deferred")
    if isinstance(od, dict) and "since" in od:
        out.append(("office_deferred.since", od, "since"))
    return out


def _ahead(update, now: datetime.datetime) -> List[str]:
    """The times the write puts more than AHEAD seconds after the clock."""
    out = []
    for where, holder, key in _time_fields(update):
        value = holder[key]
        if not _time(value):
            continue
        late = (_when(value) - now).total_seconds()
        if late > AHEAD:
            out.append("%s %s is %d seconds after the clock (%s); a time is read from the "
                       "clock as it is written, never typed ahead (card.py check --stamp)"
                       % (where, value, late, now.isoformat(timespec="seconds")))
    return out


def clock_text(now: Optional[datetime.datetime] = None) -> str:
    """The clock as every stamp is written: local, to the second, with its
    offset."""
    now = now or datetime.datetime.now().astimezone()
    return now.astimezone().replace(microsecond=0).isoformat()


def stamp(update, at: str) -> List[str]:
    """Write ``at``, the clock, into the write in place: into `updated`,
    which every write sets, and into every time field that holds the word
    NOW, which stands for a time the write puts new. Returns where it
    wrote."""
    if not isinstance(update, dict):
        return []
    done = []
    for where, holder, key in _time_fields(update):
        if holder[key] == NOW:
            holder[key] = at
            done.append(where)
    if update.get("updated") != at:
        update["updated"] = at
        if "updated" not in done:
            done.insert(0, "updated")
    return done


def check(update, now: Optional[datetime.datetime] = None) -> List[str]:
    """The findings on an object about to be written to ``ordo/current``;
    given the clock, ``now`` (aware), a time more than AHEAD seconds after
    it among them."""
    if not isinstance(update, dict):
        return ["the write is not a JSON object"]
    out = []
    if now is not None:
        out.extend(_ahead(update, now))
    if "context" in update:
        out.extend(_context(update["context"]))
    if "next" in update:
        out.extend(_next(update["next"]))
    if "queue" in update:
        out.extend(_queue(update["queue"]))
    if "office_deferred" in update:
        out.extend(_office_deferred(update["office_deferred"]))
    if _present(update, "background") and not _strings(update["background"]):
        out.append("background is not a list of strings")
    if "updated" not in update:
        out.append("the write has no updated; every write sets it")
    elif not _time(update["updated"]):
        out.append("updated is not an ISO time with its offset")
    return out


#: what of a resolved action stays once it is written clear: what the page
#: reads for an office it carried
KEPT = ("put_at", "resolved_at", "asks")


def _when(value):
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        return None


def clear(current, updated: str):
    """The update that writes a resolved action clear: the deletion marker
    for each field of the stored ``ordo/current``'s `next` but those KEPT,
    with ``updated``. Returns (update, findings);
    refuses a document whose `next` is not resolved, that is with no
    `resolved_at` at or after its `put_at`."""
    if isinstance(current, dict) and isinstance(current.get("data"), dict) \
            and "next" not in current:
        current = current["data"]
    if not isinstance(current, dict):
        return None, ["the stored ordo/current is not a JSON object"]
    nxt = current.get("next")
    if not isinstance(nxt, dict):
        return None, ["the stored ordo/current has no next to write clear"]
    resolved = _when(nxt.get("resolved_at")) if _time(nxt.get("resolved_at")) else None
    if resolved is None:
        return None, ["next has no resolved_at: an action is written clear only once it "
                      "is resolved"]
    put = _when(nxt.get("put_at")) if _time(nxt.get("put_at")) else None
    if put is not None and resolved < put:
        return None, ["next.resolved_at is before its put_at: the action now put is not "
                      "resolved"]
    if not _time(updated):
        return None, ["updated is not an ISO time with its offset"]
    gone = {key: {"__delete__": True} for key in sorted(nxt) if key not in KEPT}
    if not gone:
        return None, ["next is already clear"]
    return {"next": gone, "updated": updated}, []


# --- what the card puts, read: the pending action and the bells -------------

def _stored(current) -> dict:
    if isinstance(current, dict) and isinstance(current.get("data"), dict) \
            and "next" not in current:
        return current["data"]
    return current if isinstance(current, dict) else {}


def _local(value) -> Optional[datetime.datetime]:
    got = _when(value) if _time(value) else None
    return rules.local(got) if got is not None else None


def _pending(nxt) -> Optional[dict]:
    """``next`` where it is an action put and not resolved, that asks
    something of the principal: its put_at as a local time."""
    if not isinstance(nxt, dict) or not _filled(nxt.get("prompt")):
        return None
    put = _local(nxt.get("put_at"))
    if put is None:
        return None
    res = _local(nxt.get("resolved_at"))
    return {"put": put, "resolved": res if res is not None and res >= put else None,
            "asks": nxt.get("asks") is not False}


def carried(current, rule_doc, ticks, at: datetime.datetime) -> dict:
    """The page's reading of the card at ``at``, as `web/ordo.html`'s
    officeNow reads it: the Rule day, the latest bell rung and the next, the
    office set aside or not, and the bells the action in `next` carries
    (put before the latest bell rang, asking something, the office not set
    aside: every bell of the day rung after it was put), each with the
    principal's items it leaves unresolved by ``ticks``, the marks of that
    Rule day; ``hold`` where the action is unresolved and holds the card."""
    current = _stored(current)
    day = rules.rule_day(rule_doc, at)
    rung, coming = rules.latest_rung(rule_doc, day)
    nxt = current.get("next")
    pend = _pending(nxt)
    unres = rules.unresolved(rule_doc, ticks, rung, day) if rung else []
    od = current.get("office_deferred")
    since = _local(od.get("since")) if isinstance(od, dict) else None
    aside = bool(rung and unres and since is not None
                 and isinstance(od.get("bell"), str)
                 and od["bell"] == rung.time.replace(":", "", 1)
                 and rules.ring_at(day, rung.m) <= since)
    carry = []
    if rung and not aside and pend and pend["asks"] and pend["put"] < rules.ring_at(day, rung.m):
        for b in rules.bells(rule_doc, day):
            if b.m <= day.mins and rules.ring_at(day, b.m) > pend["put"]:
                carry.append((b, rules.unresolved(rule_doc, ticks, b, day)))
    left = [it for _, items in carry for it in items]
    hold = bool(carry and left and pend and pend["resolved"] is None
                and not any(it["state"] == "taken" for it in left))
    return {"day": day, "rung": rung, "next_bell": coming, "unresolved": unres,
            "aside": aside, "pending": pend, "carry": carry, "hold": hold}


def _bell_words(b, day) -> str:
    name = b.bell.get("name") if isinstance(b.bell.get("name"), str) else ""
    return "the %s bell%s of %s" % (b.at, " (%s)" % name if name else "", day.name)


def _next_bell(rule_doc, day) -> Tuple[Optional[object], Optional[object]]:
    """The next bell to ring after ``day.mins``: on the Rule day, else the
    first of the next Rule day that rings one, within a week."""
    _, coming = rules.latest_rung(rule_doc, day)
    if coming is not None:
        return coming, day
    for n in range(1, 8):
        other = rules.day_of(rule_doc, day.date + datetime.timedelta(days=n))
        got = rules.bells(rule_doc, other)
        if got:
            return got[0], other
    return None, None


def holding(current, rule_doc, ticks, at: datetime.datetime) -> List[str]:
    """In words: what the card puts at ``at``, and whether the action in
    `next` holds the card through the next bell and when that bell rings.
    A statement, never a refusal."""
    got = carried(current, rule_doc, ticks, at)
    day, rung, pend = got["day"], got["rung"], got["pending"]
    out = ["rule day %s, read at %s" % (day.name, rules.local(at).strftime("%H:%M"))]
    if rung is None:
        out.append("latest bell: none rung yet this Rule day")
    else:
        out.append("latest bell: %s, %d item(s) of the principal's unresolved%s"
                   % (_bell_words(rung, day), len(got["unresolved"]),
                      ", set aside" if got["aside"] else ""))
    nxt = _stored(current).get("next")
    if pend is None:
        out.append("action: none pending (no next with a prompt and a put_at that parses)"
                   if not (isinstance(nxt, dict) and _filled(nxt.get("prompt")))
                   else "action: its put_at does not parse; it carries nothing")
    else:
        out.append("action: put %s, %s, %s" % (
            pend["put"].strftime("%Y-%m-%d %H:%M"),
            "resolved %s" % pend["resolved"].strftime("%Y-%m-%d %H:%M")
            if pend["resolved"] else "unresolved",
            "asks something of the principal" if pend["asks"] else "asks nothing (asks false)"))
    for b, items in got["carry"]:
        out.append("carried: %s, %d item(s) of the principal's unresolved%s"
                   % (_bell_words(b, day), len(items),
                      ": " + "; ".join(it["label"] for it in items) if items else ""))
    if got["hold"]:
        now = "the action, the carried office after it"
    elif got["carry"] and any(items for _, items in got["carry"]):
        now = "the carried office first (the action is resolved, or an item of it is taken)"
    elif rung is not None and got["unresolved"] and not got["aside"]:
        now = "the office of %s" % _bell_words(rung, day)
    elif pend is not None:
        now = "the action"
    else:
        now = "no action"
    out.append("the card puts now: " + now)
    bell, bday = _next_bell(rule_doc, day)
    if bell is None:
        out.append("next bell: none within a week")
        return out
    mine = [it for it in rules.office_items(bell, bday) if not it["session"]]
    if bday.date != day.date:
        ticks_then = None
        marks = "no marks of that day read"
    else:
        ticks_then = ticks
        marks = "by this day's marks" if isinstance(ticks, dict) else "no marks read"
    left = rules.unresolved(rule_doc, ticks_then, bell, bday) if mine else []
    words = "next bell: %s, rings %s, %d item(s) of the principal's unresolved (%s)" % (
        _bell_words(bell, bday), rules.ring_at(bday, bell.m).strftime("%Y-%m-%d %H:%M"),
        len(left), marks)
    out.append(words)
    through = bool(pend and pend["resolved"] is None and pend["asks"] and left
                   and pend["put"] < rules.ring_at(bday, bell.m))
    if through:
        out.append("holds through the next bell: yes: the action, unresolved, was put before "
                   "the %s bell rings, so its office waits behind it until it is resolved"
                   % bell.at)
    elif pend is None:
        out.append("holds through the next bell: no: no action is pending")
    elif pend["resolved"] is not None:
        out.append("holds through the next bell: no: the action is resolved")
    elif not pend["asks"]:
        out.append("holds through the next bell: no: the action asks nothing")
    else:
        out.append("holds through the next bell: no: that bell leaves no item of the "
                   "principal's unresolved")
    return out
