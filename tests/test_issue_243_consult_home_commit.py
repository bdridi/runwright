"""Reproduction de #243 : le contrat qu'un architecte consulté par le first-mate (remède `consult`) commite dans la
home n'est jamais poussé.

Dans heal-196-0b4c (0.74.0, FlowNestFR/flownest-specs#196), le reviewer de `api` escalade (`validate.escalate`). Le
first-mate répond par le remède `consult` de l'architecte, qui commite le contrat (183e1d4) dans le worktree de la home
ouvert par `home_worktree`. #235 n'a couvert que l'architecte relayé (une question `ask` d'un développeur) : la réponse
d'une consultation (`Run._on_report`, branche `consult`) relance le nœud avec son résumé et jette son `data.repos`. La
home n'entre jamais en jeu, `publish` ne la pousse pas, et le `contract-sync` de la PR d'`api` lit `main` de specs.
"""

import unittest

from tests.test_e2e import PROJECT, SPECS, API, BenchWithoutCi, done

APPROVED = {"result": "approved", "summary": "ok"}


class TestContratDUnArchitecteConsulteParLeFirstMate(unittest.TestCase):

    def test_heal_publie_le_commit_home_de_l_architecte_consulte(self):
        bench = BenchWithoutCi(repos=[SPECS, API])
        bench.host.add_issue(PROJECT, 7, "Fix the totals", type="Bug",
                             body='```toml # runwright\nrepos = ["api"]\n```')
        bench.orch.script("diagnoser", [{"result": "reproduced", "summary": "Qualification: defect."}])
        bench.orch.script("developer", [done("totals fixed"), done("contract synced from specs"), done("again")])
        bench.orch.script("reviewer", [
            {"result": "escalate", "summary": "The contract still describes the old totals: the architect must say."},
            {"result": "rejected", "summary": "The api has not synced the new contract yet."},
            APPROVED, APPROVED, APPROVED])
        bench.orch.script("architect", [done("Contract reworded: commit 183e1d4 on the home worktree.",
                                             repos=["specs", "api"])])
        run = bench.run("heal", bench.state("heal", "r1", issue=7))
        self.assertEqual("escalated", bench.play(run))

        bench.remedy("r1", remedy="consult", role="architect", instruction="Reword the totals in the contract.")
        status = bench.play(bench.reload("heal", "r1"))

        [architect] = [w for w in bench.orch.started if w["role"] == "architect"]
        self.assertTrue(architect["cwd"].startswith("/specs/.worktrees/"), architect["cwd"])
        pulls = [project for project, _ in bench.host.pulls]
        self.assertIn("acme/specs", pulls,
                      f"the architect consulted by the first-mate committed the contract in the home and reported it "
                      f"in data.repos, but the run ended {status!r} having opened pull requests only on {pulls}: the "
                      f"home commit stays on a local branch and contract-sync reads main of specs")


if __name__ == "__main__":
    unittest.main()
