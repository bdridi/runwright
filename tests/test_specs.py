"""Where a project's specs live (`runwright/specs.py`, #200)."""

import unittest

from runwright import specs


class LineTest(unittest.TestCase):
    def test_the_line_names_the_feature_and_the_capability_under_the_root(self):
        self.assertEqual("Specs: root `docs/specs` ([specs] dir), from the home repo's folder: a feature in "
                         "`docs/specs/features/<slug>.md`, a capability in `docs/specs/capabilities/<slug>.md`.",
                         specs.line("docs/specs"))

    def test_the_home_folder_itself_as_root_adds_no_segment(self):
        self.assertIn("a feature in `features/<slug>.md`, a capability in `capabilities/<slug>.md`", specs.line("."))

    def test_the_root_is_the_setting_of_the_config(self):
        self.assertEqual("docs/specs", specs.root({"specs": {"dir": "docs/specs"}}))


if __name__ == "__main__":
    unittest.main()
