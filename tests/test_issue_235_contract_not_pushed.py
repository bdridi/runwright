"""Reproduction de #235 : le contrat commité par un architecte consulté pendant un `strict-quick` n'est jamais poussé.

Dans strict-quick-165-8b6d (FlowNestFR/flownest-specs#165), le développeur d'`api` demande à l'architecte de corriger le
contrat de la maison. `strict-quick` n'a ni plan ni `home_worktree` : la maison n'a pas de worktree dans le run.
L'architecte consulté s'en crée un lui-même, commite (b23578f) et répond ; mais `scope.widened_in_play` n'ajoute aux
repos en jeu que ceux qui ont déjà un worktree dans le run : `specs` est ignoré en silence, `publish` ne le pousse pas,
la CI `contract-sync` d'`api` lit `main` de specs et passe au rouge. Le développeur se bloque, et l'escalade
`code.blocked` ne porte que « workflow sends code.blocked to the owner », sans le rapport qui dit pourquoi.
"""

import unittest

from runwright import actions
from tests.test_engine import EngineCase, node, workflow

BLOCKER = ("contract-sync red on PR #152: the specs branch feat/165 does not exist on origin, CI reads main. "
           "Fix is outside my perimeter.")


class TestContratDUnArchitecteConsulteEnStrictQuick(EngineCase):

    def setUp(self):
        super().setUp()
        self.actions["worktree"] = actions.worktree
        self.config["repos"] = [{"name": "specs", "path": "/r/specs", "role": "home"},
                                {"name": "api", "path": "/r/api"}]
        self.host.issues[("acme/app", 7)].body = '```toml # runwright\nrepos = ["api"]\n```'

    def _strict_quick(self):
        """Le cœur de `strict-quick` : pas de plan, mais le `home_worktree`, puis worktree, code et publication par repo."""
        return workflow(
            "home_worktree",
            node("home_worktree", "action", ["worktree"], {"ok": "worktree"}),
            node("worktree", "action", ["worktree"], {"ok": "code"}, for_each="repos"),
            node("code", "role", "developer", {"done": "publish", "blocked": "escalate"}, for_each="repos"),
            node("publish", "action", ["push", "open_pull_request"], {"ok": "done"}, for_each="repos"),
        )

    def _l_architecte_consulte_commite_le_contrat_dans_la_maison(self):
        self.orch.script("architect", [
            {"result": "done", "summary": "Home contract done: commit b23578f on flownest-specs branch feat/165 "
                                          "(new home worktree). Repos order: specs, api.",
             "data": {"repos": ["specs", "api"]}},
        ])
        self.orch.script("developer", [
            {"question": "The home contract still says scope=default is refused (400): please fix it.",
             "to": "architect", "ask_id": "q1"},
            {"result": "done", "summary": "contract synced from specs feat/165, api aligned"},
        ])

    def test_le_commit_de_la_maison_est_publie_ou_le_run_dit_qu_il_ne_l_est_pas(self):
        self._l_architecte_consulte_commite_le_contrat_dans_la_maison()
        status = self.run_of(self._strict_quick()).play(wait=False)
        published = [repo for action, repo in self.calls if action == "open_pull_request"]
        self.assertTrue("specs" in published or status == "escalated",
                        f"the consulted architect committed the contract in the home and reported it in data.repos, "
                        f"but the run ended {status!r} having published only {published}: the home commit is "
                        f"silently left on a local branch")

    def test_l_escalade_code_blocked_porte_le_rapport_du_bloqueur(self):
        self.orch.script("developer", [{"result": "blocked", "summary": BLOCKER}])
        self.assertEqual("escalated", self.run_of(self._strict_quick()).play(wait=False))
        [escalation] = self.escalations()
        self.assertEqual("code.blocked", escalation["cause"])
        self.assertIn("contract-sync red", escalation["context"],
                      "the escalation says only 'workflow sends code.blocked to the owner': the owner must read "
                      "the journal to learn why the developer is blocked")


if __name__ == "__main__":
    unittest.main()
