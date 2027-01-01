"""#360: in the shipped workflows, `merge` waits for the CI of a new commit without asking the director again."""

import unittest

from tests.test_e2e import PROJECT, Bench, done

WITH_CI = ("build", "heal", "quick", "strict-quick")


class MovingMainBench(Bench):
    """Merging `main` makes a new commit; pushing it moves the pull request to it, with the CI `ci_of_the_push`."""

    def __init__(self):
        super().__init__()
        self.heads: dict[str, str] = {}
        self.ci_of_the_push = "pending"

    def fake_run(self, args, cwd, **kwargs):
        answer = super().fake_run(args, cwd, **kwargs)
        head = self.heads.setdefault(cwd, "proved")
        if args[:2] == ["git", "merge"]:
            self.heads[cwd] = f"{head}+main"
            self.behind.discard(cwd)
        if args[:2] == ["git", "push"]:
            self._move_pull_requests(head)
        return (0, f"{head}\n") if args[:2] == ["git", "rev-parse"] else answer

    def _move_pull_requests(self, head):
        for (project, number), pr in self.host.pulls.items():
            if pr.head != head:
                pr.head = head
                self.host.set_ci(project, number, self.ci_of_the_push)


class TestMainMovesWhileTheMergeGateWaits(unittest.TestCase):

    def setUp(self):
        self.bench = bench = MovingMainBench()
        bench.host.add_issue(PROJECT, 9, "Proof returns ok in 2 ms")
        bench.host.set_ci_after_open(PROJECT, "green")
        bench.sessions.script("developer", [done("fixed")])
        bench.play(bench.run("quick", bench.state("quick", "q1", issue=9, mode="review")))
        bench.behind.add(next(iter(bench.heads)))
        bench.remedy("q1", remedy="approve")
        self.assertEqual("waiting", bench.play(bench.reload("quick", "q1")))
        [self.pr] = bench.host.pulls.values()

    def ci_ends(self, status):
        self.bench.host.set_ci(PROJECT, self.pr.number, status)
        self.bench.mail.send("run:q1", "fact", {"fact": f"ci.{status}", "pr": self.pr.number}, "monitor")

    def gates_asked(self):
        escalations = self.bench.mail.messages_to("first-mate", "escalation")
        return [m.body["cause"] for m in escalations].count("gate.merge")

    def test_the_pull_request_is_merged_once_the_ci_is_green_and_the_gate_asked_once(self):
        self.assertEqual("open", self.pr.state)
        self.ci_ends("green")

        self.assertEqual("done", self.bench.play(self.bench.reload("quick", "q1")))
        self.assertEqual("merged", self.pr.state)
        self.assertEqual(1, self.gates_asked())

    def test_a_red_ci_goes_back_to_the_code_through_wait_ci(self):
        self.bench.sessions.script("developer", [done("fixed"), done("fixed again")])
        self.ci_ends("red")

        self.bench.play(self.bench.reload("quick", "q1"))

        results = self.bench.results("q1")
        after_merge = results[results.index(("merge", "ci_red")) + 1:]
        self.assertEqual([("wait_ci", "red"), ("code", "done")], after_merge[:2])
        self.assertEqual("open", self.pr.state)


class TestShippedWorkflowsTakeUpCiRed(unittest.TestCase):

    def test_each_workflow_with_a_ci_sends_ci_red_back_to_wait_ci_without_a_bound_of_its_own(self):
        bench = Bench()
        for name in WITH_CI:
            with self.subTest(workflow=name):
                transition = bench.workflow(name).nodes["merge"].on.get("ci_red")
                self.assertIsNotNone(transition, f"{name}.merge does not handle ci_red")
                self.assertEqual(("wait_ci", None), (transition.next, transition.max))


if __name__ == "__main__":
    unittest.main()
