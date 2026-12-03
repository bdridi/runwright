"""Tests de `runwright config --effective` : les couches de la config et ce qu'un lancement résoudrait."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import effective

PROJECT = "acme/app"


class EffectiveTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "home"
        self.project_dir = Path(folder.name) / "app"
        self.project_dir.mkdir()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def machine(self, text: str) -> None:
        _write(self.home, text)

    def project(self, text: str) -> None:
        _write(self.project_dir / ".runwright", text)

    def line(self, key: str, mission: dict | None = None) -> str:
        """La ligne affichée d'une clé, colonnes resserrées à deux espaces."""
        lines = effective.render(effective.layered(str(self.project_dir), mission))
        found = next(line for line in lines if line.split()[0] == key)
        return re.sub(r" {2,}", "  ", found)


def _write(folder: Path, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.toml").write_text(text)


class LayersTest(EffectiveTestCase):
    def test_e1_le_projet_l_emporte_sur_le_plugin_et_le_dit(self):
        self.project("[capacity]\nlanes = 3\n")
        self.assertEqual("capacity.lanes  3  project  (overrides plugin: 2)", self.line("capacity.lanes"))

    def test_e2_la_machine_l_emporte_sur_le_plugin(self):
        self.machine("[trust]\ndefault = \"full\"\n")
        self.assertEqual("trust.default  \"full\"  machine  (overrides plugin: \"review\")", self.line("trust.default"))

    def test_e3_une_cle_du_plugin_seul_ne_couvre_rien(self):
        self.assertEqual("monitor.interval_seconds  30  plugin", self.line("monitor.interval_seconds"))

    def test_e4_les_ordres_de_la_mission_active_couvrent_le_projet(self):
        self.project("[capacity]\nlanes = 3\n")
        mission = {"id": f"{PROJECT}:v1", "orders": {"config": {"capacity": {"lanes": 1}}}}
        self.assertEqual(f"capacity.lanes  1  mission {PROJECT}:v1  (overrides project: 3, plugin: 2)",
                         self.line("capacity.lanes", mission))

    def test_e5_sans_repos_ils_sont_derives_du_dossier_du_projet(self):
        self.assertRegex(self.line("repos"), r"^repos  \[\{\"name\": \"app\", .*\}\]  derived$")
