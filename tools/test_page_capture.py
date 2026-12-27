"""Tests of the page capture hook (build9 PAGE-DELTA §1, hooks/page-capture.py), run as a process as the harness
runs it, over made-up payloads in the shape build8/HOOK-SHAPE.md recorded. Made-up data only; a temporary
PRINCIPAL_HOME and HOME only; the window and its `<nonce>/` are made by hand in the seam's format (PACKAGES.md "The
seam"). Every case asserts that the hook exits 0 with both streams empty.

Run: cd tools && python3 -m unittest test_page_capture"""
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
HOOKS = os.path.join(ROOT, "hooks")
HOOK = os.path.join(HOOKS, "page-capture.py")

from store import core, first_import, paths  # noqa: E402
from test_store_first_import import freeze  # noqa: E402

SESSION = "0a1b2c3d-4e5f-6071-8293-a4b5c6d7e8f9"
OTHER = "9f8e7d6c-5b4a-4392-8170-6f5e4d3c2b1a"
NONCE = "0123456789abcdef0123456789abcdef"
URL = "https://example.invalid/artifact/PAGEID"
MARK = "zqmarkqz"
HARNESS = {"__artifactConsentAskCanReachUser": False, "__artifactConsentPin": {"action": "list", "slug": "s"},
           "__artifactDbReadTargetPin": {"asks": [], "dir": None}, "__artifactPlanConsentAsk": False}
#: the seam's literal examples (PACKAGES.md), every key
LIST_KEYS = {"v", "kind", "at", "began", "tool_use_id", "url", "action", "collection", "cursor_in", "input_extra",
             "doc_id_in", "out_dir", "saved_dir", "next_cursor", "skipped", "found", "docs", "problems",
             "harness_extra"}
WRITE_KEYS = {"v", "kind", "at", "tool_use_id", "action", "collections", "failed"}
DECLINED_KEYS = {"v", "kind", "at", "tool_use_id", "word"}


def h(tool_use_id):
    return hashlib.sha256(tool_use_id.encode()).hexdigest()[:24]


class Base(unittest.TestCase):
    offered = True

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="principal-pc-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ph = os.path.join(self.tmp, "ph")
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.project, ".principal"))
        with open(os.path.join(self.project, ".principal", "notebook.json"), "w") as fh:
            json.dump({"artifact": URL, "ai_root": []}, fh)
        if self.offered:
            core.init(home=self.ph, mode="chat")
            freeze(self.ph, URL)
        base = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, base, True)
        self.s1 = os.path.join(base, SESSION, "scratchpad", "s1")
        self.out = os.path.join(self.s1, "speaker", "first-import-page")
        os.makedirs(self.out, mode=0o700)
        os.chmod(self.out, 0o700)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "PRINCIPAL_CALL", "CLAUDE_CONFIG_DIR",
                                 "PRINCIPAL_FAULT")}
        self.env.update(HOME=self.home, PRINCIPAL_HOME=self.ph)
        self.n = 0

    # -- the window, made by hand in the seam's format
    def page(self, session=SESSION):
        return os.path.join(self.ph, "store", "s1", "page", session)

    def window(self, age=0.0, session=SESSION, nonce=NONCE, make_nonce=True, out=None, field=None):
        d = self.page(session)
        os.makedirs(d, mode=0o700, exist_ok=True)
        if make_nonce:
            os.makedirs(os.path.join(d, nonce), mode=0o700, exist_ok=True)
        self.opened = time.time() - age
        with open(os.path.join(d, "window.json"), "w") as fh:
            json.dump({"v": 1, "session": field or session, "nonce": nonce, "opened": self.opened,
                       "out_dir": out or self.out}, fh)
        os.chmod(os.path.join(d, "window.json"), 0o600)
        return os.path.join(d, nonce)

    @property
    def nd(self):
        return os.path.join(self.page(), NONCE)

    def entries(self):
        return sorted(os.listdir(self.nd)) if os.path.isdir(self.nd) else []

    def record(self, kind, tid):
        with open(os.path.join(self.nd, "%s-%s.json" % (kind, h(tid)))) as fh:
            return json.load(fh)

    def all_files(self, top):
        out = []
        for d, _dirs, files in os.walk(top):
            out += [os.path.join(d, f) for f in files]
        return sorted(out)

    def marker_in(self, top):
        for p in self.all_files(top):
            with open(p, "rb") as fh:
                if MARK.encode() in fh.read():
                    return p
        return None

    # -- saved files, as the tool writes them
    def save(self, coll, ident, body=None, out=None):
        d = os.path.join(out or self.out, coll)
        os.makedirs(d, exist_ok=True)
        data = (json.dumps({"n": ident} if body is None else body, indent=2) + "\n").encode() \
            if not isinstance(body, bytes) else body
        p = os.path.join(d, ident + ".json")
        with open(p, "wb") as fh:
            fh.write(data)
        return p, data

    # -- payloads
    def tid(self):
        self.n += 1
        return "toolu_%d" % self.n

    def call(self, tool_input, response=None, agent="principal:interviewer", agent_id=None, event="PostToolUse",
             tid=None, duration=300):
        c = {"session_id": SESSION, "transcript_path": "/x", "cwd": self.project, "permission_mode": "default",
             "hook_event_name": event, "tool_name": "ArtifactData", "tool_use_id": tid or self.tid(),
             "tool_input": tool_input, "prompt_id": "p", "model": "m", "effort": {"level": "x"},
             "context_window": {"context_window_size": 1}}
        if duration is not None:
            c["duration_ms"] = duration
        if response is not None:
            c["tool_response"] = response
        if agent is not None:
            c["agent_type"] = agent
        if agent_id is not None:
            c["agent_id"] = agent_id
        return c

    def list_call(self, coll="ordo", docs=(("current", 3),), out=None, cursor=None, next_cursor=None,
                  skipped=(), saved_dir=None, extra_files=(), data=None, **kw):
        """A list with `out_dir`: each doc saved, the payload naming each file and, as the tool does, the
        directory they lie in (`<out_dir>/<collection>`)."""
        out = out or self.out
        files, dl = [], []
        for ident, version in docs:
            p, b = self.save(coll, ident, out=out) if not os.path.exists(os.path.join(out, coll, ident + ".json")) \
                else (os.path.join(out, coll, ident + ".json"), None)
            size = len(b) if b is not None else os.path.getsize(p)
            files.append({"id": ident, "version": version, "updatedAt": "t", "bytes": size, "path": p})
            dl.append({"id": ident, "version": version, "updatedAt": "t", "data": dict(data or {})})
        files += list(extra_files)
        query = {"limit": 1}
        if cursor is not None:
            query["cursor"] = cursor
        ti = dict(HARNESS, action="list", url=URL, collection=coll, query=query, out_dir=out)
        db = {"op": "list", "collection": coll, "docs": dl,
              "saved": {"dir": saved_dir or os.path.join(out, coll), "files": files, "skipped": list(skipped)}}
        if next_cursor is not None:
            db["next_cursor"] = next_cursor
        return self.call(ti, {"db_read": db}, **kw)

    def get_call(self, coll="ordo", ident="current", version=3, data=None, found=True, **kw):
        ti = dict(HARNESS, action="get", url=URL, collection=coll, doc_id=ident)
        db = {"op": "get", "collection": coll, "doc_id": ident, "found": found,
              "docs": [{"id": ident, "version": version, "updatedAt": "t", "data": data or {"a": 1}}]}
        return self.call(ti, {"db_read": db}, **kw)

    def batch_call(self, writes=(("ordo",),), **kw):
        ti = {"action": "batch", "url": URL, "writes": [{"op": "set", "collection": c[0], "doc_id": "d",
                                                         "data": {"x": MARK}} for c in writes]}
        return self.call(ti, {"ok": True}, **kw)

    # -- the hook, as a process
    def run_hook(self, call=None, raw=None, hook=HOOK, cwd=None):
        data = raw if raw is not None else json.dumps(call).encode()
        r = subprocess.run([sys.executable, "-B", hook], input=data, capture_output=True, env=self.env,
                           timeout=60, cwd=cwd or self.tmp)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        return r


class TSilence(Base):
    def test_garbage_stdin_writes_nothing(self):
        self.window()
        for raw in (b"", b"{not json", b"\xff\xfe", b"[]", b"null", b'{"tool_name": "ArtifactData"}',
                    json.dumps({"tool_name": "ArtifactData", "session_id": "../x",
                                "tool_input": {"action": "batch"}}).encode()):
            self.run_hook(raw=raw)
        self.assertEqual(self.entries(), [])

    def test_kinds_failing_to_load_is_rc0_and_no_byte(self):
        """N10: the streams are silenced first; a kinds.py that prints and raises still leaves rc 0, no byte."""
        plugin = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, plugin, True)
        shutil.copytree(HOOKS, os.path.join(plugin, "hooks"), ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(plugin, "hooks", "kinds.py"), "w") as fh:
            fh.write("import os\nos.write(1, b'noise')\nos.write(2, b'noise')\nraise RuntimeError('broken')\n")
        self.window()
        self.run_hook(self.batch_call(), hook=os.path.join(plugin, "hooks", "page-capture.py"))
        self.assertEqual(self.entries(), [])

    def test_seam_constants(self):
        text = open(HOOK, encoding="utf-8").read()
        self.assertIn("\nAGE = 900\n", text)
        self.assertIn("\nWRITE_AGE = 7200\n", text)


class TWindow(Base):
    def test_no_window_writes_and_makes_nothing(self):
        self.run_hook(self.batch_call())
        self.run_hook(self.list_call())
        self.assertFalse(os.path.exists(os.path.join(self.ph, "store", "s1", "page")))

    def test_a_foreign_window_writes_nothing(self):
        self.window(session=OTHER)
        self.run_hook(self.batch_call())
        self.run_hook(self.list_call())
        self.assertEqual(os.listdir(os.path.join(self.page(OTHER), NONCE)), [])
        self.assertFalse(os.path.exists(self.page()))
        self.window(field=OTHER)                       # this session's directory, another's window
        self.run_hook(self.batch_call())
        self.assertEqual(self.entries(), [])

    def test_a_window_16_minutes_old_takes_no_read(self):
        self.window(age=16 * 60)
        self.run_hook(self.list_call())
        self.run_hook(self.get_call())
        self.assertEqual(self.entries(), [])

    def test_a_window_in_the_future_takes_nothing(self):
        self.window(age=-120)
        self.run_hook(self.batch_call())
        self.run_hook(self.list_call())
        self.assertEqual(self.entries(), [])

    def test_no_nonce_directory_no_file_no_directory(self):
        """review B2: the hook creates no directory."""
        self.window(make_nonce=False)
        self.run_hook(self.batch_call())
        self.run_hook(self.list_call())
        self.assertEqual(os.listdir(self.page()), ["window.json"])

    def test_a_window_20_minutes_old_logs_a_write_and_no_read(self):
        """review B1 (a)."""
        self.window(age=20 * 60)
        self.run_hook(self.list_call())
        self.assertEqual(self.entries(), [])
        c = self.batch_call()
        self.run_hook(c)
        self.assertEqual(self.entries(), ["w-%s.json" % h(c["tool_use_id"])])

    def test_a_window_past_write_age_logs_nothing(self):
        self.window(age=7300)
        self.run_hook(self.batch_call())
        self.assertEqual(self.entries(), [])


class TWrites(Base):
    def test_a_write_record_holds_the_collections_and_no_value(self):
        self.window()
        c = self.batch_call(writes=(("ordo",), ("lines",), ("ordo",)))
        self.run_hook(c)
        rec = self.record("w", c["tool_use_id"])
        self.assertEqual(set(rec), WRITE_KEYS)
        self.assertEqual((rec["v"], rec["kind"], rec["action"], rec["collections"], rec["failed"],
                          rec["tool_use_id"]), (1, "write", "batch", ["lines", "ordo"], False, c["tool_use_id"]))
        self.assertIsNone(self.marker_in(self.ph))
        self.assertNotIn(URL, json.dumps(rec))           # N9: no url

    def test_unreadable_or_unnamed_collections_are_star(self):
        self.window()
        for ti in ({"action": "set", "url": URL, "collection": "ordo", "doc_id": "x"},
                   {"action": "profiles", "url": URL},
                   {"action": "batch", "url": URL, "writes": "x"},
                   {"action": "batch", "url": URL, "writes": [{"collection": 3}]},
                   {"url": URL, "collection": "ordo"},
                   "garbage"):
            c = self.call(ti)
            self.run_hook(c)
            want = ["ordo"] if isinstance(ti, dict) and ti.get("collection") == "ordo" else ["*"]
            self.assertEqual(self.record("w", c["tool_use_id"])["collections"], want, ti)

    def test_an_unreadable_collection_beside_a_readable_one_is_star(self):
        """build9 judge R4 (i), (ii): one unreadable name makes the whole write `*`."""
        self.window()
        for ti in ({"action": "batch", "url": URL, "writes": [{"collection": "other"}, {"collection": 3}]},
                   {"action": "batch", "url": URL, "collection": "other", "writes": "x"}):
            c = self.call(ti)
            self.run_hook(c)
            self.assertEqual(self.record("w", c["tool_use_id"])["collections"], ["*"], ti)

    def test_a_write_to_another_collection_is_logged(self):
        self.window()
        c = self.batch_call(writes=(("other",),))
        self.run_hook(c)
        self.assertEqual(self.record("w", c["tool_use_id"])["collections"], ["other"])

    def test_a_failed_write_is_star_and_a_failed_read_nothing(self):
        """review B1 (b)."""
        self.window()
        c = self.batch_call(event="PostToolUseFailure")
        self.run_hook(c)
        rec = self.record("w", c["tool_use_id"])
        self.assertEqual((rec["collections"], rec["failed"]), (["*"], True))
        self.run_hook(self.list_call(event="PostToolUseFailure"))
        self.assertEqual(self.entries(), ["w-%s.json" % h(c["tool_use_id"])])

    def test_a_helper_s_write_is_logged(self):
        """R6: no thread check on a write."""
        self.window()
        c = self.batch_call(agent="principal:coordinator", agent_id="a1")
        self.run_hook(c)
        self.assertEqual(self.record("w", c["tool_use_id"])["collections"], ["ordo"])

    def test_a_write_while_not_offered_is_logged(self):
        self.window()
        os.unlink(paths.db(self.ph))
        self.assertNotEqual(first_import.state(self.ph, self.env, self.project)["state"], "offered")
        c = self.batch_call()
        self.run_hook(c)
        self.assertEqual(len(self.entries()), 1)


class TNotOffered(Base):
    offered = False

    def test_no_store_no_file(self):
        self.window()
        self.run_hook(self.list_call())
        self.run_hook(self.list_call(agent_id="a1"))
        self.run_hook(self.get_call(agent=None))
        self.assertEqual(self.entries(), [])


class TState(Base):
    def test_checked_ok_writes_no_file(self):
        rep = first_import.report_path(self.ph)
        os.makedirs(os.path.dirname(rep), exist_ok=True)
        with open(rep, "w") as fh:
            json.dump({"client_id": "cid-1", "compare": {"ok": True}}, fh)
        c = sqlite3.connect(paths.db(self.ph))
        with c:
            c.execute("INSERT INTO txn(at, kind, client_id) VALUES ('t', 'import', 'cid-1')")
        c.close()
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "checked-ok")
        self.window()
        self.run_hook(self.list_call())
        self.run_hook(self.list_call(agent_id="a1"))
        self.run_hook(self.list_call(agent=None))
        self.assertEqual(self.entries(), [])

    def test_offered_here(self):
        self.assertEqual(first_import.state(self.ph, self.env, self.project)["state"], "offered")


class TReads(Base):
    def test_a_list_with_out_dir_is_captured(self):
        nd = self.window()
        c = self.list_call(docs=(("current", 3), ("rule", 2)), next_cursor="c2")
        before = self.all_files(self.out)
        self.run_hook(c)
        rec = self.record("c", c["tool_use_id"])
        self.assertEqual(set(rec), LIST_KEYS)
        self.assertEqual(rec["problems"], [])
        self.assertEqual((rec["v"], rec["kind"], rec["action"], rec["collection"], rec["url"], rec["cursor_in"],
                          rec["next_cursor"], rec["doc_id_in"], rec["input_extra"], rec["skipped"], rec["found"]),
                         (1, "capture", "list", "ordo", URL, None, "c2", False, [], 0, None))
        self.assertEqual((rec["out_dir"], rec["saved_dir"]), (self.out, os.path.join(self.out, "ordo")))
        self.assertAlmostEqual(rec["began"], rec["at"] - 0.3, places=6)
        self.assertLessEqual(rec["at"], time.time())
        names = {"c-%s.json" % h(c["tool_use_id"])}
        for d in rec["docs"]:
            with open(os.path.join(self.out, "ordo", d["id"] + ".json"), "rb") as fh:
                data = fh.read()
            self.assertEqual((d["sha256"], d["bytes"]), (hashlib.sha256(data).hexdigest(), len(data)))
            with open(os.path.join(nd, "b-%s.json" % d["sha256"]), "rb") as fh:
                self.assertEqual(fh.read(), data)
            names.add("b-%s.json" % d["sha256"])
        self.assertEqual([(d["id"], d["version"]) for d in rec["docs"]], [("current", 3), ("rule", 2)])
        self.assertEqual(set(self.entries()), names)                     # no .t- file left
        for n in names:
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(nd, n)).st_mode), 0o600)
        self.assertEqual(self.all_files(self.out), before)                # R1: out_dir only what the test put

    def test_the_next_page_carries_its_cursor_in(self):
        self.window()
        c = self.list_call(docs=(("agenda", 1),), cursor="c2")
        self.run_hook(c)
        self.assertEqual(self.record("c", c["tool_use_id"])["cursor_in"], "c2")

    def test_lines_are_captured(self):
        self.window()
        c = self.list_call(coll="lines", docs=(("l1", 4),))
        self.run_hook(c)
        rec = self.record("c", c["tool_use_id"])
        self.assertEqual((rec["collection"], rec["problems"], len(rec["docs"])), ("lines", [], 1))
        self.assertEqual(rec["saved_dir"], os.path.join(self.out, "lines"))

    def test_another_collection_writes_nothing(self):
        self.window()
        self.run_hook(self.list_call(coll="other"))
        self.run_hook(self.get_call(coll="other"))
        self.run_hook(self.list_call(coll="other", agent_id="a1"))
        self.assertEqual(self.entries(), [])

    def test_a_get_records_id_version_found_only(self):
        self.window()
        c = self.get_call(data={"secret": MARK})
        r = self.run_hook(c)
        rec = self.record("c", c["tool_use_id"])
        self.assertEqual(set(rec), LIST_KEYS)
        self.assertEqual((rec["action"], rec["doc_id_in"], rec["out_dir"], rec["saved_dir"], rec["next_cursor"],
                          rec["found"], rec["docs"], rec["problems"]),
                         ("get", True, None, None, None, True,
                          [{"id": "current", "version": 3, "sha256": None, "bytes": None}], []))
        self.assertIsNone(self.marker_in(self.ph))                       # R6: a get's data is never copied
        self.assertNotIn(MARK.encode(), r.stdout + r.stderr)

    def test_a_get_not_found_names_the_asked_id(self):
        """build9 judge R3: a get that finds nothing carries no document; the record names the id asked for, so P6
        reads a listed id not found as `page-moved` (through the hook, then the loader as `--capture-check` runs it)."""
        from store import s1page
        self.window()
        self.run_hook(self.list_call(docs=(("current", 3),)))
        self.run_hook(self.list_call(coll="lines", docs=(("l1", 4),)))
        miss = []
        for ident in ("zz", "current"):
            c = self.get_call(ident=ident, found=False)
            c["tool_response"]["db_read"]["docs"] = []
            self.run_hook(c)
            rec = self.record("c", c["tool_use_id"])
            self.assertEqual((rec["problems"], rec["found"], rec["docs"]),
                             ([], False, [{"id": ident, "version": None, "sha256": None, "bytes": None}]))
            try:
                miss.append(s1page.check(self.ph, SESSION, "PAGEID", None))
            except first_import.Fault as e:
                miss.append(str(e))
        self.assertEqual(miss[0], {"ordo": 1, "lines": 1, "harness_extra": 0})     # an unlisted id not found: whole
        self.assertIn("page-moved: 1", miss[1])                          # a listed id not found: moved

    def test_a_list_without_out_dir_copies_no_body(self):
        self.window()
        ti = dict(HARNESS, action="list", url=URL, collection="ordo", query={"limit": 1})
        db = {"op": "list", "collection": "ordo",
              "docs": [{"id": "current", "version": 3, "updatedAt": "t", "data": {"secret": MARK}}]}
        c = self.call(ti, {"db_read": db})
        self.run_hook(c)
        rec = self.record("c", c["tool_use_id"])
        self.assertEqual((rec["problems"], rec["docs"]), (["no-out-dir"], []))
        self.assertIsNone(self.marker_in(self.ph))
        self.assertEqual(self.entries(), ["c-%s.json" % h(c["tool_use_id"])])

    def test_a_query_is_a_problem(self):
        self.window()
        ti = dict(HARNESS, action="query", url=URL, collection="ordo", query={"where": {}})
        c = self.call(ti, {"db_read": {"op": "query", "collection": "ordo", "docs": []}})
        self.run_hook(c)
        rec = self.record("c", c["tool_use_id"])
        self.assertEqual((rec["problems"], rec["docs"]), (["query"], []))

    def test_a_call_delivered_twice_is_recorded_once(self):
        """R5."""
        self.window()
        c = self.list_call()
        self.run_hook(c)
        first = self.entries()
        with open(os.path.join(self.nd, first[-1]), "rb") as fh:
            rec = fh.read()
        self.run_hook(c)
        self.assertEqual(self.entries(), first)
        with open(os.path.join(self.nd, first[-1]), "rb") as fh:
            self.assertEqual(fh.read(), rec)
        w = self.batch_call()
        self.run_hook(w)
        self.run_hook(w)
        self.assertEqual(len(self.entries()), len(first) + 1)

    def test_a_second_delivery_with_another_body_writes_no_stray_body(self):
        self.window()
        c = self.list_call()
        self.run_hook(c)
        first = self.entries()
        path = c["tool_response"]["db_read"]["saved"]["files"][0]["path"]
        with open(path, "w") as fh:
            fh.write('{\n  "n": "cUrrent"\n}\n')                          # same size, other bytes
        self.assertEqual(os.path.getsize(path), c["tool_response"]["db_read"]["saved"]["files"][0]["bytes"])
        self.run_hook(c)
        self.assertEqual(self.entries(), first)


class TThread(Base):
    """The bash gate's rule (kind-bash-gate.py `speaker_permit`), R6."""

    def test_a_helper_s_read_is_declined(self):
        self.window()
        c = self.list_call(agent_id="a1")
        self.run_hook(c)
        rec = self.record("d", c["tool_use_id"])
        self.assertEqual(set(rec), DECLINED_KEYS)
        self.assertEqual((rec["kind"], rec["word"], rec["tool_use_id"]), ("declined", "helper", c["tool_use_id"]))
        self.assertEqual(self.entries(), ["d-%s.json" % h(c["tool_use_id"])])    # no c-, no b-

    def test_no_agent_type_is_not_the_interviewer(self):
        self.window()
        c = self.list_call(agent=None)
        self.run_hook(c)
        self.assertEqual(self.record("d", c["tool_use_id"])["word"], "not-interviewer")
        self.assertEqual(len(self.entries()), 1)

    def test_another_kind_is_not_the_interviewer(self):
        self.window()
        for agent in ("principal:coordinator", "general-purpose", "x:interviewer-ish"):
            c = self.get_call(agent=agent)
            self.run_hook(c)
            self.assertEqual(self.record("d", c["tool_use_id"])["word"], "not-interviewer", agent)
        self.assertFalse(any(e.startswith(("c-", "b-")) for e in self.entries()))


class TBodies(Base):
    """R3: each saved file bound to the payload and the window."""

    def one(self, c):
        self.run_hook(c)
        rec = self.record("c", c["tool_use_id"])
        return rec

    def no_body(self, rec, word):
        self.assertIn(word, rec["problems"])
        for d in rec["docs"]:
            self.assertEqual((d["sha256"], d["bytes"]), (None, None))
        self.assertFalse(any(e.startswith("b-") for e in self.entries()))

    def test_dotdot_and_slash_ids_are_id_and_nothing_climbed_is_copied(self):
        self.window()
        self.save("ordo", ".", {"m": MARK})               # <out>/ordo/...json: what id ".." names
        c = self.list_call(docs=((".", 1),))
        c["tool_response"]["db_read"]["docs"][0]["id"] = ".."
        c["tool_response"]["db_read"]["saved"]["files"][0]["id"] = ".."
        p = os.path.join(self.out, "ordo", "...json")
        os.replace(os.path.join(self.out, "ordo", "..json"), p)
        c["tool_response"]["db_read"]["saved"]["files"][0]["path"] = p
        c["tool_response"]["db_read"]["saved"]["files"][0]["bytes"] = os.path.getsize(p)
        rec = self.one(c)
        self.assertEqual(rec["problems"], ["id"])
        self.no_body(rec, "id")
        os.makedirs(os.path.join(self.out, "ordo", "a"))
        self.save("ordo", "a/b", {"m": MARK})
        c = self.list_call(docs=(("a/b", 1),))
        rec = self.one(c)
        self.assertEqual(rec["problems"], ["id"])
        self.assertIsNone(self.marker_in(self.ph))

    def test_an_id_outside_safe_is_id(self):
        self.window()
        rec = self.one(self.list_call(docs=(("x~y", 1),)))
        self.assertEqual(rec["problems"], ["id"])

    def test_a_link_at_the_collection_directory_is_out_dir(self):
        self.window()
        elsewhere = os.path.join(self.tmp, "elsewhere")
        self.save("ordo", "current", {"m": MARK}, out=elsewhere)
        os.symlink(os.path.join(elsewhere, "ordo"), os.path.join(self.out, "ordo"))
        rec = self.one(self.list_call())
        self.assertEqual((rec["problems"], rec["docs"]), (["out-dir"], []))
        self.no_body(rec, "out-dir")
        self.assertIsNone(self.marker_in(self.ph))

    def test_a_file_outside_the_collection_directory_is_file(self):
        self.window()
        c = self.list_call()
        for top, coll in ((os.path.join(self.tmp, "elsewhere"), "ordo"), (self.out, "lines")):
            p, _ = self.save(coll, "current", out=top)
            c["tool_use_id"] = self.tid()
            c["tool_response"]["db_read"]["saved"]["files"][0]["path"] = p
            rec = self.one(c)
            self.assertEqual(rec["problems"], ["file"])
            self.no_body(rec, "file")

    def test_a_link_at_the_file_is_file(self):
        self.window()
        elsewhere = os.path.join(self.tmp, "elsewhere")
        target, data = self.save("x", "current", {"m": MARK}, out=elsewhere)
        os.makedirs(os.path.join(self.out, "ordo"))
        os.symlink(target, os.path.join(self.out, "ordo", "current.json"))
        rec = self.one(self.list_call())
        self.no_body(rec, "file")

    def test_a_path_with_another_name_is_file(self):
        self.window()
        c = self.list_call()
        p, _ = self.save("ordo", "other")
        c["tool_response"]["db_read"]["saved"]["files"][0]["path"] = p
        self.no_body(self.one(c), "file")

    def test_a_hard_link_is_file(self):
        self.window()
        target, _ = self.save("x", "current", out=os.path.join(self.tmp, "elsewhere"))
        os.makedirs(os.path.join(self.out, "ordo"))
        os.link(target, os.path.join(self.out, "ordo", "current.json"))
        self.no_body(self.one(self.list_call()), "file")

    def test_a_file_older_than_the_window_is_file(self):
        self.window()
        p, _ = self.save("ordo", "current")
        os.utime(p, (self.opened - 10, self.opened - 10))
        self.no_body(self.one(self.list_call()), "file")

    def test_out_dir_0755_is_out_dir(self):
        self.window()
        c = self.list_call()
        os.chmod(self.out, 0o755)
        rec = self.one(c)
        self.assertEqual((rec["problems"], rec["docs"]), (["out-dir"], []))
        self.assertEqual(self.entries(), ["c-%s.json" % h(c["tool_use_id"])])

    def test_a_relative_out_dir_is_out_dir(self):
        self.window()
        c = self.list_call()
        c["tool_input"]["out_dir"] = os.path.join("speaker", "first-import-page")
        self.run_hook(c, cwd=self.s1)                      # resolved from here it would be the window's
        rec = self.record("c", c["tool_use_id"])
        self.assertEqual((rec["problems"], rec["docs"], rec["out_dir"]), (["out-dir"], [], None))

    def test_out_dir_a_link_is_out_dir(self):
        self.window()
        link = os.path.join(self.s1, "speaker", "alias")
        os.symlink(self.out, link)
        c = self.list_call()
        c["tool_input"]["out_dir"] = link
        self.assertEqual(self.one(c)["problems"], ["out-dir"])

    def test_saved_dir_elsewhere_is_out_dir(self):
        self.window()
        other = os.path.join(self.tmp, "other")
        os.makedirs(other, mode=0o700)
        for saved in (other, self.out, os.path.join(self.out, "lines"), os.path.join(self.out, "ordo", "x"),
                      os.path.join(other, "ordo")):         # the window's own out_dir is not where the files lie
            with self.subTest(saved=os.path.basename(saved)):
                rec = self.one(self.list_call(saved_dir=saved))
                self.assertEqual((rec["problems"], rec["docs"], rec["saved_dir"]), (["out-dir"], [], saved))
                self.no_body(rec, "out-dir")

    def test_a_relative_saved_dir_is_out_dir(self):
        self.window()
        c = self.list_call(saved_dir="ordo")                # resolved from the hook's own directory, it would hold
        self.run_hook(c, cwd=self.out)
        rec = self.record("c", c["tool_use_id"])
        self.assertEqual((rec["problems"], rec["saved_dir"]), (["out-dir"], None))
        self.no_body(rec, "out-dir")

    def test_an_out_dir_named_through_a_link_above_it_is_captured(self):
        """Both directories are compared resolved; a link at the collection's directory is refused all the same."""
        self.window()
        via = os.path.join(self.tmp, "via")
        os.symlink(os.path.dirname(self.out), via)
        rec = self.one(self.list_call(out=os.path.join(via, os.path.basename(self.out))))
        self.assertEqual((rec["problems"], len(rec["docs"])), ([], 1))
        self.assertEqual((rec["out_dir"], rec["saved_dir"]), (self.out, os.path.join(self.out, "ordo")))

    def test_the_window_s_out_dir_elsewhere_is_out_dir(self):
        other = os.path.join(self.tmp, "other")
        os.makedirs(other, mode=0o700)
        self.window(out=other)
        self.assertEqual(self.one(self.list_call())["problems"], ["out-dir"])

    def test_a_size_mismatch_is_bytes(self):
        self.window()
        c = self.list_call()
        c["tool_response"]["db_read"]["saved"]["files"][0]["bytes"] += 1
        self.no_body(self.one(c), "bytes")
        c = self.list_call(tid="toolu_big")
        c["tool_response"]["db_read"]["saved"]["files"][0]["bytes"] -= 1
        self.assertEqual(self.one(c)["problems"], ["bytes"])

    def test_a_size_over_8_mib_is_bytes(self):
        self.window()
        big = b'{"a": "' + b"x" * (8 << 20) + b'"}'
        self.save("ordo", "current", big)
        c = self.list_call()
        self.assertEqual(c["tool_response"]["db_read"]["saved"]["files"][0]["bytes"], len(big))
        self.no_body(self.one(c), "bytes")

    def test_nan_and_a_key_twice_are_json(self):
        self.window()
        for ident, body in (("n1", b'{"a": NaN}\n'), ("n2", b'{"a": 1, "a": 2}\n'), ("n3", b'[1]\n'),
                            ("n4", b'{"a": Infinity}\n'), ("n5", b'\xff\n')):
            self.save("ordo", ident, body)
            rec = self.one(self.list_call(docs=((ident, 1),)))
            self.assertEqual(rec["problems"], ["json"], ident)
        self.assertFalse(any(e.startswith("b-") for e in self.entries()))

    def test_numbers_the_rows_cannot_hold_and_a_lone_surrogate_are_json(self):
        """build9 judge B1 (b), (c): parsed, yet not JSON again as UTF-8."""
        self.window()
        for ident, body in (("i1", b'{"n": 1e999}\n'), ("i2", b'{"n": -1e999}\n'), ("i3", b'{"s": "\\ud83d"}\n')):
            self.save("ordo", ident, body)
            rec = self.one(self.list_call(docs=((ident, 1),)))
            self.assertEqual(rec["problems"], ["json"], ident)
        self.assertFalse(any(e.startswith("b-") for e in self.entries()))

    def test_data_in_a_saved_list_is_data(self):
        self.window()
        rec = self.one(self.list_call(data={"secret": MARK}))
        self.no_body(rec, "data")
        self.assertIsNone(self.marker_in(self.ph))

    def test_one_bad_document_leaves_the_others(self):
        self.window()
        c = self.list_call(docs=(("current", 3), ("rule", 2)))
        c["tool_response"]["db_read"]["saved"]["files"][1]["bytes"] += 1
        rec = self.one(c)
        self.assertEqual(rec["problems"], ["bytes"])
        self.assertIsNotNone(rec["docs"][0]["sha256"])
        self.assertIsNone(rec["docs"][1]["sha256"])
        self.assertEqual(sum(e.startswith("b-") for e in self.entries()), 1)

    def test_skipped_is_recorded(self):
        self.window()
        rec = self.one(self.list_call(skipped=({"id": "x", "reason": "r"},)))
        self.assertEqual((rec["skipped"], rec["problems"]), (1, []))


class TShape(Base):
    """R4: one test per clause."""

    def problems(self, c):
        self.run_hook(c)
        rec = self.record("c", c["tool_use_id"])
        return rec

    def response(self, c):
        rec = self.problems(c)
        self.assertEqual((rec["problems"], rec["docs"]), (["response"], []), c)
        self.assertFalse(any(e.startswith("b-") for e in self.entries()))

    def test_a_foreign_key_in_the_response(self):
        self.window()
        c = self.list_call()
        c["tool_response"]["foreign"] = 1
        self.response(c)

    def test_a_foreign_key_in_db_read(self):
        self.window()
        c = self.list_call()
        c["tool_response"]["db_read"]["foreign"] = 1
        self.response(c)

    def test_a_foreign_key_in_a_doc_and_a_file(self):
        self.window()
        c = self.list_call()
        c["tool_response"]["db_read"]["docs"][0]["foreign"] = 1
        self.response(c)
        c = self.list_call()
        c["tool_response"]["db_read"]["saved"]["files"][0]["foreign"] = 1
        self.response(c)
        c = self.list_call()
        c["tool_response"]["db_read"]["saved"]["foreign"] = 1
        self.response(c)

    def test_a_new_harness_key_is_noted_and_captured(self):
        """2026-12-24: the harness adds keys as it changes; its prefix is exempt, a new name noted, no value kept."""
        self.window()
        c = self.list_call()
        c["tool_input"].update({"__artifactUserOnlyConsentAsk": True, "__artifactDisplayTarget": {"slug": MARK}})
        rec = self.problems(c)
        self.assertEqual((rec["input_extra"], rec["problems"]), ([], []))
        self.assertEqual(rec["harness_extra"], ["__artifactDisplayTarget", "__artifactUserOnlyConsentAsk"])
        self.assertIn("b-%s.json" % rec["docs"][0]["sha256"], self.entries())
        self.assertIsNone(self.marker_in(self.nd))
        c = self.get_call()
        c["tool_input"]["__artifactDisplayTarget"] = None
        rec = self.problems(c)
        self.assertEqual((rec["input_extra"], rec["harness_extra"]), ([], ["__artifactDisplayTarget"]))

    def test_the_four_known_harness_keys_are_not_noted(self):
        self.window()
        rec = self.problems(self.list_call())
        self.assertEqual((rec["input_extra"], rec["harness_extra"]), ([], []))

    def test_a_key_without_the_exact_prefix_is_input_extra(self):
        self.window()
        c = self.list_call()
        c["tool_input"].update({k: 1 for k in ("__x", "__artifacX", "_artifactX", "__Artifactx", "x__artifact",
                                                   "where")})
        c["tool_input"]["query"].update({"where": {}, "__artifactX": 1})      # a query key is never exempt
        rec = self.problems(c)
        self.assertEqual(rec["input_extra"], ["__Artifactx", "__artifacX", "__x", "_artifactX", "where", "x__artifact",
                                              "query.__artifactX", "query.where"])
        self.assertEqual(rec["harness_extra"], [])

    def test_an_extra_saved_file(self):
        self.window()
        p, b = self.save("ordo", "rule")
        self.response(self.list_call(extra_files=({"id": "rule", "version": 1, "updatedAt": "t",
                                                   "bytes": len(b), "path": p},)))

    def test_a_doc_with_no_file_and_versions_that_differ(self):
        self.window()
        c = self.list_call()
        c["tool_response"]["db_read"]["saved"]["files"] = []
        self.response(c)
        c = self.list_call()
        c["tool_response"]["db_read"]["saved"]["files"][0]["version"] = 4
        self.response(c)

    def test_an_id_twice(self):
        self.window()
        c = self.list_call()
        db = c["tool_response"]["db_read"]
        db["docs"].append(dict(db["docs"][0], version=4))
        db["saved"]["files"].append(dict(db["saved"]["files"][0], version=4))
        self.response(c)

    def test_a_collection_that_differs(self):
        self.window()
        c = self.list_call()
        c["tool_response"]["db_read"]["collection"] = "lines"
        self.response(c)

    def test_saved_absent(self):
        self.window()
        c = self.list_call()
        del c["tool_response"]["db_read"]["saved"]
        self.response(c)

    def test_version_true(self):
        self.window()
        c = self.list_call()
        c["tool_response"]["db_read"]["docs"][0]["version"] = True
        c["tool_response"]["db_read"]["saved"]["files"][0]["version"] = True
        self.response(c)
        c = self.get_call(version=True)
        self.response(c)

    def test_duration_absent_or_not_a_number(self):
        self.window()
        self.response(self.list_call(duration=None))
        self.response(self.list_call(duration="5"))
        self.response(self.list_call(duration=True))

    def test_duration_below_zero(self):
        """build9 judge B1 (a): `began` after `at` is no shape recorded."""
        self.window()
        self.response(self.list_call(duration=-1))
        self.response(self.get_call(duration=-600000))

    def test_tool_use_id_not_a_string(self):
        self.window()
        c = self.list_call()
        c["tool_use_id"] = 7
        self.run_hook(c)
        [name] = self.entries()
        with open(os.path.join(self.nd, name)) as fh:
            rec = json.load(fh)
        self.assertEqual((rec["problems"], rec["tool_use_id"]), (["response"], None))

    def test_a_response_that_is_not_an_object(self):
        self.window()
        c = self.list_call()
        c["tool_response"] = "text"
        self.response(c)
        c = self.list_call()
        c["tool_response"]["db_read"]["next_cursor"] = 3
        self.response(c)
        c = self.get_call()
        c["tool_response"]["db_read"]["found"] = "yes"
        self.response(c)


if __name__ == "__main__":
    unittest.main()
