"""Tests of `runwright config --effective`: the config layers and what a launch would resolve."""

import os
import re
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from runwright import effective
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.fake_worktrees import FakeWorktrees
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
        """The displayed line of a key, columns tightened to two spaces."""
        lines = effective.render(effective.layered(str(self.project_dir), mission))
        found = next(line for line in lines if line.split()[0] == key)
        return re.sub(r" {2,}", "  ", found)


def _write(folder: Path, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.toml").write_text(text)


class SpecsRootTest(EffectiveTestCase):
    def test_without_a_setting_the_specs_root_is_specs_from_the_plugin(self):
        self.assertEqual('specs.dir  "specs"  plugin', self.line("specs.dir"))

    def test_the_project_sets_its_own_specs_root(self):
        for root in (".", "docs/specs"):
            with self.subTest(root=root):
                self.project(f'[specs]\ndir = "{root}"\n')
                self.assertEqual(f'specs.dir  "{root}"  project  (overrides plugin: "specs")', self.line("specs.dir"))


class DirectorStatusesTest(EffectiveTestCase):
    def test_c2_queue_director_shows_the_director_statuses_each_layer_completes(self):
        self.machine('[queue]\ndirector = ["to-design"]\n')
        self.project('[queue]\ndirector = ["to-spike"]\n')
        self.assertEqual('queue.director  ["proposed", "ready", "rework", "to-design", "to-spike"]  project  '
                         '(overrides machine: ["to-design"], plugin: ["rework"])', self.line("queue.director"))

    def test_c2_without_an_addition_the_line_says_proposed_ready_and_rework(self):
        self.assertEqual('queue.director  ["proposed", "ready", "rework"]  plugin', self.line("queue.director"))


class LayersTest(EffectiveTestCase):
    def test_e1_the_project_wins_over_the_plugin_and_says_so(self):
        self.project("[capacity]\nlanes = 3\n")
        self.assertEqual("capacity.building.lanes  3  project  (overrides plugin: 2)", self.line("capacity.building.lanes"))

    def test_e2_the_machine_wins_over_the_plugin(self):
        self.machine("[trust]\ndefault = \"full\"\n")
        self.assertEqual("trust.default  \"full\"  machine  (overrides plugin: \"review\")", self.line("trust.default"))

    def test_e3_a_key_of_the_plugin_alone_covers_nothing(self):
        self.assertEqual("monitor.interval_seconds  30  plugin", self.line("monitor.interval_seconds"))

    def test_e4_the_orders_of_the_active_mission_cover_the_project(self):
        self.project("[capacity]\nlanes = 3\n")
        mission = {"id": f"{PROJECT}:v1", "orders": {"config": {"capacity": {"lanes": 1}}}}
        self.assertEqual(f"capacity.building.lanes  1  mission {PROJECT}:v1  (overrides project: 3, plugin: 2)",
                         self.line("capacity.building.lanes", mission))

    def test_e5_without_repos_they_are_derived_from_the_project_folder(self):
        self.assertRegex(self.line("repos"), r"^repos  \[\{\"name\": \"app\", .*\}\]  derived$")


class LaunchViewTest(EffectiveTestCase):
    def setUp(self):
        super().setUp()
        self.host, self.store = FakeCodeHost(), SqliteStore(":memory:")
        self.addCleanup(self.store.close)

    def view(self, number: int) -> list[str]:
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        ports = Ports(self.host, mail := FakeMail(), FakeWorktrees(), FakeOrchestrator(mail), self.store, config)
        return effective.launch_view(ports, config, PROJECT, number)

    def test_e6_without_type_or_size_the_launch_says_build_and_the_machine_trust(self):
        self.machine('[trust]\ndefault = "full"\n')
        self.host.add_issue(PROJECT, 170, type="Task", fields={"Runwright Status": "ready"})
        lines = self.view(170)
        self.assertEqual([f"Launch of {PROJECT}#170", "workflow  build  (triggers ready.*, plugin; no Size)",
                          "trust  full  trust.default (machine)"], lines[:3])
        gates = [line for line in lines if line.startswith("gate ")]
        self.assertTrue(gates)
        self.assertEqual([], [line for line in gates if not line.endswith("  skip  trust.full")])
        self.assertEqual("A launcher's --trust/--gate can only tighten these.", lines[-1])

    def test_c2_the_cell_and_its_layer_are_said(self):
        self.project('[triggers]\n"ready.Task.large" = "quick"\n')
        self.host.add_issue(PROJECT, 171, type="Task", fields={"Runwright Status": "ready", "Runwright Size": "large"})
        self.assertIn("workflow  quick  (triggers ready.Task.large, project)", self.view(171))

    def test_c2_a_director_status_of_the_project_routes_to_its_workflow(self):
        self.project('[queue]\ndirector = ["to-spike"]\n[triggers]\n"to-spike.*" = "spike"\n')
        workflows = self.project_dir / ".runwright" / "workflows"
        workflows.mkdir()
        smallest = (Path(__file__).resolve().parent.parent / "workflows" / "qualify.yaml").read_text()
        (workflows / "spike.yaml").write_text(smallest.replace("name: qualify", "name: spike", 1))
        self.host.add_issue(PROJECT, 175, type="Task", fields={"Runwright Status": "to-spike", "Runwright Size": "small"})
        self.assertIn("workflow  spike  (triggers to-spike.*, project)", self.view(175))

    def test_a_ready_issue_of_the_removed_capability_type_shows_the_catch_all_cell(self):
        self.host.add_issue(PROJECT, 95, "Offline mode", type="Capability", fields={"Runwright Status": "ready"})
        self.assertIn("triggers ready.*, plugin", "\n".join(self.view(95)))

    def test_c2_an_empty_cell_says_none_then_the_trust_and_no_gate(self):
        self.project('[triggers]\n"ready.*.small" = ""\n')
        self.host.add_issue(PROJECT, 172, type="Task", fields={"Runwright Status": "ready", "Runwright Size": "small"})
        self.assertEqual([f"Launch of {PROJECT}#172", "workflow  none  (triggers ready.*.small, project)",
                          "trust  review  trust.default (plugin)"], self.view(172))

    def test_c2_a_status_without_a_cell_says_none(self):
        self.host.add_issue(PROJECT, 173, type="Task", fields={"Runwright Status": "running"})
        self.assertIn("workflow  none  (no trigger for running.Task.*)", self.view(173))

    def test_c4_a_wrong_cell_or_a_leftover_launch_by_size_refuses_the_view(self):
        self.host.add_issue(PROJECT, 174, type="Task", fields={"Runwright Status": "ready"})
        self.project('[triggers]\n"ready.Task.large" = "biuld"\n')
        with self.assertRaisesRegex(effective.LaunchViewError, r"unknown workflow 'biuld' in \[triggers\] \"ready.Task.large\" \(project\)"):
            self.view(174)
        self.project('[launch.by_size]\nsmall = "quick"\n')
        with self.assertRaisesRegex(effective.LaunchViewError, r"\[launch.by_type\] and \[launch.by_size\] are replaced by \[triggers\] \(project\)"):
            self.view(174)

    def test_e7_the_issue_block_beats_the_type_rule(self):
        self.host.add_issue(PROJECT, 12, type="Bug", body="```toml # runwright\nworkflow = \"build\"\n```", fields={"Runwright Status": "ready"})
        self.assertIn("workflow  build  (issue block workflow)", self.view(12))

    def test_e8_the_trust_field_translated_and_the_gate_of_the_block(self):
        self.host.add_issue(PROJECT, 13, fields={"Runwright Trust": "autopilot", "Runwright Status": "ready"},
                            body="```toml # runwright\ngates = { merge = \"ask\" }\n```")
        lines = self.view(13)
        self.assertIn("trust  full  issue field Runwright Trust", lines)
        self.assertIn("gate merge  ask  issue block gates", lines)

    def test_e9_a_live_run_shows_what_it_froze(self):
        self.host.add_issue(PROJECT, 14)
        self.store.save_run(asdict(RunState(id="build-14-ab12", workflow="build", family="building", project=PROJECT,
                                            issue=14, trust="review", gates={"merge": "ask"}, status="waiting")))
        self.project("[trust]\ndefault = \"full\"\n")
        self.assertEqual(["Run build-14-ab12 (waiting) froze at its launch:", "workflow  build  frozen",
                          "trust  review  frozen", "gate merge  ask  frozen"], self.view(14))
