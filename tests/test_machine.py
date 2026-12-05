"""Tests de `runwright setup` (la boîte, les trois terminaux, le lanceur ; relançable sans rien recréer) et de
l'installation du lanceur (jamais dans le vrai `~/.local/bin` : la cible est injectée)."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import machine, monitor
from tests.test_launch import make_ports


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.orch = self.ports.orchestrator
        self.opened: list[tuple[str, str]] = []
        self.dead: set[str] = set()
        self.cwds: set[str] = set()
        self.orch.open_terminal = lambda title, command, cwd: self.cwds.add(cwd) or self._open(title, command)
        self.orch.terminal_alive = lambda terminal: terminal not in self.dead
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = home.name
        self.launcher = Path(home.name, "bin", "runwright")
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _open(self, title, command):
        self.opened.append((title, command))
        return f"term-{len(self.opened)}"

    def _setup(self, config=None):
        return machine.setup(self.ports, config or self.config, launcher=self.launcher,
                             path_env=str(self.launcher.parent))

    def test_ouvre_la_boite_et_les_trois_terminaux_et_les_inscrit(self):
        report = self._setup()
        self.assertIn("first-mate", self.orch.opened)
        commands = dict(self.opened)
        self.assertIn("RUNWRIGHT_CALLER=first-mate claude --model sonnet", commands["first-mate"])
        self.assertIn("/runwright:first-mate", commands["first-mate"])
        self.assertIn("--settings", commands["first-mate"])
        self.assertIn("runwright statusline", commands["first-mate"])  # sa statusline note le quota
        self.assertEqual(commands["monitor"], "runwright monitor")
        self.assertEqual(commands["dashboard"], "runwright dashboard")
        agents = {a["name"]: a for a in self.ports.store.agents()}
        self.assertEqual([agents[name]["terminal"] for name in ("first-mate", "monitor", "dashboard")],
                         ["term-1", "term-2", "term-3"])
        self.assertEqual(agents["first-mate"]["model"], "sonnet")
        self.assertTrue(any("first-mate terminal: created" in line for line in report))

    def test_le_first_mate_demarre_sans_remote_control_quand_le_reglage_le_coupe(self):
        self._setup({**self.config, "agents": {**self.config.get("agents", {}), "remote_control": False}})
        self.assertNotIn("--remote-control", dict(self.opened)["first-mate"])

    def test_installe_le_lanceur_avant_les_terminaux(self):
        report = self._setup()
        self.assertTrue(os.access(self.launcher, os.X_OK))
        self.assertLess(next(i for i, line in enumerate(report) if line.startswith("launcher")),
                        next(i for i, line in enumerate(report) if "terminal" in line))

    def test_le_first_mate_et_les_services_vivent_dans_le_dossier_de_runwright_et_non_dans_un_projet(self):
        self._setup({**self.config, "project_dir": "/work/app"})
        self.assertEqual(self.orch.folders, [self.home])
        self.assertEqual(self.cwds, {self.home})

    def test_relancer_ne_recree_pas_un_terminal_vivant(self):
        self._setup()
        report = self._setup()
        self.assertEqual(len(self.opened), 3)
        self.assertTrue(any("monitor terminal: already alive" in line for line in report))
        self.assertTrue(any("dashboard terminal: already alive" in line for line in report))

    def test_retire_les_captains_clos_une_seule_fois_sans_toucher_aux_autres(self):
        self._setup()
        for name, status in (("captain:acme/app:OLD", "closed"), ("captain:acme/app:NOW", "running")):
            self.orch.open_box(name, name)
            self.ports.store.save_agent(name, f"term-{name}", status)
        report = self._setup()
        self.assertEqual([line for line in report if "captain" in line], ["captain:acme/app:OLD: closed captain removed"])
        self.assertEqual(self.orch.closed, ["term-captain:acme/app:OLD"])
        self.assertEqual(self.orch.closed_boxes, ["captain:acme/app:OLD"])
        self.assertEqual(sorted(a["name"] for a in self.ports.store.agents()),
                         ["captain:acme/app:NOW", "dashboard", "first-mate", "monitor"])
        self.assertFalse(any("captain" in line for line in self._setup()))

    def test_recree_un_terminal_mort(self):
        self._setup()
        self.dead.add("term-3")
        self._setup()
        self.assertEqual([title for title, _ in self.opened], ["first-mate", "monitor", "dashboard", "dashboard"])

    def test_le_dashboard_n_est_ni_reveille_ni_juge(self):
        index = Path(machine.__file__).parent / "dashboard" / "index.html"
        self._setup()
        self.assertNotIn(machine.DASHBOARD, [a["name"] for a in monitor._judging_agents(self.ports)])
        status = next(a["status"] for a in self.ports.store.agents() if a["name"] == machine.DASHBOARD)
        self.assertIn(f"'{status}'", next(line for line in index.read_text().splitlines()
                                          if line.startswith("const AGENT_OK")))


class InstallLauncherTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bin = Path(folder.name, "bin")
        self.target = self.bin / "runwright"

    def _install(self, path_env=None):
        return machine.install_launcher(self.target, str(self.bin) if path_env is None else path_env)

    def test_copie_le_lanceur_executable(self):
        self.assertEqual(self._install(), [f"launcher {self.target}: installed"])
        self.assertEqual(self.target.read_text(), machine.LAUNCHER_SOURCE.read_text())
        self.assertTrue(os.access(self.target, os.X_OK))
        self.assertEqual(self._install(), [f"launcher {self.target}: already up to date"])

    def test_remplace_un_ancien_lanceur_qui_porte_le_marqueur(self):
        self.bin.mkdir()
        self.target.write_text(f"#!/usr/bin/env python3\n{machine.LAUNCHER_MARK}\nold\n")
        self.assertEqual(self._install(), [f"launcher {self.target}: updated"])
        self.assertEqual(self.target.read_text(), machine.LAUNCHER_SOURCE.read_text())

    def test_remplace_le_lien_de_l_ancienne_installation_sans_toucher_sa_cible(self):
        old = self.bin.parent / "release" / "bin" / "runwright"
        old.parent.mkdir(parents=True)
        old.write_text("old entry point")
        self.bin.mkdir()
        self.target.symlink_to(old)
        self.assertIn("replaced the link to", self._install()[0])
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(old.read_text(), "old entry point")

    def test_laisse_intact_un_fichier_etranger_et_le_dit(self):
        self.bin.mkdir()
        self.target.write_text("#!/bin/sh\necho mine\n")
        report = self._install()
        self.assertIn("is not runwright's launcher: left alone", report[0])
        self.assertEqual(self.target.read_text(), "#!/bin/sh\necho mine\n")

    def test_avertit_quand_le_dossier_n_est_pas_dans_le_path(self):
        report = self._install(path_env="/usr/bin:/bin")
        self.assertIn(f"warning: {self.bin} is not in your PATH", report[-1])


if __name__ == "__main__":
    unittest.main()
