"""Tests of the quota: the windows of the Claude Code statusline, noted in ~/.runwright, and the chained statusline."""

import json
import tempfile
import unittest
from pathlib import Path

from runwright import quota

PAYLOAD = json.dumps({"rate_limits": {"five_hour": {"used_percentage": 42.4, "resets_at": 1796158800},
                                      "seven_day": {"utilization": 8, "resets_at": 1796612400000}}})


class QuotaTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "capacity" / "claude.json"
        self.settings = self.dir / "claude-config"

    def users_statusline(self, command):
        self.settings.mkdir(exist_ok=True)
        (self.settings / "settings.json").write_text(json.dumps({"statusLine": {"type": "command", "command": command}}))

    def run_line(self, payload=PAYLOAD):
        return quota.statusline(payload, self.path, self.settings, now="2026-12-01T20:00:00+00:00")

    def test_the_windows_are_noted_with_their_instant(self):
        self.run_line()
        noted = quota.read(self.path)
        self.assertEqual(noted["captured_at"], "2026-12-01T20:00:00+00:00")
        self.assertEqual(noted["windows"]["five_hour"]["used_percent"], 42.4)
        self.assertEqual(noted["windows"]["seven_day"]["used_percent"], 8.0)
        self.assertTrue(noted["windows"]["seven_day"]["resets_at"].startswith("2026-12-"))  # milliseconds included

    def test_without_a_user_statusline_the_line_is_runwright_s(self):
        self.assertEqual(self.run_line(), "5h 42% · 7d 8%")

    def test_the_user_statusline_is_chained_with_the_same_input(self):
        self.users_statusline("python3 -c 'import sys,json; print(\"orca\", len(json.load(sys.stdin)))'")
        self.assertEqual(self.run_line(), "orca 1")

    def test_the_runwright_statusline_does_not_chain_itself(self):
        self.users_statusline("runwright statusline")
        self.assertEqual(self.run_line(), "5h 42% · 7d 8%")

    def test_without_rate_limits_nothing_is_noted_and_nothing_breaks(self):
        self.assertEqual(self.run_line("not json"), "")
        self.assertEqual(self.run_line(json.dumps({"rate_limits": None})), "")
        self.assertIsNone(quota.read(self.path))

    def test_a_read_says_if_the_figure_is_stale(self):
        self.run_line()
        self.assertFalse(quota.read(self.path, now="2026-12-01T20:30:00+00:00")["stale"])
        self.assertTrue(quota.read(self.path, now="2026-12-01T21:30:00+00:00")["stale"])


if __name__ == "__main__":
    unittest.main()
