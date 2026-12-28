"""The store's text of the board, the page and the bells (`skills/office-hours/store/board.md`, `page.md`, `bells.md`):
its command lines are taken out of the text and run on a made-up home at `store`, its examples land as they stand, each
refusal stands beside its remedy, and the rules of conduct of today's parts are in it. What holds for every store text is
in test_text_store.py."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

import store_testkit as kit
import test_board_store as boards
import test_text_store as S
from hypo import board
from store import core, hook, project

ROOT = S.ROOT
OH = "skills/office-hours/store/"
BIN = os.path.join(ROOT, "bin", "principal")
TERMINAL = kit.actor("principal")


def text(name):
    with open(os.path.join(ROOT, OH, name + ".md"), encoding="utf-8") as fh:
        return fh.read()


def flat(name):
    return " ".join(text(name).split())


def blocks(name):
    return ["\n".join(b.lines) for b in S.pieces(text(name))[0]]


def examples(name):
    """The JSON examples of a text, a bare SEQ read as 3."""
    return [json.loads(re.sub(r"\bSEQ\b", "3", b)) for b in blocks(name) if b.lstrip().startswith(("{\"", "[", "{\n"))]


def table(name, head):
    """The rows of the table whose head begins with `head`, each its cells."""
    lines = text(name).split("\n")
    at = next(i for i, l in enumerate(lines) if l.startswith("| " + head))
    out = []
    for line in lines[at + 2:]:
        if not line.startswith("|"):
            break
        out.append([c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]])
    return out


def data_sentences(words):
    """The sentences that send the reader to the page's data tool and do not say what of: a document of the projection."""
    flat_ = " ".join(re.sub(r"\n(?=\||#)|\n\s*\n", "\n\n", words).replace("\n\n", " \x00 ").split())
    return [s for p in flat_.split("\x00") for s in re.split(r"(?<=[.:])\s+(?=[A-Z*])", p)
            if "ArtifactData" in s and "of the projection" not in s]


class Rig(unittest.TestCase):
    """A made-up home at `store`, a project with a state directory, and the sitting's scratch; the commands run as
    `principal` itself, in a process of their own, from the lines of the text."""

    def setUp(self):
        self.place = boards.Place(self, "store")
        self.h = self.place.home
        top = tempfile.mkdtemp(prefix="claude-", dir=os.path.realpath("/tmp"))
        self.addCleanup(shutil.rmtree, top, True)
        self.scratch = os.path.join(top, "made-up", "scratchpad")
        os.makedirs(self.scratch)
        self.state = os.path.dirname(self.place.path["p"])

    def file(self, name, data):
        path = os.path.join(self.scratch, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def dir(self, name):
        path = os.path.join(self.scratch, name)
        os.makedirs(path)
        return path

    def line(self, name, begins, **values):
        """Runs the line of `name`.md that begins so, its placeholders filled; (exit, stdout, stderr)."""
        found = [c.text for c in S.commands(OH + name + ".md") if c.text.startswith("principal " + begins)]
        self.assertTrue(found, "%s.md has no line `principal %s`" % (name, begins))
        words = shlex.split(found[0])[1:]
        self.assertEqual(set(values) - set(re.findall(r"\b[A-Z][A-Z0-9]*\b", found[0])), set(), found[0])
        words = [re.sub(r"\b[A-Z][A-Z0-9]*\b", lambda m: values.get(m[0], m[0]), w) for w in words]
        return self.run_(words)

    def run_(self, words):
        got = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "tools", "store", "cli.py")] + words,
                             cwd=self.place.cwd["p"], env=dict(self.place.called(), CLAUDE_CODE_SESSION_ID="s1"),
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        return got.returncode, got.stdout, got.stderr

    def good(self, name, begins, **values):
        code, out, err = self.line(name, begins, **values)
        self.assertEqual(code, 0, (begins, out, err))
        return out

    def refused(self, word, name, begins, **values):
        code, out, err = self.line(name, begins, **values)
        self.assertNotEqual(code, 0, (begins, out))
        self.assertIn(word, out + err)

    def card(self, *words):
        return subprocess.run([sys.executable, "-B", os.path.join(ROOT, "tools", "card.py")] + list(words),
                              capture_output=True, text=True, timeout=60)

    def row(self, name, body, seq=None):
        op = {"op": "row", "table": "page_doc", "key": {"name": name}, "fields": {"body": body}}
        if seq is not None:
            op["if_seq"] = seq
        self.good("page", "write --from", FILE=self.file("ops.json", {"ops": [op]}))


class ThePage(Rig):
    def body(self):
        return next(e for e in examples("page") if "context" in e)

    def op(self):
        return next(e for e in examples("page") if "ops" in e)

    def test_the_refusal_of_a_tool_in_the_data_tool_s_place(self):
        """The text's word is the gate's, and what it says to do is what the gate says."""
        with open(os.path.join(ROOT, "skills", "office-hours", "store", "page.md"), encoding="utf-8") as fh:
            said = " ".join(fh.read().split("## When the projection is refused")[1].split("\n## ")[0].split())
        with tempfile.TemporaryDirectory(prefix="page-text-") as tmp:
            os.makedirs(os.path.join(tmp, ".principal"))
            with open(os.path.join(tmp, ".principal", "notebook.json"), "w", encoding="utf-8") as fh:
                json.dump({"artifact": "made-up"}, fh)
            got = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "hooks", "docs-write-gate.py")], cwd=tmp,
                                 input=json.dumps({"tool_name": "mcp__claude-artifacts__db_write", "tool_input": {}, "cwd": tmp}),
                                 env=dict(self.place.env, CLAUDE_PROJECT_DIR=tmp), capture_output=True, text=True, timeout=60)
        why = json.loads(got.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("**`%s`**" % why.split(":")[0], said)
        for words in ("`claude-artifacts` tool in place of `ArtifactData`", "othing was sent"):
            self.assertIn(words, said)
            self.assertIn(words, why)
        self.assertIn("Where it has not, the sitting stops here", said)
        self.assertIn("where this session does not have it, stop", why)

    def test_the_three_acts_in_their_order(self):
        said, at = flat("page"), -1
        for words in ("By three acts, in this order, and by no other.", "**1. The row.**", "principal rows page current",
                      "card.py check BODY --stamp", "principal write --from FILE", "**2. The projection.**",
                      "principal project ordo DIR", "**3. The sending.**", "one `batch` with `ArtifactData`"):
            self.assertGreater(said.find(words), at, words)
            at = said.index(words)

    def test_the_example_lands_and_the_files_are_the_rows(self):
        op = self.op()
        self.row("current", {"updated": "2030-01-02T03:00:00Z"})
        shown = json.loads(self.good("page", "rows page current"))["row"]
        self.assertEqual(shown["body"], {"updated": "2030-01-02T03:00:00Z"})
        op["ops"][0]["if_seq"] = shown["seq"] - 1
        self.refused("STALE", "page", "write --from", FILE=self.file("op.json", op))
        self.run_(["withdraw", self.stale(), "--from", self.file("why", "made anew")])
        op["ops"][0]["if_seq"] = shown["seq"]
        self.good("page", "write --from", FILE=self.file("op.json", op))
        body = op["ops"][0]["fields"]["body"]
        self.assertEqual(json.loads(self.good("page", "rows page current"))["row"]["body"], body)
        rule = next(e for e in examples("bells") if "bells" in e)
        marks = next(e for e in examples("bells") if "water_used" in e)
        agenda = next(e for e in examples("bells") if "events" in e)
        for name, got in (("rule", rule), ("ticks-2030-01-02", marks), ("agenda", agenda)):
            self.row(name, got)
        self.assertEqual(len(json.loads(self.good("page", "rows page"))["rows"]), 4)
        now, d = self.dir("now"), self.dir("d1")
        out = json.loads(self.good("page", "project ordo DIR --page-now", DIR=d, DIR2=now))
        want = {"ordo/current.json": body, "ordo/rule.json": rule, "ordo/ticks-2030-01-02.json": marks,
                "ordo/agenda.json": agenda}
        self.assertEqual(out["files"], sorted(want))
        for rel, row in want.items():
            with open(os.path.join(d, rel), encoding="utf-8") as fh:
                got = json.load(fh)
            self.assertIn("_projection", got)
            got.pop("_projection")
            if rel == "ordo/current.json":
                self.assertEqual(got.pop("queue"), [])
            self.assertEqual(got, row, rel)
        # from then on the short line does, in a new directory
        self.good("page", "project ordo DIR", DIR=self.dir("d2"))
        held = self.card("holds", d + "/ordo/current.json", "--rule", d + "/ordo/rule.json")
        self.assertEqual(held.returncode, 0, held.stderr)
        self.assertIn("holds through the next bell: ", held.stdout)

    def stale(self):
        c = json.loads(self.run_(["failed", "--all"])[1])
        return next(r["id"] for r in c["lines"] if r.get("state") == "stale")

    def test_a_body_with_a_projection_s_stamp_is_refused_as_the_text_says(self):
        self.row("current", {"updated": "2030-01-02T03:00:00Z", "_projection": {}})
        self.refused("_projection", "page", "project ordo DIR --page-now", DIR=self.dir("d"), DIR2=self.dir("now"))
        self.assertIn("It holds no `_projection`, which the projection alone writes", flat("page"))

    def test_the_line_that_makes_the_op_makes_the_example(self):
        jq = next(b for b in blocks("page") if b.startswith("jq "))
        op = self.op()
        body = self.file("body.json", op["ops"][0]["fields"]["body"])
        if shutil.which("jq") is None:
            self.skipTest("jq is not installed")
        made = os.path.join(self.scratch, "made.json")
        for a, b in (("BODY", body), ("SEQ", "3"), ("OPS", made)):
            jq = re.sub(r"\b%s\b" % a, b, jq)
        subprocess.run(["sh", "-c", jq], check=True, timeout=60)
        with open(made, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), op)

    def test_the_example_passes_the_check_and_is_stamped(self):
        body = json.loads(json.dumps(self.body()).replace("2030-", "2020-"))        # the check reads the clock
        got = self.card("check", self.file("body.json", body))
        self.assertEqual((got.returncode, got.stdout.strip()), (0, "ok"), got.stderr)
        body["updated"] = body["next"]["put_at"] = "now"
        path = self.file("body.json", body)
        self.assertEqual(self.card("check", path, "--stamp").returncode, 0)
        with open(path, encoding="utf-8") as fh:
            stamped = json.load(fh)
        self.assertNotIn("now", (stamped["updated"], stamped["next"]["put_at"]))
        self.assertEqual(stamped["due_by"], body["due_by"])

    def test_a_command_s_output_goes_to_its_file(self):
        self.assertIn("`principal rows page current`, with `> ROW` after it", flat("page"))
        self.assertIn("run with `> FILE` after it", flat("page"))

    def test_an_action_resolved_and_then_cleared(self):
        """The lines the text gives, run: what is new passes the check, the row keeps the rest, then the action goes."""
        if shutil.which("jq") is None:
            self.skipTest("jq is not installed")
        merge, clear = [b for b in blocks("page") if b.startswith("jq ") and "ROW" in b]
        old = json.loads(json.dumps(self.body()).replace("2030-", "2020-"))
        self.row("current", old)
        new = re.search(r"Write `(\{.*?\})` to a file UPDATE", flat("page"))[1]
        new = self.file("update.json", new)
        got = self.card("check", new, "--stamp")
        self.assertEqual(got.returncode, 0, got.stderr)
        held, seq = old, None
        for jq in (merge, clear):
            row = json.loads(self.run_(["rows", "page", "current"])[1])
            made = os.path.join(self.scratch, "made.json")
            for a, b in (("ROW", self.file("row.json", row)), ("UPDATE", new), ("BODY", made)):
                jq = re.sub(r"\b%s\b" % a, b, jq)
            subprocess.run(["sh", "-c", jq], check=True, timeout=60)
            with open(made, encoding="utf-8") as fh:
                body = json.load(fh)
            self.assertEqual({k: v for k, v in body.items() if k not in ("next", "updated")},
                             {k: v for k, v in held.items() if k not in ("next", "updated")})
            if jq.startswith("jq -s"):
                self.assertEqual({k: v for k, v in body["next"].items() if k != "resolved_at"}, old["next"])
                self.assertEqual(body["next"]["resolved_at"], body["updated"])
            seq = row["row"]["seq"]
            self.row("current", body, seq)
        self.assertEqual(set(body["next"]), {"put_at", "resolved_at"})

    def test_each_refusal_beside_its_remedy(self):
        said = {r[0].strip("`"): r[1] for r in table("page", "the word | do")}
        for word, remedy in (("page-now-needed", "`--page-now`"), ("page-now-old", "into a new DIR2"),
                             ("page-moved", "Send nothing"), ("lines-unsound", "principal ops lines check")):
            self.assertIn(remedy, said[word])
        self.row("rule", {"bells": []})
        self.refused("page-now-needed", "page", "project ordo DIR", DIR=self.dir("d1"))
        now = self.dir("now")
        os.makedirs(os.path.join(now, "ordo"))
        extra = os.path.join(now, "ordo", "current.json")
        with open(extra, "w") as fh:
            fh.write("{}")
        self.refused("page-moved", "page", "project ordo DIR --page-now", DIR=self.dir("d2"), DIR2=now)
        os.utime(extra, (time.time() - 1000,) * 2)
        self.refused("page-now-old", "page", "project ordo DIR --page-now", DIR=self.dir("d3"), DIR2=now)
        self.good("page", "project ordo DIR --page-now", DIR=self.dir("d4"), DIR2=self.dir("none"))
        core.attempt("import", kit.IMPORTER, b"{}", lambda t: t.put(
            "line", {"owner": core.DEFAULT_OWNER, "id": "L-odd"}, {"state": "open", "body": '{"id": "other"}', "seq": t.seq}),
            home=self.h)
        self.refused("lines-unsound", "page", "project ordo DIR", DIR=self.dir("d5"))
        self.assertNotEqual(self.line("page", "ops lines check")[0], 0)

    def test_the_batch_as_the_text_gives_it_is_what_the_hook_acks(self):
        said = flat("page")
        for words in ("`writes` one entry for each file of the projection: `op` `set`, `collection` and `doc_id` from the "
                      "file's path, `file_path` the file in DIR, and `if_version` the version just read on every document "
                      "that exists", "At most 50 entries and 1 MiB in all, each document once; more is two batches",
                      "Where a pin fails, nothing was written: read the versions again and send again",
                      "after 120 seconds, the page is behind: project again into a new DIR and send that"):
            self.assertIn(words, said)
        call = {"tool_input": {"action": "batch", "writes": [
            {"op": "set", "collection": "ordo", "doc_id": "current", "file_path": "DIR/ordo/current.json", "if_version": 3},
            {"op": "set", "collection": "lines", "doc_id": "L-a", "file_path": "DIR/lines/L-a.json"}]}, "tool_response": {}}
        self.assertEqual(hook._acked_names(call), ["ordo/current", "lines/L-a"])
        from store import view
        self.assertEqual(view.PAGE_LATE_S, 120)
        self.assertEqual(project.PAGE_NOW_S, 15 * 60)

    def test_the_data_tool_only_of_the_projection(self):
        for name in ("page", "bells", "board"):
            self.assertEqual(data_sentences(text(name)), [], name)
        self.assertTrue(data_sentences("Send the body with `ArtifactData`. It is of the projection."))

    def test_the_exploring_page(self):
        said = {r[0].strip("`"): r[1] for r in table("page", "the word | do")}
        rows, at = text("page").split("## The exploring page")[1], None
        for word in ("access-unread", "access-unreadable", "access-no-word", "access-word-unreadable"):
            at = next((l for l in rows.split("\n") if l.startswith("| `%s` |" % word)), None)
            self.assertTrue(at, word)
        self.assertNotIn("access-unread", said)                         # its table is under its own head
        self.assertIn("owner, in the terminal: `principal page-word give ADDRESS`", rows)
        d, page = self.dir("d"), "https://example.invalid/a-page"
        code, out, err = self.run_(["project", "explore", d])
        self.assertIn("access-unread", out + err)
        self.refused("access-unreadable", "page", "project explore", DIR=d, FILE=self.file("a", "see " + page))
        address = self.file("a", page + "\n")
        self.refused("access-no-word", "page", "project explore", DIR=d, FILE=address)
        project.page_word(TERMINAL, "give", page, home=self.h)
        self.assertIn("on the user's word", self.good("page", "project explore", DIR=d, FILE=address))
        self.assertEqual(os.listdir(d), ["explore.json"])

    def test_who_may_open_the_page_is_the_user_s_word(self):
        """No document is set, read or deleted to test it, and no reading of it is claimed."""
        said = flat("page")
        for gone in ("probe", "as_level", "owner-only rule holds"):
            self.assertNotIn(gone, said)
        part = text("page").split("## Before the first write of a sitting")[1].split("\n## ")[0]
        self.assertNotIn("ArtifactData", part)
        flat_ = " ".join(part.split())
        for words in ("rests on the user's word", "so nothing is read, set or deleted on it as a test, and the session never says "
                      "that it has read who can", "owner, in the terminal: `principal page-word give ADDRESS`"):
            self.assertIn(words, flat_)
        got = project.page_word(TERMINAL, "give", "https://example.invalid/the-page", home=self.h)
        self.assertEqual((got["ok"], got["already"]), (True, False))
        code, out, err = self.run_(["page-word", "give", "https://example.invalid/the-page"])
        self.assertNotEqual(code, 0, out)

    def test_every_file_of_the_page_s_data_is_under_the_speaker_s_directory(self):
        """Where the gate lets the confined session send from, and nowhere else: each DIR the text makes stands there."""
        said = flat("page")
        for words in ("a new, empty directory DIR under `$SCRATCH/speaker/`", "`out_dir` a directory of `$SCRATCH/speaker/` that is "
                      "not DIR", "`out_dir` a new directory DIR2 of `$SCRATCH/speaker/`", "to a file of `$SCRATCH/speaker/` with the "
                      "Write tool, make a new directory DIR there"):
            self.assertIn(words, said)
        self.assertNotRegex(said, r"\$SCRATCH(?!/speaker/)")

    def test_the_line_shown_is_set_to_put(self):
        self.assertIn("the line it shows is set to `put`, as `open-lines.md` gives it under **A field no act writes**", flat("page"))
        self.assertIn("\n## A field no act writes\n", text("open-lines"))
        self.assertIn('{"state": "put"}', text("open-lines"))

    def test_what_the_page_part_keeps(self):
        said = flat("page")
        for words in ("Anything that needs the user's attention is presented here, in the next action, the action context or its "
                      "log, and the session's printed text, a log of operations only, never repeats it (rule 10).",
                      "Its address is the `page` key of `.principal/notebook.json`.",
                      "No document of the page is written by hand, not one field and not in a fault of the store",
                      "the session says so and says the thing itself, since the page cannot carry it (rule 10)",
                      "a question, or a review that states or changes a principle, never carries one",
                      "`prediction` never holds the prediction of the action now put, which stays sealed until its answer is in",
                      "keeps its `put_at` as it stands", "There is no checklist",
                      "owner, in the terminal: `principal rows round --line LINE`, then `principal rows round rN --line LINE`",
                      "it is never left standing in the past", "is given to the user as it stands"):
            self.assertIn(words, said)

    def test_the_order_is_computed_and_not_written(self):
        for lid, title in (("L-post", "Line: the post"), ("L-tea", "Line: tea")):
            line = {"id": lid, "title": title, "kind": "work", "state": "open", "opened_at": "2030-01-01T03:00:00Z"}
            core.attempt("write", kit.actor("sitting"), b"{}", lambda t, line=line: t.put(
                "line", {"owner": core.DEFAULT_OWNER, "id": line["id"]},
                {"state": "open", "body": json.dumps(line), "seq": t.seq}), home=self.h)
        out = self.good("page", "ops lines order", T="2030-01-02T03:04:05Z")
        self.assertEqual([q["title"] for q in json.loads(out)["queue"]], ["Line: the post", "Line: tea"])
        self.good("page", "write --from", FILE=self.file("order.json", out))
        self.row("current", {"queue": [{"kind": "work", "title": "A made-up other"}], "updated": "2030-01-02T03:00:00Z"})
        d = self.dir("d")
        now = self.dir("now")
        self.good("page", "project ordo DIR --page-now", DIR=d, DIR2=now)
        with open(os.path.join(d, "ordo", "current.json"), encoding="utf-8") as fh:
            self.assertEqual([q["title"] for q in json.load(fh)["queue"]], ["Line: the post", "Line: tea"])
        self.assertIn("it is not written on the page: a `queue` in the row's body is passed over", flat("page"))


class TheBoard(Rig):
    LEASE = r"^token (\w+)$"

    def test_the_kinds_are_those_that_are_left(self):
        rows = {r[0].strip("`"): r for r in table("board", "job | tier")}
        self.assertFalse(set(rows) & (set(board.RETIRED) - {"fetch"}))
        self.assertFalse(set(rows) - set(board.KINDS))
        self.assertEqual({k: r[2].strip("`") for k, r in rows.items() if k != "observe"}, {
            "record": "recorder", "review": "reviewer", "check": "checker", "compare": "comparer", "place": "ai-recorder",
            "fetch": "fetcher"})
        self.assertTrue(all(r[1].strip("`") in board.TIERS for r in rows.values()))
        for p in board.FETCH_PURPOSES:
            self.assertIn("`%s`" % p, rows["fetch"][3])

    def test_a_round_on_the_board(self):
        jobs = next(e for e in examples("board") if isinstance(e, list))
        self.good("board", "board init", ADDRESS="made-up-p")
        self.good("board", "board add --jobs", FILE=self.file("jobs.json", jobs))
        rec, rev = jobs[0]["id"], jobs[1]["id"]
        self.assertIn(rec, self.good("board", "board next"))
        self.assertIn(rec, self.good("board", "board show", ID=rec))
        for begins in ("board status", "board verify"):
            self.good("board", begins)
        out = self.good("board", "board lease take", SITTING="s7")
        self.assertRegex(out.strip().split("\n")[-1], self.LEASE)           # on its last line, as the text says
        token = re.search(self.LEASE, out.strip(), re.M)[1]
        code, _, err = self.run_(["board", "lease", "take", "--by", "s7", "--for", "coordinator"])
        self.assertEqual(code, 1, err)
        mark = ["--by", "coordinator", "--lease", token]
        self.assertEqual(self.run_(["board", "claim", rec] + mark)[0], 0)
        reply = self.file("result.json", {"reply": "/scratch/s7/reply", "fingerprint": "ab" * 32})
        self.assertEqual(self.run_(["board", "done", rec, "--result", reply] + mark)[0], 0)
        self.assertEqual(self.run_(["board", "claim", rev] + mark)[0], 1)   # the pair: never under the same lease
        self.good("board", "board lease drop", SITTING="s7")
        self.good("board", "board wait", ID=rev)
        self.good("board", "board resume", ID=rev)
        self.good("board", "board claim", ID=rev, SITTING="s7")
        self.assertEqual(self.run_(["board", "fail", rev, "--by", "s7", "--reason", "error"])[0], 0)
        self.good("board", "board retry", ID=rev)
        self.good("board", "board release --older-than", SECONDS="3600")
        self.good("board", "board fail", ID=rev, SITTING="s7")
        self.refused("REFUSED", "board", "board retry", ID=rev)
        seen = dict(jobs[0], id="s7-b2-r1-observe", batch="b2", kind="observe", inputs={"subject": "a-tab"})
        self.good("board", "board add --jobs", FILE=self.file("jobs.json", [seen]))
        self.good("board", "board claim", ID=seen["id"], SITTING="s7")
        self.good("board", "board done", ID=seen["id"], SITTING="s7", FILE=self.file("r.json", {"recorded": "a-note"}))

    def test_a_retired_kind_is_refused_by_the_word_and_a_fetch_needs_its_purpose(self):
        self.good("board", "board init", ADDRESS="made-up-p")
        job = {"id": "s7-b1-r1-seal", "sitting": "s7", "batch": "b1", "row": "r1", "kind": "seal", "tier": "full",
               "waits_on": [], "inputs": {}}
        self.refused("retired-kind: seal, use principal seal-turn", "board", "board add", FILE=self.file("j.json", [job]))
        job.update(id="s7-b1-r1-fetch", kind="fetch", tier="small", inputs={"notebook": "a-notebook", "tabs": "/scratch/tabs"})
        self.refused("retired-kind: fetch", "board", "board add", FILE=self.file("j.json", [job]))
        for purpose in board.FETCH_PURPOSES:
            job["inputs"]["purpose"] = purpose
            job.update(row="r" + purpose, id="s7-b1-r%s-fetch" % purpose)
            self.good("board", "board add", FILE=self.file("j.json", [job]))
        self.assertIn("`retired-kind: K, use principal ...`, no such job is added or claimed any more: do the act by the command "
                      "the refusal names", flat("board"))

    def test_the_line_of_every_launch(self):
        said = text("board")
        part = said.split("## The line every launch begins with")[1].split("\n## ")[0]
        self.assertEqual(blocks("board").count(S.JOB_LINE), 1)
        self.assertIn("```\n%s\n```" % S.JOB_LINE, part)
        words = " ".join(part.split())
        for w in ("Every launch, of the coordinator by the speaker and of any helper by the coordinator, begins with this line, "
                  "first, alone on its line, letter for letter", "The coordinator puts it on each helper's launch in its turn.",
                  "Where `principal health` says `files` or `moving` in its word `branch`, nobody writes it.",
                  "Where a helper hands back `record-files`, the job is failed: tell the user, and do not go round it"):
            self.assertIn(w, words)
        start = said.index("start the coordinator with the Agent tool")
        self.assertIn("its launch the line of **The line every launch begins with**", " ".join(said[start:start + 400].split()))

    def test_what_the_board_part_keeps(self):
        said = flat("board")
        for words in ("A refusal is read and the board read again, never forced.", "in the foreground",
                      "one helper at a time and at most five", "retrying nothing",
                      "never spans a `record` and the `review` of the same row", "never trusts the report over it",
                      "none of its jobs is ever run or retried", "only at the user's word run",
                      "holds addresses, counts and fingerprints and never words",
                      "It is run only when every job it would catch has a claimant read as gone; otherwise wait."):
            self.assertIn(words, said)
        self.assertIn("a file of `place` and `unplace` ops and no other", said)
        part = said[said.index("Each line of a `tabs` file"):said.index("A fetch is for those two purposes alone")]
        self.assertIn("is one tab's node id and nothing more, no name and no form, for either purpose: ``` NODE ```", part)
        self.assertIn("the coordinator alone writes it out", part)
        self.assertNotIn("engine", said)                       # the form is the coordinator's, and stands there alone
        self.assertNotIn("board.py", said)
        for gone in ("filtered", "reconcile", "import-fetcher", "clean-reader", "question-reader"):
            self.assertNotIn(gone, said)


class TheBells(Rig):
    def test_each_shape_of_an_act_is_taken_once(self):
        acts = [e for e in examples("bells") if "artifact_id" in e]
        self.assertEqual({a["kind"] for a in acts}, set(project.INBOX_BODY))
        for act in acts:
            path = self.file("act.json", act)
            self.assertEqual(json.loads(self.good("bells", "inbox add", FILE=path))["artifact_id"], act["artifact_id"])
            self.refused("is already in the inbox", "bells", "inbox add", FILE=path)
        said = flat("bells")
        self.assertIn("`is already in the inbox`, and the act was taken", said)
        self.assertIn("no sentence of the user's", said)
        self.assertIn("No string is longer than %d characters but a tick's `key`, which may have %d: the key of every mark "
                      "fits, and is given as it stands." % (project.MAX_STR, project.MAX_KEY), said)
        self.assertNotIn("the mark is written without the act", said)
        tick = next(a for a in acts if a["kind"] == "tick")
        long = dict(tick, artifact_id="tick-long", body=dict(tick["body"], key="bell-0800-" + "a" * 60))
        self.good("bells", "inbox add", FILE=self.file("act.json", long))
        for k, v in (("v", "taken 2030-01-02T21:12:00Z"), ("key", "bell-0800-" + "a" * 71)):
            wrong = dict(tick, artifact_id="tick-x", body=dict(tick["body"], **{k: v}))
            self.refused("the inbox takes acts, never words", "bells", "inbox add", FILE=self.file("act.json", wrong))
        for n, word in enumerate(("done", "taken", "overruled", "notdue", None)):
            act = dict(tick, artifact_id="tick-%d" % n, body=dict(tick["body"], v=word))
            self.good("bells", "inbox add", FILE=self.file("act.json", act))

    def test_an_act_begun_and_ended(self):
        got = json.loads(self.good("bells", "intend --from", FILE=self.file("what", "send the batch point of r1\n")))
        rows = json.loads(self.good("bells", "rows intent"))["rows"]
        self.assertEqual([(r["id"], r["left"]) for r in rows], [(got["id"], False)])
        self.refused("not-left", "bells", "done ID --left", ID=got["id"])
        self.good("bells", "done ID", ID=got["id"])
        self.assertEqual(json.loads(self.good("bells", "rows intent"))["rows"], [])
        self.assertNotEqual(self.line("bells", "intend --from", FILE=self.file("what", "x" * 201))[0], 0)
        core.attempt("intend", kit.actor("sitting", "s0"), b"{}", lambda t: t.put(
            "intent", {"id": "i0123456789ab"}, {"session": "s0", "what": "a made-up act", "seq": t.seq}), home=self.h)
        self.assertTrue(json.loads(self.good("bells", "rows intent"))["rows"][0]["left"])
        self.refused("intent-live", "bells", "done ID --left", ID="i0123456789ab")
        said = flat("bells")
        for words in ("The user is asked what became of it", "`intent-live`: that session wrote or called within the last hours "
                      "and may still run: leave it", "`not-left`: it is this session's own: `principal done ID`"):
            self.assertIn(words, said)

    def test_the_rows_and_the_timed_jobs(self):
        rule = next(e for e in examples("bells") if "bells" in e)
        self.refused("no such row for this kind", "bells", "rows page ticks-DAY", DAY="2030-01-02")
        self.row("rule", rule)
        self.assertEqual(json.loads(self.good("bells", "rows page rule"))["row"]["body"], rule)
        out = self.good("bells", "inhand timed --plan", FILE=self.file("rule.json", dict(rule, _projection={})))
        self.assertIn("evening-seal\t23 20 * * ", out)                   # thirty-seven minutes before nine
        self.assertIn("bell-check\t7 8 * * ", out)                       # seven after eight
        self.assertEqual(self.line("bells", "inhand holds", STATE=self.state)[1].strip(),
                         "no: the timed jobs are held by session -")
        self.good("bells", "inhand job STATE evening-seal", STATE=self.state, T="2030-01-02T20:47:00")
        self.assertEqual(self.line("bells", "inhand holds", STATE=self.state)[1].strip(), "yes")
        self.good("bells", "inhand job STATE bell-check", STATE=self.state, T="2030-01-02T21:07:00")
        self.assertNotEqual(self.line("bells", "inhand job STATE evening-seal", STATE=self.state, T="2030-01-02T21:07:00")[0], 0)
        self.assertIn("evening-seal", self.good("bells", "inhand list", STATE=self.state))

    def test_what_the_bells_part_keeps(self):
        said = flat("bells")
        for words in ("written only at the user's word, and never into a repository, a job, the board or anything published",
                      "It is the user's private data like the Rule.", "The page has no input",
                      "is not put again", "lets none lapse without that word",
                      "The speaker never puts the office in place of a pending action on its own.",
                      "writes `office_deferred` in `current`, only at the user's word",
                      "It is not shown while the office is open",
                      "Whether a hold lapses when no sitting is open is an open line for the user.",
                      "the user never reports it"):
            self.assertIn(words, said)


class TheThree(unittest.TestCase):
    def test_the_user_is_named_the_user(self):
        for name in ("board", "page", "bells"):
            bare = re.sub(r"`[^`]*`", " ", re.sub(r"```.*?```", " ", text(name), flags=re.S))
            self.assertNotRegex(bare, r"\bprincipal\b", name)
            self.assertNotRegex(bare, r"(?i)\b(?:he|she|his|hers?|him)\b", name)

    def test_no_file_of_the_old_record(self):
        for name in ("board", "page", "bells"):
            for gone in ("line doc", "inhand.py", "BOARD-RESTORED", "$STATE/board.json", "out_dir` set to", "lead.json"):
                self.assertNotIn(gone, text(name), name)


if __name__ == "__main__":
    unittest.main()
