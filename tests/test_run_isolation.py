"""Reproduction of bdridi/runwright#3: two parallel runs of the same project share their ports.

Nothing tells apart two live runs of a project: neither a slot, nor a port range, nor an environment variable
passed to the proof. Their e2e servers (8788, 8789 on bakery) step on each other.
"""

import os
import unittest
from types import SimpleNamespace
from unittest import mock

from runwright import actions
from tests.test_launch import PROJECT, make_ports
from runwright.launch import launch


def _isolation_of(state: dict) -> tuple:
    """The slot and the port base the launch gave the run (absent today)."""
    context = state["context"]
    return context.get("slot"), context.get("port_base")


class ParallelRunIsolationTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_issue(PROJECT, 165, "First", type="Task")
        self.ports.code_host.add_issue(PROJECT, 166, "Second", type="Task")

    def test_two_live_runs_of_a_project_each_have_their_slot_and_port_range(self):
        first = self.ports.store.load_run(launch(self.ports, self.config, "quick", PROJECT, issue=165))
        second = self.ports.store.load_run(launch(self.ports, self.config, "quick", PROJECT, issue=166))
        slot_a, base_a = _isolation_of(first)
        slot_b, base_b = _isolation_of(second)
        self.assertIsNotNone(slot_a, "a launched run has no slot")
        self.assertIsNotNone(base_a, "a launched run has no port base")
        self.assertNotEqual(slot_a, slot_b)
        self.assertNotEqual(base_a, base_b)


class IsolatedProofTest(unittest.TestCase):
    def _proof_env(self, slot: int, port_base: int) -> dict:
        """The environment the proof of a run receives (the process one when nothing is passed)."""
        state = SimpleNamespace(id=f"build-{slot}", project="acme/app", issue=slot, family="building",
                                context={"slot": slot, "port_base": port_base,
                                         "repos": {"app": {"worktree": f"/wt{slot}"}}})
        ctx = SimpleNamespace(state=state, ports=SimpleNamespace(), config={"proof": {"command": "make e2e"}},
                              repo={"name": "app", "path": "/repo"})
        with mock.patch.object(actions, "_run", return_value=(0, "")) as run:
            actions.proof(ctx)
        return run.call_args.kwargs.get("env") or dict(os.environ)

    def test_the_proof_receives_the_slot_and_port_base_of_its_run(self):
        env = self._proof_env(slot=1, port_base=20020)
        self.assertEqual("1", env.get("RUNWRIGHT_RUN_SLOT"))
        self.assertEqual("20020", env.get("RUNWRIGHT_PORT_BASE"))

    def test_two_parallel_proofs_do_not_receive_the_same_port_environment(self):
        self.assertNotEqual(self._proof_env(1, 20020).get("RUNWRIGHT_PORT_BASE"),
                            self._proof_env(2, 20040).get("RUNWRIGHT_PORT_BASE"))


if __name__ == "__main__":
    unittest.main()
