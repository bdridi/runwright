"""Tests du chiffrage des sessions : workers d'un run, pilotage, shaping interactif, journaux étrangers."""

import os
import tempfile
import unittest
from pathlib import Path

from runwright import costs
from runwright.adapters.sqlite_store import SqliteStore
from tests.test_transcripts import answer, tool_result, user, write_journal

WORKER_PROMPT = ("You are working inside Orca, a multi-agent IDE.\nLoad the skill /runwright:developer and play the role "
                 "developer.\n\n  runwright report --run build-7 --unit build-7:code:2:api --result <result>")
FIRST_MATE_PROMPT = ("Load the skill /runwright:first-mate. You are the first-mate of this machine. "
                     "Your mailbox address is first-mate. Check it now with `runwright check`, then go back to sleep.")
CAPTAIN_PROMPT = ("Load the skill /runwright:captain. You are the captain of mission m1: project acme/app, milestone "
                  "'CAP-1'. Your mailbox address is captain:acme/app:CAP-1. Read your orders in the milestone's "
                  "description, then distribute its issues.")
SHAPE_PROMPT = "<command-message>runwright:shape</command-message>\n<command-name>/runwright:shape</command-name>"


def run_state(run_id, mode="autopilot"):
    return {"id": run_id, "workflow": "build", "family": "building", "project": "acme/app", "issue": 7,
            "request": None, "mission": None, "owner": "first-mate", "mode": mode, "node": "code",
            "status": "running", "passes": {}, "context": {}, "waiting": None, "history": []}


class CostsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.store.save_run(run_state("build-7"))

    def collect(self):
        return costs.collect(self.store, self.root, since=0)

    def journal(self, name, records):
        return write_journal(self.root / "-w" / f"{name}.jsonl", records)

    def test_un_worker_est_chiffre_sur_son_run_son_unite_et_son_role(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z", output=1_000),
                            answer("m2", "2026-12-01T10:05:00Z", output=1_000)])
        self.assertEqual(self.collect(), ["costed w1.jsonl (run:build-7)"])
        (row,) = self.store.costs("build-7")
        self.assertEqual((row["unit"], row["node"], row["role"], row["model"], row["day"]),
                         ("build-7:code:2:api", "code", "developer", "claude-sonnet-5-5", "2026-12-01"))
        self.assertEqual((row["tokens_in"], row["tokens_out"], row["cache_read"], row["responses"]), (2, 2_000, 200, 2))
        self.assertAlmostEqual(row["usd"], (2 * 2.00 + 2_000 * 10.00 + 200 * 0.10) / 1e6)
        self.assertEqual(row["at"], "2026-12-01T10:05:00Z")

    def test_une_ligne_par_modele_et_par_jour(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T23:59:00Z"),
                            answer("m2", "2026-12-02T00:01:00Z"), answer("m3", "2026-12-02T00:02:00Z", model="claude-opus-5-5")])
        self.collect()
        rows = sorted((r["day"], r["model"]) for r in self.store.costs("build-7"))
        self.assertEqual(rows, [("2026-12-01", "claude-sonnet-5-5"), ("2026-12-02", "claude-opus-5-5"),
                                ("2026-12-02", "claude-sonnet-5-5")])

    def test_un_modele_sans_prix_garde_ses_tokens_et_n_a_pas_de_dollar(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z", model="claude-fable-5-2")])
        self.collect()
        (row,) = self.store.costs("build-7")
        self.assertIsNone(row["usd"])
        self.assertEqual(row["tokens_out"], 10)

    def test_un_journal_inchange_n_est_pas_relu_et_un_journal_qui_grandit_est_rechiffre(self):
        path = self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z")])
        self.collect()
        self.assertEqual(self.collect(), [])
        write_journal(path, [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z"), answer("m2", "2026-12-01T10:01:00Z")])
        os.utime(path, (path.stat().st_mtime + 5, path.stat().st_mtime + 5))
        self.assertEqual(self.collect(), ["costed w1.jsonl (run:build-7)"])
        self.assertEqual(self.store.costs("build-7")[0]["responses"], 2)

    def test_le_premier_mate_et_un_captain_sont_du_pilotage_sans_run(self):
        self.journal("fm", [user(FIRST_MATE_PROMPT), answer("m1", "2026-12-01T10:00:00Z")])
        self.journal("cap", [user(CAPTAIN_PROMPT), answer("m2", "2026-12-01T10:00:00Z")])
        self.collect()
        rows = {r["agent"]: r for r in self.store.costs()}
        self.assertEqual(set(rows), {"first-mate", "captain:acme/app:CAP-1"})
        self.assertIsNone(rows["first-mate"]["run_id"])
        self.assertEqual((rows["first-mate"]["role"], rows["captain:acme/app:CAP-1"]["role"]), ("first-mate", "captain"))

    def test_un_journal_etranger_est_range_une_fois_et_jamais_chiffre(self):
        path = self.journal("other", [user("fix the login page"), answer("m1", "2026-12-01T10:00:00Z")])
        self.assertEqual(self.collect(), [])
        self.assertEqual(self.store.cost_session(str(path))["owner"], "")
        self.assertEqual(self.store.costs(), [])

    def test_un_worker_d_un_run_inconnu_est_etranger(self):
        self.journal("w1", [user(WORKER_PROMPT.replace("build-7", "ghost-1")), answer("m1", "2026-12-01T10:00:00Z")])
        self.collect()
        self.assertEqual(self.store.costs(), [])

    def test_par_defaut_les_journaux_d_avant_le_premier_run_sont_ignores(self):
        old = self.journal("old", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z")])
        os.utime(old, (1_000, 1_000))
        self.journal("new", [user(WORKER_PROMPT), answer("m2", "2026-12-01T10:00:00Z")])
        self.assertEqual(costs.collect(self.store, self.root), ["costed new.jsonl (run:build-7)"])

    def test_un_journal_sans_premier_message_sera_range_plus_tard(self):
        path = self.journal("w1", [])
        self.collect()
        self.assertIsNone(self.store.cost_session(str(path)))

    def test_le_shaping_interactif_donne_a_chaque_run_sa_tranche_jusqu_a_son_publish(self):
        self.store.save_run(run_state("shape-a", mode="interactive"))
        self.store.save_run(run_state("shape-b", mode="interactive"))
        self.journal("director", [
            user(SHAPE_PROMPT, "2026-12-01T10:00:00Z"),
            answer("m1", "2026-12-01T10:01:00Z"),
            tool_result("Workspace shape-a on branch runwright/shape-a-x.", "2026-12-01T10:02:00Z"),
            answer("m2", "2026-12-01T10:10:00Z"),
            tool_result("Run shape-a done. Published 1 issue(s):", "2026-12-01T10:20:00Z"),
            answer("m3", "2026-12-01T10:21:00Z"),
            tool_result("Workspace shape-b on branch runwright/shape-b-y.", "2026-12-01T10:22:00Z"),
            answer("m4", "2026-12-01T10:30:00Z"),
            tool_result("Run shape-b done. Published 2 issue(s):", "2026-12-01T10:40:00Z"),
            answer("m5", "2026-12-01T10:50:00Z")])  # la conversation continue après : à personne
        self.collect()
        self.assertEqual([r["responses"] for r in self.store.costs("shape-a")], [2])
        self.assertEqual([r["responses"] for r in self.store.costs("shape-b")], [2])
        self.assertEqual(self.store.costs("shape-a")[0]["role"], "director")

    def test_un_shaping_pas_encore_publie_court_jusqu_a_maintenant(self):
        self.store.save_run(run_state("shape-a", mode="interactive"))
        self.journal("director", [user(SHAPE_PROMPT, "2026-12-01T10:00:00Z"), answer("m1", "2026-12-01T10:01:00Z"),
                                  tool_result("Workspace shape-a on branch runwright/x.", "2026-12-01T10:02:00Z"),
                                  answer("m2", "2026-12-01T10:10:00Z")])
        self.collect()
        self.assertEqual([r["responses"] for r in self.store.costs("shape-a")], [2])


class SondeTest(unittest.TestCase):
    def test_la_sonde_du_monitor_chiffre_le_dossier_regle_et_rien_sans_reglage(self):
        from types import SimpleNamespace
        from runwright import monitor
        root = Path(tempfile.mkdtemp())
        store = SqliteStore(":memory:")
        self.addCleanup(store.close)
        store.save_run(run_state("build-7"))
        write_journal(root / "-w" / "w1.jsonl", [user(WORKER_PROMPT), answer("m1", "2099-01-01T00:00:00Z")])
        ports = SimpleNamespace(store=store)
        self.assertEqual(monitor.probe_costs(ports, {}, None), [])
        self.assertEqual(monitor.probe_costs(ports, {"costs": {"transcripts": str(root)}}, None),
                         ["costed w1.jsonl (run:build-7)"])
        self.assertIn(monitor.probe_costs, monitor.PROBES)


class BudgetTest(unittest.TestCase):
    def setUp(self):
        from runwright.launch import start_mission
        from tests.test_launch import ORDERS, PROJECT, make_ports
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)  # budget de 20 USD
        self.mission = start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.captain = f"captain:{PROJECT}:CAP-1"
        self.ports.store.save_run({**run_state("build-1"), "mission": self.mission})

    def spend(self, usd, source="w1"):
        self.ports.store.replace_costs(source, [{"run_id": "build-1", "day": "2026-12-01", "usd": usd}])

    def probe(self):
        from runwright import monitor
        return monitor.probe_budgets(self.ports, self.config, None)

    def facts(self):
        return [m.body["fact"] for m in self.ports.orchestrator.messages_to(self.captain, "fact")]

    def test_le_depense_suit_les_couts_de_la_mission(self):
        self.spend(3.5)
        self.ports.store.replace_costs("cap", [{"agent": self.captain, "day": "2026-12-01", "usd": 0.5}])
        self.probe()
        self.assertAlmostEqual(self.ports.store.mission(self.mission)["spent_usd"], 4.0)
        self.assertEqual(self.facts(), [])

    def test_le_captain_est_prevenu_une_fois_a_80_pourcent_puis_une_fois_au_budget(self):
        self.spend(16.5)
        self.assertEqual(self.probe(), [f"sent mission.budget_warning to {self.captain}"])
        self.probe()
        self.spend(20.1)
        self.probe()
        self.probe()
        self.assertEqual(self.facts(), ["mission.budget_warning", "mission.budget_spent"])

    def test_une_mission_fermee_n_est_plus_suivie(self):
        from runwright.launch import close_mission
        from tests.test_launch import PROJECT
        close_mission(self.ports, PROJECT, "CAP-1")
        self.spend(30)
        self.assertEqual(self.probe(), [])


if __name__ == "__main__":
    unittest.main()
