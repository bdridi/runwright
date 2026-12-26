import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"


def skill(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


class FirstMateSkillTest(unittest.TestCase):
    def test_a_milestone_mission_is_left_to_doctor(self):
        self.assertNotIn("milestone mission", skill("first-mate"))
        self.assertNotIn("--from-milestone", skill("first-mate"))

    def test_a_product_question_is_not_the_agents_to_settle(self):
        for agent in ("first-mate", "captain"):
            with self.subTest(agent):
                self.assertNotIn("product question", skill(agent).lower())

    def test_it_says_how_to_talk_to_the_director(self):
        first_mate = skill("first-mate")
        self.assertIn("## Talking to the director", first_mate)
        for rule in ("> **Type** · subject · what you expect from them", "one table per project",
                     "Never cite a ticket by its number alone", "block marked `text`", "one question per message"):
            self.assertIn(rule, first_mate)


if __name__ == "__main__":
    unittest.main()
