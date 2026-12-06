"""Tests de `runwright dock` / `runwright sail` : l'état de la machine, ses transitions, ce qu'elles envoient.

Tout passe par make_ports et les fakes, avec un `RUNWRIGHT_HOME` temporaire."""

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
from tests.test_launch import PROJECT, ROOT, make_ports


CAPTAIN = captain_address(PROJECT, "CAP-1")
NOW = None


class DockTestCase(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.orch = self.ports.orchestrator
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
        self.ports.store.save_mission({"id": f"{PROJECT}:CAP-1", "project": PROJECT, "milestone": "CAP-1",
                                       "captain": CAPTAIN, "status": "active", "orders": {}, "budget_usd": None,
                                       "spent_usd": 0.0, "report": None})
        self.ports.store.save_agent(CAPTAIN, "term-captain", "running")

    def state(self):
        return configuring.dock_state()

    def facts(self, name):
        return [m for m in self.orch.sent if m.kind == "fact" and m.body["fact"] == name]

    def remedies(self, run_id):
        return [m.body for m in self.orch.messages_to(f"run:{run_id}", "remedy")]


class DockingTest(DockTestCase):
    def test_dock_pose_l_etat_docking(self):
        dock.dock(self.ports, by="director")
        self.assertEqual(("docking", "director", False),
                         (self.state()["state"], self.state()["by"], self.state()["park_gated"]))

    def test_pendant_le_docking_launch_resume_et_next_sont_refuses(self):
        failed = self.launched(43)
        self.set_run(failed, status="failed")
        dock.dock(self.ports, by="director")
        for attempt in (lambda: self.launched(), lambda: resume(self.ports, self.config, failed)):
            with self.assertRaisesRegex(LaunchRefused, "docking: upgrade pending"):
                attempt()
        lines = building.start_next(self.ports, self.config, PROJECT, [42], "first-mate")
        self.assertTrue(lines[0].startswith("waiting: docking: upgrade pending"), lines)

    def test_le_lancement_d_un_captain_est_refuse(self):
        self.captain()
        self.ports.code_host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        dock.dock(self.ports, by="director")
        with self.assertRaisesRegex(LaunchRefused, "docking: upgrade pending"):
            launch(self.ports, self.config, "quick", PROJECT, issue=50, caller=CAPTAIN)
        self.assertEqual("active", self.ports.store.mission(f"{PROJECT}:CAP-1")["status"])

    def test_un_run_vivant_n_est_pas_touche_et_les_agents_sont_prevenus(self):
        run_id = self.launched()
        self.captain()
        dock.dock(self.ports, by="director")
        self.assertEqual("running", self.ports.store.load_run(run_id)["status"])
        self.assertEqual([], self.remedies(run_id))
        self.assertEqual(["first-mate", CAPTAIN], [m.to for m in self.facts("machine.docking")])
        self.assertEqual([run_id], self.facts("machine.docking")[0].body["detail"]["live"])

    def test_l_appelant_n_est_pas_prevenu(self):
        dock.dock(self.ports, by="first-mate")
        self.assertEqual([], self.facts("machine.docking"))

    def test_un_second_dock_garde_l_instant_et_l_auteur(self):
        dock.dock(self.ports, by="director")
        first = self.state()
        dock.dock(self.ports, by="first-mate", park_gated=True)
        second = self.state()
        self.assertEqual((first["at"], first["by"], True), (second["at"], second["by"], second["park_gated"]))

    def test_un_captain_ne_met_pas_la_machine_a_quai(self):
        with self.assertRaisesRegex(dock.DockRefused, "a captain cannot dock or sail"):
            dock.dock(self.ports, by=CAPTAIN)
        self.assertEqual({}, self.state())


class ParkGatedTest(DockTestCase):
    def test_park_gated_parque_les_runs_en_gate_seulement(self):
        gated, running = self.gated(42), self.launched(43)
        question = self.gated(44, cause="question")
        dock.dock(self.ports, by="director", park_gated=True)
        self.assertEqual([{"remedy": "park"}], self.remedies(gated))
        self.assertEqual(([], []), (self.remedies(running), self.remedies(question)))
        self.assertEqual([{"run": gated, "owner": "first-mate"}], self.state()["parked"])

    def test_settle_parque_un_run_qui_atteint_un_gate_et_une_seule_fois(self):
        run_id = self.launched()
        dock.dock(self.ports, by="director", park_gated=True)
        self.set_run(run_id, status="escalated", waiting={"units": [], "escalation": {"cause": "gate.merge"}})
        dock.settle(self.ports)
        dock.settle(self.ports)
        self.assertEqual([{"remedy": "park"}], self.remedies(run_id))

    def test_sans_park_gated_aucun_run_n_est_parque(self):
        run_id = self.gated()
        dock.dock(self.ports, by="director")
        dock.settle(self.ports)
        self.assertEqual([], self.remedies(run_id))


    def test_un_proprietaire_illisible_ne_parque_pas_et_le_tour_suivant_reessaie(self):
        run_id = self.gated()
        self.captain()  # une mission active : le propriétaire se lit sur GitHub
        with mock.patch.object(self.ports.code_host, "get_issue", side_effect=RuntimeError("gh down")):
            lines = dock.dock(self.ports, by="director", park_gated=True)
        self.assertIn(f"not parked {run_id}: gh down", lines)
        self.assertEqual(([], []), (self.remedies(run_id), self.state()["parked"]))
        self.assertEqual(["first-mate", CAPTAIN], [m.to for m in self.facts("machine.docking")])
        dock.settle(self.ports)
        self.assertEqual([{"remedy": "park"}], self.remedies(run_id))
        self.assertEqual([run_id], [one["run"] for one in self.state()["parked"]])


class DockedTest(DockTestCase):
    def test_docked_quand_plus_aucun_run_ne_vit_annonce_une_fois_au_first_mate(self):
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

    def test_settle_ne_fait_rien_quand_la_machine_navigue(self):
        self.assertEqual([], dock.settle(self.ports))
        self.assertEqual([], self.orch.sent)

    def test_le_monitor_constate_le_docked(self):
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
        self.set_run(run_id, status="parked", waiting=None)  # ce que le remède `park` fait dans le run
        return run_id

    def test_sail_relance_les_runs_parques_dans_le_dossier_de_leur_projet(self):
        run_id = self.parked()
        self.captain()
        opened = []
        self.orch.open_terminal = lambda title, command, cwd: opened.append((command, cwd)) or "term-new"
        self.config["projects"] = {"app": {"project": PROJECT, "path": "/registered/app"}}
        lines = dock.sail(self.ports, self.config, by="director")
        self.assertEqual({}, self.state())
        self.assertIn(f"relaunched {run_id}", lines)
        self.assertEqual([(f"runwright run {run_id}", "/registered/app")], opened)
        self.assertEqual("running", self.ports.store.load_run(run_id)["status"])
        sailing = self.facts("machine.sailing")
        self.assertEqual(["first-mate", CAPTAIN], [m.to for m in sailing])
        self.assertEqual([{"run": run_id, "owner": "first-mate"}], sailing[0].body["detail"]["relaunched"])

    def test_le_run_relance_escalade_de_nouveau_son_gate(self):
        run_id = self.parked()
        dock.sail(self.ports, self.config, by="director")
        state = RunState(**{k: v for k, v in self.ports.store.load_run(run_id).items() if k not in ("pid", "terminal")})
        flow = workflows.load(ROOT / "workflows" / "quick.yaml", roles=set(self.config["roles"]),
                              actions=set(actions.registry(self.config)))
        self.orch.open_box(f"run:{run_id}", "run")
        self.orch.boxes[f"run:{run_id}"] = []
        Run(flow, state, self.ports, actions.registry(self.config), load_roles(self.config)).play(wait=False)
        self.assertEqual(("escalated", "gate.merge"), (state.status, state.waiting["escalation"]["cause"]))

    def test_un_run_pas_encore_parque_n_est_pas_relance_et_c_est_dit(self):
        run_id = self.gated()
        dock.dock(self.ports, by="director", park_gated=True)
        lines = dock.sail(self.ports, self.config, by="director")
        self.assertTrue(any(line.startswith(f"not relaunched {run_id}: ") for line in lines), lines)
        self.assertEqual({}, self.state())

    def test_une_issue_deja_rejouee_n_est_pas_relancee(self):
        run_id = self.parked()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "id": "other", "status": "running"})
        lines = dock.sail(self.ports, self.config, by="director")
        self.assertTrue(any("already played by run other" in line for line in lines), lines)

    def test_sail_quand_on_navigue_deja_n_envoie_rien(self):
        self.assertEqual(["already sailing"], dock.sail(self.ports, self.config, by="director"))
        self.assertEqual([], self.orch.sent)

    def test_un_captain_ne_fait_pas_repartir_la_machine(self):
        dock.dock(self.ports, by="director")
        with self.assertRaises(dock.DockRefused):
            dock.sail(self.ports, self.config, by=CAPTAIN)
        self.assertEqual("docking", self.state()["state"])


class PersistenceTest(DockTestCase):
    def test_l_etat_survit_a_un_redemarrage_et_ses_transitions_sont_journalisees(self):
        dock.dock(self.ports, by="director")
        written = json.loads((self.home / "dock.json").read_text())
        self.assertEqual(written, configuring.dock_state())
        dock.settle(self.ports)
        dock.sail(self.ports, self.config, by="first-mate")
        events = self.ports.store.events("machine", "dock")
        self.assertEqual([("docking", "director"), ("docked", "director"), ("sailing", "first-mate")],
                         [(e["data"]["state"], e["data"]["by"]) for e in events])


class ConcurrenceTest(DockTestCase):
    def test_un_sail_arrive_pendant_le_tour_du_monitor_n_est_pas_defait(self):
        base = str(self.home / "runs.db")
        self.ports.store.close()
        self.ports = replace(self.ports, store=SqliteStore(base))
        self.addCleanup(self.ports.store.close)
        run_id = self.launched()
        dock.dock(self.ports, by="director", park_gated=True)
        self.set_run(run_id, status="escalated", waiting={"units": [], "escalation": {"cause": "gate.merge"}})
        lines, send = [], self.orch.send

        def sail_meanwhile():
            store = SqliteStore(base)  # une connexion SQLite ne change pas de fil
            lines.extend(dock.sail(replace(self.ports, store=store), self.config, by="director"))
            store.close()

        sailing = threading.Thread(target=sail_meanwhile)

        def send_while_sailing(to, kind, body, sender):
            if kind == "remedy":
                sailing.start()
                sailing.join(timeout=0.5)  # sans exclusion, le sail finit ici, au milieu du tour
            return send(to, kind, body, sender)

        self.orch.send = send_while_sailing
        dock.settle(self.ports)
        sailing.join(timeout=10)
        self.assertEqual({}, self.state())
        self.assertTrue(any(line.startswith(f"not relaunched {run_id}: ") for line in lines), lines)


class DescribeTest(DockTestCase):
    def test_l_etat_en_une_ligne(self):
        self.assertEqual("sailing", dock.describe(self.ports))
        gated = self.gated()
        dock.dock(self.ports, by="director")
        self.assertEqual(f"docking (1 run finishing: {gated} (waits on gate.merge))", dock.describe(self.ports))
        self.set_run(gated, status="done")
        dock.settle(self.ports)
        self.assertEqual("docked (idle, ready to upgrade: run /runwright:upgrade)", dock.describe(self.ports))


if __name__ == "__main__":
    unittest.main()
