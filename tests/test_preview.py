"""The preview of a screen (#182): a branch of its own, which the issue points to and nobody compares to the pixel.
Its mechanics are Runwright's, in the product's core, and the two roles that build and review say their part (#281)."""

import re
import unittest
from pathlib import Path

from tests import PLUGIN

ROOT = Path(__file__).resolve().parent.parent


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ReviewRuleTest(unittest.TestCase):
    def test_the_reviewer_judges_the_criteria_never_the_likeness(self):
        reviewer = _skill("reviewer")
        self.assertIn("check the criteria, never the likeness to its screenshots", reviewer)
        self.assertIn("never block on a difference with them", reviewer)

    def test_the_developer_says_where_and_why_it_departs_from_the_preview(self):
        self.assertIn("when you depart from it for a reason (a component's constraint, a forgotten case), say where "
                      "and why in your report", _skill("developer"))

    def test_no_core_sends_to_a_rule_or_a_skill_the_plugin_no_longer_ships(self):
        for path in sorted((PLUGIN / "skills").glob("*/*.md")):
            with self.subTest(file=path.relative_to(ROOT).as_posix()):
                self.assertEqual([], re.findall(r"rule `ux`|rule `ddd`|skill `ddd`|R-preview-not-compared", _text(path)))


def _skill(name: str) -> str:
    return _text(PLUGIN / "skills" / name / "SKILL.md")


class PreviewBranchTest(unittest.TestCase):
    def test_the_preview_starts_from_the_default_branch_and_is_pushed_on_its_own(self):
        preview = _skill("product")
        self.assertIn('git worktree add -b preview/<slug> "$(mktemp -d)/preview" origin/<default branch>', preview)
        self.assertIn("git push -u origin preview/<slug>", preview)
        self.assertNotIn("drop the preview code", preview)
        self.assertNotIn("with the feature, keep", preview)

    def test_nothing_of_it_enters_the_specs_and_only_the_director_deletes_it(self):
        preview = _skill("product")
        self.assertIn("Nothing of it enters the specs branch, its pull request or the specs root", preview)
        self.assertIn("The director deletes the branch, never you", preview)
        self.assertIn("is written as a criterion, checkable and testable, never as a screenshot", preview)

    def test_shaping_and_product_say_the_exception_to_their_boundary(self):
        for name in ("shape", "product"):
            with self.subTest(skill=name):
                self.assertIn("preview/<slug>", _skill(name))


class IssuePointsToPreviewTest(unittest.TestCase):
    def test_the_issue_links_the_branch_and_each_capture_or_says_it_is_skipped(self):
        preview = _skill("product")
        self.assertIn("https://github.com/<repo>/tree/preview/<slug>", preview)
        self.assertIn("https://github.com/<repo>/blob/preview/<slug>/<path of the screenshot>", preview)

    def test_the_format_of_the_product_drafts_carries_the_section(self):
        product = _skill("product")
        self.assertIn("`## Preview`", product)
        self.assertIn("`Preview: skipped`", product)


class PreviewRuleIsCoreTest(unittest.TestCase):
    def test_the_product_marks_the_place_and_format_as_core_and_reports_a_contrary_project_line(self):
        preview = _skill("product")
        self.assertIn("are not overridable", preview)
        self.assertIn("say so to the director before writing anything", preview)

    def test_the_product_says_nothing_when_the_project_has_no_line_on_the_preview(self):
        self.assertIn("A project that says nothing on the preview's place: say nothing about it.", _skill("product"))

    def test_both_shaping_skills_read_the_project_rules_for_a_preview_line_and_report_it(self):
        for path in (PLUGIN / "skills" / "shape", ROOT / "plugins" / "runwright-shape" / "skills" / "shape-light"):
            with self.subTest(skill=path.name):
                text = _text(path / "SKILL.md")
                self.assertIn("read the project's `AGENTS.md`", text)
                self.assertIn("for a line on the preview", text)
                self.assertIn("the product's core is followed", text)
                self.assertIn("reported to the director before any file is written", text)

class ArtifactDeploymentTest(unittest.TestCase):
    def test_on_the_directors_ask_the_session_publishes_and_gives_the_link(self):
        preview = _skill("product")
        self.assertIn("Only when the director asks", preview)
        self.assertIn("`publish_files`", preview)
        self.assertIn("give the director its link", preview)
        self.assertIn("never share nor delete it", preview)

    def test_the_deployed_preview_has_only_fake_data_and_makes_no_request(self):
        preview = _skill("product")
        self.assertIn("Its data are only the fake-data states bundled in the page", preview)
        self.assertIn("it makes no request to any endpoint, relative ones included", preview)
        self.assertIn("Check that in the browser before giving the link", preview)

    def test_a_change_is_committed_first_then_the_same_artifact_is_republished(self):
        preview = _skill("product")
        commit = preview.index("A change is committed on `preview/<slug>` first")
        republish = preview.index("the same artifact is republished")
        self.assertLess(commit, republish)
        self.assertIn("(`get_artifact`, `list_files`)", preview)
        self.assertIn("`mode: \"replace\"`", preview)
        self.assertIn("say it is updated, with no new link", preview)

    def test_the_branch_stays_the_reference_and_the_issue_has_no_artifact_link(self):
        preview = _skill("product")
        self.assertIn("The deployment changes nothing of the yes", preview)
        self.assertIn("which stays the reference", preview)
        self.assertIn("never a claude.ai link", preview)

    def test_without_the_artifact_tools_the_session_says_so_and_keeps_the_screenshots(self):
        preview = _skill("product")
        self.assertIn("Without the `claude-artifacts` tools (a cloud session, for instance)", preview)
        self.assertIn("cannot be built as static files, say so in one line, work around nothing", preview)
        self.assertIn("go on with the screenshots", preview)


if __name__ == "__main__":
    unittest.main()
