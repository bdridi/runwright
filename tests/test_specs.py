"""Where a project's specs live (`runwright/specs.py`, #200)."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


class RefusalTest(unittest.TestCase):
    def setUp(self):
        self.project, machine = self.folder(), self.folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(machine)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def refusal(self, *folders: str) -> str | None:
        for folder in folders:
            (self.project / folder).mkdir(parents=True)
        return specs.refusal({"project_dir": str(self.project), "repos": [{"name": "app", "path": str(self.project)}]})

    def test_features_at_the_root_without_a_setting_are_refused_with_both_ways_out(self):
        message = self.refusal("features")
        self.assertIn('set `[specs] dir = "."` in `.runwright/config.toml`', message)
        self.assertIn("move `features/` and `capabilities/` into `specs/`", message)
        self.assertIn("Nothing was written.", message)

    def test_capabilities_alone_at_the_root_are_refused(self):
        self.assertIsNotNone(self.refusal("capabilities"))

    def test_a_project_that_sets_its_root_is_not_refused(self):
        (self.project / ".runwright").mkdir()
        (self.project / ".runwright" / "config.toml").write_text('[specs]\ndir = "."\n')
        self.assertIsNone(self.refusal("features"))

    def test_a_specs_folder_beside_another_features_folder_is_not_refused(self):
        self.assertIsNone(self.refusal("features", "specs/features"))

    def test_a_new_project_without_either_folder_is_not_refused(self):
        self.assertIsNone(self.refusal())


if __name__ == "__main__":
    unittest.main()
