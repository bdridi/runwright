"""Where Claude Code has installed a plugin (`runwright/installed_plugins.py`, ADR 0013)."""

import os
import unittest

from runwright import installed_plugins
from tests.test_rules_and_skills_from_a_plugin import PluginCase


class PlaceOfTheListTest(PluginCase):
    def test_claude_config_dir_moves_the_list(self):
        folder = self.plugin_folder("mainstay@bdridi")
        self.installed({"mainstay@bdridi": folder})
        self.assertEqual(folder, installed_plugins.folder("mainstay"))

    def test_without_claude_config_dir_the_list_of_the_home_folder_is_read(self):
        del os.environ["CLAUDE_CONFIG_DIR"]  # restored by the patch of the set-up
        self.claude = self.home / ".claude"
        folder = self.plugin_folder("mainstay@bdridi")
        self.installed({"mainstay@bdridi": folder})
        self.assertEqual(folder, installed_plugins.folder("mainstay"))


if __name__ == "__main__":
    unittest.main()
