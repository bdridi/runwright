"""Reproduction of #235: a contract committed by an architect consulted during a quick, strict-quick or heal is lost.

In strict-quick-165-8b6d (FlowNestFR/flownest-specs#165), the developer of `api` asks the architect to fix the home
contract. The workflow had no `home_worktree`: the home had no worktree in the run. The consulted architect made one
of its own, committed (b23578f) and answered; but `scope.widened_in_play` only adds to the repos in play those that
already have a worktree in the run: `specs` was silently ignored, `publish` did not push it, and the `contract-sync` CI
of `api` read `main` of specs and went red. The developer blocked, and the `code.blocked` escalation only said
"workflow sends code.blocked to the owner", without the report that says why.
"""

import unittest

from runwright import actions
from tests.test_e2e import PROJECT, SPECS, API, BenchWithoutCi, done
from tests.test_engine import EngineCase, node, workflow

BLOCKER = ("contract-sync red on PR #152: the specs branch feat/165 does not exist on origin, CI reads main. "
           "Fix is outside my perimeter.")
APPROVED = {"result": "approved", "summary": "ok"}


class TestContractOfAConsultedArchitect(unittest.TestCase):
    """The shipped workflows, played with a home repo and a code repo."""

    def _play(self, name):
        bench = BenchWithoutCi(repos=[SPECS, API])
        bench.host.add_issue(PROJECT, 7, "Fix the contract", type="Bug",
                             body='```toml # runwright\nrepos = ["api"]\n```')
        bench.sessions.script("diagnoser", [{"result": "reproduced", "summary": "Qualification: defect."}])
        bench.sessions.script("architect", [done("Home contract done: commit b23578f on the home worktree.",
                                             repos=["specs", "api"])])
        bench.sessions.script("developer", [
            {"question": "The home contract still says scope=default is refused (400): please fix it.",
             "to": "architect", "ask_id": "q1"},
            done("contract synced, api aligned"), done("nothing to do in the home"), done("again")])
        bench.sessions.script("reviewer", [APPROVED] * 3)
        return bench, bench.play(bench.run(name, bench.state(name, "r1", issue=7)))

    def _assert_the_home_commit_is_published(self, name):
        bench, status = self._play(name)
        pulls = [project for project, _ in bench.host.pulls]
        self.assertTrue("acme/specs" in pulls or status == "escalated",
                        f"the consulted architect committed the contract in the home and reported it in data.repos, "
                        f"but the run ended {status!r} having opened pull requests only on {pulls}: the home commit "
                        f"is silently left on a local branch")
        [architect] = [w for w in bench.sessions.started if w["role"] == "architect"]
        self.assertTrue(architect["cwd"].startswith("/specs/.worktrees/"), architect["cwd"])

    def test_strict_quick_publishes_the_home_commit_of_the_consulted_architect(self):
        self._assert_the_home_commit_is_published("strict-quick")

    def test_quick_publishes_the_home_commit_of_the_consulted_architect(self):
        self._assert_the_home_commit_is_published("quick")

    def test_heal_publishes_the_home_commit_of_the_consulted_architect(self):
        self._assert_the_home_commit_is_published("heal")


class TestEscalationOfABlockedDeveloper(EngineCase):

    def setUp(self):
        super().setUp()
        self.actions["worktree"] = actions.worktree
        self.config["repos"] = [{"name": "specs", "path": "/r/specs", "role": "home"},
                                {"name": "api", "path": "/r/api"}]
        self.host.issues[("acme/app", 7)].body = '```toml # runwright\nrepos = ["api"]\n```'

    def test_the_code_blocked_escalation_carries_the_report_of_the_blocker(self):
        self.sessions.script("developer", [{"result": "blocked", "summary": BLOCKER}])
        flow = workflow(
            "worktree",
            node("worktree", "action", ["worktree"], {"ok": "code"}, for_each="repos"),
            node("code", "role", "developer", {"done": "done", "blocked": "escalate"}, for_each="repos"),
        )
        self.assertEqual("escalated", self.run_of(flow).play(wait=False))
        [escalation] = self.escalations()
        self.assertEqual("code.blocked", escalation["cause"])
        self.assertIn("contract-sync red", escalation["context"],
                      "the escalation says only 'workflow sends code.blocked to the owner': the owner must read "
                      "the journal to learn why the developer is blocked")


if __name__ == "__main__":
    unittest.main()
