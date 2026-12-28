"""A role reads the rules and skills its config names from an installed Claude Code plugin
(`specs/features/rules-and-skills-from-a-plugin.md`, bdridi/runwright#328)."""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from runwright import instructions, named
from tests.test_named_rules_and_skills import NamedCase, write


class PluginCase(NamedCase):
    """The plugins Claude Code has installed, in a folder of the test."""

    def setUp(self):
        super().setUp()
        self.claude = self.folder()
        patcher = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def plugin_folder(self, plugin_id: str, version: str = "1.0.0", rules: dict | None = None,
                      skills: tuple = ()) -> Path:
        name, _, marketplace = plugin_id.partition("@")
        folder = self.claude / "plugins" / "cache" / marketplace / name / version
        folder.mkdir(parents=True, exist_ok=True)
        for relative, text in (rules or {}).items():
            write(folder / "rules" / relative, text)
        for skill in skills:
            self.skill(skill, folder / "skills")
        return folder

    def installed(self, plugins: dict[str, Path], scope: str = "user") -> None:
        listed = {plugin_id: [{"scope": scope, "installPath": str(folder)}] for plugin_id, folder in plugins.items()}
        write(self.claude / "plugins" / "installed_plugins.json", json.dumps({"version": 2, "plugins": listed}))


class FromAPluginTest(PluginCase):
    def the_developer_of_c1(self, plugin: str = "mainstay", cli: str = "claude") -> Path:
        folder = self.plugin_folder("mainstay@bdridi", skills=("tdd",), rules={
            "tdd/R-red-test.md": "Write the failing test before the code.\n",
            "tdd/more/R-independent-tests.md": "Make each test pass alone.\n"})
        self.installed({"mainstay@bdridi": folder})
        self.machine_config(f'[roles.developer]\ncli = "{cli}"\n'
                            f'rules = ["{plugin}:rules/tdd"]\nskills = ["{plugin}:tdd"]\n')
        return folder

    def test_c1_the_turn_loads_the_plugin_s_skill_then_reads_each_of_its_rules(self):
        """@rules-and-skills-from-a-plugin-C1"""
        for cli in ("claude", "codex"):
            for plugin in ("mainstay", "mainstay@bdridi"):
                with self.subTest(cli=cli, plugin=plugin):
                    folder = self.the_developer_of_c1(plugin, cli)
                    for text in (self.prompt_of("developer"),
                                 instructions.describe("developer", "developer", str(self.project))):
                        places = [text.index(part) for part in (
                            named.LOAD_LINE, f"- mainstay:tdd ({folder}/skills/tdd/SKILL.md)", named.RULES_LINE,
                            "### Rule R-red-test\nWrite the failing test before the code.",
                            "### Rule R-independent-tests\nMake each test pass alone.")]
                        self.assertEqual(sorted(places), places)

    def test_c1_the_first_mate_reads_a_plugin_s_rule_the_machine_names_with_no_project(self):
        """@rules-and-skills-from-a-plugin-C1"""
        self.installed({"mainstay@bdridi": self.plugin_folder("mainstay@bdridi", rules={"R-say-it.md": "Say it.\n"})})
        self.machine_config('[agents.first-mate]\nrules = ["mainstay:rules/R-say-it.md"]\n')
        self.assertIn("### Rule R-say-it\nSay it.", instructions.describe("first-mate", "first-mate", None))

    def test_c1_a_plugin_s_rule_of_the_machine_waits_for_no_project(self):
        """@rules-and-skills-from-a-plugin-C1"""
        self.the_developer_of_c1()
        found = self.of("developer", project=False)
        self.assertEqual(["R-red-test", "R-independent-tests"], [rule.id for rule in found.rules])


if __name__ == "__main__":
    unittest.main()
