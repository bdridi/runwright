"""Reproduction de #110 : le commit d'un architect consulté dans le repo home n'est jamais poussé ni mergé.

Dans build-72-a3e3, le plan ne commite rien dans `specs` (repos en jeu : api, web). Pendant `code`, le developer
d'`api` pose une question à l'architect ; l'architect consulté commite le contrat (0ba1b79) sur la branche du run de
`specs` et répond « Repos in order: specs, api, web ». Mais `Run._end_relay` ne transmet que le `summary` de son
rapport : son `data.repos` est jeté, `specs` n'entre jamais en jeu, `publish` ne le pousse pas, aucune PR des specs,
et la CI des repos de code compare leur copie du contrat avec `main` des specs : rouge.
"""

import unittest

from runwright import actions
from tests.test_engine import EngineCase, node, workflow


class TestArchitectConsulteCommiteDansLeHome(EngineCase):

    def setUp(self):
        super().setUp()
        self.actions["worktree"] = actions.worktree
        self.config["repos"] = [{"name": "specs", "path": "/r/specs", "role": "home"},
                                {"name": "api", "path": "/r/api"}, {"name": "web", "path": "/r/web"}]
        self.host.issues[("acme/app", 7)].body = '```toml # runwright\nrepos = ["api", "web"]\n```'

    def _build(self):
        """Le cœur de `build` : le worktree du home d'abord, comme dans build.yaml, le plan hors `for_each`, puis code et
        publish par repo."""
        return workflow(
            "home_worktree",
            node("home_worktree", "action", ["worktree"], {"ok": "plan"}),
            node("plan", "role", "architect", {"done": "code"}),
            node("code", "role", "developer", {"done": "publish"}, for_each="repos"),
            node("publish", "action", ["push", "open_pull_request"], {"ok": "done"}, for_each="repos"),
        )

    def _architecte_consulte_commite_le_contrat(self):
        self.orch.script("architect", [
            {"result": "done", "summary": "Plan posted; nothing committed in the specs."},
            {"result": "done", "summary": "Option A: contract tags reordered, committed 0ba1b79 on specs. "
                                          "Repos in order: specs, api, web.",
             "data": {"repos": ["specs", "api", "web"]}},
        ])
        self.orch.script("developer", [
            {"question": "OpenApiContractTest fails on the tags order: reorder the home contract?",
             "to": "architect", "ask_id": "q1"},
            {"result": "done", "summary": "api done, contract resynced"},
            {"result": "done", "summary": "web done"},
        ])

    def test_le_home_ou_l_architect_consulte_a_commite_entre_en_jeu(self):
        self._architecte_consulte_commite_le_contrat()
        self.assertEqual(self.run_of(self._build()).play(), "done")
        self.assertEqual(["specs", "api", "web"], self.state_.context["in_play"],
                         "the consulted architect committed in the home repo and reported it in data.repos, "
                         "but the run kept only api and web in play")

    def test_publish_pousse_et_ouvre_la_pr_du_home_avant_les_repos_de_code(self):
        self._architecte_consulte_commite_le_contrat()
        self.run_of(self._build()).play()
        publies = [repo for action, repo in self.calls if action == "open_pull_request"]
        self.assertEqual(["specs", "api", "web"], publies,
                         "the home branch carrying the contract commit was never pushed nor given a PR")


if __name__ == "__main__":
    unittest.main()
