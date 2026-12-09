"""The director's philosophy: values, rules and meditations in layers (bdridi/runwright#128, ADR 0002)."""

import os
import re
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from runwright import philosophy
from runwright.engine import RunState
from runwright.instructions import describe
from runwright.roles import Role, prompt

ROOT = Path(__file__).resolve().parent.parent
AGENT_SKILLS = ("product", "architect", "developer", "diagnoser", "reviewer", "first-mate", "captain")
HEADING = "## The director's philosophy"
SEEDS = {
    "start": ["premeditatio-malorum", "tidy-first"],
    "scope": ["dichotomy-of-control", "tidy-first", "view-from-above"],
    "ask": ["dichotomy-of-control"],
    "blocked": ["obstacle-is-the-way"],
    "red": ["amor-fati"],
    "report": ["evening-review", "memento-mori", "not-true-not-said"],
}


@dataclass
class FakeNode:
    name: str


class PhilosophyTestCase(unittest.TestCase):
    """A plugin, a machine and a project without any philosophy; each test writes its own."""

    def setUp(self):
        self.plugin, self.home, self.project = self.folder(), self.folder(), self.folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def write(self, path: Path, content: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def plugin_text(self, name: str, content: str) -> Path:
        return self.write(self.plugin / "philosophy" / name, content)

    def machine_text(self, name: str, content: str) -> Path:
        return self.write(self.home / "philosophy" / name, content)

    def project_text(self, name: str, content: str) -> Path:
        return self.write(self.project / ".runwright" / "philosophy" / name, content)

    def section(self, role: str = "developer") -> str:
        return philosophy.section(role, str(self.project), self.plugin)


class InjectionByKindTest(PhilosophyTestCase):
    def setUp(self):
        super().setUp()
        self.machine_text("values.md", "Readability first.\n")
        self.machine_text("rules/R-review-batch.md", "---\nroles: [reviewer]\n---\nOne batch of points.\n")
        self.machine_text("rules/R-red-test.md", "A failing test first.\n")
        self.amor_fati = self.plugin_text(
            "meditations/amor-fati.md", '---\nline: "A red proof is your work."\nwhen: [red]\n---\nRead it whole.\n')

    def test_a_developer_reads_the_value_and_the_rule_for_all_with_its_id(self):
        section = self.section()
        self.assertIn("### Values (machine)\nReadability first.", section)
        self.assertIn("### Rule R-red-test (machine)\nA failing test first.", section)

    def test_a_rule_of_another_role_is_not_read(self):
        self.assertNotIn("R-review-batch", self.section())
        self.assertIn("### Rule R-review-batch (machine)\nOne batch of points.", self.section("reviewer"))

    def test_a_meditation_is_listed_under_its_moment_by_path_and_line_only(self):
        section = self.section()
        self.assertIn(f"- red:\n  - {self.amor_fati}: A red proof is your work.", section)
        self.assertNotIn("Read it whole.", section)

    def test_the_section_says_precedence_then_values_rules_and_moments_in_order(self):
        self.plugin_text("values.md", "Shipped value.\n")
        self.project_text("values.md", "Project value.\n")
        tidy = self.project_text("meditations/tidy-first.md", "---\nline: Tidy first.\nwhen: [report, start]\n---\nWhy.\n")
        self.assertEqual(
            f"{HEADING}\n"
            "Precedence: your core and the charters, gates and trust the run enforces always win; then the project (its "
            "AGENTS.md included), then the machine, then the plugin; inside a layer, a role file beats a rule, a rule "
            "beats a value, a value beats a meditation.\n"
            "### Values (plugin)\nShipped value.\n"
            "### Values (machine)\nReadability first.\n"
            "### Values (project)\nProject value.\n"
            "### Rule R-red-test (machine)\nA failing test first.\n"
            "### Meditations\nWhen you reach a moment, open its meditations:\n"
            f"- start:\n  - {tidy}: Tidy first.\n"
            f"- red:\n  - {self.amor_fati}: A red proof is your work.\n"
            f"- report:\n  - {tidy}: Tidy first.",
            self.section())

    def test_the_prompt_of_a_turn_carries_the_section_of_its_role(self):
        with mock.patch.object(philosophy, "plugin_root", lambda: self.plugin):
            text = developer_prompt(self.project)
        self.assertIn(self.section(), text)


class WithoutPhilosophyTest(PhilosophyTestCase):
    def test_all_layers_empty_make_no_section(self):
        self.assertEqual("", self.section())
        with mock.patch.object(philosophy, "plugin_root", lambda: self.plugin):
            self.assertNotIn(HEADING, developer_prompt(self.project))

    def test_a_malformed_front_matter_leaves_the_text_out(self):
        self.machine_text("values.md", "---\nline: never closed\n")
        self.machine_text("rules/R-open.md", "---\nroles: [developer]\nBody.\n")
        self.machine_text("meditations/no-colon.md", "---\nline: A line.\nwhen\n---\n")
        self.assertEqual("", self.section())

    def test_a_rule_file_without_an_id_in_its_name_is_not_a_rule(self):
        for name in ("red-test", "R_", "R-Red"):
            self.machine_text(f"rules/{name}.md", "Body.\n")
        self.assertEqual("", self.section())


class MergeByIdTest(PhilosophyTestCase):
    def test_the_project_rule_replaces_the_machine_one_of_same_id(self):
        self.machine_text("rules/R-red-test.md", "Machine way.\n")
        self.project_text("rules/R-red-test.md", "Project way.\n")
        section = self.section()
        self.assertIn("### Rule R-red-test (project)\nProject way.", section)
        self.assertNotIn("Machine way.", section)

    def test_an_off_rule_disappears_from_this_project_and_only_it(self):
        self.machine_text("rules/R-red-test.md", "Machine way.\n")
        self.project_text("rules/R-red-test.md", "---\noff: true\n---\n")
        self.assertNotIn("R-red-test", self.section())
        for elsewhere in (str(self.folder()), None):
            with self.subTest(project=elsewhere):
                self.assertIn("Machine way.", philosophy.section("developer", elsewhere, self.plugin))

    def test_a_meditation_merges_and_is_removed_the_same_way(self):
        shipped = self.plugin_text("meditations/amor-fati.md", "---\nline: Shipped.\nwhen: [red]\n---\n")
        mine = self.machine_text("meditations/amor-fati.md", "---\nline: Mine.\nwhen: [report]\n---\n")
        self.assertIn(f"- report:\n  - {mine}: Mine.", self.section())
        self.assertNotIn(str(shipped), self.section())
        self.project_text("meditations/amor-fati.md", "---\noff: true\n---\n")
        self.assertEqual("", self.section())
        self.assertIn(str(mine), philosophy.section("developer", None, self.plugin))

    def test_the_replacing_rule_carries_its_own_roles(self):
        self.machine_text("rules/R-red-test.md", "Machine way.\n")
        self.project_text("rules/R-red-test.md", "---\nroles: [reviewer]\n---\nReview it.\n")
        self.assertEqual("", self.section("developer"))


class ValuesTest(PhilosophyTestCase):
    """Values stack; a `values.md` with `off: true` discards those below (bdridi/runwright#136)."""

    def setUp(self):
        super().setUp()
        self.plugin_text("values.md", "Shipped value.\n")

    def test_the_values_of_each_layer_stack_under_their_name(self):
        self.machine_text("values.md", "Readability first.\n")
        self.assertIn("### Values (plugin)\nShipped value.\n### Values (machine)\nReadability first.", self.section())

    def test_a_values_off_replaces_the_values_below_with_its_own_for_this_project_only(self):
        self.machine_text("values.md", "Readability first.\n")
        self.project_text("values.md", "---\noff: true\n---\nShip weekly.\n")
        section = self.section()
        self.assertIn("### Values (project)\nShip weekly.", section)
        self.assertNotIn("Shipped value.", section)
        self.assertNotIn("Readability first.", section)
        elsewhere = philosophy.section("developer", str(self.folder()), self.plugin)
        self.assertIn("Shipped value.", elsewhere)
        self.assertIn("Readability first.", elsewhere)

    def test_a_values_off_without_text_leaves_no_value(self):
        self.machine_text("values.md", "---\noff: true\n---\n")
        for project in (str(self.project), None):
            with self.subTest(project=project):
                self.assertNotIn("### Values", philosophy.section("developer", project, self.plugin))

    def test_the_values_above_a_values_off_stack_on_its_own(self):
        self.machine_text("values.md", "---\noff: true\n---\nReadability first.\n")
        self.project_text("values.md", "Project value.\n")
        section = self.section()
        self.assertIn("### Values (machine)\nReadability first.\n### Values (project)\nProject value.", section)
        self.assertNotIn("Shipped value.", section)

    def test_the_discarded_values_leave_the_fingerprint_and_the_off_file_stays(self):
        self.machine_text("values.md", "---\noff: true\n---\n")
        layers = [layer for layer, inside, _ in philosophy.files(str(self.project), self.plugin)
                  if inside == "philosophy/values.md"]
        self.assertEqual(["machine"], layers)


class LayerSummaryTest(PhilosophyTestCase):
    def test_without_any_text_anywhere_there_is_no_philosophy(self):
        self.assertEqual("no philosophy", philosophy.layer_summary(str(self.project), self.plugin))


class SamePhilosophyForAllTest(PhilosophyTestCase):
    """`runwright instructions` gives any agent the section its prompt would have."""

    def setUp(self):
        super().setUp()
        self.machine_text("values.md", "Readability first.\n")
        self.machine_text("rules/R-mission-report.md", "---\nroles: [captain]\n---\nReport the mission.\n")

    def described(self, agent: str) -> str:
        return describe(agent, agent, str(self.project), self.plugin)

    def test_the_description_of_a_role_carries_the_section_of_its_turn_unchanged(self):
        with mock.patch.object(philosophy, "plugin_root", lambda: self.plugin):
            turn = developer_prompt(self.project)
        self.assertIn(self.section("developer"), turn)
        self.assertIn(self.section("developer"), self.described("developer"))

    def test_the_first_mate_and_the_captain_read_the_section_of_their_agent(self):
        for agent in ("first-mate", "captain"):
            with self.subTest(agent=agent):
                self.assertIn(self.section(agent), self.described(agent))
        self.assertIn("R-mission-report", self.described("captain"))
        self.assertNotIn("R-mission-report", self.described("first-mate"))


class ShippedMeditationsTest(PhilosophyTestCase):
    """The plugin ships the starting meditations; its rules wait for a set (bdridi/runwright#129)."""

    def setUp(self):
        super().setUp()
        self.shipped = philosophy.section("developer", str(self.project))

    def test_the_plugin_ships_the_nine_meditations_at_their_moments(self):
        listed, moment = {}, None
        for line in self.shipped.splitlines():
            if line.startswith("- "):
                moment = line[2:-1]
            elif line.startswith("  - "):
                path, _, aphorism = line[4:].partition(": ")
                self.assertTrue(aphorism, path)
                self.assertEqual(ROOT / "philosophy" / "meditations", Path(path).parent)
                listed.setdefault(moment, []).append(Path(path).stem)
        self.assertEqual(SEEDS, listed)

    def test_the_structure_check_finds_nothing_in_them(self):
        # the checked layer is the strongest one: the machine, set here on the plugin folder
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(ROOT)}):
            self.assertEqual([], philosophy.layer_problems(None))

    def test_a_developer_without_a_set_gets_no_rule_from_the_plugin(self):
        self.assertNotIn("### Rule", self.shipped)


class ShippedValuesTest(PhilosophyTestCase):
    """On a fresh install, every agent reads the plugin's default values (bdridi/runwright#136)."""

    def test_each_agent_reads_the_plugin_values_in_their_order(self):
        for agent in AGENT_SKILLS:
            with self.subTest(agent=agent):
                described = describe(agent, agent, str(self.project))
                _, _, values = described.partition("### Values (plugin)\n")
                values = values.partition("\n### ")[0]
                self.assertEqual(["Say what is true", "Validate before building", "Ask rather than improvise",
                                  "Make the smallest change", "Check, don't assume"],
                                 re.findall(r"^\d\. \*\*(.+)\.\*\*", values, re.MULTILINE))


class CoresTest(unittest.TestCase):
    def test_each_core_says_to_open_the_meditations_of_its_moment(self):
        for skill in AGENT_SKILLS:
            with self.subTest(skill=skill):
                core = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn(philosophy.MOMENTS_LINE, core)


def developer_prompt(project: Path) -> str:
    state = RunState(id="r1", workflow="build", family="building", project="acme/app", issue=1,
                     context={"repo_path": str(project)})
    return prompt(Role("developer", "developer", results=["done"]), state, FakeNode("code"), "")


if __name__ == "__main__":
    unittest.main()
