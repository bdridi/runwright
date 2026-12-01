"""Tests du lanceur `bin/runwright-launcher` : la version la plus haute du cache de Claude Code, en ordre numérique ;
et un vrai lancement sur un faux `CLAUDE_CONFIG_DIR` (jamais le vrai `~/.claude`)."""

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

    def test_prend_la_version_la_plus_haute_en_ordre_numerique(self):
        for version in ("0.5.5", "0.5.10", "0.6.0", "0.10.0", "0.9.2"):
            self._plugin(version)
        self.assertEqual(self.launcher.newest_entry(self.claude).parent.parent.name, "0.10.0")

    def test_0_5_10_passe_devant_0_5_9(self):
        self._plugin("0.5.9")
        self._plugin("0.5.10")
        self.assertEqual(self.launcher.newest_entry(self.claude).parent.parent.name, "0.5.10")

    def test_ignore_un_dossier_qui_n_est_pas_une_version(self):
        self._plugin("0.6.0")
        for odd in ("9.9.9-beta", "latest", "1.0", "abc"):
            self._plugin(odd)
        self.assertEqual(self.launcher.newest_entry(self.claude).parent.parent.name, "0.6.0")

    def test_le_nom_du_marketplace_ne_compte_pas(self):
        self._plugin("0.6.0", marketplace="runwright-local")
        self._plugin("0.7.0", marketplace="some-github-marketplace")
        self.assertEqual(self.launcher.newest_entry(self.claude).parent.parent.name, "0.7.0")

    def test_aucun_plugin_rend_none(self):
        self.assertIsNone(self.launcher.newest_entry(self.claude))

    def test_porte_son_marqueur_en_deuxieme_ligne_apres_le_shebang(self):
        lines = LAUNCHER.read_text().splitlines()
        self.assertEqual(lines[:2], ["#!/usr/bin/env python3", "# runwright-launcher"])
        self.assertTrue(os.access(LAUNCHER, os.X_OK))


class LauncherRunTest(unittest.TestCase):
    """Le lanceur pour de vrai, dans un process, sur un faux dossier de Claude Code."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.claude = Path(folder.name)

    def _run(self, *argv):
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.claude)}
        return subprocess.run([sys.executable, str(LAUNCHER), *argv], env=env, capture_output=True, text=True)

    def test_execute_le_bin_de_la_version_la_plus_haute_avec_ses_arguments(self):
        for version in ("0.5.5", "0.5.10", "0.6.0", "not-a-version"):
            entry = self.claude / "plugins/cache/runwright-local/runwright" / version / "bin" / "runwright"
            entry.parent.mkdir(parents=True)
            entry.write_text(f"import sys\nprint('{version}', *sys.argv[1:])\n")
        done = self._run("status", "--project", "acme/app")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "0.6.0 status --project acme/app"))

    def test_sans_plugin_sort_avec_1_et_dit_comment_l_installer(self):
        done = self._run("status")
        self.assertEqual(done.returncode, 1)
        self.assertIn("/plugin install runwright@runwright-local", done.stderr)


if __name__ == "__main__":
    unittest.main()
