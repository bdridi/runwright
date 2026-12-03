"""Issue #62 : les sessions du first-mate et des captains démarrent sans Remote Control."""
import unittest

from runwright.launch import captain_command
from runwright.machine import first_mate_command


class SessionsAvecRemoteControlTest(unittest.TestCase):
    def test_le_first_mate_demarre_avec_remote_control_a_son_nom(self):
        self.assertIn("--remote-control first-mate", first_mate_command(""))

    def test_un_captain_demarre_avec_remote_control_au_nom_de_sa_boite(self):
        mission = {"id": "m1", "project": "p", "milestone": "v1", "captain": "captain:p:v1"}
        self.assertIn("--remote-control captain:p:v1", captain_command(mission, ""))


if __name__ == "__main__":
    unittest.main()
