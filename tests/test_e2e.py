"""Tests de bout en bout : les workflows intégrés, le vrai moteur, les vraies actions, des fakes aux ports."""

import json
import os
import tempfile
import threading
import unittest
import urllib.request
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from runwright import trust, actions, building, monitor, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config
from runwright.dashboard import demo
from runwright.dashboard.server import make_server
from runwright.engine import Ports, Run, RunState
from runwright.roles import load_roles

PROJECT = "acme/app"
REPO = "/repo"
WORKFLOWS = Path(__file__).resolve().parent.parent / "workflows"


def done(summary="ok", **data):
    return {"result": "done", "summary": summary, **({"data": data} if data else {})}


def _size_order(line):
    return 0 if "(strict-quick:" in line else 1


class Banc:
    """Tout ce qu'il faut pour jouer un workflow : config, fakes, base, et un `_run` de processus scripté."""

    def __init__(self, db_path=":memory:", proofs=(), repos=None, red_in=None):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home}):
            self.config = load_config(None)  # les défauts du plugin, jamais la config de la vraie machine
        self.config["repos"] = repos or [{"name": "app", "path": REPO}]
        self.red_in = dict(red_in or {})  # préfixe de dossier -> nombre de preuves rouges restantes
        self.config["proof"] = {"command": "make test"}
        self.roles = load_roles(self.config)
        self.registry = actions.registry(self.config)
        self.host, self.orch, self.store = FakeCodeHost(), FakeOrchestrator(), SqliteStore(db_path)
        unittest.addModuleCleanup(self.store.close)  # un banc vit au plus le temps du module
        self.ports = Ports(self.host, self.orch, self.store, self.config)
        self.proofs = list(proofs)  # codes de sortie successifs de la preuve
        self.processes: list = []
        self.behind: set = set()  # dossiers dont la branche est en retard sur la branche par défaut
        self.conflicts: set = set()  # dossiers dont le merge de la base tombe en conflit

    def fake_run(self, args, cwd, shell=False, timeout=0, env=None):
        self.processes.append((args, cwd))
        if not shell and args[:2] == ["git", "merge-base"]:
            return (1 if cwd in self.behind else 0), ""
        if not shell and args[:2] == ["git", "merge"] and args[2] != "--abort" and cwd in self.conflicts:
            return 1, "CONFLICT (content)"
        if shell and self._is_red_here(cwd):
            return 1, "proof output"
        if shell:
            return (self.proofs.pop(0) if self.proofs else 0), "proof output"
        return 0, ""

    def _is_red_here(self, cwd):
        for prefix, left in self.red_in.items():
            if cwd.startswith(prefix) and left > 0:
                self.red_in[prefix] = left - 1
                return True
        return False

    def workflow(self, name):
        return workflow.load(WORKFLOWS / f"{name}.yaml", set(self.roles), set(self.registry))

    def state(self, name, run_id, issue=None, request=None, mode="autopilot", mission=None, owner=None):
        """`mode` : un ancien nom (autopilot, assisted) ou un niveau de confiance ; les gates sont résolus comme au
        lancement, avec la config du banc ; `owner` est celui que le lancement pose."""
        flow = self.workflow(name)
        level = trust.known_level(self.config, mode)
        return RunState(id=run_id, workflow=name, family=flow.family, project=PROJECT, issue=issue,
                        request=request, mission=mission, trust=level, owner=owner,
                        gates=trust.gates_for(flow, level, self.config))

    def run(self, name, state):
        return Run(self.workflow(name), state, self.ports, self.registry, self.roles)

    def play(self, run, wait=False):
        with mock.patch.object(actions, "_run", self.fake_run), mock.patch("time.sleep"):  # le délai de grâce de la CI
            return run.play(wait=wait)

    def reload(self, name, run_id):
        """Un nouvel objet Run sur l'état relu de la base (le processus précédent est mort)."""
        return self.run(name, RunState(**self.store.load_run(run_id)))

    def kinds(self, run_id):
        return [event["kind"] for event in self.store.events(run_id)]

    def results(self, run_id):
        return [(e["node"], e["data"]["result"]) for e in self.store.events(run_id, "node_result")]

    def remedy(self, run_id, **body):
        self.orch.send(f"run:{run_id}", "remedy", body, "first-mate")


class BancSansCi(Banc):
    """Un projet sans CI le déclare : `[ci] required = false`, sinon `wait_ci` escalade."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.config["ci"] = {**self.config["ci"], "required": False}


class TestPrEnConflit(unittest.TestCase):
    def test_une_pr_en_conflit_passe_par_resolve_puis_la_preuve(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 9, "Proof returns ok in 2 ms")
        etats = iter(["conflicting"])
        banc.host.mergeable = lambda project, pr: next(etats, "mergeable")
        banc.host.set_ci_after_open(PROJECT, "green")
        banc.orch.script("developer", [done("fixed"), done("merged main")])

        self.assertEqual("done", banc.play(banc.run("quick", banc.state("quick", "q1", issue=9))))

        nodes = [node for node, _ in banc.results("q1")]
        self.assertEqual(["wait_ci", "resolve", "proof", "publish", "wait_ci"], nodes[nodes.index("wait_ci"):][:5])


class TestHeal(unittest.TestCase):
    """La boucle de correction : diagnostic (test rouge), remède, revalidation, PR ; les rapports sur l'issue."""

    def setUp(self):
        self.banc = BancSansCi()
        self.banc.host.add_issue(PROJECT, 9, "Proof returns ok in 2 ms", type="Bug")

    def diagnosis(self, result="reproduced", **data):
        return {"result": result, "summary": f"Qualification: defect. {result}", **({"data": data} if data else {})}

    def test_reproduit_corrige_revalide_puis_merge_en_confiance_totale(self):
        banc = self.banc
        banc.orch.script("diagnoser", [self.diagnosis()])
        banc.orch.script("developer", [done("fixed")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "red before, green now"}])

        self.assertEqual("done", banc.play(banc.run("heal", banc.state("heal", "h1", issue=9))))

        self.assertEqual([n for n, _ in banc.results("h1")],
                         ["worktree", "diagnose", "report_diagnosis", "diagnosis_gate", "remedy", "proof", "validate",
                          "publish", "report_validation", "wait_ci", "merge_gate", "merge", "cleanup"])
        comments = [body for _, number, body in banc.host.comments if number == 9]
        self.assertEqual(["**reproduced** — Qualification: defect. reproduced", "**approved** — red before, green now"],
                         comments)
        self.assertEqual("merged", next(iter(banc.host.pulls.values())).state)

    def test_en_review_la_pr_attend_le_director(self):
        banc = self.banc
        banc.orch.script("diagnoser", [self.diagnosis()])
        banc.orch.script("developer", [done("fixed")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}])

        self.assertEqual("escalated", banc.play(banc.run("heal", banc.state("heal", "h1", issue=9, mode="review"))))
        self.assertEqual("gate.merge", banc.orch.messages_to("first-mate", "escalation")[-1].body["cause"])
        self.assertEqual("open", next(iter(banc.host.pulls.values())).state)

    def test_le_diagnoser_serre_le_merge_d_un_run_en_confiance_totale(self):
        banc = self.banc
        banc.orch.script("diagnoser", [self.diagnosis(gates={"merge": "ask"})])
        banc.orch.script("developer", [done("fixed")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}])

        self.assertEqual("escalated", banc.play(banc.run("heal", banc.state("heal", "h1", issue=9))))
        self.assertEqual("merge_gate", banc.store.load_run("h1")["node"])

    def test_non_reproduit_le_rapport_va_sur_l_issue_et_rien_n_est_corrige(self):
        banc = self.banc
        banc.orch.script("diagnoser", [self.diagnosis("not_reproduced")])

        self.assertEqual("done", banc.play(banc.run("heal", banc.state("heal", "h1", issue=9))))
        self.assertEqual(["diagnoser"], [w["role"] for w in banc.orch.started])
        self.assertEqual([], list(banc.host.pulls.values()))
        self.assertIn("not_reproduced", banc.host.comments[-1][2])
        self.assertEqual([], banc.orch.worktrees)


class TestImprove(unittest.TestCase):
    """La petite évolution : une proposition sur l'issue, puis code, preuve, validation et PR."""

    def setUp(self):
        self.banc = BancSansCi()
        self.banc.host.add_issue(PROJECT, 6, "Add a doctor command", type="Task")

    def script(self, *proposals):
        orch = self.banc.orch
        orch.script("architect", [done(p) for p in proposals or ("Surface: runwright doctor",)])
        orch.script("developer", [done("coded")])
        orch.script("reviewer", [{"result": "approved", "summary": "each example is tested"}])

    def test_propose_code_valide_puis_merge_en_confiance_totale(self):
        banc = self.banc
        self.script()

        self.assertEqual("done", banc.play(banc.run("improve", banc.state("improve", "i1", issue=6))))

        self.assertEqual(["home_worktree", "propose", "report_proposal", "proposal_gate", "worktree", "code", "proof",
                          "validate", "publish", "report_validation", "wait_ci", "merge_gate", "merge", "cleanup",
                          "home_cleanup"], [n for n, _ in banc.results("i1")])
        comments = [body for _, number, body in banc.host.comments if number == 6]
        self.assertEqual(["**done** — Surface: runwright doctor", "**approved** — each example is tested"], comments)
        self.assertEqual("merged", next(iter(banc.host.pulls.values())).state)

    def test_en_review_rien_n_est_code_avant_l_accord_sur_la_proposition(self):
        banc = self.banc
        self.script()

        run = banc.run("improve", banc.state("improve", "i1", issue=6, mode="review"))
        self.assertEqual("escalated", banc.play(run))

        self.assertEqual("gate.proposal", banc.orch.messages_to("first-mate", "escalation")[-1].body["cause"])
        self.assertEqual("proposal_gate", banc.store.load_run("i1")["node"])
        self.assertEqual(["**done** — Surface: runwright doctor"], [body for _, _, body in banc.host.comments])
        self.assertEqual(["architect"], [w["role"] for w in banc.orch.started])

    def test_revise_relance_la_proposition_et_approve_lance_le_code(self):
        banc = self.banc
        self.script("first proposal", "second proposal")
        banc.play(banc.run("improve", banc.state("improve", "i1", issue=6, mode="review")))

        banc.remedy("i1", remedy="revise", instruction="Add a --json option")
        self.assertEqual("escalated", banc.play(banc.reload("improve", "i1")))
        self.assertEqual(["architect", "architect"], [w["role"] for w in banc.orch.started])
        self.assertEqual(2, [n for n, _ in banc.results("i1")].count("propose"))
        self.assertIn("Add a --json option", banc.orch.started[-1]["prompt"])

        banc.remedy("i1", remedy="approve")
        banc.play(banc.reload("improve", "i1"))
        self.assertIn(("code", "done"), banc.results("i1"))


class TestQuick(unittest.TestCase):
    def test_quick_heureux_jusqu_au_merge(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("developer", [done("coded")])
        run = banc.run("quick", banc.state("quick", "q1", issue=7))

        self.assertEqual("done", banc.play(run))

        self.assertEqual([("worktree", "ok"), ("code", "done"), ("proof", "ok"), ("publish", "ok"),
                          ("wait_ci", "ok"), ("merge_gate", "approve"), ("merge", "ok"), ("cleanup", "ok")],
                         banc.results("q1"))
        pr = next(iter(banc.host.pulls.values()))
        self.assertEqual("merged", pr.state)
        self.assertEqual("runwright/7-add-a-wishlist", pr.branch)
        self.assertEqual([], banc.orch.worktrees)
        self.assertIn(["git", "push", "-u", "origin", "HEAD:refs/heads/runwright/7-add-a-wishlist"], [p[0] for p in banc.processes])
        self.assertEqual("run_finished", banc.kinds("q1")[-1])
        self.assertEqual("done", banc.store.load_run("q1")["status"])

    def test_quick_avec_proof_rouge_puis_verte(self):
        banc = BancSansCi(proofs=[1, 0])
        banc.host.add_issue(PROJECT, 7, "Fix rounding")
        banc.orch.script("developer", [done("first try"), done("second try")])
        run = banc.run("quick", banc.state("quick", "q1", issue=7))

        self.assertEqual("done", banc.play(run))

        self.assertEqual([("proof", "red"), ("proof", "ok")], [r for r in banc.results("q1") if r[0] == "proof"])
        self.assertEqual(2, len(banc.orch.started))
        self.assertEqual(1, [c[0] for c in banc.host.calls].count("merge"))

    def test_quick_escalade_au_first_mate_quand_le_developer_est_bloque(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Hard one")
        banc.orch.script("developer", [{"result": "blocked", "summary": "no idea"}])
        run = banc.run("quick", banc.state("quick", "q1", issue=7))

        self.assertEqual("escalated", banc.play(run))

        [escalation] = banc.orch.messages_to("first-mate", "escalation")
        self.assertEqual("code.blocked", escalation.body["cause"])
        self.assertEqual(f"{PROJECT}#7", escalation.body["item"])

    def test_issue_d_une_mission_active_escalade_au_captain(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "In mission", milestone="v1")
        banc.store.save_mission({"id": "mi1", "project": PROJECT, "milestone": "v1",
                                 "captain": f"captain:{PROJECT}:v1", "status": "active"})
        banc.orch.script("developer", [{"result": "blocked", "summary": "stuck"}])
        run = banc.run("quick", banc.state("quick", "q1", issue=7, mission="v1"))

        self.assertEqual("escalated", banc.play(run))

        self.assertEqual(1, len(banc.orch.messages_to(f"captain:{PROJECT}:v1", "escalation")))
        self.assertEqual([], banc.orch.messages_to("first-mate", "escalation"))
        self.assertEqual(f"captain:{PROJECT}:v1", banc.store.events("q1", "escalation")[0]["data"]["to"])

    def test_quick_ne_merge_pas_une_pr_dont_la_ci_est_rouge(self):
        """#5 : en confiance totale, quick merge juste après publish, sans lire la CI de la PR."""
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("developer", [done("coded"), done("fixed ci")])
        banc.host.set_ci(PROJECT, 8, "red")
        run = banc.run("quick", banc.state("quick", "q1", issue=7))

        banc.play(run)

        self.assertNotEqual("merged", banc.host.pulls[(PROJECT, 8)].state)
        self.assertNotIn("merge", [c[0] for c in banc.host.calls])

    def test_quick_attend_une_ci_en_cours_avant_de_merger(self):
        """#5 : une CI en cours doit faire attendre le run, pas le laisser merger."""
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("developer", [done("coded")])
        banc.host.set_ci(PROJECT, 8, "pending")
        run = banc.run("quick", banc.state("quick", "q1", issue=7))

        self.assertEqual("waiting", banc.play(run))

        self.assertNotEqual("merged", banc.host.pulls[(PROJECT, 8)].state)

    def test_quick_ne_merge_pas_avant_ci_green_quand_les_checks_arrivent_apres_l_ouverture(self):
        """#7 : en confiance totale, les checks d'une PR neuve ne sont pas encore là à la première lecture."""
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("developer", [done("coded")])
        banc.host.set_ci_after_open(PROJECT, "pending")

        self.assertEqual("waiting", banc.play(banc.run("quick", banc.state("quick", "q1", issue=7, mode="full"))))
        self.assertEqual("wait_ci", banc.store.load_run("q1")["node"])
        self.assertNotIn("merge", [c[0] for c in banc.host.calls])

        banc.host.set_ci(PROJECT, 8, "green")
        banc.orch.send("run:q1", "fact", {"fact": "ci.green", "subject": "pr 8"}, "monitor")

        self.assertEqual("done", banc.play(banc.reload("quick", "q1")))
        self.assertEqual("merged", banc.host.pulls[(PROJECT, 8)].state)


class TestBuild(unittest.TestCase):
    def build(self, banc, **kwargs):
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        return banc.run("build", banc.state("build", "b1", issue=7, **kwargs))

    def test_build_autopilot_review_rejetee_puis_approuvee(self):
        banc = BancSansCi()
        banc.orch.script("architect", [done("plan written")])
        banc.orch.script("developer", [done("coded"), done("fixed")])
        banc.orch.script("reviewer", [{"result": "rejected", "summary": "missing test"},
                                      {"result": "approved", "summary": "good"}])
        banc.host.set_ci(PROJECT, 8, "green")  # le numéro de la PR : le suivant après l'issue 7
        run = self.build(banc)

        self.assertEqual("done", banc.play(run))

        nodes = [n for n, _ in banc.results("b1")]
        self.assertEqual(["home_worktree", "plan", "plan_gate", "worktree", "code", "proof", "publish", "review",
                          "code", "proof", "publish", "review", "wait_ci", "merge_gate", "merge", "cleanup", "home_cleanup"], nodes)
        self.assertIn(("plan_gate", "approve"), banc.results("b1"))
        self.assertEqual(["gate", "gate"], [k for k in banc.kinds("b1") if k == "gate"])  # plan et merge, passés
        self.assertEqual("merged", banc.host.pulls[(PROJECT, 8)].state)
        self.assertEqual(1, len([c for c in banc.host.calls if c[0] == "open_pull_request"]))
        codes = [e for e in banc.store.events("b1", "worker_report") if e["node"] == "code"]
        self.assertEqual(2, len(codes))

    def test_build_assisted_gate_plan_escalade_puis_approve(self):
        banc = BancSansCi()
        banc.orch.script("architect", [done("plan")])
        banc.orch.script("developer", [done("coded")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "good"}])
        run = self.build(banc, mode="assisted")

        self.assertEqual("escalated", banc.play(run))
        [escalation] = banc.orch.messages_to("first-mate", "escalation")
        self.assertEqual("gate.plan", escalation.body["cause"])
        self.assertEqual("plan_gate", escalation.body["node"])
        self.assertEqual(["architect"], [w["role"] for w in banc.orch.started])  # le developer attend le gate

        banc.remedy("b1", remedy="approve")
        self.assertEqual("escalated", banc.play(banc.reload("build", "b1")))  # supervised : le merge attend aussi
        self.assertEqual("gate.merge", banc.orch.messages_to("first-mate", "escalation")[-1].body["cause"])
        self.assertEqual("open", next(iter(banc.host.pulls.values())).state)

        banc.remedy("b1", remedy="approve")
        self.assertEqual("done", banc.play(banc.reload("build", "b1")))
        self.assertIn(("plan_gate", "approve"), banc.results("b1"))
        self.assertEqual(["remedy", "remedy"], [k for k in banc.kinds("b1") if k == "remedy"])
        self.assertEqual("merged", next(iter(banc.host.pulls.values())).state)

    def test_build_avec_une_question_du_developer_a_l_architect(self):
        banc = BancSansCi()
        banc.orch.script("architect", [done("plan"), done("use the existing table")])
        banc.orch.script("developer", [{"question": "which table?", "to": "architect", "ask_id": "a1"},
                                       done("coded")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "good"}])
        run = self.build(banc)

        self.assertEqual("done", banc.play(run))

        self.assertEqual(1, len(banc.orch.answers))
        self.assertEqual(("a1", "use the existing table"), banc.orch.answers[0][1:])
        kinds = banc.kinds("b1")
        self.assertIn("question", kinds)
        self.assertIn("answer", kinds)
        self.assertEqual([], banc.orch.messages_to("first-mate", "escalation"))

    def test_build_ci_rouge_renvoie_au_developer(self):
        banc = BancSansCi()
        banc.orch.script("architect", [done("plan")])
        banc.orch.script("developer", [done("coded"), done("fixed ci")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}] * 2)
        banc.host.set_ci(PROJECT, 8, "red")
        run = self.build(banc)

        self.assertEqual("escalated", banc.play(run))
        # la CI reste rouge : après un retour au code, le plafond (max 1) escalade
        self.assertEqual("escalated", banc.store.load_run("b1")["status"])
        [escalation] = banc.orch.messages_to("first-mate", "escalation")
        self.assertEqual("wait_ci.loop", escalation.body["cause"])


    def test_build_ci_en_cours_attend_le_fait_puis_merge(self):
        banc = BancSansCi()
        banc.orch.script("architect", [done("plan")])
        banc.orch.script("developer", [done("coded")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}])
        banc.host.set_ci(PROJECT, 8, "pending")
        run = self.build(banc)
        self.assertEqual("waiting", banc.play(run))
        self.assertEqual("wait_ci", banc.store.load_run("b1")["node"])

        banc.host.set_ci(PROJECT, 8, "green")
        banc.orch.send("run:b1", "fact", {"fact": "ci.green", "subject": "pr 8"}, "monitor")

        self.assertEqual("done", banc.play(banc.reload("build", "b1")))
        self.assertEqual("merged", banc.host.pulls[(PROJECT, 8)].state)

    def test_question_au_proprietaire_escalade_puis_remede_answer(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("developer", [{"question": "which colour?", "to": "owner", "ask_id": "a1"}, done("coded")])
        run = banc.run("quick", banc.state("quick", "q1", issue=7))
        self.assertEqual("escalated", banc.play(run))
        [escalation] = banc.orch.messages_to("first-mate", "escalation")
        self.assertEqual("question", escalation.body["cause"])

        banc.remedy("q1", remedy="answer", answer="blue", decided_alone=True)

        self.assertEqual("done", banc.play(banc.reload("quick", "q1")))
        self.assertEqual(("a1", "blue"), banc.orch.answers[0][1:])
        self.assertIn("decided-alone", banc.host.issues[(PROJECT, 7)].labels)
        self.assertIn("decided_alone", banc.kinds("q1"))


SPECS = {"name": "specs", "path": "/specs", "role": "home", "project": "acme/specs"}
API = {"name": "api", "path": "/api", "project": "acme/api"}
WEB = {"name": "web", "path": "/web", "project": "acme/web"}
BLOCK = '```toml # runwright\nrepos = {}\n```'


class TestMonorepo(unittest.TestCase):
    """Un seul repo, specs et code ensemble : le plan et le code partagent le worktree, une seule PR."""

    def test_contrat_et_code_partent_dans_une_seule_pr_avec_ou_sans_role_home(self):
        for repo in ({"name": "app", "path": REPO}, {"name": "app", "path": REPO, "role": "home"}):
            with self.subTest(role=repo.get("role")):
                banc = BancSansCi(repos=[repo])
                banc.host.add_issue(PROJECT, 7, "Add a wishlist")
                banc.orch.script("architect", [done("plan, contract committed", repos=["app"])])
                banc.orch.script("developer", [done("contract synced, coded")])
                banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}])
                run = banc.run("build", banc.state("build", "b1", issue=7))

                self.assertEqual("done", banc.play(run))

                worktree = f"{REPO}/.worktrees/runwright/7-add-a-wishlist"
                self.assertEqual([("architect", worktree), ("developer", worktree), ("reviewer", worktree)],
                                 [(w["role"], w["cwd"]) for w in banc.orch.started])
                reused = [e["data"].get("reused") for e in banc.store.events("b1", "action_done")
                          if e["node"] == "worktree"]
                self.assertEqual([True], reused)
                self.assertEqual([(PROJECT, 8)], list(banc.host.pulls))
                self.assertEqual(1, len([c for c in banc.host.calls if c[0] == "merge"]))
                self.assertEqual([], banc.orch.worktrees)

    def test_un_repo_home_seul_sans_repos_dans_l_issue_ne_escalade_plus(self):
        banc = BancSansCi(repos=[{"name": "app", "path": REPO, "role": "home"}])
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("architect", [done("plan")])
        banc.orch.script("developer", [done("coded")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}])

        self.assertEqual("done", banc.play(banc.run("build", banc.state("build", "b1", issue=7))))
        self.assertEqual([], banc.orch.messages_to("first-mate", "escalation"))


class TestMultiRepo(unittest.TestCase):
    def banc(self, repos_of_issue='["api", "web"]', **kwargs):
        banc = BancSansCi(repos=[SPECS, API, WEB], **kwargs)
        body = BLOCK.format(repos_of_issue) if repos_of_issue else ""
        banc.host.add_issue(PROJECT, 7, "Add a wishlist", body=body)
        return banc

    def started(self, banc, role):
        return [w["cwd"] for w in banc.orch.started if w["role"] == role]

    def test_build_sur_api_et_web_ouvre_deux_pr_et_merge_api_puis_web(self):
        banc = self.banc()
        banc.orch.script("architect", [done("plan")])
        banc.orch.script("developer", [done("api coded"), done("web coded")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}] * 2)
        run = banc.run("build", banc.state("build", "b1", issue=7))

        self.assertEqual("done", banc.play(run))

        merges = [c[1:] for c in banc.host.calls if c[0] == "merge"]
        self.assertEqual([("acme/api", 8), ("acme/web", 9)], merges)
        # le plan s'écrit dans le worktree du repo home, sur la branche du run, jamais dans son dossier
        self.assertEqual(["/specs/.worktrees/runwright/7-add-a-wishlist"], self.started(banc, "architect"))
        self.assertEqual(["/api/.worktrees/runwright/7-add-a-wishlist", "/web/.worktrees/runwright/7-add-a-wishlist"],
                         self.started(banc, "developer"))
        self.assertEqual([], banc.orch.worktrees)  # celui du home aussi, retiré par `home_cleanup`
        repos = banc.store.load_run("b1")["context"]["repos"]
        self.assertNotIn("pr", repos["specs"])  # hors jeu, le repo home n'est jamais un repo de code
        self.assertEqual([8, 9], [repos["api"]["pr"], repos["web"]["pr"]])
        self.assertEqual(["acme/api", "acme/web"], [project for (project, _) in banc.host.pulls])

    def test_proof_rouge_sur_web_ne_relance_que_web(self):
        banc = self.banc(red_in={"/web": 1})
        banc.orch.script("architect", [done("plan")])
        banc.orch.script("developer", [done("api"), done("web"), done("web fixed")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}] * 2)
        run = banc.run("build", banc.state("build", "b1", issue=7))

        self.assertEqual("done", banc.play(run))

        coded = self.started(banc, "developer")
        self.assertEqual(["/api", "/web", "/web"], [c[:c.index("/.")] for c in coded])
        proofs = [cwd for args, cwd in banc.processes if args == "make test"]
        self.assertEqual(1, len([c for c in proofs if c.startswith("/api")]))
        self.assertEqual(2, len([c for c in proofs if c.startswith("/web")]))
        self.assertEqual([], banc.store.load_run("b1")["context"]["focus"])
        self.assertEqual(["merged", "merged"], [pr.state for pr in banc.host.pulls.values()])

    def test_la_boucle_de_wait_ci_sur_un_second_repo_deplace_le_focus_vers_lui(self):
        banc = self.banc()
        states = {"acme/api": ["red", "green"], "acme/web": ["red", "green"]}  # le dernier état se répète
        banc.host.ci_status = lambda project, pr: states[project].pop(0) if len(states[project]) > 1 else states[project][0]
        banc.orch.script("architect", [done("plan")])
        banc.orch.script("developer", [done("api"), done("web"), done("api fixed"), done("web fixed")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}] * 4)
        banc.play(banc.run("build", banc.state("build", "b1", issue=7)))
        self.assertEqual("wait_ci.loop", banc.store.load_run("b1")["waiting"]["escalation"]["cause"])
        self.assertEqual(["web"], banc.store.load_run("b1")["context"]["focus"])

        banc.remedy("b1", remedy="send_back", node="code", repo="web")

        self.assertEqual("done", banc.play(banc.reload("build", "b1")))
        coded = [cwd[:cwd.index("/.")] for cwd in self.started(banc, "developer")]
        self.assertEqual(["/api", "/web", "/api", "/web"], coded)

    def test_issue_sans_repos_dans_un_projet_a_deux_repos_de_code_escalade(self):
        banc = self.banc(repos_of_issue=None)
        run = banc.run("quick", banc.state("quick", "q1", issue=7))

        self.assertEqual("escalated", banc.play(run))

        [escalation] = banc.orch.messages_to("first-mate", "escalation")
        self.assertEqual("repos.unknown", escalation.body["cause"])
        self.assertEqual([], banc.orch.started)

    def test_le_plan_de_l_architect_corrige_les_repos(self):
        banc = self.banc(repos_of_issue='["api"]')
        banc.orch.script("architect", [done("plan", repos=["web"])])
        banc.orch.script("developer", [done("web coded")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}])
        run = banc.run("build", banc.state("build", "b1", issue=7))

        self.assertEqual("done", banc.play(run))

        self.assertEqual(["/web/.worktrees/runwright/7-add-a-wishlist"], self.started(banc, "developer"))
        self.assertEqual(["acme/web"], [project for (project, _) in banc.host.pulls])

    def test_le_plan_qui_ecrit_un_contrat_met_le_home_en_jeu_et_le_merge_en_premier(self):
        """L'architect commite le contrat dans le worktree du home et l'ajoute à ses repos : le home joue tout le
        cycle (tour de code vide, sa propre preuve, PR, review, CI, merge) avant les repos de code."""
        specs = {**SPECS, "proof": "make check-contract"}
        banc = BancSansCi(repos=[specs, API, WEB])
        banc.host.add_issue(PROJECT, 7, "Add a wishlist", body=BLOCK.format('["api", "web"]'))
        banc.orch.script("architect", [done("plan, contract committed", repos=["api", "web", "specs"])])
        banc.orch.script("developer", [done("nothing to do"), done("api"), done("web")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}] * 3)
        run = banc.run("build", banc.state("build", "b1", issue=7))

        self.assertEqual("done", banc.play(run))

        branch = "runwright/7-add-a-wishlist"
        self.assertEqual(["specs", "api", "web"], banc.store.load_run("b1")["context"]["in_play"])
        self.assertEqual([f"/specs/.worktrees/{branch}"], self.started(banc, "architect"))
        self.assertEqual([f"/{name}/.worktrees/{branch}" for name in ("specs", "api", "web")],
                         self.started(banc, "developer"))
        reused = [e["data"].get("reused") for e in banc.store.events("b1", "action_done") if e["node"] == "worktree"]
        self.assertEqual([True, None, None], reused)  # le worktree du plan est celui du home, pas un second
        proofs = [(args, cwd) for args, cwd in banc.processes if isinstance(args, str)]
        self.assertEqual([("make check-contract", f"/specs/.worktrees/{branch}"),
                          ("make test", f"/api/.worktrees/{branch}"), ("make test", f"/web/.worktrees/{branch}")],
                         proofs)
        pushes = [cwd for args, cwd in banc.processes if args[:2] == ["git", "push"]]
        self.assertEqual([f"/{name}/.worktrees/{branch}" for name in ("specs", "api", "web")], pushes)
        self.assertEqual(3, len(self.started(banc, "reviewer")))
        self.assertEqual(3, len([e for e in banc.store.events("b1", "action_done") if e["node"] == "wait_ci"]))
        merges = [c[1] for c in banc.host.calls if c[0] == "merge"]
        self.assertEqual(["acme/specs", "acme/api", "acme/web"], merges)  # le contrat d'abord
        self.assertEqual([], banc.orch.worktrees)

    def test_issue_qui_nomme_le_repo_home_le_joue_comme_un_repo_de_code(self):
        banc = self.banc(repos_of_issue='["specs", "api"]')
        banc.orch.script("developer", [done("specs"), done("api")])
        run = banc.run("quick", banc.state("quick", "q1", issue=7))

        self.assertEqual("done", banc.play(run))

        self.assertEqual(["/specs", "/api"], [c[:c.index("/.")] for c in self.started(banc, "developer")])


class TestShaping(unittest.TestCase):
    DRAFTS = [
        {"key": "B", "title": "Show the wishlist", "body": "Display it", "type": "Feature", "size": "small",
         "milestone": "v1", "blocked_by": ["A"]},
        {"key": "A", "title": "Store the wishlist", "body": "Table", "type": "Feature", "size": "medium", "milestone": "v1"},
    ]

    def test_shape_jusqu_a_publish_issues(self):
        banc = BancSansCi()
        banc.orch.script("product", [done("drafted", drafts=self.DRAFTS)])
        banc.orch.script("architect", [{"result": "agreed", "summary": "size S"}])
        run = banc.run("shape", banc.state("shape", "s1", request="A wishlist"))

        self.assertEqual("done", banc.play(run))

        self.assertEqual([("worktree", "ok"), ("frame", "done"), ("advice", "agreed"), ("propose", "ok"),
                          ("ready", "approve"), ("merge", "ok"), ("publish", "ok"), ("cleanup", "ok")],
                         banc.results("s1"))
        self._verifie_issues_publiees(banc)

    def test_shape_publie_en_proposed_puis_ready_declenche_le_building_selon_la_taille(self):
        from datetime import datetime, timezone
        banc = BancSansCi()
        banc.orch.script("product", [done("drafted", drafts=self.DRAFTS)])
        banc.orch.script("architect", [{"result": "agreed", "summary": "size S"}])
        banc.play(banc.run("shape", banc.state("shape", "s1", request="A wishlist")))
        by_title = {issue.title: issue for issue in banc.host.issues.values()}
        small, big = by_title["Show the wishlist"], by_title["Store the wishlist"]
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)

        self.assertEqual(["proposed", "proposed"], [small.fields["Runwright Status"], big.fields["Runwright Status"]])
        self.assertEqual([], monitor.probe_issues(banc.ports, banc.config, now))
        self.assertEqual([], building.start_next(banc.ports, banc.config, PROJECT, None, "first-mate"))

        for issue in (small, big):  # le oui du director, sur GitHub
            banc.host.set_field(PROJECT, issue.number, "Runwright Status", "ready")
        small.blocked_by = []  # le bloqueur n'est pas l'objet du test
        self.assertEqual(["sent issue.triggered to first-mate"] * 2, monitor.probe_issues(banc.ports, banc.config, now))
        lines = building.start_next(banc.ports, banc.config, PROJECT, None, "first-mate")
        launched = [line.rsplit("(", 1)[1].partition(":")[0] for line in sorted(lines, key=_size_order)]
        self.assertEqual(["strict-quick", "build"], launched)

    def test_frame_jusqu_a_publish_issues(self):
        banc = BancSansCi()
        banc.orch.script("product", [done("cut", drafts=self.DRAFTS)])
        banc.orch.script("architect", [{"result": "agreed", "summary": "cut holds"}])
        run = banc.run("frame", banc.state("frame", "f1", request="Wishlist capability"))

        self.assertEqual("done", banc.play(run))

        self.assertEqual([("worktree", "ok"), ("split", "done"), ("slice", "agreed"), ("propose", "ok"),
                          ("ready", "approve"), ("merge", "ok"), ("publish", "ok"), ("cleanup", "ok")],
                         banc.results("f1"))
        self._verifie_issues_publiees(banc)

    def test_shape_objections_renvoient_au_product(self):
        banc = BancSansCi()
        banc.orch.script("product", [done("v1", drafts=self.DRAFTS[1:]), done("v2", drafts=self.DRAFTS[1:])])
        banc.orch.script("architect", [{"result": "objections", "summary": "gaps"},
                                       {"result": "agreed", "summary": "ok"}])
        run = banc.run("shape", banc.state("shape", "s1", request="A wishlist"))

        self.assertEqual("done", banc.play(run))
        self.assertEqual(["product", "architect", "product", "architect"], [w["role"] for w in banc.orch.started])

    def test_shape_travaille_dans_un_worktree_et_merge_une_pr_de_specs(self):
        banc = BancSansCi()
        banc.orch.script("product", [done("drafted", drafts=self.DRAFTS[1:])])
        banc.orch.script("architect", [{"result": "agreed", "summary": "ok"}])
        run = banc.run("shape", banc.state("shape", "shape-req-ab12", request="A wishlist!"))

        self.assertEqual("done", banc.play(run))

        branch = "runwright/shape-ab12-a-wishlist"
        self.assertEqual([f"{REPO}/.worktrees/{branch}"] * 2, [w["cwd"] for w in banc.orch.started])
        [pr] = banc.host.pulls.values()
        self.assertEqual((branch, "merged"), (pr.branch, pr.state))
        self.assertEqual([], banc.orch.worktrees)
        self.assertNotIn("Closes", [c for c in banc.host.calls if c[0] == "open_pull_request"][0][-1])

    def test_deux_shapes_en_parallele_deux_worktrees_deux_pr_le_second_apres_merge_de_la_base(self):
        banc = BancSansCi()
        banc.orch.script("product", [done("one", drafts=[self._draft("a", "One", "features/one.md")]),
                                     done("two", drafts=[self._draft("b", "Two", "features/two.md")])])
        banc.orch.script("architect", [{"result": "agreed", "summary": "ok"}] * 2)
        first = banc.run("shape", banc.state("shape", "shape-req-aaaa", request="One", mode="assisted"))
        second = banc.run("shape", banc.state("shape", "shape-req-bbbb", request="Two", mode="assisted"))

        self.assertEqual("escalated", banc.play(first))
        self.assertEqual("escalated", banc.play(second))

        self.assertEqual(2, len(banc.orch.worktrees))
        self.assertEqual({"runwright/shape-aaaa-one", "runwright/shape-bbbb-two"}, {pr.branch for pr in banc.host.pulls.values()})
        banc.behind.add(f"{REPO}/.worktrees/runwright/shape-bbbb-two")  # le premier merge fait prendre du retard au second
        for run_id, name in (("shape-req-aaaa", "first"), ("shape-req-bbbb", "second")):
            banc.remedy(run_id, remedy="approve")
            self.assertEqual("done", banc.play(banc.reload("shape", run_id)), name)

        self.assertEqual(["merged", "merged"], [pr.state for pr in banc.host.pulls.values()])
        merges = [(args, cwd) for args, cwd in banc.processes if args[:2] == ["git", "merge"]]
        self.assertEqual([(["git", "merge", "--no-edit", "origin/main"], f"{REPO}/.worktrees/runwright/shape-bbbb-two")], merges)
        pushes = [args for args, _ in banc.processes if args[:2] == ["git", "push"] and "runwright/shape-bbbb-two" in args[-1]]
        # la publication de la branche, puis celle de sa mise à jour avant le merge
        self.assertEqual([["git", "push", "-u", "origin", "HEAD:refs/heads/runwright/shape-bbbb-two"]] * 2, pushes)
        issues = {i.title: i for i in banc.host.issues.values()}
        self.assertIn("Spec: https://github.com/acme/app/blob/main/features/two.md", issues["Two"].body)
        self.assertEqual({"a": issues["One"].number}, banc.store.load_run("shape-req-aaaa")["context"]["published"])

    def test_conflit_au_merge_escalade_merge_conflict_sans_merger(self):
        banc = BancSansCi()
        banc.orch.script("product", [done("one", drafts=[self._draft("a", "One", "features/one.md")])])
        banc.orch.script("architect", [{"result": "agreed", "summary": "ok"}])
        banc.behind.add(f"{REPO}/.worktrees/runwright/shape-aaaa-one")
        banc.conflicts.add(f"{REPO}/.worktrees/runwright/shape-aaaa-one")
        run = banc.run("shape", banc.state("shape", "shape-req-aaaa", request="One"))

        self.assertEqual("escalated", banc.play(run))

        [escalation] = banc.orch.messages_to("first-mate", "escalation")
        self.assertEqual("merge.conflict", escalation.body["cause"])
        self.assertEqual("open", next(iter(banc.host.pulls.values())).state)
        self.assertIn(["git", "merge", "--abort"], [args for args, _ in banc.processes])
        self.assertEqual([], [c for c in banc.host.calls if c[0] == "create_issue"])

    def test_conflit_au_merge_d_un_quick_escalade_aussi(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("developer", [done("coded")])
        worktree = f"{REPO}/.worktrees/runwright/7-add-a-wishlist"
        banc.behind.add(worktree)
        banc.conflicts.add(worktree)
        run = banc.run("quick", banc.state("quick", "q1", issue=7))

        self.assertEqual("escalated", banc.play(run))

        [escalation] = banc.orch.messages_to("first-mate", "escalation")
        self.assertEqual("merge.conflict", escalation.body["cause"])

    @staticmethod
    def _draft(key, title, spec):
        return {"key": key, "title": title, "body": "Do it", "type": "Feature", "size": "small", "spec": spec}

    def _verifie_issues_publiees(self, banc):
        by_title = {issue.title: issue for issue in banc.host.issues.values()}
        store, show = by_title["Store the wishlist"], by_title["Show the wishlist"]
        self.assertEqual([store.number], show.blocked_by)
        self.assertEqual("medium", store.fields["Runwright Size"])
        self.assertEqual("Feature", show.type)
        self.assertEqual("v1", show.milestone)
        self.assertLess(store.number, show.number)


class TestQualify(unittest.TestCase):
    def test_brouillon_avis_verdict_commentaire_puis_qualified_sans_worktree(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 5, "Dark mode", type="Opportunity")
        banc.orch.script("product", [done("draft"), done("Verdict: quick win (small)")])
        banc.orch.script("architect", [{"result": "objections", "summary": "risky"}])

        self.assertEqual("done", banc.play(banc.run("qualify", banc.state("qualify", "q5", issue=5))))

        self.assertEqual([("draft", "done"), ("advice", "objections"), ("verdict", "done"), ("report", "ok"),
                          ("mark", "ok")], banc.results("q5"))
        self.assertEqual(["**done** — Verdict: quick win (small)"], [body for _, _, body in banc.host.comments])
        self.assertEqual("qualified", banc.host.get_issue(PROJECT, 5).fields["Runwright Status"])
        self.assertEqual("open", banc.host.get_issue(PROJECT, 5).state)
        self.assertEqual([], banc.orch.worktrees)
        self.assertEqual([REPO] * 3, [w["cwd"] for w in banc.orch.started])


class TestReprise(unittest.TestCase):
    def test_run_interrompu_pendant_le_merge_reprend_sans_rejouer_le_merge(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("developer", [done("coded")])
        run = banc.run("quick", banc.state("quick", "q1", issue=7))
        vrai_merge = banc.host.merge

        def merge_puis_mort(project, pr):
            vrai_merge(project, pr)
            raise KeyboardInterrupt("the process dies right after the merge")

        banc.host.merge = merge_puis_mort
        with self.assertRaises(KeyboardInterrupt):
            banc.play(run)
        banc.host.merge = vrai_merge
        self.assertEqual("merge", banc.store.load_run("q1")["node"])

        self.assertEqual("done", banc.play(banc.reload("quick", "q1")))

        self.assertEqual(1, [c[0] for c in banc.host.calls].count("merge"))
        self.assertEqual(1, len(banc.orch.started))
        self.assertEqual(1, len(banc.host.pulls))
        self.assertEqual("done", banc.store.load_run("q1")["status"])

    def test_run_en_attente_d_un_worker_reprend_sur_l_etat_relu(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 7, "Add a wishlist")
        banc.orch.script("developer", [{"silent": True}])
        run = banc.run("quick", banc.state("quick", "q1", issue=7))
        self.assertEqual("waiting", banc.play(run))

        worker = banc.orch.started[0]["worker"]
        unit = banc.orch.started[0]["prompt"].split("--unit ")[1].split()[0]
        banc.orch.send("run:q1", "report", {**done("late report"), "unit": unit}, worker)
        self.assertEqual("done", banc.play(banc.reload("quick", "q1")))

        self.assertEqual(1, len(banc.orch.started))
        self.assertEqual("merged", next(iter(banc.host.pulls.values())).state)


class TestDashboard(unittest.TestCase):
    def test_le_dashboard_lit_ce_que_le_moteur_ecrit(self):
        with tempfile.TemporaryDirectory() as folder:
            db = str(Path(folder) / "runwright.db")
            banc = BancSansCi(db)
            banc.host.add_issue(PROJECT, 7, "Add a wishlist", milestone="v1")
            banc.store.save_mission({"id": "mi1", "project": PROJECT, "milestone": "v1",
                                     "captain": f"captain:{PROJECT}:v1", "status": "active"})
            banc.orch.script("architect", [done("plan written")])
            run = banc.run("build", banc.state("build", "b1", issue=7, mode="assisted", mission="v1",
                                                owner=f"captain:{PROJECT}:v1"))
            self.assertEqual("escalated", banc.play(run))

            server = make_server(db, 0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_address[1]}"
                detail = self._get(base, "/api/run/b1")
                overview = self._get(base, "/api/overview")
                missions = self._get(base, "/api/missions")
            finally:
                banc.store.close()
                server.shutdown()
                server.server_close()
                thread.join()

        started = [e["node"] for e in detail["events"] if e["kind"] == "node_started"]
        self.assertEqual(["home_worktree", "plan", "plan_gate"], started)
        resultats = [(e["node"], e["data"]["result"]) for e in detail["events"] if e["kind"] == "node_result"]
        self.assertEqual([("home_worktree", "ok"), ("plan", "done")], resultats)
        self.assertEqual([("plan", "done", "plan written")],
                         [(r["node"], r["result"], r["summary"]) for r in detail["reports"]])
        self.assertEqual("gate.plan", detail["escalation"]["cause"])
        self.assertEqual("plan_gate", detail["escalation"]["node"])
        self.assertEqual("escalated", detail["run"]["status"])
        self.assertEqual(f"captain:{PROJECT}:v1", detail["run"]["owner"])
        self.assertEqual("b1", overview["escalations"][0]["run"])
        self.assertEqual(["b1"], [r["id"] for r in missions["missions"][0]["runs"]])

    def test_la_demo_ecrit_des_donnees_de_la_forme_du_moteur(self):
        with tempfile.TemporaryDirectory() as folder:
            db = str(Path(folder) / "demo.db")
            demo.seed(db)
            store = SqliteStore(db)
            banc = BancSansCi()
            for state in store.runs():
                RunState(**state)  # la même forme que celle sérialisée par le moteur
                nodes = banc.workflow(state["workflow"]).nodes
                for event in store.events(state["id"]):
                    if event["kind"] in ("node_started", "node_result", "gate"):
                        self.assertIn(event["node"], nodes, f"{state['id']}: {event['kind']}")
            store.close()

    def _get(self, base, path):
        with urllib.request.urlopen(base + path) as response:
            return json.loads(response.read())


if __name__ == "__main__":
    unittest.main()
