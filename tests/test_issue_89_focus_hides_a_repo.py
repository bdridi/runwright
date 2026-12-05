"""Reproduction de #89 : le focus posé par un `wait_ci` rouge cache au `publish` un repo qui a avancé.

Dans build-58-8056, `wait_ci` rouge sur `api` pose le focus `[api]` (nœud fautif `wait_ci`, qui ne repasse jamais
en succès). L'architect, consulté pendant `code`, commite sur la branche du run de `specs` ; `publish`, restreint au
focus, ne pousse que `api`. Puis `send_back --repo specs` ne change rien : `scope.focus_on` garde le focus déjà posé,
et `publish` rejoue encore `api` seul.
"""

import unittest

from runwright.engine import ActionResult
from tests.test_engine import EngineCase, node, workflow


class TestFocusDuWaitCiEtPublish(EngineCase):

    def setUp(self):
        super().setUp()
        self.deux_repos()
        self.actions["ci"] = self._ci()

    def _ci(self):
        """Un `wait_ci` de test : joue tous les repos en jeu, comme le vrai (`plays_all_in_play`)."""
        def ci(ctx):
            self.calls.append(("ci", ctx.repo["name"]))
            return ActionResult(self.outcomes["ci"].pop(0), {})
        ci.plays_all_in_play = True
        return ci

    def _push(self):
        """Un `push` de test : joue tous les repos en jeu, comme le vrai."""
        def push(ctx):
            self.calls.append(("push", ctx.repo["name"]))
            return ActionResult("ok", {})
        push.plays_all_in_play = True
        return push

    def _build(self):
        return workflow(
            "publish",
            node("publish", "action", "push", {"ok": "wait_ci"}, for_each="repos"),
            node("wait_ci", "action", "ci", {"ok": "done", "red": ("publish", 1)},
                 for_each="repos"),
        )

    def _pousses(self):
        return [repo for name, repo in self.calls if name == "push"]

    def test_publish_pousse_aussi_un_repo_hors_du_focus(self):
        """Documente la règle avec un `push` marqué comme le vrai ; la marque est portée par `test_actions.py`."""
        self.actions["push"] = self._push()
        # api rouge puis vert ; web, hors du focus, a reçu entre-temps le commit d'un rôle consulté
        self.outcomes["ci"] = ["red", "ok", "ok"]  # wait_ci s'arrête au premier repo rouge
        self.assertEqual(self.run_of(self._build()).play(wait=False), "done")
        self.assertEqual(["api", "web", "api", "web"], self._pousses(),
                         "after wait_ci went red on api, publish pushed only the focused repo: "
                         "a commit on web's run branch stays unpushed")

    def test_send_back_repo_rejoue_ce_repo_meme_si_un_focus_est_pose(self):
        self.outcomes["ci"] = ["red", "red", "ok", "ok"]  # api rouge deux fois : `wait_ci.loop` escalade
        run = self.run_of(self._build())
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.state_.context["focus"], ["api"])
        del self.calls[:]
        self.say("remedy", {"remedy": "send_back", "node": "publish", "repo": "web"})
        run.play(wait=False)
        self.assertIn("web", self._pousses(),
                      f"send_back --repo web replayed publish for {self._pousses()} only")


if __name__ == "__main__":
    unittest.main()
