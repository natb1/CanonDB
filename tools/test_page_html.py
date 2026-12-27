"""The page the round is put on, `web/ordo.html`: read as text against the
contract the skill gives for its documents, and run under node against
invented documents to see what it draws.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from store import project  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, ".."))
SKILL = os.path.join(ROOT, "skills", "office-hours", "SKILL.md")
#: the parts of the skill, read on demand, in the order the skill's text runs
PARTS = os.path.join(ROOT, "skills", "office-hours", "parts")
PART_ORDER = ["arrangement", "brief", "serves", "ground-rules", "page", "bells", "open-lines",
              "predictions", "board", "opening", "round", "batch-point", "ai-line",
              "attenuation", "departures"]
PAGE = os.path.join(ROOT, "web", "ordo.html")


def read(path):
    """A file's text; the sitting's skill read as its core and then its parts,
    in the order the skill's text runs."""
    if os.path.realpath(path) != os.path.realpath(SKILL):
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    texts = []
    for each in [SKILL] + [os.path.join(PARTS, name + ".md") for name in PART_ORDER]:
        with open(each, encoding="utf-8") as fh:
            texts.append(fh.read())
    return "\n".join(texts)


def flat(path):
    return " ".join(read(path).split())


class PageTest(unittest.TestCase):
    """The page the round is put on, read as text, and the contract the skill
    gives for its four documents."""

    @classmethod
    def setUpClass(cls):
        with open(PAGE, encoding="utf-8") as fh:
            cls.page = fh.read()
        cls.script = cls.page[cls.page.index("<script>"):cls.page.index("</script>")]
        text = flat(SKILL)
        cls.contract = text[text.index("## The page"):text.index("## Procedure")]

    def test_the_contract_gives_the_pending_action_s_fields(self):
        for words in ("`put_at`, an ISO time with its offset, when this action was put",
                      "restating, rewording or adding to the same pending action",
                      "counted only where it is not earlier than `put_at`",
                      "`resolved_at`, an ISO time", "`asks`, `false` on an action that asks nothing",
                      "a second bell during the hold neither ends it nor drops the first bell's items",
                      "whether a hold lapses when no sitting is open is an open line for the user",
                      "\"After this: the <bell name> office\"",
                      "the very next thing the card shows is the carried office's first item"):
            self.assertIn(words, self.contract)
        skill = flat(SKILL)
        self.assertIn("An action already put and still pending when a bell rings is not "
                      "replaced by the office", skill)
        self.assertIn("An action already put and still pending when a bell rings stays on the "
                      "card", skill)
        self.assertIn("`next.put_at` and `next.resolved_at`, the time in a mark", skill)

    def test_it_loads_no_script_from_another_host(self):
        for tag in re.findall(r"<script\b[^>]*>", self.page):
            self.assertNotIn("src=", tag)
        self.assertEqual(self.page.count("<script"), 1)

    def test_it_writes_nothing_and_takes_no_input(self):
        verbs = r"(?:set|update|delete|add|batch|remove|put|write|commit)"
        # a write in any spelling: a call, a subscript in any quoting, a verb held in a string
        self.assertIsNone(re.search(r"\.\s*%s\s*\(" % verbs, self.script))
        self.assertIsNone(re.search(r"\[\s*[\"'`]\s*%s\s*[\"'`]\s*\]" % verbs, self.script))
        self.assertIsNone(re.search(r"[\"'`]%s[\"'`]" % verbs, self.script))
        # the store is read only through db.doc(<path>).onSnapshot(
        self.assertIsNone(re.search(r"\bdb\s*(?:\[|\.\s*(?!doc\())", self.script))
        self.assertIsNone(re.search(r"[=(,:]\s*db\s*[;,)}]", self.script))
        docs = [m.end() for m in re.finditer(r"\bdb\.doc\(", self.script)]
        self.assertEqual(len(docs), 4)
        for at in docs:
            close = self.script.index(")", at)
            self.assertTrue(self.script[close + 1:].startswith(".onSnapshot("),
                            self.script[at - 7:close + 14])
        # nothing goes out
        # "fetch" as a word: the agenda's field `fetched` is data, not a call
        self.assertIsNone(re.search(r"\bfetch\b", self.script))
        for word in ("XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource",
                     "postMessage", "import(", "window.open", "location", "localStorage",
                     "sessionStorage", "indexedDB", "document.cookie", "eval", "Function("):
            self.assertNotIn(word, self.script)
        # no control, made in the source or at run time, in any quoting or case, but the
        # one button at the foot that goes back to the top (test_page_top), wired once by
        # its property and focusing the main landmark, which alone takes a tabindex
        page = self.page
        for allowed in ('<button type="button" class="top" id="top">', '<main id="main" tabindex="-1">',
                        'if (top) top.onclick = toTop;'):
            self.assertEqual(page.count(allowed), 1, allowed)
            page = page.replace(allowed, "")
        controls = r"(?:button|input|textarea|select|form|option|dialog|a)"
        self.assertIsNone(re.search(r"<\s*%s\b" % controls, page, re.I))
        # one native details element, the waiting list's card, closed in the source and
        # never opened or closed by the script
        self.assertEqual(re.findall(r"<\s*details\b[^>]*>", self.page, re.I),
                         ['<details class="panel wait" id="wait" hidden>'])
        self.assertIsNone(re.search(r"\.open\b|Attribute\(\s*[\"'`]open", self.script))
        self.assertIsNone(re.search(r"[\"'`]\s*(?:details|summary)\s*[\"'`]", self.script,
                                    re.I))
        self.assertIsNone(re.search(r"[\"'`]\s*%s\s*[\"'`]" % controls, self.script, re.I))
        for word in ("onclick", "addEventListener", "contenteditable", "contentEditable",
                     "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "tabindex"):
            self.assertNotIn(word.lower(), page.lower())
        self.assertNotIn("href", self.script)
        made = re.findall(r"\bel\(\s*([\"'`])(\w+)\1", self.script)
        self.assertTrue(made)
        self.assertLessEqual({t for _, t in made}, {"p", "span", "b", "li", "div", "ul"})
        self.assertEqual(re.findall(r"createElement\(\s*(\w+)\s*\)", self.script), ["tag"])

    def test_the_session_s_action_waits_while_an_office_is_unresolved(self):
        # which of the office and the session's action leads is read by behaviour
        # (PageBehaviourTest: rung, aside, held), not by the shape of renderNext (RN5)
        office = self.body("renderOffice")
        self.assertIn('$("next-prompt").textContent = it.label;', office)
        self.assertNotIn('$("next-prompt").textContent = str(n', office)
        self.assertIn("var it = st.unres[0]", office)
        # a taken item first (S11)
        self.assertRegex(self.body("unresolved"),
                         r'return items\.filter\(function \(it\) \{ return it\.state === "taken"; \}\)'
                         r'\s*\.concat\(items\.filter\(function \(it\) \{ return it\.state === "open"; \}\)\)')
        # an item run by the session never drives the card or the notice
        now = self.body("officeNow")
        self.assertIn("var mine = all.filter(function (it) { return !it.session; }), unres = unresolved(mine);", now)
        self.assertIn('session: o.by === "session"', self.body("officeItems"))

    def test_an_office_set_aside_names_the_rung_bell(self):
        now = self.body("officeNow")
        self.assertIn("var od = current && current.office_deferred,", now)
        self.assertIn('str(od.bell) === str(lr.rung.b.time).replace(":", "")', now)
        self.assertIn("lr.rung && unres.length && od", now)
        aside = self.body("renderAside")
        self.assertIn("st.unres.map(", aside)
        self.assertIn("str(st.aside.reason)", aside)
        self.assertIn('"Its office is set aside for now; "', self.body("renderNotice"))
        self.assertIn("Office set aside, still due", self.page)

    def test_round_three_text_level_checks(self):
        """S8: where node is not installed, the mutations a structural read can catch."""
        now = self.body("officeNow")
        # B1: the aside counts only from the moment the named bell rang this Rule day
        self.assertIn("odAt = od && typeof od === \"object\" ? parseWhen(od.since) : null;", now)
        self.assertIn("lr.rung && unres.length && odAt &&", now)
        self.assertIn("new Date(rd.y, rd.mo, rd.d, 0, lr.rung.m) <= odAt", now)
        # the notice is hidden only when no item of the principal's is unresolved
        self.assertRegex(self.body("renderNotice"),
                         r'if \(!st\.unres\.length\) \{ band\.hidden = true; return; \}')
        self.assertEqual(self.script.count("band.hidden = true"), 1)
        panel = self.body("renderPanel")
        self.assertIn("end = new Date(now.getTime() + 48 * 3600 * 1000)", panel)
        self.assertIn("var isNext = firstBell; firstBell = false;", panel)
        self.assertIn('isNext ? "Next bell" : "Bell"', panel)
        self.assertIn('if (i === 0 && !st.left.length) box.appendChild(el("p", "quiet", "The office is '
                      'complete."));', panel)
        self.assertIn('!agenda ? "No calendar has been read."', panel)
        self.assertIn("st.left.concat(st.all.filter(function (x) { return x.session && "
                      "!(x.state === \"open\" || x.state === \"taken\"); }))", panel)
        self.assertIn("if (en <= now || s > end) return null;", self.body("upcomingEvents"))
        self.assertIn("if (at > now && at <= end)", self.body("upcomingBells"))
        # only bell- keys are read; which bells' items are read is behaviour (RN5)
        self.assertIn("ticks[it.key]", now)
        self.assertEqual(len(re.findall(r"\bticks\[", self.script)), 1)
        self.assertIsNone(re.search(r"Object\.keys\(\s*ticks", self.script))
        # a session item never makes the card
        self.assertIn("if (st.unres.length && !st.aside) renderOffice(st);", self.body("renderNext"))
        self.assertIn("var it = st.unres[0]", self.body("renderOffice"))
        # the recommendation: its own block, never on a question
        sess = self.body("renderSession")
        self.assertIn('kindOf(n.kind) === "question" ? [] : texts(n.recommendation)', sess)
        self.assertIn('$("next-rec").hidden = $("next-rec-label").hidden = !rec.length;', sess)
        self.assertLess(self.page.index('id="next-case"'), self.page.index('id="next-prompt"'))
        self.assertLess(self.page.index('id="next-prompt"'), self.page.index('id="next-rec"'))
        # the action context's appended records, after a divider each, and the first
        # writing's time under the heading
        ctx = self.body("renderContext") if "function renderContext" in self.script else self.script
        self.assertIn('$("ctx-at").textContent = w ? "Written " + w : "";', ctx)
        self.assertIn("arr(c.log).forEach(", ctx)
        self.assertIn('rec.appendChild(el("div", "logsep", label));', ctx)
        self.assertLess(self.page.index('id="ctx-at"'), self.page.index('id="ctx-log"'))
        self.assertIn('$("wait-sum").textContent = "Waiting, in order (" + list.length + ")";',
                      self.script)
        self.assertIn("The helpers' action context", self.page)
        # db is held in no alias: every mention is one of these
        rest = re.sub(r'var db = null;|db = await window\.claude\.use\("db"\);|'
                      r'"db"|!db\b|\bdb\.doc\(', "", self.script)
        self.assertIsNone(re.search(r"\bdb\b", re.sub(r"//[^\n]*", "", rest)))

    def test_a_deferred_action_stays_shown(self):
        for name in ("renderSession", "renderOffice"):
            self.assertIn("renderDeferred(", self.body(name), name)
        deferred = self.body("renderDeferred")
        self.assertIn('$("next-deferred").hidden = !has;', deferred)
        self.assertIn("var has = !!str(o.prompt);", deferred)
        self.assertEqual(self.script.count('$("next-deferred").hidden'), 1)

    def body(self, name):
        """A function's body in the script, to its closing brace at two spaces."""
        at = self.script.index("function %s(" % name)
        return self.script[at:self.script.index("\n  }\n", at)]

    def test_it_reads_no_field_the_contract_does_not_give(self):
        code = re.sub(r"//[^\n]*", "", self.script)
        code = re.sub(r"/(?:[^/\\\n*]|\\.)(?:[^/\\\n]|\\.)*/[gimsuy]*(?=[.,;)\s])", "/r/", code)
        quoted = set(re.findall(r"\[\s*[\"'`](\w+)[\"'`]\s*\]", code))
        code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)
        read = set(re.findall(r"\.\s*([A-Za-z_]\w*)", code)) | quoted
        internal = {
            # the language and the document
            "appendChild", "catch", "className", "concat", "createElement", "createTextNode",
            "every", "exec", "filter", "firstChild", "floor", "forEach", "getDate", "getDay",
            "getElementById", "getFullYear", "getHours", "getMinutes", "getMonth", "getTime",
            "hidden", "indexOf", "isArray", "join", "keys", "length", "map", "push",
            "removeChild", "replace", "round", "setAttribute", "slice", "some", "sort",
            "stringify", "test", "textContent", "toLowerCase",
            # the store's read
            "claude", "use", "doc", "onSnapshot", "data", "exists", "metadata", "fromCache",
            "code",
            # what the page computes
            "b", "m", "ds", "rd", "md", "mins", "wd", "date", "key", "v", "state", "rung",
            "unres", "applied", "all", "left", "aside", "session", "now", "at", "ev", "allDay",
            "y", "mo", "d", "hold", "carry",
            # the button back to the top (test_page_top)
            "onclick", "focus", "scrollTo", "matchMedia", "matches"}
        # what the store's projection adds to every document, given by its code and not by the skill
        stamp = {"_projection", "projected_at", "due_by", "fault", "backup_at"}
        self.assertLessEqual(stamp - {"_projection"}, set(project._stamp(1, "t", None, "/nonexistent")))
        given = {"context", "next", "queue", "background", "updated",
                 "heading", "paragraphs", "for", "against", "prediction", "notes", "who", "text",
                 "kind", "line", "case", "prompt", "how", "deferred", "reason", "title",
                 "recommendation", "day_start", "days", "bells", "time", "time_by_day", "name", "office", "label",
                 "except_days", "off_from", "off_to", "ask", "by",
                 "office_deferred", "since", "bell", "put_at", "resolved_at", "asks",
                 "events", "start", "end", "all_day", "fetched", "log"}
        self.assertEqual(read - internal, given | stamp)
        for field in ("predicted", "diverged", "addressed"):
            self.assertIn('"%s"' % field, self.script)
        self.assertNotIn("items", read - internal)

    def test_it_holds_no_label_of_an_office_item(self):
        rule = json.loads(re.search(r"\*\*`ordo/rule`\*\*.*?```json(.*?)```", self.contract)
                          .group(1))
        labels = [o if isinstance(o, str) else o["label"]
                  for b in rule["bells"] for o in b["office"]]
        self.assertTrue(labels)
        for label in labels:
            self.assertNotIn(label.lower(), self.page.lower())

    def test_the_contract_names_every_field_the_page_reads(self):
        top = {"current": set(re.findall(r"\bcurrent\.(\w+)", self.script)),
               # `r` names a record of the context's log inside renderContext
               "rule": set(re.findall(r"\br\.(\w+)", self.script.replace(
                   self.body("renderContext"), ""))),
               "agenda": set(re.findall(r"\b(?:ag|agenda)\.(\w+)", self.script))}
        top["current"].discard("_projection")           # the store's, not the skill's
        self.assertEqual(top["current"], {"context", "next", "queue", "background", "updated",
                                          "office_deferred"})
        self.assertEqual(top["rule"], {"day_start", "days", "bells"})
        self.assertEqual(top["agenda"], {"events", "fetched"})
        nested = ("heading", "paragraphs", "for", "against", "prediction", "notes",
                  "predicted", "diverged", "addressed", "who", "text",
                  "kind", "line", "case", "prompt", "how", "deferred", "reason", "title",
                  "recommendation", "time", "time_by_day", "name", "office", "label", "except_days",
                  "off_from", "off_to", "ask", "by", "reason", "since", "bell",
                  "start", "end", "all_day", "at", "log")
        for field in nested:
            self.assertTrue(re.search(r"\.%s\b|\"%s\"" % (field, field), self.script), field)
        for field in sorted(top["current"] | top["rule"] | top["agenda"]) + list(nested):
            self.assertIn("`%s`" % field, self.contract, field)
        for doc in ("`ordo/current`", "`ordo/rule`", "`ordo/ticks-<day>`", "`ordo/agenda`"):
            self.assertIn(doc, self.contract)
        self.assertIn('db.doc("ordo/ticks-" + day)', self.script)
        self.assertIn('db.doc("ordo/agenda")', self.script)

    def test_the_contract_gives_the_panel_the_session_s_items_and_the_set_aside_office(self):
        for words in ("It reads four documents of the collection `ordo` in its store, and the "
                      "speaker writes all four",
                      "on a phone the panel sits under the next action",
                      "\"This bell\"", "\"Next 48 hours\"",
                      "a second card holds only \"Waiting, in order (N)\", the queue (rule 10), as "
                      "a native details element closed by default, which the page never opens or "
                      "closes on a redraw",
                      "as \"Waiting, in order (N)\" in its own card below the context panel, a "
                      "details element closed by default",
                      "`at`, the ISO time the context was first written, shown as a quiet line "
                      "\"Written HH:MM\" under the heading",
                      "each after a divider labelled \"Added HH:MM\", with the date where it is "
                      "not today",
                      "which the speaker writes at each sync, after reading the principal's calendar",
                      "and `by`, `\"session\"` where the item is the session's to run",
                      "the principal never reports it",
                      "\"Office set aside, still due\"",
                      "Once a later bell rings, or every item of the principal's in that bell is "
                      "resolved, the field is ignored, and so it is where `since` does not parse or "
                      "is before that bell rang today, as on a later day; the speaker removes it in "
                      "its first write after a later bell has rung or the Rule's day has turned.",
                      "It is the principal's private data like `ordo/rule`.",
                      "where `ordo/current` does not yet exist, as at the first sitting on a page, "
                      "the speaker first `set`s it with `updated` alone",
                      "A sync is an office item of the Rule's with `by: \"session\"` at which the "
                      "speaker reads the principal's calendar for the next forty-eight hours and "
                      "writes `ordo/agenda`.",
                      "writes no agenda and says so in the action context, and the panel then says "
                      "\"No calendar has been read.\"",
                      "the speaker's explanation, its answer to a question of the principal's, or "
                      "its report of what was done, the brief and the close among them, a result "
                      "the principal should know, an error, a helper's finding and a thing owed by "
                      "the principal included (rule 10)",
                      "`prediction` never holds the prediction of the action now put",
                      "the question put on the page as an action (rule 10)",
                      "`recommendation`, a string or a list of strings, the speaker's "
                      "recommendation, shown under \"Recommendation\" after the prompt and only "
                      "where set: every review of mechanism carries it here, its "
                      "own field and never in the case, and a question, or a review that states or "
                      "changes a principle, never carries one, the page showing none on a "
                      "`question`.",
                      "a weight for example, is kept as a plain field of the same document beside "
                      "the marks, under a key that does not begin with `bell-`"):
            self.assertIn(words, self.contract)
        current = json.loads(re.search(r"\*\*`ordo/current`\*\*.*?```json(.*?)```", self.contract)
                             .group(1))
        self.assertEqual(set(current["office_deferred"]), {"reason", "since", "bell"})
        self.assertRegex(current["office_deferred"]["bell"], r"^\d{4}$")
        agenda = json.loads(re.search(r"\*\*`ordo/agenda`\*\*.*?```json(.*?)```", self.contract)
                            .group(1))
        self.assertEqual(set(agenda), {"events", "fetched"})
        rule = json.loads(re.search(r"\*\*`ordo/rule`\*\*.*?```json(.*?)```", self.contract)
                          .group(1))
        self.assertIn({"label": "Copy out the seed list", "by": "session"}, rule["bells"][0]["office"])

    def test_the_contract_gives_every_mark_the_page_reads(self):
        for state in ("taken", "overruled", "notdue"):
            self.assertIn("/^%s(\\s|$)/" % state, self.script)
            self.assertIn("`%s <ISO time>`" % state, self.contract)
        self.assertRegex(self.body("markState"),
                         r'return /\^\\d\{4\}-\\d\{2\}-\\d\{2\}T\\S\*\$/\.test\(v\) \? "done" : "open";')
        self.assertIn("any other value being read as open", self.contract)
        self.assertIn('keysFor("bell-"', self.script)
        self.assertIn("`bell-<HHMM>-<slug>`", self.contract)

    def test_the_page_is_named_and_kept_off_the_rule(self):
        self.assertIn("Its address is the `page` key of `.principal/notebook.json`.",
                      self.contract)
        self.assertIn("with the `db` and `user` capabilities", self.contract)
        self.assertIn("three sections in a fixed order, the action context, the next action "
                      "and the helpers' action context", self.contract)
        self.assertIn("one small data write to the document `ordo/current`", self.contract)
        self.assertIn("never by republishing", self.contract)
        self.assertIn("never into this repository", self.contract)
        self.assertIn("names no `page`, the sitting runs without one and says so",
                      self.contract)

    def test_round_two_sentences_of_the_contract(self):
        for words in ("The page is display only: it has no input and one button, at its foot, that "
                      "goes back to the top and does nothing else; its source holds no data, and "
                      "it writes nothing.",
                      "and the speaker writes all four, the day's marks included",
                      "Each write sets `updated`, and the clock is read before it is stamped",
                      "the speaker reads `ordo/current` with `ArtifactData` at `as_level` "
                      "`interact` and again at `admin`; where either read returns a document",
                      "the sitting runs without a page and says so",
                      "also while an office is put, under \"After the office\"",
                      "the first such item taken, else the first open one"):
            self.assertIn(words, self.contract)
        # the example's day start is an invented one, and the page's comment the same
        self.assertIn('"day_start": "05:00"', self.contract)
        self.assertIn("with day_start 05:00", self.page)


#: a stubbed document and store, the page's script run against them in node;
#: argv: the script's file, the ids the page's source hides, the scenarios
HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const [script, hiddenIds, scenarios] = process.argv.slice(2).map((a, i) =>
  i === 0 ? fs.readFileSync(a, "utf8") : JSON.parse(fs.readFileSync(a, "utf8")));
function run(sc) {
  const out = { writes: [], net: [], made: [] };
  const els = {};
  function node(tag) {
    const n = { tag, children: [], hidden: false, attrs: {}, className: "", _text: "",
      appendChild(c) { this.children.push(c); return c; },
      removeChild(c) { this.children.splice(this.children.indexOf(c), 1); },
      setAttribute(k, v) { this.attrs[k] = String(v); },
      get firstChild() { return this.children[0] || null; },
      get textContent() { return this._text + this.children.map(c => c.textContent).join(""); },
      set textContent(t) { this._text = String(t); this.children = []; } };
    return n;
  }
  const document = {
    getElementById(id) { if (!els[id]) { els[id] = node("x"); els[id].hidden = hiddenIds.includes(id); } return els[id]; },
    createElement(tag) { out.made.push(String(tag).toLowerCase()); return node(tag); },
    createTextNode(t) { const n = node("#text"); n._text = String(t); return n; },
  };
  const subs = {};
  const db = { doc(path) { return new Proxy({ onSnapshot(cb) { subs[path] = cb; return () => {}; } }, {
      get(t, k) { if (k in t) return t[k]; out.writes.push(path + "." + String(k)); return () => {}; } }); } };
  const RealDate = Date, NOW = new RealDate(sc.now[0], sc.now[1], sc.now[2], sc.now[3], sc.now[4]).getTime();
  class FakeDate extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(NOW); }
    static now() { return NOW; } }
  const net = name => function () { out.net.push(name); };
  const sandbox = { document, Date: FakeDate, JSON, Math, Object, Array, String, Number, isNaN,
    console, setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0, Promise,
    fetch: net("fetch"), XMLHttpRequest: net("XMLHttpRequest"), WebSocket: net("WebSocket"),
    navigator: { sendBeacon: net("sendBeacon") },
    window: { claude: { use: async () => db } } };
  vm.createContext(sandbox);
  vm.runInContext(script, sandbox);
  return new Promise(r => setImmediate(r)).then(() => {
    const snap = d => ({ exists: d != null, data: () => d, metadata: { fromCache: false } });
    subs["ordo/current"](snap(sc.current));
    if (subs["ordo/rule"]) subs["ordo/rule"](snap(sc.rule));
    if (subs["ordo/agenda"]) subs["ordo/agenda"](snap(sc.agenda));
    // the latest subscription to a day's marks: with a day_start the page subscribes again once the Rule arrives
    const ticks = Object.keys(subs).filter(k => k.startsWith("ordo/ticks-")).pop();
    if (ticks) subs[ticks](snap(sc.ticks));
    out.ticksDoc = ticks || null;
    out.els = {};
    for (const [id, n] of Object.entries(els)) out.els[id] = { hidden: n.hidden, text: n.textContent, cls: n.className };
    out.all = Object.values(els).map(n => n.textContent).join("\n");
    return out;
  });
}
(async () => { const res = {}; for (const [k, sc] of Object.entries(scenarios)) res[k] = await run(sc);
  process.stdout.write(JSON.stringify(res)); })();
"""


class PageBehaviourTest(unittest.TestCase):
    """The page's script run against a stubbed document and store, where node
    is installed; skipped where it is not."""

    #: an invented Rule; the times and labels are no one's
    RULE = {"bells": [{"time": "08:00", "name": "Morning",
                       "office": ["Water the plants", "Feed the goldfish", "Wind the clock",
                                  {"label": "Copy the list", "by": "session"}]},
                      {"time": "21:00", "name": "Evening", "office": ["Cover the seedlings"]}]}
    CURRENT = {"next": {"kind": "question", "prompt": "Is watering still first?",
                        "items": ["CHECKLIST-ITEM"], "recommendation": "REC-ON-A-QUESTION",
                        "deferred": {"prompt": "Write the letter.", "reason": "A passing feeling.",
                                     "kind": "nonsense"}},
               "queue": [{"kind": "review", "title": "Review the rows"}],
               "updated": "2030-01-02T09:00:00Z"}
    NOW = [2030, 0, 2, 9, 0]
    ASIDE = {"reason": "The letter first.", "since": "2030-01-02T08:40:00Z", "bell": "0800"}
    LAST = {"reason": "Later.", "since": "2030-01-02T21:30:00Z", "bell": "2100"}
    KEYS = ("bell-0800-water-the-plants", "bell-0800-feed-the-goldfish",
            "bell-0800-wind-the-clock")
    SESSION_KEY = "bell-0800-copy-the-list"
    #: an invented calendar, read at 08:50 on the day of NOW (the harness runs in UTC)
    AGENDA = {"events": [
        {"start": "2030-01-02T08:30:00Z", "end": "2030-01-02T10:00:00Z", "title": "An example visit"},
        {"start": "2030-01-02T06:00:00Z", "end": "2030-01-02T07:00:00Z", "title": "An example ended"},
        {"start": "2030-01-04T08:30:00Z", "end": "2030-01-04T08:45:00Z", "title": "An example near"},
        {"start": "2030-01-04T10:00:00Z", "end": "2030-01-04T11:00:00Z", "title": "An example far"},
        {"start": "2030-01-03", "end": "2030-01-04", "title": "An example fair", "all_day": True}],
        "fetched": "2030-01-02T08:50:00Z"}
    LOGGED = {"heading": "Your answer, as read", "paragraphs": ["FIRST-WRITING"],
              "at": "2030-01-02T08:55:00Z",
              "log": [{"at": "2030-01-02T08:58:00Z", "paragraphs": ["LOG-ONE"]},
                      {"at": "2030-01-02T08:59:00Z", "paragraphs": []},
                      {"at": "2030-01-01T20:00:00Z", "paragraphs": "LOG-STRING"}]}
    PUT_BEFORE = "2030-01-02T07:50:00Z"
    #: RULE with a noon bell between its two
    RULE3 = {"bells": [RULE["bells"][0], {"time": "12:00", "name": "Noon", "office": ["Fold the post"]},
                       RULE["bells"][1]]}

    @classmethod
    def put(cls, at, **more):
        """CURRENT with its action stamped as put at `at`, and any more fields of `next`."""
        return dict(cls.CURRENT, next=dict(cls.CURRENT["next"], put_at=at, **more))

    REVIEW = {"next": {"kind": "review", "prompt": "Is the new wording right?",
                       "recommendation": ["Keep the shorter wording.", "It reads plainer."]},
              "updated": "2030-01-02T09:00:00Z"}

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if not cls.node:
            sys.stderr.write("\n*** PageBehaviourTest SKIPPED: node is not installed; run again "
                             "under `nix shell nixpkgs#nodejs` to run the page's behaviour "
                             "tests ***\n")
            raise unittest.SkipTest("node is not installed")
        with open(PAGE, encoding="utf-8") as fh:
            page = fh.read()
        cls.hidden = [m.group(1) for m in re.finditer(r"<[^>]*\bid=\"([^\"]+)\"[^>]*>", page)
                      if re.search(r"\shidden[\s>]", m.group(0))]
        cls.script = page[page.index("<script>") + len("<script>"):page.index("</script>")]
        T, D = "2030-01-02T08:30:00.000Z", "2030-01-02T08:10:00.000Z"
        k = cls.KEYS
        scenarios = {
            "quiet": {"now": [2030, 0, 2, 7, 0], "current": cls.CURRENT, "rule": cls.RULE,
                      "ticks": None},
            "rung": {"now": cls.NOW, "current": cls.CURRENT, "rule": cls.RULE, "ticks": None},
            "taken": {"now": cls.NOW, "current": cls.CURRENT, "rule": cls.RULE,
                      "ticks": {k[2]: "taken " + T}},
            "junk": {"now": cls.NOW, "current": cls.CURRENT, "rule": cls.RULE,
                     "ticks": {k[0]: "done", k[1]: D, k[2]: "overruled " + D}},
            "resolved": {"now": cls.NOW, "current": cls.CURRENT, "rule": cls.RULE,
                         "ticks": {k[0]: D, k[1]: "notdue " + D, k[2]: "overruled " + D}},
            "norule": {"now": cls.NOW, "current": cls.CURRENT, "rule": None, "ticks": None},
            # the office set aside: naming the rung bell, an earlier bell, and none left
            "aside": {"now": cls.NOW, "current": dict(cls.CURRENT, office_deferred=cls.ASIDE),
                      "rule": cls.RULE, "ticks": {k[2]: "taken " + T, k[0]: D}},
            "aside_earlier": {"now": [2030, 0, 2, 22, 0],
                              "current": dict(cls.CURRENT, office_deferred=cls.ASIDE),
                              "rule": cls.RULE, "ticks": None},
            "aside_none": {"now": cls.NOW, "current": dict(cls.CURRENT, office_deferred=cls.ASIDE),
                           "rule": cls.RULE,
                           "ticks": {k[0]: D, k[1]: "notdue " + D, k[2]: "overruled " + D}},
            # B1: set aside yesterday, the same bell rings again today
            "aside_next_day": {"now": [2030, 0, 3, 9, 0],
                               "current": dict(cls.CURRENT, office_deferred=cls.ASIDE),
                               "rule": cls.RULE, "ticks": None},
            "aside_last_bell": {"now": [2030, 0, 2, 22, 0], "rule": cls.RULE, "ticks": None,
                                "current": dict(cls.CURRENT, office_deferred=cls.LAST)},
            "aside_last_bell_next_day": {"now": [2030, 0, 3, 22, 0], "rule": cls.RULE,
                                         "ticks": None,
                                         "current": dict(cls.CURRENT, office_deferred=cls.LAST)},
            "aside_bad_since": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                                "current": dict(cls.CURRENT, office_deferred=dict(
                                    cls.ASIDE, since="this morning"))},
            # S8: the calendar, the office complete, a session item done, a measured value
            "agenda": {"now": cls.NOW, "current": cls.REVIEW, "rule": cls.RULE,
                       "agenda": cls.AGENDA,
                       "ticks": {k[0]: D, k[1]: D, k[2]: D, cls.SESSION_KEY: D,
                                 "water_used": "MEASURED-2-L"}},
            "session_overruled": {"now": cls.NOW, "current": cls.CURRENT, "rule": cls.RULE,
                                  "ticks": {cls.SESSION_KEY: "overruled " + D}},
            # the pending action through a bell: put before it rang, resolved, put after,
            # with the office set aside, a placeholder that asks nothing, an item taken
            "held": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                     "current": cls.put(cls.PUT_BEFORE)},
            "held_resolved": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                              "current": cls.put(cls.PUT_BEFORE,
                                                 resolved_at="2030-01-02T08:30:00Z")},
            "held_after": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                           "current": cls.put("2030-01-02T08:30:00Z")},
            "held_aside": {"now": cls.NOW, "rule": cls.RULE,
                           "ticks": {k[2]: "taken " + T, k[0]: D},
                           "current": dict(cls.put(cls.PUT_BEFORE), office_deferred=cls.ASIDE)},
            "held_placeholder": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                                 "current": dict(cls.CURRENT, next={
                                     "kind": "work", "prompt": "A helper is at work.",
                                     "asks": False, "put_at": cls.PUT_BEFORE})},
            "held_taken": {"now": cls.NOW, "rule": cls.RULE, "ticks": {k[1]: "taken " + T},
                           "current": cls.put(cls.PUT_BEFORE)},
            # B2: the same pending action restated keeps its put_at, and still holds
            "held_rewritten": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                               "current": dict(cls.put(cls.PUT_BEFORE), next=dict(
                                   cls.put(cls.PUT_BEFORE)["next"],
                                   prompt="Is watering the plants still first, put plainly?",
                                   how="A quiet line added."))},
            # B4: a second bell during the hold; then resolved
            "held_two": {"now": [2030, 0, 2, 12, 20], "rule": cls.RULE3, "ticks": None,
                         "current": cls.put(cls.PUT_BEFORE)},
            "held_two_resolved": {"now": [2030, 0, 2, 12, 20], "rule": cls.RULE3, "ticks": None,
                                  "current": cls.put(cls.PUT_BEFORE,
                                                     resolved_at="2030-01-02T12:10:00Z")},
            "held_two_resolved_noon_done": {"now": [2030, 0, 2, 12, 20], "rule": cls.RULE3,
                                            "ticks": {"bell-1200-fold-the-post": D},
                                            "current": cls.put(cls.PUT_BEFORE,
                                                               resolved_at="2030-01-02T12:10:00Z")},
            # RN2: one carried item taken, then done; the hold resumes
            "held_taken_done": {"now": cls.NOW, "rule": cls.RULE, "ticks": {k[1]: D},
                                "current": cls.put(cls.PUT_BEFORE)},
            "held_two_noon_done": {"now": [2030, 0, 2, 12, 20], "rule": cls.RULE3,
                                   "ticks": {"bell-1200-fold-the-post": D},
                                   "current": cls.put(cls.PUT_BEFORE)},
            # put exactly at the bell, a put_at that does not parse, resolved before it was put
            "held_at_bell": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                             "current": cls.put("2030-01-02T08:00:00Z")},
            "held_bad_put": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                             "current": cls.put("this morning")},
            "held_res_before": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                                "current": cls.put(cls.PUT_BEFORE,
                                                   resolved_at="2030-01-02T07:40:00Z")},
            # B1, as built and left open: an action pending from the day before still holds
            "held_yesterday": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                               "current": cls.put("2030-01-01T22:40:00Z")},
            # an action of any kind that asks nothing never holds
            "held_question_asks_nothing": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                                           "current": cls.put(cls.PUT_BEFORE, asks=False)},
            # the action context appended to before the next answer
            "logged": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                       "current": dict(cls.CURRENT, context=cls.LOGGED)},
        }
        # the projection's stamp, read by the page's own clock (NOW is 09:00)
        fresh = {"source_seq": 9, "projected_at": "2030-01-02T08:57:00Z", "sitting_open": None, "due_by": None,
                 "fault": None, "backup_at": "2030-01-02T01:00:00Z"}

        def stamped(cur=None, **more):
            return {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                    "current": dict(cur or cls.put("2030-01-02T08:30:00Z"), _projection=dict(fresh, **more))}
        scenarios.update({
            "data_fresh": stamped(),
            "data_due_later": stamped(due_by="2030-01-02T09:05:00Z"),
            "data_overdue": stamped(due_by="2030-01-02T08:59:00Z"),
            "data_bad_due": stamped(due_by="soon"),
            "data_fault": stamped(fault=2),
            "data_backup_old": stamped(backup_at="2029-12-31T17:00:00Z"),
            "data_backup_none": stamped(backup_at=None),
            "data_no_put_at": stamped(cls.CURRENT),
            "data_asks_nothing": stamped(cls.put("2030-01-02T08:30:00Z", asks=False)),
            "data_resolved": stamped(cls.put("2030-01-02T08:30:00Z", resolved_at="2030-01-02T08:40:00Z")),
            "data_unknown": stamped(new_field={"a": [1]}, fault={"odd": 1}, projected_at=7, backup_at=[1]),
            "data_no_object": dict(stamped(), current=dict(cls.CURRENT, _projection="odd")),
        })
        # N6: a zone not UTC, where the bell's local 08:00 is 13:00Z
        zoned = {"held_zoned": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                                "current": cls.put("2030-01-02T12:50:00Z")},
                 "after_zoned": {"now": cls.NOW, "rule": cls.RULE, "ticks": None,
                                 "current": cls.put("2030-01-02T13:10:00Z")}}
        cls.res = cls.run_node(scenarios, "UTC")
        cls.res.update(cls.run_node(zoned, "America/New_York"))

    @classmethod
    def run_node(cls, scenarios, tz):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for name, data in (("page.js", cls.script), ("hidden.json", json.dumps(cls.hidden)),
                               ("scenarios.json", json.dumps(scenarios)),
                               ("harness.js", HARNESS)):
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                    fh.write(data)
                paths.append(os.path.join(tmp, name))
            done = subprocess.run([cls.node, paths[3]] + paths[:3], capture_output=True,
                                  text=True, timeout=60, env=dict(os.environ, TZ=tz))
        if done.returncode:
            raise AssertionError(done.stderr)
        return json.loads(done.stdout)

    # the stub keeps no tree: a block's parts are read by their own ids
    def shown(self, name, id_):
        e = self.res[name]["els"].get(id_)
        return e is not None and not e["hidden"]

    def text(self, name, id_):
        return self.res[name]["els"][id_]["text"]

    def test_it_writes_nothing_sends_nothing_and_makes_no_control(self):
        for name, out in self.res.items():
            self.assertEqual(out["writes"], [], name)
            self.assertEqual(out["net"], [], name)
            self.assertLessEqual(set(out["made"]), {"p", "span", "b", "li", "div", "ul", "#text"},
                                 name)

    def test_the_data_s_age_is_always_shown(self):
        self.assertTrue(self.shown("data_fresh", "data"))
        self.assertEqual(self.text("data_fresh", "data-age"), "Data of 2030-01-02 08:57, 3 minutes old.")
        self.assertEqual(self.text("data_fresh", "data-backup"), "Last backup 2030-01-02 01:00, 8 hours ago.")
        for part in ("data-late", "data-fault"):
            self.assertFalse(self.shown("data_fresh", part), part)
        # a document the store did not project: no block, as before the switch
        self.assertFalse(self.shown("rung", "data"))
        # the 30 s clock redraws it, so a dead session's page still speaks
        self.assertIn("function clock() { renderData();", self.script)

    def test_a_passed_due_by_shows_and_one_to_come_does_not(self):
        self.assertTrue(self.shown("data_overdue", "data-late"))
        self.assertIn("due by 2030-01-02 08:59", self.text("data_overdue", "data-late"))
        self.assertFalse(self.shown("data_due_later", "data-late"))
        self.assertTrue(self.shown("data_bad_due", "data-late"))

    def test_waiting_on_you_since(self):
        self.assertEqual(self.text("data_fresh", "data-wait"), "Waiting on you since 2030-01-02 08:30.")
        self.assertEqual(self.text("data_no_put_at", "data-wait"), "Waiting on you since 2030-01-02 09:00.")
        for name in ("data_due_later", "data_overdue", "data_asks_nothing", "data_resolved"):
            self.assertFalse(self.shown(name, "data-wait"), name)

    def test_a_fault_and_an_old_backup_show(self):
        self.assertTrue(self.shown("data_fault", "data-fault"))
        self.assertIn("2 writes", self.text("data_fault", "data-fault"))
        self.assertEqual(self.text("data_backup_old", "data-backup"), "Last backup 2029-12-31 17:00, 40 hours ago.")
        self.assertEqual(self.text("data_backup_none", "data-backup"), "No backup is known.")
        for name, cls_ in (("data_fresh", "quiet"), ("data_backup_old", "late"), ("data_backup_none", "late")):
            self.assertEqual(self.res[name]["els"]["data-backup"]["cls"], cls_, name)

    def test_an_unknown_stamp_breaks_nothing(self):
        for name in ("data_unknown", "data_no_object"):
            self.assertEqual(self.text(name, "next-prompt"), "Water the plants", name)
            self.assertIn("Next bell", self.text(name, "panel-list"), name)
        self.assertEqual(self.text("data_unknown", "data-age"), "The data's age cannot be read.")
        self.assertTrue(self.shown("data_unknown", "data-fault"))
        self.assertFalse(self.shown("data_no_object", "data"))

    def test_no_checklist_is_rendered(self):
        for name, out in self.res.items():
            self.assertNotIn("CHECKLIST-ITEM", out["all"], name)

    def test_the_session_s_action_with_no_office_open(self):
        for name in ("quiet", "resolved", "norule"):
            self.assertEqual(self.text(name, "next-prompt"), "Is watering still first?", name)
            self.assertTrue(self.shown(name, "next-deferred"), name)
            self.assertFalse(self.shown(name, "bell"), name)
            self.assertFalse(self.shown(name, "office-after"), name)
        self.assertEqual(self.text("quiet", "next-def-prompt"), "Write the letter.")
        # a deferred kind the page does not know is shown as work
        self.assertIn("work", self.text("quiet", "next-def-meta"))
        self.assertIn("Next bell", self.text("quiet", "panel-list"))
        self.assertIn("Morning", self.text("quiet", "panel-list"))
        self.assertEqual(self.text("quiet", "panel-cal"), "No calendar has been read.")
        self.assertEqual(self.res["rung"]["ticksDoc"], "ordo/ticks-2030-01-02")

    def test_the_office_comes_before_the_session_s_action(self):
        self.assertTrue(self.shown("rung", "bell"))
        self.assertEqual(self.text("rung", "next-prompt"), "Water the plants")
        self.assertEqual(self.text("rung", "next-kind"), "office")
        self.assertNotIn("Is watering still first?", self.text("rung", "next-prompt"))
        self.assertTrue(self.shown("rung", "office-after"))
        self.assertEqual(self.text("rung", "office-after-prompt"), "Is watering still first?")
        # S3: the deferred action stays shown under the office
        self.assertTrue(self.shown("rung", "next-deferred"))
        self.assertEqual(self.text("rung", "next-def-prompt"), "Write the letter.")
        self.assertIn("not yet taken up", self.text("rung", "bell-msg"))

    def test_a_taken_item_is_shown_first(self):
        self.assertEqual(self.text("taken", "next-prompt"), "Wind the clock")
        self.assertTrue(self.shown("taken", "under"))
        self.assertIn("Then: Water the plants · Feed the goldfish",
                      self.text("taken", "office-then"))
        self.assertIn("under way", self.text("taken", "bell-msg"))

    def test_a_mark_that_is_no_time_is_open(self):
        self.assertEqual(self.text("junk", "next-prompt"), "Water the plants")
        self.assertIn("1 of 3 office items left", self.text("junk", "bell-msg"))
        self.assertIn("Done: Feed the goldfish", self.text("junk", "office-resolved"))


    def test_the_waiting_list_is_its_own_card_with_a_count(self):
        for name in ("quiet", "rung"):
            self.assertTrue(self.shown(name, "wait"), name)
            self.assertIn("Review the rows", self.text(name, "wait-list"))
            self.assertEqual(self.text(name, "wait-sum"), "Waiting, in order (1)")

    def test_the_action_context_shows_its_time_and_its_appended_records(self):
        self.assertTrue(self.shown("logged", "ctx-at"))
        self.assertEqual(self.text("logged", "ctx-at"), "Written 08:55")
        log = self.text("logged", "ctx-log")
        self.assertIn("Added 08:58LOG-ONE", log)
        self.assertIn("LOG-STRING", log)
        self.assertIn("2030-01-01", log)
        self.assertEqual(log.count("Added"), 2)
        self.assertLess(log.index("LOG-ONE"), log.index("LOG-STRING"))
        self.assertFalse(self.shown("rung", "ctx-at"))

    def test_an_item_run_by_the_session_is_only_in_the_panel(self):
        self.assertIn("Copy the list · run by the session, open", self.text("rung", "panel-bell"))
        self.assertNotIn("Copy the list", self.text("rung", "office-then"))
        self.assertNotIn("Copy the list", self.text("rung", "bell-msg"))
        # the principal's items resolved: the session's action shows though one of its items is open
        self.assertEqual(self.text("resolved", "next-prompt"), "Is watering still first?")
        self.assertFalse(self.shown("resolved", "bell"))

    def test_an_office_set_aside_shows_the_session_s_action_with_the_office_under_it(self):
        self.assertEqual(self.text("aside", "next-prompt"), "Is watering still first?")
        self.assertEqual(self.text("aside", "next-kind"), "question")
        self.assertFalse(self.shown("aside", "office-after"))
        self.assertTrue(self.shown("aside", "office-aside"))
        self.assertEqual(self.text("aside", "office-aside-items"),
                         "Wind the clock (under way) · Feed the goldfish")
        self.assertEqual(self.text("aside", "office-aside-reason"), "The letter first.")
        self.assertTrue(self.shown("aside", "next-deferred"))
        self.assertTrue(self.shown("aside", "bell"))
        self.assertIn("set aside for now; 2 of 3 office items still due",
                      self.text("aside", "bell-msg"))
        # the panel's "This bell" is unchanged by it
        self.assertIn("Wind the clock · under way", self.text("aside", "panel-bell"))

    def test_an_office_set_aside_lapses_with_a_later_bell_or_an_office_done(self):
        self.assertEqual(self.text("aside_earlier", "next-prompt"), "Cover the seedlings")
        self.assertFalse(self.shown("aside_earlier", "office-aside"))
        self.assertIn("not yet taken up", self.text("aside_earlier", "bell-msg"))
        self.assertEqual(self.text("aside_none", "next-prompt"), "Is watering still first?")
        self.assertFalse(self.shown("aside_none", "office-aside"))
        self.assertFalse(self.shown("aside_none", "bell"))

    def test_round_three_b1_an_aside_holds_only_the_day_it_was_set(self):
        for name in ("aside_next_day", "aside_bad_since"):
            self.assertEqual(self.text(name, "next-prompt"), "Water the plants", name)
            self.assertFalse(self.shown(name, "office-aside"), name)
            self.assertNotIn("set aside", self.text(name, "bell-msg"), name)
        self.assertEqual(self.text("aside_last_bell", "next-prompt"), "Is watering still first?")
        self.assertTrue(self.shown("aside_last_bell", "office-aside"))
        self.assertEqual(self.text("aside_last_bell_next_day", "next-prompt"),
                         "Cover the seedlings")
        self.assertFalse(self.shown("aside_last_bell_next_day", "office-aside"))

    def test_a_pending_action_put_before_the_bell_holds_the_card(self):
        self.assertEqual(self.text("held", "next-prompt"), "Is watering still first?")
        self.assertEqual(self.text("held", "next-kind"), "question")
        self.assertTrue(self.shown("held", "office-next"))
        self.assertEqual(self.text("held", "office-next-label"), "After this: the Morning office")
        self.assertEqual(self.text("held", "office-next-items"),
                         "Water the plants · Feed the goldfish · Wind the clock")
        self.assertEqual(self.text("held", "office-next-meta"), "Morning rang 08:00.")
        self.assertTrue(self.shown("held", "bell"))
        self.assertIn("Morning rang at 08:00. Its office follows this action.",
                      self.text("held", "bell-msg"))
        self.assertFalse(self.shown("held", "office-after"))
        self.assertFalse(self.shown("held", "office-aside"))
        self.assertFalse(self.shown("held", "office-tell"))
        self.assertTrue(self.shown("held", "next-deferred"))
        self.assertIn("Wind the clock", self.text("held", "panel-bell"))

    def test_a_pending_action_resolved_or_put_after_the_bell_gives_way_to_the_office(self):
        for name in ("held_resolved", "held_after", "held_taken", "held_at_bell", "held_bad_put",
                     "held_question_asks_nothing", "after_zoned"):
            self.assertEqual(self.text(name, "next-kind"), "office", name)
            self.assertFalse(self.shown(name, "office-next"), name)
            self.assertTrue(self.shown(name, "office-after"), name)
            self.assertNotIn("follows this action", self.text(name, "bell-msg"), name)
        self.assertEqual(self.text("held_resolved", "next-prompt"), "Water the plants")
        self.assertEqual(self.text("held_after", "next-prompt"), "Water the plants")
        self.assertEqual(self.text("held_taken", "next-prompt"), "Feed the goldfish")
        for name in ("held_at_bell", "held_bad_put", "held_question_asks_nothing", "after_zoned"):
            self.assertEqual(self.text(name, "next-prompt"), "Water the plants", name)

    def test_a_pending_action_restated_resolved_too_early_or_from_yesterday_still_holds(self):
        for name in ("held_rewritten", "held_res_before", "held_yesterday", "held_zoned"):
            self.assertNotEqual(self.text(name, "next-kind"), "office", name)
            self.assertTrue(self.shown(name, "office-next"), name)
            self.assertEqual(self.text(name, "office-next-label"),
                             "After this: the Morning office", name)
        self.assertEqual(self.text("held_rewritten", "next-prompt"),
                         "Is watering the plants still first, put plainly?")

    def test_the_panel_and_the_notice_read_the_carried_bells(self):
        for name in ("held_two", "held_two_resolved_noon_done", "held_two_noon_done"):
            panel = self.text(name, "panel-bell")
            self.assertIn("Morning · rang 08:00", panel, name)
            self.assertIn("Noon · rang 12:00", panel, name)
            self.assertLess(panel.index("Morning"), panel.index("Noon"), name)
            self.assertIn("Water the plants", panel, name)
            self.assertNotIn("The office is complete.", panel, name)
        self.assertIn("Fold the post", self.text("held_two", "panel-bell"))
        self.assertNotIn("Fold the post", self.text("held_two_noon_done", "panel-bell"))
        msg = self.text("held_two_resolved_noon_done", "bell-msg")
        self.assertEqual(msg, "Noon rang at 12:00. 3 of 4 office items left. "
                              "Counted over the Morning and Noon offices.")
        self.assertEqual(self.text("held_two_resolved_noon_done", "next-prompt"), "Water the plants")
        # resolved with nothing left of Noon's: the latest bell alone is not named
        self.assertEqual(self.text("held_two_resolved", "bell-msg"),
                         "Noon rang at 12:00. The office is not yet taken up. "
                         "Counted over the Morning and Noon offices.")
        # a carry of the latest bell alone reads as before
        self.assertEqual(self.text("held_resolved", "bell-msg"),
                         "Morning rang at 08:00. Its office is not yet taken up.")

    def test_a_hold_resumes_once_a_taken_item_is_done(self):
        self.assertEqual(self.text("held_taken_done", "next-prompt"), "Is watering still first?")
        self.assertEqual(self.text("held_taken_done", "office-next-items"),
                         "Water the plants · Wind the clock")

    def test_a_second_bell_during_a_hold_keeps_the_first_bell_s_office(self):
        self.assertEqual(self.text("held_two", "next-prompt"), "Is watering still first?")
        self.assertEqual(self.text("held_two", "office-next-label"),
                         "After this: the Morning and Noon offices")
        self.assertEqual(self.text("held_two", "office-next-items"),
                         "Water the plants · Feed the goldfish · Wind the clock · Fold the post")
        self.assertEqual(self.text("held_two", "office-next-meta"),
                         "Morning rang 08:00 · Noon rang 12:00.")
        self.assertIn("Noon rang at 12:00. The Morning and Noon offices follow this action.",
                      self.text("held_two", "bell-msg"))
        # once resolved, the first bell's office first, the second's after it
        self.assertEqual(self.text("held_two_resolved", "next-prompt"), "Water the plants")
        self.assertEqual(self.text("held_two_resolved", "next-line"), "Morning office, rang 08:00")
        self.assertEqual(self.text("held_two_resolved", "office-then"),
                         "Then: Feed the goldfish · Wind the clock · Fold the post")
        # the later bell's office done, the earlier still follows the pending action
        self.assertEqual(self.text("held_two_noon_done", "office-next-label"),
                         "After this: the Morning office")
        self.assertIn("The Morning office follows this action.",
                      self.text("held_two_noon_done", "bell-msg"))

    def test_a_deferral_is_unchanged_by_a_pending_action(self):
        self.assertEqual(self.text("held_aside", "next-prompt"), "Is watering still first?")
        self.assertTrue(self.shown("held_aside", "office-aside"))
        self.assertFalse(self.shown("held_aside", "office-next"))
        self.assertEqual(self.text("held_aside", "office-aside-items"),
                         "Wind the clock (under way) · Feed the goldfish")
        self.assertIn("set aside for now", self.text("held_aside", "bell-msg"))

    def test_a_placeholder_that_asks_nothing_never_holds_the_card(self):
        self.assertEqual(self.text("held_placeholder", "next-prompt"), "Water the plants")
        self.assertEqual(self.text("held_placeholder", "next-kind"), "office")
        self.assertFalse(self.shown("held_placeholder", "office-next"))
        self.assertEqual(self.text("held_placeholder", "office-after-prompt"),
                         "A helper is at work.")

    def test_round_three_the_calendar_on_the_timeline(self):
        tl = self.text("agenda", "panel-list")
        self.assertIn("until 10:00", tl)
        self.assertIn("An example visit", tl)
        self.assertIn("An example near", tl)
        self.assertIn("All day", tl)
        self.assertIn("An example fair", tl)
        # ended, and beyond the forty-eight hours
        self.assertNotIn("An example ended", tl)
        self.assertNotIn("An example far", tl)
        # four bells in the window, the first alone tagged as the next
        self.assertEqual(tl.count("Next bell"), 1)
        self.assertEqual(tl.count("Bell"), 3)
        self.assertLess(tl.index("Next bell"), tl.index("Tomorrow"))
        # a later bell's office items are never listed
        self.assertNotIn("Cover the seedlings", tl)
        self.assertEqual(self.text("agenda", "panel-cal"), "Calendar read today at 08:50.")

    def test_round_three_the_office_complete_and_the_session_s_items(self):
        bell = self.text("agenda", "panel-bell")
        self.assertIn("The office is complete.", bell)
        self.assertIn("Copy the list · run by the session, done", bell)
        self.assertNotIn("MEASURED-2-L", self.res["agenda"]["all"])
        self.assertNotIn("water", self.res["agenda"]["all"].lower())
        self.assertFalse(self.shown("agenda", "bell"))
        self.assertIn("Copy the list · run by the session, overruled",
                      self.text("session_overruled", "panel-bell"))
        self.assertEqual(self.text("session_overruled", "next-prompt"), "Water the plants")

    def test_round_three_a_recommendation_on_a_review_and_never_on_a_question(self):
        self.assertTrue(self.shown("agenda", "next-rec"))
        self.assertTrue(self.shown("agenda", "next-rec-label"))
        self.assertEqual(self.text("agenda", "next-rec"),
                         "Keep the shorter wording.It reads plainer.")
        for name, out in self.res.items():
            self.assertNotIn("REC-ON-A-QUESTION", out["all"], name)
        self.assertFalse(self.shown("quiet", "next-rec"))


if __name__ == "__main__":
    unittest.main()
