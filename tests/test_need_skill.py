import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"


class NeedSkillTest(unittest.TestCase):
    def setUp(self):
        self.need = (SKILLS / "need" / "SKILL.md").read_text()
        self.product = (SKILLS / "product" / "SKILL.md").read_text()

    def test_c8_it_files_with_no_status_as_the_product(self):
        for text in ("runwright file-issue", "--status none", "--caller product"):
            self.assertIn(text, self.need)

    def test_c3_a_duplicate_is_commented(self):
        self.assertIn("gh issue comment", self.need)

    def test_c1_it_is_no_run(self):
        self.assertNotIn("runwright report", self.need.replace("no `runwright report`", ""))

    def test_c4_the_product_core_names_the_types_and_the_decision(self):
        for text in ("`Bug`", "`Task`", "`Opportunity`", "`Need`", "`Idea`", "Director's decision"):
            self.assertIn(text, self.product)
        self.assertIn("Never `Feature`", self.product)
