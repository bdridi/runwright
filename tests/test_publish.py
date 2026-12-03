"""Tests du shaping interactif hors moteur : `runwright workspace` puis `runwright publish`, avec des fakes."""

import unittest
from unittest import mock

from runwright import actions, publish, workspace
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports

PROJECT = "acme/app"
DRAFTS = [{"key": "b", "title": "Pay", "body": "Pay.", "spec": "features/pay.md", "size": "small", "blocked_by": ["a"]},
          {"key": "a", "title": "Sign in", "body": "Sign in.", "spec": "features/sign-in.md", "size": "medium"}]


class _Git:
    """Remplace `actions._run` : note les commandes, et fait échouer (une fois) celles qu'on lui désigne."""

    def __init__(self):
        self.commands, self.failing, self.late = [], set(), False

    def __call__(self, args, cwd, **_):
        self.commands.append(args)
        if args[:2] in [list(f) for f in self.failing]:
            return 1, "boom"
        if args[:2] == ["git", "merge-base"]:
            return (1 if self.late else 0), ""  # en retard sur la branche par défaut, ou à jour
        return 0, ""

    def count(self, *start):
        return sum(1 for command in self.commands if command[:len(start)] == list(start))


class TestPublish(unittest.TestCase):
    def setUp(self):
        self.host, self.store = FakeCodeHost(), SqliteStore(":memory:")
        self.config = {"project": PROJECT, "project_dir": "/repo", "repos": [{"name": "app", "path": "/repo"}]}
        self.ports = Ports(self.host, FakeOrchestrator(), self.store, self.config)
        self.addCleanup(self.store.close)
        self.git = _Git()
        patcher = mock.patch.object(actions, "_run", self.git)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _ouvrir(self, sujet="Let users sign in"):
        return workspace.open_workspace(self.ports, self.config, sujet)

    def test_workspace_inscrit_un_run_interactif_sans_processus(self):
        state = self._ouvrir()
        saved = self.store.runs(PROJECT, live_only=True)[0]
        self.assertEqual((saved["id"], saved["trust"], saved["status"]), (state.id, "interactive", "running"))
        self.assertIsNone(saved.get("pid"))
        self.assertRegex(state.context["repos"]["app"]["branch"], r"^runwright/shape-[0-9a-f]{4}-let-users-sign-in$")
        self.assertIn(state.context["repos"]["app"]["worktree"], self.ports.orchestrator.worktrees)

    def test_workspace_refuse_sans_projet(self):
        with self.assertRaisesRegex(workspace.WorkspaceError, "no `project`"):
            workspace.open_workspace(self.ports, {**self.config, "project": ""}, "x")

    def test_publish_heureux_enchaine_les_actions_et_finit_done(self):
        state = self._ouvrir()
        published = publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(set(published), {"a", "b"})
        self.assertEqual(self.store.load_run(state.id)["status"], "done")
        self.assertEqual(self.git.count("git", "push"), 1)
        self.assertEqual([c[0] for c in self.host.calls if c[0] in ("open_pull_request", "merge")],
                         ["open_pull_request", "merge"])
        self.assertEqual(self.ports.orchestrator.worktrees, [])

    def test_publish_un_espace_ouvert_sous_le_nom_du_dossier_garde_sa_cle(self):
        state = self._ouvrir()  # espace rangé sous « app »
        self.config["repos"] = [{"name": "renamed", "path": "/clones/app"}]  # « app » : le nom du dossier du clone
        publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(list(self.store.load_run(state.id)["context"]["repos"]), ["app"])

    def test_publish_pose_publish_as_dans_le_contexte_du_run(self):
        state = self._ouvrir()
        publish.publish(self.ports, self.config, state.id, DRAFTS, "ready")
        self.assertEqual(self.store.load_run(state.id)["context"]["publish_as"], "ready")

    def test_publish_journalise_comme_un_run(self):
        state = self._ouvrir()
        publish.publish(self.ports, self.config, state.id, DRAFTS)
        kinds = [e["kind"] for e in self.store.events(state.id)]
        for kind in ("run_started", "node_started", "action_done", "node_result", "run_finished"):
            self.assertIn(kind, kinds)
        done = [e["data"]["key"] for e in self.store.events(state.id, "action_done")]
        self.assertIn(f"{state.id}:publish_issues:1", done)

    def test_publish_reprend_apres_un_echec_au_merge_sans_repousser_ni_rouvrir_la_pr(self):
        state = self._ouvrir()
        with mock.patch.object(self.host, "merge", side_effect=RuntimeError("not mergeable")):
            with self.assertRaisesRegex(publish.PublishError, "merge failed .*not mergeable.*runwright publish"):
                publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(self.store.load_run(state.id)["status"], "failed")
        publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(self.store.load_run(state.id)["status"], "done")
        self.assertEqual(self.git.count("git", "push"), 1)
        self.assertEqual(len([c for c in self.host.calls if c[0] == "open_pull_request"]), 1)
        self.assertEqual(len([c for c in self.host.calls if c[0] == "merge"]), 1)

    def test_publish_un_conflit_arrete_avec_la_raison(self):
        state = self._ouvrir()
        self.git.late, self.git.failing = True, {("git", "merge")}
        with self.assertRaisesRegex(publish.PublishError, "conflict"):
            publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(self.store.load_run(state.id)["status"], "failed")

    def test_publish_refuse_un_run_qui_n_est_pas_interactif_ou_deja_fini(self):
        state = self._ouvrir()
        publish.publish(self.ports, self.config, state.id, DRAFTS)
        with self.assertRaisesRegex(publish.PublishError, "already done"):
            publish.publish(self.ports, self.config, state.id, DRAFTS)
        with self.assertRaisesRegex(publish.PublishError, "unknown run"):
            publish.publish(self.ports, self.config, "nope", DRAFTS)

    def test_deux_workspaces_en_parallele_ont_chacun_leur_branche_et_leur_worktree(self):
        first, second = self._ouvrir("Sign in"), self._ouvrir("Pay by card")
        paths = {s.context["repos"]["app"]["worktree"] for s in (first, second)}
        self.assertEqual(len(paths), 2)
        self.assertEqual(len(self.store.runs(PROJECT, live_only=True)), 2)
        publish.publish(self.ports, self.config, first.id, DRAFTS[1:])
        self.assertEqual(self.store.load_run(second.id)["status"], "running")
        self.assertEqual(len(self.ports.orchestrator.worktrees), 1)


if __name__ == "__main__":
    unittest.main()
