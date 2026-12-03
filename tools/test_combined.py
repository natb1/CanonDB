"""The combined view of the work in hand: the list's entries, the board's
jobs not done with its lease and restore mark, and the hooks' launches, read
together by `inhand.py list`, the pre-compaction hook and the session-start
print; written by none of them, and never failing on a store it cannot read."""

import json
import os
import subprocess
import sys
import unittest

from hypo import board, brief, combined, inhand
from test_board import TOK, Home, content, job, lease

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.join(os.path.dirname(HERE), "hooks")
SESSION = "sess-a"
OLD, MID, NEW = "2030-01-02T03:00:00Z", "2030-01-02T03:05:00Z", "2030-01-02T03:10:00Z"
CLOCK = "2030-01-02T04:00:00Z"


class Base(unittest.TestCase):
    def setUp(self):
        self.h = Home(self)
        self.state = self.h.state
        self.brief = brief.brief_dir(os.path.realpath(self.h.project), self.h.env)
        data = inhand.empty()
        inhand.add(data, "the principal's reply on the release note", OLD, session=SESSION)
        inhand.add(data, "a time to come back", OLD, schedule=True, session=SESSION)
        inhand.changed(data, OLD)
        inhand.save(self.state, data)
        self.h.put(content([
            job(row="r1", kind="seal", state="claimed", claimed_by="coordinator",
                lease="0" * 32, updated=MID),
            job(row="r2", kind="record", state="queued", updated=OLD),
            job(row="r3", kind="grade", state="waiting", updated=NEW),
            job(row="r4", kind="fetch", state="failed", reason="helper", attempts=1,
                updated=OLD),
            job(row="r5", kind="check", state="failed", reason="helper", attempts=3),
            job(row="r6", kind="review", state="failed", reason="superseded"),
            job(row="r7", kind="lead", state="done", result={"reply": "x"}),
        ], dict(cap_full=2, max_attempts=3, notebook="doc:abc", stamp=NEW,
                lease=lease(at=MID, taken_by="s2")), rev=7))
        self.assertEqual(self.h.board().problems, [])
        self.rows([{"id": "h1", "kind": "principal:coordinator", "description": "s1-b1-r1-seal",
                    "at": MID, "agent_id": "c0ffee01", "started": MID},
                   {"id": "h2", "kind": "principal:grader", "description": "s1-b1-r0-grade",
                    "at": OLD, "agent_id": "a1b2c3d4", "started": OLD, "ended": MID}])
        self.rows([{"id": "h1", "kind": "principal:fetcher", "description": "s0-b1-r1-fetch",
                    "at": OLD}], session="sess-b")

    def rows(self, rows, session=SESSION):
        where = inhand.session_dir(self.brief, session)
        os.makedirs(where, exist_ok=True)
        with open(os.path.join(where, "launches.json"), "w") as fh:
            json.dump(rows, fh)

    def view(self, limit=None):
        return combined.view(inhand.path_of(self.state), SESSION, self.brief, self.state,
                             inhand.path_of(self.state), project=True, others=True,
                             home=self.state, clock=CLOCK, limit=limit)

    def tool(self, *args, code=0):
        done = subprocess.run([sys.executable, "-B", os.path.join(HERE, "inhand.py")]
                              + list(args), cwd=self.h.project, env=self.env(),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, code, done.stderr)
        return done.stdout

    def env(self):
        return dict(self.h.env, CLAUDE_CODE_SESSION_ID=SESSION)

    def hook(self, name, *args):
        call = {"hook_event_name": "PreCompact" if name == "inhand-precompact.py"
                else "SessionStart", "source": "compact", "session_id": SESSION,
                "cwd": self.h.project}
        done = subprocess.run([sys.executable, "-B", os.path.join(HOOKS, name)] + list(args),
                              input=json.dumps(call).encode(), capture_output=True,
                              env=self.h.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.decode()


class ViewTest(Base):
    def test_the_three_stores_in_their_order(self):
        said = self.view()
        order = ["Work in hand of the project", "the principal's reply on the release note",
                 "Schedule:", "a time to come back", "Jobs on the board not done",
                 "s1-b1-r2-record record queued", "s1-b1-r4-fetch fetch failed",
                 "s1-b1-r1-seal seal claimed", "s1-b1-r3-grade grade waiting",
                 "The board's lease stands: held for coordinator, taken by s2",
                 "principal:coordinator (launched",
                 "Helpers session sess-b recorded as started and not ended: h1 "
                 "principal:fetcher"]
        at = [said.index(words) for words in order]
        self.assertEqual(at, sorted(at), said)
        self.assertIn("claimed by coordinator", said)
        self.assertIn("since %s, 55m ago" % MID, said)
        # failed at the limit, failed superseded and done are not in it
        for gone in ("r5-check", "r6-review", "r7-lead", "principal:grader"):
            self.assertNotIn(gone, said)
        # addresses and counts, never the token
        self.assertNotIn(TOK, said)
        self.assertNotIn("restore mark", said)

    def test_a_restore_mark_is_shown(self):
        board.mark_restored(self.state, OLD, MID)
        inhand.mark_unreconciled(self.state, OLD, MID)
        said = self.view()
        self.assertIn("The board's restore mark stands: restored %s, 55m ago, from a copy of %s"
                      % (MID, OLD), said)
        self.assertIn("The work in hand's restore mark stands", said)
        self.assertLess(said.index("lease stands"), said.index("restore mark"))
        self.assertLess(said.index("restore mark"), said.index("principal:coordinator"))

    def test_each_store_unreadable_in_turn(self):
        files = {"list": inhand.path_of(self.state), "board": self.h.path,
                 "mark": os.path.join(self.state, board.RESTORED),
                 "launches": os.path.join(inhand.session_dir(self.brief, SESSION),
                                          "launches.json"),
                 "others": os.path.join(inhand.session_dir(self.brief, "sess-b"),
                                        "launches.json")}
        said_of = {"list": "The work in hand kept at", "board": "The board at",
                   "mark": "The board's restore mark at",
                   "launches": "The hooks' record of session sess-a's helpers",
                   "others": "The hooks' record of session sess-b's helpers"}
        for name, path in files.items():
            for bad in (b"{not json", b"\xff\xfe", b"[1, 2]" if name == "list" else b"7"):
                with self.subTest(store=name, bad=bad):
                    before = None
                    if os.path.exists(path):
                        with open(path, "rb") as fh:
                            before = fh.read()
                    with open(path, "wb") as fh:
                        fh.write(bad)
                    try:
                        said = self.view()
                        lines = [x for x in said.splitlines() if said_of[name] in x]
                        self.assertEqual(len(lines), 1, said)
                        self.assertIn("could not be read", lines[0])
                        # the rest is printed all the same
                        for other, words in (("list", "a time to come back"),
                                             ("board", "s1-b1-r2-record"),
                                             ("launches", "principal:coordinator (launched")):
                            if other != name:
                                self.assertIn(words, said)
                        for hook, args in (("inhand-precompact.py", ()),
                                           ("brief-session.py", ("inhand",))):
                            self.assertIn("could not be read", self.hook(hook, *args))
                        self.assertIn("could not be read", self.tool("list", self.state))
                    finally:
                        if before is None:
                            os.remove(path)
                        else:
                            with open(path, "wb") as fh:
                                fh.write(before)

    def test_a_pipe_in_a_store_s_place_never_hangs(self):
        os.remove(self.h.path)
        os.mkfifo(self.h.path)
        said = self.tool("list", self.state)
        self.assertIn("is not a regular file", said)
        self.assertIn("a time to come back", said)
        self.assertIn("is not a regular file", self.hook("inhand-precompact.py"))

    def test_no_board_and_a_board_that_does_not_verify(self):
        os.remove(self.h.path)
        self.assertIn("The board: none stands at %s." % self.h.path, self.view())
        data = self.h.data() if os.path.exists(self.h.path) else None
        self.assertIsNone(data)
        self.h.put(content([job(state="claimed")], rev=1))
        said = self.view()
        self.assertIn("could not be read: jobs/s1-b1-r1-seal is claimed by no one", said)
        self.assertIn("tools/board.py verify", said)

    def test_the_view_never_writes(self):
        def snapshot():
            got = {}
            for top in (self.state, self.brief):
                for here, _dirs, names in os.walk(top):
                    for name in names:
                        path = os.path.join(here, name)
                        st = os.stat(path)
                        got[path] = (st.st_mtime_ns, st.st_size)
            return got
        before = snapshot()
        revs = (self.h.data()["rev"], inhand.load(self.state)["rev"],
                inhand.load(self.state)["changed"])
        self.view()
        self.tool("list", self.state)
        self.hook("inhand-precompact.py")
        self.hook("brief-session.py", "inhand")
        self.assertEqual(snapshot(), before)
        self.assertEqual((self.h.data()["rev"], inhand.load(self.state)["rev"],
                          inhand.load(self.state)["changed"]), revs)
        self.assertFalse(os.path.exists(self.h.path + ".lock"))

    def test_the_export_is_the_list_s_alone(self):
        write = json.loads(self.tool("export", self.state, "--at", CLOCK))
        self.assertEqual(sorted(write["data"]), ["at", "changed", "in_hand", "jobs", "rev",
                                                 "schedule"])
        self.assertEqual(write["data"]["jobs"], {})
        self.assertNotIn("s1-b1", json.dumps(write))


class CutTest(Base):
    def test_the_oldest_rows_go_first_and_never_an_entry(self):
        data = inhand.load(self.state)
        for n in range(20):
            inhand.add(data, "entry number %d of the speaker's own" % n, OLD, session=SESSION)
        inhand.save(self.state, data)
        many = [job(row="q%d" % n, kind="record", updated="2030-01-02T03:%02d:00Z" % n)
                for n in range(40)]
        self.h.put(content(many, dict(cap_full=2, max_attempts=3, notebook="doc:abc",
                                      stamp=NEW), rev=2))
        whole = self.view()
        said = self.view(limit=inhand.SHOWN // 2)
        self.assertGreater(len(whole), inhand.SHOWN // 2)
        self.assertLessEqual(len(said), inhand.SHOWN // 2)
        for n in range(20):
            self.assertIn("entry number %d of the speaker's own" % n, said)
        self.assertIn("left out for length, the oldest first; tools/inhand.py list $STATE "
                      "prints them all", said)
        # another session's launches go first, then the oldest jobs
        self.assertNotIn("sess-b", said)
        self.assertNotIn("s1-b1-q0-record", said)
        self.assertIn("s1-b1-q39-record", said)
        # the list printed whole by the tool
        self.assertIn("s1-b1-q0-record", self.tool("list", self.state))

    def test_entries_alone_past_the_limit_are_printed_whole(self):
        data = inhand.load(self.state)
        for n in range(300):
            inhand.add(data, "a long entry of the speaker's own, number %d, kept whole" % n,
                       OLD, session=SESSION)
        inhand.save(self.state, data)
        said = self.hook("inhand-precompact.py")
        self.assertIn("number 299, kept whole", said)
        self.assertIn("number 0, kept whole", said)
        self.assertNotIn("s1-b1-r2-record", said)


if __name__ == "__main__":
    unittest.main()
