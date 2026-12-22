"""Reproduction of #96: the terminals of a finished run and of its agents stay open.

`qualify-94-4b81` (0.24.1): three workers (product, architect, product) return their report, the run ends `done`,
and neither their terminals nor the run's one (created `--keep-open`) are closed. `Run._stop_workers` only stops the
workers that have not returned their report yet (`unit["result"] is None`), and nothing closes the run's terminal.
"""

import unittest
from unittest import mock

from runwright import launch as launching
from runwright.engine import Run, RunState
from runwright.launch import launch
from tests import test_cli
from tests.test_cli import PROJECT


class TestTerminalsOfAFinishedRun(unittest.TestCase):
    def setUp(self):
        """The bench of `tests/test_cli.py` (fakes, temporary home), without inheriting its tests."""
        self.bench = test_cli.CliTest()
        self.bench.setUp()
        self.addCleanup(self.bench.doCleanups)
        self.ports, self.config, self.call = self.bench.ports, self.bench.config, self.bench.call

    def _plays_a_shape_to_the_end(self) -> str:
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.sessions.script("product", [{"result": "done", "summary": "ready"}])
        self.ports.sessions.script("architect", [{"result": "agreed", "summary": "S"}])
        terminal = self.ports.store.load_run(run_id)["context"]["terminal"]
        code, out, err = self.call("run", run_id, env={"RUNWRIGHT_SESSION": terminal})
        self.assertEqual((code, self.ports.store.load_run(run_id)["status"]), (0, "done"), out + err)
        return run_id

    def test_a_done_run_stops_all_its_workers_even_those_that_reported(self):
        self._plays_a_shape_to_the_end()
        sessions = self.ports.sessions
        started = [w["worker"] for w in sessions.started]
        self.assertEqual(len(started), 2)
        self.assertEqual(sorted(sessions.stopped), sorted(started),
                         "the workers of a done run are never stopped: their agent terminals stay open")

    def test_a_done_run_closes_its_own_terminal(self):
        run_id = self._plays_a_shape_to_the_end()
        terminal = self.ports.store.load_run(run_id)["context"]["terminal"]
        self.assertIn(terminal, self.ports.sessions.closed,
                      "the --keep-open terminal of a done run is never closed")


class TestCleanupSafeguards(unittest.TestCase):
    """The end-of-run cleanup only closes what is surely its own, and only when the run is `done`."""

    def setUp(self):
        self.bench = test_cli.CliTest()
        self.bench.setUp()
        self.addCleanup(self.bench.doCleanups)
        self.ports, self.config, self.call = self.bench.ports, self.bench.config, self.bench.call

    def _plays_a_shape(self, env_terminal, gates: dict | None = None) -> tuple[str, str]:
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea", gates=gates)
        self.ports.sessions.script("product", [{"result": "done", "summary": "ready"}])
        self.ports.sessions.script("architect", [{"result": "agreed", "summary": "S"}])
        terminal = self.ports.store.load_run(run_id)["context"]["terminal"]
        env = {"RUNWRIGHT_SESSION": terminal if env_terminal is None else env_terminal}
        self.call("run", run_id, env=env)
        return run_id, terminal

    def _cleanup(self, run_id: str) -> list[dict]:
        return [event["data"] for event in self.ports.store.events(run_id, "teardown")]

    def test_launched_from_another_terminal_none_is_closed_and_it_is_noted(self):
        for foreign in ("term_first_mate", ""):
            with self.subTest(env=foreign):
                run_id, terminal = self._plays_a_shape(foreign)
                self.assertEqual(self.ports.sessions.closed, [])
                self.assertEqual(self._cleanup(run_id)[0]["terminal"],
                                 {"terminal": terminal, "closed": False, "reason": "not the run's terminal"})

    def test_a_worker_impossible_to_stop_prevents_neither_the_others_nor_the_close(self):
        sessions = self.ports.sessions
        real_stop = sessions.stop_worker

        def stops_except_w1(worker):
            if worker == "w1":
                raise RuntimeError("stop_unknown")
            real_stop(worker)

        sessions.stop_worker = stops_except_w1
        run_id, terminal = self._plays_a_shape(None)
        self.assertEqual(sessions.closed, [terminal])
        self.assertEqual(self._cleanup(run_id)[0]["failed"], {"w1": "stop_unknown"})

    def _crashed(self, worker: str | None) -> str:
        """A run whose process died; `worker` is the one its saved state awaits, `w1` the one its journal names."""
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.sessions.script("product", [{"silent": True}, {"silent": True}])
        self._runs(run_id)
        state = self.ports.store.load_run(run_id)
        state["waiting"]["units"][0]["worker"] = worker
        self.ports.store.save_run({**state, "status": "failed"})
        return run_id

    def _runs(self, run_id: str) -> None:
        play = Run.play
        with mock.patch.object(Run, "play", lambda run: play(run, wait=False)):
            self.call("run", run_id)

    def test_a_crashed_run_waits_again_for_its_worker_and_starts_no_other_beside_it(self):
        self._runs(self._crashed("w1"))
        self.assertEqual((len(self.ports.sessions.started), self.ports.sessions.stopped), (1, []))

    def test_a_worker_the_crashed_run_had_not_noted_is_stopped_before_the_next_one_starts(self):
        run_id = self._crashed(None)
        started_when_stopped, stop = [], self.ports.sessions.stop_worker
        self.ports.sessions.stop_worker = lambda worker: started_when_stopped.append(len(self.ports.sessions.started)) or stop(worker)
        self._runs(run_id)
        self.assertEqual((self.ports.sessions.stopped, started_when_stopped), (["w1"], [1]))
        self.assertEqual(len(self.ports.sessions.started), 2)

    def test_the_workers_the_saved_state_awaits_are_spared_the_relay_and_the_consulted_one_too(self):
        run_id = self._crashed("asker")
        for worker in ("asker", "relay", "consulted"):
            self.ports.store.append(run_id, "worker_started", "frame", {"worker": worker})
        state = self.ports.store.load_run(run_id)
        state["waiting"]["units"][0]["relay"] = {"worker": "relay", "ask_id": "q1", "role": "architect", "active_at": 0,
                                                 "nudges": 0}
        state["waiting"]["consult"] = {"worker": "consulted", "role": "architect", "unit": "u"}
        launching.stop_lost_workers(self.ports, RunState(**state))
        self.assertEqual(self.ports.sessions.stopped, ["w1"])

    def test_a_parked_run_closes_nothing(self):
        run_id, _ = self._plays_a_shape(None, gates={"ready": "park"})
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "parked")
        self.assertEqual((self.ports.sessions.closed, self._cleanup(run_id)), ([], []))
