"""Reproduction of #97: the captain of a closed mission is never removed.

On the machine (0.24.1), after `runwright mission close`: the `agents` row of the captain stays (status `closed`), the
dashboard lists it beside the first-mate, the `captain Stabilisation` terminal is still open in Orca and its box
(`orca-boxes.json`) is never given back. The replaced terminals of the first-mate, the monitor and the dashboard also
stay open beside the new ones.
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from runwright import machine
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard.server import overview
from runwright.engine import Ports
from runwright.launch import close_mission, start_mission
from tests.test_launch import ORDERS, PROJECT, make_ports

CAPTAIN = "captain:acme/app:9001"


class TestCaptainOfAClosedMission(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)
        start_mission(self.ports, self.config, PROJECT, 9001)
        self.terminal = next(a["terminal"] for a in self.ports.store.agents() if a["name"] == CAPTAIN)

    def test_closing_the_mission_closes_the_captain_terminal(self):
        close_mission(self.ports, PROJECT, 9001)
        self.assertIn(self.terminal, self.ports.orchestrator.closed,
                      "close_mission leaves the captain's terminal (and its Claude session) open")

    def test_closing_the_mission_gives_back_the_captain_box(self):
        self.ports.mail.send(CAPTAIN, "fact", {"fact": "note"}, "director")
        close_mission(self.ports, PROJECT, 9001)
        self.assertEqual(self.ports.mail.closed_boxes, [CAPTAIN], "close_mission never releases the captain's mailbox")
        self.assertFalse(self.ports.mail.has_unread(CAPTAIN))


class TestDashboardAfterClosing(unittest.TestCase):
    def setUp(self):
        tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_folder.cleanup)
        self.base = str(Path(tmp_folder.name) / "runwright.db")
        ports, self.config = make_ports()
        ports.store.close()
        self.ports = Ports(ports.code_host, mail := FakeMail(), FakeWorktrees(), FakeOrchestrator(mail), SqliteStore(self.base), self.config)
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)

    def test_the_dashboard_no_longer_lists_the_captain_of_a_closed_mission(self):
        start_mission(self.ports, self.config, PROJECT, 9001)
        close_mission(self.ports, PROJECT, 9001)
        db_link = sqlite3.connect(f"file:{self.base}?mode=ro", uri=True)
        db_link.row_factory = sqlite3.Row
        self.addCleanup(db_link.close)
        agents = [agent["name"] for agent in overview(db_link)["agents"]]
        self.assertNotIn(CAPTAIN, agents, "the dashboard still lists the captain of a closed mission as an agent")


class OrchestratorWhereTheOldTerminalSeemsDead(FakeOrchestrator):
    """Orca no longer sees the registered terminal (`terminal_alive` false) while it stays open on screen."""

    def terminal_alive(self, terminal):
        return terminal != "term-ancien"


class TestReplacedMachineTerminal(unittest.TestCase):
    def setUp(self):
        ports, _ = make_ports()
        self.ports = Ports(ports.code_host, ports.mail, FakeWorktrees(), OrchestratorWhereTheOldTerminalSeemsDead(ports.mail), ports.store,
                           ports.config)
        self.addCleanup(self.ports.store.close)

    def test_a_replaced_terminal_is_closed(self):
        self.ports.store.save_agent("monitor", "term-ancien", "running")
        machine.ensure_terminal(self.ports, "monitor", machine.MONITOR_COMMAND, "")
        self.assertIn("term-ancien", self.ports.orchestrator.closed,
                      "the replaced monitor terminal is left open beside the new one")


if __name__ == "__main__":
    unittest.main()
