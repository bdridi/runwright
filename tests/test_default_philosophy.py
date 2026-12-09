"""The default philosophy: the rule sets a project lists, and those a role always reads
(bdridi/runwright#129)."""

import os
import unittest
from pathlib import Path
from unittest import mock

from runwright import philosophy
from tests.test_director_philosophy import PhilosophyTestCase, developer_prompt

ROOT = Path(__file__).resolve().parent.parent
RULES = sorted((ROOT / "philosophy" / "rules").glob("*.md"))
SKILL_TEXTS = {path: path.read_text(encoding="utf-8") for path in (ROOT / "skills").rglob("*.md")}
GONE = ("tdd", "bdd", "clean-code")  # their practices are rules: nothing left to keep in a skill


class SetsTestCase(PhilosophyTestCase):
    def lists(self, written: str) -> None:
        self.write(self.project / ".runwright" / "config.toml", f"[philosophy]\nsets = {written}\n")

    def plugin_rule(self, name: str, set_name: str) -> None:
        self.plugin_text(f"rules/{name}.md", f"---\nset: {set_name}\n---\nBody of {name}.\n")

    def philosophy_files(self) -> list[str]:
        return [inside for _, inside, _ in philosophy.files(str(self.project), self.plugin)]


class SetRuleTest(SetsTestCase):
    def setUp(self):
        super().setUp()
        self.plugin_rule("R-red-test", "tdd")

    def test_an_unlisted_set_is_not_read(self):
        self.lists('["clean-code"]')
        self.assertNotIn("R-red-test", self.section())

    def test_a_listed_set_is_read_under_a_title_naming_it(self):
        self.lists('["tdd"]')
        self.assertIn("### Rule R-red-test (plugin, set tdd)\nBody of R-red-test.", self.section())

    def test_a_set_written_alone_is_a_one_word_list(self):
        self.lists('"tdd"')
        self.assertIn("R-red-test", self.section())

    def test_the_diagnoser_reads_tdd_even_without_any_set(self):
        self.lists("[]")
        self.assertIn("R-red-test", self.section("diagnoser"))

    def test_the_reviewer_reads_clean_code_even_without_any_set(self):
        self.plugin_rule("R-intent-names", "clean-code")
        self.lists("[]")
        self.assertIn("R-intent-names", self.section("reviewer"))
        self.assertNotIn("R-intent-names", self.section("developer"))

    def test_an_unknown_set_never_applies(self):
        self.plugin_rule("R-pairing", "pairing")
        self.lists('["pairing"]')
        self.assertNotIn("R-pairing", self.section())

    def test_a_rule_without_a_set_is_read_as_before(self):
        self.plugin_text("rules/R-batch.md", "One batch of points.\n")
        self.assertIn("### Rule R-batch (plugin)\nOne batch of points.", self.section())


class SetsInTheFingerprintTest(SetsTestCase):
    def setUp(self):
        super().setUp()
        self.plugin_rule("R-given-when-then", "bdd")

    def test_the_rule_of_a_set_nobody_reads_is_not_in_it(self):
        self.lists("[]")
        self.assertNotIn("philosophy/rules/R-given-when-then.md", self.philosophy_files())

    def test_the_rule_of_a_listed_set_is_in_it(self):
        self.lists('["bdd"]')
        self.assertIn("philosophy/rules/R-given-when-then.md", self.philosophy_files())

    def test_the_rule_of_a_set_a_role_always_reads_is_in_it(self):
        self.plugin_rule("R-intent-names", "clean-code")
        self.lists("[]")
        self.assertIn("philosophy/rules/R-intent-names.md", self.philosophy_files())


def split(rule: Path) -> tuple[list[str], str]:
    """The front matter lines of a shipped rule, and its body."""
    _, meta, body = rule.read_text(encoding="utf-8").split("---\n", 2)
    return meta.splitlines(), body.strip()


class ShippedRulesTest(PhilosophyTestCase):
    """The practices the skills carried are the plugin's rules: moved, never copied."""

    def test_c1_a_project_listing_tdd_gives_the_rule_to_its_developer_and_nowhere_else(self):
        self.write(self.project / ".runwright" / "config.toml", '[philosophy]\nsets = ["tdd"]\n')
        _, body = split(ROOT / "philosophy" / "rules" / "R-red-test.md")
        self.assertIn(f"### Rule R-red-test (plugin, set tdd)\n{body}", developer_prompt(self.project))
        for line in body.splitlines():
            self.assertEqual([], [path for path, skill in SKILL_TEXTS.items() if line in skill], line)

    def test_each_shipped_rule_names_its_set_and_its_roles(self):
        self.assertEqual(21, len(RULES))
        for rule in RULES:
            with self.subTest(rule=rule.stem):
                meta = dict(line.split(": ", 1) for line in split(rule)[0])
                self.assertIn(meta["set"], philosophy.SETS)
                self.assertRegex(meta["roles"], r"^\[(product|architect|developer|diagnoser|reviewer)(, \w+)*\]$")

    def test_the_structure_check_finds_nothing_in_them(self):
        # the checked layer is the strongest one: the machine, set here on the plugin folder
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(ROOT)}):
            self.assertEqual([], philosophy.layer_problems(None))

    def test_no_line_of_a_rule_stayed_in_a_skill(self):
        for rule in RULES:
            for line in (line.strip() for line in split(rule)[1].splitlines()):
                if len(line) >= 20:
                    with self.subTest(rule=rule.stem, line=line):
                        self.assertEqual([], [path for path, skill in SKILL_TEXTS.items() if line in skill])

    def test_only_the_design_guides_remain_skills(self):
        for name in GONE:
            self.assertFalse((ROOT / "skills" / name).exists(), name)
        for guide in ("ddd", "ux"):
            self.assertTrue((ROOT / "skills" / guide / "SKILL.md").is_file(), guide)


if __name__ == "__main__":
    unittest.main()
