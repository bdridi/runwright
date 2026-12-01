"""Tests du monitor : réveil par lot, faits sur les runs vivants, dédoublonnage en base."""

import unittest
from datetime import datetime, timezone

from runwright import monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports

PROJECT = "acme/app"
NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
CONFIG = {"monitor": {"interval_seconds": 1}}


class FakeTerminals(FakeOrchestrator):
    """Le fake d'orchestrator, qui note les réveils et sait quels terminaux sont morts."""

    def __init__(self):
        super().__init__()
        self.wakes: list[tuple[str, str]] = []
        self.dead_terminals: set[str] = set()

    def send_to_terminal(self, terminal, text):
        self.wakes.append((terminal, text))

    def terminal_alive(self, terminal):
        return terminal not in self.dead_terminals


class MonitorTestCase(unittest.TestCase):
    def setUp(self):
        self.host, self.orch, self.store = FakeCodeHost(), FakeTerminals(), SqliteStore(":memory:")
        self.ports = Ports(self.host, self.orch, self.store, CONFIG)
        self.memory: dict = {}
        self.alive_pids: set[int] = set()

    def tick(self) -> list[str]:
        return monitor.tick(self.ports, CONFIG, NOW, self.memory, pid_alive=lambda pid: pid in self.alive_pids)

    def add_run(self, run_id="r1", issue=1, status="waiting", **extra) -> dict:
        state = {"id": run_id, "workflow": "build", "family": "building", "project": PROJECT, "issue": issue,
                 "mode": "autopilot", "node": "ci", "status": status, "context": {}, **extra}
        self.store.save_run(state)
        return state

    def facts_to(self, address: str) -> list[str]:
        return [m.body["fact"] for m in self.orch.messages_to(address, "fact")]


class BoiteOuvrable(FakeTerminals):
    """Le fake dont la boîte du first-mate refuse d'abord les envois, puis les accepte."""

    def __init__(self):
        super().__init__()
        self.closed = True

    def send(self, to, kind, body, sender):
        if self.closed and to == "first-mate":
            raise RuntimeError("unknown address 'first-mate'")
        return super().send(to, kind, body, sender)


class TestEscalationsNonLivrees(MonitorTestCase):
    def setUp(self):
        super().setUp()
        self.orch = BoiteOuvrable()
        self.ports = Ports(self.host, self.orch, self.store, CONFIG)
        self.add_run(status="escalated", node="ready")
        self.store.append("r1", "escalation", "ready", {"item": "acme/app#1", "run": "r1", "node": "ready",
                                                        "cause": "gate.ready", "to": "first-mate",
                                                        "undelivered": True, "error": "unknown address"})

    def test_relivre_une_fois_des_que_l_envoi_passe(self):
        self.assertEqual(self.tick(), [])  # boîte fermée : rien ne part, rien n'est perdu
        self.orch.closed = False
        self.assertIn("delivered the escalation of run:r1 to first-mate", self.tick()[0])
        self.assertEqual(self.orch.messages_to("first-mate", "escalation")[0].body["cause"], "gate.ready")
        self.assertNotIn("undelivered", self.orch.messages_to("first-mate", "escalation")[0].body)
        self.assertEqual(len(self.store.events("r1", "escalation_delivered")), 1)
        self.tick()
        self.assertEqual(len(self.orch.messages_to("first-mate", "escalation")), 1)

    def test_un_run_qui_n_est_plus_escalated_n_est_pas_relivre(self):
        self.add_run(status="running", node="ready")
        self.orch.closed = False
        self.assertEqual(self.tick(), [])


class TestReveil(MonitorTestCase):
    def setUp(self):
        super().setUp()
        self.store.save_agent("first-mate", "term-fm", "running")
        self.store.save_agent("captain:acme/app:M1", "term-c1", "running")
        self.store.save_agent("monitor", "term-mon", "running")

    def test_boite_vide_ne_reveille_personne(self):
        self.assertEqual(self.tick(), [])
        self.assertEqual(self.orch.wakes, [])

    def test_non_lu_reveille_l_agent_dans_son_terminal(self):
        self.orch.send("first-mate", "escalation", {"cause": "x"}, "run:r1")
        self.tick()
        self.assertEqual(self.orch.wakes, [("term-fm", monitor.WAKE_TEXT)])

    def test_le_monitor_ne_se_reveille_pas_lui_meme(self):
        self.orch.send("monitor", "fact", {}, "x")
        self.tick()
        self.assertEqual(self.orch.wakes, [])

    def test_le_meme_lot_ne_reveille_qu_une_fois(self):
        self.orch.send("captain:acme/app:M1", "escalation", {}, "run:r1")
        self.tick()
        self.tick()
        self.assertEqual(len(self.orch.wakes), 1)

    def test_un_nouveau_message_fait_un_nouveau_lot(self):
        self.orch.send("first-mate", "escalation", {}, "run:r1")
        self.tick()
        self.orch.send("first-mate", "escalation", {}, "run:r2")
        self.tick()
        self.assertEqual(len(self.orch.wakes), 2)

    def test_boite_lue_puis_nouveau_message_reveille_de_nouveau(self):
        message_id = self.orch.send("first-mate", "escalation", {}, "run:r1")
        self.tick()
        self.orch.ack("first-mate", message_id)
        self.tick()
        self.orch.send("first-mate", "escalation", {}, "run:r2")
        self.tick()
        self.assertEqual(len(self.orch.wakes), 2)

    def test_le_monitor_ne_consomme_pas_la_boite(self):
        self.orch.send("first-mate", "escalation", {}, "run:r1")
        self.tick()
        self.assertTrue(self.orch.has_unread("first-mate"))


class TestRunsMorts(MonitorTestCase):
    def test_processus_mort_envoie_run_dead_au_first_mate(self):
        self.add_run(pid=42)
        self.tick()
        self.assertEqual(self.facts_to("first-mate"), ["run.dead"])

    def test_processus_vivant_rien_a_signaler(self):
        self.add_run(pid=42)
        self.alive_pids.add(42)
        self.assertEqual(self.tick(), [])

    def test_terminal_mort_envoie_run_dead(self):
        self.add_run(terminal="term-r1")
        self.orch.dead_terminals.add("term-r1")
        self.tick()
        self.assertEqual(self.facts_to("first-mate"), ["run.dead"])

    def test_run_sans_processus_connu_n_est_pas_declare_mort(self):
        self.add_run()
        self.assertEqual(self.tick(), [])

    def test_run_mort_d_une_mission_va_au_captain(self):
        self.host.add_issue(PROJECT, 1, milestone="M1")
        self.store.save_mission({"id": "mi1", "project": PROJECT, "milestone": "M1", "status": "active"})
        self.add_run(pid=42)
        self.tick()
        self.assertEqual(self.facts_to(f"captain:{PROJECT}:M1"), ["run.dead"])

    def test_run_termine_n_est_pas_surveille(self):
        self.add_run(status="done", pid=42)
        self.assertEqual(self.tick(), [])

    def test_run_dead_n_est_envoye_qu_une_fois_meme_apres_redemarrage(self):
        self.add_run(pid=42)
        self.tick()
        self.memory = {}  # un monitor redémarré n'a plus de mémoire, la base suffit
        self.tick()
        self.assertEqual(self.facts_to("first-mate"), ["run.dead"])

    def test_un_run_relance_avec_un_autre_pid_peut_remourir(self):
        self.add_run(pid=42)
        self.tick()
        self.add_run(pid=43)
        self.tick()
        self.assertEqual(self.facts_to("first-mate"), ["run.dead", "run.dead"])


class TestPullRequest(MonitorTestCase):
    def setUp(self):
        super().setUp()
        self.pr = self.host.open_pull_request(PROJECT, "feat/1", "t", "b")
        self.add_run(context={"pr": self.pr.number})

    def test_ci_verte_envoie_ci_green_au_run(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.green"])

    def test_ci_rouge_envoie_ci_red_au_run(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.red"])

    def test_ci_en_cours_n_envoie_rien(self):
        self.host.set_ci(PROJECT, self.pr.number, "pending")
        self.assertEqual(self.tick(), [])

    def test_meme_etat_n_est_envoye_qu_une_fois(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.red"])

    def test_dedoublonnage_survit_a_un_redemarrage(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self.memory = {}
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.green"])

    def test_rouge_relance_puis_rouge_envoie_deux_fois(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.host.set_ci(PROJECT, self.pr.number, "pending")
        self.tick()
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.red", "ci.red"])

    def test_rouge_puis_vert_envoie_les_deux(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.red", "ci.green"])

    def test_pr_mergee_envoie_pr_merged(self):
        self.host.merge(PROJECT, self.pr.number)
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["pr.merged"])

    def test_pr_fermee_envoie_pr_closed(self):
        self.pr.state = "closed"
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["pr.closed"])

    def test_run_qui_n_attend_pas_n_est_pas_interroge(self):
        self.add_run(status="running", context={"pr": self.pr.number})
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.assertEqual(self.tick(), [])

    def test_le_fait_porte_le_sujet_et_le_detail(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        body = self.orch.messages_to("run:r1")[0].body
        self.assertEqual(body["subject"], f"pr:{self.pr.number}")
        self.assertEqual(body["detail"]["project"], PROJECT)

    def test_le_monitor_n_agit_pas_sur_la_pr(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.assertEqual([c for c in self.host.calls if c[0] in ("merge", "rerun_ci")], [])


class TestSondesEtBoucle(MonitorTestCase):
    def test_une_sonde_est_appelee_et_son_rapport_rendu(self):
        seen = []
        probe = lambda ports, config, now: seen.append(now) or ["probe ran"]
        done = monitor.tick(self.ports, CONFIG, NOW, self.memory, probes=[probe])
        self.assertEqual((done, seen), (["probe ran"], [NOW]))

    def test_la_boucle_s_enregistre_comme_agent_et_tourne(self):
        tours = []
        monitor.main(self.ports, CONFIG, sleep=tours.append, keep_going=lambda: len(tours) < 2)
        self.assertEqual(tours, [1, 1])
        self.assertEqual([a["name"] for a in self.store.agents()], ["monitor"])

    def test_un_run_en_panne_n_arrete_pas_les_autres(self):
        self.add_run("r1", issue=1, context={"pr": 99})  # PR inconnue du fake : lève
        self.add_run("r2", issue=2, pid=42)
        done = self.tick()
        self.assertTrue(any(line.startswith("error on run:r1") for line in done))
        self.assertEqual(self.facts_to("first-mate"), ["run.dead"])


if __name__ == "__main__":
    unittest.main()
