"""Tests of the docs-write gate (hooks/docs-write-gate.py): the frozen notebook by its id, and no other document.

Made-up data and temporary homes only. Run: cd tools && python3 -m unittest test_docs_gate"""

import datetime
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GATE = os.path.join(ROOT, "hooks", "docs-write-gate.py")
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import record  # noqa: E402
from store import core, frozen, paths  # noqa: E402

USER = kit.actor("principal", "terminal")
ME = kit.actor("sitting", "sess-now")
DOC = "00000000-aaaa-4bbb-8ccc-000000000001"
OTHER = "00000000-aaaa-4bbb-8ccc-000000000002"
LINK = "https://example.invalid/artifact/"
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
BIG = "f0e1d2c3-aaaa-4bbb-8ccc-0000000000aa"          # invented, and as long in base 58 as a true one
BIG2 = "f0e1d2c3-aaaa-4bbb-8ccc-0000000000ab"
SITE = "https://claude.ai/"
SERVERS = ("mcp__claude_ai_Claude_Docs__", "mcp__Claude_Docs__", "mcp__plugin_made_up_server__")
VERBS = ("update", "batch", "create", "delete")


def load_gate():
    spec = importlib.util.spec_from_file_location("docs_write_gate", GATE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def short(doc):
    """A UUID as the short page address writes it."""
    n, out = int(doc.replace("-", ""), 16), ""
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    return out


def given(doc, **kw):
    return {"container": {"kind": "project", "id": doc}, "ref": {"object": "node", "id": "n-made-up"},
            "payload": {"ops": []}, **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.h = kit.home(self)
        record.set_made_up(self.h, "files")
        self.g = load_gate()
        self.env = {"PRINCIPAL_HOME": self.h, "PATH": os.environ["PATH"], "HOME": os.path.dirname(self.h)}
        self.p = os.path.join(os.path.dirname(self.h), "project")
        os.makedirs(os.path.join(self.p, ".principal"))
        self.key(DOC)

    def key(self, doc, **kw):
        with open(os.path.join(self.p, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
            json.dump({"artifact": LINK + doc, **kw}, fh)

    def freeze(self, doc=DOC):
        return record.set_flag(USER, frozen=doc, home=self.h)

    def raw(self, tool=SERVERS[0] + "update", doc=DOC, session="sess-now", cwd=None, ti=None):
        return self.g.decide({"tool_name": tool, "session_id": session, "cwd": cwd or self.p,
                              "tool_input": given(doc) if ti is None else ti}, self.env)

    def denied(self, *a, **kw):
        out = self.raw(*a, **kw)
        if not out:
            return False
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        said = out["hookSpecificOutput"]["permissionDecisionReason"]
        for word in (DOC, OTHER, BIG, BIG2, short(BIG), self.h, "example.invalid"):
            self.assertNotIn(word, said)
        return True

    def state(self, **kw):
        st = core.read_state(self.h)
        st.update(kw)
        core.write_state(st, self.h)


class T5DocsGate(Base):
    def test_the_notebook_denied_under_any_server_name_another_passes(self):
        self.freeze()
        for s in SERVERS:
            for v in VERBS:
                self.assertTrue(self.denied(s + v), s + v)
                self.assertTrue(self.denied(s + v, doc=LINK + DOC.upper() + "?x=1"), s + v)
                self.assertFalse(self.denied(s + v, doc=OTHER), s + v)

    def test_every_project_of_the_home(self):
        self.freeze()
        self.assertTrue(self.denied(cwd=os.path.dirname(self.h)))

    def test_reads_and_other_tools_pass(self):
        self.freeze()
        for t in (SERVERS[0] + "read", SERVERS[0] + "query", SERVERS[0] + "guide", SERVERS[0] + "export", "Read", None):
            self.assertFalse(self.denied(t), t)

    def test_not_frozen_passes(self):
        for v in VERBS:
            self.assertFalse(self.denied(SERVERS[0] + v), v)
        self.freeze()
        record.set_flag(USER, frozen="", home=self.h)
        self.assertFalse(self.denied())

    def test_a_batch_member_and_a_new_document(self):
        self.freeze()
        t = SERVERS[1] + "batch"
        self.assertTrue(self.denied(t, ti={**given(OTHER), "batch": [{"verb": "update", "ref": {"object": "project",
                                                                                                "id": DOC}}]}))
        self.assertFalse(self.denied(t, ti={"batch": [], "container": {"kind": "project", "create": {"name": "new"}}}))

    def test_words_that_mention_the_notebook_are_no_write_of_it(self):
        self.freeze()
        self.assertFalse(self.denied(ti=given(OTHER, payload={"ops": [{"text": "see " + LINK + DOC}]})))
        self.assertFalse(self.denied("mcp__made_up_tracker__create", ti={"title": "t", "body": "see " + LINK + DOC}))
        self.assertTrue(self.denied("mcp__made_up_tracker__update", ti={"doc": LINK + DOC}))

    def test_a_call_that_names_no_document(self):
        bare = {"ref": {"object": "node", "id": "n-made-up"}, "payload": {}}
        self.assertFalse(self.denied(ti=bare))
        self.freeze()
        for t in (SERVERS[0] + "update", SERVERS[2] + "update"):
            self.assertTrue(self.denied(t, ti=bare), t)
        self.assertTrue(self.denied(ti="no object"))
        self.assertFalse(self.denied("mcp__made_up_tracker__create", ti={"title": "t"}))

    def test_a_project_container_alone_tells_a_docs_call(self):
        """An unknown server's name, no `ref.object` and no `batch`: the container's kind is all there is to tell it by."""
        self.freeze()
        unnamed = {"container": {"kind": "project"}, "payload": {}}
        for ti in (unnamed, dict(unnamed, container=json.dumps(unnamed["container"]))):
            for verb in VERBS:
                self.assertTrue(self.denied(SERVERS[2] + verb, ti=ti), (verb, ti))
        self.assertFalse(self.denied(SERVERS[2] + "update", ti={"container": {"kind": "folder"}, "payload": {}}))

    def test_the_key_file_alone(self):
        self.key(DOC, frozen=True)
        self.assertTrue(self.denied())
        self.assertFalse(self.denied(doc=OTHER))
        self.assertFalse(self.denied(cwd=os.path.dirname(self.h)))    # another project, and the flag not set
        self.key(DOC, frozen=False)
        self.assertFalse(self.denied())

    def test_both_keys_are_read_and_either_one_s_mark_is_enough(self):
        """A session started in one checkout works in another: `CLAUDE_PROJECT_DIR` names the first, the cwd is the second."""
        self.env["PRINCIPAL_HOME"] = os.path.join(self.p, "no-home")  # the second machine: its home says nothing
        other = os.path.join(os.path.dirname(self.h), "started-in")
        os.makedirs(os.path.join(other, ".principal"))
        self.env["CLAUDE_PROJECT_DIR"] = other

        def started(text):
            with open(os.path.join(other, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
                fh.write(text)
        for theirs, mine, want in ((False, False, False), (False, True, True), (True, False, True), (True, True, True)):
            started(json.dumps({"artifact": LINK + DOC, "frozen": theirs}))
            self.key(DOC, frozen=mine)
            self.assertEqual(self.denied(), want, (theirs, mine))
            self.assertEqual(self.denied("Artifact", ti={"action": "delete", "url": LINK + DOC}), want, (theirs, mine))
            self.assertFalse(self.denied(doc=OTHER), (theirs, mine))
        started(json.dumps({"artifact": LINK + OTHER}))               # each mark is of its own document alone
        self.assertTrue(self.denied())
        self.assertFalse(self.denied(doc=OTHER))
        started("{")                                                  # one that cannot be read hides no mark
        self.assertTrue(self.denied())

    def test_on_a_fault_both_keys_name_their_documents(self):
        other = os.path.join(os.path.dirname(self.h), "started-in")
        os.makedirs(os.path.join(other, ".principal"))
        self.env["CLAUDE_PROJECT_DIR"] = other
        with open(os.path.join(other, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
            json.dump({"artifact": LINK + OTHER}, fh)
        self.assertFalse(self.denied() or self.denied(doc=OTHER))
        self.state(record="store")                                    # the two places differ
        self.assertTrue(self.denied())
        self.assertTrue(self.denied(doc=OTHER))
        self.assertFalse(self.denied(doc=BIG))

    def test_no_store_denied_by_id_where_the_key_file_does_not_say_it(self):
        h2 = tempfile.mkdtemp(prefix="principal-second-")
        self.addCleanup(shutil.rmtree, h2, True)
        self.env["PRINCIPAL_HOME"] = h2
        self.assertFalse(self.denied())
        record.set_flag(USER, frozen=DOC, home=h2, code="ab" * 8)
        self.assertTrue(self.denied())
        self.assertFalse(self.denied(doc=OTHER))


class Faults(Base):
    def test_a_fault_denies_every_id_it_can_read(self):
        self.state(record="store")                                    # differs; nothing frozen
        with self.assertRaises(record.RecordFault):
            record.read(self.h)
        self.assertTrue(self.denied())                                # by the key file, which does not say frozen
        self.assertFalse(self.denied(doc=OTHER))

    def test_a_fault_by_each_place(self):
        self.freeze()
        self.key(OTHER)
        away = os.path.dirname(self.h)
        self.state(docs_frozen=False, freeze_id=None)                 # the store alone names it
        self.assertTrue(self.denied(cwd=away))
        self.state(docs_frozen=DOC)                                   # state.json alone can be read
        os.rename(paths.db(self.h), paths.db(self.h) + ".away")
        self.assertTrue(self.denied(cwd=away))
        self.assertFalse(self.denied(doc=OTHER, cwd=away))

    def test_state_json_missing_and_a_frozen_key_file(self):
        self.freeze()
        self.key(DOC, frozen=True)
        os.rename(paths.state_json(self.h), paths.state_json(self.h) + ".away")
        self.assertTrue(self.denied())
        os.rename(paths.store_dir(self.h), paths.store_dir(self.h) + ".away")
        self.assertTrue(self.denied())

    def test_a_freeze_that_names_no_document(self):
        self.state(docs_frozen=True)                                  # what the old gate was turned by
        self.assertTrue(self.denied())
        away = os.path.dirname(self.h)
        self.assertTrue(self.denied(doc=OTHER, cwd=away))             # no id to compare with
        self.assertFalse(self.denied("mcp__made_up_tracker__create", ti={"title": "t"}, cwd=away))

    def test_record_py_not_loading_the_key_file_denies(self):
        self.g.RECORD = os.path.join(self.p, "no-such.py")
        self.key(DOC, frozen=True)
        self.assertTrue(self.denied())
        self.assertFalse(self.denied(doc=OTHER))

    def test_the_notebook_s_gate_not_loading(self):
        self.freeze()
        self.g.NOTEBOOK_GATE = os.path.join(self.p, "no-such.py")
        self.assertTrue(self.denied())
        self.assertTrue(self.denied(doc=OTHER))                       # nothing to tell it from the notebook by


class Opening(Base):
    def setUp(self):
        super().setUp()
        self.freeze()
        self.key(DOC, frozen=True)
        self.d = os.path.join(self.h, "switch")
        self.path = os.path.join(self.d, "line-open.json")

    def open(self, ago=0, **kw):
        os.makedirs(self.d, exist_ok=True)
        at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=ago)
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"session": "sess-now", "doc": DOC, "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), **kw}, fh)

    def test_passes_once_as_frozen_py_opens_it(self):
        frozen.line(ME, act="open", home=self.h)
        self.assertFalse(self.denied())
        self.assertTrue(os.path.exists(self.path + ".used"))
        self.assertTrue(self.denied())
        frozen.line(ME, act="open", home=self.h)                      # again: the first may have failed at the service
        self.assertFalse(self.denied())
        self.assertEqual(len([n for n in os.listdir(self.d) if ".used" in n]), 2)     # both kept
        frozen.line(ME, act="done", home=self.h)

    def test_not_for_another_session_document_or_tool(self):
        self.open()
        self.assertTrue(self.denied(session="sess-other"))
        self.assertTrue(self.denied(session=None))
        for v in ("batch", "create", "delete"):
            self.assertTrue(self.denied(SERVERS[0] + v), v)
        self.assertTrue(self.denied(ti={**given(DOC), "ref": {"object": "project", "id": OTHER}}))
        self.assertFalse(self.denied(doc=OTHER))
        self.assertTrue(os.path.exists(self.path))                    # none of them took it
        self.assertFalse(self.denied())
        self.open(doc=OTHER)
        self.assertTrue(self.denied())

    def test_not_after_ten_minutes_nor_from_the_future(self):
        for ago in (11, -5):
            self.open(ago=ago)
            self.assertTrue(self.denied(), ago)
        self.open(ago=9)
        self.assertFalse(self.denied())

    def test_not_after_done(self):
        self.open()
        frozen.line(ME, act="done", home=self.h)
        self.assertFalse(os.path.exists(self.path))
        self.open()                                                   # a stop between done and closing leaves it
        self.assertTrue(self.denied())

    def test_not_while_the_flag_cannot_be_told(self):
        self.open()
        self.state(record="store")
        self.assertTrue(self.denied())
        self.assertTrue(os.path.exists(self.path))


class PageTool(Base):
    """The page tool, `Artifact`. The shape of its input is the tool's own schema's: `action`, `url`, `path`."""

    def setUp(self):
        super().setUp()
        self.key(BIG)

    def page(self, action="delete", url=None, cwd=None, **kw):
        ti = {k: v for k, v in dict(kw, action=action, url=url).items() if v is not None}
        return self.denied("Artifact", ti=ti, cwd=cwd)

    @staticmethod
    def forms(doc):
        """Both address forms: with and without scheme, query, fragment and a trailing `/`."""
        for a in ("claude.ai/code/artifact/" + doc, "claude.ai/artifact/" + short(doc), "claude.ai/artifact/" + doc):
            for head in ("https://", ""):
                for tail in ("", "/", "?x=1", "#top", "/?x=1"):
                    yield head + a + tail

    def frozen_each_way(self):
        """At `files` and at `store`, the flag holding the long form or the short one."""
        for rec in ("files", "store"):
            record.set_made_up(self.h, rec)
            for doc in (BIG, SITE + "artifact/" + short(BIG)):
                self.freeze(doc)
                yield rec, doc
                record.set_flag(USER, frozen="", home=self.h)

    def test_the_short_form_is_base_58(self):
        self.assertEqual(short(BIG), "WkDgykNX5Knm7Hzv1BMgxy")        # the invented pair, written out
        self.assertEqual(self.g.long_id(short(BIG)), BIG)
        for word in ("", "z" * 22, "short", "0" * 22, short(BIG)[:-1] + "0", short(BIG) + "1"):
            self.assertIsNone(self.g.long_id(word), word)

    def test_a_delete_of_the_notebook_denied(self):
        for at in self.frozen_each_way():
            for url in self.forms(BIG):
                self.assertTrue(self.page(url=url), (at, url))
                self.assertTrue(self.page(url=url, path="0" * 32), (at, url))     # one asset of it

    def test_a_publish_onto_the_notebook_denied(self):
        for at in self.frozen_each_way():
            for url in self.forms(BIG):
                for action in ("publish", None):                                  # absent: publish
                    self.assertTrue(self.page(action, url, file_path="/made/up.html"), (at, action, url))
                self.assertTrue(self.page("a-later-word", url), (at, url))

    def test_another_page_passes(self):
        for at in self.frozen_each_way():
            for url in self.forms(BIG2):
                for action in ("delete", "publish", None, "a-later-word"):
                    self.assertFalse(self.page(action, url, file_path="/made/up.html"), (at, action, url))

    def test_a_publish_with_no_url_passes(self):
        for at in self.frozen_each_way():
            for action in ("publish", None):
                self.assertFalse(self.page(action, file_path="/made/up.html"), at)
                self.assertFalse(self.page(action, file_path="/made/%s.html" % BIG), at)     # no address of the call

    def test_what_changes_no_page_passes(self):
        for at in self.frozen_each_way():
            for action in ("read", "list", "open", "pin", "unpin", "quickstart"):
                for url in (SITE + "code/artifact/" + BIG, SITE + "artifact/" + short(BIG), None):
                    self.assertFalse(self.page(action, url), (at, action, url))

    def test_a_delete_that_cannot_be_read(self):
        unread = [{"action": "delete"}, {"action": "delete", "url": ""}, {"action": "delete", "url": 7},
                  {"action": "delete", "url": SITE + "artifact/"}, {"action": "delete", "url": SITE + "artifact/what"},
                  {"action": ["delete"], "url": "x"}, "no object"]
        for ti in unread:
            self.assertFalse(self.denied("Artifact", ti=ti), ti)                  # nothing is frozen
        self.freeze(BIG)
        for ti in unread:
            self.assertTrue(self.denied("Artifact", ti=ti), ti)
        self.assertTrue(self.g.decide({"tool_name": "Artifact", "cwd": self.p}, self.env))
        self.assertFalse(self.denied("Artifact", ti=json.dumps({"action": "delete", "url": SITE + "artifact/" + BIG2})))

    def test_nothing_frozen_all_pass(self):
        for url in self.forms(BIG):
            for action in ("delete", "publish"):
                self.assertFalse(self.page(action, url), (action, url))

    def test_a_read_asks_nothing_of_the_record(self):
        self.g.frozen_ids = None
        self.assertFalse(self.page("read", SITE + "artifact/" + short(BIG)))
        self.assertFalse(self.page("publish"))

    def test_on_a_fault(self):
        self.state(record="store")                                    # differs; the key file alone names it
        for url in self.forms(BIG):
            self.assertTrue(self.page(url=url), url)
            self.assertTrue(self.page("publish", url), url)
        self.assertFalse(self.page(url=SITE + "artifact/" + short(BIG2)))
        self.assertTrue(self.page())
        self.assertFalse(self.page("read", SITE + "artifact/" + short(BIG)))
        self.key(SITE + "artifact/" + short(BIG))                     # the key file holds the short form
        self.assertTrue(self.page(url=SITE + "code/artifact/" + BIG))
        self.state(docs_frozen=True)                                  # no document named anywhere
        away = os.path.dirname(self.h)
        self.assertTrue(self.page(url=SITE + "artifact/" + short(BIG2), cwd=away))
        self.assertFalse(self.page("publish", cwd=away))

    def test_the_notebook_s_gate_not_loading(self):
        self.freeze(BIG)
        self.g.NOTEBOOK_GATE = os.path.join(self.p, "no-such.py")
        for url in self.forms(BIG):
            self.assertTrue(self.page(url=url), url)
        self.assertFalse(self.page(url=SITE + "artifact/" + short(BIG2)))
        self.assertTrue(self.page(url=SITE + "artifact/what"))

    def test_docs_calls_by_the_short_form(self):
        """A connector takes a page's address as its document's id: the short form of it is the notebook too."""
        for at in self.frozen_each_way():
            for doc in (short(BIG), SITE + "artifact/" + short(BIG) + "?x=1"):
                for v in VERBS:
                    self.assertTrue(self.denied(SERVERS[0] + v, doc=doc), (at, v, doc))
                self.assertTrue(self.denied("mcp__made_up_tracker__update", ti={"doc": doc}), (at, doc))
            self.assertFalse(self.denied(doc=short(BIG2)), at)

    def test_the_short_form_in_another_case_or_cut_short(self):
        """For safety alone. A live look found that the Docs service itself refuses a short id in lower case or cut short
        (it knows no such document), so no write is known to reach the notebook this way."""
        s = short(BIG)
        near = (s.lower(), s.upper(), s.swapcase(), s[:12], s[:12].lower(), s[:-1])
        self.assertEqual(self.g.NEAR, 12)
        self.freeze(BIG)
        forms = ("%s", SITE + "artifact/%s", SITE + "artifact/a-title-%s/?x=1")
        for doc in [f % w for w in near for f in forms]:
            self.assertTrue(self.denied(doc=doc), doc)
            self.assertTrue(self.denied("mcp__made_up_tracker__update", ti={"doc": doc}), doc)
            self.assertTrue(self.page("publish", doc), doc)
        for doc in (s.lower(), s[:12]):
            for v in VERBS:
                self.assertTrue(self.denied(SERVERS[0] + v, doc=doc), (v, doc))
            self.assertTrue(self.denied(ti={"ref": {"object": "project", "id": doc}}), doc)
            self.assertTrue(self.page("delete", SITE + "artifact/" + doc), doc)
        for doc in (s[:11], s[1:], s[:12] + "z", short(BIG2), short(BIG2).lower(), "x" + s[:12]):
            self.assertFalse(self.denied(doc=doc), doc)
            self.assertFalse(self.page("publish", SITE + "artifact/" + doc), doc)
        self.g.NOTEBOOK_GATE = os.path.join(self.p, "no-such.py")
        for w in near:                                                # read without the notebook's gate
            self.assertTrue(self.page("publish", SITE + "artifact/" + w), w)
        self.assertFalse(self.page("publish", SITE + "artifact/" + s[:11]))

    def test_the_opening_is_not_for_a_short_form_that_is_not_whole(self):
        self.freeze(BIG)
        frozen.line(ME, act="open", home=self.h)
        for w in (short(BIG).lower(), short(BIG)[:12]):
            self.assertTrue(self.denied(doc=w), w)
        self.assertFalse(self.denied(doc=short(BIG)))                 # neither took it

    def test_a_bare_project_ref(self):
        for at in self.frozen_each_way():
            for s in SERVERS:
                for v in ("delete", "update"):
                    for doc in (BIG, short(BIG)):
                        self.assertTrue(self.denied(s + v, ti={"ref": {"object": "project", "id": doc}}), (at, s, v))
                    self.assertFalse(self.denied(s + v, ti={"ref": {"object": "project", "id": BIG2}}), (at, s, v))
        self.state(record="files" if core.read_state(self.h).get("record") == "store" else "store")       # a fault
        self.assertTrue(self.denied(ti={"ref": {"object": "project", "id": BIG}}))

    def test_the_opening_by_the_short_form(self):
        self.freeze(BIG)
        frozen.line(ME, act="open", home=self.h)
        self.assertTrue(self.page("publish", SITE + "artifact/" + short(BIG)))      # the line is no page call's
        self.assertFalse(self.denied(doc=SITE + "artifact/" + short(BIG)))
        self.assertTrue(self.denied(doc=SITE + "artifact/" + short(BIG)))


class Process(Base):
    def run_gate(self, raw):
        p = subprocess.run([sys.executable, "-B", GATE], input=raw, capture_output=True, env=self.env, cwd=self.p,
                           timeout=60)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] if p.stdout.strip() else None

    def test_subprocess(self):
        self.freeze()

        def raw(verb, doc):
            return json.dumps({"tool_name": SERVERS[0] + verb, "cwd": self.p, "tool_input": given(doc)}).encode()
        self.assertEqual(self.run_gate(raw("update", DOC)), "deny")
        self.assertIsNone(self.run_gate(raw("update", OTHER)))
        self.assertIsNone(self.run_gate(raw("read", DOC)))
        self.assertEqual(self.run_gate(raw("update", DOC)[:-1]), "deny")          # cut off: it holds the id
        self.assertIsNone(self.run_gate(b"{"))

    def test_the_page_tool(self):
        """By the shape the tool's schema gives; no live call has been seen."""
        def raw(doc, **kw):
            return json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Artifact", "session_id": "s1", "cwd": self.p,
                               "tool_input": dict({"action": "delete", "url": SITE + "artifact/" + doc}, **kw)}).encode()
        cut = raw(short(BIG2))[:-1]
        self.assertIsNone(self.run_gate(raw(short(BIG))))
        self.assertIsNone(self.run_gate(cut))                                     # nothing is frozen
        self.freeze(BIG)
        self.assertEqual(self.run_gate(raw(short(BIG))), "deny")
        self.assertEqual(self.run_gate(raw(short(BIG), path="0" * 32)), "deny")
        self.assertEqual(self.run_gate(raw(BIG, action="publish")), "deny")
        self.assertIsNone(self.run_gate(raw(short(BIG2))))
        self.assertIsNone(self.run_gate(raw(BIG, action="read")))
        self.assertEqual(self.run_gate(cut), "deny")                              # a delete not to be read
        self.assertEqual(self.run_gate(raw(short(BIG), action="publish")[:-1]), "deny")

    def test_falling_over_denies(self):
        raw = json.dumps({"tool_name": SERVERS[0] + "update", "tool_input": given(OTHER)}).encode()
        code = ("import runpy, sys; m = runpy.run_path(%r); g = m['main'].__globals__\n"
                "g['frozen_ids'] = None\nsys.exit(m['main']())" % GATE)
        p = subprocess.run([sys.executable, "-B", "-c", code], input=raw, capture_output=True, env=self.env, timeout=60)
        self.assertIn(b'"deny"', p.stdout, p.stderr)
        for action, want in (("delete", True), ("publish", True), ("read", False)):
            raw = json.dumps({"tool_name": "Artifact", "tool_input": {"action": action, "url": SITE + "x"}}).encode()
            p = subprocess.run([sys.executable, "-B", "-c", code], input=raw, capture_output=True, env=self.env,
                               timeout=60)
            self.assertEqual(b'"deny"' in p.stdout, want, (action, p.stderr))


if __name__ == "__main__":
    unittest.main()
