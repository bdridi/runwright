"""Where Claude Code has installed a plugin (`runwright/installed_plugins.py`, ADR 0013)."""

import json
import os
import unittest

from runwright import installed_plugins
from tests.test_named_rules_and_skills import write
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


class NoFolderTest(PluginCase):
    def why_not(self, plugin: str = "mainstay") -> tuple[str, str]:
        with self.assertRaises(installed_plugins.NotInstalled) as raised:
            installed_plugins.folder(plugin)
        return raised.exception.finding, raised.exception.remedy

    def list_holds(self, content: str) -> None:
        write(self.claude / "plugins" / "installed_plugins.json", content)

    def not_installed(self, plugin: str, marketplace: str) -> tuple[str, str]:
        return (f"the plugin '{plugin}' is not installed",
                f"install it in Claude Code (claude plugin install mainstay@{marketplace}), or remove the entry")

    def test_without_a_list_a_plugin_is_not_installed(self):
        self.assertEqual(self.not_installed("mainstay", "<marketplace>"), self.why_not())

    def test_a_plugin_the_list_lacks_is_not_installed(self):
        self.installed({"other@bdridi": self.plugin_folder("other@bdridi")})
        self.assertEqual(self.not_installed("mainstay", "<marketplace>"), self.why_not())
        self.assertEqual(self.not_installed("mainstay@bdridi", "bdridi"), self.why_not("mainstay@bdridi"))

    def test_a_plugin_left_without_an_entry_is_not_installed(self):
        self.list_holds(json.dumps({"version": 2, "plugins": {"mainstay@bdridi": []}}))
        self.assertEqual(self.not_installed("mainstay", "<marketplace>"), self.why_not())

    def test_a_plugin_installed_for_a_project_only_is_not_read(self):
        self.installed({"mainstay@bdridi": self.plugin_folder("mainstay@bdridi")}, scope="project")
        self.assertEqual(("the plugin 'mainstay' is installed for a project only",
                          "install it for the user (claude plugin install mainstay@bdridi), or remove the entry"),
                         self.why_not())

    def test_of_two_plugins_with_one_name_none_is_picked_and_the_marketplace_tells_them_apart(self):
        first, second = self.plugin_folder("mainstay@a"), self.plugin_folder("mainstay@b")
        self.installed({"mainstay@a": first, "mainstay@b": second})
        self.assertEqual(("two installed plugins are named 'mainstay' (mainstay@a, mainstay@b)",
                          "write one of these two names before the ':'"), self.why_not())
        self.assertEqual(second, installed_plugins.folder("mainstay@b"))

    def test_a_plugin_of_any_scope_counts_among_those_of_one_name(self):
        entry = {"installPath": str(self.plugin_folder("mainstay@a"))}
        self.list_holds(json.dumps({"version": 2, "plugins": {
            "mainstay@a": [{**entry, "scope": "user"}], "mainstay@b": [{**entry, "scope": "project"}]}}))
        self.assertEqual("two installed plugins are named 'mainstay' (mainstay@a, mainstay@b)", self.why_not()[0])

    def test_of_three_plugins_with_one_name_all_are_listed(self):
        self.installed({f"mainstay@{each}": self.plugin_folder(f"mainstay@{each}") for each in "abc"})
        self.assertEqual(("3 installed plugins are named 'mainstay' (mainstay@a, mainstay@b, mainstay@c)",
                          "write one of these names before the ':'"), self.why_not())

    def test_a_list_that_cannot_be_read_is_named(self):
        unreadable = (f"Claude Code's list of installed plugins cannot be read "
                      f"({self.claude}/plugins/installed_plugins.json)",
                      "check that file (Runwright reads its version 2), or name a path")
        of_mainstay = lambda entries: json.dumps({"version": 2, "plugins": {"mainstay@bdridi": entries}})
        for content in ("{", "[]", '{"version": 3, "plugins": {}}', '{"version": 2, "plugins": []}',
                        of_mainstay("here"), of_mainstay(["here"]), of_mainstay([{"installPath": "/tmp"}]),
                        of_mainstay([{"scope": "user"}]), of_mainstay([{"scope": "user", "installPath": 3}])):
            with self.subTest(content=content):
                self.list_holds(content)
                self.assertEqual(unreadable, self.why_not())

    def test_a_list_that_is_a_folder_cannot_be_read(self):
        (self.claude / "plugins" / "installed_plugins.json").mkdir(parents=True)
        self.assertIn("cannot be read", self.why_not()[0])

    def test_a_malformed_entry_of_another_plugin_changes_nothing(self):
        folder = self.plugin_folder("mainstay@bdridi")
        self.list_holds(json.dumps({"version": 2, "plugins": {
            "other@bdridi": "broken", "mainstay@bdridi": [{"scope": "user", "installPath": str(folder)}]}}))
        self.assertEqual(folder, installed_plugins.folder("mainstay"))


if __name__ == "__main__":
    unittest.main()
