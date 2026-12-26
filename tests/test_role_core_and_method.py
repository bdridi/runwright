"""The core and the method of a role, then the files the layers add to them (ADR 0002, bdridi/runwright#127)."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright.instructions import RoleFile, describe, role_files

ROOT = Path(__file__).resolve().parent.parent
RUN_ROLES = ("product", "architect", "developer", "diagnoser", "reviewer")
SKILLS = (*RUN_ROLES, "first-mate", "captain")
METHOD_LINE = "Your method, the way you work, is in the file your prompt names; read it before you start."


def shipped(skill: str, name: str) -> Path:
    return ROOT / "skills" / skill / name


def headings(path: Path) -> set[str]:
    """The level 2 to 6 headings of a file, outside code blocks."""
    found, fenced = set(), False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and (title := re.match(r"#{2,6} (.+)", line)):
            found.add(title[1].strip().casefold())
    return found


class LayerTestCase(unittest.TestCase):
    """A machine and a project without any role file."""

    def setUp(self):
        self.home, self.project = self.folder(), self.folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def files(self, role: str) -> list[RoleFile]:
        return role_files(role, role, str(self.project))

    def machine_file(self, name: str) -> Path:
        return self.write(self.home / "roles" / name)

    def project_file(self, name: str) -> Path:
        return self.write(self.project / ".runwright" / "roles" / name)

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {path.name}\n")
        return path


class ShippedCoreAndMethodTest(LayerTestCase):
    def test_without_a_layer_file_each_role_reads_its_core_then_the_plugin_method(self):
        for skill in SKILLS:
            with self.subTest(skill=skill):
                self.assertEqual([RoleFile("core", "plugin", shipped(skill, "SKILL.md")),
                                  RoleFile("method", "plugin", shipped(skill, "method.md"))], self.files(skill))

    def test_the_core_and_the_method_share_no_heading(self):
        for skill in SKILLS:
            with self.subTest(skill=skill):
                self.assertEqual(set(), headings(shipped(skill, "SKILL.md")) & headings(shipped(skill, "method.md")))

    def test_the_core_of_a_run_role_says_where_its_method_is(self):
        for role in RUN_ROLES:
            with self.subTest(role=role):
                self.assertIn(METHOD_LINE, shipped(role, "SKILL.md").read_text(encoding="utf-8"))

    def test_the_description_names_the_core_skill_then_what_to_read(self):
        self.assertEqual(f"Core: the skill /runwright:developer ({shipped('developer', 'SKILL.md')})\n"
                         f"Read your method before you start: {shipped('developer', 'method.md')}",
                         describe("developer", "developer", str(self.project)))


class BareCoreTest(unittest.TestCase):
    """Runwright ships bare (#281): a core holds what the roles need to work together, and sends to no text of the
    plugin about how software is built."""

    VALUES = ("**Say what is true.**", "**Validate before building.**", "**Ask rather than improvise.**",
              "**Make the smallest change.**", "**Check, don't assume.**")

    def test_each_core_holds_the_five_values_in_their_order(self):
        for skill in SKILLS:
            with self.subTest(skill=skill):
                text = shipped(skill, "SKILL.md").read_text(encoding="utf-8")
                places = [text.index(value) for value in self.VALUES]
                self.assertEqual(sorted(places), places)
                self.assertIn("## Values\n\nIn this order: when two of them conflict, the earlier one wins.", text)

    def test_no_core_nor_method_speaks_of_a_philosophy_a_meditation_or_a_set(self):
        for path in sorted(ROOT.glob("skills/*/*.md")) + sorted(ROOT.glob("plugins/*/skills/*/*.md")):
            with self.subTest(file=path.relative_to(ROOT).as_posix()):
                text = path.read_text(encoding="utf-8")
                self.assertEqual([], re.findall(r"philosophy|meditation|\[philosophy\]|the set `|`bdd` rules", text))

    def test_the_plugin_ships_no_rule_no_value_file_and_no_design_skill(self):
        self.assertFalse((ROOT / "philosophy").exists())
        self.assertEqual([], [name for name in ("ddd", "ux", "tdd", "clean-code") if (ROOT / "skills" / name).exists()])

    def test_the_product_numbers_the_criteria_and_the_developer_tags_its_tests(self):
        product = shipped("product", "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("numbered `C1`, `C2`... never renumbered", product)
        self.assertIn("tagged with its feature, `@<slug>-Cn`", product)
        self.assertIn("A test that proves a criterion carries its tag, `@<slug>-Cn`",
                      shipped("developer", "SKILL.md").read_text(encoding="utf-8"))


class LayersTest(LayerTestCase):
    def test_an_override_replaces_the_method_and_an_extend_adds_to_it(self):
        override = self.project_file("developer.override.md")
        extend = self.machine_file("developer.extend.md")
        self.assertEqual([RoleFile("core", "plugin", shipped("developer", "SKILL.md")),
                          RoleFile("method", "project", override), RoleFile("extend", "machine", extend)],
                         self.files("developer"))

    def test_only_the_override_of_the_strongest_layer_is_read(self):
        self.machine_file("developer.override.md")
        override = self.project_file("developer.override.md")
        self.assertEqual([RoleFile("core", "plugin", shipped("developer", "SKILL.md")),
                          RoleFile("method", "project", override)], self.files("developer"))

    def test_the_old_role_file_is_an_extend(self):
        extend = self.machine_file("developer.md")
        self.assertEqual([RoleFile("core", "plugin", shipped("developer", "SKILL.md")),
                          RoleFile("method", "plugin", shipped("developer", "method.md")),
                          RoleFile("extend", "machine", extend)], self.files("developer"))

    def test_the_extends_go_from_machine_to_project_the_old_name_first(self):
        names = ("developer.md", "developer.extend.md")
        machine = [self.machine_file(name) for name in names]
        project = [self.project_file(name) for name in names]
        self.assertEqual([RoleFile("extend", "machine", path) for path in machine]
                         + [RoleFile("extend", "project", path) for path in project], self.files("developer")[2:])


if __name__ == "__main__":
    unittest.main()
