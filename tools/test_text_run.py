"""One made-up run through several texts (contract C, section 6, its scripted part): on one home, nights that stop at one
step after another and go **Back**, then the night that ends, then the first day of the store, by the lines of `switch.md`,
`record.md`, `opening.md`, the dictate skill's `store.md`, `batch-point.md` and `page.md`, each as the hooks let it by. What
one text leaves is what the next one finds. No model, no connector: the helpers' reads, the notebook and the page are made
up, by test_text_night. Made-up data and temporary homes only.

Run: cd tools && python3 -B -m unittest test_text_run"""
from __future__ import annotations

import contextlib
import datetime
import json
import os
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_store_frozen as frozen_made  # noqa: E402
import test_text_night as night  # noqa: E402  (the module, not its classes: their tests are not this file's)
import test_text_store as S  # noqa: E402
from test_text_dictate_line import flat  # noqa: E402

OPENING, BATCH, PAGE = ("skills/office-hours/store/%s.md" % n for n in ("opening", "batch-point", "page"))
DICTATE = "skills/dictate/store.md"
OTHER = "11111111-2222-3333-4444-555555555555"      # the made-up dictation's session


def clock() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Run(night.Steps):
    back, restore = night.Ways.back, night.Ways.restore

    def by(self, *paths):
        """From here on a line is of these texts: one that another text holds too does not stand in for it."""
        self.said = {(c.kind, flat(c.text)) for p in paths for c in S.commands(p)}

    @contextlib.contextmanager
    def plain(self):
        """An ordinary session beside the sitting, in which the user dictates."""
        with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=OTHER):
            self.session, self.agent = OTHER, None
            try:
                yield
            finally:
                del self.session, self.agent

    def begin(self, n):
        """Another night of the same session, which has its role and its backups: its entry, and the steps from 2 to n."""
        self.note = {1: night.T}
        self.go('principal inhand add STATE "WORDS"', STATE=self.state, **{'"WORDS"': [
            "the switch night is under way and goes by store/switch.md until its step 15 is done"]})
        for i in range(2, n + 1):
            self.s7("imp%d" % self.tick) if i == 7 else getattr(self, "s%d" % i)()

    def untouched(self):
        """What every way back must leave: the old record as it was, and the page."""
        self.assertEqual({n: v[2] for n, v in self.book.tabs.items()}, {n: v[0] for n, v in self.book.tabs.items()})
        self.assertEqual({k: {n: b for n, (_, b) in d.items()} for k, d in self.page.docs.items()}, self.was)
        self.assertEqual(self.go("principal health")["branch"], "files")
        with open(os.path.join(self.state, "board.json"), encoding="utf-8") as fh:
            self.assertIn("jobs", json.load(fh))                        # the state files stand where they stood

    def test_the_run(self):
        self.was = {k: {n: b for n, (_, b) in d.items()} for k, d in self.page.docs.items()}
        code = set()
        # -- the nights that stop, each in its turn going Back from another step
        self.to(4)
        for stop in (4, 5, 8, 12, 13):
            with self.subTest(back_from=stop):
                if stop != 4:
                    self.begin(stop)
                code.add(self.note["code"])
                self.back(stop == 13)
                self.untouched()
        # -- the night that ends
        self.begin(13)
        code.add(self.note["code"])
        self.assertEqual(len(code), 6)                                  # each freeze has its own
        self.s14_seen(self.s14())
        self.s15()
        self.go("principal inhand done STATE ID", STATE=self.state, ID=self.entry())
        self.the_opening()
        self.a_dictation()
        self.a_late_write()
        self.the_batch_point()

    def the_opening(self):
        """A new context of the sitting: which record, the role, and what stands."""
        self.by(S.SWITCH, S.RECORD, OPENING)
        go = self.go
        self.ev("start", source="clear")
        self.assertEqual(go("principal health")["branch"], "store")
        self.assertIn("parts", json.dumps(go("principal role sitting")))
        go("principal inhand list STATE", STATE=self.state)
        self.assertEqual(len(go("principal owed")["owed"]), 4)          # step 15's rows, and nothing else yet
        self.assertIn("l-a", json.dumps(go("principal lines")))         # the page's line, carried by the import
        go("principal board status")
        for what in ("intent", "case", "seal", "proposal"):
            self.assertEqual(go("principal rows " + what)["rows"], [])
        self.assertIs(go("principal check")["ok"], True)
        for what in ("predictions", "shares", "residue --by-share", "divergence", "digest"):
            go("principal reading " + what)
        # the old ways are shut
        self.assertTrue(self.update(self.edit()))
        self.assertIn("record-written", go("principal switch flip-back", 4))

    def shown(self):
        return self.go("principal show NODE --whole", NODE="child-q")

    def a_dictation(self):
        """The user's own session: its role, a headline by the text's line, a write; the sitting reads it, and it is undone."""
        self.by(DICTATE)
        line = next(ln for _, ln in self.said if ln.startswith("principal ops inplace thesis headline "))
        was = self.shown()["theses"][0]["title"]
        with self.plain():
            self.ev("start", source="startup")
            self.assertIn("REFUSED", self.go("principal write --from FILE", 4, FILE=self.file("early.json", {"ops": []})))
            self.go("principal role dictate")
            read = self.file("read.json", self.shown())
            ops = self.go(line, FILE=self.file("words.txt", "The gate is shut at dusk."), N="0", READ=read)
            got = self.go("principal write --from FILE", FILE=self.file("ops.json", ops))
            self.assertIs(got["ok"], True)
            stale = self.go("principal write --from FILE", 3, FILE=self.file("ops2.json", ops))
            self.assertIn("STALE", stale)
        self.assertEqual(self.shown()["theses"][0]["title"], "The gate is shut at dusk.")
        with self.plain():
            self.go("principal undo SEQ", SEQ=str(got["seq"]))
        self.assertEqual(self.shown()["theses"][0]["title"], was)

    def a_late_write(self):
        """Somebody writes the old notebook after all: the opening's look finds it, and a line stands for it."""
        self.by(OPENING)
        self.book.tabs["n2"][1] += 1
        time.sleep(1.1)
        frozen_made.Reads.put(self, "look1", frozen_made.Script(datetime.datetime.now(datetime.timezone.utc), night.DOC)
                              .every(self.book.now()))
        got = self.go("principal switch revs compare --helper ID --helper ID", ID="look1")
        self.assertEqual([c["node"] for c in got["changed"]], ["n2"])
        ops = self.go("principal ops lines late --compare FILE --at T", FILE=got["file"], T=clock())
        self.go("principal write --from FILE", FILE=self.file("late.json", ops))
        self.assertIn(got["changed"][0]["line"], [r["id"] for r in self.go("principal lines")["lines"]])

    def the_batch_point(self):
        """The end of a round: the check, the page sent anew, the backup; and the backup holds the day."""
        self.by(BATCH, PAGE)
        self.assertIs(self.go("principal check --json")["ok"], True)
        now, out = self.new("now"), self.new("projection")
        versions = self.lists(now)
        self.go("principal project ordo DIR", DIR=out)
        writes = [{"op": "set", "collection": coll, "doc_id": name[:-5], "file_path": os.path.join(out, coll, name),
                   **({"if_version": versions[key]} if key in versions else {})}
                  for coll in ("lines", "ordo") for name in sorted(os.listdir(os.path.join(out, coll)))
                  for key in ["%s/%s" % (coll, name[:-5])]]
        self.assertIn("projected and not acked", str(self.behind()))
        self.page.batch(writes)
        self.data({"action": "batch", "url": night.PAGE, "writes": writes}, {"db_write": {"op": "batch", "committed": True}})
        self.assertEqual(self.behind(), [])
        copy = self.go("principal backup")["path"]
        self.by(S.SWITCH)                                               # step 10's lines, which are the terminal's
        there = os.path.join(self.tmp, "last")
        os.makedirs(there, mode=0o700)
        env, one, two = dict(self.env, PRINCIPAL_HOME=there), os.path.join(self.tmp, "one"), os.path.join(self.tmp, "two")
        self.owner("principal export --out OUTFILE", OUTFILE=one)
        self.owner("principal restore FILE", env=env, FILE=copy)
        self.owner("principal export --out BACKFILE", env=env, BACKFILE=two)
        self.assertEqual(self.owner("principal compare OUTFILE BACKFILE", env=env, OUTFILE=one, BACKFILE=two)["differing"], 0)


if __name__ == "__main__":
    unittest.main()
