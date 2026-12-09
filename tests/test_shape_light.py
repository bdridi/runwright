"""Shape light (#180) : le second plugin du marketplace, qui cadre dans une session cloud de Claude (ADR 0005)."""

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from runwright import commands

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "runwright-shape"
MANIFEST = PLUGIN / ".claude-plugin" / "plugin.json"
SKILL = PLUGIN / "skills" / "shape-light" / "SKILL.md"
LINKS = ("bin", "runwright", "config", "philosophy",
         "skills/product", "skills/architect", "skills/ux", "skills/ddd")
CLOUD_PYTHON = (3, 11)


def _real_files(folder: Path) -> set[Path]:
    """Les fichiers du dossier qui ne passent par aucun lien symbolique."""
    return {Path(parent) / name for parent, _, names in os.walk(folder) for name in names
            if not (Path(parent) / name).is_symlink()}


def _write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def _shipped_method(role: str) -> Path:
    return ROOT / "skills" / role / "method.md"


class PluginTest(unittest.TestCase):
    def test_le_marketplace_liste_le_plugin_dans_son_propre_dossier(self):
        marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
        sources = {plugin["name"]: plugin["source"] for plugin in marketplace["plugins"]}
        self.assertEqual("./plugins/runwright-shape", sources.get("runwright-shape"))

    def test_le_manifeste_n_a_pas_de_version_chaque_commit_en_est_une(self):
        manifest = json.loads(MANIFEST.read_text())
        self.assertEqual("runwright-shape", manifest["name"])
        self.assertNotIn("version", manifest)

    def test_chaque_fichier_partage_est_un_lien_relatif_vers_celui_du_repo(self):
        for link in LINKS:
            with self.subTest(link=link):
                self.assertTrue((PLUGIN / link).is_symlink())
                self.assertFalse(os.path.isabs(os.readlink(PLUGIN / link)))
                self.assertEqual(ROOT / link, (PLUGIN / link).resolve())

    def test_les_seuls_fichiers_propres_au_plugin_sont_son_manifeste_et_son_skill(self):
        self.assertEqual({MANIFEST, SKILL}, _real_files(PLUGIN))

    def test_le_skill_est_la_commande_runwright_shape_shape_light(self):
        [command] = commands.slash_commands(PLUGIN / "skills")
        self.assertEqual("shape-light", command["name"])
        self.assertTrue(command["usage"].startswith("/runwright-shape:shape-light"), command["usage"])
        self.assertEqual(1, len(command["examples"]))


class ResolverTestCase(unittest.TestCase):
    """Le résolveur lancé par le `bin` du plugin, depuis un projet, avec un `RUNWRIGHT_HOME` neuf et vide."""

    def setUp(self):
        self.project, self.home = self.folder(), self.folder()

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).resolve()

    def instructions(self, role: str) -> str:
        done = subprocess.run([sys.executable, str(PLUGIN / "bin" / "runwright"), "instructions", "--role", role],
                              cwd=self.project, env={**os.environ, "RUNWRIGHT_HOME": str(self.home)},
                              capture_output=True, text=True)
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        return done.stdout


class ProjectLayersTest(ResolverTestCase):
    def setUp(self):
        super().setUp()
        self.override = _write(self.project, ".runwright/roles/product.override.md", "project way of framing")
        self.extend = _write(self.project, ".runwright/roles/architect.extend.md", "project way of advising")

    def test_l_override_du_projet_remplace_la_methode_du_plugin(self):
        _write(self.project, ".runwright/config.toml", "")
        output = self.instructions("product")
        self.assertIn(f"- method (project override): {self.override}", output)
        self.assertNotIn(str(_shipped_method("product")), output)

    def test_l_extend_du_projet_se_lit_apres_la_methode_du_plugin_avec_la_preseance(self):
        _write(self.project, ".runwright/config.toml", "")
        self.assertIn(f"- method (plugin): {_shipped_method('architect')}\n"
                      f"- extend (project): {self.extend}\n"
                      "Precedence: ", self.instructions("architect"))

    def test_sans_config_de_projet_le_plugin_seul_s_applique_et_rien_ne_manque(self):
        for role in ("product", "architect"):
            with self.subTest(role=role):
                output = self.instructions(role)
                self.assertIn(f"Read your method before you start: {_shipped_method(role)}", output)
                self.assertIn("## The director's philosophy", output)
                self.assertNotIn(str(self.project), output)
                self.assertNotIn("missing", output.lower())


class CloudPythonTest(unittest.TestCase):
    def test_le_code_du_resolveur_se_lit_avec_le_python_d_une_session_cloud(self):
        for path in [ROOT / "bin" / "runwright", *sorted((ROOT / "runwright").rglob("*.py"))]:
            with self.subTest(path=str(path.relative_to(ROOT))):
                ast.parse(path.read_text(encoding="utf-8"), feature_version=CLOUD_PYTHON)


if __name__ == "__main__":
    unittest.main()
