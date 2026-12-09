"""Tests of the lanes per family: refusals, origin of the values, config anomalies, dashboard view."""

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
    """A project and a machine on disk, a database in memory."""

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
    def test_a_project_without_a_free_lane_is_refused_with_the_value_and_its_layer(self):
        self.run_of(1)
        self.assertIsNone(self.refusal())
        self.run_of(2)
        self.assertEqual("acme/app has no free shaping lane: 2 shaping runs alive, capacity.shaping.lanes is 2 (plugin)",
                         self.refusal())

    def test_the_layer_is_the_strongest_that_gives_the_value(self):
        self.run_of(1)
        self.machine("[capacity.shaping]\nlanes = 1\n")
        self.assertIn("is 1 (machine)", self.refusal())
        self.project("[capacity.shaping]\nlanes = 1\n")
        self.assertIn("is 1 (project)", self.refusal())

    def test_a_full_machine_refuses_whatever_the_project_lanes(self):
        self.project("[capacity.building]\nlanes = 9\n")
        for number in range(10):
            self.run_of(number, "building", project=f"acme/other{number % 3}")
        self.assertEqual("the machine has no free building lane: 10 building runs alive, "
                         "capacity.building.machine_lanes is 10", self.refusal("building"))

    def test_each_family_has_its_own_lanes(self):
        for number in range(10):
            self.run_of(number, "building", project="acme/other")
        self.assertIsNone(self.refusal("shaping"))
        self.assertIsNotNone(self.refusal("building"))
        for number in (1, 2):
            self.run_of(number)
        self.assertIn("no free shaping lane", self.refusal("shaping"))

    def test_the_live_shaping_session_takes_no_lane(self):
        self.run_of(1, trust="interactive")
        self.run_of(2)
        self.assertEqual([f"shaping-{PROJECT}-2"], [run["id"] for run in capacity.live_runs(self.store, None, "shaping")])
        self.assertIsNone(self.refusal())


class MachineOnlyTest(CapacityCase):
    def test_machine_lanes_in_a_project_config_refuses_the_launch(self):
        for text in ("[capacity.building]\nmachine_lanes = 20\n", "[capacity]\nmachine_lanes = 20\n"):
            with self.subTest(text=text):
                self.project(text)
                self.assertEqual("capacity.building.machine_lanes is set in the project config: it is machine-only, "
                                 "set it in ~/.runwright/config.toml", self.refusal("building"))
                self.assertIn("machine-only", self.refusal("shaping"))  # every family of the project is refused

    def test_the_machine_can_give_it(self):
        self.machine("[capacity.building]\nmachine_lanes = 20\n")
        self.assertIsNone(self.refusal("building"))


class FindingsTest(CapacityCase):
    def findings(self):
        layers = capacity.layers_of(self.config(), None)
        return capacity.errors(self.config(), layers), capacity.warnings(self.config(), layers)

    def test_above_the_ceiling_is_an_error_without_a_warning(self):
        self.project("[capacity.building]\nlanes = 11\n")
        self.assertEqual((["capacity.building.lanes is 11 (project), above capacity.building.machine_lanes 10"], []),
                         self.findings())

    def test_half_of_the_machine_or_more_is_a_warning(self):
        self.project("[capacity.shaping]\nlanes = 5\n")
        self.assertEqual(([], ["capacity.shaping.lanes is 5 (project), 50% of capacity.shaping.machine_lanes 10: "
                               "one project can take half the machine"]), self.findings())

    def test_the_defaults_say_nothing(self):
        self.assertEqual(([], []), self.findings())


class ViewTest(CapacityCase):
    """The "config" share of the dashboard's capacity, over the registered projects."""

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

    def test_one_row_per_project_with_the_value_the_layer_and_the_mission(self):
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

    def test_the_machine_ceiling_says_its_layer(self):
        self.assertEqual({"building": "plugin", "shaping": "plugin"}, self.view()["machine_layer"])
        self.machine("[capacity.building]\nmachine_lanes = 4\n")
        self.assertEqual({"building": "machine", "shaping": "plugin"}, self.view()["machine_layer"])

    def test_an_unreadable_project_has_a_finding_and_no_row(self):
        self.register("bad", "[capacity\n")
        view = self.view()
        self.assertEqual({}, view["projects"])
        self.assertEqual([("failing", "acme/bad")], [(f["status"], f["project"]) for f in view["findings"]])
