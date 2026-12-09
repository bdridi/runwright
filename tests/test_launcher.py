"""Tests of the launcher `bin/runwright-launcher`: the highest version of the Claude Code cache, in numeric order;
and a real launch on a fake `CLAUDE_CONFIG_DIR` (never the real `~/.claude`)."""

import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parent.parent / "bin" / "runwright-launcher"


def load_launcher():
    loader = importlib.machinery.SourceFileLoader("runwright_launcher", str(LAUNCHER))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.launcher = load_launcher()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.claude = Path(folder.name)

    def _plugin(self, version: str, marketplace: str = "runwright-local") -> Path:
        entry = self.claude / "plugins" / "cache" / marketplace / "runwright" / version / "bin" / "runwright"
        entry.parent.mkdir(parents=True)
        entry.write_text(f"import sys\nprint('{version}', *sys.argv[1:])\n")
        return entry

    def test_takes_the_highest_version_in_numeric_order(self):
        for version in ("0.5.5", "0.5.10", "0.6.0", "0.10.0", "0.9.2"):
            self._plugin(version)
        self.assertEqual(self.launcher.newest_entry(self.claude).parent.parent.name, "0.10.0")

    def test_0_5_10_goes_before_0_5_9(self):
        self._plugin("0.5.9")
        self._plugin("0.5.10")
        self.assertEqual(self.launcher.newest_entry(self.claude).parent.parent.name, "0.5.10")

    def test_ignores_a_folder_that_is_not_a_version(self):
        self._plugin("0.6.0")
        for odd in ("9.9.9-beta", "latest", "1.0", "abc"):
            self._plugin(odd)
        self.assertEqual(self.launcher.newest_entry(self.claude).parent.parent.name, "0.6.0")

    def test_the_marketplace_name_does_not_count(self):
        self._plugin("0.6.0", marketplace="runwright-local")
        self._plugin("0.7.0", marketplace="some-github-marketplace")
        self.assertEqual(self.launcher.newest_entry(self.claude).parent.parent.name, "0.7.0")

    def test_no_plugin_returns_none(self):
        self.assertIsNone(self.launcher.newest_entry(self.claude))

    def test_carries_its_marker_on_the_second_line_after_the_shebang(self):
        lines = LAUNCHER.read_text().splitlines()
        self.assertEqual(lines[:2], ["#!/usr/bin/env python3", "# runwright-launcher"])
        self.assertTrue(os.access(LAUNCHER, os.X_OK))


class LauncherRunTest(unittest.TestCase):
    """The launcher for real, in a process, on a fake Claude Code folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.claude = Path(folder.name)

    def _run(self, *argv):
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.claude)}
        return subprocess.run([sys.executable, str(LAUNCHER), *argv], env=env, capture_output=True, text=True)

    def test_runs_the_bin_of_the_highest_version_with_its_arguments(self):
        for version in ("0.5.5", "0.5.10", "0.6.0", "not-a-version"):
            entry = self.claude / "plugins/cache/runwright-local/runwright" / version / "bin" / "runwright"
            entry.parent.mkdir(parents=True)
            entry.write_text(f"import sys\nprint('{version}', *sys.argv[1:])\n")
        done = self._run("status", "--project", "acme/app")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "0.6.0 status --project acme/app"))

    def test_without_a_plugin_exits_with_1_and_says_how_to_install_it(self):
        done = self._run("status")
        self.assertEqual(done.returncode, 1)
        self.assertIn("/plugin install runwright@runwright", done.stderr)


if __name__ == "__main__":
    unittest.main()
