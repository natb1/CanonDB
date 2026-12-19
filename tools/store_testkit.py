"""Shared test helpers of the store's wave 2 (CONTRACT "Stubbing"). Made-up data only; temporary homes only.

Stub: subprocess.run's signature, as test_clean_turn.Harness (that module is not imported): `auth status` gives a
made-up email, each run an init event and a result of one turn whose text is the next answer (or a callable of
system and stdin); `.prompts` keeps (system, stdin). A bin/principal subprocess never has a stub."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from store import core, journal  # noqa: E402
from store.roles import Actor  # noqa: E402

EMAIL = "nobody.here@example.invalid"
OTHER_KEYS = {"unrelated_one": {"kept": True}, "unrelated_two": "left alone"}
GONE = object()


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
    """A temporary PRINCIPAL_HOME, initialised, its state.json holding two unrelated keys besides the store's.
    Sets PRINCIPAL_HOME (and drops PRINCIPAL_CALL) for the test; both are restored at cleanup."""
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
    return h


def call(h, kind, session="s1", agent_id=None) -> dict:
    """A call record of `kind`; returns an environment naming it (PRINCIPAL_HOME and PRINCIPAL_CALL set)."""
    cid = journal.record_call({"session": session, "kind": kind, "agent_id": agent_id, "tool_use_id": "t",
                               "agent_type": None, "command": "principal"}, home=h)
    env = {k: v for k, v in os.environ.items() if k != "PRINCIPAL_CALL"}
    env.update(PRINCIPAL_HOME=h, PRINCIPAL_CALL=cid)
    return env


def actor(kind, session="s1") -> Actor:
    return Actor(kind=kind, session=session, call=None, agent_id=None, terminal=(kind == "principal"))


IMPORTER = Actor(kind="import", session="kit", call=None, agent_id=None, terminal=False)


def _attempt(h, kind, what, apply):
    return core.attempt(kind, IMPORTER, json.dumps(what, sort_keys=True).encode(), apply, home=h)


def seed(h) -> dict:
    """Made-up rows: user nodes alpha (theses in voice user and assent), beta (draft), gamma (unmarked); a tradition
    node trad; the AI root ai-root with two term children ai-one and ai-two; case c1 joined to alpha; line L1; inbox
    row art-1. Returns {name: rid} and 'case', 'line', 'inbox'."""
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
        t.put("inbox", {"artifact_id": "art-1"}, {"kind": "word", "body": "a made-up word of approval"})

    _attempt(h, "import", {"seed": "kit"}, apply)
    return {**rids, "case": "c1", "line": "L1", "inbox": "art-1"}


def settle(h, spec_sha, model, n=40, misses=0) -> dict:
    """A settling row passed=1 for (spec_sha, model), written as seed writes."""
    def apply(t):
        t.put("settling", {"spec_sha": spec_sha, "model": model},
              {"n": n, "misses": misses, "passed": 1, "at": core.now(), "seq": t.seq})
    return _attempt(h, "settle", {"settle": spec_sha, "model": model}, apply)
