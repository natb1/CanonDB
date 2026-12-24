"""Tests of the page part's loader (build9 PAGE-DELTA §2-§4; build8 S1REST-DESIGN §1, §4 R9): the window, the guards
in their order, the rows and their digests, the recheck inside the transaction, the removal, and R9's line body.

Records are written by hand in the seam's format (PACKAGES.md "The seam", its literal examples) into a temporary
PRINCIPAL_HOME; saved files under a temporary `/tmp/claude-<x>/.../scratchpad`. Made-up data only.

Run: cd tools && python3 -m unittest test_store_s1page"""
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_store_first_import import Base  # noqa: E402

from store import core, first_import, reads, s1page  # noqa: E402
from store.roles import Actor  # noqa: E402

S = "sess-page"
OTHER = "sess-other"
ADDR = "PAGEID"
URL = "https://example.invalid/artifact/" + ADDR
MARK = "ZQXPAGEMARK"


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def jd(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"))


class Page(Base):
    def setUp(self):
        super().setUp()
        self.claude = tempfile.mkdtemp(prefix="claude-", dir="/tmp")
        self.addCleanup(self._unlock_rm, self.claude)
        self.scr = os.path.join(self.claude, "proj", "sess", "scratchpad", "s1")
        os.makedirs(self.scr)
        self.envd = {"HOME": self.tmp}
        self.now = time.time()
        self.opened = self.now - 300
        self.out = s1page.check_scratch(self.scr, self.envd)
        self.nonce = s1page.open_window(self.h, S, self.out, now=self.opened)
        self.nd = os.path.join(s1page.root(self.h), S, self.nonce)
        self.copy_done = self.opened - 100
        self.n = 0

    @staticmethod
    def _unlock_rm(d):
        for dp, dns, _ in os.walk(d):
            for dn in dns:
                try:
                    os.chmod(os.path.join(dp, dn), 0o700)
                except OSError:
                    pass
        shutil.rmtree(d, True)

    # -- records in the seam's format
    def raw(self, name, data: bytes, d=None):
        p = os.path.join(d or self.nd, name)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, data)
        os.close(fd)
        return p

    def rec(self, prefix, rec):
        return self.raw("%s-%s.json" % (prefix, sha(rec["tool_use_id"])[:24]), jd(rec).encode())

    def tid(self):
        self.n += 1
        return "toolu_x%d" % self.n

    def body(self, obj):
        b = jd(obj).encode()
        self.raw("b-%s.json" % sha(b), b)
        return sha(b), len(b)

    def lst(self, coll, docs, cursor_in=None, next_cursor=None, began=None, at=None, **kw):
        began = self.opened + 10 + self.n if began is None else began
        out = []
        for i, v, b in docs:
            h, n = self.body(b)
            out.append({"id": i, "version": v, "sha256": h, "bytes": n})
        r = {"v": 1, "kind": "capture", "at": began + 0.3 if at is None else at, "began": began,
             "tool_use_id": self.tid(), "url": URL, "action": "list", "collection": coll, "cursor_in": cursor_in,
             "input_extra": [], "doc_id_in": False, "out_dir": self.out,
             "saved_dir": os.path.join(self.out, coll), "next_cursor": next_cursor,
             "skipped": 0, "found": None, "docs": out, "problems": []}
        r.update(kw)
        self.rec("c", r)
        return r

    def get(self, coll, i, version, found=True, **kw):
        began = self.opened + 50 + self.n
        r = {"v": 1, "kind": "capture", "at": began + 0.2, "began": began, "tool_use_id": self.tid(), "url": URL,
             "action": "get", "collection": coll, "cursor_in": None, "input_extra": [], "doc_id_in": True,
             "out_dir": None, "saved_dir": None, "next_cursor": None, "skipped": 0, "found": found,
             "docs": [{"id": i, "version": version, "sha256": None, "bytes": None}], "problems": []}
        r.update(kw)
        self.rec("c", r)
        return r

    def write_rec(self, at, collections=("ordo",), failed=False, action="batch"):
        r = {"v": 1, "kind": "write", "at": at, "tool_use_id": self.tid(), "action": action,
             "collections": list(collections), "failed": failed}
        self.rec("w", r)
        return r

    def declined(self, word):
        r = {"v": 1, "kind": "declined", "at": self.opened + 5, "tool_use_id": self.tid(), "word": word}
        self.rec("d", r)
        return r

    def whole(self, lines=True):
        self.lst("ordo", [("current", 3, {"text": "now " + MARK}), ("session", 1, {"s": 1})], next_cursor="c2")
        self.lst("ordo", [("rule", 2, {"r": [1, 2]})], cursor_in="c2")
        if lines:
            self.lst("lines", [("l-a", 4, {"state": "open", "q": "a"}), ("l-b", 1, {"state": 7})])

    # -- calls
    def gather(self, address=ADDR, copy_done="d", lock_at=None):
        return s1page.gather(self.h, S, address, self.out, self.copy_done if copy_done == "d" else copy_done,
                             self.now if lock_at is None else lock_at)

    def refused(self, word, fn=None):
        with self.assertRaises(first_import.Fault) as cm:
            (fn or self.gather)()
        self.assertEqual(cm.exception.cls_word, word.split(":")[0])
        self.assertIn(word, str(cm.exception))
        return cm.exception

    def foreign(self, opened, raw=None):
        d = os.path.join(s1page.root(self.h), OTHER)
        os.makedirs(os.path.join(d, "f" * 32))
        data = raw if raw is not None else jd({"v": 1, "session": OTHER, "nonce": "f" * 32, "opened": opened,
                                               "out_dir": self.out}).encode()
        self.raw("window.json", data, d)
        return d


class Window(Page):
    def test_open_makes_the_seam(self):
        w = json.load(open(os.path.join(s1page.root(self.h), S, "window.json")))
        self.assertEqual(set(w), {"v", "session", "nonce", "opened", "out_dir"})
        self.assertEqual((w["session"], w["nonce"], w["out_dir"]), (S, self.nonce, self.out))
        self.assertRegex(self.nonce, r"^[0-9a-f]{32}$")
        for p, mode in ((self.out, 0o700), (self.nd, 0o700), (os.path.dirname(self.nd), 0o700),
                        (os.path.join(os.path.dirname(self.nd), "window.json"), 0o600)):
            self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), mode, p)
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.nd))), sorted(["window.json", self.nonce]))

    def test_open_removes_a_standing_out_dir(self):
        s1page.remove_all(self.h, self.envd)
        os.makedirs(os.path.join(self.out, "ordo"))
        self.raw("old.json", b"{}", os.path.join(self.out, "ordo"))
        s1page.open_window(self.h, S, self.out, now=self.now)
        self.assertEqual(os.listdir(self.out), [])

    def test_open_refuses_over_its_own_standing_window(self):
        with self.assertRaises(first_import.Fault) as cm:
            s1page.open_window(self.h, S, self.out, now=self.now)
        self.assertEqual(cm.exception.cls_word, "plan-path")
        self.assertTrue(os.path.isdir(self.nd))

    def test_check_scratch_refuses_a_link_and_an_unknown_root(self):
        os.makedirs(os.path.join(self.claude, "elsewhere"))
        scr2 = os.path.join(self.claude, "proj", "sess", "scratchpad", "s2")
        os.makedirs(scr2)
        os.symlink(os.path.join(self.claude, "elsewhere"), os.path.join(scr2, "speaker"))
        scr3 = os.path.join(self.claude, "proj", "sess", "scratchpad", "s3")
        os.makedirs(os.path.join(scr3, "speaker"))
        os.symlink(os.path.join(self.claude, "elsewhere"), os.path.join(scr3, "speaker", "first-import-page"))
        for scr in (scr2, scr3, os.path.join(self.tmp, "not-a-scratch")):
            with self.assertRaises(first_import.Fault) as cm:
                s1page.check_scratch(scr, self.envd)
            self.assertEqual(cm.exception.cls_word, "plan-path")
        self.assertEqual(s1page.check_scratch(self.scr, self.envd), self.out)

    def test_constants(self):
        self.assertEqual((s1page.AGE, s1page.WRITE_AGE), (900, 7200))


class Guards(Page):
    def test_whole_capture_gathers(self):
        self.whole()
        self.get("ordo", "current", 3)
        ps = self.gather()
        self.assertEqual(ps.summary, {"ordo": 3, "lines": 2})
        self.assertEqual(ps.address_sha256, sha(ADDR))
        tables = sorted(t for t, _, _ in ps.rows)
        self.assertEqual(tables, ["doc", "doc", "line", "line", "page_doc", "page_doc", "page_doc"])
        rows = {(t, jd(k)): f for t, k, f in ps.rows}
        cur = rows[("page_doc", jd({"owner": "principal", "name": "current"}))]
        self.assertEqual((cur["rev"], json.loads(cur["body"])), (3, {"text": "now " + MARK}))
        la = rows[("line", jd({"owner": "principal", "id": "l-a"}))]
        self.assertEqual(la["state"], "open")
        self.assertIsNone(rows[("line", jd({"owner": "principal", "id": "l-b"}))]["state"])
        rev = rows[("doc", jd({"owner": "principal", "kind": "line-rev", "id": "l-a"}))]
        self.assertEqual((rev["rev"], rev["body"]), (4, None))
        for fn in (s1page.check, s1page.probe):
            self.assertEqual(fn(self.h, S, ADDR, self.out, now=self.now), {"ordo": 3, "lines": 2, "harness_extra": 0})

    def test_empty_pageset(self):
        ps = s1page.PageSet()
        self.assertEqual((ps.rows, ps.summary, ps.address_sha256), ([], {"ordo": 0, "lines": 0}, None))
        s1page.recheck(self.h, S, ps)

    # P4
    def test_p4_foreign_young_window_refuses_every_reader(self):
        self.whole()
        d = self.foreign(self.now - 60)
        self.assertEqual(s1page.foreign_young(self.h, S, now=self.now), 1)
        for fn in (self.gather, lambda: s1page.check(self.h, S, ADDR, self.out, now=self.now),
                   lambda: s1page.probe(self.h, S, ADDR, self.out, now=self.now)):
            self.refused("page-capture-other: 1", fn)
        self.assertTrue(os.path.isdir(d))

    def test_p4_old_future_and_unparsable_windows_never_refuse(self):
        self.whole()
        d = self.foreign(self.now - 16 * 60)
        self.assertEqual(s1page.foreign_young(self.h, S, now=self.now), 0)
        shutil.rmtree(d)
        d = self.foreign(self.now + 61)
        self.assertEqual(s1page.foreign_young(self.h, S, now=self.now), 0)
        shutil.rmtree(d)
        d = self.foreign(None, raw=b"{not json")
        self.assertEqual(s1page.foreign_young(self.h, S, now=self.now), 0)
        shutil.rmtree(d)
        d = self.foreign("1000")
        self.assertEqual(s1page.foreign_young(self.h, S, now=self.now), 0)
        self.gather()
        r = s1page.remove_all(self.h, self.envd)
        self.assertFalse(os.path.lexists(d))
        self.assertEqual(r, {"removed": True, "page_left": 0})

    def test_p4_a_window_a_little_ahead_still_refuses(self):
        self.foreign(self.now + 30)
        self.assertEqual(s1page.foreign_young(self.h, S, now=self.now), 1)

    # shape
    def shape(self, n=1):
        self.refused("page-capture-shape: %d" % n)
        self.refused("page-capture-shape: %d" % n, lambda: s1page.check(self.h, S, ADDR, self.out, now=self.now))

    def test_shape_problems_and_input_extra(self):
        self.whole()
        self.lst("lines", [], cursor_in="zz", problems=["response"])
        self.shape()

    def test_shape_began_after_at(self):
        """build9 judge B1 (a): a capture that began after it ended is no shape recorded."""
        self.whole()
        self.get("ordo", "current", 3, began=self.opened + 41, at=self.opened + 40)
        self.shape()

    def test_shape_bodies_the_rows_cannot_hold(self):
        """build9 judge B1 (b), (c): 1e999, -1e999 and a lone surrogate parse, yet are not JSON again as UTF-8."""
        for i, raw in enumerate((b'{"n":1e999}', b'{"n":-1e999}', b'{"s":"\\ud83d"}')):
            with self.subTest(raw=raw):
                for e in os.listdir(self.nd):
                    os.unlink(os.path.join(self.nd, e))
                self.lst("ordo", [("current", 3, {"t": 1})], next_cursor="c%d" % i)
                self.raw("b-%s.json" % sha(raw), raw)
                r = self.lst("ordo", [("rule", 2, {"t": 1})], cursor_in="c%d" % i)
                r["docs"] = [{"id": "rule", "version": 2, "sha256": sha(raw), "bytes": len(raw)}]
                self.rec("c", r)                                  # the same record, naming the raw body
                self.lst("lines", [("l-a", 4, {"state": "open"})])
                self.shape()

    def test_check_builds_the_rows_as_gather_does(self):
        """build9 judge B1: `check` builds the rows and their digests by `gather`'s own function, result dropped."""
        self.whole()
        seen, real = [], s1page._rows

        def spy(cap, chains):
            ps = real(cap, chains)
            seen.append(ps)
            return ps
        s1page._rows = spy
        self.addCleanup(setattr, s1page, "_rows", real)
        self.assertEqual(s1page.check(self.h, S, ADDR, self.out, now=self.now),
                         {"ordo": 3, "lines": 2, "harness_extra": 0})
        self.assertEqual([ps.summary for ps in seen], [{"ordo": 3, "lines": 2}])
        self.gather()
        self.assertEqual(len(seen), 2)

    def test_shape_input_extra(self):
        self.whole()
        self.get("ordo", "current", 3, input_extra=["__x"])
        self.shape()

    def test_harness_extra_is_accepted_and_counted_once(self):
        """2026-12-24: names of the harness's own keys refuse nothing; a record without the field has none."""
        self.whole()                                              # these records hold no `harness_extra`
        self.assertEqual(self.gather().harness_extra, 0)
        self.get("ordo", "current", 3, harness_extra=[])
        self.get("ordo", "current", 3, harness_extra=["__artifactA", "__artifactB"])
        self.get("ordo", "current", 3, harness_extra=["__artifactB"])
        ps = self.gather()
        self.assertEqual((ps.harness_extra, ps.summary), (2, {"ordo": 3, "lines": 2}))
        for fn in (s1page.check, s1page.probe):                   # the same count before the commit, no name
            self.assertEqual(fn(self.h, S, ADDR, self.out, now=self.now), {"ordo": 3, "lines": 2, "harness_extra": 2})

    def test_shape_input_extra_beside_harness_extra(self):
        self.whole()
        self.get("ordo", "current", 3, input_extra=["__x"], harness_extra=["__artifactA"])
        self.shape()

    def test_shape_harness_extra_malformed(self):
        self.whole()
        r = self.get("ordo", "current", 3)
        for bad in (None, "__artifactA", {"__artifactA": 1}, [1], ["__x"], ["__artifacX"], ["__Artifactx"],
                    ["__artifactA", "where"]):
            with self.subTest(bad=bad):
                self.rec("c", dict(r, harness_extra=bad))
                self.shape()

    def test_shape_harness_extra_on_a_write(self):
        self.whole()
        r = self.write_rec(self.opened + 1)
        self.rec("w", dict(r, harness_extra=[]))
        self.shape()

    def test_shape_doc_id_on_a_list(self):
        self.whole()
        self.lst("lines", [], cursor_in="zz", doc_id_in=True)
        self.shape()

    def test_shape_entry_beside_the_window(self):
        self.whole()
        self.raw("stray.json", b"{}", os.path.dirname(self.nd))
        self.shape()

    def test_shape_tmp_file_of_a_killed_hook(self):
        self.whole()
        self.raw(".t-1-2", b"{}")
        self.shape()

    def test_shape_body_rewritten(self):
        self.whole()
        for b in [e for e in os.listdir(self.nd) if e.startswith("b-")]:
            with open(os.path.join(self.nd, b), "r+b") as fh:
                data = fh.read()
                if b"now " in data:                     # the same size, other bytes (R5: hashed, not sized only)
                    fh.seek(0)
                    fh.write(data.replace(b"now ", b"new "))
        self.shape()

    def test_shape_body_resized_with_its_name(self):
        self.whole()
        c = [e for e in os.listdir(self.nd) if e.startswith("c-")]
        r = json.load(open(os.path.join(self.nd, c[0])))
        r["docs"][0]["bytes"] += 1
        self.raw(c[0], jd(r).encode())
        self.shape()

    def test_shape_body_unnamed(self):
        self.whole()
        self.body({"loose": MARK})
        self.shape()

    def test_shape_declined_beside_captures(self):
        self.whole()
        self.declined("helper")
        self.shape()

    def test_shape_id_outside_safe(self):
        self.whole()
        self.lst("lines", [("a~b", 1, {"x": 1})], cursor_in="zz")
        self.shape(2)                   # the record, and the body no accepted record names

    def test_shape_record_not_named_by_its_call(self):
        self.whole()
        r = {"v": 1, "kind": "write", "at": self.opened, "tool_use_id": "toolu_q", "action": "batch",
             "collections": ["ordo"], "failed": False}
        self.raw("w-%s.json" % ("0" * 24), jd(r).encode())
        self.shape()

    def test_shape_nan_and_key_twice(self):
        self.whole()
        self.raw("w-%s.json" % sha("toolu_n")[:24],
                 b'{"v":1,"kind":"write","at":NaN,"tool_use_id":"toolu_n","action":"batch","collections":["*"],'
                 b'"failed":false}')
        self.shape()
        os.unlink(os.path.join(self.nd, "w-%s.json" % sha("toolu_n")[:24]))
        self.gather()
        b = b'{"a":NaN}'
        h = sha(b)
        self.raw("b-%s.json" % h, b)
        r = self.lst("lines", [], cursor_in="zy")
        r["docs"] = [{"id": "l-y", "version": 1, "sha256": h, "bytes": len(b)}]
        self.rec("c", r)
        self.shape()
        os.unlink(os.path.join(self.nd, "b-%s.json" % h))
        os.unlink(os.path.join(self.nd, "c-%s.json" % sha(r["tool_use_id"])[:24]))
        self.gather()
        b = b'{"a":1,"a":2}'
        h = sha(b)
        self.raw("b-%s.json" % h, b)
        r = self.lst("lines", [], cursor_in="zz")
        r["docs"] = [{"id": "l-z", "version": 1, "sha256": h, "bytes": len(b)}]
        self.rec("c", r)
        self.shape()

    def test_shape_out_dir_other_than_the_window(self):
        self.whole()
        self.lst("lines", [], cursor_in="zz", out_dir=self.out + "x")
        self.shape()
        self.lst("lines", [], cursor_in="zy", out_dir=self.out + "x", saved_dir=os.path.join(self.out + "x", "lines"))
        self.shape(2)
        self.refused("page-capture-shape: 3",
                     lambda: s1page.probe(self.h, S, ADDR, self.out + "-other", now=self.now))

    def test_the_saved_directory_is_the_collection_s(self):
        """The tool reports the directory the files lie in, `<out_dir>/<collection>`, not `out_dir`."""
        r = self.lst("ordo", [("current", 3, {"a": 1})])
        self.assertEqual(r["saved_dir"], os.path.join(self.out, "ordo"))
        r = self.lst("lines", [])                      # no body, so the record alone is counted below
        self.assertEqual(s1page.check(self.h, S, ADDR, self.out, now=self.now),
                         {"ordo": 1, "lines": 0, "harness_extra": 0})
        for saved in (self.out, os.path.join(self.out, "ordo"), os.path.join(self.out, "lines2"),
                      os.path.join(self.out, "lines", "x"), os.path.join(self.out + "x", "lines"), None):
            with self.subTest(saved=saved and os.path.basename(saved)):
                self.rec("c", dict(r, saved_dir=saved))
                self.shape()

    def test_shape_a_collection_that_climbs_is_never_joined(self):
        self.whole()
        self.lst("..", [], cursor_in="zz")
        self.shape()

    def test_shape_get_with_a_body_hash(self):
        self.whole()
        self.get("ordo", "current", 3, docs=[{"id": "current", "version": 3, "sha256": "a" * 64, "bytes": 2}])
        self.shape()

    def test_shape_version_a_bool(self):
        self.whole()
        r = self.lst("lines", [("l-c", 1, {"x": 1})], cursor_in="zz")
        r["docs"][0]["version"] = True
        self.rec("c", r)
        self.shape(2)

    def test_shape_record_key_extra(self):
        self.whole()
        self.write_rec(self.opened)
        r = {"v": 1, "kind": "write", "at": 1.0, "tool_use_id": "toolu_k", "action": "batch",
             "collections": ["*"], "failed": False, "extra": 1}
        self.rec("w", r)
        self.shape()

    # page-not-captured (R7)
    def test_not_captured_words(self):
        self.refused("page-not-captured (hook-silent)")
        self.declined("not-interviewer")
        self.refused("page-not-captured (not-interviewer)",
                     lambda: s1page.probe(self.h, S, ADDR, self.out, now=self.now))
        self.declined("helper")
        self.refused("page-not-captured (not-interviewer)")
        for e in os.listdir(self.nd):
            os.unlink(os.path.join(self.nd, e))
        self.declined("helper")
        self.refused("page-not-captured (helper)",
                     lambda: s1page.probe(self.h, S, ADDR, self.out, now=self.now))
        for e in os.listdir(self.nd):
            os.unlink(os.path.join(self.nd, e))
        self.write_rec(self.opened + 1)
        self.refused("page-not-captured (no-list)",
                     lambda: s1page.probe(self.h, S, ADDR, self.out, now=self.now))
        self.lst("lines", [("l-a", 1, {"x": 1})])
        self.refused("page-not-captured (no-list)")

    def test_not_captured_without_a_window(self):
        s1page.remove_all(self.h, self.envd)
        self.refused("page-not-captured (hook-silent)")

    # P7
    def test_p7_unnamed_and_other(self):
        self.whole()
        self.refused("page-unnamed", lambda: self.gather(address=None))
        self.get("ordo", "current", 3, url="https://example.invalid/artifact/OTHERPAGE")
        self.refused("page-other: 1")

    # P0
    def test_p0_copy_done_missing_or_later(self):
        self.whole()
        self.refused("page-before-fetch", lambda: self.gather(copy_done=None))
        first = min(json.load(open(os.path.join(self.nd, e)))["began"] for e in os.listdir(self.nd)
                    if e.startswith("c-"))
        self.refused("page-before-fetch", lambda: self.gather(copy_done=first - 0.5))
        self.gather(copy_done=first - 1.01)

    # P1
    def test_p1_two_heads(self):
        self.whole()
        self.lst("lines", [("l-c", 1, {"x": 1})])
        self.refused("page-not-whole: 1")

    def test_p1_two_captures_of_one_cursor(self):
        self.whole()
        self.lst("ordo", [("rule", 2, {"r": [1, 2]})], cursor_in="c2")
        self.refused("page-not-whole: 1")

    def test_p1_skipped(self):
        self.lst("ordo", [("current", 3, {"a": 1})])
        self.lst("lines", [("l-a", 1, {"x": 1})], skipped=1)
        self.refused("page-not-whole: 1")

    def test_p1_lines_absent(self):
        self.whole(lines=False)
        self.refused("page-not-whole: 1")
        self.refused("page-not-whole: 1", lambda: s1page.probe(self.h, S, ADDR, self.out, now=self.now))

    def test_p1_last_page_with_a_cursor(self):
        self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")
        self.lst("lines", [("l-a", 1, {"x": 1})])
        self.refused("page-not-whole: 1")

    def test_p1_a_page_with_a_cursor_and_no_docs_is_followed(self):
        self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")
        self.lst("ordo", [], cursor_in="c2")
        self.lst("lines", [("l-a", 1, {"x": 1})])
        self.assertEqual(self.gather().summary, {"ordo": 1, "lines": 1})

    def test_p1_read_by_links_not_file_order(self):
        # the second page's record sorts first by name and began first; the chain is still read by its links
        self.lst("ordo", [("rule", 2, {"r": 1})], cursor_in="c2", began=self.opened + 1)
        self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2", began=self.opened + 40)
        self.lst("lines", [("l-a", 1, {"x": 1})])
        self.assertEqual(self.gather().summary["ordo"], 2)

    def test_p1_a_loop(self):
        self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")
        self.lst("ordo", [("rule", 2, {"r": 1})], cursor_in="c2", next_cursor="c2")
        self.lst("lines", [("l-a", 1, {"x": 1})])
        self.refused("page-not-whole: 1")

    def test_p1_orphan_page(self):
        self.whole()
        self.lst("lines", [("l-q", 1, {"x": 1})], cursor_in="nobody")
        self.refused("page-not-whole: 1")

    # P6
    def test_p6_id_twice_same_version(self):
        self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")
        self.lst("ordo", [("current", 3, {"a": 1})], cursor_in="c2")
        self.lst("lines", [("l-a", 1, {"x": 1})])
        self.refused("page-moved: 1")

    def test_p6_get_version_differs(self):
        self.whole()
        self.get("ordo", "current", 4)
        self.refused("page-moved: 1")

    def test_p6_not_found_for_a_listed_id(self):
        self.whole()
        self.get("lines", "l-a", None, found=False)
        self.refused("page-moved: 1")

    def test_p6_found_get_of_an_unlisted_id(self):
        self.whole()
        self.get("ordo", "agenda", 1)
        self.refused("page-moved: 1")

    def test_p6_not_found_unlisted_passes(self):
        self.whole()
        self.get("ordo", "agenda", None, found=False)
        self.gather()

    # P3
    def test_p3_review_b1_c(self):
        self.opened = self.now - 16 * 60
        shutil.rmtree(os.path.dirname(self.nd))
        self.nd = os.path.join(s1page.root(self.h), S, s1page.open_window(self.h, S, self.out, now=self.opened))
        self.copy_done = self.opened - 100
        self.lst("ordo", [("current", 3, {"a": 1})], began=self.now - 600)
        self.lst("lines", [("l-a", 1, {"x": 1})], began=self.now - 590)
        self.gather()
        self.write_rec(self.now - 60)
        self.refused("page-written-after-capture: 1")
        self.refused("page-written-after-capture: 1",
                     lambda: s1page.check(self.h, S, ADDR, self.out, now=self.now))

    def test_p3_review_b1_d_compares_with_began(self):
        c = self.lst("ordo", [("current", 3, {"a": 1})], began=self.opened + 20, at=self.opened + 30)
        self.lst("lines", [("l-a", 1, {"x": 1})], began=self.opened + 40)
        self.write_rec(c["began"] - 0.5)
        self.gather()
        self.write_rec(c["began"] + 5)
        self.refused("page-written-after-capture: 1")

    def test_p3_a_write_at_the_capture_s_begin_counts(self):
        # build9 verify: "whose `at` is not earlier than the `began`": a write at exactly `began` refuses
        c = self.lst("ordo", [("current", 3, {"a": 1})], began=self.opened + 20, at=self.opened + 30)
        self.lst("lines", [("l-a", 1, {"x": 1})], began=self.opened + 40)
        self.write_rec(c["began"])
        self.refused("page-written-after-capture: 1")

    def test_p3_star_and_other_collections(self):
        self.whole()
        self.write_rec(self.now - 1, collections=("other",))
        self.gather()
        self.write_rec(self.now - 1, collections=("*",), failed=True)
        self.refused("page-written-after-capture: 1")

    def test_p3_write_to_lines_only(self):
        self.whole()
        self.write_rec(self.now - 1, collections=("lines",))
        self.refused("page-written-after-capture: 1")

    # P2
    def test_p2_stale(self):
        self.whole()
        first = self.opened + 10
        self.refused("page-stale", lambda: self.gather(lock_at=first + 901))
        self.gather(lock_at=first + 899)
        s1page.check(self.h, S, ADDR, self.out, now=first + 2000)        # read-only check: no P2

    def test_order_p4_before_shape_and_shape_before_p7(self):
        self.whole()
        self.raw(".t-9-9", b"x")
        self.refused("page-capture-shape: 1", lambda: self.gather(address=None))
        self.foreign(self.now)
        self.refused("page-capture-other: 1")

    def test_check_is_read_only(self):
        self.whole()
        before = sorted(os.listdir(self.nd))
        s1page.check(self.h, S, ADDR, self.out, now=self.now)
        s1page.probe(self.h, S, ADDR, self.out, now=self.now)
        self.assertEqual(sorted(os.listdir(self.nd)), before)

    # probe (R9)
    def test_probe_second_call_not_linked(self):
        self.lst("ordo", [("current", 3, {"a": 1})], next_cursor="c2")
        self.lst("ordo", [("rule", 2, {"a": 1})], cursor_in="c9")
        self.lst("lines", [("l-a", 1, {"x": 1})])
        self.refused("page-not-whole: 1", lambda: s1page.probe(self.h, S, ADDR, self.out, now=self.now))

    def test_probe_a_shape_problem_refuses(self):
        self.whole()
        self.lst("lines", [("a/b", 1, {"x": 1})], cursor_in="zz")
        self.refused("page-capture-shape: 2", lambda: s1page.probe(self.h, S, ADDR, self.out, now=self.now))


class Rows(Page):
    def apply(self, ps, seq=7):
        c = core.open_store(self.h, "rw")
        try:
            c.execute("BEGIN IMMEDIATE")
            t = core.Txn(c, seq, Actor(kind="import", session=S, terminal=True))
            try:
                s1page.apply_into(t, ps)
            except BaseException:
                c.execute("ROLLBACK")
                raise
            c.execute("COMMIT")
        finally:
            c.close()

    def test_rows_compare_equal_after_an_apply(self):
        self.whole()
        ps = self.gather()
        self.apply(ps)
        c = sqlite3.connect(first_import.paths.db(self.h))
        got = s1page.actual(c, 7)
        self.assertEqual(s1page.compare(s1page.expected(ps), got), {"ok": True, "differing": []})
        self.assertEqual(got["page_doc"]["n"], 3)
        self.assertEqual(s1page.actual(c, 8)["page_doc"]["n"], 0)
        c.execute("UPDATE page_doc SET body='{\"x\":1}' WHERE name='rule'")
        self.assertEqual(s1page.compare(s1page.expected(ps), s1page.actual(c, 7))["differing"], ["page_doc"])
        c.execute("UPDATE line SET state='closed' WHERE id='l-b'")
        c.execute("UPDATE doc SET rev=9 WHERE kind='line-rev' AND id='l-a'")
        self.assertEqual(s1page.compare(s1page.expected(ps), s1page.actual(c, 7))["differing"],
                         ["doc", "line", "page_doc"])
        c.close()

    def test_fault_after_page(self):
        self.whole()
        ps = self.gather()
        os.environ["PRINCIPAL_FAULT"] = "import_after_page"
        self.addCleanup(os.environ.pop, "PRINCIPAL_FAULT", None)
        with self.assertRaises(sqlite3.OperationalError):
            self.apply(ps)
        os.environ.pop("PRINCIPAL_FAULT")
        c = sqlite3.connect(first_import.paths.db(self.h))
        self.assertEqual(c.execute("SELECT count(*) FROM page_doc").fetchone()[0], 0)
        c.close()

    def test_p5_the_imported_body_is_the_b_copy(self):
        self.whole()
        os.makedirs(os.path.join(self.out, "ordo"))
        self.raw("current.json", jd({"text": "other " + MARK + "-SAVE"}).encode(), os.path.join(self.out, "ordo"))
        sp = os.path.join(self.scr, "speaker", "ordo")
        os.makedirs(sp)
        self.raw("current.json", jd({"text": MARK + "-SPEAKER"}).encode(), sp)
        ps = self.gather()
        self.apply(ps)
        c = sqlite3.connect(first_import.paths.db(self.h))
        dump = "\n".join(c.iterdump())
        c.close()
        self.assertIn("now " + MARK, dump)
        self.assertNotIn(MARK + "-SAVE", dump)
        self.assertNotIn(MARK + "-SPEAKER", dump)

    def test_recheck_raises_after_a_late_write(self):
        self.whole()
        ps = self.gather()
        s1page.recheck(self.h, S, ps, now=self.now)
        self.write_rec(self.now + 5, collections=("lines",))
        self.refused("page-written-after-capture: 1", lambda: s1page.recheck(self.h, S, ps, now=self.now + 6))

    def test_recheck_stale_after_write_age(self):
        self.whole()
        ps = self.gather()
        self.refused("page-stale", lambda: s1page.recheck(self.h, S, ps, now=self.opened + 7201))
        s1page.recheck(self.h, S, ps, now=self.opened + 7199)

    def test_recheck_an_unreadable_write_record_refuses(self):
        self.whole()
        ps = self.gather()
        self.raw("w-%s.json" % ("1" * 24), b"{broken")
        self.refused("page-written-after-capture: 1", lambda: s1page.recheck(self.h, S, ps, now=self.now))

    def test_recheck_window_gone(self):
        self.whole()
        ps = self.gather()
        shutil.rmtree(os.path.dirname(self.nd))
        self.refused("page-capture-shape: 1", lambda: s1page.recheck(self.h, S, ps, now=self.now))

    def test_recheck_window_of_another_nonce(self):
        # build9 verify: the window file rewritten with another nonce (the old records still standing) refuses
        self.whole()
        ps = self.gather()
        w = json.load(open(os.path.join(os.path.dirname(self.nd), "window.json")))
        w["nonce"] = "e" * 32
        os.makedirs(os.path.join(os.path.dirname(self.nd), w["nonce"]), 0o700)
        os.unlink(os.path.join(os.path.dirname(self.nd), "window.json"))
        self.raw("window.json", jd(w).encode(), os.path.dirname(self.nd))
        self.refused("page-capture-shape: 1", lambda: s1page.recheck(self.h, S, ps, now=self.now))

    def test_recheck_records_gone_under_a_standing_window(self):
        # build9 verify: the nonce directory removed while window.json stands refuses (no write could be read)
        self.whole()
        ps = self.gather()
        shutil.rmtree(self.nd)
        self.refused("page-capture-shape: 1", lambda: s1page.recheck(self.h, S, ps, now=self.now))


class Removal(Page):
    def test_remove_all_removes_out_dir_then_the_window(self):
        self.whole()
        os.makedirs(os.path.join(self.out, "ordo"))
        self.raw("current.json", b"{}", os.path.join(self.out, "ordo"))
        self.assertEqual(s1page.left(self.h, self.envd), 1)
        self.assertEqual(s1page.remove_all(self.h, self.envd), {"removed": True, "page_left": 0})
        self.assertFalse(os.path.lexists(self.out))
        self.assertFalse(os.path.lexists(s1page.root(self.h)))

    def test_unremovable_out_dir_keeps_the_window(self):
        self.whole()
        self.raw("x.json", b"{}", self.out)
        parent = os.path.dirname(self.out)
        os.chmod(parent, 0o500)
        try:
            r = s1page.remove_all(self.h, self.envd)
            self.assertEqual(r, {"removed": False, "page_left": 1})
            self.assertTrue(os.path.isfile(os.path.join(s1page.root(self.h), S, "window.json")))
            self.assertGreater(s1page.left(self.h, self.envd), 0)
        finally:
            os.chmod(parent, 0o700)
        self.assertEqual(s1page.remove_all(self.h, self.envd), {"removed": True, "page_left": 0})
        self.assertFalse(os.path.lexists(self.out))

    def test_link_at_out_dir_is_never_followed(self):
        target = os.path.join(self.claude, "target")
        os.makedirs(target)
        marker = self.raw("marker.txt", b"keep", target)
        os.rmdir(self.out)
        os.symlink(target, self.out)
        s1page.remove_all(self.h, self.envd)
        self.assertTrue(os.path.isfile(marker))
        self.assertFalse(os.path.lexists(self.out))

    def test_page_dir_kept_while_not_empty(self):
        other = os.path.join(self.claude, "proj", "sess2", "scratchpad", "s9")
        os.makedirs(other)
        out2 = s1page.check_scratch(other, self.envd)
        s1page.open_window(self.h, OTHER, out2, now=self.now)
        self.raw("y.json", b"{}", out2)
        os.chmod(os.path.dirname(out2), 0o500)
        try:
            r = s1page.remove_all(self.h, self.envd)
            self.assertEqual(r, {"removed": False, "page_left": 1})
            self.assertTrue(os.path.isdir(s1page.root(self.h)))
            self.assertFalse(os.path.lexists(os.path.join(s1page.root(self.h), S)))
        finally:
            os.chmod(os.path.dirname(out2), 0o700)
        self.assertTrue(s1page.remove_all(self.h, self.envd)["removed"])
        self.assertFalse(os.path.lexists(s1page.root(self.h)))

    def test_a_link_above_out_dir_is_never_followed(self):
        """build9 judge R4 (iii): `speaker` a link to another scratch's `speaker`: nothing behind it is removed."""
        other = os.path.join(self.claude, "proj", "sessB", "scratchpad", "s1")
        behind = os.path.join(other, "speaker", "first-import-page")
        os.makedirs(behind)
        marker = self.raw("marker.json", b"{}", behind)
        shutil.rmtree(os.path.join(self.scr, "speaker"))
        os.symlink(os.path.join(other, "speaker"), os.path.join(self.scr, "speaker"))
        r = s1page.remove_all(self.h, self.envd)
        self.assertTrue(os.path.isfile(marker))
        self.assertTrue(os.path.isfile(os.path.join(s1page.root(self.h), S, "window.json")))
        self.assertEqual(r, {"removed": False, "page_left": 1})

    def test_out_dir_that_cannot_be_placed_stays(self):
        wf = os.path.join(s1page.root(self.h), S, "window.json")
        w = json.load(open(wf))
        elsewhere = os.path.join(self.tmp, "elsewhere", "speaker", "first-import-page")
        os.makedirs(elsewhere)
        w["out_dir"] = elsewhere
        os.chmod(wf, 0o600)
        with open(wf, "w") as fh:
            json.dump(w, fh)
        r = s1page.remove_all(self.h, self.envd)
        self.assertEqual(r, {"removed": False, "page_left": 1})
        self.assertTrue(os.path.isdir(elsewhere))

    def test_also_removes_saved_files_with_no_window(self):
        s1page.remove_all(self.h, self.envd)
        os.makedirs(os.path.join(self.out, "lines"))
        self.raw("l-a.json", b"{}", os.path.join(self.out, "lines"))
        self.assertEqual(s1page.remove_all(self.h, self.envd, also=(self.out,)), {"removed": True, "page_left": 0})
        self.assertFalse(os.path.lexists(self.out))

    def test_also_outside_a_scratch_root_is_never_removed(self):
        # build9 verify: a path of `also` that is not placed (outside every scratch root) stands, removed false
        s1page.remove_all(self.h, self.envd)
        away = os.path.join(self.tmp, "speaker", "first-import-page")
        os.makedirs(away)
        self.raw("keep.json", b"{}", away)
        self.assertEqual(s1page.remove_all(self.h, self.envd, also=(away,)), {"removed": False, "page_left": 0})
        self.assertTrue(os.path.isfile(os.path.join(away, "keep.json")))

    def test_unparsable_window_is_removed(self):
        wf = os.path.join(s1page.root(self.h), S, "window.json")
        with open(wf, "w") as fh:
            fh.write("{")
        self.assertTrue(s1page.remove_all(self.h, self.envd)["removed"])


class LinesBody(Base):
    """R9: a line's body only to `sitting` and `principal`."""

    def test_body_by_kind(self):
        c = core.open_store(self.h, "rw")
        c.execute("INSERT INTO line(owner, id, state, body, seq) VALUES('principal', 'l-a', 'open', ?, 1)",
                  (jd({"q": MARK}),))
        c.commit()
        consult = reads.lines(c, Actor(kind="consult", session="s"))
        self.assertEqual([l["id"] for l in consult["lines"]], ["l-a"])
        self.assertNotIn("body", consult["lines"][0])
        self.assertNotIn(MARK, json.dumps(consult))
        for kind in ("sitting", "principal"):
            self.assertIn(MARK, reads.lines(c, Actor(kind=kind, session="s"))["lines"][0]["body"])
        c.close()


if __name__ == "__main__":
    unittest.main()
