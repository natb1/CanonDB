"""lines.py over both records: at the notebook's, every act prints byte for byte what it printed before the store;
at the store, the same acts read the store's rows and print ops, which land by `principal write` and read back.
Every line here is invented."""

import contextlib
import hashlib
import io
import json
import os
import shutil
import signal
import sys
import tempfile
import unittest
from unittest import mock

import lines as tool
from hypo import lines, record
from support import fixture, run
from store import cli as store_cli, core, frozen, reads
from store_testkit import _attempt, actor, call, home
from test_store_frozen import COMPARED
from test_lines import OUTLINE, T, T1, Dir, rec, standard

SHARES = {"mornings": 0.5, "evenings": 0.2}
BLOCKS = [{"tab": "mornings", "block": "b1", "h": "other"}, {"tab": "mornings", "block": "b2", "h": "h2"}]


def records():
    """The standard lines, with a line of work, a child whose parent is no line, and one never ranked."""
    return standard() + [rec("w", kind="work", owed_by="session"), rec("g", parent="gone")]


def sound():
    return standard() + [rec("w", kind="work", owed_by="session"),
                         rec("h", flags={"touched": {"answer": "answers/0.md", "at": T}})]


# (name, the lines, the mode's words with none of the export's: %(file)s names a file of the export's directory)
ACTS = [
    ("check", sound, ["check"]),
    ("check faults", records, ["check"]),
    ("check graph", sound, ["check", "--graph", "%(graph)s"]),
    ("queue", sound, ["queue"]),
    ("moved", sound, ["moved", "--blocks", "%(blocks)s", "--at", T1]),
    ("moved outlines", sound, ["moved", "--outlines", "%(outlines)s", "--whole", "--at", T1]),
    ("orphans", records, ["orphans", "--at", T1]),
    ("unflag", sound, ["unflag", "h", "--kind", "touched", "--at", T1]),
    ("sweep", sound, ["sweep", "--answered", "a"]),
    ("close", sound, ["close", "b", "--sentence", "Settled.", "--by-answer", "answers/2.md", "--at", T1]),
    ("close evidence", sound, ["close", "w", "--evidence", "The build was merged.", "--at", T1]),
    ("close refused", sound, ["close", "b", "--at", T1]),
    ("reopen", sound, ["reopen", "e", "--at", T1]),
    ("touch-flag", sound, ["touch-flag", "b", "--answer", "answers/2.md", "--at", T1]),
    ("order", records, ["order", "--shares", "%(shares)s", "--queue-out", "%(queue)s", "--at", T1]),
    ("order plain", sound, ["order", "--at", T1]),
    ("override", sound, ["override", "--taken", "c", "--ground", "Sooner.", "--shares", "%(shares)s",
                         "--log", "%(log)s", "--at", T1]),
    ("override again", sound, ["override", "--taken", "c", "--ground", "Sooner.", "--shares", "%(shares)s",
                               "--log", "%(log)s", "--at", T1]),
    ("report", sound, ["report", "--log", "%(log)s"]),
    ("link", sound, ["link", "--parent", "b", "--child", "f", "--at", T1]),
    ("chunk", sound, ["chunk", "--shares", "%(shares)s", "--n", "2", "--at", T1]),
    ("decide keep", sound, ["decide", "b", "keep", "--at", T1]),
    ("decide merge", sound, ["decide", "a", "merge", "--into", "b", "--by-user-word", "One.", "--at", T1]),
    ("decide drop", sound, ["decide", "a", "drop", "--by-user-word", "Drop it.", "--at", T1]),
]


#: what a mode that weighs says at the store of a graph with nothing in it
OWN = "shares from the store's own graph; left out of it: 0 question(s), 0 edge(s)\n"


def files(d):
    os.makedirs(os.path.join(d.root, "o"), exist_ok=True)
    d.file("o/evenings.xml", OUTLINE)
    return {"graph": fixture("valid"), "blocks": d.file("blocks.json", BLOCKS), "outlines": d.file("o/x", "")[:-2],
            "shares": d.file("shares.json", SHARES), "queue": os.path.join(d.root, "queue.json"),
            "log": os.path.join(d.root, "log.jsonl")}


def as_files(words, d):
    """The words with the export's: its directory after the mode, its versions where the mode writes."""
    more = ["--versions", d.versions] if words[0] in tool.WRITING else []
    return [words[0], d.root] + words[1:] + more


def at_files(test, *words):
    """The tool with the record at the notebook: a home that holds no store."""
    empty = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, empty, True)
    with mock.patch.dict(os.environ, PRINCIPAL_HOME=empty):
        return run("lines.py", *words)


def printed(test):
    """What each act leaves at the notebook's record: exit, both streams and the files it wrote, as one digest."""
    out, log = {}, None
    for name, given, words in ACTS:
        d = Dir(test, given())
        at = files(d)
        if log is not None and name in ("override again", "report"):
            with open(at["log"], "w") as fh:
                fh.write(log)
        done = at_files(test, *as_files([w % at for w in words], d))
        left = []
        for key in ("queue", "log"):
            if os.path.exists(at[key]):
                with open(at[key]) as fh:
                    left.append(fh.read())
        if name == "override":
            log = left[-1]
        text = json.dumps([done.returncode, done.stdout, done.stderr, left]).replace(d.root, "ROOT")
        out[name] = hashlib.sha256(text.encode()).hexdigest()[:16]
    return out


#: printed by the tools as they stood before the store, with LINES_GOLDEN=1
GOLDEN = {
    "check": "170f1cd8af90717b",
    "check faults": "4476d11a7eef1943",
    "check graph": "d6ddde254df24723",
    "queue": "05f3e866d5e3a226",
    "moved": "7b552fb2d2857b5f",
    "moved outlines": "81a28e8a73990696",
    "orphans": "0265523b77448499",
    "unflag": "494a0a653c369af1",
    "sweep": "cf6b9dde92f535fa",
    "close": "d24f7ee50cef2644",
    "close evidence": "6361d5532af3d5a4",
    "close refused": "f707265a32b432e7",
    "reopen": "e881eb8546573f28",
    "touch-flag": "58a2502c0534b052",
    "order": "a8f6c34021e24cd7",
    "order plain": "2b3f7ac97f11c4b6",
    "override": "08ae17bb32ece463",
    "override again": "d9f7a10a8e305f08",
    "report": "ad00e415b39f6e00",
    "link": "c00519269b629c50",
    "chunk": "78f74c72f82c9240",
    "decide keep": "632b6f94452fac87",
    "decide merge": "f9461821d8d79fd4",
    "decide drop": "232e6d35aacad3c1"
}


class AtFiles(unittest.TestCase):
    maxDiff = None

    def test_every_act_prints_what_it_printed(self):
        self.assertEqual(printed(self), GOLDEN)

    def test_every_mode_is_run(self):
        self.assertEqual({w[0] for _, _, w in ACTS}, modes(False))
        self.assertEqual(modes(True) - modes(False), {"open", "round", "late"})


def modes(store):
    return set(tool._parser(store)._subparsers._group_actions[0].choices)


def laid(old, new):
    """The page's own `update`, written again here: an object into an object, anything else in its place."""
    for k, v in new.items():
        if isinstance(v, dict) and isinstance(old.get(k), dict):
            laid(old[k], v)
        else:
            old[k] = v
    return old


class Store(unittest.TestCase):
    maxDiff = None

    def put(self, given):
        """A made-up store holding the lines as the import leaves them; the calls are the sitting's."""
        self.h = home(self)

        def apply(t):
            for r in given:
                t.put("line", {"owner": core.DEFAULT_OWNER, "id": r["id"]},
                      {"state": r["state"], "body": r, "seq": t.seq})
            t.put("line", {"owner": core.DEFAULT_OWNER, "id": "dictated"}, {"state": "open", "body": {}, "seq": t.seq})
        _attempt(self.h, "import", {"made": "up"}, apply)
        self.as_kind("sitting")
        self.d = Dir(self, [])
        self.at = files(self.d)

    def as_kind(self, kind):
        os.environ["PRINCIPAL_CALL"] = call(self.h, kind)["PRINCIPAL_CALL"]          # home() restores it

    def cli(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = store_cli.main(list(words))
        return code, out.getvalue(), err.getvalue()

    def ops(self, *words, code=0):
        got = self.cli("ops", "lines", *[w % self.at for w in words])
        self.assertEqual(got[0], code, got)
        return json.loads(got[1]) if code == 0 else got[2]

    def write(self, doc, code=0):
        got = self.cli("write", "--from", self.d.file("ops.json", doc))
        self.assertEqual(got[0], code, got)
        return got[2]

    def do(self, *words):
        out = self.ops(*words)
        self.write(out)
        return out

    def query(self, sql, *args):
        c = core.open_store(self.h, "ro")
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def rows(self):
        return {i: (s, json.loads(b)) for i, s, b in self.query("SELECT id, state, body FROM line WHERE id<>'dictated'")}


class EveryAct(Store):
    def test_each_prints_and_leaves_what_the_export_and_its_updates_do(self):
        """The order, the queue and all else printed is the same over rows as over documents, and the ops, written,
        leave each row the document the page's updates would have left. `moved` reads other ground at the store
        (test_store_order); a mode that weighs, with neither --shares nor --graph, says what its own graph left out."""
        landed = set()
        for name, given, words in ACTS:
            if words[0] in ("override", "report", "moved"):
                continue
            with self.subTest(name):
                d = Dir(self, given())
                at = files(d)
                then = at_files(self, *as_files([w % at for w in words], d))
                self.put(given())
                code, out, err = self.cli("ops", "lines", *[w % self.at for w in words])
                own = words[0] in ("check", "order") and not {"--shares", "--graph"} & set(words)
                self.assertEqual((code, err), (then.returncode, (OWN if own else "") + then.stderr))
                if words[0] == "check":
                    was = then.stdout.replace("project, or check with --graph to take it from its anchors' tabs",
                                              "project") if own else then.stdout
                    self.assertEqual([x for x in out.replace("no anchor's tab is in a project of the graph, ", "" if own
                                      else "no anchor's tab is in a project of the graph, ").splitlines()
                                      if "row(s)" not in x], was.splitlines())
                    self.assertIn("WARN 1 row(s) of the store's lines carry no page's line", out)
                    continue
                if code:
                    self.assertEqual(out, "")
                    continue
                old, new = json.loads(then.stdout), json.loads(out)
                writes = old if isinstance(old, list) else old.pop("writes", None)
                ops = new.pop("ops", None)
                self.assertEqual(new, {} if isinstance(old, list) else old)
                self.assertEqual(ops is None, writes is None)
                if os.path.exists(at["queue"]):
                    with open(at["queue"]) as a, open(self.at["queue"]) as b:
                        self.assertEqual(a.read(), b.read())
                docs = {r["id"]: r for r in given()}
                for w in writes or []:
                    laid(docs[w["doc_id"]], w["data"])
                if ops:
                    self.write({"ops": ops})
                    landed.add(words[0])
                self.assertEqual(self.rows(), {i: (r["state"], r) for i, r in docs.items()})
        self.assertEqual(landed, set(tool.WRITING) - {"moved"})


class Late(Store):
    """`late` over the JSON a real `switch revs compare` made (test_store_frozen holds COMPARED to it)."""
    ROWS = [(k, r) for k in ("changed", "gone", "new") for r in json.loads(COMPARED)[k]]

    def late(self, got, code=0, at=T1):
        path = got if isinstance(got, str) else self.d.file("compared.json", got)
        done = self.cli("ops", "lines", "late", "--compare", path, "--at", at)
        self.assertEqual(done[0], code, done)
        return (json.loads(done[1])["ops"] if code == 0 else done[1]), done[2]

    def anew(self):
        """The compare made again now: `open` as the store has it."""
        got = json.loads(COMPARED)
        c = core.open_store(self.h, "ro")
        try:
            for k in ("changed", "gone", "new"):
                for r in got[k]:
                    r["open"] = frozen._stands(c, r["line"])
        finally:
            c.close()
        return got

    def test_a_line_for_each_and_then_none(self):
        self.put(sound())
        ops, err = self.late(json.loads(COMPARED))
        self.assertEqual(err, "late: 4 op(s), 2 changed, 1 gone, 1 new; 0 with a line already, no op\n")
        self.assertEqual([(o["table"], o["key"], o["fields"]["state"], "if_seq" in o) for o in ops],
                         [("line", {"id": r["line"]}, "open", False) for _, r in self.ROWS])
        for op, (change, r) in zip(ops, self.ROWS):
            body = op["fields"]["body"]
            self.assertEqual(body["late"], {"change": change, "node": r["node"], "side": r["side"],
                                            "rev_was": r["rev_was"], "rev": r["rev"]})
            for word in (r["node"], r["side"], r["rev_was"], r["rev"], r["name"]):
                self.assertIn(word or "", body["title"])
            self.assertNotIn("None", body["title"])
            self.assertEqual((body["opened_at"], body["touched_at"]), (T1, T1))
        self.write({"ops": ops})
        self.assertEqual(set(self.rows()), {r["id"] for r in sound()} | {r["line"] for _, r in self.ROWS})
        self.assertEqual(self.late(self.anew()),
                         ([], "late: 0 op(s), 0 changed, 0 gone, 0 new; 4 with a line already, no op\n"))
        self.assertIn("compare again", self.late(json.loads(COMPARED), 1)[1])         # the old compare, run again
        out = self.do("order", "--at", T1)                                          # they are lines like any other
        late = {r["line"] for _, r in self.ROWS}
        self.assertLessEqual(late, {x["id"] for x in out["session_work"]})
        self.assertFalse(late & {x["id"] for x in out["order"]})
        first = self.ROWS[0][1]["line"]
        self.do("close", first, "--evidence", "Read against the store.", "--at", T1)
        self.assertEqual(self.rows()[first][0], "closed")
        self.assertEqual(self.late(self.anew())[0], [])                               # closed, it still stands

    def test_only_those_not_open(self):
        self.put(sound())
        got = json.loads(COMPARED)
        got["changed"][0]["open"] = got["new"][0]["open"] = True
        ops, err = self.late(got)
        self.assertEqual([o["key"]["id"] for o in ops], [got["changed"][1]["line"], got["gone"][0]["line"]])
        self.assertIn("1 changed, 1 gone, 0 new; 2 with a line already", err)

    def test_no_name_is_said_of_a_side_that_has_none(self):
        self.put([])
        got = json.loads(COMPARED)
        got["changed"][0]["name"] = "PLANTED"
        out, err = self.late(got, 64)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("USAGE: "), err)
        self.assertNotIn("PLANTED", err)
        got["changed"][0]["name"], got["changed"][1]["name"] = None, None              # and none is looked up
        self.assertIn("the tab beta, side user, changed", json.dumps(self.late(got)[0]))

    def test_a_file_of_another_shape(self):
        self.put([])
        def but(fn):
            got = json.loads(COMPARED)
            fn(got)
            return got
        for n, got in enumerate((
                [], {}, {"ok": True, "saved": 4}, but(lambda g: g.pop("new")), but(lambda g: g.update(ok=False)),
                but(lambda g: g["gone"][0].pop("open")), but(lambda g: g["gone"][0].update(more=1)),
                but(lambda g: g["gone"][0].update(rev="2")), but(lambda g: g["changed"][0].update(rev=None)),
                but(lambda g: g["new"][0].update(rev_was="2")), but(lambda g: g["new"][0].update(side="other")),
                but(lambda g: g["new"][0].update(line="b")), but(lambda g: g["new"][0].update(open=0)),
                but(lambda g: g["new"].append(g["new"][0])),
                self.d.file("cut.json", COMPARED[:-9]), os.path.join(self.d.root, "none.json"))):
            with self.subTest(n):
                out, err = self.late(got, 64)
                self.assertEqual((out, err[:7]), ("", "USAGE: "))
                self.assertNotIn(self.d.root, err)

    def test_who_and_when(self):
        self.put([])
        self.assertIn("--at", self.late(json.loads(COMPARED), 1, at="today")[1])
        self.as_kind("bootstrap")
        self.assertIn("may not write line", self.late(json.loads(COMPARED), 4)[1])
        self.as_kind("dictate")                                                      # as `open`: it writes a line's row
        self.assertEqual(len(self.late(json.loads(COMPARED))[0]), 4)


class AtStore(Store):
    NEW = {"id": "l203001020304", "title": "Mornings", "kind": "question", "state": "open", "children": [],
           "anchors": []}

    def test_open_touch_close_reopen_order(self):
        self.put(sound())
        lid = self.NEW["id"]
        self.do("open", "--line", self.d.file("new.json", self.NEW), "--at", T)
        self.assertEqual(self.rows()[lid], ("open", dict(self.NEW, opened_at=T, touched_at=T)))
        self.do("touch-flag", lid, "--answer", "answers/2.md", "--at", T1)
        self.do("close", lid, "--sentence", "Settled.", "--by-answer", "answers/2.md", "--at", T1)
        state, body = self.rows()[lid]
        self.assertEqual((state, body["state"], body["closed_by"]["sentence"]), ("closed", "closed", "Settled."))
        self.assertNotIn(lid, [x["id"] for x in reads.lines(core.open_store(self.h, "ro"), actor("sitting"))["lines"]])
        self.do("reopen", lid, "--at", T1)
        state, body = self.rows()[lid]
        self.assertEqual((state, body["closed_by"], body["title"]), ("open", None, "Mornings"))
        self.assertEqual(body["flags"], {"touched": {"answer": "answers/2.md", "at": T1}})
        out = self.do("order", "--at", T1)
        self.assertEqual([self.rows()[x["id"]][1]["rank"] for x in out["order"]], list(range(1, len(out["order"]) + 1)))
        self.assertEqual(self.ops("order", "--at", T1)["ops"], [])
        kinds = {k for (k,) in self.query("SELECT actor FROM txn WHERE kind='write'")}
        self.assertTrue(kinds and all("sitting" in k for k in kinds), kinds)

    def test_a_line_moved_since_is_stale(self):
        self.put(sound())
        old = self.ops("touch-flag", "b", "--answer", "answers/2.md", "--at", T1)
        self.do("close", "b", "--sentence", "Settled.", "--by-answer", "answers/2.md", "--at", T1)
        before = self.rows()
        self.assertIn("STALE", self.write(old, code=3))
        self.assertEqual(self.rows(), before)

    def test_a_flag_of_one_kind_leaves_the_others_standing(self):
        moved = {"anchors": [], "at": T}
        self.put([rec("b", flags={"ground-moved": moved})])
        self.do("touch-flag", "b", "--answer", "answers/2.md", "--at", T1)
        self.assertEqual(self.rows()["b"][1]["flags"],
                         {"ground-moved": moved, "touched": {"answer": "answers/2.md", "at": T1}})

    def test_open_refuses(self):
        self.put(sound())
        for doc, word in ((dict(self.NEW, id="b"), "there is a line b already"),
                          (dict(self.NEW, id="dictated"), "there is a line dictated already"),
                          (dict(self.NEW, state="put"), "opened open"),
                          (dict(self.NEW, kind="wish"), "kind is not one of"),
                          (dict(self.NEW, parent="b"), "does not list it"),
                          (dict(self.NEW, id=None), "is not an id"),
                          ([], "is not an object")):
            self.assertIn(word, self.ops("open", "--line", self.d.file("n.json", doc), "--at", T, code=1))

    def test_a_row_that_does_not_agree_with_itself_is_a_fault(self):
        self.put(sound())
        self.write({"ops": [{"op": "row", "table": "line", "key": {"id": "b"}, "fields": {"state": "closed"},
                             "if_seq": self.query("SELECT seq FROM line WHERE id='b'")[0][0]}]})
        self.assertIn("its row's state 'closed' is not its body's 'open'", self.ops("order", "--at", T1, code=1))

    def test_rounds(self):
        self.put(sound())

        def rounds():
            return {i: (s, json.loads(b)) for i, s, b in self.query("SELECT id, state, body FROM line_round")}
        self.do("round", "--line", "b", "--state", "drafted", "--body", self.d.file("r.json", {"aim": "x"}))
        self.do("round", "--line", "dictated", "--state", "open", "--id", "first")
        self.assertEqual(rounds(), {"r1": ("drafted", {"aim": "x"}), "first": ("open", {})})
        old = self.ops("round", "--line", "b", "--id", "r1", "--state", "answered")
        self.do("round", "--line", "b", "--id", "r1", "--state", "asked", "--body", self.d.file("r.json", {"n": 1}))
        self.assertEqual(rounds()["r1"], ("asked", {"aim": "x", "n": 1}))
        self.assertIn("STALE", self.write(old, code=3))
        self.assertEqual(self.ops("round", "--line", "b", "--state", "open")["ops"][0]["key"]["id"], "r2")
        self.assertIn("no line zz", self.ops("round", "--line", "zz", "--state", "open", code=1))
        self.assertIn("takes no new round", self.ops("round", "--line", "e", "--state", "open", code=1))

    def test_a_round_under_a_verdict_is_only_closed(self):
        for state in ("held", "refused", "leak"):
            self.put(sound())
            _attempt(self.h, "import", {"verdict": state}, lambda t: t.put(
                "line_round", {"owner": core.DEFAULT_OWNER, "line": "b", "id": "r1"}, {"state": state, "seq": t.seq}))
            self.assertIn("it can only be closed",
                          self.ops("round", "--line", "b", "--id", "r1", "--state", "asked", code=1))
            self.do("round", "--line", "b", "--id", "r1", "--state", "closed")

    def test_the_override_is_a_row_and_the_report_reads_it(self):
        self.put(sound())
        words = ["override", "--taken", "c", "--ground", "Sooner.", "--shares", "%(shares)s", "--at", T1]
        d = Dir(self, sound())
        at = files(d)
        then = json.loads(at_files(self, *as_files([w % at for w in words], d), "--log", at["log"]).stdout)
        self.assertEqual(self.do(*words)["override"], then["appended"])
        again = self.ops(*words)
        self.assertEqual((again["override"], again["ops"]), (None, []))
        self.do("override", "--taken", "f", "--ground", "Later.", "--shares", "%(shares)s", "--at", T)
        got = self.ops("report")
        self.assertEqual([e["taken"] for e in got["entries"]], ["c", "f"])           # as written, not by their time
        self.assertEqual(self.ops("report", "--log", at["log"]), json.loads(
            at_files(self, "report", d.root, "--log", at["log"]).stdout))

    def test_who_may(self):
        self.put(sound())
        new = self.d.file("new.json", self.NEW)
        for kind in ("dictate", "anticipate", "bootstrap"):
            self.as_kind(kind)
            self.assertIn("may not read what a line says", self.ops("queue", code=4))
        self.assertIn("may not write line", self.ops("open", "--line", new, "--at", T, code=4))
        self.assertIn("may not write line_round", self.ops("round", "--line", "b", "--state", "open", code=4))
        self.as_kind("dictate")
        self.do("open", "--line", new, "--at", T)
        self.do("round", "--line", self.NEW["id"], "--state", "open")
        os.environ.pop("PRINCIPAL_CALL")
        done = run("lines.py", "queue", stdin="")
        self.assertEqual((done.returncode, done.stdout), (4, ""))
        self.assertIn("run it as `principal ops lines", done.stderr)

    def test_a_record_that_cannot_be_told_prints_nothing(self):
        self.put(sound())
        core.merge_state({"record": "files"}, self.h)
        for words in (["queue"], ["queue", self.d.root], ["close", "b", "--at", T]):
            done = run("lines.py", *words)
            self.assertEqual((done.returncode, done.stdout), (2, ""))
            self.assertTrue(done.stderr.startswith("RECORD-FAULT differs"), done.stderr)

    def test_with_the_record_at_files_the_store_is_not_read(self):
        self.put([])
        record.set_made_up(self.h, "files")
        d = Dir(self, sound())
        code, out, err = self.cli("ops", "lines", "touch-flag", d.root, "b", "--answer", "answers/2.md", "--versions",
                                  d.versions, "--at", T1)
        self.assertEqual((code, json.loads(out)[0]["if_version"]), (0, 11), err)


class Ground(unittest.TestCase):
    """`ground_of_rows`: the store's blocks by the node's id and by each alias of it."""

    def test_a_ring_of_aliases_ends_and_names_no_node(self):
        def late(*_):
            raise AssertionError("a ring of aliases is followed for ever")
        before = signal.signal(signal.SIGALRM, late)
        self.addCleanup(signal.signal, signal.SIGALRM, before)
        self.addCleanup(signal.setitimer, signal.ITIMER_REAL, 0)
        signal.setitimer(signal.ITIMER_REAL, 5)
        blocks, aside = lines.ground_of_rows(
            [(1, "mornings", "user", "live")], [(1, 0, "user", "Early.")],
            [("a", "b"), ("b", "a"), ("self", "self"), ("into", "a"),                  # rings, and a way into one
             ("older", "old"), ("old", "mornings")])
        h = hashlib.sha256(b"Early.").hexdigest()
        want = [e for tab in ("mornings", "older", "old") for e in ({"tab": tab}, {"tab": tab, "block": "thesis:0", "h": h})]
        self.assertEqual((blocks, aside), (want, set()))


if os.environ.get("LINES_GOLDEN"):                       # run once over the tools as they stood before the store
    class AtFiles(unittest.TestCase):                    # noqa: F811
        def test_print(self):
            sys.__stdout__.write(json.dumps(printed(self), indent=4))

if __name__ == "__main__":
    unittest.main()
