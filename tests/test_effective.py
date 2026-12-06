"""Tests de `runwright config --effective` : les couches de la config et ce qu'un lancement résoudrait."""

import os
import re
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from runwright import effective
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config
from runwright.engine import Ports, RunState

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


class DirectorStatusesTest(EffectiveTestCase):
    def test_c2_queue_director_montre_les_statuts_du_director_que_chaque_couche_complete(self):
        self.machine('[queue]\ndirector = ["to-design"]\n')
        self.project('[queue]\ndirector = ["to-spike"]\n')
        self.assertEqual('queue.director  ["proposed", "ready", "rework", "to-design", "to-spike"]  project  '
                         '(overrides machine: ["to-design"], plugin: ["rework"])', self.line("queue.director"))

    def test_c2_sans_ajout_la_ligne_dit_proposed_ready_et_rework(self):
        self.assertEqual('queue.director  ["proposed", "ready", "rework"]  plugin', self.line("queue.director"))


class LayersTest(EffectiveTestCase):
    def test_e1_le_projet_l_emporte_sur_le_plugin_et_le_dit(self):
        self.project("[capacity]\nlanes = 3\n")
        self.assertEqual("capacity.building.lanes  3  project  (overrides plugin: 2)", self.line("capacity.building.lanes"))

    def test_e2_la_machine_l_emporte_sur_le_plugin(self):
        self.machine("[trust]\ndefault = \"full\"\n")
        self.assertEqual("trust.default  \"full\"  machine  (overrides plugin: \"review\")", self.line("trust.default"))

    def test_e3_une_cle_du_plugin_seul_ne_couvre_rien(self):
        self.assertEqual("monitor.interval_seconds  30  plugin", self.line("monitor.interval_seconds"))

    def test_e4_les_ordres_de_la_mission_active_couvrent_le_projet(self):
        self.project("[capacity]\nlanes = 3\n")
        mission = {"id": f"{PROJECT}:v1", "orders": {"config": {"capacity": {"lanes": 1}}}}
        self.assertEqual(f"capacity.building.lanes  1  mission {PROJECT}:v1  (overrides project: 3, plugin: 2)",
                         self.line("capacity.building.lanes", mission))

    def test_e5_sans_repos_ils_sont_derives_du_dossier_du_projet(self):
        self.assertRegex(self.line("repos"), r"^repos  \[\{\"name\": \"app\", .*\}\]  derived$")


class LaunchViewTest(EffectiveTestCase):
    def setUp(self):
        super().setUp()
        self.host, self.store = FakeCodeHost(), SqliteStore(":memory:")
        self.addCleanup(self.store.close)

    def view(self, number: int) -> list[str]:
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        ports = Ports(self.host, FakeOrchestrator(), self.store, config)
        return effective.launch_view(ports, config, PROJECT, number)

    def test_e6_sans_type_ni_size_le_lancement_dit_build_et_la_confiance_de_la_machine(self):
        self.machine('[trust]\ndefault = "full"\n')
        self.host.add_issue(PROJECT, 170, type="Task", fields={"Runwright Status": "ready"})
        lines = self.view(170)
        self.assertEqual([f"Launch of {PROJECT}#170", "workflow  build  (triggers ready.*, plugin; no Size)",
                          "trust  full  trust.default (machine)"], lines[:3])
        gates = [line for line in lines if line.startswith("gate ")]
        self.assertTrue(gates)
        self.assertEqual([], [line for line in gates if not line.endswith("  skip  trust.full")])
        self.assertEqual("A launcher's --trust/--gate can only tighten these.", lines[-1])

    def test_c2_la_cellule_et_sa_couche_sont_dites(self):
        self.project('[triggers]\n"ready.Task.large" = "frame"\n')
        self.host.add_issue(PROJECT, 171, type="Task", fields={"Runwright Status": "ready", "Runwright Size": "large"})
        self.assertIn("workflow  frame  (triggers ready.Task.large, project)", self.view(171))

    def test_c2_un_statut_du_director_du_projet_route_vers_son_workflow(self):
        self.project('[queue]\ndirector = ["to-spike"]\n[triggers]\n"to-spike.*" = "spike"\n')
        workflows = self.project_dir / ".runwright" / "workflows"
        workflows.mkdir()
        smallest = (Path(__file__).resolve().parent.parent / "workflows" / "qualify.yaml").read_text()
        (workflows / "spike.yaml").write_text(smallest.replace("name: qualify", "name: spike", 1))
        self.host.add_issue(PROJECT, 175, type="Task", fields={"Runwright Status": "to-spike", "Runwright Size": "small"})
        self.assertIn("workflow  spike  (triggers to-spike.*, project)", self.view(175))

    def test_c1_une_capability_ready_part_en_frame_de_la_table_du_plugin(self):
        self.host.add_issue(PROJECT, 95, "Offline mode", type="Capability", fields={"Runwright Status": "ready"})
        self.assertIn("workflow  frame  (triggers ready.Capability, plugin)", self.view(95))

    def test_c2_une_cellule_vide_dit_none_puis_la_confiance_et_aucun_gate(self):
        self.project('[triggers]\n"ready.*.small" = ""\n')
        self.host.add_issue(PROJECT, 172, type="Task", fields={"Runwright Status": "ready", "Runwright Size": "small"})
        self.assertEqual([f"Launch of {PROJECT}#172", "workflow  none  (triggers ready.*.small, project)",
                          "trust  review  trust.default (plugin)"], self.view(172))

    def test_c2_un_statut_sans_cellule_dit_none(self):
        self.host.add_issue(PROJECT, 173, type="Task", fields={"Runwright Status": "running"})
        self.assertIn("workflow  none  (no trigger for running.Task.*)", self.view(173))

    def test_c4_une_cellule_fausse_ou_un_reste_de_launch_by_size_refuse_la_vue(self):
        self.host.add_issue(PROJECT, 174, type="Task", fields={"Runwright Status": "ready"})
        self.project('[triggers]\n"ready.Task.large" = "biuld"\n')
        with self.assertRaisesRegex(effective.LaunchViewError, r"unknown workflow 'biuld' in \[triggers\] \"ready.Task.large\" \(project\)"):
            self.view(174)
        self.project('[launch.by_size]\nsmall = "quick"\n')
        with self.assertRaisesRegex(effective.LaunchViewError, r"\[launch.by_type\] and \[launch.by_size\] are replaced by \[triggers\] \(project\)"):
            self.view(174)

    def test_e7_le_bloc_de_l_issue_bat_la_regle_du_type(self):
        self.host.add_issue(PROJECT, 12, type="Bug", body="```toml # runwright\nworkflow = \"build\"\n```", fields={"Runwright Status": "ready"})
        self.assertIn("workflow  build  (issue block workflow)", self.view(12))

    def test_e8_le_champ_trust_traduit_et_le_gate_du_bloc(self):
        self.host.add_issue(PROJECT, 13, fields={"Runwright Trust": "autopilot", "Runwright Status": "ready"},
                            body="```toml # runwright\ngates = { merge = \"ask\" }\n```")
        lines = self.view(13)
        self.assertIn("trust  full  issue field Runwright Trust", lines)
        self.assertIn("gate merge  ask  issue block gates", lines)

    def test_e9_un_run_vivant_montre_ce_qu_il_a_fige(self):
        self.host.add_issue(PROJECT, 14)
        self.store.save_run(asdict(RunState(id="build-14-ab12", workflow="build", family="building", project=PROJECT,
                                            issue=14, trust="review", gates={"merge": "ask"}, status="waiting")))
        self.project("[trust]\ndefault = \"full\"\n")
        self.assertEqual(["Run build-14-ab12 (waiting) froze at its launch:", "workflow  build  frozen",
                          "trust  review  frozen", "gate merge  ask  frozen"], self.view(14))
