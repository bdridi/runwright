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

from runwright import cli, escalations, finish, journal, monitor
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


class TestCeQuiEstRelivreOuNon(RunSurSqlite):
    """La relivraison d'un `run.done` : seulement la dernière fin d'un run fini, une fois."""

    def finir(self, status="done") -> RunState:
        """Un run qui finit comme le moteur le fait : `run_finished` au journal, puis l'annonce."""
        state = self.etat(node="publish", status=status)
        self.store.append(state.id, "run_finished", state.node, {"status": status})
        finish.announce(self.ports, state, "run:r1")
        return state

    def run_done_au_captain(self) -> list[str]:
        return [m.body["detail"]["status"] for m in self.orch.messages_to(CAPTAIN, "fact")
                if m.body.get("fact") == "run.done"]

    def test_l_annonce_dit_si_elle_est_partie_et_garde_ce_qu_il_faut_pour_la_renvoyer(self):
        self.assertTrue(finish.announce(self.ports, self.etat(status="done"), "run:r1"))
        self.host.limited = True
        self.assertFalse(finish.announce(self.ports, self.etat(status="done"), "run:r1"))
        (perdu,) = self.store.events("r1", "run_done_undelivered")
        self.assertIsNone(perdu["data"]["to"])
        self.assertEqual(perdu["data"]["body"]["detail"]["status"], "done")

    def test_un_proprietaire_connu_est_garde_quand_seul_l_envoi_echoue(self):
        send, self.orch.send = self.orch.send, self._boite_fermee
        self.finir("parked")
        self.assertEqual(self.store.events("r1", "run_done_undelivered")[0]["data"]["to"], CAPTAIN)
        self.orch.send = send
        self.host.limited = True  # l'adresse est connue : GitHub n'est plus nécessaire
        self.tour()
        self.assertEqual(self.run_done_au_captain(), ["parked"])

    def _boite_fermee(self, to, kind, body, sender):
        raise RuntimeError("unknown address: open its box first")

    def test_une_fin_remplacee_par_une_fin_annoncee_n_est_pas_relivree(self):
        self.host.limited = True
        self.finir("failed")
        self.host.limited = False
        self.finir("done")  # le run repris finit et son annonce passe
        self.tour()
        self.assertEqual(self.run_done_au_captain(), ["done"])

    def test_un_run_repris_qui_vit_encore_n_est_pas_annonce_fini(self):
        self.host.limited = True
        self.finir("parked")
        self.etat(node="publish", status="running")
        self.host.limited = False
        self.tour()
        self.assertEqual(self.run_done_au_captain(), [])

    def test_un_evenement_d_avant_le_correctif_sans_message_garde_est_ignore(self):
        self.etat(status="failed")
        self.store.append("r1", "run_done_undelivered", "publish", {"undelivered": True, "error": RATE_LIMIT})
        self.assertEqual(monitor.redeliver_run_done(self.ports), [])
        self.assertEqual(self.run_done_au_captain(), [])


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
