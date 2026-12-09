"""hypo/rule.py, the Rule read in Python: its own cases, and one table of
cases run against both it and the page's pure functions (web/ordo.html),
under node where node is installed. Every Rule here is invented."""

import datetime
import json
import os
import shutil
import subprocess
import unittest

from hypo import rule

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "..", "web", "ordo.html")

#: the example of bells.md
EXAMPLE = {
    "day_start": "05:00",
    "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
    "bells": [
        {"time": "08:00", "name": "Morning",
         "office": ["Water the plants", {"label": "Feed the goldfish", "ask": True},
                    {"label": "Copy out the seed list", "by": "session"}]},
        {"time": "21:00", "time_by_day": {"sat": "22:30"}, "name": "Evening",
         "office": [{"label": "Put out the recycling", "days": ["thu"]},
                    {"label": "Cover the seedlings", "off_from": "11-01", "off_to": "02-28"},
                    {"label": "Wind the clock", "except_days": ["sat"]}]}]}

#: a Rule with its edges: a bell after midnight, a bell moved past midnight
#: on one day, numbers for weekdays, a repeated label, bad entries dropped
EDGES = {
    "day_start": "04:00",
    "days": [1, 2, "WEDNESDAY", 4, 5, 6, 0, 9, "xyz"],
    "bells": [
        {"time": "23:55", "office": ["Lock up", "Lock up", "", {"label": "Lock up"},
                                     {"no": "label"}, 7]},
        {"time": "00:30", "time_by_day": {"Fri": "01:10", "sat": "bad", "7": "02:00"},
         "office": [{"label": "Read a page!", "days": [5], "except_days": ["fri"]},
                    {"label": "Stretch", "off_from": "12-20", "off_to": "01-05"}]},
        {"time": "7:15", "office": ["dropped: no valid time"]},
        {"time": "07:15", "office": ["Tea"]},
        "not a bell"]}

RULES = {"example": EXAMPLE, "edges": EDGES, "none": {}, "nodays": {"days": [],
                                                                    "bells": [{"time": "12:00"}]}}
#: moments, local, as [y, m (1-12), d, h, mi]
MOMENTS = [[2030, 1, 2, 7, 0], [2030, 1, 2, 4, 59], [2030, 1, 5, 23, 0], [2030, 1, 6, 0, 45],
           [2030, 1, 4, 3, 59], [2030, 12, 31, 12, 0], [2030, 11, 1, 21, 30],
           [2030, 3, 1, 4, 0], [2031, 1, 5, 1, 0]]
MARKS = [None, 7, "", "taken", "taken 2030-01-02T08:00:00Z", "takenly", "overruled x",
         "notdue 2030-01-02T08:00:00Z", "2030-01-02T08:10:00.000Z", "2030-01-02",
         "2030-01-02T08:10 extra", "done"]


def python_table():
    out = {}
    for name, r in RULES.items():
        rows = []
        for y, mo, d, h, mi in MOMENTS:
            day = rule.rule_day(r, datetime.datetime(y, mo, d, h, mi))
            rung, nxt = rule.latest_rung(r, day)
            rows.append({
                "date": day.name, "wd": day.wd, "mins": day.mins,
                "bells": [{"time": b.time, "m": b.m,
                           "items": [[i["key"], i["label"], i["ask"], i["session"]]
                                     for i in rule.office_items(b, day)]}
                          for b in rule.bells(r, day)],
                "rung": rung.m if rung else None, "next": nxt.m if nxt else None})
        out[name] = rows
    out["marks"] = [rule.mark_state(v) for v in MARKS]
    return out


DRIVER = r"""
var RULES = %(rules)s, MOMENTS = %(moments)s, MARKS = %(marks)s;
var out = {};
Object.keys(RULES).forEach(function (name) {
  var r = RULES[name];
  out[name] = MOMENTS.map(function (t) {
    var rd = ruleDay(r, new Date(t[0], t[1] - 1, t[2], t[3], t[4]));
    var lr = latestRung(r, rd);
    return {date: rd.date, wd: rd.wd, mins: rd.mins,
            bells: bellsOn(r, rd).map(function (x) {
              return {time: x.b.time, m: x.m, items: officeItems(x.b, rd).map(function (i) {
                return [i.key, i.label, i.ask, i.session]; })}; }),
            rung: lr.rung ? lr.rung.m : null, next: lr.next ? lr.next.m : null};
  });
});
out.marks = MARKS.map(markState);
process.stdout.write(JSON.stringify(out));
"""


class RuleTest(unittest.TestCase):
    def test_the_example_on_a_thursday_evening(self):
        day = rule.rule_day(EXAMPLE, datetime.datetime(2030, 1, 3, 21, 30))
        self.assertEqual((day.name, day.wd, day.mins), ("2030-01-03", 4, 1290))
        rung, nxt = rule.latest_rung(EXAMPLE, day)
        self.assertEqual((rung.at, nxt), ("21:00", None))
        self.assertEqual([i["key"] for i in rule.office_items(rung, day)],
                         ["bell-2100-put-out-the-recycling", "bell-2100-wind-the-clock"])
        left = rule.unresolved(EXAMPLE, {"bell-2100-wind-the-clock": "taken 2030-01-03T21:05Z"},
                               rung, day)
        self.assertEqual([(i["label"], i["state"]) for i in left],
                         [("Wind the clock", "taken"), ("Put out the recycling", "open")])

    def test_before_day_start_is_the_day_before_and_a_sunday_rings_nothing(self):
        day = rule.rule_day(EXAMPLE, datetime.datetime(2030, 1, 7, 4, 59))
        self.assertEqual((day.name, day.wd, day.mins), ("2030-01-06", 0, 1739))
        self.assertEqual(rule.bells(EXAMPLE, day), [])

    def test_saturday_moves_the_evening_bell_and_keeps_its_key(self):
        day = rule.day_of(EXAMPLE, datetime.date(2030, 1, 5))
        self.assertEqual([b.at for b in rule.bells(EXAMPLE, day)], ["08:00", "22:30"])
        last = rule.bells(EXAMPLE, day)[-1]
        self.assertEqual(rule.ring_at(day, last.m), datetime.datetime(2030, 1, 5, 22, 30))
        # the seedlings' cover is off in January, on in June
        self.assertEqual(rule.office_items(last, day), [])
        june = rule.day_of(EXAMPLE, datetime.date(2030, 6, 1))
        self.assertEqual(june.wd, 6)
        self.assertEqual([i["key"] for i in rule.office_items(last, june)],
                         ["bell-2100-cover-the-seedlings"])

    def test_a_bell_before_day_start_rings_after_midnight(self):
        day = rule.day_of(EDGES, datetime.date(2030, 1, 4))  # a Friday
        self.assertEqual([(b.at, b.m) for b in rule.bells(EDGES, day)],
                         [("07:15", 435), ("23:55", 1435), ("01:10", 1510)])
        self.assertEqual(rule.ring_at(day, 1510), datetime.datetime(2030, 1, 5, 1, 10))

    def test_session_items_are_not_the_principal_s(self):
        day = rule.day_of(EXAMPLE, datetime.date(2030, 1, 2))
        first = rule.bells(EXAMPLE, day)[0]
        self.assertEqual([i["label"] for i in rule.unresolved(EXAMPLE, None, first, day)],
                         ["Water the plants", "Feed the goldfish"])

    def test_an_aware_moment_is_taken_to_local_time(self):
        at = datetime.datetime(2030, 1, 2, 12, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(rule.rule_day({}, at).mins,
                         (lambda t: t.hour * 60 + t.minute)(at.astimezone()))

    def test_a_rule_that_is_not_one_rings_nothing(self):
        day = rule.day_of({}, datetime.date(2030, 1, 2))
        for r in (None, [], {"bells": "x"}, {"bells": [{"time": "25:00"}]}):
            self.assertEqual(rule.bells(r, day), [])


class PageAgreesTest(unittest.TestCase):
    """The table run against the page's pure functions under node."""

    def test_the_page_and_the_module_read_every_case_alike(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed; run under `nix shell nixpkgs#nodejs`")
        with open(PAGE, encoding="utf-8") as fh:
            page = fh.read()
        pure = page[page.index("// ---- pure: begin"):page.index("// ---- pure: end ----")]
        script = pure + DRIVER % {"rules": json.dumps(RULES), "moments": json.dumps(MOMENTS),
                                  "marks": json.dumps(MARKS)}
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), python_table())


if __name__ == "__main__":
    unittest.main()
