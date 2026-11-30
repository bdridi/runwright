"""Tests du passage du shaping au building : `adze next` et la sonde `issue.unblocked`."""

import contextlib
import io
import unittest
from datetime import datetime, timezone

from adze import building, cli, monitor
from tests.test_launch import ORDERS, PROJECT, make_ports

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
CAPTAIN = f"captain:{PROJECT}:CAP-1"


class BuildingCase(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.host, self.orch, self.store = self.ports.code_host, self.ports.orchestrator, self.ports.store

    def shaped(self, published: dict, run_id="shape-1", status="done"):
        """Un run de shaping fini, qui a publié des issues (clé -> numéro)."""
        self.store.save_run({"id": run_id, "workflow": "shape", "family": "shaping", "project": PROJECT, "issue": None,
                             "mode": "autopilot", "node": "publish", "status": status,
                             "context": {"published": published}})

    def next_lines(self, *issues, caller="first-mate"):
        return building.start_next(self.ports, self.config, PROJECT, list(issues) or None, caller)


class NextTest(BuildingCase):
    def test_lance_les_issues_publiees_selon_leur_size(self):
        self.host.add_issue(PROJECT, 1, fields={"Size": "S"})
        self.host.add_issue(PROJECT, 2)
        self.shaped({"a": 1, "b": 2})
        first, second = self.next_lines()
        self.assertTrue(first.startswith("launched quick-1-") and first.endswith("(quick)"))
        self.assertTrue(second.startswith("launched build-2-") and second.endswith("(build)"))

    def test_ignore_les_issues_fermees_et_celles_qui_ont_deja_un_run(self):
        self.host.add_issue(PROJECT, 1, state="closed")
        self.host.add_issue(PROJECT, 2)
        self.host.add_issue(PROJECT, 3)
        self.shaped({"a": 1, "b": 2, "c": 3})
        self.next_lines(3)
        lines = self.next_lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("build-2-", lines[0])

    def test_une_issue_bloquee_attend_avec_la_raison(self):
        self.host.add_issue(PROJECT, 1)
        self.host.add_issue(PROJECT, 2, blocked_by=[1])
        self.shaped({"a": 1, "b": 2})
        _, second = self.next_lines()
        self.assertEqual(second, f"waiting: {PROJECT}#2 is blocked by the open issue #1")

    def test_la_capacite_refuse_et_l_issue_attend(self):
        for number in (1, 2, 3):
            self.host.add_issue(PROJECT, number)
        lines = self.next_lines(1, 2, 3)
        self.assertEqual([line.split()[0] for line in lines], ["launched", "launched", "waiting:"])
        self.assertIn("no free lane", lines[2])

    def test_les_issues_donnees_sont_lancees_meme_sans_run_publieur(self):
        self.host.add_issue(PROJECT, 5, fields={"Size": "S"})
        self.assertIn("(quick)", self.next_lines(5)[0])

    def test_en_mission_le_captain_ne_lance_que_son_milestone(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.add_issue(PROJECT, 1, milestone="CAP-1", fields={"Size": "S"})
        self.host.add_issue(PROJECT, 2, fields={"Size": "S"})
        from adze.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.shaped({"a": 1, "b": 2})
        lines = self.next_lines(caller=CAPTAIN)
        self.assertEqual(len(lines), 1)
        self.assertIn("quick-1-", lines[0])

    def test_en_mission_le_first_mate_n_a_pas_les_issues_du_milestone(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.add_issue(PROJECT, 1, milestone="CAP-1", fields={"Size": "S"})
        from adze.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertIn(f"belongs to {CAPTAIN}", self.next_lines(1)[0])

    def test_les_ordres_de_la_mission_limitent_les_workflows(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)  # n'autorise que quick
        self.host.add_issue(PROJECT, 1, milestone="CAP-1")  # Size M -> build
        from adze.launch import start_mission
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertIn("not allowed by the mission's orders", self.next_lines(1, caller=CAPTAIN)[0])

    def test_la_commande_affiche_une_ligne_par_issue(self):
        self.host.add_issue(PROJECT, 1, fields={"Size": "S"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["next", "--project", PROJECT, "--issue", "1"], wiring=lambda _: (self.ports, self.config))
        self.assertEqual(code, 0)
        self.assertRegex(out.getvalue(), r"^launched quick-1-\w+ \(quick\)\n$")


class UnblockedProbeTest(BuildingCase):
    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1)
        self.host.add_issue(PROJECT, 2, blocked_by=[1])
        self.shaped({"a": 1, "b": 2})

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
        from adze.launch import start_mission
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.issues[(PROJECT, 2)].milestone = "CAP-1"
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.probe()
        self.host.issues[(PROJECT, 1)].state = "closed"
        self.probe()
        self.assertEqual(len(self.orch.messages_to(CAPTAIN, "fact")), 1)

    def test_la_sonde_est_branchee_sur_le_tour_du_monitor(self):
        self.assertIn(monitor.probe_unblocked, monitor.PROBES)
