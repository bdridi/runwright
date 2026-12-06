"""Tests du passage du shaping au building : la file `proposed` -> `ready`, `runwright next` et les sondes du monitor."""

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
    """Les champs d'une issue `ready` (un dict neuf : `set_field` le modifie)."""
    return {"Runwright Status": "ready", **fields}


class BuildingCase(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()  # jamais le registre de la vraie machine
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.host, self.orch, self.store = self.ports.code_host, self.ports.orchestrator, self.ports.store

    def ready(self, *numbers):
        """Le oui du director : ces issues passent `ready` sur GitHub (le champ de la file)."""
        for number in numbers:
            self.host.set_field(PROJECT, number, "Runwright Status", "ready")

    def run_of(self, number, status, run_id=None):
        """Un run de building d'une issue, dans l'état donné."""
        self.store.save_run({"id": run_id or f"build-{number}-{status}", "workflow": "build", "family": "building",
                             "project": PROJECT, "issue": number, "mode": "autopilot", "node": "code",
                             "status": status, "context": {}})

    def triggered(self):
        """Les numéros des issues que la file déclenche."""
        return [found.issue.number for found in building.triggered_issues(self.ports, self.config, PROJECT)]

    def next_lines(self, *issues, caller="first-mate"):
        return building.start_next(self.ports, self.config, PROJECT, list(issues) or None, caller)


class NextTest(BuildingCase):
    def test_lance_les_issues_ready_selon_leur_size(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright Size": "small"})
        self.host.add_issue(PROJECT, 2)
        self.ready(1, 2)
        first, second = self.next_lines()
        self.assertTrue(first.startswith("launched strict-quick-1-") and first.endswith("(strict-quick: triggers ready.*.small, plugin)"))
        self.assertTrue(second.startswith("launched build-2-") and second.endswith("(build: triggers ready.*, plugin; no type nor Size)"))

    def test_une_issue_s_ready_part_en_strict_quick_sans_repli(self):
        """E9 (#20)."""
        self.host.add_issue(PROJECT, 1, fields={"Runwright Size": "small"})
        self.ready(1)
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched strict-quick-1-\w+ \(strict-quick: triggers ready\.\*\.small, plugin\)$")
        self.assertEqual([], self.store.events(kind="workflow_defaulted"))

    def test_ignore_les_issues_proposed_fermees_et_celles_qui_ont_deja_un_run(self):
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

    def test_une_issue_bloquee_attend_avec_la_raison(self):
        self.host.add_issue(PROJECT, 1)
        self.host.add_issue(PROJECT, 2, blocked_by=[1])
        self.ready(1, 2)
        _, second = self.next_lines()
        self.assertEqual(second, f"waiting: {PROJECT}#2 is blocked by the open issue #1")

    def test_la_capacite_refuse_et_l_issue_attend(self):
        for number in (1, 2, 3):
            self.host.add_issue(PROJECT, number, fields=ready_fields())
        lines = self.next_lines(1, 2, 3)
        self.assertEqual([line.split()[0] for line in lines], ["launched", "launched", "waiting:"])
        self.assertIn("no free building lane", lines[2])

    def test_une_issue_non_ready_n_est_jamais_lancee_sans_demande(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright Status": "proposed"})
        self.host.add_issue(PROJECT, 2)
        self.assertEqual(self.next_lines(), [])

    def test_une_issue_ecrite_a_la_main_puis_passee_ready_part(self):
        self.host.add_issue(PROJECT, 8, fields={"Runwright Size": "small"})
        self.ready(8)
        self.assertIn("(strict-quick: triggers ready.*.small, plugin)", self.next_lines()[0])

    def test_c3_un_run_fini_ne_cache_pas_l_issue_remise_ready_mais_un_run_vivant_oui(self):
        for number in (1, 2, 3):
            self.host.add_issue(PROJECT, number)
        self.ready(1, 2, 3)
        self.run_of(1, "failed")
        self.run_of(2, "done")
        self.run_of(3, "running")
        self.assertEqual(self.triggered(), [1, 2])

    def test_le_champ_de_la_file_vient_de_la_config(self):
        self.config["fields"] = {"status": "Ballet status"}
        self.host.add_issue(PROJECT, 1, fields={"Runwright Status": "ready"})
        self.host.add_issue(PROJECT, 2, fields={"Ballet status": "ready"})
        self.assertEqual(self.triggered(), [2])

    def test_lancer_ne_touche_pas_au_champ_sans_in_progress(self):
        self.config["queue"] = {"in_progress": ""}
        self.host.add_issue(PROJECT, 1)
        self.ready(1)
        self.next_lines()
        self.assertEqual(self.host.issues[(PROJECT, 1)].fields["Runwright Status"], "ready")

    def test_lancer_pose_in_progress_quand_la_config_le_definit(self):
        self.config["queue"] = {"in_progress": "in-progress"}
        self.host.add_issue(PROJECT, 1)
        self.ready(1)
        self.next_lines()
        self.assertEqual(self.host.issues[(PROJECT, 1)].fields["Runwright Status"], "in-progress")

    def test_un_champ_qui_refuse_la_valeur_n_empeche_pas_le_lancement(self):
        self.config["queue"] = {"in_progress": "running"}
        self.host.add_issue(PROJECT, 1)
        self.ready(1)
        self.host.set_field = mock.Mock(side_effect=RuntimeError("the field has no option 'running'"))
        (line,) = self.next_lines()
        self.assertTrue(line.startswith("launched "), line)
        self.assertIn("cannot mark it 'running'", line)

    def test_une_issue_refusee_reste_ready(self):
        self.config["queue"] = {"in_progress": "in-progress"}
        self.host.add_issue(PROJECT, 1)
        self.host.add_issue(PROJECT, 2, blocked_by=[1])
        self.ready(1, 2)
        self.next_lines()
        self.assertEqual(self.host.issues[(PROJECT, 2)].fields["Runwright Status"], "ready")

    def test_une_issue_donnee_dont_le_statut_ne_declenche_rien_attend(self):
        self.host.add_issue(PROJECT, 5, fields={"Runwright Size": "small", "Runwright Status": "running"})
        self.host.add_issue(PROJECT, 6, fields={"Runwright Size": "small"})
        self.assertEqual([f"waiting: {PROJECT}#5 is 'running': no trigger starts a workflow (no trigger for running.*.small)",
                          f"waiting: {PROJECT}#6 has no status: no trigger starts a workflow (no trigger for no status.*.small)"],
                         self.next_lines(5, 6))

    def test_c1_next_lance_strict_quick_sur_une_task_small_et_heal_sur_un_bug_large(self):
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

    def test_en_mission_le_captain_ne_lance_que_son_milestone(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS.replace('["quick"]', '["quick", "strict-quick"]'))
        self.host.add_issue(PROJECT, 1, milestone="CAP-1", fields={"Runwright Size": "small"})
        self.host.add_issue(PROJECT, 2, fields={"Runwright Size": "small"})
        from runwright.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.ready(1, 2)
        lines = self.next_lines(caller=CAPTAIN)
        self.assertEqual(len(lines), 1)
        self.assertIn("strict-quick-1-", lines[0])

    def test_en_mission_le_first_mate_n_a_pas_les_issues_du_milestone(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.add_issue(PROJECT, 1, milestone="CAP-1", fields=ready_fields(**{"Runwright Size": "small"}))
        from runwright.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertIn(f"belongs to {CAPTAIN}", self.next_lines(1)[0])

    def test_les_ordres_de_la_mission_limitent_les_workflows(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)  # n'autorise que quick
        self.host.add_issue(PROJECT, 1, milestone="CAP-1", fields=ready_fields())  # Size M -> build
        from runwright.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertIn("not allowed by the mission's orders", self.next_lines(1, caller=CAPTAIN)[0])

    def test_c2_une_mission_sans_frame_dans_ses_ordres_laisse_la_capability_attendre(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)  # n'autorise que quick
        self.host.add_issue(PROJECT, 95, "Offline mode", type="Capability", milestone="CAP-1", fields=ready_fields())
        from runwright.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        (line,) = self.next_lines(95, caller=CAPTAIN)
        self.assertIn("workflow 'frame' is not allowed by the mission's orders", line)

    def test_la_commande_affiche_une_ligne_par_issue(self):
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

    def test_next_reprend_le_run_parque_sans_en_creer(self):
        run_id = self.parked()
        self.assertEqual([f"resumed {run_id} at merge_gate"], self.next_lines())
        self.assertEqual([run_id], [run["id"] for run in self.store.runs(PROJECT)])
        self.assertEqual("running", self.store.load_run(run_id)["status"])
        self.assertEqual([], self.orch.worktrees)

    def assert_waits(self, run_id, reason, caller="first-mate"):
        self.assertEqual([f"waiting: {reason}"], self.next_lines(12, caller=caller))
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_next_ne_reprend_pas_le_run_d_une_issue_fermee(self):
        run_id = self.parked()
        self.host.issues[(PROJECT, 12)].state = "closed"
        self.assert_waits(run_id, f"{PROJECT}#12 is closed: nothing to play")

    def test_next_ne_reprend_pas_le_run_d_une_issue_d_un_autre_proprietaire(self):
        run_id = self.parked()
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        launching.start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assert_waits(run_id, f"{PROJECT}#12 belongs to first-mate, not to {CAPTAIN}", caller=CAPTAIN)
        self.host.issues[(PROJECT, 12)].milestone = "CAP-1"
        self.assert_waits(run_id, f"{PROJECT}#12 belongs to {CAPTAIN}, not to first-mate")

    def test_un_run_abandonne_laisse_partir_un_run_neuf(self):
        run_id = self.parked()
        launching.abandon(self.ports, run_id, "director")
        line = self.next_lines()[0]
        self.assertRegex(line, r"^launched build-12-\w+ \(build")
        self.assertNotIn(run_id, line)

    def test_c6_next_ne_reprend_pas_un_run_improve_parque_et_lance_build_sur_l_issue(self):
        run_id = self.parked(workflow="improve", node="proposal_gate")
        self.assertIsNone(launching.resumable_run(self.store, self.config, PROJECT, 12))
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched build-12-\w+ \(build: triggers ready\.\*, plugin; no Size\)$")
        self.assertNotIn(run_id, line)
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_une_reprise_refusee_fait_attendre(self):
        run_id = launching.launch(self.ports, self.config, "build", PROJECT, 12)
        self.config["capacity"]["building"]["lanes"] = 0
        self.store.save_run({**self.store.load_run(run_id), "status": "parked", "node": "merge_gate"})
        self.assertTrue(self.next_lines()[0].startswith(f"waiting: {PROJECT} has no free building lane"))

    def test_un_run_parque_par_son_workflow_laisse_partir_un_run_neuf(self):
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
        """Lance une issue `ready` ; rend sa ligne et, si un run est parti, ses événements `workflow_defaulted`."""
        self.host.add_issue(PROJECT, number, **fields)
        self.ready(number)
        (line,) = self.next_lines()
        runs = self.store.runs(PROJECT)
        events = self.store.events(runs[0]["id"], kind="workflow_defaulted") if runs else []
        return line, [event["data"] for event in events]

    def test_sans_type_ni_size_la_ligne_et_le_journal_disent_le_defaut(self):
        line, events = self.next_one()
        self.assertRegex(line, r"^launched build-170-\w+ \(build: triggers ready\.\*, plugin; no type nor Size\)$")
        self.assertEqual(events, [{"workflow": "build", "reason": "no type nor Size"}])
        kinds = [event["kind"] for event in self.store.events(self.store.runs(PROJECT)[0]["id"])]
        self.assertEqual(kinds[:2], ["run_started", "workflow_defaulted"])

    def test_un_type_non_route_sans_size_dit_no_size(self):
        line, events = self.next_one(type="Feature")
        self.assertTrue(line.endswith("(build: triggers ready.*, plugin; no Size)"), line)
        self.assertEqual(events, [{"workflow": "build", "reason": "no Size"}])

    def test_une_size_inconnue_est_nommee(self):
        line, events = self.next_one(fields={"Runwright Size": "XL"})
        self.assertTrue(line.endswith("(build: triggers ready.*, plugin; unknown Size 'XL')"), line)
        self.assertEqual(events, [{"workflow": "build", "reason": "unknown Size 'XL'"}])

    def test_une_size_connue_un_bug_ou_le_bloc_ne_changent_ni_la_ligne_ni_le_journal(self):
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

    def test_refuse_ne_lance_pas_un_defaut_et_l_issue_reste_ready(self):
        self.config["launch"]["fallback"] = "refuse"
        line, _ = self.next_one()
        self.assert_refused(line)

    def test_c2_refuse_ne_lance_pas_une_task_sans_size_routee_par_le_fourre_tout(self):
        self.config["launch"]["fallback"] = "refuse"
        line, _ = self.next_one(type="Task")
        self.assertEqual(line, f"waiting: {PROJECT}#170 has no Size: set its type or Size, or `workflow = \"...\"` "
                               f"in its runwright block ([launch] fallback = \"refuse\")")
        self.assertEqual(self.store.runs(PROJECT), [])

    def test_c2_une_cellule_vide_fait_attendre_l_issue_en_nommant_la_cellule(self):
        self.config["triggers"]["ready.*.small"] = ""
        self.host.add_issue(PROJECT, 170, fields=ready_fields(**{"Runwright Size": "small"}))
        self.assertEqual([], self.triggered())  # la cellule vide : la file ne la déclenche pas
        (line,) = self.next_lines(170)
        self.assertEqual(line, f"waiting: {PROJECT}#170 is 'ready': no trigger starts a workflow (triggers ready.*.small, plugin)")
        self.assertEqual(self.store.runs(PROJECT), [])

    def test_refuse_laisse_partir_une_issue_de_size_connue(self):
        self.config["launch"]["fallback"] = "refuse"
        line, events = self.next_one(fields={"Runwright Size": "small"})
        self.assertTrue(line.startswith("launched strict-quick-170-") and line.endswith("(strict-quick: triggers ready.*.small, plugin)"), line)
        self.assertEqual(events, [])

    def test_un_fallback_inconnu_fait_attendre_en_le_disant(self):
        self.config["launch"]["fallback"] = "maybe"
        line, _ = self.next_one()
        self.assertEqual(line, 'waiting: unknown [launch] fallback \'maybe\': "launch" or "refuse"')
        self.assertEqual(self.store.runs(PROJECT), [])

    def test_le_fallback_d_une_mission_vaut_pour_son_captain(self):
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
        self.config["projects"] = {"app": {"project": PROJECT}}  # inscrit par la machine, sans aucun run

    def probe(self):
        return monitor.probe_unblocked(self.ports, self.config, NOW)

    def facts(self):
        return [m for m in self.orch.messages_to("first-mate", "fact") if m.body["fact"] == "issue.unblocked"]

    def test_signale_quand_les_bloqueurs_se_ferment_une_seule_fois(self):
        self.probe()  # tour 1 : #2 est bloquée par #1, ouverte
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.probe()
        (fait,) = self.facts()
        self.assertEqual(fait.body["detail"]["issue"], 2)

    def test_silencieux_tant_qu_un_bloqueur_est_ouvert(self):
        self.probe()
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_une_issue_jamais_vue_bloquee_n_est_pas_signalee(self):
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_une_issue_deja_lancee_n_est_plus_sondee(self):
        self.probe()
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.next_lines(2)
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_le_fait_va_au_captain_quand_l_issue_est_dans_son_milestone(self):
        from runwright.launch import start_mission
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.issues[(PROJECT, 2)].milestone = "CAP-1"
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.probe()
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.assertEqual(len(self.orch.messages_to(CAPTAIN, "fact")), 1)

    def test_une_issue_proposed_n_est_pas_signalee(self):
        self.host.set_field(PROJECT, 2, "Runwright Status", "proposed")
        self.probe()
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_la_sonde_est_branchee_sur_le_tour_du_monitor(self):
        self.assertIn(monitor.probe_issues, monitor.PROBES)


class TriggeredQualifyTest(BuildingCase):
    """Une Opportunity `proposed` est qualifiée par la table, comme avant : `issue.triggered` puis `next`."""

    def setUp(self):
        super().setUp()
        self.opportunity(1)
        self.run_of(9, "done", "shape-1")  # un run en base : le projet est connu

    def opportunity(self, number, kind="Opportunity", state="proposed"):
        self.host.add_issue(PROJECT, number, "Dark mode", type=kind)
        self.host.set_field(PROJECT, number, "Runwright Status", state)

    def probe(self):
        return monitor.probe_issues(self.ports, self.config, NOW)

    def test_c3_une_opportunity_proposed_est_signalee_une_seule_fois(self):
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.assertEqual(self.probe(), [])
        [fact] = self.orch.messages_to("first-mate", "fact")
        self.assertEqual((fact.body["fact"], fact.body["detail"]),
                         ("issue.triggered", {"project": PROJECT, "issue": 1, "title": "Dark mode",
                                              "status": "proposed", "workflow": "qualify"}))

    def test_c3_next_lance_qualify_sur_une_opportunity_proposed_et_la_marque_en_cours(self):
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched qualify-1-\w+ \(qualify: triggers proposed\.Opportunity, plugin\)$")
        self.assertEqual("running", self.host.issues[(PROJECT, 1)].fields["Runwright Status"])

    def test_c1_une_capability_ready_est_signalee_et_lancee_en_frame_sur_son_issue(self):
        self.opportunity(95, kind="Capability", state="ready")
        self.host.get_issue(PROJECT, 1).type = "Feature"  # l'Opportunity du setUp n'est pas l'objet du test
        self.host.set_field(PROJECT, 1, "Runwright Status", "qualified")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        [fact] = self.orch.messages_to("first-mate", "fact")
        self.assertEqual("frame", fact.body["detail"]["workflow"])
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched frame-95-\w+ \(frame: triggers ready\.Capability, plugin\)$")

    def test_c3_une_cellule_vide_du_projet_ne_signale_ni_ne_lance_rien(self):
        self.config["triggers"]["proposed.Opportunity"] = ""
        self.assertEqual(self.probe(), [])
        self.assertEqual(self.next_lines(), [])
        self.assertEqual([], self.store.runs(PROJECT, live_only=True))

    def test_une_opportunity_vue_a_quai_est_signalee_apres_sail(self):
        dock.dock(self.ports, by="director")
        self.assertEqual(self.probe(), [])  # docking
        dock.settle(self.ports)
        self.assertEqual(self.probe(), [])  # docked
        dock.sail(self.ports, self.config, by="director")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])

    def test_ni_une_feature_ni_une_opportunity_qualifiee(self):
        self.host.set_field(PROJECT, 1, "Runwright Status", "qualified")
        self.opportunity(2, kind="Feature")
        self.assertEqual(self.probe(), [])

    def test_c3_une_opportunity_remise_proposed_apres_un_qualify_est_qualifiee_de_nouveau(self):
        self.opportunity(3)
        self.store.save_run({"id": "qualify-3", "workflow": "qualify", "family": "shaping", "project": PROJECT,
                             "issue": 3, "node": "mark", "status": "done", "context": {}})
        self.host.set_field(PROJECT, 1, "Runwright Status", "qualified")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.assertEqual(self.probe(), [])
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched qualify-3-\w+ ")

    def test_un_shaping_termine_ne_cache_pas_une_issue_ready(self):
        self.ready(1)
        self.store.save_run({"id": "qualify-1", "workflow": "qualify", "family": "shaping", "project": PROJECT,
                             "issue": 1, "node": "mark", "status": "done", "context": {}})
        self.assertEqual(self.triggered(), [1])

    def test_la_sonde_est_branchee_sur_le_tour_du_monitor(self):
        self.assertIn(monitor.probe_issues, monitor.PROBES)
        self.assertEqual([], [probe for probe in monitor.PROBES if probe.__name__ in ("probe_ready", "probe_opportunities")])


class ReadyProbeTest(BuildingCase):
    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1, "Wishlist")
        self.host.set_field(PROJECT, 1, "Runwright Status", "proposed")
        self.run_of(9, "done", "shape-1")  # un run en base : le projet est connu

    def probe(self, config=None):
        return monitor.probe_issues(self.ports, config or self.config, NOW)

    def other_dir(self) -> str:
        """Un projet inscrit sur une machine isolée : son dossier porte sa config (le champ de sa file)."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "other" / ".runwright").mkdir(parents=True)
        (root / "other" / ".runwright" / "config.toml").write_text('[fields]\nstatus = "Ballet status"\n')
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(root / "home")})
        patcher.start()
        self.addCleanup(patcher.stop)
        return str(root / "other")

    def facts(self, address="first-mate"):
        return [m for m in self.orch.messages_to(address, "fact") if m.body["fact"] == "issue.triggered"]

    def test_une_issue_proposed_sans_cellule_ne_declenche_rien(self):
        self.probe()
        self.assertEqual(self.facts(), [])

    def test_le_passage_a_ready_envoie_issue_triggered_une_seule_fois(self):
        self.ready(1)
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.probe()
        (fait,) = self.facts()
        self.assertEqual(fait.body["detail"], {"project": PROJECT, "issue": 1, "title": "Wishlist", "status": "ready",
                                               "workflow": "build"})

    def test_c3_une_issue_avec_un_run_vivant_n_est_pas_signalee_et_next_ne_lance_rien(self):
        self.host.add_issue(PROJECT, 2)
        self.ready(2)
        self.run_of(2, "running")
        self.probe()
        self.probe()
        self.assertEqual(self.facts(), [])
        self.assertEqual(self.next_lines(), [])

    def test_c3_une_issue_remise_ready_apres_un_run_reussi_est_une_nouvelle_entree_signalee_une_fois(self):
        self.host.add_issue(PROJECT, 3)
        self.ready(3)
        self.run_of(3, "done")
        self.probe()
        self.probe()
        (fait,) = self.facts()
        self.assertEqual(3, fait.body["detail"]["issue"])
        (line,) = [line for line in self.next_lines() if "#3" in line or "-3-" in line]
        self.assertRegex(line, r"^launched build-3-\w+ ")

    def test_c3_une_issue_bloquee_par_son_run_et_sans_run_vivant_n_est_pas_signalee(self):
        self.host.add_issue(PROJECT, 4)
        self.host.set_field(PROJECT, 4, "Runwright Status", "blocked")
        self.run_of(4, "failed")
        self.probe()
        self.assertEqual(self.facts(), [])
        self.assertEqual(self.next_lines(), [])

    def test_une_issue_relancee_apres_un_echec_puis_ready_de_nouveau_est_re_signalee(self):
        self.ready(1)
        self.probe()
        self.run_of(1, "failed")  # lancée puis échouée
        self.probe()
        self.assertEqual(len(self.facts()), 2)
        self.probe()
        self.assertEqual(len(self.facts()), 2)

    def test_le_fait_va_au_captain_quand_l_issue_est_dans_son_milestone(self):
        from runwright.launch import start_mission
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.issues[(PROJECT, 1)].milestone = "CAP-1"
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.ready(1)
        self.probe()
        self.assertEqual(len(self.facts(CAPTAIN)), 1)

    def test_les_projets_inscrits_sont_sondes_avec_le_champ_de_leur_propre_config(self):
        self.host.add_issue("acme/other", 5)
        self.host.set_field("acme/other", 5, "Ballet status", "ready")
        self.probe({**self.config, "projects": {"other": {"project": "acme/other", "path": self.other_dir()}}})
        self.assertEqual([m.body["detail"]["project"] for m in self.facts()], ["acme/other"])

    def test_une_lecture_de_la_file_par_statut_et_par_projet(self):
        self.ready(1)
        monitor.probe_issues(self.ports, self.config, NOW)
        reads = [call for call in self.host.calls if call[0] == "issues_with_field"]
        self.assertEqual(reads, [("issues_with_field", PROJECT, "Runwright Status", "proposed"),
                                 ("issues_with_field", PROJECT, "Runwright Status", "ready"),
                                 ("issues_with_field", PROJECT, "Runwright Status", "rework")])

    def test_un_projet_illisible_n_arrete_pas_les_autres(self):
        self.host.add_issue("acme/other", 5)
        self.host.set_field("acme/other", 5, "Ballet status", "ready")
        lire = self.host.issues_with_field

        def capricieux(project, field, value):
            if project == PROJECT:
                raise RuntimeError("gh down")
            return lire(project, field, value)
        self.host.issues_with_field = capricieux
        lines = self.probe({**self.config, "projects": {"other": {"project": "acme/other", "path": self.other_dir()}}})
        self.assertIn("sent issue.triggered to first-mate", lines)
        self.assertTrue(any(line.startswith(f"error on {PROJECT}") for line in lines))

    def test_c3_une_issue_a_bloc_illisible_ou_a_workflow_inconnu_est_signalee_sans_arreter_le_projet(self):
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
    """Un statut que le projet ajoute dans `[queue] director` démarre le workflow que sa cellule nomme."""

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
        self.run_of(9, "done", "shape-1")  # un run en base : le projet est connu

    def test_c2_l_issue_sur_to_spike_est_signalee_avec_son_workflow(self):
        monitor.probe_issues(self.ports, self.config, NOW)
        (fact,) = [m for m in self.orch.messages_to("first-mate", "fact") if m.body["fact"] == "issue.triggered"]
        self.assertEqual(("spike", 70, "to-spike"), (fact.body["detail"]["workflow"], fact.body["detail"]["issue"],
                                                      fact.body["detail"]["status"]))

    def test_c3_une_issue_remise_ready_garde_son_signal_avec_un_statut_ajoute_par_le_projet(self):
        self.host.set_field(PROJECT, 70, "Runwright Status", "ready")
        monitor.probe_issues(self.ports, self.config, NOW)
        (fact,) = [m for m in self.orch.messages_to("first-mate", "fact") if m.body["fact"] == "issue.triggered"]
        self.assertEqual("ready", fact.body["detail"]["status"])
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched (build|strict-quick)-70-")

    def test_c2_next_lance_le_workflow_du_statut_ajoute(self):
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched spike-70-\w+ \(spike: triggers to-spike\.\*, project\)")


class BrokenTriggersTest(BuildingCase):
    """Une table `[triggers]` fausse, ou un reste de `[launch.by_size]`, refuse ce qui lance et laisse le monitor continuer."""
    LEGACY = ('[launch.by_size]\nsmall = "quick"\n[launch.by_type]\nTask = "build"\n')
    REPLACED = ('[launch.by_type] and [launch.by_size] are replaced by [triggers] (machine): write '
                '"ready.Task" = "build", "ready.*.small" = "quick" in [triggers] and remove them')

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1, type="Task", fields=ready_fields(**{"Runwright Size": "small"}))
        self.run_of(9, "done", "shape-1")  # un run en base : le projet est connu

    def machine(self, text: str) -> None:
        (Path(os.environ["RUNWRIGHT_HOME"]) / "config.toml").write_text(text)

    def test_c4_launch_et_next_refusent_avec_le_message_et_les_cellules_a_ecrire(self):
        self.machine(self.LEGACY)
        with self.assertRaises(launching.LaunchRefused) as raised:
            launching.launch(self.ports, self.config, "quick", PROJECT, 1)
        self.assertEqual(self.REPLACED, str(raised.exception))
        with self.assertRaises(launching.LaunchRefused) as raised:
            self.next_lines()
        self.assertIn("[launch.by_type] and [launch.by_size] are replaced by [triggers]", str(raised.exception))
        self.assertEqual([], self.store.runs(PROJECT, live_only=True))

    def test_c1_une_cellule_sur_un_statut_interne_refuse_launch_et_next(self):
        self.machine('[triggers]\n"qualified.Opportunity" = "shape"\n')
        message = ('[triggers] "qualified.Opportunity" (machine): \'qualified\' is an internal status, set by the runs; '
                   "only director statuses trigger (proposed, ready, rework)")
        with self.assertRaises(launching.LaunchRefused) as raised:
            launching.launch(self.ports, self.config, "quick", PROJECT, 1)
        self.assertEqual(message, str(raised.exception))
        with self.assertRaises(launching.LaunchRefused) as raised:
            self.next_lines()
        self.assertEqual(message, str(raised.exception))

    def test_c4_un_workflow_inconnu_refuse_next_avant_d_en_choisir_un(self):
        self.machine('[triggers]\n"ready.Task.small" = "biuld"\n')
        with self.assertRaisesRegex(launching.LaunchRefused,
                                    r"unknown workflow 'biuld' in \[triggers\] \"ready.Task.small\" \(machine\)"):
            self.next_lines(1)

    def test_c5_next_sur_une_issue_dont_le_bloc_dit_improve_attend_en_disant_quoi_lancer(self):
        self.host.add_issue(PROJECT, 2, type="Task", body='```toml # runwright\nworkflow = "improve"\n```',
                            fields=ready_fields())
        (line,) = self.next_lines(2)
        self.assertRegex(line, r"^waiting: unknown workflow 'improve'; known workflows: .*; improve was removed, use build$")
        self.assertEqual([], self.store.runs(PROJECT, live_only=True))

    def test_c4_resume_refuse_aussi(self):
        run_id = launching.launch(self.ports, self.config, "build", PROJECT, 1)
        self.store.save_run({**self.store.load_run(run_id), "status": "parked", "node": "merge_gate"})
        self.machine('[triggers]\n"ready.Task.huge" = "build"\n')
        with self.assertRaisesRegex(launching.LaunchRefused, "unknown size 'huge'"):
            launching.resume(self.ports, self.config, run_id)
        with self.assertRaisesRegex(launching.LaunchRefused, "unknown size 'huge'"):
            launching.relaunch_parked(self.ports, self.config, run_id)
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_c4_la_sonde_d_un_projet_casse_dit_l_erreur_et_signale_l_autre(self):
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
    def test_issues_with_field_ne_rend_que_les_ouvertes_de_la_valeur(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright Status": "ready"})
        self.host.add_issue(PROJECT, 2, fields={"Runwright Status": "proposed"})
        self.host.add_issue(PROJECT, 3, fields={"Runwright Status": "ready"}, state="closed")
        self.host.add_issue(PROJECT, 4, labels=["Runwright Status:ready"])
        found = self.host.issues_with_field(PROJECT, "Runwright Status", "ready")
        self.assertEqual([i.number for i in found], [1, 4])


class PublieReadyTest(BuildingCase):
    def test_une_issue_publiee_ready_est_signalee_directement_au_monitor(self):
        from types import SimpleNamespace
        from runwright import actions
        state = SimpleNamespace(project=PROJECT, id="shape-1", issue=None, context={"drafts": [{"key": "a", "title": "A"}],
                                                                       "publish_as": "ready"})
        ctx = SimpleNamespace(state=state, ports=self.ports, config=self.config, repo={"name": "app", "path": "/x"})
        actions.publish_issues(ctx)
        self.run_of(9, "done", "shape-1")
        monitor.probe_issues(self.ports, self.config, NOW)
        (fait,) = [m for m in self.orch.messages_to("first-mate", "fact") if m.body["fact"] == "issue.triggered"]
        self.assertEqual(fait.body["detail"]["title"], "A")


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

    def test_recopie_les_anciens_champs_des_issues_ouvertes_et_fermees(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright status": "review", "Size": "S", "Mode": "assisted"})
        self.host.add_issue(PROJECT, 2, fields={"Runwright status": "ready", "Trust": "full"}, state="closed")
        building.migrate_fields(self.ports, {}, PROJECT)
        fields = {n: i.fields for (_, n), i in self.host.issues.items()}
        self.assertEqual((fields[1]["Runwright Status"], fields[1]["Runwright Size"], fields[1]["Runwright Trust"]),
                         ("to-approve", "small", "supervised"))
        self.assertEqual((fields[2]["Runwright Status"], fields[2]["Runwright Trust"]), ("ready", "full"))

    def test_le_bloc_donne_les_champs_vides_puis_les_perd(self):
        self.host.add_issue(PROJECT, 1, body='Words.\n\n```toml # runwright\nsize = "L"\nmode = "autopilot"\n'
                                             'repos = ["api"]\n```\n')
        self.host.add_issue(PROJECT, 2, body='```toml # runwright\nsize = "S"\n```', fields={"Size": "M"})
        building.migrate_fields(self.ports, {}, PROJECT)
        first, second = self.host.issues[(PROJECT, 1)], self.host.issues[(PROJECT, 2)]
        self.assertEqual((first.fields["Runwright Size"], first.fields["Runwright Trust"]), ("large", "full"))
        self.assertEqual(issue_block.read(first.body), {"repos": ["api"]})
        self.assertEqual(second.fields["Runwright Size"], "medium")
        self.assertNotIn("toml", second.body)

    def test_un_champ_deja_rempli_n_est_pas_ecrase(self):
        self.host.add_issue(PROJECT, 1, fields={"Runwright status": "ready", "Runwright Status": "proposed"})
        self.assertEqual(building.migrate_fields(self.ports, {}, PROJECT), ["Done."])

    def test_un_champ_qui_refuse_garde_la_valeur_dans_le_bloc(self):
        self.host.add_issue(PROJECT, 1, body='```toml # runwright\nsize = "S"\n```')
        self.host.set_field = mock.Mock(side_effect=RuntimeError("no option"))
        [line, _] = building.migrate_fields(self.ports, {}, PROJECT)
        self.assertIn("cannot set Runwright Size = small", line)
        self.assertEqual(issue_block.read(self.host.issues[(PROJECT, 1)].body), {"size": "S"})

    def test_refuse_quand_un_champ_renomme_n_existe_pas(self):
        self.host.add_issue(PROJECT, 1, body='```toml # runwright\nsize = "S"\n```')
        with self.assertRaisesRegex(launching.LaunchRefused, "missing issue field.*Weight"):
            building.migrate_fields(self.ports, {"fields": {"size": "Weight"}}, PROJECT)
        self.assertEqual(issue_block.read(self.host.issues[(PROJECT, 1)].body), {"size": "S"})

    def test_refuse_hors_du_quai(self):
        dock.sail(self.ports, {}, by="director")
        with self.assertRaisesRegex(launching.LaunchRefused, "dock the machine first"):
            building.migrate_fields(self.ports, {}, PROJECT)

    def test_refuse_tant_qu_un_run_est_vivant(self):
        self.store.save_run({"id": "r1", "workflow": "quick", "family": "building", "project": PROJECT, "issue": 1,
                             "node": "code", "status": "running"})
        with self.assertRaises(launching.LaunchRefused):
            building.migrate_fields(self.ports, {}, PROJECT, "Ballet status")

