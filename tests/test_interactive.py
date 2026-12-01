"""Tests du shaping interactif : tour du product dans la session, consultation de l'architect, gate, attach, reprise."""

import contextlib
import io
import unittest

from adze import attach, cli
from adze.launch import LaunchRefused, launch
from tests.test_e2e import PROJECT, Banc, done
from tests.test_launch import make_ports

DRAFTS = [{"key": "A", "title": "Store the wishlist", "body": "Table", "type": "Feature", "size": "S",
           "milestone": "v1", "spec": "features/wishlist.md"}]
SESSION = "session:s1"


def interactive_run(banc, run_id="s1"):
    state = banc.state("shape", run_id, request="A wishlist")
    state.context["interactive"] = True
    state.owner = f"session:{run_id}"
    return banc.run("shape", state)


def turn_key(banc, index=-1):
    return banc.orch.messages_to(SESSION, "turn")[index].body["unit"]


def session_reports(banc, key, **data):
    banc.orch.send("run:s1", "report", {"result": "done", "summary": "framed", "unit": key,
                                        "data": {"drafts": DRAFTS, **data}}, "session")


class TestShapingInteractif(unittest.TestCase):
    def setUp(self):
        self.banc = Banc()
        self.addCleanup(self.banc.store.close)

    def test_le_tour_du_product_est_depose_pour_la_session_sans_worker(self):
        run = interactive_run(self.banc)

        self.assertEqual("waiting", self.banc.play(run))

        turn = self.banc.orch.messages_to(SESSION, "turn")[0].body
        self.assertIn("play the role product", turn["prompt"])
        self.assertIn(f"--unit {turn['unit']}", turn["prompt"])
        self.assertEqual([], [w for w in self.banc.orch.started if w["role"] == "product"])

    def test_shape_interactif_complet_avec_consultation_revise_puis_approve(self):
        banc = self.banc
        banc.orch.script("architect", [done("S is enough"), {"result": "agreed", "summary": "size S"},
                                       {"result": "agreed", "summary": "size S, still"}])
        run = interactive_run(banc)
        banc.play(run)
        key = turn_key(banc)

        # la session consulte l'architect pendant la conversation : le run relaie à un worker architect
        banc.orch.ask("run:s1", {"to": "architect", "question": "Is it S?", "ask_id": "a1", "unit": key}, "session")
        banc.play(run)
        self.assertEqual([("session:s1", "a1", "S is enough")], banc.orch.answers)
        self.assertEqual("S is enough", banc.orch.messages_to(SESSION, "answer")[0].body["answer"])

        # fin du tour product ; le nœud architect joue en worker ; le gate va à la session, même en autopilot
        session_reports(banc, key)
        self.assertEqual("escalated", banc.play(run))
        self.assertEqual(["architect", "architect"], [w["role"] for w in banc.orch.started])
        self.assertEqual("gate.ready", banc.orch.messages_to(SESSION, "escalation")[0].body["cause"])
        self.assertEqual([], banc.orch.messages_to("first-mate", "escalation"))

        # revise : le product rejoue dans la session, avec l'instruction dans le prompt du tour
        banc.remedy("s1", remedy="revise", instruction="Cut the sharing part")
        self.assertEqual("waiting", banc.play(run))
        second = banc.orch.messages_to(SESSION, "turn")[1].body
        self.assertIn("Cut the sharing part", second["prompt"])
        session_reports(banc, second["unit"])
        self.assertEqual("escalated", banc.play(run))

        banc.remedy("s1", remedy="approve")
        self.assertEqual("done", banc.play(run))
        self.assertEqual("merged", next(iter(banc.host.pulls.values())).state)
        self.assertEqual(["A"], list(banc.store.load_run("s1")["context"]["published"]))
        for address in ("first-mate", SESSION):  # run.done part au propriétaire normal ET à la session
            self.assertEqual(["run.done"], [m.body["fact"] for m in banc.orch.messages_to(address, "fact")])

    def test_un_run_non_interactif_saute_toujours_le_gate_en_autopilot(self):
        banc = self.banc
        banc.orch.script("product", [done("drafted", drafts=DRAFTS)])
        banc.orch.script("architect", [{"result": "agreed", "summary": "ok"}])
        run = banc.run("shape", banc.state("shape", "s2", request="A wishlist"))

        self.assertEqual("done", banc.play(run))
        self.assertEqual([], banc.orch.messages_to(SESSION, "turn"))


class TestAttach(unittest.TestCase):
    def setUp(self):
        self.banc = Banc()
        self.addCleanup(self.banc.store.close)
        self.run = interactive_run(self.banc)
        self.banc.play(self.run)

    def attach(self, **options):
        return "\n".join(attach.attach(self.banc.ports, "s1", **options))

    def test_attach_montre_le_prompt_du_tour_l_acquitte_et_dit_quoi_faire(self):
        text = self.attach()

        self.assertIn("Your turn as the product", text)
        self.assertIn("adze report --run s1", text)
        self.assertIn("--to architect", text)
        self.assertIn("adze attach s1 --wait", text)
        self.assertFalse(self.banc.orch.has_unread(SESSION))

    def test_attach_montre_au_gate_l_avis_de_l_architect_et_les_drafts(self):
        banc = self.banc
        banc.orch.script("architect", [{"result": "agreed", "summary": "size S, no ADR"}])
        key = turn_key(banc)
        self.attach()
        session_reports(banc, key)
        banc.play(self.run)

        text = self.attach()

        self.assertIn("Gate ready", text)
        self.assertIn("size S, no ADR", text)
        self.assertIn("Store the wishlist", text)
        self.assertIn("adze remedy s1 approve", text)
        self.assertIn("revise --instruction", text)

    def test_attach_avec_wait_attend_le_prochain_message(self):
        self.attach()
        banc = self.banc
        banc.orch.on_timeout = lambda: banc.orch.send(SESSION, "answer", {"ask_id": "a9", "answer": "yes"}, "run:s1")

        text = self.attach(wait=True, timeout=1)

        self.assertIn("Answer to your question a9", text)

    def test_attach_refuse_un_run_non_interactif(self):
        self.banc.play(self.banc.run("shape", self.banc.state("shape", "s3", request="x")))
        with self.assertRaises(ValueError):
            attach.attach(self.banc.ports, "s3")

    def test_reprise_apres_fermeture_de_la_session_le_tour_est_remontre_sans_etre_redepose(self):
        self.attach()  # la session lit le tour (acquitté), puis se ferme

        reprise = interactive_reloaded(self.banc)
        self.banc.play(reprise)
        text = self.attach()

        self.assertIn("Still waiting for you", text)
        self.assertIn("Your turn as the product", text)
        self.assertEqual(1, len(self.banc.orch.messages_to(SESSION, "turn")))


def interactive_reloaded(banc):
    return banc.reload("shape", "s1")


class TestLancementInteractif(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)

    def test_launch_interactive_pose_le_contexte_le_proprietaire_et_ouvre_la_boite(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="A wishlist", interactive=True)

        state = self.ports.store.load_run(run_id)
        self.assertTrue(state["context"]["interactive"])
        self.assertEqual(f"session:{run_id}", state["owner"])
        self.assertIn(f"session:{run_id}", self.ports.orchestrator.opened)

    def test_launch_interactive_refuse_un_workflow_de_building(self):
        self.ports.code_host.add_issue(PROJECT, 42, "Fix it")
        with self.assertRaises(LaunchRefused) as raised:
            launch(self.ports, self.config, "quick", PROJECT, issue=42, interactive=True)
        self.assertIn("only shaping can be interactive", str(raised.exception))

    def test_la_cli_attach_affiche_ce_que_le_run_attend(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="A wishlist", interactive=True)
        self.ports.orchestrator.send(f"session:{run_id}", "turn", {"prompt": "Frame it", "unit": "u1", "node": "frame",
                                                                    "cwd": "/w", "role": "product"}, f"run:{run_id}")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["attach", run_id], wiring=lambda _dir: (self.ports, self.config))

        self.assertEqual(0, code)
        self.assertIn("Frame it", out.getvalue())


if __name__ == "__main__":
    unittest.main()
