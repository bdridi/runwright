"""Reproduction of #84: a PR merged on GitHub during `wait_ci` makes it escalate `unknown_mergeable`.

GitHub no longer computes a mergeability for a merged PR (`mergeable` = UNKNOWN). `wait_ci` reads the CI and the
mergeability without looking at the state of the PR: it waits for the grace period, then returns `unknown_mergeable`,
which the workflow escalates, while the `merge` node would know to conclude `already_merged`.
"""

import unittest
from unittest import mock

from runwright import actions
from tests.test_actions import _ctx


def _pr_merged_on_github(ci):
    """A PR #7 the director merged by hand: GitHub says it is merged, its mergeability unknown."""
    ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
    host = ctx.ports.code_host
    host.merged.append(7)
    host.ci, host.merge_state = ci, "unknown"
    return ctx


class TestWaitCiOnAnAlreadyMergedPr(unittest.TestCase):

    def test_wait_ci_returns_ok_for_a_pr_merged_during_the_wait(self):
        for ci in ("green", "none"):
            with self.subTest(ci=ci), mock.patch("time.sleep"):
                resultat = actions.wait_ci(_pr_merged_on_github(ci))
                self.assertEqual("ok", resultat.result,
                                 f"a pull request already merged on GitHub (ci {ci}) escalates {resultat.result}")

    def test_wait_ci_does_not_wait_the_grace_period_for_an_already_merged_pr(self):
        with mock.patch("time.sleep") as pause:
            actions.wait_ci(_pr_merged_on_github("green"))
        pause.assert_not_called()


if __name__ == "__main__":
    unittest.main()
