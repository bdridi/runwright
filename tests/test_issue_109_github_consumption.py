"""Tests de #109 : la consommation GitHub du monitor (une liste par projet et par tour, milestones, cadence, limite)."""

import contextlib
import io
import json
import os
import unittest
import shutil
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from runwright import actions, monitor, publish, workspace
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.adapters.github import GitHub, GitHubError
from runwright.engine import ActionResult, Ports
from runwright.launch import launch, start_mission
from runwright.ports.code_host import RateLimited
from runwright.round_cache import RoundCache
from tests.test_building import BuildingCase
from tests.test_github_adapter import ISSUE_NODE, FakeRunner, graphql
from tests.test_engine import EngineCase, node, workflow
from tests.test_launch import ORDERS, PROJECT, make_ports
from tests.test_monitor import CONFIG, MonitorTestCase

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def reads(host, name):
    return [call for call in host.calls if call[0] == name]


class RoundCacheTest(BuildingCase):
    """C1 : une liste d'issues ouvertes par projet et par tour, partagée par les sondes."""

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1)
        self.run_of(9, "done", "shape-1")  # un run en base : le projet est connu

    def other_dir(self) -> str:
        """Un projet inscrit sur une machine isolée : son dossier porte sa config."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "other").mkdir()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(root / "home")})
        patcher.start()
        self.addCleanup(patcher.stop)
        return str(root / "other")

    def tick(self, probes):
        return monitor.tick(self.ports, self.config, NOW, {}, pid_alive=lambda pid: True, probes=probes)

    def test_une_liste_par_projet_pour_les_deux_sondes_d_un_tour(self):
        self.host.add_issue("acme/other", 5)
        self.ready(1)
        config = {**self.config, "projects": {"other": {"project": "acme/other", "path": self.other_dir()}}}
        monitor.tick(self.ports, config, NOW, {}, probes=[monitor.probe_issues, monitor.probe_opportunities])
        self.assertEqual(sorted(reads(self.host, "open_issues")),
                         [("open_issues", PROJECT), ("open_issues", "acme/other")])
        self.assertEqual(reads(self.host, "issues_with_field"), [])

    def test_une_issue_ready_et_son_bloqueur_ouvert_ne_coutent_aucune_lecture_dans_une_mission(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.add_issue(PROJECT, 2, milestone="CAP-1")
        self.host.issues[(PROJECT, 1)].milestone = "CAP-1"
        self.host.issues[(PROJECT, 1)].blocked_by = [2]
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.ready(1)
        self.host.calls.clear()
        self.tick([monitor.probe_issues])
        self.assertEqual(reads(self.host, "get_issue"), [])
        self.assertEqual(len(self.facts_to_captain()), 1)

    def test_un_bloqueur_ferme_est_lu_une_fois_par_tour(self):
        self.host.add_issue(PROJECT, 2, state="closed")
        self.host.issues[(PROJECT, 1)].blocked_by = [2]
        self.ready(1)
        self.host.calls.clear()
        self.tick([monitor.probe_issues, monitor.probe_unblocked])
        self.assertEqual(reads(self.host, "get_issue"), [("get_issue", PROJECT, 2)])

    def test_les_ecritures_passent_au_code_host(self):
        RoundCache(self.host).set_field(PROJECT, 1, "Runwright Status", "ready")
        self.assertEqual(reads(self.host, "set_field"), [("set_field", PROJECT, 1, "Runwright Status", "ready")])

    def facts_to_captain(self):
        return self.ports.orchestrator.messages_to(f"captain:{PROJECT}:CAP-1", "fact")


class OpenIssuesAdapterTest(unittest.TestCase):
    def test_open_issues_lit_toutes_les_pages(self):
        other = {**ISSUE_NODE, "number": 8}
        first = {"repository": {"issues": {"pageInfo": {"hasNextPage": True, "endCursor": "C1"},
                                           "nodes": [ISSUE_NODE]}}}
        second = {"repository": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                            "nodes": [other]}}}
        runner = FakeRunner(("after=C1", graphql(second)), ("states: OPEN", graphql(first)))
        found = GitHub(runner).open_issues("o/r")
        self.assertEqual([issue.number for issue in found], [7, 8])
        self.assertEqual(len(runner.calls), 2)


class AlreadySentBeforeOwnerTest(BuildingCase):
    """C3 : un fait déjà envoyé ne coûte aucune lecture GitHub (le propriétaire de l'issue)."""

    def setUp(self):
        super().setUp()
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.host.add_issue(PROJECT, 1, milestone="CAP-1")
        self.store.save_mission({"id": "mi1", "project": PROJECT, "milestone": "CAP-1", "status": "active",
                                 "captain": f"captain:{PROJECT}:CAP-1"})
        self.run_of(9, "done", "shape-1")  # un run en base : le projet est connu

    def test_une_issue_ready_deja_signalee_ne_lit_pas_son_proprietaire(self):
        self.ready(1)
        self.assertEqual(len(monitor.probe_issues(self.ports, self.config, NOW)), 1)
        self.host.calls.clear()
        monitor.probe_issues(self.ports, self.config, NOW)
        self.assertEqual(reads(self.host, "get_issue"), [])

    def test_une_opportunity_deja_signalee_ne_lit_pas_son_proprietaire(self):
        self.host.add_issue(PROJECT, 2, type="Opportunity", milestone="CAP-1")
        self.host.set_field(PROJECT, 2, "Runwright Status", "proposed")
        monitor.probe_opportunities(self.ports, self.config, NOW)
        self.host.calls.clear()
        monitor.probe_opportunities(self.ports, self.config, NOW)
        self.assertEqual(reads(self.host, "get_issue"), [])

    def test_un_run_mort_deja_signale_ne_lit_pas_son_proprietaire(self):
        self.store.save_run({"id": "r1", "workflow": "build", "family": "building", "project": PROJECT, "issue": 1,
                             "mode": "autopilot", "node": "ci", "status": "waiting", "context": {}, "pid": 42})
        tick = lambda: monitor.tick(self.ports, self.config, NOW, {}, pid_alive=lambda pid: False, probes=[])
        self.assertIn("sent run.dead to captain:acme/app:CAP-1", tick())
        self.host.calls.clear()
        tick()
        self.assertEqual(reads(self.host, "get_issue"), [])


class SlimMilestoneTest(unittest.TestCase):
    """C2 : la requête du milestone ne lit que numéro, titre, état, url et bloqueurs."""

    def test_l_adapter_lit_un_noeud_sans_labels_ni_champs(self):
        node = {"number": 7, "title": "FEAT-001", "state": "OPEN", "url": "u", "blockedBy": {"nodes": [{"number": 3}]}}
        data = {"repository": {"milestones": {"nodes": [{"title": "M1", "issues": {"nodes": [node]}}]}}}
        runner = FakeRunner(("milestones(", graphql(data)))
        (issue,) = GitHub(runner).milestone_issues("o/r", "M1")
        self.assertEqual((issue.number, issue.state, issue.blocked_by, issue.labels, issue.fields),
                         (7, "open", [3], [], {}))
        query = " ".join(runner.calls[0][0])
        self.assertIn("milestones(first: 5", query)
        self.assertNotIn("issueFieldValues", query)
        self.assertNotIn("body", query)


class MilestoneIntervalTest(BuildingCase):
    MISSION = f"{PROJECT}:CAP-1"

    def setUp(self):
        super().setUp()
        monitor._MILESTONES.clear()
        self.addCleanup(monitor._MILESTONES.clear)
        self.host.add_issue(PROJECT, 49, "A", milestone="CAP-1")
        self.store.save_mission({"id": self.MISSION, "project": PROJECT, "milestone": "CAP-1", "status": "active",
                                 "captain": f"captain:{self.MISSION}", "orders": {}, "issues": []})

    def probe(self, seconds):
        return monitor.probe_milestones(self.ports, self.config, NOW + timedelta(seconds=seconds))

    def test_le_milestone_est_relu_toutes_les_300_secondes(self):
        with mock.patch.object(self.host, "milestone_issues", wraps=self.host.milestone_issues) as read:
            self.probe(0)
            self.probe(60)
            self.assertEqual(read.call_count, 1)
            self.probe(300)
            self.assertEqual(read.call_count, 2)

    def test_l_intervalle_se_regle_dans_monitor(self):
        config = {**self.config, "monitor": {"milestone_interval_seconds": 30}}
        with mock.patch.object(self.host, "milestone_issues", wraps=self.host.milestone_issues) as read:
            monitor.probe_milestones(self.ports, config, NOW)
            monitor.probe_milestones(self.ports, config, NOW + timedelta(seconds=30))
        self.assertEqual(read.call_count, 2)


class GithubCadenceTest(MonitorTestCase):
    """C4 : les boîtes et les morts à chaque tour, GitHub toutes les `github_interval_seconds`."""

    def test_un_tour_sans_github_signale_une_mort_et_ne_lit_ni_pr_ni_ci_ni_file(self):
        self.add_run("dead", pid=42)
        self.add_run("waiting", pid=43, context={"pr": 5})
        self.alive_pids.add(43)
        seen = []
        probe = lambda ports, config, now: seen.append(now) or ["probe ran"]
        with mock.patch.object(self.host, "pull_request") as pull, mock.patch.object(self.host, "ci_status") as ci:
            done = monitor.tick(self.ports, CONFIG, NOW, self.memory, pid_alive=lambda pid: pid in self.alive_pids,
                                probes=[probe, monitor.probe_issues], github=False)
        self.assertIn("sent run.dead to first-mate", done)
        self.assertIn("probe ran", done)
        pull.assert_not_called()
        ci.assert_not_called()
        self.assertEqual(reads(self.host, "issues_with_field") + reads(self.host, "open_issues"), [])

    def test_un_tour_github_lit_la_pr_et_la_file(self):
        self.add_run("waiting", pid=43, context={"pr": 5})
        self.alive_pids.add(43)
        with mock.patch.object(self.host, "pull_request") as pull, mock.patch.object(self.host, "ci_status") as ci:
            monitor.tick(self.ports, CONFIG, NOW, self.memory, pid_alive=lambda pid: True,
                         probes=[monitor.probe_issues])
        pull.assert_called()
        self.assertEqual(len(reads(self.host, "open_issues")), 1)

    def test_la_boucle_lit_github_aux_tours_1_et_5_et_reveille_a_chaque_tour(self):
        self.add_run("old", status="done")  # un run en base : le projet est connu
        self.store.save_agent("first-mate", "term-fm", "running")
        loops, start = [], datetime(2026, 12, 1, tzinfo=timezone.utc)
        clock = lambda: start + timedelta(seconds=30 * len(loops))

        def sleep(seconds):
            loops.append(seconds)
            if len(loops) == 1:
                self.orch.send("first-mate", "fact", {"fact": "x"}, "monitor")  # du courrier après le tour 1

        woken = []
        wake = mock.patch.object(self.orch, "send_to_terminal", side_effect=lambda t, text: woken.append(len(loops)))
        with wake, contextlib.redirect_stdout(io.StringIO()):
            monitor.main(self.ports, CONFIG, sleep=sleep, keep_going=lambda: len(loops) < 5, clock=clock)
        self.assertEqual(len(reads(self.host, "open_issues")), 2)  # les tours 1 et 5
        self.assertEqual(woken, [1])  # réveillé au tour 2, sans attendre GitHub


def exhausted(graphql_reset, core_reset=0, core_remaining=4000):
    resources = {"core": {"limit": 5000, "remaining": core_remaining, "reset": core_reset},
                 "graphql": {"limit": 5000, "remaining": 0, "reset": graphql_reset}}
    return json.dumps({"resources": resources})


class RateLimitAdapterTest(unittest.TestCase):
    """C5 : l'adapter connaît la fin de la limite, et ne lance plus `gh` tant qu'elle dure."""
    LIMIT = GitHubError("gh: API rate limit already exceeded for user ID 1.")

    def setUp(self):
        self.now = 1_000.0
        self.issue = graphql({"repository": {"issue": ISSUE_NODE}})

    def github(self, *responses):
        self.runner = FakeRunner(*responses)
        return GitHub(self.runner, clock=lambda: self.now)

    def test_une_limite_leve_rate_limited_avec_la_fin_du_graphql_epuise(self):
        github = self.github(("api rate_limit", exhausted(graphql_reset=1_500)), ("graphql", self.LIMIT))
        with self.assertRaises(RateLimited) as caught:
            github.get_issue("o/r", 7)
        self.assertEqual(caught.exception.until, 1_500)
        self.assertIn("GitHub rate limit exceeded until 00:25:00 UTC (gh: API rate limit already exceeded",
                      str(caught.exception))

    def test_avant_la_fin_aucun_appel_ne_part_apres_elle_gh_est_rappele(self):
        github = self.github(("api rate_limit", exhausted(graphql_reset=1_500)), ("graphql", self.LIMIT))
        with self.assertRaises(RateLimited):
            github.get_issue("o/r", 7)
        calls = len(self.runner.calls)
        self.now = 1_499
        with self.assertRaises(RateLimited) as caught:
            github.get_issue("o/r", 7)
        self.assertEqual((len(self.runner.calls), caught.exception.until), (calls, 1_500))
        self.now = 1_500
        self.runner.responses.insert(0, ("graphql", self.issue))
        self.assertEqual(github.get_issue("o/r", 7).number, 7)
        self.assertEqual(len(self.runner.calls), calls + 1)

    def test_rate_limited_until_est_none_avant_la_fin_pendant_puis_none(self):
        github = self.github(("api rate_limit", exhausted(graphql_reset=1_500)), ("graphql", self.LIMIT))
        self.assertIsNone(github.rate_limited_until())
        with self.assertRaises(RateLimited):
            github.get_issue("o/r", 7)
        self.assertEqual(github.rate_limited_until(), 1_500)
        self.now = 1_500
        self.assertIsNone(github.rate_limited_until())

    def test_une_erreur_graphql_de_limite_est_classee_aussi(self):
        errors = json.dumps({"errors": [{"type": "RATE_LIMIT", "message": "API rate limit exceeded for user ID 1"}]})
        github = self.github(("api rate_limit", exhausted(graphql_reset=1_700)), ("graphql", errors))
        with self.assertRaises(RateLimited) as caught:
            github.get_issue("o/r", 7)
        self.assertEqual(caught.exception.until, 1_700)

    def test_une_limite_secondaire_sans_ressource_epuisee_attend_60_secondes(self):
        healthy = json.dumps({"resources": {"core": {"remaining": 4000, "reset": 9_999}}})
        github = self.github(("api rate_limit", healthy),
                             ("issue comment", GitHubError("You have exceeded a secondary rate limit.")))
        with self.assertRaises(RateLimited) as caught:
            github.comment("o/r", 7, "hi")
        self.assertEqual(caught.exception.until, 1_060)

    def test_un_appel_rate_limit_en_echec_attend_60_secondes_aussi(self):
        github = self.github(("api rate_limit", GitHubError("boom")), ("graphql", self.LIMIT))
        with self.assertRaises(RateLimited) as caught:
            github.get_issue("o/r", 7)
        self.assertEqual(caught.exception.until, 1_060)

    def test_une_autre_erreur_reste_une_github_error(self):
        github = self.github(("graphql", GitHubError("HTTP 502")))
        with self.assertRaises(GitHubError) as caught:
            github.get_issue("o/r", 7)
        self.assertNotIsInstance(caught.exception, RateLimited)
        self.assertIsNone(github.rate_limited_until())


class PatientActionTest(unittest.TestCase):
    """C5 : une action attend la fin d'une limite proche et se rejoue une fois."""

    def setUp(self):
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.ctx = SimpleNamespace(state=SimpleNamespace(id="r1", node="merge"), ports=SimpleNamespace(store=self.store))
        clock = mock.patch.object(actions.time, "time", return_value=1_000.0)
        self.sleep = mock.patch.object(actions.time, "sleep")
        clock.start()
        self.addCleanup(clock.stop)
        self.sleeps = self.sleep.start()
        self.addCleanup(self.sleep.stop)

    def patient(self, *outcomes, config=None):
        calls = iter(outcomes)

        def action(ctx):
            outcome = next(calls)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        with mock.patch.dict(actions.ACTIONS, {"probe": action}):
            return actions.registry(config or {})["probe"]

    def test_une_limite_proche_fait_attendre_puis_rejouer_et_se_journalise(self):
        ok = ActionResult("ok")
        action = self.patient(RateLimited(until=1_030.0, detail="x"), ok)
        self.assertIs(action(self.ctx), ok)
        self.sleeps.assert_called_once_with(31.0)
        (event,) = self.store.events(kind="rate_limited")
        self.assertEqual((event["run_id"], event["node"], event["data"]), ("r1", "merge", {"action": "probe", "until": 1_030.0}))

    def test_une_limite_a_2000_secondes_est_levee_sans_attendre(self):
        action = self.patient(RateLimited(until=3_000.0, detail="x"), ActionResult("ok"))
        with self.assertRaises(RateLimited):
            action(self.ctx)
        self.sleeps.assert_not_called()
        self.assertEqual(self.store.events(kind="rate_limited"), [])

    def test_la_patience_se_regle_dans_github(self):
        action = self.patient(RateLimited(until=3_000.0, detail="x"), ActionResult("ok"),
                              config={"github": {"rate_limit_wait_seconds": 2_500}})
        self.assertEqual(action(self.ctx).result, "ok")

    def test_une_seconde_limite_apres_l_attente_est_levee(self):
        action = self.patient(RateLimited(until=1_030.0, detail="x"), RateLimited(until=1_060.0, detail="y"))
        with self.assertRaises(RateLimited) as caught:
            action(self.ctx)
        self.assertEqual(caught.exception.until, 1_060.0)
        self.assertEqual(self.sleeps.call_count, 1)

    def test_une_autre_erreur_n_est_pas_rejouee(self):
        action = self.patient(ValueError("no"), ActionResult("ok"))
        with self.assertRaises(ValueError):
            action(self.ctx)
        self.sleeps.assert_not_called()

    def test_push_garde_plays_all_in_play(self):
        self.assertTrue(actions.registry({})["push"].plays_all_in_play)


class PublishFailsFastTest(unittest.TestCase):
    """C5 : `runwright publish`, une commande qu'un agent attend, ne dort jamais sous une limite de débit."""

    def setUp(self):
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.config = {"project": PROJECT, "project_dir": "/repo", "repos": [{"name": "app", "path": "/repo"}]}
        self.ports = Ports(FakeCodeHost(), FakeOrchestrator(), self.store, self.config)

    def test_une_limite_dans_une_etape_echoue_aussitot_avec_l_heure_de_la_fin(self):
        state = workspace.open_workspace(self.ports, self.config, "Let users sign in")
        limited = RateLimited(until=time.time() + 30, detail="x")  # bien dans les 900 s d'un run

        def push(ctx):
            raise limited
        with mock.patch.dict(actions.ACTIONS, {"push": push}), mock.patch.object(actions.time, "sleep") as sleep:
            with self.assertRaisesRegex(publish.PublishError, r"push failed \(error\): GitHub rate limit exceeded until "
                                                              r"\d\d:\d\d:\d\d UTC.*run `runwright publish "):
                publish.publish(self.ports, self.config, state.id, [])
        sleep.assert_not_called()
        self.assertEqual(self.store.events(kind="rate_limited"), [])
        self.assertEqual(self.store.load_run(state.id)["status"], "failed")


class RateLimitBackOffTest(MonitorTestCase):
    """C6 : sous une limite de débit, le tour GitHub n'a pas lieu ; les boîtes et les morts passent."""

    def setUp(self):
        super().setUp()
        self.add_run("old", status="done")
        self.add_run("dead", pid=42)
        self.add_run("waiting", pid=43, context={"pr": 5})
        self.store.save_agent("first-mate", "term-fm", "running")
        self.orch.send("first-mate", "fact", {"fact": "x"}, "monitor")

    def round(self):
        with mock.patch.object(self.host, "pull_request") as pull:
            done = monitor.tick(self.ports, CONFIG, NOW, self.memory, pid_alive=lambda pid: pid == 43,
                                probes=[monitor.probe_issues])
        return done, pull

    def test_sous_une_limite_le_tour_ne_lit_rien_et_le_dit_mais_reveille_et_signale_les_morts(self):
        self.host.limited_until = datetime(2026, 12, 1, 10, 30, 5, tzinfo=timezone.utc).timestamp()
        done, pull = self.round()
        self.assertEqual(done[0], "GitHub is rate limited until 10:30:05 UTC: GitHub checks paused")
        self.assertIn("woke first-mate (1 unread)", done)
        self.assertIn("sent run.dead to first-mate", done)
        pull.assert_not_called()
        self.assertEqual(self.host.calls, [])

    def test_sans_limite_le_tour_est_normal(self):
        done, pull = self.round()
        self.assertFalse(any("rate limited" in line for line in done))
        pull.assert_called()
        self.assertEqual(len(reads(self.host, "open_issues")), 1)


class OwnerAtLaunchTest(unittest.TestCase):
    """C7 : le lancement note le propriétaire du run (il l'a déjà calculé)."""

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.host = self.ports.code_host
        self.host.add_issue(PROJECT, 42, "Fix it", type="Task")

    def launched(self, issue, caller):
        run_id = launch(self.ports, self.config, "quick", PROJECT, issue=issue, caller=caller)
        return self.ports.store.load_run(run_id)

    def test_un_run_lance_a_son_proprietaire_le_first_mate(self):
        self.assertEqual(self.launched(42, "first-mate")["owner"], "first-mate")

    def test_un_run_d_une_mission_a_pour_proprietaire_son_captain(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        self.assertEqual(self.launched(50, "captain:acme/app:CAP-1")["owner"], "captain:acme/app:CAP-1")


class UnreadableIssueTest(EngineCase):
    """C7 : l'issue illisible au premier nœud `for_each` escalade `issue.unreadable` ; `retry` relit."""

    def test_une_issue_illisible_escalade_au_lieu_d_echouer_puis_retry_rejoue(self):
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        issue = self.host.issues.pop((PROJECT, 7))  # GitHub ne répond pas : get_issue lève
        run = self.run_of(wf)
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual([e["cause"] for e in self.escalations()], ["issue.unreadable"])
        self.assertEqual(self.calls, [])
        self.host.issues[(PROJECT, 7)] = issue  # GitHub répond de nouveau
        self.say("remedy", {"remedy": "retry"})
        self.assertEqual(run.play(wait=False), "done")
        self.assertEqual(len(self.calls), 1)
