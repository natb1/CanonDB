"""Who may write what (store/core.py, store/roles.py): a recorder's reading on a node of side `tradition` and its undo, a
sitting's word on a proposal's state, `unplace` on the write path, the list an ai-recorder is held to, the side `ai` out
of the comparer's and the reviewer's hands; the shape of an item and an application; and that no write and no undo
leaves a node that stands leading to a withdrawn one. One act allowed, and each refusal. Made-up data and temporary homes
only."""
import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import unittest
from unittest import mock

import store_testkit as kit
import test_ops_inplace as inplace
import test_store_draws as D
from hypo import record
from store import checkcmd, cli, core, doc_rows, draws, journal, paths, roles, rows, transfer
from store.roles import Actor, Refused, Stale, StoreFail

ME = kit.actor("principal")
SITTING = Actor(kind="sitting", session="s1", call="c-sit")
HELPER = Actor(kind="sitting", session="s1", agent_id="h1")
OTHER = Actor(kind="sitting", session="s-other")
RECORDER = Actor(kind="recorder", session="s1", agent_id="rec-1")
AI_RECORDER = Actor(kind="ai-recorder", session="s1", agent_id="air-1")
THESIS = {"title": "a title", "text": "made-up words", "state": "held", "assent": "none"}
READING = {"section": "thesis", "body": "a made-up reading"}
PID = "p0123456789ab"
SECRET = "marmalade"                                     # a value no refusal of a shape may say


def helper(kind):
    return Actor(kind=kind, session="s1", agent_id="h1")


def command(h, who, words, stdin=None):
    """One command as the actor of its call record; (exit, what it printed)."""
    env = kit.call(h, who.kind, session=who.session, agent_id=who.agent_id)
    out, held = io.StringIO(), io.TextIOWrapper(io.BytesIO((stdin or "").encode()))
    with mock.patch.dict(os.environ, {"PRINCIPAL_CALL": env["PRINCIPAL_CALL"]}), mock.patch.object(sys, "stdin", held), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(list(words))
    return code, json.loads(out.getvalue())


class Base(unittest.TestCase):
    """A store the check reads whole: roots `u` (user), `p` (tradition) and `o` (ai), each with an answer and a child."""

    def setUp(self):
        self.h = kit.home(self)
        for nid, side, of in (("u", "user", {}), ("p", "tradition", {"party": "One party"}), ("o", "ai", {"project": "m"})):
            self.w(ME, {"op": "node", "id": nid, "root": True, "side": side, "fields": {"question": "what is " + nid, **of}})
            self.on(ME, "thesis", nid, ord=0, fields=THESIS)
            self.w(ME, {"op": "node", "id": nid + "1", "raiser": nid, "fields": {"question": "what comes of " + nid, **of}})

    def q(self, sql, *a):
        c = sqlite3.connect("file:%s?mode=ro" % paths.db(self.h), uri=True)
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def seq(self, nid):
        return self.q("SELECT seq FROM node WHERE id=?", nid)[0][0]

    def w(self, who, *ops, retry=None):
        return core.write(list(ops) or None, who, retry=retry, home=self.h)

    def at(self, op, nid, **more):
        return {"op": op, "src" if op in ("edge", "unedge") else "node": nid, "if_seq": self.seq(nid), **more}

    def on(self, who, op, nid, **more):
        return self.w(who, self.at(op, nid, **more))

    def note(self, nid="p", **more):
        return self.at("item", nid, **{"kind": "note", "fields": {"body": dict(READING)}, **more})

    def notes(self, nid="p"):
        return self.q("SELECT i.kind, i.ord, i.lead, i.body FROM item i JOIN node n ON n.rid=i.node WHERE n.id=? ORDER BY 1, 2",
                      nid)

    def stands(self):
        c = sqlite3.connect("file:%s?mode=ro" % paths.db(self.h), uri=True)
        try:
            return "\n".join(x for x in c.iterdump() if "log" not in x[:20])
        finally:
            c.close()

    @contextlib.contextmanager
    def nothing(self, word, cls=Refused):
        """What is inside is refused, `word` opening its words, and leaves the store as it was."""
        was = self.stands()
        with self.assertRaisesRegex(cls, "^" + word) as cm:
            yield cm
        self.assertEqual(self.stands(), was)

    def fails(self, who, *ops):
        """The id of a line of `who`'s whose write a held lock kept out."""
        c = sqlite3.connect(paths.db(self.h), isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        try:
            with mock.patch.object(paths, "busy_ms", lambda *a, **k: 50), self.assertRaises(StoreFail) as cm:
                self.w(who, *ops)
        finally:
            c.execute("ROLLBACK")
            c.close()
        return re.search(r"attempt (a[0-9a-f]{12})", str(cm.exception))[1]

    def files(self):
        record.set_made_up(self.h, "files")

    def sound(self):
        """The check reads every node, and none leads to a withdrawn one."""
        said = checkcmd.check(ME, home=self.h)["text"]
        for word in ("withdrawn-raised", "cannot be read", "questions["):
            self.assertNotIn(word, said)


class R1Reading(Base):
    def test_it_lands_and_the_next_at_the_next_ord(self):
        ack = self.w(RECORDER, self.note())
        self.assertEqual(self.notes(), [("note", 0, None, core._jdump(READING))])
        self.assertEqual(self.seq("p"), ack["seq"])
        self.assertEqual(self.q("SELECT actor, session FROM txn WHERE seq=?", ack["seq"]), [("recorder", "s1")])
        self.assertEqual([r[2:5] for r in kit.log_rows(self.h) if r[6] == ack["seq"]], [("written", "recorder", "tradition")])
        self.w(RECORDER, self.note(fields={"lead": "a lead", "body": READING}))
        self.w(RECORDER, self.note(ord=7))
        self.assertEqual([r[1:3] for r in self.notes()], [(0, None), (1, "a lead"), (7, None)])
        self.sound()

    def test_on_a_node_that_stands_in_any_state(self):
        for state in ("in thread", "landed", None):
            kit._attempt(self.h, "write", {"state": state}, lambda t: t.put(
                "node", {"owner": core.DEFAULT_OWNER, "id": "p"}, {"state": state}))
            with self.subTest(state):
                self.w(RECORDER, self.note())
        self.assertEqual(len(self.notes()), 3)

    def test_no_other_kind(self):
        for kind in sorted(set(roles.KINDS) - {"recorder", "principal", "import"}):
            with self.subTest(kind), self.nothing(f"kind '{kind}' may not write tradition" if kind != "ai-recorder"
                                                  else "ai-recorder-op"):
                self.w(helper(kind), self.note())
        with self.nothing("an actor with no kind"):
            self.w(Actor(kind=None, session="s1"), self.note())

    def test_no_note_there_is_edited_or_dropped(self):
        self.w(RECORDER, self.note())
        for more in ({"ord": 0}, {"ord": 0, "fields": {"lead": "x"}}, {"ord": 0, "drop": True}, {"ord": 5, "drop": True},
                     {"drop": True}):
            with self.subTest(more), self.nothing("kind 'recorder' may not write tradition"):
                self.w(RECORDER, self.note(**more))

    def test_no_other_kind_of_item(self):
        for kind, body in (("work", {"key": "W-1"}), ("definition", {"word": "w", "body": "b"}), ("bogus", READING),
                           (["note"], READING)):
            with self.subTest(kind), self.nothing("kind 'recorder' may not write tradition"):
                self.w(RECORDER, self.note(kind=kind, fields={"body": body}))

    def test_no_other_op_on_that_side(self):
        self.on(ME, "item", "p", kind="note", fields={"body": READING})
        for op, more in (("thesis", {"ord": 1, "fields": THESIS}), ("thesis", {"ord": 0, "fields": {"text": "x"}}),
                         ("thesis", {"ord": 0, "drop": True}), ("set", {"fields": {"question": "x"}}),
                         ("edge", {"dst": "u", "kind": "mention", "fields": {"title": "x"}}),
                         ("unedge", {"dst": "p1", "kind": "term"}),
                         ("application", {"fields": {"name": "a", "what": "b", "standing": "derived"}}),
                         ("withdraw_node", {"reason": "made up"})):
            with self.subTest(op=op, more=more), self.nothing("kind 'recorder' may not write (tradition|user|application)"):
                self.on(RECORDER, op, "p", **more)
        for more in ({"raiser": "p"}, {"root": True, "side": "tradition"}):
            with self.subTest(more), self.nothing("kind 'recorder' may not write tradition"):
                self.w(RECORDER, {"op": "node", "id": "new", "fields": {"question": "x"}, **more})

    def test_not_on_a_withdrawn_node(self):
        self.w(ME, self.at("withdraw_node", "p1", reason="made up"), self.at("unedge", "p", dst="p1", kind="term"))
        with self.nothing("kind 'recorder' may not write tradition"):
            self.w(RECORDER, self.note("p1"))

    def test_not_on_the_ai_s_side(self):
        with self.nothing("kind 'recorder' may not write ai"):
            self.w(RECORDER, self.note("o"))

    def test_the_seq_it_read(self):
        with self.nothing("p at seq", Stale):
            self.w(RECORDER, self.note(if_seq=self.seq("p") - 1))
        with self.nothing("an edit of p names no if_seq"):
            self.w(RECORDER, self.note(if_seq=None))
        with self.nothing("no node nowhere"):
            self.w(RECORDER, {**self.note(), "node": "nowhere"})

    def test_whole_or_not_at_all(self):
        with self.nothing("kind 'recorder' may not write tradition"):
            self.w(RECORDER, self.note(), self.at("thesis", "p1", ord=0, fields=THESIS))

    def test_the_user_s_edge_to_a_party_is_as_it_was(self):
        self.on(RECORDER, "edge", "u", dst="p", kind="tradition", relation="support")
        self.assertEqual(self.q("SELECT count(*) FROM edge WHERE kind='tradition'"), [(1,)])

    def test_sent_again(self):
        aid = self.fails(RECORDER, self.note())
        for who, word in ((HELPER, "resend-not-yours"), (OTHER, "resend-not-yours"), (helper("dictate"), "resend-not-yours"),
                          (helper("comparer"), "resend-not-yours"), (AI_RECORDER, "resend-not-yours")):
            with self.subTest(who), self.nothing(word):
                self.w(who, retry=aid)
        with self.nothing("resend-only"):
            self.w(SITTING, self.note(fields={"body": {**READING, "body": "the sitting's"}}), retry=aid)
        ack = self.w(SITTING, retry=aid)
        self.assertEqual(self.q("SELECT actor FROM txn WHERE seq=?", ack["seq"]), [("recorder",)])
        self.assertEqual(len(self.notes()), 1)

    def test_not_at_files(self):
        self.files()
        with self.nothing("record-files"):
            self.w(RECORDER, self.note())


class R1Printed(inplace.AtStore):
    def test_what_the_tool_prints_lands(self):
        party = "plato"
        kit._attempt(self.h, "write", {"side": 1}, lambda t: t.put(
            "node", {"owner": core.DEFAULT_OWNER, "id": party}, {"side": "tradition"}))
        ops = self.ops("inplace", "note", "insert", "-", "--after", "thesis:0", "--text", "a made-up reading", read=party)
        with self.assertRaisesRegex(Refused, "^kind 'sitting' may not write tradition"):
            core.write(ops, kit.actor("sitting"))
        self.assertTrue(core.write(ops, inplace.RECORDER)["ok"])
        self.assertEqual(self.question(party)["notes"][-1]["body"], "a made-up reading")


class R2TakenBack(Base):
    def test_and_put_back_word_for_word(self):
        self.w(RECORDER, self.note(ord=4, fields={"lead": "a lead", "body": READING}))
        was = self.notes()
        for who in (SITTING, RECORDER):
            back = core.undo(self.seq("p"), who, home=self.h)
            self.assertEqual(self.notes(), [])
            self.assertEqual(self.q("SELECT actor FROM txn WHERE seq=?", back["seq"]), [("recorder",)])
            self.sound()
            core.undo(back["seq"], who, home=self.h)
            self.assertEqual(self.notes(), was)
            self.sound()

    def test_two_notes_of_one_write_on_two_nodes(self):
        self.w(RECORDER, self.note(), self.note("p1"))
        core.undo(self.seq("p"), SITTING, home=self.h)
        self.assertEqual(self.notes() + self.notes("p1"), [])

    def refused(self, seq, who=SITTING, word="kind 'recorder' may not write tradition"):
        with self.nothing(word):
            core.undo(seq, who, home=self.h)

    def test_by_nobody_else(self):
        seq = self.w(RECORDER, self.note())["seq"]
        for who in (HELPER, *(helper(k) for k in ("dictate", "anticipate", "comparer", "reviewer", "ai-work", "ai-recorder",
                                                  "consult", "coordinator"))):
            with self.subTest(who.kind):
                self.refused(seq, who, f"kind '{who.kind}' may not write tradition")

    def test_not_after_a_later_write(self):
        seq = self.w(RECORDER, self.note())["seq"]
        self.w(RECORDER, self.note())
        self.refused(seq, word="a later write touched")

    def test_with_what_else_the_recorder_wrote_beside_it(self):
        """The write was the recorder's by right, whole; so its undo is, and that undo's."""
        for who in (SITTING, RECORDER):
            for n, beside in enumerate((lambda: self.at("item", "u", kind="note", fields={"body": READING}),
                                        lambda: self.at("thesis", "u", ord=0, fields={"text": "other words"}),
                                        lambda: {"op": "row", "table": "case", "key": {"id": "c1"}, "fields": {}})):
                with self.subTest(who=who.kind, beside=n):
                    stood = self.graph()
                    seq = self.w(RECORDER, self.note(), beside())["seq"]
                    landed = self.graph()
                    self.assertNotEqual(landed, stood)
                    back = core.undo(seq, who, home=self.h)["seq"]
                    self.assertEqual(self.graph(), stood)
                    again = core.undo(back, who, home=self.h)["seq"]
                    self.assertEqual(self.graph(), landed)
                    core.undo(again, who, home=self.h)

    def graph(self):
        return [self.q(f"SELECT {cols} FROM {tbl} ORDER BY 1, 2, 3") for tbl, cols in (
            ("item", "node, kind, ord, body"), ("thesis", "node, ord, text"), ('"case"', "id, state, source"))]

    def test_not_beside_a_row_of_a_side_that_is_not_its_own(self):
        """A seq that says it is a recorder's: a reading beside a row of the AI's clears the reading alone."""
        rid = self.q("SELECT rid FROM node WHERE id='o'")[0][0]
        self.refused(self.rows(("item", {"kind": "note", "ord": 0}, {"body": core._jdump(READING)}),
                               ("item", {"node": rid, "kind": "note", "ord": 0}, {"body": core._jdump(READING)})),
                     word="kind 'recorder' may not write ai")

    def test_nor_what_another_wrote(self):
        for more in ({}, {"kind": "work", "fields": {"body": {"key": "W-1"}}}):
            self.refused(self.w(ME, self.note(**more))["seq"], RECORDER)

    def rows(self, *puts, undoes=None):
        """A seq that says it is a recorder's, of rows no right of a recorder's could have written."""
        rid = self.q("SELECT rid FROM node WHERE id='p'")[0][0]

        def apply(t):
            for tbl, key, vals in puts:
                key = {"node": rid, **key} if tbl != "node" else {"owner": core.DEFAULT_OWNER, "id": "p"}
                t.drop(tbl, key) if vals is None else t.put(tbl, key, {**vals, **({"seq": t.seq} if tbl == "node" else {})})
            t.c.execute("UPDATE txn SET actor='recorder', undoes=? WHERE seq=?", (undoes, t.seq))
        return kit._attempt(self.h, "write", {"n": core.now(), "puts": repr(puts)}, apply)["seq"]

    def test_only_a_note_put_on_and_the_node_s_seq_and_rev(self):
        note = ("item", {"kind": "note", "ord": 0}, {"body": core._jdump(READING)})
        self.refused(self.rows(note, ("node", {}, {"body": "other"})))
        self.refused(self.rows(("item", {"kind": "note", "ord": 0}, {"lead": "an edit"}), ("node", {}, {})))
        self.refused(self.rows(note[:2] + (None,), ("node", {}, {})))             # a drop, and no undo
        self.refused(self.rows(("item", {"kind": "work", "ord": 0}, {"body": '{"key":"W"}'}), ("node", {}, {})))
        self.refused(self.rows(("node", {}, {"rev": "2"})))                       # a node, and no note
        core.undo(self.rows(note, ("node", {}, {"rev": "3"})), SITTING, home=self.h)
        self.assertEqual([r[0] for r in self.notes()], ["work"])

    def test_not_a_note_of_another_side(self):
        rid = self.q("SELECT rid FROM node WHERE id='o'")[0][0]
        self.refused(self.rows(("item", {"node": rid, "kind": "note", "ord": 0}, {"body": core._jdump(READING)})),
                     word="kind 'recorder' may not write ai")

    def test_not_a_node_that_got_no_note(self):
        self.refused(self.other_node())

    def other_node(self):
        def apply(t):
            rid = t.node(core.DEFAULT_OWNER, "p1")["rid"]
            t.put("item", {"node": rid, "kind": "note", "ord": 0}, {"body": core._jdump(READING)})
            t.touch(core.DEFAULT_OWNER, "p")
            t.c.execute("UPDATE txn SET actor='recorder' WHERE seq=?", (t.seq,))
        return kit._attempt(self.h, "write", {"other": 1}, apply)["seq"]

    def test_not_at_files(self):
        seq = self.w(RECORDER, self.note())["seq"]
        self.files()
        self.refused(seq, word="record-files")


class R3Proposal(Base):
    def setUp(self):
        super().setUp()
        self.n = 0
        self.id = self.made("u", "p1")

    def made(self, a, b, state="open", who=helper("comparer")):
        self.n += 1
        pid = "p%012x" % self.n
        self.w(who, {"op": "row", "table": "proposal", "key": {"id": pid},
                     "fields": {"a": a, "b": b, "op": "move", "by": "comparer", "state": state}})
        return pid

    def at_seq(self, pid):
        got = self.q("SELECT seq FROM proposal WHERE id=?", pid)
        return got[0][0] if got else 1

    def op(self, pid=None, state="made", **more):
        pid = pid or self.id
        return {"op": "row", "table": "proposal", "key": {"id": pid}, "if_seq": self.at_seq(pid),
                "fields": {"state": state}, **more}

    def test_each_of_the_four(self):
        was = self.q("SELECT id, a, b, by, anchor, op, detail FROM proposal")
        for state in ("made", "refused", "undone", "open"):
            ack = self.w(SITTING, self.op(state=state))
            self.assertEqual(self.q("SELECT state, seq FROM proposal"), [(state, ack["seq"])])
        self.assertEqual(self.q("SELECT id, a, b, by, anchor, op, detail FROM proposal"), was)

    def test_an_end_by_an_alias(self):
        self.w(ME, {"op": "row", "table": "alias", "key": {"old": "old-u"}, "fields": {"new": "u"}},
               {"op": "row", "table": "alias", "key": {"old": "old-o"}, "fields": {"new": "o"}})
        self.w(SITTING, self.op(self.made("old-u", "p")))
        op = self.op(self.made("u", "old-o"))
        with self.nothing("no-proposal"):
            self.w(SITTING, op)

    def test_no_other_field_and_no_other_state(self):
        for fields in ({"state": "made", "detail": {}}, {"detail": {}}, {}, {"a": "u"}, {"state": "made", "seq": 1},
                       {"state": "withdrawn"}, {"state": "Made"}, {"state": None}, {"state": ["made"]}):
            with self.subTest(fields), self.nothing("proposal-state"):
                self.w(SITTING, self.op(fields=fields))

    def test_not_one_its_maker_took_back(self):
        pid = self.made("u", "p", state="withdrawn")
        with self.nothing("proposal-withdrawn"):
            self.w(SITTING, self.op(pid, "open"))

    def test_the_seq_it_read(self):
        with self.nothing("proposal .* at seq", Stale):
            self.w(SITTING, self.op(if_seq=self.at_seq(self.id) - 1))
        with self.nothing("an edit of proposal .* names no if_seq"):
            self.w(SITTING, self.op(if_seq=None))

    def test_one_with_an_end_it_may_not_read_is_one_that_is_not_there(self):
        gone = "pffffffffffff"
        said = set()
        ids = [gone, self.made("u", "o"), self.made("o", "u"), self.made("o", "o1", state="withdrawn"),
               self.made("u", "nowhere"), self.made("u", None), "words of mine"]
        self.w(ME, self.op(ids[1], fields={"detail": {"w": SECRET}}))
        kit._attempt(self.h, "write", {"old": 1}, lambda t: t.put(       # `principal rows` does not show it either
            "proposal", {"id": ids[-1]}, {"a": "u", "b": "p", "state": "open", "seq": t.seq}))
        for pid in ids:
            seq = self.at_seq(pid)
            for more in ({"if_seq": seq}, {"if_seq": seq + 1}, {"if_seq": None}, {"fields": {"detail": {}}},
                         {"fields": {"state": "withdrawn"}}):
                with self.subTest(pid=pid, more=more), self.nothing("no-proposal: ") as cm:
                    self.w(SITTING, self.op(pid, **more))
                said.add(re.sub(r"\(attempt .*", "", str(cm.exception)).replace(pid, "ID"))
        self.assertEqual(len(said), 1, said)

    def test_the_key_is_its_id(self):
        for key in ({"id": self.id, "a": "u"}, {"a": "u"}, {"id": 1}, {"id": None}):
            with self.subTest(key), self.nothing("row proposal: the key"):
                self.w(SITTING, self.op(key=key))

    def test_by_nobody_else(self):
        for who in (HELPER, *(helper(k) for k in ("recorder", "dictate", "anticipate", "consult", "bootstrap", "ai-work",
                                                  "coordinator"))):
            for by in (who, kit.actor(who.kind)) if who is not HELPER else (who,):
                with self.subTest(by), self.nothing(f"kind '{who.kind}' may not write proposal"):
                    self.w(by, self.op())
        with self.nothing("ai-recorder-op"):
            self.w(AI_RECORDER, self.op())

    def test_no_undo_of_it(self):
        """The right is no row token: an undo would give a sitting the whole row."""
        seq = self.w(SITTING, self.op())["seq"]
        for at in (seq, self.q("SELECT min(seq) FROM change WHERE tbl='proposal'")[0][0]):
            with self.nothing("(kind 'sitting' may not write proposal|a later write)"):
                core.undo(at, SITTING, home=self.h)

    def test_sent_again_by_itself_alone(self):
        aid = self.fails(SITTING, self.op())
        for who in (RECORDER, helper("comparer")):
            with self.subTest(who.kind), self.nothing("resend-not-yours"):
                self.w(who, retry=aid)
        self.w(SITTING, retry=aid)
        self.assertEqual(self.q("SELECT state FROM proposal"), [("made",)])

    def test_not_at_files(self):
        self.files()
        with self.nothing("record-files"):
            self.w(SITTING, self.op())


class R8Held(Base):
    REPORT = {"op": "owed", "kind": "report", "text": '{"kind":"late"}'}

    def test_the_ai_recorder_s_report_lands_and_no_other_op_of_its(self):
        self.w(AI_RECORDER, self.REPORT)
        oid = self.q("SELECT id FROM owed")[0][0]
        for op in ({"op": "node", "id": "x", "raiser": "o", "fields": {"question": SECRET}},
                   self.at("set", "o", fields={"question": SECRET}), self.at("thesis", "o", ord=0, fields={"text": SECRET}),
                   self.at("thesis", "u", ord=1, fields={**THESIS, "side": "ai"}),
                   self.at("edge", "o", dst="o1", kind="mention", fields={"title": SECRET}),
                   self.at("unedge", "o", dst="o1", kind="term"), self.note("o"),
                   self.at("application", "o", fields={"name": "a", "what": "b", "standing": "derived"}),
                   self.at("withdraw_node", "o1", reason=SECRET), {"op": "owed", "kind": "question", "text": SECRET},
                   {"op": "owed", "text": SECRET}, {"op": "close_owed", "id": oid},
                   {"op": "row", "table": "line", "key": {"id": "l"}, "fields": {"state": SECRET}}):
            with self.subTest(op["op"]), self.nothing("ai-recorder-op") as cm:
                self.w(AI_RECORDER, op)
            self.assertNotIn(SECRET, str(cm.exception))
            self.assertIn("not this " + op["op"], str(cm.exception))
            with self.subTest(op["op"], after=True), self.nothing("ai-recorder-op"):
                self.w(AI_RECORDER, self.REPORT, op)

    def test_every_op_there_is_is_on_one_side_of_the_list(self):
        for k in core.OPS:
            op = {"op": k, "kind": "report"}
            with self.subTest(k):
                if k in ("place", "unplace", "owed"):
                    core._held_to_its_ops(k, op, AI_RECORDER)
                else:
                    with self.assertRaisesRegex(Refused, "^ai-recorder-op"):
                        core._held_to_its_ops(k, op, AI_RECORDER)

    def test_whoever_sends_its_line_again_is_held_to_the_list(self):
        op = self.at("set", "o", fields={"question": SECRET})
        for who, word in ((SITTING, "an ai-recorder's write sent again: refused"), (ME, "ai-recorder-op"),
                          (AI_RECORDER, "ai-recorder-op")):
            aid = self.fails(AI_RECORDER, op)
            with self.subTest(who.kind), self.nothing(word) as cm:
                self.w(who, retry=aid)
            self.assertNotIn(SECRET, str(cm.exception))

    def test_the_readers_of_both_sides_write_none_of_the_ai_s(self):
        for kind in ("comparer", "reviewer"):
            who = helper(kind)
            for op in ({"op": "node", "id": "x", "raiser": "o", "fields": {"question": "x"}},
                       {"op": "node", "id": "x", "root": True, "side": "ai", "fields": {"question": "x"}},
                       self.at("set", "o", fields={"question": "x"}), self.at("thesis", "o", ord=0, fields={"text": "x"}),
                       self.at("edge", "o", dst="o1", kind="mention", fields={"title": "x"}),
                       self.at("unedge", "o", dst="o1", kind="term"), self.note("o"),
                       self.at("withdraw_node", "o1", reason="x"), {"op": "place", "turn": "t1"},
                       {"op": "unplace", "rid": 1, "reason": "leaked"}):
                with self.subTest(kind=kind, op=op["op"]), self.nothing(f"kind '{kind}' may not write ai"):
                    self.w(who, op)
            with self.subTest(kind=kind, op="a thesis marked ai"), self.nothing(f"kind '{kind}' may not write (ai|user)"):
                self.on(who, "thesis", "u", ord=1, fields={**THESIS, "side": "ai"})
            seq = self.on(helper("ai-work"), "set", "o1", fields={"question": "reworded by " + kind})["seq"]
            with self.subTest(kind=kind, op="undo"), self.nothing(f"kind '{kind}' may not write ai"):
                core.undo(seq, who, home=self.h)

    def test_their_round_proposal_and_report_land(self):
        self.w(SITTING, {"op": "row", "table": "line", "key": {"id": "l1"}, "fields": {"state": "open"}})
        for i, kind in enumerate(("comparer", "reviewer")):
            self.w(helper(kind), {"op": "row", "table": "line_round", "key": {"line": "l1", "id": f"r{i}"}, "fields": {"body": {}}},
                   {"op": "row", "table": "proposal", "key": {"id": PID[:-1] + str(i)}, "fields": {"state": "open"}}, self.REPORT)
        self.assertEqual(self.q("SELECT count(*) FROM proposal"), [(2,)])


class Unplace(D.UnBase):
    """`unplace` by the write path: a placed node of the AI's, drawn by the commands themselves."""

    def cmd(self, who, *words, code=0, stdin=None):
        got, out = command(self.h, who, words, None if stdin is None else json.dumps({"ops": stdin}))
        self.assertEqual(got, code, out)
        return out

    def op(self, reason="drawn-again"):
        return {"op": "unplace", "rid": self.rid, "reason": reason}

    def is_(self, state):
        self.assertEqual(self.node(self.rid)["state"], state)
        self.assertNotIn("withdrawn-raised", checkcmd.check(ME, home=self.h)["text"])

    def test_by_the_command_and_placed_again(self):
        ack = self.cmd(AI_RECORDER, "write", "--from", "-", stdin=[self.op("check-error")])
        self.assertEqual(ack["placed"], [{"rid": self.rid, "unplaced": True}])
        self.is_("withdrawn")
        again = self.cmd(AI_RECORDER, "write", "--from", "-", stdin=[{"op": "place", "turn": self.first}])["placed"][0]
        self.assertNotEqual(again["rid"], self.rid)
        self.rid = again["rid"]
        self.is_("in thread")

    def test_by_the_terminal(self):
        self.assertEqual(core.write([self.op()], ME, home=self.h)["placed"], [{"rid": self.rid, "unplaced": True}])

    def test_by_nobody_else(self):
        was = self.state()
        for kind in sorted(set(roles.KINDS) - set(draws.UNPLACERS)):
            with self.subTest(kind), self.assertRaisesRegex(Refused, f"^kind '{kind}' may not (write ai|unplace)"):
                core.write([self.op()], helper(kind), home=self.h)
        self.cmd(helper("comparer"), "write", "--from", "-", stdin=[self.op()], code=4)
        self.assertEqual(self.state(), was)

    def test_a_sitting_s_bare_retry_by_the_command(self):
        c = sqlite3.connect(paths.db(self.h), isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        with mock.patch.object(paths, "busy_ms", lambda *a, **k: 50):
            self.cmd(AI_RECORDER, "write", "--from", "-", stdin=[self.op()], code=2)
        c.execute("ROLLBACK")
        c.close()
        aid = [r for r in journal.lines(home=self.h) if r["state"] == "failed"][-1]["id"]
        self.cmd(OTHER, "write", "--retry", aid, code=4)
        self.is_("in thread")
        ack = self.cmd(SITTING, "write", "--retry", aid)
        self.assertLessEqual({"ok", "seq", "client_id"}, set(ack))
        self.assertNotIn("placed", ack)
        self.assertNotIn(self.nid, json.dumps(ack))
        self.assertEqual(self.q("SELECT actor FROM txn WHERE seq=?", (ack["seq"],)), [("ai-recorder",)])
        self.is_("withdrawn")

    def test_not_built(self):
        with mock.patch.object(draws, "unplace"):
            del draws.unplace
            with self.assertRaisesRegex(Refused, "^not-built: unplace"):
                core.write([self.op()], AI_RECORDER, home=self.h)

    def test_not_at_files(self):
        record.set_made_up(self.h, "files")
        with self.assertRaisesRegex(Refused, "^record-files"):
            core.write([self.op()], AI_RECORDER, home=self.h)

    def test_its_undo_is_the_two_kinds_own(self):
        for by, other in ((AI_RECORDER, ME), (ME, AI_RECORDER)):
            seq = core.write([self.op()], by, home=self.h)["seq"]
            was = self.state()
            for who, word in ((helper("ai-work"), "undo-unplace"), (helper("comparer"), "kind 'comparer' may not write ai"),
                              (helper("reviewer"), "kind 'reviewer' may not write ai"), (kit.IMPORTER, "undo-unplace"),
                              (SITTING, "kind 'sitting' may not write ai"), (RECORDER, "kind 'recorder' may not write ai")):
                with self.subTest(by=by.kind, who=who.kind), self.assertRaisesRegex(Refused, "^" + word):
                    core.undo(seq, who, home=self.h)
            self.assertEqual(self.state(), was)
            if by is ME:                                 # what the user set aside, no session puts back
                with self.assertRaisesRegex(Refused, "^undo-the-user-s"):
                    core.undo(seq, other, home=self.h)
                other = ME
            back = core.undo(seq, other, home=self.h)["seq"]
            self.is_("in thread")
            with self.assertRaisesRegex(Refused, "^undo-unplace"):          # that undo's undo sets it aside again
                core.undo(back, helper("ai-work"), home=self.h)

    def test_an_ai_work_s_own_withdrawal_is_its_own_to_undo(self):
        seq = core.write([{"op": "withdraw_node", "node": self.nid, "if_seq": self.node(self.rid)["seq"], "reason": "made up"},
                          {"op": "unedge", "src": "ai-one", "dst": self.nid, "kind": "term",
                           "if_seq": self.node(self.one)["seq"]}], helper("ai-work"), home=self.h)["seq"]
        core.undo(seq, helper("ai-work"), home=self.h)
        self.is_("in thread")

    def test_a_withdrawal_that_is_no_unplace_is_undone_as_before(self):
        """For a reason in free words, by who holds the side: it was theirs to undo, and so its undo. The terminal's own,
        by the terminal alone."""
        for who in (helper("ai-work"), kit.IMPORTER, AI_RECORDER):
            with self.subTest(who.kind):
                seq = core.write([{"op": "withdraw_node", "node": self.nid, "if_seq": self.node(self.rid)["seq"],
                                   "reason": "leaked, I think"},
                                  {"op": "unedge", "src": "ai-one", "dst": self.nid, "kind": "term",
                                   "if_seq": self.node(self.one)["seq"]}], ME, home=self.h)["seq"]
                with self.assertRaisesRegex(Refused, "^undo-the-user-s"):
                    core.undo(seq, who, home=self.h)
                core.undo(seq, ME, home=self.h)
                seq = core.write([{"op": "withdraw_node", "node": self.nid, "if_seq": self.node(self.rid)["seq"],
                                   "reason": "leaked, I think"},
                                  {"op": "unedge", "src": "ai-one", "dst": self.nid, "kind": "term",
                                   "if_seq": self.node(self.one)["seq"]}], helper("ai-work"), home=self.h)["seq"]
                back = core.undo(seq, helper("ai-work"), home=self.h)["seq"]
                again = core.undo(back, who, home=self.h)["seq"]
                self.is_("withdrawn")
                core.undo(again, who, home=self.h)
                self.is_("in thread")

    def test_a_placing_is_not_undone(self):
        with self.assertRaisesRegex(Refused, "withdraw it instead"):
            core.undo(self.node(self.rid)["seq"], AI_RECORDER, home=self.h)

    def test_the_ai_s_roots_by_the_command(self):
        got = self.cmd(SITTING, "rows", "ai-root")
        self.assertEqual(got["rows"], [{"rid": self.root}])

    def test_a_raiser_brought_back_after_its_child_was_set_aside(self):
        """A mention of the withdrawn raiser's outlives the `unplace`: the raiser's return would lead to a withdrawn node."""
        self.edge(self.r["ai-two"], self.rid, "mention")
        seq = core.write([{"op": "withdraw_node", "node": "ai-two", "if_seq": self.node(self.r["ai-two"])["seq"], "reason": "x"},
                          {"op": "unedge", "src": "ai-root", "dst": "ai-two", "kind": "term",
                           "if_seq": self.node(self.root)["seq"]}], helper("ai-work"), home=self.h)["seq"]
        core.write([self.op()], AI_RECORDER, home=self.h)
        with self.assertRaisesRegex(Refused, r"^withdrawn-raised: .*\(ai-two\)"):
            core.undo(seq, helper("ai-work"), home=self.h)
        self.is_("withdrawn")


class Withdrawn(Base):
    def test_a_withdrawal_goes_with_the_edges_to_it(self):
        with self.nothing(r"withdrawn-raised: .*\(u\)"):
            self.on(RECORDER, "withdraw_node", "u1", reason="made up")
        off = self.at("withdraw_node", "u1", reason="made up"), self.at("unedge", "u", dst="u1", kind="term")
        for ops in (off, off[::-1]):
            seq = self.w(RECORDER, *[{**o, "if_seq": self.seq(o.get("src") or o["node"])} for o in ops])["seq"]
            self.sound()
            core.undo(seq, SITTING, home=self.h)
            self.sound()
            self.assertEqual(self.q("SELECT state FROM node WHERE id='u1'"), [("held",)])

    def test_nor_a_mention_or_a_definition_s_pointer(self):
        for nid, side, of in (("alone", "user", {"project": "z"}), ("far", "tradition", {"party": "Another party"})):
            self.w(ME, {"op": "node", "id": nid, "root": True, "side": side, "fields": {"question": "what is " + nid, **of}})
        for key, to in (("question", "alone"), ("tradition", "far")):
            body = {"word": "w", "body": "b", key: to if key == "question" else {"to": to}}
            self.on(ME, "item", "u", kind="definition", ord=0, fields={"body": body})
            with self.subTest(key), self.nothing("withdrawn-raised"):
                self.on(ME, "withdraw_node", to, reason="made up")
        self.on(ME, "item", "u", kind="definition", ord=0, drop=True)
        self.on(ME, "edge", "u", dst="alone", kind="mention", fields={"title": "t"})
        with self.nothing("withdrawn-raised"):
            self.on(ME, "withdraw_node", "alone", reason="made up")
        with self.nothing("set-withdrawn"):
            self.on(ME, "set", "alone", fields={"state": "withdrawn"})
        self.on(ME, "unedge", "u", dst="alone", kind="mention")
        self.on(ME, "withdraw_node", "alone", reason="made up")
        self.sound()
        for op, more in (("edge", {"dst": "alone", "kind": "mention", "fields": {"title": "t"}}),
                         ("item", {"kind": "definition", "fields": {"body": {"word": "w", "body": "b", "question": "alone"}}})):
            with self.subTest(op), self.nothing("withdrawn-raised"):
                self.on(ME, op, "u", **more)

    def test_the_undo_of_a_withdrawal(self):
        """`o1` withdrawn, then what it leads to: `o1` does not come back before that has."""
        self.w(ME, {"op": "node", "id": "o2", "root": True, "side": "ai", "fields": {"question": "what is o2", "project": "m2"}})
        self.on(ME, "edge", "o1", dst="o2", kind="mention", fields={"title": "t"})
        one = self.w(ME, self.at("withdraw_node", "o1", reason="x"), self.at("unedge", "o", dst="o1", kind="term"))["seq"]
        two = self.on(ME, "withdraw_node", "o2", reason="x")["seq"]
        self.sound()
        with self.nothing("withdrawn-raised"):
            core.undo(one, ME, home=self.h)
        core.undo(two, ME, home=self.h)
        core.undo(one, ME, home=self.h)
        self.sound()

    def test_the_terminal_s_withdrawal_on_the_user_s_side_is_undone_as_it_was(self):
        """By the terminal alone (A session takes back no write of the user's own)."""
        seq = self.w(ME, self.at("withdraw_node", "u1", reason="x"), self.at("unedge", "u", dst="u1", kind="term"))["seq"]
        with self.nothing("undo-the-user-s"):
            core.undo(seq, helper("dictate"), home=self.h)
        core.undo(seq, ME, home=self.h)
        self.sound()

    def test_a_reason_of_unplace_s_list_on_the_user_s_side_bars_no_undo(self):
        seq = self.w(helper("dictate"), self.at("withdraw_node", "u1", reason="leaked"), self.at("unedge", "u", dst="u1", kind="term"))["seq"]
        core.undo(seq, helper("dictate"), home=self.h)
        self.sound()

    def test_a_fault_of_a_side_it_does_not_read_bars_nothing_of_its_own_side(self):
        """An AI node withdrawn before under a user's mention: the recorder's other writes land, the way out too."""
        self.on(ME, "edge", "u", dst="o1", kind="mention", fields={"title": "t"})
        kit._attempt(self.h, "write", {"old": 1}, lambda t: t.put(
            "node", {"owner": core.DEFAULT_OWNER, "id": "o1"}, {"state": "withdrawn"}))
        self.w(RECORDER, self.note())
        self.w(RECORDER, {"op": "node", "id": "u2", "raiser": "u", "fields": {"question": "x"}})
        self.w(RECORDER, self.at("withdraw_node", "u2", reason="x"), self.at("unedge", "u", dst="u2", kind="term"))
        seq = self.on(RECORDER, "unedge", "u", dst="o1", kind="mention")["seq"]
        with self.nothing(r"withdrawn-raised: .*\(u\)"):
            core.undo(seq, SITTING, home=self.h)
        self.on(helper("ai-work"), "unedge", "o", dst="o1", kind="term")
        self.sound()

    def test_no_id_of_a_side_it_does_not_read(self):
        self.on(ME, "edge", "o", dst="u1", kind="mention", fields={"title": "t"})
        off = self.at("withdraw_node", "u1", reason="made up"), self.at("unedge", "u", dst="u1", kind="term")
        with self.nothing("withdrawn-raised") as cm:
            self.w(RECORDER, *off)
        self.assertRegex(str(cm.exception), r"in the same write \(attempt")
        with self.nothing(r"withdrawn-raised: .*\(o\)"):
            self.w(ME, *off)

    def test_one_that_was_there_before_bars_no_other_write(self):
        kit._attempt(self.h, "write", {"old": 1}, lambda t: t.put(
            "node", {"owner": core.DEFAULT_OWNER, "id": "u1"}, {"state": "withdrawn"}))
        self.on(RECORDER, "thesis", "u", ord=0, fields={"text": "other words"})
        self.w(ME, {"op": "node", "id": "u2", "raiser": "u", "fields": {"question": "x"}})
        with self.nothing(r"withdrawn-raised"):          # and is no leave for a second one from the same node
            self.on(ME, "withdraw_node", "u2", reason="x")


class TheUsersOwn(Base):
    """What the user wrote in the terminal no session takes back, nor one session what is another's in hand."""

    def test_no_session_undoes_what_the_terminal_wrote(self):
        for words in ("first", "second"):
            seq = doc_rows.put(ME, "conventions", "sitting", {"text": words},
                               if_seq=None if words == "first" else seq, home=self.h)["seq"]        # noqa: F821
        for who in (SITTING, OTHER):
            with self.nothing("undo-the-user-s: seq %d was written from the user's own terminal" % seq):
                core.undo(seq, who, home=self.h)
        line = self.w(ME, {"op": "row", "table": "line", "key": {"id": "l1"}, "fields": {"state": "open"}})["seq"]
        node = self.on(ME, "set", "u1", fields={"question": "the user's own"})["seq"]
        for at, who in ((line, SITTING), (line, helper("dictate")), (node, helper("dictate")), (node, RECORDER)):
            with self.subTest(who.kind), self.nothing("undo-the-user-s"):
                core.undo(at, who, home=self.h)
        back = core.undo(node, ME, home=self.h)["seq"]
        with self.nothing("undo-the-user-s"):            # the terminal's undo is the user's act too
            core.undo(back, helper("dictate"), home=self.h)
        core.undo(line, ME, home=self.h)

    def test_nor_another_session_s_intent(self):
        seq = doc_rows.intend(SITTING, "a made-up batch", home=self.h)["seq"]
        with self.nothing("undo-another-s"):
            core.undo(seq, OTHER, home=self.h)
        core.undo(seq, SITTING, home=self.h)
        self.assertEqual(self.q("SELECT count(*) FROM intent"), [(0,)])


class Rev(Base):
    def test_a_rev_only_rises_as_a_number(self):
        for low, high in ((9, 10), (99, 100), ("9", "10"), (12, 13)):
            self.on(ME, "set", "u1", fields={"rev": low, "question": f"at {low}"})
            seq = self.on(ME, "set", "u1", fields={"rev": high, "question": f"at {high}"})["seq"]
            core.undo(seq, ME, home=self.h)
            with self.subTest(low=low):
                self.assertEqual(self.q("SELECT rev, question FROM node WHERE id='u1'"), [(str(high), f"at {low}")])
        seq = self.on(ME, "set", "u1", fields={"rev": 2})["seq"]                   # lowered: the undo brings the higher back
        core.undo(seq, ME, home=self.h)
        self.assertEqual(self.q("SELECT rev FROM node WHERE id='u1'"), [("13",)])


class Rounds(Base):
    """What a kind that reads both sides writes on a round, and the one key a row has."""

    def setUp(self):
        super().setUp()
        self.w(SITTING, {"op": "row", "table": "line", "key": {"id": "l1"}, "fields": {"state": "open"}})

    def round(self, who, rid, if_seq=None, line="l1", **fields):
        return self.w(who, {"op": "row", "table": "line_round", "key": {"line": line, "id": rid}, "fields": fields,
                            **({} if if_seq is None else {"if_seq": if_seq})})["seq"]

    def seen(self, who=SITTING):
        got = rows.rows(who, "round", line="l1", home=self.h)
        return [r["id"] for r in got["rows"]], got["held"], json.dumps(got)

    def test_no_free_words_in_its_turn(self):
        seq = self.round(SITTING, "r1", state="open", body={})
        for kind in ("comparer", "reviewer"):
            for more in ({"turn": SECRET}, {"turn": None}, {"state": "open", "turn": SECRET}):
                with self.subTest(kind=kind, more=more), self.nothing("round-fields") as cm:
                    self.round(helper(kind), "r1", seq, **more)
                self.assertNotIn(SECRET, str(cm.exception))
            with self.subTest(kind=kind), self.nothing("round-fields"):
                self.round(helper(kind), "cmp-1", turn=SECRET)
        for who in (SITTING, helper("dictate"), RECORDER, ME):
            for turn in (SECRET, 5, ""):
                with self.subTest(who=who.kind, turn=turn), self.nothing("round-turn") as cm:
                    self.round(who, "r1", seq, turn=turn)
                self.assertNotIn(SECRET, str(cm.exception))
        self.assertEqual(self.seen()[:2], (["r1"], 0))
        self.assertNotIn(SECRET, self.seen()[2])

    def test_a_turn_of_the_store_and_its_own_row_land(self):
        kit._attempt(self.h, "write", {"turn": 1}, lambda t: t.put("turn", {"id": "t-made-up"}, {"kind": "draft-question"}))
        seq = self.round(SITTING, "r1", state="open", turn="t-made-up")
        self.round(SITTING, "r1", seq, turn="t-made-up", state="closed")
        for i, kind in enumerate(("comparer", "reviewer")):
            seq = self.round(helper(kind), f"cmp-{i}", state="open", body={"support": [SECRET]})
            self.round(helper(kind), f"cmp-{i}", seq, state="closed")
        self.assertEqual(self.seen()[:2], (["r1"], 2))

    def test_a_key_given_as_a_number_is_the_row_s_own(self):
        one = self.round(SITTING, "3", state="open", body={"q": "the sitting's"})
        two = self.round(helper("comparer"), 3, one, body={"q": SECRET})
        self.assertEqual(len(set(self.q("SELECT key FROM change WHERE tbl='line_round'"))), 1)
        ids, held, said = self.seen()
        self.assertEqual((ids, held), ([], 1))
        self.assertNotIn(SECRET, said)
        with self.nothing("a later write touched"):
            core.undo(one, SITTING, home=self.h)
        self.w(SITTING, {"op": "row", "table": "line", "key": {"id": 7}, "fields": {"state": "open"}})
        self.w(SITTING, {"op": "row", "table": "line_round", "key": {"line": 7, "id": True}, "fields": {}})
        self.assertEqual(self.q("SELECT key FROM change WHERE tbl IN ('line', 'line_round') ORDER BY seq DESC LIMIT 2"),
                         [('{"id":"1","line":"7","owner":"principal"}',), ('{"id":"7","owner":"principal"}',)])
        self.assertGreater(two, one)

    def test_a_number_for_an_interview_s_line_is_that_line(self):
        kit_line = Actor(kind="interview", session="s-int")
        core.attempt("write", kit_line, b"{}", lambda t: t.put("line", {"owner": core.DEFAULT_OWNER, "id": "42"},
                                                                  {"state": "open", "seq": t.seq}), home=self.h)
        for key in ("42", 42):
            with self.subTest(key=key), self.nothing("interview-line"):
                self.round(SITTING, "r1", line=key)

    def test_the_other_keys(self):
        self.w(SITTING, {"op": "owed", "id": 12, "kind": "job", "text": "made up"})
        self.w(SITTING, {"op": "close_owed", "id": 12})
        self.on(ME, "edge", "u", dst="p", kind="tradition", relation=5, fields={})
        self.on(ME, "unedge", "u", dst="p", kind="tradition", relation="5")
        self.w(SITTING, {"op": "row", "table": "case", "key": {"id": "c1"}, "fields": {}})
        rid = self.q("SELECT rid FROM node WHERE id='u'")[0][0]
        self.w(RECORDER, {"op": "row", "table": "case_node", "key": {"case": "c1", "node": "u"}, "fields": {}})
        for tbl, keys in (("owed", {'{"id":"12"}'}), ("case_node", {core._jdump(
                {"owner": core.DEFAULT_OWNER, "case": "c1", "node": rid})})):
            with self.subTest(tbl):
                self.assertEqual({k for k, in self.q("SELECT key FROM change WHERE tbl=?", tbl)}, keys)
        self.assertEqual(len(set(self.q("SELECT key FROM change WHERE tbl='edge' AND key LIKE '%tradition%'"))), 1)


class Closing(Base):
    """A report is closed by whom it is made to; by a helper that wrote it, its own alone, and with no words."""

    def report(self, who, oid):
        self.w(who, {"op": "owed", "id": oid, "kind": "report", "text": {"kind": "case", "n": 1}})

    def close(self, who, oid, **more):
        return self.w(who, {"op": "close_owed", "id": oid, **more})

    def open(self):
        return {i for i, in self.q("SELECT id FROM owed WHERE closed IS NULL")}

    def test_a_helper_closes_its_own_and_no_other(self):
        for oid in ("report-held-ab12", "report-sample-cd34"):
            self.w(SITTING, {"op": "owed", "id": oid, "kind": "report", "text": "a made-up report"})
        self.report(helper("reviewer"), "report-case-ef56")
        for kind in ("comparer", "questioner"):
            for oid in sorted(self.open()):
                for more in ({}, {"closed_to": 3}, {"closed_to": SECRET}):
                    with self.subTest(kind=kind, oid=oid), self.nothing("report-not-yours") as cm:
                        self.close(helper(kind), oid, **more)
                    self.assertNotIn(SECRET, str(cm.exception))
        with self.nothing("report-not-yours"):           # its kind, of another session
            self.close(Actor(kind="reviewer", session="s2", agent_id="h9"), "report-case-ef56")
        for to in (SECRET, "3", True, -1, 2 ** 63, [3], {"a": SECRET}, 1.5):
            with self.subTest(to=to), self.nothing("report-shape") as cm:
                self.close(helper("reviewer"), "report-case-ef56", closed_to=to)
            self.assertNotIn(SECRET, str(cm.exception))
        self.close(helper("reviewer"), "report-case-ef56", closed_to=3)
        self.assertEqual(self.open(), {"report-held-ab12", "report-sample-cd34"})

    def test_two_sessions_with_no_name_are_not_one(self):
        for n, session in enumerate(("", "unknown")):
            with self.subTest(session=session):
                self.report(Actor(kind="reviewer", session=session, agent_id="h1"), f"report-case-ab1{n}")
                with self.nothing("report-not-yours"):
                    self.close(Actor(kind="reviewer", session=session, agent_id="h9"), f"report-case-ab1{n}")

    def test_the_speaker_closes_any(self):
        self.report(helper("comparer"), "report-case-ab12")
        self.report(helper("comparer"), "report-case-cd34")
        self.close(SITTING, "report-case-ab12", closed_to="the line l1")
        self.close(ME, "report-case-cd34")
        self.assertEqual(self.open(), set())


class Shape(Base):
    def shaped(self, word, names, op, **more):
        with self.nothing(word + ": ") as cm:
            self.on(ME, op, "u", **more)
        said = str(cm.exception)
        self.assertEqual(re.search(r"\(([^()]*)\) \(attempt", said)[1], ", ".join(names))
        self.assertNotIn(SECRET, said)

    def test_an_item(self):
        b = "body."
        for kind, fields, names in (
                ("note", {}, ["body"]), ("note", {"lead": SECRET}, ["body"]), ("note", {"body": None}, ["body"]),
                ("note", {"body": SECRET}, ["body"]), ("note", {"body": [SECRET]}, ["body"]),
                ("note", {"body": {}}, [b + "body", b + "section"]), ("note", {"body": {"body": SECRET}}, [b + "section"]),
                ("note", {"body": {"section": SECRET}}, [b + "body"]),
                ("note", {"body": {"section": SECRET, "body": None}}, [b + "body"]),
                ("note", {"body": {"section": 5, "body": SECRET}}, [b + "section"]),
                ("work", {"body": {"author": SECRET}}, [b + "key"]), ("work", {"body": {"key": "k", "date": 5}}, [b + "date"]),
                ("definition", {"body": {"body": SECRET}}, [b + "word"]), ("definition", {"body": {"word": SECRET}}, ["body"]),
                ("definition", {"body": {"word": "w", "tradition": SECRET}}, ["body", b + "tradition"]),
                ("definition", {"body": {"word": "w", "tradition": {}}}, [b + "tradition.to"]),
                ("note", {"body": READING, "lead": 5}, ["lead"]), (SECRET, {"body": READING}, ["kind"])):
            with self.subTest(kind=kind, fields=fields):
                self.shaped("item-shape", names, "item", kind=kind, fields=fields)

    def test_an_item_that_stands(self):
        self.on(ME, "item", "u", kind="note", fields={"body": READING})
        self.on(ME, "item", "u", kind="note", ord=0, fields={"lead": "a lead"})
        self.shaped("item-shape", ["body"], "item", kind="note", ord=0, fields={"body": None})
        self.shaped("item-shape", ["body.section"], "item", kind="note", ord=0, fields={"body": {"body": "b"}})
        self.sound()

    def test_an_old_item_the_check_cannot_read_is_given_back(self):
        rid = self.q("SELECT rid FROM node WHERE id='u'")[0][0]
        kit._attempt(self.h, "write", {"old": 1}, lambda t: t.put(
            "item", {"node": rid, "kind": "note", "ord": 0}, {"body": '{"body": "b",  "x": 1}'}))
        self.on(ME, "item", "u", kind="note", ord=0, fields={"lead": "a lead", "body": {"x": 1, "body": "b"}})
        self.assertEqual(self.notes("u"), [("note", 0, "a lead", '{"body": "b",  "x": 1}')])
        self.shaped("item-shape", ["body.section"], "item", kind="note", ord=0, fields={"body": {"body": "c"}})

    def test_an_application(self):
        good = {"name": "a", "what": "b", "standing": "derived"}
        for k in good:
            self.shaped("application-shape", [k], "application", fields={x: SECRET for x in good if x != k})
            self.shaped("application-shape", [k], "application", fields={**good, k: None})
        for k in (*good, "link", "note"):
            self.shaped("application-shape", [k], "application", fields={**good, k: 5})
        self.on(ME, "application", "u", fields={**good, "name": "42", "note": "null"})
        for k in good:
            self.shaped("application-shape", [k], "application", ord=0, fields={k: None})
        self.on(ME, "application", "u", ord=0, fields={"what": "true", "link": None})
        self.sound()
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        node = next(q for q in transfer._graph(c)[0]["questions"] if q["id"] == "u")
        self.assertEqual(node["theses"][0]["applications"], [{**good, "name": "42", "note": "null", "what": "true"}])

    def test_a_number_the_store_cannot_hold(self):
        for more in ({"ord": 2 ** 70}, {"ord": float("inf")}):
            with self.subTest(more), self.nothing(r"number-range: [a-z ]+ \(attempt a[0-9a-f]{12}\)$"):
                self.w(ME, self.note("u", **more))
        self.assertEqual({r["state"] for r in journal.lines(home=self.h) if r["state"] != "struck"}, {"refused"})


if __name__ == "__main__":
    unittest.main()
