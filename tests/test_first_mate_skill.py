import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"


def skill(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


class FirstMateSkillTest(unittest.TestCase):
    def test_a_milestone_mission_is_left_to_doctor(self):
        self.assertNotIn("milestone mission", skill("first-mate"))
        self.assertNotIn("--from-milestone", skill("first-mate"))

    def test_c3_a_question_to_the_director_is_carried_to_them_never_settled(self):
        """@product-decides-by-trust-C3, @architect-decides-by-trust-C3"""
        for agent in ("first-mate", "captain"):
            text = skill(agent)
            for rule in ("**A question of product or the architect to the owner is the director's** "
                         "(`product asks owner: ...`, `architect asks owner: ...`): never answer it",
                         'runwright remedy <run> answer --answer "<their words>"`, without `--decided-alone`',
                         "send_back --node choices"):
                with self.subTest(agent=agent, rule=rule):
                    self.assertIn(rule, text)
            escalated = text.split("## Escalate to the director")[1].split("\n## ")[0]
            self.assertIn("a question of product or the architect", escalated)

    def test_c2_the_reason_of_a_held_merge_reaches_the_director(self):
        """@product-decides-by-trust-C2"""
        for agent in ("first-mate", "captain"):
            with self.subTest(agent):
                self.assertIn("pass on the reason it gives", skill(agent))

    def test_it_says_how_to_talk_to_the_director(self):
        first_mate = skill("first-mate")
        self.assertIn("## Talking to the director", first_mate)
        for rule in ("> **Type** · subject · what you expect from them", "one table per project",
                     "Never cite a ticket by its number alone", "block marked `text`", "one question per message"):
            self.assertIn(rule, first_mate)


if __name__ == "__main__":
    unittest.main()
