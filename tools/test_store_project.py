"""Tests of tools/store/project.py and web/explore.html (wave 3, package P). Made-up data only; temporary homes only.

Each guard is gone round: another kind, a kindless actor, bin/principal's own actor resolution run as a subprocess
with no gate record; a home whose state.json holds other keys; one store write per call (txn rows counted)."""
from __future__ import annotations

import datetime
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from store import core, project  # noqa: E402
from store.roles import Actor, Refused  # noqa: E402

PAGE = os.path.join(os.path.dirname(HERE), "web", "explore.html")
SITTING = Actor(kind="sitting", session="s1", call=None, agent_id=None)
PRINCIPAL = kit.actor("principal")
KINDLESS = Actor(kind=None, session="unknown", call=None, agent_id=None)

CURRENT = {"context": {"heading": "Your answer, as read", "paragraphs": ["The kettle is filled before the door."]},
           "next": {"kind": "question", "prompt": "Is the kettle still first?"},
           "queue": [{"kind": "work", "prompt": "Fill the kettle."}],
           "due_by": "2030-01-02T04:00:00Z", "updated": "2030-01-02T03:04:05Z"}
RULE = {"rows": [{"key": "kettle", "label": "The kettle"}]}
AGENDA = {"items": [{"title": "Sweep the step"}]}
TICKS = {"kettle": True}
LINE = {"title": "Line: mornings", "rounds": 2}

SECRET = {"seal": "a made-up sealed answer",                        # seed_view's seal body
          "turn_text": "MADE-UP TURN WORDS ZEBRA",
          "situation": "MADE-UP CASE SITUATION OKAPI",
          "owed": "a made-up job: weed the beds",                     # seed_view's owed text
          "report": "Is the gate left open at night?",                # seed_view's held report's question
          "ai_thesis": "made-up AI words of a-one"}
ON_USER = "an AI-side reading of watering"   # a thesis on a user's node: shown with its voice (JUDGE S0-3 R5)


def put_rows(h, rows):
    """rows: [(tbl, key, vals)], written by the importer in one attempt."""
    def apply(t):
        for tbl, key, vals in rows:
            t.put(tbl, key, {**vals, "seq": t.seq} if tbl in ("page_doc", "line") else vals)
    return core.attempt("import", kit.IMPORTER, json.dumps(repr(rows)).encode(), apply, home=h)["seq"]


def page_rows(current=CURRENT, extra=()):
    o = core.DEFAULT_OWNER
    return [("page_doc", {"owner": o, "name": "current"}, {"body": current if isinstance(current, str)
                                                          else json.dumps(current)}),
            ("page_doc", {"owner": o, "name": "rule"}, {"body": json.dumps(RULE)}),
            ("page_doc", {"owner": o, "name": "agenda"}, {"body": json.dumps(AGENDA)}),
            ("page_doc", {"owner": o, "name": "ticks-2030-01-02"}, {"body": json.dumps(TICKS)}),
            ("page_doc", {"owner": o, "name": "unrelated-doc"}, {"body": "not json, and not projected"}),
            ("line", {"owner": o, "id": "L-mornings"}, {"state": "open", "body": json.dumps(LINE)}),
            ("line", {"owner": o, "id": "L-closed"}, {"state": "closed", "body": json.dumps(LINE)}),
            *extra]


def tmpdir(test) -> str:
    d = tempfile.mkdtemp(prefix="principal-proj-")
    test.addCleanup(__import__("shutil").rmtree, d, True)
    return d


def jload(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def text(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def listing(d):
    return sorted(os.path.relpath(os.path.join(r, f), d) for r, _, fs in os.walk(d) for f in fs)


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        self.d = tmpdir(self)

    def projection(self):
        c = core.open_store(self.h, "ro")
        try:
            return {r[0]: r[1:] for r in c.execute("SELECT name, seq, at, acked_at FROM projection")}
        finally:
            c.close()


class T1Ordo(Base):
    def test_files_stamp_mode_one_txn(self):
        seq = put_rows(self.h, page_rows())
        n = kit.txn_count(self.h)
        r = project.project_ordo(SITTING, self.d, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        want = ["lines/L-mornings.json", "ordo/agenda.json", "ordo/current.json", "ordo/rule.json",
                "ordo/ticks-2030-01-02.json"]
        self.assertEqual(r["files"], want)
        self.assertEqual(listing(self.d), want)                     # no temp file, no closed line, no other doc
        for f in want:
            p = os.path.join(self.d, f)
            self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600, f)
            data = jload(p)
            pj = data["_projection"]
            self.assertEqual(set(pj), {"source_seq", "projected_at", "sitting_open", "due_by", "fault"})
            self.assertEqual(pj["source_seq"], seq)
            dt = datetime.datetime.fromisoformat(pj["projected_at"])
            self.assertIsNotNone(dt.tzinfo)
            self.assertEqual(pj["due_by"], "2030-01-02T04:00:00Z")
            self.assertIsNone(pj["sitting_open"])
            self.assertIsNone(pj["fault"])
        cur = jload(os.path.join(self.d, "ordo/current.json"))
        self.assertEqual(cur["context"], CURRENT["context"])
        pr = self.projection()
        self.assertEqual(set(pr), {"ordo/current", "ordo/rule", "ordo/agenda", "ordo/ticks-2030-01-02",
                                   "lines/L-mornings"})
        self.assertTrue(all(v[0] == seq and v[1] == r["projected_at"] for v in pr.values()))

    def test_source_seq_is_the_store_seq_read(self):
        put_rows(self.h, page_rows())
        later = put_rows(self.h, [("page_doc", {"owner": core.DEFAULT_OWNER, "name": "agenda"},
                                   {"body": json.dumps({"items": []})})])
        project.project_ordo(PRINCIPAL, self.d, home=self.h)
        pj = jload(os.path.join(self.d, "ordo/rule.json"))["_projection"]
        self.assertEqual(pj["source_seq"], later)

    def test_due_by_absent_is_null(self):
        cur = {k: v for k, v in CURRENT.items() if k != "due_by"}
        put_rows(self.h, page_rows(current=cur))
        project.project_ordo(SITTING, self.d, home=self.h)
        self.assertIsNone(jload(os.path.join(self.d, "ordo/current.json"))["_projection"]["due_by"])

    def test_fault_counts_open_failed_lines(self):
        put_rows(self.h, page_rows())
        os.environ["PRINCIPAL_MIN_FREE"] = str(10 ** 18)
        try:
            with self.assertRaises(core.StoreFail):
                put_rows(self.h, [("page_doc", {"owner": core.DEFAULT_OWNER, "name": "x"}, {"body": "{}"})])
        finally:
            del os.environ["PRINCIPAL_MIN_FREE"]
        project.project_ordo(SITTING, self.d, home=self.h)
        self.assertEqual(jload(os.path.join(self.d, "ordo/rule.json"))["_projection"]["fault"], 1)

    def test_state_with_other_keys_sitting_read_keys_untouched(self):
        core.merge_state({"sitting": {"id": "s203001020304", "scratch": "/nowhere"}}, self.h)
        before = core.read_state(self.h)
        self.assertEqual(before["unrelated_one"], {"kept": True})
        put_rows(self.h, page_rows())
        project.project_ordo(SITTING, self.d, home=self.h)
        pj = jload(os.path.join(self.d, "ordo/current.json"))["_projection"]
        self.assertEqual(pj["sitting_open"], "s203001020304")
        self.assertEqual(core.read_state(self.h), before)

    def test_reprojection_overwrites(self):
        put_rows(self.h, page_rows())
        a = project.project_ordo(SITTING, self.d, home=self.h)
        b = project.project_ordo(SITTING, self.d, home=self.h)
        self.assertGreater(b["seq"], a["seq"])
        self.assertEqual(listing(self.d), a["files"])


class T1bBehind(Base):
    """JUDGE S0-3 R7: a projection says the store's seq it read; a closed line leaves no file or row standing; the
    page redraws its age."""

    def test_withdrawal_moves_the_stamp(self):
        put_rows(self.h, page_rows())
        project.project_explore(SITTING, self.d, home=self.h)
        first = jload(os.path.join(self.d, "explore.json"))["_projection"]["source_seq"]
        later = put_rows(self.h, [("node", {"owner": core.DEFAULT_OWNER, "id": "u-gone"},
                                   {"side": "user", "state": "withdrawn"})])
        project.project_explore(SITTING, self.d, home=self.h)
        again = jload(os.path.join(self.d, "explore.json"))["_projection"]["source_seq"]
        self.assertGreater(again, first)
        self.assertEqual(again, later)
        project.project_ordo(SITTING, self.d, home=self.h)
        self.assertGreaterEqual(jload(os.path.join(self.d, "ordo/rule.json"))["_projection"]["source_seq"], later)

    def test_closed_line_leaves_nothing(self):
        put_rows(self.h, page_rows())
        project.project_ordo(SITTING, self.d, home=self.h)
        self.assertIn("lines/L-mornings.json", listing(self.d))
        put_rows(self.h, [("line", {"owner": core.DEFAULT_OWNER, "id": "L-mornings"}, {"state": "closed"})])
        project.project_ordo(SITTING, self.d, home=self.h)
        self.assertNotIn("lines/L-mornings.json", listing(self.d))
        self.assertNotIn("lines/L-mornings", self.projection())
        self.assertIn("ordo/rule", self.projection())

    def test_page_redraws_age(self):
        self.assertRegex(text(PAGE), r"setInterval\(age, 60000\)")


class T2Refusals(Base):
    def assertRefusedNothing(self, fn, *args, text=None):
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            fn(*args, home=self.h)
        self.assertEqual(cm.exception.code, 4)
        if text:
            self.assertIn(text, str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        return cm.exception

    def test_dir_in_git_tree(self):
        put_rows(self.h, page_rows())
        subprocess.run(["git", "init", "-q", self.d], check=True)
        sub = os.path.join(self.d, "deep", "er")
        os.makedirs(sub)
        before = listing(self.d)
        for fn in (project.project_ordo, project.project_explore):
            self.assertRefusedNothing(fn, SITTING, sub, text="git work tree")
        self.assertEqual(listing(self.d), before)

    def test_dir_missing_or_web(self):
        put_rows(self.h, page_rows())
        self.assertRefusedNothing(project.project_ordo, SITTING, os.path.join(self.d, "nope"),
                                  text="not an existing directory")
        web = os.path.join(self.d, "web", "data")
        os.makedirs(web)
        self.assertRefusedNothing(project.project_ordo, SITTING, web, text="web/")
        self.assertRefusedNothing(project.project_explore, SITTING, web, text="web/")
        self.assertEqual(listing(self.d), [])

    def test_non_json_body_names_row_no_partial_file(self):
        put_rows(self.h, page_rows(current="{not json"))
        self.assertRefusedNothing(project.project_ordo, SITTING, self.d, text="page_doc current")
        self.assertEqual(listing(self.d), [])
        put_rows(self.h, [("page_doc", {"owner": core.DEFAULT_OWNER, "name": "current"}, {"body": "[1, 2]"})])
        self.assertRefusedNothing(project.project_ordo, SITTING, self.d, text="not a JSON object")

    def test_store_write_failing_leaves_no_file(self):
        put_rows(self.h, page_rows())
        os.environ["PRINCIPAL_MIN_FREE"] = str(10 ** 18)
        try:
            with self.assertRaises(core.StoreFail):
                project.project_ordo(SITTING, self.d, home=self.h)
        finally:
            del os.environ["PRINCIPAL_MIN_FREE"]
        self.assertEqual([f for f in listing(self.d) if f.endswith(".json") or ".tmp-" in f], [])

    def test_body_with_own_projection_key_refused(self):
        put_rows(self.h, page_rows(current={**CURRENT, "_projection": {"fault": None}}))
        self.assertRefusedNothing(project.project_ordo, SITTING, self.d, text="_projection")

    def test_other_kinds_and_kindless(self):
        put_rows(self.h, page_rows())
        for a in (kit.actor("answerer"), kit.actor("recorder"), kit.IMPORTER, KINDLESS):
            for fn in (project.project_ordo, project.project_explore):
                e = self.assertRefusedNothing(fn, a, self.d, text="may not run project")
                self.assertIn(repr(a.kind) if a.kind else "no kind", str(e))
        self.assertEqual(listing(self.d), [])
        self.assertEqual(self.projection(), {})

    def test_subprocess_no_gate_record(self):
        """bin/principal's actor resolution (no PRINCIPAL_CALL, no tty) run as a subprocess: kindless, exit 4."""
        put_rows(self.h, page_rows())
        n = kit.txn_count(self.h)
        env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
        env["PRINCIPAL_HOME"] = self.h
        code = ("import sys; sys.path.insert(0, %r)\n"
                "from store import roles, project\n"
                "a = roles.resolve_actor()\n"
                "try:\n"
                "    project.project_ordo(a, %r)\n"
                "except roles.Refused as e:\n"
                "    sys.stderr.write(str(e)); sys.exit(e.code)\n") % (HERE, self.d)
        r = subprocess.run([sys.executable, "-c", code], stdin=subprocess.DEVNULL, capture_output=True, env=env,
                           timeout=60)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn(b"no kind may not run project", r.stderr)
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(listing(self.d), [])


class T3Explore(Base):
    def setUp(self):
        super().setUp()
        self.v = kit.seed_view(self.h)

        def apply(t):
            sha = "ab" * 32
            t.put("turn_text", {"sha": sha}, {"body": SECRET["turn_text"]})
            t.put("case", {"owner": core.DEFAULT_OWNER, "id": "c-x"},
                  {"situation": SECRET["situation"], "verdict": "MADE-UP VERDICT"})
        core.attempt("import", kit.IMPORTER, b'{"seed": "explore secrets"}', apply, home=self.h)

    def test_only_user_and_tradition(self):
        n = kit.txn_count(self.h)
        r = project.project_explore(SITTING, self.d, home=self.h)
        self.assertEqual(kit.txn_count(self.h), n + 1)
        p = os.path.join(self.d, "explore.json")
        self.assertEqual(r["path"], p)
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        raw = text(p)
        data = json.loads(raw)
        ids = {x["id"] for x in data["nodes"]}
        want = {k for k in self.v if isinstance(k, str) and k.startswith(("u-", "t-"))}
        self.assertEqual(ids, want)
        self.assertEqual(r["nodes"], len(want))
        self.assertEqual({x["side"] for x in data["nodes"]}, {"user", "tradition"})
        for word in ("a-root", "a-one", "a-two", "machine"):
            self.assertNotIn(word, raw)
        for name, s in SECRET.items():
            self.assertNotIn(s, raw, name)
        byid = {x["id"]: x for x in data["nodes"]}
        self.assertEqual(byid["u-beds"]["raisers"], ["u-garden"])
        self.assertEqual(byid["u-garden"]["tradition"], ["t-almanac"])
        self.assertEqual(byid["t-almanac"]["tradition"], ["t-craft", "u-garden"])
        self.assertEqual(byid["u-water"]["theses"][0]["voice"], "assent")
        self.assertEqual(len(byid["u-water"]["theses"]), 2)                # R5: every thesis on it, voice shown
        self.assertEqual(byid["u-water"]["theses"][1], {"title": "an AI reading", "text": ON_USER, "voice": "draft"})
        self.assertEqual(set(data["_projection"]), {"source_seq", "projected_at", "sitting_open", "due_by", "fault"})
        self.assertIn("explore", self.projection())

    def test_explore_refused_in_checkout(self):
        subprocess.run(["git", "init", "-q", self.d], check=True)
        with self.assertRaises(Refused):
            project.project_explore(PRINCIPAL, self.d, home=self.h)
        self.assertFalse(os.path.exists(os.path.join(self.d, "explore.json")))


class T4Page(unittest.TestCase):
    def test_static_no_host(self):
        html = text(PAGE)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertNotRegex(html, r"<script[^>]+src=")
        self.assertNotRegex(html, r"\bsrc=|\bhref=\"[^#]")
        self.assertRegex(html, r"fetch\(\"explore\.json\"")
        self.assertNotRegex(html, r"innerHTML|XMLHttpRequest|WebSocket|sendBeacon|method:\s*\"(POST|PUT)")

    def test_check_catches_a_host(self):
        """The test above fails on a page that names a host (the guard gone round)."""
        bad = '<script src="https://cdn.example.invalid/x.js"></script>'
        self.assertTrue("https://" in bad and re.search(r"<script[^>]+src=", bad))


class T5Inbox(Base):
    def add(self, rec, actor=SITTING):
        p = os.path.join(self.d, "in.json")
        with open(p, "w") as fh:
            json.dump(rec, fh) if not isinstance(rec, str) else fh.write(rec)
        return project.inbox_add(actor, p, home=self.h)

    def refused(self, rec, text, actor=SITTING):
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            self.add(rec, actor)
        self.assertEqual(cm.exception.code, 4)
        self.assertIn(text, str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)

    def test_acts_accepted_one_write_each(self):
        recs = [{"artifact_id": "art-t1", "kind": "tick", "body": {"day": "2030-01-02", "key": "kettle", "v": True}},
                {"artifact_id": "art-a1", "kind": "ack", "body": {"name": "ordo/current", "at": "2030-01-02T03:04Z"}},
                {"artifact_id": "art-v1", "kind": "verdict", "body": {"question_sha": "c" * 64, "word": "refused"}}]
        for rec in recs:
            n = kit.txn_count(self.h)
            r = self.add(rec, PRINCIPAL if rec["kind"] == "ack" else SITTING)
            self.assertEqual(kit.txn_count(self.h), n + 1)
            self.assertEqual((r["artifact_id"], r["kind"]), (rec["artifact_id"], rec["kind"]))
        c = core.open_store(self.h, "ro")
        rows = {a: (k, json.loads(b), s) for a, k, b, s in c.execute("SELECT artifact_id, kind, body, seq FROM inbox")}
        c.close()
        self.assertEqual(rows["art-v1"][1], {"question_sha": "c" * 64, "word": "refused"})
        self.assertGreater(rows["art-v1"][2], 0)

    def test_words_and_shapes_refused(self):
        v = {"question_sha": "c" * 64, "word": "approved"}
        self.refused({"artifact_id": "w1", "kind": "word", "body": {"text": "hello"}}, "dictation only")
        self.refused({"artifact_id": "w2", "kind": "verdict", "body": {**v, "word": "yes I approve this"}}, "space")
        self.refused({"artifact_id": "w3", "kind": "verdict", "body": {**v, "word": "maybe"}}, "approved or refused")
        self.refused({"artifact_id": "w4", "kind": "verdict", "body": {**v, "note": "x"}}, "exactly")
        self.refused({"artifact_id": "w5", "kind": "verdict", "body": v, "extra": 1}, "exactly artifact_id")
        self.refused({"artifact_id": "w6", "kind": "tick", "body": {"day": "d", "key": "k", "v": "x" * 65}},
                     "longer than 64")
        self.refused({"artifact_id": "w7", "kind": "tick", "body": {"day": "d", "key": "a b", "v": 1}}, "space")
        self.refused({"artifact_id": "w8", "kind": "tick", "body": {"day": "d", "key": "k", "v": {"t": "x"}}},
                     "short string")
        self.refused({"artifact_id": "w9", "kind": "verdict", "body": {**v, "question_sha": "C" * 64}}, "hex")
        self.refused({"artifact_id": "has space", "kind": "verdict", "body": v}, "artifact_id")
        self.refused("{not json", "unreadable")

    def test_duplicate_artifact_refused_naming_it(self):
        rec = {"artifact_id": "art-dup", "kind": "verdict", "body": {"question_sha": "d" * 64, "word": "approved"}}
        self.add(rec)
        self.refused(rec, "art-dup")

    def test_other_kinds_refused(self):
        rec = {"artifact_id": "art-k", "kind": "verdict", "body": {"question_sha": "e" * 64, "word": "approved"}}
        for a in (kit.actor("answerer"), kit.actor("recorder"), kit.IMPORTER, KINDLESS):
            self.refused(rec, "may not run inbox", actor=a)


class T6Ack(Base):
    def test_ack_sets_acked_at(self):
        put_rows(self.h, page_rows())
        project.project_ordo(SITTING, self.d, home=self.h)
        n = kit.txn_count(self.h)
        self.assertEqual(project.ack("ordo/current", "2030-01-02T05:00:00Z", home=self.h), {"ok": True})
        self.assertEqual(kit.txn_count(self.h), n + 1)
        pr = self.projection()
        self.assertEqual(pr["ordo/current"][2], "2030-01-02T05:00:00Z")
        self.assertIsNone(pr["ordo/rule"][2])

    def test_unknown_name_refused(self):
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            project.ack("ordo/nothing", "2030-01-02T05:00:00Z", home=self.h)
        self.assertIn("no projection 'ordo/nothing'", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)

    def test_state_keys_untouched_by_ack(self):
        put_rows(self.h, page_rows())
        project.project_ordo(SITTING, self.d, home=self.h)
        before = core.read_state(self.h)
        project.ack("ordo/rule", "2030-01-02T05:00:00Z", home=self.h)
        self.assertEqual(core.read_state(self.h), before)
        self.assertEqual(before["unrelated_two"], "left alone")


if __name__ == "__main__":
    unittest.main()
