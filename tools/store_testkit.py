"""Shared test helpers of the store's wave 2 (CONTRACT "Stubbing"). Made-up data only; temporary homes only.

Stub: subprocess.run's signature, as test_clean_turn.Harness (that module is not imported): `auth status` gives a
made-up email, each run an init event and a result of one turn whose text is the next answer (or a callable of
system and stdin); `.prompts` keeps (system, stdin). A bin/principal subprocess never has a stub: the test marker,
set here at import and in every environment `call` builds, keeps it from the real program."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import clean_turn  # noqa: E402
from hypo import record  # noqa: E402  (loaded before any test names a home)
from store import core, journal  # noqa: E402
from store.roles import Actor  # noqa: E402

EMAIL = "nobody.here@example.invalid"
OTHER_KEYS = {"unrelated_one": {"kept": True}, "unrelated_two": "left alone"}
GONE = object()
os.environ[clean_turn.NO_REAL] = "1"


class Done:
    def __init__(self, returncode, stdout):
        self.returncode, self.stdout, self.stderr = returncode, stdout, ""


class Stub:
    """A clean process, mocked. answers: texts or callables (system, stdin) -> text, one per run (the last repeats).
    model: the init event's model. turns, init, inits, email, returncode: to make a run unclean or failed."""

    def __init__(self, answers=("A made-up answer.",), model="stub-model", turns=1, init=None, inits=1,
                 email=EMAIL, returncode=0):
        self.answers = list(answers)
        self.model, self.turns, self.init, self.inits = model, turns, init or {}, inits
        self.email, self.returncode = email, returncode
        self.prompts: list = []
        self.calls: list = []

    def __call__(self, cmd, **kw):
        if cmd[1:3] == ["auth", "status"]:
            self.calls.append(("auth", cmd))
            return Done(0, json.dumps({"email": self.email}) if self.email else "{}")
        cwd = kw["cwd"]
        with open(cmd[cmd.index("--system-prompt-file") + 1], encoding="utf-8") as fh:
            system = fh.read()
        stdin = kw.get("input") or ""
        self.prompts.append((system, stdin))
        self.calls.append(("run", cmd))
        init = {"type": "system", "subtype": "init", "cwd": cwd, "original_cwd": cwd, "session_id": "s-stub",
                "tools": [], "mcp_servers": [], "slash_commands": [], "skills": [], "additional_directories": [],
                "output_style": "default", "agents": ["Explore"],
                "plugins": [{"name": "x", "path": "builtin", "source": "x@builtin"}],
                "claude_code_version": "9.9.9", "model": self.model}
        init.update(self.init)
        for k in [k for k, v in init.items() if v is GONE]:
            del init[k]
        text = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if callable(text):
            text = text(system, stdin)
        result = {"type": "result", "subtype": "success", "is_error": False, "result": text,
                  "session_id": "s-stub", "total_cost_usd": 0.0, "num_turns": self.turns}
        return Done(self.returncode, "\n".join(json.dumps(e) for e in [init] * self.inits + [result]))

    def runs(self):
        return len(self.prompts)


def home(test) -> str:
    """A temporary PRINCIPAL_HOME, initialised, its state.json holding two unrelated keys besides the store's,
    its record said to be the store (`record.set_made_up`, no transaction). Sets PRINCIPAL_HOME (and drops
    PRINCIPAL_CALL) for the test; both are restored at cleanup."""
    tmp = tempfile.mkdtemp(prefix="principal-kit-")
    test.addCleanup(shutil.rmtree, tmp, True)
    h = os.path.join(tmp, "home")
    saved = {k: os.environ.get(k) for k in ("PRINCIPAL_HOME", "PRINCIPAL_CALL")}

    def restore():
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    test.addCleanup(restore)
    os.environ["PRINCIPAL_HOME"] = h
    os.environ.pop("PRINCIPAL_CALL", None)
    core.init(h)
    core.merge_state(dict(OTHER_KEYS), h)
    record.set_made_up(h, "store")
    return h


def call(h, kind, session="s1", agent_id=None) -> dict:
    """A call record of `kind`; returns an environment naming it (PRINCIPAL_HOME and PRINCIPAL_CALL set)."""
    cid = journal.record_call({"session": session, "kind": kind, "agent_id": agent_id, "tool_use_id": "t",
                               "agent_type": None, "command": "principal"}, home=h)
    env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
    env.update({"PRINCIPAL_HOME": h, "PRINCIPAL_CALL": cid, clean_turn.NO_REAL: "1"})
    return env


def actor(kind, session="s1") -> Actor:
    return Actor(kind=kind, session=session, call=None, agent_id=None, terminal=(kind == "principal"))


IMPORTER = Actor(kind="import", session="kit", call=None, agent_id=None, terminal=False)


def _attempt(h, kind, what, apply):
    return core.attempt(kind, IMPORTER, json.dumps(what, sort_keys=True).encode(), apply, home=h)


def seed(h) -> dict:
    """Made-up rows: user nodes alpha (theses in voice user and assent), beta (draft), gamma (unmarked); a tradition
    node trad; the AI root ai-root with two term children ai-one and ai-two; case c1 joined to alpha; line L1; inbox
    row art-1 (kind verdict, body {question_sha, word: approved}: schema 3 holds acts only). Returns {name: rid} and 'case', 'line', 'inbox'."""
    rids: dict = {}

    def apply(t):
        def node(nid, side, root=0, q=None):
            t.put("node", {"owner": core.DEFAULT_OWNER, "id": nid},
                  {"side": side, "project": "p1", "question": q or f"what is {nid}", "root": root, "seq": t.seq})
            rids[nid] = t.node(core.DEFAULT_OWNER, nid)["rid"]

        def thesis(nid, ord_, title, text, voice, side=None):
            t.put("thesis", {"node": rids[nid], "ord": ord_},
                  {"title": title, "text": text, "voice": voice, "side": side})

        def term(src, dst, kind="term"):
            t.put("edge", {"src": rids[src], "thesis": 0, "kind": kind, "dst": rids[dst], "relation": ""}, {})

        node("alpha", "user", root=1)
        node("beta", "user")
        node("gamma", "user")
        node("trad", "tradition", root=1)
        node("ai-root", "ai", root=1)
        node("ai-one", "ai")
        node("ai-two", "ai")
        thesis("alpha", 0, "alpha holds", "plain made-up words of alpha", "user")
        thesis("alpha", 1, "alpha agreed", "words alpha agreed to", "assent")
        thesis("beta", 0, "beta drafted", "a draft of beta", "draft")
        thesis("gamma", 0, "gamma unmarked", "unmarked words of gamma", "unmarked")
        thesis("trad", 0, "an old reading", "made-up words of an old reading", None)
        thesis("ai-root", 0, "the machine's root", "made-up words of the AI root", "draft")
        thesis("ai-one", 0, "the machine's first", "made-up words of the first AI child", "draft")
        thesis("ai-two", 0, "the machine's second", "made-up words of the second AI child", "draft")
        term("alpha", "beta")
        term("alpha", "gamma")
        term("alpha", "trad", "tradition")
        term("ai-root", "ai-one")
        term("ai-root", "ai-two")
        t.put("case", {"owner": core.DEFAULT_OWNER, "id": "c1"},
              {"situation": "a made-up situation of an errand", "verdict": "go ahead", "reason": "a made-up reason",
               "voice": "user", "state": "open", "seq": t.seq})
        t.put("case_node", {"owner": core.DEFAULT_OWNER, "case": "c1", "node": rids["alpha"]}, {"seq": t.seq})
        t.put("line", {"owner": core.DEFAULT_OWNER, "id": "L1"}, {"state": "open", "body": {}, "seq": t.seq})
        t.put("inbox", {"artifact_id": "art-1"},
              {"kind": "verdict", "body": json.dumps({"question_sha": "0" * 64, "word": "approved"})})

    _attempt(h, "import", {"seed": "kit"}, apply)
    return {**rids, "case": "c1", "line": "L1", "inbox": "art-1"}


VIEW_SESSION = "s-view"
LONG_TEXT = " ".join(["The long letter goes on about the hedge, the gate and the rain."] * 70)   # over 4,000 chars


def _report_text(qsha, question, cls, origin="line", session=VIEW_SESSION, kind="held"):
    d = {"kind": kind, "question_sha": qsha, "class": cls, "origin": origin, "session": session}
    if kind in ("held", "sample"):
        d["question"] = question
    return json.dumps(d, sort_keys=True)


def seed_view(h) -> dict:
    """Made-up rows for the view and the rankings (wave 3). Fourteen user nodes in a three-level tree under u-root
    (gardens, errands, letters; u-long's thesis over 4,000 characters; voices user, assent, draft, unmarked); two
    traditions t-almanac and t-craft joined by tradition edges; three AI nodes a-root, a-one, a-two; open owed rows
    ow-req (requirement) and ow-job (job), a closed one ow-done; reports: three held of session s-view (the oldest,
    report-held-<sha12 of q1>, with the question whole and its class) and one not held (report-sample-...); three
    subjects of s-view with cited and written log rows; one log row whose seal names the unopened seal seal-v1.
    Returns {name: rid} for nodes and subjects (subj-1..3), and names of the rest."""
    import hashlib
    rids: dict = {}
    out: dict = {}

    def apply(t):
        def node(nid, side, q, root=0):
            t.put("node", {"owner": core.DEFAULT_OWNER, "id": nid},
                  {"side": side, "project": "p1", "question": q, "root": root, "seq": t.seq})
            rids[nid] = t.node(core.DEFAULT_OWNER, nid)["rid"]

        def thesis(nid, ord_, title, text, voice, side=None):
            t.put("thesis", {"node": rids[nid], "ord": ord_},
                  {"title": title, "text": text, "voice": voice, "side": side})

        def edge(src, dst, kind="term"):
            t.put("edge", {"src": rids[src], "thesis": 0, "kind": kind, "dst": rids[dst], "relation": ""}, {})

        tree = {
            "u-root": (None, "what makes a quiet week go well"),
            "u-garden": ("u-root", "how is the garden kept"),
            "u-errands": ("u-root", "which errands come first"),
            "u-letters": ("u-root", "which letters are answered"),
            "u-beds": ("u-garden", "when are the beds turned"),
            "u-water": ("u-garden", "how often is the garden watered"),
            "u-compost": ("u-garden", "where does the compost go"),
            "u-seeds": ("u-garden", "which seeds are sown in spring"),
            "u-market": ("u-errands", "which day is market day"),
            "u-post": ("u-errands", "when is the post office visited"),
            "u-repair": ("u-errands", "who mends the bicycle"),
            "u-reply": ("u-letters", "how soon is a letter answered"),
            "u-thanks": ("u-letters", "are thank-you notes written by hand"),
            "u-long": ("u-letters", "what goes into the long letter"),
        }
        voices = ["user", "assent", "draft", "unmarked"]
        for i, (nid, (parent, q)) in enumerate(tree.items()):
            node(nid, "user", q, root=1 if parent is None else 0)
            text = LONG_TEXT if nid == "u-long" else f"made-up words on {nid[2:]}: tidy, slow and kind"
            thesis(nid, 0, f"{nid[2:]} holds", text, voices[i % 4])
            if parent:
                edge(parent, nid)
        thesis("u-water", 1, "an AI reading", "an AI-side reading of watering", "draft", side="ai")
        node("t-almanac", "tradition", "what the old almanac says", root=1)
        node("t-craft", "tradition", "what the garden craft teaches")
        thesis("t-almanac", 0, "almanac", "sow after the last frost", None)
        thesis("t-craft", 0, "craft", "turn the soil before rain", None)
        edge("t-almanac", "t-craft", "tradition")
        edge("u-garden", "t-almanac", "tradition")
        edge("u-beds", "t-craft", "tradition")
        node("a-root", "ai", "the machine's own garden of questions", root=1)
        node("a-one", "ai", "the machine's first question")
        node("a-two", "ai", "the machine's second question")
        for nid in ("a-root", "a-one", "a-two"):
            thesis(nid, 0, f"{nid} holds", f"made-up AI words of {nid}", "draft")
        edge("a-root", "a-one")
        edge("a-root", "a-two")
        # owed: open requirement and job, one closed
        t.put("owed", {"id": "ow-req"}, {"kind": "requirement", "text": "a made-up requirement on letters",
                                         "opened": "2026-01-01T00:00:00Z"})
        t.put("owed", {"id": "ow-job"}, {"kind": "job", "text": "a made-up job: weed the beds",
                                         "opened": "2026-01-01T00:01:00Z"})
        t.put("owed", {"id": "ow-done"}, {"kind": "correction", "text": "a made-up correction, settled",
                                          "opened": "2026-01-01T00:02:00Z", "closed": "2026-01-02T00:00:00Z",
                                          "closed_to": "u-reply"})
        reps = []
        for i, (q, cls, kind) in enumerate([("Is the gate left open at night?", "household", "held"),
                                            ("Does the market sell seeds?", "household", "held"),
                                            ("Is the bicycle mended on Sundays?", "dates", "held"),
                                            ("Are letters answered in ink?", "dates", "sample")]):
            qsha = hashlib.sha256(q.encode()).hexdigest()
            rid_ = f"report-{kind}-{qsha[:12]}"
            t.put("verdict", {"question_sha": qsha}, {"state": "held" if kind == "held" else "clear", "class": cls,
                                                      "origin": "line", "seq": t.seq})   # the store's own row
            t.put("owed", {"id": rid_}, {"kind": "report", "text": _report_text(qsha, q, cls, kind=kind),
                                         "opened": f"2026-01-03T00:0{i}:00Z"})
            reps.append(rid_)
        out["reports"] = reps
        # subjects and the log
        subj = []
        for i, text in enumerate(["the garden this week", "the errands of Friday", "a letter to answer"]):
            closed = None if i == 2 else f"2026-01-0{4 + i}T00:00:00Z"
            r = t.c.execute("INSERT INTO subject(session, text, opened, closed) VALUES(?,?,?,?)",
                            (VIEW_SESSION, text, f"2026-01-0{4 + i}T00:00:00Z", closed)).lastrowid
            subj.append(r)
        logs = [(0, "u-garden", "written"), (0, "u-water", "cited"), (0, "t-almanac", "cited"),
                (1, "u-market", "written"), (1, "u-post", "cited"), (2, "u-reply", "written"),
                (2, "u-long", "cited"), (2, "a-one", "cited")]
        side = {"t-almanac": "tradition", "a-one": "ai"}
        for si, nid, act in logs:
            t.c.execute("INSERT INTO log(subject, node, act, actor, side, seal, seq) VALUES(?,?,?,?,?,'',?)",
                        (subj[si], rids[nid], act, "sitting", side.get(nid, "user"), t.seq))
        body = "a made-up sealed answer"
        t.put("seal", {"id": "seal-v1"}, {"body": body, "sha256": hashlib.sha256(body.encode()).hexdigest(),
                                          "sealed_at": "2026-01-05T00:00:00Z"})
        t.c.execute("INSERT INTO log(subject, node, act, actor, side, seal, seq) VALUES(?,?,?,?,?,?,?)",
                    (subj[2], rids["u-thanks"], "cited", "sitting", "user", "seal-v1", t.seq))
        for i, r in enumerate(subj):
            out[f"subj-{i + 1}"] = r

    _attempt(h, "import", {"seed": "view"}, apply)
    return {**rids, **out, "owed": ["ow-req", "ow-job"], "closed": "ow-done", "seal": "seal-v1",
            "session": VIEW_SESSION}


def start_under_lock(h, session="another") -> str:
    """What the store's hook says to a session that starts while another process holds the store's lock."""
    import sqlite3
    from store import hook, paths
    c = sqlite3.connect(paths.db(h), isolation_level=None)
    c.execute("BEGIN IMMEDIATE")
    try:
        out = hook.main("start", json.dumps({"session_id": session, "source": "startup"}),
                        {**os.environ, "PRINCIPAL_HOME": h})[1]
    finally:
        c.execute("ROLLBACK")
        c.close()
    return json.loads(out)["hookSpecificOutput"]["additionalContext"]


def txn_count(h) -> int:
    c = core.open_store(h, "ro")
    try:
        return c.execute("SELECT count(*) FROM txn").fetchone()[0]
    finally:
        c.close()


def log_rows(h) -> list:
    """(subject, node, act, actor, side, seal, seq) of every log row, in key order."""
    c = core.open_store(h, "ro")
    try:
        return [tuple(r) for r in c.execute("SELECT subject, node, act, actor, side, seal, seq FROM log "
                                            "ORDER BY subject, node, act, actor, seal")]
    finally:
        c.close()


def settle(h, spec_sha, model, n=40, misses=0) -> dict:
    """A settling row passed=1 for (spec_sha, model), written as seed writes."""
    def apply(t):
        t.put("settling", {"spec_sha": spec_sha, "model": model},
              {"n": n, "misses": misses, "passed": 1, "at": core.now(), "seq": t.seq})
    return _attempt(h, "settle", {"settle": spec_sha, "model": model}, apply)
