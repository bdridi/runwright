"""The first module discovery loads: it imports `tests`, which puts the plugin's folder on Python's path."""

import unittest
from pathlib import Path

from tests import PLUGIN

import runwright


class PluginPathTest(unittest.TestCase):
    def test_the_suite_tests_the_plugin_folder(self):
        """@plugin-ships-only-what-runs-C2"""
        self.assertEqual(PLUGIN / "runwright", Path(runwright.__file__).resolve().parent)
