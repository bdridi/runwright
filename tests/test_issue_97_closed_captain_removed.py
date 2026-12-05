"""Reproduction de #97 : le captain d'une mission close n'est jamais retiré.

Sur la machine (0.24.1), après `runwright mission close` : la ligne `agents` du captain reste (statut `closed`), le
dashboard la liste à côté du first-mate, le terminal `captain Stabilisation` est toujours ouvert dans Orca et sa boîte
(`orca-boxes.json`) n'est jamais rendue. Les terminaux remplacés du first-mate, du monitor et du dashboard restent
aussi ouverts à côté des nouveaux.
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from runwright import machine
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard.server import overview
from runwright.engine import Ports
from runwright.launch import close_mission, start_mission
from tests.test_launch import ORDERS, PROJECT, make_ports

CAPTAIN = "captain:acme/app:CAP-1"


class TestCaptainDUneMissionClose(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.terminal = next(a["terminal"] for a in self.ports.store.agents() if a["name"] == CAPTAIN)

    def test_clore_la_mission_ferme_le_terminal_du_captain(self):
        close_mission(self.ports, PROJECT, "CAP-1")
        self.assertIn(self.terminal, self.ports.orchestrator.closed,
                      "close_mission leaves the captain's terminal (and its Claude session) open")

    def test_clore_la_mission_rend_la_boite_du_captain(self):
        close_mission(self.ports, PROJECT, "CAP-1")
        self.assertNotIn(CAPTAIN, self.ports.orchestrator.boxes,
                         "close_mission never releases the captain's mailbox")


class TestDashboardApresCloture(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.base = str(Path(dossier.name) / "runwright.db")
        ports, self.config = make_ports()
        ports.store.close()
        self.ports = Ports(ports.code_host, FakeOrchestrator(), SqliteStore(self.base), self.config)
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)

    def test_le_dashboard_ne_liste_plus_le_captain_d_une_mission_close(self):
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        close_mission(self.ports, PROJECT, "CAP-1")
        connexion = sqlite3.connect(f"file:{self.base}?mode=ro", uri=True)
        connexion.row_factory = sqlite3.Row
        self.addCleanup(connexion.close)
        agents = [agent["name"] for agent in overview(connexion)["agents"]]
        self.assertNotIn(CAPTAIN, agents, "the dashboard still lists the captain of a closed mission as an agent")


class OrchestrateurOuLAncienTerminalSembleMort(FakeOrchestrator):
    """Orca ne voit plus le terminal inscrit (`terminal_alive` faux) alors qu'il reste ouvert à l'écran."""

    def terminal_alive(self, terminal):
        return terminal != "term-ancien"


class TestTerminalMachineRemplace(unittest.TestCase):
    def setUp(self):
        ports, _ = make_ports()
        self.ports = Ports(ports.code_host, OrchestrateurOuLAncienTerminalSembleMort(), ports.store, ports.config)
        self.addCleanup(self.ports.store.close)

    def test_un_terminal_remplace_est_ferme(self):
        self.ports.store.save_agent("monitor", "term-ancien", "running")
        machine.ensure_terminal(self.ports, "monitor", machine.MONITOR_COMMAND, "")
        self.assertIn("term-ancien", self.ports.orchestrator.closed,
                      "the replaced monitor terminal is left open beside the new one")


if __name__ == "__main__":
    unittest.main()
