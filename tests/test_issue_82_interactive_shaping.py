"""Reproduction of #82: an open interactive shaping (`runwright workspace`) can neither be parked nor abandoned, and
holds back the dock and the upgrade as long as it is not published.

Everything goes through the fakes (`FakeCodeHost`, `FakeOrchestrator`, `SqliteStore(":memory:")`) and a temporary
`RUNWRIGHT_HOME`."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import actions, config as configuring, dock, launch, publish, upgrade, workspace
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports

PROJECT = "acme/app"


class TestOpenInteractiveShaping(unittest.TestCase):
    def setUp(self):
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.config = {"project": PROJECT, "project_dir": "/repo", "repos": [{"name": "app", "path": "/repo"}]}
        self.ports = Ports(FakeCodeHost(), mail := FakeMail(), FakeWorktrees(), FakeOrchestrator(mail), self.store, self.config)
        for patcher in (mock.patch.object(actions, "_run", lambda *a, **k: (0, "")),
                        mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": self._home()})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.shaping = workspace.open_workspace(self.ports, self.config, "Let users sign in")

    def test_the_run_started_of_the_shaping_carries_the_instruction_fingerprint(self):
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

    def test_abandon_accepts_an_open_interactive_shaping_and_removes_its_worktree(self):
        path = self.shaping.context["repos"]["app"]["worktree"]
        report = launch.abandon(self.ports, self.shaping.id, "director")
        self.assertIn(f"Abandoned run {self.shaping.id}", report[0])
        self.assertNotIn(path, self.ports.worktrees.worktrees)

    def test_abandon_names_the_kept_branch(self):
        branch = self.shaping.context["repos"]["app"]["branch"]
        report = launch.abandon(self.ports, self.shaping.id, "director")
        self.assertIn(f"branch {branch} kept in app: delete it if it is not wanted", report)

    def test_an_abandoned_open_shaping_becomes_parked(self):
        launch.abandon(self.ports, self.shaping.id, "director")
        saved = self.store.load_run(self.shaping.id)
        self.assertEqual("parked", saved["status"])
        self.assertEqual("director", saved["context"]["abandoned"]["by"])
        self.assertEqual([], self.store.runs(live_only=True))

    def test_an_abandoned_failed_shaping_stays_failed(self):
        self.store.save_run({**self.store.load_run(self.shaping.id), "status": "failed"})
        launch.abandon(self.ports, self.shaping.id, "director")
        self.assertEqual("failed", self.store.load_run(self.shaping.id)["status"])

    def test_publish_refuses_an_abandoned_shaping(self):
        self.store.save_run({**self.store.load_run(self.shaping.id), "status": "failed"})
        launch.abandon(self.ports, self.shaping.id, "director")
        with self.assertRaisesRegex(publish.PublishError, "was abandoned: open a new shaping"):
            publish.publish(self.ports, self.config, self.shaping.id, [])

    def test_the_dock_does_not_wait_for_an_open_interactive_shaping(self):
        dock.dock(self.ports, by="director")
        dock.settle(self.ports)
        self.assertEqual(configuring.dock_state().get("state"), "docked")

    def test_the_upgrade_does_not_count_an_open_interactive_shaping_as_a_live_run(self):
        upgrade._refuse_while_runs_live(self.ports)  # must not raise UpgradeRefused


if __name__ == "__main__":
    unittest.main()
