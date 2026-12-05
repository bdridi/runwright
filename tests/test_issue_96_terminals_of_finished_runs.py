"""Reproduction de #96 : les terminaux d'un run fini et de ses agents restent ouverts dans Orca.

`qualify-94-4b81` (0.24.1) : trois workers (product, architect, product) rendent leur rapport, le run finit `done`,
et ni leurs terminaux ni celui du run (créé `--keep-open`) ne sont fermés. `Run._stop_workers` n'arrête que les
workers qui n'ont pas encore rendu leur rapport (`unit["result"] is None`), et rien ne ferme le terminal du run.
"""

import unittest

from runwright.launch import launch
from tests import test_cli
from tests.test_cli import PROJECT


class TestTerminauxDUnRunFini(unittest.TestCase):
    def setUp(self):
        """Le banc de `tests/test_cli.py` (fakes, maison temporaire), sans hériter de ses tests."""
        self.banc = test_cli.CliTest()
        self.banc.setUp()
        self.addCleanup(self.banc.doCleanups)
        self.ports, self.config, self.call = self.banc.ports, self.banc.config, self.banc.call

    def _joue_un_shape_jusqu_au_bout(self) -> str:
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.orchestrator.script("product", [{"result": "done", "summary": "ready"}])
        self.ports.orchestrator.script("architect", [{"result": "agreed", "summary": "S"}])
        terminal = self.ports.store.load_run(run_id)["context"]["terminal"]
        code, out, err = self.call("run", run_id, env={"ORCA_TERMINAL_HANDLE": terminal})
        self.assertEqual((code, self.ports.store.load_run(run_id)["status"]), (0, "done"), out + err)
        return run_id

    def test_un_run_done_arrete_tous_ses_workers_meme_ceux_qui_ont_rendu_leur_rapport(self):
        self._joue_un_shape_jusqu_au_bout()
        orch = self.ports.orchestrator
        started = [w["worker"] for w in orch.started]
        self.assertEqual(len(started), 2)
        self.assertEqual(sorted(orch.stopped), sorted(started),
                         "the workers of a done run are never stopped: their agent terminals stay open in Orca")

    def test_un_run_done_ferme_son_propre_terminal(self):
        run_id = self._joue_un_shape_jusqu_au_bout()
        terminal = self.ports.store.load_run(run_id)["context"]["terminal"]
        self.assertIn(terminal, self.ports.orchestrator.closed,
                      "the --keep-open terminal of a done run is never closed")
