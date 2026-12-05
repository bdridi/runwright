"""Reproduction de #107 : une limite de débit GitHub fait planter le run à `publish`, et son `run.done` est perdu.

`build-73-3ae2` (0.25.0) : au nœud `publish`, `push` passe, puis `open_pull_request` lève « API rate limit already
exceeded ». Le moteur attrape l'erreur de l'action et escalade `action.error` ; mais l'escalade cherche son
propriétaire (`routing.owner_of`), qui lit le milestone de l'issue sur GitHub, hors de toute garde : la même limite
lève à nouveau, l'exception sort de `Run.play`, et `cli._play` marque le run `failed`. `finish.announce` bute sur la
même lecture : `run_done_undelivered`, et rien ne relivre jamais un `run.done` (le monitor ne relivre que les
escalades des runs encore `escalated`). Le captain n'apprend rien.
"""

import unittest
from dataclasses import asdict

from runwright import cli, escalations, journal, monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import ActionResult, Ports, Run, RunState
from runwright.roles import load_roles
from tests.test_engine import CONFIG, PROJECT, EngineCase, node, workflow

RATE_LIMIT = "gh: API rate limit already exceeded for user ID 12127617."
CAPTAIN = f"captain:{PROJECT}:M1"


class GitHubLimite(FakeCodeHost):
    """Un GitHub dont la limite de débit est atteinte : toute lecture d'issue lève, jusqu'à ce qu'elle soit levée."""

    def __init__(self):
        super().__init__()
        self.limited = False

    def get_issue(self, project, number):
        if self.limited:
            raise RuntimeError(RATE_LIMIT)
        return super().get_issue(project, number)


def publish():
    """Le nœud `publish` d'un build : pousser, puis ouvrir la PR."""
    return workflow("publish", node("publish", "action", ["push", "open_pull_request"], {"ok": "done"}))


class TestUneLimiteDeDebitAPublish(EngineCase):
    """L'action qui bute sur la limite de débit doit escalader, pas faire planter le run."""

    def setUp(self):
        super().setUp()
        self.host = GitHubLimite()
        self.host.add_issue(PROJECT, 7, "Add search")
        self.host.issues[(PROJECT, 7)].milestone = "M1"
        self.store.mission = {"id": "mi1", "milestone": "M1"}
        self.actions["open_pull_request"] = self._pr_limitee

    def _pr_limitee(self, ctx):
        self.host.limited = True  # la limite tombe entre `push` et `open_pull_request`, comme dans build-73-3ae2
        raise RuntimeError(RATE_LIMIT)

    def test_l_action_qui_bute_sur_la_limite_escalade_au_lieu_de_faire_planter_le_run(self):
        run = self.run_of(publish())
        try:
            run.play(wait=False)
        except Exception as error:
            self.fail(f"the run crashed while escalating the action's error: {error!r}")
        self.assertEqual(self.state_.status, "escalated")
        escalation = self.store.kinds("escalation")[-1]["data"]
        self.assertEqual(escalation["cause"], "action.error")
        self.assertTrue(escalation.get("undelivered"),
                        "an escalation whose owner cannot be resolved must be kept for the monitor to redeliver")


class RunSurSqlite(unittest.TestCase):
    """Un run de l'issue 7 (milestone M1) sur une vraie base, pour que le monitor puisse le reprendre."""

    def setUp(self):
        self.host, self.orch, self.store = GitHubLimite(), FakeOrchestrator(), SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.host.add_issue(PROJECT, 7, "Add search")
        self.host.issues[(PROJECT, 7)].milestone = "M1"
        self.store.save_mission({"id": "mi1", "project": PROJECT, "milestone": "M1", "status": "active"})
        self.ports = Ports(self.host, self.orch, self.store, CONFIG)

    def etat(self, **champs) -> RunState:
        state = RunState(id="r1", workflow="test", family="building", project=PROJECT, issue=7, **champs)
        self.store.save_run(asdict(state))
        return state

    def tour(self):
        monitor.tick(self.ports, CONFIG, 0, {}, pid_alive=lambda pid: False, probes=[])

    def escalades_au_captain(self) -> list[dict]:
        return [m.body for m in self.orch.messages_to(CAPTAIN, "escalation")]


class TestLEscaladeSansProprietaireEstRelivree(RunSurSqlite):
    """Une escalade dont le propriétaire était illisible part quand GitHub revient, à l'adresse alors résolue."""

    def _run_escalade_pendant_la_limite(self) -> RunState:
        def pr_limitee(ctx):
            self.host.limited = True
            raise RuntimeError(RATE_LIMIT)

        state = self.etat(node="publish")
        actions = {"push": lambda ctx: ActionResult("ok", {}), "open_pull_request": pr_limitee}
        Run(publish(), state, self.ports, actions, load_roles(CONFIG)).play(wait=False)
        self.store.save_run(asdict(state))
        return state

    def test_le_monitor_la_livre_une_fois_au_captain_quand_github_revient(self):
        self._run_escalade_pendant_la_limite()
        self.tour()  # toujours limité : rien ne part, rien n'est perdu
        self.assertEqual(self.escalades_au_captain(), [])
        self.host.limited = False
        self.tour()
        self.tour()
        (body,) = self.escalades_au_captain()
        self.assertEqual(body["cause"], "action.error")
        self.assertNotIn("to", body)
        (livree,) = self.store.events("r1", "escalation_delivered")
        self.assertEqual(livree["data"], {"to": CAPTAIN})

    def test_une_reprise_pendant_la_limite_sans_escalade_journalisee_ne_plante_pas(self):
        state = self.etat(node="publish", status="escalated",
                          waiting={"units": [], "escalation": {"cause": "action.error"}})
        self.host.limited = True
        escalations.requeue(self.ports, state)
        self.assertTrue(self.store.events("r1", "escalation")[-1]["data"]["undelivered"])
        self.host.limited = False
        self.tour()
        self.assertEqual([body["cause"] for body in self.escalades_au_captain()], ["action.error"])

    def test_le_journal_et_le_status_disent_le_proprietaire_inconnu(self):
        self._run_escalade_pendant_la_limite()
        (event,) = self.store.events("r1", "escalation")
        self.assertIn("action.error to unknown:", journal.render(None, "r1", [event], False)[1])
        self.assertIn("to: ?", cli._escalations_section(self.ports, PROJECT))


class TestLeRunDonePerduEstRelivre(unittest.TestCase):
    """Un `run.done` qui n'a pas pu partir doit finir par arriver au captain, une fois GitHub revenu."""

    def setUp(self):
        self.host, self.orch, self.store = GitHubLimite(), FakeOrchestrator(), SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.host.add_issue(PROJECT, 7, "Add search")
        self.host.issues[(PROJECT, 7)].milestone = "M1"
        self.store.save_mission({"id": "mi1", "project": PROJECT, "milestone": "M1", "status": "active"})
        self.ports = Ports(self.host, self.orch, self.store, CONFIG)

    def _run_qui_finit_pendant_la_limite(self) -> str:
        """Un run qui finit `done` alors que la limite vient de tomber : son `run.done` ne peut pas partir."""
        def pr_ouverte_puis_limite(ctx):
            self.host.limited = True
            return ActionResult("ok", {})

        state = RunState(id="r1", workflow="test", family="building", project=PROJECT, issue=7, node="publish")
        self.store.save_run(asdict(state))
        actions = {"push": lambda ctx: ActionResult("ok", {}), "open_pull_request": pr_ouverte_puis_limite}
        self.assertEqual(Run(publish(), state, self.ports, actions, load_roles(CONFIG)).play(wait=False), "done")
        return state.id

    def test_le_run_done_non_livre_arrive_au_captain_quand_github_revient(self):
        run_id = self._run_qui_finit_pendant_la_limite()
        self.assertEqual(len(self.store.events(run_id, "run_done_undelivered")), 1)
        self.host.limited = False  # la limite est levée
        monitor.tick(self.ports, CONFIG, 0, {}, pid_alive=lambda pid: False, probes=[])
        monitor.tick(self.ports, CONFIG, 0, {}, pid_alive=lambda pid: False, probes=[])
        delivered = [m.body for m in self.orch.messages_to(CAPTAIN, "fact") if m.body.get("fact") == "run.done"]
        self.assertEqual(len(delivered), 1, "a run.done that could not be sent is never redelivered (exactly once): "
                                            "the captain never learns that the run ended")
        self.assertEqual(delivered[0]["detail"]["status"], "done")

if __name__ == "__main__":
    unittest.main()
