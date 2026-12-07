"""Reproduction de #82 : un shaping interactif (`runwright workspace`) ouvert ne se parque ni ne s'abandonne, et
retient le quai et l'upgrade tant qu'il n'est pas publié.

Tout passe par les fakes (`FakeCodeHost`, `FakeOrchestrator`, `SqliteStore(":memory:")`) et un `RUNWRIGHT_HOME`
temporaire."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import actions, config as configuring, dock, launch, publish, upgrade, workspace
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

    def test_le_run_started_du_shaping_porte_l_empreinte_des_instructions(self):
        roles = Path(os.environ["RUNWRIGHT_HOME"]) / "roles"
        roles.mkdir()
        (roles / "product.md").write_text("Challenge the request.")
        shaping = workspace.open_workspace(self.ports, {**self.config, "roles": {"product": {}}}, "Sign out")
        recorded = self.store.events(shaping.id, "run_started")[0]["data"]["instructions"]
        self.assertRegex(recorded["hash"], r"^[0-9a-f]{64}$")
        self.assertIn("machine:roles/product.md", [file["path"] for file in recorded["files"]])

    def _home(self) -> str:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        return home.name

    def test_abandon_accepte_un_shaping_interactif_ouvert_et_retire_son_worktree(self):
        path = self.shaping.context["repos"]["app"]["worktree"]
        report = launch.abandon(self.ports, self.shaping.id, "director")
        self.assertIn(f"Abandoned run {self.shaping.id}", report[0])
        self.assertNotIn(path, self.ports.orchestrator.worktrees)

    def test_abandon_nomme_la_branche_gardee(self):
        branch = self.shaping.context["repos"]["app"]["branch"]
        report = launch.abandon(self.ports, self.shaping.id, "director")
        self.assertIn(f"branch {branch} kept in app: delete it if it is not wanted", report)

    def test_un_shaping_ouvert_abandonne_devient_parque(self):
        launch.abandon(self.ports, self.shaping.id, "director")
        saved = self.store.load_run(self.shaping.id)
        self.assertEqual("parked", saved["status"])
        self.assertEqual("director", saved["context"]["abandoned"]["by"])
        self.assertEqual([], self.store.runs(live_only=True))

    def test_un_shaping_failed_abandonne_reste_failed(self):
        self.store.save_run({**self.store.load_run(self.shaping.id), "status": "failed"})
        launch.abandon(self.ports, self.shaping.id, "director")
        self.assertEqual("failed", self.store.load_run(self.shaping.id)["status"])

    def test_publish_refuse_un_shaping_abandonne(self):
        self.store.save_run({**self.store.load_run(self.shaping.id), "status": "failed"})
        launch.abandon(self.ports, self.shaping.id, "director")
        with self.assertRaisesRegex(publish.PublishError, "was abandoned: open a new shaping"):
            publish.publish(self.ports, self.config, self.shaping.id, [])

    def test_le_quai_n_attend_pas_un_shaping_interactif_ouvert(self):
        dock.dock(self.ports, by="director")
        dock.settle(self.ports)
        self.assertEqual(configuring.dock_state().get("state"), "docked")

    def test_l_upgrade_ne_compte_pas_un_shaping_interactif_ouvert_comme_un_run_vivant(self):
        upgrade._refuse_while_runs_live(self.ports)  # ne doit pas lever UpgradeRefused


if __name__ == "__main__":
    unittest.main()
