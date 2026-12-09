"""Shape light (#180) : le second plugin du marketplace, qui cadre dans une session cloud de Claude (ADR 0005)."""

import ast
import json
import os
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


class CloudPythonTest(unittest.TestCase):
    def test_le_code_du_resolveur_se_lit_avec_le_python_d_une_session_cloud(self):
        for path in [ROOT / "bin" / "runwright", *sorted((ROOT / "runwright").rglob("*.py"))]:
            with self.subTest(path=str(path.relative_to(ROOT))):
                ast.parse(path.read_text(encoding="utf-8"), feature_version=CLOUD_PYTHON)


if __name__ == "__main__":
    unittest.main()
