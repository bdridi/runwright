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

class ArtifactDeploymentTest(unittest.TestCase):
    def test_on_the_directors_ask_the_session_publishes_and_gives_the_link(self):
        ux = _skill("ux")
        self.assertIn("Only when the director asks", ux)
        self.assertIn("`publish_files`", ux)
        self.assertIn("give the director its link", ux)
        self.assertIn("never share nor delete it", ux)

    def test_the_deployed_preview_has_only_fake_data_and_makes_no_request(self):
        ux = _skill("ux")
        self.assertIn("Its data are only the named fake-data states bundled in the page", ux)
        self.assertIn("it makes no request to any endpoint, relative ones included", ux)
        self.assertIn("Check that in the browser before giving the link", ux)

    def test_a_change_is_committed_first_then_the_same_artifact_is_republished(self):
        ux = _skill("ux")
        commit = ux.index("A change is committed on `preview/<slug>` first")
        republish = ux.index("the same artifact is republished")
        self.assertLess(commit, republish)
        self.assertIn("(`get_artifact`, `list_files`)", ux)
        self.assertIn("`mode: \"replace\"`", ux)
        self.assertIn("say it is updated, with no new link", ux)

    def test_the_branch_stays_the_reference_and_the_issue_has_no_artifact_link(self):
        ux = _skill("ux")
        self.assertIn("The deployment changes nothing of the yes", ux)
        self.assertIn("which stays the reference", ux)
        self.assertIn("never a claude.ai link", ux)

    def test_without_the_artifact_tools_the_session_says_so_and_keeps_the_screenshots(self):
        ux = _skill("ux")
        self.assertIn("Without the `claude-artifacts` tools (a cloud session, for instance)", ux)
        self.assertIn("cannot be built as static files, say so in one line, work around nothing", ux)
        self.assertIn("go on with the screenshots", ux)


if __name__ == "__main__":
    unittest.main()
