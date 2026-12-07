"""Tests du run : le protocole de docs/architecture.md §4, avec des doubles en mémoire."""

import tomllib
import unittest
from dataclasses import asdict, dataclass, field
from pathlib import Path

from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.engine import ActionResult, Ports, Run, RunState
from runwright.roles import load_roles

CONFIG = tomllib.loads((Path(__file__).resolve().parent.parent / "config" / "default.toml").read_text())
PROJECT = "acme/app"


@dataclass
class T:
    next: str
    max: int | None = None


@dataclass
class N:
    name: str
    kind: str
    target: object
    prompt: str | None = None
    for_each: str | None = None
    on: dict = field(default_factory=dict)


@dataclass
class W:
    name: str
    family: str
    input: str
    start: str
    nodes: dict


def node(name, kind, target, on=None, **extra):
    transitions = {r: (T(*t) if isinstance(t, tuple) else T(t)) for r, t in (on or {}).items()}
    return N(name, kind, target, on=transitions, **extra)


def workflow(start, *nodes):
    return W("test", "building", "issue", start, {n.name: n for n in nodes})


def quick():
    return workflow(
        "code",
        node("code", "role", "developer", {"done": "proof", "blocked": "escalate"}),
        node("proof", "action", "proof", {"ok": "push", "red": ("code", 2)}),
        node("push", "action", ["push", "open_pull_request"], {"ok": "merge"}),
        node("merge", "action", "merge", {"ok": "done"}),
    )


class MemoryStore:
    """Un double en mémoire du port eventStore (juste ce que le run utilise)."""

    def __init__(self):
        self.runs, self.events_, self.messages, self.mission = {}, [], set(), None

    def save_run(self, state): self.runs[state["id"]] = state
    def load_run(self, run_id): return self.runs.get(run_id)
    def append(self, run_id, kind, node, data): self.events_.append({"run": run_id, "kind": kind, "node": node, "data": data})
    def seen(self, message_id): return message_id in self.messages
    def record_message(self, message_id, run_id): self.messages.add(message_id)
    def active_mission(self, project): return self.mission
    def action_done(self, key):
        found = [e["data"] for e in self.events_ if e["kind"] == "action_done" and e["data"].get("key") == key]
        return found[-1] if found else None
    def kinds(self, kind): return [e for e in self.events_ if e["kind"] == kind]
    def events(self, run_id=None, kind=None):
        return [e for e in self.events_ if run_id in (None, e["run"]) and kind in (None, e["kind"])]


class Clock:
    def __init__(self): self.now = 1000.0
    def __call__(self): return self.now


class EngineCase(unittest.TestCase):
    def setUp(self):
        self.host, self.orch, self.store, self.clock = FakeCodeHost(), FakeOrchestrator(), MemoryStore(), Clock()
        self.host.add_issue(PROJECT, 7, "Add search")
        self.calls, self.outcomes = [], {}
        self.config = dict(CONFIG)
        self.actions = {name: self._action(name) for name in ("proof", "push", "open_pull_request", "merge", "x")}

    def deux_repos(self):
        self.config["repos"] = [{"name": "api", "path": "/r/api"}, {"name": "web", "path": "/r/web"}]
        self.host.issues[(PROJECT, 7)].body = '```toml # runwright\nrepos = ["api", "web"]\n```'

    def _action(self, name):
        def run(ctx):
            self.calls.append((name, ctx.repo["name"]))
            queue = self.outcomes.get(name)
            return ActionResult(queue.pop(0) if queue else "ok", {})
        return run

    def state(self, **kw):
        return RunState(id="r1", workflow="test", family="building", project=PROJECT, issue=7, **kw)

    def run_of(self, wf, state=None, mode=None, gates=None):
        """`mode` dit la politique de tous les gates du workflow (assisted : ask, sinon skip) ; `gates` y déroge."""
        ports = Ports(self.host, self.orch, self.store, self.config)
        self.state_ = state or self.state()
        policy = "ask" if mode == "assisted" else "skip"
        self.state_.gates = {n.target: policy for n in wf.nodes.values() if n.kind == "gate"} | (gates or {})
        return Run(wf, self.state_, ports, self.actions, load_roles(self.config), clock=self.clock)

    def say(self, kind, body, sender="first-mate"):
        self.orch.send("run:r1", kind, body, sender)

    def escalations(self):
        return [m.body for m in self.orch.sent if m.kind == "escalation"]


class TestChemins(EngineCase):
    def test_chemin_heureux_quick(self):
        self.orch.script("developer", [{"result": "done", "summary": "coded"}])
        status = self.run_of(quick()).play()
        self.assertEqual(status, "done")
        self.assertEqual([c[0] for c in self.calls], ["proof", "push", "open_pull_request", "merge"])
        self.assertEqual(self.state_.context["reports"]["code"]["summary"], "coded")
        self.assertEqual(self.store.runs["r1"]["status"], "done")
        self.assertEqual(len(self.store.kinds("run_finished")), 1)

    def test_proof_rouge_puis_vert(self):
        self.outcomes["proof"] = ["red", "ok"]
        self.orch.script("developer", [{"result": "done"}, {"result": "done"}])
        self.assertEqual(self.run_of(quick()).play(), "done")
        self.assertEqual(len(self.orch.started), 2)
        self.assertEqual([c[0] for c in self.calls].count("proof"), 2)

    def test_plafond_max_escalade_loop(self):
        self.outcomes["proof"] = ["red"] * 5
        self.orch.script("developer", [{"result": "done"}] * 5)
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "proof.loop")
        self.assertEqual(len(self.orch.started), 3)  # le premier passage + 2 retours permis
        self.assertEqual(self.orch.messages_to("first-mate", "escalation")[0].sender, "run:r1")

    def test_resultat_inconnu_escalade(self):
        self.outcomes["merge"] = ["weird"]
        self.orch.script("developer", [{"result": "done"}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "merge.weird")

    def test_resultat_hors_contrat_du_role_est_un_bad_report(self):
        self.orch.script("developer", [{"result": "approved"}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "code.bad_report")

    def test_fin_escalate_du_workflow(self):
        self.orch.script("developer", [{"result": "blocked"}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "code.blocked")

    def test_prompt_et_lancement_du_worker(self):
        self.orch.script("developer", [{"result": "done"}])
        self.run_of(quick()).play()
        started = self.orch.started[0]
        self.assertEqual((started["role"], started["run"], started["cli"]), ("developer", "run:r1", "claude"))
        self.assertIn("/runwright:developer", started["prompt"])

    def test_escalation_va_au_captain_de_la_mission(self):
        self.host.issues[(PROJECT, 7)].milestone = "M1"
        self.store.mission = {"milestone": "M1"}
        self.orch.script("developer", [{"result": "blocked"}])
        self.run_of(quick()).play(wait=False)
        self.assertEqual(len(self.orch.messages_to(f"captain:{PROJECT}:M1", "escalation")), 1)


class BoiteFermee(FakeOrchestrator):
    """Un orchestrator dont l'adresse du propriétaire n'est pas encore ouverte : tout envoi y échoue."""

    def send(self, to, kind, body, sender):
        if to == "first-mate":
            raise RuntimeError("unknown address 'first-mate': open its box first")
        return super().send(to, kind, body, sender)


class TestEscalationNonLivree(EngineCase):
    def test_un_envoi_qui_echoue_laisse_le_run_escalated_et_journalise_l_echec(self):
        self.orch = BoiteFermee()
        wf = workflow("plan", node("plan", "gate", "plan", {"approve": "done"}))
        status = self.run_of(wf, mode="assisted").play(wait=False)
        self.assertEqual(status, "escalated")
        event = self.store.kinds("escalation")[0]["data"]
        self.assertTrue(event["undelivered"])
        self.assertIn("open its box first", event["error"])
        self.assertEqual(event["cause"], "gate.plan")


class TestGates(EngineCase):
    def gated(self):
        return workflow("plan", node("plan", "gate", "plan", {"approve": "merge", "revise": "plan"}),
                        node("merge", "action", "merge", {"ok": "done"}))

    def test_gate_ask_escalade_puis_remede_approve(self):
        run = self.run_of(self.gated(), mode="assisted")
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "gate.plan")
        self.say("remedy", {"remedy": "approve"})
        self.assertEqual(run.play(wait=False), "done")

    def test_gate_skip_en_autopilot(self):
        self.assertEqual(self.run_of(self.gated(), mode="autopilot").play(), "done")
        self.assertEqual(self.escalations(), [])

    def test_le_run_suit_la_politique_figee_de_chaque_gate(self):
        self.assertEqual(self.run_of(self.gated(), gates={"plan": "park"}).play(), "parked")
        self.assertEqual(self.run_of(self.gated(), gates={"plan": "ask"}).play(wait=False), "escalated")

    def test_un_run_d_avant_la_confiance_suit_la_regle_de_son_ancien_mode(self):
        self.assertEqual(self.run_of(self.gated(), gates={"*": "skip"}).play(), "done")

    def test_un_gate_sans_politique_resolue_attend(self):
        run = self.run_of(self.gated())
        self.state_.gates = {}
        self.assertEqual(run.play(wait=False), "escalated")

    def test_la_consigne_d_un_revise_va_au_noeud_qui_reprend(self):
        wf = workflow("plan", node("plan", "role", "architect", {"done": "gate"}),
                      node("gate", "gate", "plan", {"approve": "done", "revise": "plan"}))
        self.orch.script("architect", [{"result": "done"}, {"result": "done"}])
        run = self.run_of(wf, mode="assisted")
        run.play(wait=False)
        self.say("remedy", {"remedy": "revise", "instruction": "split the migration"})
        run.play(wait=False)
        self.assertIn("split the migration", self.orch.started[-1]["prompt"])

    def test_un_revise_au_gate_merge_rejoue_code_avec_la_consigne_jusqu_a_la_pr(self):
        wf = workflow("code", node("code", "role", "developer", {"done": "proof"}),
                      node("proof", "action", "proof", {"ok": "push"}),
                      node("push", "action", ["push", "open_pull_request"], {"ok": "gate"}),
                      node("gate", "gate", "merge", {"approve": "done", "revise": "code"}))
        self.orch.script("developer", [{"result": "done"}, {"result": "done"}])
        run = self.run_of(wf, mode="assisted")
        run.play(wait=False)
        instruction = "The director requested changes on pull request acme/app#5 (review 31):\nRename x"
        self.say("remedy", {"remedy": "revise", "instruction": instruction}, sender="monitor")
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertIn(instruction, self.orch.started[-1]["prompt"])
        self.assertEqual([c[0] for c in self.calls], ["proof", "push", "open_pull_request"] * 2)

    def test_un_role_peut_serrer_un_gate_jamais_le_desserrer(self):
        wf = workflow("diagnose", node("diagnose", "role", "architect", {"done": "gate"}),
                      node("gate", "gate", "merge", {"approve": "done"}))
        self.orch.script("architect", [{"result": "done", "data": {"gates": {"merge": "ask", "plan": "skip"}}}])
        self.assertEqual(self.run_of(wf).play(wait=False), "escalated")
        self.assertEqual(self.state_.gates, {"merge": "ask"})
        self.orch.script("architect", [{"result": "done", "data": {"gates": {"merge": "skip"}}}])
        run = self.run_of(wf, gates={"merge": "ask"})
        self.assertEqual(run.play(wait=False), "escalated")

    def test_remede_revise_rejoue_le_gate(self):
        run = self.run_of(self.gated(), mode="assisted")
        run.play(wait=False)
        self.say("remedy", {"remedy": "revise"})
        run.play(wait=False)
        self.assertEqual(len(self.escalations()), 2)


class TestQuestions(EngineCase):
    def test_question_entre_roles_relayee(self):
        self.orch.script("developer", [{"question": "which lib?", "to": "architect", "ask_id": "a1"},
                                       {"result": "done"}])
        self.orch.script("architect", [{"result": "done", "summary": "use sqlite"}])
        self.assertEqual(self.run_of(quick()).play(), "done")
        self.assertEqual(self.orch.answers, [("w1", "a1", "use sqlite")])
        self.assertIn("which lib?", self.orch.started[1]["prompt"])

    def test_plafond_de_tours_de_questions(self):
        self.config["max_exchange_rounds"] = 1
        ask = {"question": "again?", "to": "architect"}
        self.orch.script("developer", [ask, ask])
        self.orch.script("architect", [{"result": "done", "summary": "yes"}] * 2)
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "code.loop")

    def test_question_au_owner_escalade_puis_remede_answer(self):
        self.orch.script("developer", [{"question": "monolith or split?", "to": "owner", "ask_id": "q9"},
                                       {"result": "done"}])
        run = self.run_of(quick())
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "question")
        self.assertIn("monolith", self.escalations()[0]["context"])
        self.say("remedy", {"remedy": "answer", "answer": "monolith"})
        self.assertEqual(run.play(), "done")
        self.assertEqual(self.orch.answers[0][1:], ("q9", "monolith"))


class TestQuestionEnAttente(EngineCase):
    """#56 : le developer redemande puis rapporte `blocked` avant la réponse du product, qui est jetée."""

    def _developer_redemande_puis_bloque(self):
        ask = {"question": "C3 cannot pass?", "to": "product", "ask_id": "q1"}
        self.orch.script("developer", [ask])
        self.orch.script("product", [{"silent": True}, {"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        unit = self.orch.messages_to("run:r1", "question")[0].body["unit"]
        self.orch.send("run:r1", "question", {**ask, "question": "asking again", "unit": unit}, "w1")
        self.orch.send("run:r1", "report", {"result": "blocked", "summary": "two asks unanswered", "unit": unit}, "w1")
        status = run.play(wait=False)
        return run, unit, status

    def test_une_redemande_ne_lance_pas_un_second_worker_product(self):
        self._developer_redemande_puis_bloque()
        self.assertEqual([s["role"] for s in self.orch.started].count("product"), 1)

    def test_un_blocked_pendant_une_question_en_attente_n_escalade_pas(self):
        _, _, status = self._developer_redemande_puis_bloque()
        self.assertNotIn("code.blocked", [e["cause"] for e in self.escalations()])
        self.assertNotEqual(status, "escalated")

    def test_la_reponse_tardive_du_product_parvient_au_developer(self):
        run, unit, _ = self._developer_redemande_puis_bloque()
        product = next(s["worker"] for s in self.orch.started if s["role"] == "product")
        self.orch.send("run:r1", "report", {"result": "done", "summary": "restate C3", "unit": unit + ":relay"}, product)
        run.play(wait=False)
        self.assertIn("restate C3", [a[2] for a in self.orch.answers])


class TestSecondeQuestion(EngineCase):
    def _pendant_un_relais(self, question: str, to: str):
        self.orch.script("developer", [{"question": "C3?", "to": "product", "ask_id": "q1"}])
        self.orch.script("product", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        unit = self.orch.messages_to("run:r1", "question")[0].body["unit"]
        self.orch.send("run:r1", "question", {"question": question, "to": to, "ask_id": "q2", "unit": unit}, "w1")
        run.play(wait=False)
        self.assertEqual(len(self.orch.started), 2)

    def test_la_meme_question_redemandee_reste_sans_reponse(self):
        self._pendant_un_relais("C3?", "product")
        self.assertEqual(self.orch.answers, [])

    def test_une_autre_question_est_refusee_au_demandeur(self):
        self._pendant_un_relais("other tech?", "architect")
        self.assertEqual([a[:2] for a in self.orch.answers], [("w1", "q2")])
        self.assertIn("Not relayed", self.orch.answers[0][2])


class TestRelaisSilencieux(EngineCase):
    def test_un_relais_muet_est_relance_puis_escalade_avec_le_blocked_retenu(self):
        now = [0.0]
        self.orch.script("developer", [{"question": "C3?", "to": "product", "ask_id": "q1"}])
        self.orch.script("product", [{"silent": True}])
        run = self.run_of(quick())
        run.clock = lambda: now[0]
        run.play(wait=False)
        unit = self.orch.messages_to("run:r1", "question")[0].body["unit"]
        self.orch.send("run:r1", "report", {"result": "blocked", "summary": "no answer", "unit": unit}, "w1")
        run.play(wait=False)
        self.assertGreater(run._next_deadline(), 0)
        for _ in range(3):
            now[0] += 3600
            status = run.play(wait=False)
        self.assertEqual(status, "escalated")
        escalation = self.escalations()[0]
        self.assertEqual(escalation["cause"], "worker.dead")
        self.assertIn(self.orch.started[1]["worker"], escalation["context"])
        self.assertIn("no answer", escalation["context"])


class TestReponseSansRelais(EngineCase):
    """#58 : la réponse d'un relais arrive alors que l'unité n'en attend pas (ou en attend un autre)."""

    def _repond(self, to: str, sender: str):
        self.orch.script("developer", [{"question": "C3?", "to": to, "ask_id": "q1"}])
        self.orch.script("product", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        unit = self.orch.messages_to("run:r1", "question")[0].body["unit"]
        self.orch.send("run:r1", "report", {"result": "done", "summary": "stale", "unit": unit + ":relay"}, sender)
        return run.play(wait=False)

    def _reponses_tardives(self):
        return [e["data"]["answer"] for e in self.store.events("r1", "answer") if e["data"].get("late")]

    def _redemande(self, to: str, sender: str):
        """Un worker de relais que personne n'attend pose à son tour une question."""
        self.orch.script("developer", [{"question": "C3?", "to": to, "ask_id": "q1"}])
        self.orch.script("product", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        unit = self.orch.messages_to("run:r1", "question")[0].body["unit"]
        body = {"to": "owner", "question": "stale?", "ask_id": "q2", "unit": unit + ":relay"}
        self.orch.send("run:r1", "question", body, sender)
        return run.play(wait=False)

    def _ignores(self):
        return [e["data"]["ignored"] for e in self.store.events("r1", "fact") if "ignored" in e["data"]]

    def test_sans_relais_en_attente_la_question_d_un_relais_est_ignoree(self):
        status = self._redemande("owner", "w9")
        self.assertNotIn(status, ("failed", "done"))
        self.assertEqual(self._ignores(), ["question"])
        self.assertEqual([e["data"]["question"] for e in self.store.events("r1", "question")], ["C3?"])

    def test_la_question_d_un_autre_worker_que_le_relais_attendu_est_ignoree(self):
        self._redemande("product", "ancien")
        self.assertEqual(self._ignores(), ["question"])
        self.assertEqual([e["data"]["question"] for e in self.store.events("r1", "question")], ["C3?"])

    def test_sans_relais_en_attente_le_run_continue_et_journalise_la_reponse_tardive(self):
        status = self._repond("owner", "w9")
        self.assertNotIn(status, ("failed", "done"))
        self.assertEqual(self._reponses_tardives(), ["stale"])
        self.assertEqual(self.orch.answers, [])

    def test_la_reponse_d_un_autre_worker_n_est_pas_celle_du_relais_attendu(self):
        self._repond("product", "ancien")
        self.assertEqual(self._reponses_tardives(), ["stale"])
        self.assertEqual(self.orch.answers, [])

    def test_un_expediteur_inconnu_est_pris_pour_le_relais_attendu(self):
        self._repond("product", "worker:unknown")
        self.assertEqual([a[2] for a in self.orch.answers], ["stale"])


class TestReponseTardive(EngineCase):
    def test_une_reponse_arrivee_apres_son_noeud_est_jointe_a_l_escalade_ouverte(self):
        self.orch.script("developer", [{"question": "C3?", "to": "product", "ask_id": "q1"}])
        self.orch.script("product", [{"silent": True}])
        wf = workflow("code", node("code", "role", "developer", {"done": "escalate"}))
        run = self.run_of(wf)
        run.play(wait=False)
        unit = self.orch.messages_to("run:r1", "question")[0].body["unit"]
        self.orch.send("run:r1", "report", {"result": "done", "unit": unit}, "w1")  # le nœud finit et escalade
        self.assertEqual(run.play(wait=False), "escalated")
        self.orch.send("run:r1", "report", {"result": "done", "summary": "restate C3", "unit": unit + ":relay"}, "w2")
        run.play(wait=False)
        late = run.state.waiting["escalation"]["late_answers"]
        self.assertEqual([a["answer"] for a in late], ["restate C3"])


class ReponseRefusee(FakeOrchestrator):
    """Comme Orca : une réponse vide est refusée (`orchestration reply` sans `--body`)."""

    def answer_worker(self, worker_id, ask_id, answer):
        if not answer:
            raise RuntimeError("orca orchestration reply --id failed: error: invalid_argument: Missing --body")
        return super().answer_worker(worker_id, ask_id, answer)


class EnvoiEnEchec(FakeOrchestrator):
    def answer_worker(self, worker_id, ask_id, answer):
        raise RuntimeError("orca orchestration reply failed")


class TestRemedeAnswerNonLivrable(EngineCase):
    def test_le_fake_refuse_une_reponse_vide_comme_orca(self):
        with self.assertRaises(ValueError):
            self.orch.answer_worker("w1", "q9", "")

    def test_un_answer_sans_reponse_ne_tue_pas_le_run_et_n_est_pas_rejoue(self):
        """#14 : le remède non livrable doit revenir au propriétaire, acquitté, au lieu de tuer le run."""
        self.orch = ReponseRefusee()
        self.orch.script("developer", [{"question": "monolith or split?", "to": "owner", "ask_id": "q9"},
                                       {"result": "done"}])
        run = self.run_of(quick())
        self.assertEqual(run.play(wait=False), "escalated")
        self.say("remedy", {"remedy": "answer", "instruction": "monolith"})
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertFalse(self.orch.has_unread("run:r1"))  # acquitté : une reprise ne le rejoue pas
        self.assertEqual(len(self.escalations()), 2)  # renvoyé au propriétaire


    def test_un_envoi_de_reponse_en_echec_laisse_le_run_escalade(self):
        """#14 : même avec une réponse valide, un `reply` en échec ne tue pas le run."""
        self.orch = EnvoiEnEchec()
        self.orch.script("developer", [{"question": "monolith or split?", "to": "owner", "ask_id": "q9"}])
        run = self.run_of(quick())
        self.assertEqual(run.play(wait=False), "escalated")
        self.say("remedy", {"remedy": "answer", "answer": "monolith"})
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertFalse(self.orch.has_unread("run:r1"))
        self.assertEqual(len(self.escalations()), 2)


class TestReprise(EngineCase):
    def test_reprise_sans_rejouer_une_action_deja_faite(self):
        state = self.state(node="merge", passes={"merge": 1})
        self.store.append("r1", "action_done", "merge", {"key": "r1:merge:1", "result": "ok", "data": {}})
        self.assertEqual(self.run_of(quick(), state).play(), "done")
        self.assertEqual(self.calls, [])

    def test_reprise_apres_redemarrage_pendant_un_worker(self):
        self.orch.script("developer", [{"silent": True}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "waiting")
        reloaded = RunState(**self.store.load_run("r1"))
        self.say("report", {"result": "done", "unit": "r1:code:1"}, sender="w1")
        self.assertEqual(self.run_of(quick(), reloaded).play(), "done")
        self.assertEqual(len(self.orch.started), 1)

    def test_message_deja_vu_ignore(self):
        self.orch.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("report", {"result": "done", "unit": "r1:code:1"}, sender="w1")
        self.store.record_message(self.orch.sent[-1].id, "r1")
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertFalse(self.orch.has_unread("run:r1"))  # acquitté quand même

    def test_message_acquitte_apres_application(self):
        self.orch.script("developer", [{"result": "done"}])
        self.run_of(quick()).play()
        self.assertFalse(self.orch.has_unread("run:r1"))
        self.assertEqual(len(self.store.messages), 1)


class TestComposition(EngineCase):
    def test_parallel_combine_les_resultats(self):
        wf = workflow("both", node("both", "parallel", ["plan", "check"], {"ok": "done", "rejected": "escalate"}),
                      node("plan", "role", "architect"), node("check", "role", "reviewer"))
        self.orch.script("architect", [{"result": "agreed"}])
        self.orch.script("reviewer", [{"result": "approved"}])
        self.assertEqual(self.run_of(wf).play(), "done")
        self.assertEqual(len(self.orch.started), 2)

    def test_parallel_rend_le_premier_echec_dans_l_ordre(self):
        wf = workflow("both", node("both", "parallel", ["plan", "check"], {"ok": "done", "rejected": "park"}),
                      node("plan", "role", "architect"), node("check", "role", "reviewer"))
        self.orch.script("architect", [{"result": "agreed"}])
        self.orch.script("reviewer", [{"result": "rejected"}])
        self.assertEqual(self.run_of(wf).play(), "parked")

    def test_for_each_repos_un_tour_par_repo(self):
        self.deux_repos()
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        self.assertEqual(self.run_of(wf).play(), "done")
        self.assertEqual(self.calls, [("x", "api"), ("x", "web")])

    def test_for_each_repos_avec_un_role(self):
        self.deux_repos()
        wf = workflow("go", node("go", "role", "developer", {"done": "done"}, for_each="repos"))
        self.orch.script("developer", [{"result": "done"}, {"result": "done"}])
        self.assertEqual(self.run_of(wf).play(), "done")
        self.assertEqual([s["cwd"] for s in self.orch.started], ["/r/api", "/r/web"])

    def test_remede_retry_avec_repo_ne_rejoue_que_ce_repo(self):
        self.deux_repos()
        self.outcomes["x"] = ["ok", "wrong"]
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        run = self.run_of(wf)
        self.assertEqual(run.play(wait=False), "escalated")
        self.say("remedy", {"remedy": "retry", "repo": "web"})
        self.assertEqual(run.play(wait=False), "done")
        self.assertEqual(self.calls, [("x", "api"), ("x", "web"), ("x", "web")])
        self.assertEqual(self.state_.context["focus"], [])  # le nœud réussi rend tous les repos

    def test_des_repos_en_jeu_absents_de_la_config_escaladent_au_lieu_de_rendre_ok(self):
        # le défaut de #44 : un run repris hors du dossier de son projet sautait ses nœuds for_each
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        run = self.run_of(wf, self.state(context={"in_play": ["api", "web"]}))
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.escalations()[0]["cause"], "repos.unknown")

    def test_un_run_lance_sous_le_nom_du_dossier_se_joue_encore(self):
        # #36 : après la montée de version, l'unique repo porte le nom GitHub ; le run garde sa clé
        self.config["repos"] = [{"name": "app", "path": "/clones/mon-projet"}]
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        state = self.state(context={"in_play": ["mon-projet"]})
        self.assertEqual(self.run_of(wf, state).play(), "done")
        self.assertEqual(self.calls, [("x", "mon-projet")])

    def test_un_seul_repo_par_defaut(self):
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        self.run_of(wf).play()
        self.assertEqual(len(self.calls), 1)


class TestCleDUnite(EngineCase):
    """Le rapport d'un worker est retrouvé par la clé d'unité de son prompt, pas par son identité."""

    def test_le_prompt_porte_la_cle_d_unite(self):
        self.orch.script("developer", [{"result": "done"}])
        self.run_of(quick()).play()
        self.assertIn("--unit r1:code:1 ", self.orch.started[0]["prompt"])

    def test_deux_branches_paralleles_apparies_par_unite_malgre_des_senders_inconnus(self):
        wf = workflow("both", node("both", "parallel", ["plan", "check"], {"ok": "done", "rejected": "park"}),
                      node("plan", "role", "architect"), node("check", "role", "reviewer"))
        self.orch.script("architect", [{"silent": True}])
        self.orch.script("reviewer", [{"silent": True}])
        run = self.run_of(wf)
        self.assertEqual(run.play(wait=False), "waiting")
        self.say("report", {"result": "rejected", "unit": "r1:check:1"}, sender="worker:unknown")
        self.say("report", {"result": "agreed", "unit": "r1:plan:1"}, sender="worker:unknown")
        self.assertEqual(run.play(wait=False), "parked")
        self.assertEqual(self.state_.context["reports"]["plan"]["result"], "agreed")

    def test_for_each_chaque_repo_a_sa_cle(self):
        self.deux_repos()
        wf = workflow("go", node("go", "role", "developer", {"done": "done"}, for_each="repos"))
        self.orch.script("developer", [{"result": "done"}, {"result": "done"}])
        self.run_of(wf).play()
        self.assertIn("--unit r1:go:1:api ", self.orch.started[0]["prompt"])
        self.assertIn("--unit r1:go:1:web ", self.orch.started[1]["prompt"])

    def test_le_journal_dit_sur_quel_repo_chaque_worker_travaille(self):
        self.deux_repos()
        wf = workflow("go", node("go", "role", "developer", {"done": "done"}, for_each="repos"))
        self.orch.script("developer", [{"result": "done"}, {"result": "done"}])
        self.run_of(wf).play()
        self.assertEqual([e["data"]["repo"] for e in self.store.kinds("worker_started")], ["api", "web"])
        self.assertEqual([e["data"]["repo"] for e in self.store.kinds("worker_report")], ["api", "web"])

    def test_un_rapport_d_un_passage_precedent_est_ignore(self):
        self.orch.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("report", {"result": "done", "unit": "r1:code:0"}, sender="w1")
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(self.store.kinds("fact")[-1]["data"]["ignored"], "report")

    def test_sans_cle_le_sender_ne_sert_pas_de_repli(self):
        self.orch.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("report", {"result": "done"}, sender="w1")
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(self.store.kinds("fact")[-1]["data"]["ignored"], "report")
        self.say("report", {"result": "done", "unit": "r1:code:1"}, sender="w1")
        self.assertEqual(run.play(), "done")


class TestRemedes(EngineCase):
    def escalated_run(self):
        self.outcomes["proof"] = ["red", "red", "red"]
        self.orch.script("developer", [{"result": "done"}] * 4)
        run = self.run_of(quick())
        run.play(wait=False)
        return run

    def test_remede_send_back(self):
        run = self.escalated_run()
        self.say("remedy", {"remedy": "send_back", "node": "code", "instruction": "fix the flaky test"})
        self.outcomes["proof"] = ["ok"]
        self.assertEqual(run.play(), "done")
        self.assertIn("fix the flaky test", self.orch.started[-1]["prompt"])

    def test_remede_park(self):
        run = self.escalated_run()
        self.say("remedy", {"remedy": "park"})
        self.assertEqual(run.play(), "parked")

    def test_remede_retry_rejoue_l_action_avec_un_nouveau_passage(self):
        run = self.escalated_run()
        self.outcomes["proof"] = ["ok"]
        self.say("remedy", {"remedy": "retry"})
        self.assertEqual(run.play(), "done")

    def test_remede_retry_vers_un_autre_noeud_n_est_pas_rejoue_en_silence(self):
        """#23 : un `retry` qui nomme un autre nœud est refusé (journalisé, l'escalade repart), pas joué sur le nœud
        courant avec sa consigne perdue."""
        run = self.escalated_run()
        self.outcomes["proof"] = ["ok"]
        self.say("remedy", {"remedy": "retry", "node": "code", "instruction": "rebase"})
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertIn("send_back", self.store.kinds("remedy")[-1]["data"]["ignored"])

    def test_remede_override_marque_le_contexte(self):
        run = self.escalated_run()
        self.outcomes["proof"] = ["ok"]
        self.say("remedy", {"remedy": "override"})
        run.play()
        self.assertTrue(self.state_.context["overrides"]["proof"])

    def test_remede_rerun_ci(self):
        self.state_ = None
        state = self.state(node="merge", passes={"merge": 1}, context={"repos": {PROJECT: {"pr": 3}}})
        self.outcomes["merge"] = ["red", "ok"]
        run = self.run_of(quick(), state)
        self.assertEqual(run.play(wait=False), "escalated")
        self.host.open_pull_request(PROJECT, "b", "t", "b")
        self.say("remedy", {"remedy": "rerun_ci"})
        self.assertEqual(run.play(), "done")
        self.assertIn(("rerun_ci", PROJECT, 3), self.host.calls)

    def test_remede_consult_fait_repondre_un_autre_role(self):
        self.orch.script("developer", [{"result": "blocked"}, {"result": "done"}])
        self.orch.script("architect", [{"result": "done", "summary": "use a queue"}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("remedy", {"remedy": "consult", "role": "architect", "instruction": "how to cut it?"})
        self.assertEqual(run.play(), "done")
        self.assertIn("use a queue", self.orch.started[-1]["prompt"])

    def test_decided_alone_journalise_et_pose_sur_l_issue(self):
        run = self.run_of(self.gate_only(), mode="assisted")
        run.play(wait=False)
        self.say("remedy", {"remedy": "approve", "decided_alone": True})
        self.assertEqual(run.play(), "done")
        self.assertEqual(len(self.store.kinds("decided_alone")), 1)
        self.assertIn("decided-alone", self.host.issues[(PROJECT, 7)].labels)

    def test_remede_inconnu_ignore(self):
        run = self.run_of(self.gate_only(), mode="assisted")
        run.play(wait=False)
        self.say("remedy", {"remedy": "dance"})
        self.assertEqual(run.play(wait=False), "escalated")

    def gate_only(self):
        return workflow("g", node("g", "gate", "ready", {"approve": "done", "revise": "park"}))


class TestSilence(EngineCase):
    def test_worker_silencieux_reask_resume_puis_worker_dead(self):
        self.orch.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        self.assertEqual(run.play(wait=False), "waiting")
        self.clock.now += 20 * 60 - 1
        run.play(wait=False)
        self.assertEqual(self.orch.nudges, [])  # pas encore au-delà du délai
        for expected in (1, 2):
            self.clock.now += 20 * 60 + 1
            self.assertEqual(run.play(wait=False), "waiting")
            self.assertEqual(len(self.orch.nudges), expected)
        self.clock.now += 20 * 60 + 1
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "worker.dead")

    def test_une_note_de_progres_repousse_la_relance(self):
        self.orch.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.clock.now += 20 * 60 - 1
        self.say("fact", {"fact": "worker.progress", "text": "starting Docker", "unit": "r1:code:1"}, sender="w1")
        run.play(wait=False)
        self.clock.now += 20 * 60 - 1
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(self.orch.nudges, [])
        self.assertEqual(self.store.kinds("fact")[-1]["data"]["text"], "starting Docker")

    def test_attente_bornee_par_le_delai_de_silence(self):
        self.orch.script("developer", [{"silent": True}, {"result": "done"}])
        self.orch.on_timeout = lambda: setattr(self.clock, "now", self.clock.now + 20 * 60 + 5)
        run = self.run_of(quick())
        run.play(wait=False)
        self.orch.script("developer", [])
        self.clock.now += 20 * 60 + 1
        run.play(wait=False)
        self.assertEqual(len(self.orch.nudges), 1)

    def test_remede_reask_apres_worker_dead(self):
        self.orch.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        for _ in range(3):
            self.clock.now += 20 * 60 + 1
            run.play(wait=False)
        self.say("remedy", {"remedy": "reask"})
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(len(self.orch.nudges), 3)


if __name__ == "__main__":
    unittest.main()


class BoxTest(EngineCase):
    def test_un_run_lance_ouvre_sa_boite_lui_meme_car_orca_la_lie_a_qui_la_cree(self):
        run = self.run_of(quick(), self.state(node="code", passes={"code": 1}))
        run.play(wait=False)
        self.assertIn("run:r1", self.orch.opened)


class TestRunDone(EngineCase):
    def _fait(self):
        return [m for m in self.orch.sent if m.kind == "fact" and m.body["fact"] == "run.done"]

    def test_un_run_qui_finit_envoie_run_done_avec_ce_qu_il_a_publie(self):
        self.orch.script("developer", [{"result": "done"}])
        state = self.state()
        state.context["published"] = {"a": 11, "b": 12}
        self.run_of(quick(), state).play()
        (fait,) = self._fait()
        self.assertEqual(fait.to, "first-mate")
        self.assertEqual(fait.body["detail"], {"run": "r1", "workflow": "test", "family": "building",
                                               "status": "done", "project": PROJECT, "issue": 7,
                                               "published": {"a": 11, "b": 12}})

    def test_un_run_parque_envoie_aussi_run_done(self):
        wf = workflow("plan", node("plan", "gate", "plan", {"approve": "done"}))
        self.run_of(wf, gates={"plan": "park"}).play()
        self.assertEqual(self._fait()[0].body["detail"]["status"], "parked")

    def test_un_envoi_qui_echoue_ne_change_pas_l_issue_du_run(self):
        self.orch = BoiteFermee()
        self.orch.script("developer", [{"result": "done"}])
        self.assertEqual(self.run_of(quick()).play(), "done")
        event = self.store.kinds("run_done_undelivered")[0]["data"]
        self.assertTrue(event["undelivered"])
        self.assertIn("open its box first", event["error"])


class TestDonneesDUnRapport(EngineCase):
    """Le journal garde les `data` d'un rapport : les règles que le reviewer dit enfreintes (ADR 0002, décision 6)."""

    def review_events(self, *reports):
        self.orch.script("reviewer", list(reports))
        wf = workflow("check", node("check", "role", "reviewer", {"approved": "done", "rejected": ("check", 1)}))
        self.assertEqual(self.run_of(wf).play(), "done")
        return [event["data"] for event in self.store.kinds("worker_report")]

    def test_c3_le_rapport_d_un_rejet_garde_les_regles_enfreintes_de_ce_tour(self):
        rejected, approved = self.review_events(
            {"result": "rejected", "data": {"rules_broken": ["R-red-test"]}}, {"result": "approved"})
        self.assertEqual(["R-red-test"], rejected["rules_broken"])
        self.assertEqual("rejected", rejected["result"])
        self.assertNotIn("rules_broken", approved)

    def test_un_rapport_sans_donnees_n_a_pas_de_regle_enfreinte(self):
        [approved] = self.review_events({"result": "approved"})
        self.assertNotIn("rules_broken", approved)


class TestRapportCommente(EngineCase):
    """#40 : `comment_report` commente le rapport du nœud qui vient de finir, pas un plus ancien."""

    def test_apres_un_renvoi_a_propose_report_proposal_commente_la_nouvelle_proposition(self):
        from runwright import actions
        self.actions["comment_report"] = actions.comment_report
        wf = workflow(
            "propose",
            node("propose", "role", "architect", {"done": "report_proposal", "blocked": "escalate"}),
            node("report_proposal", "action", "comment_report", {"ok": "validate"}),
            node("validate", "role", "reviewer", {"approved": "done", "rejected": ("propose", 1)}),
        )
        self.orch.script("architect", [{"result": "done", "summary": "proposal 1"},
                                       {"result": "done", "summary": "proposal 2"}])
        self.orch.script("reviewer", [{"result": "rejected", "summary": "old verdict"},
                                      {"result": "approved", "summary": "ok"}])
        self.assertEqual(self.run_of(wf).play(), "done")
        posted = [body for _, number, body in self.host.comments if number == 7]
        self.assertEqual(posted, ["**done** — proposal 1", "**done** — proposal 2"])
