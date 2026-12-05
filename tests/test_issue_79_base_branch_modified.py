"""Reproduction de #79 : « Base branch was modified » au nœud `merge` escalade `action.error`.

Quand une autre PR arrive sur `main` entre `wait_ci` et `merge`, GitHub refuse `mergePullRequest` avec
« Base branch was modified. Review and try the merge again. ». L'action `merge` laisse remonter l'exception :
le moteur escalade `action.error` alors que la PR est toujours mergeable, qu'il suffit de repasser par `wait_ci`
(la CI tourne sur la nouvelle base) puis de merger.

Décision du director (2026-12-05) : `merge` rend un résultat dédié (`base_modified`), chaque workflow livré qui a un
nœud `merge` le renvoie vers `wait_ci` (ou le rejoue quand il n'a pas de CI), en nombre borné ; un workflow de projet
qui ne le gère pas escalade (`merge.base_modified`). Repris de #80 : la signature d'un `action.error` porte la cause
du message, pour que deux erreurs sans rapport ne passent pas pour une récidive.
"""

import unittest
from unittest import mock

from runwright import actions, defects, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.github import GitHubError
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports
from tests.test_actions import _ctx

BASE_MODIFIEE = "GraphQL: Base branch was modified. Review and try the merge again. (mergePullRequest)"


def _pr_dont_la_base_a_bouge():
    """Une PR #7 verte et mergeable, mais GitHub refuse son merge : une autre PR vient d'arriver sur la base."""
    ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
    ctx.ports.code_host.merge = mock.Mock(side_effect=GitHubError(BASE_MODIFIEE))
    return ctx


class TestMergeQuandLaBaseABouge(unittest.TestCase):

    def test_merge_rend_base_modified_au_lieu_de_lever(self):
        with mock.patch.object(actions, "_bring_up_to_date", return_value=None):
            try:
                resultat = actions.merge(_pr_dont_la_base_a_bouge())
            except GitHubError as erreur:
                self.fail(f"merge raises instead of returning a result, so the engine escalates action.error: {erreur}")
        self.assertEqual("base_modified", resultat.result)

    def test_une_autre_erreur_de_merge_remonte_toujours(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.merge = mock.Mock(side_effect=GitHubError("Pull request is not mergeable: protected"))
        with mock.patch.object(actions, "_bring_up_to_date", return_value=None), self.assertRaises(GitHubError):
            actions.merge(ctx)


class TestLesWorkflowsLivresGerentBaseModified(unittest.TestCase):

    def test_chaque_noeud_merge_reprend_base_modified_en_nombre_borne(self):
        for nom, chemin in workflow.discover(None).items():
            noeuds = workflow.load(chemin).nodes
            if "merge" not in noeuds:
                continue
            with self.subTest(workflow=nom):
                transition = noeuds["merge"].on.get("base_modified")
                self.assertIsNotNone(transition, f"{nom}.merge does not handle base_modified")
                self.assertTrue(transition.max, f"{nom}.merge retries base_modified without a bound")
                if "wait_ci" in noeuds:
                    self.assertEqual("wait_ci", transition.next,
                                     f"{nom}.merge must go back to wait_ci so CI runs on the new base")


class TestSignatureDUnActionError(unittest.TestCase):

    def contexte(self, message):
        store = SqliteStore(":memory:")
        ports = Ports(code_host=FakeCodeHost(), orchestrator=FakeOrchestrator(), store=store, config={})
        store.save_run({"id": "improve-72", "workflow": "improve", "family": "building", "project": "acme/app",
                        "issue": 72, "trust": "full", "node": "merge", "status": "escalated"})
        store.append("improve-72", "run_started", None, {"workflow": "improve", "version": "0.24.1"})
        store.append("improve-72", "escalation", "merge", {"cause": "action.error", "context": message})
        return defects.run_context(ports, "improve-72")

    def test_deux_action_error_sans_rapport_n_ont_pas_la_meme_signature(self):
        base = self.contexte(f"merge: {BASE_MODIFIEE}")["signature"]
        autre = self.contexte("merge: fatal: could not read from remote repository")["signature"]
        self.assertNotEqual(base, autre, "two unrelated action.error at the same node share one signature")


if __name__ == "__main__":
    unittest.main()
