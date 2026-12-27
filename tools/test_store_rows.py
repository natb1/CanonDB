"""Package C10c2: `principal rows` (store/rows.py). A matrix of tables, kinds and forms over one made-up store, then the
design's cases (CODE-C-DESIGN §1). Made-up rows only; temporary PRINCIPAL_HOME; no model call.

Run: cd tools && python3 -m unittest test_store_rows"""
import contextlib
import hashlib
import io
import json
import os
import sqlite3
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as K  # noqa: E402
from store import bound, cli, core, journal, owing, paths, roles, rows  # noqa: E402
from store.roles import Refused, StoreFail, Usage  # noqa: E402

OWNER = core.DEFAULT_OWNER
SITTING, COMPARER, AI_WORK = K.actor("sitting"), K.actor("comparer"), K.actor("ai-work")
#: who writes the matrix's four rows of each table, by the word its id opens with
MAKERS = {"mine": SITTING, "both": COMPARER, "ai": AI_WORK, "imp": K.IMPORTER}
SEALED = "quillwort sealed words"
LINE_BODY = "bogbean words of a line"
PRIOR_Q = "sundew question of a prior"

#: what the asker's reads let it see of the four, by the writer rule alone
USER_SEES, ALL_SEE, AI_SEES = {"mine", "imp"}, {"mine", "both", "ai", "imp"}, {"ai"}
SEES = {**{k: USER_SEES for k in ("sitting", "anticipate", "dictate", "consult")},
        **{k: ALL_SEE for k in ("comparer", "reviewer", "bootstrap", "principal")}, "ai-work": AI_SEES, "interview": set()}
TWO = {"sitting", "principal"}
P = ["p%012x" % n for n in range(9)]                     # proposals' ids, of the one shape


class _Prop:
    @staticmethod
    def format(maker):
        return P[list(MAKERS).index(maker)]


CASES = {"sitting", "anticipate", "dictate", "consult", "bootstrap", "comparer", "reviewer", "principal"}
WHO = {"page": TWO, "doc": TWO, "seal": TWO, "case": CASES, "round": CASES,
       "intent": {"sitting", "anticipate", "dictate", "bootstrap", "ai-work", "principal"},
       "proposal": {"sitting", "dictate", "comparer", "reviewer", "bootstrap", "principal"}}
#: {table: (its key column in the output, the id of the row a maker made)}
IDS = {"page": ("name", "{}-page"), "doc": ("id", "progress/{}"), "case": ("id", "{}-case"), "seal": ("id", "{}-seal"),
       "intent": ("id", "{}-intent"), "proposal": ("id", _Prop), "round": ("id", "{}-round")}


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.n = 0

    def put(self, apply, actor=SITTING):
        self.n += 1
        return core.attempt("write", actor, json.dumps({"test": self.n}).encode(), apply, home=self.h)["seq"]

    def row(self, tbl, key, vals, actor=SITTING, seq=True):
        return self.put(lambda t: t.put(tbl, key, {**vals, **({"seq": t.seq} if seq else {})}), actor)

    def owned(self, tbl, key, vals, actor=SITTING):
        return self.row(tbl, {"owner": OWNER, **key}, vals, actor)

    def seal(self, sid, actor=SITTING, kind="reader", question="a question on the shed", opened=False, **meta):
        self.n += 1
        at = f"2026-01-01T00:00:{self.n:02d}Z"

        def apply(t):
            t.put("seal", {"id": sid}, {"body": SEALED, "sha256": hashlib.sha256(SEALED.encode()).hexdigest(), "sealed_at": at})
            t.put("turn", {"id": "t-" + sid}, {"kind": "seal", "question_sha": bound.put_text(t, question), "seq": t.seq,
                                               "session": actor.session, "meta": {"seal": sid, "kind": kind, **meta}})
        self.put(apply, actor)
        if opened:
            self.row("seal", {"id": sid}, {"answer": "yes", "opened_at": "2026-01-02T00:00:00Z"}, seq=False)

    def case(self, cid, seal=None, actor=SITTING, **kw):
        self.owned("case", {"id": cid}, {"seal": seal, "situation": "a made-up situation", "verdict": "go", "reason": "since",
                                         "voice": "user", **kw}, actor)

    def grade(self, cid, seal, target="user", grade="agrees", actor=SITTING):
        def apply(t):
            pid = t.c.execute("SELECT coalesce(max(id), 0) + 1 FROM prediction").fetchone()[0]
            t.put("prediction", {"id": pid}, {"owner": OWNER, "case": cid, "target": target, "seal": seal, "verdict_ok": 1,
                                              "context": json.dumps({"grade": grade})})
        self.put(apply, actor)

    def node(self, nid, side):
        self.owned("node", {"id": nid}, {"side": side})
        return self.q("SELECT rid FROM node WHERE id=?", nid)[0][0]

    def line(self, lid, actor=SITTING, **kw):
        self.owned("line", {"id": lid}, {"state": "open", "body": {"text": LINE_BODY}, **kw}, actor)

    def round(self, lid, rid, actor=SITTING, body="made-up words", **kw):
        self.owned("line_round", {"line": lid, "id": rid}, {"state": "open", "body": {"text": body}, **kw}, actor)

    def q(self, sql, *a):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def ask(self, table, *id, who=SITTING, **kw):
        out = rows.rows(who if not isinstance(who, str) else K.actor(who), table, *id, **kw)
        self.assertNotIn("quillwort", json.dumps(out))
        self.assertNotIn("bogbean", json.dumps(out))
        self.assertNotIn("sundew", json.dumps(out))
        return out

    def ids(self, table, who=SITTING, key="id", **kw):
        out = self.ask(table, who=who, **kw)
        return [r[key] for r in out["rows"]], out["held"]

    def no_row(self, *a, who=SITTING, **kw):
        with self.assertRaises(Refused) as e:
            self.ask(*a, who=who, **kw)
        self.assertEqual((str(e.exception), e.exception.code), (rows.NO_ROW, 4))


class T1Matrix(Base):
    """One row of each table by each of four makers: who may be shown which."""

    def setUp(self):
        super().setUp()
        self.node("alpha", "user"), self.node("beta", "user")
        self.line("L1")
        for name, by in MAKERS.items():
            self.owned("page_doc", {"name": name + "-page"}, {"body": '{"a":1}', "rev": 3}, by)
            self.owned("doc", {"kind": "progress", "id": name}, {"body": '{"b":2}', "rev": 1}, by)
            self.owned("doc", {"kind": "line-local", "id": name}, {"body": '{"c":3}', "rev": 1}, by)
            self.seal(name + "-seal", by)
            self.case(name + "-case", name + "-seal", by)
            self.row("intent", {"id": name + "-intent"}, {"session": "s1", "what": "write " + name}, by)
            self.row("proposal", {"id": _Prop.format(name)}, {"a": "alpha", "b": "beta", "op": "move", "detail": {"w": name}}, by)
            self.round("L1", name + "-round", by)

    def forms(self, table, who):
        """(the makers listed, held) by default, by --all; the makers whose row the ID form gives."""
        key, name = IDS[table]
        line = {"line": "L1"} if table == "round" else {}
        by = {name.format(m).split("/")[-1]: m for m in MAKERS}
        out = []
        for every in (False, True):
            got, held = self.ids(table, who, key, all=every, **line)
            out.append(({by[i] for i in got}, held))
            self.assertEqual(len(got), len(set(got)))
        one = set()
        for m in MAKERS:
            try:
                r = self.ask(table, name.format(m), who=who, **line)["row"]
                self.assertEqual(r[key], name.format(m).split("/")[-1])
                one.add(m)
            except Refused as e:
                self.assertEqual(str(e), rows.NO_ROW)
        return (*out, one)

    def test_every_table_kind_and_form(self):
        extra = {"doc": 4}                               # the line-local rows, counted for everyone and never listed
        unowed = {"seal": {"imp"}, "case": {"imp"}, "intent": {"imp"}}
        seen = 0
        for table, may in WHO.items():
            for who in roles.KINDS:
                with self.subTest(table=table, who=who):
                    if who not in may:
                        for a in ((), (IDS[table][1].format("mine"),)):
                            for every in (False, True):
                                if table == "round" and who == "interview":
                                    continue             # its own lines: T5
                                with self.assertRaises(Refused):
                                    self.ask(table, *a, who=who, all=every, **({"line": "L1"} if table == "round" else {}))
                        continue
                    see = ALL_SEE if table == "proposal" else SEES[who]
                    owed = ALL_SEE - unowed.get(table, set())
                    x = extra.get(table, 0)
                    self.assertEqual(self.forms(table, who), (
                        (see & owed, len(owed - see) + x), (see, len(ALL_SEE - see) + x), see))
                    seen += 1
        self.assertEqual(seen, sum(map(len, WHO.values())))

    def test_every_form_goes_through_shown(self):
        """`shown` said False: nothing of any table but `proposal` for a kind that reads no AI side."""
        with mock.patch.object(rows, "shown", lambda actor, kinds: False):
            for table, may in WHO.items():
                for who in may:
                    if table == "proposal" and who in ("sitting", "dictate"):
                        continue
                    with self.subTest(table=table, who=who):
                        a, b, one = self.forms(table, who)
                        self.assertEqual((a[0], b[0], one), (set(), set(), set()))

    def test_change_is_read_once(self):
        """`change` has no index by key: one read of it for the command's rows, however many, and one more for a line's
        rounds: who opened the line."""
        real, seen = core.open_store, []

        def opened(*a, **kw):
            c = real(*a, **kw)
            c.set_trace_callback(lambda s: seen.append(s) if "FROM change" in s else None)
            return c
        with mock.patch.object(core, "open_store", opened):
            for table in WHO:
                for a in ({}, {"all": True}, {"id": IDS[table][1].format("mine")}):
                    seen.clear()
                    self.ask(table, **a, **({"line": "L1"} if table == "round" else {}))
                    self.assertEqual(len(seen), 2 if table == "round" else 1, (table, a))

    def test_nothing_is_written(self):
        def state():
            return self.q("SELECT count(*), max(seq) FROM txn"), self.q("SELECT count(*) FROM log"), \
                len([r for r in journal.journal(self.h).read() if r])
        was = state()
        for table in WHO:
            self.ask(table, **({"line": "L1"} if table == "round" else {}))
        self.assertEqual(state(), was)

    def test_the_columns(self):
        def keys(table, *a, who=SITTING, **kw):
            out = self.ask(table, *a, who=who, **kw)
            return set(out["row"] if a else out["rows"][0])
        two = [("page", "mine-page", {}, {"name", "rev", "seq", "characters"}, {"body"}),
               ("doc", "progress/mine", {}, {"kind", "id", "rev", "seq"}, {"body"}),
               ("case", "mine-case", {}, {"id", "source", "state", "seq", "seal", "seal_state", "grades"},
                {"situation", "verdict", "reason", "voice", "said_at", "nodes"}),
               ("seal", "mine-seal", {}, {"id", "drawer", "sealed_at", "state", "case"}, {"question"}),
               ("intent", "mine-intent", {}, {"id", "session", "what", "done", "seq", "left"}, set()),
               ("round", "mine-round", {"line": "L1"}, {"line", "id", "state", "turn", "seq"}, {"body"})]
        for table, i, kw, cols, more in two:
            with self.subTest(table=table):
                self.assertEqual((keys(table, **kw), keys(table, i, **kw)), (cols, cols | more))
        cols = {"id", "op", "trigger", "state", "by", "a", "b", "seq"}
        self.assertEqual((keys("proposal"), keys("proposal", P[0])), (cols, cols))
        self.assertEqual((keys("proposal", who=COMPARER), keys("proposal", P[0], who=COMPARER)),
                         (cols, cols | {"anchor", "detail"}))
        out = self.ask("page", "mine-page")
        self.assertEqual(out, {"ok": True, "table": "page", "row": {
            "name": "mine-page", "rev": 3, "characters": 7, "body": {"a": 1}, "seq": out["row"]["seq"]}})
        self.assertEqual(self.ask("round", "mine-round", line="L1")["row"]["body"], {"text": "made-up words"})
        self.assertEqual(self.ask("seal", "mine-seal")["row"]["question"], "a question on the shed")


class T2Rule(Base):
    def shown(self, who, *kinds):
        return rows.shown(K.actor(who), set(kinds))

    def test_shown(self):
        for k in ("import", "carry", "principal", "sitting", "recorder", "coordinator"):
            self.assertTrue(self.shown("sitting", k), k)
        for k in ("comparer", "ai-work", "ai-recorder", "answerer", "bootstrap", "interview", None, "no such kind"):
            self.assertFalse(self.shown("sitting", k), k)
        for who in roles.KINDS:                          # an interview reads no side: its rows are not everyone's
            self.assertEqual(self.shown(who, "interview"), who in ("interview", "dictate", "principal"), who)
        self.assertFalse(self.shown("sitting", "sitting", "comparer"))     # each of its writers
        self.assertFalse(self.shown("ai-work", "import"))
        self.assertFalse(self.shown("ai-work", "principal"))
        self.assertFalse(self.shown("ai-work", "carry"))  # it reads no side itself, and what it brings is the user's
        self.assertTrue(self.shown("ai-work", "ai-work", "coordinator"))
        self.assertTrue(self.shown("principal", "comparer"))
        for k in ((), (None,), ("sitting", None)):                         # no known writer: nobody's
            self.assertFalse(self.shown("principal", *k), k)

    def test_mixed_writers(self):
        self.owned("page_doc", {"name": "p"}, {"body": "x"})
        self.assertEqual(self.ids("page", key="name"), (["p"], 0))
        self.owned("page_doc", {"name": "p"}, {"rev": 1}, COMPARER)
        self.assertEqual(self.ids("page", key="name"), ([], 1))
        self.owned("page_doc", {"name": "p"}, {"rev": 2})                  # the last writer does not clear it
        self.assertEqual(self.ids("page", key="name"), ([], 1))
        self.no_row("page", "p")
        self.assertEqual(self.ids("page", "principal", key="name"), (["p"], 0))

    def test_a_row_with_no_known_writer(self):
        self.owned("page_doc", {"name": "p"}, {"body": "x"}, roles.Actor(kind="sitting", session="s1"))
        c = sqlite3.connect(paths.db(self.h))
        c.execute("INSERT INTO page_doc(owner, name, body) VALUES(?, 'raw', 'x')", (OWNER,))
        c.execute("UPDATE txn SET actor=NULL WHERE seq=(SELECT seq FROM page_doc WHERE name='p')")
        c.commit()
        c.close()
        for who in ("sitting", "principal"):
            self.assertEqual(self.ids("page", who), ([], 2))
            self.no_row("page", "raw", who=who)

    def test_a_change_with_half_a_key_fails_loudly(self):
        self.owned("doc", {"kind": "smoke", "id": "main"}, {"body": "{}"})
        c = sqlite3.connect(paths.db(self.h))
        c.execute("INSERT INTO change(seq, n, tbl, key, op) VALUES(9999, 1, 'doc', '{\"kind\":\"smoke\"}', 'upd')")
        c.commit()
        c.close()
        with self.assertRaises(StoreFail) as e:
            self.ask("doc")
        self.assertEqual(e.exception.code, 2)

    def test_withheld_and_unknown_are_one_answer(self):
        """The same words and exit from the command itself."""
        self.line("L1")
        self.owned("page_doc", {"name": "w"}, {"body": "x"}, COMPARER)
        self.owned("doc", {"kind": "smoke", "id": "w"}, {"body": "x"}, COMPARER)
        self.seal("w", COMPARER), self.case("w", None, COMPARER), self.round("L1", "w", COMPARER)
        self.row("intent", {"id": "w"}, {"session": "s1", "what": "x"}, AI_WORK)
        self.row("proposal", {"id": "w"}, {"a": "nowhere"}, COMPARER)

        def run(*argv):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                    mock.patch.object(roles, "resolve_actor", lambda *a, **k: SITTING):
                code = cli.main(["rows", *argv])
            return code, out.getvalue(), err.getvalue()
        for table in WHO:
            pre = "smoke/" if table == "doc" else ""
            more = ("--line", "L1") if table == "round" else ()
            held, unknown = run(table, pre + "w", *more), run(table, pre + "x", *more)
            self.assertEqual(held, unknown, table)
            self.assertEqual(held[0], 4, table)
            self.assertIn(rows.NO_ROW, held[1])
        self.assertEqual(run("round", "w", "--line", "L9"), run("round", "w", "--line", "L1"))
        self.assertEqual(run("doc", "noslash")[0], 4)

    def test_forms_not_taken(self):
        for a, kw in ((("lines",), {}), (("line",), {}), (("case",), {"line": "L1"}), (("round",), {}), (("round", "r1"), {})):
            with self.assertRaises(Usage):
                self.ask(*a, **kw)
        for who in ("grader", "recorder"):
            with self.assertRaises(Refused):
                self.ask("case", who=who)
        with self.assertRaises(Refused):
            rows.rows(roles.Actor(kind=None, session="s1"), "case")
        with self.assertRaises(Refused) as e:            # an unknown line is said, not told as one with no rounds
            self.ask("round", line="L9")
        self.assertEqual(str(e.exception), rows.NO_LINE)


class T3Docs(Base):
    def test_the_kinds_listed(self):
        kinds = ["conventions", "progress", "reach", "smoke", "board", "inhand", "line-override", "line-rev"]
        for k in kinds + ["line-local", "answer", "rows", "a-new-kind"]:
            self.owned("doc", {"kind": k, "id": "a/b"}, {"body": "{}"})
        for who in ("sitting", "principal"):
            out = self.ask("doc", who=who, all=True)
            self.assertEqual(([r["kind"] for r in out["rows"]], out["held"]), (sorted(kinds), 4))
            self.assertNotIn("line-local", json.dumps(out))
            self.assertEqual(self.ask("doc", "reach/a/b", who=who)["row"]["body"], {})
            self.no_row("doc", "line-local/a/b", who=who)

    def test_a_body_that_is_not_json_or_would_lose_a_word(self):
        for name, body in (("t", "plain words"), ("n", "12"), ("d", '{"a": 1, "a": 2}'), ("e", '[{"a": 1}]')):
            self.owned("page_doc", {"name": name}, {"body": body})
        self.assertEqual([self.ask("page", n)["row"]["body"] for n in "tnde"],
                         ["plain words", "12", '{"a": 1, "a": 2}', [{"a": 1}]])


class T4SealsAndCases(Base):
    def test_seal_states_and_owing(self):
        self.seal("s-sealed", kind="speaker")
        self.seal("s-opened", opened=True)
        self.seal("s-given", given_up="2026-01-03")
        self.seal("s-done", opened=True)
        self.seal("s-prior", kind="prior", question=PRIOR_Q)
        self.case("c-done", "s-done")
        self.grade("c-done", "s-done")
        self.case("c-open", "s-opened")
        out = self.ask("seal")
        self.assertEqual([(r["id"], r["drawer"], r["state"], r["case"]) for r in out["rows"]],
                         [("s-sealed", "speaker", "sealed", None), ("s-opened", "reader", "opened", "c-open")])
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        self.assertEqual([(r["id"], r["state"], r["case"]) for r in out["rows"]],
                         [(s["id"], s["state"], s["case"]) for s in owing.seals(c)])
        self.assertEqual([(r["id"], r["state"], r["case"]) for r in self.ask("seal", all=True)["rows"]],
                         [("s-sealed", "sealed", None), ("s-opened", "opened", "c-open"), ("s-given", "given up", None),
                          ("s-done", "opened", "c-done"), ("s-prior", "sealed", None)])

    def test_a_prior_is_id_and_state(self):
        self.seal("s-prior", kind="prior", question=PRIOR_Q)
        for who in ("sitting", "principal"):
            self.assertEqual(self.ask("seal", "s-prior", who=who)["row"], {"id": "s-prior", "drawer": "prior", "state": "sealed"})
        self.row("seal", {"id": "bare"}, {"body": SEALED, "sha256": "0", "sealed_at": "2026"}, seq=False)   # no turn: whose, unknown
        self.assertEqual(self.ask("seal", "bare")["row"], {"id": "bare", "drawer": None, "state": "sealed"})

    def test_a_reworded_question(self):
        self.seal("s1", question="when is the shed painted", opened=True)
        self.seal("s2", question="when does the shed get its paint", opened=True)
        self.case("c1", "s1")
        self.assertEqual([(r["id"], r["case"]) for r in self.ask("seal")["rows"]], [("s1", "c1"), ("s2", None)])
        self.grade("c1", "s1")
        self.assertEqual([(r["id"], r["case"]) for r in self.ask("seal")["rows"]], [("s2", None)])

    def test_a_seal_whose_turn_or_row_another_wrote(self):
        self.seal("s1"), self.seal("s2"), self.seal("s3")
        self.row("turn", {"id": "t-s1"}, {"kept": 0}, COMPARER, seq=False)
        self.row("seal", {"id": "s2"}, {"answer": "yes", "opened_at": "2026"}, COMPARER, seq=False)
        self.assertEqual(self.ids("seal", all=True), (["s3"], 2))

    def test_a_case_and_its_seal_withheld_apart(self):
        """What a shown row draws on another is judged by that other's writers, and never told as if it were not there."""
        self.seal("hid", COMPARER), self.case("c1", "hid")
        self.assertEqual(self.ask("case")["rows"][0]["seal_state"], "withheld")
        self.assertEqual(self.ask("case", who=COMPARER)["rows"][0]["seal_state"], "sealed")
        self.seal("s1"), self.case("c2", "s1", COMPARER)
        self.assertEqual(self.ask("seal")["rows"][0]["case"], "withheld")
        self.assertEqual(self.ask("seal", who="principal", all=True)["rows"][1]["case"], "c2")
        self.case("c3", "gone")
        self.assertIsNone(self.ask("case", "c3")["row"]["seal_state"])

    def test_default_cases_are_the_owing(self):
        self.seal("s1"), self.case("c1", "s1")
        self.case("c-bare"), self.case("c-leak", "s1", state="leak")
        self.assertEqual(self.ids("case"), (["c1"], 0))
        self.assertEqual(self.ids("case", all=True), (["c1", "c-bare", "c-leak"], 0))

    def test_grades_by_target(self):
        self.seal("s1", opened=True), self.seal("p1", kind="prior", question=PRIOR_Q, opened=True), self.case("c1", "s1")
        self.grade("c1", "s1", grade="verdict only")
        self.grade("c1", "p1", target="prior", grade="diverges")
        mine = {"seal": "s1", "target": "user", "grade": "verdict only"}
        for who in ("sitting", "dictate", "consult"):
            for r in (self.ask("case", "c1", who=who)["row"], self.ask("case", all=True, who=who)["rows"][0]):
                self.assertEqual((r["grades"], r["grades_held"]), ([mine], 1))
                self.assertNotIn("diverges", json.dumps(r))
        r = self.ask("case", "c1", who=COMPARER)["row"]
        self.assertEqual(r["grades"], [mine, {"seal": "p1", "target": "prior", "grade": "diverges"}])
        self.assertNotIn("grades_held", r)
        self.grade("c1", "s1", actor=COMPARER)
        self.assertEqual(self.ask("case", "c1")["row"]["grades_held"], 2)

    def test_nodes(self):
        self.case("c1")
        for nid, side, by in (("alpha", "user", SITTING), ("trad", "tradition", SITTING), ("ai-one", "ai", SITTING),
                              ("beta", "user", COMPARER)):
            self.owned("case_node", {"case": "c1", "node": self.node(nid, side)}, {"thesis": 2}, by)
        r = self.ask("case", "c1")["row"]
        self.assertEqual((r["nodes"], r["nodes_held"]), ([{"node": "alpha", "thesis": 2}, {"node": "trad", "thesis": 2}], 2))
        self.assertNotIn("ai-one", json.dumps(r))
        r = self.ask("case", "c1", who=COMPARER)["row"]
        self.assertEqual((len(r["nodes"]), "nodes_held" in r), (4, False))


class T5Rounds(Base):
    def test_by_who_changed_the_body(self):
        self.line("L1")
        self.round("L1", "r1"), self.round("L1", "r2", COMPARER)
        self.owned("line_round", {"line": "L1", "id": "r1"}, {"state": "leak"}, COMPARER)      # a verdict's mirror
        out = self.ask("round", line="L1")
        self.assertEqual(([(r["id"], r["state"]) for r in out["rows"]], out["held"]), ([("r1", "leak")], 1))
        self.owned("line_round", {"line": "L1", "id": "r1"}, {"body": {"text": "other words"}}, COMPARER)
        self.assertEqual(self.ids("round", line="L1"), ([], 2))
        self.owned("line_round", {"line": "L1", "id": "r2"}, {"state": "leak"})                # and none by its state
        self.assertEqual(self.ids("round", line="L1"), ([], 2))

    def test_order_and_closed_ones(self):
        self.line("L1", state="closed"), self.line("L2")
        for n in (10, 2, 1):
            self.round("L1", f"r{n}", state="closed")
        self.round("L2", "r1", body="of another line")
        self.assertEqual(self.ids("round", line="L1"), (["r1", "r2", "r10"], 0))
        self.assertEqual(self.ask("round", "r1", line="L2")["row"]["body"], {"text": "of another line"})

    def test_an_interview_and_its_own(self):
        me = K.actor("interview", "s7")
        self.assertEqual(self.ask("round", who=me)["rows"], [])
        self.line("mine", me, state="closed"), self.line("theirs", K.actor("interview", "s8"), state="closed")
        self.line("sat", K.actor("sitting", "s7"))
        self.round("mine", "r1", me, state="closed"), self.round("mine", "r2", me, state="closed")
        self.round("theirs", "r1", K.actor("interview", "s8")), self.round("sat", "r1", K.actor("sitting", "s7"))
        self.assertEqual(self.ids("round", me), (["r1", "r2"], 0))
        self.assertEqual(self.ids("round", me, line="mine"), (["r1", "r2"], 0))
        self.assertEqual(self.ask("round", "r2", who=me)["row"]["line"], "mine")
        said = set()
        for line in ("theirs", "sat", "nowhere"):
            with self.assertRaises(Refused) as e:
                self.ask("round", who=me, line=line)
            said.add(str(e.exception))
            self.no_row("round", "r1", who=me, line=line)
        self.assertEqual(said, {rows.NO_LINE})
        for table in set(WHO) - {"round"}:
            with self.assertRaises(Refused):
                self.ask(table, who=me)
        self.assertEqual(self.ids("round", "dictate", line="mine"), (["r1", "r2"], 0))         # the comparing run
        for who in CASES - {"dictate", "principal"}:     # to every other kind the line is not there, by any session
            for a in (SITTING.session, "s7"):
                with self.subTest(who=who, session=a):
                    with self.assertRaises(Refused) as e:
                        self.ask("round", who=K.actor(who, a), line="mine")
                    self.assertEqual(str(e.exception), rows.NO_LINE)
                    self.no_row("round", "r1", who=K.actor(who, a), line="mine")
        self.assertEqual(self.ids("round", "principal", line="mine"), (["r1", "r2"], 0))
        self.assertEqual(self.ids("round", line="sat"), (["r1"], 0))

    def test_nobody_writes_on_an_interview_s_line(self):
        me = K.actor("interview", "s7")
        self.line("mine", me, state="closed")
        self.round("mine", "r1", me), self.line("sat"), self.round("sat", "r1")
        seq = {t: self.q(f"SELECT seq FROM {t} WHERE {c}='mine'")[0][0] for t, c in (("line", "id"), ("line_round", "line"))}
        was = [self.q(f"SELECT * FROM {t} ORDER BY 1, 2, 3") for t in ("line", "line_round", "txn")]
        ops = [("line", {"id": "mine"}, {"state": "open"}), ("line_round", {"line": "mine", "id": "r1"}, {"body": "{}"}),
               ("line_round", {"line": "mine", "id": "r2"}, {"body": "{}"})]
        for who in (SITTING, K.actor("sitting", "s7"), K.actor("dictate"), K.actor("anticipate"), COMPARER,
                    K.actor("recorder"), K.actor("principal")):
            for tbl, key, vals in ops:
                if not roles.may_write(who, tbl):
                    continue
                with self.subTest(who=who.kind, key=key), self.assertRaisesRegex(Refused, "^interview-line"):
                    core.write([{"op": "row", "table": tbl, "key": key, "if_seq": seq[tbl], "fields": vals}], who, home=self.h)
        with self.assertRaisesRegex(Refused, "^interview-line"):         # nor by any other command's way to the row
            self.round("mine", "r2", SITTING)
        with self.assertRaisesRegex(Refused, "^interview-line"):
            core.undo(seq["line_round"], SITTING, home=self.h)
        self.assertEqual([self.q(f"SELECT * FROM {t} ORDER BY 1, 2, 3") for t in ("line", "line_round", "txn")], was)
        core.write([{"op": "row", "table": "line_round", "key": {"line": "sat", "id": "r2"}, "fields": {"body": "{}"}}],
                   SITTING, home=self.h)
        self.round("mine", "r2", me)
        core.undo(seq["line_round"], K.actor("principal"), home=self.h)  # the terminal takes an admission back
        self.assertEqual(self.ids("round", me), (["r2"], 0))

    def test_an_interview_with_two_lines(self):
        me = K.actor("interview", "s7")
        for lid in ("one", "two"):
            self.line(lid, me), self.round(lid, "r1", me)
        with self.assertRaises(Refused) as e:
            self.ask("round", "r1", who=me)
        self.assertTrue(str(e.exception).startswith("round-which"))
        self.assertEqual(self.ask("round", "r1", who=me, line="two")["row"]["line"], "two")

    def test_no_known_session_has_no_line(self):
        lost = K.actor("interview", "unknown")
        self.line("L1", lost), self.round("L1", "r1", lost)
        self.assertEqual(self.ids("round", lost), ([], 0))


class T6Intents(Base):
    def setUp(self):
        super().setUp()
        for iid, by, ses in (("i-mine", SITTING, "s1"), ("i-ai", AI_WORK, "s1"), ("i-left", SITTING, "s2"),
                             ("i-ai-left", AI_WORK, "s2"), ("i-done", SITTING, "s1")):
            self.row("intent", {"id": iid}, {"session": ses, "what": "quill " + iid}, by)
        self.row("intent", {"id": "i-old"}, {"session": "s2", "what": "quill i-old", "done_seq": 1})
        self.row("intent", {"id": "i-done"}, {"done_seq": 1})

    def test_a_sitting(self):
        out = self.ask("intent")
        self.assertEqual([(r["id"], r["left"], r["done"]) for r in out["rows"]],
                         [("i-mine", False, False), ("i-left", True, False)])
        self.assertEqual((out["held"], out["held_ids"]), (2, ["i-ai", "i-ai-left"]))
        self.assertNotIn("quill i-ai", json.dumps(out))
        out = self.ask("intent", all=True)
        self.assertEqual({r["id"]: (r["left"], r["done"]) for r in out["rows"]},
                         {"i-mine": (False, False), "i-left": (True, False), "i-done": (False, True), "i-old": (False, True)})
        self.no_row("intent", "i-ai")

    def test_the_others_see_their_session(self):
        out = self.ask("intent", who="dictate")
        self.assertEqual(([r["id"] for r in out["rows"]], out["held_ids"]), (["i-mine"], ["i-ai"]))
        out = self.ask("intent", who=AI_WORK)
        self.assertEqual(([r["id"] for r in out["rows"]], out["held_ids"]), (["i-ai"], ["i-mine"]))
        self.assertEqual(self.ids("intent", AI_WORK, all=True), (["i-ai", "i-ai-left"], 4))

    def test_held_ids_is_of_intents_alone(self):
        self.assertNotIn("held_ids", self.ask("case"))


class T8AiRoots(Base):
    """The one table outside the writer rule: the numbers of the AI's live roots, and nothing else of them."""

    def setUp(self):
        super().setUp()
        self.one, self.two, gone = (self.node(n, "ai") for n in ("sorrel-one", "sorrel-two", "sorrel-gone"))
        low, user = self.node("sorrel-low", "ai"), self.node("alpha", "user")
        for rid, more in ((self.one, {}), (self.two, {}), (gone, {"state": "withdrawn"}), (user, {})):
            self.row("node", {"rid": rid}, {"root": 1, "question": "sorrel words", "project": "sorrel-p", **more}, AI_WORK)
        self.row("node", {"rid": low}, {"kind": "root", "root": 0}, AI_WORK)      # by the column, never by the kind

    def test_the_numbers_alone(self):
        for who in ("sitting", "principal"):
            self.assertEqual(self.ask("ai-root", who=who),
                             {"ok": True, "table": "ai-root", "rows": [{"rid": self.one}, {"rid": self.two}], "held": 0})

    def test_who(self):
        for who in roles.KINDS:
            if who not in TWO:
                with self.subTest(who=who), self.assertRaises(Refused) as e:
                    self.ask("ai-root", who=who)
                self.assertNotIn("sorrel", str(e.exception))

    def test_no_other_form(self):
        for a, kw in (((str(self.one),), {}), (("",), {}), ((), {"line": "L1"}), ((), {"all": True})):
            with self.subTest(a=a, kw=kw), self.assertRaises(Usage):
                self.ask("ai-root", *a, **kw)


class T7Proposals(Base):
    def setUp(self):
        super().setUp()
        for nid, side in (("alpha", "user"), ("trad", "tradition"), ("ai-one", "ai")):
            self.node(nid, side)
        self.owned("alias", {"old": "alpha-old"}, {"new": "alpha"})
        self.owned("alias", {"old": "ai-old"}, {"new": "ai-one"})

    def prop(self, pid, a="alpha", b="trad", **kw):
        self.row("proposal", {"id": pid}, {"a": a, "b": b, "by": "comparer", "anchor": "sorrel words",
                                           "detail": {"why": "sorrel reason"}, **kw}, COMPARER)

    def test_both_ends_on_the_users_side(self):
        self.prop(P[1]), self.prop(P[2], b="ai-one"), self.prop(P[3], a="ai-one", b="alpha"), self.prop(P[4], b=None)
        self.prop(P[5], b="nowhere"), self.prop(P[6], a="alpha-old"), self.prop(P[7], a="ai-old")
        self.prop("sorrel words as an id"), self.prop("sorrel-said-so")
        for who in ("sitting", "dictate"):
            self.assertEqual(self.ids("proposal", who), ([P[1], P[6]], 7))
            self.assertNotIn("sorrel", json.dumps([self.ask("proposal", who=who), self.ask("proposal", P[1], who=who)]))
            for pid in (P[2], P[3], P[4], P[5], P[7], "sorrel words as an id", "sorrel-said-so", "p000000000001x"):
                self.no_row("proposal", pid, who=who)
        self.assertEqual(self.ids("proposal", COMPARER)[1], 0)
        self.assertEqual(self.ask("proposal", P[2], who=COMPARER)["row"]["detail"], {"why": "sorrel reason"})

    def test_free_words(self):
        free = {k: "sorrel says so" for k in ("op", "trigger", "state", "by")}
        self.prop(P[1], **free)
        r = self.ask("proposal", P[1])["row"]
        self.assertEqual({k: r[k] for k in free}, dict.fromkeys(free, "-"))
        r = self.ask("proposal", P[1], who=COMPARER)["row"]
        self.assertEqual({k: r[k] for k in free}, free)
        self.prop(P[2], op="add_above", trigger="Written-twice", state="open")
        r = self.ask("proposal", P[2])["row"]
        self.assertEqual([r[k] for k in ("op", "trigger", "state", "by")], ["add above", "written twice", "open", "comparer"])
        self.prop(P[3], trigger="7"), self.prop(P[4], trigger="8")
        self.assertEqual([self.ask("proposal", p)["row"]["trigger"] for p in (P[3], P[4])], ["7", "-"])
        self.assertIsNone(self.ask("proposal", P[3])["row"]["op"])

    def test_an_id_is_the_store_s_to_shape(self):
        def put(pid, state="open", **kw):
            return core.write([{"op": "row", "table": "proposal", "key": {"id": pid}, "fields": {"state": state}, **kw}],
                              COMPARER, home=self.h)
        for bad in ("sorrel-said-so", "sorrel", "p1", "p00000000000G", "p0000000000001", P[1] + "\n", "P00000000000a", 7):
            with self.subTest(bad), self.assertRaisesRegex(Refused, "^proposal-id") as e:
                put(bad)
            self.assertNotIn("sorrel", str(e.exception))
        seq = put(P[1])["seq"]
        put(P[1], "made", if_seq=seq)
        self.prop("of-before", state="open")             # one that stands is moved on, whatever its id
        put("of-before", "refused", if_seq=self.q("SELECT seq FROM proposal WHERE id='of-before'")[0][0])
        self.assertEqual(self.q("SELECT id, state FROM proposal ORDER BY id"), [("of-before", "refused"), (P[1], "made")])


if __name__ == "__main__":
    unittest.main()
