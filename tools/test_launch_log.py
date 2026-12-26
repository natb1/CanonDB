"""The helpers a session starts, as the launch log's hooks record them."""

import json
import os
import unittest

from test_brief_hooks import Base


class LaunchLogTest(Base):
    """B5: the helpers a session starts, recorded by the hooks alone."""

    def log(self, event, session="sess-a", **more):
        call = {"hook_event_name": event, "session_id": session}
        call.update(more)
        self.assertEqual(self.decision("inhand-log.py", call), {})

    def test_launch_start_stop_by_session(self):
        self.log("PreToolUse", tool_name="Agent",
                 tool_input={"subagent_type": "principal:grader", "description": "grade 2",
                             "prompt": "x"})
        self.log("PreToolUse", tool_name="Agent", tool_input={"description": "build the page",
                                                              "prompt": "y"})
        self.log("SubagentStart", agent_type="principal:grader", agent_id="g1")
        said = self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact",
                                                  "session_id": "sess-a"})
        self.assertIn("principal:grader (launched", said)
        self.assertIn("; started) grade 2", said)
        self.assertIn("general-purpose (launched", said)
        self.assertIn("; not yet started) build the page", said)
        self.log("SubagentStop", agent_type="principal:grader", agent_id="g1")
        said = self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact",
                                                  "session_id": "sess-a"})
        self.assertNotIn("grade 2", said)
        self.assertIn("build the page", said)
        other = self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact",
                                                   "session_id": "sess-b"})
        self.assertNotIn("build the page", other)

    def test_a_resume_updates_its_own_row(self):
        """RB3: a start for an id already recorded takes no other row."""
        launch = lambda d: self.log("PreToolUse", tool_name="Agent",
                                    tool_input={"subagent_type": "principal:grader",
                                                "description": d, "prompt": "x"})
        launch("grade first")
        self.log("SubagentStart", agent_type="principal:grader", agent_id="g1")
        self.log("SubagentStop", agent_type="principal:grader", agent_id="g1")
        launch("grade second")
        self.log("SubagentStart", agent_type="principal:grader", agent_id="g1")
        for _ in range(4):
            self.log("SubagentStart", agent_type="principal:grader", agent_id="g1")
        self.log("SubagentStart", agent_type="principal:grader", agent_id="g2")
        where = os.path.join(self.env["HOME"], ".claude", "principal", "brief")
        [key] = os.listdir(where)
        with open(os.path.join(where, key, "sessions", "sess-a", "launches.json")) as fh:
            rows = json.load(fh)
        self.assertEqual([(r["description"], r.get("agent_id")) for r in rows],
                         [("grade first", "g1"), ("grade second", "g2")])
        self.log("SubagentStop", agent_type="principal:grader", agent_id="g1")
        said = self.hook("inhand-precompact.py", {"hook_event_name": "PreCompact",
                                                  "session_id": "sess-a"})
        self.assertIn("grade second", said)
        self.assertNotIn("grade first", said)

    def test_the_record_is_bounded(self):
        from hypo import inhand
        rows = [{"id": "h%d" % n, "ended": "t" if n % 2 else None} for n in range(500)]
        kept = inhand.trim(rows)
        self.assertLessEqual(len(kept), inhand.KEPT)
        self.assertLessEqual(sum(1 for r in kept if r.get("ended")), inhand.ENDED)
        self.assertEqual(kept[-1]["id"], "h499")

    def test_nothing_outside_a_project_or_without_a_session(self):
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        call = {"hook_event_name": "PreToolUse", "session_id": "s", "tool_name": "Agent",
                "tool_input": {"prompt": "x"}}
        self.assertEqual(self.decision("inhand-log.py", call, cwd=other), {})
        self.log("PreToolUse", session="../escape", tool_name="Agent",
                 tool_input={"prompt": "x"})
        self.assertFalse(os.path.exists(os.path.join(self.env["HOME"], ".claude", "principal",
                                                     "escape")))

if __name__ == "__main__":
    unittest.main()
