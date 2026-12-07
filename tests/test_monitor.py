"""Tests du monitor : réveil par lot, faits sur les runs vivants, dédoublonnage en base."""

import os
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timezone

from runwright import monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports
from runwright.ports.code_host import ReviewComment
from tests.test_building import BuildingCase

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
        home = tempfile.TemporaryDirectory()  # chaque test a son quai
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        doctor_off = mock.patch("runwright.doctor_report.is_due", return_value=False)  # le doctor sonderait la machine
        doctor_off.start()
        self.addCleanup(doctor_off.stop)
        self.host, self.orch, self.store = FakeCodeHost(), FakeTerminals(), SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.ports = Ports(self.host, self.orch, self.store, CONFIG)
        self.memory: dict = {}
        self.alive_pids: set[int] = set()
        monitor._MILESTONES.clear()  # le cache des lectures de milestone dure le temps du processus
        self.addCleanup(monitor._MILESTONES.clear)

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


class TestGateMerge(MonitorTestCase):
    """Le gate `merge` attend le director : merger la PR sur GitHub, c'est son oui."""

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1, "Fix it")
        self.pr = self.host.open_pull_request(PROJECT, "runwright/1-fix-it", "t", "b")
        self.add_run(status="escalated", node="merge_gate", passes={"merge_gate": 1},
                     waiting={"units": [], "escalation": {"cause": "gate.merge"}},
                     context={"repos": {"app": {"pr": self.pr.number}}})

    def remedies(self):
        return [m.body for m in self.orch.messages_to("run:r1", "remedy")]

    def test_tant_que_la_pr_est_ouverte_rien_n_est_approuve(self):
        self.tick()
        self.assertEqual(self.remedies(), [])

    def test_la_pr_mergee_par_le_director_approuve_le_gate_une_seule_fois(self):
        self.host.merge(PROJECT, self.pr.number)
        self.tick()
        self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "approve"}])

    def status(self):
        return self.host.issues[(PROJECT, 1)].fields.get("Runwright Status")

    def place(self, cause, **more):
        escalation = {"cause": cause} if cause else None
        self.add_run(status="escalated" if cause else "running", node="merge_gate", passes={"merge_gate": 1},
                     waiting={"units": [], "escalation": escalation}, **more)

    def test_un_gate_qui_attend_passe_l_issue_en_to_approve_une_seule_fois(self):
        for cause in ("gate.plan", "gate.merge"):
            self.place(cause)
            self.tick()
            self.assertEqual(self.status(), "to-approve")
        self.host.set_field(PROJECT, 1, "Runwright Status", "other")
        self.tick()
        self.assertEqual(self.status(), "other")

    def test_une_escalade_bloque_l_issue_puis_running_revient(self):
        self.place("worker.dead")
        self.tick()
        self.assertEqual(self.status(), "blocked")
        self.place(None)
        self.tick()
        self.assertEqual(self.status(), "running")

    def test_approved_pose_par_le_director_approuve_le_gate_une_seule_fois(self):
        self.place("gate.plan")
        self.tick()
        self.host.set_field(PROJECT, 1, "Runwright Status", "approved")
        self.tick()
        self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "approve"}])
        self.assertEqual(self.status(), "running")

    def test_un_run_de_shaping_ne_touche_pas_au_statut(self):
        self.place("gate.ready", family="shaping")
        self.tick()
        self.assertIsNone(self.status())

    def test_un_autre_gate_n_est_pas_concerne(self):
        self.add_run(status="escalated", waiting={"units": [], "escalation": {"cause": "gate.plan"}},
                     context={"repos": {"app": {"pr": self.pr.number}}})
        self.host.merge(PROJECT, self.pr.number)
        self.tick()
        self.assertEqual(self.remedies(), [])

    def test_une_review_request_changes_envoie_un_revise_avec_ses_commentaires(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x",
                             comments=[ReviewComment("runwright/a.py", 12, "too long")])
        done = self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "revise", "instruction": (
            f"The director requested changes on pull request {PROJECT}#{self.pr.number} (review 31):\n"
            "Rename x\nInline comments:\n- runwright/a.py:12: too long")}])
        self.assertEqual(self.orch.messages_to("run:r1", "remedy")[0].sender, "monitor")
        self.assertIn("revised the merge gate of run:r1: the director requested changes (review 31)", done)
        key = f"review.handled:r1:{PROJECT}:{self.pr.number}:31"
        self.assertEqual([e["data"]["fact"] for e in self.store.events("r1", "fact") if e["data"]["key"] == key],
                         ["review.handled"])

    def test_une_review_traitee_ne_repart_pas_meme_apres_un_redemarrage(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x")
        self.tick()
        self.assertEqual(self.tick(), [])
        self.memory = {}  # un monitor redémarré n'a plus que la base
        self.assertEqual(self.tick(), [])
        self.assertEqual(len(self.remedies()), 1)

    def test_un_revise_en_commentaire_de_l_auteur_de_la_pr_compte_sans_son_prefixe(self):
        self.host.add_review(PROJECT, self.pr.number, 32, "/revise use the store", state="COMMENTED",
                             author_is_pr_author=True)
        self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "revise", "instruction": (
            f"The director requested changes on pull request {PROJECT}#{self.pr.number} (review 32):\n"
            "use the store")}])

    def test_les_autres_commentaires_et_reviews_ne_declenchent_rien(self):
        self.host.comment(PROJECT, self.pr.number, "/revise a plain comment")
        number = self.pr.number
        self.host.add_review(PROJECT, number, 1, "great", state="APPROVED", author_is_pr_author=True)
        self.host.add_review(PROJECT, number, 2, "a thought", state="COMMENTED", author_is_pr_author=True)
        self.host.add_review(PROJECT, number, 3, "/revise not the author", state="COMMENTED")
        self.assertEqual(self.tick(), ["marked acme/app#1 'to-approve'"])
        self.assertEqual(self.remedies(), [])

    def test_hors_du_gate_merge_la_review_attend_puis_declenche_une_fois(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x")
        context = {"repos": {"app": {"pr": self.pr.number}}}
        elsewhere = [{"node": "code", "status": "running", "waiting": None},
                     {"node": "validate", "status": "waiting", "waiting": {"units": [], "escalation": None}},
                     {"node": "plan_gate", "status": "escalated",
                      "waiting": {"units": [], "escalation": {"cause": "gate.plan"}}}]
        for place in elsewhere:
            self.add_run(context=context, **place)
            self.tick()
        self.assertEqual(self.remedies(), [])
        self.assertEqual([e for e in self.store.events("r1", "fact")
                          if e["data"]["key"].startswith("review.handled:")], [])
        self.add_run(status="escalated", node="merge_gate", context=context,
                     waiting={"units": [], "escalation": {"cause": "gate.merge"}})
        self.tick()
        self.tick()
        self.assertEqual([r["remedy"] for r in self.remedies()], ["revise"])

    def test_les_reviews_d_un_meme_tour_font_un_seul_revise_les_plus_anciennes_d_abord(self):
        other = self.host.open_pull_request("acme/web", "runwright/1-fix-it", "t", "b")
        self.add_run(status="escalated", node="merge_gate", waiting={"units": [], "escalation": {"cause": "gate.merge"}},
                     context={"repos": {"app": {"pr": self.pr.number},
                                        "web": {"pr": other.number, "project": "acme/web"}}})
        self.host.add_review("acme/web", other.number, 41, "First")
        self.host.add_review(PROJECT, self.pr.number, 42, "Second")
        done = self.tick()
        self.assertEqual([r["instruction"] for r in self.remedies()], [
            f"The director requested changes on pull request acme/web#{other.number} (review 41):\nFirst\n\n"
            f"The director requested changes on pull request {PROJECT}#{self.pr.number} (review 42):\nSecond"])
        self.assertIn("revised the merge gate of run:r1: the director requested changes (review 41, 42)", done)
        self.assertEqual(self.tick(), [])

    def test_le_merge_l_emporte_sur_une_review(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x")
        self.host.merge(PROJECT, self.pr.number)
        self.tick()
        self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "approve"}])


class TestRecidive(MonitorTestCase):
    """Une escalade qui porte la signature d'un défaut de Runwright fermé : `defect.recurred` au first-mate."""

    HOME = "bdridi/runwright"

    def setUp(self):
        super().setUp()
        monitor._DEFECTS.update(read_at=None, known={}, last_event=0)
        self.addCleanup(monitor._DEFECTS.update, read_at=None, known={}, last_event=0)
        self.config = {**CONFIG, "defects": {"home": self.HOME, "recheck_minutes": 60}}
        self.host.add_issue(self.HOME, 900, "repos unknown", state="closed", labels=["runwright:defect"],
                            body='```toml # runwright\nsignature = "repos.unknown@build.code"\n```')

    def escalate(self, run_id="r1", cause="repos.unknown", version="9.9.9"):
        self.add_run(run_id, status="escalated", node="code")
        self.store.append(run_id, "run_started", None, {"version": version})
        self.store.append(run_id, "escalation", "code", {"cause": cause})

    def probe(self):
        return monitor.probe_defects(self.ports, self.config, NOW)

    def test_la_meme_signature_apres_le_correctif_previent_le_first_mate_une_fois(self):
        self.escalate()
        self.probe()
        self.probe()
        [fact] = self.orch.messages_to("first-mate", "fact")
        self.assertEqual((fact.body["fact"], fact.body["detail"]["issue"]), ("defect.recurred", 900))

    def test_une_autre_cause_ne_dit_rien(self):
        self.escalate(cause="gate.merge")
        self.probe()
        self.assertEqual(self.facts_to("first-mate"), [])

    def test_vu_sur_une_version_d_avant_le_correctif_ce_n_est_pas_une_recidive(self):
        self.escalate(version="0.0.1")
        with mock.patch.object(monitor, "release_notes", return_value="## 0.0.2\n\n- fix (#900)\n"):
            self.probe()
        self.assertEqual(self.facts_to("first-mate"), [])

    def test_un_action_error_ne_recidive_que_sur_le_meme_message(self):
        self.host.add_issue(self.HOME, 901, "merge refused", state="closed", labels=["runwright:defect"],
                            body='```toml # runwright\nsignature = "action.error:merge-graphql-base-branch-was-modified'
                                 '@build.code"\n```')
        self.add_run("r1", status="escalated", node="code")
        self.store.append("r1", "run_started", None, {"version": "9.9.9"})
        for message in ("merge: fatal: could not read from /tmp/a", "merge: GraphQL: Base branch was modified. Review."):
            self.store.append("r1", "escalation", "code", {"cause": "action.error", "context": message})
            self.probe()
        [fact] = self.orch.messages_to("first-mate", "fact")
        self.assertEqual(901, fact.body["detail"]["issue"])

    def test_les_signatures_ne_sont_relues_qu_a_l_intervalle(self):
        self.probe()
        self.probe()
        self.assertEqual(1, len([c for c in self.host.calls if c[0] == "issues_with_label"]))


class TestIssuesDuMilestone(MonitorTestCase):
    MISSION = f"{PROJECT}:M1"

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 49, "A", milestone="M1")
        recorded = [{"number": 49, "title": "A", "state": "open", "blocked_by": []}]
        self.store.save_mission({"id": self.MISSION, "project": PROJECT, "milestone": "M1", "status": "active",
                                 "captain": f"captain:{self.MISSION}", "orders": {}, "issues": recorded})

    def probe(self):
        return monitor.probe_milestones(self.ports, CONFIG, NOW)

    def numbers(self):
        return [issue["number"] for issue in self.store.mission(self.MISSION)["issues"]]

    def test_une_issue_ajoutee_au_milestone_est_notee_une_fois(self):
        self.host.add_issue(PROJECT, 61, "Late", milestone="M1")
        self.assertIn(f"milestone {self.MISSION}: 2 issues", self.tick())
        self.assertEqual(self.numbers(), [49, 61])
        with mock.patch.object(self.store, "save_mission") as save:
            self.assertEqual(self.probe(), [])
        save.assert_not_called()

    def test_une_erreur_de_github_garde_la_liste_et_laisse_passer_les_autres_sondes(self):
        after = lambda ports, config, now: ["next probe ran"]
        with mock.patch.object(self.host, "milestone_issues", side_effect=RuntimeError("down")):
            done = monitor.run_probes(self.ports, CONFIG, NOW, [monitor.probe_milestones, after])
        self.assertEqual(done, [f"error on {self.MISSION}: down", "next probe ran"])
        self.assertEqual(self.numbers(), [49])

    def test_une_mission_modifiee_pendant_la_lecture_de_github_ne_perd_que_son_ancienne_liste(self):
        self.host.add_issue(PROJECT, 61, "Late", milestone="M1")
        read = self.host.milestone_issues

        def close_while_reading(project, title):
            self.store.save_mission({**self.store.mission(self.MISSION), "status": "closed", "report": "done",
                                     "orders": {"budget_usd": 5}})
            return read(project, title)

        with mock.patch.object(self.host, "milestone_issues", side_effect=close_while_reading):
            self.assertEqual(self.probe(), [f"milestone {self.MISSION}: 2 issues"])
        mission = self.store.mission(self.MISSION)
        self.assertEqual((mission["status"], mission["report"], mission["orders"]),
                         ("closed", "done", {"budget_usd": 5}))
        self.assertEqual(self.numbers(), [49, 61])

    def test_une_mission_close_n_est_pas_relue(self):
        self.store.save_mission({**self.store.mission(self.MISSION), "status": "closed"})
        self.host.add_issue(PROJECT, 61, "Late", milestone="M1")
        self.assertEqual(self.probe(), [])
        self.assertEqual(self.numbers(), [49])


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


class TestQualifySansCouloir(BuildingCase):
    """Un `qualify` qu'aucun couloir de shaping n'attend n'est pas signalé ; il l'est à nouveau quand un shaping finit."""

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1, "Dark mode", type="Opportunity")
        self.host.set_field(PROJECT, 1, "Runwright Status", "proposed")
        for number in (1, 2):
            self.shaping(number, "running")

    def shaping(self, number, status):
        self.store.save_run({"id": f"shape-{number}", "workflow": "shape", "family": "shaping", "project": PROJECT,
                             "node": "frame", "status": status, "context": {}})

    def probe(self):
        return monitor.probe_issues(self.ports, self.config, datetime(2026, 12, 1, tzinfo=timezone.utc))

    def test_couloirs_pleins_rien_n_est_envoye_ni_note(self):
        self.assertEqual(self.probe(), [])
        self.assertEqual(self.store.events(kind="fact"), [])

    def test_un_couloir_libre_signale_une_fois_puis_de_nouveau_quand_un_autre_shaping_finit(self):
        self.shaping(1, "done")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.assertEqual(self.probe(), [])
        self.shaping(3, "running")  # le lancement signalé a été refusé : les couloirs sont repris
        self.assertEqual(self.probe(), [])
        self.shaping(2, "done")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.assertEqual(self.probe(), [])


if __name__ == "__main__":
    unittest.main()


class BoiteClotureeFencee(FakeTerminals):
    """Le fake dont la boîte du captain clos refuse toute lecture, comme Orca une fois son Run sans coordinateur."""

    FENCED = "captain:acme/app:M0"

    def has_unread(self, address):
        if address == self.FENCED:
            raise RuntimeError("orca orchestration check --terminal failed: error: consumer_fenced: This caller "
                               "does not coordinate Run run_729235f374ae, which has no coordinator now.")
        return super().has_unread(address)


class TestBoiteOrphelineDUnCaptainClos(MonitorTestCase):
    """Issue #74 : la boîte orpheline d'un captain clos fait échouer chaque tour du monitor."""

    def setUp(self):
        super().setUp()
        self.orch = BoiteClotureeFencee()
        self.ports = Ports(self.host, self.orch, self.store, CONFIG)
        self.store.save_agent("first-mate", "term-fm", "running")
        self.store.save_agent(BoiteClotureeFencee.FENCED, "term-c0", "closed")  # ligne laissée par un `mission close` d'avant #97
        self.orch.send("first-mate", "escalation", {"cause": "x"}, "run:r1")

    def test_un_captain_clos_n_est_pas_juge_et_le_tour_va_au_bout(self):
        seen = []
        probe = lambda ports, config, now: seen.append(now) or ["probe ran"]
        done = monitor.tick(self.ports, CONFIG, NOW, self.memory, probes=[probe])
        self.assertEqual(self.orch.wakes, [("term-fm", monitor.WAKE_TEXT)])
        self.assertEqual(seen, [NOW])
        self.assertIn("probe ran", done)

    def test_une_boite_en_panne_n_arrete_ni_les_autres_boites_ni_les_sondes(self):
        self.store.save_agent(BoiteClotureeFencee.FENCED, "term-c0", "running")  # même un captain inscrit vivant
        seen = []
        probe = lambda ports, config, now: seen.append(now) or ["probe ran"]
        done = monitor.tick(self.ports, CONFIG, NOW, self.memory, probes=[probe])
        self.assertEqual(self.orch.wakes, [("term-fm", monitor.WAKE_TEXT)])
        self.assertEqual(seen, [NOW])
        self.assertTrue(any(line.startswith(f"error on {BoiteClotureeFencee.FENCED}") for line in done))

    def test_une_etape_en_panne_n_arrete_pas_les_suivantes(self):
        def runs_illisibles(*args, **kwargs):
            raise RuntimeError("database is locked")
        self.store.runs = runs_illisibles  # la relivraison et la surveillance lisent les runs
        probe = lambda ports, config, now: ["probe ran"]
        done = monitor.tick(self.ports, CONFIG, NOW, self.memory, probes=[probe])
        self.assertIn("error in redeliver: database is locked", done)
        self.assertIn("error in watch: database is locked", done)
        self.assertIn("probe ran", done)
