"""Isolates the whole suite from the real `~/.runwright/`: `discover -s tests` imports this before any test."""

import os
import tempfile
import unittest
from pathlib import Path

from runwright import workflow

_HOME = tempfile.TemporaryDirectory(prefix="runwright-tests-")
os.environ["RUNWRIGHT_HOME"] = _HOME.name


class TestIsolatedHome(unittest.TestCase):
    def test_the_suite_does_not_read_the_real_home(self):
        """The machine workflows are not those of `~/.runwright/workflows/`."""
        self.assertFalse(workflow.machine_dir().is_relative_to(Path.home() / ".runwright"))
