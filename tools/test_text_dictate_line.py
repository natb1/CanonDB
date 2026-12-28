"""skills/dictate/store-line.md: its command lines and example rows, taken out of the text, filled and run as kind
`dictate` over a made-up store; and the sentences of it that carry a rule. No model is called: a dictated question is
judged by none."""

import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unittest

import store_testkit as K
import test_text_store as S
from store import ask, cli, core, paths, transfer
from store.roles import Refused

PATH = "skills/dictate/store-line.md"
FILE = os.path.join(S.ROOT, PATH)
T = "2030-01-02T03:04:05Z"


def text():
    with open(FILE, encoding="utf-8") as fh:
        return fh.read()


def flat(s):
    return " ".join(s.split())


def section(said, head):
    """The words under a head, to the next one."""
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(head), said, re.M | re.S)
    if m is None:
        raise AssertionError("no head %r" % head)
    return m[1]


def shown(said, head, holds):
    """The one JSON example under a head that holds the words `holds`, as it stands."""
    got = [b for b in ("\n".join(b.lines) for b in S.pieces(section(said, head))[0]) if b[:1] == "{" and holds in b]
    if len(got) != 1:
        raise AssertionError("%d examples with %r under %r" % (len(got), holds, head))
    return got[0]


def lines_of(said, head):
    """The `principal` lines in blocks under a head."""
    return [b.lines[0] for b in S.pieces(section(said, head))[0] if b.lines[0].startswith("principal ")]


def filled(s, **names):
    """The text with its placeholders filled, whole words only."""
    return s if not names else re.sub(r"\b(%s)\b" % "|".join(names), lambda m: str(names[m[0]]), s)


class Base(unittest.TestCase):
    def setUp(self):
        self.h = K.home(self)
        self.r = K.seed(self.h)
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        self.scratch = os.path.join(root, "made-up", "scratchpad")
        os.makedirs(self.scratch)
        self.n = 0
        self.said = text()

    def file(self, body):
        self.n += 1
        p = os.path.join(self.scratch, "f%d.json" % self.n)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(body if isinstance(body, str) else json.dumps(body))
        return p

    def run_(self, line, kind="dictate", code=0, **names):
        """One line of the text, filled and run: what it printed, or at another code what it said."""
        os.environ["PRINCIPAL_CALL"] = K.call(self.h, kind)["PRINCIPAL_CALL"]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            got = cli.main(filled(line, **names).split()[1:])
        self.assertEqual(got, code, (line, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue()) if code == 0 else out.getvalue() + err.getvalue()

    def write(self, ops, kind="dictate", code=0):
        return self.run_("principal write --from FILE", kind, code, FILE=self.file(ops))

    def q(self, sql, *a):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def node(self, nid):
        return self.run_("principal show NODE --whole", NODE=nid)["node"]

    def open(self):
        return self.open_at("beta")

    def open_at(self, node):
        """The text's own line, opened by the text's own two lines -> its id."""
        head = "A contradiction opens a line"
        doc = json.loads(filled(shown(self.said, head, '"kind"'), NODE=node, PROJECT="p1"))
        make, land = lines_of(self.said, head)
        self.run_(land, FILE=self.file(self.run_(make, FILE=self.file(doc), T=T)))
        return doc["id"]

    def round(self, line, state, body, rid=None):
        """A round by the text's own lines; the state is the one asked for."""
        new, _put, old = lines_of(self.said, "The rounds")
        given = re.sub(r"--state \w+", "--state " + state, new if rid is None else old)
        ops = self.run_(given, LINE=line, ROUND=rid, FILE=self.file(body))
        self.write(ops)
        return ops["ops"][0]["key"]["id"]


class TheLine(Base):
    def test_a_contradiction_changes_no_node(self):
        was = self.q("SELECT * FROM node"), self.q("SELECT * FROM thesis"), self.q("SELECT * FROM edge")
        lid = self.open()
        self.assertEqual((self.q("SELECT * FROM node"), self.q("SELECT * FROM thesis"), self.q("SELECT * FROM edge")), was)
        self.assertEqual(self.q("SELECT state FROM line WHERE id=?", lid), [("open",)])
        self.assertEqual(self.q("SELECT t.actor FROM line l JOIN txn t ON t.seq=l.seq WHERE l.id=?", lid), [("dictate",)])
        self.run_("principal ops lines order --shares FILE --at T", "sitting", FILE=self.file({"beta": 0.5}), T=T)   # sound

    def test_a_round_from_drafted_to_closed(self):
        """The two examples of a round's body, one laid over the other; each state the text gives is one the code takes."""
        lid = self.open()
        first = json.loads(shown(self.said, "The rounds", '"predicted"'))
        then = json.loads(shown(self.said, "The rounds", '"admission"'))
        rid = self.round(lid, "drafted", first)
        self.assertEqual(rid, "r1")
        for state, body in (("asked", {}), ("answered", then), ("closed", {})):
            self.assertEqual(self.round(lid, state, body, rid), "r1")
            self.assertEqual(self.q("SELECT state FROM line_round WHERE line=?", lid), [(state,)])
        got = self.run_("principal rows round rN --line LINE", rN="r1", LINE=lid)["row"]["body"]
        self.assertEqual(got, {**first, **then})
        self.assertEqual(self.round(lid, "open", {"parked": "a made-up thing"}), "r2")
        states = re.findall(r"^\| `(\w+)` \|", section(self.said, "The rounds"), re.M)
        from hypo import lines
        self.assertEqual(sorted(states), sorted(lines.ROUND_STATES))

    def test_a_stale_round_is_run_again(self):
        lid = self.open()
        self.round(lid, "drafted", {"question": "one"})
        _new, put, old = lines_of(self.said, "The rounds")
        ops = self.run_(old, LINE=lid, ROUND="r1", FILE=self.file({"admission": "a"}))
        self.write(self.run_(put, LINE=lid, ROUND="r1"))
        self.assertIn("STALE", self.write(ops, code=3))
        self.assertIn("at `STALE`, run it again", flat(self.said))

    def test_closing_and_ordering_are_a_sittings(self):
        lid = self.open()
        for line in ("principal ops lines close %s --sentence s --by-answer a --at %s" % (lid, T),
                     "principal ops lines order --at %s" % T):
            self.assertIn("may not read what a line says", self.run_(line, code=4))
        self.run_("principal ops lines order --shares FILE --at %s" % T, "sitting", FILE=self.file({"beta": 0.5}))
        self.assertNotRegex(self.said, r"ops lines (?:close|order)")
        self.assertIn("Closing a line, ordering the lines and grading in the record of predictions are a sitting's alone",
                      flat(self.said))

    def test_the_first_round_says_what_the_line_is_on(self):
        """This role is shown no title: without that round the next session could not tell the line."""
        self.open()
        self.assertNotIn("Letters before errands", json.dumps(self.run_("principal lines")))
        self.assertIn("4. Write its first round, state `open`", self.said)

    def test_taken_up_again_from_the_store_alone(self):
        lid = self.open()
        for state in ("closed", "answered", "asked"):
            self.round(lid, state, {"question": state})
        got = {l["id"]: l for l in self.run_("principal lines")["lines"]}
        self.assertEqual([r["state"] for r in got[lid]["rounds"]], ["answered", "asked"])
        got = self.run_("principal rows round --line LINE", LINE=lid)
        self.assertEqual([(r["id"], r["state"]) for r in got["rows"]], [("r1", "closed"), ("r2", "answered"), ("r3", "asked")])
        said = section(self.said, "Taken up again")
        for line in ("principal lines", "principal rows round --line LINE", "principal rows round rN --line LINE"):
            self.assertIn("`%s`" % line, said)
        for state in ("drafted", "asked", "answered"):
            self.assertIn("at `%s`:" % state, said)

    def test_the_user_reads_it(self):
        lid = self.open()
        self.round(lid, "asked", {"question": "one"})
        self.assertEqual(self.run_("principal rows round --line LINE", "principal", LINE=lid)["held"], 0)
        self.run_("principal rows round r1 --line LINE", "principal", LINE=lid)
        self.assertIn("owner, in the terminal: `principal rows round --line LINE`, then `principal rows round rN --line LINE`",
                      flat(section(self.said, "What the user is told")))


class TheFault(Base):
    def rows(self):
        return filled(shown(self.said, "A stated fault", '"fault"'), NODE="beta", T=T)

    def test_the_case_lands_and_mends_nothing(self):
        was = self.q("SELECT * FROM node"), self.q("SELECT * FROM thesis")
        ops = json.loads(self.rows())
        self.write(ops)
        cid = ops["ops"][0]["key"]["id"]
        self.assertEqual((self.q("SELECT * FROM node"), self.q("SELECT * FROM thesis")), was)
        self.assertEqual(self.q('SELECT source, voice, state, said_at, seal FROM "case" WHERE id=?', cid),
                         [("fault", "user", "open", T, None)])
        land, read = lines_of(self.said, "A stated fault")
        self.assertEqual(land, "principal write --from FILE")
        row = self.run_(read, CASE=cid)["row"]
        self.assertEqual(row["nodes"], [{"node": "beta", "thesis": 0}])
        self.assertEqual((row["situation"], row["verdict"], row["reason"]),
                         tuple(ops["ops"][0]["fields"][k] for k in ("situation", "verdict", "reason")))

    def test_with_no_node_the_second_row_is_left_out(self):
        ops = json.loads(self.rows())
        self.write({"ops": ops["ops"][:1]})
        self.assertIn("leave the second row out", flat(self.said))

    def test_a_sitting_writes_it_itself(self):
        self.write(self.rows(), "sitting")


class TheAsk(Base):
    HEAD = "An ask for the AI's record"

    def asked(self, lid, mark=True):
        """Steps 2 and 3 by the text's own ops -> (the number of the node, the row)."""
        n = self.node("beta")
        self.write(filled(shown(self.said, self.HEAD, '"thesis"'), NODE="beta", SEQ=n["seq"], N=1))
        if mark:
            self.write(self.mark("beta", lid))
        return n["rid"], "thesis:%d:1" % n["rid"]

    def mark(self, node, lid):
        """Step 3's op as it stands."""
        return filled(shown(self.said, self.HEAD, '"set"'), NODE=node, SEQ=self.node(node)["seq"], N=1, LINE=lid, TAB=node)

    def draft(self, lid, aim, row, **kw):
        line, = lines_of(self.said, self.HEAD)
        return self.run_(line, LINE=lid, AIM=aim, ROW=row, **kw)

    def test_approved_by_its_origin(self):
        lid = self.open()
        rid, row = self.asked(lid)
        got = self.draft(lid, "node:%d:unsettled" % rid, row)
        self.assertEqual((got["verdict"], got["origin"]), ("approved", "dictated"))
        self.assertEqual(self.q("SELECT state FROM line_round WHERE line=?", lid), [("approved",)])
        self.assertEqual(self.q("SELECT count(*) FROM turn WHERE kind='triage'"), [(0,)])

    def test_without_the_mark_it_is_refused_in_the_words_given(self):
        lid = self.open()
        rid, row = self.asked(lid, mark=False)
        words = "is not marked as a question dictated for line"
        self.assertIn(words, self.draft(lid, "node:%d:unsettled" % rid, row, code=4))
        self.assertIn("`%s`" % words, self.said)

    def test_the_mark_replaces_extra_whole(self):
        """A key that stands is given back or refused by its name; null takes one off; an entry inside a key goes unsaid."""
        n, lid = self.node("beta"), self.open()
        self.write({"ops": [{"op": "set", "node": "beta", "if_seq": n["seq"], "fields": {"extra": {
            "tab": "beta", "dictated": {"7": "L9"}, "hinge": {"question": "made up"}}}}]})
        got = self.write(self.mark("beta", lid), code=4)
        self.assertRegex(got, r"extra-dropped: .*\(hinge\)")
        self.assertIn("dictated", json.loads(self.node("beta")["extra"]))
        ops = json.loads(self.mark("beta", lid))
        ops["ops"][0]["fields"]["extra"]["hinge"] = {"question": "made up"}
        self.write(ops)
        self.assertEqual(json.loads(self.node("beta")["extra"])["dictated"], {"1": lid})       # the entry "7" is gone
        ops["ops"][0]["if_seq"] = self.node("beta")["seq"]
        ops["ops"][0]["fields"]["extra"]["dictated"] = None
        self.write(ops)
        self.assertEqual(sorted(json.loads(self.node("beta")["extra"])), ["hinge", "tab"])
        for s in ("`extra` is replaced whole, so give all that `principal show NODE --whole` prints under `extra`",
                  "is right as it stands only where `extra` holds nothing but `tab`",
                  "`extra-dropped` names a key that stands and was not given back; nothing was written. A key is taken off on "
                  "purpose by giving it as `null`",
                  "An entry left out of a key that is given is lost, and nothing says so."):
            self.assertIn(s, flat(self.said))

    def test_answered_in_a_sitting_and_placed_under_a_node_of_the_ais(self):
        """On the user's node alone the answer has nowhere to stand; the sitting's second draft stays approved."""
        lid = self.open()
        rid, row = self.asked(lid)
        first = self.draft(lid, "node:%d:unsettled" % rid, row)
        with self.assertRaises(Refused):
            ask.answer(K.actor("dictate"), first["turn"], draws=1, runner=K.Stub(), home=self.h)
        sit = K.actor("sitting")
        got = ask.answer(sit, first["turn"], draws=1, runner=K.Stub(), home=self.h)["turns"][0]["id"]
        with self.assertRaisesRegex(Refused, "no-parent"):
            core.write([{"op": "place", "turn": got}], K.actor("ai-recorder"), home=self.h)
        again = self.draft(lid, "node:%d,%d:unsettled" % (rid, self.r["ai-one"]), row, kind="sitting")
        self.assertEqual(again["verdict"], "approved")
        got = ask.answer(sit, again["turn"], draws=1, runner=K.Stub(), home=self.h)["turns"][0]["id"]
        self.assertEqual(self.q("SELECT node FROM turn WHERE id=?", got), [(self.r["ai-one"],)])

    def test_the_check_finds_nothing_new(self):
        """On a store the check passes, the rows of an ask and of a fault leave it so: the round trip of `extra` as an
        import filled it, one key added. Without one of the four the thesis is refused."""
        self.h = K.home(self)
        with open(os.path.join(S.ROOT, "tools", "fixtures", "valid.json"), encoding="utf-8") as fh:
            nid = next(q["id"] for q in json.load(fh)["questions"] if q["answerer"] == "principal")
        root = self.file([])
        transfer.import_graph(os.path.join(S.ROOT, "tools", "fixtures", "valid.json"), ai_root=root, actor=K.IMPORTER,
                              home=self.h)
        self.assertEqual(self.run_("principal check", "sitting")["errors"], 0)
        lid = self.open_at(nid)
        was = json.loads(self.node(nid)["extra"])
        op = json.loads(filled(shown(self.said, self.HEAD, '"thesis"'), NODE=nid, SEQ=self.node(nid)["seq"], N=1))
        for field in ("title", "text", "state", "assent"):
            bare = json.loads(json.dumps(op))
            del bare["ops"][0]["fields"][field]
            self.assertRegex(self.write(bare, code=4), r"thesis-shape: .*\(%s\)" % field)
            self.assertRegex(flat(self.said), r"without its [^.]*`%s`[^.]* it is refused, `thesis-shape`" % field)
        self.write(op)
        mark = json.loads(self.mark(nid, lid))
        self.assertRegex(self.write(mark, code=4), "extra-dropped")
        self.assertIn("hinge", was)
        mark["ops"][0]["fields"]["extra"].update(was)
        self.write(mark)
        self.assertEqual(json.loads(self.node(nid)["extra"]), {**was, "dictated": {"1": lid}})
        self.write(filled(shown(self.said, "A stated fault", '"fault"'), NODE=nid, T=T))
        self.assertEqual(self.run_("principal check", "sitting")["errors"], 0)

    def test_what_the_user_is_told(self):
        said = flat(section(self.said, self.HEAD))
        for s in ("with no check of what it gives away",
                  "it holds nothing of the user's record, no person, sum or date, and no hint of the answer",
                  "it is answered in the next sitting, not here"):
            self.assertIn(s, said)


class ThePlan(Base):
    """skills/dictate/store.md: the ops of its structure, its `extra` and what it leaves owed, as they stand there."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(S.ROOT, "skills", "dictate", "store.md"), encoding="utf-8") as fh:
            self.plan = fh.read()
        self.h = K.home(self)
        transfer.import_graph(os.path.join(S.ROOT, "tools", "fixtures", "valid.json"), ai_root=self.file([]),
                              actor=K.IMPORTER, home=self.h)
        self.sound()

    def sound(self):
        got = self.run_("principal check", "sitting")
        self.assertEqual(got["errors"], 0, got)
        return got

    def block(self, after, holds='"ops"'):
        """The first file of ops below the words `after`."""
        part = self.plan[self.plan.index(after):]
        return next(b for b in re.findall(r"(?s)```\n(\{.*?)\n```", part) if holds in b)

    def send(self, after, code=0, holds='"ops"', seqs=(), **names):
        """That file, each SEQ in its turn the seq the node named stands at."""
        seqs = iter(seqs)
        got = re.sub(r"\bSEQ\b", lambda _m: str(self.node(next(seqs))["seq"]), self.block(after, holds))
        return self.write(filled(got, **names), code=code)

    def terms(self, nid):
        return [r[0] for r in self.q("SELECT d.id FROM edge e JOIN node s ON s.rid=e.src JOIN node d ON d.rid=e.dst WHERE"
                                     " s.id=? AND e.kind='term' ORDER BY e.ord", nid)]

    NEW = dict(NEW="new", RAISER="ti-esti", N=0, HEADLINE="What comes first", QUESTION="What is owed first?",
               KIND="definitional", WHO="principal", PRESUPPOSED="that a debt has an order",
               ANCHOR="Authority to act follows how settled the question is",
               PROVENANCE="model: m · harness: h · canon: c", PROJECT="p1")

    def new(self):
        ops = json.loads(filled(self.block("**A new node** is one write"), **self.NEW))
        del ops["ops"][0]["fields"]["project"]                          # its raiser has none
        self.write(ops)

    def test_a_node_made_a_child_moved_under_it_and_a_node_withdrawn(self):
        self.new()
        self.assertEqual(self.terms("ti-esti")[-1], "new")
        self.sound()                                                    # one write, and no answer yet
        self.send("A new answer takes the next", seqs=["new"], NODE="new", N=0, HEADLINE="The standing.",
                  ANSWER="The standing is owed first.", ASSENT="made up")
        self.send("**A node moved** from", seqs=["new", "ti-esti"], OLD="ti-esti", NEW="new", CHILD="party", N=0,
                  HEADLINE="Two sides", ANCHOR="The standing is owed", CUE="made up")
        self.assertEqual((self.terms("new"), "party" in self.terms("ti-esti")), (["party"], False))
        self.sound()
        # and off again: what `new` alone raises is moved first
        got = self.send("**A node withdrawn**: first", code=4, seqs=["party", "new"], NODE="party", RAISER="ti-esti", N=0,
                        REASON="made up")
        self.assertIn("no such edge", got)
        self.send("**A node moved** from", seqs=["ti-esti", "new"], OLD="new", NEW="ti-esti", CHILD="party", N=0,
                  HEADLINE="Two sides", ANCHOR="the other holds the work", CUE="made up")
        self.send("**A node withdrawn**: first", seqs=["new", "ti-esti"], NODE="new", RAISER="ti-esti", N=0,
                  REASON="made up")
        self.assertEqual(self.sound()["text"].strip().split("\n")[-1], "withdrawn nodes left out of the check: 1")

    def test_a_term_left_on_is_refused_and_near_names_it(self):
        self.new()
        ops = json.loads(filled(re.sub(r"\bSEQ\b", str(self.node("new")["seq"]), self.block(
            "**A node withdrawn**: first")), NODE="new", RAISER="ti-esti", N=0, REASON="made up"))
        self.assertRegex(self.write({"ops": ops["ops"][:1]}, code=4), r"withdrawn-raised: .*\(ti-esti\)")
        got = self.run_("principal near NODE", NODE="new")["in"]
        self.assertEqual([(e["id"], e["kind"], e["thesis"]) for e in got], [("ti-esti", "term", 0)])
        self.assertIn("left on is refused, `withdrawn-raised`, naming the node it leads from", flat(self.plan))

    def test_a_reading_of_tradition_goes_off_with_its_relation(self):
        """The relation is part of the edge's name, as the text says."""
        self.assertIn("a reading's with its `relation`", flat(self.plan))
        op = {"op": "unedge", "src": "ti-esti", "dst": "plato", "kind": "tradition", "thesis": 0,
              "if_seq": self.node("ti-esti")["seq"]}
        self.assertIn("no such edge", self.write({"ops": [op]}, code=4))
        self.write({"ops": [dict(op, relation="support")]})

    def test_a_hinge_set_gives_the_rest_back(self):
        self.new()
        hinge = dict(PRESUPPOSED="that it has one", END="to be made up", METHOD="by making it up", PROVENANCE="model: m")
        put = lambda code=0: self.send("A hinge, or a part of it, that does not stand yet", code=code,  # noqa: E731
                                       seqs=["new"], NODE="new", TAB="new", **hinge)
        put()
        extra = json.loads(self.node("new")["extra"])
        self.write({"ops": [{"op": "set", "node": "new", "if_seq": self.node("new")["seq"], "fields": {
            "extra": {**extra, "dictated": {"1": "L1"}}}}]})
        self.assertRegex(put(4), r"extra-dropped: .*\(dictated\)")
        for s in ("A key that stands and is not given back is refused, `extra-dropped` and the key's name",
                  "A key is taken off on purpose by giving it as `null`; `tab` never is.",
                  "a hinge given with one part loses its others, and no word says so"):
            self.assertIn(s, flat(self.plan))
        op = {"op": "set", "node": "new", "if_seq": self.node("new")["seq"]}
        off = {"hinge": None, "dictated": None}
        self.assertIn("node-shape", self.write({"ops": [dict(op, fields={"extra": {"tab": None, **off}})]}, code=4))
        self.write({"ops": [dict(op, fields={"extra": {"tab": "new", **off, "hinge": {"question": "only this"}}})]})
        self.assertEqual(json.loads(self.node("new")["extra"]), {"tab": "new", "hinge": {"question": "only this"}})

    def test_what_the_check_says_and_that_no_raw_op_leaves_a_child_unraised(self):
        said = flat(self.plan)
        self.assertIn("names a node the check could not read and left out, with the part at fault. The rest is read;", said)
        with open(os.path.join(S.ROOT, "tools", "store", "checkcmd.py"), encoding="utf-8") as fh:
            self.assertIn("it cannot be read and is left out of the check", fh.read())
        self.assertIn("one-root", self.write({"ops": [{"op": "unedge", "src": "ti-esti", "dst": "party", "kind": "term", "thesis": 0,
                                                      "if_seq": self.node("ti-esti")["seq"]}]}, code=4))
        self.assertIn("party", self.terms("ti-esti"))
        for words in ("a write that would leave one so is refused whole, `one-root`",
                      "A write that would add an error of structure is refused whole by the name of the check's rule",
                      "No write and no undo lands that would leave a node with no raiser, a circle of terms, or an edge at an "
                      "answer that is not there.",
                      "The store holds its right, its seq, its shape and the structure it leaves, not its sense: a hinge given "
                      "with a part missing lands"):
            self.assertIn(words, said)
        self.assertNotIn("no raiser both land", said)

    def test_the_structure_no_write_leaves(self):
        """The two others of **Held by the store**: a circle, and an edge at an answer that is not there."""
        self.new()
        self.send("A new answer takes the next", seqs=["new"], NODE="new", N=0, HEADLINE="The standing.",
                  ANSWER="The standing is owed first.", ASSENT="made up")
        edge = {"op": "edge", "src": "new", "dst": "ti-esti", "kind": "term", "thesis": 0, "if_seq": self.node("new")["seq"],
                "fields": {"title": "Round", "anchor": ["The standing"]}}
        self.assertRegex(self.write({"ops": [edge]}, code=4), "one-root|acyclic")
        self.assertIn("no-thesis", self.write({"ops": [dict(edge, dst="party", kind="mention", thesis=7)]}, code=4))

    def test_a_withdrawal_before_what_it_raises_is_moved_is_refused(self):
        self.new()
        self.send("A new answer takes the next", seqs=["new"], NODE="new", N=0, HEADLINE="The standing.",
                  ANSWER="The standing is owed first.", ASSENT="made up")
        self.send("**A node moved** from", seqs=["new", "ti-esti"], OLD="ti-esti", NEW="new", CHILD="party", N=0,
                  HEADLINE="Two sides", ANCHOR="The standing is owed", CUE="made up")
        got = self.send("**A node withdrawn**: first", code=4, seqs=["new", "ti-esti"], NODE="new", RAISER="ti-esti", N=0,
                        REASON="made up")
        self.assertRegex(got, r"one-root: .*\(party\)")
        self.assertEqual(self.node("new")["state"], "held")
        self.assertIn("OLD the node to be withdrawn: a withdrawal sent before that is refused, `one-root`.", flat(self.plan))

    def unraised(self, nid):
        """A store that held it from before: no write leaves it."""
        with contextlib.closing(sqlite3.connect(paths.db(self.h))) as c, c:
            c.execute("DELETE FROM edge WHERE kind='term' AND dst=(SELECT rid FROM node WHERE id=?)", (nid,))

    def test_a_node_with_no_raiser_gets_one_and_the_undo_of_that_is_refused(self):
        said = flat(self.plan)
        self.unraised("party")
        self.assertIn("one-root", self.run_("principal check", "sitting", code=1))
        block = json.loads(filled(re.sub(r"\bSEQ\b", "0", self.block("**A node moved** from")), OLD="ti-esti", NEW="ti-esti",
                                  CHILD="party", N=0, HEADLINE="Two sides", ANCHOR="the other holds the work", CUE="made up"))
        seq = self.write({"ops": [dict(block["ops"][0], if_seq=self.node("ti-esti")["seq"])]})["seq"]
        self.sound()
        self.assertIn("no write leaves one so. The shares do not rank until it has one, which is given by the `edge` op of a "
                      "move alone, with no `unedge`.", said)
        self.assertIn("one-root", self.run_("principal undo SEQ", code=4, SEQ=seq))
        self.assertIn("It refuses, by the rule's name as a write is, where what it puts back would bring an error of structure "
                      "with it", said)

    def test_what_the_user_wrote_in_the_terminal_is_undone_there(self):
        seq = self.write({"ops": [{"op": "item", "node": "canon", "kind": "note", "if_seq": self.node("canon")["seq"],
                                   "fields": {"body": {"section": "thesis", "body": "x"}}}]}, kind="principal")["seq"]
        self.assertIn("undo-the-user-s", self.run_("principal undo SEQ", code=4, SEQ=seq))
        self.assertIn("`undo-the-user-s`: the user wrote that seq in the terminal, and it is undone there alone",
                      flat(self.plan))
        self.run_("principal undo SEQ", "principal", SEQ=seq)

    def test_an_answer_is_taken_off_only_when_nothing_stands_at_it(self):
        row, = [ln for ln in self.plan.split("\n") if ln.startswith("| an answer taken off")]
        self.assertIn('a raw `thesis` op with `"drop": true`', row)
        self.assertIn("`thesis-stands-under`", row)
        self.new()
        self.send("A new answer takes the next", seqs=["new"], NODE="new", N=0, HEADLINE="The standing.",
                  ANSWER="The standing is owed first.", ASSENT="made up")
        self.send("**A node moved** from", seqs=["new", "ti-esti"], OLD="ti-esti", NEW="new", CHILD="party", N=0,
                  HEADLINE="Two sides", ANCHOR="The standing is owed", CUE="made up")
        drop = lambda: {"ops": [{"op": "thesis", "node": "new", "ord": 0, "if_seq": self.node("new")["seq"],  # noqa: E731
                                 "drop": True}]}
        self.assertIn("thesis-stands-under", self.write(drop(), code=4))
        self.send("**A node moved** from", seqs=["ti-esti", "new"], OLD="new", NEW="ti-esti", CHILD="party", N=0,
                  HEADLINE="Two sides", ANCHOR="the other holds the work", CUE="made up")
        self.write(drop())

    def test_a_pending_note_is_found_by_its_words(self):
        self.write({"ops": [{"op": "item", "node": "canon", "kind": "note", "if_seq": self.node("canon")["seq"],
                             "fields": {"body": {"section": "thesis", "body": "pending: the made-up zyzzyva"}}}]})
        self.assertEqual([n["id"] for n in self.run_("principal find WORDS", WORDS="zyzzyva")["nodes"]], ["canon"])
        self.assertIn("so a pending note that waits for this dictation is found by its words", flat(self.plan))

    def test_the_round_after_is_left_to_a_sitting(self):
        head = "## The round after a dictation"
        self.assertLess(self.plan.index(head), self.plan.index("## Several sessions"))
        self.send(head, NODES="canon")
        self.assertEqual([o["text"] for o in self.run_("principal owed", "sitting")["owed"]],
                         ["The round after a dictation that wrote canon"])
        for line in ("principal seal-turn reader --question FILE --packet view", "principal grade made-up"):
            self.assertIn("REFUSED", self.run_(line, code=4, FILE=self.file("One made-up question?")))
        said = flat(section(self.plan, head[3:]))
        for s in ("the record is good when a reader holding only the record answers as the user does",
                  "rounds go on until one passes whole", "never in the record's own wording",
                  "sealed before the question is put, and graded after by the reason and not the verdict alone",
                  "A sitting makes that round", "this role can neither seal nor grade"):
            self.assertIn(s, said)


class TheInterview(Base):
    HEAD = "An interview's line"

    def admitted(self):
        for n in (1, 2, 3):
            got = self.run_("principal admit --n N --from FILE", "interview", N=n,
                            FILE=self.file({"section": "admissions", "text": "a made-up admission %d" % n}))
        return got["line"]

    def test_read_back_whole(self):
        lid = self.admitted()
        every, one = lines_of(self.said, self.HEAD)
        got = self.run_(every, LINE=lid)
        self.assertEqual(([r["id"] for r in got["rows"]], got["held"]), (["r1", "r2", "r3"], 0))
        for r in got["rows"]:
            body = self.run_(one, rN=r["id"], LINE=lid)["row"]["body"]
            self.assertEqual(sorted(body), ["section", "text"])
            self.assertTrue(body["text"].endswith(r["id"][1:]))

    def test_nothing_is_written_on_it(self):
        lid = self.admitted()
        ops = self.run_("principal ops lines round --line LINE --state asked", LINE=lid)
        self.assertIn("interview-line", self.write(ops, code=4))
        self.assertIn("Nothing is written on that line: `interview-line` is the refusal.", flat(self.said))

    def test_a_sitting_does_not_see_it(self):
        lid = self.admitted()
        words = "no such line for this kind (the whole id)"
        self.assertIn(words, self.run_("principal rows round --line LINE", "sitting", code=4, LINE=lid))
        said = flat(section(self.said, self.HEAD))
        self.assertIn("`%s`" % words, said)
        self.assertIn("told to start this entry point in a new session", said)
        self.assertNotIn(lid, [x["id"] for x in self.run_("principal lines")["lines"]])
        self.assertIn("An interview's line is never on the page.", flat(self.said))


#: each a sentence that carries a rule, under its head, and a word of it whose loss turns the rule
RULES = [
    ("What the user's words are", "ask the user one question, alone in the message, and wait", "alone"),
    ("What the user's words are", "Never pick the likelier and go on.", "Never"),
    ("A contradiction opens a line", "Change no node for it.", "no"),
    ("A contradiction opens a line", "say what is in question and never what you expect the user to answer", "never"),
    ("The rounds", "It holds admissions, never a transcript", "never"),
    ("The rounds", "never word for word at length", "never"),
    ("The rounds", "No date, sum or person's name enters it", "No"),
    ("The rounds", "stays in the store and goes nowhere else", "nowhere"),
    ("Before a question", "would the answer change a node in scope? If not, it is not asked", "not"),
    ("Before a question", "A question the record already answers is not put.", "not"),
    ("Before a question", "that principle is asked, in the user's terms and with a case, never in the tooling's", "never"),
    ("Before a question", "write it to the store; only then put the question", "only"),
    ("Before a question", "never let the question lean toward it", "never"),
    ("The step", "One question a message.", "One"),
    ("The step", "no recommendation, no tradition, no hint of what is expected", "no"),
    ("The step", "what tradition says for and against the **previous** answer", "**previous** "),
    ("The step", "let the user confirm or correct the restatement; then write the round", "then"),
    ("The step", "Do not praise an answer or soften a draft to please.", "not"),
    ("The step", "**No action is taken in a dictation.**", "No"),
    ("When to stop", "A line does not end at an answer.", "not"),
    ("When to stop", "every admission is carried by a row, that every row rests on one", "every"),
    ("When to stop", "A pointer is no carrier", "no"),
    ("When to stop", "**The writer does not review its own record.**", "not"),
    ("When to stop", "A dictation does not close its line.", "not"),
    ("A stated fault", "never your guess at one", "never"),
    ("A stated fault", "The case mends nothing.", "nothing"),
    ("An interview's line", "never a reason to change the standing answer in the same run", "never"),
    ("An interview's line", "Every admission ends in a row of the plan, in a line, or in a sentence to the user", "Every"),
    ("Taken up again", "asked for again and never written from memory", "never"),
    ("How a question is worded", "You assert nothing; a view of yours enters as a question or not at all.", "nothing"),
    ("How a question is worded", "Presuppose only what the asking makes true", "only"),
    ("How a question is worded", "One question a question", "One"),
    ("How a question is worded", "Never restate the term that raised it", "Never"),
    ("How a question is worded", "is broken down, not put off: ask the one it presupposes", "not"),
]


def lost(said):
    """The rules a text does not hold under their heads."""
    return [(h, s) for h, s, _ in RULES if s not in flat(section(said, h))]


class TheRules(unittest.TestCase):
    def test_each_stands_under_its_head(self):
        self.assertEqual(lost(text()), [])

    def test_a_text_that_turns_one_is_seen(self):
        said = flat(text().replace("\n## ", "\n@@ ")).replace("@@ ", "\n## ")
        for head, s, word in RULES:
            with self.subTest(rule=s):
                self.assertIn(s, said)
                heads = re.sub(r"\n## (%s) " % "|".join(re.escape(h) for h in dict.fromkeys(r[0] for r in RULES)),
                               r"\n## \1\n", said)
                self.assertEqual(lost(heads), [])
                self.assertIn((head, s), lost(heads.replace(s, s.replace(word, "", 1))))

    def test_the_eight_kinds_have_a_home(self):
        self.assertEqual(re.findall(r"^(\d)\. ", section(text(), "When to stop"), re.M), list("12345678"))

    def test_nothing_of_the_line_document(self):
        said = text()
        for word in ("line doc", "Claude Doc", "lease", "line.py", "fingerprint", "tab body", "the principal", "sealed/"):
            self.assertNotRegex(said, r"\b%s(?!\w)" % re.escape(word))
        self.assertNotRegex(said, r"Docs|\bcreate`")
        self.assertNotRegex(said, r"\b(?:he|she|his|her|him)\b")

    def test_every_line_is_one_the_kind_may_run(self):
        got = S.commands(PATH)
        self.assertGreater(len(got), 15)
        self.assertEqual([(c.text, S.check_line(c.text, c.kind, c.block is None)) for c in got
                          if S.check_line(c.text, c.kind, c.block is None)], [])


if __name__ == "__main__":
    unittest.main()
