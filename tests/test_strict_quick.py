"""The `strict-quick` (#20): the shipped workflow, played end to end, with its validation before any publication."""

import unittest

from runwright import choices
from test_e2e import PROJECT, BenchWithoutCi, done

APPROVED = {"result": "approved", "summary": "matches the issue"}
REJECTED = {"result": "rejected", "summary": "1. out of scope"}


class StrictQuickCase(unittest.TestCase):
    def setUp(self):
        self.bench = BenchWithoutCi()
        self.bench.host.add_issue(PROJECT, 7, "Add a wishlist")

    def play(self, *verdicts, passes=1):
        self.bench.sessions.script("developer", [done("coded")] * passes)
        self.bench.sessions.script("reviewer", list(verdicts))
        return self.bench.play(self.bench.run("strict-quick", self.bench.state("strict-quick", "q1", issue=7)))

    def pushes(self):
        return [args for args, _ in self.bench.processes if list(args[:2]) == ["git", "push"]]

    def cause(self):
        [escalation] = self.bench.mail.messages_to("first-mate", "escalation")
        return escalation.body["cause"]


class TestStrictQuick(StrictQuickCase):
    def test_approved_publishes_comments_the_validation_then_merges(self):
        """E3."""
        self.assertEqual("done", self.play(APPROVED))

        self.assertEqual(["home_worktree", "worktree", "code", "sync_base", "proof", "validate", "publish",
                          "report_validation",
                          "wait_ci", "choices", "merge_gate", "merge", "cleanup", "home_cleanup"],
                         [node for node, _ in self.bench.results("q1")])
        self.assertEqual(["developer", "reviewer"], [w["role"] for w in self.bench.sessions.started])
        self.assertEqual(["**approved** — matches the issue"], [body for _, _, body in self.bench.host.comments])
        self.assertEqual("merged", next(iter(self.bench.host.pulls.values())).state)

    def test_rejected_nothing_is_pushed_and_the_code_takes_over_then_revalidates(self):
        """E4."""
        turns, start = [], self.bench.sessions.start_worker

        def start_worker(run, role, *args):
            turns.append((role, len(self.pushes())))
            return start(run, role, *args)

        self.bench.sessions.start_worker = start_worker
        self.assertEqual("done", self.play(REJECTED, APPROVED, passes=2))

        self.assertEqual([("developer", 0), ("reviewer", 0), ("developer", 0), ("reviewer", 0)], turns)
        self.assertEqual(1, len(self.pushes()))

    def test_a_third_rejection_escalates_without_pushing_anything(self):
        """E5."""
        self.assertEqual("escalated", self.play(REJECTED, REJECTED, REJECTED, passes=3))

        self.assertEqual("validate.loop", self.cause())
        self.assertEqual([], self.pushes())

    def test_the_reviewer_escalates_without_pushing_anything(self):
        """E6."""
        self.assertEqual("escalated", self.play({"result": "escalate", "summary": "out of the feature's scope"}))

        self.assertEqual("validate.escalate", self.cause())
        self.assertEqual([], self.pushes())

    def test_c1_an_approval_that_names_a_loss_publishes_then_waits_at_the_merge(self):
        """@one-list-for-every-role-C1"""
        found = {"irreversible": "stored-data", "effect": "the owner's note of every account", "by": "reviewer"}
        # as `runwright report` does: the fake sessions send a report straight to the mailbox
        data = choices.checked({"holds": [found]}, {"id": "q1", "trust": "full"}, [], "q1:validate:1:app")

        self.assertEqual("escalated", self.play({**APPROVED, "data": data}))

        self.assertEqual("gate.merge", self.cause())
        [escalation] = self.bench.store.events("q1", "escalation")
        self.assertIn("Found by the reviewer: the owner's note of every account", escalation["data"]["context"])
        self.assertEqual(1, len(self.pushes()))


if __name__ == "__main__":
    unittest.main()
