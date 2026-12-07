"""La philosophie du director : valeurs, règles et méditations en couches (bdridi/runwright#128, ADR 0002)."""

import os
import re
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from runwright import philosophy
from runwright.engine import RunState
from runwright.instructions import describe
from runwright.roles import Role, prompt

ROOT = Path(__file__).resolve().parent.parent
AGENT_SKILLS = ("product", "architect", "developer", "diagnoser", "reviewer", "first-mate", "captain")
HEADING = "## The director's philosophy"
SEEDS = {
    "start": ["premeditatio-malorum", "tidy-first"],
    "scope": ["dichotomy-of-control", "tidy-first", "view-from-above"],
    "ask": ["dichotomy-of-control"],
    "blocked": ["obstacle-is-the-way"],
    "red": ["amor-fati"],
    "report": ["evening-review", "memento-mori", "not-true-not-said"],
}


@dataclass
class FakeNode:
    name: str


class PhilosophieTestCase(unittest.TestCase):
    """Un plugin, une machine et un projet sans aucune philosophie ; chaque test écrit la sienne."""

    def setUp(self):
        self.plugin, self.home, self.project = self.folder(), self.folder(), self.folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def write(self, path: Path, content: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def plugin_text(self, name: str, content: str) -> Path:
        return self.write(self.plugin / "philosophy" / name, content)

    def machine_text(self, name: str, content: str) -> Path:
        return self.write(self.home / "philosophy" / name, content)

    def project_text(self, name: str, content: str) -> Path:
        return self.write(self.project / ".runwright" / "philosophy" / name, content)

    def section(self, role: str = "developer") -> str:
        return philosophy.section(role, str(self.project), self.plugin)


class InjectionParSorteTest(PhilosophieTestCase):
    def setUp(self):
        super().setUp()
        self.machine_text("values.md", "Readability first.\n")
        self.machine_text("rules/R-review-batch.md", "---\nroles: [reviewer]\n---\nOne batch of points.\n")
        self.machine_text("rules/R-red-test.md", "A failing test first.\n")
        self.amor_fati = self.plugin_text(
            "meditations/amor-fati.md", '---\nline: "A red proof is your work."\nwhen: [red]\n---\nRead it whole.\n')

    def test_un_developer_lit_la_valeur_et_la_regle_de_tous_avec_son_id(self):
        section = self.section()
        self.assertIn("### Values (machine)\nReadability first.", section)
        self.assertIn("### Rule R-red-test (machine)\nA failing test first.", section)

    def test_une_regle_d_un_autre_role_n_est_pas_lue(self):
        self.assertNotIn("R-review-batch", self.section())
        self.assertIn("### Rule R-review-batch (machine)\nOne batch of points.", self.section("reviewer"))

    def test_une_meditation_est_listee_sous_son_moment_par_son_chemin_et_sa_ligne_seulement(self):
        section = self.section()
        self.assertIn(f"- red:\n  - {self.amor_fati}: A red proof is your work.", section)
        self.assertNotIn("Read it whole.", section)

    def test_la_section_dit_la_preseance_puis_les_valeurs_les_regles_et_les_moments_dans_leur_ordre(self):
        self.plugin_text("values.md", "Shipped value.\n")
        self.project_text("values.md", "Project value.\n")
        tidy = self.project_text("meditations/tidy-first.md", "---\nline: Tidy first.\nwhen: [report, start]\n---\nWhy.\n")
        self.assertEqual(
            f"{HEADING}\n"
            "Precedence: your core and the charters, gates and trust the run enforces always win; then the project (its "
            "AGENTS.md included), then the machine, then the plugin; inside a layer, a role file beats a rule, a rule "
            "beats a value, a value beats a meditation.\n"
            "### Values (plugin)\nShipped value.\n"
            "### Values (machine)\nReadability first.\n"
            "### Values (project)\nProject value.\n"
            "### Rule R-red-test (machine)\nA failing test first.\n"
            "### Meditations\nWhen you reach a moment, open its meditations:\n"
            f"- start:\n  - {tidy}: Tidy first.\n"
            f"- red:\n  - {self.amor_fati}: A red proof is your work.\n"
            f"- report:\n  - {tidy}: Tidy first.",
            self.section())

    def test_le_prompt_d_un_tour_porte_la_section_de_son_role(self):
        with mock.patch.object(philosophy, "plugin_root", lambda: self.plugin):
            text = developer_prompt(self.project)
        self.assertIn(self.section(), text)


class SansPhilosophieTest(PhilosophieTestCase):
    def test_toutes_les_couches_vides_ne_font_aucune_section(self):
        self.assertEqual("", self.section())
        with mock.patch.object(philosophy, "plugin_root", lambda: self.plugin):
            self.assertNotIn(HEADING, developer_prompt(self.project))

    def test_un_front_matter_mal_forme_laisse_le_texte_dehors(self):
        self.machine_text("values.md", "---\nline: never closed\n")
        self.machine_text("rules/R-open.md", "---\nroles: [developer]\nBody.\n")
        self.machine_text("meditations/no-colon.md", "---\nline: A line.\nwhen\n---\n")
        self.assertEqual("", self.section())

    def test_un_fichier_de_regle_sans_id_dans_son_nom_n_est_pas_une_regle(self):
        for name in ("red-test", "R_", "R-Red"):
            self.machine_text(f"rules/{name}.md", "Body.\n")
        self.assertEqual("", self.section())


class FusionParIdTest(PhilosophieTestCase):
    def test_la_regle_du_projet_remplace_celle_de_la_machine_de_meme_id(self):
        self.machine_text("rules/R-red-test.md", "Machine way.\n")
        self.project_text("rules/R-red-test.md", "Project way.\n")
        section = self.section()
        self.assertIn("### Rule R-red-test (project)\nProject way.", section)
        self.assertNotIn("Machine way.", section)

    def test_une_regle_off_disparait_de_ce_projet_et_de_lui_seul(self):
        self.machine_text("rules/R-red-test.md", "Machine way.\n")
        self.project_text("rules/R-red-test.md", "---\noff: true\n---\n")
        self.assertNotIn("R-red-test", self.section())
        for elsewhere in (str(self.folder()), None):
            with self.subTest(project=elsewhere):
                self.assertIn("Machine way.", philosophy.section("developer", elsewhere, self.plugin))

    def test_une_meditation_se_fusionne_et_se_retire_de_la_meme_facon(self):
        shipped = self.plugin_text("meditations/amor-fati.md", "---\nline: Shipped.\nwhen: [red]\n---\n")
        mine = self.machine_text("meditations/amor-fati.md", "---\nline: Mine.\nwhen: [report]\n---\n")
        self.assertIn(f"- report:\n  - {mine}: Mine.", self.section())
        self.assertNotIn(str(shipped), self.section())
        self.project_text("meditations/amor-fati.md", "---\noff: true\n---\n")
        self.assertEqual("", self.section())
        self.assertIn(str(mine), philosophy.section("developer", None, self.plugin))

    def test_la_regle_qui_remplace_porte_ses_propres_roles(self):
        self.machine_text("rules/R-red-test.md", "Machine way.\n")
        self.project_text("rules/R-red-test.md", "---\nroles: [reviewer]\n---\nReview it.\n")
        self.assertEqual("", self.section("developer"))


class ValeursTest(PhilosophieTestCase):
    """Les valeurs s'empilent ; un `values.md` `off: true` écarte celles d'en dessous (bdridi/runwright#136)."""

    def setUp(self):
        super().setUp()
        self.plugin_text("values.md", "Shipped value.\n")

    def test_les_valeurs_de_chaque_couche_s_empilent_sous_leur_nom(self):
        self.machine_text("values.md", "Readability first.\n")
        self.assertIn("### Values (plugin)\nShipped value.\n### Values (machine)\nReadability first.", self.section())

    def test_un_values_off_remplace_les_valeurs_d_en_dessous_par_les_siennes_pour_ce_projet_seul(self):
        self.machine_text("values.md", "Readability first.\n")
        self.project_text("values.md", "---\noff: true\n---\nShip weekly.\n")
        section = self.section()
        self.assertIn("### Values (project)\nShip weekly.", section)
        self.assertNotIn("Shipped value.", section)
        self.assertNotIn("Readability first.", section)
        elsewhere = philosophy.section("developer", str(self.folder()), self.plugin)
        self.assertIn("Shipped value.", elsewhere)
        self.assertIn("Readability first.", elsewhere)

    def test_un_values_off_sans_texte_ne_laisse_aucune_valeur(self):
        self.machine_text("values.md", "---\noff: true\n---\n")
        for project in (str(self.project), None):
            with self.subTest(project=project):
                self.assertNotIn("### Values", philosophy.section("developer", project, self.plugin))

    def test_les_valeurs_au_dessus_d_un_values_off_s_empilent_sur_les_siennes(self):
        self.machine_text("values.md", "---\noff: true\n---\nReadability first.\n")
        self.project_text("values.md", "Project value.\n")
        section = self.section()
        self.assertIn("### Values (machine)\nReadability first.\n### Values (project)\nProject value.", section)
        self.assertNotIn("Shipped value.", section)

    def test_les_valeurs_ecartees_sortent_de_l_empreinte_et_le_fichier_off_y_reste(self):
        self.machine_text("values.md", "---\noff: true\n---\n")
        layers = [layer for layer, inside, _ in philosophy.files(str(self.project), self.plugin)
                  if inside == "philosophy/values.md"]
        self.assertEqual(["machine"], layers)


class ResumeDUneCoucheTest(PhilosophieTestCase):
    def test_sans_aucun_texte_nulle_part_il_n_y_a_pas_de_philosophie(self):
        self.assertEqual("no philosophy", philosophy.layer_summary(str(self.project), self.plugin))


class MemePhilosophiePourTousTest(PhilosophieTestCase):
    """`runwright instructions` rend à tout agent la section qu'aurait son prompt."""

    def setUp(self):
        super().setUp()
        self.machine_text("values.md", "Readability first.\n")
        self.machine_text("rules/R-mission-report.md", "---\nroles: [captain]\n---\nReport the mission.\n")

    def described(self, agent: str) -> str:
        return describe(agent, agent, str(self.project), self.plugin)

    def test_la_description_d_un_role_porte_la_section_de_son_tour_inchangee(self):
        with mock.patch.object(philosophy, "plugin_root", lambda: self.plugin):
            turn = developer_prompt(self.project)
        self.assertIn(self.section("developer"), turn)
        self.assertIn(self.section("developer"), self.described("developer"))

    def test_le_first_mate_et_le_captain_lisent_la_section_de_leur_agent(self):
        for agent in ("first-mate", "captain"):
            with self.subTest(agent=agent):
                self.assertIn(self.section(agent), self.described(agent))
        self.assertIn("R-mission-report", self.described("captain"))
        self.assertNotIn("R-mission-report", self.described("first-mate"))


class MeditationsLivreesTest(PhilosophieTestCase):
    """Le plugin livre les méditations de départ ; ses règles attendent un set (bdridi/runwright#129)."""

    def setUp(self):
        super().setUp()
        self.shipped = philosophy.section("developer", str(self.project))

    def test_le_plugin_livre_les_neuf_meditations_a_leurs_moments(self):
        listed, moment = {}, None
        for line in self.shipped.splitlines():
            if line.startswith("- "):
                moment = line[2:-1]
            elif line.startswith("  - "):
                path, _, aphorism = line[4:].partition(": ")
                self.assertTrue(aphorism, path)
                self.assertEqual(ROOT / "philosophy" / "meditations", Path(path).parent)
                listed.setdefault(moment, []).append(Path(path).stem)
        self.assertEqual(SEEDS, listed)

    def test_le_controle_de_structure_ne_leur_trouve_rien(self):
        # la couche contrôlée est la plus forte : la machine, posée ici sur le dossier du plugin
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(ROOT)}):
            self.assertEqual([], philosophy.layer_problems(None))

    def test_un_developer_sans_set_ne_recoit_du_plugin_aucune_regle(self):
        self.assertNotIn("### Rule", self.shipped)


class ValeursLivreesTest(PhilosophieTestCase):
    """Sur une installation neuve, tout agent lit les valeurs par défaut du plugin (bdridi/runwright#136)."""

    def test_chaque_agent_lit_les_valeurs_du_plugin_dans_leur_ordre(self):
        for agent in AGENT_SKILLS:
            with self.subTest(agent=agent):
                described = describe(agent, agent, str(self.project))
                _, _, values = described.partition("### Values (plugin)\n")
                values = values.partition("\n### ")[0]
                self.assertEqual(["Say what is true", "Validate before building", "Ask rather than improvise",
                                  "Make the smallest change", "Check, don't assume"],
                                 re.findall(r"^\d\. \*\*(.+)\.\*\*", values, re.MULTILINE))


class CoresTest(unittest.TestCase):
    def test_chaque_core_dit_d_ouvrir_les_meditations_de_son_moment(self):
        for skill in AGENT_SKILLS:
            with self.subTest(skill=skill):
                core = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn(philosophy.MOMENTS_LINE, core)


def developer_prompt(project: Path) -> str:
    state = RunState(id="r1", workflow="build", family="building", project="acme/app", issue=1,
                     context={"repo_path": str(project)})
    return prompt(Role("developer", "developer", results=["done"]), state, FakeNode("code"), "")


if __name__ == "__main__":
    unittest.main()
