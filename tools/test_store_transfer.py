"""Import, export, compare and turn import (tools/store/transfer.py, tools/store/turns.py).

Every case runs in a temporary PRINCIPAL_HOME over made-up fixtures (fixtures/store/store-graph.json, store-ai-root.json);
turn fixtures are generated in the test's temp dir."""
import copy
import hashlib
import json
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hypo import model, record, share  # noqa: E402
from store import core, journal, paths, rank, transfer, turns  # noqa: E402
from store.roles import Actor, Refused  # noqa: E402

GRAPH = os.path.join(HERE, "fixtures", "store", "store-graph.json")
AI_ROOT = os.path.join(HERE, "fixtures", "store", "store-ai-root.json")


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = os.environ.get("PRINCIPAL_HOME")
        self.h = os.path.join(self.tmp, "home")
        os.environ["PRINCIPAL_HOME"] = self.h
        core.init()
        record.set_made_up(self.h, "store")             # an import from the terminal is refused at `files` (T0AtFiles)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("PRINCIPAL_HOME", None)
        else:
            os.environ["PRINCIPAL_HOME"] = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def db(self):
        return sqlite3.connect(paths.db())

    def export(self):
        out = os.path.join(self.tmp, "export.json")
        return transfer.export_graph(out), out

    def write_json(self, name, obj):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as fh:
            json.dump(obj, fh)
        return p

    def last_line(self):
        ls = [x for x in journal.journal().read() if x]
        return max(ls, key=lambda x: x.get("at") or "")


class T0AtFiles(Base):
    def test_an_import_from_the_terminal_is_refused(self):
        """While the record is the files the first import alone brings the graph in (guard 2)."""
        record.set_made_up(self.h, "files")
        with self.assertRaises(Refused) as cm:
            transfer.import_graph(GRAPH, ai_root=AI_ROOT)
        self.assertTrue(str(cm.exception).startswith("record-files"), str(cm.exception))
        self.assertEqual(self.db().execute("SELECT count(*) FROM node").fetchone()[0], 0)
        self.assertEqual(self.db().execute("SELECT count(*) FROM txn WHERE kind='import'").fetchone()[0], 0)


class T1RoundTrip(Base):
    def test_round_trip(self):
        r = transfer.import_graph(GRAPH, ai_root=AI_ROOT)
        self.assertTrue(r["ok"])
        e, out = self.export()
        c = transfer.compare(GRAPH, out)
        self.assertEqual(c["differing"], 0, c["fields"])
        self.assertTrue(c["counts_equal"])
        self.assertEqual(c["counts"]["a"]["edges"], {"term": 2, "mention": 2, "tradition": 3})
        self.assertEqual(c["counts"]["a"]["applications"], 2)
        self.assertGreater(c["compared"], 100)
        self.assertEqual(e["edges"], c["counts"]["a"]["edges"])
        self.assertEqual(oct(os.stat(out).st_mode & 0o777), "0o600")
        # the tradition pair with support and divergence stays two rows
        n = self.db().execute("SELECT count(*) FROM edge WHERE kind='tradition' AND relation IN ('support','divergence') "
                              "AND src=(SELECT rid FROM node WHERE id='alpha')").fetchone()[0]
        self.assertEqual(n, 2)

    def test_one_altered_edge_title(self):
        transfer.import_graph(GRAPH, ai_root=AI_ROOT)
        _, out = self.export()
        with open(GRAPH) as fh:
            g = json.load(fh)
        g2 = copy.deepcopy(g)
        g2["questions"][0]["theses"][0]["terms"][1]["title"] = "an altered made-up title"
        alt = self.write_json("altered.json", g2)
        c = transfer.compare(alt, out)
        self.assertEqual(c["differing"], 1)
        self.assertEqual(c["fields"], {"theses.terms.title": 1})
        self.assertTrue(c["counts_equal"])
        self.assertNotIn("altered", json.dumps(c))          # names only, never values


class T2EdgeOrder(Base):
    def test_stored_order_not_key_order(self):
        transfer.import_graph(GRAPH, ai_root=AI_ROOT)
        rows = self.db().execute(
            "SELECT (SELECT id FROM node WHERE rid=dst), ord FROM edge WHERE kind='term' AND thesis=0 "
            "AND src=(SELECT rid FROM node WHERE id='alpha') ORDER BY src, thesis, kind, dst, relation").fetchall()
        self.assertEqual(rows, [("beta", 1), ("gamma", 0)])  # key order puts beta first
        _, out = self.export()
        with open(out) as fh:
            g = json.load(fh)
        self.assertEqual([e["to"] for e in g["questions"][0]["theses"][0]["terms"]], ["gamma", "beta"])


class T3Side(Base):
    def test_side_and_loose(self):
        transfer.import_graph(GRAPH, ai_root=AI_ROOT)
        got = dict((i, (s, lo)) for i, s, lo in self.db().execute("SELECT id, side, loose FROM node"))
        self.assertEqual(got["ai-one"], ("ai", 0))
        self.assertEqual(got["trad-one"][0], "tradition")
        self.assertEqual(got["alpha"], ("user", 0))
        self.assertEqual(got["beta"], ("user", 0))
        self.assertEqual(got["delta"], ("user", 1))       # no raiser: loose

    def test_without_ai_root_all_user(self):
        transfer.import_graph(GRAPH)
        side = self.db().execute("SELECT side FROM node WHERE id='ai-one'").fetchone()[0]
        self.assertEqual(side, "user")


def asked(nid, kind="definitional", project="first", terms=(), pressure=0, **more):
    """A made-up question as the graph file holds it, its tab `tab-<id>`."""
    return {"id": nid, "tab": "tab-" + nid, "body": "b-" + nid, "question": "what of " + nid, "state": "held", "kind": kind,
            "project": project, "pressure": pressure, "theses": [
                {"title": "t", "text": "x", "state": "held", "assent": "none",
                 "terms": [{"to": i, "title": "to " + i} for i in terms]}], **more}


class T3Roots(Base):
    """`node.root` as the files' rule gives it: no op sets it afterwards."""
    AI = ("a-machine", "a-machine-entry", "a-machine-leaf")

    def graph(self):
        return {"artifact": "made-up", "projects": ["first", "second", "tradition"], "questions": [
            asked("end", "root", terms=("north", "south", "second-end")),
            asked("north", terms=("shared",), pressure=2), asked("south", terms=("shared",)), asked("shared"),
            asked("second-end", "root", "second", ("low", "high")),              # a project's entry that another raises
            asked("low", project="second"), asked("high", project="second", pressure=3),
            asked("old-book", "root", "tradition", party="a party"), asked("a-party", "root", "", party="another"),
            asked("craft", "root", "tradition"),
            # the AI's, in the first project: before `end` in the order of ids, raising `south` and `end` themselves
            asked("a-machine", "root", terms=("a-machine-entry", "south", "end")),
            asked("a-machine-entry", "root", terms=("a-machine-leaf",)), asked("a-machine-leaf")]}

    def shares(self, G):
        """(the store's shares of the user's side, the files' over the same graph without the AI's), by id; as the
        runbook compares them after a real import."""
        c = self.db()
        self.addCleanup(c.close)
        names = dict(c.execute("SELECT rid, id FROM node"))
        ai = {i for i, in c.execute("SELECT id FROM node WHERE side='ai'")}
        g = model.load(self.write_json("same.json", G))
        g.questions = [q for q in g.questions if q.id not in ai]
        files = share.shares(g)
        mine = {names[r]: v for r, v in rank.shares(c, ("user",)).items()}
        return mine, {i: files.get(i, 0.0) for i in mine}, {names[r]: v for r, v in rank.shares(c, ("ai",)).items()}

    def rooted(self):
        c = self.db()
        self.addCleanup(c.close)
        return {i for i, in c.execute("SELECT id FROM node WHERE root=1")}

    def ai_root(self, by):
        rows = [{by: ("tab-" if by == "tab" else "") + i} for i in self.AI]
        return {"ai_root": self.write_json("root.json", {"ai_root": rows})}

    def test_the_shares_are_the_files(self):
        G = self.graph()
        for n, how in enumerate((self.ai_root("node"), self.ai_root("tab"), {"ai_tabs": {"tab-" + i for i in self.AI}})):
            if n:
                self.h = os.path.join(self.tmp, "home%d" % n)
                os.environ["PRINCIPAL_HOME"] = self.h
                core.init()
                record.set_made_up(self.h, "store")
            ack = transfer.import_graph(self.write_json("in.json", G), **how)
            self.assertEqual(self.rooted(), {"end", "a-machine"})
            self.assertEqual(ack["roots"], 2)
            mine, files, ai = self.shares(G)
            self.assertEqual(set(mine), {q["id"] for q in G["questions"]} - set(self.AI) - {"old-book", "craft"})
            for i in mine:
                self.assertAlmostEqual(mine[i], files[i], 12, i)
            self.assertEqual((mine["end"], mine["a-party"]), (1.0, 0.0))
            self.assertAlmostEqual(mine["high"], mine["second-end"] * 4 / 5)
            self.assertTrue(0 < mine["second-end"] < 1)
            self.assertEqual(ai["a-machine"], 1.0)
            self.assertTrue(ai["a-machine-entry"] > 0 and ai["a-machine-leaf"] > 0)

    def test_a_file_the_reader_cannot_read_gives_no_root(self):
        G = self.graph()
        del G["questions"][3]["kind"]
        ack = transfer.import_graph(self.write_json("in.json", G), **self.ai_root("node"))
        self.assertEqual((ack["roots"], ack["nodes"]), (None, len(G["questions"])))
        self.assertEqual(self.rooted(), set())
        c = self.db()
        self.addCleanup(c.close)
        self.assertEqual(transfer._graph(c)[0], G)


class T3SharesByParty(Base):
    """Who takes part in the shares goes by party, as in the files, and not by the side the project's name gives."""

    def new_home(self, n):
        """A home as `setUp` left its own, nothing in it yet: a copy, since making one takes much longer."""
        self.h = os.path.join(self.tmp, "home-%s" % n)
        shutil.copytree(os.path.join(self.tmp, "home"), self.h)
        os.environ["PRINCIPAL_HOME"] = self.h

    def agree(self, name, questions, ai=()):
        """Import the graph into a store of its own and hold each node's share to what the files' tool gives the same
        file without the AI's questions. Returns (the files' shares, id -> side)."""
        self.new_home(name)
        G = {"artifact": "made-up", "projects": ["one", "two", "tradition"], "questions": questions}
        transfer.import_graph(self.write_json("in.json", G), ai_tabs={"tab-" + i for i in ai})
        g = model.load(self.write_json("same.json", {**G, "questions": [q for q in questions if q["id"] not in ai]}))
        files = share.shares(g)
        c = self.db()
        try:
            rows = {r: (i, s) for r, i, s in c.execute("SELECT rid, id, side FROM node")}
            for sides in (("user",), ("user", "tradition")):
                mine = {rows[r][0]: v for r, v in rank.shares(c, sides).items()}
                self.assertEqual(set(mine), {i for i, s in rows.values() if s in sides}, name)
                for i, v in mine.items():
                    self.assertAlmostEqual(v, files.get(i, 0.0), 9, "graph %s, node %s, sides %s" % (name, i, sides))
        finally:
            c.close()
        return files, dict(rows.values())

    def one(self, party):
        return [asked("r", "root", "one", ("a", "b", "mid")), asked("a", project="one", terms=("leaf",), pressure=1),
                asked("b", project="one"), asked("leaf", project="one"),
                asked("mid", "tradition", "tradition", pressure=2, party=party)]

    def test_two_projects_with_nodes_raised_by_two(self):
        R, Q = random.Random(7), []
        for p in ("one", "two"):
            ids = ["%s%d" % (p, i) for i in range(20)]
            kids = {i: [] for i in ids}
            for n, i in enumerate(ids[1:], 1):
                for up in R.sample(ids[:n], min(n, R.choice([1, 1, 1, 2]))):
                    kids[up].append(i)
            Q += [asked(i, "definitional" if n else "root", p, kids[i], R.choice([0, 0, 0, 1, 4, 12]))
                  for n, i in enumerate(ids)]
        Q += [asked("trad", "tradition", "tradition", ("trad2",), party="a party"),
              asked("trad2", "tradition", "tradition", party="a party")]
        files, _ = self.agree("two", Q)
        self.assertTrue(all(files.values()))

    def test_a_node_of_the_author_s_in_the_tradition_takes_its_part(self):
        files, _ = self.agree("author", self.one("author"))
        self.assertAlmostEqual(files["mid"], 1 / 2)
        self.assertAlmostEqual(files["leaf"], 1 / 3)

    def test_it_hands_on_what_it_takes(self):
        Q = self.one("author")
        Q[-1]["theses"][0]["terms"] = [{"to": "leaf", "title": "to leaf"}, {"to": "under", "title": "to under"}]
        files, _ = self.agree("through", Q + [asked("under", project="one")])
        self.assertAlmostEqual(files["under"], 1 / 4)
        self.assertAlmostEqual(files["leaf"], 1 / 3 + 1 / 4)

    def test_a_node_of_another_party_takes_none(self):
        files, _ = self.agree("party", self.one("a party"))
        self.assertAlmostEqual(files["leaf"], 2 / 3)
        Q = self.one("a party")
        Q[-1]["project"] = "one"                         # the same outside the tradition's project: of the user's side
        files, side = self.agree("party-one", Q)
        self.assertEqual((side["mid"], "mid" in files), ("user", False))

    def test_the_tradition_s_own_root(self):
        Q = [asked("r", "root", "one", ("a", "b")), asked("a", project="one"), asked("b", project="one"),
             asked("t0", "root", "tradition", ("t1",)), asked("t1", project="tradition")]
        files, _ = self.agree("root", Q)
        self.assertEqual((files["t0"], files["t1"]), (1.0, 1.0))
        Q[-2]["theses"][0]["terms"].append({"to": "b", "title": "to b"})     # and what it hands to a node of the user's
        files, _ = self.agree("root-hands", Q)
        self.assertEqual((files["t1"], files["b"]), (.5, 1.0))
        Q.append(asked("m", project="tradition", terms=("t0",), party="a party"))      # raised, though by another party
        files, _ = self.agree("root-raised", Q)
        self.assertEqual((files["t0"], files["b"]), (0.0, .5))

    def random_graph(self, R):
        """2 to 14 questions of three projects, by either party, some the AI's; raised by none, one, two or three, in
        some graphs back round in a circle; and pressures."""
        ids = ["n%02d" % i for i in range(R.randint(2, 14))]
        R.shuffle(ids)
        kids = {i: [] for i in ids}
        for n, i in enumerate(ids[1:], 1):
            for up in R.sample(ids[:n], min(n, R.choice([0, 1, 1, 1, 2, 3]))):
                kids[up].append(i)
        if R.random() < .15:
            a, b = R.sample(ids, 2)
            if b not in kids[a]:
                kids[a].append(b)
        Q = [asked(i, R.choice(["root", "definitional"]), R.choice(["one", "one", "two", "tradition"]), kids[i],
                   R.choice([0, 0, 1, 2, 7]), party=R.choice(["author", "author", "author", "a party"])) for i in ids]
        return Q, {i for i in ids if R.random() < .1}

    def test_random_graphs(self):
        R = random.Random(20)
        seen = {"passed through": 0, "tradition's root": 0, "raised by two": 0, "a party's, user's side": 0}
        for n in range(240):
            Q, ai = self.random_graph(R)
            files, side = self.agree(n, Q, ai)
            shutil.rmtree(self.h)
            by = {q["id"]: [e["to"] for e in q["theses"][0]["terms"]] for q in Q if q["id"] not in ai}
            seen["passed through"] += any(files.get(i) and side[i] == "tradition" and any(
                side[k] == "user" and k in files for k in ks) for i, ks in by.items())
            seen["tradition's root"] += any(files.get(i) and side[i] == "tradition" and not any(
                i in ks for ks in by.values()) for i in by)
            seen["raised by two"] += any(sum(i in ks for ks in by.values()) > 1 for i in by)
            seen["a party's, user's side"] += any(side[i] == "user" and i not in files for i in by)
        for what, times in seen.items():
            self.assertGreater(times, 40, what)          # the graphs hold what they are drawn for


class T4Dangling(Base):
    def test_dangling_edge_refuses_all(self):
        with open(GRAPH) as fh:
            g = json.load(fh)
        g["questions"][1]["theses"][0]["mentions"].append({"to": "nowhere"})
        p = self.write_json("dangling.json", g)
        with self.assertRaises(Refused) as cm:
            transfer.import_graph(p)
        self.assertIn("FOREIGN KEY", str(cm.exception))
        c = self.db()
        self.assertEqual(c.execute("SELECT count(*) FROM node").fetchone()[0], 0)
        self.assertEqual(c.execute("SELECT count(*) FROM txn WHERE kind='import'").fetchone()[0], 0)
        self.assertEqual(self.last_line()["state"], "refused")

    def test_clean_import_lands(self):
        r = transfer.import_graph(GRAPH)
        self.assertEqual(self.last_line()["state"], "struck")
        self.assertEqual(self.db().execute("SELECT count(*) FROM txn WHERE kind='import'").fetchone()[0], 1)
        self.assertEqual(r["nodes"], 6)


class T5Twice(Base):
    def test_import_twice_refused(self):
        transfer.import_graph(GRAPH, ai_root=AI_ROOT)
        with self.assertRaises(Refused) as cm:
            transfer.import_graph(GRAPH, ai_root=AI_ROOT)
        self.assertIn("ids in use", str(cm.exception))
        self.assertEqual(self.db().execute("SELECT count(*) FROM txn WHERE kind='import'").fetchone()[0], 1)

    def test_ids_twice_in_one_file_refused(self):
        with open(GRAPH) as fh:
            g = json.load(fh)
        g["questions"].append(copy.deepcopy(g["questions"][3]))
        with self.assertRaises(Refused):
            transfer.import_graph(self.write_json("dup.json", g))


class T6Seals(Base):
    def test_unopened_seal_absent_and_counted(self):
        transfer.import_graph(GRAPH, ai_root=AI_ROOT)
        body = "a made-up sealed body zq9"

        def put(t):
            t.put("seal", {"id": "s-one"}, {"body": body, "sha256": sha(body.encode()), "sealed_at": core.now()})
            t.put("seal", {"id": "s-two"}, {"body": "an opened made-up body", "sha256": "x", "sealed_at": core.now(),
                                            "opened_at": core.now()})
        core.attempt("seal", core.Actor(kind="principal", session="s-test", terminal=True), b"seal", put, sealed=True)
        e, out = self.export()
        self.assertEqual(e["seals_left_out"], 1)
        with open(out) as fh:
            self.assertNotIn("zq9", fh.read())
        self.assertEqual(transfer.compare(GRAPH, out)["differing"], 0)

    def test_no_seal_none_counted(self):
        transfer.import_graph(GRAPH)
        self.assertEqual(self.export()[0]["seals_left_out"], 0)


class T6bGraphOf(Base):
    ALL = ("user", "ai", "tradition")
    OPEN = ("user", "tradition")

    def setUp(self):
        super().setUp()
        with open(GRAPH) as fh:
            self.G = json.load(fh)

    def load(self, change=None):
        if change:
            change({q["id"]: q for q in self.G["questions"]})
        transfer.import_graph(self.write_json("in.json", self.G), ai_root=AI_ROOT)
        c = self.db()
        self.addCleanup(c.close)
        return c

    def test_all_sides_equal_the_whole(self):
        c = self.load()
        G, left = transfer.graph_of(c, self.ALL)
        self.assertEqual(json.dumps(G), json.dumps(transfer._graph(c)[0]))
        self.assertEqual(left, {"questions": 0, "edges": 0})

    def test_the_users_side_holds_no_name_of_the_other(self):
        def change(q):
            q["ai-one"].update(question="PLANTED question", project="PLANTED-project")
            q["ai-one"]["theses"][0]["title"] = "PLANTED title"
            q["alpha"]["theses"][1]["mentions"][0].update(title="PLANTED edge", cue="PLANTED cue")
            q["alpha"]["definitions"] = [{"word": "w", "body": "b", "question": "ai-one"},
                                         {"word": "lent", "tradition": {"to": "ai-one"}},
                                         {"word": "kept", "tradition": {"to": "trad-one"}, "question": "beta"}]
            self.G["projects"].insert(0, "PLANTED-project")
            self.G["unread"] = [{"name": "PLANTED-tab"}]
        c = self.load(change)
        G, left = transfer.graph_of(c, self.OPEN)
        self.assertNotRegex(json.dumps(G), "PLANTED|ai-one")
        self.assertEqual(left, {"questions": 2, "edges": 3})
        want = [q for q in self.G["questions"] if q["id"] != "ai-one"]
        self.assertEqual([q["id"] for q in G["questions"]], [q["id"] for q in want])
        self.assertEqual(G["questions"][0]["definitions"],
                         [{"word": "w", "body": "b"}, {"word": "kept", "tradition": {"to": "trad-one"}, "question": "beta"}])
        self.assertEqual(G["questions"][1:], want[1:])
        self.assertEqual(G["projects"], ["core", "tradition"])
        G, left = transfer.graph_of(c, ("ai",))
        self.assertEqual(([q["id"] for q in G["questions"]], left), (["ai-one"], {"questions": 6, "edges": 0}))

    def test_an_edges_own_fields_stay_on_it(self):
        """A dissent (it has no column) is not moved to the next edge when one before it is left out, or taken off."""
        def change(q):
            q["alpha"]["theses"][0]["terms"] = [{"to": "ai-one", "title": "x", "deadlock": {"counter": "of the first"}},
                                                {"to": "gamma", "title": "y"},
                                                {"to": "beta", "title": "z", "deadlock": {"counter": "of the last"}}]
            q["alpha"]["theses"][0]["applications"] = [{"name": "a", "odd": 1}, {"name": "b"}]
        c = self.load(change)
        want = self.G["questions"][0]["theses"][0]
        self.assertEqual(transfer.graph_of(c, self.OPEN)[0]["questions"][0]["theses"][0]["terms"], want["terms"][1:])
        c.execute("DELETE FROM edge WHERE title='x'")
        c.execute("DELETE FROM application WHERE name='a'")
        got = transfer._graph(c)[0]["questions"][0]["theses"][0]
        self.assertEqual((got["terms"], got["applications"]), (want["terms"][1:], [{"name": "b"}]))

    def test_a_removed_edge_takes_its_own_fields_with_it(self):
        """The next edge at its ord is exported without the dead one's; so an application; an undo brings all back."""
        def change(q):
            q["alpha"]["theses"][0].update(
                terms=[{"to": "gamma", "title": "y", "deadlock": {"counter": "kept"}},
                       {"to": "beta", "title": "z", "deadlock": {"counter": "gone"}}],
                applications=[{"name": "a", "odd": 1}, {"name": "b", "odd": 2}], mentions=[], traditions=[])
            q["gamma"]["theses"][0]["terms"] = [{"to": "beta", "title": "z"}]     # so that beta keeps a raiser
        self.load(change)
        me = Actor(kind="principal", session="s1", terminal=True)
        was = json.dumps(transfer._graph(self.db())[0])

        def write(op):
            seq = self.db().execute("SELECT seq FROM node WHERE id='alpha'").fetchone()[0]
            return core.write([{**op, "if_seq": seq}], me)["seq"]

        def alpha():
            return transfer._graph(self.db())[0]["questions"][0]["theses"][0]
        edge = {"src": "alpha", "kind": "term", "dst": "beta"}
        core.undo(write({"op": "unedge", **edge}), me)
        self.assertEqual(json.dumps(transfer._graph(self.db())[0]), was)
        write({"op": "unedge", **edge})
        write({"op": "edge", **edge, "fields": {"title": "new"}})
        self.assertEqual(self.db().execute("SELECT ord FROM edge WHERE title='new'").fetchone(), (1,))
        self.assertEqual(alpha()["terms"], [{"to": "gamma", "title": "y", "deadlock": {"counter": "kept"}},
                                            {"to": "beta", "title": "new"}])
        write({"op": "application", "node": "alpha", "ord": 1, "drop": True})
        write({"op": "application", "node": "alpha", "fields": {"name": "c", "what": "d", "standing": "held"}})
        self.assertEqual(alpha()["applications"], [{"name": "a", "odd": 1}, {"name": "c", "what": "d", "standing": "held"}])

    def test_two_edges_at_one_ord(self):
        """The fields of an ord are the first's alone; they go with it and not with the second."""
        def change(q):
            q["alpha"]["theses"][0]["terms"] = [{"to": "gamma", "title": "one", "deadlock": {"counter": "the first's"}}]
            q["delta"]["theses"] = [{**q["gamma"]["theses"][0], "traditions": [], "terms": [     # so that both keep a raiser
                {"to": "beta", "title": "x"}, {"to": "gamma", "title": "y"}]}]
        self.load(change)
        me = Actor(kind="principal", session="s1", terminal=True)

        def write(op, dst):
            seq = self.db().execute("SELECT seq FROM node WHERE id='alpha'").fetchone()[0]
            core.write([{"op": op, "src": "alpha", "kind": "term", "dst": dst, "if_seq": seq,
                         **({"fields": {"ord": 0, "title": "two"}} if op == "edge" else {})}], me)
            return transfer._graph(self.db())[0]["questions"][0]["theses"][0]["terms"]
        first, second = {"to": "gamma", "title": "one", "deadlock": {"counter": "the first's"}}, {"to": "beta", "title": "two"}
        self.assertEqual(write("edge", "beta"), [first, second])
        self.assertEqual(write("unedge", "beta"), [first])
        self.assertEqual(write("edge", "beta"), [first, second])
        self.assertEqual(write("unedge", "gamma"), [second])

    def test_a_thesis_of_the_other_side_goes_with_its_edges(self):
        c = self.load()
        c.execute("UPDATE thesis SET side='ai' WHERE ord=0 AND node=(SELECT rid FROM node WHERE id='alpha')")
        G, left = transfer.graph_of(c, self.OPEN)
        self.assertEqual([t["title"] for t in G["questions"][0]["theses"]], [self.G["questions"][0]["theses"][1]["title"]])
        self.assertEqual(left, {"questions": 1, "edges": 5, "theses": 1})
        self.assertEqual(json.dumps(transfer.graph_of(c, self.ALL)[0]), json.dumps(transfer._graph(c)[0]))

    def test_a_withdrawn_node_is_left_out_unless_asked(self):
        c = self.load()
        c.execute("UPDATE node SET state='withdrawn' WHERE id='beta'")
        G, left = transfer.graph_of(c, self.OPEN)
        self.assertNotIn('"beta"', json.dumps(G))
        self.assertEqual(left, {"questions": 2, "edges": 2})
        self.assertEqual(json.dumps(transfer.graph_of(c, self.ALL, withdrawn=True)[0]), json.dumps(transfer._graph(c)[0]))

    def test_sides(self):
        c = self.load()
        for sides in ((), ("user", "both"), "nobody"):
            self.assertRaises(Refused, transfer.graph_of, c, sides)
        self.assertEqual(transfer.graph_of(c, "ai"), transfer.graph_of(c, ("ai",)))


class T7Turns(Base):
    def draws(self, d, packet_bytes, qtext, answers, side=None, bad=None):
        """A made-up clean_turn out dir `d` (a line's `<n>/draws`), its packet and fingerprint beside it."""
        os.makedirs(d)
        psha, qsha = sha(packet_bytes), sha(qtext.encode())
        entries = []
        for i, a in enumerate(answers, 1):
            rec = {"kind": "answerer", "index": i, "answer": a, "answer_sha256": sha(a.encode()),
                   "packet_sha256": psha, "question_sha256": qsha}
            if bad == i:
                rec["answer_sha256"] = sha(b"something else")
            with open(os.path.join(d, "draw-%d.json" % i), "w") as fh:
                json.dump(rec, fh)
            entries.append({"index": i, "file": "draw-%d.json" % i})
        entries.append({"index": len(answers) + 1, "refused": "a made-up refusal"})
        with open(os.path.join(d, "manifest.json"), "w") as fh:
            json.dump({"kind": "answerer", "packet_sha256": psha, "question_sha256": qsha, "draws": entries,
                       "of_record": "draw-1.json"}, fh)
        if side is not None:
            pk = os.path.join(os.path.dirname(d), "packet.md")
            with open(pk, "wb") as fh:
                fh.write(packet_bytes)
            with open(pk + ".fingerprint.json", "w") as fh:
                json.dump({"tool": "packet.py", "sha256": psha, **side}, fh)
        return d

    def line(self):
        L = os.path.join(self.tmp, "line")
        d1 = self.draws(os.path.join(L, "1", "draws"), b"", "What is alpha?", ["First made-up answer.",
                                                                               "Second made-up answer."],
                        side={"answers": 0, "line": []})
        a1 = sha("First made-up answer.".encode())
        d2 = self.draws(os.path.join(L, "2", "draws"), b"pair one", "What is beta?", ["Third made-up answer."],
                        side={"answers": 1, "line": [{"n": 1, "answer_sha256": a1, "draw": "draw-1.json"}]})
        d3 = self.draws(os.path.join(L, "3", "draws"), b"graph text", "What is gamma?", ["Fourth made-up answer."],
                        side={"answers": 2, "line": [{"n": 1, "answer_sha256": a1, "draw": "draw-1.json"}]})
        return d1, d2, d3

    def test_two_answers_hash_checked(self):
        d1, _, _ = self.line()
        empty = os.path.join(self.tmp, "nothing")
        os.makedirs(empty)
        r = turns.import_turns([d1, empty])
        self.assertEqual(r["turns"], 2)
        self.assertEqual(r["left_out"]["no_manifest"], 1)
        self.assertEqual(r["left_out"]["refused_draws"], 1)
        rows = self.db().execute("SELECT kind, draw_index, blind, output_sha, packet FROM turn ORDER BY draw_index").fetchall()
        self.assertEqual([(k, i, b) for k, i, b, _, _ in rows], [("answer", 1, 1), ("answer", 2, 1)])
        self.assertEqual(rows[0][3], sha("First made-up answer.".encode()))
        self.assertEqual(self.db().execute("SELECT kind FROM txn WHERE seq=?", (r["seq"],)).fetchone()[0], "import")

    def test_hash_mismatch_refused(self):
        d = self.draws(os.path.join(self.tmp, "bad", "1", "draws"), b"", "What is delta?", ["A made-up answer."],
                       side={"answers": 0, "line": []}, bad=1)
        with self.assertRaises(Refused):
            turns.import_turns([d])
        self.assertEqual(self.db().execute("SELECT count(*) FROM turn").fetchone()[0], 0)

    def test_packet_rebuilt_and_graph_text_not_blind(self):
        d1, d2, d3 = self.line()
        r = turns.import_turns([d3, d2, d1])                 # order given does not matter
        c = self.db()
        t1 = c.execute("SELECT id FROM turn WHERE question_sha=? AND draw_index=1", (sha(b"What is alpha?"),)).fetchone()[0]
        p2, b2 = c.execute("SELECT packet, blind FROM turn WHERE question_sha=?", (sha(b"What is beta?"),)).fetchone()
        p3, b3 = c.execute("SELECT packet, blind FROM turn WHERE question_sha=?", (sha(b"What is gamma?"),)).fetchone()
        self.assertEqual(json.loads(p2), [t1])
        self.assertEqual(b2, 1)
        self.assertEqual(json.loads(p3), [t1])
        self.assertEqual(b3, 0)                              # its packet held a graph answer with no turn
        self.assertEqual([x["dir"] for x in r["redraw"]], [d3])

    def test_carried_answer_with_no_turn_not_blind(self):
        _, d2, _ = self.line()
        r = turns.import_turns([d2])
        self.assertEqual(r["blind"], 0)
        self.assertEqual(len(r["redraw"]), 1)

    def test_no_manifest_only_refused_and_drawer_left_out(self):
        empty = os.path.join(self.tmp, "nothing")
        os.makedirs(empty)
        dr = os.path.join(self.tmp, "drawer")
        os.makedirs(dr)
        with open(os.path.join(dr, "manifest.json"), "w") as fh:
            json.dump({"kind": "drawer", "packet_sha256": "x", "draws": [{"index": 1, "file": "draw-1.json"}]}, fh)
        with self.assertRaises(Refused) as cm:
            turns.import_turns([empty, dr])
        self.assertIn("questions_for_b6", str(cm.exception))

    def test_twice_refused(self):
        d1, _, _ = self.line()
        turns.import_turns([d1])
        with self.assertRaises(Refused):
            turns.import_turns([d1])
        self.assertEqual(self.db().execute("SELECT count(*) FROM turn").fetchone()[0], 2)

    def test_write_refuses_turn(self):
        with self.assertRaises(Refused):
            core.write([{"op": "row", "table": "turn", "key": {"id": "t1"}, "fields": {"kind": "answer"}}],
                       core.Actor(kind="principal", session="s-test", terminal=True))


if __name__ == "__main__":
    unittest.main()
