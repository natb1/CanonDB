"""rule — the principal's Rule, `ordo/rule`, read in Python as the page reads it.

The shape is the one `skills/office-hours/parts/bells.md` gives near its top:
`day_start`, `days`, and `bells`, each with `time`, `time_by_day`, `name`
and `office`, an item a label or an object with `label`, `days`,
`except_days`, `off_from` and `off_to`, `ask` and `by`. Every function here
is a port of the page's pure functions (`web/ordo.html`, between its
"pure: begin" and "pure: end" marks) and reads a Rule as the page does:
what the page ignores, this ignores, and where the page drops a bell or an
item, so does this. `tools/test_rule.py` runs one table of cases against
both.

Times are the viewer's local time, a naive ``datetime`` here; an aware one
is taken to this machine's local time first, which is assumed to be the
viewer's. A Rule day is named by its calendar date; its bells are counted
in minutes from that date's midnight, a bell before `day_start` past 1440,
so that it rings after midnight, at the end of the Rule's day.

Nothing here reads a file or writes one.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

#: the weekdays by number, Sunday 0, as the Rule names them
DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
#: a day's minutes
DAY = 1440

_HHMM = re.compile(r"([0-9]{2}):([0-9]{2})")
_MD = re.compile(r"([0-9]{1,2})-([0-9]{1,2})")
_DONE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T\S*")
_STATE = re.compile(r"(taken|overruled|notdue)(\s|$)")


def _str(v) -> str:
    return v if isinstance(v, str) else ""


def _arr(v) -> list:
    return v if isinstance(v, list) else []


def slug(s) -> str:
    """A label as a key's slug: lower case, every run of characters but
    a-z and 0-9 one `-`, trimmed of `-`, cut to sixty, `item` where empty."""
    out = re.sub(r"[^a-z0-9]+", "-", _str(s).lower()).strip("-")[:60]
    return out or "item"


def to_min(t) -> Optional[int]:
    """`HH:MM`, two digits each, as minutes from midnight; None where it is
    not one."""
    m = _HHMM.fullmatch(_str(t))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return h * 60 + mi if h < 24 and mi < 60 else None


def clock_text(m: int) -> str:
    """Minutes of a Rule day as `HH:MM`, a time past midnight wrapped."""
    return "%02d:%02d" % ((m // 60) % 24, m % 60)


def day_key(x) -> str:
    """A weekday given as 0 to 6 (Sunday 0) or a name in any case, read by
    its first three letters, as `sun` to `sat`; "" where neither."""
    if isinstance(x, bool):
        return ""
    if isinstance(x, (int, float)):
        return DAYS[int(x)] if 0 <= x < 7 and float(x).is_integer() else ""
    s = _str(x)[:3].lower()
    return s if s in DAYS else ""


def day_in(lst, wd: int) -> bool:
    return any(day_key(x) == DAYS[wd] for x in _arr(lst))


def md_num(s) -> Optional[int]:
    """`MM-DD` as MM*100+DD, or None."""
    m = _MD.fullmatch(_str(s))
    if not m:
        return None
    mo, d = int(m.group(1)), int(m.group(2))
    return mo * 100 + d if 1 <= mo <= 12 and 1 <= d <= 31 else None


def is_off(o: dict, md: int) -> bool:
    """Whether an item's inclusive off range of the year holds ``md``; it
    wraps the new year where `off_from` is the later."""
    f, t = md_num(o.get("off_from")), md_num(o.get("off_to"))
    if f is None or t is None:
        return False
    return f <= md <= t if f <= t else (md >= f or md <= t)


@dataclass(frozen=True)
class Day:
    """A Rule day: its calendar date, its weekday (Sunday 0), its MMDD, the
    Rule's `day_start` in minutes, and, for the day at a moment, the
    minutes from its midnight (past 1440 before `day_start`)."""
    date: datetime.date
    wd: int
    md: int
    ds: int
    mins: Optional[int] = None

    @property
    def name(self) -> str:
        """The date as the marks' document names it, `YYYY-MM-DD`."""
        return self.date.isoformat()


def applies(o: dict, day: Day) -> bool:
    """Whether an office item applies on the Rule day."""
    days = o.get("days")
    if isinstance(days, list) and days and not day_in(days, day.wd):
        return False
    if day_in(o.get("except_days"), day.wd):
        return False
    return not is_off(o, day.md)


def day_start(rule) -> int:
    got = to_min(rule.get("day_start")) if isinstance(rule, dict) else None
    return 0 if got is None else got


def local(at: datetime.datetime) -> datetime.datetime:
    """``at`` as a naive local time: an aware one taken to this machine's
    local time."""
    return at.astimezone().replace(tzinfo=None) if at.tzinfo is not None else at


def day_of(rule, date: datetime.date) -> Day:
    """The Rule day of a calendar date."""
    return Day(date, (date.weekday() + 1) % 7, date.month * 100 + date.day, day_start(rule))


def rule_day(rule, at: datetime.datetime) -> Day:
    """The Rule's day at a moment: before `day_start` still the calendar
    date before, its minutes then counted past 1440."""
    at = local(at)
    ds = day_start(rule)
    mins = at.hour * 60 + at.minute
    early = mins < ds
    d = day_of(rule, at.date() - datetime.timedelta(days=1 if early else 0))
    return Day(d.date, d.wd, d.md, d.ds, mins + DAY if early else mins)


def bell_time(bell, wd: int) -> str:
    """The bell's time on a weekday: `time_by_day` for that day where it is
    a valid time, else `time` (the last valid key naming the day wins, as on
    the page)."""
    t = _str(bell.get("time")) if isinstance(bell, dict) else ""
    by = bell.get("time_by_day") if isinstance(bell, dict) else None
    if isinstance(by, dict):
        for k, v in by.items():
            if day_key(k) == DAYS[wd] and to_min(v) is not None:
                t = _str(v)
    return t


@dataclass(frozen=True)
class Bell:
    """A bell of a Rule day: the bell as the Rule gives it, and its minutes
    from the Rule day's midnight."""
    bell: dict
    m: int

    @property
    def time(self) -> str:
        """Its base `time`, which names it in the marks' keys."""
        return _str(self.bell.get("time"))

    @property
    def at(self) -> str:
        """The time it rings that day, `HH:MM`."""
        return clock_text(self.m)


def bells(rule, day: Day) -> List[Bell]:
    """The bells of the Rule day in order; none on a weekday `days` leaves
    out; a bell without a valid `time` dropped; a bell before `day_start`
    after midnight."""
    if not isinstance(rule, dict) or not isinstance(rule.get("bells"), list):
        return []
    days = rule.get("days")
    if isinstance(days, list) and days and not day_in(days, day.wd):
        return []
    out = []
    for b in rule["bells"]:
        if not isinstance(b, dict) or to_min(b.get("time")) is None:
            continue
        m = to_min(bell_time(b, day.wd))
        if m is None:
            continue
        out.append(Bell(b, m + DAY if m < day.ds else m))
    # a stable sort, as the page's
    return sorted(out, key=lambda x: x.m)


def ring_at(day: Day, m: int) -> datetime.datetime:
    """The local moment a bell of ``m`` minutes rings on the Rule day."""
    return datetime.datetime.combine(day.date, datetime.time()) + datetime.timedelta(minutes=m)


def latest_rung(rule, day: Day) -> Tuple[Optional[Bell], Optional[Bell]]:
    """The latest bell rung by ``day.mins`` and the next to ring."""
    rung = nxt = None
    for x in bells(rule, day):
        if day.mins is not None and x.m <= day.mins:
            rung = x
        elif nxt is None:
            nxt = x
    return rung, nxt


def office_items(bell, day: Day) -> List[Dict[str, object]]:
    """The bell's office items that apply on the Rule day, each {key, label,
    ask, session}; keys made over the whole list, so that filtering never
    shifts them, from the bell's base time."""
    b = bell.bell if isinstance(bell, Bell) else bell
    raw = []
    for o in _arr(b.get("office") if isinstance(b, dict) else None):
        if isinstance(o, str):
            o = {"label": o}
        if isinstance(o, dict) and _str(o.get("label")):
            raw.append(o)
    prefix = "bell-" + _str(b.get("time")).replace(":", "", 1)
    seen, out = set(), []
    for o in raw:
        k, n = prefix + "-" + slug(o["label"]), 2
        while k in seen:
            k = prefix + "-" + slug(o["label"]) + "-%d" % n
            n += 1
        seen.add(k)
        if applies(o, day):
            out.append({"key": k, "label": o["label"], "ask": o.get("ask") is True,
                        "session": o.get("by") == "session"})
    return out


def mark_state(v) -> str:
    """A mark as a state: open, taken, done, overruled or notdue; a value
    that is none of them is open."""
    if not isinstance(v, str):
        return "open"
    m = _STATE.match(v)
    if m:
        return m.group(1)
    return "done" if _DONE.fullmatch(v) else "open"


def unresolved(rule, ticks, bell, day: Day) -> List[Dict[str, object]]:
    """The principal's items of the bell left unresolved on the Rule day by
    its marks, taken before open, each in the office's order; items run by
    the session are not the principal's and are left out. ``ticks`` are the
    marks of that very day (`ordo/ticks-<day.name>`), or None."""
    ticks = ticks if isinstance(ticks, dict) else {}
    mine = [dict(it, state=mark_state(ticks.get(it["key"])))
            for it in office_items(bell, day) if not it["session"]]
    return [it for it in mine if it["state"] == "taken"] + \
        [it for it in mine if it["state"] == "open"]
