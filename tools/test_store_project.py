"""Tests of tools/store/project.py and web/explore.html (wave 3, package P). Made-up data only; temporary homes only.

Each guard is gone round: another kind, a kindless actor, bin/principal's own actor resolution run as a subprocess
with no gate record; a home whose state.json holds other keys; one store write per call (txn rows counted)."""
from __future__ import annotations

import contextlib
import datetime
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import inhand as hinhand, record  # noqa: E402
from store import core, inhand_rows, project, view  # noqa: E402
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


def line(lid, title, state="open", **more):
    return {"id": lid, "title": title, "kind": "question", "state": state, "opened_at": "2030-01-01T03:00:00Z", **more}


LINE = line("L-mornings", "Line: mornings", rounds=2)
CLOSED = line("L-closed", "Line: evenings", state="closed", answered_by="L-mornings")
STAMP = {"source_seq", "projected_at", "sitting_open", "due_by", "fault", "backup_at"}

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
            ("page_doc", {"owner": o, "name": "unrelated-doc"}, {"body": '{"unrelated": "and not projected"}'}),
            ("line", {"owner": o, "id": "L-mornings"}, {"state": "open", "body": json.dumps(LINE)}),
            ("line", {"owner": o, "id": "L-closed"}, {"state": "closed", "body": json.dumps(CLOSED)}),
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


def page_dir(test, rows):
    """The page's documents as its database tool saves them, one file each, from rows of `page_rows`."""
    d = tmpdir(test)
    for tbl, key, vals in rows:
        p = os.path.join(d, "ordo" if tbl == "page_doc" else "lines", key.get("name") or key.get("id")) + ".json"
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(json.loads(vals["body"]), fh, indent=2)
    return d


class Base(unittest.TestCase):
    STANDS = True                       # a projection of the page is recorded already: no --page-now is asked

    def setUp(self):
        self.h = kit.home(self)
        self.d = tmpdir(self)
        if self.STANDS:
            core.attempt("project", PRINCIPAL, b"{}", lambda t: t.put(
                "projection", {"name": "ordo/rule"}, {"seq": 1, "at": "2030-01-01T00:00:00Z"}), home=self.h)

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
            self.assertEqual(set(pj), STAMP)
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

    def test_the_sitting_open_is_this_project_s_as_the_state_tool_records_it(self):
        """Opened and closed by `tools/state.py` itself, in two projects of one home; the other keys stay as they were."""
        account = tmpdir(self)
        home = os.path.join(account, ".claude", "principal")
        os.makedirs(os.path.dirname(home))
        os.rename(self.h, home)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PRINCIPAL_", "CLAUDE_"))}
        env.update(HOME=account, PRINCIPAL_HOME=home)
        roots = [os.path.join(account, n) for n in ("one", "two")]
        for n, root in enumerate(roots):
            os.makedirs(os.path.join(root, ".principal"))
            with open(os.path.join(root, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
                json.dump({"artifact": "made-up-%d" % n}, fh)

        def state(root, *args):
            done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "state.py"), *args], cwd=root, env=env,
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, (done.stdout, done.stderr))

        def said(root):
            here = os.getcwd()
            try:
                os.chdir(root)
                with mock.patch.dict(os.environ, env, clear=True):
                    project.project_ordo(SITTING, self.d, home=home)
            finally:
                os.chdir(here)
            return jload(os.path.join(self.d, "ordo/current.json"))["_projection"]["sitting_open"]
        jobs = os.path.join(account, ".claude", "jobs", "j1", "tmp")
        put_rows(home, page_rows())
        state(roots[0], "open", "s203001020304", os.path.join(jobs, "one"))
        before = core.read_state(home)
        self.assertEqual(before["unrelated_one"], {"kept": True})
        self.assertEqual((said(roots[0]), said(roots[1]), said(account)), ("s203001020304", None, None))
        self.assertEqual(core.read_state(home), before)
        state(roots[1], "open", "s203001020405", os.path.join(jobs, "two"))
        self.assertEqual((said(roots[0]), said(roots[1])), ("s203001020304", "s203001020405"))
        state(roots[0], "close")
        self.assertEqual((said(roots[0]), said(roots[1])), (None, "s203001020405"))

    def test_reprojection_overwrites(self):
        put_rows(self.h, page_rows())
        a = project.project_ordo(SITTING, self.d, home=self.h)
        b = project.project_ordo(SITTING, self.d, home=self.h)
        self.assertGreater(b["seq"], a["seq"])
        self.assertEqual(listing(self.d), a["files"])


class T1aDerived(Base):
    """The queue from the lines' ranks, the session record from the work in hand, the backup's time."""

    def current(self):
        return jload(os.path.join(self.d, "ordo/current.json"))

    def test_queue_is_the_rank_order(self):
        o = core.DEFAULT_OWNER
        extra = [("line", {"owner": o, "id": lid}, {"state": st, "body": json.dumps(line(lid, t, state=st, **more))})
                 for lid, t, st, more in (("L-a", "Third by rank", "open", {"rank": 3}),
                                          ("L-b", "First by rank", "open", {"rank": 1}),
                                          ("L-c", "Second by rank", "open", {"rank": 2}),
                                          ("L-d", "On the card", "put", {}))]
        put_rows(self.h, page_rows(extra=extra))
        project.project_ordo(SITTING, self.d, home=self.h)
        self.assertEqual([x["title"] for x in self.current()["queue"]],
                         ["First by rank", "Second by rank", "Third by rank", "Line: mornings"])

    def test_unsound_lines_refused_by_count(self):
        bad = ("line", {"owner": core.DEFAULT_OWNER, "id": "L-odd"},
               {"state": "open", "body": json.dumps(line("L-odd", "Odd", kind="nonsense"))})
        put_rows(self.h, page_rows(extra=[bad]))
        with self.assertRaises(Refused) as cm:
            project.project_ordo(SITTING, self.d, home=self.h)
        self.assertIn("lines-unsound: 1", str(cm.exception))
        self.assertNotIn("L-odd", str(cm.exception))
        self.assertEqual(listing(self.d), [])

    def test_session_as_stored_then_from_the_work_in_hand(self):
        stored = {"at": "2030-01-01T00:00:00Z", "in_hand": [], "note": "as imported"}
        put_rows(self.h, page_rows(extra=[("page_doc", {"owner": core.DEFAULT_OWNER, "name": "session"},
                                           {"body": json.dumps(stored)})]))
        r = project.project_ordo(SITTING, self.d, home=self.h)
        self.assertIn("ordo/session.json", r["files"])
        got = jload(os.path.join(self.d, "ordo/session.json"))
        self.assertEqual(set(got.pop("_projection")), STAMP)
        self.assertEqual(got, stored)
        self.assertIn("ordo/session", self.projection())
        new = hinhand.empty()
        new["in_hand"] = [{"id": "h1", "text": "Oil the gate.", "at": "2030-01-02T03:00:00Z"}]
        new["next"] = 2
        inhand_rows.save(SITTING, "made-up-project", hinhand.empty(), new, home=self.h)
        with self.assertRaisesRegex(Refused, "^session-no-project: "):
            project.project_ordo(SITTING, self.d, home=self.h)
        with mock.patch.object(project, "_project_here", lambda home: "made-up-project"):
            r = project.project_ordo(SITTING, self.d, home=self.h)
        got = jload(os.path.join(self.d, "ordo/session.json"))
        self.assertEqual([e["text"] for e in got["in_hand"]], ["Oil the gate."])
        self.assertEqual((got["at"], got["rev"]), (r["projected_at"], 1))
        self.assertNotIn("note", got)
        with mock.patch.object(project, "_project_here", lambda home: "another-made-up"):       # it has none: never the other's
            project.project_ordo(SITTING, self.d, home=self.h)
        got = jload(os.path.join(self.d, "ordo/session.json"))
        self.assertEqual((got["in_hand"], got["schedule"], "note" in got), ([], [], False))

    def test_backup_time_on_the_stamp(self):
        put_rows(self.h, page_rows())
        project.project_ordo(SITTING, self.d, home=self.h)
        self.assertIsNone(self.current()["_projection"]["backup_at"])
        b = os.path.join(self.h, "store", "backup")
        os.makedirs(b, exist_ok=True)
        for name, t in (("principal-2030-01-01.db", 1000000000), ("principal-2030-01-02.db", 1000003600)):
            with open(os.path.join(b, name), "w"):
                pass
            os.utime(os.path.join(b, name), (t, t))
        project.project_ordo(SITTING, self.d, home=self.h)
        self.assertEqual(self.current()["_projection"]["backup_at"], "2001-09-09T02:46:40+00:00")


class T1cPageNow(Base):
    """CONTRACT §6: the page compared with what was imported, until a projection of it is recorded."""
    STANDS = False

    def refused(self, text, dir2=None):
        n = kit.txn_count(self.h)
        with self.assertRaises(Refused) as cm:
            project.project_ordo(SITTING, self.d, home=self.h, page_now=dir2)
        self.assertIn(text, str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(listing(self.d), [])
        self.assertEqual(self.projection(), {})

    def edit(self, rel, body):
        d = page_dir(self, page_rows())
        with open(os.path.join(d, rel), "w", encoding="utf-8") as fh:
            fh.write(body if isinstance(body, str) else json.dumps(body))
        return d

    def test_refused_at_files(self):
        put_rows(self.h, page_rows())
        record.set_made_up(self.h, "files")
        for actor in (SITTING, PRINCIPAL):
            with self.assertRaises(Refused) as cm:
                project.project_ordo(actor, self.d, home=self.h, page_now=page_dir(self, page_rows()))
            self.assertIn("record-files", str(cm.exception))
        self.assertEqual(listing(self.d), [])

    def test_needs_page_now(self):
        put_rows(self.h, page_rows())
        self.refused("page-now-needed")
        self.refused("names no directory", os.path.join(self.d, "none"))

    def test_moved(self):
        put_rows(self.h, page_rows())
        self.refused("page-moved: 1;", self.edit("ordo/rule.json", {"rows": []}))
        self.refused("page-moved: 1;", self.edit("lines/L-closed.json", {**CLOSED, "title": "Reworded"}))
        self.refused("page-moved: 1;", self.edit("ordo/one-more.json", {}))
        self.refused("page-moved: 1;", self.edit("ordo/rule.json", "[1]"))
        self.refused("page-moved: 1;", self.edit("ordo/rule.json", '{"a": 1, "a": 2}'))
        d = page_dir(self, page_rows())
        os.unlink(os.path.join(d, "ordo", "unrelated-doc.json"))
        self.refused("page-moved: 1;", d)
        self.refused("page-moved: 7;", tmpdir(self))

    def test_read_long_ago_refused(self):
        put_rows(self.h, page_rows())
        d = page_dir(self, page_rows())
        old = time.time() - 16 * 60
        os.utime(os.path.join(d, "ordo", "rule.json"), (old, old))
        self.refused("page-now-old: 1 ", d)

    def test_equal_written_then_no_longer_needed(self):
        put_rows(self.h, page_rows())
        r = project.project_ordo(SITTING, self.d, home=self.h, page_now=page_dir(self, page_rows()))
        self.assertEqual(listing(self.d), r["files"])
        self.assertTrue(project.project_ordo(SITTING, self.d, home=self.h)["ok"])

    def test_against_the_import_not_the_rows_since(self):
        """A row written since the import is no reason to refuse, and the page is held to the import's words."""
        put_rows(self.h, page_rows())
        o = core.DEFAULT_OWNER
        since = {"body": json.dumps({"items": ["written since"]})}
        core.attempt("write", PRINCIPAL, b"{}", lambda t: t.put(
            "page_doc", {"owner": o, "name": "agenda"}, {**since, "seq": t.seq}), home=self.h)
        self.refused("page-moved: 1;", self.edit("ordo/agenda.json", since["body"]))
        self.assertTrue(project.project_ordo(SITTING, self.d, home=self.h,
                                             page_now=page_dir(self, page_rows()))["ok"])

    def test_the_first_import_named_in_state_is_the_one(self):
        seq = put_rows(self.h, page_rows())
        core.merge_state({"first_import": {"seq": seq}}, self.h)
        put_rows(self.h, [("page_doc", {"owner": core.DEFAULT_OWNER, "name": "later"}, {"body": "{}"})])
        self.assertTrue(project.project_ordo(SITTING, self.d, home=self.h,
                                             page_now=page_dir(self, page_rows()))["ok"])


class T1bBehind(Base):
    """JUDGE S0-3 R7: a projection says the store's seq it read; a closed line leaves no file or row standing; the
    page redraws its age."""

    def test_withdrawal_moves_the_stamp(self):
        access_read(self)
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
        put_rows(self.h, [("line", {"owner": core.DEFAULT_OWNER, "id": "L-mornings"}, {"state": "closed", "body": json.dumps(
            {**LINE, "state": "closed", "answered_by": "L-closed"})})])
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
        self.assertEqual(set(self.projection()), {"ordo/rule"})             # the one that stood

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


def access_read(test):
    """The access gate replaced, for the tests of the data alone; T3bAccess tests the gate."""
    p = mock.patch.object(project, "require_owner_alone", lambda access, home=None: "2030-01-02")
    p.start()
    test.addCleanup(p.stop)


class T3Explore(Base):
    def setUp(self):
        super().setUp()
        access_read(self)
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
        self.assertEqual(set(data["_projection"]), STAMP)
        self.assertNotIn("explore", self.projection())                    # no hook can give the ack a row would wait for
        self.assertIn("no ack is waited for", r["published"])
        with contextlib.closing(core.open_store(self.h, "ro")) as c:
            now = datetime.datetime.now(datetime.timezone.utc).timestamp() + 10 * view.PAGE_LATE_S
            self.assertEqual(view._page_items(c, now), [])
            kept = [json.loads(n) for n, in c.execute("SELECT new FROM change WHERE tbl='projection' AND new IS NOT NULL")]
        self.assertIn(("explore", None), [(k["name"], k["acked_at"]) for k in kept])          # when it was given out

    def test_explore_refused_in_checkout(self):
        subprocess.run(["git", "init", "-q", self.d], check=True)
        with self.assertRaises(Refused):
            project.project_explore(PRINCIPAL, self.d, home=self.h)
        self.assertFalse(os.path.exists(os.path.join(self.d, "explore.json")))


TERMINAL = Actor(kind="principal", session="terminal", terminal=True)
PAGE_A = "https://example.invalid/a-made-up-page"
PAGE_B = "https://example.invalid/another"


class T3bAccess(Base):
    """Items 50 and 51: the exploring page's data is given out on the user's word for that page, and on nothing else."""

    def setUp(self):
        super().setUp()
        kit.seed_view(self.h)
        self.where = tmpdir(self)

    def file(self, words):
        p = os.path.join(self.where, "access")
        with open(p, "w") as fh:
            fh.write(words)
        return p

    def word(self, act, address, actor=TERMINAL):
        return project.page_word(actor, act, address, home=self.h)

    def refused(self, access, word):
        n = kit.txn_count(self.h)
        for a in (SITTING, PRINCIPAL):
            with self.assertRaises(Refused) as cm:
                project.project_explore(a, self.d, home=self.h, access=access)
            self.assertEqual(cm.exception.code, 4)
            self.assertIn(word, str(cm.exception))
            self.assertNotIn("example.invalid", str(cm.exception))
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertEqual(listing(self.d), [])
        self.assertNotIn("explore", self.projection())

    def test_no_file_refused(self):
        self.word("give", PAGE_A)
        self.refused(None, "access-unread:")

    def test_whatever_else_the_file_says_refused(self):
        self.word("give", PAGE_A)
        for words in ("shared", "", '{"access": "owner alone", "at": "2030-01-02T03:04:05Z"}',
                      PAGE_A + " is private to the user alone", PAGE_A + "\n" + PAGE_B):
            self.refused(self.file(words), "access-unreadable")
        self.refused(os.path.join(self.where, "none"), "access-unreadable")
        self.refused(self.where, "access-unreadable")

    def test_no_word_refused(self):
        self.refused(self.file(PAGE_A), "access-no-word")

    def test_another_page_s_word_refused(self):
        self.word("give", PAGE_B)
        for near in (PAGE_A, PAGE_B + "/", PAGE_B[:-1]):
            self.refused(self.file(near), "access-no-word")

    def test_withdrawn_refused(self):
        self.word("give", PAGE_A)
        self.word("give", PAGE_B)
        self.assertEqual(self.word("withdraw", PAGE_A)["standing"], 1)
        self.refused(self.file(PAGE_A), "access-no-word")
        project.project_explore(SITTING, self.d, home=self.h, access=self.file(PAGE_B))      # the other word stands

    def test_accepted_with_a_word_and_says_what_it_rests_on(self):
        with mock.patch.object(project.datetime, "date", mock.Mock(**{"today.return_value": datetime.date(2030, 1, 2)})):
            self.word("give", PAGE_A)
        r = project.project_explore(SITTING, self.d, home=self.h, access=self.file(PAGE_A + "\n"))
        self.assertEqual(listing(self.d), ["explore.json"])
        self.assertIn("the user's word of 2030-01-02", r["access"])
        self.assertIn("not on a reading", r["access"])
        self.assertNotIn("example.invalid", json.dumps(r) + text(r["path"]))

    def test_the_record_holds_address_and_date_and_the_first_date_stands(self):
        first = self.word("give", PAGE_A)
        with mock.patch.object(project.datetime, "date", mock.Mock(**{"today.return_value": datetime.date(2031, 1, 2)})):
            again = self.word("give", PAGE_A)
        self.assertEqual((first["already"], again["already"], again["date"]), (False, True, first["date"]))
        p = project._word_file(self.h)
        self.assertEqual(json.loads(text(p)), [{"address": PAGE_A, "date": first["date"]}])
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)

    def test_no_session_gives_or_withdraws_it(self):
        self.word("give", PAGE_B)
        before = text(project._word_file(self.h))
        for a in (SITTING, KINDLESS, Actor(kind="principal", session="s1", call="c1"),
                  Actor(kind="sitting", session="s1", terminal=True)):
            for act, page in (("give", PAGE_A), ("withdraw", PAGE_B)):
                with self.assertRaises(Refused) as cm:
                    self.word(act, page, a)
                self.assertEqual(str(cm.exception), "the principal's own shell only")
        self.assertEqual(text(project._word_file(self.h)), before)

    def test_withdraw_with_none_standing_and_a_bad_address_are_said(self):
        for act, page, word in (("withdraw", PAGE_A, "no-word"), ("give", "example.invalid/x", "one page address"),
                                ("give", PAGE_A + " x", "one page address")):
            with self.assertRaises(Refused) as cm:
                self.word(act, page)
            self.assertIn(word, str(cm.exception))
            self.assertNotIn("example.invalid", str(cm.exception))
        self.assertFalse(os.path.exists(project._word_file(self.h)))

    def test_a_record_not_to_be_read_gives_nothing_and_is_not_written_over(self):
        for bad in ("{", "{}", json.dumps([{"address": PAGE_A}]), json.dumps([{"address": PAGE_A, "date": "soon"}])):
            with open(project._word_file(self.h), "w") as fh:
                fh.write(bad)
            self.refused(self.file(PAGE_A), "access-word-unreadable")
            with self.assertRaises(Refused):
                self.word("give", PAGE_A)
            self.assertEqual(text(project._word_file(self.h)), bad)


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

    def test_a_ticks_key_is_longer_than_every_other_string(self):
        def tick(n, **more):
            return {"artifact_id": f"art-k{n}", "kind": "tick", "body": {"day": "d", "key": "k" * n, "v": True, **more}}
        for n in (64, 70, 80):
            self.assertEqual(self.add(tick(n))["kind"], "tick")
        self.refused(tick(81), "tick key is longer than 80")
        self.refused(tick(66, key="k" * 65 + " "), "space")
        self.refused(tick(5, day="d" * 65), "tick day is longer than 64")
        self.refused(tick(6, v="v" * 65), "tick v is longer than 64")
        at = "2030-01-02T03:04Z"
        self.refused({"artifact_id": "art-l", "kind": "ack", "body": {"name": "n" * 65, "at": at}},
                     "ack name is longer than 64")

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
