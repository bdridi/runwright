"""Reproduction de #82 : un shaping interactif (`runwright workspace`) ouvert ne se parque ni ne s'abandonne, et
retient le quai et l'upgrade tant qu'il n'est pas publié.

Tout passe par les fakes (`FakeCodeHost`, `FakeOrchestrator`, `SqliteStore(":memory:")`) et un `RUNWRIGHT_HOME`
temporaire."""

import os
import tempfile
import unittest
from unittest import mock

from runwright import actions, config as configuring, dock, launch, upgrade, workspace
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports

PROJECT = "acme/app"


class TestShapingInteractifOuvert(unittest.TestCase):
    def setUp(self):
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.config = {"project": PROJECT, "project_dir": "/repo", "repos": [{"name": "app", "path": "/repo"}]}
        self.ports = Ports(FakeCodeHost(), FakeOrchestrator(), self.store, self.config)
        for patcher in (mock.patch.object(actions, "_run", lambda *a, **k: (0, "")),
                        mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": self._home()})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.shaping = workspace.open_workspace(self.ports, self.config, "Let users sign in")

    def _home(self) -> str:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        return home.name

    def test_abandon_accepte_un_shaping_interactif_ouvert_et_retire_son_worktree(self):
        path = self.shaping.context["repos"]["app"]["worktree"]
        report = launch.abandon(self.ports, self.shaping.id, "director")
        self.assertIn(f"Abandoned run {self.shaping.id}", report[0])
        self.assertNotIn(path, self.ports.orchestrator.worktrees)

    def test_le_quai_n_attend_pas_un_shaping_interactif_ouvert(self):
        dock.dock(self.ports, by="director")
        dock.settle(self.ports)
        self.assertEqual(configuring.dock_state().get("state"), "docked")

    def test_l_upgrade_ne_compte_pas_un_shaping_interactif_ouvert_comme_un_run_vivant(self):
        upgrade._refuse_while_runs_live(self.ports)  # ne doit pas lever UpgradeRefused


if __name__ == "__main__":
    unittest.main()
