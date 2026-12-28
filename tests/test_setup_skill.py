"""What `/runwright:setup` asks of the harness, and what the documentation says of it
(`specs/features/setup-offers-the-harness.md`, bdridi/runwright#329)."""

import unittest

from runwright import config_file
from tests import PLUGIN

HARNESS = "https://github.com/bdridi/harness"
INSTALL = "claude plugin install mainstay@bdridi"


class SetupSkillOffersTheHarnessTest(unittest.TestCase):
    def setUp(self):
        self.setup_skill = (PLUGIN / "skills" / "setup" / "SKILL.md").read_text(encoding="utf-8")

    def test_c1_it_offers_the_harness_only_to_bare_roles(self):
        """@setup-offers-the-harness-C1"""
        for text in ("6. **Roles.**", "`roles: bare`", "ask nothing and touch nothing", HARNESS):
            self.assertIn(text, self.setup_skill)

    def test_c1_on_a_yes_it_runs_the_four_commands_in_order(self):
        """@setup-offers-the-harness-C1"""
        step = self.setup_skill.partition("6. **Roles.**")[2]
        places = [step.find(command) for command in (
            "claude plugin marketplace add bdridi/agent-plugins", "claude plugin marketplace update bdridi",
            INSTALL, "runwright config --attach-example")]
        self.assertNotIn(-1, places)
        self.assertEqual(sorted(places), places)

    def test_c2_on_a_no_it_writes_nothing_and_says_the_offer_comes_back(self):
        """@setup-offers-the-harness-C2"""
        self.assertIn("install nothing, write nothing, and say the offer comes back at the next `/runwright:setup`",
                      self.setup_skill)

    def test_c1_the_harness_s_plugin_is_the_one_exception_to_what_it_writes(self):
        """@setup-offers-the-harness-C1"""
        self.assertIn("never write `~/.claude/` yourself", self.setup_skill)
        self.assertIn("The one exception is the harness's plugin", self.setup_skill)

    def test_c1_the_plugin_it_installs_is_the_one_the_example_names(self):
        """@setup-offers-the-harness-C1"""
        entries = [entry for table in config_file.example()["roles"].values()
                   for listed in table.values() for entry in listed]
        self.assertEqual({INSTALL.split()[-1].partition("@")[0]}, {entry.partition(":")[0] for entry in entries})


if __name__ == "__main__":
    unittest.main()
