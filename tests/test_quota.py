"""Tests du quota : les fenêtres de la statusline de Claude Code, notées dans ~/.runwright, et la statusline chaînée."""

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

    def test_les_fenetres_sont_notees_avec_leur_instant(self):
        self.run_line()
        noted = quota.read(self.path)
        self.assertEqual(noted["captured_at"], "2026-12-01T20:00:00+00:00")
        self.assertEqual(noted["windows"]["five_hour"]["used_percent"], 42.4)
        self.assertEqual(noted["windows"]["seven_day"]["used_percent"], 8.0)
        self.assertTrue(noted["windows"]["seven_day"]["resets_at"].startswith("2026-12-"))  # millisecondes comprises

    def test_sans_statusline_de_l_utilisateur_la_ligne_est_celle_d_runwright(self):
        self.assertEqual(self.run_line(), "5h 42% · 7d 8%")

    def test_la_statusline_de_l_utilisateur_est_chainee_avec_la_meme_entree(self):
        self.users_statusline("python3 -c 'import sys,json; print(\"orca\", len(json.load(sys.stdin)))'")
        self.assertEqual(self.run_line(), "orca 1")

    def test_la_statusline_d_runwright_ne_se_chaine_pas_elle_meme(self):
        self.users_statusline("runwright statusline")
        self.assertEqual(self.run_line(), "5h 42% · 7d 8%")

    def test_sans_rate_limits_rien_n_est_note_et_rien_ne_casse(self):
        self.assertEqual(self.run_line("not json"), "")
        self.assertEqual(self.run_line(json.dumps({"rate_limits": None})), "")
        self.assertIsNone(quota.read(self.path))

    def test_une_lecture_dit_si_le_chiffre_est_perime(self):
        self.run_line()
        self.assertFalse(quota.read(self.path, now="2026-12-01T20:30:00+00:00")["stale"])
        self.assertTrue(quota.read(self.path, now="2026-12-01T21:30:00+00:00")["stale"])


if __name__ == "__main__":
    unittest.main()
