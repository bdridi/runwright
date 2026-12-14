"""Issue #62: the first-mate and captain sessions start without Remote Control."""
import unittest

from runwright.launch import captain_command
from runwright.machine import first_mate_command


class SessionsWithRemoteControlTest(unittest.TestCase):
    def test_the_first_mate_starts_with_remote_control_under_its_name(self):
        self.assertIn("--remote-control first-mate", first_mate_command(""))

    def test_a_captain_starts_with_remote_control_under_the_name_of_its_box(self):
        mission = {"id": "m1", "project": "p", "issue": 5, "title": "v1", "captain": "captain:p:5"}
        self.assertIn("--remote-control captain:p:5", captain_command(mission, ""))


if __name__ == "__main__":
    unittest.main()
