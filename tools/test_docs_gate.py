"""Tests of the docs-write gate (hooks/docs-write-gate.py): the frozen notebook by its id, and no other document.

Made-up data and temporary homes only. Run: cd tools && python3 -m unittest test_docs_gate"""

import concurrent.futures
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GATE = os.path.join(ROOT, "hooks", "docs-write-gate.py")
sys.path.insert(0, HERE)

import store_testkit as kit  # noqa: E402
from hypo import record  # noqa: E402
from store import core, frozen, paths, transfer  # noqa: E402
from test_brief_hooks import GRAPH  # noqa: E402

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
    """The opening, by the one edit it is for, sent by the main thread; what else may not have it is in `Line`."""

    def setUp(self):
        super().setUp()
        record.set_made_up(self.h, "store")
        self.freeze()
        self.key(DOC, frozen=True)
        self.d = os.path.join(self.h, "switch")
        self.path = os.path.join(self.d, "line-open.json")

    def open(self, ago=0, **kw):
        os.makedirs(self.d, exist_ok=True)
        at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=ago)
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"session": "sess-now", "doc": DOC, "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), **kw}, fh)

    def raw(self, tool=SERVERS[0] + "update", doc=DOC, session="sess-now", cwd=None, ti=None):
        ti = edit(container={"kind": "project", "id": doc}) if ti is None else ti
        return super().raw(tool, doc, session, cwd, ti)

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

    def test_its_own_reading_of_the_opening(self):
        """The same tests where the notebook's gate has nothing against the call."""
        self.g.line_let_by = lambda call, env: True
        for bad in ({"ago": 11}, {"ago": -5}, {"session": "sess-other"}, {"doc": OTHER}):
            self.open(**bad)
            self.assertTrue(self.denied(), bad)
            self.assertTrue(os.path.exists(self.path), bad)
        self.open()
        self.assertFalse(self.denied())
        self.assertTrue(self.denied())
        self.open()
        frozen.line(ME, act="done", home=self.h)
        self.open()
        self.assertTrue(self.denied())

    def test_not_where_the_notebook_s_gate_is_not_to_be_asked(self):
        self.open()
        G = self.g._load("principal_notebook_gate", self.g.NOTEBOOK_GATE)

        def falls(*a):
            raise RuntimeError("made up")
        with mock.patch.object(G, "decide", falls), mock.patch.object(self.g, "_load", lambda *a: G):
            self.assertFalse(self.g.line_let_by({"tool_name": SERVERS[0] + "update"}, self.env))
        self.assertTrue(os.path.exists(self.path))
        self.assertFalse(self.denied())

    def test_no_opinion_of_the_notebook_s_gate_is_no_leave(self):
        """The two gates each read the flag: where the other's read failed it has no opinion on the main thread's call."""
        G = self.g._load("principal_notebook_gate", self.g.NOTEBOOK_GATE)
        real = self.g._load
        any_edit = edit([{"op": "delete", "target": {"kind": "blocks", "ids": ["b-1"]}}])
        for agent in ({}, {"agent_type": ""}):
            self.open()
            call = {"tool_name": SERVERS[0] + "update", "session_id": "sess-now", "cwd": self.p, "tool_input": any_edit, **agent}
            with mock.patch.object(G, "frozen_flag", lambda env: None), \
                    mock.patch.object(self.g, "_load", lambda name, path: G if path == self.g.NOTEBOOK_GATE else real(name, path)):
                self.assertEqual(G.decide(call, self.env), {})        # no opinion
                self.assertEqual(self.g.decide(call, self.env)["hookSpecificOutput"]["permissionDecision"], "deny")
            self.assertTrue(os.path.exists(self.path))                # not spent
            os.unlink(self.path)

    def test_not_after_done(self):
        self.open()
        frozen.line(ME, act="done", home=self.h)
        self.assertFalse(os.path.exists(self.path))
        self.open()                                                   # a stop between done and closing leaves it
        self.assertTrue(self.denied())

    def test_not_while_the_flag_cannot_be_told(self):
        self.open()
        self.state(record="files")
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

    def test_a_bare_project_ref(self):
        for at in self.frozen_each_way():
            for s in SERVERS:
                for v in ("delete", "update"):
                    for doc in (BIG, short(BIG)):
                        self.assertTrue(self.denied(s + v, ti={"ref": {"object": "project", "id": doc}}), (at, s, v))
                    self.assertFalse(self.denied(s + v, ti={"ref": {"object": "project", "id": BIG2}}), (at, s, v))
        self.state(record="files" if core.read_state(self.h).get("record") == "store" else "store")       # a fault
        self.assertTrue(self.denied(ti={"ref": {"object": "project", "id": BIG}}))

    def test_the_opening_is_not_for_a_short_form(self):
        """The notebook's gate takes the whole id alone; a call by the short one, whole or cut, leaves the opening."""
        record.set_made_up(self.h, "store")
        self.key(BIG, frozen=True)
        self.freeze(BIG)
        frozen.line(ME, act="open", home=self.h)

        def by(doc):
            return self.denied(ti=edit(container={"kind": "project", "id": doc}))
        self.assertTrue(self.page("publish", SITE + "artifact/" + short(BIG)))      # the line is no page call's
        for w in (SITE + "artifact/" + short(BIG), short(BIG), short(BIG).lower(), short(BIG)[:12]):
            self.assertTrue(by(w), w)
        self.assertFalse(by(SITE + "code/artifact/" + BIG))                         # none of them took it
        self.assertTrue(by(SITE + "code/artifact/" + BIG))


AI_TAB = "n-ai"
BODY = "n-body"
HOOKS = os.path.join(ROOT, "hooks", "hooks.json")
STEPS = os.path.join(ROOT, "skills", "office-hours", "store", "switch.md")
INTERVIEWER = "principal:interviewer"


def step14():
    """The edit of step 14 as skills/office-hours/store/switch.md words it, its four names filled in."""
    with open(STEPS, encoding="utf-8") as fh:
        lines = [x.strip() for x in fh if x.startswith('{"ref"') and '"op":"insert"' in x]
    assert len(lines) == 1, "the payload of step 14 is not to be found once"
    text = lines[0]
    for name, value in (("BODY", BODY), ("DOC", DOC), ("FIRST", "b-1")):
        text = text.replace('"%s"' % name, '"%s"' % value)
    text = text.replace('"ifRev":REV,', '"ifRev":7,')
    return json.loads(text)


def edit(ops=None, payload=None, **kw):
    """Step 14's call with a change made to it; a key of None is taken out."""
    ti = step14()
    if ops is not None:
        ti["payload"]["ops"] = ops
    ti["payload"].update(payload or {})
    ti.update(kw)
    return {k: v for k, v in ti.items() if v is not None}


class LineBase(Base):
    """A made-up home at the store and frozen, its graph a made-up one; the key file names an AI tab."""

    def setUp(self):
        super().setUp()
        record.set_made_up(self.h, "store")
        transfer.import_graph(GRAPH, home=self.h)
        self.key(DOC, frozen=True, ai_root=[AI_TAB])
        self.freeze()
        self.d = os.path.join(self.h, "switch")
        self.path = os.path.join(self.d, "line-open.json")
        spec = importlib.util.spec_from_file_location("notebook_gate_line", self.g.NOTEBOOK_GATE)
        self.n = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.n)
        self.env.update(CLAUDE_PLUGIN_ROOT=ROOT, NO_REAL_CLEAN_TURN="1", PYTHONDONTWRITEBYTECODE="1")

    def open(self):
        frozen.line(ME, act="open", home=self.h)

    def write(self, name="line-open.json", ago=0, text=None, **kw):
        """An opening's file as frozen.py writes one, with a change made to it."""
        os.makedirs(self.d, exist_ok=True)
        at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=ago)
        with open(os.path.join(self.d, name), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"session": "sess-now", "doc": DOC, "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), **kw})
                     if text is None else text)

    def call(self, ti=None, agent=INTERVIEWER, tool=SERVERS[0] + "update", session="sess-now"):
        c = {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": session, "cwd": self.p,
             "tool_use_id": "t1", "tool_input": step14() if ti is None else ti}
        return c if agent is None else dict(c, agent_type=agent)

    def alone(self, *a, **kw):
        """What the notebook's gate says by itself: None, or the reason it denies with."""
        out = self.n.decide(self.call(*a, **kw), env=self.env, plugin="principal")
        return out["hookSpecificOutput"]["permissionDecisionReason"] if out else None


class Line(LineBase):
    """Step 14 through every PreToolUse hook hooks.json gives for the tool, each its own process over the same call."""

    def hooks(self, tool):
        with open(HOOKS, encoding="utf-8") as fh:
            entries = json.load(fh)["hooks"]["PreToolUse"]
        return [h["command"] for e in entries if re.fullmatch(e["matcher"], tool) for h in e["hooks"]]

    def deniers(self, *a, order="given", **kw):
        """The names of the hooks that deny one call. `order`: `given`, `reversed`, or `together`, as the harness runs
        them."""
        c = self.call(*a, **kw)
        commands = self.hooks(c["tool_name"])
        self.assertTrue(any("docs-write-gate" in x for x in commands) and any("notebook-gate" in x for x in commands))

        def run(command):
            p = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(c), text=True, capture_output=True,
                               env=self.env, cwd=self.p, timeout=60)
            self.assertEqual((p.returncode, p.stderr), (0, ""), command)
            out = json.loads(p.stdout) if p.stdout.strip() else {}
            return out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
        if order == "together":
            with concurrent.futures.ThreadPoolExecutor(len(commands)) as pool:
                said = list(pool.map(run, commands))
        else:
            commands = commands[::-1] if order == "reversed" else commands
            said = [run(x) for x in commands]
        return {re.search(r"hooks/([a-z-]+)\.py", x).group(1) for x, no in zip(commands, said) if no}

    def test_step_14_passes_once_in_any_order(self):
        for n, order in enumerate(("given", "reversed", "together", "together", "together")):
            self.open()
            self.assertEqual(self.deniers(order=order), set(), (n, order))
            self.assertEqual(self.deniers(order=order), {"docs-write-gate"}, (n, order))      # a second use
        frozen.line(ME, act="done", home=self.h)
        self.assertEqual(self.deniers(), {"docs-write-gate", "notebook-gate"})

    def test_every_other_update_denied_with_an_opening_standing(self):
        insert = step14()["payload"]["ops"][0]
        block = {"kind": "blocks", "ids": ["b-1"]}
        replace = {"op": "replace", "target": block, "source": insert["source"]}
        shapes = {
            "a replace": edit([replace]),
            "a delete": edit([{"op": "delete", "target": block}]),
            "an insert beside a replace": edit([insert, replace]),
            "two inserts": edit([insert, insert]),
            "a rename": edit(payload={"name": "Another name"}),
            "a rename alone": dict(step14(), payload={"name": "Another name"}),
            "an answering": edit(answering="u-1"),
            "an AI tab": edit(ref={"object": "node", "id": AI_TAB}),
            "an AI tab in capitals": edit(ref={"object": "node", "id": AI_TAB.upper()}),
            "an id that may be folded": edit(ref={"object": "node", "id": "n%2Dai"}),
            "the project": edit(ref={"object": "project", "id": DOC}),
            "a file": edit(ref={"object": "file", "id": BODY}),
            "another engine": edit(engine="table"),
            "each": edit([dict(insert, each={"kind": "rows"})]),
            "no container": {k: v for k, v in edit(ref={"object": "project", "id": DOC}).items() if k != "container"},
        }
        for what, ti in shapes.items():
            with self.subTest(what=what):
                self.write()
                self.assertLessEqual({"notebook-gate", "docs-write-gate"}, self.deniers(ti))
                self.assertTrue(os.path.exists(self.path))            # a refused one does not take it
                self.assertEqual(self.alone(ti), self.n.REFUSED)
        self.write()
        self.assertEqual(self.deniers(), set())

    def test_a_revision_that_is_no_integer_does_not_spend_the_opening(self):
        """The service fails such a call, so the gate says what is wrong before the one opening is gone."""
        p = step14()["payload"]
        self.write()
        for bad in ("7", "REV", 7.0, True, None, [7], ...):
            ti = dict(step14(), payload={k: v for k, v in dict(p, ifRev=bad).items() if v is not ...})
            for sent in (ti, dict(ti, payload=json.dumps(ti["payload"]))):
                self.assertIsNone(self.alone(sent))                  # the notebook's gate has nothing against it
                out = self.g.decide(self.call(sent), self.env)
                self.assertEqual(out["hookSpecificOutput"]["permissionDecisionReason"], self.g.LINE_REV, bad)
                self.assertTrue(os.path.exists(self.path), bad)
        self.assertEqual(self.deniers(dict(step14(), payload=json.dumps(p))), set())      # and as text, bare, it passes
        self.assertFalse(os.path.exists(self.path))
        out = self.g.decide(self.call(dict(step14(), payload=dict(p, ifRev="7"))), self.env)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecisionReason"], self.g.FROZEN)     # no opening stands

    def test_no_other_tool_is_let_through_or_takes_the_opening(self):
        self.open()
        batch = {"container": {"kind": "project", "id": DOC}, "batch": [dict(step14(), verb="update")]}
        for prefix in SERVERS[:2]:
            for verb in ("batch", "create", "delete"):
                for ti in (step14(), batch):
                    self.assertIn("notebook-gate", self.deniers(ti, tool=prefix + verb), verb)
        self.assertTrue(os.path.exists(self.path))
        self.assertEqual(self.deniers(tool=SERVERS[1] + "update"), set())

    def test_no_helper_of_the_session_spends_the_opening(self):
        replace = edit([{"op": "replace", "target": {"kind": "blocks", "ids": ["b-1"]}}])
        for agent, ti in (("principal:recorder", None), ("principal:recorder", replace), ("recorder", None),
                          ("principal:comparer", None), ("principal:reviewer", None), ("general-purpose", None),
                          ("principal:ai-recorder", None),
                          ("principal:ai-recorder", edit(ref={"object": "node", "id": AI_TAB}))):
            with self.subTest(agent=agent, ti=ti):
                self.write()
                self.assertIn("notebook-gate", self.deniers(ti, agent=agent))
                self.assertTrue(os.path.exists(self.path))
                self.assertEqual(self.alone(ti, agent=agent), self.n.REFUSED)

    def test_a_refused_replace_leaves_the_opening_for_the_insert(self):
        replace = edit([{"op": "replace", "target": {"kind": "blocks", "ids": ["b-1"]}}])
        for order in ("given", "reversed", "together"):
            self.open()
            for agent in ("principal:recorder", INTERVIEWER, None):
                said = self.deniers(replace, agent=agent, order=order)
                self.assertLessEqual({"notebook-gate", "docs-write-gate"}, said)
                self.assertTrue(os.path.exists(self.path), (order, agent))
            self.assertEqual(self.deniers(order=order), set(), order)
            self.assertFalse(os.path.exists(self.path))

    def test_no_update_under_another_server_s_name(self):
        """hooks.json does not start the notebook's gate for it: docs-write-gate alone decides."""
        self.open()
        replace = edit([{"op": "replace", "target": {"kind": "blocks", "ids": ["b-1"]}}])
        for server in (SERVERS[2], "mcp__Docs__", "mcp__claude_docs__"):
            for agent in (INTERVIEWER, "principal:recorder", None):
                for ti in (None, replace):
                    out = self.g.decide(self.call(ti, agent=agent, tool=server + "update"), self.env)
                    self.assertTrue(out, (server, agent))
        self.assertTrue(os.path.exists(self.path))
        self.assertEqual(self.deniers(), set())


class LineAlone(LineBase):
    """The notebook's gate by itself: which opening it takes for one."""

    def test_an_opening_by_its_content_under_each_name_it_is_given(self):
        self.assertEqual(self.alone(), self.n.REFUSED)                # none
        for name in ("line-open.json", "line-open.json.taken-ab12cd34", "line-open.json.used",
                     "line-open.json.used-ab12cd34"):
            self.write(name)
            self.assertIsNone(self.alone(), name)
            os.unlink(os.path.join(self.d, name))
            self.assertEqual(self.alone(), self.n.REFUSED, name)
        self.write("another.json")
        self.assertEqual(self.alone(), self.n.REFUSED)

    def test_another_session_s(self):
        self.open()
        for session in ("sess-other", "", None, 7):
            self.assertEqual(self.alone(session=session), self.n.REFUSED, session)
        self.assertIsNone(self.alone())
        for session in ("", None, 7):                                 # nor one that names no session
            self.write(session=session)
            self.assertEqual(self.alone(session=session), self.n.REFUSED, session)

    def test_another_document_s(self):
        self.write(doc=OTHER)
        self.assertEqual(self.alone(), self.n.REFUSED)

    def test_its_time(self):
        for ago, said in ((11, self.n.REFUSED), (-5, self.n.REFUSED), (9, None)):
            self.write(ago=ago)
            self.assertEqual(self.alone(), said, ago)

    def test_the_two_gates_count_and_look_alike(self):
        self.assertEqual((self.n.MINUTES, self.n.OPENING), (self.g.MINUTES, frozen.OPEN))
        for env in ({}, {"PRINCIPAL_HOME": ""}, {"PRINCIPAL_HOME": "~/made-up"}, self.env):
            self.assertEqual(self.n.principal_home(env), self.g.home_of(env), env)

    def test_after_line_done(self):
        self.open()
        frozen.line(ME, act="done", home=self.h)                      # sets the opening aside, its content fresh
        self.assertTrue([n for n in os.listdir(self.d) if n.startswith("line-open.json.closed")])
        self.assertEqual(self.alone(), self.n.REFUSED)

    def test_the_day_after_with_a_stale_used(self):
        self.write("line-open.json.used", ago=24 * 60)
        self.assertEqual(self.alone(), self.n.REFUSED)

    def test_a_file_that_is_no_opening(self):
        for text in ("{", "null", "[]", "7", "{}", '{"session": "sess-now", "doc": "%s", "at": 7}' % DOC,
                     '{"session": "sess-now", "doc": "%s", "at": "2026-01-01T00:00:00"}' % DOC):
            self.write(text=text)
            self.assertEqual(self.alone(), self.n.REFUSED, text)
        self.write("line-open.json.used")                             # one that cannot be read hides no other
        self.assertIsNone(self.alone())
        shutil.rmtree(self.d)
        os.makedirs(self.path)
        self.assertEqual(self.alone(), self.n.REFUSED)

    def test_a_rename_as_it_looks(self):
        """The two hooks run side by side: the name listed is gone when it is opened, and stands under another."""
        self.open()
        real, seen = os.listdir, []

        def listed(where):
            names = real(where)
            if not seen:
                seen.append(names)
                os.rename(self.path, self.path + ".used")
            return names
        with mock.patch.object(self.n.os, "listdir", listed):
            self.assertIsNone(self.alone())
        self.assertEqual(seen, [["line-open.json"]])

    def test_not_frozen(self):
        self.write()
        record.set_flag(USER, frozen="", home=self.h)
        self.assertEqual(self.alone(), self.n.REFUSED)
        self.assertIsNone(self.alone(agent="principal:recorder"))     # the way back uses it
        self.assertIsNone(self.alone(agent="principal:comparer"))

    def test_another_document_frozen(self):
        self.freeze(OTHER)
        self.write(doc=OTHER)
        self.assertEqual(self.alone(), self.n.REFUSED)
        self.assertIsNone(self.alone(agent="principal:recorder"))

    def test_a_record_at_files(self):
        """Frozen and not yet flipped: the line comes after the flip."""
        self.open()
        self.assertIsNone(self.alone())
        record.set_made_up(self.h, "files")
        self.assertEqual(self.alone(), self.n.REFUSED)
        self.assertEqual(self.alone(agent="principal:recorder"), self.n.REFUSED)

    def test_a_flag_that_cannot_be_read(self):
        self.open()
        self.state(record="files")                                    # the two places differ
        with self.assertRaises(record.RecordFault):
            record.read(self.h)
        self.assertEqual(self.alone(), self.n.REFUSED)
        self.assertIsNone(self.alone(agent="principal:recorder"))     # as before; the other gate denies it
        self.assertTrue(self.denied(ti=step14()))

    def test_an_ai_root_that_cannot_be_read(self):
        self.open()
        self.key(DOC, frozen=True, ai_root=7)
        self.assertEqual(self.alone(), self.n.REFUSED)

    def test_the_main_thread_is_held_to_the_one_edit(self):
        replace = edit([{"op": "replace", "target": {"kind": "blocks", "ids": ["b-1"]}}])
        for agent in (None, ""):
            self.write()
            self.assertIsNone(self.alone(agent=agent))
            self.assertEqual(self.alone(replace, agent=agent), self.n.REFUSED)
            shutil.rmtree(self.d)
            self.assertEqual(self.alone(agent=agent), self.n.REFUSED)
        record.set_flag(USER, frozen="", home=self.h)
        self.assertIsNone(self.alone(replace, agent=None))

    def test_a_key_file_that_does_not_name_the_frozen_document(self):
        """Missing, not to be read, or another document's: the AI's tabs are not known, and nothing is let by."""
        self.write()
        path = os.path.join(self.p, ".principal", "notebook.json")
        replace = edit([{"op": "replace", "target": {"kind": "blocks", "ids": ["b-1"]}}])
        near = edit(container={"kind": "project", "id": SITE + "artifact/" + short(DOC).lower()})
        for text in (None, "{", "[]", "{}", '{"artifact": "short"}', json.dumps({"artifact": LINK + OTHER})):
            os.unlink(path)
            if text is not None:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            for agent in (INTERVIEWER, "principal:recorder", "general-purpose", None):
                for ti in (None, replace, near):
                    self.assertEqual(self.alone(ti, agent=agent), self.n.REFUSED, (text, agent))
            self.key(DOC, frozen=True, ai_root=[AI_TAB])
        self.assertIsNone(self.alone())

    def test_a_call_with_no_directory(self):
        self.write()
        self.env["CLAUDE_PROJECT_DIR"] = self.p
        for cwd in (None, "", 7):
            for agent in (INTERVIEWER, "principal:recorder", None):
                out = self.n.decide(dict(self.call(agent=agent), cwd=cwd), env=self.env, plugin="principal")
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", (cwd, agent))

    def test_a_part_sent_as_text(self):
        """Read as the object it holds; refused where it holds a key twice, since the service may take the other one."""
        self.write()
        p = step14()["payload"]
        ops = json.dumps(p["ops"])
        ref, container = '{"object": "node", "id": "n-body"}', '{"kind": "project", "id": "%s"}' % DOC
        for good in ({"payload": json.dumps(p)}, {"payload": {"ops": ops}}, {"payload": json.dumps({"ops": ops})},
                     {"ref": ref}, {"container": container}):
            self.assertIsNone(self.alone(dict(step14(), **good)), good)
        twice = ops.replace('{"op": "insert"', '{"op": "replace", "op": "insert"')
        self.assertNotEqual(twice, ops)
        for bad in ({"payload": '{"ops": [], "ops": %s}' % ops}, {"payload": '{"ops": %s}' % twice},
                    {"payload": {"ops": twice}}, {"payload": json.dumps({"ops": twice})},
                    {"ref": ref.replace('"id"', '"id": "n-ai", "id"')},
                    {"container": container.replace('"id"', '"id": "x", "id"')}):
            self.assertEqual(self.alone(dict(step14(), **bad)), self.n.REFUSED, bad)

    def test_no_key_beside_those_of_the_edit(self):
        self.write()
        op = step14()["payload"]["ops"][0]
        inline = op["source"]["from"]
        for what, ti in {
                "op": edit([dict(op, name="x")]),
                "source": edit([dict(op, source=dict(op["source"], ids=["b-1"]))]),
                "from": edit([dict(op, source={"as": "markdown", "from": dict(inline, id="b-1")})]),
                "from a node": edit([dict(op, source={"as": "markdown", "from": dict(inline, kind="node")})]),
                "ref": edit(ref={"object": "node", "id": BODY, "path": ["x"]}),
                "container": edit(container={"kind": "project", "id": DOC, "version": "v1"})}.items():
            self.assertEqual(self.alone(ti), self.n.REFUSED, what)
        self.assertIsNone(self.alone())

    def test_the_document_by_its_whole_id_alone(self):
        self.write()

        def by(address):
            return self.alone(edit(container={"kind": "project", "id": address}))
        for good in (DOC, DOC.upper(), LINK + DOC, SITE + "code/artifact/" + DOC):
            self.assertIsNone(by(good), good)
        for bad in (SITE + "artifact/" + short(DOC), short(DOC), DOC[:13], DOC + "-" + OTHER,
                    LINK + DOC + "?x=" + OTHER, LINK + OTHER + "/" + DOC, OTHER + "-" + DOC, DOC + "\n"):
            self.assertEqual(by(bad), self.n.REFUSED, bad)

    def test_an_ai_tab_by_another_of_its_ids(self):
        self.write()
        self.key(DOC, frozen=True, ai_root=[{"node": "1a2b3c4d-0001", "tab": "5e6f7a8b-0002"}])
        self.assertIsNone(self.alone())
        for node in ("1a2b3c4d-0001", "5e6f7a8b-0002", "5E6F7A8B-0002", "1a2b3c4d-0001-4aaa", "1a2b3c4d"):
            self.assertEqual(self.alone(edit(ref={"object": "node", "id": node})), self.n.REFUSED, node)

    def test_another_document_s_update_and_the_other_tools_as_before(self):
        self.open()
        other = {"kind": "project", "id": OTHER}
        self.assertIsNone(self.alone(edit(container=other)))
        self.assertIsNone(self.alone(edit(container=other, payload={"name": "Mine"})))
        for agent in ("principal:recorder", None):
            self.assertIsNone(self.alone(edit(container=other, ref={"object": "project", "id": OTHER}), agent=agent))

        def read(*a):
            raise AssertionError("the flag was read")
        self.n.frozen_flag = read
        for verb in ("batch", "create"):
            self.assertEqual(self.alone(tool=SERVERS[0] + verb), self.n.REFUSED)
            self.assertIsNone(self.alone(tool=SERVERS[0] + verb, agent="principal:recorder"))
        with self.assertRaises(AssertionError):
            self.alone()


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
