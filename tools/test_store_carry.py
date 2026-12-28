"""The carry (store/carry.py): late local changes brought onto rows, the state files listed, compared, written back.

A made-up home: two projects' state directories, an open sitting with a seal, a note and a rows file, launches. The
import is made up as well: the import's own sweep and rows, in one attempt, with the keys it leaves. No model.

Run: cd tools && python3 -m unittest test_store_carry"""
import hashlib
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import atomic, board as hboard, brief, inhand as hinhand, record  # noqa: E402
from store import board_rows, carry, cli, core, doc_rows, first_import, inhand_rows, journal, paths, roles  # noqa: E402
from store import s1local, turns  # noqa: E402
from store.roles import Actor, Refused  # noqa: E402

NOW = "2026-12-01T10:00:00Z"
LATER = "2026-12-01T11:00:00Z"
ME = kit.actor("sitting", "sess-now")
USER = kit.actor("principal", "terminal")
PROGRESS = {"sitting": "s1", "rev": 1, "steps": {}}


class Base(unittest.TestCase):
    def setUp(self):
        for mod, name in ((inhand_rows, "INHAND_WRITERS"), (inhand_rows, "SESSION_WRITERS")):
            p = mock.patch.object(mod, name, getattr(mod, name) | {"carry"})
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(doc_rows.WRITERS, {k: v | {"carry"} for k, v in doc_rows.WRITERS.items()})
        p.start()
        self.addCleanup(p.stop)
        self.h = kit.home(self)
        record.set_made_up(self.h, "files", carried={})
        self.tmp = os.path.dirname(self.h)
        self.a, self.b = self.dir("stateA"), self.dir("stateB")
        self.scr = self.dir("served", "sittings", "s1")
        core.merge_state({"projects": {"pA": self.a, "pB": self.b}, "served_root": os.path.join(self.tmp, "served"),
                          "sittings": {"pA": {"id": "s1", "scratch": self.scr}}}, self.h)
        self.board(self.b, ["1"], NOW)
        self.inhand(self.b, "a made-up piece of work", NOW)
        self.write((self.b, "smoke.json"), {"records": {}})
        self.write((self.b, "reach-readings.json"), {"readings": [{"key": "k1"}]})
        self.write((self.scr, "speaker", "progress.json"), PROGRESS)
        self.text((self.scr, "sealed", "aporia-b.md"), "a made-up seal")
        self.write((self.scr, "rows", "r1.json"), [])
        self.launch("sess1", ["x1"])
        self.imported()

    # -- the made-up home
    def dir(self, *parts):
        d = os.path.join(self.tmp, *parts)
        os.makedirs(d, exist_ok=True)
        return d

    def text(self, parts, words):
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(words)
        return path

    def write(self, parts, data):
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        atomic.write_json(path, data)
        return path

    def board(self, d, rows, at):
        """Jobs added to the board at `d`, the first one there claimed: written as the board tool writes it."""
        path = os.path.join(d, "board.json")
        try:
            with open(path, encoding="utf-8") as fh:
                meta, jobs, rev, _ = hboard.problems_of(json.load(fh))
            old = hboard.Board(meta, jobs, rev, [])
        except FileNotFoundError:
            old = hboard.Board(None, {}, 0, [])
        new = old if old.meta else hboard.init(old, "nb", at)
        given = [{"id": hboard.job_id("s1", "b" + os.path.basename(d)[-1].lower(), r, "fetch"), "sitting": "s1",
                  "batch": "b" + os.path.basename(d)[-1].lower(), "row": r, "kind": "fetch", "tier": "small",
                  "inputs": {"tabs": "t" + r}} for r in rows]
        if given:
            new, _ = hboard.add(new, given, at)
        else:
            new = hboard.claim(new, sorted(new.jobs)[0], "c1", at)
        atomic.write_json(path, hboard.commit(old, new, at))
        return path

    def inhand(self, d, words, at):
        path = os.path.join(d, "inhand.json")
        data = hinhand.empty()
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        hinhand.add(data, words, at)
        hinhand.changed(data, at)
        atomic.write_json(path, data)
        return path

    def launch(self, sid, ids):
        return self.write((self.h, "brief", "p", "sessions", sid, "launches.json"),
                          [{"id": i, "kind": "k", "at": NOW, "description": "é made up"} for i in ids])

    def imported(self):
        """The import's local part and what it leaves: meta `carried`, the state key; then the real freeze."""
        sw = s1local.sweep(self.h, b"{}")

        def apply(t):
            s1local.apply_into(t, sw, turns.FirstImportOnly)
            t.put("meta", {"k": "carried"}, {"v": json.dumps(
                {"board": ["pB"], "inhand": ["pB"], "reach": ["pB"], "smoke": ["pB"], "launches": ["*"],
                 "progress": ["*"]})})
        ack = core.attempt("import", kit.IMPORTER, b"made up", apply, home=self.h)
        core.merge_state({first_import.STATE_KEY: {"seq": ack["seq"]}}, self.h)
        os.makedirs(os.path.dirname(first_import.imported_path(self.h)), exist_ok=True)
        with open(first_import.imported_path(self.h), "wb") as fh:
            fh.write(b"{}")
        record.set_flag(USER, frozen="doc-made-up-1", home=self.h)

    # -- helpers
    def conn(self):
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)
        return c

    def seq(self):
        return self.conn().execute("SELECT max(seq) FROM txn").fetchone()[0]

    def read(self, path):
        with open(path, "rb") as fh:
            return fh.read()

    def files(self):
        return {(c, k): (p, took) for p, c, k, took in carry.state_files(self.h)}

    def refused(self, word, fn, *args, **kw):
        at = self.seq()
        with self.assertRaises(Refused) as e:
            fn(*args, **kw)
        self.assertTrue(str(e.exception).startswith(word), str(e.exception))
        self.assertEqual(self.seq(), at)

    def exports_equal(self):
        """Every carried file is given back byte for byte, one of each class at least."""
        seen = set()
        for (cls, key), (path, took) in self.files().items():
            if took:
                seen.add(cls)
                self.assertEqual(carry.export_state(self.conn(), cls, key), self.read(path), cls)
        self.assertEqual(seen, set(record.CLASSES))


class Carried(Base):
    def test_nothing_late(self):
        self.assertEqual(carry.compare(self.h), {"differing": {}, "not_carried": {}})
        at = self.seq()
        self.assertEqual(carry.carry(ME, self.h), {"ok": True, "carried": {}, "differing": {}, "not_carried": {}, "left_on_files": {}})
        self.assertEqual(self.seq(), at)

    def test_a_launch_and_a_mark(self):
        self.launch("sess1", ["x1", "x2"])
        self.launch("sess2", ["y1"])
        self.board(self.b, [], LATER)
        want = {"session": 2, "job": 1, "doc": 1}
        self.assertEqual(carry.compare(self.h), {"differing": want, "not_carried": {}})
        at = self.seq()
        self.assertEqual(carry.carry(ME, self.h, check=True)["differing"], want)
        self.assertEqual(self.seq(), at)
        got = carry.carry(ME, self.h)
        self.assertEqual(got, {"ok": True, "carried": want, "differing": {}, "not_carried": {}, "left_on_files": {}})
        self.assertEqual({r[0] for r in self.conn().execute("SELECT actor FROM txn WHERE seq>?", (at,))}, {"carry"})
        with open(os.path.join(self.b, "board.json"), encoding="utf-8") as fh:
            self.assertEqual(board_rows.export(self.conn(), "pB")["jobs"], json.load(fh)["jobs"])

    def test_the_other_files(self):
        for words in ("a second piece", "a third"):                   # two changes: the file's count is two ahead
            self.inhand(self.b, words, LATER)
        self.write((self.b, "smoke.json"), {"records": {"d1": {"result": "ok"}}})
        self.write((self.b, "reach-readings.json"), {"readings": []})
        self.write((self.scr, "speaker", "progress.json"), {**PROGRESS, "rev": 2})
        self.assertEqual(carry.compare(self.h)["differing"], {"inhand": 2, "doc": 4})
        self.assertTrue(carry.carry(ME, self.h)["ok"])
        self.exports_equal()

    def test_a_board_changed_twice(self):
        """The row's rev is the file's own, two ahead of the last carried, not one more than it."""
        self.board(self.b, ["2"], LATER)
        self.board(self.b, [], LATER)
        self.assertTrue(carry.carry(ME, self.h)["ok"])
        with open(os.path.join(self.b, "board.json"), encoding="utf-8") as fh:
            want = json.load(fh)
        self.assertEqual(board_rows.export(self.conn(), "pB"), want)

    def test_an_entry_done_keeps_its_row(self):
        path = os.path.join(self.b, "inhand.json")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        hinhand.done(data, data["in_hand"][0]["id"])
        hinhand.changed(data, LATER)
        atomic.write_json(path, data)
        self.assertTrue(carry.carry(ME, self.h)["ok"])
        self.assertEqual(self.conn().execute("SELECT count(*) FROM inhand WHERE done_seq IS NOT NULL").fetchone()[0], 1)

    def test_a_session_s_record_is_kept(self):
        got = inhand_rows.session_get(self.conn(), "sess1")
        inhand_rows.session_put(Actor(kind="carry", session="s"), "sess1",
                                {"launches": got[0]["launches"], "record": {"kept": 1}}, got[1], home=self.h)
        self.assertEqual(carry.compare(self.h)["differing"], {})
        self.launch("sess1", ["x1", "x2"])
        self.assertTrue(carry.carry(ME, self.h)["ok"])
        self.assertEqual(inhand_rows.session_get(self.conn(), "sess1")[0]["record"], {"kept": 1})

    def test_a_board_after_the_import(self):
        self.board(self.a, ["1"], LATER)
        self.inhand(self.a, "another project's work", LATER)
        self.assertFalse(self.files()["board", "pA"][1])
        self.assertEqual(carry.compare(self.h), {"differing": {"job": 1, "doc": 2, "inhand": 1, "meta": 2}, "not_carried": {}})
        before = inhand_rows.export(self.conn(), "pB")
        self.assertTrue(carry.carry(ME, self.h)["ok"])
        self.assertEqual(record.read(self.h).carried["board"], ["pA", "pB"])
        self.assertTrue(self.files()["board", "pA"][1])
        self.assertEqual(inhand_rows.export(self.conn(), "pB"), before)

    def test_stopped_before_the_board_is_named(self):
        self.board(self.a, ["1"], LATER)
        with mock.patch.object(carry, "_add_carried", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            carry.carry(ME, self.h)
        self.assertEqual(carry.compare(self.h)["differing"], {"meta": 1})
        self.assertTrue(carry.carry(ME, self.h)["ok"])

    def test_the_locks_may_be_held(self):
        with atomic.locked(os.path.join(self.b, "board.json")), atomic.locked(os.path.join(self.b, "inhand.json")), \
                mock.patch.object(s1local, "LOCK_WAIT", 0.1):
            self.assertEqual(carry.compare(self.h), {"differing": {}, "not_carried": {}})

    def test_the_graph_after_a_clean_import(self):
        os.rename(first_import.imported_path(self.h), first_import.imported_path(self.h) + ".gone")
        self.assertEqual(carry.compare(self.h), {"differing": {}, "not_carried": {}})


class SecondProject(Base):
    def test_its_files_are_carried_apart(self):
        """Two projects with a file of every class and the same ids in them: each on rows of its own."""
        for n, body in (("smoke.json", {"records": {"other": {}}}), ("reach-readings.json", {"readings": [{"key": "other"}]})):
            self.write((self.a, n), body)
        self.inhand(self.a, "another project's work", LATER)
        self.assertEqual(carry.compare(self.h), {"differing": {"doc": 3, "inhand": 1, "meta": 3}, "not_carried": {}})
        was = {k: self.read(p) for k, (p, _) in self.files().items()}
        said = carry.carry(ME, self.h, check=True)                    # said, by project and class, not passed over
        self.assertEqual(said["left_on_files"], {"pA": {"inhand": 1, "reach": 1, "smoke": 1}})
        self.assertIn("the flip is refused", said["left_note"])
        got = carry.carry(ME, self.h)
        self.assertEqual((got["ok"], got["left_on_files"]), (True, {}))
        for cls in ("inhand", "smoke", "reach"):
            for p in ("pA", "pB"):
                self.assertEqual(carry.export_state(self.conn(), cls, p), was[cls, p], (cls, p))
        self.assertEqual({k: self.read(p) for k, (p, _) in self.files().items()}, was)       # every file as it was
        self.assertEqual([inhand_rows.export(self.conn(), p)["in_hand"][0]["id"] for p in ("pA", "pB")], ["w1", "w1"])

    def test_a_change_of_one_is_not_the_other_s(self):
        self.inhand(self.a, "another project's work", LATER)
        carry.carry(ME, self.h)
        before = inhand_rows.export(self.conn(), "pB")
        self.inhand(self.a, "more of it", LATER)
        self.assertEqual(carry.compare(self.h)["differing"], {"doc": 1, "inhand": 1})
        self.assertTrue(carry.carry(ME, self.h)["ok"])
        self.assertEqual(inhand_rows.export(self.conn(), "pB"), before)
        os.rename(os.path.join(self.a, "inhand.json"), os.path.join(self.tmp, "gone.json"))
        self.assertEqual(carry.compare(self.h), {"differing": {}, "not_carried": {"inhand": 1}})

    def test_a_first_one_after_the_import_is_left(self):
        with mock.patch.object(record, "read", return_value=record.read(self.h)._replace(
                carried={"board": ["pB"], "inhand": [], "launches": ["*"], "progress": ["*"]})):
            self.assertFalse(self.files()["inhand", "pB"][1])

    def test_a_session_s_second_file(self):
        self.write((self.h, "brief", "q", "sessions", "sess1", "launches.json"), [])
        self.assertEqual([t for _, c, k, t in carry.state_files(self.h) if (c, k) == ("launches", "sess1")],
                         [True, False])
        self.assertEqual(carry.compare(self.h)["differing"], {})
        self.assertEqual(carry.carry(ME, self.h)["left_on_files"], {"a project that is not recorded": {"launches": 1}})

    def test_left_names_the_project(self):
        """By the name its key holds, never the address or the path; by the whole key where two would read the same."""
        keys = ["notebook:https://example.invalid/d/doc-made-up-1#kiln", "/made/up/loom", "/made/up/oven", "/made/other/oven",
                "notebook:https://example.invalid/d/doc-made-up-2#"]
        core.merge_state({"projects": {k: self.a for k in keys}}, self.h)
        slug = brief.slug(keys[0])
        got = carry.left([("/x/a", "inhand", keys[0], False), ("/x/b", "smoke", keys[1], False), ("/x/c", "reach", keys[1], True),
                          ("/x/d", "reach", keys[2], False), ("/x/f", "reach", keys[4], False),
                          ("/h/brief/%s/sessions/s1/launches.json" % slug, "launches", "s1", False)], self.h)
        self.assertEqual(got, {"kiln": {"inhand": 1, "launches": 1}, "loom": {"smoke": 1}, "/made/up/oven": {"reach": 1},
                               "the project with no name": {"reach": 1}})
        self.assertIn("kiln: inhand 1, launches 1; ", carry.said(got))

    def test_rows_of_an_older_import_that_name_no_project(self):
        core.attempt("import", kit.IMPORTER, b"older", lambda t: (
            t.put("inhand", {"id": "w1"}, {"kind": "in_hand", "body": "{}", "seq": t.seq}),
            t.put("doc", {"owner": core.DEFAULT_OWNER, "kind": "smoke", "id": "main"}, {"body": "{}", "seq": t.seq})), home=self.h)
        at = self.seq()
        self.assertEqual(carry.carry(ME, self.h)["not_carried"], {"inhand": 1, "smoke": 1})
        self.assertEqual(self.seq(), at)


class NoListAtTheImport(Base):
    """The import found no list of work in hand, no readings and no smoke record; each was begun after it."""

    def imported(self):
        self.was = {n: self.read(os.path.join(self.b, n)) for c, n in carry.OF_PROJECT.items() if c != "board"}
        for n in self.was:
            os.rename(os.path.join(self.b, n), os.path.join(self.tmp, n))
        super().imported()
        core.attempt("write", kit.IMPORTER, b"made up too", lambda t: t.put("meta", {"k": "carried"}, {"v": json.dumps(
            {"board": ["pB"], "inhand": [], "launches": ["*"], "progress": ["*"]})}), home=self.h)

    def begun(self, *names):
        for n in names or self.was:
            with open(os.path.join(self.b, n), "wb") as fh:
                fh.write(self.was[n])

    def test_the_carry_takes_it(self):
        self.assertEqual(carry.compare(self.h), {"differing": {}, "not_carried": {}})
        self.begun()
        got = carry.carry(ME, self.h, check=True)
        self.assertEqual((got["differing"], got["left_on_files"]),
                         ({"doc": 3, "inhand": 1, "meta": 3}, {"pB": {"inhand": 1, "reach": 1, "smoke": 1}}))
        got = carry.carry(ME, self.h)
        self.assertEqual((got["ok"], got["differing"], got["left_on_files"]), (True, {}, {}))
        self.assertNotIn("left_note", got)
        held = record.read(self.h).carried
        for cls, n in ((c, n) for c, n in carry.OF_PROJECT.items() if n in self.was):
            self.assertEqual(held[cls], ["pB"])
            self.assertEqual(carry.export_state(self.conn(), cls, "pB"), self.was[n])
            self.assertEqual(self.read(os.path.join(self.b, n)), self.was[n])        # the file stands as it was

    def test_another_project_named_meanwhile(self):
        """Neither takes the other's place."""
        self.begun("smoke.json")
        real = carry._add_carried

        def after(actor, project, home, cls):
            real(ME, "pA", home, cls)
            real(actor, project, home, cls)
        with mock.patch.object(carry, "_add_carried", after):
            carry.carry(ME, self.h)
        self.assertEqual(record.read(self.h).carried["smoke"], ["pA", "pB"])
        self.assertEqual(journal.lines(open_only=True, home=self.h), [])

    def test_stopped_after_it_is_named(self):
        self.begun("inhand.json")
        with mock.patch.object(inhand_rows, "save", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            carry.carry(ME, self.h)
        self.assertEqual(carry.compare(self.h)["differing"], {"doc": 1, "inhand": 1})
        self.assertTrue(carry.carry(ME, self.h)["ok"])


class OwnProjects(Base):
    """Two projects of the frozen notebook and one of no notebook; none is chosen before another."""
    DOC = "notebook:https://example.invalid/d/doc-made-up-1#"
    FAR = "a-project-first-by-name"

    def test_the_import_takes_every_list(self):
        c = self.dir("stateC")
        self.inhand(c, "a stranger's", NOW)
        for board_first in (True, False):                             # whichever name comes first, whichever has a board
            one, two = (self.b, self.a) if board_first else (self.a, self.b)
            core.merge_state({"projects": {self.DOC + "barn": one, self.DOC + "mill": two, self.FAR: c}}, self.h)
            sw = s1local.sweep(self.h, b"{}")
            self.assertEqual(sw.own, {self.DOC + "barn", self.DOC + "mill"})
            self.assertEqual(sorted(sw.inhand), sorted([self.FAR, self.DOC + ("barn" if board_first else "mill")]))
            self.assertEqual(first_import.carried_by(sw)["inhand"], sorted([self.FAR, self.DOC + "barn", self.DOC + "mill"]))
        self.inhand(self.a, "the other's own", NOW)
        self.write((self.a, "smoke.json"), {"records": {}})
        sw = s1local.sweep(self.h, b"{}")
        self.assertEqual({p: d["in_hand"][0]["text"] for p, d in sw.inhand.items()}, {
            self.FAR: "a stranger's", self.DOC + "barn": "the other's own", self.DOC + "mill": "a made-up piece of work"})
        self.assertEqual(sw.taken["smoke"], [self.DOC + "barn", self.DOC + "mill"])


class NotCarried(Base):
    def nothing(self, want):
        self.launch("sess9", ["z"])                                   # beside it, one that could be brought
        at = self.seq()
        got = carry.carry(ME, self.h)
        self.assertEqual((got["ok"], got["carried"], got["not_carried"]), (False, {}, want))
        self.assertEqual(self.seq(), at)

    def test_a_new_seal(self):
        self.text((self.scr, "sealed", "aporia-c.md"), "a later seal")
        self.nothing({"seal": 1})

    def test_a_note_and_a_rows_file(self):
        self.text((self.scr, "speaker", "unwritten", "requirement-x.md"), "a later note")
        self.write((self.scr, "rows", "r2.json"), [])
        self.nothing({"owed": 1, "rows": 1, "intent": 1})

    def test_drawn_turns_are_not_numbered(self):
        for n in ("1", "2"):
            rnd, ans, q, p = os.path.join(self.scr, "lines", "l1", n), "made up " + n, "0" * 64, n * 64
            sha = hashlib.sha256(ans.encode()).hexdigest()
            self.write((rnd, "draws", "draw-0.json"), {"answer": ans, "answer_sha256": sha, "question_sha256": q,
                                                       "packet_sha256": p, "index": 0})
            self.write((rnd, "draws", "manifest.json"), {
                "kind": "answerer", "state": "done", "question_sha256": q, "packet_sha256": p,
                "draws": [{"file": "draw-0.json", "index": 0}]})
            self.write((rnd, "packet.md.fingerprint.json"), {"sha256": p, "line": [], "answers": 0})
        self.nothing({"turn": 1})

    def test_a_seal_gone(self):
        os.rename(os.path.join(self.scr, "sealed", "aporia-b.md"), os.path.join(self.tmp, "elsewhere"))
        self.nothing({"seal": 1})

    def test_a_carried_file_gone(self):
        for n in ("inhand.json", "smoke.json"):
            os.rename(os.path.join(self.b, n), os.path.join(self.tmp, n))
        self.nothing({"inhand": 1, "smoke": 1})

    def test_a_file_of_no_class_stops(self):
        self.text((self.b, "strange.json"), "{}")
        self.refused("local-unclassed: 1", carry.carry, ME, self.h)


class May(Base):
    def test_unfrozen(self):
        self.launch("sess2", ["y1"])
        record.set_flag(USER, frozen="", home=self.h)
        self.refused("not-frozen", carry.carry, ME, self.h)

    def test_at_store(self):
        self.launch("sess2", ["y1"])
        record.set_flag(USER, record="store", home=self.h)
        self.refused("not-files", carry.carry, ME, self.h)

    def test_a_swap_begun(self):
        self.launch("sess2", ["y1"])
        self.text((paths.store_dir(self.h), "kept", "PENDING.json"), "{}")
        self.refused("swap-pending", carry.carry, ME, self.h)

    def test_no_import(self):
        self.launch("sess2", ["y1"])
        core.merge_state({first_import.STATE_KEY: None}, self.h)
        self.refused("no-import", carry.carry, ME, self.h)


class Dispatch(Base):
    def test_as_the_command_calls_it(self):
        self.launch("sess2", ["y1"])
        ask = cli.parse(["switch", "carry", "--check"])
        with mock.patch.object(roles, "resolve_actor", return_value=USER):
            self.assertEqual(cli.run(ask, None)["differing"], {"session": 1})


class Export(Base):
    def test_the_file_s_bytes(self):
        self.exports_equal()

    def test_no_such_row(self):
        self.refused("no-row", carry.export_state, self.conn(), "launches", "nobody")
        self.refused("not-carried", carry.export_state, self.conn(), "board", "pA")


if __name__ == "__main__":
    unittest.main()
