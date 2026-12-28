"""Tests of the release on merge: fragments -> version, notes at the top of release.md, fragments removed, in the
plugin's folder (@plugin-ships-only-what-runs-C5)."""

import json
import tempfile
import unittest
from pathlib import Path

from tools.release import bump, release


class TestRelease(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.plugin = self.root / "plugins" / "runwright"
        (self.plugin / ".claude-plugin").mkdir(parents=True)
        (self.plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "runwright", "version": "0.8.0"}))
        (self.plugin / "release.md").write_text("# Release notes\n\n## 0.8.0\n\nOlder notes.\n")
        (self.root / "changes").mkdir()
        (self.root / "changes" / "README.md").write_text("how to")

    def fragment(self, name, text):
        (self.root / "changes" / name).write_text(text)

    def test_without_a_fragment_nothing_comes_out(self):
        self.assertIsNone(release(self.root))
        self.assertIn("0.8.0", (self.plugin / ".claude-plugin" / "plugin.json").read_text())

    def test_fixes_bump_the_patch_and_cite_their_issue(self):
        self.fragment("fix-12-proof-ok.md", "The proof node runs its command.\n")
        version, notes = release(self.root)
        self.assertEqual(version, "0.8.1")
        self.assertEqual(notes, "### Fixes\n\n- The proof node runs its command. (#12)")
        text = (self.plugin / "release.md").read_text()
        self.assertTrue(text.startswith("# Release notes\n\n## 0.8.1\n\n### Fixes"))
        self.assertLess(text.index("## 0.8.1"), text.index("## 0.8.0"))
        self.assertEqual(json.loads((self.plugin / ".claude-plugin" / "plugin.json").read_text())["version"], "0.8.1")
        self.assertEqual([p.name for p in (self.root / "changes").iterdir()], ["README.md"])

    def test_a_feature_bumps_the_minor_and_goes_first(self):
        self.fragment("fix-3-a.md", "A fix.")
        self.fragment("feat-4-b.md", "A feature.\n\nWith details.")
        version, notes = release(self.root)
        self.assertEqual(version, "0.9.0")
        self.assertLess(notes.index("### Features"), notes.index("### Fixes"))
        self.assertIn("- A feature. (#4)\n\n  With details.", notes)

    def test_a_slug_starting_with_a_digit_is_not_an_issue(self):
        self.fragment("fix-2fa-login.md", "Login with 2FA.")
        self.assertEqual(release(self.root)[1], "### Fixes\n\n- Login with 2FA.")

    def test_the_rest_of_plugin_json_keeps_its_shape(self):
        manifest = self.plugin / ".claude-plugin" / "plugin.json"
        manifest.write_text('{\n  "name": "runwright",\n  "version": "0.8.0",\n  "author": { "name": "B" }\n}\n')
        self.fragment("fix-1-a.md", "A.")
        release(self.root)
        self.assertEqual(manifest.read_text(), '{\n  "name": "runwright",\n  "version": "0.8.1",\n  "author": { "name": "B" }\n}\n')

    def test_a_badly_named_fragment_is_refused(self):
        self.fragment("notes.md", "x")
        with self.assertRaisesRegex(ValueError, "<fix|feat>-<issue>-<slug>.md"):
            release(self.root)

    def test_bump(self):
        self.assertEqual((bump("1.2.3", minor=False), bump("1.2.3", minor=True)), ("1.2.4", "1.3.0"))


if __name__ == "__main__":
    unittest.main()
