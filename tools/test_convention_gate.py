"""The convention check on every text as it leaves."""

import json
import os
import unittest

from test_brief_hooks import Base


class ConventionGateTest(Base):
    def bash(self, command, agent=None):
        call = {"tool_name": "Bash", "tool_input": {"command": command}}
        if agent:
            call["agent_type"] = agent
        return self.decision("convention-gate.py", call)

    def denied(self, got):
        out = got.get("hookSpecificOutput", {})
        return out.get("permissionDecision") == "deny" and out["permissionDecisionReason"]

    def test_a_commit_message_calling_the_user_the_human(self):
        self.install()
        reason = self.denied(self.bash("git commit -m 'Let the human choose the beds'"))
        self.assertIn("[check:user-named]", reason)
        self.assertIn("[wording/a1.s1] The one the record is kept for is named the user.", reason)
        self.assertEqual(self.bash("git commit -m 'Let the user choose the beds'"), {})
        self.assertEqual(self.bash("ls the human"), {})
        for read in ('gh search issues "the human condition"', 'gh pr view 3 --comments',
                     'gh api repos/x/y/issues -q ".[] | select(.title==\'the human\')"',
                     'git log --grep "the human"'):
            self.assertEqual(self.bash(read), {}, read)
        self.assertTrue(self.denied(self.bash("git tag -a v1 -m 'for the human'")))
        self.assertTrue(self.denied(self.bash("git notes add -m 'for the human'")))
        # N3 of the loading review: a merge's own message leaves as a commit's does
        self.assertTrue(self.denied(self.bash("git merge -m 'for the human' beds")))
        self.assertTrue(self.denied(self.bash("git merge --no-ff --message='for the human' beds")))
        self.assertTrue(self.denied(self.bash("git merge '-mfor the human' beds")))
        self.assertEqual(self.bash("git merge the-human-branch"), {})
        # N3 of the small-debts review: bundled flags, and a message file attached or bundled
        self.assertTrue(self.denied(self.bash("git merge --no-ff -nm 'for the human' beds")))
        msg = os.path.join(self.tmp, "msg.txt")
        with open(msg, "w") as fh:
            fh.write("Let the human choose the beds\n")
        for cmd in ("git merge -F %s beds", "git merge -F%s beds", "git merge -nF %s beds",
                    "git commit -F%s"):
            self.assertTrue(self.denied(self.bash(cmd % msg)), cmd)
        # a message file that cannot be read fails open
        self.assertEqual(self.bash("git merge -F%s beds" % os.path.join(self.tmp, "none.txt")), {})
        self.assertEqual(self.bash("git merge -s ours -Xpatience beds"), {})
        self.assertTrue(self.denied(self.bash("cd x && git -C y commit -m 'the human'")))
        self.assertTrue(self.denied(self.bash("gh issue comment 3 -b 'the human'")))
        self.assertTrue(self.denied(self.bash(
            "git commit -F - <<'EOF'\nLet the human choose\nEOF")))

    def test_the_review_s_reads_pass(self):
        """RB2: every read the re-review saw refused now passes."""
        self.install()
        for read in ("gh api graphql -f query='{ search(query: \"the human\") { issueCount } }'",
                     "gh api repos/x/y/issues -f title='the human'",
                     "git merge-base main the-human-branch && echo the human",
                     "git tag -l 'the human*'",
                     "git cat-file commit HEAD | grep -i 'the human'",
                     "git log --grep 'the human' -- tools/commit.py",
                     "echo git commit -m 'the human'"):
            self.assertEqual(self.bash(read), {}, read)

    def test_masked_words_into_a_pull_request(self):
        self.install()
        body = os.path.join(self.tmp, "body.md")
        with open(body, "w") as fh:
            fh.write("Built so that the garden is kept to feed the house.")
        reason = self.denied(self.bash("gh pr create --title Beds --body-file %s" % body))
        self.assertEqual(self.bash("gh pr view --json body"), {})
        self.assertIn("[check:masked]", reason)
        blind = self.denied(self.bash("gh pr create --title Beds --body-file %s" % body,
                                      agent="principal:checker"))
        self.assertIn("[check:masked]", blind)
        self.assertNotIn("feed the house", blind)

    def test_the_store(self):
        self.install()
        got = self.decision("convention-gate.py", {
            "tool_name": "ArtifactData",
            "tool_input": {"action": "set", "collection": "ordo", "doc_id": "current",
                           "data": {"context": {"paragraphs": ["The human is out today."]}}}})
        self.assertTrue(self.denied(got))
        rows = os.path.join(self.tmp, "scratch", "speaker", "out")
        os.makedirs(rows)
        with open(os.path.join(rows, "w.json"), "w") as fh:
            json.dump({"why": "Here \"fallow\" means unweeded."}, fh)
        got = self.decision("convention-gate.py", {
            "tool_name": "ArtifactData",
            "tool_input": {"action": "batch", "writes": [
                {"op": "set", "collection": "lines", "doc_id": "l1",
                 "file_path": os.path.join(rows, "w.json")}]}})
        self.assertIn("[check:definition-in-glossary]", self.denied(got))
        self.assertEqual(self.decision("convention-gate.py", {
            "tool_name": "ArtifactData",
            "tool_input": {"action": "get", "collection": "ordo", "doc_id": "current"}}), {})

    def test_a_write_to_a_tab_out_of_reach(self):
        self.install()
        call = {"tool_name": "mcp__claude_ai_Claude_Docs__update",
                "tool_input": {"container": {"kind": "project", "id": "x"},
                               "ref": {"object": "node", "id": "g-03"},
                               "payload": {"ops": [{"op": "insert", "markdown":
                                                    "A fallow bed is left to rest."}]}}}
        reason = self.denied(self.decision("convention-gate.py", call))
        self.assertIn("[check:reach]", reason)
        self.assertIn("[rotation/≡fallow.s1]", reason)
        call["tool_input"]["ref"]["id"] = "g-04"
        self.assertEqual(self.decision("convention-gate.py", call), {})

    def test_fail_open_without_a_graph_and_outside_a_project(self):
        got = self.bash("git commit -m 'Let the human choose'")
        self.assertNotIn("permissionDecision", got["hookSpecificOutput"])
        self.assertIn("went unchecked", got["hookSpecificOutput"]["additionalContext"])
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        call = {"tool_name": "Bash", "tool_input": {"command": "git commit -m 'the human'"}}
        self.assertEqual(self.decision("convention-gate.py", call, cwd=other), {})

if __name__ == "__main__":
    unittest.main()
