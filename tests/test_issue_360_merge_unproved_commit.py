"""Reproduction of #360: `merge` does not wait for the CI of the commit it has just pushed.

In heal-334-aa18 (FlowNest), `wait_ci` had passed and the merge gate was waiting for the director when another pull
request landed on `main`. After the approval, `merge` brought `main` into the run's branch, pushed, and merged at once:
the CI of the merged result was still running.
"""

import unittest
from unittest import mock

from runwright import actions
from tests.test_actions import _ctx


class BranchWithCi:
    """The branch of PR #7, green, and its git commands: pushing a new commit starts the CI again."""

    def __init__(self):
        self.ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "b", "worktree": "/wt", "pushed": "proved"}}})
        self.host = self.ctx.ports.code_host
        self.head, self.behind = "proved", False

    def play(self, action):
        with mock.patch.object(actions, "_run", self._git), mock.patch("time.sleep"):
            return action(self.ctx)

    def _git(self, args, cwd, **_):
        if args[1] == "merge-base":
            return (1 if self.behind else 0), ""
        if args[1] == "merge":
            self.head, self.behind = "merged-with-main", False
        if args[1] == "push":
            self.host.ci = "pending"
        return 0, f"{self.head}\n" if args[1] == "rev-parse" else ""


class TestMainMovesBetweenWaitCiAndMerge(unittest.TestCase):

    def test_the_pull_request_is_not_merged_while_the_ci_of_the_pushed_commit_is_running(self):
        branch = BranchWithCi()
        self.assertEqual("ok", branch.play(actions.wait_ci).result)
        branch.behind = True  # another pull request lands on main while the merge gate waits

        branch.play(actions.merge)

        self.assertEqual(("merged-with-main", "pending"), (branch.head, branch.host.ci))
        self.assertEqual([], branch.host.merged, "merged while the CI of the pushed commit was still running")


if __name__ == "__main__":
    unittest.main()
