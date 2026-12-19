"""Tests of the prompt's delivery, the ledger, the subject and `show` held (B4 first step, wave S0-3, package D).

Temporary homes whose state.json holds other keys; made-up rows (store_testkit.seed_view); made-up transcripts as
JSONL written here. No model is called. Run: cd tools && python3 -m unittest test_store_delivery"""
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from store import bound, core, hook, hook_view, ledger, paths, rank, reads, view  # noqa: E402
from store.roles import Actor, Refused  # noqa: E402

S = "s-del"
ME = Actor(kind="principal", session="terminal", call=None, agent_id=None, terminal=True)
STAMP = re.compile(r"\[view (\S+) seq (\d+) sha ([0-9a-f]{8})(?: piece \d+/\d+)?\] items (\d+)")


class Transcript:
    """A made-up session transcript: entries chained by parentUuid; `at` sets the parent of the next entry."""

    def __init__(self, path):
        self.path, self.last, self.entries = path, None, []

    def add(self, entry, parent="last"):
        u = uuid.uuid4().hex
        entry = {"uuid": u, "parentUuid": self.last if parent == "last" else parent, **entry}
        self.entries.append(entry)
        self.last = u
        with open(self.path, "a") as fh:
            fh.write(json.dumps(entry) + "\n")
        return u

    def user(self, text, parent="last"):
        return self.add({"type": "user", "message": {"role": "user", "content": text}}, parent)

    def hook(self, event, text, parent="last"):
        if text is None:
            return self.last
        out = json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}})
        return self.add({"type": "attachment", "attachment": {"type": "hook_additional_context", "hookEvent": event,
                                                              "content": out}}, parent)

    def boundary(self):
        return self.add({"type": "system", "subtype": "compact_boundary", "content": "Conversation compacted"},
                        parent=None)


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        self.env = dict(os.environ, PRINCIPAL_HOME=self.h)
        self.seed = kit.seed_view(self.h)
        self.tx = Transcript(os.path.join(os.path.dirname(self.h), "t.jsonl"))

    def take_role(self, session=S, kind="sitting"):
        self.assertIsNone(hook_view.on_start({"session_id": session, "source": "startup"}, self.env))
        view.role_act(Actor(kind=None, session=session), kind, home=self.h)
        out = hook_view.on_role({"session_id": session}, {"session": session}, self.env)
        self.tx.user("principal role " + kind)
        self.tx.hook("PostToolUse", out)
        return out

    def prompt(self, text, session=S, agent_id=None, record=True):
        self.tx.user(text)
        p = {"session_id": session, "prompt": text, "transcript_path": self.tx.path,
             "hook_event_name": "UserPromptSubmit"}
        if agent_id:
            p["agent_id"] = agent_id
        out = hook_view.on_prompt(p, self.env)
        if record:
            self.tx.hook("UserPromptSubmit", out)
        return out

    def q(self, sql, args=()):
        c = core.open_store(self.h, "ro")
        try:
            return [tuple(r) for r in c.execute(sql, args).fetchall()]
        finally:
            c.close()

    def ledger(self, session=S):
        return self.q("SELECT part, key, seq FROM ledger WHERE session=? ORDER BY part, key", (session,))

    def w(self, *ops):
        return core.write(list(ops), ME, home=self.h)["seq"]

    def nseq(self, nid):
        return self.q("SELECT seq FROM node WHERE id=?", (nid,))[0][0]

    def counts(self):
        return (kit.txn_count(self.h), len(self.q("SELECT * FROM subject")), len(self.q("SELECT * FROM ledger")),
                len(kit.log_rows(self.h)))


# ---------------------------------------------------------------- the prompt's deltas

class T1Prompt(Base):
    def test_first_prompt_sends_c_ranked_then_nothing(self):
        self.take_role()
        n0 = kit.txn_count(self.h)
        out = self.prompt("the garden beds and the compost")
        self.assertEqual(kit.txn_count(self.h), n0 + 1)                    # one store write
        self.assertIn("leads ranked by the subject", out)
        self.assertNotIn("view sent whole", out)
        c = core.open_store(self.h, "ro")
        try:
            want = rank.rank_leads(c, ("user",), "the garden beds and the compost",
                                   rids=[r for (r,) in c.execute("SELECT rid FROM node WHERE side='user' ORDER BY rid")])
            ids = {r: i for r, i in c.execute("SELECT rid, id FROM node")}
        finally:
            c.close()
        sent = re.findall(r"^\[(u-[a-z]+)\] .* voice ", out, re.M)
        self.assertEqual(sent, [ids[r] for r in want][:len(sent)])
        self.assertGreater(len(sent), 3)
        self.assertNotIn("a-one", out)
        led = self.ledger()
        pparts = {p for p, k, _ in led if p.startswith("P")}
        self.assertEqual(len(pparts), 1)
        lkeys = {k for p, k, _ in led if p in pparts}
        self.assertEqual(lkeys, {f"l:{self.seed[i]}" for i in sent})
        self.assertTrue(any(p.startswith("A-") for p, _, _ in led))       # the role act's parts, seeded
        self.assertTrue(any(p.startswith("B-") for p, _, _ in led))
        m = STAMP.search(out.splitlines()[-1])
        self.assertEqual(int(m.group(4)), len(lkeys))
        # the same prompt again: nothing new, nothing written
        n1 = kit.txn_count(self.h)
        self.assertIsNone(self.prompt("the garden beds and the compost"))
        self.assertEqual(kit.txn_count(self.h), n1)
        # shown rows logged, never cited/written
        shown = self.q("SELECT count(*) FROM log WHERE act='shown'")[0][0]
        self.assertEqual(shown, len(sent))

    def test_changed_lead_replaces_copy(self):
        self.take_role()
        out = self.prompt("the garden beds")
        sent = re.findall(r"^\[(u-[a-z]+)\] .* voice ", out, re.M)
        nid = sent[0]
        held = [s for p, k, s in self.ledger() if k == f"l:{self.seed[nid]}"][0]
        self.w({"op": "thesis", "node": nid, "if_seq": self.nseq(nid), "ord": 0,
                "fields": {"text": "made-up new words for this lead."}})
        out2 = self.prompt("the garden beds")
        self.assertIn(f"[{nid}] replaces the copy of seq {held}", out2)
        self.assertIn("made-up new words for this lead.", out2)
        self.assertNotIn("leads ranked by the subject", out2)                # C is held
        self.assertNotIn("ow-req", out2)                                     # A unchanged: not sent
        self.assertIsNone(self.prompt("the garden beds"))                    # the new copy is held

    def test_changed_name_replaces_copy(self):
        self.take_role()
        self.prompt("the errands")
        held = [s for p, k, s in self.ledger() if k == f"n:{self.seed['u-post']}" and p.startswith("B")][0]
        self.w({"op": "thesis", "node": "u-post", "if_seq": self.nseq("u-post"), "ord": 0,
                "fields": {"title": "post goes on Tuesdays"}})
        out = self.prompt("the errands")
        self.assertIn(f"[u-post] replaces the copy of seq {held}", out)
        self.assertIn("[u-post] post goes on Tuesdays (open 0", out)

    def test_new_owed_sends_one_a_line(self):
        self.take_role()
        self.prompt("the letters")
        self.w({"op": "owed", "id": "ow-new", "kind": "requirement", "text": "a made-up new requirement"})
        out = self.prompt("the letters")
        body = [ln for ln in out.splitlines() if not ln.startswith("[view ")]
        self.assertEqual(body, ["[ow-new] requirement: a made-up new requirement"])
        self.assertIsNone(self.prompt("the letters"))

    def test_changed_owed_text_sends_its_line_only(self):
        self.take_role()
        self.prompt("the letters")
        conn = sqlite3.connect(paths.db(self.h))
        conn.close()

        def apply(t):
            t.put("owed", {"id": "ow-job"}, {"text": "a made-up job: weed the beds twice"})
        kit._attempt(self.h, "import", {"edit": "ow-job"}, apply)
        out = self.prompt("the letters")
        self.assertIn("[ow-job] job: a made-up job: weed the beds twice", out)
        self.assertNotIn("ow-req", out)

    def test_ai_side_change_moves_nothing(self):
        self.take_role()
        self.prompt("the garden")
        self.w({"op": "thesis", "node": "a-one", "if_seq": self.nseq("a-one"), "ord": 0,
                "fields": {"text": "made-up AI change"}})
        self.assertIsNone(self.prompt("the garden"))

    def test_no_relative_time(self):
        self.take_role()
        out = self.prompt("the garden")
        self.assertNotRegex(out, r"\bago\b")


class T1bMends(Base):
    """JUDGE S0-3 R2, R3, R9 (made-up rows)."""

    def test_conventions_of_several_lines_sent_once(self):
        """R2: three lines of conventions go once, and a `[x]` line inside them is no A key."""
        kit._attempt(self.h, "import", {"conv": 1}, lambda t: t.put(
            "doc", {"owner": core.DEFAULT_OWNER, "kind": "conventions", "id": "sitting"},
            {"body": json.dumps({"text": "made-up rule one\n[x] made-up rule two\nmade-up rule three"})}))
        self.take_role()
        self.prompt("the garden")
        for _ in range(3):
            out = self.prompt("the garden") or ""
            self.assertNotIn("made-up rule", out)
        self.assertNotIn("x", [k for _, k, _ in self.ledger()])

    def test_closed_owed_said_closed_once(self):
        """R3: a held A row closed by another session is said closed at the next prompt, once."""
        self.take_role()
        self.prompt("the letters")
        kit._attempt(self.h, "import", {"close": 1}, lambda t: t.put("owed", {"id": "ow-job"},
                                                                     {"closed": "2026-01-09T00:00:00Z"}))
        out = self.prompt("the letters") or ""
        self.assertIn("[ow-job] closed", out)
        self.assertNotIn("[ow-job] closed", self.prompt("the letters") or "")

    def test_new_user_node_name_sent(self):
        """R3: a user node written after the role act is sent by name at the next prompt, once."""
        self.take_role()
        self.prompt("the garden")
        kit._attempt(self.h, "import", {"node": 1}, lambda t: t.put(
            "node", {"owner": core.DEFAULT_OWNER, "id": "u-fresh"}, {"side": "user", "seq": t.seq}))
        out = self.prompt("the garden") or ""
        self.assertIn("[u-fresh]", out)
        self.assertNotIn("[u-fresh]", self.prompt("the garden") or "")

    def test_part_a_to_the_sitting_only(self):
        """R9: anticipate's role act and prompts carry no part A; `view user` to a recorder has none; the sitting's
        does."""
        out = self.take_role(kind="anticipate") or ""
        self.assertNotIn("[ow-req]", out)
        self.assertNotIn("Is the gate left open", out)
        self.w({"op": "owed", "id": "ow-new", "kind": "requirement", "text": "a made-up new requirement"})
        self.assertNotIn("ow-new", self.prompt("the garden") or "")
        d = tempfile.mkdtemp(dir=os.path.dirname(self.h))
        for kind, has in (("recorder", False), ("sitting", True), ("principal", True)):
            path = os.path.join(d, kind + ".txt")
            view.view_cmd(Actor(kind=kind, session="s-" + kind), "user", "all", path, home=self.h)
            with open(path, encoding="utf-8") as fh:
                self.assertEqual("[ow-req]" in fh.read(), has, kind)


class T2Helper(Base):
    def test_helper_prompt_moves_nothing(self):
        self.take_role()
        before = self.counts()
        self.assertIsNone(self.prompt("the garden", agent_id="agent-1"))
        self.assertEqual(self.counts(), before)

    def test_helper_after_main_moves_nothing(self):
        self.take_role()
        self.prompt("the garden")
        before = self.counts()
        self.assertIsNone(self.prompt("something else entirely", agent_id="agent-1"))
        self.assertEqual(self.counts(), before)

    def test_hook_main_routes_prompt(self):
        self.take_role()
        p = {"session_id": S, "prompt": "the garden", "transcript_path": self.tx.path,
             "hook_event_name": "UserPromptSubmit"}
        code, text = hook.main("prompt", json.dumps(p), self.env)
        self.assertEqual(code, 0)
        ctx = json.loads(text)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("leads ranked by the subject", ctx)
        n = kit.txn_count(self.h)
        code, text = hook.main("prompt", json.dumps({**p, "agent_id": "agent-9"}), self.env)
        self.assertEqual(kit.txn_count(self.h), n)
        self.assertTrue(text is None or "leads ranked" not in text)

    def test_session_without_role_nothing(self):
        hook_view.on_start({"session_id": "s-none", "source": "startup"}, self.env)
        n = kit.txn_count(self.h)
        self.assertIsNone(self.prompt("the garden", session="s-none"))
        self.assertEqual(kit.txn_count(self.h), n)

    def test_role_without_view_nothing(self):
        self.take_role(session="s-boot", kind="bootstrap")
        self.assertIsNone(self.prompt("the garden", session="s-boot"))


# ---------------------------------------------------------------- the subject

class T3Subject(Base):
    def turn(self, session, question, kind="draft-question", sha=None):
        sha = sha or bound.sha_text(question)

        def apply(t):
            bound.put_text(t, question)
            bound.insert_turn(t, kind=kind, node=None, question_sha=sha, packet=[], output_sha=sha, session=session)
        kit._attempt(self.h, "draft-question", {"turn": question, "kind": kind}, apply)
        return sha

    def subjects(self, session=S):
        return self.q("SELECT text, closed IS NULL FROM subject WHERE session=? AND text<>'unknown' ORDER BY rid",
                      (session,))

    def test_open_question_joins_prompt(self):
        self.take_role()
        self.turn(S, "Is the compost turned weekly?")
        self.prompt("yes, mostly")
        self.assertEqual(self.subjects()[-1], ("Is the compost turned weekly?\nyes, mostly", 1))

    def test_other_sessions_turn_does_not(self):
        self.take_role()
        self.turn("s-other", "Is the compost turned weekly?")
        self.prompt("yes, mostly")
        self.assertEqual(self.subjects(), [("yes, mostly", 1)])

    def test_answered_question_closed(self):
        self.take_role()
        sha = self.turn(S, "Is the compost turned weekly?")
        self.turn(S, "a made-up answer", kind="answer", sha=sha)
        self.prompt("next thing")
        self.assertEqual(self.subjects(), [("next thing", 1)])

    def test_subject_changes_only_when_text_differs(self):
        self.take_role()
        self.prompt("the  garden")
        self.prompt("the garden ")
        self.assertEqual(self.subjects(), [("the  garden", 1)])
        self.prompt("the errands")
        self.assertEqual(self.subjects(), [("the  garden", 0), ("the errands", 1)])

    def test_c_ranked_by_question_with_prompt(self):
        self.take_role()
        self.turn(S, "how often is the garden watered")
        out = self.prompt("and seeds")
        first = re.findall(r"^\[(u-[a-z]+)\] .* voice ", out, re.M)[0]
        c = core.open_store(self.h, "ro")
        try:
            want = rank.rank_leads(c, ("user",), "how often is the garden watered\nand seeds",
                                   rids=[r for (r,) in c.execute("SELECT rid FROM node WHERE side='user'")])
        finally:
            c.close()
        self.assertEqual(self.seed[first], want[0])


# ---------------------------------------------------------------- the ledger against the transcript

class T4Transcript(Base):
    def role_out(self):
        hook_view.on_start({"session_id": S, "source": "startup"}, self.env)
        view.role_act(Actor(kind=None, session=S), "sitting", home=self.h)
        return hook_view.on_role({"session_id": S}, {"session": S}, self.env)

    def assertWhole(self, out, whole=True):
        if whole:
            self.assertIn("view sent whole", out)
            self.assertIn("[view A seq", out)
        else:
            self.assertTrue(out is None or "view sent whole" not in out, out)

    def test_clean_sends_deltas_only(self):
        self.tx.hook("PostToolUse", self.role_out())
        out = self.prompt("the garden")
        self.assertWhole(out, False)
        self.assertWhole(self.prompt("the garden"), False)

    def test_lost(self):
        self.role_out()                                    # never reached the transcript
        out = self.prompt("the garden")
        self.assertWhole(out)
        parts = {p for p, _, _ in self.ledger()}
        self.assertTrue({"A-001", "B-001"} <= parts)
        self.assertWhole(self.prompt("the garden"), False)  # the whole copy is held now

    def test_lost_after_first_prompt(self):
        self.tx.hook("PostToolUse", self.role_out())
        self.prompt("the garden", record=False)            # its output never landed
        out = self.prompt("the garden")
        self.assertWhole(out)
        self.assertIn("leads ranked by the subject", out)  # C goes again: the old P part was dropped
        self.assertEqual(len({p for p, _, _ in self.ledger() if p.startswith("P")}), 1)

    def test_rewound(self):
        root = self.tx.user("start")
        self.tx.hook("PostToolUse", self.role_out())
        self.tx.user("rewound to here", parent=root)        # the stamp is on a dead branch now
        self.assertWhole(self.prompt("the garden"))

    def test_forked_live_is_last(self):
        out = self.role_out()
        root = self.tx.user("start")
        self.tx.hook("PostToolUse", out)                    # child one carries the stamp
        self.tx.user("other fork", parent=root)             # child two, written last: the live branch
        self.assertWhole(self.prompt("the garden"))

    def test_forked_live_holds_stamp(self):
        out = self.role_out()
        root = self.tx.user("start")
        self.tx.user("other fork", parent=root)
        self.tx.hook("PostToolUse", out, parent=root)       # written last: live, carries the stamp
        self.assertWhole(self.prompt("the garden"), False)

    def test_sidechain_not_live(self):
        self.tx.hook("PostToolUse", self.role_out())
        live = self.tx.last
        self.tx.add({"type": "user", "isSidechain": True, "message": {"content": "helper"}}, parent=None)
        self.tx.last = live
        self.assertWhole(self.prompt("the garden"), False)

    def test_over_long(self):
        out = self.role_out()
        self.tx.hook("PostToolUse", "x" * 10000 + "\n" + out)
        self.assertWhole(self.prompt("the garden"))

    def test_other_sha(self):
        out = self.role_out()
        self.tx.hook("PostToolUse", re.sub(r"sha [0-9a-f]{8}", "sha 00000000", out))
        self.assertWhole(self.prompt("the garden"))

    def test_before_compaction_boundary(self):
        self.tx.hook("PostToolUse", self.role_out())
        self.tx.boundary()
        self.assertWhole(self.prompt("the garden"))

    def test_unreadable_and_absent_transcript(self):
        self.tx.hook("PostToolUse", self.role_out())
        os.chmod(self.tx.path, 0)
        self.addCleanup(os.chmod, self.tx.path, 0o600)
        out = hook_view.on_prompt({"session_id": S, "prompt": "x", "transcript_path": self.tx.path}, self.env)
        self.assertWhole(out)
        os.chmod(self.tx.path, 0o600)
        out = hook_view.on_prompt({"session_id": S, "prompt": "y"}, self.env)
        self.assertWhole(out)

    def test_check_transcript_unit(self):
        p = self.tx.path
        self.tx.hook("SessionStart", "a\n[view A-001 seq 4 sha abcdef01] items 2")
        self.tx.hook("Stop", "[view B-001 seq 4 sha abcdef02] items 1")        # not a start or prompt hook
        rows = [{"part": "A-001", "seq": 4, "sha256": "abcdef01" + "0" * 56}]
        self.assertTrue(ledger.check_transcript(p, rows)["ok"])
        got = ledger.check_transcript(p, rows + [{"part": "B-001", "seq": 4, "sha256": "abcdef02"}])
        self.assertEqual(got["missing"], ["B-001"])
        self.assertFalse(ledger.check_transcript(p, [{"part": "A-001", "seq": 5, "sha256": "abcdef01"}])["ok"])

    def test_compact_redelivers_and_clears(self):
        first = self.role_out()
        self.tx.hook("PostToolUse", first)
        self.prompt("the garden")
        self.assertTrue(self.ledger())
        n = kit.txn_count(self.h)
        self.tx.boundary()
        again = hook_view.on_start({"session_id": S, "source": "compact"}, self.env)
        self.assertEqual(again, first)                     # the stored view byte for byte
        self.assertEqual(kit.txn_count(self.h), n + 1)     # one write
        self.assertEqual(self.ledger(), [])
        self.assertEqual(self.q("SELECT count(*) FROM view WHERE part LIKE 'P%'")[0][0], 0)
        self.tx.hook("SessionStart", again)
        out = self.prompt("the garden")
        self.assertWhole(out, False)
        self.assertIn("leads ranked by the subject", out)  # C again; A held by the compaction's delivery
        self.assertNotIn("ow-req", out)


# ---------------------------------------------------------------- faults, size, time

class T5Faults(Base):
    def test_store_unreachable(self):
        self.take_role()
        os.chmod(paths.db(self.h), 0)
        self.addCleanup(os.chmod, paths.db(self.h), 0o600)
        out = self.prompt("the garden", record=False)
        self.assertTrue(out.startswith("STORE UNREACHABLE"), out)

    def test_view_not_loaded(self):
        self.take_role()
        c = sqlite3.connect(paths.db(self.h))
        c.execute("DELETE FROM view")
        c.commit()
        c.close()
        out = self.prompt("the garden", record=False)
        self.assertTrue(out.startswith("VIEW NOT LOADED"), out)

    def test_write_failure_still_delivers(self):
        self.take_role()
        os.chmod(paths.db(self.h), 0o400)
        self.addCleanup(os.chmod, paths.db(self.h), 0o600)
        out = self.prompt("the garden", record=False)
        self.assertIn("leads ranked by the subject", out)
        self.assertIn("ledger not written:", out)
        os.chmod(paths.db(self.h), 0o600)
        self.assertEqual(self.ledger(), [])
        self.assertIn("leads ranked by the subject", self.prompt("the garden"))   # resent

    def test_over_9000_a_first_rest_named(self):
        self.take_role()
        self.prompt("the garden")
        for i in range(70):
            self.w({"op": "owed", "id": f"ow-x{i:02d}", "kind": "requirement", "text": "made-up " + "w" * 120})
        # a changed lead too: it is the rest, named only
        held = [k for p, k, _ in self.ledger() if k.startswith("l:")]
        rid = int(held[0][2:])
        nid = self.q("SELECT id FROM node WHERE rid=?", (rid,))[0][0]
        self.w({"op": "thesis", "node": nid, "if_seq": self.nseq(nid), "ord": 0, "fields": {"text": "changed."}})
        out = self.prompt("the garden")
        self.assertGreater(len(out), 9000)
        self.assertEqual(len(re.findall(r"^\[ow-x\d\d\] requirement", out, re.M)), 70)
        self.assertRegex(out, r"over 9000 characters, named only \(principal show ID\): " + re.escape(nid))
        self.assertNotIn("replaces the copy", out)
        self.assertEqual(len([p for p, k, _ in self.ledger() if k == held[0]]), 1)   # named only: not held anew

    def test_time_and_state_keys(self):
        self.take_role()
        t0 = time.monotonic()
        out = self.prompt("the garden beds")
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertIsNotNone(out)
        st = core.read_state(self.h)
        for k, v in kit.OTHER_KEYS.items():
            self.assertEqual(st[k], v)

    def test_no_store_here_silent(self):
        env = dict(self.env, PRINCIPAL_HOME=os.path.join(os.path.dirname(self.h), "nohome"))
        self.assertIsNone(hook_view.on_prompt({"session_id": S, "prompt": "x"}, env))


# ---------------------------------------------------------------- show held

class T6Show(Base):
    def show(self, nid, session=S, agent_id=None, whole=False, kind="sitting"):
        c = core.open_store(self.h, "ro")
        try:
            a = Actor(kind=kind, session=session, call=None, agent_id=agent_id, terminal=False)
            n = kit.txn_count(self.h)
            out = reads.show(c, a, nid, whole=whole, home=self.h)
        finally:
            c.close()
        self.assertEqual(kit.txn_count(self.h), n + 1 if "log_failed" not in out else n)
        return out

    def held_lead(self):
        self.take_role()
        out = self.prompt("the garden beds")
        return re.findall(r"^\[(u-[a-z]+)\] .* voice ", out, re.M)[0]

    def test_helper_then_parent_whole(self):
        self.take_role()
        self.prompt("the errands")
        nid = "u-new"                                      # written after the view: held by no one
        self.w({"op": "node", "id": nid, "side": "user", "raiser": "u-root", "fields": {"question": "a new one"}})
        before = self.ledger()
        self.assertIn("node", self.show(nid, agent_id="agent-1"))
        self.assertEqual(self.ledger(), before)            # a helper moves no ledger
        self.assertIn("node", self.show(nid))

    def test_parent_held(self):
        nid = self.held_lead()
        self.assertIn("node", self.show(nid))              # R4: a lead held is not the node whole
        epoch = self.q("SELECT max(epoch) FROM ledger WHERE session=?", (S,))[0][0]
        rid = self.seed[nid]
        kit._attempt(self.h, "import", {"w": 1}, lambda t: t.put(
            "ledger", {"session": S, "epoch": epoch, "part": "P-w", "key": f"w:{rid}"}, {"seq": self.nseq(nid)}))
        out = self.show(nid)
        self.assertTrue(out["held"])
        self.assertEqual((out["id"], out["seq"]), (nid, self.nseq(nid)))
        self.assertEqual(out["ask"], f"principal show --whole {nid}")
        self.assertNotIn("node", out)
        self.assertGreaterEqual(self.q("SELECT count(*) FROM log WHERE act='opened' AND node=?", (self.seed[nid],))[0][0], 1)

    def test_whole_flag(self):
        nid = self.held_lead()
        self.assertIn("node", self.show(nid, whole=True))

    def test_helper_held_by_parent_still_whole(self):
        nid = self.held_lead()
        out = self.show(nid, agent_id="agent-1")
        self.assertIn("node", out)
        subj = self.q("SELECT s.text FROM log l JOIN subject s ON s.rid=l.subject WHERE l.act='opened'")
        self.assertEqual(subj, [("unknown",)])             # a helper's opening moves no count

    def test_other_session_whole(self):
        nid = self.held_lead()
        self.assertIn("node", self.show(nid, session="s-other"))

    def test_changed_since_held_whole(self):
        nid = self.held_lead()
        self.w({"op": "thesis", "node": nid, "if_seq": self.nseq(nid), "ord": 0, "fields": {"text": "changed."}})
        self.assertIn("node", self.show(nid))

    def test_tradition_bare_id_not_held(self):
        self.take_role()
        self.prompt("the garden")
        self.assertIn("node", self.show("t-almanac"))

    def test_log_write_fails_node_still_printed(self):
        nid = self.held_lead()
        os.chmod(paths.db(self.h), 0o400)
        self.addCleanup(os.chmod, paths.db(self.h), 0o600)
        out = self.show(nid, whole=True)
        self.assertIn("node", out)
        self.assertIn("log_failed", out)

    def test_kindless_refused(self):
        c = core.open_store(self.h, "ro")
        try:
            with self.assertRaises(Refused):
                reads.show(c, Actor(kind=None, session=S, call=None, agent_id=None, terminal=False), "u-root",
                           home=self.h)
        finally:
            c.close()

    def test_ai_kind_refused_user_node(self):
        c = core.open_store(self.h, "ro")
        try:
            with self.assertRaises(Refused):
                reads.show(c, Actor(kind="ai-work", session=S, call=None, agent_id=None, terminal=False), "u-root",
                           home=self.h)
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
