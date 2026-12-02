"""Tests de la release au merge : fragments -> version, notes en tête de release.md, fragments retirés."""

import json
import tempfile
import unittest
from pathlib import Path

from runwright.release import bump, release


class TestRelease(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / ".claude-plugin").mkdir()
        (self.root / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "runwright", "version": "0.8.0"}))
        (self.root / "release.md").write_text("# Release notes\n\n## 0.8.0\n\nOlder notes.\n")
        (self.root / "changes").mkdir()
        (self.root / "changes" / "README.md").write_text("how to")

    def fragment(self, name, text):
        (self.root / "changes" / name).write_text(text)

    def test_sans_fragment_rien_ne_sort(self):
        self.assertIsNone(release(self.root))
        self.assertIn("0.8.0", (self.root / ".claude-plugin" / "plugin.json").read_text())

    def test_des_correctifs_montent_le_patch_et_citent_leur_issue(self):
        self.fragment("fix-12-proof-ok.md", "The proof node runs its command.\n")
        version, notes = release(self.root)
        self.assertEqual(version, "0.8.1")
        self.assertEqual(notes, "### Fixes\n\n- The proof node runs its command. (#12)")
        text = (self.root / "release.md").read_text()
        self.assertTrue(text.startswith("# Release notes\n\n## 0.8.1\n\n### Fixes"))
        self.assertLess(text.index("## 0.8.1"), text.index("## 0.8.0"))
        self.assertEqual(json.loads((self.root / ".claude-plugin" / "plugin.json").read_text())["version"], "0.8.1")
        self.assertEqual([p.name for p in (self.root / "changes").iterdir()], ["README.md"])

    def test_une_fonctionnalite_monte_la_mineure_et_passe_en_premier(self):
        self.fragment("fix-3-a.md", "A fix.")
        self.fragment("feat-4-b.md", "A feature.\n\nWith details.")
        version, notes = release(self.root)
        self.assertEqual(version, "0.9.0")
        self.assertLess(notes.index("### Features"), notes.index("### Fixes"))
        self.assertIn("- A feature. (#4)\n\n  With details.", notes)

    def test_un_slug_qui_commence_par_un_chiffre_n_est_pas_une_issue(self):
        self.fragment("fix-2fa-login.md", "Login with 2FA.")
        self.assertEqual(release(self.root)[1], "### Fixes\n\n- Login with 2FA.")

    def test_le_reste_de_plugin_json_garde_sa_forme(self):
        plugin = self.root / ".claude-plugin" / "plugin.json"
        plugin.write_text('{\n  "name": "runwright",\n  "version": "0.8.0",\n  "author": { "name": "B" }\n}\n')
        self.fragment("fix-1-a.md", "A.")
        release(self.root)
        self.assertEqual(plugin.read_text(), '{\n  "name": "runwright",\n  "version": "0.8.1",\n  "author": { "name": "B" }\n}\n')

    def test_un_fragment_mal_nomme_est_refuse(self):
        self.fragment("notes.md", "x")
        with self.assertRaisesRegex(ValueError, "<fix|feat>-<issue>-<slug>.md"):
            release(self.root)

    def test_bump(self):
        self.assertEqual((bump("1.2.3", minor=False), bump("1.2.3", minor=True)), ("1.2.4", "1.3.0"))


if __name__ == "__main__":
    unittest.main()
