"""The preview of a screen (#182): a branch of its own, which the issue points to and nobody compares to the pixel."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "philosophy" / "rules"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ReviewRuleTest(unittest.TestCase):
    def test_the_reviewer_judges_the_criteria_never_the_likeness(self):
        rule = _text(RULES / "R-preview-not-compared.md")
        self.assertIn("set: ux\nroles: [developer, reviewer]\n", rule)
        self.assertIn("never the likeness to the screenshots", rule)
        self.assertFalse((RULES / "R-preview-compared.md").exists())

    def test_the_ux_rule_names_the_rule_that_exists(self):
        named = re.findall(r"R-[a-z-]+[a-z]", _text(ROOT / "skills" / "ux" / "SKILL.md"))
        self.assertEqual([], [rule for rule in named if not (RULES / f"{rule}.md").exists()])


def _skill(name: str) -> str:
    return _text(ROOT / "skills" / name / "SKILL.md")


class PreviewBranchTest(unittest.TestCase):
    def test_the_preview_starts_from_the_default_branch_and_is_pushed_on_its_own(self):
        ux = _skill("ux")
        self.assertIn('git worktree add -b preview/<slug> "$(mktemp -d)/preview" origin/<default branch>', ux)
        self.assertIn("git push -u origin preview/<slug>", ux)
        self.assertNotIn("drop the preview code", ux)
        self.assertNotIn("with the feature, keep", ux)

    def test_nothing_of_it_enters_the_specs_and_only_the_director_deletes_it(self):
        ux = _skill("ux")
        self.assertIn("Nothing of it enters the specs branch, its pull request or the specs root", ux)
        self.assertIn("the director deletes it, never you", ux)
        self.assertIn("is written as a criterion, never as a screenshot", ux)

    def test_shaping_and_product_say_the_exception_to_their_boundary(self):
        for name in ("shape", "product"):
            with self.subTest(skill=name):
                self.assertIn("preview/<slug>", _skill(name))


class IssuePointsToPreviewTest(unittest.TestCase):
    def test_the_issue_links_the_branch_and_each_capture_or_says_it_is_skipped(self):
        ux = _skill("ux")
        self.assertIn("https://github.com/<repo>/tree/preview/<slug>", ux)
        self.assertIn("https://github.com/<repo>/blob/preview/<slug>/<path of the screenshot>", ux)

    def test_the_format_of_the_product_drafts_carries_the_section(self):
        product = _skill("product")
        self.assertIn("`## Preview`", product)
        self.assertIn("`Preview: skipped`", product)


class PreviewRuleIsCoreTest(unittest.TestCase):
    def test_ux_marks_the_place_and_format_as_core_and_reports_a_contrary_project_line(self):
        ux = _skill("ux")
        self.assertIn("are the core of this rule, not overridable", ux)
        self.assertIn("say so to the director before writing anything", ux)

    def test_ux_says_nothing_when_the_project_has_no_line_on_the_preview(self):
        self.assertIn("A project that says nothing on the preview's place: say nothing about it.", _skill("ux"))

    def test_both_shaping_skills_read_the_project_rules_for_a_preview_line_and_report_it(self):
        for path in (ROOT / "skills" / "shape", ROOT / "plugins" / "runwright-shape" / "skills" / "shape-light"):
            with self.subTest(skill=path.name):
                text = _text(path / "SKILL.md")
                self.assertIn("read the project's `AGENTS.md`", text)
                self.assertIn("for a rule on the preview", text)
                self.assertIn("reported to the director before any file is written", text)


if __name__ == "__main__":
    unittest.main()
