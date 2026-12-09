"""Isole toute la suite du vrai `~/.runwright/` : `discover -s tests` importe ce module avant le premier test."""

import os
import tempfile
import unittest
from pathlib import Path

from runwright import workflow

_HOME = tempfile.TemporaryDirectory(prefix="runwright-tests-")
os.environ["RUNWRIGHT_HOME"] = _HOME.name


class TestIsolatedHome(unittest.TestCase):
    def test_la_suite_ne_lit_pas_le_home_reel(self):
        """Les workflows de la machine ne sont pas ceux de `~/.runwright/workflows/`."""
        self.assertFalse(workflow.machine_dir().is_relative_to(Path.home() / ".runwright"))
