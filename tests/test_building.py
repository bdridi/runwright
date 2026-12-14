"""Tests of the move from shaping to building: the `proposed` -> `ready` queue, `runwright next` and the monitor
probes."""

import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from datetime import datetime, timezone

from runwright import building, issue_block, cli, dock, launch as launching, monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config
from runwright.engine import Ports
from tests.test_launch import ORDERS, PROJECT, make_ports

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
CAPTAIN = f"captain:{PROJECT}:CAP-1"


def ready_fields(**fields) -> dict:
    """The fields of a `ready` issue (a new dict: `set_field` changes it)."""
    return {"Runwright Status": "ready", **fields}


class BuildingCase(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()  # never the registry of the real machine
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.host, self.orch, self.store = self.ports.code_host, self.ports.orchestrator, self.ports.store

    def ready(self, *numbers):
        """The director's yes: these issues turn `ready` on GitHub (the queue field)."""
        for number in numbers:
            self.host.set_field(PROJECT, number, "Runwright Status", "ready")

    def run_of(self, number, status, run_id=None):
        """A building run of an issue, in the given state."""
        self.store.save_run({"id": run_id or f"build-{number}-{status}", "workflow": "build", "family": "building",
                             "project": PROJECT, "issue": number, "mode": "autopilot", "node": "code",
                             "status": status, "context": {}})

    def triggered(self):
        """The numbers of the issues the queue triggers."""
        return [found.issue.number for found in building.triggered_issues(self.ports, self.config, PROJECT)]

    def next_lines(self, *issues, caller="first-mate"):
        return building.start_next(self.ports, self.config, PROJECT, list(issues) or None, caller)


class NextTest(BuildingCase):
    def test_launches_the_ready_issues_according_to_their_size(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright Size": "small"})
        self.host.add_issue(PROJECT, 2)
        self.ready(1, 2)
        first, second = self.next_lines()
        self.assertTrue(first.startswith("launched strict-quick-1-") and first.endswith("(strict-quick: triggers ready.*.small, plugin)"))
        self.assertTrue(second.startswith("launched build-2-") and second.endswith("(build: triggers ready.*, plugin; no type nor Size)"))

    def test_a_ready_s_issue_leaves_as_strict_quick_without_fallback(self):
        """E9 (#20)."""
        self.host.add_issue(PROJECT, 1, fields={"Runwright Size": "small"})
        self.ready(1)
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched strict-quick-1-\w+ \(strict-quick: triggers ready\.\*\.small, plugin\)$")
        self.assertEqual([], self.store.events(kind="workflow_defaulted"))

    def test_ignores_proposed_closed_issues_and_those_that_already_have_a_run(self):
        self.host.add_issue(PROJECT, 1, state="closed")
        self.host.add_issue(PROJECT, 2)
        self.host.add_issue(PROJECT, 3)
        self.host.add_issue(PROJECT, 4)
        self.ready(1, 2, 3)
        self.host.set_field(PROJECT, 4, "Runwright Status", "proposed")
        self.next_lines(3)
        lines = self.next_lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("build-2-", lines[0])

    def test_a_blocked_issue_waits_with_the_reason(self):
        self.host.add_issue(PROJECT, 1)
        self.host.add_issue(PROJECT, 2, blocked_by=[1])
        self.ready(1, 2)
        _, second = self.next_lines()
        self.assertEqual(second, f"waiting: {PROJECT}#2 is blocked by the open issue #1")

    def test_the_capacity_refuses_and_the_issue_waits(self):
        for number in (1, 2, 3):
            self.host.add_issue(PROJECT, number, fields=ready_fields())
        lines = self.next_lines(1, 2, 3)
        self.assertEqual([line.split()[0] for line in lines], ["launched", "launched", "waiting:"])
        self.assertIn("no free building lane", lines[2])

    def test_a_non_ready_issue_is_never_launched_without_asking(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright Status": "proposed"})
        self.host.add_issue(PROJECT, 2)
        self.assertEqual(self.next_lines(), [])

    def test_an_issue_written_by_hand_then_turned_ready_leaves(self):
        self.host.add_issue(PROJECT, 8, fields={"Runwright Size": "small"})
        self.ready(8)
        self.assertIn("(strict-quick: triggers ready.*.small, plugin)", self.next_lines()[0])

    def test_c3_a_finished_run_does_not_hide_the_issue_set_back_to_ready_but_a_live_run_does(self):
        for number in (1, 2, 3):
            self.host.add_issue(PROJECT, number)
        self.ready(1, 2, 3)
        self.run_of(1, "failed")
        self.run_of(2, "done")
        self.run_of(3, "running")
        self.assertEqual(self.triggered(), [1, 2])

    def test_the_queue_field_comes_from_the_config(self):
        self.config["fields"] = {"status": "Legacy status"}
        self.host.add_issue(PROJECT, 1, fields={"Runwright Status": "ready"})
        self.host.add_issue(PROJECT, 2, fields={"Legacy status": "ready"})
        self.assertEqual(self.triggered(), [2])

    def test_launching_does_not_touch_the_field_without_in_progress(self):
        self.config["queue"] = {"in_progress": ""}
        self.host.add_issue(PROJECT, 1)
        self.ready(1)
        self.next_lines()
        self.assertEqual(self.host.issues[(PROJECT, 1)].fields["Runwright Status"], "ready")

    def test_launching_sets_in_progress_when_the_config_defines_it(self):
        self.config["queue"] = {"in_progress": "in-progress"}
        self.host.add_issue(PROJECT, 1)
        self.ready(1)
        self.next_lines()
        self.assertEqual(self.host.issues[(PROJECT, 1)].fields["Runwright Status"], "in-progress")

    def test_a_field_that_refuses_the_value_does_not_prevent_the_launch(self):
        self.config["queue"] = {"in_progress": "running"}
        self.host.add_issue(PROJECT, 1)
        self.ready(1)
        self.host.set_field = mock.Mock(side_effect=RuntimeError("the field has no option 'running'"))
        (line,) = self.next_lines()
        self.assertTrue(line.startswith("launched "), line)
        self.assertIn("cannot mark it 'running'", line)

    def test_a_refused_issue_stays_ready(self):
        self.config["queue"] = {"in_progress": "in-progress"}
        self.host.add_issue(PROJECT, 1)
        self.host.add_issue(PROJECT, 2, blocked_by=[1])
        self.ready(1, 2)
        self.next_lines()
        self.assertEqual(self.host.issues[(PROJECT, 2)].fields["Runwright Status"], "ready")

    def test_a_given_issue_whose_status_triggers_nothing_waits(self):
        self.host.add_issue(PROJECT, 5, fields={"Runwright Size": "small", "Runwright Status": "running"})
        self.host.add_issue(PROJECT, 6, fields={"Runwright Size": "small"})
        self.assertEqual([f"waiting: {PROJECT}#5 is 'running': no trigger starts a workflow (no trigger for running.*.small)",
                          f"waiting: {PROJECT}#6 has no status: no trigger starts a workflow (no trigger for no status.*.small)"],
                         self.next_lines(5, 6))

    def test_c1_next_launches_strict_quick_on_a_small_task_and_heal_on_a_large_bug(self):
        self.config["capacity"]["building"] = {"lanes": 9, "machine_lanes": 9}
        self.host.add_issue(PROJECT, 1, type="Task", fields=ready_fields(**{"Runwright Size": "small"}))
        self.host.add_issue(PROJECT, 2, type="Task", fields=ready_fields(**{"Runwright Size": "tiny"}))
        self.host.add_issue(PROJECT, 3, type="Bug", fields=ready_fields(**{"Runwright Size": "large"}))
        self.host.add_issue(PROJECT, 4, type="Task", fields=ready_fields(**{"Runwright Size": "large"}))
        lines = self.next_lines(1, 2, 3, 4)
        self.assertEqual(["strict-quick: triggers ready.*.small, plugin", "strict-quick: triggers ready.*.tiny, plugin",
                          "heal: triggers ready.Bug, plugin", "build: triggers ready.*.large, plugin"],
                         [line.partition("(")[2].rstrip(")") for line in lines])
        self.assertEqual([], self.store.events(kind="workflow_defaulted"))

    def test_in_a_mission_the_captain_only_launches_their_milestone(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS.replace('["quick"]', '["quick", "strict-quick"]'))
        self.host.add_issue(PROJECT, 1, milestone="CAP-1", fields={"Runwright Size": "small"})
        self.host.add_issue(PROJECT, 2, fields={"Runwright Size": "small"})
        from runwright.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.ready(1, 2)
        lines = self.next_lines(caller=CAPTAIN)
        self.assertEqual(len(lines), 1)
        self.assertIn("strict-quick-1-", lines[0])

    def test_in_a_mission_the_first_mate_does_not_have_the_milestone_issues(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.add_issue(PROJECT, 1, milestone="CAP-1", fields=ready_fields(**{"Runwright Size": "small"}))
        from runwright.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertIn(f"belongs to {CAPTAIN}", self.next_lines(1)[0])

    def test_the_mission_orders_limit_the_workflows(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)  # only allows quick
        self.host.add_issue(PROJECT, 1, milestone="CAP-1", fields=ready_fields())  # Size M -> build
        from runwright.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertIn("not allowed by the mission's orders", self.next_lines(1, caller=CAPTAIN)[0])

    def test_c2_a_mission_without_frame_in_its_orders_lets_the_capability_wait(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)  # only allows quick
        self.host.add_issue(PROJECT, 95, "Offline mode", type="Capability", milestone="CAP-1", fields=ready_fields())
        from runwright.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        (line,) = self.next_lines(95, caller=CAPTAIN)
        self.assertIn("workflow 'frame' is not allowed by the mission's orders", line)

    def test_the_command_prints_one_line_per_issue(self):
        self.host.add_issue(PROJECT, 1, fields=ready_fields(**{"Runwright Size": "small"}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["next", "--project", PROJECT, "--issue", "1"], wiring=lambda _: (self.ports, self.config))
        self.assertEqual(code, 0)
        self.assertRegex(out.getvalue(), r"^launched strict-quick-1-\w+ \(strict-quick: triggers ready\.\*\.small, plugin\)\n$")


class ParkedNextTest(BuildingCase):
    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 12, "Fix it", type="Task")
        self.ready(12)

    def parked(self, **changes) -> str:
        run_id = launching.launch(self.ports, self.config, "build", PROJECT, 12)
        state = self.store.load_run(run_id)
        self.store.save_run({**state, "status": "parked", "node": "merge_gate", **changes})
        return run_id

    def test_next_resumes_the_parked_run_without_creating_one(self):
        run_id = self.parked()
        self.assertEqual([f"resumed {run_id} at merge_gate"], self.next_lines())
        self.assertEqual([run_id], [run["id"] for run in self.store.runs(PROJECT)])
        self.assertEqual("running", self.store.load_run(run_id)["status"])
        self.assertEqual([], self.orch.worktrees)

    def assert_waits(self, run_id, reason, caller="first-mate"):
        self.assertEqual([f"waiting: {reason}"], self.next_lines(12, caller=caller))
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_next_does_not_resume_the_run_of_a_closed_issue(self):
        run_id = self.parked()
        self.host.issues[(PROJECT, 12)].state = "closed"
        self.assert_waits(run_id, f"{PROJECT}#12 is closed: nothing to play")

    def test_next_does_not_resume_the_run_of_an_issue_of_another_owner(self):
        run_id = self.parked()
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        launching.start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assert_waits(run_id, f"{PROJECT}#12 belongs to first-mate, not to {CAPTAIN}", caller=CAPTAIN)
        self.host.issues[(PROJECT, 12)].milestone = "CAP-1"
        self.assert_waits(run_id, f"{PROJECT}#12 belongs to {CAPTAIN}, not to first-mate")

    def test_an_abandoned_run_lets_a_new_run_leave(self):
        run_id = self.parked()
        launching.abandon(self.ports, run_id, "director")
        line = self.next_lines()[0]
        self.assertRegex(line, r"^launched build-12-\w+ \(build")
        self.assertNotIn(run_id, line)

    def test_c6_next_does_not_resume_a_parked_improve_run_and_launches_build_on_the_issue(self):
        run_id = self.parked(workflow="improve", node="proposal_gate")
        self.assertIsNone(launching.resumable_run(self.store, self.config, PROJECT, 12))
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched build-12-\w+ \(build: triggers ready\.\*, plugin; no Size\)$")
        self.assertNotIn(run_id, line)
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_a_refused_resume_makes_it_wait(self):
        run_id = launching.launch(self.ports, self.config, "build", PROJECT, 12)
        self.config["capacity"]["building"]["lanes"] = 0
        self.store.save_run({**self.store.load_run(run_id), "status": "parked", "node": "merge_gate"})
        self.assertTrue(self.next_lines()[0].startswith(f"waiting: {PROJECT} has no free building lane"))

    def test_a_run_parked_by_its_workflow_lets_a_new_run_leave(self):
        run_id = self.parked(history=[{"node": "merge_gate", "result": "approve", "at": 0}])
        flow = launching.known_workflow(self.config, "build")
        flow.nodes["merge_gate"].on["approve"].next = "park"
        with mock.patch.object(launching, "known_workflow", return_value=flow):
            line = self.next_lines()[0]
        self.assertTrue(line.startswith("launched ") and run_id not in line, line)


class FallbackTest(BuildingCase):
    REFUSED = (f"waiting: {PROJECT}#170 has no type nor Size: set its type or Size, or `workflow = \"...\"` "
               f"in its runwright block ([launch] fallback = \"refuse\")")

    def next_one(self, number=170, **fields):
        """Launch a `ready` issue; return its line and, if a run left, its `workflow_defaulted` events."""
        self.host.add_issue(PROJECT, number, **fields)
        self.ready(number)
        (line,) = self.next_lines()
        runs = self.store.runs(PROJECT)
        events = self.store.events(runs[0]["id"], kind="workflow_defaulted") if runs else []
        return line, [event["data"] for event in events]

    def test_without_type_nor_size_the_line_and_the_journal_say_the_default(self):
        line, events = self.next_one()
        self.assertRegex(line, r"^launched build-170-\w+ \(build: triggers ready\.\*, plugin; no type nor Size\)$")
        self.assertEqual(events, [{"workflow": "build", "reason": "no type nor Size"}])
        kinds = [event["kind"] for event in self.store.events(self.store.runs(PROJECT)[0]["id"])]
        self.assertEqual(kinds[:2], ["run_started", "workflow_defaulted"])

    def test_an_unrouted_type_without_size_says_no_size(self):
        line, events = self.next_one(type="Feature")
        self.assertTrue(line.endswith("(build: triggers ready.*, plugin; no Size)"), line)
        self.assertEqual(events, [{"workflow": "build", "reason": "no Size"}])

    def test_an_unknown_size_is_named(self):
        line, events = self.next_one(fields={"Runwright Size": "XL"})
        self.assertTrue(line.endswith("(build: triggers ready.*, plugin; unknown Size 'XL')"), line)
        self.assertEqual(events, [{"workflow": "build", "reason": "unknown Size 'XL'"}])

    def test_a_known_size_a_bug_or_the_block_change_neither_the_line_nor_the_journal(self):
        self.config["capacity"]["building"] = {"lanes": 9, "machine_lanes": 9}
        for number, fields, workflow in ((1, {"fields": ready_fields(**{"Runwright Size": "small"})}, "strict-quick: triggers ready.*.small, plugin"),
                                         (2, {"type": "Bug", "fields": ready_fields()}, "heal: triggers ready.Bug, plugin"),
                                         (3, {"body": '```toml # runwright\nworkflow = "build"\n```', "fields": ready_fields()}, "build: issue block workflow")):
            with self.subTest(workflow=workflow):
                self.host.add_issue(PROJECT, number, **fields)
                (line,) = self.next_lines(number)
                self.assertTrue(line.endswith(f"({workflow})"), line)
        self.assertEqual(self.store.events(kind="workflow_defaulted"), [])

    def assert_refused(self, line):
        self.assertEqual(line, self.REFUSED)
        self.assertEqual(self.store.runs(PROJECT), [])
        self.assertEqual(self.host.issues[(PROJECT, 170)].fields["Runwright Status"], "ready")

    def test_refuse_does_not_launch_a_default_and_the_issue_stays_ready(self):
        self.config["launch"]["fallback"] = "refuse"
        line, _ = self.next_one()
        self.assert_refused(line)

    def test_c2_refuse_does_not_launch_a_task_without_size_routed_by_the_catch_all(self):
        self.config["launch"]["fallback"] = "refuse"
        line, _ = self.next_one(type="Task")
        self.assertEqual(line, f"waiting: {PROJECT}#170 has no Size: set its type or Size, or `workflow = \"...\"` "
                               f"in its runwright block ([launch] fallback = \"refuse\")")
        self.assertEqual(self.store.runs(PROJECT), [])

    def test_c2_an_empty_cell_makes_the_issue_wait_naming_the_cell(self):
        self.config["triggers"]["ready.*.small"] = ""
        self.host.add_issue(PROJECT, 170, fields=ready_fields(**{"Runwright Size": "small"}))
        self.assertEqual([], self.triggered())  # the empty cell: the queue does not trigger it
        (line,) = self.next_lines(170)
        self.assertEqual(line, f"waiting: {PROJECT}#170 is 'ready': no trigger starts a workflow (triggers ready.*.small, plugin)")
        self.assertEqual(self.store.runs(PROJECT), [])

    def test_refuse_lets_an_issue_of_known_size_leave(self):
        self.config["launch"]["fallback"] = "refuse"
        line, events = self.next_one(fields={"Runwright Size": "small"})
        self.assertTrue(line.startswith("launched strict-quick-170-") and line.endswith("(strict-quick: triggers ready.*.small, plugin)"), line)
        self.assertEqual(events, [])

    def test_an_unknown_fallback_makes_it_wait_saying_so(self):
        self.config["launch"]["fallback"] = "maybe"
        line, _ = self.next_one()
        self.assertEqual(line, 'waiting: unknown [launch] fallback \'maybe\': "launch" or "refuse"')
        self.assertEqual(self.store.runs(PROJECT), [])

    def test_the_fallback_of_a_mission_applies_to_its_captain(self):
        orders = '```toml # runwright\nobjective = "ship"\nconfig = { launch = { fallback = "refuse" } }\n```'
        self.host.add_milestone(PROJECT, "CAP-1", orders)
        self.host.add_issue(PROJECT, 170, milestone="CAP-1")
        self.ready(170)
        launching.start_mission(self.ports, self.config, PROJECT, "CAP-1")
        (line,) = self.next_lines(caller=CAPTAIN)
        self.assert_refused(line)


class UnblockedProbeTest(BuildingCase):
    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1)
        self.host.add_issue(PROJECT, 2, blocked_by=[1])
        self.ready(1, 2)
        self.config["projects"] = {"app": {"project": PROJECT}}  # registered by the machine, without any run

    def probe(self):
        return monitor.probe_unblocked(self.ports, self.config, NOW)

    def facts(self):
        return [m for m in self.orch.messages_to("first-mate", "fact") if m.body["fact"] == "issue.unblocked"]

    def test_signals_when_the_blockers_close_only_once(self):
        self.probe()  # round 1: #2 is blocked by #1, open
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.probe()
        (done,) = self.facts()
        self.assertEqual(done.body["detail"]["issue"], 2)

    def test_silent_while_a_blocker_is_open(self):
        self.probe()
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_an_issue_never_seen_blocked_is_not_signalled(self):
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_an_already_launched_issue_is_no_longer_probed(self):
        self.probe()
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.next_lines(2)
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_the_fact_goes_to_the_captain_when_the_issue_is_in_their_milestone(self):
        from runwright.launch import start_mission
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.issues[(PROJECT, 2)].milestone = "CAP-1"
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.probe()
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.assertEqual(len(self.orch.messages_to(CAPTAIN, "fact")), 1)

    def test_a_proposed_issue_is_not_signalled(self):
        self.host.set_field(PROJECT, 2, "Runwright Status", "proposed")
        self.probe()
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_the_probe_is_plugged_into_the_monitor_round(self):
        self.assertIn(monitor.probe_issues, monitor.PROBES)


class TriggeredQualifyTest(BuildingCase):
    """A `proposed` Opportunity is qualified by the table, as before: `issue.triggered` then `next`."""

    def setUp(self):
        super().setUp()
        self.opportunity(1)
        self.run_of(9, "done", "shape-1")  # a run in the database: the project is known

    def opportunity(self, number, kind="Opportunity", state="proposed"):
        self.host.add_issue(PROJECT, number, "Dark mode", type=kind)
        self.host.set_field(PROJECT, number, "Runwright Status", state)

    def probe(self):
        return monitor.probe_issues(self.ports, self.config, NOW)

    def test_c3_a_proposed_opportunity_is_signalled_only_once(self):
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.assertEqual(self.probe(), [])
        [fact] = self.orch.messages_to("first-mate", "fact")
        self.assertEqual((fact.body["fact"], fact.body["detail"]),
                         ("issue.triggered", {"project": PROJECT, "issue": 1, "title": "Dark mode",
                                              "status": "proposed", "workflow": "qualify"}))

    def test_c3_next_launches_qualify_on_a_proposed_opportunity_and_marks_it_in_progress(self):
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched qualify-1-\w+ \(qualify: triggers proposed\.Opportunity, plugin\)$")
        self.assertEqual("running", self.host.issues[(PROJECT, 1)].fields["Runwright Status"])

    def test_c1_a_ready_capability_is_signalled_and_launched_as_frame_on_its_issue(self):
        self.opportunity(95, kind="Capability", state="ready")
        self.host.get_issue(PROJECT, 1).type = "Feature"  # the setUp's Opportunity is not what the test is about
        self.host.set_field(PROJECT, 1, "Runwright Status", "qualified")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        [fact] = self.orch.messages_to("first-mate", "fact")
        self.assertEqual("frame", fact.body["detail"]["workflow"])
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched frame-95-\w+ \(frame: triggers ready\.Capability, plugin\)$")

    def test_c2_a_ready_idea_or_need_is_signalled_and_launches_nothing(self):
        self.host.get_issue(PROJECT, 1).type = "Feature"
        self.host.set_field(PROJECT, 1, "Runwright Status", "qualified")
        self.opportunity(2, kind="Idea", state="ready")
        self.opportunity(3, kind="Need", state="ready")
        self.assertEqual(self.probe(), [])
        self.assertEqual(self.next_lines(), [])
        self.assertEqual([], self.store.runs(PROJECT, live_only=True))

    def test_c3_an_empty_project_cell_signals_and_launches_nothing(self):
        self.config["triggers"]["proposed.Opportunity"] = ""
        self.assertEqual(self.probe(), [])
        self.assertEqual(self.next_lines(), [])
        self.assertEqual([], self.store.runs(PROJECT, live_only=True))

    def test_an_opportunity_seen_at_the_dock_is_signalled_after_sail(self):
        dock.dock(self.ports, by="director")
        self.assertEqual(self.probe(), [])  # docking
        dock.settle(self.ports)
        self.assertEqual(self.probe(), [])  # docked
        dock.sail(self.ports, self.config, by="director")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])

    def test_neither_a_feature_nor_a_qualified_opportunity(self):
        self.host.set_field(PROJECT, 1, "Runwright Status", "qualified")
        self.opportunity(2, kind="Feature")
        self.assertEqual(self.probe(), [])

    def test_c3_an_opportunity_set_back_to_proposed_after_a_qualify_is_qualified_again(self):
        self.opportunity(3)
        self.store.save_run({"id": "qualify-3", "workflow": "qualify", "family": "shaping", "project": PROJECT,
                             "issue": 3, "node": "mark", "status": "done", "context": {}})
        self.host.set_field(PROJECT, 1, "Runwright Status", "qualified")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.assertEqual(self.probe(), [])
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched qualify-3-\w+ ")

    def test_a_finished_shaping_does_not_hide_a_ready_issue(self):
        self.ready(1)
        self.store.save_run({"id": "qualify-1", "workflow": "qualify", "family": "shaping", "project": PROJECT,
                             "issue": 1, "node": "mark", "status": "done", "context": {}})
        self.assertEqual(self.triggered(), [1])

    def test_the_probe_is_plugged_into_the_monitor_round(self):
        self.assertIn(monitor.probe_issues, monitor.PROBES)
        self.assertEqual([], [probe for probe in monitor.PROBES if probe.__name__ in ("probe_ready", "probe_opportunities")])


class ReadyProbeTest(BuildingCase):
    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1, "Wishlist")
        self.host.set_field(PROJECT, 1, "Runwright Status", "proposed")
        self.run_of(9, "done", "shape-1")  # a run in the database: the project is known

    def probe(self, config=None):
        return monitor.probe_issues(self.ports, config or self.config, NOW)

    def other_dir(self) -> str:
        """A project registered on an isolated machine: its folder holds its config (the field of its queue)."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "other" / ".runwright").mkdir(parents=True)
        (root / "other" / ".runwright" / "config.toml").write_text('[fields]\nstatus = "Legacy status"\n')
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(root / "home")})
        patcher.start()
        self.addCleanup(patcher.stop)
        return str(root / "other")

    def facts(self, address="first-mate"):
        return [m for m in self.orch.messages_to(address, "fact") if m.body["fact"] == "issue.triggered"]

    def test_a_proposed_issue_without_a_cell_triggers_nothing(self):
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_turning_ready_sends_issue_triggered_only_once(self):
        self.ready(1)
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.probe()
        (done,) = self.facts()
        self.assertEqual(done.body["detail"], {"project": PROJECT, "issue": 1, "title": "Wishlist", "status": "ready",
                                               "workflow": "build"})

    def test_c3_an_issue_with_a_live_run_is_not_signalled_and_next_launches_nothing(self):
        self.host.add_issue(PROJECT, 2)
        self.ready(2)
        self.run_of(2, "running")
        self.probe()
        self.probe()
        self.assertEqual(self.facts(), [])
        self.assertEqual(self.next_lines(), [])

    def test_c3_an_issue_set_back_to_ready_after_a_successful_run_is_a_new_entry_signalled_once(self):
        self.host.add_issue(PROJECT, 3)
        self.ready(3)
        self.run_of(3, "done")
        self.probe()
        self.probe()
        (done,) = self.facts()
        self.assertEqual(3, done.body["detail"]["issue"])
        (line,) = [line for line in self.next_lines() if "#3" in line or "-3-" in line]
        self.assertRegex(line, r"^launched build-3-\w+ ")

    def test_c3_an_issue_blocked_by_its_run_and_without_a_live_run_is_not_signalled(self):
        self.host.add_issue(PROJECT, 4)
        self.host.set_field(PROJECT, 4, "Runwright Status", "blocked")
        self.run_of(4, "failed")
        self.probe()
        self.assertEqual(self.facts(), [])
        self.assertEqual(self.next_lines(), [])

    def test_an_issue_relaunched_after_a_failure_then_ready_again_is_signalled_again(self):
        self.ready(1)
        self.probe()
        self.run_of(1, "failed")  # launched then failed
        self.probe()
        self.assertEqual(len(self.facts()), 2)
        self.probe()
        self.assertEqual(len(self.facts()), 2)

    def test_the_fact_goes_to_the_captain_when_the_issue_is_in_their_milestone(self):
        from runwright.launch import start_mission
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.issues[(PROJECT, 1)].milestone = "CAP-1"
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.ready(1)
        self.probe()
        self.assertEqual(len(self.facts(CAPTAIN)), 1)

    def test_the_registered_projects_are_probed_with_the_field_of_their_own_config(self):
        self.host.add_issue("acme/other", 5)
        self.host.set_field("acme/other", 5, "Legacy status", "ready")
        self.probe({**self.config, "projects": {"other": {"project": "acme/other", "path": self.other_dir()}}})
        self.assertEqual([m.body["detail"]["project"] for m in self.facts()], ["acme/other"])

    def test_one_queue_read_per_status_and_per_project(self):
        self.ready(1)
        monitor.probe_issues(self.ports, self.config, NOW)
        reads = [call for call in self.host.calls if call[0] == "issues_with_field"]
        self.assertEqual(reads, [("issues_with_field", PROJECT, "Runwright Status", "proposed"),
                                 ("issues_with_field", PROJECT, "Runwright Status", "ready"),
                                 ("issues_with_field", PROJECT, "Runwright Status", "rework")])

    def test_an_unreadable_project_does_not_stop_the_others(self):
        self.host.add_issue("acme/other", 5)
        self.host.set_field("acme/other", 5, "Legacy status", "ready")
        read_back = self.host.issues_with_field

        def capricious(project, field, value):
            if project == PROJECT:
                raise RuntimeError("gh down")
            return read_back(project, field, value)
        self.host.issues_with_field = capricious
        lines = self.probe({**self.config, "projects": {"other": {"project": "acme/other", "path": self.other_dir()}}})
        self.assertIn("sent issue.triggered to first-mate", lines)
        self.assertTrue(any(line.startswith(f"error on {PROJECT}") for line in lines))

    def test_c3_an_issue_with_an_unreadable_block_or_unknown_workflow_is_signalled_without_stopping_the_project(self):
        self.host.add_issue(PROJECT, 2, "Typo", body='```toml # runwright\nworkflow = "biuld"\n```')
        self.host.add_issue(PROJECT, 3, "Broken", body="```toml # runwright\nworkflow =\n```")
        self.host.add_issue(PROJECT, 4, "Healthy")
        self.ready(2, 3, 4)
        lines = self.probe()
        self.assertEqual(["sent issue.triggered to first-mate"] * 3, lines)
        self.assertEqual({2: "biuld", 3: None, 4: "build"},
                         {m.body["detail"]["issue"]: m.body["detail"]["workflow"] for m in self.facts()})
        self.config["capacity"]["building"] = {"lanes": 9, "machine_lanes": 9}
        lines = self.next_lines()
        self.assertEqual(["launched", "waiting:", "waiting:"], sorted(line.split()[0] for line in lines))
        self.assertTrue(any("unknown workflow 'biuld'" in line for line in lines), lines)
        self.assertTrue(any(f"cannot start {PROJECT}#3: unreadable" in line for line in lines), lines)


class ProjectDirectorStatusTest(BuildingCase):
    """A status the project adds in `[queue] director` starts the workflow its cell names."""

    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        (Path(folder) / ".runwright" / "workflows").mkdir(parents=True)
        (Path(folder) / ".runwright" / "config.toml").write_text(
            f'project = "{PROJECT}"\n[queue]\ndirector = ["to-spike"]\n[triggers]\n"to-spike.*" = "spike"\n')
        smallest = (Path(__file__).resolve().parent.parent / "workflows" / "qualify.yaml").read_text()
        (Path(folder) / ".runwright" / "workflows" / "spike.yaml").write_text(smallest.replace("name: qualify", "name: spike", 1))
        self.config.update({**load_config(folder), "project_dir": folder})
        self.host.add_issue(PROJECT, 70, type="Task", fields={"Runwright Status": "to-spike", "Runwright Size": "small"})
        self.run_of(9, "done", "shape-1")  # a run in the database: the project is known

    def test_c2_the_issue_on_to_spike_is_signalled_with_its_workflow(self):
        monitor.probe_issues(self.ports, self.config, NOW)
        (fact,) = [m for m in self.orch.messages_to("first-mate", "fact") if m.body["fact"] == "issue.triggered"]
        self.assertEqual(("spike", 70, "to-spike"), (fact.body["detail"]["workflow"], fact.body["detail"]["issue"],
                                                      fact.body["detail"]["status"]))

    def test_c3_an_issue_set_back_to_ready_keeps_its_signal_with_a_status_added_by_the_project(self):
        self.host.set_field(PROJECT, 70, "Runwright Status", "ready")
        monitor.probe_issues(self.ports, self.config, NOW)
        (fact,) = [m for m in self.orch.messages_to("first-mate", "fact") if m.body["fact"] == "issue.triggered"]
        self.assertEqual("ready", fact.body["detail"]["status"])
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched (build|strict-quick)-70-")

    def test_c2_next_launches_the_workflow_of_the_added_status(self):
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched spike-70-\w+ \(spike: triggers to-spike\.\*, project\)")


class BrokenTriggersTest(BuildingCase):
    """A wrong `[triggers]` table, or a leftover of `[launch.by_size]`, refuses what launches and lets the monitor go
    on."""
    LEGACY = ('[launch.by_size]\nsmall = "quick"\n[launch.by_type]\nTask = "build"\n')
    REPLACED = ('[launch.by_type] and [launch.by_size] are replaced by [triggers] (machine): write '
                '"ready.Task" = "build", "ready.*.small" = "quick" in [triggers] and remove them')

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1, type="Task", fields=ready_fields(**{"Runwright Size": "small"}))
        self.run_of(9, "done", "shape-1")  # a run in the database: the project is known

    def machine(self, text: str) -> None:
        (Path(os.environ["RUNWRIGHT_HOME"]) / "config.toml").write_text(text)

    def test_c4_launch_and_next_refuse_with_the_message_and_the_cells_to_write(self):
        self.machine(self.LEGACY)
        with self.assertRaises(launching.LaunchRefused) as raised:
            launching.launch(self.ports, self.config, "quick", PROJECT, 1)
        self.assertEqual(self.REPLACED, str(raised.exception))
        with self.assertRaises(launching.LaunchRefused) as raised:
            self.next_lines()
        self.assertIn("[launch.by_type] and [launch.by_size] are replaced by [triggers]", str(raised.exception))
        self.assertEqual([], self.store.runs(PROJECT, live_only=True))

    def test_c1_a_cell_on_an_internal_status_refuses_launch_and_next(self):
        self.machine('[triggers]\n"qualified.Opportunity" = "shape"\n')
        message = ('[triggers] "qualified.Opportunity" (machine): \'qualified\' is an internal status, set by the runs; '
                   "only director statuses trigger (proposed, ready, rework)")
        with self.assertRaises(launching.LaunchRefused) as raised:
            launching.launch(self.ports, self.config, "quick", PROJECT, 1)
        self.assertEqual(message, str(raised.exception))
        with self.assertRaises(launching.LaunchRefused) as raised:
            self.next_lines()
        self.assertEqual(message, str(raised.exception))

    def test_c4_an_unknown_workflow_refuses_next_before_choosing_one(self):
        self.machine('[triggers]\n"ready.Task.small" = "biuld"\n')
        with self.assertRaisesRegex(launching.LaunchRefused,
                                    r"unknown workflow 'biuld' in \[triggers\] \"ready.Task.small\" \(machine\)"):
            self.next_lines(1)

    def test_c5_next_on_an_issue_whose_block_says_improve_waits_saying_what_to_launch(self):
        self.host.add_issue(PROJECT, 2, type="Task", body='```toml # runwright\nworkflow = "improve"\n```',
                            fields=ready_fields())
        (line,) = self.next_lines(2)
        self.assertRegex(line, r"^waiting: unknown workflow 'improve'; known workflows: .*; improve was removed, use build$")
        self.assertEqual([], self.store.runs(PROJECT, live_only=True))

    def test_c4_resume_refuses_too(self):
        run_id = launching.launch(self.ports, self.config, "build", PROJECT, 1)
        self.store.save_run({**self.store.load_run(run_id), "status": "parked", "node": "merge_gate"})
        self.machine('[triggers]\n"ready.Task.huge" = "build"\n')
        with self.assertRaisesRegex(launching.LaunchRefused, "unknown size 'huge'"):
            launching.resume(self.ports, self.config, run_id)
        with self.assertRaisesRegex(launching.LaunchRefused, "unknown size 'huge'"):
            launching.relaunch_parked(self.ports, self.config, run_id)
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_c4_the_probe_of_a_broken_project_says_the_error_and_signals_the_other(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        broken, healthy = root / "broken", root / "healthy"
        for folder, text in ((broken, '[triggers]\n"ready.Task" = "biuld"\n'), (healthy, "")):
            (folder / ".runwright").mkdir(parents=True)
            (folder / ".runwright" / "config.toml").write_text(text)
        self.host.add_issue("acme/broken", 5, fields=ready_fields())
        self.host.add_issue("acme/healthy", 6, fields=ready_fields())
        projects = {"broken": {"project": "acme/broken", "path": str(broken)},
                    "healthy": {"project": "acme/healthy", "path": str(healthy)}}
        lines = monitor.probe_issues(self.ports, {**self.config, "projects": projects}, NOW)
        self.assertIn("sent issue.triggered to first-mate", lines)
        (error,) = [line for line in lines if line.startswith("error on ")]
        self.assertEqual("error on acme/broken: unknown workflow 'biuld' in [triggers] \"ready.Task\" (project)", error)
        projects = [m.body["detail"]["project"] for m in self.orch.messages_to("first-mate", "fact")
                    if m.body["fact"] == "issue.triggered"]
        self.assertIn("acme/healthy", projects)
        self.assertNotIn("acme/broken", projects)


class FakeQueueTest(BuildingCase):
    def test_issues_with_field_only_returns_the_open_ones_with_the_value(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright Status": "ready"})
        self.host.add_issue(PROJECT, 2, fields={"Runwright Status": "proposed"})
        self.host.add_issue(PROJECT, 3, fields={"Runwright Status": "ready"}, state="closed")
        self.host.add_issue(PROJECT, 4, labels=["Runwright Status:ready"])
        found = self.host.issues_with_field(PROJECT, "Runwright Status", "ready")
        self.assertEqual([i.number for i in found], [1, 4])


class PublishedReadyTest(BuildingCase):
    def test_an_issue_published_ready_is_signalled_directly_to_the_monitor(self):
        from types import SimpleNamespace
        from runwright import actions
        state = SimpleNamespace(project=PROJECT, id="shape-1", issue=None, context={"drafts": [{"key": "a", "title": "A"}],
                                                                       "publish_as": "ready"})
        ctx = SimpleNamespace(state=state, ports=self.ports, config=self.config, repo={"name": "app", "path": "/x"})
        actions.publish_issues(ctx)
        self.run_of(9, "done", "shape-1")
        monitor.probe_issues(self.ports, self.config, NOW)
        (done,) = [m for m in self.orch.messages_to("first-mate", "fact") if m.body["fact"] == "issue.triggered"]
        self.assertEqual(done.body["detail"]["title"], "A")


class MigrateFieldsTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.host = FakeCodeHost()
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.ports = Ports(self.host, FakeOrchestrator(), self.store, {})
        dock.dock(self.ports, by="director")

    def test_copies_the_old_fields_of_open_and_closed_issues(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright status": "review", "Size": "S", "Mode": "assisted"})
        self.host.add_issue(PROJECT, 2, fields={"Runwright status": "ready", "Trust": "full"}, state="closed")
        building.migrate_fields(self.ports, {}, PROJECT)
        fields = {n: i.fields for (_, n), i in self.host.issues.items()}
        self.assertEqual((fields[1]["Runwright Status"], fields[1]["Runwright Size"], fields[1]["Runwright Trust"]),
                         ("to-approve", "small", "supervised"))
        self.assertEqual((fields[2]["Runwright Status"], fields[2]["Runwright Trust"]), ("ready", "full"))

    def test_the_block_gives_the_empty_fields_then_loses_them(self):
        self.host.add_issue(PROJECT, 1, body='Words.\n\n```toml # runwright\nsize = "L"\nmode = "autopilot"\n'
                                             'repos = ["api"]\n```\n')
        self.host.add_issue(PROJECT, 2, body='```toml # runwright\nsize = "S"\n```', fields={"Size": "M"})
        building.migrate_fields(self.ports, {}, PROJECT)
        first, second = self.host.issues[(PROJECT, 1)], self.host.issues[(PROJECT, 2)]
        self.assertEqual((first.fields["Runwright Size"], first.fields["Runwright Trust"]), ("large", "full"))
        self.assertEqual(issue_block.read(first.body), {"repos": ["api"]})
        self.assertEqual(second.fields["Runwright Size"], "medium")
        self.assertNotIn("toml", second.body)

    def test_an_already_filled_field_is_not_overwritten(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright status": "ready", "Runwright Status": "proposed"})
        self.assertEqual(building.migrate_fields(self.ports, {}, PROJECT), ["Done."])

    def test_a_refusing_field_keeps_the_value_in_the_block(self):
        self.host.add_issue(PROJECT, 1, body='```toml # runwright\nsize = "S"\n```')
        self.host.set_field = mock.Mock(side_effect=RuntimeError("no option"))
        [line, _] = building.migrate_fields(self.ports, {}, PROJECT)
        self.assertIn("cannot set Runwright Size = small", line)
        self.assertEqual(issue_block.read(self.host.issues[(PROJECT, 1)].body), {"size": "S"})

    def test_refuses_when_a_renamed_field_does_not_exist(self):
        self.host.add_issue(PROJECT, 1, body='```toml # runwright\nsize = "S"\n```')
        with self.assertRaisesRegex(launching.LaunchRefused, "missing issue field.*Weight"):
            building.migrate_fields(self.ports, {"fields": {"size": "Weight"}}, PROJECT)
        self.assertEqual(issue_block.read(self.host.issues[(PROJECT, 1)].body), {"size": "S"})

    def test_refuses_outside_the_dock(self):
        dock.sail(self.ports, {}, by="director")
        with self.assertRaisesRegex(launching.LaunchRefused, "dock the machine first"):
            building.migrate_fields(self.ports, {}, PROJECT)

    def test_refuses_while_a_run_is_live(self):
        self.store.save_run({"id": "r1", "workflow": "quick", "family": "building", "project": PROJECT, "issue": 1,
                             "node": "code", "status": "running"})
        with self.assertRaises(launching.LaunchRefused):
            building.migrate_fields(self.ports, {}, PROJECT, "Legacy status")

