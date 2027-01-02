"""Tests of the skill `/runwright:feedback` and of the agents that lead to it (docs/architecture.md §8.2.1)."""

import unittest

from tests import PLUGIN

SKILLS = PLUGIN / "skills"


def skill(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


class FeedbackSkillTest(unittest.TestCase):
    def test_the_director_s_yes_comes_before_the_confirmation(self):
        """@feedback-C1, @feedback-C2"""
        text = skill("feedback")
        self.assertIn("**Wait for their yes.**", text)
        self.assertLess(text.index("**Wait for their yes.**"), text.index("--confirm"))
        self.assertIn("A new preview needs a new yes", text)

    def test_the_first_mate_and_the_captain_are_led_to_it_by_the_refusal_of_file_issue(self):
        """@feedback-C5"""
        for agent in ("first-mate", "captain"):
            with self.subTest(agent=agent):
                [filing] = [line for line in skill(agent).splitlines() if line.startswith("- **File the defects you see")]
                self.assertIn("refusal names `runwright feedback`", filing)
                self.assertIn("/runwright:feedback", filing)

    def test_a_recurred_defect_leads_to_it_too(self):
        [recurred] = [line for line in skill("first-mate").splitlines() if "`defect.recurred` fact" in line
                      and line.startswith("- **")]
        self.assertIn("/runwright:feedback", recurred)


if __name__ == "__main__":
    unittest.main()
