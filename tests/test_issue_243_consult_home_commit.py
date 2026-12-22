"""Reproduction of #243: the contract that an architect consulted by the first-mate (`consult` remedy) commits in the
home is never pushed.

In heal-196-0b4c (0.74.0, FlowNestFR/flownest-specs#196), the reviewer of `api` escalates (`validate.escalate`). The
first-mate answers with the `consult` remedy of the architect, who commits the contract (183e1d4) in the home worktree
opened by `home_worktree`. #235 only covered the relayed architect (a developer's `ask` question): the answer of a
consultation (`Run._on_report`, `consult` branch) restarts the node with its summary and drops its `data.repos`. The
home never enters play, `publish` does not push it, and the `contract-sync` of the api PR reads `main` of specs.
"""

import unittest

from tests.test_e2e import PROJECT, SPECS, API, BenchWithoutCi, done

APPROVED = {"result": "approved", "summary": "ok"}


class TestContractOfAnArchitectConsultedByTheFirstMate(unittest.TestCase):

    def test_heal_publishes_the_home_commit_of_the_consulted_architect(self):
        bench = BenchWithoutCi(repos=[SPECS, API])
        bench.host.add_issue(PROJECT, 7, "Fix the totals", type="Bug",
                             body='```toml # runwright\nrepos = ["api"]\n```')
        bench.sessions.script("diagnoser", [{"result": "reproduced", "summary": "Qualification: defect."}])
        bench.sessions.script("developer", [done("totals fixed"), done("contract synced from specs"), done("again")])
        bench.sessions.script("reviewer", [
            {"result": "escalate", "summary": "The contract still describes the old totals: the architect must say."},
            {"result": "rejected", "summary": "The api has not synced the new contract yet."},
            APPROVED, APPROVED, APPROVED])
        bench.sessions.script("architect", [done("Contract reworded: commit 183e1d4 on the home worktree.",
                                             repos=["specs", "api"])])
        run = bench.run("heal", bench.state("heal", "r1", issue=7))
        self.assertEqual("escalated", bench.play(run))

        bench.remedy("r1", remedy="consult", role="architect", instruction="Reword the totals in the contract.")
        status = bench.play(bench.reload("heal", "r1"))

        [architect] = [w for w in bench.sessions.started if w["role"] == "architect"]
        self.assertTrue(architect["cwd"].startswith("/specs/.worktrees/"), architect["cwd"])
        pulls = [project for project, _ in bench.host.pulls]
        self.assertIn("acme/specs", pulls,
                      f"the architect consulted by the first-mate committed the contract in the home and reported it "
                      f"in data.repos, but the run ended {status!r} having opened pull requests only on {pulls}: the "
                      f"home commit stays on a local branch and contract-sync reads main of specs")


if __name__ == "__main__":
    unittest.main()
