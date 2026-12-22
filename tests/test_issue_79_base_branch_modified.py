"""Reproduction of #79: "Base branch was modified" at the `merge` node escalates `action.error`.

When another PR lands on `main` between `wait_ci` and `merge`, GitHub refuses `mergePullRequest` with
"Base branch was modified. Review and try the merge again.". The `merge` action lets the exception propagate:
the engine escalates `action.error` while the PR is still mergeable, and it is enough to go back through `wait_ci`
(the CI runs on the new base) then merge.

Director's decision (2026-12-05): `merge` returns a dedicated result (`base_modified`), every shipped workflow with a
`merge` node sends it back to `wait_ci` (or replays it when it has no CI), a bounded number of times; a project
workflow that does not handle it escalates (`merge.base_modified`). Taken from #80: the signature of an
`action.error` carries the cause of the message, so that two unrelated errors do not pass for a recurrence.
"""

import unittest
from unittest import mock

from runwright import actions, defects, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.github import GitHubError
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports
from tests.test_actions import _ctx

MODIFIED_BASE = "GraphQL: Base branch was modified. Review and try the merge again. (mergePullRequest)"


def _pr_whose_base_moved():
    """A green and mergeable PR #7, but GitHub refuses its merge: another PR just landed on the base."""
    ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
    ctx.ports.code_host.merge = mock.Mock(side_effect=GitHubError(MODIFIED_BASE))
    return ctx


class TestMergeWhenTheBaseMoved(unittest.TestCase):

    def test_merge_returns_base_modified_instead_of_raising(self):
        with mock.patch.object(actions, "_bring_up_to_date", return_value=None):
            try:
                outcome = actions.merge(_pr_whose_base_moved())
            except GitHubError as refused_http:
                self.fail(
                    f"merge raises instead of returning a result, so the engine escalates action.error: {refused_http}")
        self.assertEqual("base_modified", outcome.result)

    def test_another_merge_error_still_propagates(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.merge = mock.Mock(side_effect=GitHubError("Pull request is not mergeable: protected"))
        with mock.patch.object(actions, "_bring_up_to_date", return_value=None), self.assertRaises(GitHubError):
            actions.merge(ctx)


class TestShippedWorkflowsHandleBaseModified(unittest.TestCase):

    def test_each_merge_node_takes_up_base_modified_a_bounded_number_of_times(self):
        for name, file_path in workflow.discover(None).items():
            node_map = workflow.load(file_path).nodes
            if "merge" not in node_map:
                continue
            with self.subTest(workflow=name):
                transition = node_map["merge"].on.get("base_modified")
                self.assertIsNotNone(transition, f"{name}.merge does not handle base_modified")
                self.assertTrue(transition.max, f"{name}.merge retries base_modified without a bound")
                if "wait_ci" in node_map:
                    self.assertEqual("wait_ci", transition.next,
                                     f"{name}.merge must go back to wait_ci so CI runs on the new base")


class TestSignatureOfAnActionError(unittest.TestCase):

    def make_context(self, message):
        store = SqliteStore(":memory:")
        ports = Ports(code_host=FakeCodeHost(), mail=(mail := FakeMail()), worktrees=FakeWorktrees(), orchestrator=FakeOrchestrator(mail),
                      store=store, config={})
        store.save_run({"id": "improve-72", "workflow": "improve", "family": "building", "project": "acme/app",
                        "issue": 72, "trust": "full", "node": "merge", "status": "escalated"})
        store.append("improve-72", "run_started", None, {"workflow": "improve", "version": "0.24.1"})
        store.append("improve-72", "escalation", "merge", {"cause": "action.error", "context": message})
        return defects.run_context(ports, "improve-72")

    def test_two_unrelated_action_errors_do_not_have_the_same_signature(self):
        base = self.make_context(f"merge: {MODIFIED_BASE}")["signature"]
        other = self.make_context("merge: fatal: could not read from remote repository")["signature"]
        self.assertNotEqual(base, other, "two unrelated action.error at the same node share one signature")


if __name__ == "__main__":
    unittest.main()
