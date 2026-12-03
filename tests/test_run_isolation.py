"""Reproduction de bdridi/runwright#3 : deux runs parallèles d'un même projet partagent leurs ports.

Rien ne distingue deux runs vivants d'un projet : ni slot, ni plage de ports, ni variable d'environnement
transmise à la preuve. Leurs serveurs d'e2e (8788, 8789 sur anti-murphy) se marchent dessus.
"""

import os
import unittest
from types import SimpleNamespace
from unittest import mock

from runwright import actions
from tests.test_launch import PROJECT, make_ports
from runwright.launch import launch


def _isolation_of(state: dict) -> tuple:
    """Le slot et la base de ports que le lancement a donnés au run (absents aujourd'hui)."""
    context = state["context"]
    return context.get("slot"), context.get("port_base")


class IsolationDesRunsParallelesTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_issue(PROJECT, 165, "First", type="Task")
        self.ports.code_host.add_issue(PROJECT, 166, "Second", type="Task")

    def test_deux_runs_vivants_du_meme_projet_ont_chacun_leur_slot_et_leur_plage_de_ports(self):
        first = self.ports.store.load_run(launch(self.ports, self.config, "quick", PROJECT, issue=165))
        second = self.ports.store.load_run(launch(self.ports, self.config, "quick", PROJECT, issue=166))
        slot_a, base_a = _isolation_of(first)
        slot_b, base_b = _isolation_of(second)
        self.assertIsNotNone(slot_a, "a launched run has no slot")
        self.assertIsNotNone(base_a, "a launched run has no port base")
        self.assertNotEqual(slot_a, slot_b)
        self.assertNotEqual(base_a, base_b)


class PreuveIsoleeTest(unittest.TestCase):
    def _proof_env(self, slot: int, port_base: int) -> dict:
        """L'environnement que la preuve d'un run reçoit (celui du processus quand rien n'est passé)."""
        state = SimpleNamespace(id=f"build-{slot}", project="acme/app", issue=slot, family="building",
                                context={"slot": slot, "port_base": port_base,
                                         "repos": {"app": {"worktree": f"/wt{slot}"}}})
        ctx = SimpleNamespace(state=state, ports=SimpleNamespace(), config={"proof": {"command": "make e2e"}},
                              repo={"name": "app", "path": "/repo"})
        with mock.patch.object(actions, "_run", return_value=(0, "")) as run:
            actions.proof(ctx)
        return run.call_args.kwargs.get("env") or dict(os.environ)

    def test_la_preuve_recoit_le_slot_et_la_base_de_ports_de_son_run(self):
        env = self._proof_env(slot=1, port_base=20020)
        self.assertEqual("1", env.get("RUNWRIGHT_RUN_SLOT"))
        self.assertEqual("20020", env.get("RUNWRIGHT_PORT_BASE"))

    def test_deux_preuves_paralleles_ne_recoivent_pas_le_meme_environnement_de_ports(self):
        self.assertNotEqual(self._proof_env(1, 20020).get("RUNWRIGHT_PORT_BASE"),
                            self._proof_env(2, 20040).get("RUNWRIGHT_PORT_BASE"))


if __name__ == "__main__":
    unittest.main()
