"""Le `strict-quick` (#20) : le workflow livré, joué de bout en bout, avec sa validation avant toute publication."""

import unittest

from test_e2e import PROJECT, BenchWithoutCi, done

APPROVED = {"result": "approved", "summary": "matches the issue"}
REJECTED = {"result": "rejected", "summary": "1. out of scope"}


class StrictQuickCase(unittest.TestCase):
    def setUp(self):
        self.banc = BenchWithoutCi()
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

    def test_rejete_rien_n_est_pousse_et_le_code_reprend_puis_revalide(self):
        """E4."""
        turns, start = [], self.banc.orch.start_worker

        def start_worker(run, role, *args):
            turns.append((role, len(self.pushes())))
            return start(run, role, *args)

        self.banc.orch.start_worker = start_worker
        self.assertEqual("done", self.play(REJECTED, APPROVED, passes=2))

        self.assertEqual([("developer", 0), ("reviewer", 0), ("developer", 0), ("reviewer", 0)], turns)
        self.assertEqual(1, len(self.pushes()))

    def test_un_troisieme_rejet_escalade_sans_rien_pousser(self):
        """E5."""
        self.assertEqual("escalated", self.play(REJECTED, REJECTED, REJECTED, passes=3))

        self.assertEqual("validate.loop", self.cause())
        self.assertEqual([], self.pushes())

    def test_le_reviewer_escalade_sans_rien_pousser(self):
        """E6."""
        self.assertEqual("escalated", self.play({"result": "escalate", "summary": "sensitive zone"}))

        self.assertEqual("validate.escalate", self.cause())
        self.assertEqual([], self.pushes())


if __name__ == "__main__":
    unittest.main()
