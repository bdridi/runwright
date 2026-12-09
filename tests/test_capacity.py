"""Tests des couloirs par famille : refus, origine des valeurs, anomalies de config, vue du dashboard."""

import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from runwright import capacity
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config

PROJECT = "acme/app"


class CapacityCase(unittest.TestCase):
    """Un projet et une machine sur disque, une base en mémoire."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home, self.project_dir = self.root / "home", self.root / "app"
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)

    def write(self, folder: Path, text: str) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "config.toml").write_text(text)

    def project(self, text: str) -> None:
        self.write(self.project_dir / ".runwright", f'project = "{PROJECT}"\n{text}')

    def machine(self, text: str) -> None:
        self.write(self.home, text)

    def config(self) -> dict:
        return {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}

    def run_of(self, number: int, family: str = "shaping", project: str = PROJECT, status: str = "running", **state):
        self.store.save_run({"id": f"{family}-{project}-{number}", "workflow": "x", "family": family,
                             "project": project, "status": status, "context": {}, **state})

    def refusal(self, family: str = "shaping", mission: dict | None = None) -> str | None:
        return capacity.refusal(self.store, self.config(), mission, family, PROJECT)


class RefusalTest(CapacityCase):
    def test_un_projet_sans_couloir_libre_est_refuse_avec_la_valeur_et_sa_couche(self):
        self.run_of(1)
        self.assertIsNone(self.refusal())
        self.run_of(2)
        self.assertEqual("acme/app has no free shaping lane: 2 shaping runs alive, capacity.shaping.lanes is 2 (plugin)",
                         self.refusal())

    def test_la_couche_est_la_plus_forte_qui_donne_la_valeur(self):
        self.run_of(1)
        self.machine("[capacity.shaping]\nlanes = 1\n")
        self.assertIn("is 1 (machine)", self.refusal())
        self.project("[capacity.shaping]\nlanes = 1\n")
        self.assertIn("is 1 (project)", self.refusal())

    def test_la_machine_pleine_refuse_quel_que_soit_le_lanes_du_projet(self):
        self.project("[capacity.building]\nlanes = 9\n")
        for number in range(10):
            self.run_of(number, "building", project=f"acme/other{number % 3}")
        self.assertEqual("the machine has no free building lane: 10 building runs alive, "
                         "capacity.building.machine_lanes is 10", self.refusal("building"))

    def test_chaque_famille_a_ses_propres_couloirs(self):
        for number in range(10):
            self.run_of(number, "building", project="acme/other")
        self.assertIsNone(self.refusal("shaping"))
        self.assertIsNotNone(self.refusal("building"))
        for number in (1, 2):
            self.run_of(number)
        self.assertIn("no free shaping lane", self.refusal("shaping"))

    def test_la_session_de_shaping_en_direct_ne_prend_aucun_couloir(self):
        self.run_of(1, trust="interactive")
        self.run_of(2)
        self.assertEqual([f"shaping-{PROJECT}-2"], [run["id"] for run in capacity.live_runs(self.store, None, "shaping")])
        self.assertIsNone(self.refusal())


class MachineOnlyTest(CapacityCase):
    def test_machine_lanes_dans_la_config_d_un_projet_refuse_le_lancement(self):
        for text in ("[capacity.building]\nmachine_lanes = 20\n", "[capacity]\nmachine_lanes = 20\n"):
            with self.subTest(text=text):
                self.project(text)
                self.assertEqual("capacity.building.machine_lanes is set in the project config: it is machine-only, "
                                 "set it in ~/.runwright/config.toml", self.refusal("building"))
                self.assertIn("machine-only", self.refusal("shaping"))  # toute famille du projet est refusée

    def test_la_machine_peut_le_donner(self):
        self.machine("[capacity.building]\nmachine_lanes = 20\n")
        self.assertIsNone(self.refusal("building"))


class FindingsTest(CapacityCase):
    def findings(self):
        layers = capacity.layers_of(self.config(), None)
        return capacity.errors(self.config(), layers), capacity.warnings(self.config(), layers)

    def test_au_dessus_du_plafond_est_une_erreur_sans_avertissement(self):
        self.project("[capacity.building]\nlanes = 11\n")
        self.assertEqual((["capacity.building.lanes is 11 (project), above capacity.building.machine_lanes 10"], []),
                         self.findings())

    def test_la_moitie_de_la_machine_ou_plus_est_un_avertissement(self):
        self.project("[capacity.shaping]\nlanes = 5\n")
        self.assertEqual(([], ["capacity.shaping.lanes is 5 (project), 50% of capacity.shaping.machine_lanes 10: "
                               "one project can take half the machine"]), self.findings())

    def test_les_defauts_ne_disent_rien(self):
        self.assertEqual(([], []), self.findings())


class ViewTest(CapacityCase):
    """La part « config » de la capacité du dashboard, sur les projets inscrits."""

    def register(self, alias: str, text: str) -> None:
        folder = self.root / alias
        self.write(folder / ".runwright", f'project = "acme/{alias}"\n{text}')
        self.registry += f'[projects.{alias}]\nproject = "acme/{alias}"\npath = "{folder}"\n'
        self.machine(self.registry)

    def setUp(self):
        super().setUp()
        self.registry = ""

    def view(self) -> dict:
        return capacity.view(self.store, load_config(None))

    def test_une_ligne_par_projet_avec_la_valeur_la_couche_et_la_mission(self):
        self.register("app", "")
        self.register("web", "[capacity.shaping]\nlanes = 6\n")
        self.store.save_mission({"id": "acme/app:v1", "project": "acme/app", "milestone": "v1", "captain": "c",
                                 "status": "active", "orders": {"config": {"capacity": {"lanes": 4}}},
                                 "budget_usd": None, "spent_usd": 0.0, "report": None})
        view = self.view()
        self.assertEqual({"building": 10, "shaping": 10}, view["machine"])
        self.assertEqual({"mission": "acme/app:v1", "building": {"lanes": 4, "layer": "mission"},
                          "shaping": {"lanes": 2, "layer": "plugin"}}, view["projects"]["acme/app"])
        self.assertEqual({"mission": None, "building": {"lanes": 2, "layer": "plugin"},
                          "shaping": {"lanes": 6, "layer": "project"}}, view["projects"]["acme/web"])
        self.assertEqual([{"status": "warning", "project": "acme/web",
                           "detail": "capacity.shaping.lanes is 6 (project), 60% of capacity.shaping.machine_lanes 10: "
                                     "one project can take half the machine"}], view["findings"])

    def test_le_plafond_de_la_machine_dit_sa_couche(self):
        self.assertEqual({"building": "plugin", "shaping": "plugin"}, self.view()["machine_layer"])
        self.machine("[capacity.building]\nmachine_lanes = 4\n")
        self.assertEqual({"building": "machine", "shaping": "plugin"}, self.view()["machine_layer"])

    def test_un_projet_illisible_a_un_constat_et_pas_de_ligne(self):
        self.register("bad", "[capacity\n")
        view = self.view()
        self.assertEqual({}, view["projects"])
        self.assertEqual([("failing", "acme/bad")], [(f["status"], f["project"]) for f in view["findings"]])
