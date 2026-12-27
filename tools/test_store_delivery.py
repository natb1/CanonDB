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
from hypo import record  # noqa: E402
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
        sha = self.turn(S, "Is the compost turned weekly?")
        self.prompt("yes, mostly")
        self.assertEqual(self.subjects(), [(f"[q:{sha[:12]}] compost turned", 1)])

    def test_other_sessions_turn_does_not(self):
        self.take_role()
        self.turn("s-other", "Is the compost turned weekly?")
        self.prompt("yes, mostly the letters")
        self.assertEqual(self.subjects(), [("letters", 1)])

    def test_answered_question_closed(self):
        self.take_role()
        sha = self.turn(S, "Is the compost turned weekly?")
        self.turn(S, "a made-up answer", kind="answer", sha=sha)
        self.prompt("next, the bicycle")
        self.assertEqual(self.subjects(), [("bicycle", 1)])

    def test_subject_changes_only_when_text_differs(self):
        self.take_role()
        self.prompt("the  garden")
        self.prompt("the garden ")
        self.assertEqual(self.subjects(), [("garden", 1)])
        self.prompt("the errands")
        self.assertEqual(self.subjects(), [("garden", 0), ("errands", 1)])

    def test_nothing_matched_closes_the_subject(self):
        self.take_role()
        self.prompt("the garden")
        self.prompt("xylo quuxly")
        self.assertEqual(self.subjects(), [("garden", 0)])
        n = kit.txn_count(self.h)
        self.prompt("quuxly again")
        self.assertEqual(kit.txn_count(self.h), n)

    def test_prompt_words_in_no_table_and_no_file(self):
        """The prompt is kept nowhere: a rare word of it is in no byte of the home, and no word but the graph's own."""
        self.take_role()
        for text in ("the garden and my zyxwortle at u-seeds, quite plonkish", "more zyxwortle on the errands"):
            self.prompt(text)
        self.assertEqual(self.subjects(), [("[u-seeds] garden seeds", 0), ("errands", 1)])
        seen = 0
        for d, _, names in os.walk(self.h):
            for name in names:
                with open(os.path.join(d, name), "rb") as fh:
                    data = fh.read()
                seen += b"u-seeds" in data
                for w in (b"zyxwortle", b"plonkish"):
                    self.assertNotIn(w, data, name)
        self.assertGreater(seen, 0)                        # the files were read
        c = core.open_store(self.h, "ro")
        try:
            for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                self.assertNotIn("zyxwortle", repr([tuple(r) for r in c.execute(f'SELECT * FROM "{t}"')]), t)
        finally:
            c.close()

    def test_keywords_are_few_and_no_common_word(self):
        """At most WORDS_MAX words, none held by more than half of the nodes, in no order of the prompt's."""
        self.take_role()
        self.prompt("when does the garden bicycle market compost watered seeds spring letters errands post office"
                    " visited mends turned beds kind tidy slow made words holds")
        text = self.subjects()[-1][0].split()
        self.assertLessEqual(len(text), hook_view.WORDS_MAX)
        self.assertEqual(text, sorted(text))
        self.assertFalse({"tidy", "slow", "kind", "the", "words"} & set(text))
        self.prompt("slow and tidy with the bicycle")
        self.assertEqual(self.subjects()[-1], ("bicycle", 1))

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
        self.tx.hook("PostToolUse", self.role_out())
        self.prompt("the garden")
        self.w({"op": "owed", "id": "ow-mid", "kind": "requirement", "text": "a made-up one of the middle"})
        n = kit.txn_count(self.h)
        self.tx.boundary()
        again = hook_view.on_start({"session_id": S, "source": "compact"}, self.env)
        self.assertEqual(kit.txn_count(self.h), n + 1)     # one write
        seq = self.q("SELECT max(seq) FROM txn")[0][0]
        self.assertEqual({int(m[1]) for m in STAMP.findall(again)}, {seq})      # built at the compaction's own seq
        self.assertEqual({r[0] for r in self.q("SELECT seq FROM view WHERE session=?", (S,))}, {seq})
        self.assertIn("[ow-mid] requirement", again)       # what came since the role act stands in part A
        self.assertEqual({(p, s) for p, _, s in self.ledger()}, {("A-001", seq), ("B-001", seq)})
        self.assertEqual(self.q("SELECT count(*) FROM view WHERE part LIKE 'P%'")[0][0], 0)
        self.tx.hook("SessionStart", again)
        out = self.prompt("the garden")
        self.assertWhole(out, False)
        self.assertIn("leads ranked by the subject", out)  # C again; A held by the compaction's delivery
        self.assertNotIn("ow-req", out)
        self.assertNotIn("ow-mid", out)

    def test_compact_write_fails_the_stored_view_goes(self):
        first = self.role_out()
        self.tx.hook("PostToolUse", first)
        os.chmod(paths.db(self.h), 0o400)
        self.addCleanup(os.chmod, paths.db(self.h), 0o600)
        again = hook_view.on_start({"session_id": S, "source": "compact"}, self.env)
        self.assertTrue(again.startswith(first), again[:200])
        self.assertIn("ledger not written:", again)

    def test_unread_transcript_every_part_still_arrives(self):
        """Doubt at every prompt never holds the view at its first part."""
        long_owed(self, 200)
        texts = [self.role_out()] + [hook_view.on_prompt({"session_id": S, "prompt": "x"}, self.env)
                                     for _ in range(6)]
        want = {p for (p,) in self.q("SELECT part FROM view WHERE part NOT LIKE 'P%'")}
        self.assertGreater(len(want), 3)
        self.assertEqual({m[0] for t in texts for m in STAMP.findall(t)} & want, want)


def long_owed(test, n):
    """`n` made-up open requirements, some 150 characters a line of part A."""
    def apply(t):
        for i in range(n):
            t.put("owed", {"id": f"ow-z{i:03d}"}, {"kind": "requirement", "text": f"made-up {i:03d} " + "w" * 118,
                                                   "opened": f"2026-01-01T01:{i // 60:02d}:{i % 60:02d}Z"})
    kit._attempt(test.h, "import", {"long": n}, apply)


# ---------------------------------------------------------------- a view longer than one output

class T7InTurn(Base):
    def view_rows(self):
        return self.q("SELECT part, seq, text, sha256 FROM view WHERE session=? AND part NOT LIKE 'P%' ORDER BY part",
                      (S,))

    def ledger_parts(self):
        return {p for p, _, _ in self.ledger() if not p.startswith("P")}

    def pieces(self, text):
        """The base parts and pieces an output carries: [(part, k, text)]."""
        out, at = [], 0
        for m in re.finditer(r"\n\[view ([AB]-\d{3}) seq \d+ sha [0-9a-f]{8}(?: piece (\d+)/\d+)?\](?: items \d+)?"
                             r"(?:\n\n|$)", text or ""):
            out.append((m.group(1), int(m.group(2) or 1), text[at:m.start()]))
            at = m.end()
        return out

    def arrive(self, first, taken=0, n=12):
        """Prompts after `first` until the whole view went: every output within bounds, the ledger exactly what was
        sent; returns the pieces in the order sent."""
        got = self.pieces(first)
        self.assertEqual(self.ledger_parts(), {p for p, _, _ in got})
        for _ in range(n):
            self.tx.user("p")
            out = hook_view.on_prompt({"session_id": S, "prompt": "p", "transcript_path": self.tx.path}, self.env,
                                      taken=taken)
            self.tx.hook("UserPromptSubmit", out)
            self.assertLessEqual(len(out or "") + taken, hook_view.OUT_MAX)
            self.assertNotIn("view sent whole", out or "")
            got += self.pieces(out)
            self.assertEqual(self.ledger_parts(), {p for p, _, _ in got})
        return got

    def assert_whole_once(self, got):
        rows = self.view_rows()
        self.assertGreater(sum(len(r[2]) for r in rows), 40000)
        self.assertEqual(len(got), len({g[:2] for g in got}))                  # none twice
        self.assertEqual([g[:2] for g in got], sorted(g[:2] for g in got))     # in order
        whole = {}
        for p, _, text in got:
            whole[p] = whole.get(p, "") + text
        self.assertEqual(whole, {r[0]: r[2] for r in rows})                    # each whole

    def test_role_then_prompts(self):
        long_owed(self, 270)
        first = self.take_role()
        self.assertLessEqual(len(first), hook_view.OUT_MAX)
        self.assert_whole_once(self.arrive(first))

    def test_start_then_prompts(self):
        """A confined launch, and the compaction after it."""
        long_owed(self, 270)
        core.open_epoch(Actor(kind=None, session=S), "startup", home=self.h)
        view.role_act(Actor(kind=None, session=S), "sitting", home=self.h)
        for source in ("startup", "compact"):
            with self.subTest(source):
                if source == "compact":
                    self.tx.boundary()
                first = hook_view.on_start({"session_id": S, "source": source}, self.env)
                self.assertLessEqual(len(first), hook_view.OUT_MAX)
                self.tx.hook("SessionStart", first)
                self.assert_whole_once(self.arrive(first))

    def test_taken_counts(self):
        """What the hook puts in the same output leaves the view that much less: a part that no longer fits waits."""
        long_owed(self, 270)
        hook_view.on_start({"session_id": S, "source": "startup"}, self.env)
        view.role_act(Actor(kind=None, session=S), "sitting", home=self.h)
        for taken in (3000, 9800, 9889):
            out = hook_view.on_role({"session_id": S}, {"session": S}, self.env, taken=taken)
            self.assertTrue(out.startswith("VIEW WAITS"), out[:80])
            self.assertLessEqual(len(out) + taken, hook_view.OUT_MAX)
            out = hook_view.on_prompt({"session_id": S, "prompt": "the garden"}, self.env, taken=taken)
            self.assertIn("VIEW WAITS", out)
            self.assertNotIn("[ow-z", out)                 # a waiting part's lines are no deltas
            self.assertLessEqual(len(out) + taken, hook_view.OUT_MAX)
        self.assertIsNone(hook_view.on_role({"session_id": S}, {"session": S}, self.env, taken=9900))
        self.assertEqual(self.ledger_parts(), set())
        out = hook_view.on_role({"session_id": S}, {"session": S}, self.env)
        self.assertEqual([p for p, _, _ in self.pieces(out)], ["A-001"])

    def test_a_waiting_part_s_lines_go_once(self):
        """What stands in a part still to come is no delta; what changed since the view was built is said with it."""
        long_owed(self, 270)
        first = self.take_role()
        self.w({"op": "owed", "id": "ow-late", "kind": "requirement", "text": "a made-up late one"})
        outs = [first] + [self.prompt("p") for _ in range(10)]
        text = "\n".join(o or "" for o in outs)
        for i in range(270):
            self.assertEqual(len(re.findall(rf"^\[ow-z{i:03d}\] requirement", text, re.M)), 1, i)
        self.assertEqual(text.count("[ow-late] requirement"), 1)
        self.assertEqual(text.count("[u-post] post holds"), 1)

    def test_one_part_over_the_limit_in_pieces(self):
        """A part no output can hold goes in pieces, in turn; a lost piece is a doubt."""
        self.take_role(kind="anticipate")
        body = "traditions: none\n" + "z" * 25000

        def apply(t):
            t.put("view", {"session": S, "epoch": 1, "kind": "user", "part": "B-001"},
                  {"seq": t.seq, "text": body, "sha256": bound.sha_text(body)})
        kit._attempt(self.h, "import", {"long": 1}, apply)
        kit._attempt(self.h, "import", {"clear": 1}, lambda t: [
            t.drop("ledger", {"session": S, "epoch": 1, "part": p, "key": k}) for p, k, _ in self.ledger()])
        first = hook_view.on_role({"session_id": S}, {"session": S}, self.env)
        self.tx.hook("PostToolUse", first)
        self.assertEqual([k for _, k, _ in self.ledger()], ["piece:1"])
        got = self.pieces(first)
        for _ in range(3):
            got += self.pieces(self.prompt("p"))
        self.assertEqual([g[:2] for g in got], [("B-001", 1), ("B-001", 2), ("B-001", 3)])
        self.assertEqual("".join(g[2] for g in got), body)
        self.assertEqual([k for p, k, _ in self.ledger() if p == "B-001"],
                         ["part:B-001", "piece:1", "piece:2", "piece:3"])
        with open(self.tx.path) as fh:
            lines = fh.read()
        with open(self.tx.path, "w") as fh:
            fh.write(lines.replace("piece 2/3", "piece 1/3"))
        self.assertIn("view sent whole, in turn: B-001 piece 2 not on the live branch", self.prompt("p"))


# ---------------------------------------------------------------- at `files`, and on a fault

class T8Flag(Base):
    def rows(self):
        return {t: self.q(f"SELECT count(*) FROM {t} WHERE session=?", (S,))[0][0]
                for t in ("epoch", "session_role", "view", "subject", "ledger")}

    def take_role_at_files(self):
        """The role as `principal role` stores it at `files`: its row, no part."""
        kit._attempt(self.h, "role", {"role": 1}, lambda t: t.put(
            "session_role", {"session": S, "epoch": 1}, {"kind": "sitting", "reader": "principal",
                                                         "opened_seq": t.seq}))

    def test_at_files_no_text_and_no_row(self):
        record.set_made_up(self.h, "files")
        self.assertIsNone(hook_view.on_start({"session_id": S, "source": "startup"}, self.env))
        self.take_role_at_files()
        for _ in range(2):
            self.assertIsNone(hook_view.on_role({"session_id": S}, {"session": S}, self.env))
            self.assertIsNone(self.prompt("the garden"))
            for source in ("startup", "resume", "compact"):
                self.assertIsNone(hook_view.on_start({"session_id": S, "source": source}, self.env), source)
        self.assertEqual(self.rows(), {"epoch": 1, "session_role": 1, "view": 0, "subject": 0, "ledger": 0})
        self.assertIsNone(hook_view.on_start({"session_id": S, "source": "clear"}, self.env))
        self.assertEqual(self.rows()["epoch"], 2)

    def test_at_files_a_stored_view_stays(self):
        """A view stored before the way back goes nowhere, and stays as it is."""
        self.take_role()
        self.prompt("the garden")
        record.set_made_up(self.h, "files")
        n, before = kit.txn_count(self.h), self.rows()
        self.assertIsNone(self.prompt("the errands"))
        self.assertIsNone(hook_view.on_role({"session_id": S}, {"session": S}, self.env))
        for source in ("startup", "compact"):
            self.assertIsNone(hook_view.on_start({"session_id": S, "source": source}, self.env))
        self.assertEqual((kit.txn_count(self.h), self.rows()), (n, before))

    def test_flipped_after_the_role(self):
        """The role taken at `files`: at `store` it is said that no part stands, and what to do."""
        self.h = kit.home(self)                            # no seeded rows: they count as an import, and bar the flag
        self.env = dict(self.env, PRINCIPAL_HOME=self.h)
        record.set_made_up(self.h, "files")
        hook_view.on_start({"session_id": S, "source": "startup"}, self.env)
        self.take_role_at_files()
        record.set_made_up(self.h, "store")
        out = self.prompt("the garden")
        self.assertTrue(out.startswith("VIEW NOT LOADED"), out)
        self.assertIn("principal role sitting", out)

    def test_fault_no_view_the_fault_s_words(self):
        self.take_role()
        with open(paths.state_json(self.h)) as fh:
            st = json.load(fh)
        st["record"] = "files"                             # the two places differ
        with open(paths.state_json(self.h), "w") as fh:
            json.dump(st, fh)
        n = kit.txn_count(self.h)
        outs = [self.prompt("the garden"), hook_view.on_role({"session_id": S}, {"session": S}, self.env)]
        outs += [hook_view.on_start({"session_id": S, "source": x}, self.env) for x in ("startup", "resume", "compact")]
        for out in outs:
            self.assertTrue(out.startswith("RECORD-FAULT differs"), out)
            self.assertNotIn("[view", out)
        self.assertEqual(kit.txn_count(self.h), n)
        out = hook_view.on_start({"session_id": S, "source": "clear"}, self.env)
        self.assertTrue(out.startswith("RECORD-FAULT differs"), out)
        self.assertEqual(self.rows()["epoch"], 2)          # the epochs open all the same


# ---------------------------------------------------------------- faults, size, time

class T5Faults(Base):
    def test_store_unreachable(self):
        self.take_role()
        os.chmod(paths.db(self.h), 0)
        self.addCleanup(os.chmod, paths.db(self.h), 0o600)
        out = self.prompt("the garden", record=False)
        self.assertTrue(out.startswith("RECORD-FAULT store-unreadable"), out)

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
        self.assertEqual([p for p, _, _ in self.ledger() if p.startswith("P")], [])
        self.assertIn("leads ranked by the subject", self.prompt("the garden"))   # resent

    def test_lines_of_a_over_the_limit_go_in_turn_a_lead_named(self):
        """No line of A is only named: what does not fit goes at the next prompt. A lead alone may be named."""
        self.take_role()
        self.prompt("the garden")
        for i in range(70):
            self.w({"op": "owed", "id": f"ow-x{i:02d}", "kind": "requirement", "text": "made-up " + "w" * 120})
        held = [k for p, k, _ in self.ledger() if k.startswith("l:")]
        rid = int(held[0][2:])
        nid = self.q("SELECT id FROM node WHERE rid=?", (rid,))[0][0]
        self.w({"op": "thesis", "node": nid, "if_seq": self.nseq(nid), "ord": 0, "fields": {"text": "changed. "
                + "v" * 280}})
        out = self.prompt("the garden")
        self.assertLessEqual(len(out), hook_view.OUT_MAX)
        self.assertRegex(out, r"at the next prompt: \d+ lines; no room now, named only \(principal show ID\): "
                         + re.escape(nid) + "\n")
        self.assertNotIn("replaces the copy", out)
        self.assertEqual(len([p for p, k, _ in self.ledger() if k == held[0]]), 1)   # named only: not held anew
        out2 = self.prompt("the garden")
        self.assertIn(f"[{nid}] replaces the copy", out2)
        for i in range(70):
            self.assertEqual(len(re.findall(rf"^\[ow-x{i:02d}\] requirement", out + "\n" + out2, re.M)), 1, i)
        self.assertIsNone(self.prompt("the garden"))

    def test_folded_names_are_no_news(self):
        """A node B folds is not sent by name at the first prompt; one written since is."""
        self.take_role()
        kit._attempt(self.h, "import", {"fold": 1}, lambda t: t.drop("ledger", {
            "session": S, "epoch": 1, "part": "B-001", "key": f"n:{self.seed['u-post']}"}))
        self.assertNotIn("[u-post] post holds", self.prompt("the garden"))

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
