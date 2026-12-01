"""Tests de `adze setup` : la boîte et les deux terminaux, relançable sans rien recréer."""

import os
import tempfile
import unittest
from unittest import mock

from adze import machine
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
        patcher = mock.patch.dict(os.environ, {"ADZE_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _open(self, title, command):
        self.opened.append((title, command))
        return f"term-{len(self.opened)}"

    def test_ouvre_la_boite_et_les_deux_terminaux_et_les_inscrit(self):
        report = machine.setup(self.ports, self.config)
        self.assertIn("first-mate", self.orch.opened)
        commands = dict(self.opened)
        self.assertIn("ADZE_CALLER=first-mate claude --model sonnet", commands["first-mate"])
        self.assertIn("/adze:first-mate", commands["first-mate"])
        self.assertIn("--settings", commands["first-mate"])
        self.assertIn("adze statusline", commands["first-mate"])  # sa statusline note le quota
        self.assertEqual(commands["monitor"], "adze monitor")
        agents = {a["name"]: a for a in self.ports.store.agents()}
        self.assertEqual((agents["first-mate"]["terminal"], agents["monitor"]["terminal"]), ("term-1", "term-2"))
        self.assertEqual(agents["first-mate"]["model"], "sonnet")
        self.assertTrue(any("first-mate terminal: created" in line for line in report))

    def test_le_first_mate_et_le_monitor_vivent_dans_le_dossier_d_adze_et_non_dans_un_projet(self):
        machine.setup(self.ports, {**self.config, "project_dir": "/work/app"})
        self.assertEqual(self.orch.folders, [self.home])
        self.assertEqual(self.cwds, {self.home})

    def test_relancer_ne_recree_pas_un_terminal_vivant(self):
        machine.setup(self.ports, self.config)
        report = machine.setup(self.ports, self.config)
        self.assertEqual(len(self.opened), 2)
        self.assertTrue(any("monitor terminal: already alive" in line for line in report))

    def test_recree_un_terminal_mort(self):
        machine.setup(self.ports, self.config)
        self.dead.add("term-2")
        machine.setup(self.ports, self.config)
        self.assertEqual([title for title, _ in self.opened], ["first-mate", "monitor", "monitor"])


if __name__ == "__main__":
    unittest.main()
