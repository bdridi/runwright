"""Le `strict-quick` (#20) : le workflow livré, joué de bout en bout, avec sa validation avant toute publication."""

import unittest

from test_e2e import PROJECT, Banc, done

APPROVED = {"result": "approved", "summary": "matches the issue"}


class StrictQuickCase(unittest.TestCase):
    def setUp(self):
        self.banc = Banc()
        self.banc.host.add_issue(PROJECT, 7, "Add a wishlist")

    def play(self, *verdicts, passes=1):
        self.banc.orch.script("developer", [done("coded")] * passes)
        self.banc.orch.script("reviewer", list(verdicts))
        return self.banc.play(self.banc.run("strict-quick", self.banc.state("strict-quick", "q1", issue=7)))

    def pushes(self):
        return [args for args, _ in self.banc.processes if list(args[:2]) == ["git", "push"]]

    def cause(self):
        [escalation] = self.banc.orch.messages_to("first-mate", "escalation")
        return escalation.body["cause"]


class TestStrictQuick(StrictQuickCase):
    def test_approuve_publie_commente_la_validation_puis_merge(self):
        """E3."""
        self.assertEqual("done", self.play(APPROVED))

        self.assertEqual(["worktree", "code", "proof", "validate", "publish", "report_validation", "wait_ci",
                          "merge_gate", "merge", "cleanup"], [node for node, _ in self.banc.results("q1")])
        self.assertEqual(["developer", "reviewer"], [w["role"] for w in self.banc.orch.started])
        self.assertEqual(["**approved** — matches the issue"], [body for _, _, body in self.banc.host.comments])
        self.assertEqual("merged", next(iter(self.banc.host.pulls.values())).state)


if __name__ == "__main__":
    unittest.main()
