"""Tests of the start view and the epochs (B3b); the docs-write gate is in test_docs_gate.

Temporary PRINCIPAL_HOME; made-up nodes. Run: cd tools && python3 -m unittest test_store_hook_view"""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)

from hypo import record  # noqa: E402  (loaded before any test names a home)
from store import core, hook_view, journal, paths, view  # noqa: E402
from store.roles import Actor  # noqa: E402
import test_store_delivery as delivery  # noqa: E402  (its made-up store and transcript)

ME = Actor(kind="principal", session="terminal", call=None, agent_id=None, terminal=True)
S = "sess-v"
STAMP = re.compile(r"^\[view (A|B|C|ai)-\d{3} seq \d+ sha [0-9a-f]{8}( piece \d+/\d+)?\]( items \d+)?$")


def load_gate():
    spec = importlib.util.spec_from_file_location("docs_write_gate", os.path.join(ROOT, "hooks", "docs-write-gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="principal-view-")
        self.h = os.path.join(self.tmp, "home")
        self.env = dict(os.environ, PRINCIPAL_HOME=self.h)
        core.init(home=self.h)
        record.set_made_up(self.h, "store")
        self.w({"op": "node", "id": "alpha", "root": True, "side": "user", "fields": {"question": "alpha asks"}})
        s = self.w({"op": "node", "id": "gamma", "root": True, "side": "ai",
                    "fields": {"question": "zeta hidden", "project": "machine"}})
        self.w({"op": "thesis", "node": "gamma", "if_seq": s, "ord": 0, 
                    "fields": {"title": "zeta answer", "text": "", "voice": "draft", "state": "held", "assent": "none"}})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def w(self, *ops):
        return core.write(list(ops), ME, home=self.h)["seq"]

    def start(self, source, session=S):
        return hook_view.on_start({"session_id": session, "source": source}, self.env)

    def role(self, kind="sitting", session=S):
        return view.role_act(Actor(kind=None, session=session), kind, home=self.h)

    def on_role(self, session=S, agent_id=None):
        return hook_view.on_role({"session_id": session}, {"session": session, "agent_id": agent_id}, self.env)

    def epochs(self, session=S):
        c = core.open_store(self.h, "ro")
        try:
            return [tuple(r) for r in c.execute("SELECT n, closed IS NOT NULL, reason FROM epoch WHERE session=? "
                                                "ORDER BY n", (session,))]
        finally:
            c.close()


class T1Epochs(Base):
    def test_startup_clear_compact_resume(self):
        self.assertIsNone(self.start("startup"))
        self.assertEqual(self.epochs(), [(1, 0, "startup")])
        self.role()
        first = self.on_role()
        self.assertIn("alpha", first)
        again = self.start("compact")                               # the same parts, built at the compaction's seq
        self.assertEqual(re.sub(r"seq \d+( at \S+)?|sha \w+", "", again), re.sub(r"seq \d+( at \S+)?|sha \w+", "", first))
        self.assertGreater(*[int(re.search(r"A-001 seq (\d+)", t).group(1)) for t in (again, first)])
        self.assertEqual(self.epochs(), [(1, 0, "startup")])          # no epoch opened
        self.assertIsNone(self.start("resume"))
        self.assertIsNone(self.start("clear"))
        self.assertEqual(self.epochs(), [(1, 1, "startup"), (2, 0, "clear")])
        self.assertIsNone(self.start("compact"))                    # the new epoch holds no role
        self.assertIn("no role recorded", self.on_role())

    def test_startup_twice_opens_one_epoch(self):
        self.start("startup")
        self.start("startup")
        self.assertEqual(self.epochs(), [(1, 0, "startup")])

    def test_a_clear_that_left_no_line(self):
        """The journal the wrong size: the epoch before the clear stands and nothing will close it; the words say so."""
        self.start("startup")
        self.role()
        with open(paths.journal_bin(self.h), "ab") as fh:
            fh.write(b"x")
        w = self.start("clear")
        self.assertIn("this clear could not be noted and no note of it is left to try again (journal unreadable", w)
        self.assertIn("The role and the view of before the clear still stand in the store and this context holds neither", w)
        self.assertIn("end this session and start a new one", w)
        self.assertIn("In a session that is no sitting nothing is owed: go on.", w)
        self.assertNotIn("by itself", w)
        self.assertEqual(self.epochs(), [(1, 0, "startup")])


class T2OnRole(Base):
    def test_user_parts_no_ai(self):
        self.start("startup")
        self.role()
        text = self.on_role()
        self.assertIn("alpha asks", text)
        self.assertNotIn("gamma", text)
        self.assertNotIn("zeta", text)
        c = core.open_store(self.h, "ro")
        rows = view.stored_view(c, S, 1)
        c.close()
        for t in hook_view.part_texts(rows):
            self.assertLess(len(t), 10000)
            self.assertRegex(t.splitlines()[-1], STAMP)
        for line in text.splitlines():                              # delivered stamps carry the item count
            if line.startswith("[view ") and " sha " in line:
                self.assertRegex(line, STAMP)
                self.assertIn(" items ", line)

    def test_long_part_split_with_stamp(self):
        row = {"part": "user-001", "seq": 7, "sha256": "ab" * 32, "text": "x" * 25000}
        ts = hook_view.part_texts([row])
        self.assertEqual(len(ts), 3)
        for k, t in enumerate(ts, 1):
            self.assertLess(len(t), 10000)
            self.assertEqual(t.splitlines()[-1], "[view user-001 seq 7 sha abababab piece %d/3]" % k)
        self.assertEqual("".join(t.rsplit("\n", 1)[0] for t in ts), "x" * 25000)

    def test_helper_gets_nothing(self):
        self.start("startup")
        self.role()
        self.assertIsNone(self.on_role(agent_id="ag1"))

    def test_role_without_view_by_design(self):
        self.start("startup")
        self.role("consult")
        self.assertIsNone(self.on_role())


class T3Faults(Base):
    def test_view_not_loaded(self):
        self.start("startup")
        self.role()
        c = core.open_store(self.h, "rw")
        c.execute("DELETE FROM view")                                # a stored view lost
        c.close()
        self.assertTrue(self.on_role().startswith("VIEW NOT LOADED"))
        self.assertIn("alpha asks", self.start("compact"))          # built anew there

    def test_store_unreachable(self):
        self.start("startup")
        self.role()
        os.remove(paths.db(self.h))
        self.assertTrue(self.on_role().startswith("RECORD-FAULT store-gone"))
        self.assertTrue(self.start("compact").startswith("RECORD-FAULT store-gone"))

    def test_store_unreachable_under_a_good_flag(self):
        """The flag read, the store then not to be opened: STORE UNREACHABLE."""
        self.start("startup")
        self.role()
        real = hook_view._open

        def broken(home):
            raise hook_view.StoreFail("made-up")
        hook_view._open = broken
        self.addCleanup(setattr, hook_view, "_open", real)
        self.assertEqual(self.on_role(), "STORE UNREACHABLE: made-up")
        self.assertEqual(self.start("compact"), "STORE UNREACHABLE: made-up")

    CLEAR = ("This clear could not be noted. The role and the view of before the clear still stand in the store and this "
             "context holds neither: a sitting stops here; end this session and start a new one. In a session that is no "
             "sitting nothing is owed: go on.")

    def test_a_clear_with_a_store_that_cannot_be_opened(self):
        """N4: the epoch before it stands and no line of the clear is left; the fault's line says so, of a clear alone."""
        self.start("startup")
        self.role()
        away = paths.db(self.h) + ".away"
        os.rename(paths.db(self.h), away)
        w = self.start("clear")
        self.assertTrue(w.startswith("RECORD-FAULT store-gone"), w)
        self.assertTrue(w.endswith(". " + self.CLEAR), w)
        self.assertNotIn("This clear", self.start("resume"))
        with mock.patch.object(hook_view, "store_here", return_value=False):       # nor is any store told of here
            self.assertIn(self.CLEAR, self.start("clear"))
            self.assertNotIn("This clear", self.start("startup"))
        os.rename(away, paths.db(self.h))
        with mock.patch.object(hook_view, "_open", side_effect=hook_view.StoreFail("made-up")):
            self.assertEqual(self.start("clear"), "STORE UNREACHABLE: made-up. " + self.CLEAR)
            self.assertEqual(self.start("compact"), "STORE UNREACHABLE: made-up")
        self.assertEqual(self.epochs(), [(1, 0, "startup")])
        self.assertIsNone(self.start("clear"))                      # noted: nothing to say
        self.assertEqual(self.epochs(), [(1, 1, "startup"), (2, 0, "clear")])

    def test_no_store_silent(self):
        env = dict(self.env, PRINCIPAL_HOME=os.path.join(self.tmp, "none"))
        self.assertIsNone(hook_view.on_start({"session_id": S, "source": "startup"}, env))

    def test_registry_state_json_silent(self):
        """F1: state.json holding the plugin's registry keys and no store_id is no store: no STORE UNREACHABLE."""
        reg = os.path.join(self.tmp, "reg")
        os.makedirs(reg)
        with open(os.path.join(reg, "state.json"), "w") as fh:
            json.dump({"projects": {}, "require_mount": False, "served_root": "/x", "sittings": {}}, fh)
        env = dict(self.env, PRINCIPAL_HOME=reg)
        for source in ("startup", "clear", "compact"):
            self.assertIsNone(hook_view.on_start({"session_id": S, "source": source}, env), source)
        self.assertEqual(os.listdir(reg), ["state.json"])


class T4Confined(Base):
    def test_role_before_startup_delivered_once(self):
        me = Actor(kind=None, session=S)
        core.open_epoch(me, "startup", home=self.h)                 # the launcher's epoch and role, before the start
        self.role()
        got = self.start("startup")
        self.assertIn("alpha asks", got)
        self.assertEqual(self.epochs(), [(1, 0, "startup")])
        self.assertIsNone(self.start("resume"))
        self.assertIsNone(self.start("clear"))

    def test_no_role_nothing(self):
        self.assertIsNone(self.start("startup"))


class T4bBack(delivery.Base):
    """A line of part A that was said closed and comes back, with the same words, is said again; and closed again."""

    def owed(self, closed):
        delivery.kit._attempt(self.h, "import", {"closed": closed}, lambda t: t.put("owed", {"id": "ow-job"}, {"closed": closed}))

    def said(self):
        return [ln for ln in (self.prompt("the letters") or "").splitlines() if ln.startswith("[ow-job]")]

    def test_said_at_each_turn_of_it_and_once(self):
        line = [ln for ln in self.take_role().splitlines() if ln.startswith("[ow-job]")]
        self.assertEqual(len(line), 1)
        self.said()
        for n in range(1, 4):
            self.owed("2026-01-0%dT00:00:00Z" % n)
            self.assertEqual((self.said(), self.said()), (["[ow-job] closed"], []), n)
            self.owed(None)
            self.assertEqual((self.said(), self.said()), (line, []), n)

    def test_back_between_two_prompts(self):
        self.take_role()
        self.said()
        self.owed("2026-01-01T00:00:00Z")
        self.owed(None)
        self.assertEqual(self.said(), [])                           # never said closed: the copy held is right

    def test_a_close_at_the_copy_s_own_seq(self):
        """A failed write's line comes and goes with the journal, and no transaction with it: after a compaction the copy
        and the close bear the same seq, and the close is still the newer."""
        J, aid = journal.journal(self.h), "aback00000001"
        J.claim({"id": aid, "session": "sess-B", "pid": 1, "pstart": "0", "at": "2026-01-01T00:00:00.000Z", "call": "cB", "actor": "main",
                 "kind": "sitting", "state": "failed", "payload": None, "seq": None, "cause": "made-up"})
        i = J.find(aid)[0]

        def said(out):
            return [ln for ln in (out or "").splitlines() if ln.startswith("[%s]" % aid)]
        self.take_role()
        self.tx.boundary()
        out = hook_view.on_start({"session_id": delivery.S, "source": "compact"}, self.env)
        self.tx.hook("SessionStart", out)
        line = said(out)
        self.assertEqual(len(line), 1)
        J.set(i, state="withdrawn")
        self.assertEqual(said(self.prompt("the letters")), ["[%s] closed" % aid])
        copy, shut = (self.q("SELECT max(seq) FROM ledger WHERE session=? AND key=?", (delivery.S, k))[0][0] for k in (aid, "x:" + aid))
        self.assertEqual(copy, shut)                                 # the case this test is for
        J.set(i, state="failed")
        self.assertEqual(said(self.prompt("the letters")), line)
        self.assertEqual(said(self.prompt("the letters")), [])


class T5NoRole(Base):
    """At `store`, in a project with a notebook file, a session with no role is told where the record is."""

    LINE = "The record is the store: the entry point's block says what to read"

    def setUp(self):
        super().setUp()
        self.project, self.bare = os.path.join(self.tmp, "beds"), os.path.join(self.tmp, "none")
        os.makedirs(os.path.join(self.project, ".principal"))
        os.makedirs(os.path.join(self.project, "deep"))
        os.makedirs(self.bare)
        self.key = os.path.join(self.project, ".principal", "notebook.json")
        with open(self.key, "w") as fh:
            fh.write("{}")
        p = mock.patch.dict(os.environ)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("CLAUDE_PROJECT_DIR", None)

    def at(self, source, cwd=None, session=S, taken=0):
        return hook_view.on_start({"session_id": session, "source": source, "cwd": cwd or self.project}, self.env, taken)

    def test_told_at_each_start_with_no_role(self):
        for source in ("startup", "startup", "resume", "compact", "clear", "resume"):
            self.assertEqual(self.at(source), self.LINE, source)
        self.assertEqual(self.at("startup", os.path.join(self.project, "deep"), "sess-2"), self.LINE)
        self.assertEqual(self.at("resume", session="sess-of-before-the-store"), self.LINE)

    def test_with_a_role_what_was_said(self):
        self.at("startup")
        self.role()
        self.assertIsNone(self.at("resume"))
        got = self.at("startup")                                    # a confined launch: the view, and no line
        self.assertIn("alpha asks", got)
        self.assertNotIn(self.LINE, got)
        self.assertNotIn(self.LINE, self.at("compact"))
        self.assertEqual(self.at("clear"), self.LINE)               # the new epoch holds no role
        self.role("consult")                                        # a role with no view by design is a role
        for source in ("startup", "compact", "resume"):
            self.assertIsNone(self.at(source), source)

    def test_nothing_with_no_key(self):
        for source in ("startup", "resume", "compact", "clear"):
            self.assertIsNone(self.at(source, self.bare), source)
        with open(self.key, "w") as fh:
            fh.write("not json")
        self.assertIsNone(self.at("startup", session="sess-3"))

    def test_nothing_at_files_nor_on_a_fault(self):
        record.set_made_up(self.h, "files")
        for source in ("startup", "resume", "compact", "clear"):
            self.assertIsNone(self.at(source), source)
        with mock.patch.object(record, "at_store", side_effect=record.RecordFault("bad-value", "made up")):
            for source in ("startup", "resume", "compact"):
                got = self.at(source)
                self.assertIn("made up", got)
                self.assertEqual(got, self.at(source, self.bare))
                self.assertNotIn(self.LINE, got)

    def test_within_what_is_taken(self):
        self.assertEqual(self.at("startup", taken=hook_view.OUT_MAX - len(self.LINE)), self.LINE)
        self.assertEqual(self.at("resume", taken=hook_view.OUT_MAX - 20), self.LINE[:20])
        self.assertIsNone(self.at("resume", taken=hook_view.OUT_MAX))


if __name__ == "__main__":
    unittest.main()
