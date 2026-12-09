"""Shape light (#180) : le second plugin du marketplace, qui cadre dans une session cloud de Claude (ADR 0005)."""

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from runwright import commands, drafts

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "runwright-shape"
MANIFEST = PLUGIN / ".claude-plugin" / "plugin.json"
SKILL = PLUGIN / "skills" / "shape-light" / "SKILL.md"
# chaque lien du plugin et ce qu'il désigne dans le repo ; `bin` y est `cli` : claude.ai refuse un plugin avec un `bin/`
LINKS = {"cli": "bin", **{name: name for name in ("runwright", "config", "philosophy", "skills/product",
                                                  "skills/architect", "skills/ux", "skills/ddd")}}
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


def _step(name: str) -> str:
    """Le texte d'une étape du skill, de son titre au suivant."""
    steps = SKILL.read_text(encoding="utf-8").split("## Steps", 1)[1]
    [step] = [step for step in re.split(r"(?m)^(?=\d\. \*\*)", steps) if re.match(rf"\d\. \*\*{name}\*\*", step)]
    return step


def _skill_command() -> str:
    """La ligne du skill qui lance le résolveur."""
    [command] = [line for line in SKILL.read_text(encoding="utf-8").splitlines() if " instructions --role " in line]
    return command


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
        for link, target in LINKS.items():
            with self.subTest(link=link):
                self.assertTrue((PLUGIN / link).is_symlink())
                self.assertFalse(os.path.isabs(os.readlink(PLUGIN / link)))
                self.assertEqual(ROOT / target, (PLUGIN / link).resolve())

    def test_le_plugin_n_a_pas_de_dossier_bin_que_claude_ai_refuse(self):
        self.assertFalse((PLUGIN / "bin").exists())

    def test_les_seuls_fichiers_propres_au_plugin_sont_son_manifeste_et_son_skill(self):
        self.assertEqual({MANIFEST, SKILL}, _real_files(PLUGIN))

    def test_le_skill_est_la_commande_runwright_shape_shape_light(self):
        [command] = commands.slash_commands(PLUGIN / "skills")
        self.assertEqual("shape-light", command["name"])
        self.assertTrue(command["usage"].startswith("/runwright-shape:shape-light"), command["usage"])
        self.assertEqual(1, len(command["examples"]))


class ResolverTestCase(unittest.TestCase):
    """Le résolveur lancé par le `cli` du plugin, depuis un projet, avec un `RUNWRIGHT_HOME` neuf et vide."""

    def setUp(self):
        self.project, self.home = self.folder(), self.folder()

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).resolve()

    def instructions(self, role: str) -> str:
        done = self.runwright("instructions", "--role", role)
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        return done.stdout

    def runwright(self, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(PLUGIN / "cli" / "runwright"), *arguments], cwd=self.project,
                              env={**os.environ, "RUNWRIGHT_HOME": str(self.home)}, capture_output=True, text=True)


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


class MachineLayerTest(ResolverTestCase):
    """La commande telle que le skill l'écrit, lancée là où une couche machine existe."""

    def setUp(self):
        super().setUp()
        _write(self.project, ".runwright/config.toml", "")
        self.machine = _write(self.home, "roles/product.extend.md", "machine way of framing")

    def test_la_commande_du_skill_ne_lit_aucun_fichier_de_la_machine(self):
        self.assertIn(str(self.machine), self.instructions("product"), "the machine layer is there to be hidden")
        command = _skill_command().replace("<root>", str(PLUGIN)).replace("<role>", "product")
        done = subprocess.run(command, shell=True, cwd=self.project, capture_output=True, text=True,
                              env={**os.environ, "RUNWRIGHT_HOME": str(self.home), "TMPDIR": str(self.folder())})
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        self.assertIn(str(_shipped_method("product")), done.stdout)
        self.assertNotIn(str(self.machine), done.stdout)

    def test_le_skill_dit_d_abord_que_seules_les_couches_du_projet_s_appliquent(self):
        body = SKILL.read_text(encoding="utf-8")
        self.assertIn('Say this first, once: "Only the project\'s layers apply in the cloud."', body)
        self.assertTrue(_skill_command().startswith('RUNWRIGHT_HOME="$(mktemp -d)" '), _skill_command())


class DraftsCommandTest(ResolverTestCase):
    def drafts(self, content: str) -> subprocess.CompletedProcess:
        file = _write(self.folder(), "drafts.json", content)
        return self.runwright("drafts", "--repo", "acme/app", "--drafts", str(file))

    def test_la_commande_rend_les_issues_en_json_sans_base_ni_github(self):
        _write(self.project, ".runwright/config.toml", "")
        done = self.drafts(json.dumps([{"key": "a", "title": "Préparer", "size": "small"}]))
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        self.assertIn("Préparer", done.stdout)
        printed = json.loads(done.stdout)
        self.assertTrue(printed["runwright"])
        self.assertEqual([{"field": "Runwright Size", "value": "small"}], [issue["size"] for issue in printed["issues"]])
        self.assertEqual([], list(self.home.iterdir()))

    def test_sans_config_de_projet_la_commande_le_dit(self):
        done = self.drafts(json.dumps([{"key": "a", "title": "A"}]))
        self.assertFalse(json.loads(done.stdout)["runwright"])

    def test_un_fichier_sans_drafts_et_un_cycle_sont_refuses(self):
        none = self.drafts("Specs only.")
        self.assertEqual(1, none.returncode)
        self.assertRegex(none.stderr, "error: no runwright-drafts block in .*drafts.json")
        loop = self.drafts(json.dumps([{"key": "a", "title": "A", "blocked_by": ["a"]}]))
        self.assertEqual((1, "error: circular dependency between drafts: a\n"), (loop.returncode, loop.stderr))


class ScreensTest(unittest.TestCase):
    def test_les_ecrans_se_voient_apres_le_cadrage_et_avant_l_avis_technique(self):
        titles = re.findall(r"(?m)^\d\. \*\*(.+?)\*\*", SKILL.read_text(encoding="utf-8").split("## Steps", 1)[1])
        self.assertEqual(["Frame", "Screens", "Technical advice", "Go", "Publish"], titles)
        self.assertIn("load `/runwright-shape:ux`", _step("Screens"))

    def test_un_nouvel_ecran_a_sa_maquette_puis_sa_preview_capturee(self):
        step = _step("Screens")
        self.assertLess(step.index("greyscale low-fidelity mockup"), step.index("once the director agrees the frame"))
        self.assertIn("390 x 664", step)
        self.assertIn("desktop", step)

    def test_une_application_qui_ne_tourne_pas_se_dit_et_n_empeche_pas_d_etre_ready(self):
        step = _step("Screens")
        self.assertIn("say why, never work around it", step)
        self.assertIn("the mockup alone or `Preview: skipped`", step)
        self.assertIn("can still become ready", step)

    def test_le_go_met_la_preview_dans_le_corps_du_draft(self):
        self.assertIn("`## Preview` section", _step("Go"))


class GoTest(unittest.TestCase):
    def test_la_pull_request_s_ouvre_en_rest_jamais_par_graphql(self):
        self.assertIn("gh api repos/<repo>/pulls -X POST", _step("Go"))
        self.assertNotRegex(SKILL.read_text(encoding="utf-8"), r"\bgh (pr|issue)\b")

    def test_la_description_montree_se_lit_comme_des_drafts(self):
        [description] = re.findall(r"(?s)````markdown\n(.*?)````", _step("Go"))
        [draft] = drafts.read(textwrap.dedent(description))
        self.assertEqual("features/<slug>.md", draft["spec"])


class PublishTest(unittest.TestCase):
    def test_le_merge_se_verifie_avant_de_demander_les_issues(self):
        step = _step("Publish")
        self.assertLess(step.index("--jq '{merged, state}'"), step.index('cli/runwright" drafts --repo'))
        self.assertIn("If `merged` is false, create nothing", step)
        self.assertIn("closed without merge", step)

    def test_le_format_des_issues_vient_de_la_commande_pas_du_skill(self):
        step = _step("Publish")
        self.assertIn("you have no format of your own", step)
        for written_by_the_command in ("Spec:", "toml # runwright", "blob/main"):
            self.assertNotIn(written_by_the_command, step)

    def test_le_statut_ne_se_pose_que_vide_et_les_champs_s_ajoutent(self):
        step = _step("Publish")
        self.assertIn("Set `status` only when that field has no value there", step)
        self.assertIn("issue-field-values -X POST", step)
        self.assertNotIn("-X PUT", step)

    def test_ce_qui_n_a_pas_pu_se_poser_est_liste_pour_le_director(self):
        step = _step("Publish")
        self.assertIn("goes on the by-hand list", step)
        self.assertIn("nothing is dropped silently", step)

    def test_publier_a_nouveau_reprend_les_issues_trouvees_par_leur_titre(self):
        step = _step("Publish")
        self.assertLess(step.index("Look for its exact title"), step.index("repos/<repo>/issues -X POST"))
        self.assertIn("Publishing again (an interrupted session) is this same step", step)
        self.assertIn("no new *Blocked by* links, and no status when it already has one", step)
        self.assertIn("Only the missing issues are created", step)

    def test_les_drafts_se_demandent_avec_un_runwright_home_vide(self):
        [command] = [line.strip() for line in _step("Publish").splitlines() if "cli/runwright" in line]
        self.assertTrue(command.startswith('RUNWRIGHT_HOME="$(mktemp -d)" '), command)


class CloudPythonTest(unittest.TestCase):
    def test_le_code_du_resolveur_se_lit_avec_le_python_d_une_session_cloud(self):
        for path in [ROOT / "bin" / "runwright", *sorted((ROOT / "runwright").rglob("*.py"))]:
            with self.subTest(path=str(path.relative_to(ROOT))):
                ast.parse(path.read_text(encoding="utf-8"), feature_version=CLOUD_PYTHON)


if __name__ == "__main__":
    unittest.main()
