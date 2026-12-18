"""The docs-write gate: once the record has moved to the store, refuse every write of the Docs connector.

A PreToolUse hook on the Docs connector's writing tools (update, batch, create, delete, under either server's name).
It denies, naming where the record now is, when `$PRINCIPAL_HOME/state.json` (default ~/.claude/principal) holds
`"docs_frozen": true`; that key is the switch the session turns at stage S3 (DESIGN §12, "the gate refuses docs
writes"). Otherwise it gives no output. A state.json that is missing or cannot be read gives no opinion either:
until S3 is switched the notebook is still the record, so the gate fails open, and the session must check the switch
by `principal health` when it turns it. A read tool (read, query, guide, export) is never denied.

Not installed: hooks/store-hooks.json names it for a later install; hooks/hooks.json does not."""
from __future__ import annotations

import json
import os
import re
import sys

WRITING = re.compile(r"^mcp__(?:claude_ai_)?Claude_Docs__(?:update|batch|create|delete)$")


def state(env) -> dict | None:
    h = env.get("PRINCIPAL_HOME") or os.path.join(os.path.expanduser("~"), ".claude", "principal")
    try:
        with open(os.path.join(os.path.expanduser(h), "state.json")) as fh:
            st = json.load(fh)
        return st if isinstance(st, dict) else None
    except (OSError, ValueError):
        return None


def decide(call, env=None) -> dict:
    env = os.environ if env is None else env
    tool = (call or {}).get("tool_name") or ""
    if not WRITING.match(tool):
        return {}
    st = state(env)
    if not st or st.get("docs_frozen") is not True:
        return {}
    reason = ("The notebook is frozen: the record now lives in the principal store (`principal`, home %s, store id "
              "%s). Write it with `principal write`; the frozen notebook is kept as it stands."
              % (env.get("PRINCIPAL_HOME") or "~/.claude/principal", st.get("store_id")))
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def main() -> int:
    try:
        call = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    out = decide(call if isinstance(call, dict) else {})
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
