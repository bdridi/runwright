"""Tests of `runwright dock` / `runwright sail`: the machine state, its transitions, what they send.

Everything goes through make_ports and the fakes, with a temporary `RUNWRIGHT_HOME`."""

import json
import os
import tempfile
import threading
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest import mock

from runwright.adapters.sqlite_store import SqliteStore
from runwright import actions, building, config as configuring, dock, monitor, workflow as workflows
from runwright.engine import Run, RunState
from runwright.launch import LaunchRefused, captain_address, launch, resume
from runwright.roles import load_roles
from tests import PLUGIN
from tests.test_launch import PROJECT, make_ports


CAPTAIN = captain_address(PROJECT, 9001)
NOW = None


class DockTestCase(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.mail, self.sessions = self.ports.mail, self.ports.sessions
        self.config["capacity"]["building"] = {"lanes": 5, "machine_lanes": 5}
        for number in (42, 43, 44):
            self.ports.code_host.add_issue(PROJECT, number, f"Issue {number}", type="Task", fields={"Runwright Status": "ready"})
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def launched(self, issue=42):
        return launch(self.ports, self.config, "quick", PROJECT, issue=issue)

    def set_run(self, run_id, **changes):
        self.ports.store.save_run({**self.ports.store.load_run(run_id), **changes})

    def gated(self, issue=42, cause="gate.merge"):
        run_id = self.launched(issue)
        self.set_run(run_id, status="escalated", node="merge_gate",
                     waiting={"units": [], "escalation": {"cause": cause}})
        return run_id

    def captain(self):
        self.ports.store.save_mission({"id": f"{PROJECT}#9001", "project": PROJECT, "issue": 9001, "title": "CAP-1",
                                       "captain": CAPTAIN, "status": "active", "orders": {}, "budget_usd": None,
                                       "spent_usd": 0.0, "report": None})
        self.ports.store.save_agent(CAPTAIN, "term-captain", "running")

    def state(self):
        return configuring.dock_state()

    def facts(self, name):
        return [m for m in self.mail.sent if m.kind == "fact" and m.body["fact"] == name]

    def remedies(self, run_id):
        return [m.body for m in self.mail.messages_to(f"run:{run_id}", "remedy")]


class DockingTest(DockTestCase):
    def test_dock_sets_the_docking_state(self):
        dock.dock(self.ports, by="director")
        self.assertEqual(("docking", "director", False),
                         (self.state()["state"], self.state()["by"], self.state()["park_gated"]))

    def test_while_docking_launch_resume_and_next_are_refused(self):
        failed = self.launched(43)
        self.set_run(failed, status="failed")
        dock.dock(self.ports, by="director")
        for attempt in (lambda: self.launched(), lambda: resume(self.ports, self.config, failed)):
            with self.assertRaisesRegex(LaunchRefused, "docking: upgrade pending"):
                attempt()
        lines = building.start_next(self.ports, self.config, PROJECT, [42], "first-mate")
        self.assertTrue(lines[0].startswith("waiting: docking: upgrade pending"), lines)

    def test_launching_a_captain_is_refused(self):
        self.captain()
        self.ports.code_host.add_issue(PROJECT, 50, "In mission", parent=9001)
        dock.dock(self.ports, by="director")
        with self.assertRaisesRegex(LaunchRefused, "docking: upgrade pending"):
            launch(self.ports, self.config, "quick", PROJECT, issue=50, caller=CAPTAIN)
        self.assertEqual("active", self.ports.store.mission(f"{PROJECT}#9001")["status"])

    def test_a_live_run_is_not_touched_and_the_agents_are_warned(self):
        run_id = self.launched()
        self.captain()
        dock.dock(self.ports, by="director")
        self.assertEqual("running", self.ports.store.load_run(run_id)["status"])
        self.assertEqual([], self.remedies(run_id))
        self.assertEqual(["first-mate", CAPTAIN], [m.to for m in self.facts("machine.docking")])
        self.assertEqual([run_id], self.facts("machine.docking")[0].body["detail"]["live"])

    def test_the_caller_is_not_warned(self):
        dock.dock(self.ports, by="first-mate")
        self.assertEqual([], self.facts("machine.docking"))

    def test_a_second_dock_keeps_the_instant_and_the_author(self):
        dock.dock(self.ports, by="director")
        first = self.state()
        dock.dock(self.ports, by="first-mate", park_gated=True)
        second = self.state()
        self.assertEqual((first["at"], first["by"], True), (second["at"], second["by"], second["park_gated"]))

    def test_a_captain_does_not_dock_the_machine(self):
        with self.assertRaisesRegex(dock.DockRefused, "a captain cannot dock or sail"):
            dock.dock(self.ports, by=CAPTAIN)
        self.assertEqual({}, self.state())


class ParkGatedTest(DockTestCase):
    def test_park_gated_parks_only_the_gated_runs(self):
        gated, running = self.gated(42), self.launched(43)
        question = self.gated(44, cause="question")
        dock.dock(self.ports, by="director", park_gated=True)
        self.assertEqual([{"remedy": "park"}], self.remedies(gated))
        self.assertEqual(([], []), (self.remedies(running), self.remedies(question)))
        self.assertEqual([{"run": gated, "owner": "first-mate"}], self.state()["parked"])

    def test_settle_parks_a_run_reaching_a_gate_and_only_once(self):
        run_id = self.launched()
        dock.dock(self.ports, by="director", park_gated=True)
        self.set_run(run_id, status="escalated", waiting={"units": [], "escalation": {"cause": "gate.merge"}})
        dock.settle(self.ports)
        dock.settle(self.ports)
        self.assertEqual([{"remedy": "park"}], self.remedies(run_id))

    def test_without_park_gated_no_run_is_parked(self):
        run_id = self.gated()
        dock.dock(self.ports, by="director")
        dock.settle(self.ports)
        self.assertEqual([], self.remedies(run_id))


    def test_an_unreadable_owner_does_not_park_and_the_next_turn_retries(self):
        run_id = self.gated()
        self.captain()  # an active mission: the owner is read on GitHub
        with mock.patch.object(self.ports.code_host, "get_issue", side_effect=RuntimeError("gh down")):
            lines = dock.dock(self.ports, by="director", park_gated=True)
        self.assertIn(f"not parked {run_id}: gh down", lines)
        self.assertEqual(([], []), (self.remedies(run_id), self.state()["parked"]))
        self.assertEqual(["first-mate", CAPTAIN], [m.to for m in self.facts("machine.docking")])
        dock.settle(self.ports)
        self.assertEqual([{"remedy": "park"}], self.remedies(run_id))
        self.assertEqual([run_id], [one["run"] for one in self.state()["parked"]])


class DockedTest(DockTestCase):
    def test_docked_when_no_run_lives_any_more_announced_once_to_the_first_mate(self):
        run_id = self.launched()
        self.captain()
        dock.dock(self.ports, by="director")
        dock.settle(self.ports)
        self.assertEqual("docking", self.state()["state"])
        self.set_run(run_id, status="done")
        dock.settle(self.ports)
        dock.settle(self.ports)
        self.assertEqual("docked", self.state()["state"])
        self.assertEqual(["first-mate"], [m.to for m in self.facts("machine.docked")])

    def test_settle_does_nothing_when_the_machine_sails(self):
        self.assertEqual([], dock.settle(self.ports))
        self.assertEqual([], self.mail.sent)

    def test_the_monitor_notes_the_docked_state(self):
        run_id = self.launched()
        dock.dock(self.ports, by="director")
        self.set_run(run_id, status="done")
        monitor.tick(self.ports, self.config, NOW, {}, pid_alive=lambda pid: True, probes=[monitor.probe_dock])
        self.assertEqual("docked", self.state()["state"])
        self.assertIn(monitor.probe_dock, monitor.PROBES)


class SailTest(DockTestCase):
    def parked(self, issue=42):
        run_id = self.gated(issue)
        dock.dock(self.ports, by="director", park_gated=True)
        self.set_run(run_id, status="parked", waiting=None)  # what the `park` remedy does in the run
        for remedy in self.mail.check(f"run:{run_id}"):
            self.mail.ack(f"run:{run_id}", remedy.id)  # the run read it
        return run_id

    def test_sail_relaunches_the_parked_runs_in_their_project_folder(self):
        run_id = self.parked()
        self.captain()
        opened = []
        self.sessions.open_terminal = lambda title, command, cwd, group: opened.append((command, cwd)) or "term-new"
        self.config["projects"] = {"app": {"project": PROJECT, "path": "/registered/app"}}
        lines = dock.sail(self.ports, self.config, by="director")
        self.assertEqual({}, self.state())
        self.assertIn(f"relaunched {run_id}", lines)
        self.assertEqual([(f"runwright run {run_id}", "/registered/app")], opened)
        self.assertEqual("running", self.ports.store.load_run(run_id)["status"])
        sailing = self.facts("machine.sailing")
        self.assertEqual(["first-mate", CAPTAIN], [m.to for m in sailing])
        self.assertEqual([{"run": run_id, "owner": "first-mate"}], sailing[0].body["detail"]["relaunched"])

    def test_the_relaunched_run_escalates_its_gate_again(self):
        run_id = self.parked()
        dock.sail(self.ports, self.config, by="director")
        state = RunState(**{k: v for k, v in self.ports.store.load_run(run_id).items() if k not in ("pid", "terminal")})
        flow = workflows.load(PLUGIN / "workflows" / "quick.yaml", roles=set(self.config["roles"]),
                              actions=set(actions.registry(self.config)))
        Run(flow, state, self.ports, actions.registry(self.config), load_roles(self.config)).play(wait=False)
        self.assertEqual(("escalated", "gate.merge"), (state.status, state.waiting["escalation"]["cause"]))

    def test_a_run_not_yet_parked_is_not_relaunched_and_it_is_said(self):
        run_id = self.gated()
        dock.dock(self.ports, by="director", park_gated=True)
        lines = dock.sail(self.ports, self.config, by="director")
        self.assertTrue(any(line.startswith(f"not relaunched {run_id}: ") for line in lines), lines)
        self.assertEqual({}, self.state())

    def test_an_already_replayed_issue_is_not_relaunched(self):
        run_id = self.parked()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "id": "other", "status": "running"})
        lines = dock.sail(self.ports, self.config, by="director")
        self.assertTrue(any("already played by run other" in line for line in lines), lines)

    def test_sail_when_already_sailing_sends_nothing(self):
        self.assertEqual(["already sailing"], dock.sail(self.ports, self.config, by="director"))
        self.assertEqual([], self.mail.sent)

    def test_a_captain_does_not_restart_the_machine(self):
        dock.dock(self.ports, by="director")
        with self.assertRaises(dock.DockRefused):
            dock.sail(self.ports, self.config, by=CAPTAIN)
        self.assertEqual("docking", self.state()["state"])


class PersistenceTest(DockTestCase):
    def test_the_state_survives_a_restart_and_its_transitions_are_journaled(self):
        dock.dock(self.ports, by="director")
        written = json.loads((self.home / "dock.json").read_text())
        self.assertEqual(written, configuring.dock_state())
        dock.settle(self.ports)
        dock.sail(self.ports, self.config, by="first-mate")
        events = self.ports.store.events("machine", "dock")
        self.assertEqual([("docking", "director"), ("docked", "director"), ("sailing", "first-mate")],
                         [(e["data"]["state"], e["data"]["by"]) for e in events])


class ConcurrencyTest(DockTestCase):
    def test_a_sail_arriving_during_the_monitor_turn_is_not_undone(self):
        base = str(self.home / "runs.db")
        self.ports.store.close()
        self.ports = replace(self.ports, store=SqliteStore(base))
        self.addCleanup(self.ports.store.close)
        run_id = self.launched()
        dock.dock(self.ports, by="director", park_gated=True)
        self.set_run(run_id, status="escalated", waiting={"units": [], "escalation": {"cause": "gate.merge"}})
        lines, send = [], self.mail.send

        def sail_meanwhile():
            store = SqliteStore(base)  # a SQLite connection does not change thread
            lines.extend(dock.sail(replace(self.ports, store=store), self.config, by="director"))
            store.close()

        sailing = threading.Thread(target=sail_meanwhile)

        def send_while_sailing(to, kind, body, sender):
            if kind == "remedy":
                sailing.start()
                sailing.join(timeout=0.5)  # without exclusion, the sail ends here, in the middle of the turn
            return send(to, kind, body, sender)

        self.mail.send = send_while_sailing
        dock.settle(self.ports)
        sailing.join(timeout=10)
        self.assertEqual({}, self.state())
        self.assertTrue(any(line.startswith(f"not relaunched {run_id}: ") for line in lines), lines)


class DescribeTest(DockTestCase):
    def test_the_state_on_one_line(self):
        self.assertEqual("sailing", dock.describe(self.ports))
        gated = self.gated()
        dock.dock(self.ports, by="director")
        self.assertEqual(f"docking (1 run finishing: {gated} (waits on gate.merge))", dock.describe(self.ports))
        self.set_run(gated, status="done")
        dock.settle(self.ports)
        self.assertEqual("docked (idle, ready to upgrade: run /runwright:upgrade)", dock.describe(self.ports))


if __name__ == "__main__":
    unittest.main()
