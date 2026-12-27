"""lines.py at the store with nothing handed in: the shares and the roots from the store's own graph (CODE-C-DESIGN §8),
and the ground from its theses. Every node and line here is invented."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import unittest

from hypo import lines, share, model
from store import core, owing, paths, rank, transfer
from store_testkit import call
from test_lines import T, T1, Dir, rec
from test_ops_lines import Store, at_files

OWN = core.DEFAULT_OWNER
#: id: (side, project, root, pressure, what it raises)
NODES = {"alpha": ("user", "p1", 1, 0, ["beta", "gamma", "trad"]), "beta": ("user", "p1", 0, 2, ["delta", "eps"]),
         "gamma": ("user", "p1", 0, 0, ["delta"]), "delta": ("user", "p1", 0, 0, []), "eps": ("user", "p1", 0, 1, []),
         "omega": ("user", "p2", 1, 0, ["psi"]), "psi": ("user", "p2", 0, 0, []),
         "trad": ("tradition", "p1", 0, 0, [])}
#: the machine's: one entry before every other by name, one raised by the user's root and heavy, one raising the user's
PLANTED = {"aaa": ("ai", "p1", 1, 0, ["delta", "zed"]), "zed": ("ai", "p1", 0, 9, [])}
WEIGH = (["order", "--at", T1], ["chunk", "--n", "3", "--at", T1],
         ["override", "--taken", "l-eps", "--ground", "Sooner.", "--at", T1], ["check"])


def h(text):
    return hashlib.sha256(text.encode()).hexdigest()


def to(tab, block="thesis:0", **more):
    return {"tab": tab, "block": block, "words": "Words.", **more}


def on_each():
    """A line on every node of the user's side, one on two, one on none, and one of work."""
    return [rec("l-" + n, anchors=[{"tab": n, "words": "Words."}]) for n in NODES if n != "trad"] + [
        rec("two", anchors=[{"tab": "beta", "words": "w"}, {"tab": "psi", "words": "w"}]),
        rec("none", project="p2"), rec("w", kind="work", owed_by="session", anchors=[{"tab": "psi", "words": "w"}])]


class World(Store):
    def sql(self, *statements):
        c = sqlite3.connect(paths.db(self.h))
        with c:
            for s in statements:
                c.execute(*((s,) if isinstance(s, str) else s))
        c.close()

    def nodes(self, made):
        for n, (side, project, root, pressure, _) in made.items():
            self.sql(("INSERT INTO node(owner, id, side, project, kind, state, party, pressure, answerer, question, body,"
                      " root, extra) VALUES(?,?,?,?,?,'held',?,?,?,?,'a body',?,?)",
                      (OWN, n, side, project, "root" if root else "definitional",
                       "an old party" if side == "tradition" else None, str(pressure),
                       {"user": "principal", "ai": "ai"}.get(side), "what is %s" % n, root,
                       json.dumps({"tab": "tab-" + n}))),
                     ("INSERT INTO thesis(node, ord, title, text, state) SELECT rid, 0, ?, ?, 'held' FROM node WHERE id=?",
                      (n + " holds", "Words of %s." % n, n)))
        for n, row in made.items():
            for k in row[4]:
                self.edge(n, k)

    def edge(self, src, dst, n=[0]):
        n[0] += 1
        kind = "tradition" if dst == "trad" else "term"
        self.sql(("INSERT INTO edge(src, thesis, kind, dst, relation, title, cue, ord) SELECT a.rid, 0, ?, b.rid, ?,"
                  " 'a clause', 'a cue', ? FROM node a, node b WHERE a.id=? AND b.id=?",
                  (kind, "support" if kind == "tradition" else "", n[0], src, dst)))

    def recorded(self, doc):
        """A write of the user's side: a recorder's, as a helper of the sitting's; the lines stay the sitting's."""
        was = os.environ["PRINCIPAL_CALL"]
        os.environ["PRINCIPAL_CALL"] = call(self.h, "recorder", agent_id="rec-1")["PRINCIPAL_CALL"]
        try:
            self.write(doc)
        finally:
            os.environ["PRINCIPAL_CALL"] = was

    def leaves_a_child(self, write):
        """`mid` withdrawn with its raiser's term, over the living node it alone raises: refused, whoever writes it."""
        with self.assertRaisesRegex(Exception, r"one-root: .*\(aa-kid\)"):
            write({"ops": [{"op": "withdraw_node", "node": "mid", "reason": "made up", "if_seq": 0},
                           {"op": "unedge", "src": "alpha", "dst": "mid", "kind": "term", "if_seq": 0}]})

    def world(self, given):
        self.put(given)
        self.nodes(NODES)

    def plant(self):
        self.nodes(PLANTED)
        self.edge("alpha", "zed")

    def shares(self):
        return {x["id"]: x["share"] for k in ("order", "session_work") for x in self.ops("order", "--at", T1)[k]}

    def by_hand(self):
        """The export with the machine's rows taken out here, not by the store's code."""
        path = os.path.join(self.d.root, "graph.json")
        if os.path.exists(path):
            os.remove(path)
        transfer.export_graph(path)
        with open(path, encoding="utf-8") as fh:
            G = json.load(fh)
        G["questions"] = [q for q in G["questions"] if q["id"] not in PLANTED]
        for q in G["questions"]:
            for t in q["theses"]:
                for k in ("terms", "mentions"):
                    t[k] = [e for e in t.get(k, []) if e["to"] not in PLANTED]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(G, fh)
        return path


class Order(World):
    def test_the_shares_are_ranks(self):
        """rank.py's shares, over the store's rows, are those the order weighs by."""
        self.world(on_each())
        self.plant()
        c = core.open_store(self.h, "ro")
        try:
            want = {n: s for (n,), s in ((c.execute("SELECT id FROM node WHERE rid=?", (r,)).fetchone(), s)
                                         for r, s in rank.shares(c, ("user",)).items())}
            r = model._Reader()
            got = share.shares(model.Graph.read(r, transfer.graph_of(c, ("user", "tradition"))[0]))
        finally:
            c.close()
        self.assertEqual(r.problems, [])
        self.assertEqual(set(want), set(NODES) - {"trad"})
        self.assertEqual({k: round(v, 9) for k, v in got.items()}, {k: round(v, 9) for k, v in want.items()})
        self.assertGreater(len({round(v, 6) for v in want.values()}), 3)
        told = self.shares()
        for n in want:
            self.assertAlmostEqual(told["l-" + n], want[n], 5)
        self.assertAlmostEqual(told["two"], want["beta"] + want["psi"], 5)

    def test_a_planted_node_moves_no_number(self):
        self.world(on_each())
        before = [self.cli("ops", "lines", *w) for w in WEIGH]
        self.plant()
        after = [self.cli("ops", "lines", *w) for w in WEIGH]
        for was, now in zip(before, after):
            self.assertTrue(was[:2] == now[:2], (was[2], now[2], len(was[1]), len(now[1])))
        for (_, _, was), (_, _, now) in zip(before, after):                          # said once each, and nothing else
            self.assertEqual(was, "shares from the store's own graph; left out of it: 0 question(s), 0 edge(s)\n")
            self.assertEqual(now, "shares from the store's own graph; left out of it: 2 question(s), 1 edge(s)\n")

    def test_as_over_an_exported_graph(self):
        """Every mode that weighs, with nothing handed in, prints what it prints with `--graph` on an export the
        machine's rows are taken out of; and the order at the notebook's record, on that graph, is the same."""
        self.world(on_each() + [rec("stray", anchors=[{"tab": "nowhere", "words": "w"}]), rec("odd", project="p9")])
        self.plant()
        graph = self.by_hand()
        for words in WEIGH:
            with self.subTest(words[0]):
                own, given = self.cli("ops", "lines", *words), self.cli("ops", "lines", *words, "--graph", graph)
                self.assertEqual(own[:2], given[:2])
                self.assertEqual((own[0], given[2]), (0, ""))
        d = Dir(self, [b for _, b in self.rows().values()])
        then = json.loads(at_files(self, "order", d.root, "--versions", d.versions, "--graph", graph, "--at", T1).stdout)
        now = self.ops("order", "--at", T1)
        self.assertEqual({k: now[k] for k in ("order", "session_work", "queue")},
                         {k: then[k] for k in ("order", "session_work", "queue")})
        self.assertFalse(any(x["provisional"] for x in now["order"] if x["id"] == "l-eps"))
        self.write(now)
        self.assertEqual(self.ops("order", "--at", T1)["ops"], [])

    def test_a_project_of_two_entries_is_said(self):
        """A node withdrawn would leave what it raised with no raiser: the write is refused. A store that holds such a
        node from before: by its name it may stand as the project's root, and the shares are then not the notebook's. The
        share code is as it was; the order says what it stands on."""
        self.world(on_each())
        self.nodes({"aa-kid": ("user", "p1", 0, 0, []), "mid": ("user", "p1", 0, 0, ["aa-kid"])})
        self.edge("alpha", "mid")
        self.assertNotIn("WARN", self.cli("ops", "lines", "order", "--at", T1)[2])
        self.leaves_a_child(self.recorded)
        self.assertNotIn("WARN", self.cli("ops", "lines", "order", "--at", T1)[2])
        self.sql("UPDATE node SET state='withdrawn' WHERE id='mid'")
        err = self.cli("ops", "lines", "order", "--at", T1)[2]
        self.assertIn("WARN the project p1 has 2 entries (aa-kid, alpha): the first is taken as its root", err)
        self.assertEqual(err.count("WARN"), 1)

    def test_shares_handed_in_are_the_ones_taken(self):
        self.world(on_each())
        given = self.d.file("s.json", {"eps": 0.9})
        code, out, err = self.cli("ops", "lines", "order", "--shares", given, "--at", T1)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["order"][0]["id"], "l-eps")

    def test_a_thesis_of_the_other_side_is_said(self):
        self.world(on_each())
        self.sql("UPDATE thesis SET side='ai' WHERE node=(SELECT rid FROM node WHERE id='beta')")
        self.assertIn("0 question(s), 2 edge(s), 1 thesis(es)\n", self.cli("ops", "lines", "order", "--at", T1)[2])

    def test_a_graph_that_cannot_be_read_orders_nothing(self):
        self.world(on_each())
        self.sql("UPDATE node SET pressure='heavy' WHERE id='eps'")
        queue = os.path.join(self.d.root, "q.json")
        with open(queue, "w") as fh:
            fh.write("[]")
        code, out, err = self.cli("ops", "lines", "order", "--queue-out", queue, "--at", T1)
        self.assertEqual((code, out, os.path.exists(queue)), (1, "", False))
        self.assertIn("ERROR shape:", err)
        self.assertIn("REFUSED: the graph cannot be read", err)

    @unittest.skipUnless(shutil.which("jq"), "no jq here")
    def test_the_switch_nights_comparison_reads_both(self):
        self.world(on_each())
        graph = self.by_hand()
        d = Dir(self, [b for _, b in self.rows().values()])
        a = at_files(self, "order", d.root, "--versions", d.versions, "--graph", graph, "--at", T1).stdout
        b = self.cli("ops", "lines", "order", "--at", T1)[1]
        got = [subprocess.run(["jq", "-r", '(.order,.session_work)[]|"\\(.id) \\(.share) \\(.weight)"'], input=x,
                              capture_output=True, text=True, check=True).stdout for x in (a, b)]
        self.assertEqual(got[0], got[1])
        self.assertEqual(len(got[0].splitlines()), len(on_each()))


class Ground(World):
    def moved(self):
        out = self.ops("moved", "--at", T1)
        if out["ops"]:
            self.write(out)
        return {x["id"]: x["anchors"] for x in out["moved"]}, out["unjudged_anchors"], len(out["ops"])

    def set_text(self, node, text):
        self.recorded({"ops": [{"op": "thesis", "node": node, "ord": 0, "fields": {"text": text}, "if_seq":
                             self.query("SELECT seq FROM node WHERE id=?", node)[0][0]}]})

    def test_a_changed_thesis_flags_its_line(self):
        a, b = to("alpha", h=h("Words of alpha.")), to("beta", h=h("Words of beta."))
        self.world([rec("a", anchors=[a]), rec("b", anchors=[b])])
        self.assertEqual(self.moved(), ({}, 0, 0))
        self.set_text("alpha", "Other words.")
        hit = {"a": [{"tab": "alpha", "block": "thesis:0", "was": h("Words of alpha."), "now": h("Other words.")}]}
        self.assertEqual(self.moved(), (hit, 0, 1))
        self.assertEqual(self.rows()["a"][1]["flags"]["ground-moved"]["anchors"], hit["a"])
        self.assertEqual(self.moved(), (hit, 0, 0))                                    # not written twice
        self.do("unflag", "a", "--kind", "ground-moved", "--at", T1)
        self.assertEqual(self.rows()["a"][1]["anchors"], [dict(a, h=h("Other words."))])
        self.assertEqual(self.moved(), ({}, 0, 0))

    def test_a_page_anchor_is_neither_moved_nor_unflagged(self):
        old = [to("alpha", "b1", h="h1"), to("no-such-tab", "b2", h="h2"), {"tab": "alpha", "words": "w"}]
        flag = {"ground-moved": {"anchors": [], "at": T}}
        self.world([rec("a", anchors=old, flags=flag)])
        self.assertEqual(self.moved(), ({}, 3, 0))                                     # counted, not passed in silence
        self.do("unflag", "a", "--kind", "ground-moved", "--at", T1)
        self.assertEqual(self.rows()["a"][1]["anchors"], old)
        self.assertEqual(lines.STORE_BLOCK.pattern, owing.ANCHOR_BLOCK.pattern)

    def test_the_machines_is_no_ground(self):
        """A node of its side, an alias of one, and its answer on a node of the user's: never moved, never gone."""
        mine = [to("zed", h="0"), to("old-zed", h="0"), to("beta", "thesis:1", h="0")]
        self.world([rec("a", anchors=mine, flags={"ground-moved": {"anchors": [], "at": T}})])
        self.plant()
        self.sql(("INSERT INTO alias(owner, old, new) VALUES(?, 'old-zed', 'zed')", (OWN,)),
                 "INSERT INTO thesis(node, ord, title, text, side) SELECT rid, 1, 't', 'x', 'ai' FROM node WHERE id='beta'")
        self.assertEqual(self.moved(), ({}, 3, 0))
        self.do("unflag", "a", "--kind", "ground-moved", "--at", T1)
        self.assertEqual(self.rows()["a"][1]["anchors"], mine)

    def test_what_is_gone(self):
        """A thesis taken off, a node withdrawn, a tab that never was; a node renamed is not gone."""
        self.world([rec("a", anchors=[to("beta", "thesis:7", h="0")]), rec("b", anchors=[to("gamma", h=h("Words of gamma."))]),
                    rec("c", anchors=[to("nowhere", h="0")]), rec("d", anchors=[to("was-eps", h=h("Words of eps."))])])
        self.sql(("INSERT INTO alias(owner, old, new) VALUES(?, 'was-eps', 'mid'), (?, 'mid', 'eps')", (OWN, OWN)))
        self.recorded({"ops": [{"op": "withdraw_node", "node": "gamma", "reason": "made up", "if_seq":
                             self.query("SELECT seq FROM node WHERE id='gamma'")[0][0]},
                               {"op": "unedge", "src": "alpha", "dst": "gamma", "kind": "term", "if_seq":
                                self.query("SELECT seq FROM node WHERE id='alpha'")[0][0]}]})
        got, blind, n = self.moved()
        self.assertEqual(({k: v[0].get("tab_gone", False) for k, v in got.items()}, blind, n),
                         ({"a": False, "b": False, "c": True}, 0, 3))
        self.assertTrue(all(v[0]["now"] is None for v in got.values()))
        for lid in got:
            self.do("unflag", lid, "--kind", "ground-moved", "--at", T1)
            self.assertTrue(self.rows()[lid][1]["anchors"][0]["gone"])
        self.assertEqual(self.moved(), ({}, 0, 0))

    def test_an_anchor_with_no_fingerprint_is_counted(self):
        self.world([rec("a", anchors=[to("alpha")])])
        self.assertEqual(self.moved(), ({}, 1, 0))

    def test_another_flag_is_cleared_without_the_ground(self):
        self.world([rec("a", anchors=[to("alpha", h="0")], flags={"touched": {"answer": "answers/0.md", "at": T}})])
        self.do("unflag", "a", "--kind", "touched", "--at", T1)
        self.assertEqual(self.rows()["a"][1]["anchors"], [to("alpha", h="0")])

    def test_a_pages_blocks_are_not_taken(self):
        self.world([rec("a")])
        for more in (["--blocks", "x"], ["--outlines", "x"], ["--whole"]):
            self.assertIn("unrecognized", self.ops("moved", *more, "--at", T1, code=2))


if __name__ == "__main__":
    unittest.main()
