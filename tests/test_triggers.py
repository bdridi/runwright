"""Tests of the trigger table: the most precise cell wins, across the layers."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import capacity, triggers
from runwright.config import director_statuses, load_config
from runwright.ports.code_host import Issue

READY = {"Runwright Status": "ready"}


class TriggersCase(unittest.TestCase):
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

    def route(self, type=None, size=None, status="ready", body=""):
        fields = {"Runwright Status": status, **({"Runwright Size": size} if size else {})}
        issue = Issue(number=1, title="x", type=type, fields=fields, body=body)
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        return triggers.route_for(issue, config, capacity.layers_of(config, None))

    def workflow(self, **issue) -> str:
        return self.route(**issue).workflow


def _write(folder: Path, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.toml").write_text(text)


class MostSpecificCellTest(TriggersCase):
    def test_c1_a_project_cell_decides_a_large_task_and_the_size_decides_the_others(self):
        self.project('[triggers]\n"ready.Task.large" = "quick"\n')
        self.assertEqual("quick", self.workflow(type="Task", size="large"))
        self.assertEqual("strict-quick", self.workflow(type="Task", size="small"))
        self.assertEqual("strict-quick", self.workflow(type="Task", size="tiny"))
        self.assertEqual("heal", self.workflow(type="Bug", size="large"))

    def test_c1_the_machine_cell_decides_when_the_project_says_nothing(self):
        self.machine('[triggers]\n"ready.*.small" = "quick"\n')
        self.assertEqual("quick", self.workflow(type="Task", size="small"))
        self.assertEqual("build", self.workflow(type="Task", size="medium"))

    def test_c1_the_project_wins_over_the_machine_for_a_same_cell(self):
        self.machine('[triggers]\n"ready.*.small" = "quick"\n')
        self.project('[triggers]\n"ready.*.small" = "build"\n')
        self.assertEqual("build", self.workflow(size="small"))

    def test_c1_an_empty_cell_starts_nothing_and_says_so(self):
        self.project('[triggers]\n"ready.*.small" = ""\n')
        route = self.route(type="Task", size="small")
        self.assertEqual(("", "triggers ready.*.small, project"), (route.workflow, route.reason))

    def test_c1_an_empty_cell_stops_the_search(self):
        self.project('[triggers]\n"ready.Task" = ""\n')
        self.assertEqual("", self.workflow(type="Task", size="large"))
        self.assertEqual("build", self.workflow(type="Feature", size="large"))

    def test_c1_the_project_ready_star_does_not_beat_the_plugin_ready_bug(self):
        self.project('[triggers]\n"ready.*" = "quick"\n')
        self.assertEqual("heal", self.workflow(type="Bug"))
        self.assertEqual("quick", self.workflow(type="Task"))

    def test_c1_the_issue_block_beats_the_table(self):
        route = self.route(type="Bug", size="small", body='```toml # runwright\nworkflow = "quick"\n```')
        self.assertEqual(("quick", "issue block workflow"), (route.workflow, route.reason))

    def test_c1_the_block_only_replaces_the_workflow_a_cell_names(self):
        block = '```toml # runwright\nworkflow = "build"\n```'
        route = self.route(type="Task", status="proposed", body=block)
        self.assertEqual(("", "no trigger for proposed.Task.*"), (route.workflow, route.reason))
        self.project('[triggers]\n"ready.Task" = ""\n')
        route = self.route(type="Task", body=block)
        self.assertEqual(("", "triggers ready.Task, project"), (route.workflow, route.reason))
        self.assertEqual("build", self.workflow(type="Bug", body=block))

    def test_c1_an_unreadable_block_is_only_read_if_the_status_triggers(self):
        broken = "```toml # runwright\nworkflow =\n```"
        self.assertEqual("", self.workflow(type="Task", status="proposed", body=broken))
        with self.assertRaisesRegex(ValueError, "unreadable"):
            self.route(type="Task", body=broken)

    def test_c1_a_status_without_a_cell_starts_nothing_and_says_so(self):
        route = self.route(type="Task", size="small", status="running")
        self.assertEqual(("", "no trigger for running.Task.small"), (route.workflow, route.reason))
        self.assertEqual("no trigger for proposed.Task.*", self.route(type="Task", status="proposed").reason)

    def test_c1_a_proposed_opportunity_leaves_for_qualify(self):
        self.assertEqual("qualify", self.workflow(type="Opportunity", status="proposed"))
        self.project('[triggers]\n"proposed.Opportunity" = ""\n')
        self.assertEqual("", self.workflow(type="Opportunity", status="proposed"))

    def test_c2_an_idea_and_a_need_trigger_nothing_but_a_rework_replays_the_last_run(self):
        for kind in ("Idea", "Need"):
            for status in ("ready", "proposed"):
                self.assertEqual("", self.workflow(type=kind, status=status, size="large"), (kind, status))
        self.assertEqual("last", self.workflow(type="Idea", status="rework"))

    def test_c1_the_size_of_the_block_is_not_read(self):
        self.assertEqual("build", self.workflow(body='```toml # runwright\nsize = "small"\n```'))


class LastTest(TriggersCase):
    def test_c1_a_rework_routes_to_last_and_the_block_does_not_replace_it(self):
        self.assertEqual(triggers.Route("last", "triggers rework.*, plugin"), self.route(status="rework", type="Task"))
        block = '```toml # runwright\nworkflow = "heal"\n```'
        self.assertEqual(triggers.Route("last", "triggers rework.*, plugin"),
                         self.route(status="rework", type="Task", body=block))

    def test_c1_a_project_cell_naming_a_workflow_or_empty_replaces_last(self):
        self.project('[triggers]\n"rework.Task" = "build"\n"rework.Bug" = ""\n')
        self.assertEqual("build", self.workflow(status="rework", type="Task"))
        self.assertEqual("", self.workflow(status="rework", type="Bug"))
        self.assertEqual("last", self.workflow(status="rework", type="Feature"))


class ReasonTest(TriggersCase):
    def test_the_reason_names_the_cell_and_the_strongest_layer(self):
        self.project('[triggers]\n"ready.Task.large" = "quick"\n')
        self.assertEqual("triggers ready.Task.large, project", self.route(type="Task", size="large").reason)
        self.assertEqual("triggers ready.Bug, plugin", self.route(type="Bug").reason)
        self.machine('[triggers]\n"ready.Bug" = "quick"\n')
        self.assertEqual("triggers ready.Bug, machine", self.route(type="Bug").reason)

    def test_the_fallback_is_said_when_the_catch_all_cell_decided_without_a_known_size(self):
        for kwargs, fallback in (({}, "no type nor Size"), ({"type": "Task"}, "no Size"), ({"size": "XL"}, "unknown Size 'XL'")):
            with self.subTest(kwargs=kwargs):
                route = self.route(**kwargs)
                self.assertEqual(("build", "triggers ready.*, plugin", fallback), (route.workflow, route.reason, route.fallback))

    def test_what_a_precise_cell_decided_is_never_a_fallback(self):
        for kwargs in ({"type": "Bug"}, {"size": "small"}, {"type": "Task", "size": "large"}):
            with self.subTest(kwargs=kwargs):
                self.assertIsNone(self.route(**kwargs).fallback)


class ErrorsTest(TriggersCase):
    def errors(self) -> list[str]:
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        return triggers.errors(config, capacity.layers_of(config, None))

    def test_c4_the_plugin_table_is_healthy(self):
        self.assertEqual([], self.errors())

    def test_c1_a_last_cell_is_not_an_unknown_workflow(self):
        self.project('[triggers]\n"rework.*" = "last"\n"ready.Task" = "last"\n')
        self.assertEqual([], self.errors())

    def test_c1_a_cell_can_name_a_machine_workflow(self):
        """A `review-only.yaml` of the machine: the cell routes it and is not an error."""
        (self.home / "workflows").mkdir(parents=True)
        (self.home / "workflows" / "review-only.yaml").write_text("name: review-only\n")
        self.project('[triggers]\n"ready.Task.small" = "review-only"\n')
        self.assertEqual([], self.errors())
        self.assertEqual("review-only", self.workflow(type="Task", size="small"))

    def test_c4_an_unknown_workflow_names_the_cell_and_the_layer(self):
        self.project('[triggers]\n"ready.Task.large" = "biuld"\n')
        self.assertEqual(["unknown workflow 'biuld' in [triggers] \"ready.Task.large\" (project)"], self.errors())

    def test_c4_an_unknown_size_lists_them(self):
        self.machine('[triggers]\n"ready.Task.huge" = "build"\n')
        self.assertEqual(["unknown size 'huge' in [triggers] \"ready.Task.huge\" (machine): tiny, small, medium, large"],
                         self.errors())

    def test_c4_a_malformed_cell_is_said(self):
        self.project('[triggers]\n"ready" = "build"\n"*.Task" = "build"\n"ready..small" = "build"\n"ready.*.*" = "build"\n')
        self.assertEqual(['malformed cell "ready" in [triggers] (project): "<status>.<Type>" or "<status>.<Type>.<size>"',
                          'malformed cell "*.Task" in [triggers] (project): "<status>.<Type>" or "<status>.<Type>.<size>"',
                          'malformed cell "ready..small" in [triggers] (project): "<status>.<Type>" or "<status>.<Type>.<size>"',
                          "unknown size '*' in [triggers] \"ready.*.*\" (project): tiny, small, medium, large"], self.errors())

    def test_c5_a_cell_naming_improve_says_it_is_removed(self):
        self.project('[triggers]\n"ready.Task" = "improve"\n')
        self.assertEqual(["unknown workflow 'improve' in [triggers] \"ready.Task\" (project); improve was removed, use build"],
                         self.errors())

    def test_c5_the_leftover_launch_by_type_writes_improve_as_build(self):
        self.project('[launch.by_type]\nTask = "improve"\n[launch.by_size]\nsmall = "quick"\n')
        self.assertEqual(["[launch.by_type] and [launch.by_size] are replaced by [triggers] (project): write "
                          '"ready.Task" = "build", "ready.*.small" = "quick" in [triggers] and remove them'], self.errors())

    def test_c4_an_empty_cell_and_a_home_made_type_are_allowed(self):
        self.project('[triggers]\n"ready.*.small" = ""\n"ready.Epic" = "quick"\n')
        self.assertEqual([], self.errors())

    def test_c4_a_leftover_launch_by_type_says_the_cells_to_write(self):
        self.machine('[launch.by_size]\nsmall = "quick"\n[launch.by_type]\nBug = "heal"\n')
        self.assertEqual(["[launch.by_type] and [launch.by_size] are replaced by [triggers] (machine): write "
                          '"ready.Bug" = "heal", "ready.*.small" = "quick" in [triggers] and remove them'], self.errors())

    def test_c1_a_cell_on_an_internal_status_is_refused(self):
        for status in ("qualified", "running", "to-approve", "approved", "blocked"):
            with self.subTest(status=status):
                self.project(f'[triggers]\n"{status}.Opportunity" = "shape"\n')
                self.assertEqual([f'[triggers] "{status}.Opportunity" (project): \'{status}\' is an internal status, set by '
                                  "the runs; only director statuses trigger (proposed, ready, rework)"], self.errors())

    def test_c1_a_renamed_internal_status_stays_internal(self):
        self.project('[queue]\nin_progress = "en-cours"\n[triggers]\n"en-cours.*" = "build"\n')
        self.assertEqual(['[triggers] "en-cours.*" (project): \'en-cours\' is an internal status, set by the runs; '
                          "only director statuses trigger (proposed, ready, rework)"], self.errors())

    def test_c1_a_renamed_ready_carries_its_cell_and_the_plugin_one_has_no_effect(self):
        self.project('[queue]\nready = "go"\n[triggers]\n"go.*" = "build"\n')
        self.assertEqual([], self.errors())

    def test_c1_a_renamed_proposed_does_not_get_the_plugin_cell_refused(self):
        self.project('[queue]\nproposed = "draft"\n')
        self.assertEqual([], self.errors())

    def test_c1_a_shared_layer_can_name_a_status_the_project_does_not_list(self):
        self.machine('[triggers]\n"to-spike.*" = "build"\n')
        self.assertEqual([], self.errors())
        self.project('[triggers]\n"to-spike.*" = "build"\n')
        self.assertEqual(1, len(self.errors()))
        self.assertIn("(project): 'to-spike' is not a director status", self.errors()[0])

    def test_c1_a_cell_on_an_unknown_status_is_not_a_director_status(self):
        self.project('[triggers]\n"to-spike.*" = "build"\n')
        self.assertEqual(['[triggers] "to-spike.*" (project): \'to-spike\' is not a director status; only director '
                          "statuses trigger (proposed, ready, rework): add it to [queue] director"], self.errors())

    def test_c1_a_status_added_in_queue_director_carries_a_cell(self):
        self.project('[queue]\ndirector = ["to-spike"]\n[triggers]\n"to-spike.*" = "build"\n')
        self.assertEqual([], self.errors())

    def test_c1_a_queue_director_that_is_not_a_list_of_statuses_is_said(self):
        message = '[queue] director (project): a list of statuses, e.g. ["to-spike"]'
        for text in ('director = "to-spike"', 'director = [1]', 'director = [""]', 'director = ["a.b"]', 'director = ["*"]'):
            with self.subTest(text=text):
                self.project(f"[queue]\n{text}\n")
                self.assertEqual([message], self.errors())

    def test_c1_queue_director_cannot_name_an_internal_status(self):
        self.machine('[queue]\ndirector = ["blocked"]\n')
        self.assertEqual(["[queue] director (machine): 'blocked' is an internal status, set by the runs; "
                          "it cannot be a director status"], self.errors())

    def test_c1_a_mission_does_not_add_a_director_status(self):
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        mission = {"orders": {"config": {"queue": {"director": ["to-spike"]}, "triggers": {"to-spike.*": "build"}}}}
        found = triggers.errors(config, capacity.layers_of(config, mission))
        self.assertEqual(["[queue] director (mission): only the plugin, the machine and the project add director statuses",
                          '[triggers] "to-spike.*" (mission): \'to-spike\' is not a director status; only director '
                          "statuses trigger (proposed, ready, rework): add it to [queue] director"], found)

    def test_c4_check_raises_all_the_messages_in_a_row(self):
        self.machine('[triggers]\n"ready.Task.huge" = "build"\n')
        self.project('[triggers]\n"ready.Task" = "biuld"\n')
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        with self.assertRaises(triggers.TriggerError) as raised:
            triggers.check(config, capacity.layers_of(config, None))
        self.assertEqual("; ".join(self.errors()), str(raised.exception))
        self.assertEqual(2, len(self.errors()))


class DirectorStatusesTest(TriggersCase):
    def statuses(self, mission=None) -> list[str]:
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        return director_statuses(config, capacity.layers_of(config, mission))

    def test_c1_with_nothing_written_proposed_ready_and_rework(self):
        self.assertEqual(["proposed", "ready", "rework"], self.statuses())

    def test_c1_each_layer_adds_in_layer_order_without_duplicates(self):
        self.machine('[queue]\ndirector = ["to-spike", "ready"]\n')
        self.project('[queue]\ndirector = ["to-design", "to-spike"]\n')
        self.assertEqual(["proposed", "ready", "rework", "to-spike", "to-design"], self.statuses())

    def test_c1_proposed_and_ready_stay_when_the_project_writes_or_empties_its_list(self):
        self.machine('[queue]\ndirector = ["to-spike"]\n')
        self.project('[queue]\ndirector = []\n')
        self.assertEqual(["proposed", "ready", "rework", "to-spike"], self.statuses())

    def test_c1_a_renamed_ready_is_followed(self):
        self.project('[queue]\nready = "go"\ndirector = ["to-spike"]\n')
        self.assertEqual(["proposed", "go", "rework", "to-spike"], self.statuses())

    def test_c1_the_mission_layer_is_ignored(self):
        mission = {"orders": {"config": {"queue": {"director": ["to-spike"]}}}}
        self.assertEqual(["proposed", "ready", "rework"], self.statuses(mission))

    def test_c1_invalid_values_are_skipped(self):
        self.project('[queue]\ndirector = ["to-spike", 1]\n')
        self.assertEqual(["proposed", "ready", "rework", "to-spike"], self.statuses())
        self.project('[queue]\ndirector = "to-spike"\n')
        self.assertEqual(["proposed", "ready", "rework"], self.statuses())


if __name__ == "__main__":
    unittest.main()
