"""A role reads the rules and skills its config names from an installed Claude Code plugin
(`specs/features/rules-and-skills-from-a-plugin.md`, bdridi/runwright#328)."""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from runwright import instructions, named
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config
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


class UpgradedPluginTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.machine_config('[roles.developer]\nrules = ["mainstay:rules"]\nskills = ["mainstay:tdd"]\n')

    def install_version(self, version: str, red_test: str) -> None:
        folder = self.plugin_folder("mainstay@bdridi", version, skills=("tdd",),
                                    rules={"R-red-test.md": red_test, "R-small-steps.md": "Take small steps.\n"})
        self.installed({"mainstay@bdridi": folder})

    def hashes(self) -> dict:
        config = {**load_config(str(self.project)), "project_dir": str(self.project)}
        return {file["path"]: file["hash"] for file in instructions.fingerprint(self.store, config)["files"]}

    def test_c2_the_next_run_reads_the_new_version_and_nobody_edits_the_config(self):
        """@rules-and-skills-from-a-plugin-C2"""
        config_file = self.machine / "config.toml"
        written = config_file.read_bytes()
        self.install_version("1.0.0", "The text of the former version.\n")
        before = self.hashes()
        self.install_version("1.1.0", "Red first, always.\n")
        text, after = self.prompt_of("developer"), self.hashes()
        self.assertIn("### Rule R-red-test\nRed first, always.", text)
        self.assertNotIn("The text of the former version.", text)
        self.assertEqual(before.keys(), after.keys())
        self.assertEqual(["named:developer/rules/R-red-test.md"],
                         [name for name in after if after[name] != before[name]])
        self.assertEqual(written, config_file.read_bytes())


class NeverSilentTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.ours = self.rule("R-ours.md", "Ours.")
        self.machine_config(f'[roles.developer]\nrules = ["mainstay:rules/tdd", "{self.ours}"]\n'
                            f'skills = ["mainstay:tdd"]\n')

    def assert_nothing_from_the_plugin(self, finding: str, remedy: str) -> None:
        found = self.of("developer")
        self.assertEqual([(f"developer: skill 'mainstay:tdd': {finding}", f"{remedy} in [roles.developer]"),
                          (f"developer: rule 'mainstay:rules/tdd': {finding}", f"{remedy} in [roles.developer]")],
                         list(found.problems))
        self.assertEqual(([], ["R-ours"]), (list(found.skills), [rule.id for rule in found.rules]))

    def test_c3_a_plugin_that_is_not_installed_is_named_with_its_role(self):
        """@rules-and-skills-from-a-plugin-C3"""
        self.assert_nothing_from_the_plugin(
            "the plugin 'mainstay' is not installed",
            "install it in Claude Code (claude plugin install mainstay@<marketplace>), or remove the entry")

    def test_c3_a_plugin_installed_for_a_project_only_is_not_read(self):
        """@rules-and-skills-from-a-plugin-C3"""
        self.installed({"mainstay@bdridi": self.plugin_folder("mainstay@bdridi")}, scope="project")
        self.assert_nothing_from_the_plugin(
            "the plugin 'mainstay' is installed for a project only",
            "install it for the user (claude plugin install mainstay@bdridi), or remove the entry")

    def test_c3_of_two_plugins_with_one_name_both_are_named(self):
        """@rules-and-skills-from-a-plugin-C3"""
        self.installed({each: self.plugin_folder(each) for each in ("mainstay@a", "mainstay@b")})
        self.assert_nothing_from_the_plugin("two installed plugins are named 'mainstay' (mainstay@a, mainstay@b)",
                                            "write one of these two names before the ':'")

    def test_c3_a_list_that_cannot_be_read_is_named_and_no_folder_is_guessed(self):
        """@rules-and-skills-from-a-plugin-C3"""
        self.plugin_folder("mainstay@bdridi", skills=("tdd",), rules={"tdd/R-red-test.md": "Red first."})
        path = write(self.claude / "plugins" / "installed_plugins.json", "{")
        self.assert_nothing_from_the_plugin(f"Claude Code's list of installed plugins cannot be read ({path})",
                                            "check that file (Runwright reads its version 2), or name a path")


class NotInItsPluginTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.plugin = self.plugin_folder("mainstay@bdridi", skills=("tdd",), rules={"tdd/R-red-test.md": "Red first."})
        self.installed({"mainstay@bdridi": self.plugin})

    def assert_not_found(self, kind: str, what: str, plugin: str = "mainstay") -> None:
        entry = f"{plugin}:{what}"
        self.machine_config(f'[roles.developer]\n{kind}s = ["{entry}"]\n')
        found = self.of("developer")
        self.assertEqual([(f"developer: {kind} '{entry}': not found in the plugin '{plugin}'",
                           "fix the entry, or remove it in [roles.developer]")], list(found.problems))
        self.assertEqual(((), ()), (found.skills, found.rules))

    def test_c3_a_rule_folder_or_a_skill_the_plugin_lacks_is_named_as_not_found_in_it(self):
        """@rules-and-skills-from-a-plugin-C3"""
        self.assert_not_found("rule", "rules/tddd")
        self.assert_not_found("skill", "tdx", "mainstay@bdridi")

    def test_c3_a_rule_never_leaves_its_plugin_s_folder(self):
        """@rules-and-skills-from-a-plugin-C3"""
        outside = self.rule("R-outside.md", "Outside.")
        (self.plugin / "linked").symlink_to(outside.parent)
        for what in ("..", "rules/../..", "linked", "linked/R-outside.md", "", ".", "/etc", "//etc", str(outside),
                     f"{self.plugin}/rules"):
            with self.subTest(what=what):
                self.assert_not_found("rule", what)

    def test_c3_a_skill_is_a_name_and_its_file_stays_in_the_plugin_s_folder(self):
        """@rules-and-skills-from-a-plugin-C3"""
        self.skill("escaped", self.plugin)
        self.skill("outside")
        (self.plugin / "skills" / "linked").symlink_to(self.harness / "skills" / "outside")
        for name in ("", ".", "..", "../escaped", "tdd/../tdd", "linked"):
            with self.subTest(name=name):
                self.assert_not_found("skill", name)

    def test_c3_an_installed_folder_that_is_gone_is_not_replaced_by_another(self):
        """@rules-and-skills-from-a-plugin-C3"""
        self.installed({"mainstay@bdridi": self.plugin.parent / "2.0.0"})
        self.assert_not_found("rule", "rules/tdd")
        self.assert_not_found("skill", "tdd")


class PathReadAsBeforeTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.plugin = self.plugin_folder("mainstay@bdridi", skills=("tdd",), rules={"R-theirs.md": "Theirs."})
        self.installed({"mainstay@bdridi": self.plugin})

    def test_c4_neither_a_role_of_paths_nor_one_of_a_plugin_reads_the_other_s(self):
        """@rules-and-skills-from-a-plugin-C4"""
        self.rule("tdd/R-ours.md", "Ours.")
        ours = self.skill("tdd", self.home / ".claude" / "skills")
        self.machine_config(f'[roles.developer]\nrules = ["{self.harness}/rules/tdd"]\nskills = ["tdd"]\n'
                            '[roles.reviewer]\nrules = ["mainstay:rules/R-theirs.md"]\n')
        developer, reviewer = self.of("developer"), self.of("reviewer")
        self.assertEqual((["R-ours"], [named.Skill("tdd", ours)], ()),
                         ([rule.id for rule in developer.rules], list(developer.skills), developer.problems))
        self.assertEqual((["R-theirs"], (), ()),
                         ([rule.id for rule in reviewer.rules], reviewer.skills, reviewer.problems))

    def test_c4_a_relative_path_whose_first_folder_holds_a_colon_is_written_with_a_dot(self):
        """@rules-and-skills-from-a-plugin-C4"""
        write(self.project / "a:b" / "R-colon.md", "Colon.")
        self.project_config('[roles.developer]\nrules = ["./a:b/R-colon.md"]\n')
        found = self.of("developer")
        self.assertEqual((["R-colon"], ()), ([rule.id for rule in found.rules], found.problems))

    def test_c4_a_plugin_s_skill_and_a_skill_of_the_same_name_are_two_skills(self):
        """@rules-and-skills-from-a-plugin-C4"""
        self.skill("tdd", self.home / ".claude" / "skills")
        self.machine_config('[roles.developer]\nskills = ["tdd", "mainstay:tdd"]\n')
        found = self.of("developer")
        self.assertEqual((["tdd", "mainstay:tdd"], ()), ([skill.name for skill in found.skills], found.problems))


if __name__ == "__main__":
    unittest.main()
