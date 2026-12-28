"""C10d2: the interview's admissions (CODE-C-DESIGN §9b). Made-up words only; temporary homes; no model call."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import lines as hlines  # noqa: E402
from hypo import record  # noqa: E402
from store import admit, cli, core, journal, paths, project, reads, view  # noqa: E402
from store.roles import KINDS, Actor, Refused, StoreFail  # noqa: E402

ME = kit.actor("interview", "s1")
SITTING = kit.actor("sitting", "s1")
#: words that stand in no file of the store's but its database
WORDS = "quillwort"


def adm(text, section="a made-up part"):
    return {"section": section, "text": f"{WORDS} {text}"}


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        root = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, root, True)
        self.root, self.scratch = root, os.path.join(root, "made-up", "scratchpad")
        os.makedirs(self.scratch)
        self.count = 0

    def file(self, body, d=None):
        self.count += 1
        p = os.path.join(d or self.scratch, f"a{self.count}.json")
        raw = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        with open(p, "wb") as fh:
            fh.write(raw)
        return p

    def admit(self, n, body, actor=ME, **kw):
        return admit.admit(actor, n=n, src=self.file(body), **kw)

    def refused(self, start, n, body, **kw):
        """Refused with `start`, nothing written, none of the words said. -> the refusal's words"""
        was = self.dump()
        with self.assertRaises(Refused) as e:
            self.admit(n, body, **kw)
        said = str(e.exception)
        self.assertTrue(said.startswith(start), said)
        self.assertNotIn(WORDS, said)
        self.assertEqual(self.dump(), was)
        return said

    def q(self, sql, *a):
        c = sqlite3.connect(paths.db(self.h))
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def dump(self):
        return [self.q(f"SELECT * FROM {t} ORDER BY 1, 2, 3") for t in ("line", "line_round", "txn", "change")]

    def rounds(self):
        return [(l, i, json.loads(b)) for l, i, b in
                self.q("SELECT line, id, body FROM line_round ORDER BY line, length(id), id")]

    def lines(self):
        return [r[0] for r in self.q("SELECT id FROM line ORDER BY seq")]

    def theirs(self, lid, actor):
        """A line another kind made, through `write`."""
        def run(t):
            t.put("line", {"owner": core.DEFAULT_OWNER, "id": lid}, {"state": "open", "body": {}, "seq": t.seq})
        core.attempt("write", actor, b"{}", run, home=self.h)
        return lid


class Rounds(Base):
    def test_first_and_next(self):
        a, b, c = adm("one"), adm("two"), adm("three")
        got = self.admit(1, a)
        lid = got["line"]
        self.assertEqual(got, {"ok": True, "line": lid, "n": 1})
        self.assertEqual(self.admit(2, b), {"ok": True, "line": lid, "n": 2})
        self.assertEqual(self.admit(3, c, line=lid), {"ok": True, "line": lid, "n": 3})
        self.assertEqual(self.rounds(), [(lid, "r1", a), (lid, "r2", b), (lid, "r3", c)])
        self.assertEqual(self.q("SELECT DISTINCT kind, actor, session FROM txn WHERE seq IN (SELECT seq FROM line_round)"),
                         [("write", "interview", "s1")])

    def test_body_as_given(self):
        given = '{ "text": "' + WORDS + ' \\u00e9 it\'s\\n$(x) \\"so\\"",\n  "section": "é" }'
        self.admit(1, given + "\n")
        self.assertEqual(self.q("SELECT body FROM line_round"), [(given,)])

    def test_rerun(self):
        lid = self.admit(1, adm("one"))["line"]
        self.admit(2, adm("two"))
        was = self.dump()
        for n, w in ((1, "one"), (2, "two")):
            for kw in ({}, {"line": lid}):
                self.assertEqual(self.admit(n, adm(w), **kw), {"ok": True, "line": lid, "n": n, "already": True})
        # the parsed body is compared, not the bytes
        turned = json.dumps(dict(reversed(adm("one").items())), indent=3)
        self.assertEqual(self.admit(1, turned)["already"], True)
        self.assertEqual(self.dump(), was)

    def test_rerun_owes_nothing(self):
        self.admit(1, adm("one"))
        self.admit(1, adm("one"))
        self.assertEqual(journal.lines(home=self.h), [])
        self.assertEqual(os.listdir(paths.payload_dir(self.h)), [])

    def test_rerun_whose_line_cannot_be_struck(self):
        self.admit(1, adm("one"))
        with mock.patch.object(journal.Slots, "find", side_effect=OSError("made up")), \
                self.assertRaises(StoreFail) as e:
            self.admit(1, adm("one"))
        self.assertIn("stands already", str(e.exception))
        self.assertEqual(len(self.rounds()), 1)

    def test_taken(self):
        lid = self.admit(1, adm("one"))["line"]
        self.admit(2, adm("two"))
        self.refused("n-taken: round 2", 2, adm("other"))
        self.refused("n-taken: round 1", 1, adm("other"), line=lid)
        self.refused("n-taken: round 2", 2, adm("two", section="another part"))

    def test_gap(self):
        self.refused("n-gap: this interview has no line", 2, adm("two"))
        lid = self.admit(1, adm("one"))["line"]
        self.refused("n-gap: round 2", 3, adm("three"))
        self.refused("n-gap: round 8", 9, adm("nine"), line=lid)

    def test_two_at_once(self):
        """The second's `apply` runs after the first's commit: what it judged before the lock would be old."""
        real = core.attempt
        for body, start in ((adm("one"), None), (adm("other"), "line-stands")):
            with self.subTest(start=start):
                self.setUp()
                first = {}

                def late(*a, **kw):
                    with mock.patch.object(core, "attempt", real):
                        first.update(self.admit(1, adm("one")))
                    return real(*a, **kw)
                with mock.patch.object(core, "attempt", late):
                    if start is None:
                        self.assertEqual(self.admit(1, body), {**first, "already": True})
                    else:
                        with self.assertRaises(Refused) as e:
                            self.admit(1, body)
                        self.assertTrue(str(e.exception).startswith(start))
                self.assertEqual(self.rounds(), [(first["line"], "r1", adm("one"))])

    def test_many_at_once(self):
        path, got, faults = self.file(adm("one")), [], []

        def run():
            try:
                got.append(admit.admit(ME, n=1, src=path))
            except Exception as e:                       # noqa: BLE001  (shown below)
                faults.append(e)
        ts = [threading.Thread(target=run) for _ in range(5)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(faults, [])
        self.assertEqual(len({g["line"] for g in got}), 1)
        self.assertEqual(sum("already" not in g for g in got), 1)
        self.assertEqual(len(self.rounds()), 1)


class Lines(Base):
    def test_standing(self):
        lid = self.admit(1, adm("one"))["line"]
        self.refused("line-stands: " + lid, 1, adm("other"))

    def test_new(self):
        one = self.admit(1, adm("one"))["line"]
        two = self.admit(1, adm("other"), new=True)["line"]
        self.assertNotEqual(one, two)
        self.assertEqual(self.lines(), [one, two])
        # run again it opens no third
        self.assertEqual(self.admit(1, adm("other"), new=True), {"ok": True, "line": two, "n": 1, "already": True})
        self.assertEqual(self.lines(), [one, two])
        for n, w in ((2, "two"), (1, "one"), (1, "third")):
            said = self.refused("line-which", n, adm(w))
            self.assertIn(one, said)
            self.assertIn(two, said)
        self.assertEqual(self.admit(2, adm("two"), line=one)["line"], one)

    def test_new_is_for_the_first(self):
        lid = self.admit(1, adm("one"))["line"]
        self.refused("--new", 2, adm("two"), new=True)
        self.refused("--line and --new", 1, adm("two"), new=True, line=lid)

    def test_cleared_from_a_sitting(self):
        """The session keeps its id; its line was the sitting's."""
        self.theirs("l-sitting", SITTING)
        self.refused("not-yours", 1, adm("one"), line="l-sitting")
        self.refused("n-gap: this interview has no line", 2, adm("two"))
        lid = self.admit(1, adm("one"))["line"]
        self.assertNotEqual(lid, "l-sitting")
        self.assertEqual([r[0] for r in self.rounds()], [lid])

    def test_first_change_decides(self):
        """A later change by the interview's kind makes a line none of its own, nor one by another takes it away."""
        self.theirs("l-sitting", SITTING)
        mine = self.admit(1, adm("one"))["line"]

        def touch(lid):
            return lambda t: t.put("line", {"owner": core.DEFAULT_OWNER, "id": lid}, {"body": {"x": 1}, "seq": t.seq})
        core.attempt("write", ME, b"{}", touch("l-sitting"), home=self.h)
        core.attempt("write", kit.actor("principal"), b"{}", touch(mine), home=self.h)
        with self.assertRaisesRegex(Refused, "^interview-line"):
            core.attempt("write", SITTING, b"{}", lambda t: t.put("line", {"owner": core.DEFAULT_OWNER, "id": mine},
                                                                  {"state": "open", "seq": t.seq}), home=self.h)
        self.refused("not-yours", 1, adm("one"), line="l-sitting")
        self.assertEqual(self.admit(2, adm("two"))["line"], mine)

    def test_another_interviews(self):
        lid = self.admit(1, adm("one"))["line"]
        other = kit.actor("interview", "s2")
        self.refused("not-yours", 2, adm("two"), line=lid, actor=other)
        self.assertNotEqual(self.admit(1, adm("one"), actor=other)["line"], lid)

    def test_unknown_line_as_anothers(self):
        self.theirs("l-sitting", SITTING)
        said = {self.refused("not-yours", 1, adm("one"), line=x).split(" (attempt")[0] for x in ("l-sitting", "l-none", WORDS)}
        self.assertEqual(len(said), 1)

    def test_no_line_that_is_gone(self):
        lid = self.admit(1, adm("one"))["line"]

        def drop(t):
            t.drop("line_round", {"owner": core.DEFAULT_OWNER, "line": lid, "id": "r1"})
            t.drop("line", {"owner": core.DEFAULT_OWNER, "id": lid})
        core.attempt("write", kit.actor("principal"), b"{}", drop, home=self.h)
        self.refused("not-yours", 2, adm("two"), line=lid)
        self.assertNotEqual(self.admit(1, adm("two"))["line"], lid)


class NoQuestion(Base):
    def test_no_reader_takes_it_for_one(self):
        kit.seed(self.h)
        c = core.open_store(self.h, "ro")
        self.addCleanup(c.close)

        def said():
            return reads.lines(c, SITTING), view.a_items(c), project._queue(c), c.execute(
                f"SELECT count(*) FROM line WHERE {project.OPEN_LINE}").fetchone()
        was = said()
        self.admit(1, adm("one"))
        self.admit(2, adm("two"))
        self.assertEqual(said(), was)
        self.assertEqual(self.q("SELECT count(*) FROM verdict"), [(0,)])
        self.assertEqual(self.q("SELECT DISTINCT state, turn FROM line_round WHERE turn IS NULL AND id='r1' AND body LIKE ?",
                                f"%{WORDS}%"), [("closed", None)])
        self.assertIn("closed", hlines.ROUND_STATES)


class TheFile(Base):
    def test_shape(self):
        good = adm("one")
        for bad in ({"section": "x"}, {"text": WORDS}, {**good, "more": WORDS}, {**good, "text": 3}, {**good, "text": " \n"},
                    {**good, "section": ""}, {**good, "text": [WORDS]}, [good], WORDS, json.dumps(good)[:-1],
                    json.dumps(good) + WORDS, '{"section": "x", "text": "%s one", "text": "two"}' % WORDS,
                    '{"section": "x", "text": "%s \\ud800"}' % WORDS, "[" * 200000,
                    b"\xef\xbb\xbf" + json.dumps(good).encode()):
            with self.subTest(bad=str(bad)[:40]):
                self.assertEqual(self.refused("admission-shape", 1, bad), admit.SHAPE)
        self.refused("a file that cannot be read", 1, WORDS.encode() + b"\xff")
        self.refused("an empty file", 1, "\n")
        self.assertEqual(journal.lines(home=self.h), [])           # refused before any write

    def test_nothing_of_the_words_is_chained(self):
        try:
            self.admit(1, WORDS)
        except Refused as e:
            self.assertTrue(e.__suppress_context__)

    def test_outside_the_scratch(self):
        out = self.file(adm("one"), d=self.root)
        link = os.path.join(self.scratch, "link.json")
        os.symlink(self.file(adm("one")), link)
        for path in (out, link, self.scratch, os.path.join(self.scratch, "none"), "-", ""):
            with self.subTest(path=path), self.assertRaises(Refused):
                admit.admit(ME, n=1, src=path)
        self.assertEqual(self.rounds(), [])


class Guards(Base):
    def test_the_right(self):
        for kind in [*KINDS, None]:
            if kind != "interview":
                self.refused("", 1, adm("one"), actor=kit.actor(kind) if kind else Actor(kind=None, session="s1"))
        self.refused("an admission is of a known session", 1, adm("one"), actor=kit.actor("interview", "unknown"))
        self.assertEqual(KINDS["interview"], {"read": frozenset(), "write": frozenset()})

    def test_n(self):
        for n in (0, -1, True, "1", None):
            self.refused("--n is", n, adm("one"))

    def test_at_files(self):
        record.set_made_up(self.h, "files")
        self.refused("record-files", 1, adm("one"))

    def test_the_words_are_in_the_database_alone(self):
        seen = []
        real = core._payload_save

        def save(aid, payload, home):
            seen.append(payload)
            return real(aid, payload, home)
        with mock.patch.object(core, "_payload_save", save):
            self.admit(1, adm("one"))
            self.admit(1, adm("one"))
            self.refused("line-stands", 1, adm("other"))
            os.environ["PRINCIPAL_FAULT"] = "readback"
            self.addCleanup(os.environ.pop, "PRINCIPAL_FAULT", None)
            with self.assertRaises(StoreFail):
                self.admit(2, adm("two"))
            os.environ.pop("PRINCIPAL_FAULT")
        self.assertEqual(len(seen), 4)
        self.assertNotIn(WORDS.encode(), b"".join(seen))
        for d, _, files in os.walk(self.h):
            for f in files:
                p = os.path.join(d, f)
                if not p.startswith(paths.db(self.h)):
                    with open(p, "rb") as fh:
                        self.assertNotIn(WORDS.encode(), fh.read(), p)
        # landed and not confirmed: run again, it is told as standing
        self.assertEqual(self.admit(2, adm("two"))["already"], True)
        self.assertEqual(len(self.rounds()), 2)


class ByCommand(Base):
    def run_cli(self, *argv, kind="interview"):
        o, e = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, kit.call(self.h, kind)), contextlib.redirect_stdout(o), \
                contextlib.redirect_stderr(e):
            code = cli.main(["admit", *argv])
        return code, o.getvalue(), e.getvalue()

    def test_command(self):
        src = self.file(adm("one"))
        code, out, _ = self.run_cli("--n", "1", "--from", src)
        got = json.loads(out)
        self.assertEqual((code, got["ok"], got["n"]), (0, True, 1))
        code, out, _ = self.run_cli("--n", "1", "--from", src, "--line", got["line"])
        self.assertEqual((code, json.loads(out)["already"]), (0, True))
        code, out, err = self.run_cli("--n", "1", "--from", self.file(adm("other")))
        self.assertEqual(code, 4)
        self.assertIn("line-stands: " + got["line"], out + err)
        self.assertNotIn(WORDS, out + err)
        self.assertEqual(self.run_cli("--n", "2", "--from", src, kind="sitting")[0], 4)
        self.assertEqual(len(self.rounds()), 1)


if __name__ == "__main__":
    unittest.main()
